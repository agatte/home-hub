"""Exercise the replica CLI with a disposable source and fake transport/crypto."""

import hashlib
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.backup_replica_status import backup_replica_status

fcntl = pytest.importorskip("fcntl", reason="Latitude POSIX file locks")
pytestmark = pytest.mark.skipif(os.name != "posix", reason="Latitude POSIX backup tool")

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/replicate-db.py"
FINGERPRINT = "1" * 40
NOW = 1796126400
RUN_CLI = """
import importlib.util
import sys
from types import SimpleNamespace
spec = importlib.util.spec_from_file_location('replica', sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
now = int(sys.argv[2])
module.time.time = lambda: now
if sys.argv[3] == 'short':
    module.OP_SECONDS = 0.6
if sys.argv[3] == 'full_disk':
    module.os.statvfs = lambda _: SimpleNamespace(f_bavail=0, f_frsize=4096)
sys.argv = sys.argv[1:2] + sys.argv[4:]
sys.exit(module.main())
"""
FAKE = r"""#!/usr/bin/python3
import fcntl
import json
import os
import shutil
import sys
import time
from pathlib import Path

home = Path.home()
mode = (home / 'mode').read_text()
args = sys.argv[1:]
kind = Path(sys.argv[0]).name
if kind == 'gpg':
    # The backup writer must be able to lock its own inode during GPG.
    with (home / 'home-hub/data/backups/.backup.lock').open('rb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    assert {'--no-options', '--no-autostart', '--no-auto-key-retrieve', '--no-encrypt-to'} <= set(args)
    with (home / 'trace').open('a') as log:
        print(json.dumps(['gpg', *args]), file=log)
    if '--list-keys' in args:
        print('pub:u:2048:1:ID:0:0:::::scESC:')
        print('sub:u:2048:1:ID:0:0:::::e:')
        print('fpr:::::::::' + ('2' if mode == 'wrong-key' else '1') * 40 + ':')
        sys.exit(0)
    assert args[args.index('--recipient') + 1] == '1' * 40 + '!'
    assert '--force-mdc' in args and '--encrypt' in args
    assert Path('snapshot.db').stat().st_mode & 0o777 == 0o400
    assert not any(Path('.').glob('snapshot.db-*'))
    Path('ciphertext.gpg').write_bytes(b'encrypted-fixture\0' + Path('snapshot.db').read_bytes())
    sys.exit(0)

assert ['-q', '-F', '/dev/null', '-b', '-'] == args[:5]
assert args[-1] == 'fixture@192.0.2.5'
assert {
    'StrictHostKeyChecking=yes', 'IdentityAgent=none', 'IdentitiesOnly=yes',
    'PreferredAuthentications=publickey', 'GlobalKnownHostsFile=/dev/null',
    'BatchMode=yes', 'UpdateHostKeys=no', 'BindAddress=192.0.2.10',
    'PasswordAuthentication=no', 'KbdInteractiveAuthentication=no',
    'UserKnownHostsFile=' + str(home / '.config/home-hub/backup-replica/known_hosts'),
} <= set(args)
assert 'SSH_AUTH_SOCK' not in os.environ and 'GPG_AGENT_INFO' not in os.environ
root = home / 'remote'
namespace = '/files/homehub-replica-v1/'
for line in sys.stdin:
    with (home / 'trace').open('a') as log:
        print(json.dumps(line.strip().split()), file=log)
    if mode == 'wrong-host':
        print('fixture-secret raw failure', file=sys.stderr)
        sys.exit(1)
    if mode == 'timeout':
        (home / 'child-pid').write_text(str(os.getpid()))
        time.sleep(100)
    verb, *operands = line.strip().split()
    for operand in operands:
        if operand.startswith('/'):
            assert operand.startswith(namespace) and '..' not in operand
    def remote(name):
        return root / name.removeprefix(namespace)
    try:
        if verb == 'mkdir':
            remote(operands[0]).mkdir()
            if mode == 'lost-mkdir':
                sys.exit(1)
        elif verb == 'put':
            item = remote(operands[1])
            assert not item.exists()
            if mode in ('short-put', 'bad-upload'):
                item.write_bytes(b'short')
                if mode == 'short-put':
                    sys.exit(1)
            else:
                shutil.copyfile(operands[0], item)
        elif verb == 'get':
            src = remote(operands[0])
            if mode == 'short-final-get' and not src.name == 'payload.gpg':
                Path(operands[1]).write_bytes(src.read_bytes()[:12])
            else:
                shutil.copyfile(src, operands[1])
        elif verb == 'ln':
            if mode == 'link-fail':
                sys.exit(1)
            os.link(*(remote(item) for item in operands))
            if mode == 'link-lost':
                sys.exit(1)
        elif verb == '-rm':
            remote(operands[0]).unlink(missing_ok=True)
        elif verb == 'rmdir':
            if mode == 'cleanup-fail':
                sys.exit(1)
            remote(operands[0]).rmdir()
        else:
            assert False, line
    except (FileExistsError, FileNotFoundError):
        sys.exit(1)
"""


