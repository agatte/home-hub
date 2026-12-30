"""Synthetic observations only. No wall clock, live sensor, cameras or lamps."""

from types import SimpleNamespace

import pytest

from backend.services.lite_room_trial import LiteRoomObserver, LiteRoomTrial


def seen(trial, when, room="couch", *, stamp=None, **flags):
    return trial.observe(when, zone=room, observed_at=when if stamp is None else stamp,
                         eligible=True, **flags)


def established(room="couch"):
    trial = LiteRoomTrial()
    assert seen(trial, 0, room) == "unknown"
    assert seen(trial, 0.5, room) == room
    return trial


@pytest.mark.parametrize("room", ["couch", "kitchen"])
def test_clean_gap_never_rolls_forward(room):
    trial = established(room)
    for tick in range(1, 11):
        assert trial.observe(0.5 + tick / 2, eligible=True) == "hold_" + room
    assert trial.observe(6.499, eligible=True) == "hold_" + room
    assert trial.observe(6.5, eligible=True) == "unknown"
    assert trial.observe(19, eligible=True) == "unknown"
    assert seen(trial, 20, room) == "unknown"


def test_timestamp_not_poll_count_or_delivery_time():
    trial = LiteRoomTrial()
    assert seen(trial, 1) == "unknown"
    assert seen(trial, 1.5, stamp=1) == "unknown"
    assert seen(trial, 2, stamp=1) == "unknown"
    assert seen(trial, 2.5, stamp=1.5) == "couch"
    assert seen(trial, 3, stamp=1.5) == "hold_couch"
    assert trial.observe(7.5, eligible=True) == "unknown"


def test_entry_requires_a_fresh_pair_even_without_intermediate_poll():
    trial = LiteRoomTrial()
    assert seen(trial, 0) == "unknown"
    assert seen(trial, 3) == "unknown"
    assert seen(trial, 4) == "couch"
    assert seen(trial, 10) == "unknown"
    assert seen(trial, 10.5) == "couch"


def test_clean_recovery_before_deadline():
    trial = established()
    assert trial.observe(5.5, eligible=True) == "hold_couch"
    assert seen(trial, 6) == "couch"


def test_contrary_evidence_cancels_hold_and_requires_new_pair():
    trial = established()
    assert trial.observe(1, eligible=True) == "hold_couch"
    assert seen(trial, 2, "kitchen") == "unknown"
    assert trial.observe(3, eligible=True) == "unknown"
    assert seen(trial, 4, "kitchen") == "unknown"
    assert seen(trial, 5, "kitchen") == "kitchen"
    assert seen(trial, 6, "couch") == "unknown"
    assert seen(trial, 7, "couch") == "couch"


@pytest.mark.parametrize("veto", [
    {}, {"eligible": False}, {"eligible": 1}, {"eligible": True, "blocked": True},
    {"eligible": True, "ambiguous": True}, {"eligible": True, "blocked": None},
    {"eligible": True, "ambiguous": None},
])
def test_veto_forgets_room_and_refuses_pre_veto_replay(veto):
    trial = established()
    assert trial.observe(1, zone="couch", observed_at=1, **veto) == "unknown"
    assert seen(trial, 1.5, stamp=1) == "unknown"
    assert seen(trial, 2) == "unknown"
    assert seen(trial, 2.5) == "couch"


@pytest.mark.parametrize("now,zone,stamp", [
    (1, "kitchen", .5), (1, "couch", .4), (1, "hall", 1), (1, None, 1),
    (1, "couch", None), (1, "couch", True), (1, "couch", float("nan")),
    (1, "couch", 2), (4, "couch", 1), (float("inf"), "couch", 1),
    (False, "couch", 0), (.25, "couch", .25),
])
def test_invalid_or_disordered_evidence_breaks_continuity(now, zone, stamp):
    trial = established()
    assert trial.observe(now, eligible=True, zone=zone, observed_at=stamp) == "unknown"
    assert trial.observe(5, eligible=True) == "unknown"
    assert seen(trial, 5.5) == "unknown"


COUCH = [[500, 1800], [1600, 1800], [1600, 3400], [500, 3400]]
KITCHEN = [[-2800, 1200], [-1000, 1200], [-1000, 3200], [-2800, 3200]]


def source():
    flags = dict(assumed_present=False, occupancy=True, target_1_active=True,
                 target_2_active=False, target_3_active=False)
    return SimpleNamespace(_split=False, _firmware="1.6.0", _closed=False, _values=flags,
                           _times=dict.fromkeys(flags, 0))


def emit(reader, t, **updates):
    reader._values.update(updates)
    flags = [reader._values.get(f"target_{i}_active") for i in (1, 2, 3)]
    if flags.count(True) > 1:
        reader._split = True
    elif all(x is False for x in flags):
        reader._split = False
    reader._times.update(dict.fromkeys(updates, t))


