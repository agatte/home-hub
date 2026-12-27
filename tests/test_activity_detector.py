"""Tests for ``backend.services.pc_agent.activity_detector``.

Covers the two flap-suppression layers that previously let
``watching ↔ working`` cycle the kitchen lights at night and let an
abandoned ``leagueclient.exe`` launcher lock mode to ``gaming``:

1. ``_classify`` gaming gate — a game process is context only; foreground
   game evidence is required and ordinary dwell preserves brief alt-tabs.
2. ``_dwell_threshold`` — symmetric 5-min stickiness at night for the
   ``watching ↔ working`` pair so quick alt-tabs can't churn modes.
"""
from __future__ import annotations

from datetime import datetime
from unittest.mock import patch

import pytest
import psutil

from backend.services.pc_agent import activity_detector
from backend.services.pc_agent.activity_detector import (
    ActivityDetector,
    DWELL_DEFAULT,
    DWELL_ENTER_WATCHING_PLAYBACK,
    DWELL_LEAVE_WATCHING_DAY,
    DWELL_LEAVE_WATCHING_NIGHT,
    DWELL_LEAVE_WORKING_NIGHT,
    WATCHING_PAUSE_GRACE_SECONDS,
)
from backend.services.pc_agent.game_list import (
    GAME_PROCESSES,
    _steam_game_processes_from_library,
)
from backend.services.pc_agent.trusted_input import TrustedInputSnapshot

DETECTOR_DATETIME = "backend.services.pc_agent.activity_detector.datetime"


def test_standalone_claim_never_takes_over_an_existing_pid():
    with patch.object(activity_detector, "PID_FILE") as lock, patch.object(
        activity_detector, "psutil"
    ) as processes:
        lock.open.side_effect = FileExistsError
        with pytest.raises(SystemExit, match="already exists"):
            activity_detector.acquire_pid_lock()
        lock.open.assert_called_once_with("x", encoding="ascii")
        lock.unlink.assert_not_called()
        assert not processes.mock_calls


def test_standalone_claim_does_not_scan_for_orphans():
    with patch.object(activity_detector, "PID_FILE") as lock, patch.object(
        activity_detector, "psutil"
    ) as processes, patch.object(activity_detector.os, "getpid", return_value=123):
        activity_detector.acquire_pid_lock()
        lock.open.return_value.__enter__.return_value.write.assert_called_once_with("123")
        assert not processes.mock_calls


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_detector(
    *,
    processes: set[str],
    fg_proc: str | None,
    fg_title: str = "",
    idle_seconds: int = 0,
    browser_playback_status: str = "unavailable",
) -> ActivityDetector:
    """Build a detector with environment fakes patched in."""
    d = ActivityDetector()
    d._get_running_process_names = lambda: processes  # type: ignore[method-assign]
    d._get_foreground_window = lambda: (fg_proc, fg_title)  # type: ignore[method-assign]
    d._get_foreground_process_identity = lambda: (  # type: ignore[method-assign]
        fg_proc,
        fg_title,
        None,
    )
    d._get_idle_seconds = lambda: idle_seconds  # type: ignore[method-assign]
    d._is_sleep_window = lambda: False  # type: ignore[method-assign]
    d._browser_playback_status = (  # type: ignore[method-assign]
        lambda _proc, _title: browser_playback_status
    )
    return d



# ---------------------------------------------------------------------------
# Sleep auto-pause — only foreground media counts as intent
# ---------------------------------------------------------------------------


class TestSleepAutoPauseGate:
    """Background browser/media must not receive the global media key."""

    def _sleep_window_detector(
        self,
        *,
        processes: set[str],
        fg_proc: str | None,
        fg_title: str = "",
    ) -> tuple[ActivityDetector, dict[str, int]]:
        d = _make_detector(
            processes=processes,
            fg_proc=fg_proc,
            fg_title=fg_title,
            idle_seconds=901,
        )
        d._is_sleep_window = lambda: True  # type: ignore[method-assign]
        calls = {"pause": 0}

        def fake_pause() -> None:
            calls["pause"] += 1

        d._pause_media = fake_pause  # type: ignore[method-assign]
        return d, calls

    def test_firefox_non_media_selected_tab_does_not_pause(self):
        d, calls = self._sleep_window_detector(
            processes={"firefox.exe"},
            fg_proc="firefox.exe",
            fg_title="GitHub - Mozilla Firefox",
        )

        assert d._classify() == "idle"
        assert calls["pause"] == 0

    def test_firefox_youtube_selected_tab_pauses(self):
        d, calls = self._sleep_window_detector(
            processes={"firefox.exe"},
            fg_proc="firefox.exe",
            fg_title="Lo-fi video - YouTube - Mozilla Firefox",
        )
        d._browser_playback_status = lambda _proc, _title: "playing"  # type: ignore[method-assign]

        assert d._classify() == "sleeping"
        assert calls["pause"] == 1

    def test_paused_firefox_youtube_does_not_toggle_media(self):
        d, calls = self._sleep_window_detector(
            processes={"firefox.exe"},
            fg_proc="firefox.exe",
            fg_title="Lo-fi video - YouTube - Mozilla Firefox",
        )
        d._browser_playback_status = lambda _proc, _title: "paused"  # type: ignore[method-assign]

        assert d._classify() == "idle"
        assert calls["pause"] == 0

    def test_background_media_player_does_not_pause(self):
        d, calls = self._sleep_window_detector(
            processes={"stremio.exe", "code.exe"},
            fg_proc="code.exe",
            fg_title="activity_detector.py - home-hub",
        )

        assert d._classify() == "idle"
        assert calls["pause"] == 0

    def test_foreground_media_player_pauses(self):
        d, calls = self._sleep_window_detector(
            processes={"stremio.exe"},
            fg_proc="stremio.exe",
        )

        assert d._classify() == "sleeping"
        assert calls["pause"] == 1


# ---------------------------------------------------------------------------
# Working intent — foreground work only, except existing late-night browser
# ---------------------------------------------------------------------------


class TestBrowserPlaybackIntent:
    def test_matching_playing_session_establishes_and_graces_pause(self):
        d = ActivityDetector()
        status = ["playing"]
        d._media_session_probe.browser_playback_status = (  # type: ignore[method-assign]
            lambda _proc, _title: status[0]
        )

        with patch(
            "backend.services.pc_agent.activity_detector.time.monotonic",
            return_value=100.0,
        ):
            assert d._browser_playback_status(
                "firefox.exe",
                "A video - YouTube - Mozilla Firefox",
            ) == "playing"

        status[0] = "paused"
        with patch(
            "backend.services.pc_agent.activity_detector.time.monotonic",
            return_value=150.0,
        ):
            assert d._browser_playback_status(
                "firefox.exe",
                "A video - YouTube - Mozilla Firefox",
            ) == "pause_grace"

    def test_pause_grace_survives_video_title_change_in_same_browser(self):
        d = ActivityDetector()
        status = ["playing"]
        d._media_session_probe.browser_playback_status = (  # type: ignore[method-assign]
            lambda _proc, _title: status[0]
        )
        with patch(
            "backend.services.pc_agent.activity_detector.time.monotonic",
            return_value=100.0,
        ):
            assert d._browser_playback_status(
                "firefox.exe", "Video A - YouTube - Mozilla Firefox"
            ) == "playing"
        status[0] = "paused"
        with patch(
            "backend.services.pc_agent.activity_detector.time.monotonic",
            return_value=120.0,
        ):
            assert d._browser_playback_status(
                "firefox.exe", "Video B - YouTube - Mozilla Firefox"
            ) == "pause_grace"

    def test_pause_grace_does_not_transfer_between_browsers(self):
        d = ActivityDetector()
        status = ["playing"]
        d._media_session_probe.browser_playback_status = (  # type: ignore[method-assign]
            lambda _proc, _title: status[0]
        )
        with patch(
            "backend.services.pc_agent.activity_detector.time.monotonic",
            return_value=100.0,
        ):
            assert d._browser_playback_status(
                "firefox.exe", "Video A - YouTube - Mozilla Firefox"
            ) == "playing"
        status[0] = "paused"
        with patch(
            "backend.services.pc_agent.activity_detector.time.monotonic",
            return_value=120.0,
        ):
            assert d._browser_playback_status(
                "chrome.exe", "Video B - YouTube - Google Chrome"
            ) == "paused"

    def test_pause_grace_expires_after_bounded_window(self):
        d = ActivityDetector()
        status = ["playing"]
        d._media_session_probe.browser_playback_status = (  # type: ignore[method-assign]
            lambda _proc, _title: status[0]
        )
        with patch(
            "backend.services.pc_agent.activity_detector.time.monotonic",
            return_value=100.0,
        ):
            d._browser_playback_status(
                "firefox.exe", "Video - YouTube - Mozilla Firefox"
            )
        status[0] = "paused"
        with patch(
            "backend.services.pc_agent.activity_detector.time.monotonic",
            return_value=100.0 + WATCHING_PAUSE_GRACE_SECONDS + 1.0,
        ):
            assert d._browser_playback_status(
                "firefox.exe", "Video - YouTube - Mozilla Firefox"
            ) == "paused"

    def test_cold_paused_session_does_not_establish_watching(self):
        d = ActivityDetector()
        d._media_session_probe.browser_playback_status = (  # type: ignore[method-assign]
            lambda _proc, _title: "paused"
        )

        assert d._browser_playback_status(
            "firefox.exe",
            "A video - YouTube - Mozilla Firefox",
        ) == "paused"

    def test_probe_abstention_does_not_establish_watching(self):
        d = ActivityDetector()
        d._media_session_probe.browser_playback_status = (  # type: ignore[method-assign]
            lambda _proc, _title: "unmatched"
        )

        assert d._browser_playback_status(
            "firefox.exe",
            "Current video - YouTube - Mozilla Firefox",
        ) == "unmatched"


