"""Disposable phase fixtures only: no network, service, host or installed code."""
import json
import os
import sys
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from scripts import latitude_bridge_publish_budget as budget
from scripts import latitude_bridge_read_publisher as publisher


def test_expired_never_invokes():
    assert budget.run(lambda: pytest.fail("expired"), time.monotonic() - 1) is None


def test_nonlinux_no_inline_fallback(monkeypatch):
    monkeypatch.setattr(budget.sys, "platform", "win32")
    assert budget.run(lambda: pytest.fail("unsafe inline fallback"), time.monotonic() + 1) is None


@pytest.mark.parametrize("bad_phase", [0, 1, 2])
@pytest.mark.parametrize("failure", [None, {}, {"unexpected": True}, "unknown", 1])
def test_independent_status_and_malformed_phases(monkeypatch, bad_phase, failure):
    base = dict(head="a" * 40, marker="a" * 40, upstream="a" * 40,
                branch_matches=True, origin_matches=True, tracking_matches=True,
                tracked_clean="unknown", travel=False, returning_home=False,
                health="healthy", build_id="a" * 8, service="active")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    snapshot = json.loads(publisher.collector._snapshot(b"status.v1", base, now, now))
    runtime = dict(health="degraded", build_id="b" * 8, service="active",
                   build_sha="b" * 40, ready=False, service_id="home-hub.service",
                   service_invocation="b" * 32)
    values = [snapshot, runtime, True]
    values[bad_phase] = failure
    calls = []
    def phase(callback, deadline, allowance):
        calls.append((deadline, allowance))
        return values[len(calls) - 1]
    monkeypatch.setattr(publisher, "_phase", phase)
    result = publisher.collect_status(SimpleNamespace())
    projected = {op: publisher.collector.protocol.project(op, raw,
                  now=datetime.now(timezone.utc))["data"] for op, raw in result.items()}
    assert len({d for d, _ in calls}) == 1
    assert [a for _, a in calls] == [4, 4, 2]
    v1, v2 = projected[b"status.v1"], projected[b"status.v2"]
    if bad_phase != 0:
        assert v1["head"] == "a" * 40 and v1["health"] == "healthy"
    if bad_phase != 1:
        assert v2["health"] == "degraded" and v2["ready"] is False
    if bad_phase == 2:
        assert v1["tracked_clean"] == v2["tracked_clean"] == "unknown"


def test_phase_caps_at_aggregate_deadline(monkeypatch):
    monkeypatch.setattr(publisher.time, "monotonic", lambda: 9.5)
    calls = []
    monkeypatch.setattr(budget, "run", lambda callback, deadline: calls.append(deadline))
    publisher._phase(lambda: None, 10, 4)
    assert calls == [10]


