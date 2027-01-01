"""Synthetic checks only. No Git, systemd or live credentials."""

import hashlib
import os
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api import operations_diagnostics as api
from backend.api.desk_diagnostics import settings
from backend.api.guest_gateway import _is_allowed_api
from backend.operations_status import SERVICES

_URL = "/api/diagnostics/operations"
_AUTH = {"Authorization": "Bearer " + "Z" * 43}
_VERIFIER = hashlib.sha256(b"Z" * 43).hexdigest().encode()
_SHA = "a" * 40


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "HOME_HUB_SERVER_TLS_CERTFILE", "test-cert")
    monkeypatch.setattr(settings, "HOME_HUB_SERVER_TLS_KEYFILE", "test-key")
    monkeypatch.setattr(settings, "HOME_HUB_SERVER_TLS_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "HOME_HUB_SERVER_TLS_PORT", 8443)
    monkeypatch.setattr(settings, "HOME_HUB_DESK_READ_SHA256", hashlib.sha256(b"D"*43).hexdigest())
    monkeypatch.setattr(api.host, "STATE_FILE", SimpleNamespace(exists=lambda: False))
    monkeypatch.setattr(api.host, "RETURNING_HOME_STATE_FILE", SimpleNamespace(exists=lambda: False))
    monkeypatch.setattr(api, "_read_verifier", Mock(return_value=_VERIFIER))
    monkeypatch.setattr(api, "_next_read", 0)
    monkeypatch.setattr(api, "release_enabled", lambda: False)
    monkeypatch.setattr(api.release_state, "snapshot", lambda: {"phase": "unknown"})
    monkeypatch.setattr(api, "collect_status", Mock(return_value={
        "checkout": _SHA, "marker": _SHA, "tracking": _SHA, "startup": _SHA,
        "tracked_clean": None, "branch_master": True, "private": "omit",
        "services": {unit: dict(state="active", transition_us=42, run_id=None, private="omit")
                     for unit in SERVICES},
    }))
    app = FastAPI()
    app.include_router(api.router)
    app.state.build_sha = _SHA
    with TestClient(app, base_url="https://127.0.0.1:8443") as test_client:
        yield test_client


def test_read(client):
    assert not _is_allowed_api("GET", _URL)
    assert _URL not in client.get("/openapi.json").json()["paths"]
    response = client.get(_URL, headers=_AUTH)
    assert response.status_code == 200
    api.collect_status.assert_called_once_with(_SHA)
    assert response.headers["cache-control"] == "private, no-store"
    data = response.json()
    assert set(data) == {"schema", "timestamp", "checkout", "marker", "tracking", "startup",
                         "tracked_clean", "branch_master", "services", "release", "release_enabled"}
    assert data["release_enabled"] is False
    assert data["release"] == {"phase": "unknown"}
    assert set(data["services"]) == set(SERVICES)
    assert data["schema"] == "operations.v1"
    assert datetime.fromisoformat(data["timestamp"]).utcoffset() == timedelta(0)
    assert data["tracked_clean"] is None and data["startup"] == _SHA
    assert "omit" not in response.text and _AUTH["Authorization"] not in response.text


@pytest.mark.parametrize(("method", "url", "headers", "status"), [
    ("POST", _URL, _AUTH, 405),
    ("GET", _URL, {}, 401),
    ("GET", _URL, {"Authorization": "Bearer " + "D"*43}, 401),
    ("GET", _URL, {"X-API-Key": "Z"*43}, 401),
    ("GET", _URL, list(_AUTH.items()) * 2, 401),
    ("GET", _URL, {**_AUTH, "Origin": "https://127.0.0.1:8443"}, 403),
    ("GET", _URL, {**_AUTH, "X-Tunnel-Origin": "cloudflare"}, 403),
    ("GET", _URL, {**_AUTH, "X-Forwarded-For": "127.0.0.1"}, 403),
    ("GET", _URL, {**_AUTH, "Host": "example.invalid"}, 403),
    ("GET", "http://127.0.0.1:8000" + _URL, _AUTH, 403),
    ("GET", _URL + "?view=other", _AUTH, 400),
    ("GET", _URL, {**_AUTH, "Content-Length": "2"}, 400),
])
def test_scope(client, method, url, headers, status):
    result = client.request(method, url, headers=headers, follow_redirects=False)
    assert result.status_code == status
    api.collect_status.assert_not_called()


def test_travel(client):
    client.app.state.travel_armed = True
    assert client.get(_URL, headers=_AUTH).status_code == 403
    api.collect_status.assert_not_called()


def test_overlap_and_revocation(client):
    with api._lock:
        assert client.get(_URL, headers=_AUTH).status_code == 429
    assert client.get(_URL, headers=_AUTH).status_code == 200
    assert client.get(_URL, headers=_AUTH).status_code == 429
    api._read_verifier.side_effect = FileNotFoundError
    assert client.get(_URL, headers=_AUTH).status_code == 404
    api.collect_status.assert_called_once()


def test_unavailable(client):
    api.collect_status.side_effect = RuntimeError("private")
    response = client.get(_URL, headers=_AUTH)
    assert response.status_code == 503 and "private" not in response.text
    assert not api._lock.locked()


@pytest.mark.skipif(os.name != "posix", reason="Latitude file permissions")
@pytest.mark.parametrize("variant", ["ok", "newline", "malformed", "long", "owner", "link", "mode"])
def test_private_verifier(tmp_path, monkeypatch, variant):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    folder = tmp_path / ".config" / "home-hub"
    folder.mkdir(parents=True)
    key = folder / "ops-read.sha256"
    data = {"newline": _VERIFIER+b"\n", "malformed": b"X"*64, "long": _VERIFIER+b"\n\n"}
    target = folder / "other" if variant == "link" else key
    target.write_bytes(data.get(variant, _VERIFIER))
    target.chmod(0o644 if variant == "mode" else 0o600)
    if variant == "link":
        key.symlink_to(target)
    if variant == "owner":
        monkeypatch.setattr(os, "getuid", lambda: -1)
    if variant in ("ok", "newline"):
        assert api._read_verifier() == _VERIFIER
    else:
        with pytest.raises((ValueError, OSError)):
            api._read_verifier()
