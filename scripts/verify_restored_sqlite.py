"""Final offline check of a privately staged, quiescent SQLite snapshot.

The recovery caller validates the parent directories, exclusive staging and
independent receipt first. This module never opens the live database. Time
limits are cooperative (SQLite progress and I/O boundaries), with a final
deadline check even if no progress callback fired.
"""

import contextlib
import hashlib
import os
import re
import sqlite3
import stat
import sys
import time


HASH_SECONDS = 180
SQLITE_SECONDS = 900


class VerificationError(Exception):
    """Safe category only. The outer recovery adapter suppresses exceptions."""


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _regular(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise VerificationError("unsafe-file")
    return info


def _digest(path, info, deadline):
    digest = hashlib.sha256()
    received = 0
    with path.open("rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise VerificationError("file-changed")
        while chunk := stream.read(1024 * 1024):
            received += len(chunk)
            if received > info.st_size:
                raise VerificationError("file-changed")
            digest.update(chunk)
            if time.monotonic() >= deadline:
                raise VerificationError("hash-timeout")
    if time.monotonic() >= deadline:
        raise VerificationError("hash-timeout")
    if received != info.st_size:
        raise VerificationError("short-read")
    return digest.hexdigest()


def _quick_check(path, deadline):
    expired = False

    def progress():
        nonlocal expired
        expired = time.monotonic() >= deadline
        return expired

    try:
        with contextlib.closing(sqlite3.connect(
            path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=0
        )) as db:
            db.set_progress_handler(progress, 1000)
            rows = db.execute("PRAGMA quick_check(1)").fetchall()
    except sqlite3.Error as error:
        code = getattr(error, "sqlite_errorcode", None)
        if isinstance(code, int):
            code &= 0xff  # Extended SQLite codes retain the primary low byte.
        if code == sqlite3.SQLITE_INTERRUPT:
            reason = "sqlite-timeout" if expired else "sqlite-interrupt"
        elif code in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
            reason = "sqlite-corrupt-or-invalid"
        elif code == sqlite3.SQLITE_CANTOPEN:
            reason = "sqlite-open"
        else:
            reason = "sqlite-error"
        raise VerificationError(reason) from None
    if rows != [("ok",)]:
        raise VerificationError("integrity-result")
    if expired or time.monotonic() >= deadline:
        raise VerificationError("sqlite-timeout")


def verify_file(path, ticket):
    """Raise on any failure and emit only the failed stage, category and timing."""
    stage = "receipt"
    started = time.monotonic()
    try:
        size = ticket.get("bytes")
        expected = ticket.get("sha256")
        if (type(size) is not int or size <= 0 or not isinstance(expected, str)
                or not re.fullmatch("[0-9a-f]{64}", expected)):
            raise VerificationError("invalid-receipt")
        stage = "size"
        info = _regular(path)
        if info.st_size != size:
            raise VerificationError("size-mismatch")
        stage = "sha256"
        started = time.monotonic()
        if _digest(path, info, started + HASH_SECONDS) != expected:
            raise VerificationError("digest-mismatch")
        if _identity(_regular(path)) != _identity(info):
            raise VerificationError("file-changed")
        stage = "sqlite"
        started = time.monotonic()
        _quick_check(path, started + SQLITE_SECONDS)
        if _identity(_regular(path)) != _identity(info):
            raise VerificationError("file-changed")
        return
    except VerificationError as error:
        category = str(error)
    except OSError:
        category = "file-io"
    except Exception:
        category = "unexpected"
    elapsed = int(time.monotonic() - started)
    print(f"VERIFY HOLD stage={stage} reason={category} elapsed_s={elapsed}", file=sys.stderr)
    raise VerificationError(category) from None
