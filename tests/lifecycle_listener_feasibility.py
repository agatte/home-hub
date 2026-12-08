"""Offline proof of first listen ordered against AwayManager LEAVE."""

import asyncio
import errno
import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

SCRIPT = Path(__file__).resolve()
AWAY_SOURCE = SCRIPT.parents[1] / "backend" / "services" / "away_manager.py"
SPEC = spec_from_file_location("fixture_away_manager", AWAY_SOURCE)
AWAY = module_from_spec(SPEC)
SPEC.loader.exec_module(AWAY)
TIMEOUT = 8
TRIP = {"trip": "trip-1", "attempt": "return-1"}
ORIGINAL = {"running": True, "enabled": False, "unit": "unit-1", "intent": "intent-1"}


class Store:
    """Committed fixture records. No SQLite transaction spans listen()."""

    def __init__(self, path):
        self.path = path
        with closing(self.connect()) as db:
            db.execute("CREATE TABLE IF NOT EXISTS records (key TEXT PRIMARY KEY, value TEXT)")

    def connect(self):
        return sqlite3.connect(self.path, timeout=2, isolation_level=None)

    def get(self, key):
        with closing(self.connect()) as db:
            row = db.execute("SELECT value FROM records WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, key, value, *, first=False):
        with closing(self.connect()) as db:
            conflict = "IGNORE" if first else "REPLACE"
            db.execute(f"INSERT OR {conflict} INTO records VALUES (?, ?)", (key, json.dumps(value)))

    def leave_revision(self):
        return self.get(AWAY.AWAY_STATE_KEY)["leave_revision"]

    async def load_setting(self, key):
        if key == AWAY.AWAY_STATE_KEY:
            record = self.get(key)
            return record["payload"] if record else None
        return {"welcome_tts": False, "pause_music_on_leave": False}

    async def save_setting(self, key, payload):
        assert key == AWAY.AWAY_STATE_KEY
        previous = self.get(key)
        revision = previous["leave_revision"] if previous else 0
        # This hook is called under AwayManager's event lock. Home keeps the
        # last LEAVE revision, in the same row commit as the occupancy payload.
        self.put(key, {"payload": payload, "leave_revision": revision + int(payload["away"])})


class MockEngine:
    def __init__(self, *, returning=False):
        self.host_return_hold_active = returning
        self._away_hold = returning
        self._external_off_detected = returning

    def arm_away_suppression(self, source):
        self._away_hold = self._external_off_detected = True

    async def prepare_home_occupancy_transition(self, source):
        pass

    async def signal_presence(self, source):
        self._away_hold = self._external_off_detected = False

    async def complete_host_return(self, source, *, release_away):
        self.host_return_hold_active = False
        if release_away:
            await self.signal_presence(source)

    async def reapply_current_mode(self, *, force_resend):
        pass


def manager(store, *, returning=False):
    def absent():
        return None

    return AWAY.AwayManager(
        engine=MockEngine(returning=returning),
        hue_getter=absent,
        sonos_getter=absent,
        tts_getter=absent,
        notifier_getter=absent,
        save_setting=store.save_setting,
        load_setting=store.load_setting,
    )


async def prepare_return(store):
    store.put("original", ORIGINAL, first=True)
    # A repeated observation after Travel stops the guest cannot replace it.
    store.put("original", {**ORIGINAL, "running": False}, first=True)
    store.put("current", {"unit": ORIGINAL["unit"], "intent": ORIGINAL["intent"]})
    occupancy = manager(store, returning=True)
    await occupancy.reconcile_home(source="fixture", reconciliation_id=TRIP["attempt"])
    proof = await occupancy.activate_home_reconciliation(
        source="fixture", reconciliation_id=TRIP["attempt"]
    )
    assert proof["activated"] and not proof["away"] and not proof["host_return_hold"]
    store.put("trip", {**TRIP, "leave_revision": store.leave_revision()}, first=True)
    return occupancy


def restore_action(original, current):
    if original is None or current is None:
        return "pending"
    if any(not isinstance(original.get(key), bool) for key in ("running", "enabled")):
        return "pending"
    if any(
        not original.get(key) or original[key] != current.get(key) for key in ("unit", "intent")
    ):
        return "pending"
    if not original["running"]:
        return "pending" if original["enabled"] else "parked"
    return "restore-enabled" if original["enabled"] else "runtime-only"


def return_eligible(store, claim):
    saved = store.get(AWAY.AWAY_STATE_KEY)
    return (
        store.get("trip") == {key: claim[key] for key in (*TRIP, "leave_revision")}
        and claim["leave_revision"] == saved["leave_revision"]
        and saved["payload"]["away"] is False
        and restore_action(store.get("original"), store.get("current"))
        in ("runtime-only", "restore-enabled")
    )


class Endpoint:
    def __init__(self, sock):
        self.sock = sock

    def identity(self):
        stat = os.fstat(self.sock.fileno())
        return {"device": stat.st_dev, "inode": stat.st_ino, "path": self.sock.getsockname()}

    def listening(self):
        return bool(self.sock.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN))

    def listen(self):
        self.sock.listen(4)


