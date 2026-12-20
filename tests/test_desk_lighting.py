"""Desk composition and the linked native lamp, entirely in memory."""
import asyncio
import time
from dataclasses import replace
from datetime import timedelta, timezone

import pytest

from backend.services.automation_constants import SCREEN_SYNC_FRESH_SECONDS
from backend.services.automation_engine import ProcessSemanticEvidence
from backend.services.bedroom_gradient import _palette, ambient_state
from backend.services.light_state_calculator import (
    ACTIVITY_LIGHT_STATES,
    ALL_LIGHT_IDS,
    GAME_LIGHT_PROFILES,
)
from backend.services.presence_fusion import PresenceFusion, PresenceReading
from tests.test_bedroom_gradient import Room

SUNSET = ((75, 55, 210), (140, 56, 34), (209, 102, 41))


def observe(room, zone="desk", source="desktop"):
    room.engine._presence_fusion.on_observation(PresenceReading(
        source, room.now.astimezone(timezone.utc), face_present=zone is not None,
        face_confidence=.99, zone=zone, detection_source="face" if zone else None,
    ))


def report(room, mode, *, age=0):
    engine = room.engine
    engine._mode_source = "process"
    engine._mode_source_key = "process:desktop"
    stamp = room.now - timedelta(seconds=age)
    engine._last_mode_source_report_at["process:desktop"] = stamp
    engine._last_process_semantic_by_device["desktop"] = ProcessSemanticEvidence(
        mode, mode, None, 0, None, None, None, "process", "desktop", stamp,
    )


def capture(room, **kwargs):
    options = dict(
        source="desktop", mode=room.engine.current_mode, bands=SUNSET,
        foreground=True, accepted_at=time.monotonic(), context_valid=lambda: room.valid,
    )
    return room.engine.capture_desk_gradient(**(options | kwargs))


@pytest.fixture
async def desk():
    room = Room()
    engine = room.engine
    fusion = engine._presence_fusion = PresenceFusion(clock=engine._overrides._clock)
    engine.lighting_transition_boundary.authority.bind_source_gate(fusion.physical_source_acceptance_gate)
    observe(room)
    try:
        yield room
    finally:
        await engine.close()


@pytest.mark.parametrize("mode", ["working", "gaming", "watching"])
@pytest.mark.parametrize("hour,ceiling", [(14, 38), (19, 38), (21, 30), (23, 22)])
async def test_qualified_desk_power_then_color_only(desk, mode, hour, ceiling):
    desk.now = desk.now.replace(hour=hour)
    observe(desk)
    report(desk, mode)
    await desk.apply(mode)
    start = desk.adapter.calls[-1][1]
    assert start["on"] and 0 < start["bri"] <= ceiling
    if mode == "working":
        assert start["bri"] == ceiling and start["ct"] >= 333
        assert capture(desk) is None
        return
    before = desk.engine._last_applied_per_light.copy()
    frame = capture(desk)
    assert await frame() and not await frame()
    assert len(desk.adapter.calls) == 2
    lamp, color, _ = desk.adapter.calls[-1]
    assert lamp is desk.binding and "on" not in color
    assert color["gradient"] == ("#D16629", "#8C3822", "#4B37D2")
    assert 1 <= color["bri"] <= ceiling
    assert before == desk.engine._last_applied_per_light
    assert desk.binding.light_id not in ALL_LIGHT_IDS
    assert capture(desk) is None  # No rapid second submission.
    await desk.engine._apply_mode(mode)
    assert len(desk.adapter.calls) == 2


@pytest.mark.parametrize("reason", ["absent", "bed", "couch", "face_old", "stale", "working", "latitude"])
async def test_no_projector_light_without_desktop_intent_and_physical_desk(desk, reason):
    report(desk, "watching")
    if reason == "absent":
        observe(desk, None)
    elif reason == "bed":
        observe(desk, "bed")
    elif reason == "couch":
        observe(desk, "couch", "latitude")
    elif reason == "face_old":
        desk.now += timedelta(seconds=8.001)
    elif reason == "stale":
        report(desk, "watching", age=300.001)
    elif reason == "working":
        report(desk, "working")
    else:
        desk.engine._mode_source_key = "process:latitude"
    await desk.apply("watching")
    assert not any(cmd.get("on") for _, cmd, _ in desk.adapter.calls)
    assert capture(desk) is None


