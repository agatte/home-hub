"""Synthetic verification only. No unit activation, CI access or live requests."""

import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api import routine_release as api
from backend.api.desk_diagnostics import settings
from backend.api.guest_gateway import _is_allowed_api

URL = "/api/operations/release"
BASE = "a" * 40
TARGET = "b" * 40
RUN = "23456789"


def signed(key, *, base=BASE, target=TARGET, stamp=None, run=RUN, domain="homehub-release-v1"):
    stamp = stamp or str(int(time.time()))
    message = f"{domain}\n{base}\n{target}\n{stamp}\n{run}".encode("ascii")
    return {"X-Release-Base": base, "X-Release-Target": target, "X-Release-Time": stamp,
            "X-Release-Run": run, "X-Release-Signature": key.sign(message).hex()}


@pytest.fixture
def rig(monkeypatch):
    monkeypatch.setattr(settings, "HOME_HUB_SERVER_TLS_CERTFILE", "test")
    monkeypatch.setattr(settings, "HOME_HUB_SERVER_TLS_KEYFILE", "test")
    monkeypatch.setattr(settings, "HOME_HUB_SERVER_TLS_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "HOME_HUB_SERVER_TLS_PORT", 8443)
    monkeypatch.setattr(api.host, "STATE_FILE", SimpleNamespace(exists=lambda: False))
    monkeypatch.setattr(api.host, "RETURNING_HOME_STATE_FILE", SimpleNamespace(exists=lambda: False))
    key = Ed25519PrivateKey.generate()
    verifier = Mock(return_value=key.public_key().public_bytes_raw())
    monkeypatch.setattr(api, "_public_key", verifier)
    reserve = Mock(return_value=True)
    transition = Mock()
    monkeypatch.setattr(api.release_state, "reserve", reserve)
    monkeypatch.setattr(api.release_state, "transition", transition)
    run = Mock()
    monkeypatch.setattr(api, "subprocess", SimpleNamespace(run=run, DEVNULL=subprocess.DEVNULL))
    monkeypatch.setattr(os, "getuid", lambda: 1000, raising=False)
    app = FastAPI()
    app.include_router(api.router)
    app.state.bootstrap_ready, app.state.build_sha = True, BASE
    app.state.automation = SimpleNamespace(current_mode="working")
    app.state.gameday = SimpleNamespace(provider_health=lambda: {"live_summary_required": False})
    with TestClient(app, base_url="https://127.0.0.1:8443", follow_redirects=False) as client:
        yield SimpleNamespace(client=client, key=key, headers=signed(key), state=app.state,
                              reserve=reserve, transition=transition, run=run, verifier=verifier)


def test_exact_request(rig):
    assert not _is_allowed_api("POST", URL)
    assert URL not in rig.client.get("/openapi.json").json()["paths"]
    response = rig.client.post(URL, headers=rig.headers)
    assert response.status_code == 202
    assert response.json() == {"target": TARGET, "phase": "queued"}
    assert "no-store" in response.headers["Cache-Control"]
    rig.reserve.assert_called_once_with(BASE, TARGET, RUN, rig.headers["X-Release-Time"])
    rig.run.assert_called_once()
    cmd = rig.run.call_args.args[0]
    assert cmd[:4] == ["/usr/bin/systemd-run", "--user", "--collect", "--unit=home-hub-routine-release"]
    assert "--property=RuntimeMaxSec=30min" in cmd
    assert f"--working-directory={api._ROOT}" in cmd
    assert cmd[-6:] == [str(api._ROOT/"venv/bin/python"), "-B", "-m",
                        "backend.routine_release_worker", BASE, TARGET]
    assert rig.headers["X-Release-Signature"] not in str(rig.run.call_args)


@pytest.mark.parametrize("url,headers,status", [
    (URL+"/", {}, 404), (URL+"?cmd=a", {}, 400),
    ("http://127.0.0.1:8000"+URL, {}, 403),
    (URL, {"Cookie":"a=b"}, 403), (URL, {"Origin":"https://127.0.0.1:8443"}, 403),
    (URL, {"Authorization":"Bearer " + "d"*43}, 403), (URL, {"X-Forwarded-For":"127.0.0.1"}, 403),
    (URL, {"X-Release-Run":"01"}, 401), (URL, {"X-Release-Run":"999"}, 401),
    (URL, {"X-Release-Base":"a"*39}, 401), (URL, {"X-Release-Target":"c"*40}, 401),
    (URL, {"X-Release-Signature":"f"*128}, 401),
])
def test_narrow_scope(rig, url, headers, status):
    response = rig.client.post(url, headers={**rig.headers, **headers})
    assert response.status_code == status
    assert rig.headers["X-Release-Signature"] not in response.text
    rig.reserve.assert_not_called()
    rig.run.assert_not_called()


def test_signed_reviewed_app(rig):
    headers = signed(rig.key, domain="homehub-release-reviewed-v2")
    assert set(headers) == set(rig.headers)
    response = rig.client.post(URL, headers=headers)
    assert response.status_code == 202
    rig.reserve.assert_called_once_with(BASE, TARGET, RUN, headers["X-Release-Time"])
    rig.run.assert_called_once()
    assert rig.run.call_args.args[0][-4:] == [
        "backend.routine_release_worker", "--reviewed-app", BASE, TARGET,
    ]


def test_unsigned_header_cannot_promote_v1(rig):
    response = rig.client.post(URL, headers={**rig.headers, "X-Reviewed-App": "true"})
    assert response.status_code == 202
    assert "--reviewed-app" not in rig.run.call_args.args[0]


def test_reviewed_proof_must_cover_exact_request(rig):
    headers = signed(rig.key, domain="homehub-release-reviewed-v2")
    for field, changed in [("Base", "e"*40), ("Target", "f"*40), ("Run", "12345"),
                           ("Time", str(int(headers["X-Release-Time"]) - 1))]:
        bad = {**headers, f"X-Release-{field}": changed}
        assert rig.client.post(URL, headers=bad).status_code == 401
    assert rig.client.post(URL, headers=signed(rig.key, domain="homehub-release-v2")).status_code == 401
    rig.reserve.assert_not_called()
    rig.run.assert_not_called()


def test_rejections(rig):
    send = rig.client.post
    assert rig.client.get(URL).status_code == 405
    assert send(URL, headers=rig.headers, content=b"a").status_code == 400
    dup = [*rig.headers.items(), ("X-Release-Target", TARGET)]
    assert send(URL, headers=dup).status_code == 401
    for offset in (-120, 120):
        assert send(URL, headers=signed(rig.key, stamp=str(int(time.time())+offset))).status_code == 401
    assert send(URL, headers=signed(rig.key, base="e"*40)).status_code == 409
    assert send(URL, headers=signed(rig.key, target=BASE)).status_code == 409
    rig.verifier.side_effect = FileNotFoundError
    assert send(URL, headers=rig.headers).status_code == 404
    rig.reserve.assert_not_called()
    rig.run.assert_not_called()


@pytest.mark.parametrize("key,value", [
    ("bootstrap_ready", False), ("travel_armed", True),
    ("automation", SimpleNamespace(host_return_hold_active=True)),
    ("automation", SimpleNamespace(current_mode="sleeping")),
    ("automation", SimpleNamespace(current_mode="gameday")),
    ("gameday", SimpleNamespace(provider_health=lambda: {"live_summary_required":True})),
])
def test_hold(rig,key,value):
    setattr(rig.state, key, value)
    assert rig.client.post(URL, headers=rig.headers).status_code == 409
    rig.reserve.assert_not_called()


def test_replay_and_failed_launch(rig):
    rig.reserve.side_effect = [True, False]
    rig.run.side_effect = subprocess.TimeoutExpired("private", 8)
    result = rig.client.post(URL, headers=rig.headers)
    assert result.status_code == 503 and "private" not in result.text
    rig.transition.assert_called_once_with(BASE, TARGET, "uncertain")
    assert rig.client.post(URL, headers=rig.headers).status_code == 409
    rig.run.assert_called_once()


@pytest.mark.skipif(os.name != "posix", reason="Linux verifier permissions")
def test_activation(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    directory = tmp_path / ".config/home-hub"
    directory.mkdir(parents=True)
    path = directory / "release-v1.pub"
    path.write_bytes(b"a"*64+b"\n")
    path.chmod(0o600)
    assert api._public_key() == bytes.fromhex("a"*64)
    path.chmod(0o644)
    with pytest.raises(ValueError):
        api._public_key()
