"""Synthetic V4L2 controls. No camera, frames, or settings database."""

from threading import Lock
from unittest.mock import MagicMock

import cv2
import pytest

from backend.services.camera_exposure import (
    calibrate_v4l2,
    is_v4l2,
    restore_v4l2,
    rollback_v4l2,
)

MODE = cv2.CAP_PROP_MODE
AUTO = cv2.CAP_PROP_AUTO_EXPOSURE
TIME = cv2.CAP_PROP_EXPOSURE


class Camera:
    def __init__(self, mode=3, exposure=100):
        self.props = {MODE: 0, AUTO: mode, TIME: exposure}
        self.writes = []
        self.fail = None
        self.active = True
        self.lock = Lock()
        self.calls = 0
        self.revoke_at = None

    def current(self):
        return self.active

    def getBackendName(self):
        return "V4L2"

    def tick(self):
        self.calls += 1
        assert self.lock.locked() and self.active
        if self.calls == self.revoke_at:
            self.active = False

    def get(self, prop):
        self.tick()
        return self.props[prop]

    def set(self, prop, value):
        self.tick()
        self.writes.append((prop, value))
        if self.fail == ("refuse", prop):
            return False
        if self.fail == ("raise", prop):
            raise OSError("private driver text")
        self.props[prop] = value + (self.fail == ("clamp", prop))
        return True

    def calibrate(self, measure):
        return calibrate_v4l2(self, measure, self.current, self.lock)

    def restore(self, exposure):
        with self.lock:
            return restore_v4l2(self, exposure, self.current)


def test_dispatch_by_backend_and_backend_failure():
    assert is_v4l2(Camera())
    assert not is_v4l2(MagicMock())
    assert not is_v4l2(object())
    cap = MagicMock()
    cap.getBackendName.return_value = "DSHOW"
    assert not is_v4l2(cap)
    cap.getBackendName.side_effect = RuntimeError()
    cap.get.return_value = cv2.CAP_V4L2
    assert is_v4l2(cap)
    cap.get.assert_called_once_with(cv2.CAP_PROP_BACKEND)
    cap.get.return_value = -1
    with pytest.raises(ValueError):
        is_v4l2(cap)


@pytest.mark.parametrize("exposure", [-6, 0, 0.5, True, None, "100", float("inf"), float("nan"), 2**31])
def test_wrong_units_or_malformed_value_never_touch_camera(exposure):
    cap = Camera()
    assert not cap.restore(exposure)
    assert not cap.calls


@pytest.mark.parametrize("prop,value", [(MODE, 1), (MODE, -1), (AUTO, -1), (AUTO, 0.25),
                                         (TIME, -1), (TIME, 0), (TIME, 1.5)])
def test_no_writes_without_native_snapshot(prop, value):
    cap = Camera()
    cap.props[prop] = value
    assert not cap.restore(100)
    assert cap.calibrate(lambda: 100)["status"] == "error"
    assert not cap.writes


@pytest.mark.parametrize("prop", [AUTO, TIME])
@pytest.mark.parametrize("failure", ["clamp", "refuse", "raise"])
def test_manual_and_shutter_must_stick(prop, failure):
    cap = Camera()
    cap.fail = failure, prop
    assert not cap.restore(200)
    measure = MagicMock(return_value=100)
    result = cap.calibrate(measure)
    assert result["status"] == "error"
    measure.assert_not_called()
    assert "private" not in result["detail"]
    if prop == TIME:
        assert cap.props[AUTO] == 3


@pytest.mark.parametrize("readings, expected", [
    ([60], [100]), ([180], [100]), ([40, 85], [100, 200]),
    ([185, 30, 100], [100, 50, 75]), ([10, 230, 92], [100, 200, 150]),
])
def test_search_uses_measured_values_and_replays_after_restart(readings, expected):
    cap = Camera()
    probes = []

    def measure():
        assert not cap.lock.locked() and cap.props[AUTO] == 1
        probes.append(cap.props[TIME])
        return readings[len(probes) - 1]

    result = cap.calibrate(measure)
    assert result["status"] == "ok"
    assert probes == expected
    assert result["exposure_value"] == cap.props[TIME] == probes[-1]
    assert result["measured_lux"] == readings[-1]
    fresh = Camera(exposure=15)
    assert fresh.restore(result["exposure_value"])
    assert fresh.props == cap.props
    with cap.lock:  # Caller failed to save.
        assert rollback_v4l2(cap, result["_previous"], cap.current)
    assert cap.props[AUTO] == 3


@pytest.mark.parametrize("reading", [None, -1, float("nan"), 256, False, 0, 59, 181, 255])
def test_invalid_measurement_or_exhausted_search_restores_manual_shutter(reading):
    cap = Camera(mode=1)
    measure = MagicMock(return_value=reading)
    assert cap.calibrate(measure)["status"] == "error"
    assert 1 <= measure.call_count <= 6
    assert cap.props == {MODE: 0, AUTO: 1, TIME: 100}


@pytest.mark.parametrize("prop", [AUTO, TIME])
def test_detects_drift_after_settling(prop):
    cap = Camera()

    def measure():
        cap.props[prop] += 1
        return 100

    assert cap.calibrate(measure)["status"] == "error"
    assert cap.props[AUTO] == 3


def test_camera_invalidated_during_each_control_call():
    reference = Camera()
    assert reference.calibrate(lambda: 100)["status"] == "ok"
    for index in range(1, reference.calls + 1):
        cap = Camera()
        cap.revoke_at = index
        assert cap.calibrate(lambda: 100)["status"] == "error"
        assert cap.calls == index


def test_no_rollback_on_replaced_camera():
    cap = Camera()

    def measure():
        cap.active = False
        return None

    assert cap.calibrate(measure)["status"] == "error"
    assert cap.writes == [(AUTO, 1), (TIME, 100)]


def test_invalidated_backend_lookup_never_touches_fallback_control():
    cap = MagicMock()
    cap.getBackendName.side_effect = RuntimeError()
    with pytest.raises(ValueError):
        is_v4l2(cap, lambda: not cap.getBackendName.called)
    cap.get.assert_not_called()


def test_failed_rollback_is_visible():
    cap = Camera()

    def lose_controls():
        cap.fail = "refuse", AUTO
        return None

    result = cap.calibrate(lose_controls)
    assert result["status"] == "error"
    assert "could not be restored" in result["detail"]


@pytest.mark.parametrize("same_camera", [True, False])
def test_cancelled_request_can_only_restore_the_original_handle(same_camera):
    cap = Camera()
    cancelled = False

    def measure():
        nonlocal cancelled
        cancelled = True
        cap.active = same_camera
        return 100

    result = calibrate_v4l2(
        cap, measure, lambda: not cancelled, cap.lock, cleanup_current=cap.current,
    )
    assert result["status"] == "error"
    assert cap.props[AUTO] == (3 if same_camera else 1)
