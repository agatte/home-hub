"""Isolated serving-worker admission candidate for ordinary HOME startup."""

import os
import stat
import sys
from importlib import import_module
from pathlib import Path

from backend.paths import DATA_DIR


def _acquire_writer() -> int:
    """Take the nonblocking writer slot on the stable sidecar inode."""
    if sys.platform != "linux":
        raise SystemExit("Worker admission candidate requires Linux flock")
    import fcntl

    lock_path = DATA_DIR / "home_hub.db.writer.lock"
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        opened = os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode):
            raise OSError("Writer lock is not a regular file")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        named = lock_path.lstat()
        if named.st_nlink != 1 or not os.path.samestat(opened, named):
            raise OSError("Writer lock inode is not stable")
    except BaseException:
        os.close(fd)
        raise
    return fd


def _require_ordinary_home() -> None:
    state_dir = Path.home() / ".local" / "state" / "home-hub"
    try:
        state = state_dir.lstat()
    except FileNotFoundError:
        return  # No legacy host state directory on a fresh HOME start.
    if not stat.S_ISDIR(state.st_mode):
        raise OSError("Host state path is not a directory")
    for marker in ("travel-mode", "returning-home"):
        try:
            (state_dir / marker).lstat()
        except FileNotFoundError:
            continue
        raise SystemExit(f"Worker admission candidate refuses {marker}")


def create_app():
    """Called by Uvicorn Config.load in each serving process, before lifespan."""
    try:
        fd = _acquire_writer()
    except BlockingIOError:
        raise SystemExit("Worker admission refused: database writer slot busy") from None
    except OSError:
        raise SystemExit("Worker admission refused: database writer slot unavailable") from None

    validated = False
    try:
        _require_ordinary_home()
        validated = True
    except OSError:
        raise SystemExit("Worker admission refused: host state unavailable") from None
    finally:
        if not validated:
            os.close(fd)

    # Intentionally leave the non-inheritable raw fd to process exit. Import or
    # startup can fail after starting work, and lifespan has a bounded drain.
    return import_module("backend.main").app
