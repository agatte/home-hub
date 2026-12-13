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
NOW = int(datetime(2026, 12, 1, 4, 48, tzinfo=timezone.utc).timestamp())
RUN_CLI = """
import importlib.util
import os
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace
spec = importlib.util.spec_from_file_location('replica', sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
now = int(sys.argv[2])
module.time.time = lambda: now
if sys.argv[3] == 'short':
    module.OP_SECONDS = 0.6
if sys.argv[3] == 'failed-status-write':
    write = module.atomic_json
    def refuse_final_status(path, value):
        if path.name == 'status.json' and value['result'] != 'running':
            raise OSError('fixture status write failure')
        write(path, value)
    module.atomic_json = refuse_final_status
if sys.argv[3] == 'full_disk':
    module.os.statvfs = lambda _: SimpleNamespace(f_bavail=0, f_frsize=4096)
if sys.argv[3] == 'low-before-get':
    def disk(_):
        trace = (Path.home() / 'trace').read_text()
        available = 32769 if '"put"' in trace else 1000000
        return SimpleNamespace(f_bavail=available, f_frsize=4096)
    module.os.statvfs = disk
if sys.argv[3].startswith('replace-'):
    original = os.open
    target = '.backup.lock' if sys.argv[3] == 'replace-lock' else '.db'
    def replace_at_open(path, *args, **kwargs):
        if str(path).endswith(target):
            path = Path(path)
            moved = path.with_name('prior-' + path.name)
            if not moved.exists():
                path.rename(moved)
                shutil.copy2(moved, path)
        return original(path, *args, **kwargs)
    module.os.open = replace_at_open
if sys.argv[3] == 'rename-travel':
    original_lstat = Path.lstat
    def lstat_with_rename(path, *args, **kwargs):
        if path.name == 'travel-mode':
            path.with_name('returning-home').rename(path)
            raise FileNotFoundError()
        return original_lstat(path, *args, **kwargs)
    Path.lstat = lstat_with_rename
sys.argv = sys.argv[1:2] + sys.argv[4:]
sys.exit(module.main())
"""
FAKE = r"""import fcntl
import json
import os
import resource
import shutil
import sys
import time
from pathlib import Path

home = Path.home()
mode = (home / 'mode').read_text()
args = sys.argv[1:]
kind = Path(sys.argv[0]).name

def copy_fixture(source, destination):
    # Stream the fake transfer without a kernel fast-copy EOF probe at RLIMIT_FSIZE.
    with Path(source).open('rb') as source_file, Path(destination).open('xb') as destination_file:
        shutil.copyfileobj(source_file, destination_file)


if kind == 'gpg':
    # The backup writer must be able to lock its own inode during GPG.
    with (home / 'home-hub/data/backups/.backup.lock').open('rb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    assert {'--no-options', '--no-autostart', '--no-auto-key-retrieve', '--no-encrypt-to',
            '--no-default-recipient'} <= set(args)
    with (home / 'trace').open('a') as log:
        print(json.dumps(['gpg', *args]), file=log)
    if '--list-keys' in args:
        assert 'show-unusable-uids,show-unusable-subkeys' in args
        primary_capabilities = 'sceESC' if mode == 'primary-encrypt' else 'scESC'
        print('pub:u:2048:1:ID:0:0:::::' + primary_capabilities + ':')
        print('fpr:::::::::' + '3' * 40 + ':')
        print('uid:u::::::::fixture:')
        print('sub:u:2048:1:ID:0:0:::::e:')
        print('fpr:::::::::' + ('2' if mode == 'wrong-key' else '1') * 40 + ':')
        if mode in ('extra-encrypt', 'restricted-adsk', 'extra-primary', 'unexpected-layout'):
            kind, capability = {
                'extra-encrypt': ('sub', 'e'), 'restricted-adsk': ('sub', 'r'),
                'extra-primary': ('pub', 'sc'), 'unexpected-layout': ('grp', ''),
            }[mode]
            print(kind + ':u:2048:1:ID:0:0:::::' + capability + ':')
            print('fpr:::::::::' + '4' * 40 + ':')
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
    if mode in ('timeout', 'spawn-timeout'):
        (home / 'child-pid').write_text(str(os.getpid()))
        (home / 'child-cwd').write_text(str(Path.cwd()))
        if mode == 'spawn-timeout':
            child = os.fork()
            if child == 0:
                time.sleep(100)
                os._exit(0)
            (home / 'grandchild-pid').write_text(str(child))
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
                copy_fixture(operands[0], item)
        elif verb == 'get':
            src = remote(operands[0])
            if mode == 'oversized-final' and src.name != 'payload.gpg':
                wanted = src.stat().st_size
                assert resource.getrlimit(resource.RLIMIT_FSIZE) == (wanted, wanted)
                dest = Path(operands[1])
                try:
                    dest.write_bytes(src.read_bytes() + b'x' * 8192)
                except OSError:
                    assert dest.stat().st_size <= wanted
                    (home / 'limit-proof').touch()
                    sys.exit(1)
                assert False, 'oversized download succeeded'
            if mode == 'short-final-get' and not src.name == 'payload.gpg':
                Path(operands[1]).write_bytes(src.read_bytes()[:12])
            else:
                copy_fixture(src, operands[1])
            if mode == 'travel-after-final' and src.name != 'payload.gpg':
                (home / '.local/state/home-hub/travel-mode').touch()
        elif verb == 'ln':
            if mode == 'link-fail':
                sys.exit(1)
            os.link(*(remote(item) for item in operands))
            if mode == 'link-lost':
                sys.exit(1)
        else:
            assert False, line
    except (FileExistsError, FileNotFoundError):
        sys.exit(1)
    except OSError as error:
        with (home / 'fixture-errors').open('a') as log:
            print(f'{verb}: {type(error).__name__} errno={error.errno}', file=log)
        raise
"""


