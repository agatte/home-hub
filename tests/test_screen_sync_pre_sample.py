"""Controlled local foreground samples. No real display, foreground or HTTP calls."""

from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from backend.services.pc_agent import screen_sync_agent as agent
from backend.services.pc_agent.desk_palette import desk_palette
from tests.test_valheim_fire import _fire, _scene, _spot, _vary_core


def _scheduled(monkeypatch, regular, previews, *, rust=False, stop_at=None, browser=False, on_post=None):
    """Run the actual cadence with a fake MSS surface and controlled interruptions."""
    from mss.screenshot import ScreenShot

    monitor = dict(left=10, top=20, width=320, height=180)
    clock = SimpleNamespace(t=0., stopped=False, grabs=[], posts=[], primary=[], damage=[], probe=[])
    end = (len(regular) - 1) * agent.CAPTURE_INTERVAL

    def current():
        index = round(clock.t / agent.CAPTURE_INTERVAL)
        item = regular[index] if clock.t >= index * agent.CAPTURE_INTERVAL - .001 else previews[index - 1]
        return item if isinstance(item, dict) else {"frame": item}

    def wait(duration):
        assert duration >= 0
        clock.t = round(clock.t + duration, 6)
        clock.stopped = clock.t > end + .4 or (stop_at is not None and clock.t >= stop_at)
        return clock.stopped

    def window():
        e = current()
        if e.get("missing"):
            return None
        name = e.get("name", "rustclient.exe" if rust else "valheim.exe")
        rect = e.get("bounds", (10, 20, 330, 200))
        changed = e.get("switch") and clock.grabs and clock.grabs[-1][0] == clock.t
        return (9 if changed else e.get("handle", 7), 42, name, *rect, e.get("title", "private"))

    def grab(region):
        e = current()
        clock.grabs.append((clock.t, region))
        if e.get("fail"):
            raise OSError("synthetic")
        x, y = region["left"] - 10, region["top"] - 20
        rgb = e["frame"][y:y + region["height"], x:x + region["width"]]
        bgra = np.empty((*rgb.shape[:2], 4), dtype=np.uint8)
        bgra[:, :, :3] = rgb[:, :, ::-1]
        bgra[:, :, 3] = 255
        clock.t = round(clock.t + e.get("lag", 0), 6)
        return ScreenShot(bytearray(bgra.tobytes()), region)

    def overlay():
        e = current()
        if e.get("move") and clock.grabs and clock.grabs[-1][0] == clock.t:
            return None
        return e.get("overlay")

    def post(url, *, json):
        if on_post is not None:
            on_post(url)
        if url.endswith("/rust-event"):
            clock.damage.append(clock.t)
        else:
            clock.posts.append((clock.t, json))
        return Mock(json=lambda: {"profile": "rust" if rust else None})

    def playback(process, title):
        clock.probe.append(clock.t)
        return current().get("status", "not_applicable")

    capture = SimpleNamespace(grab=grab, monitors=[None, monitor], close=lambda: None)
    stop = SimpleNamespace(is_set=lambda: clock.stopped, wait=wait)
    monkeypatch.setattr(agent, "time", SimpleNamespace(monotonic=lambda: 100 + clock.t, time=lambda: 0))
    monkeypatch.setattr(agent, "_desk_window", window)
    monkeypatch.setattr(agent, "_overlay_bounds", overlay)
    monkeypatch.setattr(agent, "get_game_processes", lambda: {"valheim.exe", "rustclient.exe"})
    if browser:
        from backend.services.pc_agent import windows_media_session as media

        async def sessions():
            clock.probe.append(clock.t)
            return [("firefox.exe", current()["status"], "Episode")]

        monkeypatch.setattr(media, "sys", SimpleNamespace(platform="win32"))
        monkeypatch.setattr(media, "time", agent.time)
        monkeypatch.setattr(media.WindowsMediaSessionProbe, "_read_sessions", staticmethod(sessions))
        monkeypatch.setattr(agent, "_MEDIA_SESSION_PROBE", media.WindowsMediaSessionProbe())
    else:
        monkeypatch.setattr(agent, "_MEDIA_SESSION_PROBE", SimpleNamespace(browser_playback_status=playback))
        monkeypatch.setattr(agent, "_PreviewProbe", lambda: SimpleNamespace(browser_playback_status=playback))
    monkeypatch.setattr(agent, "_HAS_KMEANS", False)
    monkeypatch.setattr(agent, "stage", lambda label: clock.primary.append(clock.t) if label == "color" else None)
    monkeypatch.setattr(agent.mss, "mss", lambda: capture)
    monkeypatch.setattr(agent.httpx, "Client", lambda **_: Mock(post=post))
    monkeypatch.setattr(agent, "compute_vignette_score", lambda _: 40)
    agent.run_agent("http://unused.invalid", stop_event=stop)
    return clock


