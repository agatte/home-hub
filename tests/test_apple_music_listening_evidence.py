"""Behavioral qualification fixtures on a fictional, relative clock."""

from dataclasses import replace

import pytest

from backend.services.apple_music_listening_evidence import (
    MAX_PAUSES,
    MAX_PLAYS,
    MAX_RECEIPTS,
    MAX_SESSION_SECONDS,
    ListeningEvidenceError,
    SyntheticPlay,
    SyntheticReceipt,
    evaluate_listening_evidence,
)

TRACK = "synthetic:repeat"
OTHER = "synthetic:other"


@pytest.fixture
def listening_session():
    return (
        (
            SyntheticPlay(TRACK, 10, 30, "completed"),
            SyntheticPlay(TRACK, 40, 60, "completed"),
            SyntheticPlay(OTHER, 70, 72, "early_skip"),
            SyntheticPlay(OTHER, 80, 97, "partial"),
            SyntheticPlay(TRACK, 110, 150, "completed", ((120, 130),)),
            SyntheticPlay(OTHER, 160, 180, "completed"),
        ),
        (
            SyntheticReceipt(TRACK, "observed", 11, "synthetic:a", 31),
            SyntheticReceipt(TRACK, "observed", 11, "synthetic:a", 220),
            SyntheticReceipt(TRACK, "observed", 38, "synthetic:b"),
            SyntheticReceipt(OTHER, "observed", 72, "synthetic:skip"),
            SyntheticReceipt(TRACK, "observed", 110, "synthetic:paused"),
            SyntheticReceipt(TRACK, "observed", 130, "synthetic:resume"),
            SyntheticReceipt(TRACK, "observed", 190, "synthetic:silence"),
            SyntheticReceipt(TRACK, "observed", 230, "synthetic:outside"),
        ),
    )


def test_mixed_session_and_order_independence(listening_session):
    plays, receipts = listening_session
    report = evaluate_listening_evidence(plays, receipts, duration=200, start_tolerance=2)
    assert report == {
        "play_coverage": {
            "completed": {"matched": 3, "missing": 1, "unknown": 0},
            "early_skip": {"matched": 1, "missing": 0, "unknown": 0},
            "partial": {"matched": 0, "missing": 1, "unknown": 0},
            "pause_resume": {"matched": 1, "missing": 0, "unknown": 0},
        },
        "receipt_outcomes": {
            "matched": 4, "unknown": 1, "no_play_false_positive": 1, "outside_session": 1,
        },
        "duplicate_receipts": 1,
        "conflicting_receipt_keys": 0,
        "start_evidence": {"observed": 7, "missing": 0, "estimated": 0, "ambiguous": 0},
        "observed_start_error_seconds": {"samples": 4, "absolute_sum": 5, "absolute_max": 2},
    }
    assert report == evaluate_listening_evidence(
        plays[::-1], receipts[::-1], duration=200, start_tolerance=2
    )
    assert "synthetic:" not in repr(report)


def test_unqualified_start_times_and_offline_arrival_do_not_supply_timing():
    plays = [
        SyntheticPlay(TRACK, 10, 30, "early_skip"),
        SyntheticPlay(OTHER, 40, 60, "partial"),
        SyntheticPlay("synthetic:third", 70, 90, "completed"),
    ]
    receipts = [
        SyntheticReceipt(TRACK, "missing", received_at=10),
        SyntheticReceipt(OTHER, "estimated", 40, received_at=40),
        SyntheticReceipt("synthetic:third", "ambiguous", received_at=70),
        SyntheticReceipt("synthetic:extra", "missing", received_at=95),
    ]
    report = evaluate_listening_evidence(plays, receipts, duration=100, start_tolerance=0)
    assert report["start_evidence"] == {"observed": 0, "missing": 2, "estimated": 1, "ambiguous": 1}
    for outcome in ("early_skip", "partial", "completed"):
        assert report["play_coverage"][outcome]["matched"] == 1
    assert report["receipt_outcomes"] == {
        "matched": 3, "unknown": 1, "no_play_false_positive": 0, "outside_session": 0,
    }
    assert report["observed_start_error_seconds"] == {
        "samples": 0, "absolute_sum": None, "absolute_max": None,
    }
    delayed = [replace(receipt, received_at=500) for receipt in receipts]
    assert report == evaluate_listening_evidence(plays, delayed, duration=100, start_tolerance=0)


@pytest.mark.parametrize("kind,start", [("missing", None), ("estimated", 10), ("observed", 15)])
def test_repeat_match_stays_unknown_when_both_plays_are_plausible(kind, start):
    plays = [SyntheticPlay(TRACK, 10, 15, "completed"), SyntheticPlay(TRACK, 20, 30, "partial")]
    receipts = [SyntheticReceipt(TRACK, kind, start, received_at=20)]
    report = evaluate_listening_evidence(plays, receipts, duration=30, start_tolerance=5)
    assert report["play_coverage"]["completed"]["unknown"] == 1
    assert report["play_coverage"]["partial"]["unknown"] == 1
    assert report["receipt_outcomes"]["unknown"] == 1
    assert report["observed_start_error_seconds"]["samples"] == 0


@pytest.mark.parametrize("second_key", [None, "synthetic:second-receipt"])
def test_timing_collision_without_shared_retry_key_is_not_deduplicated(second_key):
    play = SyntheticPlay(TRACK, 5, 10, "completed")
    first_key = "synthetic:first-receipt" if second_key else None
    receipts = [
        SyntheticReceipt(TRACK, "observed", 5, first_key),
        SyntheticReceipt(TRACK, "observed", 5, second_key),
    ]
    report = evaluate_listening_evidence([play], receipts, duration=10, start_tolerance=0)
    assert report["duplicate_receipts"] == 0
    assert report["receipt_outcomes"]["unknown"] == 2
    assert report["play_coverage"]["completed"]["unknown"] == 1


