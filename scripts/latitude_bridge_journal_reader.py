"""Uninstalled fixed-unit capture; no coverage authority or SSH integration.

Only a future trusted publisher may call collect_window with an independently
verified retention/coverage check. Successful journalctl exit is not evidence
of completeness. Neither the raw capture nor exception details may be exposed.
"""

import os
import selectors
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

_LIMIT = 1024 * 1024
_TIMEOUT = 3.0
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_ENV = {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "LC_ALL": "C", "TZ": "UTC",
        "SYSTEMD_PAGER": "cat", "SYSTEMD_COLORS": "0", "SYSTEMD_URLIFY": "0"}


class CaptureError(ValueError):
    def __init__(self):
        super().__init__("journal capture unavailable")


def _argv(end):
    if type(end) is not datetime or end.tzinfo is not timezone.utc or end.microsecond:
        raise CaptureError()
    delta = end - _EPOCH
    seconds = delta.days * 86400 + delta.seconds
    if seconds < 900:
        raise CaptureError()
    # journalctl --until is inclusive. Use the final microsecond of [start,end).
    return ["/usr/bin/journalctl", "--user", "--user-unit=home-hub.service",
            "--no-pager", "--no-tail", "--utc", "--output=json",
            "--output-fields=PRIORITY,MESSAGE", f"--since=@{seconds - 900}",
            f"--until=@{seconds - 1}.999999"]


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise CaptureError()
    return remaining


def _drain(process, deadline):
    output = bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ, False)
        selector.register(process.stderr, selectors.EVENT_READ, True)
        while selector.get_map():
            events = selector.select(_remaining(deadline))
            if not events:
                raise CaptureError()
            for key, _ in events:
                # Any stderr, including a permission warning, invalidates capture.
                chunk = os.read(key.fd, 1 if key.data else min(8192, _LIMIT + 1 - len(output)))
                if not chunk:
                    selector.unregister(key.fileobj)
                elif key.data:
                    raise CaptureError()
                else:
                    output.extend(chunk)
                    if len(output) > _LIMIT:
                        raise CaptureError()
        if process.wait(timeout=_remaining(deadline)) != 0:
            raise CaptureError()
    return bytes(output)


def _capture(end, runtime_directory=None):
    """Private bounded capture. Only the fixed command can be invoked here."""
    if sys.platform != "linux":
        raise CaptureError()
    argv = _argv(end)
    env = dict(_ENV)
    if runtime_directory is not None:
        if (type(runtime_directory) is not str or not runtime_directory.startswith("/run/user/")
                or not runtime_directory[10:].isdigit()):
            raise CaptureError()
        env.update(XDG_RUNTIME_DIR=runtime_directory,
                   DBUS_SESSION_BUS_ADDRESS="unix:path=" + runtime_directory + "/bus")
    deadline = time.monotonic() + _TIMEOUT
    process = None
    result = None
    clean = True
    try:
        process = subprocess.Popen(argv, cwd="/", env=env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   close_fds=True, shell=False)
        result = _drain(process, deadline)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    finally:
        if process is not None:
            try:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=0.25)
            except (OSError, subprocess.TimeoutExpired):
                clean = False
            for pipe in (process.stdout, process.stderr):
                try:
                    if pipe is not None:
                        pipe.close()
                except OSError:
                    clean = False
    if result is None or not clean:
        raise CaptureError() from None
    return result


def _now():
    return datetime.now(timezone.utc)


def collect_window(*, coverage_check=None, runtime_directory=None):
    """Return counts only if trusted external coverage evidence is affirmative.

    The check must independently establish complete scope/retention and clock
    coverage for the exact half-open interval before and after capture. This
    module implements no such check; do not substitute a constant True or wire
    into production. A future supervisor must enforce a hard process-tree bound.
    """
    from scripts import latitude_bridge_journal as journal

    try:
        end = _now().replace(microsecond=0)
        start = end - timedelta(minutes=15)
        if coverage_check is None or coverage_check(start, end) is not True:
            raise CaptureError()
        # Empty captures are conservative unavailable, even with coverage supplied.
        # Real MESSAGE is classified only in-process, never persisted or returned.
        raw = _capture(end) if runtime_directory is None else _capture(end, runtime_directory)
        if coverage_check(start, end) is not True:
            raise CaptureError()
        projected = journal.project_capture(raw)
        return journal.summarize(projected, start=start, end=end, now=_now(),
                                 complete=True, truncated=False)
    except Exception:
        pass
    raise CaptureError() from None
