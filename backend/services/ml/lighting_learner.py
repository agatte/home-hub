"""Adaptive lighting preference learner.

Learns per-light brightness/color preferences from manual adjustment
history using an exponential moving average (EMA).  Produces an overlay
dict that merges on top of the hardcoded ``ACTIVITY_LIGHT_STATES`` in
the automation engine — learned values replace defaults only for
(light, mode, period) combos with enough data.

No external ML libraries required — pure math.
"""

import logging
import json
import os
import re
import tempfile
from pathlib import Path
from copy import deepcopy
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from statistics import median
from typing import Any, Optional
from uuid import uuid4

from sqlalchemy import select

from backend.database import async_session
from backend.models import LightAdjustment
from backend.services.ml.feature_builder import get_time_period
from backend.services.ml.health_mixin import HealthTrackable
from backend.services.ml.model_manager import ModelManager
from backend.services.weather_class import WEATHER_ANY, WEATHER_OBSERVED

logger = logging.getLogger("home_hub.ml")

# Minimum number of manual adjustments per (light, mode, period, weather="any")
# before we trust the learned value over the hardcoded default. Higher for the
# weather-agnostic "any" bucket because it's the cross-condition baseline —
# more samples reduce noise from mixing weathers.
MIN_ADJUSTMENTS = 5

# Minimum samples for a WEATHER-SPECIFIC bucket. Lower than MIN_ADJUSTMENTS
# because the variance is naturally smaller inside a single weather class
# (the user's storm-time preference doesn't blend with their sunny-day one).
# Matches the threshold the brightness-suggestion scanner uses to decide
# whether a bucket is "consistent enough" to surface.
MIN_ADJUSTMENTS_WEATHER = 3

# EMA decay factor — recent adjustments weighted ~3x more than older ones.
EMA_ALPHA = 0.3

# Light properties we learn from manual adjustments and their Hue ranges.
# Legacy inferred brightness can contain zero. Accepted targets must be on-range.
LEARNABLE_PROPERTY_RANGES = {
    "bri": (0, 254), "hue": (0, 65535), "sat": (0, 254), "ct": (153, 500),
}

# Only learn from user-initiated triggers (not automation or scenes).
USER_TRIGGERS = ("ws", "rest", "all_lights")

# A single slider drag in the dashboard emits ~5-10 WS events at ~250ms
# throttle — each one a separate `light_adjustments` row with trigger="ws".
# Without dedup the learner counts every mid-drag step as an independent
# "you set this" signal: 1 drag = up to 10 fake samples, biased toward the
# drag's transit values rather than the rest value. Collapse consecutive
# same-bucket rows within this window into one observation (last row =
# drag-end).
DRAG_CLUSTER_SECONDS = 3.0

# Kitchen pair: L3 + L4 must learn identical values in pair-enforced modes
# (CLAUDE.md kitchen-pair invariant). Pooling lives in `recalculate`; other
# modes (relax/sleeping/idle/custom scenes) keep independent EMAs.
PAIR_ENFORCED_MODES = frozenset({
    "working", "gaming", "watching", "cooking", "social", "gameday",
})
KITCHEN_PAIR_IDS = ("3", "4")

LIGHT_ID_TO_ROOM: dict[str, str] = {
    "1": "living_room",
    "2": "bedroom",
    "3": "kitchen",
    "4": "kitchen",
    "5": "bedroom",
    "6": "living_room",
}

ROOM_LIGHT_IDS: dict[str, tuple[str, ...]] = {
    "living_room": ("1", "6"),
    "bedroom": ("2", "5"),
    "kitchen": ("3", "4"),
}

SUGGESTION_MIN_SAMPLES = 5
SUGGESTION_MIN_DISTINCT_DAYS = 3
MIN_DIRECTIONAL_RATIO = 0.70
ROOM_VARIANCE_RATIO = 0.75
TZ = ZoneInfo("America/Indiana/Indianapolis")
_CONTEXT_TOKEN = re.compile(r"[a-z][a-z0-9_]*")
_PERIODS = frozenset({"day", "evening", "night", "late_night"})
_WEATHERS = WEATHER_OBSERVED | {WEATHER_ANY}

# Stage 1 reads and maintains existing v2 confirmations. Creating a v2 file
# from legacy storage requires the separately approved Stage 2 code change.
CREATE_CONFIRMED_BRIGHTNESS_SNAPSHOTS = False


def valid_brightness_context(mode: object, period: object, weather: object, zone: object) -> bool:
    """Validate components before joining them into one exact slot key."""
    return (
        isinstance(mode, str) and len(mode) <= 50 and bool(_CONTEXT_TOKEN.fullmatch(mode))
        and isinstance(period, str) and period in _PERIODS
        and isinstance(weather, str) and weather in _WEATHERS
        and (zone is None or (isinstance(zone, str) and len(zone) <= 20
                              and bool(_CONTEXT_TOKEN.fullmatch(zone))))
    )


def has_complete_kitchen_pair(mode: str, targets: dict[str, int]) -> bool:
    if mode not in PAIR_ENFORCED_MODES or not targets.keys() & KITCHEN_PAIR_IDS:
        return True
    front, back = KITCHEN_PAIR_IDS
    return front in targets and back in targets and targets[front] == targets[back]


def valid_brightness_targets(targets: object) -> bool:
    return isinstance(targets, dict) and bool(targets) and all(
        lid in LIGHT_ID_TO_ROOM and type(bri) is int and 1 <= bri <= 254
        for lid, bri in targets.items()
    )


