"""Offline HTTP contract for Latitude calibration. No camera or settings store."""
import asyncio
import sys
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import FastAPI

from backend.api.routes import camera
from backend.services.camera_service import ZONE_HYSTERESIS_SECONDS, CameraService

PATH = "/api/camera/calibrate"


@pytest.fixture
def service():
    svc = CameraService(AsyncMock(), SimpleNamespace(current_mode="working"))
    svc._enabled = True
    svc._last_zone = "couch"
    svc._cap = MagicMock()
    svc._cap.isOpened.return_value = True
    return svc


async def post(service):
    return await camera_request(service, "POST", PATH, json={})


async def camera_request(service, method, path, *, state=None, **kwargs):
    app = FastAPI()
    app.include_router(camera.router)
    app.dependency_overrides[camera.require_api_key] = lambda: None
    app.state.camera_service = service
    for key, value in (state or {}).items():
        setattr(app.state, key, value)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        return await client.request(method, path, **kwargs)


def check_error(response, status, code):
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"code", "detail"}
    assert body["code"] == code
    assert body["detail"] and "private" not in response.text


@pytest.mark.parametrize("code", [
    "camera_disabled", "camera_paused", "exposure_restoring", "calibration_busy",
    "couch_required", "camera_unavailable",
])
async def test_refusal_preserves_baseline_and_never_starts_sweep(service, code):
    cap = service._cap
    service._calibrated = True
    service._baseline_lux = 101
    service._calibrate_exposure_sync = MagicMock()
    if code == "camera_disabled":
        service._enabled = False
    elif code == "camera_paused":
        service._paused = True
        service._cap = None  # Sleep releases the handle.
    elif code == "exposure_restoring":
        service._restoring_revision = service._capture_revision
    elif code == "calibration_busy":
        service._calibrating = True
    elif code == "couch_required":
        service._last_zone = None
    else:
        cap.isOpened.return_value = False
    check_error(await post(service), 503 if code == "camera_unavailable" else 409, code)
    service._calibrate_exposure_sync.assert_not_called()
    cap.read.assert_not_called()
    cap.set.assert_not_called()
    assert service._calibrated and service._baseline_lux == 101


async def test_sleep_before_pause_callback_does_not_touch_handle(service):
    service._automation.current_mode = "sleeping"
    check_error(await post(service), 409, "camera_paused")
    assert not service._cap.mock_calls


@pytest.mark.parametrize("code, status", [
    ("camera_changed", 409), ("measurement_failed", 503),
    ("exposure_unavailable", 503), ("exposure_rejected", 503),
    ("restore_failed", 503), ("exposure_out_of_range", 422),
    ("private", 500), (None, 500),
])
async def test_only_fixed_errors_reach_client(service, code, status):
    service.calibrate_exposure = AsyncMock(return_value={
        "status": "error", "code": code, "detail": "private driver text",
    })
    check_error(await post(service), status, code if status != 500 else "calibration_failed")


async def test_unexpected_failure_is_sanitized_and_cancellation_propagates(service):
    service.calibrate_exposure = AsyncMock(side_effect=RuntimeError("private"))
    check_error(await post(service), 500, "calibration_failed")
    service.calibrate_exposure.side_effect = asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        await post(service)


async def test_save_failure_then_retry(service, monkeypatch):
    from backend.api.routes import routines

    measured = {"status": "ok", "measured_lux": 93.0, "exposure_value": -6.0}
    service._calibrate_exposure_sync = lambda *_: measured.copy()
    save = AsyncMock(side_effect=RuntimeError("private storage error"))
    monkeypatch.setattr(routines, "save_setting", save)
    check_error(await post(service), 500, "save_failed")
    assert not service._calibrated and not service._calibrating
    save.side_effect = None
    response = await post(service)
    assert response.status_code == 200
    assert response.json() == {**measured, "zone_sampled": "couch"}
    assert service._calibrated and service._baseline_lux == 93.0
    assert save.await_count == 2


