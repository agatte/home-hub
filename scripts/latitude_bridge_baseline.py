"""Offline candidate: compare tracked bytes to an independently trusted manifest.

Not a Git cleanliness oracle. No Git invocation, reader input, publication,
manifest generation, index validation, or production integration is provided.
"""

import hashlib
import os
import re
import stat
import sys
import time
from dataclasses import dataclass
from enum import Enum

_MAX_FILES = 4096
_MAX_FILE = 32 * 1024 * 1024
_MAX_TOTAL = 128 * 1024 * 1024
_DEADLINE = 10.0
_CHUNK = 256 * 1024
_SHA = re.compile(r"[0-9a-f]{64}")


class Result(Enum):
    MATCH = "match"
    DIFFERENT = "different"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ExpectedFile:
    path: str
    size: int
    sha256: str
    executable: bool


def _parts(path):
    if type(path) is not str or not 0 < len(path) <= 512:
        raise ValueError()
    parts = path.split("/")
    if len(parts) > 24 or any(
        not 0 < len(p) <= 255 or p in (".", "..") or p.lower() == ".git"
        or any(not 32 <= ord(c) <= 126 or c in "\\:" for c in p)
        for p in parts
    ):
        raise ValueError()
    return parts


def _validate(entries):
    if type(entries) is not tuple or not 0 < len(entries) <= _MAX_FILES:
        raise ValueError()
    seen = set()
    total = 0
    for entry in entries:
        if type(entry) is not ExpectedFile:
            raise ValueError()
        _parts(entry.path)
        if (entry.path in seen or type(entry.size) is not int
                or not 0 <= entry.size <= _MAX_FILE
                or type(entry.sha256) is not str or not _SHA.fullmatch(entry.sha256)
                or type(entry.executable) is not bool):
            raise ValueError()
        seen.add(entry.path)
        total += entry.size
        if total > _MAX_TOTAL:
            raise ValueError()
    for path in seen:
        parts = path.split("/")
        if any("/".join(parts[:i]) in seen for i in range(1, len(parts))):
            raise ValueError()


def _directory(parent, parts):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.dup(parent)
    try:
        for part in parts:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def _root(path):
    if type(path) is not str or not path.startswith("/"):
        raise ValueError()
    parts = path[1:].split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise ValueError()
    root = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        return _directory(root, parts)
    finally:
        os.close(root)


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _check_deadline(deadline):
    if time.monotonic() >= deadline:
        raise TimeoutError()


def _observe(root, entry, deadline):
    parts = _parts(entry.path)
    parent = _directory(root, parts[:-1])
    try:
        try:
            pin = os.open(parts[-1], os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC,
                          dir_fd=parent)
        except FileNotFoundError:
            return Result.DIFFERENT, None
        try:
            before = os.fstat(pin)
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                    or before.st_dev != os.fstat(root).st_dev):
                return Result.UNKNOWN, None
            if (before.st_size != entry.size
                    or bool(before.st_mode & stat.S_IXUSR) != entry.executable):
                return Result.DIFFERENT, None
            # O_PATH pins the inode without opening a device/FIFO for reading.
            # Trusted native procfs is a future installation prerequisite.
            fd = os.open(f"/proc/self/fd/{pin}", os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
            try:
                if _identity(before) != _identity(os.fstat(fd)):
                    return Result.UNKNOWN, None
                digest = hashlib.sha256()
                remaining = entry.size
                while remaining:
                    _check_deadline(deadline)
                    data = os.read(fd, min(_CHUNK, remaining))
                    if not data:
                        return Result.UNKNOWN, None
                    digest.update(data)
                    remaining -= len(data)
                _check_deadline(deadline)
                if os.read(fd, 1) or _identity(before) != _identity(os.fstat(fd)):
                    return Result.UNKNOWN, None
                if digest.hexdigest() != entry.sha256:
                    return Result.DIFFERENT, None
                return Result.MATCH, _identity(before)
            finally:
                os.close(fd)
        finally:
            os.close(pin)
    finally:
        os.close(parent)


def compare_tracked_bytes(repository, entries):
    """Compare only listed raw bytes and owner-executable bits, ignoring untracked.

    Caller must supply a complete independently authenticated manifest for the
    intended release. MATCH is not an atomic snapshot or tracked-clean proof:
    Git refs, index, transformations, config and auxiliary state are excluded.
    Trusted procfs and verified mount topology are prerequisites.
    Deadline is cooperative; a future supervisor must bound blocked OS calls.
    No filenames, raw bytes or exception details are returned.
    """
    if sys.platform != "linux":
        return Result.UNKNOWN
    try:
        _validate(entries)
        deadline = time.monotonic() + _DEADLINE
        root = _root(repository)
        try:
            original = os.fstat(root)
            observed = []
            for entry in entries:
                _check_deadline(deadline)
                result, identity = _observe(root, entry, deadline)
                if result is not Result.MATCH:
                    return result
                observed.append((entry.path, identity))
            again = _root(repository)
            try:
                current = os.fstat(again)
                if (original.st_dev, original.st_ino) != (current.st_dev, current.st_ino):
                    return Result.UNKNOWN
                for path, identity in observed:
                    _check_deadline(deadline)
                    parts = _parts(path)
                    parent = _directory(again, parts[:-1])
                    try:
                        info = os.stat(parts[-1], dir_fd=parent, follow_symlinks=False)
                        if _identity(info) != identity:
                            return Result.UNKNOWN
                    finally:
                        os.close(parent)
                _check_deadline(deadline)
                return Result.MATCH
            finally:
                os.close(again)
        finally:
            os.close(root)
    except (OSError, ValueError):
        return Result.UNKNOWN
