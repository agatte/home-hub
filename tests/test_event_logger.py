"""
Tests for the EventLogger retry queue + threshold alerts.

The retry path is exercised by patching `async_session` so the first call
fails with a transient `OperationalError` and the second call succeeds. We
then drive the drain function manually instead of waiting 30s.
"""
import logging
from contextlib import asynccontextmanager
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError

from backend.services import event_logger as event_logger_module
from backend.services.event_logger import (
    EventLogger,
    RETRY_QUEUE_MAXLEN,
    WARN_THRESHOLDS,
)


class _FakeSession:
    """Minimal async-session stand-in that tracks adds + commits."""

    def __init__(self) -> None:
        self.added = []
        self.committed = False

    async def execute(self, *_args, **_kwargs):
        # Backfill SELECT path returns "no prior event"
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        return result

    def add(self, obj) -> None:
        self.added.append(obj)

    async def commit(self) -> None:
        self.committed = True


def _failing_then_succeeding_session(fail_times: int):
    """
    Build an `async_session` replacement whose `__aenter__` raises
    OperationalError `fail_times` times, then yields working FakeSessions.
    """
    state = {"calls": 0, "sessions": []}

    @asynccontextmanager
    async def cm():
        state["calls"] += 1
        if state["calls"] <= fail_times:
            raise OperationalError("stmt", {}, Exception("locked"))
        s = _FakeSession()
        state["sessions"].append(s)
        yield s

    return cm, state


@pytest.mark.asyncio
async def test_transient_error_enqueues_then_drain_succeeds():
    # log_mode_change now opens two sessions per call: one for the audio_class
    # lookup (failures are swallowed silently — best-effort enrichment) and
    # one for the actual write. fail_times=2 makes both fail on the first
    # call so the write enqueues; the drain's session call then succeeds.
    cm, state = _failing_then_succeeding_session(fail_times=2)
    el = EventLogger()

    with patch.object(event_logger_module, "async_session", cm):
        await el.log_mode_change(mode="working", previous_mode="idle", source="test")
        # First write failed → queued, no drop yet.
        assert el.get_drop_counts()["mode"] == 0
        assert el.get_queue_depth() == 1

        # Drive one drain cycle manually — third async_session() call succeeds.
        await el._drain_once()

        assert el.get_queue_depth() == 0
        assert el.get_drop_counts()["mode"] == 0
        assert state["calls"] == 3
        assert len(state["sessions"]) == 1
        assert state["sessions"][0].committed


@pytest.mark.asyncio
async def test_persistent_error_drops_after_max_attempts():
    """A transient failure gets three retries before its first drop."""
    cm, _state = _failing_then_succeeding_session(fail_times=999)
    el = EventLogger()

    with patch.object(event_logger_module, "async_session", cm):
        await el.log_mode_change(mode="working", previous_mode="idle", source="test")
        # Initial enqueue (attempts=1) — no drop yet.
        assert el.get_drop_counts()["mode"] == 0

        for _ in range(2):
            await el._drain_once()
            assert el.get_queue_depth() == 1
            assert el.get_drop_counts()["mode"] == 0

        await el._drain_once()
        assert el.get_queue_depth() == 0
        assert el.get_drop_counts()["mode"] == 1


@pytest.mark.asyncio
async def test_integrity_error_drops_immediately_no_retry():
    """Deterministic errors aren't queued — they go straight to drop."""

    @asynccontextmanager
    async def cm():
        raise IntegrityError("stmt", {}, Exception("dup"))
        yield  # pragma: no cover

    el = EventLogger()
    with patch.object(event_logger_module, "async_session", cm):
        await el.log_mode_change(mode="working", previous_mode="idle", source="test")

    assert el.get_drop_counts()["mode"] == 1
    assert el.get_queue_depth() == 0


