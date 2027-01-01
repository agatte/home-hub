"""Latitude living-room presence, Couch localization and ambient light.

The promoted person detector gates localization. The legacy face and
pose path remains available when configured. Current Latitude observations
never establish Bedroom Desk, Bed or Bed posture. The Desktop agent owns
bedroom localization.

Privacy guarantees:
  - Frames are numpy arrays in memory only, overwritten each cycle.
  - Frames never touch disk, network, logs, or any API response.
  - Only derived labels (present/absent), confidence, detection source,
    and lux values persist. Pose landmark coordinates stay in-process.
  - Opt-in via camera_enabled app setting (default false).
  - Dell Latitude camera LED activates when capturing (hardware-enforced).
"""

import asyncio
import hashlib
import inspect
import logging
import os
import signal
import time
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Optional

from backend.config import settings
from backend.services.bedroom_gradient import pin_gradient_enrollment, release_gradient_enrollment
from backend.services.camera_exposure import calibration_failure
from backend.services.camera_shadow import (
    InMemoryShadowResultSink,
    ShadowCoordinator,
)
from backend.services.camera_yolo_authority import YoloPresenceAuthority

if TYPE_CHECKING:
    from fastapi import FastAPI

    from backend.services.presence_fusion import PresenceReading

from backend.services.camera_constants import FACE_TRUST_THRESHOLD as FACE_TRUST_THRESHOLD

logger = logging.getLogger("home_hub.camera")

# Polling and detection constants
POLL_INTERVAL = 2       # Seconds between frame captures
# Watchdog: bound the blocking _process_frame executor call so a hung
# V4L2 read() can't silently freeze the entire poll loop. Picked at ~2.5x
# POLL_INTERVAL — long enough for an honest slow MediaPipe frame, short
# enough that a real hang is detected within a single iteration.
FRAME_READ_TIMEOUT_S = 5.0
# Bound the blocking capture *open* (cv2.VideoCapture(0) + warm-up read +
# any release of a prior handle) off the event loop. The open runs in an
# executor wrapped in asyncio.wait_for(this); on timeout we treat the camera
# as unavailable rather than letting a wedged V4L2 open freeze the whole
# backend (lights/Sonos/WS run on the same loop) or park the supervisor that
# is supposed to recover it (the 2026-05-27 watchdog self-silencing). Picked
# above CAP_OPEN_TIMEOUT_MS so OpenCV's own open timeout fires first when it
# works, with this as the hard backstop for a driver that ignores it.
CAP_OPEN_WATCHDOG_SECONDS = 6.0

# Sleep must not queue behind inference, disk I/O or an open in the default
# executor. Share a lazy worker across service replacements. If a previous
# release is wedged in the driver, keep the normal executor available.
_SLEEP_RELEASE = ThreadPoolExecutor(max_workers=1, thread_name_prefix="camera-sleep")
_SLEEP_SLOT = threading.BoundedSemaphore(1)
# V4L2 capture timeouts. Set on the cv2.VideoCapture handle at open time;
# OpenCV ignores these on backends that don't support them, so they're
# safe to set unconditionally. CAP_READ_TIMEOUT_MSEC is the primary defense
# against the post-resume hang we saw on 2026-04-30.
CAP_OPEN_TIMEOUT_MS = 3000
CAP_READ_TIMEOUT_MS = 2000
# 640x480 gives BlazeFace enough pixel detail to score Anthony's profile view
# at 2-3m (corner position) noticeably higher than 320x240 did. Pose landmarker
# was already solid at the lower resolution; face scores are the beneficiary.
# Lux calibration (exposure + baseline_lux) MUST be re-run after any change to
# these constants — gray.mean() at the new pixel count will differ from the
# value the stored baseline was recorded at.
FRAME_WIDTH = 640
FRAME_HEIGHT = 480
# Fifteen consecutive misses (~30s) before flipping to idle. Extended past
# the original seven (~14s) after a live low-light scenario (reading in bed
# at ema_lux ~30, 20% of baseline) showed face/pose detection flapping 25-40%
# and the mode flipping on brief misses. Brief dropouts in dim light are the
# common case, not the exception, so we want more dampening.
ABSENT_THRESHOLD = 15
# Full-range BlazeFace returns noticeably lower scores than short-range at our
# corner-view working distance (~2–3m, three-quarter profile toward the
# monitor). Snapshot sampling showed hits at 0.38 confidence and misses
# sharing the same pose — the score sits in the 0.2–0.4 range. Loosened to
# 0.15 from 0.2 after low-light bed scenario (ema_lux 31 vs baseline 148)
# showed face model only clearing 0.2 intermittently. Pip-level flicker is
# dampened by the larger ABSENT_THRESHOLD above. Fixed corner view has no
# other face-like regions (bed / wall art) that false-trigger at this score.
MIN_FACE_CONFIDENCE = 0.15
# Stricter floor for the *weak-face-only* fallback under low ambient light.
# At ema_lux < LOW_LUX_THRESHOLD the chair-back / picture-frame silhouettes
# routinely produce 0.15–0.25 face scores that re-emit `present` between
# real Anthony cycles, defeating downstream services that watch for sustained
# absence (TransitLightingService, DeskExitKitchenService). This floor only
# gates the weak path: strong face (≥ FACE_TRUST_THRESHOLD) and pose still
# fire normally regardless of lux. Evidence (2026-05-18 05:08 ET): Anthony
# walked off-frame, chair-back held face at 0.18 conf @ ema_lux 151 — the
# camera flapped present/absent and the downstream absent dwell never
# stabilized. Pose detection (which has its own torso-visibility gate) is
# unaffected.
LOW_LUX_FACE_FLOOR_CONF = 0.25
LOW_LUX_THRESHOLD = 300.0
# Face confidence above which face wins outright over pose. Below this, when
# pose is strong, pose takes priority — this protects against face-like
# furniture silhouettes (chair backs, accent chair) competing with the real
# face for `max(detections, key=score)` selection. Observed chair-back vs
# real-face range during the 2026-05-05 oscillation incident was 0.16–0.65,
# so the bar sits above the chair-back ceiling. Real desk sessions in good
# lighting typically clear 0.7–0.85.
# Face-anchor cross-validation for pose detections. MediaPipe pose fires at
# 0.98 confidence with full landmark visibility on the empty office chair
# (symmetric back + armrests + headrest reads as a human torso) — observed
# 2026-05-21 truth-table walk, see project_latitude_pose_on_chair_false_positive.md.
# To distinguish a real user (whose face we saw recently) from furniture
# (which never has a face), require a face anchor within the TTL window
# before honoring a pose-only present commit. The anchor refreshes whenever
# a face fires above ``FACE_ANCHOR_MIN_CONFIDENCE`` in the same zone — so a
# user who sat down, was face-detected, then turned to the side monitor
# (face-less but still in the chair) keeps committing pose-present as long
# as the side-glance is shorter than the TTL.
#
# Threshold + window choice:
#   - 0.40 is comfortably above MIN_FACE_CONFIDENCE (0.15, chair-back territory)
#     but well below FACE_TRUST_THRESHOLD (0.70, the strong-face bar). It admits
#     real-but-imperfect frontal face reads while excluding silhouette noise.
#   - 30s is long enough to cover a real "turn to look at the printer / side
#     monitor" event without committing pose-only state indefinitely. End-to-
#     end DeskExitKitchenService latency after a true walkout: anchor expires
#     at 30s → pose-only stops committing → DeskExit absent timer (10s) →
#     kitchen brightens at ~40s post-walkout.
FACE_ANCHOR_MIN_CONFIDENCE = 0.40
FACE_ANCHOR_TTL_SECONDS = 30.0
# Pose fallback — MediaPipe Pose Landmarker (Tasks API). Declares "present"
# when enough torso landmarks (nose, shoulders, hips) are visible above
# MIN_POSE_VISIBILITY. This catches Anthony at the desk in deep profile,
# where BlazeFace scores are too noisy to rely on alone.
MIN_POSE_VISIBILITY = 0.5
POSE_MIN_LANDMARKS = 3
# BlazePose landmark indices for the torso skeleton. See:
# https://ai.google.dev/edge/mediapipe/solutions/vision/pose_landmarker#pose_landmarker_model
POSE_NOSE = 0
POSE_LEFT_SHOULDER = 11
POSE_RIGHT_SHOULDER = 12
POSE_LEFT_HIP = 23
POSE_RIGHT_HIP = 24
POSE_TORSO_INDICES = (
    POSE_NOSE, POSE_LEFT_SHOULDER, POSE_RIGHT_SHOULDER,
    POSE_LEFT_HIP, POSE_RIGHT_HIP,
)
# Edges drawn between landmarks in snapshot annotations (stick-figure torso).
POSE_SKELETON_EDGES = (
    (POSE_LEFT_SHOULDER, POSE_RIGHT_SHOULDER),
    (POSE_LEFT_SHOULDER, POSE_LEFT_HIP),
    (POSE_RIGHT_SHOULDER, POSE_RIGHT_HIP),
    (POSE_LEFT_HIP, POSE_RIGHT_HIP),
    (POSE_NOSE, POSE_LEFT_SHOULDER),
    (POSE_NOSE, POSE_RIGHT_SHOULDER),
)

# Zone mapping. 2026-05-27: the Latitude relocated from the bedroom corner
# (which split desk left / bed right along ZONE_DESK_THRESHOLD) to the living
# room, where it frames a single area — the couch. It now emits one zone,
# ZONE_COUCH, for any confident detection; the left/right split was bedroom
# geometry and no longer maps to anything meaningful. "At desk" presence is
# now owned by the desktop pc_agent (PresenceFusion), which sees the user
# frontally at the monitor. ZONE_DESK / ZONE_BED are retained as constants
# because the desktop source + PresenceFusion fallbacks still reference them.
ZONE_DESK = "desk"
ZONE_BED = "bed"
ZONE_COUCH = "couch"
# Normalized X (detected center / frame width). Corner view places desk
# around ~0.15 and bed roughly 0.4–0.9; 0.40 catches the accent-chair
# transition region. Hysteresis (below) absorbs brief crossings.
ZONE_DESK_THRESHOLD = 0.40
# A new candidate zone must hold this many seconds before it replaces the
# committed zone. 15s matches the "sustained detection" character of the
# absent threshold (7 frames × 2s poll ≈ 14s).
ZONE_HYSTERESIS_SECONDS = 15


def _zone_weighted_lux(gray, zone: Optional[str]) -> float:
    """Sample mean intensity from the frame half matching the user's zone.

    Frame-level mean was producing perception-mismatched readings: a
    bright bed-side wall pulled the average up while the user's desk-side
    area was dim. Sampling only the active zone's half tracks the user's
    actual perceptual environment. Falls back to full-frame when zone is
    unknown (no commit yet, or just-resumed). The split mirrors
    ``ZONE_DESK_THRESHOLD`` so lux and zone-detection share a boundary.

    The living-room ``ZONE_COUCH`` (2026-05-27 relocation) intentionally
    uses the full frame — the whole view is the couch/living area, so there
    is no sub-region to isolate; it falls through to the full-frame mean.
    """
    width = gray.shape[1]
    split = int(ZONE_DESK_THRESHOLD * width)
    if zone == ZONE_DESK:
        return float(gray[:, :split].mean())
    if zone == ZONE_BED:
        return float(gray[:, split:].mean())
    return float(gray.mean())

# Posture classification — derived from pose landmarks when the pose path
# fires. Compares mean shoulder-Y to mean hip-Y in MediaPipe's normalized
# 0–1 coordinate space (Y=0 top, Y=1 bottom): upright torsos sit vertically
# on-screen (hips below shoulders), reclined torsos collapse that delta
# toward zero. Face-path hits and absent frames emit posture=None (hips
# are not available) — hysteresis preserves the last committed value
# through brief blanks, so a face-only session doesn't erase a prior
# upright/reclined commit.
#
# Retain historical classifications for compatibility. The living-room
# detector suppresses Couch posture and supplies no Bed posture.
POSTURE_UPRIGHT = "upright"
POSTURE_RECLINED = "reclined"
# Minimum (hip_y - shoulder_y) in normalized coords to classify upright.
# For Anthony at 2–3m in profile, typical uprights produce ~0.20 and
# reclined ~0.05 — 0.12 splits the distribution cleanly.
POSTURE_UPRIGHT_MIN_DELTA = 0.12
# Higher visibility floor for HIP landmarks specifically. MediaPipe Pose
# extrapolates occluded landmarks with visibility ≥0.5 — at the desk
# the hips hide behind the monitor/chair and the extrapolated values
# collapse to ~shoulder_y, producing a near-zero delta and a false
# "reclined" classification. Truly-visible hips score 0.95+; 0.8 keeps
# real readings and rejects extrapolations.
MIN_POSE_VISIBILITY_HIP = 0.8
# Anatomical floor on the hip-shoulder Y delta. Real reclined posture
# (Anthony in profile) produces ~0.05; values below that are geometrically
# implausible — extrapolated/collapsed landmarks. Return None and let
# hysteresis preserve the prior commit rather than emit a false reclined.
POSTURE_MIN_ANATOMICAL_DELTA = 0.05
# Hysteresis mirrors the zone rule (15s sustained before commit).
POSTURE_HYSTERESIS_SECONDS = 15

# Ambient lux calibration constants. Auto-exposure is disabled when a
# calibration is present so gray.mean() reflects actual room brightness
# instead of the webcam compensating with its aperture.
EXPOSURE_TARGET_LUX = 100   # Target frame mean at calibration time
EXPOSURE_TOLERANCE = 10     # Accept calibration within target ± tolerance
CALIBRATION_FRAMES = 10     # Frames averaged per exposure probe
LUX_EMA_ALPHA = 0.3         # Smoothing factor (α*raw + (1-α)*ema) — ~20s to 95%
# How long the EMA may sit untouched (e.g. all-night sleeping pause, all-day
# absence) before the next reading should snap rather than blend. Without
# this the first post-pause frame is averaged with yesterday's room light
# and the multiplier swings the full +30%/-15% range while the EMA catches up.
LUX_EMA_STALE_RESET_SECONDS = 300
LUX_CALIBRATION_SETTING_KEY = "lux_calibration_config"
# Legacy DirectShow auto-exposure values only:
#   0.25 = manual exposure, 0.75 = auto (on Windows DShow backend)
CAP_AUTO_EXPOSURE_MANUAL = 0.25

# Model files for MediaPipe Tasks API (v0.10.20+).
# Using the full-range BlazeFace model: the Latitude dashboard sits in a
# corner ~2–3m from Anthony at the desk, past the short-range model's
# comfortable detection envelope (<2m, frontal-preferred). The full-range
# variant keeps faces in the frame under three-quarter profile toward the
# monitor, which is the dominant pose during working mode.
MODEL_DIR = Path("data/models")
MODEL_FILENAME = "blaze_face_full_range.tflite"
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "face_detector/blaze_face_full_range/float16/latest/"
    "blaze_face_full_range.tflite"
)
# Pinned MD5s of MediaPipe model bytes. Google's CDN only exposes a
# single `latest/` pointer per model — there's no versioned URL we can
# lock to. These hashes are the integrity gate against (1) silent CDN
# regressions (Google republishes a worse model under the same URL) and
# (2) on-disk corruption. Captured 2026-05-20 from the live production
# files. Mismatch semantics differ per model: face detection is hard-
# fail (camera lane stays cold, watchdog reports degraded), pose +
# face_landmarker are soft-fail (the respective feature is disabled but
# the rest of the camera service still runs). Emergency bypass for all
# three: HOME_HUB_SKIP_MODEL_HASH_CHECK=1.
EXPECTED_FACE_MODEL_MD5 = "5de376fcc855273c5c720766d36523a0"  # CDN Last-Modified 2026-03-11
EXPECTED_POSE_MODEL_MD5 = "04a75ddf7c811ac7a1a4523266dd7d88"  # CDN Last-Modified 2023-04-27
EXPECTED_FACE_LANDMARKER_MODEL_MD5 = "b0e7274907a1644404fef66b28dd6d85"  # CDN Last-Modified 2023-05-03
# Pose Landmarker (lite variant ≈ 5 MB). Runs only when face detection
# misses in the poll loop, and always during snapshot annotation.
POSE_MODEL_FILENAME = "pose_landmarker_lite.task"
POSE_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "pose_landmarker/pose_landmarker_lite/float16/latest/"
    "pose_landmarker_lite.task"
)

# Face Landmarker — 478 landmarks + 52 ARKit blendshapes. Runs IN PARALLEL
# with the existing FaceDetector (not as a replacement) and only when
# emotion_enabled is True. The personality layer subscribes to the
# blendshape callback to produce its mood vector. ~3MB model, ~20ms per
# frame at 640×480 on the Latitude CPU.
FACE_LANDMARKER_MODEL_FILENAME = "face_landmarker.task"
FACE_LANDMARKER_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "face_landmarker/face_landmarker/float16/latest/"
    "face_landmarker.task"
)
# Minimum face confidence (from the existing BlazeFace pass) below which
# we don't even bother running the landmarker. Same threshold the
# EmotionService uses to gate its EMA update — keeps the two consistent
# without coupling.
FACE_LANDMARKER_TRIGGER_CONFIDENCE = 0.30


class _CaptureWork:
    """Track driver ownership across service replacements, including failed boot."""

    def __init__(self, owner: "_CaptureWork | None" = None):
        # Recovery checks this service alone. Off also checks the engine-wide
        # owner, which remembers earlier failures and unpublished captures.
        self.owner = owner
        self.pending: set[asyncio.Future] = set()
        self.failed = threading.Event()

    def track(self, future: asyncio.Future) -> None:
        self.pending.add(future)
        if self.owner is not None:
            self.owner.pending.add(future)

    def finish(self, future: asyncio.Future) -> None:
        self.pending.discard(future)
        if self.owner is not None:
            self.owner.pending.discard(future)

    def fail(self) -> None:
        # Workers can mark failure. Only the event loop changes pending.
        self.failed.set()
        if self.owner is not None:
            self.owner.failed.set()

    @property
    def confirmed(self) -> bool:
        return not self.pending and not self.failed.is_set()

    def release_done(self, future: asyncio.Future) -> None:
        if future.cancelled() or future.exception() is not None:
            self.fail()
        self.finish(future)


