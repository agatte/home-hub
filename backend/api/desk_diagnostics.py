"""Dedicated read-only access to the sanitized Desk diagnostics."""

from __future__ import annotations

import hashlib
import ipaddress
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from backend.api.auth import TUNNEL_ORIGIN_HEADER
from backend.api.routes import host
from backend.config import settings

router = APIRouter(prefix="/api/diagnostics/desk", include_in_schema=False)
_HEADERS = {
    "Cache-Control": "private, no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}
_NON_DIRECT_HEADERS = {
    TUNNEL_ORIGIN_HEADER.lower(), "forwarded", "x-forwarded-for", "x-forwarded-host",
    "x-forwarded-port", "x-forwarded-proto", "x-real-ip", "cf-connecting-ip",
    "cf-visitor", "via", "origin",
}
_RETENTION_DAYS = 7
_MAX_ITEMS = 720


def _error(status: int, message: str) -> HTTPException:
    return HTTPException(status, message, headers=_HEADERS)


def _direct_tls(request: Request) -> bool:
    if (
        request.scope.get("scheme") != "https"
        or not settings.HOME_HUB_SERVER_TLS_CERTFILE
        or not settings.HOME_HUB_SERVER_TLS_KEYFILE
        or any(header in request.headers for header in _NON_DIRECT_HEADERS)
    ):
        return False
    server = request.scope.get("server")
    if not server or server[1] != settings.HOME_HUB_SERVER_TLS_PORT:
        return False
    try:
        listen_ip = ipaddress.ip_address(settings.HOME_HUB_SERVER_TLS_HOST.strip())
        if ipaddress.ip_address(server[0]) != listen_ip:
            return False
    except ValueError:
        return False
    authority = str(listen_ip) if listen_ip.version == 4 else f"[{listen_ip}]"
    if server[1] != 443:
        authority += f":{server[1]}"
    return request.headers.getlist("host") == [authority]


async def _require_access(request: Request) -> None:
    verifier = settings.HOME_HUB_DESK_READ_SHA256
    if not re.fullmatch(r"[0-9a-fA-F]{64}", verifier):
        raise _error(404, "Desk diagnostics unavailable")
    if not _direct_tls(request):
        raise _error(403, "Direct HTTPS required")
    credentials = request.headers.getlist("authorization")
    bearer = (
        re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43})", credentials[0])
        if len(credentials) == 1 else None
    )
    if not bearer or not secrets.compare_digest(
        hashlib.sha256(bearer[1].encode("ascii")).hexdigest(), verifier.lower(),
    ):
        raise _error(401, "Desk diagnostic access required")
    state = request.app.state
    if (
        getattr(state, "travel_armed", False)
        or getattr(getattr(state, "automation", None), "host_return_hold_active", False)
        or host.STATE_FILE.exists()
        or host.RETURNING_HOME_STATE_FILE.exists()
    ):
        raise _error(403, "Desk diagnostics unavailable")


def _window(request: Request) -> tuple[datetime, datetime, int]:
    query = request.query_params
    try:
        if len(query.multi_items()) != len(query) or set(query) - {"start", "end", "limit"}:
            raise ValueError
        start, end = (datetime.fromisoformat(query[key]) for key in ("start", "end"))
        if start.utcoffset() is None or end.utcoffset() is None:
            raise ValueError
        start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
        size = query.get("limit", str(_MAX_ITEMS))
        if not re.fullmatch(r"[0-9]{1,3}", size):
            raise ValueError
        limit = int(size)
        if not 1 <= limit <= _MAX_ITEMS or not timedelta(0) < end - start <= timedelta(days=_RETENTION_DAYS):
            raise ValueError
    except (KeyError, OverflowError, ValueError):
        raise _error(422, "Use an explicit timezone, a window up to seven days and limit 1–720") from None
    return start, end, limit


async def _read(request: Request, read):
    state = request.app.state
    history = getattr(state, "desk_history", None)
    if history is None:
        raise _error(503, "Desk diagnostics unavailable")

    from backend.services.desk_history import DeskHistoryUnavailable

    try:
        result = await read(history)
    except DeskHistoryUnavailable:
        raise _error(503, "Desk diagnostics unavailable") from None
    await _require_access(request)
    if getattr(state, "desk_history", None) is not history:
        raise _error(503, "Desk diagnostics unavailable")
    return result


@router.get("/live", dependencies=[Depends(_require_access)])
async def live(request: Request) -> JSONResponse:
    """Return the shared #722 snapshot, including freshness and unknowns."""
    if request.query_params:
        raise _error(422, "Live diagnostics takes no query parameters")
    snapshot = await _read(request, lambda service: service.sample(request.app.state))
    return JSONResponse(snapshot, headers=_HEADERS)


@router.get("/history", dependencies=[Depends(_require_access)])
async def history(request: Request) -> JSONResponse:
    """Return the newest bounded sanitized snapshots in ascending order."""
    start, end, limit = _window(request)
    snapshots = await _read(request, lambda service: service.history(start, end, limit))
    return JSONResponse(
        {
            "snapshots": snapshots,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "limit": limit,
            "limit_reached": len(snapshots) == limit,
            "cadence_seconds": 5,
            "gap_after_seconds": 12,
            "retention_days": _RETENTION_DAYS,
        },
        headers=_HEADERS,
    )
