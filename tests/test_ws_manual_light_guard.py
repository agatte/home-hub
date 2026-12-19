"""Offline, boundary-level regression tests for the WebSocket Hue writer.

No real network, bridge, host or app lifespan is used. The fixture loads the
actual engine lease validator method from source to exercise its real owner
precedence without starting the complete automation runtime.
"""
from __future__ import annotations

import ast
import asyncio
import logging
from pathlib import Path
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

import pytest

from backend.services.lighting_transition_boundary import (
    LightingTransitionBoundary, lighting_write_validator,
)
from backend.services.ws_manual_light_guard import dispatch_manual_light


def real_validator():
    path = Path(__file__).resolve().parents[1] / "backend/services/automation_engine.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "AutomationEngine")
    method = next(n for n in node.body if isinstance(n, ast.FunctionDef) and n.name == "validate_lighting_lease")
    module = ast.Module(
        body=[
            ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0),
            method,
        ],
        type_ignores=[],
    )
    namespace = {"ALL_LIGHT_IDS": tuple(str(i) for i in range(1, 7)), "logger": logging.getLogger(__name__)}
    exec(compile(ast.fix_missing_locations(module), str(path), "exec"), namespace)
    return namespace["validate_lighting_lease"]


class Engine:
    validate_lighting_lease = real_validator()

    def __init__(self):
        self._transition_boundary = LightingTransitionBoundary(None)
        self.house_state = "home"
        self.current_mode = "relaxing"
        self._enabled = True
        self._external_off_detected = False
        self._away_hold = False
        self._host_return_hold = False
        self._dnd_active = False
        self._gaming_scene_transition_pending = False
        self._active_scene_override_key = None
        self._gaming_scene_override = None
        self._effect_manager = SimpleNamespace(authority_known=True)
        self._transit_light_overrides = set()
        self.manual_light_overrides = set()
        self._screen_sync = None
        self._active_effect_name = None
        self._active_effect_lights = set()
        self._external = set()
        self._custom_protected = set()
        self._legacy_owners = []
        self._applicator = SimpleNamespace(external_owned_light_ids=lambda: set(self._external))
        self.stamps = []
        self.persists = 0
        self._last_applied_per_light = {"2": {"on": True, "bri": 80}}
        self.leased_records = []
        self.ambiguous_forgets = []
        self.persist_error = False
        self.persist_wait = None
        self.persist_hook = None

    @property
    def lighting_transition_boundary(self):
        return self._transition_boundary

    def _active_external_light_owners(self):
        return self._legacy_owners

    def is_dnd_active(self):
        return self._dnd_active

    def _protected_light_ids(self, *, include_manual=True, include_screen_sync=True):
        return (
            self._custom_protected
            | (self.manual_light_overrides if include_manual else set())
            | self._transit_light_overrides
            | self._external
            | (self._screen_sync.fresh_owned_light_ids() if include_screen_sync and self._screen_sync is not None else set())
        )

    def manual_relight_power_known(self):
        return True

    async def recheck_manual_relight_power(self):
        return True

    def mark_light_manual(self, lid, state, *, acknowledged_owner_manual=False):
        assert self._transition_boundary.held_by_current_task
        self.stamps.append((lid, dict(state)))
        self.manual_light_overrides.add(lid)
        self._transition_boundary.authority.invalidate([lid], acknowledged_owner_manual=acknowledged_owner_manual)

    def record_leased_light_write(
        self, light_id, state, *, supersede_screen_sync=True, acknowledged_owner_manual=False,
    ):
        assert self._transition_boundary.held_by_current_task
        if supersede_screen_sync and self._screen_sync is not None:
            self._screen_sync.supersede_light(light_id)
        self.leased_records.append((light_id, dict(state)))
        self._last_applied_per_light.pop(light_id, None)
        self._transition_boundary.authority.invalidate(
            [light_id], acknowledged_owner_manual=acknowledged_owner_manual,
        )

    def forget_ambiguous_light_write(self, light_ids, *, preserve_screen_sync=False):
        assert self._transition_boundary.held_by_current_task
        assert preserve_screen_sync is True
        self.ambiguous_forgets.extend(str(lid) for lid in light_ids)
        for lid in light_ids:
            self._last_applied_per_light.pop(str(lid), None)

    async def persist_manual_light_ownership(self, *, raise_on_error):
        assert raise_on_error is True
        assert self._transition_boundary.held_by_current_task
        self.persists += 1
        if self.persist_wait is not None:
            await self.persist_wait.wait()
        if self.persist_hook is not None:
            await self.persist_hook()
        if self.persist_error:
            raise RuntimeError("fake persistence unavailable")


class Hue:
    """Fake final Hue path: delegated context, commit-time policy and lease fence."""

    def __init__(self, engine):
        self._transition_boundary = engine.lighting_transition_boundary
        self.connected = True
        self.fixture = {"light_id": "2", "reachable": True, "name": "Bedroom left", "bri": 80}
        self.get_hook = None
        self.send_hook = None
        self.after_write_hook = None
        self.ack = True
        self.calls = []
        self.read_count = 0

    async def get_light(self, lid):
        self.read_count += 1
        if self.get_hook:
            await self.get_hook()
        return self.fixture

    async def set_light(self, lid, state):
        if self.send_hook:
            await self.send_hook()
        boundary = self._transition_boundary
        validator = lighting_write_validator.get()
        allowed, snapshot = boundary.validate_dispatch(validator)
        if not allowed or not boundary.dispatch_snapshot_valid(snapshot):
            return False
        self.calls.append((lid, dict(state)))
        if self.after_write_hook is not None:
            await self.after_write_hook()
        return self.ack


class Sync:
    def __init__(self):
        self.owned = {"2", "5"}
        self.rust = set()
        self.superseded = []

    def fresh_owned_light_ids(self):
        return set(self.owned)

    def rust_owned_light_ids(self):
        return set(self.rust)

    def supersede_light(self, light_id):
        self.superseded.append(light_id)
        self.owned.discard(light_id)


