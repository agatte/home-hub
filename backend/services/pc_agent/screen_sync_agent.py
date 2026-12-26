"""
Screen Sync Agent — standalone desktop process.

Runs on the user's desktop. Captures the dominant color of the primary
screen every 2.5 seconds and POSTs it to the Home Hub backend on the laptop.
The backend gates application by current automation mode (only gaming /
watching modes apply). The agent also reports immediate foreground-media
evidence so sticky Watching can hold the last media color after a tab switch.

Mirror mode: a single color sampled from the whole-screen center crop is
POSTed and the backend mirrors it to every screen-sync target lamp (L2 +
L5). Dual-region was tried first (left half → L2, right half → L5) but
abandoned because the disagreement created eye strain at close viewing
distance — see the lighting-curator INDEX for the documented anti-pattern.

Usage:
    python -m backend.services.pc_agent.screen_sync_agent
    python -m backend.services.pc_agent.screen_sync_agent --server http://192.168.86.30:8000

Autostart on Windows:
    Create a Task Scheduler task that runs at user logon. Action:
        python.exe -m backend.services.pc_agent.screen_sync_agent --server http://192.168.86.30:8000
    Set "Run whether user is logged on or not" off (it needs the user session
    to capture the screen). Set "Hidden" on so it stays out of the way.
"""
import argparse
import asyncio
import colorsys
import ctypes
import ctypes.wintypes
import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, NamedTuple, Optional

import httpx
import mss
import numpy as np
import psutil

from backend.services.pc_agent.content_brightness_shadow import ContentSignal
from backend.services.pc_agent.watchdog import stage, wait_for_backoff as _wait_for_backoff
from backend.services.pc_agent.desk_palette import (
    Highlight, ValheimFlame, desk_accents, desk_palette, fire_palette, highlight_palette, valheim_flame,
)
from backend.services.pc_agent.game_list import MEDIA_PROCESSES, get_game_processes
from backend.services.pc_agent.windows_media_session import (
    WindowsMediaSessionProbe,
    browser_title_looks_like_video,
)

try:
    from sklearn.cluster import MiniBatchKMeans
    _HAS_KMEANS = True
except ImportError:
    _HAS_KMEANS = False

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("home_hub.screen_sync_agent")

CAPTURE_INTERVAL = 2.5  # seconds between color+luma posts
PRE_SAMPLE_LEAD = 0.5  # seconds before a scheduled color capture

# Phase 2 — Rust damage detection. The loop ticks faster than the color
# cadence so it can catch Rust's brief red damage vignette; color/luma still
# only computes (the expensive k-means) every CAPTURE_INTERVAL off the same
# grab. The vignette score = edge-redness minus center-redness (a red flash
# concentrated at the screen edges = getting hit, vs. fire/sunset which redden
# the whole frame). Posted only above a cheap floor + throttled; the backend
# holds the real, runtime-tunable damage threshold + the flinch/cooldown logic.
DAMAGE_TICK = 0.2                  # 5 Hz base loop
DAMAGE_POST_FLOOR = 16            # agent-side cheap pre-filter (backend gates for real)
DAMAGE_POST_MIN_INTERVAL = 0.25  # ≤4 damage posts/sec
LOG_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "home-hub" / "logs"
PID_FILE = LOG_DIR / "screen_sync_agent.pid"
_MEDIA_SESSION_PROBE = WindowsMediaSessionProbe()

# Sticky-cluster tuning. K-means reassigns cluster labels each fit, so two
# near-tied clusters can trade the "best" slot frame-to-frame and produce
# cycling output even though the scene is stable. The picker remembers its
# prior winner and biases toward any current cluster close to it; that keeps
# the chosen color pinned through busy scenes while still letting real color
# changes break through.
_STICKY_DISTANCE: float = 60.0       # Euclidean RGB distance — centers within this are "same color"
_STICKY_SCORE_MARGIN: float = 0.08   # new best must beat prior by this delta to switch
_STICKY_STALENESS_SEC: float = 10.0  # treat as fresh start after this long idle

