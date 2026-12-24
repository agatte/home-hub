"""Kitchen pulse regression using the real navigation loops and in-memory Hue."""
from datetime import timedelta, timezone

import pytest

from backend.services.presence_fusion import PresenceReading
from tests.test_kitchen_navigation_handoff import Walk


@pytest.fixture
def walk(monkeypatch, mock_hue, mock_hue_v2, mock_ws):
    return Walk(monkeypatch, mock_hue, mock_hue_v2, mock_ws)


def prepare(walk, hour, mode):
    walk.start = walk.start.replace(hour=hour)
    walk.engine._current_mode = mode
    for light in ("1", "3", "4"):
        walk.bridge._lights[light].update(on=False, bri=0)
        walk.engine._last_applied_per_light[light] = {"on": False, "bri": 0}
    channel = walk.engine._camera_service
    channel.enabled = True
    channel.ema_lux = 10
    channel.baseline_lux = 100


async def tick(walk, seconds, zone=None, *, ready=True):
    now = (walk.start + timedelta(seconds=seconds)).astimezone(timezone.utc)
    walk.engine._camera_service.last_lux_update = now
    await walk.tick(seconds, zone, ready=ready)


async def latitude_only(walk, t):
    """Keep Latitude reporting absence without refreshing the Desktop source."""
    walk.now = walk.start + timedelta(seconds=t)
    now = walk.now.astimezone(timezone.utc)
    walk.engine._camera_service.last_lux_update = now
    walk.fusion.on_observation(PresenceReading(
        source="latitude", captured_at=now, face_present=False, zone=None,
    ))
    await walk.desk._check()
    await walk.transit._check()


@pytest.mark.parametrize("mode,hour,origin", [
    ("watching", 12, "desk"), ("working", 12, "desk"), ("relax", 22, "bed"),
    ("relax", 22, "desk"),
])
@pytest.mark.parametrize("fresh_absence", [False, True])
async def test_retained_desktop_origin_is_not_a_departure(walk, mode, hour, origin, fresh_absence):
    prepare(walk, hour, mode)
    await tick(walk, 0, origin)
    for t in range(2, 322, 2):
        if t == 20 and fresh_absence:
            await tick(walk, t)
        else:
            await latitude_only(walk, t)
    assert walk.commands("3") == walk.commands("4")
    assert [c["on"] for c in walk.commands("3")] == ([True] if fresh_absence else [])
    if not fresh_absence:
        # A genuine reappearance and later departure re-arm the ordinary trip.
        await tick(walk, 322, origin)
        for t in range(324, 354, 2):
            await tick(walk, t)
        assert [c["on"] for c in walk.commands("3")] == [True]


@pytest.mark.parametrize("hour,at,return_delay", [(19, 26, 4), (22, 26, 4), (23, 24, 2)])
@pytest.mark.parametrize("event", ["sustained", "cached", "late", "flicker", "manual", "couch", "bed"])
async def test_desk_streak_needs_distinct_observations(walk, hour, at, return_delay, event):
    prepare(walk, hour, "working")
    await tick(walk, 0, "desk")
    for t in range(2, at + 1, 2):
        await tick(walk, t)
    assert [c["on"] for c in walk.commands("3")] == [True]
    if event == "manual":
        walk.engine.mark_light_manual("3", {"on": False})
    first = at + 2
    await tick(walk, first, event if event in ("couch", "bed") else "desk")
    for delay in range(2, 15, 2):
        if event in ("cached", "late") and delay < 14:
            await latitude_only(walk, first + delay)
        elif event in ("sustained", "manual", "late"):
            await tick(walk, first + delay, "desk")
        else:
            await tick(walk, first + delay)
        if event == "sustained":
            assert len(walk.commands("3")) == 1 + int(delay >= return_delay)
    if event in ("sustained", "couch", "bed"):
        assert walk.commands("3") == walk.commands("4")
        assert len(walk.commands("3")) == 2
    else:
        assert len(walk.commands("3")) == 1


@pytest.mark.parametrize("event", ["idle", "couch", "desk", "bed"])
async def test_normal_transit_release_is_immediate(walk, event):
    prepare(walk, 22, "relax")
    await tick(walk, 0, "couch")
    for t in range(2, 14, 2):
        await tick(walk, t)
    assert walk.transit.active
    if event == "idle":
        walk.engine._current_mode = "idle"
    await tick(walk, 14, None if event == "idle" else event)
    assert not walk.transit.active
    assert walk.commands("3") == walk.commands("4")
    assert len(walk.commands("3")) == 2


