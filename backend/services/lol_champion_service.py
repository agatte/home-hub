"""
LoL champion → bedroom lamp color service.

When the PC agent reports an activity with a ``champion`` factor while
the automation engine is in ``gaming`` mode, this service resolves the
champion to an RGB color (via the ``champion_color_map`` app setting),
converts it to Hue HSB with the same per-light tuning the screen-sync
path uses (L2 fabric-shade sat boost + L5 perceptual luma compensation),
and writes it to both bedroom lamps directly through ``hue_service``.

Bypasses ``AutomationEngine`` reconcile — same pattern as
``ScreenSyncService.apply_color``. Coexistence with screen-sync is
handled at the route level: ``automation.receive_screen_color`` queries
``LoLChampionService.is_owning(light_id)`` and skips owned lamps so the
champion color isn't fighting per-frame screen-sync writes.

Lifecycle:
    1. ``on_activity_report`` is called from the activity POST handler;
       no-op unless mode is gaming AND the report has a champion factor.
    2. ``on_mode_change`` is registered as an AutomationEngine callback;
       any non-gaming mode clears state so screen-sync resumes.

Effects deliberately not handled here. Gaming's ``EFFECT_AUTO_MAP`` is
all ``None`` today, so there's no v2 effect on these lamps to clash
with. If gaming gains an auto-effect in the future, that mapping needs
to scope the effect off L2 + L5 (see
``feedback_bridge_effects_flatten_color.md``).
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import nullcontext
from typing import TYPE_CHECKING, Any, Callable, Optional

from backend.services.color_utils import (
    DEFAULT_LUMA_COMP,
    DEFAULT_SAT_BOOST,
    PER_LIGHT_LUMA_COMP,
    PER_LIGHT_SAT_BOOST,
    rgb_to_hue_hsb,
)
from backend.services.light_state_calculator import (
    get_fixture_comfort_brightness_ceiling,
)

if TYPE_CHECKING:
    from backend.api.schemas.automation import ActivityReport
    from backend.services.automation_engine import AutomationEngine
    from backend.services.hue_service import HueService
    from backend.services.websocket_manager import WebSocketManager

logger = logging.getLogger("home_hub.lol_champion")

# Target lamps — both bedroom lamps. Matches the user's design choice
# captured in the plan ("Both lamps"); screen-sync gives up its bedroom
# targets while a League match is active.
TARGET_LIGHT_IDS: tuple[str, ...] = ("2", "5")

# App-settings key for the champion → RGB map. Seeded via
# ``scripts/seed_champion_colors.py``; the service reads it on every
# call so a hand-edit through the DB takes effect on the next match.
CHAMPION_COLOR_MAP_KEY = "champion_color_map"

# Fallback color when a champion isn't in the map. Picked to feel like
# the existing gaming-mode baseline (Colts-blue accent on L2 +
# teal-cyan on L5) rather than dropping a new chromatic statement.
DEFAULT_FALLBACK_RGB: tuple[int, int, int] = (80, 140, 220)

# Per-period brightness caps — mirror the gaming-mode L2 baselines from
# ``light_state_calculator.ACTIVITY_LIGHT_STATES["gaming"]``. The
# champion color drives both lamps to the same target; per-light luma
# compensation in ``rgb_to_hue_hsb`` softens L5 separately so the
# clear-glass lamp doesn't blow out.
LOL_BRIGHTNESS_CAPS: dict[str, int] = {
    "day":         240,
    "evening":     150,
    "night":       140,
    "late_night":  110,
}
LOL_MIN_BRIGHTNESS = 60  # Stay visible even on low-luma palettes (Zed, Aphelios).

# Smooth swap when the user changes champions mid-session (rare; ARAM
# rerolls are the realistic case). 10 deciseconds = 1s transition.
LOL_TRANSITIONTIME = 10


class LoLChampionService:
    """Drive bedroom lamps with the active League champion's signature color.

    The service is constructed once at startup with the ``HueService``
    and the ``AutomationEngine`` whose ``current_mode`` it reads.
    """

    owner_name = "league_champion"

    def __init__(
        self,
        hue_service: "HueService",
        automation_engine: "AutomationEngine",
        ws_manager: "Optional[WebSocketManager]" = None,
    ) -> None:
        self._hue = hue_service
        self._engine = automation_engine
        # Optional — when present, apply/clear broadcast a ``champion_color``
        # event for optional off-bridge consumers.
        self._ws_manager = ws_manager
        self._current_champion: Optional[str] = None
        self._current_rgb: Optional[tuple[int, int, int]] = None
        self._desired_champion: Optional[str] = None
        self._owned: set[str] = set()
        self._owned_targets: dict[str, dict] = {}
        self._l5_game: Optional[str] = None
        self._report = object()
        self._checking_l5: dict | None = None
        self._contradicted_l5: dict | None = None
        self._authority_notifier = None

    def set_lighting_authority_notifier(self, notifier) -> None:
        """Optional generic publication contract for registered Hue owners."""
        self._authority_notifier = notifier

    def _notify_authority(self, light_ids) -> None:
        light_ids = set(map(str, light_ids))
        if light_ids and self._authority_notifier is not None:
            self._authority_notifier(light_ids)

    # ------------------------------------------------------------------
    # Public query API — consulted by the screen-sync route handler
    # ------------------------------------------------------------------

    def is_owning(self, light_id: str) -> bool:
        """True if this service currently drives ``light_id``."""
        self._release_stronger_owner_lights()
        return light_id in self._owned

    def active_lights(self) -> set[str]:
        """All light ids currently driven by this service."""
        self._release_stronger_owner_lights()
        return set(self._owned)

    def _glass_replay_blocked(self) -> bool:
        receipt = self._owned_targets.get("5")
        return receipt is not None and (
            receipt is self._checking_l5 or receipt is self._contradicted_l5
        )

    def owned_light_targets(self) -> dict[str, dict | None]:
        """Keep protection while withholding an unsafe effect restoration."""
        self._release_stronger_owner_lights()
        targets = {lid: target.copy() for lid, target in self._owned_targets.items()}
        retained = self._owned_targets.get("5")
        if retained is not None:
            cap = get_fixture_comfort_brightness_ceiling(
                "5", "gaming", self._resolve_period(), self._comfort_zone(),
            )
            if (
                self._glass_replay_blocked()
                or (cap is not None and retained["bri"] > cap)
            ):
                targets["5"] = None
        return targets

    @property
    def current_champion(self) -> Optional[str]:
        return self._current_champion

    @property
    def current_rgb(self) -> Optional[tuple[int, int, int]]:
        return self._current_rgb

    # ------------------------------------------------------------------
    # Activity / mode hooks
    # ------------------------------------------------------------------

    async def on_activity_report(
        self, report: "ActivityReport", disposition: Optional[dict[str, Any]] = None,
    ) -> None:
        """Handle an inbound ``ActivityReport``.

        No-op unless the engine is in gaming mode and the report carries
        a ``champion`` factor. Picks the RGB from the persisted map and
        delegates to ``apply``.
        """
        if disposition is not None and disposition.get("semantic_disposition") != "accepted":
            return
        if getattr(report, "source", None) != "process":
            return
        if self._engine is None or self._engine.current_mode != "gaming":
            return
        if getattr(self._engine, "_gaming_scene_override", None) is not None:
            self.invalidate_ownership("gaming_scene")
            return
        if getattr(self._engine, "_external_off_detected", False):
            self.invalidate_ownership("external_off")
            return

        observed_source = (disposition or {}).get("observed_source")
        revision = (disposition or {}).get("observation_revision")
        observation = None
        if revision is not None:
            device = (observed_source or "").removeprefix("process:")
            observation = (device, revision)
            if not self._observation_current(observation):
                return
        if not self._gaming_authority_allows(getattr(self._engine, "current_game", None)):
            return
        self._release_stronger_owner_lights()
        champion = _extract_champion(report)
        if not champion:
            if observed_source in {None, "process:desktop"}:
                await self.clear(activity_guard=self._begin_selection(observation))
            return

        await self.apply(champion, observation=observation)

    async def on_mode_change(self, mode: str) -> None:
        """Clear champion state when the engine leaves gaming."""
        if mode != "gaming":
            released = set(self._owned)
            self.invalidate_ownership("mode_exit")
            if (
                released
                and not getattr(self._engine, "_external_off_detected", False)
            ):
                for light_id in released:
                    self._engine._last_applied_per_light.pop(light_id, None)
                await self._engine.reapply_current_mode(force_resend=True)

    # ------------------------------------------------------------------
    # Mutation
    # ------------------------------------------------------------------

    def _begin_selection(self, observation: tuple[str, int] | None) -> Callable[[], bool]:
        selection = self._report = object()
        owner = getattr(self._engine, "_mode_transition_revision", None)
        expected_game = getattr(self._engine, "current_game", None)

        def current() -> bool:
            return (
                self._report is selection
                and getattr(self._engine, "_mode_transition_revision", None) == owner
                and self._gaming_authority_allows(expected_game)
                and self._observation_current(observation)
            )

        return current

    def _comfort_zone(self) -> str | None:
        # Use the same glass-only limit as ordinary Gaming, including gaps
        # after a Desk observation. It cannot authorize a camera write.
        glass_zone = getattr(self._engine, "_glass_ceiling_zone", None)
        if callable(glass_zone):
            return glass_zone("gaming")
        resolve = getattr(self._engine, "_fixture_comfort_zone", None)
        if callable(resolve):
            return resolve()
        try:
            return self._engine._current_zone_posture()[0]
        except (AttributeError, TypeError):
            return None

    def _targets(self, rgb: tuple[int, int, int], period: str) -> dict[str, dict]:
        max_bri = LOL_BRIGHTNESS_CAPS.get(period, LOL_BRIGHTNESS_CAPS["night"])
        comfort_zone = self._comfort_zone()
        targets: dict[str, dict] = {}
        for light_id in TARGET_LIGHT_IDS:
            if light_id in self._stronger_owner_light_ids():
                continue
            sat_boost = PER_LIGHT_SAT_BOOST.get(light_id, DEFAULT_SAT_BOOST)
            luma_comp = PER_LIGHT_LUMA_COMP.get(light_id, DEFAULT_LUMA_COMP)
            light_max_bri = max_bri
            comfort_cap = get_fixture_comfort_brightness_ceiling(
                light_id, "gaming", period, comfort_zone,
            )
            if comfort_cap is not None:
                light_max_bri = min(light_max_bri, comfort_cap)
            # A physical comfort ceiling is stronger than League's historical
            # visibility floor. If the ceiling drops below LOL_MIN_BRIGHTNESS
            # (late-night Desk L5), clamp the floor too so conversion cannot
            # mathematically re-lift the fixture above the accepted boundary.
            light_min_bri = min(LOL_MIN_BRIGHTNESS, light_max_bri)
            h, s, br = rgb_to_hue_hsb(
                rgb,
                max_brightness=light_max_bri,
                min_brightness=light_min_bri,
                sat_boost=sat_boost,
                luma_comp=luma_comp,
            )
            targets[light_id] = {
                "on": True,
                "hue": int(h),
                "sat": int(s),
                "bri": int(br),
                "transitiontime": LOL_TRANSITIONTIME,
            }
        return targets

    def _write_guard(self, light_id, expected_game, lease, target, period, *, retained=None, physical=None,
                     activity_guard=None):
        report = self._report

        def current():
            if (
                (retained is None and report is not self._report)
                or (activity_guard is not None and not activity_guard())
                or not self._gaming_authority_allows(expected_game)
                or light_id in self._stronger_owner_light_ids()
                or self._resolve_period() != period
            ):
                return False
            ceiling = get_fixture_comfort_brightness_ceiling(
                light_id, "gaming", period, self._comfort_zone(),
            )
            if ceiling is not None and target["bri"] > ceiling:
                return False
            # A new period or champion is not proof the lamp is lit.
            if light_id == "5" and retained is None and self._glass_replay_blocked():
                return False
            if retained is not None and (
                self._owned_targets.get(light_id) is not retained
                or ceiling != target["bri"] or physical is None or not physical()
                or not physical.acceptance_guard.current()
            ):
                return False
            validate = getattr(self._engine, "_league_lease_current", None)
            if callable(validate):
                return validate(self, lease, takeover=retained is None)
            return lease is None or self._engine._transition_boundary.authority.valid(lease)

        current.dispatch_lease = lease
        if physical is not None:
            authority = self._engine._transition_boundary.authority
            current.accept_command = lambda: physical.acceptance_guard.commit(
                authority, lease, light_id, self._engine._state, True,
            )
        return current

    async def _write_targets(self, pending, expected_game, leases, period, *, retained=None, physical=None,
                     activity_guard=None):
        """Validate each target at dispatch and again before accepting its ACK."""
        if not pending:
            return
        boundary = getattr(self._engine, "_transition_boundary", None)
        guards = [
            self._write_guard(lid, expected_game, leases.get(lid), target, period,
                              retained=retained, physical=physical, activity_guard=activity_guard)
            for lid, target in pending.items()
        ]
        if retained is not None and not guards[0]():
            return

        prior = {lid: self._owned_targets.get(lid) for lid in pending}
        attempted = set()

        def retire_uncertain(lid):
            if lid not in attempted or self._owned_targets.get(lid) is not prior[lid]:
                return
            if prior[lid] is not None:
                if lid == "5" and prior[lid] is self._contradicted_l5:
                    # Keep the reservation, never permission to send On.
                    self._notify_authority([lid])
                    return
                self._owned.discard(lid)
                self._owned_targets.pop(lid)
                self._notify_authority([lid])

        async def send(lid, cmd):
            attempted.add(lid)
            return await self._hue.set_light(lid, cmd)

        writes = []
        for lid, target in pending.items():
            # A camera return may only dim our own acknowledged lamp. Never
            # replay its On, color or a stale activity heartbeat.
            payload = target if retained is None else {
                "bri": target["bri"], "transitiontime": LOL_TRANSITIONTIME,
            }
            writes.append(lambda lid=lid, cmd=payload: send(lid, cmd))
        if boundary is not None:
            try:
                results = await boundary.write_many(writes, light_ids=pending, validators=guards)
            except asyncio.CancelledError:
                for lid in attempted:
                    if self._owned_targets.get(lid) is prior[lid] and boundary.authority.valid(leases[lid]):
                        self._engine.forget_ambiguous_light_write([lid], preserve_screen_sync=True)
                    retire_uncertain(lid)
                raise
        else:
            async def guarded(write, guard):
                return guard() and await write()

            results = await asyncio.gather(
                *(guarded(write, guard) for write, guard in zip(writes, guards)), return_exceptions=True,
            )
        supersede = getattr(getattr(self._engine, "_screen_sync", None), "supersede_light", None)
        for lid, guard, result in zip(pending, guards, results):
            if result is not True or not guard():
                # A disputed write can still change the lamp. Only the exact
                # prior receipt is stale. Never mask a later owner's target or
                # retry here. A fresh heartbeat may compose a new command.
                if (
                    boundary is not None and result is True
                    and self._owned_targets.get(lid) is prior[lid]
                    and boundary.authority.valid(leases[lid])
                ):
                    self._engine.forget_ambiguous_light_write({lid}, preserve_screen_sync=True)
                retire_uncertain(lid)
                continue
            self._notify_authority([lid])
            self._owned.add(lid)
            self._owned_targets[lid] = pending[lid].copy()
            if lid == "5":
                self._l5_game = expected_game
                # A brightness-only ACK cannot confirm power or the old color.
                if retained is not None and retained is self._contradicted_l5:
                    self._contradicted_l5 = self._owned_targets[lid]
            if retained is None and callable(supersede):
                supersede(lid)

    async def _read_glass(self) -> dict | None:
        """One bounded observation. Never retry a failed bridge operation."""
        try:
            async with asyncio.timeout(2):
                observed = await self._hue.get_light("5")
        except Exception:
            return None
        if (
            not isinstance(observed, dict) or observed.get("light_id", observed.get("id")) != "5"
            or observed.get("reachable") is not True
        ):
            return None
        if observed.get("on") is False:
            return observed
        level = observed.get("bri")
        if observed.get("on") is True and type(level) is int and 0 <= level <= 254:
            return observed
        return None

    @staticmethod
    def _same_color(observed, target):
        return (
            observed.get("colormode") in (None, "hs")
            and observed.get("hue") == target.get("hue")
            and observed.get("sat") == target.get("sat")
        )

    async def reconcile_desk_ceiling(self, *, lease=None, activity_guard=None) -> None:
        """Correct an owned clear lamp on return without reacquiring anything."""
        previous = self._owned_targets.get("5")
        if not previous or not self._gaming_authority_allows(self._l5_game):
            return
        period = self._resolve_period()
        cap = get_fixture_comfort_brightness_ceiling("5", "gaming", period, self._comfort_zone())
        if cap is None or previous["bri"] <= cap:
            return
        physical = self._engine._capture_desk_physical_validator(manual_comfort=True)
        if physical is None or physical.acceptance_guard is None or not physical():
            return
        boundary = self._engine._transition_boundary
        if self._checking_l5 is not None or boundary.held_by_current_task:
            return
        expected_game = self._l5_game
        lease = lease or boundary.authority.issue(self.owner_name, ["5"])
        target = {**previous, "bri": cap}
        current = self._write_guard(
            "5", expected_game, lease, target, period, retained=previous, physical=physical, activity_guard=activity_guard,
        )
        async with boundary.serialized():
            if self._checking_l5 is not None or not current():
                return
            self._checking_l5 = previous
        # The inventory read can stall. Never queue unrelated writes behind it.
        try:
            observed = await self._read_glass()
            if observed is None:
                return
            if not observed["on"] or observed["bri"] <= cap:
                # Publish this observation synchronously before a cancellation
                # or an effect release can make the old receipt replayable.
                # Lease validation and notification still run under the
                # boundary, only for the same, still-current lamp owner.
                if self._owned_targets.get("5") is previous and self._contradicted_l5 is not previous:
                    self._contradicted_l5 = previous
                    async with boundary.serialized():
                        if self._owned_targets.get("5") is previous and boundary.authority.valid(lease):
                            self._notify_authority(["5"])
                return
            if self._owned_targets.get("5") is previous and not self._same_color(observed, previous):
                # A confirmed bright lamp can be dimmed. Its different
                # color must survive any later effect handback.
                self._contradicted_l5 = previous
            async with boundary.serialized():
                await self._write_targets(
                    {"5": target}, expected_game, {"5": lease}, period,
                    retained=previous, physical=physical, activity_guard=activity_guard,
                )
        finally:
            self._checking_l5 = None

    async def apply(
        self, champion_name: str, *, observation: tuple[str, int] | None = None,
    ) -> None:
        """Look up champion color and write it only while Gaming still owns it."""
        expected_game = getattr(self._engine, "current_game", None)
        if not self._gaming_authority_allows(expected_game):
            return
        # A later report may need no writes and leave all leases unchanged.
        # Supersede earlier color lookups even in that case.
        current = self._begin_selection(observation)
        self._release_stronger_owner_lights()
        boundary = getattr(self._engine, "_transition_boundary", None)
        leases = {
            lid: boundary.authority.issue(self.owner_name, [lid]) for lid in TARGET_LIGHT_IDS
        } if boundary is not None else {}
        rgb, seeded = await self._resolve_color(champion_name)
        context = nullcontext() if boundary is None or boundary.held_by_current_task else boundary.serialized()
        async with context:
            if not current():
                return
            self._release_stronger_owner_lights()
            period = self._resolve_period()
            targets = self._targets(rgb, period)
            self._desired_champion = champion_name
            pending = {
                light_id: target for light_id, target in targets.items()
                if self._owned_targets.get(light_id) != target
            }
            # A heartbeat for the retained color is the same Desk correction
            # as a camera commit. A skipped read never permits a full On/HSB.
            previous = self._owned_targets.get("5")
            target = pending.get("5")
            dim_only = (
                previous is not None and target is not None and expected_game == self._l5_game
                and previous.get("hue") == target["hue"] and previous.get("sat") == target["sat"]
                and previous["bri"] > target["bri"]
                and get_fixture_comfort_brightness_ceiling("5", "gaming", period, self._comfort_zone()) is not None
            )
            changing_glass = previous is not None and target is not None
            if changing_glass:
                pending.pop("5")
            await self._write_targets(pending, expected_game, leases, period, activity_guard=current)

        # A new color or higher level can send On even when Desk and Bed
        # happen to use the same brightness. Read only on a real change and
        # never keep the shade or another lamp waiting on that observation.
        if not current():
            return
        if changing_glass and self._owned_targets.get("5") is previous:
            if dim_only and boundary is not None:
                await self.reconcile_desk_ceiling(lease=leases["5"], activity_guard=current)
            elif not self._glass_replay_blocked() and await self._check_retained_glass():
                async with boundary.serialized() if boundary is not None else nullcontext():
                    if (
                        current() and self._owned_targets.get("5") is previous
                        and not self._glass_replay_blocked()
                    ):
                        await self._write_targets({"5": target}, expected_game, leases, period, activity_guard=current)

        if not current():
            return
        fully_established = bool(targets) and (
            set(self._owned_targets) == set(targets)
            and all(self._owned_targets[light_id] == target for light_id, target in targets.items())
        )
        accepted_changed = fully_established and (
            self._current_champion != champion_name or self._current_rgb != rgb
        )
        if fully_established:
            self._current_champion = champion_name
            self._current_rgb = rgb
        logger.info(
            "Champion target: %s rgb=%s period=%s owned=%s pending=%s accepted=%s",
            champion_name, rgb, period, sorted(self._owned), sorted(pending),
            fully_established,
        )
        if accepted_changed:
            await self._broadcast_champion(champion_name, rgb, seeded)

    def capture_release_guard(self, light_ids):
        """Pin the report and the lamps being handed back while a release waits."""
        report = self._report
        prior = {lid: self._owned_targets[lid] for lid in light_ids}

        def current():
            return (
                report is self._report
                and all(self._owned_targets.get(lid) is target for lid, target in prior.items())
                and ("5" not in prior or not self._glass_replay_blocked())
            )

        return current

    async def _check_retained_glass(self) -> bool:
        """Check for an unreported lamp change before replacing a League target."""
        previous = self._owned_targets.get("5")
        if previous is None or previous is self._contradicted_l5:
            return True
        if self._checking_l5 is not None:
            return False
        engine = self._engine
        boundary = getattr(engine, "_transition_boundary", None)
        if boundary is not None and boundary.held_by_current_task:
            return False
        lease = boundary.authority.issue(self.owner_name, ["5"]) if boundary else None
        report = self._report
        self._checking_l5 = previous
        try:
            observed = await self._read_glass()
            if observed is None or self._owned_targets.get("5") is not previous:
                return False
            if (
                not observed["on"] or observed["bri"] < previous["bri"]
                or not self._same_color(observed, previous)
            ):
                self._contradicted_l5 = previous
            if boundary is None:
                return report is self._report
            async with boundary.serialized():
                return (
                    report is self._report and self._owned_targets.get("5") is previous
                    and boundary.authority.valid(lease)
                )
        finally:
            self._checking_l5 = None

    async def clear(
        self, *, reapply: bool = True, activity_guard: Callable[[], bool] | None = None,
    ) -> bool:
        """Release ownership and immediately restore the current composed plan."""
        if activity_guard is None:
            # An explicit scene handoff has its own authority and may already
            # have blocked activity-driven writes.
            self._report = object()
        if not self._owned and self._current_champion is None and self._desired_champion is None:
            return True
        if getattr(self._engine, "_external_off_detected", False):
            self.invalidate_ownership("external_off")
            return True
        prior_champion = self._current_champion
        self._release_stronger_owner_lights()
        if reapply and self._engine.current_mode == "gaming":
            if not await self._check_retained_glass() or (activity_guard is not None and not activity_guard()):
                return False
            self._release_stronger_owner_lights()
            if self._glass_replay_blocked():
                # Relinquish a disputed lamp without restoring an old On command.
                self._owned.discard("5")
                self._owned_targets.pop("5")
                self._notify_authority(["5"])
        released = set(self._owned)
        if reapply and released and self._engine.current_mode == "gaming":
            result = await self._engine.reclaim_external_light_release(
                self, released, activity_guard=activity_guard,
            )
            for light_id in result.successful:
                self._notify_authority([light_id])
                self._owned.discard(light_id)
                self._owned_targets.pop(light_id, None)
            if activity_guard is not None and not activity_guard():
                return False
        elif not reapply or self._engine.current_mode != "gaming":
            self.invalidate_ownership("context_release")

        if self._owned:
            logger.warning(
                "Champion release incomplete (was %s); retained=%s",
                prior_champion, sorted(self._owned),
            )
            return False

        self._finish_clear(prior_champion)
        await self._broadcast_champion(None, None, False)
        return True

    async def release_for_scene(self) -> bool:
        """Restore the accepted static plan before native scene activation."""
        return await self.clear()

    def forget_ambiguous_targets(self, light_ids: set[str]) -> None:
        """Drop uncertain bridge stamps without cancelling a newer queued selection."""
        self._engine.forget_ambiguous_light_write(light_ids, preserve_screen_sync=True)
        self._notify_authority(light_ids)
        self._owned -= light_ids
        for light_id in light_ids:
            self._owned_targets.pop(light_id, None)
        if not self._owned:
            self._current_champion = None
            self._current_rgb = None

    def invalidate_ownership(self, reason: str) -> None:
        """Drop stamps without writes after a stronger physical lifecycle event."""
        self._report = object()
        self._notify_authority(self._owned)
        sync = getattr(self._engine, "_screen_sync", None)
        supersede = getattr(sync, "supersede_light", None)
        if callable(supersede):
            for light_id in self._owned:
                supersede(light_id)
        prior = self._current_champion or self._desired_champion
        self._owned.clear()
        self._owned_targets.clear()
        self._current_champion = None
        self._current_rgb = None
        self._desired_champion = None
        logger.info("Invalidated champion ownership (%s, was %s)", reason, prior)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _observation_current(self, observation: tuple[str, int] | None) -> bool:
        if observation is None:
            return True
        device, revision = observation
        latest = getattr(self._engine, "_last_process_observation_by_device", {}).get(device)
        return latest is not None and latest.revision == revision

    def _gaming_authority_allows(self, expected_game: Optional[str]) -> bool:
        """Whether this in-flight League write still has Gaming authority."""
        if self._engine is None or self._engine.current_mode != "gaming":
            return False
        if not getattr(self._engine, "_enabled", True):
            return False
        if getattr(self._engine, "_away_hold", False) or getattr(self._engine, "_host_return_hold", False):
            return False
        if getattr(self._engine, "is_dnd_active", lambda: False)():
            return False
        if getattr(self._engine, "current_game", None) != expected_game:
            return False
        if getattr(self._engine, "_gaming_scene_override", None) is not None:
            return False
        if getattr(self._engine, "_gaming_scene_transition_pending", False):
            return False
        if getattr(self._engine, "_external_off_detected", False):
            return False
        return True

    def _stronger_owner_light_ids(self) -> set[str]:
        """Manual and transit intent outrank this external color writer."""
        return set(getattr(self._engine, "manual_light_overrides", {})) | set(
            getattr(self._engine, "_transit_light_overrides", {}),
        )

    def _release_stronger_owner_lights(self) -> None:
        protected = self._stronger_owner_light_ids()
        self._notify_authority(self._owned & protected)
        self._owned -= protected
        for light_id in protected:
            self._owned_targets.pop(light_id, None)

    def _finish_clear(self, prior_champion: Optional[str]) -> None:
        self._current_champion = None
        self._current_rgb = None
        self._desired_champion = None
        logger.info(
            "Cleared champion color (was %s); composed Gaming restored",
            prior_champion,
        )

    async def _resolve_color(
        self, champion_name: str,
    ) -> tuple[tuple[int, int, int], bool]:
        """Read champion_color_map from app_settings, fall back if absent.

        Returns ``(rgb, seeded)`` — ``seeded`` is True only when the
        champion had an explicit entry in the map (a real signature
        color), False when we dropped to the generic fallback. Downstream
        consumers can use ``seeded`` to distinguish a signature color
        from the generic fallback.
        """
        from backend.api.routes.routines import load_setting

        try:
            mapping: dict[str, Any] = await load_setting(CHAMPION_COLOR_MAP_KEY)
        except Exception as e:
            logger.warning("Failed to load champion_color_map: %s", e)
            mapping = {}

        entry = mapping.get(champion_name) if mapping else None
        if not entry:
            logger.info(
                "Champion '%s' not in color map — using fallback %s",
                champion_name, DEFAULT_FALLBACK_RGB,
            )
            return DEFAULT_FALLBACK_RGB, False

        try:
            r = int(entry["r"])
            g = int(entry["g"])
            b = int(entry["b"])
        except (KeyError, TypeError, ValueError):
            logger.warning(
                "champion_color_map entry for '%s' is malformed (%r) — using fallback",
                champion_name, entry,
            )
            return DEFAULT_FALLBACK_RGB, False

        return (
            max(0, min(255, r)),
            max(0, min(255, g)),
            max(0, min(255, b)),
        ), True

    async def _broadcast_champion(
        self,
        champion: Optional[str],
        rgb: Optional[tuple[int, int, int]],
        seeded: bool,
    ) -> None:
        """Emit a ``champion_color`` WS event (best-effort, no-op if unwired).

        Payload: ``{champion, rgb: [r,g,b] | None, seeded}``. ``rgb`` is a
        plain list for JSON; ``seeded`` lets a consumer ignore generic
        fallback colors. A null ``champion`` signals the override cleared.
        """
        if self._ws_manager is None:
            return
        try:
            await self._ws_manager.broadcast("champion_color", {
                "champion": champion,
                "rgb": list(rgb) if rgb is not None else None,
                "seeded": seeded,
            })
        except Exception:
            logger.debug("champion_color broadcast failed", exc_info=True)

    def _resolve_period(self) -> str:
        """Pull the engine's current time period; default to ``night`` if unavailable."""
        try:
            return self._engine._get_time_period()
        except Exception:
            return "night"


def _extract_champion(report: "ActivityReport") -> Optional[str]:
    """Pull the ``champion`` factor's value off an ``ActivityReport``.

    Pydantic model — `report.factors` is ``Optional[list[dict]]`` per
    ``ActivityReport``. We accept either a plain string under ``value``
    or under ``display``; the PC agent writes both today.
    """
    factors = getattr(report, "factors", None)
    if not factors:
        return None
    for f in factors:
        if not isinstance(f, dict):
            continue
        if f.get("key") != "champion":
            continue
        val = f.get("value") or f.get("display")
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None