class TestForegroundWorkIntent:
    """Background developer tools cannot assert active work intent."""

    @pytest.mark.parametrize(
        ("processes", "fg_proc"),
        [
            ({"firefox.exe", "windowsterminal.exe"}, "firefox.exe"),
            ({"explorer.exe", "code.exe"}, "explorer.exe"),
            ({"lockapp.exe", "powershell.exe"}, "lockapp.exe"),
        ],
    )
    def test_background_work_processes_fall_back_to_idle(
        self, processes, fg_proc,
    ):
        d = _make_detector(processes=processes, fg_proc=fg_proc)

        with patch(DETECTOR_DATETIME) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 8, 10, 15, 0)
            assert d._classify() == "idle"

        assert d._last_classification is not None
        assert d._last_classification.candidate_reason == "fallback_idle"

    @pytest.mark.parametrize("fg_proc", ["windowsterminal.exe", "code.exe"])
    def test_foreground_work_process_is_working(self, fg_proc):
        d = _make_detector(processes={fg_proc}, fg_proc=fg_proc)

        assert d._classify() == "working"
        assert d._last_classification is not None
        assert d._last_classification.candidate_reason == "foreground_work"

    def test_foreground_browser_media_beats_background_terminal(self):
        d = _make_detector(
            processes={"firefox.exe", "windowsterminal.exe"},
            fg_proc="firefox.exe",
            fg_title="A video - YouTube - Mozilla Firefox",
            browser_playback_status="playing",
        )

        assert d._classify() == "watching"
        assert d._last_classification is not None
        assert d._last_classification.candidate_reason == "foreground_browser_playing"

    @pytest.mark.parametrize(
        "title",
        [
            "HomeHub - presence repair - Mozilla Firefox",
            "Performance Audit - Home Hub Reorientation Audit - Mozilla Firefox",
            "OSRS Flipping Assistant - selector review - Mozilla Firefox",
            "agatte/home-hub - GitHub - Mozilla Firefox",
        ],
    )
    def test_foreground_project_browser_is_working_during_day(self, title):
        d = _make_detector(
            processes={"firefox.exe", "windowsterminal.exe"},
            fg_proc="firefox.exe",
            fg_title=title,
        )

        with patch(DETECTOR_DATETIME) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 9, 21, 15, 0)
            assert d._classify() == "working"

        assert d._last_classification is not None
        assert d._last_classification.candidate_reason == "foreground_browser_work"

    def test_generic_foreground_browser_stays_idle_during_day(self):
        d = _make_detector(
            processes={"firefox.exe", "windowsterminal.exe"},
            fg_proc="firefox.exe",
            fg_title="Reddit - Mozilla Firefox",
        )

        with patch(DETECTOR_DATETIME) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 9, 21, 15, 0)
            assert d._classify() == "idle"

    def test_established_browser_pause_grace_remains_watching(self):
        d = _make_detector(
            processes={"firefox.exe"},
            fg_proc="firefox.exe",
            fg_title="A video - YouTube - Mozilla Firefox",
            browser_playback_status="pause_grace",
        )

        assert d._classify() == "watching"
        assert d._last_classification is not None
        assert d._last_classification.candidate_reason == "foreground_browser_pause_grace"

    def test_playing_browser_survives_global_input_idle(self):
        d = _make_detector(
            processes={"firefox.exe"},
            fg_proc="firefox.exe",
            fg_title="A video - YouTube - Mozilla Firefox",
            idle_seconds=601,
            browser_playback_status="playing",
        )

        assert d._classify() == "watching"
        assert d._last_classification is not None
        assert d._last_classification.candidate_reason == "foreground_browser_playing"

    def test_stopped_foreground_youtube_is_not_watching(self):
        d = _make_detector(
            processes={"firefox.exe"},
            fg_proc="firefox.exe",
            fg_title="A video - YouTube - Mozilla Firefox",
            browser_playback_status="paused",
        )

        with patch(DETECTOR_DATETIME) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 9, 4, 15, 0)
            assert d._classify() == "idle"

        assert d._last_classification is not None
        assert d._last_classification.candidate_reason == "fallback_idle"
        assert d._last_classification.browser_playback_status == "paused"

    def test_youtube_music_playing_is_not_video_watching(self):
        d = _make_detector(
            processes={"firefox.exe"},
            fg_proc="firefox.exe",
            fg_title="Track - YouTube Music - Mozilla Firefox",
            browser_playback_status="playing",
        )

        with patch(DETECTOR_DATETIME) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 9, 4, 15, 0)
            assert d._classify() == "idle"

    def test_background_stremio_process_does_not_assert_watching(self):
        d = _make_detector(
            processes={"stremio service.exe", "explorer.exe"},
            fg_proc="explorer.exe",
        )

        with patch(DETECTOR_DATETIME) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 9, 4, 15, 0)
            assert d._classify() == "idle"

        assert d._last_classification is not None
        assert d._last_classification.candidate_reason == "fallback_idle"

    def test_late_night_browser_remains_working(self):
        d = _make_detector(processes={"firefox.exe"}, fg_proc="firefox.exe")

        with patch(DETECTOR_DATETIME) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 8, 10, 22, 0)
            assert d._classify() == "working"

        assert d._last_classification is not None
        assert d._last_classification.candidate_reason == "late_night_browser"


# ---------------------------------------------------------------------------
# Gaming gate — leagueclient.exe-style launcher persistence
# ---------------------------------------------------------------------------


