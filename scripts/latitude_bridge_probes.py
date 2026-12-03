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



_GIT_SHA = re.compile(rb"[0-9a-f]{40}\n")
_GIT_REF = re.compile(rb"refs/heads/[A-Za-z0-9_/-][A-Za-z0-9_./-]{0,239}")
_GIT_PACK_LIMIT = 262144


def _git_file(repository, relative, limit):
    """Bounded descriptor-relative read; no Git invocation or symbolic links."""
    if sys.platform != "linux" or not os.path.isabs(repository):
        return P(S.UNAVAILABLE)
    parts = repository.split("/")[1:]
    names = relative.split("/")
    if any(p in ("", ".", "..") for p in parts + names):
        return P(S.INVALID)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = None
    try:
        fd = os.open("/", flags)
        for part in parts + [".git"]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        for part in names[:-1]:
            try:
                child = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                return P(S.OK, None)
            os.close(fd)
            fd = child
        try:
            f = os.open(names[-1], os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
                        | os.O_CLOEXEC, dir_fd=fd)
        except FileNotFoundError:
            return P(S.OK, None)
        try:
            before = os.fstat(f)
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                    or before.st_size > limit):
                return P(S.INVALID)
            data = bytearray()
            while len(data) <= limit:
                part = os.read(f, limit + 1 - len(data))
                if not part:
                    break
                data.extend(part)
            after = os.fstat(f)
            if (len(data) != before.st_size or len(data) > limit
                    or (before.st_dev, before.st_ino, before.st_size,
                        before.st_mtime_ns, before.st_ctime_ns)
                    != (after.st_dev, after.st_ino, after.st_size,
                        after.st_mtime_ns, after.st_ctime_ns)):
                return P(S.INVALID)
            return P(S.OK, bytes(data))
        finally:
            os.close(f)
    except OSError:
        return P(S.FAILED)
    finally:
        if fd is not None:
            os.close(fd)


def _valid_branch(ref):
    return (_GIT_REF.fullmatch(ref) is not None
            and b".." not in ref and not ref.endswith(b".")
            and all(part and not part.startswith(b".") and not part.endswith(b".lock")
                    for part in ref.split(b"/")))


def _sha_line(value):
    if type(value) is bytes and _GIT_SHA.fullmatch(value):
        return P(S.OK, value[:-1].decode("ascii"))
    return P(S.INVALID)


def _packed_ref(raw, ref):
    if raw is None:
        return P(S.UNAVAILABLE)
    if not raw or not raw.endswith(b"\n"):
        return P(S.INVALID)
    found = {}
    prior_ref = False
    for line in raw[:-1].split(b"\n"):
        if line.startswith(b"#") and not found:
            continue
        if line.startswith(b"^"):
            if not prior_ref or not _GIT_SHA.fullmatch(line[1:] + b"\n"):
                return P(S.INVALID)
            prior_ref = False
            continue
        fields = line.split(b" ")
        if (len(fields) != 2 or not _GIT_SHA.fullmatch(fields[0] + b"\n")
                or not re.fullmatch(rb"refs/[!-~]+", fields[1])
                or fields[1] in found):
            return P(S.INVALID)
        found[fields[1]] = fields[0]
        prior_ref = True
    return (_sha_line(found[ref] + b"\n") if ref in found
            else P(S.UNAVAILABLE))


def _git_refs(repository):
    """Observe local refs only, not object validity, remote freshness or tracking."""
    unknown = P(S.UNAVAILABLE)
    invalid = P(S.INVALID)
    reads = {}

    def read(name, limit):
        key = (name, limit)
        if key not in reads:
            reads[key] = _git_file(repository, name, limit)
        return reads[key]

    def ref_value(ref):
        result = read(ref.decode("ascii"), 64)
        if result.state is not S.OK:
            return result
        if result.value is not None:
            return _sha_line(result.value)
        packed = read("packed-refs", _GIT_PACK_LIMIT)
        if packed.state is not S.OK:
            return packed
        return _packed_ref(packed.value, ref)

    head, branch = unknown, unknown
    raw = read("HEAD", 256)
    if raw.state is S.OK and type(raw.value) is bytes:
        if _GIT_SHA.fullmatch(raw.value):
            head, branch = _sha_line(raw.value), P(S.OK, False)
        elif raw.value.startswith(b"ref: ") and raw.value.endswith(b"\n"):
            ref = raw.value[5:-1]
            if _valid_branch(ref):
                head = ref_value(ref)
                branch = P(S.OK, ref == b"refs/heads/master")
            else:
                head, branch = invalid, invalid
        else:
            head, branch = invalid, invalid
    upstream = ref_value(b"refs/remotes/origin/master")
    # A changed observation invalidates the batch. This is not a Git lock or
    # an atomic repository snapshot; deployment must independently recheck.
    for (name, limit), result in reads.items():
        if _git_file(repository, name, limit) != result:
            return invalid, invalid, invalid
    return head, upstream, branch



