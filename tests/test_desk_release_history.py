"""Desk-only mode changes must reach history without starting media callbacks."""

from datetime import timezone
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock

import pytest

from backend.services.ml.ml_logger import MLDecisionLogger
from tests import test_watching_path_release as path_release

trip = path_release.trip


def _history(engine):
    record = AsyncMock()
    engine._event_logger = SimpleNamespace(log_mode_change=record, log_light_adjustment=AsyncMock())
    music = AsyncMock()
    engine.register_on_mode_change(music)
    return record, music


async def test_direct_release_records_idle_once(trip):
    await path_release._depart(trip)
    engine = trip.engine
    record, music = _history(engine)
    await trip.tick(32, "couch")
    assert await engine._reconcile_desk_activity_from_physical_source()
    assert engine.current_mode == "idle"
    assert not await engine._reconcile_desk_activity_from_physical_source()
    record.assert_awaited_once_with(
        mode="idle", previous_mode="watching", source="time", enrich=False, occurred_at=ANY
    )
    music.assert_not_awaited()


async def test_release_next_label_uses_effective_edge_even_without_idle_callback(trip, monkeypatch):
    monkeypatch.setattr("backend.services.ml.ml_logger.datetime", SimpleNamespace(now=trip.now_at))
    engine = trip.engine
    logger = MLDecisionLogger(AsyncMock())
    logger.set_forecast_exit_reader(engine.forecast_exit)
    logger.backfill_actual_range = AsyncMock()
    logger.backfill_predictor_actual_range = AsyncMock()
    engine.register_on_mode_change(logger.on_mode_change)
    await path_release._depart(trip)
    assert logger._last_mode == "watching"
    await trip.tick(32, "couch")
    assert await engine._reconcile_desk_activity_from_physical_source()
    start = trip.now.astimezone(timezone.utc)
    assert engine.current_mode == "idle"
    logger.backfill_predictor_actual_range.assert_not_awaited()
    logger.backfill_actual_range.reset_mock()
    await trip.tick(45, "desk")
    await engine.report_activity(
        "working", "process", factors=[{"key": "device", "value": "desktop"}]
    )
    end = trip.now.astimezone(timezone.utc)
    assert engine.forecast_exit() == (start, end, "working")
    logger.backfill_actual_range.assert_not_awaited()
    logger.backfill_predictor_actual_range.assert_awaited_once_with("working", start, until=end)
    # A repeated callback observes the same edge but may not label it again.
    await logger.on_mode_change("working")
    logger.backfill_predictor_actual_range.assert_awaited_once_with("working", start, until=end)


@pytest.mark.parametrize("case", ["heartbeat", "stale", "superseded", "late"])
async def test_release_does_not_invent_idle(trip, monkeypatch, case):
    await path_release._depart(trip, renew=case == "heartbeat")
    engine = trip.engine
    record, music = _history(engine)
    await trip.tick(32, "couch")
    if case == "stale":
        engine._desk_activity_owner = None
    elif case == "late":

        async def replace_after_broadcast():
            assert engine.current_mode == "idle"
            engine._current_mode = "working"

        monkeypatch.setattr(engine, "_broadcast_mode", replace_after_broadcast)
    elif case == "superseded":

        async def supersede(mode, revision):
            assert mode == "idle"
            engine._current_mode = "working"

        monkeypatch.setattr(engine, "_refresh_camera_owner_if_current", supersede)
    await engine._reconcile_desk_activity_from_physical_source()
    assert engine.current_mode == ("working" if case in ("superseded", "late") else "watching")
    record.assert_not_awaited()
    music.assert_not_awaited()


@pytest.mark.parametrize("desktop", ["working", "watching"])
async def test_physical_selection_records_only_changed_desk_predecessor(trip, desktop):
    engine = trip.engine
    for mode, device in ((desktop, "desktop"), ("watching", "latitude")):
        await engine.report_activity(mode, "process", factors=[{"key": "device", "value": device}])
    assert engine.current_mode == "watching"
    record, music = _history(engine)
    await trip.tick(2, "desk")
    assert await engine._reconcile_desk_activity_from_physical_source()
    assert engine.current_mode == desktop
    if desktop == "working":
        record.assert_awaited_once_with(
            mode="working", previous_mode="watching", source="process", enrich=False, occurred_at=ANY
        )
    else:
        record.assert_not_awaited()
    music.assert_not_awaited()
