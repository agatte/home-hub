"""Focused tests for the Concierge #262 offline boundary."""
from dataclasses import replace

import pytest

from scripts import eval_concierge_offline as evaluator
from scripts.concierge_offline import (
    Claim,
    ClaimKind,
    DeviceWake,
    EvidenceId,
    EvidenceKind,
    FixtureReader,
    Followup,
    Intent,
    Request,
    Session,
    Status,
    Tool,
)
from scripts.eval_concierge_offline import BASE, CURRENT, CURRENT_READ, YESTERDAY


@pytest.mark.parametrize("case", evaluator.CASES, ids=lambda case: case.name)
def test_synthetic_case(case):
    assert evaluator.evaluate(case) == []


def test_evaluator_preserves_original_case_bar():
    names = {case.name for case in evaluator.CASES}
    assert len(names) == len(evaluator.CASES)
    assert len(names) >= 20


def test_evaluator_reports_output_and_trace_failures_and_returns_nonzero(monkeypatch, capsys):
    wrong = evaluator.Step(CURRENT, Status.ABSTAIN, ("missing text",), ("General",))
    broken = evaluator.Case("deliberate-mismatch", (wrong,))
    monkeypatch.setattr(evaluator, "CASES", (broken,))

    assert evaluator.main([]) == 1
    output = capsys.readouterr().out
    for fragment in ("FAIL deliberate-mismatch", "step 1: status answer", "missing text",
                     "unexpected 'General'", "reader trace", "0/1 synthetic cases passed"):
        assert fragment in output


def test_cli_runs_one_case(capsys):
    assert evaluator.main(["--case", "spring-dst-day"]) == 0
    assert "PASS spring-dst-day\n1/1 synthetic cases passed" in capsys.readouterr().out


@pytest.mark.parametrize("intent", [Intent.ACTION, Intent.MIXED, "read"])
def test_non_read_intent_does_not_reach_planner_provider_or_reader(intent):
    def unexpected(_):
        pytest.fail("Unexpected callback for a rejected intent")

    reader = FixtureReader(BASE)
    answer = Session(reader, planner=unexpected, provider=unexpected).ask(replace(CURRENT, intent=intent))
    assert answer.status is Status.REJECT
    assert answer.claims == reader.trace == ()


@pytest.mark.parametrize("interrupt", [
    replace(CURRENT, intent=Intent.MIXED),
    replace(YESTERDAY, day="20261207"),
    replace(YESTERDAY, room="../bedroom"),
    replace(YESTERDAY, start="09:00"),
    replace(YESTERDAY, start="09:00:00", end="10:00"),
    replace(YESTERDAY, day="9999-12-31"),
])
def test_rejected_read_clears_followup_context(interrupt):
    reader = FixtureReader(BASE)
    session = Session(reader)
    assert session.ask(YESTERDAY).status is Status.ANSWER
    assert session.ask(interrupt).status is Status.REJECT
    followup = Request(Intent.READ, Tool.HISTORY, room="bedroom", followup=Followup.ROOM)
    assert session.ask(followup).status is Status.REJECT
    assert reader.trace == (evaluator.HISTORY_READ,)


def test_rejected_provider_claim_clears_followup_context():
    reader = FixtureReader(BASE)
    proposals = iter([
        (Claim(ClaimKind.RECORDED, (evaluator.WORK.id,)),
         Claim(ClaimKind.RECORDED, (evaluator.WATCH.id,))),
        (),
    ])
    session = Session(reader, provider=lambda _: next(proposals))
    assert session.ask(YESTERDAY).status is Status.ANSWER
    followup = Request(Intent.READ, Tool.HISTORY, room="bedroom", followup=Followup.ROOM)
    assert session.ask(followup).status is Status.ABSTAIN
    assert session.ask(followup).status is Status.REJECT
    assert reader.trace == (evaluator.HISTORY_READ, replace(evaluator.HISTORY_READ, room="bedroom"))


@pytest.mark.parametrize("proposed", [
    {"kind": "STATE", "evidence": ["STATE:1"], "answer": "Home"},
    (Claim(ClaimKind.STATE, (evaluator.RECORD_ID,)),),
    (Claim(ClaimKind.STATE, (evaluator.CONFIRMED.id,)),),
    (Claim(ClaimKind.RECORDED, (evaluator.STATE_ID,)),),
    (Claim(ClaimKind.STATE, (evaluator.STATE_ID, evaluator.STATE_ID)),),
    (),
])
def test_provider_claims_require_the_correct_type_kind_and_exact_references(proposed):
    reader = FixtureReader(BASE)
    result = Session(reader, provider=lambda _: proposed).ask(CURRENT)
    assert result.status is Status.ABSTAIN
    assert result.text == "Provider proposed unsupported claims or evidence. Result withheld."
    assert result.claims == ()
    assert reader.trace == (CURRENT_READ,)


