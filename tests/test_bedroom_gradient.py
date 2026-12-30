"""Synthetic adopted fixture beside the real lighting engine. No Hue network."""
import asyncio
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from backend.services.automation_engine import AutomationEngine
from backend.services.away_manager import AwayManager
from backend.services.bedroom_gradient import ambient_state
from backend.services.decision_clock import SystemDecisionClock
from backend.services.light_override_manager import TZ
from backend.services.light_state_calculator import ALL_LIGHT_IDS
from backend.services.lighting_transition_boundary import lighting_write_validator
from backend.services.ws_manual_light_guard import dispatch_manual_light
from tests.conftest import MockHueService, MockHueV2Service, MockWebSocketManager


@dataclass(frozen=True)
class Binding:
    light_id: str = "83"
    resource_id: str = "lamp"
    device_id: str = "device"
    bridge_id: str = "bridge"
    enrollment_id: str = "adopted"
    max_points: int = 3
    modes: tuple[str, ...] = ("interpolated_palette",)


class Adapter:
    def __init__(self, binding):
        self.binding = binding
        self.live = True
        self.reading = {"id": binding.light_id, "light_id": binding.light_id,
                        "reachable": True, "on": False, "bri": 55}
        self.reads = 0
        self.calls = []
        self.before_send = self.after_send = None
        self.accept = True
        self.ack = True

    def current(self, binding):
        return self.live and self.binding is binding

    async def get_light(self, binding):
        self.reads += 1
        return self.reading.copy()

    async def set_light(self, binding, state, *, track_off_ack=False):
        validator = lighting_write_validator.get()
        assert validator is not None and validator.dispatch_lease
        if self.before_send:
            await self.before_send()
        if not self.accept:
            return True  # Bad adapter. An unaccepted ACK must not count.
        if validator.accept_command() is None:
            return False
        assert validator.accept_command() is None
        self.calls.append((binding, state.copy(), track_off_ack))
        self.reading.update(state)
        if self.after_send:
            await self.after_send()
        if isinstance(self.ack, Exception):
            raise self.ack
        return self.ack


class Room:
    def __init__(self, *, bind=True, hour=19):
        self.now = datetime(2026, 12, 18, hour, 30, tzinfo=TZ)
        self.hue = MockHueService()
        self.hue.breaker_open = False
        self.hue.known_light_ids = set(ALL_LIGHT_IDS)
        for lid, reading in self.hue._lights.items():
            reading["light_id"] = lid
        self.engine = e = AutomationEngine(self.hue, MockHueV2Service(), MockWebSocketManager())
        self.hue._transition_boundary = e.lighting_transition_boundary
        e._effect_manager._tracker_known = True
        e._effect_manager._startup_observation_pending = False
        e._now = lambda: self.now
        e._overrides._clock = SystemDecisionClock(utc_now_fn=lambda: self.now.astimezone(timezone.utc))
        e._current_mode = "working"
        e._persist_override_state = AsyncMock(return_value=True)
        self.valid = True
        self.binding = Binding()
        self.adapter = Adapter(self.binding)
        if bind:
            e.bind_bedroom_gradient(self.binding, self.adapter)

    async def send(self, state):
        return await self.engine.dispatch_bedroom_gradient(
            self.binding, state, context_valid=lambda: self.valid,
        )

    async def apply(self, mode):
        self.engine._current_mode = mode
        await self.engine._apply_mode(mode, force_resend=True)

    def manual(self):
        return self.engine.bedroom_gradient_manual(self.binding)

    async def resume(self):
        return await self.engine.resume_bedroom_gradient(self.binding, context_valid=lambda: self.valid)


@pytest.fixture
async def room():
    r = Room()
    try:
        yield r
    finally:
        await r.engine.close()


@pytest.mark.parametrize("hour,period,cap", [
    (14, "day", 34), (19, "evening", 26), (21, "night", 15), (23, "late_night", 8),
])
@pytest.mark.parametrize("mode", [
    "working", "gaming", "relax", "watching", "sleeping", "cooking", "social", "idle", "gameday", "pregameday",
])
async def test_static_accent_preserves_the_six_roles(room, mode, hour, period, cap):
    control = Room(bind=False, hour=hour)
    room.now = control.now
    try:
        for r in (control, room):
            await r.apply(mode)
        assert tuple(sorted(ALL_LIGHT_IDS)) == ("1", "2", "3", "4", "5", "6")
        assert room.hue._lights == control.hue._lights
        assert room.engine._last_applied_per_light == control.engine._last_applied_per_light
        assert not control.adapter.calls
        target = ambient_state(mode, period, 1.0)
        assert room.adapter.calls == [(room.binding, target, False)]
        if mode in {"watching", "sleeping"}:
            assert target["on"] is False and set(target) == {"on", "transitiontime"}
        if target["on"]:
            assert 1 <= target["bri"] <= cap
            assert ambient_state(mode, period, 1.5)["bri"] <= cap
            if mode in {"gaming", "relax"}:
                assert len(target["gradient"]) == 2 and "ct" not in target
            elif period != "day":
                assert target["ct"] >= 333
        if mode != "sleeping":
            await room.engine._apply_mode(mode)
            assert len(room.adapter.calls) == 1
    finally:
        await control.engine.close()


async def test_binding_alone_never_grants_a_generic_path(room):
    e, binding, a = room.engine, room.binding, room.adapter
    assert e.bedroom_gradient_binding is binding
    assert not a.reads and not a.calls and not room.manual()
    assert (await e.dispatch_bedroom_gradient(
        replace(binding), {"on": True}, context_valid=lambda: True,
    )).status == "denied"
    assert (await dispatch_manual_light(e, room.hue, binding.light_id, {"on": True})).status == "denied"
    assert (await e.dispatch_bedroom_gradient_off(
        binding, {"on": True}, context_valid=lambda: True,
    )).status == "denied"
    for invalid in (
        replace(binding, light_id="6"), replace(binding, light_id="06"), replace(binding, device_id=""),
        replace(binding, enrollment_id=""), replace(binding, max_points=1), replace(binding, light_id="0"),
    ):
        with pytest.raises(ValueError):
            e.bind_bedroom_gradient(invalid, Adapter(invalid))
    e.bind_bedroom_gradient(None, None)
    await room.apply("gaming")
    assert (await room.send({"on": True})).status == "denied"
    assert not a.reads and not a.calls


@pytest.mark.parametrize("state", [
    {}, {"transitiontime": 1}, {"bri": 0}, {"bri": 255}, {"bri": True}, {"on": 1},
    {"on": True, "hue": 0}, {"color": "red"}, {"color": "#xx0066"},
    {"ct": 370, "color": "#ff0000"}, {"ct": 152}, {"transitiontime": -1, "on": False},
    {"gradient": ["#123456", "#000000"]}, {"gradient": ("#abcdef",)},
    {"gradient": ("#abcdef",) * 4}, {"gradient": ("#abcdef", "#abc")},
    {"gradient": ("#11ffff", "#ffffff"), "color": "#21078a"},
    {"gradient": ("#11ffff", "#ffffff"), "gradient_mode": "unavailable"},
    {"gradient_mode": "interpolated_palette", "bri": 2},
])
async def test_malformed_or_unsupported_native_fields_denied_before_io(room, state):
    assert (await room.send(state)).status == "denied"
    assert not room.adapter.calls and not room.adapter.reads


@pytest.mark.parametrize("state", [
    {"on": True, "bri": 4}, {"on": False}, {"bri": 1}, {"ct": 381},
    {"color": "#2a80DF"}, {"gradient": ("#acadbc", "#123456", "#00ffff"),
                            "gradient_mode": "interpolated_palette", "transitiontime": 21},
])
async def test_manual_native_ack_hold_and_resume_are_isolated(room, state):
    e = room.engine
    e.mark_light_manual("4", {"on": False})
    stamp = e.manual_light_overrides["4"]
    result = await room.send(state)
    assert result.status == "acknowledged" and result.before["on"] is False
    assert room.manual()
    assert room.adapter.calls == [(room.binding, state, False)]
    assert room.adapter.reading["on"] is state.get("on", False)
    await room.apply("gaming")
    assert len(room.adapter.calls) == 1
    assert e.manual_light_overrides == {"4": stamp}
    assert e._state.manual_light_targets == {"4": {"on": False}}
    assert room.binding.light_id not in e._last_applied_per_light
    assert (await room.resume()).status == "acknowledged"
    assert not room.manual() and len(room.adapter.calls) == 1
    assert e.manual_light_overrides == {"4": stamp}
    await room.apply("gaming")
    assert len(room.adapter.calls) == 2 and "gradient" in room.adapter.calls[-1][1]