async def first_listen(store, occupancy, claim, endpoint, at_syscall):
    # handle_event("leave", ...) uses this same lock inside AwayManager.
    async with occupancy._event_lock:
        status = occupancy.status()
        if (
            store.get("selection") != {"claim": claim, "phase": "selected"}
            or not return_eligible(store, claim)
            or any(
                status[key]
                for key in ("away", "suppression_armed", "suppression_hold", "host_return_hold")
            )
            or endpoint.identity() != claim["socket"]
            or endpoint.listening()
        ):
            return False
        store.put("selection", {"claim": claim, "phase": "spent"})
        # Test-only cut point. The intended critical section has no IPC wait.
        await at_syscall()
        endpoint.listen()
    return True


def receipt(store, claim):
    return store.get(f"receipt:{claim['invocation']}")


def record_receipt(store, claim, source):
    store.put(f"receipt:{claim['invocation']}", {"claim": claim, "source": source}, first=True)


def recovery(store, observation, *, guest_exited=False, owner_exited=False, refused=False):
    selected = store.get("selection")
    claim = selected["claim"]
    if (
        owner_exited
        and observation
        == {"invocation": claim["invocation"], "socket": claim["socket"], "listening": True}
        and selected["phase"] == "spent"
    ):
        record_receipt(store, claim, "recovered")
        return "adopt"
    if guest_exited and owner_exited and refused:
        return "retired"
    return "pending"


def send(channel, event, **details):
    channel.sendall(json.dumps({"event": event, **details}).encode())


def recv(channel):
    return json.loads(channel.recv(4096))


def expect(channel, event):
    message = recv(channel)
    assert message.pop("event") == event, message
    return message


def guest(child_fd, handoff_fd, path, invocation):
    with (
        socket.socket(fileno=int(child_fd)) as control,
        socket.socket(fileno=int(handoff_fd)) as handoff,
        socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock,
    ):
        for channel in (control, handoff, sock):
            channel.settimeout(TIMEOUT)
        sock.bind(path)
        endpoint = Endpoint(sock)

        def status(event):
            send(
                control,
                event,
                invocation=invocation,
                socket=endpoint.identity(),
                listening=endpoint.listening(),
            )

        status("staged")
        while True:
            command = recv(control)["event"]
            if command == "offer":
                socket.send_fds(handoff, [invocation.encode("ascii")], [sock.fileno()])
                send(control, "offered")
            elif command == "inspect":
                status("observation")
            elif command == "serve":
                assert endpoint.listening()  # No bind/listen fallback.
                with sock.accept()[0] as client:
                    client.settimeout(TIMEOUT)
                    assert client.recv(1) == b"Q"
                    send(control, "callback", invocation=invocation)
                    expect(control, "respond")
                    client.sendall(b"R")
                send(control, "responded")
            elif command == "exit":
                return
            else:
                raise AssertionError(command)