@pytest.mark.parametrize("name,flag", [
    ("valheim.exe", "valheim_fire"), ("rustclient.exe", "highlight"), ("stremio.exe", "highlight"),
])
def test_local_pair_starts_on_next_regular_post_then_releases(monkeypatch, name, flag):
    warm = dict(name=name, frame=_fire())
    cool = dict(name=name, frame=_scene())
    run = _scheduled(monkeypatch, [cool, warm, cool], [warm, warm])
    assert [t for t, _ in run.grabs] == [0, 2, 2.5, 4.5, 5]
    assert run.primary == [t for t, _ in run.posts] == [0, 2.5, 5]
    assert run.damage == []
    first, second, clear = [item["desk_frame"] for _, item in run.posts]
    assert flag not in first and second[flag] is True
    assert clear == first
    assert "private" not in str(run.posts)


@pytest.mark.parametrize("change", [
    {"missing": True}, {"name": "notepad.exe"}, {"bounds": (10, 20, 240, 200)},
    {"bounds": (10, 20, 330, 130)}, {"bounds": (340, 20, 660, 200)},
    *[dict(name="firefox.exe", title="Episode - YouTube", status=status)
      for status in ("paused", "ambiguous", "unavailable", "unmatched")],
])
def test_ineligible_foreground_never_gets_an_extra_capture(monkeypatch, change):
    run = _scheduled(monkeypatch, [_fire(), _fire()], [dict(frame=_fire(), **change)])
    assert [t for t, _ in run.grabs] == [0, 2.5]
    assert "highlight" not in run.posts[-1][1]["desk_frame"]


@pytest.mark.parametrize("change", [
    {"fail": True}, {"lag": .2}, {"switch": True}, {"handle": 8},
    {"name": "stremio.exe"}, {"title": "another tab"},
    {"overlay": (110, 78, 230, 148)}, {"overlay": (10, 20, 22, 30), "move": True},
])
def test_failed_masked_stale_or_different_preview_breaks_the_pair(monkeypatch, change):
    run = _scheduled(monkeypatch, [_fire(), _fire()], [dict(frame=_fire(), **change)])
    assert [t for t, _ in run.posts] == [0, 2.5]
    last = run.posts[-1][1]["desk_frame"]
    assert "highlight" not in last and "valheim_fire" not in last
    assert last["bands"] == desk_palette(_fire())


def test_preview_grabs_only_the_eligible_foreground_crop(monkeypatch):
    sample = dict(frame=_fire(), bounds=(30, 30, 270, 180))
    run = _scheduled(monkeypatch, [_scene(), sample], [sample])
    assert run.grabs[1] == (2, {"left": 30, "top": 30, "width": 240, "height": 150})
    assert run.posts[1][1]["desk_frame"]["valheim_fire"] is True


@pytest.mark.parametrize("first", [True, False])
def test_flash_on_only_one_sample_is_not_an_accent(monkeypatch, first):
    hot, cool = _fire(), _scene()
    run = _scheduled(monkeypatch, [cool, cool if first else hot], [hot if first else cool])
    assert all("highlight" not in item["desk_frame"] and "valheim_fire" not in item["desk_frame"]
               for _, item in run.posts)


def test_browser_preview_cannot_cache_playing_across_a_pause(monkeypatch):
    playing = dict(frame=_fire(), name="firefox.exe", title="Episode - YouTube", status="playing")
    paused = dict(playing, status="paused")
    run = _scheduled(monkeypatch, [paused, playing, paused], [playing, playing], browser=True)
    assert run.probe == [0, 1.9, 2.5, 4.4, 5]
    assert run.posts[1][1]["desk_frame"]["highlight"] is True
    assert run.posts[2][1]["foreground_media"] is False
    assert "desk_frame" not in run.posts[2][1]


