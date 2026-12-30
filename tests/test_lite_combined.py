"""In-memory callbacks only. Neither camera nor sensor is opened."""

from types import SimpleNamespace

import pytest

from backend.services import presence_lite
from backend.services.lite_combined import CombinedObserver

COUCH = [[500, 1800], [1600, 1800], [1600, 3400], [500, 3400]]
KITCHEN = [[-2800, 1200], [-1000, 1200], [-1000, 3200], [-2800, 3200]]


@pytest.fixture
def step(monkeypatch):
    reader = presence_lite.LiteReader("unused")
    reader._firmware = "1.6.0"
    reader._fields = {name: name for name in presence_lite._FLAGS | presence_lite._AXES}
    observer = CombinedObserver(COUCH, KITCHEN, 4, 2)

    def emit(t, **updates):
        monkeypatch.setattr(presence_lite, "monotonic", lambda: t)
        for name, value in updates.items():
            reader._update(SimpleNamespace(key=name, state=value, missing_state=value is None))

    emit(0, occupancy=True, assumed_present=False, zone_4_occupancy=False,
         zone_2_occupancy=False, target_1_active=False, target_2_active=False,
         target_3_active=False)

    def sample(t, camera=None, at=None, **updates):
        emit(t, **updates)
        return observer.sample(reader, t, camera, at)

    return sample


SEATED = dict(zone_4_occupancy=True, target_1_active=True, target_1_x=900, target_1_y=2200)
SINK = dict(zone_4_occupancy=False, zone_2_occupancy=True, target_1_active=True,
            target_1_x=-1500, target_1_y=2100)
SPARE = dict(target_2_active=True, target_2_x=100, target_2_y=400)


def test_couch_then_sink_then_couch_then_desk(step):
    assert step(1, "couch", 0.8, **SEATED) == "couch"
    assert step(2, "couch", 0.8) == "hold_couch"
    assert step(3, **SINK, **SPARE) == "kitchen"
    assert step(4, target_2_x=120, target_2_y=430) == "hold_kitchen"
    assert step(5, "couch", 5, zone_2_occupancy=False, **SEATED) == "couch"
    assert step(6, "desk", 6) == "desk"
    assert step(6.1, "couch", 5) == "unknown"
    assert step(7, target_1_x=930, target_1_y=2250, target_2_x=140, target_2_y=440) == "couch"


@pytest.mark.parametrize("room", ["couch", "bed"])
def test_camera_only_expires_from_capture_not_poll_time(step, room):
    assert step(3, room, 1) == room
    assert step(3.5, room, 1) == "hold_" + room
    assert step(6.99) == "hold_" + room
    assert step(7) == "unknown"


def test_no_renewal_from_native_flag_or_partial_pair(step):
    assert step(1, **SEATED) == "couch"
    assert step(2, target_1_x=920) == "hold_couch"
    assert step(3, target_1_y=2220) == "couch"
    assert step(7.99, zone_4_occupancy=True) == "hold_couch"
    assert step(8) == "unknown"


@pytest.mark.parametrize("camera,at", [
    ("couch", 0), ("desk", 0), ("bed", 5), ("couch", 1_800_000_000),
    ("couch", None), ("couch", True), ("bed", float("nan")), ("conflict", None),
    ("kitchen", 4), (None, 4),
])
def test_bad_or_ambiguous_camera_clears_memory(step, camera, at):
    assert step(3, **SEATED) == "couch"
    assert step(4, camera, at) == "conflict"
    assert step(5) == "unknown"


def test_contrary_native_vetoes_even_when_xy_unchanged_or_lost(step):
    assert step(1, **SINK) == "kitchen"
    assert step(2, "couch", 2) == "conflict"
    assert step(3, "bed", 3, target_1_active=False) == "conflict"
    assert step(4, zone_2_occupancy=False) == "unknown"
    assert step(5, "bed", 5) == "bed"


def test_latched_flag_never_establishes_room(step):
    assert step(1, zone_4_occupancy=True) == "unknown"
    assert step(2, "couch", 2) == "couch"
    assert step(3, zone_4_occupancy=False, zone_2_occupancy=True) == "conflict"
    assert step(4) == "unknown"


@pytest.mark.parametrize("update", [
    dict(target_2_active=True, target_2_x=-1500, target_2_y=2100),
    dict(target_2_active=True, target_2_x=100),
    dict(target_1_x=100, zone_4_occupancy=False),
    dict(assumed_present=True), dict(zone_2_occupancy=True),
])
def test_unsafe_radar_vetoes_even_matching_camera(step, update):
    assert step(1, **SEATED) == "couch"
    assert step(2, "couch", 2, **update) == "conflict"
    assert step(3, "desk", 3) == "desk"


def test_backwards_clock_and_desk_block_old_coordinates(step):
    assert step(2, **SEATED) == "couch"
    assert step(1) == "conflict"
    assert step(3) == "unknown"
    assert step(4, "desk", 4, **SINK) == "desk"
    assert step(5) == "unknown"
    assert step(6, target_1_x=-1510, target_1_y=2150) == "kitchen"


def test_replay_after_desk_does_not_block_a_later_capture(step):
    assert step(1, "couch", 1, **SEATED) == "couch"
    assert step(2, "desk", 2) == "desk"
    assert step(3, "couch", 1) == "unknown"
    assert step(3.1, "couch", 2.9) == "couch"


def test_desk_repeated_polls_never_extend_the_veto(step):
    assert step(1, "desk", 1) == "desk"
    for now in (1.5, 2, 2.5, 3, 3.5):
        assert step(now, "desk", 1) == "hold_desk"
    assert step(4, "couch", 3.3) == "couch"


@pytest.mark.parametrize("now", [7, 31])
def test_expired_room_cannot_conflict_with_outside_target(step, now):
    assert step(1, **SEATED) == "couch"
    assert step(2, target_1_active=False, zone_4_occupancy=False) == "hold_couch"
    assert step(now, target_1_active=True, target_1_x=100, target_1_y=400) == "unknown"
