"""Isolated owner HTTP routes with synthetic sessions and the fictional sample trip."""
import asyncio
import json
import logging
import os
import sqlite3
import stat
import time
from contextlib import closing

import httpx
import pytest
from fastapi import FastAPI

from backend.api import night_mail, owner_session

_URL = "/api/owner/night-mail"
_ORIGIN = "https://example.test"
_HEADERS = {"sec-fetch-mode": "same-origin", "sec-fetch-site": "same-origin",
            "sec-fetch-dest": "empty", "origin": _ORIGIN}
_EMPTY = {"edition": "Night Mail Bag 1", "cards": [], "finds": [],
          "ticket": "0000 0000 0000 0000 0089", "visits": [], "samples": [], "check": "2457715a"}
# Produced with post/satchel.js pack() on the bundled example stops, all six channels.
_SAMPLE = {
    "edition": "Night Mail Bag 1",
    "cards": [
        "LP1-AHTMW-52JHP-4W61W-8PFVZ-ZG92N-0HW73", "LP1-4A5NW-52JSP-4W7W1-178AH-607TT-3AHAC",
        "LP1-GCGCG-52K1P-4QEEG-E5RX3-JZX", "LP1-CT4X8-52K9X-0D5T",
        "LP1-P4VRS-52KHP-4W8H6-61QWJ-G2C4K-SANF", "LP1-140KG-N2KR2-CFJG9-GQBH",
    ],
    "finds": ["DC", "IN", "OH"], "ticket": "0000 0000 0000 0000 0089",
    "visits": [[5363000, "fcf25ea1"]], "samples": [[5363000, "fcf25ea1"]], "check": "170a8105",
}


def _tagged(**changes):
    # Recompute the bag check for malformed fields so the field tests cannot
    # accidentally pass solely because the copying check caught a typo.
    bag = {**_EMPTY, **changes}
    bag.pop("check")
    tag = 2166136261
    for char in json.dumps(bag, separators=(",", ":")):
        tag = ((tag ^ ord(char)) * 16777619) % 2**32
    return {**bag, "check": f"{tag:08x}"}


@pytest.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.setattr(night_mail, "_DB", tmp_path / "data" / "test.sqlite3")
    monkeypatch.setattr(owner_session, "SESSION_DB_PATH", tmp_path / "owner.sqlite3")
    monkeypatch.setattr(owner_session, "_sessions", {"example": time.monotonic() + 300})
    monkeypatch.setattr(owner_session, "_wss_read_lock", asyncio.Lock())
    monkeypatch.setattr(owner_session.settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS", _ORIGIN)
    app = FastAPI()
    app.include_router(owner_session.router)
    app.include_router(night_mail.router)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=_ORIGIN,
        headers=_HEADERS, cookies={owner_session.COOKIE: "example"},
    ) as browser:
        yield browser


def _private(response, status):
    assert response.status_code == status
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["cross-origin-resource-policy"] == "same-origin"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-content-type-options"] == "nosniff"
    if status >= 400:
        assert response.json() == {"detail": "Night Mail unavailable"}


async def test_empty_roundtrip_and_no_progress_in_logs(client, caplog):
    caplog.set_level(logging.DEBUG)
    del client.headers["origin"]  # browsers may omit this for a same-origin GET
    empty = await client.get(_URL)
    _private(empty, 200)
    assert empty.json() == {"revision": 0, "bag": None}
    client.headers["origin"] = _ORIGIN
    saved = await client.put(_URL, json={"revision": 0, "bag": _SAMPLE})
    _private(saved, 200)
    assert saved.json() == {"revision": 1}
    # Another trusted device sees the same owner slot. No per-session copies.
    owner_session._sessions["second"] = time.monotonic() + 300
    client.cookies.set(owner_session.COOKIE, "second")
    current = await client.get(_URL)
    _private(current, 200)
    assert current.json() == {"revision": 1, "bag": _SAMPLE}
    assert _SAMPLE["cards"][0] not in caplog.text and "fcf25ea1" not in caplog.text
    if os.name == "posix":
        assert stat.S_IMODE(night_mail._DB.stat().st_mode) == 0o600
    # A real unpin is different from a never-saved bag.
    assert (await client.put(_URL, json={"revision": 1, "bag": _EMPTY})).json() == {"revision": 2}
    assert (await client.get(_URL)).json() == {"revision": 2, "bag": _EMPTY}
    with closing(sqlite3.connect(night_mail._DB)) as db:
        assert db.execute("SELECT slot, revision FROM night_mail").fetchall() == [(1, 2)]


async def test_progress_without_cards_and_variable_rail_width(client):
    progress = _tagged(finds=["DC"], samples=[[820000, "00000000"]])
    cards = ["LP1-CT4X8-00041-VNK", "LP1-CT4X8-0004G-VXV", "LP1-CT4X8-00051-Z42",
             "LP1-CT4X8-0005G-0G5F", "LP1-CT4X8-00060-1P9R", "LP1-CT4X8-0006G-1TG9",
             "LP1-CT4X8-00070-1FTT", "LP1-CT4X8-BJYQG-0WN3"]
    for revision, bag in enumerate([progress, _tagged(cards=cards)]):
        _private(await client.put(_URL, json={"revision": revision, "bag": bag}), 200)
        assert (await client.get(_URL)).json() == {"revision": revision + 1, "bag": bag}


