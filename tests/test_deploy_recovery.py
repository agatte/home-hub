"""Check the deployment contract with static evidence and a restricted shell fixture."""

import os
import re
import subprocess
from pathlib import Path

import pytest


SCRIPT = (Path(__file__).resolve().parents[1] / "scripts/deploy.sh").read_text(encoding="utf-8")
PLAN, RECOVERY = SCRIPT.split("\nrollback() {", 1)
RECOVERY, AFTER = RECOVERY.split("\n}", 1)


def planned_flags(*paths):
    """Evaluate the script's line-based ERE change gates with synthetic Git output."""
    changes = "\n".join(paths)
    result = set()
    gates = re.findall(r"    if changed '([^']+)'; then\n(.*?)\n    fi", PLAN, re.S)
    for pattern, body in gates:
        if re.search(pattern, changes, re.M):
            result.update(re.findall(r"^        ([A-Z_]+)=1$", body, re.M))
    return result


@pytest.mark.parametrize("path, rebuild", [
    ("src/routes/settings/+page.svelte", True),
    ("src/lib/stores/foo.js", True),
    ("static/icons/foo.png", True),
    ("package.json", True),
    ("package-lock.json", True),
    ("svelte.config.js", True),
    ("vite.config.js", True),
    ("jsconfig.json", True),
    ("vitest.config.js", False),
    ("tests/unit/feature.test.js", False),
    ("devtools/preview/vite.config.js", False),
    ("static-copy/icon.svg", False),
    ("src-notes.md", False),
])
def test_rebuild_inputs(path, rebuild):
    flags = planned_flags("frontend-svelte/" + path)
    assert ("REBUILD_FRONTEND" in flags) is rebuild


def test_first_run_failure_exits_before_timer_or_marker():
    no_recovery = AFTER.index("No prior deploy recorded")
    abort = AFTER.index("exit 1", no_recovery)
    timer = AFTER.index("\n    install_kiosk_recycle_timer")
    assert abort < timer < AFTER.index('> "$MARKER"')
    assert SCRIPT.count('> "$MARKER"') == 1


def test_long_diffs_and_moves_include_both_ends_without_an_early_reader_pipe():
    assert "git diff --name-only --no-renames" in PLAN
    assert 'grep -qE "$1" <<< "$CHANGED"' in PLAN
    assert 'echo "$CHANGED" | grep' not in SCRIPT
    flags = planned_flags(
        '"frontend-svelte/static/caf\\303\\251.png"',
        *(f"docs/archive/page-{i}.md" for i in range(10000)),
        "backend/api/auth.py",
    )
    assert flags == {"REBUILD_FRONTEND", "RESTART_BACKEND", "RESTART_TUNNEL"}


def test_recovery_checks_checkout_and_refreshes_the_bundle_before_restart():
    build = PLAN.split("build_frontend() (")[1].split("\n)")[0]
    assert build.index('previous=$(<"$version")') < build.index("npm run build || return $?")
    assert build.index("npm run build") < build.index('current=$(<"$version")')
    assert 'version=build/_app/version.json' in build
    assert '! -s build/index.html' in build
    assert re.search(r'"\$current" == "\$previous".*?return 1', build, re.S)
    positions = [RECOVERY.index(token) for token in (
        'git reset --hard "$target"', "git rev-parse HEAD", '"$restored_head" != "$target"',
        "if ! build_frontend", 'restart_backend "Backend (post-rollback)"',
    )]
    assert positions == sorted(positions)
    restart = PLAN.split("restart_backend() {")[1].split("\n}")[0]
    assert restart.index("systemctl --user restart home-hub.service") < restart.index('poll_health "$label"')


def test_failed_unit_or_desktop_install_cannot_be_hidden_by_daemon_reload():
    assert "INSTALL_HOST_CONTROL" in planned_flags("deployment/home-hub-ambient.service")
    installer = AFTER.split("install_host_control() {")[1].split("\n}")[0]
    assert "home-hub-ambient.service" in installer
    assert "install_ambient_unit" not in SCRIPT
    commands = [
        line.strip() for line in installer.splitlines()
        if line.strip().startswith(("mkdir ", "cp ", "chmod ", "systemctl "))
    ]
    assert {cmd.split()[0] for cmd in commands} == {"mkdir", "cp", "chmod", "systemctl"}
    assert any('cp "deployment/$unit"' in cmd for cmd in commands)
    assert any("cp deployment/home-hub-return.desktop" in cmd for cmd in commands)
    assert all(cmd.endswith(" || return $?") for cmd in commands)
    assert re.search(r"if ! install_host_control; then.*?return 1", RECOVERY, re.S)


