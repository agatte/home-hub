"""Inert progress checks. No devices, power transitions, network or timers."""

import inspect
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call

from backend.services.pc_agent import loop_progress, monitor_brightness as display
from backend.services.pc_agent import sleep_watcher as sleep


def test_bounded_summary_after_gap_and_broken_handler(monkeypatch):
    ticks = Mock(side_effect=[0, 1, 299, 300, 3600, 3601, 3900])
    monkeypatch.setattr(loop_progress, "time", SimpleNamespace(monotonic=ticks))
    log = Mock()
    log.info.side_effect = [None, OSError("unavailable"), None]
    progress = loop_progress.LoopProgress(log, "test")
    progress.record("ok")
    progress.record("ok")
    log.info.assert_not_called()
    progress.record("skip")
    assert log.info.call_args.args[2:] == (300, "ok=2 skip=1")
    progress.record("failed")
    progress.record("ok")
    progress.record("ok")
    assert log.info.call_count == 3
    assert log.info.call_args.args[2:] == (300, "ok=2")


def test_sleep_missing_mode_preserves_deadline_and_input_veto(monkeypatch):
    assert "heartbeat" not in inspect.signature(sleep.run_agent).parameters
    modes = Mock(side_effect=["sleeping", None, "sleeping", "sleeping", "home"])
    clock = Mock(side_effect=[100, 101, 3701, 7302])
    monkeypatch.setattr(sleep, "time", SimpleNamespace(time=clock))
    monkeypatch.setattr(sleep, "_fetch_mode", modes)
    monkeypatch.setattr(sleep, "_get_local_input_idle_seconds", Mock(side_effect=[1, 800]))
    monkeypatch.setattr(sleep, "_suspend_pc", suspend := Mock())
    monkeypatch.setattr(sleep, "httpx", SimpleNamespace(Client=MagicMock))
    monkeypatch.setattr(loop_progress, "LoopProgress", progress := Mock())
    stop = Mock()
    stop.wait.side_effect = [False] * 5 + [True]
    sleep.run_agent("http://unused", stop)
    suspend.assert_called_once_with()
    assert progress.return_value.record.call_args_list == [
        call("mode_ok", "armed"), call("mode_missing", "armed"),
        call("mode_ok", "input_rearmed"), call("mode_ok", "suspend_call_returned"),
        call("mode_ok", "idle"),
    ]


def test_display_outcomes_keep_manual_hold_separate_from_color(monkeypatch):
    agent = display.Reconciler()
    monkeypatch.setattr(display, "get_current_brightness", Mock(side_effect=[50, 50, 50, 75, 75]))
    monkeypatch.setattr(display, "resolve_target", lambda *_: 50)
    monkeypatch.setattr(display, "set_brightness", write := Mock(side_effect=[False, True]))
    monkeypatch.setattr(display, "set_color_temperature", color := Mock(return_value=False))
    monkeypatch.setattr(display, "_rgb_gain_matches_period", Mock(return_value=True))
    now = [100]
    monkeypatch.setattr(display, "time", SimpleNamespace(time=lambda: now[0]))

    def tick():
        now[0] += 1
        return agent.reconcile("working", "day", None, None)

    assert tick() == ("brightness_failed", "color_failed")
    assert tick() == ("brightness_applied", "color_not_due")
    assert tick() == ("below_threshold", "color_not_due")
    assert tick() == ("manual_change", "color_skipped")
    agent._last_color_verify_at -= display.COLOR_REVERIFY_INTERVAL_S
    assert tick() == ("manual_hold", "color_verified")
    assert write.call_count == 2
    assert color.call_count == 1


def test_display_loop_counts_completed_periodic_work(monkeypatch):
    assert "heartbeat" not in inspect.signature(display.run_agent).parameters
    monkeypatch.setattr(display, "_HAS_SBC", True)
    monkeypatch.setattr(display, "detect_monitors", lambda: [])
    for name in ("SunProvider", "SharedState", "LuxProvider", "WsListener",
                 "_bootstrap_state", "Reconciler"):
        monkeypatch.setattr(display, name, Mock())
    display.SharedState.return_value.snapshot.return_value = ("working", "day")
    display.LuxProvider.return_value.snapshot.return_value = (None, None)
    display.Reconciler.return_value.reconcile.return_value = ("manual_hold", "color_not_due")
    monkeypatch.setattr(loop_progress, "LoopProgress", progress := Mock())
    stop = Mock()
    stop.is_set.side_effect = [False, True]
    display.run_agent("http://unused", stop)
    progress.return_value.record.assert_called_once_with("manual_hold", "color_not_due")
    stop.wait.assert_called_once_with(display.RECONCILE_INTERVAL_S)