def private_write(path, content):
    path.write_text(json.dumps(content) if isinstance(content, dict) else content)
    path.chmod(0o600)


@pytest.fixture
def lane(tmp_path):
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    source = home / "home-hub/data/backups"
    source.mkdir(parents=True, mode=0o700)
    (source / ".backup.lock").touch(mode=0o600)
    state = home / ".local/state/home-hub/backup-replica"
    state.parent.mkdir(parents=True, mode=0o700)
    state.mkdir(mode=0o700)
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
        executable.write_text(f"#!{sys.executable}\n{FAKE}")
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


def run(lane, *args, result="verified", now=NOW, scenario="normal"):
    command = [sys.executable, "-c", RUN_CLI, str(SCRIPT), str(now), scenario]
    process = subprocess.run(
        [*command, *args], env=lane.env, capture_output=True, text=True, timeout=15, check=False,
    )

    def diagnostic():
        errors = lane.home / "fixture-errors"
        return process.stdout + (errors.read_text() if errors.exists() else "")

    assert process.stderr == ""
    assert process.returncode == (0 if result in ("verified", "dry_run") else 1), diagnostic()
    output = json.loads(process.stdout)
    assert output.get("result", output.get("mode")) == result, diagnostic()
    return output


def trace(lane):
    return [json.loads(line) for line in (lane.home / "trace").read_text().splitlines()]


def set_mode(lane, value):
    (lane.home / "mode").write_text(value)


def journal(lane):
    return json.loads((lane.state / "receipts.json").read_text())


def abandoned_stage(lane):
    scratch = lane.state / "scratch"
    scratch.mkdir(mode=0o700, exist_ok=True)
    attempt = scratch / ("attempt-" + "1" * 32)
    attempt.mkdir(mode=0o700)
    plain = snapshot(lane, path=attempt / "snapshot.db")
    plain.chmod(0o400)
    return attempt


