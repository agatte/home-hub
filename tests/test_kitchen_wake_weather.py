"""Synthetic Hue commands for the legacy General wake and ramp rules."""
from datetime import datetime
from types import SimpleNamespace

import pytest

from backend.services import automation_engine as automation
from tests.test_ws_manual_light_guard import soft_latched_bridge as soft_latched_bridge


@pytest.mark.parametrize(
    "hour,weather,sleeper,bri,hue,sat",
    [
        (4, "thunderstorm", False, 28, 6000, 200),  # confirmed early wake
        (5, "thunderstorm", False, 28, 6000, 200),  # regular pre-ramp
        (6, "thunderstorm", True, 28, 6000, 200),   # sleeper hold
        (5, "clear", False, 40, 6000, 200),
        (5, "rain", False, 28, 10000, 230),
    ],
)
async def test_dim_warm_kitchen_at_wake(
    monkeypatch, soft_latched_bridge, hour, weather, sleeper, bri, hue, sat,
):
    engine, _, _, calls = soft_latched_bridge
    now = datetime(2026, 12, 18, hour, 30, tzinfo=automation.TZ)
    monkeypatch.setattr(automation, "datetime", SimpleNamespace(now=lambda tz: now))
    engine._external_off_detected = False
    engine._current_mode = "idle"
    engine._home_awake_confirmed = hour == 4
    engine._last_bed_reclined_during_watching_at = now if sleeper else None
    engine._weather_service = SimpleNamespace(get_cached=lambda: {"description": weather})

    await engine._apply_mode("idle", force_resend=True)

    commands = {str(lid): state for lid, state in calls}
    assert commands["3"] == commands["4"] == {"on": True, "bri": bri, "hue": hue, "sat": sat}
    if weather == "thunderstorm":
        assert commands["1"] == {"on": True, "bri": 28, "hue": 18000, "sat": 254}


async def test_storm_ct_ramp_clears_prior_color_without_overriding_manual(monkeypatch, soft_latched_bridge):
    engine, _, inventory, calls = soft_latched_bridge
    now = datetime(2026, 12, 18, 6, 30, tzinfo=automation.TZ)
    monkeypatch.setattr(automation, "datetime", SimpleNamespace(now=lambda tz: now))
    engine._external_off_detected = False
    engine._current_mode = "idle"
    engine._weather_service = SimpleNamespace(get_cached=lambda: {"description": "thunderstorm"})
    for lid in ("3", "4"):
        inventory[lid]["state"].update(on=True, hue=20000, sat=100)
    engine.mark_light_manual("4", {"on": True, "hue": 20000, "sat": 100})

    await engine._apply_mode("idle", force_resend=True)

    kitchen = [(str(lid), command) for lid, command in calls if str(lid) in ("3", "4")]
    assert kitchen == [("3", {"on": True, "bri": 137, "sat": 0, "ct": 245})]
    assert list(kitchen[0][1]).index("sat") < list(kitchen[0][1]).index("ct")
