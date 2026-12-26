"""Synthetic #402 integration at the #745 camera boundary.

No camera, model, worker process, file sink or network. Tests labelled
'characterize' verify handoff cancellation, not immediate native buffer disposal.
"""

import asyncio
import sys
import threading
import weakref
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from fastapi import FastAPI

from backend.api.routes import camera as routes
from backend.services import camera_service as camera
from backend.services.camera_shadow import InMemoryShadowResultSink, ShadowCoordinator


class Frame:
    shape = (camera.FRAME_HEIGHT + 1, camera.FRAME_WIDTH + 1, 3)


class Handle:
    def __init__(self):
        self.reads = 0
        self.closed = False
        self.ref = None

    def isOpened(self):
        return not self.closed

    def release(self):
        self.closed = True

    def read(self):
        assert not self.closed
        self.reads += 1
        data = Frame()
        self.ref = weakref.ref(data)
        return True, data


class Barrier:
    """Stand in for a blocking image operation, holding only its arguments."""

    def __init__(self):
        self.loop = asyncio.get_running_loop()
        self.entered = asyncio.Event()
        self.release = threading.Event()

    def wait(self):
        self.loop.call_soon_threadsafe(self.entered.set)
        if not self.release.wait(5):
            raise TimeoutError("test did not release synthetic frame")

    def resize(self, frame, size):
        self.wait()
        return frame

    def encode(self, extension, frame, flags):
        self.wait()
        return True, SimpleNamespace(tobytes=lambda: b"fixture")


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setattr(camera.settings, "CAMERA_SHADOW_BAKEOFF_ENABLED", False)
    monkeypatch.setattr(camera.settings, "CAMERA_SHADOW_YOLO_ENABLED", False)
    monkeypatch.setattr(camera.settings, "HOME_HUB_API_KEY", "synthetic")
    svc = camera.CameraService(AsyncMock(), SimpleNamespace(current_mode="working"))
    assert svc._shadow_coordinator is None
    svc._enabled = True
    svc._cap = Handle()
    svc._open_capture_async = AsyncMock(side_effect=lambda **kw: Handle())
    return svc


def client(service, host="127.0.0.1"):
    app = FastAPI()
    app.state.camera_service = service
    app.include_router(routes.router)
    transport = httpx.ASGITransport(app=app, client=(host, 12345))
    return httpx.AsyncClient(transport=transport, base_url="http://test")


async def change_owner(svc, change):
    if change in {"sleep", "wake"}:
        await svc.on_mode_change("sleeping")
        if change == "wake":
            await svc.on_mode_change("working")
    if change == "replace":
        assert await svc._replace_capture()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "condition,expected",
    [("anonymous", 401), ("disabled", 409), ("sleep", 503), ("calibrating", 503)],
)
async def test_denied_snapshot_never_reads(service, condition, expected):
    old = service._cap
    service._enabled = condition != "disabled"
    service._calibrating = condition == "calibrating"
    if condition == "sleep":
        await service.on_mode_change("sleeping")
    host = "192.0.2.1" if condition == "anonymous" else "127.0.0.1"
    async with client(service, host) as session:
        response = await session.get("/api/camera/snapshot?annotate=true")
    assert response.status_code == expected
    assert "image" not in response.headers["content-type"]
    assert old.reads == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["current", "sleep", "wake", "replace"])
async def test_snapshot_encode_across_capture_lifetimes(service, monkeypatch, change):
    old = service._cap
    barrier = Barrier()
    monkeypatch.setitem(
        sys.modules, "cv2", SimpleNamespace(imencode=barrier.encode, IMWRITE_JPEG_QUALITY=1)
    )
    async with client(service) as session:
        task = asyncio.create_task(session.get("/api/camera/snapshot"))
        try:
            await asyncio.wait_for(barrier.entered.wait(), 2)
            await asyncio.wait_for(change_owner(service, change), 2)
            # Even with #745, a blocked native-like call still owns its local frame.
            assert old.ref() is not None
        finally:
            barrier.release.set()
        response = await asyncio.wait_for(task, 2)
    if change == "current":
        assert response.status_code == 200 and response.content == b"fixture"
        assert response.headers["cache-control"] == "no-store"
    else:
        assert response.status_code == 503 and b"fixture" not in response.content
    assert old.ref() is None
    assert service._shadow_coordinator is None
    if service._cap is not None and service._cap is not old:
        assert service._cap.reads == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["current", "sleep", "wake", "replace"])
