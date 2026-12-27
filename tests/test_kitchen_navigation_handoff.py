"""Run both two-second navigation loops against one engine and fake Hue bridge."""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.services import automation_engine, desk_exit_kitchen_service, light_override_manager
from backend.services.automation_engine import AutomationEngine
from backend.services.decision_clock import SystemDecisionClock
from backend.services.desk_exit_kitchen_service import TZ, DeskExitKitchenService
from backend.services.presence_fusion import PresenceFusion, PresenceReading
from backend.services.transit_lighting_service import TransitLightingService


class Walk:
    def __init__(self, monkeypatch, hue, hue_v2, ws):
        self.transit_first = False
        self.start = datetime(2026, 12, 18, 5, 30, tzinfo=TZ)  # Friday
        self.now = self.start
        clock = SystemDecisionClock(utc_now_fn=lambda: self.now.astimezone(timezone.utc))
        for module in (automation_engine, desk_exit_kitchen_service, light_override_manager):
            monkeypatch.setattr(module, "datetime", SimpleNamespace(now=self.now_at))
        self.bridge = hue
        hue.set_light = AsyncMock(wraps=hue.set_light)
        self.engine = AutomationEngine(hue=hue, hue_v2=hue_v2, ws_manager=ws)
        self.engine._current_mode = "working"
        self.engine._effect_manager._tracker_known = True
        self.fusion = PresenceFusion(clock=clock)
        self.engine._presence_fusion = self.fusion
        self.camera = {}
        camera = SimpleNamespace(get_status=lambda: self.camera)
        self.engine.set_camera_service(camera)
        self.desk = DeskExitKitchenService(self.engine, camera, presence_fusion=self.fusion)
        self.transit = TransitLightingService(self.engine, camera, self.fusion, clock=clock)
        self.outcomes = []
        monkeypatch.setattr(
            self.engine._overrides, "_capture_outcome", lambda **kw: self.outcomes.append(kw),
        )

    def now_at(self, tz=None):
        return self.now.astimezone(tz)

    async def tick(self, seconds, zone=None, *, ready=True, poll=True):
        self.now = self.start + timedelta(seconds=seconds)
        couch = zone == "couch"
        self.camera = {
            "enabled": True,
            "last_detection": ("present" if couch else "absent") if ready else "unknown",
            "presence_authority_ready": ready,
            "zone": "couch" if couch else None,
            "detection_source": "yolo" if couch else None,
        }
        for source, location in (
            ("desktop", zone if zone in ("desk", "bed") else None),
            ("latitude", "couch" if couch else None),
        ):
            self.fusion.on_observation(PresenceReading(
                source=source, captured_at=self.now.astimezone(timezone.utc),
                face_present=location in ("desk", "couch") if ready or source == "desktop" else None,
                zone=location, detection_source={
                    "desk": "face", "bed": "pose", "couch": "yolo",
                }.get(location),
                pose_visible_landmarks=17 if location else None,
            ))
        if not poll:
            return
        services = (self.transit, self.desk) if self.transit_first else (self.desk, self.transit)
        for service in services:
            await service._check()

    async def leave(self):
        await self.tick(0, "desk")
        for seconds in range(2, 33, 2):
            await self.tick(seconds)

    def writers(self, light):
        return [o["owner"] for o in self.outcomes if light in o["acknowledged_light_ids"]]

    def commands(self, light):
        return [payload for (lid, payload), _ in self.bridge.set_light.call_args_list if lid == light]


@pytest.fixture
def walk(monkeypatch, mock_hue, mock_hue_v2, mock_ws):
    return Walk(monkeypatch, mock_hue, mock_hue_v2, mock_ws)


@pytest.mark.parametrize("day,hour,ramp,owner", [
    (18, 5, 6, "desk_exit_kitchen"),
    (18, 6, 6, "transit"),
    (19, 6, 8, "corridor"),
    (19, 7, 8, "corridor"),
    (18, 5, 5, "transit"),
    (18, 12, 6, "transit"),
])
async def test_one_writer_per_exit(walk, day, hour, ramp, owner):
    walk.start = walk.start.replace(day=day, hour=hour)
    walk.engine._schedule_config.weekday.ramp_start_hour = ramp
    await walk.leave()
    assert walk.writers("3") == walk.writers("4") == [owner]
    assert walk.commands("3") == walk.commands("4")
    assert len(walk.commands("3")) == 1
    assert walk.commands("3")[0]["on"] is True
    if owner != "desk_exit_kitchen":
        assert walk.writers("1") == [owner]


@pytest.mark.parametrize("hour", [5, 12])
async def test_unknown_during_departure_cannot_trigger(walk, hour):
    walk.start = walk.start.replace(hour=hour)
    await walk.tick(0, "desk")
    for seconds in range(2, 33, 2):
        await walk.tick(seconds, ready=False)
    walk.bridge.set_light.assert_not_called()


@pytest.mark.parametrize("day,hour,minute,owner", [
    (18, 5, 59, "transit"), (19, 5, 59, "corridor"), (19, 7, 59, "transit"),
])
@pytest.mark.parametrize("transit_first", [True, False])
async def test_switch_during_dwell(walk, day, hour, minute, owner, transit_first):
    walk.start = walk.start.replace(day=day, hour=hour, minute=minute, second=40)
    walk.transit_first = transit_first
    await walk.leave()
    assert walk.writers("3") == walk.writers("4") == [owner]
    assert walk.commands("3") == walk.commands("4")


async def test_unknown_before_second_corridor_stage(walk):
    walk.start = walk.start.replace(day=19)
    await walk.tick(0, "desk")
    for seconds in range(2, 23, 2):
        await walk.tick(seconds)
    assert walk.writers("1") == ["corridor"]
    await walk.tick(24, ready=False)
    assert not walk.commands("3") and not walk.commands("4")


@pytest.mark.parametrize("day,hour,ramp,expected", [
    (18, 5, 6, (60, 60)),
    (18, 6, 6, (180, 140)),
    (18, 12, 6, (180, 140)),
    (18, 5, 5, (180, 140)),
    (19, 6, 6, (100, 40)),
    (19, 7, 6, (100, 40)),
])
async def test_established_working_lights_only_lift(walk, day, hour, ramp, expected):
    walk.start = walk.start.replace(day=day, hour=hour)
    walk.engine._schedule_config.weekday.ramp_start_hour = ramp
    await walk.tick(0, "desk")
    await walk.engine._apply_mode("working", force_resend=True)
    baseline = walk.engine._last_applied_per_light.copy()
    walk.bridge.set_light.reset_mock()
    for seconds in range(2, 33, 2):
        await walk.tick(seconds)
    for lid, bri in zip(("1", "3", "4"), (*expected, expected[1])):
        if baseline[lid]["on"] and baseline[lid]["bri"] >= bri:
            assert not walk.commands(lid)
            assert lid not in walk.engine._transit_light_overrides
        else:
            assert [c["bri"] for c in walk.commands(lid)] == [bri]
        assert walk.engine._last_applied_per_light[lid]["bri"] == bri
    assert walk.commands("3") == walk.commands("4")


async def test_brighter_member_keeps_pair_out_of_lift(walk):
    walk.start = walk.start.replace(hour=12)
    walk.engine._last_applied_per_light.update({
        "3": {"on": True, "bri": 140},
        "4": {"on": False, "bri": 140},
    })
    await walk.leave()
    assert walk.writers("1") == ["transit"]
    assert not walk.commands("3") and not walk.commands("4")


@pytest.mark.parametrize("guard", ["is_dnd_active", "_away_hold", "_host_return_hold",
                                   "_external_off_detected", "_enabled", "sleeping"])
@pytest.mark.parametrize("hour", [4, 5, 12])
async def test_no_navigation_under_stronger_owner(walk, monkeypatch, guard, hour):
    walk.start = walk.start.replace(hour=hour)
    if guard == "sleeping":
        walk.engine._current_mode = "sleeping"
    elif guard == "is_dnd_active":
        monkeypatch.setattr(walk.engine, guard, lambda: True)
    else:
        setattr(walk.engine, guard, guard != "_enabled")
    await walk.leave()
    walk.bridge.set_light.assert_not_called()
    assert not walk.transit.active and not walk.desk.active
    assert not walk.desk._corridor_active
    assert not walk.engine._transit_light_overrides


@pytest.mark.parametrize("transit_first", [True, False])
@pytest.mark.parametrize("start_second", [30, 34, 36])
async def test_ramp_while_corridor_active(walk, transit_first, start_second):
    walk.start = walk.start.replace(day=19, hour=7, minute=59, second=start_second)
    walk.transit_first = transit_first
    await walk.tick(0, "desk")
    await walk.engine._apply_mode("working", force_resend=True)
    walk.bridge.set_light.reset_mock()
    for seconds in range(2, 49, 2):
        await walk.tick(seconds)
    assert [c["bri"] for c in walk.commands("1")] == [100, 180]
    assert walk.commands("3") == walk.commands("4")
    if start_second == 36:
        # L1 alone had been acknowledged when the period changed.
        assert walk.writers("3") == ["transit"]
        assert set(walk.engine._transit_light_overrides) == {"3", "4"}
    else:
        assert walk.writers("3") == ["corridor"]
        assert [c["bri"] for c in walk.commands("3")] == [40, 140]
        assert not walk.engine._transit_light_overrides
    await walk.tick(50, "desk")
    assert not walk.engine._transit_light_overrides


async def test_owner_repaints_evening_to_night(walk):
    walk.start = walk.start.replace(hour=20, minute=58)
    await walk.tick(0, "desk")
    await walk.engine._apply_mode("working", force_resend=True)
    walk.bridge.set_light.reset_mock()
    for seconds in range(2, 145, 2):
        await walk.tick(seconds)
    assert walk.writers("3") == ["desk_exit_kitchen", "desk_exit_kitchen"]
    assert walk.commands("3") == walk.commands("4")
    assert [c["bri"] for c in walk.commands("3")] == [120, 60]
    assert walk.desk._active_period == "night"


