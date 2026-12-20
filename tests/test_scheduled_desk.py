"""Scheduled Game Day and real lighting boundaries, with no devices or audio."""
import time
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.api.routes.automation import receive_screen_color
from backend.api.schemas.automation import ScreenColorReport
from backend.services.automation_constants import SCREEN_SYNC_FRESH_SECONDS
from backend.services.celebration_orchestrator import CelebrationOrchestrator
from backend.services.gameday_service import GameDayService, GameDayState, PlayEvent
from backend.services.presence_fusion import PresenceFusion
from tests.conftest import MockWebSocketManager
from tests.test_bedroom_gradient import Room
from tests.test_desk_frame import frame
from tests.test_desk_lighting import capture, observe


@pytest.fixture
async def game():
    room = Room(hour=14)
    room.now = room.now.replace(day=20)
    engine = room.engine
    presence = engine._presence_fusion = PresenceFusion(clock=engine._overrides._clock)
    boundary = engine.lighting_transition_boundary
    boundary.authority.bind_source_gate(presence.physical_source_acceptance_gate)
    observe(room)
    ws = MockWebSocketManager()
    schedule = room.schedule = GameDayService(engine, ws)
    schedule._current_game_id = "synthetic"
    schedule._current_state = GameDayState(
        "in-progress", "Example", room.now, 7, 0, 1, "13:45", "colts", None,
    )
    celebration = room.celebration = CelebrationOrchestrator(
        room.hue, SimpleNamespace(speak=AsyncMock()), ws, schedule,
        automation_engine=engine, transition_boundary=boundary,
    )
    seq = celebration.SEQUENCES["touchdown"]
    celebration.SEQUENCES = {**celebration.SEQUENCES, "touchdown": replace(
        seq, light_steps=[replace(step, delay_ms=0) for step in seq.light_steps],
    )}
    room.touchdown = PlayEvent(
        room.now, "touchdown", "Test", "Player", None, 5, "colts",
        game_id="synthetic", event_id="play",
    )
    state = SimpleNamespace(automation=engine, presence=presence, screen_sync=MagicMock())
    room.request = SimpleNamespace(app=SimpleNamespace(state=state))
    try:
        yield room
    finally:
        await celebration.close()
        await engine.close()


async def activity(room, mode, *, device="desktop", title=None):
    factors = [{"key": "device", "value": device}]
    if title:
        factors.append({"key": "game", "value": title})
    return await room.engine.report_activity(mode, "process", factors=factors)


def levels(room):
    return tuple(room.hue._lights[lid]["bri"] for lid in "25") + (room.adapter.reading["bri"],)


@pytest.mark.parametrize("mode,title", [
    ("gaming", None), ("watching", None), ("gaming", "rust"), ("gaming", "league_of_legends"),
])
@pytest.mark.parametrize("schedule_first", [True, False])
async def test_schedule_keeps_room_and_only_borrows_desk(game, mode, title, schedule_first):
    engine = game.engine
    if schedule_first:
        await game.schedule._maybe_flip_pregame_ambient()
        assert levels(game) == (180, 90, 16)
    await activity(game, mode, title=title)
    expected = {lid: engine._last_applied_per_light[lid] for lid in "25"}
    if not schedule_first:
        await game.schedule._maybe_flip_pregame_ambient()
    assert engine.current_mode == "pregameday"
    assert engine.scheduled_desk_mode() == mode
    assert levels(game)[2] == 30
    assert {lid: engine._last_applied_per_light[lid] for lid in "25"} == expected
    await game.schedule._maybe_flip_gameday()
    assert engine.current_mode == "gameday"
    assert engine.override_source == "gameday:auto"
    assert {lid: engine._last_applied_per_light[lid] for lid in "25"} == expected
    if not title:
        assert levels(game)[:2] == ((210, 56) if mode == "gaming" else (160, 70))
    assert [game.hue._lights[lid]["bri"] for lid in "1346"] == [150, 140, 140, 150]
    game.hue.set_light = AsyncMock(wraps=game.hue.set_light)
    laptop = ScreenColorReport(source="laptop", r=1, g=2, b=3)
    assert not (await receive_screen_color(laptop, game.request))["applied"]
    result = await receive_screen_color(frame(mode), game.request)
    assert result["applied"] and result["gradient_applied"]
    color = game.adapter.calls[-1][1]
    assert "on" not in color and "gradient" in color
    # First frame ramps from the quiet baseline to the active daytime floor.
    assert color["bri"] == (107 if mode == "gaming" else 89)
    game.hue.set_light.assert_not_awaited()
    # Frame loss is independent of media/Desk loss. Settle without replaying power.
    role = engine._bedroom_gradient
    role._desk = replace(role._desk, frame_at=time.monotonic() - SCREEN_SYNC_FRESH_SECONDS)
    await role._settle_desk()
    assert levels(game)[2] == 30 and "on" not in game.adapter.calls[-1][1]


