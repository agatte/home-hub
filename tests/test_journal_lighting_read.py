import asyncio
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from datetime import date, datetime, time, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import pytest
from aiosqlite import Cursor
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.models import ActivityEvent, LightAdjustment, SceneActivation, SonosPlaybackEvent
from backend.services import journal_service as journal


@contextmanager
def observe_reads():
    statements = []
    loads = []

    # Capture SQLAlchemy reads and direct cursor reads at the same boundary.
    execute = Cursor.execute

    async def record_sql(cursor, statement, parameters=None):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append((statement, parameters))
        return await execute(cursor, statement, parameters)

    def record_load(instance, context):
        loads.append(instance.id)

    event.listen(LightAdjustment, "load", record_load)
    try:
        with patch.object(Cursor, "execute", record_sql):
            yield statements, loads
    finally:
        event.remove(LightAdjustment, "load", record_load)


@pytest.fixture
def journal_session(db_engine, monkeypatch):
    session = async_sessionmaker(db_engine)
    monkeypatch.setattr(journal, "async_session", session)
    return session


def day_bounds(day):
    local_start = datetime.combine(day, time.min, tzinfo=journal.TZ)
    return (
        local_start.astimezone(timezone.utc),
        (local_start + timedelta(days=1)).astimezone(timezone.utc),
    )


async def seed_day(engine, start, end, first_name):
    last = end - timedelta(microseconds=1)
    lights = [
        (1, last, "A", "Later name", "scene"),
        (2, last, "B", "Later name", "automation"),
        (3, start - timedelta(microseconds=1), "B", "Outside", "ws"),
        (4, end, "B", "Outside", "rest"),
        (5, start + timedelta(minutes=90), "C", None, "all_lights"),
        (6, start + timedelta(minutes=150), "D", "", ""),
        (7, start + timedelta(hours=8), "A", "Later name", None),
        (8, start + timedelta(hours=8), "B", "Later name", "custom"),
        (80, start, "A", first_name, "ws"),
        (90, start, "B", "Étage", "rest"),
    ]
    async with engine.begin() as conn:
        await conn.execute(LightAdjustment.__table__.insert(), [
            dict(id=key, timestamp=ts, light_id=light, light_name=name, trigger=trigger)
            for key, ts, light, name, trigger in lights
        ])
        await conn.execute(ActivityEvent.__table__.insert(), dict(
            timestamp=start, mode="working", source="manual", duration_seconds=3600,
        ))
        await conn.execute(SonosPlaybackEvent.__table__.insert(), dict(
            timestamp=start, event_type="play", favorite_title="Café",
        ))
        await conn.execute(SceneActivation.__table__.insert(), dict(
            timestamp=last, scene_id="dusk", scene_name="Crépuscule", source="preset",
        ))


def orm_light_query(start, end):
    return (
        select(LightAdjustment)
        .where(LightAdjustment.timestamp >= start)
        .where(LightAdjustment.timestamp < end)
    )


def legacy_light_summary(rows):
    """Independent reference for the original first-seen name and tie behavior."""
    counts = Counter(row.light_id for row in rows)
    triggers = Counter(row.trigger for row in rows)
    [(leader, count)] = counts.most_common(1)
    first = next(row for row in rows if row.light_id == leader)
    return {
        "total": len(rows),
        "top_light": {"name": first.light_name or leader, "count": count},
        "manual_count": triggers["ws"] + triggers["rest"],
        "automation_count": triggers["automation"],
        "scene_count": triggers["scene"],
    }