def _capture_work_for(automation: Any) -> _CaptureWork:
    # Bootstrap only publishes a camera after successful startup. The engine
    # outlives even unpublished services and belongs to exactly one app.
    work = getattr(automation, "_latitude_capture_work", None)
    if not isinstance(work, _CaptureWork):
        work = _CaptureWork()
        if hasattr(automation, "__dict__"):
            automation._latitude_capture_work = work
    return work


class CameraService:
    """MediaPipe-based camera presence detection for the Latitude webcam.

    Runs inside the FastAPI process. Blocking OpenCV/MediaPipe calls are
    dispatched to the default thread pool via ``asyncio.run_in_executor``.
    """

    def __init__(
        self,
        ws_manager: Any,
        automation_engine: Any,
        ml_logger: Any = None,
        shadow_coordinator: ShadowCoordinator | None = None,
        yolo_authority_adapter: Any = None,
        yolo_presence_authority: YoloPresenceAuthority | None = None,
    ) -> None:
        self._ws_manager = ws_manager
        self._automation = automation_engine
        self._capture_work = _CaptureWork(_capture_work_for(automation_engine))
        self._ml_logger = ml_logger
        self._shadow_coordinator = shadow_coordinator
        if self._shadow_coordinator is None and settings.CAMERA_SHADOW_BAKEOFF_ENABLED:
            # #402: the append-only recorder cannot revoke an in-flight write.
            # Do not construct a file, model or worker even if legacy flags are set.
            logger.warning("Optional camera recording unavailable pending privacy review")
            self._shadow_coordinator = ShadowCoordinator(
                adapters=[], sink=InMemoryShadowResultSink(),
            )

        self._yolo_authority_enabled = bool(
            settings.CAMERA_YOLO_AUTHORITY_ENABLED
            or yolo_authority_adapter is not None
        )
        self._yolo_authority_adapter = yolo_authority_adapter
        self._yolo_authority_init_error: str | None = None
        self._yolo_presence_authority = yolo_presence_authority
        if self._yolo_authority_enabled and self._yolo_presence_authority is None:
            self._yolo_presence_authority = YoloPresenceAuthority(
                person_confidence_threshold=(
                    settings.CAMERA_YOLO_AUTHORITY_PERSON_CONFIDENCE
                ),
                blinded_confidence_ceiling=(
                    settings.CAMERA_YOLO_AUTHORITY_BLINDED_CONFIDENCE
                ),
                present_dwell_frames=(
                    settings.CAMERA_YOLO_AUTHORITY_PRESENT_DWELL_FRAMES
                ),
            )

        self._enabled = False
        self._startup_reason: str | None = None
        self._closed = False
        self._capture_revision = 0
        self._paused = False  # Paused during sleeping mode
        self._cap = None
        self._cap_lock = threading.Lock()  # Serializes poll-loop and snapshot reads
        self._face_detector = None
        self._pose_landmarker = None
        # FaceLandmarker is lazy-loaded the first time emotion_enabled
        # flips True. Keeps the cold-start path lean for the common case
        # where personality features are off. See set_emotion_enabled().
        self._face_landmarker = None
        self._emotion_enabled: bool = False
        self._blendshape_callbacks: list = []
        self._emotion_rebind_task: asyncio.Task | None = None
        # PresenceFusion (or any tagged-source consumer) registers here.
        # Fired after each poll-loop frame with a complete PresenceReading
        # so the fusion layer can merge Latitude + desktop observations.
        self._observation_callbacks: list = []
        # Async-capable callbacks that consume settled physical observations
        # for occupancy reconciliation. Kept separate from PresenceFusion's
        # synchronous ingest so lifecycle I/O never runs inside that callback.
        self._occupancy_observation_callbacks: list = []
        self._observation_invalidation_callbacks: list = []

        # Detection state
        self._consecutive_absent: int = 0
        self._last_detection: str = "unknown"
        self._last_detection_at: Optional[datetime] = None
        self._last_confidence: float = 0.0
        self._last_detection_source: Optional[str] = None  # "face" | "pose" | None
        self._last_ambient_lux: float = 0.0
        self._was_absent: bool = False

        # Zone mapping — committed zone + pending-candidate state (hysteresis).
        # ``_last_zone_at`` records when the current commit was made so
        # consumers (e.g. _apply_zone_overlay) can ignore stale values that
        # outlived a long absence — the overlay reads ``camera.zone`` directly
        # and would otherwise honor a commit from hours ago.
        self._last_zone: Optional[str] = None            # "couch" | None
        self._last_zone_at: Optional[datetime] = None
        self._candidate_zone: Optional[str] = None       # pending zone awaiting commit
        self._candidate_zone_since: Optional[datetime] = None

        # Posture classification — same hysteresis pattern as zone.
        self._last_posture: Optional[str] = None         # "upright" | "reclined" | None
        self._last_posture_at: Optional[datetime] = None
        self._candidate_posture: Optional[str] = None
        self._candidate_posture_since: Optional[datetime] = None

        # Face anchor — last time a face fired in each zone with confidence
        # >= FACE_ANCHOR_MIN_CONFIDENCE. Gates pose-only present commits so
        # the empty office chair (which fires pose at 0.98) doesn't masquerade
        # as the user. See FACE_ANCHOR_MIN_CONFIDENCE / FACE_ANCHOR_TTL_SECONDS
        # docs above.
        self._face_anchor_at: dict[str, datetime] = {}

        # Heartbeat registry — set via set_heartbeat_registry from lifespan.
        # Camera is opt-in, so we register only on enable and deregister on
        # disable / pause to avoid false-flagging legitimate downtime.
        self._heartbeat = None

        # Source-trust registry — set via set_source_trust_registry. Same
        # opt-in lifecycle as the heartbeat: register the camera's sanity
        # predicate on enable, deregister on pause/disable so it isn't judged
        # during legitimate downtime. Pushes one observation per frame.
        self._source_trust = None

        # poll_loop task handle — set by the spawner (bootstrap or the
        # API/watchdog respawn path). close() cancels and awaits it so a
        # respawn doesn't leave an orphan loop ticking against a released
        # capture handle.
        self._poll_task: Optional[asyncio.Task] = None

        # Only saved controls survive capture replacement. Live lux belongs to one handle.
        self._saved_calibration: Optional[dict] = None
        self._brightness_reason: str | None = None
        self._restoring_revision: Optional[int] = None
        self._calibrated: bool = False
        self._exposure_value: Optional[float] = None
        self._baseline_lux: Optional[float] = None
        self._ema_lux: Optional[float] = None
        self._last_lux_update: Optional[datetime] = None
        self._calibrating: bool = False

    @property
    def enabled(self) -> bool:
        """Whether the camera service is active and polling."""
        return self._enabled

    @property
    def healthy(self) -> bool:
        """Whether a live post-start observation backs the active capture."""
        return bool(
            self._enabled
            and not self._paused
            and self._cap is not None
            and self._last_detection_at is not None
        )

    @property
    def presence_authority_ready(self) -> bool:
        """Whether the Latitude can currently make presence decisions."""
        if not self.healthy or self._last_detection not in {"present", "absent"}:
            return False
        if not self._yolo_authority_enabled:
            return True
        return self._yolo_authority_adapter is not None


    # ------------------------------------------------------------------
    # Personality / emotion hooks (Phase A — face blendshapes)
    #
    # EmotionService subscribes to blendshape callbacks here. Only fired
    # when emotion_enabled is True AND a confident face is detected on
    # the current frame. Same in-memory-only contract as pose landmarks:
    # blendshape values are floats derived from the face crop inside
    # this executor and never persisted as raw frame data.
    # ------------------------------------------------------------------

    def register_blendshape_callback(self, callback) -> None:
        """Subscribe to per-frame blendshape readings.

        Callback signature: ``async def cb(blendshapes: dict[str, float],
        face_confidence: float, timestamp: datetime) -> None``. Async
        callbacks are scheduled on the running loop; sync callbacks run
        inline (kept fast).
        """
        # Reattaching EmotionService to the very same camera reactivates
        # its original callback. Ignore only its duplicate registration.
        if self._emotion_rebind_task is not None and self._emotion_rebind_task is asyncio.current_task():
            return
        if callback not in self._blendshape_callbacks:
            self._blendshape_callbacks.append(callback)

    def register_observation_callback(
        self, callback: "Callable[[PresenceReading], None]",
    ) -> None:
        """Subscribe to per-frame Latitude presence observations.

        Sync callbacks only — PresenceFusion's ``on_observation`` is the
        canonical consumer and is intentionally sync (dict assignment).
        Fires after zone/posture hysteresis has settled so the reading
        carries the just-committed values, not the candidates.
        """
        if callback not in self._observation_callbacks:
            self._observation_callbacks.append(callback)

    def register_occupancy_observation_callback(
        self, callback: "Callable[[PresenceReading], Any]",
    ) -> None:
        """Subscribe an occupancy owner to settled physical observations.

        Callbacks may be async. They are awaited after the camera's own
        activity edge handling so an Away hold remains in force while a
        return ``idle`` observation is processed; the occupancy owner then
        releases suppression and restores output coherently.
        """
        if callback not in self._occupancy_observation_callbacks:
            self._occupancy_observation_callbacks.append(callback)

    def register_observation_invalidation_callback(self, callback) -> None:
        """Subscribe to lifecycle invalidation of Latitude live authority."""
        if callback not in self._observation_invalidation_callbacks:
            self._observation_invalidation_callbacks.append(callback)

    def _invalidate_presence_observation(self, reason: str) -> None:
        """Drop Latitude physical authority while keeping the camera lane alive."""
        self._clear_pending_zone_candidacy(reason)
        self._clear_committed_zone_posture(reason)
        for callback in list(self._observation_invalidation_callbacks):
            try:
                callback("latitude")
            except Exception:
                logger.exception("failed to invalidate Latitude observation")

    def _capture_gap(self, reason: str) -> None:
        """Break pending evidence immediately. A brief miss is not a departure."""
        self._clear_pending_zone_candidacy(reason)
        if self._yolo_presence_authority is not None:
            self._yolo_presence_authority.reset()
        if self._last_detection_at is not None:
            age = (datetime.now(timezone.utc) - self._last_detection_at).total_seconds()
            if age > FRAME_READ_TIMEOUT_S:
                self._invalidate_live_detection_state(reason)

    def _invalidate_live_detection_state(self, reason: str = "capture change") -> None:
        """Require fresh person, location and departure evidence after a gap."""
        self._consecutive_absent = 0
        self._was_absent = False
        self._last_detection = "unknown"
        self._last_detection_at = None
        self._last_confidence = 0.0
        self._last_detection_source = None
        # A timed-out worker can still finish. Give it no reference to the
        # next handle's evidence, without blocking Sleep on native inference.
        self._face_anchor_at = {}
        if self._yolo_presence_authority is not None:
            self._yolo_presence_authority = replace(
                self._yolo_presence_authority, _present_streak=0,
            )
        self._invalidate_presence_observation(reason)

    def set_emotion_enabled(self, enabled: bool) -> None:
        """Flip the per-frame FaceLandmarker pass on or off.

        Lazy-loads the landmarker model the first time we flip ON. If
        the model load fails we log + stay disabled (face presence keeps
        working, only emotion is gated).
        """
        enabled = bool(enabled)
        if enabled == self._emotion_enabled:
            return
        self._emotion_enabled = enabled
        if enabled and self._face_landmarker is None:
            self._init_face_landmarker()
        if enabled and self._face_landmarker is None:
            # init failed — stay off so the per-frame path doesn't try
            self._emotion_enabled = False
            logger.warning(
                "Emotion enabled requested but FaceLandmarker init failed; "
                "staying disabled"
            )

    def _init_face_landmarker(self) -> None:
        """Best-effort lazy load of FaceLandmarker. No-op on failure."""
        try:
            import mediapipe as mp
        except ImportError:
            logger.warning("mediapipe not installed — FaceLandmarker disabled")
            return

        model_path = MODEL_DIR / FACE_LANDMARKER_MODEL_FILENAME
        if not model_path.exists():
            if not self._download_model(
                model_path, FACE_LANDMARKER_MODEL_URL, "face landmarker"
            ):
                return
        # Verify integrity. Soft fail — EmotionService stays disabled
        # if the model is suspect, but the rest of the camera service
        # (presence, lux, zone/posture) is untouched.
        if not self._verify_model(
            model_path,
            FACE_LANDMARKER_MODEL_URL,
            EXPECTED_FACE_LANDMARKER_MODEL_MD5,
            "face landmarker",
        ):
            logger.warning(
                "FaceLandmarker model failed integrity check — emotion "
                "capture will stay disabled. mood_samples writes pause "
                "until the operator validates a new model and updates "
                "EXPECTED_FACE_LANDMARKER_MODEL_MD5."
            )
            return
        try:
            BaseOptions = mp.tasks.BaseOptions
            FaceLandmarker = mp.tasks.vision.FaceLandmarker
            FaceLandmarkerOptions = mp.tasks.vision.FaceLandmarkerOptions
            options = FaceLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(model_path)),
                num_faces=1,
                output_face_blendshapes=True,
                output_facial_transformation_matrixes=False,
            )
            self._face_landmarker = FaceLandmarker.create_from_options(options)
            logger.info("FaceLandmarker initialized (emotion enabled)")
        except Exception as exc:
            logger.warning(
                "FaceLandmarker init failed — emotion will stay disabled: %s",
                exc,
            )
            self._face_landmarker = None

    async def start(self) -> None:
        """Open the webcam and initialize MediaPipe face + pose models.

        Fails gracefully if the camera is unavailable (busy, missing, etc.).
        Downloads the face detection model on first run (~1 MB) and the
        pose landmarker model (~5 MB). Pose init is best-effort — if it
        fails the service falls back to face-only detection.
        """
        if self._closed or self._enabled:
            return
        if self._paused or self._sleeping():
            self._startup_reason = "camera_paused"
            return
        if _capture_work_for(self._automation).pending:
            self._startup_reason = "camera_pending"
            return
        # Both bootstrap and watchdog register the permanent callback only
        # after start returns. Cover the model and calibration waits too.
        # The engine delivers Sleep first only to its designated camera.
        engine = self._automation
        previous = getattr(engine, "_camera_service", None)
        if isinstance(previous, CameraService) and previous is not self and not previous._closed:
            self._startup_reason = "camera_pending"
            return
        revision = self._capture_revision + 1
        engine.register_on_mode_change(self.on_mode_change)
        engine.set_camera_service(self)
        try:
            await self._start_capture()
        finally:
            engine.deregister_on_mode_change(self.on_mode_change)
            if getattr(engine, "_camera_service", None) is self:
                engine.set_camera_service(previous)
            if not self._enabled and revision == self._capture_revision:
                cap, self._cap = self._cap, None
                self._reset_lux()
                if cap is not None:
                    await self._discard_async(cap)

    async def _start_capture(self) -> None:
        self._startup_reason = "camera_unavailable"
        try:
            import cv2
            import mediapipe as mp
        except ImportError:
            self._startup_reason = "camera_dependency_unavailable"
            logger.warning("Cannot start camera service — missing dependency")
            return

        # Open webcam (device 0 = built-in camera on Latitude). Bounded +
        # off-loop so a wedged V4L2 open can't freeze the backend or park
        # spawn_camera_service (which the watchdog awaits).
        try:
            if not await self._replace_capture():
                return
            revision = self._capture_revision
            await self._load_calibration()
            if self._open_invalid(revision):
                return
        except Exception:
            logger.warning("Camera startup could not prepare capture")
            return

        # Ensure face detection model is available
        self._startup_reason = "camera_model_unavailable"
        face_model_path = MODEL_DIR / MODEL_FILENAME
        if not face_model_path.exists():
            if not self._download_model(face_model_path, MODEL_URL, "face detection"):
                return

        # Verify model integrity against the pinned hash. Defends against
        # silent CDN regressions (Google republishes `latest/`) and
        # on-disk corruption. On mismatch, attempt ONE re-download in
        # case the local file rotted; if the fresh download also fails
        # to match, refuse to start — the camera lane stays cold and
        # /health flips to degraded so the operator notices.
        if not self._verify_model(
            face_model_path, MODEL_URL, EXPECTED_FACE_MODEL_MD5,
            "face detection",
        ):
            return

        # Initialize MediaPipe Face Detection (Tasks API, v0.10.20+)
        try:
            BaseOptions = mp.tasks.BaseOptions
            FaceDetector = mp.tasks.vision.FaceDetector
            FaceDetectorOptions = mp.tasks.vision.FaceDetectorOptions

            options = FaceDetectorOptions(
                base_options=BaseOptions(model_asset_path=str(face_model_path)),
                min_detection_confidence=MIN_FACE_CONFIDENCE,
            )
            self._face_detector = FaceDetector.create_from_options(options)
        except Exception:
            logger.error("Failed to initialize MediaPipe face detection")
            return

        # Initialize MediaPipe Pose Landmarker (fallback for profile views).
        # Best-effort: if this fails, we stay face-only.
        pose_model_path = MODEL_DIR / POSE_MODEL_FILENAME
        if not pose_model_path.exists():
            if not self._download_model(pose_model_path, POSE_MODEL_URL, "pose"):
                logger.warning(
                    "Pose model unavailable — continuing with face-only detection"
                )
                pose_model_path = None

        # Verify pose model integrity. Unlike face, this is a soft fail
        # — pose is a fallback for profile views, so a bad model means
        # "stay face-only" rather than "refuse to start the service."
        if pose_model_path is not None and not self._verify_model(
            pose_model_path, POSE_MODEL_URL, EXPECTED_POSE_MODEL_MD5, "pose",
        ):
            logger.warning(
                "Pose model failed integrity check — staying face-only. "
                "The Latitude's corner geometry means face-only loses "
                "profile-view detection, but the desktop pc_agent's "
                "presence stream still covers attendance vetoes."
            )
            pose_model_path = None

        if pose_model_path is not None:
            try:
                PoseLandmarker = mp.tasks.vision.PoseLandmarker
                PoseLandmarkerOptions = mp.tasks.vision.PoseLandmarkerOptions
                pose_options = PoseLandmarkerOptions(
                    base_options=BaseOptions(model_asset_path=str(pose_model_path)),
                    num_poses=1,
                    min_pose_detection_confidence=0.5,
                    min_pose_presence_confidence=0.5,
                    min_tracking_confidence=0.5,
                )
                self._pose_landmarker = PoseLandmarker.create_from_options(pose_options)
                logger.info("Pose landmarker initialized (fallback for face-miss frames)")
            except Exception as exc:
                logger.warning(
                    "Pose landmarker init failed — continuing with face-only: %s",
                    exc,
                )
                self._pose_landmarker = None

        await self._initialize_yolo_authority()
        if self._open_invalid(revision):
            return

        self._startup_reason = None
        self._enabled = True
        if self._heartbeat is not None:
            self._heartbeat.register("camera", float(POLL_INTERVAL))
        self._register_camera_sanity()
        logger.info("Camera presence detection started (polling every %ds)", POLL_INTERVAL)

    async def _initialize_yolo_authority(self) -> None:
        """Initialize promoted YOLO authority without falling back to MediaPipe."""
        if not self._yolo_authority_enabled or self._yolo_authority_adapter is not None:
            return
        model_path = settings.CAMERA_YOLO_AUTHORITY_MODEL_PATH.strip()
        if not model_path:
            self._yolo_authority_init_error = "model_path_missing"
            logger.error("YOLO camera authority enabled without a model path")
            return
        try:
            from backend.services.camera_shadow_yolo import Yolo26OpenVinoPoseAdapter
            adapter = Yolo26OpenVinoPoseAdapter(
                model_path,
                person_confidence_threshold=0.05,
                keypoint_confidence_threshold=0.25,
            )
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, adapter.initialize)
            self._yolo_authority_adapter = adapter
            self._yolo_authority_init_error = None
            logger.info("YOLO26 Latitude person authority initialized")
        except Exception as exc:
            self._yolo_authority_adapter = None
            self._yolo_authority_init_error = type(exc).__name__
            logger.exception("YOLO26 Latitude authority initialization failed")

    @staticmethod
    def _download_model(model_path: Path, url: str, label: str) -> bool:
        """Download a MediaPipe model asset from the given URL.

        Args:
            model_path: Filesystem destination (parent is mkdir'd).
            url: HTTPS URL of the model file.
            label: Human-readable name for log messages (e.g. "face detection").

        Returns:
            True if download succeeded.
        """
        try:
            import httpx

            model_path.parent.mkdir(parents=True, exist_ok=True)
            logger.info("Downloading %s model...", label)
            with httpx.Client(timeout=60.0, follow_redirects=True) as client:
                resp = client.get(url)
                resp.raise_for_status()
                model_path.write_bytes(resp.content)
            logger.info(
                "%s model saved (%d bytes)", label.capitalize(), len(resp.content)
            )
            return True
        except Exception as exc:
            logger.error("Failed to download %s model: %s", label, exc)
            return False

    @staticmethod
    def _file_md5(path: Path) -> str:
        """Compute the hex MD5 digest of a file in fixed-size chunks.

        MD5 is fine here — this is an integrity check against
        accidental corruption + CDN regression, not a cryptographic
        defense. The model assets are public and small (~1 MB), so
        re-hashing on every camera start is cheap (<10ms).
        """
        h = hashlib.md5()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    def _verify_model(
        self,
        model_path: Path,
        url: str,
        expected_md5: str,
        label: str,
        *,
        re_download_ok: bool = True,
    ) -> bool:
        """Confirm a model file on disk matches its pinned hash; one
        self-healing re-download attempt on first mismatch.

        Returns True if the file is safe to load. Returns False (and
        logs a hard error) if the hash still mismatches after re-download
        — caller decides whether to refuse (face) or degrade gracefully
        (pose / face_landmarker). The ``HOME_HUB_SKIP_MODEL_HASH_CHECK``
        env var bypasses the gate for emergencies (e.g. operator
        validated a new model and is staging the constant update); it
        never silently flips on.

        Args:
            model_path: Filesystem path of the model file.
            url: CDN URL to fetch from on a re-download attempt.
            expected_md5: Pinned hex MD5 of the known-good bytes.
            label: Human-readable name for log messages
                ("face detection" / "pose" / "face landmarker").
            re_download_ok: If False, mismatch returns False immediately
                without attempting a re-download. Used when a previous
                re-download already failed (e.g. a same-boot retry from
                the watchdog).
        """

        if os.environ.get("HOME_HUB_SKIP_MODEL_HASH_CHECK") == "1":
            logger.warning(
                "Skipping %s model hash check (HOME_HUB_SKIP_MODEL_HASH_CHECK=1) — "
                "operator bypass; clear this env var once verification completes",
                label,
            )
            return True

        actual = self._file_md5(model_path)
        if actual == expected_md5:
            return True

        logger.warning(
            "%s model hash mismatch — expected=%s actual=%s. "
            "Attempting one re-download in case the local file is corrupt.",
            label.capitalize(), expected_md5, actual,
        )

        if not re_download_ok:
            return False

        if not self._download_model(model_path, url, label):
            logger.error(
                "%s model re-download failed; refusing to load to avoid "
                "running with an unverified model.", label.capitalize(),
            )
            return False

        actual_after = self._file_md5(model_path)
        if actual_after == expected_md5:
            logger.info("%s model hash restored after re-download", label.capitalize())
            return True

        logger.error(
            "%s model hash STILL mismatches after re-download "
            "(expected=%s, actual=%s). Either the CDN was updated or the local "
            "filesystem is unhealthy. Refusing to load. To unblock: verify the "
            "new model in shadow, then update the EXPECTED_*_MD5 constant in "
            "camera_service.py — or set HOME_HUB_SKIP_MODEL_HASH_CHECK=1 as a "
            "temporary bypass.",
            label.capitalize(), expected_md5, actual_after,
        )
        return False

    def _reset_lux(self) -> None:
        self._last_ambient_lux = 0.0
        self._calibrated = False
        self._exposure_value = self._baseline_lux = None
        self._ema_lux = self._last_lux_update = None

    async def _load_calibration(self) -> None:
        """Read once at startup. Each later handle must reapply the saved controls."""
        from backend.api.routes.routines import load_setting

        cap, revision = self._cap, self._capture_revision
        self._reset_lux()
        self._saved_calibration = None
        self._brightness_reason = None
        try:
            config = await load_setting(LUX_CALIBRATION_SETTING_KEY)
        except Exception:
            # This optional read does not control consent or detection. Never
            # lose an otherwise usable camera or apply a guessed exposure.
            if cap is self._cap and not self._open_invalid(revision):
                self._brightness_reason = "setting_unavailable"
                logger.warning("Saved camera brightness calibration could not be read")
            return
        if cap is None or cap is not self._cap or self._open_invalid(revision):
            return
        if not isinstance(config, dict) or "exposure_value" not in config:
            self._brightness_reason = "not_calibrated" if not config else "baseline_invalid"
            logger.info("No usable saved camera brightness calibration")
            return
        self._saved_calibration = config
        await self._restore_calibration(cap, revision)

    async def _restore_calibration(self, cap: Any, revision: int) -> None:
        from backend.services import camera_exposure

        config = self._saved_calibration
        if not config:
            return
        baseline = config.get("baseline_lux")
        exposure = config.get("exposure_value")
        units = config.get("exposure_units")
        if type(baseline) not in (float, int) or not 0 < baseline <= 255:
            self._brightness_reason = "baseline_invalid"
            logger.warning("Invalid stored lux baseline — recalibration required")
            return

        def current() -> bool:
            return cap is self._cap and not self._open_invalid(revision)

        failure = "exposure_unverified"

        def apply() -> bool:
            nonlocal failure
            import cv2

            with self._cap_lock:
                if not current():
                    return False
                if camera_exposure.is_v4l2(cap, current):
                    if units != camera_exposure.V4L2_UNITS:
                        failure = "exposure_incompatible"
                        return False
                    return camera_exposure.restore_v4l2(cap, exposure, current)
                if "exposure_units" in config:
                    failure = "exposure_incompatible"
                    return False
                return (
                    type(exposure) in (int, float) and -12 <= exposure <= 0
                    and current() and cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, CAP_AUTO_EXPOSURE_MANUAL)
                    and current() and cap.set(cv2.CAP_PROP_EXPOSURE, exposure)
                )

        self._restoring_revision = revision
        try:
            accepted = await asyncio.wait_for(
                asyncio.to_thread(apply), timeout=CAP_OPEN_WATCHDOG_SECONDS,
            )
        except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
            # A driver call may still be running. Never publish its handle to polling.
            if cap is self._cap and revision == self._capture_revision:
                self._capture_revision += 1
                self._cap = None
                await self._discard_async(cap)
            if isinstance(exc, asyncio.CancelledError):
                raise
            logger.warning("Camera exposure restore timed out")
            return
        except Exception:
            if current():
                self._brightness_reason = "exposure_unverified"
            logger.warning("Could not verify saved camera exposure")
            return
        finally:
            if self._restoring_revision == revision:
                self._restoring_revision = None

        if not current():
            return
        if not accepted:
            self._brightness_reason = failure
            logger.warning("Camera brightness remains uncalibrated (%s)", failure)
            return
        self._brightness_reason = None
        self._exposure_value = exposure
        self._baseline_lux = float(baseline)
        self._calibrated = True
        logger.info("Applied lux calibration: exposure=%.2f, baseline_lux=%.1f", exposure, baseline)
        if config.get("zone_sampled") is None:
            logger.warning("Pre-ROI calibration loaded — recalibrate while zone-committed")

    async def calibrate_exposure(self, *, couch_current: bool | None = None) -> dict:
        """Measure a steady baseline with fixed exposure on the active camera.

        Wait for a committed couch observation before starting. Only a
        successful, persisted measurement can enable light compensation.
        """
        # Sleep detaches the handle. Check both the mode and its callback
        # before even probing a handle that may be on its way out.
        if self._paused or self._sleeping():
            return calibration_failure("camera_paused")
        if not self._enabled or self._closed:
            return calibration_failure("camera_disabled")
        if self._restoring_revision == self._capture_revision:
            return calibration_failure("exposure_restoring")
        if self._calibrating:
            return calibration_failure("calibration_busy")
        if self._cap is None or not self._cap.isOpened():
            return calibration_failure("camera_unavailable")
        if self._last_zone != "couch" or couch_current is False:
            return calibration_failure("couch_required")

        self._calibrating = True
        # The sweep changes the hardware. The previous baseline no longer
        # describes it, even if a measurement or the subsequent save fails.
        self._saved_calibration = None
        self._brightness_reason = None
        self._reset_lux()
        zone_at_start = self._last_zone
        cap, revision = self._cap, self._capture_revision
        cancelled = threading.Event()
        interrupted = calibration_failure("camera_changed")

        def same_handle() -> bool:
            return self._capture_current(cap, revision)

        def current() -> bool:
            return not cancelled.is_set() and same_handle()

        from backend.services.camera_exposure import CalibrationSaveError, V4L2_UNITS, rollback_v4l2

        def undo(previous) -> bool:
            with self._cap_lock:
                if same_handle() and not rollback_v4l2(cap, previous, same_handle):
                    logger.warning("Could not restore camera exposure after calibration")
                    return False
                return True

        try:
            loop = asyncio.get_running_loop()
            worker = loop.run_in_executor(
                None, self._calibrate_exposure_sync, cap, zone_at_start, current, same_handle,
            )
            # Cancelling an executor future does not stop its driver calls.
            # Keep other sweeps excluded until this worker has left the handle.
            while True:
                try:
                    result = await asyncio.shield(worker)
                    break
                except asyncio.CancelledError:
                    cancelled.set()
                    if worker.cancelled():
                        raise
            previous = result.pop("_previous", None)
            if cancelled.is_set():
                if previous is not None and same_handle():
                    await asyncio.to_thread(undo, previous)
                raise asyncio.CancelledError
            if not current():
                return interrupted
            if result.get("status") != "ok":
                return result

            from backend.api.routes.routines import save_setting

            now = datetime.now(timezone.utc).isoformat()
            baseline = float(result["measured_lux"])
            config = {
                "exposure_value": result["exposure_value"],
                "target_lux": EXPOSURE_TARGET_LUX,
                "baseline_lux": baseline,
                "calibrated_at": now,
                "zone_sampled": zone_at_start,
            }
            if previous is not None:
                config["exposure_units"] = V4L2_UNITS

            try:
                await save_setting(LUX_CALIBRATION_SETTING_KEY, config)
            except (Exception, asyncio.CancelledError) as exc:
                restored = True
                if previous is not None and current():
                    restored = await asyncio.to_thread(undo, previous)
                if isinstance(exc, asyncio.CancelledError):
                    raise
                raise CalibrationSaveError(restore_failed=not restored) from exc
            # A valid measurement may already have been saved during a mode change.
            # Never apply it to the replacement camera's live readings.
            if not current():
                return interrupted
            self._saved_calibration = config
            self._exposure_value = result["exposure_value"]
            self._baseline_lux = baseline
            # Reset EMA to the fresh baseline so the multiplier reports 1.00
            # immediately. Without this reset, the smoothed value keeps
            # decaying from the previous calibration's readings for ~2 min,
            # showing a spurious modulation while the math catches up.
            self._ema_lux = baseline
            self._last_lux_update = datetime.now(timezone.utc)
            self._calibrated = True
            logger.info(
                "Calibration complete: exposure=%.2f, baseline_lux=%.1f, zone=%s",
                result["exposure_value"],
                baseline,
                zone_at_start,
            )
            result["zone_sampled"] = zone_at_start
            return result
        finally:
            cancelled.set()
            self._calibrating = False

    def _calibrate_exposure_sync(
        self, cap: Any, zone: str, current: Callable[[], bool], same_handle: Callable[[], bool],
    ) -> dict:
        """Blocking calibration. Runs in executor.

        Iteratively picks a fixed exposure value that produces a steady-state
        ``gray.mean()`` reading near the target, then records the actual
        steady-state mean as the baseline. The measurement cadence intentionally
        mirrors the live ``poll_loop`` (sleep between reads, single-frame
        captures) so the recorded baseline reflects what live polling will
        actually see — burst reads were inflating prior calibrations because
        the webcam's auto-gain wound up high during rapid frame reads but
        settled back down between sparse live polls.
        """
        import time

        import cv2

        from backend.services.camera_exposure import calibrate_v4l2, is_v4l2

        with self._cap_lock:
            if not current():
                return calibration_failure("camera_changed")
            try:
                native = is_v4l2(cap, current)
            except ValueError:
                return calibration_failure("exposure_unavailable")

        AGC_SETTLE_S = 3.0                  # Sleep so auto-gain reaches idle
        FRAME_INTERVAL_S = 0.5              # Spacing between baseline frames
        BASELINE_FRAMES = 3

        def measure() -> float | None:
            time.sleep(AGC_SETTLE_S)
            with self._cap_lock:
                if not current():
                    return None
                # V4L2 can still have frames queued from the preceding setting.
                if native:
                    depth = cap.get(cv2.CAP_PROP_BUFFERSIZE)
                    if not 1 <= depth <= 32:
                        return None
                    for _ in range(int(depth)):
                        if not current() or not cap.grab():
                            return None
                elif not cap.read()[0]:
                    return None
            readings: list[float] = []
            for _ in range(BASELINE_FRAMES):
                with self._cap_lock:
                    if not current():
                        return None
                    ret, frame = cap.read()
                if ret and frame is not None:
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    readings.append(_zone_weighted_lux(gray, zone))
                    del gray
                del frame
                time.sleep(FRAME_INTERVAL_S)
            if len(readings) != BASELINE_FRAMES:
                return None
            return sum(readings) / len(readings)

        if native:
            return calibrate_v4l2(cap, measure, current, self._cap_lock, cleanup_current=same_handle)

        # Switch to manual exposure so our writes take effect.
        with self._cap_lock:
            if not current():
                return calibration_failure("camera_changed")
            if not cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, CAP_AUTO_EXPOSURE_MANUAL):
                return calibration_failure("exposure_rejected")

        # Sensible DShow exposure range — staying inside the driver's normal
        # bounds avoids the over-dark territory (~-20+) where the sensor is
        # at its noise floor and dynamic range collapses.
        EXPOSURE_MIN = -12.0
        EXPOSURE_MAX = 0.0
        ACCEPT_LO, ACCEPT_HI = 60.0, 180.0  # Range we'll stop searching in

        def steady_measure(exposure: float) -> float:
            """Set exposure, wait for AGC, take a poll-cadence measurement."""
            with self._cap_lock:
                if not current():
                    return -1.0
                if not cap.set(cv2.CAP_PROP_EXPOSURE, exposure):
                    return -1.0
            reading = measure()
            return -1.0 if reading is None else reading

        # Start at a sensible middle and adjust by ±2 stops until the steady
        # reading sits in [60, 180]. Worst case: 6 attempts × ~5s = 30s.
        exposure = -6.0
        measured = -1.0
        max_attempts = 6
        for attempt in range(max_attempts):
            measured = steady_measure(exposure)
            if measured < 0:
                return calibration_failure("measurement_failed")
            if ACCEPT_LO <= measured <= ACCEPT_HI or attempt + 1 == max_attempts:
                break
            # Adjust toward target. Each ±2 roughly halves/doubles brightness.
            if measured > ACCEPT_HI:
                exposure -= 2.0
            else:
                exposure += 2.0
            exposure = max(EXPOSURE_MIN, min(EXPOSURE_MAX, exposure))

        if not 0 < round(measured, 1) <= 255:
            return calibration_failure("measurement_failed")
        return {
            "status": "ok",
            "exposure_value": exposure,
            "measured_lux": measured,
            "detail": (
                f"calibrated: exposure={exposure:.2f}, "
                f"baseline_lux={measured:.1f}"
            ),
        }

    def _update_ema_lux(self, raw_lux: float) -> None:
        """Update exponential moving average of ambient lux.

        If the EMA is uninitialized OR hasn't been updated for longer than
        LUX_EMA_STALE_RESET_SECONDS (sleeping pause / all-day absence /
        watchdog reopen), snap to the raw reading instead of blending —
        otherwise the first post-resume frame averages yesterday's room
        light with today's, jerking the brightness multiplier.
        """
        now = datetime.now(timezone.utc)
        stale = (
            self._last_lux_update is None
            or (now - self._last_lux_update).total_seconds()
            >= LUX_EMA_STALE_RESET_SECONDS
        )
        if self._ema_lux is None or stale:
            self._ema_lux = raw_lux
        else:
            self._ema_lux = LUX_EMA_ALPHA * raw_lux + (1 - LUX_EMA_ALPHA) * self._ema_lux
        self._last_lux_update = now

    @property
    def ema_lux(self) -> Optional[float]:
        """Smoothed ambient lux reading, or None if no calibration / no data."""
        if not self._calibrated:
            return None
        return self._ema_lux

    @property
    def last_lux_update(self) -> Optional[datetime]:
        """UTC timestamp of the most recent lux read (used for staleness checks)."""
        return self._last_lux_update

    @property
    def baseline_lux(self) -> Optional[float]:
        """Calibrated "normal room" lux reading — center of the multiplier curve."""
        return self._baseline_lux

    @property
    def zone(self) -> Optional[str]:
        """Currently committed Couch location, or None.

        None when no zone has yet committed (camera just started, or the user
        hasn't been detected yet). Brief absences preserve the committed zone;
        a sustained absence past ``ABSENT_THRESHOLD`` clears the commit.
        """
        return self._last_zone

    @property
    def zone_committed_at(self) -> Optional[datetime]:
        """UTC timestamp of the most recent zone commit (None if not yet committed).

        Consumers should treat older commits as missing — see
        ``AutomationEngine._apply_zone_overlay`` for the freshness gate.
        """
        return self._last_zone_at

    @property
    def posture(self) -> Optional[str]:
        """Currently committed posture after hysteresis — 'upright' | 'reclined' | None.

        None when no posture has yet committed (pose has never fired with
        visible hips). Face-only sessions and brief pose misses preserve the
        committed value; sustained absence past ``ABSENT_THRESHOLD`` clears it.
        """
        return self._last_posture

    @property
    def posture_committed_at(self) -> Optional[datetime]:
        """UTC timestamp of the most recent posture commit (None if not yet committed)."""
        return self._last_posture_at

    @property
    def last_detection(self) -> str:
        """Most recent detection status — 'present' | 'absent' | 'unknown'."""
        return self._last_detection

    @property
    def last_detection_at(self) -> Optional[datetime]:
        """UTC timestamp of the most recent detection update (any status).

        Consumers use this to decide whether ``last_detection`` is fresh
        enough to trust — e.g. transit lighting waits ~4s of sustained
        absence before reacting to avoid blink-flickering.
        """
        return self._last_detection_at

    def is_present_within_seconds(self, seconds: int = 300) -> bool:
        """Coarse "is anyone home recently?" helper for non-zone-aware
        consumers (CelebrationOrchestrator, future TTS gating).

        Returns True iff:
            • The camera is disabled (we can't tell, so assume present —
              don't penalize TTS for an opt-out).
            • Last detection was "present" within the last ``seconds``.

        Returns False when:
            • Camera is enabled, last detection was "absent" or "unknown".
            • Camera is enabled, last "present" detection is older than
              the window (apartment empty long enough to dial volume back).
        """
        if not self._enabled:
            return True
        if self._last_detection != "present":
            return False
        if self._last_detection_at is None:
            return False
        age = (datetime.now(timezone.utc) - self._last_detection_at).total_seconds()
        return age <= seconds

    def _build_fusion_factors(
        self,
        status: str,
        detection_source: Optional[str],
        confidence: float,
        multiplier: float,
    ) -> list[dict]:
        """Build the camera lane's sub-factors for the analytics constellation.

        Returns up to five pips: presence (face/pose/absent), zone, posture,
        lux band, and a ``presence_sources`` attribution naming the live
        cameras. Uses currently-committed hysteresis values so pips don't
        flicker on single-frame misses. The presence_sources pip is appended
        in the poll loop where PresenceFusion is reachable; this method
        emits the first four.
        """
        if status == "absent":
            presence_display = "absent"
            presence_impact = 0.3
        elif detection_source == "pose":
            presence_display = "pose"
            presence_impact = max(0.5, min(1.0, confidence))
        else:
            presence_display = detection_source or "face"
            presence_impact = max(0.6, min(1.0, confidence))

        factors: list[dict] = [
            {
                "key": "presence",
                "label": "Presence",
                "value": status,
                "display": presence_display,
                "impact": round(presence_impact, 3),
            },
        ]

        # Zone pip — only surface when we've actually committed a zone.
        if self._last_zone is not None:
            factors.append({
                "key": "zone",
                "label": "Zone",
                "value": self._last_zone,
                "display": self._last_zone,
                "impact": 0.8,
            })

        # Posture pip — only surface when pose has committed a value.
        if self._last_posture is not None:
            factors.append({
                "key": "posture",
                "label": "Posture",
                "value": self._last_posture,
                "display": self._last_posture,
                "impact": 0.7,
            })

        # Lux band pip — only meaningful after calibration.
        if self._calibrated and self._ema_lux is not None:
            if multiplier >= 1.08:
                lux_display = "dark"
                lux_impact = 1.0
            elif multiplier <= 0.92:
                lux_display = "bright"
                lux_impact = 1.0
            else:
                lux_display = "normal"
                lux_impact = 0.4
            factors.append({
                "key": "lux",
                "label": "Light",
                "value": round(float(self._ema_lux), 1),
                "display": lux_display,
                "impact": lux_impact,
            })

        # Cap at 4 here — the optional presence_sources pip is appended
        # by the poll loop, which keeps PresenceFusion isolated to the one
        # call site that has access to the automation engine's wiring.
        return factors[:4]

    def set_source_trust_registry(self, registry) -> None:
        """Inject the source-trust registry (called from lifespan).

        Same opt-in lifecycle as the heartbeat: the camera registers its
        sanity predicate on enable/resume and deregisters on pause/disable.
        """
        self._source_trust = registry

    def _register_camera_sanity(self) -> None:
        """Register the camera lane with source-trust using the long-horizon
        buffer the ``camera_sanity`` predicate needs (2h window / 4000 samples).

        Shared by the enable + post-sleep-resume sites so they can't drift: the
        resume site silently falling back to the 300s/300-sample defaults
        defeated ``lux_variance_collapse`` (needs a 90-min span + 600 samples)
        every morning after the first sleep cycle — caught by pr-review-backend
        2026-06-02. No-op when no registry is wired.
        """
        if self._source_trust is None:
            return
        from backend.services.source_trust import (
            CAMERA_MAX_SAMPLES,
            CAMERA_WINDOW_SECONDS,
            camera_sanity,
        )
        self._source_trust.register(
            "camera",
            predicate=camera_sanity,
            window_seconds=CAMERA_WINDOW_SECONDS,
            max_samples=CAMERA_MAX_SAMPLES,
        )

    def set_heartbeat_registry(self, registry) -> None:
        """Inject the heartbeat registry (called from lifespan).

        The registry is used by the poll loop to publish liveness; the
        camera registers itself only on enable / resume and deregisters
        on disable / pause so legitimate downtime isn't flagged stale.
        """
        self._heartbeat = registry

    def _open_capture(self):
        """Open ``cv2.VideoCapture(0)`` with timeouts, resolution, and warm-up.

        Single home for the open dance: previously inlined at boot and on
        resume-from-sleeping; both sites now route through here. Sets V4L2
        read/open timeouts so a wedged kernel driver can be detected at the
        OpenCV layer (defense in depth on top of the asyncio watchdog), then
        discards one warm-up frame so the next ``_process_frame`` doesn't
        receive a corrupt first read post-reopen.

        Returns the opened ``cv2.VideoCapture`` or ``None`` on failure.
        """
        import cv2

        revision = self._capture_revision
        cap = cv2.VideoCapture(0)
        handed_off = False
        try:
            if self._open_invalid(revision):
                return None
            if not cap.isOpened():
                logger.warning("Camera service: webcam not available")
                return None

            # Unsupported properties may return False without invalidating the handle.
            cap.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, CAP_OPEN_TIMEOUT_MS)
            cap.set(cv2.CAP_PROP_READ_TIMEOUT_MSEC, CAP_READ_TIMEOUT_MS)
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)
            if self._open_invalid(revision):
                return None
            try:
                cap.read()  # Warm-up read; first frame post-reopen is often junk.
            except Exception:
                logger.warning("Warm-up frame read failed")
            handed_off = True
            return cap
        except Exception:
            logger.warning("Camera inspection or setup failed")
            return None
        finally:
            # Stay on the original worker. The open remains pending until
            # this handle has been handed off or its release has finished.
            if not handed_off:
                self._discard_capture(cap)

    def _sleeping(self) -> bool:
        return getattr(self._automation, "current_mode", None) == "sleeping"

    def _open_invalid(self, revision: int) -> bool:
        return (
            revision != self._capture_revision or self._paused or self._closed
            or self._sleeping()
        )

    def _capture_current(self, cap: Any, revision: int) -> bool:
        return (
            self._enabled and not self._paused and not self._closed and not self._sleeping()
            and self._restoring_revision != revision
            and self._capture_revision == revision and self._cap is cap and cap is not None
        )

    def _run_capture(self, cap: Any, revision: int, work: Any, *args: Any) -> Any:
        # The executor can queue a read across a whole sleep/wake cycle.
        if self._capture_current(cap, revision):
            return work(*args)
        return None

    def _shadow_lifecycle(self, operation) -> None:
        """An optional worker failure cannot prevent primary camera cleanup."""
        try:
            operation()
        except Exception:
            logger.error("Optional camera analysis failed during lifecycle change")
            shadow, self._shadow_coordinator = self._shadow_coordinator, None
            try:
                shadow.stop(timeout_s=0)
            except Exception:
                logger.error("Optional camera worker termination unconfirmed")

    async def _replace_capture(self) -> bool:
        """Only the newest open in the current awake period may install a handle."""
        if self._paused or self._closed or self._sleeping():
            return False
        self._capture_revision += 1
        revision = self._capture_revision
        old, self._cap = self._cap, None
        if old is not None or self._last_detection_at is not None:
            self._invalidate_live_detection_state()
        self._reset_lux()
        if self._shadow_coordinator is not None and old is not None:
            self._shadow_lifecycle(self._shadow_coordinator.invalidate_capture)
        if old is None:
            cap = await self._open_capture_async()
        else:
            cap = await self._open_capture_async(release_first=old)
        if cap is None:
            return False
        if self._open_invalid(revision) or self._cap is not None:
            if cap is not self._cap:
                await self._discard_async(cap)
            return False
        self._cap = cap
        if self._enabled:
            await self._restore_calibration(cap, revision)
        return not self._open_invalid(revision) and self._cap is cap

    def _queue_release(self, cap: Any) -> asyncio.Future | None:
        """Register before yielding, even if the caller will not wait."""
        loop = asyncio.get_running_loop()
        reserved = self._paused and _SLEEP_SLOT.acquire(blocking=False)
        try:
            release = loop.run_in_executor(
                _SLEEP_RELEASE if reserved else None, self._discard_capture, cap,
            )
        except BaseException as exc:
            if reserved:
                _SLEEP_SLOT.release()
            self._capture_work.fail()
            if not isinstance(exc, Exception):
                raise
            return None
        if reserved:
            release.add_done_callback(lambda _: _SLEEP_SLOT.release())
        # A fast executor can already have completed the release. In that
        # case awaiting it need not yield to a scheduled done callback.
        if release.done():
            self._capture_work.release_done(release)
        else:
            self._capture_work.track(release)
            release.add_done_callback(self._capture_work.release_done)
        return release

    async def _discard_async(self, cap: Any) -> None:
        release = self._queue_release(cap)
        if release is None:
            return
        # A timeout ends only this wait. The receipt follows the actual worker.
        try:
            await asyncio.wait_for(asyncio.shield(release), timeout=CAP_OPEN_WATCHDOG_SECONDS)
        except asyncio.TimeoutError:
            logger.warning("Camera release timed out; handle may linger until process restart")

    def _discard_capture(self, cap: Any) -> None:
        try:
            if cap.release() is False:
                self._capture_work.fail()
        except Exception:
            self._capture_work.fail()
            logger.warning("Failed to release superseded camera handle")

    def _discard_late_open(self, future: asyncio.Future) -> None:
        self._capture_work.finish(future)
        if future.cancelled():
            self._capture_work.fail()
            return
        try:
            cap = future.result()
        except Exception:
            logger.warning("Abandoned camera open failed", exc_info=True)
            return
        if cap is not None and cap is not self._cap:
            self._queue_release(cap)

    def _release_and_open(self, old: Optional[Any], revision: int) -> Optional[Any]:
        """Sync: release a prior handle (if any), then open a fresh one.

        Runs entirely in an executor thread (see ``_open_capture_async``)
        so that *both* the ``release()`` — which can block joining a V4L2
        worker thread parked in ``read()`` — and the open never run on the
        event loop. Release-before-open ordering matches the recovery path:
        a stranded handle is the exact failure that wedges ``/dev/video0``.
        """
        if old is not None:
            self._discard_capture(old)
        if self._open_invalid(revision):
            return None
        return self._open_capture()

    async def _open_capture_async(self, *, release_first: Optional[Any] = None) -> Optional[Any]:
        """Open the capture off the event loop with a hard timeout.

        Every open path (boot ``start()``, sleeping resume, poll-loop reopen,
        watchdog recovery) routes through here so a wedged V4L2 open can
        neither freeze the loop nor park the caller. On timeout we log and
        return ``None``; the orphaned executor thread is left to exit when
        its syscall unblocks (or, if it never does, the watchdog's
        process-restart escalation reclaims the fd). ``release_first`` lets
        callers hand off a prior handle so the release also happens off-loop.
        """
        # A timed-out worker still owns the driver until its late handle
        # is discarded. Never queue a second open over that ownership.
        if _capture_work_for(self._automation).pending:
            if release_first is not None:
                await self._discard_async(release_first)
            return None
        loop = asyncio.get_event_loop()
        revision = self._capture_revision
        try:
            pending = loop.run_in_executor(
                None, self._release_and_open, release_first, revision,
            )
        except Exception:
            if release_first is not None:
                self._capture_work.fail()
            raise
        # Recovery detaches the old handle before running its release and
        # the new open in one worker. Account for both until handoff.
        self._capture_work.track(pending)
        try:
            cap = await asyncio.wait_for(
                asyncio.shield(pending), timeout=CAP_OPEN_WATCHDOG_SECONDS,
            )
        except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
            if revision == self._capture_revision:
                self._capture_revision += 1
            pending.add_done_callback(self._discard_late_open)
            if isinstance(exc, asyncio.CancelledError):
                raise
            logger.warning(
                "Camera open exceeded %.0fs watchdog — treating as unavailable "
                "(V4L2 likely wedged; an executor thread may be parked on the "
                "open/read and holding /dev/video0 until the process restarts)",
                CAP_OPEN_WATCHDOG_SECONDS,
            )
            return None
        except Exception:
            self._capture_work.finish(pending)
            raise
        self._capture_work.finish(pending)
        return cap

    async def _recover_capture(self) -> None:
        """Release and reopen the capture handle from the asyncio thread.

        Called when the watchdog in ``poll_loop`` trips on a hung frame
        read. The orphaned executor thread is still parked inside
        ``cap.read()`` and holds ``self._cap_lock``; we deliberately do
        NOT take that lock here — OpenCV's ``release()`` is thread-safe
        at the C++ level and releasing under the orphan typically unblocks
        the V4L2 driver, letting the orphan exit cleanly on its next
        syscall. Release + reopen run off-loop with a hard timeout via
        ``_open_capture_async``. If reopen fails, ``self._cap`` stays
        ``None`` and ``_process_frame`` short-circuits at its top-of-function
        guard until a future iteration succeeds.
        """
        if not await self._replace_capture():
            logger.warning("Camera reopen during recovery failed; will retry next poll")
        else:
            logger.info("Camera capture recovered after watchdog timeout")

    async def poll_loop(self) -> None:
        """Background task — capture and classify one frame every POLL_INTERVAL seconds."""
        loop = asyncio.get_event_loop()

        while True:
            enrollment = None
            try:
                await asyncio.sleep(POLL_INTERVAL)

                if not self._enabled or self._paused:
                    continue

                # One poll can delegate several room decisions across awaits.
                enrollment = pin_gradient_enrollment(self._automation)

                # Recover capture handle here rather than ticking heartbeat
                # first — otherwise the lane reads "fresh" while every frame
                # short-circuits at _process_frame's _cap=None guard. Hit on
                # 2026-05-17 after a sleeping→working resume with a still-
                # locked V4L2 handle.
                if self._cap is None:
                    # Do not supersede the revision of a wake/recovery open.
                    if self._capture_work.pending:
                        continue
                    try:
                        opened = await self._replace_capture()
                    except Exception:
                        self._clear_pending_zone_candidacy(
                            "capture reopen failure",
                        )
                        raise
                    if not opened:
                        self._clear_pending_zone_candidacy(
                            "capture unavailable",
                        )
                        continue
                    logger.info("Camera capture reopened by poll loop")

                # Run blocking frame capture + inference in thread pool.
                # Wrap in asyncio.wait_for so a hung V4L2 read can't park the
                # poll loop indefinitely (heartbeat, lux refresh, fusion lane
                # all stop ticking when this await never returns). On timeout
                # we release/reopen the capture handle and resume polling;
                # the orphan executor thread will exit when its read unblocks.
                cap, revision = self._cap, self._capture_revision
                try:
                    result = await asyncio.wait_for(
                        loop.run_in_executor(
                            None, self._run_capture, cap, revision, self._process_frame,
                        ),
                        timeout=FRAME_READ_TIMEOUT_S,
                    )
                except asyncio.TimeoutError:
                    if not self._capture_current(cap, revision):
                        continue
                    self._clear_pending_zone_candidacy("frame read timeout")
                    logger.warning(
                        "Camera frame read exceeded %.1fs — releasing and "
                        "reopening capture",
                        FRAME_READ_TIMEOUT_S,
                    )
                    await self._recover_capture()
                    continue
                except Exception:
                    if not self._capture_current(cap, revision):
                        continue
                    self._capture_gap("frame processing failure")
                    raise
                if not self._capture_current(cap, revision):
                    continue
                if result is None:
                    self._capture_gap("no frame result")
                    continue
                if (
                    not isinstance(result, dict)
                    or result.get("status") not in ("present", "absent", "unknown")
                    or "confidence" not in result or "ambient_lux" not in result
                ):
                    self._capture_gap("invalid frame result")
                    continue

                status = result["status"]
                confidence = result["confidence"]
                source = result.get("source")
                pose_landmark_count = result.get("pose_landmark_count", 0)
                ambient_lux = result["ambient_lux"]
                frame_zone = result.get("zone")
                frame_posture = result.get("posture")
                authority_reason = result.get("authority_reason")

                # A valid frame can abstain. A closed handle, empty read or
                # failed processing must not keep the watchdog green.
                if self._heartbeat is not None:
                    self._heartbeat.tick("camera")
                captured_at = result.get("captured_at") or datetime.now(timezone.utc)
                if status == "unknown":
                    if not self._was_absent:
                        self._consecutive_absent = 0
                    if (self._yolo_presence_authority is not None
                            and result.get("authority_reason") != "present_dwell"):
                        self._yolo_presence_authority.reset()
                    prior_detection = self._last_detection
                    if prior_detection != "unknown":
                        logger.info(
                            "Camera authority became unknown (reason=%s)",
                            authority_reason,
                        )
                    self._last_detection = "unknown"
                    self._last_detection_at = captured_at
                    self._last_confidence = confidence
                    self._last_detection_source = source
                    self._last_ambient_lux = ambient_lux
                    self._update_ema_lux(ambient_lux)
                    if prior_detection != "unknown":
                        self._invalidate_presence_observation(
                            f"YOLO authority unknown: {authority_reason or 'unknown'}"
                        )
                    await self._ws_manager.broadcast(
                        "camera_update",
                        {
                            "detection": "unknown",
                            "detection_source": source,
                            "confidence": confidence,
                            "ambient_lux": ambient_lux,
                            "ema_lux": self._ema_lux,
                            "zone": None,
                            "posture": None,
                            "authority_reason": authority_reason,
                        },
                    )
                    continue

                if status != self._last_detection:
                    logger.info(
                        "Camera detection flip: %s → %s (source=%s, conf=%.2f)",
                        self._last_detection, status, source, confidence,
                    )
                self._last_detection = status
                self._last_detection_at = captured_at
                self._last_confidence = confidence
                self._last_detection_source = source
                self._last_ambient_lux = ambient_lux
                self._update_ema_lux(ambient_lux)

                # Dispatch blendshapes to personality subscribers (Phase A).
                # Only when emotion is enabled, a face was detected with
                # reasonable confidence, and the frame actually returned a
                # blendshape map. Async callbacks are awaited inline — they
                # are required to be fast (cache + return); slow work goes
                # in their own poll loops.
                blendshapes = result.get("blendshapes")
                if (
                    self._emotion_enabled
                    and blendshapes
                    and source == "face"
                    and confidence >= FACE_LANDMARKER_TRIGGER_CONFIDENCE
                    and self._blendshape_callbacks
                ):
                    bs_ts = self._last_detection_at
                    for cb in list(self._blendshape_callbacks):
                        if not self._capture_current(cap, revision):
                            break
                        try:
                            res = cb(blendshapes, confidence, bs_ts)
                            if asyncio.iscoroutine(res):
                                await res
                        except Exception:
                            logger.exception(
                                "blendshape callback raised — ignoring"
                            )
                if not self._capture_current(cap, revision):
                    continue
                # Run zone + posture hysteresis — may commit new committed values.
                # `present_observed` lets the hysteresis distinguish "user
                # absent this frame" (don't refresh stale commits) from
                # "user observed but candidate uncertain" (weak face / strong
                # face without pose — prior commit still valid, refresh
                # freshness so the lighting overlay honors it).
                present_observed = status == "present"
                zone_before = self._last_zone
                posture_before = self._last_posture
                self._apply_zone_hysteresis(
                    frame_zone, present_observed=present_observed,
                )
                self._apply_posture_hysteresis(
                    frame_posture, present_observed=present_observed,
                )

                # Fan out the just-settled state to PresenceFusion (or any
                # tagged-source consumer registered via
                # register_observation_callback). Done after hysteresis so
                # the reading carries committed zone/posture, not candidates.
                # Sync-only callbacks; intentionally simple — fusion's
                # on_observation is just a dict assignment.
                reading = None
                if self._observation_callbacks or self._occupancy_observation_callbacks:
                    try:
                        from backend.services.presence_fusion import (
                            PresenceReading,
                        )
                        # A YOLO person with no matching location support
                        # cannot refresh a previous Couch observation in fusion.
                        localized = source != "yolo" or (
                            present_observed and frame_zone is not None
                            and frame_zone == self._last_zone
                        )
                        reading = PresenceReading(
                            source="latitude",
                            captured_at=captured_at,
                            face_present=(status == "present"),
                            face_confidence=confidence,
                            detection_source=source,
                            zone=self._last_zone if localized else None,
                            posture=self._last_posture if localized else None,
                            pose_visible_landmarks=pose_landmark_count or None,
                        )
                        for cb in list(self._observation_callbacks):
                            try:
                                cb(reading)
                            except Exception:
                                logger.exception(
                                    "observation callback raised — ignoring"
                                )
                        notify = getattr(
                            self._automation, "notify_presence_observation", None,
                        )
                        if notify is not None:
                            await notify(reading)
                    except Exception:
                        logger.exception(
                            "failed to dispatch presence observation"
                        )

                if not self._capture_current(cap, revision):
                    continue
                # The engine's source-qualified state machine must see the
                # committed observation before the generic overlay repaint;
                # otherwise an idle couch commit can flash idle before relax.
                await self._maybe_notify_camera_commit(
                    zone_before=zone_before,
                    posture_before=posture_before,
                )

                if not self._capture_current(cap, revision):
                    continue
                # Compute the lux multiplier once — used by fusion factors,
                # the ML logger below, and the WebSocket broadcast at the end.
                current_multiplier = 1.0
                if self._calibrated and self._ema_lux is not None:
                    from backend.services.automation_engine import lux_to_multiplier
                    baseline = self._baseline_lux if self._baseline_lux is not None else 90.0
                    current_multiplier = lux_to_multiplier(
                        float(self._ema_lux), float(baseline)
                    )

                # Push a sanity observation for the source-trust registry —
                # liveness (heartbeat) says the camera is polling; this says
                # whether the lux it reports is trustworthy. The predicate
                # (camera_sanity) trips on the 5/27 "lux frozen while presence
                # toggles" signature so the ML quarantine gate can drop the
                # camera lane before it poisons the predictor again.
                if self._source_trust is not None:
                    self._source_trust.observe(
                        "camera",
                        {
                            "ema_lux": self._ema_lux,
                            "baseline_lux": self._baseline_lux,
                            "calibrated": self._calibrated,
                            "present": status == "present",
                            "consecutive_absent": self._consecutive_absent,
                            "confidence": confidence,
                        },
                    )

                # Build factors once and reuse for both the freshness report
                # below and any edge-triggered report_activity() call, so the
                # edge call doesn't overwrite the fusion slot with an empty
                # factors list.
                camera_factors = self._build_fusion_factors(
                    status=status,
                    detection_source=source,
                    confidence=confidence,
                    multiplier=current_multiplier,
                )

                # Append the multi-source attribution factor (Commit 3 of the
                # multi-camera fusion plan). PresenceFusion.as_fusion_factor()
                # returns None when no source has reported recently — in that
                # case we leave camera_factors as-is so we don't emit a
                # confusing "presence_sources: (empty)" pip.
                presence_fusion = getattr(
                    self._automation, "_presence_fusion", None,
                )
                if presence_fusion is not None:
                    presence_factor = presence_fusion.as_fusion_factor()
                    if presence_factor is not None:
                        camera_factors.append(presence_factor)

                # Keep the camera lane fresh in confidence fusion every cycle.
                # The edge-triggered report_activity() calls below drive actual
                # mode changes; this keeps fusion's signal alive while the user
                # sits steadily and no transition fires.
                fusion = getattr(self._automation, "_confidence_fusion", None)
                if fusion and status in ("present", "absent"):
                    fusion.report_signal(
                        "camera", "idle", confidence, factors=camera_factors,
                    )

                report = None
                if status == "present":
                    was_absent = self._consecutive_absent >= ABSENT_THRESHOLD
                    self._consecutive_absent = 0

                    # If we were absent for long enough, report idle (return).
                    if was_absent or self._was_absent:
                        self._was_absent = False
                        report = await self._automation.report_activity(
                            mode="idle", source="camera", factors=camera_factors,
                        )
                        # Occupancy reconciliation happens below through
                        # AwayManager after this activity edge is processed.
                        # Cameras never clear engine Away suppression directly.
                        logger.info(
                            "Presence detected via %s — reported idle "
                            "(confidence: %.2f, landmarks: %d, lux: %.0f)",
                            source or "unknown",
                            confidence,
                            pose_landmark_count,
                            ambient_lux,
                        )
                    if not self._capture_current(cap, revision):
                        continue
                    if reading is not None and self._occupancy_observation_callbacks:
                        for cb in list(self._occupancy_observation_callbacks):
                            if not self._capture_current(cap, revision):
                                break
                            try:
                                result = cb(reading)
                                if inspect.isawaitable(result):
                                    await result
                            except Exception:
                                logger.exception(
                                    "occupancy observation callback raised - ignoring"
                                )

                elif status == "absent":
                    self._consecutive_absent += 1

                    if self._consecutive_absent == ABSENT_THRESHOLD:
                        self._was_absent = True
                        # User has been gone long enough that any committed
                        # zone/posture is now stale by definition, since we
                        # have no idea where they'll re-enter from. Clearing
                        # here prevents an old location from surviving a long
                        # absence or a sleep cycle.
                        self._clear_committed_zone_posture("absent threshold")
                        report = await self._automation.report_activity(
                            mode="idle", source="camera", factors=camera_factors,
                        )
                        logger.info(
                            "No person detected for %ds — reported idle",
                            ABSENT_THRESHOLD * POLL_INTERVAL,
                        )

                if not self._capture_current(cap, revision):
                    continue
                # Log ML decision
                if self._ml_logger and status in ("present", "absent"):
                    # Applied here means an accepted idle edge that still owns
                    # the mode, independent of any individual light writes.
                    applied = (
                        isinstance(report, dict)
                        and report.get("semantic_disposition") == "accepted"
                        and report.get("reason") == "accepted"
                        and report.get("reported_mode") == "idle"
                        and report.get("semantic_mode") == "idle"
                        and report.get("authoritative_mode") == "idle"
                        and self._automation.current_mode == "idle"
                    )
                    await self._ml_logger.log_decision(
                        predicted_mode="idle",
                        confidence=confidence,
                        decision_source="camera",
                        factors={
                            "detection": status,
                            "detection_source": source,
                            "pose_landmark_count": pose_landmark_count,
                            "consecutive_absent": self._consecutive_absent,
                            "ambient_lux": ambient_lux,
                            "zone": self._last_zone,
                            "frame_zone": frame_zone,
                            "posture": self._last_posture,
                            "frame_posture": frame_posture,
                        },
                        applied=applied,
                    )

                if not self._capture_current(cap, revision):
                    continue
                # Broadcast status via WebSocket (multiplier already computed above)
                await self._ws_manager.broadcast(
                    "camera_update",
                    {
                        "detection": status,
                        "detection_source": source,
                        "confidence": confidence,
                        "pose_landmark_count": pose_landmark_count,
                        "ambient_lux": ambient_lux,
                        "ema_lux": self._ema_lux,
                        "baseline_lux": self._baseline_lux,
                        "calibrated": self._calibrated,
                        "current_multiplier": current_multiplier,
                        "consecutive_absent": self._consecutive_absent,
                        "zone": self._last_zone,
                        "posture": self._last_posture,
                        "candidate_posture": self._candidate_posture,
                    },
                )

            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Camera poll error: %s", exc, exc_info=True)
                await asyncio.sleep(POLL_INTERVAL)
            finally:
                release_gradient_enrollment(enrollment)

    def _clear_committed_zone_posture(self, reason: str) -> None:
        """Reset committed zone/posture (and any pending candidacy).

        Called on sustained absence and on resume from a sleeping pause —
        in both cases the prior commits are stale enough that consumers
        should treat zone/posture as unknown until a new commit lands.
        """
        if (
            self._last_zone is None
            and self._last_posture is None
            and self._candidate_zone is None
            and self._candidate_posture is None
        ):
            return
        logger.info(
            "Clearing committed zone/posture (reason=%s, was zone=%s posture=%s)",
            reason, self._last_zone, self._last_posture,
        )
        self._last_zone = None
        self._last_zone_at = None
        self._candidate_zone = None
        self._candidate_zone_since = None
        self._last_posture = None
        self._last_posture_at = None
        self._candidate_posture = None
        self._candidate_posture_since = None

    def _clear_pending_zone_candidacy(self, reason: str) -> None:
        """Break zone dwell continuity without changing committed state."""
        if self._candidate_zone is None and self._candidate_zone_since is None:
            return
        logger.debug(
            "Clearing pending zone candidacy (reason=%s, was zone=%s)",
            reason, self._candidate_zone,
        )
        self._candidate_zone = None
        self._candidate_zone_since = None

    def _apply_zone_hysteresis(
        self,
        candidate: Optional[str],
        *,
        present_observed: bool = False,
    ) -> None:
        """Update ``self._last_zone`` via a sustained-candidate rule.

        - ``candidate is None`` while a person is still observed: preserve an
          existing pending candidacy, but never create one. This lets an
          intermittent trustworthy zone signal accumulate its real elapsed
          dwell without allowing a weak face to establish a zone.
        - ``candidate is None`` while absent: clear any pending candidacy but
          keep the committed zone intact — a brief absence must not lose the
          last known zone.
        - ``candidate == self._last_zone``: steady state, clear candidacy.
        - Otherwise: start or continue a candidacy timer; only commit the new
          zone after ``ZONE_HYSTERESIS_SECONDS`` of sustained detection. This
          absorbs transient detections (e.g. walking through the accent chair
          region between desk and bed) without changing the zone.
        """
        now = datetime.now(timezone.utc)

        if candidate is None:
            # An uncertain-but-positive frame says nothing new about zone. It
            # may bridge an already trustworthy candidacy, but cannot start
            # one. An actual absent frame breaks person continuity and still
            # cancels the pending timer conservatively.
            if not present_observed:
                self._clear_pending_zone_candidacy("explicit absence")
            # Weak-face frames emit candidate=None
            # to prevent chair-back false positives from flipping the zone. When
            # the camera still observes a person (status=present), the prior
            # commit is semantically current — refresh the freshness timestamp
            # so the lighting overlay keeps honoring it. Brief-absence frames
            # (status=absent → present_observed=False) preserve but don't
            # refresh, so a user who left for the night still goes stale.
            if present_observed and self._last_zone is not None:
                self._last_zone_at = now
            return

        if candidate == self._last_zone:
            # Steady-state confirmation: refresh the commit timestamp so
            # downstream freshness gates (ZONE_POSTURE_FRESHNESS_SECONDS in
            # the lighting overlay) see a live reading. Without this refresh,
            # `_last_zone_at` only updates on zone TRANSITIONS, so a user who
            # has been in the same zone for >5 min appears "stale" to the
            # overlay and Branch 3 (bed-zone dim) silently disengages.
            self._last_zone_at = now
            self._candidate_zone = None
            self._candidate_zone_since = None
            return

        if candidate != self._candidate_zone:
            self._candidate_zone = candidate
            self._candidate_zone_since = now
            return

        if self._candidate_zone_since is None:
            self._candidate_zone_since = now
            return

        elapsed = (now - self._candidate_zone_since).total_seconds()
        if elapsed >= ZONE_HYSTERESIS_SECONDS:
            previous = self._last_zone or "unknown"
            logger.info(
                "Zone changed %s → %s (held %.1fs)",
                previous, candidate, elapsed,
            )
            self._last_zone = candidate
            self._last_zone_at = now
            self._candidate_zone = None
            self._candidate_zone_since = None

    def _apply_posture_hysteresis(
        self,
        candidate: Optional[str],
        *,
        present_observed: bool = False,
    ) -> None:
        """Update ``self._last_posture`` via a sustained-candidate rule.

        Mirrors ``_apply_zone_hysteresis`` with one key difference: posture
        only fires on pose-path polls, and pose is the fallback (~1 in ~10
        polls at 2–3m corner distance — face path dominates). Treating a
        ``None`` as "reset the pending candidate" would erase progress on
        every intervening face-only poll and posture would never commit.

        So ``None`` means "signal not observed this poll" — preserve the
        pending candidate and its start time. The next non-None poll either
        reinforces the candidate (letting elapsed time commit it) or
        replaces it with a new candidate and restarts the timer.
        """
        now = datetime.now(timezone.utc)

        # Posture has no consumer since the 2026-05-27 living-room move (the
        # bed-zone overlays + zone_posture_rule that read it are dormant). At
        # the desk it was always noise (the desk occludes hips → MediaPipe
        # places the landmark at chest level → false reclined); on the couch
        # it's simply unconsumed. Suppress for both Latitude zones so we don't
        # publish a meaningless reclined/upright over status + WebSocket.
        if self._last_zone in (ZONE_DESK, ZONE_COUCH):
            if self._last_posture is not None or self._candidate_posture is not None:
                self._last_posture = None
                self._last_posture_at = None
                self._candidate_posture = None
                self._candidate_posture_since = None
            return

        if candidate is None:
            # Face path can't classify posture (no torso landmarks). When the
            # camera observes a person but pose didn't fire this frame, the
            # prior posture commit is still semantically current — refresh
            # the freshness timestamp. Without this, dim-room sessions where
            # pose fires only ~1-in-10 polls let posture freshness expire
            # while the user is still reclined in bed.
            if present_observed and self._last_posture is not None:
                self._last_posture_at = now
            return

        if candidate == self._last_posture:
            # Steady-state confirmation: refresh the commit timestamp so
            # downstream freshness gates see a live reading. Mirrors the
            # zone hysteresis fix; without it, posture goes "stale" to the
            # lighting overlay even though the camera is still observing
            # the same posture every frame.
            self._last_posture_at = now
            self._candidate_posture = None
            self._candidate_posture_since = None
            return

        if candidate != self._candidate_posture:
            self._candidate_posture = candidate
            self._candidate_posture_since = now
            return

        if self._candidate_posture_since is None:
            self._candidate_posture_since = now
            return

        elapsed = (now - self._candidate_posture_since).total_seconds()
        if elapsed >= POSTURE_HYSTERESIS_SECONDS:
            previous = self._last_posture or "unknown"
            logger.info(
                "Posture changed %s → %s (held %.1fs)",
                previous, candidate, elapsed,
            )
            self._last_posture = candidate
            self._last_posture_at = now
            self._candidate_posture = None
            self._candidate_posture_since = None

    async def _maybe_notify_camera_commit(
        self,
        *,
        zone_before: Optional[str],
        posture_before: Optional[str],
    ) -> None:
        """Nudge the engine to re-apply lights when zone or posture commits.

        Called once per poll, after both hysteresis methods have run.
        Compares pre-hysteresis state to post-hysteresis state and only
        fires when a value transitioned to a new non-None commit
        (normally a new Couch location). Skips:

        - Steady-state refreshes (value unchanged) — those touched the
          ``_committed_at`` timestamp only; the overlay's output is
          identical so a re-apply would just be wasted writes.
        - Clears (commit → None) — overlay no-ops on missing values.
        - First-frame initialization where both before and after are None.

        Why this exists: ``_apply_mode`` only runs on mode transitions,
        and ``run_loop``'s 60s periodic re-apply skips entirely when a
        manual override is active. Without this hook, a zone/posture
        commit landing AFTER lights have already settled (common
        post-restart, when hysteresis takes 60-120s) would leave the
        lights at the no-overlay baseline until the next mode change.
        """
        zone_committed = (
            self._last_zone is not None
            and self._last_zone != zone_before
        )
        posture_committed = (
            self._last_posture is not None
            and self._last_posture != posture_before
        )
        if not (zone_committed or posture_committed):
            return
        if self._automation is None:
            return
        notify = getattr(self._automation, "notify_camera_commit", None)
        if notify is None:
            return
        try:
            await notify()
        except Exception:
            logger.exception(
                "notify_camera_commit failed (zone_committed=%s, "
                "posture_committed=%s)",
                zone_committed, posture_committed,
            )

    def _evaluate_pose(self, pose_result: Any) -> tuple[bool, float, int]:
        """Decide whether a pose result constitutes a visible person.

        Counts torso landmarks (nose, shoulders, hips) whose visibility
        exceeds ``MIN_POSE_VISIBILITY``. Returns ``(is_present, mean_vis, count)``
        where ``mean_vis`` is the average visibility over the torso landmarks
        that passed the threshold (used as pose-path "confidence" for logging
        and fusion).
        """
        if pose_result is None or not getattr(pose_result, "pose_landmarks", None):
            return False, 0.0, 0
        landmarks = pose_result.pose_landmarks[0]
        visibilities: list[float] = []
        for idx in POSE_TORSO_INDICES:
            if idx < len(landmarks):
                vis = float(getattr(landmarks[idx], "visibility", 0.0))
                if vis >= MIN_POSE_VISIBILITY:
                    visibilities.append(vis)
        count = len(visibilities)
        if count < POSE_MIN_LANDMARKS:
            return False, 0.0, count
        mean_vis = sum(visibilities) / count
        return True, mean_vis, count

    def _evaluate_posture(self, pose_result: Any) -> Optional[str]:
        """Derive upright vs reclined from shoulder/hip Y in normalized coords.

        Returns None when hip visibility is too low to compute a meaningful
        delta — hysteresis preserves the last committed posture through brief
        pose misses rather than treating the blank as a posture change.
        """
        if pose_result is None or not getattr(pose_result, "pose_landmarks", None):
            return None
        landmarks = pose_result.pose_landmarks[0]

        def _mean_y(
            indices: tuple[int, ...],
            min_vis: float = MIN_POSE_VISIBILITY,
        ) -> Optional[float]:
            ys = [
                float(landmarks[i].y) for i in indices
                if i < len(landmarks)
                and float(getattr(landmarks[i], "visibility", 0.0)) >= min_vis
            ]
            return sum(ys) / len(ys) if ys else None

        shoulder_y = _mean_y((POSE_LEFT_SHOULDER, POSE_RIGHT_SHOULDER))
        hip_y = _mean_y(
            (POSE_LEFT_HIP, POSE_RIGHT_HIP),
            min_vis=MIN_POSE_VISIBILITY_HIP,
        )
        if shoulder_y is None or hip_y is None:
            return None
        delta = hip_y - shoulder_y
        if delta < POSTURE_MIN_ANATOMICAL_DELTA:
            return None
        return POSTURE_UPRIGHT if delta >= POSTURE_UPRIGHT_MIN_DELTA else POSTURE_RECLINED

    @staticmethod
    def _yolo_unknown_result(
        ambient_lux: float,
        reason: str,
        captured_at: datetime,
        confidence: float | None = None,
    ) -> dict:
        return {
            "captured_at": captured_at,
            "status": "unknown",
            "confidence": confidence or 0.0,
            "source": "yolo",
            "pose_landmark_count": 0,
            "ambient_lux": ambient_lux,
            "zone": None,
            "posture": None,
            "blendshapes": None,
            "authority_reason": reason,
        }

    def _process_frame(self) -> Optional[dict]:
        """Capture a frame, run both face detection and pose landmarker,
        arbitrate via face-confidence threshold, compute ambient lux.

        Runs in a thread pool executor. Frames never leave this method —
        they are overwritten and dereferenced before returning.

        Selection (in order):
          1. Face strong (conf ≥ FACE_TRUST_THRESHOLD) → face wins outright;
             if pose also present, borrow its posture as a free upgrade.
          2. Pose present (≥3 torso landmarks at ≥MIN_POSE_VISIBILITY) → pose
             wins. Rescues the chair-back-vs-real-face ambiguous case where
             two face detections trade `max(score)` frame-to-frame.
          3. Weak face only (no pose) → presence accepted but zone=None and
             posture=None. We don't trust low-confidence face detections to
             drive zone changes — chair-back / picture-frame silhouettes
             regularly clear MIN_FACE_CONFIDENCE. Hysteresis preserves the
             last pose-committed zone through dim periods.
          4. Else → absent.

        Returns:
            Dict with status, confidence, source, ambient_lux, and
            pose_landmark_count, or None on failure.
        """
        import cv2

        shadow = self._shadow_coordinator
        ticket = None
        if shadow is not None:
            try:
                ticket = shadow.capture_ticket()
            except Exception:
                logger.debug("Optional camera ticket unavailable")
        cap, revision = self._cap, self._capture_revision
        face_anchors = self._face_anchor_at
        authority = self._yolo_presence_authority
        with self._cap_lock:
            if cap is None or cap is not self._cap or not cap.isOpened():
                return None
            ret, frame = cap.read()
        if cap is not self._cap or self._open_invalid(revision):
            return None
        if not ret or frame is None:
            return None
        captured_tick = time.monotonic()
        captured_at = datetime.now(timezone.utc)

        try:
            import mediapipe as mp

            # Downsample if the camera returns a larger frame
            h, w = frame.shape[:2]
            if w > FRAME_WIDTH or h > FRAME_HEIGHT:
                frame = cv2.resize(frame, (FRAME_WIDTH, FRAME_HEIGHT))

            # Shadow challengers observe this exact authoritative frame.
            if (ticket is not None and shadow is self._shadow_coordinator
                    and cap is self._cap and not self._open_invalid(revision)):
                try:
                    frame_h, frame_w = frame.shape[:2]
                    shadow.submit(
                        frame, captured_at=captured_at, width=frame_w, height=frame_h,
                        expected_generation=ticket, captured_monotonic=captured_tick,
                    )
                except Exception:
                    logger.debug("camera shadow submit failed", exc_info=True)

            # Compute ambient light level from the zone-matching half of
            # the frame. Full-frame mean was biased by the brighter bed
            # side when the user was at the desk (and vice versa).
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            ambient_lux = _zone_weighted_lux(gray, self._last_zone)

            yolo_decision = None
            yolo_confidence = None
            if self._yolo_authority_enabled:
                adapter = self._yolo_authority_adapter
                if adapter is None or authority is None:
                    return self._yolo_unknown_result(ambient_lux, "unavailable", captured_at)
                try:
                    yolo_output = adapter.infer_frame(frame)
                    yolo_confidence = yolo_output.max_person_confidence
                    if cap is not self._cap or self._open_invalid(revision):
                        return None
                    yolo_decision = authority.evaluate(yolo_confidence)
                except Exception:
                    logger.exception("YOLO26 Latitude authority inference failed")
                    return self._yolo_unknown_result(ambient_lux, "inference_error", captured_at)
                if yolo_decision == "unknown":
                    reason = "blinded"
                    if (
                        yolo_confidence is not None
                        and yolo_confidence > authority.blinded_confidence_ceiling
                    ):
                        reason = "present_dwell"
                    return self._yolo_unknown_result(
                        ambient_lux, reason, captured_at, yolo_confidence
                    )
                if yolo_decision == "absent":
                    return {
                        "captured_at": captured_at,
                        "status": "absent", "confidence": yolo_confidence or 0.0,
                        "source": "yolo", "pose_landmark_count": 0,
                        "ambient_lux": ambient_lux, "zone": None,
                        "posture": None, "blendshapes": None,
                        "authority_reason": "yolo_absent",
                    }

            # Convert to RGB for MediaPipe (reused across both detectors)
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

            # Face detection (~15ms at 640×480)
            face_best = None
            face_conf = 0.0
            face_zone = None
            face_results = self._face_detector.detect(mp_image)
            if face_results.detections:
                face_best = max(
                    face_results.detections,
                    key=lambda d: d.categories[0].score,
                )
                face_conf = float(face_best.categories[0].score)
                # Living-room camera frames a single area — the couch. The old
                # desk/bed center-X split was bedroom geometry (see ZONE_COUCH).
                face_zone = ZONE_COUCH

            # Face-anchor refresh. Any face above FACE_ANCHOR_MIN_CONFIDENCE
            # refreshes its zone's anchor. The TTL is checked downstream when
            # arbitrating pose-only present commits.
            if (
                face_best is not None
                and face_conf >= FACE_ANCHOR_MIN_CONFIDENCE
                and face_zone is not None
            ):
                if cap is not self._cap or self._open_invalid(revision):
                    return None
                face_anchors[face_zone] = captured_at

            # Face Landmarker (emotion only — ~20ms, ~3MB model). Conditional
            # on emotion_enabled AND a face already detected above with
            # sufficient confidence; otherwise we'd burn the budget producing
            # garbage blendshapes on furniture silhouettes.
            blendshapes: Optional[dict[str, float]] = None
            if (
                self._emotion_enabled
                and self._face_landmarker is not None
                and face_best is not None
                and face_conf >= FACE_LANDMARKER_TRIGGER_CONFIDENCE
            ):
                try:
                    fl_result = self._face_landmarker.detect(mp_image)
                    if fl_result.face_blendshapes:
                        blendshapes = {
                            cat.category_name: float(cat.score)
                            for cat in fl_result.face_blendshapes[0]
                        }
                except Exception:
                    logger.debug("FaceLandmarker.detect failed", exc_info=True)

            # Pose landmarker (~60ms at 640×480) — runs every frame so it can
            # arbitrate when face is unreliable. Total per-frame cost ~75ms,
            # well under the 2s poll budget.
            pose_present = False
            pose_mean_vis = 0.0
            pose_count = 0
            pose_zone = None
            pose_posture = None
            pose_result = None
            if self._pose_landmarker is not None:
                pose_result = self._pose_landmarker.detect(mp_image)
                pose_present, pose_mean_vis, pose_count = self._evaluate_pose(
                    pose_result
                )
                if pose_present:
                    # Single living-room zone — see ZONE_COUCH. The old
                    # shoulder-center-X split was bedroom desk/bed geometry.
                    pose_zone = ZONE_COUCH
                    pose_posture = self._evaluate_posture(pose_result)

            if yolo_decision == "present":
                # YOLO owns person authority; MediaPipe may only contribute
                # the same conservative localization it was already trusted
                # for before promotion. This preserves existing Couch context
                # without allowing a furniture-only MediaPipe hit to create
                # physical presence on its own.
                support_zone = None
                support_posture = None
                if face_best is not None and face_conf >= FACE_TRUST_THRESHOLD:
                    support_zone = face_zone
                    support_posture = pose_posture if pose_present else None
                elif pose_present:
                    # YOLO has already established that this frame contains a
                    # real person. The face-anchor gate exists to stop an
                    # empty chair from turning a MediaPipe pose silhouette into
                    # physical presence; under YOLO-present authority that
                    # furniture ambiguity is already resolved. MediaPipe pose
                    # may therefore provide Couch localization, while YOLO
                    # presence without face/pose support still stays zone=None.
                    support_zone = pose_zone
                    support_posture = pose_posture
                return {
                    "captured_at": captured_at,
                    "status": "present",
                    "confidence": yolo_confidence or 0.0,
                    "source": "yolo",
                    "pose_landmark_count": pose_count,
                    "ambient_lux": ambient_lux,
                    "zone": support_zone,
                    "posture": support_posture,
                    "blendshapes": blendshapes,
                    "authority_reason": "yolo_present",
                }

            # Selection — face wins outright above the trust threshold,
            # otherwise pose-strong overrules a weak face read.
            if face_best is not None and face_conf >= FACE_TRUST_THRESHOLD:
                return {
                    "captured_at": captured_at,
                    "status": "present",
                    "confidence": face_conf,
                    "source": "face",
                    "pose_landmark_count": pose_count,
                    "ambient_lux": ambient_lux,
                    "zone": face_zone,
                    # Borrow pose's posture as a free upgrade when available.
                    "posture": pose_posture if pose_present else None,
                    "blendshapes": blendshapes,
                }

            if pose_present:
                # Face-anchor gate. Pose alone (no co-temporal strong face)
                # cannot distinguish a real user from the empty office chair
                # — chair's torso-symmetric silhouette fires pose at 0.98
                # with all 5 landmarks (2026-05-21 truth-table). Require a
                # recent face anchor before honoring this commit.
                #
                # When pose_zone is None (both shoulders below visibility
                # floor — deep profile, bent forward), fall back to the
                # most-recent anchor in ANY zone. The zone ambiguity is
                # about localization, not presence — a face seen anywhere
                # recently is evidence of a real person who's now reoriented.
                if pose_zone:
                    anchor_at = face_anchors.get(pose_zone)
                else:
                    anchor_at = (
                        max(face_anchors.values())
                        if face_anchors else None
                    )
                anchor_age = (
                    (datetime.now(timezone.utc) - anchor_at).total_seconds()
                    if anchor_at is not None
                    else None
                )
                anchor_fresh = (
                    anchor_age is not None and anchor_age <= FACE_ANCHOR_TTL_SECONDS
                )
                if anchor_fresh:
                    return {
                        "captured_at": captured_at,
                        "status": "present",
                        "confidence": pose_mean_vis,
                        "source": "pose",
                        "pose_landmark_count": pose_count,
                        "ambient_lux": ambient_lux,
                        "zone": pose_zone,
                        "posture": pose_posture,
                        "blendshapes": blendshapes,
                    }
                # Stale anchor — pose silhouette is more likely furniture
                # than the user. Fall through to weak-face / absent paths.
                # The face fallback below would also need anchor support if
                # face_best is weak; we keep the existing low-lux floor as
                # the second line of defense.

            # A weak face can maintain presence but must not move the last
            # committed zone. In dim light chair backs can score as faces
            # and interrupt the sustained absence needed for transit lighting.
            if face_best is not None and not (
                self._ema_lux is not None
                and self._ema_lux < LOW_LUX_THRESHOLD
                and face_conf < LOW_LUX_FACE_FLOOR_CONF
            ):
                return {
                    "captured_at": captured_at,
                    "status": "present",
                    "confidence": face_conf,
                    "source": "face",
                    "pose_landmark_count": 0,
                    "ambient_lux": ambient_lux,
                    "zone": None,
                    "posture": None,  # Face path can't derive torso geometry
                    "blendshapes": blendshapes,
                }

            return {
                "captured_at": captured_at,
                "status": "absent",
                "confidence": 0.0,
                "source": None,
                "pose_landmark_count": 0,
                "ambient_lux": ambient_lux,
                "zone": None,
                "posture": None,
                "blendshapes": None,
            }

        finally:
            # Privacy: ensure frame data is dereferenced
            frame = None  # noqa: F841
            rgb = None  # noqa: F841
            gray = None  # noqa: F841

    async def capture_snapshot(self, annotate: bool = False) -> Optional[bytes]:
        """Grab one frame from the existing capture device and return JPEG bytes.

        Returns None if the service is disabled, paused (sleeping mode), still
        calibrating, or the capture handle is unavailable. Frame bytes are
        never persisted to disk — only the encoded JPEG buffer is returned.
        """
        if not self._enabled or self._paused or self._calibrating:
            return None
        if self._cap is None or not self._cap.isOpened():
            return None
        loop = asyncio.get_event_loop()
        cap, revision = self._cap, self._capture_revision
        jpeg = await loop.run_in_executor(
            None, self._run_capture, cap, revision, self._capture_snapshot_sync, annotate,
        )
        return jpeg if self._capture_current(cap, revision) else None

    def _capture_snapshot_sync(self, annotate: bool) -> Optional[bytes]:
        """Blocking snapshot worker. Runs in the default executor."""
        import cv2

        cap, revision = self._cap, self._capture_revision
        with self._cap_lock:
            if cap is None or cap is not self._cap or not cap.isOpened():
                return None
            ret, frame = cap.read()
        if cap is not self._cap or self._open_invalid(revision):
            return None

        if not ret or frame is None:
            return None

        jpeg: Optional[bytes] = None
        rgb = None
        try:
            if annotate:
                frame_h, frame_w = frame.shape[:2]
                pose_count = 0
                pose_vis = 0.0
                try:
                    import mediapipe as mp

                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

                    # Face box
                    face_results = (
                        self._face_detector.detect(mp_image)
                        if self._face_detector else None
                    )
                    if face_results and face_results.detections:
                        for det in face_results.detections:
                            bbox = det.bounding_box
                            x1, y1 = int(bbox.origin_x), int(bbox.origin_y)
                            x2, y2 = x1 + int(bbox.width), y1 + int(bbox.height)
                            conf = float(det.categories[0].score) if det.categories else 0.0
                            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 2)
                            cv2.putText(
                                frame,
                                f"{conf:.2f}",
                                (x1, max(y1 - 6, 12)),
                                cv2.FONT_HERSHEY_SIMPLEX,
                                0.45,
                                (0, 0, 255),
                                1,
                                cv2.LINE_AA,
                            )

                    # Pose skeleton (always draw when available for richer debug)
                    if self._pose_landmarker is not None:
                        pose_result = self._pose_landmarker.detect(mp_image)
                        _, pose_vis, pose_count = self._evaluate_pose(pose_result)
                        if pose_result and pose_result.pose_landmarks:
                            landmarks = pose_result.pose_landmarks[0]

                            def to_px(idx: int) -> Optional[tuple[int, int]]:
                                if idx >= len(landmarks):
                                    return None
                                lm = landmarks[idx]
                                if float(getattr(lm, "visibility", 0.0)) < MIN_POSE_VISIBILITY:
                                    return None
                                return (int(lm.x * frame_w), int(lm.y * frame_h))

                            # Torso edges (cyan lines)
                            for a, b in POSE_SKELETON_EDGES:
                                pa = to_px(a)
                                pb = to_px(b)
                                if pa and pb:
                                    cv2.line(frame, pa, pb, (255, 200, 0), 1, cv2.LINE_AA)

                            # Landmark dots (yellow)
                            for idx in POSE_TORSO_INDICES:
                                p = to_px(idx)
                                if p:
                                    cv2.circle(frame, p, 3, (0, 255, 255), -1, cv2.LINE_AA)
                except Exception as exc:
                    logger.warning("Snapshot annotation failed: %s", exc)

                # Single COUCH label at bottom-left. The bedroom desk/bed
                # left-right split + threshold line was retired with the
                # 2026-05-27 Latitude→living-room move — ZONE_COUCH is the
                # camera's only zone now, so a single zone label is sufficient.
                try:
                    cv2.putText(frame, "COUCH", (6, frame_h - 8),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                                (0, 0, 0), 2, cv2.LINE_AA)
                    cv2.putText(frame, "COUCH", (6, frame_h - 8),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                                (220, 220, 220), 1, cv2.LINE_AA)
                except Exception as exc:
                    logger.debug("Zone overlay failed: %s", exc)

                multiplier: Optional[float] = None
                if self._calibrated and self._ema_lux is not None:
                    from backend.services.automation_engine import lux_to_multiplier
                    baseline = self._baseline_lux if self._baseline_lux is not None else 90.0
                    multiplier = lux_to_multiplier(float(self._ema_lux), float(baseline))

                zone_display = self._last_zone or "--"
                if self._candidate_zone and self._candidate_zone != self._last_zone:
                    zone_display += f" (→{self._candidate_zone})"

                overlay_lines = [
                    f"ema_lux={self._ema_lux:.1f}" if self._ema_lux is not None else "ema_lux=--",
                    f"baseline={self._baseline_lux:.1f}" if self._baseline_lux is not None else "baseline=--",
                    f"mult={multiplier:.2f}" if multiplier is not None else "mult=--",
                    f"detection={self._last_detection}",
                    f"src={self._last_detection_source or '--'}",
                    f"pose_vis={pose_vis:.2f} ({pose_count}/{len(POSE_TORSO_INDICES)})" if pose_count else "pose_vis=--",
                    f"zone={zone_display}",
                ]
                for i, line in enumerate(overlay_lines):
                    y = 14 + i * 14
                    cv2.putText(frame, line, (5, y), cv2.FONT_HERSHEY_SIMPLEX,
                                0.4, (0, 0, 0), 2, cv2.LINE_AA)
                    cv2.putText(frame, line, (5, y), cv2.FONT_HERSHEY_SIMPLEX,
                                0.4, (255, 255, 255), 1, cv2.LINE_AA)

            ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if not ok:
                return None
            jpeg = buf.tobytes()
        finally:
            # Privacy: drop frame references before returning.
            frame = None  # noqa: F841
            rgb = None  # noqa: F841

        return jpeg

    async def on_mode_change(self, new_mode: str) -> None:
        """Mode-change callback — pause polling during sleeping mode.

        Pausing turns off the camera (LED goes dark) for sleep privacy.
        """
        if self._closed:
            return
        if new_mode == "sleeping":
            if not self._paused:
                if not self._enabled:
                    self._startup_reason = "camera_paused"
                self._capture_revision += 1
                self._paused = True
                self._reset_lux()
                old, self._cap = self._cap, None
                try:
                    if self._shadow_coordinator is not None:
                        self._shadow_lifecycle(self._shadow_coordinator.on_sleeping)
                    if self._heartbeat is not None:
                        self._heartbeat.deregister("camera")
                    if self._source_trust is not None:
                        self._source_trust.deregister("camera")
                finally:
                    if old is not None:
                        await self._discard_async(old)
                logger.info("Camera paused for sleeping mode")
        else:
            if self._paused:
                self._paused = False
                if not self._enabled:
                    return
                if self._shadow_coordinator is not None:
                    self._shadow_lifecycle(self._shadow_coordinator.on_resume)
                if self._heartbeat is not None:
                    self._heartbeat.register("camera", float(POLL_INTERVAL))
                self._register_camera_sanity()
                # Pre-sleep detections are not live authority after capture
                # resumes. Require a new frame and a new zone commit.
                self._invalidate_live_detection_state()
                # Reopen camera — release any stranded handle first, off-loop +
                # bounded, matching the recovery path. A handle left over from
                # a failed sleep-entry release is exactly what wedges
                # /dev/video0 across the sleep cycle.
                if await self._replace_capture():
                    logger.info("Camera resumed after sleeping mode")
                else:
                    logger.warning("Camera unavailable after sleep — will retry next poll")

    async def close(self) -> bool:
        """Stop capture and report whether this service's releases are confirmed.

        Idempotent: safe to call on a half-dead service. Cancels the
        poll_loop task if we own a handle to it so a respawn doesn't
        race with the old loop's next iteration.
        """
        self._closed = True
        self._reset_lux()
        self._capture_revision += 1
        self._enabled = False
        if self._shadow_coordinator is not None:
            self._shadow_lifecycle(self._shadow_coordinator.stop)
        if self._heartbeat is not None:
            self._heartbeat.deregister("camera")
        if self._source_trust is not None:
            self._source_trust.deregister("camera")
        if self._poll_task is not None and not self._poll_task.done():
            self._poll_task.cancel()
            try:
                await self._poll_task
            except (asyncio.CancelledError, Exception):
                # CancelledError is the expected outcome; any other
                # exception was already logged inside poll_loop's
                # top-level except block, so we just swallow here.
                pass
        self._poll_task = None
        old, self._cap = self._cap, None
        if old is not None:
            await self._discard_async(old)
        if self._face_detector:
            self._face_detector.close()
            self._face_detector = None
        if self._pose_landmarker:
            self._pose_landmarker.close()
            self._pose_landmarker = None
        return self._capture_work.confirmed

    def get_status(self) -> dict:
        """Return current camera service status for health checks."""
        now = datetime.now(timezone.utc)
        face_anchor_age_s = {
            zone: (now - ts).total_seconds()
            for zone, ts in self._face_anchor_at.items()
        }
        return {
            "enabled": self._enabled,
            "paused": self._paused,
            "last_detection": self._last_detection,
            "detection_source": self._last_detection_source,
            "confidence": self._last_confidence,
            "pose_available": self._pose_landmarker is not None,
            "presence_authority_ready": self.presence_authority_ready,
            "yolo_authority_enabled": self._yolo_authority_enabled,
            "yolo_authority_ready": self._yolo_authority_adapter is not None,
            "yolo_authority_init_error": self._yolo_authority_init_error,
            "ambient_lux": self._last_ambient_lux,
            "ema_lux": self._ema_lux,
            "baseline_lux": self._baseline_lux,
            "calibrated": self._calibrated,
            "brightness_reason": None if self._paused or self._calibrated else self._brightness_reason,
            "calibrating": self._calibrating,
            "exposure_value": self._exposure_value,
            "consecutive_absent": self._consecutive_absent,
            "poll_interval": POLL_INTERVAL,
            "absent_threshold": ABSENT_THRESHOLD,
            "zone": self._last_zone,
            "candidate_zone": self._candidate_zone,
            "posture": self._last_posture,
            "candidate_posture": self._candidate_posture,
            "face_anchor_age_s_by_zone": face_anchor_age_s,
            "face_anchor_ttl_s": FACE_ANCHOR_TTL_SECONDS,
        }


