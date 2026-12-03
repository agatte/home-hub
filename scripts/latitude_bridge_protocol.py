"""Offline, untrusted snapshot validation for the proposed Latitude read bridge."""

import json
import re
from datetime import datetime, timedelta, timezone

MAX_BYTES = 4096
MAX_DEPTH = 4
MAX_AGE = timedelta(minutes=5)
MAX_FUTURE = timedelta(seconds=30)
ERROR = "invalid request or snapshot"
_BUILD_ID = re.compile(r"[0-9a-f]{8}\Z", re.ASCII)
_SHA = re.compile(r"[0-9a-f]{40}\Z", re.ASCII)
_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z", re.ASCII)
_OPERATIONS = {b"status.v1", b"status.v2", b"journal-summary.v1"}


class ProtocolError(ValueError):
    """A deliberately non-diagnostic error for untrusted inputs."""

    def __init__(self):
        super().__init__(ERROR)


def parse_command(command):
    """Accept only exact wire bytes, with no decoding or command interpretation."""
    if type(command) is not bytes or command not in _OPERATIONS:
        raise ProtocolError()
    return command.decode("ascii")


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ProtocolError()
        result[key] = value
    return result


def _depth_check(text):
    depth = 0
    quoted = False
    escaped = False
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                raise ProtocolError()
        elif char in "]}":
            depth -= 1
            if depth < 0:
                raise ProtocolError()


def _object(value, keys):
    if type(value) is not dict or set(value) != set(keys):
        raise ProtocolError()


def _enum(value, choices):
    if type(value) is not str or value not in choices:
        raise ProtocolError()


def _boolean_or_unknown(value):
    if type(value) is not bool and value != "unknown":
        raise ProtocolError()


def _timestamp(value):
    if type(value) is not str or not _TIME.fullmatch(value):
        raise ProtocolError()
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    raise ProtocolError() from None


def project(command, snapshot, *, now):
    """Validate fixture bytes and return a minimal projection; no I/O or identity claim.

    ``now`` is an aware datetime supplied by the trusted caller. Invalid inputs
    always raise ProtocolError with the same message and no input-derived text.
    """
    try:
        operation = parse_command(command)
        if type(snapshot) is not bytes or len(snapshot) > MAX_BYTES:
            raise ProtocolError()
        text = snapshot.decode("utf-8", errors="strict")
        _depth_check(text)
        data = json.loads(text, object_pairs_hook=_pairs, parse_constant=lambda _: (_ for _ in ()).throw(ProtocolError()))
        if type(now) is not datetime or now.tzinfo is None or now.utcoffset() is None:
            raise ProtocolError()
        _object(data, ("operation", "generated_at", "data"))
        if data["operation"] != operation or type(data["operation"]) is not str:
            raise ProtocolError()
        generated = _timestamp(data["generated_at"])
        age = now.astimezone(timezone.utc) - generated
        if age > MAX_AGE or age < -MAX_FUTURE:
            raise ProtocolError()
        payload = data["data"]
        if operation in ("status.v1", "status.v2"):
            keys = ("head", "marker", "upstream", "branch_matches", "origin_matches", "tracking_matches", "tracked_clean", "travel", "returning_home", "health", "build_id", "service")
            _object(payload, keys + (("build_sha", "ready", "service_id", "service_invocation") if operation == "status.v2" else ()))
            for key in ("head", "marker", "upstream"):
                value = payload[key]
                if type(value) is not str or (value != "unknown" and not _SHA.fullmatch(value)):
                    raise ProtocolError()
            for key in ("branch_matches", "origin_matches", "tracking_matches", "tracked_clean", "travel", "returning_home"):
                _boolean_or_unknown(payload[key])
            _enum(payload["health"], ("healthy", "degraded", "unhealthy", "unknown"))
            build_id = payload["build_id"]
            if type(build_id) is not str or (build_id != "unknown" and not _BUILD_ID.fullmatch(build_id)):
                raise ProtocolError()
            _enum(payload["service"], ("active", "inactive", "failed", "unknown"))
            if operation == "status.v2":
                value = payload["build_sha"]
                if type(value) is not str or (value != "unknown" and (not _SHA.fullmatch(value) or value == "0" * 40)):
                    raise ProtocolError()
                _boolean_or_unknown(payload["ready"])
                _enum(payload["service_id"], ("home-hub.service", "unknown"))
                value = payload["service_invocation"]
                if type(value) is not str or (value != "unknown" and (not re.fullmatch(r"[0-9a-f]{32}", value) or value == "0" * 32)):
                    raise ProtocolError()
        else:
            _object(payload, ("window_minutes", "counts"))
            if type(payload["window_minutes"]) is not int or payload["window_minutes"] != 15:
                raise ProtocolError()
            _object(payload["counts"], ("error", "warning", "other"))
            for count in payload["counts"].values():
                if type(count) is not int or not 0 <= count <= 10000:
                    raise ProtocolError()
        return {"operation": operation, "generated_at": data["generated_at"], "data": payload}
    except (ProtocolError, ValueError, TypeError, UnicodeError, OverflowError, RecursionError):
        pass
    # Raise after leaving the handler: from None alone retains __context__.
    raise ProtocolError() from None
