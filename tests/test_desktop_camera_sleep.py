"""Desktop Sleep privacy, exclusively using synthetic frames and transports."""
from __future__ import annotations

import json
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from backend.services.pc_agent import camera_sleep as cs
from backend.services.pc_agent import emotion_capture as ec
from backend.services.pc_agent import monitor_brightness as mb

URL = "http://test/api/automation/camera-sleep"


def response(value=False, status=200):
    return httpx.Response(status, json={"sleeping": value}, request=httpx.Request("GET", URL))


def grant(gate):
    gate.poll(Mock(get=Mock(return_value=response())), URL)
    assert gate.current() is not None


@pytest.mark.parametrize("value", [True, 0, "false", None, [], {}, "sleeping", 1])
def test_only_explicit_false_can_open(value):
    gate = cs.SleepGate()
    assert gate.current() is None
    grant(gate)
    gate.poll(Mock(get=Mock(return_value=response(value))), URL)
    assert gate.current() is None
    gate._notify({"mode": "working"})
    assert gate.current() is None
    grant(gate)


@pytest.mark.parametrize("error", [httpx.ReadTimeout("timeout"), ValueError("invalid")])
def test_no_authority_on_network_or_json_failure(error):
    gate = cs.SleepGate()
    grant(gate)
    gate.poll(Mock(get=Mock(side_effect=error)), URL)
    assert gate.current() is None
    gate.poll(Mock(get=Mock(return_value=response(False, 404))), URL)
    assert gate.current() is None


def test_absent_or_delayed_renewal_expires(monkeypatch):
    now = [50.0]
    monkeypatch.setattr(cs, "time", SimpleNamespace(monotonic=lambda: now[0]))
    gate = cs.SleepGate()
    grant(gate)
    initial = gate.current()
    now[0] += cs.LEASE_SECONDS
    assert gate.current() is None

    def delayed(*args, **kwargs):
        now[0] += cs.POLL_SECONDS + 0.01
        return response()

    gate.poll(Mock(get=delayed), URL)
    assert gate.current() is None
    grant(gate)
    assert gate.current() != initial


def test_sleep_during_get_disqualifies_earlier_awake_reply():
    gate = cs.SleepGate()
    grant(gate)

    def interrupted(*args, **kwargs):
        gate._notify({"mode": "sleeping"})
        gate._notify({"mode": "working"})
        return response()

    gate.poll(Mock(get=interrupted), URL)
    assert gate.current() is None


class Driver:
    def __init__(self):
        self.thread = threading.get_ident()
        self.released = threading.Event()
        self.reads = 0
        self.closes = 0

    def isOpened(self):
        assert self.thread == threading.get_ident()
        return True

    def read(self):
        assert self.thread == threading.get_ident()
        self.reads += 1
        return True, object()

    def set(self, *args):
        assert self.thread == threading.get_ident()
        return True

    def release(self):
        assert self.thread == threading.get_ident()
        self.closes += 1
        self.released.set()


@pytest.fixture
def camera(monkeypatch):
    gate = cs.SleepGate()
    capture = ec.EmotionCapture("http://test")
    capture._privacy = gate
    capture.set_enabled(emotion=True)
    drivers = []

    def open_camera(index, api):
        drivers.append(Driver())
        return drivers[-1]

    def detect(image):
        return SimpleNamespace(
            face_blendshapes=[[SimpleNamespace(category_name="smile", score=0.2)]],
            face_landmarks=[[SimpleNamespace(x=0.4), SimpleNamespace(x=0.6)]],
        )

    cv2 = SimpleNamespace(
        VideoCapture=open_camera, CAP_DSHOW=1, CAP_PROP_AUTO_EXPOSURE=2,
        CAP_PROP_EXPOSURE=3, COLOR_BGR2RGB=4, cvtColor=lambda frame, code: frame,
    )
    monkeypatch.setitem(sys.modules, "cv2", cv2)
    monkeypatch.setitem(sys.modules, "mediapipe", SimpleNamespace(
        Image=lambda **kwargs: object(), ImageFormat=SimpleNamespace(SRGB=1),
    ))
    monkeypatch.setattr(ec, "_init_face_landmarker", lambda: Mock(detect=detect))
    monkeypatch.setattr(capture._client, "post", Mock(return_value=response()))
    monkeypatch.setattr(capture._client, "get", Mock(side_effect=AssertionError("unexpected GET")))
    try:
        yield capture, gate, drivers
    finally:
        capture.close()


