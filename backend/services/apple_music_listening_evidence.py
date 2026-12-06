"""Aggregate-only evaluation of a fictional native listening session (#431)."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

MAX_SESSION_SECONDS = 4 * 60 * 60
MAX_RECEIPT_SECONDS = 24 * 60 * 60
MAX_PLAYS = 128
MAX_RECEIPTS = 256
MAX_PAUSES = 16
MAX_START_TOLERANCE_SECONDS = 30
_TOKEN = re.compile(r"synthetic:[a-z0-9_-]{1,48}")
_OUTCOMES = ("completed", "early_skip", "partial")
_START_EVIDENCE = ("observed", "missing", "estimated", "ambiguous")


class ListeningEvidenceError(ValueError):
    """Fixed diagnostic for malformed or out-of-budget synthetic input."""

    def __init__(self) -> None:
        super().__init__("Invalid synthetic listening evidence")


@dataclass(frozen=True, repr=False)
class SyntheticPlay:
    track: str
    start: int
    end: int
    outcome: str
    pauses: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True, repr=False)
class SyntheticReceipt:
    track: str | None
    start_evidence: str
    start: int | None = None
    # An optional stable receipt key, distinct from track identity.
    receipt_id: str | None = None
    received_at: int | None = None


def _integer(value: object, low: int, high: int) -> bool:
    return type(value) is int and low <= value <= high


def _token(value: object) -> bool:
    return type(value) is str and 11 <= len(value) <= 58 and _TOKEN.fullmatch(value) is not None


def _validate_play(play: SyntheticPlay, duration: int) -> None:
    if (type(play) is not SyntheticPlay or not _token(play.track)
            or not _integer(play.start, 0, duration - 1)
            or not _integer(play.end, play.start + 1, duration)
            or type(play.outcome) is not str or play.outcome not in _OUTCOMES
            or type(play.pauses) is not tuple or len(play.pauses) > MAX_PAUSES):
        raise ListeningEvidenceError()
    previous_end = play.start
    for pause in play.pauses:
        if (type(pause) is not tuple or len(pause) != 2
                or not _integer(pause[0], previous_end + 1, play.end - 1)
                or not _integer(pause[1], pause[0] + 1, play.end - 1)):
            raise ListeningEvidenceError()
        previous_end = pause[1]


def _validate_receipt(receipt: SyntheticReceipt) -> None:
    if (type(receipt) is not SyntheticReceipt
            or (receipt.track is not None and not _token(receipt.track))
            or (receipt.receipt_id is not None and not _token(receipt.receipt_id))
            or type(receipt.start_evidence) is not str
            or receipt.start_evidence not in _START_EVIDENCE
            or (receipt.received_at is not None
                and not _integer(receipt.received_at, 0, MAX_RECEIPT_SECONDS))):
        raise ListeningEvidenceError()
    if receipt.start_evidence in ("observed", "estimated"):
        if not _integer(receipt.start, 0, MAX_RECEIPT_SECONDS):
            raise ListeningEvidenceError()
    elif receipt.start is not None:
        raise ListeningEvidenceError()


def _receipt_groups(receipts: list[SyntheticReceipt] | tuple[SyntheticReceipt, ...]):
    # A stable key can prove two identical assertions are retries. Equal tracks
    # and seconds alone cannot. Arrival is transport metadata, even for retries.
    groups = []
    keyed = {}
    duplicates = 0
    for receipt in receipts:
        _validate_receipt(receipt)
        evidence = (receipt.track, receipt.start_evidence, receipt.start)
        if receipt.receipt_id is None:
            groups.append({evidence})
            continue
        if receipt.receipt_id not in keyed:
            keyed[receipt.receipt_id] = set()
            groups.append(keyed[receipt.receipt_id])
        group = keyed[receipt.receipt_id]
        duplicates += evidence in group
        group.add(evidence)
    return groups, duplicates


def evaluate_listening_evidence(
    plays: list[SyntheticPlay] | tuple[SyntheticPlay, ...],
    receipts: list[SyntheticReceipt] | tuple[SyntheticReceipt, ...],
    *,
    duration: int,
    start_tolerance: int,
) -> dict:
    """Evaluate one bounded, in-memory synthetic session on a relative second clock.

    Match exact synthetic track keys with an optional observed start window.
    Only mutually unique candidates with known identity and consistent receipt
    evidence are paired. Missing or estimated starts cannot select a repeat.
    """
    if (not _integer(duration, 1, MAX_SESSION_SECONDS)
            or not _integer(start_tolerance, 0, MAX_START_TOLERANCE_SECONDS)
            or type(plays) not in (list, tuple) or len(plays) > MAX_PLAYS
            or type(receipts) not in (list, tuple) or len(receipts) > MAX_RECEIPTS):
        raise ListeningEvidenceError()
    for play in plays:
        _validate_play(play, duration)
    ordered = sorted(plays, key=lambda play: play.start)
    if any(left.end > right.start for left, right in zip(ordered, ordered[1:])):
        raise ListeningEvidenceError()

    groups, duplicates = _receipt_groups(receipts)
    candidates = [
        {
            index
            for track, kind, start in group
            for index, play in enumerate(ordered)
            if (track is None or track == play.track)
            and (kind != "observed"
                 or (start < duration and abs(start - play.start) <= start_tolerance))
        }
        for group in groups
    ]
    contenders = Counter(index for options in candidates for index in options)
    matched = set()
    errors = []
    receipt_counts = dict.fromkeys(
        ("matched", "unknown", "no_play_false_positive", "outside_session"), 0
    )
    start_counts = dict.fromkeys(_START_EVIDENCE, 0)
    conflicts = 0
    for group, options in zip(groups, candidates):
        if len(group) != 1:
            conflicts += 1
            start_counts["ambiguous"] += 1
            receipt_counts["unknown"] += 1
            continue
        (track, kind, start), = group
        start_counts[kind] += 1
        index = next(iter(options)) if len(options) == 1 else None
        if track is not None and index is not None and contenders[index] == 1:
            matched.add(index)
            receipt_counts["matched"] += 1
            if kind == "observed":
                errors.append(abs(start - ordered[index].start))
        elif kind == "observed" and start >= duration:
            receipt_counts["outside_session"] += 1
        elif (track is not None and kind == "observed" and not options
              and not any(play.start <= start < play.end for play in ordered)):
            receipt_counts["no_play_false_positive"] += 1
        else:
            receipt_counts["unknown"] += 1

    coverage = {
        outcome: dict.fromkeys(("matched", "missing", "unknown"), 0)
        for outcome in (*_OUTCOMES, "pause_resume")
    }
    for index, play in enumerate(ordered):
        status = "matched" if index in matched else "unknown" if contenders[index] else "missing"
        coverage[play.outcome][status] += 1
        if play.pauses:
            coverage["pause_resume"][status] += 1

    return {
        "play_coverage": coverage,
        "receipt_outcomes": receipt_counts,
        "duplicate_receipts": duplicates,
        "conflicting_receipt_keys": conflicts,
        "start_evidence": start_counts,
        "observed_start_error_seconds": {
            "samples": len(errors),
            "absolute_sum": sum(errors) if errors else None,
            "absolute_max": max(errors, default=None),
        },
    }
