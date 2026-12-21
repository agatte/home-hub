"""Owner discovery and a single explicitly assigned, identity-bound Hue v2 light."""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import asdict, dataclass
import hmac
import json
import logging
import re
import secrets
from typing import Callable
from uuid import UUID, uuid4

from backend.services import gradient_effect
from backend.services.hue_gradient import GRADIENT_MODES, MAX_POINTS, capabilities, clip_payload, observed
from backend.services.hue_service import fixture_tag
from backend.services.hue_v2_service import _write_acknowledged
from backend.services.light_state_calculator import ALL_LIGHT_IDS
from backend.services.lighting_transition_boundary import lighting_write_validator, settle_lighting_io

logger = logging.getLogger("home_hub.hue")
_SETTING = "hue_bedroom_gradient"
_NUMBER = re.compile(r"[1-9][0-9]{0,9}")


def _uuid(value: object) -> bool:
    try:
        return isinstance(value, str) and str(UUID(value)) == value and UUID(value).int != 0
    except ValueError:
        return False


@dataclass(frozen=True, repr=False)
class GradientBinding:
    bridge_id: str
    light_id: str
    resource_id: str
    device_id: str
    tag: str
    max_points: int
    modes: tuple[str, ...]
    enrollment_id: str

    def record(self) -> dict:
        return {**asdict(self), "modes": list(self.modes)}

    @classmethod
    def restore(cls, data: dict) -> GradientBinding | None:
        if data == {}:
            return None
        if not isinstance(data, dict) or not isinstance(data.get("modes"), list):
            raise ValueError("Invalid Hue assignment")
        link = cls(**{**data, "modes": tuple(data["modes"])})
        if (not re.fullmatch("[0-9a-f]{16}", link.bridge_id) or not _NUMBER.fullmatch(link.light_id)
                or link.light_id in ALL_LIGHT_IDS or not re.fullmatch("[0-9a-f]{64}", link.tag)
                or not all(_uuid(x) for x in (link.device_id, link.resource_id, link.enrollment_id))
                or link.device_id == link.resource_id
                or type(link.max_points) is not int or not 2 <= link.max_points <= MAX_POINTS
                or "interpolated_palette" not in link.modes
                or tuple(m for m in GRADIENT_MODES if m in link.modes) != link.modes):
            raise ValueError("Invalid Hue assignment")
        return link


@dataclass(frozen=True, repr=False)
class _Fixture:
    light_id: str
    name: str
    light: dict
    tag: str | None
    bridge_id: str
    reachable: bool
    max_points: int
    modes: tuple[str, ...]

    @property
    def eligible(self) -> bool:
        device = self.light.get("owner")
        return bool(
            self.tag and self.max_points >= 2 and self.modes
            and _uuid(self.light.get("id"))
            and isinstance(device, dict) and device.get("rtype") == "device"
            and _uuid(device.get("rid")) and device["rid"] != self.light["id"]
        )

    def binding(self, enrollment_id: str) -> GradientBinding:
        if not self.eligible:
            raise ValueError("Unsupported device")
        return GradientBinding(
            self.bridge_id, self.light_id, self.light["id"], self.light["owner"]["rid"],
            self.tag, self.max_points, self.modes, enrollment_id,
        )

    def matches(self, link: GradientBinding) -> bool:
        return self.eligible and self.binding(link.enrollment_id) == link


