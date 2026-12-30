"""Guest bar contracts through the existing invite gateway and HomeHub router."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.api.guest_gateway import create_app
from backend.api.routes.guest import router
from backend.services import bar_app_service
from backend.services.bar_app_service import BarAppService

BAR = "/api/guest/bar"
REQ = {"session_id": 9, "recipe_id": 7, "guest_name": "Guest", "notes": "No ice"}
ORDER = {"id": 13, "recipe_name": "Sunset", "status": "pending"}
MENU = {"active": True, "session_id": 9, "name": "Friday", "last_call": False,
        "recipes": [{"id": 7, "name": "Sunset", "category": "mocktail", "glass_type": None}]}


def _join(client):
    invitation = client.post("/internal/invite").json()
    assert client.get(invitation["join_url"], follow_redirects=False).status_code == 303


@pytest.fixture
def guest():
    hub = FastAPI()
    hub.include_router(router)
    service = SimpleNamespace(
        get_status=AsyncMock(return_value={
            "total_bottles": 3, "makeable_count": 2, "party_mode": True,
            "suggested": {"name": "Sunset", "extra": "private"}, "session_name": "private",
        }),
        guest_menu=AsyncMock(return_value={**MENU, "orders": [REQ]}),
        place_guest_order=AsyncMock(return_value={**ORDER, **REQ}),
        guest_progress=AsyncMock(return_value={**ORDER, **REQ, "status": "ready"}),
    )
    hub.state.bar_service = service
    gateway = create_app(
        public_url="https://guest.example.test",
        client_transport=httpx.ASGITransport(app=hub, client=("127.0.0.1", 12345)),
    )
    with TestClient(gateway, base_url="https://guest.example.test") as client:
        yield client, service


def test_menu_and_progress_are_invitation_scoped(guest):
    client, service = guest
    assert client.get(f"{BAR}/menu").status_code == 401
    _join(client)
    assert client.get(BAR).json()["bar_summary"] == {
        "total_bottles": 3, "makeable_count": 2, "party_mode": True, "suggested": {"name": "Sunset"}
    }
    assert client.get(f"{BAR}/menu").json() == MENU
    order = client.post(f"{BAR}/orders", json={**REQ, "guest_name": " Guest "})
    assert order.status_code == 201 and order.json() == ORDER
    assert client.post(f"{BAR}/orders", json=REQ).status_code == 429
    service.place_guest_order.assert_awaited_once_with(REQ)
    progress = client.get(f"{BAR}/orders/13")
    assert progress.json() == {**ORDER, "status": "ready"}
    assert "no-store" in progress.headers["cache-control"]
    _join(client)
    assert client.get(f"{BAR}/orders/13").status_code == 404
    service.guest_progress.assert_awaited_once_with(13)
    assert client.post("/internal/revoke").status_code == 200
    assert client.get(f"{BAR}/menu").status_code == 401
    assert not client.app.state.access.orders


def test_closed_menu_does_not_retain_prior_data(guest):
    client, service = guest
    _join(client)
    service.guest_menu.return_value = {**MENU, "active": False}
    assert client.get(f"{BAR}/menu").json() == {
        "active": False, "session_id": None, "name": None, "last_call": False, "recipes": [],
    }


@pytest.mark.parametrize("field", [{"guest_name": " "}, {"notes": "a" * 301}, {"status": "ready"}])
def test_invalid_order_is_not_submitted(guest, field):
    client, service = guest
    _join(client)
    assert client.post(f"{BAR}/orders", json={**REQ, **field}).status_code == 422
    service.place_guest_order.assert_not_called()


def test_ordering_requires_the_gateway():
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get(f"{BAR}/menu").status_code == 403
        assert client.post(f"{BAR}/orders", json=REQ).status_code == 403
        assert client.get(f"{BAR}/orders/13").status_code == 403


async def test_service_uses_fresh_menu_and_invalidates_summary(monkeypatch):
    calls = []

    def respond(request):
        calls.append((request.method, request.url.path))
        if request.url.path == "/api/party/guest-menu":
            return httpx.Response(200, json=MENU)
        if request.url.path == "/api/orders":
            return httpx.Response(201, json={**REQ, **ORDER})
        if request.url.path == "/api/orders/13/progress":
            return httpx.Response(200, json={**ORDER, "session_id": 9, "status": "ready"})
        if request.url.path == "/api/party/activate":
            return httpx.Response(200, json={"active": True})
        return httpx.Response(200, json={"bar_summary": {"total_bottles": 3}})

    def client(**kwargs):
        return httpx.AsyncClient(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(bar_app_service, "httpx", SimpleNamespace(AsyncClient=client))
    service = BarAppService("http://bar.test")
    await service.get_status()
    await service.get_status()
    assert await service.guest_menu() == MENU
    assert await service.guest_menu() == MENU
    assert (await service.place_guest_order(REQ))["id"] == 13
    await service.get_status()
    assert (await service.guest_progress(13))["status"] == "ready"
    assert await service.notify_party_mode(True)
    await service.get_status()
    assert calls == [
        ("GET", "/api/status"), ("GET", "/api/party/guest-menu"),
        ("GET", "/api/party/guest-menu"), ("POST", "/api/orders"),
        ("GET", "/api/status"), ("GET", "/api/orders/13/progress"),
        ("POST", "/api/party/activate"), ("GET", "/api/status"),
    ]


@pytest.mark.parametrize("status", [409, 502])
async def test_failed_order_is_not_replayed_or_leaked(monkeypatch, status):
    attempts = []

    def respond(request):
        attempts.append(request.url.path)
        if status == 409:
            return httpx.Response(409, json={"detail": "private"})
        raise httpx.ReadTimeout("private", request=request)

    def client(**kwargs):
        return httpx.AsyncClient(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(
        bar_app_service, "httpx", SimpleNamespace(AsyncClient=client, HTTPError=httpx.HTTPError)
    )
    service = BarAppService("http://bar.test")
    with pytest.raises(HTTPException) as failure:
        await service.place_guest_order(REQ)
    assert failure.value.status_code == status
    assert "private" not in failure.value.detail
    assert attempts == ["/api/orders"]