# No Git checkout, deploy entry point or executable mocks. The restricted shell
# has no external commands, no startup files and cannot write a marker. Exercise
# the real change gates, restart, poll and rollback branches against builtins.
MOCKS = r"""
set -euo pipefail
shopt -q restricted_shell && [[ "$PATH" == /dev/null ]] || exit 90
for name in git systemctl curl npm sleep grep; do
    if command -v "$name"; then exit 91; fi
done
LAST_DEPLOYED=previous
NEW_HEAD=next
phase=next
fault=$1
if [[ "$fault" == first-fail ]]; then LAST_DEPLOYED=""; fi
if [[ "$fault" == marker-match ]]; then LAST_DEPLOYED="$NEW_HEAD"; fi

event() { printf 'EVENT %s\n' "$*" >&2; }
unexpected() { event "unexpected $*"; exit 92; }
git() {
    case "$*" in
        'diff --name-only --no-renames previous next')
            case "$fault" in
                docs) echo docs/README.md ;;
                diff-fail) return 17 ;;
                mkdir-fail) echo deployment/home-hub-ambient.service ;;
                rollback-deps) printf '%s\n' requirements.txt frontend-svelte/package.json ;;
                guest-*) echo backend/api/guest_gateway.py ;;
                tunnel-*) echo backend/api/tunnel_proxy.py ;;
                ambient-*) echo backend/services/pc_agent/ambient_monitor.py ;;
                *) printf '%s\n' frontend-svelte/src/routes/settings/+page.svelte \
                    backend/services/pc_agent/latitude_streaming_detector.py ;;
            esac ;;
        'reset --hard previous') event restore; phase=previous ;;
        'rev-parse HEAD')
            if [[ "$fault" == moved ]]; then echo unexpected-head; else echo "$phase"; fi ;;
        *) unexpected git "$@" ;;
    esac
}
grep() {
    local line
    case "$fault:$1" in
        search-error:-qE | unit-search-error:-qF) return 2 ;;
        build-search-error:-qE) if [[ "$2" == *"svelte|vite"* ]]; then return 2; fi ;;
        rollback-deps:-qE) if [[ "$phase" == previous ]]; then return 2; fi ;;
    esac
    while IFS= read -r line; do
        if [[ "$line" =~ $2 ]]; then return 0; fi
    done
    return 1
}
sed() { while IFS= read -r line; do :; done; }
tail() { while IFS= read -r line; do echo "$line"; done; }
cd() { [[ "$*" == frontend-svelte ]] || unexpected cd "$@"; }
npm() {
    [[ "$*" == "run build" ]] || unexpected npm "$@"
    event npm-build
    if [[ "$fault" == npm-fail ]]; then return 17; fi
}
mkdir() { event mkdir; return 17; }
build_frontend() {
    event "build-$phase"
    [[ "$phase:$fault" != previous:rebuild && "$fault" != buildfail ]]
}
systemctl() {
    case "$*" in
        '--user restart home-hub.service')
            event "restart-$phase"
            tick=0
            case "$phase:$fault" in
                next:fail | next:first-fail | next:rebuild | next:moved | next:rollback-* | *:both) return 1 ;;
            esac ;;
        '--user status home-hub.service --no-pager') echo private-journal-content; return 3 ;;
        '--user list-unit-files home-hub-'*'.service --no-pager')
            case "$fault" in
                inventory) return 1 ;;
                missing) echo '0 unit files listed.' ;;
                *) echo "$3 disabled" ;;
            esac ;;
        '--user is-active home-hub-guest-gateway.service')
            case "$fault" in
                guest-inactive) echo inactive; return 3 ;;
                guest-failed) echo failed; return 3 ;;
                guest-unknown) return 1 ;;
                *) echo active ;;
            esac ;;
        '--user restart home-hub-'*'.service')
            event activate
            if [[ "$fault" == *-restart ]]; then return 1; fi ;;
        '--user try-restart home-hub-'*'.service')
            event preserve
            if [[ "$fault" == *-preserve ]]; then return 1; fi ;;
        *) unexpected systemctl "$@" ;;
    esac
}
sleep() {
    tick=$((tick + 1))
    if (( tick == 3 )); then SECONDS=$((SECONDS + 30)); fi
}
curl() {
    [[ "$3" -gt 0 && "$3" -le 20 && "$*" == "-s --connect-timeout $3 --max-time $3 --output /dev/null --write-out %{http_code} http://localhost:8000/health" ]] ||
        unexpected curl "$@"
    event "poll-$phase"
    case "$phase:$fault:$tick" in
        next:retry:1 | next:http:* | previous:rollback-http:*) echo 503 ;;
        next:refused:*) return 7 ;;
        next:timeout:* | *:unreachable:*) return 28 ;;
        *) echo 204 ;;
    esac
}
"""


