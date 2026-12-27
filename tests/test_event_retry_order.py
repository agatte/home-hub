"""Mode retries use their capture time, including after another event wins."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from sqlalchemy import select

from backend.models import ActivityEvent
from backend.services import event_logger


@pytest.mark.asyncio
@pytest.mark.parametrize("overtaken", [True, False])
async def test_mode_retry_cannot_close_a_newer_interval(ml_db, monkeypatch, overtaken):
    start = datetime(2026, 7, 1, tzinfo=timezone.utc)

    class Clock(datetime):
        stamp = start

        @classmethod
        def now(cls, tz):
            return cls.stamp.astimezone(tz)

    monkeypatch.setattr(event_logger, "datetime", Clock)
    writer = event_logger.EventLogger()
    await writer.log_mode_change("idle", None, "time", enrich=False)
    Clock.stamp = start + timedelta(seconds=10)
    with patch.object(event_logger, "async_session", side_effect=OSError("busy")):
        await writer.log_mode_change("working", "idle", "process", enrich=False)
    assert writer.get_queue_depth() == 1

    if overtaken:
        Clock.stamp = start + timedelta(seconds=15)
        await writer.log_mode_change("watching", "working", "process", enrich=False)
    Clock.stamp = start + timedelta(minutes=2)
    await writer._drain_once()

    async with ml_db() as session:
        rows = list(await session.scalars(select(ActivityEvent).order_by(ActivityEvent.timestamp)))
    assert writer.get_queue_depth() == 0
    assert writer.get_drop_counts()["mode"] == int(overtaken)
    assert [(row.mode, row.duration_seconds) for row in rows] == [
        ("idle", 15 if overtaken else 10),
        ("watching" if overtaken else "working", None),
    ]
