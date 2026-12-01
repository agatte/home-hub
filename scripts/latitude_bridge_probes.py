"""Bounded Linux status observations; configuration is trusted installation input."""

import json
import os
import re
import selectors
import socket
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from scripts import latitude_bridge_collector as collector

P = collector.Probe
S = collector.State
_HEALTH_PORT = 8000
_LIMIT = 65536
_TIMEOUT = 2.0


@dataclass(frozen=True)
class Config:
    # Fixed protected directories and executable; never supplied by a reader.
    repository: str
    lifecycle_directory: str
    systemctl: str
    runtime_directory: str


def _file(directory, name, limit):
    """Read an anchored, single-link regular file; distinguish absence from errors."""
    if sys.platform != "linux":
        return P(S.UNAVAILABLE)
    try:
        d = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            try:
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=d)
            except FileNotFoundError:
                return P(S.OK, None)
            try:
                before = os.fstat(fd)
                if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > limit:
                    return P(S.INVALID)
                data = b""
                while len(data) <= limit:
                    part = os.read(fd, limit + 1 - len(data))
                    if not part:
                        break
                    data += part
                after = os.fstat(fd)
                if (len(data) > limit or (before.st_dev, before.st_ino, before.st_size,
                    before.st_mtime_ns, before.st_ctime_ns) != (after.st_dev, after.st_ino,
                    after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
                    return P(S.INVALID)
                return P(S.OK, data)
            finally:
                os.close(fd)
        finally:
            os.close(d)
    except OSError:
        return P(S.FAILED)


def _marker(directory):
    result = _file(directory, ".last-deployed-sha", 64)
    if result.state is not S.OK or result.value is None:
        return P(S.UNAVAILABLE) if result.state is S.OK else result
    try:
        value = result.value.decode("ascii").strip()
    except UnicodeError:
        return P(S.INVALID)
    return P(S.OK, value) if re.fullmatch(r"[0-9a-f]{40}", value) else P(S.INVALID)


def _lifecycle(directory, name):
    result = _file(directory, name, 4096)
    return P(S.OK, result.value is not None) if result.state is S.OK else result


def _read_process(process, deadline):
    output = bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not selector.select(remaining):
                return P(S.TIMEOUT)
            chunk = os.read(process.stdout.fileno(), 4097 - len(output))
            if not chunk:
                break
            output.extend(chunk)
            if len(output) > 4096:
                return P(S.INVALID)
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return P(S.TIMEOUT)
    try:
        code = process.wait(timeout=remaining)
    except subprocess.TimeoutExpired:
        return P(S.TIMEOUT)
    return P(S.OK, bytes(output)) if code == 0 else P(S.FAILED)


def _cleanup_process(process):
    """Best-effort bounded cleanup; never replace an earlier probe failure."""
    ok = True
    try:
        running = process.poll() is None
    except OSError:
        running = True
        ok = False
    if running:
        try:
            process.kill()
        except OSError:
            ok = False
    try:
        process.wait(timeout=0.25)
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    try:
        if process.stdout is not None:
            process.stdout.close()
    except OSError:
        ok = False
    return ok


def _run(argv, env):
    """Bound output and elapsed time, with a separate bounded cleanup grace."""
    if sys.platform != "linux":
        return P(S.UNAVAILABLE)
    process = None
    result = P(S.FAILED)
    cleaned = True
    try:
        process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, env=env, close_fds=True)
        result = _read_process(process, time.monotonic() + _TIMEOUT)
    except OSError:
        pass
    finally:
        if process is not None:
            cleaned = _cleanup_process(process)
    if not cleaned and result.state is S.OK:
        return P(S.FAILED)
    return result


def _service(config):
    if not all(os.path.isabs(p) for p in (config.systemctl, config.runtime_directory)):
        return P(S.UNAVAILABLE)
    env = {"LC_ALL": "C", "XDG_RUNTIME_DIR": config.runtime_directory,
           "DBUS_SESSION_BUS_ADDRESS": "unix:path=" + config.runtime_directory + "/bus"}
    result = _run([config.systemctl, "--user", "show", "--property=ActiveState",
                   "--value", "home-hub.service"], env)
    if result.state is not S.OK:
        return result
    values = {b"active\n": "active", b"inactive\n": "inactive", b"failed\n": "failed"}
    return P(S.OK, values[result.value]) if result.value in values else P(S.INVALID)


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError()
        result[key] = value
    return result


def _health():
    deadline = time.monotonic() + _TIMEOUT
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(max(0.001, deadline - time.monotonic()))
            sock.connect(("127.0.0.1", _HEALTH_PORT))
            sock.sendall(b"GET /health HTTP/1.0\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
            data = bytearray()
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return P(S.TIMEOUT), P(S.TIMEOUT)
                sock.settimeout(remaining)
                part = sock.recv(min(8192, _LIMIT + 1 - len(data)))
                if not part:
                    break
                data.extend(part)
                if len(data) > _LIMIT:
                    return P(S.INVALID), P(S.INVALID)
        header, body = bytes(data).split(b"\r\n\r\n", 1)
        lines = header.split(b"\r\n")
        if not re.fullmatch(rb"HTTP/1\.[01] 200(?: [^\r\n]*)?", lines[0]):
            raise ValueError()
        headers = {}
        for line in lines[1:]:
            key, value = line.split(b":", 1)
            key = key.strip().lower()
            if key in headers:
                raise ValueError()
            headers[key] = value.strip()
        if b"transfer-encoding" in headers:
            raise ValueError()
        if b"content-length" in headers and (not headers[b"content-length"].isdigit()
                                               or int(headers[b"content-length"]) != len(body)):
            raise ValueError()
        obj = json.loads(body, object_pairs_hook=_pairs, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if type(obj) is not dict or obj.get("status") not in ("healthy", "degraded", "unhealthy"):
            raise ValueError()
        build = obj.get("build_id")
        health = P(S.OK, obj["status"])
        build_probe = P(S.OK, build) if type(build) is str and re.fullmatch(r"[0-9a-f]{8}", build) else P(S.INVALID)
        return health, build_probe
    except (OSError, ValueError, UnicodeError, RecursionError):
        return P(S.FAILED), P(S.FAILED)


def collect_status(config):
    """Return validated collector bytes, timestamped at the start of observation."""
    started = datetime.now(timezone.utc).replace(microsecond=0)
    unknown = P(S.UNAVAILABLE)
    health, build = _health()
    probes = collector.StatusProbes(
        head=unknown, marker=_marker(config.repository), upstream=unknown,
        branch=unknown, origin=unknown, tracking=unknown,
        worktree_clean=unknown, index_clean=unknown,
        travel=_lifecycle(config.lifecycle_directory, "travel-mode"),
        returning_home=_lifecycle(config.lifecycle_directory, "returning-home"),
        health=health, build_id=build, service=_service(config))
    return collector.collect_status(probes, generated_at=started, now=datetime.now(timezone.utc))
