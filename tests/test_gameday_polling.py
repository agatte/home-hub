"""Provider failures and the boundary between current and delayed game state."""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, Mock

import pytest

from backend.services import gameday_service as gameday


@pytest.fixture
def service():
    return gameday.GameDayService(Mock(), AsyncMock())


def _schedule(monkeypatch, events):
    response = Mock()
    response.json.return_value = {"events": events}
    client = AsyncMock()
    client.get.return_value = response
    client.__aenter__.return_value = client
    monkeypatch.setattr(gameday.httpx, "AsyncClient", lambda **kwargs: client)


async def test_bad_siblings_cannot_poison_a_valid_game(monkeypatch, service):
    now = datetime(2026, 10, 4, 17, tzinfo=timezone.utc)
    monkeypatch.setattr(service, "_now_utc", lambda: now)
    game = {"id": 123, "date": now.isoformat()}
    _schedule(monkeypatch, [
        {**game, "date": "unknown"},
        {"date": game["date"]}, {**game, "id": None}, {**game, "id": "  "},
        {**game, "id": False}, {**game, "id": []}, game,
    ])
    await service._refresh_schedule()
    assert [g["id"] for g in service.peek_upcoming_schedule()] == ["123"]
    assert service._in_live_window()


async def test_corrupt_schedule_preserves_cache_but_empty_schedule_clears_it(monkeypatch, service):
    _schedule(monkeypatch, [{"id": "1", "date": "2026-10-04T17:00Z"}])
    await service._refresh_schedule()
    old = service._schedule_cache
    _schedule(monkeypatch, [{"id": "1", "date": "?"}])
    with pytest.raises(ValueError):
        await service._refresh_schedule()
    assert service._schedule_cache is old
    assert service._schedule_provider.status == "unhealthy"
    _schedule(monkeypatch, [])
    await service._refresh_schedule()
    assert service._schedule_provider.status == "healthy"
    assert service._schedule_cache == []


async def test_failed_cadence_check_cannot_end_polling(monkeypatch, service):
    tick = AsyncMock()
    monkeypatch.setattr(service, "_tick", tick)
    monkeypatch.setattr(service, "_in_live_window", Mock(side_effect=[ValueError("schedule"), True]))
    intervals = []

    async def sleep(seconds):
        intervals.append(seconds)
        if len(intervals) == 2:
            service._closed = True

    monkeypatch.setattr(gameday.asyncio, "sleep", sleep)
    await service.poll_state_loop()
    assert intervals == [gameday.POLL_INTERVAL_IDLE, gameday.POLL_INTERVAL_LIVE]
    assert tick.await_count == 2


async def test_expiring_final_notifies_live_clients_once_without_touching_delayed_viewers(monkeypatch, service):
    kickoff = datetime(2026, 10, 4, 17, tzinfo=timezone.utc)
    now = kickoff + timedelta(hours=4)
    monkeypatch.setattr(service, "_now_utc", lambda: now)
    monkeypatch.setattr(service, "_refresh_schedule_if_stale", AsyncMock())
    service._schedule_cache = [{"id": "1", "kickoff_utc": kickoff, "status": "STATUS_FINAL"}]
    assert service._find_active_game()["id"] == "1"
    service._current_state = gameday.GameDayState(
        status="final", opponent="Away", kickoff_utc=kickoff, score_colts=31, score_opp=17,
        quarter=4, clock="0:00", possession=None, last_play=None,
    )
    delayed = service._viewer_sync = AsyncMock()
    now += timedelta(seconds=1)
    await service._tick()
    await service._tick()
    assert service.current_state() is None
    service._ws_manager.broadcast.assert_awaited_once_with("gameday_state", {"status": "no-game"})
    assert not delayed.mock_calls
