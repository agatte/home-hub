"""Bounded durable local read audit/rate adapter, with fixed installed custody.

This is operational request accounting, never release authorization. The remote
reader gets no caller-selected ID, path, command or policy. Installer creates the
fixed directory/file; this module never creates, rotates, repairs or clears them.
"""

import json
import os
import stat
import sys
import time
import uuid
from datetime import datetime, timezone

_DIRECTORY = "/var/lib/homehub-bridge/read-audit"
_LIMIT = 1024 * 1024
_CAPACITY = 10000
_OUTCOMES = {"attempt", "ok", "failure", "denied", "rate_limited"}
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError()
        result[key] = value
    return result


def _micros(now):
    if type(now) is not datetime or now.tzinfo is not timezone.utc:
        raise ValueError()
    delta = now - _EPOCH
    result = (delta.days * 86400 + delta.seconds) * 1000000 + delta.microseconds
    if result <= 0:
        raise ValueError()
    return result


def _open(config):
    if sys.platform != "linux" or os.geteuid() != config.reader_uid:
        raise ValueError()
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    directory = os.open("/", flags)
    try:
        parts = _DIRECTORY[1:].split("/")
        for part in (None, *parts):
            if part is not None:
                child = os.open(part, flags, dir_fd=directory)
                os.close(directory)
                directory = child
            info = os.fstat(directory)
            final = part == parts[-1]
            owner = config.reader_uid if final else 0
            group = config.reader_gid if final else 0
            mode = 0o700 if final else 0o755
            if (not stat.S_ISDIR(info.st_mode) or info.st_uid != owner or info.st_gid != group
                    or stat.S_IMODE(info.st_mode) != mode):
                raise ValueError()
        fd = os.open("requests.jsonl", os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW
                     | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=directory)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != config.reader_uid or info.st_gid != config.reader_gid
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_size > _LIMIT):
                raise ValueError()
        except BaseException:
            os.close(fd)
            raise
        return fd
    finally:
        os.close(directory)


def _lock(fd):
    import fcntl
    deadline = time.monotonic() + .1
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise ValueError()
            time.sleep(.005)


def _records(fd):
    os.lseek(fd, 0, os.SEEK_SET)
    raw = bytearray()
    while len(raw) <= _LIMIT:
        chunk = os.read(fd, min(8192, _LIMIT + 1 - len(raw)))
        if not chunk:
            break
        raw.extend(chunk)
    if len(raw) > _LIMIT or (raw and not raw.endswith(b"\n")):
        raise ValueError()
    lines = raw.splitlines()
    if len(lines) > _CAPACITY:
        raise ValueError()
    result, pending, completed, last = [], {}, set(), 0
    for line in lines:
        if len(line) > 256:
            raise ValueError()
        record = json.loads(line, object_pairs_hook=_pairs)
        if type(record) is not dict or set(record) != {"request_id", "at_us", "operation", "outcome"}:
            raise ValueError()
        ident, at, operation, outcome = (record[k] for k in ("request_id", "at_us", "operation", "outcome"))
        if (type(ident) is not str or str(uuid.UUID(ident)) != ident
                or type(at) is not int or at < last or at <= 0
                or operation not in ("status.v1", "status.v2", "journal-summary.v1", "invalid")
                or outcome not in _OUTCOMES):
            raise ValueError()
        if outcome in ("attempt", "denied", "rate_limited"):
            if ident in pending or ident in completed:
                raise ValueError()
            if outcome == "attempt":
                if operation == "invalid":
                    raise ValueError()
                pending[ident] = operation
            else:
                if outcome == "denied" and operation != "invalid":
                    raise ValueError()
                completed.add(ident)
        else:
            if pending.get(ident) != operation:
                raise ValueError()
            del pending[ident]
            completed.add(ident)
        last = at
        result.append(record)
    return result


def _append(fd, records, ident, at, operation, outcome):
    if len(records) >= _CAPACITY:
        raise ValueError()
    record = {"request_id": ident, "at_us": at, "operation": operation, "outcome": outcome}
    raw = json.dumps(record, separators=(",", ":")).encode("ascii") + b"\n"
    if os.fstat(fd).st_size + len(raw) > _LIMIT:
        raise ValueError()
    # Partial/uncertain append permanently fails closed on the next parse; no retry.
    if os.write(fd, raw) != len(raw):
        raise ValueError()
    os.fsync(fd)


def _now():
    return datetime.now(timezone.utc)


def handle_read(config, command, *, now, storage):
    """Reserve durably before reading; withhold success unless outcome is durable."""
    fd = None
    response = storage.FAILURE
    try:
        ident, at = str(uuid.uuid4()), _micros(now)
        operation = command.decode("ascii") if command in (b"status.v1", b"status.v2", b"journal-summary.v1") else "invalid"
        fd = _open(config)
        _lock(fd)
        records = _records(fd)
        if records and at < records[-1]["at_us"]:
            raise ValueError()
        # Separate status and journal cooldowns allow a normal paired check.
        # Both status versions share one bucket. Rejected traffic cannot extend
        # the admitted-read cooldown or fill the audit at request arrival rate.
        recent = [r for r in records if r["outcome"] == "attempt"
                  and r["at_us"] > at - 3600000000]
        family = "status" if operation.startswith("status.") else operation
        same = [r for r in recent if ("status" if r["operation"].startswith("status.")
                                     else r["operation"]) == family]
        limited = len(recent) >= 60 or bool(same and at - same[-1]["at_us"] < 30000000)
        outcome = "denied" if operation == "invalid" else "rate_limited" if limited else "attempt"
        if outcome != "attempt":
            # Sample refusals at most once per 30 seconds globally; intentionally
            # not a complete packet-level audit. Transport connection limits
            # and owner-controlled archival remain separate requirements.
            rejected = [r for r in records if r["outcome"] in ("denied", "rate_limited")]
            if rejected and at - rejected[-1]["at_us"] < 30000000:
                return storage.FAILURE
        # Reserve one record for the completion before admitting an actual read.
        if outcome == "attempt" and (len(records) > _CAPACITY - 2 or os.fstat(fd).st_size > _LIMIT - 512):
            raise ValueError()
        _append(fd, records, ident, at, operation, outcome)
        if outcome != "attempt":
            return storage.FAILURE
        # Hold the cooperative lock only through this bounded local snapshot read.
        # The installed process supervisor provides the hard filesystem/runtime bound.
        response = storage.handle_read(config, command, now=now)
        records = _records(fd)
        completed = _micros(_now())
        if completed < at:
            raise ValueError()
        _append(fd, records, ident, completed, operation, "ok" if response != storage.FAILURE else "failure")
    except Exception:
        response = storage.FAILURE
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                response = storage.FAILURE
    return response