@pytest.mark.parametrize("scenario", ["disabled", "resize", "offer"])
async def test_characterize_stalled_optional_handoff(service, monkeypatch, change, scenario):
    # Only the resize trials use an oversized synthetic frame.
    instrumented = scenario != "disabled"
    old = service._cap
    revision = service._capture_revision
    barrier = Barrier()
    gray = SimpleNamespace(shape=(1, 1), mean=lambda: 0)
    monkeypatch.setitem(
        sys.modules,
        "cv2",
        SimpleNamespace(
            resize=barrier.resize,
            COLOR_BGR2GRAY=1,
            cvtColor=lambda *args: gray,
        ),
    )
    monkeypatch.setitem(sys.modules, "mediapipe", SimpleNamespace())
    service._yolo_authority_enabled = True
    service._yolo_authority_adapter = None
    entered = threading.Event()
    generations = []
    sink = InMemoryShadowResultSink()
    if instrumented:
        # Deliberately substitute a memory-only probe at worker dispatch.
        # No production settings, adapter execution, child process or disk.
        shadow = ShadowCoordinator([Mock()], sink)

        def record(frame, metadata, generation, captured):
            generations.append(generation)
            entered.set()

        shadow._process_frame = record
        if scenario == "offer":
            monkeypatch.setattr(Frame, "shape", (camera.FRAME_HEIGHT, camera.FRAME_WIDTH, 3))
            submit = shadow.submit

            offers = []

            def delayed_offer(*args, **kwargs):
                # Scheduling gap between invoking the method and reading its generation.
                barrier.wait()
                offers.append(submit(*args, **kwargs))
                return offers[-1]

            shadow.submit = delayed_offer
        service._shadow_coordinator = shadow
    task = asyncio.create_task(
        asyncio.to_thread(service._run_capture, old, revision, service._process_frame)
    )
    try:
        try:
            await asyncio.wait_for(barrier.entered.wait(), 2)
            await asyncio.wait_for(change_owner(service, change), 2)
            assert old.ref() is not None
            assert service._capture_current(old, revision) == (change == "current")
        finally:
            barrier.release.set()
        await asyncio.wait_for(task, 2)
        if instrumented and change == "current":
            assert await asyncio.to_thread(entered.wait, 2)
    finally:
        if instrumented:
            shadow.stop()
    expected = {"current": [0], "sleep": [], "wake": [], "replace": []}
    if scenario == "offer":
        assert offers == [change == "current"]
    assert generations == (expected[change] if instrumented else [])
    if not instrumented:
        assert service._shadow_coordinator is None
    assert not sink.results
    assert old.ref() is None


@pytest.mark.parametrize("resume", [False, True])
def test_commit_revoked_during_preparation(resume):
    from scripts.eval_camera_result_cutoff import late_result
    assert late_result(resume) == 0


def test_coordinator_releases_active_frame_before_preparing_result():
    from datetime import datetime, timezone

    entered, release = threading.Event(), threading.Event()

    class Sink(InMemoryShadowResultSink):
        def prepare(self, result):
            entered.set()
            assert release.wait(5)

    sink = Sink()
    coordinator = ShadowCoordinator([Mock()], sink)

    def process(frame, metadata, generation, captured):
        coordinator._emit(coordinator._drop_result(metadata), generation)

    coordinator._process_frame = process
    frame = Frame()
    ref = weakref.ref(frame)
    try:
        assert coordinator.submit(frame, captured_at=datetime.now(timezone.utc), width=1, height=1)
        del frame
        assert entered.wait(2)
        assert ref() is None
        coordinator.on_sleeping()
    finally:
        release.set()
        coordinator.stop()
    assert not sink.results and not coordinator.shadow_errors


@pytest.mark.parametrize("expired", [True, False])
def test_worker_releases_command_before_next_wait(expired):
    from time import monotonic

    from backend.services.camera_shadow import FakeDeterministicAdapter, _worker_main

    class Commands:
        ref = None

        def get(self):
            if self.ref is not None:
                assert self.ref() is None
                return ("stop",)
            frame = Frame()
            self.ref = weakref.ref(frame)
            now = monotonic()
            return "invoke", 1, 0, frame, None, now + (-1 if expired else 3), now

    _worker_main((FakeDeterministicAdapter(),), Commands(), Mock())


def test_capture_ticket_skips_busy_and_rejects_old_offers():
    from datetime import datetime, timezone
    from time import monotonic

    coordinator = ShadowCoordinator([Mock()], InMemoryShadowResultSink())
    with coordinator._lock:
        assert coordinator.capture_ticket() is None
    ticket = coordinator.capture_ticket()
    coordinator.invalidate_capture()
    options = dict(captured_at=datetime.now(timezone.utc), width=1, height=1)
    assert not coordinator.submit(Frame(), expected_generation=ticket, **options)
    assert not coordinator.submit(Frame(), captured_monotonic=monotonic() - 4, **options)
    assert not coordinator.pending_frame
    coordinator.stop()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["close", "sleep", "replace"])
async def test_optional_shutdown_error_cannot_strand_camera(service, change, monkeypatch):
    old = service._cap
    shadow = ShadowCoordinator([Mock()], InMemoryShadowResultSink())
    service._shadow_coordinator = shadow
    monkeypatch.setattr(shadow, "_terminate_worker_locked", Mock(side_effect=OSError))
    if change == "close":
        await service.close()
    elif change == "replace":
        async def reopen(release_first):
            release_first.release()
            return Handle()

        service._open_capture_async = reopen
        assert await service._replace_capture()
    else:
        await service.on_mode_change("sleeping")
    assert old.closed and service._shadow_coordinator is None
    assert shadow.capture_ticket() is None
