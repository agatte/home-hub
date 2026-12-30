"""Synthetic observations through the existing fusion admission path."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend.services.lite_camera_evidence import CameraEvidence
from backend.services.presence_fusion import PresenceFusion, PresenceReading


@pytest.fixture
def scene():
    clock = SimpleNamespace(seconds=10, wall=10)
    origin = datetime(2026, 1, 1, tzinfo=timezone.utc)
    clock.utc_now = lambda: origin + timedelta(seconds=clock.wall)
    clock.monotonic_ns = lambda: round(clock.seconds * 10**9)
    state = SimpleNamespace(presence=PresenceFusion(clock=clock))
    observer = CameraEvidence()

    def emit(zone="couch", kind="yolo", face=True, confidence=0.9, at=10, source="latitude"):
        state.presence.on_observation(PresenceReading(
            source=source, captured_at=origin + timedelta(seconds=at),
            zone=zone, detection_source=kind, face_present=face, face_confidence=confidence,
        ))

    def sample():
        return observer.sample(state, clock.seconds)

    return clock, state.presence, emit, sample


def test_no_camera_or_localization(scene):
    _, _, emit, sample = scene
    assert CameraEvidence().sample(SimpleNamespace(), 5) == (None, None)
    assert sample() == (None, None)
    emit(zone=None)
    emit(None, "segmenter", source="desktop")
    assert sample() == (None, None)


@pytest.mark.parametrize("kind", ["face", "yolo", "pose"])
def test_couch_charges_delivery_delay_and_keeps_original_timestamp(scene, kind):
    clock, fusion, emit, sample = scene
    emit(kind=kind, at=9.5)
    before = fusion.physical_source_generation("latitude")
    deadline = fusion._lifetimes["latitude"].deadline_ns
    assert sample() == ("couch", 9.5)
    clock.seconds, clock.wall = 11.5, 9.8
    assert sample() == ("couch", 9.5)
    assert fusion.physical_source_generation("latitude") == before
    assert fusion._lifetimes["latitude"].deadline_ns == deadline
    emit(kind=kind, at=9.5)
    assert sample() == ("couch", 9.5)
    clock.seconds = 12.5
    assert sample() == (None, None)


def test_expiry_survives_utc_correction(scene):
    clock, _, emit, sample = scene
    emit()
    assert sample() == ("couch", 10)
    clock.wall = 13
    assert sample() == (None, None)
    clock.wall = 11
    assert sample() == (None, None)
    clock.seconds = 11
    emit(at=11)
    assert sample() == ("couch", 11)


@pytest.mark.parametrize("source, zone, kind, face, confidence", [
    ("latitude", "couch", "face", True, 0.69),
    ("latitude", "couch", "face", False, 0.95),
    ("latitude", "couch", "yolo", None, 0.95),
    ("latitude", "couch", "pose", False, 0.95),
    ("latitude", "desk", "face", True, 0.95),
    ("desktop", "desk", "face", False, 0.95),
    ("desktop", "desk", "segmenter", True, 0.95),
    ("desktop", "bed", "face", True, 0.95),
    ("desktop", "couch", "face", True, 0.95),
])
def test_rejects_weak_negative_and_wrong_provenance(scene, source, zone, kind, face, confidence):
    _, _, emit, sample = scene
    emit(zone, kind, face, confidence, source=source)
    assert sample() == (None, None)


def test_current_bed_pose_conflict_and_desk_priority(scene):
    clock, fusion, emit, sample = scene
    emit("bed", "pose", False, source="desktop")
    assert sample() == ("bed", 10)
    emit()
    assert sample() == ("conflict", None)
    clock.seconds = clock.wall = 11
    emit("desk", "face", at=11, source="desktop")
    assert sample() == ("desk", 11)
    fusion.invalidate_source("desktop")
    assert sample() == ("couch", 10)
    emit(face=False, at=11)
    assert sample() == (None, None)


def test_future_or_stale_at_admission(scene):
    _, _, emit, sample = scene
    emit(at=7)
    assert sample() == (None, None)
    emit(at=11)
    assert sample() == (None, None)


def test_future_capture_does_not_revive_or_block_replacement(scene):
    clock, fusion, emit, sample = scene
    emit(at=11)
    assert sample() == (None, None)
    clock.seconds = clock.wall = 11
    assert sample() == (None, None)
    # Fusion discards out-of-order captures until the source is reset.
    fusion.invalidate_source("latitude")
    emit(at=10.9)
    assert sample() == ("couch", 10.9)

    clock.seconds = clock.wall = 11.1
    emit(at=11.1)
    assert sample() == ("couch", 11.1)