@pytest.mark.parametrize("problem", ["offline", "unreachable", "wrong_id", "wrong_light", "session", "no_accept"])
async def test_no_claim_from_unverified_identity_session_or_adapter(room, problem):
    a = room.adapter
    if problem == "offline":
        a.live = False
    elif problem == "unreachable":
        a.reading["reachable"] = False
    elif problem == "wrong_id":
        a.reading["id"] = "99"
    elif problem == "wrong_light":
        a.reading["light_id"] = "99"
    elif problem == "session":
        room.valid = False
    elif problem == "no_accept":
        a.accept = False
    result = await room.send({"color": "#c08760"})
    assert result.status == ("denied" if problem == "session" else
                             "uncertain" if problem == "no_accept" else "unavailable")
    assert not room.manual() and not a.calls
    room.engine._persist_override_state.assert_not_awaited()


@pytest.mark.parametrize("actor", ["mode", "manual"])
@pytest.mark.parametrize("change", [
    "disable", "away", "return", "scene", "effect", "external", "replaced", "unbind_aba", "sleeping",
])
@pytest.mark.parametrize("timing", ["before", "after"])
async def test_original_binding_and_owner_survive_every_await(room, actor, change, timing):
    e, a = room.engine, room.adapter
    if actor == "manual":
        assert not room.manual()

    async def change_owner():
        if change == "disable":
            e.enabled = False
        elif change == "away":
            e.arm_away_suppression("test")
        elif change == "return":
            e.arm_host_return_suppression("test")
        elif change == "scene":
            e._active_scene_override_key = ("working", "night", "name", "bridge")
        elif change == "effect":
            e._effect_manager._active_name = "candle"
            e._effect_manager._active_lights = [room.binding.light_id]
        elif change == "external":
            e._external_off_detected = True
        elif change == "replaced":
            replacement = replace(room.binding, enrollment_id="new")
            e.bind_bedroom_gradient(replacement, Adapter(replacement))
        elif change == "unbind_aba":
            e.bind_bedroom_gradient(None, None)
            e.bind_bedroom_gradient(room.binding, a)
        else:
            e._current_mode = "sleeping"

    if timing == "before":
        a.before_send = change_owner
    else:
        a.after_send = change_owner
    if actor == "manual":
        assert (await room.send({"bri": 4})).status == "uncertain"
    else:
        await room.apply("working")
    assert len(a.calls) == int(timing == "after")
    assert not room.manual()
    fixture = e._bedroom_gradient.fixture
    assert fixture is None or fixture.last_command is None
    e._persist_override_state.assert_not_awaited()


@pytest.mark.parametrize("mode", [
    "working", "gaming", "relax", "watching", "sleeping", "cooking", "social", "gameday", "pregameday",
])
@pytest.mark.parametrize("startup", ["static", "effect"])
async def test_first_activity_after_boot_keeps_the_exact_companion(room, mode, startup):
    control = Room(bind=False)
    try:
        for r in (room, control):
            effects = r.engine._effect_manager
            effects._tracker_known = False
            effects._startup_observation_pending = True
            effects._hue_v2.observe_no_effects = AsyncMock(return_value=startup == "static")
            effects._hue_v2.stop_effect_all = AsyncMock(return_value=True)
            await r.apply(mode)
            effects._hue_v2.observe_no_effects.assert_awaited_once_with(set(ALL_LIGHT_IDS))
            assert effects._hue_v2.stop_effect_all.await_count == int(startup == "effect")
            assert effects.authority_known
        assert room.hue._lights == control.hue._lights
        assert room.adapter.calls == [(room.binding, ambient_state(mode, "evening", 1.0), False)]
    finally:
        await control.engine.close()


@pytest.mark.parametrize("change", ["none", "disable_aba", "binding_aba", "lamp", "unknown"])
async def test_effect_handoff_cannot_renew_stale_companion(room, change):
    e = room.engine
    effects = e._effect_manager
    effects._active_name = "candle"
    effects._active_lights = ["6"]

    async def stop():
        if change == "disable_aba":
            e.enabled = False
            e.enabled = True
        elif change == "binding_aba":
            e.bind_bedroom_gradient(None, None)
            e.bind_bedroom_gradient(room.binding, room.adapter)
        elif change == "lamp":
            e.lighting_transition_boundary.authority.invalidate([room.binding.light_id])
        return change != "unknown"

    effects._hue_v2.stop_effect_all = AsyncMock(side_effect=stop)
    await room.apply("gaming")
    effects._hue_v2.stop_effect_all.assert_awaited_once()
    assert len(room.adapter.calls) == int(change == "none")


async def test_revocation_before_effect_checkpoint_is_final(room, monkeypatch):
    e = room.engine
    effects = e._effect_manager
    effects._tracker_known = False
    original = effects.reconcile

    async def revoke(*args, **kwargs):
        e.lighting_transition_boundary.authority.invalidate([room.binding.light_id])
        return await original(*args, **kwargs)

    monkeypatch.setattr(effects, "reconcile", revoke)
    await room.apply("working")
    assert effects.authority_known and not room.adapter.calls
    await room.apply("working")
    assert len(room.adapter.calls) == 1


@pytest.mark.parametrize("actor", ["manual", "idle"])
@pytest.mark.parametrize("observation", ["static", "effect", "revoked", "timeout", "partial", "stale"])
async def test_only_complete_current_boot_read_can_establish_idle_or_manual_control(room, actor, observation):
    e = room.engine
    effects = e._effect_manager
    effects._tracker_known = False
    effects._startup_observation_pending = observation != "stale"
    if observation == "partial":
        effects._hue_v2.mapped_light_ids = ["1", "2", "5"]

    async def observe(required):
        assert required == set(ALL_LIGHT_IDS)
        assert e.lighting_transition_boundary.held_by_current_task
        if observation == "revoked":
            e.enabled = False
            e.enabled = True
        if observation == "timeout":
            raise TimeoutError()
        return observation != "effect"

    effects._hue_v2.observe_no_effects = AsyncMock(side_effect=observe)
    effects._hue_v2.stop_effect_all = AsyncMock()
    if actor == "idle":
        await room.apply("idle")
    else:
        result = await room.send({"on": True})
        assert result.status == ("acknowledged" if observation == "static" else "denied")
    assert effects._hue_v2.observe_no_effects.await_count == int(observation not in {"stale", "partial"})
    effects._hue_v2.stop_effect_all.assert_not_awaited()
    assert effects.authority_known == (observation == "static")
    assert len(room.adapter.calls) == int(observation == "static")


async def test_no_boot_observation_without_adoption_or_live_user(room):
    e = room.engine
    effects = e._effect_manager
    effects._tracker_known = False
    effects._startup_observation_pending = True
    effects._hue_v2.observe_no_effects = AsyncMock(return_value=True)
    room.valid = False
    assert (await room.send({"on": True})).status == "denied"
    e.bind_bedroom_gradient(None, None)
    await room.apply("idle")
    effects._hue_v2.observe_no_effects.assert_not_awaited()
    assert not room.adapter.calls


@pytest.mark.parametrize("ack", [False, None, "partial", TimeoutError()])
@pytest.mark.parametrize("actor", ["owner", "automatic"])
async def test_ambiguous_or_missing_bridge_result_drops_only_dedup(room, actor, ack):
    e = room.engine
    await room.apply("working")
    fixture = e._bedroom_gradient.fixture
    assert fixture.last_command
    room.adapter.ack = ack
    if actor == "owner":
        assert (await room.send({"on": False})).status == "uncertain"
    else:
        await room.apply("gaming")
    assert len(room.adapter.calls) == 2
    assert fixture.last_command is None and not room.manual()
    e._persist_override_state.assert_not_awaited()


@pytest.mark.parametrize("stage", ["before", "after", "persist", "failure"])
async def test_live_owner_required_through_actual_send_and_publication(room, stage):
    e, a = room.engine, room.adapter

    async def revoke(**kwargs):
        room.valid = False

    if stage == "before":
        a.before_send = revoke
    elif stage == "after":
        a.after_send = revoke
    else:
        e._persist_override_state.side_effect = revoke if stage == "persist" else ValueError()
    result = await room.send({"gradient": ("#F4C484", "#AE7482")})
    assert result.status == "uncertain"
    assert len(a.calls) == int(stage != "before")
    assert room.manual() == (stage in {"persist", "failure"})