async def test_unlocalized_return_does_not_supply_a_couch_baseline(service, monkeypatch):
    from backend.api.routes import routines

    service._last_zone = None
    service._apply_zone_hysteresis(None, present_observed=True)
    service._apply_zone_hysteresis(None, present_observed=False)
    service._capture_gap("no frame result")
    refused = await service.calibrate_exposure()
    # Non-HTTP callers also need a reason, otherwise remediation can report
    # "recalibrated" for an unsuccessful attempt.
    assert refused["detail"] and refused["code"] == "couch_required"
    service._apply_zone_hysteresis("couch", present_observed=True)
    check_error(await post(service), 409, "couch_required")
    service._cap.read.assert_not_called()
    service._candidate_zone_since -= timedelta(seconds=ZONE_HYSTERESIS_SECONDS)
    service._apply_zone_hysteresis("couch", present_observed=True)
    service._calibrate_exposure_sync = lambda *_: {
        "status": "ok", "measured_lux": 100.0, "exposure_value": -6.0,
    }
    save = AsyncMock()
    monkeypatch.setattr(routines, "save_setting", save)
    assert (await post(service)).status_code == 200
    assert save.await_args.args[1]["zone_sampled"] == "couch"


@pytest.mark.parametrize("condition", [
    "uncalibrated", "paused", "disabled", "no_baseline", "future", "stale",
    "negative", "wrong_room", "bright", "dark",
])
async def test_status_matches_camera_input_to_lighting(
    service, condition, mock_hue, mock_hue_v2, mock_ws,
):
    from backend.services.automation_engine import AutomationEngine
    from backend.services.light_state_calculator import LUX_STALE_SECONDS, lux_to_multiplier

    engine = AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)
    engine.set_camera_service(service)
    service._calibrated = condition != "uncalibrated"
    service._paused = condition == "paused"
    service._enabled = condition != "disabled"
    if condition == "wrong_room":
        service.room = "bedroom"
    service._baseline_lux = None if condition in ("uncalibrated", "no_baseline") else 100
    service._ema_lux = {"negative": -1, "dark": 0}.get(condition, 220)
    age = {"stale": LUX_STALE_SECONDS + 5, "future": -60}.get(condition, 1)
    service._last_lux_update = datetime.now(timezone.utc) - timedelta(seconds=age)
    ema, baseline = engine._read_fresh_camera_lux()
    if condition in {"bright", "dark"}:
        expected = lux_to_multiplier(ema, baseline)
        assert expected != 1.0
    else:
        assert (ema, baseline) == (None, None)
        expected = 1.0
    response = await camera_request(service, "GET", "/api/camera/status")
    assert response.status_code == 200
    assert response.json()["current_multiplier"] == expected
    assert response.json()["brightness_fresh"] == (condition in {
        "uncalibrated", "no_baseline", "bright", "dark",
    })


@pytest.mark.parametrize("zone, seen, age, allowed", [
    ("couch", True, 2, True), ("couch", True, 8, True),
    ("couch", True, 8.02, False), ("couch", True, -0.039, False),
    ("couch", False, 1, False), (None, True, 1, False),
    (None, None, None, False),
])
async def test_manual_sweep_requires_recent_latitude_localization(
    service, monkeypatch, zone, seen, age, allowed,
):
    from backend.api.routes import routines
    from backend.services.presence_fusion import PresenceReading

    service._calibrated = True
    service._baseline_lux = 90
    service._calibrate_exposure_sync = MagicMock(return_value={
        "status": "ok", "measured_lux": 100.0, "exposure_value": -6.0,
    })
    save = AsyncMock()
    monkeypatch.setattr(routines, "save_setting", save)
    now = datetime.now(timezone.utc)
    monkeypatch.setattr(camera, "datetime", SimpleNamespace(now=lambda tz: now))
    latitude = None if age is None else PresenceReading(
        source="latitude", captured_at=now - timedelta(seconds=age),
        zone=zone, face_present=seen, detection_source="yolo",
    )
    readings = {
        "latitude": latitude,
        "desktop": PresenceReading(source="desktop", captured_at=now, zone="desk", face_present=True),
    }
    presence = SimpleNamespace(get_source_reading=readings.get)
    reply = await camera_request(service, "POST", PATH, state={"presence": presence})
    if allowed:
        assert reply.status_code == 200
        save.assert_awaited_once()
    else:
        check_error(reply, 409, "couch_required")
        save.assert_not_awaited()
        service._calibrate_exposure_sync.assert_not_called()
        assert service._calibrated and service._baseline_lux == 90
    service._paused = True
    check_error(await camera_request(service, "POST", PATH, state={"presence": presence}),
                409, "camera_paused")