class TestGamingGate:
    """Game process running alone must NOT commit gaming."""

    def test_foreground_game_commits_gaming(self):
        d = _make_detector(
            processes={"leagueclient.exe"},
            fg_proc="leagueclient.exe",
            idle_seconds=0,
        )
        assert d._classify() == "gaming"

    def test_runelite_executable_commits_gaming(self):
        d = _make_detector(
            processes={"runelite.exe"},
            fg_proc="runelite.exe",
            idle_seconds=0,
        )
        assert d._classify() == "gaming"

    def test_background_game_browser_input_does_not_renew_gaming(self):
        d = _make_detector(
            processes={"leagueclient.exe", "firefox.exe"},
            fg_proc="firefox.exe",
            idle_seconds=0,
        )
        assert d._classify() != "gaming"
        assert d._last_classification is not None
        assert d._last_classification.gaming_qualification == "background_game_not_foreground"


    def test_background_game_cannot_block_foreground_browser_playback(self):
        d = _make_detector(
            processes={"rustclient.exe", "firefox.exe"},
            fg_proc="firefox.exe",
            fg_title="Video - YouTube - Mozilla Firefox",
            idle_seconds=0,
            browser_playback_status="playing",
        )
        assert d._classify() == "watching"
        assert d._last_classification is not None
        assert d._last_classification.candidate_reason == "foreground_browser_playing"
        assert d._last_classification.gaming_qualification == "background_game_not_foreground"

    def test_detector_dwell_preserves_brief_alt_tab_from_gaming(self):
        d = _make_detector(
            processes={"leagueclient.exe"},
            fg_proc="leagueclient.exe",
            idle_seconds=0,
        )
        assert d.detect() == "gaming"
        assert d._dwell_threshold("gaming", "idle") == DWELL_DEFAULT



    def test_planet_zoo_foreground_commits_gaming(self):
        d = _make_detector(
            processes={"planetzoo.exe"},
            fg_proc="planetzoo.exe",
            idle_seconds=0,
        )
        assert "planetzoo.exe" in GAME_PROCESSES
        assert d._classify() == "gaming"

    def test_red_dead_redemption_2_foreground_commits_gaming(self):
        d = _make_detector(
            processes={"rdr2.exe"},
            fg_proc="rdr2.exe",
            idle_seconds=0,
        )
        assert "rdr2.exe" in GAME_PROCESSES
        assert d._classify() == "gaming"

    def test_discovered_steam_game_commits_gaming(self, monkeypatch):
        monkeypatch.setattr(
            "backend.services.pc_agent.activity_detector.get_game_processes",
            lambda: GAME_PROCESSES | {"futuregame.exe"},
        )
        d = _make_detector(
            processes={"futuregame.exe"},
            fg_proc="futuregame.exe",
            idle_seconds=0,
        )
        assert d._classify() == "gaming"

    def test_unfocused_idle_launcher_does_not_lock_gaming(self):
        # The bug: walked away from PC, leagueclient.exe still in tray.
        # Old behavior locked mode to "gaming". New behavior falls through.
        d = _make_detector(
            processes={"leagueclient.exe"},
            fg_proc=None,
            idle_seconds=240,
        )
        assert d._classify() != "gaming"
        assert d._last_classification is not None
        assert d._last_classification.gaming_qualification == "background_game_not_foreground"

    def test_unfocused_idle_launcher_with_browser_falls_to_working_at_night(self):
        # 9pm+, browser running, launcher in tray, walked away → not gaming.
        # Late-night browser-only path picks "working".
        d = _make_detector(
            processes={"leagueclient.exe", "firefox.exe"},
            fg_proc=None,
            idle_seconds=240,
        )
        with patch(
            "backend.services.pc_agent.activity_detector.datetime"
        ) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 4, 26, 22, 0)
            assert d._classify() == "working"


class TestForegroundRuneLiteJava:
    """Only a foreground Java client with three RuneLite signals is gaming."""

    def _detector(
        self,
        *,
        process_name: str = "java.exe",
        title: str = "RuneLite - Photochalupa",
        processes: set[str] | None = None,
    ) -> ActivityDetector:
        detector = _make_detector(
            processes=processes or {process_name},
            fg_proc=process_name,
            fg_title=title,
        )
        detector._get_foreground_process_identity = lambda: (  # type: ignore[method-assign]
            process_name,
            title,
            1376,
        )
        return detector

    @pytest.mark.parametrize(
        ("process_name", "title", "command_line"),
        [
            (
                "java.exe",
                "RuneLite - Photochalupa",
                r"net.runelite\client-1.12.35.jar --developer-mode --debug",
            ),
            ("javaw.exe", "RuneLite", "net.runelite/client-1.12.35.jar"),
            ("java.exe", "RuneLite – Photochalupa", "net.runelite/client.jar"),
            ("java.exe", "rUnElItE — Photochalupa", "net.runelite/client.jar"),
        ],
    )
    def test_foreground_runelite_java_commits_gaming(
        self, process_name, title, command_line
    ):
        detector = self._detector(process_name=process_name, title=title)
        with patch(
            "backend.services.pc_agent.activity_detector.psutil.Process"
        ) as process:
            process.return_value.cmdline.return_value = command_line.split()
            assert detector._classify() == "gaming"

    def test_runelite_looking_java_without_client_marker_does_not_use_background_work(self):
        detector = self._detector(processes={"java.exe", "code.exe"})
        with patch(
            "backend.services.pc_agent.activity_detector.psutil.Process"
        ) as process:
            process.return_value.cmdline.return_value = ["java", "other-app.jar"]
            assert detector._classify() == "idle"

    def test_runelite_client_marker_with_unrelated_title_is_not_gaming(self):
        detector = self._detector(title="Photochalupa Companion")
        with patch(
            "backend.services.pc_agent.activity_detector.psutil.Process"
        ) as process:
            process.return_value.cmdline.return_value = ["net.runelite/client.jar"]
            assert detector._classify() == "idle"

    @pytest.mark.parametrize(
        "title, command_line",
        [
            ("Gradle Daemon", ["gradle", "daemon"]),
            ("IntelliJ IDEA", ["idea", "jbr"]),
            ("My Java Tool", ["java", "custom-gui.jar"]),
        ],
    )
    def test_non_runelite_java_apps_are_not_gaming(self, title, command_line):
        detector = self._detector(title=title)
        with patch(
            "backend.services.pc_agent.activity_detector.psutil.Process"
        ) as process:
            process.return_value.cmdline.return_value = command_line
            assert detector._classify() == "idle"

    def test_command_line_access_denied_fails_closed(self):
        detector = self._detector()
        with patch(
            "backend.services.pc_agent.activity_detector.psutil.Process"
        ) as process:
            process.return_value.cmdline.side_effect = psutil.AccessDenied(pid=1376)
            assert detector._classify() == "idle"

    def test_background_runelite_java_does_not_renew_gaming_from_browser_input(self):
        detector = _make_detector(
            processes={"java.exe", "firefox.exe"},
            fg_proc="firefox.exe",
            fg_title="Old School RuneScape Wiki - Mozilla Firefox",
            idle_seconds=0,
        )
        detector._find_running_runelite_java_pid = lambda: 1376  # type: ignore[method-assign]

        assert detector._classify() != "gaming"
        assert detector._last_classification is not None
        assert detector._last_classification.matched_game_process == "runelite-java"
        assert detector._last_classification.gaming_qualification == "background_runelite_java_not_foreground"

    def test_background_runelite_java_reason_is_stable_when_idle(self):
        detector = _make_detector(
            processes={"java.exe", "firefox.exe"},
            fg_proc="firefox.exe",
            fg_title="Old School RuneScape Wiki - Mozilla Firefox",
            idle_seconds=240,
        )
        detector._find_running_runelite_java_pid = lambda: 1376  # type: ignore[method-assign]

        assert detector._classify() != "gaming"
        assert detector._last_classification is not None
        assert detector._last_classification.gaming_qualification == "background_runelite_java_not_foreground"

    def test_background_unverified_java_does_not_promote_gaming(self):
        detector = _make_detector(
            processes={"java.exe", "firefox.exe"},
            fg_proc="firefox.exe",
            fg_title="GitHub - Mozilla Firefox",
            idle_seconds=0,
        )
        detector._find_running_runelite_java_pid = lambda: None  # type: ignore[method-assign]

        assert detector._classify() != "gaming"
        assert detector._last_classification is not None
        assert detector._last_classification.matched_game_process is None
        assert detector._last_classification.gaming_qualification is None