@pytest.mark.parametrize("raw,status,cleanup,expected", [
    (b'{"safe":true}', 0, True, {"safe": True}),
    (b'{"safe":true}', 256, True, None),
    (b'{"safe":true}', 0, False, None),
    (b'{"safe":true,"safe":false}', 0, True, None),
    (b'{bad', 0, True, None),
    (b'NaN', 0, True, None),
    (b'x' * (budget.LIMIT + 1), 0, True, None),
])
def test_parent_pipe_validation_on_windows(monkeypatch, raw, status, cleanup, expected):
    """Model only the parent syscalls; never fork or run a command on Windows."""
    chunks = iter([raw, b""])
    closed, killed = [], []
    monkeypatch.setattr(budget, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(budget, "signal", SimpleNamespace(
        SIGKILL=9, SIGCHLD=17, SIG_DFL=0, getsignal=lambda sig: 0))
    monkeypatch.setattr(budget, "os", SimpleNamespace(
        O_CLOEXEC=1, O_NONBLOCK=2, WNOHANG=1, WEXITED=2, WNOWAIT=4, P_PID=1,
        waitid=lambda *args: object(),
        pipe2=lambda flags: (10, 11), fork=lambda: 42,
        close=closed.append, read=lambda fd, n: next(chunks),
        waitpid=lambda pid, flags: (pid, status),
        waitstatus_to_exitcode=lambda value: value // 256,
        killpg=lambda pid, sig: killed.append(pid),
        kill=lambda pid, sig: killed.append(pid)))
    monkeypatch.setattr(budget, "select", SimpleNamespace(select=lambda *a: ([10], [], [])))
    monkeypatch.setattr(budget, "_kill_group", lambda pid: cleanup)
    assert budget.run(lambda: pytest.fail("parent never invokes phase"), time.monotonic() + 1) == expected
    assert sorted(closed) == [10, 11]
    if len(raw) > budget.LIMIT:
        assert killed == [42, 42]


native = pytest.mark.skipif(sys.platform != "linux", reason="native Linux fork/session/pipe fixture")


@native
@pytest.mark.parametrize("kind", ["ok", "slow", "stuck", "raise", "oversize", "nan", "descendant"])
def test_native_phase_faults(kind):
    def phase():
        if kind == "slow":
            time.sleep(.8)
        if kind == "stuck":
            while True:
                time.sleep(.1)
        if kind == "raise":
            raise ValueError("private fixture diagnostic")
        if kind == "oversize":
            return "x" * (budget.LIMIT + 1)
        if kind == "nan":
            return float("nan")
        if kind == "descendant":
            if os.fork() == 0:
                while True:
                    time.sleep(.1)
        return {"safe": True}
    started = time.monotonic()
    result = budget.run(phase, started + .3)
    assert time.monotonic() - started < 1.0
    # A descendant retaining the pipe prevents EOF and must time out, even
    # though the primary phase exited with syntactically valid output.
    assert result == ({"safe": True} if kind == "ok" else None)


@native
def test_native_cleanup_failure_rejects_good_output(monkeypatch):
    monkeypatch.setattr(budget, "_kill_group", lambda pid: False)
    assert budget.run(lambda: True, time.monotonic() + .5) is None


@native
@pytest.mark.parametrize("stuck_phase", ["v1", "runtime", "clean"])
def test_native_status_survives_stuck_phase(monkeypatch, stuck_phase):
    def stuck(*args, **kwargs):
        while True:
            time.sleep(.1)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    unknown = publisher.probes.P(publisher.probes.S.UNAVAILABLE)
    empty = publisher.collector.StatusProbes(**{k: unknown for k in
                            publisher.collector.StatusProbes.__dataclass_fields__})
    raw = publisher.collector.collect_status(empty, generated_at=now, now=now)
    monkeypatch.setattr(publisher.probes, "collect_status", stuck if stuck_phase == "v1" else lambda c: raw)
    runtime = dict(health="healthy", build_id="unknown", service="unknown",
                   build_sha="unknown", ready=True, service_id="unknown", service_invocation="unknown")
    monkeypatch.setattr(publisher, "_runtime", stuck if stuck_phase == "runtime" else lambda c: runtime)
    monkeypatch.setattr(publisher, "_clean", stuck if stuck_phase == "clean" else lambda *a: False)
    monkeypatch.setattr(publisher.budget, "COLLECTION", .8)
    original = publisher._phase
    monkeypatch.setattr(publisher, "_phase", lambda cb, deadline, allowance: original(cb, deadline, .2))
    started = time.monotonic()
    result = publisher.collect_status(SimpleNamespace(repository="fixture", runtime_directory="fixture"))
    assert time.monotonic() - started < 1.2
    data = {op: json.loads(raw)["data"] for op, raw in result.items()}
    assert data[b"status.v1"]["tracked_clean"] == ("unknown" if stuck_phase == "clean" else False)
    assert data[b"status.v2"]["ready"] == ("unknown" if stuck_phase == "runtime" else True)


@pytest.mark.parametrize("failure", [None, "lost-child", "reap", "reader-close", "writer-close"])
def test_signal_before_reap_and_close_once(monkeypatch, failure):
    """Synthetic identity reservation; never signal a real process here."""
    events = []
    chunks = iter([b'{"safe":true}', b""])

    def observe(*args):
        events.append("observe")
        if failure == "lost-child":
            raise ChildProcessError()
        return object()

    def reap(*args):
        events.append("reap")
        if failure == "reap":
            raise ChildProcessError()
        return 42, 0

    def close(fd):
        events.append(("close", fd))
        if (failure, fd) in (("reader-close", 10), ("writer-close", 11)):
            raise OSError("injected late close failure")

    monkeypatch.setattr(budget, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(budget, "signal", SimpleNamespace(
        SIGKILL=9, SIGCHLD=17, SIG_DFL=0, getsignal=lambda sig: 0))
    monkeypatch.setattr(budget, "os", SimpleNamespace(
        O_CLOEXEC=1, O_NONBLOCK=2, WNOHANG=1, WEXITED=2, WNOWAIT=4, P_PID=1,
        pipe2=lambda flags: (10, 11), fork=lambda: 42, close=close,
        read=lambda fd, n: next(chunks), waitid=observe, waitpid=reap,
        waitstatus_to_exitcode=lambda status: 0,
        killpg=lambda *args: events.append("group-signal"),
        kill=lambda *args: events.append("child-signal")))
    monkeypatch.setattr(budget, "select", SimpleNamespace(select=lambda *a: ([10], [], [])))
    assert budget.run(lambda: pytest.fail("parent invoked phase"), time.monotonic() + 1) == (
        {"safe": True} if failure is None else None)
    assert events.count(("close", 10)) == events.count(("close", 11)) == 1
    if failure == "lost-child":
        assert "group-signal" not in events and "child-signal" not in events
    else:
        assert events.index("observe") < events.index("group-signal") < events.index("reap")
        assert not any(e in ("group-signal", "child-signal")
                       for e in events[events.index("reap") + 1:])


def test_ignored_sigchld_never_forks(monkeypatch):
    monkeypatch.setattr(budget, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(budget, "signal", SimpleNamespace(
        SIGCHLD=17, SIG_DFL=0, getsignal=lambda sig: 1))
    monkeypatch.setattr(budget, "os", SimpleNamespace())
    assert budget.run(lambda: pytest.fail("unsafe child identity"), time.monotonic() + 1) is None
