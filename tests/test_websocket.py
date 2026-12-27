"""
Tests for WebSocket protocol — connection, messages, malformed input handling.

Tests use a fake app without service lifespan or devices.
"""
import json

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi.websockets import WebSocketDisconnect

from backend.api import owner_session
from backend.api.routes.automation import get_status
from backend.main import websocket_endpoint
from tests.support.socket_automation import socket_automation


@pytest.fixture(scope="module")
def client():
    """Use the real endpoint with a fake app, without service lifespan."""
    fake_app = FastAPI()
    async def connect(socket):
        await socket.accept()
    fake_app.state.ws_manager = SimpleNamespace(connect=connect, disconnect=Mock())
    fake_app.state.hue = SimpleNamespace(connected=False)
    fake_app.state.sonos = SimpleNamespace(connected=False)
    fake_app.state.build_id = "test"
    fake_app.state.automation = socket_automation()
    fake_app.add_api_websocket_route("/ws", websocket_endpoint)
    with TestClient(fake_app, raise_server_exceptions=False) as c:
        yield c


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("house_state", "activity"),
    [("home", "general"), ("away", None), ("sleeping", None)],
)
async def test_initial_websocket_mode_snapshot_is_fresh_and_read_only(
    house_state, activity
):
    """Exercise the handshake without lifespan, bridges, sockets, or commands."""
    manager = SimpleNamespace(connect=AsyncMock(), disconnect=Mock())
    automation = SimpleNamespace(
        current_mode="idle",
        mode_source="test",
        manual_override=True,
        override_mode="idle",
        override_source="guest",
        override_user_owned=True,
        last_activity_change=None,
        manual_light_overrides=set(),
        enabled=True,
        dnd_status=lambda: {
            "enabled": True, "expiry_utc": "2030-01-02T01:02:00Z", "minutes_remaining": 26,
        },
        house_state=house_state,
        activity=activity,
        get_time_period=lambda: "afternoon",
    )
    state = SimpleNamespace(
        ws_manager=manager,
        hue=SimpleNamespace(connected=False),
        sonos=SimpleNamespace(connected=False),
        automation=automation,
        build_id="test-build",
    )
    websocket = SimpleNamespace(
        app=SimpleNamespace(state=state),
        send_text=AsyncMock(),
        receive_text=AsyncMock(side_effect=WebSocketDisconnect()),
    )

    await websocket_endpoint(websocket)

    frames = [
        json.loads(call.args[0])
        for call in websocket.send_text.await_args_list
    ]
    assert [frame["type"] for frame in frames] == [
        "connection_status", "mode_update"
    ]
    assert frames[1]["data"]["house_state"] == house_state
    assert frames[1]["data"]["activity"] == activity
    status = await get_status(SimpleNamespace(app=websocket.app))
    data = frames[1]["data"]
    assert data["mode"] == status.current_mode == "idle"
    assert data["source"] == status.mode_source == "test"
    assert data["manual_override"] is status.manual_override is True
    assert data["override_source"] == status.override_source == "guest"
    assert data["override_user_owned"] is status.override_user_owned is True
    assert data["dnd_enabled"] is status.dnd_enabled is True
    assert data["dnd_expiry_utc"] == status.dnd_expiry_utc == "2030-01-02T01:02:00Z"
    assert data["dnd_minutes_remaining"] == status.dnd_minutes_remaining == 26
    manager.connect.assert_awaited_once_with(websocket)
    manager.disconnect.assert_called_once_with(websocket)


class TestWebSocketConnection:
    """Test WebSocket connect and initial messages."""

    def test_ws_connects_and_sends_status(self, client):
        with client.websocket_connect("/ws") as ws:
            msg = json.loads(ws.receive_text())
            assert msg["type"] == "connection_status"
            assert "hue" in msg["data"]
            assert "sonos" in msg["data"]
            assert "build_id" in msg["data"]

    def test_ws_sends_mode_update(self, client):
        with client.websocket_connect("/ws") as ws:
            ws.receive_text()  # connection_status
            msg = json.loads(ws.receive_text())
            assert msg["type"] == "mode_update"
            assert "mode" in msg["data"]
            assert "source" in msg["data"]
            assert "manual_override" in msg["data"]
            assert msg["data"]["override_user_owned"] is False
            assert msg["data"]["dnd_enabled"] is False
            # A newly opened WS must provide a fresh lifecycle snapshot.
            assert msg["data"]["house_state"] in {
                "away", "home", "winding_down", "sleeping"
            }
            assert "activity" in msg["data"]
            if msg["data"]["house_state"] in {"away", "sleeping"}:
                assert msg["data"]["activity"] is None

    @pytest.mark.parametrize("raw,validation_error", [
        ("this is not json{{{", False), ('{"type":"bogus","data":{}}', True),
    ])
    def test_ws_replies_after_bad_input(self, client, raw, validation_error):
        with client.websocket_connect("/ws") as ws:
            ws.receive_json()  # connection_status
            ws.receive_json()  # mode_update
            ws.send_text(raw)
            ws.send_json({"type": "light_command", "data": {"light_id": "1", "bri": 200}})
            if validation_error:
                assert ws.receive_json()["data"]["reason"] == "validation"
            assert ws.receive_json() == {"type": "error", "data": {"reason": "unauthorized"}}