def private_write(path, content):
    path.write_text(json.dumps(content) if isinstance(content, dict) else content)
    path.chmod(0o600)


@pytest.fixture
def lane(tmp_path):
    home = tmp_path / "home"
    source = home / "home-hub/data/backups"
    source.mkdir(parents=True)
    (source / ".backup.lock").touch()
    state = home / ".local/state/home-hub/backup-replica"
    state.mkdir(parents=True, mode=0o700)
    config = home / ".config/home-hub/backup-replica"
    config.mkdir(parents=True, mode=0o700)
    (config / "gpg").mkdir(mode=0o700)
    settings = {
        "host": "192.0.2.5", "bind_address": "192.0.2.10", "user": "fixture",
        "recipient_subkey": FINGERPRINT,
    }
    known_host = "192.0.2.5 ssh-ed25519 fixture-host-pin\n"
    private_write(config / "config.json", settings)
    private_write(config / "known_hosts", known_host)
    private_write(config / "identity", "fixture-only")
    profile = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()
                             + known_host.encode()).hexdigest()
    remote = home / "remote"
    remote.mkdir()
    (home / "mode").write_text("")
    (home / "trace").touch()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("sftp", "gpg"):
        executable = bin_dir / name
        executable.write_text(FAKE)
        executable.chmod(0o700)
    env = {**os.environ, "HOME": str(home), "TZ": "UTC", "PATH": f"{bin_dir}:/usr/bin:/bin",
           "SSH_AUTH_SOCK": "/fake/agent", "GPG_AGENT_INFO": "/fake/agent"}
    return SimpleNamespace(home=home, source=source, state=state, config=config,
                           profile=profile, remote=remote, env=env)


def name_at(timestamp):
    return "home_hub_" + datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y%m%d_%H%M%S") + ".db"


def snapshot(lane, timestamp=NOW - 60, *, path=None):
    path = lane.source / name_at(timestamp) if path is None else path
    with sqlite3.connect(path) as database:
        database.execute("CREATE TABLE fixture (n INTEGER)")
        database.execute("INSERT INTO fixture VALUES (12345)")
    os.utime(path, (timestamp, timestamp))
    return path


def run(lane, *args, result="verified", now=NOW, scenario="normal", direct=False):
    command = [sys.executable, str(SCRIPT)] if direct else [
        sys.executable, "-c", RUN_CLI, str(SCRIPT), str(now), scenario,
    ]
    process = subprocess.run(
        [*command, *args], env=lane.env, capture_output=True, text=True, timeout=15, check=False,
    )
    assert process.stderr == ""
    assert process.returncode == (0 if result in ("verified", "dry_run") else 1), process.stdout
    output = json.loads(process.stdout)
    assert output.get("result", output.get("mode")) == result
    return output


def trace(lane):
    return [json.loads(line) for line in (lane.home / "trace").read_text().splitlines()]


def set_mode(lane, value):
    (lane.home / "mode").write_text(value)


def journal(lane):
    return json.loads((lane.state / "receipts.json").read_text())


def test_publish_and_confirm_existing_bytes_idempotently(lane):
    local = snapshot(lane, int(time.time()))
    run(lane, direct=True)
    remote = lane.remote / (local.name + ".gpg")
    receipt = journal(lane)["receipts"][local.name]
    assert receipt["cipher_sha256"] == hashlib.sha256(remote.read_bytes()).hexdigest()
    assert receipt["plain_sha256"] == hashlib.sha256(local.read_bytes()).hexdigest()
    assert journal(lane)["pending"] is None
    assert list(lane.state.joinpath("scratch").iterdir()) == []
    assert {p.name for p in lane.remote.iterdir()} == {remote.name}
    assert remote.stat().st_nlink == 1
    before = len(trace(lane))
    run(lane, direct=True)
    assert trace(lane)[before:] == [
        ["get", f"/files/homehub-replica-v1/{remote.name}", "downloaded.gpg"],
    ]
    assert local.read_bytes().startswith(b"SQLite")


