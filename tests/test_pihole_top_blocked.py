from unittest.mock import AsyncMock, call

import pytest

from backend.services.pihole_service import (
    TOP_BLOCKED_CACHE_TTL,
    PiholeService,
    PiholeUnreachableError,
)


@pytest.mark.asyncio
async def test_top_blocked_respects_count_in_fresh_and_stale_results():
    service = PiholeService(api_url="https://example.invalid", api_key="test")
    rows = [{"domain": f"{i}.example", "count": 100 - i} for i in range(10)]
    service._get = AsyncMock(side_effect=[
        {"top_blocked": rows[:1]}, {"top_blocked": rows},
        PiholeUnreachableError("offline"), PiholeUnreachableError("offline"),
    ])

    assert await service.get_top_blocked(1) == rows[:1]
    assert await service.get_top_blocked(10) == rows
    assert await service.get_top_blocked(3) == rows[:3]
    assert service._get.await_args_list == [
        call("/api/stats/top_blocked", params={"count": 1}),
        call("/api/stats/top_blocked", params={"count": 10}),
    ]

    service._top_blocked_cache_time -= TOP_BLOCKED_CACHE_TTL + 1
    assert await service.get_top_blocked(2) == rows[:2]
    with pytest.raises(PiholeUnreachableError):
        await service.get_top_blocked(20)
    assert service._get.await_count == 4


@pytest.mark.asyncio
async def test_empty_top_blocked_result_is_cacheable():
    service = PiholeService(api_url="https://example.invalid", api_key="test")
    service._get = AsyncMock(return_value={"top_blocked": []})
    assert await service.get_top_blocked() == []
    assert await service.get_top_blocked() == []
    service._get.assert_awaited_once()
