"""No live Git, home directory, manager, credentials or host actions."""
import os
from pathlib import Path
import time

import pytest

from backend import release_state as state
from backend.release_policy import eligible

A, B, C = ("a"*40, "b"*40, "c"*40)
UI = "frontend-svelte/src/lib/components/QuietAtlasNowPlaying.svelte"


@pytest.mark.parametrize("path", [
    "backend/main.py", "backend/release_state.py", "scripts/deploy.sh", ".github/workflows/check.yml",
    "backend/services/pc_agent/ambient_monitor.py", "requirements.txt", "frontend-svelte/package.json",
    "frontend-svelte/src/hooks.server.js", "frontend-svelte/src/x/+server.js", "frontend-svelte/src/../a.js",
    "frontend-svelte/static/file.js", "frontend-svelte/src/.env", "backend/api/auth.py", "migrations/1.py",
])
def test_mixed_scope(path):
    assert not eligible([UI, path])


@pytest.mark.parametrize("path", [
    "backend/api/owner_session.py", "backend/api/routine_release.py", "backend/api/routes/camera.py",
    "backend/services/automation_engine.py", "backend/bootstrap.py", "backend/database.py",
    "backend/api/operations_diagnostics.py", "backend/models.py", "backend/services/camera_migration.py",
    "backend/services/sonos_service.py.bak", "backend/routine_release_worker.py",
    "deployment/home-hub.service", "frontend-svelte/package-lock.json",
])
def test_feature_cannot_carry_protected_changes(path):
    assert not eligible(["backend/services/couch_brightness.py", path])


MAIL = "frontend-svelte/static/night-mail/"
MAIL_DOC = "backend/services/night_mail/README.md"


def test_mail_chapters():
    assert eligible([MAIL + name for name in (
        "travels/index.html", "travels/wheelhouse/main.js", "travels/launch.js",
        "future-chapter/chapterMap.js", "future-chapter/story.css", "game.js",
    )] + [MAIL_DOC, "frontend-svelte/tests/unit/nightMailWheelhouse.test.js"])
    assert not eligible([MAIL_DOC])


@pytest.mark.parametrize("path", [
    MAIL + "post/field-edition.html", MAIL + "travels/save.json", MAIL + "owner-slot.js",
    MAIL + "service-worker.js", MAIL + "sw.js", MAIL + "vendor/game.js",
    MAIL + "travels/wheelhouse/three.module.min.js", MAIL + "travels/../app.js",
    MAIL + "private/game.js", MAIL + "book.mjs", MAIL + "other.html",
    "frontend-svelte/static/night-mail-old/game.js", "frontend-svelte/static/other/game.js",
    "frontend-svelte/devtools/night-mail/pack.mjs", "backend/services/night_mail/importer.py",
])
def test_mail_scope_stays_local_to_reviewed_game_files(path):
    assert not eligible([MAIL + "travels/book.js", path])


def test_routine():
    assert eligible([UI, "docs/file.md", "frontend-svelte/tests/unit/test.js"])
    assert eligible(["backend/services/weather_class.py"])
    assert not eligible([]) and not eligible(["docs/file.md"])


@pytest.fixture
def folder(tmp_path, monkeypatch):
    if os.name != "posix":
        pytest.skip("Latitude lock and mode contract")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    path = tmp_path / ".config" / "home-hub"
    path.mkdir(mode=0o700, parents=True)
    return path


def test_single_writer_and_status(folder):
    now = int(time.time())
    assert state.snapshot() is None
    assert not state.reserve(A, B, "1", str(now-70))
    assert state.reserve(A, B, "1", str(now))
    assert not state.reserve(A, C, "2", str(now+1))
    assert not state.transition(A, B, "deploying")
    assert not state.transition(A, C, "checking")
    assert state.transition(A, B, "checking")
    assert not state.transition(A, B, "checking")
    assert state.transition(A, B, "blocked", reason="hold")
    assert state.snapshot()["reason"] == "hold"
    assert not state.reserve(A, B, "1", str(now))
    assert state.reserve(A, B, "1", str(now+1))
    assert state.transition(A, B, "checking")
    assert state.transition(A, B, "deploying")
    assert state.transition(A, B, "verified")
    assert not state.reserve(A, B, "1", str(now+2))
    assert state.reserve(B, C, "2", str(now+2))


@pytest.mark.parametrize("phase", ["uncertain", "failed"])
def test_interruption_latches(folder, phase):
    now = int(time.time())
    assert state.reserve(A, B, "1", str(now))
    assert state.transition(A, B, "checking")
    assert state.transition(A, B, "deploying")
    assert state.transition(A, B, phase)
    assert not state.reserve(A, C, "3", str(now+1))
    assert not state.transition(A, B, "verified")


def test_malformed_or_busy(folder):
    with state._locked(True):
        assert not state.reserve(A, B, "1", str(int(time.time())))
    path = folder / state._FILE
    path.write_bytes(b"truncated")
    path.chmod(0o600)
    assert state.snapshot() == {"phase":"unknown"}
    assert not state.reserve(A, B, "1", str(int(time.time())))
