"""Disposable recovery regressions. No SSH connections or encryption keys."""

import base64
from contextlib import ExitStack, closing
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "restore_wd_windows", Path(__file__).resolve().parents[1] / "scripts/restore-wd-windows.py",
)
restore = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(restore)

SNAPSHOT = "home_hub_20261212_043000.db"
CIPHER = bytes(range(208))
OVERSIZE = CIPHER + b"z" * (8370 - len(CIPHER))
PIN = b"synthetic host pin bytes"
IDENTITY = b"inert identity bytes"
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

    def __init__(self, payload):
        self.payload = payload
        self.requests = []
        self.peer = FakeKey("ecdsa-sha2-nistp256", PIN)
        self.identity = FakeKey("ecdsa-sha2-nistp256", b"inert")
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

    def import_private_key(self, value):
        assert value == IDENTITY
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
    def setUp(self):
        private = self.enterContext(TemporaryDirectory())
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
            "version": 2, "profile": "a" * 64, "pending": None,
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
                    preflight=True):
        self.ledger.write_bytes(self.encode(self.contents()) if raw is None else raw)
        args = [
            "--ledger", str(self.ledger), "--ledger-sha256",
            expected_hash or sha(self.ledger.read_bytes()), "--artifact", artifact or SNAPSHOT + ".gpg",
            "--restore-root", str(self.root), "--host", "192.0.2.10",
            "--bind-address", "192.0.2.20", "--user", "fixture", "--host-pin", str(self.pin),
            "--identity", str(self.identity), "--gpg", str(self.gpg), "--gpg-home", str(self.gpg_home),
        ]
        if preflight:
            args.append("--owner-preflight-complete")

        def popen(command, **options):
            assert command[0] == str(self.gpg)
            assert command[1:4] == ["--no-options", "--homedir", str(self.gpg_home)]
            assert command[-4:] == ["--output", "-", "--decrypt", "-"]
            assert "--pinentry-mode" in command and "--no-autostart" in command
            assert options["stderr"] == subprocess.DEVNULL and options["bufsize"] == 0
            self.process = subprocess.Popen(
                [sys.executable, "-I", "-B", "-c", GPG_STUB, str(self.db_output), self.gpg_mode],
                **options,
            )
            return self.process

        def remote(*args):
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


class WindowsNativeTests(RestoreTests):
    """Run the native cases in an approved disposable encrypted NTFS directory."""

    __unittest_skip__ = os.name != "nt"
    __unittest_skip_why__ = "requires Windows NTFS and OS handle/ACL semantics"

    def setUp(self):
        super().setUp()
        self.paths = restore.WindowsPaths()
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
