"""Disposable recovery regressions. No SSH connections or encryption keys."""

import base64
from collections import deque
from contextlib import ExitStack, closing
import hashlib
import importlib.util
from io import StringIO
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

SPEC = importlib.util.spec_from_file_location(
    "restore_wd_windows", Path(__file__).resolve().parents[1] / "scripts/restore-wd-windows.py",
)
restore = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(restore)

SNAPSHOT = "home_hub_20261212_043000.db"
PROFILE = "a" * 64
CIPHER = bytes(range(208))
OVERSIZE = CIPHER + b"z" * (8370 - len(CIPHER))
PIN = b"synthetic host pin bytes"
IDENTITY = b"inert identity bytes"
INERT_UNLOCK = "synthetic-SSH-unlock-fixture"
GPG_STUB = """
from pathlib import Path
import sys
if sys.stdin.buffer.read() != bytes(range(208)):
    sys.exit(21)
sys.stderr.write('private child diagnostic')
if sys.argv[2] == 'sleep':
    import time
    time.sleep(30)
data = Path(sys.argv[1]).read_bytes()
sys.stdout.buffer.write(data)
sys.stdout.buffer.flush()
sys.exit(23 if sys.argv[2] == 'error' else 0)
"""


def sha(value):
    return hashlib.sha256(value).hexdigest()


class TestPaths:
    """Linux tests inject only the native path/ACL and rename boundary."""

    @staticmethod
    def guard(_stack, value, *, directory=False, private=False):
        path = Path(value)
        if not path.is_absolute() or ".." in path.parts:
            raise restore.RecoveryError("Unsafe test path")
        if any(p.is_symlink() for p in (*path.parents, path)):
            raise restore.RecoveryError("Unsafe test path")
        if directory != path.is_dir() or (not directory and not path.is_file()):
            raise restore.RecoveryError("Unsafe test file type")
        if private and path.stat().st_mode & 0o077:
            raise restore.RecoveryError("Non-private test directory")
        return path

    @staticmethod
    def publish(source, destination):
        os.link(source, destination)
        source.unlink()


class FakeKey:
    def __init__(self, algorithm, blob):
        self.algorithm, self.public_data = algorithm, blob

    def get_algorithm(self):
        return self.algorithm


class FakeSSH:
    """Exercise the real SSH adapter with only the library endpoint replaced."""

    SSHClient = object

    class KeyImportError(Exception):
        pass

    class KeyEncryptionError(Exception):
        pass

    def __init__(self, payload):
        self.payload = payload
        self.requests = []
        self.peer = FakeKey("ecdsa-sha2-nistp256", PIN)
        self.identity = FakeKey("ecdsa-sha2-nistp256", b"inert")
        self.unlock_value = None
        self.version = 3
        self.options = None
        self.force_response = False
        self.hang = False
        self.hang_close = False
        self.opened = False
        self.file_closed = False
        self.sftp_closed = False
        self.disconnected = False
        self.aborted = False

    def import_public_key(self, value):
        assert value == b"ecdsa-sha2-nistp256 " + base64.b64encode(PIN)
        return FakeKey("ecdsa-sha2-nistp256", PIN)

    def import_private_key(self, value, *, passphrase=None):
        assert value == IDENTITY
        if self.unlock_value is not None and passphrase is None:
            raise self.KeyImportError("synthetic protected key")
        if passphrase != self.unlock_value:
            raise self.KeyEncryptionError("synthetic private diagnostic")
        return self.identity

    async def connect(self, host, **options):
        self.options = options
        assert host == "192.0.2.10"
        assert options["known_hosts"][0][0].public_data == PIN
        assert options["known_hosts"][1:] == ([], [])
        assert options["client_keys"] is None
        assert options["agent_path"] is None and options["agent_identities"] is None
        assert not options["client_certs"] and options["pkcs11_provider"] is None
        assert options["config"] is None and options["tunnel"] is None
        assert options["proxy_command"] is None
        assert options["password"] is None and not options["password_auth"]
        assert options["public_key_auth"] and options["disable_trivial_auth"]
        assert not options["kbdint_auth"] and not options["host_based_auth"]
        assert not options["gss_auth"] and not options["gss_kex"]
        assert options["server_host_key_algs"] == ["ecdsa-sha2-nistp256"]
        assert "ssh-rsa" not in options["signature_algs"]
        assert "diffie-hellman-group14-sha1" not in options["kex_algs"]
        assert "3des-cbc" not in options["encryption_algs"]
        assert "hmac-sha1" not in options["mac_algs"]
        assert options["compression_algs"] == ["none"]
        client = options["client_factory"]()
        assert client.public_key_auth_requested() == [self.identity]
        assert client.public_key_auth_requested() is None
        return self

    def get_server_host_key(self):
        return self.peer

    async def start_sftp_client(self, **options):
        assert options == dict(env={}, send_env=[], sftp_version=3)
        return self

    async def open(self, path, mode, *, block_size):
        assert path == f"{restore.NAMESPACE}/{SNAPSHOT}.gpg"
        assert mode == "rb" and block_size is None
        self.opened = True
        return RemoteFile(self)

    def exit(self):
        self.sftp_closed = True

    def close(self):
        self.disconnected = True

    def abort(self):
        self.aborted = True

    async def wait_closed(self):
        pass


