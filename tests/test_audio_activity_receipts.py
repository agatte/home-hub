"""Audio observation, authority and trust with no app, database or devices."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from backend.api.routes import automation, learning
from backend.api.schemas.automation import ActivityReport
from backend.services.automation_engine import AutomationEngine
from backend.services.ml.confidence_fusion import ConfidenceFusion
from backend.services.pc_agent.ambient_monitor import _activity_outcome


@pytest.mark.parametrize(("case", "reason", "applied"), [
    ("normal", "accepted", True),
    ("disabled", "automation_disabled", False),
    ("dnd", "dnd_active", False),
    ("manual", "manual_override_held", False),
    ("away", "external_off_suppressed", False),
    ("superseded", "accepted_owner_superseded", False),
])
async def test_audio_activity_receipt_reports_admission_separately_from_observation(case, reason, applied):
    fusion = ConfidenceFusion()
    hub = AutomationEngine(None, None, None, confidence_fusion=fusion)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(automation=hub)))
    hub._capture_mode_apply = Mock(return_value=AsyncMock())
    hub._persist_override_state = AsyncMock()
    hub._broadcast_mode = AsyncMock()
    hub._dispatch_mode_change_if_current = AsyncMock()
    hub._refresh_camera_owner_if_current = AsyncMock()
    if case == "disabled":
        hub._enabled = False
    elif case == "dnd":
        hub.is_dnd_active = lambda: True
    elif case == "manual":
        hub._manual_override, hub._override_mode, hub._override_source = True, "watching", "api:test"
    elif case == "away":
        hub._away_hold = hub._external_off_detected = True
    elif case == "superseded":
        hub._broadcast_mode.side_effect = lambda: setattr(hub, "_mode_source", "camera")

    response = await automation.report_activity(ActivityReport(mode="watching", source="audio_ml"), request)
    assert response["reason"] == reason
    assert response["included_in_fusion"] is (case != "disabled")
    assert response["fusion_submitted"] is (case != "disabled")
    assert response["fusion_eligible_at_submission"] is (case != "disabled")
    assert (fusion.compute_fusion() is not None) is (case != "disabled")
    outcome = _activity_outcome(SimpleNamespace(json=lambda: response), "watching")
    assert (outcome["activity_outcome"] == "accepted") is applied
    assert outcome["included_in_fusion"] == response["included_in_fusion"]


@pytest.mark.parametrize("source", ["ambient", "audio_ml"])
async def test_untrusted_audio_stays_observable_during_dnd_without_a_vote(source):
    fusion = ConfidenceFusion()
    fusion.set_source_trust_registry(SimpleNamespace(verdict=lambda _: {"trusted": False}))
    hub = AutomationEngine(None, None, None, confidence_fusion=fusion)
    hub.is_dnd_active = lambda: True
    response = await hub.report_activity("watching", source)
    assert response["reason"] == "dnd_active"
    assert response["fusion_submitted"] and response["included_in_fusion"]
    assert not response["fusion_eligible_at_submission"]
    assert fusion.compute_fusion() is None
    fusion.set_source_trust_registry(None)
    assert fusion.compute_fusion() is not None


async def test_audio_telemetry_preserves_an_unconfirmed_attempt_without_submitting_again():
    state = SimpleNamespace(ml_logger=SimpleNamespace(log_decision=AsyncMock()), source_trust=Mock(),
                            automation=Mock(), confidence_fusion=Mock())
    request = SimpleNamespace(app=SimpleNamespace(state=state))
    body = learning.AudioDecisionReport(
        predicted_mode="idle", confidence=.97, factors={"activity_outcome": "unknown_receipt"},
    )
    await learning.log_audio_decision(body, request)
    state.source_trust.observe.assert_called_once()
    state.ml_logger.log_decision.assert_awaited_once_with(
        predicted_mode="idle", confidence=.97, decision_source="audio_ml",
        factors=body.factors, applied=False,
    )
    state.confidence_fusion.report_signal.assert_not_called()
    state.automation.report_activity.assert_not_called()
