"""End-to-end Couch Relax checks with real camera/fusion code and in-memory Hue."""

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from time import monotonic
from unittest.mock import AsyncMock

import pytest

from backend.services.camera_service import CameraService
from backend.services.couch_brightness import couch_input, trim_couch_lights
from backend.services.lite_brightness import LiteBrightness, MAX_AGE, SETTLE
from backend.services.presence_fusion import PresenceFusion, PresenceReading
from tests.test_ws_manual_light_guard import soft_latched_bridge


@pytest.fixture
def room(monkeypatch, mock_ws):
    engine, hue, inventory, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    engine._ws_manager = mock_ws
    engine._external_off_detected = False
    engine._enabled = True
    engine._presence_fusion = presence = PresenceFusion()
    engine._transition_boundary.authority.bind_source_gate(presence.physical_source_acceptance_gate)
    camera = CameraService(mock_ws, engine, yolo_authority_adapter=object())
    camera._enabled = camera._yolo_authority_enabled = True
    camera._cap = object()
    camera._last_detection = "present"
    camera._last_detection_source = "yolo"
    camera._last_zone = "couch"
    camera._last_detection_at = datetime.now(timezone.utc)
    engine.set_camera_service(camera)
    reading = PresenceReading("latitude", camera.last_detection_at, True, 0.8, "yolo", "couch")
    presence.on_observation(reading)
    engine._manual_override = True
    engine._override_mode = "relax"
    engine._override_source = "physical_context_relax"
    engine._override_time = camera.last_detection_at
    engine._get_time_period = lambda *args, **kwargs: "evening"
    engine._effect_manager.needs_reconcile = lambda *_: False
    engine._broadcast_mode = AsyncMock()
    meter = LiteBrightness("10.0.0.1", lambda: True)
    meter.enabled = True
    meter._connection = object()
    engine._lite_brightness = meter
    meter._receive(meter._connection, 20)
    meter._receive(meter._connection, 4)
    meter._since = monotonic() - SETTLE - 1
    return engine, camera, meter, inventory, calls, reading


def choose(meter, lux):
    meter._receive(meter._connection, lux)
    meter._since = monotonic() - SETTLE - 1


def scene():
    return {str(i): {"on": i != 4, "bri": 100, "ct": 380} for i in range(1, 7)}


def test_no_new_targets_and_no_camera_or_bedroom_unit_conversion(room):
    engine, camera, meter, _, calls, _ = room
    assert engine._read_fresh_camera_lux() == (None, None)
    assert camera.baseline_lux is None
    original = scene()
    receipts = {}
    adjusted = trim_couch_lights(engine, original, receipts)
    assert set(receipts) == {"1", "3"}
    assert original == scene()
    assert adjusted["1"]["bri"] == adjusted["3"]["bri"] == 110
    for lid in "2456":
        assert adjusted[lid] == original[lid]
    for value, target in [(0, 110), (23, 100), (50, 90)]:
        choose(meter, value)
        assert trim_couch_lights(engine, original, {})["1"]["bri"] == target
    assert calls == [] and camera.baseline_lux is None


def test_per_lamp_bounds_and_no_introduced_color_or_power(room):
    engine, _, meter, *_ = room
    for value in (6, 45):
        choose(meter, value)
        for bri in range(1, 255):
            lamp = {"on": True, "bri": bri, "sat": 15, "hue": 5523}
            adjusted = trim_couch_lights(engine, {"1": lamp}, {})
            level = adjusted["1"]["bri"]
            assert 1 <= level <= 254 and abs(level-bri) <= bri/10
            assert adjusted == {"1": {**lamp, "bri": level}}
    assert trim_couch_lights(engine, {"1": {"bri": 80}}, {}) == {"1": {"bri": 80}}


