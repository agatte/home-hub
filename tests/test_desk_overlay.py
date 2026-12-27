from __future__ import annotations

import ctypes
import sys
from collections import deque
from ctypes import wintypes
from uuid import uuid4

import pytest

from backend.services.pc_agent import desk_overlay as overlay


def test_color_strips_and_fallback_are_validated_and_ordered():
    data = {
        "screen_points": ["#ABCD00", "bad", "#0000ff", "#123456", "#000000", "#FFFFFF"],
        "hue_points": ["#fff", "invalid"],
        "hue_rgb": [255, 0, 16],
    }
    assert overlay._swatches(data, "screen") == ["#ABCD00", "#0000ff", "#123456", "#000000"]
    assert overlay._swatches(data, "hue") == ["#ff0010"]
    assert overlay._swatches({"screen_rgb": [False, -1, 256]}, "screen") == []


def test_lamps_show_explicit_off_zero_and_unknown_separately():
    data = {
        "lamps": [
            {"name": "Support 1", "on": False, "brightness_pct": 0, "ct_kelvin": 2800},
            {"name": "Gradient", "on": True, "color": "#2367BC", "brightness_pct": 34.5},
            {"name": "Support 2", "on": "unknown", "brightness_pct": -1, "ct_kelvin": 0},
            {"name": "Extra"},
        ],
    }
    assert list(overlay._lamps(data)) == [
        ("Support 1", None, "Off", "0%", "2800 K"),
        ("Gradient", "#2367BC", "On", "34.5%", "—"),
        ("Support 2", None, "—", "—", "—"),
    ]
    assert len(list(overlay._lamps({}))) == 3


def test_freshness_and_ages_distinguish_waiting_stale_and_unknown():
    assert overlay._freshness(None, 0, False) == ("WAITING", "Waiting for first reading")
    assert overlay._freshness({"stale": False, "reason": "Held"}, 2, False) == (
        "CURRENT", "Held",
    )
    assert overlay._freshness({"stale": True, "reason": "Expired"}, 1, False) == (
        "STALE", "Expired",
    )
    assert overlay._freshness({"stale": False}, 6, False) == ("STALE", "Waiting for new data")
    assert overlay._freshness({"stale": False}, 2, True) == ("STALE", "Status read failed")
    assert overlay._freshness({}, 2, False) == ("UNKNOWN", "—")
    assert overlay._age(2.2, 1.9) == "4s"
    assert overlay._age(-1, 0) == overlay._age(float("nan"), 0) == "—"


def test_worker_waits_two_seconds_between_starts_and_continues_after_error(monkeypatch):
    clock = 10.0
    starts, samples = [], deque()
    monkeypatch.setattr(overlay.time, "monotonic", lambda: clock)

    class Stop:
        def is_set(self):
            return len(starts) == 3

        def wait(self, delay):
            nonlocal clock
            clock += delay

    def fetch():
        nonlocal clock
        starts.append(clock)
        clock += 0.25
        if len(starts) == 2:
            raise TimeoutError("disposable callback")
        return {"desk": True}

    overlay._poll(fetch, samples, Stop())
    assert starts == [10, 12, 14]
    assert list(samples) == [({"desk": True}, 10), (None, 12), ({"desk": True}, 14)]


def test_slow_first_response_is_already_stale(monkeypatch):
    clock = 10.0
    samples = deque()
    monkeypatch.setattr(overlay.time, "monotonic", lambda: clock)

    class Stop:
        def is_set(self):
            return bool(samples)

        def wait(self, delay):
            assert delay == 0

    def fetch():
        nonlocal clock
        clock += 7
        return {"stale": False, "age_s": 2}

    overlay._poll(fetch, samples, Stop())
    data, sampled_at = samples.pop()
    assert overlay._freshness(data, clock - sampled_at, False)[0] == "STALE"
    assert overlay._age(data["age_s"], clock - sampled_at) == "9s"


@pytest.mark.skipif(sys.platform != "win32", reason="requires Windows named events")
def test_second_launch_signals_only_existing_instance(monkeypatch):
    monkeypatch.setattr(overlay, "_TOGGLE_EVENT", rf"Local\HomeHubDeskMonitor-{uuid4()}")
    launches = []
    assert not overlay.stop_if_running()

    def fetch():
        pytest.fail("the toggle process must not call fetch")

    def fake_show(parent_fetch, kernel, toggle, timeout, parent):
        assert parent_fetch is fetch
        launches.append(timeout)
        assert kernel.WaitForSingleObject(toggle, 0) == overlay._WAIT_TIMEOUT
        if timeout == 900:
            overlay.run(fetch)
        else:
            assert overlay.stop_if_running()
        assert kernel.WaitForSingleObject(toggle, 0) == 0

    monkeypatch.setattr(overlay, "_show", fake_show)
    overlay.run(fetch)
    overlay.run(fetch, timeout_s=0.1)
    assert launches == [900, 0.1]
    assert not overlay.stop_if_running()


def _run_hidden_check(case):
    # Tk binds native windows to its thread. A short-lived interpreter lets
    # Windows release that desktop even if initialization or an assertion fails.
    import subprocess
    from pathlib import Path

    pytest.importorskip("tkinter")
    subprocess.run(
        # Ignore PYTHONOPTIMIZE so child assertions cannot silently disappear.
        [sys.executable, "-E", "-B", "-m", "tests.test_desk_overlay", case],
        cwd=Path(__file__).resolve().parents[1], creationflags=subprocess.CREATE_NO_WINDOW,
        check=True, timeout=20,
    )