@pytest.mark.asyncio
async def test_overflow_increments_when_queue_full():
    cm, _state = _failing_then_succeeding_session(fail_times=999)
    el = EventLogger()

    with patch.object(event_logger_module, "async_session", cm):
        # Fill the queue.
        for _ in range(RETRY_QUEUE_MAXLEN):
            await el.log_mode_change(mode="working", previous_mode=None, source="t")
        assert el.get_queue_depth() == RETRY_QUEUE_MAXLEN

        # One more should overflow.
        await el.log_mode_change(mode="idle", previous_mode="working", source="t")

        assert el.get_overflow_counts()["mode"] >= 1
        # Total drops include the overflow drop.
        assert el.get_drop_counts()["mode"] >= 1


@pytest.mark.asyncio
async def test_warn_threshold_logged(caplog):
    """First WARN_THRESHOLDS[0] drops should trigger one WARN log."""
    cm, _state = _failing_then_succeeding_session(fail_times=999)
    el = EventLogger()
    threshold = WARN_THRESHOLDS[0]

    with patch.object(event_logger_module, "async_session", cm):
        with caplog.at_level(logging.WARNING, logger="home_hub.events"):
            # Force overflow drops so the drop counter reaches the threshold
            # without depending on retry-loop scheduling.
            for _ in range(RETRY_QUEUE_MAXLEN + threshold - 1):
                await el.log_mode_change(mode="m", previous_mode=None, source="t")
            assert el.get_drop_counts()["mode"] == threshold - 1
            assert not any("drops" in rec.message for rec in caplog.records)
            await el.log_mode_change(mode="m", previous_mode=None, source="t")

    assert el.get_drop_counts()["mode"] == threshold
    warnings = [rec.message for rec in caplog.records if rec.levelno == logging.WARNING and "drops" in rec.message]
    assert len(warnings) == 1
    assert warnings[0].startswith(f"event_logger mode: {threshold} drops ")


@pytest.mark.asyncio
async def test_start_and_stop_are_idempotent():
    el = EventLogger()
    task1 = await el.start()
    task2 = await el.start()
    # Same task returned because the first is still running.
    assert task1 is task2
    await el.stop()
    assert task1.cancelled() or task1.done()
    # Stop is safe to call again.
    await el.stop()


@pytest.mark.asyncio
async def test_skipped_no_change_light_adjustment_does_not_touch_db():
    """before == after means nothing actually changed — skip the write entirely."""
    calls = {"n": 0}

    @asynccontextmanager
    async def cm():
        calls["n"] += 1
        yield _FakeSession()

    el = EventLogger()
    with patch.object(event_logger_module, "async_session", cm):
        await el.log_light_adjustment(
            light_id="1",
            bri_before=100,
            bri_after=100,
        )
    assert calls["n"] == 0




class _FakePresenceFusion:
    def __init__(self, zone=None, posture=None) -> None:
        self._zone = zone
        self._posture = posture

    def latest_zone(self):
        return self._zone

    def latest_posture(self):
        return self._posture

    def latest_zone_posture(self):
        return self._zone, self._posture


@pytest.mark.asyncio
async def test_log_light_adjustment_enriches_with_presence_context(ml_db):
    """Manual light rows carry fused zone/posture for zone-aware learning."""
    from sqlalchemy import select as sa_select

    from backend.models import LightAdjustment

    el = EventLogger()
    el.set_presence_fusion(_FakePresenceFusion(zone="desk", posture="upright"))

    await el.log_light_adjustment(
        light_id="2",
        bri_before=40,
        bri_after=70,
        mode_at_time="watching",
        trigger="ws",
    )

    async with ml_db() as session:
        row = (await session.execute(sa_select(LightAdjustment))).scalar_one()
    assert row.zone_at_time == "desk"
    assert row.posture_at_time == "upright"

# ---------------------------------------------------------------------------
# Enrichment — camera + audio context on activity_events rows
# ---------------------------------------------------------------------------

class _FakeCameraService:
    """Stand-in for CameraService — exposes the three properties EventLogger reads."""

    def __init__(self, zone=None, posture=None, ema_lux=None) -> None:
        self.zone = zone
        self.posture = posture
        self.ema_lux = ema_lux


