"""Unreachable services and missing counts must not turn a stale report into live evidence."""
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from backend.api.routes import bar, guest, pihole, plants, vitals
from backend.services import bar_app_service
from backend.services.pihole_service import PiholeService, PiholeUnreachableError
from backend.services.plant_app_service import PlantAppService


def request_for(**services):
    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(**services)),
        url=SimpleNamespace(hostname="household.test"),
    )


@pytest.mark.asyncio
async def test_plant_refresh_failure_preserves_an_explicitly_old_report_until_recovery():
    service = PlantAppService("https://plants.test", "", "")
    request = request_for(plant_service=service)
    with patch.object(service, "_fetch_plants", AsyncMock(side_effect=[[], None, None, [{}]])) as fetch:
        fresh = (await plants.get_plant_status(request))["plant_summary"]
        assert fresh["total"] == 0 and "stale" not in fresh
        assert (await service.get_status()) == fresh and fetch.await_count == 1
        service._cache_time = time.time() - 3600
        for route in (plants.get_plant_status, guest.get_guest_plants):
            assert (await route(request))["plant_summary"] == {**fresh, "stale": True}
        assert "stale" not in fresh
        recovered = (await plants.get_plant_status(request))["plant_summary"]
        assert recovered["total"] == 1 and "stale" not in recovered


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid", [{}, {"error": "failed"}, "empty", [None]])
async def test_invalid_plant_payload_is_not_an_empty_collection(invalid):
    service = PlantAppService("https://plants.test", "", "")
    with patch.object(service, "_fetch_plants", AsyncMock(return_value=invalid)):
        assert await service.get_status() is None


@pytest.mark.asyncio
async def test_bar_refresh_failure_labels_saved_counts_and_keeps_private_data_out_of_guest(monkeypatch):
    count = 0

    def respond(request):
        nonlocal count
        count += 1
        if count in (2, 3):
            raise httpx.ReadTimeout("private upstream explanation")
        return httpx.Response(200, json={"bar_summary": {
            "total_bottles": count, "makeable_count": 2, "party_mode": True,
            "session_name": "private session", "suggested": {"name": "Old pick"},
        }})

    def client(**kwargs):
        return httpx.AsyncClient(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(bar_app_service, "httpx", SimpleNamespace(AsyncClient=client))
    service = bar_app_service.BarAppService("https://bar.test")
    request = request_for(bar_service=service)
    fresh = (await bar.get_bar_status(request))["bar_summary"]
    assert fresh["total_bottles"] == 1 and "stale" not in fresh
    assert await service.get_status() == fresh and count == 1
    service._cache_time = time.time() - 3600
    stale = await bar.get_bar_status(request)
    assert stale["bar_summary"] == {**fresh, "stale": True}
    assert stale["bar_app_url"] == "https://bar.test"
    assert (await guest.get_guest_bar(request))["bar_summary"] == {
        "total_bottles": 1, "makeable_count": 2, "stale": True,
    }
    assert "stale" not in fresh
    recovered = (await bar.get_bar_status(request))["bar_summary"]
    assert recovered["total_bottles"] == 4 and "stale" not in recovered


@pytest.mark.asyncio
async def test_pihole_fallback_labels_the_copy_and_clears_on_success():
    service = PiholeService("https://dns.test", "")
    request = request_for(pihole_service=service)
    payload = {"queries": {"total": 0, "blocked": 0, "percent_blocked": 0},
               "clients": {"active": 0}, "gravity": {"domains_being_blocked": 0}}
    reads = AsyncMock(side_effect=[payload, PiholeUnreachableError(), payload])
    with patch.object(service, "_get", reads):
        fresh = (await pihole.get_pihole_stats(request))["pihole"]
        assert all(fresh[key] == 0 for key in
                   ("total_queries", "blocked", "percent_blocked", "domains_on_blocklist", "active_clients"))
        assert "stale" not in fresh
        assert await service.get_summary() == fresh and reads.await_count == 1
        service._summary_cache_time = time.time() - 3600
        assert (await pihole.get_pihole_stats(request))["pihole"] == {**fresh, "stale": True}
        assert "stale" not in fresh
        assert (await pihole.get_pihole_stats(request))["pihole"] == fresh


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", [None, False, -1, 1.5, "0"])
async def test_partial_pihole_keeps_measured_zero_and_unknown_separate(missing):
    service = PiholeService("https://dns.test", "")
    payload = {"queries": {"total": 8, "blocked": missing}, "clients": {"active": 0}}
    with patch.object(service, "_get", AsyncMock(return_value=payload)):
        data = (await pihole.get_pihole_stats(request_for(pihole_service=service)))["pihole"]
    assert data["total_queries"] == 8 and data["active_clients"] == 0
    assert data["blocked"] is None and data["percent_blocked"] is None
    assert data["domains_on_blocklist"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("malformed", [{}, [], {"queries": None}, {"queries": {"percent_blocked": 200}}])
async def test_empty_or_malformed_pihole_is_not_a_report_of_zero(malformed):
    service = PiholeService("https://dns.test", "")
    with patch.object(service, "_get", AsyncMock(return_value=malformed)):
        assert await service.get_summary() is None
    assert service._summary_cache is None


@pytest.mark.asyncio
@pytest.mark.parametrize("previous", [
    {"stale": True, "blocked": 0, "percent_blocked": 0.0, "active_clients": 2},
    {"active_clients": 0},
    {"blocked": 0, "percent_blocked": None, "active_clients": 0},
])
async def test_pihole_vitals_do_not_turn_stale_or_incomplete_data_green(monkeypatch, previous):
    fresh = {"blocked": 0, "percent_blocked": 0.0, "active_clients": 0}
    monkeypatch.setattr(vitals, "_pihole_cache", {"ts": 0.0, "data": None})
    service = SimpleNamespace(get_summary=AsyncMock(side_effect=[previous, fresh]))
    request = request_for(pihole_service=service)
    assert (await vitals.get_vitals(request))["metrics"]["pihole"] == {"status": "warn"}
    assert (await vitals.get_vitals(request))["metrics"]["pihole"] == {**fresh, "status": "ok"}
