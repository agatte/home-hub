"""Run directly with python -I -S -B. Uses disposable stores and pipe gates."""

import ast
import json
import logging
import multiprocessing
import os
import signal
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from functools import partial
from hashlib import sha256
from pathlib import Path
from typing import NamedTuple

if sys.platform == "linux":
    import fcntl


ROOT = Path(__file__).resolve().parents[1]
SOURCE_PINS = {
    "backend/services/away_manager.py": "cf67733defcc22abea25b1d8de08399c0dad54e3af230edc72f7d0d25bc9be31",
    "backend/api/routes/routines.py": "f30145416550403d94c54deaa663399b38a4e1fe69b75fa142ced1dceae993fe",
    "backend/models.py": "bba5cac92d5ab7e2cc6ac9a937918c96cd40eec2b8ef2f8898225107aad5a679",
    "backend/bootstrap.py": "d5e13bb17f68a308a1f07c7f730cbef64a89b3a791391a36d401c52e2f4fb75c",
    "backend/services/camera_service.py": "d455140755d47da645bcd6f55359daf5b73a582497c4102585c0de69453a16e6",
    "backend/api/routes/camera.py": "20e9257ac3bdde5814a29f358ce1a2b80c222c0b8f7f239dd846e2947bc2a062",
}
HOME_ROW = {
    "away": False,
    "since_utc": None,
    "source": "fixture:home",
    "home_reconciliation_id": "original-return",
}
ORIGINAL_GUEST = {"unit": "fake-guest-v1", "active": True, "boot_enabled": False}
LATER_GUEST = {"unit": "fake-guest-v1", "active": False, "boot_enabled": False}
SKIPPED = {"core": "absent", "hue": "skipped_unavailable", "desktop": "skipped_unavailable"}
DEADLINE = 15


def pinned_source(relative_path):
    source = (ROOT / relative_path).read_bytes().replace(b"\r\n", b"\n")
    if sha256(source).hexdigest() != SOURCE_PINS[relative_path]:
        raise RuntimeError(f"pinned source mismatch: {relative_path}")
    return source


def extract_strict_writer():
    relative_path = "backend/services/away_manager.py"
    tree = ast.parse(pinned_source(relative_path), filename=relative_path)
    exception = next(
        node for node in tree.body if getattr(node, "name", None) == "OccupancyTransitionError"
    )
    manager = next(node for node in tree.body if getattr(node, "name", None) == "AwayManager")
    method = next(
        node for node in manager.body if getattr(node, "name", None) == "_persist_occupancy_strict"
    )
    key = next(
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "AWAY_STATE_KEY"
            for target in node.targets
        )
    )
    future = ast.parse("from __future__ import annotations").body[0]
    module = ast.fix_missing_locations(
        ast.Module(body=[future, exception, key, method], type_ignores=[])
    )
    logger = logging.Logger("fixture.strict_writer")
    logger.addHandler(logging.NullHandler())
    isolated = {"__name__": "isolated_away_writer", "logger": logger}
    exec(compile(module, relative_path, "exec", dont_inherit=True), isolated)
    return isolated["_persist_occupancy_strict"], isolated["OccupancyTransitionError"]


strict_writer, OccupancyTransitionError = extract_strict_writer()


def finish_inline(coroutine):
    # The sqlite3 adapters complete inline. An asyncio event loop would open a socketpair.
    with closing(coroutine):
        try:
            coroutine.send(None)
        except StopIteration as result:
            return result.value
        raise AssertionError("fixture adapter unexpectedly suspended")


class StoreUnavailable(RuntimeError):
    pass


