"""Phase1 composition, disposable adapters only; no live probes."""
from datetime import datetime, timezone
import json
from types import SimpleNamespace

import pytest

from scripts import latitude_bridge_read_publisher as publisher
from scripts import latitude_bridge_collector as collector
from scripts import latitude_bridge_protocol as protocol
from scripts import latitude_bridge_journal as journal


@pytest.fixture
def harness(monkeypatch):
    monkeypatch.setattr(publisher, "_phase", lambda callback, deadline, allowance: callback())
    now = datetime.now(timezone.utc).replace(microsecond=0)
    base = dict(head="a"*40, marker="a"*40, upstream="a"*40,
                branch_matches=True, origin_matches=True, tracking_matches=True,
                tracked_clean="unknown", travel=False, returning_home=False,
                health="healthy", build_id="a"*8, service="active")
    monkeypatch.setattr(publisher.probes, "collect_status",
        lambda config: collector._snapshot(b"status.v1", base, now, now))
    class Reads:
        def service(self):
            return {"Id": "home-hub.service", "InvocationID": "b"*32}
        def http(self, path):
            if path == "/health":
                return {"status": "degraded", "build_sha": "b"*40, "build_id": "b"*8}
            assert path == "/api/readiness"
            return {"ready": False}
    reads = Reads()
    monkeypatch.setattr(publisher.observations, "LocalReads", lambda config: reads)
    config = SimpleNamespace(repository="fixture", runtime_directory="fixture")
    return config, reads, base


def projected(config):
    raw = publisher.collect_status(config)
    return {k: protocol.project(k, v, now=datetime.now(timezone.utc))["data"]
            for k,v in raw.items()}


def test_v1_compatible_v2_runtime_sample(harness):
    config, _, base = harness
    result = projected(config)
    assert result[b"status.v1"] == base
    v2 = result[b"status.v2"]
    assert v2["tracked_clean"] == "unknown"
    assert v2["health"] == "degraded" and v2["build_sha"] == "b"*40
    assert v2["build_id"] == "b"*8 and v2["ready"] is False
    assert v2["service"] == "active" and v2["service_invocation"] == "b"*32


@pytest.mark.parametrize("failure", ["rollover", "http", "sha-mismatch"])
def test_incoherent_v2_runtime_unknown(harness, failure):
    config, reads, base = harness
    if failure == "rollover":
        states = iter([{"Id": "home-hub.service", "InvocationID": "a"*32},
                       {"Id": "home-hub.service", "InvocationID": "b"*32}])
        reads.service = lambda: next(states)
    elif failure == "http":
        def fail(path):
            raise ValueError("private diagnostic")
        reads.http = fail
    else:
        reads.http = lambda path: {"status": "healthy", "build_id": "a"*8, "build_sha": "b"*40}
    result = projected(config)
    assert result[b"status.v1"] == base
    for key in ("health", "service", "build_id", "build_sha", "ready",
                "service_id", "service_invocation"):
        assert result[b"status.v2"][key] == "unknown"


@pytest.mark.parametrize("status_failure", [False, True])
@pytest.mark.parametrize("stage", [False, True])
def test_missing_coverage_tombstones_journal(harness, monkeypatch, status_failure, stage):
    config, _, _ = harness
    monkeypatch.setattr(publisher, "STATUS_ONLY_STAGE", stage)
    if status_failure:
        def fail(config):
            raise ValueError("private status detail")
        monkeypatch.setattr(publisher, "collect_status", fail)
    records = {}
    def store(c, op, raw, **kw):
        records[op] = raw
    storage = SimpleNamespace(publish_snapshot=store,
        publish_unavailable=lambda c, op: records.update({op: b"unavailable"}))
    # Missing adapter causes collect_window to refuse before _capture.
    monkeypatch.setattr(publisher.journal_reader, "_capture",
                        lambda *a, **k: pytest.fail("no capture without coverage"))
    if stage:
        monkeypatch.setattr(publisher.journal_reader, "collect_window",
                            lambda **kw: pytest.fail("stage must not collect journal"))
    assert publisher.publish(None, config, storage) is (stage and not status_failure)
    assert records[b"journal-summary.v1"] == b"unavailable"
    for op in (b"status.v1", b"status.v2"):
        if status_failure:
            assert records[op] == b"unavailable"
        else:
            protocol.project(op, records[op], now=datetime.now(timezone.utc))


