"""Optional ambient trim on the existing camera-selected Couch Relax writer."""

from math import ceil, floor
from time import monotonic

from backend.services.lighting_authority import DeskAcceptanceGuard
from backend.services.lite_brightness import FACTORS
from backend.services.presence_fusion import PresenceFusion, STRONG_PRESENCE_FRESHNESS_S

ROOM_LIGHTS = ("1", "3", "4")


class _CouchGuard(DeskAcceptanceGuard):
    """Use the same source gate, lights and owner generations as camera receipts."""

    def __init__(self, engine, presence, deadline, readings, channel, report):
        self.channel = channel
        self.report = report
        self.camera_generation = engine._camera_generation
        self.camera = engine._camera_service
        self.capture = readings[0][1].captured_at
        super().__init__(engine, presence, deadline, source_readings=readings)

    def _current_locked(self):
        # Raw fields only. Never enter sensor, filesystem or policy callbacks
        # in the bridge worker. A detach/reattach invalidates even the same object.
        camera = self.camera.__dict__
        with self.channel._lock:
            return (
                super()._current_locked()
                and self.engine.get("_lite_brightness") is self.channel
                and self.channel._matches_locked(self.report)
                and self.engine.get("_camera_service") is self.camera
                and self.engine.get("_camera_generation") == self.camera_generation
                and self.engine.get("_override_source") == "physical_context_relax"
                and self.engine.get("_active_scene_override_key") is None
                and camera.get("_enabled") is True and camera.get("_paused") is False
                and camera.get("_calibrating") is False
                and camera.get("_last_detection_at") == self.capture
                and camera.get("_last_detection") == "present"
                and camera.get("_last_detection_source") == "yolo"
                and camera.get("_last_zone") == "couch"
                and camera.get("_yolo_authority_enabled") is True
                and camera.get("_yolo_authority_adapter") is not None
                and camera.get("_cap") is not None
            )

    def commit(self, authority, lease, light_id, state, protect):
        # Keep the same two reentrant locks through issuance of the receipt.
        # No hardware or policy callbacks run under these locks.
        with self.gate, self.channel._lock:
            return super().commit(authority, lease, light_id, state, protect)


def couch_input(engine):
    """Return a band only with a current, independently selected camera owner."""
    channel = engine._lite_brightness
    presence = engine._presence_fusion
    if (channel is None or not isinstance(presence, PresenceFusion)
            or not engine.enabled or engine.current_mode != "relax"
            or engine.override_source != "physical_context_relax"
            or engine.house_state != "home" or engine.is_dnd_active()
            or engine._active_scene_override_key is not None
            or engine._host_return_hold or engine._external_off_detected
            or not engine._physical_context_camera_ready()[0]):
        return None
    report = channel.snapshot()
    if report is None:
        return None
    # Use the original Fusion lifetime, not the rounded age in a dashboard.
    tick = monotonic()
    now = presence._sample_utc_now()
    with presence.physical_source_acceptance_gate():
        latitude = presence.get_source_reading("latitude")
        desktop = presence.get_source_reading("desktop")
        window = presence._lifetimes.get("latitude")
        if (window is None or latitude is None or window.reading is not latitude
                or latitude.source != "latitude" or latitude.detection_source != "yolo"
                or latitude.zone != "couch" or latitude.face_present is not True
                or window.received_ns > tick * 1e9):
            return None
        age = (now - latitude.captured_at).total_seconds()
        if not 0 <= age < STRONG_PRESENCE_FRESHNESS_S:
            return None
        if desktop is not None:
            age_d = (now - desktop.captured_at).total_seconds()
            if age_d < 0 or (age_d <= STRONG_PRESENCE_FRESHNESS_S and (
                    desktop.face_present is not False or desktop.zone is not None)):
                return None
        deadline = min(report.deadline, window.deadline_ns / 1e9,
                       tick + STRONG_PRESENCE_FRESHNESS_S - age)
        readings = (("latitude", latitude), ("desktop", desktop))
    guard = _CouchGuard(engine, presence, deadline, readings, channel, report)
    return (FACTORS[report.band], guard) if guard.current() else None


def trim_couch_lights(engine, state, receipts):
    """Never create an On, scale a bedroom, or bypass a stronger receipt."""
    if receipts is None or any(lid in receipts for lid in ROOM_LIGHTS):
        return None
    decision = couch_input(engine)
    if decision is None:
        return None
    multiplier, guard = decision
    result = state.copy()
    for lid in ROOM_LIGHTS:
        lamp = state.get(lid)
        if not isinstance(lamp, dict) or lamp.get("on") is not True:
            continue
        bri = lamp.get("bri")
        if type(bri) is not int or not 1 <= bri <= 254:
            continue
        # Round toward the authored level, including on very dim lamps.
        level = min(254, (ceil if multiplier < 1 else floor)(bri * multiplier))
        # Selecting the Lite also suppresses the camera curve when the Lite
        # band is neutral or this lamp rounds to the authored level.
        receipts[lid] = guard
        if level != bri:
            result[lid] = {**lamp, "bri": level}
    return result
