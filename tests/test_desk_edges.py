"""Bounded desktop periphery samples through the real ScreenSync write boundary."""
import asyncio
import time
from types import SimpleNamespace

import pytest

from backend.services.lighting_authority import DeskAcceptanceGuard
from backend.services.lux_channel import LuxChannel
from tests import test_screen_sync_route as fixtures

desk_fill_rig = fixtures.desk_fill_rig

BLUE = (0, 0, 255)
RED = (255, 0, 0)


@pytest.fixture(params=["gaming", "watching"])
async def desk(desk_fill_rig, request):
    _, engine, sync, presence, hue = desk_fill_rig
    engine._manual_override = False
    engine._override_mode = None
    engine._current_mode = request.param
    rig = SimpleNamespace(
        engine=engine, sync=sync, presence=presence, hue=hue, mode=request.param,
        current=True, period="evening",
    )
    engine._get_time_period = lambda now=None: rig.period
    if rig.mode == "gaming":
        sync.publish_accepted_gaming_state({
            "2": {"on": True, "ct": 370, "bri": 196},
            "5": {"on": True, "ct": 370, "bri": 46},
        })
    try:
        yield rig
    finally:
        await engine.close()


def receipt(desk):
    return DeskAcceptanceGuard(desk.engine, desk.presence, time.monotonic() + 8)


async def send(desk, lid="2", edge=BLUE, **changes):
    options = dict(
        source="desktop", zone="desk", period=desk.period,
        physical_acceptance=receipt(desk), final_guard=lambda: True,
        desk_ct_claim_current=lambda: desk.current,
    )
    if edge is not None:
        options["desk_edge"] = edge
    options.update(changes)
    if desk.mode == "watching":
        return await desk.sync.apply_watching_daylight(lid, **options)
    # The ordinary RGB sample is deliberately independent of the local edge.
    return await desk.sync.apply_color(lid, 255, 255, 255, "gaming", **options)


@pytest.mark.parametrize("period,shade,glass,trim", [
    ("day", 210, 56, (0, 0)), ("evening", 196, 46, (5, 2)),
    ("night", 105, 34, (2, 2)), ("late_night", 80, 22, (2, 2)),
])
async def test_balanced_fill_matches_period_and_does_not_rewrite_baseline(desk, period, shade, glass, trim):
    desk.period = period
    plan = {"2": {"on": True, "ct": 370, "bri": shade},
            "5": {"on": True, "ct": 425, "bri": glass}}
    if desk.mode == "gaming":
        desk.sync.publish_accepted_gaming_state(plan)
    for lid, color, maximum, change in zip("25", (BLUE, RED), (53, 63), trim):
        assert await send(desk, lid, None)
        base = desk.hue.last_for(lid)
        assert await send(desk, lid, color)
        target = desk.hue.last_for(lid)
        assert target.keys() == {"bri", "sat", "hue", "transitiontime"}
        assert target["sat"] == maximum and target["hue"] == (43690 if lid == "2" else 0)
        assert target["bri"] == base["bri"] - (change if desk.mode == "gaming" else 0)
        assert desk.sync.last_applied_bri(lid) == target["bri"]
        assert desk.sync.fresh_authoritative_state(lid) == {
            k: v for k, v in target.items() if k != "transitiontime"
        }
        count = len(desk.hue.calls)
        assert await send(desk, lid, color)
        assert len(desk.hue.calls) == count
        assert await send(desk, lid, None)
        assert len(desk.hue.calls) == count + 1
        restored = desk.hue.last_for(lid)
        assert restored == {k: v for k, v in base.items() if k != "on"}
        assert await send(desk, lid, None)
        assert len(desk.hue.calls) == count + 1
    if desk.mode == "gaming":
        assert desk.sync._accepted_gaming_targets == plan


