"""
Game Day service — owns ESPN polling + Colts game state + automation hooks.

Polls ESPN's public site.api endpoint (no auth, no key) for the Colts'
schedule and live play-by-play. Auto-flips automation mode to `gameday`
30 min before kickoff and auto-clears 30 min after the final whistle
(unless the user manually overrode mid-game). Fires registered callbacks
on each new scoring play and on game state transitions; Slice B's
CelebrationOrchestrator subscribes here when it lands.

Spec: docs/GAMEDAY_SPEC.md §3.2, §4.1.
"""
from __future__ import annotations

import asyncio
import logging
from contextvars import ContextVar
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Literal, Optional

import httpx

from backend.config import settings
from backend.services.automation_constants import GAMEDAY_SYNTHETIC_PREGAME_SOURCE

logger = logging.getLogger("home_hub.gameday")

ESPN_BASE = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"
SCHEDULE_URL = f"{ESPN_BASE}/teams/11/schedule"
SUMMARY_URL = f"{ESPN_BASE}/summary"
SCOREBOARD_URL = f"{ESPN_BASE}/scoreboard"

COLTS_TEAM_ID = "11"

SCHEDULE_CACHE_TTL = 900       # 15 min — spec §4.1 polling cadence
POLL_INTERVAL_LIVE = 10        # 10s during in-progress
POLL_INTERVAL_IDLE = 60        # 60s during pregame/final/no-game
SCHEDULE_RETRY_BACKOFFS = (60, 120, 300)
SUMMARY_RETRY_BACKOFFS = (10, 20, 30)
PRE_KICKOFF_FLIP_MINUTES = 30
PRE_GAME_AMBIENT_FLIP_MINUTES = 60  # T-60 silent visual build (GAMEDAY_SPEC §10.1)
POST_GAME_CLEAR_MINUTES = 30

GAMEDAY_AUTO_SOURCE = "gameday:auto"
PREGAMEDAY_AUTO_SOURCE = "gameday:auto:pregame"

# WPA momentum lane (Plan §Phase 2): threshold for surfacing a non-scoring
# "big play" as a momentum PlayEvent. Matches `celebration_volume_policy._WPA_BIG`
# so the system is internally consistent: a play that triggers a momentum
# celebration is the same magnitude as a play that bumps celebration TTS
# volume by +10. Sourced from Settings (config.py) for consistency with the
# other Game Day thresholds; override via the MOMENTUM_WPA_THRESHOLD env var.
MOMENTUM_WPA_THRESHOLD = settings.MOMENTUM_WPA_THRESHOLD
SEMANTIC_EVENT_MIN_WIN_PROBABILITY = settings.SEMANTIC_EVENT_MIN_WIN_PROBABILITY
SEMANTIC_EVENT_MAX_WIN_PROBABILITY = settings.SEMANTIC_EVENT_MAX_WIN_PROBABILITY

HTTP_TIMEOUT = 10.0

# ESPN's status names for `header.competitions[0].status.type.name`.
STATUS_SCHEDULED = "STATUS_SCHEDULED"
STATUS_IN_PROGRESS = "STATUS_IN_PROGRESS"
STATUS_FINAL = "STATUS_FINAL"
STATUS_HALFTIME = "STATUS_HALFTIME"

_LIVE_BREAK_STATUS_NAMES = {
    STATUS_HALFTIME,
    "STATUS_END_PERIOD",
    "STATUS_END_QUARTER",
}


def _provider_phase(status_type: dict[str, Any]) -> Optional[str]:
    """Normalize ESPN status metadata into HomeHub's coarse game phases."""
    name = str(status_type.get("name") or "").upper()
    state = str(status_type.get("state") or "").lower()
    completed = status_type.get("completed")

    if completed is True or state == "post" or name.startswith("STATUS_FINAL"):
        return "final"
    if state == "in" or name == STATUS_IN_PROGRESS or name in _LIVE_BREAK_STATUS_NAMES:
        return "in-progress"
    if state == "pre" or name == STATUS_SCHEDULED:
        return "pregame"
    return None


def _overall_record(competitor: dict) -> Optional[str]:
    """Accept a labelled overall record only, never home/away splits or free text."""
    records = competitor.get("records") or competitor.get("record")
    if not isinstance(records, list):
        return None
    values = set()
    for row in records:
        if not isinstance(row, dict):
            continue
        kind = str(row.get("type") or row.get("name") or "").lower()
        if kind not in {"total", "overall"}:
            continue
        value = row.get("summary") or row.get("displayValue")
        if isinstance(value, str) and re.fullmatch(r"[0-9]{1,2}(?:-[0-9]{1,2}){1,2}", value):
            values.add(value)
    return values.pop() if len(values) == 1 else None


# Play text regexes. ESPN serves two formats depending on which array we're
# walking:
#   • `scoringPlays[]` (canonical) uses full names:
#       "Daniel Jones 1 Yd Rush (Spencer Shrader Kick)"
#       "Michael Pittman Jr. 27 Yd pass from Daniel Jones (Spencer Shrader Kick)"
#       "Spencer Shrader 24 Yd Field Goal"
#   • `drives.previous[].plays[]` uses initials:
#       "D.Jones left end for 20 yards, TOUCHDOWN."
#       "S.Shrader 24 yard field goal is GOOD, ..."
# We try canonical patterns first, then fall back to abbreviated. Verified
# against tests/fixtures/espn_colts_2025_summary.json (spec §7).
_TD_PASS_RE = re.compile(r"^(.+?)\s+(\d+)\s+Yd\s+pass\s+from\s+", re.IGNORECASE)
_TD_RUSH_RE = re.compile(r"^(.+?)\s+(\d+)\s+Yd\s+(?:Rush|Run)\b", re.IGNORECASE)
_TD_ABBREV_RE = re.compile(r"^([A-Z]\.[A-Za-z'\-]+)")
_FG_FULL_RE = re.compile(r"^(.+?)\s+(\d+)\s+Yd\s+Field\s+Goal", re.IGNORECASE)
_FG_ABBREV_RE = re.compile(
    r"^([A-Z]\.[A-Za-z'\-]+)\s+(\d+)\s+yard field goal", re.IGNORECASE
)
_PAT_GOOD_RE = re.compile(r"\([^()]*\bKick\)\s*$", re.IGNORECASE)
_CONVERSION_FAILURE_MARKERS = ("FAILED", "FAILS", "NO GOOD", "BLOCKED")


def _conversion_play_type(raw: dict[str, Any]) -> Optional[PlayType]:
    """Return a successful conversion embedded in an ESPN scoring row."""
    text = str(raw.get("text") or "")
    upper = text.upper()
    if any(marker in upper for marker in _CONVERSION_FAILURE_MARKERS):
        return None
    if ("TWO-POINT" in upper or "TWO POINT" in upper) and "CONVERSION" in upper:
        return "two_point_conv"
    if (
        "EXTRA POINT IS GOOD" in upper
        or "PAT IS GOOD" in upper
        or "PAT GOOD" in upper
        or _PAT_GOOD_RE.search(text)
    ):
        return "extra_point_good"
    return None


PlayType = Literal[
    "touchdown",
    "field_goal",
    "kickoff",
    # Slice C+ score-type coverage (2026-05-15): rare-but-real scoring events
    # that the original 4-event slice elided. Each maps to its own
    # CelebrationSequence in celebration_orchestrator.SEQUENCES.
    "safety",
    "extra_point_good",
    "two_point_conv",
    "defensive_td",  # Pick-six / fumble-return TD.
    "return_td",  # Punt/kick/blocked-kick return TD.
    # Game-sensitive semantic lane — meaningful Colts-favoring football
    # events that should register below the generic 15% WPA threshold.
    "fourth_down_stop",
    "blocked_punt",
    "blocked_field_goal",
    "interception",
    "fumble_recovery",
    # WPA momentum lane — emitted only for Colts-positive non-scoring plays
    # with WPA >= 0.15. Negative Colts WPA is never celebratory.
    "momentum",
    "other",
]


@dataclass
class PlayEvent:
    """A single scoring play (or kickoff) emitted to subscribers.

    ``wpa`` is the Colts-perspective Win Probability Added for this
    play, sampled from ESPN's ``summary.winprobability`` array. Present
    for scoring plays once ESPN's WP model has caught up (typically
    within 30-60s of the play); ``None`` when the WP model hasn't yet
    indexed this play OR for synthetic test events. Sign convention:
    positive = Colts WP went up (good for Colts), negative = down.
    Used by celebration_volume_policy to scale TTS volume by the size
    of the swing.
    """
    timestamp: datetime
    play_type: PlayType
    description: str
    player: Optional[str]
    kicker: Optional[str]
    yards: Optional[int]
    scoring_team: Optional[Literal["colts", "opp"]]
    wpa: Optional[float] = None
    event_id: Optional[str] = None
    game_id: Optional[str] = None
    synthetic: bool = False
    # False only when ESPN omitted/invalidated the play wallclock and this
    # object had to use observation time. Such timestamps are never safe for
    # viewer synchronization or physical celebration release.
    timestamp_trusted: bool = True
    # Presentation-only anchor for a provider poll that contains multiple
    # newly discovered plays. Effects may wait for this later snapshot time so
    # they cannot outrun the score/clock frame that represents the batch.
    viewer_anchor: Optional[datetime] = None


@dataclass
class CurrentDrive:
    """Truthful provider-owned aggregates for the drive in progress."""
    team: Optional[Literal["colts", "opp"]]
    plays: Optional[int]
    yards: Optional[int]
    elapsed: Optional[str]