class SqlSettings:
    """sqlite3 mirror of the app_settings table and routines adapter."""

    def __init__(self, path, fault=None):
        self.path = path
        self.fault = fault

    def seed(self, row):
        # The test constructor is the only code that can create the database.
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "CREATE TABLE app_settings (key VARCHAR(100) NOT NULL, "
                "value JSON NOT NULL, updated_at DATETIME NOT NULL, PRIMARY KEY (key))"
            )
        self.write("away_state", row)

    def open(self, mode):
        return closing(sqlite3.connect(f"{self.path.as_uri()}?mode={mode}", uri=True))

    def write(self, key, row):
        with self.open("rw") as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute(
                "INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (key, json.dumps(row), datetime.now(timezone.utc).isoformat()),
            )

    def read(self, key="away_state"):
        try:
            with self.open("ro") as db:
                result = db.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
            row = json.loads(result[0]) if result else None
        except (sqlite3.Error, ValueError, TypeError) as exc:
            raise StoreUnavailable("occupancy read failed") from exc
        if not isinstance(row, dict) or type(row.get("away")) is not bool:
            raise StoreUnavailable("occupancy row missing or invalid")
        since = row.get("since_utc")
        if row["away"] and (not isinstance(since, str) or not since):
            raise StoreUnavailable("Away interval missing")
        if ("departure_trip" in row or "departure_revision" in row) and (
            not isinstance(row.get("departure_trip"), str)
            or not row["departure_trip"]
            or type(row.get("departure_revision")) is not int
            or row["departure_revision"] <= 0
        ):
            raise StoreUnavailable("departure identity invalid")
        return row

    async def _save_setting(self, key, row):
        if self.fault == "before_commit":
            raise OSError("synthetic save error before commit")
        self.write(key, row)
        if self.fault == "after_commit":
            raise OSError("synthetic save error after commit")

    async def _load_setting(self, key):
        return self.read(key)


class Attempt(NamedTuple):
    trip: str
    revision: int


def attempt_of(host):
    return Attempt(host["trip"], host["revision"])


def proves_away(row, attempt):
    return row["away"] and (row.get("departure_trip"), row.get("departure_revision")) == attempt


def departure_payload(previous, attempt):
    row = {
        "away": True,
        "since_utc": previous["since_utc"]
        if previous["away"]
        else datetime.now(timezone.utc).isoformat(),
        "source": "fixture:explicit-offline-departure",
        "departure_trip": attempt.trip,
        "departure_revision": attempt.revision,
    }
    if "home_reconciliation_id" in previous:
        row["home_reconciliation_id"] = previous["home_reconciliation_id"]
    return row


