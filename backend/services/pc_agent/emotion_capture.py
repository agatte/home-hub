"""
Emotion Capture + Desktop Presence — desktop pc_agent that POSTs
FaceLandmarker blendshapes (mood) AND tagged presence observations.

Counterpart to the Latitude's camera_service. Each tick runs MediaPipe
FaceLandmarker once; depending on which toggles are enabled the agent:
  - POSTs blendshapes to /api/personality/blendshape (emotion gate)
  - POSTs a PresenceReading to /api/camera/observation (presence gate)

The two toggles are independent because the privacy implications differ
(emotion infers mood from your face; presence just says "the desk is
occupied"). Either, neither, or both can be on.

Privacy contract (mirrors camera_service.py):
    - Raw frames are numpy arrays in memory only, dereferenced each cycle.
    - Frames never touch disk, network, logs, or any API response.
    - Only derived values cross the LAN: 52-float blendshape dict +
      face confidence (emotion path); face_present bool + face_confidence
      + timestamp (presence path).
    - Opt-in via desktop_emotion_enabled / desktop_presence_enabled
      app_settings (both default false). The agent polls them every 30s
      so toggles take effect without a supervisor restart.
    - Supervisor capture also requires fresh awake confirmation. Sleep
      revokes it through the monitor's existing mode feed and independently
      through /api/automation/camera-sleep. Missing confirmation blocks capture.
    - Webcam LED activates when capturing (hardware-enforced).

Usage (normally launched by supervisor.py, not directly):
    python -m backend.services.pc_agent.emotion_capture --server http://192.168.86.210:8000
"""
import argparse
import logging
import math
import signal
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Callable, Optional

import httpx

from backend.services.pc_agent.camera_sleep import CameraHandle, CameraPaused, SleepGate
from backend.services.pc_agent.watchdog import stage

# Cadences. 2s capture stride matches the EmotionService EMA's expected
# input rate; 30s settings-poll keeps the enable flag responsive without
# hammering the backend.
CAPTURE_INTERVAL = 2.0
SETTINGS_POLL_INTERVAL = 30.0
# Retry once on the next tick, then back off through repeated open/read faults.
CAMERA_RETRY_DELAYS_S = (0.0, 4.0, 8.0, 16.0, 30.0)

# FaceLandmarker exposes landmarks/blendshapes only after its internal
# face-detection gates pass, but it does not expose that detector's score.
# Desktop face presence therefore uses the returned face landmarks directly;
# do not treat expression blendshape intensity as detection confidence.

# A FaceLandmarker can keep returning successful-but-empty inference results
# after a desktop capture lifecycle disruption.  Treat only a bounded streak
# of completed, unusable results as semantic-health evidence: ordinary framing
# misses remain harmless, while a poisoned long-lived instance is recycled.
# At the two-second capture cadence this is roughly ten seconds of evidence.
FACE_SEMANTIC_DEAD_STREAK_LIMIT = 5
FACE_EXCEPTION_STREAK_LIMIT = 5
FACE_SEMANTIC_RECOVERY_COOLDOWN_S = 60.0

# FaceLandmarker model — fetched on first run into local data/models/.
# Same URL the Latitude uses; each host downloads its own ~3MB copy.
MODEL_DIR = Path("data/models")
FACE_LANDMARKER_MODEL_FILENAME = "face_landmarker.task"
FACE_LANDMARKER_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "face_landmarker/face_landmarker/float16/latest/"
    "face_landmarker.task"
)

# Full-range BlazeFace fallback for desk/profile geometry. FaceLandmarker is
# excellent for blendshapes but is intermittent as the primary detector at
# Anthony's monitor-facing distance/angle. This model is the same full-range
# detector used by Latitude for robust 2–3 m / three-quarter-profile coverage.
FACE_DETECTOR_MODEL_FILENAME = "blaze_face_full_range.tflite"
FACE_DETECTOR_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "face_detector/blaze_face_full_range/float16/latest/"
    "blaze_face_full_range.tflite"
)
DESKTOP_FACE_DETECTION_CONFIDENCE = 0.30
FACE_LANDMARKER_CROP_SCALE = 2.0

# Final small-face recovery. On the rebuilt Windows 11 Brio path, full-frame
# FaceLandmarker and BlazeFace can both miss a valid Desk face even though a
# tighter ROI lets FaceLandmarker recover the calibrated ~0.20-0.28 face width
# and blendshapes. OpenCV Haar is proposal-only; MediaPipe must validate the
# proposed crop before any face/presence authority is granted.
HAAR_FACE_CROP_SCALE = 4.0
HAAR_FACE_CROP_SIZE = 512
HAAR_FACE_MIN_SIZE_PX = 24
HAAR_FACE_MAX_CANDIDATES = 6

# Single-frame FaceLandmarker misses are common at the desktop's monitor-facing
# angle even when the next camera frame is valid. On an initial miss, sample at
# most two additional frames before escalating to detector/crop fallbacks.
FACE_MISS_BURST_RETRIES = 2
FACE_MISS_BURST_DELAY_S = 0.05

# Presence-only human segmentation fallback. Unlike face/pose, Selfie
# Segmenter remains reliable through the Brio's long profile/landmark dropout
# intervals. It may establish person presence only: never Desk/Bed, posture,
# or emotion. Whole-frame mask fraction is NOT authority: the empty chair can
# score 0.23-0.28. Instead require a person-shaped mask to reach the upper half
# and occupy the central upper 3/4 of the frame. Live 2026-09-21 validation:
# seated upper>=0.0458 / center>=0.3041 in the paired truth-table run, while
# stable empty-chair frames had upper=0 / center<=0.0837; a separate 140-frame
# seated stress run had 120 dual face+pose misses and passed this shape gate
# 120/120, including a 66-frame consecutive outage. Presence requires 3
# qualifying masks; demotion requires 5 negatives so the leave transition and
# isolated segmentation glitches cannot flap physical presence.
PERSON_SEGMENTER_MODEL_FILENAME = "selfie_segmenter.tflite"
PERSON_SEGMENTER_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "image_segmenter/selfie_segmenter/float16/latest/"
    "selfie_segmenter.tflite"
)
PERSON_SEGMENTER_PIXEL_CONFIDENCE = 0.50
PERSON_SEGMENTER_MIN_UPPER_FRACTION = 0.015
PERSON_SEGMENTER_MIN_CENTER_FRACTION = 0.15
PERSON_SEGMENTER_PRESENT_DWELL_FRAMES = 3
PERSON_SEGMENTER_ABSENT_DWELL_FRAMES = 5

# PoseLandmarker (lite ~5MB) — same model + URL the Latitude uses, each
# host downloads its own copy. Required for frontal-posture (upright vs
# slouched) classification. Lite variant emits 2D normalized landmarks +
# visibility — the world (3D) variant isn't needed for the head-drop ratio.
POSE_LANDMARKER_MODEL_FILENAME = "pose_landmarker_lite.task"
POSE_LANDMARKER_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "pose_landmarker/pose_landmarker_lite/float16/latest/"
    "pose_landmarker_lite.task"
)

# BlazePose landmark indices (canonical, see MediaPipe pose_landmarker docs).
POSE_NOSE = 0
POSE_LEFT_SHOULDER = 11
POSE_RIGHT_SHOULDER = 12
POSE_LEFT_HIP = 23
POSE_RIGHT_HIP = 24

# Posture classification — normalized head-drop ratio between shoulder
# midpoint and hip midpoint. Distance-invariant because torso height
# normalizes how close the user sits. Dead-band 0.46..0.54 protects
# against single-frame jitter near the boundary; classifier keeps the
# prior commit when the reading falls in the dead-band.
POSTURE_UPRIGHT = "upright"
POSTURE_SLOUCHED = "slouched"
POSTURE_UPRIGHT_MAX = 0.46  # ratio ≤ this → upright
POSTURE_SLOUCHED_MIN = 0.54  # ratio ≥ this → slouched
POSTURE_THRESHOLD_CENTER = 0.50  # for confidence calc
# Visibility floor for the five landmarks the classifier needs. Loosened
# from the Latitude's 0.8 because the desktop's frontal close-range view
# is high-confidence; 0.6 keeps real readings + rejects extrapolated ones.
POSE_MIN_VISIBILITY = 0.6
# Frame-streak hysteresis — candidate must hold for this many consecutive
# ticks before transitioning. At the 2s capture cadence this is ~6s,
# tight enough that real slouching-onset is caught in <10s and noisy
# enough single ticks don't flip the merged signal.
POSTURE_HYSTERESIS_FRAMES = 3

# Fallback classifier — used when the hip-based head-drop ratio can't be
# computed (hips occluded by desk / below frame). Computes a shoulder-
# anchored ratio: how far above the shoulder line the nose sits,
# normalized by shoulder width. Distance-invariant because shoulder width
# scales with user-camera distance the same way nose-to-shoulder Y does.
#
# Sign flipped vs head_drop: HIGH ratio = head well above shoulders =
# upright; LOW ratio = head dropped toward shoulder line = slouched.
#
# Calibrated 2026-05-18 against Anthony's desk geometry. A 25-frame
# diag pass over ~13 minutes showed natural posture clustering at
# ratio 0.30–0.47 (median 0.385), with a single deliberate-upright
# moment hitting 0.55. The wide dead-band [0.30, 0.50] means the
# natural posture sits in "no commit" territory — the classifier only
# fires upright when Anthony sits up tall and only fires slouched when
# he visibly slumps. Outliers (pose detector single-frame glitches
# producing ratios < 0.05) get muted by the 3-frame streak hysteresis.
HEAD_ABOVE_SHOULDER_UPRIGHT_MIN = 0.50  # ratio ≥ this → upright
HEAD_ABOVE_SHOULDER_SLOUCHED_MAX = 0.30  # ratio ≤ this → slouched
HEAD_ABOVE_SHOULDER_THRESHOLD_CENTER = 0.40  # for confidence calc

# Desktop bedroom-zone geometry. Calibrated from preserved 2026-05-21
# truth-table frames: desk shoulder span=0.471 at center_x=0.487; bed
# shoulder span=0.068 at center_x=0.132. Scale and frame location must both
# agree before pose-only evidence can localize the user to Bed.
DESKTOP_BED_MAX_SHOULDER_SPAN = 0.18
DESKTOP_BED_MAX_CENTER_X = 0.30
DESKTOP_BED_MIN_VISIBLE_LANDMARKS = 10
# Preserved labelled Desk captures produce normalized face-mesh widths
# 0.202-0.275. A smaller accepted face is not close enough to qualify as
# Desk; Bed/unknown localization remains pose-owned.
DESKTOP_DESK_MIN_FACE_WIDTH = 0.18
# 2026-09-07 preserved-frame replay: lowering the PoseLandmarker detection
# and presence floors from 0.5 to 0.4 strengthened the labelled Bed frame
# from 15 to 23 visible landmarks, while labelled Desk remained non-Bed and
# the Kitchen negative remained NO_POSE. Tracking stays at the default 0.5.
DESKTOP_POSE_DETECTION_CONFIDENCE = 0.40
DESKTOP_POSE_PRESENCE_CONFIDENCE = 0.40
DESKTOP_ZONE_HYSTERESIS_FRAMES = 3

