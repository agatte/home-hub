"""
Celebration orchestrator — Game Day light + TTS choreography.

Subscribes to GameDayService.register_on_play_event /
register_on_state_transition. On scoring plays and kickoff/end-of-game state transitions, runs a hand-tuned light sequence in
parallel with a randomized TTS line, broadcasting a `gameday_celebration`
WebSocket frame so the SvelteKit frontend can flair.

Spec: docs/GAMEDAY_SPEC.md §2.2, §3.2, §4.2, §4.4.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import random
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from backend.services.celebration_volume_policy import compute_celebration_volume
from backend.services.fg_tts_picker import BIG_KICK_THRESHOLD_YARDS, FG_FALLBACK_LINES
from backend.services.gameday_service import (
    GameDayState,
    GameDayStateTransition,
    PlayEvent,
)
from backend.services.gameday_viewer_sync import ViewerReleaseResult

logger = logging.getLogger("home_hub.celebration")


# ---------------------------------------------------------------------------
# Dataclasses (spec §4.2)
# ---------------------------------------------------------------------------

@dataclass
class LightStep:
    """A single timed light command. `delay_ms` is measured from the
    sequence start, not from the previous step — sequences sleep
    cumulatively in `_run_sequence`."""
    light_id: str
    delay_ms: int
    state: dict


@dataclass
class CelebrationSequence:
    """Hand-tuned light + TTS choreography for one event type.

    ``base_volume`` is the per-event starting volume the volume policy
    builds on top of. The d9c1fcd live test showed ``duck_volume=10``
    was inaudible from the couch — this is the floor that the policy
    then bumps up for big WPA swings or down for blowouts / late-night
    / no-one-home.
    """
    light_steps: list[LightStep]
    tts_lines: list[str]
    duration_seconds: float
    tts_voice: str = "en-US-GuyNeural"
    base_volume: int = 30


# ---------------------------------------------------------------------------
# Sequence library
#
# Placeholder values — main session iterates with lighting-curator subagent.
# Spec §2.2 sketch:
#   touchdown      = blue/white pulse rotation L1→L2→L3→L4 (350ms each) +
#                    3s sustained multi-pulse, fade to baseline.
#   field_goal     = single blue/white pulse + brief flash (2-3s).
#   kickoff        = one-shot warm Colts-tinted baseline activation.
#   end_of_game_*  = win = 5-8s celebration; loss = silent gentle fade.
#
# Hard rules from feedback_lighting_design_principles.md:
#   • Kitchen pair (L3 + L4) MUST match in functional modes — gameday is
#     functional. Every step here that touches L3 also touches L4 with the
#     same {bri, hue, sat, ct, on}; the reverse holds. The light_steps
#     emit the L3 frame followed immediately by the same-state L4 frame
#     so the bridge writes both before the next pulse rotates.
#   • Gameday uses HSB (saturated Colts blue / white pulses), not CT.
# ---------------------------------------------------------------------------

# Colts blue (hue 47000) and white (sat 0). Saturation calibrated by the
# lighting curator: 215 instead of 254 for the pulse helper, matching the
# gaming-retune precedent (sat=240 → 180-200) so the room's cream/wood
# textile palette doesn't read as a saturated cave when every light pulses
# at peak together. Single-light sustained accents (the L1 baseline) can
# absorb a stronger saturation, but the celebration pulse is the primary
# anti-pattern surface. Hue aligned with light_state_calculator gameday
# day variant (47000) so post-celebration fade-home matches the canonical
# baseline the automation engine reconciles toward.
_COLTS_BLUE_HUE = 47000
_COLTS_BLUE_SAT = 215
_WHITE_SAT = 0

# Gameday baseline that sequences fade back to. Aligned with the day variant
# of `ACTIVITY_LIGHT_STATES["gameday"]` in `light_state_calculator.py:282-285`
# so a celebration's fade-home lands at the same per-light state the
# automation engine reconciles to — eliminates the prior drift where post-
# celebration values differed from steady-state gameday lighting.
# Kitchen pair (L3 ≡ L4) preserved by both lights referencing
# `_BASELINE_KITCHEN` (bri/hue/sat all matched).
# L5 added 2026-05-11 — desk-side clear-housing lamp. Phase A places L5
# as a mirror of L2 in every celebration step (same pulses, same fade
# target). Phase C lighting-curator pass will distinguish L5 — clear
# housing makes the bulb itself visible, so saturated Colts blue at
# peak reads sharper from L5 than from L2's fabric-shade diffusion.
_BASELINE_L1 = {"on": True, "bri": 150, "hue": _COLTS_BLUE_HUE, "sat": 185}
_BASELINE_FILL = {"on": True, "bri": 200, "hue": 8000, "sat": 130}  # L2 + L5 warm amber
_BASELINE_KITCHEN = {"on": True, "bri": 140, "hue": 8000, "sat": 130}  # L3 + L4 kitchen pair
_BASELINE_PLANT = {"on": True, "bri": 150, "hue": _COLTS_BLUE_HUE, "sat": 170}  # L6 accent wash


def _pulse(light_id: str, delay_ms: int, *, blue: bool = True, bri: int = 254,
           transition: int = 1) -> LightStep:
    """Helper: one frame of a Colts-blue or white pulse."""
    return LightStep(
        light_id=light_id,
        delay_ms=delay_ms,
        state={
            "on": True,
            "bri": bri,
            "hue": _COLTS_BLUE_HUE,
            "sat": _COLTS_BLUE_SAT if blue else _WHITE_SAT,
            "transitiontime": transition,
        },
    )


def _plant_pulse(delay_ms: int, *, bri: int = 225, transition: int = 1) -> LightStep:
    """Plant Wash (L6): keep a Colts-blue anchor while brightness pulses."""
    return _pulse("6", delay_ms, blue=True, bri=bri, transition=transition)


def _baseline_step(light_id: str, delay_ms: int, base: dict,
                   transition: int = 10) -> LightStep:
    state = dict(base)
    state["transitiontime"] = transition
    return LightStep(light_id=light_id, delay_ms=delay_ms, state=state)


def _baseline_fade(delay_ms: int, *, transition: int) -> list[LightStep]:
    return [
        _baseline_step("1", delay_ms, _BASELINE_L1, transition=transition),
        _baseline_step("6", delay_ms, _BASELINE_PLANT, transition=transition),
        _baseline_step("2", delay_ms, _BASELINE_FILL, transition=transition),
        _baseline_step("5", delay_ms, _BASELINE_FILL, transition=transition),
        _baseline_step("3", delay_ms, _BASELINE_KITCHEN, transition=transition),
        _baseline_step("4", delay_ms, _BASELINE_KITCHEN, transition=transition),
    ]


# ----- Touchdown: ~6s. Rotation L1→L2/L5→L3+L4 (kitchen pair fires together,
#       L5 mirrors L2 on the same beat) at 350ms each, then 3s sustained
#       alternating blue/white across the primary fixtures while L6 holds a
#       Colts-blue accent pulse, then fade home.
# L5 mirrors L2 on every beat — Phase A placeholder; Phase C curator pass.
_TD_STEPS: list[LightStep] = [
    # Rotation phase: 350ms beats. L3 + L4 fire on the same beat (kitchen pair).
    _pulse("1", 0, blue=True),
    _plant_pulse(0, bri=225),
    _pulse("2", 350, blue=False),
    _pulse("5", 350, blue=False),  # L5 mirrors L2 placeholder
    _pulse("3", 700, blue=True),
    _pulse("4", 700, blue=True),  # kitchen pair beat
    # Sustained multi-pulse: alternate blue ↔ white across the full room
    # stays Colts-blue and pulses brightness every 400ms for 2.4s.
    _pulse("1", 1200, blue=False),
    _plant_pulse(1200, bri=240),
    _pulse("2", 1200, blue=True),
    _pulse("5", 1200, blue=True),
    _pulse("3", 1200, blue=False),
    _pulse("4", 1200, blue=False),  # kitchen pair
    _pulse("1", 1600, blue=True),
    _plant_pulse(1600, bri=205),
    _pulse("2", 1600, blue=False),
    _pulse("5", 1600, blue=False),
    _pulse("3", 1600, blue=True),
    _pulse("4", 1600, blue=True),
    _pulse("1", 2000, blue=False),
    _plant_pulse(2000, bri=240),
    _pulse("2", 2000, blue=True),
    _pulse("5", 2000, blue=True),
    _pulse("3", 2000, blue=False),
    _pulse("4", 2000, blue=False),
    _pulse("1", 2400, blue=True),
    _plant_pulse(2400, bri=205),
    _pulse("2", 2400, blue=False),
    _pulse("5", 2400, blue=False),
    _pulse("3", 2400, blue=True),
    _pulse("4", 2400, blue=True),
    _pulse("1", 2800, blue=False),
    _plant_pulse(2800, bri=240),
    _pulse("2", 2800, blue=True),
    _pulse("5", 2800, blue=True),
    _pulse("3", 2800, blue=False),
    _pulse("4", 2800, blue=False),
    # Fade home to gameday baseline. transitiontime=20 (=2.0s).
    *_baseline_fade(3500, transition=20),
]

# ----- Field goal: ~2.5s. Single blue pulse → white flash → fade home.
_FG_STEPS: list[LightStep] = [
    _pulse("1", 0, blue=True),
    _plant_pulse(0, bri=225),
    _pulse("2", 0, blue=True),
    _pulse("5", 0, blue=True),  # L5 mirrors L2 placeholder
    _pulse("3", 0, blue=True),
    _pulse("4", 0, blue=True),
    _pulse("1", 500, blue=False),
    _plant_pulse(500, bri=180),
    _pulse("2", 500, blue=False),
    _pulse("5", 500, blue=False),
    _pulse("3", 500, blue=False),
    _pulse("4", 500, blue=False),
    *_baseline_fade(1500, transition=10),
]

# ----- Kickoff: 3-beat wave across the apartment (~1.7s). L1 → L2 →
#       (L3+L4 kitchen pair beat) at 150ms each, then settle to gameday
#       baseline. Wave preserves the kitchen pair invariant by firing
#       L3 and L4 on the same beat — the visual reads as a wave from the
#       living room to the kitchen rather than four sequential beats.
_KICKOFF_STEPS: list[LightStep] = [
    # Wave: each pulse fades in over ~100ms (transition=1).
    _pulse("1", 0, blue=True),
    _plant_pulse(0, bri=225),
    _pulse("2", 150, blue=True),
    _pulse("5", 150, blue=True),  # L5 mirrors L2 placeholder
    _pulse("3", 300, blue=True),
    _pulse("4", 300, blue=True),  # kitchen pair beat
    # Settle to gameday baseline. transitiontime=10 (=1.0s).
    *_baseline_fade(700, transition=10),
]

# ----- End of game (win): 6s — sustained blue/white celebration → baseline.
_EOG_WIN_STEPS: list[LightStep] = [
    _pulse("1", 0, blue=True, bri=254),
    _plant_pulse(0, bri=254),
    _pulse("2", 0, blue=False, bri=254),
    _pulse("5", 0, blue=False, bri=254),  # L5 mirrors L2 placeholder
    _pulse("3", 0, blue=True, bri=254),
    _pulse("4", 0, blue=True, bri=254),
    _pulse("1", 600, blue=False, bri=254),
    _plant_pulse(600, bri=210),
    _pulse("2", 600, blue=True, bri=254),
    _pulse("5", 600, blue=True, bri=254),
    _pulse("3", 600, blue=False, bri=254),
    _pulse("4", 600, blue=False, bri=254),
    _pulse("1", 1200, blue=True, bri=254),
    _plant_pulse(1200, bri=254),
    _pulse("2", 1200, blue=False, bri=254),
    _pulse("5", 1200, blue=False, bri=254),
    _pulse("3", 1200, blue=True, bri=254),
    _pulse("4", 1200, blue=True, bri=254),
    _pulse("1", 1800, blue=False, bri=254),
    _plant_pulse(1800, bri=210),
    _pulse("2", 1800, blue=True, bri=254),
    _pulse("5", 1800, blue=True, bri=254),
    _pulse("3", 1800, blue=False, bri=254),
    _pulse("4", 1800, blue=False, bri=254),
    _pulse("1", 2400, blue=True, bri=254),
    _plant_pulse(2400, bri=254),
    _pulse("2", 2400, blue=False, bri=254),
    _pulse("5", 2400, blue=False, bri=254),
    _pulse("3", 2400, blue=True, bri=254),
    _pulse("4", 2400, blue=True, bri=254),
    *_baseline_fade(4000, transition=30),
]

# ----- End of game (loss): silent ~6s gentle fade from current state to a
#       muted, lower-saturation Colts-blue → eventually let auto mode
#       reapply via the post-game clear. tts_lines = [] (spec §2.2: silent).
_EOG_LOSS_STEPS: list[LightStep] = [
    LightStep(light_id="1", delay_ms=0,
              state={"on": True, "bri": 100, "hue": _COLTS_BLUE_HUE,
                     "sat": 180, "transitiontime": 30}),
    LightStep(light_id="6", delay_ms=0,
              state={"on": True, "bri": 60, "hue": _COLTS_BLUE_HUE,
                     "sat": 160, "transitiontime": 30}),
    LightStep(light_id="2", delay_ms=0,
              state={"on": True, "bri": 80, "hue": 8000,
                     "sat": 120, "transitiontime": 30}),
    # L5 mirrors L2 placeholder — Phase A; Phase C curator pass.
    LightStep(light_id="5", delay_ms=0,
              state={"on": True, "bri": 80, "hue": 8000,
                     "sat": 120, "transitiontime": 30}),
    LightStep(light_id="3", delay_ms=0,
              state={"on": True, "bri": 80, "hue": 8000,
                     "sat": 120, "transitiontime": 30}),
    LightStep(light_id="4", delay_ms=0,
              state={"on": True, "bri": 80, "hue": 8000,
                     "sat": 120, "transitiontime": 30}),
    # Timing sentinel: keep the serialized celebration owner through the
    # intended six-second muted-loss window before steady-state reconcile.
    LightStep(light_id="6", delay_ms=6000,
              state={"on": True, "bri": 60, "hue": _COLTS_BLUE_HUE,
                     "sat": 160, "transitiontime": 1}),
]

# ----- Safety: ~3s. 4-beat alternating-color flash across all 6 lights.
# Rare scoring event (defense-driven 2 points + ball back); deserves a
# distinctive cadence — sharp short pulses (vs TD's longer rotation) so
# the apartment reads it as a *defensive* moment, not an offensive one.
_SAFETY_STEPS: list[LightStep] = [
    _pulse("1", 0, blue=False, bri=254),
    _plant_pulse(0, bri=190),
    _pulse("2", 0, blue=False, bri=254),
    _pulse("5", 0, blue=False, bri=254),
    _pulse("3", 0, blue=False, bri=254),
    _pulse("4", 0, blue=False, bri=254),
    _pulse("1", 400, blue=True, bri=254),
    _plant_pulse(400, bri=240),
    _pulse("2", 400, blue=True, bri=254),
    _pulse("5", 400, blue=True, bri=254),
    _pulse("3", 400, blue=True, bri=254),
    _pulse("4", 400, blue=True, bri=254),
    _pulse("1", 800, blue=False, bri=254),
    _plant_pulse(800, bri=190),
    _pulse("2", 800, blue=False, bri=254),
    _pulse("5", 800, blue=False, bri=254),
    _pulse("3", 800, blue=False, bri=254),
    _pulse("4", 800, blue=False, bri=254),
    _pulse("1", 1200, blue=True, bri=254),
    _plant_pulse(1200, bri=240),
    _pulse("2", 1200, blue=True, bri=254),
    _pulse("5", 1200, blue=True, bri=254),
    _pulse("3", 1200, blue=True, bri=254),
    _pulse("4", 1200, blue=True, bri=254),
    *_baseline_fade(2000, transition=20),
]

# ----- Extra point (PAT good): ~0.5s. Single brief L1-only pulse — fires
# after every offensive TD, so this MUST be subtle. Just enough to ack
# "yes the kick was good." Other 4 lights stay at baseline.
_PAT_STEPS: list[LightStep] = [
    _pulse("1", 0, blue=True, bri=220, transition=2),
    _baseline_step("1", 500, _BASELINE_L1, transition=5),
]

# ----- Two-point conversion: ~2s. Bigger than PAT (deliberate gutsy call,
# higher leverage), smaller than full TD. Two rotation beats + fade home.
_2PT_STEPS: list[LightStep] = [
    # Beat 1: alternating blue/white across the room.
    _pulse("1", 0, blue=True, bri=254),
    _plant_pulse(0, bri=240),
    _pulse("2", 0, blue=False, bri=254),
    _pulse("5", 0, blue=False, bri=254),
    _pulse("3", 0, blue=True, bri=254),
    _pulse("4", 0, blue=True, bri=254),
    # Beat 2: flip the alternation.
    _pulse("1", 600, blue=False, bri=254),
    _plant_pulse(600, bri=200),
    _pulse("2", 600, blue=True, bri=254),
    _pulse("5", 600, blue=True, bri=254),
    _pulse("3", 600, blue=False, bri=254),
    _pulse("4", 600, blue=False, bri=254),
    # Fade home.
    *_baseline_fade(1500, transition=10),
]

# ----- Defensive TD (pick-six / fumble-return TD): ~4s. Distinct flavor
# vs offensive TD — turnover going for points is its own emotional
# moment. Phase 1 stays all-blue (signals "defense") for 1.5s before
# rotating blue/white (signals "and they scored"), then fades home.
_DEFENSIVE_TD_STEPS: list[LightStep] = [
    # Phase 1: all blue, sustained ~1.5s.
    _pulse("1", 0, blue=True, bri=254),
    _plant_pulse(0, bri=254),
    _pulse("2", 0, blue=True, bri=254),
    _pulse("5", 0, blue=True, bri=254),
    _pulse("3", 0, blue=True, bri=254),
    _pulse("4", 0, blue=True, bri=254),
    # Phase 2: rotate to signal the score.
    _pulse("1", 1500, blue=False, bri=254),
    _plant_pulse(1500, bri=230),
    _pulse("2", 1500, blue=True, bri=254),
    _pulse("5", 1500, blue=True, bri=254),
    _pulse("3", 1500, blue=False, bri=254),
    _pulse("4", 1500, blue=False, bri=254),
    _pulse("1", 2000, blue=True, bri=254),
    _plant_pulse(2000, bri=200),
    _pulse("2", 2000, blue=False, bri=254),
    _pulse("5", 2000, blue=False, bri=254),
    _pulse("3", 2000, blue=True, bri=254),
    _pulse("4", 2000, blue=True, bri=254),
    _pulse("1", 2500, blue=False, bri=254),
    _plant_pulse(2500, bri=230),
    _pulse("2", 2500, blue=True, bri=254),
    _pulse("5", 2500, blue=True, bri=254),
    _pulse("3", 2500, blue=False, bri=254),
    _pulse("4", 2500, blue=False, bri=254),
    # Fade home.
    *_baseline_fade(3500, transition=20),
]

# ----- Semantic football moment: ~1.2s lower-amp blue lift. This is for
# meaningful fourth-down stops / blocked punts that bypass the 15% WPA event
# threshold only while the game is competitive. No TTS, no white flash, and
# no kitchen pair writes: it should register below the generic big-play lane.
_SEMANTIC_MOMENTUM_STEPS: list[LightStep] = [
    _pulse("1", 0, blue=True, bri=215, transition=3),
    _plant_pulse(0, bri=200, transition=3),
    _pulse("2", 0, blue=True, bri=200, transition=3),
    _pulse("5", 0, blue=True, bri=175, transition=3),
    _baseline_step("1", 550, _BASELINE_L1, transition=6),
    _baseline_step("6", 550, _BASELINE_PLANT, transition=6),
    _baseline_step("2", 550, _BASELINE_FILL, transition=6),
    _baseline_step("5", 550, _BASELINE_FILL, transition=6),
]


# ----- WPA momentum "big play": ~2s lights-only flash. Lights-only by
# design — see Plan §10. Generic TTS for unknown play context would be
# bland; announcer TV audio is already carrying the moment. Shorter
# than the score celebrations so it can fire mid-drive without feeling
# like a strobe. The 8s orchestrator cooldown caps real density.
_BIG_PLAY_STEPS: list[LightStep] = [
    # Single unified blue flash on all 6 lights.
    _pulse("1", 0, blue=True, bri=254),
    _plant_pulse(0, bri=235, transition=1),
    _pulse("2", 0, blue=True, bri=254),
    _pulse("5", 0, blue=True, bri=254),
    _pulse("3", 0, blue=True, bri=254),
    _pulse("4", 0, blue=True, bri=254),
    # White-tinge midpoint at 500ms. transition=3 (300ms) softens the
    # mid-flash so back-to-back momentum fires (8s cooldown gap) read as
    # punctuation rather than strobe. Curator advisory 2026-05-15.
    _pulse("1", 500, blue=False, bri=200, transition=3),
    _plant_pulse(500, bri=185, transition=3),
    _pulse("2", 500, blue=False, bri=200, transition=3),
    _pulse("5", 500, blue=False, bri=200, transition=3),
    _pulse("3", 500, blue=False, bri=200, transition=3),
    _pulse("4", 500, blue=False, bri=200, transition=3),
    # Fade home in 1.5s — back to gameday baseline before next play.
    *_baseline_fade(1200, transition=10),
]


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

class CelebrationOrchestrator:
    """Owns light + TTS sequencing for gameday events.

    Wiring (done by main session in bootstrap):
        orch = CelebrationOrchestrator(hue, tts, ws, gameday)
        gameday.register_on_play_event(orch.on_play_event)
        gameday.register_on_state_transition(orch.on_state_transition)
    """

    SEQUENCES: dict[str, CelebrationSequence] = {
        "touchdown": CelebrationSequence(
            light_steps=_TD_STEPS,
            tts_lines=[
                "Touchdown Colts! {player} in for six!",
                "{player}! He goes the distance for the Colts!",
                "And it's a Colts touchdown! {player} finds the end zone!",
                "Six points! {player} punches it in!",
                "Touchdown Indianapolis! Way to go, {player}!",
            ],
            duration_seconds=6.0,
            base_volume=30,
        ),
        "field_goal": CelebrationSequence(
            light_steps=_FG_STEPS,
            tts_lines=list(FG_FALLBACK_LINES),
            duration_seconds=2.5,
            base_volume=28,
        ),
        "kickoff": CelebrationSequence(
            light_steps=_KICKOFF_STEPS,
            tts_lines=[
                "It's kickoff time! Let's go, Colts!",
                "We're underway! Go Colts!",
                "Here we go, Colts! Game on!",
            ],
            duration_seconds=1.7,
            base_volume=22,
        ),
        "end_of_game_win": CelebrationSequence(
            light_steps=_EOG_WIN_STEPS,
            tts_lines=[
                "Colts win! Final score, {colts_score} to {opp_score}!",
                "That's a Colts victory — {colts_score} to {opp_score}!",
                "Colts take it, {colts_score} to {opp_score}! Way to go boys!",
                "Final: Colts {colts_score}, {opponent} {opp_score}. Indy on top!",
            ],
            duration_seconds=6.0,
            base_volume=35,
        ),
        "end_of_game_loss": CelebrationSequence(
            light_steps=_EOG_LOSS_STEPS,
            tts_lines=[],  # silent on a loss (spec §2.2)
            duration_seconds=6.0,
            base_volume=0,  # tts_lines empty — base_volume unused
        ),
        # ── Slice C+ score-type coverage (2026-05-15) ─────────────────────
        # Each of the 4 below maps to a new gameday_service.PlayType. TTS
        # pools are placeholders — curator + user authoring pass tracked
        # separately (sibling to GH #6).
        "safety": CelebrationSequence(
            light_steps=_SAFETY_STEPS,
            tts_lines=[
                "Safety! Colts get two and the ball!",
                "Defense gets the safety!",
                "Two points and the ball back — safety, Colts!",
            ],
            # 4.0s = max_delay_ms 2000 + transition 20*100ms (fade duration).
            # Curator 2026-05-15: under-declared duration interrupts the
            # fade-home transition mid-flight; aligned with TD/EOG pattern.
            duration_seconds=4.0,
            base_volume=30,
        ),
        "extra_point_good": CelebrationSequence(
            light_steps=_PAT_STEPS,
            # Silent by design — fires after every offensive TD, TTS twice
            # per drive would be obnoxious. Lights-only ack.
            tts_lines=[],
            duration_seconds=0.5,
            base_volume=0,
        ),
        "two_point_conv": CelebrationSequence(
            light_steps=_2PT_STEPS,
            tts_lines=[
                "Two-point conversion is good!",
                "And the two-point try is successful!",
                "Colts get two — conversion is good!",
            ],
            duration_seconds=2.0,
            base_volume=28,
        ),
        "defensive_td": CelebrationSequence(
            light_steps=_DEFENSIVE_TD_STEPS,
            tts_lines=[
                "Pick-six! Defense takes it to the house!",
                "Defense scores Colts!",
                "Turnover, touchdown! Defense scores six!",
                "And the Colts defense puts it in the end zone!",
            ],
            # 6.0s = max_delay_ms 3500 + transition 20*100ms (fade) + 0.5s
            # buffer, matching the EOG-win pattern. Curator 2026-05-15.
            duration_seconds=6.0,
            base_volume=32,  # bigger emotional moment than offensive TD
        ),
        "return_td": CelebrationSequence(
            light_steps=_DEFENSIVE_TD_STEPS,
            tts_lines=[
                "Return touchdown! Colts take it to the house!",
                "Special teams scores for Indianapolis!",
                "Colts return it for six!",
                "Touchdown Colts - what a return!",
            ],
            duration_seconds=6.0,
            base_volume=32,
        ),
        # ── Game-sensitive semantic lane ────────────────────────────────
        "semantic_momentum": CelebrationSequence(
            light_steps=_SEMANTIC_MOMENTUM_STEPS,
            tts_lines=[],
            duration_seconds=1.2,
            base_volume=0,
        ),
        # ── WPA momentum lane (non-scoring Colts-positive big plays) ─────
        # Lights-only. Fires when _extract_new_momentum_plays surfaces a
        # play with Colts WPA >= MOMENTUM_WPA_THRESHOLD that isn't already a
        # scoring play. 8s orchestrator cooldown caps density.
        "big_play": CelebrationSequence(
            light_steps=_BIG_PLAY_STEPS,
            tts_lines=[],  # silent by design — see _BIG_PLAY_STEPS comment
            duration_seconds=2.0,
            base_volume=0,
        ),
    }

    COOLDOWN_SECONDS: float = 8.0
    VIEWER_TTS_PREPARE_TIMEOUT_SECONDS: float = 15.0
    VIEWER_TTS_PREPARE_KEYS = frozenset({
        "touchdown",
        "field_goal",
        "safety",
        "two_point_conv",
        "defensive_td",
        "return_td",
    })

    def __init__(
        self,
        hue_service: Any,
        tts_service: Any,
        ws_manager: Any,
        gameday_service: Any,
        automation_engine: Any = None,
        camera_service: Any = None,
        event_logger: Any = None,
        transition_boundary: Any = None,
        viewer_sync: Any = None,
    ) -> None:
        self._hue = hue_service
        self._tts = tts_service
        self._ws = ws_manager
        self._gameday = gameday_service
        # automation + camera are optional context for celebration_volume_policy:
        # • automation: current_mode (sleeping → suppress) + is_dnd_active()
        # • camera:    is_present_within_seconds(300) → -10 modifier
        # Either being None just means "no apartment context for the policy" —
        # falls back to base volume + WPA + game-state modifiers, no
        # suppression. This keeps the constructor backwards-compatible with
        # tests that haven't been updated.
        self._automation = automation_engine
        self._camera = camera_service
        # event_logger is optional for the same backwards-compat reason.
        # When wired, every successful set_light inside a sequence emits a
        # `light_adjustments` row tagged `trigger="celebration:<key>"` so
        # celebrations show up in get_state_history / nightly journal /
        # DB analytics. Bypass-fire-and-forget by contract: a logging
        # exception must never bubble into _run_light_steps.
        self._event_logger = event_logger
        self._transition_boundary = transition_boundary
        self._viewer_sync = viewer_sync
        self.booth = None
        self._viewer_sync_wait_tasks: set[asyncio.Task] = set()
        self._viewer_sync_active_tasks: set[asyncio.Task] = set()
        self._last_celebration_at: float = 0.0
        self._sequence_active: bool = False
        self._active_sequences = {}

    def is_active(self) -> bool:
        """True while transient celebration lighting owns the room."""
        return self._sequence_active

    def set_automation_engine(self, automation_engine: Any) -> None:
        """Late-bind the automation engine. Bootstrap may construct the
        orchestrator before automation is fully wired (or vice versa)."""
        self._automation = automation_engine

    def set_camera_service(self, camera_service: Any) -> None:
        """Late-bind the camera service. Camera is opt-in and may not be
        on app.state at orchestrator construction time."""
        self._camera = camera_service

    async def close(self) -> None:
        """Cancel queued viewer waits; let already-started sequences finish."""
        waiting = list(self._viewer_sync_wait_tasks)
        for task in waiting:
            if not task.done():
                task.cancel()
        if waiting:
            await asyncio.gather(*waiting, return_exceptions=True)

        active = [task for task in self._viewer_sync_active_tasks if not task.done()]
        if not active:
            return
        try:
            await asyncio.wait_for(
                asyncio.gather(*active, return_exceptions=True), timeout=8.0,
            )
        except asyncio.TimeoutError:
            for task in active:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*active, return_exceptions=True)

    # ------------------------------------------------------------------ Subscribers

    async def on_play_event(self, evt: PlayEvent) -> None:
        """Subscriber for GameDayService play events.

        Score celebrations fire for Colts side only (offensive TD / FG / 2PT /
        PAT / safety / defensive TD). Opponent scores are silent by design —
        spec §2.2 ("we don't TTS the other team's points"). Semantic
        defensive/special-teams events are Colts-favoring and lower-amp; the
        generic WPA momentum lane is also Colts-favoring: only positive
        Colts-perspective WPA may produce a ``big_play`` celebration.
        """
        # Score subtypes — Colts-only.
        if evt.scoring_team == "opp" and evt.play_type in (
            "touchdown", "field_goal", "safety",
            "extra_point_good", "two_point_conv", "defensive_td", "return_td",
        ):
            return

        # Defense in depth for generic momentum. The extractor should only emit
        # positive Colts-perspective WPA, but never let a negative swing or an
        # explicitly opponent-owned momentum event light the room.
        if evt.play_type == "momentum" and (
            evt.scoring_team == "opp"
            or (evt.wpa is not None and evt.wpa <= 0)
        ):
            return

        play_type_to_sequence: dict[str, str] = {
            "touchdown": "touchdown",
            "field_goal": "field_goal",
            "kickoff": "kickoff",
            "safety": "safety",
            "extra_point_good": "extra_point_good",
            "two_point_conv": "two_point_conv",
            "defensive_td": "defensive_td",
            "return_td": "return_td",
            "fourth_down_stop": "semantic_momentum",
            "blocked_punt": "semantic_momentum",
            "blocked_field_goal": "semantic_momentum",
            "interception": "semantic_momentum",
            "fumble_recovery": "semantic_momentum",
            "momentum": "big_play",
        }
        key = play_type_to_sequence.get(evt.play_type)
        if key is None:
            # `other` and anything unmapped — not a celebratable event.
            return

        # ESPN often embeds a successful PAT/2PT by mutating the parent TD
        # row. The derived event inherits the TD wallclock, which is not a
        # trustworthy timestamp for the later try. Preserve that provider truth
        # for state/history, but never invent a separately synchronized room
        # moment from the parent's timestamp. Standalone conversion rows with
        # their own provider wallclock remain celebratable.
        if (
            not evt.synthetic
            and evt.play_type in {"extra_point_good", "two_point_conv"}
            and not evt.timestamp_trusted
        ):
            logger.info(
                "celebration: skipping %s — embedded conversion has no "
                "independent provider timestamp",
                key,
            )
            return

        context = self._build_context(evt)
        allowed, reason = self._authority_allows(play=evt)
        if not allowed:
            logger.info(
                "celebration: skipping %s — authority gate: %s",
                key, reason,
            )
            return
        conversion_followup = evt.play_type in {
            "extra_point_good",
            "two_point_conv",
        }
        if self._maybe_defer_for_viewer(
            key, context, evt, bypass_cooldown=conversion_followup,
        ):
            return
        await self._run_sequence(
            key, context, play=evt, bypass_cooldown=conversion_followup,
        )

    def _log_timing(
        self, phase: str, key: str, play: Optional[PlayEvent], *,
        target: Optional[datetime] = None, outcome: Optional[str] = None,
    ) -> None:
        """Record local dispatch times, never assert physical playback or light output."""
        if play is None or play.synthetic or not logger.isEnabledFor(logging.INFO):
            return
        try:
            event = play.timestamp
            if event.tzinfo is None:
                event = event.replace(tzinfo=timezone.utc)
            row = {
                "phase": phase, "sequence": key, "at_ts": time.time(),
                "event_ts": event.timestamp(),
            }
            if target is not None:
                # Only inspect the clock on receipt and wait completion. Never log
                # the viewer frame, description, speech, or browser metadata.
                snap = self._viewer_sync.snapshot() if self._viewer_sync is not None else {}
                if not isinstance(snap, dict):
                    snap = {}
                anchor = target if target.tzinfo else target.replace(tzinfo=timezone.utc)
                offset = snap.get("program_time_offset_seconds")
                final = key in {"end_of_game_win", "end_of_game_loss"}
                row.update(
                    outcome=outcome, anchor_ts=anchor.timestamp(),
                    provider_ts=event.timestamp() if play.timestamp_trusted and not final else None,
                    enabled=snap.get("enabled"), recovering=snap.get("recovering"),
                    # Final observations can be gated by a later frame floor.
                    translated_target_ts=(
                        anchor.timestamp() + offset if not final and offset is not None else None
                    ),
                    media_ts=snap.get("media_timestamp"), lag_s=snap.get("lag_seconds"),
                    sample_age_s=snap.get("sample_age_seconds"), reason=snap.get("reason"),
                    authoritative=snap.get("authoritative"),
                    presentation_active=snap.get("presentation_active"),
                )
            logger.info("gameday_timing %s", json.dumps(row, separators=(",", ":"), allow_nan=False))
        except Exception:
            # Diagnostic failure must not release a deferred play or block dispatch.
            logger.debug("Game Day timing unavailable for %s", phase)

    def _maybe_defer_for_viewer(
        self,
        key: str,
        context: dict,
        play: PlayEvent,
        *,
        bypass_cooldown: bool,
        transition: Optional[GameDayStateTransition] = None,
        target: Optional[datetime] = None,
    ) -> bool:
        viewer_sync = self._viewer_sync
        if play.synthetic or (transition is not None and transition.synthetic):
            return False
        event_time = play.timestamp
        target_time = target or play.viewer_anchor or event_time
        if viewer_sync is None:
            self._log_timing("received", key, play, target=target_time, outcome="no_sync")
            return False
        apply_program_time_offset = not (
            transition is not None and transition.to_status == "final"
        )
        try:
            # Skip classification always uses the play's own provider time. A
            # later batch/presentation anchor may delay release, but must never
            # hide the fact that the actual play was jumped over.
            event_decision = viewer_sync.release_decision(
                event_time,
                apply_program_time_offset=apply_program_time_offset,
            )
            if event_decision.drop:
                self._log_timing("received", key, play, target=event_time, outcome="skipped_by_seek")
                logger.info(
                    "celebration: dropping %s - viewer skipped provider_ts=%s",
                    key, event_time.isoformat(),
                )
                return True
            decision = (
                event_decision
                if target_time == event_time
                else viewer_sync.release_decision(
                    target_time,
                    apply_program_time_offset=apply_program_time_offset,
                )
            )
        except Exception:
            logger.exception("celebration: viewer sync decision failed")
            self._log_timing("received", key, play, target=target_time, outcome="decision_error")
            return False
        self._log_timing("received", key, play, target=target_time, outcome=decision.reason)
        if decision.drop:
            logger.info(
                "celebration: dropping %s - viewer skipped release_ts=%s",
                key, target_time.isoformat(),
            )
            return True
        voiced_kickoff = key == "kickoff" and self.booth is not None
        if not decision.defer:
            if self.booth is not None and (key in self.VIEWER_TTS_PREPARE_KEYS or voiced_kickoff):
                try:
                    self.booth.prepare(play, context, target_time)
                    if self.booth.can_call(context):
                        context["visible_on_arrival"] = True
                except Exception:
                    logger.warning("Game Day immediate call unavailable")
            return False
        prepare_task = None
        if (
            (key in self.VIEWER_TTS_PREPARE_KEYS or voiced_kickoff)
            and inspect.iscoroutinefunction(getattr(self._tts, "prepare", None))
        ):
            if self.booth is not None:
                try:
                    self.booth.prepare(play, context, target_time)
                except Exception:
                    logger.warning("Game Day commentary unavailable for preparation")
            prepare_task = asyncio.create_task(
                self._prepare_viewer_tts(key, context, play),
                name=f"gameday-tts-prepare:{key}",
            )

        task = asyncio.create_task(
            self._run_viewer_synced_sequence(
                key, context, play, target_time, decision.seek_generation,
                bypass_cooldown, transition, apply_program_time_offset,
                prepare_task,
            ),
            name=f"gameday-viewer-sync:{key}",
        )
        self._viewer_sync_wait_tasks.add(task)
        task.add_done_callback(self._forget_viewer_sync_task)
        logger.info(
            "celebration: deferred %s until viewer reaches provider_ts=%s",
            key, target_time.isoformat(),
        )
        return True

    def _forget_viewer_sync_task(self, task: asyncio.Task) -> None:
        self._viewer_sync_wait_tasks.discard(task)
        self._viewer_sync_active_tasks.discard(task)

    async def _prepare_viewer_tts(
        self,
        key: str,
        context: dict,
        play: Optional[PlayEvent] = None,
    ) -> tuple[Optional[str], Any]:
        """Generate scoring speech while viewer sync is already waiting."""
        sequence = self.SEQUENCES.get(key)
        prepare = getattr(self._tts, "prepare", None)
        if (
            sequence is None
            or not sequence.tts_lines
            or not callable(prepare)
        ):
            return None, None

        text = await self.booth.prepare_line(context) if self.booth is not None else None
        if not text:
            text = await self._render_tts_text(sequence, context, key)
        if self.booth is not None and "voice_deadline" in context:
            # Leave time for ordinary preparation if the broadcast voice is slow.
            budget = context["voice_deadline"] - asyncio.get_running_loop().time() - 1
            if budget > 0 and self._compute_target_volume(sequence, play) is not None:
                prepared = await self.booth.prepare_voice(self._tts, key, text, timeout=budget)
                if prepared is not None:
                    return text, prepared
        try:
            prepared = await asyncio.wait_for(
                prepare(text),
                timeout=self.VIEWER_TTS_PREPARE_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "celebration: TTS preparation timed out for %s after %.1fs",
                key,
                self.VIEWER_TTS_PREPARE_TIMEOUT_SECONDS,
            )
            return text, None
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("celebration: TTS preparation failed for %s", key)
            return text, None

        if prepared is None:
            logger.info(
                "celebration: TTS preparation unavailable for %s; "
                "release will generate on demand",
                key,
            )
        else:
            logger.info("celebration: TTS prepared during viewer wait for %s", key)
        return text, prepared

    async def _discard_prepared_tts_task(
        self,
        task: Optional[asyncio.Task],
    ) -> None:
        if task is None:
            return
        if not task.done():
            task.cancel()
        try:
            _text, prepared = await task
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("celebration: prepared TTS cleanup task failed")
            return
        discard = getattr(self._tts, "discard_prepared", None)
        if prepared is not None and callable(discard):
            try:
                await discard(prepared)
            except Exception:
                logger.exception("celebration: prepared TTS discard failed")

    async def _run_viewer_synced_sequence(
        self,
        key: str,
        context: dict,
        play: PlayEvent,
        target: datetime,
        seek_generation: int,
        bypass_cooldown: bool,
        transition: Optional[GameDayStateTransition],
        apply_program_time_offset: bool,
        tts_prepare_task: Optional[asyncio.Task] = None,
    ) -> None:
        current = asyncio.current_task()
        try:
            try:
                result = await self._viewer_sync.wait_until_visible(
                    target,
                    seek_generation=seek_generation,
                    apply_program_time_offset=apply_program_time_offset,
                )
            except Exception:
                logger.exception(
                    "celebration: viewer sync wait failed for %s; using immediate fallback",
                    key,
                )
                result = ViewerReleaseResult.UNAVAILABLE

            self._log_timing("wait_finished", key, play, target=target, outcome=result)
            if result in {ViewerReleaseResult.SKIPPED_BY_SEEK, ViewerReleaseResult.TIMEOUT}:
                logger.info(
                    "celebration: dropping deferred %s — viewer sync result=%s",
                    key, result.value,
                )
                return

            # Batch release may wait on a later visual anchor. Re-check the
            # play's own provider timestamp after the wait so a Jump to Live
            # that crossed the actual event can never replay it at the later
            # batch frame.
            try:
                event_decision = self._viewer_sync.release_decision(
                    play.timestamp,
                    apply_program_time_offset=apply_program_time_offset,
                )
            except Exception:
                logger.exception(
                    "celebration: viewer sync post-wait decision failed for %s", key,
                )
                event_decision = None
            if event_decision is not None and event_decision.drop:
                logger.info(
                    "celebration: dropping deferred %s ? provider event was skipped",
                    key,
                )
                return

            if current is not None:
                self._viewer_sync_wait_tasks.discard(current)
                self._viewer_sync_active_tasks.add(current)
            viewer_delayed = result is ViewerReleaseResult.VISIBLE
            allowed, reason = self._authority_allows(
                play=play, transition=transition, viewer_delayed=viewer_delayed,
            )
            if not allowed:
                logger.info(
                    "celebration: dropping deferred %s — authority changed: %s",
                    key, reason,
                )
                return
            if result is ViewerReleaseResult.UNAVAILABLE:
                logger.info(
                    "celebration: viewer clock unavailable for %s; falling back immediate",
                    key,
                )
            await self._run_sequence(
                key,
                context,
                play=play,
                transition=transition,
                bypass_cooldown=bypass_cooldown,
                viewer_delayed=viewer_delayed,
                prepared_tts_task=tts_prepare_task,
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("celebration: deferred viewer-sync sequence failed: %s", key)
        finally:
            await self._discard_prepared_tts_task(tts_prepare_task)

    async def on_state_transition(self, transition: GameDayStateTransition) -> None:
        """Celebrate real kickoff and final lifecycle transitions."""
        if transition.from_status == "pregame" and transition.to_status == "in-progress":
            allowed, reason = self._authority_allows(transition=transition)
            if not allowed:
                logger.info(
                    "celebration: skipping kickoff transition - authority gate: %s",
                    reason,
                )
                return
            kickoff = PlayEvent(
                timestamp=transition.timestamp,
                play_type="kickoff",
                description="Game state entered in-progress",
                player=None,
                kicker=None,
                yards=None,
                scoring_team=None,
                wpa=None,
                game_id=transition.game_id,
                synthetic=transition.synthetic,
            )
            context = self._build_context(kickoff)
            if self._maybe_defer_for_viewer(
                "kickoff",
                context,
                kickoff,
                bypass_cooldown=False,
                transition=transition,
                target=transition.timestamp,
            ):
                return
            await self._run_sequence(
                "kickoff", context, play=kickoff, transition=transition,
            )
            return

        if transition.to_status != "final":
            return

        allowed, reason = self._authority_allows(transition=transition)
        if not allowed:
            logger.info(
                "celebration: skipping final transition — authority gate: %s",
                reason,
            )
            return

        state = self._safe_current_state()
        score_colts = state.score_colts if state else 0
        score_opp = state.score_opp if state else 0
        opponent = state.opponent if state else None

        won = score_colts > score_opp
        key = "end_of_game_win" if won else "end_of_game_loss"
        context = {
            "colts_score": score_colts,
            "opp_score": score_opp,
            "opponent": opponent or "opponent",
            "player": "",
            "kicker": "",
            "yards": "",
        }
        # Synthetic PlayEvent so the volume policy can apply apartment-
        # context modifiers (sleeping/DND/late-night/camera). End-of-game
        # has no WPA — the policy will fall through to per-event base.
        final_anchor = transition.timestamp
        synthetic = PlayEvent(
            timestamp=final_anchor,
            play_type="other",  # not used by policy
            description=f"end_of_game:{key}",
            player=None,
            kicker=None,
            yards=None,
            scoring_team="colts" if won else "opp",
            wpa=None,
            game_id=transition.game_id,
            synthetic=transition.synthetic,
        )
        if self._maybe_defer_for_viewer(
            key,
            context,
            synthetic,
            bypass_cooldown=False,
            transition=transition,
            target=final_anchor,
        ):
            return
        await self._run_sequence(key, context, play=synthetic, transition=transition)

    # ------------------------------------------------------------------ Core

    async def _run_sequence(
        self,
        key: str,
        context: dict,
        *,
        play: Optional[PlayEvent] = None,
        transition: Optional[GameDayStateTransition] = None,
        bypass_cooldown: bool = False,
        viewer_delayed: bool = False,
        prepared_tts_task: Optional[asyncio.Task] = None,
    ) -> None:
        """Broadcast WS flair, then run light steps + TTS in parallel.

        Cooldown stamp lands at sequence START so ordinary back-to-back plays
        inside the 8s window skip. Derived PAT/2PT follow-ups bypass that
        play-level cooldown without extending it.

        ``play`` feeds celebration_volume_policy: WPA for play events,
        synthetic placeholder for end-of-game transitions, None for any
        future caller that doesn't have one.
        """
        sequence = self.SEQUENCES.get(key)
        if sequence is None:
            logger.warning("celebration: unknown sequence key=%s", key)
            return

        allowed, reason = self._authority_allows(
            play=play, transition=transition, viewer_delayed=viewer_delayed,
        )
        if not allowed:
            logger.info(
                "celebration: skipping %s — authority changed: %s", key, reason,
            )
            return

        now = time.time()
        elapsed = now - self._last_celebration_at
        if not bypass_cooldown and elapsed < self.COOLDOWN_SECONDS:
            logger.info(
                "celebration: skipping %s — cooldown (%.1fs since last)",
                key, elapsed,
            )
            return

        # Conversion follow-ups are part of the score that opened the cooldown;
        # they neither wait on nor extend that global play-level window.
        if not bypass_cooldown:
            self._last_celebration_at = now
        ticket = object()
        # Only this game's silent final lights can share a spoken report.
        self._active_sequences[ticket] = (
            transition.game_id if key == "end_of_game_loss" and transition
            and not transition.synthetic and not sequence.tts_lines else None
        )
        self._sequence_active = True
        reserve = getattr(type(self._automation), "begin_scheduled_desk_celebration", None)
        release_desk = reserve(self._automation) if reserve is not None else None
        successful_lights: set[str] = set()
        try:
            self._log_timing("trigger", key, play)
            if (self.booth is not None and play and not play.synthetic
                    and play.timestamp_trusted and transition is None):
                try:
                    self.booth.release(play, context)
                except Exception:
                    logger.warning("Game Day commentary display unavailable")
            logger.info("celebration: firing %s sequence", key)

            # Volume policy runs before TTS dispatch so we can log a clean
            # "suppressed: <reason>" line and skip the speak() call if it
            # returns None. Lights still fire either way.
            target_volume = self._compute_target_volume(sequence, play)

            # 1. WS broadcast first so the frontend can flair before the bridge
            #    write storm starts. Failure is non-fatal.
            try:
                await self._ws.broadcast(
                    "gameday_celebration",
                    {"sequence_key": key, "started_at": now},
                )
            except Exception:
                logger.exception("celebration: ws broadcast failed for %s", key)

            # 2. Run lights + TTS in parallel. asyncio.gather catches per-task
            #    exceptions so a bridge hiccup doesn't kill the TTS line.
            results = await asyncio.gather(
                self._run_light_steps_serialized(
                    sequence.light_steps,
                    key,
                    play=play,
                    transition=transition,
                    viewer_delayed=viewer_delayed,
                ),
                self._run_tts(
                    sequence,
                    context,
                    target_volume,
                    key,
                    play=play,
                    transition=transition,
                    viewer_delayed=viewer_delayed,
                    prepared_tts_task=prepared_tts_task,
                ),
                return_exceptions=True,
            )
            if isinstance(results[0], set):
                successful_lights = results[0]
        finally:
            self._active_sequences.pop(ticket)
            self._sequence_active = bool(self._active_sequences)
            desk_epoch = release_desk() if release_desk is not None else None

        # Celebration writes bypass AutomationEngine by design so pulses may
        # exceed ordinary steady-state fixture ceilings. Once the transient
        # writer is finished, hand authority back to the normal compositor.
        # force_resend is required because direct Hue writes do not update the
        # engine's dedup cache.
        await self._reconcile_steady_state(key, successful_lights, desk_epoch=desk_epoch)

    async def _run_light_steps_serialized(
        self,
        steps: list[LightStep],
        sequence_key: str,
        *,
        play: Optional[PlayEvent] = None,
        transition: Optional[GameDayStateTransition] = None,
        viewer_delayed: bool = False,
    ) -> set[str]:
        """Run direct celebration Hue writes under the shared lighting boundary."""
        boundary = self._transition_boundary
        if boundary is None or getattr(boundary, "held_by_current_task", False):
            return await self._run_light_steps(
                steps, sequence_key, play=play, transition=transition,
                viewer_delayed=viewer_delayed,
            )
        async with boundary.serialized():
            return await self._run_light_steps(
                steps, sequence_key, play=play, transition=transition,
                viewer_delayed=viewer_delayed,
            )

    async def _reconcile_steady_state(
        self, sequence_key: str, successful_lights: set[str], *, desk_epoch=None,
    ) -> None:
        if not successful_lights and desk_epoch is None:
            return
        automation = self._automation
        # Never revoke ScreenSync here. A new Watching/Gaming frame may have
        # taken ownership after the celebration released the shared boundary;
        # the central compositor must observe and preserve that newer owner.
        # If no owner is active, the normal reapply below restores the current
        # mode and invalidates stale ScreenSync dedup state on acknowledged writes.
        reapply = getattr(automation, "reapply_current_mode", None)
        if not callable(reapply):
            return
        try:
            options = {"accent_epoch": desk_epoch} if desk_epoch is not None else {}
            await reapply(force_resend=bool(successful_lights), **options)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "celebration: steady-state reconcile failed for %s", sequence_key,
            )

    def _light_write_block_reason(self, light_id: str) -> Optional[str]:
        """Ask AutomationEngine whether a direct transient Hue write is safe."""
        checker = getattr(self._automation, "transient_light_write_block_reason", None)
        if not callable(checker):
            return None
        try:
            reason = checker(str(light_id))
        except Exception:
            logger.exception(
                "celebration: transient light ownership check failed light=%s",
                light_id,
            )
            return "ownership check failed"
        return str(reason) if reason else None

    async def _run_light_steps(
        self,
        steps: list[LightStep],
        sequence_key: str,
        *,
        play: Optional[PlayEvent] = None,
        transition: Optional[GameDayStateTransition] = None,
        viewer_delayed: bool = False,
    ) -> set[str]:
        """Walk an ordered list of LightSteps, sleeping cumulatively from
        the sequence start. Each step's `delay_ms` is anchored to t=0.

        Each successful set_light is mirrored into the EventLogger with
        `trigger=f"celebration:{sequence_key}"` so the write shows up in
        `light_adjustments` (queryable via `WHERE trigger LIKE 'celebration:%'`).
        Without this, every gameday celebration is invisible to
        get_state_history, the nightly journal, and DB analytics — the
        bridge writes go through hue.set_light directly, which doesn't
        sit behind EventLogger middleware.
        """
        if not steps:
            return set()
        successful_lights: set[str] = set()
        # Sort defensively; authored sequences should already be in order
        # but this protects against future hand-edits.
        steps_sorted = sorted(steps, key=lambda s: s.delay_ms)
        start = time.time()
        # Snapshot of the bridge's polled state, used as the before-vector
        # for log_light_adjustment. Falls back to {} if the hue service has
        # no _last_states attribute (e.g. a future stub or a test mock).
        last_states = getattr(self._hue, "_last_states", None)
        first_dispatch = True
        for step in steps_sorted:
            target = start + (step.delay_ms / 1000.0)
            wait = target - time.time()
            if wait > 0:
                try:
                    await asyncio.sleep(wait)
                except asyncio.CancelledError:
                    raise

            allowed, reason = self._authority_allows(
                play=play, transition=transition, viewer_delayed=viewer_delayed,
            )
            if not allowed:
                logger.info(
                    "celebration: aborting %s light steps — %s",
                    sequence_key, reason,
                )
                break

            ownership_block = self._light_write_block_reason(step.light_id)
            if ownership_block is not None:
                logger.info(
                    "celebration: skipping protected light=%s sequence=%s — %s",
                    step.light_id, sequence_key, ownership_block,
                )
                continue

            # Snapshot prev BEFORE the write so log_light_adjustment gets
            # accurate before/after pairs. We re-read on each step rather
            # than caching across the loop because earlier steps may have
            # already moved the bulb (sequences pulse the same light
            # multiple times).
            prev: dict = {}
            if isinstance(last_states, dict):
                prev = last_states.get(step.light_id) or {}

            if first_dispatch:
                self._log_timing("light_dispatch", sequence_key, play)
                first_dispatch = False
            try:
                succeeded = await self._hue.set_light(step.light_id, step.state)
            except Exception:
                logger.exception(
                    "celebration: set_light failed light=%s step_delay=%dms",
                    step.light_id, step.delay_ms,
                )
                # Skip the log call on failure — there's no confirmed
                # bridge write to mirror.
                continue
            if succeeded is not True:
                logger.warning(
                    "celebration: set_light not acknowledged light=%s step_delay=%dms",
                    step.light_id, step.delay_ms,
                )
                continue
            successful_lights.add(str(step.light_id))
            # Preserve existing per-step gates; fence older delayed Hue work
            # when this acknowledged transient step changes the lamp.
            authority = getattr(self._transition_boundary, "authority", None)
            if authority is not None:
                authority.invalidate([str(step.light_id)])

            # Emit the EventLogger row. Wrapped defensively even though
            # log_light_adjustment is fire-and-forget by contract; a
            # future bug must not break the celebration loop.
            if self._event_logger is not None:
                try:
                    mode_at_time = getattr(self._automation, "current_mode", None)
                    new = step.state
                    await self._event_logger.log_light_adjustment(
                        light_id=step.light_id,
                        light_name=prev.get("name"),
                        bri_before=prev.get("bri"), bri_after=new.get("bri"),
                        hue_before=prev.get("hue"), hue_after=new.get("hue"),
                        sat_before=prev.get("sat"), sat_after=new.get("sat"),
                        ct_before=prev.get("ct"), ct_after=new.get("ct"),
                        mode_at_time=mode_at_time,
                        trigger=f"celebration:{sequence_key}",
                    )
                except Exception:
                    logger.exception(
                        "celebration: event_logger.log_light_adjustment "
                        "failed light=%s sequence=%s",
                        step.light_id, sequence_key,
                    )
        return successful_lights

    async def _render_tts_text(
        self,
        sequence: CelebrationSequence,
        context: dict,
        sequence_key: str,
    ) -> str:
        """Select and render the exact line that will eventually be spoken."""
        if sequence_key == "kickoff" and context.get("opponent"):
            template = await self._pick_kickoff_template()
        elif sequence_key == "field_goal":
            template = self._pick_field_goal_template(context)
        elif sequence_key == "touchdown":
            template = self._pick_touchdown_template(context)
        elif sequence_key == "end_of_game_win":
            template = self._pick_eog_win_template(context)
        else:
            template = random.choice(sequence.tts_lines)
        try:
            return template.format_map(_SafeFormatDict(context))
        except Exception:
            logger.exception("celebration: tts template format failed")
            return template

    async def _run_tts(
        self,
        sequence: CelebrationSequence,
        context: dict,
        target_volume: Optional[int],
        sequence_key: str,
        *,
        play: Optional[PlayEvent] = None,
        transition: Optional[GameDayStateTransition] = None,
        viewer_delayed: bool = False,
        prepared_tts_task: Optional[asyncio.Task] = None,
    ) -> None:
        """Pick a random line from the sequence pool, substitute context
        variables, hand off to TTSService.speak (duck-and-resume on Sonos).

        Skipped when:
            • Pool is empty (loss is silent by spec).
            • ``target_volume`` is None — volume policy hard-suppressed
              (sleeping, DND, or losing blowout).

        Prepared and on-demand speech share the same template selection
        and substitution in `_render_tts_text`.
        """
        if not sequence.tts_lines or target_volume is None:
            return

        text: Optional[str] = None
        prepared_audio = None
        if prepared_tts_task is not None:
            try:
                text, prepared_audio = await prepared_tts_task
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception(
                    "celebration: prepared TTS result failed for %s; "
                    "generating on demand",
                    sequence_key,
                )

        immediate = self.booth is not None and context.get("visible_on_arrival")
        if immediate and context.get("booth_facts"):
            text = await self.booth.prepare_line(context)
        commentary = bool(self.booth and (
            context.get("booth_line") or (sequence_key == "kickoff" and context.get("booth_target"))
        ))
        final_report = None
        if (self.booth is not None and sequence_key == "end_of_game_win"
                and transition and not transition.synthetic):
            final_report = self.booth.final_line()
            final_frame = self.booth.visible_identity()
            text = final_report or text
        if commentary and (not (viewer_delayed or immediate) or not self.booth.can_call(context)):
            return
        if text is None:
            text = await self._render_tts_text(sequence, context, sequence_key)

        # Preparation may finish after viewer release. Re-read both lifecycle
        # authority and volume/DND policy at the actual Sonos handoff boundary.
        allowed, reason = self._authority_allows(
            play=play,
            transition=transition,
            viewer_delayed=viewer_delayed,
        )
        if not allowed:
            logger.info(
                "celebration: suppressing %s TTS — authority changed: %s",
                sequence_key,
                reason,
            )
            return
        fresh_volume = self._compute_target_volume(sequence, play)
        if fresh_volume is None:
            return
        target_volume = fresh_volume
        async def still_visible():
            current, _ = self._authority_allows(
                play=play, transition=transition, viewer_delayed=viewer_delayed,
            )
            if not current:
                return False
            limit = self._compute_target_volume(sequence, play)
            if limit is None or limit < target_volume:
                return False
            if final_report:
                return self.booth.visible_identity() == final_frame
            return self.booth.can_call(context)

        def mark_dispatch():
            self._log_timing("speech_dispatch", sequence_key, play)

        try:
            if final_report or (immediate and commentary):
                await self.booth.speak(
                    self._tts, "postgame" if final_report else sequence_key, text,
                    target_volume, still_visible, timeout=12 if final_report else 4,
                    on_dispatch=mark_dispatch,
                )
                return
            mark_dispatch()
            if commentary:
                await self._tts.speak(
                    text, volume=target_volume, prepared_audio=prepared_audio, admission=still_visible,
                )
            elif prepared_audio is not None:
                await self._tts.speak(
                    text,
                    volume=target_volume,
                    prepared_audio=prepared_audio,
                )
            else:
                await self._tts.speak(text, volume=target_volume)
        except Exception:
            logger.exception("celebration: tts.speak failed")

    async def speak_report(self, text, visible, *, final=False):
        """One report at an observed break, never a light sequence."""
        sequence = CelebrationSequence([], [], 0, base_volume=20)
        play = PlayEvent(datetime.now(timezone.utc), "other", "", None, None, None, None)
        game_id = self._gameday._current_game_id

        def allowed_volume():
            silent_final = final and set(self._active_sequences.values()) == {game_id}
            if (not visible() or (self._sequence_active and not silent_final) or not game_id
                    or not self._gameday.celebration_eligibility(game_id=game_id, allow_final=final)[0]):
                return None
            return self._compute_target_volume(sequence, play)

        volume = allowed_volume()
        if volume is None:
            return

        async def admit():
            limit = allowed_volume()
            return limit is not None and limit >= volume

        if self.booth is not None:
            await self.booth.speak(
                self._tts, "postgame" if final else "halftime", text, volume, admit,
            )
        else:
            await self._tts.speak(text, volume=volume, admission=admit)

    def _compute_target_volume(
        self, sequence: CelebrationSequence, play: Optional[PlayEvent],
    ) -> Optional[int]:
        """Gather apartment context, call the volume policy, log the
        decision. Returns the int volume (5-50) or None to suppress.

        Defensive against missing automation/camera deps — both are
        optional kwargs to the constructor for backwards-compat with
        existing tests, and the policy treats their absence as "no
        suppression, no apartment-context modifier"."""
        if play is None:
            # No PlayEvent context — return base volume directly. Used
            # by future callers that bypass the WPA path.
            return sequence.base_volume

        sleeping = False
        dnd = False
        house_state = None
        if self._automation is not None:
            try:
                sleeping = (getattr(self._automation, "current_mode", None) == "sleeping")
            except Exception:
                logger.debug("celebration volume: current_mode read failed", exc_info=True)
            try:
                house_state = getattr(self._automation, "house_state", None)
            except Exception:
                logger.debug("celebration volume: house_state read failed", exc_info=True)
            try:
                if hasattr(self._automation, "is_dnd_active"):
                    dnd = bool(self._automation.is_dnd_active())
            except Exception:
                logger.debug("celebration volume: is_dnd_active read failed", exc_info=True)

        camera_absent = False
        if house_state != "home" and self._camera is not None:
            try:
                if hasattr(self._camera, "is_present_within_seconds"):
                    camera_absent = not bool(self._camera.is_present_within_seconds(300))
            except Exception:
                logger.debug("celebration volume: camera presence read failed", exc_info=True)

        state = self._safe_current_state()
        target = compute_celebration_volume(
            play=play,
            game_state=state,
            base_volume=sequence.base_volume,
            sleeping_mode=sleeping,
            dnd_active=dnd,
            camera_absent=camera_absent,
            now=datetime.now(timezone.utc),
        )

        if target is None:
            reason = self._volume_suppression_reason(sleeping, dnd, state)
            logger.info("celebration TTS suppressed: %s", reason)
        else:
            logger.info(
                "celebration TTS volume=%d (base=%d wpa=%s sleeping=%s dnd=%s house_state=%s camera_absent=%s)",
                target, sequence.base_volume, play.wpa, sleeping, dnd, house_state, camera_absent,
            )
        return target

    @staticmethod
    def _volume_suppression_reason(
        sleeping: bool, dnd: bool, state: Optional[GameDayState],
    ) -> str:
        """Compose a human-readable reason string for the suppression
        log line so journalctl tells us why TTS was silent."""
        if sleeping:
            return "sleeping mode"
        if dnd:
            return "DND active"
        if state is not None:
            deficit = state.score_opp - state.score_colts
            if state.quarter >= 3 and deficit >= 21:
                return f"losing blowout (Q{state.quarter}, down {deficit})"
        return "unknown"

    def _pick_eog_win_template(self, context: dict) -> str:
        """Dispatch to `eog_tts_picker.pick_eog_win_tts` with the final
        score from context. Two pools: close (margin ≤ 7) and
        comfortable (margin > 7). Defensive coercion for str/int/None
        scores (synthetic test fires sometimes pass strings)."""
        from backend.services.eog_tts_picker import pick_eog_win_tts

        try:
            colts_score = int(context.get("colts_score") or 0)
            opp_score = int(context.get("opp_score") or 0)
        except (TypeError, ValueError):
            colts_score = 0
            opp_score = 0
        return pick_eog_win_tts(
            colts_score=colts_score, opp_score=opp_score,
        )

    def _pick_touchdown_template(self, context: dict) -> str:
        """Dispatch to `td_tts_picker.pick_td_tts` with the play-level
        WPA from `context['wpa']`. Three energy tiers: standard
        (|WPA|<0.10), big_play (0.10-0.20), game_changing (≥0.20).
        Synchronous (no I/O)."""
        from backend.services.td_tts_picker import pick_td_tts

        raw_wpa = context.get("wpa")
        wpa: Optional[float]
        try:
            wpa = float(raw_wpa) if raw_wpa is not None else None
        except (TypeError, ValueError):
            wpa = None
        raw_yards = context.get("yards")
        try:
            yards = int(raw_yards) if raw_yards not in (None, "") else None
        except (TypeError, ValueError):
            yards = None
        return pick_td_tts(wpa=wpa, yards=yards)

    def _pick_field_goal_template(self, context: dict) -> str:
        """Dispatch to `fg_tts_picker.pick_fg_tts` with the kick distance
        extracted from `context['yards']`. The latest scoreboard can
        include later plays, so it cannot establish first points."""
        from backend.services.fg_tts_picker import pick_fg_tts

        # context['yards'] may be int, str (from format_map), or "".
        # Coerce defensively.
        raw_yards = context.get("yards")
        yards: Optional[int]
        try:
            yards = int(raw_yards) if raw_yards not in (None, "") else None
        except (TypeError, ValueError):
            yards = None
        if yards is not None and yards > 0 and not context.get("kicker"):
            if yards >= BIG_KICK_THRESHOLD_YARDS:
                return "What a kick! Good from {yards} yards for the Colts!"
            return "Field goal from {yards} yards! Three points for the Colts!"
        return pick_fg_tts(yards=yards)

    async def _pick_kickoff_template(self) -> str:
        """Pick kickoff TTS from current-season team form when trustworthy.

        ``gameday_team_form`` is optional and may outlive the season that wrote
        it. Only accept it when its season tag and season record match the
        trusted current ``gameday_playoff_state`` and kickoff season; otherwise
        use the measured team pool.
        """
        from backend.api.routes.routines import load_setting
        from backend.services.kickoff_tts_picker import (
            TeamForm,
            pick_kickoff_tts,
        )
        from backend.services.playoff_state_refresh import nfl_season_year

        state = self._safe_current_state()
        if not state or state.kickoff_utc is None or not (state.opponent or "").strip():
            return random.choice(self.SEQUENCES["kickoff"].tts_lines)
        kickoff_at = state.kickoff_utc

        team_form: Optional[TeamForm] = None
        try:
            raw = await load_setting("gameday_team_form")
            season_state = await load_setting("gameday_playoff_state")
            if raw and isinstance(season_state, dict) and season_state.get("is_preseason") is False:
                last4 = raw.get("last4_record")
                streak = raw.get("win_streak")
                season = raw.get("season_record")
                trusted_record = season_state.get("record")
                form_season_year = raw.get("season_year")
                trusted_season_year = season_state.get("season_year")
                kickoff_season_year = nfl_season_year(kickoff_at)
                if (
                    isinstance(last4, list) and len(last4) == 2
                    and isinstance(streak, int)
                    and isinstance(season, list) and len(season) == 3
                    and isinstance(trusted_record, list) and len(trusted_record) == 3
                    and isinstance(form_season_year, int)
                    and isinstance(trusted_season_year, int)
                    and form_season_year == trusted_season_year == kickoff_season_year
                ):
                    last4_wins, last4_losses = (int(last4[0]), int(last4[1]))
                    season_record = tuple(int(value) for value in season)
                    trusted = tuple(int(value) for value in trusted_record)
                    games_played = sum(season_record)
                    internally_consistent = (
                        min(last4_wins, last4_losses, streak, *season_record) >= 0
                        and last4_wins <= season_record[0]
                        and last4_losses <= season_record[1]
                        and last4_wins + last4_losses <= min(4, games_played)
                        and streak <= season_record[0]
                    )
                    if season_record == trusted and internally_consistent:
                        team_form = TeamForm(
                            last4_record=(last4_wins, last4_losses),
                            win_streak=streak,
                            season_record=season_record,
                        )
        except Exception:
            # Missing, malformed, stale, or unreadable form must never block a
            # kickoff. The measured pool only needs the matchup.
            logger.debug(
                "celebration: team_form unavailable/untrusted, defaulting to None",
                exc_info=True,
            )

        return pick_kickoff_tts(kickoff_at=kickoff_at, team_form=team_form)

    # ------------------------------------------------------------------ Helpers

    def _build_context(self, evt: PlayEvent) -> dict:
        """Build the substitution context dict for a PlayEvent's TTS line.

        Pulls live score + opponent from gameday_service.current_state()
        when available — synthetic test events may carry no opponent at
        all, and the {opponent}/{colts_score}/{opp_score} placeholders
        still need *something* to format against.
        """
        state = self._safe_current_state()
        # Preserve a missing matchup through the viewer delay so kickoff
        # uses a team-only line even if a later poll fills in the opponent.
        opponent = state.opponent if state else None
        if evt.play_type == "kickoff":
            opponent = (opponent or "").strip()
        else:
            opponent = opponent or "opponent"
        score_colts = state.score_colts if state else 0
        score_opp = state.score_opp if state else 0

        return {
            # "Indy" fallback (not "Colts") avoids double-Colts redundancy
            # in templates that already say "Touchdown Colts!" or
            # "...for the Colts!" — curator-flagged 2026-05-07. Real
            # plays carry the actual player name; the fallback only
            # affects synthetic test fires.
            "player": evt.player or "Indy",
            "kicker": (evt.kicker or "").strip(),
            "yards": evt.yards if evt.yards is not None else "",
            "opponent": opponent,
            "colts_score": score_colts,
            "opp_score": score_opp,
            "wpa": evt.wpa,
        }

    def _authority_allows(
        self,
        *,
        play: Optional[PlayEvent] = None,
        transition: Optional[GameDayStateTransition] = None,
        viewer_delayed: bool = False,
    ) -> tuple[bool, str]:
        """Recheck Game Day authority immediately before side effects."""
        # A final transition also carries a synthetic PlayEvent for TTS
        # context. Prefer the transition's authority when both are present so
        # a real final sequence cannot bypass the final/manual-exit gate via
        # that unscoped context object.
        if transition is not None:
            if transition.synthetic:
                return True, "synthetic transition"
            if transition.game_id is None:
                return False, "unscoped provider transition"
            game_id = transition.game_id
            allow_final = transition.to_status == "final"
        elif play is not None:
            if play.synthetic:
                return True, "synthetic play"
            if play.game_id is None:
                return False, "unscoped provider play"
            game_id = play.game_id
            allow_final = False
        else:
            # Internal/direct callers without provider authority retain the
            # existing behavior. Production provider callbacks are scoped.
            return True, "internal unscoped sequence"

        checker = getattr(self._gameday, "celebration_eligibility", None)
        if not callable(checker):
            return False, "Game Day authority checker unavailable"
        try:
            kwargs = {"game_id": game_id, "allow_final": allow_final}
            if viewer_delayed and not allow_final:
                kwargs["allow_viewer_delayed_play"] = True
            result = checker(**kwargs)
        except Exception:
            logger.exception("celebration: authority check failed")
            return False, "Game Day authority check failed"
        if (
            isinstance(result, tuple)
            and len(result) == 2
            and isinstance(result[0], bool)
        ):
            return result
        return False, "invalid Game Day authority response"

    def _safe_current_state(self) -> Optional[GameDayState]:
        try:
            return self._gameday.current_state()
        except Exception:
            logger.exception("celebration: current_state() raised")
            return None


class _SafeFormatDict(dict):
    """dict subclass that returns the placeholder name on a missing key
    instead of raising KeyError. Used so a TTS template like
    `"{player} touchdown!"` doesn't blow up when ESPN didn't supply a
    player name (we still substitute "Colts" via _build_context, but this
    is a defense in depth)."""

    def __missing__(self, key: str) -> str:
        return ""
