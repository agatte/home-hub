"""
Screen sync service — color receiver for bedroom lamps.

The capture loop lives in a desktop pc_agent (`screen_sync_agent.py`). This
service receives RGB colors via `POST /api/automation/screen-color`, smooths
them with an exponential moving average, and applies them to one or more
Hue lights. The mode gate (gaming / watching only) lives in the route
handler — by the time `apply_color` is called, the gate has already passed.

Multi-light support: generic gaming resolves each target from the canonical
period-specific gaming state and bounds it with the existing fixture cap;
ordinary samples only refresh ownership. A qualified Desk edge can gently
tint the two warm support lamps without changing power. Watching keeps independent per-light
EMA state and mirror dispatch (currently L2 + L5); per-light caps, sat boost,
and luma compensation differentiate its on-bridge state so the clear-housing
L5 doesn't blow out next to the diffused-shade L2. (Dual-region — L2 ← left
half, L5 ← right —
was tried and abandoned 2026-05-12 night for eye strain at close viewing
distance; see lighting-curator INDEX for the documented anti-pattern.)

`LaptopLoopbackCapture` is an opt-in escape hatch for the rare case of
plugging the laptop into a TV. It runs the same screen capture loop but
in-process on the laptop and POSTs to its own localhost endpoint, so it
goes through the same wire format as the desktop agent. Disabled by default.
"""
from backend.services.desk_visual_comfort import DESK_WATCHING_FILL
import asyncio
import base64
import colorsys
import json
import logging
import os
import inspect
from contextvars import ContextVar
from functools import wraps
from pathlib import Path
import sys
import time
from copy import copy
from datetime import datetime, timezone
from typing import Any, Callable, Optional

import httpx

from backend.services.lighting_transition_boundary import LightingTransitionBoundary

from backend.services.automation_constants import SCREEN_SYNC_FRESH_SECONDS
from backend.services.color_utils import (
    DEFAULT_LUMA_COMP,
    DEFAULT_SAT_BOOST,
    PER_LIGHT_LUMA_COMP,
    PER_LIGHT_SAT_BOOST,
    rgb_to_hue_hsb,
)
from backend.services.light_state_calculator import (
    ALL_LIGHT_IDS,
    get_fixture_comfort_brightness_ceiling,
    get_functional_weather_multiplier,
    lux_to_multiplier,
    resolve_activity_state,
)

logger = logging.getLogger("home_hub.screen_sync")

# Throttle for screen_sync → event_logger writes (closes audit syncfight-3:
# synced colors otherwise bypass the logger and never reach light_adjustments /
# analytics). One row per light per interval so the ~2.5s capture cadence
# doesn't flood the table — ~720 rows/hr/light at 5s, negligible vs retention.
SCREEN_SYNC_LOG_INTERVAL_S = 5.0

# Laptop loopback posts at roughly this cadence. Keep persistent delivery
# failures visible without turning a localhost/API outage into a warning every
# frame.
LOOPBACK_DELIVERY_LOG_INTERVAL_S = 60.0

PORTAL_HELPER_STATES = {
    "awaiting_permission",
    "permission_denied",
    "portal_unavailable",
    "helper_failed",
    "streaming",
}


class PortalCaptureError(RuntimeError):
    """A bounded, non-content-bearing portal capture failure."""

    def __init__(self, state: str, message: str) -> None:
        super().__init__(message)
        self.state = state


class _PortalCaptureProcess:
    """Own the system-Python portal helper and its line-delimited protocol."""

    def __init__(self) -> None:
        self._process: Optional[asyncio.subprocess.Process] = None
        self._stderr_task: Optional[asyncio.Task] = None
        self._stderr_tail = ""

    @staticmethod
    def _environment() -> dict[str, str]:
        env = os.environ.copy()
        uid = os.getuid()
        runtime_dir = env.get("XDG_RUNTIME_DIR") or f"/run/user/{uid}"
        env.setdefault("XDG_RUNTIME_DIR", runtime_dir)
        env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={runtime_dir}/bus")
        env.setdefault("WAYLAND_DISPLAY", "wayland-0")
        env.setdefault("DISPLAY", ":0")
        return env

    async def start(self) -> None:
        helper = Path(__file__).with_name("portal_screen_capture_helper.py")
        try:
            self._process = await asyncio.create_subprocess_exec(
                "/usr/bin/python3",
                "-u",
                str(helper),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=self._environment(),
                start_new_session=True,
            )
        except Exception as error:
            raise PortalCaptureError(
                "helper_failed", f"portal helper failed to start: {error}",
            ) from error
        self._stderr_task = asyncio.create_task(self._drain_stderr())

    async def _drain_stderr(self) -> None:
        if self._process is None or self._process.stderr is None:
            return
        while line := await self._process.stderr.readline():
            text = line.decode("utf-8", errors="replace").strip()
            if text:
                self._stderr_tail = text[-500:]

    async def read_message(self) -> dict[str, object]:
        if self._process is None or self._process.stdout is None:
            raise PortalCaptureError("helper_failed", "portal helper is not running")
        line = await self._process.stdout.readline()
        if not line:
            return_code = await self._process.wait()
            detail = self._stderr_tail or f"exit code {return_code}"
            raise PortalCaptureError(
                "helper_failed", f"portal helper exited unexpectedly: {detail}",
            )
        return _parse_portal_message(line)

    async def stop(self) -> None:
        process = self._process
        if process is not None and process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
        if self._stderr_task is not None:
            try:
                await self._stderr_task
            except asyncio.CancelledError:
                pass
        self._stderr_task = None
        self._process = None


def _parse_portal_message(line: bytes) -> dict[str, object]:
    """Validate one non-sensitive NDJSON message from the portal helper."""
    if len(line) > 8192:
        raise PortalCaptureError("helper_failed", "portal helper message was too large")
    try:
        message = json.loads(line)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PortalCaptureError(
            "helper_failed", "portal helper emitted invalid JSON",
        ) from error
    if not isinstance(message, dict):
        raise PortalCaptureError("helper_failed", "portal helper message was not an object")
    kind = message.get("type")
    if kind == "state":
        state = message.get("state")
        if state not in PORTAL_HELPER_STATES:
            raise PortalCaptureError("helper_failed", "portal helper emitted invalid state")
        error = message.get("error")
        if error is not None and not isinstance(error, str):
            raise PortalCaptureError("helper_failed", "portal helper emitted invalid error")
        return {"type": "state", "state": state, "error": error}
    if kind == "frame":
        width = message.get("width")
        height = message.get("height")
        stride = message.get("stride")
        data = message.get("data")
        if (
            type(width) is not int
            or type(height) is not int
            or type(stride) is not int
            or not 1 <= width <= 64
            or not 1 <= height <= 64
            or not width * 3 <= stride <= width * 3 + 16
            or not isinstance(data, str)
        ):
            raise PortalCaptureError("helper_failed", "portal helper emitted invalid frame")
        try:
            raw = base64.b64decode(data, validate=True)
        except (ValueError, base64.binascii.Error) as error:
            raise PortalCaptureError(
                "helper_failed", "portal helper emitted invalid frame data",
            ) from error
        if len(raw) != height * stride:
            raise PortalCaptureError(
                "helper_failed", "portal helper emitted inconsistent frame data",
            )
        pixels = [
            (raw[offset], raw[offset + 1], raw[offset + 2])
            for y in range(height)
            for offset in range(y * stride, y * stride + width * 3, 3)
        ]
        return {"type": "frame", "pixels": pixels}
    raise PortalCaptureError("helper_failed", "portal helper emitted unknown message type")


# Per-(mode, light_id) max brightness clamps for the synced lamps.
# Gaming caps bound the canonical base for fixture safety; watching stays
# subtle so mirrored projected content doesn't wash the image.
# L5's clear housing reads ~1.3× brighter than L2's fabric shade, so its
# caps are stepped down to keep it in a peripheral role.
MODE_MAX_BRIGHTNESS: dict[tuple[str, str], int] = {
    ("gaming",   "2"): 240,
    ("watching", "2"):  80,
    ("gaming",   "5"):  75,   # Clear seeded-glass housing reads ~2× brighter
                              # than L2's fabric shade at the same numeric bri.
                              # Cap is now backed up by per-light luma
                              # compensation (see PER_LIGHT_LUMA_COMP below) —
                              # the cap handles peak amplitude, luma comp handles
                              # the hue-perception punch that cap alone can't fix.
                              # 60→75 2026-06-02 (curator): headroom for vivid
                              # blue frames to lift the accent in a blinds-closed
                              # day; 90 is the hard glare ceiling — do NOT exceed.
    ("watching", "5"):  50,
}
DEFAULT_MAX_BRIGHTNESS = 80
MIN_BRIGHTNESS = 15

# Time-period-specific overrides of MODE_MAX_BRIGHTNESS. When a `(mode, period,
# light_id)` key is present, it wins over the flat `(mode, light_id)` lookup.
# Day values fall through to the flat table (the caps above are tuned against
# bright daylight ambient). Evening/night/late_night drop progressively to
# stay proportional to the dimming room — see the
# gamingEveningBothLamps.JPEG anti-pattern photo in the curator INDEX for
# what time-period-unaware caps look like in practice.
MODE_MAX_BRIGHTNESS_PERIOD: dict[tuple[str, str, str], int] = {
    # L2 (fabric shade) — curator-proposed ratios ~1.2× the per-period static
    # baseline (150/140/110) give the sync headroom to pop on bright content
    # without becoming the room's dominant visual element.
    ("gaming", "evening",    "2"): 170,
    ("gaming", "night",      "2"): 125,
    ("gaming", "late_night", "2"):  95,
    # L5 (clear seeded glass) — Stage-2 2026-05-31 (curator agent a976374):
    # caps RAISED above the lowered static resting floor (90/75/65/50) so
    # screen-sync can LIFT L5 on vivid frames instead of dragging it below its
    # resting state (the prior 50/35/25 caps sat 2-3x UNDER the static base =
    # the "dim colors" complaint, audit syncfight-2). Rec.601 luma comp still
    # scales warm/green frames down, so the lift mainly benefits low-luma blue
    # gaming content. Evening cap (95) intentionally exceeds day (flat 60): an
    # accent should read MORE present in a dark room than in daylight.
    ("gaming", "evening",    "5"):  80,
    ("gaming", "night",      "5"):  55,
    ("gaming", "late_night", "5"):  35,
}

# Per-(mode, light_id) minimum brightness. Gaming stays visible even on
# dark scenes; watching allows dim bias lighting.
MODE_MIN_BRIGHTNESS: dict[tuple[str, str], int] = {
    # L2 (fabric shade) carries the ROOM-brightness load — it throws diffuse
    # light, unlike L5's clear point-source. 130→150 2026-06-02 (curator): the
    # single highest-value lever for the "bedroom dim while gaming" complaint.
    ("gaming", "2"): 150,
    ("gaming", "5"):  40,    # Lower than L5's static baseline so dark scenes
                             # can actually dim L5's visible bulb instead of
                             # holding it bright on a black frame. Paired with
                             # the perceptual luma compensation, this widens
                             # L5's usable dynamic range without raising the cap.
                             # 25→40 2026-06-02 (curator): lift the clear-pendant
                             # accent off "dim spark"; modest because raising a
                             # point source adds glare, not room light.
}

# Time-period overrides for floors — same pattern as the cap override table.
# Only late_night L2 is shipped today: the L2 cap collapses to 130 at
# late_night (matching the existing floor), so without a matching floor drop
# the dynamic range becomes a single point. 110 lets late-night dark scenes
# actually dim L2 toward its late_night static baseline.
# Desk-watching needs a small dark-frame floor so videos remain comfortable
# at the monitor without turning projector/bed watching into working mode.
MODE_ZONE_MIN_BRIGHTNESS: dict[tuple[str, str, str, str], int] = {
    ("watching", "desk", "night",      "2"): 30,
    ("watching", "desk", "late_night", "2"): 25,
    ("watching", "desk", "night",      "5"): 18,
    ("watching", "desk", "late_night", "5"): 14,
}

MODE_MIN_BRIGHTNESS_PERIOD: dict[tuple[str, str, str], int] = {
    ("gaming", "evening", "2"): 125,
    ("gaming", "night", "2"): 85,
    ("gaming", "late_night", "2"): 65,
    ("gaming", "evening", "5"): 35,
    ("gaming", "night", "5"): 28,
    ("gaming", "late_night", "5"): 20,
    # Day-specific floors 2026-06-02 (curator): blinds-closed "day" is the dim
    # complaint case the day-only caps wrongly assume is bright. L2 carries the
    # room light; L5 gets a slightly-more-present accent than a bright-sun day.
    ("gaming", "day", "2"): 150,
    ("gaming", "day", "5"): 45,
}

# PER_LIGHT_SAT_BOOST, PER_LIGHT_LUMA_COMP, and the underlying conversion
# now live in ``color_utils`` so the LoL champion color service shares the
# same tuning. The imports at the top of this module pull them in.

