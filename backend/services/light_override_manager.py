"""
Per-light override manager — GH#87 step 4 of the automation_engine
decomposition.

Sole owner of the per-light protection verbs: manual-override stamps
(mark / clear / 4h expiry), the dedup-cache invalidation discipline,
and the transit/desk-exit/corridor override lifecycle (apply → protect
→ prune/clear → revert).

The dicts themselves live on :class:`EngineState` (step 4a) and are
operated on with direct O(1) dict reads/writes — critic #4: the 0.5s
poll/gather hot path must keep direct membership checks, no per-light
method indirection. The applicator side (skip filter, dedup compare in
``_apply_state``) reads the same dicts directly on the engine.

Critic #5: this is NOT a pure dict owner — ``apply_transit_override``
does bridge writes + event logging and reads the effective mode, so the
constructor takes hue / event-logger / current-mode access. Getters are
used because the engine wires some of these after construction.

AutomationEngine keeps thin delegates under the original method names
(``mark_light_manual``, ``apply_transit_override``, …) so external
callers (TransitLightingService, DeskExitKitchenService, WS handler,
tests) are untouched.
"""
import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Optional

from backend.services.automation_constants import TZ
from backend.services.decision_clock import DecisionClock, SystemDecisionClock
from backend.services.engine_state import EngineState

# Same logger name as the engine so journald output is unchanged.
logger = logging.getLogger("home_hub.automation")


@dataclass(frozen=True)
class _ManualReceipt:
    """Process-local evidence only. The persisted manual stamp is unchanged."""

    stamp: datetime
    target: dict | None
    explicit: dict
    individual: bool


