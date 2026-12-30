"""Sleep and explicit Auto must supply one genuine Idle entry for #117."""

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, call

import pytest

from backend.services.automation_engine import AutomationEngine, TZ


@pytest.fixture
def engine(mock_hue, mock_hue_v2, mock_ws):
    engine = AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)
    engine._persist_override_state = AsyncMock()
    engine._apply_mode = AsyncMock()
    engine._event_logger = SimpleNamespace(log_mode_change=AsyncMock())
    return engine


async def sleep(engine, manual=True):
    if manual:
        await engine.set_manual_override("sleeping", source="api:test")
    else:
        await engine.report_activity("sleeping", source="process")
    assert engine.current_mode == "sleeping"
    engine._event_logger.log_mode_change.reset_mock()


def auto(engine):
    return engine.clear_override(source="api:test", user_requested_auto=True)


WAKE = call(mode="idle", previous_mode="sleeping", source="user_auto", enrich=False, occurred_at=ANY)


@pytest.mark.parametrize("manual", [True, False])
async def test_explicit_auto_records_one_idle_entry_then_normal_exit(engine, manual):
    await sleep(engine, manual)
    await auto(engine)
    await auto(engine)
    assert engine.current_mode == "idle"
    assert engine._event_logger.log_mode_change.await_args_list == [WAKE]
    await engine.report_activity("working", source="process")
    assert engine._event_logger.log_mode_change.await_args_list == [
        WAKE, call(mode="working", previous_mode="idle", source="process"),
    ]


async def test_auto_does_not_log_hidden_working_as_previous_mode(engine):
    engine._current_mode = "working"
    await sleep(engine)
    engine._external_off_detected = True
    await engine.clear_override(source="alexa:AutoIntent", user_requested_auto=True)
    assert engine.current_mode == "idle"
    assert engine._event_logger.log_mode_change.await_args_list == [WAKE]


@pytest.mark.parametrize("hold", ["_away_hold", "_host_return_hold"])
async def test_held_auto_does_not_invent_idle_entry(engine, hold):
    await sleep(engine)
    setattr(engine, hold, True)
    await auto(engine)
    engine._event_logger.log_mode_change.assert_not_awaited()


@pytest.mark.parametrize("step", ["_persist_override_state", "_apply_mode", "_broadcast_mode",
                                  "_fire_mode_change_callbacks"])
async def test_auto_revoked_during_await_does_not_append_stale_history(engine, step):
    await sleep(engine)

    async def revoke(*args, **kwargs):
        engine._away_hold = True

    setattr(engine, step, AsyncMock(side_effect=revoke))
    await auto(engine)
    assert engine._away_hold
    engine._event_logger.log_mode_change.assert_not_awaited()


async def test_revocation_back_to_same_idle_is_not_current(engine):
    await sleep(engine)

    async def revoke(*args, **kwargs):
        engine._away_hold = True
        engine._away_hold = False

    engine._fire_mode_change_callbacks = AsyncMock(side_effect=revoke)
    await auto(engine)
    assert engine.current_mode == "idle"
    engine._event_logger.log_mode_change.assert_not_awaited()


async def test_silent_internal_clear_is_not_user_auto(engine):
    await sleep(engine)
    await engine.clear_override(source="internal")
    engine._event_logger.log_mode_change.assert_not_awaited()


async def test_direct_interactive_wake_does_not_insert_idle(engine):
    await sleep(engine, manual=False)
    engine._last_activity_change -= timedelta(seconds=30)
    result = await engine.report_activity(
        "working", source="process", detected_at=datetime.now(tz=TZ).isoformat(),
        factors=[
            {"key": "device", "value": "desktop"},
            {"key": "idle", "value": 0.0},
            {"key": "input_idle_valid", "value": True},
            {"key": "trusted_input_idle", "value": 0.0},
            {"key": "trusted_input_valid", "value": True},
        ],
    )
    assert result["semantic_disposition"] == "accepted"
    assert engine.current_mode == "working"
    engine._event_logger.log_mode_change.assert_awaited_once_with(
        mode="working", previous_mode="sleeping", source="process",
    )
