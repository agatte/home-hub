"""
Per-light target state calculator — pure functions over lookup tables.

Given a mode, time period, schedule, environment readings (lux,
zone, posture, weather), this module produces the per-light target
dict that ``AutomationEngine`` then dedupes, filters for overrides,
and ships to the Hue bridge.

Extracted from ``automation_engine.py`` so the engine itself can stay
focused on orchestration (mode resolution, override timeouts, fusion
voting, callback dispatch, effect lifecycle, bridge I/O). Every
function here is pure — no ``self``, no I/O, no service objects.
The engine reads state off services and threads primitives in.

The four most-grepped constants (``ACTIVITY_LIGHT_STATES``,
``EFFECT_AUTO_MAP``, ``DEFAULT_MODE_BRIGHTNESS``,
``MODE_TRANSITION_TIME``) are re-exported from
``backend.services.automation_engine`` for back-compat with callers
that imported them from there.
"""
from __future__ import annotations

from backend.services.desk_visual_comfort import DESK_WATCHING_FILL
from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Any, Mapping, Optional
from zoneinfo import ZoneInfo

# Indianapolis timezone — Indiana doesn't follow standard Eastern DST.
# Re-declared here (rather than imported from automation_engine) so
# this module has no engine dependency.
TZ = ZoneInfo("America/Indiana/Indianapolis")


# ---------------------------------------------------------------------------
# Fixture inventory — single source of truth for "every light in the apartment"
# ---------------------------------------------------------------------------

# Light ID → human-readable room mapping. Adding a new fixture is a
# single-edit change here; both this module and automation_engine.py
# derive their iteration tuples from this dict.
LIGHT_IDS: dict[str, str] = {
    "living_room": "1",
    "bedroom_lamp_left": "2",
    "kitchen_front": "3",
    "kitchen_back": "4",
    "bedroom_lamp_right": "5",
    "plant_wash": "6",
}

# Canonical tuple of every fixture ID. Use this anywhere operational
# code needs to iterate over "all lights" so a 5→6 expansion is a
# single LIGHT_IDS edit rather than a tree-wide audit of hardcoded
# tuples.
ALL_LIGHT_IDS: tuple[str, ...] = tuple(LIGHT_IDS.values())

# The legacy idle/time schedule predates Plant Wash. Keep its ordinary-bulb
# targets on the original fixtures only; Plant Wash has an explicit
# conservative target at that call site instead of inheriting a uniform state.
LEGACY_TIME_BASED_LIGHT_IDS: tuple[str, ...] = (
    "1", "2", "3", "4", "5",
)

# Relax drift is a deliberately aesthetic, pre-Plant-Wash fixture effect.
# Plant Wash remains static under its reviewed mode/atmosphere ownership.
RELAX_DRIFT_LIGHT_IDS: tuple[str, ...] = (
    "1", "2", "3", "4", "5",
)

# Automatic Hue v2 effects preserve the reviewed five-fixture scope. Newly
# installed fixtures must opt in after a deliberate effect-capability review;
# Plant Wash is intentionally static and absent from this tuple.
AUTOMATIC_EFFECT_LIGHT_IDS: tuple[str, ...] = ("1", "2", "3", "4", "5")


# ---------------------------------------------------------------------------
# Mode brightness multipliers
# ---------------------------------------------------------------------------

# Default per-mode brightness multiplier (1.0 = unchanged). Settings UI
# exposes these as 0.3..1.5 sliders persisted in mode_brightness_config.
DEFAULT_MODE_BRIGHTNESS: dict[str, float] = {
    "gaming": 1.0,
    "working": 1.0,
    "watching": 1.0,
    "relax": 1.0,
    "cooking": 1.0,
    "social": 1.0,
    "gameday": 1.0,
    "pregameday": 1.0,
}


# ---------------------------------------------------------------------------
# Mode transition speeds (deciseconds: 10 = 1 second)
# ---------------------------------------------------------------------------

MODE_TRANSITION_TIME: dict[str, int] = {
    "working":  20,   # 2s smooth
    "gaming":    5,   # 0.5s snappy
    "watching": 30,   # 3s cinematic fade
    "relax":    50,   # 5s gentle
    "social":   10,   # 1s
    "sleeping": 50,   # 5s gradual
    "cooking":  10,   # 1s — kitchen lights up the moment you tap the tile
    "idle":     20,   # 2s
    "gameday":  10,   # 1s snap — celebration windows are time-sensitive
    "pregameday": 40, # 4s slow build — anticipation, not a snap (GAMEDAY_SPEC §10.4)
}


# ---------------------------------------------------------------------------
# Ambient lux adaptive brightness
# ---------------------------------------------------------------------------

# Modes where camera-derived ambient adaptation is applied. SCOPED TO RELAX
# ONLY (2026-05-30): the sole camera (Latitude) sees the living-room couch,
# and relax is the couch/living-room mode — its lux reading matches the room
# being lit. working / gaming / watching are bedroom-desk/projector modes the
# living-room camera CANNOT see, so scaling their lamps by couch lux is
# cross-room contamination (a bright living-room window was dimming the
# windowed-but-blinds-closed bedroom). Removed until per-room lux exists
# (desktop-webcam bedroom sampler — see project_lighting_ml_audit_2026_05_30).
# The pure compatibility helper applies one scalar. The engine restricts its
# Latitude result to L1 and paired L3/L4; bedroom fixtures use their own channel.
LUX_MODES = frozenset(("relax",))

# Piecewise-linear curve mapping camera-derived ambient brightness
# (gray.mean, 0–255) to a brightness multiplier. Dark rooms (low lux)
# lift brightness; bright rooms dim. Low-end anchor (20.0, 1.30) gives
# overcast-day rooms more headroom than the original (40, 1.15) ceiling
# — needed for the heavy-rain case where the lamp at +15% still felt
# dim against a darker-than-baseline room.
LUX_CURVE: list[tuple[float, float]] = [
    (20.0, 1.30), (40.0, 1.20), (90.0, 1.00), (180.0, 0.85),
]
# The neutral anchor — lux value where multiplier = 1.00. Used by the
# baseline-shift in lux_to_multiplier so an uncalibrated room (default
# baseline=90) lands neutral here, and a calibrated room shifts the
# whole curve so its baseline_lux maps onto this point.
LUX_NEUTRAL_LUX = 90.0
# Raised 2026-05-17 from 0.03 → 0.08. At 0.03, low-amplitude EMA jitter
# (zone-weighted half-frame sampling adds variance) constantly crossed
# the dead-band, generating ~230 sub-perceptual bri re-pushes per 30min
# during a stable room. 0.08 sits near the perceptual just-noticeable-
# difference for brightness at mid-range; real lux shifts (sunset, room
# light flipped, weather change) still cross promptly.
LUX_MULT_EPSILON = 0.08      # Skip re-apply if multiplier change < 8%
LUX_STALE_SECONDS = 30       # Ignore readings older than this

# Weather-class baseline shift applied at apply_lux_multiplier time. POSITIVE
# values RAISE the effective baseline so the same measured lux looks deeper
# into "below baseline" territory — the LUX_CURVE trips earlier into the
# lift region, defeating the 8% dead-band that would otherwise suppress a
# small lux drop during gloomy weather. Real-world: a thunderstorm dropping
# the room from baseline=143 to ema_lux=134 (6.5% drop, inside dead-band,
# no boost) becomes effective baseline 173 vs lux 134 — 22% effective drop,
# multiplier lifts to ~1.16. Layer 2 of the weather-aware brightness work.
LUX_WEATHER_BASELINE_SHIFT: dict[str, float] = {
    "thunderstorm": 30.0,
    "rain":         15.0,
    "clouds":       10.0,
    "snow":          8.0,    # high albedo offsets some darkening
    "golden_hour":   0.0,
    "clear":         0.0,
}


def lux_to_multiplier(lux: float, baseline: float = 90.0) -> float:
    """Piecewise-linear interpolation across LUX_CURVE anchors.

    The ``baseline`` argument shifts the curve so the user's calibrated
    "normal room" reading lands at the neutral anchor (multiplier = 1.00).
    Default baseline of 90 matches the raw LUX_CURVE anchors — used when
    no calibration baseline is available yet.

    Clamps to the first/last anchor's multiplier when lux is outside the
    anchor range. Dark rooms (low lux) lift brightness; bright rooms dim.
    """
    effective = lux - baseline + LUX_NEUTRAL_LUX
    if effective <= LUX_CURVE[0][0]:
        return LUX_CURVE[0][1]
    if effective >= LUX_CURVE[-1][0]:
        return LUX_CURVE[-1][1]
    for (x0, y0), (x1, y1) in zip(LUX_CURVE, LUX_CURVE[1:]):
        if x0 <= effective <= x1:
            frac = (effective - x0) / (x1 - x0) if x1 != x0 else 0.0
            return y0 + frac * (y1 - y0)
    return 1.0  # Unreachable


# General/Idle at a physically established Desk uses the bedroom camera's
# calibrated lux as a comfort envelope, not as authority over other rooms.
# At the calibrated baseline, desk fixtures sit at 80% of their authored
# maxima; a genuinely dark bedroom may recover the authored values, while a
# bright bedroom can dim them to 70%. L2 remains the functional source and L5
# remains subordinate; #251's final L5 ceiling still applies afterward.
GENERAL_DESK_LUX_NEUTRAL_SCALE = 0.80
GENERAL_DESK_LUX_MIN_SCALE = 0.70
GENERAL_DESK_LUX_MAX_SCALE = 1.00
GENERAL_DESK_LUX_LIGHT_IDS = frozenset({"2", "5"})


def apply_general_desk_lux_balance(
    state: dict[str, Any], lux: Optional[float], baseline: Optional[float],
) -> dict[str, Any]:
    """Bound General desk fixtures using room-correct calibrated bedroom lux."""
    if lux is None or baseline is None or baseline <= 0 or not _is_per_light_dict(state):
        return state
    raw = lux_to_multiplier(float(lux), float(baseline))
    scale = max(
        GENERAL_DESK_LUX_MIN_SCALE,
        min(GENERAL_DESK_LUX_MAX_SCALE, raw * GENERAL_DESK_LUX_NEUTRAL_SCALE),
    )
    result = {lid: dict(light) for lid, light in state.items()}
    for light_id in GENERAL_DESK_LUX_LIGHT_IDS:
        light = result.get(light_id)
        if not light or light.get("on", True) is False or "bri" not in light:
            continue
        light["bri"] = max(1, min(254, int(round(int(light["bri"]) * scale))))
    return result


DESK_COLORED_FILL = {"evening": 160, "night": 120, "late_night": 95}


def apply_desk_camera_fill(state, mode, period, lux, baseline, *, eligible=False, floor_override=None):
    """Bounded L2 floor under an existing final physical lease (#370).

    Candidate Hue values, not photometric claims. Quantized lux bands avoid
    reacting to small EMA jitter. Missing data is neutral; lux never locates a
    person, turns on a light, converts screen color, or changes L5.
    """
    light = state.get("2", {})
    colored = mode in {"gaming", "relax", "social"} and "ct" not in light and all(
        isinstance(light.get(key), (int, float)) and low <= light[key] <= high
        for key, low, high in (("hue", 0, 65535), ("sat", 0, 254))
    )
    floors = DESK_COLORED_FILL if colored else DESK_WATCHING_FILL
    if not eligible or mode not in {"general", "working", "watching", "gaming", "relax", "social", "cooking"} or period not in floors:
        return state
    if (light.get("on") is not True or (not colored and ("hue" in light or "sat" in light
            or not isinstance(light.get("ct"), (int, float))
            or not 333 <= light["ct"] <= 500))
            or not isinstance(light.get("bri"), (int, float))
            or not 1 <= light["bri"] <= 254):
        return state
    floor = floors[period] if floor_override is None else floor_override
    scale = 1.0
    if lux is not None and baseline is not None and baseline > 0:
        ratio = lux / baseline
        # Broad bands complement camera EMA and downstream target deduplication.
        scale = 1.10 if ratio < 0.5 else 0.90 if ratio > 1.5 else 1.0
    # Never cut brighter authored targets to our ceiling; only new increments
    # are bounded to 200. A bright room can reduce an on target by at most 10%.
    target = max(round(floor * scale), min(max(200, light["bri"]), round(light["bri"] * scale)))
    if colored:
        # Saturated light is not equivalent to warm white at the same bri.
        # Only raise its bounded floor; never dim or rescale authored colors.
        target = max(light["bri"], min(176, round(floor * scale)))
    if light["bri"] == target:
        return state
    return {**state, "2": {**light, "bri": target}}


