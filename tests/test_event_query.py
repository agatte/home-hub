"""
Tests for the event query service — summary, patterns, timeline, pagination.

Uses in-memory SQLite with seeded event data. Does not test via HTTP
(that's covered by test_api_routes.py) — tests the service layer directly.
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.models import ActivityEvent, LightAdjustment, SceneActivation, SonosPlaybackEvent
from backend.services.event_query_service import EventQueryService, _since


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
async def seeded_db(monkeypatch, db_engine):
    """Create an in-memory DB with event data and patch async_session."""
    session_factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)

    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        # Activity events — spread over last 7 days
        for i in range(10):
            session.add(ActivityEvent(
                timestamp=now - timedelta(days=i % 7, hours=i),
                mode="working" if i % 3 == 0 else "gaming" if i % 3 == 1 else "idle",
                previous_mode="idle",
                source="process" if i % 2 == 0 else "manual",
                duration_seconds=3600 if i < 8 else None,
            ))

        # Light adjustments
        for i in range(5):
            session.add(LightAdjustment(
                timestamp=now - timedelta(hours=i * 2),
                light_id="1" if i < 3 else "2",
                light_name="Living Room" if i < 3 else "Bedroom",
                bri_before=100, bri_after=200,
                mode_at_time="working",
                trigger="ws" if i < 4 else "rest",
            ))

        # Sonos events
        for i in range(4):
            session.add(SonosPlaybackEvent(
                timestamp=now - timedelta(hours=i * 3),
                event_type="auto_play" if i < 2 else "pause",
                favorite_title="Lo-Fi Beats" if i < 2 else None,
                mode_at_time="working",
                triggered_by="auto" if i < 2 else "manual",
            ))

        # Scene activations
        for i in range(3):
            session.add(SceneActivation(
                timestamp=now - timedelta(hours=i * 4),
                scene_id="deep_focus",
                scene_name="Deep Focus",
                source="preset",
                mode_at_time="working",
            ))

        await session.commit()

    monkeypatch.setattr("backend.services.event_query_service.async_session", session_factory)
    return db_engine


@pytest.fixture
def service():
    return EventQueryService()


# ---------------------------------------------------------------------------
# _since helper
# ---------------------------------------------------------------------------

class TestSince:
    """Test the _since helper."""

    def test_returns_datetime_in_past(self):
        result = _since(7)
        assert result < datetime.now(timezone.utc)

    def test_clamps_to_max(self):
        result_90 = _since(90)
        result_100 = _since(100)
        # Both should be ~90 days ago (100 clamped)
        diff = abs((result_90 - result_100).total_seconds())
        assert diff < 2  # within 2 seconds

    def test_clamps_minimum(self):
        result = _since(0)
        # Should be 1 day ago minimum
        expected = datetime.now(timezone.utc) - timedelta(days=1)
        diff = abs((result - expected).total_seconds())
        assert diff < 2


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

class TestSummary:
    """Test get_summary() aggregation."""

    async def test_returns_all_sections(self, seeded_db, service):
        result = await service.get_summary(days=7)
        assert "activity" in result
        assert "lights" in result
        assert "sonos" in result
        assert "scenes" in result
        assert result["period_days"] == 7

    async def test_activity_counts(self, seeded_db, service):
        result = await service.get_summary(days=7)
        activity = result["activity"]
        assert activity["total_transitions"] == 10
        assert "working" in activity["modes"]
        assert "process" in activity["sources"]

    async def test_avg_duration(self, seeded_db, service):
        result = await service.get_summary(days=7)
        avg = result["activity"]["avg_mode_duration_minutes"]
        assert avg == {"working": 60.0, "gaming": 60.0, "idle": 60.0}

    async def test_light_stats(self, seeded_db, service):
        result = await service.get_summary(days=7)
        lights = result["lights"]
        assert lights["total_adjustments"] == 5
        assert lights["most_adjusted_light"]["id"] == "1"
        assert lights["most_adjusted_light"]["count"] == 3

    async def test_sonos_stats(self, seeded_db, service):
        result = await service.get_summary(days=7)
        sonos = result["sonos"]
        assert sonos["total_events"] == 4
        assert sonos["by_type"]["auto_play"] == 2
        assert len(sonos["top_favorites"]) >= 1

    async def test_scene_stats(self, seeded_db, service):
        result = await service.get_summary(days=7)
        scenes = result["scenes"]
        assert scenes["total_activations"] == 3
        assert scenes["by_source"]["preset"] == 3


# ---------------------------------------------------------------------------
# Activity history
# ---------------------------------------------------------------------------

class TestActivity:
    """Test get_activity() pagination and filtering."""

    async def test_returns_events(self, seeded_db, service):
        result = await service.get_activity(days=7)
        assert result["total"] == 10
        assert len(result["events"]) == 10

    async def test_activity_page_includes_filtered_total_in_one_read(self, seeded_db, service):
        reads = []

        @event.listens_for(seeded_db.sync_engine, "before_cursor_execute")
        def capture(conn, cursor, statement, *args):
            reads.append(statement)

        page = await service.get_activity(limit=6)
        assert len(reads) == 1
        assert page["total"] == 10
        assert len(page["events"]) == 6
        assert "activity_events.zone" not in reads[0]

        filtered = await service.get_activity(mode="working", source="manual", limit=1, offset=1)
        assert len(reads) == 2
        assert filtered["total"] == 2
        assert [row["id"] for row in filtered["events"]] == [4]

        empty = await service.get_activity(mode="missing")
        assert len(reads) == 3
        assert empty["total"] == 0
        assert empty["events"] == []

        beyond = await service.get_activity(mode="working", source="manual", offset=2)
        assert beyond["total"] == 2
        assert beyond["events"] == []
        assert len(reads) == 5

        zero = await service.get_activity(limit=0)
        assert zero == {"total": 10, "limit": 0, "offset": 0, "events": []}
        assert len(reads) == 7

    async def test_filter_by_mode(self, seeded_db, service):
        result = await service.get_activity(days=7, mode="gaming")
        assert result["total"] == 3
        assert [e["id"] for e in result["events"]] == [8, 2, 5]
        assert all(e["mode"] == "gaming" for e in result["events"])

    async def test_filter_by_source(self, seeded_db, service):
        result = await service.get_activity(days=7, source="manual")
        assert result["total"] == 5
        assert [e["id"] for e in result["events"]] == [8, 2, 10, 4, 6]
        assert all(e["source"] == "manual" for e in result["events"])

    async def test_pagination(self, seeded_db, service):
        page1 = await service.get_activity(days=7, limit=3, offset=0)
        page2 = await service.get_activity(days=7, limit=3, offset=3)
        assert len(page1["events"]) == 3
        assert len(page2["events"]) == 3
        # Different events
        ids1 = {e["id"] for e in page1["events"]}
        ids2 = {e["id"] for e in page2["events"]}
        assert ids1.isdisjoint(ids2)


# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

class TestPatterns:
    """Test get_patterns() analysis."""

    async def test_returns_structure(self, seeded_db, service):
        result = await service.get_patterns(days=30)
        assert "by_hour" in result
        assert "by_day_hour" in result
        assert "overrides" in result

    async def test_overrides_counted(self, seeded_db, service):
        async with AsyncSession(seeded_db) as session:
            session.add(ActivityEvent(
                timestamp=datetime.now(timezone.utc) + timedelta(days=1),
                mode="watching", source="manual",
            ))
            await session.commit()
        result = await service.get_patterns(days=30)
        overrides = result["overrides"]
        assert overrides["total"] == 5  # 5 events with source="manual"
        assert overrides["override_rate"] == 0.5

    async def test_by_hour_has_entries(self, seeded_db, service):
        result = await service.get_patterns(days=30)
        assert len(result["by_hour"]) > 0
        for entry in result["by_hour"]:
            assert "hour" in entry
            assert "mode" in entry
            assert "pct" in entry


# ---------------------------------------------------------------------------
# Timeline
# ---------------------------------------------------------------------------

class TestTimeline:
    """Test get_timeline() chronological output."""

    async def test_returns_ordered(self, seeded_db, service):
        result = await service.get_timeline(days=7)
        assert len(result) == 10
        # Should be chronological (ascending)
        timestamps = [e["timestamp"] for e in result]
        assert timestamps == sorted(timestamps)


# ---------------------------------------------------------------------------
# Light and Sonos history
# ---------------------------------------------------------------------------

class TestLightEvents:
    """Test get_light_events()."""

    async def test_returns_events(self, seeded_db, service):
        result = await service.get_light_events(days=7)
        assert result["total"] == 5

    async def test_filter_by_light_id(self, seeded_db, service):
        result = await service.get_light_events(days=7, light_id="2")
        assert result["total"] == 2
        assert [e["id"] for e in result["events"]] == [4, 5]
        assert all(e["light_id"] == "2" for e in result["events"])

    async def test_filtered_pages_match_orm_filters_binds_and_order_without_entity_loads(
        self, seeded_db, service, monkeypatch
    ):
        since = _since(7)
        monkeypatch.setattr("backend.services.event_query_service._since", lambda days: since)
        async with seeded_db.begin() as conn:
            await conn.exec_driver_sql(
                "UPDATE light_adjustments "
                "SET timestamp = (SELECT timestamp FROM light_adjustments WHERE id = 2), "
                "light_name = ? WHERE id = 3",
                ("灯り",),
            )

        statements = []
        loaded_ids = []

        def capture_statement(conn, cursor, statement, params, context, executemany):
            statements.append((statement, params))

        def record_load(instance, context):
            loaded_ids.append(instance.id)

        query = select(LightAdjustment).where(
            LightAdjustment.timestamp >= since,
            LightAdjustment.light_id == "1",
            LightAdjustment.trigger == "ws",
        )
        count = select(func.count()).select_from(query.subquery())
        session_factory = async_sessionmaker(seeded_db)
        pages = []
        event.listen(seeded_db.sync_engine, "before_cursor_execute", capture_statement)
        event.listen(LightAdjustment, "load", record_load)
        try:
            for offset in (0, 1, 3):
                statements.clear()
                loaded_ids.clear()
                async with session_factory() as session:
                    total = (await session.execute(count)).scalar()
                    page_query = (
                        query.order_by(LightAdjustment.timestamp.desc()).limit(2).offset(offset)
                    )
                    rows = (await session.execute(page_query)).scalars().all()
                expected_ids = [row.id for row in rows]
                assert loaded_ids == expected_ids
                assert len(statements) == 2
                (count_sql, count_params), (page_sql, page_params) = statements
                count_tail = count_sql[count_sql.index("FROM light_adjustments"):]
                page_tail = page_sql[page_sql.index("FROM light_adjustments"):]

                statements.clear()
                loaded_ids.clear()
                page = await service.get_light_events(
                    light_id="1", trigger="ws", limit=2, offset=offset
                )
                # Compare both filters and ordering to the original ORM statements.
                assert len(statements) == (1 if rows else 2)
                sql, params = statements[0]
                assert params == count_params + page_params
                assert sql.count("SELECT count(*)") == 1
                assert count_tail in sql
                assert sql.endswith(page_tail)
                omitted = ("zone_at_time", "posture_at_time", "weather_class")
                assert all(name not in sql for name in omitted)
                if not rows:
                    fallback_sql, fallback_params = statements[1]
                    assert fallback_sql.endswith(count_tail)
                    assert fallback_params == count_params
                assert loaded_ids == []
                assert (page["total"], page["limit"], page["offset"]) == (total, 2, offset)
                assert [item["id"] for item in page["events"]] == expected_ids
                for item, row in zip(page["events"], rows):
                    assert item == {
                        col.name: (row.timestamp.isoformat() if col.name == "timestamp"
                                   else getattr(row, col.name))
                        for col in LightAdjustment.__table__.columns if col.name not in omitted
                    }
                pages.append(page)
        finally:
            event.remove(LightAdjustment, "load", record_load)
            event.remove(seeded_db.sync_engine, "before_cursor_execute", capture_statement)

        first, second, beyond_end = pages
        assert first["events"][-1] == second["events"][0]
        assert second["events"][0]["timestamp"] == second["events"][1]["timestamp"]
        tied = next(item for item in second["events"] if item["id"] == 3)
        assert tied["light_name"] == "灯り"
        assert tied["ct_after"] is None
        assert beyond_end == {"total": 3, "limit": 2, "offset": 3, "events": []}

    async def test_malformed_timestamp_raises_same_error_as_orm(self, seeded_db, service):
        async with seeded_db.begin() as conn:
            await conn.exec_driver_sql(
                "INSERT INTO light_adjustments (timestamp, light_id) VALUES (?, ?)",
                ("2999-02-30 12:00:00.000000", "invalid"),
            )
        session_factory = async_sessionmaker(seeded_db)
        async with session_factory() as session:
            with pytest.raises(ValueError) as orm_error:
                await session.execute(
                    select(LightAdjustment).where(LightAdjustment.light_id == "invalid")
                )
        with pytest.raises(type(orm_error.value)) as row_error:
            await service.get_light_events(light_id="invalid")
        assert row_error.value.args == orm_error.value.args


class TestSonosEvents:
    """Test get_sonos_events()."""

    async def test_returns_events(self, seeded_db, service):
        result = await service.get_sonos_events(days=7)
        assert result["total"] == 4

    async def test_filter_by_type(self, seeded_db, service):
        reads = []

        @event.listens_for(seeded_db.sync_engine, "before_cursor_execute")
        def capture(conn, cursor, statement, *args):
            reads.append(statement)

        result = await service.get_sonos_events(event_type="auto_play", limit=1, offset=1)
        assert len(reads) == 1
        assert "session_id" not in reads[0] and "ownership_lease_id" not in reads[0]
        assert result["total"] == 2
        assert [(e["id"], e["event_type"]) for e in result["events"]] == [(2, "auto_play")]