def _valid_effective_preferences(effective: object) -> bool:
    return isinstance(effective, dict) and all(
        isinstance(lights, dict) and all(
            isinstance(values, dict) and bool(values) and all(
                field in LEARNABLE_PROPERTY_RANGES and type(value) is int
                and LEARNABLE_PROPERTY_RANGES[field][0] <= value <= LEARNABLE_PROPERTY_RANGES[field][1]
                for field, value in values.items()
            )
            for values in lights.values()
        )
        for lights in effective.values()
    )


class LightingResetInProgress(RuntimeError):
    """An earlier reset request still owns the reset operation."""


class LightingPreferenceCommitError(OSError):
    """Persistence outcome, distinct from immediate lighting application."""

    def __init__(self, outcome: str, message: str):
        super().__init__(message)
        self.outcome = outcome


class LightingPreferenceConflict(LightingPreferenceCommitError):
    def __init__(self, message: str):
        super().__init__("not_committed", message)


class InvalidConfirmedBrightness(ValueError):
    """A selection or replacement falls outside the confirmed brightness contract."""


def _atomic_json(path: Path, data: dict) -> None:
    """Same-directory replace; fsync bytes before commit and directory after.

    A failed replace is reconciled by reading the target, never called rollback.
    Windows has no portable directory fsync: replace is atomic for readers but
    power-loss durability there depends on the filesystem, not this API.
    """
    temporary = None
    replaced = False
    replacing = False
    try:
        encoded = json.dumps(data, indent=2, allow_nan=False).encode("utf-8")
        previous = path.read_bytes() if path.exists() else None
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".lighting-",
                                         suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        replacing = True
        os.replace(temporary, path)
        replaced = True
        if os.name != "nt":
            descriptor = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
    except Exception as exc:
        outcome = "committed" if replaced else "not_committed"
        if replacing and not replaced:
            try:
                current = path.read_bytes() if path.exists() else None
                outcome = ("committed" if current == encoded else
                           "not_committed" if current == previous else "unknown")
            except Exception:
                outcome = "unknown"
        raise LightingPreferenceCommitError(outcome, str(exc)) from exc
    finally:
        if temporary is not None:
            # Only our unique scratch file, never a preference/worktree cleanup.
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                logger.warning("Lighting scratch file retained after failed cleanup")


