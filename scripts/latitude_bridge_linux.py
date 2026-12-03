"""Linux-only snapshot storage; trusted configuration is never derived from requests."""

import json
import os
import secrets
import stat
import sys
from dataclasses import dataclass

from scripts import latitude_bridge_protocol as protocol

_FILES = {b"status.v1": "status.json", b"status.v2": "status-v2.json", b"journal-summary.v1": "journal-summary.json"}
FAILURE = b'{"error":"unavailable"}\n'


class StorageError(Exception):
    """Storage operation failed without exposing internal details."""


class DurabilityUncertain(StorageError):
    """Replacement happened, but directory durability could not be established."""


@dataclass(frozen=True)
class Config:
    # All fields are deployment-owned, not request- or environment-derived.
    directory: str
    publisher_uid: int
    reader_uid: int
    reader_gid: int


def _config(c):
    if (type(c) is not Config or type(c.directory) is not str
            or not c.directory.startswith("/") or c.directory == "/"
            or any(part in ("", ".", "..") for part in c.directory[1:].split("/"))
            or any(type(i) is not int or i <= 0 for i in
                   (c.publisher_uid, c.reader_uid, c.reader_gid))
            or c.publisher_uid == c.reader_uid):
        raise StorageError()


def _dir(st, uid, gid, mode):
    if (not stat.S_ISDIR(st.st_mode) or st.st_uid != uid or st.st_gid != gid
            or stat.S_IMODE(st.st_mode) != mode):
        raise StorageError()


def _file(st, c):
    if (not stat.S_ISREG(st.st_mode) or st.st_uid != c.publisher_uid
            or st.st_gid != c.reader_gid or stat.S_IMODE(st.st_mode) != 0o640
            or st.st_nlink != 1 or st.st_size > protocol.MAX_BYTES):
        raise StorageError()


def _directory(c):
    _config(c)
    if sys.platform != "linux" or not all(hasattr(os, x) for x in ("O_DIRECTORY", "O_NOFOLLOW")):
        raise StorageError()
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open("/", flags)
    try:
        _dir(os.fstat(fd), 0, 0, 0o755)
        parts = c.directory[1:].split("/")
        for index, part in enumerate(parts):
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            if index == len(parts) - 1:
                _dir(os.fstat(fd), c.publisher_uid, c.reader_gid, 0o750)
            else:
                _dir(os.fstat(fd), 0, 0, 0o755)
        return fd
    except BaseException:
        os.close(fd)
        raise


def _identity(uid):
    if os.geteuid() != uid:
        raise StorageError()


def read_snapshot(c, command, *, now):
    """Read and project only a fixed snapshot under the dedicated reader identity."""
    try:
        protocol.parse_command(command)
        _config(c)
        _identity(c.reader_uid)
        directory = _directory(c)
        try:
            fd = os.open(_FILES[command], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                         | os.O_CLOEXEC, dir_fd=directory)
            try:
                before = os.fstat(fd)
                _file(before, c)
                chunks = []
                remaining = protocol.MAX_BYTES + 1
                while remaining:
                    chunk = os.read(fd, remaining)
                    if not chunk:
                        break
                    chunks.append(chunk)
                    remaining -= len(chunk)
                after = os.fstat(fd)
                _file(after, c)
                if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns,
                    before.st_ctime_ns) != (after.st_dev, after.st_ino, after.st_size,
                                            after.st_mtime_ns, after.st_ctime_ns):
                    raise StorageError()
                return protocol.project(command, b"".join(chunks), now=now)
            finally:
                os.close(fd)
        finally:
            os.close(directory)
    except Exception:
        pass
    raise StorageError("unavailable") from None


def _publish(c, command, snapshot):
    """Atomically publish; a post-replace fsync failure has uncertain durability."""
    renamed = False
    completed = False
    directory = None
    temporary = None
    created = False
    try:
        protocol.parse_command(command)
        _config(c)
        _identity(c.publisher_uid)
        directory = _directory(c)
        temporary = ".bridge-" + secrets.token_hex(16)
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                     | os.O_CLOEXEC, 0o600, dir_fd=directory)
        created = True
        try:
            os.fchown(fd, c.publisher_uid, c.reader_gid)
            os.fchmod(fd, 0o640)
            _file(os.fstat(fd), c)
            view = memoryview(snapshot)
            while view:
                written = os.write(fd, view)
                if written <= 0:
                    raise StorageError()
                view = view[written:]
            os.fsync(fd)
            _file(os.fstat(fd), c)
        finally:
            os.close(fd)
        os.replace(temporary, _FILES[command], src_dir_fd=directory, dst_dir_fd=directory)
        renamed = True
        temporary = None
        os.fsync(directory)
    except Exception:
        pass
    else:
        completed = True
    finally:
        if directory is not None:
            if temporary is not None and created:
                try:
                    os.unlink(temporary, dir_fd=directory)
                except OSError:
                    pass
            try:
                os.close(directory)
            except OSError:
                # A close error must not mask the publication outcome or leak details.
                completed = False
    if completed:
        return
    if renamed:
        raise DurabilityUncertain("publication durability uncertain") from None
    raise StorageError("unavailable") from None


def publish_snapshot(c, command, snapshot, *, now):
    protocol.project(command, snapshot, now=now)
    _publish(c, command, snapshot)


def publish_unavailable(c, command):
    """Replace a known-invalid observation with a fixed non-snapshot tombstone.

    Reader protocol validation always rejects this constant. No previous fresh
    healthy summary survives detected coverage/capture loss. Same custody and
    atomic durability rules as successful publication; never removes a file.
    """
    _publish(c, command, FAILURE)


def handle_read(c, command, *, now, reader=read_snapshot):
    """Fixed external response; caller supplies bounded exact command bytes."""
    try:
        protocol.parse_command(command)
        result = reader(c, command, now=now)
        # Revalidate even an injected reader's result before emitting it.
        encoded = json.dumps(result, separators=(",", ":"), ensure_ascii=True).encode("ascii")
        projection = protocol.project(command, encoded, now=now)
        return json.dumps(projection, separators=(",", ":"), ensure_ascii=True).encode("ascii") + b"\n"
    except Exception:
        return FAILURE
