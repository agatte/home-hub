from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.auth import require_direct_owner
from backend.api.routes.sonos import router
from backend.services.sonos_service import SonosService


@pytest.fixture
def player():
    app = FastAPI()
    app.include_router(router)
    app.state.sonos = service = SonosService()
    service._connected = True
    service._device = device = Mock(available_actions=["SeekTime"])
    device.get_current_transport_info.return_value = {"current_transport_state": "PAUSED_PLAYBACK"}
    device.get_current_track_info.return_value = {"title": "One", "duration": "0:03:20"}
    body = dict(track="One", artist="", album="", duration=200, position=61)
    with TestClient(app) as client:
        yield app, client, device, body


def test_owner_seek_only(player):
    app, client, device, body = player
    assert client.post("/api/sonos/seek", json=body).status_code == 403
    device.seek.assert_not_called()
    app.dependency_overrides[require_direct_owner] = lambda: None
    for invalid in (-1, 200, True, 1.5):
        assert client.post("/api/sonos/seek", json={**body, "position": invalid}).status_code == 422
    assert client.post("/api/sonos/seek", json=body).json() == {"status": "sent"}
    device.seek.assert_called_once_with(position="0:01:01")
    device.play.assert_not_called()


def test_stale_and_unsupported(player):
    app, client, device, body = player
    app.dependency_overrides[require_direct_owner] = lambda: None
    assert client.post("/api/sonos/seek", json={**body, "track": "Two"}).json()["status"] == "changed"
    device.available_actions = ["SeekTrackNr"]
    assert client.post("/api/sonos/seek", json=body).json()["status"] == "unsupported"
    device.seek.assert_not_called()
    device.available_actions = ["SeekTime"]
    device.seek.side_effect = TimeoutError()
    assert client.post("/api/sonos/seek", json=body).json()["status"] == "unconfirmed"
    device.seek.assert_called_once()
