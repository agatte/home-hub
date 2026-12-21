"""Offline Desktop foreground and desk accent contract."""
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pytest
from pydantic import ValidationError

from backend.api.routes.automation import _capture_desk_frame, receive_screen_color, report_activity
from backend.api.schemas.automation import ActivityReport, ScreenColorReport
from backend.services.light_state_calculator import ALL_LIGHT_IDS
from backend.services.pc_agent import screen_sync_agent as agent
from tests.test_bedroom_gradient import Adapter, Binding
from tests import test_screen_sync_route as fixtures

desk_fill_rig = fixtures.desk_fill_rig


@pytest.mark.parametrize("signal", ["true", 1, None, 0, "false"])
def test_desk_frame_requires_an_explicit_boolean(signal):
    data = frame().model_dump()
    data["foreground_media"] = signal
    with pytest.raises(ValidationError):
        ScreenColorReport(**data)


def test_same_window_tab_change_cannot_publish_work_as_video(monkeypatch):
    window = (7, 23, "firefox.exe", 0, 0, 160, 90, "Work document")
    switched = (*window[:-1], "Music - YouTube - Mozilla Firefox")
    monkeypatch.setattr(agent, "_desk_window", lambda: switched)
    monkeypatch.setattr(agent, "_foreground_media_active", lambda: True)
    monkeypatch.setattr(agent, "_MEDIA_SESSION_PROBE", SimpleNamespace(
        browser_playback_status=lambda name, title: "playing",
    ))
    payload = agent._build_color_payload((33, 22, 11), 20, window=window)
    assert payload["foreground_media"] is False
    agent._attach_desk_frame(payload, window, None, None)
    assert "desk_frame" not in payload and "document" not in str(payload)


def frame(mode="watching", **kw):
    return ScreenColorReport(
        r=120, g=52, b=50, foreground_media=mode == "watching",
        desk_frame=dict(activity=mode, bands=[[30, 60, 120], [226, 94, 33]]), **kw,
    )


@pytest.mark.parametrize("bands", [
    [], [[0, 1, 2]], [[2, 3, 4]] * 6, [[0, 1]] * 2,
    *[[[v, 100, 0]] * 2 for v in [False, "0", -1, 256, 42.5]],
])
def test_report_refuses_invalid_colors(bands):
    with pytest.raises(ValidationError):
        ScreenColorReport(r=2, g=3, b=4, desk_frame=dict(activity="gaming", bands=bands))


@pytest.mark.parametrize("case", [
    "game", "video", "changed", "unknown", "small", "other_display", "chat", "blank", "ambiguous",
])
def test_already_captured_window_only(monkeypatch, case):
    arr = np.zeros((90, 160, 3), dtype=np.uint8)
    if case != "blank":
        arr[:45] = [35, 65, 120]
        arr[45:] = [189, 93, 33]
    name = {"chat": "chatgpt.exe", "video": "firefox.exe"}.get(case, "valheim.exe")
    left = 200 if case == "other_display" else 0
    width = 40 if case == "small" else 160
    window = (7, 55, name, left, 0, left + width, 90, "same")
    sct = SimpleNamespace(monitors=[None, dict(left=0, top=0)])
    payload = {"foreground_media": None if case == "ambiguous" else case == "video"}
    monkeypatch.setattr(agent, "get_game_processes", lambda: {"valheim.exe"})
    monkeypatch.setattr(agent, "_desk_window", lambda: None if case == "changed" else window)
    agent._attach_desk_frame(payload, None if case == "unknown" else window, sct, arr)
    if case not in {"game", "video"}:
        assert "desk_frame" not in payload
        return
    report = ScreenColorReport(r=1, g=2, b=3, **payload)
    assert report.desk_frame.activity == ("gaming" if case == "game" else "watching")
    assert report.desk_frame.bands[0] == (35, 65, 120)
    assert report.desk_frame.bands[-1] == (189, 93, 33)
    assert set(payload["desk_frame"]) == {"activity", "bands", "edges"}
    assert payload["desk_frame"]["edges"] == [[112, 79, 76], [112, 79, 76]]
    assert "same" not in str(payload)


@pytest.mark.parametrize("change", ["none", "mode", "engine", "game", "presence", "fresh", "source"])
def test_guard_pins_activity_at_ingress(change):
    context = dict(current_activity="gaming", current_activity_source_key="process:desktop",
                   current_activity_fresh=True)
    engine = SimpleNamespace(current_mode="gaming", current_game=None, get_activity_context=lambda: context,
                             capture_desk_gradient=lambda **args: args)
    state = SimpleNamespace(automation=engine, presence=object())
    result = _capture_desk_frame(state, engine, state.presence, frame("gaming"), "gaming", None, time.monotonic())
    assert result["foreground"] and result["bands"] == ((30, 60, 120), (226, 94, 33))
    if change == "mode":
        engine.current_mode = "working"
    if change == "game":
        engine.current_game = "rust"
    if change == "engine":
        state.automation = None
    if change == "presence":
        state.presence = object()
    if change == "fresh":
        context["current_activity_fresh"] = False
    if change == "source":
        context["current_activity_source_key"] = "process:latitude"
    assert result["context_valid"]() is (change == "none")