def test_publish_and_confirm_existing_bytes_idempotently(lane):
    local = snapshot(lane)
    run(lane)
    remote = lane.remote / (local.name + ".gpg")
    receipt = journal(lane)["receipts"][local.name]
    assert receipt["cipher_sha256"] == hashlib.sha256(remote.read_bytes()).hexdigest()
    assert receipt["plain_sha256"] == hashlib.sha256(local.read_bytes()).hexdigest()
    assert journal(lane)["pending"] is None
    assert list(lane.state.joinpath("scratch").iterdir()) == []
    stage = lane.remote / (".stage-" + receipt["stage"]) / "payload.gpg"
    assert remote.samefile(stage) and remote.stat().st_nlink == 2
    before = len(trace(lane))
    run(lane)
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
    ("off-schedule", "snapshot_missing"),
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
    elif kind == "off-schedule":
        snapshot(lane, NOW - 3600)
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


@pytest.mark.parametrize("scenario", ["replace-lock", "replace-snapshot"])
def test_opened_inode_must_match_selection(lane, scenario):
    snapshot(lane)
    run(lane, scenario=scenario, result="snapshot_invalid")
    assert trace(lane) == []


@pytest.mark.parametrize("marker", ["travel-mode", "returning-home"])
def test_travel_does_not_contact_transport(lane, marker):
    snapshot(lane)
    (lane.state.parent / marker).symlink_to(lane.home / "missing")
    run(lane, result="paused")
    assert trace(lane) == []


def test_marker_rename_across_absent_observations_fails_closed(lane):
    snapshot(lane)
    (lane.state.parent / "returning-home").touch()
    run(lane, scenario="rename-travel", result="paused")
    assert (lane.state.parent / "travel-mode").exists()
    assert trace(lane) == []


def test_travel_after_download_prevents_verified_receipt(lane):
    snapshot(lane)
    set_mode(lane, "travel-after-final")
    run(lane, result="paused")
    assert not journal(lane)["receipts"]
    assert journal(lane)["pending"]["phase"] == "ready"
    assert backup_replica_status(lane.state, now=NOW)["status"] == "paused"
    (lane.state.parent / "travel-mode").unlink()
    set_mode(lane, "")
    run(lane)


@pytest.mark.parametrize("mode", ["primary-encrypt", "extra-encrypt", "restricted-adsk",
                                "extra-primary", "unexpected-layout"])
def test_gpg_rejects_any_unexpected_recipient_layout(lane, mode):
    snapshot(lane)
    set_mode(lane, mode)
    run(lane, result="encryption_failed")
    assert [row[0] for row in trace(lane)] == ["gpg"]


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


def test_receipt_size_reserve_is_checked_again_before_download(lane):
    snapshot(lane)
    run(lane, result="local_io_failed", scenario="low-before-get")
    assert [row[0] for row in trace(lane)] == ["gpg", "gpg", "mkdir", "put"]
    assert journal(lane)["pending"]["phase"] == "allocated"
    run(lane)


def test_wrong_host_reservation_retries_without_fallback(lane):
    snapshot(lane)
    set_mode(lane, "wrong-host")
    run(lane, result="stage_uncertain")
    reserved = journal(lane)["pending"]["record"]["stage"]
    assert [row[0] for row in trace(lane)] == ["gpg", "gpg", "mkdir"]
    assert not list(lane.remote.iterdir())
    set_mode(lane, "")
    run(lane)
    assert {row[1].split(".stage-")[1] for row in trace(lane) if row[0] == "mkdir"} == {reserved}


def test_unacknowledged_mkdir_is_never_treated_as_owned(lane):
    snapshot(lane)
    set_mode(lane, "lost-mkdir")
    run(lane, result="stage_uncertain")
    preexisting = next(lane.remote.iterdir()) / "payload.gpg"
    preexisting.write_bytes(b"foreign")
    set_mode(lane, "")
    run(lane, result="stage_uncertain")
    assert preexisting.read_bytes() == b"foreign"
    assert {row[0] for row in trace(lane)} == {"gpg", "mkdir"}