async def test_camera_before_first_frame_does_not_report_darkness(service):
    service._last_lux_update = None
    response = await camera_request(service, "GET", "/api/camera/status")
    assert response.json()["brightness_fresh"] is False


@pytest.mark.parametrize("code,status", [
    ("camera_unavailable", 200), ("camera_paused", 200),
    ("camera_dependency_unavailable", 200), ("camera_shutdown_unconfirmed", 200),
    ("camera_preference_failed", 500), ("camera_change_failed", 500),
])
async def test_toggle_safe_failure_codes(monkeypatch, code, status):
    from backend.api.routes import routines
    from backend.services import camera_service as module

    monkeypatch.setattr(module, "_camera_lifecycle", asyncio.Lock())
    save = AsyncMock()
    monkeypatch.setattr(routines, "save_setting", save)
    engine = MagicMock(current_mode="sleeping" if code == "camera_paused" else "working")
    state = {"automation": engine, "ws_manager": AsyncMock()}
    active = None
    enabled = code not in {"camera_shutdown_unconfirmed", "camera_preference_failed"}
    # Ensure even an unexpected attempt to start cannot open hardware.
    monkeypatch.setitem(sys.modules, "cv2", None)
    if code == "camera_preference_failed":
        save.side_effect = RuntimeError("private persistence error")
    elif code == "camera_shutdown_unconfirmed":
        active = MagicMock(close=AsyncMock(side_effect=RuntimeError("private close error")))
    elif code == "camera_change_failed":
        monkeypatch.setattr(module, "_replace_camera", AsyncMock(side_effect=RuntimeError("private")))
    elif code == "camera_unavailable":
        inactive = MagicMock(enabled=False, start=AsyncMock(), close=AsyncMock())
        monkeypatch.setattr(module, "CameraService", MagicMock(return_value=inactive))
    response = await camera_request(
        active, "POST", "/api/camera/enable", state=state, json={"enabled": enabled},
    )
    assert response.status_code == status
    data = response.json()
    assert data["status"] == "error" and data["code"] == code
    assert data["detail"] and "private" not in response.text
    save.assert_awaited_once_with("camera_enabled", {"enabled": enabled})
    if active:
        active.close.assert_awaited_once()


async def test_toggle_preserves_accepted_result(monkeypatch):
    from backend.services import camera_service as module

    accepted = {"status": "ok", "enabled": True, "detail": "Camera enabled"}
    operation = AsyncMock(return_value=accepted)
    monkeypatch.setattr(module, "set_camera_preference", operation)
    response = await camera_request(None, "POST", "/api/camera/enable", json={"enabled": True})
    assert response.status_code == 200 and response.json() == accepted
    operation.assert_awaited_once()


@pytest.mark.parametrize("configured,mode,status,code", [
    (True, "sleeping", 409, "camera_paused"),
    (True, "working", 503, "camera_unavailable"),
    (False, "sleeping", 409, "camera_disabled"),
    (None, "working", 409, "camera_disabled"),
])
async def test_calibrate_without_service(configured, mode, status, code):
    state = {
        "latitude_camera_configured": configured,
        "automation": SimpleNamespace(current_mode=mode),
    }
    check_error(await camera_request(None, "POST", PATH, state=state), status, code)


@pytest.fixture
def switches(monkeypatch):
    from backend.api.routes import routines
    from backend.services import camera_service as module

    monkeypatch.setattr(module, "_camera_lifecycle", asyncio.Lock())
    monkeypatch.setattr(routines, "save_setting", AsyncMock())
    monkeypatch.setitem(sys.modules, "cv2", None)
    engine = MagicMock(current_mode="working")
    app = FastAPI()
    app.include_router(camera.router)
    app.dependency_overrides[camera.require_api_key] = lambda: None
    app.state.automation = engine
    app.state.ws_manager = AsyncMock()
    app.state.camera_service = svc = CameraService(app.state.ws_manager, engine)
    svc._enabled = True
    svc._cap = MagicMock()

    async def toggle(enabled=False):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
        ) as client:
            reply = await client.post("/api/camera/enable", json={"enabled": enabled})
        assert reply.status_code == 200
        assert "private" not in reply.text
        assert app.state.latitude_camera_configured is enabled
        return reply.json()

    return app, svc, toggle


