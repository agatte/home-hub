"""Offline boot and watchdog checks. No devices, database, downloads or signals."""
import asyncio
import sys
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call

import pytest

from backend.api.routes import camera as route, routines
from backend.services import camera_service as camera

pytestmark = pytest.mark.asyncio
_real_escalate = camera._escalate_camera_wedge_restart
_real_poll = camera.CameraService.poll_loop


@pytest.fixture
async def rig(monkeypatch):
    engine = MagicMock(current_mode="working", _camera_service=None)
    engine.set_camera_service.side_effect = lambda svc: setattr(engine, "_camera_service", svc)
    state = SimpleNamespace(
        camera_service=None, automation=engine, latitude_camera_configured=True,
        ws_manager=AsyncMock(), heartbeats=MagicMock(), source_trust=MagicMock(),
    )
    state.heartbeats.snapshot.return_value = []
    state.presence = MagicMock()
    state.presence.get_status.return_value = {}
    app = SimpleNamespace(state=state)
    cv = MagicMock(CAP_PROP_MODE=1, CAP_PROP_AUTO_EXPOSURE=2, CAP_PROP_EXPOSURE=3)
    monkeypatch.setitem(sys.modules, "cv2", cv)
    monkeypatch.setitem(sys.modules, "mediapipe", MagicMock())
    monkeypatch.setattr(camera, "MODEL_DIR", MagicMock())
    monkeypatch.setattr(camera.CameraService, "_download_model", MagicMock(side_effect=AssertionError))
    monkeypatch.setattr(camera.CameraService, "_verify_model", MagicMock(return_value=True))
    monkeypatch.setattr(camera.CameraService, "_initialize_yolo_authority", AsyncMock())
    monkeypatch.setattr(camera.CameraService, "poll_loop", AsyncMock())
    monkeypatch.setattr(camera, "_camera_lifecycle", asyncio.Lock())
    monkeypatch.setattr(camera, "_escalate_camera_wedge_restart", AsyncMock())
    monkeypatch.setattr(routines, "save_setting", AsyncMock())

    async def load(key):
        if key == "camera_enabled":
            return {"enabled": state.latitude_camera_configured}
        assert key == camera.LUX_CALIBRATION_SETTING_KEY
        return {"exposure_value": 125, "exposure_units": "v4l2_100us", "baseline_lux": 100}

    monkeypatch.setattr(routines, "load_setting", load)
    yield app, cv.VideoCapture
    if state.camera_service is not None:
        await state.camera_service.close()


async def status(app):
    return await route.get_status(SimpleNamespace(app=app))


async def ticks(app, monkeypatch, count=1, before=None):
    # Advance only this watchdog's sleep. Executor and cancellation stay real.
    delays = []

    async def sleep(delay):
        delays.append(delay)
        if len(delays) > count:
            raise asyncio.CancelledError
        if before is not None:
            await before(len(delays))

    clock = SimpleNamespace(**vars(asyncio))
    clock.sleep = sleep
    monkeypatch.setattr(camera, "asyncio", clock)
    with pytest.raises(asyncio.CancelledError):
        await camera.camera_watchdog_loop(app)
    return delays


@pytest.mark.parametrize("mode,configured,code", [
    ("sleeping", True, "camera_paused"),
    ("working", False, None),
])
async def test_no_service_during_privacy_hold(rig, monkeypatch, mode, configured, code):
    app, opening = rig
    app.state.automation.current_mode = mode
    app.state.latitude_camera_configured = configured
    await camera.start_camera_at_boot(app)
    report = await status(app)
    assert report["paused"] is (mode == "sleeping")
    assert report["startup_reason"] == code and not report["startup_recovered"]
    await ticks(app, monkeypatch, 4)
    opening.assert_not_called()
    app.state.ws_manager.broadcast.assert_not_awaited()
    camera._escalate_camera_wedge_restart.assert_not_awaited()