@pytest.mark.parametrize("block", [
    "sleep", "away", "disabled", "dnd", "manual", "scene", "external", "return",
    "camera_disabled", "camera_paused", "pending", "calibrating", "legacy", "disagree",
    "no_service", "unready", "desk", "bed", "pending_desktop", "not_couch", "future",
    "stale", "assumed", "no_couch", "no_channel", "disconnected", "settling", "stale_lux",
    "explicit", "other_automatic", "no_activity",
])
def test_ambient_support_never_establishes_location_or_overrides_other_owners(room, block):
    engine, camera, meter, _, calls, _ = room
    assert couch_input(engine) is not None
    now = datetime.now(timezone.utc)
    if block == "sleep":
        engine._override_mode = "sleeping"
    elif block == "away":
        engine._away_hold = True
    elif block == "disabled":
        engine.enabled = False
    elif block == "dnd":
        engine.is_dnd_active = lambda: True
    elif block == "manual":
        engine._override_source = "guest"
    elif block == "scene":
        engine._active_scene_override_key = ("a", "b", "c", "d")
    elif block == "external":
        engine._external_off_detected = True
    elif block == "return":
        engine._host_return_hold = True
    elif block == "camera_disabled":
        camera._enabled = False
    elif block == "camera_paused":
        camera._paused = True
    elif block == "pending":
        camera._last_detection = "unknown"
    elif block == "calibrating":
        camera._calibrating = True
    elif block == "legacy":
        camera._yolo_authority_enabled = False
    elif block == "disagree":
        camera._last_detection_at = now + timedelta(seconds=1)
    elif block == "no_service":
        engine.set_camera_service(None)
    elif block == "unready":
        camera._yolo_authority_adapter = None
    elif block in ("desk", "bed", "pending_desktop"):
        pending = block == "pending_desktop"
        engine._presence_fusion.on_observation(PresenceReading(
            "desktop", now, None if pending else True, 0.9,
            "face" if block == "desk" else "pose", None if pending else block,
        ))
    elif block in ("not_couch", "future", "stale", "assumed", "no_couch"):
        engine._presence_fusion.invalidate_source("latitude")
        camera._last_detection_at = now + timedelta(seconds={"future": 1, "stale": -9}.get(block, 0))
        if block != "no_couch":
            engine._presence_fusion.on_observation(PresenceReading(
                "latitude", camera.last_detection_at, True, 0.9,
                "pose" if block == "assumed" else "yolo", None if block == "not_couch" else "couch",
            ))
    elif block == "no_channel":
        engine._lite_brightness = None
    elif block == "disconnected":
        meter._disconnect(meter._connection)
    elif block == "settling":
        meter._receive(meter._connection, 90)
    elif block == "stale_lux":
        meter._received -= MAX_AGE + 1
    elif block == "explicit":
        engine._override_source = "api:owner"
    elif block == "other_automatic":
        engine._override_source = "ambient_relax"
    elif block == "no_activity":
        engine._manual_override = False
    assert couch_input(engine) is None
    assert trim_couch_lights(engine, scene(), {}) is None
    assert not calls


@pytest.mark.parametrize("hold", ["sleep", "masked_sleep", "underlying_sleep", "away", "return"])
async def test_brief_hold_between_polls_cannot_reuse_pre_hold_lux_on_fresh_couch(room, hold):
    engine, camera, meter, inventory, calls, _ = room
    old = meter._connection
    assert couch_input(engine)[0] == 1.10
    if hold == "sleep":
        engine._override_mode = "sleeping"
        engine._override_mode = "relax"
    elif hold == "masked_sleep":
        engine._manual_override = False
        engine._override_mode = "sleeping"
        engine._override_mode = "relax"
        engine._manual_override = True
    elif hold == "underlying_sleep":
        engine._manual_override = False
        engine._current_mode = "sleeping"
        engine._current_mode = "working"
        engine._manual_override = True
    elif hold == "away":
        engine._away_hold = True
        engine._away_hold = False
    else:
        engine._host_return_hold = True
        engine._host_return_hold = False
    assert not calls
    engine._presence_fusion.invalidate_source("latitude")
    camera._last_detection_at = datetime.now(timezone.utc)
    engine._presence_fusion.on_observation(PresenceReading(
        "latitude", camera.last_detection_at, True, 0.8, "yolo", "couch"))
    meter._receive(old, 3)
    assert meter.describe()["lux"] is None
    assert couch_input(engine) is None
    await engine._apply_mode("relax", force_resend=True)
    assert [inventory[lid]["state"]["bri"] for lid in "134"] == [70, 15, 15]


