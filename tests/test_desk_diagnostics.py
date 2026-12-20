from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

import run
from backend.api import desk_diagnostics as api
from backend.api.guest_gateway import _is_allowed_api

_LIVE = "/api/diagnostics/desk/live"
_HISTORY = "/api/diagnostics/desk/history"
_AUTH = {"Authorization": "Bearer " + "A" * 43}
_START = "2026-12-19T18:00:00Z"
_END = "2026-12-19T19:00:00Z"
_SNAPSHOT = {
    "captured_at": _START,
    "room": {"mode": "general", "source": "schedule"},
    "desk": {"mode": "gaming", "qualified": True},
    "desktop": {"committed": "gaming", "game": "league_of_legends", "fresh": True},
    "screen": {"fresh": False, "swatches": []},
    "hue": {"fresh": False},
}


class _HistoryUnavailable(Exception):
    pass


@pytest.fixture
def server_app(monkeypatch):
    provider_module = ModuleType("backend.services.desk_history")
    provider_module.DeskHistoryUnavailable = _HistoryUnavailable
    monkeypatch.setitem(sys.modules, provider_module.__name__, provider_module)
    monkeypatch.setattr(api.settings, "HOME_HUB_SERVER_TLS_CERTFILE", "disposable-cert")
    monkeypatch.setattr(api.settings, "HOME_HUB_SERVER_TLS_KEYFILE", "disposable-key")
    monkeypatch.setattr(api.settings, "HOME_HUB_SERVER_TLS_HOST", "127.0.0.1")
    monkeypatch.setattr(api.settings, "HOME_HUB_SERVER_TLS_PORT", 8443)
    monkeypatch.setattr(api.settings, "HOME_HUB_DESK_READ_SHA256", hashlib.sha256(b"A" * 43).hexdigest())
    monkeypatch.setattr(api.host, "STATE_FILE", SimpleNamespace(exists=lambda: False))
    monkeypatch.setattr(api.host, "RETURNING_HOME_STATE_FILE", SimpleNamespace(exists=lambda: False))
    app = FastAPI()
    app.include_router(api.router)
    app.state.desk_history = SimpleNamespace(
        sample=AsyncMock(return_value=_SNAPSHOT),
        history=AsyncMock(return_value=[_SNAPSHOT]),
    )
    return app


@pytest.fixture
def client(server_app):
    with TestClient(server_app, base_url="https://127.0.0.1:8443") as client:
        yield client


def test_read_scope_and_shared_payload(client, server_app):
    assert _is_allowed_api("GET", _LIVE) is False
    assert _is_allowed_api("GET", _HISTORY) is False
    assert _LIVE not in client.get("/openapi.json").json()["paths"]
    assert client.post(_LIVE, headers=_AUTH).status_code == 405
    response = client.get(_LIVE, headers=_AUTH)
    assert response.json() == _SNAPSHOT
    assert response.headers["cache-control"] == "private, no-store"
    server_app.state.desk_history.sample.assert_awaited_once_with(server_app.state)

    response = client.get(_HISTORY, headers=_AUTH, params={"start": _START, "end": _END, "limit": 1})
    assert response.json() == {
        "snapshots": [_SNAPSHOT],
        "start": "2026-12-19T18:00:00+00:00",
        "end": "2026-12-19T19:00:00+00:00",
        "limit": 1,
        "limit_reached": True,
        "cadence_seconds": 5,
        "gap_after_seconds": 12,
        "retention_days": 7,
    }
    server_app.state.desk_history.history.assert_awaited_once_with(
        datetime(2026, 12, 19, 18, tzinfo=timezone.utc),
        datetime(2026, 12, 19, 19, tzinfo=timezone.utc),
        1,
    )


@pytest.mark.parametrize(("url", "headers", "status"), [
    (_LIVE, {}, 401),
    (_LIVE, {"x-api-key": "A" * 43, "cookie": "session=synthetic"}, 401),
    (_LIVE, {"Authorization": "Bearer " + "B" * 43}, 401),
    (_LIVE, list(_AUTH.items()) * 2, 401),
    (_LIVE, {**_AUTH, "Host": "127.0.0.1"}, 403),
    (_LIVE, {**_AUTH, "Host": "127.0.0.1:8443", "Origin": "https://127.0.0.1:8443"}, 403),
    (_LIVE, {**_AUTH, "X-Tunnel-Origin": "cloudflare"}, 403),
    (_LIVE, {**_AUTH, "Forwarded": "proto=https"}, 403),
    (_LIVE, {**_AUTH, "X-Forwarded-Proto": "https"}, 403),
    ("http://127.0.0.1:8443" + _LIVE, _AUTH, 403),
    ("https://127.0.0.1:8000" + _LIVE, {**_AUTH, "Host": "127.0.0.1:8443"}, 403),
])
def test_denies_wrong_credential_or_ingress(client, server_app, url, headers, status):
    response = client.get(url, headers=headers)
    assert response.status_code == status
    assert "no-store" in response.headers["cache-control"]
    server_app.state.desk_history.sample.assert_not_called()