async def test_optional_brightness_read_failure_does_not_lose_the_camera(rig, monkeypatch, caplog):
    app, opening = rig
    loader = routines.load_setting

    async def fail_optional(key):
        if key == camera.LUX_CALIBRATION_SETTING_KEY:
            raise RuntimeError("private setting details")
        return await loader(key)

    monkeypatch.setattr(routines, "load_setting", fail_optional)
    await camera.start_camera_at_boot(app)
    report = await status(app)
    assert report["enabled"] and report["startup_reason"] is None
    assert not report["calibrated"] and report["brightness_reason"] == "setting_unavailable"
    assert "private setting details" not in str(report) + caplog.text
    assert opening.call_count == 1
    routines.save_setting.assert_not_awaited()


async def test_first_watchdog_check_then_normal_cadence(rig, monkeypatch):
    app, opening = rig
    opening.return_value.isOpened.return_value = False
    await camera.start_camera_at_boot(app)
    assert await ticks(app, monkeypatch, 2) == [15, 300, 300]
    assert opening.call_count == 3
    camera._escalate_camera_wedge_restart.assert_not_awaited()


async def test_held_start_does_not_consume_restart_budget(rig, monkeypatch):
    app, opening = rig
    held = AsyncMock(return_value={"status": "error", "code": "camera_paused"})
    monkeypatch.setattr(camera, "spawn_camera_service", held)
    await ticks(app, monkeypatch, 4)
    camera._escalate_camera_wedge_restart.assert_not_awaited()
    app.state.ws_manager.broadcast.assert_not_awaited()
    opening.assert_not_called()


async def test_queued_no_service_request_does_not_replace_new_owner(rig):
    app, opening = rig
    active = camera.CameraService(app.state.ws_manager, app.state.automation)
    active._enabled = True
    active._cap = MagicMock()
    async with camera._camera_lifecycle:
        request = asyncio.create_task(camera.spawn_camera_service(app, reason="watchdog_no_service"))
        await asyncio.sleep(0)
        app.state.camera_service = active
    await request
    assert app.state.camera_service is active and active.enabled
    opening.assert_not_called()


async def test_pending_driver_work_defers_early_attempt(rig, monkeypatch):
    app, opening = rig
    work = camera._capture_work_for(app.state.automation)
    pending = asyncio.get_running_loop().create_future()
    work.track(pending)
    try:
        await camera.start_camera_at_boot(app)
        assert (await status(app))["startup_reason"] == "camera_pending"
        assert await ticks(app, monkeypatch) == [15, 300]
        opening.assert_not_called()
        app.state.ws_manager.broadcast.assert_not_awaited()
    finally:
        pending.cancel()
        work.finish(pending)


async def test_reason_is_allowlisted(rig):
    app, _ = rig
    app.state.latitude_camera_startup_reason = "private raw driver details"
    report = await status(app)
    assert report["startup_reason"] is None
    assert "private" not in str(report)


async def test_boot_miss_recovers_without_claiming_brightness_or_observation(rig, monkeypatch):
    app, opening = rig
    missed, live = MagicMock(), MagicMock()
    missed.isOpened.return_value = False
    live.getBackendName.return_value = "V4L2"
    live.get.side_effect = {1: 0, 2: 3, 3: 250}.get
    live.set.return_value = False  # Keep the original refusal to restore exposure.
    opening.side_effect = [missed, live]
    await camera.start_camera_at_boot(app)
    before = await status(app)
    assert before["startup_reason"] == "camera_unavailable"
    assert not before["enabled"] and not before["startup_recovered"]
    missed.release.assert_called_once()
    assert await ticks(app, monkeypatch) == [15, 300]
    after = await status(app)
    assert after["enabled"] and after["startup_recovered"]
    assert after["startup_reason"] == before["startup_reason"]
    assert call(2, 1) in live.set.call_args_list  # Linux manual exposure was attempted.
    assert not after["calibrated"] and not after["presence_authority_ready"]
    assert app.state.camera_service is app.state.automation._camera_service
    assert app.state.presence.on_observation in app.state.camera_service._observation_callbacks
    assert opening.call_count == 2
    assert (await camera.set_camera_preference(app, False))["status"] == "ok"
    off = await status(app)
    assert off["startup_reason"] is None and not off["startup_recovered"]
    live.release.assert_called_once()