async def test_real_camera_enters_relax_and_uses_meter_on_existing_periodic_tick(room):
    from tests.test_automation_engine import _drive_one_tick

    engine, _, meter, inventory, calls, reading = room
    engine._manual_override = False
    engine._override_mode = engine._override_source = engine._override_time = None
    engine._current_mode = "idle"
    choose(meter, 21)
    await engine.notify_presence_observation(reading)
    assert engine.override_source == "physical_context_relax"
    assert engine.current_mode == "relax"
    baseline = {lid: inventory[lid]["state"]["bri"] for lid in "134"}
    calls.clear()
    choose(meter, 4)
    assert not calls
    await _drive_one_tick(engine)
    assert all(inventory[lid]["state"]["bri"] > baseline[lid] for lid in "134")
    assert {str(lid) for lid, cmd in calls if "bri" in cmd} == set("134")
    calls.clear()
    await _drive_one_tick(engine)
    assert not calls


@pytest.mark.parametrize("value", [0, 20, 85])
async def test_real_composition_and_hue_boundaries(room, value):
    engine, camera, meter, inventory, calls, _ = room
    engine._lite_brightness = None
    await engine._apply_mode("relax", force_resend=True)
    before = deepcopy(inventory)
    assert before["1"]["state"]["bri"] > 0 and before["3"]["state"]["bri"] > 0
    calls.clear()
    engine._lite_brightness = meter
    choose(meter, value)
    await engine._apply_mode("relax")
    assert {str(lid) for lid, cmd in calls if "bri" in cmd} == (set() if value == 20 else set("134"))
    for lid in "123456":
        if lid in "256" or value == 20:
            assert before[lid] == inventory[lid]
        else:
            diff = inventory[lid]["state"]["bri"] - before[lid]["state"]["bri"]
            assert diff > 0 if value == 0 else diff < 0
            assert inventory[lid]["state"]["on"]
    assert inventory["3"]["state"]["bri"] == inventory["4"]["state"]["bri"]
    calls.clear()
    await engine._apply_mode("relax")
    assert not calls  # no new writer or heartbeat rewrite
    assert not camera.get_status()["calibrated"]


@pytest.mark.parametrize("balanced", [False, True])
@pytest.mark.parametrize("revoke", ["desktop", "latitude", "camera", "disabled", "off", "change", "expire"])
async def test_native_hue_acceptance_revalidates_each_light(room, monkeypatch, revoke, balanced):
    engine, camera, meter, _, calls, _ = room
    engine._lite_brightness = None
    if balanced:
        # Even a neutral Lite reading can replace a non-neutral camera curve.
        engine._read_fresh_camera_lux = lambda: (0, 90)
        choose(meter, 20)
    await engine._apply_mode("relax", force_resend=True)
    calls.clear()
    engine._lite_brightness = meter
    ready, release = asyncio.Event(), asyncio.Event()
    original = asyncio.to_thread

    async def gate(fn, *args, **kwargs):
        if fn.__name__ == "guarded_call":
            ready.set()
            await release.wait()
        return await original(fn, *args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", gate)
    job = asyncio.create_task(engine._apply_mode("relax"))
    try:
        await asyncio.wait_for(ready.wait(), 3)
        if revoke == "desktop":
            engine._presence_fusion.on_observation(PresenceReading(
                "desktop", datetime.now(timezone.utc), True, 1, "face", "desk"))
        elif revoke == "latitude":
            engine._presence_fusion.invalidate_source("latitude")
        elif revoke == "camera":
            engine.set_camera_service(None)
            engine.set_camera_service(camera)
        elif revoke == "disabled":
            engine.enabled = False
        elif revoke == "off":
            await meter.close()
        elif revoke == "change":
            choose(meter, 75)
        elif revoke == "expire":
            monkeypatch.setattr("backend.services.lite_brightness.monotonic",
                                lambda: monotonic() + MAX_AGE)
    finally:
        release.set()
        await job
    assert not calls