# ---------------------------------------------------------------------------
# Baseline-relative path-light brightness (D1)
# ---------------------------------------------------------------------------
# Desk-exit + transit path lighting scale their navigation brightness by how
# dark the *destination* room actually is, instead of a single fixed value.
# Driven by the Latitude (living-room) camera, whose lux reading is
# room-correct for the boosted fixtures (L1 living-room lamp + L3/L4 kitchen
# pendants). Darkness ratio ``d = clamp((baseline - lux)/baseline, 0, 1)``:
#   d→0  room already at (or above) its calibrated bright baseline → minimal
#        path light (lo); d→1  pitch black → max navigational boost (hi).
# Anchors are a lighting-curator design pass (2026-06-01); rationale +
# floor/ceiling reasoning in docs/PRESENCE_LIGHTING_SCENARIOS.md Part 7.5.
# Kitchen rows feed BOTH L3+L4 from one value (kitchen-pair rule); compute
# the bri once, then copy to both. ``lux``/``baseline`` None → fixed fallback
# so a camera outage degrades to exactly the pre-D1 behavior.
#
# (kind, period) → (lo, hi). kind ∈ {desk_exit_kitchen, corridor_l1,
# corridor_kitchen, transit_l1, transit_kitchen}. Transit collapses its
# day/evening/night tier onto "evening" and its late_night tier onto "night"
# (the service only distinguishes late_night vs not).
PATH_LIGHT_CURVE: dict[tuple[str, str], tuple[int, int]] = {
    ("desk_exit_kitchen", "evening"):   (55, 140),
    ("desk_exit_kitchen", "night"):     (30, 70),
    ("corridor_l1", "late_night"):      (48, 100),
    ("corridor_kitchen", "late_night"): (25, 45),
    ("transit_l1", "evening"):          (55, 130),
    ("transit_l1", "night"):            (45, 70),
    ("transit_kitchen", "evening"):     (40, 90),
    ("transit_kitchen", "night"):       (25, 45),
}


# Shared schedule ownership for desk exit and transit. Daytime belongs
# to transit, including an early morning ramp before sunrise.
NAVIGATION_DESK_STICKY_SECONDS = 15
KITCHEN_MODES = frozenset({"working", "idle", "gaming", "watching"})
KITCHEN_PERIODS = frozenset({"evening", "night", "late_night"})


def presence_authority_ready(cam_status: dict) -> bool:
    """Whether camera absence can be treated as real evidence."""
    explicit = cam_status.get("presence_authority_ready")
    if explicit is not None:
        return bool(explicit)
    return cam_status.get("last_detection") in {"present", "absent"}


def path_light_brightness(
    lux: Optional[float],
    baseline: Optional[float],
    period: str,
    *,
    kind: str,
    fallback: int,
) -> int:
    """Baseline-relative navigation brightness for D1 path lighting.

    Returns ``fallback`` (the legacy fixed constant) when ``lux``/``baseline``
    are unavailable (camera down, uncalibrated, or stale — the caller
    resolves freshness via ``_read_fresh_camera_lux``) or when no curve
    anchor exists for ``(kind, period)``. So a camera outage degrades to
    exactly the pre-D1 fixed behavior.

    Brightness interpolates ``lo + d*(hi - lo)`` where
    ``d = clamp((baseline - lux)/baseline, 0, 1)`` — 0 when the room is at
    (or above) its calibrated bright baseline, 1 at pitch black. The caller
    samples lux ONCE before boosting (measure-then-hold), so the boosted
    fixtures don't feed back into the reading and oscillate.
    """
    if lux is None or baseline is None or baseline <= 0:
        return fallback
    anchors = PATH_LIGHT_CURVE.get((kind, period))
    if anchors is None:
        return fallback
    lo, hi = anchors
    d = max(0.0, min(1.0, (baseline - lux) / baseline))
    return int(round(lo + d * (hi - lo)))


# ---------------------------------------------------------------------------
# Time-period rollover for fades + activity_light_states lookup
# ---------------------------------------------------------------------------

WINDDOWN_RAMP_MINUTES = 30  # Duration of evening → night fade (minutes)


# ---------------------------------------------------------------------------
# Activity light states — time-aware per-light states
# ---------------------------------------------------------------------------
# Structure: mode → time_period → per-light state dict
# Time periods: "day", "evening", "night", "late_night"
# Social mode is flat (no time keys) — routed through party sub-modes.

_LIGHT_OFF = {"on": False}

# Auto-activate effects based on mode + time period.
# Each cell is either:
#   None           — no effect
#   {"effect": name, "lights": None}          — apply to all mapped lights
#   {"effect": name, "lights": ["1", "2"]}    — apply to specific v1 light IDs only
# Relax and Watching are intentionally static in every time period. Dynamic
# effects remain available only through explicit user effect commands;
# autonomous modes must not compete with their static palette or ScreenSync.
# Social is likewise static.
EFFECT_AUTO_MAP: dict[str, dict[str, dict[str, Any] | None]] = {
    "relax": {
        "day": None,
        "evening": None,
        "night": None,
        "late_night": None,
    },
    "working":  {"day": None, "evening": None, "night": None},
    "gaming":   {"day": None, "evening": None, "night": None},
    "cooking":  {"day": None, "evening": None, "night": None},
    "watching": {
        "day": None,
        "evening": None,
        "night": None,
        "late_night": None,
    },
    # Gameday — fully custom CelebrationOrchestrator sequences own all
    # visual effects during plays (Decision 1.3a in docs/GAMEDAY_SPEC.md).
    # Auto-effect map stays None across periods.
    "gameday":  {"day": None, "evening": None, "night": None, "late_night": None},
    # Pregameday — silent visual build (T-60 to T-30). No animated effects;
    # static palette only. Weather can still overlay if the period defaults
    # to None (e.g. thunderstorm→sparkle) — that's a feature, not a bug,
    # since lightning-and-Colts-blue is on-brand.
    "pregameday": {"day": None, "evening": None, "night": None, "late_night": None},
}