@pytest.mark.parametrize("which,expected", [
    (".backup.lock", "source_busy"),
    ("replica.lock", "replica_busy"),
])
def test_locks_are_independent(lane, which, expected):
    snapshot(lane)
    path = lane.source / which if which.startswith(".") else lane.state / which
    path.touch(mode=0o600, exist_ok=True)
    with path.open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        run(lane, result=expected)
    assert trace(lane) == []
    run(lane)


@pytest.mark.parametrize("kind,expected", [
    ("stale", "snapshot_stale"),
    ("future", "snapshot_stale"),
    ("partial", "snapshot_missing"),
    ("symlink", "snapshot_invalid"),
    ("hardlink", "snapshot_invalid"),
    ("sidecar", "snapshot_invalid"),
    ("malformed-date", "snapshot_invalid"),
    ("truncated", "snapshot_invalid"),
    ("garbage", "snapshot_invalid"),
    ("quick-check-corruption", "snapshot_invalid"),
])
def test_rejects_an_ineligible_source(lane, kind, expected):
    if kind in ("stale", "future"):
        snapshot(lane, NOW - 86400 if kind == "stale" else NOW + 60)
    elif kind == "partial":
        snapshot(lane, path=lane.source / (name_at(NOW - 60) + ".partial"))
    elif kind == "symlink":
        (lane.source / name_at(NOW - 60)).symlink_to(snapshot(lane, path=lane.home / "elsewhere"))
    elif kind == "hardlink":
        os.link(snapshot(lane, path=lane.home / "elsewhere"), lane.source / name_at(NOW - 60))
    elif kind == "sidecar":
        source = snapshot(lane)
        (source.parent / (source.name + "-wal")).touch()
    elif kind == "malformed-date":
        snapshot(lane, path=lane.source / "home_hub_20269901_160000.db")
    else:
        source = snapshot(lane)
        data = source.read_bytes()
        if kind == "truncated":
            data = data[:-4096]
        elif kind == "garbage":
            data = b"corrupt"
        else:
            # Corrupt the table's b-tree page while leaving the SQLite header intact.
            data = data[:4096] + b"\x00" * (len(data) - 4096)
        source.write_bytes(data)
        os.utime(source, (NOW - 60, NOW - 60))
    run(lane, result=expected)
    assert trace(lane) == []


@pytest.mark.parametrize("marker", ["travel-mode", "returning-home"])
def test_travel_does_not_contact_transport(lane, marker):
    snapshot(lane)
    (lane.state.parent / marker).symlink_to(lane.home / "missing")
    run(lane, result="paused")
    assert trace(lane) == []


def test_wrong_key_and_secret_material_fail_before_transfer(lane):
    snapshot(lane)
    set_mode(lane, "wrong-key")
    run(lane, result="encryption_failed")
    assert [row[0] for row in trace(lane)] == ["gpg"]
    keydir = lane.config / "gpg/private-keys-v1.d"
    keydir.mkdir(mode=0o700)
    (keydir / "fixture.key").touch()
    run(lane, result="configuration_invalid")
    assert [row[0] for row in trace(lane)] == ["gpg"]


def test_insufficient_local_space_stops_before_staging(lane):
    local = snapshot(lane)
    digest = hashlib.sha256(local.read_bytes()).hexdigest()
    run(lane, result="local_io_failed", scenario="full_disk")
    assert trace(lane) == [] and list((lane.state / "scratch").iterdir()) == []
    assert hashlib.sha256(local.read_bytes()).hexdigest() == digest


def test_wrong_host_reservation_retries_without_fallback(lane):
    snapshot(lane)
    set_mode(lane, "wrong-host")
    run(lane, result="cleanup_uncertain")
    reserved = journal(lane)["pending"]["stage"]
    assert [row[0] for row in trace(lane)] == ["gpg", "gpg", "mkdir"]
    assert not list(lane.remote.iterdir())
    set_mode(lane, "")
    run(lane)
    assert {row[1].split(".stage-")[1] for row in trace(lane) if row[0] == "mkdir"} == {reserved}


