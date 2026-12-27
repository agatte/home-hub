"""Exercise the two automatic Relax paths with synthetic playback and no app loop."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.services.automation_engine import AutomationEngine, TZ


NOW = datetime(2026, 5, 18, 15, tzinfo=TZ)


@pytest.fixture
def hub():
    hub = AutomationEngine(
        hue=None, hue_v2=None, ws_manager=None,
        sonos=SimpleNamespace(get_status=AsyncMock(return_value={"state": "STOPPED"})),
        ml_logger=SimpleNamespace(log_decision=AsyncMock()),
    )
    hub._now = lambda: NOW
    hub._idle_entered_at = NOW - timedelta(hours=1)
    hub.set_manual_override = AsyncMock(return_value=True)
    return hub


@pytest.mark.parametrize("source", ["ambient_relax", "late_night_rescue"])
@pytest.mark.parametrize("change", [
    "sleeping", "watching", "source", "idle_cleared", "idle_restarted", "dnd",
    "disabled", "external_off", "period", "desk", "playing", "unchanged",
])
async def test_relax_rechecks_authority_after_playback_read(hub, source, change):
    late = source == "late_night_rescue"
    hub._get_time_period = lambda: "late_night" if late else "day"

    async def read():
        if change in ("sleeping", "watching"):
            hub._manual_override = True
            hub._override_mode = change
        elif change == "source":
            hub._mode_source_key = "process:desktop"
        elif change == "idle_cleared":
            hub._idle_entered_at = None
        elif change == "idle_restarted":
            hub._idle_entered_at = NOW
        elif change == "dnd":
            hub.is_dnd_active = lambda: True
        elif change == "disabled":
            hub._enabled = False
        elif change == "external_off":
            hub._external_off_detected = True
        elif change == "period":
            hub._get_time_period = lambda: "day" if late else "late_night"
        elif change == "desk":
            hub.is_recently_at_desk = lambda: True
        return {"state": "PLAYING" if change == "playing" else "STOPPED"}

    hub._sonos.get_status.side_effect = read
    await hub._maybe_auto_relax()
    hub._sonos.get_status.assert_awaited_once()
    if change == "unchanged":
        hub.set_manual_override.assert_awaited_once_with("relax", source=source)
    else:
        hub.set_manual_override.assert_not_awaited()
    if change == "desk":
        decision = hub._ml_logger.log_decision.await_args.kwargs
        assert decision["decision_source"] == source and decision["applied"] is False
        assert decision["factors"] == {"vetoed_by": "recent_desk_attendance"}


@pytest.mark.parametrize("outcome", ["accepted", "refused", "replaced", "attendance"])
async def test_prediction_records_admission_and_preserves_forecast(hub, outcome):
    revision = hub._mode_transition_revision
    prediction = {"predicted_mode": "working", "confidence": .95, "factors": {"model": "fixture"}}
    hub.set_manual_override.return_value = outcome == "accepted"
    if outcome == "replaced":
        hub._current_mode = "watching"
        hub._current_mode = "idle"
    elif outcome == "attendance":
        hub.is_recently_at_desk = lambda: True
    await hub._apply_idle_prediction(prediction, revision)
    if outcome in ("replaced", "attendance"):
        hub.set_manual_override.assert_not_awaited()
    else:
        hub.set_manual_override.assert_awaited_once_with("working", source="behavioral_predictor")
    decision = hub._ml_logger.log_decision.await_args.kwargs
    assert decision["applied"] is (outcome == "accepted")
    assert decision["predicted_mode"] == "working" and decision["confidence"] == .95
    assert decision["factors"].get("vetoed_by") == {
        "refused": "override_not_accepted", "replaced": "superseded", "attendance": "recent_desk_attendance",
    }.get(outcome)
    assert prediction["factors"] == {"model": "fixture"}
