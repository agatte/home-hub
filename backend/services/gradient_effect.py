"""Opt-in native Fire for the one enrolled Bedroom Gradient.

The marker is a cleanup obligation, never a grant to light a lamp. Only
the guarded media writer can start Fire. Color acknowledgments cannot
establish that an effect stopped.
"""
from __future__ import annotations

import asyncio
from uuid import UUID

from backend.services.hue_gradient import clip_payload
from backend.services.hue_v2_service import _write_acknowledged
from backend.services.lighting_authority import LightingLease
from backend.services.lighting_transition_boundary import lighting_write_validator

_SETTING = "hue_bedroom_gradient_fire"
_UNKNOWN = object()


def status(row: dict) -> str | None:
    """Read actual effect status, rejecting missing, conflicting or foreign effects."""
    value = _reported(row)
    return value if value in ("fire", "no_effect") else None


def foreign_effect(row):
    return _reported(row) in (
        "candle", "cosmos", "enchant", "glisten", "opal", "prism", "sparkle", "sunbeam", "underwater",
    )


def _reported(row):
    if not isinstance(row, dict):
        return None
    states = []
    if "effects" in row:
        effects = row["effects"]
        if not isinstance(effects, dict):
            return None
        states.append(effects.get("status"))
    if "effects_v2" in row:
        effects = row["effects_v2"]
        if not isinstance(effects, dict) or not isinstance(effects.get("status"), dict):
            return None
        states.append(effects["status"].get("effect"))
    if states and type(states[0]) is str and all(s == states[0] for s in states):
        return states[0]
    return None


def _command(row, effect):
    """Never combine a start advertised on one API with a stop on another."""
    v2 = row.get("effects_v2")
    action = v2.get("action") if isinstance(v2, dict) else None
    for field, feature in (("effects", row.get("effects")), ("effects_v2", action)):
        if not isinstance(feature, dict):
            continue
        values = feature.get("effect_values")
        if (isinstance(values, list) and all(type(v) is str and v for v in values)
                and effect in values and "no_effect" in values):
            command = {"effect": effect}
            return {field: command if field == "effects" else {"action": command}}
    return None


def start_capable(row: dict) -> bool:
    return isinstance(row, dict) and _command(row, "fire") is not None


def _matches_level(row, bri):
    # Compare in the controller's units, not the rounded UI percent.
    level = row["dimming"]["brightness"]
    return (
        type(bri) is int and 1 <= bri <= 254 and row["on"]["on"] is True
        and type(level) in (int, float) and 0 < level <= 100
        and round(level * 254 / 100) == bri
    )


