"""
Away/home state + behaviors (D2 + D6, GH#107).

Owns the apartment's explicit ``away``/``home`` state, fed by the iOS
Shortcut geofence webhook at ``POST /api/presence/geofence`` (push-based
— the approach that sidesteps all three dead-ends that shelved away-mode
on 2026-05-21: Hue geofence REST/SSE gating and iPhone ARP deep-sleep;
see memory ``project_away_mode_shelved``).

Behaviors (locked in docs/PRESENCE_LIGHTING_SCENARIOS.md Part 7 #2/#6):

LEAVE — lights off + suppress autonomous setters + exactly ONE "away"
notification. Suppression reuses the engine's existing external-off
mechanism (``_check_external_off`` / ``signal_presence``): we arm the
same flag the Hue app's "Leaving home" recipe triggers, so the run_loop
skips every autonomous setter and the brightness-churn notification
spam stops at the root. Notifications are NOT blanket-muted — a genuine
event while away still notifies (Anthony values the visibility).

ARRIVE — the inverse: release suppression via ``signal_presence``,
re-apply the current mode's lighting with a forced resend (the dedup
cache still holds pre-departure values while the bridge is dark), and
optionally a short welcome TTS line (config-gated; suppressed during
DND / sleeping / late_night).

``away`` is deliberately NOT an automation mode — modes describe
activity; away is occupancy. State persists to
``app_settings["away_state"]`` so a backend restart while away doesn't
silently resume autonomous control of an empty apartment.

Idempotent in both directions: iOS geofence automations can re-fire on
region jitter; a duplicate leave/arrive is a no-op (changed=False).
"""
import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from backend.services.light_state_calculator import ALL_LIGHT_IDS
from backend.services.occupancy_persistence import (
    AWAY_STATE_KEY,
    OccupancyTransitionError as OccupancyTransitionError,
    persist_occupancy_strict,
)

logger = logging.getLogger("home_hub.away")

AWAY_CONFIG_KEY = "away_config"

# Lights-off fade on leave (deciseconds): 3s — unhurried, not abrupt.
LEAVE_FADE_TRANSITIONTIME = 30

OFF_RETRY_DELAYS = (2, 4, 8, 16, 30)
OFF_RETRY_WINDOW_S = 120

DEFAULT_CONFIG: dict[str, Any] = {
    # Welcome TTS on arrive. Suppressed during DND, sleeping mode, and
    # late_night regardless of this flag (a 1am welcome line is hostile).
    "welcome_tts": True,
    "welcome_tts_text": "Welcome home.",
    # Pause Sonos on leave when something is actually playing.
    "pause_music_on_leave": True,
}


class HomeReconciliationError(RuntimeError):
    """Base error for the strict Return Home reconciliation contract."""


class HomeReconciliationRejected(HomeReconciliationError):
    """The Home write definitely did not commit and Travel can be restored."""


class HomeReconciliationIndeterminate(HomeReconciliationError):
    """The Home outcome is mixed or cannot be proved; keep RETURNING_HOME."""