@pytest.mark.parametrize("guard", ["manual", "sync", "external", "effect"])
@pytest.mark.parametrize("lid", ["1", "3", "4"])
async def test_protected_target_blocks_its_group(walk, guard, lid):
    walk.start = walk.start.replace(hour=12)
    engine = walk.engine
    if guard == "manual":
        engine.mark_light_manual(lid, {"on": False})
    elif guard == "sync":
        engine._screen_sync = SimpleNamespace(fresh_owned_light_ids=lambda: {lid})
    elif guard == "external":
        engine.register_external_light_owner(SimpleNamespace(
            set_lighting_authority_notifier=lambda _: None,
            owned_light_targets=lambda: {lid: {"on": False}},
        ))
    else:
        engine._effect_manager._active_name = "candle"
        engine._effect_manager._active_lights = [lid]
    await walk.leave()
    expected = {"1"} if lid in ("3", "4") else {"3", "4"}
    assert {call.args[0] for call in walk.bridge.set_light.await_args_list} == expected
    assert set(engine._transit_light_overrides) == walk.transit._owned_lights == expected


@pytest.mark.parametrize("guard", ["mode_scene", "gaming_scene", "unknown_effect", "transition"])
async def test_scene_or_uncertain_effect_authority(walk, guard):
    walk.start = walk.start.replace(hour=12)
    if guard == "mode_scene":
        walk.engine._active_scene_override_key = "fixture"
    elif guard == "gaming_scene":
        walk.engine._gaming_scene_override = "fixture"
    elif guard == "transition":
        walk.engine._gaming_scene_transition_pending = True
    else:
        walk.engine._effect_manager._tracker_known = False
    await walk.leave()
    walk.bridge.set_light.assert_not_called()
    assert not walk.transit.active


@pytest.mark.parametrize("late", ["takeover", "ramp", "partial"])
async def test_disputed_pair_ack_cannot_pin_or_split_kitchen(walk, late):
    walk.start = walk.start.replace(hour=12)
    started, resume = asyncio.Event(), asyncio.Event()
    original = walk.bridge.set_light

    async def delayed(lid, state):
        if lid == "4":
            started.set()
            await resume.wait()
            if late == "partial":
                return False
        return await original(lid, state)

    walk.bridge.set_light = delayed
    task = asyncio.create_task(walk.leave())
    await asyncio.wait_for(started.wait(), timeout=3)
    if late == "takeover":
        walk.engine.mark_light_manual("3", {"on": False})
    elif late == "ramp":
        walk.now = walk.now.replace(hour=21)
    resume.set()
    await task
    expected = set() if late == "ramp" else {"1"}
    assert set(walk.engine._transit_light_overrides) == expected
    assert walk.transit._owned_lights == expected
    assert walk.writers("3") == ["transit"]
    if late == "partial":
        assert walk.outcomes[-1]["failed_light_ids"] == ["4"]
        assert not walk.writers("4")
    if late == "takeover":
        assert walk.engine._state.manual_light_targets["3"]["on"] is False


async def test_unacknowledged_departure_cannot_replay_or_clear_next_owner(walk):
    walk.start = walk.start.replace(hour=12)
    walk.bridge.set_light.return_value = False
    await walk.leave()
    assert not walk.transit.active
    assert not walk.engine._transit_light_overrides
    walk.bridge.set_light.return_value = True
    walk.bridge.set_light.reset_mock()
    await walk.tick(90)
    walk.bridge.set_light.assert_not_called()
    await walk.tick(92, "desk")
    for seconds in range(94, 125, 2):
        await walk.tick(seconds)
    assert walk.transit.active
    await walk.engine.clear_corridor_override()
    assert set(walk.engine._transit_light_overrides) == {"1", "3", "4"}


@pytest.mark.parametrize("hold", ["dnd", "sleeping", "away"])
async def test_release_under_hold_does_not_repaint(walk, monkeypatch, hold):
    walk.start = walk.start.replace(hour=12)
    await walk.leave()
    assert walk.transit.active
    walk.bridge.set_light.reset_mock()
    if hold == "dnd":
        monkeypatch.setattr(walk.engine, "is_dnd_active", lambda: True)
    elif hold == "sleeping":
        walk.engine._current_mode = "sleeping"
    else:
        walk.engine._away_hold = True
    await walk.tick(34, "desk")
    assert not walk.engine._transit_light_overrides
    walk.bridge.set_light.assert_not_called()


@pytest.mark.parametrize("guard", ["manual", "dnd", "sleeping", "period"])
async def test_queued_navigation_rechecks_before_bridge_call(walk, guard, monkeypatch):
    walk.start = walk.start.replace(hour=12)
    engine = walk.engine
    async with engine.lighting_transition_boundary.serialized():
        task = asyncio.create_task(walk.leave())
        await asyncio.sleep(0)
        assert not task.done()
        if guard == "manual":
            engine.mark_light_manual("4", {"on": False})
        elif guard == "dnd":
            monkeypatch.setattr(engine, "is_dnd_active", lambda: True)
        elif guard == "period":
            walk.now = walk.now.replace(hour=22)
        else:
            engine._current_mode = "sleeping"
    await task
    expected = {"1"} if guard == "manual" else set()
    assert {call.args[0] for call in walk.bridge.set_light.await_args_list} == expected
    assert walk.transit._owned_lights == expected


async def test_skipped_lift_does_not_release_other_owner(walk):
    walk.start = walk.start.replace(hour=12)
    await walk.tick(0, "desk")
    await walk.engine._apply_mode("working", force_resend=True)
    await walk.leave()
    assert not walk.transit.active and not walk.transit._owned_lights
    pair = {lid: {"on": True, "bri": 155, "ct": 375} for lid in ("3", "4")}
    assert await walk.engine.apply_desk_exit_override(pair) == {"3", "4"}
    walk.bridge.set_light.reset_mock()
    await walk.tick(34, "desk")
    await walk.engine.clear_transit_override(["3", "4"])
    assert walk.engine._overrides.desk_exit_owns_pair()
    walk.bridge.set_light.assert_not_called()


async def test_manual_pair_protection_survives_scheduled_repaint(walk):
    walk.start = walk.start.replace(hour=20, minute=58)
    await walk.leave()
    assert walk.engine._overrides.desk_exit_owns_pair()
    walk.engine.mark_light_manual("4", {"on": False})
    walk.bridge.set_light.reset_mock()
    await walk.tick(122)
    assert not walk.commands("3") and not walk.commands("4")
    assert not walk.desk.active
    assert not walk.engine._overrides.desk_exit_owns_pair()


@pytest.mark.parametrize("transit_first", [True, False])
@pytest.mark.parametrize("hour,start_second,owner,bri,activated", [
    (4, 36, "corridor", 40, 22),  # 05:00 between L1 and the kitchen stage
    (4, 20, "corridor", 40, 22),
    (22, 20, "desk_exit_kitchen", 60, 26),
])
async def test_no_off_on_dark_period_change(
    walk, transit_first, hour, start_second, owner, bri, activated,
):
    walk.start = walk.start.replace(hour=hour, minute=59, second=start_second)
    walk.transit_first = transit_first
    await walk.tick(0, "desk")
    await walk.engine._apply_mode("working", force_resend=True)
    walk.bridge.set_light.reset_mock()
    for seconds in range(2, 63, 2):
        await walk.tick(seconds)
    assert walk.writers("3") == [owner]
    assert walk.commands("3") == walk.commands("4")
    assert [(c["on"], c["bri"]) for c in walk.commands("3")] == [(True, bri)]
    if owner == "corridor":
        assert len(set(walk.engine._transit_light_overrides.values())) == 1
    await walk.tick(activated + 598)
    assert set(walk.engine._transit_light_overrides) >= {"3", "4"}
    await walk.tick(activated + 600)
    await walk.tick(activated + 612)
    assert not walk.engine._transit_light_overrides
    assert walk.commands("3")[-1]["on"] is False
    assert walk.commands("3") == walk.commands("4")
    await walk.tick(activated + 900)
    assert walk.writers("3") == [owner]


@pytest.mark.parametrize("zone", ["desk", "couch", "bed"])
@pytest.mark.parametrize("start_second", [36, 20])
async def test_return_at_wake_has_priority_over_lift(walk, zone, start_second):
    walk.start = walk.start.replace(hour=4, minute=59, second=start_second)
    await walk.tick(0, "desk")
    change = 60 - start_second
    for seconds in range(2, change, 2):
        await walk.tick(seconds)
    assert walk.writers("1") == ["corridor"]
    for seconds in range(change, change + 16, 2):
        await walk.tick(seconds, zone)
    assert not walk.desk._corridor_active
    assert walk.writers("3") == (["corridor"] if start_second == 20 else [])
    assert not walk.engine._transit_light_overrides


@pytest.mark.parametrize("block", ["manual", "dnd", "unknown", "sleeping", "sync"])
async def test_no_second_stage_over_protections_at_wake(walk, monkeypatch, block):
    walk.start = walk.start.replace(hour=4, minute=59, second=36)
    await walk.tick(0, "desk")
    for seconds in range(2, 23, 2):
        await walk.tick(seconds)
    assert walk.writers("1") == ["corridor"]
    if block == "manual":
        walk.engine.mark_light_manual("4", {"on": False})
    elif block == "dnd":
        monkeypatch.setattr(walk.engine, "is_dnd_active", lambda: True)
    elif block == "sleeping":
        walk.engine._current_mode = "sleeping"
    elif block == "sync":
        walk.engine._screen_sync = SimpleNamespace(fresh_owned_light_ids=lambda: {"3"})
    await walk.tick(24, ready=block != "unknown")
    assert not walk.commands("3") and not walk.commands("4")
    assert not {"3", "4"} & set(walk.engine._transit_light_overrides)


async def test_delayed_first_stage_does_not_extend_corridor_timeout(walk):
    walk.start = walk.start.replace(hour=4)
    original = walk.bridge.set_light

    async def delayed(lid, state):
        if lid == "1":
            walk.now += timedelta(seconds=4)
        return await original(lid, state)

    walk.bridge.set_light = delayed
    await walk.tick(0, "desk")
    for seconds in range(2, 23, 2):
        await walk.tick(seconds)
    await walk.tick(28)
    deadline = walk.start + timedelta(seconds=622)
    assert walk.engine._transit_light_overrides == dict.fromkeys(("1", "3", "4"), deadline)
    await walk.tick(622)
    assert not {"3", "4"} & set(walk.engine._transit_light_overrides)