class OwnerTakeoverTests(unittest.IsolatedAsyncioTestCase):
    async def test_soft_external_off_keeps_stronger_holds(self):
        sync = Sync()
        sync.rust.add("2")
        for key, value in [
            ("_away_hold", True), ("_host_return_hold", True),
            ("current_mode", "sleeping"), ("house_state", "unknown"),
            ("_dnd_active", True), ("_enabled", False),
            ("_active_scene_override_key", "scene"),
            ("_gaming_scene_override", {"name": "scene"}),
            ("_gaming_scene_transition_pending", True),
            ("_active_effect_name", "effect"),
            ("_effect_manager", SimpleNamespace(authority_known=False)),
            ("_transit_light_overrides", {"2"}), ("_screen_sync", sync),
            ("_custom_protected", {"2"}), ("_external", {"2"}),
        ]:
            with self.subTest(key=key):
                engine = Engine()
                hue = Hue(engine)
                engine._external_off_detected = True
                setattr(engine, key, value)
                result = await dispatch_manual_light(
                    engine, hue, "2", {"on": True}, owner_takeover=True,
                    context_valid=lambda: True, allow_owner_manual_external_off=True,
                )
                self.assertEqual(result.status, "denied")
                self.assertTrue(engine._external_off_detected)
                self.assertEqual(hue.read_count, 0)
                self.assertEqual(hue.calls, [])
                self.assertEqual(engine.stamps, [])

    async def test_soft_external_off_requires_explicit_policy_and_live_context(self):
        engine = Engine()
        engine._external_off_detected = True
        engine.house_state = "winding_down"
        engine._screen_sync = Sync()
        hue = Hue(engine)
        for policy in [
            {"owner_takeover": True, "context_valid": lambda: True},
            {"owner_takeover": True, "allow_owner_manual_external_off": True},
            {"context_valid": lambda: True, "allow_owner_manual_external_off": True},
            {"owner_takeover": True, "context_valid": lambda: False,
             "allow_owner_manual_external_off": True},
        ]:
            result = await dispatch_manual_light(engine, hue, "2", {"bri": 100}, **policy)
            self.assertEqual(result.status, "denied")
        result = await dispatch_manual_light(
            engine, hue, "2", {"bri": 100}, owner_takeover=True,
            context_valid=lambda: True, allow_owner_manual_external_off=True,
        )
        self.assertEqual(result.status, "acknowledged")
        self.assertEqual(hue.calls, [("2", {"bri": 100})])
        self.assertEqual(engine._screen_sync.superseded, ["2"])
        self.assertEqual(engine._screen_sync.owned, {"5"})
        self.assertTrue(engine._external_off_detected)

    async def test_soft_external_off_requires_exact_manual_lease(self):
        engine = Engine()
        engine._external_off_detected = True
        boundary = engine.lighting_transition_boundary
        async with boundary.serialized():
            for producer, targets, intent_only in [
                ("try_it", None, False), ("screen_sync", ["2"], False),
                ("websocket_manual", None, False),
                ("websocket_manual", ["2", "5"], False),
                ("websocket_manual", ["5"], False),
                ("websocket_manual", ["2"], True),
                ("websocket_manual_ack", ["5"], False),
            ]:
                lease = boundary.authority.issue(producer, targets, intent_only=intent_only)
                self.assertFalse(engine.validate_lighting_lease(
                    lease, allow_manual=True, manual_screen_sync_takeover=True,
                    owner_manual_external_off_target="2",
                ))
            manual = boundary.authority.issue("websocket_manual", ["2"])
            self.assertFalse(engine.validate_lighting_lease(manual, allow_manual=True))
            trial = boundary.authority.issue("try_it", None)
            self.assertFalse(engine.validate_lighting_lease(trial, allow_manual=True, allow_scene=True))

    async def test_soft_external_off_revalidates_lease_across_bridge_and_persistence(self):
        for point in ("get_hook", "send_hook", "after_write_hook", "persist_hook"):
            with self.subTest(point=point):
                engine = Engine()
                engine._external_off_detected = True
                hue = Hue(engine)

                async def supersede():
                    engine.lighting_transition_boundary.authority.invalidate(["2"])

                setattr(engine if point == "persist_hook" else hue, point, supersede)
                result = await dispatch_manual_light(
                    engine, hue, "2", {"on": True}, owner_takeover=True,
                    context_valid=lambda: True, allow_owner_manual_external_off=True,
                )
                write = [("2", {"on": True})]
                self.assertEqual(result.status, "denied" if point == "get_hook" else "uncertain")
                self.assertEqual(hue.calls, write if point in {"after_write_hook", "persist_hook"} else [])
                self.assertEqual(engine.stamps, write if point == "persist_hook" else [])
                self.assertTrue(engine._external_off_detected)

    async def test_fresh_sync_per_fixture_and_overlap(self):
        for light_id in ("2", "5"):
            engine = Engine()
            engine._screen_sync = Sync()
            hue = Hue(engine)
            hue.fixture["light_id"] = light_id
            result = await dispatch_manual_light(engine, hue, light_id, {"bri": 100}, owner_takeover=True)
            self.assertEqual(result.status, "acknowledged")
            self.assertEqual(engine._screen_sync.superseded, [light_id])
            self.assertEqual(engine._screen_sync.owned, {"2", "5"} - {light_id})
            boundary = engine.lighting_transition_boundary
            lease = boundary.authority.issue("sync", [light_id])
            async with boundary.serialized():
                self.assertFalse(engine.validate_lighting_lease(lease, allow_screen_sync=True))
                engine.manual_light_overrides.clear()
                self.assertTrue(engine.validate_lighting_lease(lease, allow_screen_sync=True))

        for attribute in ("_custom_protected", "_external", "_transit_light_overrides"):
            engine = Engine()
            engine._screen_sync = Sync()
            setattr(engine, attribute, {"2"})
            hue = Hue(engine)
            result = await dispatch_manual_light(engine, hue, "2", {"bri": 100}, owner_takeover=True)
            self.assertEqual(result.status, "denied")
            self.assertEqual(hue.calls, [])

    async def test_failure_and_superseded_inflight_do_not_transfer_sync(self):
        for failure in ("ack", "race"):
            engine = Engine()
            engine._screen_sync = Sync()
            hue = Hue(engine)
            if failure == "ack":
                hue.ack = False
            else:
                async def supersede():
                    engine.lighting_transition_boundary.authority.invalidate(["2"])
                hue.after_write_hook = supersede
            result = await dispatch_manual_light(engine, hue, "2", {"bri": 100}, owner_takeover=True)
            self.assertEqual(result.status, "uncertain")
            self.assertEqual(engine._screen_sync.superseded, [])
            self.assertEqual(engine.stamps, [])

    async def test_rust_and_non_owner_are_denied(self):
        engine = Engine()
        engine._screen_sync = Sync()
        hue = Hue(engine)
        self.assertEqual((await dispatch_manual_light(engine, hue, "2", {"bri": 100})).status, "denied")
        engine._screen_sync.rust.add("2")
        self.assertEqual((await dispatch_manual_light(engine, hue, "2", {"bri": 100}, owner_takeover=True)).status, "denied")

    async def test_queued_intent_and_persistence_failure(self):
        engine = Engine()
        engine._screen_sync = Sync()
        hue = Hue(engine)
        boundary = engine.lighting_transition_boundary
        async with boundary.serialized():
            task = asyncio.create_task(dispatch_manual_light(engine, hue, "2", {"bri": 100}, owner_takeover=True))
            await asyncio.sleep(0)
            boundary.authority.invalidate(["2"])
        self.assertEqual((await task).status, "denied")
        self.assertEqual(hue.calls, [])
        self.assertEqual(engine._screen_sync.superseded, [])

        engine.persist_error = True
        result = await dispatch_manual_light(engine, hue, "2", {"bri": 100}, owner_takeover=True)
        self.assertEqual(result.status, "uncertain")
        self.assertEqual(engine._screen_sync.superseded, ["2"])
        self.assertEqual(engine.manual_light_overrides, {"2"})
        self.assertEqual(len(hue.calls), 1)


class RealHueWorkerSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_revocation_between_worker_preflight_and_acceptance(self):
        from unittest.mock import AsyncMock
        from backend.services.hue_service import HueService
        engine = Engine()
        engine._external_off_detected = True
        engine._screen_sync = Sync()
        boundary = engine.lighting_transition_boundary
        hue = HueService("offline.invalid", "offline")
        hue._connected = True
        hue.set_transition_boundary(boundary)
        hue.get_light = AsyncMock(return_value={"light_id": "2", "reachable": True})
        calls = []
        hue._bridge = SimpleNamespace(set_light=lambda *args: calls.append(args))
        valid = True
        validations = 0
        original = boundary.validate_dispatch
        def validate(validator):
            nonlocal valid, validations
            result = original(validator)
            validations += 1
            if validations == 2:
                # The real worker has passed raw preflight. Revoke on-loop
                # after the second policy evaluation, before accept_command.
                valid = False
            return result
        boundary.validate_dispatch = validate
        result = await dispatch_manual_light(engine, hue, "2", {"bri": 100},
            owner_takeover=True, context_valid=lambda: valid, allow_owner_manual_external_off=True)
        self.assertEqual(validations, 2)
        self.assertEqual(result.status, "uncertain")
        self.assertEqual(calls, [])
        self.assertEqual(engine.stamps, [])
        self.assertEqual(engine._screen_sync.owned, {"2", "5"})

    async def test_committed_before_revocation_can_finish_but_not_claim_hold(self):
        from threading import Event
        from unittest.mock import AsyncMock
        from backend.services.hue_service import HueService
        engine = Engine()
        engine._external_off_detected = True
        engine._screen_sync = Sync()
        boundary = engine.lighting_transition_boundary
        hue = HueService("offline.invalid", "offline")
        hue._connected = True
        hue.set_transition_boundary(boundary)
        hue.get_light = AsyncMock(return_value={"light_id": "2", "reachable": True})
        loop = asyncio.get_running_loop()
        entered, release = asyncio.Event(), Event()
        calls = []
        def bridge(lid, command):
            calls.append((lid, command))
            loop.call_soon_threadsafe(entered.set)
            if not release.wait(3):
                raise RuntimeError("fixture release timeout")
            return [[{"success": {f"/lights/{lid}/state/{key}": value}} for key, value in command.items()]]
        hue._bridge = SimpleNamespace(set_light=bridge)
        valid = True
        task = asyncio.create_task(dispatch_manual_light(engine, hue, "2", {"bri": 100},
            owner_takeover=True, context_valid=lambda: valid, allow_owner_manual_external_off=True))
        try:
            await asyncio.wait_for(entered.wait(), 2)
            valid = False
        finally:
            release.set()
            result = await task
        self.assertEqual(result.status, "uncertain")
        self.assertEqual(calls, [(2, {"bri": 100})])
        self.assertEqual(engine.stamps, [])
        self.assertEqual(engine._screen_sync.owned, {"2", "5"})
        again = await dispatch_manual_light(engine, hue, "2", {"bri": 101},
            owner_takeover=True, context_valid=lambda: valid, allow_owner_manual_external_off=True)
        self.assertEqual(again.status, "denied")
        self.assertEqual(len(calls), 1)


