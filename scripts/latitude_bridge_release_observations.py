"""Uninstalled under-lock read collector. No fetch, writer, or admission API.

Configuration and adapters belong to protected independent installation code,
never ingress. Native ancestry/mount/procfs/cgroup2, cooperative exclusion and
no cgroup escape/delegation are installation prerequisites, not inferred here.
Missing fresh remote evidence or journal coverage deliberately prevents success.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

from scripts import latitude_bridge_baseline as baseline
from scripts import latitude_bridge_collector as collector
from scripts import latitude_bridge_index as index
from scripts import latitude_bridge_journal_reader as journal_reader
from scripts import latitude_bridge_probes as probes
from scripts import latitude_bridge_release_submit as submit
from scripts import latitude_bridge_release_verify as verify
from scripts import latitude_bridge_release_writer as writer

SURFACES = ("/health", "/api/readiness", "/api/ping")
ENV = dict(journal_reader._ENV, GIT_CONFIG_NOSYSTEM="1",
           GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null",
           GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0",
           GIT_NO_REPLACE_OBJECTS="1", XDG_CONFIG_HOME="/nonexistent")
SERVICE_PROPERTIES = ("Id", "LoadState", "ActiveState", "SubState", "InvocationID",
                      "MainPID", "ActiveEnterTimestampMonotonic")


def _micros(stamp):
    _require(type(stamp) is datetime and stamp.tzinfo is timezone.utc)
    delta = stamp - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86400 + delta.seconds) * 1000000 + delta.microseconds


def _require(condition):
    if not condition:
        raise ValueError("release observations unavailable")


def _sha(value):
    return (type(value) is str and re.fullmatch(r"[0-9a-f]{40}", value) is not None
            and value != "0" * 40)


def _ok(probe):
    _require(type(probe) is collector.Probe and probe.state is collector.State.OK)
    return probe.value


@dataclass(frozen=True)
class Inventory:
    sha: str
    files: tuple
    entries: tuple


@dataclass(frozen=True)
class Config:
    repository: str
    lifecycle_directory: str
    runtime_directory: str
    base: Inventory
    target: Inventory
    # Exact independently reviewed local config bytes; no secrets permitted.
    local_config: bytes
    changed_paths: tuple
    surfaces: tuple
    eligible: dict


def _config(c):
    _require(type(c) is Config)
    for path in (c.repository, c.lifecycle_directory, c.runtime_directory):
        _require(type(path) is str and path.startswith("/")
                 and all(p not in ("", ".", "..") for p in path[1:].split("/")))
    _require(c.surfaces == SURFACES and type(c.local_config) is bytes
             and 0 < len(c.local_config) <= probes._GIT_CONFIG_LIMIT)
    for inventory in (c.base, c.target):
        _require(type(inventory) is Inventory and _sha(inventory.sha))
        baseline._validate(inventory.files)
        index._expected(inventory.entries)
        files = {f.path: f for f in inventory.files}
        _require(set(files) == {e.path for e in inventory.entries})
        _require(all(files[e.path].executable == (e.mode == 0o100755)
                     for e in inventory.entries))
        hashes = c.eligible.get(inventory.sha)
        _require(type(hashes) is tuple and len(hashes) == len(writer.SCRIPTS))
        for name, digest in zip(writer.SCRIPTS, hashes, strict=True):
            _require("scripts/" + name in files
                     and files["scripts/" + name].sha256 == digest)
    _require(c.base.sha != c.target.sha and type(c.changed_paths) is tuple
             and 0 < len(c.changed_paths) <= 4096
             and tuple(sorted(set(c.changed_paths))) == c.changed_paths)
    # Deliberately narrow backend-only release class. Exact reviewed script
    # hashes bind this interpretation to deploy.sh; no host/auxiliary triggers.
    excluded = {"backend/services/pc_agent/ambient_monitor.py",
                "backend/services/pc_agent/latitude_streaming_detector.py",
                "backend/api/tunnel_proxy.py", "backend/api/auth.py",
                "backend/api/guest_gateway.py", "backend/config.py"}
    for path in c.changed_paths:
        baseline._parts(path)
        _require(path.startswith("backend/") and path.endswith(".py")
                 and path not in excluded)


def _run(argv, env):
    """Reuse bounded concurrent stderr/stdout drain (1 MiB, 3 s + cleanup).

    Only internal fixed-command methods call this; no requester argv exists.
    The separately verified manager supplies hard descendant/crash containment.
    """
    _require(sys.platform == "linux")
    process = None
    try:
        process = subprocess.Popen(argv, cwd="/", env=env, shell=False,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, close_fds=True)
        return journal_reader._drain(process, time.monotonic() + 3)
    finally:
        if process is not None:
            try:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=.25)
            finally:
                process.stdout.close()
                process.stderr.close()


def _json(raw):
    _require(type(raw) is bytes and 0 < len(raw) <= 65536)
    return json.loads(raw, object_pairs_hook=probes._pairs,
                      parse_constant=lambda _: _require(False))


def _http(path):
    """Fixed direct IPv4 localhost GET; no proxy, redirect, auth or credentials."""
    _require(path in SURFACES)
    deadline = time.monotonic() + 2
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(2)
        sock.connect(("127.0.0.1", 8000))
        sock.settimeout(max(.001, deadline - time.monotonic()))
        sock.sendall(("GET " + path + " HTTP/1.0\r\nHost: 127.0.0.1\r\n"
                      "Connection: close\r\n\r\n").encode("ascii"))
        raw = bytearray()
        while True:
            _require(time.monotonic() < deadline)
            sock.settimeout(max(.001, deadline - time.monotonic()))
            part = sock.recv(min(8192, 65537 - len(raw)))
            if not part:
                break
            raw.extend(part)
            _require(len(raw) <= 65536)
    header, body = bytes(raw).split(b"\r\n\r\n", 1)
    lines = header.split(b"\r\n")
    _require(re.fullmatch(rb"HTTP/1\.[01] 200(?: [^\r\n]*)?", lines[0]))
    headers = {}
    for line in lines[1:]:
        key, value = line.split(b":", 1)
        key, value = key.lower(), value.strip()
        _require(key not in headers and re.fullmatch(rb"[a-z0-9-]+", key))
        headers[key] = value
    _require(b"transfer-encoding" not in headers
             and b"content-length" in headers
             and re.fullmatch(rb"[0-9]{1,6}", headers[b"content-length"])
             and int(headers[b"content-length"]) == len(body))
    return _json(body)


class LocalReads:
    """Executable read side, injectable only by trusted fixture composition."""

    def __init__(self, config):
        self.c = config

    def git(self, *args):
        return _run(("/usr/bin/git", "--no-pager", "--no-replace-objects",
                     "-C", self.c.repository, *args), dict(ENV))

    def repository(self, inventory):
        c = self.c
        head, upstream, branch = probes._git_refs(c.repository)
        raw_config = probes._git_file(c.repository, "config", probes._GIT_CONFIG_LIMIT)
        _require(_ok(raw_config) == c.local_config)
        origin, tracking = probes._parse_local_config(c.local_config)
        _require(_ok(branch) is True and _ok(origin) is True and _ok(tracking) is True)
        _require(_ok(head) == inventory.sha and _sha(_ok(upstream)))
        _require(_ok(probes._marker(c.repository)) == inventory.sha)
        raw_index = probes._git_file(c.repository, "index", index._MAX_BYTES)
        _require(index.compare_index_entries(_ok(raw_index), inventory.entries)
                 is index.IndexResult.MATCH)
        expected = b"".join(f"{e.mode:o} blob {e.oid}\t{e.path}".encode("ascii") + b"\0"
                            for e in sorted(inventory.entries, key=lambda e: e.path))
        _require(self.git("ls-tree", "-rz", "--full-tree", inventory.sha) == expected)
        _require(baseline.compare_tracked_bytes(c.repository, inventory.files)
                 is baseline.Result.MATCH)
        _require(probes._git_file(c.repository, "index", index._MAX_BYTES) == raw_index
                 and probes._git_file(c.repository, "config", probes._GIT_CONFIG_LIMIT) == raw_config
                 and probes._git_refs(c.repository) == (head, upstream, branch)
                 and _ok(probes._marker(c.repository)) == inventory.sha)
        return inventory.sha

    def scope(self):
        c = self.c
        expected = b"".join(p.encode("ascii") + b"\0" for p in c.changed_paths)
        _require(self.git("diff-tree", "--no-commit-id", "--name-only", "--no-renames",
                          "-rz", c.base.sha, c.target.sha, "--") == expected)
        # Ancestry metadata read, never merge/fetch/status/filter execution.
        _require(self.git("merge-base", c.base.sha, c.target.sha) == c.base.sha.encode() + b"\n")
        for inventory in (c.base, c.target):
            expected_tree = b"".join(
                f"{e.mode:o} blob {e.oid}\t{e.path}".encode("ascii") + b"\0"
                for e in sorted(inventory.entries, key=lambda e: e.path))
            _require(self.git("ls-tree", "-rz", "--full-tree", inventory.sha) == expected_tree)
        # Existing code eligibility additionally checks exact base/target/rollback
        # script bodies. No parser or alternate eligibility implementation.
        writer.eligible(Path(c.repository), (c.base.sha, c.target.sha, c.base.sha), c.eligible)

    def lifecycle(self):
        return tuple(_ok(probes._lifecycle(self.c.lifecycle_directory, name))
                     for name in ("travel-mode", "returning-home"))

    def service(self):
        env = dict(ENV, XDG_RUNTIME_DIR=self.c.runtime_directory,
                   DBUS_SESSION_BUS_ADDRESS="unix:path=" + self.c.runtime_directory + "/bus")
        raw = _run(("/usr/bin/systemctl", "--user", "show", "home-hub.service",
                    "--no-pager", "--property=" + ",".join(SERVICE_PROPERTIES)), env)
        _require(len(raw) <= 4096)
        result = {}
        for line in raw.decode("ascii").splitlines():
            key, sep, value = line.partition("=")
            _require(sep and key in SERVICE_PROPERTIES and key not in result)
            result[key] = value
        _require(set(result) == set(SERVICE_PROPERTIES)
                 and result["Id"] == "home-hub.service" and result["LoadState"] == "loaded"
                 and result["ActiveState"] == "active" and result["SubState"] == "running"
                 and re.fullmatch(r"[0-9a-f]{32}", result["InvocationID"])
                 and result["InvocationID"] != "0" * 32
                 and re.fullmatch(r"[1-9][0-9]{0,9}", result["MainPID"])
                 and re.fullmatch(r"[1-9][0-9]{0,19}", result["ActiveEnterTimestampMonotonic"]))
        return result

    def http(self, path):
        return _http(path)

    def journal(self, start, end, invocation):
        # Inclusive --until, exact microsecond interval [start,end).
        begin, finish = _micros(start), _micros(end) - 1
        _require(0 < begin <= finish)
        def stamp(value):
            return f"@{value // 1000000}.{value % 1000000:06d}"
        return _run(("/usr/bin/journalctl", "--user", "--user-unit=home-hub.service",
                     "--no-pager", "--no-tail", "--utc", "--output=json",
                     "--output-fields=PRIORITY,_SYSTEMD_INVOCATION_ID,MESSAGE",
                     "--since=" + stamp(begin), "--until=" + stamp(finish)),
                    dict(ENV, XDG_RUNTIME_DIR=self.c.runtime_directory,
                         DBUS_SESSION_BUS_ADDRESS="unix:path=" + self.c.runtime_directory + "/bus"))


def _journal(raw, start, end, invocation, previous):
    """Keep parser/encoding diagnostics and local message bytes out of reports."""
    try:
        _journal_records(raw, start, end, invocation, previous)
    except Exception:
        raise ValueError("release observations unavailable") from None


def _journal_records(raw, start, end, invocation, previous):
    """Nonempty interval metadata is necessary, never retention/coverage proof."""
    _require(type(raw) is bytes and 0 < len(raw) <= 1024 * 1024 and raw.endswith(b"\n"))
    lines = raw[:-1].split(b"\n")
    _require(len(lines) <= 4096)
    seen, boot, prior, target_seen = set(), None, None, False
    fields = {"__CURSOR", "__REALTIME_TIMESTAMP", "__MONOTONIC_TIMESTAMP", "_BOOT_ID",
              "PRIORITY", "_SYSTEMD_INVOCATION_ID", "MESSAGE"}
    for line in lines:
        _require(len(line) <= 2048)
        obj = _json(line)
        _require(type(obj) is dict and set(obj) == fields)
        cursor = obj["__CURSOR"]
        _require(type(cursor) is str and re.fullmatch(r"[!-~]{1,512}", cursor)
                 and cursor not in seen)
        seen.add(cursor)
        _require(type(obj["_BOOT_ID"]) is str and re.fullmatch(r"[0-9a-f]{32}", obj["_BOOT_ID"]))
        _require(boot is None or boot == obj["_BOOT_ID"])
        boot = obj["_BOOT_ID"]
        for key in ("__REALTIME_TIMESTAMP", "__MONOTONIC_TIMESTAMP"):
            _require(type(obj[key]) is str and re.fullmatch(r"[0-9]{1,20}", obj[key]))
        stamp = int(obj["__REALTIME_TIMESTAMP"])
        mono = int(obj["__MONOTONIC_TIMESTAMP"])
        _require(_micros(start) <= stamp < _micros(end)
                 and (prior is None or prior <= mono))
        prior = mono
        # MESSAGE stays local and is never included in exceptions/results. A
        # stdout StreamHandler does not map Python severity to journal priority.
        message = obj["MESSAGE"]
        _require(type(message) is str and 0 < len(message) <= 1536)
        # Only the actual home_hub console format and Uvicorn's normal console
        # records qualify. Multiline exception/traceback and unknown output refuse.
        app = re.fullmatch(
            r"\[[^\]\r\n]{1,128}\] [0-9]{4}-[0-9]{2}-[0-9]{2} "
            r"[0-9]{2}:[0-9]{2}:[0-9]{2} \| (DEBUG   |INFO    ) \| "
            r"home_hub(?:\.[A-Za-z0-9_]+)* \| [^\r\n]*", message)
        uvicorn = re.fullmatch(r"(?:DEBUG:    |INFO:     )[^\r\n]+", message)
        _require(app is not None or uvicorn is not None)
        _require(type(obj["PRIORITY"]) is str and obj["PRIORITY"] in ("5", "6", "7"))
        _require(type(obj["_SYSTEMD_INVOCATION_ID"]) is str
                 and obj["_SYSTEMD_INVOCATION_ID"] in (previous, invocation)
                 and (not target_seen or obj["_SYSTEMD_INVOCATION_ID"] == invocation))
        target_seen |= obj["_SYSTEMD_INVOCATION_ID"] == invocation
    _require(target_seen)


class Observations:
    """Whole coherent samples, called by Worker only inside its actual lock.

    fresh_advertisement(start_monotonic, base, target) must independently
    authenticate the fixed canonical remote's exact refs/heads/master SHA under
    this lock and return its observation timestamp. It does NOT fetch objects or
    update refs. Protected reviewed scope/config is checked first; exact local
    objects/ancestry/eligibility are checked afterward. Missing objects refuse.
    Canonical deploy.sh still fetches and guards the exact approved target.
    coverage_ready(start_utc, invocation) must establish an available bounded
    retained journal scope/boot/clock/capture/logging and loss-diagnostic contract
    before admission. coverage(start,end,invocation) checks the actual interval
    before AND after capture. Missing installed adapters refuse, never guess True.
    """

    def __init__(self, config, *, reads=None, lock_check=None, fresh_advertisement=None,
                 coverage=None, coverage_ready=None, descendants=None, monotonic=time.monotonic,
                 clock=lambda: datetime.now(timezone.utc)):
        self.c = config
        self.reads = LocalReads(config) if reads is None else reads
        self.lock_check = lock_check
        self.fresh_advertisement, self.coverage = fresh_advertisement, coverage
        self.coverage_ready = coverage_ready
        self.descendants = descendants
        self.monotonic, self.clock = monotonic, clock
        self.before = None
        self.child = None

    def _lock(self):
        _require(self.lock_check is not None)
        self.lock_check()  # actual writer.check_lock, never a bool from ingress

    def _sample(self, inventory):
        self._lock()
        started = self.monotonic()
        head = self.reads.repository(inventory)
        lifecycle = self.reads.lifecycle()
        _require(lifecycle == (False, False))
        service = self.reads.service()
        health = self.reads.http("/health")
        ready = self.reads.http("/api/readiness")
        ping = self.reads.http("/api/ping")
        _require(type(health) is dict and health.get("status") == "healthy"
                 and _sha(health.get("build_sha")) and health["build_sha"] == inventory.sha
                 and ready == {"ready": True} and type(ready.get("ready")) is bool
                 and ping == {"ok": True} and type(ping.get("ok")) is bool)
        _require(self.reads.service() == service and self.reads.lifecycle() == lifecycle
                 and self.reads.repository(inventory) == head
                 and 0 <= self.monotonic() - started <= 30)
        self._lock()
        runtime = verify.Runtime(health["build_sha"], service["InvocationID"], True, True, "healthy")
        _require(verify._runtime(runtime, inventory.sha))
        return runtime

    def preflight(self):
        self.before = None
        _config(self.c)
        self._lock()
        started = self.monotonic()
        self.interval_start = self.clock()
        _require(self.interval_start.tzinfo is timezone.utc)
        # _config validates independently reviewed exact SHA/manifests/scope
        # without target objects or cached-ref equality. Base/lifecycle first.
        runtime = self._sample(self.c.base)
        _require(self.coverage is not None and self.coverage_ready is not None
                 and self.coverage_ready(self.interval_start, runtime.invocation) is True)
        _require(self.fresh_advertisement is not None)
        stamp = self.fresh_advertisement(started, self.c.base.sha, self.c.target.sha)
        _require(type(stamp) in (float, int) and started <= stamp <= self.monotonic()
                 and self.monotonic() - stamp <= 30)
        self._lock()
        self.reads.scope()  # exact local target objects required; never fetch here
        _require(self._sample(self.c.base) == runtime and self.monotonic() - started <= 30)
        _require(self.coverage_ready(self.interval_start, runtime.invocation) is True)
        advertised = self.c.target.sha
        result = verify.Preflight(self.c.base.sha, self.c.base.sha, advertised, runtime,
                                  True, True, True, True, False, False,
                                  True, True, True, True, False, True)
        self.before = result
        return result

    def descendants_stopped(self, child, worker):
        self.child = (child, worker)
        try:
            self._lock()
            return self.descendants is not None and self.descendants.observe(child, worker) is True
        except Exception:
            return False

    def postflight(self):
        _require(self.before is not None and self.before.advertised_target == self.c.target.sha
                 and self.child is not None)
        runtime = self._sample(self.c.target)
        _require(runtime.invocation != self.before.runtime.invocation)
        end = self.clock()
        _require(end.tzinfo is timezone.utc and 0 < (end - self.interval_start).total_seconds() <= 900
                 and self.coverage is not None
                 and self.coverage(self.interval_start, end, runtime.invocation) is True)
        raw = self.reads.journal(self.interval_start, end, runtime.invocation)
        _journal(raw, self.interval_start, end, runtime.invocation, self.before.runtime.invocation)
        _require(self.coverage(self.interval_start, end, runtime.invocation) is True
                 and self._sample(self.c.target) == runtime
                 and self.descendants_stopped(*self.child) is True
                 and 0 <= (self.clock() - end).total_seconds() <= 30)
        self._lock()
        return verify.Postflight(self.c.target.sha, self.c.target.sha, runtime,
                                 True, True, True, True, True)


class Descendants:
    """Recursive cgroup2 evidence excluding exactly the live manager main PID.

    Viable only with independently verified no-escape/no-delegation topology,
    protected procfs/cgroup2 mounts and cooperating writers. Does not prove those
    assumptions, scan unrelated host processes, or kill anything.
    """

    def __init__(self, manager, retained):
        self.manager, self.retained = manager, retained

    def _snapshot(self, group):
        root = baseline._root("/sys/fs/cgroup" + group)
        started = time.monotonic()
        nodes, pids = [], set()

        def walk(fd, path):
            _require(time.monotonic() - started <= 2 and len(nodes) < 128 and len(path) <= 16)
            info = os.fstat(fd)
            raw = os.open("cgroup.procs", os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
            try:
                data = bytearray()
                while True:
                    _require(time.monotonic() - started <= 2)
                    part = os.read(raw, 16385 - len(data))
                    if not part:
                        break
                    data.extend(part)
                    _require(len(data) <= 16384)
            finally:
                os.close(raw)
            _require(len(data) <= 16384 and (not data or data.endswith(b"\n")))
            members = []
            for line in data.splitlines():
                _require(re.fullmatch(rb"[1-9][0-9]{0,9}", line))
                pid = int(line)
                _require(pid not in pids and len(pids) < 1024)
                pids.add(pid)
                members.append(pid)
            # scandir is bounded while iterating (never materialize unbounded list).
            children = []
            count = 0
            with os.scandir(fd) as entries:
                for entry in entries:
                    count += 1
                    _require(count <= 512 and not entry.is_symlink())
                    if entry.is_dir(follow_symlinks=False):
                        children.append(entry.name)
            nodes.append((path, info.st_dev, info.st_ino, tuple(sorted(members)), tuple(sorted(children))))
            for name in sorted(children):
                child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                                dir_fd=fd)
                try:
                    walk(child, path + (name,))
                finally:
                    os.close(child)
        try:
            walk(root, ())
            return tuple(nodes), pids
        finally:
            os.close(root)

    def observe(self, child, worker):
        try:
            _require(sys.platform == "linux" and type(child) is int and child > 0
                     and type(worker) is int and worker == os.getpid() and child != worker)
            state = self.manager.show()
            identity = submit.identity(state, self.manager.request_id)
            _require(state == self.retained and state["MainPID"] == str(worker)
                     and state["ActiveState"] in ("activating", "active")
                     and state["SubState"] in ("start", "running"))
            group = identity["group"]
            def process():
                # Only our still-live worker, never arbitrary /proc PIDs or secrets.
                membership = _ok(probes._file("/proc/" + str(worker), "cgroup", 4096))
                _require(membership == ("0::" + group + "\n").encode("ascii"))
                raw = _ok(probes._file("/proc/" + str(worker), "stat", 4096))
                fields = raw.rsplit(b") ", 1)[1].split()
                _require(raw.startswith(str(worker).encode() + b" (") and len(fields) >= 20
                         and re.fullmatch(rb"[0-9]{1,20}", fields[19]))
                return fields[19]  # field 22: immutable process start ticks
            original = process()
            first, pids = self._snapshot(group)
            _require(pids == {worker})
            second, pids = self._snapshot(group)
            _require(first == second and pids == {worker} and process() == original
                     and self.manager.show() == state)
            return True
        except Exception:
            return False
