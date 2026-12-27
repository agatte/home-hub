"""
Ambient noise monitor — uses the Blue Yeti microphone for ambient signals.

Measures real-time RMS audio levels from the mic to drive the quiet/idle
path, and optionally runs a YAMNet-based audio scene classifier alongside
in shadow mode for analytics + non-social mode signals.

Never records or saves audio — only measures volume levels and (when the
classifier is enabled) computes ephemeral classification labels in memory.

Detection logic (RMS):
  - 60s of quiet → "quiet"/idle edge
  - Gaming mode (from activity_detector) takes priority — headset isolates
    game audio, so mic stays quiet during solo gaming sessions

Detection logic (YAMNet classifier, shadow/active):
  - silence ≥70% for 60s → quiet (exit social/idle)
  - game_audio ≥75% → watching (when no game process detected)
  - The speech_multiple → social gate was abandoned 2026-05-09
    (structurally unreachable in production; see audio_classifier.py
    and memory project_audio_classifier_shadow_followup.md). Social-mode
    is manual-override only.

Usage:
    python -m backend.services.pc_agent.ambient_monitor
    python -m backend.services.pc_agent.ambient_monitor --server http://192.168.86.210:8000
    python -m backend.services.pc_agent.ambient_monitor --classifier --shadow
    python -m backend.services.pc_agent.ambient_monitor --classifier --active
"""

import argparse
import gc
import logging
import threading
import time
from array import array
from collections import deque
from datetime import datetime
from typing import Callable, Optional

from backend.services.pc_agent.watchdog import stage
from backend.services.pc_agent.classifier_gate import ClassifierGate

import httpx
import numpy as np

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("home_hub.ambient")

# Audio settings
SAMPLE_RATE = 16000
CHANNELS = 1
CHUNK_SIZE = 1024  # Samples per read
FORMAT_WIDTH = 2  # 16-bit audio = 2 bytes

# Detection settings
WINDOW_SECONDS = 5  # RMS averaging window
# RMS produces "quiet" edges for the idle/quiet path only. Social-mode
# detection is manual-override only — the YAMNet `speech_multiple` gate
# was abandoned 2026-05-09 (structurally unreachable in production; see
# audio_classifier.py and memory `project_audio_classifier_shadow_followup.md`).
# RMS alone can't distinguish "people chatting" from "HVAC humming + typing"
# and previously latched social on any sustained background noise, so it
# stays scoped to the quiet path.
QUIET_SECONDS = 60  # 1 minute of quiet → report idle
POLL_INTERVAL = 1  # Read mic every second
DEFAULT_THRESHOLD = 800  # RMS threshold (calibrated per environment)

# Sixteen consecutive reads take 1.024s. Keep the newest 0.975s as PCM.
YAMNET_SAMPLES = 15600
WINDOW_READS = (YAMNET_SAMPLES + CHUNK_SIZE - 1) // CHUNK_SIZE
MAX_CAPTURE_SECONDS = 5

# Shadow logging throttle — log on class change or every N seconds
SHADOW_LOG_INTERVAL = 30
CLASSIFIER_RETRY_SECONDS = 60.0


def _build_audio_factors(
    rms_edge: Optional[str],
    ml_result: Optional[dict],
) -> list[dict]:
    """Build the sub-factor list surfaced on the audio_ml lane.

    Composes the top YAMNet classes (when available) plus an RMS state
    pill. Shape matches the fusion ``factors`` contract.
    """
    factors: list[dict] = []

    # RMS state always present — it's the only thing we have when YAMNet
    # hasn't loaded, and a useful ground-truth when it has.
    rms_display = "quiet" if rms_edge == "quiet" else "normal"
    factors.append({
        "key": "rms",
        "label": "Ambient RMS",
        "value": rms_edge or "normal",
        "display": rms_display,
        "impact": 1.0 if rms_edge == "quiet" else 0.4,
    })

    if ml_result and ml_result.get("all_scores"):
        scores: dict = ml_result["all_scores"] or {}
        # Top 2 classes by score, skip any at zero
        ranked = sorted(
            scores.items(), key=lambda kv: float(kv[1] or 0), reverse=True,
        )
        for cls, score in ranked[:2]:
            try:
                impact = max(0.0, min(1.0, float(score)))
            except (TypeError, ValueError):
                impact = 0.0
            if impact <= 0.01:
                continue
            factors.append({
                "key": f"yamnet_{cls}",
                "label": cls.replace("_", " ").title(),
                "value": round(impact, 3),
                "display": f"{int(round(impact * 100))}%",
                "impact": impact,
            })

        inference_ms = ml_result.get("inference_ms")
        if inference_ms is not None:
            factors.append({
                "key": "inference_ms",
                "label": "Inference",
                "value": round(float(inference_ms), 1),
                "display": f"{float(inference_ms):.0f}ms",
                "impact": 0.3,
            })

    return factors[:4]


