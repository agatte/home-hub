"""Tests for ConfidenceFusion ensemble math.

Companion to test_fusion_factors.py which covers input-sanitization and
constellation plumbing. This file locks down the actual fusion decision
logic: staleness filtering, weight normalization, late-night decay, mode
scoring, agreement, threshold gates, and weight-learning math.
"""

from datetime import datetime, timedelta, timezone

import pytest

from backend.services.ml import confidence_fusion
from backend.services.ml.confidence_fusion import (
    AUTO_APPLY_THRESHOLD,
    DEFAULT_WEIGHTS,
    OVERRIDE_THRESHOLD,
    SIGNAL_SOURCES,
    STALE_SIGNAL_SECONDS,
    SUGGEST_THRESHOLD,
    WEIGHT_FLOOR_FRACTION,
    ConfidenceFusion,
    Signal,
)


@pytest.fixture(autouse=True)
def _force_daytime(monkeypatch):
    """Force _is_late_night_local() to False for every test so the
    process-lane decay (active 22:00–06:00) doesn't silently skew weight
    math when the test suite runs in off-hours. TestLateNightDecay
    overrides this with its own monkeypatch."""
    monkeypatch.setattr(
        confidence_fusion, "_is_late_night_local", lambda: False,
    )


def _age_signal(fusion: ConfidenceFusion, source: str, seconds: float) -> None:
    """Backdate an already-reported signal by `seconds` from now."""
    sig = fusion._signals[source]
    fusion._signals[source] = Signal(
        source=sig.source,
        mode=sig.mode,
        confidence=sig.confidence,
        timestamp=datetime.now(timezone.utc) - timedelta(seconds=seconds),
        factors=sig.factors,
    )


class TestStaleness:
    """Signals older than STALE_SIGNAL_SECONDS are filtered out of the
    active set. Stale lanes still appear in the `signals` detail dict but
    never contribute to the fusion math.

    report_signal always stamps now(), so these tests reconstruct the
    underlying Signal with a backdated timestamp.
    """

    def test_signal_older_than_threshold_is_excluded(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 0.9)
        _age_signal(fusion, "process", STALE_SIGNAL_SECONDS + 1)
        assert fusion.compute_fusion() is None

    def test_signal_just_under_threshold_is_still_active(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 0.9)
        _age_signal(fusion, "process", STALE_SIGNAL_SECONDS - 1)
        result = fusion.compute_fusion()
        assert result is not None
        assert result["fused_mode"] == "working"

    def test_all_stale_returns_none(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 0.9)
        fusion.report_signal("camera", "idle", 0.8)
        _age_signal(fusion, "process", STALE_SIGNAL_SECONDS + 1)
        _age_signal(fusion, "camera", STALE_SIGNAL_SECONDS + 1)
        assert fusion.compute_fusion() is None

    def test_stale_signal_detail_marked_stale_and_disagreeing(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 0.9)
        fusion.report_signal("camera", "working", 0.8)
        _age_signal(fusion, "process", STALE_SIGNAL_SECONDS + 1)
        result = fusion.compute_fusion()
        assert result is not None
        proc = result["signals"]["process"]
        assert proc["stale"] is True
        assert proc["vote_status"] == "stale"
        assert proc["agrees"] is False  # False even though mode would match
        assert proc["last_update"] is not None
        assert proc["mode"] == "working"