# Zone- and posture-aware brightness overrides, keyed by light_id so each
# lamp can have its own projector-safe cap when reclining in bed.
# Lookup prefers the most specific match: (mode, zone, posture, light_id) →
# (mode, zone, light_id) → MODE_MAX_BRIGHTNESS[(mode, light_id)] → default.
#
# Desktop Bed supplies location only. Explicitly selected Bed limits
# can only lower that lamp's existing Watching cap. A default-filled
# settings row without selection metadata cannot imply a preference.
#
# Provisional projector-safe envelope for Watching when there is no explicit
# Desk authority. These are the historical #154 calibration starting bounds,
# not final accepted room tuning. Losing Desk must fail darker; Bed/Couch and
# unknown-not-Desk therefore share this bounded evening/night envelope until
# real-room projector validation resolves final values. The cap is applied as a
# hard ceiling after ambient scaling and again after EMA smoothing.
WATCHING_PROJECTOR_CAP: dict[tuple[str, str], int] = {
    ("evening", "2"): 40,
    ("evening", "5"): 22,
    ("night", "2"): 30,
    ("night", "5"): 18,
    ("late_night", "2"): 25,
    ("late_night", "5"): 15,
}
WATCHING_PROJECTOR_FLOOR: dict[tuple[str, str], int] = {
    ("evening", "2"): 15,
    ("evening", "5"): 10,
    ("night", "2"): 10,
    ("night", "5"): 8,
    ("late_night", "2"): 8,
    ("late_night", "5"): 6,
}

MODE_ZONE_MAX_BRIGHTNESS: dict[tuple[str, ...], int] = {
    ("watching", "desk", "day",        "2"): 180,
    ("watching", "desk", "evening",    "2"): 140,
    ("watching", "desk", "night",      "2"): 110,
    ("watching", "desk", "late_night", "2"):  80,
    ("watching", "desk",            "2"): 120,
    ("watching", "bed", "reclined", "2"):  25,
    ("watching", "bed", "upright",  "2"):  60,
    ("watching", "bed", "reclined", "5"):  20,
    ("watching", "bed", "upright",  "5"):  50,
}

# Desktop daytime Watching needs a useful diffuse room-light anchor before
# lux/weather adaptation. The generic Watching/day L2 baseline (70) is tuned
# for projector/general use and is too dim at the monitor even after a normal
# dark-room lift. L5 deliberately keeps its separate glare-limited baseline.
WATCHING_DAYLIGHT_DESK_L2_BASE = 120


# ---------------------------------------------------------------------------
# Rust profile — luma-driven brightness on a fixed ember color
# ---------------------------------------------------------------------------
# The Rust gaming profile holds a fixed warm ember on L2 and drives its
# BRIGHTNESS from the screen's whole-frame luminance, so the room dims when
# Rust goes dark (deliberately pitch-black nights) and lifts on bright day
# scenes. Color is intentionally NOT screen-driven — Rust has no coherent
# ambient color, so the dominant-color picker latched onto on-screen noise.
#
# Ember hue/sat are kept in lock-step with GAME_LIGHT_PROFILES["rust"] L2 in
# light_state_calculator.py so the resting engine base and the synced color
# match (no hue jump when sync starts/stops).
RUST_EMBER_HUE = 6000
RUST_EMBER_SAT = 200

# Per-light, per-period (floor, cap) brightness envelope under the Rust profile.
# "Dim hard at night" (user choice 2026-06-08): pitch-black Rust drops the lamp
# to its floor; a bright daytime scene lifts it toward the cap. Floors step down
# through the evening so a dark scene at midnight is genuinely dim.
#
# BOTH bedroom lamps are luma-driven (2026-06-08 live fix): L5 was originally a
# *static* ember spark, but live it towered over an L2 that dims with the screen
# (the curator-predicted glare-pop). Making L5 track luma at a subordinate
# envelope (~50-55% of L2) keeps the two proportional — L5 dims alongside L2 and
# never becomes the brightest desk element. L5's clear seeded-glass housing
# reads sharper than L2's fabric shade, so its caps stay well below L2's.
RUST_BRI_ENVELOPE: dict[str, dict[str, tuple[int, int]]] = {
    # evening/night/late_night lifted ~10-15% on 2026-06-08 ("a tad dim" at
    # 9:45pm live feedback) — eases the floor+cap without abandoning the
    # dim-hard-at-night intent. Day untouched (already bright).
    "2": {  # L2 — diffuse fabric shade, the room-light primary
        "day":        (60, 200),
        "evening":    (50, 182),
        "night":      (43, 162),
        "late_night": (27, 120),
    },
    "5": {  # L5 — clear-housing accent, subordinate, dims with L2
        "day":        (32, 105),
        "evening":    (29, 97),
        "night":      (23, 84),
        "late_night": (16, 58),
    },
}
# Screen-luma input window mapped onto the envelope. Rust daytime scenes read
# ~100-150; the pitch-black night floor is ~5-15. Below RUST_LUMA_DARK → floor,
# above RUST_LUMA_BRIGHT → cap, linear between.
RUST_LUMA_DARK = 12
RUST_LUMA_BRIGHT = 135


def _leased_frame(method):
    """Retain the boundary through write acknowledgement and ownership publish."""
    signature = inspect.signature(method)

    @wraps(method)
    async def guarded(self, *args, **kwargs):
        final_guard = kwargs.pop("final_guard", None)
        watching_ceiling = kwargs.pop("watching_ceiling", None)
        incoming_lease = kwargs.pop("authority_lease", None)
        sequence = kwargs.pop("frame_sequence", None)
        desk_neutral_page = kwargs.pop("desk_neutral_page", False)
        physical_acceptance = kwargs.pop("physical_acceptance", None)
        desk_ct_claim_current = kwargs.pop("desk_ct_claim_current", None)
        gaming_comfort = kwargs.pop("gaming_comfort", None)
        if gaming_comfort is not None and (
            physical_acceptance is None or physical_acceptance.lux is None
            or gaming_comfort[0] is not physical_acceptance.lux[1]
        ):
            gaming_comfort = None
        bound = signature.bind(self, *args, **kwargs)
        bound.apply_defaults()
        light_id = bound.arguments["light_id"]
        if light_id not in self._targets:
            return False
        desk_ct = (method.__name__ == "apply_watching_daylight"
                      and bound.arguments.get("period") in DESK_WATCHING_FILL)
        if (desk_ct and self._authority_validator is not None
            and (physical_acceptance is None or not callable(desk_ct_claim_current))):
            return False
        edge = bound.arguments.get("desk_edge")
        if edge is not None and (
            type(edge) is not tuple or len(edge) != 3
            or any(type(channel) is not int or not 0 <= channel <= 255 for channel in edge)
            or light_id not in {"2", "5"} or bound.arguments["source"] != "desktop"
            or bound.arguments["zone"] != "desk" or desk_neutral_page
            or bound.arguments["period"] not in {"day", "evening", "night", "late_night"}
            or (method.__name__ == "apply_color" and bound.arguments["mode"] != "gaming")
            or physical_acceptance is None or not callable(final_guard)
            or not callable(desk_ct_claim_current)
        ):
            return False
        if sequence is None:
            self.invalidate_pending_frames([light_id])
            sequence = self._frame_sequence_by_light[light_id]
        elif self._frame_sequence_by_light.get(light_id) != sequence:
            return False
        mode = bound.arguments.get("mode", "watching" if method.__name__ == "apply_watching_daylight" else "gaming")
        source = bound.arguments.get("source", "desktop")
        authority = self._transition_boundary.authority
        lease = incoming_lease or authority.issue("screen_sync", [light_id])
        accepted_at = self._frame_clock()

        async def apply_locked():
            cap_receipt = None

            def eligible():
                nonlocal cap_receipt
                if not (
                    not lease.intent_only and authority.valid(lease)
                    and self._frame_sequence_by_light.get(light_id) == sequence
                    and 0 <= self._frame_clock() - accepted_at < SCREEN_SYNC_FRESH_SECONDS
                    and (self._authority_validator is None or self._authority_validator(lease, light_id, mode, source))
                    and (final_guard is None or final_guard())
                    and (edge is None or desk_ct_claim_current())
                    and (physical_acceptance is None or physical_acceptance.current())
                ):
                    return False
                if watching_ceiling is not None and eligible.brightness is not None:
                    cap, cap_receipt, cutoff = watching_ceiling(light_id, eligible.brightness)
                    if eligible.brightness > cap:
                        return False
                    # Never renew or mutate the original physical evidence.
                    # Carry the earlier strict cutoff into the raw commit.
                    if physical_acceptance is not None:
                        cap_receipt = copy(physical_acceptance)
                    if cap_receipt is not None:
                        prior = cap_receipt.conflict_not_after
                        cap_receipt.conflict_not_after = cutoff if prior is None else min(prior, cutoff)
                        return cap_receipt.current()
                return True

            eligible.brightness = None
            if not eligible():
                return False

            if physical_acceptance is not None:
                authority.bind_source_gate(physical_acceptance.source_context)

            def accept_publication():
                # A current projector cap cannot replace the original Desk
                # receipt, renew its deadline or authorize a brighter target.
                guard = cap_receipt if cap_receipt is not None else physical_acceptance
                if guard is not None:
                    return guard.commit(authority, lease, light_id, None, False)
                with authority.publication_gate():
                    return True if authority._valid_raw(lease) else None

            if physical_acceptance is not None or watching_ceiling is not None:
                eligible.accept_publication = accept_publication

            # Only the native worker can prove that a failed call never
            # reached the bridge. Other adapters are uncertain on entry.
            if mode == "watching":
                from backend.services.hue_service import HueService

                hue = self._hue
                native = (
                    type(hue) is HueService and hue._transition_boundary is self._transition_boundary
                    and getattr(hue.set_light, "__func__", None) is HueService.set_light
                    and getattr(hue._safe_call, "__func__", None) is HueService._safe_call
                )
                if native:
                    eligible.dispatched = False

            # Native Watching frames have a second, on-loop acceptance
            # after worker preflight. A pause or newer frame can still
            # revoke the whole pending request before any bridge mutation.
            if physical_acceptance is not None or mode == "watching":
                consumed = False

                def accept():
                    nonlocal consumed
                    if consumed or self._frame_sequence_by_light.get(light_id) != sequence:
                        return None
                    consumed = True
                    receipt = accept_publication()
                    eligible.dispatched = receipt is not None
                    return receipt

                eligible.accept_command = accept

            def refresh_lease():
                nonlocal lease
                lease = authority.issue("screen_sync_ack", [light_id])

            desk_target_guard = desk_ct_claim_current if desk_ct or edge is not None else None
            token = self._frame_guard.set((
                eligible, refresh_lease, method.__name__, desk_neutral_page,
                gaming_comfort, desk_target_guard,
            ))
            try:
                return await method(self, *args, **kwargs)
            finally:
                self._frame_guard.reset(token)

        if self._transition_boundary.held_by_current_task:
            return await apply_locked()
        async with self._transition_boundary.serialized():
            return await apply_locked()
    return guarded


class _WatchingRestore:
    """Recheck the static offer on-loop, then commit the original physical guard."""

    restore_watching = True

    def __init__(self, guard, eligible):
        self._guard = guard
        self._eligible = eligible
        self.source_context = guard.source_context

    def current(self):
        return self._eligible() and self._guard.current()

    def commit(self, authority, lease, light_id, state, protect):
        if self._eligible():
            return self._guard.commit(authority, lease, light_id, state, protect)
        return None