INVALID_COMMANDS = [
    ("light_command", {"light_id": "1", "bri": 9999}, "less_than_equal"),
    ("sonos_command", {"action": "volume"}, "value_error"),
    ("sonos_command", {"action": "bogus"}, "literal_error"),
    ("light_command", {"light_id": "1", "bri": 100, "wat": "x"}, "extra_forbidden"),
    ("light_command", {"light_id": "1"}, "value_error"),
]


@pytest.fixture
def owner_socket(client, monkeypatch):
    """Use a synthetic owner session and record dispatch without any devices."""
    monkeypatch.setattr(owner_session.settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS", "https://hub.example")
    monkeypatch.setitem(owner_session._sessions, "synthetic-owner", owner_session.time.monotonic() + 60)
    headers = {"origin": "https://hub.example", "cookie": f"{owner_session.COOKIE}=synthetic-owner"}
    light = AsyncMock(return_value="acknowledged")
    sonos = AsyncMock()
    monkeypatch.setattr("backend.main._handle_light_command", light)
    monkeypatch.setattr("backend.main._handle_sonos_command", sonos)
    with client.websocket_connect("wss://hub.example/ws", headers=headers) as ws:
        assert ws.receive_json()["data"]["light_command_results"] is True
        assert ws.receive_json()["type"] == "mode_update"
        yield ws, light, sonos


class TestWebSocketValidation:
    @pytest.mark.parametrize("kind,data", [
        *((kind, data) for kind, data, _ in INVALID_COMMANDS),
        ("light_command", {"light_id": "1", "bri": 100}),
        ("light_command", {"light_id": 1, "bri": 100}),
        ("sonos_command", {"action": "volume", "volume": 15}),
        ("sonos_command", {"action": "pause"}),
    ])
    def test_unauthorized_before_validation(self, client, kind, data):
        with client.websocket_connect("/ws") as ws:
            assert ws.receive_json()["data"]["light_command_results"] is False
            assert ws.receive_json()["type"] == "mode_update"
            ws.send_json({"type": kind, "data": data})
            ws.send_json({"type": "bogus"})
            assert ws.receive_json() == {"type": "error", "data": {"reason": "unauthorized"}}

    @pytest.mark.parametrize("kind,data,error", INVALID_COMMANDS)
    def test_rejects_invalid_owner_command(self, owner_socket, kind, data, error):
        ws, light, sonos = owner_socket
        ws.send_json({"type": kind, "data": data})
        # A silently accepted payload must fail this assertion instead of hanging the test.
        ws.send_json({"type": "bogus"})
        response = ws.receive_json()
        assert response["type"] == "error"
        assert response["data"]["reason"] == "validation"
        assert response["data"]["details"][0]["type"] == error
        light.assert_not_awaited()
        sonos.assert_not_awaited()

    @pytest.mark.parametrize("light_id", [1, "1"])
    def test_owner_commands_dispatch_and_normalize_light_id(self, owner_socket, light_id):
        ws, light, sonos = owner_socket
        ws.send_json({"type": "light_command", "data": {"light_id": light_id, "bri": 100}})
        ws.send_json({"type": "sonos_command", "data": {"action": "volume", "volume": 15}})
        ws.send_json({"type": "sonos_command", "data": {"action": "pause"}})
        ws.send_json({"type": "light_command", "data": {
            "light_id": light_id, "bri": 110, "command_id": "fixture1",
        }})
        ws.send_json({"type": "bogus"})
        assert ws.receive_json() == {
            "type": "light_command_result",
            "data": {"command_id": "fixture1", "light_id": "1", "status": "acknowledged"},
        }
        assert [(c.args[1].light_id, c.args[1].bri) for c in light.await_args_list] == [
            ("1", 100), ("1", 110),
        ]
        assert [(c.args[1].action, c.args[1].volume) for c in sonos.await_args_list] == [
            ("volume", 15), ("pause", None),
        ]