ACTIVITY_LIGHT_STATES: dict[str, dict[str, Any]] = {
    # L5 ("Bedroom Lamp Right", clear housing, desk-side) added 2026-05-11.
    # Phase A landed L5 = L2 mirror placeholder; Phase C (curator design pass,
    # 2026-05-11) ships distinct L5 values across gaming/watching/relax to
    # exploit the clear-housing aesthetic — bulb visible, sat reads sharper,
    # warm-whites more "candle-y." Modes where L5 still mirrors L2 (working,
    # cooking, gameday, social, watching-day) are either curator-approved
    # mirror (matched task pair) or out-of-scope for Phase C.
    # -- General / internal idle projection -----------------------------
    # General is the deliberate Home+awake fallback when no stronger semantic
    # Activity is established. It is not human inactivity. Keep a useful
    # surround while preserving fixture physics: shaded L2 carries the desk
    # load; clear-housing L5 stays a subordinate, warmer accent. Values are
    # conservative #136 calibration candidates and intentionally leave L6 off.
    "general": {
        "day": {
            "1": {"on": True, "bri": 140, "ct": 286},
            "2": {"on": True, "bri": 190, "ct": 250},
            "3": {"on": True, "bri": 90,  "ct": 286},
            "4": {"on": True, "bri": 90,  "ct": 286},
            "5": {"on": True, "bri": 90,  "ct": 286},
            "6": _LIGHT_OFF,
        },
        "evening": {
            "1": {"on": True, "bri": 80,  "ct": 400},
            # Keep the shaded L2 useful after the actual sunset; the prior
            # 130 target caused an observed room-wide twilight drop (#370).
            "2": {"on": True, "bri": 170, "ct": 370},
            "3": {"on": True, "bri": 45,  "ct": 400},
            "4": {"on": True, "bri": 45,  "ct": 400},
            "5": {"on": True, "bri": 55,  "ct": 420},
            "6": _LIGHT_OFF,
        },
        "night": {
            "1": {"on": True, "bri": 45,  "ct": 454},
            "2": {"on": True, "bri": 90,  "ct": 400},
            "3": _LIGHT_OFF,
            "4": _LIGHT_OFF,
            "5": {"on": True, "bri": 35,  "ct": 470},
            "6": _LIGHT_OFF,
        },
        "late_night": {
            "1": {"on": True, "bri": 35,  "ct": 470},
            "2": {"on": True, "bri": 70,  "ct": 420},
            "3": _LIGHT_OFF,
            "4": _LIGHT_OFF,
            "5": {"on": True, "bri": 25,  "ct": 500},
            "6": _LIGHT_OFF,
        },
    },
    # ── Gaming ────────────────────────────────────────────────────────
    # Retuned 2026-05-05: blue palette (hue 46920–50000) is intentional and
    # maps onto the room's existing teal accents, but saturation 220–240
    # was overcooked — the warm-wood + cream textile palette can't absorb
    # that much pure blue. Sat dropped to 180; same hue band, less visual
    # weight. Added an explicit late_night state that warms toward relax-
    # adjacent values for past-23:00 sessions.
    "gaming": {
        # L5 Phase C 2026-05-11: hue shifts toward room's teal accent (~48000)
        # vs L2's Colts-blue (46920) — L1 lamp base + monstera pot teal benefit
        # when L5 echoes them. Bri stepped back (peripheral vs L2 screen-adjacent
        # primary). Sat lowered because seeded glass pops sat more than fabric —
        # sat=200 produced aggressive bleed in bedroomLampRightGamingDay.jpeg.
        # Stage-2 2026-05-31 (curator agent a976374): L5 static bri lowered to a
        # RESTING FLOOR (90/75/65/50 day/eve/night/late) so the screen-sync caps
        # can sit ABOVE it and LIFT L5 on vivid frames instead of dragging it
        # down (the static>cap inversion that read as "dim").
        # Kitchen teal correction 2026-05-31 PM (curator agent ac3c86e): hue
        # 50000->44000 (Stage 2) was still ~86% toward blue and read as light-
        # blue, only ~3000 off L1/L2's 47000/46920 — not its own accent. Moved
        # to 39500 (genuine teal/cyan-green, ~7400 below the gaming blue) +
        # sat bumped (teal desaturates toward white faster than blue, so it
        # needs more sat to hold color): 170/180/185/165 -> 185/195/200/180.
        # Echoes the L1 ceramic base + monstera pot; live-previewed + approved.
        # Daytime Gaming is functional fill, not mood lighting. Saturated
        # blue/teal consumes too much of the
        # apartment's daytime light budget. Hold a coherent 3500K neutral
        # white across the room; weather/lux may still lift brightness only.
        # Evening and night keep the surround accents. The shade and glass
        # stay warm and steady beside the monitor.
        "day": {
            "1": {"on": True, "bri": 130, "ct": 286},
            "2": {"on": True, "bri": 240, "ct": 286},
            "3": {"on": True, "bri": 30,  "ct": 286},
            "4": {"on": True, "bri": 30,  "ct": 286},
            "5": {"on": True, "bri": 90,  "ct": 286},
            "6": {"on": True, "bri": 90,  "ct": 286},
        },
        # Surround floor raised 2026-05-30 (lighting-curator stage-1, advisory
        # agent a627831): L1 + kitchen L3/L4 lifted across evening/night/
        # late_night so the gaming room isn't a near-black cave that turns any
        # brighter desk lamp into a glare point against the dark surround
        # (bedroomGamingBothLampsEvningGaming.JPEG). L2/L5 unchanged this
        # stage. Kitchen pair stays matched. Lands true now that gaming was
        # dropped from LUX_MODES (no more living-room-camera dimming).
        "evening": {
            # #370: sunset is not bedtime. Keep the functional surround warm
            # white while active; L5 shares the bedroom warmth, L6 retains the accent.
            # Candidate values require lived calibration, not photometry.
            "1": {"on": True, "bri": 145, "ct": 370},
            "2": {"on": True, "bri": 178, "ct": 370},
            "3": {"on": True, "bri": 100, "ct": 370},
            "4": {"on": True, "bri": 100, "ct": 370},
            "5": {"on": True, "bri": 75,  "ct": 370},
            "6": {"on": True, "bri": 185, "hue": 45000, "sat": 165},
        },
        "night": {
            "1": {"on": True, "bri": 50,  "hue": 47000, "sat": 190},
            "2": {"on": True, "bri": 105, "ct": 370},
            "3": {"on": True, "bri": 25,  "hue": 39500, "sat": 190},
            "4": {"on": True, "bri": 25,  "hue": 39500, "sat": 190},
            "5": {"on": True, "bri": 34,  "ct": 425},
            "6": {"on": True, "bri": 170, "hue": 46500, "sat": 165},
        },
        # The shaded L2 carries the keyboard fill. Clear glass stays softer
        # and warmer. Keep the room accents and authored title profiles.
        "late_night": {
            "1": {"on": True, "bri": 45,  "hue": 47000, "sat": 150},
            "2": {"on": True, "bri": 80,  "ct": 400},
            "3": {"on": True, "bri": 18,  "hue": 39500, "sat": 160},
            "4": {"on": True, "bri": 18,  "hue": 39500, "sat": 160},
            "5": {"on": True, "bri": 22,  "ct": 454},
            "6": {"on": True, "bri": 90,  "hue": 64000, "sat": 185},
        },
    },
    # ── Working ───────────────────────────────────────────────────────
    # L5 Phase C pass-3 (2026-05-12) — workingBothLampsLateNight.JPEG showed
    # that at L5=L2 mirror values, L5's clear housing reads COOLER and
    # BRIGHTER than L2's fabric shade despite identical bri/ct (transparent
    # enclosure emits raw bulb output; fabric diffuses + holds it). Net
    # effect was "two different temperature sources fighting" not "flat-lit
    # twin." Gradient corrects by warming + dimming L5 to pull it toward L2's
    # apparent warmth — creates a deliberate ambient step-back instead of
    # accidental brightness incoherence. Pattern: L1 fill ≈ L5 ambient
    # step-back < L2 dominant.
    "working": {
        "day": {
            "1": {"on": True, "bri": 180, "ct": 233},
            "2": {"on": True, "bri": 254, "ct": 210},
            "3": {"on": True, "bri": 140, "ct": 250},
            "4": {"on": True, "bri": 140, "ct": 250},
            # L5 day: bri step-back from 254, ct=233 matches L1 to avoid a
            # dual-CT fight in the desk zone (L2 at ct=210 is the daytime
            # exception; L1+L5 anchor at 233 for coherence).
            "5": {"on": True, "bri": 220, "ct": 233},
            "6": {"on": True, "bri": 100, "ct": 286},
        },
        "evening": {
            "1": {"on": True, "bri": 100, "ct": 370},
            "2": {"on": True, "bri": 180, "ct": 333},
            "3": {"on": True, "bri": 60,  "ct": 400},
            "4": {"on": True, "bri": 60,  "ct": 400},
            # L5 evening: dim + warm step-back (fixture physics already
            # push L5 cooler at mirror values; correction reverses it).
            "5": {"on": True, "bri": 140, "ct": 370},
            "6": {"on": True, "bri": 65, "ct": 400},
        },
        "night": {
            "1": {"on": True, "bri": 45,  "ct": 440},
            "2": {"on": True, "bri": 105, "ct": 370},
            "3": _LIGHT_OFF,
            "4": _LIGHT_OFF,
            # L5 night: depth gradient — L2 stays dominant desk read,
            # L5 sits in ambient layer alongside L1.
            "5": {"on": True, "bri": 60,  "ct": 420},
            "6": _LIGHT_OFF,
        },
        # Distinct from night: warmer and slightly brighter so 1am+ desk
        # work stays readable without falling back to relax-dim. Kitchen
        # stays off; this is desk-only late-night functional lighting.
        "late_night": {
            "1": {"on": True, "bri": 45,  "ct": 454},
            "2": {"on": True, "bri": 95,  "ct": 400},
            "3": _LIGHT_OFF,
            "4": _LIGHT_OFF,
            # L5 late_night: clear housing reads bright from the desk, so keep
            # it as a warm low accent while L2 carries the task read.
            "5": {"on": True, "bri": 40, "ct": 470},
            "6": _LIGHT_OFF,
        },
    },
    # ── Watching ──────────────────────────────────────────────────────
    "watching": {
        # Day CT bumped 320→286 (3500K) to match cooking — projector food
        # scenes read more accurate at 286 mirek; 320K was slightly cool
        # for daytime color rendition.
        "day": {
            "1": {"on": True, "bri": 80,  "ct": 286},
            "2": {"on": True, "bri": 70,  "ct": 333},
            "3": {"on": True, "bri": 30,  "ct": 333},
            "4": {"on": True, "bri": 30,  "ct": 333},
            "5": {"on": True, "bri": 70,  "ct": 333},
            "6": {"on": True, "bri": 65,  "ct": 333},
        },
        # L5 Phase C 2026-05-11: dimmer + warmer than L2 in watching evening/
        # night. Seated user-perspective photo shows L5 in line-of-sight peripheral
        # vision when projector is on — at L2-matched bri the visible bulb would
        # glare. Pulled bri below the projector-safe floor, ct pushed warmer to
        # blend into ambient darkness without competing with the screen.
        "evening": {
            "1": {"on": True, "bri": 55,  "ct": 400},
            "2": {"on": True, "bri": 30,  "ct": 400},
            "3": _LIGHT_OFF,
            "4": _LIGHT_OFF,
            "5": {"on": True, "bri": 15,  "ct": 454},
            "6": {"on": True, "bri": 35,  "ct": 454},
        },
        "night": {
            "1": {"on": True, "bri": 45,  "ct": 454},
            "2": {"on": True, "bri": 20,  "ct": 454},
            "3": _LIGHT_OFF,
            "4": _LIGHT_OFF,
            "5": {"on": True, "bri": 12,  "ct": 500},
            "6": {"on": True, "bri": 20,  "ct": 500},
        },
    },
    # ── Social ────────────────────────────────────────────────────────
    # "Velvet Speakeasy" — retuned 2026-05-05. L3/L4 burnt-orange dropped
    # from sat254/bri70 to sat210/bri55: max saturation overpowered the
    # sage accent palette and pulled the kitchen into a too-loud focal
    # point. Lower sat lets olive breathe; lower bri keeps it ambient,
    # not center-stage. L1 (dusty rose) and L2 (cognac amber) unchanged.
    # NOTE 2026-05-12: L1 social `bri=140, hue=58500, sat=160` reads as violet
    # wall-flood from the hallway angle (curator pass 2 surfaced this from
    # socialBothLampsLookingIntoBedroom.jpeg — analogous to weirdOldMode.JPEG
    # anti-pattern). L1 retune is queued as a separate follow-up; L5 change
    # below is the only social edit shipped now.
    "social": {
        "1": {"on": True, "bri": 140, "hue": 58500, "sat": 160},
        "2": {"on": True, "bri": 120, "hue": 6500,  "sat": 200},
        "3": {"on": True, "bri": 55,  "hue": 4000,  "sat": 210},
        "4": {"on": True, "bri": 55,  "hue": 4000,  "sat": 210},
        # L5 Phase C pass-2 2026-05-12: lighter cognac (hue 7500 vs L2's 6500)
        # and lower sat (185 vs L2's 200) — seeded glass amplifies sat, so
        # stepping back gives same perceived warmth without overpowering L2's
        # soft fabric wash. Bri 140 > L2's 120 compensates for fixture
        # perceived-output gap; the seated photo already showed L5 reading
        # slightly brighter at equal bri, so 140 there exaggerates that
        # deliberately into a foreground-vs-background pair.
        "5": {"on": True, "bri": 140, "hue": 7500,  "sat": 185},
        "6": {"on": True, "bri": 175, "hue": 64000, "sat": 185},
    },
    # ── Gameday ──────────────────────────────────────────────────────
    # PLACEHOLDER values — slice B's CelebrationOrchestrator authoring
    # finalizes these alongside per-event sequences. Baseline applies
    # between plays / at halftime; CelebrationOrchestrator overrides
    # during TD / FG / kickoff / end-of-game.
    #
    # Design intent: Colts royal blue accent on L1 (hue ~47000) +
    # warm-amber fill on L2 + matched warm pendants on L3/L4 (kitchen
    # pair, Rule 1). HSB throughout (Rule 4). Saturation moderated to
    # coexist with the warm-earthy room (Rule 5). Lighting curator
    # review owed before slice B commits real values.
    "gameday": {
        "day": {
            "1": {"on": True, "bri": 150, "hue": 47000, "sat": 185},
            "2": {"on": True, "bri": 200, "hue": 8000,  "sat": 130},
            "3": {"on": True, "bri": 140, "hue": 8000,  "sat": 130},
            "4": {"on": True, "bri": 140, "hue": 8000,  "sat": 130},
            "5": {"on": True, "bri": 200, "hue": 8000,  "sat": 130},
            "6": {"on": True, "bri": 150, "hue": 47000, "sat": 170},
        },
        "evening": {
            "1": {"on": True, "bri": 110, "hue": 47000, "sat": 200},
            "2": {"on": True, "bri": 150, "hue": 7000,  "sat": 160},
            "3": {"on": True, "bri": 60,  "hue": 7000,  "sat": 160},
            "4": {"on": True, "bri": 60,  "hue": 7000,  "sat": 160},
            "5": {"on": True, "bri": 150, "hue": 7000,  "sat": 160},
            "6": {"on": True, "bri": 120, "hue": 47000, "sat": 180},
        },
        "night": {
            "1": {"on": True, "bri": 70,  "hue": 47000, "sat": 200},
            "2": {"on": True, "bri": 100, "hue": 6500,  "sat": 200},
            "3": {"on": True, "bri": 30,  "hue": 6500,  "sat": 200},
            "4": {"on": True, "bri": 30,  "hue": 6500,  "sat": 200},
            "5": {"on": True, "bri": 100, "hue": 6500,  "sat": 200},
            "6": {"on": True, "bri": 85,  "hue": 47000, "sat": 180},
        },
        "late_night": {
            "1": {"on": True, "bri": 50,  "hue": 47000, "sat": 200},
            "2": {"on": True, "bri": 70,  "hue": 6000,  "sat": 200},
            "3": {"on": True, "bri": 18,  "hue": 6000,  "sat": 180},
            "4": {"on": True, "bri": 18,  "hue": 6000,  "sat": 180},
            "5": {"on": True, "bri": 70,  "hue": 6000,  "sat": 200},
            "6": {"on": True, "bri": 60,  "hue": 47000, "sat": 170},
        },
    },
    # ── Pregameday ────────────────────────────────────────────────────
    # T-60 to T-30 silent visual build (GAMEDAY_SPEC §10.2). Sister
    # palette to gameday, dialed back ~15-20% on saturation: Colts blue
    # clearly present on L1 (hue 47000) but a notch less committed than
    # gameday's _COLTS_BLUE_SAT=215 commitment; warm-amber fill on L2 +
    # kitchen pair L3≡L4 a hair softer than gameday so the room reads as
    # "building toward" rather than "fully arrived." Curator iteration
    # on real values pre-preseason tracked at GH #8.
    "pregameday": {
        "day": {
            "1": {"on": True, "bri": 140, "hue": 47000, "sat": 170},
            "2": {"on": True, "bri": 180, "hue": 8500,  "sat": 105},
            "3": {"on": True, "bri": 120, "hue": 8500,  "sat": 105},
            "4": {"on": True, "bri": 120, "hue": 8500,  "sat": 105},
            "5": {"on": True, "bri": 180, "hue": 8500,  "sat": 105},
            "6": {"on": True, "bri": 130, "hue": 47000, "sat": 155},
        },
        "evening": {
            "1": {"on": True, "bri": 100, "hue": 47000, "sat": 175},
            "2": {"on": True, "bri": 130, "hue": 7500,  "sat": 135},
            "3": {"on": True, "bri": 50,  "hue": 7500,  "sat": 135},
            "4": {"on": True, "bri": 50,  "hue": 7500,  "sat": 135},
            "5": {"on": True, "bri": 130, "hue": 7500,  "sat": 135},
            "6": {"on": True, "bri": 100, "hue": 47000, "sat": 165},
        },
        "night": {
            "1": {"on": True, "bri": 60,  "hue": 47000, "sat": 175},
            "2": {"on": True, "bri": 85,  "hue": 6800,  "sat": 170},
            "3": {"on": True, "bri": 25,  "hue": 6800,  "sat": 170},
            "4": {"on": True, "bri": 25,  "hue": 6800,  "sat": 170},
            "5": {"on": True, "bri": 85,  "hue": 6800,  "sat": 170},
            "6": {"on": True, "bri": 70,  "hue": 47000, "sat": 165},
        },
        # Late-night L5 bumped to bri=75 (vs L2's 60) per lighting-curator
        # advisory 2026-05-15: L5 clear-housing fixture amplifies saturation
        # at low brightness; matching L2's 60 lands in the "cave amber"
        # caution zone. 75 is L2's night value — keeps the sister-pair feel
        # without the seeded-glass pop becoming oppressive. Real-room photo
        # verification pre-preseason owed (GH #8).
        "late_night": {
            "1": {"on": True, "bri": 42,  "hue": 47000, "sat": 175},
            "2": {"on": True, "bri": 60,  "hue": 6300,  "sat": 170},
            "3": {"on": True, "bri": 15,  "hue": 6300,  "sat": 150},
            "4": {"on": True, "bri": 15,  "hue": 6300,  "sat": 150},
            "5": {"on": True, "bri": 75,  "hue": 6300,  "sat": 170},
            "6": {"on": True, "bri": 50,  "hue": 47000, "sat": 155},
        },
    },
    # ── Relax ─────────────────────────────────────────────────────────
    # The "Moss & Candlelight" / "Moss & Ember" palette names below survive
    # as colour descriptions, not capability promises. Autonomous dynamic
    # effects are disabled for Relax in every period; the palette stays static.
    "relax": {
        "day": {
            "1": {"on": True, "bri": 95, "hue": 7500,  "sat": 200},
            "2": {"on": True, "bri": 85, "hue": 8000,  "sat": 190},
            "3": {"on": True, "bri": 30, "hue": 20000, "sat": 100},
            "4": {"on": True, "bri": 30, "hue": 20000, "sat": 100},
            "5": {"on": True, "bri": 85, "hue": 8000,  "sat": 190},
            "6": {"on": True, "bri": 185, "hue": 44000, "sat": 165},
        },
        # L5 Phase C 2026-05-11: raised above L2 mirror so it registers as a
        # genuine second accent — bedroomL2andL5TogetherSittingAtDesk.jpeg
        # showed L5 at bri=55 as a "barely-perceptible spark" while L2
        # dominated. Hue 6000 (deeper amber) vs L2's 6500 creates variation
        # without clash. Sat 210 < L2's 220 because seeded glass pops sat.
        "evening": {
            "1": {"on": True, "bri": 70, "hue": 6000,  "sat": 230},
            "2": {"on": True, "bri": 55, "hue": 6500,  "sat": 220},
            "3": {"on": True, "bri": 15, "hue": 20000, "sat": 100},
            "4": {"on": True, "bri": 15, "hue": 20000, "sat": 100},
            "5": {"on": True, "bri": 75, "hue": 6000,  "sat": 210},
            "6": {"on": True, "bri": 165, "hue": 64000, "sat": 185},
        },
        # L5 Phase C 2026-05-11: brighter seed for the fire-effect host. Fire is
        # scoped to L1+L2+L5 (per EFFECT_AUTO_MAP), so L5 at higher bri makes
        # it the left-anchor of a two-point flicker that frames the monitor.
        # Hue 4000 (deeper than L2's 4500) and sat 240 < L2's 254 — distinct
        # left ember vs L2's right ember without identical-twin clone effect.
        "night": {
            "1": {"on": True, "bri": 38, "hue": 5000,  "sat": 254},
            "2": {"on": True, "bri": 28, "hue": 4500,  "sat": 254},
            "3": {"on": True, "bri": 8,  "hue": 20000, "sat": 100},
            "4": {"on": True, "bri": 8,  "hue": 20000, "sat": 100},
            "5": {"on": True, "bri": 38, "hue": 4000,  "sat": 240},
            "6": {"on": True, "bri": 110, "hue": 65000, "sat": 200},
        },
        # Late-night relax — retuned 2026-05-05. L1/L2 sat254 at bri 28/22
        # produced oppressive cave-burgundy. Sat dropped to 240 (still
        # deep amber) and bri lifted to 34/26 for readable softness.
        "late_night": {
            "1": {"on": True, "bri": 34, "hue": 3000,  "sat": 240},
            "2": {"on": True, "bri": 26, "hue": 2500,  "sat": 240},
            "3": {"on": True, "bri": 5,  "hue": 20000, "sat": 100},
            "4": {"on": True, "bri": 5,  "hue": 20000, "sat": 100},
            "5": {"on": True, "bri": 26, "hue": 2500,  "sat": 240},
            "6": {"on": True, "bri": 75,  "hue": 65000, "sat": 190},
        },
    },
    # ── Cooking ───────────────────────────────────────────────────────
    "cooking": {
        "day": {
            "1": {"on": True, "bri": 150, "ct": 320},
            "2": {"on": True, "bri": 80,  "ct": 333},
            "3": {"on": True, "bri": 254, "ct": 286},
            "4": {"on": True, "bri": 254, "ct": 286},
            "5": {"on": True, "bri": 80,  "ct": 333},
            "6": {"on": True, "bri": 90,  "ct": 320},
        },
        "evening": {
            "1": {"on": True, "bri": 100, "ct": 370},
            "2": {"on": True, "bri": 50,  "ct": 400},
            "3": {"on": True, "bri": 230, "ct": 333},
            "4": {"on": True, "bri": 230, "ct": 333},
            "5": {"on": True, "bri": 50,  "ct": 400},
            "6": {"on": True, "bri": 55,  "ct": 400},
        },
        "night": {
            "1": {"on": True, "bri": 45,  "ct": 420},
            "2": {"on": True, "bri": 20,  "ct": 454},
            "3": {"on": True, "bri": 130, "ct": 370},
            "4": {"on": True, "bri": 130, "ct": 370},
            "5": {"on": True, "bri": 18,  "ct": 454},
            "6": _LIGHT_OFF,
        },
    },
}


