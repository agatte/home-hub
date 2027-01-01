"""One synthetic desktop sender, a phone and a second browser on the same book."""

import asyncio
import time
import httpx
import pytest
from backend import night_mail_travel as field
from backend.api import owner_session
from backend.services.night_mail.book import Book
from fastapi import FastAPI
from backend.api.night_mail_game import router

ORIGIN = "https://example.test"
BROWSER = {
    "sec-fetch-site": "same-origin",
    "sec-fetch-mode": "same-origin",
    "sec-fetch-dest": "empty",
    "origin": ORIGIN,
    "x-night-mail": "window-2",
}
PC = {"x-api-key": "test-only", "x-night-mail": "desktop-1"}
BASE = "/api/night-mail/"
SCAN = dict(
    files=1,
    stays=[
        dict(city="Portland, OR", a="2025-04-01", z="2025-04-04", source="a" * 24, flight=False)
    ],
    held=[],
    warnings=[],
)


def document(end="2025-04-04"):
    row = dict(
        id="4159000/2025-04-01/2025-04-04",
        site=4159000,
        tz="America/Los_Angeles",
        night=0,
        manual=False,
        done=False,
        flight=False,
        skip=False,
        signed=[],
        source="a" * 24,
        a="2025-04-01",
        z=end,
        bookedA="2025-04-01",
        bookedZ="2025-04-04",
    )
    return dict(
        edition="window-2",
        stays=[row],
        resume=None,
        marks=[],
        links={},
        holds=[],
        mix=dict(music=30, effects=60, guide=60, receiver=50, muted=False),
    )


class Radio:
    def capture(self, mode, frequency, seconds, event, update):
        update(dict(elapsed=1))
        return dict(
            mode=mode,
            frequency=frequency,
            seconds=seconds,
            count=1,
            bins=[1] + [0] * (seconds - 1),
            altitudes=[1, 0, 0, 0, 0, 0],
        )


@pytest.fixture
async def app(monkeypatch, tmp_path):
    monkeypatch.setattr(owner_session, "SESSION_DB_PATH", tmp_path / "owner.sqlite3")
    monkeypatch.setattr(owner_session, "_sessions", {"example": time.monotonic() + 300})
    monkeypatch.setattr(owner_session, "_wss_read_lock", asyncio.Lock())
    monkeypatch.setattr(owner_session.settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS", ORIGIN)
    monkeypatch.setattr(owner_session.settings, "HOME_HUB_API_KEY", "test-only")
    app = FastAPI()
    app.include_router(router)
    app.state.night_mail_book = Book(None, Radio())
    async with app.router.lifespan_context(app):
        yield app


def client(app, owner=True, url=ORIGIN):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=url,
        headers=BROWSER if owner else PC,
        cookies={owner_session.COOKIE: "example"} if owner else {},
    )


async def test_cross_device_and_retry(app):
    async with client(app, False) as desktop, client(app) as phone, client(app) as pc:
        packet = dict(scan=SCAN, seed=dict(doc=document(), notes={}))
        initial = (await phone.post(BASE + "open", json={})).json()
        assert initial["syncedAt"] is None
        assert (await desktop.post(BASE + "sync", json=packet)).json() == {"ok": True}
        check = (await phone.post(BASE + "check", json={"version": initial["version"]})).json()
        assert check["scan"] == SCAN and check["syncedAt"]
        edited = document("2025-04-03")
        assert (await phone.post(BASE + "save", json=dict(doc=edited, rev=1))).json() == {"rev": 2}
        assert (await desktop.post(BASE + "sync", json=packet)).is_success
        assert (await pc.post(BASE + "save", json=dict(doc=document(), rev=1))).status_code == 409
        assert (await pc.post(BASE + "open", json={})).json()["doc"] == edited
        req = dict(mode="air", seconds=30, frequency=1090000000, site=4159000)
        assert (await phone.post(BASE + "listen", json={**req, "seconds": 31})).status_code == 422
        assert (await phone.post(BASE + "listen", json=req)).is_success
        app.state.night_mail_book.station.thread.join(2)
        assert (await pc.post(BASE + "report", json={})).json()["status"] == "saved"
        result = (await pc.post(BASE + "check", json={"version": check["version"]})).json()
        assert result["signals"][0]["count"] == 1
        assert len((await pc.get(BASE + "atlas")).json()["archiveHash"]) == 64


async def test_boundaries(app):
    async with (
        client(app, False) as desktop,
        client(app) as phone,
        client(app, False, "http://example.test") as http,
    ):
        assert (await desktop.post(BASE + "open", json={})).status_code == 403
        assert (await phone.post(BASE + "sync", json={}, headers=PC)).status_code == 403
        assert (await http.post(BASE + "sync", json={})).status_code == 403
        for headers in [
            {"origin": ORIGIN},
            {"x-api-key": "wrong"},
            {"x-forwarded-for": "127.0.0.1"},
            {"x-tunnel-origin": "cloudflare"},
        ]:
            assert (await desktop.post(BASE + "sync", json={}, headers=headers)).status_code == 403
        assert (await desktop.post(BASE + "sync", json=dict(scan=SCAN, pdf="x"))).status_code == 422
        assert (await phone.post(BASE + "open", json={"pad": "x" * 4096})).status_code == 413
        assert (await phone.post(BASE + "outlook", json={"site":4159000})).json()["passes"] == []
        for action in ("watch", "skip", "outlook"):
            assert (await desktop.post(BASE + action, json={})).status_code == 403
            assert (await phone.post(BASE + action, json={}, headers={"origin":"https://other.test"})).status_code == 403
        assert (await phone.post(BASE + "watch", json={"site":0, "minutes":5000})).status_code == 422
        owner_session._sessions.clear()
        assert (await phone.post(BASE + "watch", json={})).status_code == 403
        assert (await phone.post(BASE + "listen", json={})).status_code == 403
        assert (await phone.get(BASE + "atlas")).status_code == 403