class TestWeightNormalization:
    def test_single_active_signal_normalized_to_one(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("camera", "idle", 0.77)
        result = fusion.compute_fusion()
        assert result is not None
        assert result["fused_mode"] == "idle"
        # Single active signal: normalized weight = 1.0, score = 0.77
        assert result["fused_confidence"] == pytest.approx(0.77, abs=1e-4)

    def test_stale_weight_redistributed_to_active(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 1.0)
        fusion.report_signal("camera", "working", 0.6)
        fusion.report_signal("audio_ml", "gaming", 1.0)
        before = fusion.compute_fusion()
        _age_signal(fusion, "audio_ml", STALE_SIGNAL_SECONDS + 1)
        result = fusion.compute_fusion()

        process, camera = DEFAULT_WEIGHTS["process"], DEFAULT_WEIGHTS["camera"]
        assert result["fused_mode"] == "working"
        assert result["available_weight_capacity"] == pytest.approx(process + camera)
        assert result["fused_confidence"] == pytest.approx(
            (process + 0.6 * camera) / (process + camera), abs=1e-4,
        )
        assert result["fused_confidence"] > before["fused_confidence"]

    def test_unreported_lanes_contribute_nothing(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "gaming", 0.6)
        result = fusion.compute_fusion()
        assert result is not None
        assert result["fused_confidence"] == pytest.approx(0.6, abs=1e-4)
        for src in ("camera", "audio_ml", "rule_engine"):
            assert result["signals"][src]["mode"] is None


class TestLateNightDecay:
    def test_solo_process_at_night_still_reaches_full_confidence(self, monkeypatch):
        """With only the process lane reporting, late-night decay scales
        its pre-normalization weight but after redistribution it's still
        the only voter → normalized weight = 1.0."""
        monkeypatch.setattr(
            confidence_fusion, "_is_late_night_local", lambda: True,
        )
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 0.8)
        result = fusion.compute_fusion()
        assert result["fused_mode"] == "working"
        assert result["fused_confidence"] == pytest.approx(0.8, abs=1e-4)

    def test_night_decay_flips_winner(self, monkeypatch):
        """process (0.438) alone vs camera (0.250) + rule_engine (0.125):
        - day:   process=0.438 > combined=0.375 → working wins
        - night: process*0.6=0.263 < combined=0.375 → relax wins
        """
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 1.0)
        fusion.report_signal("camera", "relax", 1.0)
        fusion.report_signal("rule_engine", "relax", 1.0)

        monkeypatch.setattr(
            confidence_fusion, "_is_late_night_local", lambda: False,
        )
        assert fusion.compute_fusion()["fused_mode"] == "working"

        monkeypatch.setattr(
            confidence_fusion, "_is_late_night_local", lambda: True,
        )
        assert fusion.compute_fusion()["fused_mode"] == "relax"

    def test_decay_only_touches_process_lane(self, monkeypatch):
        """Night flag on, but process never reports. Camera+audio_ml
        both vote relax at conf 0.5 — their weights must NOT be decayed,
        so the fused confidence stays 0.5."""
        monkeypatch.setattr(
            confidence_fusion, "_is_late_night_local", lambda: True,
        )
        fusion = ConfidenceFusion()
        fusion.report_signal("camera", "relax", 0.5)
        fusion.report_signal("audio_ml", "relax", 0.5)
        result = fusion.compute_fusion()
        assert result["fused_mode"] == "relax"
        assert result["fused_confidence"] == pytest.approx(0.5, abs=1e-4)


class TestModeScoring:
    def test_same_mode_votes_sum(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 1.0)
        fusion.report_signal("camera", "working", 1.0)
        result = fusion.compute_fusion()
        assert result["fused_confidence"] == pytest.approx(1.0, abs=1e-4)

    def test_higher_weighted_score_wins_not_mode_priority(self):
        """Automation engine's mode priority puts gaming (5) above idle (1),
        but fusion uses weighted score only. camera+audio_ml for idle must
        outweigh rule_engine for gaming."""
        fusion = ConfidenceFusion()
        fusion.report_signal("camera", "idle", 1.0)       # 0.164
        fusion.report_signal("audio_ml", "idle", 1.0)     # 0.123
        fusion.report_signal("rule_engine", "gaming", 1.0)  # 0.082
        result = fusion.compute_fusion()
        assert result["fused_mode"] == "idle"

    def test_fused_confidence_rounded_to_four_decimals(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 1.0 / 3.0)
        result = fusion.compute_fusion()
        assert result["fused_confidence"] == 0.3333

    def test_confidence_clamped_on_report(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 1.5)
        fusion.report_signal("camera", "relax", -0.5)
        result = fusion.compute_fusion()
        # Clamped: process=1.0, camera=0.0. Working wins on non-zero vote.
        assert result["fused_mode"] == "working"
        assert result["signals"]["process"]["confidence"] == 1.0
        assert result["signals"]["camera"]["confidence"] == 0.0


