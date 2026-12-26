"""Native Fire through the real Desk routes and an isolated Hue transport."""
from copy import deepcopy
from dataclasses import replace
from unittest.mock import AsyncMock, call

import pytest

from backend.services.automation_constants import SCREEN_SYNC_FRESH_SECONDS
from tests import test_desk_monitor as monitor

room = monitor.room
rig = monitor.rig


async def setup(r, period="late_night"):
    monitor._desk(r)
    r.engine._get_time_period = lambda now=None: period
    await monitor._activity(r, "gaming", foreground_kind="game")
    assert r.engine.current_mode == "gaming"
    r.primary["effects"]["effect_values"] = ["no_effect", "fire"]
    r.calls.clear()

    async def apply():
        path, data = r.calls[-1]
        assert path.endswith(r.primary["id"])
        if "effects" in data and not getattr(r, "sticky", False):
            r.primary["effects"]["status"] = data["effects"]["effect"]
        for field in ("on", "dimming"):
            if field in data:
                r.primary[field].update(data[field])

    r.on_write = apply
    return r.engine._bedroom_gradient


async def send(r, flame=True):
    r.engine._bedroom_gradient.fixture.attempt_at -= 3
    payload = deepcopy(monitor.SAMPLE)
    if flame:
        payload["desk_frame"]["valheim_fire"] = True
    return (await monitor._send(r, payload)).get("gradient_applied", False)


@pytest.mark.parametrize("period,level", [
    ("day", 100), ("evening", 95), ("night", 90), ("late_night", 85),
])
async def test_native_fire_then_ordinary_scene(rig, period, level):
    r = rig
    lamp = await setup(r, period)
    assert await send(r)
    assert len(r.calls) == 1
    start = r.calls[0][1]
    assert start["effects"] == {"effect": "fire"}
    assert abs(start["dimming"]["brightness"] - level) < .21
    assert "on" not in start and "gradient" not in start
    observed = (await monitor.read(r))["hue"]["gradient"]
    assert observed["effect"] == "fire" and not observed["points"]
    first = lamp.fixture.fire_timer
    assert await send(r)
    assert len(r.calls) == 1
    assert first.cancelled()
    await lamp._end_fire(lamp.fixture, first)
    assert len(r.calls) == 1
    assert await send(r, False)
    assert r.calls[1][1] == {"effects": {"effect": "no_effect"}}
    assert "gradient" in r.calls[2][1] and "on" not in r.calls[2][1]
    r.tick += 3
    assert (await monitor.read(r))["hue"]["gradient"]["effect"] == "no_effect"
    assert not lamp.fixture.fire_pending()


async def test_no_fallback_after_unconfirmed_release(rig):
    lamp = await setup(rig)
    assert await send(rig)
    rig.sticky = True
    assert not await send(rig, False)
    assert lamp.fixture.fire_pending()
    assert all("gradient" not in data for _, data in rig.calls)


async def test_only_stop_when_fresh_frames_cease(rig):
    lamp = await setup(rig)
    assert await send(rig)
    await lamp._end_fire(lamp.fixture, lamp.fixture.fire_timer)
    assert rig.calls[-1][1] == {"effects": {"effect": "no_effect"}}
    assert not lamp.fixture.fire_pending()


async def test_unsupported_lamp_uses_gradient(rig):
    await setup(rig)
    rig.primary["effects"]["effect_values"] = ["no_effect"]
    assert await send(rig)
    assert len(rig.calls) == 1
    assert "gradient" in rig.calls[0][1]


async def test_manual_off_wins_over_fire(rig):
    lamp = await setup(rig)
    assert await send(rig)
    await rig.engine.dispatch_bedroom_gradient(
        lamp.fixture.binding, {"on": False}, context_valid=lambda: True,
    )
    assert rig.calls[1][1]["on"] == {"on": False}
    writes = len(rig.calls)
    assert not await send(rig)
    assert len(rig.calls) == writes
    assert all("on" not in data or not data["on"]["on"] for _, data in rig.calls)


