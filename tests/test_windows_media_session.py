"""Tests for Windows GSMTC browser-playback evidence."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from backend.services.pc_agent.windows_media_session import (
    WindowsMediaSessionProbe,
    browser_title_looks_like_video,
)


def test_browser_video_title_is_supporting_context_not_audio_surface() -> None:
    assert browser_title_looks_like_video(
        "firefox.exe", "Blue Planet - YouTube - Mozilla Firefox"
    )
    assert not browser_title_looks_like_video(
        "firefox.exe", "Track - YouTube Music - Mozilla Firefox"
    )
    assert not browser_title_looks_like_video(
        "firefox.exe", "ChatGPT - homehub - Mozilla Firefox"
    )


def test_matching_media_title_resolves_foreground_playback() -> None:
    probe = WindowsMediaSessionProbe()
    probe.sessions = lambda: [  # type: ignore[method-assign]
        ("firefox.exe", "playing", "Blue Planet"),
        ("firefox.exe", "paused", "Other video"),
    ]

    assert probe.browser_playback_status(
        "firefox.exe", "Blue Planet - YouTube - Mozilla Firefox"
    ) == "playing"


def test_opaque_windows11_source_can_match_foreground_media_title() -> None:
    probe = WindowsMediaSessionProbe()
    probe.sessions = lambda: [  # type: ignore[method-assign]
        ("308046b0af4a39cb", "playing", "Blue Planet"),
    ]

    assert probe.browser_playback_status(
        "firefox.exe", "Blue Planet - YouTube - Mozilla Firefox"
    ) == "playing"


def test_opaque_source_cannot_bless_unrelated_foreground_video_page() -> None:
    probe = WindowsMediaSessionProbe()
    probe.sessions = lambda: [  # type: ignore[method-assign]
        ("308046b0af4a39cb", "playing", "Background video"),
    ]

    assert probe.browser_playback_status(
        "firefox.exe", "Different video - YouTube - Mozilla Firefox"
    ) == "unmatched"


def test_background_same_browser_session_cannot_bless_foreground_video_page() -> None:
    probe = WindowsMediaSessionProbe()
    probe.sessions = lambda: [  # type: ignore[method-assign]
        ("firefox.exe", "playing", "Background video"),
    ]

    assert probe.browser_playback_status(
        "firefox.exe", "Different video - YouTube - Mozilla Firefox"
    ) == "unmatched"


def test_single_playing_session_without_metadata_can_still_support_video_page() -> None:
    probe = WindowsMediaSessionProbe()
    probe.sessions = lambda: [  # type: ignore[method-assign]
        ("firefox.exe", "playing", ""),
    ]

    assert probe.browser_playback_status(
        "firefox.exe", "Episode 4 - Netflix - Mozilla Firefox"
    ) == "playing"


def test_first_cache_read_runs_even_at_zero_monotonic_time() -> None:
    probe = WindowsMediaSessionProbe()

    async def fake_read() -> list[tuple[str, str, str]]:
        return [("firefox.exe", "paused", "Video")]

    probe._read_sessions = fake_read  # type: ignore[method-assign]
    with (
        patch("backend.services.pc_agent.windows_media_session.sys.platform", "win32"),
        patch("backend.services.pc_agent.windows_media_session.time.monotonic", return_value=0.0),
    ):
        assert probe.sessions() == [("firefox.exe", "paused", "Video")]


@pytest.mark.parametrize(
    ("sessions", "expected"),
    [
        ([("firefox.exe", "playing", "Episode 1")], "unmatched"),
        ([("firefox.exe", "playing", "10")], "unmatched"),
        ([("firefox.exe", "playing", "YouTube")], "unmatched"),
        ([("firefox.exe", "playing", "Episode 1"),
          ("firefox.exe", "paused", "Episode 10")], "paused"),
        ([("firefox.exe", "paused", "Episode 10"),
          ("firefox.exe", "playing", "Episode 10")], "unmatched"),
        ([("firefox.exe", "playing", "Episode 10"),
          ("firefox.exe", "playing", "Episode 10")], "playing"),
        ([("firefox.exe", "playing", ""),
          ("firefox.exe", "paused", "")], "ambiguous"),
        ([("firefox.exe", "playing", "Episode  10")], "playing"),
        ([("chrome.exe", "playing", "Episode 10")], "unmatched"),
        ([("vlc.exe", "playing", "Episode 10")], "unmatched"),
        ([("otherfirefoxhelper.exe", "playing", "Episode 10")], "unmatched"),
        ([("308046b0af4a39cb", "playing", "Episode 1")], "unmatched"),
        ([("308046b0af4a39cb", "playing", "")], "unavailable"),
        ([("308046b0af4a39cb", "paused", "  ")], "unavailable"),
        ([("308046b0af4a39cb", "playing", "Episode 10")], "playing"),
        ([("308046b0af4a39cb", "paused", "Episode 10"),
          ("chrome.exe", "playing", "Episode 10")], "paused"),
        ([("firefox.exe", "paused", "Episode 10"),
          ("308046b0af4a39cb", "playing", "Episode 10")], "paused"),
        ([("firefox.exe", "stopped", "Episode 10"),
          ("firefox.exe", "paused", "Episode 10")], "unmatched"),
        ([("firefox.exe", "changing", "Episode 10")], "changing"),
        ([("", "playing", "Episode 10")], "unavailable"),
        ([("face", "playing", "Episode 10")], "unavailable"),
        ([], "unavailable"),
    ],
)
def test_only_the_foreground_video_can_confirm_playback(sessions, expected):
    probe = WindowsMediaSessionProbe()
    for snapshot in (sessions, list(reversed(sessions))):
        with patch.object(probe, "sessions", return_value=snapshot):
            assert probe.browser_playback_status(
                "firefox.exe", "(3) Episode 10 - YouTube \u2014 Mozilla Firefox",
            ) == expected


@pytest.mark.parametrize(
    ("title", "media", "expected"),
    [
        ("(3) Episode 10 - YouTube - Mozilla Firefox", "Episode 10 - YouTube", "playing"),
        ("Episode 10 Trailer - YouTube", "Episode 10", "unmatched"),
        ("Episode 10 - Trailer - YouTube", "Episode 10", "unmatched"),
        ("Episode 10 - Trailer - YouTube", "Episode 10 - Trailer", "playing"),
        ("Episode 10 - YouTube  Music", "Episode 10", "not_applicable"),
        ("Concert Live - YouTube", "Concert", "unmatched"),
        ("Film - Brave New World - YouTube - Google Chrome", "Film", "unmatched"),
        ("Netflix: Trailer - YouTube", "Trailer", "unmatched"),
        ("Film - YouTube - Mozilla Firefox (Private Browsing)", "Film", "playing"),
        ("Caf\u00e9 - YouTube", "Cafe\u0301", "playing"),
        ("(3) Episode 10 - YouTube", "(3) Episode 10", "playing"),
        ("Episode 10 | Netflix", "Episode 10", "playing"),
        ("Episode 10 | Netflix", "Episode 1", "unmatched"),
        ("Prime Video: Movie", "Movie", "playing"),
        ("YouTube - Google Search - Mozilla Firefox", "Google Search", "unmatched"),
        ("YouTube: Fix controls - GitHub", "Fix controls - GitHub", "unmatched"),
        ("Watch the show - Hulu", "the show", "playing"),
    ],
)
def test_matching_respects_video_titles_and_browser_decorations(title, media, expected):
    probe = WindowsMediaSessionProbe()
    with patch.object(probe, "sessions", return_value=[("Mozilla.Firefox", "playing", media)]):
        assert probe.browser_playback_status("firefox.exe", title) == expected


@pytest.mark.parametrize(
    ("source", "session", "state", "expected", "flag"),
    [
        ("firefox.exe", "Episode 1", "playing", "unmatched", False),
        ("firefox.exe", "Episode 10", "paused", "paused", False),
        ("chrome.exe", "Episode 10", "playing", "unmatched", False),
        ("", "Episode 10", "playing", "unavailable", None),
        ("", "Episode 10", "paused", "unmatched", False),
        ("", "Episode 10", "stopped", "unmatched", False),
        ("unidentified", "Episode 1", "paused", "unmatched", False),
        ("", "", "paused", "unavailable", None),
        ("", "Other", "paused", "unavailable", None),
        ("308046b0af4a39cb", "Episode 10", "playing", "playing", True),
        ("308046b0af4a39cb", "Episode 1", "paused", "unmatched", False),
        ("308046b0af4a39cb", "Episode 1", "stopped", "unmatched", False),
        ("308046b0af4a39cb", "", "paused", "unavailable", None),
        ("308046b0af4a39cb", "Episode 10", "unknown", "unavailable", None),
    ],
)
def test_media_evidence_reaches_both_desktop_consumers(
    monkeypatch, source, session, state, expected, flag,
):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from backend.services.pc_agent import screen_sync_agent as sampler
    from backend.services.pc_agent.activity_detector import ActivityDetector

    title = "Episode 10 - YouTube - Mozilla Firefox"
    detector = ActivityDetector()
    probe = detector._media_session_probe
    monkeypatch.setattr(probe, "sessions", lambda: [(source, state, session)])
    assert detector._browser_playback_status("firefox.exe", title) == expected

    # Exercise the real foreground sampler and payload builder without touching
    # the desktop, process table, monitor or Windows media sessions.
    api = Mock()
    api.create_unicode_buffer.return_value.value = title
    api.windll.user32.GetWindowTextLengthW.return_value = len(title)
    processes = Mock()
    processes.Process.return_value.name.return_value = "firefox.exe"
    monkeypatch.setattr(sampler, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(sampler, "ctypes", api)
    monkeypatch.setattr(sampler, "psutil", processes)
    monkeypatch.setattr(sampler, "_MEDIA_SESSION_PROBE", probe)
    assert sampler._build_color_payload((11, 22, 33), 22) == {
        "source": "desktop", "r": 11, "g": 22, "b": 33, "luma": 22, "foreground_media": flag,
    }
    processes.Process.assert_called_once()


@pytest.mark.parametrize("process", ["chrome.exe", "msedge.exe", "brave.exe"])
def test_opaque_firefox_recovery_does_not_cross_browser(process):
    probe = WindowsMediaSessionProbe()
    with patch.object(probe, "sessions", return_value=[("308046b0af4a39cb", "playing", "Episode")]):
        assert probe.browser_playback_status(process, "Episode - YouTube") == "unmatched"


@pytest.mark.parametrize(
    ("window", "title", "shorter"),
    [
        ("Episode 10 - Trailer | Netflix", "Episode 10 - Trailer", "Episode 10"),
        ("Concert Live | Netflix", "Concert Live", "Concert"),
        ("Watch Netflix Reviews - YouTube", "Watch Netflix Reviews", "Netflix Reviews"),
        ("YouTube - A History - YouTube", "YouTube - A History", "A History"),
        ("YouTube: A History - YouTube", "YouTube: A History", "A History"),
        ("Prime Video: Blue Planet II", "Blue Planet II", "Blue Planet"),
        ("Episode 10 - Trailer - YouTube", "Episode 10 - Trailer", "Episode 10"),
    ],
)
def test_shorter_titles_cannot_override_the_selected_program(window, title, shorter):
    probe = WindowsMediaSessionProbe()
    for background, selected in [("playing", "paused"), ("paused", "playing")]:
        sessions = [("firefox.exe", background, shorter)]
        with patch.object(probe, "sessions", return_value=sessions):
            assert probe.browser_playback_status("firefox.exe", window) == "unmatched"
            sessions.append(("firefox.exe", selected, title))
            assert probe.browser_playback_status("firefox.exe", window) == selected


@pytest.mark.parametrize(
    ("sessions", "expected"),
    [
        ([("firefox.exe", "changing", "Episode 10")], "changing"),
        ([("firefox.exe", "changing", "Episode 10"),
          ("firefox.exe", "paused", "Episode 10")], "unmatched"),
        ([("chrome.exe", "paused", "Episode 10"),
          ("308046b0af4a39cb", "playing", "Other")], "unmatched"),
        ([("chrome.exe", "paused", "Episode 10"),
          ("308046b0af4a39cb", "playing", "Episode 10")], "playing"),
        ([("firefox.exe", "unknown", "Episode 10")], "unavailable"),
    ],
)
def test_reported_state_survives_other_sessions_and_transitions(sessions, expected):
    probe = WindowsMediaSessionProbe()
    for order in (sessions, list(reversed(sessions))):
        with patch.object(probe, "sessions", return_value=order):
            assert probe.browser_playback_status("firefox.exe", "Episode 10 - YouTube") == expected


@pytest.mark.parametrize(
    ("window", "expected"),
    [
        ("Fix YouTube player controls - Issue 123 - GitHub - Mozilla Firefox", "unmatched"),
        ("Complex chart - GitHub - Mozilla Firefox", "unmatched"),
        ("YouTube - Google Search - Mozilla Firefox", "unmatched"),
        ("YouTube: Fix player controls \u00b7 Issue #123 \u00b7 org/repo \u00b7 GitHub \u2014 Mozilla Firefox", "unmatched"),
        ("Episode 10 - YouTube - Mozilla Firefox", "playing"),
        ("Episode 10 | Netflix", "playing"),
        ("Prime Video: Blue Planet II", "playing"),
    ],
)
def test_untitled_session_needs_an_identifiable_video_site(window, expected):
    probe = WindowsMediaSessionProbe()
    with patch.object(probe, "sessions", return_value=[("firefox.exe", "playing", "")]):
        assert probe.browser_playback_status("firefox.exe", window) == expected


@pytest.mark.parametrize("process", ["firefox.exe", "chrome.exe", "msedge.exe", "brave.exe"])
@pytest.mark.parametrize("status", ["playing", "paused", "stopped", "opened", "closed", "changing"])
def test_identifiable_mismatch_never_turns_into_probe_loss(process, status):
    """A tab switch must not reopen established sync through the unknown fallback."""
    from backend.services.pc_agent.screen_sync_agent import _foreground_snapshot_is_media

    probe = WindowsMediaSessionProbe()
    window = "Episode 10 - YouTube"
    opaque = "0123456789abcdef"
    for source in (opaque, "firefox.exe", "chrome.exe", "vlc.exe"):
        for title in ("Episode 1", "Other"):
            old = (source, status, title)
            for extra in ([], [(opaque, "playing", "")], [("", "paused", "Other")],
                          [("vlc.exe", "stopped", "Episode 1")]):
                for snapshot in ([old, *extra], [*extra, old]):
                    probe.sessions = lambda snapshot=snapshot: snapshot
                    result = probe.browser_playback_status(process, window)
                    assert result == "unmatched", snapshot
                    assert _foreground_snapshot_is_media(process, window, result) is False


@pytest.mark.parametrize("status", ["paused", "stopped", "changing"])
def test_opaque_tab_switch_retains_the_new_title_in_either_order(status):
    probe = WindowsMediaSessionProbe()
    opaque = "0123456789abcdef"
    previous = (opaque, status, "Episode 1")
    for current in ("playing", "paused"):
        selected = (opaque, current, "Episode 10")
        for sessions in ([selected, previous], [previous, selected]):
            with patch.object(probe, "sessions", return_value=sessions):
                assert probe.browser_playback_status("firefox.exe", "Episode 10 - YouTube") == current


@pytest.mark.parametrize("status", ["paused", "stopped", "opened", "closed", "changing"])
@pytest.mark.parametrize("app", ["", "unidentified"])
def test_untagged_title_nonplay_can_only_veto_foreground_output(status, app):
    from backend.services.pc_agent.screen_sync_agent import _foreground_snapshot_is_media

    probe = WindowsMediaSessionProbe()
    page = "Episode 10 - YouTube"
    for process in ("firefox.exe", "chrome.exe", "msedge.exe", "brave.exe"):
        for title in ("Episode 10", "Episode 1"):
            negative = (app, status, title)
            for extra in ([], [("", "playing", "")], [("unidentified", "playing", "Other")]):
                for records in ([negative, *extra], [*extra, negative]):
                    probe.sessions = lambda records=records: records
                    result = probe.browser_playback_status(process, page)
                    assert result == "unmatched"
                    assert _foreground_snapshot_is_media(process, page, result) is False
            for state, expected in [("playing", "playing"), ("paused", "paused")]:
                with patch.object(probe, "sessions", return_value=[negative, (process, state, "Episode 10")]):
                    assert probe.browser_playback_status(process, page) == expected