@pytest.mark.asyncio
@pytest.mark.parametrize("prior", ["watching", "sleeping"])
async def test_idle_history_and_forecast_agree_across_exit(
    prior, ml_db, monkeypatch, mock_hue, mock_hue_v2, mock_ws,
):
    from datetime import datetime
    from unittest.mock import AsyncMock

    from sqlalchemy import select

    from backend.models import ActivityEvent, MLDecision
    from backend.services.ml import ml_logger
    from tests.test_kitchen_navigation_handoff import Walk
    from tests.test_watching_path_release import _depart

    walk = Walk(monkeypatch, mock_hue, mock_hue_v2, mock_ws)
    walk.start = walk.start.replace(hour=21)
    walk.now = walk.start

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return walk.now_at(tz)

    monkeypatch.setattr(event_logger_module, "datetime", Clock)
    monkeypatch.setattr(ml_logger, "datetime", Clock)
    engine = walk.engine
    engine._current_mode = "idle"
    engine._persist_override_state = AsyncMock()
    engine._event_logger = EventLogger()
    logger = ml_logger.MLDecisionLogger(mock_ws)
    logger.set_forecast_exit_reader(engine.forecast_exit)
    engine.register_on_mode_change(logger.on_mode_change)

    async def delayed_broadcast():
        if engine.current_mode == "idle":
            from datetime import timedelta
            walk.now += timedelta(seconds=2)

    engine._broadcast_mode = delayed_broadcast
    try:
        if prior == "watching":
            await _depart(walk)
            await walk.tick(32, "couch")
            assert await engine._reconcile_desk_activity_from_physical_source()
        else:
            await engine.set_manual_override("sleeping", source="api:test")
            await walk.tick(32)
            await engine.clear_override(source="api:test", user_requested_auto=True)
        assert engine.current_mode == "idle"
        await walk.tick(36)
        key = await logger.log_decision(
            "watching", 0.7, "ml", broadcast=False, factors={"idle_shadow": True},
        )
        await walk.tick(45, "desk")
        await engine.report_activity("working", "process", factors=[{"key": "device", "value": "desktop"}])
        async with ml_db() as session:
            rows = list(await session.scalars(select(ActivityEvent).order_by(ActivityEvent.id)))
            assert [r.mode for r in rows] == [prior, "idle", "working"]
            assert rows[1].previous_mode == prior
            assert rows[1].duration_seconds == 13
            assert rows[2].previous_mode == "idle"
            forecast = await session.get(MLDecision, key)
            assert rows[1].timestamp <= forecast.timestamp < rows[2].timestamp
            assert forecast.actual_mode == "working"
    finally:
        await engine.close()


@pytest.mark.asyncio
async def test_history_only_idle_skips_sensors_and_closes_previous_interval(ml_db):
    from sqlalchemy import select

    from backend.models import ActivityEvent

    writer = EventLogger()
    with (
        patch.object(writer, "_snapshot_camera_state") as camera,
        patch.object(writer, "_lookup_recent_audio_class") as audio,
    ):
        for mode, prior, source in (
            ("working", "watching", "process"),
            ("idle", "working", "time"),
            ("sleeping", "idle", "process"),
            ("idle", "sleeping", "user_auto"),
        ):
            await writer.log_mode_change(mode, prior, source, enrich=False)
        camera.assert_not_called()
        audio.assert_not_called()

    async with ml_db() as session:
        rows = list(await session.scalars(select(ActivityEvent).order_by(ActivityEvent.id)))
    assert [r.mode for r in rows] == ["working", "idle", "sleeping", "idle"]
    assert all((r.zone, r.posture, r.lux, r.audio_class) == (None,) * 4 for r in rows)
    for before, after in zip(rows, rows[1:], strict=False):
        assert after.previous_mode == before.mode
        assert before.duration_seconds == int((after.timestamp - before.timestamp).total_seconds())
    assert rows[-1].duration_seconds is None


