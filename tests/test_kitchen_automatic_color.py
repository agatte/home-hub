"""Check the actual v1 kitchen payloads with synthetic lamps and no network."""
import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.services import automation_engine as automation
from backend.services.living_room_atmosphere import ATMOSPHERES, AtmospherePlan
from tests.test_ws_manual_light_guard import soft_latched_bridge as soft_latched_bridge


@pytest.fixture
def room(monkeypatch, soft_latched_bridge):
    engine, _, inventory, calls = soft_latched_bridge
    engine._external_off_detected = False
    engine._current_mode = "relax"
    for lid in ("3", "4"):
        inventory[lid]["state"].update(on=True, bri=12, hue=20000, sat=100)
    clock = SimpleNamespace(hour=19)
    monkeypatch.setattr(automation, "datetime", SimpleNamespace(
        now=lambda tz: datetime(2026, 12, 18, clock.hour, 30, tzinfo=tz),
    ))
    return engine, clock, calls


def _kitchen(calls, bri, transition, ct=400):
    pair = [command for lid, command in calls if str(lid) in ("3", "4")]
    assert len(pair) == 2
    assert pair[0] == pair[1] == {
        "on": True, "bri": bri, "sat": 0, "ct": ct, "transitiontime": transition,
    }
    assert all(list(cmd).index("sat") < list(cmd).index("ct") for cmd in pair)


@pytest.mark.parametrize("hour,relax,rust", [(12, 30, 35), (19, 15, 40), (21, 8, 38), (23, 5, 28)])
@pytest.mark.parametrize("mode", ["relax", "gaming"])
async def test_automatic_kitchen_preserves_levels(room, hour, relax, rust, mode):
    engine, clock, calls = room
    clock.hour = hour
    engine._current_mode = mode
    if mode == "gaming":
        engine._current_game = "rust"
    await engine._apply_mode(mode, force_resend=True)
    if mode == "gaming":
        _kitchen(calls, rust, 20)
    else:
        _kitchen(calls, relax, 50)


@pytest.mark.parametrize("source", ["ambient_relax", "physical_context_relax", "late_night_rescue"])
async def test_automatic_relax_uses_warm_pair_even_after_weather(room, source):
    engine, _, calls = room
    engine._manual_override = True
    engine._override_mode = "relax"
    engine._override_source = source
    engine._weather_service = SimpleNamespace(get_cached=lambda: {"description": "thunderstorm"})
    await engine._apply_mode("relax", force_resend=True)
    _kitchen(calls, 10, 50)


async def test_curated_relax_keeps_curator_levels(room):
    engine, _, calls = room
    palette = ATMOSPHERES["moss_ember"].palettes["evening"]
    engine._living_room_atmosphere_curator = AsyncMock()
    engine._plan_living_room_atmosphere = AsyncMock(return_value=AtmospherePlan(
        "moss_ember", "evening", palette, True, False, "keep", (),
    ))
    await engine._apply_mode("relax", force_resend=True)
    _kitchen(calls, 30, automation.ATMOSPHERE_TRANSITION_TIME)
    assert palette["3"]["hue"] == 20000


async def test_automatic_relax_drift_keeps_warm_pair(room, monkeypatch):
    engine, _, calls = room
    engine._scene_drift_enabled = True
    engine._last_activity_change = engine._last_drift_time = None
    monkeypatch.setattr(automation.random, "randint", lambda lo, hi: 1)
    await engine._maybe_drift()
    _kitchen(calls, 16, 100)


@pytest.mark.parametrize("mode", ["relax", "gaming"])
async def test_explicit_mode_keeps_authored_colors(room, mode):
    engine, _, calls = room
    engine._manual_override = True
    engine._override_mode = engine._current_mode = mode
    engine._override_source = "api:fixture"
    if mode == "gaming":
        engine._current_game = "rust"
    await engine._apply_mode(mode, force_resend=True)
    assert [(cmd["hue"], cmd["sat"]) for lid, cmd in calls if lid in (3, 4)] == [(20000, 100)] * 2


