"""
Field-goal TTS line picker — pure function, no I/O.

The play supplies distance, but the live scoreboard can already include
later scores. All lines work whether the kick opens the scoring or adds
to a lead. A missing distance gets a complete team-only call.

Mirrors `kickoff_tts_picker.py` and `celebration_volume_policy.py`'s
shape: pure module, no service deps, easy to unit-test. Caller
(CelebrationOrchestrator's `_run_tts` for the field_goal branch)
extracts yards + kicker from the PlayEvent context and calls.
"""
from __future__ import annotations

import logging
import random
from typing import Optional

logger = logging.getLogger("home_hub.fg_tts")

# 50+ yard kicks get the "big kick" energy pool. Three thresholds were
# considered (40 / 45 / 50); 50 is the cleanest line — sub-50 is a
# routine pro kick, 50+ historically signaled "big leg" territory.
BIG_KICK_THRESHOLD_YARDS = 50

FG_FALLBACK_LINES = [
    "Three points for the Colts!",
    "Field goal, Indianapolis!",
    "It's good! Three for Indy!",
]

_POOLS: dict[str, list[str]] = {
    "unknown": FG_FALLBACK_LINES,
    "standard": [
        "Field goal is good! {kicker} from {yards}!",
        "{kicker} drills it from {yards} yards out!",
        "Three points Colts — {kicker} from {yards}!",
        "Good! {kicker} nails the {yards}-yarder!",
        "Right through the uprights! {kicker} from {yards}.",
        "Three points, baby. {kicker} from {yards}.",
        "And it's good! {kicker} puts it through from {yards}.",
    ],
    "big_kick": [
        "{kicker} from {yards}! What a leg!",
        "Are you kidding me? {kicker} crushes it from {yards}!",
        "{kicker} from {yards} — that's a bomb of a field goal!",
        "Three points and a big leg — {kicker} from {yards}!",
        "{kicker} from {yards}. Get the man a Gatorade.",
        "Long-range artillery from {kicker} — {yards} yards, all good.",
    ],
}


def _pool_key_for_distance(yards: Optional[int]) -> str:
    """Keep distance claims out of calls for kicks with no usable yardage."""
    if yards is None or yards <= 0:
        return "unknown"
    if yards >= BIG_KICK_THRESHOLD_YARDS:
        return "big_kick"
    return "standard"


def pick_fg_tts(
    *,
    yards: Optional[int] = None,
    rng: Optional[random.Random] = None,
) -> str:
    """Pick a field-goal TTS line based on kick distance.

    Args:
        yards: parsed kick distance, or `None` if unavailable.
        rng: optional `random.Random` instance for deterministic tests.
            Production callers pass `None` to use the module-level RNG.

    Returns:
        A team-only line or a template with `{kicker}` and `{yards}`
        for the caller to substitute.
    """
    pool_key = _pool_key_for_distance(yards)
    pool = _POOLS[pool_key]
    rng = rng or random
    chosen = rng.choice(pool)
    logger.debug(
        "fg_tts: yards=%s pool=%s line=%r", yards, pool_key, chosen,
    )
    return chosen