async def test_two_tabs_cannot_silently_overwrite_or_restore_old_progress(client):
    def put(bag):
        return client.put(_URL, json={"revision": 0, "bag": bag})

    responses = await asyncio.gather(put(_EMPTY), put(_SAMPLE))
    assert sorted(r.status_code for r in responses) == [200, 409]
    idx = 0 if responses[0].status_code == 200 else 1
    _private(responses[1 - idx], 409)
    _private(await put(_EMPTY), 409)
    assert (await client.get(_URL)).json() == {"revision": 1, "bag": [_EMPTY, _SAMPLE][idx]}


@pytest.mark.parametrize("key,value", [
    ("sec-fetch-mode", "navigate"), ("sec-fetch-mode", "cors"), ("sec-fetch-mode", None),
    ("sec-fetch-site", "same-site"), ("sec-fetch-site", None), ("sec-fetch-dest", "iframe"),
    ("sec-fetch-dest", None), ("x-tunnel-origin", "cloudflare"), ("x-tunnel-origin", ""),
    ("origin", "null"), ("origin", "https://other.test"), ("host", "other.test"),
    ("forwarded", "proto=https"), ("x-forwarded-host", "example.test"),
])
async def test_not_a_direct_owner_fetch(client, key, value):
    if value is None:
        del client.headers[key]
    else:
        client.headers[key] = value
    _private(await client.get(_URL), 403)
    _private(await client.put(_URL, content=b"bad"), 403)
    assert not night_mail._DB.exists()


async def test_write_needs_origin_and_ordinary_keys_are_never_owner(client):
    del client.headers["origin"]
    _private(await client.put(_URL, json={"revision": 0, "bag": _EMPTY}), 403)
    client.cookies.clear()
    client.headers.update({"origin": _ORIGIN, "x-api-key": "example", "x-skill-token": "dummy"})
    _private(await client.get(_URL), 403)
    _private(await client.put(_URL, json={"revision": 0, "bag": _SAMPLE}), 403)
    assert not night_mail._DB.exists()


@pytest.mark.parametrize("method", ["GET", "PUT"])
async def test_lock_during_database_access_discards_result_or_rolls_back(client, monkeypatch, method):
    _private(await client.put(_URL, json={"revision": 0, "bag": _SAMPLE}), 200)
    current = night_mail._current
    started, resume = asyncio.Event(), asyncio.Event()

    async def paused(db):
        result = await current(db)
        started.set()
        await resume.wait()
        return result

    monkeypatch.setattr(night_mail, "_current", paused)
    task = asyncio.create_task(client.request(method, _URL, json={"revision": 1, "bag": _EMPTY}))
    try:
        await asyncio.wait_for(started.wait(), 3)
        locked = await asyncio.wait_for(client.delete("/api/owner/session"), 3)
        assert locked.status_code == 200
    finally:
        resume.set()
    _private(await task, 403)
    owner_session._sessions["new"] = time.monotonic() + 300
    client.cookies.set(owner_session.COOKIE, "new")
    assert (await client.get(_URL)).json() == {"revision": 1, "bag": _SAMPLE}


@pytest.mark.parametrize("bag", [
    None, {"file": "private"}, {**_EMPTY, "check": "00000000"}, _tagged(edition="Other"),
    _tagged(latitude=1), _tagged(notes="private"), _tagged(cards=["private"]),
    _tagged(cards=[_SAMPLE["cards"][0][:-1] + "X"]), _tagged(cards=_SAMPLE["cards"] * 2),
    _tagged(cards=[0] * 501), _tagged(cards=[{}]), _tagged(finds=["XY"]), _tagged(finds=["IN", "IN"]),
    _tagged(ticket="0000 0000 0000 0000 0000"), _tagged(ticket="text"),
    _tagged(visits=[[5363000, "00000000"]]), _tagged(samples=[[1, "00000000"]]),
    _tagged(samples=[[5363000, "fcf25ea1"]] * 2), _tagged(samples=[[820000, "x"]]),
    _tagged(samples=[[820000.0, "fcf25ea1"]]), _tagged(samples=[[]]),
])
async def test_invalid_bag_rejected_even_with_matching_copy_check(client, bag):
    _private(await client.put(_URL, json={"revision": 0, "bag": bag}), 400)
    assert not night_mail._DB.exists()


@pytest.mark.parametrize("revision", [None, False, -1, 1.5, 2**53 - 1, "0", []])
async def test_invalid_revision(client, revision):
    _private(await client.put(_URL, json={"revision": revision, "bag": _EMPTY}), 400)


async def test_bad_envelope_and_stream_limit(client, caplog):
    _private(await client.put(_URL, content=b'{"private":"private"}'), 400)
    _private(await client.put(_URL, json={"revision": 0, "bag": _EMPTY, "private": 1}), 400)
    client.headers["content-type"] = "application/json"
    for raw in [b"\xff", b"[", b"[" * 2000, b'{"revision":1,"revision":0,"bag":'
                + json.dumps(_EMPTY).encode("ascii") + b"}"]:
        _private(await client.put(_URL, content=raw), 400)

    async def chunks():
        yield b" " * 48000
        yield b"x"

    _private(await client.put(_URL, content=chunks()), 413)
    assert "private" not in caplog.text
    assert not night_mail._DB.exists()


async def test_damaged_bag_abstains_instead_of_becoming_empty_or_overwritten(client):
    _private(await client.put(_URL, json={"revision": 0, "bag": _SAMPLE}), 200)
    with closing(sqlite3.connect(night_mail._DB)) as db, db:
        db.execute("UPDATE night_mail SET bag = ?", (b'{"private":1}',))
    _private(await client.get(_URL), 503)
    _private(await client.put(_URL, json={"revision": 1, "bag": _EMPTY}), 503)
    with closing(sqlite3.connect(night_mail._DB)) as db:
        assert db.execute("SELECT revision, bag FROM night_mail").fetchone() == (1, b'{"private":1}')