@pytest.mark.parametrize("failure", ["partial", "both", "takeover"])
async def test_failed_repaint_retires_stale_pair_without_retries(walk, failure):
    walk.start = walk.start.replace(hour=20, minute=58)
    await walk.tick(0, "desk")
    await walk.engine._apply_mode("working", force_resend=True)
    for seconds in range(2, 119, 2):
        await walk.tick(seconds)
    assert walk.engine._overrides.desk_exit_owns_pair()
    bridge = walk.bridge
    original = bridge.set_light
    started, resume = asyncio.Event(), asyncio.Event()

    async def disputed(lid, state):
        if lid == "4":
            started.set()
            await resume.wait()
        if failure == "both" or (failure == "partial" and lid == "4"):
            return False
        return await original(lid, state)

    bridge.set_light = AsyncMock(side_effect=disputed)
    pending = asyncio.create_task(walk.tick(120))
    await asyncio.wait_for(started.wait(), timeout=3)
    if failure == "takeover":
        walk.engine.mark_light_manual("4", {"on": False})
    resume.set()
    await pending
    for seconds in range(122, 145, 2):
        await walk.tick(seconds)
    assert len(walk.commands("3")) == len(walk.commands("4")) == 1
    assert not walk.desk.active
    for lid in ("3", "4"):
        assert lid not in walk.engine._transit_light_overrides
        assert lid not in walk.engine._state.transit_light_targets
    bridge.set_light = original
    original.reset_mock()
    await walk.engine._apply_mode("working")
    if failure == "takeover":
        assert not walk.commands("4")
    else:
        assert walk.commands("3") == walk.commands("4")
        assert walk.commands("3")[-1]["on"] is False


async def test_desk_return_during_unknown_aborts_unlit_second_stage(walk):
    walk.start = walk.start.replace(day=19, hour=6)
    await walk.tick(0, "desk")
    for seconds in range(2, 23, 2):
        await walk.tick(seconds)
    assert walk.writers("1") == ["corridor"]
    await walk.tick(24, "desk", ready=False)
    await walk.tick(26, "desk", ready=False)
    await walk.tick(28, "desk")
    assert not walk.commands("3") and not walk.commands("4")


@pytest.mark.parametrize("hour,at,owner,ids", [
    (12, 26, "transit", {"1", "3", "4"}),
    (5, 26, "desk_exit_kitchen", {"3", "4"}),
    (4, 22, "corridor", {"1"}),
    (4, 24, "corridor", {"3", "4"}),
])
@pytest.mark.parametrize("change", ["unknown", "disabled", "paused", "detached", "desk", "bed", "couch"])
@pytest.mark.parametrize("after_send", [False, True])
async def test_queued_exit_revalidates_physical_evidence(walk, hour, at, owner, ids, change, after_send):
    walk.start = walk.start.replace(hour=hour)
    await walk.tick(0, "desk")
    for seconds in range(2, at, 2):
        await walk.tick(seconds)
    bridge = walk.bridge
    original = bridge.set_light
    started, resume = asyncio.Event(), asyncio.Event()

    async def delay(lid, state):
        if lid in ids:
            started.set()
            await resume.wait()
        return await original(lid, state)

    def revoke():
        if change == "unknown":
            walk.camera.update(last_detection="unknown", presence_authority_ready=False)
        elif change == "disabled":
            walk.camera["enabled"] = False
        elif change == "paused":
            walk.camera["paused"] = True
        elif change == "detached":
            walk.engine.set_camera_service(None)
        else:
            walk.fusion.on_observation(PresenceReading(
                source="latitude" if change == "couch" else "desktop",
                captured_at=walk.now.astimezone(timezone.utc), zone=change,
                face_present=change != "bed",
                detection_source={"desk": "face", "bed": "pose", "couch": "yolo"}[change],
                pose_visible_landmarks=17,
            ))

    bridge.set_light = AsyncMock(side_effect=delay)
    if after_send:
        pending = asyncio.create_task(walk.tick(at))
        await asyncio.wait_for(started.wait(), timeout=3)
        revoke()
        resume.set()
    else:
        resume.set()
        async with walk.engine.lighting_transition_boundary.serialized():
            pending = asyncio.create_task(walk.tick(at))
            await asyncio.sleep(0)
            assert not pending.done()
            revoke()
    await pending
    assert not ids & set(walk.engine._transit_light_overrides)
    if after_send:
        assert any(o["owner"] == owner and ids <= set(o["acknowledged_light_ids"]) for o in walk.outcomes)
    else:
        assert not ids & {call.args[0] for call in bridge.set_light.await_args_list}
    assert not ids & walk.transit._owned_lights
    assert not ids & walk.desk._corridor_owned


@pytest.mark.parametrize("hour", [6, 7])
@pytest.mark.parametrize("mode", ["working", "watching", "gaming"])
@pytest.mark.parametrize("origin", ["bed", "couch"])
async def test_weekend_non_desk_departure_retains_transit(walk, hour, mode, origin):
    walk.start = walk.start.replace(day=19, hour=hour)
    walk.engine._current_mode = mode
    await walk.tick(0, origin)
    await walk.engine._apply_mode(mode, force_resend=True)
    walk.bridge.set_light.reset_mock()
    for seconds in range(2, 63, 2):
        await walk.tick(seconds)
    assert walk.writers("1") == walk.writers("3") == walk.writers("4") == ["transit"]
    assert walk.commands("3") == walk.commands("4")
    assert walk.commands("3")[0]["bri"] == 80
    assert walk.commands("1")[0]["bri"] == 120
    await walk.tick(64, origin)
    assert not walk.transit.active
    assert not walk.engine._transit_light_overrides


@pytest.mark.parametrize("next_step", ["desk", "failed_corridor", "stale", "unknown"])
async def test_non_desk_origin_cannot_be_reused_as_fallback(walk, next_step):
    walk.start = walk.start.replace(day=19, hour=6)
    await walk.tick(0, "bed")
    if next_step == "stale":
        begin = 300
    else:
        begin = 4
        if next_step == "unknown":
            await walk.tick(2, ready=False)
        else:
            await walk.tick(2, "desk")
        if next_step == "failed_corridor":
            walk.bridge.set_light.return_value = False
    for seconds in range(begin, begin + 65, 2):
        await walk.tick(seconds)
    expected = ["corridor"] if next_step == "desk" else []
    assert walk.writers("3") == walk.writers("4") == expected
    assert all(o["owner"] != "transit" for o in walk.outcomes)


@pytest.mark.parametrize("failure", ["false", "timeout"])
async def test_ambiguous_bridge_mutation_needs_ordinary_reconciliation(walk, failure):
    await walk.tick(0, "desk")
    await walk.engine._apply_mode("working", force_resend=True)
    assert walk.engine._last_applied_per_light["4"]["on"] is False
    original = walk.bridge.set_light
    original.reset_mock()

    async def ambiguous(lid, state):
        result = await original(lid, state)
        if lid == "4":
            if failure == "timeout":
                raise TimeoutError()
            return False
        return result

    walk.bridge.set_light = ambiguous
    for seconds in range(2, 61, 2):
        await walk.tick(seconds)
    assert walk.bridge._lights["4"]["on"] is True
    assert "4" not in walk.engine._last_applied_per_light
    assert not walk.desk.active
    walk.bridge.set_light = original
    assert len(walk.commands("4")) == 1
    await walk.tick(62, "desk")
    await walk.engine._apply_mode("working")
    await walk.engine._apply_mode("working")
    assert walk.bridge._lights["4"]["on"] is False
    assert walk.commands("3") == walk.commands("4")
    assert [c["on"] for c in walk.commands("4")] == [True, False]


@pytest.mark.parametrize("change", ["scene", "period", "dnd", "mode", "unchanged"])
async def test_queued_restore_rechecks_at_hue_dispatch(walk, monkeypatch, change):
    from backend.services.hue_service import HueService

    hue = HueService("offline.invalid", "fixture")
    hue._connected = True
    calls = []

    def write(lid, cmd):
        calls.append((str(lid), cmd))
        return [[{"success": {f"/lights/{lid}/state/{k}": v}} for k, v in cmd.items()]]

    hue._bridge = SimpleNamespace(set_light=write)
    engine = walk.engine
    engine._hue = hue
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    await walk.tick(0, "desk")
    await engine._apply_mode("working", force_resend=True)
    await walk.leave()
    assert engine._overrides.desk_exit_owns_pair()
    calls.clear()
    async with engine.lighting_transition_boundary.serialized():
        task = asyncio.create_task(walk.tick(34, "couch"))
        await asyncio.sleep(0)
        assert not task.done()
        if change == "scene":
            engine._active_scene_override_key = ("working", "night", "new", "bridge")
        elif change == "period":
            walk.now = walk.now.replace(hour=6)
        elif change == "dnd":
            monkeypatch.setattr(engine, "is_dnd_active", lambda: True)
        elif change == "mode":
            engine._current_mode = "sleeping"
    await task
    offs = {lid for lid, cmd in calls if lid in ("3", "4") and cmd.get("on") is False}
    assert offs == ({"3", "4"} if change == "unchanged" else set())
    assert not walk.desk.active
    assert engine._navigation_restore.get() is None


async def test_cancelled_receipt_logging_retires_only_unclaimed_stage(walk):
    walk.start = walk.start.replace(day=19, hour=6)
    await walk.tick(0, "desk")
    for seconds in range(2, 23, 2):
        await walk.tick(seconds)
    assert walk.desk._corridor_owned == {"1"}
    started = asyncio.Event()

    async def pause(**kwargs):
        started.set()
        await asyncio.Event().wait()

    walk.engine._event_logger = SimpleNamespace(log_light_adjustment=pause)
    pending = asyncio.create_task(walk.tick(24))
    await asyncio.wait_for(started.wait(), timeout=3)
    assert set(walk.engine._transit_light_overrides) == {"1", "3", "4"}
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending
    assert set(walk.engine._transit_light_overrides) == {"1"}
    walk.engine._event_logger = None
    await walk.desk.close()
    assert not walk.engine._transit_light_overrides
    assert not walk.engine._state.transit_light_targets


@pytest.mark.parametrize("interval", [2.0, 2.0001, 2.005])
async def test_retained_couch_label_is_neither_lost_departure_nor_return(walk, interval):
    walk.start = walk.start.replace(day=19, hour=6)
    await walk.tick(0, "couch")
    await walk.engine._apply_mode("working", force_resend=True)
    walk.bridge.set_light.reset_mock()
    # The camera may retain the label for 15 absent frames.
    walk.desk._camera.get_status = lambda: {**walk.camera, "zone": "couch"}
    for frame in range(1, 16):
        await walk.tick(frame * interval)
    assert walk.writers("3") == walk.writers("4") == ["transit"]
    assert walk.transit.active
    assert [c["bri"] for c in walk.commands("3")] == [80]
    await walk.tick(16 * interval, "couch")
    assert not walk.transit.active
    assert walk.commands("3")[-1]["on"] is False