class RemoteFile:
    def __init__(self, client):
        self.client = client
        self.offset = 0

    async def read(self, count):
        self.client.requests.append(count)
        if self.client.hang:
            await restore.asyncio.sleep(30)
        end = None if self.client.force_response else self.offset + count
        data = self.client.payload[self.offset:end]
        self.offset += len(data)
        return data

    async def close(self):
        if self.client.hang_close:
            await restore.asyncio.sleep(30)
        self.client.file_closed = True


@unittest.skipIf(os.name == "nt", "use the native-path fixture class on Windows")
class RestoreTests(unittest.TestCase):
    def fixture_temp_parent(self):
        return None

    def setUp(self):
        private = self.enterContext(TemporaryDirectory(dir=self.fixture_temp_parent()))
        self.base = Path(private).resolve()
        self.root = self.base / "restore"
        self.root.mkdir(mode=0o700)
        self.foreign = self.root / "unrelated"
        self.foreign.write_bytes(b"keep this file")
        self.gpg_home = self.base / "gpg-home"
        self.gpg_home.mkdir()
        self.gpg = self.base / "gpg.exe"
        self.gpg.touch()
        self.pin = self.base / "pin"
        self.pin.write_bytes(b"192.0.2.10 ecdsa-sha2-nistp256 " + base64.b64encode(PIN) + b"\n")
        self.identity = self.base / "identity"
        self.identity.write_bytes(IDENTITY)
        self.ledger = self.base / "receipts.json"
        self.plain = self.base / "fixture.db"
        with closing(sqlite3.connect(self.plain)) as db:
            db.execute("CREATE TABLE fixture(value TEXT)")
            db.execute("INSERT INTO fixture VALUES ('disposable')")
            db.commit()
        self.cleartext = self.plain.read_bytes()
        self.db_output = self.base / "gpg-out"
        self.db_output.write_bytes(self.cleartext)
        self.gpg_mode = "normal"
        self.process = None
        self.client = FakeSSH(CIPHER)
        self.writes = []
        self.stdout = self.base / "stdout"
        self.stderr = self.base / "stderr"

    def contents(self):
        return {
            "version": 2, "profile": PROFILE, "pending": None,
            "receipts": {SNAPSHOT: {
                "name": SNAPSHOT, "snapshot_at": 1797049800, "verified_at": 1797051600,
                "stage": "b" * 32, "cipher_size": len(CIPHER), "cipher_sha256": sha(CIPHER),
                "plain_size": len(self.cleartext), "plain_sha256": sha(self.cleartext),
            }},
        }

    @staticmethod
    def encode(ledger):
        return json.dumps(ledger, sort_keys=True, separators=(",", ":")).encode()

    def run_restore(self, raw=None, *, expected_hash=None, seconds=10, paths=None, artifact=None,
                    preflight=True, profile=PROFILE, offset="+00:00:00", before_gpg=None,
                    unlock=False, prompt=None):
        self.ledger.write_bytes(self.encode(self.contents()) if raw is None else raw)
        args = [
            "--ledger", str(self.ledger), "--ledger-sha256",
            expected_hash or sha(self.ledger.read_bytes()), "--artifact", artifact or SNAPSHOT + ".gpg",
            "--writer-profile", profile, f"--source-utc-offset={offset}",
            "--restore-root", str(self.root), "--host", "192.0.2.10",
            "--bind-address", "192.0.2.20", "--user", "fixture", "--host-pin", str(self.pin),
            "--identity", str(self.identity), "--gpg", str(self.gpg), "--gpg-home", str(self.gpg_home),
        ]
        if preflight:
            args.append("--owner-preflight-complete")
        if unlock:
            args.append("--prompt-for-ssh-passphrase")

        def popen(command, **options):
            assert command[0] == str(self.gpg)
            assert command[1:4] == ["--no-options", "--homedir", str(self.gpg_home)]
            assert command[-4:] == ["--output", "-", "--decrypt", "-"]
            assert "--pinentry-mode" in command and "--no-autostart" in command
            assert options["stderr"] == subprocess.DEVNULL and options["bufsize"] == 0
            if before_gpg is not None:
                before_gpg()
            self.process = subprocess.Popen(
                [sys.executable, "-I", "-B", "-c", GPG_STUB, str(self.db_output), self.gpg_mode],
                **options,
            )
            return self.process

        def remote(*args):
            if prompt is not None:
                return restore.open_remote(*args, ssh=self.client, prompt=prompt)
            return restore.open_remote(*args, ssh=self.client)

        write = os.write

        def capture_write(fd, data):
            self.writes.append(("cipher" if self.process is None else "plain", len(data)))
            return write(fd, data)

        with (self.stdout.open("w") as out, self.stderr.open("w") as err,
              patch.object(sys, "stdout", out), patch.object(sys, "stderr", err),
              patch.object(restore.os, "write", capture_write)):
            result = restore.main(
                args, paths=paths or TestPaths(), remote=remote, popen=popen, seconds=seconds,
            )
        self.assertNotIn("private child diagnostic", self.stderr.read_text())
        self.assertEqual(self.foreign.read_bytes(), b"keep this file")
        self.assertEqual(list(self.root.glob(".homehub-recovery-*")), [])
        return result

    def test_exact_fit(self):
        free = restore.RESERVE + len(self.cleartext) + len(CIPHER)
        with patch.object(restore, "available_space", return_value=free):
            self.assertEqual(self.run_restore(), 0)
        self.assertEqual((self.root / "restored.db").read_bytes(), self.cleartext)
        self.assertEqual(self.client.requests, [208, 1])
        self.assertEqual(self.writes[0], ("cipher", 208))
        self.assertTrue(self.client.file_closed and self.client.sftp_closed and self.client.disconnected)

    def test_oversized_file_probe_performs_no_additional_write(self):
        self.client.payload = OVERSIZE
        self.assertEqual(len(self.client.payload), 8370)
        self.assertEqual(self.run_restore(), 1)
        self.assertEqual(self.client.requests, [208, 1])
        self.assertEqual(self.writes, [("cipher", 208)])
        self.assertTrue(self.client.aborted)
        self.assertIsNone(self.process)
        self.assertFalse((self.root / "restored.db").exists())

    def test_server_response_larger_than_requested_is_never_written(self):
        self.client.payload = OVERSIZE
        self.client.force_response = True
        self.assertEqual(self.run_restore(), 1)
        self.assertEqual(self.client.requests, [208])
        self.assertEqual(self.writes, [])

    def test_short_ciphertext(self):
        self.client.payload = CIPHER[:-1]
        self.assertEqual(self.run_restore(), 1)
        self.assertEqual(self.client.requests, [208, 1])
        self.assertEqual(self.writes, [("cipher", 207)])
        self.assertIsNone(self.process)

    def test_ciphertext_digest_mismatch(self):
        self.client.payload = b"!" + CIPHER[1:]
        self.assertEqual(self.run_restore(), 1)
        self.assertIn("digest", self.stderr.read_text())
        self.assertIsNone(self.process)

    def test_wrong_peer_key_bytes_and_type(self):
        for key in (FakeKey("ecdsa-sha2-nistp256", b"different"),
                    FakeKey("ssh-ed25519", PIN)):
            with self.subTest(key=key.algorithm):
                self.client.peer = key
                self.assertEqual(self.run_restore(), 1)
                self.assertFalse(self.client.opened)
                self.assertTrue(self.client.aborted)

    def test_non_p256_pin_is_rejected_before_network(self):
        for algorithm in (b"ssh-rsa", b"rsa-sha2-256", b"ssh-ed25519", b"ecdsa-sha2-nistp384"):
            with self.subTest(algorithm=algorithm):
                self.pin.write_bytes(b"192.0.2.10 " + algorithm + b" " + base64.b64encode(PIN))
                self.assertEqual(self.run_restore(), 1)
                self.assertIn("ECDSA P-256", self.stderr.read_text())
                self.assertIsNone(self.client.options)
                self.assertEqual(self.writes, [])

    def test_protected_identity_import_fails_closed_before_network(self):
        with patch.object(
            self.client, "import_private_key", side_effect=FakeSSH.KeyImportError("inert detail"),
        ) as load:
            self.assertEqual(self.run_restore(), 1)
        load.assert_called_once_with(IDENTITY)
        outcome = self.stderr.read_text()
        self.assertIn("Protected identities need the local prompt", outcome)
        self.assertNotIn("inert detail", outcome)
        self.assertIsNone(self.client.options)
        self.assertIsNone(self.process)
        self.assertEqual(self.writes, [])

    def test_explicit_prompt_unlocks_only_the_selected_identity_before_connecting(self):
        self.client.unlock_value = INERT_UNLOCK

        def enter_synthetic_input(deadline):
            self.assertGreater(deadline, time.monotonic())
            self.assertIsNone(self.client.options)
            self.assertEqual(self.writes, [])
            return INERT_UNLOCK

        prompt = Mock(side_effect=enter_synthetic_input)
        with patch.object(
            self.client, "import_private_key", wraps=self.client.import_private_key,
        ) as load:
            self.assertEqual(self.run_restore(unlock=True, prompt=prompt), 0)
        prompt.assert_called_once()
        self.assertEqual(len(load.call_args_list), 2)
        self.assertEqual(load.call_args_list[0].args, (IDENTITY,))
        self.assertEqual(load.call_args_list[0].kwargs, {})
        self.assertEqual(load.call_args_list[1].args, (IDENTITY,))
        self.assertEqual(load.call_args_list[1].kwargs, {"passphrase": INERT_UNLOCK})
        self.assertNotIn(INERT_UNLOCK, repr(self.client.options))
        self.assertNotIn(INERT_UNLOCK, self.stdout.read_text() + self.stderr.read_text())
        self.assertEqual((self.root / "restored.db").read_bytes(), self.cleartext)

    def test_explicit_prompt_fails_closed_on_wrong_input_or_cancellation(self):
        self.client.unlock_value = INERT_UNLOCK
        cases = (
            (Mock(return_value="different fixture input"), "SSH identity unlock failed"),
            (Mock(return_value=""), "requires nonempty console input"),
            (Mock(side_effect=restore.RecoveryError("SSH unlock cancelled")), "unlock cancelled"),
            (Mock(side_effect=restore.RecoveryError("SSH unlock console is unavailable")),
             "console is unavailable"),
            (Mock(side_effect=TimeoutError), "Deadline exceeded"),
        )
        for prompt, reason in cases:
            with self.subTest(reason=reason):
                self.assertEqual(self.run_restore(unlock=True, prompt=prompt), 1)
                prompt.assert_called_once()
                self.assertIn(reason, self.stderr.read_text())
                self.assertNotIn("synthetic private diagnostic", self.stderr.read_text())
                self.assertIsNone(self.client.options)
                self.assertIsNone(self.process)
                self.assertEqual(self.writes, [])

    def test_plain_identity_stays_noninteractive(self):
        prompt = Mock(side_effect=AssertionError("unexpected prompt"))
        self.assertEqual(self.run_restore(unlock=True, prompt=prompt), 1)
        self.assertIn("loads without a passphrase", self.stderr.read_text())
        self.assertIsNone(self.client.options)
        self.assertEqual(self.run_restore(prompt=prompt), 0)
        prompt.assert_not_called()

    def test_wrong_sftp_version_closes_session_without_opening_file(self):
        for version in (2, 4, 6):
            with self.subTest(version=version):
                self.client = FakeSSH(CIPHER)
                self.client.version = version
                self.assertEqual(self.run_restore(), 1)
                self.assertIn("negotiated SFTP version 3", self.stderr.read_text())
                self.assertTrue(self.client.sftp_closed and self.client.aborted)
                self.assertFalse(self.client.opened)
                self.assertEqual(self.client.requests, [])
                self.assertEqual(self.writes, [])

    def test_io_deadline_and_abort(self):
        for delay in ("hang", "hang_close"):
            with self.subTest(delay=delay):
                self.client = FakeSSH(CIPHER)
                setattr(self.client, delay, True)
                before = time.monotonic()
                self.assertEqual(self.run_restore(seconds=0.10), 1)
                self.assertLess(time.monotonic() - before, 3)
                self.assertIn("Deadline", self.stderr.read_text())
                self.assertTrue(self.client.aborted)
                self.assertIsNone(self.process)

    def test_low_reserve_before_network_or_writes(self):
        free = restore.RESERVE + len(CIPHER) + len(self.cleartext) - 1
        with patch.object(restore, "available_space", return_value=free):
            self.assertEqual(self.run_restore(), 1)
        self.assertIsNone(self.client.options)
        self.assertEqual(self.writes, [])

    def test_reserve_lost_between_read_and_write(self):
        full = restore.RESERVE + len(CIPHER) + len(self.cleartext)
        with patch.object(restore, "available_space", side_effect=[full, full, full - 1]):
            self.assertEqual(self.run_restore(), 1)
        self.assertEqual(self.client.requests, [208])
        self.assertEqual(self.writes, [])

    def test_rejects_invalid_json_and_untrusted_ledger(self):
        good = self.encode(self.contents())
        cases = (
            b"{", b"\xef\xbb\xbf" + good, good + b"\n", good.replace(b'"version":2', b'"version":2.0'),
            good.replace(b'"version":2', b'"version":2,"version":2'),
            good.replace(b'"cipher_size":208', b'"cipher_size":208,"cipher_size":208'),
            good.replace(b'"cipher_size":208', b'"cipher_size":NaN'),
        )
        for case in cases:
            with self.subTest(case=case[:50]):
                self.assertEqual(self.run_restore(case), 1)
        self.assertEqual(self.run_restore(good, expected_hash="1" * 64), 1)
        self.assertIsNone(self.client.options)

    def test_rejects_bad_and_ambiguous_ledger_fields(self):
        for k, value in (
            ("cipher_size", True), ("plain_size", 0), ("stage", "A" * 32),
            ("plain_sha256", "F" * 64), ("name", "wrong"), ("verified_at", 0),
        ):
            with self.subTest(field=k):
                ledger = self.contents()
                ledger["receipts"][SNAPSHOT][k] = value
                self.assertEqual(self.run_restore(self.encode(ledger)), 1)
        for change in ("stage", "snapshot_at", "pending"):
            ledger = self.contents()
            other = "home_hub_20261212_043100.db"
            receipt = ledger["receipts"][SNAPSHOT]
            ledger["receipts"][other] = {
                **receipt, "name": other, "stage": "e" * 32, "snapshot_at": receipt["snapshot_at"] + 60,
            }
            if change == "pending":
                ledger["pending"] = {}
            else:
                ledger["receipts"][other][change] = receipt[change]
            self.assertEqual(self.run_restore(self.encode(ledger)), 1)
        self.assertIsNone(self.client.options)

    def test_matching_ledger_hash_does_not_override_profile_or_source_time(self):
        self.assertEqual(self.run_restore(profile="c" * 64), 1)
        self.assertIn("writer profile mismatch", self.stderr.read_text())
        for shift in (1, -86400):
            with self.subTest(shift=shift):
                ledger = self.contents()
                ledger["receipts"][SNAPSHOT]["snapshot_at"] += shift
                self.assertEqual(self.run_restore(self.encode(ledger)), 1)
                self.assertIn("source time", self.stderr.read_text())
        for offset in ("+01:00:00", "-00:00:00", "+24:00:00", "+00:00"):
            with self.subTest(offset=offset):
                self.assertEqual(self.run_restore(offset=offset), 1)
        self.assertIsNone(self.client.options)
        self.assertEqual(self.writes, [])

    def test_selected_source_offset_is_exact_and_other_receipt_can_use_different_offset(self):
        ledger = self.contents()
        selected = ledger["receipts"][SNAPSHOT]
        shift = 4 * 3600 + 30 * 60 + 20
        selected["snapshot_at"] += shift
        selected["verified_at"] += shift
        other = "home_hub_20261211_043000.db"
        ledger["receipts"][other] = {
            **self.contents()["receipts"][SNAPSHOT], "name": other,
            "stage": "e" * 32, "snapshot_at": 1797049800 - 86400,
        }
        self.assertEqual(self.run_restore(self.encode(ledger), offset="-04:30:20"), 0)
        self.assertEqual((self.root / "restored.db").read_bytes(), self.cleartext)

    def test_rejects_untrusted_artifact_and_missing_owner_preflight(self):
        for artifact in ("../" + SNAPSHOT + ".gpg", SNAPSHOT + ".gpg:stream",
                         "home_hub_20261212_043100.db.gpg"):
            self.assertEqual(self.run_restore(artifact=artifact), 1)
        self.assertEqual(self.run_restore(preflight=False), 1)
        self.assertIsNone(self.client.options)

    def test_plaintext_overflow_and_failed_gpg(self):
        self.db_output.write_bytes(self.cleartext + b"overflow")
        self.assertEqual(self.run_restore(), 1)
        self.assertLessEqual(sum(n for kind, n in self.writes if kind == "plain"), len(self.cleartext))
        self.assertIsNotNone(self.process.poll())
        self.db_output.write_bytes(self.cleartext)
        self.gpg_mode = "error"
        self.assertEqual(self.run_restore(), 1)
        self.assertIn("GPG decryption failed", self.stderr.read_text())
        self.assertFalse((self.root / "restored.db").exists())

    def test_gpg_wait_deadline_reaps_process(self):
        self.gpg_mode = "sleep"
        self.assertEqual(self.run_restore(seconds=0.5), 1)
        self.assertIn("Deadline", self.stderr.read_text())
        self.assertIsNotNone(self.process.poll())
        self.assertFalse((self.root / "restored.db").exists())

    def test_plaintext_digest_mismatch(self):
        self.db_output.write_bytes(self.cleartext[:-1] + bytes([self.cleartext[-1] ^ 1]))
        self.assertEqual(self.run_restore(), 1)
        self.assertIn("digest", self.stderr.read_text())
        self.assertFalse((self.root / "restored.db").exists())

    def test_corrupt_database_with_matching_receipt(self):
        self.cleartext = self.cleartext[:100] + b"!" * (len(self.cleartext) - 100)
        self.db_output.write_bytes(self.cleartext)
        self.assertEqual(self.run_restore(), 1)
        self.assertIn("SQLite quick_check", self.stderr.read_text())
        self.assertFalse((self.root / "restored.db").exists())

    def test_existing_destination_and_race_never_clobber(self):
        destination = self.root / "restored.db"
        destination.write_bytes(b"existing database")
        self.assertEqual(self.run_restore(), 1)
        self.assertEqual(destination.read_bytes(), b"existing database")
        self.assertIsNone(self.client.options)
        destination.unlink()

        paths = getattr(self, "paths", TestPaths())
        publish = paths.publish

        def create_then_publish(source, destination):
            destination.write_bytes(b"competing result")
            publish(source, destination)

        with patch.object(paths, "publish", create_then_publish):
            self.assertEqual(self.run_restore(paths=paths), 1)
        self.assertEqual(destination.read_bytes(), b"competing result")

    def test_existing_sqlite_sidecars_block_before_network_and_are_preserved(self):
        for name in ("restored.db-journal", "RESTORED.DB-WAL", "restored.db-shm",
                     "restored.db-mj0000", "restored.db.bak"):
            with self.subTest(name=name):
                sidecar = self.root / name
                sidecar.write_bytes(b"existing related file")
                self.assertEqual(self.run_restore(), 1)
                self.assertEqual(sidecar.read_bytes(), b"existing related file")
                sidecar.unlink()
        self.assertIsNone(self.client.options)
        self.assertEqual(self.writes, [])

    def test_sidecar_appearing_during_recovery_blocks_publication(self):
        sidecar = self.root / "restored.db-wal"
        self.assertEqual(self.run_restore(before_gpg=lambda: sidecar.write_bytes(b"late WAL")), 1)
        self.assertIn("Restore destination or related file", self.stderr.read_text())
        self.assertEqual(sidecar.read_bytes(), b"late WAL")
        self.assertFalse((self.root / "restored.db").exists())

    @unittest.skipIf(os.name == "nt", "POSIX path adapter coverage")
    def test_unsafe_destination_and_ancestor(self):
        self.root.chmod(0o755)
        self.assertEqual(self.run_restore(), 1)
        self.assertIsNone(self.client.options)
        self.root.chmod(0o700)
        alias = self.base / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        self.root = alias / ".." / self.root.name
        self.assertEqual(self.run_restore(), 1)
        self.assertIsNone(self.client.options)