# ----------------------------------------------------------------------
# Module-level helpers — spawn + watchdog
# ----------------------------------------------------------------------

# How stale the camera heartbeat must be before the watchdog respawns
# the service. Set well above 2x POLL_INTERVAL (the /health staleness
# threshold) so we only step in for genuine wedges, not transient slow
# frames. Picked at 60s — the V4L2-wedge incident on 2026-05-20 ran for
# 12h before manual intervention. End-to-end detection latency is
# bounded by CAMERA_WATCHDOG_INTERVAL_SECONDS + CAMERA_WATCHDOG_STALE_SECONDS
# (worst case: heartbeat just went stale right after the previous tick).
CAMERA_WATCHDOG_STALE_SECONDS = 60.0

# How often the watchdog re-evaluates. 5 minutes balances "fast enough
# to recover the lane during a single working session" with "infrequent
# enough that a flapping V4L2 doesn't churn." A respawn itself takes
# ~3–5s (model download is cached after first boot).
CAMERA_WATCHDOG_INTERVAL_SECONDS = 300.0
# One extra check for a missed device open, never a rapid retry loop.
CAMERA_BOOT_RECHECK_SECONDS = 15.0

# When an orphaned cv2/V4L2 worker thread parks holding /dev/video0, the
# fd is leaked *inside this process* — in-process respawn can never reclaim
# it (release() from another thread doesn't free a parked fd). The only
# reliable reclaim is a fresh process, which systemd (Restart=always) gives
# us on exit. After this many consecutive watchdog respawns fail to bring
# the lane back, escalate to a process restart. 3 ≈ 15 min of in-process
# attempts before the heavier hammer — both the 2026-05-20 (12h) and
# 2026-05-27 (7.8h) wedges needed a manual restart that this automates.
CAMERA_WEDGE_RESTART_THRESHOLD = 3