class TestRunningRuneLiteJavaIdentity:
    """Background Java qualification requires RuneLite's classpath marker."""

    class _Proc:
        def __init__(self, pid: int, name: str, command_line):
            self.info = {"pid": pid, "name": name}
            self._command_line = command_line

        def cmdline(self):
            if isinstance(self._command_line, BaseException):
                raise self._command_line
            return self._command_line

    def test_finds_runelite_among_multiple_java_processes(self):
        detector = ActivityDetector()
        processes = [
            self._Proc(100, "java.exe", ["java", "org.gradle.launcher.daemon.bootstrap.GradleDaemon"]),
            self._Proc(200, "javaw.exe", [r"C:\Java\bin\javaw.exe", r"net.runelite\client\1.12.35\client-1.12.35.jar"]),
            self._Proc(300, "java.exe", ["java", "custom-tool.jar"]),
        ]
        with patch(
            "backend.services.pc_agent.activity_detector.psutil.process_iter",
            return_value=iter(processes),
        ):
            assert detector._find_running_runelite_java_pid() == 200

    def test_gradle_and_unrelated_java_do_not_qualify(self):
        detector = ActivityDetector()
        processes = [
            self._Proc(100, "java.exe", ["java", "org.gradle.launcher.daemon.bootstrap.GradleDaemon"]),
            self._Proc(300, "javaw.exe", ["javaw", "custom-tool.jar"]),
        ]
        with patch(
            "backend.services.pc_agent.activity_detector.psutil.process_iter",
            return_value=iter(processes),
        ):
            assert detector._find_running_runelite_java_pid() is None

    def test_access_denied_java_fails_closed(self):
        detector = ActivityDetector()
        processes = [
            self._Proc(100, "java.exe", psutil.AccessDenied(pid=100)),
        ]
        with patch(
            "backend.services.pc_agent.activity_detector.psutil.process_iter",
            return_value=iter(processes),
        ):
            assert detector._find_running_runelite_java_pid() is None

    def test_non_java_process_with_marker_does_not_qualify(self):
        detector = ActivityDetector()
        processes = [
            self._Proc(400, "python.exe", [r"net.runelite\client\client.jar"]),
        ]
        with patch(
            "backend.services.pc_agent.activity_detector.psutil.process_iter",
            return_value=iter(processes),
        ):
            assert detector._find_running_runelite_java_pid() is None


# ---------------------------------------------------------------------------
# Dwell — watching ↔ working symmetric stickiness at night
# ---------------------------------------------------------------------------


class TestDwellThreshold:
    """Symmetric 5-min stickiness on the watching↔working pair at night."""

    @pytest.fixture
    def detector(self) -> ActivityDetector:
        # _dwell_threshold consults _foreground_is_media() for the new
        # explicit-media bypass. Force it False so the legacy dwell tests
        # exercise the non-media-foreground path (the case the 300s night
        # sticky was added for). Tests that need the bypass path mock it
        # to True explicitly.
        d = ActivityDetector()
        d._foreground_is_media = lambda: False  # type: ignore[method-assign]
        return d

    def test_default_transition_uses_default_dwell(self, detector):
        with patch(DETECTOR_DATETIME) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 4, 26, 15, 0)
            assert detector._dwell_threshold("idle", "working") == DWELL_DEFAULT

    def test_leave_watching_day_is_conservative(self, detector):
        with patch(DETECTOR_DATETIME) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 4, 26, 15, 0)
            assert (
                detector._dwell_threshold("watching", "working")
                == DWELL_LEAVE_WATCHING_DAY
            )

    def test_leave_watching_night_sticky(self, detector):
        with patch(DETECTOR_DATETIME) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 4, 26, 22, 0)
            assert (
                detector._dwell_threshold("watching", "working")
                == DWELL_LEAVE_WATCHING_NIGHT
            )

    def test_leave_working_to_watching_night_sticky(self, detector):
        # The new case: previously 30s, now 300s. Prevents alt-tab to
        # Stremio from flipping mode while genuinely coding at night.
        with patch(DETECTOR_DATETIME) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 4, 26, 22, 0)
            assert (
                detector._dwell_threshold("working", "watching")
                == DWELL_LEAVE_WORKING_NIGHT
            )

    def test_leave_working_to_watching_day_responsive(self, detector):
        # Daytime stays snappy in both directions.
        with patch(DETECTOR_DATETIME) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 4, 26, 15, 0)
            assert (
                detector._dwell_threshold("working", "watching")
                == DWELL_DEFAULT
            )

    def test_leave_working_to_idle_night_uses_default(self, detector):
        # Only the working→watching pairing gets the night sticky bump.
        # Other transitions out of working stay on the default dwell.
        with patch(DETECTOR_DATETIME) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 4, 26, 22, 0)
            assert (
                detector._dwell_threshold("working", "idle") == DWELL_DEFAULT
            )

    def test_default_dwell_is_60_seconds(self):
        # Bumped from 30s → 60s: catches longer alt-tab peeks (e.g. 45s
        # at YouTube, 50s in a terminal mid-video).
        assert DWELL_DEFAULT == 60.0

    def test_foreground_media_uses_fast_verified_playback_entry(self):
        """Strong foreground playback enters faster than uncertain release."""
        d = ActivityDetector()
        d._foreground_is_media = lambda: True  # type: ignore[method-assign]
        with patch(
            "backend.services.pc_agent.activity_detector.datetime"
        ) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 4, 26, 22, 0)
            assert (
                d._dwell_threshold("working", "watching")
                == DWELL_ENTER_WATCHING_PLAYBACK
            )
            assert (
                d._dwell_threshold("idle", "watching")
                == DWELL_ENTER_WATCHING_PLAYBACK
            )
            assert DWELL_ENTER_WATCHING_PLAYBACK < DWELL_LEAVE_WATCHING_DAY

    def test_foreground_media_does_not_bypass_leaving_watching(self):
        """The bypass only fires for transitions INTO watching. Leaving
        watching at night still gets the 300s stickiness — a video tab
        being foregrounded doesn't change the fact that briefly tabbing
        away shouldn't flip lights."""
        d = ActivityDetector()
        d._foreground_is_media = lambda: True  # type: ignore[method-assign]
        with patch(
            "backend.services.pc_agent.activity_detector.datetime"
        ) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 4, 26, 22, 0)
            assert (
                d._dwell_threshold("watching", "working")
                == DWELL_LEAVE_WATCHING_NIGHT
            )


# ---------------------------------------------------------------------------
# Detect — end-to-end hysteresis path with the new dwells
# ---------------------------------------------------------------------------