@pytest.mark.parametrize("next_action", ["manual", "resume", "auto"])
async def test_queued_work_cannot_borrow_an_identical_reenrollment(room, next_action):
    e, b, a = room.engine, room.binding, room.adapter
    if next_action == "resume":
        await room.send({"on": True})
        a.calls.clear()
    async with e.lighting_transition_boundary.serialized():
        if next_action == "auto":
            task = asyncio.create_task(room.apply("working"))
        else:
            task = asyncio.create_task(room.resume() if next_action == "resume" else room.send({"bri": 20}))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        e.bind_bedroom_gradient(None, None)
        e.bind_bedroom_gradient(b, a)
    result = await task
    if next_action != "auto":
        assert result.status == "denied"
    assert not a.calls and not room.manual()


async def test_cancel_after_send_drains_before_owner_resume(room):
    a = room.adapter
    entered, proceed = asyncio.Event(), asyncio.Event()

    async def delayed_reply():
        entered.set()
        await proceed.wait()

    a.after_send = delayed_reply
    task = asyncio.create_task(room.send({"on": True}))
    await asyncio.wait_for(entered.wait(), 2)
    task.cancel()
    await asyncio.sleep(0)
    assert not task.done() and not room.manual()
    proceed.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert room.manual() and len(a.calls) == 1
    assert (await room.resume()).status == "acknowledged"
    assert not room.manual() and len(a.calls) == 1


async def test_unpersisted_resume_preserves_exact_hold_without_output(room):
    e = room.engine
    await room.send({"on": False})
    original = e._bedroom_gradient.hold
    e._persist_override_state.side_effect = TimeoutError()
    assert (await room.resume()).status == "uncertain"
    assert e._bedroom_gradient.hold is original
    await room.apply("gaming")
    assert len(room.adapter.calls) == 1


@pytest.mark.parametrize("source,mode,kept", [
    ("ambient_relax", "relax", True), ("watching_sleep_guard", "sleeping", True),
    ("api:test", "sleeping", False), ("api:test", "watching", False), ("api:test", "working", False),
])
async def test_mode_choices_and_autonomous_transitions_match_manual_hold_semantics(room, source, mode, kept):
    e = room.engine
    e._broadcast_mode = AsyncMock()
    assert (await room.send({"on": True, "bri": 6})).status == "acknowledged"
    assert await e.set_manual_override(mode, source=source)
    assert room.manual() == kept
    assert len(room.adapter.calls) == (1 if kept else 2)
    if not kept:
        assert room.adapter.calls[-1][1] == ambient_state(mode, "evening", 1.0)


async def test_timeout_preserves_hold_and_explicit_auto_releases_it(room):
    e = room.engine
    e._broadcast_mode = AsyncMock()
    await e.set_manual_override("cooking", source="api:test")
    await room.send({"on": False})
    await e.clear_override(source="timeout_4h")
    assert room.manual() and len(room.adapter.calls) == 2
    await e.clear_override(source="api:test", user_requested_auto=True)
    assert not room.manual()
    assert room.adapter.calls[-1][1] == ambient_state("working", "evening", 1.0)


@pytest.mark.parametrize("month,hour", [(3, 6), (11, 5)])
@pytest.mark.parametrize("timeout", [1, 4])
async def test_stamp_expiry_uses_elapsed_time_only_and_no_replay(room, month, hour, timeout):
    start = datetime(2026, month, 8 if month == 3 else 1, hour, 30, tzinfo=timezone.utc)
    e = room.engine
    room.now = start.astimezone(TZ)
    e.override_timeout_hours = timeout
    await room.send({"bri": 4})
    deadline = start + timedelta(hours=timeout)
    room.now = deadline.astimezone(TZ)
    assert room.manual() and not e._bedroom_gradient.expire()
    room.now = (deadline + timedelta(microseconds=1)).astimezone(TZ)
    assert not room.manual() and e._bedroom_gradient.expire()
    assert not e._bedroom_gradient.expire() and len(room.adapter.calls) == 1


@pytest.mark.parametrize("different", [None, "bridge_id", "device_id", "resource_id", "enrollment_id", "light_id"])
async def test_restart_matches_exact_adoption_without_replaying_a_target(room, monkeypatch, different):
    from backend.api.routes import routines

    saved = AsyncMock()
    monkeypatch.setattr(routines, "save_setting", saved)
    del room.engine._persist_override_state
    assert (await room.send({"gradient": ("#112233", "#408059")})).status == "acknowledged"
    payload = saved.await_args.args[1]
    hold = payload["bedroom_gradient_hold"]
    assert set(hold) == {"identity", "stamp_utc"}
    assert len(hold["identity"]) == 64 and "#112233" not in str(payload)
    assert room.binding.light_id not in payload["manual_light_stamps_utc"]
    monkeypatch.setattr(routines, "load_setting", AsyncMock(return_value=payload))
    restarted = Room(bind=False)
    try:
        b = replace(room.binding, **({different: "92"} if different else {}))
        a = Adapter(b)
        e = restarted.engine
        e.bind_bedroom_gradient(b, a)
        await e.load_override_state()
        assert e.bedroom_gradient_manual(b) == (different is None)
        assert not a.calls and not a.reads and not e.manual_light_overrides
    finally:
        await restarted.engine.close()


def departure(room):
    return AwayManager(
        engine=room.engine, hue_getter=lambda: room.hue,
        sonos_getter=lambda: None, tts_getter=lambda: None, notifier_getter=lambda: None,
        save_setting=AsyncMock(), load_setting=AsyncMock(return_value=None),
    )


@pytest.mark.parametrize("existing", [True, False])
@pytest.mark.parametrize("actor", ["override", "auto", "leave"])
async def test_enrollment_during_prior_persistence_never_inherits_old_decision(room, existing, actor):
    e = room.engine
    if not existing:
        e.bind_bedroom_gradient(None, None)
    replacement = replace(room.binding, enrollment_id="next")
    adapter = Adapter(replacement)
    manager = departure(room)
    e._broadcast_mode = AsyncMock()

    async def enroll(*args, **kwargs):
        e.bind_bedroom_gradient(replacement, adapter)

    try:
        if actor == "leave":
            manager._save_setting.side_effect = enroll
            await manager.handle_event("leave", "synthetic")
            assert not any(lamp["on"] for lamp in room.hue._lights.values())
        else:
            e._persist_override_state.side_effect = enroll
            if actor == "override":
                await e.set_manual_override("gaming", source="api:test")
            else:
                await e.clear_override(source="api:test", user_requested_auto=True)
            assert e._last_applied_per_light
        assert not adapter.calls and not room.adapter.calls
        assert not adapter.reads and not room.adapter.reads
    finally:
        await manager.close()


@pytest.mark.parametrize("cause", ["leave", "restart"])
@pytest.mark.parametrize("reply", ["complete", "uncertain", "offline", "replaced", "expired"])
async def test_away_targets_only_the_original_adoption_and_retries_only_missing_off(room, cause, reply):
    e, a, h = room.engine, room.adapter, room.hue
    manager = departure(room)
    assert (await room.send({"on": True})).status == "acknowledged"
    a.calls.clear()
    h._lights["98"] = {"light_id": "98", "on": True}
    h.known_light_ids.update({"98", room.binding.light_id})
    h.set_light = AsyncMock(wraps=h.set_light)
    a.live = reply != "offline"
    a.ack = reply == "complete"

    try:
        if cause == "leave":
            await manager.handle_event("leave", "synthetic")
        else:
            manager._load_setting.return_value = {"away": True}
            await manager.load_state()
        assert e._external_off_detected and e._away_hold
        assert room.manual()
        assert set(manager.status()["off_convergence"]["target_ids"]) == set(ALL_LIGHT_IDS) | {"83"}
        assert sorted(c.args[0] for c in h.set_light.await_args_list) == sorted(ALL_LIGHT_IDS)
        assert h._lights["98"]["on"] is True
        assert manager._off_outcome == ("converged" if reply == "complete" else "pending")
        assert len(a.calls) == int(reply != "offline")
        if reply == "replaced":
            e.bind_bedroom_gradient(None, None)
            e.bind_bedroom_gradient(room.binding, a)
        if reply == "expired":
            manager._off_deadline = 0
        a.live = a.ack = True
        await manager._attempt_off(manager._off_generation)
        assert len(a.calls) == (2 if reply == "uncertain" else 1)
        assert all(call[1] == {"on": False, "transitiontime": 30} for call in a.calls)
        assert h.set_light.await_count == len(ALL_LIGHT_IDS)
        assert manager._off_outcome == ("pending" if reply in {"expired", "replaced"} else "converged")
        assert (await room.send({"on": True})).status == "denied"
    finally:
        await manager.close()


