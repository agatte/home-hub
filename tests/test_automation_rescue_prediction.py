"""Exercise the two automatic Relax paths with synthetic playback and no app loop."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call

import pytest
from sqlalchemy import select

from backend.models import ActivityEvent
from backend.services import automation_engine, event_logger
from backend.services.automation_engine import AutomationEngine, TZ


NOW = datetime(2026, 5, 18, 15, tzinfo=TZ)


@pytest.fixture
def hub():
    hub = AutomationEngine(
        hue=None, hue_v2=None, ws_manager=None,
        sonos=SimpleNamespace(get_status=AsyncMock(return_value={"state": "STOPPED"})),
        ml_logger=SimpleNamespace(log_decision=AsyncMock()),
    )
    hub._now = lambda: NOW
    hub._idle_entered_at = NOW - timedelta(hours=1)
    hub.set_manual_override = AsyncMock(return_value=True)
    return hub


@pytest.mark.parametrize("source", ["ambient_relax", "late_night_rescue"])
@pytest.mark.parametrize("change", [
    "sleeping", "watching", "source", "idle_cleared", "idle_restarted", "dnd",
    "disabled", "external_off", "period", "desk", "playing", "unchanged",
])
async def test_relax_rechecks_authority_after_playback_read(hub, source, change):
    late = source == "late_night_rescue"
    hub._get_time_period = lambda: "late_night" if late else "day"

    async def read():
        if change in ("sleeping", "watching"):
            hub._manual_override = True
            hub._override_mode = change
        elif change == "source":
            hub._mode_source_key = "process:desktop"
        elif change == "idle_cleared":
            hub._idle_entered_at = None
        elif change == "idle_restarted":
            hub._idle_entered_at = NOW
        elif change == "dnd":
            hub.is_dnd_active = lambda: True
        elif change == "disabled":
            hub._enabled = False
        elif change == "external_off":
            hub._external_off_detected = True
        elif change == "period":
            hub._get_time_period = lambda: "day" if late else "late_night"
        elif change == "desk":
            hub.is_recently_at_desk = lambda: True
        return {"state": "PLAYING" if change == "playing" else "STOPPED"}

    hub._sonos.get_status.side_effect = read
    await hub._maybe_auto_relax()
    hub._sonos.get_status.assert_awaited_once()
    if change == "unchanged":
        hub.set_manual_override.assert_awaited_once_with("relax", source=source)
    else:
        hub.set_manual_override.assert_not_awaited()
    if change == "desk":
        decision = hub._ml_logger.log_decision.await_args.kwargs
        assert decision["decision_source"] == source and decision["applied"] is False
        assert decision["factors"] == {"vetoed_by": "recent_desk_attendance"}


@pytest.mark.parametrize("outcome", ["accepted", "refused", "replaced", "attendance"])
async def test_prediction_records_admission_and_preserves_forecast(hub, outcome):
    revision = hub._mode_transition_revision
    prediction = {"predicted_mode": "working", "confidence": .95, "factors": {"model": "fixture"}}
    hub.set_manual_override.return_value = outcome == "accepted"
    if outcome == "replaced":
        hub._current_mode = "watching"
        hub._current_mode = "idle"
    elif outcome == "attendance":
        hub.is_recently_at_desk = lambda: True
    await hub._apply_idle_prediction(prediction, revision)
    if outcome in ("replaced", "attendance"):
        hub.set_manual_override.assert_not_awaited()
    else:
        hub.set_manual_override.assert_awaited_once_with("working", source="behavioral_predictor")
    decision = hub._ml_logger.log_decision.await_args.kwargs
    assert decision["applied"] is (outcome == "accepted")
    assert decision["predicted_mode"] == "working" and decision["confidence"] == .95
    assert decision["factors"].get("vetoed_by") == {
        "refused": "override_not_accepted", "replaced": "superseded", "attendance": "recent_desk_attendance",
    }.get(outcome)
    assert prediction["factors"] == {"model": "fixture"}


@pytest.fixture
def history_engine(ml_db, monkeypatch):
    class Clock(datetime):
        stamp = NOW

        @classmethod
        def now(cls, tz):
            return cls.stamp.astimezone(tz)

    monkeypatch.setattr(automation_engine, "datetime", Clock)
    monkeypatch.setattr(event_logger, "datetime", Clock)
    writer = event_logger.EventLogger()
    writer._lookup_recent_audio_class = AsyncMock(return_value="music")
    decisions = SimpleNamespace(log_decision=AsyncMock())
    engine = AutomationEngine(None, None, None, event_logger=writer, ml_logger=decisions)
    engine._broadcast_mode = AsyncMock()
    callback = AsyncMock()
    engine.register_on_mode_change(callback)
    engine._capture_mode_apply = Mock(return_value=AsyncMock())
    engine._persist_override_state = AsyncMock()
    return engine, Clock, callback


@pytest.mark.parametrize("path", ["prediction", "activity", "suppressed"])
@pytest.mark.parametrize("order, delay", [
    ("in_order", 0), ("in_order", 3), ("overtaken", 0), ("overtaken", 3), ("same_mode", 3),
])
async def test_late_history_cannot_replace_a_newer_owner(ml_db, history_engine, path, order, delay):
    engine, Clock, callback = history_engine
    writer = engine._event_logger
    decisions = engine._ml_logger
    first = "working" if path == "prediction" else "watching"
    last = first if order == "same_mode" else "gaming"
    replaced = False

    async def replace_once(*args, **kwargs):
        nonlocal replaced
        if replaced:
            return
        replaced = True
        Clock.stamp += timedelta(seconds=delay)
        await engine.set_manual_override(last, source="api:test")

    interrupt = replace_once if order != "in_order" else None
    if path == "prediction":
        engine._persist_override_state.side_effect = interrupt
    elif path == "activity":
        engine._capture_mode_apply.return_value.side_effect = interrupt
    else:
        engine._away_hold = engine._external_off_detected = True
        engine._refresh_camera_owner_if_current = AsyncMock(side_effect=interrupt)

    if path == "prediction":
        await engine._apply_idle_prediction(
            {"predicted_mode": first, "confidence": .96}, engine._mode_transition_revision,
        )
        assert decisions.log_decision.await_args.kwargs["applied"] is (order == "in_order")
    else:
        await engine.report_activity(first, source="audio_ml")
    if order == "in_order":
        await replace_once()

    assert engine.current_mode == last and engine.override_source == "api:test"
    expected_callbacks = [first] if path != "suppressed" and order == "in_order" else []
    if last != first:
        expected_callbacks.append(last)
    assert callback.await_args_list == [call(mode) for mode in expected_callbacks]
    async with ml_db() as session:
        rows = list(await session.scalars(select(ActivityEvent).order_by(ActivityEvent.id)))
    expected = [(first, delay)] if order == "in_order" else []
    expected.append((last, None))
    assert [(row.mode, row.duration_seconds) for row in rows] == expected
    assert writer._lookup_recent_audio_class.await_count == {"in_order": 2, "overtaken": 1, "same_mode": 0}[order]
    if order == "same_mode":
        assert rows[0].audio_class is None
        assert rows[0].timestamp == NOW.astimezone(timezone.utc).replace(tzinfo=None)


@pytest.mark.parametrize("case", ["normal", "already_detected", "same_mode", "new_mode", "source_change", "held"])
async def test_displaced_override_history_uses_the_effective_mode(ml_db, history_engine, case):
    engine, Clock, callback = history_engine
    if case == "already_detected":
        engine._current_mode = "working"
    owner = "api:held" if case == "held" else "late_night_rescue"
    assert await engine.set_manual_override("relax", source=owner)
    callback.reset_mock()
    Clock.stamp += timedelta(seconds=30)

    async def replace_during_save():
        engine._persist_override_state.side_effect = None
        Clock.stamp += timedelta(seconds=2)
        if case == "source_change":
            await engine.report_activity("working", source="camera")
        else:
            target = "gaming" if case == "new_mode" else "working"
            assert await engine.set_manual_override(target, source="api:new")

    if case in ("same_mode", "new_mode", "source_change"):
        engine._persist_override_state.side_effect = replace_during_save
    await engine.report_activity("working", source="process", factors=[{"key": "device", "value": "desktop"}])

    async with ml_db() as session:
        rows = list(await session.scalars(select(ActivityEvent).order_by(ActivityEvent.id)))
    if case == "held":
        assert engine.current_mode == "relax"
        assert [(r.mode, r.duration_seconds) for r in rows] == [("relax", None)]
        callback.assert_not_awaited()
        return
    relax, latest = rows
    assert relax.mode == "relax" and latest.duration_seconds is None
    assert latest.mode == engine.current_mode
    if case == "new_mode":
        assert (relax.duration_seconds, latest.previous_mode, latest.mode) == (32, "working", "gaming")
        callback.assert_awaited_once_with("gaming")
        return
    assert (relax.duration_seconds, latest.previous_mode, latest.mode) == (30, "relax", "working")
    assert latest.timestamp == (NOW + timedelta(seconds=30)).astimezone(timezone.utc).replace(tzinfo=None)
    assert latest.audio_class == (None if case in ("same_mode", "source_change") else "music")
    assert callback.await_args_list == ([call("working")] if case == "normal" else [])
