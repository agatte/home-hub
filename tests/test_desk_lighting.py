"""Desk composition and the linked native lamp, entirely in memory."""
import asyncio
import time
from dataclasses import replace
from datetime import timedelta, timezone

import pytest

from backend.services.automation_constants import SCREEN_SYNC_FRESH_SECONDS
from backend.services.automation_engine import ProcessSemanticEvidence
from backend.services.bedroom_gradient import _media_bounds, _palette, ambient_state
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
@pytest.mark.parametrize("hour,ceiling,low,high", [
    (14, 38, 89, 140), (19, 38, 51, 89), (21, 30, 30, 56), (23, 22, 20, 38),
])
async def test_qualified_desk_power_then_color_only(desk, mode, hour, ceiling, low, high):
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
    expected = ("#D15915", "#8C2B12", "#2D15D2") if mode == "gaming" else ("#D16629", "#8C3822", "#4B37D2")
    assert color["gradient"] == expected
    if mode == "gaming":
        low, high = {14: (107, 140), 19: (81, 114)}.get(hour, (low, high))
    assert low <= color["bri"] <= high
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


@pytest.mark.parametrize("mode", ["gaming", "watching"])
@pytest.mark.parametrize("stage", ["queued", "before_send", "after_send"])
async def test_later_desk_confirmation_keeps_only_the_current_frame(desk, stage, mode):
    report(desk, mode)
    await desk.apply(mode)
    role = desk.engine._bedroom_gradient
    stamp = time.monotonic()
    submit = capture(desk, accepted_at=stamp)

    async def refresh():
        desk.now += timedelta(milliseconds=20)
        observe(desk)

    if stage == "queued":
        await refresh()
    else:
        setattr(desk.adapter, stage, refresh)
    assert await submit()
    assert not await submit()
    assert len(desk.adapter.calls) == 2
    assert "on" not in desk.adapter.calls[-1][1]
    assert role._desk.frame_at == stamp and role._desk.activated


@pytest.mark.parametrize("change", [
    "equal", "unknown", "negative", "bed", "invalidation", "conflict", "conflict_cleared",
    "twice", "wrong_source", "future", "expired", "manual", "owner", "pause", "mode",
])
@pytest.mark.parametrize("late", [False, True])
async def test_pending_frame_cannot_cross_a_break_in_desk_confirmation(desk, change, late):
    report(desk, "gaming")
    await desk.apply("gaming")
    engine = desk.engine
    fusion = engine._presence_fusion
    role = engine._bedroom_gradient
    prior = role.fixture.last_command
    submit = capture(desk)

    async def change_desk():
        if change == "negative":
            observe(desk, None)
        elif change == "bed":
            observe(desk, "bed")
        elif change == "invalidation":
            fusion.invalidate_source("desktop")
        elif change == "unknown":
            fusion.on_observation(PresenceReading("desktop", desk.now.astimezone(timezone.utc)))
        elif change in {"conflict", "conflict_cleared"}:
            observe(desk, "couch", "latitude")
            if change == "conflict_cleared":
                fusion.invalidate_source("latitude")
        elif change == "twice":
            desk.now += timedelta(milliseconds=10)
            observe(desk)
        elif change == "expired":
            desk.now += timedelta(seconds=8)
        if change != "equal":
            desk.now += timedelta(milliseconds=20)
        if change in {"wrong_source", "future"}:
            fusion.on_observation(PresenceReading(
                "desktop", desk.now.astimezone(timezone.utc) + timedelta(seconds=3 if change == "future" else 0),
                zone="desk", face_present=True,
                detection_source="pose" if change == "wrong_source" else "face",
            ))
        else:
            observe(desk)
        if change == "manual":
            role.fixture.mark_manual(acknowledged_owner_manual=True)
        elif change == "owner":
            engine.lighting_transition_boundary.authority.invalidate([desk.binding.light_id])
        elif change == "pause":
            capture(desk, foreground=False, bands=None)
        elif change == "mode":
            engine._current_mode = "watching"

    if late:
        desk.adapter.after_send = change_desk
    else:
        desk.adapter.before_send = change_desk
    assert not await submit()
    assert not await submit()
    assert len(desk.adapter.calls) == 1 + int(late)
    assert role.fixture.last_command is (None if late or change == "manual" else prior)