class HueFixtures:
    """Discovery never enrolls, actuates, or publishes a device on its own.

    A role is a private durable authorization. The UI gets an opaque local
    generation token, never a bridge key, hardware serial or writable address.
    """

    def __init__(
        self, hue, v2, engine, boundary, *, load_setting, save_setting, travel_armed: Callable[[], bool],
    ) -> None:
        self._hue = hue
        self._v2 = v2
        self._engine = engine
        self._boundary = boundary
        self._load = load_setting
        self._save = save_setting
        self._travel_armed = travel_armed
        self._ready = False
        self._key = secrets.token_bytes(32)
        self._link: GradientBinding | None = None
        self._fire = gradient_effect.GradientEffect(self)

    async def restore(self) -> None:
        """Load only identity, even when hardware is temporarily unavailable."""
        try:
            link = GradientBinding.restore(await self._load(_SETTING))
            if link is not None:
                await self._fire.restore(link)
                self._install(link)
            self._ready = True
        except Exception:
            logger.warning("Hue assignment could not be verified. Discovery controls disabled.")

    def _install(self, link: GradientBinding | None) -> None:
        self._key = secrets.token_bytes(32)
        self._link = link
        self._hue.set_power_fixture((link.light_id, link.tag, link.bridge_id) if link else None)
        self._engine.bind_bedroom_gradient(link, self if link else None)

    @property
    def secure(self) -> bool:
        return bool(
            self._hue.connected and self._hue.secure and self._v2.connected and self._v2.secure
            and self._hue.bridge_id and self._hue.bridge_id == self._v2.bridge_id
        )

    def current(self, binding: GradientBinding) -> bool:
        return bool(
            self._ready and binding is not None and binding is self._link
            and self._engine.bedroom_gradient_binding is binding
            and self.secure and self._hue.bridge_id == binding.bridge_id
        )

    def _token(self, identity: dict) -> str:
        value = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
        return hmac.digest(self._key, value, "sha256").hex()

    def _candidate_token(self, item: _Fixture) -> str:
        if item.eligible:
            return self._token(item.binding("candidate").record())
        return self._token({"unassigned": item.light_id, "resource": item.light.get("id")})

    def _unlink_token(self, link: GradientBinding) -> str:
        # A local recovery handle must never authorize a light command,
        # even after the bridge comes back online.
        return self._token({"unlink": link.record()})

    def selected(self, token: str) -> GradientBinding | None:
        link = self._link
        if self._ready and link and hmac.compare_digest(token, self._token(link.record())):
            return link
        return None

    async def _scan(self) -> dict[str, _Fixture]:
        if not self._ready or not self.secure:
            raise RuntimeError("Hue unavailable")
        bridge, client = self._hue._bridge, self._v2._client
        bridge_id = self._hue.bridge_id
        v1, rows = await asyncio.gather(
            self._hue.discovery_inventory(), self._v2.light_resources(),
        )
        if (not self.secure or self._hue.bridge_id != bridge_id or self._hue._bridge is not bridge
                or self._v2._client is not client):
            raise RuntimeError("Hue changed during discovery")
        by_ref = {row["id_v1"]: row for row in rows if row.get("id_v1")}
        tags = Counter(fixture_tag(row) for row in v1.values())
        inventory = {}
        for number, row in v1.items():
            if number in ALL_LIGHT_IDS or not _NUMBER.fullmatch(number):
                continue
            light = by_ref.get(f"/lights/{number}", {})
            tag = fixture_tag(row)
            name = row.get("name")
            state = row["state"]
            maximum, modes = capabilities(light)
            view = observed(light)
            reachable = bool(
                state.get("reachable") is True and type(state.get("on")) is bool
                and view["on"] is state["on"] and view["brightness"] is not None
                and light.get("mode") == "normal"
            )
            inventory[number] = _Fixture(
                number, (name.strip()[:100] if isinstance(name, str) else "") or f"Light {number}",
                light, tag if tags[tag] == 1 else None, bridge_id, reachable, maximum, modes,
            )
        return inventory

    async def report(self) -> dict:
        version = self._key
        try:
            fixtures = await self._scan()
            if version is not self._key:
                raise RuntimeError("Assignment changed")
        except Exception:
            unavailable = {"status": "unavailable", "secure": self.secure, "fixtures": [], "missing": False}
            if self._ready and self._link is not None and version is self._key:
                unavailable["unlink_token"] = self._unlink_token(self._link)
            return unavailable
        link = self._link
        missing = link is not None
        items = []
        for item in sorted(fixtures.values(), key=lambda f: int(f.light_id)):
            bound = link is not None and item.matches(link)
            if bound:
                missing = False
            items.append({
                "token": self._token(link.record()) if bound else self._candidate_token(item),
                "id": item.light_id, "name": item.name, "role": "bedroom_gradient" if bound else None,
                "eligible": item.eligible and (bound or link is None), "reachable": item.reachable,
                "max_points": item.max_points, "modes": list(item.modes),
                "manual": bound and self._engine.bedroom_gradient_manual(link),
                **observed(item.light if item.reachable else {}),
            })
        if missing:
            items.insert(0, {
                "token": self._token(link.record()), "id": link.light_id, "name": "Bedroom Gradient",
                "role": "bedroom_gradient", "eligible": False, "reachable": False,
                "max_points": link.max_points, "modes": list(link.modes),
                "manual": self._engine.bedroom_gradient_manual(link), **observed({}),
            })
        return {"status": "ready", "secure": True, "fixtures": items, "missing": missing}

    async def assign(self, token: str, enabled: bool, *, context_valid: Callable[[], bool]) -> str:
        if not self._ready:
            return "unavailable"
        version = self._key
        if enabled:
            if self._link is not None:
                return "changed"
            try:
                fixtures = await self._scan()
            except Exception:
                return "unavailable"
            match = next((
                f for f in fixtures.values()
                if f.eligible and hmac.compare_digest(token, self._candidate_token(f))
            ), None)
            if not match:
                return "changed"
            if not match.reachable:
                return "unavailable"
            next_link = match.binding(str(uuid4()))
        else:
            if self._link is None or (
                self.selected(token) is None
                and not hmac.compare_digest(token, self._unlink_token(self._link))
            ):
                return "changed"
            next_link = None

        async def commit():
            async with self._boundary.serialized():
                if (version is not self._key or not self._ready
                        or (next_link and (not self.secure or next_link.bridge_id != self._hue.bridge_id))):
                    return "changed"
                if not context_valid() or self._boundary.authority._closed:
                    return "denied"
                retiring = self._link if next_link is None and self.gradient_effect_pending(self._link) else None
                if retiring is not None:
                    if not await self._fire.safe_to_unlink(retiring):
                        return "unavailable"
                    if version is not self._key or not context_valid() or self._boundary.authority._closed:
                        return "denied"
                # The settings store is the commit point. Cancellation cannot
                # leave a persisted assignment and a different live one.
                try:
                    await self._save(_SETTING, next_link.record() if next_link else {})
                except Exception:
                    try:
                        stored = GradientBinding.restore(await self._load(_SETTING))
                    except Exception:
                        self._ready = False
                        return "uncertain"
                    if stored != next_link:
                        if stored != self._link:
                            self._ready = False
                        return "uncertain"
                self._install(next_link)
                if retiring is not None:
                    await self._fire.withdraw(retiring)
                return "acknowledged"

        return await settle_lighting_io(commit())

    async def _target(self, link: GradientBinding) -> _Fixture | None:
        if not self.current(link):
            return None
        row = (await self._scan()).get(link.light_id)
        if not row or not row.reachable or not row.matches(link) or not self.current(link):
            return None
        return row

    async def get_light(self, binding: GradientBinding) -> dict | None:
        try:
            item = await self._target(binding)
            if not item:
                return None
            self._fire.observe_handoff(binding, item.light)
            state = observed(item.light)
            return {
                "id": binding.light_id, "light_id": binding.light_id, "reachable": True,
                "on": state["on"], "bri": max(1, round(state["brightness"] * 254 / 100)),
            }
        except Exception:
            return None

    def gradient_effect_pending(self, binding: GradientBinding) -> bool:
        return self._fire.pending(binding)

    def gradient_effect_interrupted(self, binding: GradientBinding) -> bool:
        return self._fire.interrupted(binding)

    async def gradient_effect_status(self, binding: GradientBinding, *, bri=None) -> str | None:
        return await self._fire.observed(binding, bri=bri)

    async def set_gradient_effect(self, binding: GradientBinding, effect: str, *, bri=None) -> bool:
        return await self._fire.write(binding, effect, bri=bri)

    async def release_gradient_effect(self, binding: GradientBinding, current: Callable[[], bool]) -> bool:
        return await self._fire.release(binding, current)

    async def set_light(self, binding: GradientBinding, state: dict, *, track_off_ack: bool = False) -> bool:
        """One serialized native command, subject to the original owner's final veto."""
        guard = lighting_write_validator.get()
        accept = getattr(guard, "accept_command", None)
        boundary = self._boundary
        if not callable(accept) or not boundary.held_by_current_task or not self.current(binding):
            return False
        # Travel can be armed before Away finishes saving. Only a shutdown
        # command may pass in that gap, even for a previously planned mode.
        def permitted():
            return self.current(binding) and (
                state.get("on") is False or self._travel_armed() is False
            )

        try:
            if not permitted():
                return False
            item = await self._target(binding)
            if not item:
                return False
            self._fire.observe_handoff(binding, item.light)
            payload = clip_payload(state, item.light)
            off = state.get("on") is False
            if not off and self.gradient_effect_pending(binding):
                # Even a manual palette can be accepted under a running effect.
                # Release it first, then prove the target and owner again.
                if not await self.release_gradient_effect(binding, guard):
                    return False
                item = await self._target(binding)
                if not item or (gradient_effect.status(item.light) != "no_effect"
                                and not gradient_effect.foreign_effect(item.light)):
                    return False
                payload = clip_payload(state, item.light)
            if not off and ("effects" in item.light or "effects_v2" in item.light):
                # A foreign or uncertain effect is not ours to stop, nor may
                # an automated fallback claim a color underneath it.
                lease = getattr(guard, "dispatch_lease", None)
                manual = (
                    getattr(lease, "producer", None) == "websocket_manual"
                    and not lease.intent_only
                    and tuple(k for k, _ in lease.light_generations) == (binding.light_id,)
                )
                if not manual and gradient_effect.status(item.light) != "no_effect":
                    return False
            allowed, snapshot = boundary.validate_dispatch(guard)
            if (not allowed or not boundary.dispatch_snapshot_valid(snapshot)
                    or not permitted() or accept() is None):
                return False
            power = "on" in state
            tracked = None
            if power:
                tracked = self._hue.begin_power_write(
                    self._hue._bridge, int(binding.light_id), state, track_off_ack=track_off_ack,
                )
            acknowledged = False
            try:
                reply = await self._v2._client.put(f"/light/{binding.resource_id}", json=payload)
                acknowledged = reply.status_code == 200 and _write_acknowledged(
                    reply.json(), binding.resource_id, "light",
                )
            finally:
                if power:
                    self._hue.finish_power_write(tracked, acknowledged)
            if off and acknowledged and self.gradient_effect_pending(binding):
                # Off always goes first. Never condition its ACK on cleanup.
                await self._fire.release(binding, guard, dark_only=True)
            return acknowledged and permitted()
        except Exception:
            # Unconfirmed writes must not cause retries, expose raw exceptions
            # to telemetry, or publish a claimed state.
            return False