async def owner(child_fd, handoff_fd, store_path, incarnation):
    with (
        socket.socket(fileno=int(child_fd)) as control,
        socket.socket(fileno=int(handoff_fd)) as handoff,
    ):
        handoff.settimeout(TIMEOUT)
        data, descriptors, flags, _ = socket.recv_fds(handoff, 32, 1)
        assert len(data) == 32 and len(descriptors) == 1
        assert not flags & (socket.MSG_CTRUNC | socket.MSG_TRUNC)
        handoff.close()
        with socket.socket(fileno=descriptors[0]) as sock:
            await owner_commands(
                control, Store(store_path), Endpoint(sock), data.decode("ascii"), incarnation
            )


async def owner_commands(control, store, endpoint, invocation, incarnation):
    occupancy = manager(store)
    await occupancy.load_state()
    claim = {
        **store.get("selection")["claim"],
        "invocation": invocation,
        "incarnation": incarnation,
    }
    proceed = asyncio.Event()
    loop = asyncio.get_running_loop()
    control.setblocking(False)

    async def report(event, **details):
        packet = json.dumps({"event": event, **details}).encode()
        await asyncio.wait_for(loop.sock_sendall(control, packet), TIMEOUT)

    async def at_syscall():
        assert occupancy._event_lock.locked()
        await report("before-listen")
        await asyncio.wait_for(proceed.wait(), TIMEOUT)

    async def activate():
        listened = await first_listen(store, occupancy, claim, endpoint, at_syscall)
        assert not occupancy._event_lock.locked()
        await report("listened" if listened else "denied")
        return listened

    async def leave(entered):
        entered.set()
        return await occupancy.handle_event("leave", "fixture")

    activation = departure = None
    await report("owner-ready", socket=endpoint.identity(), listening=endpoint.listening())
    while True:
        packet = await asyncio.wait_for(loop.sock_recv(control, 4096), TIMEOUT)
        command = json.loads(packet)["event"]
        if command == "activate":
            assert activation is None
            activation = asyncio.create_task(activate())
        elif command == "leave-contender":
            entered = asyncio.Event()
            departure = asyncio.create_task(leave(entered))
            await asyncio.wait_for(entered.wait(), TIMEOUT)
            # No suspension between setting entered and handle_event trying
            # the lock. Fixture persistence and effects never yield here.
            assert occupancy._event_lock.locked() and not departure.done()
            assert store.leave_revision() == claim["leave_revision"]
            await report("leave-blocked")
        elif command == "proceed":
            proceed.set()
            await asyncio.wait_for(activation, TIMEOUT)
            if departure is not None:
                result = await asyncio.wait_for(departure, TIMEOUT)
                await report("leave-complete", **result)
        elif command in ("leave", "arrive"):
            result = await occupancy.handle_event(command, "fixture")
            await report(f"{command}-complete", **result)
        elif command == "receipt":
            assert activation is not None and await asyncio.wait_for(activation, TIMEOUT)
            assert not occupancy._event_lock.locked()
            record_receipt(store, claim, "owner")
            await report("receipt-committed")
        elif command == "exit":
            await occupancy.close()
            return
        else:
            raise AssertionError(command)


class TimerSelector:
    @staticmethod
    def select(timeout):
        assert timeout is not None, "synthetic loop has no tasks or timers to wake it"
        if timeout:
            time.sleep(timeout)
        return ()


class SocketlessLoop(asyncio.BaseEventLoop):
    """Run only tasks and timers. Windows asyncio normally opens a TCP self-pipe."""

    def __init__(self):
        super().__init__()
        self._selector = TimerSelector()

    def _process_events(self, events):
        assert not events