def test_listener_closes_before_display_reconcile_without_another_tick(camera, monkeypatch):
    capture, gate, drivers = camera
    capture.tick()
    assert not drivers
    stop = threading.Event()
    display = Mock()
    listener = mb.WsListener("ws://test/ws", display, Mock(), Mock(), stop)
    ws = Mock()
    ws.recv.return_value = json.dumps({"type": "mode_update", "data": {"mode": "sleeping"}})

    def reconcile(*args):
        stop.set()
        assert gate.current() is None
        assert drivers[0].released.wait(1)
        return False

    display.update.side_effect = reconcile
    # Register the real callback, leaving HTTP polling disabled in this control.
    paused = threading.Event()
    pause = gate._pause

    def initial_pause():
        pause()
        paused.set()

    monkeypatch.setattr(gate, "_pause", initial_pause)
    monkeypatch.setattr(cs, "POLL_SECONDS", 30)
    with gate.watching(Mock(is_emotion_enabled=lambda: False, is_presence_enabled=lambda: False)):
        assert paused.wait(1)
        grant(gate)
        capture.tick()
        assert drivers[0].reads == 1
        listener._recv_loop(ws)
        cs.mode_update({"mode": "working"})
        capture.tick()
        assert len(drivers) == 1
        assert drivers[0].closes == 1
    assert not cs._listeners


def test_no_display_listener_and_a_failed_settings_poll_still_stop_capture(camera, monkeypatch):
    capture, gate, drivers = camera
    allow_sleep = threading.Event()
    started = threading.Event()

    def get(url, **kwargs):
        if url == capture._settings_endpoint:
            raise httpx.ConnectError("settings down")
        assert url == URL
        return response(allow_sleep.is_set())

    poll = gate.poll

    def checked(*args):
        poll(*args)
        started.set()

    monkeypatch.setattr(gate, "poll", checked)

    monkeypatch.setattr(capture._client, "get", get)
    monkeypatch.setattr(cs, "POLL_SECONDS", 0.05)
    with gate.watching(capture):
        assert started.wait(1)
        capture.poll_settings()
        capture.tick()
        assert len(drivers) == 1
        allow_sleep.set()
        assert drivers[0].released.wait(1)
        assert gate.current() is None
        assert not capture.is_capture_needed()


def test_lease_expiry_closes_idle_device_without_another_tick(camera, monkeypatch):
    capture, gate, drivers = camera
    monkeypatch.setattr(cs, "LEASE_SECONDS", 0.20)
    grant(gate)
    capture.tick()
    assert drivers[0].released.wait(0.80)
    assert gate.current() is None


def test_sleep_while_inference_is_stalled_then_wake_discards_old_frame(camera):
    capture, gate, drivers = camera
    grant(gate)
    capture.tick()
    first_model = capture._landmarker
    detect = first_model.detect
    capture._client.post.reset_mock()

    def blocked(image):
        gate._notify({"house_state": "sleeping", "mode": "idle"})
        assert drivers[0].released.wait(1)
        grant(gate)
        return detect(image)

    first_model.detect = blocked
    capture.tick()
    capture._client.post.assert_not_called()
    first_model.close.assert_called_once()
    capture.tick()
    assert capture._landmarker is not first_model
    assert len(drivers) == 2
    capture._client.post.assert_called_once()


def test_sleep_while_already_posting_closes_without_waiting_for_http(camera):
    capture, gate, drivers = camera

    def blocked(*args, **kwargs):
        gate._notify({"mode": "sleeping"})
        assert drivers[0].released.wait(1)
        return response()

    capture._client.post.side_effect = blocked
    grant(gate)
    capture.tick()
    assert drivers[0].closes == 1


def test_no_concurrent_directshow_release_and_no_read_after_sleep():
    gate = cs.SleepGate()
    grant(gate)
    opened = []
    original = Driver.read

    class DuringRead(Driver):
        def read(self):
            gate._notify({"mode": "sleeping"})
            assert not self.released.is_set()
            return original(self)

    def opener():
        opened.append(DuringRead())
        return opened[0]

    camera = cs.CameraHandle(gate, gate.current(), opener)
    try:
        with pytest.raises(cs.CameraPaused):
            camera.read()
        assert opened[0].released.wait(1)
        with pytest.raises(cs.CameraPaused):
            camera.read()
        assert opened[0].reads == 1
    finally:
        camera.release()
    assert opened[0].closes == 1


def test_sleep_during_calibration_settle_releases_and_skips_reads(camera, monkeypatch):
    capture, gate, drivers = camera
    grant(gate)
    capture._calibrate_pending = True

    def settle(seconds):
        assert seconds == 3.0
        gate._notify({"mode": "sleeping"})
        assert drivers[0].released.wait(1)

    monkeypatch.setattr(ec, "time", SimpleNamespace(sleep=settle))
    capture.tick()
    assert drivers[0].reads == 0
    capture._client.post.assert_not_called()


def test_rapid_sleep_wake_always_uses_new_handle(camera):
    capture, gate, drivers = camera
    for i in range(25):
        grant(gate)
        capture.tick()
        assert len(drivers) == i + 1
        gate._notify({"mode": "sleeping"})
        gate._notify({"mode": "sleeping"})
        assert drivers[-1].released.wait(1)
        assert drivers[-1].closes == 1
        capture.tick()
        assert capture._cap is None
    assert capture._client.post.call_count == 25
