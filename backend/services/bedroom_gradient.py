"""One explicitly enrolled bedside light, outside the six static Hue roles.

The adapter verifies the live resource and projects native CLIP commands. It
must consume lighting_write_validator.accept_command on-loop at submission.
Only an exact, still-current ACK advances a command cache or a user hold.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from contextvars import ContextVar, Token
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from backend.services.effect_manager import mode_accent_lease
from backend.services.light_state_calculator import ALL_LIGHT_IDS, MODE_TRANSITION_TIME
from backend.services.lighting_transition_boundary import settle_lighting_io
from backend.services.ws_manual_light_guard import ManualLightDispatch, dispatch_manual_light

logger = logging.getLogger("home_hub.automation")

# Conservative first calibration near the pillow and chair. No bright end
# stop, scene drift, live RGB sampling or room-wide brightness/lux uplift.
# Hue brightness is 1..254. Each column is also bounded after user scaling.
_PERIODS = {"day": 0, "evening": 1, "night": 2, "late_night": 3}
_LEVELS = {
    "idle": (0, 16, 9, 0),
    "working": (24, 20, 12, 6),
    "cooking": (0, 12, 7, 0),
    "social": (18, 20, 10, 5),
    "relax": (26, 22, 12, 6),
    "gaming": (28, 22, 13, 7),
    "pregameday": (16, 16, 9, 4),
    "gameday": (18, 18, 10, 5),
}
_STOPS = {
    "gaming": (("#907DB0", "#DCA079"), ("#AE737D", "#E79C61")),
    "relax": (("#EEA05C", "#C56C57"), ("#E99149", "#AD4939")),
}
_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
_RANGES = {"bri": (1, 254), "ct": (153, 500), "transitiontime": (0, 600)}


def ambient_state(mode: str, period: str, multiplier: float) -> dict | None:
    """Static accent only. Watching always leaves the projection wall dark."""
    if mode == "general":
        mode = "idle"
    if mode not in _LEVELS and mode not in {"watching", "sleeping"}:
        return None
    if period not in _PERIODS:
        return None
    index = _PERIODS[period]
    command = {"on": False, "transitiontime": MODE_TRANSITION_TIME[mode]}
    if mode not in _LEVELS or not _LEVELS[mode][index]:
        return command
    ceiling = (34, 26, 15, 8)[index]
    level = min(ceiling, max(1, round(_LEVELS[mode][index] * multiplier)))
    command.update(on=True, bri=level)
    if mode in _STOPS:
        command["gradient"] = _STOPS[mode][int(index >= 2)]
    else:
        command["ct"] = (325, 370, 420, 450)[index]
    return command


def _trusted(check) -> bool:
    try:
        return callable(check) and check() is True
    except Exception:
        return False


def _identity(binding) -> str:
    fields = (binding.bridge_id, binding.device_id, binding.resource_id,
              binding.light_id, binding.enrollment_id)
    if (
        not all(type(value) is str and value.strip() for value in fields)
        or not re.fullmatch("[1-9][0-9]*", binding.light_id)
        or binding.light_id in ALL_LIGHT_IDS
        or type(binding.max_points) is not int or binding.max_points < 2
        or type(binding.modes) is not tuple
        or not all(type(mode) is str and mode for mode in binding.modes)
    ):
        raise ValueError("Invalid bedroom fixture enrollment")
    # No raw bridge or device identifiers in the override setting.
    return hashlib.sha256(json.dumps(fields).encode()).hexdigest()


def _valid_command(state, binding) -> bool:
    if type(state) is not dict or not state or state.keys() - {
        "on", "bri", "ct", "transitiontime", "color", "gradient", "gradient_mode",
    }:
        return False
    if not ({"on", "bri", "ct", "color", "gradient"} & state.keys()):
        return False
    if "on" in state and type(state["on"]) is not bool:
        return False
    for field, (lo, hi) in _RANGES.items():
        if field in state and (type(state[field]) is not int or not lo <= state[field] <= hi):
            return False
    if len({"ct", "color", "gradient"} & state.keys()) > 1:
        return False
    if "gradient_mode" in state and (
        "gradient" not in state or type(state["gradient_mode"]) is not str
        or state["gradient_mode"] not in binding.modes
    ):
        return False
    if "gradient" in state:
        stops = state["gradient"]
        if type(stops) is not tuple or not 2 <= len(stops) <= min(5, binding.max_points):
            return False
    else:
        stops = (state["color"],) if "color" in state else ()
    return all(type(value) is str and _COLOR.fullmatch(value) for value in stops)


@dataclass(frozen=True)
class _Hold:
    identity: str
    stamp: datetime


@dataclass(eq=False)
class _Fixture:
    """One immutable enrollment epoch as seen by the shared manual dispatcher."""
    owner: BedroomGradient
    binding: Any
    adapter: Any
    identity: str
    last_command: dict | None = None

    @property
    def _transition_boundary(self):
        return self.owner.boundary

    @property
    def connected(self) -> bool:
        try:
            return (
                self.owner.fixture is self and self.adapter.current(self.binding) is True
                and self.owner.fixture is self
            )
        except Exception:
            return False

    def valid_request(self, light_id, state, *, individual):
        return (
            self.binding.light_id == light_id and _valid_command(state, self.binding)
            and (individual or (state.get("on") is False and not (state.keys() - {"on", "transitiontime"})))
        )

    async def ready(self, lease, context_valid):
        """A real request may establish static boot evidence, never force it."""
        engine = self.owner.engine
        effects = engine._effect_manager
        if effects.authority_known:
            return True
        if (
            not self.connected or not _trusted(context_valid)
            or not self._transition_boundary.authority.valid(lease)
            or not engine.enabled or engine.house_state not in {"home", "winding_down"}
            or engine._host_return_hold or engine._gaming_scene_transition_pending
            or engine._active_scene_override_key is not None or engine._gaming_scene_override is not None
        ):
            return False
        return await effects._observe_startup_static(effects.release_light_ids())

    async def get_light(self, light_id):
        if not self.connected or light_id != self.binding.light_id:
            return None
        reading = await self.adapter.get_light(self.binding)
        if (
            type(reading) is dict and reading.get("id") == light_id
            and type(reading.get("on")) is bool and self.connected
        ):
            return reading
        return None

    async def set_light(self, light_id, state, *, track_off_ack=False):
        if not self.connected or light_id != self.binding.light_id:
            return False
        options = {"track_off_ack": True} if track_off_ack else {}
        return await self.adapter.set_light(self.binding, state.copy(), **options)

    def mark_manual(self, *, acknowledged_owner_manual=False):
        # There is deliberately no replayable color, level or power target.
        # Effect, bulk, navigation and ScreenSync restoration stay six-only.
        self.last_command = None
        self.owner.hold = _Hold(self.identity, self.owner.now())
        self._transition_boundary.authority.invalidate(
            [self.binding.light_id], acknowledged_owner_manual=acknowledged_owner_manual,
        )


def pin_gradient_enrollment(engine) -> Token | None:
    """Limit delegated lighting in this task to the enrollment at decision entry."""
    role = getattr(engine, "_bedroom_gradient", None)
    if type(role) is not BedroomGradient:
        return None
    task = asyncio.current_task()
    origin = role._decision.get()
    if origin is not None and origin[0] is task:
        return None  # A nested call cannot refresh an earlier decision.
    return role._decision.set((task, role.epoch))


def release_gradient_enrollment(token: Token | None) -> None:
    if token is not None:
        token.var.reset(token)


class BedroomGradient:
    def __init__(self, engine):
        self.engine = engine
        self.boundary = engine.lighting_transition_boundary
        self.fixture: _Fixture | None = None
        self.epoch = object()
        self._decision: ContextVar[tuple[asyncio.Task, object] | None] = ContextVar(
            "bedroom_gradient_decision", default=None,
        )
        self.hold: _Hold | None = None

    def now(self):
        return self.engine._overrides._clock.utc_now().astimezone(timezone.utc)

    def bind(self, binding, adapter):
        """Synchronous enrollment publication, including removal and ABA."""
        prior = self.fixture
        replacement = None
        if binding is not None or adapter is not None:
            if binding is None or adapter is None:
                raise ValueError("A bedroom fixture needs both identity and adapter")
            identity = _identity(binding)
            if prior is not None and prior.binding is binding and prior.adapter is adapter:
                return
            replacement = _Fixture(self, binding, adapter, identity)
        changed = [f.binding.light_id for f in (prior, replacement) if f is not None]
        authority = self.boundary.authority
        with authority.publication_gate():
            self.fixture = replacement
            self.epoch = object()
            if self.hold and (replacement is None or self.hold.identity != replacement.identity):
                self.hold = None
            if changed:
                authority.invalidate(changed)

    def active(self, binding):
        return self.fixture is not None and self.fixture.binding is binding

    def is_manual(self, binding) -> bool:
        return bool(self.active(binding) and self.hold and not self.expired(self.hold))

    def expired(self, hold):
        return self.now() - hold.stamp > timedelta(hours=self.engine._override_timeout_hours)

    def clear(self, *, expired=False):
        if self.hold is None:
            if self.fixture is not None:
                self.fixture.last_command = None
            return
        self.hold = None
        if self.fixture is not None:
            self.fixture.last_command = None
            light_id = self.fixture.binding.light_id
            if expired:
                self.boundary.authority._record_override_expiry(light_id)
            else:
                self.boundary.authority.invalidate([light_id])

    def expire(self):
        if self.hold is not None and self.expired(self.hold):
            self.clear(expired=True)
            return True
        return False

    def save(self, payload):
        if self.hold is not None:
            payload["bedroom_gradient_hold"] = {
                "identity": self.hold.identity, "stamp_utc": self.hold.stamp.isoformat(),
            }

    def restore(self, payload):
        data = payload.get("bedroom_gradient_hold")
        if type(data) is not dict or self.hold is not None:
            return
        identity = data.get("identity")
        if type(identity) is not str or not re.fullmatch("[0-9a-f]{64}", identity):
            return
        if self.fixture is not None and self.fixture.identity != identity:
            return
        try:
            stamp = datetime.fromisoformat(data.get("stamp_utc"))
            if stamp.tzinfo is None:
                return
            hold = _Hold(identity, stamp.astimezone(timezone.utc))
        except (ValueError, TypeError, OverflowError):
            return
        if hold.stamp <= self.now() and not self.expired(hold):
            self.hold = hold

    async def dispatch(self, binding, state, context_valid, *, group=False, entry_lease=None):
        if not _trusted(context_valid) or not self.active(binding) or type(state) is not dict:
            return ManualLightDispatch("denied")
        return await dispatch_manual_light(
            self.engine, self.fixture, binding.light_id, state.copy(),
            context_valid=context_valid, owner_takeover=not group,
            allow_owner_manual_external_off=not group, entry_lease=entry_lease,
        )

    async def resume(self, binding, context_valid):
        original = self.hold
        fixture = self.fixture
        if not _trusted(context_valid) or not self.is_manual(binding):
            return ManualLightDispatch("denied")
        lid = binding.light_id
        authority = self.boundary.authority
        lease = authority.issue("bedroom_gradient_resume", [lid])

        def allowed(checkpoint):
            try:
                return (
                    self.fixture is fixture and fixture.connected and context_valid() is True
                    and self.engine.house_state in {"home", "winding_down"}
                    and self.engine.validate_lighting_lease(checkpoint, allow_manual=True)
                )
            except Exception:
                return False

        async def release():
            async with self.boundary.serialized():
                if not await fixture.ready(lease, context_valid):
                    return ManualLightDispatch("denied")
                if not allowed(lease) or self.hold is not original or self.expired(original):
                    return ManualLightDispatch("denied")
                self.clear()
                released = authority.issue("bedroom_gradient_resume", [lid])
                try:
                    await self.engine.persist_manual_light_ownership(raise_on_error=True)
                except Exception:
                    if self.fixture is fixture and self.hold is None and authority.valid(released):
                        self.hold = original
                        authority.invalidate([lid])
                    return ManualLightDispatch("uncertain")
                return ManualLightDispatch("acknowledged" if allowed(released) else "uncertain")

        return await settle_lighting_io(release())

    def plan(self, mode, period, physical, *, owner_accent_off=False):
        """Capture once before asynchronous room composition. Never adopt a newer fixture."""
        # Independent tasks can inherit context but own their own decision.
        origin = self._decision.get()
        if origin is not None and origin[0] is asyncio.current_task() and origin[1] is not self.epoch:
            return None
        engine, fixture = self.engine, self.fixture
        if fixture is None or not fixture.connected or self.is_manual(fixture.binding):
            return None
        state = ambient_state(mode, period, engine._mode_brightness.get(mode, 1.0))
        if state is None:
            return None
        explicit_off = owner_accent_off and mode in {"sleeping", "watching"} and state["on"] is False

        def suppressed():
            return engine._lighting_output_suppressed() or (
                not explicit_off and (not engine.enabled or engine.is_dnd_active())
            )

        if suppressed():
            return None
        owner = (engine._mode_transition_revision, engine.current_mode)
        if mode == "sleeping":
            producer = "bedroom_gradient_owner_sleep_off" if explicit_off else "bedroom_gradient_sleep"
        else:
            producer = "bedroom_gradient_owner_projection_off" if explicit_off else "bedroom_gradient_mode"
        lease = self.boundary.authority.issue(producer, [fixture.binding.light_id], gaming_apply=True)

        mode_accent_lease.set(lease)

        def unchanged():
            return not (
                self.fixture is not fixture or self.is_manual(fixture.binding)
                or suppressed()
                or engine._away_hold or engine._host_return_hold
                or (engine._mode_transition_revision, engine.current_mode) != owner
                or (physical is not None and not physical())
                or engine._get_time_period() != period
                or state != ambient_state(mode, period, engine._mode_brightness.get(mode, 1.0))
            )

        async def apply():
            receipt = mode_accent_lease.get()
            if receipt is None or receipt.light_generations != lease.light_generations:
                return False
            def allowed():
                return unchanged() and engine.validate_lighting_lease(receipt, expected_mode=owner[1])

            return await self._write(
                fixture, state, receipt, allowed, physical=physical,
                boot_check=unchanged if mode in {"general", "idle"} else None,
            )

        return apply

    async def away_off(self, binding, transitiontime, still_away):
        """One Off under the existing Away convergence budget, never a general override."""
        if not self.active(binding):
            return False
        fixture = self.fixture
        lease = self.boundary.authority.issue("bedroom_gradient_away", [binding.light_id])

        def allowed():
            return (
                self.engine._away_hold and self.engine._external_off_detected
                and still_away() is True and self.boundary.authority.valid(lease)
            )

        return await self._write(
            fixture, {"on": False, "transitiontime": transitiontime}, lease, allowed, away=True,
        )

    async def _write(self, fixture, state, lease, allowed, *, physical=None, away=False, boot_check=None):
        authority = self.boundary.authority
        lid = fixture.binding.light_id
        guard = getattr(physical, "acceptance_guard", None)
        accepted = False

        def current():
            return (
                fixture.connected and allowed() and authority.valid(lease)
                and (guard is None or guard.current())
            )

        def accept_command():
            nonlocal accepted
            if accepted or not current():
                return None
            if guard is not None:
                receipt = guard.commit(authority, lease, lid, self.engine._state, True)
                accepted = receipt is not None
                return receipt
            with authority.publication_gate():
                if not authority._valid_raw(lease):
                    return None
                accepted = True
                return object()

        current.accept_command = accept_command
        current.dispatch_lease = lease

        async def transaction():
            async with self.boundary.serialized():
                if boot_check is not None and not await fixture.ready(lease, boot_check):
                    return False
                if not current():
                    return False
                if not away and fixture.last_command == state:
                    return True
                # Lose stale dedup evidence before a potentially partial command.
                # There is no automatic retry or replay on an ambiguous receipt.
                fixture.last_command = None
                ack = await self.boundary.run_write(
                    lambda: fixture.set_light(lid, state), validator=current, light_ids=[lid],
                )
                if ack is not True or not accepted or not current():
                    return False
                with authority.publication_gate():
                    if not authority._valid_raw(lease) or (guard is not None and not guard.current()):
                        return False
                    if not away:
                        fixture.last_command = state
                    authority.invalidate([lid], intent=False)
                return True

        try:
            # Lock acquisition remains cancellable. run_write itself drains
            # an accepted transport call before the boundary can be released.
            return await transaction()
        except Exception:
            # A failed accent must not interrupt established room or Away policy.
            logger.warning("Bedroom Gradient did not confirm its lighting command")
            return False