async def test_manual_color_survives_automatic_relax(room):
    engine, _, calls = room
    engine.mark_light_manual("3", {"on": True, "bri": 12, "hue": 20000, "sat": 100})
    await engine._apply_mode("relax", force_resend=True)
    assert [(lid, cmd.get("ct")) for lid, cmd in calls if lid in (3, 4)] == [(4, 400)]


@pytest.mark.parametrize("scene", [False, True])
async def test_previous_effect_hands_back_to_mode_or_mapped_scene(room, scene):
    engine, _, calls = room
    v2 = SimpleNamespace(connected=True, activate_scene=AsyncMock(return_value=True),
                         stop_effect_all=AsyncMock(return_value=True))
    engine._hue_v2 = engine._effect_manager._hue_v2 = v2
    engine.lighting_transition_boundary.wait_for_settle = AsyncMock()
    engine._effect_manager.STOP_START_GUARD_SECONDS = 0
    engine._effect_manager._active_name = "candle"
    engine._effect_manager._active_lights = ["3", "4"]
    if scene:
        engine._scene_overrides = {"relax": {"evening": "fixture-scene"}}
        engine._last_applied_per_light.update({str(k): {"on": False} for k in range(1, 7)})
    await engine._apply_mode("relax", force_resend=True)
    v2.stop_effect_all.assert_awaited_once()
    if scene:
        v2.activate_scene.assert_awaited_once_with("fixture-scene")
        assert all(not cmd["on"] for lid, cmd in calls if lid in (3, 4))
    else:
        _kitchen(calls, 15, 50)


@pytest.mark.parametrize("mode,game,bri,tt,ct", [
    ("cooking", None, 230, 10, 333),
    ("working", None, 60, 20, 400),
    ("gaming", "other", 100, 20, 370),
])
async def test_other_activities_keep_normal_white_targets(room, mode, game, bri, tt, ct):
    engine, _, calls = room
    engine._current_mode = mode
    engine._current_game = game
    await engine._apply_mode(mode, force_resend=True)
    _kitchen(calls, bri, tt, ct)


async def test_social_keeps_burnt_orange(room):
    engine, _, calls = room
    engine._current_mode = "social"
    await engine._apply_mode("social", force_resend=True)
    assert [(cmd["hue"], cmd["sat"]) for lid, cmd in calls if lid in (3, 4)] == [(4000, 210)] * 2


@pytest.mark.parametrize("mode", ["relax", "gaming"])
@pytest.mark.parametrize("result", ["disconnected", "failed", "applied"])
async def test_mapped_scene_owns_lamps_only_after_success(room, mode, result):
    engine, _, calls = room
    engine._current_mode = mode
    if mode == "gaming":
        engine._current_game = "rust"
    engine._scene_overrides = {mode: {"evening": "fixture-scene"}}
    engine._last_applied_per_light.update({str(i): {"on": False} for i in range(1, 7)})
    engine._ws_manager = SimpleNamespace(broadcast=AsyncMock())
    v2 = SimpleNamespace(
        connected=result != "disconnected",
        activate_scene=AsyncMock(return_value=result == "applied"),
        stop_effect_all=AsyncMock(return_value=True),
    )
    engine._hue_v2 = engine._effect_manager._hue_v2 = v2
    engine.lighting_transition_boundary.wait_for_settle = AsyncMock()
    engine._effect_manager.STOP_START_GUARD_SECONDS = 0

    await engine._apply_mode(mode, force_resend=True)

    if result == "disconnected":
        v2.activate_scene.assert_not_awaited()
    else:
        v2.activate_scene.assert_awaited_once_with("fixture-scene")
    # A scene attempt first establishes the previous safe (Off) targets.
    lit = [(lid, cmd) for lid, cmd in calls if cmd.get("on")]
    if result != "applied":
        assert engine._active_scene_override_key is None
        if mode == "relax":
            _kitchen(lit, 15, 50)
        else:
            _kitchen(lit, 40, 20)
        return

    assert engine._active_scene_override_key == (mode, "evening", "fixture-scene", "bridge")
    assert not lit
    if mode == "relax":
        engine._scene_drift_enabled = True
        engine._last_activity_change = engine._last_drift_time = None
        before = list(calls)
        await engine._maybe_drift()
        assert calls == before