@pytest.mark.parametrize("change", ["scene", "lost_ack", "mismatch"])
async def test_incomplete_start_has_cleanup_but_no_color_replay(rig, change):
    lamp = await setup(rig)
    apply = rig.on_write

    async def interrupt():
        await apply()
        if change == "scene":
            rig.engine._active_scene_override_key = "new"
        elif change == "lost_ack":
            rig.result = (200, {"data": [], "errors": []})
        else:
            rig.primary["dimming"]["brightness"] = 6

    rig.on_write = interrupt
    assert not await send(rig)
    assert len(rig.calls) == 1 and "effects" in rig.calls[0][1]
    assert lamp.fixture.fire_pending()
    rig.result = rig.on_write = None
    rig.on_write = apply
    await lamp._end_fire(lamp.fixture, lamp.fixture.fire_timer)
    assert rig.calls[-1][1] == {"effects": {"effect": "no_effect"}}
    assert not lamp.fixture.fire_pending()


async def test_active_effect_is_not_restarted_after_owner_turns_off(rig):
    lamp = await setup(rig)
    assert await send(rig)
    rig.primary["on"]["on"] = False
    await send(rig)
    assert all("on" not in data for _, data in rig.calls)
    assert not rig.primary["on"]["on"]
    assert len([1 for _, data in rig.calls if data.get("effects", {}).get("effect") == "fire"]) == 1
    assert lamp.fixture is not None


async def test_external_effect_not_claimed_or_cleared(rig):
    lamp = await setup(rig)
    rig.primary["effects"]["status"] = "fire"
    assert not await send(rig)
    assert not lamp.fixture.fire_pending()
    assert not rig.calls


async def test_disconnect_during_stop_recovers_only_same_pending_fire(rig):
    lamp = await setup(rig)
    assert await send(rig)
    fixture = lamp.fixture
    timer = fixture.fire_timer
    rig.v2._connected = False
    await lamp._end_fire(fixture, timer, (10, 30, 60))
    assert len(rig.calls) == 1 and fixture.fire_timer is not timer
    rig.v2._connected = True
    await lamp._end_fire(fixture, fixture.fire_timer, (30, 60))
    assert rig.calls[-1][1] == {"effects": {"effect": "no_effect"}}
    assert not fixture.fire_pending()


async def test_recovered_enrollment_only_releases_after_new_check(rig):
    lamp = await setup(rig)
    assert await send(rig)
    lamp.close()
    await rig.engine.close()
    await rig.boot()
    lamp = rig.engine._bedroom_gradient
    try:
        assert lamp.fixture.fire_pending()
        assert lamp.fixture.fire_timer is None
        lamp.recover_fire()
        timer = lamp.fixture.fire_timer
        assert timer is not None and len(rig.calls) == 1
        lamp.recover_fire()
        assert lamp.fixture.fire_timer is timer
        await lamp._end_fire(lamp.fixture, timer)
        assert rig.calls[-1][1] == {"effects": {"effect": "no_effect"}}
        assert not lamp.fixture.fire_pending()
    finally:
        await rig.engine.close()


@pytest.mark.parametrize("state", ["candle", "conflict"])
async def test_no_automatic_fallback_over_external_effect(rig, state):
    lamp = await setup(rig)
    if state == "conflict":
        rig.primary["effects_v2"] = {"status": {"effect": "fire"}}
    else:
        rig.primary["effects"]["status"] = state
    assert not await send(rig)
    assert not rig.calls and not lamp.fixture.fire_pending()


async def _interrupted_fire(r, lamp, interruption):
    apply = r.on_write

    async def interrupt():
        await apply()
        if interruption == "lost_ack":
            r.result = (200, {"data": [], "errors": []})
        elif interruption == "timeout":
            raise TimeoutError()
        else:
            monitor._desk(r)
            monitor._desk(r)

    r.on_write = interrupt
    assert not await send(r)
    r.on_write, r.result = apply, None
    assert lamp.fixture.fire_pending()
    assert lamp.fixture.last_command is None and lamp._desk.release_only