HTTP_TIMEOUT_S = 5.0

# Bedroom-lux calibration + sampling (D4). DirectShow exposure conventions
# mirror CameraService: 0.75 = auto, 0.25 = manual.
EXPOSURE_AUTO = 0.75
EXPOSURE_MANUAL = 0.25
LUX_CALIBRATION_TARGET = 100.0   # gray.mean() we aim for at comfortable-bright
# Acceptable steady-state mean band to stop the search in (mirrors
# camera_service._calibrate_exposure_sync). Outside [60,180] the room is
# too dark / too bright to anchor a useful baseline.
LUX_ACCEPT_LO = 60.0
LUX_ACCEPT_HI = 180.0
LUX_EXPOSURE_MIN = -12.0
LUX_EXPOSURE_MAX = 0.0

# Part A periodic sampling. ~25s keeps the backend bedroom_lux channel under
# its 30s staleness gate while bounding how often the brief flip-to-fixed-
# exposure interrupts face capture. A sample skips ONE presence tick.
LUX_SAMPLE_INTERVAL_S = 25.0
LUX_SAMPLE_SETTLE_S = 0.4   # AGC settle after switching to the fixed exposure
LUX_SAMPLE_FRAMES = 3       # frames averaged for one lux reading
LUX_AUTO_RECOVERY_SETTLE_S = 0.4
LUX_AUTO_RECOVERY_FRAMES = 3
LUX_AUTO_RECOVERY_REFERENCE_MIN = 8.0
LUX_AUTO_RECOVERY_BLACK_FLOOR = 5.0
LUX_AUTO_RECOVERY_MIN_RATIO = 0.20
# After a confirmed restore collapse forces a Brio reopen, the new handle
# must prove auto exposure has recovered before it can publish presence.
LUX_REOPEN_RECOVERY_READY_FRAMES = 2
LUX_REOPEN_RECOVERY_MIN_RATIO = 0.40
LUX_REOPEN_RECOVERY_FLOOR = 8.0
LUX_REOPEN_RECOVERY_MAX_WAIT_S = 6.0
LUX_REOPEN_MAX_RECYCLES = 1


# ---------------------------------------------------------------------------
# Pure classifier helpers (testable without MediaPipe installed)
# ---------------------------------------------------------------------------


def _pose_visible_landmark_count(
    pose_landmarks: Any,
    min_visibility: float = POSE_MIN_VISIBILITY,
) -> int:
    """Count landmarks whose visibility is good enough for geometry use."""
    if not pose_landmarks:
        return 0
    return sum(
        1 for landmark in pose_landmarks
        if float(getattr(landmark, "visibility", 0.0)) >= min_visibility
    )


def _face_mesh_width(face_landmarks: Any) -> Optional[float]:
    """Return normalized face-mesh width, or ``None`` when unavailable."""
    if not face_landmarks:
        return None
    xs = [float(getattr(landmark, "x", 0.0)) for landmark in face_landmarks]
    if not xs:
        return None
    width = max(xs) - min(xs)
    return width if width > 0.0 else None


def _classify_desktop_zone(
    face_present: bool,
    pose_landmarks: Any,
    *,
    face_width: Optional[float] = None,
) -> Optional[str]:
    """Return ``desk`` / ``bed`` only when bedroom geometry is trustworthy."""
    if (
        face_present
        and face_width is not None
        and face_width >= DESKTOP_DESK_MIN_FACE_WIDTH
    ):
        return "desk"
    if not pose_landmarks:
        return None
    try:
        left = pose_landmarks[POSE_LEFT_SHOULDER]
        right = pose_landmarks[POSE_RIGHT_SHOULDER]
    except (IndexError, TypeError):
        return None
    if (
        float(getattr(left, "visibility", 0.0)) < POSE_MIN_VISIBILITY
        or float(getattr(right, "visibility", 0.0)) < POSE_MIN_VISIBILITY
    ):
        return None
    if _pose_visible_landmark_count(pose_landmarks) < DESKTOP_BED_MIN_VISIBLE_LANDMARKS:
        return None
    span = abs(float(right.x) - float(left.x))
    center_x = (float(left.x) + float(right.x)) / 2.0
    if span <= DESKTOP_BED_MAX_SHOULDER_SPAN and center_x <= DESKTOP_BED_MAX_CENTER_X:
        return "bed"
    return None


def search_exposure(
    measure_fn,
    *,
    start: float = -6.0,
    lo: float = LUX_ACCEPT_LO,
    hi: float = LUX_ACCEPT_HI,
    exp_min: float = LUX_EXPOSURE_MIN,
    exp_max: float = LUX_EXPOSURE_MAX,
    max_iter: int = 6,
) -> tuple[float, float]:
    """Find a fixed exposure whose steady ``gray.mean()`` lands in ``[lo, hi]``.

    Pure + camera-agnostic: ``measure_fn(exposure) -> float`` returns the
    steady-state mean at that exposure (or a negative value on read failure).
    Starts at ``start`` and steps ±2 stops (each ≈ halve/double brightness)
    toward the band, clamped to ``[exp_min, exp_max]``. Returns
    ``(exposure, measured)`` — the last exposure tried and its mean. A
    negative ``measured`` signals a read failure; a measured outside
    ``[lo, hi]`` means the search exhausted ``max_iter`` without landing
    (room too dark/bright — caller should warn). Mirrors the binary-ish
    sweep in ``camera_service._calibrate_exposure_sync`` but full-frame.
    """
    exposure = start
    measured = -1.0
    for attempt in range(max_iter):
        measured = measure_fn(exposure)
        if measured < 0:
            return exposure, measured  # read failure — abort
        if lo <= measured <= hi or attempt + 1 == max_iter:
            break
        exposure += -2.0 if measured > hi else 2.0
        exposure = max(exp_min, min(exp_max, exposure))
    return exposure, measured


def _lux_auto_recovery_needs_reopen(
    before_mean: Optional[float], after_mean: Optional[float], restore_ok: bool,
) -> bool:
    """Recycle only when auto-exposure recovery is clearly broken."""
    if not restore_ok or after_mean is None:
        return True
    if before_mean is None or before_mean < LUX_AUTO_RECOVERY_REFERENCE_MIN:
        return False
    return (
        after_mean < LUX_AUTO_RECOVERY_BLACK_FLOOR
        and after_mean < before_mean * LUX_AUTO_RECOVERY_MIN_RATIO
    )


def _lux_reopen_recovery_ready(
    reference_mean: float, candidate_mean: Optional[float],
) -> bool:
    """Return True once a replacement Brio handle is bright enough to trust."""
    if candidate_mean is None:
        return False
    threshold = max(
        LUX_REOPEN_RECOVERY_FLOOR,
        reference_mean * LUX_REOPEN_RECOVERY_MIN_RATIO,
    )
    return candidate_mean >= threshold


def _compute_head_drop_ratio(
    pose_landmarks: Any,
    min_visibility: float = POSE_MIN_VISIBILITY,
) -> Optional[float]:
    """Return ``(shoulder_mid.y - nose.y) / (hip_mid.y - nose.y)``.

    Returns ``None`` when any of the five required landmarks (nose, both
    shoulders, both hips) has visibility below ``min_visibility``, or
    when the torso height collapses to ~0 (degenerate geometry from a
    misdetection). The ratio is distance-invariant because the
    denominator absorbs camera-distance scaling.

    ``pose_landmarks`` is the MediaPipe Tasks API ``pose_landmarks[0]``
    list — each element exposes ``.x``, ``.y``, ``.visibility`` in 0..1
    normalized image coordinates (Y=0 top, Y=1 bottom).
    """
    if pose_landmarks is None:
        return None
    try:
        nose = pose_landmarks[POSE_NOSE]
        ls = pose_landmarks[POSE_LEFT_SHOULDER]
        rs = pose_landmarks[POSE_RIGHT_SHOULDER]
        lh = pose_landmarks[POSE_LEFT_HIP]
        rh = pose_landmarks[POSE_RIGHT_HIP]
    except (IndexError, TypeError):
        return None

    for lm in (nose, ls, rs, lh, rh):
        if getattr(lm, "visibility", 0.0) < min_visibility:
            return None

    shoulder_mid_y = (ls.y + rs.y) / 2.0
    hip_mid_y = (lh.y + rh.y) / 2.0
    torso_height = hip_mid_y - nose.y
    # Degenerate geometry: hip above (or at) nose. Real anatomy can't
    # produce this; if the lite model emits it, the frame is unusable.
    if torso_height <= 1e-3:
        return None

    return (shoulder_mid_y - nose.y) / torso_height


def _classify_posture(
    head_drop: Optional[float],
    prior: Optional[str],
) -> tuple[Optional[str], Optional[float]]:
    """Map head-drop ratio to ``(posture, confidence)`` with a dead-band.

    - ``head_drop <= POSTURE_UPRIGHT_MAX`` → ``"upright"``
    - ``head_drop >= POSTURE_SLOUCHED_MIN`` → ``"slouched"``
    - Between the two → keep ``prior`` (dead-band against flicker)
    - ``head_drop is None`` → ``(None, None)``

    Confidence is ``min(1.0, abs(head_drop - 0.50) * 5.0)`` — low near
    the boundary, saturates to 1.0 for unambiguous readings.
    """
    if head_drop is None or not math.isfinite(head_drop):
        return None, None
    confidence = min(1.0, abs(head_drop - POSTURE_THRESHOLD_CENTER) * 5.0)
    if head_drop <= POSTURE_UPRIGHT_MAX:
        return POSTURE_UPRIGHT, confidence
    if head_drop >= POSTURE_SLOUCHED_MIN:
        return POSTURE_SLOUCHED, confidence
    # Dead-band — preserve prior commit if any, else stay None.
    return prior, confidence if prior is not None else None


def _compute_head_above_shoulders_ratio(
    pose_landmarks: Any,
    min_visibility: float = POSE_MIN_VISIBILITY,
) -> Optional[float]:
    """Fallback ratio for desktop setups where hips aren't visible.

    Computes ``(shoulder_mid_y - nose.y) / shoulder_width`` using only
    nose + both shoulders. The 2D shoulder distance (sqrt(dx² + dy²))
    normalizes for user-camera distance: closer to camera → larger
    shoulder_width AND larger nose-to-shoulder distance, so the ratio
    stays stable. Returns ``None`` if any of the three required landmarks
    is below ``min_visibility`` or shoulders are degenerate (coincident).

    Validated empirically (2026-05-18): the diag log captured
    ``vis(nose=1.00 ls=1.00 rs=1.00 lh=0.01 rh=0.01)`` on Anthony's
    desk — shoulders + nose are at ceiling confidence even when hips
    are entirely below frame, so this fallback is reliable.
    """
    if pose_landmarks is None:
        return None
    try:
        nose = pose_landmarks[POSE_NOSE]
        ls = pose_landmarks[POSE_LEFT_SHOULDER]
        rs = pose_landmarks[POSE_RIGHT_SHOULDER]
    except (IndexError, TypeError):
        return None
    for lm in (nose, ls, rs):
        if getattr(lm, "visibility", 0.0) < min_visibility:
            return None
    shoulder_dx = rs.x - ls.x
    shoulder_dy = rs.y - ls.y
    shoulder_width = (shoulder_dx * shoulder_dx + shoulder_dy * shoulder_dy) ** 0.5
    if shoulder_width <= 1e-3:
        return None
    shoulder_mid_y = (ls.y + rs.y) / 2.0
    return (shoulder_mid_y - nose.y) / shoulder_width