# ---------------------------------------------------------------------------
# Bed+reclined zone-posture overlay tunables
# ---------------------------------------------------------------------------

# Watching + zone=bed + posture=reclined target brightness per period.
# LOWER than the baseline watching state — projector + lying back means
# bright lamps compete with the screen and hit eyes more directly than
# when sitting upright. Day is unset (napping in daylight needs no rule).
#
# L1-night is the user-facing knob (settings page slider); evening and
# late_night L1 scale proportionally to the ratios in the original
# tuning. L2 is held at these tuned values — sits out of line of sight
# when reclined and is already near-off.
BED_RECLINED_L1_NIGHT_DEFAULT = 25
BED_RECLINED_L2_WATCHING_BRI = {
    "evening":    18,
    "night":      8,
    "late_night": 5,
}
# Working in bed reclined needs a higher floor than watching: the user
# is actively reading terminal text, not letting the projector do all
# the visual work. Still well below the working baseline (160 at
# late_night) to stop blinding bedside-lamp glare. Mirrors
# BED_ZONE_ONLY_L2_BRI levels — "sitting up reading on phone" and
# "lying down with terminal" want similar dim-but-readable L2.
BED_RECLINED_L2_WORKING_BRI = {
    "evening":    50,
    "night":      35,
    "late_night": 25,
}
BED_RECLINED_L1_RATIO = {
    "evening":    1.8,   # default 45 when night=25
    "night":      1.0,
    "late_night": 0.6,   # default 15 when night=25
}

# Bed-zone-only target brightness per period (posture None or upright).
# Used by apply_zone_overlay's third branch when zone=bed and posture is
# not "reclined" — i.e. face-only detection (laptop blocks pose
# landmarks) or pose committed "upright". Higher than BED_RECLINED_*
# because the user might be sitting up against the headboard, scrolling
# a phone, or actively working on a laptop in bed: bedside-reading
# levels rather than lying-down levels.
BED_ZONE_ONLY_L1_BRI = {"evening": 60, "night": 40, "late_night": 30}
BED_ZONE_ONLY_L2_BRI = {"evening": 50, "night": 35, "late_night": 25}

# Maximum age (in seconds) for a committed zone/posture to be honored
# by the overlay. Older than this and the value is treated as missing —
# mirrors ConfidenceFusion's SOURCE_STALE_SECONDS so stale camera state
# can't drive the lights when the user has been gone for a while.
ZONE_POSTURE_FRESHNESS_SECONDS = 300


# ---------------------------------------------------------------------------
# Pure helpers — used by engine and exposed for tests
# ---------------------------------------------------------------------------


def morning_ramp(
    minute_in_window: int,
    window_minutes: int = 120,
) -> dict[str, Any]:
    """Calculate gradual morning light ramp from warm/dim to daylight/bright.

    Args:
        minute_in_window: Minutes elapsed since the ramp start.
        window_minutes: Total ramp duration in minutes.

    Returns:
        Light state dict interpolated between warm/dim and daylight/bright.
    """
    progress = min(1.0, max(0.0, minute_in_window / window_minutes))

    bri = int(80 + (254 - 80) * progress)
    # Use color temperature rather than interpolating Hue around the HSB
    # wheel. The old 8000 -> 34000 hue path crossed green/cyan mid-ramp.
    # CT 400 is warm (~2500K); CT 250 matches the daytime neutral handoff.
    ct = int(400 + (250 - 400) * progress)

    return {"on": True, "bri": bri, "ct": ct}


def lerp_light_state(
    state_a: dict[str, Any],
    state_b: dict[str, Any],
    progress: float,
) -> dict[str, Any]:
    """Interpolate between two light states.

    Handles both uniform {bri, hue, sat} and per-light {"1": {...}, ...} formats.
    progress=0.0 returns state_a, progress=1.0 returns state_b.
    """
    progress = min(1.0, max(0.0, progress))

    def _lerp_val(a: int, b: int) -> int:
        return int(a + (b - a) * progress)

    def _lerp_single(sa: dict, sb: dict) -> dict:
        result: dict[str, Any] = {"on": sa.get("on", True) or sb.get("on", True)}
        for key in ("bri", "hue", "sat", "ct"):
            if key in sa and key in sb:
                result[key] = _lerp_val(sa[key], sb[key])
            elif key in sa:
                result[key] = sa[key]
            elif key in sb:
                result[key] = sb[key]
        return result

    is_per_light_a = any(k in ALL_LIGHT_IDS for k in state_a)
    is_per_light_b = any(k in ALL_LIGHT_IDS for k in state_b)

    if is_per_light_a and is_per_light_b:
        return {
            lid: _lerp_single(state_a[lid], state_b[lid])
            for lid in state_a
            if lid in state_b
        }

    return _lerp_single(state_a, state_b)


def get_time_period_static() -> str:
    """Determine the current time period using fixed defaults.

    Used as a fallback when no schedule config is available
    (e.g. by ``resolve_activity_state`` when called without
    a precomputed period).
    """
    hour = datetime.now(tz=TZ).hour
    if 8 <= hour < 18:
        return "day"
    elif 18 <= hour < 21:
        return "evening"
    else:
        return "night"


def resolve_evening_start(
    schedule, now: datetime, *, sunset_ts: Optional[float] = None,
) -> datetime:
    """Return the trusted sunset (or fixed fallback) used by period routing.

    Share one boundary with the General twilight ramp so neither can
    disagree on when Day becomes Evening. Wrong-day/unusable weather never
    changes the existing schedule fallback.
    """
    day = schedule.weekday if now.weekday() < 5 else schedule.weekend
    evening_start = now.replace(
        hour=day.evening_start_hour, minute=0, second=0, microsecond=0,
    )
    if sunset_ts is not None:
        try:
            sunset_local = datetime.fromtimestamp(
                float(sunset_ts), tz=timezone.utc,
            ).astimezone(TZ)
        except (TypeError, ValueError, OSError, OverflowError):
            sunset_local = None
        if sunset_local is not None and sunset_local.date() == now.date():
            ramp_start = now.replace(
                hour=day.ramp_start_hour, minute=0, second=0, microsecond=0,
            )
            winddown_start = now.replace(
                hour=day.winddown_start_hour, minute=0, second=0, microsecond=0,
            )
            evening_start = max(ramp_start, min(sunset_local, winddown_start))
    return evening_start


def get_time_period(
    schedule,
    now: Optional[datetime] = None,
    *,
    sunset_ts: Optional[float] = None,
) -> str:
    """Determine the current time period using schedule + optional sunset.

    Returns one of: "day", "evening", "night", "late_night". The
    late_night slot runs from schedule.late_night_start_hour until
    the next day's wake_hour — modes without a late_night state
    fall back to night via ``resolve_activity_state``.

    Args:
        schedule: A ``ScheduleConfig`` (with .weekday and .weekend
            ``DaySchedule`` children).
        now: Override for the current time (used by tests). Defaults
            to ``datetime.now(tz=TZ)``.

    The morning ramp window (ramp_start_hour..ramp_start_hour+duration)
    counts as "day" — the ramp's brightness curve comes from
    ``_build_time_rules``' morning_ramp handling, not this bucket; the
    user is awake and active, so day-mode states are the right baseline.
    """
    if now is None:
        now = datetime.now(tz=TZ)
    hour = now.hour
    day = schedule.weekday if now.weekday() < 5 else schedule.weekend

    if day.ramp_start_hour <= hour < day.winddown_start_hour:
        evening_start = resolve_evening_start(
            schedule, now, sunset_ts=sunset_ts,
        )
        return "day" if now < evening_start else "evening"
    # late_night wraps midnight: [late_night_start_hour, 24) ∪ [0, wake_hour)
    if hour >= day.late_night_start_hour or hour < day.wake_hour:
        return "late_night"
    return "night"