@pytest.mark.parametrize("boundary", ["desk", "semantic", "frame", "second_publication"])
@pytest.mark.parametrize("late", [False, True])
async def test_frame_refresh_cannot_extend_raw_acceptance(desk, monkeypatch, boundary, late):
    from backend.services import lighting_authority as authority

    report(desk, "watching")
    await desk.apply("watching")
    origin = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: origin)
    monkeypatch.setattr(authority, "_native_monotonic", lambda: origin)
    accepted_at = origin
    if boundary == "desk":
        desk.now += timedelta(seconds=7.95)
    elif boundary == "semantic":
        report(desk, "watching", age=299.95)
    elif boundary == "frame":
        accepted_at -= SCREEN_SYNC_FRESH_SECONDS - .05
    submit = capture(desk, accepted_at=accepted_at)

    async def refresh():
        desk.now += timedelta(milliseconds=20)
        observe(desk)

    original = authority.DeskAcceptanceGuard.commit

    def commit(guard, *args):
        # Cross after the last loop validator. The raw receipt is still bound
        # to the first deadline and to the exact confirmation it reviewed.
        if boundary == "second_publication":
            if late:
                desk.now += timedelta(milliseconds=1)
                observe(desk)
        else:
            elapsed = .051 if late else .049
            monkeypatch.setattr(authority, "_native_monotonic", lambda: origin + elapsed)
        return original(guard, *args)

    monkeypatch.setattr(authority.DeskAcceptanceGuard, "commit", commit)
    desk.adapter.before_send = refresh
    assert await submit() is not late
    assert len(desk.adapter.calls) == (1 if late else 2)


@pytest.mark.parametrize("mode", ["gaming", "watching"])
async def test_continuous_desk_samples_do_not_drop_to_static_after_eight_seconds(desk, monkeypatch, mode):
    report(desk, mode)
    role = desk.engine._bedroom_gradient
    base = desk.now
    origin = time.monotonic()
    t = 0
    monkeypatch.setattr(time, "monotonic", lambda: origin + t)
    await desk.apply(mode)
    assert await capture(desk)()

    async def refresh():
        desk.now += timedelta(milliseconds=20)
        observe(desk)

    for t in (2.6, 5.2, 7.8):
        desk.now = base + timedelta(seconds=t)
        observe(desk)
        desk.adapter.before_send = refresh
        submit = capture(desk, bands=((35, 55, 95), (70, 65, 15)))
        assert await submit()
        assert role._desk.frame_at == origin + t
    desk.adapter.before_send = None
    last = role.fixture.last_command
    count = len(desk.adapter.calls)
    t = 8.2
    desk.now = base + timedelta(seconds=t)
    observe(desk)
    await role._settle_desk()
    assert len(desk.adapter.calls) == count
    assert role.fixture.last_command is last and last["bri"] > 30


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
    dark = _palette(bands, capacity, (20, 38), {})
    assert len(dark["gradient"]) == min(count, capacity)
    assert dark["gradient"][0] == "#%02X283C" % (20 * count)
    assert dark["gradient"][-1] == "#14283C"
    bright = _palette(((255, 255, 255),) * count, capacity, (20, 38), dark)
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
    assert desk.adapter.calls[-1][1]["transitiontime"] >= 15
    if result == "success":
        assert role._desk.frame_at is None and role._desk.activated
        assert len(wakes) == 1 and wakes[0] > 0
    elif result == "late":
        assert role._desk is not None and role._desk.release_only and role._desk.frame_at is None
        assert role.fixture.last_command is None
    else:
        assert not wakes and role._desk is None
        assert role.fixture.last_command is None
    await role._settle_desk()
    assert len(desk.adapter.calls) == 3


@pytest.mark.parametrize("change", ["desk", "bed", "lost", "disabled", "dnd", "new_owner", "manual_off"])
async def test_confirmed_quiet_gaming_can_resume_only_from_prior_desk_activation(desk, change):
    desk.now = desk.now.replace(hour=14)
    observe(desk)
    report(desk, "gaming")
    await desk.apply("gaming")
    assert await capture(desk)()
    engine = desk.engine
    role = engine._bedroom_gradient
    expired = time.monotonic() - SCREEN_SYNC_FRESH_SECONDS
    role._desk = replace(role._desk, frame_at=expired)
    role.fixture.attempt_at = expired
    prior = role._desk

    async def during_handback():
        observe(desk, {"bed": "bed", "lost": None}.get(change, "desk"))
        if change == "disabled":
            engine._enabled = False
        elif change == "dnd":
            engine.is_dnd_active = lambda: True
        elif change == "new_owner":
            engine.lighting_transition_boundary.authority.invalidate([desk.binding.light_id])

    desk.adapter.after_send = during_handback
    await role._settle_desk()
    desk.adapter.after_send = None
    assert len(desk.adapter.calls) == 3
    assert desk.adapter.reading["bri"] == 30
    assert role.fixture.last_command is None
    if change == "manual_off":
        assert (await desk.send({"on": False})).status == "acknowledged"
        assert not desk.adapter.reading["on"]
    await role._settle_desk()
    assert len(desk.adapter.calls) == 3 + (change == "manual_off")
    if change == "desk":
        assert role._desk.lease is prior.lease and role._desk.activated
        assert await capture(desk)()
        command = desk.adapter.calls[-1][1]
        assert "on" not in command and 89 <= command["bri"] <= 140
    else:
        assert role._receipt(role.fixture, release=True) is None
        assert capture(desk) is None


