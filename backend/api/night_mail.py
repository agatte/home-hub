"""One private, versioned travel bag for the direct HomeHub owner."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import stat
from contextlib import asynccontextmanager

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from backend.api import owner_session
from backend.api.auth import TUNNEL_ORIGIN_HEADER, require_direct_owner
from backend.paths import DATA_DIR

_DB = DATA_DIR / "night_mail.sqlite3"
_LIMIT = 48_000
_MAX_REVISION = 2**53 - 1  # JS Number.MAX_SAFE_INTEGER
_PRIVATE = {
    "Cache-Control": "private, no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def _error(status: int) -> HTTPException:
    return HTTPException(status, "Night Mail unavailable", headers=_PRIVATE)


async def _owner(request: Request) -> None:
    headers = request.headers
    if (
        TUNNEL_ORIGIN_HEADER in headers
        or headers.getlist("sec-fetch-site") != ["same-origin"]
        or headers.getlist("sec-fetch-mode") != ["same-origin"]
        or headers.getlist("sec-fetch-dest") != ["empty"]
        or len(headers.getlist("origin")) > 1
        or len(headers.getlist("host")) != 1
    ):
        raise _error(403)
    if request.method == "GET":
        if not owner_session.valid_same_origin_owner_read(request):
            raise _error(403)
    else:
        try:
            await require_direct_owner(request)
        except HTTPException:
            raise _error(403) from None


router = APIRouter(
    prefix="/api/owner", dependencies=[Depends(_owner)], tags=["owner"], include_in_schema=False
)

# post/satchel.js pack() emits ASCII in this order. Never store form fields, a
# CSV, a sky table or an arbitrary save string. Atlas lookup stays in inspectBag.
_FIELDS = ("edition", "cards", "finds", "ticket", "visits", "samples")
_PLACES = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV "
    "NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY"
).split()
# The six fictional sample stops in post/listening.js, separate from actual visits.
_SAMPLES = {5363000, 667000, 820000, 1714000, 4513330, 2360545}
_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _check(ok: bool) -> None:
    if not ok:
        raise ValueError


def _card_site(code: str) -> int:
    """Check the LP1 wire framing, padding and CRC from post/code.js."""
    _check(isinstance(code, str) and 19 <= len(code) <= 39)
    text = code[4:].replace("-", "")
    _check(13 <= len(text) <= 30)
    _check(code == "LP1-" + "-".join(text[i:i + 5] for i in range(0, len(text), 5)))
    bits = "".join(f"{_ALPHABET.index(c):05b}" for c in text)
    channel = int(bits[:3], 2)
    site = int(bits[3:26], 2)
    _check(channel < 6 and site > 0 and int(bits[26:42], 2) <= 47482)
    # A rail rhythm occupies 1–8 bits. All other channels have a fixed width.
    width = (77, 134, 134, 47 + int(bits[43:46], 2), 99, 127)[channel]
    _check(bits[width:-16] == "0" * (-(width + 16) % 5))
    _check(len(bits) >= width + 16)
    crc = 0xFFFF
    for bit in "1010001110" + bits:
        feedback = (crc >> 15) ^ int(bit)
        crc = ((crc << 1) & 0xFFFF) ^ (0x1021 if feedback else 0)
    _check(crc == 0)
    return site


def _marks(marks: list, sites: set[int]) -> None:
    _check(isinstance(marks, list) and len(marks) <= len(sites))
    left = sites.copy()
    for item in marks:
        _check(isinstance(item, list) and len(item) == 2)
        site, tag = item
        _check(type(site) is int and site in left)
        _check(isinstance(tag, str) and re.fullmatch("[0-9a-f]{8}", tag) is not None)
        left.remove(site)


def _bag(value: dict) -> dict:
    _check(isinstance(value, dict) and value.keys() == {*_FIELDS, "check"})
    _check(value["edition"] == "Night Mail Bag 1")
    cards, finds, ticket = value["cards"], value["finds"], value["ticket"]
    _check(isinstance(cards, list) and len(cards) <= 500)
    sites = {_card_site(card) for card in cards}
    _check(len(set(cards)) == len(cards))
    _check(isinstance(finds, list) and len(finds) <= len(_PLACES))
    _check([place for place in _PLACES if place in finds] == finds)
    _check(isinstance(ticket, str) and re.fullmatch(r"[0-9]{4}( [0-9]{4}){4}", ticket) is not None)
    digits = ticket.replace(" ", "")
    _check(all(int(digits[i:i + 2]) <= 64 for i in range(0, 18, 2)))
    _check(int("1" + digits[:18]) % 97 == int(digits[18:]))
    _marks(value["visits"], sites)
    _marks(value["samples"], _SAMPLES)
    bag = {k: value[k] for k in _FIELDS}
    # Copying check only. Authentication is independent of all bag fields.
    tag = 2166136261
    for byte in _encode(bag):
        tag = ((tag ^ byte) * 16777619) & 0xFFFFFFFF
    _check(value["check"] == f"{tag:08x}")
    return {**bag, "check": value["check"]}


def _encode(value: dict) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode("ascii")


def _unique(pairs: list) -> dict:
    obj = dict(pairs)
    _check(len(obj) == len(pairs))
    return obj


def _parse(payload: bytearray) -> tuple[int, bytes]:
    data = json.loads(payload.decode("utf-8"), object_pairs_hook=_unique)
    _check(isinstance(data, dict) and data.keys() == {"revision", "bag"})
    revision = data["revision"]
    _check(type(revision) is int and 0 <= revision < _MAX_REVISION)
    return revision, _encode(_bag(data["bag"]))


async def _read_body(request: Request) -> tuple[int, bytes]:
    # Authorize before streaming and keep private input out of FastAPI 422s.
    media = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media != "application/json" or "content-encoding" in request.headers:
        raise _error(400)
    data = bytearray()
    try:
        async for chunk in request.stream():
            if len(data) + len(chunk) > _LIMIT:
                raise _error(413)
            data.extend(chunk)
        return await run_in_threadpool(_parse, data)
    except (ValueError, RecursionError, ClientDisconnect):
        raise _error(400) from None


def _prepare() -> None:
    _DB.parent.mkdir(parents=True, exist_ok=True)
    # Never independently open/close an existing SQLite file. On POSIX that
    # can release another connection's process-wide file locks.
    try:
        _DB.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        info = _DB.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise OSError
        if os.name == "posix" and stat.S_IMODE(info.st_mode) != 0o600:
            _DB.chmod(0o600)


@asynccontextmanager
async def _store():
    try:
        await run_in_threadpool(_prepare)
        async with aiosqlite.connect(_DB, timeout=1) as db:
            await db.execute("PRAGMA trusted_schema = OFF")
            await db.execute(
                "CREATE TABLE IF NOT EXISTS night_mail ("
                "slot INTEGER PRIMARY KEY CHECK(slot = 1), "
                "revision INTEGER NOT NULL CHECK(revision > 0), "
                "bag BLOB NOT NULL CHECK(length(bag) <= 48000))"
            )
            yield db
    except (sqlite3.Error, OSError, ValueError, RecursionError):
        # An unreadable store is never an empty book. Never echo or log its contents.
        raise _error(503) from None


def _decode(raw: bytes) -> dict:
    _check(type(raw) is bytes and len(raw) <= _LIMIT)
    return _bag(json.loads(raw.decode("ascii"), object_pairs_hook=_unique))


async def _current(db) -> tuple[int, dict | None]:
    async with db.execute("SELECT revision, bag FROM night_mail WHERE slot = 1") as cursor:
        row = await cursor.fetchone()
    if row is None:
        return 0, None
    revision, raw = row
    _check(type(revision) is int and 1 <= revision <= _MAX_REVISION)
    return revision, await run_in_threadpool(_decode, raw)


@router.get("/night-mail")
async def load(request: Request) -> JSONResponse:
    async with _store() as db:
        revision, bag = await _current(db)
    await _owner(request)
    return JSONResponse({"revision": revision, "bag": bag}, headers=_PRIVATE)


@router.put("/night-mail")
async def save(request: Request) -> JSONResponse:
    expected, payload = await _read_body(request)
    await _owner(request)
    async with _store() as db:
        await db.execute("BEGIN IMMEDIATE")
        revision, _ = await _current(db)
        if revision != expected:
            await _owner(request)
            raise _error(409)
        # A memoryview keeps the contents out of aiosqlite's DEBUG parameter repr.
        await db.execute(
            "INSERT OR REPLACE INTO night_mail(slot, revision, bag) VALUES(1, ?, ?)",
            (revision + 1, memoryview(payload)),
        )
        # Share logout's barrier only for the final admission and commit. Closing
        # without committing rolls back a revoked save, including initial creation.
        async with owner_session._wss_read_lock:
            await _owner(request)
            await db.commit()
    return JSONResponse({"revision": revision + 1}, headers=_PRIVATE)
