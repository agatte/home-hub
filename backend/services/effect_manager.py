"""Hue v2 dynamic-effect lifecycle.

Owns the active-effect target (name + light scope) and the stop/start
sequencing. Extracted from `automation_engine.py` so the engine can
focus on light-state application + orchestration.

The manager is stateful but I/O-only on the Hue v2 service — it never
reads light state and doesn't know about modes per se. Mode/period
resolution happens in `get_desired_effect`, which the engine calls
to get the target shape, and then passes back into `reconcile`.
"""

from __future__ import annotations

import asyncio
import logging
from contextvars import ContextVar
from typing import Any, Awaitable, Callable, Optional

from backend.services.light_state_calculator import (
    ALL_LIGHT_IDS,
    AUTOMATIC_EFFECT_LIGHT_IDS,
    EFFECT_AUTO_MAP,
)
from backend.services.lighting_transition_boundary import LightingTransitionBoundary
from backend.services.light_applicator import mode_physical_validator

logger = logging.getLogger("home_hub.automation.effects")

# A disjoint static fixture planned by the same Activity. The initiating
# task alone sees its own reconciliation handoff, never a concurrent one.
mode_accent_lease = ContextVar("homehub_mode_accent_lease", default=None)


WEATHER_EFFECT_MAP: dict[str, str] = {
    "thunderstorm": "sparkle",
    # Rain previously triggered candle as a weather overlay; removed
    # 2026-05-09 because candle was locking color state and bleeding into
    # other modes. Rainy weather no longer fires an automatic overlay.
    "snow": "opal",
}

WEATHER_SKIP_MODES = frozenset(
    ("social", "sleeping", "working", "cooking", "gaming", "watching")
)
WEATHER_EFFECT_SKIP_MODES = WEATHER_SKIP_MODES | frozenset(("relax",))


