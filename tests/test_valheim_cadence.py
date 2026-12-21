"""Valheim waits with a monotonic clock, synthetic pixels and an in-memory client."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.services.pc_agent import screen_sync_agent as agent
from tests.test_valheim_fire import _fire, _scene


def _run(monkeypatch, delays, *, process="valheim.exe", stop_at=None, failed=False,
         compute=0., switched=False, rust=False, preview_lag=0., item_on_regular=None):
    from mss.screenshot import ScreenShot

    clock = SimpleNamespace(now=0., stopped=False, captures=[], previews=[], posts=[], waits=[], backoffs=[])
    monitor = dict(left=0, top=0, width=320, height=180)
    hot, cold = _fire(), _scene()

    def advance(seconds):
        clock.now = round(clock.now + seconds, 6)

    def wait(seconds):
        clock.waits.append(seconds)
        advance(seconds)
        if stop_at is not None and clock.now >= stop_at:
            clock.stopped = True
        # Fail the assertions below instead of hanging on a broken wait loop.
        if len(clock.waits) > 100:
            clock.stopped = True
        return clock.stopped

    def window():
        name = "notepad.exe" if switched and clock.posts else process
        return 7, 42, name, 0, 0, 320, 180, "private title"

    def grab(region):
        if region is monitor:
            clock.captures.append(clock.now)
        else:
            clock.previews.append(clock.now)
            advance(preview_lag)
        image = hot if len(clock.posts) < 2 else cold
        if item_on_regular is not None and len(clock.posts) == 2:
            image = hot.copy()
            if (region is monitor) == item_on_regular:
                image[94:128, 214:248] = (12, 245, 190)
        return ScreenShot(bytearray(image[:, :, [2, 1, 0, 0]].tobytes()), region)

    def color(frame):
        advance(compute)
        return (188, 77, 31), 100

    def post(url, *, json):
        i = len(clock.posts)
        clock.posts.append((clock.now, json))
        advance(delays[i])
        if len(clock.posts) == len(delays):
            clock.stopped = True
        if failed and i == 0:
            raise agent.httpx.ConnectError("unavailable")
        return Mock(json=lambda: {"profile": "rust" if rust else None, "gradient_applied": False})

    def backoff(stop, seconds, heartbeat):
        clock.backoffs.append(seconds)
        wait(seconds)

    stop = SimpleNamespace(is_set=lambda: clock.stopped, wait=wait)
    capture = SimpleNamespace(monitors=[None, monitor], grab=grab, close=lambda: None)
    probe = SimpleNamespace(browser_playback_status=lambda *_: "not_applicable")
    monkeypatch.setattr(agent, "time", SimpleNamespace(monotonic=lambda: 100 + clock.now, time=lambda: 0))
    monkeypatch.setattr(agent, "stage", lambda _: None)
    monkeypatch.setattr(agent.mss, "mss", lambda: capture)
    monkeypatch.setattr(agent.httpx, "Client", lambda **_: Mock(post=post))
    monkeypatch.setattr(agent, "_desk_window", window)
    monkeypatch.setattr(agent, "_overlay_bounds", lambda: None)
    monkeypatch.setattr(agent, "_MEDIA_SESSION_PROBE", probe)
    monkeypatch.setattr(agent, "_PreviewProbe", lambda: probe)
    monkeypatch.setattr(agent, "get_game_processes", lambda: {"valheim.exe", "rustclient.exe", "another.exe"})
    monkeypatch.setattr(agent, "_color_luma_from_array", color)
    monkeypatch.setattr(agent, "compute_vignette_score", lambda _: 0)
    monkeypatch.setattr(agent, "_wait_for_backoff", backoff)
    agent.run_agent("http://unused.invalid", stop_event=stop)
    assert all(seconds >= 0 for seconds in clock.waits) and len(clock.waits) <= 100
    return clock


@pytest.mark.parametrize("delay", [0., .125, .2, .499, .5, .65, 3., 4.9])
def test_valheim_uses_capture_interval_with_two_seconds_after_reply(monkeypatch, delay):
    run = _run(monkeypatch, [delay, delay, delay, 0.])
    spacing = max(2.5, delay + 2)
    expected = [i * spacing for i in range(4)]
    assert run.captures == pytest.approx(expected)
    assert [t for t, _ in run.posts] == pytest.approx(expected)
    assert run.previews == pytest.approx([t - .5 for t in expected[1:]])
    assert "private title" not in str(run.posts)
    assert "valheim_fire" not in run.posts[0][1]["desk_frame"]
    assert run.posts[1][1]["desk_frame"]["valheim_fire"]
    assert "valheim_fire" not in run.posts[2][1]["desk_frame"]


@pytest.mark.parametrize("delay", [0., .125, .2, .499, .5, .65])
@pytest.mark.parametrize("regular", [False, True])
def test_delayed_item_then_look_away(monkeypatch, delay, regular):
    run = _run(monkeypatch, [delay] * 4, item_on_regular=regular)
    flags = [bool(payload["desk_frame"].get("valheim_fire")) for _, payload in run.posts]
    assert flags == [False, True, True, False]


def test_exact_capture_deadline_does_not_skip_a_turn_after_slow_reply(monkeypatch):
    # The synthetic clock starts at 100. At 130.003 the deadline is reached
    # even though subtracting 127.503 first can give just under 2.5.
    run = _run(monkeypatch, [.503] + [.1] * 12)
    assert run.captures == pytest.approx([0.] + [2.503 + i * 2.5 for i in range(12)])
    assert len(run.previews) == 12


def test_no_catch_up_or_resend_after_slow_reply(monkeypatch):
    run = _run(monkeypatch, [.1, 3.9, .2, 0.], compute=.1)
    assert run.captures == [0., 2.5, 8.5, 11.]
    assert [t for t, _ in run.posts] == [.1, 2.6, 8.6, 11.1]
    assert run.previews == [2., 8., 10.5]
    assert run.posts[1][1]["desk_frame"]["bands"] != run.posts[2][1]["desk_frame"]["bands"]


@pytest.mark.parametrize("process", ["another.exe", "stremio.exe", "notepad.exe"])
def test_other_content_keeps_the_existing_wait(monkeypatch, process):
    run = _run(monkeypatch, [.25, .75, 0.], process=process)
    assert [t for t, _ in run.posts] == [0., 2.75, 6.]
    assert not any("valheim_fire" in p.get("desk_frame", {}) for _, p in run.posts)


def test_focus_loss_skips_preview_and_does_not_accelerate_future_frames(monkeypatch):
    run = _run(monkeypatch, [.25, .25, 0.], switched=True)
    assert run.captures == [0., 2.5, 5.25]
    assert not run.previews
    assert all("desk_frame" not in p for _, p in run.posts[1:])


@pytest.mark.parametrize("stop_at,previews", [(1.9, []), (2., []), (2.5, [2.])])
def test_stop_during_each_shortened_wait(monkeypatch, stop_at, previews):
    run = _run(monkeypatch, [.25, 0.], stop_at=stop_at)
    assert run.captures == [0.] and len(run.posts) == 1
    assert run.previews == previews


def test_late_preview_cannot_confirm_a_flash(monkeypatch):
    run = _run(monkeypatch, [.4, 0.], preview_lag=.15)
    assert run.captures == [0., 2.5] and run.previews == [2.]
    assert "valheim_fire" not in run.posts[-1][1]["desk_frame"]


def test_failure_keeps_backoff_and_discards_preview_evidence(monkeypatch):
    run = _run(monkeypatch, [.6, 0.], failed=True)
    assert run.backoffs == [2] and run.captures == [0., 2.6]
    assert not run.previews and "valheim_fire" not in run.posts[1][1]["desk_frame"]


def test_rust_response_keeps_the_existing_fast_tick(monkeypatch):
    run = _run(monkeypatch, [.1, 0.], process="rustclient.exe", rust=True)
    assert [t for t, _ in run.posts] == [0., 2.5]
    assert run.captures == pytest.approx([0.] + [.1 + .2 * i for i in range(1, 13)])
    assert not run.previews