def test_status_only_stage_requires_durable_tombstone(harness, monkeypatch):
    config, _, _ = harness
    assert publisher.STATUS_ONLY_STAGE is True
    assert publisher.REVIEWED_LOCAL_CONFIG_SHA256 == "e341992d383e45ec52a6a1da91f4291fa258abc4d357820a6a9f0057a7fd5bb4"
    assert publisher.COVERAGE_CHECK is None
    monkeypatch.setattr(publisher.journal_reader, "collect_window",
                        lambda **kw: pytest.fail("stage must not collect journal"))
    def fail(c, op):
        assert op == b"journal-summary.v1"
        raise OSError("fixture durability failure")
    storage = SimpleNamespace(publish_snapshot=lambda *a, **kw: None,
                              publish_unavailable=fail)
    with pytest.raises(OSError):
        publisher.publish(None, config, storage)


def test_message_privacy_and_effective_severity():
    raw = dict(__CURSOR="fixture", __REALTIME_TIMESTAMP="1",
               __MONOTONIC_TIMESTAMP="1", _BOOT_ID="a"*32, PRIORITY="6",
               MESSAGE="[fixture] 2026-12-02 12:00:00 | WARNING  | home_hub | private detail")
    projected = journal.project_capture(json.dumps(raw).encode()+b"\n")
    assert b"private" not in projected and b"MESSAGE" not in projected
    assert json.loads(projected)["PRIORITY"] == "4"
    raw["MESSAGE"] = "unknown private text"
    with pytest.raises(ValueError):
        journal.project_capture(json.dumps(raw).encode()+b"\n")


@pytest.mark.parametrize("kind", ["missing", "changed", "unsafe", "wrong-branch", "stable"])
def test_reviewed_config_required_before_git(harness, monkeypatch, kind):
    import hashlib
    config, reads, base = harness
    p = publisher.probes
    def ok(value):
        return p.P(p.S.OK, value)
    data = b"fixture"
    entry = publisher.index.ExpectedEntry("app.py", "a"*40, 0o100644)
    file = publisher.baseline.ExpectedFile("app.py", 7, hashlib.sha256(data).hexdigest(), False)
    inventory = publisher.observations.Inventory(base["head"], (file,), (entry,))
    monkeypatch.setattr(publisher, "REVIEWED_INVENTORY", inventory)
    config_bytes = b"independently reviewed fixture config"
    digest = hashlib.sha256(config_bytes).hexdigest()
    monkeypatch.setattr(publisher, "REVIEWED_LOCAL_CONFIG_SHA256",
                        None if kind == "missing" else "0"*64 if kind == "changed" else digest)
    monkeypatch.setattr(p, "_git_refs", lambda _: (ok(base["head"]), ok(base["upstream"]),
                                                  ok(kind != "wrong-branch")))
    monkeypatch.setattr(p, "_git_file", lambda repo, name, limit:
                        ok(config_bytes if name == "config" else b"index"))
    monkeypatch.setattr(p, "_parse_local_config", lambda _: (
        p.P(p.S.UNAVAILABLE) if kind == "unsafe" else ok(True), ok(True)))
    calls = []
    def git(*args):
        calls.append(args)
        return f"100644 blob {entry.oid}\tapp.py\0".encode()
    reads.git = git
    monkeypatch.setattr(publisher.index, "compare_index_entries", lambda *a:
                        publisher.index.IndexResult.MATCH)
    monkeypatch.setattr(publisher.baseline, "compare_tracked_bytes", lambda *a:
                        publisher.baseline.Result.MATCH)
    result = publisher._clean(config, base["head"], reads)
    if kind == "stable":
        assert result is True and len(calls) == 1
    else:
        assert result == "unknown" and not calls


