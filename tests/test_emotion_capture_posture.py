"""Tests for the desktop pc_agent's frontal-posture classifier.

The classifier is a pair of pure functions in ``emotion_capture``:

  - ``_compute_head_drop_ratio(pose_landmarks, min_visibility)`` —
    returns the normalized ``(shoulder_mid_y - nose.y) / (hip_mid_y -
    nose.y)`` ratio, or ``None`` when landmarks aren't all visible above
    threshold (or torso geometry is degenerate).
  - ``_classify_posture(head_drop, prior)`` — maps the ratio to
    ``"upright"`` / ``"slouched"`` / ``None`` via a 0.46/0.54 dead-band
    that preserves ``prior`` between the bands.

MediaPipe isn't required to test these — synthetic landmark objects
expose the same ``.x``/``.y``/``.visibility`` attributes.
"""
from __future__ import annotations

from dataclasses import dataclass

import pytest

from backend.services.pc_agent.emotion_capture import (
    HEAD_ABOVE_SHOULDER_SLOUCHED_MAX,
    HEAD_ABOVE_SHOULDER_UPRIGHT_MIN,
    DESKTOP_DESK_MIN_FACE_WIDTH,
    POSE_LEFT_HIP,
    POSE_LEFT_SHOULDER,
    POSE_NOSE,
    POSE_RIGHT_HIP,
    POSE_RIGHT_SHOULDER,
    POSTURE_HYSTERESIS_FRAMES,
    POSTURE_SLOUCHED,
    POSTURE_UPRIGHT,
    _classify_desktop_zone,
    _face_mesh_width,
    _classify_posture,
    _classify_posture_from_shoulders,
    _compute_head_above_shoulders_ratio,
    _compute_head_drop_ratio,
)


@dataclass
class _Landmark:
    """Minimal stand-in for MediaPipe's NormalizedLandmark."""

    x: float
    y: float
    visibility: float = 0.95


def _make_pose(
    nose_y: float,
    shoulder_y: float,
    hip_y: float,
    visibility: float = 0.95,
    hip_visibility: float | None = None,
) -> list[_Landmark]:
    """Build a 33-element landmark list with the five indices we use."""
    hip_v = hip_visibility if hip_visibility is not None else visibility
    landmarks = [_Landmark(x=0.5, y=0.5, visibility=0.0) for _ in range(33)]
    landmarks[POSE_NOSE] = _Landmark(x=0.5, y=nose_y, visibility=visibility)
    landmarks[POSE_LEFT_SHOULDER] = _Landmark(
        x=0.4, y=shoulder_y, visibility=visibility,
    )
    landmarks[POSE_RIGHT_SHOULDER] = _Landmark(
        x=0.6, y=shoulder_y, visibility=visibility,
    )
    landmarks[POSE_LEFT_HIP] = _Landmark(x=0.42, y=hip_y, visibility=hip_v)
    landmarks[POSE_RIGHT_HIP] = _Landmark(x=0.58, y=hip_y, visibility=hip_v)
    return landmarks


# ---------------------------------------------------------------------------
# _compute_head_drop_ratio
# ---------------------------------------------------------------------------


def test_upright_geometry_yields_low_ratio() -> None:
    # Head at top, shoulders ~1/3 down torso, hips at bottom →
    # ratio (shoulder - nose) / (hip - nose) ≈ 0.4
    pose = _make_pose(nose_y=0.20, shoulder_y=0.40, hip_y=0.70)
    ratio = _compute_head_drop_ratio(pose)
    assert ratio is not None
    assert ratio == pytest.approx(0.40, abs=0.01)


def test_slouched_geometry_yields_high_ratio() -> None:
    # Head dropped close to shoulder line → ratio ~0.6 (head sits low
    # in the torso bbox)
    pose = _make_pose(nose_y=0.35, shoulder_y=0.55, hip_y=0.70)
    ratio = _compute_head_drop_ratio(pose)
    assert ratio is not None
    assert ratio == pytest.approx((0.55 - 0.35) / (0.70 - 0.35), abs=0.001)
    assert ratio > 0.54


def test_low_visibility_returns_none() -> None:
    pose = _make_pose(nose_y=0.2, shoulder_y=0.4, hip_y=0.7, visibility=0.3)
    assert _compute_head_drop_ratio(pose) is None


