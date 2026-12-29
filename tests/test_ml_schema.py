"""Check ML startup and the remaining SQLite fallback without a disk database."""

from datetime import date, datetime
from unittest.mock import Mock

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import create_async_engine

from backend import database
from backend.models import Base, MLDecision, MLMetric


@pytest.fixture
async def startup_db(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "DATA_DIR", Mock())
    try:
        yield engine
    finally:
        await engine.dispose()


def layout(conn, table):
    info = conn.exec_driver_sql(f"PRAGMA table_info({table})")
    return {row.name: tuple(row[2:]) for row in info}, inspect(conn).get_indexes(table)


@pytest.mark.parametrize("fallback", [False, True], ids=["fresh", "raw_fallback"])
async def test_ml_creation_paths(startup_db, db_engine, fallback):
    # Normal startup uses metadata first. Also exercise the missing-table branch
    # directly until the duplicate DDL is retired (#29).
    tables = [MLDecision.__table__, MLMetric.__table__]
    if fallback:
        others = [t for t in Base.metadata.sorted_tables if t not in tables]
        async with startup_db.begin() as conn:
            await conn.run_sync(Base.metadata.create_all, tables=others)
            await database._run_migrations(conn)
    else:
        await database.init_db()

    async with startup_db.begin() as conn, db_engine.connect() as reference:
        for table in tables:
            model, indexes = await reference.run_sync(layout, table.name)
            actual, actual_indexes = await conn.run_sync(layout, table.name)
            # table_info omits the SQLite rule for reusing deleted row IDs.
            ddl = await conn.exec_driver_sql(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table.name,)
            )
            assert ("AUTOINCREMENT" in ddl.scalar_one().upper()) == fallback, table.name
            assert actual_indexes == indexes
            assert actual.keys() == model.keys()
            # Historical differences in type, nullability, default and primary key.
            known = {"id": (("INTEGER", 1, None, 1), ("INTEGER", 0, None, 1))}
            if table is MLDecision.__table__:
                known["timestamp"] = (
                    ("DATETIME", 1, None, 0), ("DATETIME", 0, "datetime('now')", 0)
                )
                known["quarantined"] = (("BOOLEAN", 1, None, 0), ("BOOLEAN", 1, "0", 0))
            for name, expected in model.items():
                if actual[name] != expected:
                    assert fallback and (expected, actual[name]) == known.get(name), name

        await conn.execute(
            MLDecision.__table__.insert(),
            {"predicted_mode": "working", "decision_source": "ml", "applied": False},
        )
        first = (await conn.execute(select(MLDecision))).one()
        assert isinstance(first.timestamp, datetime)
        assert first.quarantined is False


async def test_ml_startup_preserves_existing_history(startup_db):
    # Frozen pre-quarantine fixture. The current model cannot create this layout.
    async with startup_db.begin() as conn:
        await conn.exec_driver_sql("""
            CREATE TABLE ml_decisions (
                id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp DATETIME DEFAULT (datetime('now')),
                predicted_mode VARCHAR(50) NOT NULL, actual_mode VARCHAR(50),
                applied BOOLEAN NOT NULL, confidence FLOAT, decision_source VARCHAR(30) NOT NULL,
                factors JSON
            )
        """)
        await conn.exec_driver_sql(
            "CREATE INDEX ix_ml_decisions_timestamp ON ml_decisions(timestamp)"
        )
        await conn.exec_driver_sql("""
            INSERT INTO ml_decisions VALUES
            (9, '2026-05-25 03:15:00', 'working', NULL, 0, 0.75, 'ml', '{"sample":1}')
        """)
        await conn.run_sync(MLMetric.__table__.create)
        await conn.execute(MLMetric.__table__.insert(), {
            "id": 7, "date": date(2026, 5, 25), "metric_name": "accuracy_camera",
            "value": 0.75, "extra": {"samples": 4},
        })

    await database.init_db()
    async with startup_db.begin() as conn:
        initial = (await conn.execute(select(MLDecision))).one()
        assert initial == (
            9, datetime(2026, 5, 25, 3, 15), "working", None, False, 0.75, "ml", {"sample": 1}, False
        )
        await conn.execute(MLDecision.__table__.insert(), {
            "predicted_mode": "relax", "decision_source": "ml", "applied": False,
            "quarantined": True,
        })
        before = (await conn.execute(select(MLDecision).order_by(MLDecision.id))).all()
        assert len(before) == 2 and before[-1].quarantined is True

    await database.init_db()
    async with startup_db.connect() as conn:
        assert (await conn.execute(select(MLDecision).order_by(MLDecision.id))).all() == before
        metric = (await conn.execute(select(MLMetric))).one()
        assert metric == (7, date(2026, 5, 25), "accuracy_camera", 0.75, {"samples": 4})