class LightOverrideManager:
    """Manual + transit per-light override lifecycle over an EngineState."""

    def __init__(
        self,
        *,
        state: EngineState,
        hue_getter: Callable[[], Any],
        event_logger_getter: Callable[[], Any],
        current_mode_getter: Callable[[], str],
        reapply_mode: Callable[[str], Awaitable[None]],
        suppressed_getter: Optional[Callable[[], bool]] = None,
        transition_boundary=None,
        cancelled_write_notifier=None,
        clock: Optional[DecisionClock] = None,
    ) -> None:
        self._st = state
        self._clock = clock or SystemDecisionClock(
            utc_now_fn=lambda: datetime.now(tz=TZ).astimezone(timezone.utc),
        )
        self._hue_getter = hue_getter
        self._event_logger_getter = event_logger_getter
        self._current_mode_getter = current_mode_getter
        self._reapply_mode = reapply_mode
        # Away/external-off check — transit/desk-exit/corridor triggers are
        # absence-shaped (camera sees nobody), so while the apartment is
        # suppressed they would churn path-lighting for an empty room.
        self._suppressed_getter = suppressed_getter or (lambda: False)
        self._transition_boundary = transition_boundary
        self._cancelled_write_notifier = cancelled_write_notifier
        self._incident_capture: object | None = None
        # Private to this manager. Legacy replay snapshots carry deadlines
        # only, so no new field crosses the replay or persistence boundary.
        self._transit_owners: dict[str, str] = {}
        self._last_navigation_attempt: dict[str, datetime] = {}
        # Track only explicit fields alongside the exact current receipt.
        # Linked callers can still use their composed target for restoration.
        self._manual_requests: dict[str, _ManualReceipt] = {}

    def set_navigation_incident_capture(self, capture: object | None) -> None:
        """Attach/detach the passive navigation recorder."""
        self._incident_capture = capture

    def _capture_outcome(self, **kwargs) -> None:
        callback = getattr(
            self._incident_capture,
            "record_navigation_outcome",
            None,
        )
        if not callable(callback):
            return
        try:
            callback(**kwargs)
        except Exception:
            logger.exception("navigation incident capture output hook failed")

    # ── Manual stamps ───────────────────────────────────────────────────

    def mark_manual(
        self, light_id: str, target: Optional[dict] = None, *, acknowledged_owner_manual: bool = False,
        individual_timeout_hours: int | None = None, linked_owner_request: bool = False,
        preflight_on: bool = False, take_over_path: bool = False,
    ) -> None:
        """Mark a light as manually adjusted — protects it from automation.

        Per-light overrides are cleared on the next explicit mode change
        (manual override set/cleared) so automation resumes naturally.
        """
        prior_stamp = self._st.manual_light_overrides.get(light_id)
        prior_request = self._manual_requests.pop(light_id, None)
        self._notify_authority([light_id], acknowledged_owner_manual=acknowledged_owner_manual)
        now = self._clock.utc_now().astimezone(TZ)
        if take_over_path or (individual_timeout_hours is not None and self.transit_expired(light_id, now)):
            # Publish retirement together with the manual stamp. Pruning
            # earlier would revoke in-flight intent, including sibling lamps.
            self._st.transit_light_overrides.pop(light_id, None)
            self._st.transit_light_targets.pop(light_id, None)
            self._transit_owners.pop(light_id, None)
        self._st.manual_light_overrides[light_id] = now
        if target is not None:
            normalized = {
                key: value
                for key, value in target.items()
                if key in {"on", "bri", "hue", "sat", "ct"}
                and value is not None
            }
            if individual_timeout_hours is not None:
                # Only acknowledged manual intent is replayable. Neither
                # automation's cache nor a preflight read grants power.
                base = {}
                if (
                    prior_request is not None and prior_request.stamp is prior_stamp
                    and prior_request.target is self._st.manual_light_targets.get(light_id)
                ):
                    elapsed = now.astimezone(timezone.utc) - prior_stamp.astimezone(timezone.utc)
                    cutoff = timedelta(hours=individual_timeout_hours)
                    if timedelta(0) <= elapsed <= cutoff and (
                        prior_request.individual or now - prior_stamp <= cutoff
                    ):
                        base.update(prior_request.explicit)
                        # A power-free edit cannot revive an earlier On when
                        # this lamp was dark or unconfirmed at preflight.
                        # Explicit power in the new command still wins below.
                        if base.get("on") is True and not preflight_on:
                            base.pop("on")
                if "ct" in normalized:
                    base.pop("hue", None)
                    base.pop("sat", None)
                elif "hue" in normalized or "sat" in normalized:
                    base.pop("ct", None)
            else:
                base = self._st.last_applied_per_light.get(light_id, {})
            saved = {**base, **normalized}
            self._st.manual_light_targets[light_id] = saved
            # A scene snapshot, service mark or bulk write protects its own
            # target but is not an owner request for the next individual edit.
            individual = individual_timeout_hours is not None
            if individual or linked_owner_request:
                explicit = saved.copy() if individual else normalized
                self._manual_requests[light_id] = _ManualReceipt(now, saved, explicit, individual)
        logger.info(f"Light {light_id} marked as manually overridden")

    def guard_manual_receipt(
        self, light_id: str, command: dict, *, individual_fixture: bool, preflight_on: bool,
    ) -> Callable[[], bool]:
        """Capture exactly which receipt and cache a failed write could contradict."""
        state = self._st
        stamp = state.manual_light_overrides.get(light_id)
        target = state.manual_light_targets.get(light_id)
        request = self._manual_requests.get(light_id)
        cache = state.last_applied_per_light.get(light_id)

        def retire_uncertain_fields() -> bool:
            same_receipt = (
                state.manual_light_overrides.get(light_id) is stamp
                and state.manual_light_targets.get(light_id) is target
                and self._manual_requests.get(light_id) is request
            )
            if same_receipt and target:
                disputed = {key for key in target if key in command and target[key] != command[key]}
                # An uncertain On cannot confirm a prior On contradicted by
                # preflight, even if the bridge acknowledged other fields.
                if individual_fixture and not preflight_on and target.get("on") is True:
                    disputed.add("on")
                if "ct" in command:
                    disputed.update({"hue", "sat"} & target.keys())
                elif "hue" in command or "sat" in command:
                    disputed.update({"ct"} & target.keys())
                if disputed:
                    # Bulk, linked and generic writes keep their existing
                    # targets. Only subsequent individual edits consult the
                    # private record of still-confirmed explicit fields.
                    saved = target
                    if individual_fixture:
                        saved = {k: v for k, v in target.items() if k not in disputed}
                        if saved:
                            state.manual_light_targets[light_id] = saved
                        else:
                            # A targetless stamp remains protected from restore.
                            state.manual_light_targets.pop(light_id)
                    if request is not None and request.stamp is stamp and request.target is target:
                        explicit = {k: v for k, v in request.explicit.items() if k not in disputed}
                        self._manual_requests[light_id] = _ManualReceipt(
                            stamp, saved or None, explicit, request.individual,
                        )
            if not individual_fixture:
                return True  # Preserve ordinary ambiguous-write cache handling.
            if same_receipt:
                return state.last_applied_per_light.get(light_id) is cache
            # Expiry or a new stamp can retire the receipt while leaving
            # its old cache behind. Drop only the exact pre-write cache,
            # without invalidating the new owner or any replacement cache.
            if cache is not None and state.last_applied_per_light.get(light_id) is cache:
                state.last_applied_per_light.pop(light_id)
            return False

        return retire_uncertain_fields

    def clear_manual_stamps(self) -> None:
        """Clear all per-light manual overrides."""
        if self._st.manual_light_overrides:
            self._notify_authority(self._st.manual_light_overrides)
            logger.info(
                f"Clearing per-light overrides: {list(self._st.manual_light_overrides)}"
            )
            self._st.manual_light_overrides.clear()
            self._st.manual_light_targets.clear()
            self._manual_requests.clear()

    def expire_manual_stamps(self, now: datetime, timeout_hours: int) -> bool:
        """Expire stale per-light overrides (same window as the mode-level
        override, tracked per-entry via the datetime stamped in
        ``mark_manual``). Called once per run_loop tick.
        """
        if not self._st.manual_light_overrides:
            return False
        cutoff = timedelta(hours=timeout_hours)
        now_utc = now.astimezone(timezone.utc)
        expired = []
        for lid, stamp in self._st.manual_light_overrides.items():
            receipt = self._manual_requests.get(lid)
            # Resolve elapsed time only for this exact individual hold,
            # including one that lost its replay target on an uncertain ACK.
            if receipt is not None and receipt.individual and receipt.stamp is stamp:
                age = now_utc - stamp.astimezone(timezone.utc)
            else:
                age = now - stamp
            if age > cutoff:
                expired.append(lid)
        for lid in expired:
            if self._transition_boundary is not None:
                self._transition_boundary.authority._record_override_expiry(lid)
            del self._st.manual_light_overrides[lid]
            self._st.manual_light_targets.pop(lid, None)
            self._manual_requests.pop(lid, None)
            logger.info(
                f"Per-light override on light {lid} expired "
                f"after {timeout_hours}h"
            )

        return bool(expired)

    # ── Dedup-cache discipline ──────────────────────────────────────────

    def invalidate_dedup_cache(self) -> None:
        """Drop the per-light dedup cache so the next ``_apply_state`` re-sends
        to every light instead of being suppressed as a no-op.

        Single owner for the "force re-apply" discipline. Call wherever the
        bridge may have diverged from ``last_applied_per_light`` (mode
        transitions across a colorspace switch, effect stop/start, config
        hot-reloads, sleep-fade steps, scene drift). Centralized so a new code
        path can't silently reintroduce the stale-cache dedup-skip behind the
        kitchen-pair drift of 2026-05-09 (project_transit_lighting_cache_pop_churn).
        """
        self._st.last_applied_per_light = {}

    def forget_dedup_light(self, light_id: str) -> None:
        """Drop one light from the dedup cache so the next reconcile re-sends
        the mode's state to it. Used when a transit override is cleared/expired
        and the cache would otherwise retain the stale transit value and
        dedup-skip the revert.
        """
        self._st.last_applied_per_light.pop(light_id, None)

    def _notify_authority(self, light_ids, *, acknowledged_owner_manual: bool = False) -> None:
        if self._transition_boundary is not None:
            self._transition_boundary.authority.invalidate(
                light_ids, acknowledged_owner_manual=acknowledged_owner_manual,
            )

    # ── Transit / desk-exit / corridor lifecycle ────────────────────────

    def path_owned(self, light_id: str) -> bool:
        """Only known navigation writers yield an active hold to owner power."""
        return self._transit_owners.get(light_id) in {"transit", "corridor", "desk_exit_kitchen"}

    def transit_expired(self, light_id: str, now: datetime | None = None) -> bool:
        """Inspect a single hold without publishing any generation change."""
        deadline = self._st.transit_light_overrides.get(light_id)
        return deadline is not None and deadline <= (now.astimezone(timezone.utc) if now else self._clock.utc_now())

    def prune_expired_transit(self) -> None:
        """Remove transit overrides whose deadline has passed.

        Called before the skip filter consults the dict so expired entries
        don't stale-lock automation from reasserting a light.
        """
        if not self._st.transit_light_overrides:
            return
        now = self._clock.utc_now()
        expired = [
            lid for lid, deadline in self._st.transit_light_overrides.items()
            if deadline <= now
        ]
        for lid in expired:
            if self._transition_boundary is not None:
                self._transition_boundary.authority._record_override_expiry(lid)
            del self._st.transit_light_overrides[lid]
            self._transit_owners.pop(lid, None)
            self._st.transit_light_targets.pop(lid, None)
            # Mirrors clear_transit_override's pop. Without it, the dedup
            # cache retains transit values after deadline expiry and the
            # next reconcile dedup-skips on stale data (kitchen-pair drift
            # 2026-05-09; memory project_transit_lighting_cache_pop_churn).
            self.forget_dedup_light(lid)
        if expired:
            logger.info(
                "Transit overrides auto-expired for lights %s",
                expired,
            )

    def attempted_navigation_groups(self, since: datetime) -> set[str]:
        """Count even an ambiguous attempt on one pendant for the whole pair."""
        attempted = {
            lid for lid, at in self._last_navigation_attempt.items() if at >= since
        }
        if attempted & {"3", "4"}:
            attempted.update(("3", "4"))
        return attempted

    def desk_exit_owns_pair(self) -> bool:
        return all(
            lid in self._st.transit_light_overrides
            and self._transit_owners.get(lid) == "desk_exit_kitchen"
            for lid in ("3", "4")
        )

    async def apply_transit_override(
        self,
        states: dict[str, dict],
        duration_seconds: int = 600,
        transition_time: int = 20,
        trigger: str = "transit",
        validators: Optional[dict[str, Callable[[], bool]]] = None,
        deadline: Optional[datetime] = None,
        receipt_deadline: Optional[Callable[[], datetime]] = None,
    ) -> set[str]:
        """Apply temporary per-light brightness, protected from mode reconcile.

        Writes the given per-light states directly to the bridge and protects
        those lights from mode-driven automation until ``clear_transit_override``
        is called or the deadline elapses. Used by ``TransitLightingService``
        (gentle navigation lift) and ``DeskExitKitchenService`` (kitchen
        brighten on desk exit) — both share the same protection slot
        (``transit_light_overrides``) but distinguish themselves via the
        ``trigger`` label written to ``light_adjustments``.

        Args:
            states: light_id → state dict (``{"on": True, "bri": ..., "ct": ...}``)
            duration_seconds: max protection window before auto-expiry
            transition_time: deciseconds for the Hue transition (20 = 2s)
            trigger: label written to light_adjustments.trigger — defaults to
                ``"transit"`` for back-compat; ``DeskExitKitchenService`` passes
                ``"desk_exit_kitchen"`` so analytics can distinguish the two
                paths.
        """
        proposed_light_ids = set(states)
        if (
            self._transition_boundary is not None
            and not self._transition_boundary.held_by_current_task
        ):
            async with self._transition_boundary.serialized():
                return await self.apply_transit_override(
                    states,
                    duration_seconds=duration_seconds,
                    transition_time=transition_time,
                    trigger=trigger,
                    validators=validators,
                    deadline=deadline, receipt_deadline=receipt_deadline,
                )

        # Away/external-off: never path-light an empty apartment. The
        # absence-based triggers (desk-loss) fire constantly while away —
        # observed live 2026-06-10, transit cycling every ~70s post-LEAVE.
        if self._suppressed_getter():
            logger.debug(
                "%s override skipped — away/external-off suppressed", trigger,
            )
            self._capture_outcome(
                phase=f"{trigger}_override",
                requested_states={},
                acknowledged_light_ids=(),
                skipped_light_ids=proposed_light_ids,
                cache=self._st.last_applied_per_light,
                reason="away_or_external_off_suppressed",
                owner=trigger,
            )
            return set()

        hue = self._hue_getter()
        if not hue or not hue.connected:
            self._capture_outcome(
                phase=f"{trigger}_override",
                requested_states={},
                acknowledged_light_ids=(),
                failed_light_ids=proposed_light_ids,
                cache=self._st.last_applied_per_light,
                reason="adapter_unavailable",
                owner=trigger,
            )
            return set()

        # Kitchen-pair atomicity: L3 + L4 must move as a unit in functional
        # modes. If the user has manually set one (e.g., L4 at bri=114),
        # transit-overriding only the unstamped one splits the pendants —
        # writes go to L3 directly here, but the next _apply_per_light cycle
        # re-protects L4 (manual stamp) and not L3, leaving them mismatched.
        # Skip the pair entirely when either is manual; L1 still applies.
        # Symptom that motivated this guard: 21 solo-L3 writes / 11 min split
        # on 2026-05-09. Memory: project_transit_lighting_cache_pop_churn.md.
        if "3" in states and "4" in states:
            kitchen_manual = (
                "3" in self._st.manual_light_overrides
                or "4" in self._st.manual_light_overrides
            )
            if kitchen_manual:
                stamped = next(
                    lid for lid in ("3", "4")
                    if lid in self._st.manual_light_overrides
                )
                logger.info(
                    "%s skipped kitchen pair (L3/L4) — manual override on light %s",
                    trigger, stamped,
                )
                states = {
                    lid: s for lid, s in states.items() if lid not in ("3", "4")
                }
                if not states:
                    self._capture_outcome(
                        phase=f"{trigger}_override",
                        requested_states={},
                        acknowledged_light_ids=(),
                        skipped_light_ids=proposed_light_ids,
                        cache=self._st.last_applied_per_light,
                        reason="manual_kitchen_pair",
                        owner=trigger,
                    )
                    return set()

        if validators is not None:
            # Worker acceptance is per lamp, but even an eligibility change
            # between these checks cannot submit half a kitchen batch.
            allowed = {guard: guard() for guard in set(validators.values())}
            eligible = {lid for lid in states if allowed[validators[lid]]}
            if {"3", "4"} <= states.keys() and not {"3", "4"} <= eligible:
                eligible.difference_update(("3", "4"))
            states = {lid: state for lid, state in states.items() if lid in eligible}

        # The no-validator caller tracks requests, so keep its writes
        # and leave its cache intact on a failed request.
        # Guarded navigation is a lift. Compare acknowledged targets, never infer a
        # physical reading from them. Leave a brighter composition alone
        # without stamping an override, and keep both pendants together.
        # A scheduled repaint of an existing desk exit is allowed to dim.
        repaint = trigger == "desk_exit_kitchen" and self.desk_exit_owns_pair()
        skip_lift = set()
        for lid, target in states.items():
            prior = self._st.last_applied_per_light.get(lid) or {}
            if (
                validators is not None and not repaint
                and prior.get("on") is True and target.get("on") is True
                and prior.get("bri") is not None and target.get("bri") is not None
                and prior["bri"] >= target["bri"]
            ):
                skip_lift.update(("3", "4") if lid in ("3", "4") else (lid,))
        if skip_lift:
            states = {lid: state for lid, state in states.items() if lid not in skip_lift}

        if deadline is None:
            deadline = self._clock.utc_now() + timedelta(seconds=duration_seconds)
        tasks = []
        changed_ids: list[str] = []
        attempted: set[str] = set()

        async def send(lid, payload):
            guard = validators.get(lid) if validators else None
            writer = hue.set_light
            native = getattr(guard, "native_writer", None) == writer
            entered = self._clock.utc_now()
            try:
                return await writer(lid, payload)
            finally:
                # A False or timeout says nothing about physical completion.
                # Only the exact native worker can prove a pre-dispatch veto.
                if validators is not None and (not native or guard.dispatch_accepted):
                    attempted.add(lid)
                    self._last_navigation_attempt[lid] = entered

        # Capture before-state for event logging — same pattern as
        # _apply_per_light. Without this, transit writes were invisible to
        # light_adjustments queries (2026-05-12 incident: 107 transit cycles
        # in 30 min produced zero rows in the analytics surface).
        previous = {lid: self._st.last_applied_per_light.get(lid) for lid in states}
        pre_values: dict[str, dict] = {}
        for light_id, state in states.items():
            pre_values[light_id] = (
                self._st.last_applied_per_light.get(light_id) or {}
            ).copy()
            cmd = {**state, "transitiontime": transition_time}
            tasks.append(lambda lid=light_id, payload=cmd: send(lid, payload))
            changed_ids.append(light_id)
        results = []
        if tasks:
            if self._transition_boundary is not None:
                try:
                    results = await self._transition_boundary.write_many(
                        tasks, light_ids=changed_ids,
                        validators=[validators[lid] for lid in changed_ids] if validators else None,
                    )
                except asyncio.CancelledError:
                    for light_id in changed_ids:
                        self._st.last_applied_per_light.pop(light_id, None)
                    if self._cancelled_write_notifier is not None:
                        self._cancelled_write_notifier(changed_ids)
                    raise
            else:
                results = await asyncio.gather(*(write() for write in tasks), return_exceptions=True)
        successful = [
            light_id
            for light_id, result in zip(changed_ids, results)
            if result is True
        ]
        failed = [
            light_id
            for light_id, result in zip(changed_ids, results)
            if result is not True
        ]
        # Check all receipts before publishing any of them. Each publication
        # revokes earlier leases, including the one shared by the pair.
        owned = [
            lid for lid in successful
            if validators is None or validators[lid]()
        ]
        if validators and {"3", "4"} <= set(changed_ids) and not {"3", "4"} <= set(owned):
            # A partial bridge acknowledgement is real, but must not pin a
            # split pair for the next ten minutes. Allow ordinary repair.
            owned = [lid for lid in owned if lid not in ("3", "4")]
        # False or a timeout can follow a physical mutation. Only drop the
        # exact pre-write cache entry, never a later owner's confirmation.
        for lid in attempted - set(owned):
            if (self._st.last_applied_per_light.get(lid) is previous[lid]
                    and previous[lid] == pre_values[lid]):
                self.forget_dedup_light(lid)
        if owned and receipt_deadline is not None:
            deadline = receipt_deadline()
        for light_id in owned:
            if self._transition_boundary is not None and trigger in {"transit", "corridor", "desk_exit_kitchen"}:
                self._transition_boundary.authority.record_navigation_receipt(light_id)
            else:
                self._notify_authority([light_id])
            self._transit_owners[light_id] = trigger
            state = states[light_id]
            self._st.transit_light_overrides[light_id] = deadline
            self._st.transit_light_targets[light_id] = {
                key: value for key, value in state.items()
                if key != "transitiontime"
            }
            self._st.last_applied_per_light[light_id] = {
                key: value for key, value in state.items()
                if key != "transitiontime"
            }
        logger.info(
            "%s override writes: success=%s failed=%s (expires %s)",
            trigger, successful, failed,
            deadline.astimezone(TZ).strftime("%H:%M:%S"),
        )
        self._capture_outcome(
            phase=f"{trigger}_override",
            requested_states=states,
            acknowledged_light_ids=successful,
            failed_light_ids=failed,
            skipped_light_ids=proposed_light_ids - set(states),
            owned_light_ids=owned,
            cache=self._st.last_applied_per_light,
            owner=trigger,
        )
        try:
            event_logger = self._event_logger_getter()
            if event_logger:
                current_mode = self._current_mode_getter()
                for light_id in successful:
                    state = states[light_id]
                    prev = pre_values.get(light_id, {})
                    await event_logger.log_light_adjustment(
                        light_id=light_id,
                        bri_before=prev.get("bri"), bri_after=state.get("bri"),
                        hue_before=prev.get("hue"), hue_after=state.get("hue"),
                        sat_before=prev.get("sat"), sat_after=state.get("sat"),
                        ct_before=prev.get("ct"), ct_after=state.get("ct"),
                        mode_at_time=current_mode,
                        trigger=trigger,
                    )
        except (Exception, asyncio.CancelledError):
            # No receipt can reach the caller. Retire only this exact
            # publication, leaving replacements and other stages untouched.
            orphaned = [
                lid for lid in owned if self._st.transit_light_overrides.get(lid) is deadline
            ]
            await self.clear_transit_override(orphaned, owner=trigger, restore=False)
            raise
        return set(owned)

    async def clear_transit_override(
        self,
        light_ids: Optional[list[str]] = None,
        transition_time: int = 30,
        owner: Optional[str] = None,
        restore: bool = True,
    ) -> None:
        """Remove transit overrides and revert the affected lights to the current mode.

        Args:
            light_ids: lights to clear. If None, clears all active transit overrides.
            transition_time: deciseconds for the revert (30 = 3s — fast-but-not-jarring).
        """
        _ = transition_time  # API-compat shim — revert uses mode-default transition speed
        if not self._st.transit_light_overrides:
            return
        if light_ids is None:
            light_ids = list(self._st.transit_light_overrides.keys())
        cleared = []
        for lid in light_ids:
            if owner is not None and self._transit_owners.get(lid, owner) != owner:
                continue
            if lid in self._st.transit_light_overrides:
                self._transit_owners.pop(lid, None)
                self._notify_authority([lid])
                del self._st.transit_light_overrides[lid]
                self._st.transit_light_targets.pop(lid, None)
                cleared.append(lid)
        if not cleared:
            return
        # Drop dedup cache for reverted lights so _apply_mode will actually
        # re-send the mode's state to them.
        for lid in cleared:
            self.forget_dedup_light(lid)
        if not restore:
            return
        # Reapply against the EFFECTIVE (override-aware) mode. Using the raw
        # `_current_mode` field here discards an active manual override and
        # snaps lights to whatever the PC activity detector last reported —
        # the bug where a brief camera flicker in a dim bedroom rendered
        # working late_night brightness right over a relax override.
        effective_mode = self._current_mode_getter()
        logger.info(
            "Transit override cleared for lights %s — reverting to mode %s",
            cleared, effective_mode,
        )
        # Re-apply the current mode's full light state. Dedup cache will no-op
        # on any lights that weren't in the transit set, so only the cleared
        # lights receive new Hue commands.
        await self._reapply_mode(effective_mode)