@pytest.mark.asyncio
async def test_log_mode_change_enriches_with_camera_state(ml_db):
    """zone/posture/lux from the camera service land on the new ActivityEvent row."""
    from sqlalchemy import select as sa_select

    from backend.models import ActivityEvent

    cam = _FakeCameraService(zone="bed", posture="reclined", ema_lux=42.5)
    el = EventLogger(camera_service=cam)

    await el.log_mode_change(mode="relax", previous_mode="working", source="manual")

    async with ml_db() as session:
        rows = (await session.execute(sa_select(ActivityEvent))).scalars().all()
    assert len(rows) == 1
    row = rows[0]
    assert row.mode == "relax"
    assert row.zone == "bed"
    assert row.posture == "reclined"
    assert row.lux == 42.5
    assert row.audio_class is None  # No audio_ml row seeded


@pytest.mark.asyncio
async def test_log_mode_change_enriches_with_recent_audio_class(ml_db):
    """audio_class pulls top_class from the most recent audio_ml ml_decisions row."""
    from sqlalchemy import select as sa_select

    from backend.models import ActivityEvent, MLDecision

    # Seed a recent audio_ml decision — uses SQL-side `datetime('now')` default.
    async with ml_db() as session:
        session.add(MLDecision(
            predicted_mode="silence",
            applied=False,
            confidence=0.92,
            decision_source="audio_ml",
            factors={"top_class": "speech_single", "rms_avg": 0.18},
        ))
        await session.commit()

    el = EventLogger()  # No camera_service — tests the audio path in isolation
    await el.log_mode_change(mode="working", previous_mode="idle", source="process")

    async with ml_db() as session:
        rows = (await session.execute(sa_select(ActivityEvent))).scalars().all()
    assert len(rows) == 1
    assert rows[0].audio_class == "speech_single"
    assert rows[0].zone is None
    assert rows[0].posture is None
    assert rows[0].lux is None


@pytest.mark.asyncio
@pytest.mark.parametrize("trusted_class", [None, "music"])
async def test_training_and_live_audio_ignore_quarantined_labels(ml_db, trusted_class):
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import select

    from backend.models import ActivityEvent, MLDecision
    from backend.services.ml.feature_builder import latest_audio_class

    now = datetime.now(timezone.utc)
    async with ml_db() as session:
        if trusted_class:
            session.add(MLDecision(
                timestamp=now - timedelta(seconds=10), decision_source="audio_ml",
                predicted_mode="relax", applied=False, confidence=0.8,
                factors={"top_class": trusted_class},
            ))
        session.add(MLDecision(
            timestamp=now, decision_source="audio_ml", quarantined=True,
            predicted_mode="gaming", applied=False, confidence=0.9,
            factors={"top_class": "game_audio"},
        ))
        await session.commit()

    assert await latest_audio_class() == trusted_class
    await EventLogger().log_mode_change(mode="working", previous_mode="idle", source="process")
    async with ml_db() as session:
        row = (await session.execute(select(ActivityEvent))).scalar_one()
    assert row.audio_class == trusted_class


@pytest.mark.asyncio
async def test_log_mode_change_audio_lookup_ignores_stale_rows(ml_db):
    """audio_ml rows older than 60s must not leak into the new event's audio_class."""
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import select as sa_select

    from backend.models import ActivityEvent, MLDecision

    stale = datetime.now(timezone.utc) - timedelta(seconds=120)
    async with ml_db() as session:
        session.add(MLDecision(
            timestamp=stale,
            predicted_mode="silence",
            applied=False,
            confidence=0.9,
            decision_source="audio_ml",
            factors={"top_class": "music"},
        ))
        await session.commit()

    el = EventLogger()
    await el.log_mode_change(mode="cooking", previous_mode="idle", source="manual")

    async with ml_db() as session:
        rows = (await session.execute(sa_select(ActivityEvent))).scalars().all()
    assert rows[0].audio_class is None  # Stale row ignored


class _FakeWeatherService:
    """Stand-in for WeatherService — only get_cached() is consumed."""

    def __init__(self, weather=None) -> None:
        self._weather = weather

    def get_cached(self):
        return self._weather