class TestDetectHysteresis:
    """Wire the dwell logic through ``detect()`` to verify integration."""

    def _patch_time(self, t: float):
        return patch(
            "backend.services.pc_agent.activity_detector.time.monotonic",
            return_value=t,
        )

    def test_45_second_peek_does_not_flip_mode(self):
        """A 45s alt-tab to media is shorter than DWELL_DEFAULT (60s),
        so the committed mode should not change."""
        d = _make_detector(
            processes={"code.exe"},
            fg_proc="code.exe",
            idle_seconds=0,
        )
        with self._patch_time(0.0):
            d.detect()  # First poll commits "working".
        assert d._last_mode == "working"

        # Stremio appears in foreground for 45s.
        d._get_running_process_names = lambda: {  # type: ignore[method-assign]
            "code.exe", "stremio.exe",
        }
        d._get_foreground_window = lambda: (  # type: ignore[method-assign]
            "stremio.exe", "",
        )

        # Patch daytime so we use DWELL_DEFAULT (60s), not the night sticky.
        with patch(
            "backend.services.pc_agent.activity_detector.datetime"
        ) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 4, 26, 15, 0)
            with self._patch_time(45.0):
                committed = d.detect()

        assert committed == "working", (
            f"45s peek should not commit a new mode under 60s default dwell, "
            f"got {committed}"
        )

    def test_daytime_normal_page_interrupt_releases_slowly_and_playback_reacquires_fast(self):
        d = _make_detector(
            processes={"firefox.exe"},
            fg_proc="firefox.exe",
            fg_title="Video - YouTube - Mozilla Firefox",
            browser_playback_status="playing",
        )
        with patch(
            "backend.services.pc_agent.activity_detector.datetime"
        ) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 9, 8, 15, 0)
            with self._patch_time(0.0):
                assert d.detect() == "watching"

            d._get_foreground_window = lambda: (  # type: ignore[method-assign]
                "firefox.exe", "ChatGPT - Mozilla Firefox",
            )
            d._get_foreground_process_identity = lambda: (  # type: ignore[method-assign]
                "firefox.exe", "ChatGPT - Mozilla Firefox", None,
            )
            with self._patch_time(1.0):
                assert d.detect() == "watching"
            with self._patch_time(61.0):
                assert d.detect() == "watching"
            with self._patch_time(92.0):
                assert d.detect() == "watching"
            for t in range(97, 188, 5):
                with self._patch_time(float(t)):
                    result = d.detect()
            assert result == "idle"

            d._get_foreground_window = lambda: (  # type: ignore[method-assign]
                "firefox.exe", "Video - YouTube - Mozilla Firefox",
            )
            d._get_foreground_process_identity = lambda: (  # type: ignore[method-assign]
                "firefox.exe", "Video - YouTube - Mozilla Firefox", None,
            )
            with self._patch_time(188.0):
                assert d.detect() == "idle"
            with self._patch_time(198.0):
                assert d.detect() == "watching"

    @pytest.mark.parametrize("start", ["idle", "working"])
    @pytest.mark.parametrize("interruption", ["tab", "unmatched", "unavailable", "terminal"])
    def test_uncommitted_playback_cannot_borrow_night_working_dwell(
        self, monkeypatch, start, interruption,
    ):
        """A single playback poll followed by work cannot establish Watching."""
        monkeypatch.setattr("backend.services.pc_agent.activity_detector.get_game_processes", set)
        monkeypatch.setenv("HOME_HUB_AGENT_DEVICE", "desktop")
        detector = _make_detector(processes={"firefox.exe", "code.exe"}, fg_proc=None)
        foreground = ("firefox.exe", "Other page")
        playback = "playing"
        idle = 650 if start == "idle" else 52
        monkeypatch.setattr(detector, "_get_foreground_process_identity", lambda: (*foreground, None))
        monkeypatch.setattr(detector, "_get_foreground_window", lambda: foreground)
        monkeypatch.setattr(detector, "_browser_playback_status", lambda *_: playback)
        monkeypatch.setattr(detector, "_get_idle_seconds", lambda: idle)

        def poll(second):
            with self._patch_time(second):
                return detector.detect()

        video = ("firefox.exe", "Video - YouTube - Mozilla Firefox")
        with patch(DETECTOR_DATETIME) as wall:
            wall.now.return_value = datetime(2026, 12, 19, 21, 30)
            assert poll(0) == start
            idle = 52
            foreground = video
            assert poll(5) == start
            assert detector._pending_mode == "watching"

            if interruption == "tab":
                foreground = ("firefox.exe", "Other page")
            elif interruption == "terminal":
                foreground = ("code.exe", "")
            else:
                playback = interruption
            for second in range(10, 70, 5):
                assert poll(second) == start
            assert poll(70) == "working"
            factors = {f["key"]: f["value"] for f in detector.build_factors()}
            assert factors["candidate_mode"] == factors["classified_mode"] == "working"
            assert "pending_mode" not in factors

            # A real return earns the existing ten seconds independently.
            foreground = video
            playback = "playing"
            assert poll(75) == "working"
            assert poll(80) == "working"
            assert poll(85) == "watching"

    def test_watching_sticky_hold_stays_intact_for_terminal_alt_tab(self):
        """The existing night watching hold still absorbs a brief terminal peek."""
        d = _make_detector(
            processes={"stremio.exe", "windowsterminal.exe"},
            fg_proc="stremio.exe",
        )
        with patch(
            "backend.services.pc_agent.activity_detector.datetime"
        ) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 8, 10, 22, 0)
            with self._patch_time(0.0):
                assert d.detect() == "watching"

            d._get_foreground_window = lambda: (  # type: ignore[method-assign]
                "windowsterminal.exe", "",
            )
            d._get_foreground_process_identity = lambda: (  # type: ignore[method-assign]
                "windowsterminal.exe", "", None,
            )
            with self._patch_time(30.0):
                assert d.detect() == "watching"

        assert d._last_classification is not None
        assert d._last_classification.candidate_reason == "foreground_work"


# ---------------------------------------------------------------------------
# Factor payload — source/device context for backend ownership policy
# ---------------------------------------------------------------------------


def test_input_idle_validity_tracks_win32_probe_success(monkeypatch):
    d = ActivityDetector()
    monkeypatch.setattr(d, "_read_last_input", lambda: None)
    assert d._get_idle_seconds() == 0
    assert d._input_idle_valid is False

    monkeypatch.setattr(d, "_read_last_input", lambda: (10_000, 9_000))
    assert d._get_idle_seconds() == 1
    assert d._input_idle_valid is True


class _FakeTrustedInputTracker:
    def __init__(self, snapshot: TrustedInputSnapshot) -> None:
        self._snapshot = snapshot

    def snapshot(self) -> TrustedInputSnapshot:
        return self._snapshot


def test_build_factors_includes_configured_device_role(monkeypatch):
    monkeypatch.setenv("HOME_HUB_AGENT_DEVICE", "latitude")
    d = _make_detector(
        processes={"stremio.exe"},
        fg_proc="stremio.exe",
        idle_seconds=0,
    )
    d._trusted_input_tracker = _FakeTrustedInputTracker(
        TrustedInputSnapshot(2.5, True, "keychron_k10"),
    )

    factors = d.build_factors()

    assert factors[0]["key"] == "device"
    assert factors[0]["value"] == "latitude"
    factor_values = {factor["key"]: factor["value"] for factor in factors}
    assert factor_values["input_idle_valid"] is False
    assert factor_values["trusted_input_idle"] == 2.5
    assert factor_values["trusted_input_valid"] is True
    assert len(factors) <= 15
    assert "foreground_title" not in {factor["key"] for factor in factors}


def test_classifier_factors_capture_candidate_and_pending_dwell():
    d = _make_detector(
        processes={"code.exe"},
        fg_proc="code.exe",
        idle_seconds=12,
    )
    with patch(DETECTOR_DATETIME) as mock_dt:
        mock_dt.now.return_value = datetime(2026, 8, 10, 15, 0)
        with patch(
            "backend.services.pc_agent.activity_detector.time.monotonic", return_value=0.0,
        ):
            assert d.detect() == "working"

        d._get_running_process_names = lambda: {  # type: ignore[method-assign]
            "firefox.exe", "windowsterminal.exe",
        }
        d._get_foreground_window = lambda: (  # type: ignore[method-assign]
            "firefox.exe", "Mozilla Firefox",
        )
        d._get_foreground_process_identity = lambda: (  # type: ignore[method-assign]
            "firefox.exe", "Mozilla Firefox", None,
        )
        with patch(
            "backend.services.pc_agent.activity_detector.time.monotonic", return_value=10.0,
        ):
            assert d.detect() == "working"

    factors = {factor["key"]: factor["value"] for factor in d.build_factors()}
    assert factors["candidate_mode"] == "idle"
    assert factors["classified_mode"] == "working"
    assert factors["candidate_reason"] == "fallback_idle"
    assert factors["foreground"] == "firefox.exe"
    assert factors["foreground_kind"] == "browser"
    assert factors["matched_work_processes"] == ["windowsterminal.exe"]
    assert factors["idle"] == 12
    assert factors["pending_mode"] == "idle"
    assert factors["pending_dwell_age"] == 0.0


def test_watching_factors_expose_playback_reason_without_page_title():
    d = _make_detector(
        processes={"firefox.exe"},
        fg_proc="firefox.exe",
        fg_title="Blue Planet - YouTube - Mozilla Firefox",
        browser_playback_status="playing",
    )

    assert d._classify() == "watching"
    factors = {factor["key"]: factor["value"] for factor in d.build_factors()}

    assert factors["candidate_reason"] == "foreground_browser_playing"
    assert factors["browser_playback"] == "playing"
    assert "foreground_title" not in factors


def test_classifier_factors_capture_foreground_game_qualification():
    d = _make_detector(processes={"planetzoo.exe"}, fg_proc="planetzoo.exe")

    assert d.detect() == "gaming"

    factors = {factor["key"]: factor["value"] for factor in d.build_factors()}
    assert factors["candidate_mode"] == "gaming"
    assert factors["classified_mode"] == "gaming"
    assert factors["candidate_reason"] == "foreground_game"
    assert factors["matched_game_process"] == "planetzoo.exe"
    assert factors["gaming_qualification"] == "foreground_game"


def test_foreground_game_telemetry_uses_qualifying_snapshot():
    d = _make_detector(processes={"planetzoo.exe", "code.exe"}, fg_proc=None)
    d._get_foreground_process_identity = lambda: (  # type: ignore[method-assign]
        "planetzoo.exe",
        "Planet Zoo",
        42,
    )
    # A rapid focus change would make a later independent lookup disagree.
    # Classification must retain the snapshot that qualified foreground gaming.
    d._get_foreground_window = lambda: (  # type: ignore[method-assign]
        "code.exe",
        "Home Hub - Visual Studio Code",
    )

    assert d._classify() == "gaming"

    factors = {factor["key"]: factor["value"] for factor in d.build_factors()}
    assert factors["candidate_reason"] == "foreground_game"
    assert factors["foreground"] == "planetzoo.exe"
    assert factors["foreground_kind"] == "game"
    assert factors["matched_game_process"] == "planetzoo.exe"
    assert factors["gaming_qualification"] == "foreground_game"