@pytest.mark.parametrize("case,reason", [
    ("dependency", "camera_dependency_unavailable"),
    ("model", "camera_model_unavailable"),
    ("unexpected", "camera_start_failed"),
    ("release", "camera_shutdown_unconfirmed"),
    ("ok", None),
])
async def test_boot_outcomes_use_fixed_codes_and_normal_interval(rig, monkeypatch, case, reason):
    app, opening = rig
    if case == "dependency":
        monkeypatch.setitem(sys.modules, "cv2", None)
    elif case == "model":
        camera.CameraService._verify_model.return_value = False
    elif case == "unexpected":
        monkeypatch.setattr(camera.CameraService, "start", AsyncMock(side_effect=RuntimeError("private")))
    elif case == "release":
        opening.return_value.isOpened.return_value = False
        opening.return_value.release.side_effect = RuntimeError("private")
    await camera.start_camera_at_boot(app)
    report = await status(app)
    work = camera._capture_work_for(app.state.automation)
    assert not work.pending, [future.done() for future in work.pending]
    assert report["startup_reason"] == reason and "private" not in str(report)
    assert report["enabled"] is (case == "ok")
    assert not report["startup_recovered"]
    assert await ticks(app, monkeypatch, 0) == [300]


@pytest.mark.parametrize("hold", ["sleep", "off", "recovered"])
async def test_early_check_respects_intervening_change(rig, monkeypatch, hold):
    app, opening = rig
    app.state.latitude_camera_startup_reason = "camera_unavailable"
    app.state.heartbeats.snapshot.return_value = [{"name": "camera", "age_seconds": 90}]
    load = routines.load_setting

    async def changed(key):
        result = await load(key)
        if hold == "sleep":
            app.state.automation.current_mode = "sleeping"
        elif hold == "off":
            app.state.latitude_camera_configured = False
        else:
            active = camera.CameraService(app.state.ws_manager, app.state.automation)
            active._enabled = True
            app.state.camera_service = active
        return result

    monkeypatch.setattr(routines, "load_setting", changed)
    assert await ticks(app, monkeypatch) == [15, 300]
    opening.assert_not_called()
    app.state.ws_manager.broadcast.assert_not_awaited()


async def test_cancelled_boot_releases_unpublished_handle(rig, monkeypatch):
    app, opening = rig
    monkeypatch.setattr(camera.CameraService, "_load_calibration", AsyncMock(side_effect=asyncio.CancelledError))
    with pytest.raises(asyncio.CancelledError):
        await camera.start_camera_at_boot(app)
    assert app.state.camera_service is None
    opening.return_value.release.assert_called_once()
    assert camera._capture_work_for(app.state.automation).confirmed


async def test_recovery_rebinds_lighting_and_opt_out_detaches_once(rig, monkeypatch):
    app, opening = rig
    missed = MagicMock()
    missed.isOpened.return_value = False
    opening.side_effect = [missed, MagicMock(), MagicMock()]
    await camera.start_camera_at_boot(app)
    assert app.state.camera_service is None
    # These consumers are constructed after the first startup attempt.
    transit = app.state.transit_lighting = MagicMock()
    desk = app.state.desk_exit_kitchen = MagicMock()
    await ticks(app, monkeypatch)
    recovered = app.state.camera_service
    assert recovered.enabled
    await camera.spawn_camera_service(app, reason="watchdog_stale_heartbeat")
    replacement = app.state.camera_service
    assert replacement.enabled and replacement is not recovered
    await camera.set_camera_preference(app, False)
    await camera.set_camera_preference(app, False)
    for target in transit, desk:
        assert target.set_camera_service.call_args_list == [
            call(recovered), call(None), call(replacement), call(None),
        ]


