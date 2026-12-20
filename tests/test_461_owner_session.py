import asyncio
import base64
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi.websockets import WebSocketDisconnect

from backend.api import owner_session as owner
from backend.api.auth import require_owner_or_explicit_key
from backend.main import websocket_endpoint


@pytest.fixture(autouse=True)
def isolated_owner_session_store(tmp_path, monkeypatch):
    monkeypatch.setattr(owner, "SESSION_DB_PATH", tmp_path / "fixture_sessions.sqlite3")


@pytest.fixture
def client(monkeypatch):
    salt = b"0123456789abcdef"
    digest = hashlib.pbkdf2_hmac("sha256", b"fake passphrase", salt, 600000)
    verifier = "pbkdf2_sha256$600000$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()
    monkeypatch.setattr(owner.settings, "HOME_HUB_OWNER_PASSWORD_VERIFIER", verifier)
    monkeypatch.setattr(owner.settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS", "https://hub.example")
    owner._sessions.clear()
    owner._attempts.clear()
    app = FastAPI()
    app.include_router(owner.router)
    return TestClient(app, base_url="https://hub.example")


def test_login_origin_expiry_logout(client, monkeypatch):
    headers = {"Origin": "https://hub.example"}
    assert client.post('/api/owner/session', headers=headers, json={'password': 'wrong'}).status_code == 401
    assert client.post('/api/owner/session', headers={'Origin': 'https://evil.example'}, json={'password': 'fake passphrase'}).status_code == 403
    assert client.post('/api/owner/session', headers={'Origin': 'https://hub.example', 'Host': 'evil.example'}, json={'password': 'fake passphrase'}).status_code == 403
    result = client.post('/api/owner/session', headers=headers, json={'password': 'fake passphrase'})
    assert result.status_code == 200
    assert 'HttpOnly' in result.headers['set-cookie'] and 'SameSite=strict' in result.headers['set-cookie'] and 'Secure' in result.headers['set-cookie']
    assert client.get('/api/owner/session').json()['authenticated']
    token = client.cookies.get(owner.COOKIE)
    assert client.delete('/api/owner/session', headers=headers).status_code == 200
    assert token not in owner._sessions
    client.post('/api/owner/session', headers=headers, json={'password': 'fake passphrase'})
    token = client.cookies.get(owner.COOKIE)
    owner._sessions[token] = 0
    assert not client.get('/api/owner/session').json()['authenticated']
    monkeypatch.setattr(owner.settings, 'HOME_HUB_OWNER_PASSWORD_VERIFIER', '')
    assert client.post('/api/owner/session', headers=headers, json={'password': 'fake passphrase'}).status_code == 401


def test_http_and_forwarded_denied(client, monkeypatch):
    monkeypatch.setattr(owner.settings, 'HOME_HUB_OWNER_ALLOWED_ORIGINS', 'http://hub.example')
    with TestClient(client.app, base_url='http://hub.example') as http:
        assert http.post('/api/owner/session', headers={'Origin': 'http://hub.example'}, json={'password': 'fake passphrase'}).status_code == 403
    assert client.post('/api/owner/session', headers={'Origin': 'https://hub.example', 'X-Forwarded-Proto': 'https'}, json={'password': 'fake passphrase'}).status_code == 403


@pytest.mark.asyncio
async def test_socket_owner_and_revocation(monkeypatch, caplog):
    caplog.set_level("INFO", logger="home_hub.automation.manual_light")
    monkeypatch.setattr(owner.settings, 'HOME_HUB_OWNER_ALLOWED_ORIGINS', 'https://hub.example')
    owner._sessions['fake-token'] = owner.time.monotonic() + 60
    manager = SimpleNamespace(connect=AsyncMock(), disconnect=Mock())
    state = SimpleNamespace(ws_manager=manager, hue=SimpleNamespace(connected=True), sonos=SimpleNamespace(connected=True), build_id='fake', automation=SimpleNamespace(current_mode='idle', mode_source='test', manual_override=None, house_state='home', activity='general', get_time_period=lambda: 'day'))
    frame = json.dumps({'type': 'light_command', 'data': {'command_id': 'fixture_123', 'light_id': '1', 'on': True}})
    async def receive():
        if not hasattr(receive, 'count'):
            receive.count = 1
            return frame
        owner._sessions.clear()
        if receive.count == 1:
            receive.count += 1
            return frame
        raise WebSocketDisconnect()
    socket = SimpleNamespace(app=SimpleNamespace(state=state), headers={'origin': 'https://hub.example', 'host': 'hub.example'}, scope={'scheme': 'wss'}, cookies={owner.COOKIE: 'fake-token'}, client=SimpleNamespace(host='192.0.2.1'), send_text=AsyncMock(), receive_text=receive)
    with patch('backend.main._handle_light_command', new_callable=AsyncMock, return_value='acknowledged') as light:
        await websocket_endpoint(socket)
    sent = [json.loads(c.args[0]) for c in socket.send_text.await_args_list]
    assert sent[0]['data']['light_command_results'] is True
    assert [m['data']['status'] for m in sent if m['type'] == 'light_command_result'] == ['acknowledged', 'denied']
    light.assert_awaited_once()
    private = [r.getMessage() for r in caplog.records if r.name == "home_hub.automation.manual_light"]
    assert private == ["Manual light guard denied: reason=frame_session_invalid"]


@pytest.mark.asyncio
async def test_rest_cookie_and_key(monkeypatch):
    from fastapi import HTTPException
    monkeypatch.setattr(owner.settings, 'HOME_HUB_OWNER_ALLOWED_ORIGINS', 'https://hub.example')
    monkeypatch.setattr(owner.settings, 'HOME_HUB_API_KEY', 'fake-key')
    request = SimpleNamespace(headers={'origin': 'https://hub.example', 'host': 'hub.example'}, scope={'scheme': 'https'}, cookies={}, client=SimpleNamespace(host='192.168.1.2'))
    with pytest.raises(HTTPException):
        await require_owner_or_explicit_key(request, None, None)
    await require_owner_or_explicit_key(request, 'fake-key', None)
    owner._sessions['fake-token'] = owner.time.monotonic() + 60
    request.cookies[owner.COOKIE] = 'fake-token'
    await require_owner_or_explicit_key(request, None, None)

def test_loopback_exemption_and_rate_limit(client, monkeypatch):
    monkeypatch.setattr(owner.settings, 'HOME_HUB_OWNER_ALLOWED_ORIGINS', 'http://localhost:8000')
    with TestClient(client.app, base_url='http://localhost:8000', client=('127.0.0.1', 1234)) as local:
        headers = {'Origin': 'http://localhost:8000'}
        for _ in range(5):
            assert local.post('/api/owner/session', headers=headers, json={'password': 'wrong'}).status_code == 401
        assert local.post('/api/owner/session', headers=headers, json={'password': 'fake passphrase'}).status_code == 429
        owner._attempts.clear()
        result = local.post('/api/owner/session', headers=headers, json={'password': 'fake passphrase'})
        assert result.status_code == 200
        assert 'Secure' not in result.headers['set-cookie']


def test_real_login_socket_hue_and_revocation(client):
    from backend.main import websocket_endpoint
    from tests.test_ws_manual_light_guard import Engine, Hue, Sync

    engine = Engine()
    engine._screen_sync = Sync()
    engine.mode_source = 'test'
    engine.manual_override = None
    engine.activity = 'general'
    engine.get_time_period = lambda: 'day'
    hue = Hue(engine)
    app = client.app
    async def connect(ws):
        await ws.accept()
    app.state.ws_manager = SimpleNamespace(connect=connect, disconnect=Mock())
    app.state.hue = hue
    app.state.sonos = SimpleNamespace(connected=False)
    app.state.automation = engine
    app.state.build_id = 'fake'
    app.add_api_websocket_route('/ws', websocket_endpoint)
    headers = {'Origin': 'https://hub.example'}
    assert client.post('/api/owner/session', headers=headers, json={'password': 'fake passphrase'}).status_code == 200
    with client.websocket_connect('wss://hub.example/ws', headers=headers) as ws:
        ws.receive_json()
        ws.receive_json()
        frame = {'type': 'light_command', 'data': {'command_id': 'fixture_123', 'light_id': '2', 'bri': 100}}
        ws.send_json(frame)
        assert ws.receive_json()['data']['status'] == 'acknowledged'
        assert hue.calls == [('2', {'bri': 100})]
        assert engine._screen_sync.superseded == ['2']
        assert engine._screen_sync.owned == {'5'}
        assert client.delete('/api/owner/session', headers=headers).status_code == 200
        ws.send_json(frame)
        assert ws.receive_json()['data']['status'] == 'denied'
        assert len(hue.calls) == 1


def owner_lamps(client, monkeypatch):
    from backend.api.routes.lights import router as lights_router
    from backend.services.automation_engine import AutomationEngine
    from backend.services.hue_service import HueService

    saved = AsyncMock()
    monkeypatch.setattr("backend.api.routes.routines.save_setting", saved)
    inventory = {str(i): {"state": {"on": False, "reachable": True}} for i in range(1, 7)}
    calls = []

    def set_light(lid, command):
        calls.append((lid, command))
        inventory[str(lid)]["state"].update(command)
        return [[{"success": {f"/lights/{lid}/state/{key}": value}} for key, value in command.items()]]

    hue = HueService("offline.invalid", "fake")
    hue._connected = True
    hue._bridge = SimpleNamespace(get_api=lambda: {"lights": inventory}, set_light=set_light)
    engine = AutomationEngine(hue, None, None)
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    engine._effect_manager._tracker_known = True
    app = client.app
    app.include_router(lights_router)
    app.add_api_websocket_route("/ws", websocket_endpoint)
    app.state.ws_manager = SimpleNamespace(connect=lambda ws: ws.accept(), disconnect=Mock())
    app.state.hue = hue
    app.state.sonos = SimpleNamespace(connected=False)
    app.state.automation = engine
    app.state.build_id = "fake"
    headers = {"Origin": "https://hub.example"}
    assert client.post("/api/owner/session", headers=headers, json={"password": "fake passphrase"}).status_code == 200
    return engine, hue, inventory, calls, saved, headers, app


@pytest.mark.parametrize("transport", ["rest", "ws"])
def test_owner_single_fixture_under_soft_external_off(client, monkeypatch, transport):
    from backend.api.routes.automation import OVERRIDE_STATE_KEY
    engine, hue, inventory, calls, saved, headers, app = owner_lamps(client, monkeypatch)
    assert engine.house_state == "home" and engine.activity == "general"
    assert engine._camera_service is None and engine._presence_fusion is None
    assert asyncio.run(engine._check_external_off())

    payloads = [{"on": True, "bri": 101}, {"ct": 315}, {"on": False}]
    if transport == "rest":
        with TestClient(app, base_url="https://hub.example") as guest:
            response = guest.put("/api/lights/2?intent=individual_fixture", headers=headers, json={"on": True})
            assert response.status_code == 401
        for light_id in ("2", "5"):
            # Classic preview sends scene state in the body, without the typed query opt-in.
            response = client.put(f"/api/lights/{light_id}", headers=headers, json={
                "on": True, "transitiontime": 4, "intent": "individual_fixture",
            })
            assert response.status_code == 409
        for on in (True, False):
            response = client.post("/api/lights/all", headers=headers, json={"on": on})
            assert response.status_code == 200, response.text
            assert response.json()["blocked"] == list(inventory)
        for payload in payloads:
            response = client.put("/api/lights/2?intent=individual_fixture", headers=headers, json=payload)
            assert response.status_code == 200, response.text
            assert response.json() == {"status": "ok", "light_id": "2"}
            observed = client.get("/api/lights/2", headers=headers).json()
            assert all(observed[key] == value for key, value in payload.items())
            if payload.get("on"):
                response = client.post("/api/lights/brightness/up", headers=headers)
                assert response.status_code == 200, response.text
                assert response.json()["blocked"] == ["2"]
    else:
        with client.websocket_connect("wss://hub.example/ws", headers={
            **headers, "X-Tunnel-Origin": " Cloudflare ",
        }) as ws:
            ws.receive_json()
            ws.receive_json()
            ws.send_json({"type": "light_command", "data": {
                "command_id": "fixture_tunneled", "light_id": "2", "on": True,
                "intent": "individual_fixture",
            }})
            assert ws.receive_json()["data"]["status"] == "denied"
        with client.websocket_connect("wss://hub.example/ws", headers=headers) as ws:
            ws.receive_json()
            ws.receive_json()
            for light_id in ("3", "4"):
                ws.send_json({"type": "light_command", "data": {
                    "command_id": "kitchen_together", "light_id": light_id, "on": True,
                }})
                assert ws.receive_json()["data"]["status"] == "denied"
            for payload in payloads:
                ws.send_json({"type": "light_command", "data": {
                    "command_id": "fixture_679", "light_id": "2", "intent": "individual_fixture", **payload,
                }})
                assert ws.receive_json() == {"type": "light_command_result", "data": {
                    "command_id": "fixture_679", "light_id": "2", "status": "acknowledged",
                }}
                observed = client.get("/api/lights/2", headers=headers).json()
                assert all(observed[key] == value for key, value in payload.items())

    assert calls == [(2, payload) for payload in payloads]
    assert engine._external_off_detected is True
    assert all(not light["state"]["on"] for light in inventory.values())
    assert engine.manual_light_overrides.keys() == {"2"}
    assert set(hue._manual_readbacks) == {"2"}
    assert saved.await_count == len(payloads)
    for call in saved.await_args_list:
        key, value = call.args
        assert key == OVERRIDE_STATE_KEY
        assert value["manual_light_stamps_utc"].keys() == {"2"}


@pytest.mark.asyncio
async def test_sonos_session_revalidated_and_authenticated_validation(monkeypatch):
    monkeypatch.setattr(owner.settings, 'HOME_HUB_OWNER_ALLOWED_ORIGINS', 'https://hub.example')
    owner._sessions.clear()
    owner._sessions['fake-token'] = owner.time.monotonic() + 60
    manager = SimpleNamespace(connect=AsyncMock(), disconnect=Mock())
    sonos = SimpleNamespace(connected=True, pause=AsyncMock(return_value=True))
    state = SimpleNamespace(ws_manager=manager, hue=SimpleNamespace(connected=True), sonos=sonos, build_id='fake', automation=SimpleNamespace(current_mode='idle', mode_source='test', manual_override=None, house_state='home', activity='general', get_time_period=lambda: 'day'))
    commands = iter([
        {'type': 'light_command', 'data': {'light_id': '1', 'bri': 9999}},
        {'type': 'sonos_command', 'data': {'action': 'pause'}},
        {'type': 'sonos_command', 'data': {'action': 'pause'}},
    ])
    async def receive():
        try:
            frame = next(commands)
        except StopIteration:
            raise WebSocketDisconnect()
        if frame['type'] == 'sonos_command' and sonos.pause.await_count:
            owner._sessions.clear()
        return json.dumps(frame)
    socket = SimpleNamespace(app=SimpleNamespace(state=state), headers={'origin': 'https://hub.example', 'host': 'hub.example'}, scope={'scheme': 'wss'}, cookies={owner.COOKIE: 'fake-token'}, client=SimpleNamespace(host='192.0.2.1'), send_text=AsyncMock(), receive_text=receive)
    await websocket_endpoint(socket)
    errors = [json.loads(c.args[0])['data']['reason'] for c in socket.send_text.await_args_list if json.loads(c.args[0])['type'] == 'error']
    assert errors == ['validation', 'unauthorized']
    sonos.pause.assert_awaited_once()




@pytest.mark.asyncio
@pytest.mark.parametrize('expiry', [None, 0])
async def test_anonymous_and_expired_sonos_denied(monkeypatch, expiry):
    monkeypatch.setattr(owner.settings, 'HOME_HUB_OWNER_ALLOWED_ORIGINS', 'https://hub.example')
    owner._sessions.clear()
    if expiry is not None:
        owner._sessions['fake-token'] = expiry
    manager = SimpleNamespace(connect=AsyncMock(), disconnect=Mock())
    sonos = SimpleNamespace(connected=True, pause=AsyncMock())
    state = SimpleNamespace(ws_manager=manager, hue=SimpleNamespace(connected=True), sonos=sonos, build_id='fake', automation=SimpleNamespace(current_mode='idle', mode_source='test', manual_override=None, house_state='home', activity='general', get_time_period=lambda: 'day'))
    socket = SimpleNamespace(app=SimpleNamespace(state=state), headers={'origin': 'https://hub.example', 'host': 'hub.example'}, scope={'scheme': 'ws'}, cookies={owner.COOKIE: 'fake-token'}, client=SimpleNamespace(host='192.0.2.1'), send_text=AsyncMock(), receive_text=AsyncMock(side_effect=[json.dumps({'type': 'sonos_command', 'data': {'action': 'pause'}}), WebSocketDisconnect()]))
    await websocket_endpoint(socket)
    assert json.loads(socket.send_text.await_args_list[-1].args[0])['data']['reason'] == 'unauthorized'
    sonos.pause.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("soft_latch", [False, True])
@pytest.mark.parametrize("revocation_point", ["queued", "read", "worker", "ack", "persist"])
@pytest.mark.parametrize("context_change", ["session", "tunnel"])
async def test_light_session_revoked_during_command(monkeypatch, revocation_point, soft_latch, context_change):
    from backend.main import _direct_ws_owner_valid, _handle_light_command
    from backend.schemas.ws import LightCommandData
    from tests.test_ws_manual_light_guard import Engine, Hue, Sync

    monkeypatch.setattr(owner.settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS", "https://hub.example")
    monkeypatch.setitem(owner._sessions, "fake-token", owner.time.monotonic() + 60)
    socket = SimpleNamespace(headers={"origin": "https://hub.example", "host": "hub.example"},
        scope={"scheme": "wss"}, cookies={owner.COOKIE: "fake-token"},
        client=SimpleNamespace(host="192.0.2.1"))
    engine = Engine()
    engine._external_off_detected = soft_latch
    engine._screen_sync = Sync()
    hue = Hue(engine)
    app = SimpleNamespace(state=SimpleNamespace(hue=hue, automation=engine))
    data = LightCommandData(light_id="2", bri=100, intent="individual_fixture")
    def direct_owner_valid():
        return _direct_ws_owner_valid(socket)
    async def revoke():
        if context_change == "session":
            owner._sessions["fake-token"] = 0
        else:
            socket.headers["X-Tunnel-Origin"] = "cloudflare"
    if revocation_point == "queued":
        async with engine.lighting_transition_boundary.serialized():
            task = asyncio.create_task(_handle_light_command(
                app, data, None, context_valid=lambda: owner.valid_session(socket),
                direct_owner_valid=direct_owner_valid))
            await asyncio.sleep(0)
            await revoke()
        status = await task
    else:
        fixture, hook = {
            "read": (hue, "get_hook"), "worker": (hue, "send_hook"),
            "ack": (hue, "after_write_hook"), "persist": (engine, "persist_hook"),
        }[revocation_point]
        setattr(fixture, hook, revoke)
        status = await _handle_light_command(
            app, data, None, context_valid=lambda: owner.valid_session(socket),
            direct_owner_valid=direct_owner_valid)
    assert status == ("denied" if revocation_point in {"queued", "read"} else "uncertain")
    expected_write = [("2", {"bri": 100})]
    assert hue.calls == (expected_write if revocation_point in {"ack", "persist"} else [])
    assert engine.stamps == (expected_write if revocation_point == "persist" else [])
    assert engine._screen_sync.superseded == (["2"] if revocation_point == "persist" else [])
    assert engine._external_off_detected is soft_latch


@pytest.mark.parametrize("on", [False, True])
@pytest.mark.parametrize("expired", [False, True])
def test_owner_power_over_path_lighting(client, monkeypatch, on, expired):
    from datetime import timedelta
    engine, hue, inventory, calls, saved, headers, app = owner_lamps(client, monkeypatch)

    monkeypatch.setattr("backend.api.routes.lights._log_light_change", AsyncMock())
    engine._current_mode = "relax"
    engine._manual_override = True
    for item in inventory.values():
        item["state"]["on"] = not on
    for lid in ("1", "3", "4"):
        engine._state.transit_light_overrides[lid] = engine._now() + timedelta(seconds=-60 if expired else 60)
        engine._state.transit_light_targets[lid] = {"on": True, "bri": 80}
        engine._overrides._transit_owners[lid] = "transit"
    response = client.post("/api/lights/all", headers=headers, json={"on": on})
    assert response.json()["blocked"] == [], response.text
    assert response.json()["status"] == "ok"
    assert len(calls) == 6
    assert not engine._state.transit_light_overrides
    assert not engine._state.transit_light_targets
    assert all(item["state"]["on"] is on for item in inventory.values())
    assert engine._manual_override and engine._current_mode == "relax"


@pytest.mark.parametrize("interruption", ["newer", "external", "missing_ack", "mixed", "session"])
def test_group_power_preserves_other_decisions(client, monkeypatch, interruption):
    from datetime import timedelta
    engine, hue, inventory, calls, _, headers, _ = owner_lamps(client, monkeypatch)
    monkeypatch.setattr("backend.api.routes.lights._log_light_change", AsyncMock())
    engine._state.transit_light_overrides["3"] = engine._now() + timedelta(minutes=1)
    engine._overrides._transit_owners["3"] = "desk_exit_kitchen"
    original = hue.get_all_lights

    async def inventory_read():
        hue.get_all_lights = original
        lights = await original()
        if interruption == "newer":
            engine.mark_light_manual("3", {"on": True})
        elif interruption == "external":
            engine._applicator.external_owned_light_ids = lambda: {"3"}
        elif interruption == "session":
            owner._revoke_session(client.cookies[owner.COOKIE])
        return lights

    hue.get_all_lights = inventory_read
    if interruption == "missing_ack":
        send = hue._bridge.set_light
        hue._bridge.set_light = lambda lid, state: send(lid, state) if int(lid) != 3 else []
    command = {"on": False, "bri": 80} if interruption == "mixed" else {"on": False}
    result = client.post("/api/lights/all", headers=headers, json=command).json()
    assert result["status"] == "partial_failure"
    assert "3" in result["uncertain" if interruption == "missing_ack" else "blocked"]
    assert "3" in engine._state.transit_light_overrides
    if interruption == "session":
        assert not calls
    if interruption == "newer":
        assert engine._state.manual_light_targets["3"]["on"] is True
