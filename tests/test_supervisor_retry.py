"""Exercise the supervisor loop with virtual time and inert agent threads."""

from types import SimpleNamespace

import httpx
import pytest

from backend.services.pc_agent import supervisor as sup
from backend.services.pc_agent.classifier_gate import ClassifierGate


class _Loop:
    def __init__(self, monkeypatch, *, until=171.0):
        self.now = 100.0
        self.slept = 0.0
        self.until = until
        self.stopped = False
        self.on_wait = lambda: None
        self.waits = []
        self.starts = []
        self.hangs = []
        self.reports = []
        self.exits = {}
        self.threads = {}

        supervisor = object.__new__(sup.AgentSupervisor)
        supervisor._clock = sup.SuspendAwareRuntimeClock(
            lambda: self.now, lambda: self.now + self.slept,
        )
        supervisor._resume_grace_until = 0.0
        supervisor._resume_detection_armed = True
        supervisor._start_time = self.now
        supervisor._stop = self
        supervisor._agents = {}
        supervisor._classifier_gate = ClassifierGate(False)
        supervisor._process_identity = None
        supervisor._server_url = "http://unused.invalid"
        supervisor._handle_hung_agent = self._handle_hung
        self.supervisor = supervisor

        monkeypatch.setattr(sup, "_acquire_mutex", lambda: True)
        monkeypatch.setattr(sup, "time", SimpleNamespace(
            sleep=self._advance, monotonic=lambda: self.now,
        ))
        monkeypatch.setattr(sup, "threading", SimpleNamespace(Thread=self._thread))
        monkeypatch.setattr(httpx, "Client", lambda **kw: self)

    def agent(self, name, *, backoff=5.0, exits=0, **state_kwargs):
        def target(heartbeat=None, stop_event=None):
            pytest.fail("An inert test thread called its target")

        state = sup.AgentState(name, target, backoff=backoff, **state_kwargs)
        self.supervisor._agents[name] = state
        self.exits[name] = exits
        return state

    def _thread(self, *, target, name, daemon):
        agent = name.removeprefix("agent-")
        thread = SimpleNamespace(name=name, alive=False)
        self.threads[agent] = thread

        def start():
            self.starts.append((agent, self.now))
            thread.alive = self.exits[agent] == 0
            if not thread.alive:
                self.exits[agent] -= 1

        def join(timeout):
            thread.alive = False

        thread.start = start
        thread.is_alive = lambda: thread.alive
        thread.join = join
        return thread

    def _handle_hung(self, state, stale):
        self.hangs.append((state.name, self.now, stale))
        self.set()

    def _advance(self, delay):
        self.now += delay

    def wait(self, delay):
        self.waits.append(delay)
        self._advance(delay)
        self.on_wait()
        if self.now >= self.until:
            self.set()
        return self.is_set()

    def is_set(self):
        return self.stopped

    def set(self):
        self.stopped = True

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        pass

    def post(self, _endpoint, *, json):
        self.reports.append((self.now, json["agents"]))


def test_max_backoff_keeps_peer_watchdog_and_health_on_cadence(monkeypatch):
    loop = _Loop(monkeypatch)
    failed = loop.agent("failed", exits=1, backoff=sup.MAX_BACKOFF)
    loop.agent("peer", heartbeat_timeout=60)
    checks = []
    real_hung = sup._agent_hung

    def check(state, now):
        if state.name == "peer":
            checks.append((loop.now, now))
        return real_hung(state, now)

    monkeypatch.setattr(sup, "_agent_hung", check)
    loop.supervisor.run()

    assert (checks[0], loop.reports[0][0]) == ((101.0, 101.0), 101.0)
    assert [at for at, _ in loop.reports[:2]] == [101.0, 131.0]
    assert [report["peer"]["status"] for _, report in loop.reports[:2]] == [
        "running", "running",
    ]
    assert loop.reports[0][1]["failed"]["status"] == "stopped"
    assert loop.reports[0][1]["failed"]["restarts"] == 1
    assert loop.hangs == [("peer", 161.0, 60.5)]
    assert loop.starts == [("failed", 100.0), ("peer", 100.5)]
    assert set(loop.waits) == {sup.MONITOR_INTERVAL}
    assert failed._retry_at is None


def test_two_failed_agents_retry_independently_on_due_and_late_ticks(monkeypatch):
    loop = _Loop(monkeypatch, until=131.0)
    first = loop.agent("first", exits=1)
    second = loop.agent("second", exits=1, backoff=10.0)

    def delay_one_monitor_tick():
        if loop.now == 111.0:
            loop.now += 2.0

    loop.on_wait = delay_one_monitor_tick
    loop.supervisor.run()

    assert loop.starts == [
        ("first", 100.0), ("second", 100.5), ("first", 106.0), ("second", 113.0),
    ]
    assert first.restarts == second.restarts == 1
    assert first._retry_at is second._retry_at is None