def test_low_hip_visibility_returns_none() -> None:
    # Latitude's pattern: hips often the weak landmark. We should also
    # bail when only the hips are weak.
    pose = _make_pose(
        nose_y=0.2, shoulder_y=0.4, hip_y=0.7,
        visibility=0.95, hip_visibility=0.4,
    )
    assert _compute_head_drop_ratio(pose) is None


def test_degenerate_torso_returns_none() -> None:
    # Hip at or above nose — anatomically impossible / misdetection.
    pose = _make_pose(nose_y=0.6, shoulder_y=0.5, hip_y=0.6)
    assert _compute_head_drop_ratio(pose) is None


def test_none_input_returns_none() -> None:
    assert _compute_head_drop_ratio(None) is None


def test_empty_landmarks_list_returns_none() -> None:
    assert _compute_head_drop_ratio([]) is None


def test_min_visibility_param_is_respected() -> None:
    pose = _make_pose(nose_y=0.2, shoulder_y=0.4, hip_y=0.7, visibility=0.5)
    # Default threshold 0.6 → None
    assert _compute_head_drop_ratio(pose) is None
    # Loosened threshold → returns a value
    assert _compute_head_drop_ratio(pose, min_visibility=0.4) is not None


# ---------------------------------------------------------------------------
# _classify_posture
# ---------------------------------------------------------------------------


def test_clearly_upright_returns_upright_high_confidence() -> None:
    posture, conf = _classify_posture(head_drop=0.35, prior=None)
    assert posture == POSTURE_UPRIGHT
    # 0.50 - 0.35 = 0.15 → 0.15 * 5 = 0.75
    assert conf == pytest.approx(0.75, abs=0.001)


def test_clearly_slouched_returns_slouched_high_confidence() -> None:
    posture, conf = _classify_posture(head_drop=0.60, prior=None)
    assert posture == POSTURE_SLOUCHED
    assert conf == pytest.approx(0.50, abs=0.001)


def test_dead_band_with_prior_upright_keeps_upright() -> None:
    posture, conf = _classify_posture(head_drop=0.48, prior=POSTURE_UPRIGHT)
    assert posture == POSTURE_UPRIGHT
    # Confidence reflects how close to the boundary we are
    assert conf is not None
    assert conf == pytest.approx(0.10, abs=0.001)


def test_dead_band_with_prior_slouched_keeps_slouched() -> None:
    posture, _ = _classify_posture(head_drop=0.52, prior=POSTURE_SLOUCHED)
    assert posture == POSTURE_SLOUCHED


def test_dead_band_with_no_prior_returns_none() -> None:
    posture, conf = _classify_posture(head_drop=0.50, prior=None)
    assert posture is None
    # Confidence shouldn't leak a value when posture is None — caller
    # uses both fields together
    assert conf is None


def test_upright_boundary_inclusive() -> None:
    posture, _ = _classify_posture(head_drop=0.46, prior=None)
    assert posture == POSTURE_UPRIGHT


def test_slouched_boundary_inclusive() -> None:
    posture, _ = _classify_posture(head_drop=0.54, prior=None)
    assert posture == POSTURE_SLOUCHED


def test_transitions_through_dead_band() -> None:
    """A real slouching motion: ratio walks from 0.35 to 0.60.

    Mimics what the agent will see at the 2s capture cadence. The
    classifier's job is just per-tick mapping — the 3-frame streak
    hysteresis lives in the EmotionCapture instance, not here.
    """
    prior: str | None = None
    samples = [0.35, 0.40, 0.45, 0.50, 0.55, 0.60]
    results = []
    for head_drop in samples:
        posture, _ = _classify_posture(head_drop, prior=prior)
        # The classifier doesn't update prior — the caller does. Mimic that.
        if posture is not None:
            prior = posture
        results.append(posture)
    assert results == [
        POSTURE_UPRIGHT,
        POSTURE_UPRIGHT,
        POSTURE_UPRIGHT,
        POSTURE_UPRIGHT,  # 0.50 → dead-band, prior=upright kept
        POSTURE_SLOUCHED,
        POSTURE_SLOUCHED,
    ]


def test_none_input_returns_none_tuple() -> None:
    assert _classify_posture(head_drop=None, prior=POSTURE_UPRIGHT) == (
        None, None,
    )


def test_hysteresis_constant_exists_for_caller_reference() -> None:
    # Documents the contract that the caller (EmotionCapture.tick) is
    # expected to apply a frame-streak gate on top of this classifier.
    assert POSTURE_HYSTERESIS_FRAMES == 3


