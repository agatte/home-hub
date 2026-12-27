"""Reporting boundaries for mode changes tagged manual."""

from datetime import datetime, timedelta, timezone

import pytest

from backend.models import ActivityEvent
from backend.services.ml import ml_logger


@pytest.mark.asyncio
@pytest.mark.parametrize("minutes, previous, expected", [
    (5, "working", 1),
    (6, "working", 0),
    (4, "watching", 0),
])
async def test_first_manual_switch_uses_lookback_without_counting_it(
    ml_db, monkeypatch, minutes, previous, expected,
):
    now = datetime(2026, 7, 8, 12, 34, 56, 789012, tzinfo=timezone.utc)
    cutoff = now - timedelta(days=7)

    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return now.astimezone(tz)

    monkeypatch.setattr(ml_logger, "datetime", Clock)
    async with ml_db() as session:
        session.add_all([
            ActivityEvent(timestamp=cutoff - timedelta(minutes=minutes),
                          source="manual", mode=previous),
            ActivityEvent(timestamp=cutoff, source="manual", mode="watching"),
            ActivityEvent(timestamp=cutoff + timedelta(hours=1),
                          source="api:dashboard", mode="relax"),
            ActivityEvent(timestamp=cutoff + timedelta(hours=2),
                          source="alexa:SetModeIntent", mode="working"),
            ActivityEvent(timestamp=now, source="manual", mode="idle"),
            ActivityEvent(timestamp=now + timedelta(microseconds=1),
                          source="manual", mode="gaming"),
        ])
        await session.commit()

    result = await ml_logger.MLDecisionLogger(None).compute_override_rate(days=7, window_minutes=5)
    assert result["total_manual"] == 2
    assert result["overrides"] == expected
    assert result["cold_switches"] == 2 - expected
    assert result["overrides_per_day"] == expected / 7
