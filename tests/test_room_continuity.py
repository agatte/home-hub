"""Synthetic monotonic times and already-confirmed room labels only."""

import pytest

from backend.services.room_continuity import RoomContinuity


@pytest.mark.parametrize("room", ["bed", "couch", "kitchen"])
def test_missing_or_repeated_reports_never_move_the_evidence_deadline(room):
    step = RoomContinuity().step
    assert step(0, None, None) == "unknown"
    assert step(1, room, 0) == room
    for t in (1, 1.5, 2, 2.999):
        assert step(t, room, 0) == "hold_" + room
    for t in (3, 5, 5.999):
        assert step(t, None, None) == "hold_" + room
    for t in (6, 30, 600):
        assert step(t, None, None) == "unknown"


def test_lying_down_no_longer_visible_then_seen_again():
    step = RoomContinuity().step
    assert step(10, "bed", 10) == "bed"
    assert step(12, None, None) == "hold_bed"
    assert step(13, "bed", 12.5) == "bed"
    assert step(18, None, None) == "hold_bed"
    assert step(18.5, None, None) == "unknown"
    assert step(600, None, None) == "unknown"
    assert step(602, "bed", 601) == "bed"


def test_distinct_confirmations_move_between_rooms_immediately():
    step = RoomContinuity().step
    for t, room in enumerate(("bed", "couch", "kitchen", "couch", "bed")):
        assert step(t, room, t) == room
        assert step(t + 0.5, None, None) == "hold_" + room


@pytest.mark.parametrize("room, stamp", [
    ("couch", 9), ("kitchen", 10), ("couch", 13), ("bed", None),
    (None, 11), ("unknown", 11), ("hold_couch", 11), ("lying", 11),
    ("couch", float("nan")), ("couch", float("inf")), ("couch", -1),
    ("couch", True), ("couch", "11"), ("couch", 10**1000),
])
def test_invalid_or_conflicting_report_cancels_and_fences_existing_memory(room, stamp):
    step = RoomContinuity().step
    assert step(10, "couch", 10) == "couch"
    assert step(12, room, stamp) == "unknown"
    assert step(12, None, None) == "unknown"
    assert step(12, "kitchen", 11) == "unknown"
    assert step(12.1, "kitchen", 12.1) == "kitchen"


def test_even_matching_explicit_reports_go_stale_at_three_seconds():
    step = RoomContinuity().step
    assert step(2.999, "bed", 0) == "bed"
    assert step(3, "bed", 0) == "unknown"
    assert step(4, None, None) == "unknown"


@pytest.mark.parametrize("reset", [True, None, 0])
def test_reset_overrides_simultaneous_evidence_and_prevents_replay(reset):
    step = RoomContinuity().step
    assert step(1, "kitchen", 1) == "kitchen"
    assert step(2, "couch", 2, reset=reset) == "unknown"
    assert step(2.5, None, None) == "unknown"
    assert step(3, "couch", 2) == "unknown"
    assert step(4, "couch", 4) == "couch"


@pytest.mark.parametrize("now", [None, False, -1, 9, float("inf"), float("nan")])
def test_clock_failure_cannot_reopen_the_prior_window(now):
    step = RoomContinuity().step
    assert step(10, "bed", 10) == "bed"
    assert step(now, None, None) == "unknown"
    assert step(10, "bed", 10) == "unknown"
    assert step(11, None, None) == "unknown"
