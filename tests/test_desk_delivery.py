"""Ordinary Desk media handoff through the HTTP routes and in-memory Hue."""
import asyncio
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.api.routes import automation, camera
from backend.services import lighting_authority
from tests import test_desk_lighting as lighting
from tests import test_desk_monitor as monitor

room = monitor.room
rig = monitor.rig
desk = lighting.desk


@pytest.mark.parametrize("mode", ["gaming", "watching"])
@pytest.mark.parametrize("stage", ["steady", "six", "inventory", "ack"])
async def test_working_to_media_with_continuous_desk(rig, monkeypatch, mode, stage):
    """Two-second camera, 2.5-second color and 15-second process reports."""
    r = rig
    r.app.include_router(camera.router)
    engine = r.engine
    engine._get_time_period = lambda now=None: "evening"
    origin = time.monotonic()
    base = datetime.now(timezone.utc) - timedelta(seconds=45)
    elapsed = -4

    def now():
        return base + timedelta(seconds=elapsed)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now()

    # Only the controller clocks advance. Keep async transport time real.
    monkeypatch.setattr(engine, "_now", now)
    monkeypatch.setattr(automation, "datetime", Clock)
    monkeypatch.setattr(asyncio.get_running_loop(), "time", time.monotonic)
    monkeypatch.setattr(time, "monotonic", lambda: origin + elapsed)
    monkeypatch.setattr(lighting_authority, "_native_monotonic", time.monotonic)
    monkeypatch.setattr(r.v1, "wait_for_transition_settle", AsyncMock())
    monkeypatch.setattr(engine._presence_fusion, "_clock", SimpleNamespace(utc_now=now))

    async def observe():
        response = await r.owner.post("/api/camera/observation", json={
            "source": "desktop", "zone": "desk", "captured_at": now().isoformat(),
            "face_present": True, "detection_source": "face", "face_confidence": .97,
            "posture": "upright",
        })
        assert response.status_code == 200

    async def media():
        if mode == "gaming":
            await monitor._activity(r, mode, foreground_kind="game", game="valheim", foreground="valheim.exe")
        else:
            await monitor._activity(r, mode, foreground_kind="media")

    await observe()
    await monitor._activity(r, "working", foreground_kind="dev")
    elapsed = -2
    await observe()
    command = engine._bedroom_gradient.fixture.last_command
    assert (command["on"], command["ct"], command["bri"]) == (True, 370, 38)

    async def refresh():
        nonlocal elapsed
        if elapsed < 0:
            elapsed = 0
            await observe()

    if stage == "six":
        apply = engine._apply_state

        async def settling(*args, **kwargs):
            result = await apply(*args, **kwargs)
            await refresh()
            return result

        monkeypatch.setattr(engine, "_apply_state", settling)
    elif stage == "inventory":
        r.on_scan = refresh
    elif stage == "ack":
        r.on_write = refresh

    elapsed = -.02
    await media()
    if stage == "steady":
        await refresh()
    assert elapsed == 0
    unsent = stage in {"six", "inventory"}
    assert len(r.calls) == (1 if unsent else 2)
    frame = dict(monitor.SAMPLE, foreground_media=mode == "watching", desk_frame={
        "activity": mode, "bands": [[65, 35, 9], [66, 35, 8], [31, 35, 43], [25, 34, 52], [22, 24, 60]],
    })
    delivered = []
    for tick in range(1, 301):
        elapsed = tick / 10
        if tick % 20 == 0:
            before = len(r.bulbs)
            await observe()
            assert len(r.bulbs) == before
        if tick % 150 == 0:
            await media()
        if tick % 25 == 5:
            before = len(r.calls)
            result = await monitor._send(r, frame)
            delivered.append(result.get("gradient_applied") is True)
            assert all("on" not in payload for _, payload in r.calls[before:])
    assert delivered == [not unsent] + [True] * 11
    assert len([p for _, p in r.calls if p.get("on") == {"on": True}]) == 2
    assert "gradient" in r.calls[-1][1]


@pytest.mark.parametrize("change", [
    "none", "manual_off", "off", "lease", "disabled", "dnd", "equal", "aba", "conflict", "expired",
    "newer", "reply_missing", "reply_error", "reply_rejected", "away", "effect", "scene",
])
async def test_interrupted_activation_needs_fresh_unbroken_authority(desk, change):
    engine, adapter = desk.engine, desk.adapter
    lighting.report(desk, "gaming")

    async def refresh():
        if change != "equal":
            desk.now += timedelta(milliseconds=20)
        lighting.observe(desk)

    attempted = change.startswith("reply")
    if attempted:
        adapter.after_send = refresh
        adapter.ack = {"reply_missing": None, "reply_rejected": False, "reply_error": TimeoutError()}[change]
    else:
        adapter.before_send = refresh
    await desk.apply("gaming")
    adapter.before_send = adapter.after_send = None
    adapter.ack = True
    assert len(adapter.calls) == int(attempted)
    assert lighting.capture(desk) is None

    # The callback for the publication that blocked the send may finish
    # after that rejection. It cannot grant or consume a new decision.
    await engine.notify_presence_observation(engine._physical_context_source_reading("desktop"))
    assert len(adapter.calls) == int(attempted)
    if change == "manual_off":
        await desk.send({"on": False})
        assert desk.manual() and adapter.calls[-1][1]["on"] is False
    elif change == "off":
        engine._external_off_detected = True
    elif change == "away":
        engine._away_hold = True
    elif change == "effect":
        engine._effect_manager._active_name = "candle"
    elif change == "scene":
        engine._active_scene_override_key = "owner"
    elif change == "lease":
        engine.lighting_transition_boundary.authority.invalidate([desk.binding.light_id])
    elif change == "disabled":
        engine._enabled = False
    elif change == "dnd":
        engine.is_dnd_active = lambda: True
    elif change == "aba":
        lighting.observe(desk, None)
    elif change == "conflict":
        lighting.observe(desk, "bed", "latitude")
    elif change == "newer":
        adapter.before_send = refresh
    before = len(adapter.calls)
    for delta in (8 if change == "expired" else 2, 2):
        desk.now += timedelta(seconds=delta)
        lighting.observe(desk)
        await engine.notify_presence_observation(engine._physical_context_source_reading("desktop"))
    assert len(adapter.calls) == before + int(change == "none")
    assert (lighting.capture(desk) is not None) == (change == "none")
