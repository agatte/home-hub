"""Deterministic races at the camera open boundary. No models or devices."""

import asyncio
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services import camera_service as camera


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setitem(sys.modules, "cv2", MagicMock())
    monkeypatch.setitem(sys.modules, "mediapipe", MagicMock())
    monkeypatch.setattr(camera.settings, "CAMERA_SHADOW_BAKEOFF_ENABLED", False)
    monkeypatch.setattr(camera, "MODEL_DIR", MagicMock())
    svc = camera.CameraService(AsyncMock(), MagicMock())
    monkeypatch.setattr(svc, "_load_calibration", AsyncMock())
    monkeypatch.setattr(svc, "_verify_model", MagicMock(return_value=True))
    monkeypatch.setattr(svc, "_initialize_yolo_authority", AsyncMock())
    monkeypatch.setattr(svc, "_process_frame", MagicMock(return_value=None))
    svc.set_heartbeat_registry(MagicMock())
    return svc


class PendingOpen:
    """Delay one completion while a later caller can obtain a different handle."""

    def __init__(self):
        self.entered = asyncio.Event()
        self.resume = asyncio.Event()
        self.first = MagicMock()
        self.second = MagicMock()

    async def __call__(self, *, release_first=None):
        if release_first is not None:
            release_first.release()
        if self.entered.is_set():
            return self.second
        self.entered.set()
        await self.resume.wait()
        return self.first


@pytest.mark.parametrize("path", ["start", "poll", "recovery", "resume"])
@pytest.mark.parametrize("interrupt", ["sleeping", "close"])
async def test_open_cannot_restore_capture_after_cutoff(service, monkeypatch, path, interrupt):
    pending = PendingOpen()
    monkeypatch.setattr(service, "_open_capture_async", pending)
    service._enabled = path != "start"
    if path == "poll":
        # End at the next poll boundary, even if the first open was discarded.
        clock = SimpleNamespace(**vars(asyncio))
        clock.sleep = AsyncMock(side_effect=[None, asyncio.CancelledError()])
        monkeypatch.setattr(camera, "asyncio", clock)
        operation = service.poll_loop()
    elif path == "resume":
        await service.on_mode_change("sleeping")
        operation = service.on_mode_change("working")
    elif path == "recovery":
        operation = service._recover_capture()
    else:
        operation = service.start()

    task = asyncio.create_task(operation)
    try:
        await asyncio.wait_for(pending.entered.wait(), 1)
        if interrupt == "close":
            await service.close()
        else:
            await service.on_mode_change("sleeping")
        service._heartbeat.reset_mock()
    finally:
        pending.resume.set()
        await asyncio.wait_for(task, 1)

    assert service._cap is None
    pending.first.release.assert_called_once()
    service._process_frame.assert_not_called()
    service._heartbeat.tick.assert_not_called()
    service._heartbeat.register.assert_not_called()
    assert await service.capture_snapshot() is None
    if interrupt == "close":
        assert not service.enabled


@pytest.mark.parametrize("stale_handle", [True, False])
@pytest.mark.parametrize("newer", ["wake", "recovery"])
async def test_recovery_cannot_replace_newer_open(service, monkeypatch, stale_handle, newer):
    service._enabled = True
    old = service._cap = MagicMock()
    pending = PendingOpen()
    if not stale_handle:
        pending.first = None
    monkeypatch.setattr(service, "_open_capture_async", pending)
    task = asyncio.create_task(service._recover_capture())
    try:
        await asyncio.wait_for(pending.entered.wait(), 1)
        if newer == "wake":
            await service.on_mode_change("sleeping")
            await service.on_mode_change("working")
        else:
            await service._recover_capture()
        assert service._cap is pending.second
    finally:
        pending.resume.set()
        await asyncio.wait_for(task, 1)
    assert service._cap is pending.second
    old.release.assert_called_once()
    pending.second.release.assert_not_called()
    if stale_handle:
        pending.first.release.assert_called_once()
    await service.close()
    pending.second.release.assert_called_once()