def test_native_actual_git_clean_dirty_and_hidden_flags(tmp_path, monkeypatch):
    import hashlib
    import subprocess
    import sys
    if sys.platform != "linux":
        pytest.skip("native Linux descriptor/Git fixture")
    repo = tmp_path / "repo"
    repo.mkdir()
    env = dict(publisher.observations.ENV)
    def run(*args):
        return subprocess.run(("/usr/bin/git", "-C", str(repo), *args), env=env,
                              capture_output=True, timeout=3, check=True).stdout
    run("init", "-b", "master")
    path = repo / "app.py"
    original = b"fixture\n"
    path.write_bytes(original)
    run("add", "app.py")
    run("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
        "commit", "-m", "fixture")
    head = run("rev-parse", "HEAD").decode().strip()
    blob = run("rev-parse", "HEAD:app.py").decode().strip()
    run("config", "remote.origin.url", "https://github.com/agatte/home-hub.git")
    run("config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
    run("config", "branch.master.remote", "origin")
    run("config", "branch.master.merge", "refs/heads/master")
    run("update-ref", "refs/remotes/origin/master", head)
    config = SimpleNamespace(repository=str(repo), runtime_directory="/run/user/1000")
    entry = publisher.index.ExpectedEntry("app.py", blob, 0o100644)
    file = publisher.baseline.ExpectedFile("app.py", len(original),
                                           hashlib.sha256(original).hexdigest(), False)
    inventory = publisher.observations.Inventory(head, (file,), (entry,))
    monkeypatch.setattr(publisher, "REVIEWED_INVENTORY", inventory)
    config_file = repo / ".git/config"
    reviewed = config_file.read_bytes()
    monkeypatch.setattr(publisher, "REVIEWED_LOCAL_CONFIG_SHA256",
                        hashlib.sha256(reviewed).hexdigest())
    reads = publisher.observations.LocalReads(config)
    assert publisher._clean(config, head, reads) is True
    path.write_bytes(b"dirty\n")
    assert publisher._clean(config, head, reads) is False
    path.write_bytes(original)
    run("update-index", "--assume-unchanged", "app.py")
    assert publisher._clean(config, head, reads) == "unknown"
    run("update-index", "--no-assume-unchanged", "app.py")
    config_file.write_bytes(reviewed + b"\n[include]\npath = /nonexistent\n")
    monkeypatch.setattr(reads, "git", lambda *a: pytest.fail("unreviewed config invoked Git"))
    assert publisher._clean(config, head, reads) == "unknown"


def test_pinned_committed_inventory():
    from pathlib import Path
    raw = (Path(__file__).resolve().parents[1] / "docs" /
           "latitude_bridge_inventory_79e162ad.json").read_bytes()
    inventory = publisher._decode_inventory(raw)
    assert inventory.sha == publisher._INVENTORY_COMMIT
    assert len(inventory.files) == len(inventory.entries) == 1180
    assert sum(f.size for f in inventory.files) == 82064781
    for bad in (raw + b" ", raw[:-1], b"{}", b"x" * (publisher._INVENTORY_LIMIT + 1)):
        with pytest.raises(ValueError):
            publisher._decode_inventory(bad)


@pytest.mark.parametrize("kind", ["duplicate", "path", "size", "mode", "oid", "fields", "count", "commit"])
def test_inventory_structural_validation(monkeypatch, kind):
    import hashlib
    from pathlib import Path
    raw = (Path(__file__).resolve().parents[1] / "docs" /
           "latitude_bridge_inventory_79e162ad.json").read_bytes()
    obj = json.loads(raw)
    if kind == "duplicate":
        raw = raw.replace(b'{"commit":', b'{"commit":"duplicate","commit":', 1)
    else:
        if kind == "path":
            obj["files"][0]["path"] = "../escape"
        elif kind == "size":
            obj["files"][0]["size"] = True
        elif kind == "mode":
            obj["files"][0]["mode"] = "120000"
        elif kind == "oid":
            obj["files"][0]["oid"] = "0" * 40
        elif kind == "fields":
            obj["files"][0]["extra"] = 1
        elif kind == "count":
            obj["files"].pop()
        else:
            obj["commit"] = "a" * 40
        raw = json.dumps(obj, separators=(",", ":")).encode("ascii")
    # Exercise schema behind the pin; production never takes this digest as input.
    monkeypatch.setattr(publisher, "_INVENTORY_SHA256", hashlib.sha256(raw).hexdigest())
    with pytest.raises(ValueError):
        publisher._decode_inventory(raw)


def test_absent_protected_inventory_abstains(harness, monkeypatch):
    config, reads, base = harness
    def missing():
        raise ValueError()
    monkeypatch.setattr(publisher, "_load_inventory", missing)
    assert publisher._clean(config, base["head"], reads) == "unknown"


@pytest.mark.parametrize("kind", ["valid", "symlink", "hardlink", "mode", "digest"])
@pytest.mark.skipif(__import__("sys").platform != "linux", reason="native descriptor-relative inventory custody")
def test_native_inventory_custody(tmp_path, monkeypatch, kind):
    import os
    from pathlib import Path
    directory = tmp_path / "etc" / "homehub-bridge"
    directory.mkdir(parents=True)
    for p in (tmp_path, tmp_path / "etc", directory):
        p.chmod(0o755)
    source = Path(__file__).resolve().parents[1] / "docs" / "latitude_bridge_inventory_79e162ad.json"
    target = directory / publisher._INVENTORY_NAME
    target.write_bytes(source.read_bytes())
    target.chmod(0o644)
    if kind == "symlink":
        target.rename(directory / "other")
        target.symlink_to("other")
    elif kind == "hardlink":
        os.link(target, directory / "other")
    elif kind == "mode":
        target.chmod(0o664)
    elif kind == "digest":
        target.write_bytes(b"{}")
    real_open, real_fstat = os.open, os.fstat
    def opened(path, flags, *args, **kwargs):
        return real_open(tmp_path if path == "/" else path, flags, *args, **kwargs)
    def metadata(fd):
        info = real_fstat(fd)
        # Only root custody is synthetic; actual no-follow, link count, modes,
        # descriptor reads and digest checks exercise the native filesystem.
        class Info:
            pass
        result = Info()
        for key in dir(info):
            if key.startswith("st_"):
                setattr(result, key, getattr(info, key))
        result.st_uid = result.st_gid = 0
        return result
    monkeypatch.setattr(publisher.os, "open", opened)
    monkeypatch.setattr(publisher.os, "fstat", metadata)
    if kind == "valid":
        assert len(publisher._load_inventory().files) == 1180
    else:
        with pytest.raises((ValueError, OSError)):
            publisher._load_inventory()


def test_read_primitives_retain_reviewed_implementations():
    import ast
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "scripts"
    original = ast.parse((root / "latitude_bridge_release_observations.py").read_text())
    isolated = ast.parse((root / "latitude_bridge_read_observations.py").read_text())
    def definitions(tree):
        result = {}
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                result[node.name] = ast.dump(node, include_attributes=False)
            elif isinstance(node, ast.ClassDef):
                for method in node.body:
                    if isinstance(method, ast.FunctionDef):
                        result[node.name + "." + method.name] = ast.dump(method, include_attributes=False)
        return result
    old, new = definitions(original), definitions(isolated)
    assert new and all(old[k] == v for k, v in new.items())


def test_read_entry_import_closure_excludes_release_code():
    import subprocess
    import sys
    code = ("import sys; from scripts import latitude_bridge_entrypoint; "
            "assert latitude_bridge_entrypoint.publisher is not None; "
            "assert not any(k.startswith('scripts.latitude_bridge_release_') for k in sys.modules)")
    result = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True)
    assert result.returncode == 0


def test_phase1_manifest_exact_import_closure():
    import ast
    import hashlib
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / "docs/latitude_bridge_phase1_manifest.json").read_bytes())
    pending, found = ["scripts/latitude_bridge_entrypoint.py"], set()
    while pending:
        name = pending.pop()
        if name in found:
            continue
        found.add(name)
        assert "release_" not in name
        for node in ast.walk(ast.parse((root / name).read_text())):
            if isinstance(node, ast.ImportFrom) and node.module == "scripts":
                pending.extend("scripts/" + alias.name + ".py" for alias in node.names)
    assert {row["source"] for row in manifest["files"]} == found | {
        "docs/latitude_bridge_inventory_79e162ad.json"}
    destinations = set()
    for row in manifest["files"]:
        raw = (root / row["source"]).read_bytes()
        assert len(raw) == row["size"]
        assert hashlib.sha256(raw).hexdigest() == row["sha256"]
        assert row["destination"] not in destinations
        destinations.add(row["destination"])
        assert row["owner"] == "root:root" and row["mode"] == "0644"