@pytest.mark.parametrize("mode", ["bad-upload", "short-put"])
def test_partial_upload_is_never_published_or_removed(lane, mode):
    local = snapshot(lane)
    set_mode(lane, mode)
    run(lane, result="transfer_failed" if mode == "short-put" else "stage_uncertain")
    assert not (lane.remote / (local.name + ".gpg")).exists()
    assert "ln" not in {row[0] for row in trace(lane)}
    assert not journal(lane)["receipts"]
    pending = journal(lane)["pending"]
    path = lane.remote / (".stage-" + pending["record"]["stage"]) / "payload.gpg"
    path.write_bytes(b"replaced")
    run(lane, result="stage_uncertain")
    path.unlink()
    run(lane, result="stage_uncertain")
    assert journal(lane)["pending"] == pending
    assert {row[0] for row in trace(lane)} == {"gpg", "mkdir", "put", "get"}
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


def test_oversized_final_download_is_enforced_by_hard_file_limit(lane):
    snapshot(lane)
    set_mode(lane, "oversized-final")
    run(lane, result="publication_uncertain")
    assert (lane.home / "limit-proof").exists()
    assert not journal(lane)["receipts"]
    run(lane, "--retention-plan", result="state_invalid")
    set_mode(lane, "")
    run(lane)
    assert sum(row[0] == "ln" for row in trace(lane)) == 1


def test_sigkill_owner_stops_group_and_uses_fresh_scratch(lane):
    snapshot(lane)
    set_mode(lane, "spawn-timeout")
    process = subprocess.Popen(
        [sys.executable, "-c", RUN_CLI, str(SCRIPT), str(NOW), "normal"], env=lane.env,
    )
    try:
        grandchild = lane.home / "grandchild-pid"
        for _ in range(100):
            if grandchild.exists() and grandchild.read_text():
                break
            time.sleep(0.02)
        assert grandchild.exists()
        abandoned = Path((lane.home / "child-cwd").read_text())
        pids = [int((lane.home / name).read_text()) for name in ("child-pid", "grandchild-pid")]
        deferred_plaintext = abandoned_stage(lane)
        run(lane, result="replica_busy")
        assert (deferred_plaintext / "snapshot.db").is_file()
    finally:
        process.kill()
        process.wait(timeout=5)
    with (lane.state / "replica.lock").open("rb") as lock:
        for _ in range(100):
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(0.02)
        else:
            pytest.fail("guardian did not release replica lock")
    for pid in pids:
        record = Path(f"/proc/{pid}/stat")
        try:
            assert record.read_text().split(") ", 1)[1][0] == "Z"
        except FileNotFoundError:
            pass
    assert abandoned.is_dir()
    set_mode(lane, "timeout")
    run(lane, result="timeout", scenario="short")
    assert Path((lane.home / "child-cwd").read_text()) != abandoned
    assert not abandoned.exists() and not deferred_plaintext.exists()
    set_mode(lane, "")
    run(lane)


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


@pytest.mark.parametrize("kind", ["previous-day", "older-time", "different-stage"])
def test_verified_status_prevents_ledger_rollback_or_substitution(lane, kind):
    local = snapshot(lane)
    run(lane)
    earlier = journal(lane)
    later = NOW + 86400
    new = snapshot(lane, later - 60)
    run(lane, now=later)
    value = journal(lane)
    if kind == "previous-day":
        value = earlier
    elif kind == "older-time":
        value["receipts"][new.name]["verified_at"] -= 1
    else:
        value["receipts"][new.name]["stage"] = "f" * 32
    private_write(lane.state / "receipts.json", value)
    position = len(trace(lane))
    run(lane, "--retention-plan", now=later, result="state_invalid")
    for offset in (1, 2):
        run(lane, now=later + offset, result="state_invalid")
        status = backup_replica_status(lane.state, now=later + offset)
        assert status["last_result"] == "state_invalid"
        assert status["last_verified_snapshot_at"] == "2026-12-02T04:47:00+00:00"
        assert status["last_verified_at"] == "2026-12-02T04:48:00+00:00"
    assert len(trace(lane)) == position and local.exists()


