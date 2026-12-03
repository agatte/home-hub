"""Fixed Phase 1 publisher composition; reviewed evidence is installation-owned.

No request supplies inventory, coverage, paths or commands. Safe Git config
and journal coverage deliberately abstain until separately reviewed installation.
"""

import hashlib
import json
import os
import stat
import sys
import re
import time
from datetime import datetime, timezone
from types import SimpleNamespace

from scripts import latitude_bridge_baseline as baseline
from scripts import latitude_bridge_collector as collector
from scripts import latitude_bridge_index as index
from scripts import latitude_bridge_journal_reader as journal_reader
from scripts import latitude_bridge_publish_budget as budget
from scripts import latitude_bridge_probes as probes
from scripts import latitude_bridge_read_observations as observations

# Independently reviewed complete exact-current-commit Inventory, NOT generated
# from the mutable checkout or a request. None uses the fixed pinned loader.
REVIEWED_INVENTORY = None
_INVENTORY_NAME = "inventory-79e162ad.json"
_INVENTORY_SHA256 = "81ad904850d588c9c9577c821c3c84300ede1332ce8fc97dcac59864da907e6c"
_INVENTORY_COMMIT = "79e162ad3f2088aa384cb126d03f87ba2f8b1af9"
_INVENTORY_LIMIT = 256 * 1024


def _decode_inventory(raw):
    """Only the independently reviewed artifact is a baseline, never arbitrary JSON."""
    if (type(raw) is not bytes or not 0 < len(raw) <= _INVENTORY_LIMIT
            or hashlib.sha256(raw).hexdigest() != _INVENTORY_SHA256):
        raise ValueError()
    obj = json.loads(raw.decode("ascii"), object_pairs_hook=probes._pairs)
    if (type(obj) is not dict
            or set(obj) != {"commit", "tree", "github_metadata_sha256", "files"}
            or obj["commit"] != _INVENTORY_COMMIT
            or obj["tree"] != "51ded8946efc2a51b3527866d7ad3c930775897e"
            or obj["github_metadata_sha256"] != "6947ba15d994ad03157ffa874165f71861cc1143e823a9871a5c4a1e5682433e"
            or type(obj["files"]) is not list or len(obj["files"]) != 1180):
        raise ValueError()
    files, entries = [], []
    for row in obj["files"]:
        if (type(row) is not dict or set(row) != {"path", "mode", "oid", "size", "sha256"}
                or row["mode"] not in ("100644", "100755")):
            raise ValueError()
        files.append(baseline.ExpectedFile(row["path"], row["size"], row["sha256"],
                                           row["mode"] == "100755"))
        entries.append(index.ExpectedEntry(row["path"], row["oid"], int(row["mode"], 8)))
    files, entries = tuple(files), tuple(entries)
    baseline._validate(files)
    index._expected(entries)
    if tuple(f.path for f in files) != tuple(sorted(f.path for f in files)):
        raise ValueError()
    return observations.Inventory(obj["commit"], files, entries)


def _load_inventory():
    """Fixed protected installation path; no requester/environment activation."""
    if sys.platform != "linux":
        raise ValueError()
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    directory = os.open("/", flags | os.O_DIRECTORY)
    try:
        for part in (None, "etc", "homehub-bridge"):
            if part is not None:
                child = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
                os.close(directory)
                directory = child
            info = os.fstat(directory)
            if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_gid != 0
                    or stat.S_IMODE(info.st_mode) != 0o755):
                raise ValueError()
        fd = os.open(_INVENTORY_NAME, flags | os.O_NONBLOCK, dir_fd=directory)
        try:
            before = os.fstat(fd)
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                    or before.st_uid != 0 or before.st_gid != 0
                    or stat.S_IMODE(before.st_mode) != 0o644
                    or not 0 < before.st_size <= _INVENTORY_LIMIT):
                raise ValueError()
            raw = bytearray()
            while len(raw) <= _INVENTORY_LIMIT:
                chunk = os.read(fd, min(8192, _INVENTORY_LIMIT + 1 - len(raw)))
                if not chunk:
                    break
                raw.extend(chunk)
            after = os.fstat(fd)
            fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
            if (len(raw) != before.st_size
                    or any(getattr(before, k) != getattr(after, k) for k in fields)):
                raise ValueError()
            return _decode_inventory(bytes(raw))
        finally:
            os.close(fd)
    finally:
        os.close(directory)
