import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from backend.api import apartment_walkthrough, owner_session
from backend.main import app

_URL = "/api/owner/apartment-walkthrough"
_PROBE = {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "same-origin", "Sec-Fetch-Dest": "empty"}
_FRAME = {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "iframe"}


@pytest.fixture
def walkthrough(monkeypatch, tmp_path):
    package = tmp_path / "walkthrough.html"
    package.write_text("<!doctype html><title>Private fixture</title>", encoding="utf-8")
    settings = owner_session.settings
    monkeypatch.setattr(settings, "HOME_HUB_APARTMENT_WALKTHROUGH_FILE", str(package))
    monkeypatch.setattr(settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS", "https://home.example")
    monkeypatch.setattr(owner_session, "SESSION_DB_PATH", tmp_path / "sessions.sqlite3")
    monkeypatch.setattr(owner_session, "_sessions", {"fixture-owner": time.monotonic() + 60})
    return TestClient(app, base_url="https://home.example"), package


def test_walkthrough_resolves_one_file_and_only_downloads_when_framed(walkthrough):
    client, package = walkthrough
    client.cookies.set(owner_session.COOKIE, "fixture-owner")
    probe = client.head(_URL, headers=_PROBE)
    assert probe.status_code == 204
    assert probe.content == b""
    assert client.get(_URL, headers=_PROBE).status_code == 404

    response = client.get(_URL, headers=_FRAME)
    assert response.status_code == 200
    assert response.content == package.read_bytes()
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-frame-options"] == "SAMEORIGIN"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "sandbox allow-scripts;" in response.headers["content-security-policy"]
    assert "default-src 'none';" in response.headers["content-security-policy"]
    assert "frame-ancestors 'self'" in response.headers["content-security-policy"]

    assert client.get(f"{_URL}/other.html", headers=_FRAME).status_code == 404
    assert client.get(_URL, headers={**_FRAME, "Sec-Fetch-Dest": "document"}).status_code == 404


@pytest.mark.parametrize("site", ["same-site", "cross-site", "none"])
def test_walkthrough_rejects_non_same_origin_sites(walkthrough, site):
    client, _ = walkthrough
    client.cookies.set(owner_session.COOKIE, "fixture-owner")
    assert client.get(_URL, headers={**_FRAME, "Sec-Fetch-Site": site}).status_code == 404
    assert client.get(_URL, headers={"Host": "other.example", **_FRAME}).status_code == 404
    assert client.get(_URL, headers={"Origin": "https://other.example", **_FRAME}).status_code == 404
    assert client.get(_URL, headers={"Origin": "null", **_FRAME}).status_code == 404
    assert client.get(_URL, headers={"X-Forwarded-For": "127.0.0.1", **_FRAME}).status_code == 404


def test_walkthrough_rejects_unauthenticated_requests(walkthrough):
    client, _ = walkthrough
    assert client.head(_URL, headers=_PROBE).status_code == 404
    assert client.get(_URL, headers=_FRAME).status_code == 404


@pytest.mark.parametrize("kind", ["disabled", "missing", "relative", "directory", "empty"])
def test_walkthrough_is_unavailable_without_an_eligible_file(walkthrough, monkeypatch, kind):
    client, package = walkthrough
    directory = package.with_name("directory.html")
    directory.mkdir()
    empty = package.with_name("empty.html")
    empty.touch()
    configured = {
        "disabled": "",
        "missing": str(package.with_name("missing.html")),
        "relative": package.name,
        "directory": str(directory),
        "empty": str(empty),
    }[kind]
    monkeypatch.setattr(owner_session.settings, "HOME_HUB_APARTMENT_WALKTHROUGH_FILE", configured)
    client.cookies.set(owner_session.COOKIE, "fixture-owner")
    assert client.head(_URL, headers=_PROBE).status_code == 404
    assert client.get(_URL, headers=_FRAME).status_code == 404


def test_walkthrough_checks_owner_session_on_asgi_loop(walkthrough, monkeypatch):
    client, _ = walkthrough
    client.cookies.set(owner_session.COOKIE, "fixture-owner")
    original = apartment_walkthrough.valid_same_origin_owner_read
    checked = []

    def guard(request):
        assert asyncio.current_task() is not None
        checked.append(request.method)
        return original(request)

    monkeypatch.setattr(apartment_walkthrough, "valid_same_origin_owner_read", guard)
    assert client.head(_URL, headers=_PROBE).status_code == 204
    assert client.get(_URL, headers=_FRAME).status_code == 200
    assert checked == ["HEAD", "GET"]
