"""Capture lifetime tests with no radio or host power changes."""

import subprocess
import sys
import threading
from unittest.mock import Mock

import pytest

from backend.services.night_mail import receiver as radio


@pytest.fixture
def tuner(monkeypatch):
    monkeypatch.setattr(radio, "_linux_bin", lambda mode: "/test")
    monkeypatch.setattr(radio, "_linux_tuner", lambda: (None, None, None))
    monkeypatch.setattr(radio, "health", lambda: {
        "available": dict.fromkeys(radio.FREQUENCIES, True),
        "usb": "detected", "driver": "ok",
    })
    process = Mock()
    monkeypatch.setattr(radio, "_launch", process.start)
    monkeypatch.setattr(radio, "_read", process.read)
    monkeypatch.setattr(radio, "_finish", process.finish)
    return process


@pytest.mark.parametrize("outcome", ["success", "stop", "disconnect", "launch", "cleanup"])
def test_capture_scopes_sleep_hold(monkeypatch, tuner, outcome):
    from contextlib import contextmanager

    steps = []
    event = threading.Event()

    @contextmanager
    def hold(stop):
        assert stop is event
        steps.append("hold")
        try:
            yield Mock(**{"poll.return_value": None})
        finally:
            steps.append("release")

    def start(args):
        steps.append("start")
        if outcome == "launch":
            raise OSError()

    def read(*args):
        steps.append("read")
        if outcome == "disconnect":
            raise radio.ReceiverError("device", "Disconnected")
        if outcome == "stop":
            event.set()

    def finish(process):
        steps.append("finish")
        if outcome == "cleanup":
            raise OSError()

    monkeypatch.setattr(radio, "keep_awake", hold)
    tuner.start.side_effect = start
    tuner.read.side_effect = read
    tuner.finish.side_effect = finish
    if outcome == "success":
        radio.capture("air", 1090000000, 30, event)
    else:
        with pytest.raises(radio.ReceiverError):
            radio.capture("air", 1090000000, 30, event)
    middle = [] if outcome == "launch" else ["read", "finish"]
    assert steps == ["hold", "start", *middle, "release"]
    assert not radio._TUNER.locked()


@pytest.mark.skipif(sys.platform == "win32" and sys.version_info < (3, 12), reason="Windows pipe readiness")
@pytest.mark.parametrize("case", ["normal", "denied", "timeout", "cancel"])
def test_sleep_helper_protocol(monkeypatch, tuner, case):
    popen = subprocess.Popen
    children = []
    stop = threading.Event()

    def simulate(argv, **kwargs):
        assert "--what=sleep" in argv and "--mode=block" in argv
        if case == "denied":
            cmd = [sys.executable, "-c", "raise SystemExit(1)"]
        elif case in ("timeout", "cancel"):
            cmd = [sys.executable, "-c", "import sys; sys.stdin.read()"]
        else:
            cmd = argv[argv.index(sys.executable):]
        children.append(popen(cmd, **kwargs))
        if case == "cancel":
            stop.set()
        return children[-1]

    monkeypatch.setattr(subprocess, "Popen", simulate)
    monkeypatch.setattr(radio, "_HOLD_TIMEOUT", 0.3 if case == "timeout" else 3)
    if case == "normal":
        with radio.keep_awake(stop):
            assert children[0].poll() is None
    else:
        with pytest.raises(radio.ReceiverError) as exc:
            radio.capture("air", 1090000000, 30, stop)
        assert exc.value.code == ("cancelled" if case == "cancel" else "power")
        tuner.start.assert_not_called()
    assert children[0].poll() is not None
    assert children[0].stdin.closed and children[0].stdout.closed


def test_no_hold_until_receiver_ready(monkeypatch, tuner):
    hold = Mock()
    monkeypatch.setattr(radio, "keep_awake", hold)
    monkeypatch.setattr(radio, "health", lambda: {"available": {"air": True}, "usb": "absent"})
    with pytest.raises(radio.ReceiverError, match="Connect the receiver"):
        radio.capture("air", 1090000000, 30, threading.Event())
    hold.assert_not_called()
    tuner.start.assert_not_called()


def test_lost_sleep_hold_stops_capture(monkeypatch):
    monkeypatch.setattr(radio.os, "set_blocking", Mock())
    guard = Mock()
    guard.poll.return_value = 1
    with pytest.raises(radio.ReceiverError) as exc:
        radio._read(Mock(), radio._Listen("air", 1090000000, 30), threading.Event(), None, guard=guard)
    assert exc.value.code == "power"