class GradientEffect:
    """Private companion to HueFixtures, using its verified inventory and store."""

    def __init__(self, fixtures):
        self.fixtures = fixtures
        self._marker = None
        self._submitted = None
        self._interrupted = None
        self._ended = None

    async def restore(self, binding):
        # A settings failure must neither lose a possible Fire nor authorize
        # stopping somebody else's effect. Off remains available.
        self._marker = _UNKNOWN
        self._submitted = None
        try:
            record = await self.fixtures._load(_SETTING)
            if record == {}:
                self._marker = None
            elif type(record) is dict and record.keys() == {"enrollment_id"}:
                key = record["enrollment_id"]
                if str(UUID(key)) == key:
                    self._marker = binding if key == binding.enrollment_id else None
        except Exception:
            return

    def pending(self, binding):
        return (
            binding is not None and self.fixtures._link is binding
            and (self._marker is binding or self._marker is _UNKNOWN)
        )

    async def _record(self, binding, active):
        try:
            await self.fixtures._save(_SETTING, {"enrollment_id": binding.enrollment_id} if active else {})
        except Exception:
            # The store may have committed before its reply failed.
            await self.restore(binding)
            return False
        self._marker = binding if active else None
        return True

    async def withdraw(self, binding):
        # Only a never-submitted reservation or a completed, safe unlink.
        # Even an unreadable orphan cannot be inherited by a replacement.
        await self._record(binding, False)
        self._marker = None

    def interrupted(self, binding):
        """A contrary live reading vetoes the submitted cue even after cleanup."""
        return binding is not None and self.fixtures._link is binding and self._interrupted is binding

    def _continuing(self, binding, row):
        # A restored marker or an attempted release can only authorize cleanup.
        # A different level, Off or a foreign effect breaks local continuity.
        if self._marker is not binding:
            return False
        request = self._submitted
        if status(row) == "no_effect" or foreign_effect(row):
            # The watchdog may run after someone else has started Fire again.
            # It may now retire our marker, but must not stop that new effect.
            self._ended = self._interrupted = binding
        if not request or request[0] is not binding:
            return False
        if status(row) == "fire" and start_capable(row) and _matches_level(row, request[1]):
            return True
        # A conflicting reading can veto renewal, but cannot prove that
        # cleanup is complete. Only a verified end sets _ended above.
        self._interrupted = binding
        self._submitted = None
        return False

    def observe_handoff(self, binding, row):
        # A palette or manual preflight can be the last valid observation
        # before its own permission is revoked. Keep passive reads inert.
        if self.fixtures._boundary.held_by_current_task:
            self._continuing(binding, row)

    async def observed(self, binding, *, bri=None):
        try:
            item = await self.fixtures._target(binding)
            if item and bri is None:
                self.observe_handoff(binding, item.light)
                return status(item.light)
            if item and self._continuing(binding, item.light) and _matches_level(item.light, bri):
                return "fire"
            if item and status(item.light) == "no_effect":
                return "no_effect"
        except Exception:
            pass
        return None

    async def _confirmed(self, binding, prior, effect, bri, current):
        """Allow one bridge-processing interval for the *previous* reading only."""
        for attempt in range(2):
            if not current():
                return False
            if attempt:
                # Same settling allowance as the room effect transition. Do
                # not start another ordinary transport timeout under this lock.
                await asyncio.sleep(.5)
                if not current():
                    return False
                async with asyncio.timeout(1):
                    item = await self.fixtures._target(binding)
            else:
                item = await self.fixtures._target(binding)
            if not item:
                return False
            row = item.light
            seen = status(row)
            if not current() or (bri is not None and not start_capable(row)):
                if bri is not None:
                    self._continuing(binding, row)
                return False
            level_ok = bri is None or _matches_level(row, bri)
            if seen == effect and level_ok:
                return True
            if (attempt or seen not in (effect, status(prior)) or row["on"]["on"] is not prior["on"]["on"]
                    or (not level_ok and row["dimming"]["brightness"] != prior["dimming"]["brightness"])):
                if bri is not None:
                    self._continuing(binding, row)
                return False
        return False

    async def safe_to_unlink(self, binding):
        if not self.pending(binding):
            return True
        try:
            item = await self.fixtures._target(binding)
            return item is not None and (
                item.light["on"]["on"] is False or status(item.light) == "no_effect"
            )
        except Exception:
            return False

    async def release(self, binding, current, *, dark_only=False):
        """A separate delegated turn preserves the caller's one-use color receipt."""
        registry = self.fixtures
        boundary = registry._boundary
        if not boundary.held_by_current_task or not callable(current) or not registry.current(binding):
            return False
        try:
            if not self.pending(binding):
                return current() is True
            # A timer supplies a lifecycle predicate, not a delegated lease.
            # Pin its original lamp before inventory waits, even if the same
            # owner returns. Retain stricter frame/manual receipts unchanged.
            lease = getattr(current, "dispatch_lease", None)
            if lease is None:
                lease = boundary.authority.issue("bedroom_gradient_fire_release", [binding.light_id])

            def permitted():
                return current() is True and boundary.authority.valid(lease)

            permitted.dispatch_lease = lease
            return await boundary.run_write(
                lambda: self.write(binding, "no_effect", dark_only=dark_only),
                validator=permitted, light_ids=[binding.light_id],
            )
        except Exception:
            return False

    async def write(self, binding, effect, *, bri=None, dark_only=False):
        registry = self.fixtures
        boundary = registry._boundary
        guard = lighting_write_validator.get()
        lease = getattr(guard, "dispatch_lease", None)
        if (not boundary.held_by_current_task or not callable(guard) or not registry.current(binding)
                or not isinstance(lease, LightingLease) or lease.intent_only
                or tuple(k for k, _ in lease.light_generations) != (binding.light_id,)
                or type(effect) is not str or effect not in ("fire", "no_effect")):
            return False
        start = effect == "fire"
        accept = getattr(guard, "accept_command", None)
        if start:
            if (not callable(accept) or type(bri) is not int or not 1 <= bri <= 254
                    or lease.producer != "bedroom_gradient_frame"):
                return False
        elif bri is not None:
            return False
        client, bridge = registry._v2._client, registry._hue._bridge

        def current():
            return (
                registry.current(binding) and registry._travel_armed() is False
                and registry._v2._client is client and registry._hue._bridge is bridge
                and guard() is True and boundary.authority.valid(lease)
            )

        reserved = False
        try:
            if not current():
                return False
            if self._marker is _UNKNOWN:
                await self.restore(binding)
            if self._marker is _UNKNOWN or (not start and not self.pending(binding)):
                return False
            item = await registry._target(binding)
            if not item:
                return False
            # A newer Desk report can revoke a write, never an observation
            # against this exact enrollment. Include the level preflight and
            # the watchdog's first live read, before either can clear a marker.
            continuing = self._continuing(binding, item.light)
            if not current():
                return False
            actual = status(item.light)
            if dark_only and item.light["on"]["on"] is not False:
                return False
            if start and not self.pending(binding):
                if (actual != "no_effect" or not start_capable(item.light)
                        or item.light["on"]["on"] is not True):
                    return False
                # Persistence precedes acceptance. The wait invalidates the
                # inventory preflight, even if the original owner is unchanged.
                reserved = True
                if not await self._record(binding, True) or not current():
                    return False
                item = await registry._target(binding)
                if not item or status(item.light) != "no_effect" or not current():
                    return False
            elif not start and self._ended is binding:
                # External takeover ends our obligation. No stop is sent.
                # A later automatic write still needs verified no_effect.
                return await self._record(binding, False) and current()
            elif (start and not continuing) or actual != "fire":
                return False

            payload = _command(item.light, effect)
            if not payload or not self.pending(binding):
                return False
            if start:
                if item.light["on"]["on"] is not True:
                    return False
                payload.update(clip_payload({"bri": bri}, item.light))

            allowed, snapshot = boundary.validate_dispatch(guard)
            if (not allowed or not current() or not boundary.dispatch_snapshot_valid(snapshot)
                    or (start and accept() is None)):
                return False
            reserved = False  # Submission can now have physical consequences.
            if start:
                self._ended = self._interrupted = None
            self._submitted = (binding, bri) if start else None
            reply = await client.put(f"/light/{binding.resource_id}", json=payload)
            if (reply.status_code != 200 or not _write_acknowledged(reply.json(), binding.resource_id, "light")
                    or not current()):
                return False
            # A CLIP acknowledgement is not evidence that the animation stopped.
            if (not await self._confirmed(binding, item.light, effect, bri, current)
                    or not current() or not boundary.dispatch_snapshot_valid(snapshot)):
                return False
            return start or (await self._record(binding, False) and current())
        except Exception:
            # Never replay an ambiguous start/stop. An outstanding marker
            # survives for the next independently authorized decision.
            return False
        finally:
            if reserved and self.pending(binding):
                # A preflight veto never owns a subsequently observed Fire.
                # Withdraw only this new reservation, not an earlier start.
                await self.withdraw(binding)
