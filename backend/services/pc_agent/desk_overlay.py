"""Optional local, read-only desk monitor. The caller supplies the data."""

from __future__ import annotations

import ctypes
import math
import re
import sys
import time
from collections import deque
from collections.abc import Callable
from ctypes import wintypes
from threading import Event, Thread

TITLE = "HomeHub Desk Monitor"
LEFT, TOP, WIDTH, HEIGHT = 16, 16, 376, 260
DEFAULT_TIMEOUT_S = 15 * 60
POLL_SECONDS = 2
STALE_AFTER_SECONDS = 3 * POLL_SECONDS

_TOGGLE_EVENT = r"Local\HomeHubDeskMonitorToggle"
_ERROR_ALREADY_EXISTS = 183
_ERROR_FILE_NOT_FOUND = 2
_EVENT_MODIFY_STATE = 0x0002
_WAIT_TIMEOUT = 258
_DPI_PER_MONITOR_V2 = -4
_GWL_EXSTYLE = -20
_WS_EX_NOACTIVATE = 0x08000000
_WS_EX_LAYERED = 0x00080000
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_TRANSPARENT = 0x00000020
_WS_EX_APPWINDOW = 0x00040000
_EX_STYLE = _WS_EX_NOACTIVATE | _WS_EX_LAYERED | _WS_EX_TOOLWINDOW | _WS_EX_TRANSPARENT
_HWND_TOPMOST = -1
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020
_SWP_NOOWNERZORDER = 0x0200
_LWA_ALPHA = 0x02

_BG = "#131922"
_TEXT = "#EFF4FB"
_MUTED = "#B0BBCB"
_LINE = "#354356"
_AMBER = "#FFD08C"
_TEAL = "#A3E0CB"
_UNKNOWN = "—"
_COLOR_PATTERN = re.compile(r"#[0-9A-Fa-f]{6}")


def _bind(dll, name, restype, *argtypes):
    function = getattr(dll, name)
    function.restype = restype
    function.argtypes = argtypes
    return function