@pytest.fixture
def drift_room(room, monkeypatch):
    engine, _, calls = room
    engine._scene_drift_enabled = True
    engine._last_activity_change = engine._last_drift_time = None
    engine._dnd._persist = AsyncMock()
    engine._dnd._broadcast = AsyncMock()
    engine._last_applied_per_light.update({
        "3": {"on": True, "bri": 15, "ct": 400},
        "6": {"on": True, "bri": 42, "hue": 12000, "sat": 90},
    })
    monkeypatch.setattr(automation.random, "randint", lambda lo, hi: 1)
    return engine, calls


async def test_dnd_suppresses_due_drift_during_periodic_refresh(drift_room):
    from tests.test_automation_engine import _drive_one_tick

    engine, calls = drift_room
    await engine.enable_dnd(60)
    before = engine._last_applied_per_light.copy()
    engine._broadcast_pipeline = AsyncMock()
    await _drive_one_tick(engine)
    engine._broadcast_pipeline.assert_awaited()
    assert not calls
    assert engine._last_applied_per_light == before
    assert engine._last_drift_time is None

    await engine.clear_dnd()
    await engine._maybe_drift()
    _kitchen(calls, 16, 100)


@pytest.mark.parametrize("change", ["scene", "scene_released", "dnd", "disabled", "explicit", "stable"])
async def test_drift_waits_for_current_automatic_owner(drift_room, change):
    engine, calls = drift_room
    before = engine._last_applied_per_light.copy()
    async with engine.lighting_transition_boundary.serialized():
        pending = asyncio.create_task(engine._maybe_drift())
        await asyncio.sleep(0)
        assert not pending.done()
        waiting_cache = engine._last_applied_per_light.copy()
        if change.startswith("scene"):
            engine._active_scene_override_key = ("relax", "evening", "new-scene", "bridge")
            if change == "scene_released":
                engine._active_scene_override_key = None
        elif change == "dnd":
            await engine.enable_dnd(60)
        elif change == "disabled":
            engine._enabled = False
        elif change == "explicit":
            engine._override_mode = "relax"
            engine._override_source = "api:fixture"
            engine._manual_override = True
    await pending

    if change == "stable":
        _kitchen(calls, 16, 100)
        assert engine._last_applied_per_light["6"] == before["6"]
        assert engine._last_drift_time is not None
    else:
        assert not calls
        assert engine._last_applied_per_light == before
        assert engine._last_drift_time is None
    assert waiting_cache == before


async def test_drift_rechecks_dnd_after_delegation(drift_room, monkeypatch):
    engine, calls = drift_room
    before = engine._last_applied_per_light.copy()
    send = engine._hue.set_light

    async def start_dnd(lid, command):
        if not engine.is_dnd_active():
            await engine.enable_dnd(60)
        return await send(lid, command)

    monkeypatch.setattr(engine._hue, "set_light", start_dnd)
    await engine._maybe_drift()
    assert engine.is_dnd_active()
    assert not calls
    assert engine._last_applied_per_light == before


async def test_stable_drift_preserves_manual_lamp_and_interval(drift_room):
    engine, calls = drift_room
    engine.mark_light_manual("4", {"on": False})
    await engine._maybe_drift()
    assert {lid for lid, _ in calls} == {1, 2, 3, 5}
    before = list(calls)
    await engine._maybe_drift()
    assert calls == before