@pytest.mark.parametrize("change", [
    "newer", "lost", "aba", "stale", "semantic", "mode", "manual", "unlinked",
    "external", "source", "disabled", "dnd", "sleep", "scene", "effect", "away",
])
async def test_queued_or_native_dispatch_cannot_borrow_new_permission(desk, change):
    report(desk, "watching")
    await desk.apply("watching")
    engine, adapter = desk.engine, desk.adapter
    frame = capture(desk)
    assert frame is not None
    old = engine._bedroom_gradient.fixture.last_command
    if change == "manual":
        assert (await desk.send({"on": False})).status == "acknowledged"
        assert not await frame() and desk.manual() and not adapter.reading["on"]
        return

    async def veto():
        if change == "newer":
            assert capture(desk, foreground=False, bands=None) is None
        elif change in {"lost", "aba"}:
            observe(desk, "bed")
            if change == "aba":
                observe(desk)
        elif change == "stale":
            desk.now += timedelta(seconds=8.001)
        elif change == "semantic":
            report(desk, "working")
        elif change in {"mode", "sleep"}:
            engine._current_mode = "working" if change == "mode" else "sleeping"
        elif change == "unlinked":
            engine.bind_bedroom_gradient(None, None)
            engine.bind_bedroom_gradient(desk.binding, adapter)
        elif change == "external":
            engine._external_off_detected = True
        elif change == "disabled":
            engine._enabled = False
        elif change == "dnd":
            engine.is_dnd_active = lambda: True
        elif change == "away":
            engine._away_hold = True
        elif change == "effect":
            engine._effect_manager._active_name = "candle"
        elif change == "scene":
            engine._active_scene_override_key = "owner"
        else:
            desk.valid = False

    adapter.before_send = veto
    assert not await frame()
    assert len(adapter.calls) == 1
    if change in {"lost", "aba", "newer", "stale", "semantic", "source"}:
        assert engine._bedroom_gradient.fixture.last_command is old


@pytest.mark.parametrize("late", [True, False])
@pytest.mark.parametrize("handoff", ["alt-tab", "refresh", "bed"])
async def test_rejected_frame_preserves_exact_release_not_color(desk, late, handoff):
    report(desk, "watching")
    await desk.apply("watching")
    role = desk.engine._bedroom_gradient
    prior = role.fixture.last_command

    async def change():
        if handoff == "alt-tab":
            capture(desk, foreground=False, bands=None)
        else:
            observe(desk, "desk" if handoff == "refresh" else "bed")

    if late:
        desk.adapter.after_send = change
    else:
        desk.adapter.before_send = change
    assert not await capture(desk)()
    desk.adapter.before_send = desk.adapter.after_send = None
    assert len(desk.adapter.calls) == 1 + int(late)
    assert role.fixture.last_command is (None if late else prior)
    observe(desk, "bed")
    await role._settle_desk()
    assert desk.adapter.calls[-1][1] == ambient_state("watching", "evening", 1)
    await role._settle_desk()
    assert len(desk.adapter.calls) == 2 + int(late)


@pytest.mark.parametrize("count", range(2, 6))
@pytest.mark.parametrize("capacity", range(2, 6))
def test_fit_to_reported_stops_and_soften_bright_flashes(count, capacity):
    bands = tuple((20 * i, 40, 60) for i in range(1, count + 1))
    dark = _palette(bands, capacity, 38, {})
    assert len(dark["gradient"]) == min(count, capacity)
    assert dark["gradient"][0] == "#%02X283C" % (20 * count)
    assert dark["gradient"][-1] == "#14283C"
    bright = _palette(((255, 255, 255),) * count, capacity, 38, dark)
    assert bright["bri"] - dark["bri"] <= 4
    assert "on" not in bright and 0 < bright["transitiontime"] < 20
    for old, new in zip(dark["gradient"], bright["gradient"]):
        assert max(abs(a - b) for a, b in zip(bytes.fromhex(old[1:]), bytes.fromhex(new[1:]))) <= 56