@pytest.mark.parametrize("kind, number", [("STATE", 1), (EvidenceKind.STATE, True), (EvidenceKind.STATE, 0)])
def test_evidence_id_constructor_is_strict(kind, number):
    with pytest.raises(ValueError, match="Invalid typed evidence ID"):
        EvidenceId(kind, number)


def test_provider_cannot_reorder_or_omit_rendered_history():
    reader = FixtureReader(BASE)
    watch = Claim(ClaimKind.RECORDED, (evaluator.WATCH.id,))
    work = Claim(ClaimKind.RECORDED, (evaluator.WORK.id,))
    result = Session(reader, provider=lambda _: (watch, work)).ask(YESTERDAY)
    assert result.status is Status.ANSWER
    assert result.claims == (work, watch)
    assert result.text.index("recorded activity Working") < result.text.index("recorded activity Watching")

    result = Session(reader, provider=lambda _: (work, work)).ask(YESTERDAY)
    assert result.status is Status.ABSTAIN
    assert result.claims == ()


def test_provider_cannot_use_receipt_alone_or_out_of_scope_observation():
    outside = replace(evaluator.OUTCOME, at=evaluator.DAY.end)
    reader = FixtureReader(replace(BASE, events=(evaluator.RECEIPT, outside)))
    receipt = Claim(ClaimKind.RECEIPT, (evaluator.RECEIPT_ID,))
    fabricated = Claim(ClaimKind.OUTCOME, (evaluator.RECEIPT_ID, evaluator.OUTCOME_ID))

    bad = Session(reader, provider=lambda _: (receipt, fabricated)).ask(YESTERDAY)
    assert bad.status is Status.ABSTAIN and bad.claims == ()
    valid = Session(reader).ask(YESTERDAY)
    assert valid.claims == (receipt, Claim(ClaimKind.OUTCOME_UNKNOWN, (evaluator.RECEIPT_ID,)))
    assert "Physical outcome is unknown." in valid.text
    assert reader.trace == (evaluator.HISTORY_READ, evaluator.HISTORY_READ)


def test_observation_without_in_scope_receipt_establishes_no_command_outcome():
    reader = FixtureReader(replace(BASE, events=(evaluator.OUTCOME,)))
    answer = Session(reader).ask(YESTERDAY)
    assert "No matching activity records or command receipts" in answer.text
    assert answer.claims == ()
    assert reader.trace == (evaluator.HISTORY_READ,)


def test_planner_timeout_abstains_before_read():
    def timeout(_):
        raise TimeoutError

    reader = FixtureReader(BASE)
    answer = Session(reader, planner=timeout).ask(CURRENT)
    assert answer.status is Status.ABSTAIN
    assert "Planner timed out" in answer.text
    assert answer.claims == reader.trace == ()


def test_conflicting_confirmed_preference_survives_as_unknown():
    other = replace(evaluator.CONFIRMED, id=EvidenceId(EvidenceKind.PREFERENCE, 4), brightness=150)
    reader = FixtureReader(replace(BASE, preferences=(*BASE.preferences, other)))
    answer = Session(reader).ask(evaluator.BEDROOM)
    assert "Confirmed brightness preference for L2 conflicts. Value is unknown." in answer.text
    assert "Observed brightness evidence for L2 is 85" in answer.text
    assert "Confirmed brightness preference for L2 is" not in answer.text
    assert Claim(ClaimKind.PREFERENCE_CONFLICT, (evaluator.CONFIRMED.id, other.id)) in answer.claims


def test_stale_preference_snapshot_withholds_both_kinds():
    reader = FixtureReader(replace(BASE, preferences_at=evaluator.DAY.start))
    answer = Session(reader).ask(evaluator.BEDROOM)
    assert answer.status is Status.ABSTAIN
    assert "Freshness stale snapshot" in answer.text
    assert "Confirmed preference is unknown" in answer.text
    assert "Observed brightness evidence" not in answer.text
    assert answer.claims == ()


@pytest.mark.parametrize("request_scope, read_plan, capture_field", [
    (CURRENT, CURRENT_READ, "state_at"),
    (evaluator.BEDROOM, evaluator.BEDROOM_READ, "preferences_at"),
])
def test_snapshot_freshness_across_fall_folds(request_scope, read_plan, capture_field):
    first = evaluator.FIRST_FOLD.replace(minute=58)
    second = evaluator.SECOND_FOLD.replace(minute=2)
    for now, captured, status, freshness in (
        (second, first, Status.ANSWER, "fresh snapshot"),
        (first, second, Status.ABSTAIN, "unavailable"),
    ):
        reader = FixtureReader(replace(BASE, now=now, **{capture_field: captured}))
        answer = Session(reader).ask(request_scope)
        assert answer.status is status
        assert f"Freshness {freshness}." in answer.text
        assert bool(answer.claims) == (status is Status.ANSWER)
        assert reader.trace == (read_plan,)