@pytest.mark.parametrize("mode", ["gaming", "watching"])
@pytest.mark.parametrize("stage", ["before", "after"])
@pytest.mark.parametrize("ack", [False, None, True])
async def test_activation_requires_current_confirmed_static_on(desk, mode, stage, ack):
    report(desk, mode)
    adapter = desk.adapter
    adapter.ack = ack

    async def refresh():
        observe(desk)

    if stage == "before":
        adapter.before_send = refresh
    else:
        adapter.after_send = refresh
    await desk.apply(mode)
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


@pytest.mark.parametrize("period,low,high", [
    ("day", 89, 140), ("evening", 51, 89), ("night", 30, 56), ("late_night", 20, 38),
])
@pytest.mark.parametrize("mode", ["gaming", "watching"])
def test_media_bounds_respect_dimming_and_dark_scenes(period, low, high, mode):
    if period == "day" and mode == "gaming":
        low = 107
    elif period == "evening" and mode == "gaming":
        low, high = 81, 114
    bounds = _media_bounds(period, 1, mode=mode)
    assert bounds == (low, high) == _media_bounds(period, 1.5, mode=mode)
    assert _media_bounds(period, .5, mode=mode) == (round(low / 2), round(high / 2))
    for channel, expected in [(0, low), (255, high)]:
        bands = ((channel,) * 3,) * 5
        state = _palette(bands, 5, bounds, {})
        assert state["bri"] == expected
        assert "on" not in state
        # Deduplication may not retain an out-of-range prior level.
        stale = dict(state, bri=expected + (1 if channel else -1))
        assert _palette(bands, 5, bounds, stale) == state


@pytest.mark.parametrize("mode,hour,shade,glass", [
    ("gaming", 10, 210, 56), ("gaming", 18, 178, 46),
    ("gaming", 22, 105, 34), ("gaming", 1, 80, 22),
    ("watching", 10, 160, 70), ("watching", 18, 110, 15),
    ("watching", 22, 90, 12), ("watching", 1, 70, 12),
])
async def test_sunday_desk_support_through_dark_frame(desk, mode, hour, shade, glass):
    desk.now = desk.now.replace(day=20, hour=hour)
    observe(desk)
    report(desk, mode)
    await desk.apply(mode)
    assert await capture(desk, bands=((0, 0, 0),) * 3)()
    state = desk.engine._last_applied_per_light
    assert (state["2"]["bri"], state["5"]["bri"]) == (shade, glass)


def test_gaming_color_gain_by_band_preserves_dimmer_and_smoothing():
    bands = ((160, 120, 200), (100, 150, 200), (100, 200, 150), (200, 150, 100))
    video = _palette(bands, 5, (81, 114), {})
    game = _palette(bands, 5, (81, 114), {}, gaming=True)
    assert game["gradient"] == ("#C88E55", "#3CC882", "#3C82C8", "#8C50C8")
    assert game["bri"] == video["bri"]
    assert _palette(bands, 5, (81, 114), game, gaming=True) == game
    fade = _palette(bands[::-1], 5, (81, 114), game, gaming=True)
    for old, new in zip(game["gradient"], fade["gradient"]):
        assert max(abs(a - b) for a, b in zip(bytes.fromhex(old[1:]), bytes.fromhex(new[1:]))) <= 56


def test_gaming_color_leaves_neutrals_vivid_and_near_black_alone():
    bands = ((255, 255, 255), (205, 211, 225), (0, 0, 255), (8, 17, 0), (24, 28, 21))
    assert _palette(bands, 5, (81, 114), {}, gaming=True) == _palette(bands, 5, (81, 114), {})