def test_travel_listener_leaves_home_bar_available(monkeypatch):
    monkeypatch.setattr(field.settings, "HOME_HUB_SERVER_TLS_PORT", 18444)
    monkeypatch.setattr(field.settings, "HOME_HUB_SERVER_TLS_HOST", "127.0.0.1")
    monkeypatch.setattr(field, "_tls_context", lambda: object())
    server = field.make_server()
    assert (server.config.host, server.config.port) == ("127.0.0.1", 18001)
    assert server.tls_port == 18444
    unit = (field.PROJECT_ROOT / "deployment/night-mail.service").read_text()
    origin = f"http://{server.config.host}:{server.config.port}"
    assert f"Environment=HOME_HUB_OWNER_ALLOWED_ORIGINS={origin}" in unit.splitlines()


def test_home_bar_tls_port_is_never_used(monkeypatch):
    monkeypatch.setattr(field.settings, "HOME_HUB_SERVER_TLS_PORT", 8444)
    monkeypatch.setattr(field, "_tls_context", lambda: object())
    assert not isinstance(field.make_server(), field.TravelServer)


@pytest.mark.parametrize("status,content,ready", [
    (302, b"", False),
    (200, b"Home Bar", False),
    (200, None, True),
])
def test_phone_requires_actual_game(monkeypatch, status, content, ready):
    from unittest.mock import MagicMock

    index = field.PROJECT_ROOT / "frontend-svelte/static/night-mail/travels/index.html"
    monkeypatch.setattr(field.settings, "HOME_HUB_SERVER_TLS_CERTFILE", "fixture.pem")
    conn = MagicMock()
    response = conn.getresponse.return_value
    response.status = status
    response.read.return_value = index.read_bytes() if content is None else content
    monkeypatch.setattr(field, "HTTPSConnection", lambda *a, **kw: conn)
    monkeypatch.setattr(field.ssl, "create_default_context", lambda **kw: MagicMock())
    assert field.phone_ready("127.0.0.1") is ready
    conn.request.assert_called_once_with("GET", "/night-mail/travels/index.html")
    conn.close.assert_called_once()


async def test_travel_only(monkeypatch, app):
    travel = field.create_app()
    travel.state.night_mail_book = app.state.night_mail_book
    monkeypatch.setattr(field, "traveling", lambda: True)
    async with client(travel) as phone:
        assert (await phone.get("/night-mail/travels/index.html")).is_success
        assert (await phone.post(BASE + "open", json={})).is_success
        assert (await phone.post(BASE + "sync", json={})).status_code == 404
        for path in ("/api/lights", "/docs", "/openapi.json", "/api/owner/night-mail"):
            assert (await phone.get(path)).status_code == 404
        monkeypatch.setattr(field, "traveling", lambda: False)
        assert (await phone.post(BASE + "open", json={})).status_code == 404


async def test_wait_for_travel_network(monkeypatch):
    from unittest.mock import AsyncMock

    monkeypatch.setattr(field, "traveling", lambda: True)
    monkeypatch.setattr(field.uvicorn.Server, "on_tick", AsyncMock(return_value=False))
    server = object.__new__(field.TravelServer)
    server.servers = ["loopback"]
    server.retry_at = 0
    server.tls_listener = AsyncMock(side_effect=[OSError(), "secure"])
    assert not await server.on_tick(0)
    assert not await server.on_tick(1)
    assert server.servers == ["loopback"]
    server.retry_at = 0
    assert not await server.on_tick(2)
    assert server.servers == ["loopback", "secure"]
    monkeypatch.setattr(field, "traveling", lambda: False)
    assert await server.on_tick(3)


async def test_pending_clip_protected(app):
    station = app.state.night_mail_book.station
    station.pending = ({"mode": "weather"}, b"pending")
    async with client(app) as phone:
        q = dict(mode="air", frequency=1090000000, seconds=30)
        for gen in (None, station.generation - 1):
            r = await phone.post(BASE + "listen", json=dict(q, replaceGeneration=gen))
            assert r.status_code == 409
            assert station.pending
        assert (
            await phone.post(BASE + "listen", json=dict(q, replaceGeneration=station.generation))
        ).is_success
        station.thread.join(2)
        assert station.pending is None


def test_bounded_decoding():
    from backend.services.night_mail import receiver

    air = receiver._Listen("air", 1090000000, 30)
    air.feed(b"*8D40621D58C382D6", 0)
    air.feed(b"90C8AC2863A7;\n*8D40621D58C382D690C8AC2863A6;\n", 1)
    assert air.result()["count"] == 1 and air.result()["altitudes"][3] == 1
    weather = receiver._Listen("weather", 162400000, 1)
    assert weather.feed(bytes(receiver.RATE * 2 + 2), 1)
    assert len(weather.result()["wav"]) == 44 + receiver.RATE * 2
    assert weather.result()["bins"] == [0]


async def test_invalid_seed_cannot_block_book(app):
    async with client(app, False) as desktop:
        for change in [
            {"id": "4159000/2025-04-01"},
            {"site": 9999999, "id": "9999999/2025-04-01/2025-04-04"},
            {"tz": "unknown"},
        ]:
            doc = document()
            doc["stays"][0].update(change)
            r = await desktop.post(
                BASE + "sync", json=dict(scan=SCAN, seed=dict(doc=doc, notes={}))
            )
            assert r.status_code == 422
    assert app.state.night_mail_book.inbox()[2] is None