def test_slow_scan_preserves_later_agents_full_backoff(monkeypatch):
    loop = _Loop(monkeypatch, until=451.0)
    first = loop.agent("first", exits=1)
    second = loop.agent("second", backoff=sup.MAX_BACKOFF)
    real_start = loop.supervisor._start_agent
    died_at = []

    def slow_retry_start(state):
        real_start(state)
        if state is first and state.restarts == 1:
            loop.now += 40.0
            loop.threads["second"].alive = False
            died_at.append(loop.now)

    monkeypatch.setattr(loop.supervisor, "_start_agent", slow_retry_start)
    loop.supervisor.run()

    assert died_at == [146.0]
    second_starts = [at for name, at in loop.starts if name == "second"]
    assert second_starts == [100.5, died_at[0] + sup.MAX_BACKOFF]
    assert second.restarts == 1


def test_retry_deadline_and_heartbeat_grace_use_active_time_after_resume(monkeypatch):
    loop = _Loop(monkeypatch, until=116.0)
    loop.agent("failed", exits=1, backoff=10.0)
    loop.agent("peer", heartbeat_timeout=6.0)

    def suspend_after_first_tick():
        if loop.now == 106.0:
            loop.slept += 4 * 3600

    loop.on_wait = suspend_after_first_tick
    loop.supervisor.run()

    assert loop.starts == [("failed", 100.0), ("peer", 100.5), ("failed", 111.0)]
    assert loop.supervisor._resume_grace_until == 121.0
    assert not loop.hangs


@pytest.mark.parametrize("cancel", ["stop", "disable"])
def test_pending_retry_is_cancelled_at_due_boundary(monkeypatch, cancel):
    loop = _Loop(monkeypatch, until=125.5)
    failed = loop.agent("failed", exits=1)

    def cancel_before_due_tick():
        if loop.now == 105.5:
            if cancel == "stop":
                loop.set()
            else:
                failed.enabled = False
        elif loop.now == 110.5:
            assert failed._retry_at is None
            failed.enabled = True

    loop.on_wait = cancel_before_due_tick
    loop.supervisor.run()

    if cancel == "stop":
        assert loop.starts == [("failed", 100.0)]
        assert failed.restarts == 1
    else:
        # Re-enabling schedules a fresh delay.
        assert loop.starts == [("failed", 100.0), ("failed", 120.5)]
        assert failed.restarts == 2
    assert failed._retry_at is None


def test_due_retry_rechecks_stop_before_starting_thread(monkeypatch):
    loop = _Loop(monkeypatch, until=115.5)
    failed = loop.agent("failed", exits=1)
    active_now = loop.supervisor._active_now

    def stop_during_launch_preparation():
        if loop.now == 105.5 and failed._retry_at is None:
            loop.set()
        return active_now()

    loop.supervisor._active_now = stop_during_launch_preparation
    loop.supervisor.run()

    assert loop.starts == [("failed", 100.0)]
    assert failed.restarts == 1
    assert failed._retry_at is None


def test_backoff_doubles_caps_and_resets_after_stable_runtime(monkeypatch):
    loop = _Loop(monkeypatch, until=1675.5)
    failed = loop.agent("failed", exits=8)

    def crash_after_stable_period():
        if loop.now == 1665.5:
            assert failed.backoff == sup.INITIAL_BACKOFF
            loop.threads["failed"].alive = False

    loop.on_wait = crash_after_stable_period
    loop.supervisor.run()

    assert [at for _, at in loop.starts] == [
        100.0, 105.5, 120.5, 145.5, 190.5, 275.5, 440.5, 745.5, 1050.5,
        1670.5,
    ]
    assert failed.backoff == 2 * sup.INITIAL_BACKOFF
    assert failed.restarts == 9


def test_startup_timings_bracket_launch_and_only_first_health_attempt(monkeypatch, caplog):
    loop = _Loop(monkeypatch, until=136.0)
    loop.agent("peer")
    original_post = loop.post

    def slow_post(endpoint, *, json):
        original_post(endpoint, json=json)
        loop.now += 2.0

    monkeypatch.setattr(loop, "post", slow_post)
    loop.supervisor.run()

    assert [line for line in caplog.messages if line.startswith("Supervisor startup")] == [
        "Supervisor startup classifier_authority begin",
        "Supervisor startup classifier_authority end elapsed=0.000s",
        "Supervisor startup launch_agents begin",
        "Supervisor startup launch_agents end elapsed=0.500s",
        "Supervisor startup first_health_report_attempt begin",
        "Supervisor startup first_health_report_attempt end elapsed=2.000s",
    ]
    assert len(loop.reports) >= 3  # First, periodic, and shutdown.
