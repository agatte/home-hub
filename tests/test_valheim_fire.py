"""Synthetic color samples only. No foreground, capture or network access."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from backend.services.bedroom_gradient import _media_bounds, _palette
from backend.services.pc_agent import screen_sync_agent as agent
from backend.services.pc_agent.desk_palette import desk_palette, fire_palette, has_valheim_fire


def _scene():
    frame = np.zeros((180, 320, 3), dtype=np.uint8)
    frame[:] = (32, 57, 104)
    frame[45:80] = (25, 45, 72)
    frame[115:] = (21, 30, 48)
    return frame


def _fire():
    frame = _scene()
    y, x = np.ogrid[-90:90, -160:160]
    frame[(x / 32) ** 2 + (y / 26) ** 2 < 1] = (212, 95, 15)
    frame[(x / 21) ** 2 + (y / 15) ** 2 < 1] = (250, 186, 52)
    return frame


def _dark_fire():
    frame = np.full((90, 160, 3), (12, 22, 31), dtype=np.uint8)
    frame[38:58, 62:98] = (251, 104, 21)
    frame[40:46, 72:90] = (254, 191, 44)
    return frame


def _vary_core(scene, radius):
    """Keep the flame body fixed while its bright center shrinks or disappears."""
    frame = scene()
    y, x = np.ogrid[:frame.shape[0], :frame.shape[1]]
    core = frame[:, :, 1] > 120
    cy, cx = (90, 160) if scene is _fire else (43, 80)
    frame[core & ((x - cx) ** 2 + (y - cy) ** 2 >= radius ** 2)] = (
        (212, 95, 15) if scene is _fire else (251, 104, 21)
    )
    return frame


@pytest.mark.parametrize("scene", [_fire, _dark_fire])
def test_upper_flame_keeps_original_dimmer_and_lower_scene(scene):
    frame = scene()
    copy = frame.copy()
    assert has_valheim_fire(frame)
    before = desk_palette(frame)
    after = fire_palette(before)
    assert len(before) == len(after) == 5
    assert after[2:] == before[2:]
    for r, g, b in after[:2]:
        assert r > g > b and r > b * 3
    assert [3*r + 6*g + b for r, g, b in before] == [3*r + 6*g + b for r, g, b in after]
    for period in ("day", "evening", "night", "late_night"):
        bounds = _media_bounds(period, 1, mode="gaming")
        for count in (2, 3, 5):
            old = _palette(before, count, bounds, {}, gaming=True)
            new = _palette(after, count, bounds, {}, gaming=True)
            assert old["bri"] == new["bri"]
            assert old["gradient"][0] == new["gradient"][0]
            red, green, blue = bytes.fromhex(new["gradient"][-1][1:])
            assert red > green > blue
    np.testing.assert_array_equal(frame, copy)


@pytest.mark.parametrize("kind", [
    "particles", "hud", "reticle", "flat_icon", "health_bar", "sunset", "warm_room", "flash",
])
def test_not_a_central_flame(kind):
    frame = _scene()
    if kind == "particles":
        frame = np.full((90, 160, 3), (10, 22, 45), dtype=np.uint8)
        frame[24:66:3, 42:118:4] = (251, 104, 21)
        frame[24:66:6, 42:118:4] = (254, 191, 44)
    elif kind == "hud":
        frame = np.roll(_fire(), (58, 119), axis=(0, 1))
    elif kind == "reticle":
        frame[84:96, 154:166] = (251, 104, 21)
        frame[88:92, 158:162] = (254, 191, 44)
    elif kind == "flat_icon":
        frame[70:110, 122:198] = (255, 158, 31)
    elif kind == "health_bar":
        frame[85:95, 100:220] = (251, 104, 21)
        frame[86:89, 110:210] = (254, 191, 44)
    elif kind == "sunset":
        frame[79:104] = (255, 95, 21)
        frame[85:89] = (255, 190, 52)
    elif kind == "warm_room":
        frame = _fire()
        frame[frame[:, :, 2] > frame[:, :, 0]] = (78, 60, 42)
    else:
        frame[:] = (255, 204, 60)
    assert not has_valheim_fire(frame)


def _posts(monkeypatch, events, frames=None, *, final_delay=0):
    """Drive the actual color loop with scripted captures, foreground and timing."""
    frame = _fire()
    calls = []
    captures = []
    clock = SimpleNamespace(i=0, time=100.0, checks=0)

    def wait(seconds):
        clock.time += {"delay": 5, "near_limit": 4.75}.get(events[clock.i], seconds)
        clock.i += 1
        clock.checks = 0

    def window():
        event = events[clock.i]
        clock.checks += 1
        if event == "slow_focus" and clock.checks == 4:
            clock.time += final_delay
        name = {"video": "stremio.exe", "other": "rustclient.exe"}.get(event, "valheim.exe")
        changed = event == "replace" or (event == "switch" and clock.checks == 4)
        return (9 if changed else 7, 42, name, 0, 0, 320, 180, "private")

    def capture(_):
        captures.append(clock.i)
        event = events[clock.i]
        if event == "stale":
            clock.time += agent.CAPTURE_INTERVAL
        if frames is not None:
            return frames[clock.i]
        return None if event == "miss" else _scene() if event == "cool" else frame

    def post(url, *, json):
        calls.append(json)
        if events[clock.i] == "failure":
            raise agent.httpx.ConnectError("synthetic")
        return Mock(json=lambda: {})

    monkeypatch.setattr(agent, "time", SimpleNamespace(monotonic=lambda: clock.time, time=lambda: 0))
    monkeypatch.setattr(agent, "_desk_window", window)
    monkeypatch.setattr(agent, "_grab_array", capture)
    monkeypatch.setattr(agent, "get_game_processes", lambda: {"valheim.exe", "rustclient.exe"})
    monkeypatch.setattr(agent, "_MEDIA_SESSION_PROBE", Mock(browser_playback_status=lambda *_: None))
    monkeypatch.setattr(agent, "_HAS_KMEANS", False)
    monkeypatch.setattr(agent, "stage", lambda _: None)
    # Script consecutive regular observations here. The scheduled crop and
    # split waits have their own tests with a per-capture clock.
    def regular_wait(sct, stop, previous):
        stop.wait(agent.CAPTURE_INTERVAL)
        return previous

    monkeypatch.setattr(agent, "_wait_for_desk_sample", regular_wait)
    monkeypatch.setattr(agent, "_wait_for_backoff", lambda *_: wait(agent.CAPTURE_INTERVAL))
    monkeypatch.setattr(agent.mss, "mss", lambda: Mock(monitors=[None, {"left": 0, "top": 0}]))
    monkeypatch.setattr(agent.httpx, "Client", lambda **_: Mock(post=post))
    stop = SimpleNamespace(is_set=lambda: clock.i == len(events), wait=wait)
    agent.run_agent("http://unused.invalid", stop_event=stop)
    assert captures == list(range(len(events)))
    return calls


@pytest.mark.parametrize("scene,edge", [(_fire, [27, 46, 78]), (_dark_fire, [12, 22, 31])])
def test_only_the_second_matching_game_palette_warms(monkeypatch, scene, edge):
    first, second, cool = _posts(monkeypatch, ["fire", "fire", "cool"], [scene(), scene(), _scene()])
    ordinary = {"activity": "gaming", "bands": desk_palette(scene()), "edges": [edge] * 2}
    assert first.pop("desk_frame") == ordinary
    assert second.pop("desk_frame") == {
        **ordinary, "bands": fire_palette(ordinary["bands"]), "highlight": True, "valheim_fire": True,
    }
    assert "highlight" not in cool["desk_frame"]
    assert "valheim_fire" not in cool["desk_frame"]
    assert first == second
    assert set(first) == {"r", "g", "b", "luma", "foreground_media", "source"}
    assert cool["desk_frame"]["bands"] == desk_palette(_scene())


@pytest.mark.parametrize("event", [
    "miss", "cool", "video", "other", "switch", "replace", "delay", "failure",
])
def test_no_persistence_across_interruption(monkeypatch, event):
    calls = _posts(monkeypatch, ["fire", event, "fire", "fire"])
    ordinary = desk_palette(_fire())
    if event in {"replace", "other", "video"}:
        assert calls[1]["desk_frame"]["bands"] == ordinary
    if event == "switch":
        assert "desk_frame" not in calls[1]
    assert calls[-2]["desk_frame"]["bands"] == ordinary
    assert calls[-1]["desk_frame"]["bands"] == fire_palette(ordinary)
    assert "highlight" not in calls[-2]["desk_frame"]
    assert calls[-1]["desk_frame"]["highlight"] is True
    # A delay or failed request happens after the valid second frame was built.
    expected = [1] if event in {"delay", "failure"} else []
    expected.append(len(calls) - 1)
    assert [i for i, item in enumerate(calls) if "valheim_fire" in item.get("desk_frame", {})] == expected
    assert calls[-1]["desk_frame"]["valheim_fire"] is True


@pytest.mark.parametrize("scene", [_fire, _dark_fire])
def test_fixed_flame_can_lose_its_core_twice_after_confirmation(monkeypatch, scene):
    radii = [19, 6, 0, 6, 2, 6, 19, 0, 0, 6, 19, 0, 0, 0, 6, 19]
    frames = [_vary_core(scene, r) for r in radii] + [_scene()]
    assert [has_valheim_fire(frame) for frame in frames[:-1]] == [r >= 6 for r in radii]
    calls = _posts(monkeypatch, ["fire"] * len(frames), frames)
    desk = [item["desk_frame"] for item in calls]
    assert [i for i, f in enumerate(desk) if "valheim_fire" in f] == [*range(1, 13), 15]
    for frame, data in zip(frames, desk):
        if "valheim_fire" in data:
            assert data["valheim_fire"] is True
            assert data["bands"] == fire_palette(desk_palette(frame))
    assert desk[-1]["bands"] == desk_palette(_scene())


def test_weak_flame_cannot_start_or_complete_entry(monkeypatch):
    weak = _vary_core(_fire, 0)
    frames = [weak, weak, _fire(), weak, _fire(), _fire()]
    calls = _posts(monkeypatch, ["fire"] * len(frames), frames)
    assert all("valheim_fire" not in c["desk_frame"] for c in calls[:-1])
    assert calls[-1]["desk_frame"]["valheim_fire"] is True


@pytest.mark.parametrize("event", [
    "miss", "cool", "video", "other", "switch", "replace", "delay", "failure", "stale",
])
def test_interruption_clears_established_fire_before_a_weak_sample(monkeypatch, event):
    weak = _vary_core(_fire, 2)
    interruption = {"cool": _scene(), "miss": None}.get(event, _fire())
    frames = [_fire(), _fire(), interruption, weak, _fire(), _fire()]
    calls = _posts(monkeypatch, ["fire", "fire", event, "fire", "fire", "fire"], frames)
    assert calls[1]["desk_frame"]["valheim_fire"] is True
    if event in {"switch", "stale"}:
        assert "desk_frame" not in calls[2]
    if event not in {"delay", "failure", "miss"}:
        assert "valheim_fire" not in calls[2].get("desk_frame", {})
    assert all("valheim_fire" not in c["desk_frame"] for c in calls[-3:-1])
    assert calls[-1]["desk_frame"]["valheim_fire"] is True


@pytest.mark.parametrize("delay,expired", [(.24, False), (.25, True)])
def test_fire_evidence_must_still_be_fresh_after_final_focus_check(monkeypatch, delay, expired):
    frames = [_fire(), _fire(), _vary_core(_fire, 0), _fire(), _fire()]
    events = ["fire", "near_limit", "slow_focus", "fire", "fire"]
    calls = _posts(monkeypatch, events, frames, final_delay=delay)
    assert calls[1]["desk_frame"]["valheim_fire"] is True
    if expired:
        assert "desk_frame" not in calls[2] and "r" in calls[2]
        assert "valheim_fire" not in calls[3]["desk_frame"]
    else:
        assert all(c["desk_frame"]["valheim_fire"] is True for c in calls[2:4])
    assert calls[-1]["desk_frame"]["valheim_fire"] is True


@pytest.mark.parametrize("change", ["position", "area", "color", "hud", "flat_icon"])
def test_changed_orange_body_does_not_bridge_a_miss(monkeypatch, change):
    weak = _vary_core(_fire, 0)
    if change == "position":
        weak = np.roll(weak, 36, axis=1)
    elif change == "area":
        weak[98:] = _scene()[98:]
    elif change == "color":
        weak[weak[:, :, 0] > 200] = (255, 115, 41)
    elif change == "hud":
        weak = np.roll(weak, (58, 119), axis=(0, 1))
    else:
        weak = _scene()
        weak[70:110, 122:198] = (255, 158, 31)
    frames = [_fire(), _fire(), weak, _fire(), _fire()]
    calls = _posts(monkeypatch, ["fire"] * len(frames), frames)
    assert [i for i, c in enumerate(calls) if "valheim_fire" in c["desk_frame"]] == [1, 4]


def test_confirmed_fire_does_not_depend_on_a_color_delta(monkeypatch):
    frame = _fire()
    frame[:76] = (66, 36, 6)  # Upper bands already have the amber tint.
    first, second = _posts(monkeypatch, ["fire"] * 2, [frame, frame])
    assert first["desk_frame"]["bands"] == second["desk_frame"]["bands"]
    assert "valheim_fire" not in first["desk_frame"]
    assert "highlight" not in second["desk_frame"]
    assert second["desk_frame"]["valheim_fire"] is True


@pytest.mark.parametrize("event", ["other", "video"])
def test_same_flame_in_another_game_or_player_is_only_a_highlight(monkeypatch, event):
    first, second = _posts(monkeypatch, [event, event])
    assert second["desk_frame"]["highlight"] is True
    assert all("valheim_fire" not in item["desk_frame"] for item in (first, second))


def _spot(color, x=48):
    frame = np.full((90, 160, 3), (59, 84, 110), dtype=np.uint8)
    rows, cols = np.ogrid[:90, :160]
    frame[((cols - x) / 1.4) ** 2 + (rows - 34) ** 2 < 11 ** 2] = color
    return frame.repeat(2, axis=0).repeat(2, axis=1)


def test_similar_orange_cannot_confirm_or_extend_fire(monkeypatch):
    orange = _spot((255, 120, 21), 80)
    hud = np.roll(_fire(), (58, 119), axis=(0, 1))
    frames = [orange, orange, _fire(), _fire(), orange, _fire(), _fire(), hud, hud]
    calls = _posts(monkeypatch, ["fire"] * len(frames), frames)
    desk = [call["desk_frame"] for call in calls]
    assert [i for i, frame in enumerate(desk) if "valheim_fire" in frame] == [3, 6]
    assert all(frame["highlight"] is True for frame in desk[1:7])
    assert all("highlight" not in frame for frame in desk[7:])


@pytest.mark.parametrize("event,activity", [("other", "gaming"), ("video", "watching")])
@pytest.mark.parametrize("rgb", [(255, 120, 21), (21, 237, 208), (224, 37, 181)])
def test_local_color_needs_two_matching_samples_and_stays_out_of_mirror(monkeypatch, event, activity, rgb):
    frame = _spot(rgb)
    first, second, clear = _posts(monkeypatch, [event] * 3, [frame, frame, _scene()])
    ordinary = first.pop("desk_frame")
    warm = second.pop("desk_frame")
    assert first == second
    assert ordinary["bands"] == desk_palette(frame)
    assert ordinary["activity"] == warm["activity"] == activity
    assert "highlight" not in ordinary and "highlight" not in clear["desk_frame"]
    assert set(warm) == {"activity", "bands", "edges", "highlight"}
    assert warm["highlight"] is True
    assert warm["edges"] == ordinary["edges"] == [[59, 84, 110]] * 2
    assert all(type(v) is int and 0 <= v <= 255 for point in warm["edges"] for v in point)
    assert warm["bands"][0].index(max(warm["bands"][0])) == rgb.index(max(rgb))
    assert warm["bands"][-1] == ordinary["bands"][-1]
    assert "private" not in str(warm)


def test_color_motion_can_continue_but_a_cut_or_new_subject_starts_over(monkeypatch):
    teal, pink = (21, 237, 208), (224, 37, 181)
    frames = [_spot(teal), _spot((20, 220, 180), 56), _spot(pink, 56), _spot(pink, 112),
              _spot(pink, 112), _spot(pink, 112), _spot(pink, 112)]
    calls = _posts(monkeypatch, ["other"] * 5 + ["video"] * 2, frames)
    assert [item["desk_frame"].get("highlight") for item in calls] == [
        None, True, None, None, True, None, True,
    ]
    assert "private" not in str(calls)