@pytest.mark.parametrize("timing", ["before", "after"])
async def test_away_late_release_never_acknowledges_or_retries_after_return(room, timing):
    manager = departure(room)

    async def superseded():
        manager._cancel_off_convergence()

    if timing == "before":
        room.adapter.before_send = superseded
    else:
        room.adapter.after_send = superseded
    try:
        await manager.handle_event("leave", "synthetic")
        assert len(room.adapter.calls) == int(timing == "after")
        assert manager._off_outcome == "superseded" and room.binding.light_id not in manager._off_acknowledged
    finally:
        await manager.close()


@pytest.mark.parametrize("power", ["lit", "dark", "missing", "unknown", "relinked"])
async def test_adopted_power_is_part_of_a_complete_current_dark_room(room, power):
    e, h = room.engine, room.hue
    for lamp in h._lights.values():
        lamp["on"] = False

    async def read():
        lights = await h.get_all_lights()
        if power == "relinked":
            e.bind_bedroom_gradient(None, None)
            e.bind_bedroom_gradient(room.binding, room.adapter)
        if power != "missing":
            lights.append(dict(room.adapter.reading, on=None if power == "unknown" else power == "lit"))
        return lights

    h.get_power_lights = read
    assert await e._check_external_off() == (power == "dark")
    assert not room.adapter.calls


@pytest.mark.parametrize("protection", ["none", "suppressed", "sleeping", "dnd", "return", "away"])
async def test_group_off_and_one_authenticated_owner_never_release_other_lamps(room, protection):
    e, b = room.engine, room.binding
    if protection != "none":
        e._external_off_detected = True
    if protection == "dnd":
        e.is_dnd_active = lambda: True
    elif protection == "sleeping":
        e._current_mode = "sleeping"
    elif protection == "return":
        e.arm_host_return_suppression("synthetic")
    elif protection == "away":
        e.arm_away_suppression("synthetic")
    room.adapter.reading["on"] = True
    initial = {k: v.copy() for k, v in room.hue._lights.items()}
    group = await e.dispatch_bedroom_gradient_off(b, {"on": False}, context_valid=lambda: True)
    if protection == "none":
        assert group.status == "acknowledged" and room.manual()
    else:
        assert group.status == "denied" and not room.manual()
        result = await room.send({"on": False})
        if protection == "suppressed":
            assert result.status == "acknowledged" and room.adapter.calls[-1][2] is True
            assert (await room.send({"on": True, "bri": 3})).status == "acknowledged"
            await room.apply("gaming")
            assert len(room.adapter.calls) == 2
        else:
            assert result.status == "denied" and not room.adapter.calls
        assert e._external_off_detected
    assert room.hue._lights == initial


@pytest.mark.parametrize("source", ["direct", "auto"])
@pytest.mark.parametrize("initial", ["dnd", "disabled"])
@pytest.mark.parametrize("change", ["none", "travel", "disabled_aba", "scene", "newer"])
async def test_only_explicit_projector_off_survives_an_existing_lock(room, source, initial, change):
    e = room.engine
    e._broadcast_mode = AsyncMock()
    e._current_mode = "watching"
    await e.set_manual_override("gaming", source="api:test")
    assert room.adapter.reading["on"] is True
    room.adapter.calls.clear()
    if initial == "dnd":
        e._dnd._persist = AsyncMock()
        e._dnd._broadcast = AsyncMock()
        await e.enable_dnd(5)
    else:
        e.enabled = False

    async def update():
        if change == "travel":
            e.arm_away_suppression("travel")
        elif change == "disabled_aba":
            e.enabled = not e.enabled
            e.enabled = not e.enabled
        elif change == "scene":
            e._active_scene_override_key = ("watching", "evening", "new", "bridge")
        elif change == "newer":
            e._manual_override = True
            e._override_mode = "cooking"

    room.adapter.before_send = AsyncMock(side_effect=update)
    if source == "direct":
        await e.set_manual_override("watching", source="api:test")
    else:
        await e.clear_override(source="api:test", user_requested_auto=True)
    room.adapter.before_send.assert_awaited_once()
    assert [x[1] for x in room.adapter.calls] == ([{"on": False, "transitiontime": 30}] if change == "none" else [])
    if change == "none":
        # A later camera callback is not the original owner instruction.
        room.adapter.calls.clear()
        e._bedroom_gradient.fixture.last_command = None
        await e.notify_camera_commit()
        await e._apply_mode("watching", watching_refresh=True)
        assert not room.adapter.calls


@pytest.mark.parametrize("mode", ["working", "relax"])
async def test_only_completed_scene_release_permits_projector_off(room, mode):
    e = room.engine
    e._broadcast_mode = AsyncMock()
    await e.set_manual_override("gaming", source="api:test")
    e._scene_overrides = {mode: {"evening": "scene"}}
    await e.set_manual_override(mode, source="api:test")
    assert e._active_scene_override_key is not None and len(room.adapter.calls) == 1
    await e.set_manual_override("watching", source="api:test")
    assert e._active_scene_override_key is None
    assert [c[1]["on"] for c in room.adapter.calls] == [True, False]


@pytest.mark.parametrize("change", ["none", "bed", "same", "aba", "expired", "period"])
@pytest.mark.parametrize("timing", ["before", "after"])
async def test_physical_receipt_is_never_refreshed_during_the_native_turn(room, change, timing):
    from backend.services.presence_fusion import PresenceFusion, PresenceReading

    e = room.engine
    fusion = PresenceFusion(clock=e._overrides._clock)
    e._presence_fusion = fusion
    e.lighting_transition_boundary.authority.bind_source_gate(fusion.physical_source_acceptance_gate)

    def publish(zone):
        fusion.on_observation(PresenceReading(
            "desktop", room.now.astimezone(timezone.utc), face_present=True, face_confidence=.99,
            zone=zone, detection_source="face",
        ))

    async def changed():
        if change in {"bed", "aba"}:
            publish("bed")
        if change in {"same", "aba"}:
            publish("desk")
        if change == "expired":
            room.now += timedelta(seconds=8.001)
        if change == "period":
            room.now += timedelta(hours=2)

    publish("desk")
    if timing == "before":
        room.adapter.before_send = changed
    else:
        room.adapter.after_send = changed
    await room.apply("working")
    assert len(room.adapter.calls) == int(change == "none" or timing == "after")
    assert bool(e._bedroom_gradient.fixture.last_command) == (change == "none")


@pytest.fixture
def evening_schedule(room, monkeypatch):
    # The legacy idle schedule uses wall time independently of engine._now.
    # Keep it on the same evening as the simulated camera observations.
    class ScheduleClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return room.now.astimezone(tz) if tz else room.now.replace(tzinfo=None)

    monkeypatch.setattr("backend.services.automation_engine.datetime", ScheduleClock)


