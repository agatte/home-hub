"""
Apartment Logbook routes — list/read/regenerate the nightly journal entries.

The entries and summary reads retain their existing access. Time Machine
requires a direct, same-origin owner session.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request

from fastapi.responses import JSONResponse

from backend.api._guards import parse_entry_date
from backend.api.auth import TUNNEL_ORIGIN_HEADER, require_api_key
from backend.api.owner_session import valid_same_origin_owner_read
from backend.services.automation_constants import MODE_PRIORITY
from backend.services.desk_monitor import desk_reason
from backend.services.journal_history import read_history, TZ

logger = logging.getLogger("home_hub.journal")

router = APIRouter(prefix="/api/journal", tags=["journal"])


_PRIVATE = {
    "Cache-Control": "private, no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}


def _owner_read(request: Request) -> bool:
    return (
        TUNNEL_ORIGIN_HEADER not in request.headers
        and request.headers.get("sec-fetch-mode") == "same-origin"
        and request.headers.get("sec-fetch-dest") == "empty"
        and valid_same_origin_owner_read(request)
    )


def _history_window(entry_date: str, request: Request) -> tuple[date, datetime]:
    if not _owner_read(request):
        raise HTTPException(403, "Owner access required", headers=_PRIVATE)
    now = datetime.now(timezone.utc)
    today = now.astimezone(TZ).date()
    try:
        day = date.fromisoformat(entry_date)
    except ValueError:
        day = None
    if not day or day.isoformat() != entry_date or not today - timedelta(days=6) <= day <= today:
        raise HTTPException(400, "Choose a recent Journal date", headers=_PRIVATE)
    return day, now


@router.get("/history/{entry_date}")
async def history(entry_date: str, request: Request) -> JSONResponse:
    day, now = _history_window(entry_date, request)
    result = await read_history(day, now)
    # A lock can complete while the two bounded database reads are in flight.
    if not _owner_read(request):
        raise HTTPException(403, "Owner access required", headers=_PRIVATE)
    return JSONResponse(result, headers=_PRIVATE)


_DESK_WINDOW = timedelta(seconds=12)
_MODES = {*MODE_PRIORITY, "general", "away", "relax", "morning", "winding_down"}
_REASONS = {
    "processing", "accepted_or_unchanged", "guard_or_bridge", "non_authoritative_source",
    "no_palette", "no_desk_media", "activity_mismatch", "foreground_mismatch",
    "gradient_not_admitted", "protected", "interrupted",
}


def _utc_instant(value: str) -> datetime:
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00)", value,
    ):
        raise ValueError
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _desk_sample(row: dict, start: datetime, end: datetime) -> dict:
    """Only the selected display fields. Never pass through an entire monitor payload."""
    captured = _utc_instant(row["captured_at"])
    if not start <= captured < end:
        raise ValueError

    def tag(value, allowed):
        return value if isinstance(value, str) and value in allowed else None

    def colors(values, minimum):
        if (isinstance(values, list) and minimum <= len(values) <= 5
                and all(isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v) for v in values)):
            return values
        return []

    def number(value, maximum):
        return value if type(value) in (int, float) and 0 <= value <= maximum else None

    def lamp(data, *, gradient=False):
        if data.get("available") is not True or type(data.get("on")) is not bool:
            return None
        native_fire = gradient and data["on"] and data.get("effect") == "fire"
        ct = None if native_fire else data.get("ct")
        return {
            "on": data["on"], "brightness": number(data.get("brightness"), 100),
            "ct": ct if type(ct) is int and 153 <= ct <= 500 else None,
            "points": colors(data.get("points"), 1) if data["on"] and ct is None and not native_fire else [],
            **({"effect": "fire"} if native_fire else {}),
        }

    room, desk, screen, hue = (row[key] for key in ("room", "desk", "screen", "hue"))
    desktop = row.get("desktop") or {}
    desktop_age = number(desktop.get("age_s"), 86400)
    desktop_fresh = desktop.get("fresh") is True and desktop_age is not None
    foreground = tag(desktop.get("foreground"), {"game", "media", "browser", "dev", "other", "none"})
    game = tag(desktop.get("game"), {"league_of_legends", "valheim", "rust"})
    qualified = desk.get("qualified")
    frame_age = number(screen.get("age_s"), 86400)
    hue_age = number(hue.get("age_s"), 86400)
    frame_fresh = screen.get("fresh") is True and frame_age is not None
    observed = _utc_instant(hue["observed_at"]) if hue.get("observed_at") else None
    hue_fresh = (hue.get("fresh") is True and hue_age is not None
                 and observed is not None and observed <= captured)
    return {
        "captured_at": captured.isoformat(),
        "room": {
            "mode": tag(room.get("mode"), _MODES),
            "source": tag(room.get("source"), {
                "process", "manual", "ambient", "time", "time_of_day", "camera", "fusion", "schedule",
            }),
        },
        "desk": {
            "qualified": qualified if type(qualified) is bool else None,
            "reason": desk_reason(qualified, desk.get("reason")),
            "mode": tag(desk.get("mode"), _MODES) if qualified is True else None,
        },
        "desktop": {
            "fresh": desktop_fresh, "age_s": desktop_age,
            "foreground": foreground if desktop_fresh else None,
            "game": game if desktop_fresh and foreground == "game" else None,
            "pending": tag(desktop.get("pending"), _MODES) if desktop_fresh else None,
            "committed": tag(desktop.get("committed"), _MODES) if desktop_fresh else None,
        },
        "screen": {
            "fresh": frame_fresh, "age_s": frame_age,
            "activity": tag(screen.get("activity"), {"gaming", "watching"}) if frame_fresh else None,
            "target": tag(screen.get("target"), _MODES) if frame_fresh else None,
            "outcome": tag(screen.get("outcome"), {"pending", "accepted", "skipped", "unconfirmed"}) if frame_fresh else None,
            "reason": tag(screen.get("reason"), _REASONS) if frame_fresh else None,
            "swatches": colors(screen.get("swatches"), 2) if frame_fresh else [],
        },
        "hue": {
            "fresh": hue_fresh, "age_s": hue_age,
            "observed_at": observed.isoformat() if hue_fresh else None,
            **{key: lamp(hue.get(key) or {}, gradient=key == "gradient") if hue_fresh else None
               for key in ("shade", "glass", "gradient")},
        },
    }


@router.get("/history/{entry_date}/desk")
async def desk_history(entry_date: str, request: Request, at: str = "") -> JSONResponse:
    day, now = _history_window(entry_date, request)
    try:
        cursor = _utc_instant(at)
        if cursor > now or cursor.astimezone(TZ).date() != day:
            raise ValueError
    except (ValueError, OverflowError):
        raise HTTPException(400, "Choose an instant on this Journal day", headers=_PRIVATE) from None

    recorder = getattr(request.app.state, "desk_history", None)
    unavailable = HTTPException(503, "Desk history unavailable", headers=_PRIVATE)
    if recorder is None:
        raise unavailable
    # The recorder uses a half-open range and returns the newest 'limit' samples.
    start = max(cursor - _DESK_WINDOW, datetime.combine(day, time.min, tzinfo=TZ).astimezone(timezone.utc))
    end = cursor + timedelta(microseconds=1)
    try:
        rows = await recorder.history(start, end, 1)
        if not isinstance(rows, list) or len(rows) > 1:
            raise ValueError
        sample = _desk_sample(rows[0], start, end) if rows else None
    except Exception:
        # Includes holds and unavailable storage. Never expose recorder details.
        raise unavailable from None
    if not _owner_read(request):
        raise HTTPException(403, "Owner access required", headers=_PRIVATE)
    if getattr(request.app.state, "desk_history", None) is not recorder:
        raise unavailable
    return JSONResponse({"at": at, "sample": sample}, headers=_PRIVATE)


@router.get("/entries")
async def list_entries(request: Request) -> dict:
    """List all journal files, newest-first."""
    journal = getattr(request.app.state, "journal_service", None)
    if not journal:
        raise HTTPException(status_code=503, detail="Journal service not initialized")
    return {"entries": journal.list_entries()}


@router.get("/{entry_date}")
async def read_entry(entry_date: str, request: Request) -> dict:
    """Return raw markdown for a specific date (YYYY-MM-DD)."""
    journal = getattr(request.app.state, "journal_service", None)
    if not journal:
        raise HTTPException(status_code=503, detail="Journal service not initialized")
    d = parse_entry_date(entry_date)
    content = journal.read_entry(d)
    if content is None:
        raise HTTPException(status_code=404, detail=f"No entry for {entry_date}")
    return {"date": d.isoformat(), "markdown": content}


@router.post("/generate/{entry_date}", dependencies=[Depends(require_api_key)])
async def generate_entry(entry_date: str, request: Request) -> dict:
    """Force-regenerate the entry for a specific date (overwrites)."""
    journal = getattr(request.app.state, "journal_service", None)
    if not journal:
        raise HTTPException(status_code=503, detail="Journal service not initialized")
    d = parse_entry_date(entry_date)
    path = await journal.generate_for_date(d)
    return {
        "status": "ok",
        "date": d.isoformat(),
        "path": str(path),
    }