@pytest.fixture
def confirmed():
    reader = source()
    observer = LiteRoomObserver(COUCH, KITCHEN)
    emit(reader, 1, target_1_x=900, target_1_y=2100)
    assert observer.sample(reader, 1) == "unknown"
    assert observer.sample(reader, 1.1) == "unknown"
    emit(reader, 1.5, target_1_x=920)
    assert observer.sample(reader, 1.5) == "unknown"
    emit(reader, 2, target_1_y=2200)
    assert observer.sample(reader, 2) == "couch"
    return observer, reader


def test_observer_distinguishes_stale_axes_from_clean_loss(confirmed):
    observer, reader = confirmed
    emit(reader, 3, target_1_x=915)
    assert observer.sample(reader, 3) == "hold_couch"
    assert observer.sample(reader, 5) == "unknown"
    emit(reader, 6, target_1_active=False)
    assert observer.sample(reader, 6) == "unknown"


def test_observer_handoff_and_bounded_hold(confirmed):
    observer, reader = confirmed
    emit(reader, 3, target_1_x=-1550, target_1_y=2100)
    assert observer.sample(reader, 3) == "unknown"
    emit(reader, 4, target_1_x=-1650, target_1_y=2100)
    assert observer.sample(reader, 4) == "kitchen"
    emit(reader, 5, target_1_active=False)
    assert observer.sample(reader, 5) == "hold_kitchen"
    assert observer.sample(reader, 9.99) == "hold_kitchen"
    assert observer.sample(reader, 10) == "unknown"


@pytest.mark.parametrize("updates", [
    dict(target_1_x=500), dict(target_1_x=-1700), dict(target_1_y=None),
    dict(target_1_x=False), dict(target_1_x=float("nan")), dict(assumed_present=True),
    dict(occupancy=False), dict(target_3_active=None), dict(target_2_active=True),
    dict(target_1_active=False, target_2_active=True, target_2_x=900, target_2_y=2000),
])
def test_observer_vetoes_cancel_hold(confirmed, updates):
    observer, reader = confirmed
    emit(reader, 3, **updates)
    assert observer.sample(reader, 3) == "unknown"
    emit(reader, 4, target_1_active=False, target_2_active=False,
         target_3_active=False, occupancy=True, assumed_present=False)
    assert observer.sample(reader, 4) == "unknown"


def test_observer_no_lingering_ghost(confirmed):
    observer, reader = confirmed
    emit(reader, 3, target_2_active=True)
    assert observer.sample(reader, 3) == "unknown"
    emit(reader, 4, target_2_active=False)
    for t in range(5, 10):
        emit(reader, t, target_1_x=900, target_1_y=2100)
        assert observer.sample(reader, t) == "unknown"


def test_observer_same_slot_reactivation_and_reader_replacement(confirmed):
    observer, reader = confirmed
    emit(reader, 3, target_1_active=False)
    assert observer.sample(reader, 3) == "hold_couch"
    emit(reader, 4, target_1_active=True, target_1_x=900, target_1_y=2100)
    assert observer.sample(reader, 4) == "unknown"
    emit(reader, 5, target_1_x=900, target_1_y=2100)
    assert observer.sample(reader, 5) == "unknown"
    replacement = source()
    emit(replacement, 6, target_1_x=900, target_1_y=2100)
    assert observer.sample(replacement, 6) == "unknown"


@pytest.mark.parametrize("timestamp", [None, 4, float("nan"), -1, False, 0.5])
def test_observer_bad_timestamp(confirmed, timestamp):
    observer, reader = confirmed
    reader._times["target_1_y"] = timestamp
    assert observer.sample(reader, 3) == "unknown"


def test_observer_invalid_or_ambiguous_outlines():
    with pytest.raises(ValueError):
        LiteRoomObserver([], KITCHEN)
    observer = LiteRoomObserver(COUCH, COUCH)
    reader = source()
    for t in (1, 2):
        emit(reader, t, target_1_x=900, target_1_y=2100)
        assert observer.sample(reader, t) == "unknown"


def test_split_between_samples_blocks_until_fresh_confirmation(monkeypatch):
    from backend.services import presence_lite

    clock = 1.
    monkeypatch.setattr(presence_lite, "monotonic", lambda: clock)
    reader = presence_lite.LiteReader("unused")
    reader._firmware = "1.6.0"
    observer = LiteRoomObserver(COUCH, KITCHEN)

    def report(t, **values):
        nonlocal clock
        clock = t
        for name, value in values.items():
            reader._fields[name] = name
            reader._update(SimpleNamespace(key=name, state=value, missing_state=False))

    report(1, **source()._values, target_1_x=900, target_1_y=2000)
    assert observer.sample(reader, 1) == "unknown"
    report(1.1, target_2_active=True)
    report(1.3, target_2_active=False)
    report(1.4, target_1_x=930, target_1_y=2050)
    assert observer.sample(reader, 1.5) == "unknown"
    report(1.8, target_1_x=940, target_1_y=2060)
    assert observer.sample(reader, 2) == "unknown"
    report(2.1, target_1_active=False)
    report(2.2, target_1_active=True, target_1_x=930, target_1_y=2050)
    assert observer.sample(reader, 2.5) == "unknown"
    report(2.8, target_1_x=940, target_1_y=2060)
    assert observer.sample(reader, 3) == "couch"