# ---------------------------------------------------------------------------
# Steam discovery — installed Steam games auto-join generic gaming detection
# ---------------------------------------------------------------------------


def test_steam_library_manifest_discovers_game_exe(tmp_path):
    steamapps = tmp_path / "steamapps"
    app_dir = steamapps / "common" / "Future Game"
    app_dir.mkdir(parents=True)
    (app_dir / "FutureGame.exe").write_text("", encoding="utf-8")
    (app_dir / "UnityCrashHandler64.exe").write_text("", encoding="utf-8")
    redist = app_dir / "_CommonRedist" / "vcredist"
    redist.mkdir(parents=True)
    (redist / "setup.exe").write_text("", encoding="utf-8")
    (steamapps / "appmanifest_999.acf").write_text(
        """"AppState"
{
    "appid" "999"
    "name" "Future Game"
    "installdir" "Future Game"
}
""",
        encoding="utf-8",
    )

    assert _steam_game_processes_from_library(tmp_path) == {"futuregame.exe"}


def test_steam_library_manifest_skips_redistributable_apps(tmp_path):
    steamapps = tmp_path / "steamapps"
    app_dir = steamapps / "common" / "Steamworks Shared"
    app_dir.mkdir(parents=True)
    (app_dir / "helper.exe").write_text("", encoding="utf-8")
    (steamapps / "appmanifest_228980.acf").write_text(
        """"AppState"
{
    "appid" "228980"
    "name" "Steamworks Common Redistributables"
    "installdir" "Steamworks Shared"
}
""",
        encoding="utf-8",
    )

    assert _steam_game_processes_from_library(tmp_path) == set()


@pytest.fixture
def game_poll(monkeypatch):
    """Run the classifier with one synthetic foreground snapshot per poll."""
    from backend.services.pc_agent import activity_detector as agent

    monkeypatch.setenv("HOME_HUB_AGENT_DEVICE", "desktop")
    monkeypatch.setattr(agent, "get_game_processes", lambda: GAME_PROCESSES | {
        "newgame.exe", "gamelauncher.exe",
    })
    detector = _make_detector(
        processes={"vlc.exe", "code.exe", "valheim.exe", "rustclient.exe"}, fg_proc=None,
    )
    with patch.object(agent, "time") as clock, patch.object(agent, "datetime") as wall:
        def poll(second, process, *, hour=14, pid=42, idle=0):
            clock.monotonic.return_value = second
            wall.now.return_value = datetime(2026, 12, 20, hour)
            title = "RuneLite" if process == "javaw.exe" else "Synthetic"
            detector._get_foreground_process_identity = lambda: (process, title, pid)
            detector._get_idle_seconds = lambda: idle
            return detector.detect()

        yield detector, poll


@pytest.mark.parametrize("hour", [14, 23])
@pytest.mark.parametrize(("start", "mode"), [
    ("vlc.exe", "watching"), ("code.exe", "working"), ("explorer.exe", "idle"),
])
def test_sustained_foreground_game_takes_over_after_ten_seconds(game_poll, hour, start, mode):
    detector, poll = game_poll
    assert poll(0, start, hour=hour) == mode
    for second in (5, 10, 14.99):
        assert poll(second, "valheim.exe", hour=hour) == mode
        assert detector._last_classification.pending_mode == "gaming"
    assert poll(15, "valheim.exe", hour=hour) == "gaming"
    factors = {f["key"]: f["value"] for f in detector.build_factors()}
    assert factors["matched_game_process"] == "valheim.exe"
    assert factors["classified_mode"] == "gaming"
    assert "pending_mode" not in factors
    assert "game" not in factors  # No profile borrowed from background Rust.


@pytest.mark.parametrize("interruption", [
    "code.exe", "explorer.exe", None, "leagueclient.exe", "minecraftlauncher.exe",
    "gamelauncher.exe", "rustclient.exe", "valheim.exe",
])
def test_game_entry_cannot_borrow_a_different_foreground_or_process(game_poll, interruption):
    _, poll = game_poll
    assert poll(0, "vlc.exe") == "watching"
    assert poll(5, "valheim.exe") == "watching"
    assert poll(10, interruption, pid=77) == "watching"
    assert poll(15, "valheim.exe") == "watching"
    assert poll(20, "valheim.exe") == "watching"
    assert poll(25, "valheim.exe") == "gaming"


@pytest.mark.parametrize("launcher", [
    "leagueclient.exe", "minecraftlauncher.exe", "gamelauncher.exe",
    "steam.exe", "epicgameslauncher.exe",
])
def test_launcher_has_no_expedited_game_entry(game_poll, launcher):
    _, poll = game_poll
    assert poll(0, "code.exe") == "working"
    for second in range(5, 46, 5):
        assert poll(second, launcher) == "working"


@pytest.mark.parametrize("helper", [
    "javaw.exe", "steam.exe", "steamwebhelper.exe", "riotclientservices.exe",
    "firefox.exe", "vlc.exe", "code.exe",
])
def test_game_entry_cannot_accelerate_a_known_helper_found_by_steam(game_poll, monkeypatch, helper):
    from backend.services.pc_agent import activity_detector as agent

    detector, poll = game_poll
    monkeypatch.setattr(agent, "get_game_processes", lambda: GAME_PROCESSES | {helper})
    monkeypatch.setattr(detector, "_pid_has_runelite_client_marker", lambda pid: False)
    assert poll(0, "explorer.exe") == "idle"
    for second in (5, 10, 15):
        assert poll(second, helper) == "idle"


@pytest.mark.parametrize("hour", [14, 23])
def test_game_entry_cannot_shorten_mixed_departure_after_a_long_gap(game_poll, hour):
    _, poll = game_poll
    assert poll(0, "vlc.exe", hour=hour) == "watching"
    for second in (400, 405):
        assert poll(second, "code.exe", hour=hour) == "watching"
    for second in (410, 415):
        assert poll(second, "valheim.exe", hour=hour) == "watching"
    assert poll(420, "valheim.exe", hour=hour) == "gaming"


def test_game_entry_does_not_inherit_departure_at_the_watching_release_boundary(game_poll):
    _, poll = game_poll
    assert poll(0, "vlc.exe") == "watching"
    for second in range(5, 180, 5):
        assert poll(second, "code.exe") == "watching"
    assert poll(180, "valheim.exe") == "idle"
    assert poll(185, "valheim.exe") == "idle"
    assert poll(190, "valheim.exe") == "gaming"


def test_game_entry_restarts_after_an_observation_gap(game_poll):
    _, poll = game_poll
    assert poll(0, "vlc.exe") == "watching"
    assert poll(5, "valheim.exe") == "watching"
    assert poll(21, "valheim.exe") == "watching"
    assert poll(26, "valheim.exe") == "watching"
    assert poll(31, "valheim.exe") == "gaming"


@pytest.mark.parametrize("process", ["newgame.exe", "javaw.exe", "rustclient.exe"])
def test_game_takeover_preserves_exit_hold(game_poll, monkeypatch, process):
    detector, poll = game_poll
    monkeypatch.setattr(detector, "_pid_has_runelite_client_marker", lambda pid: pid == 42)
    assert poll(0, "vlc.exe") == "watching"
    assert poll(5, process) == "watching"
    assert poll(10, process) == "watching"
    assert poll(15, process) == "gaming"
    for second in range(20, 195, 5):
        assert poll(second, "vlc.exe") == "gaming"
    assert poll(195, "vlc.exe") == "watching"


