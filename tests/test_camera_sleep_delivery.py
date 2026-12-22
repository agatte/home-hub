"""A read belongs to the camera lifetime in which it was scheduled."""

import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from backend.services import camera_service as camera


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setattr(camera.settings, "CAMERA_SHADOW_BAKEOFF_ENABLED", False)
    engine = SimpleNamespace(notify_presence_observation=AsyncMock())
    svc = camera.CameraService(AsyncMock(), engine)
    svc._enabled = True
    svc._cap = Mock()
    svc._open_capture_async = AsyncMock(side_effect=lambda **kwargs: Mock())
    svc._recover_capture = AsyncMock()
    return svc


async def _transition(service, change):
    if change in ("sleep", "wake"):
        await service.on_mode_change("sleeping")
        if change == "wake":
            await service.on_mode_change("working")
    elif change == "close":
        await service.close()
    elif change == "replace":
        service._cap = Mock()


class _BlockedRead:
    """Let the actual executor return only after the requested transition."""

    def __init__(self, result):
        self.loop = asyncio.get_running_loop()
        self.entered = asyncio.Event()
        self.release = threading.Event()
        self.result = result

    def __call__(self, *args, **kwargs):
        self.loop.call_soon_threadsafe(self.entered.set)
        if not self.release.wait(5):
            raise AssertionError("test did not release camera read")
        return self.result


@pytest.mark.parametrize("change", ["current", "sleep", "wake", "close", "replace"])
async def test_snapshot_delivery_requires_original_capture(service, change):
    read = _BlockedRead(b"synthetic")
    service._capture_snapshot_sync = read
    task = asyncio.create_task(service.capture_snapshot())
    try:
        await asyncio.wait_for(read.entered.wait(), 2)
        await _transition(service, change)
    finally:
        read.release.set()
    assert await asyncio.wait_for(task, 2) == (b"synthetic" if change == "current" else None)


@pytest.mark.parametrize("change", ["current", "sleep", "wake", "close", "replace"])
@pytest.mark.parametrize("timeout", [False, True], ids=["present", "timeout"])
async def test_poll_delivery_and_recovery_require_original_capture(
    service, change, timeout, monkeypatch
):
    reading = dict(status="present", confidence=0.96, source="yolo", ambient_lux=60, zone="desk")
    read = _BlockedRead(reading)
    service._process_frame = read
    observations = []
    occupancy = []
    service.register_observation_callback(observations.append)
    service.register_occupancy_observation_callback(occupancy.append)
    # A second poll would hide a stale write. End at the next loop boundary.
    clock = SimpleNamespace(**vars(asyncio))
    clock.sleep = AsyncMock(side_effect=[None, asyncio.CancelledError()])
    monkeypatch.setattr(camera, "asyncio", clock)
    if timeout:
        expire = asyncio.Event()

        async def wait_for(awaitable, timeout):
            if timeout == camera.FRAME_READ_TIMEOUT_S:
                await expire.wait()
                return await asyncio.wait_for(awaitable, 0)
            return await asyncio.wait_for(awaitable, timeout)

        clock.wait_for = wait_for

    # Keep the poll separate from _poll_task to exercise delivery even when
    # close cannot cancel the caller that is awaiting the old read.
    task = asyncio.create_task(service.poll_loop())
    try:
        await asyncio.wait_for(read.entered.wait(), 2)
        await _transition(service, change)
        current = service._cap
        if timeout:
            expire.set()
        else:
            read.release.set()
        await asyncio.wait_for(task, 2)
        assert service._cap is current
        live = change == "current"
        assert service._recover_capture.await_count == int(live and timeout)
        expected = int(live and not timeout)
        assert len(observations) == len(occupancy) == expected
        assert service._automation.notify_presence_observation.await_count == expected
        assert service._ws_manager.broadcast.await_count == expected
        assert (service.last_detection == "present") == bool(expected)
        assert (service.last_lux_update is not None) == bool(expected)
    finally:
        read.release.set()
        if not task.done():
            task.cancel()
            await asyncio.wait_for(task, 2)


@pytest.mark.parametrize("channel", ["blendshape", "occupancy"])
async def test_interrupted_callback_cannot_forward_old_data(service, monkeypatch, channel):
    service._emotion_enabled = True
    service._process_frame = Mock(return_value=dict(
        status="present", source="face", confidence=1.0, zone="couch",
        ambient_lux=60, blendshapes={"synthetic": 0.5},
    ))
    clock = SimpleNamespace(**vars(asyncio))
    clock.sleep = AsyncMock(side_effect=[None, asyncio.CancelledError()])
    monkeypatch.setattr(camera, "asyncio", clock)
    first, second = Mock(), Mock()

    async def interrupted(*args):
        first()
        await _transition(service, "wake")
        raise RuntimeError("synthetic interrupted callback")

    register = (
        service.register_blendshape_callback if channel == "blendshape"
        else service.register_occupancy_observation_callback
    )
    register(interrupted)
    register(second)
    await asyncio.wait_for(service.poll_loop(), 2)
    first.assert_called_once()
    second.assert_not_called()
    service._ws_manager.broadcast.assert_not_called()
