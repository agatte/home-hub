"""Offline contract tests for learned-brightness acceptance. No real DB or Hue."""
import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from backend import database
from backend.api.routes import learning, rules
from backend.services import rule_engine_service
from backend.services.ml.lighting_learner import LightingPreferenceCommitError, LightingPreferenceLearner
from backend.services.ws_manual_light_guard import ManualLightDispatch
from tests.test_ws_manual_light_guard import Engine, Hue


def setup(targets=None):
    payload = {"mode": "working", "period": "day", "weather_class": "rain",
               "light_targets": targets if targets is not None else {"1": 100, "2": 120}}
    service = SimpleNamespace(
        accept_brightness_suggestion=AsyncMock(return_value={"status": "accepted", "payload": payload}),
        brightness_context_matches=Mock(return_value=True),
    )
    learner = SimpleNamespace(write_learned_prefs=AsyncMock(), reset_revision=7,
                              reset_in_progress=False)
    state = SimpleNamespace(rule_engine=service, lighting_learner=learner,
                            automation=SimpleNamespace(current_mode="working"), hue=object())
    request = SimpleNamespace(app=SimpleNamespace(state=state), client=SimpleNamespace(host="test"))
    return request, service, learner, payload


@pytest.fixture
def real_acceptance(tmp_model_manager, ml_db, monkeypatch):
    request, _, _, payload = setup({"3": 130, "4": 130})
    learner = LightingPreferenceLearner(tmp_model_manager)
    service = rule_engine_service.RuleEngineService(ws_manager=SimpleNamespace(broadcast=AsyncMock()))
    engine = Engine()
    engine.current_mode = "working"
    engine.get_time_period = lambda: "day"
    engine.current_weather_class = "rain"
    hue = Hue(engine)
    hue.fixture["light_id"] = "3"
    service.set_brightness_suggestion_deps(automation=engine)
    monkeypatch.setattr(rule_engine_service, "async_session", ml_db)
    request.app.state = SimpleNamespace(
        rule_engine=service, lighting_learner=learner, model_manager=tmp_model_manager,
        automation=engine, hue=hue,
    )
    offer = dict(payload, scope="room", room="kitchen", light_id="3", suggested_bri=130)
    return request, offer, tmp_model_manager.data_dir / "lighting_prefs.json"


@pytest.mark.asyncio
async def test_partial_application_is_distinct_from_saved_preferences(monkeypatch):
    request, service, learner, payload = setup()
    dispatch = AsyncMock(side_effect=[
        ManualLightDispatch("acknowledged", {"bri": 60}), ManualLightDispatch("denied"),
    ])
    monkeypatch.setattr(rules, "dispatch_manual_light", dispatch)
    result = await rules.accept_brightness_suggestion(7, request)
    assert result["status"] == "partial_failure"
    assert result["preference_saved"] == ["1", "2"]
    assert result["applied_now"] == [{"light_id": "1", "bri": 100}]
    assert result["blocked"] == ["2"]
    learner.write_learned_prefs.assert_awaited_once_with(
        targets={"1": 100, "2": 120}, mode="working", time_period="day",
        weather_class="rain", zone_at_time=None, expected_reset_revision=7,
    )
    assert dispatch.await_count == 2
    assert dispatch.await_args_list[0].args[2:] == ("1", {"bri": 100})
    check = dispatch.await_args_list[0].kwargs["context_valid"]
    assert check() is True
    service.brightness_context_matches.return_value = False
    assert check() is False
    service.brightness_context_matches.return_value = True
    learner.reset_revision += 1
    assert check() is False


@pytest.mark.asyncio
async def test_invalid_inventory_rejects_entire_suggestion(monkeypatch):
    request, _, learner, _ = setup({"1": 100, "999": 120})
    dispatch = AsyncMock()
    monkeypatch.setattr(rules, "dispatch_manual_light", dispatch)
    with pytest.raises(HTTPException) as error:
        await rules.accept_brightness_suggestion(7, request)
    assert error.value.status_code == 409
    learner.write_learned_prefs.assert_not_awaited()
    dispatch.assert_not_awaited()