class AwayManager:
    """Explicit away/home occupancy state + leave/arrive behaviors."""

    def __init__(
        self,
        *,
        engine: Any,
        hue_getter: Callable[[], Any],
        sonos_getter: Callable[[], Any],
        tts_getter: Callable[[], Any],
        notifier_getter: Callable[[], Any],
        save_setting: Callable[..., Any],
        load_setting: Callable[..., Any],
        vibe_router_getter: Optional[Callable[[], Any]] = None,
        presence_getter: Optional[Callable[[], Any]] = None,
        audio_ownership: Any = None,
    ) -> None:
        self._audio_ownership = audio_ownership
        self._engine = engine
        self._hue_getter = hue_getter
        self._sonos_getter = sonos_getter
        self._tts_getter = tts_getter
        self._notifier_getter = notifier_getter
        self._save_setting = save_setting
        self._load_setting = load_setting
        self._vibe_router_getter = vibe_router_getter or (lambda: None)
        self._presence_getter = presence_getter or (lambda: None)

        self._mode_audio_active = False
        self._mode_audio_revision = 0
        self._mode_audio_token: tuple[int, int] | None = None
        self._mode_pause_attempted: tuple[int, int] | None = None
        self._audio_away_active = False
        self._audio_departure_token = (0, 0)
        self._audio_pause_attempted: tuple[int, int] | None = None
        self._away: bool = False
        self._since: Optional[datetime] = None
        self._last_event_source: Optional[str] = None
        self._last_home_reconciliation_id: Optional[str] = None
        self._pending_home_effects: dict[str, tuple[bool, Optional[int], object]] = {}
        self._arrival_effect_tasks: set[asyncio.Task] = set()
        self._event_lock = asyncio.Lock()
        self._off_generation = 0
        self._off_task: Optional[asyncio.Task] = None
        self._off_deadline = float("inf")
        self._off_targets: set[str] = set()
        self._off_bedroom_gradient = None
        self._off_acknowledged: set[str] = set()
        self._off_inventory_known = False
        self._off_failed: set[str] = set()
        self._off_attempts = 0
        self._off_outcome = "inactive"

    # ── State surface ───────────────────────────────────────────────────

    @property
    def away(self) -> bool:
        return self._away

    def status(self) -> dict[str, Any]:
        """JSON-serializable away state for API responses."""
        return {
            "off_convergence": {
                "target_ids": sorted(self._off_targets),
                "acknowledged_ids": sorted(self._off_acknowledged),
                "failed_ids": sorted(self._off_failed),
                "unresolved_ids": sorted(self._off_targets - self._off_acknowledged),
                "unresolved_count": len(self._off_targets - self._off_acknowledged),
                "inventory_known": self._off_inventory_known,
                "attempts": self._off_attempts,
                "outcome": self._off_outcome,
            },
            "away": self._away,
            "since_utc": (
                self._since.astimezone(timezone.utc).isoformat()
                if self._since else None
            ),
            "last_event_source": self._last_event_source,
            "suppression_armed": bool(
                getattr(self._engine, "_external_off_detected", False)
            ),
            # Hard hold = geofence-armed; residual process reports can't
            # clear it (only camera presence / geofence arrive can).
            "suppression_hold": bool(
                getattr(self._engine, "_away_hold", False)
            ),
            "host_return_hold": bool(
                getattr(self._engine, "host_return_hold_active", False)
            ),
        }

    async def load_state(self) -> None:
        """Restore persisted away state on startup.

        A restart while away must re-arm the run_loop suppression —
        otherwise the engine resumes autonomous control of an empty
        apartment and the churn-notification spam returns.
        """
        bedside = self._capture_departure_accent()
        try:
            saved = await self._load_setting(AWAY_STATE_KEY)
        except Exception as e:
            logger.error("Failed to load away state: %s", e, exc_info=True)
            return
        if not saved:
            return
        self._last_home_reconciliation_id = saved.get("home_reconciliation_id")
        if not saved.get("away"):
            return
        self._away = True
        self._last_event_source = saved.get("source")
        since_str = saved.get("since_utc")
        if since_str:
            try:
                self._since = datetime.fromisoformat(since_str)
            except (TypeError, ValueError):
                self._since = None
        self._engine.arm_away_suppression("away_manager:restore")
        self._audio_pause_attempted = await self._set_audio_away(True)
        async with self._event_lock:
            await self._start_off_convergence(bedside)
        logger.info(
            "Away state restored from app_settings (since=%s) — "
            "suppression re-armed", since_str,
        )

    def _state_payload(
        self,
        *,
        away: Optional[bool] = None,
        source: Optional[str] = None,
        reconciliation_id: Optional[str] = None,
    ) -> dict[str, Any]:
        effective_away = self._away if away is None else away
        effective_since = self._since if effective_away else None
        effective_source = self._last_event_source if source is None else source
        effective_reconciliation_id = (
            self._last_home_reconciliation_id
            if reconciliation_id is None else reconciliation_id
        )
        payload = {
            "away": effective_away,
            "since_utc": (
                effective_since.astimezone(timezone.utc).isoformat()
                if effective_since else None
            ),
            "source": effective_source,
        }
        if effective_reconciliation_id is not None:
            payload["home_reconciliation_id"] = effective_reconciliation_id
        return payload

    async def _persist_occupancy_strict(
        self, payload: dict[str, Any], *, transition: str,
    ) -> None:
        """Persist ordinary occupancy before changing runtime suppression."""
        await persist_occupancy_strict(
            payload,
            transition=transition,
            save_setting=self._save_setting,
            load_setting=self._load_setting,
            logger=logger,
        )

    async def _establish_home_locked(
        self, *, state_source: str, engine_source: str,
    ) -> tuple[bool, Optional[int]]:
        """Commit Home and release engine suppression while holding event lock."""
        was_away = self._away
        away_minutes = None
        if self._since is not None:
            away_minutes = int(
                (datetime.now(timezone.utc) - self._since).total_seconds() // 60
            )

        if was_away:
            # Cross-store ordering: clear/persist stale awake authority while
            # Away is still authoritative, then publish durable Home. A crash
            # after the Home write can no longer resurrect a pre-Away wake.
            await self._engine.prepare_home_occupancy_transition(state_source)
            payload = {
                "away": False,
                "since_utc": None,
                "source": state_source,
            }
            await self._persist_occupancy_strict(
                payload, transition=f"HOME ({state_source})",
            )
            self._cancel_off_convergence()
            self._away = False
            await self._set_audio_away(False)
            self._since = None
            self._last_event_source = state_source
            # Generic occupancy reconciliation supersedes any old completed
            # host-return transaction id. Active RETURNING_HOME is gated before
            # this helper is called.
            self._last_home_reconciliation_id = None

        # AwayManager owns the decision; AutomationEngine owns only the runtime
        # suppression implementation. Calling this while already Home preserves
        # the historical soft external-off recovery behavior.
        await self._engine.signal_presence(engine_source)
        return was_away, away_minutes

    def _soft_home_reacquisition_block_reason(self) -> Optional[str]:
        """Return why an already-Home soft suppression must stay armed."""
        if self._away:
            return "away"
        if getattr(self._engine, "host_return_hold_active", False):
            return "returning_home"
        if getattr(self._engine, "_away_hold", False):
            return "hard_away_hold"
        if getattr(self._engine, "current_mode", None) == "sleeping":
            return "sleeping"
        if bool(getattr(self._engine, "manual_override", False)):
            return "manual_override"
        try:
            if self._engine.is_dnd_active():
                return "dnd"
        except Exception:
            return "dnd_unknown"
        return None

    async def _release_soft_home_suppression_locked(
        self, *, source: str, require_presence: bool,
    ) -> tuple[bool, str]:
        """Release only a soft Home suppression when policy evidence permits."""
        if not getattr(self._engine, "_external_off_detected", False):
            return False, "already_clear"
        blocker = self._soft_home_reacquisition_block_reason()
        if blocker is not None:
            return False, blocker
        if require_presence:
            presence = self._presence_getter()
            freshest = getattr(presence, "freshest_strong_presence", None)
            evidence = freshest() if callable(freshest) else None
            if evidence is None or getattr(evidence, "source", None) not in {
                "latitude", "desktop",
            }:
                return False, "no_strong_trusted_presence"

        await self._engine.signal_presence(source)
        released = bool(
            not getattr(self._engine, "_external_off_detected", False)
            and not getattr(self._engine, "_away_hold", False)
        )
        return released, "released" if released else "release_rejected"

    def home_lighting_epoch(self, reconciliation_id: str | None = None):
        """The pending Home decision may veto, never enroll, an extra lamp."""
        if reconciliation_id is not None:
            pending = self._pending_home_effects.get(reconciliation_id)
            return pending[2] if pending is not None else None
        if hasattr(type(self._engine), "bedroom_gradient_epoch"):
            return self._engine.bedroom_gradient_epoch
        return None

    async def _restore_lights(self, accent_epoch):
        options = {"accent_epoch": accent_epoch} if accent_epoch is not None else {}
        return await self._engine.reapply_current_mode(force_resend=True, **options)

    async def _reapply_home_output(self, *, source: str, accent_epoch) -> bool:
        """Best-effort deterministic relight after accepted Home reacquisition."""
        try:
            await self._restore_lights(accent_epoch)
            logger.info("HOME output reacquired (source=%s)", source)
            return True
        except Exception as exc:
            logger.error(
                "HOME output reapply failed (source=%s): %s",
                source, exc, exc_info=True,
            )
            return False

    async def reacquire_home_after_auto(self, *, source: str, accent_epoch=None) -> dict[str, Any]:
        """Complete an explicit Auto reacquisition when fresh presence permits."""
        if accent_epoch is None:
            accent_epoch = self.home_lighting_epoch()
        async with self._event_lock:
            released, reason = await self._release_soft_home_suppression_locked(
                source=f"auto:{source}", require_presence=True,
            )
        reapplied = False
        if released:
            reapplied = await self._reapply_home_output(source=f"auto:{source}", accent_epoch=accent_epoch)
        logger.info(
            "Auto Home reacquisition source=%s released=%s reapplied=%s reason=%s",
            source, released, reapplied, reason,
        )
        return {
            "released": released,
            "reapplied": reapplied,
            "reason": reason,
        }

    async def _persist_home_strict(
        self, *, source: str, reconciliation_id: str,
    ) -> None:
        payload = self._state_payload(
            away=False, source=source, reconciliation_id=reconciliation_id,
        )
        save_error: Optional[Exception] = None
        try:
            await self._save_setting(AWAY_STATE_KEY, payload)
            return
        except Exception as exc:
            save_error = exc
            logger.error(
                "Strict Home persistence raised for reconciliation %s: %s",
                reconciliation_id, exc, exc_info=True,
            )
        try:
            saved = await self._load_setting(AWAY_STATE_KEY)
        except Exception as load_exc:
            raise HomeReconciliationIndeterminate(
                "Home write failed and persisted state could not be read back"
            ) from load_exc
        if (
            isinstance(saved, dict)
            and saved.get("away") is False
            and saved.get("home_reconciliation_id") == reconciliation_id
        ):
            logger.warning(
                "Home reconciliation %s committed despite a write-path exception",
                reconciliation_id,
            )
            return
        if not saved or (isinstance(saved, dict) and saved.get("away") is True):
            raise HomeReconciliationRejected(
                "Home state did not persist; Away remains authoritative"
            ) from save_error
        raise HomeReconciliationIndeterminate(
            "Home write failed and read-back did not match this reconciliation"
        ) from save_error

    async def reconciliation_status(self, reconciliation_id: str) -> dict[str, Any]:
        try:
            saved = await self._load_setting(AWAY_STATE_KEY)
        except Exception as exc:
            raise HomeReconciliationIndeterminate(
                "Persisted away state could not be read"
            ) from exc
        same_transaction = (
            isinstance(saved, dict)
            and saved.get("home_reconciliation_id") == reconciliation_id
        )
        persisted_home = same_transaction and saved.get("away") is False
        superseded_by_away = same_transaction and saved.get("away") is True
        resolved = bool(persisted_home or superseded_by_away)
        runtime = self.status()
        return {
            "outcome": (
                "prepared_home" if persisted_home
                else "superseded_by_away" if superseded_by_away
                else "unresolved"
            ),
            "resolved": resolved,
            "committed": persisted_home,
            "superseded_by_away": superseded_by_away,
            "reconciliation_id": reconciliation_id,
            "persisted_home": persisted_home,
            "away": runtime["away"],
            "suppression_armed": runtime["suppression_armed"],
            "suppression_hold": runtime["suppression_hold"],
            "host_return_hold": runtime["host_return_hold"],
        }

    async def reconcile_home(
        self, *, source: str, reconciliation_id: str,
    ) -> dict[str, Any]:
        """Prepare durable Home while the host-owned RETURNING_HOME hold remains."""
        accent_epoch = self.home_lighting_epoch()
        async with self._event_lock:
            try:
                saved = await self._load_setting(AWAY_STATE_KEY)
            except Exception as exc:
                raise HomeReconciliationIndeterminate(
                    "Persisted away state could not be read before reconciliation"
                ) from exc
            if (
                isinstance(saved, dict)
                and saved.get("home_reconciliation_id") == reconciliation_id
            ):
                if saved.get("away") is True:
                    return await self.reconciliation_status(reconciliation_id)
                self._cancel_off_convergence()
                self._away = False
                await self._set_audio_away(False)
                self._since = None
                self._last_event_source = saved.get("source") or source
                self._last_home_reconciliation_id = reconciliation_id
                return await self.reconciliation_status(reconciliation_id)
            was_away = self._away
            away_minutes = None
            if self._since is not None:
                away_minutes = int(
                    (datetime.now(timezone.utc) - self._since).total_seconds() // 60
                )
            try:
                try:
                    await self._engine.prepare_home_occupancy_transition(source)
                except Exception as exc:
                    raise HomeReconciliationIndeterminate(
                        "Awake lifecycle could not be durably prepared for Home"
                    ) from exc
                await self._persist_home_strict(
                    source=source, reconciliation_id=reconciliation_id,
                )
            except HomeReconciliationRejected:
                self._away = True
                await self._set_audio_away(True)
                self._engine.arm_away_suppression(
                    f"home_reconciliation_failed:{source}"
                )
                raise
            self._cancel_off_convergence()
            self._away = False
            await self._set_audio_away(False)
            self._since = None
            self._last_event_source = source
            self._last_home_reconciliation_id = reconciliation_id
            self._pending_home_effects[reconciliation_id] = (was_away, away_minutes, accent_epoch)
            proof = await self.reconciliation_status(reconciliation_id)
            if not proof["resolved"]:
                raise HomeReconciliationIndeterminate(
                    "Home reconciliation could not prove durable preparation"
                )
            logger.info(
                "HOME prepared (source=%s, transaction=%s)", source, reconciliation_id,
            )
            return proof

    async def activate_home_reconciliation(
        self, *, source: str, reconciliation_id: str,
    ) -> dict[str, Any]:
        """Release only the host-owned hold after hostctl has published HOME."""
        async with self._event_lock:
            proof = await self.reconciliation_status(reconciliation_id)
            if not proof["resolved"]:
                raise HomeReconciliationRejected(
                    "Home reconciliation is not durably resolved"
                )
            superseded = bool(proof["superseded_by_away"] or self._away)
            await self._engine.complete_host_return(
                f"home_reconciliation:{source}",
                release_away=not superseded,
            )
            changed, away_minutes, _ = self._pending_home_effects.pop(
                reconciliation_id, (False, None, None)
            )
            runtime = self.status()
            if runtime["host_return_hold"]:
                raise HomeReconciliationIndeterminate(
                    "Host Return Home hold did not release"
                )
            if not superseded and (
                runtime["away"]
                or runtime["suppression_armed"]
                or runtime["suppression_hold"]
            ):
                raise HomeReconciliationIndeterminate(
                    "Prepared Home could not release Away suppression"
                )
            return {
                **proof,
                "activated": True,
                "changed": changed and not superseded,
                "effects_required": changed and not superseded,
                "away_minutes": away_minutes,
                "away": runtime["away"],
                "suppression_armed": runtime["suppression_armed"],
                "suppression_hold": runtime["suppression_hold"],
                "host_return_hold": runtime["host_return_hold"],
            }

    async def _config(self) -> dict[str, Any]:
        try:
            saved = await self._load_setting(AWAY_CONFIG_KEY)
        except Exception:
            saved = None
        cfg = dict(DEFAULT_CONFIG)
        if isinstance(saved, dict):
            cfg.update(saved)
        return cfg

    # ── Event entry point ───────────────────────────────────────────────

    async def handle_event(self, event: str, source: str) -> dict[str, Any]:
        """Process a geofence event. ``event`` is ``leave`` or ``arrive``."""
        bedside = self._capture_departure_accent() if event == "leave" else None
        accent_epoch = self.home_lighting_epoch() if event == "arrive" else None
        manual_revision = (
            self._audio_ownership.capture_manual_intent()
            if self._audio_ownership is not None else 0
        )
        if event == "leave":
            self._mode_audio_revision += 1
            self._mode_audio_token = None
        arrival_minutes: Optional[int] = None
        changed = False
        async with self._event_lock:
            if event == "leave":
                if self._away:
                    return {"status": "ok", "away": True, "changed": False}
                pause_token = await self._on_leave(source, manual_revision, bedside)

            elif event != "arrive":
                return {"status": "error", "detail": f"unknown event: {event!r}"}

            elif getattr(self._engine, "host_return_hold_active", False):
                logger.info(
                    "Geofence arrive deferred while host is RETURNING_HOME (source=%s)",
                    source,
                )
                return {
                    "status": "deferred_returning_home",
                    "away": self._away,
                    "changed": False,
                }

            elif self._away:
                changed, arrival_minutes = await self._establish_home_locked(
                    state_source=source, engine_source=f"geofence:{source}",
                )
            else:
                # Region jitter or a delayed duplicate ARRIVE is not a new
                # Home lifecycle transition and cannot override intentional
                # darkness. Explicit Auto or a bounded physical return edge
                # owns soft-suppression reacquisition while already Home.
                return {"status": "ok", "away": False, "changed": False}

        if event == "leave":
            await self._pause_departure(pause_token)
            return {"status": "ok", "away": self._away, "changed": True}

        if changed:
            await self.run_arrival_effects(
                source=source, away_minutes=arrival_minutes, accent_epoch=accent_epoch,
            )
        return {"status": "ok", "away": False, "changed": changed}

    async def handle_presence_observation(self, reading: Any) -> dict[str, Any]:
        """Reconcile strong camera evidence through the occupancy owner.

        Physical evidence may establish/retain Home for Anthony *or a guest*.
        Only current strong source-qualified evidence accepted by PresenceFusion
        is eligible. When already Away, evidence captured before the LEAVE
        timestamp is stale and cannot undo that departure.
        """
        presence = self._presence_getter()
        freshest = getattr(presence, "freshest_strong_presence", None)
        if freshest is None:
            return {
                "status": "ignored", "away": self._away, "changed": False,
                "reason": "presence_unavailable",
            }
        evidence = freshest()
        if evidence is None or getattr(evidence, "source", None) not in {
            "latitude", "desktop",
        }:
            return {
                "status": "ok", "away": self._away, "changed": False,
                "reason": "no_strong_trusted_presence",
            }

        evidence_at = getattr(evidence, "captured_at", None)
        if evidence_at is None:
            return {
                "status": "ok", "away": self._away, "changed": False,
                "reason": "missing_capture_time",
            }
        reacquired = bool(
            getattr(presence, "is_strong_presence_reacquisition", lambda _: False)(
                reading
            )
        )

        changed = False
        suppression_released = False
        release_reason = "not_needed"
        away_minutes: Optional[int] = None
        state_source = f"camera:{evidence.source}"
        accent_epoch = self.home_lighting_epoch()
        async with self._event_lock:
            if getattr(self._engine, "host_return_hold_active", False):
                return {
                    "status": "deferred_returning_home",
                    "away": self._away,
                    "changed": False,
                    "reason": "host_return_hold",
                }

            if (
                self._away
                and self._since is not None
                and evidence_at <= self._since
            ):
                return {
                    "status": "ok", "away": True, "changed": False,
                    "reason": "pre_leave_presence",
                }

            if self._away:
                changed, away_minutes = await self._establish_home_locked(
                    state_source=state_source, engine_source=state_source,
                )
            else:
                suppression_active = bool(
                    getattr(self._engine, "_external_off_detected", False)
                    or getattr(self._engine, "_away_hold", False)
                )
                if not suppression_active:
                    return {
                        "status": "ok", "away": False, "changed": False,
                        "reason": "already_home",
                    }
                if not reacquired:
                    return {
                        "status": "ok", "away": False, "changed": False,
                        "reason": "steady_presence_suppression_held",
                    }
                suppression_released, release_reason = (
                    await self._release_soft_home_suppression_locked(
                        source=state_source, require_presence=False,
                    )
                )

        output_reapplied = False
        if changed or suppression_released:
            # A physical reconciliation is not necessarily an arrival (Anthony
            # may have left while a guest stayed), so restore current authority
            # without welcome TTS, staged vibe, or arrival notification.
            output_reapplied = await self._reapply_home_output(source=state_source, accent_epoch=accent_epoch)

        return {
            "status": "ok",
            "away": False,
            "changed": changed,
            "reason": (
                "physical_reacquisition"
                if suppression_released and not changed
                else release_reason
                if not changed and release_reason != "not_needed"
                else "physical_presence"
            ),
            "source": state_source,
            "away_minutes": away_minutes,
            "suppression_released": suppression_released,
            "output_reapplied": output_reapplied,
        }

    # ── Leave ───────────────────────────────────────────────────────────

    async def _on_leave(
        self, source: str, manual_revision: int, bedside,
    ) -> tuple[int, int] | None:
        since = datetime.now(timezone.utc)
        payload: dict[str, Any] = {
            "away": True,
            "since_utc": since.isoformat(),
            "source": source,
        }
        if self._last_home_reconciliation_id is not None:
            payload["home_reconciliation_id"] = self._last_home_reconciliation_id
        await self._persist_occupancy_strict(
            payload, transition=f"AWAY ({source})",
        )

        # Publish runtime state only after the durable write succeeds. A crash
        # after persistence but before suppression is safe on restart because
        # load_state() re-arms Away from the committed record.
        self._away = True
        self._since = since
        self._last_event_source = source
        current = asyncio.current_task()
        for task in list(self._arrival_effect_tasks):
            if task is not current and not task.done():
                task.cancel()
        logger.info("LEAVE (source=%s) — arming suppression, lights off", source)

        # 1. Suppress autonomous setters FIRST so no run_loop tick can
        #    re-light the apartment between our off-write and the next
        #    _check_external_off detection (up to 60s race otherwise).
        self._engine.arm_away_suppression(f"geofence:{source}")

        departure_token = await self._set_audio_away(True, manual_revision)
        cfg = await self._config()
        pause_token = (
            departure_token
            if cfg.get("pause_music_on_leave", True) else None
        )

        await self._start_off_convergence(bedside)

        # This single notice precedes the cancellable music pause. Only the
        # completed lighting attempt and committed Away state are known here.
        lights = "Lights off." if self._off_outcome == "converged" else "Some lights may still be on."
        await self._notify(
            title="Away mode", body=f"Away mode is active. {lights}", kind="away",
        )
        return pause_token

    async def _set_audio_away(
        self, away: bool, manual_revision: int | None = None,
    ) -> tuple[int, int]:
        if away == self._audio_away_active:
            return self._audio_departure_token
        self._audio_away_active = away
        authority = self._audio_ownership
        if manual_revision is None:
            manual_revision = authority.capture_manual_intent() if authority else 0
        revision = (
            await authority.set_lifecycle_away(away) if authority
            else self._audio_departure_token[1] + 1
        )
        self._audio_departure_token = (manual_revision, revision)
        return self._audio_departure_token

    async def on_audio_mode_change(self, mode: str) -> None:
        """Semantic Away may pause once, but cannot establish physical absence."""
        authority = self._audio_ownership
        manual_revision = authority.capture_manual_intent() if authority else 0
        token = None
        async with self._event_lock:
            if mode != "away":
                self._mode_audio_active = False
                self._mode_audio_revision += 1
                self._mode_audio_token = None
            elif not self._away and not self._mode_audio_active:
                self._mode_audio_active = True
                self._mode_audio_revision += 1
                token = (manual_revision, -self._mode_audio_revision)
                self._mode_audio_token = token
                cfg = await self._config()
                if not cfg.get("pause_music_on_leave", True):
                    token = None
        await self._pause_departure(token)

    def _pause_is_current(self, token: tuple[int, int]) -> bool:
        if token[1] < 0:
            return (
                not self._away and self._mode_audio_active
                and token == self._mode_audio_token
                and token[0] == (
                    self._audio_ownership.capture_manual_intent()
                    if self._audio_ownership else 0
                )
            )
        return (
            self._audio_away_active and token == self._audio_departure_token
            and (self._audio_ownership is None
                 or self._audio_ownership.departure_is_current(*token))
        )

    async def _pause_departure(self, token: tuple[int, int] | None) -> None:
        """Best effort outside occupancy lock so newer Home can cancel reads."""
        if token is None or not self._pause_is_current(token):
            return
        semantic = token[1] < 0
        if token == (self._mode_pause_attempted if semantic else self._audio_pause_attempted):
            return
        if semantic:
            self._mode_pause_attempted = token
        else:
            self._audio_pause_attempted = token
        try:
            sonos = self._sonos_getter()
            if not sonos or not sonos.connected:
                return
            if self._audio_ownership is None:
                # Standalone compatibility; production always injects authority.
                status = await asyncio.wait_for(sonos.get_status(), timeout=5.0)
                if (self._pause_is_current(token)
                        and (status or {}).get("state") == "PLAYING"):
                    await sonos.pause()
                return
            evidence = await asyncio.wait_for(
                sonos.get_playback_ownership_evidence(), timeout=5.0,
            )
            if not evidence or evidence.get("transport_state") != "PLAYING":
                return

            async def pause() -> bool:
                return await sonos.pause_if_playback_unchanged(
                    evidence,
                    still_allowed=lambda: self._pause_is_current(token),
                )

            if semantic:
                await self._audio_ownership.run_mode_pause(
                    token[0], lambda: self._pause_is_current(token), pause,
                )
            else:
                await self._audio_ownership.run_departure_pause(*token, pause)
        except Exception as exc:
            logger.warning("LEAVE Sonos pause failed: %s", exc)

    # ── Arrive ──────────────────────────────────────────────────────────

    async def run_arrival_effects(
        self,
        *,
        source: str,
        away_minutes: Optional[int],
        accent_epoch=None,
    ) -> None:
        """Run best-effort welcome effects; a newer LEAVE cancels this task."""
        task = asyncio.current_task()
        if task is not None:
            self._arrival_effect_tasks.add(task)
        try:
            if self._away:
                logger.info(
                    "ARRIVE effects skipped (source=%s) — apartment is Away again",
                    source,
                )
                return
            await self._run_arrival_effects_unlocked(
                source=source,
                away_minutes=away_minutes,
                accent_epoch=accent_epoch,
            )
        except asyncio.CancelledError:
            logger.info(
                "ARRIVE effects cancelled by newer occupancy event (source=%s)",
                source,
            )
            return
        finally:
            if task is not None:
                self._arrival_effect_tasks.discard(task)

    async def _run_arrival_effects_unlocked(
        self,
        *,
        source: str,
        away_minutes: Optional[int],
        accent_epoch,
    ) -> None:
        """Run welcome effects without owning the occupancy event lock."""
        # Reconciliation does not promise a physical acknowledgement per lamp.
        lighting = "lighting refresh requested"
        try:
            if await self._restore_lights(accent_epoch) is False:
                lighting = "lighting refresh not confirmed"
        except Exception as e:
            lighting = "lighting refresh failed"
            logger.error("ARRIVE — light reapply failed: %s", e, exc_info=True)
        if self._away:
            return

        vibe = None
        try:
            vibe_router = self._vibe_router_getter()
            if vibe_router is not None:
                result = await vibe_router.apply_pending_arrival(
                    source=f"arrival:{source}",
                )
                if result is not None:
                    applied = result.get("status") == "ok" and result.get("applied", True) is True
                    vibe = "staged vibe applied" if applied else "staged vibe not applied"
        except Exception as e:
            vibe = "staged vibe not confirmed"
            logger.error("ARRIVE — pending vibe apply failed: %s", e, exc_info=True)
        if self._away:
            return

        cfg = await self._config()
        if self._away:
            return
        if cfg.get("welcome_tts", True) and self._welcome_tts_allowed():
            try:
                tts = self._tts_getter()
                if tts:
                    await tts.speak(str(cfg.get(
                        "welcome_tts_text", DEFAULT_CONFIG["welcome_tts_text"],
                    )))
            except Exception as e:
                logger.warning("ARRIVE — welcome TTS failed: %s", e)
        if self._away:
            return

        duration = f" after {away_minutes} min away" if away_minutes is not None else ""
        effects = f"{lighting}, {vibe}" if vibe else lighting
        body = f"Welcome home{duration}. {effects.capitalize()}."
        await self._notify(
            title="Welcome home", body=body, kind="welcome_home",
        )

    def _welcome_tts_allowed(self) -> bool:
        """Quiet-hours + DND + sleeping gate for the welcome line."""
        try:
            if self._engine.is_dnd_active():
                return False
            if self._engine.current_mode == "sleeping":
                return False
            if self._engine._get_time_period() == "late_night":
                return False
        except Exception:
            return False
        return True

    # ── Notification helper ─────────────────────────────────────────────

    async def _notify(self, *, title: str, body: str, kind: str) -> None:
        try:
            notifier = self._notifier_getter()
            if notifier:
                await notifier.emit_alert(
                    title=title, body=body, kind=kind, force=False,
                )
        except Exception as e:
            logger.warning("Away notification (%s) failed: %s", kind, e)

    def _cancel_off_convergence(self) -> None:
        self._off_generation += 1
        if self._off_task is not None and not self._off_task.done():
            self._off_task.cancel()
        if self._off_outcome == "pending":
            self._off_outcome = "superseded"

    async def close(self) -> None:
        """Drain the sole retry task without releasing suppression."""
        self._cancel_off_convergence()
        if self._off_task is not None:
            await asyncio.gather(self._off_task, return_exceptions=True)
            self._off_task = None

    def _off_current(self, generation: int) -> bool:
        return bool(generation == self._off_generation and self._away
                    and self._engine._away_hold and self._engine._external_off_detected)

    def _capture_departure_accent(self):
        capture = getattr(self._engine, "capture_bedroom_gradient_departure", None)
        return capture() if callable(capture) else None

    async def _start_off_convergence(self, bedside) -> None:
        # Caller holds occupancy lock; only current OFF intent is retained.
        self._cancel_off_convergence()
        generation = self._off_generation
        # Retrying a departure must never enroll a replacement fixture.
        self._off_bedroom_gradient = bedside
        self._off_targets = {bedside[0]} if bedside is not None else set()
        self._off_acknowledged = set()
        self._off_inventory_known = False
        self._off_failed = set()
        self._off_attempts = 0
        self._off_outcome = "pending"
        started = time.monotonic()
        self._off_deadline = started + OFF_RETRY_WINDOW_S
        await self._attempt_off(generation)
        if self._off_outcome == "pending":
            self._off_task = asyncio.create_task(
                self._retry_off(generation), name="away-off-convergence")

    async def _attempt_off(self, generation: int) -> None:
        if not self._off_current(generation):
            return
        self._off_attempts += 1
        hue = self._hue_getter()
        if hue is None:
            return
        bedside_id, send_bedside_off = self._off_bedroom_gradient or (None, None)

        def ordinary(ids):
            # An engine with enrollment delegates the accessory separately.
            # Legacy inventory providers already own their fixture list.
            if hasattr(self._engine, "bedroom_gradient_binding"):
                return set(ids).intersection(ALL_LIGHT_IDS)
            return set(ids)

        self._off_targets.update(ordinary(getattr(hue, "known_light_ids", ())))
        if not hue.connected or hue.breaker_open:
            return
        try:
            if not self._off_inventory_known:
                lights = await hue.get_all_lights()
                ids = ordinary(str(light["light_id"]) for light in lights)
                self._off_targets.update(ids)
                self._off_inventory_known = bool(ids)

            async def write_unresolved():
                for light_id in sorted(ordinary(self._off_targets - self._off_acknowledged)):
                    if not self._off_current(generation):
                        return
                    # Do not begin more bridge I/O beyond the retry window.
                    # In-flight canonical writes still settle under #323.
                    if time.monotonic() >= self._off_deadline:
                        return
                    if not hue.connected or hue.breaker_open:
                        return
                    try:
                        result = await hue.set_light(light_id, {
                            "on": False, "transitiontime": LEAVE_FADE_TRANSITIONTIME})
                    except Exception:
                        result = False
                        logger.warning("Away OFF failed for light %s", light_id, exc_info=True)
                    if result is True:
                        self._off_acknowledged.add(light_id)
                        self._off_failed.discard(light_id)
                    else:
                        self._off_failed.add(light_id)

            boundary = getattr(hue, "_transition_boundary", None)
            if boundary is not None:
                async with boundary.serialized():
                    await write_unresolved()
            else:
                await write_unresolved()
        except Exception:
            logger.warning("Away OFF attempt failed", exc_info=True)
        if bedside_id is not None and bedside_id not in self._off_acknowledged:
            def still_away():
                return self._off_current(generation) and time.monotonic() < self._off_deadline

            if still_away():
                result = await send_bedside_off(LEAVE_FADE_TRANSITIONTIME, still_away=still_away)
                if not self._off_current(generation):
                    return
                if result is True:
                    self._off_acknowledged.add(bedside_id)
                    self._off_failed.discard(bedside_id)
                else:
                    self._off_failed.add(bedside_id)
        if self._off_inventory_known and self._off_targets <= self._off_acknowledged:
            self._off_outcome = "converged"
        logger.info("Away OFF attempt=%s outcome=%s unresolved=%s inventory_known=%s",
                    self._off_attempts, self._off_outcome,
                    sorted(self._off_targets - self._off_acknowledged),
                    self._off_inventory_known)

    async def _retry_off(self, generation: int) -> None:
        try:
            # Bounds sleeps, inventory reads, and lock contention. Canonical
            # Hue mutation cancellation still retains the physical I/O fence.
            async with asyncio.timeout(max(0, self._off_deadline - time.monotonic())):
                for delay in OFF_RETRY_DELAYS:
                    await asyncio.sleep(delay)
                    async with self._event_lock:
                        if not self._off_current(generation):
                            return
                        if time.monotonic() >= self._off_deadline:
                            break
                        await self._attempt_off(generation)
                        if self._off_outcome == "converged":
                            return
        except TimeoutError:
            pass
        except asyncio.CancelledError:
            return
        if self._off_current(generation):
            self._off_outcome = "exhausted"
            logger.warning("Away OFF exhausted: %s", self.status()["off_convergence"])
