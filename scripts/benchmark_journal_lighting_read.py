"""Run from the repo root: .venv/bin/python -B scripts/benchmark_journal_lighting_read.py."""

import asyncio
import gc
import random
import sqlite3
import statistics
import subprocess
import sys
import tracemalloc
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from types import ModuleType
from unittest.mock import patch

import sqlalchemy
from aiosqlite import Cursor
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

BASE = "2861a860d56009d639f7d96e4578ccfc4041442f"
ROOT = Path(__file__).resolve().parents[1]
SERVICE = "backend/services/journal_service.py"


def load_services(session):
    class Base(DeclarativeBase):
        pass

    database = ModuleType("backend.database")
    database.Base = Base
    database.async_session = session
    sys.modules[database.__name__] = database
    sys.path.insert(0, str(ROOT))
    from backend.services import journal_service

    source = subprocess.check_output(["git", "show", f"{BASE}:{SERVICE}"], cwd=ROOT)
    baseline = ModuleType("journal_baseline")
    exec(compile(source, f"{BASE}:{SERVICE}", "exec"), baseline.__dict__)
    return baseline, journal_service


def format_timing(samples):
    q1, _, q3 = statistics.quantiles(samples, method="inclusive")
    return f"{statistics.median(samples):.3f} (IQR {q3 - q1:.3f})"


async def benchmark(engine, modules, count):
    from backend.models import ActivityEvent, LightAdjustment, SceneActivation, SonosPlaybackEvent

    day = date(2026, 11, 1)
    local_start = datetime.combine(day, time.min, tzinfo=modules[1].TZ)
    start = local_start.astimezone(timezone.utc)
    end = (local_start + timedelta(days=1)).astimezone(timezone.utc)
    tables = [model.__table__ for model in (
        ActivityEvent, LightAdjustment, SonosPlaybackEvent, SceneActivation,
    )]
    rng = random.Random(666)
    rows = []
    for _ in range(count):
        light = rng.randrange(30)
        rows.append(dict(
            timestamp=start + timedelta(seconds=rng.randrange(25 * 3600)),
            light_id=str(light),
            light_name=rng.choice((None, "", f"Lumière {light}")),
            trigger=rng.choice(("ws", "rest", "scene", "automation", "all_lights", None)),
            bri_before=rng.randrange(255),
            bri_after=rng.randrange(255),
        ))
    async with engine.begin() as conn:
        await conn.run_sync(lambda sync: LightAdjustment.metadata.create_all(sync, tables=tables))
        await conn.execute(LightAdjustment.__table__.delete())
        await conn.execute(LightAdjustment.__table__.insert(), rows)
    del rows

    services = [mod.JournalService.__new__(mod.JournalService) for mod in modules]

    async def collect(index):
        return await services[index]._collect_sections(start, end, day)

    # Observe the common driver boundary, including the direct lighting cursor.
    execute = Cursor.execute

    async def record_sql(cursor, statement, parameters=None):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append((statement, parameters))
        return await execute(cursor, statement, parameters)

    def record_load(instance, context):
        nonlocal loads
        loads += 1

    results = []
    traces = []
    event.listen(LightAdjustment, "load", record_load)
    try:
        with patch.object(Cursor, "execute", record_sql):
            for index, service in enumerate(services):
                statements, loads = [], 0
                sections = await collect(index)
                assert sections["lights"]["total"] == count
                results.append((sections, service._compose_markdown(day, sections)))
                traces.append(statements)
                assert len(statements) == 4
                print(f"{count:5} {'base' if index == 0 else 'stream'}: "
                      f"SELECTs={len(statements)}, ORM light loads={loads}", flush=True)
                assert loads == 0
    finally:
        event.remove(LightAdjustment, "load", record_load)
    assert results[0] == results[1]
    assert traces[0][:1] == traces[1][:1] and traces[0][2:] == traces[1][2:]
    (before, params), (after, new_params) = traces[0][1], traces[1][1]
    assert before.partition("FROM ")[2].split() == after.partition("FROM ")[2].split()
    assert params == new_params
    async with engine.connect() as conn:
        async def plan(sql):
            rows = await conn.exec_driver_sql("EXPLAIN QUERY PLAN " + sql, params)
            return [row[3] for row in rows]

        assert await plan(before) == await plan(after)
    if count == 60:
        print(before, after, params, sep="\n")

    cpu, wall, peak = ([], []), ([], []), ([], [])
    for pair in range(12):
        for index in (pair % 2, 1 - pair % 2):
            gc.collect()
            cpu_start, wall_start = process_time_ns(), perf_counter_ns()
            await collect(index)
            elapsed_wall = perf_counter_ns() - wall_start
            elapsed_cpu = process_time_ns() - cpu_start
            if pair >= 2:
                cpu[index].append(elapsed_cpu / 1e6)
                wall[index].append(elapsed_wall / 1e6)
    for pair in range(4):
        for index in (pair % 2, 1 - pair % 2):
            gc.collect()
            tracemalloc.start()
            try:
                await collect(index)
                peak[index].append(tracemalloc.get_traced_memory()[1] / 1024)
            finally:
                tracemalloc.stop()
    for index, label in enumerate(("base", "stream")):
        print(f"{count:5} {label}: CPU {format_timing(cpu[index])} ms, "
              f"wall {format_timing(wall[index])} ms, "
              f"median peak {statistics.median(peak[index]):.1f} KiB", flush=True)


async def main():
    print(f"Python {sys.version.split()[0]}, SQLAlchemy {sqlalchemy.__version__}, "
          f"SQLite {sqlite3.sqlite_version}")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        modules = load_services(async_sessionmaker(engine))
        for count in (60, 3600, 18000):
            await benchmark(engine, modules, count)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
