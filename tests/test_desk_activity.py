"""Synthetic foreground polls for desktop work, games and video."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.services.pc_agent import activity_detector as activity
from backend.services.pc_agent.game_list import GAME_PROCESSES


@pytest.fixture(params=[12, 23], ids=["day", "night"])
def poll(monkeypatch, request):
    # Keep all process, Steam library, playback and input evidence synthetic.
    clock = SimpleNamespace(now=lambda: SimpleNamespace(hour=request.param))
    monkeypatch.setattr(activity, "datetime", clock)
    monkeypatch.setattr(activity, "get_game_processes", lambda: GAME_PROCESSES)
    monkeypatch.setattr(activity, "WindowsMediaSessionProbe", Mock())
    detector = activity.ActivityDetector()

    def observe(second, foreground, *background, idle=0):
        video = foreground == "firefox.exe"
        title = "Episode 1 - YouTube - Mozilla Firefox" if video else ""
        monkeypatch.setattr(activity, "time", SimpleNamespace(monotonic=lambda: second))
        monkeypatch.setattr(detector, "_get_running_process_names", lambda: {foreground, *background})
        monkeypatch.setattr(detector, "_get_foreground_process_identity", lambda: (foreground, title, None))
        monkeypatch.setattr(detector, "_get_idle_seconds", lambda: idle)
        monkeypatch.setattr(detector, "_browser_playback_status", lambda *_: "playing" if video else "unavailable")
        return detector.detect()

    return observe


@pytest.mark.parametrize("work", ["chatgpt.exe", "codex.exe"])
def test_foreground_work_then_sustained_game(poll, work):
    assert poll(0, work) == "working"
    for t in (5, 10):
        assert poll(t, "valheim.exe", work) == "working"
    # Ten seconds after the first foreground sample, then stable through 65s.
    for t in range(15, 70, 5):
        assert poll(t, "valheim.exe", work) == "gaming"


@pytest.mark.parametrize("destination", ["chatgpt.exe", "codex.exe", "firefox.exe"])
def test_game_retains_brief_alt_tab_but_releases_after_last_return(poll, destination):
    game = "valheim.exe"
    assert poll(0, game) == "gaming"
    for t in range(5, 120, 5):
        assert poll(t, "chatgpt.exe", game) == "gaming"
    assert poll(120, game, "chatgpt.exe") == "gaming"
    for t in range(125, 300, 5):
        assert poll(t, destination, game) == "gaming"
    expected = "watching" if destination == "firefox.exe" else "working"
    assert poll(300, destination, game) == expected


def test_chat_interrupts_pending_video_but_does_not_block_sustained_playback(poll):
    assert poll(0, "chatgpt.exe") == "working"
    assert poll(5, "firefox.exe", "chatgpt.exe") == "working"
    assert poll(10, "chatgpt.exe", "firefox.exe") == "working"
    assert poll(15, "firefox.exe", "chatgpt.exe") == "working"
    assert poll(20, "firefox.exe", "chatgpt.exe") == "working"
    assert poll(25, "firefox.exe", "chatgpt.exe") == "watching"


def test_background_apps_and_input_idle_cannot_claim_the_desk(poll):
    assert poll(0, "explorer.exe", "chatgpt.exe", "codex.exe", "valheim.exe") == "idle"
    for t in range(5, 80, 5):
        assert poll(t, "chatgpt.exe", idle=activity.IDLE_THRESHOLD + 1) == "idle"
