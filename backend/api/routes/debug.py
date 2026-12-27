"""Debug endpoints — read-only DB access for the home-hub MCP.

Powers the MCP `query_db` and `get_event_summary` tools. Lives behind
``/api/debug/`` so it's grouped with other operational utilities.

Arbitrary SQL requires strict authentication (direct localhost remains trusted).
Two independent layers gate writes:

1. **Engine-level read-only**: the connection is opened with the
   SQLite URI ``file:...?mode=ro``. Every mutation attempt fails at
   the engine with ``SQLITE_READONLY`` regardless of what the SQL
   string contains. This is the load-bearing guarantee.
2. **Statement validator**: rejects anything whose first non-comment
   token isn't ``SELECT`` or ``WITH`` (CTE reads are legitimate). The
   validator is best-effort defense in depth — even if a future change
   widens it, the engine will still refuse to write.
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException

from backend.api.auth import require_api_key_strict
from backend.config import DATA_DIR

router = APIRouter(prefix="/api/debug", tags=["debug"])

DB_PATH = DATA_DIR / "home_hub.db"

# SQLite supports a read-only open via URI mode. Forward slashes work
# on both POSIX and Windows; ``Path.as_posix()`` produces the right
# shape on both.
_RO_URI = f"file:{DB_PATH.as_posix()}?mode=ro"

# Cap how many rows a single /query call returns. Most diagnostic
# queries return a handful; this protects against accidentally
# `SELECT *` on a 100k-row event table from blowing memory.
MAX_QUERY_ROWS = 1000

_LINE_COMMENT_RE = re.compile(r"--[^\n]*")
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_ALLOWED_LEADING_TOKENS = {"SELECT", "WITH"}


def _is_read_only_query(sql: str) -> bool:
    """True if the first non-comment token is SELECT or WITH (CTE).

    Strips line (``--``) and block (``/* */``) comments before
    inspecting the leading token so a query starting with a comment
    isn't rejected. Defense in depth only — the engine connection is
    read-only regardless.
    """
    if not sql or not sql.strip():
        return False
    stripped = _BLOCK_COMMENT_RE.sub(" ", sql)
    stripped = _LINE_COMMENT_RE.sub(" ", stripped).strip()
    if not stripped:
        return False
    first_token = stripped.split(maxsplit=1)[0].upper()
    return first_token in _ALLOWED_LEADING_TOKENS


def _event_bound(instant: datetime) -> str:
    """UTC text for >= and < comparisons on indexed SQLite event columns.

    At whole seconds the shorter prefix includes legacy second-only rows
    at the lower edge and excludes both spellings at the upper edge.
    """
    return instant.replace(tzinfo=None).isoformat(" ")


def _parse_utc(value: str) -> datetime:
    # fromisoformat alone silently discards precision beyond microseconds.
    pattern = r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00)"
    if re.fullmatch(pattern, value):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            pass
    raise HTTPException(400, "Expected UTC timestamps with seconds, up to six fractional digits and Z or +00:00")


class _WindowBindings(dict):
    """sqlite3 ignores extra keys. Check which parameters it actually bound."""

    def __init__(self, start: str, stop: str):
        lo, hi = _parse_utc(start), _parse_utc(stop)
        if lo >= hi:
            raise HTTPException(400, "start_utc must precede stop_utc")
        super().__init__(start_db=_event_bound(lo), stop_db=_event_bound(hi))
        self.unused = set(self)

    def __getitem__(self, key):
        self.unused.discard(key)
        return super().__getitem__(key)


@router.get("/query", dependencies=[Depends(require_api_key_strict)])
async def query(sql: str, start_utc: str | None = None, stop_utc: str | None = None) -> dict[str, Any]:
    """Run a SELECT-only SQL query against the live SQLite DB.

    This arbitrary-query compatibility endpoint is strict-auth only during the
    security migration: localhost still works, but ordinary/private LAN callers
    no longer inherit the broad RFC1918 bypass used by routine HomeHub writes.

    Args:
        sql: A SELECT statement (CTEs starting with WITH are also
            accepted — they're read queries too).
        start_utc: Inclusive UTC instant for the optional :start_db binding.
        stop_utc: Exclusive UTC instant for :stop_db. Supply both or neither.

    Returns:
        ``{"result": [row, ...], "truncated": bool}`` where each row
        is a column-name → value dict. Up to ``MAX_QUERY_ROWS`` are
        returned; larger result sets set ``truncated=True``.

    Raises:
        HTTPException 400 if the query isn't a read query.
    """
    if not _is_read_only_query(sql):
        raise HTTPException(
            status_code=400,
            detail="Only SELECT (or WITH ... SELECT) queries are permitted",
        )

    if (start_utc is None) != (stop_utc is None):
        raise HTTPException(400, "Supply start_utc and stop_utc together")
    window = _WindowBindings(start_utc, stop_utc) if start_utc is not None and stop_utc is not None else None

    async with aiosqlite.connect(_RO_URI, uri=True) as db:
        db.row_factory = aiosqlite.Row
        try:
            async with db.execute(sql, window or ()) as cursor:
                if window and window.unused:
                    raise HTTPException(400, "Use both :start_db and :stop_db in the query")
                # Pull MAX+1 to detect overflow without loading the whole table.
                rows = list(await cursor.fetchmany(MAX_QUERY_ROWS + 1))
        except aiosqlite.Error as e:
            # Bad column / syntax / unknown table → a 400 with the SQLite
            # message, not a bare 500. The MCP query_db wraps this endpoint, so
            # the caller sees "no such column: foo" instead of an opaque 500.
            raise HTTPException(status_code=400, detail=f"SQL error: {e}") from e
        truncated = len(rows) > MAX_QUERY_ROWS
        return {
            "result": [dict(r) for r in rows[:MAX_QUERY_ROWS]],
            "truncated": truncated,
        }


@router.get("/event-summary")
async def event_summary(days: int = 7) -> dict[str, Any]:
    """Aggregate behavioral events over the last N days.

    Returns mode-transition counts, top 5 most-adjusted lights, and
    top 10 most-played Sonos favorites. Used for understanding usage
    patterns and debugging from Claude Code.
    """
    # Match SQLAlchemy's SQLite DateTime text so an indexed comparison
    # includes events later on the cutoff day, down to the microsecond.
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    since = cutoff.strftime("%Y-%m-%d %H:%M:%S.%f")
    result: dict[str, Any] = {
        "days": days,
        "mode_transitions": {},
        "light_adjustments": [],
        "sonos_events": [],
    }

    async with aiosqlite.connect(_RO_URI, uri=True) as db:
        db.row_factory = aiosqlite.Row

        async with db.execute(
            "SELECT mode, COUNT(*) AS count FROM activity_events "
            "WHERE timestamp >= ? GROUP BY mode ORDER BY count DESC",
            (since,),
        ) as cursor:
            result["mode_transitions"] = {
                row["mode"]: row["count"] for row in await cursor.fetchall()
            }

        async with db.execute(
            "SELECT light_name, light_id, COUNT(*) AS count FROM light_adjustments "
            "WHERE timestamp >= ? GROUP BY light_id ORDER BY count DESC LIMIT 5",
            (since,),
        ) as cursor:
            result["light_adjustments"] = [dict(row) for row in await cursor.fetchall()]

        async with db.execute(
            "SELECT favorite_title, event_type, COUNT(*) AS count FROM sonos_playback_events "
            "WHERE timestamp >= ? AND favorite_title IS NOT NULL "
            "GROUP BY favorite_title, event_type ORDER BY count DESC LIMIT 10",
            (since,),
        ) as cursor:
            result["sonos_events"] = [dict(row) for row in await cursor.fetchall()]

    return result