# Bind the Git metadata command to independently reviewed safe local config
# without persisting config values or credentials in the installed code.
REVIEWED_LOCAL_CONFIG_SHA256 = "e341992d383e45ec52a6a1da91f4291fa258abc4d357820a6a9f0057a7fd5bb4"
# Reuse the fixed reader's (start,end) coverage primitive. It must independently
# establish unit scope, retention, clock/boot continuity and loss diagnostics.
# A constant True, command exit or a nonempty journal is not this evidence.
COVERAGE_CHECK = None
# Explicit status-only staging package; not a requester option.
# Full Phase1 activation must separately change this fixed constant.
STATUS_ONLY_STAGE = True


def _clean(config, head, reads):
    """Bind raw files and strict index to independently reviewed exact HEAD tree."""
    unknown = "unknown"
    try:
        inventory = REVIEWED_INVENTORY
        if inventory is None:
            inventory = _load_inventory()
        if type(inventory) is not observations.Inventory or inventory.sha != head:
            return unknown
        baseline._validate(inventory.files)
        index._expected(inventory.entries)
        files = {f.path: f for f in inventory.files}
        if (set(files) != {e.path for e in inventory.entries}
                or any(files[e.path].executable != (e.mode == 0o100755) for e in inventory.entries)):
            return unknown
        before = probes._git_refs(config.repository)
        raw_config = probes._git_file(config.repository, "config", probes._GIT_CONFIG_LIMIT)
        raw_index = probes._git_file(config.repository, "index", index._MAX_BYTES)
        if (before[0] != probes.P(probes.S.OK, head)
                or raw_config.state is not probes.S.OK or raw_config.value is None
                or raw_index.state is not probes.S.OK):
            return unknown
        # Local Git commands can load repository config (including includes).
        # Do not invoke them solely because the observed config stayed stable.
        if (type(REVIEWED_LOCAL_CONFIG_SHA256) is not str
                or hashlib.sha256(raw_config.value).hexdigest() != REVIEWED_LOCAL_CONFIG_SHA256
                or before[2] != probes.P(probes.S.OK, True)):
            return unknown
        origin, tracking = probes._parse_local_config(raw_config.value)
        if (origin, tracking) != (probes.P(probes.S.OK, True), probes.P(probes.S.OK, True)):
            return unknown
        if probes._git_file(config.repository, "config", probes._GIT_CONFIG_LIMIT) != raw_config:
            return unknown
        expected = b"".join(f"{e.mode:o} blob {e.oid}\t{e.path}".encode("ascii") + b"\0"
                            for e in sorted(inventory.entries, key=lambda e: e.path))
        if reads.git("ls-tree", "-rz", "--full-tree", head) != expected:
            return unknown
        staged = index.compare_index_entries(raw_index.value, inventory.entries)
        raw = baseline.compare_tracked_bytes(config.repository, inventory.files)
        if (probes._git_refs(config.repository) != before
                or probes._git_file(config.repository, "config", probes._GIT_CONFIG_LIMIT) != raw_config
                or probes._git_file(config.repository, "index", index._MAX_BYTES) != raw_index):
            return unknown
        if staged is index.IndexResult.DIFFERENT or raw is baseline.Result.DIFFERENT:
            return False
        return True if staged is index.IndexResult.MATCH and raw is baseline.Result.MATCH else unknown
    except Exception:
        return unknown


def _runtime(config):
    """One independent bracketed v2 runtime sample, inside a bounded phase."""
    reads = observations.LocalReads(config)
    runtime_unknown = dict(health="unknown", build_id="unknown", service="unknown",
                           build_sha="unknown", ready="unknown",
                           service_id="unknown", service_invocation="unknown")
    extended = {}
    extended.update(runtime_unknown)
    try:
        before = reads.service()
        health = reads.http("/health")
        ready = reads.http("/api/readiness")
        after = reads.service()
        if before != after:
            raise ValueError()
        extended.update(service="active", service_id=before["Id"],
                        service_invocation=before["InvocationID"])
        if type(health) is dict and health.get("status") in ("healthy", "degraded", "unhealthy"):
            extended["health"] = health["status"]
            build_id = health.get("build_id")
            sha = health.get("build_sha")
            if type(build_id) is str and re.fullmatch(r"[0-9a-f]{8}", build_id):
                if observations._sha(sha) and not sha.startswith(build_id):
                    raise ValueError()
                extended["build_id"] = build_id
            if observations._sha(sha):
                extended["build_sha"] = sha
        if type(ready) is dict and set(ready) == {"ready"} and type(ready["ready"]) is bool:
            extended["ready"] = ready["ready"]
    except Exception:
        # Full runtime claims require a stable, loaded active fixed service.
        extended.update(runtime_unknown)
    return extended


