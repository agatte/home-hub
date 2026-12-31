"""Verified native OpenCV V4L2 exposure controls for the Latitude camera.

V4L2_CID_EXPOSURE_ABSOLUTE is in 100 microsecond units. In OpenCV 4.13's
cap_v4l.cpp, nonzero CAP_PROP_MODE instead selects normalized controls.
Never interpret one representation as the other or reuse a DirectShow stop.
"""

from collections.abc import Callable
from typing import Any

V4L2_UNITS = "v4l2_100us"
_MANUAL = 1
_Current = Callable[[], bool]
_Settings = tuple[int, int]


_CALIBRATION_DETAILS = {
    "camera_disabled": "The Latitude camera is disabled.",
    "camera_paused": "The camera is paused for Sleep. Wait until after wake.",
    "exposure_restoring": "The camera is restoring exposure. Wait for it to finish.",
    "calibration_busy": "Calibration is already in progress.",
    "couch_required": "Wait until the Latitude confirms Couch, then try again.",
    "camera_changed": "The camera changed during calibration. Check its status before retrying.",
    "camera_unavailable": "The camera is unavailable. Wait for it to reconnect.",
    "exposure_unavailable": "The camera's exposure controls could not be verified.",
    "exposure_rejected": "The camera could not hold the requested manual exposure.",
    "measurement_failed": "The camera could not complete a valid brightness measurement.",
    "restore_failed": "The previous camera exposure could not be restored.",
    "exposure_out_of_range": "No exposure reached the target range. Try normal room lighting.",
    "save_failed": "The brightness baseline could not be saved.",
    "calibration_failed": "Camera calibration could not be completed.",
}


def calibration_failure(code: object) -> dict[str, str]:
    """Share only known reasons with both the API and the remediation service."""
    if not isinstance(code, str) or code not in _CALIBRATION_DETAILS:
        code = "calibration_failed"
    return {"status": "error", "code": code, "detail": _CALIBRATION_DETAILS[code]}


class CalibrationSaveError(RuntimeError):
    """The successful measurement could not be persisted."""

    def __init__(self, *, restore_failed: bool):
        super().__init__("Camera calibration persistence failed")
        self.restore_failed = restore_failed


def is_v4l2(cap: Any, current: _Current | None = None) -> bool:
    """Identify the capture backend independently of the system running the tests."""
    import cv2

    if current and not current():
        raise ValueError("camera changed")
    name = getattr(cap, "getBackendName", None)
    backend = None
    if name is not None:
        try:
            backend = name()
        except Exception:
            pass
        if isinstance(backend, str) and backend:
            return backend.upper() in {"V4L", "V4L2"}
    if current and not current():
        raise ValueError("camera changed")
    if not hasattr(cap, "get") or not hasattr(cv2, "CAP_PROP_BACKEND"):
        if name is None:
            return False  # Legacy capture with no backend API.
        raise ValueError("camera backend unavailable")
    try:
        code = cap.get(cv2.CAP_PROP_BACKEND)
    except Exception as exc:
        raise ValueError("camera backend unavailable") from exc
    if type(code) in (float, int):
        if 0 < code < 2**31 and int(code) == code:
            return code == cv2.CAP_V4L2
    elif name is None or (backend is not None and not isinstance(backend, str)):
        return False  # Legacy adapter without a numeric backend.
    raise ValueError("camera backend unavailable")


def _valid_exposure(value: Any) -> bool:
    # Guard cvRound's signed integer conversion as well as invalid saved values.
    return type(value) in (int, float) and 0 < value <= 2**31 - 1 and int(value) == value