_GIT_CONFIG_LIMIT = 16384
_GIT_CONFIG_PATTERN = (r"^(core\.(repositoryformatversion|bare|worktree)"
                       r"|extensions\..*|include\.path|includeif\..*\.path"
                       r"|remote\.origin\.(url|fetch)|branch\.master\.(remote|merge)"
                       r"|url\..*\.(insteadof|pushinsteadof))$")
_EXPECTED_ORIGINS = {
    b"git@github.com:agatte/home-hub.git",
    b"https://github.com/agatte/home-hub.git",
    b"ssh://git@github.com/agatte/home-hub.git",
}


def _parse_local_config(raw):
    """Use Git's parser on bounded bytes, not the repository or user config."""
    if type(raw) is not bytes or not raw or len(raw) > _GIT_CONFIG_LIMIT:
        return P(S.INVALID), P(S.INVALID)
    env = {"LC_ALL": "C", "PATH": "/usr/bin:/bin", "HOME": "/nonexistent",
           "XDG_CONFIG_HOME": "/nonexistent", "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null",
           "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}
    try:
        process = subprocess.run(
            ["/usr/bin/git", "config", "--file", "-", "--no-includes", "--null",
             "--get-regexp", _GIT_CONFIG_PATTERN],
            input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=env, cwd="/", timeout=1.0, check=False, close_fds=True)
    except (OSError, subprocess.TimeoutExpired):
        return P(S.FAILED), P(S.FAILED)
    if (process.returncode != 0 or len(process.stdout) > 65536
            or not process.stdout.endswith(b"\0")):
        return P(S.INVALID), P(S.INVALID)
    values = {}
    for record in process.stdout[:-1].split(b"\0"):
        key, sep, value = record.partition(b"\n")
        if not sep or key in values or b"\n" in value:
            return P(S.INVALID), P(S.INVALID)
        if (key.startswith((b"extensions.", b"include.", b"includeif.", b"url."))
                or key == b"core.worktree"):
            return P(S.UNAVAILABLE), P(S.UNAVAILABLE)
        values[key] = value
    if (values.get(b"core.repositoryformatversion") != b"0"
            or values.get(b"core.bare") != b"false"):
        return P(S.UNAVAILABLE), P(S.UNAVAILABLE)
    url = values.get(b"remote.origin.url")
    origin = P(S.OK, url in _EXPECTED_ORIGINS) if url else P(S.UNAVAILABLE)
    expected = {
        b"remote.origin.fetch": b"+refs/heads/*:refs/remotes/origin/*",
        b"branch.master.remote": b"origin",
        b"branch.master.merge": b"refs/heads/master",
    }
    tracking = (P(S.OK, all(values[k] == v for k, v in expected.items()))
                if all(k in values for k in expected) else P(S.UNAVAILABLE))
    return origin, tracking


def _git_local_config(repository, branch):
    """Local config only; no global overrides, remote contact or deploy authority."""
    if sys.platform != "linux":
        return P(S.UNAVAILABLE), P(S.UNAVAILABLE)
    raw = _git_file(repository, "config", _GIT_CONFIG_LIMIT)
    if raw.state is not S.OK or raw.value is None:
        return P(S.UNAVAILABLE), P(S.UNAVAILABLE)
    origin, tracking = _parse_local_config(raw.value)
    if _git_file(repository, "config", _GIT_CONFIG_LIMIT) != raw:
        return P(S.INVALID), P(S.INVALID)
    if branch.state is not S.OK or branch.value is not True:
        tracking = P(S.UNAVAILABLE)
    return origin, tracking


def collect_status(config):
    """Return validated collector bytes, timestamped at the start of observation."""
    started = datetime.now(timezone.utc).replace(microsecond=0)
    unknown = P(S.UNAVAILABLE)
    health, build = _health()
    head, upstream, branch = _git_refs(config.repository)
    origin, tracking = _git_local_config(config.repository, branch)
    probes = collector.StatusProbes(
        head=head, marker=_marker(config.repository), upstream=upstream,
        branch=branch, origin=origin, tracking=tracking,
        worktree_clean=unknown, index_clean=unknown,
        travel=_lifecycle(config.lifecycle_directory, "travel-mode"),
        returning_home=_lifecycle(config.lifecycle_directory, "returning-home"),
        health=health, build_id=build, service=_service(config))
    return collector.collect_status(probes, generated_at=started, now=datetime.now(timezone.utc))
