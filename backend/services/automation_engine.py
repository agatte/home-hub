"""
Autonomous light engine — time-based + activity-driven light automation.

Combines time-of-day rules with PC activity detection and ambient noise
monitoring to automatically set the optimal lighting. Manual overrides from
the dashboard take priority and persist until the next activity change or
a 4-hour timeout.

Supports per-light control for modes that need different lights doing
different things (e.g., watching mode: bedroom lamp syncs to screen,
others off; fire-and-ice party: warm/cool split across rooms).
"""
import asyncio
import logging
import random
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from backend.config import settings
from backend.services.bedroom_gradient import BedroomGradient, pin_gradient_enrollment, release_gradient_enrollment

# Mode priority, autonomous-source sets, schedule dataclasses, time rules, and
# tuning constants live in automation_constants.py (step 1 of the GH#86
# decomposition). Imported with explicit `X as X` re-export aliases so existing
# `from backend.services.automation_engine import X` callers (tests, routes)
# keep working and ruff's unused-import fix leaves them alone.
from backend.services.automation_constants import (
    ASLEEP_STAMP_FAILSAFE_HOURS as ASLEEP_STAMP_FAILSAFE_HOURS,
    AUTONOMOUS_PUSH_SOURCES as AUTONOMOUS_PUSH_SOURCES,
    DND_STATE_KEY as DND_STATE_KEY,
    GAMEDAY_SCHEDULE_TARGETS,
    GAMEDAY_SYNTHETIC_PREGAME_SOURCE,
    FIXTURE_COMFORT_DESK_STICKY_SECONDS as FIXTURE_COMFORT_DESK_STICKY_SECONDS,
    IDLE_AMBIENT_RELAX_DWELL_SECONDS as IDLE_AMBIENT_RELAX_DWELL_SECONDS,
    RECENT_DESK_ATTENDANCE_SECONDS as RECENT_DESK_ATTENDANCE_SECONDS,
    MODE_PRIORITY as MODE_PRIORITY,
    PHYSICAL_CONTEXT_DESK_ABSENCE_SECONDS as PHYSICAL_CONTEXT_DESK_ABSENCE_SECONDS,
    PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS as PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS,
    PHYSICAL_CONTEXT_PRESENCE_LOSS_SECONDS as PHYSICAL_CONTEXT_PRESENCE_LOSS_SECONDS,
    PHYSICAL_CONTEXT_PROCESS_DEVICE_LIMIT as PHYSICAL_CONTEXT_PROCESS_DEVICE_LIMIT,
    SLEEPING_WAKE_DESKTOP_MAX_IDLE_SECONDS as SLEEPING_WAKE_DESKTOP_MAX_IDLE_SECONDS,
    SLEEPING_WAKE_DETECTED_AT_FUTURE_SKEW_SECONDS as SLEEPING_WAKE_DETECTED_AT_FUTURE_SKEW_SECONDS,
    SLEEPING_WAKE_DETECTED_AT_MAX_AGE_SECONDS as SLEEPING_WAKE_DETECTED_AT_MAX_AGE_SECONDS,
    SLEEPING_WAKE_INPUT_QUANTIZATION_SECONDS as SLEEPING_WAKE_INPUT_QUANTIZATION_SECONDS,
    SLEEPING_WAKE_INTERACTIVE_MODES as SLEEPING_WAKE_INTERACTIVE_MODES,
    PHYSICAL_CONTEXT_PROCESS_VETO_SECONDS as PHYSICAL_CONTEXT_PROCESS_VETO_SECONDS,
    PRESERVE_PER_LIGHT_OVERRIDE_SOURCES as PRESERVE_PER_LIGHT_OVERRIDE_SOURCES,
    RECENT_PROCESS_WORKING_SECONDS as RECENT_PROCESS_WORKING_SECONDS,
    RESCUE_OVERRIDE_SOURCES as RESCUE_OVERRIDE_SOURCES,
    SCREEN_SYNC_FRESH_SECONDS as SCREEN_SYNC_FRESH_SECONDS,
    SCREEN_SYNC_MODES as SCREEN_SYNC_MODES,
    SOURCE_STALE_SECONDS as SOURCE_STALE_SECONDS,
    TZ as TZ,
    USER_CLEAR_AUTO_PUSH_COOLDOWN_SECONDS as USER_CLEAR_AUTO_PUSH_COOLDOWN_SECONDS,
    WATCHING_SLEEP_GUARD_DWELL_SECONDS as WATCHING_SLEEP_GUARD_DWELL_SECONDS,
    WATCHING_SLEEP_GUARD_OVERRIDE_MIN_AGE_SECONDS as WATCHING_SLEEP_GUARD_OVERRIDE_MIN_AGE_SECONDS,
    WEEKDAY_TIME_RULES as WEEKDAY_TIME_RULES,
    WEEKEND_TIME_RULES as WEEKEND_TIME_RULES,
    ZONE_POSTURE_RULE_DWELL_SECONDS as ZONE_POSTURE_RULE_DWELL_SECONDS,
    ZONE_POSTURE_RULE_DWELL_SOCIAL_SECONDS as ZONE_POSTURE_RULE_DWELL_SOCIAL_SECONDS,
    ZONE_POSTURE_RULE_ELIGIBLE_MODES as ZONE_POSTURE_RULE_ELIGIBLE_MODES,
    ZONE_POSTURE_RULE_SOCIAL_MIN_AGE_SECONDS as ZONE_POSTURE_RULE_SOCIAL_MIN_AGE_SECONDS,
    ZONE_POSTURE_RULE_WEEKEND_AFTERNOON_HOUR as ZONE_POSTURE_RULE_WEEKEND_AFTERNOON_HOUR,
    DaySchedule as DaySchedule,
    ScheduleConfig as ScheduleConfig,
)
from backend.services.dnd_manager import DndManager
from backend.services.engine_state import EngineState
from backend.services.light_applicator import (
    LightApplicator, LightApplyResult, mode_apply_epoch, mode_physical_validator, mode_light_receipts,
)
from backend.services.lighting_transition_boundary import LightingTransitionBoundary
from backend.services.lighting_authority import LightingLease, LightingSemanticField
from backend.services.light_override_manager import LightOverrideManager
from backend.services.living_room_atmosphere import (
    ATMOSPHERE_TRANSITION_TIME,
    LIVING_ROOM_ATMOSPHERE_LIGHT_IDS,
    AtmospherePlan,
    LivingRoomAtmosphereCurator,
    bound_living_room_atmosphere_brightness,
    merge_living_room_atmosphere,
    preserve_atmosphere_effect_scope,
)
from backend.services.pipeline_broadcaster import PipelineBroadcaster
from math import isfinite

from backend.services.navigation_activity_policy import (
    evaluate_override_expiry,
    has_fresh_mode_replacement,
    is_recent_desktop_interaction as _is_recent_desktop_interaction,
    override_is_user_owned,
    project_activity,
    project_current_mode,
    project_effective_mode,
    project_house_state,
)
from backend.services.working_light_composition import (
    apply_working_brightness,
    apply_working_fixture_comfort,
    apply_working_functional_weather,
    apply_working_gaming_surround_noop,
    apply_working_learner_overlay,
    apply_working_lux,
    apply_working_post_sunset_warmth,
    apply_working_weather_adjust,
    apply_working_zone_posture,
)

logger = logging.getLogger("home_hub.automation")

# Effect lifecycle (Hue v2 dynamic effects + weather-effect mapping +
# WEATHER_SKIP_MODES) lives in effect_manager.py. Re-exported below at
# module scope for back-compat with callers that import them from this
# module.

# Lighting tunables + the per-light state lookup table live in
# light_state_calculator.py. Re-exported below at module scope for
# back-compat with callers that imported them from this module.
from backend.services.light_state_calculator import (  # noqa: E402
    ACTIVITY_LIGHT_STATES,
    ALL_LIGHT_IDS,
    BED_RECLINED_L1_NIGHT_DEFAULT,
    BED_RECLINED_L1_RATIO,
    BED_RECLINED_L2_WATCHING_BRI,
    DEFAULT_MODE_BRIGHTNESS,
    EFFECT_AUTO_MAP,
    LUX_STALE_SECONDS,
    LEGACY_TIME_BASED_LIGHT_IDS,
    MODE_TRANSITION_TIME,
    GamingContext,
    GamingResolution,
    RELAX_DRIFT_LIGHT_IDS,
    WINDDOWN_RAMP_MINUTES,
    ZONE_POSTURE_FRESHNESS_SECONDS,
    adjust_single_light as _adjust_single_light_pure,
    apply_brightness_multiplier as _calc_apply_brightness_multiplier,
    apply_general_desk_lux_balance as _apply_general_desk_lux_balance,
    apply_desk_camera_fill,
    NAVIGATION_DESK_STICKY_SECONDS,
    presence_authority_ready,
    DESK_COLORED_FILL,
    apply_functional_weather_brightness as _calc_apply_functional_weather_brightness,
    apply_gaming_day_surround_brightness as _calc_apply_gaming_day_surround_brightness,
    apply_lux_multiplier as _calc_apply_lux_multiplier,
    apply_weather_adjust as _calc_apply_weather_adjust,
    apply_zone_overlay as _calc_apply_zone_overlay,
    classify_weather as _classify_weather_pure,
    enforce_fixture_comfort_invariants as _enforce_fixture_comfort_invariants,
    enforce_post_sunset_ct_warmth as _enforce_post_sunset_ct_warmth,
    get_functional_weather_light_ids as _get_functional_weather_light_ids,
    get_functional_weather_multiplier as _get_functional_weather_multiplier,
    get_mode_state_table as _get_mode_state_table,
    get_time_period as _calc_get_time_period,
    resolve_evening_start as _calc_resolve_evening_start,
    interpolate_gaming_state,
    compose_generic_gaming_twilight,
    lerp_light_state as _lerp_light_state,
    lux_to_multiplier,
    morning_ramp as _morning_ramp,
    resolve_activity_state as _resolve_activity_state,
    resolve_gaming_lighting,
)
from backend.services.effect_manager import (  # noqa: E402
    EffectManager,
    mode_accent_lease,
    WEATHER_EFFECT_SKIP_MODES,
    WEATHER_SKIP_MODES,
)


# Gaming changes are semantic compositions, not a single short mode snap.
# Values are Hue deciseconds. Scheduled evolution stays slower than
# entry/profile changes; the existing 30-minute evening ramp supplies the
# small intermediate targets.
GENERAL_SUNSET_RAMP_MINUTES = 30  # Gradual Home+General twilight handoff (#370)


GAMING_TRANSITION_TIME: dict[str, int | None] = {
    "activity_entry": 20,
    "profile_acquire": 20,
    "game_switch": 25,
    "profile_release": 20,
    "scheduled_evolution": 100,
    "context_adjustment": 15,
    "scene_release": 20,
    "steady": None,
}

# A color-space handoff must leave useful room light established.  L1 plus the
# paired kitchen pendants are the functional anchor; L2/L5/L6 can change while
# that group remains visible.  The kitchen is deliberately never split.
_GAMING_HANDOFF_GROUPS: tuple[tuple[str, ...], ...] = (
    ("2", "5", "6"),
    ("1", "3", "4"),
)


@dataclass(frozen=True)
class _GamingPlanSnapshot:
    """Detached stable Gaming resolution retained for comparison/diagnostics."""

    requested_game: Optional[str]
    selected_profile: Optional[str]
    schedule_type: Optional[str]
    period: Optional[str]
    selected_variant: Optional[tuple[Optional[str], str]]
    fallback_reason: Optional[str]
    legacy_daytime_exception: bool
    state: dict[str, dict[str, Any]]

    @classmethod
    def from_resolution(cls, resolution: GamingResolution) -> "_GamingPlanSnapshot":
        return cls(
            requested_game=resolution.context.game_slug,
            selected_profile=resolution.selected_profile.game_slug,
            schedule_type=resolution.context.schedule_type,
            period=resolution.context.period,
            selected_variant=tuple(resolution.selected_variant),
            fallback_reason=resolution.fallback_reason,
            legacy_daytime_exception=resolution.legacy_daytime_exception,
            state={light_id: light.copy() for light_id, light in resolution.state.items()},
        )

    def diagnostics(self, transition_reason: Optional[str]) -> dict[str, Any]:
        return {
            "requested_game": self.requested_game,
            "selected_profile": self.selected_profile,
            "schedule_type": self.schedule_type,
            "period": self.period,
            "selected_variant": (
                {
                    "schedule_type": self.selected_variant[0],
                    "period": self.selected_variant[1],
                }
                if self.selected_variant is not None
                else None
            ),
            "fallback_reason": self.fallback_reason,
            "legacy_daytime_exception": self.legacy_daytime_exception,
            "transition_reason": transition_reason,
        }


def _extract_game_factor(factors: Optional[list[dict]]) -> Optional[str]:
    """Pull the ``game`` factor's value off an activity report's factor list.

    The PC-agent emits ``{"key": "game", "value": "<slug>", ...}`` when a game
    with a dedicated lighting profile is active (see
    ``pc_agent.activity_detector._resolve_active_game``). Returns the stripped
    slug, or None when no game factor is present. Mirrors ``lol_champion_service.
    _extract_champion``.
    """
    if not factors:
        return None
    for f in factors:
        if not isinstance(f, dict) or f.get("key") != "game":
            continue
        val = f.get("value") or f.get("display")
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None



def _factor_value(factors: Optional[list[dict]], key: str) -> object:
    """Return a factor value by key, tolerating older/partial factor rows."""
    if not factors:
        return None
    for factor in factors:
        if isinstance(factor, dict) and factor.get("key") == key:
            return factor.get("value")
    return None


def _string_factor(factors: Optional[list[dict]], key: str) -> Optional[str]:
    value = _factor_value(factors, key)
    if not isinstance(value, str):
        return None
    normalized = value.strip()
    return normalized or None


def _number_factor(factors: Optional[list[dict]], key: str) -> Optional[float]:
    value = _factor_value(factors, key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _bool_factor(factors: Optional[list[dict]], key: str) -> Optional[bool]:
    value = _factor_value(factors, key)
    return value if isinstance(value, bool) else None


def _activity_device(factors: Optional[list[dict]]) -> Optional[str]:
    """Best-effort device role for a process report, e.g. desktop/latitude."""
    value = _factor_value(factors, "device")
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    return normalized or None


def _activity_source_key(source: str, factors: Optional[list[dict]]) -> str:
    """Device-qualified source key for freshness/ownership bookkeeping."""
    device = _activity_device(factors)
    if source == "process" and device:
        return f"{source}:{device}"
    return source


@dataclass(frozen=True)
class ProcessObservation:
    """Latest raw process-classifier observation for one device."""

    observed_mode: str
    candidate_mode: Optional[str]
    candidate_reason: Optional[str]
    idle_seconds: Optional[float]
    input_idle_valid: Optional[bool]
    trusted_input_idle_seconds: Optional[float]
    trusted_input_valid: Optional[bool]
    detected_at: Optional[datetime]
    pending_mode: Optional[str]
    pending_dwell_age: Optional[float]
    gaming_qualification: Optional[str]
    source: str
    device: str
    received_at: datetime
    revision: int = 0

    @property
    def committed_mode(self) -> str:
        """Compatibility alias for physical-context consumers."""
        return self.observed_mode

    def as_context(self, now: datetime) -> dict[str, Any]:
        return {
            "observed_mode": self.observed_mode,
            "candidate_mode": self.candidate_mode,
            "candidate_reason": self.candidate_reason,
            "idle_seconds": self.idle_seconds,
            "input_idle_valid": self.input_idle_valid,
            "trusted_input_idle_seconds": self.trusted_input_idle_seconds,
            "trusted_input_valid": self.trusted_input_valid,
            "detected_at": self.detected_at.isoformat() if self.detected_at else None,
            "pending_mode": self.pending_mode,
            "pending_dwell_age": self.pending_dwell_age,
            "gaming_qualification": self.gaming_qualification,
            "source": self.source,
            "device": self.device,
            "received_at": self.received_at.isoformat(),
            "revision": self.revision,
            "age_seconds": (now - self.received_at).total_seconds(),
        }


@dataclass(frozen=True)
class ProcessSemanticEvidence:
    """Accepted process semantic evidence for one device."""

    committed_mode: str
    candidate_mode: Optional[str]
    candidate_reason: Optional[str]
    idle_seconds: Optional[float]
    pending_mode: Optional[str]
    pending_dwell_age: Optional[float]
    gaming_qualification: Optional[str]
    source: str
    device: str
    received_at: datetime
    revision: int = 0

    def as_context(self, now: datetime) -> dict[str, Any]:
        return {
            "committed_mode": self.committed_mode,
            "candidate_mode": self.candidate_mode,
            "candidate_reason": self.candidate_reason,
            "idle_seconds": self.idle_seconds,
            "pending_mode": self.pending_mode,
            "pending_dwell_age": self.pending_dwell_age,
            "gaming_qualification": self.gaming_qualification,
            "source": self.source,
            "device": self.device,
            "received_at": self.received_at.isoformat(),
            "revision": self.revision,
            "age_seconds": (now - self.received_at).total_seconds(),
        }


@dataclass(frozen=True)
class PhysicalContextProcessArbitration:
    """One source-qualified process vote for couch authority."""

    state: str
    reason: str
    evidence: Optional[ProcessObservation | ProcessSemanticEvidence] = None

    def as_context(self, now: datetime) -> dict[str, Any]:
        result: dict[str, Any] = {
            "state": self.state,
            "reason": self.reason,
        }
        if self.evidence is not None:
            result.update(self.evidence.as_context(now))
            if isinstance(self.evidence, ProcessObservation):
                # Arbitration remains backward-compatible for diagnostics while
                # the raw observation layer names its detector value honestly.
                result["committed_mode"] = self.evidence.observed_mode
        return result


@dataclass(frozen=True)
class DeskAuthorityState:
    """Caller-owned #370 policy state; never an actuation lease."""

    selection: Optional[tuple[str, str]] = None
    desk_expires_at: Optional[datetime] = None
    loss_started_at: Optional[datetime] = None


@dataclass(frozen=True)
class DeskAuthorityDecision:
    state: DeskAuthorityState
    disposition: str
    selection: Optional[tuple[str, str]]
    next_deadline: Optional[datetime]


@dataclass(frozen=True)
class _PendingExternalOffRead:
    power_generation: int
    completed_ns: int


@dataclass(frozen=True)
class ExternalOffLitSnapshot:
    hue: object
    bridge: object
    light_ids: frozenset[str]
    lit_ids: frozenset[str]
    power_generation: int
    needs_recheck: bool = False
    pending_dark: _PendingExternalOffRead | None = None


class _HomeContextField(LightingSemanticField):
    """Retire a light reading at the hold edge even on an immediate wake."""

    def __set__(self, instance, value):
        super().__set__(instance, value)
        meter = instance.__dict__.get("_lite_brightness")
        if meter is not None and (
            instance._away_hold or instance._host_return_hold
            or instance._override_mode == "sleeping" or instance.current_mode == "sleeping"
        ):
            meter.pause()


class _ForecastModeField(_HomeContextField):
    """Remember the latest effective mode edge before asynchronous callbacks."""

    def __set__(self, instance, value):
        before = instance.current_mode
        super().__set__(instance, value)
        after = instance.current_mode
        if before != after:
            now = datetime.now(timezone.utc)
            started = instance.__dict__.get("_forecast_idle_since")
            instance._forecast_idle_since = now if after == "idle" else None
            instance._forecast_exit = (
                (started, now, after) if before == "idle" and started is not None else None
            )


class AutomationEngine:
    """
    Combines time-of-day rules and activity reports to control lights.

    The engine runs a background loop that checks every 60 seconds whether
    the time-based state needs updating. Activity reports from the PC agent
    and ambient monitor override time-based rules. Manual overrides from
    the dashboard take highest priority.
    """

    @property
    def _desk_activity_owner(self):
        return self.__dict__.get("_desk_activity_owner")

    @_desk_activity_owner.setter
    def _desk_activity_owner(self, value):
        """Publish every Desk owner epoch beside physical source publication.

        This short gate only stores owner state. Mode/effective-owner policy
        remains on the event loop; no clocks or authority callbacks run here.
        Constructor-bypassing fixtures and absent fusion start at generation 0.
        """
        from contextlib import nullcontext

        presence = self.__dict__.get("_presence_fusion")
        gate = getattr(presence, "physical_source_acceptance_gate", None)
        with gate() if gate is not None else nullcontext():
            state = self.__dict__
            state["_desk_activity_owner"] = value
            state["_desk_owner_generation"] = state.get("_desk_owner_generation", 0) + 1

    # Publish semantic authority immediately, even when physical targets dedup.
    _current_mode = _ForecastModeField(mode_transition=True, underlying_mode=True)
    _current_game = LightingSemanticField(mode_transition=True, underlying_mode=True)
    _manual_override = _ForecastModeField(mode_transition=True)
    _override_mode = _ForecastModeField(mode_transition=True)
    _override_source = LightingSemanticField(mode_transition=True)
    _external_off_detected = LightingSemanticField(
        mode_transition=True, reset_on_change="_external_off_lit_snapshot",
    )
    _away_hold = _HomeContextField(
        mode_transition=True, reset_on_change="_external_off_lit_snapshot",
    )
    _host_return_hold = _HomeContextField(
        mode_transition=True, reset_on_change="_external_off_lit_snapshot",
    )
    _enabled = LightingSemanticField(mode_transition=True)
    _active_scene_override_key = LightingSemanticField()
    _gaming_scene_override = LightingSemanticField()
    _gaming_scene_transition_pending = LightingSemanticField()
    _mode_source = LightingSemanticField(mode_transition=True, underlying_mode=True)
    _mode_source_key = LightingSemanticField(mode_transition=True, underlying_mode=True)
    _home_awake_confirmed = LightingSemanticField(mode_transition=True)
    _override_time = LightingSemanticField(mode_transition=True)

    def __init__(
        self,
        hue,
        hue_v2,
        ws_manager,
        schedule_config: Optional[ScheduleConfig] = None,
        mode_brightness: Optional[dict[str, float]] = None,
        event_logger=None,
        weather_service=None,
        # Cross-service collaborators — main.py constructs these in
        # dependency order and passes them in. All default None so
        # tests can build an engine with just the hardware deps.
        sonos=None,
        screen_sync=None,
        music_mapper=None,
        rule_engine=None,
        lighting_learner=None,
        ml_logger=None,
        behavioral_predictor=None,
        confidence_fusion=None,
        effect_manager=None,
        presence_fusion=None,
        bedroom_lux=None,
    ) -> None:
        self._hue = hue
        self._hue_v2 = hue_v2
        self._ws_manager = ws_manager
        self._event_logger = event_logger
        self._weather_service = weather_service
        self._sonos = sonos
        self._music_mapper = music_mapper
        self._rule_engine = rule_engine
        self._lighting_learner = lighting_learner
        self._ml_logger = ml_logger
        self._behavioral_predictor = behavioral_predictor
        self._presence_fusion = presence_fusion
        self._bedroom_lux = bedroom_lux
        if effect_manager is None:
            transition_boundary = LightingTransitionBoundary(hue)
            self._effect_manager = EffectManager(
                hue_v2=hue_v2,
                weather_service=weather_service,
                transition_boundary=transition_boundary,
            )
        else:
            self._effect_manager = effect_manager
        self._transition_boundary = self._effect_manager.transition_boundary
        source_gate = getattr(presence_fusion, "physical_source_acceptance_gate", None)
        if callable(source_gate):
            self._transition_boundary.authority.bind_source_gate(source_gate)
        bind_authority = getattr(screen_sync, "set_lighting_authority_validator", None)
        if callable(bind_authority):
            bind_authority(self._transition_boundary, self.validate_screen_sync_lease)

        # Weather condition tracking for music suggestions
        self._last_weather_condition: Optional[str] = None

        # Current state
        self._current_mode: str = "idle"
        # Active game slug (from the PC-agent's `game` factor) when a game with
        # a dedicated lighting profile is running in gaming mode; None otherwise.
        # Drives GAME_LIGHT_PROFILES (e.g. Rust "Rusted Ember"). Kept in lockstep
        # with _current_mode — set/cleared alongside it in report_activity.
        self._current_game: Optional[str] = None
        # Gaming resolver state is deliberately detached from the mutable
        # per-light working state. It is both the semantic comparison baseline
        # and the compact diagnostics surface for the active Gaming session.
        self._current_gaming_resolution: Optional[_GamingPlanSnapshot] = None
        self._last_gaming_resolution: Optional[_GamingPlanSnapshot] = None
        self._last_gaming_target: Optional[dict[str, dict[str, Any]]] = None
        # A failed CT↔HSB masking write must retain its trusted old-space
        # baseline even when a force resend deliberately clears normal dedup.
        self._gaming_handoff_retry_baseline: dict[str, dict[str, Any]] = {}
        self._last_gaming_transition_reason: Optional[str] = None
        self._gaming_plan_changed: bool = False
        self._gaming_scene_override: Optional[dict[str, Any]] = None
        # Blocks direct Gaming writers during explicit-scene authority transfer.
        self._gaming_scene_transition_pending: bool = False
        self._mode_source: str = "time"
        self._mode_source_key: str = "time"
        self._manual_override: bool = False
        self._override_mode: Optional[str] = None
        self._override_source: Optional[str] = None
        self._override_time: Optional[datetime] = None
        self._override_expiry_deferred: bool = False
        self._last_activity: Optional[str] = None
        self._last_activity_change: Optional[datetime] = None
        # Per-source liveness for the priority guard (source → last report time).
        self._last_mode_source_report_at: dict[str, datetime] = {}

        # Last time the PC agent reported mode=working. Independent of camera
        # signal — used by late-night rescue as a parallel veto so a transient
        # camera blip doesn't strand the user in relax while they're actively
        # at the keyboard. See RECENT_PROCESS_WORKING_SECONDS.
        self._last_process_working_at: Optional[datetime] = None
        # A process-wide counter is monotonic for every device, including one
        # evicted and later reintroduced into the bounded observation map.
        self._process_observation_revision = 0
        # Raw observations remain per-device for physical-context consumers.
        self._last_process_observation_by_device: dict[
            str, ProcessObservation
        ] = {}
        # Accepted semantics are intentionally distinct from raw observations.
        # Only a single derived voter from this layer enters fusion.
        self._last_process_semantic_by_device: dict[
            str, ProcessSemanticEvidence
        ] = {}

        # Central physical-context relax release state.
        self._physical_context_last_qualifying_at: Optional[datetime] = None
        self._physical_context_presence_lost_at: Optional[datetime] = None
        self._physical_context_last_decision: Optional[str] = None

        # #370 non-actuating, source-qualified Desk expiry observation.
        # This does NOT own Activity, call the composer, or authorize Hue writes.
        self._desk_authority_state = DeskAuthorityState()
        self._desk_authority_decision: Optional[DeskAuthorityDecision] = None
        self._desk_authority_next_deadline: Optional[datetime] = None
        self._desk_authority_wakeup = asyncio.Event()
        self._desk_authority_expiry_task: Optional[asyncio.Task] = None
        self._desk_authority_closed = False
        self._scheduled_desk_target = None
        self._scheduled_desk_celebrations = 0
        self._desk_activity_owner: Optional[tuple[int, str, str]] = None

        # Sleeping clears retain the normal autonomous cooldown for every
        # source except physical_context_relax after a new post-resume commit.
        self._user_clear_allows_physical_context_relax: bool = False

        # Timestamp of the most recent transition INTO `idle`. Cleared on any
        # exit from idle. Used by the ambient_relax setter to require a
        # continuous idle window (IDLE_AMBIENT_RELAX_DWELL_SECONDS) before
        # pushing to relax. Set/cleared in report_activity below.
        self._idle_entered_at: Optional[datetime] = None

        # Shared per-light state: dedup cache + manual/transit override
        # stamps. Grouped on EngineState (GH#87 step 4a) so the step-4/5
        # extractions can share one owner object. The original attribute
        # names (_last_applied_per_light, _manual_light_overrides,
        # _transit_light_overrides) remain available as property facades
        # below — every existing call site, test rebind, and the
        # notifier's getattr reach-through work unchanged.
        #
        # _transit_light_overrides semantics: set by TransitLightingService
        # when Anthony steps out of the bedroom while kitchen/living-room
        # are dim (DeskExitKitchenService shares the dict). Cleared by the
        # service when the camera sees him again, or auto-expired at the
        # deadline. Reconciliation skips these lights the same way
        # _manual_light_overrides does.
        self._state = EngineState()
        self._bedroom_gradient = BedroomGradient(self)
        self._override_persist_lock = asyncio.Lock()
        self._external_light_owners: list[Any] = []
        self._suspended_external_owner_ids: set[int] = set()

        # Per-light override verbs (manual stamps, dedup discipline,
        # transit/desk-exit/corridor lifecycle) — GH#87 step 4. Getters
        # defer to call time: hue/event_logger can be (re)wired after
        # construction, current_mode must be the override-aware property,
        # and _apply_mode is the revert path for transit clears.
        self._overrides = LightOverrideManager(
            state=self._state,
            hue_getter=lambda: self._hue,
            event_logger_getter=lambda: self._event_logger,
            current_mode_getter=lambda: self.current_mode,
            reapply_mode=self._restore_after_navigation,
            suppressed_getter=lambda: self._external_off_detected,
            transition_boundary=self._transition_boundary,
            cancelled_write_notifier=self.forget_ambiguous_light_write,
        )

        # Bridge-write layer (away-gate, dedup compare/record, protected-light
        # skip filter, uniform/per-light fan-out + event logging) — GH#87
        # step 5. Operates on the SAME EngineState dicts as the override
        # manager (critic #4: direct O(1) dict access on the 0.5s hot path),
        # and consults the override manager for transit-prune. Getters defer
        # to call time so hue/event_logger/screen_sync can be (re)wired after
        # construction and current_mode stays the override-aware property.
        # _apply_mode stays on the engine as the policy coordinator and calls
        # into here via apply_state; the engine keeps thin _apply_* delegates
        # below so existing callers + test spies are honored.
        self._navigation_started_at: datetime | None = None
        self._navigation_desk_armed_at: datetime | None = None
        self._deferred_path_owner: tuple[int, str, str] | None = None
        self._watching_plan_at_desk: ContextVar[bool | None] = ContextVar(
            "watching_plan_at_desk", default=None,
        )
        self._navigation_restore: ContextVar[tuple[str, str, int, bool] | None] = ContextVar(
            "navigation_restore", default=None,
        )
        self._applicator = LightApplicator(
            state=self._state,
            overrides=self._overrides,
            hue_getter=lambda: self._hue,
            event_logger_getter=lambda: self._event_logger,
            # Actuation/audit boundary uses the user-facing projection so
            # occupied-awake fallback writes are recorded as General, not the
            # detector's internal Idle evidence.
            current_mode_getter=lambda: self.effective_mode,
            screen_sync_getter=lambda: self._screen_sync,
            external_owners_getter=self._active_external_light_owners,
            suppressed_getter=self._lighting_output_suppressed,
            # Cross-dispatch routes back through the engine's _apply_* delegates
            # so spies that patch engine._apply_per_light / _apply_uniform are
            # honored from inside the apply chain (step-4 reapply_mode pattern).
            dispatch_per_light=lambda s, t=None: self._apply_per_light(s, t),
            dispatch_uniform=lambda s, t=None: self._apply_uniform(s, t),
            transition_boundary=self._transition_boundary,
            owner_revision_getter=lambda: self._mode_transition_revision,
        )

        # Track if lights were turned off externally (Alexa geofence)
        self._external_off_detected: bool = False
        self._external_off_poll = None
        self._external_off_lit_snapshot = None
        # Hard hold on the suppression above — armed ONLY by a geofence
        # LEAVE (AwayManager). While held, residual PC process reports
        # (the foreground process lingers up to ~10 min after walking
        # out, until the Win32 idle threshold trips) can NOT clear the
        # suppression — only signal_presence (camera sees a person /
        # geofence arrive) releases it. The soft path (_check_external_off
        # detecting the Hue app's all-off) never sets this, preserving
        # its original "any non-idle activity resumes" semantics.
        self._away_hold: bool = False
        # Host-owned suppression used only while the portable Latitude is
        # RETURNING_HOME. Generic camera/geofence/manual presence must not
        # release this; only the strict host reconciliation handoff may.
        self._host_return_hold: bool = False
        # Compatibility latch for the decided Home + General model. False at
        # boot so stale/initial idle remains conservative overnight. Explicit
        # Sleeping → Auto confirms a human wake and sets this until a real
        # lifecycle transition (Sleeping/Away) clears it. While set, detector
        # idle renders an awake General baseline instead of the legacy overnight
        # off rule, and weak process ``sleeping`` cannot reclaim house authority.
        self._home_awake_confirmed: bool = False
        # Evidence freshness is not an Activity-owner change. Actual mode,
        # suppression and explicit Auto boundaries already revoke leases.
        self._overnight_awake_at: Optional[datetime] = None

        # Sleep fade task (gradual dim → off)
        self._sleep_fade_task: Optional[asyncio.Task] = None
        # One bounded timer releases the flicker-resistant Desk fixture ceiling
        # when physical localization stays unknown past its debounce window.
        self._fixture_comfort_expiry_task: Optional[asyncio.Task] = None

        # Mode change callbacks (e.g., music mapper auto-play)
        self._on_mode_change_callbacks: list = []
        self._owner_guard_callbacks: set = set()

        # Config
        self._enabled: bool = True
        self._override_timeout_hours: int = 4
        self._gaming_effect: Optional[str] = None
        # Active-effect tracking lives on self._effect_manager; expose it via
        # delegating properties so legacy reads (sleep-mode branch, pipeline
        # broadcast, etc.) keep working unchanged.

        # Configurable schedule and mode brightness
        self._schedule_config = schedule_config or ScheduleConfig()
        self._mode_brightness = {**DEFAULT_MODE_BRIGHTNESS, **(mode_brightness or {})}

        # Scene drift — subtle variation over time to prevent staleness
        self._scene_drift_enabled: bool = True
        self._last_drift_time: Optional[datetime] = None
        self._drift_interval_minutes: int = 30

        # Mode → scene overrides cache (loaded from DB)
        self._scene_overrides: dict[str, dict[str, str]] = {}  # {mode: {period: scene_id}}
        self._scene_override_sources: dict[str, dict[str, str]] = {}  # {mode: {period: source}}
        self._active_scene_override_key: tuple[str, str, str, str] | None = None

        # Confidence fusion — passed via constructor; ensemble of process
        # / camera / audio / behavioral / rule_engine + presence voter.
        self._confidence_fusion = confidence_fusion
        self._last_fusion_result: Optional[dict] = None

        # Camera service (set when camera is enabled via /api/camera/enable
        # or by main.py boot if camera_enabled setting is true). Used by
        # _apply_lux_multiplier to read the smoothed ambient lux reading.
        self._camera_service = None
        self._camera_generation = 0
        self._lite_brightness = None
        # Zone+posture → relax rule state. `_reclined_since` tracks the
        # dwell timer (set on first poll with bed+reclined, cleared when
        # conditions or gates break). `_last_fired_at` is the re-fire
        # suppression stamp — matches live override_timeout_hours so
        # shadow cadence tracks what live cadence would look like.
        self._zone_posture_reclined_since: Optional[datetime] = None
        self._zone_posture_last_fired_at: Optional[datetime] = None
        # Watching-sleep guard rule state. Same dwell+stamp shape as the
        # zone+posture rule above. `_watching_sleep_dwell_since` is the
        # entry timestamp into (watching ∧ bed ∧ reclined ∧ late_night);
        # cleared whenever any of those four conditions break.
        self._watching_sleep_dwell_since: Optional[datetime] = None
        self._watching_sleep_guard_last_fired_at: Optional[datetime] = None
        # "User is likely still asleep" stamp — set on any tick where the
        # watching_sleep_guard sees a confident bed+reclined observation
        # during watching mode. Consumed by `_is_likely_still_asleep`,
        # which gates the morning brightness ramp (idle's curve climbing
        # 80→196 between 06:00–07:00) and the watching-mode late_night→day
        # period transition (the L2/L5 jump from bri≈20 to bri=91 at
        # 06:00:06 on 2026-05-15). Reference incident: 2026-05-14 →
        # 2026-05-15, watching held all night, both brightness paths
        # combined to wake the user at ~06:30. Released by either
        # attendance signal (camera zone=desk fresh, PC working recent)
        # or the 12h failsafe.
        self._last_bed_reclined_during_watching_at: Optional[datetime] = None
        # User-respect cooldown stamp — set when the user clears an override
        # via api:* (dashboard "auto" button). While within the cooldown,
        # set_manual_override blocks autonomous-source pushes (rescue, rule,
        # fusion, predictor) so the user's "auto" press actually sticks.
        self._user_cleared_override_at: Optional[datetime] = None
        # Last applied lux multiplier — if the new multiplier is within
        # LUX_MULT_EPSILON of this, we keep using the old value so the final
        # state dict is identical and the per-light dedupe at _apply_state
        # naturally skips the bridge write.
        self._last_lux_multiplier: float = 1.0
        # Last weather class the multiplier was computed against. A change
        # between ticks bypasses the LUX_MULT_EPSILON dead-band in
        # apply_lux_multiplier so weather-onset shifts (clouds→rain Δmult
        # ~0.06) aren't suppressed under the 0.08 epsilon.
        self._last_weather_class: Optional[str] = None

        # Do Not Disturb — locks autonomous state changes for a finite window.
        # User-initiated mode picks (source starts with "api:") still pass;
        # everything else (process/camera/audio reports, late-night rescue,
        # fusion, behavioral predictor, zone+posture rule, routines, music
        # auto-play, weather suggestions) gates on `is_dnd_active()`. State
        # persists to app_settings["dnd_state"] so it survives a restart.
        # State machine lives in dnd_manager.py (GH#86 step 2); the engine
        # keeps thin delegates below. WS manager is read through a getter
        # because it's assigned after construction.
        self._dnd = DndManager(ws_manager_getter=lambda: self._ws_manager)

        # Screen sync — passed via constructor; reconciliation skips lights
        # that screen sync owns so we don't fight it on watching/gaming.
        self._screen_sync = screen_sync

        # Decision pipeline — real-time snapshot of all inputs → output.
        # Ring + throttle + WS emit live in pipeline_broadcaster.py (GH#86
        # step 3); _build_pipeline_state stays on the engine (reads live
        # engine state). Getters defer to call time — WS manager is
        # assigned post-construction.
        self._pipeline = PipelineBroadcaster(
            ws_manager_getter=lambda: self._ws_manager,
            state_builder=self._build_pipeline_state,
        )
        self._living_room_decision_gate = None
        self._living_room_atmosphere_curator: Optional[
            LivingRoomAtmosphereCurator
        ] = None

        # Heartbeat registry — set via set_heartbeat_registry from lifespan
        # so /health can flag a stalled run_loop.
        self._heartbeat = None
        self._incident_capture: object | None = None

    def set_heartbeat_registry(self, registry) -> None:
        """Inject the heartbeat registry (called from lifespan)."""
        self._heartbeat = registry

    def set_navigation_incident_capture(self, capture: object | None) -> None:
        """Attach/detach passive replay evidence hooks on existing writers."""
        self._incident_capture = capture
        self._overrides.set_navigation_incident_capture(capture)
        self._applicator.set_navigation_incident_capture(capture)

    def _capture_navigation_evaluation(self, kind: str) -> None:
        callback = getattr(
            self._incident_capture,
            "record_backend_evaluation",
            None,
        )
        if not callable(callback):
            return
        try:
            callback(kind)
        except Exception:
            logger.exception(
                "navigation incident capture evaluation hook failed: %s",
                kind,
            )

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    def forecast_exit(self) -> tuple[datetime, datetime, str] | None:
        """Most recent direct Idle exit, invalidated by another mode change."""
        return self.__dict__.get("_forecast_exit")

    @property
    def current_mode(self) -> str:
        return project_current_mode(
            self._manual_override,
            self._override_mode,
            self._current_mode,
        )

    @property
    def house_state(self) -> str:
        """Project the legacy mode engine onto the decided house-state model.

        Away is owned by the hard away hold, not by detector ``idle``/``away``
        vocabulary. Sleeping remains represented by the effective legacy mode
        until the broader house-state migration lands. Winding Down is not
        inferred from the clock; it becomes a real state only when GH#138 does.
        """
        if self._away_hold:
            return project_house_state(True, None)
        return project_house_state(False, self.current_mode)

    @property
    def activity(self) -> Optional[str]:
        """Return the decided user-facing activity projected from legacy mode.

        ``idle`` is detector/internal evidence. While Home, it projects to the
        General activity baseline. Away and Sleeping intentionally expose no
        awake activity.
        """
        house_state = self.house_state
        if house_state != "home":
            return project_activity(house_state, None)
        return project_activity(house_state, self.current_mode)

    @property
    def effective_mode(self) -> str:
        """Return the user-facing effective lifecycle/activity label.

        ``idle`` is detector evidence, not an occupied-awake activity.  Keep
        the raw value in ``_current_mode`` / activity-context diagnostics, but
        project Home + idle to General at API, pipeline, and actuation-audit
        boundaries.
        """
        house_state = self.house_state
        if house_state == "away":
            return project_effective_mode(house_state, None, None)
        house_state = self.house_state
        if house_state == "sleeping":
            return project_effective_mode(house_state, None, None)
        activity = self.activity
        if activity is not None:
            return project_effective_mode(house_state, activity, None)
        return project_effective_mode(
            house_state,
            None,
            self.current_mode,
        )

    @property
    def effective_source(self) -> str:
        """Return the owner of the projected effective mode.

        Home + General is the time-of-day fallback rendered from internal idle
        evidence; the detector source remains available separately.
        """
        if (
            self.house_state == "home"
            and not self._manual_override
            and self._current_mode == "idle"
        ):
            return "time_of_day"
        return self.mode_source

    @property
    def current_weather_class(self) -> Optional[str]:
        """Fresh authoritative weather class for behavior decisions.

        This is distinct from ``last_weather_class``, which is lux-hysteresis
        bookkeeping and may legitimately lag the live weather context. Rules
        use the learner weather taxonomy, where ordinary/unclassified observed
        weather is the concrete ``clear`` bucket rather than ``None``.
        """
        if not self._weather_service:
            return None
        try:
            actuator_getter = getattr(self._weather_service, "get_actuator_context", None)
            if not callable(actuator_getter):
                return None
            context = actuator_getter()
            weather = context.get("weather") if isinstance(context, dict) else None
            if not isinstance(weather, dict):
                return None
            from backend.services.weather_class import WEATHER_ANY, classify_for_bandit
            weather_class = classify_for_bandit(weather)
            return None if weather_class == WEATHER_ANY else weather_class
        except Exception:
            return None

    @property
    def last_weather_class(self) -> Optional[str]:
        """Most recent weather class applied to the lux-multiplier curve.

        Exposed on /health so the stateful Check K verifier can tell a
        within-epsilon steady state apart from a never-fired transition.
        """
        return self._last_weather_class

    @property
    def last_lux_multiplier(self) -> float:
        """Most recent lux brightness multiplier the engine settled on."""
        return self._last_lux_multiplier

    @property
    def current_game(self) -> Optional[str]:
        """Active game slug driving GAME_LIGHT_PROFILES, or None.

        Read by the screen-color route to switch L2 into the Rust luma
        brightness-sync path. Only set in gaming mode.
        """
        return self._current_game
    @property
    def mode_source(self) -> str:
        return "manual" if self._manual_override else self._mode_source

    @property
    def manual_override(self) -> bool:
        return self._manual_override

    @property
    def override_mode(self) -> Optional[str]:
        return self._override_mode

    @property
    def override_source(self) -> Optional[str]:
        """Caller label of the active override (e.g. ``api:1.2.3.4``,
        ``gameday:auto``). None when no override is active. Used by
        GameDayService's post-game auto-clear to skip if the user
        manually overrode the gameday flip mid/post-game."""
        return self._override_source if self._manual_override else None

    @property
    def override_user_owned(self) -> bool:
        """Whether the active override represents explicit user intent."""
        if not self._manual_override:
            return False
        source = self._override_source or ""
        return bool(
            source not in AUTONOMOUS_PUSH_SOURCES
            and not source.startswith("gameday:auto")
        )

    @property
    def last_activity_change(self) -> Optional[datetime]:
        return self._last_activity_change

    @property
    def manual_light_overrides(self) -> dict[str, datetime]:
        """Light IDs with active per-light manual overrides."""
        return self._manual_light_overrides

    def set_living_room_decision_gate(self, gate: Any) -> None:
        """Attach the read-only shadow gate after bootstrap composition."""
        self._living_room_decision_gate = gate

    def set_living_room_atmosphere_curator(
        self, curator: LivingRoomAtmosphereCurator,
    ) -> None:
        """Attach the downstream selector; the decision gate stays writer-free."""
        self._living_room_atmosphere_curator = curator

    def get_living_room_atmosphere_status(self) -> Optional[dict[str, Any]]:
        curator = self._living_room_atmosphere_curator
        return curator.current_status() if curator is not None else None

    async def get_living_room_atmosphere_history(
        self, limit: int,
    ) -> list[dict[str, Any]]:
        curator = self._living_room_atmosphere_curator
        return await curator.history(limit) if curator is not None else []

    def get_activity_context(self) -> dict[str, Any]:
        """Return held activity/effective-mode state without recomputation."""
        now = datetime.now(tz=TZ)
        report_at = self._last_mode_source_report_at.get(
            self._mode_source_key,
            self._last_mode_source_report_at.get(self._mode_source),
        )
        report_age = (
            (now - report_at).total_seconds()
            if report_at is not None else None
        )
        process_arbitration = self._physical_context_process_arbitration(now)
        return {
            "house_state": self.house_state,
            "activity": self.activity,
            "current_activity": self._current_mode,
            "current_activity_source": self._mode_source,
            "current_activity_source_key": self._mode_source_key,
            "current_activity_reported_at": (
                report_at.isoformat() if report_at is not None else None
            ),
            "current_activity_age_seconds": report_age,
            "current_activity_fresh": (
                report_age is not None and report_age <= SOURCE_STALE_SECONDS
            ),
            "effective_mode": self.effective_mode,
            "effective_source": self.effective_source,
            "last_activity_change": (
                self._last_activity_change.isoformat()
                if self._last_activity_change is not None else None
            ),
            "process_evidence_by_device": {
                device: evidence.as_context(now)
                for device, evidence in sorted(
                    self._last_process_semantic_by_device.items()
                )
            },
            "process_observations_by_device": {
                device: observation.as_context(now)
                for device, observation in sorted(
                    self._last_process_observation_by_device.items()
                )
            },
            "physical_context_process_arbitration": (
                process_arbitration.as_context(now)
            ),
            # Read-only status of the integrated source-qualified autonomous
            # Desk handoff. Reading this property does not recompute or write.
            # Manual/scene/physical provenance gates remain independently owned.
            "desk_authority_observation": {
                "enforcing": True,
                "disposition": (
                    self._desk_authority_decision.disposition
                    if self._desk_authority_decision is not None else None
                ),
                "selection": (
                    {
                        "mode": self._desk_authority_decision.selection[0],
                        "source_key": self._desk_authority_decision.selection[1],
                    }
                    if self._desk_authority_decision is not None
                    and self._desk_authority_decision.selection is not None
                    else None
                ),
                "desk_expires_at": (
                    self._desk_authority_state.desk_expires_at.isoformat()
                    if self._desk_authority_state.desk_expires_at is not None
                    else None
                ),
                "loss_started_at": (
                    self._desk_authority_state.loss_started_at.isoformat()
                    if self._desk_authority_state.loss_started_at is not None
                    else None
                ),
                "next_deadline": (
                    self._desk_authority_next_deadline.isoformat()
                    if self._desk_authority_next_deadline is not None
                    else None
                ),
                "timer_active": (
                    self._desk_authority_expiry_task is not None
                    and not self._desk_authority_expiry_task.done()
                ),
            },
            "gaming": self.get_gaming_diagnostics(),
        }

    def get_light_ownership_context(self) -> dict[str, Any]:
        """Return existing ownership state without changing protection."""
        sync = self._screen_sync
        now = datetime.now(timezone.utc)
        sync_age = (
            (now - sync.last_color_at).total_seconds()
            if sync is not None and sync.last_color_at is not None
            else None
        )
        source_stamps = (
            getattr(sync, "last_color_at_by_source", {})
            if sync is not None else {}
        )
        screen_sources = {
            source: {
                "last_color_at": stamp.isoformat(),
                "age_seconds": (now - stamp).total_seconds(),
            }
            for source, stamp in source_stamps.items()
        }
        external_owners = []
        for owner in self._external_light_owners:
            targets = getattr(owner, "owned_light_targets", lambda: {})()
            external_owners.append({
                "name": getattr(owner, "owner_name", type(owner).__name__),
                "light_ids": sorted(targets),
            })
        return {
            "manual": {
                "light_ids": sorted(self._manual_light_overrides),
                "set_at_by_light": {
                    light_id: stamp.isoformat()
                    for light_id, stamp in self._manual_light_overrides.items()
                },
            },
            "screen_sync": {
                "source": sync.last_source if sync is not None else None,
                "last_color_at": (
                    sync.last_color_at.isoformat()
                    if sync is not None and sync.last_color_at is not None
                    else None
                ),
                "age_seconds": sync_age,
                "available_light_ids": (
                    sorted(sync.target_lights) if sync is not None else []
                ),
                "sources": screen_sources,
            },
            "protected_light_ids": sorted(self._protected_light_ids()),
            "transit_light_ids": sorted(self._transit_light_overrides),
            "external_owners": external_owners,
        }

    def get_pipeline_status(self) -> dict[str, Any]:
        """Return held pipeline liveness for the shadow capability snapshot."""
        return {
            "enabled": self._enabled,
            "history_size": len(self._pipeline.history),
        }

    async def evaluate_living_room_context(
        self, *, trigger: str = "normal",
    ) -> Optional[dict[str, Any]]:
        """Run the attached shadow gate without affecting engine state."""
        gate = self._living_room_decision_gate
        if gate is None:
            return None
        try:
            await gate.evaluate(trigger=trigger)
        except Exception:
            logger.error(
                "Living-room shadow evaluation escaped gate boundary",
                exc_info=True,
            )
        return gate.current_envelope()

    async def _plan_living_room_atmosphere(
        self,
        *,
        period: str,
        scene_override_active: bool,
    ) -> Optional[AtmospherePlan]:
        curator = self._living_room_atmosphere_curator
        if curator is None:
            return None
        try:
            envelope = await self.evaluate_living_room_context(
                trigger="atmosphere_plan",
            )
            provenance = (
                self._override_source
                if self._manual_override
                else self._mode_source
            )
            return curator.decide(
                envelope,
                period=period,
                provenance=provenance,
                session_started_at=(
                    self._override_time
                    if provenance == "physical_context_relax"
                    else None
                ),
                scene_override_active=scene_override_active,
            )
        except Exception:
            curator.reset_session("selector_failure")
            logger.error(
                "Living-room atmosphere selector failed; using ordinary Relax",
                exc_info=True,
            )
            return None

    # ── EngineState facades (GH#87 step 4a) ────────────────────────────
    # The dicts live on self._state so the step-4/5 extractions can share
    # one owner object. These keep the original attribute names working —
    # internal call sites, tests that rebind the dicts wholesale, and
    # notifier_service's getattr(engine, "_last_applied_per_light", ...)
    # reach-through are all unchanged. Property access is attribute-speed;
    # the hot-path dict operations themselves stay direct O(1) (critic #4).

    @property
    def _last_applied_per_light(self) -> dict[str, dict]:
        return self._state.last_applied_per_light

    @_last_applied_per_light.setter
    def _last_applied_per_light(self, value: dict[str, dict]) -> None:
        self._state.last_applied_per_light = value

    @property
    def _manual_light_overrides(self) -> dict[str, datetime]:
        return self._state.manual_light_overrides

    @_manual_light_overrides.setter
    def _manual_light_overrides(self, value: dict[str, datetime]) -> None:
        self._state.manual_light_overrides = value

    @property
    def _transit_light_overrides(self) -> dict[str, datetime]:
        return self._state.transit_light_overrides

    @_transit_light_overrides.setter
    def _transit_light_overrides(self, value: dict[str, datetime]) -> None:
        self._state.transit_light_overrides = value

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = value
        if not value:
            self._overnight_awake_at = None

    @property
    def override_timeout_hours(self) -> int:
        return self._override_timeout_hours

    @override_timeout_hours.setter
    def override_timeout_hours(self, value: int) -> None:
        self._override_timeout_hours = max(1, value)

    @property
    def gaming_effect(self) -> Optional[str]:
        return self._gaming_effect

    @gaming_effect.setter
    def gaming_effect(self, value: Optional[str]) -> None:
        self._gaming_effect = value

    # ------------------------------------------------------------------
    # Schedule + brightness config
    # ------------------------------------------------------------------

    @property
    def schedule_config(self) -> ScheduleConfig:
        return self._schedule_config

    @property
    def mode_brightness(self) -> dict[str, float]:
        return self._mode_brightness.copy()

    def update_schedule_config(self, config: ScheduleConfig) -> None:
        """Hot-reload the time schedule config. Takes effect on next loop cycle."""
        self._schedule_config = config
        self._invalidate_dedup_cache()  # Force re-apply
        logger.info("Schedule config updated")

    async def load_scene_overrides(self) -> None:
        """Load mode → scene overrides from the database into memory."""
        try:
            from backend.database import async_session
            from backend.models import ModeSceneOverride
            from sqlalchemy import select

            async with async_session() as session:
                result = await session.execute(select(ModeSceneOverride))
                overrides = result.scalars().all()

            self._scene_overrides = {}
            self._scene_override_sources = {}
            for o in overrides:
                self._scene_overrides.setdefault(o.mode, {})[o.time_period] = o.scene_id
                self._scene_override_sources.setdefault(o.mode, {})[o.time_period] = o.scene_source
            logger.info("Loaded %d mode-scene overrides", len(overrides))
        except Exception as e:
            logger.error("Failed to load scene overrides: %s", e, exc_info=True)

    def update_mode_brightness(self, brightness: dict[str, float]) -> None:
        """Hot-reload per-mode brightness multipliers."""
        self._mode_brightness = {**DEFAULT_MODE_BRIGHTNESS, **brightness}
        self._invalidate_dedup_cache()  # Force re-apply
        logger.info(f"Mode brightness updated: {brightness}")

    def _now(self) -> datetime:
        """Return local wall time for deterministic automation decisions."""
        return datetime.now(tz=TZ)

    def _get_time_period(self, now: Optional[datetime] = None) -> str:
        """Resolve period using today's cached sunset when trustworthy."""
        resolved_now = now or self._now()
        sunset_ts = None
        if self._weather_service is not None:
            try:
                weather = self._weather_service.get_cached()
                if weather:
                    sunset_ts = weather.get("sunset")
            except Exception:
                sunset_ts = None
        return _calc_get_time_period(
            self._schedule_config, resolved_now, sunset_ts=sunset_ts,
        )

    def get_time_period(self) -> str:
        """Public accessor for the current time period.

        Surfaced for consumers that need to mirror the engine's day/evening/
        night/late_night logic without reaching into the private shim — the
        monitor_brightness pc_agent and the /api/automation/status route.
        """
        return self._get_time_period()

    @staticmethod
    def _gaming_schedule_type(now: datetime) -> str:
        return "weekday" if now.weekday() < 5 else "weekend"

    def get_gaming_diagnostics(self) -> dict[str, Any]:
        """Return a detached summary of the effective, accepted Gaming plan."""
        active = self.current_mode == "gaming"
        if active and self._gaming_scene_override is not None:
            return {"active": True, **self._gaming_scene_override.copy()}
        plan = self._current_gaming_resolution if active else None
        if plan is None:
            return {
                "active": active,
                "requested_game": None,
                "selected_profile": None,
                "schedule_type": None,
                "period": None,
                "selected_variant": None,
                "fallback_reason": None,
                "legacy_daytime_exception": False,
                "transition_reason": (
                    self._last_gaming_transition_reason if active else None
                ),
                "current_plan_differs_from_previous": False,
            }
        result = plan.diagnostics(self._last_gaming_transition_reason)
        result["active"] = True
        result["current_plan_differs_from_previous"] = self._gaming_plan_changed
        return result

    @staticmethod
    def _gaming_color_space(light: dict[str, Any]) -> str:
        if "ct" in light:
            return "ct"
        if "hue" in light and "sat" in light:
            return "hsb"
        return "none"

    def _classify_gaming_transition(
        self,
        next_plan: _GamingPlanSnapshot,
        target_state: dict[str, dict[str, Any]],
        *,
        scheduled_interpolation: bool,
        scene_released: bool = False,
    ) -> str:
        previous = self._current_gaming_resolution
        if scene_released:
            return "scene_release"
        if previous is None:
            return "activity_entry"
        if previous.selected_profile is None and next_plan.selected_profile is not None:
            return "profile_acquire"
        if previous.selected_profile is not None and next_plan.selected_profile is None:
            return "profile_release"
        if (
            previous.selected_profile is not None
            and next_plan.selected_profile is not None
            and previous.selected_profile != next_plan.selected_profile
        ):
            return "game_switch"
        if (
            previous.selected_variant != next_plan.selected_variant
            or previous.period != next_plan.period
        ):
            return "scheduled_evolution"
        if (
            previous.schedule_type != next_plan.schedule_type
            and previous.state != next_plan.state
        ):
            return "scheduled_evolution"
        if scheduled_interpolation and target_state != self._last_gaming_target:
            return "scheduled_evolution"
        if target_state != self._last_gaming_target:
            return "context_adjustment"
        return "steady"

    @staticmethod
    def _merge_light_apply_results(*results: LightApplyResult) -> LightApplyResult:
        """Combine a staged write outcome without losing retry information."""
        merged = LightApplyResult()
        for result in results:
            merged.successful.update(result.successful)
            merged.failed.update(result.failed)
            merged.skipped.update(result.skipped)
            merged.deduplicated.update(result.deduplicated)
        return merged

    def _gaming_crossing_light_ids(
        self,
        target_state: dict[str, dict[str, Any]],
        previous_states: dict[str, dict[str, Any]],
    ) -> set[str]:
        return {
            light_id
            for light_id, target in target_state.items()
            if (previous := previous_states.get(light_id)) is not None
            and self._gaming_color_space(previous) != "none"
            and self._gaming_color_space(target) != "none"
            and self._gaming_color_space(previous) != self._gaming_color_space(target)
        }

    @staticmethod
    def _gaming_mask_state(previous: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
        """Retain the old color space at a conservative masking brightness."""
        old_color = {
            key: value for key, value in previous.items()
            if key in {"ct", "hue", "sat"}
        }
        return {
            "on": True,
            "bri": max(
                1,
                min(int(previous.get("bri", 1)), int(target.get("bri", 1)), 20),
            ),
            **old_color,
        }

    async def _apply_gaming_color_space_handoff(
        self,
        target_state: dict[str, dict[str, Any]],
        transitiontime: int,
        previous_states: dict[str, dict[str, Any]],
    ) -> LightApplyResult:
        """Apply a role-staged CT↔HSB handoff under one shared boundary.

        The bedroom/accent group changes first while L1/L3/L4 remain useful;
        then the functional group changes while the first group is established.
        A failed masking write never receives its incompatible final recolor.
        """
        crossings = self._gaming_crossing_light_ids(target_state, previous_states)
        if not crossings:
            return await self._apply_state(target_state, transitiontime=transitiontime)

        async with self._transition_boundary.serialized():
            outcomes: list[LightApplyResult] = []
            non_crossing = {
                light_id: target
                for light_id, target in target_state.items()
                if light_id not in crossings
            }
            if non_crossing:
                outcomes.append(
                    await self._apply_state(non_crossing, transitiontime=transitiontime)
                )

            for group in _GAMING_HANDOFF_GROUPS:
                group_crossings = [light_id for light_id in group if light_id in crossings]
                if not group_crossings:
                    continue
                masking = {
                    light_id: self._gaming_mask_state(
                        previous_states[light_id], target_state[light_id],
                    )
                    for light_id in group_crossings
                }
                masked = await self._apply_state(masking, transitiontime=10)
                outcomes.append(masked)
                await self._transition_boundary.wait_for_settle(masked.successful)
                for light_id in masked.failed:
                    self._gaming_handoff_retry_baseline[light_id] = (
                        previous_states[light_id].copy()
                    )

                # A protected light is deliberately passed through the normal
                # final apply, where ownership skips it. A failed masking light
                # is excluded so it cannot jump directly across color spaces.
                final_group = {
                    light_id: target_state[light_id]
                    for light_id in group_crossings
                    if light_id not in masked.failed
                }
                if final_group:
                    final = await self._apply_state(
                        final_group, transitiontime=transitiontime,
                    )
                    outcomes.append(final)
                    await self._transition_boundary.wait_for_settle(final.successful)
                    for light_id in final.successful:
                        self._gaming_handoff_retry_baseline.pop(light_id, None)
            return self._merge_light_apply_results(*outcomes)

    async def _establish_gaming_handoff_effect_safety(
        self,
        target_state: dict[str, dict[str, Any]],
        previous_states: dict[str, dict[str, Any]],
        transitiontime: int,
        release_light_ids: set[str],
    ) -> LightApplyResult:
        """Establish role-staged static Gaming targets inside effect release."""
        if not self._transition_boundary.held_by_current_task:
            raise RuntimeError("Gaming effect safety requires the transition boundary")

        crossings = self._gaming_crossing_light_ids(target_state, previous_states)
        if not crossings:
            return await self.establish_effect_release(
                target_state, transitiontime, release_light_ids,
            )

        # All released lights need a safe static command at every effect stage.
        # Cross-space fixtures not yet due to move retain their observed old
        # color-space state; protected lights remain owned by the applicator.
        working = {
            light_id: target_state.get(light_id, previous_states.get(light_id, {})).copy()
            for light_id in release_light_ids
        }
        for light_id in crossings:
            if light_id in working:
                working[light_id] = previous_states[light_id].copy()

        outcomes: list[LightApplyResult] = []
        for group in _GAMING_HANDOFF_GROUPS:
            group_crossings = [light_id for light_id in group if light_id in crossings]
            if not group_crossings:
                continue
            for light_id in group_crossings:
                working[light_id] = self._gaming_mask_state(
                    previous_states[light_id], target_state[light_id],
                )
            masked = await self.establish_effect_release(
                working, 10, release_light_ids,
            )
            outcomes.append(masked)
            await self._transition_boundary.wait_for_settle(masked.successful)
            if masked.failed:
                for light_id in masked.failed & crossings:
                    self._gaming_handoff_retry_baseline[light_id] = (
                        previous_states[light_id].copy()
                    )
                return self._merge_light_apply_results(*outcomes)

            for light_id in group_crossings:
                working[light_id] = target_state[light_id].copy()
            final = await self.establish_effect_release(
                working, transitiontime, release_light_ids,
            )
            outcomes.append(final)
            await self._transition_boundary.wait_for_settle(final.successful)
            if final.failed:
                for light_id in final.failed & crossings:
                    self._gaming_handoff_retry_baseline[light_id] = (
                        working[light_id].copy()
                    )
                return self._merge_light_apply_results(*outcomes)
            for light_id in group_crossings:
                self._gaming_handoff_retry_baseline.pop(light_id, None)
        return self._merge_light_apply_results(*outcomes)

    async def _reconcile_gaming_effect_handoff(
        self,
        desired: Optional[str | dict[str, Any]],
        target_state: dict[str, dict[str, Any]],
        previous_states: dict[str, dict[str, Any]],
        transitiontime: int,
    ) -> bool:
        """Keep the Gaming handoff inside EffectManager's existing boundary."""
        async def establish_safety(release_light_ids: set[str]) -> LightApplyResult | bool:
            result = await self._establish_gaming_handoff_effect_safety(
                target_state,
                previous_states,
                transitiontime,
                release_light_ids,
            )
            return result if not result.failed else False

        async def staged_static_ready() -> bool:
            return True

        return await self._effect_manager.replace_with_action(
            staged_static_ready,
            establish_safety=establish_safety,
            desired=desired,
        )

    async def _read_scene_release_baseline(self) -> dict[str, dict[str, Any]]:
        """Read Hue once when native scene ownership returns to composition."""
        if self._hue is None or not self._hue.connected:
            return {}
        try:
            lights = await self._hue.get_all_lights()
        except Exception:
            logger.warning("Could not read Hue baseline for Gaming scene release", exc_info=True)
            return {}

        baseline: dict[str, dict[str, Any]] = {}
        for light in lights:
            light_id = light.get("light_id", light.get("id"))
            if light_id is None:
                continue
            state: dict[str, Any] = {
                "on": bool(light.get("on", True)),
                "bri": int(light.get("bri", 1)),
            }
            if light.get("colormode") == "ct" and light.get("ct") is not None:
                state["ct"] = int(light["ct"])
            elif light.get("hue") is not None and light.get("sat") is not None:
                state["hue"] = int(light["hue"])
                state["sat"] = int(light["sat"])
            baseline[str(light_id)] = state
        return baseline

    async def _sonos_is_playing(self) -> bool:
        """Check if Sonos is actively playing. Used by the late-night rescue
        so intentional late listening isn't interrupted by an auto-relax flip.
        """
        if not self._sonos:
            return False
        try:
            status = await self._sonos.get_status()
            return status.get("state") == "PLAYING"
        except Exception:
            return False

    def _build_time_rules(self, schedule: DaySchedule) -> list:
        """
        Build time rule tuples dynamically from a DaySchedule config.

        Returns the same format as the old WEEKDAY_TIME_RULES / WEEKEND_TIME_RULES
        constants: list of (start_hour, end_hour, state_or_ramp).

        Idle detection is handled by the PC activity detector, not the
        schedule — so time-based rules always provide sensible lighting
        across the day (ramp → daytime → evening → wind-down).
        """
        rules = []

        # Overnight → off (midnight to wake)
        if schedule.wake_hour > 0:
            rules.append((0, schedule.wake_hour, {"on": False}))

        # Wake → ramp start: dim warm
        if schedule.ramp_start_hour > schedule.wake_hour:
            rules.append((
                schedule.wake_hour,
                schedule.ramp_start_hour,
                {"on": True, "bri": schedule.wake_brightness, "hue": 6000, "sat": 200},
            ))

        # Preserve minute-length ramps in the existing hour-based tuples.
        ramp_end = min(
            (schedule.ramp_start_hour * 60 + schedule.ramp_duration_minutes) / 60,
            schedule.evening_start_hour,
        )
        rules.append((
            schedule.ramp_start_hour,
            ramp_end,
            ("morning_ramp", schedule.ramp_start_hour, schedule.ramp_duration_minutes),
        ))

        # Daytime neutral white — functional idle uses CT, never tinted HSB.
        if ramp_end < schedule.evening_start_hour:
            rules.append((
                ramp_end,
                schedule.evening_start_hour,
                {"on": True, "bri": 220, "ct": 250},
            ))

        # Evening warm
        rules.append((
            schedule.evening_start_hour,
            schedule.winddown_start_hour,
            {"on": True, "bri": 180, "hue": 8000, "sat": 160},
        ))

        # Wind-down dim
        rules.append((
            schedule.winddown_start_hour,
            24,
            {"on": True, "bri": 60, "hue": 5500, "sat": 220},
        ))

        return rules

    def _apply_brightness_multiplier(
        self, state: dict[str, Any], mode: str
    ) -> dict[str, Any]:
        """Apply per-mode brightness multiplier (shim → calculator)."""
        return _calc_apply_brightness_multiplier(
            state, mode, self._mode_brightness
        )

    def set_camera_service(self, camera) -> None:
        """Wire the camera service so ambient lux can modulate brightness.

        Called by main.py at boot (if the camera is already enabled) and by
        the /api/camera/enable route when the camera is toggled on.
        """
        with self._transition_boundary.authority.publication_gate():
            if self._camera_service is not camera:
                self._camera_generation += 1
                self._camera_service = camera

    def _read_fresh_bedroom_lux(self) -> tuple[Optional[float], Optional[float]]:
        """Return calibrated bedroom lux while the desktop channel is fresh."""
        return self._read_room_lux(self._bedroom_lux, "bedroom")

    def _read_room_lux(self, channel, room):
        """Validate room-owned calibrated samples; diagnostics contain no images."""
        reason, age = "missing", None
        ema = baseline = None
        if channel is not None:
            reason = "disabled"
            if (room == "bedroom" or getattr(channel, "enabled", False)) and not getattr(channel, "_paused", False):
                reason = "invalid"
                try:
                    ema = float(channel.ema_lux)
                    baseline = float(channel.baseline_lux)
                    age = (datetime.now(timezone.utc) - channel.last_lux_update).total_seconds()
                    if (isfinite(ema) and ema >= 0 and isfinite(baseline) and baseline > 0
                            and getattr(channel, "room", room) == room):
                        reason = "fresh" if 0 <= age <= LUX_STALE_SECONDS else "stale_or_future"
                except (AttributeError, TypeError, ValueError, OverflowError):
                    pass
        diagnostics = self.__dict__.setdefault("_room_lux_diagnostics", {})
        diagnostics[room] = {"source": "desktop" if room == "bedroom" else "latitude",
                             "age_seconds": age, "reason": reason}
        return (ema, baseline) if reason == "fresh" else (None, None)

    def _manual_comfort_physical_ok(self):
        """Physical evidence only; selecting an Activity supplies no location."""
        from backend.services.presence_fusion import PresenceFusion
        now = self._now()
        contrary = self._physical_context_source_reading("latitude")
        return not (
            contrary is not None and contrary.zone in {"couch", "bed"}
            and -2 <= self._physical_context_reading_age(contrary, now)
            <= PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS
            and PresenceFusion._is_strongly_present(contrary)
        )

    def _compose_desk_camera_fill(self, state, mode, period, *, now=None, desk_lift_guard=None):
        """Compose L2 comfort under a scoped physical and lux receipt."""
        physical = mode_physical_validator.get()
        manual = self._manual_override and not (
            physical is not None and self._scheduled_game_lighting() and mode in {"watching", "gaming"}
        )
        if manual:
            physical = self._capture_desk_physical_validator(manual_comfort=True)
        zone, _ = self._current_zone_posture()
        eligible = bool(
            zone == "desk" and self.house_state == "home"
            and self._enabled and not self.is_dnd_active()
            and not self._away_hold and not self._host_return_hold
            and not self._external_off_detected
            and self.__dict__.get("_active_scene_override_key") is None
            and not (mode == "gaming" and self._current_game)
            and physical is not None and physical()
        )
        colored = "hue" in state.get("2", {}) or "sat" in state.get("2", {})
        if colored or manual or mode == "gaming":
            # Only generic static plans. Named games retain their
            # director/profile authority, including Rust and League of Legends.
            eligible = bool(
                eligible and mode_apply_epoch.get() == (
                    self._mode_transition_revision, self.effective_mode,
                )
                and not (mode == "gaming" and self._current_game)
                and self._active_effect_name is None
                and not self._gaming_scene_transition_pending
                and self._gaming_scene_override is None
                and "2" not in self.manual_light_overrides
                and "2" not in self._transit_light_overrides
            )
        from backend.services.lux_channel import LuxChannel
        channel = self._bedroom_lux
        snapshot = channel.snapshot("bedroom", LUX_STALE_SECONDS) if isinstance(channel, LuxChannel) else None
        guard = getattr(physical, "acceptance_guard", None)
        if manual or guard is not None:
            eligible = eligible and snapshot is not None and guard is not None
        ema, baseline = ((snapshot.ema_lux, snapshot.baseline_lux) if snapshot else
                         self._read_fresh_bedroom_lux())
        receipts = mode_light_receipts.get()
        original = receipts.get("2", desk_lift_guard) if mode == "watching" and receipts is not None else None
        # A preference log may have yielded before manual comfort was
        # evaluated. Only narrow the original Watching evidence, including
        # when a new observation reports the very same location.
        if original is not None:
            eligible = bool(
                eligible and guard is not None and original.gate is guard.gate
                and original.snapshot == guard.snapshot and original.current()
            )
        light_receipt = None
        if eligible and guard is not None and snapshot is not None:
            light_receipt = (original or guard).with_lux(channel, snapshot)
            if original is not None:
                light_receipt.deadline = min(original.deadline, guard.deadline)
                light_receipt.conflict_not_after = min(
                    (t for t in (original.conflict_not_after, guard.conflict_not_after) if t is not None),
                    default=None,
                )
        raw_ema, raw_baseline = ema, baseline
        if eligible and ema is not None and baseline is not None:
            ratio = ema / baseline
            previous = self.__dict__.get("_desk_lux_ratio")
            if previous is not None and abs(ratio - previous) < 0.10:
                ratio = previous
            self.__dict__["_desk_lux_ratio"] = ratio
            ema, baseline = ratio, 1.0
        else:
            self.__dict__.pop("_desk_lux_ratio", None)
        self.__dict__["_desk_fill_diagnostic"] = {
            "eligible": eligible, "period": period, "activity": mode,
            "reason": "physical_lease" if eligible else "no_automatic_desk_lease",
        }
        now = now or self._now() if eligible else now
        floor = self._desk_floor_for_period(
            period, now, mode=mode, colored=colored or mode == "gaming",
        ) if eligible else None
        result = apply_desk_camera_fill(
            state, mode, period, ema, baseline, eligible=eligible, floor_override=floor,
        )
        # Generic Gaming's warm-white L2 uses the same lift-only desk
        # contract as its accepted ScreenSync frames. Do not let a physical
        # receipt dim the canonical Gaming target.
        if mode == "gaming" and eligible and result.get("2", {}).get("bri", 0) < state.get("2", {}).get("bri", 0):
            result = state
        progress = self._twilight_progress(period, now) if eligible else None
        if progress is not None and result.get("2", {}).get("on") is True:
            # Ease the policy as well as the authored scene: General/day had
            # its own room-lux balance, and other daytime modes had no new lift.
            start = state["2"].get("bri")
            if mode == "general":
                start = _apply_general_desk_lux_balance(
                    state, raw_ema, raw_baseline,
                )["2"].get("bri")
            if isinstance(start, (int, float)) and "bri" in result["2"]:
                target = round(start + (result["2"]["bri"] - start) * progress)
                result = {**result, "2": {**result["2"], "bri": target}}
        # Manual Activity only lends extra L2 output. Enforce this after
        # twilight interpolation: General's baseline lux balance may lower the
        # interpolation start even when the raw fill stage was lift-only.
        if manual and result.get("2", {}).get("bri", 0) <= state.get("2", {}).get("bri", 0):
            result = state
        light = state.get("2", {})
        reason = "physical_lease" if eligible else "no_automatic_desk_lease"
        if eligible:
            if period not in {"evening", "night", "late_night"}:
                reason = "daylight_policy_unchanged"
            elif mode not in {"general", "working", "watching", "gaming", "relax", "social", "cooking"}:
                reason = "unsupported_activity"
            elif light.get("on") is not True:
                reason = "off_target_preserved"
            elif colored:
                reason = "colored_brightness_floor" if mode in {"gaming", "relax", "social"} else "colored_target_preserved"
            elif not isinstance(light.get("ct"), (int, float)) or not 333 <= light["ct"] <= 500:
                reason = "not_warm_ct"
        self.__dict__["_desk_fill_diagnostic"].update(
            reason=reason, applied=result != state,
            lux_available=ema is not None and baseline is not None,
        )
        if result != state and light_receipt is not None:
            if receipts is None:
                return state  # No scoped per-light acceptance boundary.
            receipts["2"] = light_receipt
        return result

    def _evening_start(self, now):
        try:
            weather = self._weather_service.get_cached() if self._weather_service else None
        except Exception:
            weather = None
        return _calc_resolve_evening_start(
            self._schedule_config, now, sunset_ts=(weather or {}).get("sunset"),
        )

    def _watching_period_edges(self, now, period):
        """Use the ordinary schedule at each possible change within a frame."""
        utc = now.astimezone(timezone.utc)
        # Hour-based schedule edges and the trusted sunset may both fall
        # inside one frame. Only the existing period resolver decides.
        edges = {utc.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)}
        if period == "day":
            edges.add(self._evening_start(now).astimezone(timezone.utc))
        for edge in sorted(edges):
            seconds = (edge - utc).total_seconds()
            if 0 < seconds <= SCREEN_SYNC_FRESH_SECONDS:
                yield seconds, self._get_time_period(edge.astimezone(now.tzinfo))

    def _twilight_progress(self, period, now):
        if period != "evening":
            return None
        elapsed = (now - self._evening_start(now)).total_seconds()
        total = GENERAL_SUNSET_RAMP_MINUTES * 60
        return elapsed / total if 0 <= elapsed < total else None

    def _desk_floor_for_period(self, period, now, *, mode=None, colored=False):
        """Share the same easing with the legacy Watching overlay."""
        # Generic Gaming uses its existing colored-fill comfort envelope
        # even when the functional lamp is warm white. The route and static
        # path share this exact fallback as well as the transition floors.
        floor = DESK_COLORED_FILL.get(period) if mode == "gaming" and colored else None
        if period in {"evening", "night"}:
            schedule = self._schedule_config.weekday if now.weekday() < 5 else self._schedule_config.weekend
            hour = schedule.winddown_start_hour if period == "evening" else schedule.late_night_start_hour
            end = now.replace(hour=hour, minute=0, second=0, microsecond=0)
            remaining = (end - now).total_seconds()
            if 0 < remaining <= WINDDOWN_RAMP_MINUTES * 60:
                values = DESK_COLORED_FILL if colored else {"evening": 110, "night": 90, "late_night": 70}
                start_floor = values[period]
                end_floor = values["night" if period == "evening" else "late_night"]
                floor = end_floor + (start_floor - end_floor) * remaining / (WINDDOWN_RAMP_MINUTES * 60)
        progress = self._twilight_progress(period, now)
        if progress is not None:
            floor = (160 + (110 - 160) * progress if mode == "watching"
                     else (DESK_COLORED_FILL["evening"] if colored else 110) * progress)
        return floor

    def _compose_general_state(self, state: dict[str, Any], period: str, *, now=None) -> dict[str, Any]:
        """Apply fresh Desk lux balance, then shared fixture comfort ceilings."""
        fresh_zone, _ = self._current_zone_posture()
        physical = mode_physical_validator.get() if period != "day" else None
        new_fill = bool(period != "day" and physical is not None and physical()
                        and not self._manual_override)
        if fresh_zone == "desk":
            ema, baseline = self._read_fresh_bedroom_lux()
            before = state
            state = _apply_general_desk_lux_balance(state, ema, baseline)
            if new_fill and "2" in before:
                state = {**state, "2": before["2"]}  # L2 has one lux stage; retain L5 dimming.
        if period != "day":
            state = self._compose_desk_camera_fill(state, "general", period, now=now)
        comfort_zone = self._fixture_comfort_zone()
        return _enforce_fixture_comfort_invariants(
            state, "general", period, comfort_zone,
        )

    # Backwards-compat for tests / callers referencing the classmethod form
    _lux_to_multiplier = staticmethod(lux_to_multiplier)

    def _read_fresh_camera_lux(self) -> tuple[Optional[float], Optional[float]]:
        """Return ``(ema_lux, baseline_lux)`` if the camera reading is fresh.

        Both values are ``None`` when the camera isn't wired up, is
        disabled or paused, hasn't been calibrated, or the last reading
        is older than ``LUX_STALE_SECONDS``. Engine state stays here
        rather than in the calculator so the calculator can remain
        agnostic of the camera service object.
        """
        return self._read_room_lux(self._camera_service, "living_room")

    def _apply_lux_multiplier(
        self, state: dict[str, Any], mode: str
    ) -> dict[str, Any]:
        """Adjust per-light brightness by ambient lux (shim → calculator).

        Reads the fresh camera lux off ``self`` (gated on staleness +
        camera enabled/paused/calibrated). Hysteresis state lives here:
        the calculator returns the new last-multiplier value, which we
        store back on ``self._last_lux_multiplier``.

        Weather class is threaded in so the calculator can shift the
        effective baseline — storms drop the baseline so the same lux
        reading lands deeper in the curve's lift region (Layer 2 of the
        weather-aware brightness work).
        """
        # Only the ordinary camera-selected Relax pass has authority here.
        # Never feed physical lx to any camera-gray, navigation or learning curve.
        if mode == "relax" and self.__dict__.get("_lite_brightness") is not None:
            from backend.services.couch_brightness import trim_couch_lights
            adjusted = trim_couch_lights(self, state, mode_light_receipts.get())
            if adjusted is not None:
                return adjusted
        ema, baseline = self._read_fresh_camera_lux()
        weather = self._get_current_weather_condition()
        new_state, new_mult, new_class = _calc_apply_lux_multiplier(
            state, mode, ema, self._last_lux_multiplier, baseline,
            weather_class=weather,
            last_weather_class=self._last_weather_class,
        )
        self._last_lux_multiplier = new_mult
        self._last_weather_class = new_class
        if new_state is state:
            return state
        # Latitude owns only the living-room/kitchen brightness input. Do not
        # propagate its scalar to bedroom fixtures or unrelated accent owners.
        if any(lid in state for lid in ("1", "3", "4")):
            new_state = {lid: new_state[lid] if lid in {"1", "3", "4"} else light
                         for lid, light in state.items()}
        else:
            new_state = state
        return new_state

    # Class-level aliases kept for back-compat with tests that read these
    # off the engine class. The canonical home for these constants is
    # backend.services.light_state_calculator.
    _BED_RECLINED_L1_NIGHT_DEFAULT = BED_RECLINED_L1_NIGHT_DEFAULT
    _BED_RECLINED_L2_WATCHING_BRI = BED_RECLINED_L2_WATCHING_BRI
    _BED_RECLINED_L1_RATIO = BED_RECLINED_L1_RATIO
    _ZONE_POSTURE_FRESHNESS_SECONDS = ZONE_POSTURE_FRESHNESS_SECONDS

    def _fresh_camera_attr(
        self, camera: Any, value_attr: str, ts_attr: str,
    ) -> Optional[str]:
        """Read ``camera.{value_attr}`` only if its commit timestamp is fresh.

        Returns ``None`` if camera is missing, the value is missing, or the
        commit timestamp is older than ``ZONE_POSTURE_FRESHNESS_SECONDS``.
        Cameras that don't expose the timestamp attribute (older fakes /
        stubs) bypass the freshness gate so existing tests continue to work.
        """
        if camera is None:
            return None
        value = getattr(camera, value_attr, None)
        if value is None:
            return None
        # Tests use plain stubs without the *_committed_at attribute — only
        # apply the freshness gate when the timestamp surface exists.
        if not hasattr(camera, ts_attr):
            return value
        committed_at = getattr(camera, ts_attr, None)
        if committed_at is None:
            return None
        age = (datetime.now(timezone.utc) - committed_at).total_seconds()
        if age > ZONE_POSTURE_FRESHNESS_SECONDS:
            return None
        return value

    def is_at_desk_fresh(self) -> bool:
        """True iff a fresh at-desk confirmation exists from any presence source.

        Used by autonomous mode-setters (late-night rescue, behavioral
        predictor, fusion override) to defer to active desk presence. The
        signal is multi-source: PresenceFusion combines the Latitude
        camera (zone=desk) with the desktop pc_agent (face_present), so a
        weak-face Latitude chair-back FP no longer hides Anthony when the
        desktop sees him head-on.
        """
        # Prefer PresenceFusion when wired — it is the source-aware path.
        # Fall back to direct camera reading for boot-time / test paths
        # where the fusion layer is not built yet.
        presence = self._presence_fusion
        if presence is not None:
            return presence.is_at_desk_fresh(ZONE_POSTURE_FRESHNESS_SECONDS)
        zone, _ = self._current_zone_posture()
        return zone == "desk"


    def is_recently_at_desk(
        self, window_seconds: int = RECENT_DESK_ATTENDANCE_SECONDS,
    ) -> bool:
        """True iff the desk was confirmed recently enough to veto automation.

        PresenceFusion keeps a high-water mark that survives a non-confirming
        desktop frame, which is the important distinction from
        ``is_at_desk_fresh``. Use this for autonomous idle/relax pushes that
        should not fire while Anthony is still plausibly at the desk.
        """
        presence = self._presence_fusion
        if presence is not None:
            try:
                seconds_since = presence.seconds_since_at_desk()
                if seconds_since is not None:
                    return seconds_since <= window_seconds
                return presence.is_at_desk_fresh(window_seconds)
            except Exception:
                logger.debug(
                    "PresenceFusion recent-desk check failed", exc_info=True,
                )
        return self.is_at_desk_fresh()

    def _attendance_veto_reason(self) -> Optional[str]:
        """Reason an autonomous mode push should defer to active attendance."""
        if self.is_recently_at_desk():
            return "recent_desk_attendance"
        if self.is_recent_process_working():
            return "process_working_recent"
        return None

    def _ambient_relax_veto_reason(self) -> Optional[str]:
        """Neutral software activity is not inactivity or physical room proof."""
        attendance = self._attendance_veto_reason()
        if attendance is not None:
            return attendance
        observation = self._last_process_observation_by_device.get("desktop")
        now = datetime.now(tz=TZ)
        if (
            observation is not None
            and observation.source == "process"
            and observation.observed_mode == "idle"
            and observation.input_idle_valid is True
            and observation.idle_seconds is not None
            and observation.detected_at is not None
            and 0 <= (now - observation.received_at).total_seconds() <= SLEEPING_WAKE_DETECTED_AT_MAX_AGE_SECONDS
            and 0 <= (now - observation.detected_at).total_seconds() <= SLEEPING_WAKE_DETECTED_AT_MAX_AGE_SECONDS
            and 0 <= observation.idle_seconds < SLEEPING_WAKE_DESKTOP_MAX_IDLE_SECONDS
        ):
            return "active_desktop_neutral_input"
        return None

    def _has_fresh_mode_replacement(self, now: datetime) -> bool:
        """Whether a fresh semantic source can safely replace user intent."""
        return has_fresh_mode_replacement(
            self._current_mode,
            self._mode_source,
            self._mode_source_key,
            self._last_mode_source_report_at,
            now,
        )

    def _override_is_user_owned(self) -> bool:
        """Return whether the active override represents explicit user intent."""
        return override_is_user_owned(
            self._manual_override,
            self._override_source,
        )

    def _manual_sleep_held(self) -> bool:
        """A user-selected Sleep is a privacy hold, including after restart."""
        return self._override_mode == "sleeping" and self._override_is_user_owned()

    def is_present_in_room(self) -> bool:
        """True iff a presence source shows the user is visibly here right now.

        Zone-independent — answers "is someone here?" rather than "at the
        desk?". The ``ambient_relax`` soft-default consults this so it no
        longer treats "present but not at the desk" (e.g. on the couch — the
        Latitude's living-room view since the 2026-05-27 relocation) as
        "nobody home" and force-flip to relax.

        Strong presence (pose / face≥0.70) OR a fresh committed zone. The
        committed-zone arm matters at night: couch detection is often
        weak-face-only (conf ~0.3-0.45, never strong — measured 2026-05-27),
        but the committed couch zone survives the 15s hysteresis + face-anchor
        gating, so it's a reliable "someone is here" signal that strong
        presence alone misses. An empty couch does not commit a zone. Returns
        False when PresenceFusion isn't wired (boot / tests).
        """
        presence = self._presence_fusion
        if presence is None:
            return False
        return presence.is_strongly_present_any() or presence.latest_zone() is not None

    async def signal_presence(self, source: str) -> None:
        """Signal that a human is physically present in the apartment.

        Clears `_external_off_detected` if set, releasing the run_loop
        suppression that the `_check_external_off` mechanism armed when
        the Hue iOS app's "Leaving home" automation turned all lights off.
        Without this hook, the flag only clears when `report_activity`
        fires with a non-idle mode — which can't happen if the user
        walks in but doesn't touch the PC.

        Camera absent→present and the geofence arrive both route here —
        physical presence is the ONLY thing that releases a hard
        (geofence-armed) hold; residual process reports are not it.
        Idempotent: no-op when nothing is armed.

        Args:
            source: Caller identifier for telemetry ("camera",
                "geofence:<src>"; "audio" if/when the parked
                Latitude-mic path ships).
        """
        if self._host_return_hold:
            logger.info(
                "Presence signal from %s ignored while host RETURNING_HOME hold is active",
                source,
            )
            return
        if not self._external_off_detected and not self._away_hold:
            return
        self._away_hold = False
        self._external_off_detected = False
        await self._refresh_camera_owner_if_current(self.current_mode, self._mode_transition_revision)
        logger.info(
            "Presence signal from %s — clearing external-off suppression "
            "so automation can resume",
            source,
        )
    @property
    def host_return_hold_active(self) -> bool:
        return self._host_return_hold

    def arm_host_return_suppression(self, source: str) -> None:
        """Hold automation until the host Return Home transaction publishes HOME."""
        self._host_return_hold = True
        self._external_off_detected = True
        self._away_hold = True
        self._home_awake_confirmed = False
        self._overnight_awake_at = None
        self._invalidate_dedup_cache()
        self._invalidate_external_light_owners("host_return")
        self._schedule_camera_owner_refresh()
        logger.info("Host RETURNING_HOME suppression armed by %s", source)

    async def complete_host_return(self, source: str, *, release_away: bool) -> None:
        """Release host ownership; optionally release ordinary Away suppression too."""
        self._host_return_hold = False
        if release_away:
            self._away_hold = False
            self._external_off_detected = False
        await self._refresh_camera_owner_if_current(self.current_mode, self._mode_transition_revision)
        logger.info(
            "Host RETURNING_HOME suppression released by %s (release_away=%s)",
            source, release_away,
        )

    async def prepare_home_occupancy_transition(self, source: str) -> None:
        """Durably clear stale awake authority before Away can become Home.

        AwayManager calls this while hard Away/host suppression is still held,
        before it persists Home. If persistence fails, the occupancy transition
        must fail closed instead of publishing Home with an old awake latch.
        """
        self._home_awake_confirmed = False
        self._overnight_awake_at = None
        await self._refresh_camera_owner_if_current(self.current_mode, self._mode_transition_revision)
        await self._persist_override_state(raise_on_error=True)
        logger.info("Prepared Home occupancy lifecycle by %s", source)

    def arm_away_suppression(self, source: str) -> None:
        """Arm the external-off run_loop suppression with a HARD hold.

        Same flag `_check_external_off` sets when it detects an
        externally-darkened apartment — but armed proactively by the
        AwayManager on a geofence LEAVE (no 60s detection race), and
        with `_away_hold` set so residual PC process reports can't
        clear it (see report_activity). Released ONLY by
        `signal_presence` (geofence arrive, camera absent→present).

        Also invalidates the per-light dedup cache: the apartment is
        being forced dark, so the cache no longer reflects the bridge.
        Without this, a camera-walk-in release (phone left in the car,
        geofence missed) would dedup-skip the re-light and leave the
        user standing in a dark, unsuppressed apartment.

        Idempotent; upgrades a soft (Hue-app-detected) suppression to a
        hard one when both fire on the same departure.
        """
        already_armed = self._external_off_detected
        self._external_off_detected = True
        self._away_hold = True
        self._home_awake_confirmed = False
        self._overnight_awake_at = None
        self._invalidate_dedup_cache()
        self._invalidate_external_light_owners("away")
        self._schedule_camera_owner_refresh()
        if not already_armed:
            logger.info(
                "Away suppression armed by %s (hard hold) — run_loop will "
                "skip autonomous setters until presence returns",
                source,
            )
        else:
            logger.info(
                "Away suppression upgraded to hard hold by %s",
                source,
            )

    @property
    def lighting_transition_boundary(self) -> LightingTransitionBoundary:
        """Shared serialization boundary for autonomous Hue writers."""
        return self._transition_boundary

    @property
    def bedroom_gradient_binding(self):
        fixture = self._bedroom_gradient.fixture
        return fixture.binding if fixture is not None else None

    def bind_bedroom_gradient(self, binding, adapter) -> None:
        self._bedroom_gradient.bind(binding, adapter)

    def bedroom_gradient_manual(self, binding) -> bool:
        return self._bedroom_gradient.is_manual(binding)

    def capture_desk_gradient(self, *, source, mode, bands, foreground, accepted_at, context_valid,
                highlight=False, valheim_fire=False):
        """Capture before any other frame IO. The returned submitter is single-use."""
        return self._bedroom_gradient.capture(
            source=source, mode=mode, bands=bands, foreground=foreground, highlight=highlight,
            valheim_fire=valheim_fire,
            accepted_at=accepted_at, context_valid=context_valid,
        )

    async def dispatch_bedroom_gradient(self, binding, state, *, context_valid):
        return await self._bedroom_gradient.dispatch(binding, state, context_valid)

    def capture_bedroom_gradient_off(self, binding):
        """Pin this lamp's group Off before the caller waits on inventory."""
        fixture = self._bedroom_gradient.fixture
        if fixture is None or fixture.binding is not binding or not fixture.connected:
            return None
        authority = self._transition_boundary.authority
        with authority.publication_gate():
            if fixture is not self._bedroom_gradient.fixture:
                return None
            lease = authority.issue("websocket_manual", [binding.light_id])
            return lease if authority._valid_raw(lease) else None

    async def dispatch_bedroom_gradient_off(self, binding, state, *, context_valid, entry_lease=None):
        return await self._bedroom_gradient.dispatch(
            binding, state, context_valid, group=True, entry_lease=entry_lease,
        )

    async def resume_bedroom_gradient(self, binding, *, context_valid):
        return await self._bedroom_gradient.resume(binding, context_valid)

    async def turn_off_bedroom_gradient_for_away(self, binding, transitiontime, *, still_away):
        return await self._bedroom_gradient.away_off(binding, transitiontime, still_away)

    def capture_bedroom_gradient_departure(self):
        """Pin the Off target before occupancy persistence, including a same-ID relink."""
        fixture = self._bedroom_gradient.fixture
        if fixture is None:
            return None

        async def send(transitiontime, *, still_away):
            if self._bedroom_gradient.fixture is not fixture:
                return False
            return await self.turn_off_bedroom_gradient_for_away(
                fixture.binding, transitiontime, still_away=still_away,
            )

        return fixture.binding.light_id, send

    def supersede_screen_sync_lights(
        self, light_ids: set[str], *, acknowledged_owner_manual: bool = False,
    ) -> None:
        """Relinquish stale ScreenSync ownership after another writer succeeds."""
        sync = self._screen_sync
        supersede = getattr(sync, "supersede_light", None)
        if not callable(supersede):
            return
        for light_id in light_ids:
            if acknowledged_owner_manual:
                supersede(str(light_id), acknowledged_owner_manual=True)
            else:
                supersede(str(light_id))

    @property
    def bedroom_gradient_epoch(self):
        """Opaque enrollment identity, including the absence of an enrollment."""
        return self._bedroom_gradient.epoch

    async def reapply_current_mode(self, *, force_resend: bool = True, accent_epoch=None) -> None:
        """Re-apply the current effective mode's lighting on demand.

        Public surface for the AwayManager's welcome-home sequence (and
        any future caller that needs a deterministic re-light): after an
        away window the bridge is dark but the dedup cache still holds
        pre-departure values, so the default apply would dedup-skip.
        Uses the override-aware ``current_mode`` property — never the raw
        ``_current_mode`` field (see feedback_current_mode_field_footgun).
        """
        self._capture_navigation_evaluation("restoration_tick")
        # League, celebration and camera overlays restore the original six.
        # Only a genuine Home decision carries its original enrollment here.
        await self._apply_mode(
            self.current_mode, force_resend=force_resend, **self._accent_filter(accent_epoch),
        )

    def is_recent_process_working(
        self, window_seconds: int = RECENT_PROCESS_WORKING_SECONDS,
    ) -> bool:
        """True iff the PC agent reported ``mode=working`` within the window.

        Camera zone is the primary attendance signal but is brittle in dark
        rooms / pose-only conditions. The PC agent (psutil-driven, reports
        every 5s when active) is an independent attendance signal — used as
        a parallel veto by autonomous relax pushes (late-night rescue).
        10-minute default tolerates idle thinking gaps while staying
        conservative against "user left for the night."
        """
        if self._last_process_working_at is None:
            return False
        age = (
            datetime.now(tz=TZ) - self._last_process_working_at
        ).total_seconds()
        return age < window_seconds

    def is_recent_desktop_interaction(
        self,
        *,
        max_idle_seconds: float,
        max_report_age_seconds: float,
    ) -> bool:
        """Whether fresh desktop process evidence proves recent real input.

        This is deliberately narrower than the activity detector's Gaming hold:
        callers choose a short idle bound suitable for physical-presence
        arbitration. A stale/missing desktop agent, missing idle factor, clock
        skew, or an idle value at/above the bound all fail open so physical
        navigation can proceed.
        """
        return _is_recent_desktop_interaction(
            self._last_process_observation_by_device.get("desktop"),
            datetime.now(tz=TZ),
            max_idle_seconds=max_idle_seconds,
            max_report_age_seconds=max_report_age_seconds,
        )

    @staticmethod
    def _qualifies_interactive_sleep_wake(
        observation: Optional[ProcessObservation],
        *,
        sleeping_started_at: Optional[datetime],
    ) -> bool:
        """Whether a process report proves contemporaneous post-Sleep human wake.

        Only the Desktop lane may earn this authority, and only when the
        activity semantic is awake/interactively meaningful *and* the trusted
        desk-device Raw Input evidence is inside the established 15-second
        boundary. Global keyboard/mouse idle is intentionally insufficient.
        The inferred trusted input must also be demonstrably newer than the
        Sleeping transition; otherwise the click/key used to enter Sleeping
        could immediately be recycled as wake evidence.
        """
        if observation is None or observation.device != "desktop":
            return False
        if observation.observed_mode not in SLEEPING_WAKE_INTERACTIVE_MODES:
            return False
        if (
            observation.trusted_input_idle_seconds is None
            or observation.trusted_input_valid is not True
        ):
            return False
        if observation.detected_at is None or sleeping_started_at is None:
            return False
        sleeping_age_seconds = (
            observation.detected_at - sleeping_started_at
        ).total_seconds()
        return bool(
            0.0 <= observation.trusted_input_idle_seconds
            < SLEEPING_WAKE_DESKTOP_MAX_IDLE_SECONDS
            and sleeping_age_seconds
            > observation.trusted_input_idle_seconds
            + SLEEPING_WAKE_INPUT_QUANTIZATION_SECONDS
        )

    def _record_process_observation(
        self,
        mode: str,
        factors: Optional[list[dict]],
        now: datetime,
        *,
        detected_at: Optional[str] = None,
    ) -> ProcessObservation:
        """Store the latest raw process/classifier observation for one device."""
        device = _activity_device(factors) or "unknown"
        parsed_detected_at: Optional[datetime] = None
        if detected_at:
            try:
                candidate = datetime.fromisoformat(detected_at)
                if candidate.tzinfo is None:
                    candidate = candidate.replace(tzinfo=TZ)
                else:
                    candidate = candidate.astimezone(TZ)
                age = (now - candidate).total_seconds()
                if (
                    -SLEEPING_WAKE_DETECTED_AT_FUTURE_SKEW_SECONDS
                    <= age <= SLEEPING_WAKE_DETECTED_AT_MAX_AGE_SECONDS
                ):
                    parsed_detected_at = candidate
            except (TypeError, ValueError):
                parsed_detected_at = None
        self._process_observation_revision += 1
        observation = ProcessObservation(
            observed_mode=mode,
            candidate_mode=_string_factor(factors, "candidate_mode"),
            candidate_reason=_string_factor(factors, "candidate_reason"),
            idle_seconds=_number_factor(factors, "idle"),
            input_idle_valid=_bool_factor(factors, "input_idle_valid"),
            trusted_input_idle_seconds=_number_factor(factors, "trusted_input_idle"),
            trusted_input_valid=_bool_factor(factors, "trusted_input_valid"),
            detected_at=parsed_detected_at,
            pending_mode=_string_factor(factors, "pending_mode"),
            pending_dwell_age=_number_factor(factors, "pending_dwell_age"),
            gaming_qualification=_string_factor(
                factors, "gaming_qualification",
            ),
            source="process",
            device=device,
            received_at=now,
            revision=self._process_observation_revision,
        )
        self._last_process_observation_by_device[device] = observation
        if (
            len(self._last_process_observation_by_device)
            > PHYSICAL_CONTEXT_PROCESS_DEVICE_LIMIT
        ):
            oldest_device = min(
                self._last_process_observation_by_device,
                key=lambda key: (
                    self._last_process_observation_by_device[key].received_at
                ),
            )
            self._last_process_observation_by_device.pop(oldest_device, None)
        return observation

    def _process_observation_is_current(self, observation: ProcessObservation) -> bool:
        """A suspended report may not commit over newer same-device evidence."""
        current = self._last_process_observation_by_device.get(observation.device)
        return bool(
            current is observation and current.revision == observation.revision
        )

    def _record_process_semantic(
        self,
        observation: ProcessObservation | str,
        factors: Optional[list[dict]] = None,
        now: Optional[datetime] = None,
    ) -> None:
        """Commit one already-arbitrated process observation as a semantic.

        The string/factors form is retained for existing physical-context
        fixtures and callers. Runtime reporting always passes a raw observation
        that was captured before arbitration.
        """
        if isinstance(observation, str):
            observation = self._record_process_observation(
                observation, factors, now or datetime.now(tz=TZ),
            )
        if not self._process_observation_is_current(observation):
            return
        self._last_process_semantic_by_device[observation.device] = (
            ProcessSemanticEvidence(
                committed_mode=observation.observed_mode,
                candidate_mode=observation.candidate_mode,
                candidate_reason=observation.candidate_reason,
                idle_seconds=observation.idle_seconds,
                pending_mode=observation.pending_mode,
                pending_dwell_age=observation.pending_dwell_age,
                gaming_qualification=observation.gaming_qualification,
                source=observation.source,
                device=observation.device,
                received_at=observation.received_at,
                revision=observation.revision,
            )
        )
        if (
            len(self._last_process_semantic_by_device)
            > PHYSICAL_CONTEXT_PROCESS_DEVICE_LIMIT
        ):
            oldest_device = min(
                self._last_process_semantic_by_device,
                key=lambda key: (
                    self._last_process_semantic_by_device[key].received_at
                ),
            )
            self._last_process_semantic_by_device.pop(oldest_device, None)

    def _retract_latitude_watching_for_desk(self) -> None:
        """Retract only the displaced positive media vote; retain raw reports.

        Call synchronously inside a qualified Desk acceptance commit, before
        publishing fusion. Other devices and other Latitude semantics survive.
        """
        semantic = self._last_process_semantic_by_device.get("latitude")
        if (
            semantic is not None and semantic.device == "latitude"
            and semantic.source == "process"
            and semantic.committed_mode == "watching"
        ):
            self._last_process_semantic_by_device.pop("latitude", None)

    def _derived_process_semantic(self) -> Optional[ProcessSemanticEvidence]:
        """Return the freshest accepted process voter for fusion.

        Fusion freshness is an eligibility condition, not a tiebreaker.  A
        stale higher-priority semantic must not suppress a fresh lower-priority
        semantic from another device; once eligible, the established mode
        priority and then recency choose the single non-double-counting voter.
        """
        now = self._now()
        fresh_semantics = [
            evidence
            for evidence in self._last_process_semantic_by_device.values()
            if 0 <= (now - evidence.received_at).total_seconds()
            <= SOURCE_STALE_SECONDS
        ]
        if not fresh_semantics:
            return None
        return max(
            fresh_semantics,
            key=lambda evidence: (
                MODE_PRIORITY.get(evidence.committed_mode, 0),
                evidence.received_at,
            ),
        )

    def _scheduled_game_lighting(self) -> bool:
        """Only the real automatic schedule lends its Desk, never a user scene or test."""
        return (
            self._manual_override and self._override_source in {"gameday:auto", "gameday:auto:pregame"}
            and self.current_mode == GAMEDAY_SCHEDULE_TARGETS[self._override_source]
        )

    def scheduled_desk_mode(self) -> str | None:
        """The schedule owns Activity. Only verified desktop media owns these lamps."""
        if (
            not self._scheduled_game_lighting() or self._scheduled_desk_celebrations
            or self._current_mode not in {"gaming", "watching"}
            or self._mode_source != "process" or self._mode_source_key != "process:desktop"
            or self._active_scene_override_key or self._gaming_scene_override
            or self._gaming_scene_transition_pending or self._active_effect_name
            or self._scene_overrides.get(self.current_mode, {}).get(self._get_time_period())
            or self._presence_fusion is None or self._presence_fusion.latest_zone(
                max_age_s=PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS,
            ) != "desk"
        ):
            return None
        decision = self._resolve_desk_process_authority(
            self._now(), DeskAuthorityState(), scheduled_desk=True,
        )
        if decision.selection == (self._current_mode, "process:desktop"):
            return self._current_mode
        return None

    def _scheduled_desk_key(self, mode):
        if mode is not None:
            return (self._mode_transition_revision, mode, self._current_game, self._get_time_period())
        return None

    async def _refresh_scheduled_desk(self, apply_mode):
        """Apply just the Desk on a real media/position edge, never on every frame."""
        if (
            not self._scheduled_game_lighting() or self._scheduled_desk_celebrations
            or not self._enabled or self.is_dnd_active() or self.house_state != "home"
            or self._away_hold or self._host_return_hold or self._external_off_detected
            or self._current_mode == "sleeping" or self._active_scene_override_key
            or self._gaming_scene_override or self._gaming_scene_transition_pending
            or self._active_effect_name
        ):
            return
        if self._scheduled_desk_key(self.scheduled_desk_mode()) != self._scheduled_desk_target:
            await apply_mode(self.current_mode, scheduled_desk_only=True)

    def begin_scheduled_desk_celebration(self):
        """Defer Desk changes and reject pending colors until the last celebration ends."""
        if not self._scheduled_game_lighting():
            return None
        self._scheduled_desk_celebrations += 1
        revision = self._mode_transition_revision
        epoch = self.bedroom_gradient_epoch
        fixture = self._bedroom_gradient.fixture
        if fixture is not None:
            fixture.pending = None

        def release():
            self._scheduled_desk_celebrations -= 1
            if (
                not self._scheduled_desk_celebrations and revision == self._mode_transition_revision
                and self._scheduled_game_lighting()
                and (self._scheduled_desk_target is not None or self.scheduled_desk_mode() is not None)
            ):
                return epoch
            return None

        return release

    def _resolve_desk_process_authority(
        self, now: datetime, previous: DeskAuthorityState, *,
        source_invalidated: bool = False, scheduled_desk: bool = False,
    ) -> DeskAuthorityDecision:
        """Persistent, clock-injected Desk policy; the caller owns actuation.

        One caller must carry state across reports, observations and expiry.
        Deadlines belong to this source, regardless of the fused zone. A
        deadline alone is not permission to restore or write lights. The caller
        must fence its handoff against observation and transition revisions.
        """
        if (
            not self._enabled or self.is_dnd_active()
            or (self._manual_override and not (scheduled_desk and self._scheduled_game_lighting()))
            or self._away_hold or self._host_return_hold
            or self._external_off_detected or self.house_state != "home"
            or self._current_mode == "sleeping"
        ):
            return DeskAuthorityDecision(DeskAuthorityState(), "protected", None, None)

        desktop = self._physical_context_source_reading("desktop")
        desk = bool(
            not source_invalidated and desktop is not None
            and desktop.source == "desktop" and desktop.face_present is True
            and desktop.detection_source in {None, "face"}
            and desktop.zone == "desk"
            and -2.0 <= self._physical_context_reading_age(desktop, now)
            <= PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS
        )
        from backend.services.presence_fusion import PresenceFusion

        latitude = self._physical_context_source_reading("latitude")
        conflict = bool(
            desk and latitude is not None and latitude.source == "latitude"
            and latitude.zone in {"couch", "bed"}
            and -2.0 <= self._physical_context_reading_age(latitude, now)
            <= PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS
            and PresenceFusion._is_strongly_present(latitude)
        )
        # Inclusive freshness needs a wake strictly after the expiry boundary.
        tick = timedelta(microseconds=1)
        deadlines = []
        if desk:
            deadlines.append(desktop.captured_at + timedelta(
                seconds=PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS,
            ) + tick)
        if conflict:
            deadlines.append(latitude.captured_at + timedelta(
                seconds=PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS,
            ) + tick)

        semantic = self._last_process_semantic_by_device.get("desktop")
        semantic_fresh = bool(
            semantic is not None and semantic.device == "desktop"
            and semantic.source == "process"
            and semantic.committed_mode in {"working", "gaming", "watching", "social"}
            and 0 <= (now - semantic.received_at).total_seconds() <= SOURCE_STALE_SECONDS
        )
        if semantic_fresh:
            deadlines.append(semantic.received_at + timedelta(
                seconds=SOURCE_STALE_SECONDS,
            ) + tick)

        if desk and not conflict:
            selection = (
                (semantic.committed_mode, "process:desktop")
                if semantic_fresh else ("idle", "time")
            )
            state = DeskAuthorityState(selection, desktop.captured_at + timedelta(
                seconds=PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS,
            ))
            return DeskAuthorityDecision(state, "desk", selection, min(deadlines))

        if previous.selection is None:
            return DeskAuthorityDecision(
                DeskAuthorityState(), "conflict" if conflict else "unqualified",
                None, min(deadlines) if deadlines else None,
            )

        # Conflict/negative/invalidation starts loss when processed; silent
        # expiry starts at capture+8, even when the timer wakes up late.
        loss = previous.loss_started_at
        if loss is None:
            loss = now
            fresh_negative = bool(
                desktop is not None
                and -2.0 <= self._physical_context_reading_age(desktop, now)
                <= PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS
                and not desk
            )
            if (
                not conflict and not source_invalidated and not fresh_negative
                and previous.desk_expires_at
            ):
                loss = min(now, previous.desk_expires_at)
        restore_at = loss + timedelta(seconds=PHYSICAL_CONTEXT_PRESENCE_LOSS_SECONDS)
        if now >= restore_at:
            # No saved media replay: restoration requires ordinary fresh source
            # selection. Persistent conflict continues abstaining.
            return DeskAuthorityDecision(
                DeskAuthorityState(), "conflict" if conflict else "released",
                None, min(deadlines) if deadlines else None,
            )
        deadlines.append(restore_at)
        selection = previous.selection
        if selection[1] == "process:desktop" and not semantic_fresh:
            selection = ("idle", "time")
        state = DeskAuthorityState(selection, previous.desk_expires_at, loss)
        return DeskAuthorityDecision(
            state, "conflict" if conflict else "loss_dwell", selection, min(deadlines),
        )

    def _desk_process_authority_candidate(
        self, now: datetime,
    ) -> Optional[tuple[str, str]]:
        """Pure #370 policy for replacing autonomous Latitude Watching.

        Deliberately not wired into reports, fusion, or the observation/timer
        paths yet. A caller must reconcile all four together through existing
        mode/application ownership gates. This method grants no write authority,
        changes no evidence, and never infers Working from a face alone.
        """
        if (
            not self._enabled
            or self._manual_override
            or self.is_dnd_active()
            or self._away_hold
            or self._host_return_hold
            or self._external_off_detected
            or self.house_state != "home"
            or self._current_mode != "watching"
            or self._mode_source != "process"
            or self._mode_source_key != "process:latitude"
        ):
            return None

        desktop = self._physical_context_source_reading("desktop")
        if (
            desktop is None
            or desktop.source != "desktop"
            or desktop.face_present is not True
            or desktop.detection_source not in {None, "face"}
            or desktop.zone != "desk"
            or not -2.0 <= self._physical_context_reading_age(desktop, now)
            <= PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS
        ):
            return None

        # Abstain on simultaneous strong opposing physical evidence, even if
        # the Desktop capture is newer. Software playback never enters this
        # geographic decision. Use the existing source qualification rules.
        from backend.services.presence_fusion import PresenceFusion

        latitude = self._physical_context_source_reading("latitude")
        if (
            latitude is not None
            and latitude.source == "latitude"
            and latitude.zone in {"couch", "bed"}
            and -2.0 <= self._physical_context_reading_age(latitude, now)
            <= PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS
            and PresenceFusion._is_strongly_present(latitude)
        ):
            return None

        semantic = self._last_process_semantic_by_device.get("desktop")
        if (
            semantic is not None
            and semantic.device == "desktop"
            and semantic.source == "process"
            and semantic.committed_mode in {"working", "gaming", "watching", "social"}
            and 0 <= (now - semantic.received_at).total_seconds()
            <= SOURCE_STALE_SECONDS
        ):
            return semantic.committed_mode, "process:desktop"
        return "idle", "time"

    def _sync_process_fusion(self) -> tuple[Optional[str], bool]:
        """Replace fusion's process lane from accepted semantics only."""
        fusion = getattr(self, "_confidence_fusion", None)
        semantic = self._derived_process_semantic()
        if fusion is None:
            return (semantic.committed_mode if semantic else None, False)
        clear_signal = getattr(fusion, "clear_signal", None)
        if callable(clear_signal):
            clear_signal("process")
        if semantic is None:
            return None, False
        fusion.report_signal(
            "process",
            semantic.committed_mode,
            1.0,
            factors=[
                {"key": "device", "label": "Device", "value": semantic.device,
                 "display": semantic.device, "impact": 1.0},
                {"key": "semantic_mode", "label": "Accepted semantic",
                 "value": semantic.committed_mode,
                 "display": semantic.committed_mode, "impact": 1.0},
            ],
            timestamp=semantic.received_at,
        )
        return semantic.committed_mode, True

    async def _reconcile_retracted_process_authority(
        self,
        *,
        observation: ProcessObservation,
        retracted_semantic: Optional[ProcessSemanticEvidence],
        replacement: Optional[ProcessSemanticEvidence],
        apply_mode,
    ) -> bool:
        """Release ownerless Latitude Watching after accepted media retraction.

        Latitude ``idle`` is not global idle evidence. It only removes that
        device's positive media semantic. If Latitude actually owns the raw
        Watching activity at that moment, authority must then move to another
        fresh accepted process semantic or to the Home + General compatibility
        baseline (raw ``idle``). Protection gates keep actuation authority, but
        the stale underlying process owner is still cleaned up so it cannot
        reappear when the gate later releases.
        """
        if retracted_semantic is None:
            return False
        owner_key = f"process:{observation.device}"
        if (
            observation.device != "latitude"
            or retracted_semantic.committed_mode != "watching"
            or self._mode_source_key != owner_key
            or self._current_mode != "watching"
        ):
            return False

        old_mode = self._current_mode
        now = observation.received_at
        if replacement is None:
            new_mode = "idle"
            new_source = "time"
            new_source_key = "time"
            replacement_at = now
        else:
            new_mode = replacement.committed_mode
            new_source = "process"
            new_source_key = f"process:{replacement.device}"
            existing_report_at = self._last_mode_source_report_at.get(
                new_source_key,
            )
            replacement_at = max(
                replacement.received_at,
                existing_report_at or replacement.received_at,
            )

        # The retracting source no longer owns positive semantic authority.
        # Drop its owner freshness stamp so it cannot keep another process
        # source behind the five-minute source-priority guard.
        self._last_mode_source_report_at.pop(owner_key, None)
        self._current_mode = new_mode
        self._current_game = None
        self._mode_source = new_source
        self._mode_source_key = new_source_key
        self._last_activity = new_mode
        self._last_mode_source_report_at[new_source_key] = replacement_at
        if old_mode != new_mode:
            self._last_activity_change = now
            self._idle_entered_at = now if new_mode == "idle" else None

        protected = bool(
            self._manual_override
            or self.is_dnd_active()
            or self._away_hold
            or self._host_return_hold
            or self._external_off_detected
        )
        if protected:
            logger.info(
                "Latitude Watching authority retracted under protection: "
                "raw %s -> %s owner=%s",
                old_mode, new_mode, new_source_key,
            )
            return True

        logger.info(
            "Latitude Watching authority retracted: %s -> %s owner=%s",
            old_mode, new_mode, new_source_key,
        )
        if old_mode != new_mode:
            transition_revision = self._mode_transition_revision
            await apply_mode(new_mode, force_resend=True)
            await self._dispatch_mode_change_if_current(new_mode, transition_revision)
            if self._event_logger:
                await self._event_logger.log_mode_change(
                    mode=new_mode,
                    previous_mode=old_mode,
                    source="process",
                )
        # Broadcast on a same-mode handoff too so diagnostics/pipeline ownership
        # move from process:latitude to the replacement source immediately.
        await self._broadcast_mode()
        return True

    async def _finalize_process_report(
        self,
        *,
        observation: ProcessObservation,
        disposition: str,
        reason: str,
        agent_factors: Optional[list[dict]],
        retraction_apply=None,
    ) -> dict[str, Any]:
        """Log a decided observation; retract current evidence before any await."""
        included_in_fusion = False
        authority_reconciled = False
        # Acceptance is committed synchronously beside mode selection, before
        # lighting/persistence/listener awaits. Finalization only reports that
        # decision; a late completion must never resurrect or refresh evidence.
        semantic = self._derived_process_semantic()
        semantic_mode = semantic.committed_mode if semantic else None
        if disposition == "accepted":
            included_in_fusion = bool(
                self._confidence_fusion is not None
                and semantic is not None
                and semantic.device == observation.device
                and semantic.revision == observation.revision
            )
        elif disposition == "retracted" and self._process_observation_is_current(observation):
            retracted_semantic = self._last_process_semantic_by_device.pop(
                observation.device, None,
            )
            semantic_mode, included_in_fusion = self._sync_process_fusion()
            authority_reconciled = await self._reconcile_retracted_process_authority(
                observation=observation,
                retracted_semantic=retracted_semantic,
                replacement=self._derived_process_semantic(),
                apply_mode=retraction_apply or self._apply_mode,
            )
        elif disposition == "retracted":
            disposition = "abstaining"
            reason = "superseded_observation"

        result = {
            "reported_mode": observation.observed_mode,
            "observed_source": f"process:{observation.device}",
            "observation_revision": observation.revision,
            "semantic_disposition": disposition,
            "reason": reason,
            "semantic_mode": semantic_mode,
            "authoritative_mode": self.current_mode,
            "included_in_fusion": included_in_fusion,
            "authority_reconciled": authority_reconciled,
        }
        if self._ml_logger is not None:
            await self._ml_logger.log_decision(
                predicted_mode=observation.observed_mode,
                confidence=1.0,
                decision_source="process",
                factors={
                    "engine_priority": MODE_PRIORITY.get(
                        observation.observed_mode, 0,
                    ),
                    "agent_factors": agent_factors or [],
                    **result,
                },
                applied=False,
                broadcast=False,
            )
        return result

    def _physical_context_desk_absence_qualified(self, now: datetime) -> bool:
        """Whether fresh explicit desktop absence has held for 30 seconds."""
        reading = self._physical_context_source_reading("desktop")
        age = self._physical_context_reading_age(reading, now)
        if not (
            reading is not None
            and -2.0 <= age <= PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS
            and reading.face_present is False
        ):
            return False
        presence = self._presence_fusion
        if presence is None:
            return False
        try:
            seconds_since = presence.seconds_since_at_desk()
        except Exception:
            logger.debug(
                "PresenceFusion desk-absence check failed", exc_info=True,
            )
            return False
        return bool(
            seconds_since is not None
            and seconds_since >= PHYSICAL_CONTEXT_DESK_ABSENCE_SECONDS
        )

    def _physical_context_strong_contradiction(self, now: datetime) -> bool:
        """Strong source-qualified proof that desktop intent was abandoned."""
        camera_ready, _ = self._physical_context_camera_ready()
        return bool(
            camera_ready
            and self._physical_context_couch_qualified(now)
            and self._physical_context_desk_absence_qualified(now)
        )

    def _physical_context_process_discount_supported(self, now: datetime) -> bool:
        """Current or lifecycle-debounced couch authority supports discounting."""
        if self._physical_context_strong_contradiction(now):
            return True
        active = bool(
            self._manual_override
            and self._override_source == "physical_context_relax"
        )
        last_qualified = self._physical_context_last_qualifying_at
        if not active or last_qualified is None:
            return False
        authority_age = (now - last_qualified).total_seconds()
        return bool(
            self._physical_context_desk_absence_qualified(now)
            and 0 <= authority_age <= (
                PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS
                + PHYSICAL_CONTEXT_PRESENCE_LOSS_SECONDS
            )
        )

    def _physical_context_process_arbitration(
        self, now: datetime,
    ) -> PhysicalContextProcessArbitration:
        """Resolve fresh process intent against strong physical couch authority."""
        meaningful: list[tuple[float, ProcessObservation]] = []
        for evidence in self._last_process_observation_by_device.values():
            age = (now - evidence.received_at).total_seconds()
            if (
                evidence.committed_mode in {"gaming", "watching", "working"}
                and 0 <= age <= PHYSICAL_CONTEXT_PROCESS_VETO_SECONDS
            ):
                meaningful.append((age, evidence))
        if not meaningful:
            return PhysicalContextProcessArbitration(
                state="none",
                reason="no_fresh_process_intent",
            )

        discount_supported = self._physical_context_process_discount_supported(now)
        vetoes: list[tuple[float, ProcessObservation]] = []
        discounted: list[tuple[float, ProcessObservation]] = []
        for age, evidence in meaningful:
            if (
                evidence.device == "desktop"
                and evidence.committed_mode in {"gaming", "working"}
                and discount_supported
            ):
                discounted.append((age, evidence))
            else:
                vetoes.append((age, evidence))

        if vetoes:
            _, evidence = min(vetoes, key=lambda row: row[0])
            reason = (
                "desktop_process_intent_active"
                if evidence.device == "desktop"
                else "process_intent_active"
            )
            return PhysicalContextProcessArbitration(
                state="veto",
                reason=reason,
                evidence=evidence,
            )

        _, evidence = min(discounted, key=lambda row: row[0])
        return PhysicalContextProcessArbitration(
            state="discounted",
            reason="stale_desktop_process_discounted",
            evidence=evidence,
        )

    def _physical_context_source_reading(self, source: str) -> Any:
        presence = self._presence_fusion
        if presence is None:
            return None
        getter = getattr(presence, "get_source_reading", None)
        if getter is None:
            return None
        return getter(source)

    def _physical_context_camera_ready(self) -> tuple[bool, str]:
        camera = self._camera_service
        if camera is None or not getattr(camera, "enabled", False):
            return False, "latitude_disabled"
        if getattr(camera, "_paused", False):
            return False, "latitude_paused"
        if hasattr(camera, "healthy") and not camera.healthy:
            return False, "latitude_unhealthy"
        if (
            hasattr(camera, "presence_authority_ready")
            and not camera.presence_authority_ready
        ):
            return False, "latitude_presence_authority_unknown"
        if (
            not hasattr(camera, "healthy")
            and hasattr(camera, "_cap")
            and camera._cap is None
        ):
            return False, "latitude_unhealthy"
        if getattr(camera, "last_detection_at", None) is None:
            return False, "latitude_post_start_observation_missing"
        return True, "ready"

    @staticmethod
    def _physical_context_reading_age(reading: Any, now: datetime) -> float:
        if reading is None or getattr(reading, "captured_at", None) is None:
            return float("inf")
        return (now - reading.captured_at).total_seconds()

    def _physical_context_couch_qualified(self, now: datetime) -> bool:
        reading = self._physical_context_source_reading("latitude")
        age = self._physical_context_reading_age(reading, now)
        return bool(
            reading is not None
            and -2.0 <= age <= PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS
            and reading.zone == "couch"
            and reading.face_present is True
        )

    def _physical_context_desktop_conflict(self, now: datetime) -> bool:
        reading = self._physical_context_source_reading("desktop")
        age = self._physical_context_reading_age(reading, now)
        return bool(
            reading is not None
            and -2.0 <= age <= PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS
            and reading.face_present is True
        )

    def _physical_context_cooldown_blocked(self, now: datetime) -> bool:
        if self._user_cleared_override_at is None:
            return False
        elapsed = (now - self._user_cleared_override_at).total_seconds()
        return bool(
            elapsed < USER_CLEAR_AUTO_PUSH_COOLDOWN_SECONDS
            and not self._user_clear_allows_physical_context_relax
        )

    def _log_physical_context_decision(
        self, decision: str, detail: str, trigger: str,
    ) -> None:
        if decision == self._physical_context_last_decision:
            return
        self._physical_context_last_decision = decision
        logger.info(
            "Physical-context relax %s: %s (trigger=%s)",
            decision,
            detail,
            trigger,
        )

    def _refresh_desk_authority_observation(
        self, *, source_invalidated: bool = False, consume_release: bool = False,
    ) -> None:
        """Refresh Desk policy and schedule owner-scoped deadline reconciliation.

        This synchronous refresh does not mutate Activity or replay media. The
        deadline consumer must still validate the accepted handoff owner and
        enter the established composer/mutation gates.
        """
        if self._desk_authority_closed:
            return
        try:
            decision = self._resolve_desk_process_authority(
                self._now(), self._desk_authority_state,
                source_invalidated=source_invalidated,
            )
        except Exception:
            # Failed refresh must not reuse an earlier qualified decision.
            self._desk_authority_decision = None
            self._desk_authority_next_deadline = None
            logger.exception("Desk source observation failed")
            return
        self._desk_authority_decision = decision
        owns_desk = self._desk_activity_owner == (
            self._mode_transition_revision, self._current_mode, self._mode_source_key,
        )
        if not consume_release and decision.disposition == "released" and owns_desk:
            # A preliminary observation may be followed by an await. Keep the
            # due loss state and its existing deadline until the owner reconciler
            # can re-evaluate current sources and protections synchronously.
            return
        # A conflict at the deadline neither proves return nor authorizes a
        # release. Preserve the original loss start for this exact owner, but
        # follow the conflict's fresh evidence deadline to avoid a stale timer.
        if not (
            owns_desk and decision.disposition == "conflict" and decision.state.selection is None
            and self._desk_authority_state.loss_started_at is not None
        ):
            self._desk_authority_state = decision.state
        self._desk_authority_next_deadline = decision.next_deadline
        if self._scheduled_game_lighting():
            # Share the source timer without granting the ordinary Activity
            # handoff authority over a schedule or changing process arbitration.
            self._desk_authority_next_deadline = self._resolve_desk_process_authority(
                self._now(), DeskAuthorityState(), scheduled_desk=True,
                source_invalidated=source_invalidated,
            ).next_deadline
            if source_invalidated and self._scheduled_desk_target is not None:
                self._desk_authority_next_deadline = self._now()

        task = self._desk_authority_expiry_task
        if task is not None and not task.done():
            self._desk_authority_wakeup.set()
        elif self._desk_authority_next_deadline is not None:
            self._desk_authority_wakeup.clear()
            self._desk_authority_expiry_task = asyncio.create_task(
                self._observe_desk_authority_deadlines()
            )

    async def _observe_desk_authority_deadlines(self) -> None:
        """Wait for Desktop-source deadlines independent of fused room labels."""
        task = asyncio.current_task()
        try:
            while not self._desk_authority_closed:
                deadline = self._desk_authority_next_deadline
                if deadline is None:
                    return
                seconds = max(0.0, (deadline - self._now()).total_seconds())
                accent_epoch = self.bedroom_gradient_epoch
                self._desk_authority_wakeup.clear()
                try:
                    await asyncio.wait_for(
                        self._desk_authority_wakeup.wait(), timeout=max(0.001, seconds),
                    )
                except asyncio.TimeoutError:
                    # Re-evaluate only the owner accepted by the Desk handoff;
                    # the deadline itself grants no new Activity authority.
                    await self._reconcile_desk_activity_from_physical_source(**self._accent_filter(accent_epoch))
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Desk source deadline reconciliation failed")
        finally:
            if self._desk_authority_expiry_task is task:
                self._desk_authority_expiry_task = None

    def _camera_mode_owner_is_current(self, mode: str, revision: int) -> bool:
        """A camera observation owner is not a lighting/away actuation lease."""
        return bool(
            revision == self._mode_transition_revision
            and self.current_mode == mode
        )

    def _schedule_camera_owner_refresh(self) -> None:
        """Renew sensing after a synchronous lifecycle edge, without actuation."""
        camera = getattr(self, "_camera_service", None)
        callback = getattr(camera, "on_mode_change", None)
        if callback is None or callback not in self._owner_guard_callbacks:
            return
        mode, revision = self.current_mode, self._mode_transition_revision
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            # No loop means no async open/close can run. Renew only an existing
            # awake handle; never resume a paused/closed service from a snapshot.
            if mode != "sleeping" and not camera._paused and not camera._closed:
                camera._mode_callback_revision += 1
                camera._capture_mode_owner = lambda: self._camera_mode_owner_is_current(mode, revision)
            return
        loop.create_task(self._refresh_camera_owner_if_current(mode, revision))

    async def _refresh_camera_owner_if_current(
        self, mode: str, revision: int,
    ) -> None:
        """Refresh only an actively registered camera owner, never music."""
        camera = getattr(self, "_camera_service", None)
        callback = getattr(camera, "on_mode_change", None)
        if callback is None or callback not in self._on_mode_change_callbacks:
            return
        if not self._camera_mode_owner_is_current(mode, revision):
            return

        def owner_is_current() -> bool:
            return self._camera_mode_owner_is_current(mode, revision)

        # Existing CameraService registrations accept (mode), not a keyword
        # lease. They still need a bounded refresh, including on Sleeping exit.
        # Only opt-in guarded collaborators accept owner_is_current; never
        # pass an unknown keyword or silently skip a registered camera.
        guarded = callback in self._owner_guard_callbacks
        try:
            if mode == "sleeping":
                # Release the handle synchronously in this task. An unguarded
                # camera still gets the revision/raw-mode check above.
                if guarded:
                    await callback(mode, owner_is_current=owner_is_current)
                else:
                    await callback(mode)
            else:
                operation = (
                    callback(mode, owner_is_current=owner_is_current)
                    if guarded else callback(mode)
                )
                await asyncio.wait_for(operation, timeout=15.0)
        except asyncio.TimeoutError:
            logger.warning("Desk handoff camera owner refresh timed out")
        except Exception:
            logger.exception("Desk handoff camera owner refresh failed")

    def _accent_filter(self, epoch) -> dict[str, bool]:
        """Carry only a veto across an await, never a grant for the new fixture."""
        if self.bedroom_gradient_binding is not None and epoch is not self.bedroom_gradient_epoch:
            return {"skip_accent": True}
        return {}

    async def _reconcile_desk_activity_from_physical_source(self, *, skip_accent=False) -> bool:
        """Accept physical Desk, then reconcile expiry only for its surviving owner.

        This is an autonomous Activity handoff, not a new light writer. It
        suppresses music/other semantic callbacks. Only an already-registered
        CameraService callback receives a bounded refresh of capture ownership.
        """
        accent_epoch = None if skip_accent else self.bedroom_gradient_epoch
        # An earlier relax evaluation may have awaited, so refresh evidence and
        # protection gates immediately before the one synchronous owner commit.
        loss = self._desk_authority_state.loss_started_at or self._desk_authority_state.desk_expires_at
        self._refresh_desk_authority_observation(consume_release=True)
        if self._scheduled_game_lighting():
            await self._refresh_scheduled_desk(self._capture_mode_apply(skip_accent=skip_accent))
            return False
        decision = self._desk_authority_decision
        owner = (
            self._mode_transition_revision, self._current_mode, self._mode_source_key,
        )
        owns_handoff = self._desk_activity_owner == owner
        released = decision is not None and decision.disposition == "released"
        if released:
            # Retire the marker even when another owner already superseded it.
            # Captured Desk predicates retain their original marker and epoch.
            restore_path = self._deferred_path_owner is self._desk_activity_owner
            self._deferred_path_owner = None
            self._desk_activity_owner = None
            if not owns_handoff:
                return False
            # A desktop process heartbeat accepted independently during the
            # loss dwell still owns this Activity, even if its key and mode
            # did not change. Retire only the Desk predicate. The detector
            # owns media continuity. Never mint a report or extend its clock.
            accepted = self._last_process_semantic_by_device.get("desktop")
            if (
                self._current_mode in {"working", "gaming", "watching", "social"}
                and self._mode_source == "process" and self._mode_source_key == "process:desktop"
                and accepted is not None and accepted.device == "desktop"
                and accepted.source == "process" and accepted.committed_mode == self._current_mode
                and loss is not None and accepted.received_at >= loss
                and 0 <= (self._now() - accepted.received_at).total_seconds() <= SOURCE_STALE_SECONDS
            ):
                if restore_path:
                    await self._restore_after_navigation(self.current_mode)
                return True
        latitude_handoff = (
            self._current_mode == "watching"
            and self._mode_source_key == "process:latitude"
            and self._mode_source == "process"
        )
        if (
            decision is None or (decision.selection is None and not released)
            or decision.disposition not in {"desk", "loss_dwell", "released"}
            or not (owns_handoff or latitude_handoff and decision.disposition == "desk")
        ):
            return False
        new_mode, new_key = ("idle", "time") if released else decision.selection
        if not released and (new_mode, new_key) == (self._current_mode, self._mode_source_key):
            return False
        if new_mode not in {"idle", "working", "gaming", "watching", "social"}:
            return False
        previous_mode = self.current_mode
        LightingSemanticField.advance_owner_revision(self)
        now = self._now()
        self._current_mode = new_mode
        self._current_game = None
        self._mode_source = "time" if new_key == "time" else "process"
        self._mode_source_key = new_key
        self._last_activity = new_mode
        self._last_activity_change = now
        self._idle_entered_at = now if new_mode == "idle" else None
        self._last_mode_source_report_at[new_key] = now
        # The former Latitude Watching vote was media context, not proof of
        # Couch occupancy. Retain its raw process observation for diagnostics
        # but exclude the old accepted apartment semantic from fusion. A
        # fresh post-dwell report must qualify anew; never replay saved media.
        self._retract_latitude_watching_for_desk()
        self._sync_process_fusion()
        revision = self._mode_transition_revision
        self._desk_activity_owner = None if released else (revision, new_mode, new_key)
        logger.info(
            "Physical Desk Activity selection: %s (%s)",
            new_mode, new_key,
        )
        # Existing mode composer / protected lights / Hue authority remain the
        # only actuator route. The owner token revokes late delegated writes.
        await self._refresh_camera_owner_if_current(new_mode, revision)
        if not self._mode_transition_is_current(new_mode, revision):
            return False
        try:
            if released:
                await self._restore_after_navigation(new_mode, force_resend=True, accent_epoch=accent_epoch)
            else:
                await self._apply_mode(new_mode, force_resend=True, **self._accent_filter(accent_epoch))
        except Exception:
            logger.exception("Physical Desk Activity handoff apply failed")
        if self._mode_transition_is_current(new_mode, revision):
            await self._broadcast_mode()
            # Preserve the predecessor as well as the release. A change of
            # source alone is not a mode transition. Never replay callbacks.
            if (
                self._event_logger and previous_mode != new_mode
                and self._mode_transition_is_current(new_mode, revision)
            ):
                await self._event_logger.log_mode_change(
                    mode=new_mode, previous_mode=previous_mode,
                    source="time" if released else "process", enrich=False,
                    occurred_at=self._forecast_idle_since if released else now.astimezone(timezone.utc),
                )
        return True

    async def notify_presence_observation(self, reading: Any) -> None:
        """Evaluate physical context and maintain fixture-comfort expiry."""
        accent_epoch = self.bedroom_gradient_epoch
        source = getattr(reading, "source", "unknown")
        self._bedroom_gradient.check_position()
        self._refresh_desk_authority_observation()
        await self._evaluate_physical_context_relax(
            trigger=f"presence:{source}",
        )
        # Physical source geometry outranks Latitude media, not manual scenes.
        await self._reconcile_desk_activity_from_physical_source(**self._accent_filter(accent_epoch))
        if accent_epoch is self.bedroom_gradient_epoch:
            await self._bedroom_gradient.on_desk_observation(reading)
        self._refresh_fixture_comfort_expiry_task()

    def _cancel_fixture_comfort_expiry_task(self) -> None:
        task = self._fixture_comfort_expiry_task
        if task is not None and not task.done():
            task.cancel()
        self._fixture_comfort_expiry_task = None

    def notify_presence_source_invalidated(self, source: str) -> None:
        """Reconcile fixture comfort after source-qualified physical authority is revoked."""
        self._bedroom_gradient.check_position()
        # Source-local expiry must run even when another physical zone remains.
        self._refresh_desk_authority_observation(
            source_invalidated=(source == "desktop"),
        )
        self._cancel_fixture_comfort_expiry_task()
        presence = self._presence_fusion
        if presence is None:
            return
        try:
            if presence.latest_zone() is not None:
                return
        except Exception:
            logger.debug(
                "PresenceFusion invalidation recompose check failed",
                exc_info=True,
            )
            return
        self._fixture_comfort_expiry_task = asyncio.create_task(
            self._recompose_after_presence_invalidation(source)
        )

    async def _recompose_after_presence_invalidation(self, source: str) -> None:
        """Re-render steady state once revoked physical evidence is no longer usable."""
        this_task = asyncio.current_task()
        try:
            if not self._enabled or self.is_dnd_active():
                return
            if self._override_source == "physical_context_relax":
                return
            logger.debug(
                "Presence source %s invalidated; re-applying mode=%s",
                source,
                self.current_mode,
            )
            await self.reapply_current_mode(force_resend=True)
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception(
                "Fixture-comfort invalidation recompose failed for source=%s", source
            )
        finally:
            if self._fixture_comfort_expiry_task is this_task:
                self._fixture_comfort_expiry_task = None
                # Another physical source may still have recent Desk evidence
                # even though its instantaneous localization is unknown. Keep
                # the original bounded expiry contract after this recompose.
                self._refresh_fixture_comfort_expiry_task()

    async def close(self) -> None:
        """Cancel bounded auxiliary automation tasks before service shutdown."""
        LightingSemanticField.advance_owner_revision(self)
        self._transition_boundary.authority.close()
        self._desk_authority_closed = True
        tasks = [
            task for task in (
                self._fixture_comfort_expiry_task,
                self._desk_authority_expiry_task,
                *self._bedroom_gradient.close(),
            ) if task is not None and not task.done()
        ]
        self._fixture_comfort_expiry_task = None
        self._desk_authority_expiry_task = None
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def _refresh_fixture_comfort_expiry_task(self) -> None:
        """Arm one recompose when a recent physical Desk lock becomes unknown."""
        presence = self._presence_fusion
        if presence is None:
            self._cancel_fixture_comfort_expiry_task()
            return
        try:
            zone = presence.latest_zone()
            seconds_since = presence.seconds_since_at_desk()
        except Exception:
            logger.debug(
                "PresenceFusion fixture-comfort expiry check failed",
                exc_info=True,
            )
            return

        if zone is not None:
            self._cancel_fixture_comfort_expiry_task()
            return
        if (
            seconds_since is None
            or seconds_since < -2.0
            or seconds_since > FIXTURE_COMFORT_DESK_STICKY_SECONDS
        ):
            return
        task = self._fixture_comfort_expiry_task
        if task is not None and not task.done():
            return
        delay = max(
            0.0,
            FIXTURE_COMFORT_DESK_STICKY_SECONDS - max(0.0, seconds_since),
        )
        self._fixture_comfort_expiry_task = asyncio.create_task(
            self._expire_fixture_comfort_desk_after(delay)
        )

    async def _expire_fixture_comfort_desk_after(self, delay: float) -> None:
        """Release the sticky Desk ceiling once its physical evidence ages out."""
        this_task = asyncio.current_task()
        try:
            if delay > 0:
                await asyncio.sleep(delay)
            presence = self._presence_fusion
            if presence is None:
                return
            while True:
                zone = presence.latest_zone()
                if zone is not None:
                    return
                seconds_since = presence.seconds_since_at_desk()
                if seconds_since is None:
                    break
                remaining = FIXTURE_COMFORT_DESK_STICKY_SECONDS - seconds_since
                if remaining <= 0:
                    break
                await asyncio.sleep(remaining)
            if not self._enabled or self.is_dnd_active():
                return
            if self._override_source == "physical_context_relax":
                return
            logger.debug(
                "Fixture-comfort Desk debounce expired; re-applying mode=%s",
                self.current_mode,
            )
            await self.reapply_current_mode(force_resend=True)
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("Fixture-comfort expiry recompose failed")
        finally:
            if self._fixture_comfort_expiry_task is this_task:
                self._fixture_comfort_expiry_task = None

    async def _evaluate_physical_context_relax(
        self,
        *,
        now: Optional[datetime] = None,
        trigger: str,
    ) -> None:
        """Own entry, preemption, and loss debounce for couch-driven relax."""
        now = now or datetime.now(tz=TZ)
        active = bool(
            self._manual_override
            and self._override_source == "physical_context_relax"
        )
        camera_ready, camera_reason = self._physical_context_camera_ready()
        couch_qualified = camera_ready and self._physical_context_couch_qualified(now)
        desktop_conflict = self._physical_context_desktop_conflict(now)
        process_arbitration = self._physical_context_process_arbitration(now)
        process_evidence = process_arbitration.evidence

        if couch_qualified:
            reading = self._physical_context_source_reading("latitude")
            self._physical_context_last_qualifying_at = reading.captured_at
            self._physical_context_presence_lost_at = None

        if active:
            if self.is_dnd_active():
                self._log_physical_context_decision(
                    "blocked_dnd", "active override held by existing DND semantics", trigger,
                )
                return
            if self._external_off_detected or self._away_hold:
                self._log_physical_context_decision(
                    "released_away", "away/external-off became active", trigger,
                )
                await self.clear_override(source="physical_context_relax")
                return
            # A real semantic process intent can preempt couch Relax immediately.
            # Keep this ahead of the physical-conflict hysteresis below so a
            # genuine desk return to Working/Gaming/Watching does not wait for
            # the couch-loss timer.
            if process_arbitration.state == "veto" and process_evidence is not None:
                age = (now - process_evidence.received_at).total_seconds()
                self._log_physical_context_decision(
                    "preempted_process",
                    f"{process_evidence.device} "
                    f"{process_evidence.committed_mode} age={age:.1f}s",
                    trigger,
                )
                await self.clear_override(source="physical_context_relax")
                return

            # PresenceFusion's desktop face signal is intentionally raw and can
            # flicker on a single frame.  When the Latitude still has fresh,
            # committed couch authority, contradictory desktop-only evidence is
            # not enough to tear down the incumbent Relax state.  Holding here
            # prevents Relax -> idle -> Relax repaint loops while preserving
            # immediate semantic-process preemption above.
            if couch_qualified:
                return

            if desktop_conflict:
                self._log_physical_context_decision(
                    "released_desktop_conflict",
                    "fresh desktop face restored desk authority after couch loss",
                    trigger,
                )
                await self.clear_override(source="physical_context_relax")
                return
            if not camera_ready:
                self._physical_context_presence_lost_at = None
                self._log_physical_context_decision(
                    "held_camera_unknown",
                    f"{camera_reason}; waiting for authoritative physical evidence",
                    trigger,
                )
                return
            lost_at = self._physical_context_presence_lost_at
            if lost_at is None:
                reading = self._physical_context_source_reading("latitude")
                reading_age = self._physical_context_reading_age(reading, now)
                if (
                    reading is not None
                    and -2.0
                    <= reading_age
                    <= PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS
                ):
                    lost_at = reading.captured_at
                else:
                    lost_at = now
                self._physical_context_presence_lost_at = lost_at
            loss_age = (now - lost_at).total_seconds()
            if loss_age >= PHYSICAL_CONTEXT_PRESENCE_LOSS_SECONDS:
                self._log_physical_context_decision(
                    "released_presence_loss",
                    f"{camera_reason}; loss={loss_age:.1f}s",
                    trigger,
                )
                await self.clear_override(source="physical_context_relax")
            return

        if not self._enabled:
            return
        if self._manual_override:
            self._log_physical_context_decision(
                "blocked_manual", f"override={self._override_source}", trigger,
            )
            return
        if self._external_off_detected or self._away_hold:
            self._log_physical_context_decision(
                "blocked_away", "away/external-off active", trigger,
            )
            return
        if self.is_dnd_active():
            self._log_physical_context_decision("blocked_dnd", "DND active", trigger)
            return
        entry_mode_eligible = bool(
            self._current_mode == "idle"
            or (
                self._current_mode in {"gaming", "working"}
                and process_arbitration.state == "discounted"
            )
        )
        if not entry_mode_eligible or not camera_ready or not couch_qualified:
            return
        if desktop_conflict:
            self._log_physical_context_decision(
                "blocked_desktop_conflict", "simultaneous fresh couch and desk", trigger,
            )
            return
        if process_arbitration.state == "veto" and process_evidence is not None:
            age = (now - process_evidence.received_at).total_seconds()
            self._log_physical_context_decision(
                "blocked_process",
                f"{process_evidence.device} "
                f"{process_evidence.committed_mode} age={age:.1f}s",
                trigger,
            )
            return
        if self._physical_context_cooldown_blocked(now):
            self._log_physical_context_decision(
                "blocked_cooldown", "non-sleeping user clear cooldown", trigger,
            )
            return

        await self.set_manual_override("relax", source="physical_context_relax")
        if self._manual_override and self._override_source == "physical_context_relax":
            self._log_physical_context_decision(
                "entered", "fresh committed Latitude couch face", trigger,
            )

    def _attach_presence_attribution(
        self,
        factors: dict,
        zone: Optional[str] = None,
        posture: Optional[str] = None,
    ) -> None:
        """Stamp ``zone_source`` / ``posture_source`` onto a factors dict.

        Reads ``PresenceFusion.get_sources()`` and records the first source
        whose fresh reading carries the matching ``zone`` / ``posture``
        value. Tagging makes ml_decisions audit-friendly: the
        ``fusion-lane-auditor`` can confirm both presence sources are
        contributing to actual decisions (not just heartbeating into the
        camera lane). Mutates ``factors`` in place; silently no-ops when
        PresenceFusion isn't wired or anything raises (rule fires must
        never abort on telemetry — they already burned their refractory
        stamp by the time this runs).
        """
        presence_fusion = getattr(self, "_presence_fusion", None)
        if presence_fusion is None:
            return
        try:
            sources = presence_fusion.get_sources()
            if zone is not None:
                factors["zone_source"] = next(
                    (
                        s for s, st in sources.items()
                        if st.get("zone") == zone and st.get("fresh")
                    ),
                    None,
                )
            if posture is not None:
                factors["posture_source"] = next(
                    (
                        s for s, st in sources.items()
                        if st.get("posture") == posture and st.get("fresh")
                    ),
                    None,
                )
        except Exception:
            return

    def _is_likely_still_asleep(self, now: datetime) -> bool:
        """True while the user appears to be asleep in bed.

        Stamped by `_evaluate_watching_sleep_guard` on every tick that
        observes a confident bed+reclined lock during watching mode.
        Released by any attendance signal that the user is up (camera
        sees them at the desk, or the PC agent says they're working) or
        the 12h failsafe.

        Consumed by `_apply_time_based` (morning_ramp suppression) and
        `_apply_mode` (watching late_night→day suppression). Catches the
        2026-05-15 wake-up: watching held all night, the dark-room guard
        fix should have fired sleeping but defense-in-depth wants the
        ramp itself to know "the user might still be asleep" too.
        """
        if self._last_bed_reclined_during_watching_at is None:
            return False
        age = (
            now - self._last_bed_reclined_during_watching_at
        ).total_seconds()
        if age > ASLEEP_STAMP_FAILSAFE_HOURS * 3600:
            return False
        # Any attendance signal releases the gate. Both helpers already
        # used as autonomous-push vetoes — same semantics here.
        if self.is_recently_at_desk():
            return False
        if self.is_recent_process_working():
            return False
        return True

    def _current_zone_posture(self) -> tuple[Optional[str], Optional[str]]:
        """Resolve a single observation. Raw fallback never supplies posture."""
        presence = self._presence_fusion
        if presence is not None:
            try:
                from backend.services.presence_fusion import PresenceFusion

                paired = getattr(type(presence), "latest_zone_posture", None)
                if callable(paired):
                    return paired(presence)
                if isinstance(presence, PresenceFusion):
                    # Existing aggregate evaluates both values under one
                    # source gate and one clock. Retain only this pair.
                    snapshot = presence.get_status()
                    return snapshot["zone"], snapshot["posture"]
                # Older providers do not establish a same-observation pair.
                return presence.latest_zone(), None
            except Exception:
                return None, None
        # Retain the historical Desk attendance veto when fusion is not
        # wired. No direct camera reading can supply Bed or posture.
        zone = self._fresh_camera_attr(self._camera_service, "zone", "zone_committed_at")
        return (zone if zone in ("desk", "couch") else None), None


    def _glass_ceiling_zone(self, mode: str) -> Optional[str]:
        """Only for L5 brightness. Never confer physical or screen authority."""
        if mode in ("gaming", "working"):
            retain = getattr(self._presence_fusion, "retain_desk_glass_cap", None)
            limit = retain() if callable(retain) else None
            if isinstance(limit, bool):
                # A confirmed move also supersedes the old 30-second Desk grace.
                if limit:
                    return "desk"
                # Never remove a ceiling on a currently localized Desk.
                return self._current_zone_posture()[0]
        return self._fixture_comfort_zone()

    def _fixture_comfort_zone(self) -> Optional[str]:
        """Physical zone for fixture ceilings, resilient to brief Desk dropouts.

        Current fused physical localization always wins. Only when that zone is
        unknown may the recent physical Desk high-water mark hold the Desk
        ceiling for a short debounce window. Process/software activity never
        creates room authority here.
        """
        zone, _ = self._current_zone_posture()
        if zone is not None:
            return zone
        presence = self._presence_fusion
        if presence is None:
            return None
        try:
            seconds_since = presence.seconds_since_at_desk()
        except Exception:
            logger.debug(
                "PresenceFusion fixture-comfort desk recency failed",
                exc_info=True,
            )
            return None
        if (
            seconds_since is not None
            and -2.0 <= seconds_since <= FIXTURE_COMFORT_DESK_STICKY_SECONDS
        ):
            return "desk"
        return None


    def _apply_zone_overlay(
        self, state: dict[str, Any], mode: str, period: str, *, now=None,
    ) -> dict[str, Any]:
        """Zone/posture overlay (shim → calculator).

        Resolves fresh zone + posture off the camera service (with the
        freshness gate handled by ``_fresh_camera_attr``), then hands
        primitives to the pure calculator function.
        """
        zone, posture = self._current_zone_posture()
        l1_night = (
            getattr(self, "_bed_reclined_l1_night", None)
            or BED_RECLINED_L1_NIGHT_DEFAULT
        )
        # A fused Desk zone may remain sticky for up to five minutes.  The new
        # night/late-night L2 increment requires the short-lived physical
        # validator captured by _apply_mode, which is checked again at dispatch.
        # Without it (including manual Activity), retain the earlier 70/50 lift.
        physical = mode_physical_validator.get()
        allow_increased_desk_fill = bool(
            mode == "watching" and period in {"evening", "night", "late_night"}
            and (not self._manual_override or self._scheduled_game_lighting())
            and physical is not None and physical()
        )
        return _calc_apply_zone_overlay(
            state, mode, period, zone, posture, l1_night,
            desk_diffuse_fill=allow_increased_desk_fill,
            desk_fill_floor=(self._desk_floor_for_period(period, now or self._now(), mode=mode)
                             if allow_increased_desk_fill else None),
        )

    def set_bed_reclined_l1_night(self, value: int) -> None:
        """Runtime override for the L1 night brightness when watching reclined.

        Preserve the historical value. Desktop Bed has no reclined label,
        so the current location-only path cannot apply this setting.
        """
        self._bed_reclined_l1_night = max(1, min(100, int(value)))

    def register_on_mode_change(self, callback, *, with_owner_guard: bool = False) -> None:
        """
        Register a callback to be invoked when the active mode changes.

        Args:
            callback: Async callable accepting a single mode string argument.
            with_owner_guard: Opt in to an owner_is_current keyword predicate
                bound to the initiating committed revision and effective mode.
        """
        self._on_mode_change_callbacks.append(callback)
        if with_owner_guard:
            self._owner_guard_callbacks.add(callback)

    def deregister_on_mode_change(self, callback) -> None:
        """Remove a previously-registered mode-change callback.

        Used when a subscriber is being replaced (e.g. CameraService
        respawn) so we don't accumulate dead references that would still
        get invoked on each mode change. No-op for callbacks that were
        never registered — keeps callers from raising during partial
        teardown.
        """
        try:
            self._on_mode_change_callbacks.remove(callback)
        except ValueError:
            pass
        self._owner_guard_callbacks.discard(callback)

    async def notify_camera_commit(self) -> None:
        """Re-apply lighting after a source-qualified zone/posture commit.

        Called by the Latitude ``camera_service.poll_loop`` and by the
        off-host camera observation route when fused desktop context actually
        transitions.  Both paths use the same final physical-context boundary.

        The Latitude path calls this on actual transitions
        (zone or posture committing to a new non-None value), not on
        steady-state refreshes. Forces a fresh light apply with
        ``force_resend=True`` so the overlay's now-fresh zone/posture
        values flow into ``apply_zone_overlay`` and the dedup cache
        doesn't suppress the new computed state.

        Why this exists: ``_apply_mode`` only runs on mode transitions,
        and the 60s periodic re-apply in ``run_loop`` skips entirely
        when ``_manual_override`` is active. So a zone/posture commit
        that happens AFTER lights have settled (common post-restart,
        when hysteresis takes 60-120s to re-commit) would otherwise
        leave lights at the no-overlay baseline until the next mode
        change.
        """
        mode = self.current_mode
        if not mode or not self._enabled or self.is_dnd_active():
            return
        # The observation edge already applied the physical-context entry.
        # Avoid a second force-resend of the same relax palette.
        if self._override_source == "physical_context_relax":
            return
        logger.debug(
            "Camera commit → re-apply mode=%s with overlay-aware overlay",
            mode,
        )
        # The user may own the Activity. This particular refresh still
        # originates at the camera and cannot outlive its physical context.
        # The enclosing observation pins the enrollment before its first
        # await. Only a qualified desktop context can add a camera lift.
        options = {} if self._bedroom_gradient._desktop_desk(mode) else self._accent_filter(None)
        if mode == "watching" and self._manual_override:
            await self._apply_mode(mode, force_resend=True, watching_refresh=True, **options)
        else:
            await self._apply_mode(mode, force_resend=True, **options)

        if mode == "gaming" and self.current_mode == mode:
            for owner in self._active_external_light_owners():
                if getattr(owner, "owner_name", None) != "league_champion":
                    continue
                reconcile = getattr(owner, "reconcile_desk_ceiling", None)
                if callable(reconcile):
                    await reconcile()

    def _mode_transition_is_current(self, mode: str, revision: int) -> bool:
        """Check a committed owner epoch, including same-mode owner ABA."""
        return bool(
            revision == self._mode_transition_revision
            and self.current_mode == mode
            and not self._away_hold
            and not self._host_return_hold
            and not self._external_off_detected
        )

    def _retire_departed_league(self, previous_mode: str) -> None:
        # A second override can supersede this one during persistence and
        # skip both callbacks. Retire the outgoing receipts before yielding.
        if previous_mode != "gaming" or self.current_mode == "gaming":
            return
        for owner in self._external_light_owners:
            if getattr(owner, "owner_name", None) == "league_champion":
                released = owner.active_lights()
                owner.invalidate_ownership("mode_exit")
                for light_id in released:
                    self._last_applied_per_light.pop(light_id, None)

    async def _log_accepted_mode_change(
        self, mode: str, previous_mode: str, source: str, revision: int, accepted_at: datetime,
    ) -> None:
        if not self._event_logger:
            return
        # A newer owner can finish first. Keep the old edge only if history
        # hasn't advanced, and never attach the new owner's sensor readings.
        # Current changes retain normal insertion order for equal timestamps.
        history = {}
        if revision != self._mode_transition_revision or self.current_mode != mode:
            history = {"occurred_at": accepted_at.astimezone(timezone.utc), "enrich": False}
        await self._event_logger.log_mode_change(
            mode=mode, previous_mode=previous_mode, source=source, **history,
        )

    async def _dispatch_mode_change_if_current(self, mode: str, revision: int) -> None:
        # This fences dispatch only. Listeners with internal waits still need
        # consumer-side checks before effects; it is not a final-write lease.
        await self._refresh_camera_owner_if_current(mode, revision)
        if self._mode_transition_is_current(mode, revision):
            await self._fire_mode_change_callbacks(mode, revision=revision)

    async def _fire_mode_change_callbacks(self, mode: str, *, revision: Optional[int] = None) -> None:
        """Invoke all registered mode-change callbacks with timeout protection."""
        # 15s budget per callback. CameraService.start() reopens V4L2 on
        # resume-from-sleeping, which can take 5-8s under contention; the
        # earlier 8s ceiling clipped legitimate restarts and orphaned the
        # camera silent.
        if revision is None:
            revision = self._mode_transition_revision

        def owner_is_current(expected_mode: str = mode, expected_revision: int = revision) -> bool:
            # Defaults freeze the originating snapshot before any child task/await.
            return self._mode_transition_is_current(expected_mode, expected_revision)

        def camera_owner_is_current(expected_mode: str = mode, expected_revision: int = revision) -> bool:
            # The read-only camera stays eligible during Away/off suppression;
            # semantic/music/light callbacks retain their stricter lease.
            return self._camera_mode_owner_is_current(expected_mode, expected_revision)

        async def invoke_if_current(callback):
            # wait_for schedules a child task. Recheck at its actual start as
            # well as between callbacks, without holding the lighting lock.
            if self._mode_transition_is_current(mode, revision):
                if callback in self._owner_guard_callbacks:
                    camera_callback = getattr(
                        getattr(self, "_camera_service", None), "on_mode_change", None,
                    )
                    lease = (camera_owner_is_current if callback == camera_callback
                             else owner_is_current)
                    await callback(mode, owner_is_current=lease)
                else:
                    await callback(mode)

        for callback in tuple(self._on_mode_change_callbacks):
            if callback == getattr(getattr(self, "_camera_service", None), "on_mode_change", None):
                continue
            if not self._mode_transition_is_current(mode, revision):
                return
            try:
                await asyncio.wait_for(invoke_if_current(callback), timeout=15.0)
            except asyncio.TimeoutError:
                logger.warning(
                    "Mode change callback %s timed out after 15s for mode '%s'",
                    getattr(callback, "__qualname__", callback),
                    mode,
                )
            except Exception as e:
                logger.error(f"Mode change callback error: {e}", exc_info=True)

    # ------------------------------------------------------------------
    # Activity reporting
    # ------------------------------------------------------------------

    async def report_activity(
        self,
        mode: str,
        source: str,
        factors: Optional[list[dict]] = None,
        detected_at: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        Process an activity report from the PC agent, ambient monitor, or camera.

        Args:
            mode: Detected mode (gaming, watching, working, social, idle).
            source: Detection source ("process", "ambient", "audio_ml", or "camera").
            factors: Optional sub-factor list surfaced to the analytics
                constellation (foreground app / idle bucket / YAMNet classes /
                etc). Process factors remain attached to the raw observation;
                only accepted process semantics are eligible for fusion.
            detected_at: Optional client observation timestamp. Sleeping wake
                authority uses only fresh, plausibly synchronized values.
        """
        apply_mode = self._capture_mode_apply()
        source_key = _activity_source_key(source, factors)
        report_now = self._now()
        observation: Optional[ProcessObservation] = None
        if source == "process":
            observation = self._record_process_observation(
                mode, factors, report_now, detected_at=detected_at,
            )

        audio = source in {"ambient", "audio_ml"}
        fusion_receipt = {"included_in_fusion": False}
        if audio:
            fusion_receipt.update(fusion_submitted=False, fusion_eligible_at_submission=False)

        # Raw process diagnostics intentionally remain observable while
        # automation is disabled.  They abstain before physical arbitration,
        # accepted semantics, fusion, authority, or ActivityEvent handling.
        if not self._enabled:
            if observation is not None:
                return await self._finalize_process_report(
                    observation=observation,
                    disposition="abstaining",
                    reason="automation_disabled",
                    agent_factors=factors,
                )
            return {
                "reported_mode": mode,
                "semantic_disposition": "abstaining",
                "reason": "automation_disabled",
                "semantic_mode": None,
                "authoritative_mode": self.current_mode,
                **fusion_receipt,
            }

        if observation is not None:
            await self._evaluate_physical_context_relax(
                now=report_now, trigger="process_report",
            )
            # Re-read camera source qualification after the awaited relax
            # evaluation. A fresh Desk source revokes remote playback's
            # apartment ownership, but the raw media observation remains.
            self._refresh_desk_authority_observation()
            if not self._process_observation_is_current(observation):
                return await self._finalize_process_report(
                    observation=observation, disposition="abstaining",
                    reason="superseded_observation", agent_factors=factors,
                )

        # Non-process sources own their own lanes. Process takes the separate
        # accepted-semantic path below; raw device reports never vote directly.
        fusion = getattr(self, "_confidence_fusion", None)
        if fusion:
            if audio:
                stored = fusion.report_signal(
                    "audio_ml", mode, 0.7 if source == "ambient" else 0.8, factors=factors,
                ) is True
                fusion_receipt.update(
                    fusion_submitted=True,
                    included_in_fusion=stored,
                    fusion_eligible_at_submission=stored and fusion.signal_eligible("audio_ml"),
                )
            elif source != "process":
                fusion.report_signal(source, mode, 0.8, factors=factors)

        # Latitude's idle heartbeat is a media-intent retraction. It removes
        # that device's accepted semantic but is never global idle evidence.
        if source == "process" and observation is not None and (
            observation.device == "latitude" and mode == "idle"
        ):
            return await self._finalize_process_report(
                observation=observation,
                disposition="retracted",
                reason="latitude_media_intent_retracted",
                agent_factors=factors,
                retraction_apply=apply_mode,
            )

        # Continuous Latitude playback is truthful media/process evidence,
        # not a new physical Couch claim. While an independently strong fresh
        # Desktop Desk source owns the area (including brief loss dwell), it
        # cannot keep re-selecting projector-oriented apartment Watching.
        desk_decision = self._desk_authority_decision
        if (
            observation is not None and observation.device == "latitude"
            and source == "process" and mode == "watching"
            and desk_decision is not None
            and desk_decision.disposition in {"desk", "loss_dwell"}
            and desk_decision.selection is not None
        ):
            return await self._finalize_process_report(
                observation=observation, disposition="rejected",
                reason="physical_desk_remote_media",
                agent_factors=factors,
            )

        # DND blocks autonomous mode changes after fusion has logged its
        # signal — fusion weights still tune normally so the lane stays
        # warm for when DND clears. report_activity has no user-source
        # path (PC agent / ambient / camera only), so this exits early
        # without a source check.
        if self.is_dnd_active():
            logger.debug("DND active — ignoring %s report (mode=%s)", source, mode)
            if observation is not None:
                return await self._finalize_process_report(
                    observation=observation,
                    disposition="rejected",
                    reason="dnd_active",
                    agent_factors=factors,
                )
            return {
                "reported_mode": mode, "semantic_disposition": "rejected",
                "reason": "dnd_active", "semantic_mode": None,
                "authoritative_mode": self.current_mode,
                **fusion_receipt,
            }

        wake_previous_mode: Optional[str] = None
        sleeping_started_at = (
            self._override_time
            if self._manual_override and self._override_mode == "sleeping"
            else self._last_activity_change
        )
        interactive_sleep_wake = bool(
            self.current_mode == "sleeping"
            and not self._manual_sleep_held()
            and not self._away_hold
            and not self._host_return_hold
            and self._qualifies_interactive_sleep_wake(
                observation, sleeping_started_at=sleeping_started_at,
            )
        )
        if interactive_sleep_wake:
            wake_previous_mode = "sleeping"
            # Only automatically entered Sleep may yield to desk input.
            # Keep independent per-light ownership on this sensor wake.
            if self._manual_override and self._override_mode == "sleeping":
                self._manual_override = False
                self._override_mode = None
                self._override_source = None
                self._override_time = None
                self._override_expiry_deferred = False
            self._home_awake_confirmed = True
            if self._sleep_fade_task and not self._sleep_fade_task.done():
                self._sleep_fade_task.cancel()
                self._sleep_fade_task = None
            logger.info(
                "Sleeping wake accepted from fresh interactive Desktop %s", mode,
            )

        # Priority guard — a lower-priority mode can't displace a higher-priority
        # current mode unless the report comes from the source that owns it
        # (sources can always update themselves) or the owning source has gone
        # stale. Enforces MODE_PRIORITY universally so every signal is subject
        # to the same rule.
        now = report_now
        current_priority = MODE_PRIORITY.get(self._current_mode, 0)
        new_priority = MODE_PRIORITY.get(mode, 0)
        if (
            not interactive_sleep_wake
            and new_priority < current_priority
            and source_key != self._mode_source_key
            and not (
                observation is not None
                and observation.device == "desktop"
                and mode in {"working", "gaming", "watching", "social"}
                and self._current_mode == "watching"
                and self._mode_source_key == "process:latitude"
                and self._desk_authority_decision is not None
                and self._desk_authority_decision.disposition == "desk"
                and not self._manual_override
            )
        ):
            last_report = self._last_mode_source_report_at.get(
                self._mode_source_key,
                self._last_mode_source_report_at.get(self._mode_source),
            )
            if last_report is not None:
                age = (now - last_report).total_seconds()
                if age < SOURCE_STALE_SECONDS:
                    logger.debug(
                        "Priority guard: ignored %s %s (p=%d) — %s %s (p=%d) "
                        "still fresh (age %.0fs)",
                        source, mode, new_priority,
                        self._mode_source, self._current_mode,
                        current_priority, age,
                    )
                    # Still update liveness for the reporting source so a fresh
                    # source doesn't age out while being guarded against.
                    self._last_mode_source_report_at[source_key] = now
                    self._last_mode_source_report_at[source] = now
                    if observation is not None:
                        return await self._finalize_process_report(
                            observation=observation,
                            disposition="rejected",
                            reason="source_priority",
                            agent_factors=factors,
                        )
                    return {
                        "reported_mode": mode,
                        "semantic_disposition": "rejected",
                        "reason": "source_priority",
                        "semantic_mode": None,
                        "authoritative_mode": self.current_mode,
                        **fusion_receipt,
                    }

        # Sleeping floor — sleeping carries MODE_PRIORITY=0 (the global floor),
        # so the priority guard above can never protect it: `new_priority < 0`
        # is never true, and any idle sensor report (audio_ml/camera, p=1) walks
        # straight through and breaks sleep. A *manual* sleeping override is
        # protected downstream (the AUTONOMOUS_PUSH_SOURCES displacement gate +
        # the manual-override early-return), but once that override lapses and
        # sleeping survives only as a *detected* `_current_mode` — re-asserted by
        # the PC sleep-watcher via source=process — nothing guarded it. This bit
        # twice on 2026-06-03: audio_ml `idle` displaced a non-override sleeping
        # at 08:20 and again at 12:28 UTC (flag b064a0). The 2026-09-05
        # hardening makes wake authority source-qualified: only Desktop
        # Working/Gaming/Watching paired with <15s real input may wake
        # automatically. Latitude playback, missing/stale input evidence,
        # idle/sleeping reports, and non-process sources abstain. Explicit
        # user actions use the set/clear-override paths. Deliberately NOT
        # subject to SOURCE_STALE_SECONDS — sleep must persist even if the owning process
        # source goes quiet (e.g. the PC itself suspends).
        if (
            self._current_mode == "sleeping"
            and not self._manual_override
            and not interactive_sleep_wake
        ):
            logger.debug(
                "Sleeping floor: ignored %s %s (p=%d) — non-override sleeping "
                "only wakes on qualified interactive Desktop activity",
                source, mode, new_priority,
            )
            self._last_mode_source_report_at[source_key] = now
            self._last_mode_source_report_at[source] = now
            if observation is not None:
                return await self._finalize_process_report(
                    observation=observation,
                    disposition="rejected",
                    reason="sleeping_floor",
                    agent_factors=factors,
                )
            return {
                "reported_mode": mode, "semantic_disposition": "rejected",
                "reason": "sleeping_floor", "semantic_mode": None,
                "authoritative_mode": self.current_mode,
                **fusion_receipt,
            }

        # Record this source's last-seen time regardless of whether the report
        # caused a mode change. Source freshness tracks liveness, not edges.
        self._last_mode_source_report_at[source_key] = now
        self._last_mode_source_report_at[source] = now

        # Explicit Sleeping → Auto establishes Home as human authority. A PC
        # sleep-watcher report is device lifecycle evidence, not proof that the
        # human went back to sleep, so it cannot reclaim Sleeping while that
        # awake-home latch is active. A later explicit/trusted Sleeping override
        # clears the latch in set_manual_override().
        if (
            self._home_awake_confirmed
            and source == "process"
            and mode == "sleeping"
        ):
            logger.debug(
                "Confirmed Home: ignored process sleeping report after "
                "explicit wake"
            )
            if observation is not None:
                return await self._finalize_process_report(
                    observation=observation,
                    disposition="rejected",
                    reason="home_awake_confirmed",
                    agent_factors=factors,
                )
            return {
                "reported_mode": mode, "semantic_disposition": "rejected",
                "reason": "home_awake_confirmed", "semantic_mode": None,
                "authoritative_mode": self.current_mode,
                **fusion_receipt,
            }

        # Fresh desk presence is stronger evidence than a passive idle detector
        # for active desk work. Windows input can sit idle while Anthony is
        # visibly at the desk reading or thinking. Watching already has process-
        # detector hysteresis, so a committed idle report must release it even
        # while desk presence remains fresh. Physical location alone is not
        # media intent. Gaming likewise releases when its process lane goes idle.
        if (
            mode == "idle"
            and self._current_mode == "working"
            and self.is_recently_at_desk()
        ):
            logger.info(
                "Desk-presence veto: ignored %s idle while %s is at desk",
                source,
                self._current_mode,
            )
            if observation is not None:
                return await self._finalize_process_report(
                    observation=observation,
                    disposition="rejected",
                    reason="recent_desk_presence",
                    agent_factors=factors,
                )
            return {
                "reported_mode": mode, "semantic_disposition": "rejected",
                "reason": "recent_desk_presence", "semantic_mode": None,
                "authoritative_mode": self.current_mode,
                **fusion_receipt,
            }

        # Stamp process-working liveness for the late-night rescue veto.
        # Updated on every confirming report, not just on mode edges, so a
        # steady stream of process-working heartbeats keeps the veto alive
        # even when the engine has demoted current_mode to idle.
        if source == "process" and mode == "working":
            self._last_process_working_at = now

        old_mode = wake_previous_mode or self._current_mode
        old_source_key = self._mode_source_key
        old_game = self._current_game

        # Semantic acceptance and owner selection are one non-awaiting commit.
        # This preserves the original report timestamp even when output stalls.
        desktop_desk_acceptance = bool(
            observation is not None and observation.device == "desktop"
            and mode in {"working", "gaming", "watching", "social"}
            and self._desk_authority_decision is not None
            and self._desk_authority_decision.disposition == "desk"
        )
        if observation is not None:
            self._record_process_semantic(observation)
            if desktop_desk_acceptance:
                self._retract_latitude_watching_for_desk()
            self._sync_process_fusion()

        # Accept the new detected mode (tracks what the PC is actually doing)
        self._current_mode = mode
        self._retire_departed_league(old_mode)
        # Track the active game (drives GAME_LIGHT_PROFILES). Only meaningful in
        # gaming mode; any other mode clears it so a stale profile can't linger.
        # Set in lockstep with _current_mode so the next _apply_mode resolves the
        # right palette on the same report that first carries the `game` factor.
        self._current_game = _extract_game_factor(factors) if mode == "gaming" else None
        if mode != "gaming":
            self._current_gaming_resolution = None
            self._last_gaming_target = None
            self._gaming_handoff_retry_baseline.clear()
            self._gaming_scene_override = None
        self._mode_source = source
        self._mode_source_key = source_key
        self._last_activity = mode
        if (
            old_mode != mode or old_source_key != source_key
            or old_game != self._current_game
        ):
            self._last_activity_change = now

        # Track continuous-idle dwell for the ambient_relax setter. Stamp on
        # entry only — re-stamping every confirming idle report would defeat
        # the dwell. A presence blip to any non-idle mode clears the stamp so
        # the timer restarts on the next idle entry.
        if mode == "idle" and old_mode != "idle":
            self._idle_entered_at = now
        elif mode != "idle":
            self._idle_entered_at = None

        transition_revision = self._mode_transition_revision
        accepted_at = datetime.now(timezone.utc)
        if desktop_desk_acceptance:
            self._desk_activity_owner = (transition_revision, mode, source_key)
            # The accepted semantic adds its own expiry, independently of the
            # physical source clock and fixture-comfort timer.
            self._refresh_desk_authority_observation()

        # Priority-bypass for autonomous overrides: when an autonomous setter
        # (fusion_auto_apply, late_night_rescue, behavioral_predictor, …)
        # locked a low-priority mode and an organic detector now reports a
        # higher-priority one, let the new signal displace the override
        # instead of being silently consumed. Bug surfaced 2026-05-12: a
        # fusion_auto_apply idle@1 lock swallowed 7 organic gaming@5 /
        # working@2 / watching@3 reports across 116min until the user manually
        # tapped "Auto". User-set overrides (manual / api:* / guest / alexa:* /
        # rule_suggestion_accept:*) are NEVER auto-displaced — explicit user
        # intent always wins.
        #
        # 2026-05-16: added RESCUE_OVERRIDE_SOURCES floor. Rescue sources
        # (late_night_rescue, zone_posture_rule, watching_sleep_guard) push
        # manual-only modes (relax/sleeping) whose default priority is 0;
        # without a floor, an `idle` sensor report (p=1) silently undoes the
        # rescue. Floor at idle prevents that while still allowing real
        # activity signals (working+) to displace. Worked example: rescue
        # sets relax (p=0) → effective p=1 → ambient idle (p=1) cannot
        # displace (`1 > 1` False); foreground gaming (p=5) still does.
        override_priority = MODE_PRIORITY.get(self._override_mode, 0)
        if self._override_source in RESCUE_OVERRIDE_SOURCES:
            override_priority = max(override_priority, MODE_PRIORITY["idle"])
        process_arbitration = self._physical_context_process_arbitration(now)
        displaced_mode = None

        if (
            self._manual_override
            and self._override_source in AUTONOMOUS_PUSH_SOURCES
            and new_priority > override_priority
            and (
                self._override_source != "physical_context_relax"
                or (
                    source == "process"
                    and process_arbitration.state == "veto"
                )
            )
        ):
            if self._override_source == "physical_context_relax":
                process_evidence = process_arbitration.evidence
                self._log_physical_context_decision(
                    "preempted_process",
                    (
                        f"{process_evidence.device} "
                        f"{process_evidence.committed_mode} age=0.0s"
                        if process_evidence is not None
                        else f"{source_key} {mode} age=0.0s"
                    ),
                    "activity_report",
                )
            logger.info(
                "Autonomous override displaced by priority: %s (p=%d, "
                "source=%s) → %s (p=%d, source=%s)",
                self._override_mode,
                override_priority,
                self._override_source,
                mode, new_priority, source,
            )
            # The effective predecessor can differ from the hidden detector
            # mode, which still governs dispatch and lighting decisions.
            displaced_mode = self.current_mode
            self._manual_override = False
            self._override_mode = None
            self._override_source = None
            self._override_time = None
            transition_revision = self._mode_transition_revision
            await self._persist_override_state()
            # Fall through to normal mode-application path below — per-light
            # overrides are preserved (no _clear_per_light_overrides) because
            # this displacement is autonomous, mirroring clear_override's gate.

        if interactive_sleep_wake:
            await self._persist_override_state()

        # If manual override is active, update detected mode silently but
        # never clear the override — only the user or the 4h timeout should.
        if self._manual_override:
            if old_mode != mode:
                logger.info(
                    f"Activity changed ({old_mode} → {mode}) — "
                    f"manual override active, keeping {self._override_mode}"
                )
            if self._scheduled_game_lighting():
                self._refresh_desk_authority_observation()
                await self._refresh_scheduled_desk(apply_mode)
            await self._broadcast_mode()
            if displaced_mode is not None:
                # A replacement selecting this same mode has no edge of its own.
                await self._log_accepted_mode_change(
                    mode, displaced_mode, source, transition_revision, accepted_at,
                )
            if observation is not None:
                return await self._finalize_process_report(
                    observation=observation,
                    disposition="accepted",
                    reason="manual_override_held",
                    agent_factors=factors,
                )
            return {
                "reported_mode": mode, "semantic_disposition": "accepted",
                "reason": "manual_override_held", "semantic_mode": mode,
                "authoritative_mode": self.current_mode,
                **fusion_receipt,
            }

        # A newer owner may have arrived during persistence. Keep this
        # report's accepted history, but do not clear suppression or apply its
        # targets after supersession (including same-mode owner changes).
        if (
            transition_revision != self._mode_transition_revision
            or self.current_mode != mode
        ):
            if displaced_mode is not None:
                await self._log_accepted_mode_change(
                    mode, displaced_mode, source, transition_revision, accepted_at,
                )
            if observation is not None:
                return await self._finalize_process_report(
                    observation=observation, disposition="accepted",
                    reason="accepted_owner_superseded", agent_factors=factors,
                )
            return {
                "reported_mode": mode, "semantic_disposition": "accepted",
                "reason": "accepted_owner_superseded", "semantic_mode": mode,
                "authoritative_mode": self.current_mode,
                **fusion_receipt,
            }

        # Only accepted, unsuppressed Desktop input can establish transient
        # overnight lighting evidence. A process heartbeat alone is not input.
        if mode == "sleeping":
            self._overnight_awake_at = None
        elif (
            observation is not None and observation.device == "desktop"
            and mode in SLEEPING_WAKE_INTERACTIVE_MODES
            and observation.trusted_input_valid is True
            and observation.trusted_input_idle_seconds is not None
            and 0 <= observation.trusted_input_idle_seconds < SLEEPING_WAKE_DESKTOP_MAX_IDLE_SECONDS
            and observation.detected_at is not None
            and 0 <= (report_now - observation.detected_at).total_seconds()
            <= SLEEPING_WAKE_DETECTED_AT_MAX_AGE_SECONDS
            and not (self._away_hold or self._host_return_hold or self._external_off_detected)
            and self.house_state == "home"
        ):
            self._overnight_awake_at = observation.detected_at

        # Clear external off detection on any activity — UNLESS the
        # suppression is hard-held by a geofence LEAVE. The PC's
        # foreground process lingers up to ~10 min after walking out
        # (until the Win32 idle threshold), so post-departure `working`
        # heartbeats are residue, not presence. Only signal_presence
        # (camera sees a person / geofence arrive) releases a hard hold.
        if mode not in ("idle",) and not self._away_hold:
            self._external_off_detected = False

        history_previous = displaced_mode or old_mode
        # While suppressed (away hard-hold, or the soft Hue-app all-off
        # that an idle report doesn't clear): keep the mode bookkeeping
        # above + the event log + WS broadcast, but do NOT actuate
        # lights or fire mode-change callbacks — a working→idle
        # transition 10 min after a departure would otherwise re-light
        # an empty apartment via the evening time rules (force_resend
        # bypasses the dedup cache on transitions) and auto-play music
        # to nobody. Found live 2026-06-10 during D2/D6 testing.
        if self._external_off_detected:
            await self._refresh_camera_owner_if_current(
                self.current_mode, self._mode_transition_revision,
            )
            if old_mode != mode:
                logger.info(
                    "Mode %s → %s while away/external-off suppressed — "
                    "tracked, not actuated",
                    old_mode, mode,
                )
            if history_previous != mode:
                await self._log_accepted_mode_change(
                    mode, history_previous, source, transition_revision, accepted_at,
                )
            await self._broadcast_mode()
            if observation is not None:
                return await self._finalize_process_report(
                    observation=observation,
                    disposition="accepted",
                    reason="external_off_suppressed",
                    agent_factors=factors,
                )
            return {
                "reported_mode": mode, "semantic_disposition": "accepted",
                "reason": "external_off_suppressed", "semantic_mode": mode,
                "authoritative_mode": self.current_mode,
                **fusion_receipt,
            }

        # Apply the appropriate light state. force_resend=True only on a
        # real mode change — invalidates the per-light dedup cache so any
        # bridge drift from effects / external writes / prior overrides
        # gets re-corrected. Same-mode heartbeats (PC agent fires every
        # 5s in steady state) ride the cache so identical-state writes
        # are suppressed; lux multiplier updates still propagate because
        # _apply_mode runs the full state pipeline either way. The 2026-
        # 05-06 audit found this branch was unconditionally clearing the
        # cache on every report, producing ~3.5 no-op bridge writes per
        # minute on L2 with bri_before=null in the log timeline.
        # Gaming plan changes are classified inside _apply_mode from the
        # previous/next resolved plans. A raw game-factor change does not by
        # itself invalidate the cache: two unknown games can share the exact
        # generic target, while real plan deltas naturally reach the applicator.
        transition_revision = self._mode_transition_revision
        await apply_mode(mode, force_resend=(old_mode != mode))

        # Log committed history, but only dispatch for the surviving owner.
        if old_mode != mode:
            await self._dispatch_mode_change_if_current(mode, transition_revision)
        else:
            await self._refresh_camera_owner_if_current(mode, transition_revision)
        if history_previous != mode:
            await self._log_accepted_mode_change(
                mode, history_previous, source, transition_revision, accepted_at,
            )

        # Broadcast mode change
        await self._broadcast_mode()
        if observation is not None:
            return await self._finalize_process_report(
                observation=observation,
                disposition="accepted",
                reason="accepted",
                agent_factors=factors,
            )
        return {
            "reported_mode": mode,
            "semantic_disposition": "accepted",
            "reason": (
                "accepted_owner_superseded"
                if audio and not self._mode_transition_is_current(mode, transition_revision)
                else "accepted"
            ),
            "semantic_mode": mode,
            "authoritative_mode": self.current_mode,
            **fusion_receipt,
        }

    async def set_manual_override(
        self, mode: str, source: str = "internal", *, skip_accent: bool = False,
        user_requested_mode: bool = False,
    ) -> bool:
        """Set a mode override; return whether this owner survived admission.

        Args:
            mode: Target activity mode.
            source: Caller identifier for telemetry. API route passes
                ``api:<remote_ip>``; internal triggers (late_night_rescue,
                fusion, zone_posture_rule, etc.) pass their own short label
                so journalctl shows who flipped the override and from where.
            user_requested_mode: The direct mode control owns this intent.
                An arrival or delayed action can also have an api: source.
        """
        if self._manual_sleep_held() and (
            not user_requested_mode or (mode not in MODE_PRIORITY and mode != "relax")
        ):
            return False
        if user_requested_mode and mode == "sleeping" and source in AUTONOMOUS_PUSH_SOURCES:
            # A telemetry header must not turn explicit Sleep into a sensor hold.
            source = "manual"
        apply_mode = self._capture_mode_apply(
            owner_off_mode=mode if source.startswith("api:") and mode in {"watching", "sleeping"} else None,
            skip_accent=skip_accent,
        )
        # A sporting schedule is not presence or wake evidence. Admission
        # must happen here, before the first await or any mutation, rather
        # than in the polling caller (which cannot own this boundary).
        scheduled_game = source in GAMEDAY_SCHEDULE_TARGETS
        if scheduled_game:
            try:
                current = self.current_mode
                reason = None
                if mode != GAMEDAY_SCHEDULE_TARGETS[source]:
                    reason = "source_target_mismatch"
                elif self.house_state != "home" or any(
                    candidate not in {
                        "idle", "general", "working", "watching", "gaming",
                        "cooking", "relax", "social", "pregameday", "gameday",
                    }
                    for candidate in (current, self._current_mode)
                ):
                    reason = "protected_or_unknown_lifecycle"
                elif not self._enabled:
                    reason = "automation_disabled"
                elif self._away_hold or self._host_return_hold:
                    reason = "presence_hold"
                elif self._external_off_detected:
                    reason = "external_off"
                elif self.override_user_owned:
                    reason = "user_override"
                elif current == "gameday" and mode == "pregameday":
                    reason = "no_game_day_downgrade"
                elif (
                    source == GAMEDAY_SYNTHETIC_PREGAME_SOURCE
                    and current in {"pregameday", "gameday"}
                ):
                    reason = "existing_game_day_owner"
            except Exception:
                reason = "authority_unavailable"
            if reason is not None:
                logger.info(
                    "Game Day schedule override blocked "
                    "(mode=%s source=%s reason=%s)", mode, source, reason,
                )
                return False

        # DND blocks autonomous override pushes (late_night_rescue, fusion,
        # behavioral_predictor, zone_posture_rule, internal). User-initiated
        # overrides from the API route ("api:<ip>") still pass — the user
        # can change mode while DND is on; we just suppress automation noise.
        if self.is_dnd_active() and not source.startswith("api:"):
            logger.info(
                "DND active — blocking autonomous override %s (source=%s)",
                mode, source,
            )
            return False

        # Away/external-off interplay. An explicit USER mode pick while the
        # apartment is suppressed is deliberate remote actuation ("light the
        # place for the dog-sitter" via Alexa/dashboard) — release the
        # suppression so the pick renders past the _apply_mode chokepoint.
        # Autonomous sources must NOT pierce it: they are exactly what
        # away-suppression silences (run_loop is gated; this guards direct
        # callers).
        if self._external_off_detected:
            if source in AUTONOMOUS_PUSH_SOURCES:
                logger.info(
                    "Away/external-off suppressed — blocking autonomous "
                    "override %s (source=%s)",
                    mode, source,
                )
                return False
            prior_override_time = self._override_time
            await self.signal_presence(f"override:{source}")
            # A newer Sleep wins even over a previously requested awake mode.
            if self._manual_sleep_held() and self._override_time is not prior_override_time:
                return False

        # User-respect cooldown — if the user just cleared an override via
        # the dashboard, block autonomous-source pushes for the cooldown
        # window so "auto" actually means auto. User-initiated actions
        # (api:*, rule_suggestion_accept:*) bypass — they aren't sensor
        # reactivity.
        if (
            (source in AUTONOMOUS_PUSH_SOURCES or scheduled_game)
            and self._user_cleared_override_at is not None
        ):
            elapsed = (
                datetime.now(tz=TZ) - self._user_cleared_override_at
            ).total_seconds()
            physical_context_exempt = bool(
                source == "physical_context_relax"
                and self._user_clear_allows_physical_context_relax
            )
            if elapsed < USER_CLEAR_AUTO_PUSH_COOLDOWN_SECONDS and not physical_context_exempt:
                logger.info(
                    "Autonomous override blocked by user-clear cooldown: "
                    "mode=%s source=%s elapsed=%.0fs / %ds",
                    mode, source, elapsed,
                    USER_CLEAR_AUTO_PUSH_COOLDOWN_SECONDS,
                )
                return False

        # A committed Sleeping lifecycle transition ends any previously
        # confirmed awake-home session. Do this only after all override gates
        # above pass so a blocked autonomous sleep push cannot clear wake state.
        if mode == "sleeping":
            self._home_awake_confirmed = False
            self._overnight_awake_at = None

        # Capture the effective mode (override if active, else detected) so that
        # event logging and callback gating see the real "previous" mode, not
        # the stale private _current_mode which only reflects PC agent state.
        old_mode = self.current_mode
        was_overridden = self._manual_override
        prior_override = self._override_mode
        prior_override_source = self._override_source
        self._manual_override = True
        self._override_mode = mode
        self._override_source = source
        self._retire_departed_league(old_mode)
        self._scheduled_desk_target = None
        if self._scheduled_game_lighting():
            self._refresh_desk_authority_observation()
        accepted_at = datetime.now(tz=TZ)
        self._override_time = accepted_at
        self._override_expiry_deferred = False
        self._last_activity_change = self._override_time
        if (
            prior_override_source == "physical_context_relax"
            and source != "physical_context_relax"
            and self._living_room_atmosphere_curator is not None
        ):
            self._living_room_atmosphere_curator.reset_session(
                f"authority_replaced:{source}",
            )

        # Only wipe per-light manual brightness/color when the user picked
        # this mode. Autonomous sources (late-night rescue, fusion,
        # predictor, zone+posture rule) preserve them — see
        # PRESERVE_PER_LIGHT_OVERRIDE_SOURCES.
        if source not in PRESERVE_PER_LIGHT_OVERRIDE_SOURCES:
            self._clear_per_light_overrides()
        logger.info(
            "Manual override set: %s (source=%s, prior=%s, was_overridden=%s)",
            mode, source, prior_override, was_overridden,
        )
        transition_revision = self._mode_transition_revision
        # Sleeping privacy is independent of persistence and actuation holds.
        # Close before yielding to persistence; subsequent snapshots cannot revive
        # this capture unless a fresh awake owner is explicitly accepted.
        if mode == "sleeping":
            await self._refresh_camera_owner_if_current(mode, transition_revision)
        # A failed save must leave cameras paused and still deliver Sleep,
        # but the caller cannot count on the hold surviving a restart.
        persisted = await self._persist_override_state()
        # Broadcast first so the UI updates immediately, then apply lights.
        # force_resend=True so any lights that were behind a per-light override
        # (now released) get a fresh write to the new mode's state.
        await self._broadcast_mode()
        if self._mode_transition_is_current(mode, transition_revision):
            await apply_mode(mode, force_resend=True)
        # Fire mode change callbacks only if the mode and owner survived awaits.
        if old_mode != mode:
            await self._dispatch_mode_change_if_current(mode, transition_revision)
            await self._log_accepted_mode_change(
                mode, old_mode, source, transition_revision, accepted_at,
            )
        else:
            await self._refresh_camera_owner_if_current(mode, transition_revision)
        return (
            self._mode_transition_is_current(mode, transition_revision)
            and self.override_source == source
            and (not self._manual_sleep_held() or persisted is True)
        )

    async def clear_override(
        self,
        source: str = "internal",
        *,
        user_requested_auto: bool = False,
    ) -> None:
        """Clear the manual override and return to automatic mode.

        Ordinary/internal clears cannot release a user-selected Sleep.
        Automatic Sleep keeps its existing conservative clear behavior.
        The explicit Auto control is different. When the user deliberately
        selects Auto while Sleeping, that action is authoritative wake intent
        and transitions the compatibility runtime to Home + General immediately.

        Args:
            source: Caller identifier for telemetry — see set_manual_override.
                Useful for diagnosing surprise clear events (e.g. an API
                client posting ``mode=auto`` mid-evening).
            user_requested_auto: True only for the explicit user Auto action.
                Internal timeout/recovery callers must leave this False.
        """
        if self._manual_sleep_held() and not user_requested_auto:
            return
        apply_mode = self._capture_mode_apply(
            owner_off_mode="watching" if user_requested_auto or source.startswith("api:") else None,
        )
        # Delayed Game Day clears own only the matching schedule override.
        # Never clear a subsequently chosen manual or lifecycle mode.
        if source in GAMEDAY_SCHEDULE_TARGETS and (
            user_requested_auto
            or self.override_source != source
            or self.current_mode != GAMEDAY_SCHEDULE_TARGETS[source]
        ):
            logger.info("Game Day schedule clear blocked (source=%s)", source)
            return

        # DND blocks autonomous override clears (4h timeout, fusion, etc.) so
        # the locked state survives the DND window. User-initiated clears via
        # the API route still pass.
        if (
            self.is_dnd_active()
            and not source.startswith("api:")
            and not user_requested_auto
        ):
            logger.info(
                "DND active — blocking autonomous override clear (source=%s)",
                source,
            )
            return

        # Stamp the user-respect cooldown when this clear came from the
        # dashboard "auto" button. Subsequent autonomous mode pushes get
        # suppressed for USER_CLEAR_AUTO_PUSH_COOLDOWN_SECONDS so the user's
        # explicit "auto" choice isn't immediately undone by a sensor lane.
        old_effective = self._override_mode
        # Sleeping can also be held directly in `_current_mode` by the PC
        # sleep watcher with no manual override. Explicit Auto must still see
        # that as a Sleeping → Home wake boundary.
        if user_requested_auto and self.current_mode == "sleeping":
            old_effective = "sleeping"
        old_source = self._override_source
        if source.startswith("api:") or user_requested_auto:
            self._user_cleared_override_at = datetime.now(tz=TZ)
            self._user_clear_allows_physical_context_relax = (
                old_effective == "sleeping"
            )

        was_overridden = self._manual_override
        if (
            user_requested_auto and was_overridden
            and old_source is not None and old_source.startswith("api:")
            and old_effective in {"working", "gaming", "watching", "social", "relax", "cooking"}
            and self.house_state == "home" and self._enabled
            and not (self._away_hold or self._host_return_hold or self._external_off_detected)
        ):
            self._overnight_awake_at = datetime.now(tz=TZ)
        self._manual_override = False
        self._override_mode = None
        self._override_source = None
        self._override_time = None
        self._override_expiry_deferred = False
        self._retire_departed_league(old_effective)
        if (
            old_source == "physical_context_relax"
            and self._living_room_atmosphere_curator is not None
        ):
            self._living_room_atmosphere_curator.reset_session(
                f"authority_released:{source}",
            )
        if self._current_mode == "idle":
            self._idle_entered_at = datetime.now(tz=TZ)

        # Same gate as set_manual_override — autonomous clears (4h timeout,
        # etc.) preserve per-light overrides; user-initiated "auto" presses
        # wipe them so the dashboard's "auto" feels like a clean slate.
        if source not in PRESERVE_PER_LIGHT_OVERRIDE_SOURCES:
            self._clear_per_light_overrides()
        logger.info(
            "Manual override cleared — returning to auto "
            "(source=%s, prior_override=%s, was_overridden=%s)",
            source, old_effective, was_overridden,
        )
        if (
            old_effective == "sleeping"
            and user_requested_auto
            and not self._away_hold
        ):
            self._home_awake_confirmed = True

        # A clear is a distinct initiating intent even if its fields already
        # match Auto. Preserve its epoch across persistence, including ABA.
        LightingSemanticField.advance_owner_revision(self)
        clear_revision = self._mode_transition_revision
        await self._persist_override_state()
        if clear_revision != self._mode_transition_revision:
            logger.debug("Override clear superseded during persistence")
            return
        # Same-mode Auto clears still advance Activity ownership. Refresh only
        # the camera predicate; never replay music or other semantic callbacks.
        # Sleeping clears use their existing conservative wake callback path.
        if old_effective != "sleeping":
            await self._refresh_camera_owner_if_current(
                self.current_mode, clear_revision,
            )
            if clear_revision != self._mode_transition_revision:
                return

        if old_effective == "sleeping":
            if user_requested_auto:
                # Explicit Sleeping → Auto is a strong human wake signal. Do
                # not resurrect whatever detector mode happened to accumulate
                # underneath the Sleeping override; establish the compatibility
                # representation of Home + General first. Fresh semantic
                # activity may refine it normally on the next report.
                now = datetime.now(tz=TZ)
                self._current_mode = "idle"
                self._current_game = None
                self._mode_source = "user_auto"
                self._mode_source_key = "user_auto"
                self._last_activity = "idle"
                self._last_activity_change = now
                self._idle_entered_at = now
                self._last_mode_source_report_at["user_auto"] = now

                # Cancel any still-running sleep fade even when Away prevents
                # the lighting apply below.
                if (
                    self._sleep_fade_task
                    and not self._sleep_fade_task.done()
                ):
                    self._sleep_fade_task.cancel()
                    self._sleep_fade_task = None
                    logger.info(
                        "Sleep fade cancelled — explicit Auto wake requested"
                    )

                if self._away_hold:
                    # Hard Away/geofence authority outranks the wake control.
                    # Keep both suppression bits intact and expose the new raw
                    # activity only for later reacquisition.
                    logger.info(
                        "Sleeping→Auto wake held by hard Away suppression "
                        "(source=%s)",
                        source,
                    )
                    # Match the engine's normal Away contract: expose raw
                    # state, but do not fire downstream mode callbacks that may
                    # actuate Sonos or other integrations while nobody is home.
                    await self._broadcast_mode()
                    return


                if self._external_off_detected:
                    # Sleeping/off can leave the soft all-lights-off latch set.
                    # Explicit wake intent may release that soft latch, but this
                    # path never clears the hard Away hold above.
                    self._external_off_detected = False
                    self._invalidate_dedup_cache()
                    logger.info(
                        "Sleeping→Auto wake released soft external-off "
                        "suppression (source=%s)",
                        source,
                    )

                logger.info(
                    "Sleeping→Auto wake: house=home activity=general "
                    "(source=%s)",
                    source,
                )
                clear_revision = self._mode_transition_revision
                await apply_mode("idle", force_resend=True)
                if not self._mode_transition_is_current("idle", clear_revision):
                    return
                await self._broadcast_mode()
                await self._dispatch_mode_change_if_current("idle", clear_revision)
                if self._event_logger and self._mode_transition_is_current("idle", clear_revision):
                    await self._event_logger.log_mode_change(
                        mode="idle", previous_mode="sleeping", source="user_auto", enrich=False,
                        occurred_at=self._forecast_idle_since,
                    )
                return

            # Non-explicit clears keep the historical safety contract: the
            # user may still be asleep, so leave lights off but wake lifecycle
            # subscribers (camera, ambient, ML logger) to the exposed mode.
            cleared_mode = self.current_mode
            await self._broadcast_mode()
            if old_effective != cleared_mode:
                await self._dispatch_mode_change_if_current(cleared_mode, clear_revision)
            return

        # Clearing an autonomous override while away must expose raw state
        # without re-lighting or firing downstream mode callbacks.
        if self._external_off_detected or self._away_hold:
            await self._broadcast_mode()
            logger.info(
                "Override clear tracked but not actuated while away/external-off"
            )
            return

        # Re-apply current detected mode or time-based. force_resend=True
        # because we've just released the override and per-light overrides;
        # the cache may not reflect what's actually on the bridge.
        cleared_mode = self.current_mode
        if cleared_mode == "watching" and (user_requested_auto or source.startswith("api:")):
            # Auto is a direct owner decision, even while an existing DND
            # or disabled state continues to block autonomous lighting.
            await apply_mode(cleared_mode, force_resend=True, watching_refresh=False)
        else:
            await apply_mode(cleared_mode, force_resend=True)
        if not self._mode_transition_is_current(cleared_mode, clear_revision):
            return
        await self._broadcast_mode()
        if old_effective != cleared_mode:
            await self._dispatch_mode_change_if_current(cleared_mode, clear_revision)

    # ------------------------------------------------------------------
    # Do Not Disturb
    # ------------------------------------------------------------------

    def is_dnd_active(self) -> bool:
        """True iff DND is enabled and the expiry is still in the future.

        Delegates to :class:`DndManager` — kept as an engine method so the
        many gating callers (routes, notifier, celebrations, run_loop) are
        untouched by the extraction.
        """
        return self._dnd.is_active()

    def dnd_status(self) -> dict:
        """Return DND state as a JSON-serializable dict for API responses."""
        return self._dnd.status()

    async def enable_dnd(
        self, duration_minutes: int = 120, source: str = "internal",
    ) -> dict:
        """Activate DND for ``duration_minutes`` (clamped to [1, 720])."""
        LightingSemanticField.advance_owner_revision(self)
        revision = self._mode_transition_revision
        result = await self._dnd.enable(duration_minutes, source=source)
        await self._refresh_camera_owner_if_current(self.current_mode, revision)
        return result

    async def clear_dnd(self, source: str = "internal") -> dict:
        """Clear DND immediately."""
        LightingSemanticField.advance_owner_revision(self)
        revision = self._mode_transition_revision
        result = await self._dnd.clear(source=source)
        await self._refresh_camera_owner_if_current(self.current_mode, revision)
        return result

    async def persist_manual_light_ownership(
        self, *, raise_on_error: bool = False,
    ) -> None:
        """Await durability after an async owner has acknowledged manual writes.

        Synchronous marking/callbacks only establish in-memory ownership.
        Scene owners call this once after their acknowledgement batch.
        Opt-in Hue-app holds pass raise_on_error=True for strict durability.
        """
        await self._persist_override_state(raise_on_error=raise_on_error)

    async def hue_app_hold(self, light_id: str, expected_stamp: str | None = None) -> dict:
        """Reserve/release one manual slot without issuing any device command.

        The stamp is a concurrency version, not an authentication credential.
        Ownership uses the ordinary four-hour sweep and explicit mode-change
        clearing rules. Release schedules no work: normal reconciliation resumes.
        """
        from fastapi import HTTPException
        from backend.services.lighting_transition_boundary import settle_lighting_io

        if light_id not in ALL_LIGHT_IDS:
            raise HTTPException(404, "Unknown fixture")

        async def change():
            async with self._transition_boundary.serialized():
                stamps = self._manual_light_overrides
                targets = self._state.manual_light_targets
                old_stamp = stamps.get(light_id)
                old_target = targets.get(light_id)
                releasing = expected_stamp is not None
                now = self._overrides._clock.utc_now()
                if releasing:
                    if (
                        old_stamp is None
                        or old_stamp.astimezone(timezone.utc).isoformat() != expected_stamp
                        or now - old_stamp > timedelta(hours=self._override_timeout_hours)
                    ):
                        raise HTTPException(409, "Hold stamp changed or expired")
                else:
                    if old_stamp is not None:
                        raise HTTPException(409, "Manual hold already exists")
                    await self._transition_boundary.wait_for_settle([light_id])
                    light = await self._hue.get_light(light_id)
                    if not light:
                        raise HTTPException(404, "Unknown fixture")
                    if light.get("reachable") is not True:
                        raise HTTPException(409, "Fixture is unreachable")
                    lease = self._transition_boundary.authority.issue("hue_app_hold", [light_id])
                    if (
                        self.house_state != "home" or self.is_dnd_active()
                        or not self.validate_lighting_lease(lease)
                        or self._active_effect_name is not None
                    ):
                        raise HTTPException(409, "Lighting owner or lifecycle conflict")
                    # The read above may yield to a dashboard manual write.
                    if light_id in stamps:
                        raise HTTPException(409, "Manual hold already exists")

                revision = self._mode_transition_revision
                if releasing:
                    stamps.pop(light_id)
                    targets.pop(light_id, None)
                    self._transition_boundary.authority.invalidate([light_id])
                    self._forget_dedup_light(light_id)
                    new_stamp = None
                else:
                    self.mark_light_manual(light_id)
                    new_stamp = stamps[light_id]
                mutation_lease = self._transition_boundary.authority.issue("hue_app_hold", [light_id])

                try:
                    await self.persist_manual_light_ownership(raise_on_error=True)
                except Exception:
                    rolled_back = False
                    # Never undo a newer synchronous manual/mode publication
                    # while persistence was awaiting its transaction.
                    if (
                        stamps.get(light_id) == new_stamp
                        and revision == self._mode_transition_revision
                        and self._transition_boundary.authority.valid(mutation_lease)
                    ):
                        rolled_back = True
                        if old_stamp is None:
                            stamps.pop(light_id, None)
                        else:
                            stamps[light_id] = old_stamp
                        if old_target is None:
                            targets.pop(light_id, None)
                        else:
                            targets[light_id] = old_target
                        self._transition_boundary.authority.invalidate([light_id])
                        self._forget_dedup_light(light_id)
                    # A store may commit and then raise. Persist the actual
                    # current state, including any owner published during await.
                    recovery_lease = self._transition_boundary.authority.issue(
                        "hue_app_hold", [light_id],
                    )
                    try:
                        await self.persist_manual_light_ownership(raise_on_error=True)
                    except Exception:
                        # An uncertain claim must remain conservatively held,
                        # with a release token, unless a newer owner superseded it.
                        if (
                            rolled_back and not releasing and light_id not in stamps
                            and revision == self._mode_transition_revision
                            and self._transition_boundary.authority.valid(recovery_lease)
                        ):
                            stamps[light_id] = new_stamp
                            self._transition_boundary.authority.invalidate([light_id])
                            self._forget_dedup_light(light_id)
                        recovery_stamp = stamps.get(light_id)
                        # Only the initiating operation's stamp may be
                        # released by its caller. A newer dashboard manual
                        # owner could have replaced the stamp while saving.
                        # Keep the original stamp for uncertain durable recovery.
                        candidate_stamp = old_stamp if releasing else new_stamp
                        raise HTTPException(503, {
                            "error": "Ownership durability uncertain: compensating persistence failed",
                            "light_id": light_id,
                            "stamp": (
                                candidate_stamp.astimezone(timezone.utc).isoformat()
                                if candidate_stamp else None
                            ),
                            "active_in_memory": recovery_stamp is not None,
                            "recovery": (
                                "The stamp may exist only in durable storage. "
                                "Do not assume the Hold was released; check ownership "
                                "after persistence recovers, and explicitly change "
                                "mode or release the matching stamp if present."
                            ),
                        }) from None
                    raise HTTPException(503, "Ownership persistence failed; rollback persisted") from None
                claim_conflict = not releasing and (
                    self.house_state != "home" or self.is_dnd_active()
                    or not self.validate_lighting_lease(mutation_lease, allow_manual=True)
                    or self._active_effect_name is not None
                )
                if (
                    stamps.get(light_id) != new_stamp
                    or revision != self._mode_transition_revision or claim_conflict
                ):
                    # A failed claim response must not strand our own hold
                    # without a release token. Preserve any newer manual owner.
                    if not releasing and stamps.get(light_id) == new_stamp:
                        stamps.pop(light_id, None)
                        targets.pop(light_id, None)
                        self._transition_boundary.authority.invalidate([light_id])
                        self._forget_dedup_light(light_id)
                    try:
                        await self.persist_manual_light_ownership(raise_on_error=True)
                    except Exception:
                        # The first save succeeded, but the conflict cleanup
                        # may fail after the store commits or before it does.
                        # Return only our own potentially durable stamp.
                        # Never authorize this caller to release a newer
                        # dashboard manual owner that superseded this Hold.
                        current_stamp = stamps.get(light_id)
                        candidate_stamp = old_stamp if releasing else new_stamp
                        raise HTTPException(503, {
                            "error": "Ownership durability uncertain: conflict cleanup failed",
                            "light_id": light_id,
                            "stamp": (
                                candidate_stamp.astimezone(timezone.utc).isoformat()
                                if candidate_stamp else None
                            ),
                            "active_in_memory": current_stamp is not None,
                            "recovery": (
                                "The stamp may exist only in durable storage. "
                                "Do not assume the Hold was released; check ownership "
                                "after persistence recovers, and explicitly change "
                                "mode or release the matching stamp if present."
                            ),
                        }) from None
                    raise HTTPException(409, "Lighting ownership changed")
                return {
                    "status": "released" if releasing else "held",
                    "light_id": light_id,
                    "stamp": new_stamp.astimezone(timezone.utc).isoformat() if new_stamp else None,
                    "expiry_hours": self._override_timeout_hours,
                    "semantics": "Expires after 4 hours or clears on explicit mode change; not indefinite.",
                }

        # Retain serialization through persistence even if the HTTP caller leaves.
        return await settle_lighting_io(change())

    async def _persist_override_state(self, *, raise_on_error: bool = False) -> bool:
        # Snapshot and commit share one lock: a queued clear cannot be overtaken
        # by an older save, and queued callers snapshot current ownership.
        async with self._override_persist_lock:
            from backend.api.routes.automation import OVERRIDE_STATE_KEY
            from backend.api.routes.routines import save_setting

            payload: dict[str, Any] = {
                "manual_light_stamps_utc": {
                    lid: stamp.astimezone(timezone.utc).isoformat()
                    for lid, stamp in self._manual_light_overrides.items()
                },
                "manual_override": self._manual_override,
                "home_awake_confirmed": self._home_awake_confirmed,
                "override_mode": self._override_mode,
                "override_source": self._override_source,
                "override_time_utc": (
                    self._override_time.astimezone(timezone.utc).isoformat()
                    if self._override_time is not None else None
                ),
                "zone_posture_last_fired_utc": (
                    self._zone_posture_last_fired_at.astimezone(timezone.utc).isoformat()
                    if self._zone_posture_last_fired_at is not None else None
                ),
                "watching_sleep_guard_last_fired_utc": (
                    self._watching_sleep_guard_last_fired_at
                    .astimezone(timezone.utc).isoformat()
                    if self._watching_sleep_guard_last_fired_at is not None else None
                ),
                "user_cleared_override_at_utc": (
                    self._user_cleared_override_at.astimezone(timezone.utc).isoformat()
                    if self._user_cleared_override_at is not None else None
                ),
                "user_clear_allows_physical_context_relax": (
                    self._user_clear_allows_physical_context_relax
                ),
                "last_bed_reclined_during_watching_utc": (
                    self._last_bed_reclined_during_watching_at
                    .astimezone(timezone.utc).isoformat()
                    if self._last_bed_reclined_during_watching_at is not None else None
                ),
            }
            self._bedroom_gradient.save(payload)
            try:
                await save_setting(OVERRIDE_STATE_KEY, payload)
            except Exception as e:
                logger.error("Failed to persist override state: %s", e, exc_info=True)
                if raise_on_error:
                    raise
                return False
            return True

    async def load_override_state(self) -> None:
        """Restore manual-override state from app_settings on startup.

        Restores the independent confirmed-awake lifecycle latch first.
        Expired autonomous overrides are dropped. Expired user-owned
        overrides are restored until a fresh semantic mode can safely replace
        them; `sleeping` remains exempt because it has no timeout by design.
        Always restores the zone+posture rule stamp so gate 2's post-expiry
        refractory survives a restart.
        """
        from backend.api.routes.automation import OVERRIDE_STATE_KEY
        from backend.api.routes.routines import load_setting

        try:
            saved = await load_setting(OVERRIDE_STATE_KEY)
        except Exception:
            logger.exception("Cannot read override state, holding Sleep until explicit wake")
            # A missing key returns {}. An unreadable key may contain a
            # privacy hold. Do not write anything back during recovery.
            self._manual_override = True
            self._override_mode = "sleeping"
            self._override_source = "sleep_restore_failed"
            self._override_time = self._last_activity_change = datetime.now(tz=TZ)
            self._home_awake_confirmed = False
            return
        if not isinstance(saved, dict) or not saved:
            return

        # Metadata only: do not restore targets or replay bridge state.
        now = datetime.now(tz=TZ)
        stamps = saved.get("manual_light_stamps_utc", {})
        restored = {}
        if isinstance(stamps, dict):
            for lid, value in stamps.items():
                try:
                    if not isinstance(lid, str) or lid not in ALL_LIGHT_IDS:
                        continue
                    stamp = datetime.fromisoformat(value)
                    if stamp.tzinfo is None or stamp.utcoffset() is None:
                        continue
                    age = now - stamp
                    if timedelta(0) <= age <= timedelta(hours=self._override_timeout_hours):
                        restored[lid] = stamp.astimezone(TZ)
                except (TypeError, ValueError, OverflowError):
                    continue
        self._manual_light_overrides.update(restored)
        self._bedroom_gradient.restore(saved)
        # Restore zone+posture stamp first — independent of the override
        # itself, and needed even when the override has expired so the
        # gate 2 refractory window is honored across restarts.
        stamp_str = saved.get("zone_posture_last_fired_utc")
        if stamp_str:
            try:
                self._zone_posture_last_fired_at = (
                    datetime.fromisoformat(stamp_str).astimezone(TZ)
                )
            except (TypeError, ValueError):
                logger.warning(
                    "Invalid zone_posture stamp on load: %r", stamp_str,
                )

        # Same restore for the watching-sleep guard refractory stamp so a
        # deploy mid-window doesn't double-fire.
        wsg_str = saved.get("watching_sleep_guard_last_fired_utc")
        if wsg_str:
            try:
                self._watching_sleep_guard_last_fired_at = (
                    datetime.fromisoformat(wsg_str).astimezone(TZ)
                )
            except (TypeError, ValueError):
                logger.warning(
                    "Invalid watching_sleep_guard stamp on load: %r", wsg_str,
                )

        # Restore user-clear cooldown stamp so a deploy/restart mid-cooldown
        # doesn't drop the suppression window.
        clear_str = saved.get("user_cleared_override_at_utc")
        if clear_str:
            try:
                self._user_cleared_override_at = (
                    datetime.fromisoformat(clear_str).astimezone(TZ)
                )
            except (TypeError, ValueError):
                logger.warning(
                    "Invalid user_cleared_override stamp on load: %r", clear_str,
                )

        self._user_clear_allows_physical_context_relax = bool(
            saved.get("user_clear_allows_physical_context_relax", False)
        )

        # Restore the asleep-stamp so a deploy mid-night doesn't drop
        # morning-ramp suppression. The 12h failsafe inside
        # `_is_likely_still_asleep` self-clears stale stamps regardless.
        asleep_str = saved.get("last_bed_reclined_during_watching_utc")
        if asleep_str:
            try:
                self._last_bed_reclined_during_watching_at = (
                    datetime.fromisoformat(asleep_str).astimezone(TZ)
                )
            except (TypeError, ValueError):
                logger.warning(
                    "Invalid asleep stamp on load: %r", asleep_str,
                )

        # Awake-home authority is independent of whether a mode override is
        # active, so restore it before the override-specific early return.
        self._home_awake_confirmed = bool(
            saved.get("home_awake_confirmed", False)
        )

        if not saved.get("manual_override"):
            return
        mode = saved.get("override_mode")
        if not mode:
            return
        source = saved.get("override_source")
        time_str = saved.get("override_time_utc")
        try:
            override_time = datetime.fromisoformat(time_str).astimezone(TZ)
        except (TypeError, ValueError, OverflowError, OSError):
            logger.warning("Missing or invalid override time on load")
            if mode != "sleeping" or source in AUTONOMOUS_PUSH_SOURCES:
                return
            # Explicit Sleep never expires. A broken clock cannot wake it.
            override_time = now

        # A synthetic pregame hold has no surviving timer across restart.
        # An invalid schedule source/target pair cannot confer authority.
        if source in GAMEDAY_SCHEDULE_TARGETS and (
            source == GAMEDAY_SYNTHETIC_PREGAME_SOURCE
            or mode != GAMEDAY_SCHEDULE_TARGETS[source]
        ):
            logger.info("Discarding non-restorable Game Day override")
            await self._persist_override_state()
            return

        # Physical evidence is process-local and must be re-established after
        # restart. Never restore this override from pre-start camera state;
        # the next fresh 15-second couch commit will enter through the evaluator.
        if source == "physical_context_relax":
            logger.info("Physical-context override awaits post-start couch evidence")
            await self._persist_override_state()
            return

        # Sleeping has no timeout by design (CLAUDE.md: "Persistent override").
        # An expired autonomous push is safe to drop at startup. An explicit
        # user choice is not: sources are not yet reporting, so restoring it
        # prevents booting into a stale idle/color state. The run loop releases
        # it once a fresh non-idle semantic replacement arrives.
        if mode != "sleeping":
            elapsed = datetime.now(tz=TZ) - override_time
            if elapsed > timedelta(hours=self._override_timeout_hours):
                if source in AUTONOMOUS_PUSH_SOURCES or source in GAMEDAY_SCHEDULE_TARGETS:
                    logger.info(
                        "Autonomous override (%s, source=%s) age %.0fmin "
                        "exceeds %dh timeout — treating as expired",
                        mode, source, elapsed.total_seconds() / 60,
                        self._override_timeout_hours,
                    )
                    await self._persist_override_state()
                    return
                self._override_expiry_deferred = True
                logger.info(
                    "User override (%s, source=%s) age %.0fmin exceeds %dh "
                    "timeout — restoring until a fresh mode replaces it",
                    mode, source, elapsed.total_seconds() / 60,
                    self._override_timeout_hours,
                )

        self._manual_override = True
        self._override_source = source
        self._override_mode = mode
        self._override_time = override_time
        self._last_activity_change = override_time
        age_min = int(
            (datetime.now(tz=TZ) - override_time).total_seconds() // 60
        )
        logger.info(
            "Override restored from app_settings: mode=%s set %dmin ago",
            mode, age_min,
        )

    async def load_dnd_state(self) -> None:
        """Restore DND state from app_settings on startup.

        Delegates to :class:`DndManager.load_state` (bootstrap calls this).
        """
        await self._dnd.load_state()

    # ── Per-light override verbs ────────────────────────────────────────
    # Implementations live in light_override_manager.py (GH#87 step 4).
    # These delegates keep the original method names for external callers
    # (TransitLightingService, DeskExitKitchenService, WS handler, tests).

    def mark_light_manual(
        self, light_id: str, target: Optional[dict] = None, *, acknowledged_owner_manual: bool = False,
        individual_fixture: bool = False, linked_owner_request: bool = False, preflight_on: bool = False,
        take_over_path: bool = False,
    ) -> None:
        """Mark a light as manually adjusted — protects it from automation.

        Per-light overrides are cleared on the next explicit mode change
        (manual override set/cleared) so automation resumes naturally.
        """
        self._overrides.mark_manual(
            light_id, target, acknowledged_owner_manual=acknowledged_owner_manual,
            individual_timeout_hours=self._override_timeout_hours if individual_fixture else None,
            linked_owner_request=linked_owner_request, preflight_on=preflight_on, take_over_path=take_over_path,
        )

    def _clear_per_light_overrides(self) -> None:
        """Clear all per-light manual overrides."""
        self._overrides.clear_manual_stamps()
        self._bedroom_gradient.clear()

    def _invalidate_dedup_cache(self) -> None:
        """Drop the per-light dedup cache so the next ``_apply_state`` re-sends
        to every light. See LightOverrideManager.invalidate_dedup_cache for
        the full force-re-apply discipline rationale.
        """
        self._overrides.invalidate_dedup_cache()

    def _forget_dedup_light(self, light_id: str) -> None:
        """Drop one light from the dedup cache so the next reconcile re-sends
        the mode's state to it.
        """
        self._overrides.forget_dedup_light(light_id)

    def _prune_expired_transit_overrides(self) -> None:
        """Remove transit overrides whose deadline has passed."""
        self._capture_navigation_evaluation("deadline_tick")
        self._overrides.prune_expired_transit()

    def _navigation_restore_owner(self, mode: str) -> tuple[str, str, int, bool]:
        # A physical Desk return can precede the next desktop report.
        at_desk = self._current_zone_posture()[0] == "desk"
        return mode, self.get_time_period(), self._desk_owner_generation, at_desk

    def _lighting_output_suppressed(self) -> bool:
        if self._external_off_detected:
            return True
        at_desk = self._watching_plan_at_desk.get()
        if at_desk is not None and (
            not self._enabled or self.is_dnd_active()
            or at_desk != (self._current_zone_posture()[0] == "desk")
        ):
            return True
        restore = self._navigation_restore.get()
        if restore is None:
            return False
        # Only the release task and its delegated writes inherit this
        # condition. A queued night restore cannot paint after the ramp
        # or after another composition has taken authority. Returning
        # to Desk can renew the owner without changing the mode or period.
        return (
            restore != self._navigation_restore_owner(self.current_mode)
            or not self._enabled or self._away_hold or self._host_return_hold
            or self.is_dnd_active() or self.current_mode == "sleeping"
            or self._gaming_scene_transition_pending or self._gaming_scene_override is not None
            or self._active_scene_override_key is not None
        )

    async def _restore_after_navigation(
        self, mode: str, *, force_resend: bool = False, accent_epoch=None,
    ) -> None:
        token = self._navigation_restore.set(self._navigation_restore_owner(mode))
        try:
            if not self._lighting_output_suppressed():
                if (
                    self._desk_activity_owner is not None
                    and self._desk_authority_state.loss_started_at is not None
                ):
                    # The physical Desk fence can still reject this release.
                    # A continuing session owes a path restore only when an
                    # actual navigation owner relinquished lamps in this dwell.
                    self._deferred_path_owner = self._desk_activity_owner
                await self._apply_mode(mode, force_resend=force_resend, **self._accent_filter(accent_epoch))
        finally:
            self._navigation_restore.reset(token)

    def _navigation_validator(
        self, trigger: str, ids: set[str], deadline: datetime,
        selected_period: Callable[[], str] | None = None,
        *, started: datetime | None = None, late_deadline: datetime | None = None,
        desktop_absence: object | None = None,
    ):
        from backend.services.transit_lighting_service import transit_block_reason

        # Recheck the same in-memory sources after waiting for the bridge.
        # A queued decision is no longer evidence of an ongoing departure.
        camera = self._camera_service
        camera_generation = self._camera_generation
        presence = self._presence_fusion
        mode = self.current_mode
        original_period = self.get_time_period()
        lease = self._transition_boundary.authority.issue(trigger, ids)

        def uninterrupted() -> bool:
            # Safe at native acceptance under the shared source lock.
            # No clock sampling, callbacks or hardware access.
            if self._camera_generation != camera_generation or self._camera_service is not camera:
                return False
            return desktop_absence is None or (
                presence is not None and presence is self._presence_fusion
                and presence.desktop_absence_token() is desktop_absence
            )

        def current() -> bool:
            if self._camera_service is not camera or self._presence_fusion is not presence or not uninterrupted():
                return False
            if desktop_absence is not None and not presence.fresh_desktop_absence(desktop_absence):
                return False
            if camera is not None:
                status = camera.get_status()
                if (
                    not status.get("enabled") or status.get("paused")
                    or not presence_authority_ready(status)
                    or status.get("last_detection") not in ("present", "absent")
                ):
                    return False
                if trigger == "transit" and started is not None and transit_block_reason(self, mode, status):
                    return False
            if presence is not None:
                since = presence.seconds_since_at_desk()
                if (
                    camera is None or presence.is_strongly_present_any()
                    or (since is not None and since <= NAVIGATION_DESK_STICKY_SECONDS)
                ):
                    return False
            if started is not None and self._navigation_started_at != started:
                return False
            period = selected_period() if selected_period else original_period
            current_period = self.get_time_period()
            if late_deadline is not None and "late_night" in {period, current_period}:
                if self._now() >= late_deadline:
                    return False
            same_path = (
                current_period == period
                or (trigger in {"desk_exit_kitchen", "corridor"}
                    and {period, current_period} == {"night", "late_night"})
            )
            return (
                not self.is_dnd_active() and self._now() < deadline
                and same_path
                and self.validate_lighting_lease(lease, expected_mode=mode)
            )

        current.dispatch_lease = lease
        if started is not None:
            # Only native Hue guarantees that no bridge call can precede
            # accept_command. All other adapters remain attempt-on-entry.
            from backend.services.hue_service import HueService
            hue = self._hue
            if (
                type(hue) is HueService and hue._transition_boundary is self._transition_boundary
                and getattr(hue.set_light, "__func__", None) is HueService.set_light
                and getattr(hue._safe_call, "__func__", None) is HueService._safe_call
            ):
                current.native_writer = hue.set_light
                current.dispatch_accepted = False

                def accept():
                    authority = self._transition_boundary.authority
                    if desktop_absence is not None and not presence.fresh_desktop_absence(desktop_absence):
                        return None
                    with authority.publication_gate():
                        if current.dispatch_accepted or not authority._valid_raw(lease) or not uninterrupted():
                            return None
                        current.dispatch_accepted = True
                        return True

                current.accept_command = accept
        return current

    def _navigation_requalified(
        self, now: datetime, *, desk_age: float | None = None, desk_exit: bool = False,
    ) -> None:
        """Only a new, qualified sighting can reopen attempted groups."""
        if desk_exit:
            self._navigation_desk_armed_at = now
        started = self._navigation_started_at
        if started is None:
            return
        presence = self._presence_fusion
        if desk_age is not None:
            # The Desk high-water mark survives a negative between polls.
            age = (now.astimezone(timezone.utc) - started.astimezone(timezone.utc)).total_seconds()
            if not (0 <= desk_age <= NAVIGATION_DESK_STICKY_SECONDS and desk_age < age):
                return
        elif presence is not None:
            reading = presence.freshest_strong_presence()
            if reading is None or not started < reading.captured_at <= now:
                return
        self._navigation_started_at = None

    def _navigation_unattempted(self, started: datetime, ids: set[str]) -> bool:
        """An uncertain attempt consumes its group for the original trip."""
        return (
            self._navigation_started_at == started
            and ids.isdisjoint(self._overrides.attempted_navigation_groups(started))
        )

    def _navigation_start(self, now: datetime) -> datetime:
        """A break in camera authority can reset dwell, never the trip."""
        if self._navigation_started_at is None:
            self._navigation_started_at = now.astimezone(timezone.utc)
        return self._navigation_started_at

    async def _apply_scheduled_navigation(
        self, trigger: str, select: Callable[[str], dict[str, dict]], duration_seconds: int,
        *, started: datetime, late_limit: int | None = None,
        desktop_absence: object | None = None,
    ) -> tuple[set[str], str, dict[str, dict]]:
        """Fence the two independent groups before queueing.

        Each service selects only its own groups. A schedule change during
        L1 IO can make the untouched pair eligible. Never reissue a group
        already attempted by either service on this trip.
        """
        from contextlib import nullcontext

        groups = {
            "transit": ({"1"}, {"3", "4"}),
            "desk_exit_kitchen": ({"3", "4"},),
            "corridor": ({"1"}, {"3", "4"}),
        }[trigger]
        deadline = started + timedelta(seconds=duration_seconds)
        late_deadline = started + timedelta(seconds=late_limit) if late_limit else deadline
        validators = {}
        for ids in groups:
            for lid in ids:
                # Per-worker acceptance, with the same pair-wide authority.
                validators[lid] = self._navigation_validator(
                    trigger, ids, deadline, lambda: period, started=started, late_deadline=late_deadline,
                    desktop_absence=desktop_absence,
                )

        def receipt_deadline():
            return min(deadline, late_deadline) if self.get_time_period() == "late_night" else deadline

        boundary = self._transition_boundary
        async with nullcontext() if boundary.held_by_current_task else boundary.serialized():
            period = self.get_time_period()
            if period == "late_night":
                deadline = min(deadline, late_deadline)
            offered = {}
            owned = set()
            inspected = set()
            try:
                while period not in inspected:
                    # Re-evaluate only across a real schedule change. A target
                    # revoked before dispatch has consumed no physical attempt.
                    inspected.add(period)
                    attempted = self._overrides.attempted_navigation_groups(started)
                    states = {lid: state for lid, state in select(period).items() if lid not in attempted}
                    if not states or self._now() >= deadline:
                        break
                    offered.update(states)
                    owned.update(await self._overrides.apply_transit_override(
                        states, validators=validators, deadline=deadline, trigger=trigger,
                        receipt_deadline=receipt_deadline,
                        duration_seconds=duration_seconds, transition_time=15 if trigger == "corridor" else 5,
                    ))
                    current = self.get_time_period()
                    if current in inspected or validators.keys() <= self._overrides.attempted_navigation_groups(started):
                        break
                    period = current
                    if period == "late_night":
                        deadline = min(deadline, late_deadline)
            except (Exception, asyncio.CancelledError):
                # A second group can be interrupted after an earlier ACK.
                # The service has not yet received either receipt.
                orphaned = [
                    lid for lid in owned
                    if any(self._transit_light_overrides.get(lid) is d for d in (deadline, late_deadline))
                ]
                if orphaned:
                    await self._overrides.clear_transit_override(orphaned, owner=trigger, restore=False)
                raise
            return owned, period, offered

    async def apply_transit_override(
        self,
        states: dict[str, dict],
        duration_seconds: int = 600,
        transition_time: int = 20,
        trigger: str = "transit",
    ) -> set[str]:
        """Apply temporary per-light brightness, protected from mode reconcile.

        Writes the given per-light states directly to the bridge and protects
        those lights from mode-driven automation until ``clear_transit_override``
        is called or the deadline elapses. Used by ``TransitLightingService``
        (gentle navigation lift) and ``DeskExitKitchenService`` (kitchen
        brighten on desk exit) — both share the same protection slot
        (``_transit_light_overrides``) but distinguish themselves via the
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
        # Capture before waiting on other writers. Either kitchen lamp
        # changing owner revokes both, without revoking an independent L1.
        deadline = self._now().astimezone(timezone.utc) + timedelta(seconds=duration_seconds)
        pair = {"3", "4"} & set(states)
        validators = {}
        if pair:
            guard = self._navigation_validator(trigger, pair, deadline)
            validators.update(dict.fromkeys(pair, guard))
        for lid in set(states) - pair:
            validators[lid] = self._navigation_validator(trigger, {lid}, deadline)
        return await self._overrides.apply_transit_override(
            states,
            validators=validators,
            deadline=deadline,
            duration_seconds=duration_seconds,
            transition_time=transition_time,
            trigger=trigger,
        )

    async def apply_desk_exit_override(
        self,
        states: dict[str, dict],
        duration_seconds: int = 4 * 3600,
        transition_time: int = 5,
    ) -> set[str]:
        """Brighten the kitchen pair when Anthony leaves the desk.

        Thin wrapper around ``apply_transit_override`` with the
        ``trigger="desk_exit_kitchen"`` label so light_adjustments rows are
        distinguishable from generic transit pulses. Default ``duration_seconds``
        is 4h (vs transit's 10min) because this override holds until
        ``DeskExitKitchenService`` sees Anthony back at the desk; the deadline
        is only a wedged-camera failsafe.
        """
        held = self._overrides.desk_exit_owns_pair()
        owned = await self.apply_transit_override(
            states,
            duration_seconds=duration_seconds,
            transition_time=transition_time,
            trigger="desk_exit_kitchen",
        )
        if held and not owned:
            # Failed/superseded repaint: the old brightness is no longer
            # authoritative. Ordinary reconciliation can repair the pair.
            await self._overrides.clear_transit_override(
                ["3", "4"], owner="desk_exit_kitchen", restore=False,
            )
        return owned

    async def clear_desk_exit_override(self, transition_time: int = 20) -> None:
        """Revert the kitchen pair back to the current mode's state.

        Thin alias for ``clear_transit_override`` scoped to the kitchen pair
        only — the desk-exit service never touches L1, so a service-wide
        clear could safely call the generic method, but this keeps the call
        sites symmetric with the apply method.
        """
        await self.clear_transit_override(
            light_ids=["3", "4"], transition_time=transition_time, owner="desk_exit_kitchen",
        )

    async def apply_corridor_override(
        self,
        states: dict[str, dict],
        duration_seconds: int = 600,
        transition_time: int = 15,
    ) -> set[str]:
        """Late-night corridor brighten — L1 + kitchen pair as a path-light unit.

        Sibling to ``apply_desk_exit_override``. Drives L1 (living-room
        floor lamp) plus L3/L4 (kitchen pendants) under a single override
        stamp with ``trigger="corridor"``. Called by
        ``DeskExitKitchenService`` when the period is ``late_night`` — at
        that hour the user might be heading to the kitchen OR the bathroom,
        and since neither camera sees the hallway we can't disambiguate.
        L1 spills warm light into the hallway from the living-room end;
        L3/L4 spill from the kitchen end. Together they cover both
        destinations.

        Default ``duration_seconds`` is 10min (vs desk_exit's 4h) because
        the corridor override is short-lived by design — Anthony either
        returns to the desk or the failsafe trips before then. ``states``
        is expected to include L1 plus optionally L3/L4 (the staged
        ramp-up calls this twice: once with L1 alone, once with the
        kitchen pair 2s later).
        """
        return await self.apply_transit_override(
            states,
            duration_seconds=duration_seconds,
            transition_time=transition_time,
            trigger="corridor",
        )

    async def clear_corridor_override(
        self,
        light_ids: Optional[list[str]] = None,
        transition_time: int = 30,
    ) -> None:
        """Revert corridor-overridden lights back to current mode state.

        Wraps ``clear_transit_override`` for the L1+kitchen set. Default
        scope is ``["1", "3", "4"]`` (whole corridor) — the service passes
        a subset for the sequenced wind-down (kitchen first at t=0, L1
        after a 10s linger).

        Note on ``transition_time``: ``clear_transit_override`` discards
        this parameter (API-compat shim) and lets ``_apply_mode`` use the
        mode-default transition speed for the revert. The kwarg is kept
        here for call-site symmetry with the apply path; the actual fade
        speed is driven by ``MODE_TRANSITION_TIME[current_mode]``
        (working=2s, relax=4s, etc.). At late_night this is typically a
        2–4s fade — close enough to the original 3s design intent that
        no caller-side override is needed.
        """
        _ = transition_time  # See docstring — passed for symmetry only.
        if light_ids is None:
            light_ids = ["1", "3", "4"]
        await self.clear_transit_override(
            light_ids=light_ids, transition_time=transition_time, owner="corridor",
        )

    async def clear_transit_override(
        self,
        light_ids: Optional[list[str]] = None,
        transition_time: int = 30,
        *,
        owner: str = "transit",
    ) -> None:
        """Remove transit overrides and revert the affected lights to the current mode.

        Args:
            light_ids: lights to clear. If None, clears all active transit overrides.
            transition_time: deciseconds for the revert (30 = 3s — fast-but-not-jarring).
        """
        await self._overrides.clear_transit_override(
            light_ids=light_ids, transition_time=transition_time, owner=owner,
        )

    # ------------------------------------------------------------------
    # Light state application
    # ------------------------------------------------------------------

    async def _reconcile_effect(
        self,
        desired: Optional[str | dict[str, Any]],
        intended_states: Optional[dict[str, dict]] = None,
        transitiontime: int | None = None,
    ) -> bool:
        """Safely establish targets, settle, then reconcile Hue effects."""
        return await self._effect_manager.reconcile(
            desired,
            establish_safety=lambda release_ids: (
                self._applicator.establish_effect_release(
                    intended_states,
                    transitiontime,
                    release_ids,
                )
            ),
        )

    async def establish_effect_release(
        self,
        intended_states: Optional[dict[str, dict]],
        transitiontime: int | None,
        release_light_ids: set[str],
    ) -> LightApplyResult:
        """Establish effect-release targets while the shared boundary is held."""
        return await self._applicator.establish_effect_release(
            intended_states,
            transitiontime,
            release_light_ids,
        )

    async def _compose_working_day_state(
        self,
        state: dict[str, dict[str, Any]],
        period: str,
        lighting_learner: Any,
    ) -> dict[str, dict[str, Any]]:
        """Compose the replay-shared Working/day branch without moving reads."""
        learner_overlay = None
        if lighting_learner:
            weather_for_overlay = self.current_weather_class or "any"
            zone_for_overlay, _ = self._current_zone_posture()
            learner_overlay = lighting_learner.get_overlay(
                "working",
                period,
                weather_for_overlay,
                zone=zone_for_overlay,
            )

        learner_stage = apply_working_learner_overlay(
            state,
            learner_overlay,
        )
        state = learner_stage.state
        ml_logger_ref = getattr(self, "_ml_logger", None)
        if learner_stage.learner_deltas and ml_logger_ref:
            await ml_logger_ref.log_decision(
                predicted_mode="working",
                confidence=None,
                decision_source="lighting_learner",
                factors={
                    "period": period,
                    "deltas": learner_stage.learner_deltas,
                },
                applied=True,
            )

        mode_brightness = self._mode_brightness.get("working", 1.0)
        state = apply_working_brightness(state, mode_brightness)

        lux_ema, lux_baseline = self._read_fresh_bedroom_lux()
        lux_weather_class = self._get_current_weather_condition()
        lux_stage = apply_working_lux(
            state,
            ema_lux=lux_ema,
            baseline_lux=lux_baseline,
            last_lux_multiplier=self._last_lux_multiplier,
            last_weather_class=self._last_weather_class,
            weather_class=lux_weather_class,
        )
        state = lux_stage.state
        self._last_lux_multiplier = lux_stage.last_lux_multiplier
        self._last_weather_class = lux_stage.last_weather_class

        functional_weather = self._get_current_weather_condition()
        learned_weather_ids: set[str] = set()
        if lighting_learner and functional_weather:
            try:
                learned_weather_ids = lighting_learner.has_weather_pref(
                    "working",
                    period,
                    functional_weather,
                )
            except Exception:
                learned_weather_ids = set()
        state = apply_working_functional_weather(
            state,
            period=period,
            weather_condition=functional_weather,
            learned_weather_light_ids=learned_weather_ids,
        )

        gaming_lux_ema, gaming_lux_baseline = self._read_fresh_camera_lux()
        gaming_weather = self._get_current_weather_condition()
        state = apply_working_gaming_surround_noop(
            state,
            period=period,
            weather_condition=gaming_weather,
            ema_lux=gaming_lux_ema,
            baseline_lux=gaming_lux_baseline,
            mode_brightness=mode_brightness,
        )

        zone, posture = self._current_zone_posture()
        bed_l1 = (
            getattr(self, "_bed_reclined_l1_night", None)
            or BED_RECLINED_L1_NIGHT_DEFAULT
        )
        state = apply_working_zone_posture(
            state,
            period=period,
            zone=zone,
            posture=posture,
            bed_reclined_l1_night=bed_l1,
        )

        if "working" not in WEATHER_SKIP_MODES:
            weather_adjust_condition = self._get_current_weather_condition()
            state = apply_working_weather_adjust(
                state,
                weather_adjust_condition,
            )

        comfort_zone = self._glass_ceiling_zone("working")
        state = apply_working_fixture_comfort(
            state,
            period=period,
            comfort_zone=comfort_zone,
        )
        return apply_working_post_sunset_warmth(state, period)

    def _compose_period_handoff(self, state, mode, period, now):
        """Ease compatible authored plans; existing owners still apply last.

        Cross-color-space and legacy Game Day plans retain established routing.
        No invented CT/HSB crossfade or new scene ownership is implied.
        """
        if mode not in {"general", "working", "watching", "gaming", "relax", "social", "cooking"}:
            return state
        # Gaming twilight has its own schedule-aware resolver. Never replace
        # its composed targets with the older activity-table daytime values.
        if mode == "gaming" and (period == "evening" or self._current_game):
            return state
        schedule = self._schedule_config.weekday if now.weekday() < 5 else self._schedule_config.weekend
        left, right, progress = None, None, None
        if period == "evening":
            try:
                weather = self._weather_service.get_cached() if self._weather_service else None
            except Exception:
                weather = None
            start = _calc_resolve_evening_start(
                self._schedule_config, now, sunset_ts=(weather or {}).get("sunset"),
            )
            elapsed = (now - start).total_seconds()
            if 0 <= elapsed < GENERAL_SUNSET_RAMP_MINUTES * 60:
                left, right, progress = "day", "evening", elapsed / (GENERAL_SUNSET_RAMP_MINUTES * 60)
        if period == "night":
            end = now.replace(hour=schedule.late_night_start_hour, minute=0, second=0, microsecond=0)
            remaining = (end - now).total_seconds()
            if 0 < remaining <= WINDDOWN_RAMP_MINUTES * 60:
                left, right, progress = "night", "late_night", 1 - remaining / (WINDDOWN_RAMP_MINUTES * 60)
        if left is None:
            return state
        left_state = _resolve_activity_state(mode, left)
        right_state = _resolve_activity_state(mode, right)
        result = {lid: dict(light) for lid, light in state.items()}
        skipped = []
        for lid in left_state.keys() & right_state.keys():
            a, b = dict(left_state[lid]), dict(right_state[lid])
            # An authored Off endpoint fades toward zero in the other endpoint's
            # color space. Explicit user Off remains owned by the applicator.
            if a.get("on") is False and b.get("on") is True:
                a = {**b, "on": False, "bri": 0}
            elif b.get("on") is False and a.get("on") is True:
                b = {**a, "on": False, "bri": 0}
            try:
                result.update(interpolate_gaming_state({lid: a}, {lid: b}, progress))
            except ValueError:
                skipped.append(lid)
        self.__dict__["_period_handoff_diagnostic"] = {
            "transition": f"{left}_to_{right}", "incompatible_lights": sorted(skipped),
        }
        return _enforce_post_sunset_ct_warmth(result, period)

    def _capture_mode_physical_validator(self):
        if self._manual_override:
            return None
        return self._capture_desk_physical_validator()

    def _capture_desk_physical_validator(self, *, manual_comfort=False):
        """Read-only final Desk fence, independent of Activity loss dwell.

        PresenceReading is immutable; identity is the originating source epoch.
        A refresh cannot extend an already composed plan's capture deadline.
        """
        if (self._manual_override and not manual_comfort) or self.effective_mode == "sleeping":
            return None
        from time import monotonic as native_monotonic
        capture_monotonic = native_monotonic()
        now = self._now()

        def confirms_desk(reading, at):
            return (
                reading is not None and reading.source == "desktop"
                and reading.face_present is True and reading.zone == "desk"
                and reading.detection_source in {None, "face"}
                and -2.0 <= self._physical_context_reading_age(reading, at)
                <= PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS
            )

        desktop = self._physical_context_source_reading("desktop")
        qualified = confirms_desk(desktop, now)
        # Only raw owner publication is synchronized here. Clock sampling and
        # loop-only effective-mode/process policy stay outside the source gate.
        from contextlib import nullcontext

        presence = self.__dict__.get("_presence_fusion")
        gate = getattr(presence, "physical_source_acceptance_gate", None)
        with gate() if gate is not None else nullcontext():
            desk_owner = self._desk_activity_owner
            desk_owner_generation = self.__dict__.get("_desk_owner_generation", 0)

        owns_desk = desk_owner == (
            self._mode_transition_revision, self._current_mode, self._mode_source_key,
        )
        if not qualified and not owns_desk:
            return None
        deadline = (desktop.captured_at + timedelta(
            seconds=PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS,
        )) if qualified else now

        origin = (self._mode_transition_revision, self.effective_mode)

        def same_desk(current_now, frame_guard):
            current = self._physical_context_source_reading("desktop")
            if frame_guard is None:
                return current is desktop
            # The linked lamp can prove continuity for power-free color,
            # an ACK or a missed activation. Every On still needs its own
            # strict camera receipt. Never extend the original wall cutoff.
            return self._presence_fusion is presence and (
                current is desktop or (
                    confirms_desk(current, current_now)
                    and current.captured_at > desktop.captured_at
                    and frame_guard.pin_frame_refresh(original_guard, current)
                )
            )

        def valid(*, frame_guard=None):
            current_now = self._now()
            return bool(
                qualified and current_now <= deadline
                and origin == (self._mode_transition_revision, self.effective_mode)
                and self.__dict__.get("_desk_owner_generation", 0) == desk_owner_generation
                and (not owns_desk or self._desk_activity_owner is desk_owner)
                and same_desk(current_now, frame_guard)
                and (self._manual_comfort_physical_ok() if manual_comfort else
                     self._resolve_desk_process_authority(
                         current_now, DeskAuthorityState(),
                     ).disposition == "desk")
            )
        # V1 and V2 effects reuse the original primitive source-gated commit.
        # Native scene scope remains unresolved and Desk recall fails closed.
        from backend.services.lighting_authority import DeskAcceptanceGuard
        from backend.services.presence_fusion import PresenceFusion
        latitude = self._physical_context_source_reading("latitude")
        conflict_not_after = None
        if (
            qualified and latitude is not None and latitude.source == "latitude"
            and latitude.zone in {"couch", "bed"}
            and PresenceFusion._is_strongly_present(latitude)
            and self._physical_context_reading_age(latitude, now)
            <= PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS
        ):
            # Future-ineligible opposing evidence becomes eligible at age -2s.
            # Anchor before wall-clock sampling so elapsed capture/lock time
            # cannot extend permission. Already eligible conflicts fail closed.
            # Expired, weak and unrelated evidence cannot acquire authority
            # merely through elapsed time and must not shorten this plan.
            conflict_not_after = capture_monotonic + max(
                0.0, (latitude.captured_at - now).total_seconds() - 2.0,
            )
        original_guard = DeskAcceptanceGuard(
            self, presence, capture_monotonic + (deadline - now).total_seconds(),
            conflict_not_after=conflict_not_after,
            source_readings=(("desktop", desktop), ("latitude", latitude)),
        ) if presence is not None and qualified else None
        valid.acceptance_guard = original_guard
        valid.desk_deadline = deadline
        valid.effect_state = self.__dict__.get("_state")

        def effect_eligible(light_id, operation):
            # Loop-only policy, never invoked under the raw source gate.
            if (
                not self._enabled or self._manual_override or self.is_dnd_active()
                or self._away_hold or self._host_return_hold or self._external_off_detected
                or self.effective_mode == "sleeping" or self.house_state != "home"
                or self.__dict__.get("_active_scene_override_key") is not None
            ):
                return False
            if operation == "release":
                return True  # Safety may deliberately reapply authoritative holds.
            # The composed Gaming marker persists until replacement succeeds.
            # Only safety-established cleanup can cross it; starts and direct
            # unestablished releases must preserve this stronger scene owner.
            if (self.__dict__.get("_gaming_scene_override") is not None
                or operation not in {"start", "strict_release"}):
                return False
            boundary = self.__dict__.get("_transition_boundary")
            sync = self.__dict__.get("_screen_sync")
            if sync is not None:
                # A legacy/unbound owner cannot prove intent fencing. Do not
                # rely on a checkpoint issued while that owner already held.
                if (boundary is None
                    or getattr(sync, "_transition_boundary", None) is not boundary
                    or not callable(getattr(sync, "fresh_owned_light_ids", None))):
                    return False
                if light_id in sync.fresh_owned_light_ids():
                    return False
            if any(not callable(getattr(owner, "set_lighting_authority_notifier", None))
                   or not callable(getattr(owner, "owned_light_targets", None))
                   for owner in self._active_external_light_owners()):
                return False
            return light_id not in self._protected_light_ids()

        valid.effect_eligible = effect_eligible
        return valid

    def _watching_context_receipts(self, at_desk: bool) -> dict:
        """Veto stale ordinary L2 output without granting the short Desk fill."""
        from time import monotonic
        from backend.services.lighting_authority import DeskAcceptanceGuard
        from backend.services.presence_fusion import DEFAULT_FRESHNESS_S, PresenceFusion

        presence = self._presence_fusion
        if not isinstance(presence, PresenceFusion):
            return {}
        # Only the ordinary Desk lift has an age deadline. In both directions
        # the original source generation must survive final worker acceptance.
        desktop = presence.get_source_reading("desktop")
        deadline = float("inf")
        if at_desk and desktop is not None:
            deadline = monotonic() + DEFAULT_FRESHNESS_S - self._physical_context_reading_age(
                desktop, self._now().astimezone(timezone.utc),
            )
        return {"2": DeskAcceptanceGuard(
            self, presence, deadline, source_readings=(("desktop", desktop),),
        )}

    def _capture_mode_apply(self, *, owner_off_mode=None, skip_accent=False):
        """Never apply a pending intent to a subsequently enrolled lamp."""
        fixture = self._bedroom_gradient.fixture

        async def apply(mode, **options):
            if skip_accent or fixture is not self._bedroom_gradient.fixture:
                options["skip_accent"] = True
            elif fixture is not None and owner_off_mode is not None and mode == owner_off_mode:
                options["owner_accent_off"] = True
            await self._apply_mode(mode, **options)

        return apply

    async def _apply_mode(
        self, mode: str, *, force_resend: bool = False, watching_refresh: bool | None = None,
        skip_accent: bool = False, owner_accent_off: bool = False, scheduled_desk_only=False,
    ) -> None:
        """Fence delegated static-mode Hue writes to their originating owner.

        The async task-scoped token follows existing _apply_state and effect
        delegation to the canonical Hue chokepoint. Other writers (explicit
        manual, ScreenSync, protected transitions) retain their own leases.
        """
        effective = self.effective_mode
        requested = "general" if mode == "idle" else mode
        if requested != effective:
            logger.debug("Rejected stale mode apply: requested=%s owner=%s", mode, effective)
            return
        owner = (self._mode_transition_revision, effective)
        inherited = mode_apply_epoch.get()
        if inherited is not None and inherited != owner:
            logger.debug("Rejected superseded reapply owner")
            return
        # Nested reapply inherits the original capture; it cannot refresh stale
        # evidence after an await by adopting the latest source owner.
        physical = mode_physical_validator.get()
        if inherited is None:
            physical = self._capture_mode_physical_validator()
        authority = self._transition_boundary.authority
        gaming_token = None
        if mode == "gaming":
            if physical is not None and not physical():
                return
            gaming_token = authority.begin_gaming_apply()
        # First activation, camera refresh and recurring heartbeats share
        # the same context check. Never replace a stricter physical receipt.
        watching_token = None
        desk_lift_guard = None
        receipts = {}
        if watching_refresh is None:
            watching_refresh = not self._manual_override
        if inherited is None and mode == "watching":
            at_desk = self._current_zone_posture()[0] == "desk"
            if physical is None:
                captured = self._watching_context_receipts(at_desk)
                if watching_refresh or at_desk:
                    receipts = captured
                else:
                    # A direct non-Desk choice owns its ordinary dimming.
                    # Only a later Desk lift needs the original L2 veto.
                    desk_lift_guard = captured.get("2")
            if watching_refresh:
                watching_token = self._watching_plan_at_desk.set(at_desk)
        token = mode_apply_epoch.set(owner)
        accent_token = mode_accent_lease.set(None)
        physical_token = mode_physical_validator.set(physical)
        receipt_token = mode_light_receipts.set(receipts) if inherited is None else None
        try:
            await self._apply_mode_under_owner(
                mode, force_resend=force_resend, desk_lift_guard=desk_lift_guard,
                skip_accent=skip_accent, owner_accent_off=owner_accent_off,
                scheduled_desk_only=scheduled_desk_only,
            )
        finally:
            if gaming_token is not None:
                authority.end_gaming_apply(gaming_token)
            if watching_token is not None:
                self._watching_plan_at_desk.reset(watching_token)
            if receipt_token is not None:
                mode_light_receipts.reset(receipt_token)
            mode_physical_validator.reset(physical_token)
            mode_accent_lease.reset(accent_token)
            mode_apply_epoch.reset(token)

    async def _apply_mode_under_owner(
        self, mode: str, *, force_resend: bool = False, desk_lift_guard=None,
        skip_accent=False, owner_accent_off=False, scheduled_desk_only=False,
    ) -> None:
        """Apply light state for a given mode.

        Args:
            mode: The mode whose lighting to apply.
            force_resend: When True, clear the per-light dedup cache so every
                light gets re-written to the bridge. Set this on actual mode
                transitions (the previous mode may have used HSB while the new
                one uses CT, an effect was running, manual overrides were
                released, etc. — any of which can leave the bridge state out
                of sync with the cache). Leave False on periodic reapply
                ticks so dedup can no-op when nothing changed.
        """
        # Keep the wrapper's originating intent across every awaited apply.
        # Reading a fresh epoch on completion would let same-mode ABA win.
        owner = mode_apply_epoch.get()

        physical = mode_physical_validator.get()
        authority = self._transition_boundary.authority
        if mode == "gaming" and (
            owner is None or owner != (self._mode_transition_revision, self.effective_mode)
            or (physical is not None and not physical())
            or not authority.gaming_scope_current()
        ):
            return

        def owner_is_current() -> bool:
            return (
                owner is not None
                and owner == (self._mode_transition_revision, self.effective_mode)
                and (physical is None or physical())
                and authority.gaming_scope_current()
            )

        if mode != "gaming" and self._screen_sync is not None:
            clear_gaming = getattr(
                self._screen_sync, "clear_accepted_gaming_state", None,
            )
            if callable(clear_gaming):
                clear_gaming()

        # Away/external-off CHOKEPOINT: while the apartment is suppressed,
        # NO path may actuate lights — not just run_loop (gated upstream)
        # but the side doors live testing found 2026-06-10: the transit/
        # desk-exit clear-revert (reapply_mode), scheduled routines, and
        # any future caller. Paths that legitimately re-light clear the
        # flag FIRST (signal_presence on arrive/camera; user override in
        # set_manual_override).
        if self._external_off_detected:
            logger.debug(
                "_apply_mode(%s) skipped — away/external-off suppressed", mode,
            )
            return

        # Cancel any in-progress sleep fade if switching to an active mode
        if mode != "sleeping" and self._sleep_fade_task and not self._sleep_fade_task.done():
            self._sleep_fade_task.cancel()
            self._sleep_fade_task = None
            logger.info("Sleep fade cancelled — activity resumed")

        # Screen sync no longer has a start/stop loop — colors arrive via
        # POST /api/automation/screen-color and are gated by SCREEN_SYNC_MODES
        # at the route handler. No engine-side action needed when modes change.

        # Capture one local timestamp for every clock-dependent decision in
        # this mode application. Period/effect selection, the watching-asleep
        # guard, and wind-down interpolation must not observe different clocks.
        now = self._now()
        period = self._get_time_period(now)

        # No await before planning. Normal modes release any previous
        # six-lamp scene marker synchronously before capturing a new lease.
        original_period = period
        scheduled = self._scheduled_game_lighting()
        if scheduled and (
            self._scheduled_desk_celebrations or not self._enabled or self.is_dnd_active()
            or self._away_hold or self._host_return_hold or self.house_state != "home"
            or self._current_mode == "sleeping"
        ):
            return
        desk_mode = self.scheduled_desk_mode() if scheduled else None
        desk_physical = None
        if desk_mode is not None:
            desk_physical = self._capture_desk_physical_validator(manual_comfort=True)
            if not (desk_physical and desk_physical() and desk_physical.acceptance_guard):
                return
            # Bound both the support lamps and any lux-derived L2 receipt
            # by the original process report, camera and period.
            desk_physical.acceptance_guard = self._bedroom_gradient._bounded_guard(desk_physical, period)
        desk_key = self._scheduled_desk_key(desk_mode)
        pending_desk = None

        def plan_accent():
            if not skip_accent:
                return self._bedroom_gradient.plan(
                    desk_mode or mode, original_period, desk_physical or physical,
                    owner_accent_off=owner_accent_off,
                )

        # Determine what effect should be active for this mode+period.
        # IMPORTANT: don't stop the current effect yet. Stopping an active
        # effect before the new brightness target is on the bridge causes the
        # bridge to reset brightness to 100%, producing the visible "pop" on
        # mode change. We reconcile effects at the END of this function, after
        # _apply_state (or scene activation) has established the new target.
        desired_effect = self._get_desired_effect(mode, period)
        pre_transition_targets = {
            light_id: target.copy()
            for light_id, target in self._last_applied_per_light.items()
        }

        # On a true mode transition, the previous mode may have used HSB
        # while this one uses CT, an effect may have been running and changed
        # bridge state, or manual overrides may have just been released —
        # any of which can leave the cache stale. Periodic reapply ticks
        # don't have those concerns and rely on dedup to no-op cleanly.
        if force_resend:
            self._invalidate_dedup_cache()

        # Sleep mode: establish the dim target and release any active effect as
        # one serialized transition, then continue the existing fade to off.
        # Stopping an active effect before setting a brightness target pops the
        # bridge to 100% (same root cause as the mode-change flash documented
        # in _reconcile_effect).
        if mode == "sleeping":
            if self._sleep_fade_task and not self._sleep_fade_task.done():
                return  # Fade already in progress

            bedroom = plan_accent()
            # Apply dim initial target — deep ember at bri=20. 1s snap so the
            # first thing Anthony sees (already in bed) is sleep-friendly.
            initial_state = {"on": True, "bri": 20, "hue": 5000, "sat": 254}
            self._invalidate_dedup_cache()
            if self._effect_manager.needs_reconcile(desired_effect):
                release_targets = {
                    light_id: initial_state.copy()
                    for light_id in self._effect_manager.release_light_ids()
                }
                released = await self._reconcile_effect(
                    desired_effect,
                    intended_states=release_targets,
                    transitiontime=10,
                )
                if not released:
                    logger.warning(
                        "Sleep transition aborted: effect release safety failed",
                    )
                    return
            else:
                # No effect release is needed, but preserve the prior visible
                # dim step using its acknowledged Hue transition deadline.
                applied = await self._apply_state(initial_state, transitiontime=10)
                await self._transition_boundary.wait_for_settle(applied.successful)

            self._sleep_fade_task = asyncio.create_task(self._sleep_fade())
            if bedroom is not None:
                await bedroom()
            return

        # Social mode: route through party sub-mode system (handles own effects)
        if mode == "social":
            bedroom = plan_accent()
            applied = await self._apply_social_style()
            if bedroom is not None and applied is not False:
                await bedroom()
            return

        # Check for scene override (user-mapped Hue scene for this mode+time)
        # Asleep-in-bed gate for watching mode: hold the night state past
        # wake_hour when the user appears to still be asleep. The 2026-05-15
        # incident saw watching mode's late_night→day transition jump L2/L5
        # from bri≈20 to bri=91 at 06:00:06 while the user was still in bed.
        # Scoped to watching only — no other mode has the "user fell asleep
        # with this mode active" pathology that needs this guard.
        # `_resolve_activity_state` for watching has no late_night key, so
        # "night" is the explicit dim-but-not-late-night state we want.
        if (
            mode == "watching"
            and period == "day"
            and self._is_likely_still_asleep(now)
        ):
            logger.info(
                "Watching mode holding night state past wake_hour — "
                "user likely still asleep (bed+reclined observed at %s)",
                self._last_bed_reclined_during_watching_at,
            )
            period = "night"
        override_scene = self._scene_overrides.get(mode, {}).get(period)
        self._active_scene_override_key = None
        self._gaming_scene_transition_pending = False
        bedroom = plan_accent()
        atmosphere_plan = (
            await self._plan_living_room_atmosphere(
                period=period,
                scene_override_active=override_scene is not None,
            )
            if mode == "relax"
            else None
        )
        if atmosphere_plan is not None and atmosphere_plan.should_apply:
            desired_effect = preserve_atmosphere_effect_scope(desired_effect)
        if override_scene and self._hue_v2 and self._hue_v2.connected:
            source = self._scene_override_sources.get(mode, {}).get(period, "bridge")
            override_applied = False
            failure_reason: str | None = None
            if mode == "gaming":
                self._gaming_scene_transition_pending = True
            try:
                owners_released = (
                    mode != "gaming"
                    or await self._release_external_owners_for_scene()
                )
            except asyncio.CancelledError:
                if mode == "gaming" and owner_is_current():
                    self._gaming_scene_transition_pending = False
                raise
            except Exception:
                if mode == "gaming" and owner_is_current():
                    self._gaming_scene_transition_pending = False
                raise
            if not owner_is_current():
                return
            if not owners_released:
                self._gaming_scene_transition_pending = False
                logger.warning(
                    "Gaming scene activation deferred: external owner release failed",
                )
                return
            try:
                if source == "bridge":
                    async def activate_native_override() -> bool:
                        return await self._hue_v2.activate_scene(override_scene)

                    override_applied = await self._effect_manager.replace_with_action(
                        activate_native_override,
                        establish_safety=lambda release_ids: (
                            self.establish_effect_release(
                                pre_transition_targets or None,
                                MODE_TRANSITION_TIME.get(mode),
                                release_ids,
                            )
                        ),
                        desired=desired_effect,
                    )
                    logger.info(
                        "Applied scene override for %s/%s: %s",
                        mode, period, override_scene,
                    )
                elif source == "preset":
                    from backend.api.routes.scenes import SCENE_PRESETS
                    preset = SCENE_PRESETS.get(override_scene)
                    if preset:
                        normalized = {
                            str(light_id): light_state.copy()
                            for light_id, light_state in preset["lights"].items()
                        }

                        async def preset_ready() -> bool:
                            return True

                        override_applied = (
                            await self._effect_manager.replace_with_action(
                                preset_ready,
                                establish_safety=lambda release_ids: (
                                    self.establish_effect_release(
                                        normalized,
                                        MODE_TRANSITION_TIME.get(mode),
                                        release_ids,
                                    )
                                ),
                                desired=desired_effect,
                            )
                        )
                    else:
                        failure_reason = f"preset '{override_scene}' not in SCENE_PRESETS"
            except asyncio.CancelledError:
                if mode == "gaming" and owner_is_current():
                    self._gaming_scene_transition_pending = False
                raise
            except Exception as e:
                failure_reason = f"{type(e).__name__}: {e}"
                logger.error(
                    "Scene override failed for %s/%s (%s): %s",
                    mode, period, override_scene, e,
                    exc_info=True,
                )

            if not owner_is_current():
                return

            # No await occurs between clearing this latch and recording a
            # successful scene marker below, so another coroutine cannot enter
            # the release -> accepted-scene gap.  Failures intentionally reopen
            # ordinary Gaming ownership before the fallback composition awaits.
            if mode == "gaming":
                self._gaming_scene_transition_pending = False

            if override_applied:
                self._active_scene_override_key = (mode, period, override_scene, source)
                if mode == "gaming":
                    if self._screen_sync is not None:
                        supersede = getattr(
                            self._screen_sync, "supersede_light", None,
                        )
                        if callable(supersede):
                            for light_id in self._screen_sync.target_lights:
                                supersede(light_id)
                        clear_gaming = getattr(
                            self._screen_sync, "clear_accepted_gaming_state", None,
                        )
                        if callable(clear_gaming):
                            clear_gaming()
                    self._current_gaming_resolution = None
                    self._gaming_plan_changed = False
                    self._last_gaming_transition_reason = "scene_override"
                    self._gaming_scene_override = {
                        "requested_game": self._current_game,
                        "selected_profile": None,
                        "schedule_type": self._gaming_schedule_type(now),
                        "period": period,
                        "selected_variant": None,
                        "fallback_reason": "explicit_scene_override",
                        "legacy_daytime_exception": False,
                        "transition_reason": "scene_override",
                        "current_plan_differs_from_previous": False,
                    }
                return

            # Both paths failed — notify the frontend and fall through to the
            # hardcoded ACTIVITY_LIGHT_STATES path below so lights don't stay
            # in their prior state silently.
            await self._ws_manager.broadcast("scene_failed", {
                "mode": mode,
                "time_period": period,
                "scene_id": override_scene,
                "source": source,
                "reason": failure_reason or "unknown",
            })
            if not owner_is_current():
                return
            logger.warning(
                "Falling back to ACTIVITY_LIGHT_STATES for %s/%s after scene override failure",
                mode, period,
            )

        # A native scene changes bridge state without making the ordinary
        # per-light cache authoritative.  When its mapping disappears, take
        # one bounded bridge snapshot for a safe composed release, then force
        # a real reconcile rather than deduplicating against pre-scene state.
        gaming_scene_released = bool(
            mode == "gaming"
            and override_scene is None
            and self._gaming_scene_override is not None
        )
        scene_release_baseline: dict[str, dict[str, Any]] = {}
        if gaming_scene_released:
            scene_release_baseline = await self._read_scene_release_baseline()
            if not owner_is_current():
                return
            self._invalidate_dedup_cache()

        # Gaming has one production composition path. The pure resolver owns
        # generic/profile selection; the established engine pipeline below
        # still owns context overlays, protected lights, effects and dedup.
        game = self._current_game

        async def compose_targets(mode, mode_states, *, desk_pair=False):
            gaming_resolution: Optional[GamingResolution] = None
            gaming_scheduled_interpolation = False
            gaming_twilight_progress = None
            if mode == "gaming":
                gaming_context = GamingContext(
                    game_slug=game,
                    schedule_type=self._gaming_schedule_type(now),
                    period=period,
                )
                gaming_resolution = resolve_gaming_lighting(gaming_context)
                state = {
                    light_id: light.copy()
                    for light_id, light in gaming_resolution.state.items()
                }
                # Generic (including unknown-game fallback) stays functional
                # at early sunset. Use the same schedule-aware daytime
                # resolver as the actual preceding Gaming period.
                twilight = self._twilight_progress(period, now)
                if (
                    twilight is not None
                    and gaming_resolution.selected_profile.game_slug is None
                ):
                    daytime = resolve_gaming_lighting(
                        GamingContext(
                            game_slug=game,
                            schedule_type=gaming_context.schedule_type,
                            period="day",
                        )
                    )
                    if daytime.selected_profile.game_slug is None:
                        state = compose_generic_gaming_twilight(
                            daytime.state, state, twilight,
                        )
                        gaming_twilight_progress = twilight
                        gaming_scheduled_interpolation = True
                # Preserve the existing gradual evening→night evolution. The
                # helper refuses CT↔HSB intermediate targets, so a future
                # incompatible profile simply takes the explicit phased path
                # below rather than issuing an invalid mixed-color command.
                schedule = (
                    self._schedule_config.weekday
                    if now.weekday() < 5
                    else self._schedule_config.weekend
                )
                winddown_total = schedule.winddown_start_hour * 60
                current_total = now.hour * 60 + now.minute
                minutes_until_winddown = winddown_total - current_total
                if (
                    period == "evening"
                    and 0 < minutes_until_winddown <= WINDDOWN_RAMP_MINUTES
                ):
                    progress = (
                        WINDDOWN_RAMP_MINUTES - minutes_until_winddown
                    ) / WINDDOWN_RAMP_MINUTES
                    night_resolution = resolve_gaming_lighting(
                        GamingContext(
                            game_slug=game,
                            schedule_type=gaming_context.schedule_type,
                            period="night",
                        )
                    )
                    if gaming_resolution.legacy_daytime_exception:
                        # Rust remains exact legacy output in this commit,
                        # including its established after-dark ramp.
                        state = _lerp_light_state(
                            state, night_resolution.state, progress,
                        )
                        gaming_scheduled_interpolation = True
                    else:
                        try:
                            state = interpolate_gaming_state(
                                state, night_resolution.state, progress,
                            )
                            gaming_scheduled_interpolation = True
                        except ValueError:
                            # Keep CT functional fixtures in their current
                            # color space while easing brightness toward the
                            # night target. The acknowledged phase handler
                            # still owns actual CT/HSB changes at night.
                            if gaming_resolution.selected_profile.game_slug is None:
                                for lid, light in state.items():
                                    target = night_resolution.state[lid]
                                    try:
                                        state[lid] = interpolate_gaming_state(
                                            {lid: light}, {lid: target}, progress,
                                        )[lid]
                                    except ValueError:
                                        if "bri" in light and "bri" in target:
                                            state[lid] = {
                                                **light,
                                                "bri": int(light["bri"] + (
                                                    target["bri"] - light["bri"]
                                                ) * progress),
                                            }
                                gaming_scheduled_interpolation = True
            elif "day" in mode_states:
                # Time-aware mode: blend evening → night during the 30-min ramp window
                schedule = (
                    self._schedule_config.weekday
                    if now.weekday() < 5
                    else self._schedule_config.weekend
                )
                winddown_total = schedule.winddown_start_hour * 60
                current_total = now.hour * 60 + now.minute
                minutes_until_winddown = winddown_total - current_total

                if (
                    period == "evening"
                    and 0 < minutes_until_winddown <= WINDDOWN_RAMP_MINUTES
                ):
                    progress = (WINDDOWN_RAMP_MINUTES - minutes_until_winddown) / WINDDOWN_RAMP_MINUTES
                    evening_state = _resolve_activity_state(mode, "evening", game)
                    night_state = _resolve_activity_state(mode, "night", game)
                    state = _lerp_light_state(evening_state, night_state, progress)
                else:
                    state = _resolve_activity_state(mode, period, game)
            else:
                state = _resolve_activity_state(mode, period, game)

            state = self._compose_period_handoff(state, mode, period, now)

            atmosphere_active = bool(
                atmosphere_plan is not None and atmosphere_plan.should_apply
            )
            # The curator owns only its bounded L1/L3/L4/L6 overlay. The ordinary
            # pipeline still owns global brightness, environmental processing,
            # protected-light gates, dedup, and Hue application.
            if atmosphere_active:
                state = merge_living_room_atmosphere(
                    state,
                    atmosphere_plan.palette,
                )

            # Apply learned lighting preferences as overlay (ML Phase 1).
            # Learned values replace hardcoded defaults per-light, per-property.
            # Weather class threaded in (Layer 4) so the overlay picks the
            # weather-specific bucket when one exists, otherwise falls back
            # to the "any" baseline.
            lighting_learner = getattr(self, "_lighting_learner", None)
            working_day_composed = bool(
                mode == "working"
                and period == "day"
                and override_scene is None
                and desired_effect is None
                and self._effect_manager.active_name is None
            )
            if working_day_composed:
                state = await self._compose_working_day_state(
                    state,
                    period,
                    lighting_learner,
                )
            if (
                lighting_learner
                and mode != "gaming"
                and not working_day_composed
            ):
                # Lighting preferences are learned with the concrete learner
                # weather taxonomy (including neutral ``clear``), not the
                # lighting-effects classifier where ordinary clear is None.
                weather_for_overlay = self.current_weather_class or "any"
                zone_for_overlay, _ = self._current_zone_posture()
                overlay = lighting_learner.get_overlay(
                    mode, period, weather_for_overlay, zone=zone_for_overlay,
                )
                if overlay:
                    deltas: dict[str, dict] = {}
                    for light_id, prefs in overlay.items():
                        if desk_pair and light_id not in {"2", "5"}:
                            continue
                        if light_id in state:
                            # Per-light Relax learning describes the ordinary
                            # palette. Do not let it replace curator-owned
                            # atmosphere identity; L2/L5 remain learner-owned.
                            if (
                                atmosphere_active
                                and light_id in LIVING_ROOM_ATMOSPHERE_LIGHT_IDS
                            ):
                                continue
                            pre = state[light_id]
                            # Only fields the overlay actually changed (pre
                            # value differs from the overlay value) count —
                            # avoids logging no-op merges.
                            light_deltas = {
                                k: {"before": pre.get(k), "after": v}
                                for k, v in prefs.items()
                                if pre.get(k) != v
                            }
                            if light_deltas:
                                deltas[light_id] = light_deltas
                            state[light_id] = {**pre, **prefs}
                    ml_logger_ref = getattr(self, "_ml_logger", None)
                    if deltas and ml_logger_ref:
                        await ml_logger_ref.log_decision(
                            predicted_mode=mode,
                            confidence=None,
                            decision_source="lighting_learner",
                            factors={
                                "period": period,
                                "deltas": deltas,
                            },
                            applied=True,
                        )

            if not working_day_composed:
                state = self._apply_brightness_multiplier(state, mode)
            atmosphere_brightness_basis = (
                {
                    light_id: state[light_id].copy()
                    for light_id in LIVING_ROOM_ATMOSPHERE_LIGHT_IDS
                    if light_id in state
                }
                if atmosphere_active
                else None
            )
            if not working_day_composed:
                state = self._apply_lux_multiplier(state, mode)
            if not working_day_composed:
                # Preserve the day weather/lux contribution at the exact
                # sunset boundary; ease it out with the authored CT ramp.
                # Both endpoints use the same ordinary owner-aware pipeline.
                if gaming_twilight_progress is not None:
                    day_weather = self._functional_weather_brightness(state, mode, "day")
                    day_weather = self._gaming_day_surround_brightness(day_weather, mode, "day")
                    evening_weather = self._functional_weather_brightness(state, mode, period)
                    state = compose_generic_gaming_twilight(
                        day_weather, evening_weather, gaming_twilight_progress,
                    )
                else:
                    state = self._functional_weather_brightness(state, mode, period)
                    state = self._gaming_day_surround_brightness(state, mode, period)
            if not working_day_composed:
                before_zone = state
                state = self._apply_zone_overlay(state, mode, period, now=now)
                # Only Watching at Desk can raise L2 in this overlay.
                if desk_lift_guard is not None and (
                    state.get("2", {}).get("bri", 0) > before_zone.get("2", {}).get("bri", 0)
                ):
                    mode_light_receipts.get().setdefault("2", desk_lift_guard)
            if (
                not working_day_composed
                and mode not in WEATHER_SKIP_MODES
            ):
                state = self._weather_adjust(state)
            gaming_frame_l2_bri = state.get("2", {}).get("bri")
            if not working_day_composed:
                state = self._compose_desk_camera_fill(
                    state, mode, period, now=now, desk_lift_guard=desk_lift_guard,
                )
                comfort_zone = self._glass_ceiling_zone(mode)
                state = _enforce_fixture_comfort_invariants(
                    state, mode, period, comfort_zone,
                )
            if atmosphere_brightness_basis is not None:
                state = bound_living_room_atmosphere_brightness(
                    state,
                    atmosphere_brightness_basis,
                    period,
                )
            if not working_day_composed:
                state = _enforce_post_sunset_ct_warmth(state, period)
            return state, gaming_resolution, gaming_scheduled_interpolation, gaming_frame_l2_bri, atmosphere_active

        mode_states = {"day": {}} if mode == "gaming" else _get_mode_state_table(mode, game)
        if mode_states is not None:
            (state, gaming_resolution, gaming_scheduled_interpolation,
             gaming_frame_l2_bri, atmosphere_active) = await compose_targets(mode, mode_states)
            self._warm_automatic_kitchen(
                state, mode,
                gaming_resolution.selected_profile.game_slug if gaming_resolution else None,
            )
            if desk_mode is not None:
                # Reuse the normal profiles, twilight, lux and fixture limits,
                # without publishing an apartment-wide Gaming/Watching owner.
                if not desk_physical() or self.scheduled_desk_mode() != desk_mode:
                    return
                receipts = mode_light_receipts.get()
                receipts.update({lid: desk_physical.acceptance_guard for lid in ("2", "5")})
                token = mode_physical_validator.set(desk_physical)
                try:
                    table = _get_mode_state_table(desk_mode, game)
                    media, *_ = await compose_targets(desk_mode, table, desk_pair=True)
                finally:
                    mode_physical_validator.reset(token)
                for lid in ("2", "5"):
                    state[lid] = media[lid]
            if scheduled:
                if (not owner_is_current() or self._scheduled_desk_celebrations
                        or self._scheduled_desk_key(self.scheduled_desk_mode()) != desk_key):
                    return
                if scheduled_desk_only:
                    state = {lid: state[lid] for lid in ("2", "5")}
                if (desk_mode or self._scheduled_desk_target is not None) and (
                    not skip_accent or self.bedroom_gradient_binding is None
                ):
                    # L2/L5 may already be applied when a camera change vetoes
                    # the accent. A later observation must reconcile that partial
                    # handoff, even if it returns to the previous activity.
                    pending_desk = self._scheduled_desk_target = object()
            if self._screen_sync is not None:
                prepare = getattr(self._screen_sync, "prepare_watching_state", None)
                prime = getattr(self._screen_sync, "prime_from_mode_state", None)
                if mode == "watching" and callable(prepare):
                    # A preference lookup may have yielded to a newer session.
                    if owner != (self._mode_transition_revision, self.effective_mode):
                        return
                    zone, posture = self._current_zone_posture()
                    state = prepare(state, period, zone, posture, owner, self)
                elif prime is not None:
                    prime(mode, period, state)
            gaming_plan: Optional[_GamingPlanSnapshot] = None
            gaming_transition_reason: Optional[str] = None
            accepted_plan_changed = False
            handoff_baseline = {
                **pre_transition_targets,
                **self._gaming_handoff_retry_baseline,
                **scene_release_baseline,
            }
            if gaming_resolution is not None:
                gaming_plan = _GamingPlanSnapshot.from_resolution(gaming_resolution)
                gaming_transition_reason = self._classify_gaming_transition(
                    gaming_plan,
                    state,
                    scheduled_interpolation=gaming_scheduled_interpolation,
                    scene_released=gaming_scene_released,
                )
                accepted_plan_changed = (
                    self._last_gaming_target is None
                    or state != self._last_gaming_target
                )
            tt = (
                GAMING_TRANSITION_TIME[gaming_transition_reason]
                if gaming_transition_reason is not None
                else ATMOSPHERE_TRANSITION_TIME
                if atmosphere_plan is not None
                and atmosphere_plan.should_apply
                else MODE_TRANSITION_TIME.get(mode)
            )
            crosses_color_space = bool(
                gaming_transition_reason is not None
                and self._gaming_crossing_light_ids(state, handoff_baseline)
            )
            # Prepare the replay baseline before any awaited physical apply.
            # A failed plan must not leave changed old targets replayable, even
            # if the failure is on a different fixture. Do not revoke a stronger
            # physical owner; the ordinary applicator still decides what to skip.
            frame_state = state
            continuing_edges = set()

            def active_edges():
                sync = self._screen_sync
                candidates = getattr(sync, "continuing_gaming_edges", None)
                if not callable(candidates):
                    return set()
                lids = candidates(frame_state)
                if not isinstance(lids, set) or not lids:
                    return set()
                return (lids & sync.fresh_owned_light_ids()) - self._protected_light_ids(
                    include_screen_sync=False,
                )

            if gaming_plan is not None and self._screen_sync is not None:
                if not owner_is_current():
                    return
                l2 = state.get("2", {})
                if (isinstance(gaming_frame_l2_bri, (int, float))
                        and l2.get("bri", 0) > gaming_frame_l2_bri):
                    frame_state = {**state, "2": {**l2, "bri": gaming_frame_l2_bri}}
                suspend = getattr(self._screen_sync, "suspend_changed_gaming_targets", None)
                if callable(suspend):
                    continuing_edges = active_edges()
                    suspend(frame_state, protected=self._protected_light_ids() - continuing_edges)
            effect_reconcile_needed = self._effect_manager.needs_reconcile(desired_effect)
            if effect_reconcile_needed:
                # One serialized sequence: force safe targets (including
                # protected held targets), wait the commanded transition,
                # then release/start the effect.
                if crosses_color_space and tt is not None:
                    applied = await self._reconcile_gaming_effect_handoff(
                        desired_effect,
                        state,
                        handoff_baseline,
                        tt,
                    )
                else:
                    applied = await self._reconcile_effect(
                        desired_effect,
                        intended_states=state,
                        transitiontime=tt,
                    )
                if not owner_is_current():
                    return
                if applied is not True:
                    bedroom = None
                # Hue can perturb static lamp state while stop_effect_all()
                # releases a prior effect, after the safety write has already
                # advanced the normal dedup cache. Atmosphere-owned lights are
                # intentionally outside the Relax effect scope, so reassert
                # just L1/L3/L4/L6 after a successful reconcile. The normal
                # applicator still preserves manual/transit/screen-sync owners.
                if (
                    atmosphere_active
                    and (
                        applied is True
                        or isinstance(applied, LightApplyResult) and not applied.failed
                    )
                ):
                    atmosphere_static = {
                        light_id: state[light_id].copy()
                        for light_id in LIVING_ROOM_ATMOSPHERE_LIGHT_IDS
                        if light_id in state
                    }
                    for light_id in atmosphere_static:
                        self._forget_dedup_light(light_id)
                    applied = await self._apply_state(
                        atmosphere_static,
                        transitiontime=10,
                    )
            else:
                # Steady plans ride the normal dedup path. CT↔HSB target
                # changes use the small acknowledged two-phase handoff instead
                # of asking Hue to interpolate incompatible command spaces.
                if crosses_color_space and tt is not None:
                    applied = await self._apply_gaming_color_space_handoff(
                        state,
                        tt,
                        handoff_baseline,
                    )
                else:
                    applied = await self._apply_state(state, transitiontime=tt)
            # Hue acceptance can precede awaited logging/settling. A newer
            # Activity owns accepted caches and scene/atmosphere publication.
            if not owner_is_current():
                if bedroom is not None:
                    bedroom.interrupted()
                return
            if gaming_plan is not None and self._screen_sync is not None:
                # An unchanged replay target may have been skipped or failed
                # during a partial apply; it did not acquire this composition.
                revoke = getattr(self._screen_sync, "suspend_gaming_targets", None)
                if isinstance(applied, LightApplyResult):
                    if callable(revoke):
                        # A static refresh skips a lamp already painting its own
                        # accepted base. Never renew a lost or changed base.
                        continuing_edges &= applied.skipped & active_edges()
                        revoke(applied.failed | (applied.skipped - continuing_edges))
                elif applied is not True:
                    clear = getattr(self._screen_sync, "clear_accepted_gaming_state", None)
                    if callable(clear):
                        clear()
            if gaming_plan is not None and (
                applied is True
                or isinstance(applied, LightApplyResult) and not applied.failed
            ):
                # A scene release becomes authoritative only after its
                # composed replacement is accepted.  Until then the native
                # scene marker remains both the retry trigger and the only
                # honest diagnostics authority.
                if gaming_scene_released:
                    self._gaming_scene_override = None
                self._current_gaming_resolution = gaming_plan
                self._last_gaming_resolution = gaming_plan
                self._last_gaming_target = {
                    light_id: light.copy() for light_id, light in state.items()
                }
                if self._screen_sync is not None:
                    publish = getattr(
                        self._screen_sync, "publish_accepted_gaming_state", None,
                    )
                    if callable(publish):
                        # Generic frames have no Desk receipt. Never export a
                        # physical-only camera increment into their replay cache.
                        # Keep the ordinary composed baseline (and final caps).
                        if isinstance(applied, LightApplyResult):
                            # A protected/skipped light did not accept this
                            # composition. Omit it, replacing any older cached
                            # game target too: releasing that owner must not
                            # make an unaccepted target replayable. Exact dedup
                            # matches still represent an acknowledged target.
                            accepted_ids = applied.successful | applied.deduplicated
                            frame_state = {
                                lid: light for lid, light in frame_state.items()
                                if lid in continuing_edges or (lid in accepted_ids and lid not in applied.skipped)
                            }
                        publish(frame_state)
                self._last_gaming_transition_reason = gaming_transition_reason
                self._gaming_plan_changed = accepted_plan_changed
            if atmosphere_plan is not None and atmosphere_plan.should_apply:
                await self._living_room_atmosphere_curator.observe_application(
                    atmosphere_plan,
                    applied,
                )
        else:
            # Unknown mode — fall back to time-based
            if await self._apply_time_based() is False:
                return
        accent_result = await bedroom() if bedroom is not None else None
        if (
            pending_desk is not None and self._scheduled_desk_target is pending_desk
            and owner_is_current() and not self._scheduled_desk_celebrations
            and accent_result is not False and not getattr(applied, "failed", None)
            and (desk_physical is None or desk_physical.acceptance_guard.current())
            and self._scheduled_desk_key(self.scheduled_desk_mode()) == desk_key
        ):
            self._scheduled_desk_target = desk_key

    async def _apply_social_style(self) -> bool | None:
        """Apply the Velvet Speakeasy social palette — static, no effect.

        Single-palette replacement for the old sub-style system (color_cycle/
        club/rave/fire_and_ice). The dusty-rose + cognac + burnt-orange
        combination is intentionally static: warm deep saturation flatters
        skin and drinks without cycling that reads as "RGB gamer strip".
        """
        state = ACTIVITY_LIGHT_STATES["social"]
        period = self._get_time_period()
        state = self._compose_desk_camera_fill(state, "social", period)
        comfort_zone = self._fixture_comfort_zone()
        state = _enforce_fixture_comfort_invariants(
            state, "social", period, comfort_zone,
        )
        transitiontime = MODE_TRANSITION_TIME["social"]
        if self._effect_manager.needs_reconcile(None):
            return await self._reconcile_effect(
                None,
                intended_states=state,
                transitiontime=transitiontime,
            )
        else:
            await self._apply_state(state, transitiontime=transitiontime)

    async def _sleep_fade(self) -> None:
        """
        Dim lights then turn off.

        Manual trigger: quick ~24s fade from the bri=20 initial set by
            _apply_mode's sleeping branch down to off. Anthony is already
            in bed when he triggers this — he doesn't want to wait.
        Auto-detected: slow 10-minute stepwise fade from the current
            brightness (drifted off naturally, let him down gently).

        Runs as a background task so it doesn't block the automation loop.
        Cancellable if the user wakes up (activity detector fires).
        """
        try:
            if self._manual_override:
                # Manual: _apply_mode already set bri=20 deep ember. Brief hold
                # so the dim start is visible, then smooth 20s slide to near-off,
                # then off.
                await asyncio.sleep(2.0)
                self._invalidate_dedup_cache()
                await self._apply_state(
                    {"on": True, "bri": 1, "hue": 5000, "sat": 254},
                    transitiontime=200,  # 20s
                )
                await asyncio.sleep(22)
                self._invalidate_dedup_cache()
                await self._apply_state({"on": False})
                logger.info("Sleep fade complete (manual, ~24s)")
                return

            # Auto-detected: 10-minute gradual stepwise fade from the current
            # bridge brightness. Use a conservative default if the bridge read
            # fails so the fade still lands.
            lights = await self._hue.get_all_lights()
            current_bri = lights[0].get("bri", 80) if lights else 80
            steps = 6
            step_interval = 100  # 6 × 100s ≈ 10 min
            bri_step = current_bri / steps

            logger.info(
                f"Sleep fade started: {current_bri} → off over ~10 minutes (auto)"
            )

            for i in range(1, steps + 1):
                await asyncio.sleep(step_interval)
                new_bri = max(1, int(current_bri - bri_step * i))
                state = {"on": True, "bri": new_bri, "hue": 6000, "sat": 200}
                self._invalidate_dedup_cache()
                await self._apply_state(state)
                logger.info(f"Sleep fade step {i}/{steps}: bri={new_bri}")

            await asyncio.sleep(step_interval)
            self._invalidate_dedup_cache()
            await self._apply_state({"on": False})
            logger.info("Sleep fade complete — lights off")

        except asyncio.CancelledError:
            logger.info("Sleep fade cancelled")
            raise
        except Exception as e:
            logger.error(f"Sleep fade error: {e}", exc_info=True)

    async def _apply_state(
        self, state: dict[str, Any], transitiontime: int | None = None,
    ) -> LightApplyResult:
        """Apply a light state (uniform or per-light) — GH#87 step-5 delegate
        to :class:`LightApplicator`. Kept as a method (not just an attribute)
        so callers (``_apply_mode``, ``_apply_time_based``, ``_sleep_fade``,
        ``_maybe_drift``) and test spies that patch ``engine._apply_state``
        are honored unchanged.
        """
        return await self._applicator.apply_state(state, transitiontime)

    def _protected_light_ids(self, *, include_manual: bool = True, include_screen_sync: bool = True) -> set[str]:
        """Light ids the mode-apply pipeline must NOT write this tick — GH#87
        step-5 delegate to :class:`LightApplicator`. (manual + transit
        overrides, plus fresh screen-sync-owned lights while sync is fresh.)
        """
        if include_manual and include_screen_sync:
            return self._applicator.protected_light_ids()
        return self._applicator.protected_light_ids(include_manual=include_manual, include_screen_sync=include_screen_sync)

    def transient_light_write_block_reason(self, light_id: str) -> Optional[str]:
        """Return why a direct transient writer must not touch ``light_id``.

        Celebration-style writers bypass :class:`LightApplicator` on purpose,
        so they must explicitly inherit its ownership gates rather than
        trampling user/transit/ScreenSync/external owners.  Mode-mapped native
        scenes are whole-composition owners and therefore block every transient
        Hue write until normal mode reconciliation changes that authority.
        """
        if self._external_off_detected:
            return "away/external-off suppressed"
        if self._active_scene_override_key is not None:
            return "scene override active"
        normalized = str(light_id)
        if normalized in self._protected_light_ids():
            return f"protected light {normalized}"
        return None

    def validate_lighting_lease(
        self, lease: LightingLease | None, *, allow_manual: bool = False,
        allow_screen_sync: bool = False, allow_scene: bool = False,
        expected_mode: str | None = None,
        screen_sync_kind: str | None = None,
        scene_ack: bool = False,
        manual_screen_sync_takeover: bool = False,
        owner_manual_external_off_target: str | None = None,
        allow_expired_transit: bool = False,
        owner_power_target: str | None = None,
    ) -> bool:
        """Shared final-boundary currency and stronger-owner validator.

        Trial/scene leases may recognize their own unchanged manual/effect
        stamps. Rust may borrow ScreenSync's baseline, but any later frame
        changes the generation and revokes its delayed restore.
        """
        def denied(reason: str) -> bool:
            # Diagnostic only: keep the same policy, evaluation order and
            # lease validity checks. Never log credentials or command contents.
            if lease is not None and lease.producer in {"websocket_manual", "websocket_manual_ack"}:
                from backend.services.ws_manual_light_guard import logger as manual_light_logger

                manual_light_logger.info(
                    "Manual light guard denied: fixtures=%s reason=%s",
                    [lid for lid, _ in lease.light_generations], reason,
                )
            return False

        if not self._transition_boundary.authority.valid(lease):
            return denied("lease_superseded")
        if lease.intent_only:
            return denied("intent_only_lease")  # Not physical write authority.
        # Legacy registered owners still protect the compositor. Delayed work
        # cannot prove monotonic currency without their publication contract.
        if any(not callable(getattr(owner, "set_lighting_authority_notifier", None)) for owner in self._active_external_light_owners()):
            return denied("external_owner_missing_authority_notifier")
        binding = getattr(self, "bedroom_gradient_binding", None)
        bedside_lease = (
            binding is not None and lease.whole_generation is None
            and len(lease.light_generations) == 1 and lease.light_generations[0][0] == binding.light_id
        )
        # An explicit room choice may darken only the matching projection
        # or sleep lamp under an existing lock. Later locks revoke the lease.
        projection_off = (
            bedside_lease and expected_mode == "watching"
            and lease.producer == "bedroom_gradient_owner_projection_off"
        )
        sleep_off = (
            bedside_lease and expected_mode == "sleeping"
            and lease.producer == "bedroom_gradient_owner_sleep_off"
        )
        if not self._enabled and not scene_ack and not (projection_off or sleep_off):
            return denied("automation_disabled")
        # The authenticated manual dispatcher may address exactly one fixture
        # while the soft latch continues to suppress automatic output.
        dnd_blocked = False
        if self._external_off_detected and not (
            allow_manual and manual_screen_sync_takeover
            and not (allow_screen_sync or allow_scene or scene_ack)
            and (owner_manual_external_off_target in ALL_LIGHT_IDS or bedside_lease)
            and lease.producer in {"websocket_manual", "websocket_manual_ack"}
            and lease.whole_generation is None
            and len(lease.light_generations) == 1
            and lease.light_generations[0][0] == owner_manual_external_off_target
            and self.house_state in {"home", "winding_down"}
            and not (dnd_blocked := self.is_dnd_active())
        ):
            return denied("external_off_dnd" if dnd_blocked else "external_off")
        if self._away_hold:
            return denied("away_hold")
        if self._host_return_hold:
            return denied("host_return_hold")
        if self.current_mode == "sleeping" and not scene_ack and not (
            sleep_off or (bedside_lease and expected_mode == "sleeping" and lease.producer == "bedroom_gradient_sleep")
        ):
            return denied("sleeping")
        if expected_mode is not None and self.current_mode != expected_mode:
            return denied("mode_changed")
        if self._gaming_scene_transition_pending:
            return denied("gaming_scene_transition_pending")
        if not allow_scene:
            if self._active_scene_override_key is not None:
                return denied("mode_scene_override")
            if self._gaming_scene_override is not None:
                return denied("gaming_scene_override")
            if not self._effect_manager.authority_known:
                return denied("effect_authority_unknown")
        targets = {lid for lid, _ in lease.light_generations}
        if lease.whole_generation is not None:
            targets = set(ALL_LIGHT_IDS)
        transit = set(self._transit_light_overrides)
        # This is a read-only exception for the direct owner of just one
        # fixture. Never prune the queue's lease or unrelated transit lamps.
        expired_target = (
            allow_expired_transit and allow_manual and manual_screen_sync_takeover and not allow_screen_sync
            and not allow_scene and not scene_ack
            and owner_manual_external_off_target in ALL_LIGHT_IDS
            and lease.producer in {"websocket_manual", "websocket_manual_ack"}
            and lease.whole_generation is None
            and targets == {owner_manual_external_off_target}
            and owner_manual_external_off_target in transit
            and self._overrides.transit_expired(owner_manual_external_off_target)
        )
        # Direct owner power supersedes navigation only on this lease.
        # Keep the hold intact until the bridge acknowledges the command.
        path_takeover = (
            owner_power_target in ALL_LIGHT_IDS and owner_power_target in transit
            and allow_manual and manual_screen_sync_takeover and not allow_screen_sync
            and not allow_scene and not scene_ack and lease.whole_generation is None
            and lease.producer in {"websocket_manual", "websocket_manual_ack"}
            and targets == {owner_power_target} and self._overrides.path_owned(owner_power_target)
        )
        if path_takeover:
            transit.discard(owner_power_target)
        elif expired_target:
            transit.discard(owner_manual_external_off_target)
        # Only the current kitchen owner may update its own scheduled target.
        # Reconstruct manual, external, effect and sync protections below.
        repaint = (
            lease.producer == "desk_exit_kitchen" and targets == {"3", "4"}
            and self._overrides.desk_exit_owns_pair()
        )
        blocked = transit - targets if repaint else transit.copy()
        if not allow_manual:
            blocked |= set(self.manual_light_overrides)
        external = self._applicator.external_owned_light_ids()
        blocked |= external
        if manual_screen_sync_takeover:
            # Reconstruct the other protections independently: subtracting a
            # sync set from a union would erase overlapping stronger owners.
            if not allow_manual or allow_screen_sync:
                return denied("invalid_manual_takeover_policy")
            if self._screen_sync is not None:
                rust_owned = getattr(self._screen_sync, "rust_owned_light_ids", None)
                if not callable(rust_owned) or targets & set(rust_owned()):
                    return denied("screen_sync_kind_unknown_or_rust")
            # With manual and ordinary sync excluded the independent owners
            # are transit and external. Keep even overlapping external claims.
            protected = (
                transit | external if expired_target or path_takeover else
                self._protected_light_ids(include_manual=False, include_screen_sync=False)
            )
        else:
            protected = self._protected_light_ids()
            if allow_manual:
                protected -= set(self.manual_light_overrides)
            if allow_screen_sync and self._screen_sync is not None:
                protected -= self._screen_sync.fresh_owned_light_ids()
        blocked |= protected - targets if repaint else protected
        screen_sync_owned: set[str] = set()
        if not allow_screen_sync and not manual_screen_sync_takeover and self._screen_sync is not None:
            screen_sync_owned = self._screen_sync.fresh_owned_light_ids()
            blocked |= screen_sync_owned
        if screen_sync_kind == "rust" and self._screen_sync is not None:
            blocked |= self._screen_sync.fresh_owned_light_ids() - self._screen_sync.rust_owned_light_ids()
        if not allow_scene and self._active_effect_name is not None:
            blocked |= set(self._active_effect_lights or ALL_LIGHT_IDS)
        # Owner getters may synchronously publish releases: recheck currency.
        if targets & blocked:
            reasons = []
            if targets & transit:
                reasons.append("transit")
            if targets & external:
                reasons.append("external_owner")
            if targets & screen_sync_owned:
                reasons.append("screen_sync")
            if not allow_manual and targets & set(self.manual_light_overrides):
                reasons.append("manual_owner")
            if targets & protected:
                reasons.append("protected_fixture")
            if not allow_scene and self._active_effect_name is not None and targets & set(self._active_effect_lights or ALL_LIGHT_IDS):
                reasons.append("active_effect")
            return denied("+".join(reasons) or "protected_fixture")
        return self._transition_boundary.authority.valid(lease) or denied("lease_superseded_during_owner_check")

    def _league_lease_current(self, owner, lease, *, takeover: bool) -> bool:
        """Validate one registered League lamp without blocking its own receipt."""
        if (
            not any(registered is owner for registered in self._active_external_light_owners())
            or getattr(owner, "owner_name", None) != "league_champion"
            or lease is None or lease.producer != "league_champion"
            or len(lease.light_generations) != 1
            or lease.light_generations[0][0] not in {"2", "5"}
            or self.is_dnd_active()
        ):
            return False
        # Only the normal champion heartbeat can supersede a Gaming frame.
        # A cap-only adjustment cannot take a lamp from any other writer.
        if takeover and self._screen_sync is not None:
            for method in ("rust_owned_light_ids", "held_owned_light_ids"):
                owned = getattr(self._screen_sync, method, None)
                if not callable(owned) or lease.light_generations[0][0] in owned():
                    return False
        self._suspended_external_owner_ids.add(id(owner))
        try:
            return self.validate_lighting_lease(
                lease, expected_mode="gaming", allow_screen_sync=takeover,
            )
        finally:
            self._suspended_external_owner_ids.discard(id(owner))

    def validate_screen_sync_lease(self, lease, light_id, mode, source) -> bool:
        return (
            mode in SCREEN_SYNC_MODES
            and not self.is_dnd_active()
            and not (mode == "gaming" and source == "laptop")
            and self.validate_lighting_lease(
                lease, allow_screen_sync=True, expected_mode=mode,
            )
        )

    def record_leased_light_write(
        self, light_id: str, state: dict, *, supersede_screen_sync: bool = True,
        acknowledged_owner_manual: bool = False,
    ) -> None:
        """Fence an acknowledged transient write; normal dedup becomes unknown.

        Rust borrows the current ScreenSync source without transferring its
        ownership. Scene/manual replacements explicitly supersede that source.
        """
        if not self._transition_boundary.held_by_current_task:
            raise RuntimeError("Leased light acknowledgement requires the final boundary")
        self._transition_boundary.authority.invalidate(
            [light_id], intent=False, acknowledged_owner_manual=acknowledged_owner_manual,
        )
        self._last_applied_per_light.pop(light_id, None)
        if not supersede_screen_sync:
            invalidate = getattr(self._screen_sync, "invalidate_sent_state", None)
            if callable(invalidate):
                invalidate([light_id])
        else:
            self.supersede_screen_sync_lights({light_id}, acknowledged_owner_manual=acknowledged_owner_manual)

    def forget_ambiguous_light_write(self, light_ids, *, preserve_screen_sync=False) -> None:
        """A cancelled acknowledgement cannot prove physical cache/ownership."""
        if not self._transition_boundary.held_by_current_task:
            raise RuntimeError("Ambiguous write cleanup requires the lighting boundary")
        for light_id in light_ids:
            self._last_applied_per_light.pop(str(light_id), None)
        if preserve_screen_sync:
            invalidate = getattr(self._screen_sync, "invalidate_sent_state", None)
            if callable(invalidate):
                invalidate(list(map(str, light_ids)))
        else:
            self.supersede_screen_sync_lights(set(map(str, light_ids)))

    async def apply_wake_lights(
        self, schedule_current: Callable[[], bool] | None,
    ) -> LightApplyResult:
        """Manual Test bypasses the schedule, but still respects DND and lighting ownership."""
        owner = (self._mode_transition_revision, self.effective_mode)

        def current() -> bool:
            return not self.is_dnd_active() and (schedule_current is None or schedule_current())

        async with self._transition_boundary.serialized():
            if not current() or owner != (self._mode_transition_revision, self.effective_mode):
                return LightApplyResult(skipped=set(ALL_LIGHT_IDS))

            # A schedule edit can also arrive after delegation, while the
            # bridge worker is waiting. Reuse the standard per-light checks.
            epoch_token = mode_apply_epoch.set(owner)
            physical_token = mode_physical_validator.set(current)
            try:
                return await self._apply_state(_morning_ramp(minute_in_window=0))
            finally:
                mode_physical_validator.reset(physical_token)
                mode_apply_epoch.reset(epoch_token)

    async def apply_sunrise_light_step(
        self, light_id: str, state: dict[str, Any],
        transitiontime: int | None = None,
    ) -> LightApplyResult:
        """Apply one sunrise step without acquiring or changing house authority.

        Sunrise is a delayed writer, so eligibility is decided only after it
        owns the shared Hue transition boundary and is retained through the
        canonical LightApplicator bridge write.
        """
        light_id = str(light_id)
        async with self._transition_boundary.serialized():
            # Avoid a false veto from an expired transit lease. The applicator
            # performs the same prune before its own protected-light check.
            self._overrides.prune_expired_transit()

            effect_scope = self._active_effect_lights
            if (
                self.is_dnd_active()
                or self._away_hold
                or self._gaming_scene_transition_pending
                or not self._effect_manager.authority_known
                or self.transient_light_write_block_reason(light_id) is not None
                or (
                    self._active_effect_name is not None
                    and (
                        effect_scope is None
                        or light_id in {str(x) for x in effect_scope}
                    )
                )
            ):
                return LightApplyResult(skipped={light_id})
            if not self._hue or not self._hue.connected:
                return LightApplyResult(failed={light_id})
            return await self._apply_per_light({light_id: state}, transitiontime)

    def register_external_light_owner(self, owner: Any) -> None:
        """Register a direct bridge writer for final-apply protection."""
        if owner not in self._external_light_owners:
            self._external_light_owners.append(owner)
            notifier = getattr(owner, "set_lighting_authority_notifier", None)
            if callable(notifier):
                notifier(self._transition_boundary.authority.invalidate)
            getter = getattr(owner, "owned_light_targets", None)
            if callable(getter):
                self._transition_boundary.authority.invalidate(getter())

    def _active_external_light_owners(self) -> list[Any]:
        return [
            owner for owner in self._external_light_owners
            if id(owner) not in self._suspended_external_owner_ids
        ]

    def _invalidate_external_light_owners(self, reason: str) -> None:
        """Drop direct-writer stamps after authoritative dark/suppressed state."""
        for owner in self._external_light_owners:
            invalidate = getattr(owner, "invalidate_ownership", None)
            if callable(invalidate):
                invalidate(reason)

    async def _release_external_owners_for_scene(self) -> bool:
        """Reclaim direct-writer lamps before an explicit Gaming scene."""
        for owner in self._external_light_owners:
            release = getattr(owner, "release_for_scene", None)
            if callable(release) and await release() is not True:
                return False
        return True

    async def reclaim_external_light_release(
        self, owner: Any, light_ids: set[str], *,
        activity_guard: Callable[[], bool] | None = None,
    ) -> LightApplyResult:
        """Synchronously replace one writer with the accepted Gaming plan."""
        revision = self._mode_transition_revision
        epoch = (revision, "gaming")
        inherited = mode_apply_epoch.get()
        if inherited is not None and inherited != epoch:
            return LightApplyResult(skipped=set(light_ids))
        capture = getattr(owner, "capture_release_guard", None)
        released = capture(light_ids) if callable(capture) else None
        parent = mode_physical_validator.get()

        def current():
            return (
                self._mode_transition_is_current("gaming", revision)
                and not self._gaming_scene_override and not self.is_dnd_active()
                and (released is None or released())
                and (parent is None or parent())
                and (activity_guard is None or activity_guard())
            )

        async with self._transition_boundary.serialized():
            if not current():
                return LightApplyResult(skipped=set(light_ids))
            plan = self._last_gaming_target
            if not plan or not light_ids <= plan.keys():
                return LightApplyResult(failed=set(light_ids))

            # A valid Gaming plan can predate the Desk observation. Clamp
            # the copy at handback without changing the accepted baseline.
            def bounded(states):
                return _enforce_fixture_comfort_invariants(
                    states, "gaming", self._get_time_period(), self._glass_ceiling_zone("gaming"),
                )

            targets = bounded({lid: plan[lid].copy() for lid in light_ids})

            def can_restore():
                return current() and plan is self._last_gaming_target and bounded(targets) == targets

            can_restore.acceptance_guard = getattr(parent, "acceptance_guard", None)
            sync = self._screen_sync
            supersede = getattr(sync, "supersede_light", None)
            for light_id in light_ids:
                if callable(supersede):
                    supersede(light_id)
                self._last_applied_per_light.pop(light_id, None)

            self._suspended_external_owner_ids.add(id(owner))
            apply_token = mode_apply_epoch.set(epoch)
            physical_token = mode_physical_validator.set(can_restore)
            try:
                result = await self._apply_per_light(
                    targets, MODE_TRANSITION_TIME.get("gaming"),
                )
            except asyncio.CancelledError:
                # The boundary waits for in-flight writes to settle. A cancelled
                # waiter that never acquired it must leave the current owner intact.
                owner.forget_ambiguous_targets(light_ids)
                raise
            finally:
                mode_physical_validator.reset(physical_token)
                mode_apply_epoch.reset(apply_token)
                self._suspended_external_owner_ids.discard(id(owner))

            if not can_restore():
                if result.successful:
                    self.forget_ambiguous_light_write(result.successful, preserve_screen_sync=True)
                return result
            synchronize = getattr(sync, "synchronize_physical_state", None)
            if callable(synchronize):
                for light_id in result.successful:
                    synchronize(light_id, targets[light_id])
            return result

    async def _apply_uniform(
        self, state: dict[str, Any], transitiontime: int | None = None,
    ) -> LightApplyResult:
        """Apply the same state to all lights — GH#87 step-5 delegate."""
        return await self._applicator.apply_uniform(state, transitiontime)

    async def _apply_per_light(
        self, states: dict[str, dict], transitiontime: int | None = None,
    ) -> LightApplyResult:
        """Apply individual states to each light — GH#87 step-5 delegate."""
        return await self._applicator.apply_per_light(states, transitiontime)

    def _warm_automatic_kitchen(
        self, state: dict[str, dict], mode: str, game: str | None = None,
    ) -> None:
        """Keep automatic Relax and Rust pendants warm after palette and weather shifts."""
        if mode != "relax" and not (mode == "gaming" and game == "rust"):
            return
        # A successful scene already returned. A failed mapping uses the ordinary fallback.
        if self.override_user_owned:
            return
        # Change only color in this composition. Never add a target, lift an
        # Off lamp, or change the level selected by the existing light policy.
        for lid in ("3", "4"):
            light = state.get(lid)
            if light and light.get("on") is True:
                warm = {k: v for k, v in light.items() if k not in ("hue", "sat", "xy")}
                state[lid] = {**warm, "ct": 400}

    async def _maybe_drift(self) -> None:
        """
        Apply subtle random perturbation to current light state if the mode
        has been unchanged for drift_interval_minutes. Prevents the "nothing
        ever changes" feeling during long sessions.
        """
        # Drift is aesthetic variation — it only belongs in relax. Functional
        # modes (working/gaming/watching/cooking) need stable, predictable light
        # values; independent per-light deltas there make paired lights look
        # randomly unequal. Social has its own sub-style cycling; sleeping/idle
        # are handled by other paths.
        mode = self.current_mode
        revision = self._mode_transition_revision

        def eligible() -> bool:
            return (
                self._mode_transition_is_current(mode, revision)
                and self._enabled and self._scene_drift_enabled and not self._manual_override
                and not self.is_dnd_active() and self._active_scene_override_key is None
            )

        if mode != "relax" or not eligible():
            return

        now = datetime.now(tz=TZ)

        # Need a stable mode for at least drift_interval minutes
        if self._last_activity_change:
            minutes_in_mode = (now - self._last_activity_change).total_seconds() / 60
            if minutes_in_mode < self._drift_interval_minutes:
                return

        # Throttle drift frequency
        if self._last_drift_time:
            since_drift = (now - self._last_drift_time).total_seconds() / 60
            if since_drift < self._drift_interval_minutes:
                return

        # Capture before queueing. A scene can be applied and released without
        # changing the activity, so checking only the current mode is insufficient.
        authority = self._transition_boundary.authority
        intent = authority.issue("relax_drift", RELAX_DRIFT_LIGHT_IDS, intent_only=True)

        # Get the base state and apply small random deltas
        period = self._get_time_period()
        base = _resolve_activity_state(mode, period)
        if not base:
            return

        drifted: dict[str, dict] = {}
        for lid in RELAX_DRIFT_LIGHT_IDS:
            ls = base.get(lid, {})
            if not ls or not ls.get("on", True):
                drifted[lid] = ls
                continue
            d = {**ls}
            if "bri" in d:
                d["bri"] = max(1, min(254, d["bri"] + random.randint(-15, 15)))
            if "hue" in d:
                d["hue"] = max(0, min(65535, d["hue"] + random.randint(-1500, 1500)))
            if "sat" in d:
                d["sat"] = max(0, min(254, d["sat"] + random.randint(-20, 20)))
            if "ct" in d:
                d["ct"] = max(153, min(500, d["ct"] + random.randint(-15, 15)))
            drifted[lid] = d

        drifted = self._apply_brightness_multiplier(drifted, mode)
        drifted = self._apply_lux_multiplier(drifted, mode)
        drifted = self._functional_weather_brightness(drifted, mode, period)
        if mode not in WEATHER_SKIP_MODES:
            drifted = self._weather_adjust(drifted)
        comfort_zone = self._glass_ceiling_zone(mode)
        drifted = _enforce_fixture_comfort_invariants(
            drifted, mode, period, comfort_zone,
        )
        drifted = _enforce_post_sunset_ct_warmth(drifted, period)
        self._warm_automatic_kitchen(drifted, mode)
        # As for wake lights, recheck after the wait and at delegated dispatch.
        # Let the applicator update only changed, acknowledged lights.
        async with self._transition_boundary.serialized():
            if not eligible() or not authority.valid(intent) or period != self._get_time_period():
                return
            self._last_drift_time = now
            epoch_token = mode_apply_epoch.set((revision, mode))
            physical_token = mode_physical_validator.set(eligible)
            try:
                await self._apply_state(drifted, transitiontime=100)
            finally:
                mode_physical_validator.reset(physical_token)
                mode_apply_epoch.reset(epoch_token)
        logger.info("Scene drift applied for mode '%s'", mode)

    def _weather_adjust(self, state: dict[str, Any]) -> dict[str, Any]:
        """Apply subtle weather-based adjustments (shim → calculator).

        Reads weather off the wired service, classifies it, and hands
        off to the pure calculator function. ``None`` condition (no
        match or no weather data) is a no-op.
        """
        condition = self._get_current_weather_condition()
        if condition is not None:
            logger.debug("Weather adjustment: %s", condition)
        return _calc_apply_weather_adjust(state, condition)

    def _classify_weather(
        self, desc: str, weather: dict[str, Any],
    ) -> str | None:
        """Map weather description to a condition category (shim → calculator)."""
        return _classify_weather_pure(desc, weather)

    def _functional_weather_brightness(
        self, state: dict[str, Any], mode: str, period: str,
    ) -> dict[str, Any]:
        """Brighten functional-mode lights on dim weather (shim → calculator).

        Resolves the set of light_ids the LightingLearner has already
        learned a weather-specific preference for; those lights skip the
        heuristic boost (Layer 5 fade-out gate) so the user's accepted
        preference isn't double-applied on top of the heuristic.
        """
        condition = self._get_current_weather_condition()
        learner = getattr(self, "_lighting_learner", None)
        learned: set[str] = set()
        if learner and condition and mode != "gaming":
            try:
                learned = learner.has_weather_pref(mode, period, condition)
            except Exception:
                learned = set()
        return _calc_apply_functional_weather_brightness(
            state, mode, period, condition,
            learner_has_learned=learned,
        )

    def _gaming_day_surround_brightness(
        self, state: dict[str, Any], mode: str, period: str,
    ) -> dict[str, Any]:
        """Apply the bounded L1/L3/L4 Gaming/day functional surround."""
        ema, baseline = self._read_fresh_camera_lux()
        return _calc_apply_gaming_day_surround_brightness(
            state, mode, period, self._get_current_weather_condition(),
            lux_reading=ema, baseline_lux=baseline,
            brightness_multiplier=self._mode_brightness.get(mode, 1.0),
        )

    def _get_desired_effect(
        self, mode: str, period: Optional[str] = None,
    ) -> Optional[str | dict[str, Any]]:
        """Determine the dynamic effect target for a mode (shim → effect_manager)."""
        resolved_period = period if period is not None else self._get_time_period()
        return self._effect_manager.get_desired_effect(mode, resolved_period)

    def _get_weather_effect(self) -> str | None:
        """Weather-condition effect override (shim → effect_manager)."""
        return self._effect_manager.get_weather_effect()

    @property
    def _active_effect_name(self) -> Optional[str]:
        """Currently-active effect name (delegates to effect_manager)."""
        return self._effect_manager.active_name

    @property
    def _active_effect_lights(self) -> Optional[list[str]]:
        """Light scope of the currently-active effect (delegates to effect_manager)."""
        return self._effect_manager.active_lights

    def _get_current_weather_condition(self) -> str | None:
        """Return the classified weather condition string, or None."""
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
        return self._classify_weather(desc, weather)

    # _adjust_single_light is kept as a static-method shim so any
    # external caller / test that grabs `engine._adjust_single_light`
    # keeps working. Implementation lives in light_state_calculator.
    _adjust_single_light = staticmethod(_adjust_single_light_pure)

    async def _apply_time_based(self) -> bool | None:
        """General scheduling uses the same automatic final physical fence."""
        owner = (self._mode_transition_revision, self.effective_mode)
        inherited = mode_apply_epoch.get()
        if inherited is not None and inherited != owner:
            return
        physical = mode_physical_validator.get()
        if inherited is None:
            physical = self._capture_mode_physical_validator()
        epoch_token = mode_apply_epoch.set(owner)
        physical_token = mode_physical_validator.set(physical)
        receipt_token = mode_light_receipts.set({}) if inherited is None else None
        try:
            return await self._apply_time_based_under_owner()
        finally:
            if receipt_token is not None:
                mode_light_receipts.reset(receipt_token)
            mode_physical_validator.reset(physical_token)
            mode_apply_epoch.reset(epoch_token)

    async def _apply_time_based_under_owner(self) -> bool | None:
        """Apply the time-appropriate light state (weekday/weekend aware)."""
        now = datetime.now(tz=TZ)
        hour = now.hour
        minute = now.minute

        # Select schedule config based on day of week
        schedule = (
            self._schedule_config.weekday
            if now.weekday() < 5
            else self._schedule_config.weekend
        )

        # Legacy idle is intentionally dark from midnight until wake_hour so
        # stale/initial detector evidence cannot relight a sleeping apartment.
        # Once explicit Sleeping → Auto has confirmed a human wake, that same
        # idle evidence means Home + General instead. Reuse the established
        # pre-ramp dim-warm state until the normal schedule becomes active.
        if (not self._home_awake_confirmed and 0 <= hour < schedule.wake_hour
                and self._overnight_awake_at is not None):
            age = (now - self._overnight_awake_at).total_seconds()
            if not 0 <= age <= RECENT_DESK_ATTENDANCE_SECONDS:
                # An expired session is neither authority to relight nor to
                # black out. Wait for new authority or the normal schedule.
                return False
        if (self._home_awake_confirmed or self._overnight_awake_at is not None) and 0 <= hour < schedule.wake_hour:
            state: dict[str, Any] = {
                "on": True,
                "bri": schedule.wake_brightness,
                "hue": 6000,
                "sat": 200,
            }
            await self._apply_legacy_time_based_state(state)
            return

        # General uses fixture-aware authored states once the morning ramp is
        # complete. Blend its evening -> night composition across the existing
        # wind-down ramp instead of fading one uniform legacy state on L1-L5.
        winddown_total_minute = schedule.winddown_start_hour * 60
        current_total_minute = hour * 60 + minute
        minutes_until_winddown = winddown_total_minute - current_total_minute

        if 0 < minutes_until_winddown <= WINDDOWN_RAMP_MINUTES:
            progress = (WINDDOWN_RAMP_MINUTES - minutes_until_winddown) / WINDDOWN_RAMP_MINUTES
            evening_state = _resolve_activity_state("general", "evening")
            night_state = _resolve_activity_state("general", "night")
            state = _lerp_light_state(evening_state, night_state, progress)
            state = self._compose_general_state(state, "evening", now=now)
            await self._apply_state(state)
            return

        # #370: the sunset-aware period switches from Day to Evening at the
        # exact weather sunset, which previously stepped all Home/General
        # fixtures down in a single write. Evolve the existing authored
        # fixture plan across twilight through the SAME owner-aware applicator.
        # This is only the general time-rule path; mode/scene/ScreenSync owners
        # and explicit per-light Off retain their existing priority.
        sunset_ts = None
        if self._weather_service is not None:
            try:
                cached_weather = self._weather_service.get_cached()
                if cached_weather:
                    sunset_ts = cached_weather.get("sunset")
            except Exception:
                sunset_ts = None
        period = _calc_get_time_period(
            self._schedule_config, now, sunset_ts=sunset_ts,
        )
        if period == "evening":
            evening_start = _calc_resolve_evening_start(
                self._schedule_config, now, sunset_ts=sunset_ts,
            )
            elapsed = (now - evening_start).total_seconds()
            total = GENERAL_SUNSET_RAMP_MINUTES * 60
            if 0 <= elapsed < total:
                progress = elapsed / total
                state = _lerp_light_state(
                    _resolve_activity_state("general", "day"),
                    _resolve_activity_state("general", "evening"),
                    progress,
                )
                state = _enforce_post_sunset_ct_warmth(state, "evening")
                state = self._compose_general_state(state, "evening", now=now)
                await self._apply_state(state)
                return

        # A short ramp can finish in under an hour. The existing first-hour
        # dim hold still protects a sleeper until attendance or its usual end.
        elapsed_minutes = current_total_minute - schedule.ramp_start_hour * 60
        if (
            period == "day" and hour < schedule.evening_start_hour
            and 0 <= elapsed_minutes < max(60, schedule.ramp_duration_minutes)
            and self._is_likely_still_asleep(now)
        ):
            state = {"on": True, "bri": schedule.wake_brightness, "hue": 6000, "sat": 200}
            await self._apply_legacy_time_based_state(state)
            return

        for start, end, rule in self._build_time_rules(schedule):
            if not start <= current_total_minute / 60 < end:
                continue
            if isinstance(rule, tuple) and period == "day":
                state = _morning_ramp(elapsed_minutes, rule[2])
            elif start >= schedule.ramp_start_hour:
                # Twilight may end before a long ramp. Stay in General once
                # evening has started, even if the nominal ramp hasn't ended.
                state = _resolve_activity_state("general", period)
                state = self._compose_period_handoff(state, "general", period, now)
                state = self._compose_general_state(state, period, now=now)
                await self._apply_state(state)
                return
            else:
                state = rule
            overnight_off = hour < schedule.wake_hour and state == {"on": False}
            await self._apply_legacy_time_based_state(
                state, overnight_off=overnight_off,
            )
            return

    async def _apply_legacy_time_based_state(
        self, state: dict[str, Any], *, overnight_off: bool = False,
    ) -> LightApplyResult:
        """Apply legacy idle scheduling without enrolling Plant Wash in it."""
        condition = self._get_current_weather_condition()
        adjusted = _calc_apply_weather_adjust(state, condition)
        targets = {
            light_id: adjusted.copy()
            for light_id in LEGACY_TIME_BASED_LIGHT_IDS
        }
        # The storm hue shift turns the dim-warm wake rule green. Preserve
        # its authored kitchen color while keeping the weather-adjusted level.
        if condition == "thunderstorm" and "hue" in state and "sat" in state:
            for lid in ("3", "4"):
                targets[lid].update(hue=state["hue"], sat=state["sat"])
        # The old uniform schedule has no reviewed Plant Wash calibration.
        # Keep this legacy path conservative without changing global fan-out.
        targets["6"] = {"on": False}
        period = self._get_time_period()
        comfort_zone = self._fixture_comfort_zone()
        targets = _enforce_fixture_comfort_invariants(
            targets, "general", period, comfort_zone,
        )
        if overnight_off and self._current_mode == "idle" and self._idle_entered_at is not None:
            # The original Desk receipt can withhold the shaded lamp's Off
            # command. Omission preserves its physical state either way and
            # needs no assumptions about bridge state or the cleared dedup cache.
            physical = mode_physical_validator.get()
            receipt = getattr(physical, "acceptance_guard", None)
            if receipt is not None and physical() and receipt.current():
                targets.pop("2", None)
        return await self._apply_state(targets)

    # ------------------------------------------------------------------
    # Background loop
    # ------------------------------------------------------------------

    def _relax_trigger(self) -> str | None:
        """Late-night rescue also covers Working. Ambient Relax requires sustained Idle."""
        if not self._enabled or self._manual_override or self.is_dnd_active():
            return None
        if self._current_mode not in ("working", "idle"):
            return None
        if self._get_time_period() == "late_night":
            return "late_night_rescue"
        if (
            self._current_mode == "idle" and self._idle_entered_at is not None
            and (self._now() - self._idle_entered_at).total_seconds() >= IDLE_AMBIENT_RELAX_DWELL_SECONDS
            and not self.is_present_in_room()
        ):
            return "ambient_relax"
        return None

    async def _maybe_auto_relax(self) -> None:
        """A slow playback read cannot authorize a different mode, owner or idle interval."""
        source = self._relax_trigger()
        if source is None:
            return
        mode, revision = self._current_mode, self._mode_transition_revision
        idle_since = self._idle_entered_at
        if await self._sonos_is_playing():
            return
        if (
            not self._mode_transition_is_current(mode, revision)
            or self._idle_entered_at != idle_since
            or self._relax_trigger() != source
        ):
            return
        veto = (self._ambient_relax_veto_reason() if source == "ambient_relax"
                else self._attendance_veto_reason())
        if veto is None:
            await self.set_manual_override("relax", source=source)
        elif self._ml_logger:
            await self._ml_logger.log_decision(
                predicted_mode="relax", confidence=1.0, decision_source=source,
                factors={"vetoed_by": veto}, applied=False, broadcast=False,
            )

    async def _apply_idle_prediction(self, prediction: dict, revision: int) -> None:
        """Keep the attempted forecast even when its override loses admission."""
        reason = self._attendance_veto_reason()
        if not self._enabled or not self._mode_transition_is_current("idle", revision):
            reason = "superseded"
        applied = False
        if reason is None:
            applied = await self.set_manual_override(
                prediction["predicted_mode"], source="behavioral_predictor",
            )
            if not applied:
                reason = "override_not_accepted"
        if self._ml_logger:
            factors = prediction.get("factors")
            if reason:
                factors = {**(factors or {}), "vetoed_by": reason}
            await self._ml_logger.log_decision(
                predicted_mode=prediction["predicted_mode"],
                confidence=prediction["confidence"], decision_source="ml",
                factors=factors, applied=applied,
            )

    async def run_loop(self) -> None:
        """
        Background task — checks every 60 seconds if lights need updating.

        Handles:
        - Time-based transitions (gradual morning ramp, evening dimming)
        - Manual override timeout (auto-clears after N hours)
        - External off detection (Alexa geofence — don't override)
        """
        logger.info("Automation engine started")

        # Seed _last_process_working_at from DB so the late-night rescue and
        # ambient-relax attendance vetoes are live immediately after a restart.
        # Without this, there's a window (up to RECENT_PROCESS_WORKING_SECONDS)
        # where a fresh process=working report can't defend against a rescue
        # that evaluates on the first tick post-restart. Confirmed incident:
        # 2026-06-02 03:13 UTC rescue fired 46s after a working POST.
        try:
            from backend.database import async_session
            from backend.models import ActivityEvent
            from sqlalchemy import select

            async with async_session() as _seed_db:
                _seed_row = (await _seed_db.execute(
                    select(ActivityEvent.timestamp)
                    .where(ActivityEvent.source == "process")
                    .where(ActivityEvent.mode == "working")
                    .order_by(ActivityEvent.timestamp.desc())
                    .limit(1)
                )).fetchone()
                if _seed_row:
                    _seed_ts = _seed_row[0]
                    if _seed_ts.tzinfo is None:
                        _seed_ts = _seed_ts.replace(tzinfo=timezone.utc)
                    _seed_age = (datetime.now(tz=TZ) - _seed_ts).total_seconds()
                    if _seed_age < RECENT_PROCESS_WORKING_SECONDS:
                        self._last_process_working_at = _seed_ts
                        logger.info(
                            "Seeded _last_process_working_at from DB (age=%.0fs)",
                            _seed_age,
                        )
        except Exception:
            logger.warning(
                "Could not seed _last_process_working_at from DB", exc_info=True,
            )

        while True:
            enrollment = pin_gradient_enrollment(self)
            try:
                if self._heartbeat is not None:
                    self._heartbeat.tick("automation")
                if not self._enabled:
                    await asyncio.sleep(60)
                    continue

                self._bedroom_gradient.recover_fire()
                apply_mode = self._capture_mode_apply()
                now = datetime.now(tz=TZ)
                self._capture_navigation_evaluation("engine_tick")

                # DND auto-expiry — once-per-tick lazy clear. is_dnd_active()
                # itself is side-effect free; we run the persist + WS broadcast
                # here so the dashboard learns about expiry within ~60s.
                if self._dnd.should_expire(now):
                    logger.info("DND auto-expired at %s", now.isoformat())
                    await self.clear_dnd(source="auto_expiry")

                # Check manual override timeout. Sleeping is persistent:
                # a 4-hour timeout at ~3am would hand control back to the
                # detected-mode path, which can turn lights on while the
                # user is still asleep. Anthony clears sleeping manually
                # when he wakes up.
                expiry_decision = evaluate_override_expiry(
                    manual_override=self._manual_override,
                    override_time=self._override_time,
                    override_mode=self._override_mode,
                    override_source=self._override_source,
                    override_timeout_hours=self._override_timeout_hours,
                    current_mode=self._current_mode,
                    mode_source=self._mode_source,
                    mode_source_key=self._mode_source_key,
                    report_times=self._last_mode_source_report_at,
                    now=now,
                    expiry_deferred=self._override_expiry_deferred,
                )
                if expiry_decision.suspend_idle_dwell:
                    self._idle_entered_at = None

                if expiry_decision.action == "release_autonomous":
                    logger.info(
                        "Autonomous override timed out after %dh "
                        "(mode=%s source=%s)",
                        self._override_timeout_hours,
                        self._override_mode,
                        self._override_source,
                    )
                    await self.clear_override(source="timeout_4h")
                elif expiry_decision.action == "release_fresh_replacement":
                    logger.info(
                        "Manual override timed out after %dh; fresh "
                        "replacement mode=%s source=%s",
                        self._override_timeout_hours,
                        self._current_mode,
                        self._mode_source_key,
                    )
                    await self.clear_override(source="timeout_4h")
                elif expiry_decision.action == "defer":
                    logger.info(
                        "Manual override expiry deferred: no fresh "
                        "semantic replacement (underlying=%s source=%s)",
                        self._current_mode,
                        self._mode_source_key,
                    )
                    self._override_expiry_deferred = True

                # Expire stale per-light overrides (same 4h window as the
                # mode-level override, tracked per-entry via the datetime
                # stamped in mark_light_manual).
                bedside_expired = self._bedroom_gradient.expire()
                if self._overrides.expire_manual_stamps(
                    now, self._override_timeout_hours,
                ) or bedside_expired:
                    await self._persist_override_state()

                # Shadow-only living-room decision context. This runs after
                # policy/ownership expiry cleanup but before early returns
                # such as away/external-off suppression can hide current
                # evidence. It owns no writer interface and never blocks the
                # existing loop on failure.
                await self.evaluate_living_room_context(
                    trigger="automation_tick",
                )
                if (
                    self._manual_override
                    and self._override_source == "physical_context_relax"
                    and self.is_dnd_active()
                    and self._living_room_atmosphere_curator is not None
                ):
                    self._living_room_atmosphere_curator.reset_session(
                        "dnd_active",
                    )

                # Check for external off (Alexa geofence)
                external_off = await self._check_external_off()
                await self._evaluate_physical_context_relax(
                    now=now, trigger="automation_tick",
                )

                # ambient_relax is a lifecycle-bound soft default, not durable
                # user intent. Re-evaluate the same attendance evidence used
                # to veto acquisition so a normal desk return can release it
                # even while the underlying semantic mode remains Idle.
                if (
                    self._manual_override
                    and self._override_source == "ambient_relax"
                    and self._ambient_relax_veto_reason() is not None
                ):
                    await self.clear_override(source="ambient_relax")

                if external_off:
                    await asyncio.sleep(60)
                    continue

                await self._maybe_auto_relax()

                # Expired ScreenSync protection does not lift DND or re-enable
                # automation. Keep the rest of the loop and explicit input live.
                refresh_lighting = self._enabled and not self.is_dnd_active()
                if refresh_lighting and not self._manual_override and self._current_mode == "idle":
                    await apply_mode("idle")
                elif (
                    refresh_lighting and not self._manual_override
                    and self._current_mode not in ("idle", "social")
                ):
                    # Re-apply activity mode to pick up day→evening→night transitions.
                    # force_resend=False so dedup in _last_applied_per_light makes
                    # this a true no-op when nothing changed (the common case).
                    self._capture_navigation_evaluation("restoration_tick")
                    await apply_mode(self._current_mode)
                elif (
                    refresh_lighting and self._manual_override
                    and self._override_source == "physical_context_relax"
                ):
                    # Couch Relax is lifecycle-backed by the override path,
                    # which ordinary periodic mode reconciliation skips.
                    # Re-enter the normal pipeline so period changes and the
                    # single 30-minute evolution become eligible; per-light
                    # dedup keeps unchanged ticks writer-free.
                    await apply_mode("relax")

                # Scene drift — subtle variety during long sessions
                if refresh_lighting and not self._manual_override:
                    await self._maybe_drift()

                # Weather-driven music suggestions
                weather_condition = self._get_current_weather_condition()
                if weather_condition != self._last_weather_condition:
                    self._last_weather_condition = weather_condition
                    if weather_condition and self._music_mapper:
                        await self._music_mapper.on_weather_change(
                            weather_condition, self._current_mode,
                        )

                # ML behavioral predictor — runs every cycle for shadow-mode
                # telemetry only. The fusion lane was removed 2026-04-27 after
                # the model collapsed to a single output class (see
                # `project_path_a_checkbacks.md`); shadow logging continues so
                # we can verify a future retrain breaks the degeneracy before
                # rewiring it back into fusion.
                predictor = getattr(self, "_behavioral_predictor", None)
                ml_logger = getattr(self, "_ml_logger", None)
                prediction = None
                if predictor and not self._manual_override:
                    # Pass the same camera + audio context EventLogger
                    # captures at training time so inference sees the
                    # feature shape the model was trained on. Camera
                    # values use the freshness-gated read so a stale
                    # committed value (e.g. user left an hour ago)
                    # doesn't poison the prediction.
                    from backend.services.ml.feature_builder import (
                        latest_audio_class,
                    )
                    camera = self._camera_service
                    forecast_revision = self._mode_transition_revision
                    prediction = await predictor.predict(
                        current_mode=self._current_mode,
                        zone=(
                            self._fresh_camera_attr(
                                camera, "zone", "zone_committed_at",
                            ) if camera else None
                        ),
                        posture=(
                            self._fresh_camera_attr(
                                camera, "posture", "posture_committed_at",
                            ) if camera else None
                        ),
                        audio_class=await latest_audio_class(),
                        lux=getattr(camera, "ema_lux", None) if camera else None,
                    )
                if (
                    prediction
                    and not self._manual_override
                    and self._current_mode in ("idle",)
                ):
                    if not prediction.get("shadow"):
                        confidence = prediction["confidence"]
                        if confidence >= 0.95:
                            await self._apply_idle_prediction(prediction, forecast_revision)
                        elif confidence >= 0.70:
                            # Suggest via WebSocket toast (suppressed during DND
                            # — prediction toasts feel like automation noise to
                            # someone who explicitly asked for quiet)
                            if not self.is_dnd_active():
                                await self._ws_manager.broadcast(
                                    "ml_prediction", prediction
                                )
                            if ml_logger:
                                await ml_logger.log_decision(
                                    predicted_mode=prediction["predicted_mode"],
                                    confidence=confidence,
                                    decision_source="ml",
                                    factors=prediction.get("factors"),
                                    applied=False,
                                )
                    elif ml_logger and forecast_revision == self._mode_transition_revision:
                        # Only tag shadow forecasts from this same Idle interval.
                        await ml_logger.log_decision(
                            predicted_mode=prediction["predicted_mode"],
                            confidence=prediction["confidence"],
                            decision_source="ml",
                            factors={**(prediction.get("factors") or {}), "idle_shadow": True},
                            applied=False,
                        )

                # Rule engine — runs every cycle to keep its fusion vote
                # fresh, even under a manual override. check_rules()
                # internally gates the user-nudge path on current_mode == idle.
                rule_engine = getattr(self, "_rule_engine", None)
                if rule_engine:
                    await rule_engine.check_rules(self._current_mode)
                    # Auto-expire pending rule_suggestions older than 60min so
                    # the Home banner doesn't outlive its usefulness. No-op
                    # when nothing to expire (single indexed query per tick).
                    await rule_engine.expire_stale_pending()

                # Confidence fusion — compute and observe only. Fusion has no
                # mode-actuation authority; promotion requires a separate,
                # explicitly approved authority gate in a future change.
                fusion = getattr(self, "_confidence_fusion", None)
                if fusion:
                    fusion_result = fusion.compute_fusion()
                    if fusion_result:
                        self._last_fusion_result = fusion_result
                        fc = fusion_result["fused_confidence"]
                        fm = fusion_result["fused_mode"]
                        shadow_candidate = None
                        veto_reason = None

                        # Preserve former actuation eligibility and attendance
                        # vetoes as shadow telemetry without granting fusion a
                        # writer path into set_manual_override().
                        if (
                            fusion_result.get("can_override")
                            and not self._manual_override
                            and self._current_mode not in ("idle",)
                            and fm != self._current_mode
                        ):
                            veto_reason = self._attendance_veto_reason()
                            shadow_candidate = "override"
                        elif (
                            fusion_result.get("auto_apply")
                            and not self._manual_override
                            and self._current_mode in ("idle",)
                            and fm != self._current_mode
                        ):
                            veto_reason = self._attendance_veto_reason()
                            shadow_candidate = "auto_apply"

                        # Shadow-log every fusion tick so
                        # compute_accuracy_by_source has per-signal data
                        # to tune weights against. broadcast=False to
                        # avoid flooding the pipeline WebSocket at 1/min.
                        if ml_logger and fusion_result.get("evidence_status") != "insufficient":
                            factors = {
                                "agreement": fusion_result["agreement"],
                                "consensus": fusion_result.get("consensus"),
                                "coverage": fusion_result.get("coverage"),
                                "schema_version": fusion_result.get("schema_version", 1),
                                "agreement_semantics": fusion_result.get("agreement_semantics", "lane_headcount_v1"),
                                "signal_details": fusion_result["signals"],
                                "current_mode": self._current_mode,
                                "action": "shadow",
                            }
                            if shadow_candidate is not None:
                                factors["shadow_candidate"] = shadow_candidate
                            if veto_reason is not None:
                                factors["vetoed_by"] = veto_reason
                            await ml_logger.log_decision(
                                predicted_mode=fm,
                                confidence=fc,
                                decision_source="fusion",
                                factors=factors,
                                applied=False,
                                broadcast=False,
                            )

                # #80: the retired bedroom camera rules are intentionally
                # disconnected. Desktop Bed is location only and cannot
                # initiate Relax, Sleeping or an asleep stamp.

                # Periodic pipeline broadcast — keeps the pipeline view fresh
                # even when no mode changes occur (e.g., time period transitions)
                await self._broadcast_pipeline()

                await asyncio.sleep(60)

            except asyncio.CancelledError:
                logger.info("Automation engine stopped")
                break
            except Exception as e:
                logger.error(f"Automation engine error: {e}", exc_info=True)
                await asyncio.sleep(60)
            finally:
                release_gradient_enrollment(enrollment)

    async def _evaluate_zone_posture_rule(self, now: datetime) -> None:
        """Zone+posture → relax actuation rule.

        Historical replay and direct legacy tests only. No runtime caller.
        The retained setting cannot enable this rule. Desktop Bed supplies
        location only. #138 owns any future wind-down behavior.

        First mode-changing sensor actuation — fires when the camera
        observes bed+reclined sustained for ``ZONE_POSTURE_RULE_DWELL_SECONDS``,
        subject to mode / override / time-of-day / refractory gates. Logs
        ml_decisions with ``decision_source="zone_posture_rule"`` on every
        fire or shadow-would-fire so the pattern is visible.

        Shadow vs live is controlled by ``settings.ZONE_POSTURE_RULE_APPLY``:
        shadow mode logs applied=False and does not call set_manual_override;
        live mode logs applied=True and applies the override. Both paths use
        the same gates, so shadow data is a faithful preview of live
        behavior.
        """
        camera = self._camera_service
        if camera is None:
            return

        # Gate 0: DND suppresses the dwell timer entirely so we don't
        # accumulate a "would have fired" stamp during a quiet window.
        # set_manual_override would block the actuation anyway, but
        # resetting the dwell here keeps shadow logs honest.
        if self.is_dnd_active():
            self._zone_posture_reclined_since = None
            return

        # Gate 1: any active manual override takes precedence — EXCEPT
        # `social`, which we allow the rule to supersede when it's been
        # in place ≥SOCIAL_MIN_AGE. Social tends to outlive its context
        # (guest left, host stayed in social then went to bed); the
        # min-age gate protects an actively-set social from instant override.
        if self._manual_override:
            if self._override_mode != "social":
                self._zone_posture_reclined_since = None
                return
            override_age = (
                (now - self._override_time).total_seconds()
                if self._override_time else 0
            )
            if override_age < ZONE_POSTURE_RULE_SOCIAL_MIN_AGE_SECONDS:
                self._zone_posture_reclined_since = None
                return

        # Gate 2: recent fire suppression — parallels override_timeout_hours
        # so shadow logging cadence matches what live firing would produce.
        # Once a live fire sets an override, gate 1 handles suppression for
        # the full override window; when the override expires this gate lets
        # a fresh dwell accumulate for the next legitimate trigger.
        if self._zone_posture_last_fired_at and (
            (now - self._zone_posture_last_fired_at).total_seconds()
            < self._override_timeout_hours * 3600
        ):
            self._zone_posture_reclined_since = None
            return

        # Gate 2.5: user-clear cooldown. When the user just cleared an
        # override via the dashboard, set_manual_override silently rejects
        # autonomous-source pushes for USER_CLEAR_AUTO_PUSH_COOLDOWN_SECONDS.
        # Without this gate the rule would still meet dwell, log applied=1,
        # and burn its 4h refractory on a fire that set_manual_override
        # threw away — locking the rule out for the rest of the night even
        # after the cooldown expired (2026-05-05 incident). Reset the dwell
        # so a fresh 120s of bed+reclined is required after the cooldown.
        if self._user_cleared_override_at is not None:
            elapsed = (
                (now - self._user_cleared_override_at).total_seconds()
            )
            if elapsed < USER_CLEAR_AUTO_PUSH_COOLDOWN_SECONDS:
                self._zone_posture_reclined_since = None
                return

        # Gate 3: the core condition — committed zone + posture.
        zone = camera.zone
        posture = camera.posture
        if zone != "bed" or posture != "reclined":
            self._zone_posture_reclined_since = None
            return

        # Gate 4: eligible mode. Use override mode when override is active
        # (only social reaches here per gate 1), else current detected mode.
        # Explicit modes other than social (gaming/watching/cooking/sleeping)
        # and relax itself are excluded.
        effective_mode = (
            self._override_mode if self._manual_override else self._current_mode
        )
        if effective_mode not in ZONE_POSTURE_RULE_ELIGIBLE_MODES:
            self._zone_posture_reclined_since = None
            return

        # Gate 5: time-of-day — evening through pre-wake (wraps midnight);
        # weekends also allow afternoon. Without the midnight wrap the rule
        # would silently disengage exactly when it's most needed (the
        # 2026-05-05 incident: bed+reclined at 04:30 ET kept the lights
        # bright because hour=4 failed `hour >= evening_start_hour`).
        is_weekend = now.weekday() >= 5
        schedule = (
            self._schedule_config.weekend if is_weekend
            else self._schedule_config.weekday
        )
        afternoon_ok = (
            is_weekend and now.hour >= ZONE_POSTURE_RULE_WEEKEND_AFTERNOON_HOUR
        )
        evening_ok = (
            now.hour >= schedule.evening_start_hour
            or now.hour < schedule.wake_hour
        )
        if not (afternoon_ok or evening_ok):
            self._zone_posture_reclined_since = None
            return

        # All gates pass — start / continue the dwell timer.
        if self._zone_posture_reclined_since is None:
            self._zone_posture_reclined_since = now
            return

        elapsed = (now - self._zone_posture_reclined_since).total_seconds()
        dwell_required = (
            ZONE_POSTURE_RULE_DWELL_SOCIAL_SECONDS
            if effective_mode == "social"
            else ZONE_POSTURE_RULE_DWELL_SECONDS
        )
        if elapsed < dwell_required:
            return

        # Gate 6: attendance vetoes — even with dwell met, recent desk attendance
        # OR a recent process=working report means the user isn't actually
        # settling in (they're lying back on the bed momentarily while still
        # on the PC). Reset the dwell so a fresh 120s of bed+reclined-with-no-
        # other-activity is required after attendance clears. Same pair of
        # vetoes that gate late_night_rescue + winddown_push since 2026-05-07
        # (commit 0dcb245). Checked here BEFORE the refractory stamp burn —
        # per feedback_rule_refractory_burn_pattern.md, silent-rejection
        # conditions must run before the stamp or the rule locks itself out
        # for 4h on a no-op.
        at_desk = self.is_recently_at_desk()
        process_working = self.is_recent_process_working()
        if at_desk or process_working:
            logger.debug(
                "Zone+posture rule vetoed at fire-time: recently_at_desk=%s "
                "recent_process_working=%s — dwell reset",
                at_desk, process_working,
            )
            self._zone_posture_reclined_since = None
            return

        # Dwell met — fire (live) or shadow-log.
        should_apply = bool(settings.ZONE_POSTURE_RULE_APPLY)
        trigger_reason = "evening" if evening_ok else "weekend_afternoon"
        factors = {
            "zone": zone,
            "posture": posture,
            "current_mode": self._current_mode,
            "effective_mode": effective_mode,
            "dwell_seconds": int(elapsed),
            "dwell_required": int(dwell_required),
            "is_weekend": is_weekend,
            "hour": now.hour,
            "trigger": trigger_reason,
        }

        # Commit the refractory stamp BEFORE any risky await. If
        # set_manual_override raises (transient Hue error, broadcast
        # failure, callback exception), the stamp is already in-memory
        # and persisted, so gate 2 still suppresses for the next 4h
        # instead of letting the rule re-fire on every dwell window.
        self._zone_posture_last_fired_at = now
        self._zone_posture_reclined_since = None
        accent_epoch = self.bedroom_gradient_epoch
        await self._persist_override_state()

        # Source attribution (Commit 3 of multi-camera fusion). Stamped
        # AFTER the refractory commit on purpose — the helper is the only
        # remaining thing between the stamp and the ml_logger row, and
        # `feedback_rule_refractory_burn_pattern.md` mandates "stamp
        # first, telemetry second" so a helper exception can't dodge the
        # refractory. Records which presence source's fresh reading
        # carries the zone/posture the rule fired on, so the
        # fusion-lane-auditor can confirm both cameras are contributing
        # to actual decisions rather than just showing up in
        # /api/camera/status diagnostics.
        self._attach_presence_attribution(factors, zone=zone, posture=posture)

        if should_apply:
            logger.info(
                "Zone+posture rule firing: %s + %s held %.0fs → relax",
                zone, posture, elapsed,
            )
            await self.set_manual_override("relax", source="zone_posture_rule", **self._accent_filter(accent_epoch))
        else:
            logger.info(
                "Zone+posture rule would fire (shadow): %s + %s held %.0fs",
                zone, posture, elapsed,
            )

        ml_logger = getattr(self, "_ml_logger", None)
        if ml_logger:
            await ml_logger.log_decision(
                predicted_mode="relax",
                confidence=1.0,
                decision_source="zone_posture_rule",
                factors=factors,
                applied=should_apply,
            )

    async def _evaluate_watching_sleep_guard(self, now: datetime) -> None:
        """Watching → sleeping guard rule.

        Historical implementation only. No runtime caller. Neither a
        Desktop Bed reading nor a living-room posture implies sleep.

        Catches the "fell asleep with YouTube on the projector" case the
        existing late_night_rescue can't reach (rescue is gated to
        working/idle and skips while a video player is foregrounded).
        Fires when ``mode == watching`` AND the camera observes
        ``zone == bed`` AND ``posture == reclined`` for
        ``WATCHING_SLEEP_GUARD_DWELL_SECONDS`` continuously inside the
        ``late_night`` time period in the historical implementation.

        Gate ordering follows the same silent-rejection-before-stamp-burn
        pattern as ``_evaluate_zone_posture_rule`` (per
        ``feedback_rule_refractory_burn_pattern.md``): every condition
        that can suppress a fire is checked before the refractory stamp
        is committed, so a no-op tick can never lock the rule out for 4h.
        """
        camera = self._camera_service
        if camera is None:
            return

        # Gate 0: DND suppresses the dwell timer. set_manual_override would
        # block the actuation anyway, but resetting the dwell here keeps the
        # "fresh dwell required after DND" semantic.
        if self.is_dnd_active():
            self._watching_sleep_dwell_since = None
            return

        # Gate 1: refractory — if we already fired within the override
        # timeout, suppress. Reset the dwell so a fresh window is required
        # after expiry. Mirrors zone_posture gate 2.
        if self._watching_sleep_guard_last_fired_at and (
            (now - self._watching_sleep_guard_last_fired_at).total_seconds()
            < self._override_timeout_hours * 3600
        ):
            self._watching_sleep_dwell_since = None
            return

        # Gate 2: user-clear cooldown. set_manual_override silently rejects
        # autonomous sources during this window; without an early reset here
        # the rule would burn its 4h refractory on a fire that was thrown
        # away (the 2026-05-05 zone_posture incident pattern). Drop the
        # dwell so a fresh window is required after the cooldown.
        if self._user_cleared_override_at is not None:
            elapsed = (
                (now - self._user_cleared_override_at).total_seconds()
            )
            if elapsed < USER_CLEAR_AUTO_PUSH_COOLDOWN_SECONDS:
                self._watching_sleep_dwell_since = None
                return

        # Gate 3: time-of-day. Only fire inside the late_night period
        # (23:00–wake_hour, weekday/weekend-aware). Outside the window,
        # reset dwell — falling asleep at 21:00 watching a movie isn't
        # the case we're trying to catch.
        if self._get_time_period() != "late_night":
            self._watching_sleep_dwell_since = None
            return

        # Gate 4: effective mode must be watching. With manual_override
        # active that means override_mode; otherwise the detected current
        # mode. Anything else resets dwell.
        effective_mode = (
            self._override_mode if self._manual_override else self._current_mode
        )
        if effective_mode != "watching":
            self._watching_sleep_dwell_since = None
            return

        # Gate 5: stale-override supersedure. If the user just tapped
        # watching from the dashboard, give them at least the dwell window
        # before we override. Beyond that the override is presumed to be
        # "they fell asleep with it set." Mirrors the
        # ZONE_POSTURE_RULE_SOCIAL_MIN_AGE_SECONDS pattern.
        if self._manual_override and self._override_time is not None:
            override_age = (now - self._override_time).total_seconds()
            if override_age < WATCHING_SLEEP_GUARD_OVERRIDE_MIN_AGE_SECONDS:
                self._watching_sleep_dwell_since = None
                return

        # Gate 6: core condition — committed zone + posture, with
        # dark-room continuation tolerance.
        #
        # Starting the dwell still requires a confident lock: zone="bed"
        # AND posture="reclined." That's the only way to be sure the user
        # is actually in bed and not at the desk reclined in their chair.
        #
        # But once dwell has started, darkness should not break it.
        # 2026-05-14 incident: camera locked bed+reclined at 23:00, then
        # lost pose detection as the room darkened past the projector's
        # ambient light. After ABSENT_THRESHOLD frames of no commits,
        # camera.zone / camera.posture cleared to None. The old strict
        # check ("zone != 'bed' or posture != 'reclined'") then reset
        # the dwell on every tick for the rest of the night, and the
        # guard never fired — yet this is exactly the case it exists
        # for. RGB pose detection is not IR-aware; sleeping people make
        # rooms dark; the rule has to tolerate that without firing on
        # someone who actually moved away.
        #
        # Continuation policy (only after dwell has started):
        #   - zone None    (cleared by darkness)         → tolerated
        #   - zone "bed"                                 → tolerated
        #   - zone anything else (e.g. "desk")           → reset
        #   - posture None (cleared by darkness)         → tolerated
        #   - posture "reclined"                         → tolerated
        #   - posture "upright"                          → reset
        zone = camera.zone
        posture = camera.posture
        dwell_started = self._watching_sleep_dwell_since is not None

        if dwell_started:
            # Reset only on active contradiction, not on staleness.
            if (
                (zone is not None and zone != "bed")
                or (posture is not None and posture != "reclined")
            ):
                self._watching_sleep_dwell_since = None
                return
        else:
            # Strict lock required to start the dwell.
            if zone != "bed" or posture != "reclined":
                return

        # Stamp the "user is likely still asleep" marker on any tick that
        # observes a confident bed+reclined (not on dark-room continuation
        # ticks where zone/posture are None — those tolerate staleness but
        # don't constitute a fresh observation). Consumed by
        # `_is_likely_still_asleep` to gate the morning brightness ramp
        # and watching mode's late_night→day transition.
        if zone == "bed" and posture == "reclined":
            self._last_bed_reclined_during_watching_at = now

        # All gates pass — accumulate dwell.
        if self._watching_sleep_dwell_since is None:
            self._watching_sleep_dwell_since = now
            return
        elapsed = (now - self._watching_sleep_dwell_since).total_seconds()
        if elapsed < WATCHING_SLEEP_GUARD_DWELL_SECONDS:
            return

        # Dwell met — commit refractory stamp BEFORE the await on
        # set_manual_override, same reasoning as the zone+posture rule:
        # if the override raises, the stamp prevents re-fire on every tick.
        self._watching_sleep_guard_last_fired_at = now
        self._watching_sleep_dwell_since = None
        accent_epoch = self.bedroom_gradient_epoch
        await self._persist_override_state()

        factors = {
            "zone": zone,
            "posture": posture,
            "ambient_lux": getattr(camera, "ema_lux", None),
            "current_mode": self._current_mode,
            "effective_mode": effective_mode,
            "dwell_seconds": int(elapsed),
            "dwell_required": WATCHING_SLEEP_GUARD_DWELL_SECONDS,
            "hour": now.hour,
        }
        # Preserve the source annotation for historical inputs only.
        self._attach_presence_attribution(factors, zone=zone, posture=posture)

        logger.info(
            "Watching-sleep guard firing: bed+reclined held %.0fmin "
            "in late_night while watching → sleeping",
            elapsed / 60,
        )
        await self.set_manual_override(
            "sleeping", source="watching_sleep_guard", **self._accent_filter(accent_epoch),
        )

        ml_logger = getattr(self, "_ml_logger", None)
        if ml_logger:
            await ml_logger.log_decision(
                predicted_mode="sleeping",
                confidence=1.0,
                decision_source="watching_sleep_guard",
                factors=factors,
                applied=True,
            )

    async def _poll_soft_external_off(self, hue) -> None:
        observe_power = getattr(hue, "observe_power", None)
        if not callable(observe_power):
            return  # Normalized inventory alone cannot qualify a power edge.
        poll = self._external_off_poll = asyncio.Event()
        authority = self._transition_boundary.authority
        # Lifecycle and global owner changes still supersede the read. Native
        # Hue power currency is independent of fixture stamps and color ACKs.
        bedside = self._bedroom_gradient.fixture
        lifecycle = authority.issue("external_off_poll", [])
        try:
            lights, observation = await observe_power()
            if observation is None:
                return
            ids = frozenset(light.get("light_id") for light in lights)
            complete = (
                set(ALL_LIGHT_IDS) <= ids and len(ids) == len(lights)
                and (bedside is None or bedside.binding.light_id in ids)
                and all(light.get("reachable") is True and type(light.get("on")) is bool
                        for light in lights)
            )
            lit_ids = frozenset(light["light_id"] for light in lights if light.get("on") is True)
            with authority.publication_gate():
                if (
                    self._external_off_poll is not poll or self._hue is not hue
                    or self._bedroom_gradient.fixture is not bedside
                    or not hue.connected or not authority._valid_raw(lifecycle)
                ):
                    return
                previous = self._external_off_lit_snapshot
                same_source = (
                    previous is not None and previous.hue is hue and previous.bridge is observation.bridge
                )
                complete = complete and hue.known_light_ids <= ids
                if observation.generation is None or not hue.power_observation_current(observation):
                    if same_source:
                        pending_dark = previous.pending_dark
                        if (
                            pending_dark is None and observation.generation is not None
                            and complete and previous.light_ids == ids and not lit_ids
                        ):
                            # This inventory was dark before a later power
                            # write, but still needs a current confirmation.
                            pending_dark = _PendingExternalOffRead(
                                observation.generation, observation.read_completed_ns,
                            )
                        self._external_off_lit_snapshot = replace(
                            previous, needs_recheck=True, pending_dark=pending_dark,
                        )
                    return
                if not complete:
                    if previous is not None and not previous.needs_recheck:
                        self._external_off_lit_snapshot = None
                    return
                if lit_ids:
                    self._external_off_lit_snapshot = ExternalOffLitSnapshot(
                        hue, observation.bridge, ids, lit_ids, observation.generation,
                    )
                else:
                    self._external_off_lit_snapshot = None
                    if same_source and previous.light_ids == ids:
                        latest_receipt_generation = observation.generation
                        dark_completed_ns = observation.read_completed_ns
                        if previous.pending_dark is not None:
                            latest_receipt_generation = previous.pending_dark.power_generation
                            dark_completed_ns = previous.pending_dark.completed_ns
                        authored_offs = {
                            light_id for light_id, generation in observation.off_ack_generations
                            if previous.power_generation < generation <= latest_receipt_generation
                        }
                        if previous.lit_ids - authored_offs:
                            authority._record_manual_dark_edge(dark_completed_ns)
        finally:
            poll.set()

    def manual_relight_power_known(self) -> bool:
        previous = self._external_off_lit_snapshot
        poll = self._external_off_poll
        return previous is None or (
            not previous.needs_recheck and (poll is None or poll.is_set())
        )

    async def recheck_manual_relight_power(self) -> bool:
        # Resolve any already-started observation before releasing a queued On
        # to Hue. A read overlapping a power write needs a new inventory after
        # that write has left the serial boundary. Partial reads cannot resolve it.
        while (poll := self._external_off_poll) is not None and not poll.is_set():
            await poll.wait()
        if not self.manual_relight_power_known():
            hue = self._hue
            if hue is None or not hue.connected:
                return False
            await self._poll_soft_external_off(hue)
        return self.manual_relight_power_known()

    async def _check_external_off(self) -> bool:
        """
        Check if all lights were turned off externally (e.g., Alexa geofence).

        If detected, suppress automation to avoid fighting with Alexa.
        Returns True if we should skip this cycle.
        """
        hue = self._hue
        if not hue or not hue.connected:
            self._external_off_poll = None
            self._external_off_lit_snapshot = None
            return self._external_off_detected

        if self._external_off_detected and not (self._away_hold or self._host_return_hold):
            await self._poll_soft_external_off(hue)
            return self._external_off_detected

        self._external_off_poll = None
        self._external_off_lit_snapshot = None
        bedside = self._bedroom_gradient.fixture
        previous = bedside.last_command if bedside is not None else None
        read_power = getattr(hue, "get_power_lights", None)
        lights = await (read_power() if callable(read_power) else hue.get_all_lights())
        if bedside is not self._bedroom_gradient.fixture:
            return self._external_off_detected
        if bedside is not None:
            # A missing or unknown adopted light cannot prove a dark room.
            observed = [light for light in lights or () if light.get("light_id") == bedside.binding.light_id]
            if len(observed) != 1 or type(observed[0].get("on")) is not bool or observed[0].get("reachable") is not True:
                return self._external_off_detected
        # HueService returns [] when a bridge read is unavailable (including
        # while its circuit breaker is open). An empty snapshot is therefore
        # unknown state, not evidence that every light was externally turned
        # off. In particular, all([]) is True and would otherwise arm a stale
        # external-off latch that suppresses later autonomous/celebration
        # lighting until a new physical-presence transition occurs.
        if not lights:
            return self._external_off_detected

        all_off = all(not light.get("on", False) for light in lights)

        if all_off and not self._external_off_detected:
            # A complete dark inventory contradicts the earlier On receipt.
            # Never evict a newer command or alter a manual hold on detection.
            if (
                bedside is not None and previous is not None and previous.get("on") is True
                and bedside.last_command is previous and self._hue is hue and hue.connected
                and len(lights) == len(ALL_LIGHT_IDS) + 1
                and all(type(light.get("light_id")) is str and light.get("reachable") is True
                        and light.get("on") is False for light in lights)
                and {light.get("light_id") for light in lights} == {*ALL_LIGHT_IDS, bedside.binding.light_id}
            ):
                bedside.last_command = None
            self._overnight_awake_at = None
            self._external_off_detected = True
            self._invalidate_external_light_owners("external_off")
            await self._refresh_camera_owner_if_current(self.current_mode, self._mode_transition_revision)
            logger.info("All lights off (external) — suppressing auto-control")
            return True

        return self._external_off_detected

    # ------------------------------------------------------------------
    # Broadcasting
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Decision pipeline snapshot
    # ------------------------------------------------------------------

    def _build_pipeline_state(self) -> dict[str, Any]:
        """Snapshot all active inputs, priority resolution, and final output."""
        now = datetime.now(tz=TZ)
        mode = self.current_mode
        effective_mode = self.effective_mode
        effective_source = self.effective_source
        period = self._get_time_period()

        # --- Inputs ---
        manual_input = {
            "active": self._manual_override,
            "mode": self._override_mode,
            "set_at": (
                self._override_time.isoformat()
                if self._override_time else None
            ),
        }

        activity_priority = MODE_PRIORITY.get(self._current_mode, 0)
        activity_input = {
            "active": self._current_mode not in ("idle",)
            or self._mode_source == "process",
            "mode": self._current_mode,
            "source": self._mode_source,
            "priority": activity_priority,
            "last_change": (
                self._last_activity_change.isoformat()
                if self._last_activity_change else None
            ),
        }

        ambient_input = {
            "active": self._current_mode == "social"
            and self._mode_source == "ambient",
            "mode": "social" if (
                self._current_mode == "social"
                and self._mode_source == "ambient"
            ) else None,
        }

        # Screen sync state from the service reference
        sync = self._screen_sync
        screen_active = (
            mode in SCREEN_SYNC_MODES
            and sync is not None
            and sync.last_color_at is not None
        )
        screen_input = {
            "active": screen_active,
            "target_light": sync._target_light if sync else "2",
            "last_color_at": (
                sync.last_color_at.isoformat()
                if sync and sync.last_color_at else None
            ),
            "source": sync.last_source if sync else None,
        }

        time_input = {
            "period": period,
            "schedule_type": "weekday" if now.weekday() < 5 else "weekend",
            "applies": mode in ("idle",)
            and not self._manual_override,
        }

        override_scene = self._scene_overrides.get(mode, {}).get(period)
        override_source = self._scene_override_sources.get(mode, {}).get(period)
        scene_key = (
            (mode, period, override_scene, override_source or "bridge")
            if override_scene is not None else None
        )
        scene_override_applied = (
            scene_key is not None and self._active_scene_override_key == scene_key
        )
        scene_input = {
            "active": override_scene is not None,
            "applied": scene_override_applied,
            "scene_id": override_scene,
            "source": override_source,
        }

        weather_condition = self._get_current_weather_condition()
        weather_effect = self._get_weather_effect()
        functional_weather_multiplier = _get_functional_weather_multiplier(
            mode, period, weather_condition,
        )
        functional_weather_applies = (
            weather_condition is not None and functional_weather_multiplier != 1.0
        )
        functional_weather_light_ids = (
            sorted(_get_functional_weather_light_ids(mode))
            if functional_weather_applies else []
        )
        aesthetic_weather_applies = (
            weather_condition is not None and mode not in WEATHER_SKIP_MODES
        )
        effect_override_eligible = weather_effect if (
            weather_effect
            and mode not in WEATHER_EFFECT_SKIP_MODES
            and not EFFECT_AUTO_MAP.get(mode, {}).get(period)
        ) else None
        eligible_policies = []
        if functional_weather_applies:
            eligible_policies.append("functional_brightness")
        if aesthetic_weather_applies:
            eligible_policies.append("aesthetic_transform")
        if effect_override_eligible:
            eligible_policies.append("dynamic_effect")
        policies = [] if scene_override_applied else eligible_policies
        effect_override = None if scene_override_applied else effect_override_eligible
        weather_input = {
            "condition": weather_condition,
            "effect_override": effect_override,
            "applies": bool(policies),
            "policies": policies,
            "eligible_policies": eligible_policies,
            "suppressed_by": "scene_override" if scene_override_applied and eligible_policies else None,
            "functional_multiplier": functional_weather_multiplier,
            "functional_light_ids": functional_weather_light_ids,
            "aesthetic_transform": aesthetic_weather_applies,
        }

        brightness_mult = self._mode_brightness.get(mode, 1.0)
        brightness_input = {
            "multiplier": brightness_mult,
            "applies": brightness_mult != 1.0,
        }

        inputs = {
            "manual_override": manual_input,
            "activity": activity_input,
            "ambient": ambient_input,
            "screen_sync": screen_input,
            "time_of_day": time_input,
            "weather": weather_input,
            "brightness": brightness_input,
            "scene_override": scene_input,
        }

        # --- Resolution ---
        if self._manual_override:
            winning = "manual_override"
            reason = (
                f"Manual override to {self._override_mode}"
                f" (set {self._format_ago(self._override_time)})"
            )
        elif self._current_mode not in ("idle",):
            winning = "activity"
            reason = (
                f"{self._current_mode.title()} detected via "
                f"{self._mode_source} (priority {activity_priority})"
            )
        else:
            winning = "time_of_day"
            reason = f"No activity — using {period} time rules"

        resolution = {
            "winning_input": winning,
            "reason": reason,
            "effective_mode": effective_mode,
            "effective_source": effective_source,
        }

        # --- Output ---
        output = {
            "mode": effective_mode,
            "time_period": period,
            "effect": self._active_effect_name,
            "brightness_multiplier": brightness_mult,
            "lights": dict(self._last_applied_per_light),
            "living_room_atmosphere": (
                self.get_living_room_atmosphere_status()
            ),
        }

        # Add fusion state
        fusion_data = getattr(self, "_last_fusion_result", None)

        return {
            "timestamp": now.isoformat(),
            "inputs": inputs,
            "resolution": resolution,
            "output": output,
            "fusion": fusion_data,
        }

    @staticmethod
    def _format_ago(dt: Optional[datetime]) -> str:
        """Format a datetime as a human-readable 'X ago' string."""
        if not dt:
            return "unknown"
        delta = datetime.now(tz=TZ) - dt
        minutes = int(delta.total_seconds() / 60)
        if minutes < 1:
            return "just now"
        if minutes < 60:
            return f"{minutes}m ago"
        hours = minutes // 60
        return f"{hours}h {minutes % 60}m ago"

    @property
    def pipeline_history(self) -> list[dict]:
        """Pipeline snapshot ring for the /api/automation/pipeline view."""
        return self._pipeline.history

    async def _broadcast_pipeline(self) -> None:
        """Broadcast pipeline state to all WebSocket clients (throttled)."""
        await self.evaluate_living_room_context(trigger="pipeline_publish")
        await self._pipeline.broadcast()

    async def _broadcast_mode(self) -> None:
        """Broadcast the current mode to all WebSocket clients."""
        await self._ws_manager.broadcast("mode_update", {
            "mode": self.current_mode,
            "source": self.mode_source,
            "house_state": self.house_state,
            "activity": self.activity,
            "manual_override": self._manual_override,
            "override_source": self.override_source,
            "override_user_owned": self.override_user_owned,
            "time_period": self._get_time_period(),
        })
        await self._broadcast_pipeline()