class WindowsPathSyntaxTests(unittest.TestCase):
    def test_rejects_device_unc_ads_and_normalized_components(self):
        for path in (
            r"C:relative", r"\\server\share\restore", r"\\?\C:\restore", r"C:\a\..\b",
            r"C:\folder.\b", r"C:\folder \b", r"C:\a\file:stream", r"C:\NUL.txt",
            r"C:\COM¹\b", r"C:\a\\b", r"D:/restore", "C:\\bad\x01", "C:\\",
        ):
            with self.subTest(path=path), self.assertRaises(restore.RecoveryError):
                restore.windows_path(path)
        self.assertEqual(str(restore.windows_path(r"C:\Owner Space\new")), r"C:\Owner Space\new")

    def test_windows_fixture_refuses_to_fall_back_to_system_temp(self):
        with (patch.dict(os.environ, {"HOMEHUB_WD_TEST_TEMP_ROOT": ""}),
              self.assertRaises(unittest.SkipTest)):
            WindowsNativeTests("test_exact_fit").fixture_temp_parent()


class FakeConsole:
    """Simulate Win32 input records while retaining real event parsing."""

    def __init__(self, events=(), *, input_mode=7, output_ok=True):
        self.events = deque(events)
        self.input_mode = input_mode
        self.output_ok = output_ok
        self.reads = 0
        self.flushes = 0

    def GetConsoleMode(self, handle, mode):
        if handle == 101 and self.input_mode is not None:
            mode._obj.value = self.input_mode
            return True
        return handle == 102 and self.output_ok

    def FlushConsoleInputBuffer(self, handle):
        assert handle == 101
        self.flushes += 1
        return True

    def WaitForSingleObject(self, handle, timeout):
        assert handle == 101 and 0 < timeout <= 100
        return 0

    def ReadConsoleInputW(self, handle, event, length, count):
        assert handle == 101 and length == 1
        self.reads += 1
        if not self.events:
            count._obj.value = 0
            return True
        kind, down, unit, repeat = self.events.popleft()
        event._obj.kind = kind
        event._obj.key.down = down
        event._obj.key.character = unit
        event._obj.key.repeat = repeat
        count._obj.value = 1
        return True


