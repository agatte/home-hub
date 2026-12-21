"""Opt-in, private Desk observations. Independent of lighting control and the main DB."""

import asyncio
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event

from backend.paths import DATA_DIR
from backend.services import desk_monitor

_INTERVAL = 5
_RETENTION = timedelta(days=7)
_MAX_ROWS = int(_RETENTION.total_seconds() / _INTERVAL)
_GAMES = {"league_of_legends", "rust", "valheim"}
_OUTCOMES = {"pending", "accepted", "unconfirmed", "skipped"}
_REASONS = {
    "processing", "accepted_or_unchanged", "guard_or_bridge", "non_authoritative_source",
    "no_palette", "no_desk_media", "activity_mismatch", "foreground_mismatch",
    "gradient_not_admitted", "interrupted", "protected",
}


class DeskHistoryUnavailable(Exception):
    """Lifecycle guard or unavailable data source. Never expose internal errors."""


def _now():
    return datetime.now(timezone.utc)


def _stamp(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Expected an aware datetime")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _colors(points):
    if (isinstance(points, list) and len(points) <= 5
            and all(isinstance(p, str) and re.fullmatch(r"#[a-fA-F0-9]{6}", p) for p in points)):
        return points
    return []


def _age(value):
    return value if type(value) in (int, float) and -1e12 < value < 1e12 else None


def _lamp(row, *, gradient=False):
    on, level, ct = row.get("on"), row.get("brightness"), row.get("ct")
    if (row.get("available") is not True or type(on) is not bool
            or type(level) not in (int, float) or not 0 <= level <= 100):
        return {"available": False, "on": None, "brightness": None, "ct": None, "points": []}
    return {
        "available": True, "on": on, "brightness": level,
        "ct": ct if type(ct) is int and 153 <= ct <= 500 else None,
        "points": _colors(row.get("points")),
        **({"effect": row["effect"]} if gradient and row.get("effect") in ("fire", "no_effect") else {}),
    }


def _project(data):
    """Explicit on both sides of storage. New monitor fields are private by default."""
    kind, modes = desk_monitor._category, desk_monitor._MODES
    room, desk = data["room"], data["desk"]
    pc, screen, hue = data["desktop"], data["screen"], data["hue"]
    game = pc.get("game") if pc["fresh"] is True and pc["foreground"] == "game" else None
    observed = hue["observed_at"]
    return {
        "room": {"mode": kind(room["mode"], modes),
                 "source": kind(room["source"], desk_monitor._SOURCES | {"schedule"})},
        "desk": {"mode": kind(desk["mode"], modes),
                 "qualified": desk["qualified"] if type(desk["qualified"]) is bool else None,
                 "reason": desk_monitor.desk_reason(desk["qualified"], desk.get("reason"))},
        "desktop": {
            "candidate": kind(pc["candidate"], modes),
            "pending": kind(pc["pending"], modes),
            "committed": kind(pc["committed"], modes),
            "foreground": kind(pc["foreground"], desk_monitor._FOREGROUND),
            "game": kind(game, _GAMES),
            "pending_age_s": _age(pc["pending_age_s"]),
            "age_s": _age(pc["age_s"]), "fresh": pc["fresh"] is True,
        },
        "screen": {
            "activity": kind(screen["activity"], {"gaming", "watching"}),
            "target": kind(screen["target"], modes),
            "swatches": _colors(screen["swatches"]) if screen["fresh"] is True else [],
            "outcome": kind(screen["outcome"], _OUTCOMES),
            "reason": kind(screen["reason"], _REASONS),
            "age_s": _age(screen["age_s"]), "fresh": screen["fresh"] is True,
        },
        "hue": {
            "observed_at": _stamp(datetime.fromisoformat(observed)) if observed else None,
            "age_s": _age(hue["age_s"]), "fresh": hue["fresh"] is True,
            **{key: _lamp(hue[key], gradient=key == "gradient") for key in ("shade", "glass", "gradient")},
        },
    }


class DeskHistory:
    """One app-local collector, shared with authenticated read-only consumers."""

    def __init__(self, state, *, path: Path | None = None):
        self._state = state
        self._path = path or DATA_DIR / "desk_history.sqlite3"

    def _check(self, engine):
        from backend.api.routes import host

        state = self._state
        if (engine is None or state.automation is not engine
                or getattr(state, "travel_armed", False) is not False
                or engine.host_return_hold_active is not False
                or host.STATE_FILE.exists() or host.RETURNING_HOME_STATE_FILE.exists()):
            raise DeskHistoryUnavailable

    async def sample(self, state) -> dict:
        """Current #722 snapshot only. Share its rate limit, never start a second Hue poll."""
        from backend.api.routes.automation import _desktop_desk_status

        try:
            engine = state.automation
            if state is not self._state:
                raise DeskHistoryUnavailable
            self._check(engine)
            monitor = desk_monitor.monitor_for(state)
            hue = await monitor.read_hue(state)
            self._check(engine)
            presence = getattr(state, "presence", None)
            qualified, reason = _desktop_desk_status(presence)
            payload = _project(monitor.snapshot(engine, qualified, hue, reason))
            return {"captured_at": _stamp(_now()), **payload}
        except Exception:
            raise DeskHistoryUnavailable from None

    @contextmanager
    def _open(self, *, write):
        path = self._path
        if write:
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                path.touch(mode=0o600, exist_ok=False)
            except FileExistsError:
                pass
        elif not path.exists():
            yield None
            return
        uri = path.absolute().as_uri() + ("?mode=rw" if write else "?mode=ro")
        with closing(sqlite3.connect(uri, uri=True, timeout=0.5)) as db:
            yield db

    def _record(self, engine, snapshot, stopped=None):
        """Single short transaction. Expire by UTC age even after a long gap.
        The ring also caps space across restarts, faster sampling and clock changes.
        """
        stamp = snapshot["captured_at"]
        payload = json.dumps(_project(snapshot), separators=(",", ":"), allow_nan=False)
        self._check(engine)
        with self._open(write=True) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS desk_samples (
                    slot INTEGER PRIMARY KEY, seq INTEGER UNIQUE NOT NULL,
                    captured_at TEXT UNIQUE, snapshot TEXT CHECK(length(snapshot) <= 2048)
                )
            """)
            db.execute("""
                UPDATE desk_samples SET captured_at = NULL, snapshot = NULL
                WHERE captured_at < ?
            """, (_stamp(_now() - _RETENTION),))
            seq = db.execute("SELECT COALESCE(MAX(seq), -1) + 1 FROM desk_samples").fetchone()[0]
            db.execute("""
                INSERT INTO desk_samples(slot, seq, captured_at, snapshot)
                SELECT ?, ?, ?, ? WHERE NOT EXISTS (
                    SELECT 1 FROM desk_samples WHERE captured_at = ?
                )
                ON CONFLICT(slot) DO UPDATE SET
                    seq = excluded.seq, captured_at = excluded.captured_at, snapshot = excluded.snapshot
            """, (seq % _MAX_ROWS, seq, stamp, payload, stamp))
            self._check(engine)
            if stopped is not None and stopped.is_set():
                raise DeskHistoryUnavailable

    async def _save(self, engine, snapshot):
        # Cancellation alone does not stop a worker thread. Abort an unfinished
        # transaction and drain it before the lifespan task can finish.
        stopped = Event()
        job = asyncio.create_task(asyncio.to_thread(self._record, engine, snapshot, stopped))
        try:
            await asyncio.shield(job)
        except asyncio.CancelledError:
            stopped.set()
            await asyncio.gather(job, return_exceptions=True)
            raise

    def _read(self, start, end, limit):
        with self._open(write=False) as db:
            if db is None:
                return []
            rows = db.execute("""
                SELECT captured_at, snapshot FROM desk_samples
                WHERE captured_at >= ? AND captured_at < ? ORDER BY captured_at DESC LIMIT ?
            """, (start, end, limit)).fetchall()
        return [{"captured_at": _stamp(datetime.fromisoformat(stamp)), **_project(json.loads(data))}
                for stamp, data in reversed(rows)]

    async def history(self, start: datetime, end: datetime, limit: int) -> list[dict]:
        """Newest matching samples in [start, end), returned in chronological order."""
        start_utc, end_utc = _stamp(start), _stamp(end)
        if type(limit) is not int or not 1 <= limit <= 720 or start_utc > end_utc:
            raise ValueError("Invalid Desk history query")
        try:
            engine = self._state.automation
            self._check(engine)
            now = _now()
            lo = max(start_utc, _stamp(now - _RETENTION))
            hi = min(end_utc, _stamp(now + timedelta(microseconds=1)))
            result = await asyncio.to_thread(self._read, lo, hi, limit) if lo < hi else []
            self._check(engine)
            return result
        except Exception:
            raise DeskHistoryUnavailable from None

    async def run(self, state):
        """Sample start-to-start. Holds and errors leave gaps, never replay missed ticks."""
        loop = asyncio.get_running_loop()
        while True:
            started = loop.time()
            try:
                engine = state.automation
                sample = await self.sample(state)
                await self._save(engine, sample)
            except Exception:
                # Keep the independent sampler alive through holds or store outages.
                pass
            remaining = _INTERVAL - (loop.time() - started)
            await asyncio.sleep(remaining if remaining > 0 else _INTERVAL)
