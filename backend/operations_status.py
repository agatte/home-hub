"""Fixed, bounded observations of the local HomeHub checkout and user units."""

from __future__ import annotations

import os
from pathlib import Path
import re
import selectors
import stat
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
SERVICES = (
    "home-hub.service", "home-hub-guest-gateway.service", "home-hub-ambient.service",
    "home-hub-tunnel.service", "home-hub-latitude-streaming.service",
    "home-hub-kiosk-recycle.timer", "night-mail.path", "night-mail.service",
)
_STATES = {"active", "reloading", "inactive", "failed", "activating", "deactivating",
           "maintenance", "refreshing"}
_GIT = ("/usr/bin/git", "--no-optional-locks", "-c", "core.fsmonitor=false",
        "-c", "core.hooksPath=/dev/null", "-c", "core.untrackedCache=false")
_SHA = re.compile(r"[0-9a-f]{40}")


def _read(argv: tuple[str, ...], deadline: float, limit: int = 4096) -> bytes | None:
    """Use one shared wall budget and discard all error output."""
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_NO_LAZY_FETCH": "1",
           "GIT_ALLOW_PROTOCOL": "", "GIT_TERMINAL_PROMPT": "0",
           "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{os.getuid()}/bus",
           "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"}
    if time.monotonic() >= deadline:
        return None
    try:
        with subprocess.Popen(argv, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(proc.stdout, selectors.EVENT_READ)
                    out = bytearray()
                    while len(out) <= limit:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0 or not selector.select(remaining):
                            return None
                        part = os.read(proc.stdout.fileno(), min(8192, limit + 1 - len(out)))
                        if not part:
                            if proc.wait(timeout=max(0, deadline - time.monotonic())) == 0:
                                return bytes(out)
                            return None
                        out.extend(part)
            finally:
                if proc.poll() is None:
                    proc.kill()
    except (OSError, subprocess.TimeoutExpired):
        return None
    return None


def _sha(value: object) -> str | None:
    return value if isinstance(value, str) and _SHA.fullmatch(value) and value != "0"*40 else None


def _marker() -> str | None:
    try:
        fd = os.open(ROOT / ".last-deployed-sha", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            if stat.S_ISREG(os.fstat(fd).st_mode):
                return _sha(os.read(fd, 42).removesuffix(b"\n").decode("ascii"))
        finally:
            os.close(fd)
    except (OSError, UnicodeError):
        pass
    return None


def _refs(deadline: float) -> dict:
    def ref(name):
        data = _read((*_GIT, "rev-parse", "--verify", name), deadline)
        return _sha(data.removesuffix(b"\n").decode("ascii", "replace")) if data else None

    branch = _read((*_GIT, "rev-parse", "--symbolic-full-name", "HEAD"), deadline)
    return {"checkout": ref("HEAD"), "tracking": ref("refs/remotes/origin/master"),
            "branch_master": branch == b"refs/heads/master\n" if branch else None,
            "marker": _marker()}


def _clean(deadline: float) -> bool | None:
    # Never run a configured external clean filter or descend into submodules.
    keys = _read((*_GIT, "config", "--name-only", "--list"), deadline, 16384)
    if keys is None or any(k.lower().startswith(b"filter.") for k in keys.splitlines()):
        return None
    index = _read((*_GIT, "ls-files", "-v", "--stage", "-z"), deadline, 524288)
    if not index or not index.endswith(b"\0") or not all(
        row.startswith((b"H 100644 ", b"H 100755 ", b"H 120000 "))
        for row in index[:-1].split(b"\0")
    ):
        return None  # Sparse/assume-unchanged, gitlink or unmerged index.
    data = _read((*_GIT, "status", "--porcelain=v1", "-uno", "--ignore-submodules=all",
                  "--no-renames"), deadline)
    return data == b"" if data is not None else None


def _services(deadline: float) -> dict:
    result = {unit: dict(state=None, transition_us=None, run_id=None) for unit in SERVICES}
    data = _read(("/usr/bin/systemctl", "--user", "show", "--no-pager", "--all",
                  "--property=Id,LoadState,ActiveState,StateChangeTimestampMonotonic,InvocationID,MainPID",
                  *SERVICES), deadline, 16384)
    if not data:
        return result
    seen = set()
    for block in data.decode("ascii", "replace").strip().split("\n\n"):
        pairs = [line.partition("=") for line in block.splitlines()]
        values = {key: value for key, sep, value in pairs if sep}
        name = values.get("Id")
        if name not in result:
            continue
        if name in seen or len(values) != len(pairs):
            result[name] = dict(state=None, transition_us=None, run_id=None)
            seen.add(name)
            continue
        seen.add(name)
        if values.get("LoadState") != "loaded" or values.get("ActiveState") not in _STATES:
            continue
        if name == SERVICES[0] and values.get("MainPID") != str(os.getpid()):
            continue
        transition = values.get("StateChangeTimestampMonotonic", "")
        invocation = values.get("InvocationID", "")
        result[name] = {
            "state": values["ActiveState"],
            "transition_us": int(transition) if re.fullmatch(r"[1-9][0-9]{0,15}", transition) else None,
            "run_id": invocation if re.fullmatch(r"[0-9a-f]{32}", invocation) and invocation != "0"*32 else None,
        }
    return result


def collect_status(startup_sha: str | None) -> dict:
    """Snapshot only. Tracking refers to the last local fetch, never the network."""
    if sys.platform != "linux":
        return dict(checkout=None, marker=None, tracking=None, startup=_sha(startup_sha),
                    branch_master=None, tracked_clean=None,
                    services={u: dict(state=None, transition_us=None, run_id=None) for u in SERVICES})
    deadline = time.monotonic() + 1.8
    before = _refs(deadline)
    services = _services(deadline)
    clean = _clean(deadline)
    after = _refs(deadline)
    if before != after or not after["checkout"] or time.monotonic() >= deadline:
        clean = None
    return {**after, "startup": _sha(startup_sha), "tracked_clean": clean, "services": services}