def test_game_fast_entry_neither_bypasses_input_idle_nor_accelerates_sleep_exit(game_poll):
    detector, poll = game_poll
    detector._is_sleep_window = lambda: True
    with patch.object(detector, "_pause_media") as pause:
        assert poll(0, "vlc.exe", hour=23, idle=920) == "sleeping"
        pause.assert_called_once()
        for second in (5, 10, 15):
            assert poll(second, "valheim.exe", hour=23, idle=920) == "sleeping"
            assert detector._last_classification.candidate_reason == "global_input_idle"
        for second in range(20, 80, 5):
            assert poll(second, "valheim.exe", hour=23) == "sleeping"
        assert poll(80, "valheim.exe", hour=23) == "gaming"


@pytest.mark.parametrize("first_game", [5, 10, 15])
def test_game_commit_reports_immediately_between_heartbeats(monkeypatch, first_game):
    """Use the real detector and report loop, with no OS probes or HTTP."""
    from unittest.mock import Mock
    from backend.services.pc_agent import activity_detector as agent

    second = 0
    reports = []
    callbacks = []

    def advance(interval):
        nonlocal second
        second += interval

    def post(endpoint, *, json):
        factors = {f["key"]: f["value"] for f in json["factors"]}
        reports.append((second, json["mode"], factors, json["source"], endpoint))
        response = Mock(status_code=200)
        response.json.return_value = {"authoritative_mode": "gameday"}
        return response

    detector = _make_detector(processes={"vlc.exe", "valheim.exe"}, fg_proc=None)
    detector._get_foreground_process_identity = lambda: (
        "vlc.exe" if second < first_game else "valheim.exe", "Synthetic", 42,
    )
    monkeypatch.setenv("HOME_HUB_AGENT_DEVICE", "desktop")
    monkeypatch.setattr(agent, "get_game_processes", lambda: GAME_PROCESSES)
    monkeypatch.setattr(agent, "ActivityDetector", lambda **kwargs: detector)
    monkeypatch.setattr(agent, "TrustedWakeInputTracker", Mock())
    monkeypatch.setattr(agent.httpx, "Client", Mock(return_value=Mock(post=post)))
    monkeypatch.setattr(agent, "time", Mock(monotonic=lambda: second, time=lambda: second))
    commit = first_game + 10
    stop = Mock(is_set=lambda: second > commit + 15, wait=advance)
    agent.run_agent(
        "http://synthetic.invalid", stop_event=stop,
        activity_report_callback=lambda mode, reply: callbacks.append((mode, reply)),
    )
    expected = [(0, "watching")]
    if commit > 15:
        expected.append((15, "watching"))
        pending = reports[1][2]
        assert pending["pending_mode"] == "gaming"
        assert pending["pending_dwell_age"] == 15 - first_game
    expected.extend([(commit, "gaming"), (commit + 15, "gaming")])
    assert [(t, mode) for t, mode, *_ in reports] == expected
    assert all(source == "process" and url == "http://synthetic.invalid/api/automation/activity"
               for _, _, _, source, url in reports)
    committed = reports[-2][2]
    assert committed["device"] == "desktop"
    assert committed["trusted_input_valid"] is False
    assert committed["classified_mode"] == "gaming"
    assert committed["gaming_qualification"] == "foreground_game"
    assert committed["foreground"] == "valheim.exe"
    assert "pending_mode" not in committed
    assert callbacks[-2] == ("gaming", {"authoritative_mode": "gameday"})


def test_gaming_alt_tab_grace_is_bounded_before_foreground_playback_wins():
    d = _make_detector(
        processes={"rustclient.exe", "firefox.exe"},
        fg_proc="rustclient.exe",
        idle_seconds=0,
    )
    with patch("backend.services.pc_agent.activity_detector.time.monotonic", return_value=0.0):
        assert d.detect() == "gaming"

    d._get_foreground_process_identity = lambda: (  # type: ignore[method-assign]
        "firefox.exe", "GitHub - Mozilla Firefox", None,
    )
    d._get_foreground_window = lambda: (  # type: ignore[method-assign]
        "firefox.exe", "GitHub - Mozilla Firefox",
    )
    with patch("backend.services.pc_agent.activity_detector.time.monotonic", return_value=1.0):
        assert d.detect() == "gaming"
    with patch("backend.services.pc_agent.activity_detector.time.monotonic", return_value=46.0):
        assert d.detect() == "gaming"

    d._get_foreground_process_identity = lambda: (  # type: ignore[method-assign]
        "firefox.exe", "Video - YouTube - Mozilla Firefox", None,
    )
    d._get_foreground_window = lambda: (  # type: ignore[method-assign]
        "firefox.exe", "Video - YouTube - Mozilla Firefox",
    )
    d._browser_playback_status = lambda _proc, _title: "playing"  # type: ignore[method-assign]
    with patch("backend.services.pc_agent.activity_detector.time.monotonic", return_value=47.0):
        assert d.detect() == "gaming"
    for t in range(52, 183, 5):
        with patch("backend.services.pc_agent.activity_detector.time.monotonic", return_value=float(t)):
            result = d.detect()
    assert result == "watching"


