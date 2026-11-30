"""Read-only learning diagnostics distinguish query failures from empty data."""

import httpx
import pytest
from fastapi import FastAPI

from backend.api.routes.learning import router
from backend.services.ml.ml_logger import MLDecisionLogger


@pytest.fixture
def diagnostic_logger(ml_db):
    return MLDecisionLogger(ws_manager=None)


@pytest.fixture
async def diagnostic_client(diagnostic_logger):
    app = FastAPI()
    app.include_router(router)
    app.state.ml_logger = diagnostic_logger
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test",
    ) as client:
        yield client


@pytest.mark.asyncio
async def test_empty_observations_remain_successful(diagnostic_client):
    comparison = await diagnostic_client.get('/api/learning/compare?days=0')
    assert comparison.status_code == 200
    assert comparison.json() == {
        "status": "ok", "window_days": 1,
        "strategies": {
            name: {"total": 0, "correct": 0, "accuracy": None}
            for name in ("fusion", "rule_engine", "process")
        },
    }
    rate = await diagnostic_client.get('/api/learning/override-rate?window_minutes=100')
    assert rate.status_code == 200
    assert rate.json() == {
        "status": "ok", "window_minutes": 60,
        **{
            key: {
                "total_manual": 0, "overrides": 0, "cold_switches": 0,
                "overrides_per_day": 0, "window_minutes": 60, "window_days": days,
            }
            for key, days in (("7d", 7), ("30d", 30))
        },
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("path,detail", [
    ("/api/learning/compare", "Strategy comparison unavailable"),
    ("/api/learning/override-rate", "Override rate unavailable"),
])
async def test_query_failure_is_unavailable(diagnostic_client, monkeypatch, path, detail):
    def fail_session():
        raise RuntimeError("private internal failure")

    monkeypatch.setattr("backend.services.ml.ml_logger.async_session", fail_session)
    response = await diagnostic_client.get(path)
    assert response.status_code == 503
    assert response.json() == {"detail": detail}


@pytest.mark.asyncio
async def test_second_override_window_failure_does_not_return_partial_success(
    diagnostic_client, diagnostic_logger, monkeypatch,
):
    logger = diagnostic_logger
    original = logger.compute_override_rate

    async def fail_second(days, window_minutes):
        if days == 30:
            raise RuntimeError("private internal failure")
        return await original(days=days, window_minutes=window_minutes)

    monkeypatch.setattr(logger, "compute_override_rate", fail_second)
    response = await diagnostic_client.get("/api/learning/override-rate")
    assert response.status_code == 503
    assert response.json() == {"detail": "Override rate unavailable"}