@pytest.mark.asyncio
async def test_log_light_adjustment_captures_weather_class(ml_db):
    """A wired weather_service populates the new weather_class column."""
    from sqlalchemy import select as sa_select

    from backend.models import LightAdjustment

    weather = _FakeWeatherService(
        weather={"description": "Thunderstorms in vicinity"},
    )
    el = EventLogger(weather_service=weather)
    await el.log_light_adjustment(
        light_id="1", bri_before=100, bri_after=180,
        mode_at_time="gaming", trigger="ws",
    )
    async with ml_db() as session:
        rows = (await session.execute(sa_select(LightAdjustment))).scalars().all()
    assert len(rows) == 1
    assert rows[0].weather_class == "thunderstorm"


@pytest.mark.asyncio
async def test_log_light_adjustment_no_weather_service_writes_null(ml_db):
    """Without a wired weather_service, weather_class is None (DB NULL)."""
    from sqlalchemy import select as sa_select

    from backend.models import LightAdjustment

    el = EventLogger()  # no weather_service
    await el.log_light_adjustment(
        light_id="1", bri_before=100, bri_after=200,
        mode_at_time="working", trigger="ws",
    )
    async with ml_db() as session:
        rows = (await session.execute(sa_select(LightAdjustment))).scalars().all()
    assert rows[0].weather_class is None


@pytest.mark.asyncio
async def test_log_light_adjustment_caller_weather_class_wins(ml_db):
    """When the caller passes weather_class explicitly, the service lookup
    is skipped — useful for synthetic / backfill calls."""
    from sqlalchemy import select as sa_select

    from backend.models import LightAdjustment

    weather = _FakeWeatherService(
        weather={"description": "Sunny and clear"},
    )
    el = EventLogger(weather_service=weather)
    await el.log_light_adjustment(
        light_id="1", bri_before=100, bri_after=180,
        weather_class="rain",  # explicit override
    )
    async with ml_db() as session:
        rows = (await session.execute(sa_select(LightAdjustment))).scalars().all()
    assert rows[0].weather_class == "rain"


@pytest.mark.asyncio
async def test_log_mode_change_camera_disabled_session_logs_none(ml_db):
    """Camera service present but properties returning None (disabled / not yet committed)
    stores None values rather than crashing or lying."""
    from sqlalchemy import select as sa_select

    from backend.models import ActivityEvent

    cam = _FakeCameraService(zone=None, posture=None, ema_lux=None)
    el = EventLogger(camera_service=cam)

    await el.log_mode_change(mode="working", previous_mode="idle", source="process")

    async with ml_db() as session:
        rows = (await session.execute(sa_select(ActivityEvent))).scalars().all()
    assert rows[0].zone is None
    assert rows[0].posture is None
    assert rows[0].lux is None


@pytest.mark.asyncio
async def test_set_camera_service_late_bind_works(ml_db):
    """set_camera_service after construction (bootstrap order) wires correctly."""
    from sqlalchemy import select as sa_select

    from backend.models import ActivityEvent

    el = EventLogger()  # No camera at construction
    cam = _FakeCameraService(zone="desk", posture="upright", ema_lux=180.0)
    el.set_camera_service(cam)

    await el.log_mode_change(mode="working", previous_mode="idle", source="process")

    async with ml_db() as session:
        rows = (await session.execute(sa_select(ActivityEvent))).scalars().all()
    assert rows[0].zone == "desk"
    assert rows[0].posture == "upright"
    assert rows[0].lux == 180.0


@pytest.mark.asyncio
async def test_log_sonos_event_persists_learning_session_provenance(ml_db):
    from sqlalchemy import select as sa_select
    from backend.models import SonosPlaybackEvent

    el = EventLogger()
    await el.log_sonos_event(
        event_type="owned_retained",
        favorite_title="Lo-Fi",
        mode_at_time="working",
        triggered_by="owned_session",
        session_id="lease-123",
        ownership_lease_id="lease-123",
    )

    async with ml_db() as session:
        row = (await session.execute(sa_select(SonosPlaybackEvent))).scalar_one()
    assert row.session_id == "lease-123"
    assert row.ownership_lease_id == "lease-123"