# Hard ceiling on the bounded spawn await inside the watchdog. A spawn that
# exceeds this is treated as a failed respawn (counts toward escalation) so
# a hung start() can never silence the supervisor again (root cause of the
# 2026-05-27 watchdog going dark for ~4h). Generous over start()'s normal
# ~3–5s and over CAP_OPEN_WATCHDOG_SECONDS so an honest slow boot isn't cut off.
CAMERA_SPAWN_WATCHDOG_SECONDS = 30.0

# Don't let the process-restart escalation become a boot loop if the camera
# is wedged at the hardware level (a fresh process would re-wedge and re-exit).
# Persist the last escalation time and refuse another within this window.
CAMERA_WEDGE_RESTART_COOLDOWN_SECONDS = 3600.0


# The dashboard, watchdog and remediator share one physical camera.
_camera_lifecycle = asyncio.Lock()


class CameraPreferenceError(RuntimeError):
    """Persistence failed before the live camera change was attempted."""


async def set_camera_preference(app: "FastAPI", enabled: bool) -> dict:
    """Keep the saved preference, live service and recovery attempts in order."""
    from backend.api.routes.routines import save_setting

    async with _camera_lifecycle:
        # Invalidate prior recovery decisions even if an Off / On sequence
        # ends with the same preference and no published service.
        app.state.camera_preference_token = object()
        try:
            await save_setting("camera_enabled", {"enabled": enabled})
        except Exception as exc:
            raise CameraPreferenceError("Camera preference save failed") from exc
        app.state.latitude_camera_configured = enabled
        if not enabled:
            app.state.latitude_camera_startup_reason = None
        return await _replace_camera(app, reason="api_toggle", enabled=enabled)


