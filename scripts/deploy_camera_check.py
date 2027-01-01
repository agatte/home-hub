"""Embed this read-only check in owner updates, including on older hosts."""

import time


class CameraCheckFailed(Exception):
    """Fixed guidance only. Never copy a camera report or driver text into a receipt."""


def check_camera_start(read, *, progress, previous=None, clock=time.monotonic, sleep=time.sleep):
    """Return the last checked (health, camera) pair, without touching settings.

    The caller's read() rechecks Home, wake, service invocation, readiness and
    startup revision on every call. Full health and feature checks still apply.
    Wait only for an enabled but missing camera. Older watchdogs run every
    300 seconds. Allow one interval plus startup, with no new deadline on retry.
    """
    end = clock() + 345
    notice = 0
    waiting = False
    first = None
    while True:
        health, camera = read()
        configured = camera.get("configured")
        if camera.get("status") != "ok" or type(configured) is not bool:
            raise CameraCheckFailed("Latitude camera preference unavailable. Leave it unchanged.")
        if previous is not None and configured is not previous["configured"]:
            raise CameraCheckFailed("Latitude camera preference changed during the update.")
        if camera.get("calibrating") is True:
            raise CameraCheckFailed("Camera calibration in progress. Wait for it to finish.")
        details = health.get("details") or {}
        if "camera_probe_error" in details:
            raise CameraCheckFailed("Latitude camera preference check failed. Leave it unchanged.")
        if "lite_brightness" in camera:
            light = camera["lite_brightness"]
            if not isinstance(light, dict) or light.get("preference_confirmed") is not True:
                raise CameraCheckFailed("Lite brightness preference uncertain. Verify it before restarting.")
        if camera.get("shutdown_unconfirmed", False) is not False:
            raise CameraCheckFailed("Camera release unconfirmed. Check the camera light for privacy.")
        problem = details.get("camera")
        if not configured:
            tasks = health.get("tasks")
            if (waiting or first is not None or "camera" in details or camera.get("enabled") is not False
                    or camera.get("available") is not False or not isinstance(tasks, list)
                    or any(t.get("name") == "camera" for t in tasks)):
                raise CameraCheckFailed("Camera setting and service disagree. Check camera privacy.")
            return health, camera
        if camera.get("paused") is True:
            raise CameraCheckFailed("Latitude camera paused. Wait for a normal wake.")
        missing = camera.get("available") is False and camera.get("enabled") is False
        crossed = (camera.get("enabled") is True and camera.get("paused") is False
                   and str(problem).startswith("camera_enabled=true but no service is live"))
        if missing or crossed:
            if first is not None:
                raise CameraCheckFailed("Camera service disappeared during verification.")
            reason = camera.get("startup_reason")
            if reason not in (None, "camera_unavailable", "camera_pending"):
                raise CameraCheckFailed({
                    "camera_paused": "Sleep held camera startup. Check wake and camera status.",
                    "camera_shutdown_unconfirmed": "Camera release unconfirmed. Check the camera light.",
                    "camera_model_unavailable": "Latitude detection model unavailable at startup.",
                    "camera_dependency_unavailable": "Latitude camera software unavailable at startup.",
                }.get(reason, "Camera could not start. Check Camera detection before retrying."))
            now = clock()
            if now >= end:
                raise CameraCheckFailed("Automatic recovery did not confirm the camera. Leave settings unchanged.")
            if now >= notice:
                progress(f"Waiting for automatic Latitude camera recovery, up to {int(end-now)} s left.")
                notice = now + 60
            waiting = True
            sleep(min(10, end - now))
            continue
        if (problem or camera.get("available") is False or camera.get("enabled") is not True
                or camera.get("paused") is not False):
            raise CameraCheckFailed("Configured Latitude camera is stopped or its state is uncertain.")
        if not any(t.get("name") == "camera" and t.get("stale") is False for t in health.get("tasks", [])):
            raise CameraCheckFailed("Camera heartbeat missing or stale. Check service recovery.")
        if (camera.get("calibrating") is not False or type(camera.get("calibrated")) is not bool
                or type(camera.get("brightness_fresh")) is not bool):
            raise CameraCheckFailed("Camera brightness status unavailable.")
        detector = camera.get("yolo_authority_enabled")
        if type(detector) is not bool or (detector and (
            camera.get("yolo_authority_ready") is not True
            or camera.get("yolo_authority_init_error", True) is not None
        )):
            raise CameraCheckFailed("Latitude person detector is unavailable. Check model startup.")
        if previous is not None:
            if detector is not previous["yolo_authority_enabled"]:
                raise CameraCheckFailed("Latitude detector setting changed.")
            if previous["calibrated"] and not camera["calibrated"]:
                raise CameraCheckFailed("Camera lost its calibration. Keep the saved baseline.")
        if first is None:
            first = (detector, camera["calibrated"])
            # A newly registered heartbeat can look current for four seconds
            # before polling has produced any observations.
            sleep(5)
            continue
        if first != (detector, camera["calibrated"]):
            raise CameraCheckFailed("Camera settings changed during verification.")
        if waiting:
            progress("Camera service recovered. Both heartbeat checks passed.")
        return health, camera
