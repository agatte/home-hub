"""Process-local decisions for an opt-in Gaming music session. No device I/O.

The caller supplies fresh accepted Music facts and separately proves policy,
manual revision and speaker ownership at every mutation boundary. A decision
does not grant a Sonos lease. No automatic Stop, Clear or resume is implied.
"""

from dataclasses import dataclass
from math import isfinite

from backend.services.mode_volume_policy import compute_mode_volume


@dataclass(frozen=True)
class GameMusicDecision:
    action: str
    game: str | None
    volume: int | None
    generation: int


class GameMusicSession:
    """One synchronous coordinator per player, driven by serialized observations."""

    def __init__(self) -> None:
        self._game: str | None = None
        self._pending: GameMusicDecision | None = None
        self._generation = 0
        self._manual: int | None = None
        self._blocked = False
        self._gaming = False
        self._last_update = -1.0

    def current(self, decision: GameMusicDecision) -> bool:
        """Only the original, unsettled request can authorize its completion."""
        return decision is not None and decision is self._pending

    def complete(self, decision: GameMusicDecision, *, success: bool) -> bool:
        """Consume a verified result once. Never retry an uncertain mutation."""
        if not self.current(decision):
            return False
        self._pending = None
        if success is not True:
            self._blocked = True
            self._game = None
        elif decision.action == "release":
            self._game = None
        else:
            self._game = decision.game
        return True

    def _request(self, action, game, volume=None):
        pending = self._pending
        if pending and (pending.action, pending.game, pending.volume) == (action, game, volume):
            return self._hold()
        self._generation += 1
        self._pending = GameMusicDecision(action, game, volume, self._generation)
        return self._pending

    def _hold(self):
        return GameMusicDecision("hold", self._game, None, self._generation)

    def _interrupt(self):
        if self._blocked:
            return self._hold()
        self._blocked = True
        self._generation += 1
        previous = self._game
        self._game = self._pending = None
        return GameMusicDecision("interrupt", previous, None, self._generation)

    def update(
        self, *, now: float, gaming: bool, game: str | None, allowed: bool,
        speaker: str, manual_revision: int, volume: int, period: str,
    ) -> GameMusicDecision:
        """Observe an event or poll, including loss of eligibility.

        'neutral' requires a free, stopped and empty source. 'owned' means
        exact lease and playing fingerprint. 'ended' additionally requires
        positive proof of natural completion, never STOPPED by itself.
        'interrupt' retires authority without device commands. 'release' is
        clean handback only for the still-owned source. No extra stale grace.
        """
        if not isfinite(now) or now < self._last_update:
            return self._interrupt()
        self._last_update = now
        if type(manual_revision) is not int or manual_revision < 0:
            return self._interrupt()
        if type(gaming) is not bool:
            return self._interrupt()
        # Keep the manual fence through a pending clean handback. Only a
        # settled exit can admit a later session with a new manual revision.
        if not self._gaming and self._pending is None:
            self._manual = None
            self._blocked = False
        self._gaming = gaming
        if self._blocked:
            return self._hold()
        changed = self._manual is not None and self._manual != manual_revision
        self._manual = manual_revision

        if changed or allowed is not True or speaker in ("paused", "stopped", "external"):
            if gaming or self._game or self._pending:
                return self._interrupt()
            return self._hold()

        if not gaming or game not in ("league_of_legends", "rust", "valheim"):
            if self._game:
                if speaker not in ("owned", "ended"):
                    return self._interrupt()
                return self._request("release", self._game)
            self._pending = None
            return self._hold()

        if (type(volume) is not int or not 0 < volume <= 100
                or period not in ("day", "evening", "night", "late_night")):
            return self._interrupt()

        ceiling = compute_mode_volume(
            "gaming", time_period=period, current_volume=volume, dnd=False,
        ).target
        target = min(volume, ceiling, {"night": 12, "late_night": 8}.get(period, 100))
        if self._game is None:
            if speaker == "neutral":
                return self._request("start", game, target)
            if speaker == "unknown" and self._pending is None:
                return self._hold()
            return self._interrupt()

        if speaker not in ("owned", "ended"):
            return self._interrupt()
        if game != self._game:
            return self._request("switch", game, target)
        if speaker == "ended":
            return self._request("continue", game, target)
        if target < volume:
            return self._request("adjust", game, target)
        self._pending = None
        return self._hold()