def _camera_recovery_paused(app: "FastAPI") -> bool:
    return (
        getattr(app.state, "latitude_camera_configured", None) is False
        or getattr(getattr(app.state, "automation", None), "current_mode", None) == "sleeping"
    )


async def start_camera_at_boot(app: "FastAPI") -> None:
    """Record one process-local startup outcome, independent of later recovery."""
    app.state.latitude_camera_startup_reason = None
    if getattr(app.state, "latitude_camera_configured", None) is not True:
        return
    try:
        result = await spawn_camera_service(app, reason="startup")
    except Exception:
        result = {"status": "error", "code": "camera_start_failed"}
    if result.get("status") == "ok":
        return
    code = result.get("code")
    if code not in (
        "camera_paused", "camera_pending", "camera_unavailable",
        "camera_dependency_unavailable", "camera_model_unavailable",
        "camera_shutdown_unconfirmed",
    ):
        code = "camera_start_failed"
    if code == "camera_shutdown_unconfirmed" and _capture_work_for(app.state.automation).pending:
        code = "camera_pending"
    app.state.latitude_camera_startup_reason = code
    if code in ("camera_paused", "camera_pending"):
        logger.info("Camera startup held (%s)", code)
    else:
        logger.warning("Camera startup unavailable (%s)", code)