def test_alternating_media_and_work_releases_departed_session_370(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr("backend.services.pc_agent.activity_detector.time.monotonic", lambda: clock[0])
    foreground = ["rustclient.exe", ""]
    detector = _make_detector(processes={"rustclient.exe", "firefox.exe", "code.exe"}, fg_proc=None,
                              browser_playback_status="playing")
    detector._get_foreground_process_identity = lambda: (*foreground, None)
    detector._get_foreground_window = lambda: tuple(foreground)
    with patch(DETECTOR_DATETIME) as dt:
        dt.now.return_value = datetime(2026, 12, 1, 15)
        assert detector.detect() == "gaming"
        for tick in range(5, 1201, 5):
            clock[0] = tick
            foreground[:] = (["firefox.exe", "Video - YouTube - Mozilla Firefox"]
                             if tick % 10 else ["code.exe", ""])
            mode = detector.detect()
            if tick < 180:
                assert mode == "gaming"
            if tick >= 185:
                assert mode == "idle"
        assert detector._last_classification.candidate_mode == "working"


def test_session_continuity_real_classifier_and_finite_neutral_release(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr("backend.services.pc_agent.activity_detector.time.monotonic", lambda: clock[0])
    foreground = ["rustclient.exe", ""]
    d = _make_detector(processes={"rustclient.exe", "firefox.exe", "code.exe"}, fg_proc=None, browser_playback_status="playing")
    d._get_foreground_process_identity = lambda: (*foreground, None)
    d._get_foreground_window = lambda: tuple(foreground)
    with patch(DETECTOR_DATETIME) as dt:
        dt.now.return_value = datetime(2026, 12, 1, 15)
        assert d.detect() == "gaming"
        for t in range(5, 181, 5):
            clock[0] = t
            foreground[:] = (["firefox.exe", "Video - YouTube - Mozilla Firefox"] if t <= 15 else
                             ["rustclient.exe", ""] if t == 20 else
                             ["firefox.exe", "ChatGPT - Mozilla Firefox"] if t % 10 else
                             ["code.exe", ""])
            assert d.detect() == "gaming"
        factors = {x["key"]: x["value"] for x in d.build_factors()}
        assert factors["classified_mode"] == "gaming"
        assert factors["candidate_mode"] == "working"
        clock[0] = 200
        assert d.detect() == "gaming"  # gap cannot establish sustained intent
        for t in range(205, 266, 5):
            clock[0] = t
            foreground[:] = ["firefox.exe", "ChatGPT - Mozilla Firefox"] if t % 10 else ["code.exe", ""]
            result = d.detect()
        assert result in {"idle", "working"}


def test_watching_return_night_release_and_pause_do_not_renew(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr("backend.services.pc_agent.activity_detector.time.monotonic", lambda: clock[0])
    foreground = ["firefox.exe", "Video - YouTube - Mozilla Firefox"]
    playback = ["playing"]
    d = _make_detector(processes={"firefox.exe", "code.exe"}, fg_proc=None)
    d._get_foreground_process_identity = lambda: (*foreground, None)
    d._get_foreground_window = lambda: tuple(foreground)
    d._browser_playback_status = lambda *_: playback[0]
    with patch(DETECTOR_DATETIME) as dt:
        dt.now.return_value = datetime(2026, 12, 1, 22)
        assert d.detect() == "watching"
        for t in range(5, 371, 5):
            clock[0] = t
            if t < 30:
                foreground[:] = ["code.exe", ""]
            elif t == 30:
                foreground[:] = ["firefox.exe", "Video - YouTube - Mozilla Firefox"]
            elif t < 60:
                playback[0] = "pause_grace"
            else:
                foreground[:] = ["code.exe", ""]
            result = d.detect()
            if t < 330:
                assert result == "watching"
            if t >= 345:
                # Releasing the old session must not erase the independently
                # sustained work evidence or impose another full fresh dwell.
                assert result == "working"
        assert result == "working"


def test_clock_gap_and_safety_evidence(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr("backend.services.pc_agent.activity_detector.time.monotonic", lambda: clock[0])
    foreground = ["rustclient.exe", ""]
    d = _make_detector(processes={"rustclient.exe", "firefox.exe"}, fg_proc=None, browser_playback_status="playing")
    d._get_foreground_process_identity = lambda: (*foreground, None)
    d._get_foreground_window = lambda: tuple(foreground)
    assert d.detect() == "gaming"
    foreground[:] = ["firefox.exe", "Video - YouTube - Mozilla Firefox"]
    clock[0] = 200
    assert d.detect() == "gaming"
    clock[0] = 100
    assert d.detect() == "gaming"
    d._get_idle_seconds = lambda: 901
    d._is_sleep_window = lambda: True
    d._pause_media = lambda: None
    for t in range(105, 171, 5):
        clock[0] = t
        result = d.detect()
    assert result == "sleeping"


def test_mixed_neutral_release_does_not_inherit_working_dwell(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr("backend.services.pc_agent.activity_detector.time.monotonic", lambda: clock[0])
    foreground = ["rustclient.exe", ""]
    d = _make_detector(processes={"rustclient.exe", "firefox.exe", "code.exe"}, fg_proc=None)
    d._get_foreground_process_identity = lambda: (*foreground, None)
    d._get_foreground_window = lambda: tuple(foreground)
    with patch(DETECTOR_DATETIME) as dt:
        dt.now.return_value = datetime(2026, 12, 1, 15)
        assert d.detect() == "gaming"
        for t in range(5, 181, 5):
            clock[0] = t
            foreground[:] = ["code.exe", ""] if t == 180 else ["firefox.exe", "ChatGPT - Mozilla Firefox"]
            result = d.detect()
        assert result == "idle"
        assert d._last_classification.candidate_mode == "working"
        clock[0] = 185
        assert d.detect() == "idle"


@pytest.mark.parametrize("hour,grace", [(15, 180), (22, 300)])
def test_pause_grace_cannot_renew_watching_forever(monkeypatch, hour, grace):
    clock = [0.0]
    monkeypatch.setattr("backend.services.pc_agent.activity_detector.time.monotonic", lambda: clock[0])
    playback = ["playing"]
    d = _make_detector(processes={"firefox.exe"}, fg_proc="firefox.exe")
    d._get_foreground_process_identity = lambda: ("firefox.exe", "Video - YouTube - Mozilla Firefox", None)
    d._get_foreground_window = lambda: ("firefox.exe", "Video - YouTube - Mozilla Firefox")
    d._browser_playback_status = lambda *_: playback[0]
    with patch(DETECTOR_DATETIME) as dt:
        dt.now.return_value = datetime(2026, 12, 1, hour)
        assert d.detect() == "watching"
        playback[0] = "pause_grace"
        for t in range(5, 366, 5):
            clock[0] = t
            result = d.detect()
            if t >= grace + 5:
                assert result == "idle"
        assert result == "idle"
        assert d._last_classification.candidate_reason == "foreground_browser_pause_grace"


def test_held_gaming_keeps_committed_profile_after_foreground_exit(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr("backend.services.pc_agent.activity_detector.time.monotonic", lambda: clock[0])
    d = _make_detector(processes={"rustclient.exe"}, fg_proc="rustclient.exe")
    assert d.detect() == "gaming"
    assert {f["key"]: f["value"] for f in d.build_factors()}["game"] == "rust"
    d._get_foreground_process_identity = lambda: ("firefox.exe", "ChatGPT", None)
    d._get_foreground_window = lambda: ("firefox.exe", "ChatGPT")
    d._get_running_process_names = lambda: {"firefox.exe"}
    clock[0] = 5.0
    assert d.detect() == "gaming"
    assert {f["key"]: f["value"] for f in d.build_factors()}.get("game") == "rust"


def test_foreground_generic_game_does_not_borrow_background_profile(monkeypatch):
    d = _make_detector(processes={"rustclient.exe", "planetzoo.exe"}, fg_proc="planetzoo.exe")
    assert d.detect() == "gaming"
    assert "game" not in {f["key"]: f["value"] for f in d.build_factors()}


@pytest.mark.parametrize("hour", [14, 22])
def test_watching_entry_uses_only_the_classified_poll(monkeypatch, hour):
    """A later focus query can race a tab change and use a different dwell."""
    monkeypatch.setattr("backend.services.pc_agent.activity_detector.get_game_processes", set)
    d = _make_detector(
        processes={"firefox.exe"}, fg_proc="code.exe", browser_playback_status="playing",
    )
    with (
        patch(DETECTOR_DATETIME) as dt,
        patch("backend.services.pc_agent.activity_detector.time.monotonic") as clock,
        patch.object(d, "_get_foreground_window", return_value=("code.exe", "Editor")) as second,
    ):
        dt.now.return_value = datetime(2026, 12, 19, hour)
        clock.return_value = 0
        assert d.detect() == "working"
        monkeypatch.setattr(
            d, "_get_foreground_process_identity",
            lambda: ("firefox.exe", "Episode - YouTube", None),
        )
        for t, expected in [(5, "working"), (10, "working"), (15, "watching")]:
            clock.return_value = t
            assert d.detect() == expected
        second.assert_not_called()


@pytest.mark.parametrize(
    ("browser", "title", "sessions", "should_pause"),
    [
        ("firefox.exe", "Episode 10 - YouTube", [("firefox.exe", "playing", "Episode 1")], False),
        ("firefox.exe", "Episode 10 - YouTube", [("vlc.exe", "playing", "Episode 10")], False),
        ("firefox.exe", "Episode 10 - Trailer | Netflix", [("firefox.exe", "playing", "Episode 10")], False),
        ("firefox.exe", "Episode 10 - YouTube", [("firefox.exe", "playing", "Episode 10"),
                                                ("firefox.exe", "paused", "Episode 10")], False),
        ("chrome.exe", "Episode 10 - YouTube", [("308046b0af4a39cb", "playing", "Episode 10")], False),
        ("firefox.exe", "Episode 10 - YouTube", [("308046b0af4a39cb", "playing", "Episode 10")], True),
        ("firefox.exe", "Episode 10 - YouTube", [], False),
        ("firefox.exe", "Watch Netflix Reviews - YouTube", [("firefox.exe", "playing", "Netflix Reviews")], False),
        ("firefox.exe", "Fix YouTube player controls - GitHub", [("firefox.exe", "playing", "")], False),
        ("firefox.exe", "YouTube - Google Search - Mozilla Firefox", [("firefox.exe", "playing", "")], False),
        ("firefox.exe", "YouTube: Fix controls \u00b7 GitHub \u2014 Mozilla Firefox", [("firefox.exe", "playing", "")], False),
        ("firefox.exe", "Prime Video: Movie", [("firefox.exe", "playing", "")], True),
        ("firefox.exe", "Episode 10 - YouTube", [("firefox.exe", "playing", "")], True),
    ],
)
def test_sleep_pause_requires_attributable_playback(monkeypatch, browser, title, sessions, should_pause):
    monkeypatch.setattr("backend.services.pc_agent.activity_detector.get_game_processes", set)
    d = ActivityDetector()
    monkeypatch.setattr(d, "_get_running_process_names", lambda: {browser})
    monkeypatch.setattr(d, "_get_foreground_process_identity", lambda: (browser, title, None))
    monkeypatch.setattr(d, "_get_idle_seconds", lambda: 920)
    monkeypatch.setattr(d, "_is_sleep_window", lambda: True)
    monkeypatch.setattr(d._media_session_probe, "sessions", lambda: sessions)
    with patch.object(d, "_pause_media") as pause:
        assert d.detect() == ("sleeping" if should_pause else "idle")
        assert pause.call_count == int(should_pause)