@pytest.mark.parametrize("hour,at,ids", [
    (12, 26, {"1", "3", "4"}), (5, 26, {"3", "4"}),
    (4, 22, {"1", "3", "4"}), (4, 24, {"3", "4"}),
])
async def test_desk_return_then_single_absence_revokes_queued_lift(walk, hour, at, ids):
    walk.start = walk.start.replace(hour=hour)
    await walk.tick(0, "desk")
    for seconds in range(2, at, 2):
        await walk.tick(seconds)
    async with walk.engine.lighting_transition_boundary.serialized():
        pending = asyncio.create_task(walk.tick(at))
        await asyncio.sleep(0)
        assert not pending.done()
        for present in (True, False):
            walk.fusion.on_observation(PresenceReading(
                source="desktop", captured_at=walk.now.astimezone(timezone.utc),
                face_present=present, detection_source="face", zone="desk" if present else None,
            ))
    await pending
    await walk.tick(at + 2)
    assert all(not walk.writers(lid) for lid in ids)


@pytest.mark.parametrize("change", ["desk", "bed", "couch", "disabled", "unknown"])
async def test_revoked_first_stage_cannot_authorize_kitchen(walk, change):
    walk.start = walk.start.replace(hour=4)
    await walk.tick(0, "desk")
    for seconds in range(2, 22, 2):
        await walk.tick(seconds)
    async with walk.engine.lighting_transition_boundary.serialized():
        pending = asyncio.create_task(walk.tick(22))
        await asyncio.sleep(0)
        if change in {"disabled", "unknown"}:
            walk.camera["enabled" if change == "disabled" else "presence_authority_ready"] = False
        else:
            walk.fusion.on_observation(PresenceReading(
                source="latitude" if change == "couch" else "desktop",
                captured_at=walk.now.astimezone(timezone.utc), zone=change, face_present=change != "bed",
                detection_source={"desk": "face", "bed": "pose", "couch": "yolo"}[change],
                pose_visible_landmarks=17,
            ))
    await pending
    await walk.tick(24)
    assert not walk.desk._corridor_active
    walk.bridge.set_light.assert_not_called()


@pytest.mark.parametrize("transit_first", [True, False])
@pytest.mark.parametrize("hour,at,bri", [(4, 24, 40), (22, 26, 60)])
async def test_dark_switch_while_waiting_before_any_kitchen_write(walk, transit_first, hour, at, bri):
    walk.transit_first = transit_first
    walk.start = walk.start.replace(hour=hour, minute=59, second=58 - at)
    await walk.tick(0, "desk")
    await walk.engine._apply_mode("working", force_resend=True)
    walk.bridge.set_light.reset_mock()
    for seconds in range(2, at, 2):
        await walk.tick(seconds)
    async with walk.engine.lighting_transition_boundary.serialized():
        pending = asyncio.create_task(walk.tick(at))
        await asyncio.sleep(0)
        assert not pending.done()
        walk.now += timedelta(seconds=2)
    await pending
    for seconds in range(at + 4, 121, 2):
        await walk.tick(seconds)
    assert walk.commands("3") == walk.commands("4")
    # Transit-first delays the initial desk decision until 23:00. It starts
    # the normal corridor at 40. A kitchen request already queued at 22:59
    # retains its night target, with no retransmission in either order.
    expected = 40 if hour == 22 and transit_first else bri
    assert [c["bri"] for c in walk.commands("3")] == [expected]


async def test_lock_wait_does_not_extend_corridor_receipt(walk):
    walk.start = walk.start.replace(hour=4)
    await walk.tick(0, "desk")
    for seconds in range(2, 22, 2):
        await walk.tick(seconds)
    async with walk.engine.lighting_transition_boundary.serialized():
        pending = asyncio.create_task(walk.tick(22))
        await asyncio.sleep(0)
        walk.now += timedelta(seconds=4)
    await pending
    await walk.tick(28)
    deadline = walk.start + timedelta(seconds=622)
    assert walk.engine._transit_light_overrides == dict.fromkeys(("1", "3", "4"), deadline)


async def _queued_departure(walk, hour, *, at=26, day=18, ramp=6, mode="working",
                            transit_first=False, manual_mode=True, while_queued=None):
    walk.start = walk.start.replace(day=day, hour=hour, minute=59, second=58 - at)
    walk.engine._current_mode = mode
    walk.engine._manual_override = manual_mode
    walk.engine._schedule_config.weekday.ramp_start_hour = ramp
    await walk.tick(0, "desk")
    await walk.engine._apply_mode(mode, force_resend=True)
    walk.bridge.set_light.reset_mock()
    for seconds in range(2, at, 2):
        await walk.tick(seconds)
    walk.now = walk.start + timedelta(seconds=at)
    services = (walk.transit, walk.desk) if transit_first else (walk.desk, walk.transit)
    async with walk.engine.lighting_transition_boundary.serialized():
        pending = [asyncio.create_task(service._check()) for service in services]
        await asyncio.sleep(0)
        if hour == 5 and day == 18:
            assert all(not task.done() for task in pending)
        walk.now += timedelta(seconds=2)
        if while_queued is not None:
            while_queued()
    await asyncio.gather(*pending)
    for seconds in range(at + 4, 57, 2):
        await walk.tick(seconds)


@pytest.mark.parametrize("transit_first", [True, False])
@pytest.mark.parametrize("manual_mode", [True, False])
@pytest.mark.parametrize("day,hour,ramp,at,bri", [
    (18, 5, 6, 26, 80),  # both services queued on the last night tick
    (18, 4, 5, 22, 40), (18, 4, 5, 24, 40),  # custom ramp during corridor
    (19, 7, 6, 22, 80), (19, 7, 6, 24, 80),  # weekend ramp
])
async def test_wait_across_ramp_uses_current_transit_once(
    walk, transit_first, manual_mode, day, hour, ramp, at, bri,
):
    await _queued_departure(walk, hour, at=at, day=day, ramp=ramp,
                            transit_first=transit_first, manual_mode=manual_mode)
    assert walk.writers("3") == walk.writers("4") == ["transit"]
    assert walk.commands("3") == walk.commands("4")
    assert [c["bri"] for c in walk.commands("3")] == [bri]
    if hour == 5:
        assert [c["bri"] for c in walk.commands("1")] == [120]
        assert walk.engine._transit_light_overrides["3"] == walk.start + timedelta(seconds=626)
    await walk.tick(58, "desk")
    assert not walk.engine._transit_light_overrides
    assert walk.commands("3") == walk.commands("4")
    assert [c["bri"] for c in walk.commands("3")] == [bri, 140]


@pytest.mark.parametrize("transit_first", [True, False])
@pytest.mark.parametrize("hour,mode,expected", [
    (17, "working", []),  # brighter daytime base remains in place
    (20, "watching", [60]),  # unlit evening pair needs the current night palette
    (22, "working", [60]),
])
async def test_wait_into_darker_period_preserves_lift_policy(
    walk, hour, mode, expected, transit_first,
):
    await _queued_departure(walk, hour, mode=mode, transit_first=transit_first)
    assert walk.commands("3") == walk.commands("4")
    assert [c["bri"] for c in walk.commands("3")] == expected
    if expected:
        assert walk.writers("3") == walk.writers("4") == ["desk_exit_kitchen"]
        assert walk.desk._active_period == "night"


@pytest.mark.parametrize("block", ["manual", "new_intent", "dnd", "camera", "mode", "desk"])
async def test_reschedule_cannot_refresh_revoked_authority(walk, monkeypatch, block):
    def interrupt():
        if block == "manual":
            walk.engine.mark_light_manual("4", {"on": False})
        elif block == "new_intent":
            walk.engine.lighting_transition_boundary.authority.invalidate(["4"])
        elif block == "dnd":
            monkeypatch.setattr(walk.engine, "is_dnd_active", lambda: True)
        elif block == "camera":
            walk.camera["enabled"] = False
        elif block == "mode":
            walk.engine._current_mode = "watching"
        else:
            walk.fusion.on_observation(PresenceReading(
                source="desktop", captured_at=walk.now.astimezone(timezone.utc),
                face_present=True, detection_source="face", zone="desk",
            ))

    await _queued_departure(walk, 5, while_queued=interrupt)
    assert not walk.commands("3") and not walk.commands("4")
    if block in {"manual", "new_intent"}:
        assert walk.writers("1") == ["transit"]
    else:
        assert not walk.commands("1")


@pytest.mark.parametrize("response", [False, TimeoutError()])
async def test_pending_departure_cannot_retry_uncertain_new_period_pair(walk, response):
    async def uncertain(lid, state):
        if lid != "4":
            return True
        if isinstance(response, Exception):
            raise response
        return response

    def interrupt():
        walk.bridge.set_light.side_effect = uncertain

    await _queued_departure(walk, 5, while_queued=interrupt)
    assert walk.commands("3") == walk.commands("4")
    assert len(walk.commands("3")) == 1
    assert set(walk.engine._transit_light_overrides) == {"1"}
    assert not walk.desk.active


@pytest.mark.parametrize("concurrent", [True, False])
@pytest.mark.parametrize("response", [True, False, TimeoutError()])
async def test_switch_during_pair_attempt_never_authorizes_second_writer(walk, concurrent, response):
    walk.start = walk.start.replace(minute=59, second=32)
    await walk.tick(0, "desk")
    await walk.engine._apply_mode("working", force_resend=True)
    walk.bridge.set_light.reset_mock()
    for seconds in range(2, 26, 2):
        await walk.tick(seconds)

    async def delayed(lid, state):
        await asyncio.sleep(0)
        walk.now = walk.start + timedelta(seconds=28)
        if lid == "4":
            if isinstance(response, Exception):
                raise response
            return response
        return True

    walk.bridge.set_light.side_effect = delayed
    walk.now = walk.start + timedelta(seconds=26)
    if concurrent:
        await asyncio.gather(walk.desk._check(), walk.transit._check())
    else:
        await walk.tick(26)
    for seconds in range(30, 59, 2):
        await walk.tick(seconds)
    assert walk.commands("3") == walk.commands("4")
    assert [c["bri"] for c in walk.commands("3")] == [60]
    assert walk.writers("1") == ["transit"]
    assert not walk.desk.active
    assert set(walk.engine._transit_light_overrides) == {"1"}

    # The attempted pair carries no ownership into a genuinely new departure.
    walk.bridge.set_light.side_effect = None
    await walk.tick(60, "desk")
    await walk.tick(108, "desk")
    walk.engine._forget_dedup_light("3")
    walk.engine._forget_dedup_light("4")
    walk.bridge.set_light.reset_mock()
    for seconds in range(110, 143, 2):
        await walk.tick(seconds)
    assert walk.commands("3") == walk.commands("4")
    assert [c["bri"] for c in walk.commands("3")] == [80]


