"""Per-handle lux restoration using fake cameras and an in-memory setting."""

import asyncio
import sys
import threading
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services import camera_service as camera

pytestmark = pytest.mark.asyncio
SAVED = {"exposure_value": 120, "exposure_units": "v4l2_100us", "baseline_lux": 100}


def handle(backend="V4L2"):
    cap = MagicMock()
    cap.getBackendName.return_value = backend
    values = {1: 3, 2: 250, 3: 0}
    cap.get.side_effect = values.get

    def set_value(key, value):
        values[key] = value
        return True

    cap.set.side_effect = set_value
    return cap


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setattr(camera.settings, "CAMERA_SHADOW_BAKEOFF_ENABLED", False)
    monkeypatch.setitem(sys.modules, "cv2", SimpleNamespace(
        CAP_PROP_AUTO_EXPOSURE=1, CAP_PROP_EXPOSURE=2, CAP_PROP_MODE=3,
    ))
    load = AsyncMock(return_value=SAVED)
    monkeypatch.setitem(sys.modules, "backend.api.routes.routines", SimpleNamespace(load_setting=load))
    svc = camera.CameraService(AsyncMock(), SimpleNamespace(current_mode="working"))
    svc._cap = handle()
    svc._enabled = True
    return svc, load


def stale(svc):
    svc._calibrated = True
    svc._baseline_lux = 94
    svc._exposure_value = 9
    svc._last_ambient_lux = 14
    svc._ema_lux = 15
    svc._last_lux_update = datetime.now(timezone.utc)


def assert_clear(svc):
    assert svc._last_ambient_lux == 0.0
    assert not svc._calibrated
    assert svc._baseline_lux is svc._exposure_value is None
    assert svc._ema_lux is svc._last_lux_update is None


@pytest.mark.parametrize("config", [
    {"exposure_value": -8, "baseline_lux": 100},
    {"exposure_value": 120, "baseline_lux": 100},
    {**SAVED, "exposure_units": "unknown"},
    {**SAVED, "baseline_lux": float("nan")},
    {**SAVED, "baseline_lux": 0},
    {**SAVED, "baseline_lux": True},
    {**SAVED, "exposure_value": -8},
    None,
])
async def test_incompatible_setting_never_programs_v4l2(service, config):
    svc, load = service
    stale(svc)
    load.return_value = config
    await svc._load_calibration()
    svc._cap.set.assert_not_called()
    assert_clear(svc)


@pytest.mark.parametrize("config,reason", [
    ({}, "not_calibrated"),
    ({"exposure_value": -7, "baseline_lux": 90}, "exposure_incompatible"),
    ({**SAVED, "baseline_lux": 0}, "baseline_invalid"),
    (SAVED, "exposure_unverified"),
])
async def test_reports_why_brightness_is_off_and_clears_on_success(service, config, reason):
    svc, load = service
    svc._cap.set.side_effect = lambda *_: False
    load.return_value = config
    await svc._load_calibration()
    assert svc.get_status()["brightness_reason"] == reason
    assert_clear(svc)
    svc._cap = handle()
    load.return_value = SAVED
    await svc._load_calibration()
    assert svc.get_status()["brightness_reason"] is None
    assert svc._calibrated


async def test_legacy_units_remain_specific_to_legacy_driver(service):
    svc, load = service
    svc._cap = handle("DSHOW")
    await svc._load_calibration()
    svc._cap.set.assert_not_called()
    load.return_value = {"exposure_value": -8, "baseline_lux": 90}
    await svc._load_calibration()
    assert svc._calibrated
    assert svc._cap.get(2) == -8