@pytest.mark.usefixtures("evening_schedule")
@pytest.mark.parametrize("departure", [False, True])
@pytest.mark.parametrize("change", ["same", "enroll", "replace", "relink"])
async def test_desk_handoff_keeps_original_enrollment_across_camera_refresh(room, departure, change):
    from types import SimpleNamespace

    from backend.services.presence_fusion import PresenceFusion, PresenceReading

    e = room.engine
    e._broadcast_mode = AsyncMock()
    e._current_mode = "watching"
    e._mode_source = "process"
    e._mode_source_key = "process:latitude"
    presence = PresenceFusion(clock=e._overrides._clock)
    e._presence_fusion = presence
    e.lighting_transition_boundary.authority.bind_source_gate(presence.physical_source_acceptance_gate)
    presence.on_observation(PresenceReading(
        "desktop", room.now.astimezone(timezone.utc), face_present=True, zone="desk", detection_source="face",
    ))
    if departure:
        assert await e._reconcile_desk_activity_from_physical_source()
        room.now += timedelta(seconds=2)
        presence.on_observation(PresenceReading(
            "desktop", room.now.astimezone(timezone.utc), face_present=False,
        ))
        assert not await e._reconcile_desk_activity_from_physical_source()
        room.now += timedelta(seconds=30.001)
        # The original static state is no longer deduplicated at release.
        e._bedroom_gradient.fixture.last_command = None

    binding, adapter = room.binding, room.adapter
    if change == "enroll":
        e.bind_bedroom_gradient(None, None)
    if change in {"enroll", "replace"}:
        binding = replace(room.binding, light_id="28", enrollment_id="next")
        adapter = Adapter(binding)
    room.adapter.calls.clear()
    waiting, resume = asyncio.Event(), asyncio.Event()

    async def on_mode_change(mode, *, owner_is_current):
        assert mode == "idle" and owner_is_current()
        waiting.set()
        await resume.wait()

    e.set_camera_service(SimpleNamespace(on_mode_change=on_mode_change))
    e.register_on_mode_change(on_mode_change, with_owner_guard=True)
    task = asyncio.create_task(e._reconcile_desk_activity_from_physical_source())
    try:
        await asyncio.wait_for(waiting.wait(), 2)
        if change == "relink":
            e.bind_bedroom_gradient(None, None)
        e.bind_bedroom_gradient(binding, adapter)
    finally:
        resume.set()
    assert await task
    assert (e.current_mode, e._mode_source_key) == ("idle", "time")
    # The same Desktop POST next asks for a camera overlay refresh.
    await e.notify_camera_commit()
    assert set(e._last_applied_per_light) == set(ALL_LIGHT_IDS)
    assert len(adapter.calls) == int(change == "same")
    if adapter is not room.adapter:
        assert not room.adapter.calls
    await e._apply_mode(e.current_mode)
    assert [c[1] for c in adapter.calls] == [ambient_state("idle", "evening", 1.0)]


@pytest.mark.parametrize("path", ["arrive", "presence", "auto", "prepare", "activate", "background"])
@pytest.mark.parametrize("change", ["same", "enroll", "replace", "relink"])
async def test_home_reapply_never_transfers_an_older_decision_to_another_lamp(room, path, change):
    from types import SimpleNamespace

    from fastapi import BackgroundTasks
    from starlette.requests import Request

    from backend.api.routes.automation import ManualOverride, set_override
    from backend.api.routes.presence import activate_home_reconciliation
    from backend.services.presence_fusion import PresenceFusion, PresenceReading

    e = room.engine
    e._broadcast_mode = AsyncMock()
    if change == "enroll":
        e.bind_bedroom_gradient(None, None)
    binding, adapter = room.binding, room.adapter
    if change in {"enroll", "replace"}:
        binding = replace(binding, light_id="28", enrollment_id="other")
        adapter = Adapter(binding)
    manager = departure(room)
    request = Request({
        "type": "http", "method": "POST", "path": "/api/automation/override", "headers": [],
        "client": ("127.0.0.1", 12345), "server": ("localhost", 8000), "scheme": "http", "query_string": b"",
        "app": SimpleNamespace(state=SimpleNamespace(automation=e, away_manager=manager, limiter=None)),
    })
    saved = {}

    def bind():
        if change == "relink":
            e.bind_bedroom_gradient(None, None)
        e.bind_bedroom_gradient(binding, adapter)

    async def save(key, payload):
        if path in {"arrive", "presence", "prepare"} and payload.get("away") is False:
            bind()
        saved[key] = payload.copy()

    async def load(key, *args, **kwargs):
        if path == "activate" and saved.pop("activating", False):
            bind()
        return saved.get(key)

    manager._save_setting = save
    manager._load_setting = load
    manager._notify = AsyncMock()
    try:
        if path != "auto":
            await manager.handle_event("leave", "synthetic")
            room.adapter.calls.clear()
        if path == "arrive":
            assert (await manager.handle_event("arrive", "synthetic"))["changed"]
        elif path in {"auto", "presence"}:
            presence = PresenceFusion(clock=e._overrides._clock)
            manager._presence_getter = lambda: presence
            reading = PresenceReading(
                "desktop", room.now.astimezone(timezone.utc), face_present=True,
                face_confidence=.99, zone="desk", detection_source="face",
            )
            presence.on_observation(reading)
            if path == "auto":
                e._external_off_detected = True
                e._persist_override_state.side_effect = lambda **kwargs: bind()
                await set_override.__wrapped__(ManualOverride(mode="auto"), request)
            else:
                manager._since = reading.captured_at - timedelta(seconds=1)
                assert (await manager.handle_presence_observation(reading))["changed"]
        else:
            e.arm_host_return_suppression("test")
            await manager.reconcile_home(source="return_home:test", reconciliation_id="test-1")
            saved["activating"] = True
            tasks = BackgroundTasks()
            result = await activate_home_reconciliation("test-1", request, tasks)
            assert result["activated"] and "accent_epoch" not in result and len(tasks.tasks) == 1
            if path == "background":
                bind()
            await tasks()
        assert not e._external_off_detected and not manager.away
        assert set(e._last_applied_per_light) == set(ALL_LIGHT_IDS)
        assert len(adapter.calls) == int(change == "same")
        if adapter is not room.adapter:
            assert not room.adapter.calls
        await e._apply_mode(e.current_mode)
        assert [c[1] for c in adapter.calls] == [ambient_state("working", "evening", 1.0)]
    finally:
        await manager.close()


@pytest.mark.parametrize("new_enrollment", [False, True])
@pytest.mark.parametrize("mode", ["relax", "sleeping", "idle"])
async def test_delegated_decision_cannot_pick_up_a_new_fixture(room, mode, new_enrollment):
    from types import SimpleNamespace

    e = room.engine
    room.now = room.now.replace(hour=2 if mode == "sleeping" else 20)
    e._current_mode = "watching" if mode == "sleeping" else "idle"
    e._broadcast_mode = AsyncMock()
    if new_enrollment:
        e.bind_bedroom_gradient(None, None)
    factors = [{"key": "device", "value": "latitude"}]
    if mode == "idle":
        await e.report_activity("watching", "process", factors)
        assert e._mode_source_key == "process:latitude"
        room.adapter.calls.clear()
        room.now += timedelta(seconds=1)
    else:
        e.set_camera_service(SimpleNamespace(zone="bed", posture="reclined"))

    async def enroll_during_wait(**kwargs):
        await asyncio.sleep(0)
        e.bind_bedroom_gradient(room.binding, room.adapter)

    if mode == "idle":
        e._evaluate_physical_context_relax = enroll_during_wait
        await e.report_activity("idle", "process", factors)
    else:
        # The dwell was committed before awaiting the refractory stamp.
        e._persist_override_state = enroll_during_wait
        if mode == "relax":
            e._zone_posture_reclined_since = room.now - timedelta(minutes=6)
            await e._evaluate_zone_posture_rule(room.now)
        else:
            e._watching_sleep_dwell_since = room.now - timedelta(minutes=91)
            await e._evaluate_watching_sleep_guard(room.now)
    assert e.current_mode == mode
    assert e.bedroom_gradient_binding is room.binding
    assert len(room.adapter.calls) == int(not new_enrollment)


@pytest.mark.parametrize("path", ["league", "transit", "steady"])
@pytest.mark.parametrize("enrolled", [False, True])
async def test_six_lamp_releases_cannot_activate_the_accent(room, path, enrolled):
    from backend.services.lol_champion_service import LoLChampionService

    e = room.engine
    e._broadcast_mode = AsyncMock()
    if not enrolled:
        e.bind_bedroom_gradient(None, None)
    if path == "league":
        e._current_mode = "gaming"
        champ = LoLChampionService(room.hue, e)
        e.register_external_light_owner(champ)
        e.register_on_mode_change(champ.on_mode_change)
        await champ.apply("Ashe")
        assert champ.active_lights() == {"2", "5"}

        async def enroll():
            await asyncio.sleep(0)
            e.bind_bedroom_gradient(room.binding, room.adapter)

        e._persist_override_state = enroll
        assert await e.set_manual_override("working", source="api:test")
        assert not champ.active_lights()
    elif path == "transit":
        assert await e.apply_transit_override({"1": {"on": True, "bri": 80, "ct": 400}}) == {"1"}
        e.bind_bedroom_gradient(room.binding, room.adapter)
        await e.clear_transit_override(["1"])
        assert room.hue._lights["1"]["bri"] == 100
    else:
        e.bind_bedroom_gradient(room.binding, room.adapter)
        await e.reapply_current_mode()
    assert set(e._last_applied_per_light) == set(ALL_LIGHT_IDS)
    assert len(room.adapter.calls) == int(path == "league" and enrolled)
    await e._apply_mode("working")
    assert [c[1] for c in room.adapter.calls] == [ambient_state("working", "evening", 1.0)]