class AmbientMonitor:
    """
    Monitors ambient audio levels from the Blue Yeti microphone.

    The optional classifier uses only a contiguous, in-memory PCM window.
    Reject captures aged five seconds or more, and release samples before
    network waits. A stalled native read or inference cannot be interrupted
    by this deadline. Only derived measurements and labels leave the monitor.
    """

    def __init__(
        self,
        threshold: int = DEFAULT_THRESHOLD,
        classifier_enabled: bool = False,
        shadow_mode: bool = True,
        classifier_gate: Optional[ClassifierGate] = None,
    ) -> None:
        self._threshold = threshold
        self._rms_history: deque[float] = deque(maxlen=WINDOW_SECONDS)
        # Track sustained-quiet only — the former sustained-loud/social flag
        # was removed when YAMNet became the authoritative social gate.
        self._quiet_start: Optional[float] = None
        self._was_quiet: bool = False
        self._last_avg_rms: Optional[float] = None
        self._stream = None
        self._audio = None
        self._audio_retry_after = 0.0
        self._audio_retry_delay = 1.0
        self._last_audio_success = None
        self._last_audio_monotonic = None
        self._stream_state = "unavailable"

        # YAMNet classifier
        self._classifier_enabled = classifier_enabled
        self._shadow_mode = shadow_mode
        self._classifier_gate = classifier_gate
        self._classifier = None
        self._scene_state = None
        self._audio_buffer = array("h")  # Native signed 16-bit microphone samples
        self._classifier_retry_after = 0.0
        self._window_started: float | None = None

        if classifier_enabled:
            self._reconcile_classifier_gate(force=True)

    @property
    def threshold(self) -> int:
        """Current noise threshold for quiet detection."""
        return self._threshold

    @threshold.setter
    def threshold(self, value: int) -> None:
        """Update the noise threshold."""
        self._threshold = max(100, value)
        logger.info(f"Ambient threshold updated to {self._threshold}")

    def _init_classifier(self) -> bool:
        """Initialize YAMNet on demand. Returns whether it is usable."""
        try:
            from backend.services.ml.audio_classifier import (
                AudioSceneClassifier,
                SceneState,
            )

            classifier = AudioSceneClassifier()
            if classifier.load_model():
                self._classifier = classifier
                self._scene_state = SceneState()
                self._classifier_retry_after = 0.0
                if self._classifier_gate is not None:
                    self._classifier_gate.set_actual(True, "loaded")
                logger.info(
                    "YAMNet classifier loaded - mode: %s",
                    "shadow" if self._shadow_mode else "active",
                )
                return True
            logger.warning(
                "YAMNet classifier failed to load - falling back to RMS-only detection"
            )
        except ImportError as exc:
            logger.warning(
                "Cannot import audio classifier: %s - falling back to RMS-only detection",
                exc,
            )
        self._classifier = None
        self._scene_state = None
        self._classifier_retry_after = time.monotonic() + CLASSIFIER_RETRY_SECONDS
        if self._classifier_gate is not None:
            self._classifier_gate.set_actual(False, "load_failed")
        return False

    def _discard_pcm(self) -> None:
        self._audio_buffer = array("h")
        self._window_started = None

    def _disable_classifier(self, detail: str = "disabled_by_authority") -> None:
        """Release YAMNet once without disturbing the microphone/RMS lane."""
        had_classifier = self._classifier is not None or self._scene_state is not None
        # Dropping the classifier and scene also drops their historical state.
        self._classifier = None
        self._scene_state = None
        self._discard_pcm()
        self._classifier_retry_after = 0.0
        if had_classifier:
            logger.info("YAMNet classifier disabled (%s)", detail)
            gc.collect()
        if self._classifier_gate is not None:
            snapshot = self._classifier_gate.snapshot()
            if snapshot["actual_enabled"] or snapshot["detail"] != detail:
                self._classifier_gate.set_actual(False, detail)

    def _reconcile_classifier_gate(self, *, force: bool = False) -> None:
        if not self._classifier_enabled:
            return
        desired = (
            self._classifier_gate.desired_enabled()
            if self._classifier_gate is not None
            else True
        )
        if not desired:
            self._disable_classifier()
            return
        if self._classifier is not None:
            return
        now = time.monotonic()
        if force or now >= self._classifier_retry_after:
            self._init_classifier()

    def _init_audio(self) -> bool:
        """
        Initialize PyAudio and open the microphone stream.

        Returns:
            True if the mic was found and opened successfully.
        """
        if self._stream is not None:
            return True
        try:
            import pyaudio

            self._audio = pyaudio.PyAudio()

            # Find the Blue Yeti (or fall back to default input)
            device_index = None
            for i in range(self._audio.get_device_count()):
                info = self._audio.get_device_info_by_index(i)
                name = info.get("name", "").lower()
                if "yeti" in name or "blue" in name:
                    device_index = i
                    logger.info(f"Found Blue Yeti at device index {i}: {info['name']}")
                    break

            if device_index is None:
                # Fall back to default input device
                default = self._audio.get_default_input_device_info()
                device_index = int(default["index"])
                logger.info(
                    f"Blue Yeti not found — using default input: {default['name']}"
                )

            self._stream = self._audio.open(
                format=self._audio.get_format_from_width(FORMAT_WIDTH),
                channels=CHANNELS,
                rate=SAMPLE_RATE,
                input=True,
                input_device_index=device_index,
                frames_per_buffer=CHUNK_SIZE,
            )
            self._publish_audio_health("recovering")
            return True

        except Exception as exc:
            self._audio_failed(exc)
            return False

    def _read_rms(self, *, capture_window: bool = False) -> Optional[float]:
        """Read one RMS chunk per poll, optionally keeping a contiguous YAMNet window."""
        self._discard_pcm()
        if self._stream is None:
            if time.monotonic() < self._audio_retry_after or not self._init_audio():
                return None

        now = time.monotonic()
        if self._last_audio_monotonic is not None and now - self._last_audio_monotonic >= MAX_CAPTURE_SECONDS:
            self._reset_observations()
        try:
            if capture_window:
                # HTTP, calibration or a suspended process may leave old frames
                # queued. Drain only the reported backlog, never chase new input.
                queued = self._stream.get_read_available()
                if not 0 <= queued <= SAMPLE_RATE * MAX_CAPTURE_SECONDS:
                    raise ValueError("stale microphone backlog")
                if queued and len(self._stream.read(queued, exception_on_overflow=False)) != queued * FORMAT_WIDTH:
                    raise ValueError("incomplete microphone drain")
                # Fresh frames can begin arriving while a slow drain is blocked.
                self._window_started = now

            for _ in range(WINDOW_READS if capture_window else 1):
                data = self._stream.read(CHUNK_SIZE, exception_on_overflow=capture_window)
                if len(data) != CHUNK_SIZE * FORMAT_WIDTH:
                    raise ValueError("incomplete microphone sample")
                if capture_window:
                    if time.monotonic() - self._window_started >= MAX_CAPTURE_SECONDS:
                        self._reset_observations()
                        return None
                    if self._classifier_gate is not None and not self._classifier_gate.desired_enabled():
                        self._disable_classifier()
                        break
                    self._audio_buffer.frombytes(data)
                    del self._audio_buffer[:-YAMNET_SAMPLES]

            # Preserve the original threshold calibration and averaging cadence.
            samples = np.frombuffer(data, dtype=np.int16).astype(np.float64)
            rms = float(np.sqrt(np.mean(samples ** 2)))
            self._last_audio_success = time.time()
            self._last_audio_monotonic = time.monotonic()
            self._audio_retry_delay = 1.0
            self._publish_audio_health("healthy")
            return rms
        except Exception as exc:
            self._audio_failed(exc)
            return None

    def _publish_audio_health(self, state: str) -> None:
        self._stream_state = state
        if self._classifier_gate is not None:
            self._classifier_gate.set_audio_health(state, self._last_audio_success)

    def _audio_failed(self, exc: Exception) -> None:
        self.close()
        delay = self._audio_retry_delay
        self._audio_retry_after = time.monotonic() + delay
        self._audio_retry_delay = min(60.0, delay * 2)
        self._publish_audio_health("recovering")
        logger.warning("Microphone unavailable (%s); retry in %.0fs", exc, delay)

    def _reset_observations(self) -> None:
        self._rms_history.clear()
        self._quiet_start = None
        self._was_quiet = False
        self._last_avg_rms = None
        self._discard_pcm()
        self._last_audio_monotonic = None
        if self._classifier is not None:
            self._classifier.reset_history()
        if self._scene_state is not None:
            self._scene_state = type(self._scene_state)()

    def check(self) -> Optional[str]:
        """
        Read audio level and return a "quiet" edge when the room stays
        below threshold for ``QUIET_SECONDS``.

        Returns:
            "quiet" if sustained low-noise detected (edge-triggered once
            per quiet session), None otherwise.
        """
        self._reconcile_classifier_gate()
        rms = self._read_rms(capture_window=self._classifier is not None)
        if rms is None:
            return None

        self._rms_history.append(rms)

        # Average over the window
        avg_rms = sum(self._rms_history) / len(self._rms_history)
        self._last_avg_rms = avg_rms
        now = time.time()

        if avg_rms > self._threshold:
            # Above threshold — reset the quiet timer, but don't report
            # anything. Social requires a manual selection.
            self._quiet_start = None
            self._was_quiet = False
            return None

        # Below threshold — accumulate quiet time.
        if self._quiet_start is None:
            self._quiet_start = now
            return None

        if not self._was_quiet and now - self._quiet_start >= QUIET_SECONDS:
            self._was_quiet = True
            logger.info("Ambient quiet for %ds (avg RMS: %.0f)", QUIET_SECONDS, avg_rms)
            return "quiet"

        return None

    def classify_scene(self) -> Optional[dict]:
        """Run YAMNet classification on the buffered audio.

        Returns:
            Dict with classification result and mode signal, or None
            if the buffer isn't full or classification failed.
        """
        self._reconcile_classifier_gate()
        started = self._window_started
        if started is None or self._classifier is None or self._scene_state is None:
            return None
        if (
            self._stream_state != "healthy" or len(self._audio_buffer) != YAMNET_SAMPLES
            or time.monotonic() - started >= MAX_CAPTURE_SECONDS
        ):
            self._reset_observations()
            return None

        # Consume the generation before inference, including failed calls.
        audio = np.frombuffer(self._audio_buffer, dtype=np.int16).astype(np.float32)
        self._discard_pcm()
        audio /= 32768.0
        result = self._classifier.classify(audio)
        if getattr(self._classifier, "is_loaded", True) is False:
            self._disable_classifier("load_failed")
            self._classifier_retry_after = time.monotonic() + CLASSIFIER_RETRY_SECONDS
            return None
        self._reconcile_classifier_gate()
        if self._classifier is None:
            return None
        if time.monotonic() - started >= MAX_CAPTURE_SECONDS:
            self._reset_observations()
            return None
        if result is None:
            return None

        now = time.time()
        mode_signal = self._scene_state.update(
            result.top_class, result.confidence, now
        )

        return {
            "top_class": result.top_class,
            "confidence": result.confidence,
            "all_scores": result.all_scores,
            "raw_yamnet_top5": result.raw_yamnet_top5,
            "inference_ms": result.inference_ms,
            "mode_signal": mode_signal,
        }

    def calibrate(self, duration: int = 10) -> int:
        """
        Calibrate the noise threshold by measuring the ambient noise floor.

        Measures RMS for `duration` seconds and sets the threshold to
        2x the average (to account for normal background noise).

        Args:
            duration: Seconds to measure.

        Returns:
            The new threshold value.
        """
        logger.info(f"Calibrating ambient noise floor for {duration}s...")
        readings: list[float] = []

        for _ in range(duration):
            read_result = self._read_rms()
            if read_result is not None:
                readings.append(read_result)
            time.sleep(1)

        if readings:
            avg = sum(readings) / len(readings)
            self._threshold = max(100, int(avg * 2))
            logger.info(
                f"Calibration complete — avg floor: {avg:.0f}, "
                f"new threshold: {self._threshold}"
            )
        else:
            logger.warning("Calibration failed — no readings. Using default threshold.")

        return self._threshold

    def close(self) -> None:
        """Clean up audio resources."""
        stream, audio = self._stream, self._audio
        self._stream = self._audio = None
        self._reset_observations()
        if stream is not None:
            try:
                stream.stop_stream()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        if audio is not None:
            try:
                audio.terminate()
            except Exception:
                pass
        self._publish_audio_health("unavailable")