# Representative-color tuning. Saturation alone must not let a tiny UI accent
# repaint the room. Chromatic clusters compete against the prevalence of the
# frame's neutral/dark composition; prevalence leads the chromatic score and a
# small ownership margin prevents borderline accents from winning on noise.
_COLOR_SATURATION_GATE: float = 0.15
_COLOR_VALUE_MIN: float = 0.12
_MIN_COLOR_CLUSTER_PREVALENCE: float = 0.03
_COLOR_SUPPORT_DISTANCE: float = 50.0
_COLOR_PREVALENCE_WEIGHT: float = 0.65
_COLOR_SATURATION_WEIGHT: float = 0.25
_COLOR_LUMA_BALANCE_WEIGHT: float = 0.10
_NEUTRAL_SATURATION_GATE: float = 0.20
_NEUTRAL_PREVALENCE_WEIGHT: float = 0.55
_COLOR_OWNERSHIP_MARGIN: float = 0.03
_COLOR_RELEASE_MARGIN: float = 0.03


class StickyClusterPicker:
    """Sticky representative-color picker with prevalence-aware chroma gating.

    K-means still uses 8 groups so meaningful scene colors remain separable,
    but color ownership now depends on how much of the sampled frame actually
    carries chroma. Tiny saturated UI/video accents cannot beat a predominantly
    neutral or dark composition merely by being vivid. Once the frame is
    meaningfully chromatic, cluster prevalence leads the score and sticky bias
    preserves stability across near-tied frames.
    """

    def __init__(self) -> None:
        # np.ndarray once populated; None before the first frame.
        self.last_center: Any = None
        self.last_picked_at: float = 0.0

    def pick(self, pixels: "np.ndarray") -> tuple[int, int, int]:
        """Pick a representative color via prevalence-aware K-means.

        Chromatic clusters are scored with prevalence as the dominant term,
        then saturation and luminance balance, and must beat the competing
        neutral/dark prevalence by a small ownership margin. Sticky bias only
        operates after chromatic ownership is earned. Otherwise the picker
        returns a population-weighted neutral center and releases prior vivid
        color.
        """
        now = time.time()
        prior = self.last_center
        if prior is not None and now - self.last_picked_at > _STICKY_STALENESS_SEC:
            prior = None

        # Keep enough clusters to separate meaningful scene colors, but seed
        # deterministically so identical frames cannot change merely because
        # k-means started from different centroids on the next 2.5s sample.
        kmeans = MiniBatchKMeans(
            n_clusters=8, batch_size=100, n_init=1, random_state=0
        )  # type: ignore[arg-type]
        kmeans.fit(pixels)

        centers = kmeans.cluster_centers_
        counts = np.bincount(kmeans.labels_, minlength=len(centers)).astype(np.float64)
        total = float(counts.sum())
        prevalence = counts / total if total else np.zeros(len(centers), dtype=float)

        cluster_rows: list[tuple[Any, float, float, float, bool]] = []
        neutral: list[tuple[float, Any]] = []
        neutral_share = 0.0
        for center, share in zip(centers, prevalence):
            r, g, b = center / 255.0
            _h, s, v = colorsys.rgb_to_hsv(r, g, b)
            chromatic = s > _COLOR_SATURATION_GATE and v > _COLOR_VALUE_MIN
            cluster_rows.append((center, float(share), s, v, chromatic))

            # Black/dark pixels are conservative even when sensor noise gives
            # them artificial HSV saturation. Low-saturation clusters preserve
            # genuine white/gray/soft-neutral page composition.
            if s <= _NEUTRAL_SATURATION_GATE or v <= _COLOR_VALUE_MIN:
                weight = float(share)
                neutral.append((weight, center))
                neutral_share += weight

        # K-means can split one broad scene color into several nearby centroids.
        # Score each candidate by the combined prevalence of chromatic centers
        # in its local RGB neighborhood so representative support does not
        # depend on arbitrary centroid fragmentation.
        scored: list[tuple[float, Any]] = []
        for center, _share, s, v, chromatic in cluster_rows:
            if not chromatic:
                continue
            support_share = sum(
                other_share
                for other_center, other_share, _os, _ov, other_chromatic in cluster_rows
                if other_chromatic
                and float(np.linalg.norm(other_center - center)) <= _COLOR_SUPPORT_DISTANCE
            )
            if support_share < _MIN_COLOR_CLUSTER_PREVALENCE:
                continue
            score = (
                support_share * _COLOR_PREVALENCE_WEIGHT
                + s * _COLOR_SATURATION_WEIGHT
                + (1.0 - abs(v - 0.5)) * _COLOR_LUMA_BALANCE_WEIGHT
            )
            scored.append((score, center))

        chosen: Any = None
        scored.sort(key=lambda t: t[0], reverse=True)
        if scored:
            best_score, best_center = scored[0]
            neutral_score = neutral_share * _NEUTRAL_PREVALENCE_WEIGHT
            prior_score: Optional[float] = None
            prior_center: Any = None
            prior_is_supported = False
            if prior is not None:
                prior_score, prior_center = min(
                    scored, key=lambda t: float(np.linalg.norm(t[1] - prior))
                )
                prior_is_supported = (
                    float(np.linalg.norm(prior_center - prior)) < _STICKY_DISTANCE
                )

            dominance = best_score - neutral_score
            color_owns = (
                not neutral
                or dominance > _COLOR_OWNERSHIP_MARGIN
                or (
                    prior_is_supported
                    and dominance > -_COLOR_RELEASE_MARGIN
                )
            )
            if color_owns:
                if (
                    prior_is_supported
                    and prior_score is not None
                    and best_score - prior_score < _STICKY_SCORE_MARGIN
                ):
                    chosen = prior_center

                if chosen is None:
                    chosen = best_center

        if chosen is None and neutral:
            neutral_weight = sum(weight for weight, _center in neutral)
            if neutral_weight > 0.0:
                chosen = sum(
                    (weight * center for weight, center in neutral),
                    start=np.zeros(3, dtype=np.float64),
                ) / neutral_weight

        if chosen is None:
            largest = int(np.argmax(counts))
            chosen = centers[largest]

        self.last_center = chosen
        self.last_picked_at = now

        return (int(chosen[0]), int(chosen[1]), int(chosen[2]))


