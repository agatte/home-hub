"""Observation-only memory for short gaps between confirmed room observations."""


def _timestamp(value):
    return type(value) in (int, float) and 0 <= value < 2**53


class RoomContinuity:
    """Remember one confirmed room briefly without producing occupancy evidence.

    Use one monotonic clock and pass (None, None) only for a clean gap. Supply
    reset=True for privacy or lifecycle changes, departures and stronger vetoes.
    A hold recalls the previous label only. Never feed it back as confirmation.
    """

    FRESH_SECONDS = 3
    HOLD_SECONDS = 6

    def __init__(self):
        self._now = -1
        self._last = -1
        self._room = None

    def _clear(self):
        self._room = None
        self._last = self._now  # reject reports from before or during the veto
        return "unknown"

    def step(self, now, room, observed_at, *, reset=False):
        if not _timestamp(now) or now < self._now:
            return self._clear()
        self._now = now
        if reset is not False:
            return self._clear()

        if room is not None or observed_at is not None:
            if (type(room) is not str or room not in ("bed", "couch", "kitchen")
                    or not _timestamp(observed_at)
                    or not 0 <= now - observed_at < self.FRESH_SECONDS
                    or observed_at < self._last):
                return self._clear()
            if observed_at > self._last:
                self._room = room
                self._last = observed_at
                return room
            if room != self._room:
                return self._clear()

        if self._room and now - self._last < self.HOLD_SECONDS:
            return "hold_" + self._room
        self._room = None
        return "unknown"
