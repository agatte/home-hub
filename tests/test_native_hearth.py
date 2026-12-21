"""Native Fire through the real Desk routes and an isolated Hue transport."""
from copy import deepcopy

import pytest

from tests import test_desk_monitor as monitor

room = monitor.room
rig = monitor.rig


async def setup(r, period="late_night"):
    monitor._desk(r)
    r.engine._get_time_period = lambda now=None: period
    await monitor._activity(r, "gaming", foreground_kind="game")
    assert r.engine.current_mode == "gaming"
    r.primary["effects"]["effect_values"] = ["no_effect", "fire"]
    r.calls.clear()

    async def apply():
        path, data = r.calls[-1]
        assert path.endswith(r.primary["id"])
        if "effects" in data and not getattr(r, "sticky", False):
            r.primary["effects"]["status"] = data["effects"]["effect"]
        for field in ("on", "dimming"):
            if field in data:
                r.primary[field].update(data[field])

    r.on_write = apply
    return r.engine._bedroom_gradient


async def send(r, flame=True):
    r.engine._bedroom_gradient.fixture.attempt_at -= 3
    payload = deepcopy(monitor.SAMPLE)
    if flame:
        payload["desk_frame"]["valheim_fire"] = True
    return (await monitor._send(r, payload))["gradient_applied"]


@pytest.mark.parametrize("period,level", [
    ("day", 90), ("evening", 75), ("night", 60), ("late_night", 45),
])
async def test_native_fire_then_ordinary_scene(rig, period, level):
    r = rig
    lamp = await setup(r, period)
    assert await send(r)
    assert len(r.calls) == 1
    start = r.calls[0][1]
    assert start["effects"] == {"effect": "fire"}
    assert abs(start["dimming"]["brightness"] - level) < .21
    assert "on" not in start and "gradient" not in start
    observed = (await monitor.read(r))["hue"]["gradient"]
    assert observed["effect"] == "fire" and not observed["points"]
    first = lamp.fixture.fire_timer
    assert await send(r)
    assert len(r.calls) == 1
    assert first.cancelled()
    await lamp._end_fire(lamp.fixture, first)
    assert len(r.calls) == 1
    assert await send(r, False)
    assert r.calls[1][1] == {"effects": {"effect": "no_effect"}}
    assert "gradient" in r.calls[2][1] and "on" not in r.calls[2][1]
    r.tick += 3
    assert (await monitor.read(r))["hue"]["gradient"]["effect"] == "no_effect"
    assert not lamp.fixture.fire_pending()


async def test_no_fallback_after_unconfirmed_release(rig):
    lamp = await setup(rig)
    assert await send(rig)
    rig.sticky = True
    assert not await send(rig, False)
    assert lamp.fixture.fire_pending()
    assert all("gradient" not in data for _, data in rig.calls)


async def test_only_stop_when_fresh_frames_cease(rig):
    lamp = await setup(rig)
    assert await send(rig)
    await lamp._end_fire(lamp.fixture, lamp.fixture.fire_timer)
    assert rig.calls[-1][1] == {"effects": {"effect": "no_effect"}}
    assert not lamp.fixture.fire_pending()


async def test_unsupported_lamp_uses_gradient(rig):
    await setup(rig)
    rig.primary["effects"]["effect_values"] = ["no_effect"]
    assert await send(rig)
    assert len(rig.calls) == 1
    assert "gradient" in rig.calls[0][1]


async def test_manual_off_wins_over_fire(rig):
    lamp = await setup(rig)
    assert await send(rig)
    await rig.engine.dispatch_bedroom_gradient(
        lamp.fixture.binding, {"on": False}, context_valid=lambda: True,
    )
    assert rig.calls[1][1]["on"] == {"on": False}
    assert not await send(rig)
    assert all("on" not in data or not data["on"]["on"] for _, data in rig.calls)
