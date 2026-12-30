"""Owner preview over the real ASGI route and a memory-only sensor."""
import asyncio
from types import SimpleNamespace
import time
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from backend.api import owner_session
from backend.api import presence_lite as lite
from backend.main import app

pytestmark = pytest.mark.asyncio
_URL = "/api/owner/presence-lite"
_ORIGIN = "https://home.example"
_FETCH = {"sec-fetch-site": "same-origin", "sec-fetch-mode": "same-origin", "sec-fetch-dest": "empty"}
_GOOD = {"status": "ok", "lux": 47.3, "occupied": True, "targets": []}


@pytest.fixture
async def preview(monkeypatch):
    state = app.state
    engine = SimpleNamespace(
        house_state="home", current_mode="working", _mode_transition_revision=1,
        host_return_hold_active=False,
    )
    for key, value in {
        "lite_view": None, "bootstrap_ready": True, "travel_armed": False,
        "automation": engine, "away_manager": SimpleNamespace(away=False),
    }.items():
        monkeypatch.setattr(state, key, value, raising=False)
    monkeypatch.setattr(lite.host, "STATE_FILE", Mock(exists=lambda: False))
    monkeypatch.setattr(lite.host, "RETURNING_HOME_STATE_FILE", Mock(exists=lambda: False))
    monkeypatch.setattr(lite.settings, "PRESENCE_LITE_HOST", "10.8.0.45")
    monkeypatch.setattr(lite.settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS", _ORIGIN)
    monkeypatch.setattr(owner_session, "_sessions", {"sample": time.monotonic() + 600})
    monkeypatch.setattr(owner_session, "_open_session_store", Mock(side_effect=OSError))
    monkeypatch.setattr(lite, "_CHECK", 0.01)
    reader = SimpleNamespace(snapshot=AsyncMock(return_value=_GOOD), close=AsyncMock())
    monkeypatch.setattr(lite, "_new_reader", Mock(return_value=reader))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=_ORIGIN,
                                 headers=_FETCH, cookies={owner_session.COOKIE: "sample"}) as client:
        try:
            yield client, reader
        finally:
            await lite.close_view(state)


def private(response):
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["cross-origin-resource-policy"] == "same-origin"


@pytest.mark.parametrize("header,value", [
    ("origin", "https://foreign.example"), ("sec-fetch-mode", "cors"),
    ("sec-fetch-dest", "iframe"), ("sec-fetch-site", "cross-site"),
    ("x-forwarded-for", "127.0.0.1"), (lite.TUNNEL_ORIGIN_HEADER, "guest"),
    ("cookie", "a=b"),
])
async def test_private(preview, header, value):
    client, _ = preview
    response = await client.get(_URL, headers={header: value})
    private(response)
    assert response.status_code == 404
    lite._new_reader.assert_not_called()


@pytest.mark.parametrize("address", ["", "127.0.0.1", "0.0.0.0", "example.com", "169.254.2.3", "192.0.2.1"])
async def test_no_reader_for_disabled_or_non_lan(preview, monkeypatch, address):
    client, _ = preview
    monkeypatch.setattr(lite.settings, "PRESENCE_LITE_HOST", address)
    response = await client.get(_URL + "?host=10.0.0.1")
    private(response)
    assert response.json()["status"] in ("disabled", "offline")
    lite._new_reader.assert_not_called()


def block(reason):
    state = app.state
    if reason == "sleep":
        state.automation.current_mode = "sleeping"
    elif reason == "away":
        state.away_manager.away = True
    elif reason == "travel":
        state.travel_armed = True
    elif reason == "travel_file":
        lite.host.STATE_FILE.exists = lambda: True
    elif reason == "return":
        lite.host.RETURNING_HOME_STATE_FILE.exists = lambda: True
    elif reason == "suppression":
        state.automation.host_return_hold_active = True
    elif reason == "unknown":
        state.automation = None
    elif reason == "shutdown":
        state.bootstrap_ready = False
    elif reason == "revision":
        state.automation._mode_transition_revision += 1
    elif reason == "logout":
        owner_session._sessions.clear()
    elif reason == "expiry":
        owner_session._sessions["sample"] = time.monotonic() - 1
    elif reason == "replacement":
        state.automation = SimpleNamespace(**vars(state.automation))
    else:
        raise AssertionError(reason)


_BLOCKS = ["sleep", "away", "travel", "travel_file", "return", "suppression", "unknown", "shutdown"]


@pytest.mark.parametrize("reason", _BLOCKS)
async def test_hold_does_not_start_reader(preview, reason):
    client, _ = preview
    block(reason)
    response = await client.get(_URL)
    private(response)
    assert response.json() == {"status": "paused"}
    lite._new_reader.assert_not_called()


@pytest.mark.parametrize("reason", _BLOCKS + ["revision", "logout", "expiry", "replacement"])
async def test_in_flight_invalidation(preview, reason):
    client, reader = preview
    entered = asyncio.Event()

    async def blocked():
        entered.set()
        await asyncio.Event().wait()

    reader.snapshot.side_effect = blocked
    task = asyncio.create_task(client.get(_URL))
    await asyncio.wait_for(entered.wait(), 2)
    block(reason)
    response = await asyncio.wait_for(task, 2)
    private(response)
    if reason in ("logout", "expiry"):
        assert response.status_code == 404
    else:
        assert response.json() == {"status": "paused"}
    reader.close.assert_awaited_once()
    assert app.state.lite_view is None


async def test_shared_connection_and_idle_shutdown(preview, monkeypatch):
    client, reader = preview
    monkeypatch.setattr(lite, "_IDLE", 0.15)
    closed = asyncio.Event()
    reader.close.side_effect = closed.set
    replies = await asyncio.gather(*(client.get(_URL) for _ in range(5)))
    for response in replies:
        private(response)
        assert response.json() == _GOOD
    lite._new_reader.assert_called_once_with("10.8.0.45")
    await asyncio.wait_for(closed.wait(), 2)
    reader.close.assert_awaited_once()


@pytest.mark.parametrize("cause", ["exception", "timeout", "revoke"])
async def test_failure_after_success_never_serves_stale_data(preview, monkeypatch, cause):
    client, reader = preview
    assert (await client.get(_URL)).json() == _GOOD

    async def fail():
        if cause == "timeout":
            await asyncio.Event().wait()
        if cause == "revoke":
            block("sleep")
            return _GOOD
        raise OSError("private driver failure")

    monkeypatch.setattr(lite, "_TIMEOUT", 0.03)
    reader.snapshot.side_effect = fail
    response = await client.get(_URL)
    private(response)
    assert response.json() == {"status": "paused" if cause == "revoke" else "offline"}


async def test_shutdown_disconnects_once(preview):
    client, reader = preview
    assert (await client.get(_URL)).json() == _GOOD
    await asyncio.gather(lite.close_view(app.state), lite.close_view(app.state))
    assert app.state.lite_view is None
    reader.close.assert_awaited_once()


async def test_retry_after_offline_starts_a_fresh_connection(preview):
    client, reader = preview
    reader.snapshot.return_value = {"status": "offline"}
    assert (await client.get(_URL)).json() == {"status": "offline"}
    reader.close.assert_awaited_once()
    lite._new_reader.return_value = SimpleNamespace(snapshot=AsyncMock(return_value=_GOOD), close=AsyncMock())
    assert (await client.get(_URL)).json() == _GOOD
    assert lite._new_reader.call_count == 2