# ---------------------------------------------------------------------------
# Shoulder-anchored fallback (Commit 2.5) — used when hips aren't visible
# ---------------------------------------------------------------------------


def test_head_above_shoulders_works_without_hips() -> None:
    """The defining case: hips at near-zero visibility (the empirical
    2026-05-18 pose-diag reading was vis(lh=0.01 rh=0.01)) should still
    yield a ratio because the fallback doesn't consult hips."""
    pose = _make_pose(
        nose_y=0.20, shoulder_y=0.40, hip_y=0.70,
        visibility=0.95, hip_visibility=0.01,
    )
    ratio = _compute_head_above_shoulders_ratio(pose)
    assert ratio is not None
    # Upright geometry: nose at 0.20, shoulders at 0.40, shoulder
    # width = |0.6 - 0.4| = 0.20 (from _make_pose's hardcoded x coords)
    # ratio = (0.40 - 0.20) / 0.20 = 1.0
    assert ratio == pytest.approx(1.0, abs=0.01)


def test_head_above_shoulders_returns_none_on_low_shoulder_visibility() -> None:
    pose = _make_pose(nose_y=0.2, shoulder_y=0.4, hip_y=0.7, visibility=0.3)
    assert _compute_head_above_shoulders_ratio(pose) is None


def test_head_above_shoulders_returns_none_on_low_nose_visibility() -> None:
    pose = _make_pose(nose_y=0.2, shoulder_y=0.4, hip_y=0.7)
    pose[POSE_NOSE].visibility = 0.2  # type: ignore[attr-defined]
    assert _compute_head_above_shoulders_ratio(pose) is None


def test_head_above_shoulders_returns_none_on_degenerate_shoulders() -> None:
    # Coincident shoulders → shoulder_width ≈ 0 → undefined ratio
    pose = _make_pose(nose_y=0.2, shoulder_y=0.4, hip_y=0.7)
    # Force shoulders to coincide
    pose[POSE_LEFT_SHOULDER].x = 0.5  # type: ignore[attr-defined]
    pose[POSE_RIGHT_SHOULDER].x = 0.5  # type: ignore[attr-defined]
    assert _compute_head_above_shoulders_ratio(pose) is None


def test_head_above_shoulders_none_input() -> None:
    assert _compute_head_above_shoulders_ratio(None) is None


def test_classify_from_shoulders_clearly_upright() -> None:
    # Ratio well above the upright_min threshold (0.55 default)
    posture, conf = _classify_posture_from_shoulders(
        ratio=HEAD_ABOVE_SHOULDER_UPRIGHT_MIN + 0.15, prior=None,
    )
    assert posture == POSTURE_UPRIGHT
    assert conf is not None and conf > 0.5


def test_classify_from_shoulders_clearly_slouched() -> None:
    # Ratio well below the slouched_max threshold (0.45 default)
    posture, conf = _classify_posture_from_shoulders(
        ratio=HEAD_ABOVE_SHOULDER_SLOUCHED_MAX - 0.15, prior=None,
    )
    assert posture == POSTURE_SLOUCHED
    assert conf is not None and conf > 0.5


def test_classify_from_shoulders_dead_band_preserves_prior() -> None:
    # Pick a ratio strictly between SLOUCHED_MAX and UPRIGHT_MIN so the
    # dead-band path fires. The exact value of THRESHOLD_CENTER (0.40
    # post-tuning) lives strictly inside that band.
    mid_band = (
        HEAD_ABOVE_SHOULDER_SLOUCHED_MAX + HEAD_ABOVE_SHOULDER_UPRIGHT_MIN
    ) / 2.0
    posture, _ = _classify_posture_from_shoulders(ratio=mid_band, prior=POSTURE_UPRIGHT)
    assert posture == POSTURE_UPRIGHT
    posture, _ = _classify_posture_from_shoulders(ratio=mid_band, prior=POSTURE_SLOUCHED)
    assert posture == POSTURE_SLOUCHED
    posture, _ = _classify_posture_from_shoulders(ratio=mid_band, prior=None)
    assert posture is None


