"""No real deployment, service calls, filesystem mutation or credential access."""
from contextlib import nullcontext
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from backend import routine_release_worker as worker

BASE = "1" * 40
TARGET = "2" * 40


def diff(path="frontend-svelte/src/routes/+page.svelte", mode="100644"):
    return f":100644 {mode} {'1' * 40} {'2' * 40} M\0{path}\0"


@pytest.fixture
def host(monkeypatch):
    receipts = []
    state = SimpleNamespace(sha=BASE, tracking=TARGET, paths=diff(), enabled=True, warning="",
                            change_id=0, dirty=False, busy=False, running=True, sessions=0,
                            party=False, orders=0, invites=0, live=False, game="no-game", mode="day", camera=True, status="healthy",
                            error=None, failure=False, accept=True, bar=True, deployed=0, receipts=receipts)

    def transition(base, target, phase, reason=None):
        assert (base, target) == (BASE, TARGET)
        receipts.append((phase, reason))
        return phase != state.accept

    def read(*argv, **kw):
        if argv[0] == "/usr/bin/systemctl":
            if "is-active" in argv:
                return "active"
            return "ActiveState=active\nInvocationID=" + state.sha[:32]
        if argv[0] == "/usr/bin/journalctl":
            assert "--output-fields=PRIORITY" in argv
            return state.warning
        if argv[0] == "/usr/bin/systemd-inhibit":
            return "Night Mail" if state.busy else ""
        if argv[0] in ("git", "/usr/bin/git"):
            if argv[1] == "diff":
                if "--unified=0" in argv:
                    assert "--no-textconv" in argv and "--no-ext-diff" in argv
                    return "@@ -1 +1 @@\n-old\n+" + getattr(state, "edit", "new")
                assert "--no-renames" in argv and "--raw" in argv
                return state.paths
            return {"remote": "https://github.com/agatte/home-hub.git",
                    "rev-parse": "origin/master", "merge-base": "", "fetch": ""}[argv[1]]
        raise AssertionError

    def services(deadline):
        return {n: dict(state="inactive" if n in (worker.AMBIENT, worker.TRAVEL)
                        or (n == worker.GUEST and not state.running) else "active",
                        run_id="a" * 32, transition_us=state.change_id)
                for n in worker.ops.SERVICES}

    def get(path, port=8000, expected=200, **kw):
        if port == 8001 and path == "/health":
            return dict(status="healthy")
        if expected != 200:
            return None
        return {
            "/api/automation/camera-sleep": dict(sleeping=False),
            "/api/automation/status": dict(house_state="home", current_mode=state.mode),
            "/api/gameday/state": dict(status=state.game),
            "/api/gameday/viewer-sync": dict(enabled=True, commentary_voice_enabled=True,
                                             commentary_enabled=False, program_time_offset_seconds=0),
            "/internal/status": dict(status="ok", configured=True, active_sessions=state.sessions, active_invites=state.invites),
            "/api/party": dict(active=state.party),
            "/api/status": dict(status="ok", bar_summary=dict(pending_orders=state.orders)),
            "/api/readiness": dict(ready=state.enabled),
            "/health": dict(timestamp=datetime.now(timezone.utc).isoformat(), service="Home Hub",
                            build_sha=state.sha, tasks_stale=[], details={}, status=state.status,
                            tasks=[dict(name="camera", stale=not state.camera)],
                            devices=dict(hue_bridge=True, sonos=True),
                            circuit_breakers={n: dict(state="closed") for n in ("hue", "sonos")},
                            ml=dict(example=dict(status="healthy")), living_room_decision_gate=dict(status="healthy"),
                            gameday_provider=dict(degraded=False, live_summary_required=state.live),
                            sources_untrusted=[] if state.status == "healthy" else ["camera"],
                            sources=[dict(name="camera", trusted=False, manual=False, reason="uncalibrated")]),
            "/api/camera/status": dict(status="ok", configured=True, enabled=True, paused=False,
                                       calibrated=False, yolo_authority_enabled=False),
        }[path]

    def deploy(target, lock):
        assert target == TARGET and lock == (49, 50) and state.deployed == 0
        state.deployed += 1
        if state.error:
            raise state.error
        state.sha = target
        state.change_id += int(state.failure)
        return state.bar

    monkeypatch.setattr(worker, "transition", transition)
    monkeypatch.setattr(worker, "locked", lambda: nullcontext((49, 50)))
    monkeypatch.setattr(worker, "get", get)
    monkeypatch.setattr(worker, "read", read)
    monkeypatch.setattr(worker, "tools", Mock())
    monkeypatch.setattr(worker, "time", SimpleNamespace(time=lambda: 10, monotonic=lambda: 1, sleep=lambda n: None))
    monkeypatch.setattr(worker, "assets", lambda: state.sha if "frontend-svelte/" in state.paths else BASE)
    monkeypatch.setattr(worker, "deploy", deploy)
    monkeypatch.setattr(worker.os.path, "lexists", lambda _: False)
    monkeypatch.setattr(worker.ops, "_services", services)
    monkeypatch.setattr(worker.ops, "_clean", lambda _: not state.dirty)
    monkeypatch.setattr(worker.ops, "_refs", lambda _: dict(
        branch_master=True, checkout=state.sha, marker=state.sha, tracking=state.tracking))
    return state