@pytest.mark.parametrize("period", ["night", "late_night"])
def test_generic_gaming_is_steady_and_rust_remains_game_specific(period):
    state = ACTIVITY_LIGHT_STATES["gaming"][period]
    assert 333 <= state["2"]["ct"] < state["5"]["ct"] <= 500
    assert state["2"]["bri"] >= 3 * state["5"]["bri"]
    assert set(state["2"]) == set(state["5"]) == {"on", "bri", "ct"}
    assert "hue" in GAME_LIGHT_PROFILES["rust"][period]["2"]


@pytest.mark.parametrize("mode", ["gaming", "watching"])
@pytest.mark.parametrize("timing", ["before", "during"])
async def test_early_monitor_frame_cannot_cancel_static_activation(desk, mode, timing):
    report(desk, mode)
    observe(desk, "bed")
    await desk.apply(mode)
    if mode == "watching":
        assert not desk.adapter.reading["on"]
    observe(desk)
    engine = desk.engine
    if timing == "before":
        assert capture(desk) is None
        await engine.notify_camera_commit()
    else:
        entered, resume = asyncio.Event(), asyncio.Event()
        apply = engine._apply_state

        async def paused(*args, **kwargs):
            entered.set()
            await resume.wait()
            return await apply(*args, **kwargs)

        engine._apply_state = paused
        task = asyncio.create_task(engine.notify_camera_commit())
        try:
            await asyncio.wait_for(entered.wait(), 2)
            assert capture(desk) is None
        finally:
            resume.set()
            await task
    assert desk.adapter.reading["on"]
    assert await capture(desk)()
    assert "on" not in desk.adapter.calls[-1][1]


@pytest.mark.parametrize("mode", ["gaming", "watching"])
@pytest.mark.parametrize("result", ["missing", "timeout", "failed", "late", "success"])
async def test_expired_color_hands_back_at_most_once(desk, monkeypatch, mode, result):
    report(desk, mode)
    await desk.apply(mode)
    assert await capture(desk)()
    role = desk.engine._bedroom_gradient
    role._desk = replace(role._desk, frame_at=time.monotonic() - SCREEN_SYNC_FRESH_SECONDS)
    wakes = []
    monkeypatch.setattr(role, "_arm", wakes.append)
    if result == "late":
        async def refresh():
            observe(desk)
        desk.adapter.after_send = refresh
    else:
        desk.adapter.ack = {"missing": None, "failed": False, "timeout": TimeoutError(),
                            "success": True}[result]

    await role._settle_desk()
    assert len(desk.adapter.calls) == 3
    assert "on" not in desk.adapter.calls[-1][1]
    assert desk.adapter.calls[-1][1]["bri"] <= desk.adapter.calls[-2][1]["bri"]
    if result == "success":
        assert role._desk.frame_at is None and role._desk.activated
        assert len(wakes) == 1 and wakes[0] > 0
    elif mode == "watching" and result == "late":
        assert role._desk.release_only and role._desk.frame_at is None
        assert role.fixture.last_command is None
    else:
        assert not wakes and role._desk is None
        assert role.fixture.last_command is None
    await role._settle_desk()
    assert len(desk.adapter.calls) == 3


@pytest.mark.parametrize("stage", ["before", "after"])
@pytest.mark.parametrize("ack", [False, None, True])
async def test_activation_requires_current_confirmed_static_on(desk, stage, ack):
    report(desk, "watching")
    adapter = desk.adapter
    adapter.ack = ack

    async def refresh():
        observe(desk)

    if stage == "before":
        adapter.before_send = refresh
    else:
        adapter.after_send = refresh
    await desk.apply("watching")
    assert capture(desk) is None
    adapter.ack = True
    adapter.before_send = adapter.after_send = None
    await desk.engine.notify_camera_commit()
    assert await capture(desk)()