@pytest.mark.parametrize("next_day", [False, True])
def test_durable_ledger_can_advance_a_matching_status_after_crash(lane, next_day):
    snapshot(lane)
    run(lane)
    status = lane.state / "status.json"
    saved = status.read_text()
    later = NOW + (86400 if next_day else 1)
    if next_day:
        snapshot(lane, later - 60)
    run(lane, now=later)
    private_write(status, saved)
    position = len(trace(lane))
    run(lane, now=later + 1)
    assert [row[0] for row in trace(lane)[position:]] == ["get"]
    assert json.loads(status.read_text())["verified_at"] == later + 1


def test_scratch_failure_publishes_attempt_and_preserves_receipt(lane):
    snapshot(lane)
    run(lane)
    prior = backup_replica_status(lane.state, now=NOW)
    before = len(trace(lane))
    foreign = lane.state / "scratch" / "foreign"
    foreign.write_text("fixture foreign")
    run(lane, now=NOW + 60, result="state_invalid")
    health = backup_replica_status(lane.state, now=NOW + 60)
    assert health["status"] == "failed" and health["last_result"] == "state_invalid"
    assert health["last_attempt_at"] != prior["last_attempt_at"]
    assert health["last_verified_at"] == prior["last_verified_at"]
    assert foreign.read_text() == "fixture foreign" and len(trace(lane)) == before


@pytest.mark.parametrize("case,result", [
    ("travel-mode", "paused"),
    ("returning-home", "paused"),
    ("invalid-ledger", "state_invalid"),
    ("absent-ledger", "state_invalid"),
    ("invalid-profile", "configuration_invalid"),
    ("absent-profile", "configuration_invalid"),
    ("invalid-status", "state_invalid"),
    ("absent-status", "snapshot_missing"),
    ("unwritable-status", "status_write_failed"),
])
def test_abandoned_plaintext_is_cleaned_even_when_admission_fails(lane, case, result):
    source = snapshot(lane)
    run(lane)
    attempt = abandoned_stage(lane)
    ledger, status = (lane.state / name for name in ("receipts.json", "status.json"))
    profile = lane.config / "config.json"
    if case in ("travel-mode", "returning-home"):
        (lane.state.parent / case).touch()
    elif case == "invalid-ledger":
        private_write(ledger, "broken fixture ledger")
    elif case == "absent-ledger":
        ledger.unlink()
    elif case == "invalid-profile":
        private_write(profile, "broken fixture profile")
    elif case == "absent-profile":
        profile.unlink()
    elif case == "invalid-status":
        private_write(status, "broken fixture status")
    elif case == "absent-status":
        status.unlink()
        source.unlink()
    elif case == "unwritable-status":
        (lane.state / "status.new").mkdir()
    retained = {path: path.read_bytes() for path in (ledger, profile) if path.exists()}
    before = len(trace(lane))
    report = run(lane, now=NOW + 60, result=result)
    assert not attempt.exists() and len(trace(lane)) == before
    assert all(path.read_bytes() == evidence for path, evidence in retained.items())
    if case in ("invalid-status", "unwritable-status"):
        assert report == {"result": result, "status_published": False}
    else:
        health = backup_replica_status(lane.state, now=NOW + 60)
        assert health["last_result"] == result
        assert health["last_verified_at"] == "2026-12-01T04:48:00+00:00"
    if case == "invalid-status":
        assert status.read_text() == "broken fixture status"


def test_abandoned_cleanup_waits_for_idle_replica_lock(lane):
    snapshot(lane)
    attempt = abandoned_stage(lane)
    marker = lane.state.parent / "travel-mode"
    marker.touch()
    lock_path = lane.state / "replica.lock"
    lock_path.touch(mode=0o600)
    with lock_path.open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(lane, result="replica_busy")
        assert (attempt / "snapshot.db").is_file()
    run(lane, result="paused")
    assert not attempt.exists() and trace(lane) == []