def _kernel_api():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _bind(kernel, "CreateEventW", wintypes.HANDLE, ctypes.c_void_p, wintypes.BOOL,
          wintypes.BOOL, wintypes.LPCWSTR)
    _bind(kernel, "OpenEventW", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL,
          wintypes.LPCWSTR)
    _bind(kernel, "SetEvent", wintypes.BOOL, wintypes.HANDLE)
    _bind(kernel, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
    _bind(kernel, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
    return kernel


def _user_api():
    user = ctypes.WinDLL("user32", use_last_error=True)
    _bind(user, "SetThreadDpiAwarenessContext", wintypes.HANDLE, wintypes.HANDLE)
    # Get/SetWindowLongPtrW are macros for Get/SetWindowLongW on 32-bit Windows.
    suffix = "PtrW" if ctypes.sizeof(ctypes.c_void_p) == 8 else "W"
    user.get_style = _bind(user, "GetWindowLong" + suffix, ctypes.c_ssize_t,
                           wintypes.HWND, ctypes.c_int)
    user.set_style = _bind(user, "SetWindowLong" + suffix, ctypes.c_ssize_t,
                           wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t)
    _bind(user, "SetLayeredWindowAttributes", wintypes.BOOL, wintypes.HWND, wintypes.DWORD,
          wintypes.BYTE, wintypes.DWORD)
    _bind(user, "SetWindowPos", wintypes.BOOL, wintypes.HWND, wintypes.HWND, ctypes.c_int,
          ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT)
    return user


def _checked(result):
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return result


def _place_window(user, hwnd, alpha):
    style = user.get_style(hwnd, _GWL_EXSTYLE)
    ctypes.set_last_error(0)
    previous = user.set_style(hwnd, _GWL_EXSTYLE, (style | _EX_STYLE) & ~_WS_EX_APPWINDOW)
    if not previous and ctypes.get_last_error():
        raise ctypes.WinError(ctypes.get_last_error())
    # A layered window with WS_EX_TRANSPARENT passes mouse input through to other processes.
    _checked(user.SetLayeredWindowAttributes(hwnd, 0, alpha, _LWA_ALPHA))
    _checked(user.SetWindowPos(
        hwnd, _HWND_TOPMOST, LEFT, TOP, WIDTH, HEIGHT,
        _SWP_NOACTIVATE | _SWP_FRAMECHANGED | _SWP_NOOWNERZORDER,
    ))


def _prepare_window(root, user):
    root.withdraw()
    root.title(TITLE)
    root.overrideredirect(True)
    root.attributes("-disabled", True)
    root.geometry(f"{WIDTH}x{HEIGHT}+{LEFT}+{TOP}")
    root.update_idletasks()
    _place_window(user, int(root.wm_frame(), 0), alpha=0)


def _poll(fetch, inbox, stop):
    while not stop.is_set():
        started_at = time.monotonic()
        try:
            snapshot = fetch()
            if not isinstance(snapshot, dict):
                snapshot = None
        except Exception:
            snapshot = None
        # Include time spent inside fetch when aging its readings.
        inbox.append((snapshot, started_at))
        stop.wait(max(0, POLL_SECONDS - (time.monotonic() - started_at)))


def _text(value, default=_UNKNOWN):
    if isinstance(value, str):
        return " ".join(value.split())[:160] or default
    if isinstance(value, bool):
        return "On" if value else "Off"
    return default


def _number(value, minimum=0, maximum=math.inf):
    if type(value) in (int, float) and minimum <= value <= maximum and value != math.inf:
        return value
    return None


def _color(value):
    return value if isinstance(value, str) and _COLOR_PATTERN.fullmatch(value) else None


def _swatches(data, field):
    points = data.get(f"{field}_points")
    if isinstance(points, (tuple, list)):
        colors = [value for value in points[:5] if _color(value)]
        if colors:
            return colors
    rgb = data.get(f"{field}_rgb")
    if isinstance(rgb, (tuple, list)) and len(rgb) == 3 and all(
        type(channel) is int and 0 <= channel <= 255 for channel in rgb
    ):
        return ["#{:02x}{:02x}{:02x}".format(*rgb)]
    return []


def _lamps(data):
    lamps = data.get("lamps")
    if not isinstance(lamps, (list, tuple)):
        lamps = []
    for index in range(3):
        lamp = lamps[index] if index < len(lamps) else None
        if not isinstance(lamp, dict):
            lamp = {}
        brightness = _number(lamp.get("brightness_pct"), maximum=100)
        kelvin = _number(lamp.get("ct_kelvin"), minimum=1, maximum=100_000)
        on = lamp.get("on")
        yield (
            _text(lamp.get("name"), f"Lamp {index + 1}"),
            _color(lamp.get("color")),
            _text(on) if isinstance(on, bool) else _UNKNOWN,
            f"{brightness:g}%" if brightness is not None else _UNKNOWN,
            f"{kelvin:g} K" if kelvin is not None else _UNKNOWN,
        )


def _age(value, elapsed):
    seconds = _number(value)
    if seconds is None:
        return _UNKNOWN
    if seconds >= 10_000 or seconds + elapsed >= 10_000:
        return "9999+s"
    return f"{int(seconds + elapsed)}s"


def _freshness(data, elapsed, failed):
    if failed:
        return "STALE", "Status read failed"
    if elapsed >= STALE_AFTER_SECONDS:
        return "STALE", "Waiting for new data"
    if data is None:
        return "WAITING", "Waiting for first reading"
    reason = _text(data.get("reason"))
    if data.get("stale") is True:
        return "STALE", reason
    return ("CURRENT" if data.get("stale") is False else "UNKNOWN"), reason


class _Panel:
    def __init__(self, root, tk):
        from tkinter.font import Font

        self.canvas = tk.Canvas(root, background=_BG, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.small = Font(root=root, family="Segoe UI", size=-11)
        self.body = Font(root=root, family="Segoe UI", size=-13)
        self.bold = Font(root=root, family="Segoe UI", size=-13, weight="bold")
        self.title = Font(root=root, family="Segoe UI", size=-17, weight="bold")

    def text(self, x, y, value, *, width=0, font=None, color=_TEXT, anchor="w"):
        font = font or self.body
        if width and font.measure(value) > width:
            while value and font.measure(value + "…") > width:
                value = value[:-1]
            value += "…"
        self.canvas.create_text(x, y, text=value, font=font, fill=color, anchor=anchor)

    def swatches(self, x, colors):
        if not colors:
            self.canvas.create_rectangle(x, 128, x + 163, 147, outline=_LINE, fill=_BG)
            self.text(x + 7, 138, "Unknown", font=self.small, color=_MUTED)
            return
        for index, color in enumerate(colors):
            left = x + (164 * index) // len(colors)
            right = x + (164 * (index + 1)) // len(colors)
            self.canvas.create_rectangle(left, 128, right, 147, fill=color, width=0)

    def draw(self, data, elapsed, failed):
        status, reason = _freshness(data, elapsed, failed)
        data = data or {}
        canvas = self.canvas
        canvas.delete("all")
        canvas.create_rectangle(0, 0, WIDTH - 1, HEIGHT - 1, outline=_LINE)
        canvas.create_line(14, 28, 362, 28, fill=_LINE)
        self.text(14, 14, "Desk monitor", font=self.title)
        color = _TEAL if status == "CURRENT" else _AMBER if status == "STALE" else _MUTED
        self.text(362, 14, status, font=self.bold, color=color, anchor="e")

        for y, fields in (
            (39, ((14, "Room", "room", 162), (194, "Desk", "desk", 162))),
            (74, ((14, "Last foreground", "foreground", 108), (132, "Pending", "pending", 108),
                  (250, "Committed", "committed", 112))),
        ):
            for x, label, key, width in fields:
                self.text(x, y, label, font=self.small, color=_MUTED)
                self.text(x, y + 15, _text(data.get(key)), width=width, font=self.bold)

        screen = _text(data.get("screen_activity"))
        self.text(14, 116, f"Screen / {screen}", width=158, font=self.small, color=_MUTED)
        self.text(194, 116, "Hue readback", font=self.small, color=_MUTED)
        self.text(358, 116, _age(data.get("hue_age_s"), elapsed),
                  font=self.small, color=_MUTED, anchor="e")
        self.swatches(14, _swatches(data, "screen"))
        self.swatches(194, _swatches(data, "hue"))

        for x, label, anchor in (
            (14, "Lamp", "w"), (232, "Power", "w"), (304, "Level", "e"), (362, "CT", "e"),
        ):
            self.text(x, 161, label, font=self.small, color=_MUTED, anchor=anchor)
        for y, (name, color, power, level, kelvin) in zip((179, 199, 219), _lamps(data)):
            canvas.create_rectangle(14, y - 5, 24, y + 5, fill=color or _BG, outline=_LINE)
            self.text(32, y, name, width=190)
            self.text(232, y, power)
            self.text(304, y, level, anchor="e")
            self.text(362, y, kelvin, anchor="e")

        canvas.create_line(14, 233, 362, 233, fill=_LINE)
        self.text(14, 245, f"Frame {_age(data.get('age_s'), elapsed)}", font=self.small)
        self.text(94, 245, reason, width=267, font=self.small, color=_MUTED)


def _show(fetch, kernel, toggle, timeout_s, parent):
    import tkinter as tk

    user = _user_api()
    prior_dpi = _checked(user.SetThreadDpiAwarenessContext(_DPI_PER_MONITOR_V2))
    stop = Event()
    inbox = deque(maxlen=1)
    root = None
    try:
        root = tk.Toplevel(parent) if parent is not None else tk.Tk()
        _prepare_window(root, user)
        panel = _Panel(root, tk)
        panel.draw(None, 0, False)
        deadline = time.monotonic() + timeout_s
        sampled_at = time.monotonic()
        data, failed, last_draw = None, False, None

        def tick():
            nonlocal data, failed, sampled_at, last_draw
            now = time.monotonic()
            wait = kernel.WaitForSingleObject(toggle, 0)
            if wait != _WAIT_TIMEOUT or now >= deadline:
                root.quit()
                return
            if inbox:
                reading, read_started_at = inbox.pop()
                failed = reading is None
                # Failed authorization or transport must clear the shared display.
                data, sampled_at = reading, read_started_at
                last_draw = None
            elapsed = max(0, now - sampled_at)
            draw_key = (int(elapsed), failed)
            if draw_key != last_draw:
                panel.draw(data if elapsed < STALE_AFTER_SECONDS else None, elapsed, failed)
                last_draw = draw_key
            root.after(100, tick)

        # A second launch may already have requested dismissal while Tk initialized.
        if kernel.WaitForSingleObject(toggle, 0) != _WAIT_TIMEOUT:
            return
        root.deiconify()
        root.update_idletasks()
        _place_window(user, int(root.wm_frame(), 0), alpha=255)
        Thread(target=_poll, args=(fetch, inbox, stop), name="desk-monitor-fetch",
               daemon=True).start()
        root.after(0, tick)
        root.mainloop()
    finally:
        stop.set()
        try:
            if root is not None:
                root.destroy()
        finally:
            user.SetThreadDpiAwarenessContext(prior_dpi)


def stop_if_running() -> bool:
    """Dismiss an existing monitor without opening a window or creating an event."""
    if sys.platform != "win32":
        return False
    kernel = _kernel_api()
    toggle = kernel.OpenEventW(_EVENT_MODIFY_STATE, False, _TOGGLE_EVENT)
    if not toggle and ctypes.get_last_error() == _ERROR_FILE_NOT_FOUND:
        return False
    _checked(toggle)
    try:
        _checked(kernel.SetEvent(toggle))
        return True
    finally:
        kernel.CloseHandle(toggle)


def run(fetch: Callable[[], dict], *, timeout_s: float = DEFAULT_TIMEOUT_S, parent=None) -> None:
    """Show or toggle off the desk monitor in the current Windows logon session.

    Call on the main thread of a standalone process. The optional override is
    in seconds. The worker invokes fetch immediately and then every two seconds
    when the callback returns in time. UI shutdown does not wait for a blocked fetch.

    Readings are display-only. Fields: room, desk, foreground (classification),
    pending, committed, age_s, reason, stale, and hue_age_s. screen_points and
    hue_points contain up to five #RRGGBB strings, with screen_rgb and hue_rgb
    as single-color alternatives. lamps is a list of up to three readings
    containing name, on, brightness_pct, ct_kelvin and optional color (#RRGGBB).
    Use None for unknown values.
    """
    if sys.platform != "win32":
        raise RuntimeError("Desk monitor requires Windows")
    if _number(timeout_s, minimum=0, maximum=DEFAULT_TIMEOUT_S) in (None, 0):
        raise ValueError("timeout_s must be greater than zero and at most 900 seconds")

    kernel = _kernel_api()
    ctypes.set_last_error(0)
    toggle = _checked(kernel.CreateEventW(None, True, False, _TOGGLE_EVENT))
    already_running = ctypes.get_last_error() == _ERROR_ALREADY_EXISTS
    try:
        if already_running:
            _checked(kernel.SetEvent(toggle))
            return
        _show(fetch, kernel, toggle, timeout_s, parent)
    finally:
        kernel.CloseHandle(toggle)
