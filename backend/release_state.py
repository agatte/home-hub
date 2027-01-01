"""Append-only release receipts shared by the independent worker and the app."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat
import time

_ALLOWED = {
    "queued": {"checking", "uncertain"},
    "checking": {"deploying", "blocked", "uncertain"},
    "deploying": {"verified", "failed", "uncertain"},
    "verified": set(), "blocked": set(), "failed": set(), "uncertain": set(),
}
_FIELDS = {"base", "target", "run", "timestamp", "updated_at", "phase", "reason"}
_REASONS = {None, "lock", "checkout", "services", "hold", "health", "assets",
            "dependencies", "fetch", "scope", "deploy", "journal"}


def _valid(row):
    return (
        isinstance(row, dict) and set(row) == _FIELDS
        and all(isinstance(row[k], str) and re.fullmatch("[0-9a-f]{40}", row[k])
                for k in ("base", "target"))
        and row["target"] != row["base"]
        and isinstance(row["run"], str) and re.fullmatch("[1-9][0-9]{0,19}", row["run"])
        and all(type(row[k]) is int and 0 < row[k] < 10**11 for k in ("timestamp", "updated_at"))
        and row["reason"] in _REASONS
        and isinstance(row["phase"], str) and row["phase"] in _ALLOWED
    )


@contextmanager
def _locked(write):
    import fcntl

    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
    parent = os.open(Path.home() / ".config", flags)
    try:
        folder = os.open("home-hub", flags, dir_fd=parent)
    finally:
        os.close(parent)
    try:
        info = os.fstat(folder)
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise PermissionError
        # Directory lock covers first creation too. Readers never create a file.
        deadline = time.monotonic() + 1.0
        while True:
            try:
                fcntl.flock(folder, (fcntl.LOCK_EX if write else fcntl.LOCK_SH) | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.02)
        yield folder
    finally:
        os.close(folder)


_FILE = "routine-releases.v1.jsonl"


def _check(fd):
    st = os.fstat(fd)
    if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid()
            or stat.S_IMODE(st.st_mode) != 0o600 or st.st_size > 8_000_000):
        raise ValueError
    return st.st_size


def _last(folder):
    try:
        fd = os.open(_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    except FileNotFoundError:
        return None
    try:
        length = _check(fd)
        data = os.pread(fd, 1024, max(length - 1024, 0))
        if not data.endswith(b"\n"):
            raise ValueError
        row = json.loads(data[:-1].split(b"\n")[-1])
        if not _valid(row):
            raise ValueError
        return row
    finally:
        os.close(fd)


def _append(folder, row, first=False):
    if not _valid(row):
        raise ValueError
    data = (json.dumps(row, separators=(",", ":")) + "\n").encode("ascii")
    flags = os.O_APPEND | os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    if first:
        flags |= os.O_CREAT | os.O_EXCL
    fd = os.open(_FILE, flags, 0o600, dir_fd=folder)
    try:
        _check(fd)
        if os.write(fd, data) != len(data):
            raise OSError
        os.fsync(fd)
    finally:
        os.close(fd)
    os.fsync(folder)


def snapshot():
    try:
        with _locked(False) as folder:
            return _last(folder)
    except (ImportError, AttributeError, OSError, ValueError, TypeError, RecursionError):
        return {"phase": "unknown"}


def reserve(base, target, run, timestamp):
    now = int(time.time())
    try:
        with _locked(True) as folder:
            old = _last(folder)
            issued = int(timestamp)
            if abs(now-issued) > 60:
                return False
            if old and (old["phase"] not in ("verified", "blocked")
                        or issued <= old["timestamp"] or (old["target"] == target and old["phase"] != "blocked")):
                return False
            _append(folder, dict(base=base, target=target, run=run, timestamp=issued,
                                 updated_at=now, phase="queued", reason=None), first=old is None)
            return True
    except (ImportError, AttributeError, OSError, ValueError, TypeError, RecursionError):
        return False


def transition(base, target, phase, reason=None):
    try:
        with _locked(True) as folder:
            old = _last(folder)
            if (not old or old["base"] != base or old["target"] != target
                    or phase not in _ALLOWED[old["phase"]]):
                return False
            _append(folder, {**old, "phase": phase, "reason": reason, "updated_at": int(time.time())})
            return True
    except (ImportError, AttributeError, OSError, ValueError, TypeError, RecursionError):
        return False
