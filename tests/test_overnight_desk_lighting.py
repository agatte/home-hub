import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from backend.services.automation_constants import PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS
from backend.services.automation_engine import AutomationEngine, TZ
from backend.services.hue_service import HueService
from backend.services.light_state_calculator import ALL_LIGHT_IDS
from backend.services.presence_fusion import PresenceFusion, PresenceReading
from backend.services.screen_sync import ScreenSyncService


DESKTOP = [{"key": "device", "value": "desktop"}]
OTHER_OFF = {light_id: {"on": False} for light_id in ALL_LIGHT_IDS if light_id != "2"}


@pytest.fixture
async def overnight(monkeypatch, mock_hue_v2, mock_ws):
    class Clock(datetime):
        current = datetime(2026, 12, 10, 0, 45, tzinfo=TZ)

        @classmethod
        def now(cls, tz=None):
            return cls.current.astimezone(tz) if tz is not None else cls.current.replace(tzinfo=None)

    monkeypatch.setattr("backend.services.automation_engine.datetime", Clock)
    monkeypatch.setattr("backend.services.dnd_manager.datetime", Clock)
    lamps = {light_id: {"on": True, "bri": 85, "ct": 367} for light_id in ALL_LIGHT_IDS}
    writes = []

    def set_light(lid, command):
        writes.append((str(lid), command.copy()))
        lamps[str(lid)].update(command)
        return [[{"success": {f"/lights/{lid}/state/{key}": value}} for key, value in command.items()]]

    hue = HueService("unused", "unused")
    hue._connected = True
    hue._bridge = SimpleNamespace(set_light=set_light, get_api=Mock(return_value={}))
    engine = AutomationEngine(hue, mock_hue_v2, mock_ws)
    engine._effect_manager._tracker_known = True
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    engine._persist_override_state = AsyncMock()
    presence = PresenceFusion(clock=SimpleNamespace(utc_now=lambda: Clock.now(timezone.utc)))
    engine._presence_fusion = presence

    def see_desktop(*, seconds_ago=0, detection_source="face"):
        presence.on_observation(PresenceReading(
            "desktop", Clock.now(timezone.utc) - timedelta(seconds=seconds_ago),
            face_present=True, face_confidence=.9, detection_source=detection_source,
            zone="desk", posture="upright",
        ))

    def see_conflict():
        presence.on_observation(PresenceReading(
            "latitude", Clock.now(timezone.utc), face_present=True,
            detection_source="yolo", zone="couch",
        ))

    async def game():
        result = await engine.report_activity("gaming", "process", DESKTOP)
        assert result["semantic_disposition"] == "accepted"
        assert engine.effective_mode == "gaming"
        assert engine._overnight_awake_at is None
        assert lamps["2"]["on"] is True
        writes.clear()

    async def idle():
        return await engine.report_activity("idle", "process", DESKTOP)

    yield SimpleNamespace(
        engine=engine, hue=hue, presence=presence, lamps=lamps, writes=writes,
        clock=Clock, see_desktop=see_desktop, see_conflict=see_conflict, game=game, idle=idle,
    )
    await engine.close()
    hue._bridge.get_api.assert_not_called()


@pytest.mark.parametrize("lit", [True, False])
async def test_gaming_to_idle_and_continuing_desk_preserve_l2_without_a_write(overnight, lit):
    s = overnight
    s.see_desktop()
    await s.game()
    s.lamps["2"]["on"] = lit
    before = s.lamps["2"].copy()

    result = await s.idle()

    assert result["semantic_disposition"] == "accepted"
    assert s.engine.activity == "general"
    assert s.engine._idle_entered_at == s.clock.current
    assert s.engine._overnight_awake_at is None and not s.engine._home_awake_confirmed
    assert dict(s.writes) == OTHER_OFF
    assert s.lamps["2"] == before
    assert "2" not in s.engine._last_applied_per_light

    s.writes.clear()
    s.clock.current += timedelta(seconds=PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS + 1)
    s.see_desktop()
    await s.engine.reapply_current_mode(force_resend=False)
    assert s.writes == []
    await s.engine.reapply_current_mode(force_resend=True)
    assert dict(s.writes) == OTHER_OFF
    assert s.lamps["2"] == before

    s.writes.clear()
    s.clock.current += timedelta(seconds=PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS + 1)
    await s.engine.reapply_current_mode(force_resend=False)
    assert s.writes == [("2", {"on": False})]
    assert s.lamps["2"]["on"] is False


@pytest.mark.parametrize(("description", "adjustment"), [
    ("light rain", {"bri": 185, "hue": 12000, "sat": 130}),
    ("overcast clouds", {"bri": 170}),
    ("light snow", {"bri": 225}),
    ("thunderstorm", {"bri": 170, "hue": 20000, "sat": 160}),
])
async def test_gaming_to_idle_preserves_l2_when_weather_adjusts_the_overnight_rule(
    overnight, description, adjustment,
):
    s = overnight
    s.see_desktop()
    await s.game()
    before = s.lamps["2"].copy()
    s.engine._weather_service = SimpleNamespace(get_cached=lambda: {"description": description})

    await s.idle()

    assert s.engine.activity == "general"
    assert s.lamps["2"] == before
    assert dict(s.writes) == {
        light_id: state | adjustment if light_id != "6" else state
        for light_id, state in OTHER_OFF.items()
    }


