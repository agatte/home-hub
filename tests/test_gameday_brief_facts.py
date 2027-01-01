"""Verified, viewer-safe inputs for Game Day briefs. No provider or device I/O."""
from datetime import timedelta

import pytest

from backend.services.gameday_service import gameday_state_payload
from backend.services.gameday_viewer_sync import GameDayViewerSync
from tests.test_gameday_service import _make_service, _schedule_event, _summary_payload, _td_play


def test_only_provider_halftime_is_published():
    service = _make_service()
    for status in ("STATUS_END_PERIOD", "STATUS_IN_PROGRESS", "STATUS_HALFTIME", "STATUS_FINAL"):
        summary = _summary_payload(status_name=status, period=2, clock="0:00")
        state = service._build_state(summary, {})
        assert state.halftime is (status == "STATUS_HALFTIME")
        payload = gameday_state_payload(state)
        if state.halftime:
            assert state.status == "in-progress"
            assert payload["halftime"] is True
        else:
            assert "halftime" not in payload


def test_halftime_observation_waits_for_the_prior_translated_score():
    service = _make_service()
    summary = _summary_payload(plays=[_td_play("last")])
    previous = service._build_state(summary, {})
    summary["header"]["competitions"][0]["status"]["type"]["name"] = "STATUS_HALFTIME"
    current = service._build_state(summary, {})
    play_at = previous.last_play.timestamp
    observed = play_at + timedelta(seconds=12)
    candidate = service._viewer_state_anchor(current, previous_state=previous)
    assert candidate == play_at
    anchor, translate = service._viewer_frame_timing(previous, current, candidate, observed)
    assert (anchor, translate) == (observed, False)
    sync = GameDayViewerSync(program_time_offset_seconds=29)
    sync.queue_state(gameday_state_payload(previous), play_at)
    sync.queue_state(gameday_state_payload(current), anchor, apply_program_time_offset=translate)
    assert sync._select_viewer_state(play_at.timestamp() + 28) is None
    assert sync._select_viewer_state(play_at.timestamp() + 29).payload["halftime"] is True
    # Repeated halftime polls must not generate a fresh observation anchor.
    assert service._viewer_frame_timing(current, current, candidate, observed) == (play_at, True)


def test_halftime_never_supplies_a_missing_score_anchor():
    service = _make_service()
    previous = service._build_state(_summary_payload(score_colts=7), {})
    current = service._build_state(_summary_payload(status_name="STATUS_HALFTIME"), {})
    candidate = service._viewer_state_anchor(current, previous_state=previous)
    assert candidate is None
    assert service._viewer_frame_timing(previous, current, candidate, service._now_utc()) == (None, True)


@pytest.mark.parametrize("value", [0, "0", None, "", False, "unknown", -1, 3.5])
def test_verified_zero_distinct_from_missing_or_invalid_score(value):
    summary = _summary_payload(score_colts=0, score_opp=0)
    summary["header"]["competitions"][0]["competitors"][0]["score"] = value
    state = _make_service()._build_state(summary, {})
    payload = gameday_state_payload(state)
    if type(value) in (int, str) and str(value) == "0":
        assert state.score_verified and "score_verified" not in payload
    else:
        assert state.score_verified is False and payload["score_verified"] is False


@pytest.mark.parametrize("missing", ["score", "team", "competitor", "duplicate"])
def test_incomplete_team_pair_is_not_a_verified_score(missing):
    summary = _summary_payload()
    rows = summary["header"]["competitions"][0]["competitors"]
    if missing == "duplicate":
        rows[1]["team"] = rows[0]["team"]
    elif missing == "competitor":
        rows.pop()
    else:
        rows[1].pop(missing)
    assert not _make_service()._build_state(summary, {}).score_verified


def test_pregame_records_stay_internal_and_only_use_overall_summaries():
    service = _make_service()
    event = _schedule_event("one", "2027-01-01T00:00Z")
    colts, other = event["competitions"][0]["competitors"]
    colts["records"] = [{"type": "home", "summary": "2-0"}, {"type": "total", "summary": "4-2-1"}]
    other["record"] = [{"name": "overall", "displayValue": "0-0"}]
    game = service._normalize_schedule_event(event)
    service._schedule_cache = [game]
    state = service._pregame_state(game)
    assert (state.colts_record, state.opponent_record) == ("4-2-1", "0-0")
    for row in (service.peek_upcoming_schedule()[0], gameday_state_payload(state)):
        assert "colts_record" not in row and "opponent_record" not in row
    colts["records"][1]["summary"] = "4-2-1 record"
    other["record"].append({"type": "total", "summary": "3-0"})
    state = service._pregame_state(service._normalize_schedule_event(event))
    assert state.colts_record is None and state.opponent_record is None