@pytest.mark.parametrize("path", ["wake", "watchdog", "poll"])
async def test_restore_each_handle_and_discard_previous_sample(service, path):
    svc, load = service
    svc._enabled = False
    await svc._load_calibration()
    assert svc._calibrated and svc._cap.get(2) == 120
    svc._enabled = True
    svc._update_ema_lux(15)
    refused, good = handle(), handle()
    refused.set.side_effect = lambda *_: False
    svc._open_capture_async = AsyncMock(side_effect=[refused, None, good])
    if path == "wake":
        await svc.on_mode_change("sleeping")
        assert_clear(svc)
        await svc.on_mode_change("working")
    elif path == "watchdog":
        await svc._recover_capture()
    else:
        svc._cap = None
        assert await svc._replace_capture()
    assert svc._cap is refused and refused.set.called
    assert_clear(svc)
    assert not await svc._replace_capture()
    assert_clear(svc)
    assert await svc._replace_capture()
    assert svc._cap is good and good.get(2) == 120 and svc._calibrated
    assert svc._baseline_lux == 100
    assert svc._ema_lux is svc._last_lux_update is None
    svc._update_ema_lux(70)
    assert svc.ema_lux == 70
    load.assert_awaited_once()


@pytest.mark.parametrize("interrupt", ["sleep", "close", "replace", "cancel", "timeout"])
async def test_interrupted_restore_cannot_publish_late_result(service, monkeypatch, interrupt):
    from backend.services import camera_exposure

    svc, _ = service
    await svc._load_calibration()
    old, fresh = handle(), handle()
    svc._open_capture_async = AsyncMock(side_effect=[old, fresh])
    entered, resume, done = asyncio.Event(), threading.Event(), asyncio.Event()
    loop = asyncio.get_running_loop()

    def delayed(cap, exposure, current):
        if cap is old:
            loop.call_soon_threadsafe(entered.set)
            assert resume.wait(3)
            loop.call_soon_threadsafe(done.set)
            return True
        return False

    monkeypatch.setattr(camera_exposure, "restore_v4l2", delayed)
    if interrupt == "timeout":
        monkeypatch.setattr(camera, "CAP_OPEN_WATCHDOG_SECONDS", 0.3)
    replacement = None
    task = asyncio.create_task(svc._replace_capture())
    try:
        await asyncio.wait_for(entered.wait(), 1)
        assert not svc._capture_current(old, svc._capture_revision)
        if interrupt == "close":
            await svc.close()
        elif interrupt == "sleep":
            await svc.on_mode_change("sleeping")
            old.release.assert_called_once()
            replacement = asyncio.create_task(svc.on_mode_change("working"))
        elif interrupt == "replace":
            replacement = asyncio.create_task(svc._replace_capture())
        elif interrupt == "timeout":
            assert not await asyncio.wait_for(asyncio.shield(task), 2)
            old.release.assert_called_once()
        else:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        if replacement is not None:
            # A new handle can be published for Sleep cleanup while its worker
            # waits for the previous control call to leave the capture lock.
            await asyncio.sleep(0)
            assert svc._cap is fresh
            assert_clear(svc)
    finally:
        resume.set()
    await asyncio.wait_for(done.wait(), 1)
    if replacement is not None:
        await replacement
    if interrupt != "cancel":
        assert not await task
    assert_clear(svc)
    if interrupt in ("sleep", "replace"):
        assert svc._capture_current(fresh, svc._capture_revision)
    else:
        assert svc._cap is None

