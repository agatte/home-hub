"""General lighting boundaries with a synthetic local clock and no hardware."""
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, Mock

import pytest

from backend.services import automation_engine as automation


MORNING = datetime(2026, 5, 18, 6, tzinfo=automation.TZ)


@pytest.fixture
def engine(monkeypatch):
    clock = Mock()
    monkeypatch.setattr(automation, "datetime", clock)
    hub = automation.AutomationEngine(hue=None, hue_v2=None, ws_manager=None)
    hub._apply_legacy_time_based_state = AsyncMock()
    hub._apply_state = AsyncMock()
    hub._compose_general_state = Mock(side_effect=lambda state, period, **kw: state)
    hub._compose_period_handoff = lambda state, *args: state
    hub._weather_adjust = lambda state: state
    return hub


async def _at(hub, when):
    hub._apply_legacy_time_based_state.reset_mock()
    hub._apply_state.reset_mock()
    automation.datetime.now.return_value = when
    await hub._apply_time_based_under_owner()


@pytest.mark.parametrize("duration", [10, 30, 60, 73, 90, 120, 240])
async def test_ramp_hands_off_on_the_exact_minute(engine, duration):
    engine.schedule_config.weekday.ramp_duration_minutes = duration
    end = MORNING + timedelta(minutes=duration)
    await _at(engine, end - timedelta(seconds=1))
    engine._apply_state.assert_not_awaited()
    target = engine._apply_legacy_time_based_state.await_args.args[0]
    assert target["bri"] == int(80 + 174 * ((duration - 1) / duration))
    assert "ct" in target
    await _at(engine, end)
    engine._apply_legacy_time_based_state.assert_not_awaited()
    engine._apply_state.assert_awaited_once()
    assert engine._compose_general_state.call_args.args[1] == "day"


@pytest.mark.parametrize(("duration", "elapsed"), [(30, 59), (90, 89)])
async def test_sleep_hold_survives_fractional_hour_ramps_and_releases_on_attendance(engine, duration, elapsed):
    engine.schedule_config.weekday.ramp_duration_minutes = duration
    engine._last_bed_reclined_during_watching_at = MORNING - timedelta(hours=1)
    now = MORNING + timedelta(minutes=elapsed)
    await _at(engine, now)
    engine._apply_state.assert_not_awaited()
    assert engine._apply_legacy_time_based_state.await_args.args[0]["bri"] == 40
    engine.is_recently_at_desk = lambda: True
    await _at(engine, now)
    if elapsed >= duration:
        engine._apply_state.assert_awaited_once()
    else:
        assert engine._apply_legacy_time_based_state.await_args.args[0]["bri"] > 80


async def test_sunset_blend_never_returns_to_a_late_morning_ramp(engine):
    day = engine.schedule_config.weekday
    day.ramp_start_hour = 15
    day.ramp_duration_minutes = 240
    sunset = MORNING.replace(hour=16, minute=8)
    engine._weather_service = Mock()
    engine._weather_service.get_cached.return_value = {"sunset": sunset.timestamp()}
    for elapsed in (10, automation.GENERAL_SUNSET_RAMP_MINUTES, 65):
        await _at(engine, sunset + timedelta(minutes=elapsed))
        engine._apply_legacy_time_based_state.assert_not_awaited()
        engine._apply_state.assert_awaited_once()
        assert engine._compose_general_state.call_args.args[1] == "evening"