async def spawn_camera_service(
    app: "FastAPI", *, reason: str, expected: "_WatchdogCheck | None" = None,
) -> dict:
    """Recover a failed camera only if it is still configured to run."""
    async with _camera_lifecycle:
        if _camera_recovery_paused(app):
            return {"status": "error", "code": "camera_paused", "detail": "Camera disabled or paused"}
        if expected is not None and not expected.matches(app):
            return {"status": "error", "code": "camera_pending", "detail": "Camera state changed"}
        # The watchdog can queue behind an owner action. Never retire a
        # camera that appeared while a missing-service check was waiting.
        if reason in ("startup", "watchdog_no_service") and getattr(app.state, "camera_service", None) is not None:
            return {"status": "error", "code": "camera_pending", "detail": "Camera already assigned"}
        if _capture_work_for(app.state.automation).pending:
            return {"status": "error", "code": "camera_pending", "detail": "Capture work pending"}
        return await _replace_camera(app, reason=reason, enabled=True, expected=expected)


def _shutdown_unconfirmed() -> dict:
    return {
        "status": "error", "code": "camera_shutdown_unconfirmed",
        "detail": "Could not confirm camera shutdown",
    }


def _bind_lighting_camera(app: "FastAPI", service: CameraService | None) -> None:
    # Both consumers may have been constructed after a missed boot open.
    for name in ("transit_lighting", "desk_exit_kitchen"):
        setter = getattr(getattr(app.state, name, None), "set_camera_service", None)
        if callable(setter):
            setter(service)


