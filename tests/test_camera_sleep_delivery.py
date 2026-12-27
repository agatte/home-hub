"""A read belongs to the camera lifetime in which it was scheduled."""

import asyncio
import threading
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from backend.api.routes import camera as camera_api, routines
from backend.services import camera_service as camera
from backend.services.personality.emotion_service import EmotionService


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


@pytest.fixture
def camera_request(monkeypatch):
    state = SimpleNamespace(automation=Mock(), ws_manager=Mock(), camera_service=None,
                            latitude_camera_configured=False)
    monkeypatch.setattr(routines, "save_setting", AsyncMock())
    monkeypatch.setattr(camera, "_camera_lifecycle", asyncio.Lock(), raising=False)
    return SimpleNamespace(app=SimpleNamespace(state=state))


def fake_camera(*, enabled=True):
    service = Mock(enabled=enabled, ema_lux=None, start=AsyncMock(), close=AsyncMock(),
                   poll_loop=AsyncMock())
    service.get_status.return_value = {"enabled": enabled}
    return service


@pytest.mark.asyncio
async def test_failed_start_keeps_saved_choice_visible_and_can_be_revoked(camera_request, monkeypatch):
    inactive = fake_camera(enabled=False)
    build = Mock(return_value=inactive)
    monkeypatch.setattr(camera, "CameraService", build)
    result = await camera_api.toggle_camera(camera_api.CameraToggle(enabled=True), camera_request)
    assert result["status"] == "error"
    status = await camera_api.get_status(camera_request)
    assert status["configured"] is True and status["enabled"] is False
    inactive.close.assert_awaited_once()
    await camera_api.toggle_camera(camera_api.CameraToggle(enabled=False), camera_request)
    assert (await camera_api.get_status(camera_request))["configured"] is False
    routines.save_setting.assert_awaited_with("camera_enabled", {"enabled": False})
    recovery = await camera.spawn_camera_service(camera_request.app, reason="watchdog_dead_service")
    assert recovery["status"] == "error"
    assert build.call_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("opted_in", [False, True])
async def test_only_current_camera_feeds_opted_in_latitude(camera_request, monkeypatch, opted_in):
    state = camera_request.app.state
    one, two = fake_camera(), fake_camera()
    monkeypatch.setattr(camera, "CameraService", Mock(side_effect=[one, two]))
    emotion = state.emotion_service = EmotionService(None, None, None, None)
    monkeypatch.setattr(emotion, "_load_bias", AsyncMock())
    monkeypatch.setattr(emotion, "poll_loop", asyncio.Event().wait)
    await emotion.start(opted_in)
    try:
        await camera_api.toggle_camera(camera_api.CameraToggle(enabled=True), camera_request)
        status = await camera_api.get_status(camera_request)
        assert status["configured"] is True and status["enabled"] is True
        one.set_emotion_enabled.assert_called_with(opted_in)
        callback = one.register_blendshape_callback.call_args.args[0]
        args = ({"jawOpen": 0.6}, 1.0, datetime.now(timezone.utc))
        await callback(*args)
        assert (emotion.get_current() is not None) is opted_in
        result = await camera.spawn_camera_service(camera_request.app, reason="watchdog_dead_service")
        assert result["status"] == "ok"
        one.close.assert_awaited_once()
        one.set_emotion_enabled.assert_called_with(False)
        two.set_emotion_enabled.assert_called_with(opted_in)
        await callback(*args)
        assert emotion.get_current() is None
        current = two.register_blendshape_callback.call_args.args[0]
        await current(*args)
        assert (emotion.get_current() is not None) is opted_in
        await camera_api.toggle_camera(camera_api.CameraToggle(enabled=False), camera_request)
        state.automation.deregister_on_mode_change.assert_called_with(two.on_mode_change)
        await current(*args)
        assert emotion.get_current() is None
        assert not emotion.enabled
    finally:
        await emotion.close()


@pytest.mark.asyncio
async def test_cancelled_disable_finishes_before_queued_recovery(camera_request, monkeypatch):
    state = camera_request.app.state
    state.latitude_camera_configured = True
    active = state.camera_service = fake_camera()
    recovery = Mock(return_value=fake_camera())
    monkeypatch.setattr(camera, "CameraService", recovery)
    entered, release = asyncio.Event(), asyncio.Event()

    async def close():
        entered.set()
        await release.wait()

    active.close.side_effect = close
    stop = asyncio.create_task(camera_api.toggle_camera(camera_api.CameraToggle(enabled=False), camera_request))
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        recover = asyncio.create_task(camera.spawn_camera_service(camera_request.app, reason="recovery"))
        for _ in range(2):
            stop.cancel()
            await asyncio.sleep(0)
    finally:
        release.set()
    with pytest.raises(asyncio.CancelledError):
        await stop
    assert (await asyncio.wait_for(recover, timeout=2))["status"] == "error"
    recovery.assert_not_called()
    active.close.assert_awaited_once()
    assert state.camera_service is None
    assert state.latitude_camera_configured is False
    routines.save_setting.assert_awaited_once_with("camera_enabled", {"enabled": False})