def test_abandoned_cleanup_preserves_foreign_artifacts_and_links(lane):
    snapshot(lane)
    run(lane)
    root = lane.state / "scratch"
    foreign = root / "foreign"
    foreign.write_text("foreign fixture")
    external = lane.home / "outside-scratch"
    external.mkdir()
    external_file = external / "snapshot.db"
    external_file.write_text("outside fixture")
    linked_dir = root / ("attempt-" + "2" * 32)
    linked_dir.symlink_to(external, target_is_directory=True)
    contaminated = root / ("attempt-" + "3" * 32)
    contaminated.mkdir(mode=0o700)
    (contaminated / "ciphertext.gpg").symlink_to(external_file)
    os.link(external_file, contaminated / "snapshot.db")
    attempt = abandoned_stage(lane)
    before = len(trace(lane))
    run(lane, now=NOW + 60, result="state_invalid")
    assert not attempt.exists() and len(trace(lane)) == before
    assert foreign.read_text() == "foreign fixture" and linked_dir.is_symlink()
    assert (contaminated / "ciphertext.gpg").is_symlink()
    assert (contaminated / "snapshot.db").samefile(external_file)
    assert external_file.read_text() == "outside fixture"


def test_known_failure_survives_status_write_failure_on_cli(lane):
    snapshot(lane)
    run(lane)
    foreign = lane.state / "scratch" / "foreign"
    foreign.mkdir()
    report = run(lane, now=NOW + 60, result="state_invalid", scenario="failed-status-write")
    assert report == {"result": "state_invalid", "status_published": False}
    status = backup_replica_status(lane.state, now=NOW + 60)
    assert status["last_result"] == "verified"
    assert status["last_verified_at"] == "2026-12-01T04:48:00+00:00"
    assert foreign.is_dir()


def test_invalid_existing_status_is_left_for_reconciliation(lane):
    snapshot(lane)
    status = lane.state / "status.json"
    status.mkdir(mode=0o700)
    assert run(lane, result="state_invalid") == {
        "result": "state_invalid", "status_published": False,
    }
    assert trace(lane) == [] and status.is_dir()


def test_retention_boundaries_and_foreign_objects(lane):
    snapshot(lane)
    run(lane)
    value = journal(lane)
    latest = next(iter(value["receipts"].values()))
    latest_bytes = (lane.remote / (latest["name"] + ".gpg")).read_bytes()
    for age in (30 * 86400 - 1, 30 * 86400, 30 * 86400 + 1):
        item = {**latest, "name": name_at(NOW - age), "snapshot_at": NOW - age,
                "stage": f"{age:032x}"}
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
    assert len(list(lane.remote.iterdir())) == 6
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
        "last_attempt_at": "2026-12-01T04:48:00+00:00",
        "last_verified_snapshot_at": "2026-12-01T04:47:00+00:00",
        "last_verified_at": "2026-12-01T04:48:00+00:00", "age_seconds": 60,
        "attempt_age_seconds": 0, "attempt_stale": False, "snapshot_stale": False,
    }
    assert backup_replica_status(lane.state, now=NOW + 31 * 3600)["status"] == "stale"
    local.unlink()
    run(lane, result="snapshot_missing")
    failed = backup_replica_status(lane.state, now=NOW)
    assert failed["status"] == "stale" and failed["age_seconds"] == 60
    assert failed["last_verified_at"] == health["last_verified_at"]
    (lane.state.parent / "travel-mode").touch()
    run(lane, result="paused")
    paused = backup_replica_status(lane.state, now=NOW + 31 * 3600)
    assert paused["status"] == paused["last_result"] == "paused"
    assert paused["attempt_stale"] and paused["snapshot_stale"]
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
    run(lane, result="stage_uncertain")
    internal = await health.health_check(request)
    assert internal["backup_replica"]["status"] == "failed"
    assert internal["status"] == "healthy"
    assert await health.ping() == {"ok": True}
    assert (await health.readiness(request)).body == b'{"ready":true}'
    path = lane.state / "status.json"
    path.unlink()
    path.mkdir(mode=0o700)
    fd_count = len(os.listdir("/proc/self/fd"))
    for _ in range(40):
        assert (await health.health_check(request))["backup_replica"]["status"] == "invalid"
    assert len(os.listdir("/proc/self/fd")) == fd_count
