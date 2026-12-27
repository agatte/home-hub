"""Mode retries use their capture time, including after another event wins."""

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import ActivityEvent
from backend.services import event_logger


@pytest.fixture
def clock(monkeypatch):
    class Clock(datetime):
        stamp = datetime(2026, 7, 1, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz):
            return cls.stamp.astimezone(tz)

    monkeypatch.setattr(event_logger, "datetime", Clock)
    return Clock


async def intervals(ml_db):
    async with ml_db() as session:
        rows = await session.scalars(select(ActivityEvent).order_by(ActivityEvent.id))
        return [(row.mode, row.duration_seconds) for row in rows]


@pytest.mark.asyncio
@pytest.mark.parametrize("replacement_at", [None, 10, 15])
async def test_mode_retry_cannot_close_a_newer_interval(ml_db, clock, replacement_at):
    start = clock.stamp
    writer = event_logger.EventLogger()
    await writer.log_mode_change("idle", None, "time", enrich=False)
    clock.stamp = start + timedelta(seconds=10)
    with patch.object(event_logger, "async_session", side_effect=OSError("busy")):
        await writer.log_mode_change("working", "idle", "process", enrich=False)
    assert writer.get_queue_depth() == 1

    if replacement_at is not None:
        clock.stamp = start + timedelta(seconds=replacement_at)
        await writer.log_mode_change("watching", "working", "process", enrich=False)
    clock.stamp = start + timedelta(minutes=2)
    await writer._drain_once()

    assert writer.get_queue_depth() == 0
    assert writer.get_drop_counts()["mode"] == int(replacement_at is not None)
    assert await intervals(ml_db) == [
        ("idle", replacement_at or 10),
        ("watching" if replacement_at is not None else "working", None),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("seeded", [False, True])
@pytest.mark.parametrize("retry", [False, True])
async def test_mode_read_waits_for_the_preceding_commit(ml_db, clock, seeded, retry):
    writer = event_logger.EventLogger()
    if seeded:
        await writer.log_mode_change("idle", None, "time", enrich=False)
    clock.stamp += timedelta(seconds=10)
    first = writer.log_mode_change("working", "idle", "process", enrich=False)
    if retry:
        with patch.object(event_logger, "async_session", side_effect=OSError("busy")):
            await first
        assert writer.get_queue_depth() == 1
        first = writer._drain_once()

    # Both paths must protect the open interval until the insert is visible.
    ready, release = asyncio.Event(), asyncio.Event()
    commit = AsyncSession.commit

    async def pause_first_commit(session):
        if not ready.is_set():
            ready.set()
            await release.wait()
        await commit(session)

    with patch.object(AsyncSession, "commit", pause_first_commit):
        async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
            tasks.create_task(first)
            await ready.wait()
            clock.stamp += timedelta(seconds=5)
            release.set()
            await writer.log_mode_change("watching", "working", "process", enrich=False)

    expected = [("idle", 10)] if seeded else []
    assert await intervals(ml_db) == expected + [("working", 5), ("watching", None)]
    clock.stamp += timedelta(seconds=10)
    await writer.log_mode_change("gaming", "watching", "process", enrich=False)
    assert await intervals(ml_db) == expected + [("working", 5), ("watching", 10), ("gaming", None)]
    assert writer.get_queue_depth() == writer.get_drop_counts()["mode"] == 0


@pytest.mark.asyncio
async def test_equal_time_orders_capture_before_audio_lookup(ml_db, clock):
    writer = event_logger.EventLogger()

    async def overtake(captured_at):
        assert captured_at == clock.stamp
        await writer.log_mode_change("watching", "working", "process", enrich=False)
        return "music"

    with patch.object(writer, "_lookup_recent_audio_class", overtake):
        async with asyncio.timeout(5):
            await writer.log_mode_change("working", "idle", "process")
    await writer.log_mode_change("gaming", "watching", "process", enrich=False)
    assert await intervals(ml_db) == [("watching", 0), ("gaming", None)]
    assert writer.get_drop_counts()["mode"] == 1


@pytest.mark.asyncio
async def test_delayed_history_cannot_win_a_tie_during_current_audio_lookup(ml_db, clock):
    writer = event_logger.EventLogger()

    async def delayed_history(captured_at):
        assert captured_at == clock.stamp
        await writer.log_mode_change("working", "idle", "time", enrich=False, occurred_at=clock.stamp)
        return "music"

    with patch.object(writer, "_lookup_recent_audio_class", delayed_history):
        async with asyncio.timeout(5):
            await writer.log_mode_change("watching", "working", "process")
    assert await intervals(ml_db) == [("working", 0), ("watching", None)]
    assert writer.get_drop_counts()["mode"] == 0


@pytest.mark.asyncio
async def test_equal_time_failed_and_rejected_writes_do_not_advance_order(ml_db, clock):
    writer = event_logger.EventLogger()
    await writer.log_mode_change("idle", None, "time", enrich=False)
    with patch.object(AsyncSession, "commit", side_effect=OSError("busy")):
        await writer.log_mode_change("working", "idle", "process", enrich=False)
        await writer.log_mode_change("watching", "working", "process", enrich=False)
    assert writer.get_queue_depth() == 2
    await writer.log_mode_change("relax", None, "time", enrich=False, occurred_at=clock.stamp)
    assert await intervals(ml_db) == [("idle", None)]
    await writer._drain_once()
    assert await intervals(ml_db) == [("idle", 0), ("working", 0), ("watching", None)]
    assert writer.get_queue_depth() == writer.get_drop_counts()["mode"] == 0
