"""Read current physical room evidence without acquiring or retaining frames."""

from backend.services.presence_fusion import STRONG_PRESENCE_FRESHNESS_S, PresenceFusion


def _location(fusion, reading):
    if not fusion._is_strongly_present(reading):
        return None
    if reading.source == "desktop":
        # A confirmed distant pose can locate Bed without a visible face.
        if reading.zone == "bed" and reading.detection_source == "pose":
            return "bed"
        if (reading.zone == "desk" and reading.detection_source == "face"
                and reading.face_present is True):
            return "desk"
    elif reading.zone == "couch" and reading.face_present is True:
        return "couch"
    return None


class CameraEvidence:
    """Session-scoped comparison only. Caller supplies monotonic seconds.

    Each source retains only the last capture time and its projected timestamp.
    A wall-clock adjustment can expire that timestamp but cannot renew it.
    """

    def __init__(self):
        self._last = {}
        self._future = {}
        self._now = -1

    def _current(self, fusion, source, now, utc):
        reading = fusion.get_source_reading(source)
        window = fusion._lifetimes.get(source)
        if reading is None or window is None or window.reading is not reading:
            return None
        age = (utc - reading.captured_at).total_seconds()
        # Reject a future capture even after UTC catches up. It must not
        # advance the watermark and block a valid replacement.
        if age < 0:
            self._future[source] = reading.captured_at
            return None
        if self._future.get(source) == reading.captured_at or window.received_ns / 10**9 > now:
            return None
        previous = self._last.get(source)
        if previous and reading.captured_at < previous[0]:
            return None
        # Fusion's admission deadline already charges delivery latency and
        # clamps duplicate captures. Never recalculate capture time from poll age.
        stamp = (window.deadline_ns - STRONG_PRESENCE_FRESHNESS_S * 10**9) / 10**9
        if previous and reading.captured_at == previous[0]:
            if previous[1] is None:
                return None
            stamp = min(stamp, previous[1])
        if age >= 3 or stamp < 0 or not 0 <= now - stamp < 3:
            # Remember expiry across a later correction of the UTC clock.
            self._last[source] = reading.captured_at, None
            return None
        self._last[source] = reading.captured_at, stamp
        zone = _location(fusion, reading)
        return (zone, stamp) if zone else None

    def sample(self, state, now):
        fusion = getattr(state, "presence", None)
        if (not isinstance(fusion, PresenceFusion) or type(now) not in (int, float)
                or not self._now <= now < 2**53 or now < 0):
            return None, None
        self._now = now
        utc = fusion._sample_utc_now()
        with fusion.physical_source_acceptance_gate():
            desktop = self._current(fusion, "desktop", now, utc)
            latitude = self._current(fusion, "latitude", now, utc)
        if desktop and desktop[0] == "desk":
            return desktop
        if desktop and latitude:
            return "conflict", None
        return desktop or latitude or (None, None)