class WindowsConsoleContractTests(unittest.TestCase):
    def run_console(self, console, deadline=None, *, task=None):
        self.output = StringIO()
        with patch.object(restore, "win_call", side_effect=lambda dll, name, *_: getattr(dll, name)):
            return restore.read_hidden_console(
                console, 101, 102, self.output,
                time.monotonic() + 3 if deadline is None else deadline,
                task=task,
            )

    def test_native_records_use_fixed_windows_widths_and_hidden_output(self):
        self.assertEqual(restore.ctypes.sizeof(restore.ConsoleKeyEvent), 16)
        self.assertEqual(restore.ctypes.sizeof(restore.ConsoleInputRecord), 20)
        console = FakeConsole([
            (2, 1, ord("m"), 1), (1, 0, ord("u"), 1),
            (1, 1, ord("x"), 2), (1, 1, 8, 2),
            (1, 1, 0xD83D, 1), (1, 1, 0xDE42, 1), (1, 1, 8, 1),
            (1, 1, ord("à"), 1), (1, 1, ord("T"), 1), (1, 1, 13, 1),
        ])
        self.assertEqual(self.run_console(console), "àT")
        self.assertEqual(console.flushes, 2)
        self.assertEqual(self.output.getvalue(), "SSH identity passphrase (hidden, Esc cancels): \n")

    def test_nonconsole_or_virtual_console_rejected_before_read_or_prompt(self):
        for console in (FakeConsole(input_mode=None), FakeConsole(input_mode=0x200),
                        FakeConsole(output_ok=False)):
            with self.subTest(console=console), self.assertRaises(restore.RecoveryError):
                self.run_console(console)
            self.assertEqual(self.output.getvalue(), "")
            self.assertEqual(console.reads, 0)
            self.assertEqual(console.flushes, 0)

    def test_unavailable_input_and_cancel_flush_without_echo(self):
        sequences = (
            [], [(1, 1, 3, 1)], [(1, 1, 26, 1)], [(1, 1, 27, 1)], [(1, 1, 13, 1)],
            [(1, 1, ord("x"), 1025)], [(1, 1, 0xD800, 1), (1, 1, 13, 1)],
        )
        for events in sequences:
            console = FakeConsole(events)
            with self.subTest(events=events), self.assertRaises(restore.RecoveryError):
                self.run_console(console)
            self.assertEqual(console.flushes, 2)
            self.assertEqual(
                self.output.getvalue(), "SSH identity passphrase (hidden, Esc cancels): \n",
            )

    def test_expired_console_wait_does_not_read(self):
        console = FakeConsole()
        with self.assertRaises(TimeoutError):
            self.run_console(console, deadline=time.monotonic() - 1)
        self.assertEqual(console.reads, 0)
        self.assertEqual(console.flushes, 2)

    def test_event_loop_cancellation_stops_console_polling(self):
        console = FakeConsole([(1, 1, ord("x"), 1)])
        task = Mock()
        task.cancelling.side_effect = [0, 1]
        with self.assertRaisesRegex(restore.RecoveryError, "unlock cancelled"):
            self.run_console(console, task=task)
        self.assertEqual(console.reads, 1)
        self.assertEqual(console.flushes, 2)

    def test_prompt_requires_original_windows_console_streams(self):
        with (patch.object(restore.os, "name", "nt"), patch.object(sys, "stdin", StringIO("piped")),
              self.assertRaisesRegex(restore.RecoveryError, "direct Windows console")):
            restore.prompt_ssh_passphrase(time.monotonic() + 3)

    def test_command_line_never_accepts_or_echoes_passphrase_data(self):
        marker = "rejected-argument-fixture"
        command = subprocess.run(
            [sys.executable, "-I", "-B", SPEC.origin, f"--ssh-passphrase={marker}"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=5, check=False,
        )
        self.assertEqual(command.returncode, 2)
        self.assertNotIn(marker.encode(), command.stdout + command.stderr)


class WindowsNativeTests(RestoreTests):
    """Run the native cases in an approved disposable encrypted NTFS directory."""

    __unittest_skip__ = os.name != "nt"
    __unittest_skip_why__ = "requires Windows NTFS and OS handle/ACL semantics"

    def fixture_temp_parent(self):
        root = os.environ.get("HOMEHUB_WD_TEST_TEMP_ROOT")
        if not root:
            self.skipTest("Set HOMEHUB_WD_TEST_TEMP_ROOT to the approved encrypted NTFS test root")
        self.paths = restore.WindowsPaths()
        return self.paths.guard(self.enterContext(ExitStack()), root, directory=True, private=True)

    def setUp(self):
        super().setUp()
        self.set_acl()

    def set_acl(self, *, broad=False, inherited=False):
        script = r"""
        $ErrorActionPreference = 'Stop'
        $root = $env:HOMEHUB_TEST_ROOT
        $owner = [Security.Principal.WindowsIdentity]::GetCurrent().User
        $acl = [Security.AccessControl.DirectorySecurity]::new()
        $acl.SetOwner($owner)
        $acl.SetAccessRuleProtection($env:HOMEHUB_TEST_PROTECTED -eq 'yes', $false)
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
            $owner, 'FullControl', 'ContainerInherit, ObjectInherit', 'None', 'Allow'))
        if ($env:HOMEHUB_TEST_BROAD -eq 'yes') {
            $world = [Security.Principal.SecurityIdentifier]::new('S-1-1-0')
            $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
                $world, 'Read', 'ContainerInherit, ObjectInherit', 'None', 'Allow'))
        }
        Set-Acl -LiteralPath $root -AclObject $acl
        """
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            env={**os.environ, "HOMEHUB_TEST_ROOT": str(self.root),
                 "HOMEHUB_TEST_PROTECTED": "no" if inherited else "yes",
                 "HOMEHUB_TEST_BROAD": "yes" if broad else "no"},
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=15, check=True,
        )

    def run_restore(self, *args, paths=None, **kwargs):
        return super().run_restore(*args, paths=paths or self.paths, **kwargs)

    def test_rejects_broad_and_unprotected_acl(self):
        self.set_acl(broad=True)
        self.assertEqual(self.run_restore(), 1)
        self.set_acl(inherited=True)
        self.assertEqual(self.run_restore(), 1)
        self.assertIsNone(self.client.options)

    def test_rejects_junction_ancestor_and_destination_alias(self):
        subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", "junction", "restore"],
            cwd=self.base, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=10, check=True,
        )
        junction = self.base / "junction"
        self.addCleanup(junction.rmdir)
        with ExitStack() as stack, self.assertRaises(restore.RecoveryError):
            self.paths.guard(stack, str(junction / "unrelated"))
        with ExitStack() as stack, self.assertRaises(restore.RecoveryError):
            self.paths.guard(stack, str(junction), directory=True, private=True)
        restore_alias = self.root / "restored.db"
        target = self.root / "untouched"
        target.mkdir()
        marker = target / "marker"
        marker.write_bytes(b"untouched")
        subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", "restored.db", "untouched"],
            cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=10, check=True,
        )
        self.addCleanup(restore_alias.rmdir)
        self.assertEqual(self.run_restore(), 1)
        self.assertIsNone(self.client.options)
        self.assertEqual(marker.read_bytes(), b"untouched")


if __name__ == "__main__":
    unittest.main()
