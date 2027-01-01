"""Recovery must not join two partial walks or strand a path already lit."""
import asyncio
from types import SimpleNamespace

import pytest

from tests.test_kitchen_navigation_handoff import Walk


@pytest.fixture
def trip(monkeypatch, mock_hue, mock_hue_v2, mock_ws):
    return Walk(monkeypatch, mock_hue, mock_hue_v2, mock_ws)


def bind(trip, camera):
    trip.engine.set_camera_service(camera)
    trip.desk.set_camera_service(camera)
    trip.transit.set_camera_service(camera)


def replace_camera(trip):
    old = trip.desk._camera
    old.get_status = lambda: {"enabled": False}
    bind(trip, SimpleNamespace(get_status=lambda: trip.camera))


async def leave_until(trip, hour, end):
    trip.start = trip.start.replace(hour=hour)
    await trip.tick(0, "desk")
    for t in range(2, end + 1, 2):
        await trip.tick(t)


@pytest.mark.parametrize("hour,owner", [(12, "transit"), (5, "desk_exit_kitchen"), (4, "corridor")])
@pytest.mark.parametrize("at", [0, 20])
async def test_replacement_requires_new_sighting_then_full_exit(trip, hour, owner, at):
    await leave_until(trip, hour, at)
    replace_camera(trip)
    # Even a cached, still-fresh Desktop sighting cannot re-arm the walk.
    await trip.desk._check()
    await trip.transit._check()
    for t in range(at + 2, 43, 2):
        await trip.tick(t)
    trip.bridge.set_light.assert_not_called()
    await trip.tick(44, "desk")
    for t in range(46, 73, 2):
        await trip.tick(t)
    assert trip.writers("3") == trip.writers("4") == [owner]


async def test_same_camera_does_not_interrupt_existing_dwell(trip):
    await leave_until(trip, 5, 24)
    bind(trip, trip.desk._camera)
    await trip.tick(26)
    assert trip.writers("1") == ["transit"]
    assert trip.writers("3") == trip.writers("4") == ["desk_exit_kitchen"]


@pytest.mark.parametrize("hour,at", [(12, 26), (5, 26), (4, 22), (4, 24)])
@pytest.mark.parametrize("detach", [False, True])
async def test_change_while_queued_rejects_old_departure(trip, hour, at, detach):
    await leave_until(trip, hour, at - 2)
    before = dict(trip.engine._transit_light_overrides)
    trip.bridge.set_light.reset_mock()
    async with trip.engine.lighting_transition_boundary.serialized():
        pending = asyncio.create_task(trip.tick(at))
        await asyncio.sleep(0)
        assert not pending.done()
        if detach:
            bind(trip, None)
        else:
            replace_camera(trip)
    await pending
    trip.bridge.set_light.assert_not_called()
    assert trip.engine._transit_light_overrides == before
    if not detach:
        for t in range(at + 2, at + 17, 2):
            await trip.tick(t)
        assert not trip.writers("3") and not trip.writers("4")
        assert not trip.engine._transit_light_overrides


async def test_first_ramp_survives_only_for_normal_linger(trip):
    await leave_until(trip, 4, 22)
    assert trip.writers("1") == ["corridor"]
    original = trip.engine._transit_light_overrides["1"]
    replace_camera(trip)
    await trip.tick(24)
    assert not trip.commands("3") and not trip.commands("4")
    await trip.tick(32)
    assert trip.engine._transit_light_overrides["1"] == original
    await trip.tick(34)
    assert not trip.writers("3") and not trip.writers("4")
    assert not trip.engine._transit_light_overrides


async def test_held_pair_keeps_lease_but_restarts_return_debounce(trip):
    await leave_until(trip, 5, 28)
    await trip.tick(30, "desk")
    assert set(trip.engine._transit_light_overrides) == {"3", "4"}
    original = dict(trip.engine._transit_light_overrides)
    replace_camera(trip)
    await trip.tick(34, "desk")
    assert trip.engine._transit_light_overrides == original
    await trip.tick(38, "desk")
    assert not trip.engine._transit_light_overrides


async def test_failed_restart_releases_through_normal_owner_checks(trip):
    await leave_until(trip, 5, 28)
    assert set(trip.engine._transit_light_overrides) == {"1", "3", "4"}
    trip.engine.mark_light_manual("4", {"on": False})
    target = trip.engine._state.manual_light_targets["4"].copy()
    assert target["on"] is False
    trip.bridge.set_light.reset_mock()
    bind(trip, None)
    trip.bridge.set_light.assert_not_called()
    await trip.tick(30)
    assert not trip.desk.active and not trip.transit.active
    assert not trip.engine._transit_light_overrides
    assert not trip.commands("4")
    assert trip.engine._state.manual_light_targets["4"] == target


async def test_replacement_during_failed_receipt_never_replays_departure(trip):
    await leave_until(trip, 5, 24)
    sent, resume = asyncio.Event(), asyncio.Event()

    async def uncertain(lid, state):
        if lid == "4":
            sent.set()
            await resume.wait()
            return False
        return True

    trip.bridge.set_light.side_effect = uncertain
    pending = asyncio.create_task(trip.tick(26))
    await asyncio.wait_for(sent.wait(), timeout=3)
    replace_camera(trip)
    resume.set()
    await pending
    assert not trip.engine._transit_light_overrides
    trip.bridge.set_light.reset_mock()
    for t in range(28, 51, 2):
        await trip.tick(t)
    trip.bridge.set_light.assert_not_called()


@pytest.mark.parametrize("hour", [4, 5, 12])
async def test_cold_attach_recovers_on_an_independent_walk(trip, hour):
    bind(trip, None)
    await leave_until(trip, hour, 28)
    trip.bridge.set_light.assert_not_called()
    bind(trip, SimpleNamespace(get_status=lambda: trip.camera))
    await trip.tick(30, "desk")
    for t in range(32, 61, 2):
        await trip.tick(t)
    assert all(len(trip.writers(lid)) == 1 for lid in "134")


async def test_same_instance_reattached_during_native_dispatch(trip, monkeypatch):
    from tests.test_ws_manual_light_guard import soft_latched_bridge

    _, hue, _, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    trip.engine._hue = hue
    hue.set_transition_boundary(trip.engine.lighting_transition_boundary)
    await leave_until(trip, 5, 24)
    queued, resume = asyncio.Event(), asyncio.Event()
    original = asyncio.to_thread

    async def gate(fn, *args, **kwargs):
        if fn.__name__ == "guarded_call":
            queued.set()
            await resume.wait()
        return await original(fn, *args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", gate)
    pending = asyncio.create_task(trip.tick(26))
    try:
        await asyncio.wait_for(queued.wait(), 3)
        camera = trip.desk._camera
        bind(trip, None)
        bind(trip, camera)
    finally:
        resume.set()
    await pending
    assert not calls and not trip.engine._transit_light_overrides