class ScreenSyncService:
    """
    Receives RGB colors from any source and applies them to one or more Hue lights.

    The class holds per-light smoothing state in dicts keyed by light id, so
    successive `apply_color` calls for a given light produce smooth
    transitions without sharing EMA state across lamps. Status fields
    (`last_color_at`, `last_source`) report the most recent write across all
    targets and back the `/api/automation/screen-sync/status` endpoint.
    """

    def __init__(
        self,
        hue_service,
        target_light_ids: Optional[list[str]] = None,
        transition_boundary=None,
    ) -> None:
        self._hue = hue_service
        self._transition_boundary = transition_boundary or LightingTransitionBoundary(hue_service)
        self._authority_validator = None
        self._cancelled_write_notifier = None
        self._forget_static_target = None
        self._frame_clock = time.monotonic
        self._frame_sequence_by_light: dict[str, int] = {}
        self._frame_guard: ContextVar = ContextVar("screen_sync_final_guard", default=None)
        targets = list(target_light_ids) if target_light_ids else ["2"]
        if not targets:
            targets = ["2"]
        self._targets: list[str] = targets
        # First target is the legacy "primary" — exposed for callers
        # (automation_engine, telemetry) that still read a single id.
        self._target_light = self._targets[0]

        # Smoothing — per-light EMA state. α=0.4 absorbs 40% of each new
        # target per frame; with 2.5s captures, ~75% convergence after 5s
        # (3 frames). Higher reacts faster to scene cuts but lets per-frame
        # picker noise through more.
        self._smoothing_alpha: float = 0.4
        self._last_hue: dict[str, float] = {lid: 0.0 for lid in self._targets}
        self._last_sat: dict[str, float] = {lid: 0.0 for lid in self._targets}
        self._last_bri: dict[str, float] = {lid: 0.0 for lid in self._targets}
        self._last_sent_state: dict[str, dict[str, int]] = {}
        # A projector handback belongs only to lamps used in this Watching session.
        self._watching_owner: tuple[int, str] | None = None
        # Exact accepted target, opaque marker for an uncertain write, or
        # None after replacement. Session membership keeps the projector limit.
        self._watching_video_lamps: dict[str, object | None] = {}
        # Bind smoothing continuity to an actual accepted bedroom video target.
        self._watching_color_context: dict[
            str, tuple[dict[str, int], str | None, str | None, dict[str, float]]
        ] = {}
        self._desk_page_source_by_light: dict[str, str] = {}
        self._desk_ct_guard_by_light: dict[str, Any] = {}
        # Identity ties power-free replay and color history to the exact ACK.
        self._desk_edge_targets: dict[str, dict[str, int]] = {}
        # Daytime desktop Watching is brightness-only: keep a separate CT+bri
        # deadband so the first evening/night HSB frame is never suppressed by
        # a stale daytime state.
        self._last_daylight_state: dict[str, dict[str, int]] = {}
        # AutomationEngine is the sole Gaming composer.  Keep detached target
        # copies so a later screen frame cannot reconstruct an old generic
        # profile after a schedule or game change.
        self._accepted_gaming_targets: dict[str, dict[str, Any]] = {}

        # Status tracking — retain the legacy global most-recent write plus
        # per-source and per-light timestamps. The target list is a capability
        # set (desktop uses L2/L5; laptop can use L1/L3/L4), so bridge ownership
        # must be derived from the lights that actually received fresh frames.
        self._last_color_at: Optional[datetime] = None
        self._last_source: Optional[str] = None
        self._last_color_at_by_source: dict[str, datetime] = {}
        self._last_color_at_by_light: dict[str, datetime] = {}
        self._last_frame_kind_by_light: dict[str, tuple[str, str | None]] = {}
        # Rejected non-media foreground frames refresh a short ownership hold.
        # This lets sticky Watching preserve the last valid media color without
        # pretending a rejected webpage frame was an accepted screen color.
        # Source+light keys keep desktop bedroom ownership isolated from laptop
        # living-room sync. The same freshness window provides agent-failure
        # recovery: if hold refreshes stop, normal automation reclaims the lamp.
        self._hold_refreshed_at: dict[tuple[str, str], datetime] = {}

        # Runtime overrides for specific (mode, zone, posture, light_id) caps —
        # settings page writes through this dict, persisted in app_settings.
        self._cap_overrides: dict[tuple[str, str, str, str], int] = {}

        # Event logger for throttled screen_sync write logging (syncfight-3).
        # Wired post-construction via set_event_logger (the EventLogger is
        # built later in bootstrap). None => no logging. _last_log_at throttles
        # to one row per light per SCREEN_SYNC_LOG_INTERVAL_S.
        self._event_logger = None
        self._last_log_at: dict[str, datetime] = {}

        # Runtime-tunable Rust profile knobs (seeded from the module defaults).
        # Live-adjustable via PUT /api/automation/rust-lighting + persisted in
        # app_settings, so "a tad dimmer/brighter" tweaks apply instantly with
        # no redeploy. apply_rust_brightness reads these, not the constants.
        self._rust_envelope: dict[str, dict[str, list[int]]] = {
            lid: {period: list(fc) for period, fc in periods.items()}
            for lid, periods in RUST_BRI_ENVELOPE.items()
        }
        self._rust_ember_hue: int = RUST_EMBER_HUE
        self._rust_ember_sat: int = RUST_EMBER_SAT
        self._rust_luma_dark: int = RUST_LUMA_DARK
        self._rust_luma_bright: int = RUST_LUMA_BRIGHT

    def set_cap_override(
        self,
        mode: str,
        zone: str,
        posture: str,
        cap: int,
        light_id: str = "2",
    ) -> None:
        """Set a runtime override for a (mode, zone, posture, light_id) cap.

        light_id defaults to "2" so existing watching-posture slider call
        sites (which target the projector-safe L2 cap) keep working unchanged.
        """
        self._cap_overrides[(mode, zone, posture, light_id)] = int(cap)

    def get_cap(
        self,
        mode: str,
        light_id: str,
        zone: Optional[str],
        posture: Optional[str],
        period: Optional[str] = None,
        lux_multiplier: float = 1.0,
        weather_condition: Optional[str] = None,
    ) -> int:
        """Resolve the screen-sync cap for the given context.

        Lookup order: runtime override 4-tuple → MODE_ZONE_MAX_BRIGHTNESS
        4-tuple (mode, zone, posture, light_id) → MODE_ZONE_MAX_BRIGHTNESS
        4-tuple (mode, zone, period, light_id) → MODE_ZONE_MAX_BRIGHTNESS
        3-tuple (mode, zone, light_id) → MODE_MAX_BRIGHTNESS_PERIOD
        (mode, period, light_id) → MODE_MAX_BRIGHTNESS[(mode, light_id)]
        → default.

        Zone/posture overrides retain their normal precedence, but evening/night
        Watching without explicit Desk authority gets an additional hard
        projector ceiling. Lower contextual/runtime caps are preserved; no
        ambient multiplier may lift the result above that ceiling.

        Ambient envelope lift: for ``mode`` in ``_AMBIENT_LIFT_MODES``
        (gaming + watching) during day/evening, the resolved cap is scaled by
        ``lux_multiplier * get_functional_weather_multiplier(mode, period,
        weather_condition)`` (cloudy 1.10×, rain 1.15×, etc.) — see
        ``_scale_for_ambient``. L5 is excluded from the lift (glare-prone clear
        housing keeps its static per-period caps); only L2's fabric shade,
        the room-light lever, tracks ambient.
        """
        projector_cap = (
            WATCHING_PROJECTOR_CAP.get((period, light_id))
            if mode == "watching" and zone != "desk" and period is not None
            else None
        )

        # Only actual choices are installed as overrides. Without posture,
        # preserve the lower limit, even for a value equal to a factory default.
        bed_limit = (
            self._selected_bed_limit(light_id)
            if mode == "watching" and zone == "bed" and posture is None else None
        )

        def bounded(value: int, raw_cap: Optional[int] = None) -> int:
            result = min(value, bed_limit) if bed_limit is not None else value
            if projector_cap is not None:
                result = min(result, projector_cap)
                # Non-Desk projector mode is fail-darker: ambient compensation
                # may not lift an already-lower contextual/runtime ceiling.
                if raw_cap is not None:
                    result = min(result, raw_cap)
            comfort_cap = get_fixture_comfort_brightness_ceiling(
                light_id, mode, period, zone,
            )
            if comfort_cap is not None:
                result = min(result, comfort_cap)
            return result

        cap = None
        if zone is not None and posture is not None:
            key = (mode, zone, posture, light_id)
            cap = self._cap_overrides.get(key)
            if cap is None:
                cap = MODE_ZONE_MAX_BRIGHTNESS.get(key)
        if cap is None and zone is not None and period is not None:
            cap = MODE_ZONE_MAX_BRIGHTNESS.get((mode, zone, period, light_id))
        if cap is None and zone is not None:
            cap = MODE_ZONE_MAX_BRIGHTNESS.get((mode, zone, light_id))
        if cap is None and period is not None:
            cap = MODE_MAX_BRIGHTNESS_PERIOD.get((mode, period, light_id))
        if cap is None:
            cap = MODE_MAX_BRIGHTNESS.get((mode, light_id), DEFAULT_MAX_BRIGHTNESS)
        return bounded(self._scale_for_ambient(
            cap, mode, period, lux_multiplier, weather_condition, light_id,
        ), cap)

    def get_floor(
        self,
        mode: str,
        light_id: str,
        zone: Optional[str] = None,
        posture: Optional[str] = None,
        period: Optional[str] = None,
        lux_multiplier: float = 1.0,
        weather_condition: Optional[str] = None,
    ) -> int:
        """Resolve the brightness floor for the given context.

        Lookup order: MODE_MIN_BRIGHTNESS_PERIOD (mode, period, light_id) →
        MODE_MIN_BRIGHTNESS (mode, light_id) → MIN_BRIGHTNESS default.

        Subject to the same ambient lift as ``get_cap`` (gaming + watching,
        day/evening, L2 only) — the floor lifting is the main eye-comfort
        payoff: dark content no longer drags L2 down to fabric-shade dimness
        when the bedroom itself is dark.
        """
        if mode == "watching" and zone != "desk" and period is not None:
            projector_floor = WATCHING_PROJECTOR_FLOOR.get((period, light_id))
            if projector_floor is not None:
                resolved_cap = self.get_cap(
                    mode, light_id, zone, posture, period,
                    lux_multiplier, weather_condition,
                )
                return min(projector_floor, resolved_cap)

        if zone is not None and period is not None:
            floor = MODE_ZONE_MIN_BRIGHTNESS.get((mode, zone, period, light_id))
            if floor is not None:
                return self._scale_for_ambient(
                    floor, mode, period, lux_multiplier, weather_condition,
                    light_id,
                )
        if period is not None:
            floor = MODE_MIN_BRIGHTNESS_PERIOD.get((mode, period, light_id))
            if floor is not None:
                return self._scale_for_ambient(
                    floor, mode, period, lux_multiplier, weather_condition,
                    light_id,
                )
        base = MODE_MIN_BRIGHTNESS.get((mode, light_id), MIN_BRIGHTNESS)
        return self._scale_for_ambient(
            base, mode, period, lux_multiplier, weather_condition, light_id,
        )

    # Modes whose screen-sync envelope tracks ambient lux + weather. Both
    # gaming and watching run in the dim bedroom and the user's stated intent
    # is "brighter when the room is dark" during day/evening gloom. Night and
    # late_night deliberately stay on their darker envelopes even when the
    # bedroom lux sensor reports a dark room.
    _AMBIENT_LIFT_MODES: frozenset[str] = frozenset({"gaming", "watching"})

    # Lights EXCLUDED from the ambient lift. L5 (clear seeded-glass pendant) is
    # a glare-prone point source, NOT a room-light lever — that's L2's job (the
    # diffuse fabric shade). Lifting L5 adds glare, not room light, so it keeps
    # its deliberate per-period caps (evening 95 / night 80) untouched. This
    # also closes a latent day-path gap: the L5 day cap was raised 60→75 on
    # 2026-06-02, so the old 75 × 1.40 = 105 lift exceeded L5's 90 glare ceiling
    # (build 4adce9f). See [[feedback_clear_housing_perceptual_luma]] + this
    # session's "L2 carries the room light" curator reframe.
    _AMBIENT_LIFT_EXCLUDE_LIGHTS: frozenset[str] = frozenset({"5"})
    _AMBIENT_LIFT_PERIODS: frozenset[str] = frozenset({"day", "evening"})

    # Worst-case stacked multiplier ceiling: LUX_CURVE peaks at 1.30 (20 lux
    # baseline-shifted) and FUNCTIONAL_WEATHER_BRIGHTNESS peaks at 1.20
    # (thunderstorm), so naive stacking allows 1.56×. 1.40 bounds the combined
    # lift. NOTE: 1.40 was originally derived from L5's clear-housing glare
    # threshold, but L5 is now excluded from the lift entirely (above), so this
    # ceiling is retained purely as a conservative over-bright-room bound on L2
    # (fabric shade, no point-source glare) — it is no longer a glare guard.
    _AMBIENT_LIFT_CEILING: float = 1.40

    @staticmethod
    def _scale_for_ambient(
        value: int,
        mode: str,
        period: Optional[str],
        lux_multiplier: float,
        weather_condition: Optional[str],
        light_id: str = "2",
    ) -> int:
        """Apply ambient lux × functional-weather scaling to a cap/floor.

        Gated to ``_AMBIENT_LIFT_MODES`` (gaming + watching) and to lamps NOT
        in ``_AMBIENT_LIFT_EXCLUDE_LIGHTS`` (L5 rides its static per-period
        caps to avoid point-source glare). Only day/evening are eligible: at night
        the mode-specific darker envelope wins even when the bedroom sensor
        reads dark. The combined multiplier is capped at
        ``_AMBIENT_LIFT_CEILING``; final value clamped
        to [1, 254].
        """
        if mode not in ScreenSyncService._AMBIENT_LIFT_MODES:
            return value
        if light_id in ScreenSyncService._AMBIENT_LIFT_EXCLUDE_LIGHTS:
            return value
        if period not in ScreenSyncService._AMBIENT_LIFT_PERIODS:
            return value
        weather_mult = get_functional_weather_multiplier(
            mode, period, weather_condition,
        )
        combined = min(
            ScreenSyncService._AMBIENT_LIFT_CEILING,
            lux_multiplier * weather_mult,
        )
        scaled = int(value * combined)
        return max(1, min(254, scaled))

    @property
    def last_color_at(self) -> Optional[datetime]:
        return self._last_color_at

    @property
    def last_source(self) -> Optional[str]:
        return self._last_source

    @property
    def last_color_at_by_source(self) -> dict[str, datetime]:
        """Most recent accepted screen-sync frame for each reporting source."""
        return dict(self._last_color_at_by_source)

    @property
    def last_color_at_by_light(self) -> dict[str, datetime]:
        """Most recent accepted screen-sync frame for each managed light."""
        return dict(self._last_color_at_by_light)

    def _record_source_write(self, source: str, light_id: str, *, target=None) -> bool:
        frame = self._frame_guard.get()
        if frame is not None:
            # A no-write deadband refresh keeps the actual previous level.
            if target is None:
                frame[0].brightness = self._last_sent_state.get(light_id, {}).get("bri")
            if not frame[0]():
                return False
            accept = getattr(frame[0], "accept_publication", None)
            if accept is not None and accept() is None:
                return False
        observed_at = datetime.now(timezone.utc)
        previous_at = self._last_color_at_by_light.get(light_id)
        kind = frame[2] if frame is not None else None
        # Only an uninterrupted, fresh ordinary frame of the same source and
        # kind may preserve a pending owner queue. A new owner, Rust, page-only
        # authority change, missing evidence or clock discontinuity revokes it.
        continuing = (
            frame is not None
            and source in {"desktop", "laptop"}
            and kind in {"apply_color", "apply_watching_daylight"}
            and self._last_frame_kind_by_light.get(light_id) == (source, kind)
            and previous_at is not None
            and 0 <= (observed_at - previous_at).total_seconds() < SCREEN_SYNC_FRESH_SECONDS
            and (self._desk_page_source_by_light.get(light_id) == source) == bool(frame[3])
        )
        authority = self._transition_boundary.authority
        if continuing:
            authority.record_screen_sync_continuation(light_id)
        else:
            authority.invalidate([light_id])
        if target is not None:
            self._last_sent_state[light_id] = target
        self._last_color_at = observed_at
        self._last_source = source
        self._last_color_at_by_source[source] = observed_at
        self._last_color_at_by_light[light_id] = observed_at
        self._last_frame_kind_by_light[light_id] = (source, frame[2] if frame is not None else None)
        # A fallback fixture may receive live video from either device.
        # An accepted replacement ends the other source's pause claim.
        for key in tuple(self._hold_refreshed_at):
            if key[1] == light_id and key[0] != source:
                self._hold_refreshed_at.pop(key)
        if frame is not None and frame[5] is not None:
            self._desk_ct_guard_by_light[light_id] = frame[5]
        else:
            self._desk_ct_guard_by_light.pop(light_id, None)
        if frame is not None and frame[3]:
            self._desk_page_source_by_light[light_id] = source
        else:
            self._desk_page_source_by_light.pop(light_id, None)
        return True

    def rust_owned_light_ids(self) -> set[str]:
        """Only fresh desktop Rust luma frames may lend a flinch baseline."""
        return {
            lid for lid in self.fresh_owned_light_ids()
            if self._last_frame_kind_by_light.get(lid) == ("desktop", "apply_rust_brightness")
        }

    @property
    def target_light(self) -> str:
        """The primary (first) Hue light id this service writes to.

        Kept for back-compat with single-light callers; new code should use
        `target_lights` to iterate over the full target list.
        """
        return self._target_light

    @property
    def target_lights(self) -> list[str]:
        """All Hue light ids this service can write to."""
        return list(self._targets)

    def revoke_desk_page_targets(self, source: str, light_ids: list[str]) -> None:
        """Release page-only claims at Desk loss without writing to the bridge."""
        for light_id in light_ids:
            if self._desk_page_source_by_light.get(light_id) == source:
                self.invalidate_pending_frames([light_id])
                self.supersede_light(light_id)

    def _continuing_watching_hold(self, source: str, light_id: str, now: datetime) -> bool:
        previous = self._hold_refreshed_at.get((source, light_id))
        return (
            source in {"desktop", "laptop"}
            and self._last_frame_kind_by_light.get(light_id) in {
                (source, "apply_color"), (source, "apply_watching_daylight"),
            }
            and previous is not None
            and 0 <= (now - previous).total_seconds() < SCREEN_SYNC_FRESH_SECONDS
            and not any(lid == light_id and owner != source for owner, lid in self._hold_refreshed_at)
        )

    def refresh_watching_hold(self, source: str, light_ids: list[str]) -> None:
        """Keep last valid media targets authoritative during sticky Watching.

        Only lights with an acknowledged screen-sync target can be held. The
        caller refreshes this stamp on each rejected non-media foreground frame;
        if the desktop agent disappears, the ordinary freshness timeout releases
        ownership automatically.
        """
        # A newer non-media frame revokes queued color work even before a lamp
        # has any acknowledged target to hold. This does not acquire ownership.
        # A pause can extend a live target, never reclaim an expired one
        # solely from the delivery cache after a gap in screen reports.
        fresh = self.fresh_owned_light_ids()
        self.invalidate_pending_frames(light_ids)
        now = datetime.now(timezone.utc)
        for light_id in light_ids:
            if light_id in fresh and light_id in self._targets and light_id in self._last_sent_state:
                kind = self._last_frame_kind_by_light.get(light_id)
                authority = self._transition_boundary.authority
                if kind is None or kind[0] != source:
                    # Competing intent revokes a queued owner request but
                    # cannot inherit a different source's held color.
                    authority.invalidate([light_id])
                    continue
                if self._continuing_watching_hold(source, light_id, now):
                    authority.record_screen_sync_continuation(light_id)
                else:
                    authority.invalidate([light_id])
                self._hold_refreshed_at[(source, light_id)] = now

    def reserve_pending_frames(self, light_ids: list[str]) -> dict[str, int]:
        """Order all targets together, without claiming light ownership."""
        self.invalidate_pending_frames(light_ids)
        return {lid: self._frame_sequence_by_light[lid] for lid in light_ids}

    def invalidate_pending_frames(self, light_ids: list[str]) -> None:
        """Replace/cancel producer work without acquiring physical ownership."""
        for light_id in light_ids:
            self._frame_sequence_by_light[light_id] = self._frame_sequence_by_light.get(light_id, 0) + 1

    def clear_watching_hold(
        self, source: str, light_ids: Optional[list[str]] = None,
    ) -> None:
        """Release source-scoped sticky-Watching ownership holds."""
        selected = set(light_ids) if light_ids is not None else None
        for key in list(self._hold_refreshed_at):
            held_source, light_id = key
            if held_source == source and (selected is None or light_id in selected):
                self._transition_boundary.authority.invalidate([light_id])
                self._hold_refreshed_at.pop(key, None)

    def held_owned_light_ids(self) -> set[str]:
        """Lights whose non-media hold has been refreshed recently."""
        self._revoke_ineligible_desk_ct_targets()
        now = datetime.now(timezone.utc)
        owned: set[str] = set()
        for key, refreshed_at in list(self._hold_refreshed_at.items()):
            age = (now - refreshed_at).total_seconds()
            if age < -2.0 or age >= SCREEN_SYNC_FRESH_SECONDS:
                self._transition_boundary.authority.invalidate([key[1]])
                self._hold_refreshed_at.pop(key, None)
                continue
            _source, light_id = key
            if light_id in self._last_sent_state:
                owned.add(light_id)
        return owned

    def fresh_owned_light_ids(self) -> set[str]:
        """Lights actively owned by fresh frames or refreshed media holds."""
        self._revoke_ineligible_desk_ct_targets()
        now = datetime.now(timezone.utc)
        fresh: set[str] = set()
        for light_id, observed_at in list(self._last_color_at_by_light.items()):
            age = (now - observed_at).total_seconds()
            if age < -2.0 or age >= SCREEN_SYNC_FRESH_SECONDS:
                # The original color expires even if a continuous same-source
                # pause still owns its target. Retain only the kind needed to
                # validate that hold, never a new color or capture timestamp.
                kind = self._last_frame_kind_by_light.get(light_id)
                if (
                    age >= SCREEN_SYNC_FRESH_SECONDS and kind is not None
                    and light_id in self._last_sent_state
                    and self._continuing_watching_hold(kind[0], light_id, now)
                ):
                    self._transition_boundary.authority.record_screen_sync_continuation(light_id)
                else:
                    self._transition_boundary.authority.invalidate([light_id])
                    self._last_frame_kind_by_light.pop(light_id, None)
                self._last_color_at_by_light.pop(light_id, None)

        # Preserve per-light freshness without letting a desktop L2/L5 frame
        # refresh laptop-capable L1/L3/L4 ownership.
        last_global = self._last_color_at
        if last_global is not None:
            global_age = (now - last_global).total_seconds()
            if -2.0 <= global_age < SCREEN_SYNC_FRESH_SECONDS:
                fresh = {
                    light_id
                    for light_id, observed_at in self._last_color_at_by_light.items()
                    if -2.0 <= (now - observed_at).total_seconds() < SCREEN_SYNC_FRESH_SECONDS
                }

        return fresh | self.held_owned_light_ids()

    def _revoke_ineligible_desk_ct_targets(self) -> None:
        # An acknowledged target retains only current physical qualification;
        # a fresh camera observation can sustain it, a hold timestamp cannot.
        # Queued commands separately retain their immutable acceptance receipt.
        for light_id, guard in list(self._desk_ct_guard_by_light.items()):
            if not guard():
                self.invalidate_pending_frames([light_id])
                self._transition_boundary.authority.invalidate([light_id])
                self._drop_physical_claim(light_id)

    def invalidate_sent_state(self, light_ids: list[str]) -> None:
        """Forget cached bridge state for the selected managed lights.

        Normal automation and screen sync write the Hue bridge through
        separate paths. When automation changes a sync-capable lamp, the
        cached screen-sync target no longer proves what is physically on the
        bridge. Dropping only those cache entries makes the next valid frame
        reconcile each changed lamp once; later identical frames deduplicate
        normally. EMA state and ownership timestamps are intentionally left
        untouched.
        """
        for light_id in light_ids:
            if light_id in self._targets:
                self._last_sent_state.pop(light_id, None)
                self._watching_color_context.pop(light_id, None)
                self._last_daylight_state.pop(light_id, None)
                self._desk_edge_targets.pop(light_id, None)

    def _drop_physical_claim(self, light_id: str) -> None:
        """Forget ScreenSync cache/ownership after bridge state becomes unknown."""
        self._last_sent_state.pop(light_id, None)
        self._watching_color_context.pop(light_id, None)
        self._desk_edge_targets.pop(light_id, None)
        self._desk_page_source_by_light.pop(light_id, None)
        self._desk_ct_guard_by_light.pop(light_id, None)
        self._last_daylight_state.pop(light_id, None)
        self._last_color_at_by_light.pop(light_id, None)
        self._last_frame_kind_by_light.pop(light_id, None)
        for key in list(self._hold_refreshed_at):
            if key[1] == light_id:
                self._hold_refreshed_at.pop(key, None)

    def supersede_light(self, light_id: str, *, acknowledged_owner_manual: bool = False) -> None:
        """Forget every physical-authority claim after another writer succeeds.

        Unlike ``invalidate_sent_state``, this is an explicit authority transfer:
        a direct writer has acknowledged replacing the lamp on the bridge.  A
        prior accepted frame or Watching hold can therefore no longer protect
        or deduplicate the superseded target.
        """
        light_id = str(light_id)
        if light_id not in self._targets:
            return
        had_owner = light_id in self.fresh_owned_light_ids()
        if had_owner:
            self._transition_boundary.authority.invalidate(
                [light_id], acknowledged_owner_manual=acknowledged_owner_manual,
            )
        self._drop_physical_claim(light_id)
        if light_id in self._watching_video_lamps:
            self._watching_video_lamps[light_id] = None

    def synchronize_physical_state(
        self, light_id: str, state: dict[str, Any],
    ) -> None:
        """Record a known bridge target without claiming frame ownership."""
        light_id = str(light_id)
        if light_id not in self._targets:
            return
        self._desk_edge_targets.pop(light_id, None)
        stable = self._stable_target(state)
        if stable is None:
            self._last_sent_state.pop(light_id, None)
            return
        self._last_sent_state[light_id] = stable

    @staticmethod
    def _stable_target(state: dict[str, Any]) -> Optional[dict[str, int]]:
        """Normalize one composed target to ScreenSync's dedup shape."""
        if state.get("on") is False or "bri" not in state:
            return None
        if "ct" in state:
            return {"ct": int(state["ct"]), "bri": int(state["bri"])}
        if "hue" in state and "sat" in state:
            return {
                "hue": int(state["hue"]),
                "sat": int(state["sat"]),
                "bri": int(state["bri"]),
            }
        return None

    def authoritative_state(self, light_id: str) -> Optional[dict[str, Any]]:
        """Return the last screen-sync target currently owning a lamp."""
        state = self._last_sent_state.get(light_id)
        if state is None:
            return None
        if self._desk_edge_targets.get(light_id) is state:
            return state.copy()
        return {"on": True, **state}

    def fresh_authoritative_state(self, light_id: str) -> Optional[dict[str, Any]]:
        """Return a fresh acknowledged target without applying a mode gate.

        This is for transition safety only: a mode change may close the route
        gate before an old, still-fresh screen-sync target has been safely
        re-established and its effect released.
        """
        if light_id not in self.fresh_owned_light_ids():
            return None
        return self.authoritative_state(light_id)

    async def _set_light_serialized(
        self, light_id: str, state: dict, *, watching_source: str | None = None,
    ) -> bool:
        """Validate immediately before mutation; publish inside the same lock."""
        if not self._transition_boundary.held_by_current_task:
            raise RuntimeError("ScreenSync write requires a leased frame boundary")
        frame = self._frame_guard.get()
        if frame is None:
            return False
        if watching_source is not None:
            frame[0].brightness = state["bri"]
        if not frame[0]():
            return False
        previous = self._last_sent_state.get(light_id)
        stamp = self._last_color_at_by_light.get(light_id)
        entered = published = False

        def send():
            nonlocal entered
            entered = True
            return self._hue.set_light(light_id, state)

        def unchanged():
            # A pause may extend the original color beyond its own expiry.
            # It cannot turn an uncertain target into a new physical receipt.
            current_stamp = self._last_color_at_by_light.get(light_id)
            return (
                self._last_sent_state.get(light_id) is previous
                and (current_stamp is stamp or current_stamp is None)
            )

        def disputed():
            return entered and getattr(frame[0], "dispatched", True) and unchanged()

        try:
            success = await self._transition_boundary.run_write(
                send, validator=frame[0], light_ids=[light_id],
            )
            if success is not True:
                return False
            # Acknowledgement is a physical mutation, not new semantic ownership.
            current = frame[0]()
            self._transition_boundary.authority.invalidate([light_id], intent=False)
            if not current:
                if watching_source is None:
                    self._drop_physical_claim(light_id)
                return False
            frame[1]()  # Continue under our own acknowledged write.
            if watching_source is not None and (
                not unchanged() or not self._record_source_write(
                    watching_source, light_id, target=self._stable_target(state),
                )
            ):
                return False
            published = True
            return True
        except asyncio.CancelledError:
            if watching_source is None or disputed():
                self.supersede_light(light_id)
                if self._cancelled_write_notifier is not None:
                    self._cancelled_write_notifier([light_id])
            raise
        finally:
            # False, cancellation and a rejected publication can all follow
            # a real write. Retire only the contested prior sample. Never
            # retry or remove another lamp's or a newer owner's receipt.
            if (watching_source == "desktop" and light_id in {"2", "5"}
                    and "on" in state and (published or disputed())):
                # Keep the previous static safety target for scene transitions.
                # Only an eligible Watching return may bypass deduplication.
                self._watching_video_lamps[light_id] = (
                    self._last_sent_state[light_id] if published else object()
                )
            if "on" not in state and (published or disputed()) and self._forget_static_target:
                # A later static reapply must send its white target even if
                # the mode cache still matches the pre-tint composition.
                self._forget_static_target(light_id)
            if watching_source is not None and not published and disputed():
                self._drop_physical_claim(light_id)

    def set_lighting_authority_validator(self, boundary, validator) -> None:
        self._transition_boundary = boundary
        self._authority_validator = validator
        engine = getattr(validator, "__self__", None)
        self._cancelled_write_notifier = getattr(engine, "forget_ambiguous_light_write", None)
        self._forget_static_target = getattr(engine, "_forget_dedup_light", None)

    def _selected_bed_limit(self, light_id: str) -> int | None:
        return min(
            (self._cap_overrides[key] for label in ("upright", "reclined")
             if (key := ("watching", "bed", label, light_id)) in self._cap_overrides),
            default=None,
        )

    def _watching_return_cap(self, lid, period, zone, posture):
        if zone != "desk" and (period, lid) in WATCHING_PROJECTOR_CAP:
            return self.get_cap("watching", lid, zone, posture, period)
        if zone == "bed" and posture is None:
            return self._selected_bed_limit(lid)
        return None

    def _guard_watching_return(self, engine, lid, bri, period, zone, posture):
        from backend.services.light_applicator import mode_light_receipts, mode_physical_validator
        from backend.services.lighting_authority import DeskAcceptanceGuard

        receipts = mode_light_receipts.get()
        presence = engine._presence_fusion
        if receipts is None or presence is None:
            return
        previous = receipts.get(lid) or getattr(mode_physical_validator.get(), "acceptance_guard", None)
        anchor = time.monotonic()
        now = engine._now()
        cutoff = anchor + SCREEN_SYNC_FRESH_SECONDS
        for seconds, later in engine._watching_period_edges(now, period):
            if later != period:
                cutoff = min(cutoff, anchor + seconds)
        guard = copy(previous) if previous is not None else DeskAcceptanceGuard(engine, presence, cutoff)
        guard.conflict_not_after = min(cutoff, guard.conflict_not_after or float("inf"))

        def eligible():
            if (engine._screen_sync is not self or engine._presence_fusion is not presence
                    or engine._get_time_period() != period
                    or engine._current_zone_posture() != (zone, posture)
                    or self._watching_video_lamps.get(lid) is None):
                return False
            cap = self._watching_return_cap(lid, period, zone, posture)
            return cap is None or bri <= cap

        receipts[lid] = _WatchingRestore(guard, eligible)

    def prepare_watching_state(self, states, period, zone, posture, owner, engine):
        """Reconcile only the current Watching session's bedroom video."""
        if self._watching_owner is not None and owner != self._watching_owner:
            # Clearing DND or re-enabling automation changes the owner revision
            # without writing the bridge. Only the exact unreplaced target still
            # disproves static deduplication. Never inherit the old frame policy.
            self._watching_video_lamps = {
                lid: target for lid, target in self._watching_video_lamps.items()
                if target is not None and target is self._last_sent_state.get(lid)
            }
            self._watching_color_context.clear()
        self._watching_owner = owner
        owned = self.fresh_owned_light_ids()
        adjusted = states.copy()
        for lid in self._watching_video_lamps:
            light = states.get(lid, {})
            if light.get("on") is not True or "bri" not in light:
                continue
            # Handback must respect the existing after-dark projector ceilings
            # and selected Bed limits. Leave ordinary daytime and Desk plans alone.
            cap = self._watching_return_cap(lid, period, zone, posture)
            if cap is not None and light["bri"] > cap:
                adjusted[lid] = {**light, "bri": cap}
            if self._watching_video_lamps[lid] is not None and lid not in owned:
                self._guard_watching_return(engine, lid, adjusted[lid]["bri"], period, zone, posture)

        seeds = adjusted.copy()
        for lid in owned:
            sample = self._watching_color_context.get(lid)
            if sample is None:
                continue
            target, prior_period, prior_zone, smooth = sample
            if (target is self._last_sent_state.get(lid)
                    and (prior_period, prior_zone) == (period, zone)):
                # The applicator skips live and paused lamps. A camera can
                # change rooms and return between two frames, so take the
                # actual accepted sample, never a provisional intervening seed.
                seeds[lid] = smooth
        self.prime_from_mode_state("watching", period, seeds)
        return adjusted

    def prime_from_mode_state(
        self,
        mode: str,
        period: Optional[str],
        states: dict[str, dict[str, Any]],
    ) -> None:
        """Seed EMA state from the mode target before screen frames resume.

        Mode changes already put the intended night/evening baseline on the
        bridge. Seeding the sync EMA from that baseline prevents the next
        screen frame from easing out of stale prior-mode values, which reads as
        a random brightness jump before settling back.
        """
        if mode != "watching":
            return
        if period not in {"evening", "night", "late_night"}:
            return
        for light_id in self._targets:
            target = states.get(light_id)
            if not isinstance(target, dict):
                continue
            if target.get("on") is False:
                self._last_bri[light_id] = 0.0
                continue
            if "bri" in target:
                self._last_bri[light_id] = float(target["bri"])
            if "hue" in target:
                self._last_hue[light_id] = float(target["hue"])
            if "sat" in target:
                self._last_sat[light_id] = float(target["sat"])

    def publish_accepted_gaming_state(
        self, states: dict[str, dict[str, Any]],
    ) -> None:
        """Publish a detached, successfully applied Gaming composition."""
        accepted: dict[str, dict[str, Any]] = {}
        for light_id in self._targets:
            target = states.get(light_id)
            if isinstance(target, dict):
                accepted[light_id] = target.copy()
        if self._accepted_gaming_targets != accepted:
            # Revoke room and ordinary lamp plans, including every replay
            # target. The linked Desk lamp has a separate lease captured
            # before this publication in the same Gaming composition.
            self._transition_boundary.authority.invalidate((*ALL_LIGHT_IDS, *self._targets))
        self._accepted_gaming_targets = accepted

    def continuing_gaming_edges(self, states):
        """Keep only an unchanged, already accepted base under its own live tint."""
        return {
            lid for lid in self._desk_ct_guard_by_light
            if lid in ("2", "5") and lid in self._desk_edge_targets
            and self._desk_edge_targets[lid] is self._last_sent_state.get(lid)
            and lid in self._accepted_gaming_targets
            and self._accepted_gaming_targets[lid] == states.get(lid)
        }

    def suspend_changed_gaming_targets(
        self, states: dict[str, dict[str, Any]], *, protected: set[str] | None = None,
    ) -> None:
        """Revoke outdated generic replay before a replacement can reach Hue.

        Preserve existing physical claims and stronger owners; only an accepted
        replacement may establish a new replay target. Fresh old leases cannot
        survive this publication, including frames queued behind a handoff.
        """
        changed = {
            lid for lid, old in self._accepted_gaming_targets.items()
            if states.get(lid) != old
        }
        self.suspend_gaming_targets(changed | (protected or set()))

    def suspend_gaming_targets(self, light_ids: set[str]) -> None:
        """Revoke replay without disturbing physical ownership or its freshness."""
        suspended = light_ids & self._accepted_gaming_targets.keys()
        if suspended:
            self._transition_boundary.authority.invalidate(suspended)
            for lid in suspended:
                self._accepted_gaming_targets.pop(lid, None)

    def clear_accepted_gaming_state(self) -> None:
        """Suspend composed Gaming authority outside an accepted static plan."""
        if self._accepted_gaming_targets:
            self._transition_boundary.authority.invalidate()
        self._accepted_gaming_targets.clear()

    @staticmethod
    def _smoothing_alpha_for(mode: str, period: Optional[str]) -> float:
        if mode == "watching" and period in {"night", "late_night"}:
            return 0.35
        if mode == "gaming" and period == "late_night":
            return 0.25
        return 0.4

    @staticmethod
    def _transitiontime_for(mode: str, period: Optional[str]) -> int:
        if mode == "watching" and period in {"night", "late_night"}:
            return 15
        if mode == "gaming" and period == "late_night":
            return 30
        return 20

    @staticmethod
    def _max_brightness_step(mode: str, period: Optional[str]) -> Optional[int]:
        if mode == "watching" and period in {"night", "late_night"}:
            return 14
        if mode == "gaming" and period == "late_night":
            return 22
        return None

    @staticmethod
    def _within_deadband(
        previous: Optional[dict[str, int]],
        hue: int,
        sat: int,
        bri: int,
        mode: str,
        period: Optional[str],
        *,
        desk_edge: bool = False,
    ) -> bool:
        if previous is None:
            return False
        if not desk_edge and (mode != "watching" or period not in {"night", "late_night"}):
            return False
        hue_delta = abs(hue - previous.get("hue", hue))
        hue_delta = min(hue_delta, 65535 - hue_delta)
        return (
            hue_delta < 700
            and abs(sat - previous.get("sat", sat)) < 4
            and abs(bri - previous.get("bri", bri)) < 2
        )

    def _has_desk_tint(self, light_id):
        previous = self._desk_edge_targets.get(light_id)
        return previous is not None and previous is self._last_sent_state.get(light_id) and "hue" in previous

    def _desk_tint(self, light_id, edge, mode, period):
        """Keep screen intensity out of the fill level. Blend only mild chroma."""
        hue, sat, peak = colorsys.rgb_to_hsv(*(c / 255 for c in edge))
        # The Balanced study mixes 21% on the shade and 25% on the glass.
        # Fade unreliable shadow colors to the ordinary period white.
        sat *= (53 if light_id == "2" else 63) / 254 * min(1., peak * 3)
        if peak < .07 or sat < .025:
            return None
        if self._has_desk_tint(light_id):
            # Mix near-white RGB, so opposite hues pass through neutral
            # instead of sweeping around the color wheel.
            prior = self._desk_edge_targets[light_id]
            old = colorsys.hsv_to_rgb(prior["hue"] / 65535, prior["sat"] / 254, 1.)
            new = colorsys.hsv_to_rgb(hue, sat, 1.)
            alpha = self._smoothing_alpha_for(mode, period)
            hue, sat, _ = colorsys.rgb_to_hsv(*(a + (b - a) * alpha for a, b in zip(old, new)))
        return {"hue": round(hue * 65535), "sat": round(sat * 254)}

    # Day caps the shade on all edges. Later periods cap tinted edges only.
    _FIRE_FILL_CAPS = {
        "day": {"2": 208},
        "evening": {"2": 170, "5": 41},
        "night": {"2": 112, "5": 25},
        "late_night": {"2": 80, "5": 20},
    }

    async def _apply_desk_edge(
        self, light_id, edge, mode, period, source, ct, bri, *, valheim_fire: bool = False,
    ):
        """Tint an existing fill target or explicitly return it to white, never power."""
        tint = self._desk_tint(light_id, edge, mode, period) if edge is not None else None
        if mode == "gaming" and period == "day" and valheim_fire is True and light_id == "2":
            # Keep the shade cap through neutral edges without raising a dimmed plan.
            bri = min(bri, self._FIRE_FILL_CAPS["day"]["2"])
        elif tint and mode == "gaming" and period != "day":
            # Five Hue units are just under two percentage points, two under one.
            trim = 5 if light_id == "2" and period == "evening" else 2
            floor = self.get_floor(mode, light_id, zone="desk", period=period)
            comfort = self._frame_guard.get()[4]
            if light_id == "2" and comfort is not None:
                from backend.services.light_state_calculator import apply_desk_camera_fill
                snapshot, requested, twilight = comfort
                # Evaluate the same qualified floor independently of the lamp's
                # authored brightness. Never raise a dimmer accepted target.
                minimum = apply_desk_camera_fill(
                    {"2": {"on": True, "ct": ct, "bri": 1}}, mode, period,
                    snapshot.ema_lux, snapshot.baseline_lux, eligible=True,
                    floor_override=requested,
                )["2"]["bri"]
                floor = max(floor, minimum)
                if twilight is not None:
                    trim = round(trim * twilight)
            bri = min(bri, max(floor, bri - trim))
            if valheim_fire is True and period in self._FIRE_FILL_CAPS:
                # The accepted plan already includes the owner's multiplier.
                # Cap the ordinary tint for this frame only, preserving both
                # a lower dimmed target and any higher camera or fixture floor.
                aim = self._FIRE_FILL_CAPS[period][light_id]
                bri = min(bri, max(floor, aim))
        target = {"bri": bri, **(tint or {"ct": ct})}
        previous = self._last_sent_state.get(light_id)
        if target == previous or (
            tint and self._has_desk_tint(light_id) and bri == previous["bri"]
            and self._within_deadband(
                previous, tint["hue"], tint["sat"], bri, mode, period, desk_edge=True,
            )
        ):
            if not self._record_source_write(source, light_id):
                return False
            self._desk_edge_targets[light_id] = previous
            return True

        # Use the same guarded write and atomic publication as Desk Watching,
        # including cap checks, delayed rejection and an uncertain bridge reply.
        success = await self._set_light_serialized(light_id, {
            **target, "transitiontime": self._transitiontime_for(mode, period),
        }, watching_source=source)
        if success is not True:
            return False
        self._desk_edge_targets[light_id] = self._last_sent_state[light_id]
        self._last_bri[light_id] = float(bri)
        if mode == "watching" and not tint:
            self._last_daylight_state[light_id] = target
        else:
            self._last_daylight_state.pop(light_id, None)
        await self._maybe_log_adjustment(
            light_id, target.get("hue"), target.get("sat"), bri, mode, ct=target.get("ct"),
        )
        return True

    def _watching_daylight_target(
        self, light_id, period, zone, posture, lux_multiplier, weather_condition,
    ):
        """Resolve a complete bounded endpoint before schedule interpolation."""
        base = resolve_activity_state("watching", period).get(light_id)
        if not base or base.get("on") is False:
            return None
        ct = int(base.get("ct", 333))
        base_bri = int(base.get("bri", 70))
        if light_id == "2" and zone == "desk":
            base_bri = max(base_bri, WATCHING_DAYLIGHT_DESK_L2_BASE if period == "day"
                           else DESK_WATCHING_FILL[period])

        weather_mult = get_functional_weather_multiplier(
            "watching", period, weather_condition,
        )
        combined = max(0.85, min(
            self._AMBIENT_LIFT_CEILING,
            lux_multiplier * weather_mult,
        ))
        if light_id in self._AMBIENT_LIFT_EXCLUDE_LIGHTS:
            combined = min(1.0, combined)

        bri = int(round(base_bri * combined))
        # Reuse the existing contextual caps/floors as safety bounds, but do
        # not apply ambient scaling a second time.
        cap = self.get_cap(
            "watching", light_id, zone, posture, period, 1.0, None,
        )
        floor = self.get_floor(
            "watching", light_id, zone=zone, posture=posture, period=period,
            lux_multiplier=1.0, weather_condition=None,
        )
        if period in DESK_WATCHING_FILL and light_id == "2":
            floor = max(floor, DESK_WATCHING_FILL[period])
        # Explicit ceilings outrank comfort floors, including when they cross.
        bri = min(cap, max(floor, bri))

        return ct, bri, cap

    @_leased_frame
    async def apply_watching_daylight(
        self,
        light_id: str,
        *,
        source: str = "desktop",
        period: str = "day",
        zone: Optional[str] = None,
        posture: Optional[str] = None,
        lux_multiplier: float = 1.0,
        weather_condition: Optional[str] = None,
        handoff_progress: Optional[float] = None,
        desk_edge: tuple[int, int, int] | None = None,
    ) -> bool:
        """Apply daytime or physically qualified Desk Watching using the CT baseline.

        Only a guarded desk_edge can tint the ordinary white baseline.
        The canonical Watching/day CT remains the fallback while bedroom lux
        and functional weather determine useful brightness.  L2 (fabric shade)
        may lift in a dim room; L5 (clear housing) may dim in bright daylight
        but never lifts above its canonical period level. Qualified after-dark
        Desk uses the authored warm CT and existing diffuse fill floor; the
        route supplies the same immutable physical receipt for both lamps.
        """
        if period != "day" and (
            period not in DESK_WATCHING_FILL or source != "desktop" or zone != "desk"
        ):
            return False
        if light_id not in self._targets:
            return False

        target = self._watching_daylight_target(
            light_id, period, zone, posture, lux_multiplier, weather_condition,
        )
        if target is None:
            return False
        ct, bri, cap = target
        if period == "evening" and handoff_progress is not None:
            day = self._watching_daylight_target(
                light_id, "day", zone, posture, lux_multiplier, weather_condition,
            )
            if day is not None:
                progress = max(0.0, min(1.0, handoff_progress))
                ct = round(day[0] + (ct - day[0]) * progress)
                # No transitional cap exemption: the current safety ceiling
                # always wins, even if an endpoint was brighter before sunset.
                bri = min(cap, round(day[1] + (bri - day[1]) * progress))

        if desk_edge is not None or self._has_desk_tint(light_id):
            return await self._apply_desk_edge(
                light_id, desk_edge, "watching", period, source, ct, bri,
            )

        previous = self._last_daylight_state.get(light_id)
        if (
            previous is not None
            and self._last_sent_state.get(light_id) == previous
            and previous.get("bri", bri) <= cap
            and previous.get("ct") == ct
            and abs(previous.get("bri", bri) - bri) < 2
        ):
            return self._record_source_write(source, light_id)

        success = await self._set_light_serialized(light_id, {
            "on": True,
            "ct": ct,
            "bri": bri,
            "transitiontime": self._transitiontime_for("watching", period),
        }, watching_source=source)
        if success is not True:
            return False
        self._last_daylight_state[light_id] = {"ct": ct, "bri": bri}
        self._last_bri[light_id] = float(bri)
        await self._maybe_log_adjustment(
            light_id, None, None, bri, "watching",
            trigger="screen_sync_daylight", ct=ct,
        )
        return True

    @_leased_frame
    async def apply_color(
        self,
        light_id: str,
        r: int,
        g: int,
        b: int,
        mode: str,
        source: str = "desktop",
        zone: Optional[str] = None,
        posture: Optional[str] = None,
        period: Optional[str] = None,
        lux_multiplier: float = 1.0,
        weather_condition: Optional[str] = None,
        desk_diffuse_fill: bool = False,
        *,
        desk_edge: tuple[int, int, int] | None = None,
        valheim_fire: bool = False,
    ) -> bool:
        """
        Apply a screen sample to one of the managed bedroom lamps.

        Args:
            light_id: Target Hue light id (e.g. "2" or "5"). Must be in
                ``target_lights`` or the call is a no-op.
            r, g, b: 0-255 RGB values from a screen capture. Generic gaming
                ignores them; watching retains dynamic RGB translation.
            mode: Current automation mode — used to look up the brightness clamp.
            source: "desktop" or "laptop" — recorded for status reporting only.
            zone: Optional camera-detected zone ("desk" | "bed").
            posture: Optional camera-detected posture ("upright" | "reclined").
            period: Optional time period ("day" | "evening" | "night" |
                "late_night"). When provided, ``MODE_MAX_BRIGHTNESS_PERIOD``
                and ``MODE_MIN_BRIGHTNESS_PERIOD`` are checked before the
                time-agnostic fallbacks so the lamp's bri envelope tracks
                the room's ambient.
            lux_multiplier: Camera-derived brightness multiplier (from
                ``lux_to_multiplier``). Consumed for gaming + watching across
                day/evening (L2 only — L5 is excluded); lifts the cap+floor
                envelope on dim ambient. Defaults to 1.0 (no lift).
            desk_edge: Optional guarded periphery RGB for generic Gaming.
            valheim_fire: Route-qualified fire cue for an existing Gaming tint.
            desk_diffuse_fill: Route-qualified physical Desk Watching only.
                The route must retain its source/owner fence through dispatch;
                this flag only changes L2's input floor within the resolved cap.
            weather_condition: Classified weather string ("clouds" / "rain"
                / "thunderstorm" / "snow" / None). Same gate as
                ``lux_multiplier``; stacks multiplicatively with it to lift
                the envelope on overcast conditions.
        """
        if light_id not in self._targets:
            return False
        if valheim_fire is True and desk_edge is None:
            return False
        if mode == "gaming":
            return await self._apply_accepted_gaming_state(
                light_id,
                source=source,
                zone=zone,
                period=period,
                desk_edge=desk_edge,
                valheim_fire=valheim_fire,
            )
        max_bri = self.get_cap(
            mode, light_id, zone, posture, period,
            lux_multiplier, weather_condition,
        )
        min_bri = self.get_floor(
            mode, light_id, zone=zone, posture=posture, period=period,
            lux_multiplier=lux_multiplier, weather_condition=weather_condition,
        )
        if (
            desk_diffuse_fill is True and light_id == "2" and mode == "watching"
            and source == "desktop" and zone == "desk"
            and isinstance(period, str) and period in DESK_WATCHING_FILL
        ):
            min_bri = min(max_bri, max(min_bri, DESK_WATCHING_FILL[period]))
        sat_boost = PER_LIGHT_SAT_BOOST.get(light_id, DEFAULT_SAT_BOOST)
        luma_comp = PER_LIGHT_LUMA_COMP.get(light_id, DEFAULT_LUMA_COMP)
        h, s, br = rgb_to_hue_hsb(
            (r, g, b), max_bri, min_bri, sat_boost, luma_comp
        )
        max_step = self._max_brightness_step(mode, period)
        last_bri = self._last_bri.get(light_id, 0.0)
        if max_step is not None and last_bri > 0.0:
            br = max(last_bri - max_step, min(last_bri + max_step, br))
        sh, ss, sb = self._smooth(
            light_id, h, s, br, alpha=self._smoothing_alpha_for(mode, period), publish=False,
        )
        # A neutral white page releases vivid history immediately. Respect
        # the current physical cap even when transitioning from brighter Desk.
        frame = self._frame_guard.get()
        if frame is not None and frame[3]:
            ss = min(ss, float(s))
        sb = min(sb, float(max_bri))

        def publish_sample() -> None:
            # Only accepted frames, including deadband refreshes, advance EMA.
            self._last_hue[light_id] = sh
            self._last_sat[light_id] = ss
            self._last_bri[light_id] = sb
            if mode == "watching" and source == "desktop" and light_id in {"2", "5"}:
                self._watching_color_context[light_id] = (
                    self._last_sent_state[light_id], period, zone, {"hue": sh, "sat": ss, "bri": sb},
                )

        ih, isat, ibri = int(sh), int(ss), int(sb)
        last_sent = self._last_sent_state.get(light_id)
        if (
            abs(ibri - int(br)) < 2
            and last_sent is not None
            and "hue" in last_sent and "sat" in last_sent
            # A previous physical write above the newly-resolved cap must be
            # corrected even when the delta is only one Hue brightness unit.
            and last_sent.get("bri", ibri) <= max_bri
            and abs(last_sent.get("bri", ibri) - int(br)) < 2
            and self._within_deadband(last_sent, ih, isat, ibri, mode, period)
        ):
            if not self._record_source_write(source, light_id):
                return False
            publish_sample()
            return True
        success = await self._set_light_serialized(light_id, {
            "on": True,
            "hue": ih,
            "sat": isat,
            "bri": ibri,
            "transitiontime": self._transitiontime_for(mode, period),
        }, watching_source=source)
        if success is not True:
            return False
        publish_sample()
        await self._maybe_log_adjustment(light_id, ih, isat, ibri, mode)
        return True

    async def _apply_accepted_gaming_state(
        self,
        light_id: str,
        *,
        source: str,
        zone: Optional[str],
        period: Optional[str],
        desk_edge: tuple[int, int, int] | None = None,
        valheim_fire: bool = False,
    ) -> bool:
        """Refresh ownership from the accepted composed Gaming target.

        An unpublished Gaming frame is a safe no-op. Falling back to the legacy
        generic table would silently invent a stale game identity.
        """
        base = self._accepted_gaming_targets.get(light_id)
        if not isinstance(base, dict):
            logger.debug("Gaming screen frame ignored: no composed target for %s", light_id)
            return False
        if base.get("on") is False:
            return False

        frame = self._frame_guard.get()
        if light_id == "2" and frame is not None and frame[4] is not None:
            from backend.services.light_state_calculator import apply_desk_camera_fill
            snapshot, floor, twilight = frame[4]
            original_bri = base.get("bri")
            # Detached canonical target; never publish the source-only increment
            # into accepted_gaming_targets. RGB is deliberately irrelevant here.
            base = apply_desk_camera_fill(
                {"2": base}, "gaming", period, snapshot.ema_lux,
                snapshot.baseline_lux, eligible=True, floor_override=floor,
            )["2"]
            if isinstance(original_bri, (int, float)):
                base = {**base, "bri": max(original_bri, base["bri"])}
            if twilight is not None and isinstance(original_bri, (int, float)):
                base = {**base, "bri": round(original_bri + (base["bri"] - original_bri) * twilight)}

        hue = base.get("hue")
        sat = base.get("sat")
        ct = base.get("ct")
        bri = base.get("bri")
        if bri is None:
            return False

        # A brighter non-Desk composition cannot escape the Desk glass
        # ceiling during tint, handback or subsequent neutral frames.
        if zone == "desk" and ct is not None and light_id == "5":
            ceiling = get_fixture_comfort_brightness_ceiling(light_id, "gaming", period, zone)
            if ceiling is not None:
                bri = min(bri, ceiling)

        if desk_edge is not None:
            # Explicit title palettes do not lend a new color or power path.
            if base.get("on") is not True or ct is None or hue is not None or sat is not None:
                return False
        if ct is not None and (desk_edge is not None or self._has_desk_tint(light_id)):
            return await self._apply_desk_edge(
                light_id, desk_edge, "gaming", period, source, int(ct), int(bri),
                valheim_fire=valheim_fire,
            )
        if ct is not None:
            # Preserve the composed role and one bridge color space.
            stable = {
                "ct": int(ct),
                "bri": int(bri),
            }
        elif hue is not None and sat is not None:
            stable = {
                "hue": int(hue),
                "sat": int(sat),
                "bri": int(bri),
            }
        else:
            return False

        if "hue" in stable:
            self._last_hue[light_id] = float(stable["hue"])
        if "sat" in stable:
            self._last_sat[light_id] = float(stable["sat"])
        self._last_bri[light_id] = float(stable["bri"])
        if self._last_sent_state.get(light_id) == stable:
            return self._record_source_write(source, light_id)

        success = await self._set_light_serialized(
            light_id,
            {
                "on": True,
                **stable,
                "transitiontime": self._transitiontime_for("gaming", period),
            },
        )
        if success is not True:
            return False
        self._last_sent_state[light_id] = stable
        if not self._record_source_write(source, light_id):
            return False
        await self._maybe_log_adjustment(
            light_id,
            stable.get("hue"),
            stable.get("sat"),
            stable["bri"],
            "gaming",
            ct=stable.get("ct"),
        )
        return True

    def _smooth(
        self, light_id: str, h: float, s: float, b: float,
        alpha: Optional[float] = None, *, publish: bool = True,
    ) -> tuple[float, float, float]:
        """Apply EMA smoothing with hue-wrap handling for the given light."""
        if alpha is None:
            alpha = self._smoothing_alpha
        last_h = self._last_hue.get(light_id, 0.0)
        last_s = self._last_sat.get(light_id, 0.0)
        last_b = self._last_bri.get(light_id, 0.0)

        # Hue wraps at 65535 → 0; pick the shorter path
        hue_diff = h - last_h
        if abs(hue_diff) > 32767:
            if hue_diff > 0:
                hue_diff -= 65535
            else:
                hue_diff += 65535
        smoothed_h = (last_h + alpha * hue_diff) % 65535

        smoothed_s = last_s + alpha * (s - last_s)
        smoothed_b = last_b + alpha * (b - last_b)

        if publish:
            self._last_hue[light_id] = smoothed_h
            self._last_sat[light_id] = smoothed_s
            self._last_bri[light_id] = smoothed_b

        return (smoothed_h, smoothed_s, smoothed_b)

    def set_event_logger(self, event_logger) -> None:
        """Wire the EventLogger so synced writes get recorded (throttled) to
        light_adjustments with trigger='screen_sync'. Called post-construction
        in bootstrap because the EventLogger is built after this service.
        ``None`` (the default) disables logging — keeps unit tests and the
        laptop-loopback path working without an event logger."""
        self._event_logger = event_logger

    async def _maybe_log_adjustment(
        self,
        light_id: str,
        hue: Optional[int],
        sat: Optional[int],
        bri: int,
        mode: str,
        trigger: str = "screen_sync",
        *,
        ct: Optional[int] = None,
    ) -> None:
        """Throttled event-log of a synced bridge write (closes syncfight-3).

        ``apply_color`` writes the bridge directly, bypassing the engine's
        event logger, so without this the synced targets never reach
        ``light_adjustments`` / analytics. Throttled to one row per light per
        ``SCREEN_SYNC_LOG_INTERVAL_S`` so the ~2.5s capture cadence doesn't
        flood the table. HSB writes record hue/sat; canonical CT writes record
        ct instead. ``trigger`` distinguishes the color path (``screen_sync``)
        from the Rust luma-brightness path (``rust_brightness_sync``) in
        analytics. No-op when no event logger is wired."""
        if self._event_logger is None:
            return
        now = datetime.now(timezone.utc)
        last = self._last_log_at.get(light_id)
        if last is not None and (now - last).total_seconds() < SCREEN_SYNC_LOG_INTERVAL_S:
            return
        self._last_log_at[light_id] = now
        await self._event_logger.log_light_adjustment(
            light_id=light_id,
            hue_after=hue,
            sat_after=sat,
            ct_after=ct,
            bri_after=bri,
            mode_at_time=mode,
            trigger=trigger,
        )

    def last_applied_bri(self, light_id: str) -> float:
        """Last smoothed brightness applied to ``light_id`` (RustEventService's
        flinch borrows this as its dip baseline). Mid-value before first frame."""
        return self._last_bri.get(light_id, 100.0)

    @_leased_frame
    async def apply_rust_brightness(
        self,
        light_id: str,
        luma: int,
        period: Optional[str] = None,
        source: str = "desktop",
        tint: Optional[tuple[int, int, float]] = None,
    ) -> bool:
        """Drive a lamp's BRIGHTNESS from screen luma, holding a fixed ember color.

        The Rust profile's L2 path. Instead of mirroring the (chaotic)
        on-screen color, hold the ember color and map the whole-frame luminance
        onto the period's (floor, cap) envelope so the lamp dims when Rust goes
        dark and lifts on bright scenes. Reads the runtime-tunable instance
        knobs (``_rust_envelope`` / ``_rust_ember_*`` / ``_rust_luma_*``),
        seeded from the module defaults and live-adjustable via
        ``PUT /api/automation/rust-lighting``. EMA smoothing reuses the per-light
        state — hue/sat are constant, so only ``bri`` moves. Deliberately NO
        ambient lux lift: brightness is screen-driven, and the lux feedback loop
        (lamp brightens room → webcam reads brighter → lifts the cap) would
        fight the luma signal.

        Args:
            light_id: Target lamp; no-op if not in ``target_lights``.
            luma: Whole-frame brightness 0-255 (Rec.601) from the capture agent.
            period: Time period for the envelope lookup; falls back to night.
            source: Reporting source, recorded for status only.
            tint: Optional ``(hue, sat, bri_factor)`` for the Rust under-fire
                danger glow — replaces the ember hue/sat and scales the target
                brightness, while the lamp still rides the luma envelope (so the
                glow tracks scene brightness, just red-shifted). None = ember.
        """
        if light_id not in self._targets:
            return False
        light_env = self._rust_envelope.get(light_id, self._rust_envelope["2"])
        floor, cap = light_env.get(period or "night", light_env["night"])
        span = max(1, self._rust_luma_bright - self._rust_luma_dark)
        frac = max(0.0, min(1.0, (luma - self._rust_luma_dark) / span))
        target_bri = floor + (cap - floor) * frac
        if tint is not None:
            hue, sat, bri_factor = tint
            target_bri *= bri_factor
        else:
            hue, sat = self._rust_ember_hue, self._rust_ember_sat
        sh, ss, sb = self._smooth(light_id, float(hue), float(sat), target_bri)
        sent = {
            "on": True,
            "hue": int(sh),
            "sat": int(ss),
            "bri": int(sb),
            "transitiontime": 20,  # 2s — smooth brightness glide, no flicker
        }
        success = await self._set_light_serialized(light_id, sent)
        if success is not True:
            return False
        self._last_sent_state[light_id] = {
            "hue": int(sh), "sat": int(ss), "bri": int(sb),
        }
        if not self._record_source_write(source, light_id):
            return False
        await self._maybe_log_adjustment(
            light_id, int(sh), int(ss), int(sb), "gaming",
            trigger="rust_brightness_sync",
        )
        return True

    # ------------------------------------------------------------------
    # Runtime Rust-profile tuning (no-redeploy knob)
    # ------------------------------------------------------------------

    def get_rust_config(self) -> dict:
        """Return the live Rust luma-brightness config as a JSON-safe dict.

        Shape: ``{"envelope": {light: {period: [floor, cap]}}, "ember":
        {"hue", "sat"}, "luma": {"dark", "bright"}}``. Backs
        ``GET /api/automation/rust-lighting`` and is the exact shape
        ``apply_rust_config`` accepts (full or partial)."""
        return {
            "envelope": {
                lid: {period: list(fc) for period, fc in periods.items()}
                for lid, periods in self._rust_envelope.items()
            },
            "ember": {"hue": self._rust_ember_hue, "sat": self._rust_ember_sat},
            "luma": {"dark": self._rust_luma_dark, "bright": self._rust_luma_bright},
        }

    def apply_rust_config(self, cfg: dict) -> dict:
        """Merge a (possibly partial) Rust config into the live knobs.

        Only the keys present in ``cfg`` are touched — e.g. PUT just
        ``{"envelope": {"2": {"night": [50, 170]}}}`` to bump L2's night
        range, leaving everything else. Values are validated/clamped:
        bri floor/cap to [1, 254] with floor ≤ cap, hue to [0, 65535], sat
        to [0, 254], luma dark/bright to [0, 255] with dark < bright. Unknown
        light ids / periods are ignored. Returns the full resolved config
        (``get_rust_config()``)."""
        if not isinstance(cfg, dict):
            return self.get_rust_config()

        env = cfg.get("envelope")
        if isinstance(env, dict):
            for lid, periods in env.items():
                if lid not in self._rust_envelope or not isinstance(periods, dict):
                    continue
                for period, fc in periods.items():
                    if period not in self._rust_envelope[lid]:
                        continue
                    if not isinstance(fc, (list, tuple)) or len(fc) != 2:
                        continue
                    floor = max(1, min(254, int(fc[0])))
                    cap = max(1, min(254, int(fc[1])))
                    if floor > cap:
                        floor, cap = cap, floor
                    self._rust_envelope[lid][period] = [floor, cap]

        ember = cfg.get("ember")
        if isinstance(ember, dict):
            if ember.get("hue") is not None:
                self._rust_ember_hue = max(0, min(65535, int(ember["hue"])))
            if ember.get("sat") is not None:
                self._rust_ember_sat = max(0, min(254, int(ember["sat"])))

        luma = cfg.get("luma")
        if isinstance(luma, dict):
            if luma.get("dark") is not None:
                self._rust_luma_dark = max(0, min(255, int(luma["dark"])))
            if luma.get("bright") is not None:
                self._rust_luma_bright = max(0, min(255, int(luma["bright"])))
            # Keep dark < bright so the span never collapses/inverts.
            if self._rust_luma_dark >= self._rust_luma_bright:
                self._rust_luma_bright = self._rust_luma_dark + 1

        return self.get_rust_config()


