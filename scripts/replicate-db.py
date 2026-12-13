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
import select
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, time as wall_time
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
DISK_RESERVE = 128 * 1024**2
MAX_RECORD = 128 * 1024
MAX_RECEIPTS = 128
CHUNK = 1024**2
MAX_AGE = 12 * 60 * 60
SNAPSHOT_WINDOW = (wall_time(4, 30), wall_time(4, 50))
RETENTION_AGE = 30 * 24 * 60 * 60
PLAN_LIMIT = 8
RUN_SECONDS = 8 * 60
OP_SECONDS = 90
SCRATCH_FILES = {"snapshot.db", "ciphertext.gpg", "downloaded.gpg", "gpg-list"}


class Failure(Exception):
    """Only fixed result codes reach stdout or the health file."""


class UnpublishedFailure(Failure):
    """The CLI must report a failure the status file could not record."""


def snapshot_datetime(name):
    match = SNAPSHOT.fullmatch(name)
    if not match:
        raise ValueError("invalid snapshot name")
    return datetime.strptime(match[1], "%Y%m%d_%H%M%S")


def fresh(snapshot_at, now):
    recorded = datetime.fromtimestamp(snapshot_at)
    return (
        0 <= now - snapshot_at <= MAX_AGE
        and in_window(recorded)
        and recorded.date() == datetime.fromtimestamp(now).date()
    )


def in_window(recorded):
    return SNAPSHOT_WINDOW[0] <= recorded.time() < SNAPSHOT_WINDOW[1]