@pytest.mark.parametrize("interruption", ["lost_ack", "two_faces", "timeout"])
async def test_new_frame_can_verify_submitted_fire_without_replay(rig, interruption):
    lamp = await setup(rig)
    await _interrupted_fire(rig, lamp, interruption)
    timer = lamp.fixture.fire_timer
    for _ in range(4):
        monitor._desk(rig)
        assert await send(rig)
        assert lamp.fixture.last_command == {"effect": "fire", "bri": 216}
        assert lamp._desk.activated and not lamp._desk.release_only
    assert timer.cancelled() and len(rig.calls) == 1
    await lamp._end_fire(lamp.fixture, timer)
    assert len(rig.calls) == 1
    assert await send(rig, False)
    assert rig.calls[1][1] == {"effects": {"effect": "no_effect"}}
    assert "gradient" in rig.calls[2][1]
    assert all("on" not in payload for _, payload in rig.calls)


@pytest.mark.parametrize("change", [
    "off", "no_effect", "level", "foreign", "conflict", "unavailable", "manual", "scene",
    "release", "expired", "owner", "away", "newer", "replacement",
])
async def test_pending_marker_cannot_grant_fire_or_refresh_its_timer(rig, change):
    r = rig
    lamp = await setup(r)
    await _interrupted_fire(r, lamp, "lost_ack")
    fixture = lamp.fixture
    timer = fixture.fire_timer
    if change == "off":
        r.primary["on"]["on"] = r.inventory[fixture.binding.light_id]["state"]["on"] = False
    elif change == "no_effect":
        r.primary["effects"]["status"] = "no_effect"
    elif change == "level":
        r.primary["dimming"]["brightness"] = 4
    elif change == "foreign":
        r.primary["effects"]["status"] = "candle"
    elif change == "conflict":
        r.primary["effects_v2"] = {"status": {"effect": "no_effect"}}
    elif change == "unavailable":
        r.inventory[fixture.binding.light_id]["state"]["reachable"] = False
    elif change == "manual":
        await r.engine.dispatch_bedroom_gradient(
            fixture.binding, {"on": False}, context_valid=lambda: True,
        )
        assert r.engine.bedroom_gradient_manual(fixture.binding)
    elif change == "scene":
        r.engine._active_scene_override_key = "owner"
    elif change == "release":
        r.sticky = True
        assert not await send(r, False)
        r.sticky = False
    elif change == "expired":
        at, level = lamp._desk.native_request
        lamp._desk = replace(lamp._desk, native_request=(at - SCREEN_SYNC_FRESH_SECONDS, level))
    elif change == "owner":
        r.boundary.authority.invalidate([fixture.binding.light_id])
    elif change == "away":
        r.engine._away_hold = True
    elif change == "newer":
        async def supersede():
            monitor._desk(r)
            monitor._desk(r)
        r.on_scan = supersede
    elif change == "replacement":
        r.registry._install(replace(fixture.binding))
    count = len(r.calls)
    for _ in range(2):
        assert not await send(r)
    assert len(r.calls) == count and fixture.fire_timer is timer


@pytest.mark.parametrize("interrupted", [False, True])
async def test_fire_level_change_continues_without_stop_or_static_fallback(rig, interrupted):
    r = rig
    lamp = await setup(r)
    if interrupted:
        await _interrupted_fire(r, lamp, "two_faces")
    else:
        assert await send(r)
    for period, level in [("day", 254), ("evening", 241), ("night", 229), ("late_night", 216)]:
        r.engine._get_time_period = lambda now=None, value=period: value
        before = len(r.calls)
        assert await send(r)
        assert await send(r)
        assert len(r.calls) == before + 1
        assert r.calls[-1][1] == {
            "effects": {"effect": "fire"}, "dimming": {"brightness": round(level * 100 / 254, 2)},
        }
    await lamp._end_fire(lamp.fixture, lamp.fixture.fire_timer)
    assert r.calls[-1][1] == {"effects": {"effect": "no_effect"}}
    assert not lamp.fixture.fire_pending()


