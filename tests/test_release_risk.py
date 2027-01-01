"""Offline release decisions. Candidate source is data, never imported."""
import pytest

from backend.release_risk import computation_change, feature_fix, reviewed_application, routine
from backend import routine_release_worker as worker

HELPER = "backend/services/future_score.py"
UI = "frontend-svelte/src/lib/Score.svelte"
OLD = "def score(a: int, b: int) -> int:\n    return a + b\n"
NEW = OLD.replace("a + b", "max(a, b)")


def test_future_feature_and_existing_fix():
    assert computation_change(HELPER, "", NEW)
    assert computation_change(HELPER, OLD, NEW)
    assert routine([(HELPER, None, "2"), (UI, "1", "2")], lambda _: NEW, lambda _: ["score"])
    assert not routine([(HELPER, "1", None)], lambda _: OLD, lambda _: ["score"])


@pytest.mark.parametrize("path", [
    "backend/services/automation_engine.py", "backend/services/app_migration.py",
    "backend/services/credential_reader.py", "backend/services/privacy.py",
    "backend/services/pc_agent/score.py", "backend/api/routes/score.py",
    "backend/services/night_mail/score.py", "backend/services/__init__.py",
    "backend/routine_release_worker.py", "scripts/deploy.sh", "backend/config.py",
])
def test_no_privileged_path(path):
    assert not computation_change(path, "", NEW)


@pytest.mark.parametrize("source", [
    "import os\n", "from socket import socket\n", "start()\n", "flag = True\n",
    "@handler\n", "def mutate(a): a[0] = 1\n", "def send(a): a.send()\n",
    "def score(a): return a\n", "def run(a=start()): return a\n",
    "def run(a: start()): return a\n", "def apply(a): return open(a)\n",
    "def read(a): return settings.get(a)\n", "def f(): return 1\nbad syntax\n",
    "def activate(a): return a.__class__\n", "def action(a): del a[0]\n",
])
def test_new_module_with_effect_or_unknown(source):
    assert not computation_change(HELPER, "", source + NEW)


def test_existing_module_may_only_change_calculation():
    surrounding = "import time\ndef clock(): return time.time()\n"
    assert computation_change(HELPER, surrounding + OLD, surrounding + NEW)
    assert not computation_change(HELPER, surrounding + OLD, NEW)
    assert not computation_change(HELPER, OLD, NEW + "start()\n")
    assert not computation_change(HELPER, OLD, NEW.replace("max", "publish"))
    assert not computation_change(HELPER, OLD, NEW * 20000)


@pytest.mark.parametrize("marker", [
    "os.getenv('SETTING')", "import subprocess", "ALTER TABLE things", "DELETE FROM saves",
    "Authorization", "import sqlite3", "process.env", "navigator.serviceWorker",
])
def test_check_existing_grants_on_both_sides(marker):
    for path in (UI, "backend/services/sonos_service.py", "frontend-svelte/static/night-mail/game.js"):
        assert not routine([(path, "1", "2")], None, lambda _: [marker])
        assert not routine([(path, "1", "2")], None, lambda _: [])
        assert not routine([(path, "1", None)], None, lambda _: ["plain"])


def test_untrusted_receivers_are_not_computations():
    for call in ("client.get(url)", "client.replace(url)"):
        source = f"def fetch(client, url): return {call}"
        assert not computation_change(HELPER, "", source)
        assert not feature_fix("backend/services/music_queue.py", OLD, source)


def test_feature_fix_preserves_call_expressions_and_setup():
    path = "backend/services/music_selected_plan.py"
    old = "def rank(row):\n    title = row.get('title')\n    return title or 'Untitled'\n"
    assert feature_fix(path, old, old.replace("Untitled", "Unknown"))
    for edit in (old.replace(".get(", ".send("), old.replace("'title'", "'other'"),
                 old.replace("row):", "row=start()):"), "import os\n" + old,
                 old + "init()\n", old + "    row.delete()\n", old + "    row.enabled = True\n"):
        assert not feature_fix(path, old, edit)
    assert not feature_fix("backend/services/music_security.py", old, old)
    assert not feature_fix("backend/api/routes/music.py", old, old)