def _classify_posture_from_shoulders(
    ratio: Optional[float],
    prior: Optional[str],
) -> tuple[Optional[str], Optional[float]]:
    """Same shape as ``_classify_posture`` but for the shoulder-anchored ratio.

    Sign is flipped versus head_drop:
      - HIGH ratio (head well above shoulders) → upright
      - LOW ratio (head dropped toward shoulder line) → slouched
      - Between → preserve prior commit (dead-band against flicker)
    """
    if ratio is None or not math.isfinite(ratio):
        return None, None
    confidence = min(
        1.0, abs(ratio - HEAD_ABOVE_SHOULDER_THRESHOLD_CENTER) * 5.0,
    )
    if ratio >= HEAD_ABOVE_SHOULDER_UPRIGHT_MIN:
        return POSTURE_UPRIGHT, confidence
    if ratio <= HEAD_ABOVE_SHOULDER_SLOUCHED_MAX:
        return POSTURE_SLOUCHED, confidence
    return prior, confidence if prior is not None else None

# ---------------------------------------------------------------------------
# Logging — file + console (file captures errors even under pythonw.exe)
# ---------------------------------------------------------------------------

LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "emotion_capture.log"

logger = logging.getLogger("home_hub.emotion_capture")
logger.setLevel(logging.INFO)

_fmt = logging.Formatter("%(asctime)s | %(levelname)-8s | %(name)s | %(message)s")

_console = logging.StreamHandler()
_console.setFormatter(_fmt)
logger.addHandler(_console)

_file_handler = RotatingFileHandler(
    LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=2, encoding="utf-8",
)
_file_handler.setFormatter(_fmt)
logger.addHandler(_file_handler)


# ---------------------------------------------------------------------------
# FaceLandmarker bootstrap
# ---------------------------------------------------------------------------

_NATIVE_STAGE_LOG_INTERVAL_S = 30.0
_NATIVE_STAGE_SLOW_S = 5.0
_native_stage_last_begin: dict[str, float] = {}


@contextmanager
def _face_native_stage(stage: str):
    now = time.monotonic()
    last_begin = _native_stage_last_begin.get(stage)
    # Persistent setup failures can retry on every tick. Keep those breadcrumbs
    # at DEBUG between INFO samples, and always record a slow completion.
    level = logging.DEBUG
    if last_begin is None or now - last_begin >= _NATIVE_STAGE_LOG_INTERVAL_S:
        _native_stage_last_begin[stage] = now
        level = logging.INFO
    logger.log(level, "FaceLandmarker %s begin", stage)
    started = time.monotonic()
    outcome = "failed"
    try:
        yield
        outcome = "completed"
    finally:
        elapsed = time.monotonic() - started
        if elapsed >= _NATIVE_STAGE_SLOW_S:
            level = logging.INFO
        logger.log(level, "FaceLandmarker %s %s elapsed=%.3fs", stage, outcome, elapsed)


def _download_model(model_path: Path, url: str, label: str = "model") -> bool:
    """Fetch a MediaPipe .task file. Returns False on failure."""
    try:
        model_path.parent.mkdir(parents=True, exist_ok=True)
        logger.info("Downloading %s from %s ...", label, url)
        with httpx.Client(timeout=60.0, follow_redirects=True) as client:
            resp = client.get(url)
            resp.raise_for_status()
            model_path.write_bytes(resp.content)
        logger.info("%s saved (%d bytes)", label, len(resp.content))
        return True
    except Exception as exc:
        logger.error("Failed to download %s: %s", label, exc)
        return False


def _init_face_detector() -> Optional[Any]:
    """Lazy-create the full-range BlazeFace detector. Returns None on failure."""
    try:
        import mediapipe as mp
    except ImportError:
        logger.warning("mediapipe not installed — desktop face fallback disabled")
        return None

    model_path = MODEL_DIR / FACE_DETECTOR_MODEL_FILENAME
    if not model_path.exists():
        if not _download_model(
            model_path, FACE_DETECTOR_MODEL_URL, "full-range face detector model",
        ):
            return None

    try:
        BaseOptions = mp.tasks.BaseOptions
        FaceDetector = mp.tasks.vision.FaceDetector
        FaceDetectorOptions = mp.tasks.vision.FaceDetectorOptions
        options = FaceDetectorOptions(
            base_options=BaseOptions(model_asset_path=str(model_path)),
            min_detection_confidence=DESKTOP_FACE_DETECTION_CONFIDENCE,
        )
        detector = FaceDetector.create_from_options(options)
        logger.info("Full-range face detector initialized")
        return detector
    except Exception as exc:
        logger.warning("Full-range face detector init failed: %s", exc)
        return None


def _init_person_segmenter() -> Optional[Any]:
    """Lazy-create the lightweight human/background ImageSegmenter."""
    try:
        import mediapipe as mp
    except ImportError:
        logger.warning("mediapipe not installed — desktop person segmenter disabled")
        return None

    model_path = MODEL_DIR / PERSON_SEGMENTER_MODEL_FILENAME
    if not model_path.exists():
        if not _download_model(
            model_path, PERSON_SEGMENTER_MODEL_URL, "person segmentation model",
        ):
            return None

    try:
        BaseOptions = mp.tasks.BaseOptions
        ImageSegmenter = mp.tasks.vision.ImageSegmenter
        ImageSegmenterOptions = mp.tasks.vision.ImageSegmenterOptions
        options = ImageSegmenterOptions(
            base_options=BaseOptions(model_asset_path=str(model_path)),
            output_confidence_masks=True,
            output_category_mask=False,
        )
        segmenter = ImageSegmenter.create_from_options(options)
        logger.info("Person ImageSegmenter initialized")
        return segmenter
    except Exception as exc:
        logger.warning("Person ImageSegmenter init failed: %s", exc)
        return None


def _init_face_landmarker() -> Optional[Any]:
    """Lazy-create a FaceLandmarker instance. Returns None on failure."""
    try:
        with _face_native_stage("import"):
            import mediapipe as mp
    except ImportError:
        logger.warning(
            "mediapipe not installed on this host — emotion_capture disabled"
        )
        return None

    model_path = MODEL_DIR / FACE_LANDMARKER_MODEL_FILENAME
    if not model_path.exists():
        if not _download_model(
            model_path, FACE_LANDMARKER_MODEL_URL, "FaceLandmarker model",
        ):
            return None

    try:
        with _face_native_stage("create"):
            BaseOptions = mp.tasks.BaseOptions
            FaceLandmarker = mp.tasks.vision.FaceLandmarker
            FaceLandmarkerOptions = mp.tasks.vision.FaceLandmarkerOptions
            options = FaceLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(model_path)),
                num_faces=1,
                output_face_blendshapes=True,
                output_facial_transformation_matrixes=False,
            )
            landmarker = FaceLandmarker.create_from_options(options)
        logger.info("FaceLandmarker initialized")
        return landmarker
    except Exception:
        logger.warning("FaceLandmarker init failed")
        return None


def _init_pose_landmarker() -> Optional[Any]:
    """Lazy-create a PoseLandmarker (lite) instance. Returns None on failure.

    Mirrors ``_init_face_landmarker``. The model file lives in the same
    ``data/models/`` directory; first run downloads ~5MB. Failure modes
    (mediapipe missing, download error, init exception) leave the
    posture path disabled while presence keeps working.
    """
    try:
        import mediapipe as mp
    except ImportError:
        logger.warning(
            "mediapipe not installed — desktop posture disabled"
        )
        return None

    model_path = MODEL_DIR / POSE_LANDMARKER_MODEL_FILENAME
    if not model_path.exists():
        if not _download_model(
            model_path, POSE_LANDMARKER_MODEL_URL, "PoseLandmarker model",
        ):
            return None

    try:
        BaseOptions = mp.tasks.BaseOptions
        PoseLandmarker = mp.tasks.vision.PoseLandmarker
        PoseLandmarkerOptions = mp.tasks.vision.PoseLandmarkerOptions
        options = PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(model_path)),
            num_poses=1,
            min_pose_detection_confidence=DESKTOP_POSE_DETECTION_CONFIDENCE,
            min_pose_presence_confidence=DESKTOP_POSE_PRESENCE_CONFIDENCE,
            min_tracking_confidence=0.5,
        )
        landmarker = PoseLandmarker.create_from_options(options)
        logger.info("PoseLandmarker initialized (desktop posture enabled)")
        return landmarker
    except Exception as exc:
        logger.warning("PoseLandmarker init failed: %s", exc)
        return None


# ---------------------------------------------------------------------------
# Capture worker
# ---------------------------------------------------------------------------