def test_classify_from_shoulders_boundaries_inclusive() -> None:
    # Boundary on the upright side
    posture, _ = _classify_posture_from_shoulders(
        ratio=HEAD_ABOVE_SHOULDER_UPRIGHT_MIN, prior=None,
    )
    assert posture == POSTURE_UPRIGHT
    # Boundary on the slouched side
    posture, _ = _classify_posture_from_shoulders(
        ratio=HEAD_ABOVE_SHOULDER_SLOUCHED_MAX, prior=None,
    )
    assert posture == POSTURE_SLOUCHED


def test_classify_from_shoulders_none_input() -> None:
    assert _classify_posture_from_shoulders(ratio=None, prior=POSTURE_UPRIGHT) == (
        None, None,
    )


def test_fallback_sign_flipped_from_primary() -> None:
    """Sanity check: the two classifiers use opposite sign conventions.

    head_drop HIGH → slouched (head dropped low in torso bbox).
    shoulder-anchored HIGH → upright (head well above shoulders).
    A regression that mixed them up would produce upside-down results.
    """
    # Primary: high ratio → slouched
    posture, _ = _classify_posture(head_drop=0.65, prior=None)
    assert posture == POSTURE_SLOUCHED
    # Fallback: high ratio → upright
    posture, _ = _classify_posture_from_shoulders(ratio=0.65, prior=None)
    assert posture == POSTURE_UPRIGHT


# ---------------------------------------------------------------------------
# Desktop bedroom-zone localization
# ---------------------------------------------------------------------------


def _make_zone_pose(
    *, left_x: float, right_x: float, visible: int = 17,
) -> list[_Landmark]:
    landmarks = [_Landmark(x=0.5, y=0.7, visibility=0.0) for _ in range(33)]
    for i in range(min(visible, len(landmarks))):
        landmarks[i].visibility = 0.95
    landmarks[POSE_LEFT_SHOULDER] = _Landmark(
        x=left_x, y=0.63, visibility=0.95,
    )
    landmarks[POSE_RIGHT_SHOULDER] = _Landmark(
        x=right_x, y=0.63, visibility=0.95,
    )
    return landmarks


def test_desktop_zone_close_face_is_desk() -> None:
    assert _classify_desktop_zone(
        True, None, face_width=DESKTOP_DESK_MIN_FACE_WIDTH + 0.02,
    ) == "desk"


def test_desktop_zone_distant_face_does_not_invent_desk() -> None:
    assert _classify_desktop_zone(True, None, face_width=0.08) is None


def test_desktop_zone_distant_face_can_still_use_bed_pose() -> None:
    pose = _make_zone_pose(left_x=0.098, right_x=0.166)
    assert _classify_desktop_zone(True, pose, face_width=0.08) == "bed"


def test_face_mesh_width_uses_normalized_bounds() -> None:
    face = [
        _Landmark(x=0.40, y=0.5),
        _Landmark(x=0.62, y=0.5),
        _Landmark(x=0.51, y=0.5),
    ]
    assert _face_mesh_width(face) == pytest.approx(0.22)


def test_desktop_zone_truth_table_bed_geometry() -> None:
    # Preserved 2026-05-21 Bed capture: span≈0.068, center_x≈0.132.
    pose = _make_zone_pose(left_x=0.098, right_x=0.166)
    assert _classify_desktop_zone(False, pose) == "bed"


def test_desktop_zone_truth_table_desk_geometry_abstains_without_face() -> None:
    # Preserved Desk capture: span≈0.471, center_x≈0.487.
    pose = _make_zone_pose(left_x=0.251, right_x=0.722)
    assert _classify_desktop_zone(False, pose) is None


def test_desktop_zone_small_body_wrong_side_abstains() -> None:
    pose = _make_zone_pose(left_x=0.66, right_x=0.73)
    assert _classify_desktop_zone(False, pose) is None


def test_desktop_zone_requires_enough_visible_landmarks() -> None:
    pose = _make_zone_pose(left_x=0.098, right_x=0.166, visible=4)
    assert _classify_desktop_zone(False, pose) is None


def test_desktop_zone_hysteresis_bed_then_immediate_desk() -> None:
    from backend.services.pc_agent.emotion_capture import EmotionCapture

    agent = EmotionCapture("http://test:8000")
    try:
        assert agent._update_zone_candidate("bed") is None
        assert agent._update_zone_candidate("bed") is None
        assert agent._update_zone_candidate("bed") == "bed"
        assert agent._update_zone_candidate("desk", immediate=True) == "desk"
    finally:
        agent.close()