async def test_manual_off_stops_desk_activation_and_release(desk):
    report(desk, "watching")
    await desk.apply("watching")
    assert await capture(desk)()
    assert (await desk.send({"on": False})).status == "acknowledged"
    observed = len(desk.adapter.calls)
    observe(desk, "bed")
    await desk.engine._bedroom_gradient._settle_desk()
    observe(desk)
    await desk.engine.notify_camera_commit()
    assert capture(desk) is None
    assert desk.manual() and not desk.adapter.reading["on"] and len(desk.adapter.calls) == observed


async def test_replacing_binding_also_revokes_prior_desk_activation(desk):
    report(desk, "watching")
    await desk.apply("watching")
    frame = capture(desk)
    desk.engine.bind_bedroom_gradient(None, None)
    desk.engine.bind_bedroom_gradient(desk.binding, desk.adapter)
    assert not await frame() and capture(desk) is None
    assert len(desk.adapter.calls) == 1
    await desk.engine.notify_camera_commit()
    assert await capture(desk)()


@pytest.mark.parametrize("move", ["bed", "desk", "lost"])
async def test_confirmed_handback_keeps_only_the_projector_off(desk, move):
    report(desk, "watching")
    await desk.apply("watching")
    assert await capture(desk)()
    role = desk.engine._bedroom_gradient
    role._desk = replace(role._desk, frame_at=time.monotonic() - SCREEN_SYNC_FRESH_SECONDS)
    dark = asyncio.Event()

    async def in_flight():
        desk.adapter.after_send = went_dark
        observe(desk, {"lost": None}.get(move, move))
        role.check_position()

    async def went_dark():
        if desk.adapter.calls[-1][1].get("on") is False:
            dark.set()

    desk.adapter.after_send = in_flight
    await role._settle_desk()
    if move == "desk":
        # Same-position refresh at ACK must not grant a second CT write.
        await desk.engine.notify_camera_commit()
        assert len(desk.adapter.calls) == 3
        observe(desk, "bed")
        role.check_position()
    await desk.engine.notify_camera_commit()
    await asyncio.wait_for(dark.wait(), 2)
    await role._settle_desk()
    assert len(desk.adapter.calls) == 4
    assert desk.adapter.calls[-1][1] == ambient_state("watching", "evening", 1)
    assert not desk.adapter.reading["on"]


@pytest.mark.parametrize("owner", ["manual", "replace", "disabled", "protected", "mode"])
async def test_stale_handback_cannot_dark_new_owner(desk, owner):
    report(desk, "watching")
    await desk.apply("watching")
    assert await capture(desk)()
    engine = desk.engine
    role = engine._bedroom_gradient
    role._desk = replace(role._desk, frame_at=time.monotonic() - SCREEN_SYNC_FRESH_SECONDS)

    async def changed():
        observe(desk)

    desk.adapter.after_send = changed
    await role._settle_desk()
    desk.adapter.after_send = None
    retired = role._desk
    assert retired is not None and retired.release_only and retired.frame_at is None
    if owner == "manual":
        assert (await desk.send({"on": True, "bri": 24})).status == "acknowledged"
    elif owner == "replace":
        engine.bind_bedroom_gradient(None, None)
        engine.bind_bedroom_gradient(desk.binding, desk.adapter)
    elif owner == "disabled":
        engine._enabled = False
    elif owner == "protected":
        engine.is_dnd_active = lambda: True
    else:
        engine._current_mode = "gaming"
    observed = len(desk.adapter.calls)
    observe(desk, "bed")
    await role._settle_desk(retired)
    assert len(desk.adapter.calls) == observed and desk.adapter.reading["on"]