@pytest.mark.parametrize("quiet", [(1, 1, 5), (255, 255, 255), (88, 90, 88)])
async def test_quiet_edge_releases_tint_and_recurring_color_settles(desk, quiet):
    assert await send(desk)
    assert await send(desk, edge=RED)
    transition = desk.hue.last_for("2")
    assert 43690 < transition["hue"] < 65535 and transition["sat"] < 53
    for _ in range(20):
        assert await send(desk, edge=RED)
    settled = len(desk.hue.calls)
    assert settled < 15
    assert await send(desk, edge=quiet)
    assert desk.hue.last_for("2").keys() == {"ct", "bri", "transitiontime"}
    assert await send(desk, edge=quiet)
    assert len(desk.hue.calls) == settled + 1


@pytest.mark.parametrize("change", [
    dict(zone="bed"), dict(source="laptop"), dict(physical_acceptance=None),
    dict(final_guard=None), dict(final_guard=lambda: False), dict(desk_ct_claim_current=None),
    dict(desk_neutral_page=True), dict(edge=(1, 2)), dict(edge=(0, -1, 256)),
    dict(edge=(True, 0, 0)), dict(edge=(1.0, 2, 3)), dict(period="unknown"),
])
async def test_ineligible_sample_does_not_write_or_renew(desk, change):
    assert await send(desk)
    stamp = desk.sync.last_color_at
    assert not await send(desk, **change)
    assert len(desk.hue.calls) == 1 and desk.sync.last_color_at == stamp


async def test_no_new_lamp_or_manual_power_authority(desk):
    desk.sync._targets.append("1")
    assert not await send(desk, "1")
    desk.engine.mark_light_manual("2", {"on": False})
    assert not await send(desk)
    assert await send(desk, "5")
    assert desk.hue.lights_touched() == ["5"] and "on" not in desk.hue.calls[0][1]


async def test_lost_desk_releases_hold_and_forces_real_static_restore(desk):
    state = {"2": {"on": True, "ct": 370, "bri": 160}}
    await desk.engine._apply_per_light(state)
    assert await send(desk)
    assert await send(desk)
    desk.sync.refresh_watching_hold("desktop", ["2"])
    assert desk.sync.fresh_owned_light_ids() == {"2"}
    assert (await desk.engine._apply_per_light(state)).skipped == {"2"}
    desk.current = False
    assert desk.sync.fresh_owned_light_ids() == set()
    assert desk.sync.fresh_authoritative_state("2") is None
    assert (await desk.engine._apply_per_light(state)).successful == {"2"}
    assert len(desk.hue.calls) == 3 and desk.hue.last_for("2") == state["2"]


async def test_guard_expiry_before_and_after_dispatch_does_not_publish(desk):
    expired = DeskAcceptanceGuard(desk.engine, desk.presence, time.monotonic() - 1)
    assert not await send(desk, physical_acceptance=expired)
    assert not desk.hue.calls
    assert await send(desk)
    stamp = desk.sync.last_color_at
    real = desk.hue.set_light

    async def lost(lid, target):
        result = await real(lid, target)
        desk.presence.invalidate_source("desktop")
        return result

    desk.hue.set_light = lost
    assert not await send(desk, edge=RED)
    assert desk.sync.last_color_at == stamp
    assert desk.sync.fresh_authoritative_state("2") is None


@pytest.mark.parametrize("desk", ["gaming"], indirect=True)
async def test_no_missing_off_or_named_palette_replaced_and_no_dimming_below_floor(desk):
    for plan in [{}, {"2": {"on": False, "ct": 370, "bri": 100}},
                 {"2": {"on": True, "hue": 6000, "sat": 200, "bri": 155}}]:
        desk.sync.publish_accepted_gaming_state(plan)
        assert not await send(desk)
    assert not desk.hue.calls
    for level in [47, 125, 127]:
        desk.sync.publish_accepted_gaming_state({"2": {"on": True, "ct": 370, "bri": level}})
        assert await send(desk)
        assert desk.hue.last_for("2")["bri"] == min(level, 125)
    desk.period = "night"
    channel = desk.engine._bedroom_lux = LuxChannel("bedroom", 100)
    channel.update(30)
    snapshot = channel.snapshot("bedroom", 30)
    desk.sync.publish_accepted_gaming_state({"2": {"on": True, "ct": 370, "bri": 105}})
    assert await send(desk, physical_acceptance=receipt(desk).with_lux(channel, snapshot),
                      gaming_comfort=(snapshot, 120, None))
    assert desk.hue.last_for("2")["bri"] == 132


