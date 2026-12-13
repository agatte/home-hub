#!/usr/bin/env python3
"""Publish a completed local snapshot to the supplemental SFTP namespace."""

import argparse
import contextlib
import fcntl
import hashlib
import ipaddress
import json
import os
import re
import resource
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.backup_replica_status import (  # noqa: E402
    STATUS_LIMIT,
    decode_private_json,
    decode_status,
    read_private_bytes,
    replica_state_dir,
)

NAMESPACE = "/files/homehub-replica-v1"
SNAPSHOT = re.compile(r"home_hub_([0-9]{8}_[0-9]{6})\.db")
SHA256 = re.compile(r"[0-9a-f]{64}")
MAX_DB = 512 * 1024**2
MAX_CIPHER = MAX_DB + 2 * 1024**2
DISK_RESERVE = 128 * 1024**2
MAX_RECORD = 128 * 1024
MAX_RECEIPTS = 128
CHUNK = 1024**2
MAX_AGE = 12 * 60 * 60
RETENTION_AGE = 30 * 24 * 60 * 60
PLAN_LIMIT = 8
RUN_SECONDS = 8 * 60
OP_SECONDS = 90
SCRATCH_FILES = {"snapshot.db", "ciphertext.gpg", "downloaded.gpg", "gpg-list"}


class Failure(Exception):
    """Only fixed result codes reach stdout or the health file."""


def snapshot_datetime(name):
    match = SNAPSHOT.fullmatch(name)
    if not match:
        raise ValueError("invalid snapshot name")
    return datetime.strptime(match[1], "%Y%m%d_%H%M%S")


def fresh(snapshot_at, now):
    return (
        0 <= now - snapshot_at <= MAX_AGE
        and datetime.fromtimestamp(snapshot_at).date() == datetime.fromtimestamp(now).date()
    )


def regular(info):
    return stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and info.st_nlink == 1


def private_dir(path, *, create=False):
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("unsafe private directory")