@pytest.mark.parametrize("change", ["unchanged", "other_light", "manual", "rebind", "global", "session"])
async def test_group_off_pins_the_original_gradient_before_inventory(room, change):
    e, b, a = room.engine, room.binding, room.adapter
    authority = e.lighting_transition_boundary.authority
    capture = e.capture_bedroom_gradient_off(b)
    assert capture is not None and capture == authority.issue("websocket_manual", [b.light_id])
    # Inventory awaits after this capture. Only later intent for this lamp
    # or the whole room can supersede the original lighting lease.
    if change == "manual":
        assert (await room.send({"on": True, "bri": 40})).status == "acknowledged"
    elif change == "other_light":
        authority.invalidate(["3"])
    elif change == "global":
        authority.invalidate(None)
    elif change == "rebind":
        e.bind_bedroom_gradient(None, None)
        e.bind_bedroom_gradient(b, a)
    elif change == "session":
        room.valid = False
    seen = []

    async def observe():
        seen.append(lighting_write_validator.get().dispatch_lease)

    a.before_send = observe
    reads, sent = a.reads, len(a.calls)
    result = await e.dispatch_bedroom_gradient_off(
        b, {"on": False, "transitiontime": 3}, context_valid=lambda: room.valid, entry_lease=capture,
    )
    if change in {"unchanged", "other_light"}:
        assert result.status == "acknowledged" and room.manual()
        assert len(seen) == 1 and seen[0] is capture
        assert a.calls == [(b, {"on": False, "transitiontime": 3}, False)]
    else:
        assert result.status == "denied" and not seen
        assert (a.reads, len(a.calls)) == (reads, sent)
        assert room.manual() == (change == "manual")
        if change == "manual":
            assert a.reading["on"] is True and a.reading["bri"] == 40
            new = e.capture_bedroom_gradient_off(b)
            assert new and new != capture
            result = await e.dispatch_bedroom_gradient_off(
                b, {"on": False}, context_valid=lambda: True, entry_lease=new,
            )
            assert result.status == "acknowledged" and a.reading["on"] is False
            assert len(seen) == 1 and seen[0] is new


async def test_group_entry_is_only_for_one_exact_current_enrollment(room):
    e, b, a = room.engine, room.binding, room.adapter
    capture = e.capture_bedroom_gradient_off(b)
    assert capture and not a.reads and not a.calls
    assert e.capture_bedroom_gradient_off(replace(b)) is None
    a.live = False
    assert e.capture_bedroom_gradient_off(b) is None
    a.live = True
    assert (await e.dispatch_bedroom_gradient_off(
        replace(b), {"on": False}, context_valid=lambda: True, entry_lease=capture,
    )).status == "denied"
    e.bind_bedroom_gradient(None, None)
    assert e.capture_bedroom_gradient_off(b) is None
    replacement = replace(b, enrollment_id="replacement")
    other = Adapter(replacement)
    e.bind_bedroom_gradient(replacement, other)
    assert (await e.dispatch_bedroom_gradient_off(
        replacement, {"on": False}, context_valid=lambda: True, entry_lease=capture,
    )).status == "denied"
    assert not a.reads and not other.reads and not a.calls and not other.calls


async def test_only_an_exact_group_off_lease_can_enter_the_existing_dispatcher(room):
    e, b, a = room.engine, room.binding, room.adapter
    authority = e.lighting_transition_boundary.authority
    lease = e.capture_bedroom_gradient_off(b)
    assert lease is not None
    off = {"on": False}
    for invalid in (
        object(), replace(lease, instance=object()), replace(lease, producer="mode"),
        replace(lease, gaming_generation=0), replace(lease, light_generations=((),)),
        authority.issue("websocket_manual", [b.light_id], intent_only=True),
        authority.issue("websocket_manual", None), authority.issue("websocket_manual", []),
        authority.issue("websocket_manual", ["3", b.light_id]), authority.issue("websocket_manual", ["3"]),
    ):
        assert (await e.dispatch_bedroom_gradient_off(
            b, off, context_valid=lambda: True, entry_lease=invalid,
        )).status == "denied"
    for invalid_state in ({"on": True}, {"bri": 5}, {"on": False, "bri": 5}):
        assert (await e.dispatch_bedroom_gradient_off(
            b, invalid_state, context_valid=lambda: True, entry_lease=lease,
        )).status == "denied"
    assert (await e._bedroom_gradient.dispatch(b, off, lambda: True, entry_lease=lease)).status == "denied"
    assert (await dispatch_manual_light(
        e, room.hue, "3", off, context_valid=lambda: True, entry_lease=authority.issue("websocket_manual", ["3"]),
    )).status == "denied"
    assert not a.reads and not a.calls and not room.manual()


@pytest.mark.parametrize("checkpoint", ["preflight", "submit", "ack"])
async def test_early_group_off_still_checks_the_original_lease_through_ack(room, checkpoint):
    e, b, a = room.engine, room.binding, room.adapter
    capture = e.capture_bedroom_gradient_off(b)
    assert capture is not None

    async def revoke():
        e.lighting_transition_boundary.authority.invalidate([b.light_id])

    if checkpoint == "preflight":
        read = a.get_light

        async def superseded(binding):
            result = await read(binding)
            await revoke()
            return result

        a.get_light = superseded
    elif checkpoint == "submit":
        a.before_send = revoke
    else:
        a.after_send = revoke
    result = await e.dispatch_bedroom_gradient_off(
        b, {"on": False}, context_valid=lambda: True, entry_lease=capture,
    )
    assert result.status == ("denied" if checkpoint == "preflight" else "uncertain")
    assert a.reads == 1 and len(a.calls) == int(checkpoint == "ack")
    assert not room.manual()


async def _single_lighting_tick(room):
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch

    from tests.test_automation_engine import _drive_one_tick

    e = room.engine
    session = MagicMock()
    session.__aenter__.return_value.execute = AsyncMock(return_value=SimpleNamespace(fetchone=lambda: None))
    e._check_external_off = AsyncMock(return_value=False)
    e._broadcast_mode = AsyncMock()
    e._broadcast_pipeline = AsyncMock()
    with (
        patch("backend.database.async_session", return_value=session),
        patch("backend.services.automation_engine.datetime", wraps=datetime) as clock,
    ):
        clock.now.return_value = room.now
        await _drive_one_tick(e)
    e._broadcast_pipeline.assert_awaited_once()


async def _sonos_case(room, hour, initial, status, change):
    from types import SimpleNamespace

    room.now = room.now.replace(hour=hour)
    e, b, a = room.engine, room.binding, room.adapter
    e._current_mode = initial
    if initial == "idle":
        e._idle_entered_at = room.now - timedelta(hours=1)
    if change == "enroll":
        e.bind_bedroom_gradient(None, None)
    elif change == "replace":
        b = replace(b, light_id="28", enrollment_id="new")
        a = Adapter(b)
    pending, resume = asyncio.Event(), asyncio.Event()

    async def get_status():
        pending.set()
        await resume.wait()
        return {"state": status}

    e._sonos = SimpleNamespace(get_status=get_status)
    task = asyncio.create_task(_single_lighting_tick(room))
    try:
        await asyncio.wait_for(pending.wait(), 2)
        if change == "relink":
            e.bind_bedroom_gradient(None, None)
        e.bind_bedroom_gradient(b, a)
    finally:
        resume.set()
    await task
    return a, e._override_source, dict(e._last_applied_per_light)


