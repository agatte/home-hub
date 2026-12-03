"""Offline projection of bounded journal metadata; no journal access or IO.

A future trusted adapter must establish coverage, scope, retention and clock
authority independently. Successful parsing is not that evidence.
"""

import json
import re
from datetime import datetime, timedelta, timezone

from scripts import latitude_bridge_collector as collector

_MAX_BYTES = 1024 * 1024
_MAX_RECORD = 2048
_MAX_RECORDS = 4096
_FIELDS = {
    "__CURSOR", "__REALTIME_TIMESTAMP", "__MONOTONIC_TIMESTAMP", "_BOOT_ID",
    "PRIORITY",
}
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def message_priority(message, priority):
    """Classify actual stdout logger severity locally; never return message text.

    Unknown console formats abstain. Journald's own severity can only increase
    severity, never hide a Python WARNING/ERROR emitted on an INFO stdout stream.
    """
    if (type(message) is not str or not 0 < len(message) <= 1536
            or type(priority) is not str or not re.fullmatch(r"[0-7]", priority)):
        raise ValueError()
    app = re.fullmatch(
        r"\[[^\]\r\n]{1,128}\] [0-9]{4}-[0-9]{2}-[0-9]{2} "
        r"[0-9]{2}:[0-9]{2}:[0-9]{2} \| (DEBUG   |INFO    |WARNING |ERROR   |CRITICAL) \| "
        r"home_hub(?:\.[A-Za-z0-9_]+)* \| [^\r\n]*", message)
    uvicorn = re.fullmatch(r"(DEBUG|INFO|WARNING|ERROR|CRITICAL): +[^\r\n]+", message)
    severity = app.group(1).strip() if app else uvicorn.group(1) if uvicorn else None
    if severity is None:
        raise ValueError()
    return min(int(priority), {"DEBUG": 7, "INFO": 6, "WARNING": 4, "ERROR": 3, "CRITICAL": 2}[severity])


def project_capture(raw):
    """Strip MESSAGE inside the publisher before the aggregate-only projection."""
    if type(raw) is not bytes or not raw or len(raw) > _MAX_BYTES or not raw.endswith(b"\n"):
        raise ValueError()
    lines = raw[:-1].split(b"\n")
    if len(lines) > _MAX_RECORDS:
        raise ValueError()
    result, boot, prior = [], None, None
    for line in lines:
        if not line or len(line) > _MAX_RECORD:
            raise ValueError()
        obj = json.loads(line.decode("utf-8"), object_pairs_hook=_pairs)
        if type(obj) is not dict or set(obj) != _FIELDS | {"MESSAGE"}:
            raise ValueError()
        effective = message_priority(obj.pop("MESSAGE"), obj["PRIORITY"])
        mono = _decimal(obj["__MONOTONIC_TIMESTAMP"])
        if (boot is not None and obj["_BOOT_ID"] != boot) or (prior is not None and mono < prior):
            raise ValueError()
        boot, prior = obj["_BOOT_ID"], mono
        obj["PRIORITY"] = str(effective)
        result.append(json.dumps(obj, separators=(",", ":")).encode("ascii") + b"\n")
    return b"".join(result)


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError()
        result[key] = value
    return result


def _decimal(value):
    if type(value) is not str or not re.fullmatch(r"[0-9]{1,20}", value):
        raise ValueError()
    return int(value)


def _parse(raw):
    if type(raw) is not bytes or len(raw) > _MAX_BYTES:
        raise ValueError()
    if not raw:
        return ()
    if not raw.endswith(b"\n"):
        raise ValueError()
    lines = raw[:-1].split(b"\n")
    if len(lines) > _MAX_RECORDS:
        raise ValueError()
    seen = set()
    entries = []
    for line in lines:
        if not line or len(line) > _MAX_RECORD:
            raise ValueError()
        obj = json.loads(line.decode("ascii"), object_pairs_hook=_pairs)
        if type(obj) is not dict or set(obj) != _FIELDS:
            raise ValueError()
        cursor = obj["__CURSOR"]
        boot = obj["_BOOT_ID"]
        priority = obj["PRIORITY"]
        if (type(cursor) is not str or not re.fullmatch(r"[!-~]{1,512}", cursor)
                or cursor in seen or type(boot) is not str
                or not re.fullmatch(r"[0-9a-f]{32}", boot)
                or type(priority) is not str or not re.fullmatch(r"[0-7]", priority)):
            raise ValueError()
        seen.add(cursor)
        _decimal(obj["__MONOTONIC_TIMESTAMP"])
        stamp = _EPOCH + timedelta(microseconds=_decimal(obj["__REALTIME_TIMESTAMP"]))
        entries.append(collector.JournalEntry(stamp, int(priority)))
    return tuple(entries)


def summarize(raw, *, start, end, now, complete, truncated):
    """Only aggregate metadata, with a separately established coverage assertion.

    Input is the future trusted publisher's exact projected JSON-lines capture,
    never SSH-supplied bytes or raw journal messages. Extra fields, ambiguous
    records and incomplete coverage fail with a fixed error. Empty input is
    not independently established coverage. No command execution is provided.
    """
    try:
        if complete is not True or truncated is not False:
            raise ValueError()
        entries = _parse(raw)
        coverage = collector.JournalCoverage(
            collector.State.OK, start, end, complete, truncated, entries,
        )
        return collector.collect_journal(coverage, generated_at=end, now=now)
    except (ValueError, TypeError, OverflowError, RecursionError, AttributeError):
        pass
    raise collector.CollectionError() from None
