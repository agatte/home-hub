"""League is a direct writer. Exercise its real Gaming and camera boundaries."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.api.routes.automation import receive_screen_color
from backend.api.schemas.automation import ActivityReport, ScreenColorReport
from backend.services.automation_engine import AutomationEngine
from backend.services.decision_clock import SystemDecisionClock
from backend.services.lol_champion_service import LoLChampionService
from backend.services.presence_fusion import PresenceFusion, PresenceReading
from backend.services.screen_sync import ScreenSyncService


@pytest.fixture
def game(mock_hue, mock_hue_v2, mock_ws, monkeypatch):
    origin = datetime(2026, 12, 18, 17, tzinfo=timezone.utc)
    now = origin
    presence = PresenceFusion(clock=SystemDecisionClock(utc_now_fn=lambda: now))
    mock_hue.set_light = AsyncMock(wraps=mock_hue.set_light)
    sync = ScreenSyncService(mock_hue, target_light_ids=["2", "5"])
    engine = AutomationEngine(
        hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
        screen_sync=sync, presence_fusion=presence,
    )
    engine._current_mode = "gaming"
    engine._effect_manager._tracker_known = True
    engine._get_time_period = lambda now=None: "day"
    league = LoLChampionService(mock_hue, engine, mock_ws)
    engine.register_external_light_owner(league)
    monkeypatch.setattr(league, "_resolve_color", AsyncMock(return_value=((0, 0, 255), True)))
    state = SimpleNamespace(automation=engine, presence=presence, screen_sync=sync,
                            lol_champion_service=league)
    request = SimpleNamespace(app=SimpleNamespace(state=state))

    engine._now = lambda: now

    def advance(t):
        nonlocal now
        now = origin + timedelta(seconds=t)

    def observe(t, zone):
        advance(t)
        reading = PresenceReading(
            source="desktop", captured_at=now,
            face_present=zone in {"desk", "unlocalized"},
            zone=zone if zone in {"desk", "bed"} else None,
            detection_source={"desk": "face", "bed": "pose", "unlocalized": "face"}.get(zone),
            pose_visible_landmarks=17 if zone == "bed" else None,
        )
        presence.on_observation(reading)
        if zone in {"couch", "weak"}:
            presence.on_observation(PresenceReading(
                source="latitude", captured_at=now, face_present=True, zone="couch",
                detection_source="yolo" if zone == "couch" else "face",
                face_confidence=0.95 if zone == "couch" else 0.2,
            ))
        return reading

    async def heartbeat():
        await league.on_activity_report(ActivityReport(
            mode="gaming", source="process", factors=[{"key": "champion", "value": "Blue"}],
        ))

    def commands(lid):
        return [args[1] for args, _ in mock_hue.set_light.await_args_list if args[0] == lid]

    return SimpleNamespace(engine=engine, hue=mock_hue, league=league, request=request,
                           observe=observe, heartbeat=heartbeat, commands=commands, sync=sync, advance=advance)


@pytest.mark.parametrize("period,limit,uncapped", [
    ("day", 56, 240), ("evening", 46, 150), ("night", 60, 140), ("late_night", 40, 110),
])
@pytest.mark.parametrize("gap", [None, "unlocalized", "weak"])
async def test_glass_limit_survives_unknown_until_a_confirmed_move(game, period, limit, uncapped, gap):
    game.engine._get_time_period = lambda now=None: period
    game.observe(0, "desk")
    await game.heartbeat()
    game.observe(12, "desk")
    game.observe(14, gap)
    game.observe(15, gap)
    assert game.engine._current_zone_posture()[0] is None
    await game.heartbeat()
    game.observe(16, "desk")
    await game.engine.notify_camera_commit()
    result = await receive_screen_color(
        ScreenColorReport(r=255, g=180, b=80, source="desktop"), game.request,
    )
    assert not result["applied"]
    assert [cmd["bri"] for cmd in game.commands("5")] == [limit]
    assert game.league.owned_light_targets()["5"]["bri"] == limit
    assert game.commands("2")[-1]["bri"] == uncapped
    game.observe(46, None)
    await game.heartbeat()
    assert len(game.commands("5")) == 1
    game.observe(47, None)
    await game.heartbeat()
    game.observe(360, gap)
    await game.heartbeat()
    assert [cmd["bri"] for cmd in game.commands("5")] == [limit]
    # The retained limit is only a ceiling. It does not grant Desk activity.
    assert game.engine._current_zone_posture()[0] is None
    game.observe(362, "bed")
    await game.heartbeat()
    assert [cmd["bri"] for cmd in game.commands("5")] == [limit, uncapped]


@pytest.mark.parametrize("zone", ["bed", "couch", "weak", None, "unlocalized"])
async def test_only_fresh_desk_return_dims_already_owned_lamp(game, zone):
    game.observe(0, zone)
    await game.heartbeat()
    before = game.league.owned_light_targets()
    assert before["5"]["bri"] == 240
    game.observe(2, "desk")
    if zone == "couch":
        # A simultaneous trusted Couch source vetoes new Desk activity.
        await game.league.reconcile_desk_ceiling()
        assert len(game.commands("5")) == 1
        game.request.app.state.presence.on_observation(PresenceReading(
            source="latitude", captured_at=game.engine._now(), face_present=False,
        ))
    await game.engine.notify_camera_commit()
    await game.engine.notify_camera_commit()
    assert len(game.commands("2")) == 1
    assert [c["bri"] for c in game.commands("5")] == [240, 56]
    assert game.league.owned_light_targets()["5"] == {**before["5"], "bri": 56}
    assert set(game.commands("5")[-1]) <= {"bri", "transitiontime"}
    await game.heartbeat()
    assert len(game.commands("5")) == 2


@pytest.mark.parametrize("zone", ["bed", "couch"])
async def test_confirmed_location_outranks_recent_desk(game, zone):
    game.observe(0, "desk")
    await game.heartbeat()
    game.observe(2, zone)
    await game.heartbeat()
    assert [cmd["bri"] for cmd in game.commands("5")] == [56, 240]


def _block(game, reason):
    engine = game.engine
    if reason == "manual":
        engine.mark_light_manual("5", {"on": False})
    elif reason == "transit":
        engine._transit_light_overrides["5"] = engine._now() + timedelta(seconds=60)
    elif reason == "effect":
        engine._effect_manager._active_name = "fixture"
        engine._effect_manager._active_lights = {"5"}
    elif reason == "intent":
        engine.lighting_transition_boundary.authority.invalidate(["5"])
    elif reason == "unknown_effect":
        engine._effect_manager._tracker_known = False
    elif reason == "dnd":
        engine.is_dnd_active = lambda: True
    elif reason == "disabled":
        engine._enabled = False
    elif reason == "scene":
        engine._active_scene_override_key = ("gaming", "day", "test", "bridge")
    elif reason == "external":
        engine.register_external_light_owner(SimpleNamespace(
            owned_light_targets=lambda: {"5": {"on": False}},
            set_lighting_authority_notifier=lambda notify: None,
        ))
    else:
        setattr(engine, reason, True)


@pytest.mark.parametrize("reason", [
    "manual", "transit", "intent", "external", "effect", "scene", "unknown_effect",
    "disabled", "dnd", "_gaming_scene_transition_pending", "_away_hold", "_host_return_hold",
    "_external_off_detected", "desk",
])
async def test_waiting_heartbeat_uses_current_authority(game, reason):
    game.observe(0, None)
    async with game.engine.lighting_transition_boundary.serialized():
        job = asyncio.create_task(game.heartbeat())
        await asyncio.sleep(0)
        assert not job.done()
        if reason == "desk":
            game.observe(1, "desk")
        else:
            _block(game, reason)
    await job
    if reason == "desk":
        assert [cmd["bri"] for cmd in game.commands("5")] == [56]
    else:
        assert not game.commands("5")
        assert "5" not in game.league.active_lights()
        if reason not in {"manual", "transit", "intent", "external", "effect"}:
            assert not game.commands("2")


@pytest.mark.parametrize("reason", ["desk", "dnd", "disabled", "manual", "transit", "intent", "scene"])
async def test_stale_league_ack_cannot_claim_ownership(game, reason):
    game.observe(0, None)

    async def delayed(lid, payload):
        if lid == "5":
            if reason == "desk":
                game.observe(1, "desk")
            else:
                _block(game, reason)
        return True

    game.hue.set_light.side_effect = delayed
    await game.heartbeat()
    assert game.commands("5")[0]["bri"] == 240
    assert "5" not in game.league.active_lights()
    assert "5" not in game.league.owned_light_targets()
    assert game.league.current_champion is None
    if reason in {"disabled", "dnd", "scene"}:
        assert not game.league.active_lights()


@pytest.mark.parametrize("reason", [
    "manual", "transit", "external", "effect", "unknown_effect", "disabled", "dnd",
    "_away_hold", "_host_return_hold", "_external_off_detected", "scene", "intent",
    "screen_sync", "bed", "couch", "game", "release",
])
async def test_camera_dim_never_reacquires_a_lamp_while_waiting(game, monkeypatch, reason):
    game.observe(0, None)
    await game.heartbeat()
    game.observe(2, "desk")
    async with game.engine.lighting_transition_boundary.serialized():
        job = asyncio.create_task(game.league.reconcile_desk_ceiling())
        await asyncio.sleep(0)
        assert not job.done()
        if reason in {"bed", "couch"}:
            game.observe(3, reason)
        elif reason == "game":
            game.engine._current_game = "another"
        elif reason == "screen_sync":
            monkeypatch.setattr(game.sync, "fresh_owned_light_ids", lambda: {"5"})
        elif reason == "release":
            game.league.invalidate_ownership("mode_exit")
        else:
            _block(game, reason)
    await job
    assert [cmd["bri"] for cmd in game.commands("5")] == [240]
    assert len(game.commands("2")) == 1


@pytest.mark.parametrize("response", [False, TimeoutError(), "dnd", "manual"])
async def test_no_false_receipt_for_disputed_camera_dim(game, response):
    game.observe(0, None)
    await game.heartbeat()

    async def disputed(lid, payload):
        assert lid == "5" and "on" not in payload
        if isinstance(response, str):
            _block(game, response)
            return True
        if isinstance(response, Exception):
            raise response
        return response

    game.hue.set_light.side_effect = disputed
    game.observe(2, "desk")
    await game.league.reconcile_desk_ceiling()
    assert [cmd["bri"] for cmd in game.commands("5")] == [240, 56]
    assert "5" not in game.league.owned_light_targets()
    assert game.league.active_lights() == {"2"}


async def test_unknown_effect_blocks_league_without_stealing_a_screen_frame(game, monkeypatch):
    game.engine._effect_manager._tracker_known = False
    supersede = AsyncMock()
    monkeypatch.setattr(game.sync, "supersede_light", supersede)
    await game.heartbeat()
    assert not game.league.active_lights()
    game.hue.set_light.assert_not_awaited()
    supersede.assert_not_called()


@pytest.mark.parametrize("drift", ["off", "dim", "missing", "zero", "unreachable", "fault", "stale"])
async def test_desk_return_needs_fresh_evidence_and_a_lit_brighter_lamp(game, drift, monkeypatch):
    game.observe(0, None)
    await game.heartbeat()
    game.observe(1, "desk")
    state = game.hue._lights["5"]
    if drift == "stale":
        game.advance(300)
        assert game.engine._current_zone_posture()[0] == "desk"
    elif drift == "off":
        state["on"] = False
    elif drift == "dim":
        state["bri"] = 15
    elif drift == "zero":
        state["bri"] = 0
    elif drift == "missing":
        state.pop("bri")
    elif drift == "unreachable":
        state["reachable"] = False
    else:
        monkeypatch.setattr(game.hue, "get_light", AsyncMock(side_effect=TimeoutError()))
    await game.league.reconcile_desk_ceiling()
    assert [cmd["bri"] for cmd in game.commands("5")] == [240]


@pytest.mark.parametrize("invalidated", ["gap", "manual", "newer_receipt"])
async def test_camera_read_cannot_authorize_after_source_or_owner_change(game, monkeypatch, invalidated):
    game.observe(0, None)
    await game.heartbeat()
    game.observe(2, "desk")
    newer = {"on": True, "bri": 54}

    async def change(lid):
        if invalidated == "gap":
            game.observe(3, "unlocalized")
        elif invalidated == "manual":
            game.engine.mark_light_manual("5", {"on": False})
        else:
            game.league._owned_targets[lid] = newer
        return dict(game.hue._lights[lid])

    monkeypatch.setattr(game.hue, "get_light", change)
    await game.league.reconcile_desk_ceiling()
    assert [cmd["bri"] for cmd in game.commands("5")] == [240]
    if invalidated == "newer_receipt":
        assert game.league.owned_light_targets()["5"] == newer


@pytest.mark.parametrize("outcome", ["ack", "false", "manual", "newer"])
async def test_real_worker_late_high_write_no_stale_dedup(game, monkeypatch, outcome):
    from tests.test_ws_manual_light_guard import hold_native_ack, soft_latched_bridge

    _, hue, inventory, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    hue.set_transition_boundary(game.engine.lighting_transition_boundary)
    game.league._hue = hue
    game.observe(0, "desk")
    await game.heartbeat()
    for t in range(2, 45):
        if t % 2 == 0:
            game.observe(t, "unlocalized")
        if t in {15, 30}:
            game.advance(t)
            await game.heartbeat()
    assert game.league.owned_light_targets()["5"]["bri"] == 56
    if outcome == "false":
        initial = hue._bridge.set_light

        def disputed(lid, state):
            result = initial(lid, state)
            return [] if lid == 5 and state.get("bri") == 240 else result

        hue._bridge.set_light = disputed
    entered, release = hold_native_ack(hue, lambda cmd: cmd.get("bri") == 240)
    # #737 requires a confirmed move before the old ceiling can lift.
    game.observe(45, "bed")
    pending = asyncio.create_task(game.heartbeat())
    try:
        await asyncio.wait_for(entered.wait(), timeout=3)
        game.observe(46, "desk")
        if outcome == "manual":
            game.engine.mark_light_manual("5", {"on": False})
        if outcome == "newer":
            game.league._owned_targets["5"] = {"on": True, "bri": 55}
    finally:
        release.set()
    await pending
    assert inventory["5"]["state"]["bri"] == 240
    assert [state["bri"] for lid, state in calls if lid == 5] == [56, 240]
    assert "2" in game.league.active_lights()
    if outcome == "newer":
        assert game.league.owned_light_targets()["5"]["bri"] == 55
        return
    assert "5" not in game.league.owned_light_targets()
    game.observe(48, "desk")
    await game.heartbeat()
    expected = [56, 240] if outcome == "manual" else [56, 240, 56]
    assert [state["bri"] for lid, state in calls if lid == 5] == expected
    if outcome != "manual":
        assert inventory["5"]["state"]["bri"] == 56
        assert game.league.owned_light_targets()["5"]["bri"] == 56


async def test_fresh_return_corrects_real_worker_without_power_or_color(game, monkeypatch):
    from tests.test_ws_manual_light_guard import soft_latched_bridge

    _, hue, inventory, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    hue.set_transition_boundary(game.engine.lighting_transition_boundary)
    game.league._hue = hue
    game.observe(0, None)
    await game.heartbeat()
    game.observe(1, "desk")
    await game.league.reconcile_desk_ceiling()
    assert calls[-1] == (5, {"bri": 56, "transitiontime": 10})
    assert inventory["5"]["state"]["bri"] == 56
    assert game.league.owned_light_targets()["5"]["bri"] == 56


@pytest.mark.parametrize("actual", ["off", "dim", "bright", "timeout", "stale"])
async def test_retained_color_never_raises_lamp_or_blocks_a_manual_off(game, monkeypatch, actual):
    from tests.test_ws_manual_light_guard import send_owner_power, soft_latched_bridge

    _, hue, inventory, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    hue.set_transition_boundary(game.engine.lighting_transition_boundary)
    game.engine.persist_manual_light_ownership = AsyncMock()
    game.league._hue = hue
    game.observe(0, None)
    await game.heartbeat()
    state = inventory["5"]["state"]
    state.update(on=actual != "off", bri=15 if actual == "dim" else 240)
    game.observe(1, "desk")
    entered, release = asyncio.Event(), asyncio.Event()
    original = hue.get_light

    async def held_read(lid):
        if lid == "5":
            entered.set()
            await release.wait()
            if actual == "timeout":
                raise TimeoutError()
        return await original(lid)

    monkeypatch.setattr(hue, "get_light", held_read)
    camera = asyncio.create_task(game.league.reconcile_desk_ceiling())
    await asyncio.wait_for(entered.wait(), 2)
    try:
        heartbeat = asyncio.create_task(game.heartbeat())
        manual = asyncio.create_task(send_owner_power(game.engine, hue, "1", False))
        done, _ = await asyncio.wait([heartbeat, manual], timeout=1)
        if actual == "stale":
            game.advance(300)
    finally:
        release.set()
    await asyncio.gather(camera, manual, heartbeat)
    assert manual in done and manual.result().status == "acknowledged"
    assert heartbeat in done
    if actual != "stale":
        game.observe(16, "desk")
    await game.heartbeat()
    expected = [{"bri": 56, "transitiontime": 10}] if actual == "bright" else []
    assert [cmd for lid, cmd in calls if lid == 5][1:] == expected
    assert state["on"] == (actual != "off")
    assert state["bri"] == (15 if actual == "dim" else 56 if actual == "bright" else 240)
    assert len([lid for lid, _ in calls if lid == 2]) == 1


@pytest.mark.parametrize("newer", [False, True])
async def test_cancelled_dim_retires_only_the_exact_attempted_receipt(game, monkeypatch, newer):
    from tests.test_ws_manual_light_guard import hold_native_ack, soft_latched_bridge

    _, hue, _, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    hue.set_transition_boundary(game.engine.lighting_transition_boundary)
    game.league._hue = hue
    game.observe(0, None)
    await game.heartbeat()
    untouched = game.league._owned_targets["2"]
    replacement = {**game.league._owned_targets["5"], "bri": 56}
    entered, release = hold_native_ack(hue, lambda cmd: cmd.get("bri") == 56)
    game.observe(1, "desk")
    pending = asyncio.create_task(game.league.reconcile_desk_ceiling())
    try:
        await asyncio.wait_for(entered.wait(), 3)
        if newer:
            game.league._owned_targets["5"] = replacement
        pending.cancel()
        await asyncio.sleep(0)
    finally:
        release.set()
    with pytest.raises(asyncio.CancelledError):
        await pending
    assert game.league._owned_targets["2"] is untouched
    if newer:
        assert game.league._owned_targets["5"] is replacement
    else:
        assert "5" not in game.league.active_lights()
    await game.heartbeat()
    assert [cmd["bri"] for lid, cmd in calls if lid == 2] == [240]


@pytest.mark.parametrize("state", ["off", "dim", "unread", "bright", "manual", "off_after_departure"])
async def test_other_effect_cannot_restore_an_unsafe_league_receipt(game, monkeypatch, state):
    game.observe(0, "bed")
    await game.heartbeat()
    assert game.league.owned_light_targets()["5"]["bri"] == 240
    lamp = game.hue._lights["5"]
    game.observe(15, "desk")
    if state in {"off", "off_after_departure", "manual"}:
        lamp["on"] = False
    if state == "dim":
        lamp["bri"] = 15
    if state == "unread":
        monkeypatch.setattr(game.hue, "get_light", AsyncMock(side_effect=TimeoutError()))
    await game.engine.notify_camera_commit()
    await game.heartbeat()
    game.observe(30, "desk")
    await game.heartbeat()
    if state == "off_after_departure":
        game.observe(31, "bed")
    if state == "manual":
        game.engine.mark_light_manual("5", {"on": False})
    game.hue.set_light.reset_mock()
    effects = game.engine._effect_manager
    effects._active_name = "candle"
    effects._active_lights = ["6"]
    effects._startup_observation_pending = False
    safe = await game.engine._reconcile_effect(
        None, {str(i): {"on": True, "bri": 35, "ct": 340} for i in range(1, 7)}, 0,
    )
    if state == "manual":
        assert game.commands("5") == [{"on": False, "transitiontime": 0}]
        assert "5" not in game.league.active_lights()
    elif state == "bright":
        assert safe
        assert [cmd["bri"] for cmd in game.commands("5")] == [56]
    else:
        assert not game.commands("5")
        assert "5" in game.league.active_lights()
        assert game.league.owned_light_targets()["5"] is None
        if state == "dim":
            assert lamp["bri"] == 15
        if state.startswith("off"):
            assert lamp["on"] is False


@pytest.mark.parametrize("status", ["off", "dim", "unknown"])
@pytest.mark.parametrize("change", ["refresh", "bed", "manual", "newer"])
async def test_delayed_read_can_disprove_only_its_own_receipt(game, monkeypatch, status, change):
    game.observe(0, "bed")
    await game.heartbeat()
    game.observe(15, "desk")
    lamp = game.hue._lights["5"]
    lamp.update(on=status != "off", bri=15 if status == "dim" else 240)
    original = game.hue.get_light
    entered, release = asyncio.Event(), asyncio.Event()

    async def delayed(lid):
        response = await original(lid)
        entered.set()
        await release.wait()
        return None if status == "unknown" else response

    monkeypatch.setattr(game.hue, "get_light", delayed)
    pending = asyncio.create_task(game.league.reconcile_desk_ceiling())
    try:
        await asyncio.wait_for(entered.wait(), 2)
        game.observe(16, "bed" if change == "bed" else "desk")
        if change == "manual":
            game.engine.mark_light_manual("5", {"on": False})
        if change == "newer":
            game.league._owned_targets["5"] = {"on": True, "bri": 60}
    finally:
        release.set()
    await pending
    game.observe(30, "bed")
    game.hue.set_light.reset_mock()
    effects = game.engine._effect_manager
    effects._active_name = "candle"
    effects._active_lights = ["6"]
    effects._startup_observation_pending = False
    await game.engine._reconcile_effect(
        None, {str(i): {"on": True, "bri": 35, "ct": 340} for i in range(1, 7)}, 0,
    )
    if change == "manual":
        assert game.commands("5") == [{"on": False, "transitiontime": 0}]
    elif change == "newer":
        assert game.commands("5") == [{"on": True, "bri": 60, "transitiontime": 0}]
    elif status == "unknown":
        assert game.commands("5")[-1]["bri"] == 240
    else:
        assert not game.commands("5")
        assert game.league.owned_light_targets()["5"] is None


@pytest.mark.parametrize("stage", ["reading", "queued", "cancel", "replacement", "manual"])
@pytest.mark.parametrize("actual", ["off", "dim"])
async def test_effect_release_never_replays_contested_receipt(game, monkeypatch, stage, actual):
    from tests.test_ws_manual_light_guard import soft_latched_bridge

    engine, league = game.engine, game.league
    _, hue, inventory, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    engine._hue = league._hue = hue
    game.observe(0, "bed")
    await game.heartbeat()
    assert league.owned_light_targets()["5"]["bri"] == 240
    state = inventory["5"]["state"]
    state.update(on=actual != "off", bri=15 if actual == "dim" else 240)
    entered, release, returned = asyncio.Event(), asyncio.Event(), asyncio.Event()
    native = hue.get_light

    async def delayed(lid):
        result = await native(lid)
        if lid == "5":
            entered.set()
            await release.wait()
            returned.set()
        return result

    async def end_effect():
        effects = engine._effect_manager
        effects._active_name = "candle"
        effects._active_lights = ["6"]
        effects._startup_observation_pending = False
        return await engine._reconcile_effect(
            None, {str(i): {"on": True, "bri": 35, "ct": 340} for i in range(1, 7)}, 0,
        )

    monkeypatch.setattr(hue, "get_light", delayed)
    game.observe(15, "desk")
    camera = asyncio.create_task(engine.notify_camera_commit())
    try:
        await asyncio.wait_for(entered.wait(), 3)
        calls.clear()
        game.observe(16, "bed")
        if stage == "replacement":
            league._owned_targets["5"] = {"on": True, "bri": 60}
        if stage == "manual":
            engine.mark_light_manual("5", {"on": False})
        if stage == "reading":
            await asyncio.wait_for(end_effect(), 2)
        else:
            async with engine.lighting_transition_boundary.serialized():
                restore = asyncio.create_task(end_effect())
                await asyncio.sleep(0)
                release.set()
                await asyncio.wait_for(returned.wait(), 2)
                if stage == "cancel":
                    camera.cancel()
            await restore
    finally:
        release.set()
        if camera.cancelled():
            with pytest.raises(asyncio.CancelledError):
                await camera
        else:
            await camera
    writes = [cmd for lid, cmd in calls if lid == 5]
    if stage == "replacement":
        assert writes == [{"on": True, "bri": 60, "transitiontime": 0}]
    elif stage == "manual":
        assert writes == [{"on": False, "transitiontime": 0}]
    else:
        assert not writes
        assert state["on"] is (actual != "off") and state["bri"] == (15 if actual == "dim" else 240)
        assert league.owned_light_targets()["5"] is None
        assert "5" in league.active_lights()


@pytest.mark.parametrize("actual", ["lower", "off", "manual_off", "unchanged"])
@pytest.mark.parametrize("evidence", ["unlocalized", None])
async def test_short_location_drop_does_not_relight_a_dimmer_lamp(game, actual, evidence):
    game.observe(0, "desk")
    await game.heartbeat()
    assert [cmd["bri"] for cmd in game.commands("5")] == [56]
    game.observe(12, "desk")
    game.advance(13)
    state = game.hue._lights["5"]
    if actual == "lower":
        state["bri"] = 15
    if actual in ("off", "manual_off"):
        state["on"] = False
    if actual == "manual_off":
        game.engine.mark_light_manual("5", {"on": False})
    game.observe(14, evidence)
    game.advance(15)
    await game.heartbeat()
    game.observe(16, "desk")
    await game.engine.notify_camera_commit()
    game.advance(17)
    await receive_screen_color(
        ScreenColorReport(r=255, g=180, b=80, source="desktop"), game.request,
    )
    game.observe(30, "desk")
    await game.heartbeat()
    assert [cmd["bri"] for cmd in game.commands("5")] == [56]
    assert state["bri"] == (15 if actual == "lower" else 56)
    assert state["on"] is (actual not in ("off", "manual_off"))


@pytest.mark.parametrize("change", ["period", "color", "during_read", "confirmed_move"])
@pytest.mark.parametrize("actual", ["off", "lower"])
async def test_a_disproved_glass_target_cannot_relight_on_a_new_heartbeat(game, monkeypatch, change, actual):
    period = "day"
    game.engine._get_time_period = lambda now=None: period
    game.observe(0, "desk" if change == "period" else "bed")
    await game.heartbeat()
    state = game.hue._lights["5"]
    state.update(on=actual != "off", bri=12)
    entered, release = asyncio.Event(), asyncio.Event()
    read = game.hue.get_light

    async def held_read(lid):
        result = dict(await read(lid))
        entered.set()
        await release.wait()
        return result

    monkeypatch.setattr(game.hue, "get_light", held_read)
    if change == "period":
        period = "evening"
    game.observe(1, "desk")
    probe = asyncio.create_task(game.heartbeat() if change == "period" else game.league.reconcile_desk_ceiling())
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        if change == "during_read":
            game.league._resolve_color.return_value = ((255, 0, 0), True)
            await asyncio.wait_for(game.league.apply("Red"), timeout=2)
    finally:
        release.set()
        await probe
    assert game.league.owned_light_targets()["5"] is None
    if change == "period":
        period = "night"
    else:
        game.league._resolve_color.return_value = ((255, 0, 0), True)
    game.observe(2, "bed" if change == "confirmed_move" else "desk")
    await game.league.apply("Blue" if change == "period" else "Red")
    assert len(game.commands("5")) == 1
    assert state["on"] is (actual != "off")
    assert state["bri"] == 12
    assert game.league.owned_light_targets()["5"] is None
    assert game.commands("2")[-1]["bri"] == (140 if change == "period" else 240)


@pytest.mark.parametrize("previous_off", [False, True])
async def test_dim_ack_does_not_reestablish_color_or_power_after_contradiction(game, previous_off):
    game.observe(0, "bed")
    await game.heartbeat()
    state = game.hue._lights["5"]
    if previous_off:
        state["on"] = False
        game.observe(1, "desk")
        await game.league.reconcile_desk_ceiling()
        assert game.league.owned_light_targets()["5"] is None
    game.observe(2, "desk")
    state.update(on=True, bri=114, hue=5000, sat=100)
    await game.league.reconcile_desk_ceiling()
    assert game.commands("5")[1:] == [{"bri": 56, "transitiontime": 10}]
    assert game.league.owned_light_targets()["5"] is None
    effects = game.engine._effect_manager
    effects._active_name = "candle"
    effects._active_lights = ["6"]
    effects._startup_observation_pending = False
    await game.engine._reconcile_effect(
        None, {str(i): {"on": True, "bri": 35, "ct": 340} for i in range(1, 7)}, 0,
    )
    assert len(game.commands("5")) == 2
    assert (state["bri"], state["hue"], state["sat"]) == (56, 5000, 100)


@pytest.mark.parametrize("later", ["empty", "invalidate", "unchanged"])
async def test_slow_lookup_cannot_reverse_a_later_no_write_decision(game, monkeypatch, later):
    game.observe(0, "desk")
    if later == "unchanged":
        await game.heartbeat()
    entered, release = asyncio.Event(), asyncio.Event()

    async def lookup(name):
        if name == "Old":
            entered.set()
            await release.wait()
            return (255, 0, 0), True
        return (0, 0, 255), True

    monkeypatch.setattr(game.league, "_resolve_color", lookup)
    pending = asyncio.create_task(game.league.apply("Old"))
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        if later == "unchanged":
            await game.heartbeat()
        elif later == "empty":
            assert await game.league.clear()
        else:
            game.league.invalidate_ownership("mode_exit")
    finally:
        release.set()
        await pending
    assert game.league.current_champion == ("Blue" if later == "unchanged" else None)
    for lid in ("5", "2"):
        assert len(game.commands(lid)) == (1 if later == "unchanged" else 0)


@pytest.mark.parametrize("actual", ["off", "lower", "manual", "normal"])
@pytest.mark.parametrize("refresh", [False, True])
async def test_release_rechecks_glass_instead_of_replaying_old_gaming_target(game, actual, refresh):
    game.observe(0, "bed")
    await game.engine._apply_mode("gaming", force_resend=True)
    previous = game.engine._last_gaming_target
    assert previous["5"]["bri"] > 56
    await game.heartbeat()
    lamp = game.hue._lights["5"]
    if actual in {"off", "manual"}:
        lamp["on"] = False
    if actual == "manual":
        game.engine.mark_light_manual("5", {"on": False})
    if actual == "lower":
        lamp["bri"] = 12
    game.observe(1, "desk")
    if refresh:
        await game.engine.notify_camera_commit()
    else:
        await game.league.reconcile_desk_ceiling()
    game.hue.set_light.reset_mock()
    assert await game.league.clear()
    assert game.league.active_lights() == set()
    assert game.commands("2")
    if actual == "normal":
        assert [cmd["bri"] for cmd in game.commands("5")] == [56]
        assert lamp["bri"] == 56
    else:
        assert game.commands("5") == []
        assert lamp["on"] is (actual == "lower")
        if actual == "lower":
            assert lamp["bri"] == 12
    assert previous["5"]["bri"] > 56


@pytest.mark.parametrize("actual", ["off", "lower", "bright"])
async def test_release_respects_a_pending_desk_read(game, monkeypatch, actual):
    game.observe(0, "bed")
    await game.engine._apply_mode("gaming", force_resend=True)
    await game.heartbeat()
    lamp = game.hue._lights["5"]
    lamp["on"] = actual != "off"
    if actual == "lower":
        lamp["bri"] = 12
    game.hue.set_light.reset_mock()
    game.observe(1, "desk")
    entered, release = asyncio.Event(), asyncio.Event()

    async def delayed(lid):
        result = dict(lamp)
        entered.set()
        await release.wait()
        return result

    monkeypatch.setattr(game.hue, "get_light", delayed)
    camera = asyncio.create_task(game.league.reconcile_desk_ceiling())
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        assert await asyncio.wait_for(game.league.clear(), timeout=2) is False
        assert "5" in game.league.active_lights()
        assert not game.commands("5")
    finally:
        release.set()
        await camera
    if actual == "bright":
        assert game.commands("5") == [{"bri": 56, "transitiontime": 10}]
    assert await game.league.clear()
    assert not game.league.active_lights()
    assert lamp["on"] is (actual != "off")
    if actual == "bright":
        assert lamp["bri"] == 56
    else:
        assert not game.commands("5")
        if actual == "lower":
            assert lamp["bri"] == 12


@pytest.mark.parametrize("change", ["desk", "manual", "mode", "newer"])
async def test_queued_release_does_not_overwrite_an_intervening_owner(game, change):
    game.observe(0, "bed")
    await game.engine._apply_mode("gaming", force_resend=True)
    await game.heartbeat()
    game.hue.set_light.reset_mock()
    async with game.engine.lighting_transition_boundary.serialized():
        task = asyncio.create_task(game.league.clear())
        await asyncio.sleep(0)
        assert not task.done()
        if change == "desk":
            game.observe(1, "desk")
        elif change == "manual":
            game.engine.mark_light_manual("5", {"on": False})
        elif change == "mode":
            game.engine._current_mode = "working"
        else:
            game.league.invalidate_ownership("replacement")
    await task
    if change == "desk":
        assert [cmd["bri"] for cmd in game.commands("5")] == [56]
    else:
        assert not game.commands("5")
        if change != "manual":
            assert not game.commands("2")


@pytest.mark.parametrize("when", ["steady", "after_dim", "failed_return"])
@pytest.mark.parametrize("actual", ["off", "lower", "lost", "normal"])
async def test_release_checks_actual_lamp_even_without_a_prior_warning(game, monkeypatch, when, actual):
    game.observe(0, "desk" if when == "steady" else "bed")
    await game.engine._apply_mode("gaming", force_resend=True)
    await game.heartbeat()
    game.observe(1, "desk")
    read = game.hue.get_light
    if when == "failed_return":
        monkeypatch.setattr(game.hue, "get_light", AsyncMock(side_effect=TimeoutError()))
    if when != "steady":
        await game.league.reconcile_desk_ceiling()
    state = game.hue._lights["5"]
    if actual == "lower":
        state["bri"] = 12
    if actual == "off":
        state["on"] = False
    probe = AsyncMock(side_effect=TimeoutError()) if actual == "lost" else AsyncMock(wraps=read)
    monkeypatch.setattr(game.hue, "get_light", probe)
    game.hue.set_light.reset_mock()
    released = await game.league.clear()
    assert released is (actual != "lost")
    if actual == "normal":
        assert [cmd["bri"] for cmd in game.commands("5")] == [56]
    else:
        assert not game.commands("5")
        if actual == "lower":
            assert state["bri"] == 12
        if actual == "off":
            assert state["on"] is False
    probe.assert_awaited_once_with("5")
    if actual == "lost":
        assert "5" in game.league.active_lights()
        monkeypatch.setattr(game.hue, "get_light", read)
        assert await game.league.clear()
    assert not game.league.active_lights()


@pytest.mark.parametrize("action", ["timeout", "owner", "report", "invalidated", "cancel"])
async def test_release_read_is_bounded_and_cannot_displace_newer_authority(game, monkeypatch, action):
    game.observe(0, "desk")
    await game.engine._apply_mode("gaming", force_resend=True)
    await game.heartbeat()
    entered, release = asyncio.Event(), asyncio.Event()
    read = game.hue.get_light

    async def blocked(lid):
        observed = dict(await read(lid))
        entered.set()
        await release.wait()
        return observed

    monkeypatch.setattr(game.hue, "get_light", blocked)
    game.hue.set_light.reset_mock()
    pending = asyncio.create_task(game.league.clear())
    try:
        await asyncio.wait_for(entered.wait(), timeout=1)
        assert game.league.owned_light_targets()["5"] is None
        if action == "timeout":
            assert await asyncio.wait_for(pending, timeout=3) is False
        elif action == "owner":
            game.engine.mark_light_manual("5", {"on": False})
        elif action == "report":
            await asyncio.wait_for(game.heartbeat(), timeout=1)
        elif action == "invalidated":
            game.league.invalidate_ownership("mode_exit")
        else:
            pending.cancel()
    finally:
        release.set()
        if action == "cancel" and not pending.done():
            with pytest.raises(asyncio.CancelledError):
                await pending
        else:
            await pending
    assert not game.commands("5")
    assert game.league._checking_l5 is None


@pytest.mark.parametrize("actual", ["off", "lower", "missing", "normal"])
async def test_equal_cap_only_checks_glass_on_actual_color_change(game, monkeypatch, actual):
    game.engine._get_time_period = lambda now=None: "night"
    game.league._resolve_color.return_value = ((40, 20, 8), True)
    game.observe(0, "bed")
    await game.heartbeat()
    lamp = game.hue._lights["5"]
    assert lamp["bri"] == 60
    if actual == "lower":
        lamp["bri"] = 15
    if actual == "off":
        lamp["on"] = False
    probe = AsyncMock(wraps=game.hue.get_light)
    if actual == "missing":
        probe.return_value = None
    monkeypatch.setattr(game.hue, "get_light", probe)
    game.observe(16, "desk")
    await game.engine.notify_camera_commit()
    game.hue.set_light.reset_mock()
    await game.heartbeat()
    assert not game.commands("5")
    probe.assert_not_called()
    game.league._resolve_color.return_value = ((255, 0, 0), True)
    game.observe(30, "desk")
    await game.league.apply("Red")
    probe.assert_awaited_once_with("5")
    assert game.commands("2")[-1]["hue"] == 0
    if actual == "normal":
        assert game.commands("5")[-1]["hue"] == 0
        assert lamp["bri"] == 60
    else:
        assert not game.commands("5")
    if actual in ("off", "lower"):
        assert await game.league.clear()
        assert not game.commands("5")
        assert lamp["on"] is (actual != "off")
        if actual == "lower":
            assert lamp["bri"] == 15