def test_worker_reads_literal_diff_and_exact_blobs(monkeypatch):
    oid = "a" * 40
    def git(*args):
        if args[0] == "merge-base":
            return ""
        if "--raw" in args:
            return f":000000 100644 {'0'*40} {oid} A\0{HELPER}\0"
        if args[0] == "cat-file":
            assert args[-1] == oid
            return str(len(NEW)) if args[1] == "-s" else NEW
        assert args[-1] == ":(literal)" + HELPER
        return "--- /dev/null\n+++ b/path\n@@ -0,0 +1,2 @@\n+" + NEW
    monkeypatch.setattr(worker, "git", git)
    assert worker.changes("1"*40, "2"*40) is False  # backend only, no dashboard rebuild


@pytest.mark.parametrize("path", [
    "backend/services/new_feature/summary.py", "backend/api/routes/future.py",
    "backend/services/night_mail/packets.py", "backend/services/music_search.py",
])
def test_reviewed_future_features_only_with_distinct_scope(path):
    entries = [(path, None, "2"), ("tests/test_feature.py", None, "3")]
    source = "def summary(row): return row.title()"
    assert reviewed_application(entries, lambda _: [source], lambda _: source)
    assert not routine(entries, lambda _: source, lambda _: [source])


@pytest.mark.parametrize("protected", [
    "backend/services/pc_agent/game.py", "backend/api/auth.py", "backend/bootstrap.py",
    "backend/api/routes/guest.py", "backend/services/remediation_service.py",
    "backend/services/hue_bridge_roots.py", "backend/services/source_trust.py",
    "backend/release_risk.py", "backend/services/new/.hidden.py", "requirements.txt",
    "backend/api/routine_release.py", "deployment/game.service", "backend/services/new/db.py",
])
def test_review_does_not_override_owner_paths(protected):
    assert not reviewed_application([(UI, "1", "2"), (protected, None, "3")], lambda _: ["pass"], None)


@pytest.mark.parametrize("line", [
    "import subprocess", "DROP TABLE x", "create table if not exists x", "password = value",
    "return getattr(service, action)", "os.getenv('NAME')", "set_cookie()", "exec(code)",
    "router.add_api_route(path, func)", "os.remove(path)", "os.chmod(path, mask)",
])
def test_review_sensitive_lines(line):
    assert not reviewed_application([(HELPER, "1", "2")], lambda _: [line], None)


def test_controller_guards():
    path = "backend/api/routes/new_game.py"
    guarded = '@router.post("/start", dependencies=[Depends(require_direct_owner)])\n'
    public = '@router.post("/start")\n'
    body = "async def start(): return 1\n"

    def allowed(before, after):
        return reviewed_application([(path, "1", "2")], lambda _: after.splitlines(),
                                    {"1": before, "2": after}.__getitem__)

    assert allowed("", guarded + body)
    assert not allowed("", public + body)
    assert not allowed(guarded + body, public + body)
    assert not allowed(guarded + body, guarded.replace("direct_owner", "api_key") + body)
    assert not allowed(guarded + body, "pass")
    assert not allowed("", guarded + body + public + body)
    assert not allowed("", public + "def start(): return _owner(request)\n")
    assert not allowed("", "not valid python!")


def test_backend_only_reviewed_worker(monkeypatch):
    path = "backend/services/future/summary.py"

    def git(*args):
        if args[0] == "merge-base":
            return ""
        if "--raw" in args:
            return f":000000 100644 {'0'*40} {'a'*40} A\0{path}\0"
        return "@@ -0,0 +1 @@\n+def summary(): return 1"

    monkeypatch.setattr(worker, "git", git)
    with pytest.raises(worker.StageError):
        worker.changes("1"*40, "2"*40)
    assert worker.changes("1"*40, "2"*40, reviewed_app=True) is False