def test_conflicting_key_and_unknown_identity_abstain():
    plays = [SyntheticPlay(TRACK, 5, 10, "completed"), SyntheticPlay(OTHER, 15, 20, "partial")]
    receipts = [
        SyntheticReceipt(TRACK, "observed", 5, "synthetic:conflict"),
        SyntheticReceipt(OTHER, "estimated", 15, "synthetic:conflict"),
        SyntheticReceipt(TRACK, "observed", 5, "synthetic:conflict", 20),
        SyntheticReceipt(None, "observed", 5),
        SyntheticReceipt(TRACK, "observed", 5, "synthetic:separate"),
    ]
    report = evaluate_listening_evidence(plays, receipts, duration=20, start_tolerance=0)
    assert report["conflicting_receipt_keys"] == 1
    assert report["duplicate_receipts"] == 1
    assert report["start_evidence"]["ambiguous"] == 1
    assert report["receipt_outcomes"]["unknown"] == 3
    assert report["play_coverage"]["completed"]["unknown"] == 1
    assert report["play_coverage"]["partial"]["unknown"] == 1
    assert report["observed_start_error_seconds"]["samples"] == 0
    assert report == evaluate_listening_evidence(
        plays[::-1], receipts[::-1], duration=20, start_tolerance=0
    )


def test_no_play_control_uses_observed_start_in_the_declared_window():
    receipts = [
        SyntheticReceipt(TRACK, "observed", 0),
        SyntheticReceipt(TRACK, "observed", 10),
        SyntheticReceipt(TRACK, "estimated", 0),
        SyntheticReceipt(None, "observed", 1),
    ]
    report = evaluate_listening_evidence([], receipts, duration=10, start_tolerance=0)
    assert report["receipt_outcomes"] == {
        "matched": 0, "unknown": 2, "no_play_false_positive": 1, "outside_session": 1,
    }


def test_full_bounded_batch_preserves_each_legitimate_repeat():
    plays = [SyntheticPlay(TRACK, i, i + 1, "completed") for i in range(MAX_PLAYS)]
    receipts = [
        SyntheticReceipt(TRACK, "observed", play.start, f"synthetic:receipt-{play.start}")
        for play in plays
    ]
    retries = [replace(receipt, received_at=MAX_SESSION_SECONDS + 1) for receipt in receipts]
    assert len(receipts + retries) == MAX_RECEIPTS
    report = evaluate_listening_evidence(
        plays, receipts + retries, duration=MAX_SESSION_SECONDS, start_tolerance=0
    )
    assert report["play_coverage"]["completed"] == {
        "matched": MAX_PLAYS, "missing": 0, "unknown": 0,
    }
    assert report["duplicate_receipts"] == MAX_PLAYS
    assert report["observed_start_error_seconds"] == {
        "samples": MAX_PLAYS, "absolute_sum": 0, "absolute_max": 0,
    }


@pytest.mark.parametrize("changes", [
    {"plays": iter(())},
    {"plays": [None]},
    {"plays": [SyntheticPlay("fictional unnormalized value", 1, 3, "partial")]},
    {"plays": [SyntheticPlay(TRACK, 1, 3, "unclassified")]},
    {"plays": [SyntheticPlay(TRACK, True, 3, "partial")]},
    {"plays": [SyntheticPlay(TRACK, 2, 2, "partial")]},
    {"plays": [SyntheticPlay(TRACK, 1, 3, "partial"), SyntheticPlay(OTHER, 2, 4, "partial")]},
    {"plays": [SyntheticPlay(TRACK, 1, 5, "partial", ((2, 4), (3, 4)))]},
    {"plays": [SyntheticPlay(TRACK, 1, 5, "partial", ((2, 5),))]},
    {"plays": [SyntheticPlay(TRACK, 1, 5, "partial", ((2, 3),) * (MAX_PAUSES + 1))]},
    {"plays": [None] * (MAX_PLAYS + 1)},
    {"receipts": [None] * (MAX_RECEIPTS + 1)},
    {"receipts": [{"track": TRACK}]},
    {"receipts": [SyntheticReceipt(TRACK, "observed")]},
    {"receipts": [SyntheticReceipt(TRACK, "observed", True)]},
    {"receipts": [SyntheticReceipt(TRACK, "observed", -1)]},
    {"receipts": [SyntheticReceipt(TRACK, "missing", 5)]},
    {"receipts": [SyntheticReceipt(TRACK, [], 5)]},
    {"receipts": [SyntheticReceipt(TRACK, "missing", receipt_id="synthetic:" + "x" * 49)]},
    {"receipts": [SyntheticReceipt(TRACK, "missing", received_at=10**50)]},
    {"duration": 0},
    {"duration": MAX_SESSION_SECONDS + 1},
    {"start_tolerance": 31},
    {"start_tolerance": 1.5},
])
def test_malformed_and_out_of_budget_inputs_fail_with_fixed_message(changes):
    arguments = {"plays": [], "receipts": [], "duration": 10, "start_tolerance": 2} | changes
    with pytest.raises(ListeningEvidenceError, match="^Invalid synthetic listening evidence$"):
        evaluate_listening_evidence(**arguments)
