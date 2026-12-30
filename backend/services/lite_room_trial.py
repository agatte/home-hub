"""Pure room estimates from Lite observations. No device or lighting authority."""

from math import isfinite

from backend.services.lite_geometry import valid_polygon


def _timestamp(value):
    return type(value) in (int, float) and 0 <= value < 2**53 and isfinite(value)


class LiteRoomTrial:
    """Try a six-second bridge from confirmed evidence, never from an occupancy latch.

    Inputs use one monotonic clock. Caller must opt in only for a healthy, authorized
    feed. A named room requires an unambiguous zone and fresh position, timestamped
    at the older axis, not at poll time. Use blocked for manual or privacy controls,
    Desk, known departures or other disqualifying evidence. Ambiguous includes
    conflicts, multiple tracks and suspicious slots. Only a clean loss of position
    on a healthy feed may be passed as a gap (no zone and no observation timestamp).

    A hold labels previously confirmed evidence only. It must never start a new
    action, extend a deadline, or serve as evidence of current location or exit.
    """

    PAIR_SECONDS = 3
    HOLD_SECONDS = 6

    def __init__(self):
        self._clock = -1
        self._clear()

    def _clear(self):
        self._zone = None
        self._confirmed = False
        self._last = self._clock  # reject data captured before or during a veto
        return "unknown"

    def _gap(self, now):
        if self._confirmed and now - self._last < self.HOLD_SECONDS:
            return "hold_" + self._zone
        return self._clear()

    def observe(self, now, *, zone=None, observed_at=None, eligible=False, blocked=False,
                ambiguous=False):
        if not _timestamp(now) or now < self._clock:
            return self._clear()
        self._clock = now
        if eligible is not True or blocked is not False or ambiguous is not False:
            return self._clear()
        if zone is None and observed_at is None:
            return self._gap(now)
        if (zone not in ("couch", "kitchen") or not _timestamp(observed_at)
                or not 0 <= now - observed_at < self.PAIR_SECONDS):
            return self._clear()
        if observed_at < self._last:
            return self._clear()
        if observed_at == self._last:
            if zone != self._zone:
                return self._clear()
            return self._gap(now) if self._confirmed else "unknown"

        # A first contrary report immediately cancels any old hold. A report after
        # the deadline starts over even if no caller sampled its expiration.
        window = self.HOLD_SECONDS if self._confirmed else self.PAIR_SECONDS
        self._confirmed = zone == self._zone and now - self._last < window
        self._zone = zone
        self._last = observed_at
        return zone if self._confirmed else "unknown"


def _inside(point, polygon):
    """Strict crossing rule. A point on a boundary is ambiguous."""
    x, y = point
    result = False
    for (a, b), (c, d) in zip(polygon, polygon[1:] + polygon[:1]):
        cross = (c - a) * (y - b) - (x - a) * (d - b)
        if cross == 0 and min(a, c) <= x <= max(a, c) and min(b, d) <= y <= max(b, d):
            return None
        if (b > y) != (d > y) and (cross > 0) == (d > b):
            result = not result
    return result


class LiteRoomObserver:
    """Sample one reader session with fixed, approved polygons in millimetres.

    The caller checks feed health and stronger controls before sampling and drops
    this observer on any veto. Only callbacks advance evidence, never poll time.
    """

    def __init__(self, couch, kitchen):
        if not all(valid_polygon(shape) for shape in (couch, kitchen)):
            raise ValueError("Both room outlines must be valid")
        self._shapes = [tuple(map(tuple, shape)) for shape in (couch, kitchen)]
        self._trial = LiteRoomTrial()
        self._reader = None
        self._conflict = False
        self._slot = self._accepted = None

    def sample(self, reader, now):
        def clear():
            self._slot = self._accepted = None
            return self._trial.observe(now, blocked=True)

        if not _timestamp(now) or reader is None or reader._closed or reader._firmware != "1.6.0":
            return clear()
        if self._reader is not None and reader is not self._reader:
            self._conflict = False
            clear()
        self._reader = reader
        values, times = reader._values, reader._times
        slots = ("target_1_", "target_2_", "target_3_")
        flags = ["occupancy", "assumed_present", *(key + "active" for key in slots)]
        if any(type(values.get(k)) is not bool or not _timestamp(times.get(k))
               or times[k] > now for k in flags):
            return clear()

        active = [key for key in slots if values[key + "active"]]
        # A lingering slot after a split may be a ghost. Require a clean break.
        if len(active) > 1:
            self._conflict = True
        if values["assumed_present"]:
            return clear()
        if not active:
            self._conflict = False
            if (not values["occupancy"] or not self._slot
                    or times[self._slot + "active"] < max(self._accepted[0])):
                return clear()
            return self._trial.observe(now, eligible=True)
        if self._conflict or not values["occupancy"]:
            return clear()

        key = active[0]
        pair = [values.get(key + a) for a in "xy"]
        stamps = [times.get(key + a) for a in "xy"]
        if (any(type(n) not in (int, float) or not -6000 <= n <= 6000 for n in pair)
                or not all(map(_timestamp, stamps)) or max(stamps) > now
                or now - min(stamps) >= self._trial.PAIR_SECONDS
                or min(stamps) < times[key + "active"]):
            return clear()
        hits = [_inside(pair, shape) for shape in self._shapes]
        if None in hits or hits.count(True) != 1:
            return clear()
        zone = ("couch", "kitchen")[hits.index(True)]
        if self._accepted is not None:
            previous, room = self._accepted
            if self._slot != key or times[key + "active"] > max(previous):
                return clear()
            if any(new < old for new, old in zip(stamps, previous)):
                return clear()
            if any(new == old for new, old in zip(stamps, previous)):
                if zone != room:
                    return clear()
                stamps = previous
        self._slot = key
        self._accepted = stamps, zone
        return self._trial.observe(now, zone=zone, observed_at=min(stamps), eligible=True)
