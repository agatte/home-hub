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


_LAYOUT = _URL + "/layout"
_ZONE = _URL + "/zone"
_REV = "a" * 64
_POINTS = [[-6000, 0], [6000, 0], [250, 6000]]
_OUTLINES = {"zone_1": _POINTS, "zone_2": [], "zone_3": None,
             "zone_4": [], "entry_1": [], "entry_2": []}
_EDIT = {"slot": "zone_1", "points": _POINTS, "revision": _REV, "confirmed": True}


@pytest.fixture
async def editor(preview):
    client, reader = preview
    reader.layout = AsyncMock(return_value={"revision": _REV, "outlines": _OUTLINES})
    reader.apply_zone = AsyncMock(return_value="confirmed")
    assert (await client.get(_URL)).json() == _GOOD
    return client, reader


async def post(client, body=_EDIT, **headers):
    return await client.post(_ZONE, headers={"origin": _ORIGIN, **headers}, json=body)


async def test_editor_requires_own_active_view(preview, monkeypatch):
    client, reader = preview
    for response in [await client.get(_LAYOUT), await post(client)]:
        private(response)
        assert response.json() == {"status": "unavailable"}
    lite._new_reader.assert_not_called()
    await client.get(_URL)
    until = app.state.lite_view.viewers["sample"]
    monkeypatch.setitem(owner_session._sessions, "second", time.monotonic() + 600)
    other = {"cookie": f"{owner_session.COOKIE}=second"}
    for response in [await client.get(_LAYOUT, headers=other), await post(client, **other)]:
        assert response.json() == {"status": "unavailable"}
    assert app.state.lite_view.viewers == {"sample": until}


@pytest.mark.parametrize("headers", [
    {"origin": "https://foreign.example"}, {"origin": "null"}, {"sec-fetch-site": "cross-site"},
    {"sec-fetch-mode": "cors"}, {"sec-fetch-dest": "document"}, {"forwarded": "for=example"},
    {"x-forwarded-proto": "https"}, {lite.TUNNEL_ORIGIN_HEADER: "guest"}, {"host": "other"},
    {"cookie": "other=token", "x-api-key": "key"},
])
async def test_editor_direct_owner_only(editor, headers):
    client, reader = editor
    for response in [await client.get(_LAYOUT, headers=headers), await post(client, **headers)]:
        private(response)
        assert response.status_code == 404
    reader.layout.assert_not_awaited()
    reader.apply_zone.assert_not_awaited()