class _ReportLog:
    """Per-endpoint local diagnostics. Never gate a request on log state."""

    def __init__(self, label: str, *, quiet: bool = False):
        self.label = label
        self.summary_level = logging.DEBUG if quiet else logging.INFO
        self.succeeded = 0
        self.failures = 0
        self.summary_at = time.monotonic() + 60

    def record(self, success: bool) -> None:
        now = time.monotonic()
        if success:
            self.succeeded += 1
            if self.failures:
                logger.info("Ambient %s recovered after %d failures", self.label, self.failures)
                self.failures = 0
        else:
            self.failures += 1
            if self.failures == 1:
                logger.warning("Ambient %s report failed", self.label)

        if now >= self.summary_at:
            if self.succeeded:
                logger.log(
                    self.summary_level, "Ambient %s reports delivered: %d", self.label, self.succeeded
                )
                self.succeeded = 0
            if self.failures > 1:
                logger.warning("Ambient %s consecutive failures: %d", self.label, self.failures)
            self.summary_at = now + 60


def _activity_outcome(response: httpx.Response, requested: str) -> dict:
    """Distinguish mode admission from HTTP delivery and fusion observation."""
    outcome = {"activity_outcome": "unknown_receipt"}
    try:
        receipt = response.json()
    except ValueError:
        return outcome
    if (
        not isinstance(receipt, dict) or receipt.get("status") != "ok"
        or receipt.get("source") != "audio_ml" or receipt.get("reported_mode") != requested
    ):
        return outcome
    for field in ("fusion_submitted", "included_in_fusion", "fusion_eligible_at_submission"):
        if isinstance(receipt.get(field), bool):
            outcome[field] = receipt[field]
    disposition = receipt.get("semantic_disposition")
    if disposition in ("abstaining", "rejected"):
        outcome["activity_outcome"] = disposition
    elif disposition == "accepted" and receipt.get("reason") not in (None, "legacy_engine"):
        accepted = (
            receipt.get("reason") == "accepted"
            and receipt.get("accepted_mode") == requested
            and receipt.get("semantic_mode") == requested
            and receipt.get("authoritative_mode") == requested
        )
        outcome["activity_outcome"] = "accepted" if accepted else "not_applied"
    return outcome