@pytest.mark.parametrize("cancel", [False, True])
async def test_abandoned_executor_open_releases_late_result(service, monkeypatch, cancel):
    """Hold a real executor thread past cancellation or watchdog expiry."""
    service._enabled = True
    loop = asyncio.get_running_loop()
    entered, released = asyncio.Event(), asyncio.Event()
    unblock = threading.Event()
    late = MagicMock()
    late.release.side_effect = lambda: loop.call_soon_threadsafe(released.set)

    def open_late():
        loop.call_soon_threadsafe(entered.set)
        assert unblock.wait(3)
        return late

    monkeypatch.setattr(service, "_open_capture", open_late)
    monkeypatch.setattr(camera, "CAP_OPEN_WATCHDOG_SECONDS", 2 if cancel else 0.1)
    task = asyncio.create_task(service._recover_capture())
    try:
        await asyncio.wait_for(entered.wait(), 1)
        if cancel:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        else:
            await asyncio.wait_for(task, 1)
        assert service._cap is None
    finally:
        unblock.set()
    await asyncio.wait_for(released.wait(), 1)
    late.release.assert_called_once()
    assert service._cap is None


@pytest.mark.parametrize("phase", ["_load_calibration", "_initialize_yolo_authority"])
@pytest.mark.parametrize("interrupt", ["sleeping", "close"])
async def test_cutoff_during_startup_cannot_register_camera(service, monkeypatch, phase, interrupt):
    entered, resume = asyncio.Event(), asyncio.Event()
    cap = MagicMock()

    async def delay():
        entered.set()
        await resume.wait()

    monkeypatch.setattr(service, "_open_capture_async", AsyncMock(return_value=cap))
    monkeypatch.setattr(service, phase, delay)
    task = asyncio.create_task(service.start())
    try:
        await asyncio.wait_for(entered.wait(), 1)
        if interrupt == "close":
            await service.close()
        else:
            await service.on_mode_change("sleeping")
    finally:
        resume.set()
        await asyncio.wait_for(task, 1)
    service._heartbeat.register.assert_not_called()
    cap.release.assert_called_once()
    assert await service.capture_snapshot() is None
    if interrupt == "close":
        assert not service.enabled


@pytest.mark.parametrize("close", [False, True])
async def test_late_watchdog_cannot_initiate_open_after_cutoff(service, monkeypatch, close):
    service._enabled = True
    opening = AsyncMock(return_value=MagicMock())
    monkeypatch.setattr(service, "_open_capture_async", opening)
    await service.on_mode_change("sleeping")
    if close:
        await service.close()
        await service.on_mode_change("working")
    await service._recover_capture()
    opening.assert_not_awaited()
    assert service._cap is None


@pytest.mark.parametrize("failure", ["load_error", "cancel_calibration", "cancel_yolo"])
async def test_aborted_startup_releases_capture(service, monkeypatch, failure):
    entered = asyncio.Event()
    cap = MagicMock()
    monkeypatch.setattr(service, "_open_capture_async", AsyncMock(return_value=cap))

    async def interrupt():
        entered.set()
        if failure == "load_error":
            raise RuntimeError("synthetic calibration failure")
        await asyncio.Event().wait()

    stage = "_initialize_yolo_authority" if failure == "cancel_yolo" else "_load_calibration"
    monkeypatch.setattr(service, stage, interrupt)
    task = asyncio.create_task(service.start())
    await asyncio.wait_for(entered.wait(), 1)
    if failure == "load_error":
        await asyncio.wait_for(task, 1)
    else:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert not service.enabled
    assert service._cap is None
    cap.release.assert_called_once()
    service._heartbeat.register.assert_not_called()