@pytest.mark.parametrize("hour, initial", [(23, "working"), (23, "idle"), (19, "idle")])
@pytest.mark.parametrize("status", ["PAUSED", "PLAYING"])
@pytest.mark.parametrize("change", ["same", "enroll", "replace", "relink"])
async def test_sonos_result_belongs_to_the_original_lighting_tick(room, hour, initial, status, change):
    adapter, source, lights = await _sonos_case(room, hour, initial, status, change)
    assert set(lights) == set(ALL_LIGHT_IDS)
    expected = "late_night_rescue" if hour == 23 else "ambient_relax"
    assert source == (expected if status == "PAUSED" else None)
    assert len(adapter.calls) == int(change == "same")
    if adapter is not room.adapter:
        assert not room.adapter.calls
    if status == "PAUSED" and adapter.calls:
        assert adapter.calls[0][1]["bri"] == (6 if hour == 23 else 22)


@pytest.mark.parametrize("change", ["same", "enroll", "relink"])
@pytest.mark.parametrize("path, expected", [
    ("couch", "physical_context_relax"), ("release_couch", None), ("release_ambient", None),
    ("timeout", None), ("predictor", "behavioral_predictor"), ("zone", None),
    ("sleep", None),
])
async def test_tick_persistence_cannot_renew_a_later_delegated_enrollment(room, path, expected, change):
    from types import SimpleNamespace
    from unittest.mock import patch

    from backend.services.presence_fusion import PresenceFusion, PresenceReading

    e = room.engine
    room.now = room.now.replace(hour=2 if path == "sleep" else 20)
    e._current_mode = "idle"
    e._idle_entered_at = None
    if path in {"couch", "release_couch"}:
        e.set_camera_service(SimpleNamespace(
            enabled=True, healthy=True, last_detection_at=room.now, zone="couch", posture=None,
        ))
        presence = PresenceFusion(clock=e._overrides._clock)
        e._presence_fusion = presence
        e.lighting_transition_boundary.authority.bind_source_gate(presence.physical_source_acceptance_gate)
        presence.on_observation(PresenceReading(
            "latitude", room.now.astimezone(timezone.utc), face_present=path == "couch",
            face_confidence=.99, zone="couch" if path == "couch" else None, detection_source="face",
        ))
    if path in {"release_couch", "release_ambient", "timeout"}:
        e._manual_override = True
        e._override_mode = "relax"
        e._override_source = "physical_context_relax" if path == "release_couch" else "ambient_relax"
        e._override_time = room.now - timedelta(hours=5 if path == "timeout" else 1)
        e._current_mode = "working"
        if path == "release_couch":
            e._physical_context_presence_lost_at = room.now - timedelta(minutes=5)
        elif path == "release_ambient":
            e._last_process_working_at = room.now
    if path == "predictor":
        e._behavioral_predictor = SimpleNamespace(predict=AsyncMock(return_value={
            "predicted_mode": "relax", "confidence": .99, "shadow": False,
        }))
    if path in {"zone", "sleep"}:
        e.set_camera_service(SimpleNamespace(zone="bed", posture="reclined"))
        if path == "zone":
            e._zone_posture_reclined_since = room.now - timedelta(minutes=6)
        else:
            e._current_mode = "watching"
            e._watching_sleep_dwell_since = room.now - timedelta(minutes=91)

    if change == "enroll":
        e.bind_bedroom_gradient(None, None)
    called = False

    async def persist(*args, **kwargs):
        nonlocal called
        if not called:
            called = True
            if change == "relink":
                e.bind_bedroom_gradient(None, None)
            e.bind_bedroom_gradient(room.binding, room.adapter)

    if path == "timeout":
        e._dnd._enabled = True
        e._dnd._expiry = room.now - timedelta(seconds=1)
        e._dnd._persist = persist
    else:
        e._manual_light_overrides["1"] = room.now - timedelta(hours=5)
        e._persist_override_state = persist
    with patch("backend.services.ml.feature_builder.latest_audio_class", AsyncMock(return_value=None)):
        await _single_lighting_tick(room)
    assert called
    assert e._override_source == expected
    if path in {"zone", "sleep"}:
        # Old bedroom observations cannot delegate any lighting or mode change.
        assert e.current_mode == ("idle" if path == "zone" else "watching")
        assert e._last_bed_reclined_during_watching_at is None
    else:
        assert e.current_mode == ("working" if expected is None else "relax")
    # Ordinary mode reconciliation stays bound to its original enrollment.
    assert set(e._last_applied_per_light) == set(ALL_LIGHT_IDS)
    assert bool(room.adapter.calls) == (change == "same")
    # An independent decision on the same task after this tick is still eligible.
    if change != "same":
        assert await e.set_manual_override("working", source="api:test")
        assert room.adapter.calls[-1][1]["on"] is True


async def test_independent_owner_inside_tick_uses_its_own_admission(room):
    from types import SimpleNamespace

    e = room.engine
    e.bind_bedroom_gradient(None, None)
    room.now = room.now.replace(hour=23)

    async def get_status():
        e.bind_bedroom_gradient(room.binding, room.adapter)
        # Child tasks inherit ContextVars. A separate owner action may use
        # the new fixture even though this older periodic decision cannot.
        assert await asyncio.create_task(e.set_manual_override("working", source="api:test"))
        return {"state": "PLAYING"}

    e._sonos = SimpleNamespace(get_status=get_status)
    await _single_lighting_tick(room)
    assert e.override_source == "api:test"
    assert [c[1] for c in room.adapter.calls] == [ambient_state("working", "late_night", 1.0)]


async def _latitude_camera_poll(room, fusion, manager):
    from unittest.mock import patch

    from backend.services import camera_service

    # Run the real fanout with a synthetic detector result and no capture.
    camera = camera_service.CameraService(ws_manager=AsyncMock(), automation_engine=room.engine)
    camera._enabled = True
    camera._was_absent = True
    camera._cap = object()
    camera._last_zone = "desk"
    camera._last_zone_at = room.now.astimezone(timezone.utc)
    camera.register_observation_callback(fusion.on_observation)
    camera.register_occupancy_observation_callback(manager.handle_presence_observation)
    camera._process_frame = lambda: {
        "status": "present", "source": "face", "zone": "desk", "confidence": .99, "ambient_lux": 4,
    }
    camera._open_capture_async = AsyncMock(side_effect=AssertionError("unexpected camera open"))
    with (
        patch.object(camera_service, "datetime", wraps=datetime) as clock,
        patch.object(camera_service, "asyncio", wraps=asyncio) as loop,
    ):
        clock.now.return_value = room.now.astimezone(timezone.utc)
        loop.sleep = AsyncMock(side_effect=[None, asyncio.CancelledError])
        loop.CancelledError = asyncio.CancelledError
        loop.TimeoutError = asyncio.TimeoutError
        loop.wait_for = asyncio.wait_for
        loop.get_event_loop.return_value.run_in_executor = AsyncMock(return_value=camera._process_frame())
        await camera.poll_loop()
        camera._open_capture_async.assert_not_called()


@pytest.mark.usefixtures("evening_schedule")
@pytest.mark.parametrize("source", ["desktop", "latitude"])
@pytest.mark.parametrize("hard", [False, True], ids=["external", "away"])
@pytest.mark.parametrize("change", ["same", "enroll", "relink"])
async def test_camera_return_obeys_the_original_enrollment(room, monkeypatch, source, hard, change):
    from types import SimpleNamespace

    from backend.api.routes.camera import PresenceObservation, post_observation
    from backend.services.presence_fusion import PresenceFusion, PresenceReading

    e = room.engine
    e._current_mode = "idle"
    e._broadcast_mode = AsyncMock()
    if change == "enroll":
        e.bind_bedroom_gradient(None, None)
    manager = departure(room)
    manager._notify = AsyncMock()
    fusion = PresenceFusion(clock=e._overrides._clock)
    manager._presence_getter = lambda: fusion
    e._presence_fusion = fusion
    e.lighting_transition_boundary.authority.bind_source_gate(fusion.physical_source_acceptance_gate)
    captured = room.now.astimezone(timezone.utc)
    monkeypatch.setattr("backend.api._guards.datetime", SimpleNamespace(now=lambda tz: captured))
    try:
        if hard:
            await manager.handle_event("leave", "test")
            manager._since = captured - timedelta(seconds=3)
        else:
            ids = list(ALL_LIGHT_IDS)
            if change != "enroll":
                ids.append(room.binding.light_id)
            room.hue.get_power_lights = AsyncMock(return_value=[
                {"light_id": lid, "reachable": True, "on": False} for lid in ids
            ])
            assert await e._check_external_off()
        room.adapter.calls.clear()
        fusion.on_observation(PresenceReading(source, captured - timedelta(seconds=2), face_present=False))
        e._manual_override = True
        e._override_mode = "relax"
        e._override_source = "physical_context_relax"
        e._override_time = room.now - timedelta(minutes=3)
        entered, resume = asyncio.Event(), asyncio.Event()

        async def persist(*args, **kwargs):
            entered.set()
            await resume.wait()

        e._persist_override_state = persist
        if source == "desktop":
            request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
                presence=fusion, automation=e, away_manager=manager,
            )))
            observe = post_observation(PresenceObservation(
                captured_at=captured, face_present=True, face_confidence=.99, detection_source="face", zone="desk",
            ), request)
        else:
            e.report_activity = AsyncMock(wraps=e.report_activity)
            observe = _latitude_camera_poll(room, fusion, manager)
        task = asyncio.create_task(observe)
        try:
            await asyncio.wait_for(entered.wait(), 2)
            if change == "relink":
                e.bind_bedroom_gradient(None, None)
            e.bind_bedroom_gradient(room.binding, room.adapter)
        finally:
            resume.set()
            await task
        if source == "latitude":
            e.report_activity.assert_awaited_once()
        assert not manager.away and not e._external_off_detected
        assert e.current_mode == "idle" and set(e._last_applied_per_light) == set(ALL_LIGHT_IDS)
        assert len(room.adapter.calls) == int(change == "same")
        await e._apply_mode("idle")
        assert [c[1] for c in room.adapter.calls] == [ambient_state("idle", "evening", 1.0)]
    finally:
        await manager.close()