@pytest.mark.asyncio
@pytest.mark.parametrize("event", ["sleep", "cancel", "bind_error"])
async def test_camera_stays_guarded_while_emotion_binding_waits(camera_request, monkeypatch, event):
    state = camera_request.app.state
    callbacks = []
    state.latitude_camera_configured = True
    engine = state.automation = SimpleNamespace(
        current_mode="working", _camera_service=None,
        register_on_mode_change=callbacks.append,
        deregister_on_mode_change=callbacks.remove,
    )
    engine.set_camera_service = lambda service: setattr(engine, "_camera_service", service)
    emotion = state.emotion_service = EmotionService(None, None, None, None)
    attached, discarded = asyncio.Event(), asyncio.Event()
    opened = []

    async def start(service):
        service._enabled = True
        service._cap = Mock()
        service._discard_async = AsyncMock(side_effect=lambda handle: discarded.set())
        opened.append(service)

    bind = emotion.replace_camera

    async def replace(service):
        if service is not None:
            attached.set()
            if event == "bind_error":
                await bind(service)
                raise RuntimeError("bind failed")
        await bind(service)

    monkeypatch.setattr(camera.settings, "CAMERA_SHADOW_BAKEOFF_ENABLED", False)
    monkeypatch.setattr(camera.CameraService, "_start_capture", start)
    monkeypatch.setattr(camera.CameraService, "poll_loop", AsyncMock())
    monkeypatch.setattr(emotion, "replace_camera", replace)
    if event != "bind_error":
        # Let the initial detach finish. Then simulate another preference
        # update holding the emotion lock during a replacement.
        async def start_and_hold(service):
            await start(service)
            await emotion._lock.acquire()

        monkeypatch.setattr(camera.CameraService, "_start_capture", start_and_hold)
    job = asyncio.create_task(camera.spawn_camera_service(camera_request.app, reason="recovery"))
    try:
        await asyncio.wait_for(attached.wait(), 2)
        service, = opened
        if event == "cancel":
            job.cancel()
        elif event == "sleep":
            engine.current_mode = "sleeping"
            for callback in tuple(callbacks):
                await callback("sleeping")
        await asyncio.wait_for(discarded.wait(), 1)
        assert service._cap is None
        service._discard_async.assert_awaited_once()
    finally:
        if emotion._lock.locked():
            emotion._lock.release()
        await asyncio.gather(job, return_exceptions=True)

    if event == "sleep":
        assert job.result()["status"] == "ok"
        assert service._paused and state.camera_service is engine._camera_service is service
        assert callbacks == [service.on_mode_change]
        await camera.set_camera_preference(camera_request.app, False)
    elif event == "bind_error":
        with pytest.raises(RuntimeError, match="bind failed"):
            job.result()
    else:
        assert job.cancelled()
    assert not callbacks and emotion._camera is None and service._closed
    assert state.camera_service is engine._camera_service is None
    service._discard_async.assert_awaited_once()


@pytest.fixture
def watchdog_app(camera_request, monkeypatch):
    app = camera_request.app
    app.state.latitude_camera_configured = True
    app.state.automation.current_mode = "working"
    app.state.ws_manager = AsyncMock()

    async def load(key):
        return {"enabled": app.state.latitude_camera_configured} if key == "camera_enabled" else {}

    # Replace the module references, never the test runner's process or clocks.
    monkeypatch.setattr(routines, "load_setting", load)
    monkeypatch.setattr(camera, "os", SimpleNamespace(getpid=Mock(return_value=42), kill=Mock(), _exit=Mock()))
    monkeypatch.setattr(camera, "signal", SimpleNamespace(SIGTERM=object()))
    monkeypatch.setattr(camera, "datetime", SimpleNamespace(
        now=Mock(return_value=datetime(2026, 7, 1, tzinfo=timezone.utc)),
    ))
    monkeypatch.setattr(camera, "asyncio", SimpleNamespace(
        sleep=AsyncMock(), CancelledError=asyncio.CancelledError, TimeoutError=asyncio.TimeoutError,
    ))
    monkeypatch.setattr(camera, "CameraService", Mock(side_effect=AssertionError("unexpected camera")))
    monkeypatch.setattr(camera, "_replace_camera", AsyncMock(return_value={"status": "error"}))
    return app


@pytest.mark.parametrize("opt_out", [False, True])
async def test_watchdog_opt_out_before_last_recovery(watchdog_app, monkeypatch, opt_out):
    limit = camera.CAMERA_WEDGE_RESTART_THRESHOLD
    restart = AsyncMock()
    monkeypatch.setattr(camera, "_escalate_camera_wedge_restart", restart)
    camera.asyncio.sleep.side_effect = [None] * limit + [asyncio.CancelledError()]

    async def before_spawn(operation, *, timeout):
        if opt_out and camera._replace_camera.await_count == limit - 1:
            watchdog_app.state.latitude_camera_configured = False
        return await operation

    camera.asyncio.wait_for = before_spawn
    with pytest.raises(asyncio.CancelledError):
        await camera.camera_watchdog_loop(watchdog_app)
    assert camera._replace_camera.await_count == limit - int(opt_out)
    assert restart.await_count == int(not opt_out)


@pytest.mark.parametrize("opt_out", [False, True])
async def test_watchdog_opt_out_during_restart_delay(watchdog_app, opt_out):
    async def flush(delay):
        if opt_out:
            watchdog_app.state.latitude_camera_configured = False

    camera.asyncio.sleep.side_effect = flush
    result = await camera._escalate_camera_wedge_restart(watchdog_app, "synthetic wedge")
    camera.asyncio.sleep.assert_awaited_once()
    assert result is (not opt_out)
    assert camera.os.kill.call_count == int(not opt_out)
    camera.os._exit.assert_not_called()