@pytest.mark.parametrize("response", [True, False, TimeoutError()])
@pytest.mark.parametrize("concurrent", [True, False])
@pytest.mark.parametrize("hour,expected", [(5, 80), (22, 40)])
async def test_switch_during_l1_receipt_only_untouched_pair_can_fire(
    walk, hour, expected, concurrent, response,
):
    walk.start = walk.start.replace(hour=hour, minute=59, second=32)
    walk.engine._manual_override = True
    walk.transit_first = True
    await walk.tick(0, "desk")
    await walk.engine._apply_mode("working", force_resend=True)
    walk.bridge.set_light.reset_mock()
    for seconds in range(2, 26, 2):
        await walk.tick(seconds)

    async def delayed(lid, state):
        if lid == "1":
            await asyncio.sleep(0)
            walk.now = walk.start + timedelta(seconds=28)
            if isinstance(response, Exception):
                raise response
            return response
        return True

    walk.bridge.set_light.side_effect = delayed
    walk.now = walk.start + timedelta(seconds=26)
    if concurrent:
        await asyncio.gather(walk.transit._check(), walk.desk._check())
    else:
        await walk.tick(26)
    for seconds in range(30, 91, 2):
        await walk.tick(seconds)
    assert [c["bri"] for c in walk.commands("1")] == [60 if hour == 5 else 120]
    assert walk.commands("3") == walk.commands("4")
    owner = "transit" if hour == 5 else "desk_exit_kitchen" if concurrent else "corridor"
    assert walk.writers("3") == walk.writers("4") == [owner]
    assert [c["bri"] for c in walk.commands("3")] == [60 if owner == "desk_exit_kitchen" else expected]
    deadline = walk.start + timedelta(seconds=626)
    assert walk.engine._transit_light_overrides == dict.fromkeys(("3", "4"), deadline)


@pytest.mark.parametrize("lux,expected", [(0, 70), (100, 30)])
async def test_queued_night_kitchen_keeps_original_lux_after_late_switch(walk, lux, expected):
    walk.engine._read_fresh_camera_lux = lambda: (lux, 100)
    await _queued_departure(walk, 22)
    assert walk.commands("3") == walk.commands("4")
    assert [c["bri"] for c in walk.commands("3")] == [expected]
    assert walk.engine._transit_light_overrides["4"] == walk.start + timedelta(seconds=626)


@pytest.mark.parametrize("delay", [599, 600, 620])
@pytest.mark.parametrize("transit_first", [True, False])
async def test_shared_navigation_window_does_not_restart_at_late_switch(walk, delay, transit_first):
    walk.start = walk.start.replace(hour=22, minute=59, second=32)
    await walk.tick(0, "desk")
    for seconds in range(2, 26, 2):
        await walk.tick(seconds)
    walk.now = walk.start + timedelta(seconds=26)
    async with walk.engine.lighting_transition_boundary.serialized():
        services = (walk.transit, walk.desk) if transit_first else (walk.desk, walk.transit)
        jobs = [asyncio.create_task(service._check()) for service in services]
        await asyncio.sleep(0)
        # Isolate the trip timeout from the independent camera timeout.
        for elapsed in range(2, delay, 2):
            await walk.tick(26 + elapsed, poll=False)
        walk.now = walk.start + timedelta(seconds=26 + delay)
    await asyncio.gather(*jobs)
    assert walk.commands("3") == walk.commands("4")
    if delay < 600:
        assert [c["bri"] for c in walk.commands("3")] == [60]
        assert walk.engine._transit_light_overrides["3"] == walk.start + timedelta(seconds=626)
    else:
        assert not walk.commands("3")
        assert not walk.engine._transit_light_overrides
    await walk.tick(28 + delay)
    assert not walk.desk.active and not walk.transit.active


@pytest.mark.parametrize("change", ["manual", "desk", "bed", "couch", "camera", "dnd", "expiry", "scene"])
async def test_untouched_group_cannot_outlive_original_permission(walk, change):
    walk.start = walk.start.replace(minute=59, second=32)
    await walk.tick(0, "desk")
    for seconds in range(2, 26, 2):
        await walk.tick(seconds)
    walk.now = walk.start + timedelta(seconds=26)

    async def during_l1(lid, state):
        assert lid == "1"
        await asyncio.sleep(0)
        walk.now = walk.start + timedelta(seconds=626 if change == "expiry" else 28)
        if change in {"desk", "bed", "couch"}:
            walk.fusion.on_observation(PresenceReading(
                source="latitude" if change == "couch" else "desktop",
                captured_at=walk.now.astimezone(timezone.utc),
                face_present=change != "bed", zone=change,
                detection_source={"desk": "face", "bed": "pose", "couch": "yolo"}[change],
                pose_visible_landmarks=17,
            ))
        elif change == "manual":
            walk.engine.mark_light_manual("4", {"on": False})
        elif change == "camera":
            walk.camera["enabled"] = False
        elif change == "dnd":
            walk.engine.is_dnd_active = lambda: True
        elif change == "scene":
            walk.engine._active_scene_override_key = ("working", "day", "test", "bridge")
        return True

    walk.bridge.set_light.side_effect = during_l1
    await asyncio.gather(walk.transit._check(), walk.desk._check())
    assert not walk.commands("3") and not walk.commands("4")
    assert not walk.engine._transit_light_overrides


@pytest.mark.parametrize("hour,mode,expected_l1,expected_pair", [
    (5, "working", 120, 80), (20, "watching", 120, 60),
])
@pytest.mark.parametrize("transit_first", [True, False])
async def test_switch_after_selection_before_dispatch_preserves_both_groups(
    walk, monkeypatch, hour, mode, expected_l1, expected_pair, transit_first,
):
    walk.engine._current_mode = mode
    walk.start = walk.start.replace(hour=hour, minute=59, second=32)
    walk.transit_first = transit_first
    await walk.tick(0, "desk")
    await walk.engine._apply_mode(mode, force_resend=True)
    walk.bridge.set_light.reset_mock()
    for seconds in range(2, 26, 2):
        await walk.tick(seconds)
    boundary = walk.engine.lighting_transition_boundary
    original = boundary.write_many

    async def before_dispatch(*args, **kwargs):
        walk.now = walk.start + timedelta(seconds=28)
        return await original(*args, **kwargs)

    monkeypatch.setattr(boundary, "write_many", before_dispatch)
    await walk.tick(26)
    for seconds in range(30, 91, 2):
        await walk.tick(seconds)
    assert [c["bri"] for c in walk.commands("1")] == [expected_l1]
    assert walk.commands("3") == walk.commands("4")
    assert [c["bri"] for c in walk.commands("3")] == [expected_pair]


async def test_after_l1_reply_pair_uses_same_pre_lift_lux_sample(walk):
    walk.start = walk.start.replace(minute=59, second=32)
    walk.transit_first = True
    await walk.tick(0, "desk")
    for seconds in range(2, 26, 2):
        await walk.tick(seconds)
    walk.engine._read_fresh_camera_lux = lambda: (0, 100)

    async def acknowledge(lid, state):
        if lid == "1":
            walk.engine._read_fresh_camera_lux = lambda: (100, 100)
            walk.now = walk.start + timedelta(seconds=28)
        return True

    walk.bridge.set_light.side_effect = acknowledge
    await walk.tick(26)
    assert [c["bri"] for c in walk.commands("1")] == [70]
    assert walk.commands("3") == walk.commands("4")
    assert [c["bri"] for c in walk.commands("3")] == [90]


@pytest.mark.parametrize("gap", [0.1, 600])
@pytest.mark.parametrize("outcome", ["ack", "false", "partial", "timeout"])
@pytest.mark.parametrize("transit_first", [False, True])
async def test_unknown_gap_cannot_make_a_second_departure(walk, gap, outcome, transit_first):
    walk.transit_first = transit_first
    walk.start = walk.start.replace(hour=22, minute=59, second=32)
    await walk.tick(0, "desk")
    await walk.engine._apply_mode("working", force_resend=True)
    for seconds in range(2, 26, 2):
        await walk.tick(seconds)
    walk.bridge.set_light.reset_mock()

    async def reply(lid, state):
        if outcome != "false":
            walk.bridge._lights[lid].update(state)
        if outcome == "timeout":
            raise TimeoutError()
        return outcome == "ack"

    walk.bridge.set_light.side_effect = reply
    walk.now = walk.start + timedelta(seconds=26)
    await walk.transit._check()
    await walk.tick(26.1, ready=False)
    for t in [*range(28, 63, 2), 100, 500, 620, 624, *range(626, 645, 2)]:
        await walk.tick(t, ready=t >= 28 + gap)
    assert [cmd["bri"] for cmd in walk.commands("1") if cmd.get("bri", 0) >= 100] == [120]
    if gap == 600:
        assert not any(cmd.get("on") for lid in ("3", "4") for cmd in walk.commands(lid))
    walk.bridge.set_light.side_effect = None
    walk.bridge.set_light.reset_mock()
    for t in range(680, 775, 2):
        await walk.tick(t, "desk" if t <= 740 else None)
    assert walk.commands("1") and walk.commands("3") == walk.commands("4")