def _phase(callback, deadline, allowance):
    return budget.run(callback, min(deadline, time.monotonic() + allowance))


def collect_status(config):
    """Prioritize status; all collection phases share one monotonic budget.

    Per-phase isolation also bounds slow mandatory filesystem/runtime reads.
    No timeout refreshes the clock or prevents other independent observations.
    Publication/fsync remains subject to the external manager's hard bound.
    """
    deadline = time.monotonic() + budget.COLLECTION
    started = datetime.now(timezone.utc).replace(microsecond=0)
    unknown = probes.P(probes.S.UNAVAILABLE)
    empty = collector.StatusProbes(**{key: unknown for key in
                                      collector.StatusProbes.__dataclass_fields__})
    data = json.loads(collector.collect_status(empty, generated_at=started,
                                              now=started))["data"]
    raw = _phase(lambda: json.loads(probes.collect_status(config)), deadline, 4.0)
    if raw is not None:
        try:
            encoded = json.dumps(raw, separators=(",", ":")).encode("ascii")
            data = collector.protocol.project(b"status.v1", encoded,
                       now=datetime.now(timezone.utc))["data"]
        except Exception:
            pass
    extended = dict(data)
    extended.update(dict.fromkeys(("health", "build_id", "service", "build_sha",
                                   "ready", "service_id", "service_invocation"), "unknown"))
    runtime = _phase(lambda: _runtime(config), deadline, 4.0)
    if type(runtime) is dict:
        try:
            candidate = dict(extended, **runtime)
            collector._snapshot(b"status.v2", candidate, started, datetime.now(timezone.utc))
            # Require exactly the runtime projection; never overwrite repository facts.
            if set(runtime) == {"health", "build_id", "service", "build_sha", "ready",
                                "service_id", "service_invocation"}:
                extended = candidate
        except Exception:
            pass
    clean = _phase(lambda: _clean(config, data["head"],
                         observations.LocalReads(SimpleNamespace(
                             repository=config.repository,
                             runtime_directory=config.runtime_directory))), deadline, 2.0)
    clean = clean if type(clean) is bool else "unknown"
    data["tracked_clean"] = extended["tracked_clean"] = clean
    now = datetime.now(timezone.utc)
    return {b"status.v1": collector._snapshot(b"status.v1", data, started, now),
            b"status.v2": collector._snapshot(b"status.v2", extended, started, now)}


def publish(config, probe_config, storage):
    """Publish bounded independent files; failed journal capture cannot be healthy.

    Return False if an enabled publication fails. The explicit status-only
    stage requires a durable journal tombstone, never journal success. Full
    mode still fails on unavailable journal coverage.
    """
    complete = True
    try:
        for operation, snapshot in collect_status(probe_config).items():
            storage.publish_snapshot(config, operation, snapshot, now=datetime.now(timezone.utc))
    except Exception:
        # Detected failed collection cannot leave a known-obsolete fresh status.
        # If storage itself fails, the old file can survive until protocol expiry.
        complete = False
        for operation in (b"status.v1", b"status.v2"):
            storage.publish_unavailable(config, operation)
    if STATUS_ONLY_STAGE:
        # No journal collection or old successful summary survives this stage.
        storage.publish_unavailable(config, b"journal-summary.v1")
        return complete
    try:
        snapshot = journal_reader.collect_window(
            coverage_check=COVERAGE_CHECK, runtime_directory=probe_config.runtime_directory)
        storage.publish_snapshot(config, b"journal-summary.v1", snapshot, now=datetime.now(timezone.utc))
    except Exception:
        storage.publish_unavailable(config, b"journal-summary.v1")
        return False
    return complete
