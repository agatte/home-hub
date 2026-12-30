"""Transient room comparison for the owner preview. No automation or identity authority."""

from backend.services.lite_geometry import valid_polygon
from backend.services.room_continuity import RoomContinuity
from backend.services.lite_room_trial import LiteRoomTrial, _inside, _timestamp


class NativeZoneObserver:
    """One healthy reader and one fixed pair of known polygon outlines, in mm.

    Native flags are change-only gates. A room requires a new coordinate pair,
    not simply a flag or an old dot. One other target is tolerated only when
    both of its axes are fresh and it is strictly outside both outlines.
    Return 'conflict' to veto continuity, 'unknown' for a gap. Never interpret
    either as departure. Discard this observer on a layout or session change.
    """

    def __init__(self, couch, kitchen, couch_slot=1, kitchen_slot=2):
        slots = (couch_slot, kitchen_slot)
        if (couch_slot == kitchen_slot or any(type(s) is not int or s not in range(1, 5)
                                               for s in slots)):
            raise ValueError("Select two distinct zone numbers from 1 to 4")
        if not all(valid_polygon(shape) for shape in (couch, kitchen)):
            raise ValueError("Two valid polygons required")
        self._shapes = [tuple(map(tuple, shape)) for shape in (couch, kitchen)]
        self._flags = [f"zone_{s}_occupancy" for s in slots]
        self._reader = None
        self._clock = -1
        self._previous = (-1, -1)
        self.observed_at = self.native_room = None
        self.outside = False

    def _conflict(self):
        self._previous = (self._clock, self._clock)
        return "conflict"

    def sample(self, reader, now):
        self.observed_at = self.native_room = None
        self.outside = False
        if not _timestamp(now) or now < self._clock:
            return self._conflict()
        self._clock = now
        if (reader is None or reader._closed or reader._firmware != "1.6.0"
                or (self._reader is not None and reader is not self._reader)):
            return self._conflict()
        self._reader = reader
        values, times = reader._values, reader._times
        slots = ("target_1_", "target_2_", "target_3_")
        flags = ["occupancy", "assumed_present", *self._flags, *(s + "active" for s in slots)]
        if any(type(values.get(k)) is not bool or not _timestamp(times.get(k))
               or times[k] > now for k in flags):
            return self._conflict()
        active = [s for s in slots if values[s + "active"]]
        native = [values[k] for k in self._flags]
        if values["assumed_present"] or all(native):
            return self._conflict()
        if any(native):
            self.native_room = "couch" if native[0] else "kitchen"
        if not active:
            return "unknown"
        if not values["occupancy"] or len(active) > 2 or (reader._split and len(active) == 1):
            return self._conflict()

        matched = None
        for slot in active:
            xy = tuple(values.get(slot + axis) for axis in "xy")
            stamps = tuple(times.get(slot + axis) for axis in "xy")
            if any(t is not None and (not _timestamp(t) or t > now) for t in stamps):
                return self._conflict()
            if (not all(type(v) in (int, float) and -6000 <= v <= 6000 for v in xy)
                    or xy[1] < 0 or not any(xy) or not all(map(_timestamp, stamps))
                    or min(stamps) < times[slot + "active"]
                    or now - min(stamps) >= LiteRoomTrial.PAIR_SECONDS):
                return self._conflict() if len(active) > 1 else "unknown"
            hits = [_inside(xy, shape) for shape in self._shapes]
            if None in hits or all(hits):
                return self._conflict()
            if any(hits):
                if hits != native or matched is not None:
                    return self._conflict()
                matched = stamps

        if matched is None:
            self.outside = True
            return self._conflict() if any(native) else "unknown"
        if any(new <= old for new, old in zip(matched, self._previous)):
            return "unknown"
        self._previous = matched
        self.observed_at = min(matched)
        return "couch" if native[0] else "kitchen"


class CombinedObserver:
    """Compare qualified camera labels with the current Lite session.

    Call with monotonic capture times, never wall-clock or poll times. Discard
    this instance when the layout, eligibility or viewer session changes.
    A hold describes the previous location only. It is never a confirmation.
    """

    def __init__(self, couch, kitchen, couch_slot, kitchen_slot):
        self._radar = NativeZoneObserver(couch, kitchen, couch_slot, kitchen_slot)
        self._memory = RoomContinuity()
        self._last_room = None
        self._last_at = -1
        self._desk_at = -1
        self._now = -1

    def _reset(self, result="conflict"):
        self._memory.step(self._now, None, None, reset=True)
        self._last_room = None
        self._last_at = self._now
        return result

    def sample(self, reader, now, camera, camera_at):
        if not _timestamp(now) or now < self._now:
            return self._reset()
        self._now = now
        if now - self._last_at >= RoomContinuity.HOLD_SECONDS:
            self._last_room = None
        if camera is None:
            if camera_at is not None:
                return self._reset()
        elif (camera not in ("bed", "couch", "desk") or not _timestamp(camera_at)
              or not 0 <= now - camera_at < RoomContinuity.FRESH_SECONDS):
            return self._reset()
        elif camera == "desk":
            # A single fresh Desk reading may veto several radar polls, but
            # only its first observation clears memory and earns coverage.
            if camera_at <= self._desk_at:
                if self._last_room is not None:
                    return self._reset("unknown")
                return "hold_desk" if camera_at == self._desk_at else "unknown"
            self._desk_at = camera_at
            return self._reset("desk")

        radar = self._radar.sample(reader, now)
        native = self._radar.native_room
        if radar == "conflict" or (camera and (self._radar.outside or native not in (None, camera))):
            return self._reset()

        # Radar and camera callbacks can arrive in either order. A repeated
        # flag can block a conflicting label but cannot extend the deadline.
        room, stamp = camera, camera_at
        if radar != "unknown" and (stamp is None or self._radar.observed_at > stamp):
            room, stamp = radar, self._radar.observed_at
        if room is None:
            if self._last_room and (self._radar.outside or native not in (None, self._last_room)):
                return self._reset()
        elif stamp <= self._last_at:
            # A replay after a reset must not move that reset forward.
            if self._last_room is None:
                return "unknown"
            if room != self._last_room:
                return self._reset("unknown")
            room, stamp = None, None
        else:
            self._last_room, self._last_at = room, stamp
        return self._memory.step(now, room, stamp)