@pytest.mark.parametrize("evidence", ["startup", "software_only", "expired", "ambiguous", "conflict"])
async def test_overnight_desk_omission_requires_current_unambiguous_physical_evidence(overnight, evidence):
    s = overnight
    if evidence != "startup":
        await s.game()
    if evidence in {"startup", "conflict"}:
        s.see_desktop()
    if evidence == "expired":
        s.see_desktop(seconds_ago=PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS + 1)
    if evidence == "ambiguous":
        s.see_desktop(detection_source="segmenter")
    if evidence == "conflict":
        s.see_conflict()

    await s.idle()

    if evidence == "conflict":
        # The existing final physical fence rejects disputed mode writes.
        assert s.writes == []
    else:
        assert dict(s.writes) == OTHER_OFF | {"2": {"on": False}}
    if evidence == "startup":
        assert s.engine._idle_entered_at is None


@pytest.mark.parametrize("change", ["expired", "new_desktop", "latitude_aba", "away"])
async def test_queued_legacy_apply_uses_the_original_desk_receipt(overnight, monkeypatch, change):
    s = overnight
    s.see_desktop()
    await s.game()
    captured, release = asyncio.Event(), asyncio.Event()
    original = s.engine._apply_time_based_under_owner

    async def pause_after_capture():
        captured.set()
        await release.wait()
        await original()

    monkeypatch.setattr(s.engine, "_apply_time_based_under_owner", pause_after_capture)
    task = asyncio.create_task(s.idle())
    try:
        await asyncio.wait_for(captured.wait(), timeout=3)
        if change == "expired":
            s.clock.current += timedelta(seconds=PHYSICAL_CONTEXT_OBSERVATION_FRESH_SECONDS + 1)
        elif change == "new_desktop":
            s.clock.current += timedelta(seconds=1)
            s.presence.invalidate_source("desktop")
            s.see_desktop()
        elif change == "latitude_aba":
            s.see_conflict()
            s.presence.invalidate_source("latitude")
        else:
            s.engine.arm_away_suppression("test")
    finally:
        release.set()
        await asyncio.wait_for(task, timeout=3)

    assert s.writes == []
    assert "2" not in s.engine._last_applied_per_light


@pytest.mark.parametrize("owner", ["manual", "transit", "rust", "screen_sync"])
async def test_overnight_omission_keeps_fixture_owners_and_other_targets(overnight, owner):
    s = overnight
    s.see_desktop()
    await s.game()
    protected = {"2"}
    if owner == "manual":
        protected.add("1")
        for light_id in protected:
            s.engine.mark_light_manual(light_id)
    elif owner == "transit":
        protected.add("3")
        for light_id in protected:
            s.engine._transit_light_overrides[light_id] = datetime.now(timezone.utc) + timedelta(minutes=5)
    elif owner == "rust":
        protected.add("4")
        s.engine.register_external_light_owner(SimpleNamespace(
            owned_light_targets=lambda: {light_id: s.lamps[light_id].copy() for light_id in protected},
        ))
    else:
        sync = ScreenSyncService(s.hue, target_light_ids=["2"], transition_boundary=s.engine.lighting_transition_boundary)
        s.engine._screen_sync = sync
        sync.publish_accepted_gaming_state({"2": {"on": True, "bri": 140, "hue": 1000, "sat": 50}})
        await sync.apply_color("2", 140, 30, 50, mode="gaming", period="late_night")
        assert sync.fresh_owned_light_ids() == protected
        s.writes.clear()
    before = {light_id: s.lamps[light_id].copy() for light_id in protected}

    await s.idle()

    assert dict(s.writes) == {light_id: state for light_id, state in OTHER_OFF.items() if light_id not in protected}
    assert {light_id: s.lamps[light_id] for light_id in protected} == before
    if owner == "screen_sync":
        assert sync.fresh_owned_light_ids() == protected


@pytest.mark.parametrize("owner", ["external_off", "away", "sleeping", "dnd", "manual_mode", "scene"])
async def test_overnight_idle_report_respects_stronger_whole_home_owners(overnight, owner):
    s = overnight
    s.see_desktop()
    await s.game()
    engine = s.engine
    reason = "manual_override_held"
    if owner in {"external_off", "away"}:
        for lamp in s.lamps.values():
            lamp["on"] = False
        if owner == "away":
            engine.arm_away_suppression("test")
        else:
            engine._external_off_detected = True
        reason = "external_off_suppressed"
    elif owner == "sleeping":
        engine._current_mode = "sleeping"
        reason = "sleeping_floor"
    elif owner == "dnd":
        engine._dnd._enabled = True
        engine._dnd._expiry = s.clock.current + timedelta(hours=1)
        reason = "dnd_active"
    elif owner == "manual_mode":
        engine._manual_override = True
        engine._override_mode = "gaming"
        engine._override_source = "api:test"
    else:
        period = engine._get_time_period()
        s.hue.wait_for_transition_settle = AsyncMock(return_value=None)
        engine._scene_overrides["idle"] = {period: "overnight_scene"}
        engine._hue_v2.activate_scene = AsyncMock(return_value=True)
    before = {light_id: lamp.copy() for light_id, lamp in s.lamps.items()}

    result = await s.idle()

    if owner == "scene":
        assert all(command != {"on": False} for _, command in s.writes)
        engine._hue_v2.activate_scene.assert_awaited_once_with("overnight_scene")
        s.hue.wait_for_transition_settle.assert_awaited_once_with(set(ALL_LIGHT_IDS))
        assert engine._active_scene_override_key == ("idle", period, "overnight_scene", "bridge")
    else:
        assert s.writes == []
        assert s.lamps == before
        assert result["reason"] == reason
    if owner in {"external_off", "away"}:
        assert engine._external_off_detected is True
        assert engine._away_hold == (owner == "away")