@pytest.mark.asyncio
async def test_uncertain_preference_write_stops_immediate_application(monkeypatch):
    request, _, learner, _ = setup({"1": 100, "2": 120})
    learner.write_learned_prefs.side_effect = OSError("test failure")
    dispatch = AsyncMock()
    monkeypatch.setattr(rules, "dispatch_manual_light", dispatch)
    result = await rules.accept_brightness_suggestion(7, request)
    assert result["status"] == "partial_failure"
    assert result["preference_saved"] == []
    assert result["preference_uncertain"] == ["1", "2"]
    assert result["preference_not_attempted"] == []
    learner.write_learned_prefs.assert_awaited_once()
    assert result["not_attempted"] == ["1", "2"]
    dispatch.assert_not_awaited()


@pytest.mark.asyncio
async def test_expired_or_already_resolved_never_learns_or_writes(monkeypatch):
    request, service, learner, _ = setup()
    dispatch = AsyncMock()
    monkeypatch.setattr(rules, "dispatch_manual_light", dispatch)
    for response in (None, {"status": "expired"}):
        service.accept_brightness_suggestion.return_value = response
        with pytest.raises(HTTPException) as error:
            await rules.accept_brightness_suggestion(7, request)
        assert error.value.status_code == 410
    learner.write_learned_prefs.assert_not_awaited()
    dispatch.assert_not_awaited()


@pytest.mark.asyncio
async def test_unknown_dispatch_outcome_is_not_retried(monkeypatch):
    request, _, _, _ = setup({"1": 100})
    dispatch = AsyncMock(side_effect=RuntimeError("test unknown outcome"))
    monkeypatch.setattr(rules, "dispatch_manual_light", dispatch)
    result = await rules.accept_brightness_suggestion(7, request)
    assert result["status"] == "partial_failure"
    assert result["uncertain"] == ["1"]
    assert result["applied_now"] == []
    dispatch.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["not_committed", "unknown", "committed"])
async def test_atomic_batch_commit_outcome_controls_application(monkeypatch, outcome):
    request, _, learner, _ = setup({"3": 130, "4": 130})
    learner.write_learned_prefs.side_effect = LightingPreferenceCommitError(
        outcome, "injected commit failure",
    )
    dispatch = AsyncMock(return_value=ManualLightDispatch("acknowledged", {"bri": 130}))
    monkeypatch.setattr(rules, "dispatch_manual_light", dispatch)
    result = await rules.accept_brightness_suggestion(7, request)
    learner.write_learned_prefs.assert_awaited_once()
    assert result["preference_saved"] == (["3", "4"] if outcome == "committed" else [])
    assert result["preference_not_saved"] == (["3", "4"] if outcome == "not_committed" else [])
    assert result["preference_uncertain"] == (["3", "4"] if outcome == "unknown" else [])
    assert dispatch.await_count == (2 if outcome == "committed" else 0)


@pytest.mark.asyncio
async def test_reset_during_suggestion_resolution_prevents_saving(real_acceptance, monkeypatch):
    request, payload, path = real_acceptance
    learner = request.app.state.lighting_learner
    service = request.app.state.rule_engine
    offer = await service.emit_brightness_suggestion(payload)
    resolve = service.accept_brightness_suggestion

    async def accept(**kwargs):
        learner.clear_preferences()
        return await resolve(**kwargs)

    monkeypatch.setattr(service, "accept_brightness_suggestion", accept)
    dispatch = AsyncMock()
    monkeypatch.setattr(rules, "dispatch_manual_light", dispatch)
    result = await rules.accept_brightness_suggestion(offer["id"], request)
    assert result["preference_not_saved"] == ["3", "4"]
    assert result["preference_uncertain"] == []
    assert json.loads(path.read_bytes()) == {}
    dispatch.assert_not_awaited()