def test_unacknowledged_mkdir_is_never_treated_as_owned(lane):
    snapshot(lane)
    set_mode(lane, "lost-mkdir")
    run(lane, result="cleanup_uncertain")
    preexisting = next(lane.remote.iterdir()) / "payload.gpg"
    preexisting.write_bytes(b"foreign")
    set_mode(lane, "")
    run(lane, result="cleanup_uncertain")
    assert preexisting.read_bytes() == b"foreign"
    assert {row[0] for row in trace(lane)} == {"gpg", "mkdir"}


@pytest.mark.parametrize("mode", ["bad-upload", "short-put"])
def test_partial_upload_is_never_published_and_retry_uses_owned_scratch(lane, mode):
    local = snapshot(lane)
    set_mode(lane, mode)
    run(lane, result="transfer_failed")
    assert not (lane.remote / (local.name + ".gpg")).exists()
    assert "ln" not in {row[0] for row in trace(lane)}
    assert not journal(lane)["receipts"]
    set_mode(lane, "")
    run(lane)
    assert len(list(lane.remote.iterdir())) == 1


def test_link_failure_resumes_and_lost_ack_is_verified(lane):
    local = snapshot(lane)
    set_mode(lane, "link-fail")
    run(lane, result="publication_uncertain")
    assert journal(lane)["pending"]["phase"] == "ready"
    assert not journal(lane)["receipts"]
    assert not (lane.remote / (local.name + ".gpg")).exists()
    set_mode(lane, "link-lost")
    run(lane)
    assert journal(lane)["pending"] is None
    assert sum(row[0] == "put" for row in trace(lane)) == 1
    assert sum(row[0] == "ln" for row in trace(lane)) == 2
    assert not any(row[0] == "rename" for row in trace(lane))


def test_existing_foreign_final_is_never_replaced(lane):
    local = snapshot(lane)
    final = lane.remote / (local.name + ".gpg")
    final.write_bytes(b"foreign")
    run(lane, result="publication_uncertain")
    run(lane, result="publication_uncertain")
    assert final.read_bytes() == b"foreign"
    assert not journal(lane)["receipts"]
    assert sum(row[0] == "ln" for row in trace(lane)) == 1


def test_truncated_final_readback_prevents_receipt_and_can_resume(lane):
    local = snapshot(lane)
    set_mode(lane, "short-final-get")
    run(lane, result="publication_uncertain")
    assert not journal(lane)["receipts"]
    assert (lane.remote / (local.name + ".gpg")).exists()
    set_mode(lane, "")
    run(lane)
    assert sum(row[0] == "ln" for row in trace(lane)) == 1


def test_success_receipt_is_durable_before_cleanup_retry(lane):
    local = snapshot(lane)
    set_mode(lane, "cleanup-fail")
    run(lane, result="cleanup_uncertain")
    assert local.name in journal(lane)["receipts"]
    assert journal(lane)["pending"]["phase"] == "cleanup"
    assert backup_replica_status(lane.state, now=NOW)["status"] == "failed"
    run(lane, "--retention-plan", result="state_invalid")
    set_mode(lane, "")
    run(lane)
    assert sum(row[0] == "ln" for row in trace(lane)) == 1