@dataclass
class GameDayState:
    """Snapshot of current Colts game state. Returned by current_state() and
    broadcast as `gameday_state` on each poll cycle."""
    status: Literal["pregame", "in-progress", "final", "no-game"]
    opponent: Optional[str]
    kickoff_utc: Optional[datetime]
    score_colts: int
    score_opp: int
    quarter: int
    clock: str
    possession: Optional[Literal["colts", "opp"]]
    last_play: Optional[PlayEvent]
    current_drive: Optional[CurrentDrive] = None
    halftime: bool = False
    score_verified: bool = True
    colts_record: Optional[str] = None
    opponent_record: Optional[str] = None


_SYNTHETIC_STATE_OVERRIDE: ContextVar[Optional[GameDayState]] = ContextVar(
    "gameday_synthetic_state_override", default=None,
)


def _play_event_payload(play: PlayEvent) -> dict[str, Any]:
    """Return the stable public WebSocket shape with JSON-safe timestamps."""
    payload = asdict(play)
    # Event/game identity is internal actuation authority, not presentation data.
    # Keep the existing WebSocket contract stable instead of leaking lifecycle
    # tokens to the dashboard or future clients.
    payload.pop("event_id", None)
    payload.pop("game_id", None)
    payload.pop("synthetic", None)
    payload.pop("timestamp_trusted", None)
    payload.pop("viewer_anchor", None)
    payload["timestamp"] = play.timestamp.isoformat()
    return payload


def gameday_state_payload(state: GameDayState) -> dict[str, Any]:
    """Return the public WebSocket shape with JSON-safe datetimes."""
    payload = asdict(state)
    payload.pop("colts_record")
    payload.pop("opponent_record")
    if not state.halftime:
        payload.pop("halftime")
    if state.score_verified:
        payload.pop("score_verified")
    payload["kickoff_utc"] = (
        state.kickoff_utc.isoformat() if state.kickoff_utc is not None else None
    )
    if state.last_play is not None:
        payload["last_play"] = _play_event_payload(state.last_play)
    return payload

@dataclass
class GameDayStateTransition:
    """Status transition event (e.g. pregame → in-progress)."""
    from_status: str
    to_status: str
    timestamp: datetime
    game_id: Optional[str] = None
    synthetic: bool = False


@dataclass
class ProviderLaneHealth:
    """Failure and retry state for one ESPN request lane."""
    status: Literal["unknown", "healthy", "unhealthy", "idle"] = "unknown"
    last_success: Optional[datetime] = None
    last_failure: Optional[datetime] = None
    consecutive_failures: int = 0
    last_error: Optional[str] = None
    next_eligible_retry: float = 0.0


PlayCallback = Callable[[PlayEvent], Awaitable[None]]
TransitionCallback = Callable[[GameDayStateTransition], Awaitable[None]]