async def test_failed_replacement_drops_both_old_references(rig):
    app, opening = rig
    transit = app.state.transit_lighting = MagicMock()
    desk = app.state.desk_exit_kitchen = MagicMock()
    await camera.start_camera_at_boot(app)
    original = app.state.camera_service
    opening.return_value.isOpened.return_value = False
    result = await camera.spawn_camera_service(app, reason="watchdog_stale_heartbeat")
    assert result["status"] == "error"
    assert original._closed and app.state.camera_service is None
    for target in transit, desk:
        assert target.set_camera_service.call_args_list == [call(original), call(None)]


@pytest.mark.parametrize("active", [False, True])
async def test_reporting_contract_with_or_without_latitude(rig, monkeypatch, active):
    app, _ = rig
    if active:
        await camera.start_camera_at_boot(app)
    expected = {"desktop": "current", "latitude": "stale" if active else "unavailable"}
    reporting = MagicMock(return_value=expected)
    monkeypatch.setitem(
        sys.modules, "backend.services.camera_reporting", SimpleNamespace(reporting_status=reporting),
    )
    report = await status(app)
    assert report["reporting"] == expected
    assert report["configured"] is True and report["enabled"] is active
    reporting.assert_called_once_with(app.state)


async def test_missing_camera_software_does_not_break_status(rig, monkeypatch):
    app, _ = rig
    app.state.latitude_camera_startup_reason = "camera_dependency_unavailable"
    monkeypatch.setitem(sys.modules, "backend.services.camera_service", None)
    report = await status(app)
    assert report["startup_reason"] == "camera_dependency_unavailable"
    assert not report["enabled"]


async def test_status_preserves_privacy_warning_after_off_for_live_and_unpublished_work(rig):
    app, _ = rig
    await camera.start_camera_at_boot(app)
    assert not (await status(app))["shutdown_unconfirmed"]
    app.state.latitude_camera_configured = False
    assert (await status(app))["shutdown_unconfirmed"]
    await camera.set_camera_preference(app, False)
    assert not (await status(app))["shutdown_unconfirmed"]
    work = camera._capture_work_for(app.state.automation)
    closing = asyncio.get_running_loop().create_future()
    work.track(closing)
    assert (await status(app))["shutdown_unconfirmed"]
    closing.set_result(None)
    work.release_done(closing)
    assert not (await status(app))["shutdown_unconfirmed"]
    work.fail()
    assert (await status(app))["shutdown_unconfirmed"]


async def test_completed_release_before_callback_does_not_look_pending(rig, monkeypatch):
    app, _ = rig
    service = camera.CameraService(app.state.ws_manager, app.state.automation)
    cap = service._cap = MagicMock()
    loop = asyncio.get_running_loop()

    def already_done(executor, operation, handle):
        result = loop.create_future()
        result.set_result(operation(handle))
        return result

    monkeypatch.setattr(loop, "run_in_executor", already_done)
    assert await service.close()
    cap.release.assert_called_once()


async def test_pause_during_boot_cannot_become_a_failed_attempt(rig, monkeypatch):
    app, opening = rig

    async def pause(service):
        app.state.automation.current_mode = "sleeping"
        await service.on_mode_change("sleeping")

    monkeypatch.setattr(camera.CameraService, "_load_calibration", pause)
    await camera.start_camera_at_boot(app)
    report = await status(app)
    assert report["startup_reason"] == "camera_paused" and report["paused"]
    assert not report["startup_recovered"] and not report["enabled"]
    opening.return_value.release.assert_called_once()
    opening.return_value.read.assert_called_once()  # Original warm-up only.


