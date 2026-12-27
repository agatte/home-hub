"""A Gaming handoff must not strand a League owner on exit."""

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from backend.services.automation_engine import AutomationEngine
from backend.services.lol_champion_service import LoLChampionService


@pytest.fixture
async def playing(mock_hue, mock_hue_v2, mock_ws, monkeypatch):
    engine = AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)
    engine._now = lambda: datetime(2026, 12, 18, 17, tzinfo=timezone.utc)
    engine._get_time_period = lambda now=None: "day"
    engine._current_mode = "gaming"
    engine._current_game = "league"
    engine._effect_manager._tracker_known = True
    league = LoLChampionService(mock_hue, engine, mock_ws)
    engine.register_external_light_owner(league)
    engine.register_on_mode_change(league.on_mode_change)
    callback = AsyncMock()
    engine.register_on_mode_change(callback)
    monkeypatch.setattr(league, "_resolve_color", AsyncMock(return_value=((0, 0, 255), True)))
    monkeypatch.setattr(engine, "_broadcast_mode", AsyncMock())
    await league.apply("Blue")
    assert league.active_lights() == {"2", "5"}
    writes = AsyncMock(wraps=mock_hue.set_light)
    monkeypatch.setattr(mock_hue, "set_light", writes)

    return engine, league, callback, writes


@pytest.mark.asyncio
@pytest.mark.parametrize("replacement", ["working", "same", "watching", "gaming", None])
async def test_league_exit_survives_override_replacement(
    playing, monkeypatch, replacement,
):
    engine, league, callback, writes = playing
    # Keep the real persistence lock. The second owner wins before either
    # writer can deliver callbacks. Same-mode replacement has no callback.
    entered, release = asyncio.Event(), asyncio.Event()

    async def save(*args, **kwargs):
        entered.set()
        await release.wait()

    monkeypatch.setattr("backend.api.routes.routines.save_setting", save)
    target = "working" if replacement in (None, "same") else replacement
    async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
        tasks.create_task(engine.set_manual_override("working", source="api:a"))
        await entered.wait()
        if replacement:
            source = "api:a" if replacement == "same" else "api:b"
            tasks.create_task(engine.set_manual_override(target, source=source))
            await asyncio.sleep(0)
        release.set()

    assert engine.current_mode == target
    assert league.current_champion is None
    assert not league.active_lights() and not league.owned_light_targets()
    if target == "working":
        assert {"2", "5"} <= {args[0] for args, _ in writes.await_args_list}
    if replacement in ("same", "working"):
        callback.assert_not_awaited()
    else:
        callback.assert_awaited_once_with(target)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["report", "clear", "override"])
@pytest.mark.parametrize("manual", [{"on": False}, {"on": True, "bri": 15}])
async def test_league_exit_preserves_manual_glass(playing, monkeypatch, path, manual):
    engine, league, callback, writes = playing
    monkeypatch.setattr(engine, "_persist_override_state", AsyncMock())
    engine.mark_light_manual("5", manual)
    if path == "override":
        await engine.set_manual_override("working", source="behavioral_predictor")
    else:
        if path == "clear":
            await engine.set_manual_override("gaming", source="behavioral_predictor")
        await engine.report_activity("working", source="process")
        if path == "clear":
            assert engine.current_mode == "gaming"
            assert league.active_lights() == {"2"}
            await engine.clear_override(source="timeout_4h")
    assert engine.current_mode == "working"
    assert league.current_champion is None and not league.active_lights()
    assert "5" in engine.manual_light_overrides
    assert not any(args[0] == "5" for args, _ in writes.await_args_list)
    callback.assert_awaited_once_with("working")