class _Controls:
    """Call under the service capture lock, checking ownership before every operation."""

    def __init__(self, cap: Any, current: _Current):
        self.cap = cap
        self.current = current

    def get(self, prop: int) -> float:
        if not self.current():
            raise ValueError("camera changed")
        value = self.cap.get(prop)
        if type(value) not in (float, int):
            raise ValueError("invalid camera control")
        return value

    def set(self, prop: int, value: int) -> None:
        if not self.current() or not self.cap.set(prop, value) or self.get(prop) != value:
            raise ValueError("camera control not confirmed")

    def snapshot(self) -> _Settings:
        import cv2

        if self.get(cv2.CAP_PROP_MODE) != 0:
            raise ValueError("native V4L2 controls required")
        mode = self.get(cv2.CAP_PROP_AUTO_EXPOSURE)
        exposure = self.get(cv2.CAP_PROP_EXPOSURE)
        if mode not in (0, 1, 2, 3) or not _valid_exposure(exposure):
            raise ValueError("camera exposure controls unavailable")
        return int(mode), int(exposure)

    def apply(self, exposure: int) -> None:
        import cv2

        self.set(cv2.CAP_PROP_AUTO_EXPOSURE, _MANUAL)
        self.set(cv2.CAP_PROP_EXPOSURE, exposure)
        if self.snapshot() != (_MANUAL, exposure) or not self.current():
            raise ValueError("camera exposure changed")


def rollback_v4l2(cap: Any, previous: _Settings, current: _Current) -> bool:
    """Best effort under the caller's lock. Auto modes choose their own shutter time."""
    import cv2

    controls = _Controls(cap, current)
    mode, exposure = previous
    try:
        controls.set(cv2.CAP_PROP_AUTO_EXPOSURE, mode)
        if mode in (_MANUAL, 2):  # Manual or shutter priority.
            controls.set(cv2.CAP_PROP_EXPOSURE, exposure)
        return current()
    except Exception:
        return False


def restore_v4l2(cap: Any, exposure: float, current: _Current) -> bool:
    """Reapply a verified native setting under the caller's lock, without reading frames."""
    if not _valid_exposure(exposure):
        return False
    controls = _Controls(cap, current)
    try:
        previous = controls.snapshot()
    except Exception:
        return False
    try:
        controls.apply(int(exposure))
        return True
    except Exception:
        rollback_v4l2(cap, previous, current)
        return False


def calibrate_v4l2(
    cap: Any, measure: Callable[[], float | None], current: _Current, lock: Any,
    *, cleanup_current: _Current | None = None,
) -> dict:
    """Probe up to six native settings. Caller owns rollback if persistence fails."""
    controls = _Controls(cap, current)
    previous = None
    code = "exposure_unavailable"
    try:
        with lock:
            previous = controls.snapshot()
        exposure = previous[1]
        low, high = 0, None
        for _ in range(6):
            code = "exposure_rejected"
            with lock:
                controls.apply(exposure)
            code = "measurement_failed"
            if not current():
                break
            # Settling and frame reads use the service's own cadence and lock.
            measured = measure()
            if type(measured) not in (int, float) or not 0 <= measured <= 255:
                break
            code = "exposure_rejected"
            with lock:
                if controls.snapshot() != (_MANUAL, exposure) or not current():
                    break
            if 60 <= measured <= 180:
                return {
                    "status": "ok",
                    "exposure_value": exposure,
                    "measured_lux": measured,
                    "detail": f"calibrated: exposure={exposure}, baseline_lux={measured:.1f}",
                    "_previous": previous,
                }
            # Double/halve until bracketed, then bisect instead of oscillating.
            code = "exposure_out_of_range"
            if measured < 60:
                low = exposure
            else:
                high = exposure
            exposure = low * 2 if high is None else (low + high) // 2
            if exposure <= low or not _valid_exposure(exposure):
                break
    except Exception:
        pass  # Keep driver errors out of the API response.
    if previous is not None:
        # A cancelled request may still own its handle. Never touch a replacement.
        cleanup = current if cleanup_current is None else cleanup_current
        with lock:
            if not rollback_v4l2(cap, previous, cleanup) and cleanup():
                code = "restore_failed"
    return calibration_failure(code)