async def test_sleep_wake_during_calibration_cannot_open_disabled_service(service, monkeypatch):
    entered, resume = asyncio.Event(), asyncio.Event()
    original, replacement = MagicMock(), MagicMock()

    async def load_setting(key):
        entered.set()
        await resume.wait()
        return {"exposure_value": -1}

    monkeypatch.setitem(
        sys.modules, "backend.api.routes.routines", SimpleNamespace(load_setting=load_setting)
    )
    # Exercise the real check after the settings await, with no database.
    calibration = camera.CameraService._load_calibration.__get__(service)
    monkeypatch.setattr(service, "_load_calibration", calibration)
    opening = AsyncMock(side_effect=[original, replacement])
    monkeypatch.setattr(service, "_open_capture_async", opening)
    task = asyncio.create_task(service.start())
    try:
        await asyncio.wait_for(entered.wait(), 1)
        await service.on_mode_change("sleeping")
        await service.on_mode_change("working")
    finally:
        resume.set()
        await asyncio.wait_for(task, 1)

    original.release.assert_called_once()
    original.set.assert_not_called()
    replacement.set.assert_not_called()
    opening.assert_awaited_once()
    assert not service.enabled
    assert service._cap is None
    service._heartbeat.register.assert_not_called()


async def test_start_while_engine_already_sleeping_never_opens_camera(service, monkeypatch):
    service._automation.current_mode = "sleeping"
    opening = AsyncMock(return_value=MagicMock())
    monkeypatch.setattr(service, "_open_capture_async", opening)
    await service.start()
    opening.assert_not_awaited()
    assert not service.enabled
    service._heartbeat.register.assert_not_called()


async def test_engine_delivers_sleep_during_start_before_permanent_wiring(service, monkeypatch):
    from backend.services.automation_engine import AutomationEngine

    engine = AutomationEngine(hue=MagicMock(), hue_v2=MagicMock(), ws_manager=AsyncMock())
    service._automation = engine
    entered, resume = asyncio.Event(), asyncio.Event()
    cap = MagicMock()

    async def delay():
        entered.set()
        await resume.wait()

    monkeypatch.setattr(service, "_open_capture_async", AsyncMock(return_value=cap))
    monkeypatch.setattr(service, "_load_calibration", delay)
    task = asyncio.create_task(service.start())
    try:
        await asyncio.wait_for(entered.wait(), 1)
        engine._current_mode = "sleeping"
        await engine._dispatch_mode_change_if_current("sleeping", engine._mode_transition_revision)
        cap.release.assert_called_once()
        assert service.get_status()["paused"]
    finally:
        resume.set()
        await asyncio.wait_for(task, 1)
    assert not service.enabled
    assert service.on_mode_change not in engine._on_mode_change_callbacks
    service._heartbeat.register.assert_not_called()


async def test_sleep_during_constructor_skips_warmup(service):
    loop = asyncio.get_running_loop()
    entered = asyncio.Event()
    resume = threading.Event()
    cap = MagicMock()

    def delayed_capture(*args, **kwargs):
        loop.call_soon_threadsafe(entered.set)
        assert resume.wait(3)
        return cap

    sys.modules["cv2"].VideoCapture.side_effect = delayed_capture
    service._enabled = True
    task = asyncio.create_task(service._recover_capture())
    try:
        await asyncio.wait_for(entered.wait(), 1)
        await service.on_mode_change("sleeping")
    finally:
        resume.set()
        await asyncio.wait_for(task, 1)
    cap.release.assert_called_once()
    cap.read.assert_not_called()
    assert service._cap is None