def test_desktop_zone_hysteresis_clears_after_sustained_absence() -> None:
    from backend.services.pc_agent.emotion_capture import EmotionCapture

    agent = EmotionCapture("http://test:8000")
    try:
        agent._update_zone_candidate("desk", immediate=True)
        assert agent._update_zone_candidate(None) == "desk"
        assert agent._update_zone_candidate(None) == "desk"
        assert agent._update_zone_candidate(None) is None
    finally:
        agent.close()


@pytest.mark.parametrize(
    ("candidate_zone", "committed_zone"),
    [("bed", "bed"), ("bed", "desk"), (None, "desk"), (None, None)],
)
def test_desk_posture_cannot_escape_qualified_desk(
    candidate_zone: str | None, committed_zone: str | None,
) -> None:
    from backend.services.pc_agent.emotion_capture import EmotionCapture

    agent = EmotionCapture("http://test:8000")
    pose = _make_pose(nose_y=0.20, shoulder_y=0.40, hip_y=0.70)
    try:
        for _ in range(POSTURE_HYSTERESIS_FRAMES):
            posture, confidence = agent._observe_desk_posture(
                candidate_zone="desk", committed_zone="desk",
                face_present=True, pose_landmarks=pose,
            )
        assert posture == POSTURE_UPRIGHT
        assert confidence is not None
        assert agent._observe_desk_posture(
            candidate_zone=candidate_zone, committed_zone=committed_zone,
            face_present=True, pose_landmarks=pose,
        ) == (None, None)
        assert agent._posture_committed is None
        assert agent._posture_confidence is None
        assert agent._posture_candidate_streak == 0
        for _ in range(POSTURE_HYSTERESIS_FRAMES - 1):
            assert agent._observe_desk_posture(
                candidate_zone="desk", committed_zone="desk",
                face_present=True, pose_landmarks=pose,
            ) == (None, None)
        assert agent._observe_desk_posture(
            candidate_zone="desk", committed_zone="desk",
            face_present=True, pose_landmarks=pose,
        )[0] == POSTURE_UPRIGHT
    finally:
        agent.close()


def test_desk_posture_abstains_without_face_or_pose() -> None:
    from backend.services.pc_agent.emotion_capture import EmotionCapture

    agent = EmotionCapture("http://test:8000")
    pose = _make_pose(nose_y=0.20, shoulder_y=0.40, hip_y=0.70)
    try:
        for _ in range(POSTURE_HYSTERESIS_FRAMES):
            agent._observe_desk_posture(
                candidate_zone="desk", committed_zone="desk",
                face_present=True, pose_landmarks=pose,
            )
        assert agent._observe_desk_posture(
            candidate_zone="desk", committed_zone="desk",
            face_present=False, pose_landmarks=pose,
        ) == (None, None)
        assert agent._observe_desk_posture(
            candidate_zone="desk", committed_zone="desk",
            face_present=True, pose_landmarks=None,
        ) == (None, None)
    finally:
        agent.close()


@pytest.mark.parametrize("loss", ["invisible", "incomplete", "contrary", "invalid"])
def test_no_republished_desk_posture_without_matching_frame(loss):
    from backend.services.pc_agent.emotion_capture import EmotionCapture

    agent = EmotionCapture("http://test:8000")
    upright = _make_pose(.2, .4, .7)
    lost = {
        "invisible": _make_pose(.2, .4, .7, visibility=0),
        "incomplete": upright[:5],
        "contrary": _make_pose(.2, .5, .7),
        "invalid": _make_pose(float("nan"), .4, .7),
    }[loss]

    def observe(frame):
        return agent._observe_desk_posture(
            candidate_zone="desk", committed_zone="desk",
            face_present=True, pose_landmarks=frame,
        )

    try:
        for _ in range(POSTURE_HYSTERESIS_FRAMES):
            label, confidence = observe(upright)
        assert label == POSTURE_UPRIGHT and confidence is not None
        # An old commitment can survive a brief miss internally. It must
        # never acquire the current frame's timestamp in the outgoing report.
        for _ in range(POSTURE_HYSTERESIS_FRAMES - 1):
            assert observe(lost) == (None, None)
        if loss == "contrary":
            assert observe(lost)[0] == POSTURE_SLOUCHED
        else:
            assert observe(upright)[0] == POSTURE_UPRIGHT
    finally:
        agent.close()