@pytest.mark.parametrize(("day", "hours", "first_name"), [
    (date(2026, 3, 8), 23, None),
    (date(2026, 11, 1), 25, "Éclairage 💡"),
    (date(2026, 12, 12), 24, ""),
])
async def test_lighting_read_preserves_journal(db_engine, journal_session, day, hours, first_name):
    start, end = day_bounds(day)
    assert end - start == timedelta(hours=hours)
    await seed_day(db_engine, start, end, first_name)
    service = journal.JournalService.__new__(journal.JournalService)

    with observe_reads() as (statements, loads):
        sections = await service._collect_sections(start, end, day)
    assert loads == []
    assert len(statements) == 4

    with observe_reads() as (orm_statements, orm_loads):
        async with journal_session() as session:
            orm_rows = (await session.execute(orm_light_query(start, end))).scalars().all()
    assert [key for key in orm_loads if key in (80, 90)] == [80, 90]
    assert len(orm_loads) == 8
    sql, params = statements[1]
    [(orm_sql, orm_params)] = orm_statements
    assert sql.partition("FROM ")[2].split() == orm_sql.partition("FROM ")[2].split()
    assert params == orm_params == tuple(ts.strftime("%Y-%m-%d %H:%M:%S.%f") for ts in (start, end))
    async with db_engine.connect() as conn:
        async def plan(statement):
            rows = await conn.exec_driver_sql("EXPLAIN QUERY PLAN " + statement, params)
            return [row[3] for row in rows]

        assert await plan(sql) == await plan(orm_sql)

    expected = {
        "total": 8,
        "top_light": {"name": first_name or "A", "count": 3},
        "manual_count": 2,
        "automation_count": 1,
        "scene_count": 1,
    }
    assert sections["lights"] == legacy_light_summary(orm_rows) == expected
    markdown = service._compose_markdown(day, sections)
    assert f"8 adjustments today — **{first_name or 'A'}** was the busiest (3)." in markdown
    assert "Mix: 2 manual, 1 automated, 1 from scenes." in markdown
    assert "**Worked** — 1h (around 12:00am)." in markdown
    assert "Most-played: **Café** (1×)." in markdown
    assert "**Crépuscule** at 11:59pm" in markdown


async def test_light_batches_preserve_first_name_and_tied_leader(
    db_engine, journal_session, monkeypatch,
):
    day = date(2026, 11, 1)
    start, end = day_bounds(day)
    service = journal.JournalService.__new__(journal.JournalService)
    empty = await service._collect_sections(start, end, day)
    assert empty["lights"] == {"total": 0}

    # Two ScreenSync lamps per sample. Later names and a tie across the
    # batch boundary must not replace the first observed lamp or its name.
    count = journal._LIGHT_BATCH_SIZE + 1
    async with db_engine.begin() as conn:
        await conn.execute(LightAdjustment.__table__.insert(), [
            dict(timestamp=start + timedelta(seconds=5 * i), light_id=light,
                 light_name="First" if i == 0 and light == "5" else "Later",
                 trigger="rest" if i == count - 1 else "screen_sync")
            for i in range(count) for light in ("5", "2")
        ])

    sizes = []
    fetchmany = Cursor.fetchmany

    async def observe_batch(cursor, *args, **kwargs):
        rows = await fetchmany(cursor, *args, **kwargs)
        if any(col[0] == "light_id" for col in cursor.description or ()):
            sizes.append(len(rows))
        return rows

    monkeypatch.setattr(Cursor, "fetchmany", observe_batch)
    sections = await service._collect_sections(start, end, day)
    assert sum(size > 0 for size in sizes) >= 2
    assert max(sizes) <= journal._LIGHT_BATCH_SIZE
    assert sections["lights"] == {
        "total": count * 2,
        "top_light": {"name": "First", "count": count},
        "manual_count": 2,
        "automation_count": 0,
        "scene_count": 0,
    }