# Module-level singleton picker (was a per-region dict under the abandoned
# dual-region scheme). One picker is enough now that the full screen is
# sampled as a single region.
_PICKER = StickyClusterPicker()


def _pick_dominant_average(pixels: "np.ndarray") -> tuple[int, int, int]:
    """Fallback: simple arithmetic mean of all pixels."""
    mean = pixels.mean(axis=0)
    return (int(mean[0]), int(mean[1]), int(mean[2]))


_mutex_handle = None


def _acquire_singleton_lock() -> bool:
    """Ensure only one instance runs using a Windows named mutex (kernel-level atomic)."""
    global _mutex_handle
    if sys.platform == "win32":
        import ctypes
        _mutex_handle = ctypes.windll.kernel32.CreateMutexW(None, True, "HomeHub_ScreenSyncAgent")
        last_error = ctypes.windll.kernel32.GetLastError()
        # ERROR_ALREADY_EXISTS = 183
        if last_error == 183:
            ctypes.windll.kernel32.CloseHandle(_mutex_handle)
            _mutex_handle = None
            return False
        return True
    # Unix fallback: fcntl file lock
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    try:
        _mutex_handle = open(PID_FILE, "w")  # noqa: SIM115
        import fcntl
        fcntl.flock(_mutex_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _mutex_handle.write(str(os.getpid()))
        _mutex_handle.flush()
        return True
    except (OSError, IOError):
        if _mutex_handle:
            _mutex_handle.close()
            _mutex_handle = None
        return False


def _foreground_snapshot_is_media(
    process_name: Optional[str],
    window_title: Optional[str],
    browser_playback_status: str = "unavailable",
) -> Optional[bool]:
    """Return immediate media intent for an already-captured foreground.

    ``None`` means the foreground looks like browser video but the OS playback
    probe could not resolve it. That preserves the backend's compatibility
    path instead of turning missing probe support into authoritative "not media".
    """
    if process_name in MEDIA_PROCESSES:
        return True
    if not browser_title_looks_like_video(process_name, window_title):
        return False
    if browser_playback_status in {"unavailable", "ambiguous"}:
        return None
    return browser_playback_status == "playing"


def _foreground_media_active() -> Optional[bool]:
    """Read foreground media intent without inheriting activity-mode dwell.

    ``None`` means the foreground identity could not be determined, allowing
    the backend to preserve compatibility/fail open rather than freezing sync
    because of a transient Win32/process-inspection failure.
    """
    if sys.platform != "win32":
        return None
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        if not hwnd:
            return False

        length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        ctypes.windll.user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value or ""

        pid = ctypes.wintypes.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            process_name = psutil.Process(pid.value).name().lower()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            return None
        playback_status = _MEDIA_SESSION_PROBE.browser_playback_status(
            process_name,
            title,
        )
        return _foreground_snapshot_is_media(process_name, title, playback_status)
    except Exception:
        return None


def _desk_window():
    """Short-lived local handle, process and bounds for matching a capture."""
    if sys.platform != "win32":
        return None
    try:
        api = ctypes.windll.user32
        hwnd = api.GetForegroundWindow()
        bounds = ctypes.wintypes.RECT()
        pid = ctypes.wintypes.DWORD()
        if not hwnd or not api.GetWindowRect(hwnd, ctypes.byref(bounds)):
            return None
        if not api.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)):
            return None
        process = psutil.Process(pid.value).name().lower()
        length = api.GetWindowTextLengthW(hwnd)
        title = ctypes.create_unicode_buffer(length + 1)
        if api.GetWindowTextW(hwnd, title, length + 1) != length or api.GetForegroundWindow() != hwnd:
            return None
        return (hwnd, pid.value, process, bounds.left, bounds.top, bounds.right, bounds.bottom, title.value)
    except (OSError, psutil.Error, AttributeError):
        return None


