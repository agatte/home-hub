"""One-shot, signed-release worker. No API payloads or raw command output in receipts."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from functools import wraps
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import stat
import shutil
import signal
import subprocess
import sys
import time

from backend import operations_status as ops
from backend.release_risk import reviewed_application, routine
from backend.release_state import transition

ROOT = ops.ROOT
MAIN, GUEST, AMBIENT, TUNNEL, STREAMING, KIOSK, WATCH, TRAVEL = ops.SERVICES


class Stop(Exception):
    """A precondition or verification failed. Never serialize underlying exceptions."""


def require(ok):
    if not ok:
        raise Stop


class StageError(Exception):
    """Expose only a fixed stage label when a check fails."""


def stage(label):
    def decorate(check):
        @wraps(check)
        def evaluate(*args, **kwargs):
            try:
                return check(*args, **kwargs)
            except StageError:
                raise
            except Exception as exc:
                raise StageError(label) from exc
        return evaluate
    return decorate


def read(*argv, timeout=8):
    return subprocess.run(
        argv, cwd=ROOT, timeout=timeout, check=True, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    ).stdout.decode("utf-8").rstrip("\n")


def git(*args):
    return read("git" if os.name == "nt" else "/usr/bin/git", *args)


@contextmanager
def locked():
    import fcntl

    require(ROOT == Path.home() / "home-hub" and ROOT.resolve() == ROOT)
    # Same inode and lock as the private owner paste. Never wait behind another release.
    fd = os.open(ROOT / ".git", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(git("rev-parse", "--absolute-git-dir") == str(ROOT / ".git"))
        require(git("rev-parse", "--show-toplevel") == str(ROOT))
        backup = ROOT / "data/backups"
        require(backup.resolve() == backup)
        lock = os.open(backup / ".backup.lock", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            require(stat.S_ISREG(os.fstat(lock).st_mode))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            require(any(recent_copy(file) for file in backup.glob("home_hub_*.db")))
            yield fd, lock
        finally:
            os.close(lock)
    finally:
        os.close(fd)


def recent_copy(file):
    info = file.lstat()
    return stat.S_ISREG(info.st_mode) and info.st_size > 0 and 0 <= time.time() - info.st_mtime < 26 * 3600


@stage("checkout")
def checkout(expected, tracking=None):
    require(git("remote", "get-url", "--all", "origin").removesuffix(".git") in
            ("git@github.com:agatte/home-hub", "https://github.com/agatte/home-hub"))
    require(git("rev-parse", "--abbrev-ref", "@{u}") == "origin/master")
    deadline = time.monotonic() + 5
    refs = ops._refs(deadline)
    require(refs["branch_master"] is True and refs["checkout"] == refs["marker"] == expected)
    require(refs["tracking"] and (tracking is None or refs["tracking"] == tracking))
    require(ops._clean(deadline) is True)


def _lines(base, target, path):
    diff = git("diff", "--no-renames", "--no-color", "--no-ext-diff", "--no-textconv",
               "--unified=0", base, target, "--", ":(literal)" + path)
    lines = []
    hunk = False
    for line in diff.split("\n"):
        if line.startswith("@@ "):
            hunk = True
        elif hunk and line.startswith(("+", "-")):
            lines.append(line[1:])
    return lines


def _blob(oid):
    require(re.fullmatch("[0-9a-f]{40}", oid))
    require(int(git("cat-file", "-s", oid)) <= 128_000)
    return git("cat-file", "blob", oid)


@stage("scope")
def changes(base, target, *, reviewed_app=False):
    git("merge-base", "--is-ancestor", base, target)
    # NUL boundaries and both modes matter for additions, removals and type changes.
    raw = git("diff", "--raw", "--no-abbrev", "--no-renames", "-z", base, target, "--")
    require(raw.endswith("\0"))
    fields = raw[:-1].split("\0")
    require(len(fields) % 2 == 0)
    paths = fields[1::2]
    entries = []
    for path, header in zip(paths, fields[::2]):
        old, new, old_oid, new_oid, status = header.split()
        entries.append((path, None if status == "A" else old_oid, None if status == "D" else new_oid))
        require((old, new, status) in {
            (":100644", "100644", "M"), (":000000", "100644", "A"), (":100644", "000000", "D")
        })
    def lines(path):
        return _lines(base, target, path)

    if reviewed_app:
        require(reviewed_application(entries, lines, _blob))
    else:
        require(routine(entries, _blob, lines))
    frontend = any(p.startswith(("frontend-svelte/src/", "frontend-svelte/static/")) for p in paths)
    require(frontend or any(p.startswith("backend/") for p in paths))
    return frontend


def get(path, port=8000, expected=200, *, raw=False):
    conn = HTTPConnection("127.0.0.1", port, timeout=4)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        require(response.status == expected)
        if path == "/guest/bar":
            require("microphone=()" in response.getheader("Permissions-Policy", ""))
        if expected != 200:
            return
        data = response.read(2_097_153)
        require(0 < len(data) <= 2_097_152)
        return data if raw else json.loads(data)
    finally:
        conn.close()


@stage("assets")
def assets():
    build = ROOT / "frontend-svelte/build"
    for url, rel in (("/", "index.html"), ("/_app/version.json", "_app/version.json")):
        path = build / rel
        require(path.resolve() == path and path.is_file())
        served = get(url, raw=True)
        require(path.stat().st_size == len(served) and path.read_bytes() == served)
        if url == "/":
            require(get("/guest/bar", raw=True) == served)
            require(get("/quiet-atlas/household", raw=True) == served)
    return served


@stage("services")
def services():
    companions = ops._services(time.monotonic() + 4)
    # The in-process read API intentionally withholds MAIN for a different PID.
    companions.pop(MAIN)
    for unit, row in companions.items():
        require(row["state"] in ("active", "inactive"))
        if row["state"] == "active" and unit.endswith(".service"):
            require(row["run_id"])
    require(companions[WATCH]["state"] == "active")
    require(companions[TRAVEL]["state"] == companions[AMBIENT]["state"] == "inactive")
    main = read("/usr/bin/systemctl", "--user", "show", MAIN,
                "--property=ActiveState,InvocationID", "--no-pager")
    fields = dict(line.split("=", 1) for line in main.splitlines())
    key = fields["InvocationID"]
    require(fields["ActiveState"] == "active" and re.fullmatch("[0-9a-f]{32}", key) and int(key, 16))
    return key, companions


@stage("hold")
def holds(others):
    for flag in ("travel-mode", "returning-home"):
        require(not os.path.lexists(Path.home() / ".local/state/home-hub" / flag))
    require(get("/api/automation/camera-sleep")["sleeping"] is False)
    status = get("/api/automation/status")
    require(status["house_state"] == "home" and status["current_mode"])
    require(status["current_mode"] not in ("sleeping", "gaming", "gameday", "pregameday"))
    require(status.get("activity") != "gaming")
    require(get("/api/gameday/state")["status"] in ("no-game", "pregame", "final"))
    require("Night Mail" not in read("/usr/bin/systemd-inhibit", "--list", "--no-pager"))
    require(read("/usr/bin/systemctl", "is-active", "home-bar.service") == "active")
    require(get("/health", 8001)["status"] == "healthy")
    require(get("/api/party", 8001)["active"] is False)
    bar = get("/api/status", 8001)
    orders = bar["bar_summary"]["pending_orders"]
    require(bar["status"] == "ok" and type(orders) is int and orders == 0)
    if others[GUEST]["state"] == "active":
        gateway = get("/internal/status", 8003)
        sessions = gateway["active_sessions"]
        require(gateway["status"] == "ok" and gateway["configured"] is True)
        require(type(sessions) is int and sessions == 0)
        require(type(gateway["active_invites"]) is int and gateway["active_invites"] == 0)
        get("/api/guest/state", 8003, 401)
        get("/api/owner/night-mail", 8003, 404)
    get("/api/night-mail/atlas", expected=403)
    get("/api/music/hosting", expected=401)
    get("/api/diagnostics/operations", expected=403)
    viewer = get("/api/gameday/viewer-sync")
    flags = tuple(viewer[key] for key in ("enabled", "commentary_enabled", "commentary_voice_enabled"))
    offset = viewer["program_time_offset_seconds"]
    require(all(type(flag) is bool for flag in flags) and type(offset) in (int, float))
    return flags, offset


@stage("health")
def health(expected, baseline=None):
    require(get("/api/readiness")["ready"] is True)
    h = get("/health")
    observed = datetime.fromisoformat(h["timestamp"])
    require(-5 <= (datetime.now(timezone.utc) - observed).total_seconds() <= 30)
    require(h["service"] == "Home Hub" and h["build_sha"] == expected)
    require(h["tasks_stale"] == [] and h["details"] == {})
    require(h["devices"]["hue_bridge"] is True and h["devices"]["sonos"] is True)
    require(all(h["circuit_breakers"][key]["state"] == "closed" for key in ("hue", "sonos")))
    require(not any(b["state"] == "open" for b in h["circuit_breakers"].values()))
    require(h["ml"] and all(m["status"] != "unhealthy" for m in h["ml"].values()))
    require(h["living_room_decision_gate"]["status"] == "healthy")
    require(h["gameday_provider"]["degraded"] is False)
    require(h["gameday_provider"]["live_summary_required"] is False)
    cam = get("/api/camera/status")
    enabled = cam["configured"]
    require(cam["status"] == "ok" and type(enabled) is bool and cam["enabled"] is enabled)
    require(cam.get("calibrating") is not True)
    require(cam.get("shutdown_unconfirmed", False) is False)
    if "lite_brightness" in cam:
        lite = cam["lite_brightness"]
        require(isinstance(lite, dict) and lite.get("preference_confirmed") is True)
    if not enabled:
        require(cam.get("available") is False and isinstance(h["tasks"], list))
        require(all(t["name"] != "camera" for t in h["tasks"]))
    calibrated, detector, warning = False, False, None
    if enabled:
        require(cam.get("available") is not False and cam["paused"] is False)
        require(any(t["name"] == "camera" and t["stale"] is False for t in h["tasks"]))
        calibrated, detector = cam["calibrated"], cam["yolo_authority_enabled"]
        require(type(calibrated) is bool and type(detector) is bool)
        if detector:
            require(cam["yolo_authority_ready"] is True and cam["yolo_authority_init_error"] is None)
    if h["status"] == "degraded":
        require(enabled and h["sources_untrusted"] == ["camera"])
        bad, = (s for s in h["sources"] if s["trusted"] is not True)
        require(bad["name"] == "camera" and bad["trusted"] is False and bad["manual"] is False)
        warning = bad["reason"]
        require(warning in ("uncalibrated", "lux_implausible", "lux_variance_collapse"))
    else:
        require(h["status"] == "healthy" and h["sources_untrusted"] == [])
    if baseline is not None:
        require((enabled, detector) == baseline[:2] and (not baseline[2] or calibrated))
        require(warning is None or warning == baseline[3])
    return enabled, detector, calibrated, warning


@stage("journal")
def warnings(start, invocation):
    # Ask only for the presence of a warning in each window, never a message.
    cmd = ("/usr/bin/journalctl", "--user", "--no-pager", "-q", "-p", "warning",
           "--output=json", "--output-fields=PRIORITY", "--lines=1")
    units = [arg for unit in ops.SERVICES for arg in ("-u", unit)]
    require(not read(*cmd, "--since", start, *units))
    require(not read(*cmd, "_SYSTEMD_INVOCATION_ID=" + invocation))


@stage("deploy")
def deploy(target, lock):
    # Keep the checkout lock through the deployment subprocess even on interruption.
    with subprocess.Popen(("./scripts/deploy.sh", "--expected-target", target), cwd=ROOT,
                          pass_fds=lock, start_new_session=True, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
        try:
            out, _ = process.communicate(timeout=600)
        except BaseException:
            os.killpg(process.pid, signal.SIGKILL)
            raise
        return (process.returncode == 0 and out.rstrip().endswith(b"Deploy complete.")
                and b"Deployment recorded with warnings" not in out)


def verify(target, prior, previous, version, rebuild, game, start):
    checkout(target, target)
    current, others = services()
    if current == prior[0] or others != prior[1]:
        raise StageError("services")
    deadline = time.monotonic() + 90
    while True:
        try:
            health(target, previous)
            if previous[0]:
                time.sleep(5)
                health(target, previous)
            break
        except StageError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(3)
    if (assets() != version) != rebuild:
        raise StageError("assets")
    if holds(others) != game:
        raise StageError("hold")
    warnings(start, current)
    checkout(target, target)
    if services() != (current, others):
        raise StageError("services")


@stage("dependencies")
def tools(*names):
    for name in names:
        require(shutil.which(name))
    require(os.access(ROOT / "scripts/deploy.sh", os.X_OK))


@stage("fetch")
def fetch():
    read("/usr/bin/git", "fetch", "origin", "master", timeout=45)


def run(base, target, *, reviewed_app=False):
    if not (ops._sha(base) and ops._sha(target) and base != target):
        return False
    if not transition(base, target, "checking"):
        return False
    outcome = "blocked"
    try:
        with locked() as lock:
            start = "@" + str(int(time.time()))
            checkout(base)
            prior = services()
            game = holds(prior[1])
            initial = health(base)
            version = assets()
            tools("git", "curl", "journalctl")
            fetch()
            checkout(base, target)
            rebuild = changes(base, target, reviewed_app=True) if reviewed_app else changes(base, target)
            if rebuild:
                tools("node", "npm")
            health(base, initial)
            if holds(prior[1]) != game:
                raise StageError("hold")
            if services() != prior:
                raise StageError("services")
            checkout(base, target)
            if not transition(base, target, "deploying"):
                return False
            outcome = "uncertain"
            if not deploy(target, lock):
                outcome = "failed"
                raise StageError("deploy")
            verify(target, prior, initial, version, rebuild, game, start)
            return transition(base, target, "verified")
    except Exception as exc:
        reason = exc.args[0] if isinstance(exc, StageError) else "lock"
        transition(base, target, outcome, reason=reason)
        return False


if __name__ == "__main__":
    # Local scope rehearsal never contacts the service or reserves a release.
    args = sys.argv[1:]
    check = args[:1] == ["--check-only"]
    if check:
        args = args[1:]
    reviewed = args[:1] == ["--reviewed-app"]
    if reviewed:
        args = args[1:]
    if len(args) != 2 or not all(ops._sha(s) for s in args):
        sys.exit(2)
    if check:
        try:
            changes(*args, reviewed_app=reviewed)
        except StageError:
            print("STOP scope or local evidence requires review")
            sys.exit(1)
        print("Scope passed. Check actual effects, independent review, CI and live state separately.")
        sys.exit(0)
    if sys.platform != "linux":
        sys.exit(2)
    os.environ["PATH"] = "/usr/local/bin:/usr/bin:/bin"
    os.environ["GIT_TERMINAL_PROMPT"] = "0"
    os.environ["XDG_RUNTIME_DIR"] = f"/run/user/{os.getuid()}"
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=" + os.environ["XDG_RUNTIME_DIR"] + "/bus"
    sys.exit(0 if run(*args, reviewed_app=reviewed) else 1)