@pytest.mark.parametrize("hour,mode,l1,pair", [(5, "working", 120, 80), (20, "watching", 120, 60)])
@pytest.mark.parametrize("transit_first", [False, True])
async def test_real_worker_veto_before_dispatch_leaves_group_unattempted(
    walk, monkeypatch, hour, mode, l1, pair, transit_first,
):
    from tests.test_ws_manual_light_guard import soft_latched_bridge

    _, hue, _, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    engine = walk.engine
    engine._hue = hue
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    engine._current_mode = mode
    walk.transit_first = transit_first
    walk.start = walk.start.replace(hour=hour, minute=59, second=33, microsecond=990000)
    await walk.tick(0, "desk")
    await engine._apply_mode(mode, force_resend=True)
    for seconds in range(2, 26, 2):
        await walk.tick(seconds)
    calls.clear()
    queued, release = asyncio.Event(), asyncio.Event()
    original = asyncio.to_thread

    async def occupy(fn, *args, **kwargs):
        if fn.__name__ == "guarded_call":
            queued.set()
            await release.wait()
        return await original(fn, *args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", occupy)
    job = asyncio.create_task(walk.tick(26))
    try:
        await asyncio.wait_for(queued.wait(), 3)
        assert not calls
        walk.now += timedelta(milliseconds=20)
    finally:
        release.set()
    await job
    for seconds in range(28, 57, 2):
        await walk.tick(seconds)
    assert sorted((lid, cmd["bri"]) for lid, cmd in calls) == [(1, l1), (3, pair), (4, pair)]


async def test_desk_pair_accepted_after_late_switch_expires_without_another_poll(walk, monkeypatch):
    from tests.test_ws_manual_light_guard import hold_native_ack, soft_latched_bridge

    _, hue, _, _ = soft_latched_bridge.__wrapped__(monkeypatch)
    engine = walk.engine
    engine._hue = hue
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    walk.start = walk.start.replace(hour=22, minute=59, second=32)
    await walk.tick(0, "desk")
    for seconds in range(2, 26, 2):
        await walk.tick(seconds)
    entered, release = hold_native_ack(hue, lambda cmd: cmd.get("bri") == 60)
    walk.now = walk.start + timedelta(seconds=26)
    job = asyncio.create_task(walk.desk._check())
    try:
        await asyncio.wait_for(entered.wait(), 3)
        walk.now += timedelta(seconds=2)
    finally:
        release.set()
    await job
    assert engine._overrides.desk_exit_owns_pair()
    walk.now = walk.start + timedelta(seconds=626)
    engine._overrides.prune_expired_transit()
    assert not engine._transit_light_overrides


@pytest.mark.parametrize("outcome", ["missing", "partial", "timeout"])
async def test_real_worker_unknown_after_acceptance_never_reopens_group(walk, monkeypatch, outcome):
    from tests.test_ws_manual_light_guard import soft_latched_bridge

    _, hue, _, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    engine = walk.engine
    engine._hue = hue
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    walk.start = walk.start.replace(hour=22, minute=59, second=32)
    await walk.tick(0, "desk")
    for seconds in range(2, 26, 2):
        await walk.tick(seconds)
    original = hue._bridge.set_light

    def uncertain(lid, state):
        reply = original(lid, state)
        if lid != 1:
            return reply
        if outcome == "timeout":
            raise TimeoutError()
        return [reply[0][:1]] if outcome == "partial" else []

    hue._bridge.set_light = uncertain
    walk.now = walk.start + timedelta(seconds=26)
    await walk.transit._check()
    await walk.tick(26.1, ready=False)
    for seconds in range(28, 59, 2):
        await walk.tick(seconds)
    assert [cmd["bri"] for lid, cmd in calls if lid == 1] == [120]
    assert "1" not in engine._transit_light_overrides
    assert sorted(lid for lid, _ in calls if lid != 1) == [3, 4]


@pytest.mark.parametrize("poll", [702.000, 702.025])
@pytest.mark.parametrize("confirmation", [True, False])
async def test_recent_desk_after_expiry_requalifies_trip_even_between_polls(walk, poll, confirmation):
    walk.start = walk.start.replace(hour=1)
    await walk.leave()
    await walk.tick(622)
    await walk.tick(634)
    assert not walk.desk._corridor_active
    walk.bridge.set_light.reset_mock()
    walk.now = walk.start + timedelta(seconds=700.010)
    if confirmation:
        walk.fusion.on_observation(PresenceReading(
            source="desktop", captured_at=walk.now, face_present=True, zone="desk", detection_source="face",
        ))
    if poll < 702.020:
        walk.now = walk.start + timedelta(seconds=poll)
        await walk.desk._check()
    walk.now = walk.start + timedelta(seconds=702.020)
    walk.fusion.on_observation(PresenceReading(source="desktop", captured_at=walk.now, face_present=False))
    if poll > 702.020:
        walk.now = walk.start + timedelta(seconds=poll)
        await walk.desk._check()
    for t in range(704, 737, 2):
        await walk.tick(t)
    expected = [100, 40, 40] if confirmation else []
    assert [cmd["bri"] for lid in "134" for cmd in walk.commands(lid)] == expected


@pytest.mark.parametrize("month,day,hour", [(3, 8, 7), (11, 1, 6)])
@pytest.mark.parametrize("before", [10, 23, 300, 620])
@pytest.mark.parametrize("transit_first", [True, False])
async def test_corridor_duration_uses_elapsed_time_but_palette_stays_local(
    walk, month, day, hour, before, transit_first,
):
    anchor = datetime(2026, month, day, hour, tzinfo=timezone.utc)
    # Advance the synthetic clock in real seconds, then convert each tick to wall time.
    walk.start = anchor - timedelta(seconds=before)
    walk.transit_first = transit_first
    await walk.tick(0, "desk")
    await walk.engine._apply_mode("working", force_resend=True)
    walk.bridge.set_light.reset_mock()
    for t in range(2, 23, 2):
        await walk.tick(t)
    assert [cmd["bri"] for cmd in walk.commands("1")] == [100]
    assert not walk.commands("3") and not walk.commands("4")
    await walk.tick(24)
    assert walk.commands("3") == walk.commands("4")
    assert [cmd["bri"] for cmd in walk.commands("3")] == [40]
    deadline = walk.start + timedelta(seconds=622)
    for lid in "134":
        assert walk.engine._transit_light_overrides[lid].astimezone(timezone.utc) == deadline
    for t in (300, 620):
        await walk.tick(t)
        assert walk.desk._corridor_active and len(walk.commands("3")) == 1
    await walk.tick(622)
    assert walk.commands("3")[-1]["on"] is False
    await walk.tick(632)
    assert not walk.desk._corridor_active


async def _sunset_exit(walk, hour, minute, lead, offset, *, guard=None):
    # The two production loops stagger. A camera sample precedes each pair
    # of polls. Desk can age out before the first check in the evening.
    sunset = walk.start.replace(hour=hour, minute=minute)
    walk.start = sunset - timedelta(seconds=lead)
    walk.engine._current_mode = "watching"
    if minute:
        walk.engine._weather_service = SimpleNamespace(get_cached=lambda: {"sunset": sunset.timestamp()})
    await walk.tick(0, "desk")
    await walk.engine._apply_mode("watching", force_resend=True)
    assert walk.engine.get_time_period() == "day"
    walk.bridge.set_light.reset_mock()
    if guard == "uncertain":
        async def timeout(lid, state):
            if lid == "4":
                raise TimeoutError()
            return True

        walk.bridge.set_light.side_effect = timeout
    for step in range(1, 30):
        t = step * 2
        if t == 18:
            if guard == "manual":
                walk.engine.mark_light_manual("4", {"on": False})
            if guard == "dnd":
                walk.engine.is_dnd_active = lambda: True
            if guard == "owner":
                walk.engine._transit_light_overrides["4"] = walk.start + timedelta(minutes=5)
        zone = guard if t >= 18 and guard in {"desk", "bed", "couch"} else None
        await walk.tick(t, zone, ready=guard != "unknown" or t < 18, poll=False)
        for at, service in sorted([
            (step * 2.008 + max(0, -offset), walk.desk),
            (step * 2.012 + max(0, offset), walk.transit),
        ], key=lambda item: item[0]):
            walk.now = walk.start + timedelta(seconds=at)
            await service._check()
    assert walk.engine.get_time_period() == "evening"


@pytest.mark.parametrize("hour,minute", [(17, 22), (18, 0), (19, 32)])
@pytest.mark.parametrize("offset", [-0.8, 0.8])
@pytest.mark.parametrize("lead", [8, 16, 21, 26, 35])
async def test_day_desk_departure_survives_sunset_once(walk, hour, minute, lead, offset):
    await _sunset_exit(walk, hour, minute, lead, offset)
    assert walk.writers("1") == ["transit"]
    writer, bri = ("desk_exit_kitchen", 120) if lead == 8 else ("transit", 80)
    assert walk.writers("3") == walk.writers("4") == [writer]
    assert walk.commands("3") == walk.commands("4")
    assert [cmd["bri"] for cmd in walk.commands("3")] == [bri]
    await walk.tick(62, "desk")
    await walk.tick(74, "desk")
    assert not walk.engine._transit_light_overrides


@pytest.mark.parametrize("guard", ["manual", "owner", "dnd", "desk", "bed", "couch", "unknown", "uncertain"])
async def test_day_desk_departure_preserves_guard_at_sunset(walk, guard):
    await _sunset_exit(walk, 17, 22, 21, 0.8, guard=guard)
    assert len(walk.commands("3")) == len(walk.commands("4")) == int(guard == "uncertain")
    assert not walk.writers("4")
    assert walk.writers("3") == (["transit"] if guard == "uncertain" else [])
    if guard == "owner":
        assert walk.engine._transit_light_overrides["4"] == walk.start + timedelta(minutes=5)
    else:
        assert {"3", "4"}.isdisjoint(walk.engine._transit_light_overrides)


def _desktop_idle(walk, seconds, idle):
    walk.engine._record_process_observation(
        "watching", [{"key": "device", "value": "desktop"}, {"key": "idle", "value": idle}],
        walk.start + timedelta(seconds=seconds),
    )


@pytest.mark.parametrize("offset", [-0.8, 0.8])
@pytest.mark.parametrize("guard", ["none", "busy", "lost", "desk"])
async def test_desktop_input_pauses_dwell_without_losing_daylight_exit(walk, offset, guard):
    sunset = walk.start.replace(hour=17, minute=22)
    walk.start = sunset - timedelta(seconds=21)
    walk.engine._weather_service = SimpleNamespace(get_cached=lambda: {"sunset": sunset.timestamp()})
    walk.engine._current_mode = "watching"
    _desktop_idle(walk, 0, 0)
    await walk.tick(0, "desk")
    await walk.engine._apply_mode("watching", force_resend=True)
    walk.bridge.set_light.reset_mock()
    for step in range(1, 23):
        t = 2 * step
        recent = t // 5 * 5
        _desktop_idle(walk, recent, 0 if guard == "busy" else recent)
        await walk.tick(t, "desk" if t >= 16 and guard == "desk" else None,
                        ready=not (guard == "lost" and t >= 14), poll=False)
        for at, service in sorted([
            (step * 2.008 + max(0, -offset), walk.desk),
            (step * 2.012 + max(0, offset), walk.transit),
        ], key=lambda item: item[0]):
            walk.now = walk.start + timedelta(seconds=at)
            await service._check()
        if t < 26:
            assert not walk.commands("3")
    expected = [80] if guard == "none" else []
    assert walk.commands("3") == walk.commands("4")
    assert [cmd["bri"] for cmd in walk.commands("3")] == expected
    assert walk.writers("3") == (["transit"] if expected else [])


@pytest.mark.parametrize("phase", ["poll", "worker", "receipt"])
@pytest.mark.parametrize("veto", ["input", "reclined", "idle_boundary", "stale_input", "upright"])
async def test_transit_rechecks_input_and_watching_posture_at_native_worker(walk, monkeypatch, phase, veto):
    from tests.test_ws_manual_light_guard import soft_latched_bridge

    _, hue, _, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    engine = walk.engine
    engine._hue = hue
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    engine._current_mode = "watching"
    walk.start = walk.start.replace(hour=12)
    await walk.tick(0, "desk")
    await engine._apply_mode("watching", force_resend=True)
    for t in range(2, 26, 2):
        await walk.tick(t)
    calls.clear()
    await walk.tick(26, poll=False)

    def change():
        if veto in {"reclined", "upright"}:
            walk.camera["posture"] = veto
        else:
            _desktop_idle(walk, 15 if veto == "stale_input" else 26, 15 if veto == "idle_boundary" else 0)

    if phase == "poll":
        change()
        await walk.transit._check()
    else:
        ready, release = asyncio.Event(), asyncio.Event()
        original = asyncio.to_thread
        count = 0

        async def block(fn, *args, **kwargs):
            nonlocal count
            if fn.__name__ != "guarded_call":
                return await original(fn, *args, **kwargs)
            result = await original(fn, *args, **kwargs) if phase == "receipt" else None
            count += 1
            if count == 3:
                ready.set()
            await release.wait()
            return result if phase == "receipt" else await original(fn, *args, **kwargs)

        monkeypatch.setattr(asyncio, "to_thread", block)
        task = asyncio.create_task(walk.transit._check())
        try:
            await asyncio.wait_for(ready.wait(), 3)
            walk.now = walk.start + timedelta(seconds=26.75)
            change()
        finally:
            release.set()
        await task

    blocked = veto in {"input", "reclined"}
    sent = not blocked or phase == "receipt"
    assert sorted(lid for lid, _ in calls) == ([1, 3, 4] if sent else [])
    assert set(engine._transit_light_overrides) == (set() if blocked else {"1", "3", "4"})
    assert walk.transit.active == (not blocked)
    if phase == "receipt" and blocked:
        for t in range(28, 62, 2):
            await walk.tick(t)
        assert len(calls) == 3


@pytest.mark.parametrize("transit_first", [False, True])
@pytest.mark.parametrize("return_zone", ["bed", "couch"])
@pytest.mark.parametrize("condition", ["normal", "unknown", "missed", "renewed", "3", "4", "dnd"])
async def test_short_return_allows_one_more_qualified_weekend_trip(
    walk, transit_first, return_zone, condition,
):
    walk.start = walk.start.replace(day=19, hour=6)
    walk.transit_first = transit_first
    engine = walk.engine
    await walk.tick(0, return_zone)
    await engine._apply_mode("working", force_resend=True)
    for t in range(2, 30, 2):
        await walk.tick(t)
    assert all(walk.writers(lid) == ["transit"] for lid in "134")
    for t in (30, 32, 34):
        await walk.tick(t, return_zone)
    assert not walk.transit.active and not engine._transit_light_overrides
    assert not any(walk.bridge._lights[lid]["on"] for lid in "34")
    walk.bridge.set_light.reset_mock()
    if condition in {"3", "4"}:
        engine.mark_light_manual(condition, {"on": False})
    if condition == "dnd":
        engine.is_dnd_active = lambda: True

    # Cooldown ends at 75. The first permitted poll at 76 must start
    # a full new ten-second dwell even after continuous verified absence.
    for t in range(36, 86, 2):
        if condition == "missed" and 42 <= t < 52:
            continue
        zone = "bed" if t == 44 and condition == "renewed" else None
        ready = not (condition in {"unknown", "renewed"} and t == 38)
        await walk.tick(t, zone, ready=ready)
    walk.bridge.set_light.assert_not_awaited()
    await walk.tick(86)
    if condition in {"unknown", "missed", "dnd"}:
        walk.bridge.set_light.assert_not_awaited()
        assert not engine._transit_light_overrides
        return
    assert [cmd["bri"] for cmd in walk.commands("1")] == [120]
    if condition in {"3", "4"}:
        assert not walk.commands("3") and not walk.commands("4")
        assert set(engine._transit_light_overrides) == {"1"}
        return
    assert walk.commands("3") == walk.commands("4")
    assert [walk.bridge._lights[lid]["bri"] for lid in "134"] == [120, 80, 80]
    assert all(walk.writers(lid) == ["transit", "transit"] for lid in "134")
    assert set(engine._transit_light_overrides.values()) == {walk.start + timedelta(seconds=686)}
    await walk.tick(686)
    await walk.tick(744)
    assert not engine._transit_light_overrides
    assert not any(walk.bridge._lights[lid]["on"] for lid in "34")
    assert all(len(walk.writers(lid)) == 2 for lid in "134")


@pytest.mark.parametrize("transit_first", [False, True])
@pytest.mark.parametrize("sunset_at,replacement,expected", [
    (40, None, ["desk_exit_kitchen"]), (60, None, ["transit"]),
    (60, "bed", []), (60, "couch", []),
])
async def test_daylight_desk_return_during_cooldown_crosses_sunset(
    walk, transit_first, sunset_at, replacement, expected,
):
    sunset = walk.start.replace(hour=19, minute=32)
    walk.start = sunset - timedelta(seconds=sunset_at)
    walk.transit_first = transit_first
    walk.engine._weather_service = SimpleNamespace(get_cached=lambda: {"sunset": sunset.timestamp()})
    walk.engine._current_mode = "watching"
    await walk.tick(0, "desk")
    await walk.engine._apply_mode("watching", force_resend=True)
    for t in range(2, 122, 2):
        # Only the earlier sunset lets DeskExit see the recent Desk.
        # Later strong Bed/Couch evidence supersedes the daylight origin.
        zone = "desk" if 30 <= t <= 34 else replacement if 52 <= t <= 56 else None
        await walk.tick(t, zone)
    assert walk.writers("1") == ["transit", "transit"]
    assert walk.writers("3") == walk.writers("4") == ["transit", *expected]


@pytest.mark.parametrize("shim", [True, False])
@pytest.mark.parametrize("fail_l4", [True, False])
async def test_legacy_requested_transit_and_guarded_receipts(walk, shim, fail_l4):
    walk.start = walk.start.replace(hour=12)
    engine = walk.engine
    if shim:
        # Model the compatibility caller that requests a write without
        # validators and deliberately returns no receipt to the service.
        async def request(states, **kwargs):
            await engine._overrides.apply_transit_override(states, **kwargs)

        walk.transit._automation = SimpleNamespace(current_mode="working", apply_transit_override=request)
    await walk.tick(0, "desk")
    await engine._apply_mode("working", force_resend=True)
    cache = engine._last_applied_per_light
    assert [cache[lid]["bri"] for lid in "134"] == [180, 140, 140]
    walk.bridge.set_light.reset_mock()
    if fail_l4:
        for lid in "134":
            walk.bridge._lights[lid]["bri"] = cache[lid]["bri"] = 20
        write = walk.bridge.set_light

        async def partial(lid, state):
            return False if lid == "4" else await write(lid, state)

        walk.bridge.set_light = AsyncMock(side_effect=partial)
    for t in range(2, 32, 2):
        await walk.tick(t)
    if not shim and not fail_l4:
        walk.bridge.set_light.assert_not_awaited()
        assert not walk.transit.active and not engine._transit_light_overrides
        return
    assert [walk.commands(lid)[0]["bri"] for lid in "134"] == [120, 80, 80]
    assert walk.transit.active
    if not shim:
        assert set(engine._transit_light_overrides) == {"1"}
        assert "3" not in cache and "4" not in cache
    elif fail_l4:
        assert set(engine._transit_light_overrides) == {"1", "3"}
        assert cache["4"]["bri"] == 20
    else:
        assert set(engine._transit_light_overrides) == {"1", "3", "4"}


async def _desktop_exit_sample(walk, t, signal):
    """One real Desktop observation shape and an independent clear Latitude."""
    walk.now = walk.start + timedelta(seconds=t)
    at = walk.now.astimezone(timezone.utc)
    walk.fusion.on_observation(PresenceReading("latitude", at, False))
    if signal == "lost":
        walk.fusion.invalidate_source("desktop")
    elif signal != "silent":
        detected = {"pending": None, "absent": False}.get(signal, True)
        walk.fusion.on_observation(PresenceReading(
            source="desktop", captured_at=at, face_present=detected,
            detection_source=signal if detected else None,
            pose_visible_landmarks=17 if signal == "pending" else 0,
        ))
    for service in ((walk.transit, walk.desk) if walk.transit_first else (walk.desk, walk.transit)):
        await service._check()


@pytest.mark.parametrize("hour,delay", [(21, 10), (23, 8)])
@pytest.mark.parametrize("transit_first", [False, True])
@pytest.mark.parametrize("kind", ["face", "segmenter", "pending", "brief"])
async def test_kitchen_origin_unlocalized_before_exit(walk, hour, delay, transit_first, kind):
    walk.start = walk.start.replace(hour=hour)
    walk.engine._current_mode = "watching"
    walk.transit_first = transit_first
    await walk.tick(0, "desk")
    # A brief face in mid-dwell resets it too. No new Desk was published.
    last = 20 if kind == "brief" else 24
    for t in range(2, last + 2, 2):
        signal = ("face" if t == last else "absent") if kind == "brief" else kind
        await _desktop_exit_sample(walk, t, signal)
        assert not walk.commands("3") and not walk.commands("4")
        if hour == 23:
            assert not walk.commands("1")
    assert walk.fusion.seconds_since_at_desk() == last
    for t in range(last + 2, 82, 2):
        await walk.tick(t)
        assert len(walk.commands("3")) == int(t >= last + 2 + delay)
    assert walk.commands("3") == walk.commands("4")
    assert walk.writers("3") == ["corridor" if hour == 23 else "desk_exit_kitchen"]


@pytest.mark.parametrize("hour", [21, 23])
@pytest.mark.parametrize("event", ["silent", "lost", "pending", "stale", "cold", "manual"])
async def test_kitchen_origin_cannot_be_invented_or_extended(walk, hour, event):
    walk.start = walk.start.replace(hour=hour)
    walk.engine._current_mode = "watching"
    await walk.tick(0, None if event == "cold" else "desk")
    for t in range(2, 26, 2):
        await _desktop_exit_sample(walk, t, "face")
    if event == "manual":
        walk.engine.mark_light_manual("3", {"on": False})
    if event == "stale":
        for t in range(26, 322, 2):
            await _desktop_exit_sample(walk, t, "segmenter")
    if event == "lost":
        await _desktop_exit_sample(walk, 26, "lost")
    for t in range(322 if event == "stale" else 28, 382, 2):
        if event in {"pending", "silent"}:
            await _desktop_exit_sample(walk, t, event)
        else:
            await walk.tick(t)
    assert not walk.commands("3") and not walk.commands("4")
    if event != "manual":
        await walk.tick(382, "desk")
        for t in range(384, 418, 2):
            await walk.tick(t)
        # Clearing the old L1 transit can also restore the room to Off.
        assert sum(cmd["on"] for cmd in walk.commands("3")) == 1
        assert len(walk.writers("3")) == 1
        assert walk.commands("3") == walk.commands("4")


@pytest.mark.parametrize("hour,at", [(21, 26), (23, 22), (23, 24)])
@pytest.mark.parametrize("queued", [False, True])
async def test_kitchen_origin_pending_pose_is_not_clearance(walk, hour, at, queued):
    walk.start = walk.start.replace(hour=hour)
    await walk.tick(0, "desk")
    for t in range(2, at, 2):
        await walk.tick(t)
    await walk.tick(at, poll=False)
    async with walk.engine.lighting_transition_boundary.serialized():
        if queued:
            job = asyncio.create_task(walk.desk._check())
            await asyncio.sleep(0)
        walk.now += timedelta(milliseconds=10)
        walk.fusion.on_observation(PresenceReading(
            "desktop", walk.now, None, pose_visible_landmarks=17,
        ))
    if queued:
        await job
    else:
        await walk.desk._check()
    assert not walk.commands("3") and not walk.commands("4")
    if at == 22:
        await walk.tick(24)
        assert not walk.commands("1") and not walk.commands("3")


@pytest.mark.parametrize("hour,at,lamps", [(21, 26, {3, 4}), (23, 22, {1}), (23, 24, {3, 4})])
@pytest.mark.parametrize("change", [
    "pending", "lost", "pending_return", "lost_return", "fresh", "late", "rollback", "boundary",
    "latitude_restart", "latitude_blind", "latitude_person",
])
async def test_desktop_exit_rechecks_clearance_at_native_dispatch(walk, monkeypatch, hour, at, lamps, change):
    from tests.test_ws_manual_light_guard import soft_latched_bridge

    _, hue, _, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    engine = walk.engine
    engine._hue = hue
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    engine._current_mode = "watching"
    walk.start = walk.start.replace(hour=hour)
    await walk.tick(0, "desk")
    await engine._apply_mode("watching", force_resend=True)
    for seconds in range(2, at, 2):
        await walk.tick(seconds)
    calls.clear()
    # Keep the two clocks independent to simulate delayed delivery and NTP.
    tick = walk.fusion._clock.monotonic_ns()
    monkeypatch.setattr(walk.fusion._clock, "monotonic_ns", lambda: tick)
    await walk.tick(at, poll=False)
    ready, release = asyncio.Event(), asyncio.Event()
    original = asyncio.to_thread

    async def occupy(fn, *args, **kwargs):
        if fn.__name__ == "guarded_call":
            ready.set()
            await release.wait()
        return await original(fn, *args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", occupy)
    task = asyncio.create_task(walk.desk._check())
    try:
        await asyncio.wait_for(ready.wait(), 3)
        assert not calls
        walk.now += timedelta(milliseconds=20)
        if change.startswith("lost"):
            walk.fusion.invalidate_source("desktop")
        elif change.startswith("pending"):
            walk.fusion.on_observation(PresenceReading("desktop", walk.now, None))
        elif change.startswith("latitude_"):
            # The second camera can become unavailable and recover between
            # worker rendezvous even if Desktop stays explicitly clear.
            if change == "latitude_restart":
                walk.fusion.invalidate_source("latitude")
            else:
                visible = change == "latitude_person"
                walk.fusion.on_observation(PresenceReading(
                    "latitude", walk.now, True if visible else None,
                    detection_source="yolo" if visible else None,
                ))
            walk.now += timedelta(milliseconds=20)
            walk.fusion.on_observation(PresenceReading("latitude", walk.now, False))
        elif change in {"late", "rollback", "boundary"}:
            tick += (8 if change == "boundary" else 10) * 1_000_000_000
            wall = {"late": 10, "rollback": 1, "boundary": 8}[change]
            walk.now = walk.start + timedelta(seconds=at + wall)
            stamp = walk.start + timedelta(seconds=at + min(wall, 7))
            walk.fusion.on_observation(PresenceReading("desktop", stamp, False))
        if change == "fresh" or change.endswith("_return"):
            walk.now += timedelta(milliseconds=20)
            walk.fusion.on_observation(PresenceReading("desktop", walk.now, False))
    finally:
        release.set()
        await task

    assert {lid for lid, cmd in calls if cmd.get("on")} == (lamps if change in {"fresh", "boundary"} else set())


@pytest.mark.parametrize("hour,at", [(21, 26), (23, 22)])
@pytest.mark.parametrize("change", ["pending", "lost", "face"])
async def test_interrupted_desk_clearance_cannot_count_as_continuous(walk, hour, at, change):
    walk.start = walk.start.replace(hour=hour)
    walk.engine._current_mode = "watching"
    await walk.tick(0, "desk")
    for t in range(2, at, 2):
        await walk.tick(t)
    # A short ambiguous or interrupted update followed by a real
    # absence, both between two service polls.
    walk.now += timedelta(seconds=1)
    if change == "lost":
        walk.fusion.invalidate_source("desktop")
    else:
        walk.fusion.on_observation(PresenceReading(
            "desktop", walk.now, None if change == "pending" else True,
            detection_source="face" if change == "face" else None,
        ))
    await walk.tick(at)
    if hour == 23:
        assert not walk.commands("1")
    assert not walk.commands("3") and not walk.commands("4")


@pytest.mark.parametrize("hour,at,delay", [(21, 36, 10), (23, 32, 8)])
@pytest.mark.parametrize("transit_first", [True, False])
@pytest.mark.parametrize("event", ["uncertain", "unlocalized", "silence", "lost", "bed", "couch", "fresh"])
async def test_blocked_first_worker_cannot_spend_or_extend_a_desktop_departure(
    walk, monkeypatch, hour, at, delay, transit_first, event,
):
    from tests.test_ws_manual_light_guard import soft_latched_bridge

    _, hue, _, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    engine = walk.engine
    engine._hue = hue
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    engine._current_mode = "watching"
    walk.start = walk.start.replace(hour=hour)
    walk.transit_first = transit_first
    await walk.tick(0, "desk")
    await engine._apply_mode("watching", force_resend=True)
    for t in range(2, 26, 2):
        await _desktop_exit_sample(walk, t, "face")
    for t in range(26, at, 2):
        await walk.tick(t)
    calls.clear()
    wait, release = asyncio.Event(), asyncio.Event()
    original = asyncio.to_thread

    async def occupy(fn, *args, **kwargs):
        if fn.__name__ == "guarded_call":
            wait.set()
            await release.wait()
        return await original(fn, *args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", occupy)
    task = asyncio.create_task(walk.tick(at))
    try:
        await asyncio.wait_for(wait.wait(), 3)
        assert not calls
        if event == "silence":
            walk.now += timedelta(seconds=10)
        else:
            walk.now += timedelta(milliseconds=10)
            if event == "uncertain":
                walk.fusion.on_observation(PresenceReading("desktop", walk.now, None))
            elif event == "unlocalized":
                walk.fusion.on_observation(PresenceReading("desktop", walk.now, True, .98, "face"))
            elif event == "lost":
                walk.fusion.invalidate_source("desktop")
            elif event in {"bed", "couch"}:
                await walk.tick(at + .01, event, poll=False)
            await walk.tick(at + .02, poll=False)
    finally:
        release.set()
        await task

    def lifts(lid):
        return [cmd for lamp, cmd in calls if lamp == lid and cmd.get("on")]

    if event != "fresh":
        assert not lifts(3) and not lifts(4)
        if hour == 23:
            assert not lifts(1)
    first = at + (12 if event == "silence" else 2)
    for t in range(first, at + 46, 2):
        await walk.tick(t)
        if event in ("unlocalized", "uncertain"):
            # A new, complete dwell begins only after the veto.
            expected = int(t >= first + delay)
        elif event == "fresh":
            # The 20 ms worker wait pushes the two-second L1 ramp just
            # beyond the next poll.
            expected = int(t >= at + (4 if hour == 23 else 0))
        else:
            expected = 0
        assert len(lifts(3)) == len(lifts(4)) == expected, t
        if hour == 23:
            assert len(lifts(1)) <= 1


@pytest.mark.parametrize("hour", [21, 23])
@pytest.mark.parametrize("transit_first", [False, True])
async def test_camera_replacement_requires_new_desk_before_kitchen(walk, hour, transit_first):
    from backend.services.camera_service import CameraService

    camera = CameraService(AsyncMock(), walk.engine)
    camera.register_observation_invalidation_callback(walk.fusion.invalidate_source)
    walk.start = walk.start.replace(hour=hour)
    walk.transit_first = transit_first
    walk.engine._current_mode = "watching"
    await walk.tick(0, "desk")
    for t in range(2, 22, 2):
        await walk.tick(t)
    # A complete pause/resume between polls must not manufacture a trip
    # or clear the independent Desktop reading.
    reading = walk.fusion.get_source_reading("desktop")
    camera._invalidate_live_detection_state()
    assert walk.fusion.get_source_reading("desktop") is reading
    assert walk.fusion.get_source_reading("latitude") is None
    for t in range(22, 52, 2):
        await walk.tick(t)
    assert not walk.commands("3") and not walk.commands("4")
    await walk.tick(52, "desk")
    for t in range(54, 94, 2):
        await walk.tick(t)
    assert walk.commands("3") == walk.commands("4")
    # The independent evening Transit lamp restores the room to Off
    # on Desk return, before the one new kitchen lift.
    expected = [False, True] if hour == 21 else [True]
    assert [cmd["on"] for cmd in walk.commands("3")] == expected
    await camera.close()