@contextlib.contextmanager
def lock(path, *, shared=False):
    flags = os.O_RDONLY if shared else os.O_RDWR | os.O_CREAT
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if not regular(info) or info.st_mode & (0o022 if shared else 0o077):
            raise ValueError("unsafe lock")
        fcntl.flock(fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def atomic_json(path, value):
    temporary = path.with_suffix(".new")
    temporary.unlink(missing_ok=True)
    with temporary.open("xb") as stream:
        stream.write(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def clear_scratch(path):
    entries = set()
    with os.scandir(path) as directory:
        for entry in directory:
            if entry.name not in SCRATCH_FILES or not regular(entry.stat(follow_symlinks=False)):
                raise Failure("state_invalid")
            entries.add(entry.name)
    for name in entries:
        (path / name).unlink()


def stage_snapshot(source, staged, deadline):
    # The existing writer keeps this lock through any backend restoration.
    # Never create or replace its lock inode, including on a fresh host.
    try:
        directory = source.lstat()
        if (not stat.S_ISDIR(directory.st_mode) or directory.st_uid != os.getuid()
                or directory.st_mode & 0o022):
            raise ValueError("unsafe snapshot directory")
        with lock(source / ".backup.lock", shared=True):
            identity = copy_latest_snapshot(source, staged, min(deadline, time.monotonic() + 20))
    except BlockingIOError:
        raise Failure("source_busy") from None
    except FileNotFoundError:
        raise Failure("snapshot_missing") from None
    except ValueError:
        raise Failure("snapshot_invalid") from None
    check_header(staged)
    return identity


def copy_latest_snapshot(source, staged, deadline):
    candidate = None
    with os.scandir(source) as entries:
        for count, entry in enumerate(entries, 1):
            if count > 4096 or time.monotonic() >= deadline:
                raise Failure("timeout")
            if not SNAPSHOT.fullmatch(entry.name):
                continue
            recorded = snapshot_datetime(entry.name)
            if candidate is None or recorded > candidate[0]:
                candidate = (recorded, entry.name)
    if candidate is None:
        raise Failure("snapshot_missing")
    recorded, name = candidate
    snapshot_at = int(recorded.timestamp())
    now = time.time()
    # Reject nonexistent local wall times after a clock/DST jump.
    if datetime.fromtimestamp(snapshot_at) != recorded:
        raise Failure("snapshot_invalid")
    if not fresh(snapshot_at, int(now)):
        raise Failure("snapshot_stale")
    if not regular((source / name).lstat()):
        raise Failure("snapshot_invalid")
    fd = os.open(source / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as original:
        before = os.fstat(original.fileno())
        if (not regular(before) or not 0 < before.st_size <= MAX_DB
                or before.st_mtime < snapshot_at - 2 or before.st_mtime > now + 2
                or any(os.path.lexists(source / (name + suffix))
                       for suffix in ("-wal", "-shm", "-journal"))):
            raise Failure("snapshot_invalid")
        disk = os.statvfs(staged.parent)
        if disk.f_bavail * disk.f_frsize < 2 * before.st_size + DISK_RESERVE + 4 * CHUNK:
            raise Failure("local_io_failed")
        copied = 0
        with staged.open("xb") as target:
            while data := original.read(CHUNK):
                copied += len(data)
                if copied > before.st_size:
                    raise Failure("snapshot_invalid")
                if time.monotonic() >= deadline:
                    raise Failure("timeout")
                target.write(data)
        after = os.fstat(original.fileno())
        current = (source / name).lstat()
        fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
        if copied != before.st_size or any(
            getattr(before, field) != getattr(observed, field)
            for observed in (after, current) for field in fields
        ):
            raise Failure("snapshot_invalid")
        staged.chmod(0o400)
    return name, snapshot_at


def check_header(staged):
    # The file is now private/read-only and the shared writer lock is released.
    with staged.open("rb") as stream:
        header = stream.read(100)
        size = os.fstat(stream.fileno()).st_size
    if len(header) != 100 or header[:16] != b"SQLite format 3\x00":
        raise Failure("snapshot_invalid")
    page_size = int.from_bytes(header[16:18], "big")
    page_size = 65536 if page_size == 1 else page_size
    page_count = int.from_bytes(header[28:32], "big")
    if (page_size < 512 or page_size > 65536 or page_size & (page_size - 1)
            or header[18:20] != b"\x01\x01" or page_count * page_size != size):
        raise Failure("snapshot_invalid")


def quick_check(staged, deadline):
    deadline = min(deadline, time.monotonic() + 30)
    try:
        with contextlib.closing(sqlite3.connect(
            staged.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=0,
        )) as db:
            db.set_progress_handler(lambda: time.monotonic() >= deadline, 1000)
            if db.execute("PRAGMA quick_check(1)").fetchall() != [("ok",)]:
                raise Failure("snapshot_invalid")
    except sqlite3.Error:
        raise Failure("timeout" if time.monotonic() >= deadline else "snapshot_invalid") from None


def file_evidence(path, limit, deadline):
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while data := stream.read(CHUNK):
            size += len(data)
            if size > limit:
                raise ValueError("oversized artifact")
            if time.monotonic() >= deadline:
                raise Failure("timeout")
            digest.update(data)
    return (size, digest.hexdigest())


def valid_receipt(record, now):
    if not isinstance(record, dict) or set(record) != {
        "name", "snapshot_at", "plain_size", "plain_sha256", "cipher_size", "cipher_sha256",
        "verified_at",
    }:
        return False
    integers = ("plain_size", "cipher_size", "snapshot_at")
    if not all(type(record[k]) is int for k in integers):
        return False
    name = record["name"]
    if not isinstance(name, str) or not SNAPSHOT.fullmatch(name):
        return False
    epoch = record["snapshot_at"]
    verified = record["verified_at"]
    return (
        0 < epoch <= now
        and datetime.fromtimestamp(epoch) == snapshot_datetime(name)
        and (verified is None or type(verified) is int and epoch <= verified <= now)
        and 0 < record["plain_size"] <= MAX_DB
        and 0 < record["cipher_size"] <= MAX_CIPHER
        and all(isinstance(record[k], str) and SHA256.fullmatch(record[k])
                for k in ("plain_sha256", "cipher_sha256"))
    )


def load_journal(path, profile):
    try:
        value = decode_private_json(read_private_bytes(path, MAX_RECORD))
    except FileNotFoundError:
        return {"version": 1, "profile": profile, "receipts": {}, "pending": None}
    now = int(time.time())
    if (not isinstance(value, dict) or set(value) != {"version", "profile", "receipts", "pending"}
            or type(value["version"]) is not int or value["version"] != 1
            or value["profile"] != profile):
        raise ValueError("unknown receipt provenance")
    receipts = value["receipts"]
    if not isinstance(receipts, dict) or len(receipts) > MAX_RECEIPTS or any(
        not valid_receipt(record, now) or record["name"] != name or record["verified_at"] is None
        for name, record in receipts.items()
    ):
        raise ValueError("invalid receipt")
    pending = value["pending"]
    if pending is not None:
        if (not isinstance(pending, dict) or set(pending) != {"stage", "phase", "record"}
                or not isinstance(pending["stage"], str)
                or not re.fullmatch(r"[0-9a-f]{32}", pending["stage"])
                or pending["phase"] not in ("reserve", "allocated", "ready", "cleanup")
                or not valid_receipt(pending["record"], now)):
            raise ValueError("invalid publication intent")
        record = pending["record"]
        stored = receipts.get(record["name"])
        if record["verified_at"] is None:
            if stored is not None or len(receipts) >= MAX_RECEIPTS:
                raise ValueError("invalid receipt transition")
        elif pending["phase"] != "cleanup" or stored != record:
            raise ValueError("invalid receipt transition")
    return value


def lifecycle_home():
    lifecycle = Path.home() / ".local/state/home-hub"
    # A symlink or inaccessible marker is also reason to stand down.
    for name in ("travel-mode", "returning-home"):
        try:
            (lifecycle / name).lstat()
        except FileNotFoundError:
            continue
        raise Failure("paused")


def run_tool(args, directory, deadline, *, batch=None, output=None):
    lifecycle_home()
    ends_at = min(deadline, time.monotonic() + OP_SECONDS)
    if time.monotonic() >= ends_at:
        raise Failure("timeout")
    executable = shutil.which(args[0])
    if executable is None:
        raise Failure("configuration_invalid")
    environment = {"HOME": str(Path.home()), "PATH": "/usr/bin:/bin", "LC_ALL": "C"}
    with subprocess.Popen(
        [str(Path(executable).absolute()), *args[1:]],
        stdin=subprocess.PIPE if batch else subprocess.DEVNULL,
        stdout=output if output is not None else subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, env=environment, cwd=directory, start_new_session=True,
    ) as process:
        try:
            while True:
                lifecycle_home()
                remaining = ends_at - time.monotonic()
                if remaining <= 0:
                    raise Failure("timeout")
                try:
                    process.communicate(input=batch, timeout=min(remaining, 0.25))
                    return process.returncode == 0
                except subprocess.TimeoutExpired:
                    # communicate() has already buffered any supplied batch.
                    batch = None
        except BaseException:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            raise


def read_profile(config_dir):
    try:
        private_dir(config_dir)
        settings = decode_private_json(read_private_bytes(config_dir / "config.json", 4096))
        if not isinstance(settings, dict) or set(settings) != {
            "host", "bind_address", "user", "recipient_subkey",
        } or not all(isinstance(value, str) for value in settings.values()):
            raise ValueError("invalid config shape")
        ipaddress.IPv4Address(settings["host"])
        ipaddress.IPv4Address(settings["bind_address"])
        if (not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", settings["user"])
                or not re.fullmatch(r"[A-F0-9]{40}|[A-F0-9]{64}", settings["recipient_subkey"])):
            raise ValueError("invalid identity")
        pin = read_private_bytes(config_dir / "known_hosts", 4096)
        lines = pin.decode("ascii").splitlines()
        if len(lines) != 1 or len(lines[0].split()) != 3 or lines[0].split()[0] != settings["host"]:
            raise ValueError("invalid host pin")
        identity = (config_dir / "identity").lstat()
        if (not regular(identity) or identity.st_mode & 0o077
                or os.path.lexists(config_dir / "identity-cert.pub")
                or os.path.lexists(config_dir / "identity.pub")):
            raise ValueError("unsafe SFTP identity")
        keyring = config_dir / "gpg"
        private_dir(keyring)
        private = keyring / "private-keys-v1.d"
        if any(os.path.lexists(keyring / name) for name in ("secring.gpg", "common.conf")):
            raise ValueError("unexpected GPG keyring state")
        if os.path.lexists(private):
            private_dir(private)
            if next(private.iterdir(), None) is not None:
                raise ValueError("GPG keyring is not public-only")
        return settings, hashlib.sha256(json.dumps(settings, sort_keys=True).encode() + pin).hexdigest()
    except (OSError, ValueError, RecursionError):
        raise Failure("configuration_invalid") from None


class Replica:
    def __init__(self, config_dir, state_dir, scratch, deadline):
        self.scratch = scratch
        self.deadline = deadline
        self.receipt_path = state_dir / "receipts.json"
        self.settings, profile = read_profile(config_dir)
        self.config_dir = config_dir
        try:
            self.journal = load_journal(self.receipt_path, profile)
        except (OSError, ValueError, RecursionError, OverflowError):
            raise Failure("state_invalid") from None

    def sftp(self, *commands):
        options = {
            "AddressFamily": "inet",
            "BindAddress": self.settings["bind_address"],
            "BatchMode": "yes",
            "CertificateFile": "none",
            "ConnectTimeout": "10",
            "ConnectionAttempts": "1",
            "GlobalKnownHostsFile": "/dev/null",
            "IdentitiesOnly": "yes",
            "IdentityAgent": "none",
            "IdentityFile": str(self.config_dir / "identity"),
            "KbdInteractiveAuthentication": "no",
            "PasswordAuthentication": "no",
            "PreferredAuthentications": "publickey",
            "ServerAliveCountMax": "2",
            "ServerAliveInterval": "10",
            "StrictHostKeyChecking": "yes",
            "UpdateHostKeys": "no",
            "UserKnownHostsFile": str(self.config_dir / "known_hosts"),
        }
        flags = [argument for pair in options.items() for argument in ("-o", "=".join(pair))]
        return run_tool(
            ["sftp", "-q", "-F", "/dev/null", "-b", "-", *flags,
             f'{self.settings["user"]}@{self.settings["host"]}'],
            self.scratch, self.deadline, batch=("\n".join(commands) + "\n").encode(),
        )

    def gpg(self, *args, output=None):
        return run_tool(
            ["gpg", "--no-options", "--homedir", str(self.config_dir / "gpg"), "--batch",
             "--no-tty", "--no-autostart", "--no-auto-key-retrieve", "--no-encrypt-to",
             *args],
            self.scratch, self.deadline, output=output,
        )

    def encrypt(self):
        listing = self.scratch / "gpg-list"
        with listing.open("xb") as output:
            if not self.gpg("--with-colons", "--with-fingerprint", "--with-subkey-fingerprint",
                            "--list-keys", output=output):
                raise Failure("encryption_failed")
        try:
            lines = read_private_bytes(listing, 64 * 1024).decode("ascii").splitlines()
        except (OSError, ValueError):
            raise Failure("encryption_failed") from None
        finally:
            listing.unlink()
        recipient = self.settings["recipient_subkey"]
        if not encryption_subkey_matches(lines, recipient):
            raise Failure("encryption_failed")
        if not self.gpg("--trust-model", "always", "--force-mdc", "--compress-algo", "none",
                        "--recipient", recipient + "!", "--output", "ciphertext.gpg",
                        "--encrypt", "snapshot.db"):
            raise Failure("encryption_failed")
        cipher = file_evidence(self.scratch / "ciphertext.gpg", MAX_CIPHER, self.deadline)
        if cipher[0] == 0:
            raise Failure("encryption_failed")
        return cipher

    def save(self):
        atomic_json(self.receipt_path, self.journal)

    @property
    def receipts(self):
        return self.journal["receipts"]

    @property
    def latest(self):
        return max(self.receipts.values(), key=lambda receipt: receipt["snapshot_at"], default=None)

    def matches_download(self, path, record):
        downloaded = self.scratch / "downloaded.gpg"
        downloaded.unlink(missing_ok=True)
        try:
            if not self.sftp(f"get {path} downloaded.gpg"):
                return None
            try:
                return file_evidence(downloaded, MAX_CIPHER, self.deadline) == (
                    record["cipher_size"], record["cipher_sha256"],
                )
            except (OSError, ValueError):
                return False
        finally:
            downloaded.unlink(missing_ok=True)

    @staticmethod
    def remote_object(record):
        return f'{NAMESPACE}/{record["name"]}.gpg'

    def cleanup(self, stage):
        # Both operations are confined to the directory acquired by exclusive mkdir.
        # A failed command can mean its acknowledgement was lost. Keep the journal
        # and stop on ambiguous rmdir rather than starting another remote stage.
        if not self.sftp(f"-rm {stage}/payload.gpg", f"rmdir {stage}"):
            raise Failure("cleanup_uncertain")
        self.journal["pending"] = None
        self.save()

    def resume(self, *, upload=False):
        pending = self.journal["pending"]
        if pending is None:
            return
        record = pending["record"]
        stage = f'{NAMESPACE}/.stage-{pending["stage"]}'
        payload = f"{stage}/payload.gpg"
        if pending["phase"] == "reserve":
            if not upload:
                return
            if not self.sftp(f"mkdir {stage}"):
                # After a lost mkdir acknowledgement the remote name alone
                # cannot establish that we were the writer that created it.
                raise Failure("cleanup_uncertain")
            pending["phase"] = "allocated"
            self.save()
            if not self.sftp(f"put ciphertext.gpg {payload}"):
                raise Failure("transfer_failed")

        if pending["phase"] == "allocated":
            verified_stage = self.matches_download(payload, record)
            if verified_stage is not True:
                pending["phase"] = "cleanup"
                self.save()
                self.cleanup(stage)
                if upload:
                    raise Failure("transfer_failed")
                return
            pending["phase"] = "ready"
            self.save()

        if pending["phase"] == "ready":
            final = self.remote_object(record)
            found = None if upload else self.matches_download(final, record)
            if found is False:
                raise Failure("publication_uncertain")
            if found is None:
                if not fresh(record["snapshot_at"], int(time.time())):
                    raise Failure("publication_uncertain")
                if not upload and self.matches_download(payload, record) is not True:
                    raise Failure("publication_uncertain")
                # OpenSSH hardlink requests fail if the destination exists.
                # Never use the OpenSSH posix-rename extension: it can replace.
                self.sftp(f"ln {payload} {final}")
                if self.matches_download(final, record) is not True:
                    raise Failure("publication_uncertain")
            record["verified_at"] = int(time.time())
            self.receipts[record["name"]] = record
            pending["phase"] = "cleanup"
            self.save()
        self.cleanup(stage)

    def replicate(self, name, snapshot_at):
        self.resume()
        if not fresh(snapshot_at, int(time.time())):
            raise Failure("snapshot_stale")
        if self.latest is not None and snapshot_at < self.latest["snapshot_at"]:
            raise Failure("snapshot_stale")
        plain_size, plain_sha = file_evidence(self.scratch / "snapshot.db", MAX_DB, self.deadline)
        receipt = self.receipts.get(name)
        if receipt is not None:
            if (plain_size, plain_sha) != (receipt["plain_size"], receipt["plain_sha256"]):
                raise Failure("snapshot_invalid")
            (self.scratch / "snapshot.db").unlink()
            if self.matches_download(self.remote_object(receipt), receipt) is not True:
                raise Failure("publication_uncertain")
            receipt["verified_at"] = int(time.time())
            self.save()
            return receipt
        if len(self.receipts) >= MAX_RECEIPTS:
            raise Failure("state_invalid")
        cipher_size, cipher_sha = self.encrypt()
        (self.scratch / "snapshot.db").unlink()
        reserved = self.journal["pending"]
        self.journal["pending"] = {
            "stage": reserved["stage"] if reserved else uuid.uuid4().hex,
            "phase": "reserve", "record": {
                "name": name, "snapshot_at": snapshot_at, "plain_size": plain_size,
                "plain_sha256": plain_sha, "cipher_size": cipher_size, "cipher_sha256": cipher_sha,
                "verified_at": None,
            },
        }
        self.save()
        self.resume(upload=True)
        receipt = self.receipts[name]
        # The final must still resolve to verified bytes after staging is gone.
        if self.matches_download(self.remote_object(receipt), receipt) is not True:
            raise Failure("publication_uncertain")
        receipt["verified_at"] = int(time.time())
        self.save()
        return receipt

    def retention_plan(self, state_dir):
        latest = self.latest
        now = int(time.time())
        try:
            status = decode_status(read_private_bytes(state_dir / "status.json", STATUS_LIMIT), now)
        except (OSError, ValueError, RecursionError):
            raise Failure("state_invalid") from None
        if (self.journal["pending"] is not None or latest is None
                or status["result"] != "verified" or status["snapshot_at"] != latest["snapshot_at"]
                or status["verified_at"] != latest["verified_at"]
                or not fresh(latest["snapshot_at"], now)):
            raise Failure("state_invalid")
        older = sorted(
            (receipt for receipt in self.receipts.values()
             if receipt is not latest and now - receipt["snapshot_at"] > RETENTION_AGE),
            key=lambda receipt: receipt["snapshot_at"],
        )
        selected = older[:PLAN_LIMIT]
        for receipt in [latest, *selected]:
            if self.matches_download(self.remote_object(receipt), receipt) is not True:
                raise Failure("publication_uncertain")
        return {
            "mode": "dry_run", "retain_days": 30, "preserve": latest["name"] + ".gpg",
            "candidates": [item["name"] + ".gpg" for item in selected],
            "more_candidates": len(older) > PLAN_LIMIT,
        }


def encryption_subkey_matches(lines, fingerprint):
    rows = [line.split(":") for line in lines]
    primaries = [row for row in rows if row[0] == "pub"]
    if len(primaries) != 1:
        return False
    primary = primaries[0]
    if len(primary) < 12 or primary[1] in {"r", "e", "d", "i"} or "D" in primary[11]:
        return False
    return any(
        sub[0] == "sub" and len(sub) >= 12 and sub[1] not in {"r", "e", "d", "i"}
        and "e" in sub[11] and "D" not in sub[11]
        and len(fpr) >= 10 and fpr[0] == "fpr" and fpr[9] == fingerprint
        for sub, fpr in zip(rows, rows[1:])
    )


def write_status(directory, result, attempt, receipt):
    atomic_json(directory / "status.json", {
        "version": 1, "result": result, "attempt_at": attempt,
        "snapshot_at": receipt["snapshot_at"] if receipt else None,
        "verified_at": receipt["verified_at"] if receipt else None,
    })


def replicate(directory, scratch, config, deadline):
    attempt = int(time.time())
    try:
        previous = decode_status(read_private_bytes(directory / "status.json", STATUS_LIMIT), attempt)
    except (OSError, ValueError, RecursionError):
        previous = None
    replica = None
    write_status(directory, "running", attempt, previous)
    try:
        lifecycle_home()
        replica = Replica(config, directory, scratch, deadline)
        if previous and previous["snapshot_at"] is not None and replica.latest is None:
            raise Failure("state_invalid")
        source = Path.home() / "home-hub/data/backups"
        staged = scratch / "snapshot.db"
        name, snapshot_at = stage_snapshot(source, staged, deadline)
        quick_check(staged, deadline)
        receipt = replica.replicate(name, snapshot_at)
        if not fresh(snapshot_at, int(time.time())):
            raise Failure("snapshot_stale")
        write_status(directory, "verified", attempt, receipt)
    except (Failure, OSError, ValueError) as error:
        result = str(error) if isinstance(error, Failure) else "local_io_failed"
        latest = previous
        if replica is not None:
            try:
                durable = load_journal(replica.receipt_path, replica.journal["profile"])
                latest = max(durable["receipts"].values(),
                             key=lambda item: item["snapshot_at"], default=previous)
            except (OSError, ValueError, RecursionError, OverflowError):
                pass
        write_status(directory, result, attempt, latest)
        raise Failure(result) from None
    return {"result": "verified"}


def dispatch(retention):
    directory = replica_state_dir()
    private_dir(directory)
    deadline = time.monotonic() + RUN_SECONDS
    config = Path.home() / ".config/home-hub/backup-replica"
    try:
        with lock(directory / "replica.lock"):
            scratch = directory / "scratch"
            private_dir(scratch, create=True)
            clear_scratch(scratch)
            try:
                if retention:
                    lifecycle_home()
                    return Replica(config, directory, scratch, deadline).retention_plan(directory)
                return replicate(directory, scratch, config, deadline)
            finally:
                clear_scratch(scratch)
    except BlockingIOError:
        raise Failure("replica_busy") from None


def interrupted(_signal, _frame):
    raise Failure("interrupted")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retention-plan", action="store_true", help="read-only 30-day plan")
    args = parser.parse_args()
    os.umask(0o077)
    soft_limit, hard_limit = resource.getrlimit(resource.RLIMIT_FSIZE)
    if soft_limit == resource.RLIM_INFINITY or soft_limit > MAX_CIPHER:
        resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_CIPHER, hard_limit))
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        print(json.dumps(dispatch(args.retention_plan), sort_keys=True))
    except (Failure, OSError, ValueError) as error:
        result = str(error) if isinstance(error, Failure) else "local_io_failed"
        print(json.dumps({"result": result}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
