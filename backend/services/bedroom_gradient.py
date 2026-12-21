"""One explicitly enrolled bedside light, outside the six static Hue roles.

The adapter verifies the live resource and projects native CLIP commands. It
must consume lighting_write_validator.accept_command on-loop at submission.
Only an exact, still-current ACK advances a command cache or a user hold.
"""
from __future__ import annotations

import asyncio
import colorsys
import hashlib
import json
import logging
import re
import time
from contextvars import Context, ContextVar, Token
from copy import copy
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from backend.services.automation_constants import SCREEN_SYNC_FRESH_SECONDS, SOURCE_STALE_SECONDS
from backend.services.effect_manager import mode_accent_lease
from backend.services.light_state_calculator import ALL_LIGHT_IDS, MODE_TRANSITION_TIME
from backend.services.lighting_transition_boundary import settle_lighting_io
from backend.services.ws_manual_light_guard import ManualLightDispatch, dispatch_manual_light

logger = logging.getLogger("home_hub.automation")

# Quiet room accents. Only a verified monitor decision can use the Desk
# envelope. There is no room-wide brightness/lux uplift for this fixture.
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


def ambient_state(mode: str, period: str, multiplier: float, *, desk=False) -> dict | None:
    """Static baseline. Watching stays dark unless Desk is independently proven."""
    if mode == "general":
        mode = "idle"
    if mode not in _LEVELS and mode not in {"watching", "sleeping"}:
        return None
    if period not in _PERIODS:
        return None
    index = _PERIODS[period]
    command = {"on": False, "transitiontime": MODE_TRANSITION_TIME[mode]}
    if desk and mode in {"gaming", "watching", "working"}:
        # Right bezel, position C. 38/254 is the owner's 15% reference.
        level = _desk_ceiling(period, multiplier)
        command.update(on=True, bri=level if mode == "working" else max(1, round(level * 0.8)))
        if mode == "gaming":
            command["gradient"] = ("#DF875E", "#9778B2")
        else:
            command["ct"] = (333, 370, 400, 425)[index]
        return command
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


# Coarse palette changes, never a high-rate bridge stream. The desktop
# normally posts once per 2.5s. Keep at most one native update per 2s.
_MIN_FRAME_INTERVAL = 2.0


def _desk_ceiling(period, multiplier):
    ceiling = (38, 38, 30, 22)[_PERIODS[period]]
    return max(1, min(ceiling, round(ceiling * multiplier)))


# Only fresh media gets the wider range. Static activation, Working and
# stale-frame fallback retain the quiet Desk levels. Percentages on 1..254
# are 35–55, 20–35, 12–22 and 8–15 in schedule order.
_MEDIA_BOUNDS = ((89, 140), (51, 89), (30, 56), (20, 38))


def _media_bounds(period, multiplier, *, mode):
    low, high = _MEDIA_BOUNDS[_PERIODS[period]]
    if mode == "gaming" and period == "day":
        low = 107  # 42% before owner dimming. Watching keeps its 35% floor.
    elif mode == "gaming" and period == "evening":
        low, high = 81, 114  # 32-45% before owner dimming.
    scale = max(0, min(1, multiplier))
    return max(1, round(low * scale)), max(1, round(high * scale))


def _accent_bounds(period, multiplier, mode, highlight):
    low, high = _media_bounds(period, multiplier, mode=mode)
    if highlight is not True or period == "day":
        return low, high
    # Sustained local color. Preserve owner dimming, including below one percent.
    limits = {
        "gaming": {"evening": 107, "night": 61, "late_night": 43},
        "watching": {"evening": 81, "night": 53, "late_night": 38},
    }
    target = max(1, round(limits[mode][period] * max(0, min(1, multiplier))))
    return target, target


def _valid_bands(bands):
    return type(bands) is tuple and 2 <= len(bands) <= 5 and all(
        type(rgb) is tuple and len(rgb) == 3
        and all(type(n) is int and 0 <= n <= 255 for n in rgb)
        for rgb in bands
    )