class LaptopLoopbackCapture:
    """
    Opt-in laptop screen capture for the TV-on-laptop escape hatch.

    Runs a screen capture loop in-process on the laptop and POSTs colors to
    `localhost:8000/api/automation/screen-color` — same wire format as the
    desktop pc_agent. Disabled by default; toggled via
    `PUT /api/automation/screen-sync/laptop-enabled`.
    """

    def __init__(
        self,
        server_port: int = 8000,
        portal_helper_factory: Optional[Callable[[], _PortalCaptureProcess]] = None,
    ) -> None:
        self._url = f"http://localhost:{server_port}/api/automation/screen-color"
        self._task: Optional[asyncio.Task] = None
        self._running: bool = False
        self._capture_interval: float = 2.5
        self._last_delivery_success_at: Optional[datetime] = None
        self._last_delivery_error_at: Optional[datetime] = None
        self._last_delivery_error: Optional[str] = None
        self._consecutive_delivery_failures: int = 0
        self._last_delivery_error_logged_at: Optional[datetime] = None
        self._last_capture_success_at: Optional[datetime] = None
        self._last_capture_error_at: Optional[datetime] = None
        self._last_capture_error: Optional[str] = None
        self._consecutive_capture_failures: int = 0
        self._last_capture_error_logged_at: Optional[datetime] = None
        self._capture_backend = "portal" if sys.platform.startswith("linux") else "mss"
        self._capture_state = "stopped"
        self._portal_helper_factory = portal_helper_factory or _PortalCaptureProcess
        self._portal_helper: Optional[_PortalCaptureProcess] = None

    @property
    def running(self) -> bool:
        return self._running

    @property
    def capture_state(self) -> dict[str, str]:
        """Non-sensitive capture backend lifecycle state for status surfaces."""
        return {"backend": self._capture_backend, "state": self._capture_state}

    @property
    def delivery_health(self) -> dict[str, object]:
        """Bounded loopback delivery state for ScreenSync status."""
        return {
            "last_success_at": (
                self._last_delivery_success_at.isoformat()
                if self._last_delivery_success_at else None
            ),
            "last_error_at": (
                self._last_delivery_error_at.isoformat()
                if self._last_delivery_error_at else None
            ),
            "last_error": self._last_delivery_error,
            "consecutive_failures": self._consecutive_delivery_failures,
        }

    @property
    def capture_health(self) -> dict[str, object]:
        """Bounded screen-capture health, separate from localhost delivery."""
        return {
            "backend": self._capture_backend,
            "state": self._capture_state,
            "last_success_at": (
                self._last_capture_success_at.isoformat()
                if self._last_capture_success_at else None
            ),
            "last_error_at": (
                self._last_capture_error_at.isoformat()
                if self._last_capture_error_at else None
            ),
            "last_error": self._last_capture_error,
            "consecutive_failures": self._consecutive_capture_failures,
        }

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._capture_state = "starting"
        self._task = asyncio.create_task(self._loop())
        logger.info("Laptop screen sync loopback started")

    async def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self._capture_state = "stopped"
        logger.info("Laptop screen sync loopback stopped")

    async def _loop(self) -> None:
        if sys.platform.startswith("linux"):
            await self._portal_loop()
            return
        while self._running:
            try:
                rgb = await self._capture_color()
                if rgb is not None:
                    self._capture_state = "streaming"
                    await self._deliver_color(rgb)
            except asyncio.CancelledError:
                break
            await asyncio.sleep(self._capture_interval)

    async def _portal_loop(self) -> None:
        helper = self._portal_helper_factory()
        self._portal_helper = helper
        try:
            await helper.start()
            while self._running:
                message = await helper.read_message()
                if message["type"] == "state":
                    state = str(message["state"])
                    self._capture_state = state
                    error = message.get("error")
                    if state in {
                        "portal_unavailable", "permission_denied", "helper_failed",
                    }:
                        raise PortalCaptureError(
                            state, str(error or f"portal capture entered {state}"),
                        )
                    continue
                pixels = message["pixels"]
                if not isinstance(pixels, list):
                    raise PortalCaptureError("helper_failed", "portal frame was unavailable")
                rgb = await asyncio.to_thread(_pick_dominant, pixels, _LOOPBACK_PICKER)
                if rgb is None:
                    raise PortalCaptureError("helper_failed", "portal frame had no RGB sample")
                self._capture_state = "streaming"
                self._record_capture_success()
                await self._deliver_color(rgb)
        except asyncio.CancelledError:
            raise
        except PortalCaptureError as error:
            self._capture_state = error.state
            self._record_capture_failure(error)
        except Exception as error:
            self._capture_state = "helper_failed"
            self._record_capture_failure(
                PortalCaptureError("helper_failed", f"portal helper failed: {error}"),
            )
        finally:
            await helper.stop()
            self._portal_helper = None

    async def _capture_color(self) -> Optional[tuple[int, int, int]]:
        """Capture one RGB sample while keeping capture health observable."""
        try:
            rgb = await asyncio.to_thread(_capture_dominant_color)
            if rgb is None:
                raise RuntimeError("screen capture produced no usable RGB sample")
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self._record_capture_failure(error)
            return None
        self._record_capture_success()
        return rgb

    @staticmethod
    def _report_body(rgb: tuple[int, int, int]) -> dict[str, int | str]:
        """Build the current single-color ScreenColorReport wire shape."""
        return {"r": rgb[0], "g": rgb[1], "b": rgb[2], "source": "laptop"}

    async def _deliver_color(self, rgb: tuple[int, int, int]) -> None:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.post(self._url, json=self._report_body(rgb))
                response.raise_for_status()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self._record_delivery_failure(error)
        else:
            self._record_delivery_success()

    def _record_capture_success(self) -> None:
        recovered_failures = self._consecutive_capture_failures
        self._last_capture_success_at = datetime.now(timezone.utc)
        self._last_capture_error = None
        self._consecutive_capture_failures = 0
        if recovered_failures:
            logger.info(
                "Laptop loopback capture recovered after %d failed frame(s)",
                recovered_failures,
            )

    def _record_capture_failure(self, error: Exception) -> None:
        now = datetime.now(timezone.utc)
        self._last_capture_error_at = now
        self._last_capture_error = str(error)
        self._consecutive_capture_failures += 1
        if (
            self._last_capture_error_logged_at is None
            or (now - self._last_capture_error_logged_at).total_seconds()
            >= LOOPBACK_DELIVERY_LOG_INTERVAL_S
        ):
            logger.warning(
                "Laptop loopback capture failed (%d consecutive frame(s)): %s",
                self._consecutive_capture_failures,
                error,
            )
            self._last_capture_error_logged_at = now

    def _record_delivery_success(self) -> None:
        recovered_failures = self._consecutive_delivery_failures
        self._last_delivery_success_at = datetime.now(timezone.utc)
        self._last_delivery_error = None
        self._consecutive_delivery_failures = 0
        if recovered_failures:
            logger.info(
                "Laptop loopback delivery recovered after %d failed frame(s)",
                recovered_failures,
            )

    def _record_delivery_failure(self, error: Exception) -> None:
        now = datetime.now(timezone.utc)
        self._last_delivery_error_at = now
        self._last_delivery_error = str(error)
        self._consecutive_delivery_failures += 1
        if (
            self._last_delivery_error_logged_at is None
            or (now - self._last_delivery_error_logged_at).total_seconds()
            >= LOOPBACK_DELIVERY_LOG_INTERVAL_S
        ):
            logger.warning(
                "Laptop loopback delivery failed (%d consecutive frame(s)): %s",
                self._consecutive_delivery_failures,
                error,
            )
            self._last_delivery_error_logged_at = now