async def _replace_camera(
    app: "FastAPI", *, reason: str, enabled: bool, expected: "_WatchdogCheck | None" = None,
) -> dict:
    """Retire the previous subscriptions before closing or replacing the camera."""
    automation = app.state.automation
    presence = getattr(app.state, "presence", None)

    emotion = getattr(app.state, "emotion_service", None)
    if emotion is not None:
        attached = getattr(emotion, "_camera", None)
        await emotion.replace_camera(None)
    stale = getattr(app.state, "camera_service", None)
    # The lifecycle lock serializes owner commands, but heartbeat updates
    # and Sleep/Wake callbacks can run while the subscriber detaches.
    if expected is not None and not expected.matches(app):
        if (
            emotion is not None and stale is not None
            and getattr(app.state, "latitude_camera_configured", None) is not False
        ):
            # Keep the paused service wired for Wake. The subscriber applies
            # its current opt-ins under its own lock, including any revocation.
            if stale is attached:
                stale._emotion_rebind_task = asyncio.current_task()
            try:
                await emotion.replace_camera(stale)
            finally:
                if stale is attached:
                    stale._emotion_rebind_task = None
        return {"status": "error", "code": "camera_pending", "detail": "Camera state changed"}
    if stale is not None:
        logger.info(
            "Releasing previous camera service before respawn (reason=%s, "
            "stale_enabled=%s)",
            reason, getattr(stale, "enabled", None),
        )
        # Drop the dead instance's mode-change subscription BEFORE
        # closing. Otherwise the appended callback list keeps growing
        # one entry per respawn, and dead-instance callbacks can race a
        # new instance for the V4L2 handle on the next mode flip
        # (sleeping→working would call _open_capture on the closed
        # service, reopening a handle nothing tracks).
        automation.deregister_on_mode_change(stale.on_mode_change)
        try:
            closed = await stale.close()
        except Exception:
            logger.exception("Previous camera shutdown unconfirmed")
            return _shutdown_unconfirmed()
        if presence is not None:
            presence.invalidate_source("latitude")
            automation.notify_presence_source_invalidated("latitude")
        app.state.camera_service = None
        automation.set_camera_service(None)
        _bind_lighting_camera(app, None)
        if closed is False:
            return _shutdown_unconfirmed()

    if not enabled:
        if not _capture_work_for(automation).confirmed:
            return _shutdown_unconfirmed()
        return {"status": "ok", "detail": "Camera disabled"}

    ws_manager = app.state.ws_manager
    ml_logger = getattr(app.state, "ml_logger", None)
    heartbeats = getattr(app.state, "heartbeats", None)
    source_trust = getattr(app.state, "source_trust", None)

    camera = CameraService(ws_manager, automation, ml_logger)
    if heartbeats is not None:
        camera.set_heartbeat_registry(heartbeats)
    if source_trust is not None:
        camera.set_source_trust_registry(source_trust)

    registered = False
    try:
        await camera.start()
        if camera.enabled:
            # start() just removed its temporary Sleep listener. Restore
            # coverage before waiting on the emotion preferences lock.
            automation.register_on_mode_change(camera.on_mode_change)
            registered = True
            automation.set_camera_service(camera)
            if emotion is not None:
                await emotion.replace_camera(camera)
    except (Exception, asyncio.CancelledError) as exc:
        if registered:
            automation.deregister_on_mode_change(camera.on_mode_change)
            automation.set_camera_service(None)
        # Never hold the capture open while waiting to detach a subscriber.
        try:
            closed = await camera.close()
        finally:
            if registered and emotion is not None:
                await emotion.replace_camera(None)
        if closed is False and not isinstance(exc, asyncio.CancelledError):
            return _shutdown_unconfirmed()
        raise

    if not camera.enabled:
        try:
            if await camera.close() is False:
                return _shutdown_unconfirmed()
        except Exception:
            logger.exception("Cleanup close() raised after failed start — continuing")
            return _shutdown_unconfirmed()
        cause = getattr(camera, "_startup_reason", None)
        if getattr(automation, "current_mode", None) == "sleeping" or cause == "camera_paused":
            return {"status": "error", "code": "camera_paused", "detail": "Camera paused for Sleep"}
        if cause == "camera_pending":
            return _shutdown_unconfirmed() if reason == "api_toggle" else {
                "status": "error", "code": cause, "detail": "Capture work pending",
            }
        if reason == "startup" and cause == "camera_model_unavailable":
            return {"status": "error", "code": cause, "detail": "Detection model unavailable"}
        if cause == "camera_dependency_unavailable":
            return {
                "status": "error", "code": "camera_dependency_unavailable",
                "detail": "Required camera software is unavailable",
            }
        return {
            "status": "error", "code": "camera_unavailable",
            "detail": "Camera unavailable (may be in use or missing)",
        }

    app.state.camera_service = camera
    _bind_lighting_camera(app, camera)
    # Re-wire the rest of the subscriber set so a respawn restores all
    # context (zone enrichment on activity_events rows, presence-aware
    # ambient volume policy) — not just the mode-change dispatch.
    for attr in ("event_logger", "ambient_sound", "celebration_orchestrator"):
        subscriber = getattr(app.state, attr, None)
        if subscriber is not None and hasattr(subscriber, "set_camera_service"):
            subscriber.set_camera_service(camera)
    if presence is not None:
        camera.register_observation_callback(presence.on_observation)
        camera.register_observation_invalidation_callback(
            presence.invalidate_source
        )
        camera.register_observation_invalidation_callback(
            automation.notify_presence_source_invalidated
        )
    away_manager = getattr(app.state, "away_manager", None)
    if away_manager is not None:
        camera.register_occupancy_observation_callback(
            away_manager.handle_presence_observation
        )
    # Stamp the poll task on the service so close() / next respawn can
    # cancel + await it. Without this, a respawn races the old task.
    camera._poll_task = asyncio.create_task(camera.poll_loop())
    logger.info("Camera service started (reason=%s)", reason)
    return {"status": "ok", "detail": "Camera enabled", **camera.get_status()}