def test_default_disabled_and_missing_provider(client, server_app, monkeypatch):
    server_app.state.desk_history = None
    assert client.get(_LIVE, headers=_AUTH).status_code == 503
    monkeypatch.setattr(api.settings, "HOME_HUB_DESK_READ_SHA256", "")
    assert client.get(_LIVE, headers=_AUTH).status_code == 404


@pytest.mark.parametrize("params", [
    {"start": "2026-12-19T18:00:00", "end": _END},
    {"start": _END, "end": _START},
    {"start": _START, "end": "2026-12-29T19:00:00Z"},
    {"start": _START, "end": _END, "limit": 721},
    {"start": _START, "end": _END, "limit": 0},
    {"start": _START, "end": _END, "limit": [2, 3]},
    {"start": _START, "end": _END, "extra": "synthetic"},
])
def test_invalid_windows_do_not_call_history(client, server_app, params):
    response = client.get(_HISTORY, headers=_AUTH, params=params)
    assert response.status_code == 422
    assert "no-store" in response.headers["cache-control"]
    server_app.state.desk_history.history.assert_not_called()


@pytest.mark.parametrize(("change", "status"), [
    ("travel", 403), ("returning", 403), ("verifier", 404), ("producer", 503),
])
def test_rechecks_access_after_wait(client, server_app, monkeypatch, change, status):
    async def after_await(_state):
        if change == "travel":
            server_app.state.travel_armed = True
        elif change == "returning":
            monkeypatch.setattr(api.host, "RETURNING_HOME_STATE_FILE",
                                SimpleNamespace(exists=lambda: True))
        elif change == "verifier":
            monkeypatch.setattr(api.settings, "HOME_HUB_DESK_READ_SHA256", "")
        else:
            server_app.state.desk_history = None
        return _SNAPSHOT

    server_app.state.desk_history.sample.side_effect = after_await
    response = client.get(_LIVE, headers=_AUTH)
    assert response.status_code == status
    assert "league_of_legends" not in response.text
    assert "no-store" in response.headers["cache-control"]


def test_provider_errors_do_not_expose_internal_messages(client, server_app):
    server_app.state.desk_history.sample.side_effect = _HistoryUnavailable("private details")
    response = client.get(_LIVE, headers=_AUTH)
    assert response.status_code == 503
    assert "private details" not in response.text