def _gaming_color(rgb):
    """Increase saturation at fixed hue and peak, before temporal smoothing."""
    peak = max(rgb)
    spread = peak - min(rgb)
    if peak < 18 or spread <= 8:
        return rgb
    hue, saturation, _ = colorsys.rgb_to_hsv(*(channel / 255 for channel in rgb))
    if saturation <= 0.12 or saturation >= 0.90:
        return rgb

    # Blend the gain at hue boundaries so small scene changes stay quiet.
    degrees = hue * 360
    cool = max(0, min(1, (degrees - 55) / 35, (345 - degrees) / 35))
    violet = max(0, min(1, (degrees - 240) / 20, (320 - degrees) / 20))
    gain = 0.15 + 0.25 * cool + 0.10 * violet
    weight = min(1, (saturation - 0.12) / 0.13, (spread - 8) / 12)
    scale = min(1 + gain * weight, 0.90 / saturation)
    return tuple(round(peak - (peak - channel) * scale) for channel in rgb)


def _quiet_step(before, after, gaming):
    old = bytes.fromhex(before[1:])
    new = bytes.fromhex(after[1:])
    delta = max(abs(a - b) for a, b in zip(old, new))
    if delta >= 8:
        return False
    # At low RGB levels a small step can carry a large hue change. Hue uses
    # chromaticity separately from the dimmer. Ignore tiny jitter and changes
    # in scale alone, but let a sustained Gaming transition finish.
    if not gaming or delta < 3:
        return True
    a, b = max(old), max(new)
    return all(10 * abs(x * b - y * a) <= a * b for x, y in zip(old, new))


def _palette(bands, capacity, bounds, prior, *, gaming=False):
    """Fit top-down screen bands to the actual lamp. Its last stop is upper."""
    count = min(len(bands), capacity)
    stops = []
    previous = prior.get("gradient", ())
    luminance = 0
    for i in range(count):
        r, g, b = bands[-1 - round(i * (len(bands) - 1) / (count - 1))]
        luminance += (3 * r + 6 * g + b) / 10
        # The lamp has a single dimmer. Avoid black chromaticity and keep
        # dark bands softly warm instead of amplifying near-black noise.
        color = (r, g, b)
        if max(color) < 18:
            color = (88, 66, 48)
        elif gaming:
            color = _gaming_color(color)
        if len(previous) == count:
            old = bytes.fromhex(previous[i][1:])
            color = tuple(a + max(-56, min(56, round((b - a) * .45))) for a, b in zip(old, color))
        stops.append("#%02X%02X%02X" % color)

    floor, ceiling = bounds
    goal = round(floor + (ceiling - floor) * luminance / (count * 255))
    baseline = prior.get("bri", goal)
    level = max(floor, min(ceiling, baseline + max(-4, min(4, goal - baseline))))
    if ("on" not in prior and len(previous) == count and abs(level - baseline) <= 1
            and floor <= baseline <= ceiling and all(
                _quiet_step(x, y, gaming) for x, y in zip(previous, stops)
            )):
        return prior
    # Screen content can never power a dark lamp back on.
    return {"gradient": tuple(stops), "bri": level, "transitiontime": 15}


# Nominal gradient brightness in Hue units, before owner dimming.
_HEARTH_LEVELS = {"day": 254, "evening": 241, "night": 229, "late_night": 216}


def _hearth_palette(bands, capacity, multiplier, period):
    """Keep the bottom scene color and put ember-to-orange above the bezel."""
    bottom = _palette(bands, capacity, (1, 1), {}, gaming=True)["gradient"][0]
    # Native order runs from the desk up. Use a short Bridge fade instead
    # of blending blue into amber across several separate screen reports.
    warm = ("#FF5108", "#FF790E", "#FF8B16", "#FF6708")
    count = min(5, capacity)
    return {
        "gradient": (bottom, *warm[5-count:]),
        "bri": max(1, round(_HEARTH_LEVELS[period] * min(1, max(0, multiplier)))),
        "transitiontime": 8,
    }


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


@dataclass(frozen=True)
class _DeskReceipt:
    owner: tuple
    period: str
    frame_at: float | None
    command: dict
    lease: Any
    activated: bool
    release_only: bool = False
    valheim_fire: bool = False
    # Original frame time and requested level, never proof of a successful PUT.
    native_request: tuple[float, int] | None = None


