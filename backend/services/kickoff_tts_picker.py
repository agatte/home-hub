"""
Kickoff TTS line picker — pure function, no I/O.

Picks the kickoff TTS opener based on game-day context. Two dimensions:

1. **Day-of-week game slot** — Sunday afternoon / Sunday Night / Monday
   Night / Thursday Night / Saturday primetime each get a distinct line
   pool. Derived from kickoff timestamp in Indianapolis local time.
2. **Team form** — strong form adds energy to the call. Neither the
   standings nor the kickoff event identifies the starting quarterback,
   so every variant sticks to the matchup.

Mirrors the `celebration_volume_policy.py` pattern: pure module, no
service deps, easy to unit-test. Caller (CelebrationOrchestrator's
`_run_tts` for the kickoff branch) gathers context and passes it in.
"""
from __future__ import annotations

import logging
import random
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover — defensive only
    ZoneInfo = None  # type: ignore[misc,assignment]

logger = logging.getLogger("home_hub.kickoff_tts")

_INDY_TZ = ZoneInfo("America/Indiana/Indianapolis") if ZoneInfo else None

# Use the same Indianapolis cutoff for every night call. Holiday games
# can kick off in the afternoon even on a Monday or Thursday.
_NIGHT_HOUR = 19


class GameSlot(Enum):
    """Day-of-week game slot derived from kickoff timestamp."""
    SUNDAY_AFTERNOON = "sunday_afternoon"   # day-neutral default
    SUNDAY_NIGHT = "sunday_night"           # >= 19:00 ET on Sunday (SNF)
    MONDAY_NIGHT = "monday_night"
    THURSDAY_NIGHT = "thursday_night"
    SATURDAY_PRIMETIME = "saturday_primetime"  # any Saturday kickoff


@dataclass(frozen=True)
class TeamForm:
    """Season-scoped team performance used only to set the tone."""
    last4_record: tuple[int, int]   # (wins, losses) over last 4 games
    win_streak: int                 # current streak length (0 = no streak)
    season_record: tuple[int, int, int]  # (wins, losses, ties) season-to-date


def _is_strong_form(form: TeamForm) -> bool:
    """Use the higher-energy pool if any of these conditions hold:
      • last 4 games went 3-1 or better
      • current win streak is 2+
      • season record is above .500 with at least 4 games played
    """
    last4_wins, _last4_losses = form.last4_record
    if last4_wins >= 3:
        return True
    if form.win_streak >= 2:
        return True
    season_wins, season_losses, _season_ties = form.season_record
    games_played = season_wins + season_losses
    if season_wins > season_losses and games_played >= 4:
        return True
    return False


def _slot_from_timestamp(ts: datetime) -> GameSlot:
    """Pure mapping from kickoff timestamp to GameSlot. Caller passes a
    timezone-aware datetime; we convert to Indianapolis local time (which
    tracks ET throughout the NFL season) for the slot decision."""
    if _INDY_TZ is None:
        # Defensive — extremely unlikely on a 3.9+ runtime.
        return GameSlot.SUNDAY_AFTERNOON
    local = ts.astimezone(_INDY_TZ)
    weekday = local.weekday()  # Mon=0 .. Sun=6
    if weekday == 5:  # Saturday lines work all day.
        return GameSlot.SATURDAY_PRIMETIME
    if local.hour < _NIGHT_HOUR:
        return GameSlot.SUNDAY_AFTERNOON
    if weekday == 6:
        return GameSlot.SUNDAY_NIGHT
    if weekday == 0:  # Monday
        return GameSlot.MONDAY_NIGHT
    if weekday == 3:  # Thursday
        return GameSlot.THURSDAY_NIGHT
    return GameSlot.SUNDAY_AFTERNOON


# The default slot also covers unusual weekday games, so its lines omit the day.
_POOLS: dict[GameSlot, dict[str, list[str]]] = {
    GameSlot.SUNDAY_AFTERNOON: {
        "hype": [
            "Here we go, Colts! Time to take on the {opponent}!",
            "It's kickoff! Let's go, Colts! Beat the {opponent}!",
            "Colts and the {opponent}. Let's get loud, Indy!",
        ],
        "measured": [
            "Colts kickoff against the {opponent}.",
            "We're underway. The Colts take on the {opponent}.",
            "Game time for the Colts and the {opponent}.",
        ],
    },
    GameSlot.SUNDAY_NIGHT: {
        "hype": [
            "Sunday Night Football! Let's go, Colts! Beat the {opponent}!",
            "Colts and the {opponent} under the Sunday Night lights. Let's go!",
            "It's Sunday Night! Make some noise for the Colts against the {opponent}!",
        ],
        "measured": [
            "Sunday Night Football. The Colts take on the {opponent}.",
            "Sunday Night kickoff for the Colts and the {opponent}.",
            "We're underway in primetime. Colts against the {opponent}.",
        ],
    },
    GameSlot.MONDAY_NIGHT: {
        "hype": [
            "Monday Night Football! Here we go, Colts! Beat the {opponent}!",
            "Colts and the {opponent} on Monday Night. Let's hear it, Indy!",
            "Monday Night kickoff! Let's go, Colts! Take it to the {opponent}!",
        ],
        "measured": [
            "Monday Night Football. The Colts face the {opponent}.",
            "Monday Night kickoff for the Colts and the {opponent}.",
            "It's Monday Night. The Colts and the {opponent} are underway.",
        ],
    },
    GameSlot.THURSDAY_NIGHT: {
        "hype": [
            "Thursday Night Football! Let's go, Colts! Beat the {opponent}!",
            "It's Thursday Night! Fire up the Colts against the {opponent}!",
            "Colts and the {opponent} on Thursday Night. Let's get loud!",
        ],
        "measured": [
            "Thursday Night Football. The Colts take on the {opponent}.",
            "Thursday Night kickoff for the Colts and the {opponent}.",
            "We're underway on Thursday Night. Colts against the {opponent}.",
        ],
    },
    GameSlot.SATURDAY_PRIMETIME: {
        "hype": [
            "Saturday football! Let's go, Colts! Beat the {opponent}!",
            "Colts and the {opponent} on Saturday. Let's hear it, Indy!",
            "Saturday kickoff! Here we go, Colts! Take it to the {opponent}!",
        ],
        "measured": [
            "Saturday football. The Colts face the {opponent}.",
            "Saturday kickoff for the Colts and the {opponent}.",
            "We're underway this Saturday. Colts against the {opponent}.",
        ],
    },
}


def pick_kickoff_tts(
    *,
    kickoff_at: datetime,
    team_form: Optional[TeamForm] = None,
    rng: Optional[random.Random] = None,
) -> str:
    """Pick a kickoff TTS line based on day-of-week + team form.

    Args:
        kickoff_at: timezone-aware datetime of kickoff. Will be converted
            to Indianapolis local time for slot decision.
        team_form: trusted season form, or `None` for the measured pool.
        rng: optional `random.Random` instance for deterministic tests.
            Production callers pass `None` to use the module-level RNG.

    Returns:
        TTS template string with `{opponent}` placeholder still in
        place — caller is responsible for `format_map` substitution.
    """
    slot = _slot_from_timestamp(kickoff_at)
    variant = "hype" if team_form is not None and _is_strong_form(team_form) else "measured"
    pool = _POOLS[slot][variant]
    rng = rng or random
    chosen = rng.choice(pool)
    logger.debug(
        "kickoff_tts: slot=%s variant=%s line=%r",
        slot.value, variant, chosen,
    )
    return chosen
