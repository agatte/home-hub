"""Direct browser paths using synthetic owner sessions and providers only."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from limits.storage import MemoryStorage
from limits.strategies import FixedWindowRateLimiter
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from backend.api import owner_session
from backend.rate_limit import limiter
from tests.test_music_listening_routes import client_for


@pytest.fixture
def owner(monkeypatch):
    client, _ = client_for(monkeypatch)
    monkeypatch.setattr(limiter, "_limiter", FixedWindowRateLimiter(MemoryStorage()))
    client.app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    service = SimpleNamespace(
        browse=AsyncMock(return_value={"status": "empty", "items": []}),
        play=AsyncMock(return_value={"status": "suppressed", "reason": "changed"}),
    )
    client.app.state.music_search = service
    client.cookies.set(owner_session.COOKIE, "synthetic-owner")
    client.headers["Origin"] = "https://testserver"
    return client, service


def test_all_mood_buttons_and_repeat_are_usable_with_a_real_limit(owner):
    client, _ = owner
    prompts = ["new", "something familiar", "upbeat", "party", "relaxing", "focus"]
    for term in prompts * 2:
        response = client.post("/api/music/request/preview", json={"request": term, "listening": True})
        assert response.status_code == 200, term
        assert response.headers["Cache-Control"] == "no-store"
    assert client.post("/api/music/request/preview", json={"request": "focus", "listening": True}).status_code == 429


def test_preview_keeps_non_owner_budget_separate(owner):
    client, _ = owner
    client.cookies.clear()
    for _ in range(6):
        response = client.post("/api/music/request/preview", json={"request": "new", "listening": True})
        assert response.status_code == 200
        assert "token" not in response.json()["listening_selection"]
    assert client.post("/api/music/request/preview", json={"request":"new"}).status_code == 429
    client.cookies.set(owner_session.COOKIE, "synthetic-owner")
    assert client.post("/api/music/request/preview", json={"request":"new","listening":True}).status_code == 200


@pytest.mark.parametrize("path,payload", [
    ("", {"kind": "song", "term": "Example"}),
    ("/tracks", {"token": "a"*43, "index": 1}),
    ("/play", {"token": "a"*43, "index": "group"}),
    ("/queue", {"token": "a"*43, "index": 0}),
])
def test_owner_only_post_cannot_be_used_by_tunnel_or_forwarded_client(owner, path, payload, caplog):
    client, service = owner
    url = "/api/music/search" + path
    for headers in ({"X-Tunnel-Origin":"cloudflare"}, {"X-Forwarded-For":"127.0.0.1"}, {"Origin":"https://other"}):
        assert client.post(url, headers=headers, json=payload).status_code == 401
    assert client.get(url).status_code == 405
    service.browse.assert_not_called()
    service.play.assert_not_called()
    response = client.post(url, json=payload)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    call = service.play if path in ("/play", "/queue") else service.browse
    call.assert_awaited_once()
    if call is service.play:
        assert call.await_args.kwargs == ({"queue_only": True} if path == "/queue" else {})
    if call is service.browse:
        service.play.assert_not_called()
    assert call.await_args.args[0] != "synthetic-owner"
    assert call.await_args.args[1]() is True
    assert "a" * 43 not in caplog.text and "Example" not in caplog.text
    client.cookies.clear()
    assert client.post(url, json=payload).status_code == 401
    call.assert_awaited_once()


@pytest.mark.parametrize("path,body", [
    ("", {"kind": "playlist", "term":"", "owner":"guest"}),
    ("", {"kind": "track", "term":"Example"}),
    ("", {"kind": "song", "term":" "}),
    ("", {"kind": "album", "term":"x"*121}),
    ("/play", {"token":"a"*43, "index":True}),
    ("/queue", {"token":"a"*43, "index":"group"}),
    ("/queue", {"token":"a"*43, "index":1, "uri":"private"}),
    ("/tracks", {"token":"short", "index":1}),
    ("/play", {"token":"a"*43, "index":-1}),
    ("/play", {"token":"a"*43, "index":1, "uri":"https://example.invalid"}),
])
def test_only_supported_shapes_reach_search_or_manual_writer(owner, path, body):
    client, service = owner
    assert client.post("/api/music/search"+path, json=body).status_code in {400, 422}
    service.play.assert_not_called()
    service.browse.assert_not_called()


@pytest.mark.parametrize("extra", [
    {"listening": False}, {"request": "custom"}, {"kind": "discovery"},
    {"intent": "extra"}, {"count": 20}, {"tracks_per_artist": 10},
])
def test_direct_non_button_requests_keep_original_allowance(owner, extra):
    client, _ = owner
    url = "/api/music/request/preview"
    for _ in range(6):
        assert client.post(url, json={"request":"other"}).status_code == 200
    assert client.post(url, json={"request":"new", "listening":True, **extra}).status_code == 429
    assert client.post(url, json={"request":"focus", "listening":True, "count":6, "tracks_per_artist":3}).status_code == 200


def test_play_and_add_share_one_write_budget(owner):
    client, service = owner
    for i in range(21):
        action = "queue" if i % 2 else "play"
        response = client.post(f"/api/music/search/{action}", json={"token": "a"*43, "index": 0})
        assert response.status_code == (200 if i < 20 else 429)
    assert service.play.await_count == 20