def same_inode(left, right):
    return (left.st_dev, left.st_ino) == (right.st_dev, right.st_ino)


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
    try:
        initial = path.lstat()
    except FileNotFoundError:
        if shared:
            raise
        initial = None
    flags = os.O_RDONLY if shared else os.O_RDWR | os.O_CREAT
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if (not regular(info) or info.st_mode & (0o022 if shared else 0o077)
                or initial is not None and not same_inode(initial, info)):
            raise ValueError("unsafe lock")
        fcntl.flock(fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        if not same_inode(path.lstat(), info):
            raise ValueError("replaced lock")
        yield
        if not same_inode(path.lstat(), info):
            raise ValueError("replaced lock")
    finally:
        os.close(fd)


def atomic_json(path, value):
    temporary = path.with_suffix(".new")
    try:
        existing = temporary.lstat()
    except FileNotFoundError:
        pass
    else:
        if not regular(existing) or existing.st_mode & 0o077:
            raise ValueError("unsafe temporary record")
        temporary.unlink()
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
    path.rmdir()


def discard_abandoned_attempts(root):
    try:
        private_dir(root)
    except FileNotFoundError:
        return
    uncertain = False
    with os.scandir(root) as entries:
        for number, entry in enumerate(entries):
            if number >= 8:
                raise Failure("state_invalid")
            if not re.fullmatch(r"attempt-[0-9a-f]{32}", entry.name):
                uncertain = True
                continue
            directory = Path(entry.path)
            try:
                private_dir(directory)
                clear_scratch(directory)
            except (Failure, ValueError):
                uncertain = True
    if uncertain:
        raise Failure("state_invalid")


@contextlib.contextmanager
def attempt_scratch(path):
    private_dir(path.parent, create=True)
    path.mkdir(mode=0o700)
    try:
        yield
    finally:
        clear_scratch(path)


def stage_snapshot(source, staged, deadline):
    # The existing writer keeps this lock through any backend restoration.
    # Never create or replace its lock inode, including on a fresh host.
    try:
        directory = source.lstat()
        if (not stat.S_ISDIR(directory.st_mode) or directory.st_uid != os.getuid()
                or directory.st_mode & 0o022):
            raise ValueError("unsafe snapshot directory")
        with lock(source / ".backup.lock", shared=True):
            if not same_inode(directory, source.lstat()):
                raise ValueError("replaced backup directory")
            identity = copy_latest_snapshot(source, staged, min(deadline, time.monotonic() + 20))
            if not same_inode(directory, source.lstat()):
                raise ValueError("replaced backup directory")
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
            if in_window(recorded) and (candidate is None or recorded > candidate[0]):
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
    initial = (source / name).lstat()
    if not regular(initial):
        raise Failure("snapshot_invalid")
    sidecars = [source / (name + suffix) for suffix in (
        "-wal", "-shm", "-journal", ".partial", ".partial-journal",
    )]
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
    fd = os.open(source / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as original:
        before = os.fstat(original.fileno())
        if (not regular(before) or not 0 < before.st_size <= MAX_DB
                or before.st_mtime < snapshot_at - 2 or before.st_mtime > now + 2
                or any(getattr(initial, field) != getattr(before, field) for field in fields)
                or any(os.path.lexists(path) for path in sidecars)):
            raise Failure("snapshot_invalid")
        require_space(staged.parent, 2 * before.st_size + 4 * CHUNK)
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
        if time.monotonic() >= deadline:
            raise Failure("timeout")
        if (copied != before.st_size or any(os.path.lexists(path) for path in sidecars) or any(
                    getattr(before, field) != getattr(observed, field)
                    for observed in (after, current) for field in fields
                )):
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
        "verified_at", "stage",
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
        and in_window(datetime.fromtimestamp(epoch))
        and (verified is None or type(verified) is int and epoch <= verified <= now)
        and isinstance(record["stage"], str) and re.fullmatch(r"[0-9a-f]{32}", record["stage"])
        and 0 < record["plain_size"] <= MAX_DB
        and 0 < record["cipher_size"] <= record["plain_size"] + 2 * CHUNK
        and all(isinstance(record[k], str) and SHA256.fullmatch(record[k])
                for k in ("plain_sha256", "cipher_sha256"))
    )


def load_journal(path, profile):
    try:
        value = decode_private_json(read_private_bytes(path, MAX_RECORD))
    except FileNotFoundError:
        return {"version": 2, "profile": profile, "receipts": {}, "pending": None}
    now = int(time.time())
    if (not isinstance(value, dict) or set(value) != {"version", "profile", "receipts", "pending"}
            or type(value["version"]) is not int or value["version"] != 2
            or value["profile"] != profile):
        raise ValueError("unknown receipt provenance")
    receipts = value["receipts"]
    if not isinstance(receipts, dict) or len(receipts) > MAX_RECEIPTS or any(
        not valid_receipt(record, now) or record["name"] != name or record["verified_at"] is None
        for name, record in receipts.items()
    ):
        raise ValueError("invalid receipt")
    stages = {record["stage"] for record in receipts.values()}
    if len(stages) != len(receipts):
        raise ValueError("duplicate stage receipt")
    pending = value["pending"]
    if pending is not None:
        if (not isinstance(pending, dict) or set(pending) != {"phase", "record"}
                or pending["phase"] not in ("reserve", "allocated", "ready")
                or not valid_receipt(pending["record"], now)):
            raise ValueError("invalid publication intent")
        record = pending["record"]
        if (record["verified_at"] is not None or record["name"] in receipts
                or record["stage"] in stages or len(receipts) >= MAX_RECEIPTS):
            raise ValueError("invalid receipt transition")
    return value


def lifecycle_home():
    lifecycle = Path.home() / ".local/state/home-hub"
    # A Travel-to-Returning rename could otherwise fall between two lstat calls.
    # This observes a stable directory interval. It does not fence hostctl.
    try:
        before = lifecycle.lstat()
        if (not stat.S_ISDIR(before.st_mode) or before.st_uid != os.getuid()
                or before.st_mode & 0o022):
            raise Failure("paused")
        for name in ("travel-mode", "returning-home"):
            try:
                (lifecycle / name).lstat()
            except FileNotFoundError:
                continue
            raise Failure("paused")
        after = lifecycle.lstat()
        if (not same_inode(before, after) or before.st_mtime_ns != after.st_mtime_ns
                or before.st_ctime_ns != after.st_ctime_ns):
            raise Failure("paused")
    except OSError:
        raise Failure("paused") from None


def check_active(deadline):
    lifecycle_home()
    if time.monotonic() >= deadline:
        raise Failure("timeout")


def require_space(directory, needed):
    disk = os.statvfs(directory)
    if disk.f_bavail * disk.f_frsize < needed + DISK_RESERVE:
        raise Failure("local_io_failed")


def limit_output(size):
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    ceiling = min(limit for limit in (soft, hard, size) if limit != resource.RLIM_INFINITY)
    resource.setrlimit(resource.RLIMIT_FSIZE, (ceiling, ceiling))


def supervise_tool(args, directory, deadline, file_limit, input_file, output, cancellation):
    environment = {"HOME": str(Path.home()), "PATH": "/usr/bin:/bin", "LC_ALL": "C"}
    check_active(deadline)
    if select.select([cancellation], [], [], 0)[0]:
        raise Failure("interrupted")
    process = subprocess.Popen(
        args, stdin=input_file if input_file is not None else subprocess.DEVNULL,
        stdout=output if output is not None else subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, env=environment, cwd=directory, start_new_session=True,
        preexec_fn=lambda: limit_output(file_limit),
    )
    try:
        while True:
            check_active(deadline)
            if os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT):
                break
            delay = max(0, min(0.1, deadline - time.monotonic()))
            if select.select([cancellation], [], [], delay)[0]:
                raise Failure("interrupted")
    finally:
        # Keep the unreaped group leader's PID reserved through the group kill.
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()
    return process.returncode == 0