@pytest.mark.parametrize("hour,at,span,release", [
    (22, 26, 0.1, False), (22, 26, 2, False), (22, 26, 2.999, False),
    (22, 26, 3, True), (22, 26, 3.95, True),
    (23, 24, 0.1, False), (23, 24, 0.999, False),
    (23, 24, 1, True), (23, 24, 1.95, True),
])
async def test_polling_cannot_extend_a_short_pair_of_captures(walk, hour, at, span, release):
    prepare(walk, hour, "working")
    await tick(walk, 0, "desk")
    for t in range(2, at + 1, 2):
        await tick(walk, t)
    # The first Desk report precedes the poll by 50ms. Deliver two
    # captures, then continue polling only the unchanging Desktop value.
    first = at + 1.95
    await walk.tick(first, "desk", poll=False)
    await latitude_only(walk, at + 2)
    await walk.tick(first + span, "desk", poll=False)
    await latitude_only(walk, at + 6)
    assert len(walk.commands("3")) == 1 + int(release)
    assert walk.commands("3") == walk.commands("4")


@pytest.mark.parametrize("last_couch", [6, 8, 24])
@pytest.mark.parametrize("old", ["desk", "bed"])
@pytest.mark.parametrize("fresh_return", [None, "desk", "bed", "couch"])
async def test_desktop_label_predating_confirmed_couch_trip_cannot_end_it(
    walk, old, fresh_return, last_couch,
):
    prepare(walk, 22, "relax")
    await tick(walk, 0, old)
    # Desktop falls silent. A later strong Latitude Couch observation
    # and fresh negative reports independently establish the next trip.
    for t in range(2, last_couch + 2, 2):
        walk.now = walk.start + timedelta(seconds=t)
        walk.camera.update(last_detection="present", zone="couch", detection_source="yolo")
        walk.fusion.on_observation(PresenceReading(
            source="latitude", captured_at=walk.now.astimezone(timezone.utc),
            face_present=True, zone="couch", detection_source="yolo",
        ))
        await walk.desk._check()
        await walk.transit._check()
    walk.camera.update(last_detection="absent", zone=None, detection_source=None)
    for t in range(last_couch + 2, 52, 2):
        await latitude_only(walk, t)
    assert walk.transit.active
    assert len(walk.commands("3")) == 1
    if fresh_return:
        await tick(walk, 52, fresh_return)
        assert not walk.transit.active
        assert len(walk.commands("3")) == 2
    assert walk.commands("3") == walk.commands("4")


@pytest.mark.parametrize("mode,hour,origin", [
    ("working", 12, "desk"), ("relax", 22, "bed"), ("relax", 22, "desk"),
])
@pytest.mark.parametrize("negative,expected", [(30, True), (36, True), (38, False), (82, False)])
async def test_delayed_desktop_departure_after_retained_label(walk, mode, hour, origin, negative, expected):
    prepare(walk, hour, mode)
    await tick(walk, 0, origin)
    for t in range(2, 90, 2):
        if t < negative:
            await latitude_only(walk, t)
        else:
            await tick(walk, t)
        assert len(walk.commands("3")) == int(expected and t >= negative)
    assert walk.commands("3") == walk.commands("4")


@pytest.mark.parametrize("interruption", ["idle", "manual", "desk", "unknown", "gap"])
async def test_late_desktop_confirmation_respects_interruptions(walk, interruption):
    prepare(walk, 12, "working")
    await tick(walk, 0, "desk")
    for t in range(2, 30, 2):
        await latitude_only(walk, t)
    assert not walk.commands("3")
    if interruption == "manual":
        walk.engine.mark_light_manual("3", {"on": False})
    elif interruption == "idle":
        walk.engine._current_mode = "idle"
        await latitude_only(walk, 30)
        walk.engine._current_mode = "working"
    elif interruption == "desk":
        await tick(walk, 30, "desk")
    elif interruption == "unknown":
        await tick(walk, 30, ready=False)
    await tick(walk, 60 if interruption == "gap" else 32)
    assert not walk.commands("3")
    if interruption != "manual":
        assert not walk.commands("4")


@pytest.mark.parametrize("origin", ["desk", "bed"])
@pytest.mark.parametrize("event", ["unknown", "segmenter", "segmenter_exit", "cleared", "late", "repeat"])
async def test_desktop_departure_is_independent_of_retained_label(walk, origin, event):
    prepare(walk, 22, "relax")
    await tick(walk, 0, origin)
    for t in range(2, 90, 2):
        if (t == 20 and event == "cleared") or (t == 30 and event in {"late", "segmenter_exit"}):
            await tick(walk, t)
            continue
        if t == 26:
            person = event in {"segmenter", "segmenter_exit"}
            walk.fusion.on_observation(PresenceReading(
                source="desktop", captured_at=walk.start + timedelta(seconds=t),
                face_present=True if person else None,
                detection_source="segmenter" if person else None,
            ))
        await latitude_only(walk, t)
        if event in {"late", "segmenter_exit"} and t < 30:
            assert not walk.commands("3")
    assert len(walk.commands("3")) == int(event in {"cleared", "late", "segmenter_exit"})
    if event == "repeat":
        await tick(walk, 90, origin)
        for t in range(92, 124, 2):
            await tick(walk, t)
        assert len(walk.commands("3")) == 1
    assert walk.commands("3") == walk.commands("4")