class TestAgreement:
    def test_three_of_three_agreement_is_one(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 1.0)
        fusion.report_signal("camera", "working", 1.0)
        fusion.report_signal("audio_ml", "working", 1.0)
        result = fusion.compute_fusion()
        assert result["agreement"] == 1.0

    def test_three_of_four_agreement_uses_weighted_support(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 1.0)
        fusion.report_signal("camera", "working", 1.0)
        fusion.report_signal("audio_ml", "working", 1.0)
        fusion.report_signal("rule_engine", "idle", 1.0)
        result = fusion.compute_fusion()
        assert result["fused_mode"] == "working"
        expected = DEFAULT_WEIGHTS["process"] + DEFAULT_WEIGHTS["camera"] + DEFAULT_WEIGHTS["audio_ml"]
        assert result["agreement"] == pytest.approx(expected, abs=1e-4)
        assert result["consensus"] == pytest.approx(expected, abs=1e-4)
        assert result["coverage"] == 1.0
        assert result["schema_version"] == 2
        assert result["agreement_semantics"] == "support_consensus_v2"

    def test_stale_signals_excluded_from_agreement_denominator(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 1.0)
        fusion.report_signal("camera", "working", 1.0)
        fusion.report_signal("audio_ml", "idle", 1.0)
        _age_signal(fusion, "audio_ml", STALE_SIGNAL_SECONDS + 1)
        result = fusion.compute_fusion()
        # Active: {process, camera} both vote working → 2/2 = 1.0
        assert result["agreement"] == 1.0


class TestEvidenceSemantics:
    def test_zero_confidence_lane_abstains_instead_of_agreeing(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 1.0)
        fusion.report_signal("camera", "working", 0.0)
        result = fusion.compute_fusion()
        assert result["fused_mode"] == "working"
        assert result["consensus"] == 1.0
        assert result["contributor_count"] == 1
        assert result["abstention_count"] == 1
        assert result["signals"]["camera"]["vote_status"] == "abstains"
        assert result["signals"]["camera"]["agrees"] is None
        expected_coverage = DEFAULT_WEIGHTS["process"] / (DEFAULT_WEIGHTS["process"] + DEFAULT_WEIGHTS["camera"])
        assert result["coverage"] == pytest.approx(expected_coverage, abs=1e-4)

    def test_partial_conflicting_support_separates_consensus_from_coverage(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 1.0)
        fusion.report_signal("camera", "working", 0.0)
        fusion.report_signal("audio_ml", "idle", 0.5)
        result = fusion.compute_fusion()
        win = DEFAULT_WEIGHTS["process"]
        other = DEFAULT_WEIGHTS["audio_ml"] * 0.5
        capacity = DEFAULT_WEIGHTS["process"] + DEFAULT_WEIGHTS["camera"] + DEFAULT_WEIGHTS["audio_ml"]
        assert result["consensus"] == pytest.approx(win / (win + other), abs=1e-4)
        assert result["coverage"] == pytest.approx((win + other) / capacity, abs=1e-4)
        assert result["signals"]["process"]["vote_status"] == "agrees"
        assert result["signals"]["audio_ml"]["vote_status"] == "disagrees"
        assert result["signals"]["camera"]["vote_status"] == "abstains"

    def test_all_zero_active_evidence_is_explicitly_insufficient(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 0.0)
        fusion.report_signal("camera", "idle", 0.0)
        result = fusion.compute_fusion()
        assert result is not None
        assert result["evidence_status"] == "insufficient"
        assert result["fused_mode"] is None
        assert result["fused_confidence"] == 0.0
        assert result["consensus"] == 0.0
        assert result["coverage"] == 0.0
        assert result["contributor_count"] == 0
        assert result["abstention_count"] == 2
        assert result["auto_apply"] is False
        assert result["can_override"] is False
        assert result["signals"]["process"]["vote_status"] == "abstains"
        assert result["signals"]["camera"]["vote_status"] == "abstains"


