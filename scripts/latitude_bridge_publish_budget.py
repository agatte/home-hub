"""Private Linux publisher phase isolation; no request, exec or IPC interface.

The fixed single-threaded publisher forks its own read-only phase. A bounded
anonymous pipe carries JSON only. This is fault isolation, not a replacement for
the installed manager's hard full-tree bound (notably uninterruptible syscalls).
"""

import json
import os
import select
import signal
import sys
import time

LIMIT = 8192
CLEANUP = .1
COLLECTION = 10.0  # leaves 2 seconds toward the <=12s publication target


def _exited(pid):
    """Observe exit without releasing the child's PID reservation."""
    return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None


def _cleanup(pid, deadline):
    """Kill our session/group and child; bounded nonblocking reap, never join."""
    try:
        _exited(pid)  # ECHILD means we no longer own this numeric identity.
    except OSError:
        return False
    ok = True
    for kill, target in ((os.killpg, pid), (os.kill, pid)):
        try:
            kill(target, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except OSError:
            ok = False
    while True:
        try:
            found, status = os.waitpid(pid, os.WNOHANG)
        except (OSError, ChildProcessError):
            return False
        if found:
            return ok and os.waitstatus_to_exitcode(status) == 0
        if time.monotonic() >= deadline:
            return False
        time.sleep(min(.005, max(0, deadline - time.monotonic())))


def run(callback, deadline):
    """Internal callbacks only; fail unknown on timeout, bad JSON or cleanup.

    No fallback runs a potentially stuck phase in the publisher on other OSes.
    The caller validates the returned projection before using any claims.
    """
    if sys.platform != "linux" or time.monotonic() >= deadline:
        return None
    # This fixed publisher is single-threaded and owns its child waits. An
    # ignored/handled SIGCHLD could otherwise release the PID asynchronously.
    if signal.getsignal(signal.SIGCHLD) != signal.SIG_DFL:
        return None
    reader = writer = pid = None
    result = None
    cleaned = False
    try:
        reader, writer = os.pipe2(os.O_CLOEXEC | os.O_NONBLOCK)
        pid = os.fork()
        if pid == 0:
            try:
                os.close(reader)
                os.setsid()
                raw = json.dumps(callback(), separators=(",", ":"),
                                 allow_nan=False).encode("ascii")
                if not 0 < len(raw) <= LIMIT:
                    os._exit(1)
                offset = 0
                while offset < len(raw):
                    if time.monotonic() >= deadline:
                        os._exit(1)
                    if select.select([], [writer], [], max(0, deadline - time.monotonic()))[1]:
                        offset += os.write(writer, raw[offset:])
                os.close(writer)
                os._exit(0)
            except BaseException:
                os._exit(1)
        fd, writer = writer, None
        os.close(fd)  # Never retry an uncertain close on Linux.
        raw = bytearray()
        while time.monotonic() < deadline:
            if not select.select([reader], [], [], max(0, deadline - time.monotonic()))[0]:
                break
            chunk = os.read(reader, LIMIT + 1 - len(raw))
            if not chunk:
                # Wait for normal exit before cleanup; no unbounded wait and
                # no acceptance of output from a still-running phase.
                while time.monotonic() < deadline:
                    if _exited(pid):
                        # Signal while the unreaped child still reserves the
                        # identity. Never signal a potentially reaped PID.
                        cleaned = _kill_group(pid)
                        child, pid = pid, None
                        found, status = os.waitpid(child, os.WNOHANG)
                        if (found == child and cleaned
                                and os.waitstatus_to_exitcode(status) == 0):
                            result = json.loads(raw, parse_constant=_invalid,
                                                object_pairs_hook=_pairs)
                        break
                    time.sleep(.001)
                break
            raw.extend(chunk)
            if len(raw) > LIMIT:
                break
    except (OSError, ValueError, TypeError):
        result = None
    finally:
        if pid is not None:
            _cleanup(pid, time.monotonic() + CLEANUP)
        for fd in (reader, writer):
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    cleaned = False
    return result if cleaned else None


def _kill_group(pid):
    try:
        os.killpg(pid, signal.SIGKILL)
        return True
    except ProcessLookupError:
        return True
    except OSError:
        return False


def _invalid(_):
    raise ValueError()


def _pairs(rows):
    result = {}
    for key, value in rows:
        if key in result:
            raise ValueError()
        result[key] = value
    return result