try:
    import numpy as np
    from sklearn.cluster import MiniBatchKMeans
    _HAS_KMEANS = True
except ImportError:
    _HAS_KMEANS = False


# Sticky-cluster state for the laptop-loopback picker. The single picker keeps
# a stable whole-frame color across adjacent captures.
_STICKY_DISTANCE: float = 60.0
_STICKY_SCORE_MARGIN: float = 0.08
_STICKY_STALENESS_SEC: float = 10.0  # dropped from 30s — fresher resets after scene cuts


class _LoopbackPicker:
    """Sticky-cluster state for the laptop loopback."""

    def __init__(self) -> None:
        # np.ndarray when populated; None before the first frame. Typed Any
        # because numpy is optional at import time.
        self.last_center: Any = None
        self.last_picked_at: float = 0.0


_LOOPBACK_PICKER = _LoopbackPicker()


def _pick_dominant(pixels, picker: "_LoopbackPicker") -> Optional[tuple[int, int, int]]:
    """K-means dominant-color pick with sticky bias.

    ``picker`` holds the prior whole-frame winner for temporal stability.
    """
    if not _HAS_KMEANS or len(pixels) < 5:
        if not pixels:
            return None
        # Simple average fallback
        r_total = sum(p[0] for p in pixels)
        g_total = sum(p[1] for p in pixels)
        b_total = sum(p[2] for p in pixels)
        count = len(pixels)
        return (r_total // count, g_total // count, b_total // count)

    import time as _time

    pixel_array = np.array(pixels, dtype=np.float32)
    kmeans = MiniBatchKMeans(
        n_clusters=5, batch_size=100, n_init=1, random_state=0,
    )  # type: ignore[arg-type]
    kmeans.fit(pixel_array)

    now = _time.time()
    prior = picker.last_center
    if prior is not None and now - picker.last_picked_at > _STICKY_STALENESS_SEC:
        prior = None

    scored = []
    for center in kmeans.cluster_centers_:
        r, g, b = center / 255.0
        _h, s, v = colorsys.rgb_to_hsv(r, g, b)
        if s > 0.2 and 0.15 < v < 0.85:
            score = s * 0.7 + (1.0 - abs(v - 0.5)) * 0.3
            scored.append((score, center))

    chosen = None
    if scored:
        scored.sort(key=lambda t: t[0], reverse=True)
        best_score, best_center = scored[0]
        if prior is not None:
            prior_score, prior_center = min(
                scored, key=lambda t: float(np.linalg.norm(t[1] - prior))
            )
            if (
                float(np.linalg.norm(prior_center - prior)) < _STICKY_DISTANCE
                and best_score - prior_score < _STICKY_SCORE_MARGIN
            ):
                chosen = prior_center
        if chosen is None:
            chosen = best_center

    if chosen is None and prior is not None:
        distances = [float(np.linalg.norm(c - prior)) for c in kmeans.cluster_centers_]
        nearest_idx = int(np.argmin(distances))
        # Tightened from `* 2` (120 RGB units) to bare distance (60) — wider
        # window held stale warm colors when scenes dropped to gray.
        if distances[nearest_idx] < _STICKY_DISTANCE:
            chosen = kmeans.cluster_centers_[nearest_idx]

    if chosen is None:
        largest = int(np.argmax(np.bincount(kmeans.labels_)))
        chosen = kmeans.cluster_centers_[largest]

    picker.last_center = chosen
    picker.last_picked_at = now

    return (int(chosen[0]), int(chosen[1]), int(chosen[2]))


def _mss_capture_kwargs() -> dict[str, str]:
    """Return explicit MSS display selection for the Latitude Linux service."""
    if sys.platform.startswith("linux"):
        return {"display": os.environ.get("DISPLAY") or ":0"}
    return {}


def _capture_dominant_color() -> Optional[tuple[int, int, int]]:
    """
    Capture the primary screen and extract one deterministic dominant color.

    Used by `LaptopLoopbackCapture`. The desktop agent has its own copy of
    this logic in `pc_agent/screen_sync_agent.py` — they're intentionally
    duplicated so the agent has zero backend dependencies.

    Returns one RGB triple when sampling succeeds. Capture-backend failures raise;
    an unusable pixel sample may still return ``None`` for the loop health layer.
    """
    try:
        import mss
    except ImportError as error:
        raise RuntimeError("mss not installed — cannot run laptop loopback") from error

    try:
        # systemd user services do not necessarily inherit DISPLAY from the
        # GNOME login session. MSS is X11-backed on Linux, so give it the
        # Latitude's conventional XWayland display when none was imported.
        with mss.mss(**_mss_capture_kwargs()) as sct:
            monitor = sct.monitors[1]  # Primary monitor
            screenshot = sct.grab(monitor)

            width = screenshot.width
            height = screenshot.height
            raw = screenshot.rgb

            # Downsample to ~50x30 grid — enough for K-means.
            step_x = max(1, width // 50)
            step_y = max(1, height // 30)

            # Ignore the outer edges and centered UI chrome/taskbar region.
            x_start = int(width * 0.20)
            x_end = int(width * 0.80)
            y_start = int(height * 0.20)
            y_end   = int(height * 0.80)

            pixels: list[tuple[int, int, int]] = []
            for y in range(y_start, y_end, step_y):
                for x in range(x_start, x_end, step_x):
                    idx = (y * width + x) * 3
                    if idx + 2 < len(raw):
                        pixels.append((raw[idx], raw[idx + 1], raw[idx + 2]))
            return _pick_dominant(pixels, _LOOPBACK_PICKER)

    except Exception as error:
        raise RuntimeError(f"screen capture failed: {error}") from error