async def test_cancel_mid_batch_releases_writer_and_returns_connection(
    empty_sqlite_schema, monkeypatch,
):
    # A shared in-memory database gives the writer an independent connection.
    uri = f"file:journal-{uuid4().hex}?mode=memory&cache=shared"
    day = date(2026, 11, 1)
    start, end = day_bounds(day)
    service = journal.JournalService.__new__(journal.JournalService)
    count = journal._LIGHT_BATCH_SIZE * 3
    insert = "INSERT INTO light_adjustments (timestamp, light_id) VALUES (?, 'A')"
    params = (start.replace(tzinfo=None).isoformat(" ", timespec="microseconds"),)

    blocked = asyncio.Event()
    paused = []
    closed = []
    returned = []
    fetchmany, close = Cursor.fetchmany, Cursor.close

    async def pause_mid_read(cursor, *args, **kwargs):
        if not paused and any(col[0] == "light_id" for col in cursor.description or ()):
            paused.append(cursor)
        elif paused and cursor is paused[0]:
            blocked.set()
            await asyncio.Event().wait()
        return await fetchmany(cursor, *args, **kwargs)

    async def observe_close(cursor):
        await close(cursor)
        if paused and cursor is paused[0]:
            closed.append(cursor)

    with closing(sqlite3.connect(uri, uri=True, timeout=0, isolation_level=None)) as writer:
        writer.executescript(empty_sqlite_schema)
        writer.executemany(insert, [params] * count)
        engine = create_async_engine(f"sqlite+aiosqlite:///{uri}&uri=true")
        event.listen(engine.sync_engine, "checkin", lambda db, _: returned.append(db))
        monkeypatch.setattr(journal, "async_session", async_sessionmaker(engine))
        monkeypatch.setattr(Cursor, "fetchmany", pause_mid_read)
        monkeypatch.setattr(Cursor, "close", observe_close)
        task = asyncio.create_task(service._collect_sections(start, end, day))
        try:
            await asyncio.wait_for(blocked.wait(), timeout=5)
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                writer.execute(insert, params)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert closed == paused
            assert len(returned) == 1 and returned[0] is not None
            writer.execute(insert, params)
            retry = await service._collect_sections(start, end, day)
            assert retry["lights"]["total"] == count + 1
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await engine.dispose()


async def test_lighting_read_preserves_malformed_timestamp_error(db_engine, journal_session):
    day = date(2026, 3, 8)
    start, end = day_bounds(day)
    async with db_engine.begin() as conn:
        # A bad timestamp after the first batch still invalidates the whole read.
        await conn.execute(LightAdjustment.__table__.insert(), [
            dict(timestamp=start, light_id="A") for _ in range(journal._LIGHT_BATCH_SIZE + 1)
        ])
        await conn.exec_driver_sql(
            "INSERT INTO light_adjustments (timestamp, light_id) VALUES (?, ?)",
            ("2026-03-08 12:invalid", "A"),
        )
    async with journal_session() as session:
        with pytest.raises(ValueError, match="2026-03-08 12:invalid") as baseline:
            (await session.execute(orm_light_query(start, end))).scalars().all()

    service = journal.JournalService.__new__(journal.JournalService)
    with observe_reads() as (statements, loads):
        with pytest.raises(type(baseline.value)) as actual:
            await service._collect_sections(start, end, day)
    assert actual.value.args == baseline.value.args
    assert len(statements) == 2
    assert loads == []


def test_scene_clock_converts_naive_utc_and_preserves_explicit_offsets():
    service = journal.JournalService.__new__(journal.JournalService)
    # Fail even on UTC hosts if a naive timestamp reaches host-local conversion.
    class CheckedTimestamp(datetime):
        def astimezone(self, tz=None):
            assert self.tzinfo is not None
            return super().astimezone(tz)

    rows = [
        SceneActivation(timestamp=CheckedTimestamp(2026, 12, 19, 4, 59), scene_name="Night"),
        SceneActivation(timestamp=datetime.fromisoformat("2026-12-19T05:59:00+01:00"), scene_name="Night"),
        SceneActivation(timestamp=None, scene_name="Unknown"),
    ]
    assert [item["time"] for item in service._summarize_scenes(rows)["items"]] == [
        "11:59pm", "11:59pm", None,
    ]