@dataclass(eq=False)
class _Fixture:
    """One immutable enrollment epoch as seen by the shared manual dispatcher."""
    owner: BedroomGradient
    binding: Any
    adapter: Any
    identity: str
    last_command: dict | None = None
    latest_at: float = float("-inf")
    attempt_at: float = float("-inf")
    pending: object | None = None
    missed_activation: Callable | None = None
    fire_timer: asyncio.TimerHandle | None = None
    fire_owner: tuple | None = None

    @property
    def stopped_fire_owner(self):
        # Only a submitted Fire can be interrupted. Bind the veto to its
        # original owner, not to the frame or timer which discovered the stop.
        interrupted = getattr(self.adapter, "gradient_effect_interrupted", None)
        if self.fire_owner is not None and callable(interrupted) and interrupted(self.binding) is True:
            return self.fire_owner
        return None

    def fire_pending(self):
        pending = getattr(self.adapter, "gradient_effect_pending", None)
        return callable(pending) and pending(self.binding) is True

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
        self._desk: _DeskReceipt | None = None
        self._timer: asyncio.TimerHandle | None = None
        self._releases: set[asyncio.Task] = set()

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
            self._desk = None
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

    def _desktop_desk(self, mode):
        """Independently require a live desktop Activity and its real camera."""
        engine = self.engine
        presence = engine._presence_fusion
        if engine._scheduled_game_lighting():
            return mode is not None and engine.scheduled_desk_mode() == mode
        if (mode not in {"watching", "gaming", "working"} or engine.current_mode != mode
                or engine.mode_source != "process" or engine._mode_source_key != "process:desktop"
                or presence is None or presence.latest_zone(max_age_s=8) != "desk"):
            return False
        decision = engine._resolve_desk_process_authority(engine._now(), engine._desk_authority_state)
        return decision.disposition == "desk" and decision.selection == (mode, "process:desktop")

    def _bounded_guard(self, physical, period, frame_at=None):
        """Never extend either the Desk or the original semantic deadline."""
        guard = copy(physical.acceptance_guard)
        anchor = time.monotonic()
        now = self.engine._now()
        semantic = self.engine._last_process_semantic_by_device["desktop"]
        remaining = SOURCE_STALE_SECONDS - (now - semantic.received_at).total_seconds()
        guard.deadline = min(guard.deadline, anchor + remaining)
        cutoff = guard.conflict_not_after or float("inf")
        if frame_at is not None:
            cutoff = min(cutoff, frame_at + SCREEN_SYNC_FRESH_SECONDS)
        for seconds, later in self.engine._watching_period_edges(now, period):
            if later != period:
                cutoff = min(cutoff, anchor + seconds)
        guard.conflict_not_after = cutoff
        return guard

    def _owner(self):
        engine = self.engine
        # A scheduled Desk has its own media intent under the room owner.
        mode = engine.scheduled_desk_mode() if engine._scheduled_game_lighting() else engine.current_mode
        return (engine._mode_transition_revision, mode, engine.current_game, engine.current_mode)

    def _receipt(self, fixture, *, release=False):
        """An acknowledged accent is never a new grant to power the lamp."""
        receipt = self._desk
        if (fixture is not self.fixture or receipt is None or receipt.owner != self._owner()
                or (receipt.release_only and (not release or fixture.last_command is not None))
                or (not receipt.release_only and receipt.command is not fixture.last_command)):
            return None
        authority = self.boundary.authority
        with authority.publication_gate():
            return receipt if authority._valid_raw(receipt.lease) else None

    def _frame_allowed(self, fixture, mode):
        engine = self.engine
        return (
            fixture.connected and not self.is_manual(fixture.binding)
            and engine.enabled and not engine.is_dnd_active() and engine.house_state == "home"
            and not engine._lighting_output_suppressed() and not engine._host_return_hold
            and not engine._away_hold and not engine._active_effect_name
            and not engine._gaming_scene_transition_pending and not engine._gaming_scene_override
            and not engine._active_scene_override_key and self._desktop_desk(mode)
        )

    def capture(self, *, source, mode, bands, foreground, accepted_at, context_valid,
                highlight=False, valheim_fire=False):
        """Reserve one desktop observation before any other lamp can await IO."""
        fixture = self.fixture
        if (fixture is None or source != "desktop" or mode not in {"watching", "gaming"}
                or self._owner()[1] != mode or type(accepted_at) not in (int, float)
                or not 0 <= time.monotonic() - accepted_at < SCREEN_SYNC_FRESH_SECONDS
                or accepted_at < fixture.latest_at):
            return None
        # Even a pause/Alt+Tab supersedes pending work. It cannot renew an
        # acknowledged palette or lend its timing to a previous frame.
        fixture.latest_at = accepted_at
        ticket = fixture.pending = object()
        if (foreground is not True or not _valid_bands(bands)
                or accepted_at - fixture.attempt_at < _MIN_FRAME_INTERVAL
                or not _trusted(context_valid) or not self._frame_allowed(fixture, mode)):
            return None
        # Only a completed static Desk decision can activate this lamp.
        # A power-free frame that races that decision must not revoke its
        # still-pending On, even if the lamp was lit under a different owner.
        previous = self._receipt(fixture, release=True)
        if previous is None or not previous.activated:
            return None
        engine = self.engine
        owner = self._owner()
        period = engine._get_time_period()
        physical = engine._capture_desk_physical_validator(manual_comfort=engine._scheduled_game_lighting())
        if not physical or not physical() or physical.acceptance_guard is None:
            return None
        cutoff = accepted_at + SCREEN_SYNC_FRESH_SECONDS
        guard = self._bounded_guard(physical, period, accepted_at)
        lid = fixture.binding.light_id
        lease = self.boundary.authority.issue("bedroom_gradient_frame", [lid])
        multiplier = engine._mode_brightness.get(mode, 1.0)
        bounds = _accent_bounds(period, multiplier, mode, highlight)
        prior = previous.command if not previous.release_only and previous.period == period else {}
        hearth = (
            valheim_fire is True and period in _HEARTH_LEVELS
            and mode == engine.current_mode == "gaming"
            and engine.current_game in (None, "valheim")
        )
        if hearth:
            state = _hearth_palette(bands, fixture.binding.max_points, multiplier, period)
        else:
            # Release to the current picture on the first ordinary frame.
            state = _palette(bands, fixture.binding.max_points, bounds,
                             {} if previous.valheim_fire else prior, gaming=mode == "gaming")
        used = False

        def allowed():
            return (
                accepted_at <= time.monotonic() < cutoff and fixture.pending is ticket
                and owner == self._owner() and engine._get_time_period() == period
                and multiplier == engine._mode_brightness.get(mode, 1.0)
                and _trusted(context_valid) and physical(frame_guard=guard)
                and self._frame_allowed(fixture, mode)
                and engine.validate_lighting_lease(lease, expected_mode=owner[3])
            )

        async def submit():
            nonlocal used
            if used:
                return False
            used = True
            return await self._write(
                fixture, state, lease, allowed, physical=physical,
                desk=(owner, period, accepted_at), guard=guard, valheim_fire=hearth,
            )

        # The edge lamps keep strict source identity. They cannot borrow the
        # gradient's one-refresh allowance or extend its observation lifetime.
        def support_live():
            return (
                fixture is self.fixture and owner == self._owner()
                and engine._get_time_period() == period and _trusted(context_valid)
                and engine._mode_brightness.get(mode, 1.0) == multiplier
                and self._frame_allowed(fixture, mode)
            )

        def support_current():
            return fixture.pending is ticket and physical() and support_live()

        submit.valheim_fire = hearth
        submit.support_live = support_live
        submit.support_current = support_current
        submit.support_guard = copy(guard)
        return submit

    def recover_fire(self):
        """Schedule one bounded cleanup sequence for a restored obligation."""
        fixture = self.fixture
        if fixture and fixture.fire_timer is None and fixture.fire_pending():
            self._schedule_stop(fixture, 10)

    def _watch_fire(self, fixture, frame_at):
        self._schedule_stop(fixture, max(0, frame_at + SCREEN_SYNC_FRESH_SECONDS - time.monotonic()))

    def _schedule_stop(self, fixture, delay, remaining=(10, 30, 60)):
        # Cleanup survives a lost ACK, lease replacement or a stale room plan.
        # It can only stop this exact enrollment's marked effect, never set
        # color or power. An older timer must not end a newer confirmation.
        if fixture.fire_timer is not None:
            fixture.fire_timer.cancel()

        def expire():
            if fixture is not self.fixture or fixture.fire_timer is not timer:
                return
            task = asyncio.create_task(self._end_fire(fixture, timer, remaining))
            self._releases.add(task)
            task.add_done_callback(self._releases.discard)

        timer = asyncio.get_running_loop().call_later(delay, expire, context=Context())
        fixture.fire_timer = timer

    async def _end_fire(self, fixture, timer, remaining=()):
        def current():
            return (fixture is self.fixture and fixture.fire_timer is timer
                    and fixture.connected and not self.boundary.authority._closed
                    and not self.engine._host_return_hold and not self.is_manual(fixture.binding))

        try:
            async with self.boundary.serialized():
                if not current() or not fixture.fire_pending():
                    return
                if not await fixture.adapter.release_gradient_effect(fixture.binding, current):
                    logger.warning("Bedroom Gradient effect release unconfirmed")
        except Exception:
            logger.warning("Bedroom Gradient effect release unavailable")
        finally:
            # Re-observe only our marker and live status. No replay of a saved
            # start, stop, power or color payload. An outage can outlast us.
            if (remaining and fixture is self.fixture and fixture.fire_timer is timer
                    and fixture.fire_pending() and not self.boundary.authority._closed
                    and not self.is_manual(fixture.binding)):
                self._schedule_stop(fixture, remaining[0], remaining[1:])

    def _arm(self, delay):
        if self._timer is not None:
            self._timer.cancel()
        # Do not inherit a mode composition, request, or worker authorization.
        loop = asyncio.get_running_loop()
        self._timer = loop.call_later(max(0, delay), self._wake, self._desk, context=Context())

    def _wake(self, origin):
        if self._desk is not origin:
            return
        self._timer = None
        task = asyncio.create_task(self._settle_desk(origin))
        self._releases.add(task)
        task.add_done_callback(self._releases.discard)

    def close(self):
        if self.fixture is not None and self.fixture.fire_timer is not None:
            self.fixture.fire_timer.cancel()
            self.fixture.fire_timer = None
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        self._desk = None
        return tuple(self._releases)

    def check_position(self):
        """A fresh contrary publication can darken only our own lamp."""
        if self._desk is not None and not self._desktop_desk(self._desk.owner[1]):
            self._arm(0)

    async def _settle_desk(self, origin=None):
        """Yield stale color once, without powering up or claiming a new owner."""
        fixture = self.fixture
        receipt = self._receipt(fixture, release=True) if fixture is not None else None
        if receipt is None or (origin is not None and receipt is not origin):
            return
        engine = self.engine
        mode = receipt.owner[1]
        period = engine._get_time_period()
        desk = self._desktop_desk(mode)
        now = time.monotonic()
        physical = engine._capture_desk_physical_validator(
            manual_comfort=engine._scheduled_game_lighting(),
        ) if desk else None
        if desk:
            if not physical or not physical() or physical.acceptance_guard is None:
                return
            guard = self._bounded_guard(physical, period)
            remaining = guard.deadline - now
            if receipt.frame_at is not None:
                remaining = min(remaining, receipt.frame_at + SCREEN_SYNC_FRESH_SECONDS - now)
            # No frame means static light. A fresh Desk can keep it,
            # but does not request another write at its inclusive cutoff.
            if remaining > 0 or receipt.frame_at is None:
                self._arm(max(0, remaining) + .001)
                return

        state = ambient_state(mode, period, engine._mode_brightness.get(mode, 1.0), desk=desk)
        if state["on"]:
            state.pop("on")
            state["bri"] = min(state["bri"], receipt.command["bri"])
            if receipt.frame_at is not None and desk:
                # Fade back from daylight levels as gently as a media frame.
                state["transitiontime"] = max(15, state["transitiontime"])

        def allowed():
            return (
                self._desk is receipt and receipt.owner == self._owner()
                and engine._get_time_period() == period and engine.enabled and not engine.is_dnd_active()
                and not engine._lighting_output_suppressed() and not engine._active_effect_name
                and not self.is_manual(fixture.binding) and self._desktop_desk(mode) == desk
                and (not desk or physical())
                and engine.validate_lighting_lease(receipt.lease, expected_mode=receipt.owner[3])
            )

        await self._write(
            fixture, state, receipt.lease, allowed, physical=physical,
            desk=(receipt.owner, period, None) if desk else None, guard=guard if desk else None,
        )

    async def on_desk_observation(self, reading):
        """Only a new camera decision can complete an unsent media activation."""
        fixture = self.fixture
        if fixture is None or fixture.missed_activation is None:
            return
        if getattr(reading, "source", None) == "desktop":
            await fixture.missed_activation(reading)

    def plan(self, mode, period, physical, *, owner_accent_off=False):
        """Capture once before asynchronous room composition. Never adopt a newer fixture."""
        # Independent tasks can inherit context but own their own decision.
        origin = self._decision.get()
        if origin is not None and origin[0] is asyncio.current_task() and origin[1] is not self.epoch:
            return None
        engine, fixture = self.engine, self.fixture
        if fixture is None or not fixture.connected or self.is_manual(fixture.binding):
            return None
        desk = bool(
            mode in {"gaming", "watching", "working"} and physical is not None
            and getattr(physical, "acceptance_guard", None) is not None
            and self._frame_allowed(fixture, mode) and physical()
        )
        previous = self._receipt(fixture, release=True)
        if (desk and previous is not None and previous.activated and previous.period == period
                and (previous.release_only if previous.frame_at is None
                     else 0 <= time.monotonic() - previous.frame_at < SCREEN_SYNC_FRESH_SECONDS)):
            # An unchanged heartbeat must not fight ongoing content. The
            # exact receipt yields independently when its capture expires.
            return None
        multiplier = engine._mode_brightness.get(mode, 1.0)
        state = ambient_state(mode, period, multiplier, desk=desk)
        if state is None:
            return None
        desk_owner = self._owner()
        guard = self._bounded_guard(physical, period) if desk else None
        if desk and previous is not None and previous.activated and "on" not in previous.command:
            state.pop("on")
        explicit_off = owner_accent_off and mode in {"sleeping", "watching"} and state.get("on") is False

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
        fixture.missed_activation = None
        activation = (
            desk and mode in {"gaming", "watching"} and not engine._scheduled_game_lighting()
            and state.get("on") is True and (previous is None or not previous.activated)
        )

        def unchanged(check=physical):
            return not (
                self.fixture is not fixture or self.is_manual(fixture.binding)
                or suppressed()
                or engine._away_hold or engine._host_return_hold
                or (engine._mode_transition_revision, engine.current_mode) != owner
                or (check is not None and not check())
                or engine._get_time_period() != period
                or (desk and (desk_owner != self._owner() or not self._frame_allowed(fixture, mode)))
                or multiplier != engine._mode_brightness.get(mode, 1.0)
            )

        def interrupted():
            # A steady Desk does not produce another zone-change callback.
            # Remember only an unsent activation interrupted by one strictly
            # newer Desk face. Never replenish the original lease or cutoff.
            if not activation or physical() or not hasattr(physical, "desk_deadline"):
                return
            receipt = mode_accent_lease.get()
            continuity = copy(guard)
            if (receipt is None or receipt.light_generations != lease.light_generations
                    or not unchanged(lambda: physical(frame_guard=continuity))
                    or not continuity.current()):
                return
            anchor = engine._capture_mode_physical_validator()
            if anchor is None or not anchor() or not continuity.current():
                return

            async def decide(reading):
                # The interrupting report may itself still be finishing.
                # Consume only once, on the very next Desktop publication.
                if anchor() or engine._physical_context_source_reading("desktop") is not reading:
                    return
                fixture.missed_activation = None
                if not anchor(frame_guard=continuity) or not continuity.current():
                    return
                fresh = engine._capture_mode_physical_validator()
                if (fresh is None or not unchanged(fresh)
                        or engine._physical_context_source_reading("desktop") is not reading):
                    return
                target = ambient_state(mode, period, multiplier, desk=True)

                def allowed():
                    return (
                        engine._now() <= physical.desk_deadline and unchanged(fresh)
                        and engine.validate_lighting_lease(receipt, expected_mode=owner[1])
                    )

                await self._write(
                    fixture, target, receipt, allowed, physical=fresh,
                    desk=(desk_owner, period, None), guard=continuity,
                )

            fixture.missed_activation = decide

        async def apply():
            receipt = mode_accent_lease.get()
            if receipt is None or receipt.light_generations != lease.light_generations:
                return False

            def allowed():
                return unchanged() and engine.validate_lighting_lease(receipt, expected_mode=owner[1])

            def confirmed():
                # Only after an admitted, ACKed On. No replacement reading
                # ever supplies permission to send that original power command.
                return unchanged(lambda: physical() or physical(frame_guard=guard)) and (
                    engine.validate_lighting_lease(receipt, expected_mode=owner[1])
                )

            return await self._write(
                fixture, state, receipt, allowed, physical=physical,
                boot_check=unchanged if mode in {"general", "idle"} else None,
                desk=(desk_owner, period, None) if desk else None, guard=guard,
                interrupted=interrupted if activation else None,
                confirmed=confirmed if activation else None,
            )

        apply.interrupted = interrupted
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

    async def _write(self, fixture, state, lease, allowed, *, physical=None, away=False,
                     boot_check=None, desk=None, guard=None, interrupted=None, confirmed=None,
                     valheim_fire=False):
        authority = self.boundary.authority
        lid = fixture.binding.light_id
        guard = guard or getattr(physical, "acceptance_guard", None)
        accepted = False

        def current(*, check=allowed):
            return (
                fixture.connected and check() and authority.valid(lease)
                and (guard is None or guard.current())
            )

        def accept_command():
            nonlocal accepted
            if accepted or not current():
                return None
            if guard is not None:
                receipt = guard.commit(authority, lease, lid, self.engine._state, True)
                accepted = receipt is not None
                if accepted and desk is not None and desk[2] is not None:
                    fixture.attempt_at = time.monotonic()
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
                prior_command = fixture.last_command
                previous = self._receipt(fixture, release=True)
                pending = fixture.fire_pending()
                dedup = not away and not pending and prior_command == state
                native = False
                start = getattr(fixture.adapter, "set_gradient_effect", None)
                if valheim_fire and fixture.stopped_fire_owner == desk[0]:
                    return False
                if pending and valheim_fire:
                    # A durable cleanup marker is not permission to adopt Fire.
                    # Require a later frame, the same live owner, and the exact
                    # submitted level, including after an interrupted receipt.
                    request = previous.native_request if previous is not None else None
                    if request is None or desk[2] <= request[0] or not callable(start):
                        return False
                    cutoff = request[0] + SCREEN_SYNC_FRESH_SECONDS
                    guard.conflict_not_after = min(guard.conflict_not_after, cutoff)
                    if not current():
                        return False
                    observed = await fixture.adapter.gradient_effect_status(fixture.binding, bri=request[1])
                    if observed != "fire" or not current() or not fixture.fire_pending():
                        return False
                    # Only an actual target change needs another guarded PUT.
                    native = dedup = request[1] == state["bri"]
                ack = False
                submitted = False

                async def send():
                    nonlocal ack, native, submitted
                    if valheim_fire and callable(start):
                        try:
                            native = ack = await start(fixture.binding, "fire", bri=state["bri"])
                        finally:
                            submitted = accepted and fixture.fire_pending()
                            if submitted:
                                fixture.fire_owner = desk[0]
                                self._watch_fire(fixture, desk[2])
                        # Never release a continuing Fire to a static fallback.
                        if pending or accepted or fixture.fire_pending() or not current():
                            return ack
                    ack = await fixture.set_light(lid, state)
                    return ack

                published = False
                try:
                    if not dedup:
                        await self.boundary.run_write(send, validator=current, light_ids=[lid])
                        if ack is not True or not accepted or not current(check=confirmed or allowed):
                            return False
                    with authority.publication_gate():
                        if not authority._valid_raw(lease) or (guard is not None and not guard.current()):
                            return False
                        if native:
                            # A fresh verified observation can repair an empty
                            # cache. It is not another physical mutation.
                            if not dedup or prior_command is None:
                                fixture.last_command = {"bri": state["bri"], "effect": "fire"}
                        elif not dedup:
                            fixture.last_command = None if away else state
                        if not dedup:
                            authority.invalidate([lid], intent=False)
                        self._desk = None
                        if desk is not None:
                            if desk[2] is not None and not valheim_fire:
                                fixture.fire_owner = None
                            self._desk = _DeskReceipt(
                                *desk, fixture.last_command, authority.issue("bedroom_gradient_return", [lid]),
                                valheim_fire=valheim_fire,
                                native_request=(desk[2], state["bri"]) if native else None,
                                activated=state.get("on") is True or (
                                    previous is not None and previous.activated
                                ),
                            )
                        published = True
                    if native:
                        self._watch_fire(fixture, desk[2])
                    if desk is not None:
                        deadline = guard.deadline
                        if desk[2] is not None:
                            deadline = min(deadline, desk[2] + SCREEN_SYNC_FRESH_SECONDS)
                        self._arm(deadline - time.monotonic() + .001)
                    return True
                finally:
                    if accepted and not published:
                        # Only a handback spends the original frame's lease.
                        # A Desk refresh during its ACK can keep the prior
                        # activation for a *new* frame, never the stale color.
                        keep_gaming = (
                            ack is True and desk is not None and desk[2] is None
                            and previous is not None and previous is self._desk
                            and previous.lease is lease and previous.activated
                            and previous.owner[1] == "gaming"
                            and _trusted(lambda: (
                                previous.owner == self._owner()
                                and self.engine._get_time_period() == desk[1]
                                and self._frame_allowed(fixture, "gaming")
                            ))
                        )
                        # A preflight rejection leaves the old timer intact.
                        # Any possible native mutation retires that exact cache.
                        with authority.publication_gate():
                            if self.fixture is fixture and fixture.last_command is prior_command:
                                fixture.last_command = None
                            if self.fixture is fixture and authority._valid_raw(lease):
                                self._desk = None
                                if desk is not None and desk[2] is not None and previous is not None:
                                    # Content can only retain the preceding
                                    # activation, never publish suspect color.
                                    end = previous.frame_at
                                    if end is None and ack is True:
                                        end = desk[2]
                                    self._desk = replace(
                                        previous, release_only=True, frame_at=end,
                                        native_request=(desk[2], state["bri"]) if submitted else None,
                                        command={"bri": min(previous.command["bri"], state["bri"])},
                                    )
                                elif desk is not None and state.get("on") is True and ack is True:
                                    # A late initial On may still require a
                                    # projector Off, but cannot admit frames.
                                    self._desk = _DeskReceipt(
                                        *desk, state, lease, activated=False, release_only=True,
                                    )
                                elif (desk is not None and ack is True and previous is not None
                                      and (previous.owner[1] == "watching" or keep_gaming)):
                                    # Consume the confirmed transition without
                                    # replay. Watching still owes its projector Off.
                                    self._desk = replace(
                                        previous, frame_at=None, release_only=True,
                                        command={"bri": state["bri"]},
                                    )
                                # No failed handback may rearm itself.
                                if self._desk is not None:
                                    self._arm(0)

        try:
            # Lock acquisition remains cancellable. run_write itself drains
            # an accepted transport call before the boundary can be released.
            result = await transaction()
            if not result and not accepted and interrupted is not None:
                interrupted()
            return result
        except Exception:
            # A failed accent must not interrupt established room or Away policy.
            logger.warning("Bedroom Gradient did not confirm its lighting command")
            return False
