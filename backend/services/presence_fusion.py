"""Multi-source presence fusion — combines Latitude camera + desktop pc_agent.

As of 2026-05-27 the Latitude camera relocated to the living room: it sees
the couch and produces ``zone=couch`` (its bedroom desk/bed left-right split
is retired). The desktop pc_agent is the bedroom source — it emits ``zone=desk`` on a confident close face or
``zone=bed`` on a calibrated distant pose. Bed carries no posture.

This service merges the two into a single attendance model:

  - ``is_at_desk_fresh()``        — True if ANY source confirms at-desk
  - ``is_strongly_present_any()`` — True if ANY source has a fresh, strong reading
  - ``latest_zone`` for location, ``latest_zone_posture`` for a paired decision
  - ``latest_posture`` for historical diagnostics only
  - ``get_at_desk_attribution()`` — which source most recently confirmed at-desk
  - ``get_sources()``             — per-source freshness for diagnostics

Inputs:
  - Latitude ``CameraService`` registers a callback that fires after each
    frame with a ``PresenceReading(source="latitude", ...)``.
  - Desktop pc_agent POSTs to ``/api/camera/observation`` which routes the
    payload through ``on_observation(reading)``.

The merge layer is intentionally additive: existing Latitude-specific
surfaces (camera page snapshots + lux calibration UI) keep reading
``CameraService`` directly. ``PresenceFusion`` is what mode logic and
attendance vetoes should consult, because it's source-aware.

Future sources (bedroom ESP32-CAM, kitchen Reolink) add their own
``source`` string and submit ``PresenceReading``s via the same endpoint —
no ``PresenceFusion`` code change required unless they unlock new zones
or postures.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from backend.services.decision_clock import DecisionClock, SystemDecisionClock

logger = logging.getLogger("home_hub.presence_fusion")


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Mirrors ``light_state_calculator.ZONE_POSTURE_FRESHNESS_SECONDS`` — the
# attendance gate's max-age for zone/posture commits. Used by mode logic
# and attendance vetoes.
DEFAULT_FRESHNESS_S = 300

# Strong-presence freshness for the transit / desk-exit "is someone here
# right now?" check. ~4 polls at the 2s camera cadence; longer would
# treat brief gaps as continuous presence and defeat absent-dwell.
STRONG_PRESENCE_FRESHNESS_S = 8

# Face confidence ceiling above which the Latitude face path qualifies
# as "strong" on its own (mirrors ``camera_constants.FACE_TRUST_THRESHOLD``
# so the two stay in lockstep — chair-backs / picture frames / wall art
# typically score 0.15-0.50 and don't clear this bar).
LATITUDE_STRONG_FACE_THRESHOLD = 0.70

# Canonical source names. New sources don't need to be enumerated here
# (the merge is dict-keyed by string), but the route layer validates
# inbound payloads against this set.
KNOWN_SOURCES = frozenset({"latitude", "desktop"})

# Forward skew beyond which a STORED reading is considered invalid by
# construction (no honest capture happens in the future). Mirrors the
# route-layer ``clamp_client_timestamp`` tolerance; kept here too as
# defense-in-depth for in-process callers and future ingest paths.
FUTURE_SKEW_TOLERANCE_S = 2.0


@dataclass(frozen=True)
class PresenceReading:
    """One observation from a single presence source."""

    source: str
    captured_at: datetime  # UTC
    face_present: Optional[bool] = None
    face_confidence: Optional[float] = None
    # ``detection_source`` records physical-evidence provenance:
    # face/pose/yolo/segmenter/None. Desktop segmentation may establish a real
    # person only; face still owns Desk and calibrated pose geometry owns Bed.
    detection_source: Optional[str] = None
    zone: Optional[str] = None  # "desk"/"bed" (desktop) | "couch" (Latitude) | None
    # Only frontal Desktop Desk supplies current posture. Latitude Couch
    # posture is suppressed upstream. Preserve historical wire labels.
    posture: Optional[str] = None
    posture_confidence: Optional[float] = None  # 0..1
    pose_visible_landmarks: Optional[int] = None  # diagnostics


@dataclass
class _PostureWindow:
    """One current observation per camera. Never extends the wall-clock policy."""
    reading: PresenceReading
    received_ns: int
    deadline_ns: int


class PresenceFusion:
    """Source-aware attendance + zone/posture merger.

    Constructed once at startup. Each presence source is wired to call
    ``on_observation()`` with a tagged ``PresenceReading`` whenever it
    has a fresh detection result; the fusion holds only the latest
    reading per source.
    """

    def __init__(
        self,
        clock: Optional[DecisionClock] = None,
        incident_capture: object | None = None,
    ) -> None:
        self._clock = clock or SystemDecisionClock(
            utc_now_fn=lambda: datetime.now(timezone.utc),
        )
        from threading import RLock

        self._physical_source_gate = RLock()
        self._physical_source_generations: dict[str, int] = {}
        # A Desktop departure can be interrupted between service polls.
        # Keep only the identity of the current run of explicit negatives.
        self._desktop_absence: object | None = None
        # This origin ends on a real move, even if the next observation
        # overwrites that move before the navigation poll or writer resumes.
        self._desktop_departure: object | None = None
        self._lifetimes: dict[str, _PostureWindow] = {}
        self._incident_capture = incident_capture
        self._readings: dict[str, PresenceReading] = {}
        # Stamp the last source that confirmed at-desk so dashboards
        # can show "Latitude is currently the source backing your at-desk
        # status" vs the desktop pc_agent. Cleared when its reading
        # falls out of the freshness window (lazily, in the getter).
        self._last_at_desk_source: Optional[str] = None
        self._last_at_desk_at: Optional[datetime] = None
        # A dimming preference only. Never use this to infer attendance.
        self._desk_glass_cap: Optional[bool] = None
        self._glass_location_at: Optional[datetime] = None
        # Edge stamp for apartment-level physical reacquisition.  This is
        # intentionally global across sources: a desktop face appearing while
        # Latitude already confirms someone is present is not a return-home
        # event and must not relight an intentionally dark apartment.
        self._last_strong_reacquisition_source: Optional[str] = None
        self._last_strong_reacquisition_at: Optional[datetime] = None
        # Positive reacquisition requires an observed apartment-level absence
        # edge first. Source startup/silence alone is not permission to relight.
        self._last_global_absence_observed_at: Optional[datetime] = None

    def physical_source_acceptance_gate(self):
        """Synchronize a short synchronous evidence check and acceptance commit.

        Read source identity, generation, freshness and all conflicting sources
        inside this scope. Publication and invalidation use this same instance
        RLock. Never run callbacks, logging, I/O, awaits or worker rendezvous
        here. Capture wall clock before acquisition; time-sampling public
        queries reject calls inside an outer gate. Use explicit-now private
        predicates or immutable readings for acceptance. This is infrastructure only; it does not authorize a Hue write.
        Constructor-bypassing legacy AST fixtures remain usable without a gate.
        """
        from contextlib import nullcontext

        return getattr(self, "_physical_source_gate", nullcontext())

    def _sample_utc_now(self) -> datetime:
        """Invoke the injectable clock only outside the source gate.

        Outer acceptance callers capture time before acquisition and use
        explicit-now private predicates or immutable readings inside it.
        """
        gate = getattr(self, "_physical_source_gate", None)
        if gate is not None and gate._is_owned():
            raise RuntimeError("capture wall clock before entering physical source gate")
        return self._clock.utc_now()

    def physical_source_generation(self, source: str) -> int:
        """Source-local revision, including equal captures and absent removal.

        Pair with the original immutable reading under the acceptance gate;
        a retained reading alone cannot detect removal/reinsert ABA.
        """
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            return getattr(self, "_physical_source_generations", {}).get(source, 0)

    def _sample_tick_ns(self) -> int:
        """Sample outside the source gate, including during deterministic replay."""
        if self._physical_source_gate._is_owned():
            raise RuntimeError("capture monotonic clock before entering physical source gate")
        # Older wall-only test clocks exercise the wall fence exclusively.
        tick = getattr(self._clock, "monotonic_ns", None)
        return tick() if tick is not None else 0

    @staticmethod
    def posture_budget_ns(captured_at: datetime, now: datetime) -> int:
        """Maximum original posture time left, including delivery delay."""
        age = max(0, (now - captured_at).total_seconds())
        return max(-1, round((STRONG_PRESENCE_FRESHNESS_S - age) * 1_000_000_000))

    def _publish_lifetime(self, reading: PresenceReading, now: datetime, tick: int) -> None:
        """Called under the gate. Charge delivery delay before starting the timer."""
        deadline = tick + self.posture_budget_ns(reading.captured_at, now)
        previous = self._lifetimes.get(reading.source)
        if previous is not None and previous.reading.captured_at == reading.captured_at:
            deadline = min(deadline, previous.deadline_ns)
        self._lifetimes[reading.source] = _PostureWindow(reading, tick, deadline)

    def set_navigation_incident_capture(self, capture: object | None) -> None:
        """Attach or detach the passive navigation evidence recorder."""
        self._incident_capture = capture

    def _capture_call(self, method: str, *args) -> None:
        capture = self._incident_capture
        callback = getattr(capture, method, None) if capture is not None else None
        if not callable(callback):
            return
        try:
            callback(*args)
        except Exception:
            logger.exception("navigation incident capture hook failed: %s", method)

    # ------------------------------------------------------------------
    # Ingest
    # ------------------------------------------------------------------

    def on_observation(self, reading: PresenceReading) -> None:
        """Record one observation. Last-write-wins per source."""
        if not isinstance(reading, PresenceReading):
            logger.debug("on_observation called with non-PresenceReading: %r", reading)
            return
        if reading.source == "latitude_streaming":
            # Media intent is ScreenSync ownership context, never a physical
            # camera observation. Ignore delayed legacy packets defensively.
            logger.debug("ignoring non-physical legacy media reading")
            return
        # Legacy constructor-free source fixtures have no timing state.
        timed = hasattr(self, "_lifetimes") and reading.source in ("desktop", "latitude")
        tick = self._sample_tick_ns() if timed else None
        # One wall-clock snapshot before publication and all nested predicates.
        now = getattr(self, "_sample_utc_now", self._clock.utc_now)()

        # A slow recorder cannot move the arrival instant or renew posture.
        # Keep legacy observers on their original one-argument callback.
        capture = getattr(self, "_incident_capture", None)
        if timed and callable(getattr(type(capture), "record_fusion_ingest_at", None)):
            self._capture_call("record_fusion_ingest_at", reading, now, tick)
        else:
            self._capture_call("record_fusion_ingest", reading)

        self._admit_at(reading, now=now, tick=tick)

    def _admit_at(self, reading: PresenceReading, *, now: datetime, tick: int | None) -> None:
        """Live and replay use the same clock sample for ordering and lifetime."""
        from contextlib import nullcontext

        def strong_presence_at_snapshot(now: datetime) -> bool:
            return any(
                (now - current.captured_at).total_seconds() <= STRONG_PRESENCE_FRESHNESS_S
                and self._is_strongly_present(current)
                for current in self._readings.values()
            )

        future_skew_s = None
        with getattr(self, "_physical_source_gate", nullcontext()):
            prior = self._readings.get(reading.source)
            if prior is not None and reading.captured_at < prior.captured_at:
                prior_skew_s = (
                    prior.captured_at - now
                ).total_seconds()
                if prior_skew_s <= FUTURE_SKEW_TOLERANCE_S:
                    # Out-of-order arrival (clock skew, network reorder) — drop
                    # rather than overwrite fresher state with stale data.
                    return
                # The STORED reading is future-stamped — invalid by
                # construction (a fast source clock that has since been
                # corrected, e.g. fresh-CMOS after the 2026-06-07 mobo swap).
                # Without this branch every honest report looks out-of-order
                # and the source wedges until real time catches up; replace
                # the bad reading instead.
                future_skew_s = prior_skew_s
            had_strong_presence = strong_presence_at_snapshot(now)
            if tick is not None:
                # Compare with the previous observation before replacing it.
                # A delayed negative cannot bridge a gap in live coverage.
                if reading.source == "desktop" and not self._desktop_clear_at(now, tick):
                    self._desktop_absence = None
                self._publish_lifetime(reading, now, tick)
                if self._is_at_desk(reading):
                    self._desktop_departure = object() if reading.source == "desktop" else None
                    self._desktop_absence = None
                elif self._is_strongly_present(reading):
                    # Any visible person interrupts the dwell. A known
                    # destination also ends the original Desk departure.
                    self._desktop_absence = None
                    if reading.zone is not None:
                        self._desktop_departure = None
                elif reading.source == "latitude" and reading.face_present is None:
                    self._desktop_absence = None
            self._readings[reading.source] = reading
            if tick is not None and reading.source == "desktop":
                if not self._desktop_clear_at(now, tick):
                    self._desktop_absence = None
                elif self._desktop_absence is None:
                    self._desktop_absence = object()
            generations = self.__dict__.setdefault("_physical_source_generations", {})
            generations[reading.source] = generations.get(reading.source, 0) + 1
            has_strong_presence = strong_presence_at_snapshot(now)
            reading_age_s = (now - reading.captured_at).total_seconds()
            reading_is_fresh = (
                -FUTURE_SKEW_TOLERANCE_S
                <= reading_age_s
                <= STRONG_PRESENCE_FRESHNESS_S
            )
            reading_is_strong = reading_is_fresh and self._is_strongly_present(reading)

            if (
                not has_strong_presence
                and reading_is_fresh
                and reading.face_present is False
            ):
                # Record only an explicit trusted negative observation. Weak or
                # ambiguous positive evidence is abstention, not apartment absence,
                # and must never create a later relight edge.
                self._last_global_absence_observed_at = reading.captured_at
            elif (
                not had_strong_presence
                and has_strong_presence
                and reading_is_strong
                and self._last_global_absence_observed_at is not None
                and 0 <= (
                    reading.captured_at - self._last_global_absence_observed_at
                ).total_seconds() <= STRONG_PRESENCE_FRESHNESS_S
            ):
                self._last_strong_reacquisition_source = reading.source
                self._last_strong_reacquisition_at = reading.captured_at
                self._last_global_absence_observed_at = None

            # Loss of localization (including source invalidation) is not a move.
            # Only remember a positive fused location, never a stale observation.
            if reading_is_strong and reading.source in ("desktop", "latitude"):
                previous = getattr(self, "_glass_location_at", None)
                if (previous is None or reading.captured_at >= previous
                        or (previous - now).total_seconds() > FUTURE_SKEW_TOLERANCE_S):
                    zone = self._latest_zone_at(STRONG_PRESENCE_FRESHNESS_S, now=now)
                    legacy_desk = (
                        reading.source == "desktop" and reading.zone is None
                        and reading.detection_source is None and reading.face_present
                    )
                    if zone in ("desk", "bed", "couch") and zone == ("desk" if legacy_desk else reading.zone):
                        self._desk_glass_cap = zone == "desk"
                        self._glass_location_at = reading.captured_at

            if self._is_at_desk(reading):
                self._last_at_desk_source = reading.source
                self._last_at_desk_at = reading.captured_at
            elif self._last_at_desk_at is not None:
                # Heal a future-stamped high-water mark even when the current
                # reading is non-confirming — otherwise ``seconds_since_at_desk``
                # reads negative ("just confirmed") with nobody at the desk
                # until real time catches up to the bad stamp. Clamping to now
                # preserves the stamp's intent (confirmed as recently as
                # possible) and lets the gate age out naturally.
                if (
                    self._last_at_desk_at - now
                ).total_seconds() > FUTURE_SKEW_TOLERANCE_S:
                    self._last_at_desk_at = now
        if future_skew_s is not None:
            logger.warning(
                "replacing future-stamped %s reading (+%.0fs ahead of "
                "server) with current observation",
                reading.source, future_skew_s,
            )


    def invalidate_source(self, source: str) -> None:
        """Discard one source's live reading without touching other sources."""
        self._capture_call("record_fusion_invalidation", source)
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            self._readings.pop(source, None)
            if source in ("desktop", "latitude"):
                # A restart or loss of camera authority can be invisible
                # to both polls. Keep source-local readings independent,
                # but never carry a Desk trip through that loss.
                self._desktop_absence = None
                self._desktop_departure = None
            getattr(self, "_lifetimes", {}).pop(source, None)
            generations = self.__dict__.setdefault("_physical_source_generations", {})
            generations[source] = generations.get(source, 0) + 1
            if self._last_at_desk_source == source:
                self._last_at_desk_source = None
                self._last_at_desk_at = None

    # ------------------------------------------------------------------
    # Attendance queries
    # ------------------------------------------------------------------

    def _physical_says_bed(self, max_age_s: int) -> bool:
        """Whether a fresh physical source positively localizes Bed.

        Desktop Bed is calibrated pose-only evidence. The historical Latitude
        Bed form is retained for backward compatibility with old recordings and
        tests, even though the relocated Latitude no longer emits Bed.
        """
        now = self._sample_utc_now()
        return self._physical_says_bed_at(max_age_s, now=now)

    def _physical_says_bed_at(self, max_age_s: int, *, now: datetime) -> bool:
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            for reading in self._readings.values():
                if (now - reading.captured_at).total_seconds() > max_age_s:
                    continue
                if reading.zone != "bed":
                    continue
                if reading.source == "desktop":
                    if reading.detection_source == "pose":
                        return True
                elif reading.source == "latitude":
                    if reading.face_present:
                        return True
                elif self._is_strongly_present(reading):
                    return True
            return False

    def is_at_desk_fresh(self, max_age_s: int = DEFAULT_FRESHNESS_S) -> bool:
        """True iff any source has a fresh at-desk confirmation.

        Latitude: ``zone == 'desk'`` within the freshness window. After
        2026-05-21, the camera_service.py face-anchor gate prevents pose-on-
        chair from committing ``zone=desk`` without a recent face — so a
        fresh Latitude ``zone=desk`` is itself trustworthy.

        Desktop: current agents emit an explicit source-qualified zone.
        ``zone='desk'`` is close-face Desk evidence; ``zone='bed'`` is
        calibrated pose evidence. A detected but unlocalized face remains
        strong presence without inventing Desk. Legacy pre-zone reports keep
        their historical face-present fallback only when detection_source is absent.

        Cross-source veto: see ``_physical_says_bed`` — when a physical source
        positively localizes the user to Bed, desktop face_present is vetoed.
        """
        now = self._sample_utc_now()
        return self._is_at_desk_fresh_at(max_age_s, now=now)

    def _is_at_desk_fresh_at(self, max_age_s: int = DEFAULT_FRESHNESS_S, *, now: datetime) -> bool:
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            any_at_desk = False
            for reading in self._readings.values():
                if (now - reading.captured_at).total_seconds() > max_age_s:
                    continue
                if self._is_at_desk(reading):
                    any_at_desk = True
            if any_at_desk and self._physical_says_bed_at(max_age_s, now=now):
                # Geometric impossibility: a physical source says Bed while another
                # reading says Desk. Bed localization vetoes at-desk.
                return False
            return any_at_desk

    def freshest_strong_presence(
        self, max_age_s: int = STRONG_PRESENCE_FRESHNESS_S,
    ) -> Optional[PresenceReading]:
        """Return the freshest current strong physical reading, if any.

        This is the source-qualified occupancy evidence surface. It reuses the
        same strong-person rules as ``is_strongly_present_any`` and excludes
        stale/weak observations. Consumers that need event ordering (for
        example LEAVE followed by a camera-confirmed guest still inside) can
        compare the returned ``captured_at`` with their lifecycle timestamp.
        """
        now = self._sample_utc_now()
        return self._freshest_strong_presence_at(max_age_s, now=now)

    def _freshest_strong_presence_at(
        self, max_age_s: int = STRONG_PRESENCE_FRESHNESS_S, *, now: datetime) -> Optional[PresenceReading]:
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            candidates = [
                reading
                for reading in self._readings.values()
                if (now - reading.captured_at).total_seconds() <= max_age_s
                and self._is_strongly_present(reading)
            ]
            if not candidates:
                return None
            return max(candidates, key=lambda reading: reading.captured_at)

    def is_strongly_present_any(
        self, max_age_s: int = STRONG_PRESENCE_FRESHNESS_S,
    ) -> bool:
        """True iff any source reports a fresh, *strong* presence reading.

        "Strong" excludes the weak-face-only Latitude case (chair-back FPs
        that clear ``MIN_FACE_CONFIDENCE`` but aren't actually Anthony).
        Desktop accepted-face evidence remains strong physical presence;
        explicit zone qualification decides Desk vs Bed vs unknown. An
        unlocalized accepted face is not Desk authority.
        Used by ``transit_lighting`` + ``desk_exit_kitchen`` to
        suppress absent-dwell timers when another source confirms someone
        is actually here.
        """
        return self.freshest_strong_presence(max_age_s) is not None

    def is_strong_presence_reacquisition(
        self, reading: PresenceReading,
    ) -> bool:
        """Whether ``reading`` is the edge that restored apartment presence.

        The edge is apartment-wide rather than source-local: if another trusted
        camera already confirmed someone here, a newly positive source is not a
        return-home signal. Consumers use this narrow edge to distinguish safe
        lighting reacquisition from steady presence while the user may have
        intentionally turned every light off.
        """
        now = self._sample_utc_now()
        return self._is_strong_presence_reacquisition_at(reading, now=now)

    def _is_strong_presence_reacquisition_at(
        self, reading: PresenceReading, *, now: datetime) -> bool:
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            if not isinstance(reading, PresenceReading):
                return False
            if (
                self._last_strong_reacquisition_source != reading.source
                or self._last_strong_reacquisition_at != reading.captured_at
            ):
                return False
            age_s = (now - reading.captured_at).total_seconds()
            return age_s <= STRONG_PRESENCE_FRESHNESS_S and self._is_strongly_present(
                reading
            )

    def is_present_within_seconds(self, window_s: int) -> bool:
        """True iff any source had a present reading inside ``window_s``.

        Weaker than ``is_strongly_present_any`` — used by celebration TTS
        gating where "someone might be here, dial down" is the right
        bar. Counts any reading with ``face_present`` true OR a committed
        zone / posture (Latitude commits imply recent presence by
        construction).
        """
        now = self._sample_utc_now()
        return self._is_present_within_seconds_at(window_s, now=now)

    def _is_present_within_seconds_at(self, window_s: int, *, now: datetime) -> bool:
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            for reading in self._readings.values():
                if (now - reading.captured_at).total_seconds() > window_s:
                    continue
                if reading.face_present:
                    return True
                if reading.zone is not None or reading.posture is not None:
                    return True
            return False

    def retain_desk_glass_cap(self) -> Optional[bool]:
        """Last confirmed glass limit, or None before any qualified location."""
        with self._physical_source_gate:
            return self._desk_glass_cap

    def seconds_since_at_desk(self) -> Optional[float]:
        """Age (seconds) of the most recent at-desk confirmation, or None.

        Backed by ``_last_at_desk_at``, a high-water mark that is updated on
        every confirming reading and **never reset by a non-confirming
        frame** (see ``on_observation``). This is the flicker-robust counter
        the transit / desk-exit lighting services need: the desktop posts a
        raw, un-debounced ``face_present`` every frame and ``PresenceFusion``
        keeps only the latest reading per source, so ``is_at_desk_fresh`` and
        ``latest_zone`` both flip on a single head-down / lean-back frame.
        This getter instead answers "how long since *any* source last
        confirmed the desk," which survives those sub-second drops while
        still releasing within seconds of a genuine exit.

        Unlike ``get_at_desk_attribution`` this does NOT apply the
        ``_physical_says_bed`` veto — callers want the raw "was recently at
        the desk" recency for a stationary-zone gate, and the Bed veto is intentionally omitted here because callers need raw
        recency; current-zone consumers separately see Desktop Bed.
        """
        now = self._sample_utc_now()
        return self._seconds_since_at_desk_at(now=now)

    def _seconds_since_at_desk_at(self, *, now: datetime) -> Optional[float]:
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            if self._last_at_desk_at is None:
                return None
            return (
                now - self._last_at_desk_at
            ).total_seconds()

    def get_at_desk_attribution(self) -> Optional[str]:
        """Most recent source to confirm at-desk, or None if stale.

        Respects the cross-source veto: if Latitude currently sees the user
        in bed, the stored ``_last_at_desk_source`` (likely "desktop" from
        a still-fresh frontal face reading) is suppressed — the status dict
        would otherwise read ``at_desk=False, at_desk_source="desktop"``,
        which is incoherent.
        """
        now = self._sample_utc_now()
        return self._get_at_desk_attribution_at(now=now)

    def _get_at_desk_attribution_at(self, *, now: datetime) -> Optional[str]:
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            if self._last_at_desk_at is None:
                return None
            age = (
                now - self._last_at_desk_at
            ).total_seconds()
            if age > DEFAULT_FRESHNESS_S:
                return None
            if self._physical_says_bed_at(DEFAULT_FRESHNESS_S, now=now):
                return None
            return self._last_at_desk_source

    # ------------------------------------------------------------------
    # Merged zone/posture
    # ------------------------------------------------------------------

    def latest_zone(
        self, max_age_s: int = DEFAULT_FRESHNESS_S,
    ) -> Optional[str]:
        """Best trustworthy physical zone reading.

        Weak Latitude face detections remain diagnostic evidence but cannot
        establish ``couch`` authority. Desktop close-face ``desk`` and
        calibrated pose-only ``bed`` are peer physical observations. If both
        are simultaneously strong, the fresher capture wins.
        """
        now = self._sample_utc_now()
        return self._latest_zone_at(max_age_s, now=now)

    def _latest_zone_at(
        self, max_age_s: int = DEFAULT_FRESHNESS_S, *, now: datetime) -> Optional[str]:
        zone, _ = self._latest_zone_reading_at(max_age_s, now=now)
        return zone

    def _latest_zone_reading_at(
        self, max_age_s: int, *, now: datetime,
    ) -> tuple[Optional[str], Optional[PresenceReading]]:
        """Select the existing qualified zone winner and its immutable reading."""
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            candidates: list[tuple[datetime, str, PresenceReading]] = []
            lat = self._readings.get("latitude")
            if (
                lat is not None
                and lat.zone is not None
                and self._fresh(lat, max_age_s, now=now)
                and self._is_strongly_present(lat)
            ):
                candidates.append((lat.captured_at, lat.zone, lat))

            desktop = self._readings.get("desktop")
            if desktop is not None and self._fresh(desktop, max_age_s, now=now):
                if desktop.zone == "bed" and desktop.detection_source == "pose":
                    candidates.append((desktop.captured_at, "bed", desktop))
                elif desktop.zone == "desk" and desktop.face_present:
                    candidates.append((desktop.captured_at, "desk", desktop))
                elif (
                    desktop.zone is None
                    and desktop.face_present
                    and desktop.detection_source is None
                ):
                    # Backward compatibility with pre-zone desktop agents only.
                    candidates.append((desktop.captured_at, "desk", desktop))

            if candidates:
                _, zone, reading = max(candidates, key=lambda item: item[0])
                return zone, reading
            return None, None

    def latest_zone_posture(
        self, max_age_s: int = DEFAULT_FRESHNESS_S,
    ) -> tuple[Optional[str], Optional[str]]:
        """Return one coherent physical context for combined decisions.

        Use the same qualified zone winner as latest_zone(), with a single
        clock sample and source snapshot. Do not borrow posture from another
        room/source. The desktop classifier only supports frontal Desk
        posture; even older agents must not lend those labels to Bed.
        Unknown posture is not evidence of reclining or standing.
        """
        now = self._sample_utc_now()
        return self._latest_zone_posture_at(max_age_s, now=now, tick=self._sample_tick_ns())

    def _latest_zone_posture_at(
        self, max_age_s: int = DEFAULT_FRESHNESS_S, *, now: datetime,
        tick: int | None, remember_expiry: bool = True,
    ) -> tuple[Optional[str], Optional[str]]:
        """Resolve with caller-sampled clocks. A checkpoint must remain read-only."""
        with self.physical_source_acceptance_gate():
            # A forward clock correction can expire a reading before its timer.
            # Remember that expiry even if UTC later moves back or the winner changes.
            if tick is not None and remember_expiry:
                for item in self._lifetimes.values():
                    if (now - item.reading.captured_at).total_seconds() > STRONG_PRESENCE_FRESHNESS_S:
                        item.deadline_ns = min(item.deadline_ns, tick - 1)
            zone, reading = self._latest_zone_reading_at(max_age_s, now=now)
            if reading is None:
                return None, None
            window = self._lifetimes.get(reading.source)
            if (tick is None or window is None or window.reading is not reading
                    or not self._fresh(reading, STRONG_PRESENCE_FRESHNESS_S, now=now)
                    or reading.captured_at > now or not window.received_ns <= tick <= window.deadline_ns):
                return zone, None
        if reading.source == "desktop":
            if (
                zone != "desk" or reading.detection_source not in (None, "face")
                or reading.posture not in ("upright", "slouched")
            ):
                return zone, None
        elif zone != "couch" or reading.posture not in ("upright", "reclined"):
            return zone, None
        return zone, reading.posture

    def latest_strong_zone(
        self, max_age_s: int = STRONG_PRESENCE_FRESHNESS_S,
    ) -> Optional[str]:
        """Fresh strong physical zone, excluding legacy streaming hints."""
        now = self._sample_utc_now()
        return self._latest_strong_zone_at(max_age_s, now=now)

    def _latest_strong_zone_at(
        self, max_age_s: int = STRONG_PRESENCE_FRESHNESS_S, *, now: datetime) -> Optional[str]:
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            candidates: list[tuple[datetime, str]] = []
            for source in ("latitude", "desktop"):
                reading = self._readings.get(source)
                if (
                    reading is None
                    or reading.zone is None
                    or not self._fresh(reading, max_age_s, now=now)
                    or not self._is_strongly_present(reading)
                ):
                    continue
                candidates.append((reading.captured_at, reading.zone))
            if not candidates:
                return None
            return max(candidates, key=lambda item: item[0])[1]

    def latest_posture(
        self, max_age_s: int = DEFAULT_FRESHNESS_S,
    ) -> Optional[str]:
        """Standalone posture diagnostic, not a coherent room/posture pair.

        Prefer recent Desktop frontal labels, then any recent non-empty label.
        Older senders can supply posture outside their current zone. Only use
        latest_zone_posture() for decisions and combined status.
        """
        now = self._sample_utc_now()
        return self._latest_posture_at(max_age_s, now=now)

    def _latest_posture_at(
        self, max_age_s: int = DEFAULT_FRESHNESS_S, *, now: datetime) -> Optional[str]:
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            desktop = self._readings.get("desktop")
            if (
                desktop is not None
                and desktop.posture in ("upright", "slouched")
                and self._fresh(desktop, max_age_s, now=now)
            ):
                return desktop.posture

            # Fall back to most-recent fresh non-None across all sources.
            candidates: list[tuple[float, str]] = []
            for reading in self._readings.values():
                if reading.posture is None:
                    continue
                age = (now - reading.captured_at).total_seconds()
                if age > max_age_s:
                    continue
                candidates.append((age, reading.posture))
            if not candidates:
                return None
            candidates.sort()  # smallest age first
            return candidates[0][1]

    def desktop_departure_token(self) -> object | None:
        """Last Desktop Desk sighting with no confirmed move elsewhere."""
        with self.physical_source_acceptance_gate():
            return self._desktop_departure

    def fresh_desktop_absence(self, token: object) -> bool:
        """An uninterrupted clear Desktop still inside both freshness limits."""
        now = self._sample_utc_now()
        tick = self._sample_tick_ns()
        with self.physical_source_acceptance_gate():
            return token is not None and token is self._desktop_absence and self._desktop_clear_at(now, tick)

    def _desktop_clear_at(self, now: datetime, tick: int | None) -> bool:
        """Caller holds the source gate and has already sampled both clocks."""
        window = self._lifetimes.get("desktop")
        return (
            self._desktop_departure is not None
            and window is not None and window.reading is self._readings.get("desktop")
            and window.reading.face_present is False and window.reading.zone is None
            and 0 <= (now - window.reading.captured_at).total_seconds() <= STRONG_PRESENCE_FRESHNESS_S
            and tick is not None and window.received_ns <= tick <= window.deadline_ns
        )

    def desktop_absence_token(self) -> object | None:
        """Continuity only. The caller still checks origin, age and permission."""
        with self.physical_source_acceptance_gate():
            return self._desktop_absence

    def get_source_reading(self, source: str) -> Optional[PresenceReading]:
        """Return the latest immutable reading for one named source.

        Source-qualified policy consumers use this instead of merged presence
        when physical ownership matters (Latitude couch vs desktop desk).
        Freshness remains the caller's responsibility because each policy has
        its own window.
        """
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            return self._readings.get(source)


    # ------------------------------------------------------------------
    # Diagnostics
    # ------------------------------------------------------------------

    def get_sources(self) -> dict[str, dict]:
        """Per-source state — for ``/api/camera/status`` + dashboards."""
        now = self._sample_utc_now()
        return self._get_sources_at(now=now)

    def _get_sources_at(self, *, now: datetime) -> dict[str, dict]:
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            out: dict[str, dict] = {}
            for source, reading in self._readings.items():
                age_s = (now - reading.captured_at).total_seconds()
                out[source] = {
                    "last_at": reading.captured_at.isoformat(),
                    "age_s": round(age_s, 1),
                    "fresh": age_s <= DEFAULT_FRESHNESS_S,
                    "face_present": reading.face_present,
                    "face_confidence": reading.face_confidence,
                    "detection_source": reading.detection_source,
                    "zone": reading.zone,
                    "posture": reading.posture,
                    "posture_confidence": reading.posture_confidence,
                    "pose_visible_landmarks": reading.pose_visible_landmarks,
                }
            return out

    def get_status(self) -> dict:
        """Aggregate snapshot — included in ``/api/camera/status`` payloads."""
        now = self._sample_utc_now()
        return self._get_status_at(now=now, tick=self._sample_tick_ns())

    def _get_status_at(self, *, now: datetime, tick: int | None = None) -> dict:
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            zone, posture = self._latest_zone_posture_at(now=now, tick=tick)
            return {
                "at_desk_fresh": self._is_at_desk_fresh_at(now=now),
                "at_desk_source": self._get_at_desk_attribution_at(now=now),
                "strongly_present": self._freshest_strong_presence_at(now=now) is not None,
                "zone": zone,
                "posture": posture,
                "sources": self._get_sources_at(now=now),
            }

    def as_fusion_factor(self) -> Optional[dict]:
        """Return a ``ConfidenceFusion``-ready factor entry naming the
        contributing presence sources, or ``None`` when no source has a
        recent reading.

        The factor is informational — it doesn't influence weighting,
        only surfaces "which presence sources are alive right now" in
        the analytics constellation. The ``fusion-lane-auditor`` agent
        keys on this to assert both sources are contributing.
        """
        now = self._sample_utc_now()
        return self._as_fusion_factor_at(now=now)

    def _as_fusion_factor_at(self, *, now: datetime) -> Optional[dict]:
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            # Wider window than STRONG_PRESENCE_FRESHNESS_S because this is
            # for lane attribution, not real-time gating: 30s catches the
            # desktop 2s cadence even after a single missed POST.
            active = sorted(
                source
                for source, reading in self._readings.items()
                if (now - reading.captured_at).total_seconds() <= 30.0
            )
            if not active:
                return None
            return {
                "key": "presence_sources",
                "label": "Presence sources",
                "value": ",".join(active),
                "display": ", ".join(active),
                "impact": 0.4,
                "stale": False,
            }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _fresh(self, reading: PresenceReading, max_age_s: int, *, now: Optional[datetime] = None) -> bool:
        if now is None:
            now = self._sample_utc_now()
        age = (
            now - reading.captured_at
        ).total_seconds()
        return age <= max_age_s

    def _desktop_at_desk_fresh(self, max_age_s: int) -> bool:
        now = self._sample_utc_now()
        return self._desktop_at_desk_fresh_at(max_age_s, now=now)

    def _desktop_at_desk_fresh_at(self, max_age_s: int, *, now: datetime) -> bool:
        from contextlib import nullcontext

        with getattr(self, "_physical_source_gate", nullcontext()):
            desk = self._readings.get("desktop")
            if desk is None or not self._fresh(desk, max_age_s, now=now):
                return False
            if desk.zone == "bed":
                return False
            if desk.zone == "desk":
                return True
            return desk.detection_source is None and bool(desk.face_present)

    @staticmethod
    def _is_at_desk(reading: PresenceReading) -> bool:
        """Whether one reading, on its own, confirms 'at desk'."""
        if reading.source == "latitude":
            return reading.zone == "desk"
        if reading.source == "desktop":
            if reading.zone == "bed":
                return False
            if reading.zone == "desk":
                return True
            return reading.detection_source is None and bool(reading.face_present)
        # Unknown future source — be conservative; require zone=desk.
        return reading.zone == "desk"

    @staticmethod
    def _is_strongly_present(reading: PresenceReading) -> bool:
        """Whether one reading qualifies as strong presence.

        Latitude pose is NOT automatically strong (was unconditionally True
        before 2026-05-21). MediaPipe pose fires at 0.98 confidence with
        full landmark visibility on the empty office chair — see
        ``project_latitude_pose_on_chair_false_positive.md``. Pose-only
        presence is now gated upstream in ``camera_service.py`` by the
        face-anchor cross-validation: pose without a recent face anchor
        in the same zone no longer commits ``detection=present``. So a
        Latitude reading that reaches us with ``detection_source='pose'``
        already passed that gate — we can trust pose presence here, but
        we still demand the face_present flag to confirm the upstream
        commit actually fired.
        """
        if reading.source == "latitude":
            if reading.detection_source == "yolo":
                # Promoted #198 path already passed consecutive-frame authority.
                return bool(reading.face_present)
            if reading.detection_source == "pose":
                # Legacy MediaPipe path: trust the upstream face-anchor gate.
                return bool(reading.face_present)
            if reading.detection_source == "face":
                return (
                    reading.face_confidence or 0.0
                ) >= LATITUDE_STRONG_FACE_THRESHOLD
            return False
        if reading.source == "desktop":
            if reading.detection_source == "pose":
                return reading.zone == "bed"
            return bool(reading.face_present)
        # Unknown source — accept face_present at face value.
        return bool(reading.face_present)
