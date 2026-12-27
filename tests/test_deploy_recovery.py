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
    assert build.index('previous=$(<"$version")') < build.index("npm run build || return 1")
    assert build.index("npm run build") < build.index('current=$(<"$version")')
    assert 'version=build/_app/version.json' in build
    assert '! -s build/index.html' in build
    assert re.search(r'"\$current" == "\$previous".*?return 1', build, re.S)
    positions = [RECOVERY.index(token) for token in (
        'git reset --hard "$target"', "git rev-parse HEAD", '"$restored_head" != "$target"',
        "if ! build_frontend", "if ! systemctl --user restart home-hub.service",
        'poll_health "Backend (post-rollback)"',
    )]
    assert positions == sorted(positions)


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
    assert all(cmd.endswith(" || return 1") for cmd in commands)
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

event() { printf '%s\n' "$*" >&2; }
unexpected() { event "unexpected $*"; exit 92; }
git() {
    case "$*" in
        'diff --name-only --no-renames previous next')
            printf '%s\n' frontend-svelte/src/routes/settings/+page.svelte \
                backend/services/pc_agent/latitude_streaming_detector.py ;;
        'reset --hard previous') event restore; phase=previous ;;
        'rev-parse HEAD')
            if [[ "$fault" == moved ]]; then echo unexpected-head; else echo "$phase"; fi ;;
        *) unexpected git "$@" ;;
    esac
}
grep() {
    local line
    while IFS= read -r line; do
        if [[ "$line" =~ $2 ]]; then return 0; fi
    done
    return 1
}
sed() { while IFS= read -r line; do :; done; }
tail() { sed; }
build_frontend() {
    event "build-$phase"
    [[ "$phase:$fault" != previous:rebuild ]]
}
systemctl() {
    case "$*" in
        '--user restart home-hub.service')
            event "restart-$phase"
            tick=0
            case "$phase:$fault" in
                next:fail | next:rebuild | next:moved | *:both) return 1 ;;
            esac ;;
        '--user status home-hub.service --no-pager') event "status-$phase"; return 3 ;;
        '--user list-unit-files home-hub-latitude-streaming.service --no-pager')
            echo 'home-hub-latitude-streaming.service disabled' ;;
        '--user restart home-hub-latitude-streaming.service') event activate ;;
        '--user try-restart home-hub-latitude-streaming.service') event preserve ;;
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
        next:retry:1) echo 503 ;;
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

    # Exclude checkout synchronization and the real frontend build.
    start = SCRIPT.index("RESTART_BACKEND=0")
    builder = SCRIPT.index("build_frontend() (", start)
    decisions = SCRIPT[start:builder] + SCRIPT[SCRIPT.index("\n)", builder) + 2:]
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
ROLLBACK = "status-next restore build-previous restart-previous"


@pytest.mark.parametrize("fault, code, events", [
    ("retry", 0, f"{FORWARD} poll-next poll-next activate marker-next"),
    ("fail", 1, f"{FORWARD} {ROLLBACK} poll-previous preserve"),
    ("timeout", 1, f"{FORWARD} poll-next poll-next {ROLLBACK} poll-previous preserve"),
    ("moved", 2, f"{FORWARD} status-next restore"),
    ("rebuild", 2, f"{FORWARD} status-next restore build-previous"),
    ("both", 2, f"{FORWARD} {ROLLBACK}"),
    ("unreachable", 2, f"{FORWARD} poll-next poll-next {ROLLBACK} poll-previous poll-previous status-previous"),
])
def test_isolated_recovery_control_flow(fault, code, events):
    result = recovery_fixture(fault)
    assert result.returncode == code, (result.stdout, result.stderr)
    expected = events.split()
    if fault == "moved":
        expected.append("Checkout does not match the rollback target.")
    assert result.stderr.splitlines() == expected