class _FireHold(NamedTuple):
    body: ValheimFlame
    expires: float


class _DeskCandidate(NamedTuple):
    window: tuple
    color: Optional[Highlight]
    flame: Optional[ValheimFlame]
    expires: float
    fire: Optional[_FireHold] = None

    def confirmed_fire(self, previous, color_match, captured_at):
        if self.flame is None or previous.flame is None:
            return None
        if self.color is not None and previous.color is not None and not color_match:
            # A separate item can win one accent sample. Keep only an existing
            # hold, without renewal, if all three strong flame outlines agree.
            if (self.fire is not None and captured_at + CAPTURE_INTERVAL <= self.fire.expires
                    and self.flame.same_strong_shape(previous.flame)
                    and self.fire.body.same_strong_shape(self.flame)
                    and self.fire.body.same_strong_shape(previous.flame)
                    and self.flame.shape.accent_inside != previous.flame.shape.accent_inside):
                return self.fire
            return None
        # Two hot samples enter. Only a strong regular observation can renew
        # an established fire, never a preview or a string of dim objects.
        if self.flame.hot and (previous.flame.hot or self.fire is not None):
            return _FireHold(self.flame, captured_at + 3 * CAPTURE_INTERVAL)
        if self.fire is not None and time.monotonic() < self.fire.expires:
            return self.fire
        return None


def _desk_activity(process, media):
    if media is True:
        return "watching"
    if media is False and process in get_game_processes():
        return "gaming"
    return None


def _desk_bounds(window, monitor, w, h):
    _, _, _, left, top, right, bottom, _ = window
    x, y = monitor["left"], monitor["top"]
    x0, x1 = max(0, left - x), min(w, right - x)
    y0, y1 = max(0, top - y), min(h, bottom - y)
    if x1 - x0 < w * .75 or y1 - y0 < h * .65:
        return None
    return x0, x1, y0, y1


def _desk_candidate(window, activity, picture, expires, previous):
    edges, color = desk_accents(picture)
    flame = valheim_flame(picture, accent=color) if activity == "gaming" and window[2] == "valheim.exe" else None
    # Process-local equality check for same-handle tab changes. Never keep a
    # title, a picture or an OS media session in the candidate.
    key = window[:7] + (activity, hash(window[-1]))
    hold = None
    if (previous is not None and previous.window == key and previous.fire is not None
            and flame is not None and previous.fire.body.same_body(flame)
            and time.monotonic() < previous.expires):
        hold = previous.fire
    return edges, _DeskCandidate(key, color, flame, expires, hold)