@pytest.mark.parametrize("running", [False, True])
@pytest.mark.parametrize("status", ["healthy", "degraded"])
@pytest.mark.parametrize("paths", [
    diff(), diff("backend/services/weather_class.py"), diff("backend/services/sonos_service.py"),
    diff("backend/services/camera_reporting.py") + diff("backend/services/camera_constants.py"),
    diff("backend/services/couch_brightness.py") + diff("backend/services/lite_brightness.py"),
    diff("backend/services/gameday_viewer_sync.py") + diff(),
    diff("frontend-svelte/static/night-mail/travels/wheelhouse/main.js")
    + diff("backend/services/night_mail/README.md"),
])
def test_verified_once(host, running, status, paths):
    host.running, host.status, host.paths = running, status, paths
    assert worker.run(BASE, TARGET)
    assert host.deployed == 1
    assert host.receipts == [("checking", None), ("deploying", None), ("verified", None)]


@pytest.mark.parametrize("key,value,cause", [
    ("sha", TARGET, "checkout"), ("tracking", "a"*40, "checkout"),
    ("dirty", True, "checkout"), ("sessions", 1, "hold"), ("busy", True, "hold"),
    ("mode", "sleeping", "hold"), ("mode", "gaming", "hold"), ("party", True, "hold"),
    ("orders", 1, "hold"), ("orders", False, "hold"), ("orders", None, "hold"),
    ("invites", 1, "hold"), ("live", True, "health"),
    ("game", "in-progress", "hold"), ("enabled", False, "health"), ("camera", False, "health"),
    ("paths", diff("backend/services/lite_brightness.py") + diff("backend/config.py"), "scope"),
    ("paths", diff("backend/services/sonos_service.py") + diff("backend/release_policy.py"), "scope"),
    ("paths", diff(mode="120000"), "scope"), ("paths", diff(mode="100755"), "scope"),
    ("paths", diff()+diff("scripts/deploy.sh"), "scope"), ("paths", diff("docs/note.md"), "scope"),
])
def test_no_launch_on_hold(host, key, value, cause):
    setattr(host, key, value)
    assert not worker.run(BASE, TARGET)
    assert host.deployed == 0 and host.receipts == [("checking", None), ("blocked", cause)]


@pytest.mark.parametrize("camera,beat,details,ok", [
    (dict(available=False), False, {}, True),
    (dict(available=False), True, {}, False),
    (dict(available=True), False, {}, False),
    ({}, False, {}, False),
    (dict(available=False), False, {"camera_probe_error": "unknown"}, False),
    (dict(available=False, shutdown_unconfirmed=True), False, {}, False),
    (dict(available=False, lite_brightness={}), False, {}, False),
    (dict(available=False, lite_brightness=None), False, {}, False),
    (dict(available=False, lite_brightness={"preference_confirmed": False}), False, {}, False),
    (dict(available=False, lite_brightness={"preference_confirmed": True}), False, {}, True),
])
def test_camera_off_requires_confirmed_shutdown(host, monkeypatch, camera, beat, details, ok):
    original = worker.get

    def get(path, *args, **kwargs):
        data = original(path, *args, **kwargs)
        if args or kwargs:
            return data
        if path == "/api/camera/status":
            data.update(camera, configured=False, enabled=False)
        if path == "/health":
            data.update(details=details, tasks=data["tasks"] if beat else [])
        return data

    monkeypatch.setattr(worker, "get", get)
    assert bool(worker.run(BASE, TARGET)) is ok
    assert host.deployed == int(ok)


@pytest.mark.parametrize("key,value,phase,reason", [
    ("warning", "one warning", "uncertain", "journal"), ("failure", True, "uncertain", "services"),
    ("bar", False, "failed", "deploy"),
])
def test_no_replay(host, key, value, phase, reason):
    setattr(host, key, value)
    assert not worker.run(BASE, TARGET)
    assert host.deployed == 1 and host.receipts[-1] == (phase, reason)


@pytest.mark.parametrize("denied", ["checking", "deploying"])
def test_state_ownership_required(host, denied):
    host.accept = denied
    assert not worker.run(BASE, TARGET)
    assert host.receipts[-1] == (denied, None)
    assert host.deployed == 0


def test_arguments(host):
    for bad in [BASE, "0"*40, "A"*40, "z", TARGET+"\n", "master"]:
        assert not worker.run(BASE, bad)
    assert host.receipts == []


def test_exact_target_and_outcomes(monkeypatch):
    process = MagicMock()
    process.__enter__.return_value = process
    popen = Mock(return_value=process)
    monkeypatch.setattr(worker.subprocess, "Popen", popen)
    for code, message, ok in [(0, b"Deploy complete.\n", True), (1, b"Deploy complete.", False),
                              (0, b"Deployment recorded with warnings", False), (0, b"", False)]:
        process.returncode = code
        process.communicate.return_value = message, None
        assert worker.deploy(TARGET, (21, 22)) is ok
        assert popen.call_args.args[0] == ("./scripts/deploy.sh", "--expected-target", TARGET)
        assert popen.call_args.kwargs["pass_fds"] == (21, 22)
