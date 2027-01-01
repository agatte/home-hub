"""Night Mail uses the existing direct owner session. The PC can only submit its itinerary snapshot."""

import json
import sqlite3
import threading
from contextlib import asynccontextmanager

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from backend.api.auth import TUNNEL_ORIGIN_HEADER, require_explicit_api_key
from backend.api.night_mail import _owner, _PRIVATE
from backend.paths import DATA_DIR
from backend.services.night_mail import library
from backend.services.night_mail.book import Book, atlas

_ROOT = DATA_DIR / "night-mail"
_gate = threading.Lock()
_ACTIONS = frozenset(
    "open check touch save health listen stop report review keep signals media export import passes watch outlook skip".split()
)


def _book(app):
    with _gate:
        if getattr(app.state, "night_mail_book", None) is None:
            app.state.night_mail_book = Book(_ROOT)
        return app.state.night_mail_book


@asynccontextmanager
async def lifespan(app):
    try:
        yield
    finally:
        book = getattr(app.state, "night_mail_book", None)
        if book is not None:
            app.state.night_mail_book = None
            await run_in_threadpool(book.close)


router = APIRouter(prefix="/api/night-mail", include_in_schema=False, lifespan=lifespan)


def _error(status, message="Night Mail unavailable"):
    return JSONResponse({"error": message}, status_code=status, headers=_PRIVATE)


@router.get("/atlas")
async def charts(request: Request):
    await _owner(request)
    return JSONResponse(await run_in_threadpool(atlas), headers=_PRIVATE)


async def _authorize(request, action):
    headers = request.headers
    if action != "sync":
        if action not in _ACTIONS or headers.getlist("x-night-mail") != ["window-2"]:
            raise HTTPException(403)
        await _owner(request)
        return
    if (
        headers.getlist("x-night-mail") != ["desktop-1"]
        or request.scope["scheme"] != "https"
        or len(headers.getlist("x-api-key")) != 1
        or any(
            k in headers
            for k in (
                TUNNEL_ORIGIN_HEADER,
                "origin",
                "cookie",
                "sec-fetch-site",
                "forwarded",
                "x-forwarded-for",
                "x-forwarded-host",
                "x-forwarded-proto",
                "x-real-ip",
            )
        )
    ):
        raise HTTPException(403)
    await require_explicit_api_key(request, headers.get("x-api-key"), None)


def _execute(app, action, raw):
    body = json.loads(raw)
    library.require(isinstance(body, dict))
    result = _book(app).dispatch(action, body)
    if action == "open":
        result["fieldMode"] = getattr(app.state, "field_mode", False)
    return result


@router.post("/{action}")
async def command(action: str, request: Request):
    try:
        await _authorize(request, action)
    except HTTPException:
        return _error(403)
    if request.headers.get("content-type", "").split(";")[0].lower() != "application/json":
        return _error(415)
    cap = {"sync": 2100000, "save": 1100000, "import": 4200000, "keep": 740000}.get(action, 4096)
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > cap:
            return _error(413)
        raw.extend(chunk)
    try:
        # A slow upload can outlive the browser session.
        if action != "sync":
            try:
                await _owner(request)
            except HTTPException:
                return _error(403)
        result = await run_in_threadpool(_execute, request.app, action, raw)
        if isinstance(result, bytes):
            return Response(result, media_type="application/octet-stream", headers=_PRIVATE)
        return JSONResponse(result, headers=_PRIVATE)
    except library.Conflict:
        return _error(409, "Progress or the recording changed. Reopen the saved book.")
    except library.Invalid as exc:
        return _error(422, str(exc))
    except (
        KeyError,
        ValueError,
        TypeError,
        OverflowError,
        AttributeError,
        RecursionError,
        IndexError,
    ):
        return _error(422, "Check the dates or recording and try again.")
    except (OSError, sqlite3.Error):
        return _error(503, "Cannot access the saved book. Check storage on the Latitude.")