@pytest.fixture
def soft_latched_bridge(monkeypatch):
    from copy import deepcopy

    from backend.services.automation_engine import AutomationEngine
    from backend.services.hue_service import HueService

    hue = HueService("offline.invalid", "offline")
    hue._connected = True
    engine = AutomationEngine(hue, None, None)
    engine._effect_manager._tracker_known = True
    engine._external_off_detected = True
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    monkeypatch.setattr(engine, "persist_manual_light_ownership", AsyncMock())
    inventory = {str(i): {"state": {"reachable": True, "on": False}} for i in range(1, 7)}
    calls = []

    def set_light(lid, command):
        calls.append((lid, command))
        inventory[str(lid)]["state"].update(command)
        return [[{"success": {f"/lights/{lid}/state/{key}": value}} for key, value in command.items()]]

    hue._bridge = SimpleNamespace(get_api=lambda: {"lights": deepcopy(inventory)}, set_light=set_light)
    return engine, hue, inventory, calls


async def send_owner_power(engine, hue, lid, on, context_valid=lambda: True):
    return await dispatch_manual_light(
        engine, hue, lid, {"on": on}, owner_takeover=True,
        context_valid=context_valid, allow_owner_manual_external_off=True,
    )


def hold_native_ack(hue, match):
    loop = asyncio.get_running_loop()
    entered, release = asyncio.Event(), Event()
    native = hue._bridge.set_light

    def set_light(lid, command):
        if match(command):
            loop.call_soon_threadsafe(entered.set)
            if not release.wait(3):
                raise RuntimeError("fixture release timeout")
        return native(lid, command)

    hue._bridge.set_light = set_light
    return entered, release


def delay_next_inventory_delivery(hue, monkeypatch):
    captured, deliver = asyncio.Event(), asyncio.Event()
    safe_call = hue._safe_call

    async def delay_once(fn, *args, **kwargs):
        monkeypatch.setattr(hue, "_safe_call", safe_call)
        result = await safe_call(fn, *args, **kwargs)
        captured.set()
        await deliver.wait()
        return result

    monkeypatch.setattr(hue, "_safe_call", delay_once)
    return captured, deliver


@pytest.mark.asyncio
@pytest.mark.parametrize("valid_off", [True, False])
async def test_queued_off_supersedes_only_the_earlier_same_fixture_on(soft_latched_bridge, valid_off):
    engine, hue, inventory, calls = soft_latched_bridge
    async with engine.lighting_transition_boundary.serialized():
        earlier = asyncio.create_task(send_owner_power(engine, hue, "2", True))
        other = asyncio.create_task(send_owner_power(engine, hue, "5", True))
        await asyncio.sleep(0)
        latest = asyncio.create_task(send_owner_power(engine, hue, "2", False, lambda: valid_off))
        await asyncio.sleep(0)

    assert (await earlier).status == ("denied" if valid_off else "acknowledged")
    assert (await other).status == "acknowledged"
    assert (await latest).status == ("acknowledged" if valid_off else "denied")
    assert inventory["2"]["state"]["on"] is not valid_off
    assert inventory["5"]["state"]["on"] is True
    assert sorted(calls) == [(2, {"on": not valid_off}), (5, {"on": True})]
    assert engine._external_off_detected