def sync_parent(path):
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def replace_durably(path, value, *, after_replace=None):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".host-", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(json.dumps(value, sort_keys=True).encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            os.replace(temporary, path)
            if after_replace is not None:
                after_replace("after replace before directory fsync")
            sync_parent(path)
        finally:
            temporary.unlink(missing_ok=True)


@contextmanager
def flock(path, *, wait=True):
    # These files are made once at fixture setup and never replaced or removed by actors.
    with path.open("rb") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


class Stores:
    def __init__(self, directory):
        self.host = directory / "host.json"
        self.host_lock = directory / "host.lock"
        self.slot = directory / "core.lock"
        self.settings = SqlSettings(directory / "occupancy.sqlite")
        self.host_lock.touch(exist_ok=False)
        self.slot.touch(exist_ok=False)
        self.settings.seed(HOME_ROW)
        replace_durably(self.host, {"phase": "HOME", "trip": "", "revision": 0})

    def read_host(self):
        try:
            host = json.loads(self.host.read_bytes())
        except (OSError, ValueError) as exc:
            raise StoreUnavailable("host read failed") from exc
        if (
            not isinstance(host, dict)
            or host.get("phase") not in ("HOME", "PENDING", "AUTHORIZED")
            or not isinstance(host.get("trip"), str)
            or type(host.get("revision")) is not int
            or host["revision"] < 0
            or bool(host["trip"]) != bool(host["revision"])
        ):
            raise StoreUnavailable("host record invalid")
        if host["phase"] != "HOME" or host["trip"]:
            guest = host.get("guest")
            if (
                not host["trip"]
                or not isinstance(guest, dict)
                or not isinstance(guest.get("unit"), str)
                or type(guest.get("active")) is not bool
                or type(guest.get("boot_enabled")) is not bool
            ):
                raise StoreUnavailable("guest snapshot invalid")
        if host["phase"] == "AUTHORIZED" and host.get("effects") != SKIPPED:
            raise StoreUnavailable("offline effects record invalid")
        return host

    def reserve(self, attempt, guest):
        with flock(self.host_lock):
            host = self.read_host()
            if host["phase"] != "HOME":
                return attempt_of(host) == attempt
            if not attempt.trip or attempt.revision != host["revision"] + 1:
                return False
            original = host["guest"] if host["trip"] == attempt.trip else guest
            replace_durably(
                self.host,
                {
                    "phase": "PENDING",
                    "trip": attempt.trip,
                    "revision": attempt.revision,
                    "guest": original,
                },
            )
            return True

    def cancel(self, attempt):
        with flock(self.host_lock):
            host = self.read_host()
            if host["phase"] != "PENDING" or attempt_of(host) != attempt:
                return False
            replace_durably(self.host, {**host, "phase": "HOME"})
            return True


def ignore(_event):
    pass


def offline_departure(stores, attempt, record, *, disposition="active", gate=ignore):
    with flock(stores.slot, wait=False) as owned:
        if not owned:
            return "pending: writer slot busy"
        with flock(stores.host_lock):
            try:
                host = stores.read_host()
                if attempt_of(host) != attempt or host["phase"] == "HOME":
                    return "stale attempt"
                row = stores.settings.read()
                if host["phase"] == "PENDING":
                    gate("before SQLite")
                    if not proves_away(row, attempt):
                        payload = departure_payload(row, attempt)
                        finish_inline(
                            strict_writer(stores.settings, payload, transition="fixture Away")
                        )
                        gate("after SQLite")
                    if not proves_away(stores.settings.read(), attempt):
                        return "pending: occupancy proof missing"
                    host = {**host, "phase": "AUTHORIZED", "effects": SKIPPED}
                    replace_durably(stores.host, host, after_replace=gate)
                    gate("after authorization")
                else:
                    # A prior writer may have died after replace and before
                    # its parent fsync. The visible name alone is insufficient.
                    sync_parent(stores.host)
                if stores.read_host() != host or not proves_away(stores.settings.read(), attempt):
                    return "pending: occupancy proof missing"
            except (StoreUnavailable, OccupancyTransitionError, OSError):
                return "pending: store unavailable"

            # Both locks still held. The fake dependent is distinct from the absent core.
            if disposition == "unknown":
                return "authorized: stop indeterminate"
            if disposition == "active":
                record(("stop", attempt))
                gate("after stop")
            return "authorized"


def core_start(stores, record, *, gate=ignore, queued=False, camera=None):
    if queued:
        record(("prelock", stores.read_host()["phase"]))
        gate("before lock")
        with flock(stores.slot, wait=False) as owned:
            if owned:
                raise AssertionError("queued contender failed to observe the offline slot")
        record("queued")

    with flock(stores.slot):
        with flock(stores.host_lock):
            try:
                host = stores.read_host()
                row = stores.settings.read()
            except StoreUnavailable:
                return "blocked: store unavailable"
            record(("reread", host["phase"], row["away"], row.get("departure_revision")))
            if host["phase"] != "HOME" or "departure_trip" in row:
                return "blocked: departure"
            record("bootstrap effects")
        gate("core holding slot")
        if camera is not None:
            with flock(stores.host_lock):
                host = stores.read_host()
                revision, source_qualified = camera
                if host["phase"] == "HOME" and revision == host["revision"] and source_qualified:
                    record("fusion publication")
                    record("occupancy callback")
            gate("core after ingress")
        record("core teardown")
        return "started"


def receive(pipe):
    if not pipe.poll(DEADLINE):
        raise AssertionError("timed out waiting for pipe message")
    return pipe.recv()


def actor_entry(target, args, commands, events, close_command, close_event):
    close_command.close()
    close_event.close()

    def gate(label):
        events.send(("gate", label))
        if receive(commands) != label:
            raise AssertionError(f"unexpected release for {label}")

    try:
        events.send(("result", target(*args, events.send, gate=gate)))
    finally:
        commands.close()
        events.close()


@contextmanager
def actor(target, *args):
    # Linux fork plus two simplex pipes. The controller plays the other actor.
    ctx = multiprocessing.get_context("fork")
    child_read, parent_write = ctx.Pipe(duplex=False)
    parent_read, child_write = ctx.Pipe(duplex=False)
    child = ctx.Process(
        target=actor_entry,
        args=(target, args, child_read, child_write, parent_write, parent_read),
    )
    child.start()
    child_read.close()
    child_write.close()
    try:
        yield child, parent_write.send, lambda: receive(parent_read)
    finally:
        if child.is_alive():
            child.kill()
        child.join(DEADLINE)
        if child.is_alive():
            raise AssertionError("fixture child did not exit")
        child.close()
        parent_read.close()
        parent_write.close()


def forbid_external_effects(event, args):
    if event.startswith("socket.") or event in ("subprocess.Popen", "os.system", "os.posix_spawn"):
        raise RuntimeError(f"forbidden audit event: {event}")
    if event == "import" and args[0].split(".")[0] == "backend":
        raise RuntimeError("application imports are forbidden")


def scratch_directory():
    return tempfile.TemporaryDirectory(
        prefix="lifecycle-offline-", dir=ROOT if sys.platform == "win32" else None
    )


class StrictPersistence(unittest.TestCase):
    def setUp(self):
        self.settings = SqlSettings(Path(self.enterContext(scratch_directory())) / "scratch.sqlite")
        self.settings.seed(HOME_ROW)
        self.payload = departure_payload(HOME_ROW, Attempt("trip", 1))

    def test_pinned_source_and_known_baseline_order(self):
        source = {path: pinned_source(path) for path in SOURCE_PINS}
        boot = source["backend/bootstrap.py"]
        order = [
            boot.index(marker)
            for marker in (
                b"await init_db()",
                b"await hue.connect()",
                b"await away_manager.load_state()",
                b"automation.arm_host_return_suppression(",
            )
        ]
        self.assertEqual(order, sorted(order))
        restore = source["backend/services/away_manager.py"].split(b"async def load_state", 1)[1]
        self.assertIn(
            b"await self._start_off_convergence()", restore.split(b"def _state_payload", 1)[0]
        )
        desktop = source["backend/api/routes/camera.py"]
        self.assertLess(
            desktop.index(b"presence.on_observation(reading)"),
            desktop.index(b"await away_manager.handle_presence_observation(reading)"),
        )
        latitude = source["backend/services/camera_service.py"]
        publish = latitude.index(b"for cb in list(self._observation_callbacks):")
        self.assertGreater(
            latitude.index(b"for cb in list(self._occupancy_observation_callbacks):", publish),
            publish,
        )

    def test_commit_and_matching_readback_after_save_error(self):
        for fault in (None, "after_commit"):
            with self.subTest(fault=fault):
                self.settings.write("away_state", HOME_ROW)
                self.settings.fault = fault
                finish_inline(strict_writer(self.settings, self.payload, transition="fixture Away"))
                self.assertEqual(self.settings.read(), self.payload)

    def test_before_commit_error_rejects_old_away_and_wrong_revision(self):
        self.settings.fault = "before_commit"
        for prior in (
            HOME_ROW,
            {**self.payload, "departure_trip": "old"},
            {**self.payload, "departure_revision": 2},
        ):
            with self.subTest(prior=prior):
                self.settings.write("away_state", prior)
                with self.assertRaisesRegex(OccupancyTransitionError, "did not commit"):
                    finish_inline(
                        strict_writer(self.settings, self.payload, transition="fixture Away")
                    )
                self.assertEqual(self.settings.read(), prior)

    def test_unavailable_readback_does_not_create_database(self):
        self.settings.path.unlink()
        with self.assertRaisesRegex(OccupancyTransitionError, "read-back was unavailable"):
            finish_inline(strict_writer(self.settings, self.payload, transition="fixture Away"))
        self.assertFalse(self.settings.path.exists())


@unittest.skipUnless(
    sys.platform == "linux", "requires native Linux flock, fsync, and process exit"
)
class OfflineDeparture(unittest.TestCase):
    def setUp(self):
        self.stores = Stores(Path(self.enterContext(scratch_directory())))
        self.attempt = Attempt("trip-A", 1)
        self.events = []

    def reserve(self, guest=ORIGINAL_GUEST):
        self.assertTrue(self.stores.reserve(self.attempt, guest))

    def offline(self, **kwargs):
        return offline_departure(self.stores, self.attempt, self.events.append, **kwargs)

    def kill_at_gate(self, child):
        child.kill()
        child.join(DEADLINE)
        self.assertEqual(child.exitcode, -signal.SIGKILL)

    def test_live_core_without_http_blocks_offline_until_killed(self):
        core = partial(core_start, camera=(0, True))
        with actor(core, self.stores) as (child, release, event):
            self.assertEqual(event(), ("reread", "HOME", False, None))
            self.assertEqual(event(), "bootstrap effects")
            self.assertEqual(event(), ("gate", "core holding slot"))
            self.reserve()
            self.assertEqual(self.offline(), "pending: writer slot busy")
            self.assertEqual(self.stores.settings.read(), HOME_ROW)
            self.assertEqual(self.stores.read_host()["phase"], "PENDING")
            self.assertEqual(self.events, [])
            release("core holding slot")
            self.assertEqual(event(), ("gate", "core after ingress"))
            self.kill_at_gate(child)
        self.assertEqual(self.offline(), "authorized")
        self.assertEqual(self.events, [("stop", self.attempt)])

    def test_offline_wins_queued_core_rereads_before_effects(self):
        slot_inode = self.stores.slot.stat().st_ino
        host_lock_inode = self.stores.host_lock.stat().st_ino
        self.assertNotEqual(slot_inode, host_lock_inode)
        core = partial(core_start, queued=True, camera=(0, True))
        with actor(core, self.stores) as (child, release, event):
            self.assertEqual(event(), ("prelock", "HOME"))
            self.assertEqual(event(), ("gate", "before lock"))
            self.reserve()

            def gate(point):
                if point == "before SQLite":
                    with flock(self.stores.host_lock, wait=False) as owned:
                        self.assertFalse(owned)
                    release("before lock")
                    self.assertEqual(event(), "queued")
                    self.assertEqual(self.events, [])

            self.assertEqual(self.offline(gate=gate), "authorized")
            self.assertEqual(event(), ("reread", "AUTHORIZED", True, 1))
            self.assertEqual(event(), ("result", "blocked: departure"))
            child.join(DEADLINE)
            self.assertEqual(child.exitcode, 0)
        self.assertEqual(self.events, [("stop", self.attempt)])
        self.assertEqual(self.stores.slot.stat().st_ino, slot_inode)
        self.assertEqual(self.stores.host_lock.stat().st_ino, host_lock_inode)

    def check_pending_crash(self, cut, *, committed):
        self.reserve()
        with actor(offline_departure, self.stores, self.attempt) as (child, release, event):
            self.assertEqual(event(), ("gate", "before SQLite"))
            if committed:
                release("before SQLite")
                self.assertEqual(event(), ("gate", cut))
            self.assertEqual(self.stores.read_host()["phase"], "PENDING")
            row = self.stores.settings.read()
            self.assertEqual(proves_away(row, self.attempt), committed)
            self.assertEqual(self.offline(), "pending: writer slot busy")
            self.assertEqual(self.events, [])
            self.kill_at_gate(child)
        self.assertEqual(
            core_start(self.stores, self.events.append, camera=(0, True)), "blocked: departure"
        )
        self.assertEqual(self.events, [("reread", "PENDING", committed, 1 if committed else None)])
        self.events.clear()
        self.reserve(LATER_GUEST)
        gates = []
        self.assertEqual(self.offline(gate=gates.append), "authorized")
        self.assertEqual(self.events, [("stop", self.attempt)])
        self.assertEqual(self.stores.read_host()["guest"], ORIGINAL_GUEST)
        if committed:
            self.assertNotIn("after SQLite", gates)
            self.assertEqual(self.stores.settings.read(), row)

    def test_kill_before_sqlite(self):
        self.check_pending_crash("before SQLite", committed=False)

    def test_kill_after_sqlite_recovers_same_trip(self):
        self.check_pending_crash("after SQLite", committed=True)

    def check_authorized_crash(self, *, stopped):
        self.reserve()
        with actor(offline_departure, self.stores, self.attempt) as (child, release, event):
            for point in ("before SQLite", "after SQLite", "after replace before directory fsync"):
                self.assertEqual(event(), ("gate", point))
                release(point)
            self.assertEqual(event(), ("gate", "after authorization"))
            host = self.stores.read_host()
            self.assertEqual(host["phase"], "AUTHORIZED")
            self.assertTrue(proves_away(self.stores.settings.read(), self.attempt))
            if stopped:
                release("after authorization")
                self.assertEqual(event(), ("stop", self.attempt))
                self.assertEqual(event(), ("gate", "after stop"))
            self.kill_at_gate(child)
        self.reserve(LATER_GUEST)
        self.assertEqual(self.offline(disposition="unknown"), "authorized: stop indeterminate")
        self.assertEqual(self.events, [])
        self.assertEqual(self.offline(disposition="stopped" if stopped else "active"), "authorized")
        self.assertEqual(self.events, [] if stopped else [("stop", self.attempt)])
        self.assertEqual(self.stores.read_host(), host)
        self.assertEqual(host["guest"], ORIGINAL_GUEST)

    def test_kill_after_authorization_before_dispatch_or_receipt(self):
        self.check_authorized_crash(stopped=False)

    def test_kill_after_dispatch_before_receipt_does_not_repeat_stop(self):
        self.check_authorized_crash(stopped=True)

    def test_kill_after_replace_before_directory_fsync(self):
        self.reserve()
        with actor(offline_departure, self.stores, self.attempt) as (child, release, event):
            for point in ("before SQLite", "after SQLite"):
                self.assertEqual(event(), ("gate", point))
                release(point)
            self.assertEqual(event(), ("gate", "after replace before directory fsync"))
            self.assertEqual(self.stores.read_host()["phase"], "AUTHORIZED")
            self.assertEqual(self.offline(), "pending: writer slot busy")
            self.assertEqual(self.events, [])
            self.kill_at_gate(child)
        self.assertEqual(self.offline(), "authorized")
        self.assertEqual(self.events, [("stop", self.attempt)])

    def test_cancelled_or_stale_attempt_cannot_dispatch_and_new_revision_rebinds_away(self):
        self.reserve()
        with actor(offline_departure, self.stores, self.attempt) as (child, release, event):
            self.assertEqual(event(), ("gate", "before SQLite"))
            release("before SQLite")
            self.assertEqual(event(), ("gate", "after SQLite"))
            self.kill_at_gate(child)
        old_row = self.stores.settings.read()
        self.assertTrue(self.stores.cancel(self.attempt))
        self.assertEqual(self.offline(), "stale attempt")
        self.assertEqual(core_start(self.stores, self.events.append), "blocked: departure")
        self.assertEqual(self.events, [("reread", "HOME", True, 1)])
        self.events.clear()
        newer = Attempt(self.attempt.trip, 2)
        self.assertTrue(self.stores.reserve(newer, LATER_GUEST))
        self.assertFalse(self.stores.cancel(self.attempt))
        self.assertEqual(self.offline(), "stale attempt")
        self.assertEqual(self.events, [])
        self.assertEqual(self.stores.settings.read(), old_row)
        self.attempt = newer
        self.assertEqual(self.offline(), "authorized")
        self.assertEqual(self.events, [("stop", newer)])
        row = self.stores.settings.read()
        self.assertTrue(proves_away(row, newer))
        self.assertEqual(row["since_utc"], old_row["since_utc"])
        self.assertEqual(row["home_reconciliation_id"], HOME_ROW["home_reconciliation_id"])
        self.assertEqual(self.stores.read_host()["guest"], ORIGINAL_GUEST)

    def test_authorization_without_exact_away_cannot_stop(self):
        self.reserve()
        self.assertEqual(self.offline(disposition="stopped"), "authorized")
        row = self.stores.settings.read()
        for wrong_row in (
            {key: value for key, value in row.items() if not key.startswith("departure_")},
            {**row, "departure_trip": "wrong"},
            {**row, "departure_revision": 2},
            {**row, "away": False},
        ):
            with self.subTest(wrong_row=wrong_row):
                self.stores.settings.write("away_state", wrong_row)
                self.assertEqual(self.offline(), "pending: occupancy proof missing")
                self.assertEqual(self.stores.settings.read(), wrong_row)
                self.assertEqual(self.events, [])

    def test_missing_or_corrupt_stores_fail_closed_without_replacement(self):
        for store in ("host", "occupancy"):
            for invalid in (None, b"corrupt", b"{}"):
                with self.subTest(store=store, invalid=invalid), scratch_directory() as scratch:
                    stores = Stores(Path(scratch))
                    self.assertTrue(stores.reserve(self.attempt, ORIGINAL_GUEST))
                    path = stores.host if store == "host" else stores.settings.path
                    other = stores.settings.path if store == "host" else stores.host
                    original = other.read_bytes()
                    if invalid is None:
                        path.unlink()
                    else:
                        path.write_bytes(invalid)
                    self.assertEqual(
                        offline_departure(stores, self.attempt, self.events.append),
                        "pending: store unavailable",
                    )
                    self.assertEqual(
                        core_start(stores, self.events.append), "blocked: store unavailable"
                    )
                    self.assertEqual(path.read_bytes() if path.exists() else None, invalid)
                    self.assertEqual(other.read_bytes(), original)
                    self.assertEqual(self.events, [])
                    self.assertEqual(
                        {item.name for item in Path(scratch).iterdir()},
                        {
                            item.name
                            for item in (
                                stores.host,
                                stores.settings.path,
                                stores.host_lock,
                                stores.slot,
                            )
                            if item.exists()
                        },
                    )

    def test_explicit_departure_with_all_unavailable_records_skips(self):
        self.reserve()
        self.assertEqual(self.offline(disposition="stopped"), "authorized")
        self.assertTrue(proves_away(self.stores.settings.read(), self.attempt))
        self.assertEqual(self.stores.read_host()["effects"], SKIPPED)
        self.assertEqual(self.events, [])

    def test_save_error_requires_exact_readback_before_authorization(self):
        self.reserve()
        self.stores.settings.fault = "before_commit"
        self.assertEqual(self.offline(), "pending: store unavailable")
        self.assertEqual(self.stores.read_host()["phase"], "PENDING")
        self.assertEqual(self.stores.settings.read(), HOME_ROW)
        self.assertEqual(self.events, [])
        self.stores.settings.fault = "after_commit"
        self.assertEqual(self.offline(), "authorized")
        self.assertTrue(proves_away(self.stores.settings.read(), self.attempt))
        self.assertEqual(self.events, [("stop", self.attempt)])

    def test_normal_home_start_and_generation_control(self):
        for camera, publications in (
            ((-1, True), []),
            ((0, False), []),
            ((0, True), ["fusion publication", "occupancy callback"]),
        ):
            with self.subTest(camera=camera):
                self.assertEqual(
                    core_start(self.stores, self.events.append, camera=camera), "started"
                )
                self.assertEqual(
                    self.events,
                    [
                        ("reread", "HOME", False, None),
                        "bootstrap effects",
                        *publications,
                        "core teardown",
                    ],
                )
                self.events.clear()
        self.assertEqual(self.stores.settings.read(), HOME_ROW)
        ordinary_away = {**HOME_ROW, "away": True, "since_utc": "2026-12-08T00:00:00+00:00"}
        self.stores.settings.write("away_state", ordinary_away)
        self.assertEqual(core_start(self.stores, self.events.append), "started")
        self.assertEqual(
            self.events, [("reread", "HOME", True, None), "bootstrap effects", "core teardown"]
        )


if __name__ == "__main__":
    sys.addaudithook(forbid_external_effects)
    print(
        f"Python {sys.version.split()[0]}, SQLite {sqlite3.sqlite_version}, platform {sys.platform}",
        flush=True,
    )
    unittest.main()