@pytest.mark.parametrize("held", [False, True])
async def test_confirmed_dark_return_does_not_deduplicate_an_old_working_on(room, held):
    from backend.services.presence_fusion import PresenceFusion, PresenceReading

    e, h, a = room.engine, room.hue, room.adapter
    fusion = PresenceFusion(clock=e._overrides._clock)
    manager = departure(room)
    manager._presence_getter = lambda: fusion
    e._presence_fusion = fusion
    e.lighting_transition_boundary.authority.bind_source_gate(fusion.physical_source_acceptance_gate)
    try:
        await room.apply("working")
        assert a.calls[-1][1] == ambient_state("working", "evening", 1.0)
        if held:
            assert (await room.send({"on": False})).status == "acknowledged"
        hold = e._bedroom_gradient.hold
        for lamp in h._lights.values():
            lamp["on"] = False
        a.reading["on"] = False
        h.get_power_lights = AsyncMock(return_value=[*h._lights.values(), a.reading.copy()])
        a.calls.clear()
        assert await e._check_external_off()
        assert not a.calls and not any(lamp["on"] for lamp in h._lights.values())
        assert e._bedroom_gradient.hold is hold
        captured = room.now.astimezone(timezone.utc)
        fusion.on_observation(PresenceReading("desktop", captured - timedelta(seconds=2), face_present=False))
        reading = PresenceReading(
            "desktop", captured, face_present=True, face_confidence=.99, zone="desk", detection_source="face",
        )
        fusion.on_observation(reading)
        result = await manager.handle_presence_observation(reading)
        assert result["output_reapplied"] and not e._external_off_detected and e.current_mode == "working"
        assert e._bedroom_gradient.hold is hold
        await e._apply_mode("working")
        assert room.manual() is held and a.reading["on"] is not held
        assert set(e._last_applied_per_light) == set(ALL_LIGHT_IDS)
        expected = [] if held else [ambient_state("working", "evening", 1.0)]
        assert [command for _, command, _ in a.calls] == expected
    finally:
        await manager.close()


@pytest.mark.parametrize("variant", [
    "missing", "unreachable", "partial", "unknown", "duplicate", "lit", "new_receipt", "relink",
])
async def test_dark_observation_forgets_only_the_exact_contradicted_accent_target(room, variant):
    e, h, a = room.engine, room.hue, room.adapter
    await room.apply("working")
    fixture = e._bedroom_gradient.fixture
    original = fixture.last_command
    assert original["on"] is True
    current = original.copy() if variant == "new_receipt" else original

    async def read():
        rows = [dict(lamp, on=False) for lamp in h._lights.values()]
        if variant == "missing":
            return rows
        if variant == "partial":
            rows.pop()
        elif variant == "duplicate":
            rows[1] = rows[0].copy()
        elif variant == "new_receipt":
            # A newer ACK may have identical values but a different receipt.
            fixture.last_command = current
        elif variant == "relink":
            e.bind_bedroom_gradient(None, None)
            e.bind_bedroom_gradient(room.binding, a)
        rows.append(dict(
            a.reading, reachable=variant != "unreachable", on=None if variant == "unknown" else variant == "lit",
        ))
        return rows

    h.get_power_lights = read
    a.calls.clear()
    await e._check_external_off()
    assert fixture.last_command is current and not a.calls and not room.manual()


async def _sleep_room(room, initial, held, source, change="none", timing="submit"):
    from unittest.mock import patch

    e, a = room.engine, room.adapter
    e._broadcast_mode = AsyncMock()
    e._dnd._persist = AsyncMock()
    e._dnd._broadcast = AsyncMock()
    await room.apply("working")
    if held:
        assert (await room.send({"on": True, "bri": 45})).status == "acknowledged"
    assert a.reading["on"] is True
    a.calls.clear()
    if initial == "dnd":
        await e.enable_dnd(5)
    elif initial == "disabled":
        e.enabled = False

    async def invalidate():
        if change == "disabled_aba":
            e.enabled = not e.enabled
            e.enabled = not e.enabled
        elif change == "dnd":
            await e.enable_dnd(10)
        elif change == "travel":
            e.arm_away_suppression("travel")
        elif change == "newer":
            e._override_mode = "working"
        elif change == "scene":
            e._active_scene_override_key = ("sleeping", "evening", "scene", "bridge")
        elif change == "manual":
            e._bedroom_gradient.fixture.mark_manual()
        elif change == "relink":
            e.bind_bedroom_gradient(None, None)
            e.bind_bedroom_gradient(room.binding, a)

    check = AsyncMock(side_effect=invalidate)
    if change != "none":
        if timing == "persistence":
            e._persist_override_state = check
        elif timing == "receipt":
            a.after_send = check
        else:
            a.before_send = check
    # Run the existing six-lamp sleep fade to completion without a real delay.
    real_sleep = asyncio.sleep

    async def fast_wait(_):
        await real_sleep(0)

    with patch("backend.services.automation_engine.asyncio.sleep", fast_wait):
        await e.set_manual_override("sleeping", source=source)
        if e._sleep_fade_task is not None:
            await e._sleep_fade_task
    if change != "none":
        check.assert_awaited_once()


@pytest.mark.parametrize("initial", ["dnd", "disabled", "none"])
@pytest.mark.parametrize("held", [False, True])
@pytest.mark.parametrize("source", ["api:test", "watching_sleep_guard"])
async def test_explicit_sleep_matches_the_six_without_extending_lock_permission(room, initial, held, source):
    await _sleep_room(room, initial, held, source)
    explicit = source == "api:test"
    off = explicit or (initial == "none" and not held)
    assert room.manual() == (held and not explicit)
    assert [c[1] for c in room.adapter.calls] == ([{"on": False, "transitiontime": 50}] if off else [])
    assert room.adapter.reading["on"] is not off
    if explicit:
        assert room.engine.current_mode == "sleeping"
        assert not any(light["on"] for light in room.hue._lights.values())
        if initial != "none":
            # The next ordinary composition has no permission from this action.
            room.adapter.calls.clear()
            room.engine._bedroom_gradient.fixture.last_command = None
            await room.engine._apply_mode("sleeping")
            assert not room.adapter.calls


@pytest.mark.parametrize("timing", ["persistence", "submit", "receipt"])
@pytest.mark.parametrize("initial", ["dnd", "disabled", "none"])
@pytest.mark.parametrize("change", ["disabled_aba", "dnd", "travel", "newer", "scene", "manual", "relink"])
async def test_later_owner_or_lock_still_revokes_explicit_sleep(room, timing, initial, change):
    await _sleep_room(room, initial, False, "api:test", change, timing)
    # A command already submitted may finish, but a stale reply cannot
    # establish a deduplication target or take over a manual receipt.
    assert len(room.adapter.calls) == int(timing == "receipt")
    if timing == "receipt":
        assert room.engine._bedroom_gradient.fixture.last_command is None
    assert room.manual() == (change == "manual")