async def test_write_needs_exact_origin_and_secure_transport(editor, monkeypatch):
    client, reader = editor
    for headers in [[], [("origin", _ORIGIN), ("origin", _ORIGIN)]]:
        response = await client.post(_ZONE, headers=headers, json=_EDIT)
        private(response)
        assert response.status_code == 404
    for host, expected in [("home.example", 404), ("127.0.0.1", 200)]:
        base = "http://" + host
        monkeypatch.setattr(lite.settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS", base)
        headers = {"origin": base, "cookie": f"{owner_session.COOKIE}=sample"}
        response = await client.post(base + _ZONE, headers=headers, json=_EDIT)
        private(response)
        assert response.status_code == expected
    reader.apply_zone.assert_awaited_once()


@pytest.mark.parametrize("slot", list(_OUTLINES))
async def test_layout_and_confirmed_single_slot_edit(editor, slot):
    client, reader = editor
    until = app.state.lite_view.viewers["sample"]
    reader.layout.return_value["extra"] = "never echo"
    response = await client.get(_LAYOUT)
    private(response)
    assert response.json() == {"revision": _REV, "outlines": _OUTLINES}
    response = await post(client, {**_EDIT, "slot": slot})
    private(response)
    assert response.json() == {"status": "confirmed"}
    assert reader.apply_zone.await_args.args[:3] == (slot, _POINTS, _REV)
    assert app.state.lite_view.viewers["sample"] == until


@pytest.mark.parametrize("patch", [
    {"confirmed": False}, {"confirmed": 1}, {"confirmed": "true"}, {"slot": "exclusion_1"},
    {"slot": "zone_5"}, {"slot": []}, {"revision": "x" * 64}, {"revision": []},
    {"points": []}, {"points": _POINTS[:2]}, {"points": _POINTS * 7}, {"points": None},
    {"points": [[0, 0], [1, 2], [3, 4, 5]]}, {"extra": "sensitive"},
] + [{"points": [pair, *_POINTS[1:]]} for pair in [
    [False, 1], [1, True], [1.0, 2], [-6001, 0], [6001, 0], [1, -1], [0, 6001],
]])
async def test_invalid_edit_never_echoed(editor, patch):
    client, reader = editor
    response = await post(client, {**_EDIT, **patch})
    private(response)
    assert response.json() == {"status": "invalid"}
    reader.apply_zone.assert_not_awaited()


async def test_reject_ambiguous_or_unbounded_json(editor, caplog):
    client, reader = editor
    body = httpx.Request("POST", _ZONE, json=_EDIT).content
    for content, mime in [
        (body, "text/plain"), (b'{"confirmed":false,' + body[1:], "application/json"),
        (b'{"secret":"private-outline"', "application/json"), (body + b" " * 2048, "application/json"),
    ]:
        response = await client.post(
            _ZONE, headers={"origin": _ORIGIN, "content-type": mime}, content=content
        )
        assert response.json() == {"status": "invalid"}
    assert "private-outline" not in caplog.text
    reader.apply_zone.assert_not_awaited()


@pytest.mark.parametrize("reason", _BLOCKS + ["revision", "logout", "expiry", "replacement"])
@pytest.mark.parametrize("write", [False, True])
async def test_editor_cancels_on_hold(editor, reason, write):
    client, reader = editor
    entered, cancelled = asyncio.Event(), asyncio.Event()

    async def stalled(*args):
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    reader.layout.side_effect = reader.apply_zone.side_effect = stalled
    task = asyncio.create_task(post(client) if write else client.get(_LAYOUT))
    await asyncio.wait_for(entered.wait(), 2)
    block(reason)
    response = await asyncio.wait_for(task, 2)
    assert cancelled.is_set()
    private(response)
    if reason in ("logout", "expiry"):
        assert response.status_code == 404
    else:
        assert response.json() == {"status": "unconfirmed" if write else "unavailable"}


async def test_revalidate_inside_write_and_before_reply(editor):
    client, reader = editor
    witnessed = []

    async def apply(slot, points, revision, current):
        witnessed.append(current())
        block("sleep")
        witnessed.append(current())
        return "confirmed"

    reader.apply_zone.side_effect = apply
    assert (await post(client)).json() == {"status": "unconfirmed"}
    assert witnessed == [True, False]


@pytest.mark.parametrize("cause", ["disconnect", "expiry"])
async def test_lost_editor_cannot_use_another_active_viewer(editor, monkeypatch, cause):
    client, reader = editor
    monkeypatch.setitem(owner_session._sessions, "second", time.monotonic() + 600)
    assert (await client.get(_URL, headers={"cookie": f"{owner_session.COOKIE}=second"})).json() == _GOOD
    entered = asyncio.Event()
    packets = asyncio.Queue()
    headers = {**_FETCH, "host": "home.example", "origin": _ORIGIN, "content-type": "application/json",
               "cookie": f"{owner_session.COOKIE}=sample"}
    request = lite.Request({
        "type": "http", "method": "POST", "app": app, "scheme": "https",
        "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
    }, receive=packets.get)
    await packets.put({"type": "http.request", "body": httpx.Request("POST", _ZONE, json=_EDIT).content})

    async def apply(*args):
        entered.set()
        await asyncio.Event().wait()

    reader.apply_zone.side_effect = apply
    task = asyncio.create_task(lite.presence_lite_zone(request))
    await asyncio.wait_for(entered.wait(), 2)
    if cause == "disconnect":
        await packets.put({"type": "http.disconnect"})
    else:
        app.state.lite_view.viewers["sample"] = time.monotonic() - 1
    response = await asyncio.wait_for(task, 2)
    assert response.body == b'{"status":"unconfirmed"}'
    reader.close.assert_not_awaited()
    reader.apply_zone.assert_awaited_once()


async def test_editor_serializes_without_delaying_observer_or_queueing_edits(editor):
    client, reader = editor
    entered, release = asyncio.Event(), asyncio.Event()

    async def apply(*args):
        entered.set()
        await release.wait()
        return "stale"

    reader.apply_zone.side_effect = apply
    first = asyncio.create_task(post(client))
    await asyncio.wait_for(entered.wait(), 2)
    assert (await client.get(_URL)).json() == _GOOD
    assert (await post(client)).json() == {"status": "unavailable"}
    assert (await client.get(_LAYOUT)).json() == {"status": "unavailable"}
    release.set()
    assert (await first).json() == {"status": "stale"}
    reader.apply_zone.assert_awaited_once()
    assert (await client.get(_LAYOUT)).json()["revision"] == _REV


@pytest.mark.parametrize("fault", ["timeout", "exception", "unknown"])
async def test_failed_edit_never_retries_or_echoes(editor, fault, monkeypatch, caplog):
    client, reader = editor
    monkeypatch.setattr(lite, "_EDITOR_TIMEOUT", 0.03)

    async def fail(*args):
        if fault == "timeout":
            await asyncio.Event().wait()
        if fault == "exception":
            raise RuntimeError("private-outline")
        return "private-outline"

    reader.apply_zone.side_effect = reader.layout.side_effect = fail
    assert (await post(client)).json() == {"status": "unconfirmed"}
    assert (await client.get(_LAYOUT)).json() == {"status": "unavailable"}
    reader.apply_zone.assert_awaited_once()
    reader.layout.assert_awaited_once()
    assert "private-outline" not in caplog.text
