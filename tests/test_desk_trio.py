"""Foreground composition through the real route and in-memory lamp adapters."""
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from backend.api.routes.automation import receive_screen_color
from backend.api.schemas.automation import ScreenColorReport
from backend.services.bedroom_gradient import _accent_bounds, _media_bounds
from backend.services.hue_gradient import clip_payload
from tests import test_hue_gradient as gradient_fixtures
from tests.test_bedroom_gradient import Adapter, Binding
from tests import test_screen_sync_route as fixtures

desk_fill_rig = fixtures.desk_fill_rig
clip_light = gradient_fixtures.light
FIRE_PERCENT = {"day": 100, "evening": 95, "night": 90, "late_night": 85}


@pytest.mark.parametrize("period,percent", FIRE_PERCENT.items())
def test_fire_respects_dimming_and_capacity(period, percent, clip_light):
    from backend.services.bedroom_gradient import _hearth_palette
    level = round(percent * 254 / 100)
    for scale in (0, .01, .5, 1, 1.5):
        for count in range(2, 6):
            cmd = _hearth_palette(((32, 64, 95), (39, 42, 70)), count, scale, period)
            assert len(cmd["gradient"]) == count
            assert cmd["bri"] == max(1, round(level * min(1, scale)))
            projected = clip_payload(cmd, clip_light)
            assert projected.keys() == {"gradient", "dimming", "dynamics"}
            assert projected["dimming"]["brightness"] == round(cmd["bri"] * 100 / 254, 2)
            assert projected["dynamics"] == {"duration": 800}
            assert len(projected["gradient"]["points"]) == count
            assert all("xy" in point["color"] for point in projected["gradient"]["points"])


def test_video_rejects_fire():
    with pytest.raises(ValidationError):
        message("watching", highlight=True, valheim_fire=True)


def message(mode, **kwargs):
    return ScreenColorReport(
        r=75, g=63, b=47, foreground_media=mode == "watching",
        desk_frame=dict(activity=mode, bands=[[240, 117, 31], [70, 68, 80]], **kwargs),
    )


@pytest.mark.parametrize("bad", [
    dict(edges=[[0, 1, 2]]), dict(edges=[[1, 2, 3], [0, True, 7]]),
    dict(edges=[[1, 2, 3], [1, 2, 256]]), dict(highlight="true"),
    dict(highlight=True, valheim_fire=1),
])
def test_invalid_scene(bad):
    with pytest.raises(ValidationError):
        message("gaming", **bad)


@pytest.mark.parametrize("mode,levels", [("gaming", (107, 61, 43)), ("watching", (81, 53, 38))])
def test_only_confirmed_highlights_change_the_envelope(mode, levels):
    for period, level in zip(("evening", "night", "late_night"), levels):
        for scale in (0, .5, 1):
            assert _accent_bounds(period, scale, mode, False) == _media_bounds(period, scale, mode=mode)
            assert _accent_bounds(period, scale, mode, True) == (max(1, round(level * scale)),) * 2
    assert _accent_bounds("day", 1, mode, True) == _media_bounds("day", 1, mode=mode)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode,fire", [("gaming", False), ("watching", False), ("gaming", True), ("gaming", "unchanged")])
@pytest.mark.parametrize("period", ["day", "evening", "night", "late_night"])
async def test_active_trio(desk_fill_rig, clip_light, mode, period, fire):
    req, engine, sync, presence, hue = desk_fill_rig
    engine._get_time_period = lambda now=None: period
    hue.connected = True
    engine._manual_override = False
    engine._override_mode = None
    engine._current_mode = mode
    engine._mode_source = "process"
    engine._mode_source_key = "process:desktop"
    engine._last_mode_source_report_at["process:desktop"] = datetime.now(timezone.utc)
    engine._effect_manager._startup_observation_pending = False
    binding = Binding(max_points=5)
    adapter = Adapter(binding)
    engine.bind_bedroom_gradient(binding, adapter)
    report = message(mode, edges=[[23, 99, 170], [210, 114, 61]],
                     highlight=fire != "unchanged", valheim_fire=bool(fire))
    try:
        engine._record_process_semantic(mode, [{"key": "device", "value": "desktop"}])
        await engine._apply_mode(mode, force_resend=True)
        assert adapter.calls[-1][1].get("on") is True
        result = await receive_screen_color(report, req)
        assert result.get("gradient_applied") is True
        cmd = adapter.calls[-1][1]
        assert "on" not in cmd
        if fire:
            if period == "day":
                assert hue.last_for("2")["bri"] == 208
                assert hue.last_for("5")["bri"] == 56
            projected = clip_payload(cmd, clip_light)
            assert projected.keys() == {"gradient", "dimming", "dynamics"}
            # CLIP reports a percentage rounded to hundredths after Hue's
            # 254-step quantization. Check the actual transmitted values.
            expected_pct = {"day": 100.0, "evening": 94.88, "night": 90.16, "late_night": 85.04}
            assert projected["dimming"] == {"brightness": expected_pct[period]}
            assert cmd["transitiontime"] == 8
            assert len(cmd["gradient"]) == 5
            assert tuple(cmd["gradient"][1:]) == ("#FF5108", "#FF790E", "#FF8B16", "#FF6708")
        elif period != "day":
            assert cmd["bri"] == _accent_bounds(period, 1, mode, True)[0]
        for lid in ("2", "5"):
            sent = hue.last_for(lid)
            assert "hue" in sent and "sat" in sent and "ct" not in sent, (sent, result)
            assert "on" not in sent
        assert hue.last_for("2")["hue"] != hue.last_for("5")["hue"]
        await engine._apply_mode(mode, force_resend=True)
        engine._bedroom_gradient.fixture.attempt_at -= 3
        second = await receive_screen_color(report, req)
        assert second.get("gradient_applied") is True
        assert set(second["lights"]) == {"2", "5"}
        # A neutral picture releases both tints without a power command.
        engine._bedroom_gradient.fixture.attempt_at -= 3
        neutral = message(mode, edges=[[125, 125, 125], [52, 52, 52]])
        start = len(hue.calls)
        await receive_screen_color(neutral, req)
        if fire:
            from backend.services.bedroom_gradient import _palette
            expected = _palette(neutral.desk_frame.bands, 5, _media_bounds(period, 1, mode=mode), {}, gaming=True)
            assert adapter.calls[-1][1] == expected
            restored_payload = clip_payload(adapter.calls[-1][1], clip_light)
            assert "on" not in restored_payload
            assert restored_payload["dimming"]["brightness"] < projected["dimming"]["brightness"]
        assert {lid for lid, _ in hue.calls[start:]} == {"2", "5"}
        for lid in ("2", "5"):
            restored = hue.last_for(lid)
            assert "ct" in restored and "hue" not in restored and "on" not in restored
        engine._bedroom_gradient.fixture.attempt_at -= 3
        await engine._apply_mode(mode, force_resend=True)
        engine.manual_light_overrides["5"] = datetime.now(timezone.utc)
        start = len(hue.calls)
        await receive_screen_color(report, req)
        assert {lid for lid, _ in hue.calls[start:]} == {"2"}
    finally:
        await engine.close()