GUARD_FAILURES = ("timeout", "paused", "interrupted", "local_io_failed")


def run_tool(args, directory, deadline, *, file_limit, batch=None, output=None):
    ends_at = min(deadline, time.monotonic() + OP_SECONDS)
    check_active(ends_at)
    require_space(directory, file_limit + 4096)
    executable = shutil.which(args[0])
    if executable is None:
        raise Failure("configuration_invalid")
    command = [str(Path(executable).absolute()), *args[1:]]
    with tempfile.TemporaryFile(dir=directory) as input_file:
        if batch is not None:
            input_file.write(batch)
            input_file.seek(0)
        cancellation, owner = os.pipe()
        try:
            guardian = os.fork()
        except BaseException:
            os.close(cancellation)
            os.close(owner)
            raise
        if guardian == 0:
            # Retain the inherited exclusive replica lock while the child group
            # can write. The CLI's death closes the sole cancellation writer.
            os.close(owner)
            outcome = 2 + GUARD_FAILURES.index("local_io_failed")
            try:
                os.setsid()
                outcome = int(not supervise_tool(
                    command, directory, ends_at, file_limit,
                    input_file if batch is not None else None, output, cancellation,
                ))
            except Failure as exc:
                if str(exc) in GUARD_FAILURES:
                    outcome = 2 + GUARD_FAILURES.index(str(exc))
            finally:
                os._exit(outcome)
        os.close(cancellation)
        try:
            _, status = os.waitpid(guardian, 0)
        except BaseException:
            os.close(owner)
            os.waitpid(guardian, 0)
            raise
        else:
            os.close(owner)
    check_active(ends_at)
    outcome = os.waitstatus_to_exitcode(status)
    if outcome in (0, 1):
        return outcome == 0
    if 2 <= outcome < 2 + len(GUARD_FAILURES):
        raise Failure(GUARD_FAILURES[outcome - 2])
    raise Failure("local_io_failed")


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

    def sftp(self, command, *, file_limit=4096):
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
            self.scratch, self.deadline, file_limit=file_limit, batch=(command + "\n").encode(),
        )

    def gpg(self, *args, file_limit, output=None):
        return run_tool(
            ["gpg", "--no-options", "--homedir", str(self.config_dir / "gpg"), "--batch",
             "--no-tty", "--no-autostart", "--no-auto-key-retrieve", "--no-encrypt-to",
             "--no-default-recipient",
             *args],
            self.scratch, self.deadline, file_limit=file_limit, output=output,
        )

    def encrypt(self):
        listing = self.scratch / "gpg-list"
        with listing.open("xb") as output:
            if not self.gpg("--with-colons", "--with-fingerprint", "--with-subkey-fingerprint",
                            "--list-options", "show-unusable-uids,show-unusable-subkeys",
                            "--list-keys", file_limit=64 * 1024, output=output):
                raise Failure("encryption_failed")
        try:
            lines = read_private_bytes(listing, 64 * 1024).decode("utf-8").splitlines()
        except (OSError, ValueError):
            raise Failure("encryption_failed") from None
        finally:
            listing.unlink()
        recipient = self.settings["recipient_subkey"]
        if not encryption_subkey_matches(lines, recipient):
            raise Failure("encryption_failed")
        limit = (self.scratch / "snapshot.db").stat().st_size + 2 * CHUNK
        if not self.gpg("--trust-model", "always", "--force-mdc", "--compress-algo", "none",
                        "--recipient", recipient + "!", "--output", "ciphertext.gpg",
                        "--encrypt", "snapshot.db", file_limit=limit):
            raise Failure("encryption_failed")
        cipher = file_evidence(self.scratch / "ciphertext.gpg", limit, self.deadline)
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

    def status_receipt(self, record):
        # Re-verifying the same immutable object can advance its verification time.
        identity = {key: value for key, value in record.items() if key != "verified_at"}
        identity["profile"] = self.journal["profile"]
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        return {"receipt_digest": digest, "snapshot_at": record["snapshot_at"],
                "verified_at": record["verified_at"]}

    def check_verification_floor(self, status):
        if not status or status["verified_at"] is None:
            return
        known = next((record for record in self.receipts.values()
                      if record["snapshot_at"] == status["snapshot_at"]), None)
        if (known is None or known["verified_at"] < status["verified_at"]
                or self.status_receipt(known)["receipt_digest"] != status.get("receipt_digest")
                or self.latest["verified_at"] < status["verified_at"]):
            raise Failure("state_invalid")

    def verification_time(self, record):
        check_active(self.deadline)
        now = int(time.time())
        latest = self.latest
        if now < record["snapshot_at"] or (latest is not None and now < latest["verified_at"]):
            raise Failure("state_invalid")
        return now

    def matches_download(self, path, record):
        downloaded = self.scratch / "downloaded.gpg"
        size = record["cipher_size"]
        try:
            if not self.sftp(f"get {path} downloaded.gpg", file_limit=size):
                return None
            try:
                return file_evidence(downloaded, size, self.deadline) == (size, record["cipher_sha256"])
            except (OSError, ValueError):
                return False
        finally:
            downloaded.unlink(missing_ok=True)

    @staticmethod
    def remote_object(record):
        return f'{NAMESPACE}/{record["name"]}.gpg'

    def resume(self, *, upload=False):
        pending = self.journal["pending"]
        if pending is None:
            return
        record = pending["record"]
        stage = f'{NAMESPACE}/.stage-{record["stage"]}'
        payload = f"{stage}/payload.gpg"
        if pending["phase"] == "reserve":
            if not upload:
                return
            if not self.sftp(f"mkdir {stage}"):
                # After a lost mkdir acknowledgement the remote name alone
                # cannot establish that we were the writer that created it.
                raise Failure("stage_uncertain")
            pending["phase"] = "allocated"
            self.save()
            if not self.sftp(f"put ciphertext.gpg {payload}", file_limit=record["cipher_size"]):
                raise Failure("transfer_failed")

        if pending["phase"] == "allocated":
            if self.matches_download(payload, record) is not True:
                raise Failure("stage_uncertain")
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
            record["verified_at"] = self.verification_time(record)
            self.receipts[record["name"]] = record
            # The receipt accounts for the retained staging link. No SFTP
            # operation in this job can unlink, remove or rename an object.
            self.journal["pending"] = None
            self.save()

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
            receipt["verified_at"] = self.verification_time(receipt)
            self.save()
            return receipt
        if len(self.receipts) >= MAX_RECEIPTS:
            raise Failure("state_invalid")
        cipher_size, cipher_sha = self.encrypt()
        (self.scratch / "snapshot.db").unlink()
        reserved = self.journal["pending"]
        self.journal["pending"] = {
            "phase": "reserve", "record": {
                "stage": reserved["record"]["stage"] if reserved else uuid.uuid4().hex,
                "name": name, "snapshot_at": snapshot_at, "plain_size": plain_size,
                "plain_sha256": plain_sha, "cipher_size": cipher_size, "cipher_sha256": cipher_sha,
                "verified_at": None,
            },
        }
        self.save()
        self.resume(upload=True)
        return self.receipts[name]

    def retention_plan(self, state_dir):
        latest = self.latest
        now = int(time.time())
        try:
            status = decode_status(read_private_bytes(state_dir / "status.json", STATUS_LIMIT), now)
        except (OSError, ValueError, RecursionError):
            raise Failure("state_invalid") from None
        self.check_verification_floor(status)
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
        check_active(self.deadline)
        return {
            "mode": "dry_run", "retain_days": 30, "preserve": latest["name"] + ".gpg",
            "candidates": [item["name"] + ".gpg" for item in selected],
            "more_candidates": len(older) > PLAN_LIMIT,
        }