class EmotionCapture:
    """Per-frame webcam → blendshape → POST pipeline."""

    def __init__(self, server_url: str) -> None:
        self._server_url = server_url.rstrip("/")
        self._blendshape_endpoint = f"{self._server_url}/api/personality/blendshape"
        self._observation_endpoint = f"{self._server_url}/api/camera/observation"
        self._settings_endpoint = f"{self._server_url}/api/personality/settings"
        self._mode_endpoint = f"{self._server_url}/api/automation/camera-sleep"
        # Bedroom-lux endpoints (D4). The agent POSTs lux samples (Part A),
        # POSTs calibration results, and polls the calibrate-pending flag.
        self._lux_endpoint = f"{self._server_url}/api/camera/desktop/lux"
        self._lux_calibration_endpoint = f"{self._server_url}/api/camera/desktop/lux/calibration"
        self._lux_calibrate_pending_endpoint = (
            f"{self._server_url}/api/camera/desktop/lux/calibrate/pending"
        )

        # Runtime toggles, refreshed by the settings-poll thread. Defaults
        # to False so we don't capture before the user has opted in via
        # the /personality page — the supervisor restart that picks up this
        # agent is the same operation that lets the user flip the toggle.
        # `emotion` and `presence` are independent (different privacy
        # implications). Capture runs iff either is True.
        self._emotion_enabled: bool = False
        self._presence_enabled: bool = False
        # Mirrors the Latitude camera_service "pause during sleeping" behavior
        # — when mode is sleeping we release the webcam regardless of toggles
        # so the user isn't broadcasting blendshapes / presence while in bed.
        # The supervisor uses a separate short-lived awake grant; no settings
        # response or delayed WebSocket wake can re-enable capture.
        self._privacy: Optional[SleepGate] = None
        self._tick_epoch: Optional[int] = None
        self._mode_is_sleeping: bool = False
        self._enabled_lock = threading.Lock()

        # Lazy-init handles
        self._cap = None
        self._landmarker = None
        self._face_detector = None
        self._face_detector_init_failed: bool = False
        self._haar_face_cascades = None
        self._haar_face_init_failed: bool = False
        self._haar_face_diag_logged: bool = False
        self._pose_landmarker = None
        self._person_segmenter = None
        self._person_segmenter_init_failed: bool = False
        self._segmenter_committed: Optional[bool] = None
        self._segmenter_candidate: Optional[bool] = None
        self._segmenter_candidate_streak: int = 0
        # A successful FaceLandmarker call that yields no usable confidence is
        # distinct from an exception: only the former contributes semantic
        # health evidence.  The cooldown prevents model churn during a real
        # no-face interval or an unrecoverable model/runtime fault.
        self._face_semantic_dead_streak: int = 0
        self._face_exception_streak = 0
        self._last_face_semantic_recovery_at: Optional[float] = None
        # Sticky flag — once pose init has failed in this process, don't
        # retry every 2s tick (the mediapipe import + path.exists check
        # is wasted work). Reset only when presence is toggled off-then-
        # on, which gives one more attempt per enable cycle.
        self._pose_init_failed: bool = False
        self._mp_image_cls = None  # cached mp.Image constructor

        # Posture frame-streak hysteresis. Candidate must hold for
        # POSTURE_HYSTERESIS_FRAMES consecutive ticks before
        # ``_posture_committed`` flips. Cheaper than wall-clock
        # hysteresis on the Latitude (no datetime arithmetic per tick).
        self._posture_committed: Optional[str] = None
        self._posture_candidate: Optional[str] = None
        self._posture_candidate_streak: int = 0
        self._posture_confidence: Optional[float] = None

        # Bedroom-zone hysteresis: close-face Desk is immediate; pose-only Bed
        # must hold for DESKTOP_ZONE_HYSTERESIS_FRAMES.
        self._zone_committed: Optional[str] = None
        self._zone_candidate: Optional[str] = None
        self._zone_candidate_streak: int = 0

        # Webcam-unavailable transition tracking. Mirrors the LoL
        # _note_lol_failure pattern in activity_detector.py — log a
        # single WARN on transition rather than flooding the log when
        # Zoom / Discord holds the device.
        self._last_unavailable_reason: Optional[str] = None
        self._camera_failures = 0
        self._camera_retry_after = 0.0

        # Bedroom-lux calibration (D4 Part B). The settings-poll thread sets
        # _calibrate_pending when the backend flags a calibration; the capture
        # thread (which owns _cap) runs it and clears the flag — so all webcam
        # access stays single-threaded. _lux_exposure is the calibrated fixed
        # exposure, loaded for the Part A sampler.
        self._calibrate_pending: bool = False
        self._lux_exposure: Optional[float] = None
        self._lux_revision = 0
        # Part A: monotonic timestamp of the last lux sample (None = never).
        self._last_lux_sample_at: Optional[float] = None
        # Set only after a confirmed lux auto-exposure collapse forces a
        # reopen. While set, replacement frames are dropped until auto
        # exposure recovers relative to the pre-sample brightness.
        self._lux_reopen_reference_mean: Optional[float] = None
        self._lux_reopen_started_at: Optional[float] = None
        self._lux_reopen_ready_streak: int = 0
        self._lux_reopen_recycle_count: int = 0
        self._lux_reopen_exhausted: bool = False

        self._client = httpx.Client(timeout=HTTP_TIMEOUT_S)

    # ── lifecycle ───────────────────────────────────────────────────

    def close(self) -> None:
        """Release the webcam handle + HTTP client. Idempotent."""
        self._release_cap()
        self._clear_lux_reopen_recovery()
        self._dispose_face_landmarker(reason="shutdown")
        if self._face_detector is not None:
            try:
                self._face_detector.close()
            except Exception:
                pass
            self._face_detector = None
        if self._pose_landmarker is not None:
            try:
                self._pose_landmarker.close()
            except Exception:
                pass
            self._pose_landmarker = None
        if self._person_segmenter is not None:
            try:
                self._person_segmenter.close()
            except Exception:
                pass
            self._person_segmenter = None
        try:
            self._client.close()
        except Exception:
            pass

    def _reset_posture_state(self) -> None:
        """Clear posture hysteresis state. Called when presence flips off.

        Also clears the sticky pose-init-failed flag so a disable / re-
        enable cycle gets one more attempt — useful if the user installs
        mediapipe or unblocks the model URL while the agent is running.
        """
        self._pose_init_failed = False
        self._person_segmenter_init_failed = False
        self._reset_detection_state()

    def _reset_detection_state(self) -> None:
        """Discard dwell evidence without retrying unavailable native models."""
        self._posture_committed = None
        self._posture_candidate = None
        self._posture_candidate_streak = 0
        self._posture_confidence = None
        self._zone_committed = None
        self._zone_candidate = None
        self._zone_candidate_streak = 0
        self._segmenter_committed = None
        self._segmenter_candidate = None
        self._segmenter_candidate_streak = 0

    # ── enable flags ────────────────────────────────────────────────

    def set_enabled(
        self,
        *,
        emotion: Optional[bool] = None,
        presence: Optional[bool] = None,
    ) -> None:
        """Update either toggle (or both). Logs only on transitions."""
        with self._enabled_lock:
            if emotion is not None and emotion != self._emotion_enabled:
                logger.info("desktop_emotion_enabled → %s", emotion)
                self._emotion_enabled = emotion
            if presence is not None and presence != self._presence_enabled:
                logger.info("desktop_presence_enabled → %s", presence)
                self._presence_enabled = presence
                if not presence:
                    # Clear hysteresis so the next enable starts cleanly
                    # — old posture commit shouldn't survive a disable
                    # cycle (user may have left/returned in between).
                    self._reset_posture_state()
            if not self._emotion_enabled and not self._presence_enabled:
                self._clear_camera_retry()

    def is_capture_needed(self) -> bool:
        """True if any consumer is enabled AND mode isn't sleeping."""
        if self._privacy is not None and self._privacy.current() is None:
            return False
        with self._enabled_lock:
            if self._mode_is_sleeping:
                return False
            return self._emotion_enabled or self._presence_enabled

    def set_mode_sleeping(self, sleeping: bool) -> None:
        """Update the sleeping-mode gate. Logs only on transitions."""
        with self._enabled_lock:
            if sleeping != self._mode_is_sleeping:
                logger.info("mode_is_sleeping → %s (gate)", sleeping)
                self._mode_is_sleeping = sleeping
                if sleeping:
                    self._segmenter_committed = None
                    self._segmenter_candidate = None
                    self._segmenter_candidate_streak = 0

    def is_emotion_enabled(self) -> bool:
        with self._enabled_lock:
            return self._emotion_enabled

    def is_presence_enabled(self) -> bool:
        with self._enabled_lock:
            return self._presence_enabled

    # ── webcam ──────────────────────────────────────────────────────

    def _ensure_cap(self) -> bool:
        """Open cv2.VideoCapture(0) if not already. Returns True on success."""
        if self._cap is not None:
            return True
        try:
            import cv2  # type: ignore
        except ImportError:
            self._note_webcam_unavailable("opencv_not_installed")
            return False
        try:
            # CAP_DSHOW (DirectShow) over the default MSMF backend: on the
            # Logitech Brio, MSMF intermittently hangs on open and stalls the
            # stream (the LED-cycling "can't see me" failure, 2026-06-01).
            # DSHOW opens reliably and is the only backend that controls
            # exposure on this cam — which the D4 lux work also needs.
            self._check_tick()
            if self._privacy is None:
                return False
            cap = CameraHandle(
                self._privacy, self._tick_epoch,
                lambda: cv2.VideoCapture(0, cv2.CAP_DSHOW),
            )
            self._cap = cap
            if not cap.isOpened():
                self._note_webcam_unavailable("open_failed")
                self._release_cap()
                return False
            # Force AUTO exposure on every open. The Brio retains exposure
            # state in firmware across handle opens; the D4 exposure spike
            # left it pinned manual-dark (EXPOSURE=-10), blacking out face
            # detection until reset. 0.75 = auto in DirectShow's convention.
            # Defensive: a stray manual state can never persist into presence
            # capture again. (D4 will flip to a fixed exposure only briefly
            # per lux sample, then restore auto here.)
            try:
                cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, EXPOSURE_AUTO)
            except Exception:
                pass
            self._check_tick()
            logger.info("Webcam opened (cv2.VideoCapture(0, CAP_DSHOW))")
            self._last_unavailable_reason = None
            return True
        except CameraPaused:
            self._release_cap()
            raise
        except Exception as exc:
            self._release_cap()
            self._note_webcam_unavailable(f"open_exception:{type(exc).__name__}")
            return False

    def _release_cap(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None

    def _clear_lux_reopen_recovery(self) -> None:
        self._lux_reopen_reference_mean = None
        self._lux_reopen_started_at = None
        self._lux_reopen_ready_streak = 0
        self._lux_reopen_recycle_count = 0
        self._lux_reopen_exhausted = False

    def _reopened_frame_ready(
        self, cv2: Any, frame: Any, now_monotonic: float,
    ) -> bool:
        """Trust only an actual inference frame after a lux-triggered reopen."""
        reference = self._lux_reopen_reference_mean
        if reference is None:
            return True
        if self._lux_reopen_started_at is None:
            self._lux_reopen_started_at = now_monotonic

        candidate = float(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).mean())
        if _lux_reopen_recovery_ready(reference, candidate):
            self._lux_reopen_ready_streak += 1
            if self._lux_reopen_ready_streak < LUX_REOPEN_RECOVERY_READY_FRAMES:
                return False
            logger.info(
                "Brio post-reopen auto exposure recovered (reference=%s current=%s)",
                reference, candidate,
            )
            self._last_lux_sample_at = now_monotonic
            self._clear_lux_reopen_recovery()
            return True

        self._lux_reopen_ready_streak = 0
        elapsed = now_monotonic - self._lux_reopen_started_at
        if elapsed >= LUX_REOPEN_RECOVERY_MAX_WAIT_S:
            if self._lux_reopen_recycle_count < LUX_REOPEN_MAX_RECYCLES:
                self._lux_reopen_recycle_count += 1
                logger.warning(
                    "Brio post-reopen auto exposure still dark after %.1fs "
                    "(reference=%s current=%s); recycling handle (%d/%d)",
                    elapsed, reference, candidate,
                    self._lux_reopen_recycle_count, LUX_REOPEN_MAX_RECYCLES,
                )
                self._release_cap()
                self._lux_reopen_started_at = None
                return False
            if not self._lux_reopen_exhausted:
                logger.warning(
                    "Brio post-reopen auto exposure still dark after retry budget; "
                    "keeping handle open and abstaining (reference=%s current=%s)",
                    reference, candidate,
                )
                self._lux_reopen_exhausted = True
        return False

    def _dispose_face_landmarker(self, *, reason: str) -> bool:
        """Close only FaceLandmarker state so the next active tick recreates it.

        Capture, pose, and HTTP/supervisor state deliberately remain intact.
        This is the recovery seam for a FaceLandmarker that stays responsive
        but becomes semantically stale across a capture lifecycle boundary.
        """
        landmarker = self._landmarker
        self._landmarker = None
        self._face_semantic_dead_streak = 0
        self._face_exception_streak = 0
        if landmarker is None:
            return False
        try:
            with _face_native_stage("close"):
                landmarker.close()
        except Exception:
            logger.debug("FaceLandmarker close failed (%s)", reason)
        logger.info("FaceLandmarker disposed (%s); will recreate lazily", reason)
        return True

    def _detect_full_range_face(
        self, mp_image: Any,
    ) -> tuple[bool, Optional[Any], float]:
        """Return detector-ready, best detection, score for the current frame."""
        if self._face_detector_init_failed:
            return False, None, 0.0
        if self._face_detector is None:
            self._face_detector = _init_face_detector()
            if self._face_detector is None:
                self._face_detector_init_failed = True
                return False, None, 0.0
        try:
            result = self._face_detector.detect(mp_image)
        except Exception:
            logger.debug("Full-range face detector failed", exc_info=True)
            return True, None, 0.0
        detections = getattr(result, "detections", None) or []
        if not detections:
            return True, None, 0.0

        def _score(detection: Any) -> float:
            categories = getattr(detection, "categories", None) or []
            return max(
                (float(getattr(cat, "score", 0.0)) for cat in categories),
                default=0.0,
            )

        best = max(detections, key=_score)
        return True, best, _score(best)

    def _landmark_detected_face_crop(
        self, *, frame: Any, detection: Any, cv2: Any,
    ) -> Optional[Any]:
        """Retry FaceLandmarker on a padded BlazeFace crop without persisting it."""
        box = getattr(detection, "bounding_box", None)
        if box is None:
            return None
        try:
            frame_h, frame_w = frame.shape[:2]
            box_w = float(box.width)
            box_h = float(box.height)
            cx = float(box.origin_x) + box_w / 2.0
            cy = float(box.origin_y) + box_h / 2.0
            side = max(box_w, box_h) * FACE_LANDMARKER_CROP_SCALE
            x1 = max(0, int(cx - side / 2.0))
            y1 = max(0, int(cy - side / 2.0))
            x2 = min(frame_w, int(cx + side / 2.0))
            y2 = min(frame_h, int(cy + side / 2.0))
            crop = frame[y1:y2, x1:x2]
            if getattr(crop, "size", 0) == 0:
                return None
            crop_rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
            crop_image = self._mp_image_cls(
                image_format=self._mp_image_format, data=crop_rgb
            )
            return self._landmarker.detect(crop_image)
        except Exception:
            logger.debug("FaceLandmarker crop retry failed", exc_info=True)
            return None

    def _landmark_haar_face_crop(
        self, *, frame: Any, cv2: Any,
    ) -> tuple[Optional[Any], Optional[float]]:
        """Recover a tiny full-frame face via proposal-only OpenCV Haar crops.

        Haar never grants presence authority. It only proposes candidate ROIs;
        the existing MediaPipe FaceLandmarker must return a real face from the
        crop before this helper succeeds. The returned width is mapped back
        into original-frame normalized coordinates so the existing Desk
        calibration remains authoritative.
        """
        if self._haar_face_init_failed:
            return None, None
        try:
            if self._haar_face_cascades is None:
                root = cv2.data.haarcascades
                frontal = cv2.CascadeClassifier(
                    root + "haarcascade_frontalface_default.xml"
                )
                profile = cv2.CascadeClassifier(
                    root + "haarcascade_profileface.xml"
                )
                if frontal.empty() and profile.empty():
                    self._haar_face_init_failed = True
                    return None, None
                self._haar_face_cascades = (frontal, profile)

            frontal, profile = self._haar_face_cascades
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            gray = cv2.equalizeHist(gray)
            candidates: list[tuple[int, int, int, int]] = []

            if not frontal.empty():
                candidates.extend(
                    tuple(map(int, box))
                    for box in frontal.detectMultiScale(
                        gray,
                        scaleFactor=1.05,
                        minNeighbors=3,
                        minSize=(HAAR_FACE_MIN_SIZE_PX, HAAR_FACE_MIN_SIZE_PX),
                    )
                )

            if not profile.empty():
                candidates.extend(
                    tuple(map(int, box))
                    for box in profile.detectMultiScale(
                        gray,
                        scaleFactor=1.05,
                        minNeighbors=3,
                        minSize=(HAAR_FACE_MIN_SIZE_PX, HAAR_FACE_MIN_SIZE_PX),
                    )
                )
                mirrored = cv2.flip(gray, 1)
                frame_w = int(frame.shape[1])
                for box in profile.detectMultiScale(
                    mirrored,
                    scaleFactor=1.05,
                    minNeighbors=3,
                    minSize=(HAAR_FACE_MIN_SIZE_PX, HAAR_FACE_MIN_SIZE_PX),
                ):
                    x, y, w, h = map(int, box)
                    candidates.append((frame_w - x - w, y, w, h))

            # Smaller proposals first; cap inference work because this path runs
            # only after both full-frame FaceLandmarker and BlazeFace miss.
            candidates.sort(key=lambda box: box[2] * box[3])
            frame_h, frame_w = frame.shape[:2]

            for x, y, w, h in candidates[:HAAR_FACE_MAX_CANDIDATES]:
                cx = x + w / 2.0
                cy = y + h / 2.0
                side = max(w, h) * HAAR_FACE_CROP_SCALE
                x1 = max(0, int(cx - side / 2.0))
                y1 = max(0, int(cy - side / 2.0))
                x2 = min(frame_w, int(cx + side / 2.0))
                y2 = min(frame_h, int(cy + side / 2.0))
                crop = frame[y1:y2, x1:x2]
                if getattr(crop, "size", 0) == 0:
                    continue

                crop_w = x2 - x1
                resized = cv2.resize(
                    crop,
                    (HAAR_FACE_CROP_SIZE, HAAR_FACE_CROP_SIZE),
                    interpolation=cv2.INTER_CUBIC,
                )
                crop_rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
                crop_image = self._mp_image_cls(
                    image_format=self._mp_image_format, data=crop_rgb
                )
                result = self._landmarker.detect(crop_image)
                faces = getattr(result, "face_landmarks", None) or []
                if not faces:
                    continue

                local_width = _face_mesh_width(faces[0])
                mapped_width = (
                    local_width * float(crop_w) / float(frame_w)
                    if local_width is not None and frame_w > 0
                    else None
                )
                if not self._haar_face_diag_logged:
                    logger.info(
                        "Haar-guided FaceLandmarker fallback: candidates=%d "
                        "validated=true mapped_width=%s",
                        len(candidates),
                        (
                            f"{mapped_width:.3f}"
                            if mapped_width is not None
                            else "unknown"
                        ),
                    )
                    self._haar_face_diag_logged = True
                return result, mapped_width

            if not self._haar_face_diag_logged:
                logger.info(
                    "Haar-guided FaceLandmarker fallback: candidates=%d "
                    "validated=false",
                    len(candidates),
                )
                self._haar_face_diag_logged = True
            return None, None
        except Exception:
            logger.debug("Haar-guided FaceLandmarker crop retry failed", exc_info=True)
            return None, None

    def _note_face_semantic_result(self, *, usable: bool, now: float) -> None:
        """Track completed FaceLandmarker results and recycle bounded failures.

        Call this only after ``detect`` returns.  Exceptions are inference
        failures, not credible evidence that a live frame contains no usable
        face, so they intentionally never advance this streak.
        """
        if usable:
            if self._face_semantic_dead_streak:
                logger.debug(
                    "FaceLandmarker semantic-health streak reset after usable face "
                    "(streak=%d)", self._face_semantic_dead_streak,
                )
            self._face_semantic_dead_streak = 0
            return

        self._face_semantic_dead_streak += 1
        if self._face_semantic_dead_streak < FACE_SEMANTIC_DEAD_STREAK_LIMIT:
            return

        last_recovery = self._last_face_semantic_recovery_at
        if (
            last_recovery is not None
            and now - last_recovery < FACE_SEMANTIC_RECOVERY_COOLDOWN_S
        ):
            if self._face_semantic_dead_streak == FACE_SEMANTIC_DEAD_STREAK_LIMIT:
                logger.warning(
                    "FaceLandmarker semantic-health recovery cooldown active "
                    "(streak=%d, remaining=%.1fs)",
                    self._face_semantic_dead_streak,
                    FACE_SEMANTIC_RECOVERY_COOLDOWN_S - (now - last_recovery),
                )
            return

        logger.warning(
            "FaceLandmarker produced no usable face semantics for %d completed "
            "inferences; recycling model state",
            self._face_semantic_dead_streak,
        )
        self._last_face_semantic_recovery_at = now
        self._dispose_face_landmarker(reason="semantic_zero_face_streak")

    def _note_webcam_unavailable(self, reason: str) -> None:
        """Log a single WARN per failure-mode transition."""
        if reason == self._last_unavailable_reason:
            return
        logger.warning("Webcam unavailable: %s", reason)
        self._last_unavailable_reason = reason

    # ── one capture+detect+post cycle ───────────────────────────────

    def tick(self) -> None:
        """Run one capture cycle. Silent on the happy path; logs only anomalies."""
        if self._privacy is not None:
            epoch = self._privacy.current()
            if epoch != self._tick_epoch or epoch is None:
                self._reset_capture()
                self._tick_epoch = epoch
            if epoch is None:
                return
        try:
            self._tick()
        except CameraPaused:
            self._reset_capture()

    def _check_tick(self):
        if self._privacy is not None and (
            self._tick_epoch is None or self._privacy.current() != self._tick_epoch
        ):
            raise CameraPaused

    def _clear_camera_retry(self):
        self._camera_failures = 0
        self._camera_retry_after = 0.0

    def _defer_camera_retry(self):
        failures = min(self._camera_failures + 1, len(CAMERA_RETRY_DELAYS_S))
        self._camera_failures = failures
        self._camera_retry_after = time.monotonic() + CAMERA_RETRY_DELAYS_S[failures - 1]

    def _reset_capture(self):
        self._clear_camera_retry()
        self._release_cap()
        self._dispose_face_landmarker(reason="capture_inactive")
        self._clear_lux_reopen_recovery()
        self._reset_posture_state()

    def _read_detection_frame(self) -> Optional[tuple[Any, datetime]]:
        """A failed primary or burst read breaks continuity for this camera."""
        try:
            ok, frame = self._cap.read()
        except CameraPaused:
            raise
        except Exception as exc:
            self._note_webcam_unavailable(f"read_exception:{type(exc).__name__}")
        else:
            if ok and frame is not None:
                return frame, datetime.now(timezone.utc)
            self._note_webcam_unavailable("read_returned_false")

        # Preserve the brightness check but discard evidence from this handle.
        self._release_cap()
        self._lux_reopen_ready_streak = 0
        self._lux_reopen_started_at = None
        self._reset_detection_state()
        self._dispose_face_landmarker(reason="capture_read_failed")
        self._defer_camera_retry()
        return None

    def _tick(self):
        if not self.is_capture_needed():
            # Release the webcam so other apps (Zoom, Discord) can grab it
            # while we're disabled.  This is a real capture lifecycle boundary:
            # a FaceLandmarker that survived a privacy/sleep release must not
            # be reused when capture becomes active again.
            self._reset_capture()
            return

        if self._camera_retry_after and time.monotonic() < self._camera_retry_after:
            return

        # Lazy-init landmarker on first enabled tick. On transient failure
        # (download error, init race, mediapipe missing), the next tick
        # retries automatically since ``_landmarker`` stays None.
        if self._landmarker is None:
            self._landmarker = _init_face_landmarker()
            if self._landmarker is None:
                return
            try:
                import mediapipe as mp  # type: ignore
                self._mp_image_cls = mp.Image
                self._mp_image_format = mp.ImageFormat.SRGB
            except ImportError:
                self._landmarker = None
                return

        if not self._ensure_cap():
            self._defer_camera_retry()
            return

        try:
            import cv2  # type: ignore
        except ImportError:
            self._note_webcam_unavailable("opencv_not_installed")
            return

        # Bedroom-lux calibration (D4 Part B) runs on THIS thread (it owns
        # _cap). A deliberate user-triggered exposure sweep (~15s) — skip the
        # normal presence capture for this tick; _run_lux_calibration always
        # restores auto-exposure so capture resumes next tick.
        if self._lux_reopen_reference_mean is None and self._take_calibrate_pending():
            self._run_lux_calibration(cv2)
            return

        # Bedroom-lux sampling (D4 Part A) — periodic flip-sample-flip. A brief
        # (~1s) switch to the calibrated fixed exposure for one lux reading,
        # then restore auto. Skips THIS tick's presence POST so the dark
        # fixed-exposure frames never register as "no face". Gated on a
        # calibrated exposure existing.
        if (
            self._lux_reopen_reference_mean is None
            and self._should_sample_lux(time.monotonic())
        ):
            self._sample_lux(cv2)
            return

        frame = None
        rgb = None
        try:
            stage("camera")
            reading = self._read_detection_frame()
            if reading is None:
                return
            frame, observed_at = reading
            reading = None

            if (
                self._lux_reopen_reference_mean is not None
                and not self._reopened_frame_ready(cv2, frame, time.monotonic())
            ):
                return

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_image = self._mp_image_cls(
                image_format=self._mp_image_format, data=rgb
            )

            stage("inference")
            try:
                result = self._landmarker.detect(mp_image)
            except Exception:
                self._check_tick()
                self._reset_detection_state()
                self._face_exception_streak += 1
                now = time.monotonic()
                last = self._last_face_semantic_recovery_at
                # Failed calls never count as empty results or absence. Both
                # failure modes share a cooldown to bound native model churn.
                if self._face_exception_streak >= FACE_EXCEPTION_STREAK_LIMIT and (
                    last is None or now - last >= FACE_SEMANTIC_RECOVERY_COOLDOWN_S
                ):
                    self._last_face_semantic_recovery_at = now
                    self._dispose_face_landmarker(reason="repeated_detect_errors")
                return

            stage("post_inference")
            self._check_tick()
            self._face_exception_streak = 0
            face_blendshapes = getattr(result, "face_blendshapes", None) or []
            face_sets = getattr(result, "face_landmarks", None) or []
            face_landmarks = face_sets[0] if face_sets else None
            face_width = _face_mesh_width(face_landmarks)

            # A single unlucky Brio frame is not strong absence evidence.
            # Before escalating to BlazeFace/crop recovery, give the same
            # FaceLandmarker up to two rapid fresh frames. Live 2026-09-21
            # recovery diagnostics found the real Desk face on frame 0 or 1 in
            # 8/8 sampled ticks while preserving the existing face authority.
            if face_landmarks is None and self._cap is not None:
                for _ in range(FACE_MISS_BURST_RETRIES):
                    time.sleep(FACE_MISS_BURST_DELAY_S)
                    reading = self._read_detection_frame()
                    if reading is None:
                        return
                    retry_frame, retry_at = reading
                    reading = None
                    retry_rgb = cv2.cvtColor(retry_frame, cv2.COLOR_BGR2RGB)
                    retry_image = self._mp_image_cls(
                        image_format=self._mp_image_format,
                        data=retry_rgb,
                    )
                    try:
                        retry_result = self._landmarker.detect(retry_image)
                    except Exception:
                        logger.debug(
                            "FaceLandmarker burst retry failed",
                            exc_info=True,
                        )
                        continue

                    # Keep the latest successful camera frame as the semantic
                    # frame for any later pose/fallback work.
                    frame, observed_at = retry_frame, retry_at
                    rgb = retry_rgb
                    mp_image = retry_image
                    result = retry_result
                    face_blendshapes = (
                        getattr(result, "face_blendshapes", None) or []
                    )
                    face_sets = getattr(result, "face_landmarks", None) or []
                    face_landmarks = face_sets[0] if face_sets else None
                    face_width = _face_mesh_width(face_landmarks)
                    if face_landmarks is not None:
                        break

            # A primary read alone cannot clear a failing burst retry.
            self._clear_camera_retry()
            detector_ready = False
            fallback_detection = None
            fallback_score = 0.0

            # FaceLandmarker is the preferred blendshape/mesh source, but it is
            # intermittent as a primary detector at the desktop's monitor-facing
            # distance/profile. Only on a miss, ask the proven full-range
            # BlazeFace detector whether a face is actually present.
            if face_landmarks is None:
                (
                    detector_ready,
                    fallback_detection,
                    fallback_score,
                ) = self._detect_full_range_face(mp_image)
                if fallback_detection is not None:
                    box = getattr(fallback_detection, "bounding_box", None)
                    if box is not None and frame.shape[1] > 0:
                        face_width = float(box.width) / float(frame.shape[1])
                    crop_result = self._landmark_detected_face_crop(
                        frame=frame,
                        detection=fallback_detection,
                        cv2=cv2,
                    )
                    if crop_result is not None:
                        crop_blends = (
                            getattr(crop_result, "face_blendshapes", None) or []
                        )
                        crop_faces = (
                            getattr(crop_result, "face_landmarks", None) or []
                        )
                        if crop_faces:
                            face_landmarks = crop_faces[0]
                        if crop_blends:
                            face_blendshapes = crop_blends

            # Rebuilt-Windows Brio recovery: at the calibrated Desk geometry a
            # valid face can be too small for both full-frame MediaPipe paths,
            # while FaceLandmarker succeeds once OpenCV proposes a tighter ROI.
            # Haar is proposal-only; a crop is accepted only when MediaPipe
            # itself returns face landmarks from it.
            if face_landmarks is None and fallback_detection is None:
                haar_result, haar_face_width = self._landmark_haar_face_crop(
                    frame=frame,
                    cv2=cv2,
                )
                if haar_result is not None:
                    haar_blends = (
                        getattr(haar_result, "face_blendshapes", None) or []
                    )
                    haar_faces = (
                        getattr(haar_result, "face_landmarks", None) or []
                    )
                    if haar_faces:
                        face_landmarks = haar_faces[0]
                        if haar_face_width is not None:
                            face_width = haar_face_width
                    if haar_blends:
                        face_blendshapes = haar_blends

            if face_blendshapes:
                shapes = face_blendshapes[0]
                blendshape_dict = {
                    cat.category_name: float(cat.score) for cat in shapes
                }
            else:
                blendshape_dict = {}

            face_present = (
                face_landmarks is not None or fallback_detection is not None
            )
            # Native FaceLandmarker has no detector score, so 1.0 means it
            # returned a valid face. On fallback, preserve BlazeFace's actual
            # detector score. Values are source semantics, not cross-source
            # comparable probabilities.
            face_confidence = (
                fallback_score if fallback_detection is not None else
                (1.0 if face_landmarks is not None else 0.0)
            )
            if face_present:
                # A visible face without blendshapes is a real semantic failure.
                self._note_face_semantic_result(
                    usable=bool(blendshape_dict),
                    now=time.monotonic(),
                )
            elif detector_ready:
                # Full-range detector agrees nobody is visible: this is not a
                # poisoned FaceLandmarker and must not trigger recycle churn.
                self._note_face_semantic_result(
                    usable=True,
                    now=time.monotonic(),
                )
            else:
                # If fallback authority itself is unavailable, preserve the
                # bounded recovery behavior rather than silently masking faults.
                self._note_face_semantic_result(
                    usable=False,
                    now=time.monotonic(),
                )
            captured_at = datetime.now(timezone.utc)

            # Run pose for localization/posture even when the close-range face
            # detector does not fire. Person segmentation is separate fallback
            # authority for presence only; it must never invent Desk/Bed.
            raw_face_present = face_present
            raw_face_confidence = face_confidence
            posture: Optional[str] = None
            posture_confidence: Optional[float] = None
            zone: Optional[str] = None
            detection_source: Optional[str] = None
            pose_visible_landmarks: Optional[int] = None
            if self.is_presence_enabled():
                pose_landmarks = self._detect_pose_landmarks(mp_image)
                self._check_tick()
                pose_visible_landmarks = _pose_visible_landmark_count(pose_landmarks)
                segmenter_present, _segmenter_fraction = (
                    self._detect_segmented_person(mp_image)
                )
                candidate = _classify_desktop_zone(
                    raw_face_present,
                    pose_landmarks,
                    face_width=face_width,
                )
                committed_zone = self._update_zone_candidate(
                    candidate, immediate=candidate == "desk",
                )
                posture, posture_confidence = self._observe_desk_posture(
                    candidate_zone=candidate,
                    committed_zone=committed_zone,
                    face_present=raw_face_present,
                    pose_landmarks=pose_landmarks,
                )

                # Dwell can retain the previous zone. A fresh report needs
                # both a committed location and support from this frame.
                zone = committed_zone if candidate == committed_zone else None
                if zone == "bed":
                    # Hysteresis keeps the zone through two misses. A blind
                    # frame must not renew the last pose's presence timestamp.
                    if not raw_face_present and candidate != "bed" and segmenter_present is None:
                        return
                    detection_source = "pose"
                elif raw_face_present:
                    detection_source = "face"
                elif segmenter_present is True:
                    # Segmentation says a real human remains in frame, but it
                    # carries no room-localization or posture authority.
                    face_present = True
                    face_confidence = 0.0
                    detection_source = "segmenter"
                    zone = None
                    posture = None
                    posture_confidence = None
                elif candidate == "bed":
                    # No face or confirmed segmentation. A pending pose can
                    # clear old location evidence, but cannot prove absence.
                    face_present = None
                elif segmenter_present is None:
                    # Startup/inference ambiguity is abstention, not absence.
                    return

                self._check_tick()
                self._post_observation(
                    face_present=face_present,
                    face_confidence=face_confidence,
                    captured_at=observed_at,
                    detection_source=detection_source,
                    zone=zone,
                    posture=posture,
                    posture_confidence=posture_confidence,
                    pose_visible_landmarks=pose_visible_landmarks,
                )

            if not raw_face_present:
                return

            if self.is_emotion_enabled() and blendshape_dict:
                self._check_tick()
                self._post_blendshapes(
                    blendshape_dict, raw_face_confidence, captured_at=captured_at,
                )
        finally:
            # Explicit dereference so the numpy buffers go out of scope
            # before the next tick — mirrors camera_service's finally pattern.
            frame = None
            rgb = None

    def _update_segmenter_candidate(
        self, candidate: Optional[bool],
    ) -> Optional[bool]:
        """Apply symmetric dwell to human-segmentation presence evidence."""
        if candidate is None:
            # A blind interval breaks the streak. Reacquire on usable masks.
            self._segmenter_candidate = None
            self._segmenter_candidate_streak = 0
            self._segmenter_committed = None
            return None
        if candidate == self._segmenter_committed:
            self._segmenter_candidate = None
            self._segmenter_candidate_streak = 0
            return self._segmenter_committed
        if candidate == self._segmenter_candidate:
            self._segmenter_candidate_streak += 1
        else:
            self._segmenter_candidate = candidate
            self._segmenter_candidate_streak = 1
        required = (
            PERSON_SEGMENTER_PRESENT_DWELL_FRAMES
            if candidate else PERSON_SEGMENTER_ABSENT_DWELL_FRAMES
        )
        if self._segmenter_candidate_streak >= required:
            self._segmenter_committed = candidate
            self._segmenter_candidate = None
            self._segmenter_candidate_streak = 0
        return self._segmenter_committed

    def _detect_segmented_person(
        self, mp_image: Any,
    ) -> tuple[Optional[bool], Optional[float]]:
        """Return dwell-qualified person presence and central mask coverage."""
        if not self._person_segmenter_init_failed and self._person_segmenter is None:
            self._person_segmenter = _init_person_segmenter()
            self._person_segmenter_init_failed = self._person_segmenter is None
        if self._person_segmenter is None:
            return self._update_segmenter_candidate(None), None
        try:
            import numpy as np

            result = self._person_segmenter.segment(mp_image)
            masks = getattr(result, "confidence_masks", None)
            if not masks:
                return self._update_segmenter_candidate(None), None
            mask = masks[-1].numpy_view()
            if mask.ndim == 3 and mask.shape[-1] == 1:
                mask = mask[..., 0]
            if mask.ndim != 2 or min(mask.shape) < 2 or not np.isfinite(mask).all():
                return self._update_segmenter_candidate(None), None
            binary = mask >= PERSON_SEGMENTER_PIXEL_CONFIDENCE
            height, width = binary.shape
            upper_fraction = float(binary[: height // 2].mean())
            center_fraction = float(
                binary[: 3 * height // 4, width // 4 : 3 * width // 4].mean()
            )
            candidate = (
                upper_fraction >= PERSON_SEGMENTER_MIN_UPPER_FRACTION
                and center_fraction >= PERSON_SEGMENTER_MIN_CENTER_FRACTION
            )
            # Return central coverage only as an internal diagnostic scalar;
            # authority is the two-dimensional shape gate above.
            return self._update_segmenter_candidate(candidate), center_fraction
        except Exception:
            logger.debug("Person ImageSegmenter inference failed", exc_info=True)
            return self._update_segmenter_candidate(None), None

    def _detect_pose_landmarks(self, mp_image: Any) -> Optional[Any]:
        """Run one PoseLandmarker inference and return the first pose."""
        if self._pose_init_failed:
            return None
        if self._pose_landmarker is None:
            self._pose_landmarker = _init_pose_landmarker()
            if self._pose_landmarker is None:
                self._pose_init_failed = True
                return None
        try:
            result = self._pose_landmarker.detect(mp_image)
        except Exception:
            logger.debug("PoseLandmarker.detect failed", exc_info=True)
            return None
        poses = getattr(result, "pose_landmarks", None) or []
        return poses[0] if poses else None

    def _observe_desk_posture(
        self,
        *,
        candidate_zone: Optional[str],
        committed_zone: Optional[str],
        face_present: bool,
        pose_landmarks: Any,
    ) -> tuple[Optional[str], Optional[float]]:
        """Report desk posture only with current qualified Desk evidence.

        Desk head-drop ratios cannot establish standing or reclining.
        A stale Desk zone cannot lend posture authority to a non-Desk
        observation. Returning to Desk requires a fresh posture streak.
        """
        if candidate_zone != "desk" or committed_zone != "desk":
            self._posture_committed = None
            self._posture_candidate = None
            self._posture_candidate_streak = 0
            self._posture_confidence = None
            return None, None
        if not face_present or pose_landmarks is None:
            self._update_posture_candidate(None, None)
            return None, None
        return self._classify_pose_landmarks(pose_landmarks)

    def _classify_pose_landmarks(
        self, pose_landmarks: Any,
    ) -> tuple[Optional[str], Optional[float]]:
        """Classify desk posture from already-detected pose landmarks."""
        head_drop = _compute_head_drop_ratio(pose_landmarks)
        if head_drop is not None:
            candidate, confidence = _classify_posture(
                head_drop, prior=self._posture_committed,
            )
        else:
            ratio = _compute_head_above_shoulders_ratio(pose_landmarks)
            candidate, confidence = _classify_posture_from_shoulders(
                ratio, prior=self._posture_committed,
            )
        self._update_posture_candidate(candidate, confidence)
        # Hysteresis may retain a prior value during an occlusion or
        # change. Only a matching current observation can renew it.
        if candidate is None or candidate != self._posture_committed:
            return None, None
        return self._posture_committed, self._posture_confidence

    def _update_zone_candidate(
        self, candidate: Optional[str], *, immediate: bool = False,
    ) -> Optional[str]:
        """Apply frame-streak hysteresis to Desk/Bed localization."""
        if immediate:
            self._zone_committed = candidate
            self._zone_candidate = None
            self._zone_candidate_streak = 0
            return self._zone_committed
        if candidate == self._zone_committed:
            self._zone_candidate = None
            self._zone_candidate_streak = 0
            return self._zone_committed
        if candidate == self._zone_candidate:
            self._zone_candidate_streak += 1
        else:
            self._zone_candidate = candidate
            self._zone_candidate_streak = 1
        if self._zone_candidate_streak >= DESKTOP_ZONE_HYSTERESIS_FRAMES:
            logger.debug(
                "Desktop zone commit: %s -> %s (streak=%d)",
                self._zone_committed, candidate, self._zone_candidate_streak,
            )
            self._zone_committed = candidate
            self._zone_candidate = None
            self._zone_candidate_streak = 0
        return self._zone_committed

    def _update_posture_candidate(
        self,
        candidate: Optional[str],
        confidence: Optional[float],
    ) -> None:
        """Apply frame-streak hysteresis to a per-tick classifier result.

        - If the candidate matches the committed value: no transition;
          refresh confidence and reset the streak counter.
        - If it differs (including transitions to/from None): start /
          continue counting consecutive matching frames. Once the
          streak hits POSTURE_HYSTERESIS_FRAMES, commit.
        """
        if candidate == self._posture_committed:
            self._posture_candidate = None
            self._posture_candidate_streak = 0
            if confidence is not None:
                self._posture_confidence = confidence
            return

        if candidate == self._posture_candidate:
            self._posture_candidate_streak += 1
        else:
            self._posture_candidate = candidate
            self._posture_candidate_streak = 1

        if self._posture_candidate_streak >= POSTURE_HYSTERESIS_FRAMES:
            logger.debug(
                "Posture commit: %s → %s (streak=%d, conf=%s)",
                self._posture_committed,
                candidate,
                self._posture_candidate_streak,
                confidence,
            )
            self._posture_committed = candidate
            self._posture_confidence = confidence
            self._posture_candidate = None
            self._posture_candidate_streak = 0

    def _post_blendshapes(
        self,
        blendshapes: dict[str, float],
        face_confidence: float,
        captured_at: Optional[datetime] = None,
    ) -> None:
        payload = {
            "blendshapes": blendshapes,
            "face_confidence": face_confidence,
            "source": "desktop",
            "timestamp": (captured_at or datetime.now(timezone.utc)).isoformat(),
        }
        try:
            stage("http")
            resp = self._client.post(self._blendshape_endpoint, json=payload)
            if resp.status_code >= 400:
                logger.warning(
                    "POST /blendshape returned %d: %s",
                    resp.status_code,
                    resp.text[:200],
                )
        except httpx.HTTPError as exc:
            logger.debug("POST /blendshape failed: %s", exc)

    def _post_observation(
        self,
        *,
        face_present: Optional[bool],
        face_confidence: float,
        captured_at: datetime,
        detection_source: Optional[str] = None,
        zone: Optional[str] = None,
        posture: Optional[str] = None,
        posture_confidence: Optional[float] = None,
        pose_visible_landmarks: Optional[int] = None,
    ) -> None:
        """POST one PresenceReading to the backend.

        Best-effort — transient network errors are logged at DEBUG and
        the next tick will fire 2s later. Mirrors the blendshape POST
        error-handling (the agent shouldn't crash on a backend blip).

        ``posture`` and ``posture_confidence`` are included only when
        non-None so the backend payload stays small when the pose path
        is unhealthy (model missing, hips not visible, etc.).
        """
        payload: dict[str, Any] = {
            "source": "desktop",
            "captured_at": captured_at.isoformat(),
            "face_present": face_present,
            "face_confidence": face_confidence,
        }
        if detection_source is not None:
            payload["detection_source"] = detection_source
        if zone is not None:
            payload["zone"] = zone
        if pose_visible_landmarks is not None:
            payload["pose_visible_landmarks"] = pose_visible_landmarks
        if posture is not None:
            payload["posture"] = posture
        if posture_confidence is not None:
            payload["posture_confidence"] = posture_confidence
        try:
            stage("http")
            resp = self._client.post(self._observation_endpoint, json=payload)
            if resp.status_code >= 400:
                logger.warning(
                    "POST /observation returned %d: %s",
                    resp.status_code,
                    resp.text[:200],
                )
        except httpx.HTTPError as exc:
            logger.debug("POST /observation failed: %s", exc)

    # ── bedroom-lux calibration (D4 Part B) ─────────────────────────

    def _take_calibrate_pending(self) -> bool:
        """Atomically read-and-clear the calibrate-pending flag.

        Consume-on-take: the request is cleared when picked up, so a
        transient read failure during calibration loses the request and the
        user re-triggers (deliberate UI action with feedback). Keeps webcam
        access single-threaded — only the capture thread touches ``_cap``.
        """
        with self._enabled_lock:
            if self._calibrate_pending:
                self._calibrate_pending = False
                return True
            return False

    def _run_lux_calibration(self, cv2: Any) -> None:
        """Sweep exposure → ``gray.mean()≈target`` under current bedroom light,
        then POST ``{exposure, baseline_lux}``.

        Runs on the capture thread (owns ``_cap``). Full-frame mean (no zone
        weighting — D4 micro-decision). ALWAYS restores auto-exposure in a
        ``finally`` so presence capture resumes — never leave the Brio pinned
        manual (the 2026-06-01 black-out failure, see
        ``project_desktop_webcam_dshow``).
        """

        cap = self._cap
        if cap is None or not cap.isOpened():
            logger.warning("Lux calibration skipped — webcam not open")
            return
        logger.info("Bedroom lux calibration starting (exposure sweep)...")
        try:
            if not cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, EXPOSURE_MANUAL):
                logger.warning("Lux calibration failed: camera refused manual exposure")
                return

            def measure(exposure: float) -> float:
                # Set exposure, let auto-gain settle, then take a poll-cadence
                # measurement (mirrors camera_service so the baseline matches
                # what a live sampler would read).
                if not cap.set(cv2.CAP_PROP_EXPOSURE, exposure):
                    return -1.0
                time.sleep(3.0)
                cap.read()  # drop the first frame after settle
                vals: list[float] = []
                for _ in range(3):
                    ok, frame = cap.read()
                    if ok and frame is not None:
                        vals.append(
                            float(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).mean())
                        )
                    time.sleep(0.5)
                return sum(vals) / len(vals) if vals else -1.0

            exposure, measured = search_exposure(measure)
        finally:
            try:
                restored = cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, EXPOSURE_AUTO)
            except Exception:
                restored = False
            if not restored:
                logger.warning("Lux calibration failed to restore auto-exposure; reopening")
                self._clear_lux_reopen_recovery()
                self._lux_reopen_reference_mean = LUX_AUTO_RECOVERY_REFERENCE_MIN
                self._release_cap()

        if not restored or not 0 < round(measured, 1) <= 255:
            logger.warning("Lux calibration failed; no usable baseline")
            return
        if not (LUX_ACCEPT_LO <= measured <= LUX_ACCEPT_HI):
            logger.warning(
                "Lux calibration: room mean %.1f outside [%.0f,%.0f] — too %s; "
                "recalibrate at comfortable-bright bedroom light",
                measured, LUX_ACCEPT_LO, LUX_ACCEPT_HI,
                "dark" if measured < LUX_ACCEPT_LO else "bright",
            )
        self._check_tick()
        confirmed = self._post_lux_calibration(exposure, measured)
        with self._enabled_lock:
            self._lux_revision += 1
            # A lost acknowledgement can mean the backend committed. Pause
            # sampling until the next settings poll confirms its exposure.
            self._lux_exposure = exposure if confirmed else None
            # A poll during the sweep can echo this same request. Only a
            # fresh post-sweep poll may schedule another attempt.
            self._calibrate_pending = False
        if not confirmed:
            logger.warning("Lux calibration not confirmed; waiting for settings refresh")
            return
        logger.info(
            "Bedroom lux calibration done: exposure=%.1f baseline=%.1f",
            exposure, measured,
        )

    def _post_lux_calibration(self, exposure: float, baseline_lux: float) -> bool:
        """POST the calibration result; the backend persists it + clears the flag."""
        payload = {
            "exposure": round(exposure, 2),
            "baseline_lux": round(baseline_lux, 1),
            "target_lux": LUX_CALIBRATION_TARGET,
        }
        try:
            stage("http")
            resp = self._client.post(self._lux_calibration_endpoint, json=payload)
            if resp.status_code != 200:
                return False
            data = resp.json()
            if not isinstance(data, dict) or data.get("status") != "ok":
                return False
            config = data.get("config")
            return (
                isinstance(config, dict)
                and config.get("exposure") == payload["exposure"]
                and config.get("baseline_lux") == payload["baseline_lux"]
            )
        except (httpx.HTTPError, ValueError):
            return False

    # ── bedroom-lux sampling (D4 Part A) ────────────────────────────

    def _should_sample_lux(self, now_monotonic: float) -> bool:
        """True iff it's time for a lux sample.

        Requires a calibrated exposure (``_lux_exposure`` set, loaded from
        ``desktop_lux_calibration_config``) and that at least
        ``LUX_SAMPLE_INTERVAL_S`` has passed since the last sample. Pure given
        ``now_monotonic`` so the cadence is unit-testable without a clock.
        """
        if self._lux_exposure is None:
            return False
        if self._last_lux_sample_at is None:
            return True
        return (now_monotonic - self._last_lux_sample_at) >= LUX_SAMPLE_INTERVAL_S

    def _sample_lux(self, cv2: Any) -> None:
        """Flip to the calibrated fixed exposure, read one lux value, restore auto.

        Runs on the capture thread (owns ``_cap``). Full-frame ``gray.mean()``
        (D4 micro-decision). ALWAYS restores auto-exposure in a ``finally`` —
        on the SAME handle, since ``_ensure_cap`` only force-autos on *open*
        (see ``project_desktop_webcam_dshow``). Stamps ``_last_lux_sample_at``
        even on failure so a wedged read doesn't hot-loop the sampler.
        """
        self._last_lux_sample_at = time.monotonic()
        cap = self._cap
        exposure = self._lux_exposure
        if cap is None or not cap.isOpened() or exposure is None:
            return
        lux: Optional[float] = None
        before_mean: Optional[float] = None
        before_ok, before_frame = cap.read()
        if before_ok and before_frame is not None:
            before_mean = float(
                cv2.cvtColor(before_frame, cv2.COLOR_BGR2GRAY).mean()
            )
        restore_ok = False
        try:
            if not (
                cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, EXPOSURE_MANUAL)
                and cap.set(cv2.CAP_PROP_EXPOSURE, exposure)
            ):
                logger.warning("Lux sample skipped: camera refused fixed exposure")
                return
            time.sleep(LUX_SAMPLE_SETTLE_S)
            cap.read()  # drop the first post-switch frame
            vals: list[float] = []
            for _ in range(LUX_SAMPLE_FRAMES):
                ok, frame = cap.read()
                if ok and frame is not None:
                    vals.append(
                        float(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).mean())
                    )
            if vals:
                lux = sum(vals) / len(vals)
        finally:
            try:
                restore_ok = bool(
                    cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, EXPOSURE_AUTO)
                )
            except Exception:
                restore_ok = False
            time.sleep(LUX_AUTO_RECOVERY_SETTLE_S)
            recovery_vals: list[float] = []
            for _ in range(LUX_AUTO_RECOVERY_FRAMES):
                ok, frame = cap.read()
                if ok and frame is not None:
                    recovery_vals.append(
                        float(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).mean())
                    )
            after_mean = (
                sum(recovery_vals) / len(recovery_vals)
                if recovery_vals else None
            )
            if _lux_auto_recovery_needs_reopen(
                before_mean, after_mean, restore_ok,
            ):
                logger.warning(
                    "Brio auto-exposure recovery failed (before=%s after=%s); reopening",
                    before_mean, after_mean,
                )
                self._lux_reopen_reference_mean = max(
                    float(before_mean)
                    if before_mean is not None
                    else LUX_AUTO_RECOVERY_REFERENCE_MIN,
                    LUX_AUTO_RECOVERY_REFERENCE_MIN,
                )
                self._lux_reopen_started_at = None
                self._lux_reopen_ready_streak = 0
                self._lux_reopen_recycle_count = 0
                self._lux_reopen_exhausted = False
                self._release_cap()
        if lux is None:
            logger.debug("Lux sample skipped — no frame read")
            return
        self._check_tick()
        self._post_lux(lux)

    def _post_lux(self, ambient_lux: float) -> None:
        """POST one ambient-lux sample to the bedroom channel. Best-effort."""
        payload = {
            "ambient_lux": round(ambient_lux, 1),
            "captured_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            stage("http")
            resp = self._client.post(self._lux_endpoint, json=payload)
            if resp.status_code >= 400:
                logger.warning(
                    "POST /desktop/lux returned %d: %s",
                    resp.status_code, resp.text[:200],
                )
        except httpx.HTTPError as exc:
            logger.debug("POST /desktop/lux failed: %s", exc)

    # ── settings poll ───────────────────────────────────────────────

    def poll_settings(self) -> None:
        """Refresh the enabled flag from /api/personality/settings.

        On transient errors (network blip, backend restart) we leave the
        current flag alone — better than going silent during a deploy.
        The independent Sleep gate never depends on this poll succeeding.
        """
        try:
            resp = self._client.get(self._settings_endpoint)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPError as exc:
            logger.debug("Settings poll failed: %s", exc)
            return
        except ValueError:
            logger.debug("Settings poll returned non-JSON")
            return

        personality = bool(data.get("personality_enabled"))
        emotion_flag = bool(data.get("desktop_emotion_enabled"))
        presence_flag = bool(data.get("desktop_presence_enabled"))
        # Presence is gated on personality_enabled too — same opt-in flow.
        # Either sub-toggle being on is enough to start the capture loop.
        self.set_enabled(
            emotion=personality and emotion_flag,
            presence=personality and presence_flag,
        )

        # Bedroom-lux calibration request (D4 Part B). Cheap flag poll on the
        # same 30s cadence; the capture thread actually runs the sweep. Only
        # flips the flag on (the capture thread consumes + clears it), so a
        # missed poll just delays calibration to the next cycle.
        with self._enabled_lock:
            revision = self._lux_revision
        try:
            cal_resp = self._client.get(self._lux_calibrate_pending_endpoint)
            if cal_resp.status_code == 200 and bool(cal_resp.json().get("pending")):
                with self._enabled_lock:
                    if revision == self._lux_revision:
                        self._calibrate_pending = True
        except (httpx.HTTPError, ValueError):
            pass

        # Load the calibrated exposure (D4 Part A) so the sampler can pin it.
        # Lives in app_settings, so this survives an agent restart (the
        # in-process _lux_exposure set during a calibration run is the live
        # path; this GET is the cold-start / cross-session path).
        try:
            cfg_resp = self._client.get(self._lux_calibration_endpoint)
            if cfg_resp.status_code == 200:
                # A poll started before a calibration POST can finish after it.
                config = cfg_resp.json()
                if not isinstance(config, dict):
                    return
                exp = config.get("exposure")
                with self._enabled_lock:
                    if revision == self._lux_revision:
                        self._lux_exposure = None if exp is None else float(exp)
        except (httpx.HTTPError, ValueError, TypeError):
            pass


# ---------------------------------------------------------------------------
# Threaded supervisor entry point
# ---------------------------------------------------------------------------


def run_agent(
    server_url: str,
    stop_event: Optional[threading.Event] = None,
    heartbeat: Optional[Callable[[], None]] = None,
) -> None:
    """Supervisor entry point. Runs capture + settings polling until stopped.

    Mirrors the signature of activity_detector.run_agent so the
    supervisor's AgentState dispatcher can drop this in without special
    casing. The capture and settings loops share the same stop_event,
    so a single supervisor stop tears down both.

    `heartbeat` (injected by the supervisor) is pulsed at the top of each
    capture iteration; if it stops — e.g. a wedged cv2 read leaves the thread
    alive but blocked — the supervisor detects the stale beat and recovers.
    """
    _stop = stop_event or threading.Event()
    capture = EmotionCapture(server_url)
    capture._privacy = SleepGate()

    logger.info(
        "Emotion capture started — POSTing to %s/api/personality/blendshape",
        server_url.rstrip("/"),
    )

    # Seed the enabled flag immediately so we don't sit at default-off
    # for the full 30s poll interval after a fresh supervisor start.
    capture.poll_settings()

    def _settings_loop() -> None:
        while not _stop.is_set():
            if _stop.wait(SETTINGS_POLL_INTERVAL):
                return
            capture.poll_settings()

    settings_thread = threading.Thread(
        target=_settings_loop, name="emotion_capture-settings", daemon=True,
    )
    settings_thread.start()

    try:
        with capture._privacy.watching(capture):
            while not _stop.is_set():
                if heartbeat is not None:
                    heartbeat()
                try:
                    stage("tick")
                    capture.tick()
                except Exception:
                    logger.error("emotion_capture tick failed", exc_info=True)
                _stop.wait(CAPTURE_INTERVAL)
    finally:
        capture.close()
        settings_thread.join(timeout=2.0)
        logger.info("Emotion capture stopped")


# ---------------------------------------------------------------------------
# CLI entry point (manual testing — supervisor is the normal launcher)
# ---------------------------------------------------------------------------


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Home Hub desktop emotion capture (FaceLandmarker → blendshape POST)",
    )
    parser.add_argument(
        "--server",
        default="http://192.168.86.210:8000",
        help="Home Hub server URL (default: http://192.168.86.210:8000)",
    )
    args = parser.parse_args()

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    run_agent(args.server)