class SyntheticProof(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="listener-model-")
        self.addCleanup(directory.cleanup)
        self.store = Store(Path(directory.name) / "scratch.sqlite")
        self.runner = asyncio.Runner(loop_factory=SocketlessLoop)
        self.addCleanup(self.runner.close)
        self.occupancy = self.runner.run(prepare_return(self.store))
        self.addCleanup(lambda: self.runner.run(self.occupancy.close()))
        self.endpoint = Mock(spec=Endpoint)
        self.endpoint.identity.return_value = {"device": 1, "inode": 2, "path": "synthetic"}
        self.endpoint.listening.return_value = False
        self.claim = {
            **TRIP,
            "leave_revision": 0,
            "invocation": "guest-1",
            "incarnation": "owner-1",
            "socket": self.endpoint.identity(),
        }
        self.store.put("selection", {"claim": self.claim, "phase": "selected"})

    def test_original_automatic_intent(self):
        self.assertEqual(Path(AWAY.__file__).resolve(), AWAY_SOURCE)
        original = self.store.get("original")
        current = self.store.get("current")
        self.assertEqual(original, ORIGINAL)
        self.assertEqual(restore_action(original, current), "runtime-only")
        self.assertEqual(restore_action({**original, "enabled": True}, current), "restore-enabled")
        self.assertEqual(restore_action({**original, "running": False}, current), "parked")
        self.assertEqual(
            restore_action({**original, "running": False, "enabled": True}, current), "pending"
        )
        self.assertEqual(restore_action(original, {**current, "intent": "changed"}), "pending")

    def test_actual_leave_waits_at_first_listen_boundary(self):
        self.runner.run(self.check_leave_waits())

    async def check_leave_waits(self):
        at_boundary, proceed, entered = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def pause():
            at_boundary.set()
            await asyncio.wait_for(proceed.wait(), TIMEOUT)

        async def leave():
            entered.set()
            return await self.occupancy.handle_event("leave", "synthetic")

        async with asyncio.TaskGroup() as tasks:
            activation = tasks.create_task(
                first_listen(self.store, self.occupancy, self.claim, self.endpoint, pause)
            )
            await asyncio.wait_for(at_boundary.wait(), TIMEOUT)
            departure = tasks.create_task(leave())
            await asyncio.wait_for(entered.wait(), TIMEOUT)
            self.assertFalse(departure.done())
            self.assertEqual(self.store.leave_revision(), 0)
            self.assertIsNone(receipt(self.store, self.claim))
            self.endpoint.listen.assert_not_called()
            proceed.set()

        self.assertTrue(activation.result())
        self.assertTrue(departure.result()["away"])
        self.assertEqual(self.store.leave_revision(), 1)
        self.assertFalse(self.occupancy._event_lock.locked())
        self.endpoint.listen.assert_called_once_with()
        self.assertIsNone(receipt(self.store, self.claim))

    def test_leave_revision_survives_home_and_reopen(self):
        self.runner.run(self.check_revision_survives_home())

    async def check_revision_survives_home(self):
        await self.occupancy.handle_event("leave", "synthetic")
        await self.occupancy.handle_event("arrive", "synthetic")
        reopened = Store(self.store.path)
        restored = manager(reopened)
        self.addCleanup(lambda: self.runner.run(restored.close()))
        await restored.load_state()
        boundary = asyncio.Event()

        async def unexpected_boundary():
            boundary.set()

        self.assertFalse(
            await first_listen(reopened, restored, self.claim, self.endpoint, unexpected_boundary)
        )
        self.assertFalse(boundary.is_set())
        self.assertFalse(restored.away)
        self.assertEqual(reopened.leave_revision(), 1)
        self.assertFalse(return_eligible(reopened, {**self.claim, "leave_revision": 1}))
        self.endpoint.listen.assert_not_called()