@pytest.fixture
def reader(monkeypatch):
    path = Path(__file__).resolve().parents[1] / "scripts/homehub-desk-read.py"
    spec = importlib.util.spec_from_file_location("desk_read_client", path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


def test_cli_setup_repins_rotate_verifier_and_fixed_reads(reader, monkeypatch, capsys):
    previous = reader.Profile("c" * 64, "T" * 43)
    writes, reads = [], []
    monkeypatch.setattr(reader, "_profile_path", lambda: Path("disposable-profile"))
    monkeypatch.setattr(reader, "_load_profile", lambda _path: previous)
    monkeypatch.setattr(reader, "_save_profile", lambda _path, profile: writes.append(profile))
    monkeypatch.setattr(reader, "_read", lambda profile, path: reads.append((profile, path)) or {"ok": True})
    monkeypatch.setattr(reader.secrets, "token_urlsafe", lambda count: "R" * 43 if count == 32 else None)
    assert reader.main(["setup", "--leaf-sha256", "0" * 64]) == 0
    assert reader.main(["setup", "--leaf-sha256", "1" * 64, "--rotate"]) == 0
    assert reader.main(["verifier"]) == 0
    assert reader.main([]) == 0
    assert reader.main(["history", _START, _END, "--limit", "3"]) == 0

    assert writes == [reader.Profile("0" * 64, "T" * 43), reader.Profile("1" * 64, "R" * 43)]
    assert reads[0] == (previous, _LIVE)
    history_url = urlsplit(reads[1][1])
    assert history_url.path == _HISTORY and not history_url.netloc
    assert parse_qs(history_url.query) == {
        "start": ["2026-12-19T18:00:00+00:00"],
        "end": ["2026-12-19T19:00:00+00:00"],
        "limit": ["3"],
    }
    out = capsys.readouterr().out
    assert "T" * 43 not in out and "R" * 43 not in out
    assert json.loads(out.splitlines()[2]) == {"sha256": hashlib.sha256(b"T" * 43).hexdigest()}


@pytest.mark.skipif(sys.platform != "win32", reason="uses Windows DPAPI in memory only")
def test_dpapi_synthetic_round_trip(reader):
    raw = b"disposable synthetic bytes"
    sealed = reader._dpapi(raw, protect=True)
    assert raw not in sealed
    assert reader._dpapi(sealed, protect=False) == raw


def _openssl_credentials(tmp_path):
    openssl = shutil.which("openssl")
    if openssl is None and sys.platform == "win32":
        git = Path(os.environ["ProgramFiles"]) / "Git"
        candidates = [git / folder / "bin/openssl.exe" for folder in ("mingw64", "usr")]
        openssl = next((str(candidate) for candidate in candidates if candidate.is_file()), None)
    if openssl is None:
        pytest.skip("OpenSSL CLI required for the disposable loopback TLS proof")

    def command(*args):
        subprocess.run([openssl, *args], cwd=tmp_path, check=True, capture_output=True,
                       timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    command("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
            "-subj", "/CN=Desk reader synthetic root", "-keyout", "ca.key", "-out", "ca.pem")
    command("req", "-new", "-newkey", "rsa:2048", "-nodes",
            "-subj", "/CN=Desk reader synthetic leaf", "-keyout", "leaf.key", "-out", "leaf.csr")
    (tmp_path / "index").write_text("", encoding="ascii")
    (tmp_path / "serial").write_text("01\n", encoding="ascii")
    (tmp_path / "ca.cnf").write_text(
        "[ ca ]\ndefault_ca = test_ca\n[test_ca]\ndatabase = index\nserial = serial\n"
        "new_certs_dir = .\ncertificate = ca.pem\nprivate_key = ca.key\n"
        "default_md = sha256\npolicy = cn_only\nunique_subject = no\n"
        "[cn_only]\ncommonName = supplied\n",
        encoding="ascii",
    )

    now = datetime.now(timezone.utc)
    for name, address, start, end in (
        ("valid", "127.0.0.1", now - timedelta(hours=1), now + timedelta(days=1)),
        ("wrong-ip", "127.0.0.2", now - timedelta(hours=1), now + timedelta(days=1)),
        ("expired", "127.0.0.1", now - timedelta(days=2), now - timedelta(days=1)),
    ):
        (tmp_path / "san.cnf").write_text(
            "[leaf]\nbasicConstraints=critical,CA:FALSE\nextendedKeyUsage=serverAuth\n"
            f"subjectAltName=IP:{address}\n", encoding="ascii",
        )
        command("ca", "-batch", "-notext", "-config", "ca.cnf", "-extfile", "san.cnf",
                "-extensions", "leaf", "-in", "leaf.csr", "-out", f"{name}.pem",
                "-startdate", start.strftime("%y%m%d%H%M%SZ"),
                "-enddate", end.strftime("%y%m%d%H%M%SZ"))
    return tmp_path


@pytest.mark.asyncio
async def test_real_dual_listener_and_pin_ip_validity(server_app, reader, monkeypatch, tmp_path):
    certs = _openssl_credentials(tmp_path)

    def fingerprint(name):
        cert = (certs / f"{name}.pem").read_text(encoding="ascii")
        return hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert)).hexdigest()

    with socket.socket() as available:
        available.bind(("127.0.0.1", 0))
        tls_port = available.getsockname()[1]
    monkeypatch.setattr(api.settings, "HOME_HUB_SERVER_TLS_PORT", tls_port)
    monkeypatch.setattr(reader, "_HOST", "127.0.0.1")
    monkeypatch.setattr(reader, "_PORT", tls_port)

    requests = []

    @server_app.middleware("http")
    async def track(request, call_next):
        requests.append((request.scope["scheme"], request.scope["server"]))
        return await call_next(request)

    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(certs / "valid.pem", certs / "leaf.key")
    config = uvicorn.Config(server_app, host="127.0.0.1", port=0, proxy_headers=False,
                            log_level="critical", access_log=False)
    listener = run.DualTransportServer(config, tls, "127.0.0.1", tls_port)
    task = asyncio.create_task(listener.serve())
    try:
        for _ in range(200):
            if listener.started and len(listener.servers) == 2:
                break
            if task.done():
                await task
            await asyncio.sleep(0.01)
        assert listener.started and len(listener.servers) == 2
        http_port = listener.servers[0].sockets[0].getsockname()[1]
        async with httpx.AsyncClient(trust_env=False) as client:
            plain = await client.get(
                f"http://127.0.0.1:{http_port}{_LIVE}",
                headers={**_AUTH, "Host": f"127.0.0.1:{tls_port}", "X-Forwarded-Proto": "https"},
            )
        assert plain.status_code == 403
        assert await asyncio.to_thread(
            reader._read, reader.Profile(fingerprint("valid"), "A" * 43), _LIVE,
        ) == _SNAPSHOT
        with pytest.raises(reader.ReaderError, match="unexpected TLS certificate"):
            await asyncio.to_thread(reader._read, reader.Profile("0" * 64, "A" * 43), _LIVE)

        for name, message in (("wrong-ip", "IP address mismatch"), ("expired", "expired")):
            tls.load_cert_chain(certs / f"{name}.pem", certs / "leaf.key")
            with pytest.raises(ssl.SSLCertVerificationError, match=message):
                await asyncio.to_thread(
                    reader._read, reader.Profile(fingerprint(name), "A" * 43), _LIVE,
                )
        # Mismatches fail before Uvicorn receives an HTTP request with credentials.
        assert requests == [("http", ("127.0.0.1", http_port)), ("https", ("127.0.0.1", tls_port))]
    finally:
        listener.should_exit = True
        await asyncio.wait_for(task, 5)