async def test_cancel_during_release_never_opens_replacement(service, monkeypatch):
    loop = asyncio.get_running_loop()
    entered, done = asyncio.Event(), asyncio.Event()
    resume = threading.Event()
    service._enabled = True
    old = service._cap = MagicMock()
    opening = MagicMock(return_value=MagicMock())
    release_and_open = service._release_and_open

    def delayed_release():
        loop.call_soon_threadsafe(entered.set)
        assert resume.wait(3)

    def observe_executor(*args, **kwargs):
        try:
            return release_and_open(*args, **kwargs)
        finally:
            loop.call_soon_threadsafe(done.set)

    old.release.side_effect = delayed_release
    monkeypatch.setattr(service, "_open_capture", opening)
    monkeypatch.setattr(service, "_release_and_open", observe_executor)
    task = asyncio.create_task(service._recover_capture())
    try:
        await asyncio.wait_for(entered.wait(), 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 1)
    finally:
        resume.set()
        await asyncio.wait_for(done.wait(), 1)
    old.release.assert_called_once()
    opening.assert_not_called()
    assert service._cap is None


async def test_startup_stays_revoked_across_sleep_wake_and_blocked_listener(service, monkeypatch):
    from backend.services.automation_engine import AutomationEngine

    engine = AutomationEngine(hue=MagicMock(), hue_v2=MagicMock(), ws_manager=AsyncMock())
    service._automation = engine
    blocked, unblock = asyncio.Event(), asyncio.Event()

    async def listener(mode):
        if mode == "sleeping":
            blocked.set()
            await unblock.wait()

    engine.register_on_mode_change(listener)
    pending = PendingOpen()
    opening = AsyncMock(side_effect=pending.__call__)
    monkeypatch.setattr(service, "_open_capture_async", opening)
    startup = asyncio.create_task(service.start())
    sleep = None
    try:
        await asyncio.wait_for(pending.entered.wait(), 1)
        engine._current_mode = "sleeping"
        sleep = asyncio.create_task(
            engine._dispatch_mode_change_if_current("sleeping", engine._mode_transition_revision)
        )
        await asyncio.wait_for(blocked.wait(), 1)
        assert service.get_status()["paused"]
        engine._current_mode = "working"
        await engine._dispatch_mode_change_if_current("working", engine._mode_transition_revision)
        pending.resume.set()
        await asyncio.wait_for(startup, 1)
        assert not sleep.done()
    finally:
        pending.resume.set()
        unblock.set()
        if sleep is not None:
            await asyncio.wait_for(sleep, 1)
        await asyncio.wait_for(startup, 1)

    pending.first.release.assert_called_once()
    opening.assert_awaited_once()
    assert service._cap is None
    assert not service.enabled
    service._heartbeat.register.assert_not_called()
    assert service.on_mode_change not in engine._on_mode_change_callbacks


async def test_normal_startup_handoff(service, monkeypatch):
    from backend.services.automation_engine import AutomationEngine

    engine = AutomationEngine(hue=MagicMock(), hue_v2=MagicMock(), ws_manager=AsyncMock())
    service._automation = engine
    cap = MagicMock()
    monkeypatch.setattr(service, "_open_capture_async", AsyncMock(return_value=cap))
    await service.start()
    assert service.enabled and service._cap is cap
    assert engine._camera_service is None
    assert service.on_mode_change not in engine._on_mode_change_callbacks
    engine.set_camera_service(service)
    engine.register_on_mode_change(service.on_mode_change)
    engine._current_mode = "sleeping"
    await engine._dispatch_mode_change_if_current("sleeping", engine._mode_transition_revision)
    cap.release.assert_called_once()
    assert service._cap is None


@pytest.mark.parametrize("cancel", [False, True])
async def test_queued_release_survives_interrupted_wait(service, monkeypatch, cancel):
    loop = asyncio.get_running_loop()
    submit = loop.run_in_executor
    unblock = threading.Event()
    queued = asyncio.Event()
    cap = service._cap = MagicMock()
    service._enabled = True
    monkeypatch.setattr(camera, "CAP_OPEN_WATCHDOG_SECONDS", 2 if cancel else 0.01)

    with ThreadPoolExecutor(max_workers=1) as pool:
        busy = submit(pool, unblock.wait, 4)

        def enqueue(executor, fn, *args):
            future = submit(pool, fn, *args)
            queued.set()
            return future

        monkeypatch.setattr(loop, "run_in_executor", enqueue)
        operation = service.close() if cancel else service.on_mode_change("sleeping")
        task = asyncio.create_task(operation)
        try:
            await asyncio.wait_for(queued.wait(), 1)
            if cancel:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            else:
                await asyncio.wait_for(task, 1)
            assert service._cap is None
            cap.release.assert_not_called()
        finally:
            unblock.set()
            await busy
        await submit(pool, lambda: None)
    cap.release.assert_called_once()