@pytest.mark.parametrize("desk", ["watching"], indirect=True)
async def test_watching_final_cap_vetoes_tint_and_dedup(desk):
    assert await send(desk)
    stamp = desk.sync.last_color_at
    for color in [BLUE, RED]:
        assert not await send(desk, edge=color, watching_ceiling=lambda lid, bri: (10, None, 0))
    assert desk.sync.last_color_at == stamp and len(desk.hue.calls) == 1


async def test_rejected_return_to_white_cannot_hide_the_next_restore(desk):
    assert await send(desk, edge=None)
    assert await send(desk)
    stamp = desk.sync.last_color_at
    assert not await send(desk, edge=None, final_guard=lambda: False)
    assert desk.sync.last_color_at == stamp and len(desk.hue.calls) == 2
    assert await send(desk, edge=None)
    assert len(desk.hue.calls) == 3
    assert desk.hue.last_for("2").keys() == {"ct", "bri", "transitiontime"}


async def test_queued_edge_cannot_inherit_a_later_camera_confirmation(desk):
    captured = receipt(desk)
    async with desk.engine.lighting_transition_boundary.serialized():
        pending = asyncio.create_task(send(desk, physical_acceptance=captured))
        await asyncio.sleep(0)
        reading = desk.presence.get_source_reading("desktop")
        desk.presence.invalidate_source("desktop")
        desk.presence.on_observation(reading)
    assert not await pending
    assert not desk.hue.calls and not desk.sync.fresh_owned_light_ids()


async def test_bridge_ack_does_not_grant_power_or_keep_uncertain_tint(desk):
    from backend.services.hue_service import HueService

    hue = HueService("memory", "memory")
    hue._connected = True
    calls = []

    def bridge(lid, command):
        calls.append(command)
        if len(calls) == 2:
            # A partial ACK must not let the first color suppress another write.
            return [[{"success": {f"/lights/{lid}/state/bri": command["bri"]}}]]
        return [[{"success": {f"/lights/{lid}/state/{k}": v}} for k, v in command.items()]]

    hue._bridge = SimpleNamespace(set_light=bridge)
    hue.set_transition_boundary(desk.engine.lighting_transition_boundary)
    desk.sync._hue = hue
    assert await send(desk)
    assert not await send(desk, edge=RED)
    assert desk.sync.fresh_authoritative_state("2") is None
    assert await send(desk)
    assert await send(desk, edge=None)
    assert len(calls) == 4 and calls[0] == calls[2]
    assert all("on" not in cmd and not {"hue", "ct"} <= cmd.keys() for cmd in calls)
    assert "ct" in calls[-1] and "hue" in calls[0]


@pytest.mark.parametrize("desk", ["gaming"], indirect=True)
async def test_glass_honors_desk_limit_after_a_brighter_room_plan(desk):
    desk.sync.publish_accepted_gaming_state({"5": {"on": True, "bri": 75, "ct": 370}})
    assert await send(desk, "5")
    assert desk.hue.last_for("5")["bri"] <= 46
    for _ in range(2):
        assert await send(desk, "5", edge=None)
        assert desk.hue.last_for("5")["bri"] <= 46
        assert "ct" in desk.hue.last_for("5")


