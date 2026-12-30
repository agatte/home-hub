"""View-only, short-lived subscription for a directly signed-in owner."""

import asyncio
from ipaddress import IPv4Address, IPv4Network
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from backend.api import owner_session
from backend.api.auth import TUNNEL_ORIGIN_HEADER
from backend.api.routes import host
from backend.config import settings

router = APIRouter(prefix="/api/owner", include_in_schema=False)
_HEADERS = {
    "Cache-Control": "private, no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}
_LAN = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
_IDLE = 5.0
_CHECK = 0.5
_TIMEOUT = 4.0


def _owner(request: Request) -> str:
    headers = request.headers
    if (
        TUNNEL_ORIGIN_HEADER in headers
        or headers.getlist("sec-fetch-site") != ["same-origin"]
        or headers.getlist("sec-fetch-mode") != ["same-origin"]
        or headers.getlist("sec-fetch-dest") != ["empty"]
        or len(headers.getlist("origin")) > 1
        or len(headers.getlist("host")) != 1
        or not owner_session.valid_same_origin_owner_read(request)
    ):
        raise HTTPException(404, "Not Found", headers=_HEADERS)
    return request.cookies[owner_session.COOKIE]


def _allowed(state, engine, revision) -> bool:
    try:
        return (
            state.bootstrap_ready is True
            and state.automation is engine
            and type(revision) is int and engine._mode_transition_revision == revision
            and engine.house_state == "home"
            and engine.current_mode in ("idle", "working", "gaming", "watching", "relax", "social", "cooking")
            and state.away_manager.away is False
            and engine.host_return_hold_active is False
            and getattr(state, "travel_armed", False) is False
            and not host.STATE_FILE.exists()
            and not host.RETURNING_HOME_STATE_FILE.exists()
        )
    except (AttributeError, OSError, ValueError):
        return False


def _new_reader(address):
    from backend.services.presence_lite import LiteReader

    return LiteReader(address)


class _View:
    """One app-local stream. It never publishes observations to automation."""

    def __init__(self, state, engine, revision, address):
        self.state = state
        self.engine = engine
        self.revision = revision
        self.address = address
        self.reader = _new_reader(address)
        self.viewers = {}
        self.pending = None
        self.closing = None
        self.watch = asyncio.create_task(self._watch())

    def active(self):
        now = time.monotonic()
        # Only a live, already authenticated session can extend this view.
        # A revoked cookie must not cause the guard to reopen session storage.
        self.viewers = {
            token: until for token, until in self.viewers.items()
            if now < until and now < owner_session._sessions.get(token, 0)
        }
        return (
            self.closing is None and bool(self.viewers) and self.state.lite_view is self
            and settings.PRESENCE_LITE_HOST == self.address
            and _allowed(self.state, self.engine, self.revision)
        )

    async def _watch(self):
        while self.active():
            await asyncio.sleep(_CHECK)
        await self.close()

    async def close(self):
        if self.state.lite_view is not self:
            return
        if self.closing is None:
            self.viewers.clear()
            if self.watch is not asyncio.current_task():
                self.watch.cancel()
            if self.pending is not None:
                self.pending.cancel()
            self.closing = asyncio.create_task(self._disconnect())
        await asyncio.shield(self.closing)

    async def _disconnect(self):
        try:
            await self.reader.close()
        finally:
            self.state.lite_view = None

    async def snapshot(self, token):
        self.viewers[token] = time.monotonic() + _IDLE
        if self.pending is None or self.pending.done():
            self.pending = asyncio.create_task(self._read())
        try:
            return await asyncio.shield(self.pending)
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                self.viewers.pop(token, None)
                raise
            return {"status": "paused"}

    async def _read(self):
        if not self.active():
            return {"status": "paused"}
        try:
            async with asyncio.timeout(_TIMEOUT):
                return await self.reader.snapshot()
        except Exception:
            # No exception text, sensor identifiers or previous good reading.
            return {"status": "offline"}


async def close_view(state):
    view = getattr(state, "lite_view", None)
    if view is not None:
        await view.close()


@router.get("/presence-lite")
async def presence_lite(request: Request):
    token = _owner(request)
    state = request.app.state
    address = settings.PRESENCE_LITE_HOST
    engine = getattr(state, "automation", None)
    revision = getattr(engine, "_mode_transition_revision", None)
    view = getattr(state, "lite_view", None)
    if view is not None and not view.active():
        await view.close()
        return JSONResponse({"status": "paused"}, headers=_HEADERS)
    if not address:
        return JSONResponse({"status": "disabled"}, headers=_HEADERS)
    if not _allowed(state, engine, revision):
        return JSONResponse({"status": "paused"}, headers=_HEADERS)
    try:
        if view is None:
            ip = IPv4Address(address)
            if not any(ip in network for network in _LAN):
                return JSONResponse({"status": "disabled"}, headers=_HEADERS)
            state.lite_view = view = _View(state, engine, revision, address)
    except Exception:
        return JSONResponse({"status": "offline"}, headers=_HEADERS)
    result = await view.snapshot(token)
    try:
        _owner(request)
    finally:
        if not view.active():
            await view.close()
    if not view.active():
        return JSONResponse({"status": "paused"}, headers=_HEADERS)
    if result.get("status") == "offline":
        await view.close()
    return JSONResponse(result, headers=_HEADERS)