@pytest.mark.parametrize("change", ["current", "sleep", "wake", "replace", "close", "saving"])
async def test_calibration_stays_with_original_capture(service, monkeypatch, change):
    loop = asyncio.get_running_loop()
    entered, resume = asyncio.Event(), threading.Event()
    initial, replacement = MagicMock(), MagicMock()
    initial.read.return_value = replacement.read.return_value = (True, object())
    service._cap = initial
    service._enabled = True
    service._last_zone = "couch"
    before = service._baseline_lux
    service._open_capture_async = AsyncMock(return_value=replacement)
    monkeypatch.setattr(camera, "_zone_weighted_lux", lambda *_: 100.0)

    def settle(seconds):
        if change != "saving" and not resume.is_set():
            loop.call_soon_threadsafe(entered.set)
            assert resume.wait(3)

    async def persist(key, value):
        if change == "saving":
            await service.on_mode_change("sleeping")
            await service.on_mode_change("working")

    save = AsyncMock(side_effect=persist)
    monkeypatch.setitem(sys.modules, "backend.api.routes.routines", SimpleNamespace(save_setting=save))
    monkeypatch.setattr(time, "sleep", settle)
    task = asyncio.create_task(service.calibrate_exposure())
    try:
        if change != "saving":
            await asyncio.wait_for(entered.wait(), 1)
        if change in ("sleep", "wake"):
            await service.on_mode_change("sleeping")
            if change == "wake":
                await service.on_mode_change("working")
        elif change == "replace":
            await service._recover_capture()
        elif change == "close":
            await service.close()
    finally:
        resume.set()
    result = await asyncio.wait_for(task, 2)
    replacement.set.assert_not_called()
    replacement.read.assert_not_called()
    assert not service._calibrating
    if change == "current":
        assert result["status"] == "ok" and service._baseline_lux == 100
        save.assert_awaited_once()
    else:
        assert result["status"] == "error"
        assert service._baseline_lux == before
        if change != "saving":
            save.assert_not_awaited()
            initial.read.assert_not_called()


async def test_sleep_releases_without_waiting_for_shared_workers(service, monkeypatch):
    """No other camera work needs to finish before the LED can go dark."""
    loop = asyncio.get_running_loop()
    submit = loop.run_in_executor
    unblock = threading.Event()
    cap = service._cap = MagicMock()
    service._enabled = True
    with ThreadPoolExecutor(max_workers=1) as pool:
        busy = submit(pool, unblock.wait, 5)
        monkeypatch.setattr(
            loop, "run_in_executor",
            lambda executor, fn, *args: submit(pool if executor is None else executor, fn, *args),
        )
        try:
            await asyncio.wait_for(service.on_mode_change("sleeping"), 1)
            assert service._paused and service._cap is None
            cap.release.assert_called_once_with()
            assert not busy.done()
        finally:
            unblock.set()
            await busy