async def test_timed_out_boot_keeps_one_worker_and_escalates_only_on_full_checks(rig, monkeypatch):
    app, opening = rig
    loop = asyncio.get_running_loop()
    entered, resume = asyncio.Event(), threading.Event()
    late = MagicMock()

    def stuck_open(_):
        loop.call_soon_threadsafe(entered.set)
        assert resume.wait(5)
        return late

    opening.side_effect = stuck_open
    monkeypatch.setattr(camera, "CAP_OPEN_WATCHDOG_SECONDS", 0.001)
    work = camera._capture_work_for(app.state.automation)
    attempts = []
    tick = 0

    async def record(*_):
        attempts.append(tick)

    async def advance(index):
        nonlocal tick
        tick = index

    camera._escalate_camera_wedge_restart.side_effect = record
    try:
        await camera.start_camera_at_boot(app)
        await asyncio.wait_for(entered.wait(), 1)
        assert app.state.latitude_camera_startup_reason == "camera_pending"
        assert await ticks(app, monkeypatch, 9, advance) == [15] + [300] * 9
        assert attempts == [4, 7]  # first check held, then three full checks per threshold
        opening.assert_called_once()
    finally:
        resume.set()
        async with asyncio.timeout(2):
            while work.pending:
                await asyncio.sleep(0.01)
    late.release.assert_called_once()
    late.read.assert_not_called()


@pytest.mark.parametrize("change", ["finished", "different", "sleep", "off"])
async def test_pending_checks_require_continuous_authority(rig, monkeypatch, change):
    app, opening = rig
    app.state.latitude_camera_startup_reason = "camera_pending"
    work = camera._capture_work_for(app.state.automation)
    original, other = (asyncio.get_running_loop().create_future() for _ in range(2))
    work.track(original)

    async def advance(index):
        if index == 4:
            if change in ("finished", "different"):
                original.set_result(None)
                work.finish(original)
                if change == "different":
                    work.track(other)
            elif change == "sleep":
                app.state.automation.current_mode = "sleeping"
            else:
                app.state.latitude_camera_configured = False

    try:
        await ticks(app, monkeypatch, 4, advance)
        camera._escalate_camera_wedge_restart.assert_not_awaited()
        assert opening.call_count == int(change == "finished")
    finally:
        for task in (original, other):
            task.cancel()
            work.finish(task)


@pytest.mark.parametrize("reason", ["stale", "dead"])
@pytest.mark.parametrize("change", ["enable", "healed", "off"])
async def test_queued_watchdog_revalidates_owner_and_reason(rig, monkeypatch, reason, change):
    app, opening = rig
    original, replacement = MagicMock(), MagicMock()
    opening.side_effect = [original, replacement, MagicMock()]
    await camera.start_camera_at_boot(app)
    old = app.state.camera_service
    old._enabled = reason != "dead"
    age = {"name": "camera", "age_seconds": 120 if reason == "stale" else 0}
    app.state.heartbeats.snapshot.return_value = [age]
    wait_for = asyncio.wait_for

    saving, proceed = asyncio.Event(), asyncio.Event()

    async def save(*_):
        saving.set()
        await proceed.wait()
        age["age_seconds"] = 0

    routines.save_setting.side_effect = save
    if change == "healed":
        await camera._camera_lifecycle.acquire()
    else:
        owner = asyncio.create_task(camera.set_camera_preference(app, change == "enable"))
        await wait_for(saving.wait(), 1)
    try:
        watchdog = asyncio.create_task(ticks(app, monkeypatch))
        await asyncio.sleep(0)
        # The watchdog may already be queued by the time the event loop returns.
        assert not watchdog.done()
        await asyncio.sleep(0)
    finally:
        if change == "healed":
            old._enabled = True
            age["age_seconds"] = 0
            camera._camera_lifecycle.release()
        else:
            proceed.set()
            assert (await owner)["status"] == "ok"
    await watchdog
    assert opening.call_count == (2 if change == "enable" else 1)
    if change == "off":
        assert app.state.camera_service is None
    elif change == "enable":
        assert app.state.camera_service._cap is replacement
        replacement.release.assert_not_called()
    else:
        assert app.state.camera_service is old
        original.release.assert_not_called()
    app.state.ws_manager.broadcast.assert_not_awaited()