def assert_unconfirmed(reply):
    assert reply["status"] == "error"
    assert reply["code"] == "camera_shutdown_unconfirmed"


@pytest.mark.parametrize("path", ["off", "sleep", "recovery", "startup", "exception", "boot"])
async def test_failed_driver_release_is_not_a_confirmed_stop(switches, monkeypatch, path):
    app, svc, toggle = switches
    cap = svc._cap
    cap.release.side_effect = RuntimeError("private driver error")
    if path == "sleep":
        await svc.on_mode_change("sleeping")
        assert svc._paused and svc._cap is None
    elif path == "recovery":
        svc._open_capture = MagicMock(return_value=None)
        await svc._recover_capture()
    elif path in {"startup", "exception", "boot"}:
        app.state.camera_service = None

        async def failed_start(camera):
            camera._capture_revision += 1
            camera._cap = cap
            if path == "exception":
                raise RuntimeError("private startup failure")

        monkeypatch.setattr(CameraService, "_start_capture", failed_start)
        svc._enabled = False
        svc._cap = None
        if path in {"startup", "exception"}:
            assert_unconfirmed(await toggle(True))
        else:
            await svc.start()  # Boot only publishes a successfully started service.
    assert_unconfirmed(await toggle())
    assert_unconfirmed(await toggle())
    assert not svc.enabled and svc._cap is None
    cap.release.assert_called_once_with()
    cap.read.assert_not_called()


@pytest.mark.parametrize("path", ["off", "sleep", "recovery"])
async def test_pending_release_then_late_success(switches, monkeypatch, path):
    from backend.services import camera_service as module

    app, svc, toggle = switches
    cap = svc._cap
    loop = asyncio.get_running_loop()
    entered = asyncio.Event()
    resume = threading.Event()

    def release():
        loop.call_soon_threadsafe(entered.set)
        assert resume.wait(4)

    cap.release.side_effect = release
    monkeypatch.setattr(module, "CAP_OPEN_WATCHDOG_SECONDS", 0.05)
    if path == "recovery":
        svc._open_capture = MagicMock(return_value=None)
    action = {"off": toggle, "sleep": lambda: svc.on_mode_change("sleeping"),
              "recovery": svc._recover_capture}[path]
    task = asyncio.create_task(action())
    try:
        await asyncio.wait_for(entered.wait(), 1)
        assert svc._cap is None
        if path == "sleep":
            assert svc._paused
            assert_unconfirmed(await asyncio.wait_for(toggle(), 1))
        result = await asyncio.wait_for(task, 1)
        if path == "off":
            assert_unconfirmed(result)
        assert_unconfirmed(await toggle())
    finally:
        resume.set()
        await task
    # A late successful completion clears only its own uncertainty.
    await wait_for_capture_cleanup(svc)
    assert (await toggle())["status"] == "ok"
    assert app.state.camera_service is None
    cap.release.assert_called_once_with()
    cap.read.assert_not_called()


async def test_clean_sleep_allows_confirmed_off(switches):
    _, svc, toggle = switches
    cap = svc._cap
    await svc.on_mode_change("sleeping")
    assert (await toggle())["status"] == "ok"
    cap.release.assert_called_once_with()


async def wait_for_capture_cleanup(svc):
    async with asyncio.timeout(2):
        while svc._capture_work.pending:
            await asyncio.sleep(0.01)


