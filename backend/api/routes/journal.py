"""
Apartment Logbook routes — list/read/regenerate the nightly journal entries.

The entries and summary reads retain their existing access. Time Machine
requires a direct, same-origin owner session.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request

from fastapi.responses import JSONResponse

from backend.api.auth import TUNNEL_ORIGIN_HEADER, require_api_key
from backend.api.owner_session import valid_same_origin_owner_read
from backend.services.journal_history import read_history, TZ

logger = logging.getLogger("home_hub.journal")

router = APIRouter(prefix="/api/journal", tags=["journal"])


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid date '{value}' — expected YYYY-MM-DD",
        )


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


@router.get("/history/{entry_date}")
async def history(entry_date: str, request: Request) -> JSONResponse:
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
    result = await read_history(day, now)
    # A lock can complete while the two bounded database reads are in flight.
    if not _owner_read(request):
        raise HTTPException(403, "Owner access required", headers=_PRIVATE)
    return JSONResponse(result, headers=_PRIVATE)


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
    d = _parse_date(entry_date)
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
    d = _parse_date(entry_date)
    path = await journal.generate_for_date(d)
    return {
        "status": "ok",
        "date": d.isoformat(),
        "path": str(path),
    }
