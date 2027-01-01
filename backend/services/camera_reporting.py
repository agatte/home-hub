"""Private camera reporting health. Never use these labels as occupancy evidence."""

from datetime import datetime

from backend.services.presence_fusion import STRONG_PRESENCE_FRESHNESS_S, PresenceFusion


def _report(fusion: PresenceFusion, source: str, now: datetime, tick: int) -> str:
    """Use the original admission budget, including time spent in delivery."""
    reading = fusion.get_source_reading(source)
    window = fusion._lifetimes.get(source)
    if (reading is None or window is None or window.reading is not reading
            or reading.source != source or type(reading.face_present) is not bool):
        # Includes a pending Desktop pose, which explicitly abstains.
        return "unavailable"
    age = (now - reading.captured_at).total_seconds()
    if age < 0 or tick < window.received_ns:
        return "unavailable"
    if age > STRONG_PRESENCE_FRESHNESS_S or tick > window.deadline_ns:
        return "stale"
    return "current"


def reporting_status(state) -> dict[str, str]:
    """Summarize recent determinate reports, including explicit negatives."""
    result = {"desktop": "unavailable", "latitude": "unavailable"}
    engine = getattr(state, "automation", None)
    # Away can mask a Sleep override in the projected house state.
    if any(getattr(engine, key, None) == "sleeping"
           for key in ("current_mode", "override_mode", "house_state")):
        return {"desktop": "paused", "latitude": "paused"}
    if getattr(state, "bootstrap_ready", False) is not True or engine is None:
        return result

    service = getattr(state, "camera_service", None)
    configured = getattr(state, "latitude_camera_configured", None) is True
    get_status = getattr(service, "get_status", None)
    status = get_status() if configured and callable(get_status) else {}
    if status.get("paused") is True:
        result["latitude"] = "paused"
    ready = (
        status.get("enabled") is True and status.get("paused") is False
        and status.get("presence_authority_ready") is True
        and status.get("last_detection") in ("present", "absent")
    )
    detected_at = getattr(service, "last_detection_at", None) if ready else None
    present = status.get("last_detection") == "present"

    fusion = getattr(state, "presence", None)
    if not isinstance(fusion, PresenceFusion):
        return result
    now = fusion._sample_utc_now()
    tick = fusion._sample_tick_ns()
    with fusion.physical_source_acceptance_gate():
        result["desktop"] = _report(fusion, "desktop", now, tick)
        # A replacement camera or a newer abstention must not inherit an old report.
        reading = fusion.get_source_reading("latitude")
        if (ready and reading is not None and detected_at == reading.captured_at
                and reading.face_present is present):
            result["latitude"] = _report(fusion, "latitude", now, tick)
    return result