# ---------------------------------------------------------------------------
# Per-game lighting profiles
# ---------------------------------------------------------------------------
#
# A game with a dedicated profile overrides the generic ``gaming`` palette in
# ``ACTIVITY_LIGHT_STATES`` while that game is the active one (the engine sets
# ``current_game`` from the PC-agent's ``game`` factor; see
# ``automation_engine.report_activity`` + ``pc_agent.activity_detector``). Same
# per-period shape as an ACTIVITY_LIGHT_STATES mode entry so it flows through
# the identical resolve → lerp → multiplier → overlay pipeline.
#
# RUST — "Rusted Ember" (user-approved 2026-06-08). Rust is a gritty,
# desaturated survival game (rust/ash/forest, deliberately pitch-black nights);
# the saturated blue/teal gamer palette fought it and per-frame color
# screen-sync latched onto on-screen noise. This profile holds a FIXED warm
# ember palette (no color screen-sync) and lets L2's *brightness* track the
# screen's luminance instead (see ScreenSyncService.apply_rust_brightness) so
# the room dims with the in-game day/night cycle.
#   • L1 / L2 / L5 — warm ember (reuses relax's proven ember band on these
#     bulbs); L2 is the screen-sync brightness target (its ember hue/sat is
#     kept in lock-step with RUST_EMBER_* in screen_sync.py).
#   • L3 / L4 — muted moss pendants (hue 20000/sat 100, relax's proven moss),
#     matched per the kitchen-pair rule — Rust's forests ↔ the room's sage.
# Hue/sat are fixed across periods (Rust's ember reads the same day or night);
# only ``bri`` steps down toward late-night. Brightness scale mirrors the
# generic gaming surround so the room isn't a cave (L1 night ≥ the bri-45
# hallway-spill visibility floor; kitchen ~ gaming's lifted surround).
GAME_LIGHT_PROFILES: dict[str, dict[str, Any]] = {
    "rust": {
        "day": {
            "1": {"on": True, "bri": 120, "hue": 5500, "sat": 215},
            "2": {"on": True, "bri": 150, "hue": 6000, "sat": 200},
            "3": {"on": True, "bri": 35,  "hue": 20000, "sat": 100},
            "4": {"on": True, "bri": 35,  "hue": 20000, "sat": 100},
            "5": {"on": True, "bri": 105, "hue": 6500, "sat": 195},
            "6": {"on": True, "bri": 130, "hue": 39500, "sat": 140},
        },
        "evening": {
            "1": {"on": True, "bri": 70,  "hue": 5500, "sat": 215},
            "2": {"on": True, "bri": 130, "hue": 6000, "sat": 200},
            "3": {"on": True, "bri": 40,  "hue": 20000, "sat": 100},
            "4": {"on": True, "bri": 40,  "hue": 20000, "sat": 100},
            "5": {"on": True, "bri": 80,  "hue": 6500, "sat": 195},
            "6": {"on": True, "bri": 120, "hue": 64000, "sat": 185},
        },
        "night": {
            "1": {"on": True, "bri": 70,  "hue": 5500, "sat": 215},
            "2": {"on": True, "bri": 120, "hue": 6000, "sat": 200},
            "3": {"on": True, "bri": 38,  "hue": 20000, "sat": 100},
            "4": {"on": True, "bri": 38,  "hue": 20000, "sat": 100},
            # L5 trimmed 70→58 (curator a495d62): on a dark Rust night L2 floors
            # to ~35 via luma-sync; a clear-housing point source much above that
            # pops as the brightest desk element (clear_housing_perceptual_luma).
            # Keeps the ember "spark" present without becoming the glare point.
            "5": {"on": True, "bri": 58,  "hue": 6500, "sat": 195},
            "6": {"on": True, "bri": 90,  "hue": 65000, "sat": 195},
        },
        # L2 holds the canonical ember (hue 6000/sat 200) in EVERY period so it
        # stays in lock-step with RUST_EMBER_* in screen_sync.py — only its bri
        # steps down. L1/L5 are free to deepen by period for warmth/depth (they
        # are not screen-sync targets, so no lock-step constraint).
        "late_night": {
            "1": {"on": True, "bri": 50,  "hue": 5000, "sat": 220},
            "2": {"on": True, "bri": 100, "hue": 6000, "sat": 200},
            "3": {"on": True, "bri": 28,  "hue": 20000, "sat": 100},
            "4": {"on": True, "bri": 28,  "hue": 20000, "sat": 100},
            # L5 trimmed 55→46 (curator a495d62): same glare-pop guard as night,
            # L2 floors to ~22 at late_night.
            "5": {"on": True, "bri": 46,  "hue": 6000, "sat": 195},
            "6": {"on": True, "bri": 60,  "hue": 65000, "sat": 185},
        },
    },
}


# ---------------------------------------------------------------------------
# Gaming Director composition — pure, opt-in foundation for #203
# ---------------------------------------------------------------------------
#
# The existing ``resolve_activity_state(..., game=...)`` path above intentionally
# remains the production compatibility seam for this first #203 slice.  The
# resolver below is a pure, independently-testable target-plan builder. Later
# work can opt ScreenSync and the engine into it without changing this commit's
# device behavior.

GAMING_DAYTIME_FUNCTIONAL_ENVELOPES: dict[str, dict[str, dict[str, Any]]] = {
    # Bright neutral support on ordinary workdays. Game identity may decorate
    # this state but cannot dim it below these useful-light minima.
    "weekday": {
        "1": {"on": True, "bri": 200, "ct": 250},
        "2": {"on": True, "bri": 230, "ct": 250},
        "3": {"on": True, "bri": 160, "ct": 250},
        "4": {"on": True, "bri": 160, "ct": 250},
        "5": {"on": True, "bri": 180, "ct": 250},
        "6": {"on": True, "bri": 180, "ct": 250},
    },
    # Weekends retain comfortable room function while leaving a little more
    # headroom for a later game-specific architectural signature.
    "weekend": {
        "1": {"on": True, "bri": 180, "ct": 286},
        "2": {"on": True, "bri": 210, "ct": 286},
        "3": {"on": True, "bri": 135, "ct": 286},
        "4": {"on": True, "bri": 135, "ct": 286},
        "5": {"on": True, "bri": 155, "ct": 286},
        "6": {"on": True, "bri": 185, "ct": 286},
    },
}

# L5's clear housing is deliberately capped below a full-output profile. This
# is a composition guardrail, not ScreenSync ownership policy (which lands in a
# later #203 slice).
GAMING_L5_GLARE_CAP = 180

# Daytime has one intentional exception to neutral functional lighting: L6 can
# carry an authored, bounded game signature.  Keeping the exception explicit
# prevents a new profile from turning every useful surface into an RGB scene.
GAMING_DAYTIME_NEUTRAL_FIXTURE_IDS: tuple[str, ...] = ("1", "2", "3", "4", "5")
GAMING_DAYTIME_SIGNATURE_FIXTURE_ID = "6"

HUE_BRIGHTNESS_MIN = 0
HUE_BRIGHTNESS_MAX = 254
HUE_CT_MIN = 153
HUE_CT_MAX = 500
HUE_HUE_MIN = 0
HUE_HUE_MAX = 65535
HUE_SATURATION_MIN = 0
HUE_SATURATION_MAX = 254
_GAMING_LIGHT_STATE_KEYS = frozenset(("on", "bri", "ct", "hue", "sat"))

GAMING_FIXTURE_ROLES: dict[str, str] = {
    "1": "functional_anchor",
    "2": "desk_functional",
    "3": "paired_open_plan_functional",
    "4": "paired_open_plan_functional",
    "5": "subordinate_glare_limited_accent",
    "6": "architectural_game_signature",
}


@dataclass(frozen=True)
class GamingContext:
    """Subordinate Gaming context; it is not an activity/lifecycle authority."""

    game_slug: Optional[str]
    schedule_type: Optional[str]
    period: str


@dataclass(frozen=True)
class GameLightingProfile:
    """Stable game composition variants keyed by ``(schedule_type, period)``.

    ``None`` as the schedule type is a shared period variant.  The legacy Rust
    profile is explicitly marked compatible, preserving its production-proven
    values until its separately authorized migration.
    """

    game_slug: Optional[str]
    variants: Mapping[tuple[Optional[str], str], Mapping[str, Mapping[str, Any]]]
    fixture_roles: Mapping[str, str]
    preserve_legacy_output: bool = False
    # Rust remains byte-for-byte compatible while its daytime migration is
    # deferred.  Consumers must not mistake it for a normal compliant profile.
    legacy_daytime_exception: bool = False


@dataclass(frozen=True)
class GamingResolution:
    """Resolved stable Gaming target plus transparent selection diagnostics."""

    context: GamingContext
    selected_profile: GameLightingProfile
    selected_variant: tuple[Optional[str], str]
    fallback_reason: str
    state: dict[str, dict[str, Any]]
    legacy_daytime_exception: bool = False


