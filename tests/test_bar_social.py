"""Social activation uses the owner route, independent of guest scene and music changes."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from backend.api.routes.automation import set_override
from backend.api.schemas.automation import ManualOverride


@pytest.mark.asyncio
async def test_social_requires_admission_and_retries_without_a_mode_transition():
    engine = SimpleNamespace(set_manual_override=AsyncMock(side_effect=[False, True, True, True]))
    bar = SimpleNamespace(notify_party_mode=AsyncMock(side_effect=[False, True]))
    state = SimpleNamespace(automation=engine, bar_service=bar, limiter=None)
    request = Request({"type": "http", "method": "POST", "path": "/api/automation/override",
                       "app": SimpleNamespace(state=state), "headers": [], "client": ("test", 0)})
    social = ManualOverride(mode="social")
    with pytest.raises(HTTPException) as exc:
        await set_override(social, request)
    assert exc.value.status_code == 409
    bar.notify_party_mode.assert_not_awaited()
    result = await set_override(social, request)
    assert result["status"] == "ok" and result["bar_opened"] is False
    assert (await set_override(social, request))["bar_opened"] is True
    await set_override(ManualOverride(mode="relax"), request)
    assert bar.notify_party_mode.await_count == 2
    bar.notify_party_mode.assert_awaited_with(True)
