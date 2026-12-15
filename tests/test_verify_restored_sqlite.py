import contextlib
import hashlib
import io
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from scripts import verify_restored_sqlite as verify


class RestoreVerificationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "private #fixture.db"
        with contextlib.closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE t (n)")
            db.executemany("INSERT INTO t VALUES (?)", ((n,) for n in range(3000)))
            db.commit()
        self.ticket = self.receipt()

    def receipt(self):
        data = self.path.read_bytes()
        return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}

    def hold(self, reason):
        log = io.StringIO()
        with contextlib.redirect_stderr(log), self.assertRaises(verify.VerificationError) as err:
            verify.verify_file(self.path, self.ticket)
        self.assertEqual(str(err.exception), reason)
        self.assertRegex(log.getvalue(), rf"^VERIFY HOLD stage=\w+ reason={reason} elapsed_s=\d+\n$")

    def test_real_check_at_309_seconds(self):
        # Advance time only once SQLite opens, after the independent hash budget.
        clock = [0]
        connect = sqlite3.connect

        def delayed(database, **kwargs):
            self.assertEqual(database, self.path.as_uri() + "?mode=ro&immutable=1")
            clock[0] += 309
            return connect(database, **kwargs)

        with patch.object(verify.time, "monotonic", lambda: clock[0]), patch.object(
            verify.sqlite3, "connect", delayed
        ):
            verify.verify_file(self.path, self.ticket)
        self.assertEqual(self.receipt(), self.ticket)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_deadline_interrupts_real_query(self):
        errors = []
        connect = sqlite3.connect

        class ObserveQuery(sqlite3.Connection):
            def execute(self, *args, **kwargs):
                try:
                    return super().execute(*args, **kwargs)
                except sqlite3.Error as error:
                    errors.append(error.sqlite_errorcode)
                    raise

        def observed(*args, **kwargs):
            return connect(*args, factory=ObserveQuery, **kwargs)

        with patch.object(verify, "SQLITE_SECONDS", 0), patch.object(
            verify.sqlite3, "connect", observed
        ):
            self.hold("sqlite-timeout")
        self.assertEqual(errors, [sqlite3.SQLITE_INTERRUPT])

    def test_deadline_without_progress_callback(self):
        with patch.object(verify.sqlite3, "connect") as connect:
            connect.return_value.execute.return_value.fetchall.return_value = [("ok",)]
            with patch.object(verify, "SQLITE_SECONDS", 0):
                self.hold("sqlite-timeout")

    def test_sqlite_categories_and_redaction(self):
        for code, reason in (
            (sqlite3.SQLITE_INTERRUPT, "sqlite-interrupt"),
            (sqlite3.SQLITE_CANTOPEN, "sqlite-open"),
            (sqlite3.SQLITE_IOERR, "sqlite-error"),
            (sqlite3.SQLITE_CORRUPT, "sqlite-corrupt-or-invalid"),
        ):
            error = sqlite3.OperationalError("private path and receipt")
            error.sqlite_errorcode = code
            with self.subTest(code=code), patch.object(verify.sqlite3, "connect", side_effect=error):
                self.hold(reason)
        with patch.object(verify.sqlite3, "connect") as connect:
            connect.return_value.execute.return_value.fetchall.return_value = [("private row",)]
            self.hold("integrity-result")

    def test_digest_match_alone_is_insufficient(self):
        self.path.write_bytes(b"invalid database" * 100)
        self.ticket = self.receipt()
        self.hold("sqlite-corrupt-or-invalid")

    def test_size_hash_and_hash_deadline_gate_sqlite(self):
        with patch.object(verify.sqlite3, "connect") as connect:
            with patch.object(verify, "HASH_SECONDS", 0):
                self.hold("hash-timeout")
            self.ticket["sha256"] = "0" * 64
            self.hold("digest-mismatch")
            self.ticket["bytes"] += 1
            self.hold("size-mismatch")
            self.ticket["bytes"] = True
            self.hold("invalid-receipt")
            connect.assert_not_called()

    def test_mutation_during_check_is_rejected(self):
        with patch.object(verify, "_quick_check", lambda path, deadline: path.write_bytes(b"x")):
            self.hold("file-changed")