def _clone_gaming_state(state: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    return {light_id: dict(light) for light_id, light in state.items()}


def _is_integer_in_range(value: object, minimum: int, maximum: int) -> bool:
    """True for finite integer-compatible numeric Hue values in range."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(value)
        and float(value).is_integer()
        and minimum <= int(value) <= maximum
    )


def _is_valid_gaming_light_state(light: object) -> bool:
    """Validate the small, local Hue-state subset accepted by Gaming profiles."""
    if not isinstance(light, Mapping) or not set(light).issubset(_GAMING_LIGHT_STATE_KEYS):
        return False
    if "on" in light and not isinstance(light["on"], bool):
        return False
    if "bri" not in light or not _is_integer_in_range(
        light["bri"], HUE_BRIGHTNESS_MIN, HUE_BRIGHTNESS_MAX,
    ):
        return False

    has_ct = "ct" in light
    has_hue = "hue" in light
    has_sat = "sat" in light
    if has_ct and (has_hue or has_sat):
        return False
    if has_ct:
        return _is_integer_in_range(light["ct"], HUE_CT_MIN, HUE_CT_MAX)
    if has_hue != has_sat:
        return False
    if has_hue:
        return (
            _is_integer_in_range(light["hue"], HUE_HUE_MIN, HUE_HUE_MAX)
            and _is_integer_in_range(
                light["sat"], HUE_SATURATION_MIN, HUE_SATURATION_MAX,
            )
        )
    # An explicitly-off profile light may omit color. An on/default-on light
    # must supply one complete color space so it cannot retain stale bridge color.
    return light.get("on") is False


def _is_complete_gaming_state(state: object) -> bool:
    """Require a complete, Hue-valid fixture plan before trusting a variant."""
    return (
        isinstance(state, Mapping)
        and set(state) == set(ALL_LIGHT_IDS)
        and all(_is_valid_gaming_light_state(light) for light in state.values())
    )


def color_space_safe_gaming_light(light: Mapping[str, Any]) -> dict[str, Any]:
    """Copy a Hue light state while guaranteeing CT and HSB never coexist.

    A CT value wins when an author accidentally supplies both colour spaces.
    That choice makes malformed authored data conservative and deterministic;
    callers that need an HSB signature simply omit ``ct``.
    """
    result = dict(light)
    has_ct = result.get("ct") is not None
    has_hsb = result.get("hue") is not None or result.get("sat") is not None
    if has_ct:
        result.pop("hue", None)
        result.pop("sat", None)
    elif has_hsb:
        # Partial HSB cannot be issued meaningfully. Retain only a complete
        # authored pair, rather than mixing it with an inherited CT value.
        if result.get("hue") is None or result.get("sat") is None:
            result.pop("hue", None)
            result.pop("sat", None)
    return result


def _apply_gaming_fixture_invariants(
    state: Mapping[str, Mapping[str, Any]],
    *,
    preserve_legacy_output: bool,
) -> dict[str, dict[str, Any]]:
    """Normalize color validity plus non-negotiable Gaming fixture behavior."""
    result = {
        light_id: color_space_safe_gaming_light(light)
        for light_id, light in state.items()
    }
    # The kitchen is one open-plan functional surface, never two independent
    # accents. L3 is the canonical authored side of the pair.
    result["4"] = result["3"].copy()

    # The compatibility profile intentionally retains all historical Rust
    # values. It already satisfies pairing and color-space validity above.
    if not preserve_legacy_output and result["5"].get("on", True):
        bri = result["5"].get("bri")
        if isinstance(bri, (int, float)):
            result["5"]["bri"] = min(int(bri), GAMING_L5_GLARE_CAP)
    return result


def interpolate_gaming_light_state(
    state_a: Mapping[str, Any],
    state_b: Mapping[str, Any],
    progress: float,
) -> dict[str, Any]:
    """Interpolate one same-color-space Gaming fixture state.

    Endpoint calls return detached, color-safe copies exactly.  At intermediate
    progress, a fixture stays on while either endpoint is on so an on/off
    handoff cannot black out early.  CT↔HSB (or colored↔uncolored) handoffs are
    intentionally rejected: an engine must compose explicit phases rather than
    treating this primitive as a smooth one-command crossfade.
    """
    progress = min(1.0, max(0.0, progress))
    left = color_space_safe_gaming_light(state_a)
    right = color_space_safe_gaming_light(state_b)
    if progress == 0.0:
        return left
    if progress == 1.0:
        return right

    def color_space(light: Mapping[str, Any]) -> str:
        if "ct" in light:
            return "ct"
        if "hue" in light and "sat" in light:
            return "hsb"
        return "none"

    left_color_space = color_space(left)
    right_color_space = color_space(right)
    if left_color_space != right_color_space:
        raise ValueError(
            "cross-color-space Gaming transition requires an explicit phased handoff",
        )

    result: dict[str, Any] = {"on": left.get("on", True) or right.get("on", True)}

    for key in ("bri",):
        if key in left and key in right:
            result[key] = int(left[key] + (right[key] - left[key]) * progress)
        elif key in left:
            result[key] = left[key]
        elif key in right:
            result[key] = right[key]

    if left_color_space == "ct":
        result["ct"] = int(left["ct"] + (right["ct"] - left["ct"]) * progress)
    elif left_color_space == "hsb":
        # Hue is circular: 65535 and 0 are adjacent, so a direct numeric lerp
        # can otherwise sweep through an unintended opposite color.
        hue_delta = ((right["hue"] - left["hue"] + 32768) % 65536) - 32768
        result["hue"] = int((left["hue"] + hue_delta * progress) % 65536)
        result["sat"] = int(left["sat"] + (right["sat"] - left["sat"]) * progress)
    return color_space_safe_gaming_light(result)


def interpolate_gaming_state(
    state_a: Mapping[str, Mapping[str, Any]],
    state_b: Mapping[str, Mapping[str, Any]],
    progress: float,
) -> dict[str, dict[str, Any]]:
    """Color-safe per-fixture transition primitive for composed Gaming plans."""
    return {
        light_id: interpolate_gaming_light_state(state_a[light_id], state_b[light_id], progress)
        for light_id in ALL_LIGHT_IDS
        if light_id in state_a and light_id in state_b
    }


GAMING_TWILIGHT_FUNCTIONAL_IDS = ("1", "2", "3", "4")


def compose_generic_gaming_twilight(
    daytime: Mapping[str, Mapping[str, Any]],
    evening: Mapping[str, Mapping[str, Any]],
    progress: float,
) -> dict[str, dict[str, Any]]:
    """Ease the functional CT surround without alternating color spaces.

    L5 follows L2 color temperature at its subordinate evening brightness.
    L6 keeps the evening accent; its acknowledged color handoff runs once.
    Called only for generic-resolved Gaming, never Rust or a game profile.
    """
    result = _clone_gaming_state(evening)
    for lid in GAMING_TWILIGHT_FUNCTIONAL_IDS:
        if "ct" in daytime[lid] and "ct" in evening[lid]:
            result[lid] = interpolate_gaming_light_state(
                daytime[lid], evening[lid], progress,
            )
    if "ct" in result["2"] and "ct" in result["5"]:
        result["5"]["ct"] = result["2"]["ct"]
    return result


GENERIC_GAMING_LIGHTING_PROFILE = GameLightingProfile(
    game_slug=None,
    variants={
        ("weekday", "day"): GAMING_DAYTIME_FUNCTIONAL_ENVELOPES["weekday"],
        ("weekend", "day"): GAMING_DAYTIME_FUNCTIONAL_ENVELOPES["weekend"],
        # After dark is shared by schedule type unless a future profile opts
        # into a real distinction.
        (None, "evening"): ACTIVITY_LIGHT_STATES["gaming"]["evening"],
        (None, "night"): ACTIVITY_LIGHT_STATES["gaming"]["night"],
        (None, "late_night"): ACTIVITY_LIGHT_STATES["gaming"]["late_night"],
    },
    fixture_roles=GAMING_FIXTURE_ROLES,
)

GAMING_LIGHTING_PROFILES: dict[str, GameLightingProfile] = {
    "rust": GameLightingProfile(
        game_slug="rust",
        variants={(None, period): state for period, state in GAME_LIGHT_PROFILES["rust"].items()},
        fixture_roles=GAMING_FIXTURE_ROLES,
        preserve_legacy_output=True,
        legacy_daytime_exception=True,
    ),
}


def _variant_for(
    profile: object,
    context: GamingContext,
) -> Optional[tuple[Optional[str], str]]:
    if not isinstance(profile, GameLightingProfile) or not isinstance(profile.variants, Mapping):
        return None
    for key in ((context.schedule_type, context.period), (None, context.period)):
        state = profile.variants.get(key)
        if _is_complete_gaming_state(state):
            return key
    return None


def _daytime_envelope_for(context: GamingContext) -> tuple[str, Mapping[str, Mapping[str, Any]]]:
    """Choose a safe daytime envelope; unknown schedule metadata is weekday-safe."""
    schedule_type = context.schedule_type
    if schedule_type not in GAMING_DAYTIME_FUNCTIONAL_ENVELOPES:
        schedule_type = "weekday"
    return schedule_type, GAMING_DAYTIME_FUNCTIONAL_ENVELOPES[schedule_type]


def _compose_daytime_functional_envelope(
    state: Mapping[str, Mapping[str, Any]],
    context: GamingContext,
) -> dict[str, dict[str, Any]]:
    """Force daytime functional surfaces white while retaining only L6 identity."""
    result = _clone_gaming_state(state)
    if context.period != "day":
        return result
    _, envelope = _daytime_envelope_for(context)
    for light_id in GAMING_DAYTIME_NEUTRAL_FIXTURE_IDS:
        authored = result[light_id]
        functional_light = envelope[light_id]
        # The function-first envelope owns the whole command for useful
        # surfaces: explicit on-state, neutral CT, and a non-reducible floor.
        result[light_id] = {
            "on": True,
            "bri": max(int(authored["bri"]), int(functional_light["bri"])),
            "ct": functional_light["ct"],
        }

    l6 = result[GAMING_DAYTIME_SIGNATURE_FIXTURE_ID]
    l6["on"] = True
    l6["bri"] = max(int(l6["bri"]), int(envelope["6"]["bri"]))
    if "ct" not in l6 and not ("hue" in l6 and "sat" in l6):
        l6["ct"] = envelope["6"]["ct"]
    return result


def _defensive_canonical_fallback(
    context: GamingContext,
) -> tuple[GameLightingProfile, tuple[Optional[str], str], Mapping[str, Mapping[str, Any]], str]:
    """Return a canonical safe state without depending on an injected profile."""
    if context.period == "day":
        schedule_type, envelope = _daytime_envelope_for(context)
        return (
            GENERIC_GAMING_LIGHTING_PROFILE,
            (schedule_type, "day"),
            envelope,
            f"defensive_canonical_{schedule_type}_daytime_fallback",
        )

    variant = _variant_for(GENERIC_GAMING_LIGHTING_PROFILE, context)
    if variant is None:
        variant = (None, "night")
    state = GENERIC_GAMING_LIGHTING_PROFILE.variants[variant]
    return (
        GENERIC_GAMING_LIGHTING_PROFILE,
        variant,
        state,
        f"defensive_canonical_{variant[1]}_fallback",
    )


def resolve_gaming_lighting(
    context: GamingContext,
    *,
    profiles: Optional[Mapping[str, GameLightingProfile]] = None,
    generic_profile: GameLightingProfile = GENERIC_GAMING_LIGHTING_PROFILE,
) -> GamingResolution:
    """Resolve a pure, schedule-aware stable Gaming composition.

    Selection order is game schedule+period, game period, generic
    schedule+period, generic period, then a canonical defensive fallback.
    There is deliberately no schedule-only candidate: period is mandatory.
    """
    registry = GAMING_LIGHTING_PROFILES if profiles is None else profiles
    requested = context.game_slug
    requested_profile = registry.get(requested) if requested else None
    profile = requested_profile if isinstance(requested_profile, GameLightingProfile) else None
    game_variant = _variant_for(profile, context)
    game_candidate_keys = (
        (context.schedule_type, context.period),
        (None, context.period),
    )
    game_is_malformed = requested_profile is not None and (
        profile is None or not isinstance(profile.variants, Mapping) or any(
            key in profile.variants and not _is_complete_gaming_state(profile.variants[key])
            for key in game_candidate_keys
        )
    )
    selected: Optional[Mapping[str, Mapping[str, Any]]] = None

    if game_variant is not None:
        selected_profile = profile
        selected_variant = game_variant
        fallback_reason = (
            "game_schedule_period" if game_variant[0] is not None else "game_period"
        )
    else:
        generic_variant = _variant_for(generic_profile, context)
        if generic_variant is not None:
            selected_profile = generic_profile
            selected_variant = generic_variant
            prefix = (
                "no_game" if not requested
                else "unknown_game" if requested_profile is None
                else "malformed_game_profile" if game_is_malformed
                else "missing_game_variant"
            )
            fallback_reason = (
                f"{prefix}_generic_schedule_period"
                if generic_variant[0] is not None
                else f"{prefix}_generic_period"
            )
        else:
            selected_profile, selected_variant, selected, defensive_reason = (
                _defensive_canonical_fallback(context)
            )
            prefix = (
                "no_game" if not requested
                else "unknown_game" if requested_profile is None
                else "malformed_game_profile" if game_is_malformed
                else "missing_game_variant"
            )
            fallback_reason = f"{prefix}_{defensive_reason}"

    if selected is None:
        selected = selected_profile.variants.get(selected_variant)
    # A malformed generic profile must still return a safe, complete result.
    if not _is_complete_gaming_state(selected):
        selected_profile, selected_variant, selected, defensive_reason = (
            _defensive_canonical_fallback(context)
        )
        fallback_reason = f"{fallback_reason}_{defensive_reason}"

    state = _clone_gaming_state(selected)
    if not selected_profile.preserve_legacy_output:
        state = _compose_daytime_functional_envelope(state, context)
    state = _apply_gaming_fixture_invariants(
        state,
        preserve_legacy_output=selected_profile.preserve_legacy_output,
    )
    return GamingResolution(
        context=context,
        selected_profile=selected_profile,
        selected_variant=selected_variant,
        fallback_reason=fallback_reason,
        state=state,
        legacy_daytime_exception=(
            selected_profile.legacy_daytime_exception and context.period == "day"
        ),
    )


def get_mode_state_table(
    mode: str,
    game: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """Return the period→state table for ``mode``, honoring a per-game profile.

    When ``game`` has an entry in ``GAME_LIGHT_PROFILES`` and ``mode`` is
    ``gaming``, that profile replaces ``ACTIVITY_LIGHT_STATES["gaming"]``.
    Returns ``None`` for an unknown mode with no matching profile (callers
    fall back to time-based lighting).
    """
    if game and mode == "gaming":
        profile = GAME_LIGHT_PROFILES.get(game)
        if profile is not None:
            return profile
    return ACTIVITY_LIGHT_STATES.get(mode)


def resolve_activity_state(
    mode: str,
    time_period: Optional[str] = None,
    game: Optional[str] = None,
) -> dict[str, Any]:
    """Return a detached, time-appropriate light state for an activity mode.

    Time-aware entries have "day"/"evening"/"night" (and optionally
    "late_night") keys. Flat entries (social) are resolved directly. The
    returned outer mapping and each nested per-light mapping are working
    copies, so downstream overlays cannot mutate the canonical state tables.

    Args:
        mode: Activity mode name.
        time_period: Override time period. Uses the static default
            when None.
        game: Optional active-game slug. When it matches a
            ``GAME_LIGHT_PROFILES`` entry (and ``mode`` is gaming), the
            game's palette is resolved instead of the generic mode palette.
    """
    entry = get_mode_state_table(mode, game)
    if entry is None:
        return {}
    if "day" in entry:
        period = time_period or get_time_period_static()
        # late_night falls back to night for modes that don't define it
        if period == "late_night" and "late_night" not in entry:
            period = "night"
        resolved = entry.get(period, entry.get("night", {}))
    else:
        resolved = entry

    # Canonical states have one known mutable level: light ID -> properties.
    # Copy both levels at the resolver boundary so every caller receives an
    # independently transformable state without needing to remember to copy.
    return {
        key: value.copy() if isinstance(value, dict) else value
        for key, value in resolved.items()
    }


# ---------------------------------------------------------------------------
# Per-light state transformations — pure
# ---------------------------------------------------------------------------


def _is_per_light_dict(state: dict[str, Any]) -> bool:
    """True if ``state`` is the per-light shape (keys are light IDs)."""
    return all(isinstance(v, dict) for v in state.values()) and any(
        k in ALL_LIGHT_IDS for k in state.keys()
    )


def apply_brightness_multiplier(
    state: dict[str, Any],
    mode: str,
    multipliers: dict[str, float],
) -> dict[str, Any]:
    """Apply per-mode brightness multiplier to a light state.

    Pure: returns a new state dict, never mutates the input.
    """
    multiplier = multipliers.get(mode, 1.0)
    if multiplier == 1.0:
        return state

    if _is_per_light_dict(state):
        result: dict[str, Any] = {}
        for lid, ls in state.items():
            ls_copy = ls.copy()
            if ls_copy.get("on", True) and "bri" in ls_copy:
                ls_copy["bri"] = max(1, min(254, int(ls_copy["bri"] * multiplier)))
            result[lid] = ls_copy
        return result

    result = state.copy()
    if result.get("on", True) and "bri" in result:
        result["bri"] = max(1, min(254, int(result["bri"] * multiplier)))
    return result


def apply_lux_multiplier(
    state: dict[str, Any],
    mode: str,
    lux_reading: Optional[float],
    last_multiplier: float,
    baseline_lux: Optional[float] = None,
    weather_class: Optional[str] = None,
    last_weather_class: Optional[str] = None,
) -> tuple[dict[str, Any], float, Optional[str]]:
    """Adjust per-light brightness by camera-derived ambient lux.

    Pure: caller owns the hysteresis state and gets the new values
    back. ``last_multiplier`` is what was applied last tick; this
    function returns the multiplier that should be remembered for
    next tick (which may be the same ``last_multiplier`` if the new
    raw reading is within ``LUX_MULT_EPSILON``, or a fresh value).

    ``weather_class`` (clear / clouds / rain / thunderstorm / snow /
    golden_hour / None) applies a baseline shift from
    ``LUX_WEATHER_BASELINE_SHIFT`` — stormy weather RAISES the effective
    baseline so the same lux reading lands deeper in the curve's lift
    region (a small lux drop produces a larger multiplier lift instead
    of being dead-banded). Default ``None`` is a no-op shift.

    ``last_weather_class`` is the class applied on the previous tick.
    A change between ticks bypasses the ``LUX_MULT_EPSILON`` hysteresis
    so weather transitions (e.g. clouds→rain, Δmult ~0.06) always land.
    Same-class jitter remains dead-banded.

    Returns ``(new_state, new_last_multiplier, new_last_weather_class)``.
    Engine stores the second + third elements back onto
    ``self._last_lux_multiplier`` / ``self._last_weather_class``.

    No-op (returns state unchanged + state values unchanged) when:
      - mode is not in LUX_MODES (only relax adapts — the living-room/couch
        mode the sole camera can see; see the LUX_MODES definition note)
      - ``lux_reading`` is None (camera not wired, paused, stale, etc;
        engine resolves freshness before calling)
    """
    if mode not in LUX_MODES or lux_reading is None:
        return state, last_multiplier, last_weather_class

    effective_baseline = float(baseline_lux) if baseline_lux else 90.0
    if weather_class:
        effective_baseline += LUX_WEATHER_BASELINE_SHIFT.get(weather_class, 0.0)

    raw_mult = lux_to_multiplier(float(lux_reading), effective_baseline)
    # Hysteresis: stay on the last multiplier if the new raw value is
    # within epsilon — keeps the resulting state dict bit-identical so
    # the per-light dedupe downstream skips bridge writes. Weather-class
    # transitions bypass the dead-band because a class change can shift
    # the curve by less than epsilon (rain shift = +15 lux → Δmult ~0.06,
    # under the 0.08 threshold) and would otherwise be suppressed.
    class_changed = weather_class != last_weather_class
    if not class_changed and abs(raw_mult - last_multiplier) < LUX_MULT_EPSILON:
        multiplier = last_multiplier
    else:
        multiplier = raw_mult

    if multiplier == 1.0:
        return state, multiplier, weather_class

    if _is_per_light_dict(state):
        result: dict[str, Any] = {}
        for lid, ls in state.items():
            ls_copy = ls.copy()
            if ls_copy.get("on", True) and "bri" in ls_copy:
                ls_copy["bri"] = max(1, min(254, int(ls_copy["bri"] * multiplier)))
            result[lid] = ls_copy
        return result, multiplier, weather_class

    result = state.copy()
    if result.get("on", True) and "bri" in result:
        result["bri"] = max(1, min(254, int(result["bri"] * multiplier)))
    return result, multiplier, weather_class


def apply_zone_overlay(
    state: dict[str, Any],
    mode: str,
    period: str,
    zone: Optional[str],
    posture: Optional[str],
    bed_reclined_l1_night: int = BED_RECLINED_L1_NIGHT_DEFAULT,
    *, desk_diffuse_fill: bool = True, desk_fill_floor: Optional[float] = None,
) -> dict[str, Any]:
    """Zone- and posture-aware per-light adjustments as the final overlay.

    Two branches:

    1. ``zone=desk`` + watching: LIFT L2 above the projector-safe dim —
       watching at the desk is YouTube / a monitor stream and the
       projector is off, so the default dim L2 reads as too dark.
       (LIVE — `zone="desk"` now sourced from the desktop pc_agent via
       PresenceFusion since the 2026-05-27 Latitude→living-room move.)
    2. ``zone=bed + posture=reclined`` (any mode except sleeping):
       LOWER L1 and L2 below the baseline. ``bed + reclined`` is a
       physical fact about the user's body, not a mode label — when
       you're lying down with the projector on, bright bedside lamps
       compete with the screen and hit eyes directly regardless of
       what the activity detector thinks you're doing.
       **DORMANT since 2026-05-27** — no camera produces `zone="bed"`
       after the Latitude relocated to the living room. Branch never
       fires; kept (with the third bed+upright variant lower in this
       function) pending revival via desktop pose-based bed detection.

    Only ever moves brightness in one direction per branch (lift-only
    for desk, lower-only for reclined) so a learned override stays
    preserved if it already moved the same way.

    ``zone`` and ``posture`` are passed in pre-resolved — the engine
    handles freshness-gating via the camera service. ``None`` for
    either means "no fresh reading" and the overlay is a no-op.
    """
    is_per_light = all(isinstance(v, dict) for v in state.values()) and "2" in state
    if not is_per_light:
        return state

    # Branch 1 — watching at desk: lift only L2. The diffuse-shade L2 is
    # the room-light lever for monitor Watching. L5's clear housing is a
    # glare-prone point source and stays on its fixture-specific baseline;
    # lifting it with L2 contradicts the accepted visual-comfort contract.
    if zone == "desk" and mode == "watching":
        zone_bri_by_period = {
            "day": 160,
            **DESK_WATCHING_FILL,
        }
        if not desk_diffuse_fill:
            # Manual mode applies have no per-light physical receipt. Retain
            # their prior targets until the incremental L2 write is fenced.
            zone_bri_by_period.update(night=70, late_night=50)
        target_bri = zone_bri_by_period.get(period)
        if desk_diffuse_fill and desk_fill_floor is not None:
            target_bri = round(desk_fill_floor)
        if target_bri is None:
            return state
        new_state = {lid: dict(ls) for lid, ls in state.items()}
        changed = False
        for light_id in ("2",):
            if light_id not in new_state:
                continue
            if new_state[light_id].get("on") is False:
                continue  # Explicit darkness is not a diffuse-fill request.
            current = int(new_state[light_id].get("bri", 0))
            if current >= target_bri:
                continue
            new_state[light_id]["bri"] = target_bri
            changed = True
        if not changed:
            return state
        return new_state

    # Branch 2 — reclined in bed: lower L1 and L2. Mode-agnostic
    # except for sleeping (already at ember-dim, no-op anyway).
    # Working mode picks a higher L2 floor (terminal needs to be
    # readable); every other mode (watching, relax, gaming, social,
    # cooking, idle, gameday) takes the watching-projector floor.
    if zone == "bed" and posture == "reclined" and mode != "sleeping":
        ratio = BED_RECLINED_L1_RATIO.get(period)
        l2_table = (
            BED_RECLINED_L2_WORKING_BRI
            if mode == "working"
            else BED_RECLINED_L2_WATCHING_BRI
        )
        l2_target = l2_table.get(period)
        if ratio is None or l2_target is None:
            return state
        l1_target = max(1, min(254, int(bed_reclined_l1_night * ratio)))
        targets = {"1": l1_target, "2": l2_target}
        new_state = {lid: dict(ls) for lid, ls in state.items()}
        changed = False
        for light_id, target in targets.items():
            if light_id not in new_state:
                continue
            current = int(new_state[light_id].get("bri", 0))
            if current <= target:
                continue  # Already at or below target — don't raise.
            new_state[light_id]["bri"] = target
            changed = True
        if not changed:
            return state
        return new_state

    # Branch 3 — bed zone, posture not committed as "reclined". Triggers
    # when posture is None (face-only detection — laptop blocks hip /
    # shoulder landmarks) or "upright" (sitting up in bed). Scoped to
    # working/idle during evening/night/late_night so brief bed visits
    # in active modes (gaming/watching/social/cooking) keep their
    # baselines. Targets are bedside-reading levels — between the
    # working baseline and the full reclined dim.
    if (
        zone == "bed"
        and posture in (None, "upright")
        and mode in ("working", "idle")
        and period in ("evening", "night", "late_night")
    ):
        l1_target = BED_ZONE_ONLY_L1_BRI.get(period)
        l2_target = BED_ZONE_ONLY_L2_BRI.get(period)
        if l1_target is None or l2_target is None:
            return state
        targets = {"1": l1_target, "2": l2_target}
        new_state = {lid: dict(ls) for lid, ls in state.items()}
        changed = False
        for light_id, target in targets.items():
            if light_id not in new_state:
                continue
            current = int(new_state[light_id].get("bri", 0))
            if current <= target:
                continue
            new_state[light_id]["bri"] = target
            changed = True
        if not changed:
            return state
        return new_state

    return state


# Cross-Activity desk comfort ceiling for L5 (clear seeded-glass housing).
# These are ceilings, never targets: each Activity remains free to author a
# dimmer L5.  The values preserve the already-curated functional maxima while
# preventing high-output modes/learned overlays from treating L5 like shaded L2.
DESK_L5_COMFORT_CEILING: dict[str, int] = {
    "day": 90,
    "evening": 75,
    "night": 60,
    "late_night": 40,
}


def get_fixture_comfort_brightness_ceiling(
    light_id: str, mode: str, period: Optional[str], zone: Optional[str],
) -> Optional[int]:
    """Return the strongest autonomous brightness ceiling for one fixture.

    Desk comfort is a physical-context invariant, not an Activity personality:
    while fresh physical evidence places the user at the desk, L5 is bounded
    across every semantic mode.  Watching/day retains its previously accepted
    stronger canonical ceiling even if Desk authority is temporarily unknown.

    Explicit manual/scene ownership is intentionally outside this pure policy;
    those stronger authorities are resolved by their owning boundary.
    """
    if light_id != "5":
        return None

    ceilings: list[int] = []
    if zone == "desk" and period is not None:
        desk_cap = DESK_L5_COMFORT_CEILING.get(period)
        if desk_cap is not None:
            ceilings.append(desk_cap)
        # Reduce wall wash from the glass lamp during bright Gaming periods.
        # The shaded lamp keeps the room usable through dark scenes.
        if mode == "gaming" and period in ("day", "evening"):
            ceilings.append(56 if period == "day" else 46)

    if mode == "watching" and period == "day":
        canonical = ACTIVITY_LIGHT_STATES["watching"]["day"]["5"].get("bri")
        if isinstance(canonical, (int, float)):
            ceilings.append(int(canonical))

    return min(ceilings) if ceilings else None


def enforce_fixture_comfort_invariants(
    state: dict[str, Any], mode: str, period: Optional[str], zone: Optional[str],
) -> dict[str, Any]:
    """Apply final autonomous fixture-comfort limits to a per-light state.

    Run this after Activity, learner, brightness, lux, weather, and physical
    overlays so no weaker composition layer can re-lift glare-prone fixtures.
    Manual/transit/external ownership is still enforced later by its owner.
    """
    light = state.get("5")
    if not isinstance(light, dict) or light.get("on") is False:
        return state
    bri = light.get("bri")
    if not isinstance(bri, (int, float)):
        return state
    ceiling = get_fixture_comfort_brightness_ceiling("5", mode, period, zone)
    if ceiling is None or bri <= ceiling:
        return state
    result = {
        light_id: value.copy() if isinstance(value, dict) else value
        for light_id, value in state.items()
    }
    result["5"]["bri"] = ceiling
    return result


def enforce_watching_day_l5_comfort(
    state: dict[str, Any], mode: str, period: str,
) -> dict[str, Any]:
    """Compatibility wrapper for the pre-#244 Watching/day-only guard."""
    return enforce_fixture_comfort_invariants(state, mode, period, zone=None)


def is_zone_posture_freshness_ok(
    committed_at: Optional[datetime],
    now: Optional[datetime] = None,
) -> bool:
    """True if a zone/posture commit timestamp is fresh enough to honor.

    Matches the staleness threshold ConfidenceFusion uses, so a stale
    camera commit (e.g. from before the last sleep cycle) can't leak
    into the lighting decision.

    A ``None`` ``committed_at`` returns False (no fresh commit).
    """
    if committed_at is None:
        return False
    if now is None:
        now = datetime.now(timezone.utc)
    age = (now - committed_at).total_seconds()
    return age <= ZONE_POSTURE_FRESHNESS_SECONDS


# ---------------------------------------------------------------------------
# Weather adjustment — pure (caller resolves the condition string)
# ---------------------------------------------------------------------------


def classify_weather(desc: str, weather: dict[str, Any]) -> Optional[str]:
    """Map a weather description string + payload to a condition category.

    Returns one of "thunderstorm", "rain", "snow", "clouds",
    "golden_hour", or None. The golden-hour case reads the sunset
    timestamp from ``weather`` to decide if we're within the ±30
    minute window. Few/scattered/minimal and partly cloudy descriptions
    are neutral: they do not establish the daylight loss assumed by the
    full ``clouds`` compensation. Raw grid sky cover remains provider
    context, not a lighting command or an inferred coverage threshold.
    """
    if "thunderstorm" in desc:
        return "thunderstorm"
    if "rain" in desc or "drizzle" in desc:
        return "rain"
    if "snow" in desc:
        return "snow"
    if any(term in desc for term in (
        "few cloud", "scattered cloud", "minimal cloud", "partly cloud",
    )):
        return None
    if "overcast" in desc or "cloud" in desc:
        return "clouds"
    if "clear" in desc:
        now = datetime.now(tz=TZ)
        sunset_ts = weather.get("sunset")
        if sunset_ts:
            sunset_utc = datetime.fromtimestamp(sunset_ts, tz=timezone.utc)
            sunset_local = sunset_utc.astimezone(TZ)
            minutes_to_sunset = (sunset_local - now).total_seconds() / 60
            if -30 <= minutes_to_sunset <= 30:
                return "golden_hour"
    return None


def adjust_single_light(
    light: dict[str, Any], condition: str,
) -> dict[str, Any]:
    """Apply weather adjustment to a single light's state dict.

    Respects CT vs HSB: if the light uses ``ct``, adjustments shift
    color temperature. If it uses ``hue``/``sat``, adjustments shift
    those values instead. Never mixes the two color spaces.
    """
    adj = {**light}
    uses_ct = "ct" in adj
    authored_bri = int(adj.get("bri", 200))
    aesthetic_dim_floor = max(1, int(round(authored_bri * 0.70)))
    aesthetic_bright_ceiling = max(1, int(round(authored_bri * 1.30)))

    if condition == "thunderstorm":
        adj["bri"] = max(aesthetic_dim_floor, authored_bri - 30)
        if uses_ct:
            adj["ct"] = max(153, adj["ct"] - 80)
        else:
            adj["hue"] = min(65535, adj.get("hue", 8000) + 12000)
            adj["sat"] = min(254, adj.get("sat", 100) + 60)

    elif condition == "rain":
        adj["bri"] = max(aesthetic_dim_floor, authored_bri - 15)
        if uses_ct:
            adj["ct"] = max(153, adj["ct"] - 50)
        else:
            adj["hue"] = max(0, adj.get("hue", 8000) + 4000)
            adj["sat"] = min(254, adj.get("sat", 100) + 30)

    elif condition == "snow":
        adj["bri"] = min(254, aesthetic_bright_ceiling, authored_bri + 25)
        if uses_ct:
            adj["ct"] = max(153, adj["ct"] - 60)

    elif condition == "clouds":
        adj["bri"] = max(aesthetic_dim_floor, int(authored_bri * 0.85))
        if uses_ct:
            adj["ct"] = min(500, adj["ct"] + 25)

    elif condition == "golden_hour":
        if uses_ct:
            adj["ct"] = min(500, adj["ct"] + 50)
        else:
            adj["hue"] = min(65535, adj.get("hue", 8000) + 3000)
            adj["sat"] = min(254, adj.get("sat", 100) + 40)

    return adj


def apply_weather_adjust(
    state: dict[str, Any],
    condition: Optional[str],
) -> dict[str, Any]:
    """Apply subtle weather-based adjustments to light states.

    Caller resolves the condition (via ``classify_weather`` or by
    pulling it off the cached weather payload). ``None`` means
    "no condition matched" — function is a no-op.

    Works with both flat and per-light formats. Lights that are off
    pass through untouched.
    """
    if condition is None:
        return state

    if _is_per_light_dict(state):
        return {
            lid: adjust_single_light(ls, condition) if ls.get("on", True) else ls
            for lid, ls in state.items()
        }
    return adjust_single_light(state, condition)


# ---------------------------------------------------------------------------
# Functional-mode weather brightness — opposite sign from apply_weather_adjust
# ---------------------------------------------------------------------------
# Mood-mode weather_adjust DIMS lights on rain/clouds (gloomy mood). For
# functional modes the ambient daylight drop is the problem, not the mood —
# desk lamps need MORE output when natural light fades.
#
# Keyed by (mode, period, condition). Evening/night magnitudes are smaller
# than day because after sunset the room is artificial-dominant and the
# weather's contribution to actual luminance is much weaker — too aggressive
# a multiplier defeats the mode's intentional brightness curve. Day values
# are larger because outdoor light is the dominant source and storm-driven
# suppression is real.
#
# Composes multiplicatively on top of apply_lux_multiplier so the two
# compensations stack mildly. Layer-1 of the weather-aware brightness work
# (extended 2026-05-18 from gaming-day-only to a 3-axis grid covering
# gaming/working/watching across day/evening/night).

FUNCTIONAL_WEATHER_BRIGHTNESS_MODES = frozenset(("gaming", "working", "watching"))
FUNCTIONAL_WEATHER_LIGHT_IDS = {
    "gaming": frozenset({"2"}),
    "working": frozenset({"2"}),
    "watching": frozenset({"2"}),
}

def get_functional_weather_light_ids(mode: str) -> frozenset[str]:
    """Return fixture ids eligible for functional weather brightness."""
    return FUNCTIONAL_WEATHER_LIGHT_IDS.get(mode, frozenset())


FUNCTIONAL_WEATHER_BRIGHTNESS: dict[tuple[str, str, str], float] = {
    # gaming — peripheral accents + screen sync; biggest day boost
    ("gaming",   "day",     "thunderstorm"): 1.20,
    ("gaming",   "day",     "rain"):         1.15,
    ("gaming",   "day",     "clouds"):       1.10,
    ("gaming",   "day",     "snow"):         1.05,
    ("gaming",   "evening", "thunderstorm"): 1.10,
    ("gaming",   "evening", "rain"):         1.07,
    ("gaming",   "evening", "clouds"):       1.05,
    ("gaming",   "night",   "thunderstorm"): 1.05,

    # working — desk-dominant CT lighting; storms suppress task visibility
    ("working",  "day",     "thunderstorm"): 1.18,
    ("working",  "day",     "rain"):         1.12,
    ("working",  "day",     "clouds"):       1.08,
    ("working",  "day",     "snow"):         1.04,
    ("working",  "evening", "thunderstorm"): 1.08,
    ("working",  "evening", "rain"):         1.05,
    ("working",  "evening", "clouds"):       1.03,

    # watching — projector mode; smaller lifts to preserve cinematic dim intent
    ("watching", "day",     "thunderstorm"): 1.10,
    ("watching", "day",     "rain"):         1.06,
    ("watching", "day",     "clouds"):       1.04,
}


def get_functional_weather_multiplier(
    mode: str,
    period: Optional[str],
    condition: Optional[str],
) -> float:
    """Return the (mode, period, condition) brightness multiplier, or 1.0.

    Single source of truth for both ``apply_functional_weather_brightness``
    (the bri pipeline) and ``ScreenSyncService._scale_for_ambient`` (the
    sync-cap envelope). Returns 1.0 for any unmapped bucket — same shape
    as the prior single-axis ``FUNCTIONAL_WEATHER_BRIGHTNESS.get(cond, 1.0)``
    call screen_sync used to make directly.
    """
    if mode not in FUNCTIONAL_WEATHER_BRIGHTNESS_MODES:
        return 1.0
    if period is None or condition is None:
        return 1.0
    return FUNCTIONAL_WEATHER_BRIGHTNESS.get((mode, period, condition), 1.0)


def apply_functional_weather_brightness(
    state: dict[str, Any],
    mode: str,
    period: str,
    condition: Optional[str],
    learner_has_learned: Optional[set[str]] = None,
) -> dict[str, Any]:
    """Brighten functional-mode lights on dim-ambient weather.

    No-op for any (mode, period, condition) without an entry in
    ``FUNCTIONAL_WEATHER_BRIGHTNESS``. ``learner_has_learned`` is the set
    of light_ids whose ``(mode, period, condition)`` bucket already has a
    learned preference — those lights skip the heuristic boost (Layer 5
    fade-out gate, wired up once the learner is weather-aware).
    """
    mult = get_functional_weather_multiplier(mode, period, condition)
    if mult == 1.0:
        return state

    skip = learner_has_learned or set()

    if _is_per_light_dict(state):
        result: dict[str, Any] = {}
        eligible = FUNCTIONAL_WEATHER_LIGHT_IDS.get(mode, frozenset())
        for lid, ls in state.items():
            ls_copy = ls.copy()
            if lid in skip or lid not in eligible:
                result[lid] = ls_copy
                continue
            if ls_copy.get("on", True) and "bri" in ls_copy:
                ls_copy["bri"] = max(1, min(254, int(ls_copy["bri"] * mult)))
            result[lid] = ls_copy
        return result

    result = state.copy()
    if result.get("on", True) and "bri" in result:
        result["bri"] = max(1, min(254, int(result["bri"] * mult)))
    return result


def enforce_post_sunset_ct_warmth(
    state: dict[str, Any], period: str, minimum_ct: int = 333,
) -> dict[str, Any]:
    """Enforce the global post-sunset CT warmth floor after all transforms."""
    if period not in ("evening", "night", "late_night"):
        return state
    if _is_per_light_dict(state):
        result = {lid: light.copy() for lid, light in state.items()}
        for light in result.values():
            if light.get("on", True) and "ct" in light and light["ct"] < minimum_ct:
                light["ct"] = minimum_ct
        return result
    result = state.copy()
    if result.get("on", True) and "ct" in result and result["ct"] < minimum_ct:
        result["ct"] = minimum_ct
    return result


# Nominal 1.0x Gaming/day functional floors and lift caps. These are
# deliberately not palette definitions: the overlay changes brightness only.
# Both floors and caps scale with the user's configured Gaming brightness
# multiplier so that control remains meaningful.
GAMING_DAY_SURROUND_WEATHER_FLOORS: dict[str, tuple[int, int]] = {
    "clouds": (155, 50),
    "rain": (170, 70),
    "thunderstorm": (180, 75),
}
GAMING_DAY_SURROUND_CAPS = {"1": 190, "3": 85, "4": 85}


def apply_gaming_day_surround_brightness(
    state: dict[str, Any],
    mode: str,
    period: str,
    condition: Optional[str],
    lux_reading: Optional[float] = None,
    baseline_lux: Optional[float] = None,
    brightness_multiplier: float = 1.0,
) -> dict[str, Any]:
    """Apply the lift-only Gaming/day L1/L3/L4 functional surround."""
    if mode != "gaming" or period != "day" or not _is_per_light_dict(state):
        return state

    result = {lid: light.copy() for lid, light in state.items()}
    weather_l1, weather_kitchen = GAMING_DAY_SURROUND_WEATHER_FLOORS.get(
        condition or "", (0, 0),
    )
    lux_mult = 1.0
    if lux_reading is not None:
        lux_mult = max(1.0, lux_to_multiplier(
            lux_reading,
            float(baseline_lux) if baseline_lux else LUX_NEUTRAL_LUX,
        ))

    mode_mult = max(0.0, float(brightness_multiplier))

    def scaled(value: int) -> int:
        return max(1, min(254, int(round(value * mode_mult))))

    def target(light_id: str, weather_floor: int) -> int:
        current = int(result[light_id]["bri"])
        cap = scaled(GAMING_DAY_SURROUND_CAPS[light_id])
        floor = scaled(weather_floor) if weather_floor > 0 else 0
        proposed_lift = min(
            cap,
            max(floor, int(current * lux_mult)),
        )
        # Strictly lift-only: never clamp a brighter upstream result down.
        return max(current, proposed_lift)

    if result.get("1", {}).get("on", True) and "bri" in result.get("1", {}):
        result["1"]["bri"] = target("1", weather_l1)

    kitchen_ids = [
        lid for lid in ("3", "4")
        if result.get(lid, {}).get("on", True) and "bri" in result.get(lid, {})
    ]
    if kitchen_ids:
        pair_current = max(int(result[lid]["bri"]) for lid in kitchen_ids)
        pair_cap = scaled(GAMING_DAY_SURROUND_CAPS["3"])
        pair_floor = scaled(weather_kitchen) if weather_kitchen > 0 else 0
        proposed_lift = min(
            pair_cap,
            max(pair_floor, int(pair_current * lux_mult)),
        )
        pair_bri = max(pair_current, proposed_lift)
        for lid in kitchen_ids:
            result[lid]["bri"] = pair_bri

    return result
