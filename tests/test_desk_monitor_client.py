from types import SimpleNamespace

import httpx
import numpy as np
import pytest

from backend.services.pc_agent import desk_monitor as monitor
from backend.services.pc_agent import screen_sync_agent as agent


def sample():
    lamp = {"on": True, "available": True, "brightness": 63, "ct": 333, "points": []}
    return {
        "room": {"mode": "gameday"},
        "desk": {"mode": "watching", "qualified": True},
        "desktop": {"fresh": True, "foreground": "game", "pending_age_s": 5, "pending": "gaming", "committed": "watching"},
        "screen": {"fresh": True, "activity": "gaming", "age_s": 1,
                   "swatches": ["#ABCDEF", "#223344"], "outcome": "skipped",
                   "reason": "activity_mismatch"},
        "hue": {"fresh": True, "age_s": 0.1, "shade": lamp,
                "glass": dict(lamp, on=False),
                "gradient": dict(lamp, brightness=41, ct=None, points=["#223344", "#ABCDEF"])},
    }


@pytest.mark.parametrize("section", ["hue", "desktop", "screen"])
def test_incomplete_signals_are_never_current(section):
    snapshot = sample()
    snapshot[section]["fresh"] = False
    assert monitor.display(snapshot)["stale"]


def test_display_separates_foreground_commit_and_bridge():
    snapshot = sample()
    view = monitor.display(snapshot)
    assert (view["room"], view["foreground"], view["committed"]) == ("gameday", "game", "watching")
    assert view["screen_activity"] == "gaming"
    assert view["pending"] == "gaming 5s"
    assert view["lamps"][0]["ct_kelvin"] == 3003
    assert not view["lamps"][1]["on"]
    assert view["hue_points"] == view["screen_points"] == ["#ABCDEF", "#223344"]
    snapshot["hue"]["gradient"].update(points=[], ct=333, brightness=12)
    view = monitor.display(snapshot)
    assert view["hue_points"] == [] and view["lamps"][2]["brightness_pct"] == 12
    assert view["reason"] == "activity mismatch"
    for section in ("hue", "screen", "desktop"):
        snapshot[section]["fresh"] = False
    view = monitor.display(snapshot)
    assert view["stale"] and not view["committed"] and not view["pending"]
    assert not view["screen_points"] and not view["hue_points"]
    assert all(lamp["on"] is None for lamp in view["lamps"])


@pytest.mark.parametrize("failure", [False, True])
def test_owner_session_lifetime(failure):
    calls = []

    def serve(request):
        assert request.headers["origin"] == monitor.ORIGIN
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            return httpx.Response(200, headers={"set-cookie": "test=synthetic; Secure; Path=/"})
        if len(calls) > 2:
            assert request.headers["cookie"] == "test=synthetic"
        if request.url.path == monitor.MONITOR:
            return httpx.Response(403 if failure else 200, json=sample())
        return httpx.Response(200)

    with httpx.Client(transport=httpx.MockTransport(serve), base_url=monitor.ORIGIN,
                      headers={"Origin": monitor.ORIGIN}) as client:
        monitor.watch(client, lambda: None, pytest.fail)
        assert calls.pop() == ("GET", "/api/owner/session")
        if failure:
            with pytest.raises(httpx.HTTPStatusError):
                monitor.watch(client, lambda: "test", pytest.fail)
        else:
            views = []
            monitor.watch(client, lambda: "test", lambda fetch: views.append(fetch()))
            assert views == [monitor.display(sample())]
        assert calls == [("GET", "/api/owner/session"), ("POST", "/api/owner/session"),
                         *[("GET", monitor.MONITOR)] * (1 if failure else 2),
                         ("DELETE", "/api/owner/session")]


def test_plain_capture_shares_pixels_without_exposing_writes(monkeypatch):
    bgra = np.random.default_rng(17).integers(0, 256, (97, 155, 4), dtype=np.uint8)
    expected = bgra[:, :, 2::-1].copy()
    shot = SimpleNamespace(height=97, width=155, raw=bgra)
    capture = SimpleNamespace(monitors=[{}, {}], grab=lambda _: shot)
    monkeypatch.setattr(agent, "_overlay_bounds", lambda: None)
    frame = agent._grab_array(capture)
    assert np.shares_memory(frame, bgra)
    assert not frame.flags.writeable
    np.testing.assert_array_equal(frame, expected)
    assert agent.compute_vignette_score(frame) == agent.compute_vignette_score(expected)
    assert agent.desk_palette(frame) == agent.desk_palette(expected)
    monkeypatch.setattr(agent, "_HAS_KMEANS", False)
    assert agent._color_luma_from_array(frame) == agent._color_luma_from_array(expected)


@pytest.mark.parametrize("height,width", [(720, 1280), (1080, 1920), (1440, 2560)])
def test_overlay_cannot_sample_itself(monkeypatch, height, width):
    scene = np.zeros((height, width, 3), np.uint8)
    scene[:height // 2] = [40, 120, 240]
    scene[height // 2:] = [70, 110, 30]
    shown = scene.copy()
    shown[16:276, 16:392] = [255, 0, 0]
    bgra = np.empty((height, width, 4), dtype=np.uint8)
    bgra[:, :, 2::-1] = shown
    bgra[:, :, 3] = 255
    shot = SimpleNamespace(height=height, width=width, raw=bgra)
    capture = SimpleNamespace(monitors=[{}, {"left": 0, "top": 0}], grab=lambda _: shot)
    rect = (16, 16, 392, 276)
    monkeypatch.setattr(agent, "_overlay_bounds", lambda: rect)
    frame = agent._grab_array(capture)
    assert np.array_equal(frame, scene)
    assert np.array_equal(bgra[:, :, 2::-1], shown)
    assert agent.desk_palette(frame) == agent.desk_palette(scene)
    assert agent.compute_vignette_score(frame) == 0
    assert agent.compute_vignette_score(shown) > 0
    bounds = iter([None, rect])
    monkeypatch.setattr(agent, "_overlay_bounds", lambda: next(bounds))
    assert agent._grab_array(capture) is None