@unittest.skipUnless(sys.platform == "linux", "requires native Linux AF_UNIX and SCM_RIGHTS")
class ListenerProof(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="hh-listener-", dir="/tmp")
        self.addCleanup(directory.cleanup)
        self.assertEqual(os.stat(directory.name).st_mode & 0o777, 0o700)
        self.path = Path(directory.name) / "guest"
        self.store = Store(Path(directory.name) / "scratch.sqlite")
        asyncio.run(prepare_return(self.store))
        self.guest = self.owner = None

    def spawn(self, role, handoff, *args):
        control, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.addCleanup(control.close)
        control.settimeout(TIMEOUT)
        with child:
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    str(SCRIPT),
                    role,
                    str(child.fileno()),
                    str(handoff.fileno()),
                    *map(str, args),
                ],
                pass_fds=(child.fileno(), handoff.fileno()),
            )
        self.addCleanup(self.reap, process)
        return process, control

    @staticmethod
    def reap(process):
        if process.poll() is None:
            process.kill()
        process.wait(timeout=TIMEOUT)

    def kill(self, child):
        process, _ = child
        self.assertIsNone(process.poll())
        process.kill()
        self.assertEqual(process.wait(timeout=TIMEOUT), -signal.SIGKILL)

    def stage(self):
        trip = self.store.get("trip")
        self.assertTrue(return_eligible(self.store, trip))
        if self.guest is not None:
            self.assertEqual(self.retirement(), "retired")
            self.path.unlink()
            self.handoff.close()
        offered, self.handoff = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.addCleanup(self.handoff.close)
        invocation = uuid4().hex
        with offered:
            self.guest = self.spawn("guest", offered, self.path, invocation)
        staged = expect(self.guest[1], "staged")
        self.assertEqual(staged["invocation"], invocation)
        self.assertFalse(staged["listening"])
        self.claim = {
            **trip,
            "invocation": invocation,
            "incarnation": uuid4().hex,
            "socket": staged["socket"],
        }
        self.store.put("selection", {"claim": self.claim, "phase": "selected"})
        self.assert_refused()

    def start_owner(self, *, listening=False):
        if self.owner is not None:
            self.assertIsNotNone(self.owner[0].poll())
        send(self.guest[1], "offer")
        expect(self.guest[1], "offered")
        self.owner = self.spawn(
            "owner",
            self.handoff,
            self.store.path,
            self.claim["incarnation"],
        )
        self.assertEqual(
            expect(self.owner[1], "owner-ready"),
            {
                "socket": self.claim["socket"],
                "listening": listening,
            },
        )

    def observe(self):
        self.assertIsNone(self.guest[0].poll())
        send(self.guest[1], "inspect")
        observation = expect(self.guest[1], "observation")
        self.assertIsNone(self.guest[0].poll())
        return observation

    def retirement(self):
        guest_exited = self.guest[0].poll() is not None
        owner_exited = self.owner is None or self.owner[0].poll() is not None
        if not guest_exited or not owner_exited:
            return "pending"
        # The owner consumed every offer before owner-ready. Only guest and
        # owner had descriptors. Check the old pathname before unlinking it.
        self.assertEqual(self.store.get("selection")["claim"], self.claim)
        self.assertTrue(self.path.is_socket())
        self.assert_refused()
        return recovery(self.store, None, guest_exited=True, owner_exited=True, refused=True)

    def connect(self):
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            client.settimeout(TIMEOUT)
            client.connect(str(self.path))
        except BaseException:
            client.close()
            raise
        return client

    def assert_refused(self):
        with self.assertRaises(ConnectionRefusedError) as refused:
            self.connect().close()
        self.assertEqual(refused.exception.errno, errno.ECONNREFUSED)

    def event(self, event):
        send(self.owner[1], event)
        return expect(self.owner[1], f"{event}-complete")

    def boundary(self):
        send(self.owner[1], "activate")
        expect(self.owner[1], "before-listen")
        self.assertEqual(self.store.get("selection")["phase"], "spent")
        self.assert_refused()

    def proceed(self):
        send(self.owner[1], "proceed")
        expect(self.owner[1], "listened")

    def denied(self):
        send(self.owner[1], "activate")
        expect(self.owner[1], "denied")

    def assert_no_data(self, sock):
        sock.setblocking(False)
        try:
            with self.assertRaises(BlockingIOError):
                sock.recv(1)
        finally:
            sock.settimeout(TIMEOUT)

    def serve_queued(self, client):
        # The app is blocked on an explicit command. The client is already
        # connected and can send a byte before the guest calls accept().
        client.sendall(b"Q")
        self.assert_no_data(self.guest[1])
        self.assert_no_data(client)
        send(self.guest[1], "serve")
        self.assertEqual(
            expect(self.guest[1], "callback"), {"invocation": self.claim["invocation"]}
        )
        self.assert_no_data(client)
        send(self.guest[1], "respond")
        self.assertEqual(client.recv(1), b"R")
        expect(self.guest[1], "responded")

    def test_stale_invocation_cannot_listen(self):
        self.stage()
        changed = {**self.claim, "invocation": uuid4().hex}
        self.store.put("selection", {"claim": changed, "phase": "selected"})
        self.start_owner()
        self.denied()
        self.assert_refused()
        self.assertFalse(self.observe()["listening"])

    def test_leave_first_cannot_listen(self):
        self.stage()
        self.start_owner()
        self.assertTrue(self.event("leave")["away"])
        self.denied()
        self.assert_refused()

    def test_leave_then_home_cannot_revive_stale_selection(self):
        self.stage()
        self.start_owner()
        self.assertTrue(self.event("leave")["away"])
        self.assertFalse(self.event("arrive")["away"])
        self.assertEqual(self.store.leave_revision(), 1)
        self.denied()
        self.assert_refused()

    def test_owner_exit_immediately_before_listen(self):
        self.stage()
        self.start_owner()
        self.boundary()
        self.kill(self.owner)
        self.assert_refused()
        self.assertEqual(recovery(self.store, self.observe(), owner_exited=True), "pending")
        self.assertIsNone(receipt(self.store, self.claim))

    def test_listen_first_queues_before_callback_and_receipt(self):
        self.stage()
        self.start_owner()
        self.boundary()
        send(self.owner[1], "leave-contender")
        expect(self.owner[1], "leave-blocked")
        self.assert_refused()
        self.proceed()
        leave = expect(self.owner[1], "leave-complete")
        self.assertTrue(leave["away"] and leave["changed"])
        self.assertEqual(self.store.leave_revision(), 1)
        self.assertIsNone(receipt(self.store, self.claim))
        with self.connect() as client:
            self.serve_queued(client)
        self.assertIsNone(receipt(self.store, self.claim))
        send(self.owner[1], "receipt")
        expect(self.owner[1], "receipt-committed")
        self.assertEqual(receipt(self.store, self.claim), {"claim": self.claim, "source": "owner"})

    def test_owner_exit_after_listen_adopts_only_the_surviving_socket(self):
        self.stage()
        self.start_owner()
        self.boundary()
        self.proceed()
        with self.connect() as client:
            self.kill(self.owner)
            self.assertIsNone(receipt(self.store, self.claim))
            observation = self.observe()
            self.assertEqual(recovery(self.store, observation), "pending")
            self.assertEqual(
                recovery(
                    self.store,
                    {
                        **observation,
                        "invocation": uuid4().hex,
                    },
                    owner_exited=True,
                ),
                "pending",
            )
            self.assertEqual(
                recovery(
                    self.store,
                    {
                        **observation,
                        "socket": {**observation["socket"], "inode": -1},
                    },
                    owner_exited=True,
                ),
                "pending",
            )
            self.assertIsNone(receipt(self.store, self.claim))
            self.assertEqual(recovery(self.store, observation, owner_exited=True), "adopt")
            self.assertEqual(self.retirement(), "pending")
            # Replay the exact spent claim through the owner entry point.
            self.start_owner(listening=True)
            self.denied()
            self.assertTrue(self.event("leave")["away"])
            self.serve_queued(client)
        with self.connect() as client:
            self.serve_queued(client)
        self.assertEqual(
            receipt(self.store, self.claim), {"claim": self.claim, "source": "recovered"}
        )

    def test_guest_exit_requires_all_holders_gone_before_reselection(self):
        self.stage()
        self.start_owner()
        original = self.claim
        self.boundary()
        self.proceed()
        self.kill(self.guest)
        self.assertEqual(self.retirement(), "pending")
        with self.connect():
            pass  # The owner duplicate is still a live listener.
        self.kill(self.owner)
        self.assertEqual(self.retirement(), "retired")
        self.assertEqual(self.store.leave_revision(), original["leave_revision"])
        self.stage()
        self.assertNotEqual(self.claim["invocation"], original["invocation"])
        self.start_owner()
        self.boundary()
        self.proceed()
        with self.connect() as client:
            self.serve_queued(client)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("guest", "owner"):
        if sys.platform != "linux":
            raise SystemExit("worker roles require native Linux")
        if sys.argv[1] == "guest":
            guest(*sys.argv[2:])
        else:
            asyncio.run(owner(*sys.argv[2:]))
    else:
        unittest.main()
