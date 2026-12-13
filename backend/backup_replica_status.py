"""Sanitized local status of the optional supplemental SQLite replica."""

import json
import os
import stat
import time
from datetime import datetime, timezone
from pathlib import Path

STATUS_STALE_AFTER = 30 * 60 * 60
STATUS_LIMIT = 1024
RESULTS = frozenset({
    "running", "verified", "paused", "source_busy", "snapshot_missing", "snapshot_stale",
    "snapshot_invalid", "configuration_invalid", "state_invalid", "encryption_failed",
    "transfer_failed", "publication_uncertain", "stage_uncertain", "cleanup_uncertain", "timeout",
    "interrupted", "local_io_failed",
})


def replica_state_dir() -> Path:
    return Path.home() / ".local/state/home-hub/backup-replica"


def read_private_bytes(path: Path, limit: int) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size > limit):
            raise ValueError("unsafe local record")
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise ValueError("oversized local record")
        return data


def decode_status(data: bytes, now: int) -> dict:
    record = decode_private_json(data)
    if not isinstance(record, dict) or set(record) != {
        "version", "result", "attempt_at", "snapshot_at", "verified_at",
    }:
        raise ValueError("invalid status shape")
    if (type(record["version"]) is not int or record["version"] != 1
            or not isinstance(record["result"], str) or record["result"] not in RESULTS):
        raise ValueError("invalid status version or result")
    attempt, snapshot, verified = (record[key] for key in (
        "attempt_at", "snapshot_at", "verified_at",
    ))
    if type(attempt) is not int or not 0 < attempt <= now:
        raise ValueError("invalid attempt time")
    if snapshot is None and verified is None and record["result"] != "verified":
        return record
    if (type(snapshot) is not int or type(verified) is not int
            or not 0 < snapshot <= verified <= now):
        raise ValueError("invalid verification times")
    if record["result"] == "verified" and verified < attempt:
        raise ValueError("verification preceded attempt")
    return record


def decode_private_json(data: bytes):
    def unique_pairs(pairs):
        values = dict(pairs)
        if len(values) != len(pairs):
            raise ValueError("duplicate local record field")
        return values

    return json.loads(data, object_pairs_hook=unique_pairs)


def backup_replica_status(directory: Path | None = None, *, now: int | None = None) -> dict:
    now = int(time.time()) if now is None else now
    directory = replica_state_dir() if directory is None else directory
    summary = {
        "status": "not_configured", "last_result": None, "last_attempt_at": None,
        "last_verified_snapshot_at": None, "last_verified_at": None, "age_seconds": None,
        "attempt_age_seconds": None, "attempt_stale": None, "snapshot_stale": None,
    }
    if os.name != "posix":
        return summary
    try:
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("unsafe status directory")
        record = decode_status(read_private_bytes(directory / "status.json", STATUS_LIMIT), now)
    except FileNotFoundError:
        return summary
    except (OSError, ValueError, RecursionError):
        summary["status"] = "invalid"
        return summary

    def utc(timestamp):
        return datetime.fromtimestamp(timestamp, timezone.utc).isoformat() if timestamp else None

    result = record["result"]
    snapshot = record["snapshot_at"]
    age = now - snapshot if snapshot else None
    attempt_age = now - record["attempt_at"]
    attempt_stale = attempt_age >= (10 * 60 if result == "running" else STATUS_STALE_AFTER)
    snapshot_stale = age >= STATUS_STALE_AFTER if age is not None else None
    status = {
        "verified": "verified", "paused": "paused", "running": "running",
        "snapshot_stale": "stale", "snapshot_missing": "stale",
    }.get(result, "failed")
    if status == "verified" and snapshot_stale:
        status = "stale"
    if status == "running" and attempt_stale:
        status = "failed"
    return {
        "status": status, "last_result": result, "last_attempt_at": utc(record["attempt_at"]),
        "last_verified_snapshot_at": utc(snapshot), "last_verified_at": utc(record["verified_at"]),
        "age_seconds": age,
        "attempt_age_seconds": attempt_age, "attempt_stale": attempt_stale,
        "snapshot_stale": snapshot_stale,
    }