@pytest.mark.parametrize("change", ["no_effect", "level", "other", "lease", "scene", "face"])
async def test_level_change_rechecks_the_live_original_at_submission(rig, change):
    r = rig
    lamp = await setup(r)
    assert await send(r)
    timer = lamp.fixture.fire_timer
    r.engine._get_time_period = lambda now=None: "day"
    reads = 0

    async def change_before_put():
        nonlocal reads
        reads += 1
        if reads != 2:
            return
        if change == "no_effect":
            r.primary["effects"]["status"] = "no_effect"
        elif change == "level":
            r.primary["dimming"]["brightness"] = 4
        elif change == "other":
            r.primary["effects"]["status"] = "candle"
        elif change == "lease":
            r.boundary.authority.invalidate([lamp.fixture.binding.light_id])
        elif change == "scene":
            r.engine._active_scene_override_key = "owner"
        elif change == "face":
            monitor._desk(r)
            monitor._desk(r)

    r.on_scan = change_before_put
    assert not await send(r)
    assert reads == 2 and len(r.calls) == 1 and lamp.fixture.fire_timer is timer
    if change == "no_effect":
        await lamp._end_fire(lamp.fixture, timer)
        assert not await send(r)
        assert not lamp.fixture.fire_pending() and len(r.calls) == 1


@pytest.mark.parametrize("when", ["frame", "level", "postflight", "watchdog"])
@pytest.mark.parametrize("interrupted", [False, True])
async def test_witnessed_stop_survives_stale_frame_and_cleanup(rig, when, interrupted):
    lamp = await setup(rig)
    if interrupted:
        await _interrupted_fire(rig, lamp, "lost_ack")
    else:
        assert await send(rig)
    timer = lamp.fixture.fire_timer
    owner = lamp._owner()
    if when in ("level", "postflight"):
        rig.engine._get_time_period = lambda now=None: "day"
    reads = 0

    async def stop_during_read():
        nonlocal reads
        reads += 1
        if reads == {"frame": 1, "level": 2, "postflight": 3, "watchdog": 1}[when]:
            rig.primary["effects"]["status"] = "no_effect"
            monitor._desk(rig)
            monitor._desk(rig)

    rig.on_scan = stop_during_read
    if when != "watchdog":
        assert not await send(rig)
        assert lamp.fixture.stopped_fire_owner == owner
        rig.on_scan = None
    if when == "postflight":
        # The level change already reached the bridge. Only its original
        # cleanup timer may resolve the outstanding marker.
        timer = lamp.fixture.fire_timer
    await lamp._end_fire(lamp.fixture, timer)
    rig.on_scan = None
    assert not lamp.fixture.fire_pending() and lamp.fixture.stopped_fire_owner == owner
    assert not await send(rig)
    assert not await send(rig)
    assert rig.primary["effects"]["status"] == "no_effect"
    assert len(rig.calls) == (2 if when == "postflight" else 1)
    assert all("on" not in data and data["effects"]["effect"] == "fire" for _, data in rig.calls)


async def test_revoked_ordinary_frame_cannot_lose_stop_or_claim_later_external_fire(rig):
    lamp = await setup(rig)
    assert await send(rig)
    timer = lamp.fixture.fire_timer

    async def stop_and_revoke():
        rig.primary["effects"]["status"] = "no_effect"
        monitor._desk(rig)
        monitor._desk(rig)
        rig.on_scan = None

    rig.on_scan = stop_and_revoke
    assert not await send(rig, False)
    assert lamp.fixture.stopped_fire_owner == lamp._owner()
    rig.primary["effects"]["status"] = "fire"
    await lamp._end_fire(lamp.fixture, timer)
    assert not lamp.fixture.fire_pending()
    assert not await send(rig)
    assert rig.primary["effects"]["status"] == "fire" and len(rig.calls) == 1


@pytest.mark.parametrize("resolved", ["fire", "no_effect"])
async def test_conflicting_status_blocks_renewal_without_claiming_cleanup(rig, resolved):
    lamp = await setup(rig)
    assert await send(rig)
    timer = lamp.fixture.fire_timer
    rig.primary["effects_v2"] = {"status": {"effect": "no_effect"}}
    assert not await send(rig)
    await lamp._end_fire(lamp.fixture, timer)
    assert lamp.fixture.fire_pending() and len(rig.calls) == 1
    # Return to the simulated bridge's single effect interface.
    rig.primary.pop("effects_v2")
    rig.primary["effects"]["status"] = resolved
    await lamp._end_fire(lamp.fixture, timer)
    assert not lamp.fixture.fire_pending()
    assert not await send(rig)
    assert len(rig.calls) == (2 if resolved == "fire" else 1)
    if resolved == "fire":
        assert rig.calls[-1][1] == {"effects": {"effect": "no_effect"}}