def test_preview_does_not_spend_or_renew_the_weak_core_allowance(monkeypatch):
    hot, weak, cool = _fire(), _vary_core(_fire, 0), _scene()
    regular = [cool, hot, weak, weak, hot, weak, weak, weak, hot, cool]
    previews = [hot, weak, weak, weak, hot, hot, hot, weak, hot]
    run = _scheduled(monkeypatch, regular, previews)
    flags = [i for i, (_, item) in enumerate(run.posts) if item["desk_frame"].get("valheim_fire")]
    assert flags == [1, 2, 3, 4, 5, 6]
    assert run.posts[-1][1]["desk_frame"]["bands"] == desk_palette(cool)


@pytest.mark.parametrize("interruption", ["clear", "different", "failed", "moved"])
def test_independent_preview_interruption_breaks_an_active_hold(monkeypatch, interruption):
    hot, weak, cool = _fire(), _vary_core(_fire, 0), _scene()
    between = {"clear": cool, "different": _spot((255, 120, 21), 80),
               "failed": dict(frame=weak, fail=True), "moved": dict(frame=weak, handle=9)}
    run = _scheduled(monkeypatch, [cool, hot, weak, hot], [hot, between[interruption], weak])
    assert [i for i, (_, p) in enumerate(run.posts) if p["desk_frame"].get("valheim_fire")] == [1]


def test_preview_does_not_move_the_previous_post_freshness_deadline(monkeypatch):
    # A delayed regular response puts this preview near the five-second limit.
    hot, weak = _fire(), _vary_core(_fire, 0)
    window = (7, 42, "valheim.exe", 10, 20, 330, 200, "private")
    monitor = dict(left=10, top=20, width=320, height=180)
    bgra = np.zeros((180, 320, 4), dtype=np.uint8)
    bgra[:, :, :3] = weak[:, :, ::-1]
    shot = SimpleNamespace(height=180, width=320, raw=bgra.tobytes())
    sct = SimpleNamespace(monitors=[None, monitor], grab=lambda _: shot)
    monkeypatch.setattr(agent, "_desk_window", lambda: window)
    monkeypatch.setattr(agent, "_overlay_bounds", lambda: None)
    monkeypatch.setattr(agent, "get_game_processes", lambda: {"valheim.exe"})
    now = 100.
    monkeypatch.setattr(agent, "time", SimpleNamespace(monotonic=lambda: now))
    one = agent._attach_desk_frame({"foreground_media": False}, window, sct, hot)
    now = 102.5
    two = agent._attach_desk_frame({"foreground_media": False}, window, sct, hot, previous=one)
    assert two.fire is not None
    now = 107.
    pre = agent._pre_sample(sct, SimpleNamespace(is_set=lambda: False), 107.5, two)
    assert pre.expires == 107.5
    now = 107.5
    payload = {"foreground_media": False}
    agent._attach_desk_frame(payload, window, sct, weak, previous=pre)
    assert "valheim_fire" not in payload["desk_frame"]


def test_stop_before_preview_does_not_grab_or_post(monkeypatch):
    run = _scheduled(monkeypatch, [_scene(), _fire()], [_fire()], stop_at=1.9)
    assert [t for t, _ in run.grabs] == [t for t, _ in run.posts] == [0]


def test_finished_frames_are_released_before_http_waits(monkeypatch):
    import weakref

    grab = agent._grab_array
    frames, color, damage = [], [], []

    def track(capture):
        frame = grab(capture)
        frames.append(weakref.ref(frame))
        return frame

    def observe(url):
        samples = damage if url.endswith("/rust-event") else color
        samples.append(any(ref() is not None for ref in frames))

    monkeypatch.setattr(agent, "_grab_array", track)
    _scheduled(monkeypatch, [_scene(), _scene()], [_scene()], rust=True, on_post=observe)
    # The first damage tick only needs its score. The last also supplies color.
    assert damage[0] is False
    assert color == [False, False]


def test_existing_rust_ticks_supply_the_preview_without_extra_grabs_or_posts(monkeypatch):
    cool, hot = _scene(), _fire()
    run = _scheduled(monkeypatch, [cool, hot, hot, cool], [hot, hot, cool], rust=True)
    assert [t for t, _ in run.grabs] == [i / 5 for i in range(40)]
    assert run.damage == [i / 5 for i in range(1, 40, 2)]
    assert run.primary == [t for t, _ in run.posts] == [0, 2.6, 5.2, 7.8]
    assert run.posts[1][1]["desk_frame"]["highlight"]
    assert all("valheim_fire" not in item["desk_frame"] for _, item in run.posts)