class EffectManager:
    """Owns the active Hue v2 effect target and the stop/start dance."""

    STOP_START_GUARD_SECONDS = 0.5

    def __init__(
        self,
        hue_v2,
        weather_service=None,
        transition_boundary: LightingTransitionBoundary | None = None,
    ) -> None:
        self._hue_v2 = hue_v2
        self._weather_service = weather_service
        self._transition_boundary = transition_boundary or LightingTransitionBoundary(
            None,
        )
        self._active_name: Optional[str] = None
        self._active_lights: Optional[list[str]] = None
        # False after process start: bridge state is unknown even though the
        # local active-name slot is empty. A successful release/start makes
        # the tracker authoritative and lets steady-state None reapplies no-op.
        self._tracker_known = False
        # A read-only boot recovery is permitted only before any effect or
        # scene mutation has been attempted in this manager's lifetime.
        self._startup_observation_pending = True

    @property
    def active_name(self) -> Optional[str]:
        return self._active_name

    @property
    def active_lights(self) -> Optional[list[str]]:
        return self._active_lights

    @property
    def authority_known(self) -> bool:
        """Whether local effect ownership has been reconciled with the bridge."""
        return self._tracker_known

    @property
    def transition_boundary(self) -> LightingTransitionBoundary:
        """Shared Hue serialization boundary used by all overlapping writers."""
        return self._transition_boundary

    async def _mutate(self, write, validator=None):
        self._startup_observation_pending = False
        try:
            return await self._transition_boundary.run_write(write, validator=validator)
        except asyncio.CancelledError:
            self._tracker_known = False
            raise

    async def _mutate_many(self, writes, validator=None):
        self._startup_observation_pending = False
        try:
            return await self._transition_boundary.write_many(
                writes, validator=validator,
            )
        except asyncio.CancelledError:
            self._tracker_known = False
            raise

    def _publish_transition_checkpoint(self, producer: str, light_ids=None, *, physical=None):
        authority = self._transition_boundary.authority
        guard = getattr(physical, "acceptance_guard", None)
        if guard is not None:
            authority.bind_source_gate(guard.source_context)
        if not authority.gaming_scope_current():
            return None
        accent = mode_accent_lease.get()
        if accent is not None and light_ids is None and producer in {"effect_reconcile", "scene_transition"}:
            # This transition itself revokes all leases. Carry only the
            # exact, still-current companion over that single publication.
            # No intervening owner or source can be adopted at completion.
            with authority.publication_gate():
                current = authority._valid_raw(accent)
                authority.invalidate()
                if current:
                    mode_accent_lease.set(authority.issue(
                        accent.producer, [lid for lid, _ in accent.light_generations], gaming_apply=True,
                    ))
        else:
            authority.invalidate(light_ids)
        return authority.issue(producer, light_ids, intent_only=True, gaming_apply=True)

    def _attach_effect_acceptance(self, current, checkpoint, physical, *, strict_release=True):
        """Separate repeatable loop policy from each target's raw receipt.

        Fanout inherits this adapter in lighting_write_validator. The original
        physical guard and pre-wait checkpoint are never refreshed by children.
        Protected release is exempt only after demonstrated safety coverage.
        """
        if physical is None:
            return
        current.desk_dependent = True
        guard = getattr(physical, "acceptance_guard", None)
        state = getattr(physical, "effect_state", None)
        eligible = getattr(physical, "effect_eligible", None)

        def accept(light_id, operation):
            if guard is None or state is None or not callable(eligible):
                return None
            policy_operation = (
                "strict_release" if strict_release and operation == "release" else operation
            )
            # All getters/callbacks run on-loop before the synchronous commit.
            if not current() or not eligible(light_id, policy_operation):
                return None
            return guard.commit(self._transition_boundary.authority, checkpoint,
                                light_id, state, policy_operation in {"start", "strict_release"})

        current.accept_effect_command = accept

    def _transition_current(self, checkpoint, physical) -> bool:
        boundary = self._transition_boundary
        # V2 all-light fanout creates child tasks inside the delegated turn.
        # Validate under that exact turn, without granting a new lock owner.
        if boundary.held_by_current_task:
            semantic = boundary.authority.valid(checkpoint)
        else:
            semantic, _ = boundary.validate_dispatch(
                lambda: boundary.authority.valid(checkpoint),
            )
        return semantic and (physical is None or physical())

    def release_light_ids(self) -> set[str]:
        """All mapped lamps touched by the bridge-wide no-effect release."""
        mapped = getattr(self._hue_v2, "mapped_light_ids", None)
        return set(mapped or ALL_LIGHT_IDS)

    def acknowledge_static_replacement(self, light_ids: set[str]) -> None:
        """Reconcile tracker after a leased snapshot's acknowledged Hue writes.

        Explicit CT/HSB targets cancel each fixture's bridge effect. Partial
        coverage cannot prove a bridge-wide release and therefore fails closed.
        """
        if not self._transition_boundary.held_by_current_task:
            raise RuntimeError("Static replacement acknowledgement requires boundary")
        self._startup_observation_pending = False
        self._transition_boundary.authority.invalidate()
        if self._tracker_known and self._active_name is None:
            return
        scope = set(self._active_lights or self.release_light_ids())
        if scope <= light_ids:
            self._active_name = None
            self._active_lights = None
            self._tracker_known = True
        else:
            self._tracker_known = False

    def needs_reconcile(self, desired: Optional[str | dict[str, Any]]) -> bool:
        """Whether this desired target requires an effect lifecycle change."""
        desired_effect, desired_lights = self._normalize_desired(desired)
        if not self._tracker_known:
            return True
        return not (
            desired_effect == self._active_name
            and desired_lights == self._active_lights
        )

    @staticmethod
    def _normalize_desired(
        desired: Optional[str | dict[str, Any]],
    ) -> tuple[Optional[str], Optional[list[str]]]:
        if desired is None:
            return None, None
        if isinstance(desired, str):
            return desired, None
        return desired.get("effect"), desired.get("lights")

    @staticmethod
    def _safety_covers(result: Any, required: set[str]) -> bool:
        covers = getattr(result, "covers", None)
        if covers is not None:
            return bool(covers(required))
        return result is True

    async def _observe_startup_static(self, required: set[str]) -> bool:
        """Recover the empty boot tracker only from a complete current read.

        Called with the shared boundary held, before any effect mutation.
        A full-scope lease fences newer authority publications during the read.
        Never use this shortcut after ambiguous effect/scene writes.
        """
        if (
            not self._startup_observation_pending or self._tracker_known
            or self._active_name is not None
            or not set(ALL_LIGHT_IDS) <= required
            or not self._transition_boundary.held_by_current_task
        ):
            return False
        observe = getattr(self._hue_v2, "observe_no_effects", None)
        if not callable(observe):
            return False
        authority = self._transition_boundary.authority
        lease = authority.issue("effect_startup_observation", None)
        try:
            static = await observe(required)
        except Exception:
            return False
        if (
            static is not True or not authority.valid(lease)
            or not self._startup_observation_pending
            or required != self.release_light_ids()
        ):
            return False
        self._active_name = None
        self._active_lights = None
        self._tracker_known = True
        self._startup_observation_pending = False
        logger.info("Effect startup authority reconciled from complete static Hue observation")
        return True

    async def reconcile(
        self,
        desired: Optional[str | dict[str, Any]],
        establish_safety: Optional[
            Callable[[set[str]], Awaitable[Any]]
        ] = None,
    ) -> bool:
        """Transition effects only while the original semantic intent survives."""
        if not self._hue_v2 or not self._hue_v2.connected:
            return False

        desired_effect, desired_lights = self._normalize_desired(desired)
        if not self.needs_reconcile(desired):
            return True

        required = self.release_light_ids()
        if establish_safety is None:
            logger.warning(
                "Effect transition aborted: no safety establisher desired=%s",
                desired_effect,
            )
            return False

        # Freeze the originating mode predicate before lock/settle/delegation.
        # Explicit scene/effect writers have no mode predicate. Never recapture.
        physical = mode_physical_validator.get()
        if physical is not None and not physical():
            return False
        checkpoint = self._publish_transition_checkpoint("effect_reconcile", physical=physical)
        async with self._transition_boundary.serialized():
            def current():
                return self._transition_current(checkpoint, physical)
            self._attach_effect_acceptance(current, checkpoint, physical)
            if not current():
                return False

            # No effect release is needed if the bridge already explicitly
            # reports a complete static inventory at boot. This is a read,
            # not a replacement or takeover of any fixture.
            if desired_effect is None and await self._observe_startup_static(required):
                return current()
            if not current():
                return False

            safety_result = await establish_safety(required)
            if not self._safety_covers(safety_result, required) or not current():
                logger.warning(
                    "Effect transition aborted: safety incomplete/stale desired=%s required=%s",
                    desired_effect, sorted(required),
                )
                return False

            await self._transition_boundary.wait_for_settle(required)
            if not current():
                return False
            self._attach_effect_acceptance(current, checkpoint, physical, strict_release=False)
            stopped = await self._mutate(
                self._hue_v2.stop_effect_all, validator=current,
            )
            if stopped is not True:
                self._tracker_known = False
                logger.warning(
                    "Effect transition aborted: no_effect release failed desired=%s",
                    desired_effect,
                )
                return False
            if not current():
                self._tracker_known = False
                return False

            self._active_name = None
            self._active_lights = None
            self._tracker_known = True
            if not desired_effect:
                logger.info("Effect transition complete: released to static")
                return True

            await asyncio.sleep(self.STOP_START_GUARD_SECONDS)
            if not current():
                self._tracker_known = False
                return False
            if desired_lights is None:
                started = await self._mutate(
                    lambda: self._hue_v2.set_effect_all(desired_effect),
                    validator=current,
                )
            else:
                results = await self._mutate_many(
                    [
                        lambda target=lid: self._hue_v2.set_effect(
                            target, desired_effect,
                        )
                        for lid in desired_lights
                    ],
                    validator=current,
                )
                started = all(result is True for result in results)
            if started is not True or not current():
                self._tracker_known = False
                logger.warning(
                    "Effect start failed/stale after safe release: effect=%s lights=%s",
                    desired_effect, desired_lights,
                )
                return False

            self._active_name = desired_effect
            self._active_lights = desired_lights
            self._tracker_known = True
            logger.info(
                "Effect transition complete: effect=%s lights=%s",
                desired_effect, desired_lights,
            )
            return True

    async def replace_with_action(
        self,
        action: Callable[[], Awaitable[bool]],
        establish_safety: Callable[[set[str]], Awaitable[Any]],
        desired: Optional[str | dict[str, Any]] = None,
        on_complete: Callable[[], None] | None = None,
        before_transition: Callable[[], Awaitable[None]] | None = None,
    ) -> bool:
        """Run a scene replacement only while its original intent is current."""
        if not self._hue_v2 or not self._hue_v2.connected:
            return False
        required = self.release_light_ids()
        # Freeze the originating mode predicate before lock/settle/delegation.
        # Explicit scene/effect writers have no mode predicate. Never recapture.
        physical = mode_physical_validator.get()
        if physical is not None and not physical():
            return False
        checkpoint = self._publish_transition_checkpoint("scene_transition", physical=physical)

        async with self._transition_boundary.serialized():
            def current():
                return self._transition_current(checkpoint, physical)
            self._attach_effect_acceptance(current, checkpoint, physical)
            if not current():
                return False
            if before_transition is not None:
                await before_transition()
                if not current():
                    return False

            safety_result = await establish_safety(required)
            if not self._safety_covers(safety_result, required) or not current():
                logger.warning("Scene transition aborted: safety incomplete/stale")
                return False
            await self._transition_boundary.wait_for_settle(required)
            if not current():
                return False

            self._attach_effect_acceptance(current, checkpoint, physical, strict_release=False)
            if await self._mutate(
                self._hue_v2.stop_effect_all, validator=current,
            ) is not True:
                self._tracker_known = False
                logger.warning("Scene transition aborted: no_effect release failed")
                return False
            if not current():
                self._tracker_known = False
                return False

            self._active_name = None
            self._active_lights = None
            self._tracker_known = True

            if await self._mutate(action, validator=current) is not True:
                self._tracker_known = False
                return False
            if not current():
                self._tracker_known = False
                return False

            desired_effect, desired_lights = self._normalize_desired(desired)
            if not desired_effect:
                if on_complete is not None:
                    on_complete()
                return True

            await asyncio.sleep(self.STOP_START_GUARD_SECONDS)
            if not current():
                self._tracker_known = False
                return False
            if desired_lights is None:
                started = await self._mutate(
                    lambda: self._hue_v2.set_effect_all(desired_effect),
                    validator=current,
                )
            else:
                results = await self._mutate_many(
                    [
                        lambda target=light_id: self._hue_v2.set_effect(
                            target, desired_effect,
                        )
                        for light_id in desired_lights
                    ],
                    validator=current,
                )
                started = all(result is True for result in results)
            if started is not True or not current():
                self._tracker_known = False
                return False

            self._active_name = desired_effect
            self._active_lights = desired_lights
            if on_complete is not None:
                on_complete()
            return True

    async def reconcile_light(
        self,
        light_id: str,
        desired_effect: Optional[str],
        establish_safety: Callable[[set[str]], Awaitable[Any]],
    ) -> bool:
        """Safely replace or release an effect on one mapped light."""
        if not self._hue_v2 or not self._hue_v2.connected:
            return False
        required = {str(light_id)}
        # Freeze the originating mode predicate before lock/settle/delegation.
        # Explicit scene/effect writers have no mode predicate. Never recapture.
        physical = mode_physical_validator.get()
        if physical is not None and not physical():
            return False
        checkpoint = self._publish_transition_checkpoint("effect_reconcile_light", physical=physical)
        async with self._transition_boundary.serialized():
            def current():
                return self._transition_current(checkpoint, physical)
            self._attach_effect_acceptance(current, checkpoint, physical)
            if not current():
                return False
            safety_result = await establish_safety(required)
            if not self._safety_covers(safety_result, required) or not current():
                return False
            await self._transition_boundary.wait_for_settle(required)
            if not current():
                return False
            self._attach_effect_acceptance(current, checkpoint, physical, strict_release=False)
            effect = desired_effect or "no_effect"
            success = await self._mutate(
                lambda: self._hue_v2.set_effect(str(light_id), effect),
                validator=current,
            )
            # A per-light action cannot prove the bridge-wide tracker shape.
            self._tracker_known = False
            return success is True and current()

    async def stop_all(self) -> bool:
        """Direct stop_effect_all under one semantic authority checkpoint."""
        if not self._hue_v2 or not self._hue_v2.connected:
            return False
        if self._active_name is None:
            return True
        # Freeze the originating mode predicate before lock/settle/delegation.
        # Explicit scene/effect writers have no mode predicate. Never recapture.
        physical = mode_physical_validator.get()
        if physical is not None and not physical():
            return False
        checkpoint = self._publish_transition_checkpoint("effect_stop_all", physical=physical)
        async with self._transition_boundary.serialized():
            def current():
                return self._transition_current(checkpoint, physical)
            # No held-target safety reapplication precedes this entrypoint.
            # Check protection both on-loop and inside each raw receipt gate.
            self._attach_effect_acceptance(current, checkpoint, physical, strict_release=True)
            if not current():
                return False
            stopped = await self._mutate(
                self._hue_v2.stop_effect_all,
                validator=current,
            )
            if stopped is True and current():
                self._active_name = None
                self._active_lights = None
                self._tracker_known = True
                return True
            self._tracker_known = False
            return False

    def get_desired_effect(
        self, mode: str, period: str,
    ) -> Optional[str | dict[str, Any]]:
        """Determine what dynamic effect should be active for a mode.

        Returns either:
          - None                                   (no effect)
          - str                                    (legacy caller, all lights)
          - {"effect": name, "lights": list|None}  (mode-specific, per-light scope)

        Sleeping, social, relax, and watching are static modes. Relax and
        watching still receive their ordinary static weather/light-state
        composition, but never an automatic Hue dynamic effect; explicit
        manual effect commands remain separate.
        """
        if mode in ("sleeping", "social", "relax", "watching"):
            return None
        effect_map = EFFECT_AUTO_MAP.get(mode, {})
        auto_effect = effect_map.get(period)
        if auto_effect is None and period == "late_night":
            auto_effect = effect_map.get("night")
        if auto_effect:
            return auto_effect
        if mode in WEATHER_EFFECT_SKIP_MODES:
            return None
        weather_effect = self.get_weather_effect()
        if weather_effect and (
            period in ("evening", "night", "late_night")
            or weather_effect == "sparkle"
        ):
            return {
                "effect": weather_effect,
                "lights": list(AUTOMATIC_EFFECT_LIGHT_IDS),
            }
        return None

    def get_weather_effect(self) -> str | None:
        """Return an effect override based on current weather, or None."""
        if not self._weather_service:
            return None
        try:
            actuator_getter = getattr(self._weather_service, "get_actuator_context", None)
            if callable(actuator_getter):
                context = actuator_getter()
                weather = context.get("weather") if isinstance(context, dict) else None
            else:
                weather = self._weather_service.get_cached()
            if not isinstance(weather, dict):
                return None
        except Exception:
            return None
        desc = weather.get("description", "").lower()
        for keyword, effect in WEATHER_EFFECT_MAP.items():
            if keyword in desc:
                return effect
        return None