async def test_verified_owner_change_allows_a_new_cue_after_watchdog_discovers_stop(rig, monkeypatch):
    # The simulated bridge applies writes immediately. Check both waits explicitly.
    settle = AsyncMock(return_value=None)
    monkeypatch.setattr(rig.v1, "wait_for_transition_settle", settle)
    lamp = await setup(rig)
    assert await send(rig)
    rig.primary["effects"]["status"] = "no_effect"
    await lamp._end_fire(lamp.fixture, lamp.fixture.fire_timer)
    await monitor._activity(rig, "gaming", foreground_kind="game")
    assert not await send(rig)
    assert len(rig.calls) == 1
    await monitor._activity(rig, "working", foreground_kind="other")
    await monitor._activity(rig, "gaming", foreground_kind="game")
    assert await send(rig)
    assert rig.calls[-1][1]["effects"]["effect"] == "fire"
    assert "on" not in rig.calls[-1][1]
    assert settle.await_args_list == [call({"1"}), call({"1"})]


@pytest.mark.parametrize("takeover", ["no_effect", "candle"])
async def test_observed_end_cannot_reclaim_or_stop_a_later_external_fire(rig, takeover):
    lamp = await setup(rig)
    assert await send(rig)
    timer = lamp.fixture.fire_timer
    rig.primary["effects"]["status"] = takeover
    assert not await send(rig)
    rig.primary["effects"]["status"] = "fire"
    assert not await send(rig)
    await lamp._end_fire(lamp.fixture, timer)
    assert not lamp.fixture.fire_pending()
    assert not await send(rig)
    assert rig.primary["effects"]["status"] == "fire" and len(rig.calls) == 1


async def test_observed_stop_wins_until_an_ordinary_frame_ends_the_cue(rig):
    lamp = await setup(rig)
    assert await send(rig)
    timer = lamp.fixture.fire_timer
    rig.primary["effects"]["status"] = "no_effect"
    assert not await send(rig)
    await lamp._end_fire(lamp.fixture, timer)
    assert not lamp.fixture.fire_pending()
    assert not await send(rig)
    assert len(rig.calls) == 1
    assert await send(rig, False)
    assert await send(rig)
    assert [payload.get("effects", {}).get("effect") for _, payload in rig.calls] == ["fire", None, "fire"]


async def test_interrupted_level_change_is_verified_without_another_put(rig):
    lamp = await setup(rig)
    assert await send(rig)
    rig.engine._get_time_period = lambda now=None: "day"
    await _interrupted_fire(rig, lamp, "lost_ack")
    assert await send(rig)
    assert len(rig.calls) == 2
    assert lamp.fixture.last_command == {"effect": "fire", "bri": 254}
    assert all("on" not in command and command["effects"]["effect"] == "fire" for _, command in rig.calls)


@pytest.mark.parametrize("change", ["deadline", "pause", "manual_order"])
async def test_readback_cannot_lend_an_expired_or_superseded_frame_authority(rig, monkeypatch, change):
    from backend.services import lighting_authority

    lamp = await setup(rig)
    await _interrupted_fire(rig, lamp, "lost_ack")
    timer = lamp.fixture.fire_timer
    original = lamp._desk
    cutoff = original.native_request[0] + SCREEN_SYNC_FRESH_SECONDS

    async def lose_authority():
        if change == "deadline":
            monkeypatch.setattr(lighting_authority, "_native_monotonic", lambda: cutoff)
        elif change == "pause":
            lamp.capture(
                source="desktop", mode="gaming", bands=None, foreground=False,
                accepted_at=lamp.fixture.latest_at, context_valid=lambda: True,
            )
        else:
            rig.boundary.authority.invalidate([lamp.fixture.binding.light_id])

    rig.on_scan = lose_authority
    assert not await send(rig)
    assert lamp.fixture.fire_timer is timer and len(rig.calls) == 1
    assert lamp.fixture.last_command is None and lamp._desk is original