def recovery_fixture(fault):
    if os.name == "nt":
        # The top-level Git Bash launcher repopulates PATH. Use Bash itself.
        roots = [Path("C:/Tools/Git"), Path(os.environ["ProgramFiles"]) / "Git"]
        bash = next((p for root in roots if (p := root / "usr/bin/bash.exe").is_file()), None)
        if not bash:
            pytest.skip("Git Bash unavailable. Linux CI runs the shell checks.")
    else:
        bash = Path("/bin/bash")

    # Exclude checkout synchronization and marker reads.
    start = SCRIPT.index('if [[ -n "$LAST_DEPLOYED" && "$LAST_DEPLOYED" == "$NEW_HEAD" ]]')
    decisions = SCRIPT[start:]
    if fault in {"npm-fail", "stale-build"}:
        # Keep the real helper. This test source stands in for two immutable,
        # nonempty build artifacts. Neither cd nor npm touches the filesystem.
        decisions = decisions.replace("build/_app/version.json", Path(__file__).name)
        decisions = decisions.replace("build/index.html", Path(__file__).name)
    else:
        builder = decisions.index("build_frontend() (")
        decisions = decisions[:builder] + decisions[decisions.index("\n)", builder) + 2:]
    if fault in {"first-fail", "rollback-deps"}:
        # Simulate installation only. Keep the real forward and rollback gates.
        decisions = decisions.replace("./venv/bin/pip install -r requirements.txt", "event pip-$phase")
        decisions = decisions.replace("(cd frontend-svelte && npm install)", "event npm-$phase")
    if fault == "first-fail":
        decisions = decisions.replace("\n    install_host_control ", "\n    event host-control ")
    marker = 'echo "$NEW_HEAD" > "$MARKER"'
    assert decisions.count(marker) == 1
    decisions = decisions.replace(marker, 'event "marker-$NEW_HEAD"')
    env = {"PATH": "/dev/null", "HOME": "/dev/null"}
    if os.name == "nt":
        env["SystemRoot"] = os.environ["SystemRoot"]
    return subprocess.run(
        [str(bash), "--noprofile", "--norc", "--restricted", "-s", "--", fault],
        input=MOCKS + decisions, env=env, cwd=Path(__file__).parent,
        capture_output=True, encoding="utf8", timeout=5,
    )


FORWARD = "build-next restart-next"
ROLLBACK = "restore build-previous restart-previous"


def events_for(result):
    return [line[6:] for line in result.stderr.splitlines() if line.startswith("EVENT ")]


@pytest.mark.parametrize("fault, code, events", [
    ("retry", 0, f"{FORWARD} poll-next poll-next activate marker-next"),
    ("fail", 1, f"{FORWARD} {ROLLBACK} poll-previous preserve"),
    ("timeout", 1, f"{FORWARD} poll-next poll-next {ROLLBACK} poll-previous preserve"),
    ("moved", 2, f"{FORWARD} restore"),
    ("rebuild", 2, f"{FORWARD} restore build-previous"),
    ("both", 2, f"{FORWARD} {ROLLBACK}"),
    ("unreachable", 2, f"{FORWARD} poll-next poll-next {ROLLBACK} poll-previous poll-previous"),
])
def test_isolated_recovery_control_flow(fault, code, events):
    result = recovery_fixture(fault)
    assert result.returncode == code, (result.stdout, result.stderr)
    assert events_for(result) == events.split()
    assert "private-journal-content" not in result.stdout + result.stderr
    if fault == "moved":
        assert "Checkout does not match the rollback target." in result.stderr
    if fault == "retry":
        assert "Deploy complete" in result.stdout
        assert "HTTP 503" not in result.stdout + result.stderr