async def test_active_reset_rejects_before_resolving_pending_suggestion(real_acceptance, monkeypatch):
    request, payload, path = real_acceptance
    state = request.app.state
    offer = await state.rule_engine.emit_brightness_suggestion(payload)
    await state.lighting_learner.write_learned_pref("2", "working", "day", "rain", 150)
    paused, release = asyncio.Event(), asyncio.Event()

    @asynccontextmanager
    async def reset_session():
        paused.set()
        await release.wait()
        yield SimpleNamespace(execute=AsyncMock(), commit=AsyncMock())

    monkeypatch.setattr(database, "async_session", reset_session)
    reset = asyncio.create_task(learning.reset_ml(request))
    resolve = state.rule_engine.accept_brightness_suggestion

    async def resolve_after_reset(**kwargs):
        release.set()
        await reset
        return await resolve(**kwargs)

    resolver = AsyncMock(side_effect=resolve_after_reset)
    dispatch = AsyncMock()
    monkeypatch.setattr(state.rule_engine, "accept_brightness_suggestion", resolver)
    monkeypatch.setattr(rules, "dispatch_manual_light", dispatch)
    try:
        await asyncio.wait_for(paused.wait(), timeout=5)
        original = path.read_bytes()
        with pytest.raises(HTTPException, match="being reset") as error:
            await rules.accept_brightness_suggestion(offer["id"], request)
        assert error.value.status_code == 409
        resolver.assert_not_awaited()
        dispatch.assert_not_awaited()
    finally:
        release.set()
        await reset

    assert [row["id"] for row in await state.rule_engine.get_suggestion_history(status="pending")] == [offer["id"]]
    assert not state.lighting_learner.reset_in_progress
    assert state.lighting_learner.get_overlay("working", "day", "rain") is None
    assert path.read_bytes() == original and json.loads(original) == {}


@pytest.mark.parametrize("targets", [None, {"3": 130}, {"3": 130, "4": 140}])
async def test_emitter_rejects_incomplete_or_conflicting_kitchen_offers(real_acceptance, targets):
    request, offer, _ = real_acceptance
    service = request.app.state.rule_engine
    assert await service.emit_brightness_suggestion(dict(offer, light_targets=targets)) is None
    assert await service.get_suggestion_history(status="pending") == []


@pytest.mark.parametrize("targets", [{"3": 130}, {"3": 130, "4": 140}])
async def test_existing_invalid_pair_is_definitely_unsaved(real_acceptance, monkeypatch, targets):
    request, offer, path = real_acceptance
    state = request.app.state
    # Emulate an already-pending offer created by the older producer.
    monkeypatch.setattr(state.rule_engine, "accept_brightness_suggestion", AsyncMock(
        return_value={"status": "accepted", "payload": dict(offer, light_targets=targets)},
    ))
    dispatch = AsyncMock()
    monkeypatch.setattr(rules, "dispatch_manual_light", dispatch)
    result = await rules.accept_brightness_suggestion(7, request)
    assert result["status"] == "partial_failure"
    assert result["preference_not_saved"] == result["not_attempted"] == list(targets)
    assert result["preference_saved"] == result["preference_uncertain"] == []
    assert not path.exists() and not path.with_name("model_meta.json").exists()
    dispatch.assert_not_awaited()


async def test_offered_pair_saves_both_with_one_protected_fixture(real_acceptance):
    request, payload, path = real_acceptance
    state = request.app.state
    state.automation._custom_protected.add("4")
    offer = await state.rule_engine.emit_brightness_suggestion(payload)
    result = await rules.accept_brightness_suggestion(offer["id"], request)

    assert result["applied"]["light_targets"] == offer["payload"]["light_targets"] == {"3": 130, "4": 130}
    assert json.loads(path.read_bytes()) == {"working:day:rain": {"3": {"bri": 130}, "4": {"bri": 130}}}
    assert result["preference_saved"] == ["3", "4"]
    assert result["applied_now"] == [{"light_id": "3", "bri": 130}]
    assert result["blocked"] == ["4"]
    assert state.hue.calls == [("3", {"bri": 130})]


async def test_completed_reset_during_final_dispatch_still_fences_write(real_acceptance):
    request, payload, path = real_acceptance
    state = request.app.state
    offer = await state.rule_engine.emit_brightness_suggestion(payload)

    async def reset_at_send():
        state.lighting_learner.clear_preferences()

    state.hue.send_hook = AsyncMock(side_effect=reset_at_send)
    result = await rules.accept_brightness_suggestion(offer["id"], request)
    state.hue.send_hook.assert_awaited_once()
    assert state.hue.calls == state.automation.stamps == result["applied_now"] == []
    assert result["uncertain"] == ["3"] and result["blocked"] == ["4"]
    assert json.loads(path.read_bytes()) == {}