@pytest.mark.asyncio
async def test_off_revokes_on_at_native_worker_preflight(soft_latched_bridge, monkeypatch):
    engine, hue, inventory, calls = soft_latched_bridge
    boundary = engine.lighting_transition_boundary
    loop = asyncio.get_running_loop()
    entered, release = asyncio.Event(), Event()
    preflight = boundary.dispatch_snapshot_valid

    def check_snapshot(snapshot):
        loop.call_soon_threadsafe(entered.set)
        if not release.wait(3):
            raise RuntimeError("fixture release timeout")
        return preflight(snapshot)

    monkeypatch.setattr(boundary, "dispatch_snapshot_valid", check_snapshot)
    earlier = asyncio.create_task(send_owner_power(engine, hue, "2", True))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        latest = asyncio.create_task(send_owner_power(engine, hue, "2", False))
        await asyncio.sleep(0)
    finally:
        release.set()
        earlier_result = await earlier

    assert earlier_result.status == "uncertain"
    assert (await latest).status == "acknowledged"
    assert calls == [(2, {"on": False})]
    assert inventory["2"]["state"]["on"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("first_command", [{"on": True}, {"ct": 315}])
@pytest.mark.parametrize("interruption", [None, "revoked_off", "stronger_owner"])
async def test_off_queued_during_native_ack_keeps_all_other_fences(
    soft_latched_bridge, interruption, first_command,
):
    from backend.services.screen_sync import ScreenSyncService

    engine, hue, inventory, calls = soft_latched_bridge
    boundary = engine.lighting_transition_boundary
    sync = engine._screen_sync = ScreenSyncService(hue, target_light_ids=["2", "5"], transition_boundary=boundary)
    assert sync._record_source_write("desktop", "2")
    assert sync._record_source_write("desktop", "5")
    if "ct" in first_command:
        inventory["2"]["state"]["on"] = True
    entered, release = hold_native_ack(hue, lambda command: command == first_command)
    valid = True
    earlier = asyncio.create_task(dispatch_manual_light(
        engine, hue, "2", first_command, owner_takeover=True,
        context_valid=lambda: True, allow_owner_manual_external_off=True,
    ))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        latest = asyncio.create_task(send_owner_power(engine, hue, "2", False, lambda: valid))
        await asyncio.sleep(0)
        if interruption == "revoked_off":
            valid = False
        elif interruption == "stronger_owner":
            engine._away_hold = True
    finally:
        release.set()
        earlier_result = await earlier

    assert earlier_result.status == ("uncertain" if interruption == "stronger_owner" else "acknowledged")
    assert (await latest).status == ("denied" if interruption else "acknowledged")
    assert calls == ([(2, first_command)] if interruption else [(2, first_command), (2, {"on": False})])
    assert inventory["2"]["state"]["on"] is bool(interruption)
    expected_sync = {"2", "5"} if interruption == "stronger_owner" else {"5"}
    assert sync.fresh_owned_light_ids() == expected_sync
    if interruption is None:
        assert engine._state.manual_light_targets["2"]["on"] is False
        assert engine.persist_manual_light_ownership.await_count == 2
    elif interruption == "revoked_off" and "on" in first_command:
        assert engine._state.manual_light_targets["2"]["on"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("first_command", [{"ct": 315}, {"on": False}])
@pytest.mark.parametrize("interruption", [None, "revoked_on", "stronger_owner"])
async def test_on_queued_during_native_ack_keeps_all_other_fences(
    soft_latched_bridge, interruption, first_command,
):
    from backend.services.screen_sync import ScreenSyncService

    engine, hue, inventory, calls = soft_latched_bridge
    boundary = engine.lighting_transition_boundary
    sync = engine._screen_sync = ScreenSyncService(hue, target_light_ids=["2", "5"], transition_boundary=boundary)
    assert sync._record_source_write("desktop", "2")
    assert sync._record_source_write("desktop", "5")
    inventory["2"]["state"]["on"] = True
    entered, release = hold_native_ack(hue, lambda command: command == first_command)
    earlier = asyncio.create_task(dispatch_manual_light(
        engine, hue, "2", first_command, owner_takeover=True,
        context_valid=lambda: True, allow_owner_manual_external_off=True,
    ))
    valid = True
    try:
        await asyncio.wait_for(entered.wait(), 2)
        latest = asyncio.create_task(send_owner_power(engine, hue, "2", True, lambda: valid))
        await asyncio.sleep(0)
        if interruption == "revoked_on":
            valid = False
        elif interruption == "stronger_owner":
            engine._away_hold = True
    finally:
        release.set()
        earlier_result = await earlier

    assert earlier_result.status == ("uncertain" if interruption == "stronger_owner" else "acknowledged")
    assert (await latest).status == ("denied" if interruption else "acknowledged")
    assert calls == ([(2, first_command)] if interruption else [(2, first_command), (2, {"on": True})])
    assert inventory["2"]["state"]["on"] is (not interruption or "ct" in first_command)
    assert sync.fresh_owned_light_ids() == ({"2", "5"} if interruption == "stronger_owner" else {"5"})
    if interruption is None:
        assert engine._state.manual_light_targets["2"]["on"] is True
        assert engine.persist_manual_light_ownership.await_count == 2
    assert engine._external_off_detected


@pytest.mark.asyncio
async def test_dark_edge_survives_unrelated_ct_ack(soft_latched_bridge, monkeypatch):
    engine, hue, inventory, calls = soft_latched_bridge
    inventory["5"]["state"]["on"] = True
    assert await engine._check_external_off()
    entered, release = hold_native_ack(hue, lambda command: "ct" in command)
    color = asyncio.create_task(dispatch_manual_light(
        engine, hue, "2", {"ct": 315}, owner_takeover=True,
        context_valid=lambda: True, allow_owner_manual_external_off=True,
    ))
    await asyncio.wait_for(entered.wait(), 2)
    queued = asyncio.create_task(send_owner_power(engine, hue, "3", True))
    await asyncio.sleep(0)
    inventory["5"]["state"]["on"] = False
    captured, deliver = delay_next_inventory_delivery(hue, monkeypatch)
    dark = asyncio.create_task(engine._check_external_off())
    try:
        await asyncio.wait_for(captured.wait(), 2)
        release.set()
        assert (await color).status == "acknowledged"
    finally:
        release.set()
        deliver.set()
        await asyncio.gather(color, dark, queued)

    assert (await queued).status == "denied"
    assert calls == [(2, {"ct": 315})]
    assert inventory["3"]["state"]["on"] is False
    assert engine._external_off_detected


@pytest.mark.asyncio
async def test_dark_edge_cutoff_precedes_later_on_admission(soft_latched_bridge, monkeypatch):
    engine, hue, inventory, calls = soft_latched_bridge
    inventory["5"]["state"]["on"] = True
    assert await engine._check_external_off()
    async with engine.lighting_transition_boundary.serialized():
        older = asyncio.create_task(send_owner_power(engine, hue, "3", True))
        await asyncio.sleep(0)
        inventory["5"]["state"]["on"] = False
        captured, deliver = delay_next_inventory_delivery(hue, monkeypatch)
        dark = asyncio.create_task(engine._check_external_off())
        try:
            await asyncio.wait_for(captured.wait(), 2)
            newer = asyncio.create_task(send_owner_power(engine, hue, "2", True))
            await asyncio.sleep(0)
        finally:
            deliver.set()
            assert await dark

    assert (await older).status == "denied"
    assert (await newer).status == "acknowledged"
    assert calls == [(2, {"on": True})]


@pytest.mark.asyncio
@pytest.mark.parametrize("recheck", [
    "lit", "dark", "partial", "authored_dark", "mixed_dark", "unacknowledged_dark",
    "dark_before_off",
])
async def test_power_read_overlapping_a_native_write_is_rechecked(soft_latched_bridge, recheck):
    engine, hue, inventory, calls = soft_latched_bridge
    inventory["2"]["state"]["on"] = recheck in {
        "authored_dark", "mixed_dark", "unacknowledged_dark", "dark_before_off",
    }
    inventory["5"]["state"]["on"] = recheck in {"lit", "dark", "partial", "mixed_dark"}
    assert await engine._check_external_off()
    if recheck == "dark_before_off":
        inventory["2"]["state"]["on"] = False
    if recheck == "unacknowledged_dark":
        native = hue._bridge.set_light

        def partial_ack(lid, command):
            native(lid, command)
            return []

        hue._bridge.set_light = partial_ack
    first_on = recheck == "lit"
    entered, release = hold_native_ack(hue, lambda command: command == {"on": first_on})
    power = asyncio.create_task(send_owner_power(engine, hue, "2", first_on))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        queued = asyncio.create_task(send_owner_power(engine, hue, "3", True))
        await asyncio.sleep(0)
        inventory["5"]["state"]["on"] = False
        assert await engine._check_external_off()
        if recheck == "partial":
            del inventory["4"]
    finally:
        release.set()
        assert (await power).status == ("uncertain" if recheck == "unacknowledged_dark" else "acknowledged")

    relight = recheck in {"lit", "authored_dark"}
    assert (await queued).status == ("acknowledged" if relight else "denied")
    assert calls == [(2, {"on": first_on})] + ([(3, {"on": True})] if relight else [])
    assert engine._external_off_detected


@pytest.mark.asyncio
async def test_dark_observed_before_off_ack_delivery_is_already_attributed(soft_latched_bridge, monkeypatch):
    engine, hue, inventory, calls = soft_latched_bridge
    inventory["2"]["state"]["on"] = True
    assert await engine._check_external_off()
    ack_captured, deliver_ack = asyncio.Event(), asyncio.Event()
    safe_call = hue._safe_call

    async def hold_ack(fn, *args, **kwargs):
        result = await safe_call(fn, *args, **kwargs)
        if fn == hue._write_power:
            ack_captured.set()
            await deliver_ack.wait()
        return result

    monkeypatch.setattr(hue, "_safe_call", hold_ack)
    off = asyncio.create_task(send_owner_power(engine, hue, "2", False))
    try:
        await asyncio.wait_for(ack_captured.wait(), 2)
        queued = asyncio.create_task(send_owner_power(engine, hue, "3", True))
        await asyncio.sleep(0)
        assert await engine._check_external_off()
    finally:
        deliver_ack.set()
        assert (await off).status == "acknowledged"

    assert (await queued).status == "acknowledged"
    assert calls == [(2, {"on": False}), (3, {"on": True})]
    assert engine._external_off_detected


@pytest.mark.asyncio
async def test_off_ack_before_new_lit_baseline_does_not_explain_later_dark(soft_latched_bridge):
    engine, hue, inventory, calls = soft_latched_bridge
    inventory["2"]["state"]["on"] = True
    assert (await send_owner_power(engine, hue, "2", False)).status == "acknowledged"
    inventory["2"]["state"]["on"] = True
    assert await engine._check_external_off()
    async with engine.lighting_transition_boundary.serialized():
        queued = asyncio.create_task(send_owner_power(engine, hue, "3", True))
        await asyncio.sleep(0)
        inventory["2"]["state"]["on"] = False
        assert await engine._check_external_off()

    assert (await queued).status == "denied"
    assert calls == [(2, {"on": False})]
    assert engine._external_off_detected


@pytest.mark.asyncio
async def test_later_off_ack_cannot_explain_dark_captured_before_native_write(soft_latched_bridge, monkeypatch):
    engine, hue, inventory, calls = soft_latched_bridge
    boundary = engine.lighting_transition_boundary
    inventory["2"]["state"]["on"] = True
    assert await engine._check_external_off()
    loop = asyncio.get_running_loop()
    preflight, release = asyncio.Event(), Event()
    validate_snapshot = boundary.dispatch_snapshot_valid

    def hold_worker(snapshot):
        loop.call_soon_threadsafe(preflight.set)
        if not release.wait(3):
            raise RuntimeError("fixture release timeout")
        return validate_snapshot(snapshot)

    monkeypatch.setattr(boundary, "dispatch_snapshot_valid", hold_worker)
    off = asyncio.create_task(send_owner_power(engine, hue, "2", False))
    try:
        await asyncio.wait_for(preflight.wait(), 2)
        earlier = asyncio.create_task(send_owner_power(engine, hue, "3", True))
        await asyncio.sleep(0)
        inventory["2"]["state"]["on"] = False
        captured, deliver = delay_next_inventory_delivery(hue, monkeypatch)
        dark = asyncio.create_task(engine._check_external_off())
        try:
            await asyncio.wait_for(captured.wait(), 2)
            assert calls == []
            later = asyncio.create_task(send_owner_power(engine, hue, "4", True))
            await asyncio.sleep(0)
            release.set()
            assert (await off).status == "acknowledged"
        finally:
            deliver.set()
            assert await dark
    finally:
        release.set()
        await off

    assert (await earlier).status == "denied"
    assert (await later).status == "acknowledged"
    assert calls == [(2, {"on": False}), (4, {"on": True})]
    assert engine._external_off_detected


@pytest.mark.asyncio
@pytest.mark.parametrize("repeat", ["exact_ack", "after_new_lit_baseline", "uncertain"])
async def test_repeated_off_preserves_only_the_original_exact_receipt(soft_latched_bridge, repeat):
    engine, hue, inventory, calls = soft_latched_bridge
    inventory["2"]["state"]["on"] = True
    assert await engine._check_external_off()
    assert (await send_owner_power(engine, hue, "2", False)).status == "acknowledged"
    if repeat == "after_new_lit_baseline":
        inventory["2"]["state"]["on"] = True
        assert await engine._check_external_off()
        inventory["2"]["state"]["on"] = False
    elif repeat == "uncertain":
        native = hue._bridge.set_light

        def partial_ack(lid, command):
            native(lid, command)
            return []

        hue._bridge.set_light = partial_ack
    assert (await send_owner_power(engine, hue, "2", False)).status == (
        "uncertain" if repeat == "uncertain" else "acknowledged"
    )
    async with engine.lighting_transition_boundary.serialized():
        queued = asyncio.create_task(send_owner_power(engine, hue, "3", True))
        await asyncio.sleep(0)
        assert await engine._check_external_off()

    relight = repeat == "exact_ack"
    assert (await queued).status == ("acknowledged" if relight else "denied")
    assert calls == [(2, {"on": False}), (2, {"on": False})] + ([(3, {"on": True})] if relight else [])
    assert engine._external_off_detected


@pytest.mark.asyncio
async def test_power_write_after_capture_requires_fresh_inventory(soft_latched_bridge, monkeypatch):
    engine, hue, inventory, calls = soft_latched_bridge
    inventory["5"]["state"]["on"] = True
    assert await engine._check_external_off()
    async with engine.lighting_transition_boundary.serialized():
        off = asyncio.create_task(send_owner_power(engine, hue, "2", False))
        relight = asyncio.create_task(send_owner_power(engine, hue, "3", True))
        await asyncio.sleep(0)
        inventory["5"]["state"]["on"] = False
        captured, deliver = delay_next_inventory_delivery(hue, monkeypatch)
        dark = asyncio.create_task(engine._check_external_off())
        await asyncio.wait_for(captured.wait(), 2)
        inventory["5"]["state"]["on"] = True
    try:
        assert (await off).status == "acknowledged"
    finally:
        deliver.set()
        await asyncio.gather(dark, relight)

    assert (await relight).status == "acknowledged"
    assert calls == [(2, {"on": False}), (3, {"on": True})]


@pytest.mark.asyncio
@pytest.mark.parametrize("snapshot", [
    "edge", "edge_after_mode_change", "unchanged_dark", "empty", "partial",
    "missing_known_extra", "unreachable", "missing_on", "old",
])
async def test_soft_latch_revokes_queued_on_only_for_current_complete_off_edge(
    soft_latched_bridge, monkeypatch, snapshot,
):
    from copy import deepcopy

    engine, hue, inventory, calls = soft_latched_bridge
    if snapshot == "missing_known_extra":
        inventory["7"] = {"state": {"reachable": True, "on": False}}
    if snapshot != "unchanged_dark":
        inventory["2"]["state"]["on"] = True
    assert await engine._check_external_off()
    if snapshot == "edge_after_mode_change":
        engine._current_mode = "working"
    edge = snapshot in {"edge", "edge_after_mode_change"}
    dark = deepcopy(inventory)
    dark["2"]["state"]["on"] = False
    if snapshot == "empty":
        dark.clear()
    elif snapshot == "partial":
        del dark["5"]
    elif snapshot == "missing_known_extra":
        del dark["7"]
    elif snapshot == "unreachable":
        dark["5"]["state"]["reachable"] = False
    elif snapshot == "missing_on":
        del dark["5"]["state"]["on"]

    boundary = engine.lighting_transition_boundary
    async with boundary.serialized():
        queued = asyncio.create_task(send_owner_power(engine, hue, "2", True))
        await asyncio.sleep(0)
        if snapshot == "old":
            current = hue._bridge.get_api
            hue._bridge.get_api = lambda: {"lights": dark}
            captured, deliver = delay_next_inventory_delivery(hue, monkeypatch)
            old = asyncio.create_task(engine._check_external_off())
            try:
                await asyncio.wait_for(captured.wait(), 2)
                hue._bridge.get_api = current
                assert await engine._check_external_off()
            finally:
                deliver.set()
                assert await old
        else:
            current = hue._bridge.get_api
            hue._bridge.get_api = lambda: {"lights": dark}
            assert await engine._check_external_off()
            if edge:
                inventory["2"]["state"]["on"] = False
                # The same dark snapshot must leave a later attempt current.
                newer = asyncio.create_task(send_owner_power(engine, hue, "2", True))
                await asyncio.sleep(0)
                assert await engine._check_external_off()
            hue._bridge.get_api = current
        assert calls == []

    assert (await queued).status == ("denied" if edge else "acknowledged")
    if edge:
        assert (await newer).status == "acknowledged"
    assert calls == [(2, {"on": True})]
    assert engine._external_off_detected


class GuardTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.engine = Engine()
        self.hue = Hue(self.engine)

    async def send(self, lid="2", state=None):
        return await dispatch_manual_light(
            self.engine, self.hue, lid, {"bri": 100} if state is None else state
        )

    async def test_acknowledged_manual_and_repeat_are_single_fixture_and_durable(self):
        result = await self.send()
        self.assertEqual(result.status, "acknowledged")
        self.assertIs(result.before, self.hue.fixture)
        self.assertEqual(self.hue.calls, [("2", {"bri": 100})])
        self.assertEqual(self.engine.stamps, [("2", {"bri": 100})])
        self.assertEqual(self.engine.persists, 1)
        # A real manual write must evict the formerly automated dedup value.
        self.assertEqual(self.engine._last_applied_per_light, {})
        self.assertEqual(self.engine.leased_records, [("2", {"bri": 100})])
        self.assertEqual(self.engine.ambiguous_forgets, [])
        again = await self.send(state={"on": False})
        self.assertEqual(again.status, "acknowledged")
        self.assertEqual(self.hue.calls, [
            ("2", {"bri": 100}), ("2", {"on": False}),
        ])
        self.assertEqual(self.engine.persists, 2)

    async def test_suggestion_context_can_only_restrict_manual_dispatch(self):
        result = await dispatch_manual_light(
            self.engine, self.hue, "2", {"bri": 100}, context_valid=lambda: False,
        )
        self.assertEqual(result.status, "denied")
        self.assertEqual(self.hue.calls, [])
        self.engine._custom_protected.add("2")
        result = await dispatch_manual_light(
            self.engine, self.hue, "2", {"bri": 100}, context_valid=lambda: True,
        )
        self.assertEqual(result.status, "denied")
        self.assertEqual(self.engine.stamps, [])

    async def test_suggestion_context_change_at_read_prevents_hue_write(self):
        active = True

        async def change_context():
            nonlocal active
            active = False

        self.hue.get_hook = change_context
        result = await dispatch_manual_light(
            self.engine, self.hue, "2", {"bri": 100}, context_valid=lambda: active,
        )
        self.assertEqual(result.status, "denied")
        self.assertEqual(self.hue.calls, [])
        self.assertEqual(self.engine.stamps, [])

    async def test_rejects_unknown_target_or_mixed_color_temperature(self):
        for lid, state in [
            ("unknown", {"on": True}), ("999", {"bri": 100}),
            ("2", {}), ("2", {"transitiontime": 1}),
            ("2", {"ct": 400, "hue": 100}), ("2", {"sat": 0, "ct": 350}),
            ("2", {"invented": True}),
        ]:
            with self.subTest(lid=lid, state=state):
                self.assertEqual((await self.send(lid, state)).status, "denied")
        self.assertEqual(self.hue.calls, [])
        self.assertEqual(self.engine.stamps, [])

    async def test_denies_all_stronger_owner_and_lifecycle_cases_without_write(self):
        cases = [
            ("_enabled", False), ("_external_off_detected", True),
            ("_away_hold", True), ("_host_return_hold", True),
            ("house_state", "away"), ("house_state", "sleeping"),
            ("house_state", "unknown"), ("current_mode", "sleeping"),
            ("_gaming_scene_transition_pending", True),
            ("_active_scene_override_key", "active-scene"),
            ("_gaming_scene_override", {"name": "game"}),
            ("_active_effect_name", "effect"),
            ("_transit_light_overrides", {"2"}),
            ("_custom_protected", {"2"}),
            ("_external", {"2"}),
            ("_screen_sync", SimpleNamespace(fresh_owned_light_ids=lambda: {"2"})),
            ("_legacy_owners", [object()]),
        ]
        for key, value in cases:
            with self.subTest(key=key):
                self.setUp()
                setattr(self.engine, key, value)
                result = await self.send()
                self.assertEqual(result.status, "denied", key)
                self.assertEqual(self.hue.calls, [], key)
                self.assertEqual(self.engine.stamps, [], key)
                self.assertEqual(self.engine.persists, 0, key)

    async def test_unknown_identity_reachability_and_boundary_deny(self):
        for fixture in (None, {"light_id": "5", "reachable": True},
                        {"light_id": "2", "reachable": False}, {"light_id": "2"}):
            with self.subTest(fixture=fixture):
                self.setUp()
                self.hue.fixture = fixture
                self.assertEqual((await self.send()).status, "unavailable")
                self.assertEqual(self.hue.calls, [])
        self.setUp()
        self.hue._transition_boundary = LightingTransitionBoundary(None)
        self.assertEqual((await self.send()).status, "unavailable")
        self.assertEqual(self.hue.calls, [])

    async def test_new_owner_while_queued_invalidates_old_lease(self):
        boundary = self.engine.lighting_transition_boundary
        async with boundary.serialized():
            task = asyncio.create_task(self.send())
            await asyncio.sleep(0)
            self.engine._active_scene_override_key = "new_scene"
            boundary.authority.invalidate(["2"])
        result = await task
        self.assertEqual(result.status, "denied")
        self.assertEqual(self.hue.calls, [])
        self.assertEqual(self.engine.stamps, [])

    async def test_new_owner_during_bridge_read_is_rechecked(self):
        async def takeover():
            self.engine._transit_light_overrides.add("2")
            self.engine.lighting_transition_boundary.authority.invalidate(["2"])
        self.hue.get_hook = takeover
        self.assertEqual((await self.send()).status, "denied")
        self.assertEqual(self.hue.calls, [])
        self.assertEqual(self.engine.stamps, [])

    async def test_new_owner_at_final_hue_dispatch_is_fenced(self):
        async def takeover():
            self.engine._screen_sync = SimpleNamespace(fresh_owned_light_ids=lambda: {"2"})
            self.engine.lighting_transition_boundary.authority.invalidate(["2"])
        self.hue.send_hook = takeover
        self.assertEqual((await self.send()).status, "uncertain")
        self.assertEqual(self.hue.calls, [])
        self.assertEqual(self.engine.stamps, [])
        self.assertEqual(self.engine.persists, 0)

    async def test_bridge_failure_and_persistence_failure_never_retries(self):
        self.hue.ack = False
        self.assertEqual((await self.send()).status, "uncertain")
        self.assertEqual(len(self.hue.calls), 1)
        self.assertEqual(self.engine.stamps, [])
        self.assertEqual(self.engine.persists, 0)
        self.assertEqual(self.engine._last_applied_per_light, {})
        self.assertEqual(self.engine.ambiguous_forgets, ["2"])
        self.assertEqual(self.engine.leased_records, [])

        self.setUp()
        self.engine.persist_error = True
        self.assertEqual((await self.send()).status, "uncertain")
        self.assertEqual(len(self.hue.calls), 1)
        self.assertEqual(self.engine.stamps, [("2", {"bri": 100})])
        self.assertEqual(self.engine.persists, 1)
        self.assertEqual(self.engine._last_applied_per_light, {})
        self.assertEqual(self.engine.leased_records, [("2", {"bri": 100})])

    async def test_caller_cancellation_drains_hue_ack_and_manual_stamp(self):
        entered = asyncio.Event()
        release = asyncio.Event()

        async def blocked_bridge():
            entered.set()
            await release.wait()

        self.hue.send_hook = blocked_bridge
        task = asyncio.create_task(self.send())
        await entered.wait()
        task.cancel()
        release.set()
        try:
            await task
        except asyncio.CancelledError:
            pass
        self.assertEqual(self.hue.calls, [("2", {"bri": 100})])
        self.assertEqual(self.engine.stamps, [("2", {"bri": 100})])
        self.assertEqual(self.engine.persists, 1)


    async def test_existing_websocket_handler_wires_through_the_guard(self):
        # Call only the handler with synthetic app state, never TestClient lifespan.
        from backend.main import _handle_light_command
        from backend.schemas.ws import LightCommandData

        app = SimpleNamespace(state=SimpleNamespace(
            hue=self.hue, automation=self.engine, event_logger=None,
        ))
        await _handle_light_command(
            app, LightCommandData(light_id="2", bri=101), None,
        )
        self.assertEqual(self.hue.calls, [("2", {"bri": 101})])
        self.assertEqual(self.engine.persists, 1)
        self.assertEqual(len(self.engine.stamps), 1)

        self.setUp()
        self.engine._active_scene_override_key = "scene"
        app.state.hue, app.state.automation = self.hue, self.engine
        await _handle_light_command(
            app, LightCommandData(light_id="2", on=False), None,
        )
        self.assertEqual(self.hue.calls, [])
        self.assertEqual(self.engine.stamps, [])

    async def test_real_hue_dispatch_rendezvous_accepts_only_fenced_ack(self):
        # Real HueService thread/circuit-breaker/lease machinery, fake bridge IO.
        # No Hue discovery, network connection, or physical device calls.
        from unittest.mock import AsyncMock
        from backend.services.hue_service import HueService

        class FakeBridge:
            def __init__(self):
                self.calls = []
                self.valid_ack = True

            def set_light(self, lid, command):
                self.calls.append((lid, dict(command)))
                if not self.valid_ack:
                    return [[{"error": {"type": 901}}]]
                return [[{"success": {f"/lights/{lid}/state/{k}": v}}
                         for k, v in command.items()]]

        service = HueService("synthetic.invalid", "fake-no-network")
        service.set_transition_boundary(self.engine.lighting_transition_boundary)
        service._bridge = FakeBridge()
        service._connected = True
        service.get_light = AsyncMock(return_value=self.hue.fixture)

        ack = await dispatch_manual_light(self.engine, service, "2", {"bri": 120})
        self.assertEqual(ack.status, "acknowledged")
        self.assertEqual(service._bridge.calls, [(2, {"bri": 120})])
        self.assertEqual(self.engine.stamps, [("2", {"bri": 120})])

        # Already-owned ScreenSync must reject BEFORE a second bridge call.
        self.engine._screen_sync = SimpleNamespace(fresh_owned_light_ids=lambda: {"2"})
        self.engine.lighting_transition_boundary.authority.invalidate(["2"])
        denied = await dispatch_manual_light(self.engine, service, "2", {"on": False})
        self.assertEqual(denied.status, "denied")
        self.assertEqual(service._bridge.calls, [(2, {"bri": 120})])

        # An ambiguous bridge reply is not physical confirmation or permission
        # to stamp a fresh manual override.
        self.setUp()
        service.set_transition_boundary(self.engine.lighting_transition_boundary)
        service._bridge.calls.clear()
        service._bridge.valid_ack = False
        service.get_light = AsyncMock(return_value=self.hue.fixture)
        uncertain = await dispatch_manual_light(self.engine, service, "2", {"on": False})
        self.assertEqual(uncertain.status, "uncertain")
        self.assertEqual(service._bridge.calls, [(2, {"on": False})])
        self.assertEqual(self.engine.stamps, [])

    async def test_stronger_owner_arriving_after_bridge_dispatch_prevents_manual_stamp(self):
        async def takeover_after_outbound_call():
            self.engine._screen_sync = SimpleNamespace(fresh_owned_light_ids=lambda: {"2"})
            self.engine.lighting_transition_boundary.authority.invalidate(["2"])

        self.hue.after_write_hook = takeover_after_outbound_call
        result = await self.send()
        # The command reached the bridge; no claim of zero physical mutation.
        self.assertEqual(result.status, "uncertain")
        self.assertEqual(self.hue.calls, [("2", {"bri": 100})])
        self.assertEqual(self.engine.stamps, [])
        self.assertEqual(self.engine.persists, 0)

    async def test_owner_change_during_persistence_downgrades_acknowledgement(self):
        async def takeover_during_persistence():
            self.engine._screen_sync = SimpleNamespace(fresh_owned_light_ids=lambda: {"2"})
            self.engine.lighting_transition_boundary.authority.invalidate(["2"])

        self.engine.persist_hook = takeover_during_persistence
        result = await self.send()
        self.assertEqual(result.status, "uncertain")
        self.assertEqual(self.hue.calls, [("2", {"bri": 100})])
        # The earlier acknowledgement did stamp, but is not current authority
        # after a newer stronger owner publication during persistence.
        self.assertEqual(len(self.engine.stamps), 1)
        self.assertEqual(self.engine.persists, 1)

    async def test_websocket_protocol_returns_private_correlated_result(self):
        import json
        from unittest.mock import AsyncMock, Mock
        from fastapi.websockets import WebSocketDisconnect
        from backend.main import websocket_endpoint
        from backend.api import owner_session
        from unittest.mock import patch

        self.enterContext(patch.object(owner_session.settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS", "https://hub.example"))
        owner_session._sessions["fake-session"] = owner_session.time.monotonic() + 60
        self.addCleanup(owner_session._sessions.pop, "fake-session", None)
        manager = SimpleNamespace(connect=AsyncMock(), disconnect=Mock())
        self.engine.mode_source = "synthetic"
        self.engine.manual_override = None
        self.engine.activity = "general"
        self.engine.get_time_period = lambda: "afternoon"
        state = SimpleNamespace(
            hue=self.hue, sonos=SimpleNamespace(connected=False),
            automation=self.engine, ws_manager=manager, build_id="fake-sha",
            ambient_sound=None, presence=None, event_logger=None,
        )
        command_id = "cmd_synthetic_001"
        command = json.dumps({
            "type": "light_command",
            "data": {"light_id": "2", "bri": 101, "command_id": command_id},
        })
        ws = SimpleNamespace(
            app=SimpleNamespace(state=state),
            headers={"origin": "https://hub.example", "host": "hub.example"},
            scope={"scheme": "wss"}, cookies={owner_session.COOKIE: "fake-session"},
            send_text=AsyncMock(),
            receive_text=AsyncMock(side_effect=[command, WebSocketDisconnect()]),
        )
        await websocket_endpoint(ws)
        frames = [json.loads(call.args[0]) for call in ws.send_text.await_args_list]
        self.assertTrue(frames[0]["data"]["light_command_results"])
        matching = [frame for frame in frames if frame["type"] == "light_command_result"]
        self.assertEqual(matching, [{
            "type": "light_command_result",
            "data": {
                "command_id": command_id,
                "light_id": "2",
                "status": "acknowledged",
            },
        }])
        self.assertEqual(self.hue.calls, [("2", {"bri": 101})])
        manager.disconnect.assert_called_once_with(ws)

        # A denied change is acknowledged as a decision, not a Hue mutation.
        self.setUp()
        self.engine.mode_source = "synthetic"
        self.engine.manual_override = None
        self.engine.activity = "general"
        self.engine.get_time_period = lambda: "afternoon"
        self.engine._active_scene_override_key = "scene"
        state.automation, state.hue = self.engine, self.hue
        ws.send_text.reset_mock()
        ws.receive_text = AsyncMock(side_effect=[command, WebSocketDisconnect()])
        await websocket_endpoint(ws)
        frames = [json.loads(call.args[0]) for call in ws.send_text.await_args_list]
        self.assertEqual(
            [f["data"]["status"] for f in frames if f["type"] == "light_command_result"],
            ["denied"],
        )
        self.assertEqual(self.hue.calls, [])

        # Existing Apartment clients send no command_id; they still work
        # and receive no extra result event.
        self.setUp()
        self.engine.mode_source = "synthetic"
        self.engine.manual_override = None
        self.engine.activity = "general"
        self.engine.get_time_period = lambda: "afternoon"
        state.automation, state.hue = self.engine, self.hue
        legacy = json.dumps({
            "type": "light_command", "data": {"light_id": "2", "bri": 99},
        })
        ws.send_text.reset_mock()
        ws.receive_text = AsyncMock(side_effect=[legacy, WebSocketDisconnect()])
        await websocket_endpoint(ws)
        frames = [json.loads(call.args[0]) for call in ws.send_text.await_args_list]
        self.assertFalse([f for f in frames if f["type"] == "light_command_result"])
        self.assertEqual(self.hue.calls, [("2", {"bri": 99})])

    async def test_invalid_tracked_websocket_command_gets_private_invalid_result(self):
        import json
        from unittest.mock import AsyncMock, Mock
        from fastapi.websockets import WebSocketDisconnect
        from backend.main import websocket_endpoint
        from backend.api import owner_session
        from unittest.mock import patch

        self.enterContext(patch.object(owner_session.settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS", "https://hub.example"))
        owner_session._sessions["fake-session"] = owner_session.time.monotonic() + 60
        self.addCleanup(owner_session._sessions.pop, "fake-session", None)

        self.engine.mode_source = "synthetic"
        self.engine.manual_override = None
        self.engine.activity = "general"
        self.engine.get_time_period = lambda: "afternoon"
        manager = SimpleNamespace(connect=AsyncMock(), disconnect=Mock())
        state = SimpleNamespace(
            hue=self.hue, sonos=SimpleNamespace(connected=False),
            automation=self.engine, ws_manager=manager, build_id="fake-sha",
            ambient_sound=None, presence=None, event_logger=None,
        )
        cmd = json.dumps({
            "type": "light_command",
            "data": {"light_id": "2", "bri": 999, "command_id": "cmd_invalid_123"},
        })
        ws = SimpleNamespace(
            app=SimpleNamespace(state=state), send_text=AsyncMock(),
            headers={"origin": "https://hub.example", "host": "hub.example"},
            scope={"scheme": "wss"}, cookies={owner_session.COOKIE: "fake-session"},
            receive_text=AsyncMock(side_effect=[cmd, WebSocketDisconnect()]),
        )
        await websocket_endpoint(ws)
        frames = [json.loads(call.args[0]) for call in ws.send_text.await_args_list]
        self.assertIn({
            "type": "light_command_result",
            "data": {"command_id": "cmd_invalid_123", "status": "invalid"},
        }, frames)
        self.assertEqual(self.hue.calls, [])


async def phone_command(engine, hue, state, *, lid="2", individual=True, direct=True):
    from backend.main import _handle_light_command
    from backend.schemas.ws import LightCommandData

    app = SimpleNamespace(state=SimpleNamespace(hue=hue, automation=engine, event_logger=None))
    data = LightCommandData(
        light_id=lid, intent="individual_fixture" if individual else None,
        command_id="private-fixture-identifier", **state,
    )
    return await _handle_light_command(
        app, data, None, context_valid=lambda: True, direct_owner_valid=lambda: direct,
    )


@pytest.mark.parametrize("state", [{"on": False}, {"bri": 35}])
@pytest.mark.parametrize("reason", [
    "intent", "owner", "external_off_dnd", "mode_scene_override", "effect_authority_unknown",
    "transit", "house_state_away", "host_return_hold",
])
async def test_phone_denial_categories_preserve_policy(
    soft_latched_bridge, monkeypatch, caplog, state, reason,
):
    engine, hue, inventory, calls = soft_latched_bridge
    engine._current_mode = "working"
    inventory["2"]["state"]["on"] = True
    engine._external_off_detected = reason in {"intent", "owner", "external_off_dnd"}
    if reason == "external_off_dnd":
        monkeypatch.setattr(engine, "is_dnd_active", lambda: True)
    elif reason == "mode_scene_override":
        engine._active_scene_override_key = ("working", "night", "private-fixture-scene", "bridge")
    elif reason == "effect_authority_unknown":
        engine._effect_manager._tracker_known = False
    elif reason == "transit":
        from datetime import timedelta
        engine._transit_light_overrides = {"2": engine._now() + timedelta(seconds=10)}
    elif reason == "house_state_away":
        engine._away_hold = True
    elif reason == "host_return_hold":
        engine._host_return_hold = True
    with caplog.at_level(logging.INFO, logger="home_hub"):
        status = await phone_command(engine, hue, state, individual=reason != "intent", direct=reason != "owner")
    assert status == "denied"
    assert not calls and not engine.manual_light_overrides
    assert "operation=" + ("off" if "on" in state else "brightness") in caplog.text
    assert "private-fixture" not in caplog.text
    if reason == "intent":
        assert "individual=False initial_owner=not_checked status=denied" in caplog.text
    elif reason == "owner":
        assert "individual=True initial_owner=not_verified status=denied" in caplog.text
    else:
        assert "reason=" + reason in caplog.text


@pytest.mark.parametrize("failure", ["session", "adapter", "durability", "invalid"])
async def test_unconfirmed_receipts_never_claim_success_or_log_payload(
    soft_latched_bridge, monkeypatch, caplog, failure,
):
    engine, hue, inventory, calls = soft_latched_bridge
    engine._current_mode = "working"
    inventory["2"]["state"]["on"] = True
    caplog.set_level(logging.INFO, logger="home_hub")
    if failure == "session":
        result = await send_owner_power(engine, hue, "2", False, lambda: False)
        assert result.status == "denied"
        assert "reason=context_invalid" in caplog.text
        assert not calls
    elif failure == "invalid":
        assert await phone_command(engine, hue, {"bri": 99}, lid="private-fixture-name") == "denied"
        assert "fixture=invalid" in caplog.text and not calls
    else:
        if failure == "adapter":
            monkeypatch.setattr(hue, "set_light", AsyncMock(return_value=None))
        else:
            engine.persist_manual_light_ownership.side_effect = OSError("private-fixture-error")
        assert await phone_command(engine, hue, {"on": False}) == "uncertain"
        assert "adapter_attempted=True" in caplog.text
        if failure == "adapter":
            assert "reason=dispatch_not_accepted" in caplog.text and not calls
        else:
            assert "reason=ownership_not_saved_after_ack" in caplog.text
            assert calls == [(2, {"on": False})]
    assert "status=acknowledged" not in caplog.text
    assert "private-fixture" not in caplog.text


@pytest.mark.parametrize("suppressed", [False, True])
@pytest.mark.parametrize("earlier", [{"on": True}, {"bri": 35}])
async def test_concurrent_phone_intents_follow_existing_queue_policy(
    soft_latched_bridge, suppressed, earlier,
):
    engine, hue, inventory, calls = soft_latched_bridge
    engine._current_mode = "working"
    engine._external_off_detected = suppressed
    inventory["2"]["state"].update(on=True, bri=100)
    async with engine.lighting_transition_boundary.serialized():
        first = asyncio.create_task(phone_command(engine, hue, earlier))
        await asyncio.sleep(0)
        last = asyncio.create_task(phone_command(engine, hue, {"on": False}))
        await asyncio.sleep(0)
    statuses = await asyncio.gather(first, last)
    if suppressed:
        assert statuses[-1] == "acknowledged"
        assert calls[-1] == (2, {"on": False})
    else:
        assert statuses == ["acknowledged", "denied"]
        assert calls == [(2, earlier)]


@pytest.mark.parametrize("later", ["general", "explicit", "automatic", "expiry", "timeout"])
async def test_confirmed_off_and_subsequent_mode_writes_are_separate(
    soft_latched_bridge, monkeypatch, later,
):
    from datetime import timedelta

    engine, hue, inventory, calls = soft_latched_bridge
    engine._current_mode = "working"
    engine._external_off_detected = False
    monkeypatch.setattr(engine, "_persist_override_state", AsyncMock())
    monkeypatch.setattr(engine, "_broadcast_mode", AsyncMock())
    monkeypatch.setattr(engine, "_get_time_period", lambda now=None: "night")
    inventory["2"]["state"].update(on=True, bri=95)
    assert await phone_command(engine, hue, {"on": False}) == "acknowledged"
    assert calls == [(2, {"on": False})]
    assert engine.current_mode == "working" and engine.house_state == "home"
    assert inventory["2"]["state"]["on"] is False
    if later == "explicit":
        await engine.set_manual_override("working", source="api:fixture")
    elif later == "automatic":
        await engine.set_manual_override("relax", source="ambient_relax")
    elif later == "timeout":
        await engine.clear_override(source="timeout_4h")
        await engine._apply_mode("working", force_resend=True)
    elif later == "expiry":
        stamp = engine.manual_light_overrides["2"]
        assert not engine._overrides.expire_manual_stamps(stamp + timedelta(hours=4), 4)
        assert engine._overrides.expire_manual_stamps(stamp + timedelta(hours=4, seconds=1), 4)
        assert calls == [(2, {"on": False})]
        await engine._apply_mode("working")
    else:
        engine._current_mode = "idle"
        await engine._apply_mode("idle", force_resend=True)
    relit = later in ("explicit", "expiry")
    assert [state["on"] for lid, state in calls if lid == 2] == ([False, True] if relit else [False])
    assert ("2" in engine.manual_light_overrides) is not relit


@pytest.mark.parametrize("state", [{"on": False}, {"bri": 35}])
async def test_expired_navigation_blocks_phone_until_pruned(soft_latched_bridge, state):
    from datetime import timedelta

    engine, hue, inventory, calls = soft_latched_bridge
    engine._current_mode = "working"
    engine._external_off_detected = False
    inventory["1"]["state"].update(on=True, bri=100)
    engine._transit_light_overrides = {"1": engine._now() - timedelta(seconds=120)}
    assert await phone_command(engine, hue, state, lid="1") == "denied"
    assert not calls
    engine._overrides.prune_expired_transit()
    assert await phone_command(engine, hue, state, lid="1") == "acknowledged"
    assert calls == [(1, state)]
    assert set(engine.manual_light_overrides) == {"1"}


@pytest.mark.parametrize("drop", ["worker", "bridge"])
async def test_worker_acceptance_distinguishes_dispatch_revocation_from_lost_reply(
    soft_latched_bridge, monkeypatch, caplog, drop,
):
    engine, hue, inventory, calls = soft_latched_bridge
    engine._current_mode = "working"
    inventory["2"]["state"]["on"] = True
    if drop == "worker":
        monkeypatch.setattr(engine.lighting_transition_boundary, "dispatch_snapshot_valid", lambda _: False)
    else:
        def lose_reply(lid, command):
            calls.append((lid, command))
            return []

        monkeypatch.setattr(hue._bridge, "set_light", lose_reply)
    with caplog.at_level(logging.INFO, logger="home_hub"):
        assert await phone_command(engine, hue, {"on": False}) == "uncertain"
    assert not engine.manual_light_overrides
    if drop == "worker":
        assert "worker_accepted=False reason=dispatch_not_accepted" in caplog.text
        assert not calls
    else:
        assert "worker_accepted=True reason=ack_missing" in caplog.text
        assert calls == [(2, {"on": False})]
    assert "private-fixture" not in caplog.text
    assert "status=acknowledged" not in caplog.text


if __name__ == "__main__":
    unittest.main()
