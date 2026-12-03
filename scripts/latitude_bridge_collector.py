"""Offline typed observations and disposable-fixture snapshot storage only."""

import json
import os
import re
import stat
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path

from scripts import latitude_bridge_protocol as protocol


class CollectionError(ValueError):
    def __init__(self):
        super().__init__("collection unavailable")


class State(Enum):
    OK = "ok"
    FAILED = "failed"
    TIMEOUT = "timeout"
    UNAVAILABLE = "unavailable"
    INVALID = "invalid"


@dataclass(frozen=True)
class Probe:
    state: State
    value: object = None


@dataclass(frozen=True)
class StatusProbes:
    head: Probe
    marker: Probe
    upstream: Probe
    branch: Probe
    origin: Probe
    tracking: Probe
    worktree_clean: Probe
    index_clean: Probe
    travel: Probe
    returning_home: Probe
    health: Probe
    build_id: Probe
    service: Probe


@dataclass(frozen=True)
class JournalEntry:
    timestamp: datetime
    priority: int


@dataclass(frozen=True)
class JournalCoverage:
    """Trusted adapter asserts complete [start, end) coverage, without truncation."""
    state: State
    start: datetime
    end: datetime
    complete: bool
    truncated: bool
    entries: tuple


def _value(probe, valid):
    if type(probe) is not Probe or probe.state is not State.OK:
        return "unknown"
    return probe.value if valid(probe.value) else "unknown"


def _bool(value):
    return type(value) is bool


def _string(pattern):
    return lambda value: type(value) is str and re.fullmatch(pattern, value, flags=re.ASCII) is not None


def _choice(*values):
    return lambda value: type(value) is str and value in values


def _clock(value):
    if type(value) is not datetime or value.tzinfo is None or value.utcoffset() is None:
        raise CollectionError()
    return value.astimezone(timezone.utc)


def _snapshot(operation, data, generated_at, now):
    try:
        stamp = _clock(generated_at)
        if stamp.microsecond:
            raise CollectionError()
        payload = json.dumps({"operation": operation.decode("ascii"),
                              "generated_at": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
                              "data": data}, separators=(",", ":")).encode("ascii")
        protocol.project(operation, payload, now=_clock(now))
        return payload
    except (ValueError, TypeError, OverflowError):
        pass
    raise CollectionError() from None


def collect_status(probes, *, generated_at, now):
    if type(probes) is not StatusProbes:
        raise CollectionError()
    sha = _string(r"[0-9a-f]{40}")
    def boolean(probe):
        return _value(probe, _bool)
    worktree, index = boolean(probes.worktree_clean), boolean(probes.index_clean)
    clean = False if worktree is False or index is False else (
        True if worktree is True and index is True else "unknown")
    data = {
        "head": _value(probes.head, sha), "marker": _value(probes.marker, sha),
        "upstream": _value(probes.upstream, sha),
        "branch_matches": boolean(probes.branch),
        "origin_matches": boolean(probes.origin), "tracking_matches": boolean(probes.tracking),
        "tracked_clean": clean, "travel": boolean(probes.travel),
        "returning_home": boolean(probes.returning_home),
        "health": _value(probes.health, _choice("healthy", "degraded", "unhealthy")),
        "build_id": _value(probes.build_id, _string(r"[0-9a-f]{8}")),
        "service": _value(probes.service, _choice("active", "inactive", "failed")),
    }
    return _snapshot(b"status.v1", data, generated_at, now)


def collect_journal(coverage, *, generated_at, now):
    try:
        end = _clock(generated_at)
        if (type(coverage) is not JournalCoverage or coverage.state is not State.OK
                or coverage.complete is not True or coverage.truncated is not False
                or _clock(coverage.end) != end
                or _clock(coverage.start) != end - timedelta(minutes=15)
                or type(coverage.entries) is not tuple or len(coverage.entries) > 30000):
            raise CollectionError()
        counts = {"error": 0, "warning": 0, "other": 0}
        for entry in coverage.entries:
            if (type(entry) is not JournalEntry or type(entry.priority) is not int
                    or not 0 <= entry.priority <= 7
                    or not _clock(coverage.start) <= _clock(entry.timestamp) < end):
                raise CollectionError()
            category = "error" if entry.priority <= 3 else "warning" if entry.priority == 4 else "other"
            counts[category] += 1
            if counts[category] > 10000:
                raise CollectionError()
        return _snapshot(b"journal-summary.v1", {"window_minutes": 15, "counts": counts}, end, now)
    except (ValueError, TypeError, OverflowError, AttributeError):
        pass
    raise CollectionError() from None


# These classes accept a disposable fixture directory only, not a production boundary.
_FILES = {b"status.v1": "status.json", b"status.v2": "status-v2.json", b"journal-summary.v1": "journal-summary.json"}


def _candidate(directory, operation):
    if type(operation) is not bytes or operation not in _FILES:
        raise CollectionError()
    directory = Path(directory)
    if directory.is_symlink() or not directory.is_dir():
        raise CollectionError()
    path = directory / _FILES[operation]
    try:
        mode = path.lstat().st_mode
        if not stat.S_ISREG(mode):
            raise CollectionError()
    except FileNotFoundError:
        pass
    return path


class FixturePublisher:
    def __init__(self, directory, *, replace=os.replace):
        self._directory = directory
        self._replace = replace

    def publish(self, operation, snapshot, *, now):
        temporary = None
        try:
            protocol.project(operation, snapshot, now=now)
            path = _candidate(self._directory, operation)
            with tempfile.NamedTemporaryFile(dir=self._directory, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(snapshot)
                stream.flush()
            _candidate(self._directory, operation)
            self._replace(temporary, path)
            temporary = None
            return
        except (OSError, ValueError, TypeError):
            pass
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
        # Do not attach the rejected data or underlying I/O exception.
        raise CollectionError() from None


class FixtureReader:
    def __init__(self, directory):
        self._directory = directory

    def read(self, operation, *, now):
        try:
            path = _candidate(self._directory, operation)
            with path.open("rb") as stream:
                data = stream.read(protocol.MAX_BYTES + 1)
            return protocol.project(operation, data, now=now)
        except (OSError, ValueError, TypeError):
            pass
        raise CollectionError() from None