class GameDayService:
    """Owns ESPN polling and Colts game state. Other modules subscribe via
    register_on_play_event / register_on_state_transition; they do NOT poll
    ESPN themselves.
    """

    def __init__(self, automation_engine: Any, ws_manager: Any) -> None:
        self._automation = automation_engine
        self._ws_manager = ws_manager

        self._connected = False
        self._closed = False

        # Schedule cache — list of normalized game dicts.
        self._schedule_cache: list[dict[str, Any]] = []
        self._schedule_cache_time: float = 0.0
        self._schedule_provider = ProviderLaneHealth()
        self._summary_provider = ProviderLaneHealth(status="idle")

        # Current game tracking.
        self._current_state: Optional[GameDayState] = None
        self._current_game_id: Optional[str] = None
        self._known_play_ids: set[str] = set()
        self._history_hydration_pending_game_id: Optional[str] = None
        self._finalized_game_ids: set[str] = set()
        self._post_game_clear_task: Optional[asyncio.Task] = None
        self._synthetic_pregame_generation = 0

        # Subscribers.
        self._play_callbacks: list[PlayCallback] = []
        self._transition_callbacks: list[TransitionCallback] = []
        # Optional presentation-only viewer clock. Canonical provider state
        # never waits on this service; it only receives copies after publish.
        self._viewer_sync: Any = None

        # Synthetic time injection for tests (GAMEDAY_SPEC §10.6). When set,
        # _now_utc() returns this instead of the real wall clock — lets tests
        # exercise the T-60 → T-30 → T+30 lifecycle without sleeping or
        # waiting for a real kickoff window. Always None in production.
        self._now_override: Optional[datetime] = None

    def _now_utc(self) -> datetime:
        """Real wall clock, or the test override when set."""
        return self._now_override or datetime.now(timezone.utc)

    def _schedule_query_params(self) -> dict[str, int]:
        """Return the current NFL regular-season schedule query."""
        now = self._now_utc()
        season_year = now.year - 1 if now.month in (1, 2) else now.year
        return {"season": season_year, "seasontype": 2}

    # ------------------------------------------------------------------ Lifecycle

    @property
    def connected(self) -> bool:
        """True after Game Day has completed its non-blocking startup."""
        return self._connected

    def provider_health(self) -> dict[str, Any]:
        """Structured, read-only ESPN health snapshot for diagnostics."""
        schedule = self._provider_lane_snapshot(self._schedule_provider)
        summary = self._provider_lane_snapshot(self._summary_provider)
        live_required = self._in_live_window()
        schedule_required = (
            bool(self._schedule_cache) or self._schedule_provider.last_success is not None
        )
        degraded = (
            schedule_required and schedule["status"] == "unhealthy"
        ) or (
            live_required and summary["status"] == "unhealthy"
        )
        return {
            "status": "unhealthy" if degraded else "healthy",
            "degraded": degraded,
            "schedule_required": schedule_required,
            "live_summary_required": live_required,
            "schedule": schedule,
            "live_summary": summary,
        }

    async def connect(self) -> None:
        """Warm the schedule cache. Tolerates failure — service still starts
        and the polling loop will retry on its own cadence."""
        try:
            await self._refresh_schedule()
            self._prepare_startup_event_authority()
            self._connected = True
            logger.info(
                "GameDayService connected — %d games cached",
                len(self._schedule_cache),
            )
        except Exception:
            # Mark connected anyway so the rest of the app boots; the poll
            # loop will keep retrying. Match weather_service's resilience.
            self._connected = True

    async def close(self) -> None:
        """Cancel any pending tasks. Called from main.py shutdown."""
        self._closed = True
        if self._post_game_clear_task and not self._post_game_clear_task.done():
            self._post_game_clear_task.cancel()

    # ------------------------------------------------------------------ Public API

    def current_state(self) -> Optional[GameDayState]:
        """Return the task-local synthetic snapshot, else the live game state."""
        synthetic = _SYNTHETIC_STATE_OVERRIDE.get()
        return synthetic if synthetic is not None else self._current_state

    def register_on_play_event(self, cb: PlayCallback) -> None:
        """Subscribe to scoring plays. Slice B's CelebrationOrchestrator
        attaches here."""
        self._play_callbacks.append(cb)

    def register_on_state_transition(self, cb: TransitionCallback) -> None:
        """Subscribe to status transitions (pregame→in-progress→final)."""
        self._transition_callbacks.append(cb)

    def set_viewer_sync(self, viewer_sync: Any) -> None:
        """Late-bind presentation-only viewer synchronization."""
        self._viewer_sync = viewer_sync
        state = self._current_state
        if state is not None:
            anchor = self._viewer_state_anchor(state)
            if anchor is not None:
                viewer_sync.queue_state(
                    gameday_state_payload(state),
                    anchor,
                    apply_program_time_offset=state.status == "in-progress",
                )

    def _viewer_state_anchor(
        self,
        state: GameDayState,
        *,
        previous_state: Optional[GameDayState] = None,
        scoring_events: tuple[PlayEvent, ...] = (),
    ) -> Optional[datetime]:
        """Return only a trustworthy provider-time presentation anchor.

        Normal in-progress frames follow the latest trusted provider play.
        Score-changing frames are stricter: newly extracted, independently
        timed score events must account for the complete score delta. This
        keeps canonical provider truth real-time while preventing the viewer
        timeline from borrowing an older unrelated play timestamp or a TD
        wallclock for a later embedded PAT/2PT mutation.
        """
        if state.status != "in-progress":
            return self._now_utc()

        if previous_state is not None and previous_state.status == "in-progress":
            deltas = {
                "colts": state.score_colts - previous_state.score_colts,
                "opp": state.score_opp - previous_state.score_opp,
            }
            if any(delta < 0 for delta in deltas.values()):
                return None
            if any(deltas.values()):
                points_by_type = {
                    "touchdown": 6,
                    "defensive_td": 6,
                    "return_td": 6,
                    "field_goal": 3,
                    "safety": 2,
                    "extra_point_good": 1,
                    "two_point_conv": 2,
                }
                accounted = {"colts": 0, "opp": 0}
                trusted_scores: list[PlayEvent] = []
                for event in scoring_events:
                    points = points_by_type.get(event.play_type)
                    if (
                        points is None
                        or event.scoring_team not in accounted
                        or not event.timestamp_trusted
                    ):
                        continue
                    accounted[event.scoring_team] += points
                    trusted_scores.append(event)

                if accounted != deltas or not trusted_scores:
                    return None
                return max(event.timestamp for event in trusted_scores)

        play = state.last_play
        if play is None or not play.timestamp_trusted:
            return None
        return play.timestamp

    @staticmethod
    def _viewer_frame_timing(
        previous_state: Optional[GameDayState],
        new_state: GameDayState,
        candidate_anchor: Optional[datetime],
        observed_at: datetime,
    ) -> tuple[Optional[datetime], bool]:
        """Resolve one viewer frame's anchor and clock-domain semantics.

        Ordinary in-progress frames use trustworthy ESPN play time and receive
        the Hulu program-time translation. Quarter changes and halftime need special
        handling: ESPN can advance the status period before a newer drive play
        exists, so reusing the previous play timestamp would be rejected by the
        monotonic viewer buffer and leave the displayed quarter stale.

        For a score-neutral transition with no genuinely newer trusted play,
        use the first provider observation time instead. Observation time is
        already in the same epoch domain used by Hulu MPRIS, so it must not
        receive the provider-play +29s translation. Score changes remain
        stronger authority: if their candidate anchor is intentionally absent,
        this helper never manufactures one.
        """
        apply_program_time_offset = new_state.status == "in-progress"
        if (
            previous_state is None
            or previous_state.status != "in-progress"
            or new_state.status != "in-progress"
            or (new_state.quarter == previous_state.quarter
                and not (new_state.halftime and not previous_state.halftime))
        ):
            return candidate_anchor, apply_program_time_offset

        score_changed = (
            new_state.score_colts != previous_state.score_colts
            or new_state.score_opp != previous_state.score_opp
        )
        if score_changed or not (previous_state.score_verified and new_state.score_verified):
            return candidate_anchor, apply_program_time_offset

        previous_play = previous_state.last_play
        previous_play_time = (
            previous_play.timestamp
            if previous_play is not None and previous_play.timestamp_trusted
            else None
        )
        if (
            candidate_anchor is not None
            and (
                previous_play_time is None
                or candidate_anchor > previous_play_time
            )
        ):
            return candidate_anchor, True

        return observed_at, False

    @staticmethod
    def _viewer_transition_anchor(
        old_status: str, new_state: GameDayState, observed_at: datetime,
    ) -> datetime:
        """Use provider media time for kickoff instead of backend poll time."""
        if old_status == "pregame" and new_state.status == "in-progress":
            if (
                new_state.last_play is not None
                and new_state.last_play.timestamp_trusted
            ):
                return new_state.last_play.timestamp
            if new_state.kickoff_utc is not None:
                return new_state.kickoff_utc
        # ESPN does not provide a distinct trustworthy final-whistle wallclock.
        # Keep final on the first provider-final observation rather than reusing
        # the last play timestamp, which may already own an in-progress frame.
        return observed_at

    def celebration_eligibility(
        self,
        *,
        game_id: Optional[str],
        allow_final: bool = False,
        allow_viewer_delayed_play: bool = False,
    ) -> tuple[bool, str]:
        """Fail-closed authority check used immediately before actuation.

        Provider events carry a game id. Synthetic test events intentionally
        bypass this method in the orchestrator so test endpoints remain useful.
        """
        if not game_id:
            return False, "missing game id"
        if game_id != self._current_game_id:
            return False, f"stale game id {game_id}"

        state = self._current_state
        if state is None:
            return False, "no current game state"

        if allow_final:
            if state.status != "final":
                return False, f"game status={state.status}"
        elif state.status == "in-progress":
            pass
        elif allow_viewer_delayed_play and state.status == "final":
            # Canonical ESPN truth may reach final while a paused/delayed Hulu
            # viewer is still in the fourth quarter. Permit only a sequence
            # that was already deferred onto the still-active viewer timeline;
            # normal/manual/lighting authority checks below remain unchanged.
            viewer_sync = self._viewer_sync
            if viewer_sync is None:
                return False, "viewer sync unavailable after final"
            try:
                viewer_snapshot = viewer_sync.snapshot()
            except Exception:
                return False, "viewer sync authority unavailable after final"
            if not viewer_snapshot.get("presentation_active"):
                return False, "viewer timeline no longer active after final"
        else:
            return False, f"game status={state.status}"

        if (
            not allow_final
            and not allow_viewer_delayed_play
            and game_id in self._finalized_game_ids
        ):
            return False, "game already finalized"

        try:
            house_state = self._automation.house_state
            current_mode = self._automation.current_mode
        except Exception:
            return False, "automation authority unavailable"
        if house_state != "home":
            return False, f"house state={house_state}"
        if current_mode != "gameday":
            return False, f"automation mode={current_mode}"
        return True, "current Game Day authority"

    def peek_upcoming_schedule(self, limit: int = 5) -> list[dict[str, Any]]:
        """Return held upcoming schedule facts without network refresh."""
        upcoming = [
            g for g in self._schedule_cache
            if self._schedule_game_phase(g) in ("pregame", "in-progress")
        ]
        upcoming.sort(key=lambda g: g["kickoff_utc"])
        return [
            {k: v for k, v in game.items() if k not in {"colts_record", "opponent_record"}}
            for game in upcoming[:limit]
        ]

    async def get_upcoming_schedule(self, limit: int = 5) -> list[dict[str, Any]]:
        """Return upcoming games, refreshing the service-owned cache if stale."""
        await self._refresh_schedule_if_stale()
        return self.peek_upcoming_schedule(limit=limit)

    async def trigger_synthetic_pregame(
        self,
        opponent: str,
        stakes_tier: str,
        hold_seconds: int = 30,
    ) -> dict[str, Any]:
        """Synthetic T-60 pregameday fire for `POST /api/gameday/test/pregame`.

        Flips automation to pregameday, holds for `hold_seconds`, then clears.
        Phase 3 will extend this to also dispatch the audio policy with the
        supplied stakes_tier — for Phase 1 the tier is logged + returned but
        the audio path is not yet reachable.

        GAMEDAY_SPEC §10.6 specifies the live-synthetic-fire pattern.
        """
        logger.info(
            "synthetic pregameday fire: opponent=%s stakes_tier=%s hold=%ds",
            opponent, stakes_tier, hold_seconds,
        )
        admitted = await self._automation.set_manual_override(
            "pregameday", source=GAMEDAY_SYNTHETIC_PREGAME_SOURCE
        )
        if not admitted:
            return {"status": "blocked", "reason": "pregame authority not admitted"}
        self._synthetic_pregame_generation += 1
        generation = self._synthetic_pregame_generation

        async def _delayed_clear() -> None:
            try:
                await asyncio.sleep(hold_seconds)
                # Only clear if our synthetic-fire override is still the
                # active one (user may have manually changed mode mid-test).
                override_source = getattr(self._automation, "override_source", None)
                if (
                    generation == self._synthetic_pregame_generation
                    and override_source == GAMEDAY_SYNTHETIC_PREGAME_SOURCE
                ):
                    await self._automation.clear_override(
                        source=GAMEDAY_SYNTHETIC_PREGAME_SOURCE
                    )
                    logger.info("synthetic pregameday cleared after %ds", hold_seconds)
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.exception("synthetic pregameday clear failed")

        asyncio.create_task(_delayed_clear())
        return {
            "status": "ok",
            "mode": "pregameday",
            "opponent": opponent,
            "stakes_tier": stakes_tier,
            "hold_seconds": hold_seconds,
        }

    async def trigger_synthetic_final(self, *, won: bool) -> dict[str, Any]:
        """Fire the real final-state subscriber path with deterministic test state.

        End-of-game choreography is owned by ``GameDayStateTransition`` rather
        than a PlayEvent. Keep the synthetic final state installed only while
        subscribers run so their normal ``current_state()`` lookup sees the
        test score/opponent, then restore the service snapshot unchanged.
        """
        previous = self._current_state
        opponent = previous.opponent if previous and previous.opponent else None
        kickoff_utc = previous.kickoff_utc if previous else None
        if opponent is None:
            upcoming = next((
                game for game in self._schedule_cache
                if game.get("status") in (STATUS_SCHEDULED, STATUS_IN_PROGRESS)
            ), None)
            if upcoming is not None:
                opponent = upcoming.get("opponent")
                kickoff_utc = kickoff_utc or upcoming.get("kickoff_utc")
        opponent = opponent or "Test Opponent"

        score_colts, score_opp = ((27, 20) if won else (20, 27))
        synthetic = GameDayState(
            status="final", opponent=opponent, kickoff_utc=kickoff_utc,
            score_colts=score_colts, score_opp=score_opp, quarter=4,
            clock="0:00", possession=None, last_play=None,
        )
        transition = GameDayStateTransition(
            from_status="in-progress", to_status="final",
            timestamp=self._now_utc(),
            synthetic=True,
        )
        token = _SYNTHETIC_STATE_OVERRIDE.set(synthetic)
        try:
            await self._fire_state_transition(transition)
        finally:
            _SYNTHETIC_STATE_OVERRIDE.reset(token)

        return {
            "transition": {
                "from_status": transition.from_status,
                "to_status": transition.to_status,
            },
            "opponent": opponent,
            "score_colts": score_colts,
            "score_opp": score_opp,
            "outcome": "win" if won else "loss",
        }

    async def trigger_synthetic_play(self, play_type: PlayType) -> PlayEvent:
        """Fire a synthetic PlayEvent through subscribers. Used by the test
        endpoint at POST /api/gameday/test/{event}. Until Slice B subscribes,
        no listeners — just logs and returns."""
        synthetic = PlayEvent(
            timestamp=datetime.now(timezone.utc),
            play_type=play_type,
            description=f"[TEST] Synthetic {play_type}",
            player="Test Player" if play_type == "touchdown" else None,
            kicker="Test Kicker" if play_type == "field_goal" else None,
            yards=42 if play_type == "field_goal" else None,
            scoring_team="colts",
            synthetic=True,
        )
        await self._fire_play_event(synthetic)
        return synthetic

    # ------------------------------------------------------------------ Polling

    async def poll_state_loop(self) -> None:
        """Main polling loop. Variable cadence: 10s while a game is in
        progress, 60s otherwise. Run from main.py's lifespan task list."""
        while not self._closed:
            try:
                await self._tick()
            except Exception:
                logger.exception("GameDayService tick failed")

            try:
                interval = POLL_INTERVAL_LIVE if self._in_live_window() else POLL_INTERVAL_IDLE
            except Exception:
                logger.exception("Game Day schedule unavailable for poll timing")
                interval = POLL_INTERVAL_IDLE
            try:
                await asyncio.sleep(interval)
            except asyncio.CancelledError:
                break

    async def _tick(self) -> None:
        await self._refresh_schedule_if_stale()

        active = self._find_active_game()
        if active is None:
            await self._update_state(None)
            return

        game_id = self._ensure_event_game(active)
        now_utc = self._now_utc()

        # Pre-kickoff flips — only if game is still scheduled. Two windows:
        #   • T-60 → T-30 : pregameday (silent visual build, GAMEDAY_SPEC §10.1)
        #   • T-30 → T+0  : gameday (in-game baseline + audio policy at the flip)
        # _maybe_flip_gameday() takes priority — checked second so its
        # set_manual_override displaces the pregameday override within the
        # narrower window. Both are idempotent.
        if (
            self._schedule_game_phase(active) == "pregame"
            and active["kickoff_utc"] > now_utc
        ):
            minutes_to_kickoff = (
                active["kickoff_utc"] - now_utc
            ).total_seconds() / 60.0
            if 0 < minutes_to_kickoff <= PRE_GAME_AMBIENT_FLIP_MINUTES:
                if minutes_to_kickoff <= PRE_KICKOFF_FLIP_MINUTES:
                    await self._maybe_flip_gameday()
                else:
                    await self._maybe_flip_pregame_ambient()

            # Pregame state — no live data yet, just emit a snapshot.
            await self._update_state(self._pregame_state(active))
            return

        # In-progress or final — fetch live data.
        if time.time() < self._summary_provider.next_eligible_retry:
            return
        summary = await self._fetch_summary(active["id"])
        if summary is None:
            return

        previous_state = self._current_state
        new_state = self._build_state(summary, active)
        old_status = previous_state.status if previous_state else "no-game"

        if new_state.status == "final" and game_id:
            self._finalized_game_ids.add(game_id)

        # Extract provider event identity/timing before presentation queuing,
        # but do not fire callbacks yet. Canonical state still publishes first.
        # This lets a score-changing viewer frame prove that trustworthy timed
        # score events account for its full delta.
        hydrated_history = self._hydrate_event_history_if_pending(summary, game_id)
        if new_state.status == "in-progress" and not hydrated_history:
            # IMPORTANT: scoring plays first, then semantic football events,
            # then generic WPA momentum. Earlier lanes claim their play id
            # so semantic events never escalate into the higher-amp WPA lane.
            new_plays = self._extract_new_plays(summary)
            new_semantic_plays = self._extract_new_semantic_plays(summary)
            new_momentum_plays = self._extract_new_momentum_plays(summary)
        else:
            # Final/historical provider rows are evidence, never fresh events.
            # Remember them so later provider corrections cannot become newly
            # eligible if the same game is polled again.
            self._remember_provider_play_ids(summary)
            new_plays = []
            new_semantic_plays = []
            new_momentum_plays = []

        # Build lifecycle authority before any callbacks, then publish canonical
        # provider truth immediately. Viewer synchronization only receives a
        # copied snapshot after that canonical broadcast. No celebration, TTS,
        # or physical actuation callback may delay gameday_state publication.
        transition: Optional[GameDayStateTransition] = None
        viewer_transition_anchor: Optional[datetime] = None
        if new_state.status != old_status and old_status != "no-game":
            viewer_transition_anchor = self._viewer_transition_anchor(
                old_status, new_state, now_utc,
            )
            transition = GameDayStateTransition(
                from_status=old_status,
                to_status=new_state.status,
                timestamp=viewer_transition_anchor,
                game_id=game_id,
            )

        viewer_state_anchor = (
            viewer_transition_anchor
            or self._viewer_state_anchor(
                new_state,
                previous_state=previous_state,
                scoring_events=tuple(new_plays),
            )
        )
        viewer_state_anchor, viewer_apply_program_time_offset = (
            self._viewer_frame_timing(
                previous_state,
                new_state,
                viewer_state_anchor,
                now_utc,
            )
        )
        await self._update_state(
            new_state,
            viewer_anchor=viewer_state_anchor,
            queue_viewer_state=viewer_state_anchor is not None,
            viewer_apply_program_time_offset=viewer_apply_program_time_offset,
        )

        # A single provider poll can discover several events while only one
        # truthful score/clock snapshot exists. Keep each event's provider
        # timestamp for skip detection, but gate its release no earlier than the
        # shared visual snapshot anchor so effects never outrun presentation.
        for play in (*new_plays, *new_semantic_plays, *new_momentum_plays):
            play.viewer_anchor = (
                viewer_state_anchor
                if viewer_state_anchor is not None
                and viewer_state_anchor > play.timestamp
                else play.timestamp
            )

        # Status-transition callbacks run only after canonical state has already
        # been published and queued onto the shared viewer timeline.
        if transition is not None:
            await self._fire_state_transition(transition)

        # Post-game auto-clear scheduling on final transition.
        if new_state.status == "final" and old_status != "final":
            self._schedule_post_game_clear()

        # Emit play events (oldest first). Scoring plays fire first so
        # their celebrations are not gated behind any momentum 8s cooldown.
        # Lower-amp semantic football events second. These can bypass the
        # 15% WPA event threshold only while the game remains competitive.
        # Generic high-WPA momentum plays last. The 8s cooldown coalesces
        # bursts (consecutive big plays on a single drive) into one fire.
        for plays in (new_plays, new_semantic_plays, new_momentum_plays):
            for play in plays:
                await self._fire_play_event(play)
                try:
                    await self._ws_manager.broadcast("gameday_play", _play_event_payload(play))
                except Exception:
                    logger.exception("ws broadcast gameday_play failed")

    async def _update_state(
        self,
        new_state: Optional[GameDayState],
        *,
        viewer_anchor: Optional[datetime] = None,
        queue_viewer_state: bool = True,
        viewer_apply_program_time_offset: Optional[bool] = None,
    ) -> None:
        if new_state is None and self._current_state is None:
            return
        self._current_state = new_state
        payload = gameday_state_payload(new_state) if new_state is not None else {"status": "no-game"}
        try:
            await self._ws_manager.broadcast("gameday_state", payload)
        except Exception:
            logger.exception("ws broadcast gameday_state failed")

        # Presentation synchronization consumes a copy only after canonical
        # state is already published. It never delays provider truth.
        if new_state is not None and self._viewer_sync is not None and queue_viewer_state:
            try:
                anchor = (
                    viewer_anchor
                    if viewer_anchor is not None
                    else self._viewer_state_anchor(new_state)
                )
                if anchor is not None:
                    apply_program_time_offset = (
                        new_state.status == "in-progress"
                        if viewer_apply_program_time_offset is None
                        else viewer_apply_program_time_offset
                    )
                    self._viewer_sync.queue_state(
                        payload,
                        anchor,
                        apply_program_time_offset=apply_program_time_offset,
                    )
            except Exception:
                logger.exception("viewer-sync state queue failed")

    # ------------------------------------------------------------------ Schedule

    async def _refresh_schedule_if_stale(self) -> None:
        now = time.time()
        if (
            (now - self._schedule_cache_time) >= SCHEDULE_CACHE_TTL
            and now >= self._schedule_provider.next_eligible_retry
        ):
            try:
                await self._refresh_schedule()
            except Exception:
                # _refresh_schedule already records and edge-logs the failure.
                pass

    async def _refresh_schedule(self) -> None:
        try:
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
                resp = await client.get(SCHEDULE_URL, params=self._schedule_query_params())
                resp.raise_for_status()
                data = resp.json()
            events = data.get("events")
            if not isinstance(events, list):
                raise ValueError("Missing schedule events")
            normalized = [
                game for event in events
                if (game := self._normalize_schedule_event(event)) is not None
            ]
            if events and not normalized:
                raise ValueError("No usable schedule events")
        except Exception as exc:
            self._record_provider_failure(
                self._schedule_provider, exc, SCHEDULE_RETRY_BACKOFFS, "schedule"
            )
            raise

        self._schedule_cache = normalized
        self._schedule_cache_time = time.time()
        self._record_provider_success(self._schedule_provider, "schedule")
        logger.debug("schedule cache refreshed: %d games", len(normalized))

    @staticmethod
    def _normalize_schedule_event(evt: dict) -> Optional[dict[str, Any]]:
        """Flatten an ESPN schedule event into the fields we need."""
        try:
            raw_id = evt.get("id")
            date_str = evt.get("date")
            if isinstance(raw_id, bool) or not isinstance(raw_id, (str, int)):
                return None
            game_id = str(raw_id).strip()
            if not game_id or not isinstance(date_str, str):
                return None

            kickoff_utc = _parse_espn_datetime(date_str)
            if kickoff_utc is None:
                return None
            comps = evt.get("competitions") or []
            comp = comps[0] if comps else {}
            comp_status_type = (comp.get("status") or {}).get("type") or {}
            evt_status_type = (evt.get("status") or {}).get("type") or {}
            status_type = comp_status_type or evt_status_type
            status = status_type.get("name") or STATUS_SCHEDULED

            opponent = None
            colts_are_home = False
            colts_record = opponent_record = None
            competitors = comp.get("competitors") or []
            for competitor in competitors:
                team = competitor.get("team") or {}
                team_id = str(team.get("id"))
                home_away = str(competitor.get("homeAway") or "").lower()
                if team_id == COLTS_TEAM_ID:
                    colts_are_home = (home_away == "home")
                    colts_record = _overall_record(competitor)
                else:
                    opponent = team.get("displayName") or team.get("name")
                    if team.get("id") and opponent:
                        opponent_record = _overall_record(competitor)
            if len(competitors) != 2 or not any(
                str((row.get("team") or {}).get("id")) == COLTS_TEAM_ID for row in competitors
            ) or not opponent:
                colts_record = opponent_record = None

            return {
                "id": game_id,
                "kickoff_utc": kickoff_utc,
                "opponent": opponent,
                "colts_are_home": colts_are_home,
                "colts_record": colts_record,
                "opponent_record": opponent_record,
                "status": status,
                "status_state": status_type.get("state"),
                "status_completed": status_type.get("completed"),
                "name": evt.get("name"),
                "short_name": evt.get("shortName"),
            }
        except Exception:
            logger.exception("failed to normalize schedule event")
            return None

    def _schedule_game_phase(self, game: dict[str, Any]) -> Optional[str]:
        game_id = str(game.get("id") or "")
        if game_id and game_id in self._finalized_game_ids:
            return "final"

        phase = _provider_phase({
            "name": game.get("status"),
            "state": game.get("status_state"),
            "completed": game.get("status_completed"),
        })
        if phase is not None:
            return phase
        if (
            self._current_game_id == str(game.get("id") or "")
            and self._current_state is not None
            and self._current_state.status in ("pregame", "in-progress", "final")
        ):
            return self._current_state.status
        return None

    def _game_may_have_history(self, game: dict[str, Any]) -> bool:
        phase = self._schedule_game_phase(game)
        if phase in ("in-progress", "final"):
            return True
        kickoff = game.get("kickoff_utc")
        return isinstance(kickoff, datetime) and kickoff <= self._now_utc()

    def _prepare_startup_event_authority(self) -> None:
        active = self._find_active_game()
        if active is not None:
            self._ensure_event_game(active)

    def _ensure_event_game(self, game: dict[str, Any]) -> Optional[str]:
        game_id = str(game.get("id") or "")
        if not game_id:
            return None
        if game_id == self._current_game_id:
            return game_id

        hydrate = self._game_may_have_history(game)
        self._current_game_id = game_id
        self._known_play_ids.clear()
        self._history_hydration_pending_game_id = game_id if hydrate else None
        logger.info(
            "Game Day event authority switched game=%s startup_hydration=%s",
            game_id, hydrate,
        )
        return game_id

    @staticmethod
    def _provider_play_ids(summary: dict[str, Any]) -> set[str]:
        ids: set[str] = set()
        for raw in summary.get("scoringPlays") or []:
            play_id = str(raw.get("id") or "")
            if play_id:
                ids.add(play_id)
                conversion_type = _conversion_play_type(raw)
                if conversion_type is not None:
                    ids.add(f"{play_id}:{conversion_type}")

        drives = summary.get("drives") or {}
        if not isinstance(drives, dict):
            return ids
        all_drives: list[dict[str, Any]] = []
        previous = drives.get("previous") or []
        if isinstance(previous, list):
            all_drives.extend(d for d in previous if isinstance(d, dict))
        current = drives.get("current")
        if isinstance(current, dict):
            all_drives.append(current)
        for drive in all_drives:
            for raw in drive.get("plays") or []:
                play_id = str(raw.get("id") or "")
                if play_id:
                    ids.add(play_id)
        return ids

    @staticmethod
    def _drive_play_index(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """Index ESPN drive plays by id for richer timing metadata."""
        drives = summary.get("drives") or {}
        if not isinstance(drives, dict):
            return {}
        all_drives: list[dict[str, Any]] = []
        previous = drives.get("previous") or []
        if isinstance(previous, list):
            all_drives.extend(d for d in previous if isinstance(d, dict))
        current = drives.get("current")
        if isinstance(current, dict):
            all_drives.append(current)
        return {
            str(raw.get("id")): raw
            for drive in all_drives
            for raw in (drive.get("plays") or [])
            if isinstance(raw, dict) and raw.get("id")
        }

    def _remember_provider_play_ids(self, summary: dict[str, Any]) -> int:
        before = len(self._known_play_ids)
        self._known_play_ids.update(self._provider_play_ids(summary))
        return len(self._known_play_ids) - before

    def _hydrate_event_history_if_pending(
        self,
        summary: dict[str, Any],
        game_id: Optional[str],
    ) -> bool:
        if not game_id or self._history_hydration_pending_game_id != game_id:
            return False
        added = self._remember_provider_play_ids(summary)
        self._history_hydration_pending_game_id = None
        logger.info(
            "Game Day event history hydrated game=%s known_plays=%d added=%d",
            game_id, len(self._known_play_ids), added,
        )
        return True

    def _find_active_game(self) -> Optional[dict[str, Any]]:
        """Return the most relevant Colts game right now: a live game if one
        exists, else the next scheduled game within 24h, else None."""
        now_utc = self._now_utc()

        # In-progress wins.
        for game in self._schedule_cache:
            if self._schedule_game_phase(game) == "in-progress":
                return game

        # Next scheduled within 24h.
        upcoming = [
            g for g in self._schedule_cache
            if self._schedule_game_phase(g) == "pregame"
            and -4 * 3600 <= (g["kickoff_utc"] - now_utc).total_seconds() <= 86400
        ]
        if upcoming:
            upcoming.sort(key=lambda g: g["kickoff_utc"])
            return upcoming[0]

        # Retain a final through the four-hour window measured from kickoff.
        for game in self._schedule_cache:
            if self._schedule_game_phase(game) == "final":
                age = (now_utc - game["kickoff_utc"]).total_seconds()
                if 0 <= age <= 4 * 3600:  # heuristic: games last <4h
                    return game

        return None

    # ------------------------------------------------------------------ Summary

    async def _fetch_summary(self, game_id: str) -> Optional[dict[str, Any]]:
        try:
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
                resp = await client.get(SUMMARY_URL, params={"event": game_id})
                resp.raise_for_status()
                summary = resp.json()
        except Exception as exc:
            self._record_provider_failure(
                self._summary_provider, exc, SUMMARY_RETRY_BACKOFFS, "live summary"
            )
            return None
        self._record_provider_success(self._summary_provider, "live summary")
        return summary

    def _in_live_window(self) -> bool:
        """Whether the loop must retain the fast live-summary recovery cadence."""
        if self._current_state is not None and self._current_state.status == "in-progress":
            return True
        active = self._find_active_game()
        if active is None:
            return False
        phase = self._schedule_game_phase(active)
        if phase == "in-progress":
            return True
        if phase == "pregame":
            if self._is_known_final_for_game(active):
                return False
            age = (self._now_utc() - active["kickoff_utc"]).total_seconds()
            return 0 <= age <= 4 * 3600
        return False

    def _is_known_final_for_game(self, game: dict[str, Any]) -> bool:
        """Whether ``game`` is the game represented by the current final state.

        Schedule metadata can remain stale while its provider is unavailable.
        Match the final state by the game context it retains, rather than
        treating every final state as proof that a different scheduled game is
        not live.
        """
        state = self._current_state
        if state is None or state.status != "final":
            return False
        if state.kickoff_utc != game.get("kickoff_utc"):
            return False

        return state.opponent == game.get("opponent")

    @staticmethod
    def _provider_lane_snapshot(lane: ProviderLaneHealth) -> dict[str, Any]:
        return {
            "status": lane.status,
            "last_success": lane.last_success.isoformat() if lane.last_success else None,
            "last_failure": lane.last_failure.isoformat() if lane.last_failure else None,
            "consecutive_failures": lane.consecutive_failures,
            "last_error": lane.last_error,
            "next_eligible_retry": (
                datetime.fromtimestamp(lane.next_eligible_retry, timezone.utc).isoformat()
                if lane.next_eligible_retry else None
            ),
        }

    def _record_provider_failure(
        self,
        lane: ProviderLaneHealth,
        exc: Exception,
        backoffs: tuple[int, ...],
        lane_name: str,
    ) -> None:
        previous_failures = lane.consecutive_failures
        previous_delay = (
            backoffs[min(previous_failures - 1, len(backoffs) - 1)]
            if previous_failures else None
        )
        lane.consecutive_failures += 1
        delay = backoffs[min(lane.consecutive_failures - 1, len(backoffs) - 1)]
        lane.status = "unhealthy"
        lane.last_failure = datetime.now(timezone.utc)
        lane.last_error = str(exc)[:200]
        lane.next_eligible_retry = time.time() + delay
        if previous_failures == 0:
            logger.warning("ESPN %s provider failed; retrying in %ss: %s", lane_name, delay, exc)
        elif delay != previous_delay:
            logger.warning(
                "ESPN %s provider failure escalated (%d consecutive); retrying in %ss",
                lane_name, lane.consecutive_failures, delay,
            )

    @staticmethod
    def _record_provider_success(lane: ProviderLaneHealth, lane_name: str) -> None:
        recovered = lane.consecutive_failures > 0
        lane.status = "healthy"
        lane.last_success = datetime.now(timezone.utc)
        lane.consecutive_failures = 0
        lane.last_error = None
        lane.next_eligible_retry = 0.0
        if recovered:
            logger.info("ESPN %s provider recovered", lane_name)

    def _build_state(
        self, summary: dict, schedule_meta: dict
    ) -> GameDayState:
        """Assemble a GameDayState from a fresh summary response."""
        header = summary.get("header") or {}
        comps = header.get("competitions") or []
        comp = comps[0] if comps else {}
        status_type = (comp.get("status") or {}).get("type") or {}
        score_colts, score_opp = 0, 0
        possession: Optional[Literal["colts", "opp"]] = None
        competitors = comp.get("competitors") or []
        verified_teams = set()
        for competitor in competitors:
            team = competitor.get("team") or {}
            team_id = str(team.get("id") or "").strip()
            raw_score = competitor.get("score")
            if team_id.isdecimal() and re.fullmatch(r"[0-9]{1,3}", str(raw_score)):
                verified_teams.add(team_id)
            try:
                points = int(raw_score or 0)
            except (TypeError, ValueError, OverflowError):
                points = 0
            if team_id == COLTS_TEAM_ID:
                score_colts = points
            else:
                score_opp = points

        # Possession at the competition level (live games only).
        sit = comp.get("situation") or {}
        poss_team = (sit.get("possession") or {})
        if isinstance(poss_team, dict):
            poss_team_id = str(poss_team.get("id") or "")
        else:
            poss_team_id = str(poss_team)
        if poss_team_id == COLTS_TEAM_ID:
            possession = "colts"
        elif poss_team_id:
            possession = "opp"

        # Quarter + clock from status (live games), fall back to 0/"" if final.
        status_obj = comp.get("status") or {}
        quarter = int(status_obj.get("period") or 0)
        clock_obj = status_obj.get("clock")
        if isinstance(clock_obj, dict):
            clock = str(clock_obj.get("displayValue") or "")
        elif isinstance(clock_obj, (int, float)):
            mins, secs = divmod(int(clock_obj), 60)
            clock = f"{mins}:{secs:02d}"
        else:
            clock = str(clock_obj or "")

        # Last play + current-drive aggregates come from ESPN's drive data.
        last_play = self._extract_last_play(summary)
        status = self._normalize_summary_status(status_type, quarter, schedule_meta)
        current_drive = (
            self._extract_current_drive(summary)
            if status == "in-progress" else None
        )

        return GameDayState(
            status=status,
            opponent=schedule_meta.get("opponent"),
            kickoff_utc=schedule_meta.get("kickoff_utc"),
            score_colts=score_colts,
            score_opp=score_opp,
            quarter=quarter,
            clock=clock,
            possession=possession,
            last_play=last_play,
            current_drive=current_drive,
            halftime=(status == "in-progress" and status_type.get("name") == STATUS_HALFTIME),
            score_verified=(
                len(competitors) == len(verified_teams) == 2 and COLTS_TEAM_ID in verified_teams
            ),
            colts_record=schedule_meta.get("colts_record") if status == "pregame" else None,
            opponent_record=schedule_meta.get("opponent_record") if status == "pregame" else None,
        )

    def _normalize_summary_status(
        self,
        status_type: dict[str, Any],
        period: int,
        schedule_meta: dict[str, Any],
    ) -> str:
        game_id = str(schedule_meta.get("id") or "")
        if game_id and game_id in self._finalized_game_ids:
            return "final"

        phase = _provider_phase(status_type)
        if phase is not None:
            return phase

        # ESPN sometimes reports intermediary names around quarter/halftime
        # without the normal coarse state. Preserve the same live game's
        # established phase rather than manufacturing a no-game gap.
        if (
            game_id
            and game_id == self._current_game_id
            and self._current_state is not None
            and self._current_state.status in ("in-progress", "final")
        ):
            return self._current_state.status
        if period > 0:
            return "in-progress"

        kickoff = schedule_meta.get("kickoff_utc")
        if isinstance(kickoff, datetime) and kickoff > self._now_utc():
            return "pregame"
        return "no-game"

    @staticmethod
    def _extract_current_drive(summary: dict) -> Optional[CurrentDrive]:
        """Return ESPN's current-drive aggregates without inference.

        ``drives.previous`` is intentionally ignored: once a drive ends it is
        historical, not the current drive. Missing or malformed provider data
        therefore degrades to ``None`` rather than a stale-looking scoreboard.
        """
        drives = summary.get("drives") or {}
        if not isinstance(drives, dict):
            return None
        current = drives.get("current")
        if not isinstance(current, dict) or not current:
            return None

        team_obj = current.get("team") or {}
        team_id = str(team_obj.get("id") or "") if isinstance(team_obj, dict) else ""
        team: Optional[Literal["colts", "opp"]]
        if team_id == COLTS_TEAM_ID:
            team = "colts"
        elif team_id:
            team = "opp"
        else:
            team = None

        def _optional_int(value: Any) -> Optional[int]:
            if value is None or value == "":
                return None
            try:
                return int(value)
            except (TypeError, ValueError):
                return None

        plays = _optional_int(current.get("offensivePlays"))
        yards = _optional_int(current.get("yards"))
        elapsed_obj = current.get("timeElapsed")
        if isinstance(elapsed_obj, dict):
            elapsed_value = elapsed_obj.get("displayValue")
        elif isinstance(elapsed_obj, str):
            elapsed_value = elapsed_obj
        else:
            elapsed_value = None
        elapsed = str(elapsed_value).strip() if elapsed_value else None

        if plays is None and yards is None and elapsed is None:
            return None
        return CurrentDrive(team=team, plays=plays, yards=yards, elapsed=elapsed)

    def _extract_last_play(self, summary: dict) -> Optional[PlayEvent]:
        drives = summary.get("drives") or {}
        # Try drives.current first (live), then last of drives.previous.
        current = drives.get("current") or {}
        plays = current.get("plays") or []
        if not plays:
            previous = drives.get("previous") or []
            if previous:
                plays = previous[-1].get("plays") or []
        if not plays:
            return None
        return self._parse_play(plays[-1])

    def _extract_new_plays(self, summary: dict) -> list[PlayEvent]:
        """Walk scoringPlays + drives, return only plays we haven't seen.

        Annotates each emitted play with ``wpa`` (Colts-perspective Win
        Probability Added) sampled from ``summary.winprobability``. WPA
        may be None when ESPN's WP model hasn't yet indexed the play
        (typical lag is 30-60s); the celebration volume policy degrades
        gracefully via the margin+clock fallback.
        """
        out: list[PlayEvent] = []
        active = self._find_active_game() or {}
        colts_are_home = bool(active.get("colts_are_home", False))

        # scoringPlays[] is authoritative for points. ESPN commonly mutates a
        # touchdown row in-place after the try completes, so primary-score and
        # conversion identity are deduped independently.
        scoring_plays = summary.get("scoringPlays") or []
        drive_plays = self._drive_play_index(summary)
        score_types = {
            "touchdown", "field_goal", "safety", "extra_point_good",
            "two_point_conv", "defensive_td", "return_td",
        }
        touchdown_types = {"touchdown", "defensive_td", "return_td"}
        for raw in scoring_plays:
            play_id = str(raw.get("id") or "")
            if not play_id:
                continue
            parse_raw = raw
            drive_raw = drive_plays.get(play_id)
            if not raw.get("wallclock") and drive_raw and drive_raw.get("wallclock"):
                parse_raw = dict(raw)
                parse_raw["wallclock"] = drive_raw["wallclock"]
            play = self._parse_play(parse_raw)
            wpa = self._compute_wpa(play_id, summary, colts_are_home)
            if (
                play.play_type in score_types
                and not play.timestamp_trusted
            ):
                # ESPN commonly exposes the score before it exposes the play's
                # wallclock. Do not turn poll time into presentation authority;
                # leave the id unclaimed so a later poll can emit it with the
                # real provider timestamp.
                continue
            if play_id not in self._known_play_ids and play.play_type in score_types:
                play.wpa = wpa
                play.event_id = play_id
                play.game_id = self._current_game_id
                out.append(play)
                self._known_play_ids.add(play_id)

            conversion_type = _conversion_play_type(raw)
            if play.play_type not in touchdown_types or conversion_type is None:
                continue
            conversion_id = f"{play_id}:{conversion_type}"
            if conversion_id in self._known_play_ids:
                continue
            out.append(PlayEvent(
                timestamp=play.timestamp,
                play_type=conversion_type,
                description=play.description,
                player=None,
                kicker=None,
                yards=None,
                scoring_team=play.scoring_team,
                wpa=wpa,
                event_id=conversion_id,
                game_id=self._current_game_id,
                # ESPN embedded conversions mutate the TD row and inherit the
                # parent TD wallclock. That timestamp is truthful for the TD,
                # not for the later try, so the conversion remains provider
                # truth but is not independently safe for room actuation.
                timestamp_trusted=False,
            ))
            self._known_play_ids.add(conversion_id)

        return out

    def _extract_new_semantic_plays(self, summary: dict) -> list[PlayEvent]:
        """Surface lower-amp Colts-favoring football events while competitive.

        This lane stays separate from the generic WPA threshold. A fourth-down
        stop or blocked punt can matter emotionally even when its individual
        WPA swing is small, but it should not fire in effectively decided games
        and should never inherit the higher-amp ``big_play`` choreography.

        Competitiveness uses ESPN's play-specific Colts win probability. If
        that probability has not arrived yet, the play remains unclaimed so a
        later poll can reconsider it once the provider model catches up.
        """
        out: list[PlayEvent] = []
        active = self._find_active_game() or {}
        colts_are_home = bool(active.get("colts_are_home", False))

        drives = summary.get("drives") or {}
        all_drives: list[dict] = []
        all_drives.extend(drives.get("previous") or [])
        current = drives.get("current")
        if isinstance(current, dict):
            all_drives.append(current)

        for drive in all_drives:
            for raw in (drive.get("plays") or []):
                play_id = str(raw.get("id") or "")
                if not play_id or play_id in self._known_play_ids:
                    continue

                play_type = self._semantic_play_type(raw)
                if play_type is None:
                    continue

                win_probability = self._colts_win_probability_after(
                    play_id, summary, colts_are_home
                )
                if win_probability is None:
                    # ESPN's WP model can lag the play feed. Do not claim the
                    # id yet; a later poll can make the competitiveness call.
                    continue

                # Once provider-owned WP exists, non-competitive plays have
                # a final semantic decision and can be claimed immediately.
                if not (
                    SEMANTIC_EVENT_MIN_WIN_PROBABILITY
                    <= win_probability
                    <= SEMANTIC_EVENT_MAX_WIN_PROBABILITY
                ):
                    self._known_play_ids.add(play_id)
                    logger.info(
                        "Game Day semantic event suppressed type=%s play=%s "
                        "colts_wp=%.4f competitive_window=[%.4f, %.4f]",
                        play_type,
                        play_id,
                        win_probability,
                        SEMANTIC_EVENT_MIN_WIN_PROBABILITY,
                        SEMANTIC_EVENT_MAX_WIN_PROBABILITY,
                    )
                    continue

                text = str(raw.get("text") or "")
                wallclock_str = raw.get("wallclock")
                timestamp = (
                    _parse_espn_datetime(wallclock_str)
                    if wallclock_str else None
                )
                if timestamp is None:
                    # A competitive semantic event stays reconsiderable until
                    # ESPN supplies trustworthy provider time.
                    continue
                self._known_play_ids.add(play_id)
                out.append(PlayEvent(
                    timestamp=timestamp,
                    play_type=play_type,
                    description=text,
                    player=None,
                    kicker=None,
                    yards=None,
                    scoring_team=None,
                    wpa=self._compute_wpa(play_id, summary, colts_are_home),
                    event_id=play_id,
                    game_id=self._current_game_id,
                ))

        return out

    @staticmethod
    def _semantic_play_type(raw: dict) -> Optional[PlayType]:
        """Classify only unambiguous Colts-favoring semantic events."""
        if raw.get("scoringPlay") is True:
            return None

        start = raw.get("start") or {}
        end = raw.get("end") or {}
        start_team = str((start.get("team") or {}).get("id") or "")
        end_team = str((end.get("team") or {}).get("id") or "")
        if start_team == COLTS_TEAM_ID or end_team != COLTS_TEAM_ID:
            return None

        play_type_text = str((raw.get("type") or {}).get("text") or "")
        play_type_upper = play_type_text.upper()
        text_upper = str(raw.get("text") or "").upper()

        # ESPN uses type="Blocked Punt" and text containing "punt is BLOCKED".
        # Possession must finish with Indianapolis so an opponent block is silent.
        if "BLOCKED PUNT" in play_type_upper or (
            "PUNT" in text_upper and "BLOCKED" in text_upper
        ):
            return "blocked_punt"
        if "BLOCKED FIELD GOAL" in play_type_upper or (
            "FIELD GOAL" in text_upper and "BLOCKED" in text_upper
        ):
            return "blocked_field_goal"
        if "INTERCEPTION" in play_type_upper:
            return "interception"
        if "FUMBLE RECOVERY" in play_type_upper:
            return "fumble_recovery"

        try:
            start_down = int(start.get("down"))
        except (TypeError, ValueError):
            return None
        if start_down != 4:
            return None

        # Ordinary punts/field goals and administrative no-play rows are not
        # defensive fourth-down stops, even though possession may change.
        if any(token in play_type_upper for token in (
            "PUNT", "FIELD GOAL", "TIMEOUT", "PENALTY",
        )) or "NO PLAY" in text_upper:
            return None
        return "fourth_down_stop"

    @staticmethod
    def _colts_win_probability_after(
        play_id: str, summary: dict, colts_are_home: bool
    ) -> Optional[float]:
        """Return ESPN's Colts win probability immediately after ``play_id``."""
        for entry in summary.get("winprobability") or []:
            if str(entry.get("playId") or "") != play_id:
                continue
            try:
                home_wp = float(entry.get("homeWinPercentage"))
                tie_wp = float(entry.get("tiePercentage") or 0.0)
            except (TypeError, ValueError):
                return None
            colts_wp = home_wp if colts_are_home else 1.0 - home_wp - tie_wp
            return max(0.0, min(1.0, colts_wp))
        return None

    def _extract_new_momentum_plays(self, summary: dict) -> list[PlayEvent]:
        """Surface Colts-positive non-scoring plays with WPA >= threshold.

        Walks ``drives.previous[].plays[]`` (and ``drives.current.plays[]``
        when present — in-progress drive's plays land there before the
        drive ends). For each play not already in ``_known_play_ids``:
          • Reject administrative/non-play rows (end-of-period, timeout,
            penalty/no-play bookkeeping) before looking at WPA.
          • Compute Colts-perspective WPA via the shared ``_compute_wpa``.
          • If a scoring play with the same id already passed through
            ``_extract_new_plays`` it was added to ``_known_play_ids``,
            so we skip it here — no double-emission.
          • Emit only when ``wpa >= MOMENTUM_WPA_THRESHOLD``. Large negative
            Colts swings are opponent success, not a Home Hub celebration.

        Latency caveat: ESPN's winprobability array can lag the play feed.
        Viewer sync still controls presentation timing once a qualifying
        provider event exists.
        """
        out: list[PlayEvent] = []
        active = self._find_active_game() or {}
        colts_are_home = bool(active.get("colts_are_home", False))

        drives = summary.get("drives") or {}
        all_drives: list[dict] = []
        previous = drives.get("previous") or []
        all_drives.extend(previous)
        # `current` is the in-progress drive — its plays land in WP too.
        current = drives.get("current")
        if isinstance(current, dict):
            all_drives.append(current)

        for drive in all_drives:
            for raw in (drive.get("plays") or []):
                play_id = str(raw.get("id") or "")
                if not play_id or play_id in self._known_play_ids:
                    continue
                if self._is_administrative_momentum_play(raw):
                    continue

                wpa = self._compute_wpa(play_id, summary, colts_are_home)
                if wpa is None or wpa < MOMENTUM_WPA_THRESHOLD:
                    continue
                # Build a minimal PlayEvent. We don't parse player/yards
                # for momentum — the sequence is lights-only, the TV is
                # carrying the play text. Description preserves the raw
                # ESPN text for postmortem digest readability.
                text = str(raw.get("text") or "")
                wallclock_str = raw.get("wallclock")
                timestamp = (
                    _parse_espn_datetime(wallclock_str)
                    if wallclock_str else None
                )
                if timestamp is None:
                    # Do not claim a qualifying momentum play until its real
                    # provider wallclock exists; viewer sync cannot safely
                    # align an observation-time substitute.
                    continue
                out.append(PlayEvent(
                    timestamp=timestamp,
                    play_type="momentum",
                    description=text,
                    player=None,
                    kicker=None,
                    yards=None,
                    scoring_team=None,
                    wpa=wpa,
                    event_id=play_id,
                    game_id=self._current_game_id,
                ))
                self._known_play_ids.add(play_id)

        return out

    @staticmethod
    def _is_administrative_momentum_play(raw: dict) -> bool:
        """True for provider bookkeeping that must never trigger room effects."""
        if raw.get("scoringPlay") is True:
            return True

        play_type = str((raw.get("type") or {}).get("text") or "").upper()
        text = str(raw.get("text") or "").upper()

        administrative_type_tokens = (
            "END OF",
            "START OF",
            "TIMEOUT",
            "TWO-MINUTE WARNING",
            "TWO MINUTE WARNING",
            "PENALTY",
            "NO PLAY",
            "COIN TOSS",
        )
        if any(token in play_type for token in administrative_type_tokens):
            return True

        return text.startswith((
            "END QUARTER",
            "END OF QUARTER",
            "END HALF",
            "END OF HALF",
            "END GAME",
            "END OF GAME",
            "START QUARTER",
            "START OF QUARTER",
        ))

    @staticmethod
    def _compute_wpa(
        scoring_play_id: str,
        summary: dict,
        colts_are_home: bool,
    ) -> Optional[float]:
        """Compute Colts-perspective WPA for a scoring play.

        ESPN's ``summary.winprobability`` is an ordered list of
        ``{playId, homeWinPercentage, tiePercentage}`` entries. WPA is
        the delta between this play's home WP and the prior play's home
        WP, then sign-flipped if Colts are away.

        Returns None when:
            • Play not yet in the WP array (ESPN's WP model lags
              30-60s — we cannot block the celebration on it).
            • WP array is empty/missing (e.g. final-only summary).
        """
        wp = summary.get("winprobability") or []
        if not wp:
            return None

        for idx, entry in enumerate(wp):
            if str(entry.get("playId") or "") == scoring_play_id:
                wp_after = entry.get("homeWinPercentage")
                if wp_after is None:
                    return None
                if idx == 0:
                    wp_before = 0.5  # season prior; rare — only true coin-flip openers
                else:
                    wp_before = wp[idx - 1].get("homeWinPercentage", 0.5)
                try:
                    wpa_home = float(wp_after) - float(wp_before)
                except (TypeError, ValueError):
                    return None
                return wpa_home if colts_are_home else -wpa_home

        # Play not (yet) in the WP array.
        return None

    def _parse_play(self, raw: dict) -> PlayEvent:
        """Convert an ESPN play dict to a PlayEvent. Best-effort regex
        extraction of player / kicker / yards from the abbreviated
        `text` field. Failure → None on those fields."""
        text = str(raw.get("text") or "")
        scoring_type = (raw.get("scoringType") or {}).get("abbreviation") or ""
        play_type_text = (raw.get("type") or {}).get("text") or ""

        # Determine play_type. Order matters — check more-specific subtypes
        # (defensive TD, safety, extra-point, 2pt-conv) BEFORE the broad
        # touchdown match, otherwise a pick-six lands as a plain "touchdown".
        text_upper = text.upper()
        scoring_upper = scoring_type.upper()
        play_type_upper = play_type_text.upper()
        is_td = "TD" in scoring_upper or "TOUCHDOWN" in play_type_upper

        if scoring_upper in ("SF", "SAFETY") or "SAFETY" in play_type_upper:
            play_type: PlayType = "safety"
        elif is_td and any(marker in play_type_upper for marker in (
            "PUNT RETURN", "KICKOFF RETURN", "KICK RETURN",
            "BLOCKED FIELD GOAL", "FIELD GOAL RETURN",
            "BLOCKED PUNT", "PUNT BLOCKED",
        )):
            play_type = "return_td"
        elif is_td and (
            "INTERCEPT" in text_upper
            or "FUMBLE" in text_upper
            or "DEFENSIVE TOUCHDOWN" in play_type_upper
        ):
            # Pick-six and fumble-return TD. ESPN keeps scoringType="TD" for
            # these, so the differentiator is the play text. If the offense
            # was the Colts (we recovered our own fumble into the EZ — vanishingly
            # rare on offense) the scoring_team logic below still resolves
            # correctly; the celebration sequence is about emotional category.
            play_type = "defensive_td"
        elif is_td:
            play_type = "touchdown"
        elif scoring_upper in ("PAT", "XP") or (
            "EXTRA POINT" in play_type_upper and ("GOOD" in text_upper or "MADE" in text_upper)
        ):
            play_type = "extra_point_good"
        elif scoring_upper in ("2PT", "2-PT", "2PTC") or (
            "TWO-POINT" in text_upper or "TWO POINT" in text_upper
        ) and ("GOOD" in text_upper or "SUCCESSFUL" in text_upper or "CONVERTED" in text_upper):
            play_type = "two_point_conv"
        elif scoring_upper == "FG" or "FIELD GOAL" in play_type_upper:
            play_type = "field_goal"
        elif "KICKOFF" in play_type_upper:
            play_type = "kickoff"
        else:
            play_type = "other"

        # Scoring team — Colts = team_id "11".
        team_id = str((raw.get("team") or {}).get("id") or "")
        scoring_team: Optional[Literal["colts", "opp"]]
        if team_id == COLTS_TEAM_ID:
            scoring_team = "colts"
        elif team_id:
            scoring_team = "opp"
        else:
            scoring_team = None

        # Player / kicker / yards extraction.
        player: Optional[str] = None
        kicker: Optional[str] = None
        yards: Optional[int] = None

        if play_type == "touchdown":
            # Try canonical "<Receiver> <yds> Yd pass from <Passer>"
            # then "<Runner> <yds> Yd Rush", finally abbreviated "<X.Lastname>".
            for rx in (_TD_PASS_RE, _TD_RUSH_RE, _TD_ABBREV_RE):
                m = rx.match(text)
                if m:
                    player = m.group(1).strip()
                    if rx in (_TD_PASS_RE, _TD_RUSH_RE):
                        try:
                            yards = int(m.group(2))
                        except (IndexError, ValueError):
                            yards = None
                    break
        elif play_type == "field_goal":
            for rx in (_FG_FULL_RE, _FG_ABBREV_RE):
                m = rx.match(text)
                if m:
                    kicker = m.group(1).strip()
                    try:
                        yards = int(m.group(2))
                    except ValueError:
                        yards = None
                    break

        # Preserve whether ESPN supplied a real provider wallclock. Observation
        # time remains useful for canonical diagnostics, but it must never be
        # mistaken for provider media time by viewer synchronization.
        wallclock_str = raw.get("wallclock")
        provider_timestamp = (
            _parse_espn_datetime(wallclock_str)
            if wallclock_str else None
        )
        timestamp_trusted = provider_timestamp is not None
        timestamp = provider_timestamp or self._now_utc()

        return PlayEvent(
            timestamp=timestamp,
            play_type=play_type,
            description=text,
            player=player,
            kicker=kicker,
            yards=yards,
            scoring_team=scoring_team,
            timestamp_trusted=timestamp_trusted,
        )

    def _pregame_state(self, active: dict) -> GameDayState:
        return GameDayState(
            status="pregame",
            opponent=active.get("opponent"),
            kickoff_utc=active.get("kickoff_utc"),
            colts_record=active.get("colts_record"),
            opponent_record=active.get("opponent_record"),
            score_colts=0,
            score_opp=0,
            quarter=0,
            clock="",
            possession=None,
            last_play=None,
        )

    # ------------------------------------------------------------------ Mode flips

    async def _maybe_flip_pregame_ambient(self) -> None:
        """Set automation override to pregameday at T-60 (GAMEDAY_SPEC §10.1).
        Idempotent — re-flipping on every tick is harmless (set_manual_override
        no-ops if already set) but we gate on current mode to keep journalctl
        clean. Distinct override source so the post-game clear logic can tell
        a user-touched override apart from this and the T-30 flip."""
        try:
            current = self._automation.current_mode
        except Exception:
            return
        # If gameday is already up (e.g. user manually fired test/pregame
        # right at T-30) don't downgrade — gameday is the destination.
        if current in ("pregameday", "gameday"):
            return
        logger.debug("T-60 reached — requesting pregameday admission")
        await self._automation.set_manual_override(
            "pregameday", source=PREGAMEDAY_AUTO_SOURCE
        )

    async def _maybe_flip_gameday(self) -> None:
        """Set automation override to gameday at T-30. Idempotent — re-flipping
        on every tick is harmless (set_manual_override no-ops if already set)
        but we gate on current mode anyway to keep journalctl clean.

        Renamed from _maybe_flip_pregame on 2026-05-15 (pregameday added) —
        the old name implied 'flip at pregame', but the actual flip lands on
        gameday. _maybe_flip_pregame_ambient now owns the T-60 pre-game flip."""
        try:
            current = self._automation.current_mode
        except Exception:
            return
        if current == "gameday":
            return
        logger.debug("T-30 reached — requesting Game Day admission")
        await self._automation.set_manual_override(
            "gameday", source=GAMEDAY_AUTO_SOURCE
        )

    def _schedule_post_game_clear(self) -> None:
        """Release this game's scheduled owner after the postgame hold.

        If DND defers the clear, retry at the idle cadence while this game
        remains the same authority. Never clear explicit user intent or
        a newer game's owner."""
        if self._post_game_clear_task and not self._post_game_clear_task.done():
            return  # already scheduled

        game_id = self._current_game_id

        async def _delayed_clear() -> None:
            try:
                await asyncio.sleep(POST_GAME_CLEAR_MINUTES * 60)
                while not self._closed and self._current_game_id == game_id:
                    if await self._maybe_clear_postgame():
                        break
                    await asyncio.sleep(POLL_INTERVAL_IDLE)
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.exception("post-game clear task failed")

        self._post_game_clear_task = asyncio.create_task(_delayed_clear())
        logger.info(
            "post-game auto-clear scheduled for T+%d min", POST_GAME_CLEAR_MINUTES
        )

    async def _maybe_clear_postgame(self) -> bool:
        """Return True once no real scheduled Game Day owner remains."""
        real_sources = (GAMEDAY_AUTO_SOURCE, PREGAMEDAY_AUTO_SOURCE)
        try:
            override_source = self._automation.override_source
        except Exception:
            return False
        if override_source not in real_sources:
            logger.debug("post-game clear skipped: no scheduled owner")
            return True
        logger.debug("post-game clear requested (source=%s)", override_source)
        await self._automation.clear_override(source=override_source)
        try:
            return self._automation.override_source not in real_sources
        except Exception:
            return False

    # ------------------------------------------------------------------ Subscribers

    async def _fire_play_event(self, play: PlayEvent) -> None:
        provider_age_seconds = (self._now_utc() - play.timestamp).total_seconds()
        logger.info(
            "play_event: %s team=%s player=%s kicker=%s yards=%s "
            "provider_ts=%s provider_age_s=%.3f",
            play.play_type, play.scoring_team, play.player, play.kicker, play.yards,
            play.timestamp.isoformat(), provider_age_seconds,
        )
        for cb in list(self._play_callbacks):
            try:
                await cb(play)
            except Exception:
                logger.exception("play callback failed")

    async def _fire_state_transition(self, transition: GameDayStateTransition) -> None:
        logger.info(
            "state_transition: %s → %s", transition.from_status, transition.to_status,
        )
        for cb in list(self._transition_callbacks):
            try:
                await cb(transition)
            except Exception:
                logger.exception("transition callback failed")


def _parse_espn_datetime(value: str) -> Optional[datetime]:
    """Parse ESPN's ISO-ish dates ('2025-09-07T17:00Z' or '...+00:00')."""
    if not value:
        return None
    try:
        # Z → +00:00 for fromisoformat.
        normalized = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None