@pytest.mark.parametrize("case", ["saved", "cancel", "sleep", "bad_read", "save_error", "stale"])
async def test_couch_sweep(service, monkeypatch, case):
    """Drive the real worker with a queued old frame and two exposure trials."""
    svc, load = service
    svc._last_zone = "couch"
    cap = svc._cap
    cv = sys.modules["cv2"]
    cv.CAP_PROP_BUFFERSIZE = 4
    cv.COLOR_BGR2GRAY = 5
    cv.cvtColor = lambda frame, code: frame
    cap.set(4, 2)
    cap.grab.return_value = True
    cap.read.return_value = (case != "bad_read", object())
    monkeypatch.setattr(camera, "_zone_weighted_lux", lambda gray, zone: 200 if cap.get(2) == 250 else 98)
    save = AsyncMock()
    monkeypatch.setattr(sys.modules["backend.api.routes.routines"], "save_setting", save, raising=False)
    loop = asyncio.get_running_loop()
    entered, resume = asyncio.Event(), threading.Event()

    def settle(seconds):
        if case in {"cancel", "sleep"} and not resume.is_set():
            loop.call_soon_threadsafe(entered.set)
            assert resume.wait(3)

    monkeypatch.setattr("time.sleep", settle)
    if case == "save_error":
        save.side_effect = RuntimeError("storage unavailable")
    if case == "stale":
        cap.grab.return_value = False
    task = asyncio.create_task(svc.calibrate_exposure())
    if case in {"cancel", "sleep"}:
        try:
            await asyncio.wait_for(entered.wait(), 2)
            if case == "sleep":
                await svc.on_mode_change("sleeping")
            task.cancel()
            await asyncio.sleep(0)
            assert svc._calibrating
        finally:
            resume.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        cap.read.assert_not_called()
    elif case == "save_error":
        from backend.services.camera_exposure import CalibrationSaveError

        with pytest.raises(CalibrationSaveError) as error:
            await task
        assert str(error.value.__cause__) == "storage unavailable"
        assert not error.value.restore_failed
    elif case == "saved":
        result = await task
        assert result["status"] == "ok" and "_previous" not in result
        config = save.await_args.args[1]
        assert config["exposure_units"] == "v4l2_100us"
        assert config["exposure_value"] == 125 and config["baseline_lux"] == 98
        assert cap.grab.call_count == 4 and cap.read.call_count == 6
        assert svc._calibrated and svc.ema_lux == 98
        svc._open_capture_async = AsyncMock(return_value=handle())
        await svc._recover_capture()
        assert svc._calibrated and svc._cap.get(1) == 1 and svc._cap.get(2) == 125
        assert svc._baseline_lux == 98
        load.assert_not_awaited()
        return
    else:
        assert (await task)["status"] == "error"
    assert not svc._calibrated and not svc._calibrating
    if case == "sleep":
        assert cap.set.call_args.args == (2, 250)
    else:
        assert cap.get(1) == 3
    if case != "save_error":
        save.assert_not_awaited()


@pytest.mark.parametrize("code", [
    "exposure_unavailable", "exposure_rejected", "measurement_failed",
    "exposure_out_of_range", "restore_failed",
])
async def test_native_failure_codes(service, monkeypatch, code):
    svc, _ = service
    svc._last_zone = "couch"
    cap = svc._cap
    cv = sys.modules["cv2"]
    cv.CAP_PROP_BUFFERSIZE = 4
    cv.COLOR_BGR2GRAY = 5
    cv.cvtColor = lambda frame, _: frame
    cap.set(4, 2)
    cap.grab.return_value = True
    cap.read.return_value = (code != "measurement_failed", object())
    if code == "exposure_unavailable":
        cap.set(3, 1)  # normalized controls
    elif code in ("exposure_rejected", "restore_failed"):
        original = cap.set.side_effect

        def set_control(key, value):
            if (key, value) == ((1, 3) if code == "restore_failed" else (1, 1)):
                return False
            return original(key, value)

        cap.set.side_effect = set_control
    monkeypatch.setattr(camera, "_zone_weighted_lux", lambda *_: 100 if code == "restore_failed" else 30)
    monkeypatch.setattr("time.sleep", lambda _: None)
    save = AsyncMock(side_effect=RuntimeError("private storage details"))
    monkeypatch.setattr(sys.modules["backend.api.routes.routines"], "save_setting", save, raising=False)
    if code == "restore_failed":
        from backend.services.camera_exposure import CalibrationSaveError

        with pytest.raises(CalibrationSaveError) as error:
            await svc.calibrate_exposure()
        assert error.value.restore_failed
        save.assert_awaited_once()
    else:
        result = await svc.calibrate_exposure()
        assert result["status"] == "error" and result["code"] == code
        assert result["detail"]
        save.assert_not_awaited()
    assert not svc._calibrated and not svc._calibrating
