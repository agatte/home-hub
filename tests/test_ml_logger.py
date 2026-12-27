"""
Tests for MLDecisionLogger — DB writes, broadcast, accuracy, override rate.
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import CursorResult, select, text, update
from sqlalchemy.ext.asyncio import AsyncConnection, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from backend.models import ActivityEvent, MLDecision, MLMetric
from backend.services.ml.ml_logger import MLDecisionLogger


@pytest.fixture
def logger(mock_ws):
    return MLDecisionLogger(ws_manager=mock_ws)


@pytest.mark.asyncio
class TestLogDecision:
    async def test_writes_row(self, logger, ml_db):
        decision_id = await logger.log_decision(
            predicted_mode="working",
            confidence=0.92,
            decision_source="fusion",
            factors={"why": "test"},
            applied=True,
        )
        assert decision_id is not None
        async with ml_db() as session:
            result = await session.execute(select(MLDecision))
            rows = result.scalars().all()
        assert len(rows) == 1
        row = rows[0]
        assert row.predicted_mode == "working"
        assert row.confidence == 0.92
        assert row.decision_source == "fusion"
        assert row.factors == {"why": "test"}
        assert row.applied is True

    async def test_broadcast_uses_inserted_id_without_rereading(self, logger, ml_db, mock_ws):
        from sqlalchemy import event

        operations = []

        @event.listens_for(ml_db.kw["bind"].sync_engine, "before_cursor_execute")
        def record_sql(conn, cursor, statement, *args):
            operations.append(statement.split()[0])

        decision_id = await logger.log_decision(
            predicted_mode="working", confidence=0.8,
            decision_source="ml", broadcast=True,
        )
        assert operations == ["INSERT"]
        async with ml_db() as session:
            assert decision_id == await session.scalar(select(MLDecision.id))
        assert [(t, data["id"]) for t, data in mock_ws.broadcasts] == [("ml_decision", decision_id)]

    async def test_broadcast_false_no_ws(self, logger, ml_db, mock_ws):
        await logger.log_decision(
            predicted_mode="working", confidence=0.8,
            decision_source="ml", broadcast=False,
        )
        assert not mock_ws.broadcasts

    async def test_applied_false_still_recorded(self, logger, ml_db):
        await logger.log_decision(
            predicted_mode="relax", confidence=0.5,
            decision_source="rule", applied=False, broadcast=False,
        )
        async with ml_db() as session:
            result = await session.execute(select(MLDecision))
            row = result.scalar_one()
        assert row.applied is False


@pytest.mark.asyncio
class TestOnModeChange:
    async def test_first_call_records_no_backfill(self, logger, ml_db):
        # No prior _last_mode → backfill skipped, just records state.
        await logger.on_mode_change("working")
        assert logger._last_mode == "working"
        assert logger._last_transition_at is not None

    async def test_second_call_backfills_window(self, logger, ml_db):
        # First on_mode_change establishes the session start. Decision rows
        # written AFTER this point are inside the window the next call will
        # backfill.
        await logger.on_mode_change("working")

        await logger.log_decision(
            predicted_mode="working", confidence=0.9,
            decision_source="fusion", broadcast=False,
        )
        await logger.log_decision(
            predicted_mode="gaming", confidence=0.6,
            decision_source="fusion", broadcast=False,
        )

        # Second backfills "working" onto rows in the window.
        await logger.on_mode_change("gaming")

        async with ml_db() as session:
            result = await session.execute(select(MLDecision))
            rows = result.scalars().all()
        # Both rows should now carry actual_mode='working'.
        assert all(r.actual_mode == "working" for r in rows)


@pytest.mark.asyncio
class TestOnModeChangePredictor:
    """Predictor rows (decision_source='ml') get tagged with the entering
    mode on idle → predictable-mode transitions, not the leaving mode.

    The predictor is gated to log only while current_mode='idle' (see
    automation_engine.py). Each row's predicted_mode is a forecast of
    "what mode comes next out of idle"; the truth tag is the new mode
    being entered. Without this branch, every predictor row would be
    tagged actual_mode='idle' and predicted != actual would always hold.
    """

    @pytest.mark.parametrize("changed", [False, True])
    async def test_shadow_tick_before_first_callback(self, logger, ml_db, changed):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch

        from tests.test_bedroom_gradient import Room, _single_lighting_tick

        room = Room(bind=False, hour=14)
        engine = room.engine
        engine._current_mode = "idle"
        logger.set_forecast_exit_reader(engine.forecast_exit)
        engine._idle_entered_at = room.now
        engine._ml_logger = logger
        factors = {"features": {}}

        async def predict(**kwargs):
            assert kwargs["current_mode"] == "idle"
            if changed:
                engine._mode_transition_revision += 1
            return dict(predicted_mode="working", confidence=0.72, shadow=True, factors=factors)

        engine._behavioral_predictor = SimpleNamespace(predict=predict)
        try:
            with patch("backend.services.ml.feature_builder.latest_audio_class", AsyncMock(return_value=None)):
                await _single_lighting_tick(room)
            engine._current_mode = "watching"
            await logger.on_mode_change("watching")
            async with ml_db() as session:
                rows = list(await session.scalars(select(MLDecision).where(MLDecision.decision_source == "ml")))
            assert len(rows) == (0 if changed else 1)
            if rows:
                assert rows[0].factors == {"features": {}, "idle_shadow": True}
                assert rows[0].actual_mode == "watching"
            assert factors == {"features": {}}
        finally:
            await engine.close()

    async def test_slow_commit_does_not_move_forecast_into_later_idle(self, logger, ml_db, monkeypatch):
        import asyncio
        from sqlalchemy.ext.asyncio import AsyncSession

        from tests.test_bedroom_gradient import Room

        engine = Room(bind=False).engine
        engine._current_mode = "idle"
        logger.set_forecast_exit_reader(engine.forecast_exit)
        await logger.on_mode_change("idle")
        started, release = asyncio.Event(), asyncio.Event()
        original = AsyncSession.commit

        async def delayed(session):
            if session.new:
                started.set()
                await release.wait()
            return await original(session)

        monkeypatch.setattr(AsyncSession, "commit", delayed)
        pending = asyncio.create_task(logger.log_decision(
            "working", 0.8, "ml", broadcast=False, factors={"idle_shadow": True},
        ))
        try:
            await asyncio.wait_for(started.wait(), 3)
            for mode in ("working", "idle"):
                engine._current_mode = mode
                await logger.on_mode_change(mode)
            release.set()
            key = await pending
            engine._current_mode = "gaming"
            await logger.on_mode_change("gaming")
            async with ml_db() as session:
                assert (await session.get(MLDecision, key)).actual_mode is None
        finally:
            release.set()
            await pending
            await engine.close()

    @pytest.mark.parametrize("startup", [True, False])
    async def test_overtaken_exit_cannot_label_later_mode(self, logger, ml_db, startup):
        import asyncio

        from tests.test_bedroom_gradient import Room

        engine = Room(bind=False).engine
        engine._current_mode = "idle"
        logger.set_forecast_exit_reader(engine.forecast_exit)
        started, release = asyncio.Event(), asyncio.Event()

        async def slow_callback(mode):
            if mode == "working":
                started.set()
                await release.wait()

        engine.register_on_mode_change(slow_callback)
        engine.register_on_mode_change(logger.on_mode_change)
        if not startup:
            await logger.on_mode_change("idle")
        key = await logger.log_decision(
            "gaming", 0.8, "ml", broadcast=False, factors={"idle_shadow": True},
        )
        first = asyncio.create_task(engine.report_activity("working", "process"))
        try:
            await asyncio.wait_for(started.wait(), 3)
            await engine.report_activity("gaming", "process")
            assert engine.current_mode == "gaming"
            assert logger._last_mode == "gaming"
        finally:
            release.set()
            await first
            await engine.close()
        async with ml_db() as session:
            assert (await session.get(MLDecision, key)).actual_mode is None

    @pytest.mark.parametrize("destination", ["watching", "sleeping"])
    async def test_first_exit_only_owns_current_startup_shadow(self, logger, ml_db, destination):
        async def forecast(owner, marked):
            return await owner.log_decision(
                "working", 0.8, "ml", broadcast=False,
                factors={"idle_shadow": True} if marked else {},
            )

        start = datetime.now(timezone.utc)
        logger.set_forecast_exit_reader(lambda: (start, datetime.now(timezone.utc), destination))
        old = await forecast(MLDecisionLogger(None), True)
        current = await forecast(logger, True)
        other = await forecast(logger, False)
        await logger.on_mode_change(destination)
        await logger.on_mode_change("gaming")
        async with ml_db() as session:
            assert (await session.get(MLDecision, old)).actual_mode is None
            assert (await session.get(MLDecision, other)).actual_mode is None
            expected = "watching" if destination == "watching" else None
            assert (await session.get(MLDecision, current)).actual_mode == expected

    async def test_delayed_backfill_respects_exit_time(self, logger, ml_db, monkeypatch):
        import backend.services.ml.ml_logger as module

        exit_time = datetime.now(timezone.utc)
        clock = [exit_time]

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return clock[0]

        monkeypatch.setattr(module, "datetime", Clock)
        logger._last_mode = "idle"
        logger._last_transition_at = exit_time - timedelta(hours=3)
        async with ml_db() as session:
            for seconds in (-7201, -7200, -1, 0, 1):
                session.add(MLDecision(
                    timestamp=exit_time + timedelta(seconds=seconds),
                    predicted_mode="working", decision_source="ml", applied=False,
                ))
            await session.commit()

        async def slow_update(*args, **kwargs):
            clock[0] += timedelta(seconds=5)

        monkeypatch.setattr(logger, "backfill_actual_range", slow_update)
        await logger.on_mode_change("gaming")
        async with ml_db() as session:
            labels = await session.scalars(select(MLDecision.actual_mode).order_by(MLDecision.id))
            assert list(labels) == [None, "gaming", "gaming", None, None]

    async def test_idle_to_working_tags_ml_rows_with_working(
        self, logger, ml_db,
    ):
        # Establish session start in idle.
        await logger.on_mode_change("idle")
        # Predictor logs a forecast during idle.
        await logger.log_decision(
            predicted_mode="working", confidence=0.92,
            decision_source="ml", broadcast=False,
        )
        # Idle → working: predictor row should be tagged 'working'.
        await logger.on_mode_change("working")

        async with ml_db() as session:
            row = (await session.execute(select(MLDecision))).scalar_one()
        assert row.decision_source == "ml"
        assert row.actual_mode == "working"

    async def test_non_predictor_rows_use_leaving_mode_semantics(
        self, logger, ml_db,
    ):
        # Standard backfill semantics preserved for other lanes — the
        # predictor branch in on_mode_change must not affect them.
        await logger.on_mode_change("idle")
        await logger.log_decision(
            predicted_mode="working", confidence=0.8,
            decision_source="process", broadcast=False,
        )
        await logger.log_decision(
            predicted_mode="working", confidence=0.7,
            decision_source="fusion", broadcast=False,
        )
        await logger.on_mode_change("working")

        async with ml_db() as session:
            rows = (await session.execute(
                select(MLDecision).order_by(MLDecision.id.asc())
            )).scalars().all()
        # Both non-ml rows tagged with the leaving mode (idle).
        assert rows[0].decision_source == "process"
        assert rows[0].actual_mode == "idle"
        assert rows[1].decision_source == "fusion"
        assert rows[1].actual_mode == "idle"

    async def test_working_to_gaming_no_predictor_backfill(
        self, logger, ml_db,
    ):
        # Predictor doesn't log during non-idle; the new branch is gated
        # on _last_mode='idle'. If an ml row somehow exists in a
        # non-idle window, it must NOT get tagged via either path
        # (standard backfill excludes ml; predictor backfill needs
        # _last_mode='idle' which isn't true here).
        await logger.on_mode_change("working")
        await logger.log_decision(
            predicted_mode="gaming", confidence=0.6,
            decision_source="ml", broadcast=False,
        )
        await logger.on_mode_change("gaming")

        async with ml_db() as session:
            row = (await session.execute(select(MLDecision))).scalar_one()
        assert row.decision_source == "ml"
        assert row.actual_mode is None

    async def test_idle_to_sleeping_skips_predictor_backfill(
        self, logger, ml_db,
    ):
        # 'sleeping' is not in PREDICTABLE_MODES — predictor never
        # predicts it, so tagging would be meaningless. Row stays NULL.
        await logger.on_mode_change("idle")
        await logger.log_decision(
            predicted_mode="working", confidence=0.5,
            decision_source="ml", broadcast=False,
        )
        await logger.on_mode_change("sleeping")

        async with ml_db() as session:
            row = (await session.execute(select(MLDecision))).scalar_one()
        assert row.decision_source == "ml"
        assert row.actual_mode is None


@pytest.mark.asyncio
class TestBackfillActualRange:
    async def test_only_updates_rows_since_cutoff(self, logger, ml_db):
        """A row older than `since` and the 2h cap stays NULL."""
        old = datetime.now(timezone.utc) - timedelta(hours=5)
        recent = datetime.now(timezone.utc) - timedelta(minutes=10)
        async with ml_db() as session:
            session.add(MLDecision(
                timestamp=old, predicted_mode="working", confidence=0.8,
                decision_source="fusion", applied=True,
            ))
            session.add(MLDecision(
                timestamp=recent, predicted_mode="gaming", confidence=0.7,
                decision_source="fusion", applied=True,
            ))
            await session.commit()

        n = await logger.backfill_actual_range(
            "working", since=datetime.now(timezone.utc) - timedelta(minutes=30),
        )
        assert n == 1

        async with ml_db() as session:
            result = await session.execute(
                select(MLDecision).order_by(MLDecision.timestamp.asc())
            )
            rows = result.scalars().all()
        assert rows[0].actual_mode is None  # old row untouched
        assert rows[1].actual_mode == "working"

    async def test_exclude_sources_skips_listed_lanes(self, logger, ml_db):
        """exclude_sources=('ml',) keeps predictor rows untouched while
        still tagging other lanes — used by on_mode_change to hand off
        predictor rows to backfill_predictor_actual_range."""
        recent = datetime.now(timezone.utc) - timedelta(minutes=10)
        async with ml_db() as session:
            session.add(MLDecision(
                timestamp=recent, predicted_mode="working", confidence=0.9,
                decision_source="ml", applied=False,
            ))
            session.add(MLDecision(
                timestamp=recent, predicted_mode="working", confidence=0.9,
                decision_source="fusion", applied=True,
            ))
            await session.commit()

        n = await logger.backfill_actual_range(
            "idle", since=datetime.now(timezone.utc) - timedelta(minutes=30),
            exclude_sources=("ml",),
        )
        assert n == 1  # only fusion row tagged

        async with ml_db() as session:
            rows = (await session.execute(
                select(MLDecision).order_by(MLDecision.id.asc())
            )).scalars().all()
        ml_row = next(r for r in rows if r.decision_source == "ml")
        fusion_row = next(r for r in rows if r.decision_source == "fusion")
        assert ml_row.actual_mode is None
        assert fusion_row.actual_mode == "idle"


@pytest.mark.asyncio
class TestGetRecent:
    async def test_returns_descending_limited(self, logger, ml_db):
        for i in range(5):
            await logger.log_decision(
                predicted_mode=f"mode{i}", confidence=0.5,
                decision_source="ml", broadcast=False,
            )
        rows = await logger.get_recent(limit=3)
        assert len(rows) == 3
        # Most recent first — last inserted has highest id.
        assert rows[0]["predicted_mode"] == "mode4"


@pytest.mark.asyncio
class TestComputeAccuracy:
    async def test_known_set(self, logger, ml_db):
        now = datetime.now(timezone.utc)
        async with ml_db() as session:
            # 3 correct, 1 wrong, 1 unfilled.
            for predicted, actual in [
                ("working", "working"),
                ("working", "working"),
                ("gaming", "gaming"),
                ("relax", "watching"),
            ]:
                session.add(MLDecision(
                    timestamp=now - timedelta(hours=1),
                    predicted_mode=predicted, actual_mode=actual,
                    confidence=0.9, decision_source="fusion", applied=True,
                ))
            session.add(MLDecision(
                timestamp=now - timedelta(hours=1),
                predicted_mode="working", actual_mode=None,
                confidence=0.9, decision_source="fusion", applied=True,
            ))
            await session.commit()

        result = await logger.compute_accuracy(days=7)
        assert result["total"] == 4
        assert result["correct"] == 3
        assert result["accuracy"] == pytest.approx(0.75)


@pytest.mark.asyncio
class TestComputeAccuracyBySource:
    async def test_per_signal_breakdown(self, logger, ml_db):
        now = datetime.now(timezone.utc)
        # Two fusion rows: process voted right both times, camera voted
        # right once and wrong once.
        async with ml_db() as session:
            session.add(MLDecision(
                timestamp=now - timedelta(hours=1),
                predicted_mode="working", actual_mode="working",
                confidence=0.9, decision_source="fusion", applied=True,
                factors={"signal_details": {
                    "process": {"mode": "working", "stale": False},
                    "camera": {"mode": "working", "stale": False},
                }},
            ))
            session.add(MLDecision(
                timestamp=now - timedelta(hours=1),
                predicted_mode="gaming", actual_mode="gaming",
                confidence=0.8, decision_source="fusion", applied=True,
                factors={"signal_details": {
                    "process": {"mode": "gaming", "stale": False},
                    "camera": {"mode": "relax", "stale": False},
                }},
            ))
            await session.commit()

        result = await logger.compute_accuracy_by_source(days=14)
        assert result["process"] == pytest.approx(1.0)
        assert "camera" not in result


@pytest.mark.asyncio
class TestFusionHistory:
    @pytest.fixture
    async def history(self, ml_db):
        now = datetime.now(timezone.utc)
        row = dict(
            timestamp=now, predicted_mode="working", actual_mode="working",
            applied=False, decision_source="fusion", quarantined=False,
            factors={"signal_details": {
                "process": {"mode": "working", "vote_status": "agrees"},
                "rule_engine": {"mode": "relax", "stale": False},
            }},
        )
        async with ml_db() as session:
            await session.execute(MLDecision.__table__.insert(), [
                *([row] * 512),
                dict(row, actual_mode="relax"),
                dict(row, actual_mode=None),
                dict(row, timestamp=now - timedelta(days=15)),
                dict(row, quarantined=True),
                dict(row, decision_source="ml"),
            ])
            # Put a tied legacy timestamp without fractions across page boundaries.
            await session.execute(text("UPDATE ml_decisions SET timestamp = substr(timestamp, 1, 19)"))
            await session.commit()

    async def test_accumulates_all_batches_and_filters_the_same_rows(self, logger, history):
        assert await logger.compute_per_source_metrics() == {
            "process": {"samples": 513, "correct": 512, "accuracy": 512 / 513},
            "rule_engine": {"samples": 513, "correct": 1, "accuracy": 1 / 513},
        }
        assert await logger.compare_strategies() == {
            "fusion": {"total": 513, "correct": 512, "accuracy": 512 / 513},
            "process": {"total": 513, "correct": 512, "accuracy": 512 / 513},
            "rule_engine": {"total": 513, "correct": 1, "accuracy": 1 / 513},
        }

    async def test_pending_transaction_rollback_cannot_mix_pages(
        self, logger, history, ml_db, monkeypatch,
    ):
        async with ml_db() as writer:
            # These pending changes predate the scan. Rolling them back does
            # not advance either data_version or total_changes.
            await writer.execute(
                update(MLDecision).where(MLDecision.actual_mode.isnot(None))
                .values(actual_mode="gaming")
            )
            execute = AsyncConnection.execute

            async def read(conn, statement, *args, **kwargs):
                result = await execute(conn, statement, *args, **kwargs)
                if statement.is_select and writer.in_transaction():
                    await writer.rollback()
                return result

            monkeypatch.setattr(AsyncConnection, "execute", read)
            result = await logger.compare_strategies()
            assert not writer.in_transaction()
            assert result["fusion"]["total"] == 513
            assert result["process"]["correct"] == result["rule_engine"]["correct"] == 0

        # A new report should see all the original labels again.
        assert (await logger.compare_strategies())["process"]["correct"] == 512

    async def test_commit_on_another_connection_restarts_the_scan(self, logger, monkeypatch):
        # Separate SQLite connections to one transient database. Only
        # data_version sees the other connection's commit.
        engine = create_async_engine(
            "sqlite+aiosqlite:///file:fusion_history?mode=memory&cache=shared&uri=true",
            poolclass=NullPool,
        )
        monkeypatch.setattr("backend.services.ml.ml_logger.async_session", async_sessionmaker(engine))
        monkeypatch.setattr("backend.services.ml.ml_logger._FUSION_PAGE_SIZE", 1)
        try:
            async with engine.connect() as writer:
                await writer.run_sync(MLDecision.__table__.create)
                row = dict(predicted_mode="working", actual_mode="working",
                           applied=False, decision_source="fusion")
                await writer.execute(MLDecision.__table__.insert(), [row, row])
                await writer.commit()
                execute = AsyncConnection.execute
                changed = False

                async def read(conn, statement, *args, **kwargs):
                    nonlocal changed
                    result = await execute(conn, statement, *args, **kwargs)
                    if statement.is_select and not changed:
                        changed = True
                        await writer.execute(update(MLDecision).values(actual_mode="gaming"))
                        await writer.commit()
                    return result

                monkeypatch.setattr(AsyncConnection, "execute", read)
                result = await logger.compare_strategies()
                assert result["fusion"] == {"total": 2, "correct": 0, "accuracy": 0.0}
        finally:
            await engine.dispose()

    @pytest.mark.parametrize("method", ["compute_per_source_metrics", "compare_strategies"])
    @pytest.mark.parametrize("writes", [1, 2])
    async def test_discards_changed_scans_and_bounds_retries(
        self, logger, history, ml_db, monkeypatch, method, writes,
    ):
        # These sessions share the in-memory SQLite connection. Change a row
        # already counted on page one, once or on both paged attempts.
        reads = []
        execute = AsyncConnection.execute

        async def read(conn, statement, *args, **kwargs):
            if statement.is_select:
                reads.append("LIMIT" in str(statement))
                if len(reads) in (2, 4) and len(reads) // 2 <= writes:
                    async with ml_db() as writer:
                        await writer.execute(
                            update(MLDecision).where(MLDecision.id == len(reads) // 2)
                            .values(actual_mode="relax")
                        )
                        await writer.commit()
            return await execute(conn, statement, *args, **kwargs)

        monkeypatch.setattr(AsyncConnection, "execute", read)
        result = await getattr(logger, method)()
        # Two complete attempts, then a single unpaged statement if needed.
        assert reads == [True] * 4 + ([False] if writes == 2 else [])
        assert result["process"]["correct"] == 512 - writes
        assert result["rule_engine"]["correct"] == 1 + writes
        if method == "compute_per_source_metrics":
            assert result["process"]["samples"] == 513
        else:
            assert result["fusion"]["total"] == 513
            assert result["fusion"]["correct"] == 512 - writes

    @pytest.mark.parametrize("method", ["compute_per_source_metrics", "compare_strategies"])
    @pytest.mark.parametrize("error", [ConnectionError, asyncio.CancelledError])
    async def test_interrupted_read_closes_result_and_discards_counts(
        self, logger, history, ml_db, monkeypatch, method, error,
    ):
        session = ml_db()
        monkeypatch.setattr("backend.services.ml.ml_logger.async_session", lambda: session)
        partitions = CursorResult.partitions
        results = []

        def interrupt(result, *args, **kwargs):
            for rows in partitions(result, *args, **kwargs):
                results.append((result, len(rows)))
                yield rows
                raise error("interrupted after the first batch")

        monkeypatch.setattr(CursorResult, "partitions", interrupt)
        if method == "compute_per_source_metrics" and error is ConnectionError:
            assert await logger.compute_per_source_metrics() == {}
        else:
            with pytest.raises(error, match="interrupted"):
                await getattr(logger, method)()
        (result, size), = results
        assert 0 < size < 512
        assert result.closed
        assert not session.in_transaction()

    async def test_malformed_details_keep_each_reports_failure_policy(self, logger, ml_db):
        async with ml_db() as session:
            session.add(MLDecision(
                predicted_mode="working", actual_mode="working", applied=False,
                decision_source="fusion", factors={"signal_details": ["bad"]},
            ))
            await session.commit()

        assert await logger.compute_per_source_metrics() == {}
        with pytest.raises(AttributeError):
            await logger.compare_strategies()


@pytest.mark.asyncio
class TestComputePerSourceMetrics:
    """Richer view of per-source accuracy with sample + correct counts."""

    async def test_returns_accuracy_samples_correct(self, logger, ml_db):
        now = datetime.now(timezone.utc)
        async with ml_db() as session:
            # 2 fusion rows. process: 2/2 correct. camera: 1/2 correct.
            session.add(MLDecision(
                timestamp=now - timedelta(hours=1),
                predicted_mode="working", actual_mode="working",
                confidence=0.9, decision_source="fusion", applied=True,
                factors={"signal_details": {
                    "process": {"mode": "working", "stale": False},
                    "camera": {"mode": "working", "stale": False},
                }},
            ))
            session.add(MLDecision(
                timestamp=now - timedelta(hours=1),
                predicted_mode="gaming", actual_mode="gaming",
                confidence=0.8, decision_source="fusion", applied=True,
                factors={"signal_details": {
                    "process": {"mode": "gaming", "stale": False},
                    "camera": {"mode": "relax", "stale": False},
                }},
            ))
            await session.commit()

        rich = await logger.compute_per_source_metrics(days=14)
        assert rich["process"] == {
            "accuracy": pytest.approx(1.0),
            "samples": 2,
            "correct": 2,
        }
        assert "camera" not in rich

    @pytest.mark.parametrize("correct", [0, 5, 10])
    async def test_presence_quality_is_independent_of_mode_agreement(self, logger, ml_db, correct):
        # Independent labels exist only in the test. Unknown means abstention,
        # and a missing truth label cannot grade even a confident report.
        labels = ["present", "absent"] * 5 + ["present", "unknown"]
        opposite = {"present": "absent", "absent": "present"}
        reports = [truth if i < correct else opposite[truth]
                   for i, truth in enumerate(labels[:10])] + ["unknown", "present"]
        judged = [(a, b) for a, b in zip(labels, reports) if "unknown" not in (a, b)]
        assert len(judged) == 10
        assert sum(a == b for a, b in judged) == correct
        now = datetime.now(timezone.utc)
        async with ml_db() as session:
            for i, report in enumerate(reports):
                mode = "idle" if i == 0 else "working"
                details = {"process": {"mode": mode, "vote_status": "agrees"}}
                if report != "unknown":
                    details["camera"] = {
                        "mode": "idle", "vote_status": "agrees" if i == 0 else "disagrees",
                        "factors": [{"key": "presence", "value": report}],
                    }
                session.add(MLDecision(
                    timestamp=now - timedelta(minutes=i + 1), predicted_mode=mode, actual_mode=mode,
                    confidence=0.9, decision_source="fusion", applied=False,
                    factors={"signal_details": details},
                ))
            await session.commit()
        assert await logger.compute_per_source_metrics() == {
            "process": {"accuracy": 1.0, "samples": 12, "correct": 12},
        }

    async def test_malformed_vote_does_not_erase_other_samples(self, logger, ml_db):
        now = datetime.now(timezone.utc)
        async with ml_db() as session:
            for i, status in enumerate(("agrees", ["bad"], {"bad": True})):
                session.add(MLDecision(
                    timestamp=now - timedelta(minutes=i + 1),
                    predicted_mode="working", actual_mode="working",
                    confidence=0.9, decision_source="fusion", applied=False,
                    factors={"signal_details": {
                        "process": {"mode": "working", "vote_status": status},
                        "rule_engine": {"mode": "working", "vote_status": "agrees"},
                    }},
                ))
            await session.commit()

        assert await logger.compute_per_source_metrics() == {
            "process": {"accuracy": 1.0, "samples": 1, "correct": 1},
            "rule_engine": {"accuracy": 1.0, "samples": 3, "correct": 3},
        }

        comparison = await logger.compare_strategies()
        assert comparison["process"]["total"] == 1
        assert comparison["rule_engine"]["total"] == 3

    async def test_v2_abstentions_and_untrusted_lanes_do_not_train(self, logger, ml_db):
        now = datetime.now(timezone.utc)
        async with ml_db() as session:
            session.add(MLDecision(
                timestamp=now - timedelta(hours=1),
                predicted_mode="working", actual_mode="working",
                confidence=0.9, decision_source="fusion", applied=False,
                factors={"signal_details": {
                    "process": {"mode": "working", "vote_status": "agrees", "stale": False},
                    "camera": {"mode": "working", "vote_status": "abstains", "stale": False},
                    "audio_ml": {"mode": "working", "vote_status": "untrusted", "stale": False, "untrusted": True},
                    "rule_engine": {"mode": "working", "vote_status": "stale", "stale": True},
                }},
            ))
            await session.commit()

        rich = await logger.compute_per_source_metrics(days=14)
        assert rich == {
            "process": {"accuracy": pytest.approx(1.0), "samples": 1, "correct": 1},
        }

    async def test_compare_strategies_skips_v2_abstentions(self, logger, ml_db):
        now = datetime.now(timezone.utc)
        async with ml_db() as session:
            session.add(MLDecision(
                timestamp=now - timedelta(hours=1),
                predicted_mode="working", actual_mode="working",
                confidence=0.9, decision_source="fusion", applied=False,
                factors={"signal_details": {
                    "process": {"mode": "working", "vote_status": "abstains", "stale": False},
                    "rule_engine": {"mode": "working", "vote_status": "agrees", "stale": False},
                }},
            ))
            await session.commit()

        result = await logger.compare_strategies(days=14)
        assert result["fusion"] == {"total": 1, "correct": 1, "accuracy": pytest.approx(1.0)}
        assert result["process"]["total"] == 0
        assert result["process"]["accuracy"] is None
        assert result["rule_engine"] == {"total": 1, "correct": 1, "accuracy": pytest.approx(1.0)}

    async def test_legacy_wrapper_still_returns_flat_dict(self, logger, ml_db):
        """compute_accuracy_by_source must remain a flat {src: float} dict
        so update_weights_from_accuracy and /retune-weights keep working."""
        now = datetime.now(timezone.utc)
        async with ml_db() as session:
            session.add(MLDecision(
                timestamp=now - timedelta(hours=1),
                predicted_mode="working", actual_mode="working",
                confidence=0.9, decision_source="fusion", applied=True,
                factors={"signal_details": {
                    "process": {"mode": "working", "stale": False},
                }},
            ))
            await session.commit()

        flat = await logger.compute_accuracy_by_source(days=14)
        assert flat == {"process": pytest.approx(1.0)}


@pytest.mark.asyncio
class TestPersistAccuracyMetrics:
    """Nightly persistence of per-source accuracy into ml_metrics."""

    async def test_writes_one_row_per_source(self, logger, ml_db):
        metrics = {
            "process": {"accuracy": 0.91, "samples": 200, "correct": 182},
            "camera": {"accuracy": 0.17, "samples": 100, "correct": 17},
            "rule_engine": {"accuracy": 0.42, "samples": 195, "correct": 82},
            "audio_ml": {"accuracy": 0.55, "samples": 180, "correct": 99},
        }
        n = await logger.persist_accuracy_metrics(metrics, window_days=14)
        assert n == 3

        async with ml_db() as session:
            rows = (await session.execute(
                select(MLMetric).order_by(MLMetric.metric_name)
            )).scalars().all()

        assert len(rows) == 3
        names = [r.metric_name for r in rows]
        assert names == ["accuracy_audio_ml", "accuracy_process", "accuracy_rule_engine"]
        rule = next(r for r in rows if r.metric_name == "accuracy_rule_engine")
        assert rule.value == pytest.approx(0.42)
        assert rule.extra == {
            "samples": 195, "correct": 82, "window_days": 14,
        }
        assert rule.date == datetime.now(timezone.utc).date()

    async def test_idempotent_on_repeat_call(self, logger, ml_db):
        """Running twice in the same UTC day must leave one row per source,
        not two — delete-then-insert handles re-runs cleanly."""
        first = {
            "process": {"accuracy": 0.80, "samples": 100, "correct": 80},
            "rule_engine": {"accuracy": 0.50, "samples": 100, "correct": 50},
        }
        second = {
            "process": {"accuracy": 0.85, "samples": 110, "correct": 93},
            "rule_engine": {"accuracy": 0.55, "samples": 110, "correct": 60},
        }

        await logger.persist_accuracy_metrics(first, window_days=14)
        await logger.persist_accuracy_metrics(second, window_days=14)

        async with ml_db() as session:
            rows = (await session.execute(select(MLMetric))).scalars().all()

        assert len(rows) == 2
        process = next(r for r in rows if r.metric_name == "accuracy_process")
        # Second call's value should win.
        assert process.value == pytest.approx(0.85)
        assert process.extra["samples"] == 110

    async def test_empty_metrics_writes_nothing(self, logger, ml_db):
        n = await logger.persist_accuracy_metrics({})
        assert n == 0
        async with ml_db() as session:
            rows = (await session.execute(select(MLMetric))).scalars().all()
        assert rows == []


@pytest.mark.asyncio
class TestComputePredictionDiversity:
    async def _seed(self, ml_db, mode_counts: dict, days_old: float = 0.5):
        """Seed `decision_source='ml'` rows with the given mode distribution."""
        ts = datetime.now(timezone.utc) - timedelta(days=days_old)
        async with ml_db() as session:
            for mode, n in mode_counts.items():
                for _ in range(n):
                    session.add(MLDecision(
                        timestamp=ts,
                        predicted_mode=mode,
                        confidence=0.9,
                        decision_source="ml",
                        applied=False,
                    ))
            await session.commit()

    async def test_no_predictions_blocks(self, logger, ml_db):
        result = await logger.compute_prediction_diversity()
        assert result["diverse"] is False
        assert result["reason"] == "no_predictions"
        assert result["total"] == 0

    async def test_insufficient_samples_blocks(self, logger, ml_db):
        await self._seed(ml_db, {"working": 10, "gaming": 5})
        result = await logger.compute_prediction_diversity(min_samples=50)
        assert result["diverse"] is False
        assert result["reason"] == "insufficient_samples"
        assert result["total"] == 15
        assert result["unique_modes"] == 2

    async def test_single_class_blocks(self, logger, ml_db):
        # Reproduces the 4/27 single-class collapse pattern.
        await self._seed(ml_db, {"working": 60})
        result = await logger.compute_prediction_diversity()
        assert result["diverse"] is False
        assert result["reason"] == "single_class"
        assert result["unique_modes"] == 1
        assert result["top_mode_share"] == 1.0

    async def test_near_single_class_blocks(self, logger, ml_db):
        # 96% one mode, 4% another → still degenerate.
        await self._seed(ml_db, {"working": 96, "idle": 4})
        result = await logger.compute_prediction_diversity()
        assert result["diverse"] is False
        assert result["reason"] == "near_single_class"
        assert result["top_mode_share"] == pytest.approx(0.96)

    async def test_diverse_passes(self, logger, ml_db):
        await self._seed(ml_db, {
            "working": 40, "gaming": 20, "watching": 25, "idle": 15,
        })
        result = await logger.compute_prediction_diversity()
        assert result["diverse"] is True
        assert result["reason"] == "ok"
        assert result["unique_modes"] == 4
        assert result["total"] == 100

    async def test_window_excludes_stale_rows(self, logger, ml_db):
        # 40 rows from 30 days ago — outside the 7d default window.
        await self._seed(ml_db, {"working": 40}, days_old=30)
        result = await logger.compute_prediction_diversity(days=7)
        assert result["diverse"] is False
        assert result["reason"] == "no_predictions"

    async def test_other_decision_sources_ignored(self, logger, ml_db):
        # Fusion rows with diverse predictions don't unblock the predictor gate.
        ts = datetime.now(timezone.utc) - timedelta(hours=1)
        async with ml_db() as session:
            for mode in ("working", "gaming", "watching", "relax", "idle"):
                for _ in range(20):
                    session.add(MLDecision(
                        timestamp=ts,
                        predicted_mode=mode,
                        confidence=0.9,
                        decision_source="fusion",
                        applied=True,
                    ))
            await session.commit()
        result = await logger.compute_prediction_diversity()
        assert result["diverse"] is False
        assert result["reason"] == "no_predictions"


@pytest.mark.asyncio
class TestComputeOverrideRate:
    async def test_shape_with_seeded_events(self, logger, ml_db):
        now = datetime.now(timezone.utc)
        async with ml_db() as session:
            # One auto event then a manual override 1 minute later.
            session.add(ActivityEvent(
                timestamp=now - timedelta(minutes=10),
                mode="working", source="automation",
            ))
            session.add(ActivityEvent(
                timestamp=now - timedelta(minutes=9),
                mode="relax", source="manual",
            ))
            # Cold manual switch hours later — no prior in 5min window.
            session.add(ActivityEvent(
                timestamp=now - timedelta(hours=2),
                mode="gaming", source="manual",
            ))
            await session.commit()

        result = await logger.compute_override_rate(days=1, window_minutes=5)
        for key in (
            "total_manual", "overrides", "cold_switches",
            "overrides_per_day", "window_minutes", "window_days",
        ):
            assert key in result
        assert result["total_manual"] == 2
        assert result["overrides"] == 1
        assert result["cold_switches"] == 1