async def test_manual_sleep_releases_before_persistence_and_survives_activity(service, monkeypatch):
    """A desktop report during the Sleep request must not reopen Latitude."""
    from datetime import datetime, timedelta

    import httpx

    from backend.api.routes.automation import camera_sleep
    from backend.services.automation_engine import AutomationEngine, TZ
    from backend.services.pc_agent.camera_sleep import CameraHandle, SleepGate

    engine = AutomationEngine(hue=MagicMock(), hue_v2=MagicMock(), ws_manager=AsyncMock())
    service._automation = engine
    service._enabled = True
    cap = service._cap = MagicMock()
    replacement = MagicMock()
    monkeypatch.setattr(service, "_open_capture_async", AsyncMock(return_value=replacement))
    engine.register_on_mode_change(service.on_mode_change)
    engine.set_camera_service(service)
    engine._apply_mode = AsyncMock()
    entered, resume = asyncio.Event(), asyncio.Event()

    async def delay_save():
        entered.set()
        await resume.wait()
        return True

    state = SimpleNamespace(automation=engine, bootstrap_ready=True)
    gate = SleepGate()

    async def refresh():
        reply = await camera_sleep(SimpleNamespace(app=SimpleNamespace(state=state)))
        url = "http://test/api/automation/camera-sleep"
        response = httpx.Response(200, content=reply.body, request=httpx.Request("GET", url))
        gate.poll(SimpleNamespace(get=lambda *a, **kw: response), url)
        return gate.current()

    awake = await refresh()
    assert awake is not None
    desktop = MagicMock()
    closed = threading.Event()
    desktop.release.side_effect = closed.set
    handle = CameraHandle(gate, awake, lambda: desktop)
    assert handle.isOpened()

    class Clock(datetime):
        offset = timedelta()

        @classmethod
        def now(cls, tz=None):
            return super().now(tz) + cls.offset

    monkeypatch.setattr("backend.services.automation_engine.datetime", Clock)
    monkeypatch.setattr(engine, "_persist_override_state", delay_save)
    task = asyncio.create_task(engine.set_manual_override("sleeping", source="api:test"))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        cap.release.assert_called_once_with()
        assert service._paused and service._cap is None
        assert await refresh() is None
        assert await asyncio.to_thread(closed.wait, 1)
        Clock.offset = timedelta(seconds=5.66)
        await engine.report_activity(
            "working", source="process", detected_at=Clock.now(tz=TZ).isoformat(),
            factors=[
                {"key": "device", "value": "desktop"},
                {"key": "idle", "value": 0.0},
                {"key": "input_idle_valid", "value": True},
                {"key": "trusted_input_idle", "value": 0.0},
                {"key": "trusted_input_valid", "value": True},
            ],
        )
    finally:
        handle.release()
        resume.set()
        assert await asyncio.wait_for(task, 2) is True
    assert await refresh() is None
    desktop.release.assert_called_once_with()
    engine._apply_mode.assert_awaited_once_with("sleeping", force_resend=True)
    assert engine.current_mode == "sleeping"
    assert service._paused and service._cap is None
    service._open_capture_async.assert_not_awaited()
    await engine.clear_override(source="api:test", user_requested_auto=True)
    assert await refresh() is not None
    assert not service._paused and service._cap is replacement
    service._open_capture_async.assert_awaited_once()


async def test_stuck_release_cannot_block_next_sleep(service, monkeypatch):
    """A superseded handle can wedge without monopolizing future closes."""
    entered = asyncio.Event()
    loop = asyncio.get_running_loop()
    resume = threading.Event()

    def stall():
        loop.call_soon_threadsafe(entered.set)
        resume.wait(5)

    old = service._cap = MagicMock()
    old.release.side_effect = stall
    service._enabled = True
    replacement = MagicMock()
    monkeypatch.setattr(service, "_open_capture_async", AsyncMock(return_value=replacement))
    task = asyncio.create_task(service.on_mode_change("sleeping"))
    try:
        await asyncio.wait_for(entered.wait(), 1)
        await service.on_mode_change("working")
        assert service._cap is replacement
        await asyncio.wait_for(service.on_mode_change("sleeping"), 1)
        replacement.release.assert_called_once_with()
        assert service._paused and service._cap is None
    finally:
        resume.set()
        await asyncio.wait_for(task, 2)
    old.release.assert_called_once_with()