@pytest.mark.parametrize("change", ["enabled", "sleep", "off", "saving"])
async def test_failure_notification_cannot_restart_after_owner_change(rig, monkeypatch, change):
    app, opening = rig
    opening.return_value.isOpened.return_value = False

    async def change_at_notification(*_):
        if app.state.ws_manager.broadcast.await_count == camera.CAMERA_WEDGE_RESTART_THRESHOLD:
            if change == "enabled":
                opening.return_value.isOpened.return_value = True
                await camera.set_camera_preference(app, True)
            elif change == "off":
                await camera.set_camera_preference(app, False)
            elif change == "saving":
                await camera._camera_lifecycle.acquire()
            else:
                app.state.automation.current_mode = "sleeping"

    app.state.ws_manager.broadcast.side_effect = change_at_notification
    try:
        await ticks(app, monkeypatch, camera.CAMERA_WEDGE_RESTART_THRESHOLD)
        assert app.state.ws_manager.broadcast.await_count == camera.CAMERA_WEDGE_RESTART_THRESHOLD
        camera._escalate_camera_wedge_restart.assert_not_awaited()
    finally:
        if camera._camera_lifecycle.locked():
            camera._camera_lifecycle.release()


@pytest.mark.parametrize("change", ["completed", "new_owner", "sleep", "saving"])
async def test_restart_revalidates_after_its_own_notice(rig, monkeypatch, change):
    app, _ = rig
    work = camera._capture_work_for(app.state.automation)
    pending = asyncio.get_running_loop().create_future()
    work.track(pending)
    fake_os = MagicMock()
    monkeypatch.setattr(camera, "os", fake_os)
    monkeypatch.setattr(routines, "load_setting", AsyncMock(return_value=None))
    clock = SimpleNamespace(**vars(asyncio))
    clock.sleep = AsyncMock()
    monkeypatch.setattr(camera, "asyncio", clock)

    async def change_during_broadcast(*_):
        if change == "completed":
            pending.set_result(None)
            work.finish(pending)
        if change == "new_owner":
            app.state.camera_service = camera.CameraService(app.state.ws_manager, app.state.automation)
        if change == "sleep":
            app.state.automation.current_mode = "sleeping"
        if change == "saving":
            await camera._camera_lifecycle.acquire()

    app.state.ws_manager.broadcast.side_effect = change_during_broadcast
    try:
        assert await _real_escalate(app, "synthetic") is False
        fake_os.kill.assert_not_called()
        fake_os._exit.assert_not_called()
        routines.save_setting.assert_not_awaited()
    finally:
        if camera._camera_lifecycle.locked():
            camera._camera_lifecycle.release()
        pending.cancel()
        work.finish(pending)


async def test_four_polls_share_one_timed_out_open_and_resume_after_release(rig, monkeypatch):
    app, opening = rig
    service = app.state.camera_service = camera.CameraService(app.state.ws_manager, app.state.automation)
    service._enabled = True
    late, replacement = MagicMock(), MagicMock()
    unblock = threading.Event()
    attempts = []

    def open_driver(index):
        attempts.append(index)
        assert unblock.wait(5)
        return late

    opening.side_effect = open_driver
    monkeypatch.setattr(camera, "CAP_OPEN_WATCHDOG_SECONDS", 0.001)
    clock = SimpleNamespace(**vars(asyncio))
    clock.sleep = AsyncMock(side_effect=[None] * 4 + [asyncio.CancelledError()])
    monkeypatch.setattr(camera, "asyncio", clock)
    try:
        await _real_poll(service)
        assert clock.sleep.await_count == 5
        assert len(service._capture_work.pending) == 1
        assert service._cap is None
        assert not await service._replace_capture()
        assert len(service._capture_work.pending) == 1
        # No registered heartbeat yet. The same outstanding open must
        # still reach the normal watchdog limit without another open.
        await ticks(app, monkeypatch, camera.CAMERA_WEDGE_RESTART_THRESHOLD + 1)
        camera._escalate_camera_wedge_restart.assert_awaited_once()
        assert len(service._capture_work.pending) == 1
    finally:
        unblock.set()
        async with asyncio.timeout(2):
            while service._capture_work.pending:
                await asyncio.sleep(0.01)
    assert attempts == [0]
    late.release.assert_called_once()
    late.read.assert_not_called()
    opening.side_effect = None
    opening.return_value = replacement
    monkeypatch.setattr(camera, "CAP_OPEN_WATCHDOG_SECONDS", 2)
    await service._recover_capture()
    assert service._cap is replacement
    replacement.read.assert_called_once()  # Existing warm-up
    assert opening.call_count == 2