def _attach_desk_frame(payload, window, sct, arr, *, previous=None, captured_at=None):
    # Reject a switch during capture/classification or a game on a different
    # display. Never turn a background game's hold into a sample of chat.
    if window is None or window != _desk_window():
        return
    activity = _desk_activity(window[2], payload["foreground_media"])
    if activity is None:
        return
    bounds = _desk_bounds(window, sct.monitors[1], arr.shape[1], arr.shape[0])
    if bounds is None:
        return
    x0, x1, y0, y1 = bounds
    picture = arr[y0:y1, x0:x1]
    bands = desk_palette(picture)
    if not bands:
        return
    if captured_at is None:
        captured_at = time.monotonic()
    edges, candidate = _desk_candidate(
        window, activity, picture, captured_at + 2 * CAPTURE_INTERVAL, previous,
    )
    frame = {"activity": activity, "bands": bands}
    if edges is not None:
        frame["edges"] = edges

    fire = None
    if previous is not None and previous.window == candidate.window and time.monotonic() < previous.expires:
        color = candidate.color
        matches = color is not None and previous.color is not None and color.matches(previous.color)
        fire = candidate.confirmed_fire(previous, matches, captured_at)
        if fire is not None:
            frame.update(bands=fire_palette(bands), valheim_fire=True)
        elif matches:
            rgb = tuple((a + b + 1) // 2 for a, b in zip(previous.color.rgb, color.rgb))
            frame["bands"] = highlight_palette(bands, rgb)
        if frame["bands"] != bands:
            frame["highlight"] = True
    if window == _desk_window():
        payload["desk_frame"] = frame
        return candidate._replace(fire=fire)


def _build_color_payload(
    rgb: tuple[int, int, int], luma: int, *, window=None,
) -> dict[str, Any]:
    """The title participates only in local equality and playback checks."""
    if window is None:
        media = _foreground_media_active()
    else:
        process, title = window[2], window[-1]
        try:
            status = _MEDIA_SESSION_PROBE.browser_playback_status(process, title)
            media = _foreground_snapshot_is_media(process, title, status)
        except Exception:
            media = None
    return {
        "source": "desktop",
        "r": rgb[0], "g": rgb[1], "b": rgb[2],
        "luma": luma,
        "foreground_media": media,
    }


def _overlay_bounds():
    """Look up just our pinned panel, without enumerating desktop windows."""
    if sys.platform != "win32":
        return None
    api = ctypes.windll.user32
    handle = api.FindWindowW(None, "HomeHub Desk Monitor")
    if not handle or not api.IsWindowVisible(handle):
        return None
    rect = ctypes.wintypes.RECT()
    if not api.GetWindowRect(handle, ctypes.byref(rect)):
        raise OSError("Cannot locate desk monitor")
    return rect.left, rect.top, rect.right, rect.bottom


def _without_overlay(frame, monitor, bounds):
    """Replace HUD pixels with adjacent scene pixels before *any* sampler runs."""
    if bounds is None:
        return frame
    left, top, right, bottom = bounds
    h, w = frame.shape[:2]
    x, y = monitor["left"], monitor["top"]
    x0, y0 = max(0, left - x), max(0, top - y)
    x1, y1 = min(w, right - x), min(h, bottom - y)
    if x0 >= x1 or y0 >= y1:
        return frame
    if x1 >= w or x1 - x0 > w // 2 or y1 - y0 > h // 2:
        return None
    # Keep the original monitor coordinates for matching the foreground window.
    # Use the same rows to retain sky/ground bands and avoid artificial black bars.
    result = frame.copy()
    width = min(x1 - x0, w - x1)
    cols = x1 + np.arange(x1 - x0)[::-1] % width
    result[y0:y1, x0:x1] = frame[y0:y1, cols]
    return result


class _PreviewProbe(WindowsMediaSessionProbe):
    """Do not prime the normal playback cache or wait on a slow player."""

    @staticmethod
    async def _read_sessions():
        try:
            return await asyncio.wait_for(WindowsMediaSessionProbe._read_sessions(), timeout=.08)
        except Exception:
            return []


def _rgb_view(shot):
    """Read MSS's owned BGRA buffer as RGB without packing a second image."""
    pixels = np.frombuffer(memoryview(shot.raw).toreadonly(), dtype=np.uint8)
    return pixels.reshape(shot.height, shot.width, 4)[:, :, 2::-1]


def _pre_sample(sct, stop, due, previous):
    window = _desk_window()
    if window is None:
        return
    monitor = sct.monitors[1]
    bounds = _desk_bounds(window, monitor, monitor["width"], monitor["height"])
    if bounds is None:
        return
    process, title = window[2], window[-1]
    status = _PreviewProbe().browser_playback_status(process, title)
    activity = _desk_activity(process, _foreground_snapshot_is_media(process, title, status))
    if activity is None:
        return

    remaining = due - PRE_SAMPLE_LEAD - time.monotonic()
    if remaining > 0 and stop.wait(remaining):
        return
    x0, x1, y0, y1 = bounds
    region = dict(left=monitor["left"] + x0, top=monitor["top"] + y0, width=x1 - x0, height=y1 - y0)
    overlay = _overlay_bounds()
    if window != _desk_window() or stop.is_set():
        return
    captured_at = time.monotonic()
    if due - captured_at < PRE_SAMPLE_LEAD - .05:
        return  # A late preview would turn one short flash into a pair.
    shot = sct.grab(region)
    if (overlay != _overlay_bounds() or window != _desk_window()
            or due - time.monotonic() < PRE_SAMPLE_LEAD - .1):
        return
    if (shot.width, shot.height) != (x1 - x0, y1 - y0):
        return
    picture = _without_overlay(_rgb_view(shot), region, overlay)
    if picture is None or not desk_palette(picture):
        return
    _, candidate = _desk_candidate(window, activity, picture, captured_at + 2 * PRE_SAMPLE_LEAD, previous)
    if candidate.fire is not None:
        # A preview cannot refresh the evidence behind a prior accepted post.
        candidate = candidate._replace(expires=min(candidate.expires, previous.expires))
    if time.monotonic() < due:
        return candidate


def _wait_for_desk_sample(sct, stop, previous):
    """Spend part of the existing wait on one local, foreground-only sample."""
    now = time.monotonic()
    delay = CAPTURE_INTERVAL
    if previous is not None and previous.window[2] == "valheim.exe" and previous.window[-2] == "gaming":
        # Only a successfully posted regular sample reaches this wait. Its
        # expiry is stamped two intervals from capture, so the next sample
        # is due one interval before expiry. Do not move that expiry or
        # catch up after a stall. Leave at least two seconds after the reply.
        delay = max(2.0, previous.expires - CAPTURE_INTERVAL - now)
    due = now + delay
    if stop.wait(delay - PRE_SAMPLE_LEAD - .1) or stop.is_set():
        return
    try:
        candidate = _pre_sample(sct, stop, due, previous)
    except Exception:
        candidate = None  # No stale fallback, no logging or retry of private inputs.
    remaining = due - time.monotonic()
    if remaining > 0 and not stop.is_set():
        stop.wait(remaining)
    return candidate


def _grab_array(sct: "mss.mss") -> Optional["np.ndarray"]:
    """Grab the primary monitor as an ``(h, w, 3)`` uint8 RGB array.

    Takes an existing ``mss`` instance so the fast loop reuses one grabber
    instead of constructing one per tick. Returns None on failure."""
    try:
        before = _overlay_bounds()
        shot = sct.grab(sct.monitors[1])
        if before != _overlay_bounds():
            return None  # Skip a frame spanning show, move or close.
        return _without_overlay(_rgb_view(shot), sct.monitors[1], before)
    except Exception as e:
        logger.error(f"Screen grab error: {e}")
        return None


def compute_vignette_score(arr: "np.ndarray") -> float:
    """Edge-concentrated redness score — high when a red flash hugs the screen
    edges (Rust's damage vignette) but not the center (fire/sunset redden the
    whole frame). Score = mean edge redness − mean center redness, ≥0.

    ``redness(px) = max(0, R − max(G, B))``. The array is strided to ~quarter
    resolution first (the vignette is a coarse spatial feature) so this stays
    cheap at 5 Hz."""
    a = arr[::4, ::4].astype(np.int16)
    h, w = a.shape[:2]
    if h < 8 or w < 8:
        return 0.0
    redness = np.clip(a[:, :, 0] - np.maximum(a[:, :, 1], a[:, :, 2]), 0, 255)
    by, bx = max(1, int(h * 0.12)), max(1, int(w * 0.12))
    edge = np.concatenate([
        redness[:by, :].ravel(), redness[-by:, :].ravel(),
        redness[by:-by, :bx].ravel(), redness[by:-by, -bx:].ravel(),
    ])
    center = redness[int(h * 0.3):int(h * 0.7), int(w * 0.3):int(w * 0.7)]
    edge_red = float(edge.mean()) if edge.size else 0.0
    center_red = float(center.mean()) if center.size else 0.0
    return max(0.0, edge_red - center_red)


def _color_luma_from_array(
    arr: "np.ndarray",
) -> Optional[tuple[tuple[int, int, int], int]]:
    """Dominant color (sticky-k-means) + scene luma (Rec.601 frame mean) from
    a grabbed array. Center 60% crop, strided to a ~50×30 grid. Returns
    ``((r, g, b), luma)`` or None."""
    h, w = arr.shape[:2]
    crop = arr[
        int(h * 0.20):int(h * 0.80):max(1, h // 30),
        int(w * 0.20):int(w * 0.80):max(1, w // 50),
    ]
    pixels = crop.reshape(-1, 3).astype(np.float32)
    if pixels.shape[0] == 0:
        return None
    scene_mean = pixels.mean(axis=0)
    luma = int(max(0, min(255,
        0.299 * scene_mean[0] + 0.587 * scene_mean[1] + 0.114 * scene_mean[2]
    )))
    if _HAS_KMEANS and pixels.shape[0] >= 8:
        rgb = _PICKER.pick(pixels)
    else:
        rgb = _pick_dominant_average(pixels)
    return rgb, luma


def _publish_content_shadow(arr, media, signal, captured_at=None, captured_wall=None):
    """Reuse capture; shadow failure must not interrupt color posts."""
    try:
        h, w = arr.shape[:2]
        pixels = arr[::max(1, h // 30), ::max(1, w // 50)].reshape(-1, 3)
        signal.publish(pixels, media,
                       time.monotonic() if captured_at is None else captured_at,
                       time.time() if captured_wall is None else captured_wall)
    except Exception:
        signal.invalidate()
        logger.debug("Content shadow unavailable", exc_info=True)


def capture_dominant_color() -> Optional[tuple[tuple[int, int, int], int]]:
    """Back-compat one-shot: grab + dominant color + luma. Used by tests and
    any caller that wants a single sample; the live agent loop uses the split
    grab/compute helpers so one grab feeds both the color and damage paths."""
    try:
        with mss.mss() as sct:
            arr = _grab_array(sct)
        return _color_luma_from_array(arr) if arr is not None else None
    except Exception as e:
        logger.error(f"Screen capture error: {e}")
        return None


def run_agent(
    server_url: str,
    stop_event: Optional[threading.Event] = None,
    heartbeat: Optional[Callable[[], None]] = None,
    content_signal: Optional[ContentSignal] = None,
) -> None:
    """
    Main loop — capture, POST, sleep, repeat. Backs off on HTTP errors.

    Args:
        server_url: Base URL of the Home Hub backend.
        stop_event: Optional threading event for clean shutdown (set by supervisor).
        heartbeat: Optional supervisor liveness pulse, called once per loop
            iteration so a hung-but-alive thread (e.g. wedged screen grab) is
            detectable.
    """
    color_endpoint = f"{server_url.rstrip('/')}/api/automation/screen-color"
    event_endpoint = f"{server_url.rstrip('/')}/api/automation/rust-event"
    backoff = 1

    _stop = stop_event or threading.Event()
    client = httpx.Client(timeout=5.0)

    logger.info(f"Screen Sync Agent started — color→{color_endpoint}, damage→{event_endpoint}")

    last_color = 0.0
    last_highlight = None
    last_damage_post = 0.0
    # The fast 5Hz damage loop only runs while we're actually in a Rust
    # session — we learn that from the `profile: "rust"` field the screen-color
    # response returns. Outside Rust, one eligible local sample can fit
    # inside the regular wait. Network traffic stays on the color cadence.
    rust_active = False
    # One reusable grabber for the fast loop (don't reconstruct mss per tick).
    sct = mss.mss()
    try:
        while not _stop.is_set():
            if heartbeat is not None:
                heartbeat()
            try:
                now = time.monotonic()
                remaining = last_color + CAPTURE_INTERVAL - now
                need_color = remaining <= 0
                if need_color:
                    # Two consecutive color samples, never one flash or a stale match.
                    previous = last_highlight
                    last_highlight = None
                # Reuse one of Rust's existing 5 Hz grabs. No extra wait,
                # capture or damage calculation on the fast path.
                rust_sample = rust_active and abs(remaining - PRE_SAMPLE_LEAD) < DAMAGE_TICK / 2
                if rust_active or need_color:
                    window = _desk_window() if need_color or rust_sample else None
                    captured_wall = time.time()
                    stage("grab")
                    arr = _grab_array(sct)
                else:
                    arr = None

                if rust_sample:
                    last_highlight = None
                if (rust_active or need_color) and arr is None and content_signal is not None:
                    content_signal.invalidate()
                if arr is not None:
                    stage("compute")
                    # Damage path — only while Rust is active. Cheap edge-
                    # vignette score, posted above the floor + throttled; the
                    # backend holds the real threshold + flinch logic.
                    if rust_active:
                        score = compute_vignette_score(arr)
                        if (score >= DAMAGE_POST_FLOOR
                                and now - last_damage_post >= DAMAGE_POST_MIN_INTERVAL):
                            last_damage_post = now
                            if not need_color and not rust_sample:
                                arr = None  # Only the score is needed during the request.
                            try:
                                stage("event_http")
                                client.post(event_endpoint,
                                            json={"type": "damage", "score": round(score, 1)})
                            except httpx.HTTPError as e:
                                logger.debug(f"Failed to post rust-event: {e}")
                        if rust_sample and window is not None and window[2] == "rustclient.exe":
                            try:
                                sample = _attach_desk_frame(
                                    {"foreground_media": False}, window, sct, arr, captured_at=now,
                                )
                                if sample is not None:
                                    last_highlight = sample._replace(expires=now + 2 * PRE_SAMPLE_LEAD)
                            except Exception:
                                last_highlight = None

                    # Color + luma — every CAPTURE_INTERVAL, off the same grab.
                    # The response tells us whether the Rust profile is live,
                    # which gates the fast loop above.
                    if need_color:
                        last_color = now
                        stage("color")
                        cl = _color_luma_from_array(arr)
                        if cl is None and content_signal is not None:
                            content_signal.invalidate()
                        if cl is not None:
                            rgb, luma = cl
                            stage("media")
                            payload = _build_color_payload(rgb, luma, window=window)
                            candidate = None
                            sampled_at = time.monotonic()
                            if sampled_at - now < CAPTURE_INTERVAL:
                                try:
                                    candidate = _attach_desk_frame(
                                        payload, window, sct, arr,
                                        previous=previous, captured_at=now,
                                    )
                                except Exception:
                                    # Optional enrichment must never break the existing feed.
                                    logger.debug("Desk palette unavailable")
                            if content_signal is not None:
                                _publish_content_shadow(
                                    arr, payload["foreground_media"], content_signal,
                                    now, captured_wall,
                                )
                            # The RGB view keeps the full capture alive until released.
                            arr = None
                            try:
                                if "desk_frame" in payload:
                                    # A slow final focus read can exhaust either sample's lifetime.
                                    expires = now + CAPTURE_INTERVAL
                                    desk = payload["desk_frame"]
                                    if previous is not None and (desk.get("highlight") or desk.get("valheim_fire")):
                                        expires = min(expires, previous.expires)
                                        if candidate.fire is not None and not candidate.flame.hot:
                                            expires = min(expires, candidate.fire.expires)
                                    if window != _desk_window() or time.monotonic() >= expires:
                                        payload.pop("desk_frame")
                                stage("color_http")
                                resp = client.post(
                                    color_endpoint, json=payload
                                )
                                resp.raise_for_status()
                                if "desk_frame" in payload:
                                    last_highlight = candidate
                                backoff = 1
                                try:
                                    rust_active = resp.json().get("profile") == "rust"
                                except (ValueError, AttributeError):
                                    rust_active = False
                            except httpx.HTTPError as e:
                                logger.warning(f"Failed to report color: {e}")
                                backoff = min(backoff * 2, 60)

                arr = window = None
                if backoff != 1:
                    _wait_for_backoff(_stop, backoff, heartbeat)
                elif rust_active:
                    _stop.wait(DAMAGE_TICK)
                else:
                    last_highlight = _wait_for_desk_sample(sct, _stop, last_highlight)

            except KeyboardInterrupt:
                logger.info("Screen sync agent stopped")
                break
            except Exception as e:
                if content_signal is not None:
                    content_signal.invalidate()
                logger.error(f"Unexpected error: {e}", exc_info=True)
                _wait_for_backoff(_stop, backoff, heartbeat)
                backoff = min(backoff * 2, 60)
    finally:
        client.close()
        try:
            sct.close()
        except Exception:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Home Hub Screen Sync Agent")
    parser.add_argument(
        "--server",
        default="http://localhost:8000",
        help="Home Hub server URL (default: http://localhost:8000)",
    )
    args = parser.parse_args()

    if not _acquire_singleton_lock():
        sys.exit(0)

    run_agent(args.server)