@pytest.mark.asyncio
@pytest.mark.parametrize("period", ["night", "late_night"])
@pytest.mark.parametrize("manual", [None, "2", "5"])
async def test_linked_desk_keeps_both_supporting_lamps_steady(desk_fill_rig, period, manual):
    req, engine, sync, presence, hue = desk_fill_rig
    engine._get_time_period = lambda now=None: period
    binding = Binding()
    engine.bind_bedroom_gradient(binding, Adapter(binding))
    if manual:
        engine.manual_light_overrides[manual] = datetime.now(timezone.utc)
    await receive_screen_color(frame(), req)
    if manual:
        assert manual not in hue.lights_touched()
    for lid in {"2", "5"} - {manual}:
        target = hue.last_for(lid)
        assert "ct" in target and "sat" not in target and "hue" not in target
        assert target["bri"] <= sync.get_cap("watching", lid, "desk", None, period)
    count = len(hue.calls)
    await receive_screen_color(ScreenColorReport(r=2, g=248, b=20, foreground_media=True), req)
    assert len(hue.calls) == count
    presence.invalidate_source("desktop")
    assert not sync.fresh_owned_light_ids()


@pytest.mark.asyncio
@pytest.mark.parametrize("change_weather", [False, True], ids=["first", "recompose"])
@pytest.mark.parametrize("schedule,shade", [("weekday", 253), ("weekend", 231)])
async def test_day_gaming_publication_keeps_independent_desk_activation(
    desk_fill_rig, change_weather, schedule, shade,
):
    req, engine, sync, _, hue = desk_fill_rig
    engine._gaming_schedule_type = lambda now: schedule
    engine._get_time_period = lambda now=None: "day"
    hue.connected = True
    engine._manual_override = False
    engine._override_mode = None
    engine._current_mode = "working"
    engine._effect_manager._startup_observation_pending = False
    binding = Binding()
    adapter = Adapter(binding)
    engine.bind_bedroom_gradient(binding, adapter)
    report = ActivityReport(mode="gaming", source="process", factors=[{"key": "device", "value": "desktop"}])
    try:
        if change_weather:
            # Start with an acknowledged quiet lamp before the ordinary
            # targets change. No previous frame or preseeded replay cache.
            await report_activity(report, req)
            await report_activity(report, req)
            assert adapter.reading["on"] and adapter.reading["bri"] == 30
        engine._get_current_weather_condition = lambda: "clouds"
        assert (await report_activity(report, req))["accepted_mode"] == "gaming"
        assert [hue.last_for(lid)["bri"] for lid in ("2", "5")] == [shade, 56]
        assert len(adapter.calls) == 1
        assert adapter.reading["on"] and adapter.reading["bri"] == 30
        result = await receive_screen_color(frame("gaming"), req)
        assert result.get("gradient_applied") is True
        assert len(adapter.calls) == 2
        command = adapter.calls[-1][1]
        assert "on" not in command and 89 <= command["bri"] <= 140
        assert [hue.last_for(lid)["bri"] for lid in ("2", "5")] == [shade, 56]
    finally:
        await engine.close()


@pytest.mark.asyncio
async def test_gaming_publication_still_revokes_all_ordinary_and_room_leases(desk_fill_rig):
    _, engine, sync, _, _ = desk_fill_rig
    boundary = engine.lighting_transition_boundary
    authority = boundary.authority
    scopes = [None, *([lid] for lid in ALL_LIGHT_IDS)]
    try:
        async with boundary.serialized():
            leases = [authority.issue("test", ids, intent_only=intent)
                      for ids in scopes for intent in (True, False)]
            assert all(authority.valid(lease) for lease in leases)
            sync.publish_accepted_gaming_state(fixtures.resolve_activity_state("gaming", "day"))
            assert not any(authority.valid(lease) for lease in leases)
    finally:
        await engine.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["watching", "gaming"])
async def test_monitor_report_to_linked_gradient(desk_fill_rig, mode):
    req, engine, sync, presence, hue = desk_fill_rig
    engine._get_time_period = lambda now=None: "night"
    hue.connected = True
    engine._manual_override = False
    engine._override_mode = None
    engine._current_mode = mode
    engine._mode_source = "process"
    engine._mode_source_key = "process:desktop"
    engine._last_mode_source_report_at["process:desktop"] = datetime.now(timezone.utc)
    engine._effect_manager._startup_observation_pending = False
    if mode == "gaming":
        sync.publish_accepted_gaming_state(fixtures.resolve_activity_state("gaming", "night"))
    binding = Binding(max_points=5)
    adapter = Adapter(binding)
    engine.bind_bedroom_gradient(binding, adapter)
    try:
        device = [{"key": "device", "value": "desktop"}]
        engine._record_process_semantic("working", device)
        await receive_screen_color(frame(mode), req)
        assert not adapter.calls
        engine._record_process_semantic(mode, device)
        await receive_screen_color(frame(mode), req)
        assert not adapter.calls  # A frame cannot preempt initial Desk activation.
        await engine._apply_mode(mode, force_resend=True)
        assert adapter.calls[-1][1].get("on") is True
        start = len(adapter.calls)
        result = await receive_screen_color(frame(mode), req)
        assert result.get("gradient_applied") is True, result
        assert len(adapter.calls) == start + 1
        command = adapter.calls[-1][1]
        assert "on" not in command and 30 <= command["bri"] <= 56
        lower, upper = [bytes.fromhex(c[1:]) for c in command["gradient"]]
        assert lower[0] > lower[2] and upper[2] > upper[0]
        for lid in ("2", "5"):
            assert "ct" in hue.last_for(lid)
        await receive_screen_color(ScreenColorReport(r=30, g=0, b=220, foreground_media=False), req)
        assert len(adapter.calls) == start + 1
    finally:
        await engine.close()