@pytest.mark.skipif(sys.platform != "win32", reason="requires Windows Tk")
def test_window_bounds_and_styles_are_applied_before_mapping():
    _run_hidden_check("bounds")


def _check_window(sign_in_root, tk, user):
    # Tk 8.6.15 activates its first window, even when withdrawn. Real sign-in
    # precedes the overlay. Give the test a known active window and keyboard target.
    reference = tk.Toplevel(sign_in_root)
    reference.update()
    reference_hwnd = int(reference.wm_frame(), 0)
    activate = overlay._bind(user, "SetActiveWindow", wintypes.HWND, wintypes.HWND)
    active = overlay._bind(user, "GetActiveWindow", wintypes.HWND)
    focus = overlay._bind(user, "GetFocus", wintypes.HWND)
    activate(reference_hwnd)
    reference.update()
    focused = focus()
    assert active() == reference_hwnd and focused
    get_rect = overlay._bind(user, "GetWindowRect", wintypes.BOOL,
                             wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    foreground = overlay._bind(user, "GetForegroundWindow", wintypes.HWND)
    window_visible = overlay._bind(user, "IsWindowVisible", wintypes.BOOL, wintypes.HWND)
    window_enabled = overlay._bind(user, "IsWindowEnabled", wintypes.BOOL, wintypes.HWND)
    find_window = overlay._bind(user, "FindWindowW", wintypes.HWND,
                                wintypes.LPCWSTR, wintypes.LPCWSTR)
    get_text = overlay._bind(user, "GetWindowTextW", ctypes.c_int, wintypes.HWND,
                             wintypes.LPWSTR, ctypes.c_int)
    prior = overlay._checked(user.SetThreadDpiAwarenessContext(overlay._DPI_PER_MONITOR_V2))
    try:
        before = foreground()
        root = tk.Toplevel(sign_in_root)
        try:
            overlay._prepare_window(root, user)
            panel = overlay._Panel(root, tk)
            panel.draw({"reason": "long " * 40, "stale": False}, 0, False)
            hwnd = int(root.wm_frame(), 0)
            styles = user.get_style(hwnd, overlay._GWL_EXSTYLE)
            title = ctypes.create_unicode_buffer(64)
            assert get_text(hwnd, title, len(title)) > 0
            assert title.value == overlay.TITLE
            assert find_window(None, overlay.TITLE) == hwnd
            assert styles & overlay._EX_STYLE == overlay._EX_STYLE
            assert styles & overlay._WS_EX_APPWINDOW == 0
            assert not window_enabled(hwnd)
            assert not window_visible(hwnd)
            assert foreground() == before
            assert active() == reference_hwnd
            assert focus() == focused
            rect = wintypes.RECT()
            assert get_rect(hwnd, ctypes.byref(rect))
            assert (rect.left, rect.top, rect.right, rect.bottom) == (16, 16, 392, 276)
        finally:
            root.destroy()
    finally:
        user.SetThreadDpiAwarenessContext(prior)


@pytest.mark.skipif(sys.platform != "win32", reason="requires Windows Tk")
def test_timeout_closes_hidden_overlay_even_while_callback_is_pending():
    _run_hidden_check("timeout")


def _check_timeout(sign_in_root, tk, monkeypatch):
    from threading import Event

    real_tk = tk.Toplevel
    began, release, finished = Event(), Event(), Event()

    def keep_hidden(parent):
        root = real_tk(parent)
        root.deiconify = lambda: None
        return root

    def fetch():
        began.set()
        release.wait(5)
        finished.set()
        return {}

    monkeypatch.setattr(tk, "Toplevel", keep_hidden)
    monkeypatch.setattr(overlay, "_TOGGLE_EVENT", rf"Local\HomeHubDeskMonitor-{uuid4()}")
    try:
        overlay.run(fetch, timeout_s=0.25, parent=sign_in_root)
        assert began.is_set()
        assert not finished.is_set()
    finally:
        release.set()
    assert finished.wait(1)


def _run_on_private_desktop(case):
    import tkinter as tk

    user = overlay._user_api()
    create = overlay._bind(user, "CreateDesktopW", wintypes.HANDLE, wintypes.LPCWSTR,
                           wintypes.LPCWSTR, wintypes.LPVOID, wintypes.DWORD,
                           wintypes.DWORD, wintypes.LPVOID)
    attach = overlay._bind(user, "SetThreadDesktop", wintypes.BOOL, wintypes.HANDLE)
    info = overlay._bind(user, "GetUserObjectInformationW", wintypes.BOOL, wintypes.HANDLE,
                         ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, wintypes.LPDWORD)
    # Read objects, create windows and write objects. No desktop switch access.
    access = 0x0001 | 0x0002 | 0x0080
    desktop = overlay._checked(create(f"HomeHubTest-{uuid4()}", None, None, 0, access, None))
    overlay._checked(attach(desktop))
    receives_input = wintypes.BOOL()
    uoi_io = 6
    overlay._checked(info(desktop, uoi_io, ctypes.byref(receives_input),
                          ctypes.sizeof(receives_input), None))
    if receives_input.value:
        raise RuntimeError("Refusing to run the overlay check on the input desktop")

    root = tk.Tk()
    root.withdraw()
    try:
        if case == "bounds":
            _check_window(root, tk, user)
        elif case == "timeout":
            with pytest.MonkeyPatch.context() as patch:
                _check_timeout(root, tk, patch)
        else:
            raise ValueError(case)
    finally:
        root.destroy()


if __name__ == "__main__":
    _run_on_private_desktop(sys.argv[1])