async def test_restart_still_respects_cooldown(rig, monkeypatch):
    from datetime import datetime, timezone

    app, _ = rig
    fake_os = MagicMock()
    monkeypatch.setattr(camera, "os", fake_os)
    monkeypatch.setattr(routines, "load_setting", AsyncMock(return_value={
        "at": datetime.now(timezone.utc).isoformat(),
    }))
    assert await _real_escalate(app, "synthetic") is False
    fake_os.kill.assert_not_called()
    fake_os._exit.assert_not_called()
    app.state.ws_manager.broadcast.assert_not_awaited()
    routines.save_setting.assert_not_awaited()


@pytest.mark.parametrize("change", ["healed", "sleep", "wake", "revoked", "stale", "off", "manual"])
async def test_revalidate_after_emotion_detach(rig, monkeypatch, change):
    from backend.services.personality.emotion_service import EmotionService

    app, opening = rig
    state = app.state
    original, second = MagicMock(), MagicMock()
    opening.side_effect = [original, second, MagicMock()]
    await camera.start_camera_at_boot(app)
    service = state.camera_service
    service._face_landmarker = MagicMock()
    emotion = state.emotion_service = EmotionService(None, None, service, None)
    monkeypatch.setattr(emotion, "_load_bias", AsyncMock())
    monkeypatch.setattr(emotion, "poll_loop", asyncio.Event().wait)
    await emotion.start(True)
    callbacks = list(service._blendshape_callbacks)
    assert len(callbacks) == 1
    age = {"name": "camera", "age_seconds": 120}
    state.heartbeats.snapshot.return_value = [age]
    state.automation.deregister_on_mode_change.reset_mock()
    entered, resume = asyncio.Event(), asyncio.Event()
    bind = emotion.replace_camera

    async def hold_detach(target):
        await bind(target)
        if target is None:
            entered.set()
            await resume.wait()

    monkeypatch.setattr(emotion, "replace_camera", hold_detach)
    monkeypatch.setattr(camera.CameraService, "_init_face_landmarker", lambda svc: setattr(svc, "_face_landmarker", MagicMock()))
    manual = change in ("off", "manual")
    job = asyncio.create_task(
        camera.set_camera_preference(app, change == "manual") if manual else ticks(app, monkeypatch)
    )
    try:
        try:
            await asyncio.wait_for(entered.wait(), 2)
            if change in ("sleep", "wake"):
                state.automation.current_mode = "sleeping"
                await service.on_mode_change("sleeping")
                if change == "wake":
                    state.automation.current_mode = "working"
                    await service.on_mode_change("working")
            elif change != "stale":
                age["age_seconds"] = 0
            if change == "revoked":
                await emotion.set_enabled(False)
        finally:
            resume.set()
            result = await asyncio.wait_for(job, 2)

        if manual:
            assert result["status"] == "ok"
        if change in ("stale", "off", "manual"):
            assert service._closed and state.camera_service is not service
            original.release.assert_called_once()
            assert emotion._camera is state.camera_service
            if change == "off":
                assert state.camera_service is None and opening.call_count == 1
            else:
                assert state.camera_service._cap is second and opening.call_count == 2
                assert state.camera_service._emotion_enabled
            if change == "stale":
                state.ws_manager.broadcast.assert_awaited_once()
            return

        assert opening.call_count == (2 if change == "wake" else 1)
        assert state.camera_service is service and not service._closed
        assert service._paused is (change == "sleep")
        assert service._cap is (None if change == "sleep" else second if change == "wake" else original)
        assert emotion._camera is service
        assert service._emotion_enabled is (change != "revoked")
        assert service._blendshape_callbacks == callbacks
        state.automation.deregister_on_mode_change.assert_not_called()
        state.ws_manager.broadcast.assert_not_awaited()
        camera._escalate_camera_wedge_restart.assert_not_awaited()
    finally:
        await emotion.close()