class TestThresholdGates:
    def test_auto_apply_fires_at_exact_threshold(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", AUTO_APPLY_THRESHOLD)
        result = fusion.compute_fusion()
        assert result["fused_confidence"] == AUTO_APPLY_THRESHOLD
        assert result["auto_apply"] is True
        assert result["can_override"] is True

    def test_auto_apply_blocked_just_below_threshold(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 0.949)
        result = fusion.compute_fusion()
        assert result["fused_confidence"] == 0.949
        assert result["auto_apply"] is False
        # Still above OVERRIDE_THRESHOLD (0.92) with full agreement.
        assert result["can_override"] is True

    def test_can_override_requires_both_confidence_and_agreement(self):
        """All 4 lanes agree at conf 0.92 → fused=0.92, agreement=1.0 —
        clears the override gate but not the auto-apply gate."""
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "working", 0.92)
        fusion.report_signal("camera", "working", 0.92)
        fusion.report_signal("audio_ml", "working", 0.92)
        fusion.report_signal("rule_engine", "working", 0.92)
        result = fusion.compute_fusion()
        assert result["fused_mode"] == "working"
        assert result["fused_confidence"] == pytest.approx(0.92, abs=1e-4)
        assert result["agreement"] == 1.0
        assert result["can_override"] is True
        assert result["auto_apply"] is False  # 0.92 < 0.95

    def test_can_override_shadow_gate_uses_support_consensus(self):
        fusion = ConfidenceFusion()
        fusion._weights = {
            "process":     0.50,
            "camera":      0.25,
            "audio_ml":    0.17,
            "rule_engine": 0.08,
        }
        fusion.report_signal("process", "working", 1.0)
        fusion.report_signal("camera", "working", 1.0)
        fusion.report_signal("audio_ml", "working", 1.0)
        fusion.report_signal("rule_engine", "gaming", 1.0)
        result = fusion.compute_fusion()
        assert result["fused_mode"] == "working"
        assert result["fused_confidence"] == pytest.approx(0.92, abs=1e-4)
        assert result["agreement"] == pytest.approx(0.92, abs=1e-4)
        assert result["can_override"] is True


class TestWeightLearning:
    def test_uniform_accuracy_produces_equal_weights(self):
        fusion = ConfidenceFusion()
        fusion.update_weights_from_accuracy({src: 0.8 for src in SIGNAL_SOURCES})
        expected = 1.0 / len(SIGNAL_SOURCES)
        for src in SIGNAL_SOURCES:
            assert fusion._weights[src] == pytest.approx(expected, abs=1e-4)
        assert sum(fusion._weights.values()) == pytest.approx(1.0, abs=1e-4)

    def test_zero_accuracy_floored_not_zeroed(self):
        # A lane measured at 0.0 accuracy is floored to half its design weight,
        # not starved to zero (the floor added 2026-05-26 after the 5/25 drift
        # left fusion effectively process-only).
        fusion = ConfidenceFusion()
        acc = {src: 0.5 for src in SIGNAL_SOURCES}
        acc["rule_engine"] = 0.0
        fusion.update_weights_from_accuracy(acc)
        floor = DEFAULT_WEIGHTS["rule_engine"] * WEIGHT_FLOOR_FRACTION
        total = 0.5 * 2 + floor
        assert fusion._weights["rule_engine"] == pytest.approx(0.75 * floor / total, abs=1e-4)
        assert fusion._weights["rule_engine"] > 0.0
        assert sum(fusion._weights.values()) == pytest.approx(1.0, abs=1e-4)

    def test_high_process_accuracy_cannot_starve_other_lanes(self):
        # Reproduces the 5/25 fusion-lane drift: process ~90% accuracy,
        # camera/audio_ml structurally low (they vote presence, not mode),
        # rule_engine quiet. Each lane keeps >= half its design weight share,
        # and process cannot run away to its pre-floor ~0.84 normalized share.
        fusion = ConfidenceFusion()
        fusion.update_weights_from_accuracy(
            {"process": 0.9, "camera": 0.08, "audio_ml": 0.09, "rule_engine": 0.0}
        )
        floored = {
            "process": 0.9,
            "audio_ml": DEFAULT_WEIGHTS["audio_ml"] * WEIGHT_FLOOR_FRACTION,
            "rule_engine": DEFAULT_WEIGHTS["rule_engine"] * WEIGHT_FLOOR_FRACTION,
        }
        total = sum(floored.values())
        for src, val in floored.items():
            assert fusion._weights[src] == pytest.approx(0.75 * val / total, abs=1e-4)
        assert all(w > 0 for w in fusion._weights.values())
        assert fusion._weights["process"] < 0.80
        assert sum(fusion._weights.values()) == pytest.approx(1.0, abs=1e-4)

    @pytest.mark.parametrize("process", [0.0, 0.5, 1.0])
    def test_camera_share_independent_of_idle_fraction(self, process):
        fusion = ConfidenceFusion()
        fusion.update_weights_from_accuracy({"process": process})
        expected = dict(fusion._weights)
        assert expected["camera"] == DEFAULT_WEIGHTS["camera"]
        for idle_fraction in (0, 0.1, 0.9, 1):
            fusion.update_weights_from_accuracy({"process": process, "camera": idle_fraction})
            assert fusion._weights == expected
            fusion.update_weights_from_accuracy({"camera": idle_fraction})
            assert fusion._weights == expected

    def test_missing_source_falls_back_to_default(self):
        fusion = ConfidenceFusion()
        fusion.update_weights_from_accuracy({"process": 0.9})
        raw_sum = 0.9 + sum(
            DEFAULT_WEIGHTS[s] for s in SIGNAL_SOURCES if s not in ("process", "camera")
        )
        assert fusion._weights["process"] == pytest.approx(0.75 * 0.9 / raw_sum, abs=1e-4)
        assert sum(fusion._weights.values()) == pytest.approx(1.0, abs=1e-4)

    def test_all_zero_accuracy_keeps_weights_unchanged(self, caplog):
        fusion = ConfidenceFusion()
        original = dict(fusion._weights)
        with caplog.at_level("WARNING", logger="home_hub.ml"):
            fusion.update_weights_from_accuracy({src: 0.0 for src in SIGNAL_SOURCES})
        assert fusion._weights == original
        assert any("zero" in r.message.lower() for r in caplog.records)