def encryption_subkey_matches(lines, fingerprint):
    rows = [line.split(":") for line in lines]
    if rows and rows[0][0] == "tru":
        rows = rows[1:]
    if (len(rows) < 5 or [r[0] for r in rows[:2]] != ["pub", "fpr"]
            or [r[0] for r in rows[-2:]] != ["sub", "fpr"]
            or any(row[0] != "uid" or len(row) < 10 for row in rows[2:-2])):
        return False
    primary, primary_fpr, sub, sub_fpr = rows[0], rows[1], rows[-2], rows[-1]
    valid = {"-", "q", "n", "m", "f", "u", "w", "s", "o"}
    if (any(len(row) < 12 or row[1] not in valid for row in (primary, sub))
            or any(len(row) < 10 or not re.fullmatch(r"[A-F0-9]{40}|[A-F0-9]{64}", row[9])
                   for row in (primary_fpr, sub_fpr))):
        return False
    # Lowercase is this key's capability. Uppercase on pub is aggregate.
    # Exactly one subkey rules out extra ordinary and restricted (ADS) decryption keys.
    return (set(primary[11]) <= set("scaSCAE") and {"c", "E"} <= set(primary[11])
            and sub[11] == "e" and sub_fpr[9] == fingerprint and primary_fpr[9] != fingerprint
    )