def _camera_heartbeat_age(heartbeats: Any) -> Optional[float]:
    """Return the age (seconds) of the ``camera`` heartbeat, or ``None``
    if it's not registered. ``heartbeats`` is a ``HeartbeatRegistry``
    (annotated as ``Any`` to avoid a hard import dependency here)."""
    if heartbeats is None:
        return None
    snapshot = heartbeats.snapshot()
    for row in snapshot:
        if row["name"] == "camera":
            return float(row["age_seconds"])
    return None


class _WatchdogCheck:
    """A decision belongs to one service, capture and owner preference."""

    def __init__(self, app: "FastAPI"):
        state = app.state
        self.token = getattr(state, "camera_preference_token", None)
        service = self.service = getattr(state, "camera_service", None)
        self.revision = getattr(service, "_capture_revision", None)
        work = _capture_work_for(state.automation)
        self.pending = frozenset(worker for worker in work.pending if not worker.done())
        self.reason = None
        self.detail = ""
        if _camera_recovery_paused(app) or getattr(service, "_paused", False) is True:
            return
        if service is None:
            self.reason = "watchdog_no_service"
            self.detail = "camera_enabled is true but no service instance is live"
        elif self.pending and getattr(service, "_cap", None) is None:
            # A missing handle can stall even before its first heartbeat.
            self.reason = "watchdog_pending_capture"
        elif not service.enabled:
            self.reason = "watchdog_dead_service"
            self.detail = "service instance present but _enabled=False"
        else:
            age = _camera_heartbeat_age(getattr(state, "heartbeats", None))
            if age is not None and age > CAMERA_WATCHDOG_STALE_SECONDS:
                self.reason = "watchdog_stale_heartbeat"
                self.detail = f"camera heartbeat stale ({age:.0f}s)"

    def matches(self, app: "FastAPI") -> bool:
        current = _WatchdogCheck(app)
        return (
            self.reason is not None and self.reason == current.reason
            and self.service is current.service and self.revision == current.revision
            and self.token is current.token and self.pending == current.pending
        )

    def may_restart(self, app: "FastAPI") -> bool:
        return not _camera_lifecycle.locked() and self.matches(app)


async def _escalate_camera_wedge_restart(app: "FastAPI", detail: str) -> bool:
    """Last-resort recovery: exit so systemd (Restart=always) brings the
    unit back on a clean ``/dev/video0`` fd.

    When an orphaned cv2/V4L2 worker thread parks holding the device, the
    fd is leaked *inside this process* — ``spawn_camera_service``'s
    ``release()`` from another thread can't reclaim it, so in-process
    respawn fails forever (the 2026-05-20 + 2026-05-27 incidents). Only a
    fresh process frees it. Rate-limited via the ``camera_wedge_last_restart``
    app_setting so a hardware-level wedge — where a fresh process would
    immediately re-wedge — can't become a boot loop.

    Returns ``False`` (logs, does nothing else) when inside the cooldown
    window. Otherwise it signals shutdown and does not meaningfully return —
    the process is going down.
    """
    from backend.api.routes.routines import load_setting, save_setting

    check = _WatchdogCheck(app)
    if not check.may_restart(app):
        return False
    now = datetime.now(timezone.utc)
    try:
        stamp = await load_setting("camera_wedge_last_restart")
        last_iso = (stamp or {}).get("at")
        if last_iso:
            elapsed = (now - datetime.fromisoformat(last_iso)).total_seconds()
            if elapsed < CAMERA_WEDGE_RESTART_COOLDOWN_SECONDS:
                logger.error(
                    "Camera wedge persists (%s) but a process-restart escalation "
                    "fired %.0fs ago (<%.0fs cooldown) — NOT restarting. Likely a "
                    "hardware-level V4L2 wedge needing manual intervention.",
                    detail, elapsed, CAMERA_WEDGE_RESTART_COOLDOWN_SECONDS,
                )
                return False
    except Exception:
        logger.exception("Camera wedge cooldown check failed — proceeding with restart")

    if not check.may_restart(app):
        return False

    logger.critical(
        "Camera wedge unrecoverable in-process after %d checks (%s) — restarting "
        "the service so systemd reclaims /dev/video0",
        CAMERA_WEDGE_RESTART_THRESHOLD, detail,
    )
    ws_manager = getattr(app.state, "ws_manager", None)
    if ws_manager is not None:
        try:
            await ws_manager.broadcast(
                "notification",
                {
                    "kind": "system",
                    "title": "Camera wedged — restarting service",
                    "subtitle": "V4L2 handle stuck; recovering via process restart",
                    "source": "camera_watchdog",
                },
            )
        except Exception:
            logger.exception("Camera wedge: restart notification broadcast failed")

    if not check.may_restart(app):
        return False

    # Let the WS frame + logs flush before we go down.
    await asyncio.sleep(1.0)
    if not check.may_restart(app):
        return False

    try:
        await save_setting(
            "camera_wedge_last_restart", {"at": now.isoformat(), "detail": detail}
        )
    except Exception:
        logger.exception("Failed to persist camera wedge restart stamp — continuing")

    if not check.may_restart(app):
        return False

    # SIGTERM lets the lifespan shutdown run cleanly; systemd Restart=always
    # brings the unit back. os._exit is the hard backstop only if the signal
    # itself can't be delivered — a fresh process is the whole point.
    try:
        os.kill(os.getpid(), signal.SIGTERM)
    except Exception:
        logger.exception("SIGTERM self-signal failed — hard-exiting")
        os._exit(1)
    return True


async def camera_watchdog_loop(app: "FastAPI") -> None:
    """Background supervisor — respawn the camera service when it goes
    silent.

    While a driver call owns a missing capture, hold all respawns. The
    same pending work across full watchdog intervals can reach the restart
    threshold even before the first heartbeat. Otherwise, respawn for:

    1. ``camera_enabled=True`` in app_settings but ``app.state.camera_service``
       is ``None`` (boot start failed; route start failed; user
       re-enabled but the in-flight start hit an error).
    2. The service exists but its ``_enabled`` flag is False (poll_loop
       crashed without close() running — shouldn't happen with the
       current top-level except guard, but defense in depth).
    3. The service is enabled but the heartbeat is stale beyond
       ``CAMERA_WATCHDOG_STALE_SECONDS`` (the documented failure mode:
       V4L2 wedged after suspend/resume). Only current, processed frames
       renew the heartbeat, including valid unknown observations.

    Skips the ``_paused`` case (sleeping mode legitimately deregisters
    the heartbeat) and the camera-disabled case (no work to do).

    Emits a ``notification`` WebSocket event on each respawn so the
    desktop toast surface logs the recovery — gives the user a paper
    trail without needing to read journalctl.

    The spawn is bounded by ``CAMERA_SPAWN_WATCHDOG_SECONDS`` so a hung
    start() can't silence the supervisor. After
    ``CAMERA_WEDGE_RESTART_THRESHOLD`` consecutive failed respawns the loop
    escalates to a process restart (``_escalate_camera_wedge_restart``) —
    the only way to reclaim an orphaned, intra-process ``/dev/video0`` fd.
    """
    from backend.api.routes.routines import load_setting

    logger.info(
        "Camera watchdog started (interval=%.0fs, stale_threshold=%.0fs)",
        CAMERA_WATCHDOG_INTERVAL_SECONDS, CAMERA_WATCHDOG_STALE_SECONDS,
    )

    # Consecutive respawns that failed to bring the lane back. In-process
    # respawn can't reclaim an orphaned V4L2 fd, so after
    # CAMERA_WEDGE_RESTART_THRESHOLD failures we escalate to a process restart.
    consecutive_respawn_failures = 0
    last_failure = None
    pending_checks = 0
    last_pending = None
    early = (
        getattr(app.state, "latitude_camera_startup_reason", None) in ("camera_unavailable", "camera_pending")
        and getattr(app.state, "camera_service", None) is None
        and not _camera_recovery_paused(app)
    )

    while True:
        try:
            first_check, early = early, False
            await asyncio.sleep(
                min(CAMERA_BOOT_RECHECK_SECONDS, CAMERA_WATCHDOG_INTERVAL_SECONDS)
                if first_check else CAMERA_WATCHDOG_INTERVAL_SECONDS
            )
            setting = await load_setting("camera_enabled")
            check = _WatchdogCheck(app)
            reason, detail = check.reason, check.detail
            if (
                not setting or not setting.get("enabled", False) or reason is None
                or (first_check and check.service is not None)
            ):
                consecutive_respawn_failures = pending_checks = 0
                last_pending = last_failure = None
                continue

            # Never open over a running driver call. Only a worker still
            # outstanding across full watchdog intervals can prove a wedge.
            if check.pending:
                consecutive_respawn_failures = 0
                last_failure = None
                if _camera_lifecycle.locked():
                    last_pending = None
                    pending_checks = 0
                    continue
                if first_check or last_pending is None or not last_pending.matches(app):
                    pending_checks = 0
                else:
                    pending_checks += 1
                last_pending = check
                if pending_checks >= CAMERA_WEDGE_RESTART_THRESHOLD:
                    pending_checks = 0
                    await _escalate_camera_wedge_restart(
                        app, f"driver work still pending after {CAMERA_WEDGE_RESTART_THRESHOLD} "
                        f"watchdog intervals ({reason})",
                    )
                continue
            last_pending = None
            pending_checks = 0
            if last_failure is not None and not last_failure.matches(app):
                consecutive_respawn_failures = 0
                last_failure = None

            logger.info("Camera watchdog checking recovery (%s)", reason)

            # Bound the spawn: a hung start() (V4L2 open parked) must not be
            # able to silence the supervisor — that's exactly how the watchdog
            # went dark for ~4h on 2026-05-27. Both a timeout and any spawn
            # exception count as failed respawns so they feed the escalation
            # (otherwise a spawn that raises would bypass the counter and a
            # persistent wedge could never reach the process-restart threshold).
            try:
                # Missing-service recovery already requires no owner under
                # the lock. Replacing a service requires the exact observation.
                attempt = (
                    spawn_camera_service(app, reason=reason)
                    if check.service is None else
                    spawn_camera_service(app, reason=reason, expected=check)
                )
                result = await asyncio.wait_for(attempt, timeout=CAMERA_SPAWN_WATCHDOG_SECONDS)
            except asyncio.TimeoutError:
                result = {"status": "error", "detail": "spawn exceeded watchdog timeout"}
                logger.warning(
                    "Camera watchdog: spawn exceeded %.0fs — counting as failed respawn",
                    CAMERA_SPAWN_WATCHDOG_SECONDS,
                )
            except Exception:
                result = {"status": "error", "code": "camera_start_failed"}
                logger.warning("Camera watchdog: spawn raised — counting as failed respawn")

            # A failed replacement may have retired the old instance. Track
            # the resulting fault, never a newer owner or an intentional hold.
            after = _WatchdogCheck(app)
            respawn_ok = result.get("status") == "ok"
            if (
                _camera_lifecycle.locked() or _camera_recovery_paused(app)
                or after.token is not check.token
                or result.get("code") in ("camera_paused", "camera_pending")
                or (not respawn_ok and (
                    after.reason is None or (after.service is not None and after.service is not check.service)
                ))
            ):
                consecutive_respawn_failures = 0
                last_failure = None
                continue
            if respawn_ok:
                consecutive_respawn_failures = 0
                last_failure = None
            else:
                consecutive_respawn_failures += 1
                last_failure = after

            ws_manager = getattr(app.state, "ws_manager", None)
            if ws_manager is not None:
                try:
                    await ws_manager.broadcast(
                        "notification",
                        {
                            "kind": "system",
                            "title": "Camera recovered"
                                if respawn_ok
                                else "Camera recovery failed",
                            "subtitle": detail,
                            "source": "camera_watchdog",
                        },
                    )
                except Exception:
                    logger.exception(
                        "Camera watchdog: failed to broadcast notification"
                    )

            # In-process respawn cannot reclaim an orphaned /dev/video0 fd.
            # After repeated failures, escalate to a process restart (systemd
            # reclaims the device on a clean boot).
            if consecutive_respawn_failures >= CAMERA_WEDGE_RESTART_THRESHOLD:
                escalation_detail = (
                    f"{consecutive_respawn_failures} consecutive failed respawns; "
                    f"last reason={reason} ({detail})"
                )
                # Reset regardless of outcome: on a successful escalation the
                # process is going down; on a cooldown-blocked one we re-arm the
                # in-process attempts rather than re-logging the block every tick.
                consecutive_respawn_failures = 0
                if after.may_restart(app):
                    await _escalate_camera_wedge_restart(app, escalation_detail)

        except asyncio.CancelledError:
            logger.info("Camera watchdog stopped")
            raise
        except Exception:
            logger.exception("Camera watchdog iteration failed — continuing")
            # Brief back-off after an exception so we don't tight-loop on
            # a persistent error. Still much faster than the normal
            # interval so we recover quickly once the underlying issue
            # clears.
            await asyncio.sleep(30.0)