def run_monitor(
    server_url: str,
    classifier_enabled: bool = False,
    shadow_mode: bool = True,
    classifier_gate: Optional[ClassifierGate] = None,
    stop_event: Optional[threading.Event] = None,
    heartbeat: Optional[Callable[[], None]] = None,
) -> None:
    """
    Monitor ambient noise and report classifier evidence to the server.

    Args:
        server_url: Base URL of the Home Hub backend.
        classifier_enabled: Whether to run YAMNet classifier.
        shadow_mode: If True, log ML results but don't act on them.
        classifier_gate: Shared authority-controlled desired/actual classifier state.
        stop_event: Optional threading event for clean shutdown (set by supervisor).
        heartbeat: Optional supervisor liveness pulse, called once per loop
            iteration so a hung-but-alive thread (e.g. wedged on a mic read) is
            detectable.
    """
    monitor = AmbientMonitor(
        classifier_enabled=classifier_enabled,
        shadow_mode=shadow_mode,
        classifier_gate=classifier_gate,
    )
    base_url = server_url.rstrip("/")
    activity_endpoint = f"{base_url}/api/automation/activity"
    ml_endpoint = f"{base_url}/api/learning/audio-decision"

    if monitor._init_audio():
        # Calibration reads share the same disposal/backoff path.
        monitor.calibrate(duration=5)

    _stop = stop_event or threading.Event()
    client = httpx.Client(timeout=5.0)

    mode_label = "shadow" if shadow_mode else "active"
    classifier_label = (
        f"YAMNet ({mode_label})" if classifier_enabled else "disabled"
    )
    logger.info(
        "Ambient monitor started — threshold: %d, classifier: %s, "
        "reporting to %s",
        monitor.threshold,
        classifier_label,
        activity_endpoint,
    )

    activity_log = _ReportLog("activity")
    decision_log = _ReportLog("audio decision", quiet=shadow_mode)

    # Shadow logging throttle state
    last_logged_class: Optional[str] = None
    last_logged_mode_signal: Optional[str] = None
    last_log_time: float = 0.0

    try:
        while not _stop.is_set():
            if heartbeat is not None:
                heartbeat()
            # RMS quiet edges are telemetry only. Active YAMNet mode signals
            # use /activity, where the engine can observe them before arbitration.
            stage("audio")
            started = time.monotonic()
            rms_result = monitor.check()
            remaining = max(0.0, POLL_INTERVAL - (time.monotonic() - started))

            # ── YAMNet classification ──────────────────────────
            if classifier_enabled:
                stage("classify")
                ml_result = monitor.classify_scene()
                if ml_result is not None:
                    mode_signal = ml_result["mode_signal"]

                    # Determine what mode the ML would set
                    ml_mode = None
                    if mode_signal == "social":
                        ml_mode = "social"
                    elif mode_signal == "quiet":
                        ml_mode = "idle"
                    elif mode_signal == "watching":
                        ml_mode = "watching"

                    # Determine what RMS would say right now
                    rms_would_say = None
                    if rms_result == "social":
                        rms_would_say = "social"
                    elif rms_result == "quiet":
                        rms_would_say = "idle"

                    outcome = {"activity_outcome": "shadow" if shadow_mode else "no_signal"}
                    if not shadow_mode and ml_mode is not None:
                        try:
                            stage("http")
                            resp = client.post(
                                activity_endpoint,
                                json={
                                    "mode": ml_mode,
                                    "source": "audio_ml",
                                    "detected_at": datetime.now().isoformat(),
                                    "factors": _build_audio_factors(rms_result, ml_result),
                                },
                            )
                            resp.raise_for_status()
                        except httpx.HTTPError:
                            activity_log.record(False)
                            outcome = {"activity_outcome": "delivery_failed"}
                        else:
                            activity_log.record(True)
                            outcome = _activity_outcome(resp, ml_mode)

                    # Log ML decision — throttled in shadow mode
                    # (log on class change, mode signal, or every 30s)
                    now_log = time.time()
                    class_changed = ml_result["top_class"] != last_logged_class
                    interval_elapsed = (now_log - last_log_time) >= SHADOW_LOG_INTERVAL
                    mode_signal_changed = (
                        mode_signal is not None
                        and mode_signal != last_logged_mode_signal
                    )
                    should_log = (
                        not shadow_mode
                        or class_changed
                        or mode_signal_changed
                        or interval_elapsed
                    )

                    if should_log:
                        last_logged_class = ml_result["top_class"]
                        last_logged_mode_signal = mode_signal
                        last_log_time = now_log
                        try:
                            stage("http")
                            resp = client.post(
                                ml_endpoint,
                                json={
                                    "predicted_mode": ml_mode or ml_result["top_class"],
                                    "confidence": ml_result["confidence"],
                                    "applied": outcome["activity_outcome"] == "accepted",
                                    "factors": {
                                        **outcome,
                                        "top_class": ml_result["top_class"],
                                        "all_scores": ml_result["all_scores"],
                                        "raw_yamnet_top5": ml_result["raw_yamnet_top5"],
                                        "inference_ms": ml_result["inference_ms"],
                                        "rms_would_say": rms_would_say,
                                        "rms_avg": (
                                            round(monitor._last_avg_rms, 1)
                                            if monitor._last_avg_rms is not None
                                            else None
                                        ),
                                        "mode_signal": mode_signal,
                                        "shadow_mode": shadow_mode,
                                    },
                                },
                            )
                            resp.raise_for_status()
                        except httpx.HTTPError:
                            decision_log.record(False)
                        else:
                            decision_log.record(True)

            _stop.wait(remaining)

    except KeyboardInterrupt:
        logger.info("Ambient monitor stopped")
    finally:
        client.close()
        monitor.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Home Hub Ambient Noise Monitor")
    parser.add_argument(
        "--server",
        default="http://localhost:8000",
        help="Home Hub server URL (default: http://localhost:8000)",
    )
    parser.add_argument(
        "--classifier",
        action="store_true",
        help="Enable YAMNet audio scene classifier",
    )
    parser.add_argument(
        "--shadow",
        action="store_true",
        default=True,
        help="Run classifier in shadow mode (log only, don't act). Default.",
    )
    parser.add_argument(
        "--active",
        action="store_true",
        help="Run classifier in active mode (ML drives mode changes)",
    )
    args = parser.parse_args()

    shadow = not args.active
    run_monitor(
        server_url=args.server,
        classifier_enabled=args.classifier,
        shadow_mode=shadow,
    )