def write_status(directory, result, attempt, receipt):
    evidence = {key: receipt.get(key) if receipt else None
                for key in ("snapshot_at", "verified_at", "receipt_digest")}
    version = 2
    if evidence["snapshot_at"] is not None and evidence["receipt_digest"] is None:
        # Preserve legacy evidence on failure. The old record cannot bind a receipt.
        version = 1
        del evidence["receipt_digest"]
    try:
        atomic_json(directory / "status.json", {
            "version": version, "result": result, "attempt_at": attempt, **evidence,
        })
    except (OSError, ValueError):
        failure = "status_write_failed" if result in ("running", "verified") else result
        raise UnpublishedFailure(failure) from None


def replicate(directory, scratch, config, deadline):
    attempt = int(time.time())
    cleanup_failure = None
    try:
        # The idle lock includes the guardian. Clean owned plaintext even if
        # Travel or damaged status, profile, or receipts block a new attempt.
        discard_abandoned_attempts(scratch.parent)
    except (Failure, OSError, ValueError) as error:
        cleanup_failure = str(error) if isinstance(error, Failure) else "local_io_failed"
    try:
        previous = decode_status(read_private_bytes(directory / "status.json", STATUS_LIMIT), attempt)
    except FileNotFoundError:
        previous = None
    except (OSError, ValueError, RecursionError):
        # Repairing an invalid file here could erase the last-verification floor.
        raise UnpublishedFailure(cleanup_failure or "state_invalid") from None
    if cleanup_failure:
        write_status(directory, cleanup_failure, attempt, previous)
        raise Failure(cleanup_failure)
    durable = previous
    trusted = False
    write_status(directory, "running", attempt, previous)
    try:
        lifecycle_home()
        replica = Replica(config, directory, scratch, deadline)
        replica.check_verification_floor(previous)
        trusted = True
        if replica.latest is not None:
            durable = replica.status_receipt(replica.latest)
        with attempt_scratch(scratch):
            source = Path.home() / "home-hub/data/backups"
            staged = scratch / "snapshot.db"
            name, snapshot_at = stage_snapshot(source, staged, deadline)
            quick_check(staged, deadline)
            check_active(deadline)
            receipt = replica.replicate(name, snapshot_at)
            if not fresh(snapshot_at, int(time.time())):
                raise Failure("snapshot_stale")
        check_active(deadline)
        if receipt["verified_at"] < attempt:
            raise Failure("state_invalid")
        write_status(directory, "verified", attempt, replica.status_receipt(receipt))
    except UnpublishedFailure:
        raise
    except (Failure, OSError, ValueError) as error:
        result = str(error) if isinstance(error, Failure) else "local_io_failed"
        if trusted:
            try:
                # A receipt can have been committed just before the attempt failed.
                replica.journal = load_journal(replica.receipt_path, replica.journal["profile"])
                replica.check_verification_floor(durable)
                if replica.latest is not None:
                    durable = replica.status_receipt(replica.latest)
            except (Failure, OSError, ValueError, RecursionError, OverflowError):
                pass
        write_status(directory, result, attempt, durable)
        raise Failure(result) from None
    return {"result": "verified"}


def dispatch(retention):
    directory = replica_state_dir()
    private_dir(directory)
    deadline = time.monotonic() + RUN_SECONDS
    config = Path.home() / ".config/home-hub/backup-replica"
    try:
        with lock(directory / "replica.lock"):
            scratch = directory / "scratch" / ("attempt-" + uuid.uuid4().hex)
            if retention:
                discard_abandoned_attempts(scratch.parent)
                with attempt_scratch(scratch):
                    lifecycle_home()
                    return Replica(config, directory, scratch, deadline).retention_plan(directory)
            return replicate(directory, scratch, config, deadline)
    except BlockingIOError:
        raise Failure("replica_busy") from None


def interrupted(_signal, _frame):
    raise Failure("interrupted")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retention-plan", action="store_true", help="read-only 30-day plan")
    args = parser.parse_args()
    os.umask(0o077)
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        print(json.dumps(dispatch(args.retention_plan), sort_keys=True))
    except (Failure, OSError, ValueError) as error:
        result = str(error) if isinstance(error, Failure) else "local_io_failed"
        report = {"result": result}
        if isinstance(error, UnpublishedFailure):
            report["status_published"] = False
        print(json.dumps(report))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