class TestGetState:
    def test_schema_shape(self):
        state = ConfidenceFusion().get_state()
        assert set(state.keys()) == {
            "weights", "signal_count", "sources", "latest_fusion", "thresholds",
        }
        assert state["sources"] == list(SIGNAL_SOURCES)
        assert state["signal_count"] == 0
        assert state["latest_fusion"] is None

    def test_thresholds_expose_constants(self):
        state = ConfidenceFusion().get_state()
        assert state["thresholds"] == {
            "auto_apply": AUTO_APPLY_THRESHOLD,
            "override": OVERRIDE_THRESHOLD,
            "suggest": SUGGEST_THRESHOLD,
            "stale_seconds": STALE_SIGNAL_SECONDS,
        }


class TestReportSignalRobustness:
    def test_unknown_source_silently_dropped(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("garbage_source", "working", 0.9)
        assert "garbage_source" not in fusion._signals

    def test_invalid_mode_silently_dropped(self):
        fusion = ConfidenceFusion()
        fusion.report_signal("process", "not_a_mode", 0.9)
        assert "process" not in fusion._signals

    def test_non_numeric_confidence_does_not_raise(self):
        fusion = ConfidenceFusion()
        # fire-and-forget invariant: invalid types must never propagate.
        fusion.report_signal("process", "working", "not_a_number")
        assert "process" not in fusion._signals


class TestProcessLaneRetraction:
    def test_clear_and_restore_preserves_retained_signal_timestamp(self):
        fusion = ConfidenceFusion()
        original = datetime.now(timezone.utc) - timedelta(seconds=47)
        fusion.report_signal("process", "working", 1.0, timestamp=original)

        fusion.clear_signal("process")
        assert "process" not in fusion._signals

        # A semantic retraction may restore another device's retained vote, but
        # must not make that old evidence fresh just because it was restored.
        fusion.report_signal("process", "working", 1.0, timestamp=original)
        assert fusion._signals["process"].timestamp == original

    def test_restored_stale_signal_remains_stale(self):
        fusion = ConfidenceFusion()
        original = datetime.now(timezone.utc) - timedelta(
            seconds=STALE_SIGNAL_SECONDS + 1,
        )
        fusion.report_signal("process", "working", 1.0, timestamp=original)
        fusion.clear_signal("process")
        fusion.report_signal("process", "working", 1.0, timestamp=original)

        assert fusion.compute_fusion() is None