@pytest.mark.parametrize("failed", [True, False])
async def test_late_open_stays_unconfirmed_until_its_own_release(switches, monkeypatch, failed):
    from backend.services import camera_service as module

    _, svc, toggle = switches
    original = svc._cap
    late = MagicMock()
    opening, releasing = asyncio.Event(), asyncio.Event()
    finish_open, finish_release = threading.Event(), threading.Event()
    loop = asyncio.get_running_loop()

    def delayed_open():
        loop.call_soon_threadsafe(opening.set)
        assert finish_open.wait(4)
        return late

    def delayed_release():
        loop.call_soon_threadsafe(releasing.set)
        assert finish_release.wait(4)
        if failed:
            raise RuntimeError("private late release error")

    svc._open_capture = delayed_open
    late.release.side_effect = delayed_release
    monkeypatch.setattr(module, "CAP_OPEN_WATCHDOG_SECONDS", 0.05)
    recovery = asyncio.create_task(svc._recover_capture())
    try:
        await asyncio.wait_for(opening.wait(), 1)
        await asyncio.wait_for(recovery, 1)
        assert_unconfirmed(await toggle())
        finish_open.set()
        await asyncio.wait_for(releasing.wait(), 1)
        assert_unconfirmed(await toggle())
    finally:
        finish_open.set()
        finish_release.set()
        await recovery
    await wait_for_capture_cleanup(svc)
    if failed:
        assert_unconfirmed(await toggle())
    else:
        assert (await toggle())["status"] == "ok"
    original.release.assert_called_once_with()
    late.release.assert_called_once_with()
    late.read.assert_not_called()


@pytest.mark.parametrize("failure", ["closed", "inspect", "setter", "invalidated"])
@pytest.mark.parametrize("release_fails", [False, True])
async def test_unreturned_capture_released_on_open_worker(
    switches, monkeypatch, caplog, failure, release_fails,
):
    _, svc, toggle = switches
    svc._cap = None
    cap = MagicMock()
    threads = []

    def construct(index):
        threads.append(threading.get_ident())
        return cap

    def release():
        threads.append(threading.get_ident())
        if release_fails:
            raise RuntimeError("private release details")

    def configure(prop, value):
        if failure == "setter":
            raise RuntimeError("private property details")
        if failure == "invalidated":
            svc._paused = True
        return True

    monkeypatch.setitem(sys.modules, "cv2", MagicMock(VideoCapture=construct))
    cap.isOpened.return_value = failure != "closed"
    if failure == "inspect":
        cap.isOpened.side_effect = RuntimeError("private inspection details")
    cap.set.side_effect = configure
    cap.release.side_effect = release
    assert await svc._open_capture_async() is None
    reply = await toggle()
    if release_fails:
        assert_unconfirmed(reply)
    else:
        assert reply["status"] == "ok"
    cap.read.assert_not_called()
    cap.release.assert_called_once_with()
    assert threads[0] == threads[1] != threading.get_ident()
    assert "private" not in caplog.text


async def test_unsupported_setters_and_warmup_miss_still_hand_off(switches, monkeypatch, caplog):
    _, svc, toggle = switches
    svc._cap = None
    cap = MagicMock()
    monkeypatch.setitem(sys.modules, "cv2", MagicMock(VideoCapture=MagicMock(return_value=cap)))
    cap.isOpened.return_value = True
    cap.set.return_value = False
    cap.read.side_effect = RuntimeError("private warmup details")
    svc._cap = await svc._open_capture_async()
    assert svc._cap is cap
    assert cap.set.call_count == 4
    cap.read.assert_called_once_with()
    cap.release.assert_not_called()
    assert (await toggle())["status"] == "ok"
    cap.release.assert_called_once_with()
    assert "private" not in caplog.text


@pytest.mark.parametrize("current_fails", [False, True])
async def test_past_release_failure_does_not_decide_watchdog_replacement(
    switches, monkeypatch, current_fails,
):
    from backend.services.camera_service import spawn_camera_service

    app, original, toggle = switches
    first = original._cap
    first.release.side_effect = RuntimeError("private old release failure")
    assert_unconfirmed(await toggle())

    opened = []

    async def start(camera):
        camera._enabled = True
        camera._cap = MagicMock()
        opened.append(camera._cap)

    monkeypatch.setattr(CameraService, "start", start)
    monkeypatch.setattr(CameraService, "poll_loop", AsyncMock())
    assert (await toggle(True))["status"] == "ok"
    current = opened[0]
    if current_fails:
        current.release.side_effect = RuntimeError("private current release failure")
    result = await spawn_camera_service(app, reason="watchdog_stale_heartbeat")
    if current_fails:
        assert_unconfirmed(result)
        assert len(opened) == 1
    else:
        assert result["status"] == "ok"
        assert len(opened) == 2 and app.state.camera_service._cap is opened[1]
    # Off still cannot vouch for the first handle, even after a clean replacement.
    assert_unconfirmed(await toggle())
    first.release.assert_called_once_with()
    for handle in opened:
        handle.release.assert_called_once_with()