def test_timeout_reaps_child_and_cleans_local_scratch(lane):
    snapshot(lane)
    set_mode(lane, "timeout")
    run(lane, result="timeout", scenario="short")
    assert list((lane.state / "scratch").iterdir()) == []
    pid = int((lane.home / "child-pid").read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    set_mode(lane, "")
    run(lane)


def test_sigterm_cleans_local_scratch_and_releases_lock(lane):
    snapshot(lane)
    set_mode(lane, "timeout")
    process = subprocess.Popen(
        [sys.executable, "-c", RUN_CLI, str(SCRIPT), str(NOW), "normal"],
        env=lane.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        for _ in range(100):
            if (lane.home / "child-pid").exists():
                break
            time.sleep(0.02)
        assert (lane.home / "child-pid").exists()
        process.send_signal(signal.SIGTERM)
        out, err = process.communicate(timeout=5)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    assert process.returncode == 1 and err == ""
    assert json.loads(out) == {"result": "interrupted"}
    assert list((lane.state / "scratch").iterdir()) == []
    set_mode(lane, "")
    run(lane)


def test_receipt_tampering_or_removal_stops_an_existing_run(lane):
    snapshot(lane)
    run(lane)
    start = len(trace(lane))
    receipts = lane.state / "receipts.json"
    original = journal(lane)
    receipts.unlink()
    run(lane, result="state_invalid")
    private_write(receipts, {**original, "profile": "third-party"})
    run(lane, result="state_invalid")
    assert len(trace(lane)) == start


def test_retention_boundaries_and_foreign_objects(lane):
    snapshot(lane)
    run(lane)
    value = journal(lane)
    latest = next(iter(value["receipts"].values()))
    latest_bytes = (lane.remote / (latest["name"] + ".gpg")).read_bytes()
    for age in (30 * 86400 - 1, 30 * 86400, 30 * 86400 + 1):
        item = {**latest, "name": name_at(NOW - age), "snapshot_at": NOW - age}
        value["receipts"][item["name"]] = item
        (lane.remote / (item["name"] + ".gpg")).write_bytes(latest_bytes)
    private_write(lane.state / "receipts.json", value)
    foreign = lane.remote / (name_at(NOW - 45 * 86400) + ".gpg")
    foreign.write_bytes(b"foreign")
    before = len(trace(lane))
    plan = run(lane, "--retention-plan", result="dry_run")
    assert plan == {
        "mode": "dry_run", "retain_days": 30, "preserve": latest["name"] + ".gpg",
        "candidates": [name_at(NOW - 30 * 86400 - 1) + ".gpg"], "more_candidates": False,
    }
    assert [row[0] for row in trace(lane)[before:]] == ["get", "get"]
    assert foreign.read_bytes() == b"foreign"
    assert len(list(lane.remote.iterdir())) == 5
    (lane.remote / plan["candidates"][0]).write_bytes(b"corrupt")
    assert run(lane, "--retention-plan", result="publication_uncertain") == {
        "result": "publication_uncertain",
    }
    (lane.remote / plan["preserve"]).unlink()
    run(lane, result="publication_uncertain")
    run(lane, "--retention-plan", result="state_invalid")


def test_status_is_bounded_and_sanitized(lane):
    status = lane.state / "status.json"
    assert backup_replica_status(lane.state, now=NOW)["status"] == "not_configured"
    local = snapshot(lane)
    run(lane)
    health = backup_replica_status(lane.state, now=NOW)
    assert health == {
        "status": "verified", "last_result": "verified",
        "last_attempt_at": "2026-12-01T12:00:00+00:00",
        "last_verified_snapshot_at": "2026-12-01T11:59:00+00:00",
        "last_verified_at": "2026-12-01T12:00:00+00:00", "age_seconds": 60,
    }
    assert backup_replica_status(lane.state, now=NOW + 31 * 3600)["status"] == "stale"
    local.unlink()
    run(lane, result="snapshot_missing")
    failed = backup_replica_status(lane.state, now=NOW)
    assert failed["status"] == "stale" and failed["age_seconds"] == 60
    assert failed["last_verified_at"] == health["last_verified_at"]
    for bad in ({"recipient": "sensitive"}, "x" * 1025):
        private_write(status, bad)
        assert backup_replica_status(lane.state, now=NOW)["status"] == "invalid"
    status.unlink()
    status.symlink_to(lane.config / "identity")
    assert backup_replica_status(lane.state, now=NOW)["status"] == "invalid"


@pytest.mark.asyncio
async def test_optional_replica_summary_only_on_internal_health(lane, monkeypatch):
    from backend.api.routes import automation, health, routines

    async def no_database(_name):
        return None

    async def no_agents(_request):
        return {}

    monkeypatch.setattr(routines, "load_setting", no_database)
    monkeypatch.setattr(automation, "get_agent_health", no_agents)
    monkeypatch.setattr(health, "backup_replica_status",
                        lambda: backup_replica_status(lane.state, now=NOW))
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(bootstrap_ready=True)))
    snapshot(lane)
    set_mode(lane, "wrong-host")
    run(lane, result="cleanup_uncertain")
    internal = await health.health_check(request)
    assert internal["backup_replica"]["status"] == "failed"
    assert internal["status"] == "healthy"
    assert await health.ping() == {"ok": True}
    assert (await health.readiness(request)).body == b'{"ready":true}'
