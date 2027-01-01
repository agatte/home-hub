"""Synthetic observations only. No camera, recorder, network or service startup."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend.services.camera_reporting import reporting_status
from backend.services.presence_fusion import PresenceFusion, PresenceReading


@pytest.fixture
def rig():
    origin = datetime(2026, 1, 1, tzinfo=timezone.utc)
    clock = SimpleNamespace(wall=10, elapsed=10)
    clock.utc_now = lambda: origin + timedelta(seconds=clock.wall)
    clock.monotonic_ns = lambda: round(clock.elapsed * 10**9)
    camera = SimpleNamespace(
        enabled=True, paused=False, presence_authority_ready=True, last_detection="present",
    )
    state = SimpleNamespace(
        bootstrap_ready=True, presence=PresenceFusion(clock=clock),
        automation=SimpleNamespace(current_mode="working", override_mode=None, house_state="home"),
        latitude_camera_configured=True,
        camera_service=SimpleNamespace(get_status=lambda: vars(camera), last_detection_at=None),
    )

    def send(source, present=True, at=10):
        stamp = origin + timedelta(seconds=at)
        if source == "latitude":
            state.camera_service.last_detection_at = stamp
            camera.last_detection = "present" if present else "absent"
        state.presence.on_observation(PresenceReading(
            source=source, captured_at=stamp, face_present=present,
            detection_source="yolo" if source == "latitude" else None,
        ))

    return state, clock, camera, send


def test_only_matching_reports_count_and_nothing_private_is_returned(rig):
    state, _, _, send = rig
    state.heartbeats = {"camera": "healthy", "pc_agent": "healthy"}
    missing = {"desktop": "unavailable", "latitude": "unavailable"}
    assert reporting_status(state) == missing
    send("latitude_streaming")
    send("other")
    assert reporting_status(state) == missing
    send("desktop", False)
    assert reporting_status(state) == {"desktop": "current", "latitude": "unavailable"}
    send("latitude", False)
    assert reporting_status(state) == {"desktop": "current", "latitude": "current"}
    state.presence.invalidate_source("desktop")
    assert reporting_status(state) == {"desktop": "unavailable", "latitude": "current"}
    state.presence.invalidate_source("latitude")
    assert reporting_status(state) == missing
    state.presence = None
    assert reporting_status(state) == missing


def test_window_is_inclusive_charges_delivery_and_does_not_round_or_renew(rig):
    state, clock, _, send = rig
    send("desktop", at=4)
    send("latitude")
    clock.wall = clock.elapsed = 12
    assert reporting_status(state) == {"desktop": "current", "latitude": "current"}
    clock.wall = 12.001
    assert reporting_status(state)["desktop"] == "stale"
    clock.wall, clock.elapsed = 11, 12.001
    send("desktop", at=4)  # A duplicate after UTC correction cannot renew the deadline.
    assert reporting_status(state)["desktop"] == "stale"
    clock.elapsed = 18.001
    assert reporting_status(state)["latitude"] == "stale"
    send("desktop", at=11)
    assert reporting_status(state) == {"desktop": "current", "latitude": "stale"}


def test_invalid_time_and_abstention_are_not_reports(rig):
    state, clock, _, send = rig
    send("desktop", at=11)
    send("latitude")
    assert reporting_status(state) == {"desktop": "unavailable", "latitude": "current"}
    clock.elapsed = 9
    assert reporting_status(state)["latitude"] == "unavailable"
    clock.elapsed = clock.wall = 12
    send("desktop", None, at=12)
    assert reporting_status(state)["desktop"] == "unavailable"


@pytest.mark.parametrize("field", ["current_mode", "override_mode", "house_state"])
def test_sleep_masks_both_even_if_away_or_still_receiving_reports(rig, field):
    state, _, _, send = rig
    state.automation.house_state = "away"
    setattr(state.automation, field, "sleeping")
    send("desktop")
    send("latitude")
    assert reporting_status(state) == {"desktop": "paused", "latitude": "paused"}


@pytest.mark.parametrize("change,expected", [
    ({"enabled": False}, "unavailable"),
    ({"paused": True}, "paused"),
    ({"presence_authority_ready": False}, "unavailable"),
    ({"last_detection": "unknown"}, "unavailable"),
    ({"last_detection": "absent"}, "unavailable"),
])
def test_current_service_must_agree_with_fusion(rig, change, expected):
    state, _, camera, send = rig
    send("desktop")
    send("latitude")
    vars(camera).update(change)
    assert reporting_status(state) == {"desktop": "current", "latitude": expected}


def test_replacement_or_missing_service_and_configuration_do_not_hide_desktop(rig):
    state, _, _, send = rig
    send("desktop")
    send("latitude")
    only_desktop = {"desktop": "current", "latitude": "unavailable"}
    state.latitude_camera_configured = False
    assert reporting_status(state) == only_desktop
    state.latitude_camera_configured = True
    state.camera_service.last_detection_at += timedelta(seconds=1)
    assert reporting_status(state) == only_desktop
    state.camera_service = None
    assert reporting_status(state) == only_desktop
    state.bootstrap_ready = False
    assert reporting_status(state) == {"desktop": "unavailable", "latitude": "unavailable"}