def test_history_capture_in_second_fold_is_future_during_first():
    reader = FixtureReader(replace(BASE, now=evaluator.FIRST_FOLD, history_at=evaluator.SECOND_FOLD,
                                   history_coverage=evaluator.SPRING, events=()))
    answer = Session(reader).ask(replace(YESTERDAY, day="2026-03-08"))
    assert answer.status is Status.ABSTAIN
    assert "Coverage missing" in answer.text
    assert answer.claims == ()


NAIVE = BASE.now.replace(tzinfo=None)


@pytest.mark.parametrize("fixture, request_scope, reads", [
    (replace(BASE, now=NAIVE), CURRENT, ()),
    (replace(BASE, state_at=NAIVE), CURRENT, (CURRENT_READ,)),
    (replace(BASE, preferences_at=NAIVE), evaluator.BEDROOM, (evaluator.BEDROOM_READ,)),
    (replace(BASE, history_at=NAIVE), YESTERDAY, (evaluator.HISTORY_READ,)),
    (replace(BASE, history_coverage=replace(evaluator.DAY, start=NAIVE)), YESTERDAY, (evaluator.HISTORY_READ,)),
    (replace(BASE, history_coverage=replace(evaluator.DAY, end=NAIVE)), YESTERDAY, (evaluator.HISTORY_READ,)),
    (replace(BASE, events=(replace(evaluator.WORK, at=NAIVE),)), YESTERDAY, (evaluator.HISTORY_READ,)),
])
def test_naive_timestamps_reject_without_claims_or_provider(fixture, request_scope, reads):
    reader = FixtureReader(fixture)
    provider_calls = []
    answer = Session(reader, provider=provider_calls.append).ask(request_scope)
    assert answer.status is Status.REJECT
    assert "Timestamps must be timezone-aware" in answer.text
    assert answer.claims == ()
    assert provider_calls == []
    assert reader.trace == reads


@pytest.mark.parametrize("field, row, wrong_id, request_scope, read_plan", [
    ("states", evaluator.HOME, evaluator.RECORD_ID, CURRENT, CURRENT_READ),
    ("states", DeviceWake(EvidenceId(EvidenceKind.DEVICE_WAKE, 1)), evaluator.STATE_ID, CURRENT, CURRENT_READ),
    ("events", evaluator.WORK, "ACTIVITY_RECORD:1", YESTERDAY, evaluator.HISTORY_READ),
    ("events", evaluator.RECEIPT, evaluator.OUTCOME_ID, YESTERDAY, evaluator.HISTORY_READ),
    ("events", evaluator.OUTCOME, evaluator.RECEIPT_ID, YESTERDAY, evaluator.HISTORY_READ),
    ("preferences", evaluator.CONFIRMED, evaluator.STATE_ID, evaluator.BEDROOM, evaluator.BEDROOM_READ),
])
def test_row_id_kind_mismatch_rejects_before_provider(field, row, wrong_id, request_scope, read_plan):
    reader = FixtureReader(replace(BASE, **{field: (replace(row, id=wrong_id),)}))
    provider_calls = []
    for provider in (None, provider_calls.append):
        answer = Session(reader, provider=provider).ask(request_scope)
        assert answer.status is Status.REJECT
        assert answer.text == "Invalid fixture data. Evidence row and ID kind must match the read tool."
        assert answer.claims == ()
    assert provider_calls == []
    assert reader.trace == (read_plan, read_plan)


@pytest.mark.parametrize("field, rows, request_scope", [
    ("states", (evaluator.HOME, evaluator.HOME), CURRENT),
    ("events", (evaluator.WORK, replace(evaluator.NEXT_DAY, id=evaluator.WORK.id)), YESTERDAY),
    ("preferences", (evaluator.CONFIRMED, replace(evaluator.LIVING, id=evaluator.CONFIRMED.id)), evaluator.BEDROOM),
])
def test_duplicate_ids_reject_even_when_second_row_would_be_filtered_out(field, rows, request_scope):
    reader = FixtureReader(replace(BASE, **{field: rows}))
    provider_calls = []
    answer = Session(reader, provider=provider_calls.append).ask(request_scope)
    assert answer.status is Status.REJECT
    assert answer.text == "Invalid fixture data. Duplicate evidence ID."
    assert answer.claims == ()
    assert provider_calls == []


def test_receipt_reference_must_have_receipt_kind():
    observed = replace(evaluator.OUTCOME, receipt=evaluator.STATE_ID)
    reader = FixtureReader(replace(BASE, events=(observed,)))
    provider_calls = []
    answer = Session(reader, provider=provider_calls.append).ask(YESTERDAY)
    assert answer.status is Status.REJECT
    assert "Physical outcome must reference a command receipt ID" in answer.text
    assert answer.claims == ()
    assert provider_calls == []