@pytest.mark.parametrize("fault, status, detail", [
    ("fail", 1, "home-hub.service restart failed"),
    ("http", 1, "HTTP 503"),
    ("timeout", 1, "timed out (curl 28)"),
    ("refused", 1, "could not connect (curl 7)"),
    ("rollback-http", 2, "Backend (post-rollback) failed /health"),
])
def test_explains_backend_stop_without_printing_journal(fault, status, detail):
    result = recovery_fixture(fault)
    output = result.stdout + result.stderr
    assert result.returncode == status
    assert detail in output
    assert "private-journal-content" not in output
    if fault != "fail":
        assert "20 seconds" in output
    if fault == "rollback-http":
        assert "HTTP 503" in output
    assert "marker-next" not in events_for(result)


def test_first_deploy_backend_failure_has_no_rollback_or_follow_up():
    result = recovery_fixture("first-fail")
    assert result.returncode == 1
    assert events_for(result) == "pip-next npm-next build-next host-control restart-next".split()
    assert "No prior deploy recorded" in result.stdout
    assert "home-hub.service restart failed" in result.stderr


def test_matching_marker_skips_effects_and_does_not_claim_runtime_health():
    result = recovery_fixture("marker-match")
    assert result.returncode == 0
    assert events_for(result) == []
    assert "deployment marker already records next" in result.stdout
    assert "No installs, builds or restarts ran" in result.stdout
    assert "Service health was not checked" in result.stdout
    assert "running services" in result.stdout and "prior warnings" in result.stdout
    assert "Already deployed" not in result.stdout and "Deploy complete" not in result.stdout


def test_rollback_reuses_install_decisions_if_change_search_becomes_unavailable():
    result = recovery_fixture("rollback-deps")
    assert result.returncode == 1
    assert events_for(result) == (
        "pip-next npm-next build-next restart-next restore "
        "pip-previous npm-previous build-previous restart-previous poll-previous"
    ).split()


@pytest.mark.parametrize("fault, status, stage, events", [
    ("diff-fail", 17, "release comparison", ""),
    ("search-error", 2, "changed file selection", ""),
    ("build-search-error", 2, "changed file selection", ""),
    ("npm-fail", 17, "frontend build", "npm-build"),
    ("mkdir-fail", 17, "host-control installation", "mkdir"),
    ("stale-build", 1, "frontend build", "npm-build"),
    ("buildfail", 1, "frontend build", "build-next"),
    ("ambient-preserve", 1, "home-hub-ambient.service", "restart-next poll-next preserve"),
])
def test_stopped_stage_is_distinct_from_recovery(fault, status, stage, events):
    result = recovery_fixture(fault)
    assert result.returncode == status
    assert events_for(result) == events.split()
    assert stage in result.stderr
    assert f"exit {status}" in result.stderr
    assert "rollback was not attempted" in result.stderr
    if fault == "stale-build":
        assert "did not refresh the static dashboard" in result.stderr
    assert "Deploy complete" not in result.stdout


@pytest.mark.parametrize("fault, service, detail", [
    ("stream-restart", "latitude-streaming", "restart failed"),
    ("tunnel-restart", "tunnel", "restart failed"),
    ("guest-restart", "guest-gateway", "restart failed"),
    ("inventory", "latitude-streaming", "could not check installation"),
    ("unit-search-error", "latitude-streaming", "could not search the service list"),
    ("guest-unknown", "guest-gateway", "could not check activity"),
    ("guest-failed", "guest-gateway", "already failed"),
])
def test_best_effort_failure_survives_in_final_result(fault, service, detail):
    result = recovery_fixture(fault)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert events_for(result)[-1] == "marker-next"
    assert detail in output
    assert "Deploy complete" not in output
    assert "with warnings" in result.stdout.splitlines()[-1]
    assert f"home-hub-{service}.service" in result.stdout.splitlines()[-1]
    if fault in {"inventory", "unit-search-error", "guest-unknown", "guest-failed"}:
        assert "activate" not in events_for(result)
        assert "not installed" not in output and "installed but inactive" not in output


@pytest.mark.parametrize("fault", ["docs", "missing", "guest-inactive"])
def test_intentional_skip_does_not_activate_service_or_warn(fault):
    result = recovery_fixture(fault)
    assert result.returncode == 0, result.stderr
    assert "Deploy complete" in result.stdout
    assert "warning" not in (result.stdout + result.stderr).lower()
    assert "activate" not in events_for(result)
    if fault == "docs":
        assert events_for(result) == ["marker-next"]


def test_rollback_reports_failed_best_effort_restart():
    result = recovery_fixture("rollback-preserve")
    assert result.returncode == 1
    assert events_for(result)[-1] == "preserve"
    assert "with warnings" in result.stdout.splitlines()[-1]
    assert "home-hub-latitude-streaming.service" in result.stdout.splitlines()[-1]