@pytest.mark.parametrize("change", ["working", "idle", "bed", "conflict", "stale", "semantic"])
async def test_release_and_fresh_return_only_move_the_three_desk_lights(game, change):
    engine = game.engine
    await game.schedule._maybe_flip_gameday()
    await activity(game, "gaming")
    old = capture(game, mode="gaming")
    game.hue.set_light = AsyncMock(wraps=game.hue.set_light)
    if change in {"working", "idle"}:
        await activity(game, change)
    elif change in {"bed", "conflict"}:
        source = "latitude" if change == "conflict" else "desktop"
        observe(game, "bed", source)
        await engine.notify_presence_observation(engine._presence_fusion.get_source_reading(source))
    else:
        assert engine._desk_authority_next_deadline is not None
        game.now += timedelta(seconds=9 if change == "stale" else 301)
        if change == "semantic":
            observe(game)
        await engine._reconcile_desk_activity_from_physical_source()
    # Confirmed Bed loses the Desk ceiling on the glass lamp.
    assert not await old() and levels(game) == (200, 200 if change == "conflict" else 90, 18)
    assert not (await receive_screen_color(frame("gaming"), game.request))["applied"]
    game.now += timedelta(seconds=9)
    observe(game)
    await activity(game, "watching")
    assert levels(game) == (160, 70, 30)
    assert {call.args[0] for call in game.hue.set_light.await_args_list} == {"2", "5"}


@pytest.mark.parametrize("change", ["stay", "watching", "bed", "working", "expired", "relink"])
async def test_touchdown_then_recheck_live_desk_without_replaying_snapshot(game, change):
    await activity(game, "gaming")
    await game.schedule._maybe_flip_gameday()
    engine = game.engine
    queued = capture(game, mode="gaming")
    writes = []
    initial = len(game.adapter.calls)
    send = game.hue.set_light

    async def step(lid, state):
        writes.append(lid)
        if len(writes) == 1:
            assert engine.scheduled_desk_mode() is None
            assert not (await receive_screen_color(frame("gaming"), game.request))["applied"]
            if change in {"watching", "working"}:
                await activity(game, change)
            if change in {"bed", "relink"}:
                observe(game, "bed")
                await engine.notify_presence_observation(
                    engine._presence_fusion.get_source_reading("desktop"),
                )
            if change == "expired":
                game.now += timedelta(seconds=9)
            if change == "relink":
                engine.bind_bedroom_gradient(None, None)
                engine.bind_bedroom_gradient(game.binding, game.adapter)
            assert len(game.adapter.calls) == initial
        return await send(lid, state)

    game.hue.set_light = step
    await game.celebration.on_play_event(game.touchdown)
    assert engine.current_mode == "gameday"
    assert not await queued()
    assert len(writes) == 48 and writes.count("2") == writes.count("5") == 8
    if change == "relink":
        assert levels(game)[:2] == (200, 90) and len(game.adapter.calls) == initial
    elif change == "stay":
        assert levels(game) == (210, 56, 30) and len(game.adapter.calls) == initial
    elif change == "watching":
        assert levels(game) == (160, 70, 30) and "ct" in game.adapter.calls[-1][1]
    else:
        assert levels(game) == (200, 90, 18)


@pytest.mark.parametrize("lamp,power", [("2", False), ("5", True)])
async def test_manual_power_survives_entry_media_change_touchdown_and_exit(game, lamp, power):
    await activity(game, "gaming")
    custom = {"on": power, "bri": 44}
    game.hue._lights[lamp].update(custom)
    game.engine.mark_light_manual(lamp, custom)
    assert (await game.send({"on": False})).status == "acknowledged"
    game.hue.set_light = AsyncMock(wraps=game.hue.set_light)
    await game.schedule._maybe_flip_pregame_ambient()
    await game.schedule._maybe_flip_gameday()
    await activity(game, "watching")
    await game.celebration.on_play_event(game.touchdown)
    await activity(game, "idle")
    assert all(call.args[0] != lamp for call in game.hue.set_light.await_args_list)
    assert game.hue._lights[lamp]["on"] is power and game.hue._lights[lamp]["bri"] == 44
    assert game.manual() and not game.adapter.reading["on"]


@pytest.mark.parametrize("block", ["manual", "synthetic", "projector", "dnd", "away", "sleep"])
async def test_desk_cannot_pierce_protections(game, block):
    engine = game.engine
    if block == "manual":
        await engine.set_manual_override("gameday", "api:test")
    elif block == "synthetic":
        await engine.set_manual_override("pregameday", "gameday:auto:synthetic:pregame")
    else:
        await game.schedule._maybe_flip_gameday()
    before = levels(game)
    if block == "dnd":
        engine.is_dnd_active = lambda: True
    if block == "away":
        engine._away_hold = True
    if block == "sleep":
        await engine.set_manual_override("sleeping", "api:test")
        before = levels(game)
    await activity(game, "watching", device="latitude" if block == "projector" else "desktop")
    assert engine.scheduled_desk_mode() is None
    assert not (await receive_screen_color(frame(), game.request))["applied"]
    assert levels(game) == before


@pytest.mark.parametrize("change", ["leave", "refresh", "reject"])
async def test_partial_desk_activation_rechecks_on_next_camera_publication(game, change):
    engine = game.engine
    await game.schedule._maybe_flip_gameday()

    async def interrupt():
        if change != "reject":
            observe(game, "bed" if change == "leave" else "desk")

    game.adapter.before_send = interrupt
    game.adapter.accept = change != "reject"
    await activity(game, "gaming")
    assert levels(game) == (210, 56, 18)
    assert not (await receive_screen_color(frame("gaming"), game.request))["applied"]
    game.adapter.accept = True
    game.adapter.before_send = None
    await engine.notify_presence_observation(engine._presence_fusion.get_source_reading("desktop"))
    if change == "leave":
        assert levels(game) == (200, 90, 18)
    else:
        assert levels(game) == (210, 56, 30)
        assert (await receive_screen_color(frame("gaming"), game.request))["applied"]
