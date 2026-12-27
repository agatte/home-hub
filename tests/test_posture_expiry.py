"""Offline freshness comparison. All readings, limits, clocks and Hue calls are synthetic."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend.services.presence_fusion import (
    DEFAULT_FRESHNESS_S,
    PresenceFusion,
    PresenceReading,
)

NOW = datetime(2026, 1, 5, 13, tzinfo=timezone.utc)


def _clocked():
    clock = SimpleNamespace(now=NOW, tick=0)
    fusion = PresenceFusion(clock=SimpleNamespace(
        utc_now=lambda: clock.now, monotonic_ns=lambda: clock.tick,
    ))
    return clock, fusion


@pytest.mark.parametrize("source,zone,detector,posture", [
    ("desktop", "desk", "face", "slouched"),
    ("latitude", "couch", "yolo", "reclined"),
])
@pytest.mark.parametrize("age", [-20, -.001, 0, 7.999, 8, 8.001, 120, 300, 300.001])
def test_location_survives_stalled_posture(source, zone, detector, posture, age):
    now = NOW
    fusion = PresenceFusion(clock=SimpleNamespace(utc_now=lambda: now))
    fusion.on_observation(PresenceReading(source, NOW, True, .99, detector, zone, posture))
    now = NOW + timedelta(seconds=age)
    location = zone if age <= DEFAULT_FRESHNESS_S else None
    assert fusion.latest_zone() == location
    assert fusion.latest_zone_posture() == (location, posture if 0 <= age <= 8 else None)
    if age > 8:
        assert fusion.latest_zone_posture(8) == (None, None)


@pytest.mark.parametrize("source,zone,detector,posture", [
    ("desktop", "desk", "face", "slouched"),
    ("latitude", "couch", "yolo", "reclined"),
])
@pytest.mark.parametrize("delay", [0, 3, 8])
def test_rollback_without_intermediate_poll(source, zone, detector, posture, delay):
    clock, fusion = _clocked()
    row = PresenceReading(source, NOW, True, .99, detector, zone, posture)
    clock.now += timedelta(seconds=delay)
    fusion.on_observation(row)
    clock.tick = (8 - delay) * 1_000_000_000
    clock.now = NOW + timedelta(seconds=8)
    assert fusion.latest_zone_posture() == (zone, posture)
    clock.tick += 1
    clock.now -= timedelta(seconds=4)
    assert fusion.latest_zone_posture() == (zone, None)
    fusion.on_observation(row)
    assert fusion.latest_zone_posture() == (zone, None)
    fusion.on_observation(PresenceReading(source, clock.now, True, .99, detector, zone, posture))
    assert fusion.latest_zone_posture() == (zone, posture)


@pytest.mark.parametrize("wall", [9, 301])
def test_forward_correction_cannot_be_undone_by_rollback(wall):
    clock, fusion = _clocked()
    row = PresenceReading("desktop", NOW, True, .99, "face", "desk", "upright")
    fusion.on_observation(row)
    clock.now += timedelta(seconds=wall)
    clock.tick += 1_000_000
    assert fusion.latest_zone_posture()[1] is None
    clock.now = NOW + timedelta(seconds=4)
    fusion.on_observation(row)
    assert fusion.latest_zone_posture() == ("desk", None)


def test_stalled_winner_never_inherits_unlocalized_posture():
    now = NOW
    fusion = PresenceFusion(clock=SimpleNamespace(utc_now=lambda: now))
    fusion.on_observation(PresenceReading("desktop", NOW, True, .99, "face", "desk", "upright"))
    now += timedelta(seconds=20)
    fusion.on_observation(PresenceReading("latitude", now, True, .99, "yolo", None, "reclined"))
    assert fusion.latest_zone_posture() == ("desk", None)
    fusion.invalidate_source("desktop")
    assert fusion.latest_zone_posture() == (None, None)


def test_future_winner_preserves_location_without_borrowing_other_posture():
    now = NOW
    fusion = PresenceFusion(clock=SimpleNamespace(utc_now=lambda: now))
    fusion.on_observation(PresenceReading("latitude", NOW, True, .99, "yolo", "couch", "reclined"))
    future = NOW + timedelta(seconds=2)
    fusion.on_observation(PresenceReading("desktop", future, True, .99, "face", "desk", "upright"))
    assert fusion.latest_zone() == "desk"
    assert fusion.latest_zone_posture() == ("desk", None)
    now = future + timedelta(seconds=8)
    assert fusion.latest_zone_posture() == ("desk", "upright")
    now += timedelta(milliseconds=1)
    assert fusion.latest_zone_posture() == ("desk", None)
    fusion.on_observation(PresenceReading("latitude", now, True, .99, "yolo", "couch", "reclined"))
    assert fusion.latest_zone_posture() == ("couch", "reclined")
    fusion.invalidate_source("latitude")
    assert fusion.latest_zone_posture() == ("desk", None)