class LightingPreferenceLearner(HealthTrackable):
    """EMA-based per-light preference learning from manual adjustments.

    Produces an overlay dict keyed by ``(mode, time_period)`` with
    per-light learned values.  The automation engine merges these on
    top of ``ACTIVITY_LIGHT_STATES``.
    """

    def __init__(self, model_manager: ModelManager) -> None:
        self._model_manager = model_manager
        self._preferences: dict[str, dict[str, dict[str, Any]]] = {}
        self._explicit_brightness: dict[str, dict[str, int]] = {}
        self._snapshot_invalid = False
        self._reset_revision = 0
        self._reset_in_progress = False
        self._reset_request_active = False
        self._snapshot_versioned = False
        self._last_suggestion_scan: dict[str, Any] = {
            "candidate_count": 0,
            "rejection_counts": {},
            "scanned_at": None,
        }
        self._init_health_tracking()
        self._load_existing()

    def _load_existing(self) -> None:
        """Load previously computed preferences from model storage."""
        self._confirmation_revision = uuid4().hex
        self._preferences = {}
        self._explicit_brightness = {}
        self._snapshot_invalid = False
        self._snapshot_versioned = False
        path = self._model_manager.data_dir / "lighting_prefs.json"
        try:
            # Lighting's file is authoritative even if metadata/cache is stale.
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            registered = self._model_manager._meta.get("lighting_prefs", {}).get("file")
            if registered and registered != path.name:
                self._snapshot_invalid = True
                logger.error("Noncanonical lighting storage; abstaining pending recovery")
            else:
                logger.info("No existing lighting preferences; starting fresh")
            return
        except (OSError, ValueError):
            self._snapshot_invalid = True
            logger.error("Unreadable lighting snapshot; abstaining")
            return
        if not isinstance(data, dict):
            self._snapshot_invalid = True
            return
        if "schema_version" not in data:
            # Legacy values have unknown per-entry provenance.
            if not _valid_effective_preferences(data):
                self._snapshot_invalid = True
                return
            self._preferences = data
            return
        effective = data.get("effective")
        explicit = data.get("explicit_brightness")
        if (type(data.get("schema_version")) is not int
                or data["schema_version"] != 2
                or set(data) != {"schema_version", "effective", "explicit_brightness"}
                or not _valid_effective_preferences(effective)
                or not isinstance(explicit, dict)):
            self._snapshot_invalid = True
            logger.error("Lighting preference snapshot invalid; writes disabled")
            return
        for slot, lights in explicit.items():
            parts = slot.split(":")
            if (len(parts) not in (3, 4)
                    or not valid_brightness_context(*parts[:3], parts[3] if len(parts) == 4 else None)
                    or not valid_brightness_targets(lights)
                    or not has_complete_kitchen_pair(parts[0], lights)):
                self._snapshot_invalid = True
                logger.error("Invalid explicit lighting preference slot or targets")
                return
            for lid, bri in lights.items():
                if effective.get(slot, {}).get(lid, {}).get("bri") != bri:
                    self._snapshot_invalid = True
                    logger.error("Lighting explicit preference snapshot inconsistent")
                    return
        self._preferences = effective
        self._explicit_brightness = explicit
        self._snapshot_versioned = True

    @property
    def reset_revision(self) -> int:
        return self._reset_revision

    @property
    def reset_in_progress(self) -> bool:
        return self._reset_in_progress

    def begin_reset(self) -> int:
        """Fence old queries/acceptances before storage or database awaits.

        Failure leaves the fence closed until a deliberate reset retry. An empty
        snapshot, rather than deletion, retains the later-format rollback target.
        """
        if self._reset_request_active:
            raise LightingResetInProgress("Lighting reset already running")
        self._reset_request_active = True
        self._reset_revision += 1
        self._reset_in_progress = True
        try:
            self._confirmation_revision = uuid4().hex
            self._save_preference_snapshot({}, {}, metadata={}, resetting=True)
        except BaseException:
            self._reset_request_active = False
            raise
        return self._reset_revision

    def finish_reset(self, revision: int, *, succeeded: bool = True) -> None:
        if revision == self._reset_revision and self._reset_request_active:
            self._reset_request_active = False
            self._reset_in_progress = not succeeded

    def clear_preferences(self) -> None:
        """Deliberately reset both storage and memory, retaining input format."""
        revision = self.begin_reset()
        self.finish_reset(revision)

    def _save_preference_snapshot(
        self,
        effective: dict[str, dict[str, dict[str, Any]]],
        explicit: dict[str, dict[str, int]],
        *,
        metadata: dict[str, Any],
        resetting: bool = False,
        version_on_commit: bool = False,
    ) -> None:
        """Preserve format unless committing a new accepted offer."""
        if self._snapshot_invalid or (self._reset_in_progress and not resetting):
            raise LightingPreferenceCommitError(
                "not_committed", "Lighting preferences blocked by invalid storage or reset",
            )
        if not _valid_effective_preferences(effective):
            raise LightingPreferenceCommitError("not_committed", "Invalid learned light values")
        versioned = self._snapshot_versioned or version_on_commit
        payload = ({"schema_version": 2, "effective": effective,
                    "explicit_brightness": explicit} if versioned else effective)
        # New offers also supersede an open editor when they repeat the same values.
        revision = (uuid4().hex if version_on_commit or explicit != self._explicit_brightness
                    else self._confirmation_revision)
        manager = self._model_manager
        path = manager.data_dir / "lighting_prefs.json"
        # Pre-register the canonical filename for pre-bridge readers. Metadata
        # contains no preference authority and may describe the previous commit.
        projection = {**manager._meta.get("lighting_prefs", {}), **metadata,
                      "file": path.name, "status": "active",
                      "version": datetime.now(timezone.utc).isoformat()}
        projected_meta = {**manager._meta, "lighting_prefs": projection}
        try:
            _atomic_json(manager.data_dir / "model_meta.json", projected_meta)
        except Exception as exc:
            raise LightingPreferenceCommitError("not_committed", "Lighting registration failed") from exc
        manager._meta = projected_meta
        try:
            _atomic_json(path, payload)
        except LightingPreferenceCommitError as exc:
            if exc.outcome == "committed":
                self._publish_snapshot(effective, explicit, payload, versioned, revision)
            elif exc.outcome == "unknown":
                self._snapshot_invalid = True
                self._preferences = {}
                self._explicit_brightness = {}
                manager._models.pop("lighting_prefs", None)
            raise
        self._publish_snapshot(effective, explicit, payload, versioned, revision)

    def _publish_snapshot(self, effective, explicit, payload, versioned: bool, revision: str) -> None:
        self._preferences = effective
        self._snapshot_versioned = versioned
        self._confirmation_revision = revision
        self._explicit_brightness = explicit if self._snapshot_versioned else {}
        self._snapshot_invalid = False
        self._model_manager._models["lighting_prefs"] = payload

    @staticmethod
    def _preserve_explicit_brightness(
        inferred: dict[str, dict[str, dict[str, Any]]],
        explicit: dict[str, dict[str, int]],
    ) -> dict[str, dict[str, dict[str, Any]]]:
        """Preserve exact-slot accepted brightness, not unrelated color."""
        effective = deepcopy(inferred)
        for slot, lights in explicit.items():
            for lid, bri in lights.items():
                effective.setdefault(slot, {}).setdefault(lid, {})["bri"] = bri
        return effective

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_overlay(
        self,
        mode: str,
        time_period: str,
        weather_class: str = WEATHER_ANY,
        zone: Optional[str] = None,
    ) -> Optional[dict[str, dict]]:
        """Return learned per-light values for a mode + period + context."""
        try:
            weather = weather_class or WEATHER_ANY
            keys = [self._slot_key(mode, time_period, WEATHER_ANY)]
            if weather != WEATHER_ANY:
                keys.append(self._slot_key(mode, time_period, weather))
            if zone:
                keys.append(self._slot_key(mode, time_period, WEATHER_ANY, zone))
                if weather != WEATHER_ANY:
                    keys.append(self._slot_key(mode, time_period, weather, zone))
        except Exception as exc:
            self._track_predict(False, exc)
            logger.warning("Lighting overlay lookup failed: %s", exc)
            return None
        self._track_predict(True)

        merged: dict[str, dict] = {}
        for key in keys:
            for lid, prefs in (self._preferences.get(key) or {}).items():
                merged[lid] = dict(prefs)
        return merged or None

    @staticmethod
    def _slot_key(
        mode: str,
        time_period: str,
        weather_class: str,
        zone: Optional[str] = None,
    ) -> str:
        base = f"{mode}:{time_period}:{weather_class}"
        return f"{base}:{zone}" if zone else base

    def has_weather_pref(
        self,
        mode: str,
        time_period: str,
        weather_class: str,
    ) -> set[str]:
        """Return the set of light_ids with a WEATHER-SPECIFIC learned bri.

        Used by the heuristic fade-out gate (Layer 5): lights in this set
        skip ``apply_functional_weather_brightness`` because the learner
        has accumulated evidence for the exact (mode, period, weather)
        bucket. The "any" bucket is intentionally excluded — that's the
        cross-condition baseline, not a weather-specific preference.
        """
        if weather_class == WEATHER_ANY:
            return set()
        overlay = self._preferences.get(
            f"{mode}:{time_period}:{weather_class}",
        ) or {}
        return {lid for lid, prefs in overlay.items() if "bri" in prefs}

    async def write_learned_pref(
        self,
        light_id: str,
        mode: str,
        time_period: str,
        weather_class: str,
        bri: int,
        zone_at_time: Optional[str] = None,
    ) -> None:
        """Persist a single target from an accepted brightness offer.

        Pair-enforced targets must be supplied together to write_learned_prefs.
        """
        await self.write_learned_prefs(
            {light_id: bri}, mode, time_period, weather_class, zone_at_time,
        )

    async def write_learned_prefs(
        self, targets: dict[str, int], mode: str, time_period: str,
        weather_class: str, zone_at_time: Optional[str] = None,
        *, expected_reset_revision: Optional[int] = None,
    ) -> None:
        self.commit_suggestion_brightness(
            targets, mode, time_period, weather_class, zone_at_time,
            expected_reset_revision=expected_reset_revision,
        )

    @property
    def confirms_suggestion_brightness(self) -> bool:
        return self._snapshot_versioned or CREATE_CONFIRMED_BRIGHTNESS_SNAPSHOTS

    def commit_suggestion_brightness(
        self, targets: dict[str, int], mode: str, time_period: str,
        weather_class: str, zone_at_time: Optional[str] = None,
        *, expected_reset_revision: Optional[int] = None,
    ) -> None:
        """Commit the exact targets of a newly accepted brightness offer.

        Reset wins over acceptances begun before its fence. Acceptances committed
        before reset are deliberately cleared; new ones are blocked during reset.
        """
        if (self._reset_in_progress or (expected_reset_revision is not None
                and expected_reset_revision != self._reset_revision)):
            raise LightingPreferenceCommitError("not_committed", "Lighting reset superseded acceptance")
        if not valid_brightness_context(mode, time_period, weather_class, zone_at_time):
            raise LightingPreferenceCommitError("not_committed", "Invalid brightness context")
        if not valid_brightness_targets(targets):
            raise LightingPreferenceCommitError("not_committed", "Invalid brightness targets")
        if not has_complete_kitchen_pair(mode, targets):
            raise LightingPreferenceCommitError(
                "not_committed", "Both kitchen lights must have matching brightness targets",
            )
        slot_key = self._slot_key(mode, time_period, weather_class, zone_at_time)
        confirms = self.confirms_suggestion_brightness
        explicit = deepcopy(self._explicit_brightness)
        accepted = {slot_key: targets}
        if confirms:
            explicit.setdefault(slot_key, {}).update(targets)
        effective = self._preserve_explicit_brightness(self._preferences, accepted)
        self._save_preference_snapshot(
            effective, explicit,
            version_on_commit=confirms,
            metadata={
                "lights_with_learned_values": len({
                    lid for lights in effective.values() for lid in lights
                }),
                "learned_combos": sum(len(lights) for lights in effective.values()),
                "last_write_source": "suggestion_accept",
            },
        )
        logger.info("Learned brightness batch written: slot=%s targets=%s", slot_key, targets)

    def change_confirmed_brightness(
        self, expected_brightness: dict[str, int], mode: str, time_period: str,
        weather_class: str, zone_at_time: Optional[str] = None,
        *, expected_revision: str, replacement: Optional[int] = None,
    ) -> None:
        """Replace or remove brightness for one exact confirmation, without actuation."""
        if not valid_brightness_context(mode, time_period, weather_class, zone_at_time):
            raise InvalidConfirmedBrightness("Invalid brightness context")
        if not valid_brightness_targets(expected_brightness):
            raise InvalidConfirmedBrightness("Invalid expected brightness")
        paired = mode in PAIR_ENFORCED_MODES and bool(expected_brightness.keys() & KITCHEN_PAIR_IDS)
        if (len(expected_brightness) != (2 if paired else 1)
                or not has_complete_kitchen_pair(mode, expected_brightness)):
            raise InvalidConfirmedBrightness("Select one fixture or a complete kitchen pair")
        if replacement is not None and (type(replacement) is not int or not 1 <= replacement <= 254):
            raise InvalidConfirmedBrightness("Invalid replacement brightness")
        if (self._snapshot_invalid or self._reset_in_progress
                or expected_revision != self._confirmation_revision):
            raise LightingPreferenceConflict("Lighting preferences are stale or blocked")

        slot = self._slot_key(mode, time_period, weather_class, zone_at_time)
        confirmed = self._explicit_brightness.get(slot, {})
        if not self._snapshot_versioned or any(
            confirmed.get(lid) != bri for lid, bri in expected_brightness.items()
        ):
            raise LightingPreferenceConflict("Confirmed brightness has changed or is absent")
        if replacement is not None and replacement in expected_brightness.values():
            raise InvalidConfirmedBrightness("Replacement brightness is unchanged")

        effective = deepcopy(self._preferences)
        explicit = deepcopy(self._explicit_brightness)
        for lid in expected_brightness:
            if replacement is not None:
                explicit[slot][lid] = replacement
                effective[slot][lid]["bri"] = replacement
                continue
            del explicit[slot][lid]
            del effective[slot][lid]["bri"]
            if not effective[slot][lid]:
                del effective[slot][lid]
        if not explicit[slot]:
            del explicit[slot]
        if not effective[slot]:
            del effective[slot]
        self._save_preference_snapshot(
            effective, explicit,
            metadata={
                "lights_with_learned_values": len({
                    lid for lights in effective.values() for lid in lights
                }),
                "learned_combos": sum(len(lights) for lights in effective.values()),
                "last_write_source": ("confirmed_brightness_forget" if replacement is None
                                      else "confirmed_brightness_correction"),
            },
        )

    def get_preference_report(self, *, include_revision: bool = False) -> dict:
        """Return the effective map and its available exact brightness provenance."""
        report = {"preferences": self._preferences, **self.get_status()}
        if self._snapshot_versioned and not report["persistence_blocked"]:
            report["explicit_brightness"] = self._explicit_brightness
            if include_revision:
                report["confirmation_revision"] = self._confirmation_revision
        return report

    def _count_per_light_combos(self) -> int:
        # Per-light learned entries — matches recalculate()'s metadata.
        return sum(len(lights) for lights in self._preferences.values())

    def get_status(self) -> dict:
        """Return learner status for the API."""
        light_count = len({
            light_id
            for lights in self._preferences.values()
            for light_id in lights
        })
        return {
            "snapshot_format": ("unknown" if self._snapshot_invalid else
                                "version_2" if self._snapshot_versioned else "legacy"),
            "persistence_blocked": self._snapshot_invalid or self._reset_in_progress,
            "learned_slots": len(self._preferences),
            "learned_combos": self._count_per_light_combos(),
            "lights_with_preferences": light_count,
            "min_adjustments": MIN_ADJUSTMENTS,
            "ema_alpha": EMA_ALPHA,
        }

    def get_last_suggestion_scan_status(self) -> dict[str, Any]:
        """Return metadata from the last brightness-suggestion scan."""
        return dict(self._last_suggestion_scan)

    def health(self) -> dict:
        """Health entry for the /health ml block."""
        # No shadow concept. Invalid storage is unhealthy and abstains.
        return HealthTrackable.health(
            self,
            is_shadow=False,
            model_loaded=not self._snapshot_invalid,
            extra={
                "learned_slots": len(self._preferences),
                "learned_combos": self._count_per_light_combos(),
            },
        )

    async def retrain(self) -> None:
        """Recalculate preferences from the full adjustment history.

        Called nightly at 4 AM by ``ModelManager.retrain_all()`` and
        on-demand via ``POST /api/learning/lighting/recalculate``.
        """
        await self.recalculate()

    async def recalculate(self) -> None:
        """Query light_adjustments and recompute EMA preferences.

        Produces two parallel sets of buckets:
          1. **Weather-agnostic** ``{mode}:{period}:any`` from ALL rows
             (NULL weather rows + every classified row). MIN_ADJUSTMENTS=5.
          2. **Weather-specific** ``{mode}:{period}:{weather}`` from rows
             whose weather_class is non-NULL. MIN_ADJUSTMENTS_WEATHER=3.

        ``get_overlay(mode, period, weather)`` merges them at read time —
        weather-specific overrides per-light, "any" is the floor.
        """
        reset_revision = self._reset_revision
        if self._snapshot_invalid or self._reset_in_progress:
            return
        try:
            async with async_session() as session:
                result = await session.execute(
                    select(LightAdjustment)
                    .where(LightAdjustment.trigger.in_(USER_TRIGGERS))
                    .where(LightAdjustment.mode_at_time.isnot(None))
                    .order_by(LightAdjustment.timestamp.asc())
                )
                adjustments = list(result.scalars().all())

            if not adjustments:
                logger.info("No user-initiated light adjustments to learn from")
                return

            # Collapse slider-drag micro-steps before grouping. A single
            # drag emits ~5-10 rows in 1.5s — counting each as an independent
            # observation inflates sample_count and biases EMAs toward
            # transit values rather than rest values.
            pre_collapse = len(adjustments)
            adjustments = self._collapse_drag_clusters(adjustments)
            if pre_collapse != len(adjustments):
                logger.debug(
                    "Collapsed %d → %d adjustments (drag-cluster dedup)",
                    pre_collapse, len(adjustments),
                )

            # Group adjustments into two parallel keyspaces:
            #   any_groups: {light_id}:{mode}:{period}:any           — every row
            #   weather_groups: {light_id}:{mode}:{period}:{weather} — non-NULL only
            any_groups: dict[str, list[LightAdjustment]] = defaultdict(list)
            weather_groups: dict[str, list[LightAdjustment]] = defaultdict(list)
            for adj in adjustments:
                period = get_time_period(adj.timestamp)
                any_key = f"{adj.light_id}:{adj.mode_at_time}:{period}:{WEATHER_ANY}"
                any_groups[any_key].append(adj)
                zone = getattr(adj, "zone_at_time", None)
                if zone:
                    zone_key = (
                        f"{adj.light_id}:{adj.mode_at_time}:{period}:"
                        f"{WEATHER_ANY}:{zone}"
                    )
                    any_groups[zone_key].append(adj)
                weather = getattr(adj, "weather_class", None)
                if weather:
                    w_key = f"{adj.light_id}:{adj.mode_at_time}:{period}:{weather}"
                    weather_groups[w_key].append(adj)
                    if zone:
                        wz_key = (
                            f"{adj.light_id}:{adj.mode_at_time}:{period}:"
                            f"{weather}:{zone}"
                        )
                        weather_groups[wz_key].append(adj)

            # Kitchen-pair pooling: in pair-enforced modes, L3 and L4 share
            # one adjustment stream so they learn identical EMAs. Pooled
            # across both keyspaces. Without this, asymmetric history
            # (2026-04-16 seed: L3=110 vs L4=90) propagates forever and
            # silently desyncs the pendants.
            self._pool_kitchen_pair(any_groups)
            self._pool_kitchen_pair(weather_groups)

            # Compute EMA for each group with enough data
            new_prefs: dict[str, dict[str, dict[str, Any]]] = {}
            learned_count = 0

            for group_key, adjs in any_groups.items():
                if len(adjs) < MIN_ADJUSTMENTS:
                    continue
                light_id, mode, period, tail = group_key.split(":", 3)
                slot_key = f"{mode}:{period}:{tail}"
                learned = self._compute_ema(adjs, min_count=MIN_ADJUSTMENTS)
                if learned:
                    new_prefs.setdefault(slot_key, {})[light_id] = learned
                    learned_count += 1

            for group_key, adjs in weather_groups.items():
                if len(adjs) < MIN_ADJUSTMENTS_WEATHER:
                    continue
                light_id, mode, period, tail = group_key.split(":", 3)
                slot_key = f"{mode}:{period}:{tail}"
                learned = self._compute_ema(
                    adjs, min_count=MIN_ADJUSTMENTS_WEATHER,
                )
                if learned:
                    new_prefs.setdefault(slot_key, {})[light_id] = learned
                    learned_count += 1

            if reset_revision != self._reset_revision or self._reset_in_progress:
                return  # Do not publish a pre-reset history snapshot.
            explicit = deepcopy(self._explicit_brightness)
            effective = self._preserve_explicit_brightness(new_prefs, explicit)
            self._save_preference_snapshot(
                effective, explicit,
                metadata={
                    "lights_with_learned_values": len({
                        lid for lights in effective.values() for lid in lights
                    }),
                    "total_adjustments_used": len(adjustments),
                    "learned_combos": sum(len(lights) for lights in effective.values()),
                },
            )
            logger.info(
                "Lighting preferences recalculated: %d combos from %d adjustments",
                learned_count,
                len(adjustments),
            )

        except Exception as exc:
            logger.error(
                "Failed to recalculate lighting preferences: %s",
                exc,
                exc_info=True,
            )

    async def scan_for_suggestions(
        self,
        *,
        window_days: int = 14,
        ema_alpha: float = EMA_ALPHA,
    ) -> list[dict[str, Any]]:
        """Find brightness-preference buckets ready to be suggested.

        Room-level suggestions are emitted first. They require multiple
        separate adjustment moments across multiple local dates in a
        (room, mode, period, weather) bucket, then carry per-light targets in
        ``light_targets``. The legacy per-light scanner remains as fallback.
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)
        async with async_session() as session:
            result = await session.execute(
                select(LightAdjustment)
                .where(LightAdjustment.timestamp >= cutoff)
                .where(LightAdjustment.weather_class.isnot(None))
                .where(LightAdjustment.trigger.in_(USER_TRIGGERS))
                .where(LightAdjustment.mode_at_time.isnot(None))
                .where(LightAdjustment.bri_after.isnot(None))
            )
            rows = list(result.scalars().all())

        rows = self._collapse_drag_clusters(rows)
        rejection_counts: dict[str, int] = defaultdict(int)

        room_groups: dict[
            tuple[str, str, str, str, Optional[str]], list[LightAdjustment]
        ] = defaultdict(list)
        for row in rows:
            room = LIGHT_ID_TO_ROOM.get(str(row.light_id))
            if not room:
                rejection_counts["unknown_room"] += 1
                continue
            period = get_time_period(row.timestamp)
            room_groups[
                (room, row.mode_at_time, period, row.weather_class, row.zone_at_time)
            ].append(row)

        suggestions: list[dict[str, Any]] = []
        room_covered: set[tuple[str, str, str, str, Optional[str]]] = set()
        for (room, mode, period, weather, zone), adjs in room_groups.items():
            candidate = self._build_room_brightness_candidate(
                room=room,
                mode=mode,
                period=period,
                weather=weather,
                zone=zone,
                adjustments=adjs,
                ema_alpha=ema_alpha,
                rejection_counts=rejection_counts,
            )
            if candidate:
                suggestions.append(candidate)
                for light_id in candidate.get("light_targets", {}):
                    room_covered.add((str(light_id), mode, period, weather, zone))

        groups: dict[
            tuple[str, str, str, str, Optional[str]], list[LightAdjustment]
        ] = defaultdict(list)
        for row in rows:
            period = get_time_period(row.timestamp)
            groups[
                (row.light_id, row.mode_at_time, period, row.weather_class, row.zone_at_time)
            ].append(row)

        from backend.services.light_state_calculator import ACTIVITY_LIGHT_STATES

        for (light_id, mode, period, weather, zone), adjs in groups.items():
            if (str(light_id), mode, period, weather, zone) in room_covered:
                rejection_counts["per_light_covered_by_room"] += 1
                continue
            if mode in PAIR_ENFORCED_MODES and str(light_id) in KITCHEN_PAIR_IDS:
                rejection_counts["per_light_requires_kitchen_pair"] += 1
                continue
            sample_count = len(adjs)
            distinct_days = self._distinct_local_days(adjs)
            if sample_count < SUGGESTION_MIN_SAMPLES:
                rejection_counts["per_light_insufficient_evidence"] += 1
                continue
            if distinct_days < SUGGESTION_MIN_DISTINCT_DAYS:
                rejection_counts["per_light_insufficient_days"] += 1
                continue
            bris = [int(row.bri_after) for row in adjs if row.bri_after is not None]
            mean = sum(bris) / len(bris)
            if mean <= 0:
                rejection_counts["per_light_zero_mean"] += 1
                continue
            if (max(bris) - min(bris)) / mean > 0.20:
                rejection_counts["per_light_too_noisy"] += 1
                continue
            slot_key = self._slot_key(mode, period, weather, zone)
            if zone is None and light_id in self.has_weather_pref(
                mode, period, weather,
            ):
                rejection_counts["per_light_already_learned"] += 1
                continue
            if light_id in (self._preferences.get(slot_key) or {}):
                rejection_counts["per_light_already_learned"] += 1
                continue

            ema = float(bris[0])
            for value in bris[1:]:
                ema = ema * (1 - ema_alpha) + value * ema_alpha
            suggested_bri = round(ema)

            try:
                base = ACTIVITY_LIGHT_STATES[mode][period][light_id].get("bri")
            except (KeyError, AttributeError):
                base = None

            suggestion = {
                "scope": "light",
                "light_id": light_id,
                "mode": mode,
                "period": period,
                "weather_class": weather,
                "zone_at_time": zone,
                "suggested_bri": suggested_bri,
                "sample_count": sample_count,
                "distinct_days": distinct_days,
            }
            if base:
                suggestion["base_bri"] = int(base)
                suggestion["suggested_multiplier"] = round(suggested_bri / base, 2)
            suggestions.append(suggestion)

        self._last_suggestion_scan = {
            "candidate_count": len(suggestions),
            "rejection_counts": dict(rejection_counts),
            "scanned_at": datetime.now(timezone.utc).isoformat(),
        }
        return suggestions

    def _build_room_brightness_candidate(
        self,
        *,
        room: str,
        mode: str,
        period: str,
        weather: str,
        zone: Optional[str],
        adjustments: list[LightAdjustment],
        ema_alpha: float,
        rejection_counts: dict[str, int],
    ) -> Optional[dict[str, Any]]:
        values_by_light: dict[str, list[int]] = defaultdict(list)
        deltas: list[int] = []
        for adj in adjustments:
            if adj.bri_after is None:
                continue
            light_id = str(adj.light_id)
            values_by_light[light_id].append(int(adj.bri_after))
            if adj.bri_before is not None:
                deltas.append(int(adj.bri_after) - int(adj.bri_before))

        sample_count = sum(len(values) for values in values_by_light.values())
        distinct_days = self._distinct_local_days(adjustments)
        if sample_count < SUGGESTION_MIN_SAMPLES:
            rejection_counts["room_insufficient_evidence"] += 1
            return None
        if distinct_days < SUGGESTION_MIN_DISTINCT_DAYS:
            rejection_counts["room_insufficient_days"] += 1
            return None

        nonzero = [delta for delta in deltas if delta]
        if nonzero:
            positives = sum(1 for delta in nonzero if delta > 0)
            negatives = len(nonzero) - positives
            directional_ratio = max(positives, negatives) / len(nonzero)
            if directional_ratio < MIN_DIRECTIONAL_RATIO:
                rejection_counts["room_mixed_direction"] += 1
                return None

        all_values = [value for values in values_by_light.values() for value in values]
        med = float(median(all_values)) if all_values else 0.0
        if med <= 0:
            rejection_counts["room_zero_median"] += 1
            return None
        if len(all_values) >= 3 and (max(all_values) - min(all_values)) / med > ROOM_VARIANCE_RATIO:
            rejection_counts["room_too_noisy"] += 1
            return None

        slot_key = self._slot_key(mode, period, weather, zone)
        learned = self._preferences.get(slot_key) or {}
        learned_weather = self.has_weather_pref(mode, period, weather) if zone is None else set()

        target_lights: dict[str, int] = {}
        for light_id, values in values_by_light.items():
            if light_id in learned or light_id in learned_weather:
                continue
            ema = float(values[0])
            for value in values[1:]:
                ema = ema * (1 - ema_alpha) + value * ema_alpha
            target_lights[light_id] = round(ema)

        if not target_lights:
            rejection_counts["room_already_learned"] += 1
            return None

        if room == "kitchen" and mode in PAIR_ENFORCED_MODES:
            if not all(lid in target_lights for lid in KITCHEN_PAIR_IDS):
                rejection_counts["room_incomplete_kitchen_pair"] += 1
                return None
            paired = round(sum(target_lights[lid] for lid in KITCHEN_PAIR_IDS) / len(KITCHEN_PAIR_IDS))
            target_lights.update(dict.fromkeys(KITCHEN_PAIR_IDS, paired))

        primary_light = sorted(target_lights)[0]
        base_targets: dict[str, int] = {}
        try:
            from backend.services.light_state_calculator import ACTIVITY_LIGHT_STATES
            defaults = ACTIVITY_LIGHT_STATES[mode][period]
            base_targets = {
                lid: int(defaults[lid]["bri"])
                for lid in target_lights
                if lid in defaults and defaults[lid].get("bri") is not None
            }
        except (KeyError, AttributeError, TypeError):
            base_targets = {}

        target_pct = round(sum(target_lights.values()) / len(target_lights) / 254 * 100)
        suggestion: dict[str, Any] = {
            "scope": "room",
            "room": room,
            "mode": mode,
            "period": period,
            "weather_class": weather,
            "zone_at_time": zone,
            "target_pct": target_pct,
            "sample_count": sample_count,
            "distinct_days": distinct_days,
            "light_targets": target_lights,
            "base_targets": base_targets,
            "reason": "repeated_preference",
            "light_id": primary_light,
            "suggested_bri": target_lights[primary_light],
        }
        if primary_light in base_targets:
            base = base_targets[primary_light]
            suggestion["base_bri"] = base
            suggestion["suggested_multiplier"] = round(
                target_lights[primary_light] / base, 2,
            ) if base else None
        return suggestion

    @staticmethod
    def _distinct_local_days(adjustments: list[LightAdjustment]) -> int:
        """Count distinct local calendar dates represented by adjustments."""
        days = set()
        for adj in adjustments:
            ts = adj.timestamp
            if ts is None:
                continue
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            days.add(ts.astimezone(TZ).date())
        return len(days)

    @staticmethod
    def _collapse_drag_clusters(
        rows: list[LightAdjustment],
        window_s: float = DRAG_CLUSTER_SECONDS,
    ) -> list[LightAdjustment]:
        """Collapse slider-drag micro-steps into one observation per cluster.

        A single dashboard slider drag emits one WS event per ~250ms throttle
        tick → 5-10 rows in the table for one user action. Without this
        collapse the learner counts every intermediate step, inflating
        ``sample_count`` and pulling EMAs toward mid-drag transit values
        instead of the rest value.

        Algorithm: walk rows in time order. Consecutive rows sharing the
        same ``(light_id, mode_at_time, weather_class)`` AND within
        ``window_s`` of the previously-kept row are treated as one cluster
        — only the LAST row (drag-end) survives. Different bucket OR a gap
        > window_s starts a new cluster.

        Edge cases:
          * Empty input → empty output.
          * Two real preference moments separated by >window_s → both kept.
          * Kitchen-pair paired writes (L3 then L4 ~250ms apart) cluster
            independently per ``light_id`` — pooling happens afterwards
            in ``_pool_kitchen_pair``.
        """
        if not rows:
            return []
        # Group by bucket first so interleaved paired writes (kitchen-pair
        # drag emits L3@t, L4@t+50ms, L3@t+250ms, L4@t+300ms, ...) don't
        # break consecutive-row detection inside a linear walk.
        per_bucket: dict[
            tuple[Optional[str], Optional[str], Optional[str], Optional[str]],
            list[LightAdjustment],
        ] = defaultdict(list)
        for r in rows:
            per_bucket[
                (r.light_id, r.mode_at_time, r.weather_class, r.zone_at_time)
            ].append(r)

        out: list[LightAdjustment] = []
        for bucket_rows in per_bucket.values():
            bucket_rows.sort(key=lambda r: r.timestamp)
            last_keep = bucket_rows[0]
            for r in bucket_rows[1:]:
                gap = (r.timestamp - last_keep.timestamp).total_seconds()
                if gap <= window_s:
                    last_keep = r  # advance the cluster's tail
                else:
                    out.append(last_keep)
                    last_keep = r
            out.append(last_keep)
        out.sort(key=lambda r: r.timestamp)
        return out

    @staticmethod
    def _pool_kitchen_pair(
        groups: dict[str, list[LightAdjustment]],
    ) -> None:
        """Pool L3 + L4 adjustment streams in pair-enforced modes (in place).

        Works for any keyspace whose key prefix is ``{light_id}:{mode}:{period}:...``.
        """
        processed_pairs: set[tuple[str, str, str]] = set()
        for key in list(groups.keys()):
            parts = key.split(":")
            if len(parts) < 4:
                continue
            light_id, mode, period, tail = parts[0], parts[1], parts[2], ":".join(parts[3:])
            if light_id not in KITCHEN_PAIR_IDS or mode not in PAIR_ENFORCED_MODES:
                continue
            if (mode, period, tail) in processed_pairs:
                continue
            l3_key = f"3:{mode}:{period}:{tail}"
            l4_key = f"4:{mode}:{period}:{tail}"
            pooled = groups.get(l3_key, []) + groups.get(l4_key, [])
            if pooled:
                groups[l3_key] = pooled
                groups[l4_key] = pooled
            processed_pairs.add((mode, period, tail))

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @staticmethod
    def _compute_ema(
        adjustments: list[LightAdjustment],
        min_count: int = MIN_ADJUSTMENTS,
    ) -> dict[str, int]:
        """Compute EMA over a list of adjustments for learnable properties.

        Returns a dict of property → rounded integer value for properties
        that have enough non-None values. ``min_count`` lets weather-specific
        buckets accept fewer samples than the weather-agnostic baseline.
        """
        learned: dict[str, int] = {}

        for prop in LEARNABLE_PROPERTY_RANGES:
            after_attr = f"{prop}_after"
            values = [
                getattr(adj, after_attr)
                for adj in adjustments
                if getattr(adj, after_attr) is not None
            ]
            if len(values) < min_count:
                continue

            # EMA: start from the first value, accumulate
            ema = float(values[0])
            for val in values[1:]:
                ema = ema * (1 - EMA_ALPHA) + val * EMA_ALPHA

            learned[prop] = round(ema)

        return learned
