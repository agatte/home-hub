"""Nov 29 regression: schedules never acquire lifecycle/presence authority."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, PropertyMock, patch

import pytest

from backend.api.routes.gameday import TestPregameRequest as PregameRequest, test_pregame as route_test_pregame
from backend.services.automation_engine import AutomationEngine
from backend.services.gameday_service import (
    GAMEDAY_AUTO_SOURCE,
    GAMEDAY_SYNTHETIC_PREGAME_SOURCE,
    PREGAMEDAY_AUTO_SOURCE,
    GameDayService,
)


@pytest.fixture
def engine(mock_hue, mock_hue_v2, mock_ws):
    engine = AutomationEngine(
        hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
    )
    engine._current_mode = "working"
    engine._enabled = True
    engine._apply_mode = AsyncMock()
    engine._persist_override_state = AsyncMock()
    engine._broadcast_mode = AsyncMock()
    engine._dispatch_mode_change_if_current = AsyncMock()
    engine._refresh_camera_owner_if_current = AsyncMock()
    engine.signal_presence = AsyncMock()
    engine._manual_light_overrides["2"] = datetime.now(timezone.utc)
    return engine


def _owner(engine, mode, source):
    engine._manual_override = True
    engine._override_mode = mode
    engine._override_source = source


def _snapshot(engine):
    return (
        engine.current_mode, engine.override_source, engine.manual_override,
        engine._override_time, engine._mode_transition_revision,
        engine._external_off_detected, engine._home_awake_confirmed,
        dict(engine._manual_light_overrides),
    )


def _assert_no_effect(engine, previous):
    assert _snapshot(engine) == previous
    for operation in (
        engine.signal_presence, engine._persist_override_state,
        engine._broadcast_mode, engine._apply_mode,
        engine._dispatch_mode_change_if_current,
        engine._refresh_camera_owner_if_current,
    ):
        operation.assert_not_awaited()


@pytest.mark.parametrize("mode,source", [
    ("pregameday", PREGAMEDAY_AUTO_SOURCE),
    ("gameday", GAMEDAY_AUTO_SOURCE),
    ("pregameday", GAMEDAY_SYNTHETIC_PREGAME_SOURCE),
])
@pytest.mark.parametrize("case", [
    "manual_sleeping", "detected_sleeping", "away_hold", "raw_away",
    "winding_down", "unknown", "external_off", "host_return", "disabled",
    "manual_working", "manual_alexa", "user_clear", "dnd",
])
async def test_schedule_blocked_before_any_mutation(engine, mode, source, case):
    if case == "manual_sleeping":
        _owner(engine, "sleeping", "alexa:SetModeIntent")
        engine._external_off_detected = True
    elif case == "detected_sleeping":
        engine._current_mode = "sleeping"
    elif case == "away_hold":
        engine._away_hold = True
    elif case == "raw_away":
        engine._current_mode = "away"
    elif case == "winding_down":
        engine._current_mode = "winding_down"
    elif case == "unknown":
        engine._current_mode = "unrecognized"
    elif case == "external_off":
        engine._external_off_detected = True
    elif case == "host_return":
        engine._host_return_hold = True
    elif case == "disabled":
        engine._enabled = False
    elif case == "manual_working":
        _owner(engine, "working", "api:test")
    elif case == "manual_alexa":
        _owner(engine, "watching", "alexa:SetModeIntent")
    elif case == "user_clear":
        engine._user_cleared_override_at = datetime.now(timezone.utc)
    elif case == "dnd":
        engine.is_dnd_active = lambda: True
    previous = _snapshot(engine)
    await engine.set_manual_override(mode, source=source)
    _assert_no_effect(engine, previous)


async def test_unknown_house_state_fails_closed(engine):
    previous = _snapshot(engine)
    with patch.object(type(engine), "house_state", new_callable=PropertyMock,
                      side_effect=RuntimeError("authority unavailable")):
        await engine.set_manual_override("gameday", source=GAMEDAY_AUTO_SOURCE)
    _assert_no_effect(engine, previous)


@pytest.mark.parametrize("mode,source", [
    ("sleeping", GAMEDAY_AUTO_SOURCE),
    ("gameday", PREGAMEDAY_AUTO_SOURCE),
])
async def test_schedule_source_target_mismatch_fails_closed(engine, mode, source):
    previous = _snapshot(engine)
    await engine.set_manual_override(mode, source=source)
    _assert_no_effect(engine, previous)


async def test_real_scheduler_retry_preserves_manual_sleeping(engine, mock_ws):
    _owner(engine, "sleeping", "alexa:SetModeIntent")
    engine._external_off_detected = True
    previous = _snapshot(engine)
    service = GameDayService(automation_engine=engine, ws_manager=mock_ws)
    for _ in range(3):
        await service._maybe_flip_pregame_ambient()
        await service._maybe_flip_gameday()
    await service._maybe_clear_postgame()
    _assert_no_effect(engine, previous)


async def test_awake_auto_pregame_to_game_day_and_clear_preserve_lights(engine, mock_ws):
    manual_lights = dict(engine._manual_light_overrides)
    service = GameDayService(automation_engine=engine, ws_manager=mock_ws)
    await service._maybe_flip_pregame_ambient()
    assert engine.current_mode == "pregameday"
    assert engine.override_source == PREGAMEDAY_AUTO_SOURCE
    await service._maybe_flip_gameday()
    assert engine.current_mode == "gameday"
    assert engine.override_source == GAMEDAY_AUTO_SOURCE
    await service._maybe_clear_postgame()
    assert engine.current_mode == "working"
    assert not engine.manual_override
    assert engine._manual_light_overrides == manual_lights
    engine.signal_presence.assert_not_awaited()
    assert engine._apply_mode.await_count == 3


async def test_explicit_manual_game_day_still_allowed(engine):
    _owner(engine, "sleeping", "alexa:SetModeIntent")
    await engine.set_manual_override("gameday", source="api:test", user_requested_mode=True)
    assert engine.current_mode == "gameday"
    assert engine.override_source == "api:test"
    assert engine.override_user_owned
    engine._apply_mode.assert_awaited_once()


@pytest.mark.parametrize("source", [GAMEDAY_AUTO_SOURCE, PREGAMEDAY_AUTO_SOURCE])
async def test_delayed_game_day_clear_cannot_clear_sleeping(engine, source):
    _owner(engine, "sleeping", "alexa:SetModeIntent")
    previous = _snapshot(engine)
    await engine.clear_override(source=source)
    _assert_no_effect(engine, previous)



async def test_synthetic_pregame_refusal_does_not_schedule_clear(engine, mock_ws):
    _owner(engine, "sleeping", "alexa:SetModeIntent")
    previous = _snapshot(engine)
    service = GameDayService(automation_engine=engine, ws_manager=mock_ws)
    result = await service.trigger_synthetic_pregame("Test", "standard", 0)
    assert result["status"] == "blocked"
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    _assert_no_effect(engine, previous)


async def test_synthetic_pregame_cannot_replace_real_pregame(engine, mock_ws):
    _owner(engine, "pregameday", PREGAMEDAY_AUTO_SOURCE)
    previous = _snapshot(engine)
    service = GameDayService(automation_engine=engine, ws_manager=mock_ws)
    result = await service.trigger_synthetic_pregame("Test", "standard", 0)
    assert result["status"] == "blocked"
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    _assert_no_effect(engine, previous)


async def test_synthetic_owner_cannot_clear_real_pregame(engine):
    _owner(engine, "pregameday", PREGAMEDAY_AUTO_SOURCE)
    previous = _snapshot(engine)
    await engine.clear_override(source=GAMEDAY_SYNTHETIC_PREGAME_SOURCE)
    _assert_no_effect(engine, previous)


async def test_route_returns_blocked_without_dispatching_audio():
    service = SimpleNamespace(
        trigger_synthetic_pregame=AsyncMock(
            return_value={"status": "blocked", "reason": "pregame authority not admitted"},
        ),
    )
    music = SimpleNamespace(dispatch_pregame_audio=AsyncMock())
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        gameday=service, music_mapper=music,
    )))
    result = await route_test_pregame(
        PregameRequest(opponent="Test", stakes_tier="standard"), request,
    )
    assert result["status"] == "blocked"
    assert "audio" not in result
    music.dispatch_pregame_audio.assert_not_called()


async def test_manual_sleeping_wins_during_scheduled_override_persistence(engine):
    async def supersede():
        _owner(engine, "sleeping", "alexa:SetModeIntent")
    engine._persist_override_state.side_effect = supersede
    admitted = await engine.set_manual_override("gameday", source=GAMEDAY_AUTO_SOURCE)
    assert admitted is False
    assert engine.current_mode == "sleeping"
    assert engine.override_source == "alexa:SetModeIntent"
    engine._apply_mode.assert_not_awaited()


@pytest.mark.parametrize("raw", ["sleeping", "away", "winding_down", "unknown"])
@pytest.mark.parametrize("source,mode", [
    (PREGAMEDAY_AUTO_SOURCE, "pregameday"),
    (GAMEDAY_AUTO_SOURCE, "gameday"),
])
async def test_autonomous_override_cannot_mask_protected_raw_mode(engine, raw, source, mode):
    engine._current_mode = raw
    _owner(engine, "relax", "physical_context_relax")
    previous = _snapshot(engine)
    assert not await engine.set_manual_override(mode, source=source)
    _assert_no_effect(engine, previous)


async def test_postgame_clears_pregame_only_owner_after_dnd(engine, mock_ws):
    _owner(engine, "pregameday", PREGAMEDAY_AUTO_SOURCE)
    engine.is_dnd_active = lambda: True
    service = GameDayService(automation_engine=engine, ws_manager=mock_ws)
    previous = _snapshot(engine)
    assert not await service._maybe_clear_postgame()
    _assert_no_effect(engine, previous)
    engine.is_dnd_active = lambda: False
    assert await service._maybe_clear_postgame()
    assert not engine.manual_override
    assert engine.current_mode == "working"
    assert engine._manual_light_overrides == previous[-1]


async def test_postgame_retry_stops_when_new_game_owns_schedule(engine, mock_ws):
    service = GameDayService(automation_engine=engine, ws_manager=mock_ws)
    service._current_game_id = "old"
    _owner(engine, "pregameday", PREGAMEDAY_AUTO_SOURCE)
    service._maybe_clear_postgame = AsyncMock(return_value=False)
    async def advance(_seconds):
        if service._maybe_clear_postgame.await_count:
            service._current_game_id = "new"
    with patch("backend.services.gameday_service.asyncio.sleep", side_effect=advance):
        service._schedule_post_game_clear()
        await service._post_game_clear_task
    service._maybe_clear_postgame.assert_awaited_once()


async def test_delayed_postgame_retries_after_dnd(engine, mock_ws):
    service = GameDayService(automation_engine=engine, ws_manager=mock_ws)
    service._current_game_id = "game"
    _owner(engine, "pregameday", PREGAMEDAY_AUTO_SOURCE)
    engine.is_dnd_active = lambda: True
    waits = []
    async def advance(seconds):
        waits.append(seconds)
        if len(waits) == 2:
            engine.is_dnd_active = lambda: False
    with patch("backend.services.gameday_service.asyncio.sleep", side_effect=advance):
        service._schedule_post_game_clear()
        await service._post_game_clear_task
    assert len(waits) == 2
    assert not engine.manual_override
    assert engine.current_mode == "working"


@pytest.mark.parametrize("mode,source,age_hours,restored", [
    ("pregameday", GAMEDAY_SYNTHETIC_PREGAME_SOURCE, 0, False),
    ("gameday", PREGAMEDAY_AUTO_SOURCE, 0, False),
    ("pregameday", PREGAMEDAY_AUTO_SOURCE, 48, False),
    ("pregameday", PREGAMEDAY_AUTO_SOURCE, 0, True),
    ("sleeping", "alexa:SetModeIntent", 48, True),
])
async def test_restore_schedule_owner_is_not_user_intent(engine, mode, source, age_hours, restored):
    from datetime import timedelta
    stamp = datetime.now(timezone.utc) - timedelta(hours=age_hours)
    saved = {
        "manual_override": True,
        "override_mode": mode,
        "override_source": source,
        "override_time_utc": stamp.isoformat(),
    }
    with patch("backend.api.routes.routines.load_setting", AsyncMock(return_value=saved)):
        await engine.load_override_state()
    assert engine.manual_override is restored
    assert engine.override_source == (source if restored else None)
    engine._apply_mode.assert_not_awaited()
    engine.signal_presence.assert_not_awaited()


async def test_schedule_real_mocked_light_apply_preserves_manual_stamp(mock_hue, mock_hue_v2, mock_ws):
    engine = AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)
    engine._current_mode = "working"
    engine._get_time_period = lambda now=None: "day"
    engine._persist_override_state = AsyncMock()
    engine._manual_light_overrides["2"] = datetime.now(timezone.utc)
    before = dict(mock_hue._lights["2"])
    assert await engine.set_manual_override("pregameday", source=PREGAMEDAY_AUTO_SOURCE)
    assert mock_hue._lights["2"] == before
    assert await engine.set_manual_override("gameday", source=GAMEDAY_AUTO_SOURCE)
    assert mock_hue._lights["2"] == before
    await engine.clear_override(source=GAMEDAY_AUTO_SOURCE)
    assert mock_hue._lights["2"] == before