@pytest.mark.parametrize("desk", ["gaming"], indirect=True)
@pytest.mark.parametrize("lid,base,ordinary,fire", [
    ("2", 134, 132, 112), ("5", 33, 31, 28),
    ("2", 105, 103, 103), ("5", 24, 24, 24),
])
async def test_night_fire_caps_only_current_tint_then_restores_identical_edge(
    desk, lid, base, ordinary, fire,
):
    desk.period = "night"
    plan = {lid: {"on": True, "bri": base, "ct": 370}}
    desk.sync.publish_accepted_gaming_state(plan)
    for cue, expected in [(False, ordinary), (True, fire), (True, fire), (False, ordinary)]:
        assert await send(desk, lid, valheim_fire=cue)
        command = desk.hue.last_for(lid)
        assert command["bri"] == expected
        assert command.keys() == {"hue", "sat", "bri", "transitiontime"}
        assert desk.sync.fresh_authoritative_state(lid)["bri"] == expected
    assert len(desk.hue.calls) == (1 if ordinary == fire else 3)
    assert desk.hue.calls[0] == desk.hue.calls[-1]
    assert desk.sync._accepted_gaming_targets == plan


@pytest.mark.parametrize("desk", ["gaming"], indirect=True)
@pytest.mark.parametrize("lux,expected", [(30, 132), (100, 120), (180, 112)])
async def test_night_fire_keeps_actual_camera_minimum(desk, lux, expected):
    desk.period = "night"
    channel = desk.engine._bedroom_lux = LuxChannel("bedroom", 100)
    channel.update(lux)
    snapshot = channel.snapshot("bedroom", 30)
    assert await send(
        desk, valheim_fire=True, physical_acceptance=receipt(desk).with_lux(channel, snapshot),
        gaming_comfort=(snapshot, 120, None),
    )
    assert desk.hue.last_for("2")["bri"] == expected


@pytest.mark.parametrize("desk", ["gaming"], indirect=True)
@pytest.mark.parametrize("period,shade,glass,expected", [
    ("day", 230, 56, (208, 56)),
    ("day", 160, 56, (160, 56)),
    ("evening", 196, 46, (170, 41)),
    ("night", 134, 33, (112, 28)),
    ("late_night", 95, 29, (80, 20)),
])
async def test_fire_fill_then_same_picture_without_fire(desk, period, shade, glass, expected):
    desk.period = period
    plan = {lid: {"on": True, "bri": level, "ct": 370}
            for lid, level in zip("25", (shade, glass))}
    desk.sync.publish_accepted_gaming_state(plan)
    for lid, target in zip("25", expected):
        assert await send(desk, lid)
        ordinary = desk.hue.last_for(lid)
        assert await send(desk, lid, valheim_fire=True)
        assert desk.hue.last_for(lid)["bri"] == target
        assert "on" not in desk.hue.last_for(lid)
        assert await send(desk, lid)
        assert desk.hue.last_for(lid) == ordinary


@pytest.mark.parametrize("desk", ["gaming"], indirect=True)
async def test_day_fire_caps_neutral_shade_and_restores_white(desk):
    desk.period = "day"
    desk.sync.publish_accepted_gaming_state({"2": {"on": True, "bri": 253, "ct": 300}})
    for cue, expected in [(True, 208), (True, 208), (False, 253)]:
        assert await send(desk, edge=(125, 125, 125), valheim_fire=cue)
        command = desk.hue.last_for("2")
        assert command["bri"] == expected and command["ct"] == 300
        assert "on" not in command
    assert len(desk.hue.calls) == 2


@pytest.mark.parametrize("desk", ["gaming"], indirect=True)
async def test_fire_needs_qualified_edge_and_preserves_owner_dimming(desk):
    desk.period = "night"
    assert not await send(desk, edge=None, valheim_fire=True)
    assert not await send(desk, valheim_fire=True, final_guard=lambda: False)
    assert not await send(desk, valheim_fire=True, physical_acceptance=None)
    desk.engine.update_mode_brightness({"gaming": .5})
    plan = desk.engine._apply_brightness_multiplier(
        {"2": {"on": True, "bri": 196, "ct": 370}}, "gaming",
    )
    desk.sync.publish_accepted_gaming_state(plan)
    assert await send(desk, valheim_fire=True)
    assert desk.hue.last_for("2")["bri"] == 96
