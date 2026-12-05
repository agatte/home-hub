"""Offline contract tests for learned-brightness acceptance. No real DB or Hue."""
import asyncio
import json
import os
import shutil
import subprocess
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from sqlalchemy import update

from backend import database
from backend.api import guest_gateway, owner_session, tunnel_proxy
from backend.api.routes import learning, rules
from backend.models import LightAdjustment, RuleSuggestion
from backend.services import rule_engine_service
from backend.services.ml import lighting_learner
from backend.services.ml.lighting_learner import LightingPreferenceCommitError, LightingPreferenceLearner
from backend.services.notifier_service import NotifierService
from backend.services.ws_manual_light_guard import ManualLightDispatch
from tests.test_ws_manual_light_guard import Engine, Hue


def setup(targets=None):
    payload = {"mode": "working", "period": "day", "weather_class": "rain",
               "light_targets": targets if targets is not None else {"1": 100, "2": 120}}
    service = SimpleNamespace(
        accept_brightness_suggestion=AsyncMock(return_value={
            "status": "accepted", "payload": payload, "review_state": "pending", "superseded": [],
        }),
        brightness_acceptance_lock=asyncio.Lock(),
        brightness_claim_state=Mock(return_value="pending"),
        brightness_claim_is_current=Mock(return_value=True),
        expire_brightness_claim=AsyncMock(),
        broadcast_brightness_dismissed=AsyncMock(),
    )
    learner = SimpleNamespace(commit_suggestion_brightness=Mock(), reset_revision=7,
                              reset_in_progress=False, confirms_suggestion_brightness=False)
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
    class KitchenHue(Hue):
        async def get_light(self, lid):
            fixture = await super().get_light(lid)
            return {**fixture, "light_id": lid, "name": f"Kitchen {lid}"}

    hue = KitchenHue(engine)
    service.set_brightness_suggestion_deps(automation=engine)
    monkeypatch.setattr(rule_engine_service, "async_session", ml_db)
    request.app.state = SimpleNamespace(
        rule_engine=service, lighting_learner=learner, model_manager=tmp_model_manager,
        automation=engine, hue=hue,
    )
    offer = dict(payload, scope="room", room="kitchen", light_id="3", suggested_bri=130, sample_count=8)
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
    learner.commit_suggestion_brightness.assert_called_once_with(
        targets={"1": 100, "2": 120}, mode="working", time_period="day",
        weather_class="rain", zone_at_time=None, expected_reset_revision=7,
    )
    assert dispatch.await_count == 2
    assert dispatch.await_args_list[0].args[2:] == ("1", {"bri": 100})
    check = dispatch.await_args_list[0].kwargs["context_valid"]
    assert check() is True
    service.brightness_claim_state.return_value = "context_changed"
    assert check() is False
    service.brightness_claim_state.return_value = "pending"
    learner.reset_revision += 1
    assert check() is False


@pytest.mark.asyncio
async def test_invalid_inventory_rejects_entire_suggestion(monkeypatch):
    request, service, learner, _ = setup({"1": 100, "999": 120})
    service.brightness_claim_state.return_value = "invalid"
    dispatch = AsyncMock()
    monkeypatch.setattr(rules, "dispatch_manual_light", dispatch)
    with pytest.raises(HTTPException) as error:
        await rules.accept_brightness_suggestion(7, request)
    assert error.value.status_code == 410
    learner.commit_suggestion_brightness.assert_not_called()
    dispatch.assert_not_awaited()


@pytest.mark.asyncio
async def test_uncertain_preference_write_stops_immediate_application(monkeypatch):
    request, _, learner, _ = setup({"1": 100, "2": 120})
    learner.commit_suggestion_brightness.side_effect = OSError("test failure")
    dispatch = AsyncMock()
    monkeypatch.setattr(rules, "dispatch_manual_light", dispatch)
    result = await rules.accept_brightness_suggestion(7, request)
    assert result["status"] == "partial_failure"
    assert result["preference_saved"] == []
    assert result["preference_uncertain"] == ["1", "2"]
    assert result["preference_not_attempted"] == []
    learner.commit_suggestion_brightness.assert_called_once()
    assert result["not_attempted"] == ["1", "2"]
    dispatch.assert_not_awaited()


@pytest.mark.asyncio
async def test_expired_or_already_resolved_never_learns_or_writes(monkeypatch):
    request, service, learner, _ = setup()
    dispatch = AsyncMock()
    monkeypatch.setattr(rules, "dispatch_manual_light", dispatch)
    for response in (None, {"status": "expired", "review_state": "expired"}):
        service.accept_brightness_suggestion.return_value = response
        with pytest.raises(HTTPException) as error:
            await rules.accept_brightness_suggestion(7, request)
        assert error.value.status_code == 410
    learner.commit_suggestion_brightness.assert_not_called()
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
    learner.commit_suggestion_brightness.side_effect = LightingPreferenceCommitError(
        outcome, "injected commit failure",
    )
    dispatch = AsyncMock(return_value=ManualLightDispatch("acknowledged", {"bri": 130}))
    monkeypatch.setattr(rules, "dispatch_manual_light", dispatch)
    result = await rules.accept_brightness_suggestion(7, request)
    learner.commit_suggestion_brightness.assert_called_once()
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


@pytest.mark.parametrize("activation", [False, True])
async def test_active_reset_rejects_before_resolving_pending_suggestion(real_acceptance, monkeypatch, activation):
    if not activation:
        monkeypatch.setattr(lighting_learner, "CREATE_CONFIRMED_BRIGHTNESS_SNAPSHOTS", False)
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
    assert path.read_bytes() == original
    assert json.loads(original) == ({"schema_version": 2, "effective": {}, "explicit_brightness": {}}
            if activation else {})


@pytest.mark.parametrize("targets", [None, {"3": 130}, {"3": 130, "4": 140}])
async def test_emitter_rejects_incomplete_or_conflicting_kitchen_offers(real_acceptance, targets):
    request, offer, _ = real_acceptance
    service = request.app.state.rule_engine
    assert await service.emit_brightness_suggestion(dict(offer, light_targets=targets)) is None
    assert await service.get_suggestion_history(status="pending") == []


@pytest.mark.parametrize("targets", [{"3": 130}, {"3": 130, "4": 140}])
async def test_existing_invalid_pair_is_definitely_unsaved(real_acceptance, ml_db, monkeypatch, targets):
    request, offer, path = real_acceptance
    # Emulate an already-pending offer created by the older producer.
    async with ml_db() as db:
        row = RuleSuggestion(kind="brightness", predicted_mode="working", status="pending",
                             confidence=0.8, sample_count=8, payload=json.dumps(dict(offer, light_targets=targets)))
        db.add(row)
        await db.commit()
    dispatch = AsyncMock()
    monkeypatch.setattr(rules, "dispatch_manual_light", dispatch)
    with pytest.raises(HTTPException) as error:
        await rules.accept_brightness_suggestion(row.id, request)
    assert (error.value.status_code, error.value.detail) == (410, "invalid")
    assert not path.exists() and not path.with_name("model_meta.json").exists()
    dispatch.assert_not_awaited()


async def test_offered_pair_saves_both_with_one_protected_fixture(real_acceptance, monkeypatch):
    request, payload, path = real_acceptance
    state = request.app.state
    state.automation._custom_protected.add("4")
    legacy = {"working:day:any": {"2": {"bri": 90}},
              "working:day:rain": {"3": {"bri": 80, "ct": 370}, "4": {"bri": 80}}}
    path.write_text(json.dumps(legacy), encoding="utf-8")
    state.lighting_learner._load_existing()
    assert "explicit_brightness" not in await learning.get_lighting_preferences(request)

    monkeypatch.setattr(lighting_learner, "CREATE_CONFIRMED_BRIGHTNESS_SNAPSHOTS", True)
    offer = await state.rule_engine.emit_brightness_suggestion(payload)
    result = await rules.accept_brightness_suggestion(offer["id"], request)

    assert result["applied"]["light_targets"] == offer["payload"]["light_targets"] == {"3": 130, "4": 130}
    effective = {**legacy, "working:day:rain": {"3": {"bri": 130, "ct": 370}, "4": {"bri": 130}}}
    explicit = {"working:day:rain": {"3": 130, "4": 130}}
    assert json.loads(path.read_bytes()) == {
        "schema_version": 2, "effective": effective, "explicit_brightness": explicit,
    }
    report = await learning.get_lighting_preferences(request)
    assert report["snapshot_format"] == "version_2" and not report["persistence_blocked"]
    assert report["preferences"] == effective and report["explicit_brightness"] == explicit
    assert result["preference_saved"] == ["3", "4"]
    assert result["preference_confirmed"] == ["3", "4"]
    assert result["applied_now"] == [{"light_id": "3", "bri": 130}]
    assert result["blocked"] == ["4"]
    assert state.hue.calls == [("3", {"bri": 130})]

    # A later affirmative action replaces just the targets in its new offer.
    replacement = await state.rule_engine.emit_brightness_suggestion(dict(
        payload, light_targets={"3": 150, "4": 150}, suggested_bri=150,
    ))
    await rules.accept_brightness_suggestion(replacement["id"], request)
    report = await learning.get_lighting_preferences(request)
    assert report["preferences"]["working:day:rain"] == {"3": {"bri": 150, "ct": 370}, "4": {"bri": 150}}
    assert report["preferences"]["working:day:any"] == legacy["working:day:any"]
    assert report["explicit_brightness"] == {"working:day:rain": {"3": 150, "4": 150}}


@pytest.fixture
def deployed_bridge(monkeypatch):
    """Load the two actual storage modules from the pinned local Git object."""
    git = r"C:\Tools\Git\cmd\git.exe" if os.name == "nt" else shutil.which("git")
    if not git or not Path(git).is_file():
        pytest.skip("Native Git is unavailable for the deployed bridge witness")
    base = "6ab36119e13c319da1fa55abb0c09fc054609e75"
    options = {"cwd": Path(__file__).resolve().parents[1], "capture_output": True}
    modules = []
    with monkeypatch.context() as git_env:
        git_env.setenv("GIT_NO_LAZY_FETCH", "1")
        git_env.setenv("GIT_NO_REPLACE_OBJECTS", "1")
        if subprocess.run([git, "cat-file", "-e", f"{base}^{{commit}}"], **options).returncode:
            pytest.skip("Pinned deployed bridge commit is absent from this local checkout")
        for name in ("model_manager", "lighting_learner"):
            ref = f"{base}:backend/services/ml/{name}.py"
            source = subprocess.run([git, "cat-file", "blob", ref], check=True, **options).stdout
            namespace = {"__name__": f"deployed_bridge_{name}"}
            exec(compile(source, ref, "exec"), namespace)
            modules.append(namespace)
    return modules


async def test_deployed_bridge_reads_recalculates_replaces_and_resets_candidate_v2(
    real_acceptance, deployed_bridge, ml_db, monkeypatch,
):
    request, payload, path = real_acceptance
    state = request.app.state
    path.write_text('{"working:day:rain":{"2":{"bri":90}}}', encoding="utf-8")
    state.lighting_learner._load_existing()
    offer = await state.rule_engine.emit_brightness_suggestion(payload)
    with monkeypatch.context() as activation:
        activation.setattr(lighting_learner, "CREATE_CONFIRMED_BRIGHTNESS_SNAPSHOTS", True)
        receipt = await rules.accept_brightness_suggestion(offer["id"], request)
    assert receipt["preference_confirmed"] == ["3", "4"]

    manager_module, learner_module = deployed_bridge
    learner_module["async_session"] = ml_db
    manager = manager_module["ModelManager"](data_dir=path.parent)
    await manager.load_all()
    bridge = learner_module["LightingPreferenceLearner"](manager)
    assert bridge.get_status()["snapshot_format"] == "version_2"
    assert bridge.get_overlay("working", "day", "rain") == {
        "2": {"bri": 90}, "3": {"bri": 130}, "4": {"bri": 130},
    }
    async with ml_db() as db:
        for minute in range(5):
            db.add(LightAdjustment(
                timestamp=datetime(2026, 4, 24, 14, tzinfo=timezone.utc) + timedelta(minutes=minute),
                light_id="3", bri_after=75, ct_after=370,
                mode_at_time="working", weather_class="rain", trigger="ws",
            ))
        await db.commit()
    await bridge.recalculate()
    assert bridge.get_overlay("working", "day", "rain") == {
        "3": {"bri": 130, "ct": 370}, "4": {"bri": 130, "ct": 370},
    }
    assert bridge.get_overlay("working", "day", "any")["3"]["bri"] == 75
    await bridge.write_learned_prefs({"3": 145, "4": 145}, "working", "day", "rain")
    candidate = LightingPreferenceLearner(state.model_manager)
    assert candidate.get_preference_report()["explicit_brightness"] == {"working:day:rain": {"3": 145, "4": 145}}
    assert candidate.get_overlay("working", "day", "rain")["3"] == {"bri": 145, "ct": 370}
    revision = candidate.get_preference_report(include_revision=True)["confirmation_revision"]
    candidate.change_confirmed_brightness({"3": 145, "4": 145}, "working", "day", "rain",
                                          expected_revision=revision, replacement=160)
    bridge._load_existing()
    assert bridge.get_overlay("working", "day", "rain") == {
        "3": {"bri": 160, "ct": 370}, "4": {"bri": 160, "ct": 370},
    }
    revision = candidate.get_preference_report(include_revision=True)["confirmation_revision"]
    candidate.change_confirmed_brightness({"3": 160, "4": 160}, "working", "day", "rain",
                                          expected_revision=revision)
    bridge._load_existing()
    assert bridge.get_overlay("working", "day", "rain") == {"3": {"ct": 370}, "4": {"ct": 370}}
    bridge.clear_preferences()
    assert json.loads(path.read_bytes()) == {"schema_version": 2, "effective": {}, "explicit_brightness": {}}
    assert LightingPreferenceLearner(state.model_manager).get_preference_report()["explicit_brightness"] == {}


@pytest.mark.parametrize("activation", [False, True])
async def test_completed_reset_during_final_dispatch_still_fences_write(real_acceptance, monkeypatch, activation):
    if not activation:
        monkeypatch.setattr(lighting_learner, "CREATE_CONFIRMED_BRIGHTNESS_SNAPSHOTS", False)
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
    assert json.loads(path.read_bytes()) == ({"schema_version": 2, "effective": {}, "explicit_brightness": {}}
            if activation else {})


_CONFIRMED = "/api/learning/lighting/confirmed"
_BRIGHTNESS = "/api/rules/brightness-suggestion"
_OWNER_URL = "https://hub.test"
_LOCAL_URL = "http://localhost:8000"
_OWNER_HEADERS = {"Origin": _OWNER_URL, "Cookie": f"{owner_session.COOKIE}=fixture-owner"}
_EXPLICIT_KEY = {"X-API-Key": "fixture-api"}
_TUNNEL = {"X-Tunnel-Origin": " CloudFlare "}
_SLOT = "working:day:rain"
_TARGETS = {"3": 130, "4": 130}


@pytest.fixture
def lighting_http(real_acceptance, tmp_path, monkeypatch):
    request, offer, path = real_acceptance
    state = request.app.state
    monkeypatch.setattr(owner_session, "SESSION_DB_PATH", tmp_path / "fixture_owner.sqlite3")
    monkeypatch.setattr(owner_session, "_sessions", {"fixture-owner": owner_session.time.monotonic() + 60})
    monkeypatch.setattr(owner_session.settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS",
                        f"{_OWNER_URL},{_LOCAL_URL},http://hub.test")
    monkeypatch.setattr(owner_session.settings, "HOME_HUB_API_KEY", "fixture-api")
    monkeypatch.setattr(owner_session.settings, "HOME_HUB_SKILL_TOKEN", "fixture-skill")
    app = FastAPI()
    app.include_router(learning.router)
    app.include_router(rules.router)
    app.include_router(owner_session.router)
    for name, value in vars(state).items():
        setattr(app.state, name, value)
    path.write_text('{"schema_version":2,"effective":{},"explicit_brightness":{}}', encoding="utf-8")
    state.lighting_learner._load_existing()
    return app, offer, path


def _lighting_client(app, *, peer="192.168.1.3", url=_OWNER_URL, headers=None):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(peer, 12345)), base_url=url,
        headers=_OWNER_HEADERS if headers is None else headers,
    )


@pytest.mark.parametrize("activation", [False, True])
async def test_legacy_routed_acceptance_and_stage1_reopen(lighting_http, monkeypatch, activation):
    app, candidate, path = lighting_http
    assert lighting_learner.CREATE_CONFIRMED_BRIGHTNESS_SNAPSHOTS is True
    legacy = {"working:day:any": {"2": {"bri": 75}}}
    path.write_text(json.dumps(legacy), encoding="utf-8")
    app.state.lighting_learner._load_existing()
    offer = await app.state.rule_engine.emit_brightness_suggestion(candidate)
    sid = offer["id"]
    with monkeypatch.context() as gate:
        if not activation:
            gate.setattr(lighting_learner, "CREATE_CONFIRMED_BRIGHTNESS_SNAPSHOTS", False)
        async with _lighting_client(app, headers={}) as anonymous:
            for action in ("accept", "dismiss"):
                assert (await anonymous.post(f"{_BRIGHTNESS}/{action}/{sid}")).status_code == 401
        assert json.loads(path.read_bytes()) == legacy
        async with _lighting_client(app) as owner:
            review = await owner.post(f"{_BRIGHTNESS}/review/{sid}")
            assert review.json()["state"] == "pending"
            assert json.loads(path.read_bytes()) == legacy
            receipt = (await owner.post(f"{_BRIGHTNESS}/accept/{sid}")).json()
    assert receipt["preference_saved"] == ["3", "4"]
    assert receipt["preference_confirmed"] == (["3", "4"] if activation else [])
    saved = {_SLOT: {"3": {"bri": 130}, "4": {"bri": 130}}, **legacy}
    assert json.loads(path.read_bytes()) == (
        {"schema_version": 2, "effective": saved, "explicit_brightness": {_SLOT: _TARGETS}}
        if activation else saved
    )

    with monkeypatch.context() as rollback:
        rollback.setattr(lighting_learner, "CREATE_CONFIRMED_BRIGHTNESS_SNAPSHOTS", False)
        rollback_reader = LightingPreferenceLearner(app.state.model_manager)
        app.state.lighting_learner = rollback_reader
        await rollback_reader.recalculate()
        report = rollback_reader.get_preference_report()
        assert report.get("explicit_brightness") == ({_SLOT: _TARGETS} if activation else None)
        assert report["snapshot_format"] == ("version_2" if activation else "legacy")


@pytest.mark.parametrize("headers,allowed", [
    ({}, False), ({"Cookie": "homehub_guest_session=fixture-guest"}, False),
    ({**_OWNER_HEADERS, **_TUNNEL}, False), ({**_EXPLICIT_KEY, **_TUNNEL}, False),
    (_OWNER_HEADERS, True), (_EXPLICIT_KEY, True),
])
async def test_stage1_reset_requires_owner_or_admin_before_effects(lighting_http, monkeypatch, ml_db, headers, allowed):
    app, _, path = lighting_http
    monkeypatch.setattr(lighting_learner, "CREATE_CONFIRMED_BRIGHTNESS_SNAPSHOTS", False)
    learner = app.state.lighting_learner
    await learner.write_learned_prefs(_TARGETS, "working", "day", "rain")
    before = path.read_bytes()
    sessions = Mock(side_effect=ml_db)
    monkeypatch.setattr(database, "async_session", sessions)
    async with _lighting_client(app, headers=headers) as client:
        result = await client.delete("/api/learning/reset")
    if allowed:
        assert result.status_code == 200
        assert json.loads(path.read_bytes()) == {"schema_version": 2, "effective": {}, "explicit_brightness": {}}
        assert not learner.reset_in_progress and learner.reset_revision == 1
        sessions.assert_called_once()
    else:
        assert result.status_code == 401
        assert path.read_bytes() == before and learner.reset_revision == 0
        sessions.assert_not_called()


async def test_review_pins_exact_offer_outside_history_and_only_reads(lighting_http, ml_db, monkeypatch):
    app, candidate, path = lighting_http
    service = app.state.rule_engine
    original = await service.emit_brightness_suggestion(candidate)
    newest = await service.emit_brightness_suggestion(dict(
        candidate, scope="light", room=None, light_id="2", light_targets={"2": 154},
    ))
    async with ml_db() as db:
        unrelated = [RuleSuggestion(kind="mode", predicted_mode="working", status="pending",
                                    confidence=0.8, sample_count=8) for _ in range(53)]
        db.add_all(unrelated)
        await db.commit()
    sid = original["id"]
    url = f"{_BRIGHTNESS}/review/{sid}"
    before = path.read_bytes()
    for headers in ({}, _EXPLICIT_KEY, {**_OWNER_HEADERS, **_TUNNEL},
                    {"Origin": _OWNER_URL, "Cookie": "homehub_guest_session=fixture-guest"}):
        async with _lighting_client(app, headers=headers) as client:
            assert (await client.post(url)).status_code == 403
    monkeypatch.setattr(owner_session, "_attempts", deque())
    monkeypatch.setattr(owner_session, "_verify", lambda candidate, _: candidate == "fixture passphrase")
    async with _lighting_client(app, headers={"Origin": _OWNER_URL}) as client:
        login = await client.post("/api/owner/session", json={"password": "fixture passphrase"})
        assert login.status_code == 200
        assert path.read_bytes() == before and app.state.hue.calls == []
        history = (await client.get("/api/rules/suggestions?limit=50")).json()["suggestions"]
        assert sid not in {row["id"] for row in history}
        assert (await client.get(url)).status_code == 405
        assert (await client.post(f"{_BRIGHTNESS}/review/{2**53}")).status_code == 422
        assert (await client.post(f"{_BRIGHTNESS}/review/{unrelated[0].id}")).json() == {"state": "wrong_kind"}
        assert (await client.post(f"{_BRIGHTNESS}/review/{2**53 - 1}")).json() == {"state": "missing"}
        review = await client.post(url)
        assert review.headers["Cache-Control"] == "no-store"
        assert review.json()["state"] == "pending"
        assert review.json()["offer"]["id"] == sid
        assert review.json()["offer"]["payload"]["light_targets"] == _TARGETS
        assert path.read_bytes() == before and app.state.hue.calls == []
        app.state.automation.current_mode = "relax"
        assert (await client.post(url)).json()["state"] == "context_changed"
        app.state.automation.current_mode = "working"
        assert (await client.post(f"{_BRIGHTNESS}/dismiss/{sid}")).status_code == 200
        assert (await client.post(url)).json()["state"] == "resolved"
        assert (await client.post(f"{_BRIGHTNESS}/review/{newest['id']}")).json()["state"] == "pending"


@pytest.mark.parametrize("origins,linked", [
    ("https://192.168.1.10:8443,http://localhost:8000", True),
    ("https://192.168.1.10:8443,https://public.test:8443", True),
    ("", False),
    ("http://192.168.1.10:8000,http://localhost:8000", False),
    ("https://192.168.1.10:8443/redirect?next=/", False),
    ("https://@192.168.1.10:8443", False),
    ("https://192.168.1.11:8443", False),
    ("https://192.168.1.10:8444", False),
    ("https://192.168.1.10:08443", False),
    ("https://192.168.1.10:8443,https://192.168.1.10:08443", False),
])
async def test_brightness_scan_dispatches_view_action_or_exact_manual_review(real_acceptance, monkeypatch, origins, linked):
    request, candidate, path = real_acceptance
    state = request.app.state
    service = state.rule_engine
    config = rule_engine_service.settings
    monkeypatch.setattr(config, "APP_ENV", "production")
    monkeypatch.setattr(config, "HOME_HUB_SERVER_TLS_CERTFILE", "fixture cert path")
    monkeypatch.setattr(config, "HOME_HUB_SERVER_TLS_KEYFILE", "fixture key path")
    monkeypatch.setattr(config, "HOME_HUB_SERVER_TLS_HOST", "192.168.1.10")
    monkeypatch.setattr(config, "HOME_HUB_SERVER_TLS_PORT", 8443)
    monkeypatch.setattr(config, "HOME_HUB_OWNER_ALLOWED_ORIGINS", origins)
    notifier = NotifierService(service._ws_manager, state.automation, ntfy_topic="fixture")
    sent = asyncio.Event()

    async def capture_push(*args, **kwargs):
        sent.set()
        return SimpleNamespace(status_code=200)

    notifier._http = SimpleNamespace(post=AsyncMock(side_effect=capture_push))
    service.set_brightness_suggestion_deps(
        lighting_learner=SimpleNamespace(scan_for_suggestions=AsyncMock(return_value=[candidate])),
        notifier_service=notifier, public_base_url="http://192.168.1.99:8000",
    )
    assert await service.scan_and_emit_brightness_suggestions() == 1
    await asyncio.wait_for(sent.wait(), timeout=5)
    topic, desktop = service._ws_manager.broadcast.await_args.args
    assert topic == "notification" and desktop["kind"] == "suggestion"
    (offer,) = await service.get_suggestion_history(status="pending")
    sid = offer["id"]
    iphone = notifier._http.post.await_args.kwargs["headers"]
    assert f"Suggestion #{sid}" in desktop["body"] and "home Wi-Fi" in desktop["body"]
    if linked:
        url = f"https://192.168.1.10:8443/?brightness_suggestion={sid}"
        assert desktop["actions"] == [{"type": "view", "label": "Review suggestion", "url": url}]
        assert iphone["Actions"] == f"view, Review suggestion, {url}"
    else:
        assert desktop["actions"] == [] and "Actions" not in iphone
        assert "Suggestion History" in desktop["body"]
    assert not path.exists() and state.hue.calls == []


@pytest.mark.parametrize("host,port,origin,linked", [
    ("192.168.1.10", 443, "https://192.168.1.10", True),
    ("192.168.1.10", 443, "https://192.168.1.10:443", False),
    ("fc00::1", 8443, "https://[fc00::1]:8443", True),
    ("fc00::1", 8443, "https://[FC00:0:0:0:0:0:0:1]:8443", False),
])
def test_brightness_review_url_requires_browser_canonical_origin(monkeypatch, host, port, origin, linked):
    config = rule_engine_service.settings
    monkeypatch.setattr(config, "APP_ENV", "production")
    monkeypatch.setattr(config, "HOME_HUB_SERVER_TLS_CERTFILE", "fixture cert path")
    monkeypatch.setattr(config, "HOME_HUB_SERVER_TLS_KEYFILE", "fixture key path")
    monkeypatch.setattr(config, "HOME_HUB_SERVER_TLS_HOST", host)
    monkeypatch.setattr(config, "HOME_HUB_SERVER_TLS_PORT", port)
    monkeypatch.setattr(config, "HOME_HUB_OWNER_ALLOWED_ORIGINS", origin)
    expected = f"{origin}/?brightness_suggestion=1" if linked else None
    assert rule_engine_service._brightness_review_url(1) == expected


@pytest.mark.parametrize("second", ["saved", "failed", "cancelled"])
async def test_paused_broadcast_cannot_reorder_pair_persistence_or_dispatch(lighting_http, monkeypatch, second):
    app, candidate, path = lighting_http
    service = app.state.rule_engine
    learner = app.state.lighting_learner
    first = await service.emit_brightness_suggestion(candidate)
    paused, release = asyncio.Event(), asyncio.Event()

    async def broadcast(topic, data):
        if topic == "brightness_suggestion_dismissed" and data["id"] == first["id"]:
            paused.set()
            await release.wait()

    monkeypatch.setattr(service._ws_manager, "broadcast", broadcast)
    async with _lighting_client(app) as owner:
        a = asyncio.create_task(owner.post(f"{_BRIGHTNESS}/accept/{first['id']}"))
        try:
            await asyncio.wait_for(paused.wait(), timeout=5)
            assert json.loads(path.read_bytes())["explicit_brightness"] == {_SLOT: _TARGETS}
            assert app.state.hue.calls == []
            newer = {"3": 150, "4": 150}
            found = await service.emit_brightness_suggestion(dict(
                candidate, suggested_bri=150, light_targets=newer,
            ))
            uri = f"{_BRIGHTNESS}/accept/{found['id']}"
            if second == "failed":
                def fail(**_kwargs):
                    raise LightingPreferenceCommitError("not_committed", "injected failure")
                monkeypatch.setattr(learner, "commit_suggestion_brightness", fail)
            if second == "cancelled":
                claimed = asyncio.Event()
                claim = service.accept_brightness_suggestion
                async def pause_after_claim(**kwargs):
                    await claim(**kwargs)
                    claimed.set()
                    await asyncio.Future()
                monkeypatch.setattr(service, "accept_brightness_suggestion", pause_after_claim)
                b = asyncio.create_task(owner.post(uri))
                await asyncio.wait_for(claimed.wait(), timeout=5)
                b.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await b
            else:
                response = (await owner.post(uri)).json()
                assert response["preference_saved"] == (["3", "4"] if second == "saved" else [])
        finally:
            release.set()
            receipt = (await a).json()
    assert receipt["preference_saved"] == ["3", "4"]
    assert receipt["blocked"] == ["3", "4"]
    assert receipt["superseded"] is True
    assert json.loads(path.read_bytes())["explicit_brightness"] == {
        _SLOT: newer if second == "saved" else _TARGETS,
    }
    assert app.state.hue.calls == ([("3", {"bri": 150}), ("4", {"bri": 150})] if second == "saved" else [])


async def test_newer_offer_retires_older_overlap_in_same_slot(lighting_http, ml_db):
    app, candidate, path = lighting_http
    service = app.state.rule_engine
    older = await service.emit_brightness_suggestion(candidate)
    # Simulate two offers from overlapping historical producers in the same slot.
    newer_targets = {"3": 150, "4": 150}
    async with ml_db() as db:
        newer = RuleSuggestion(kind="brightness", predicted_mode="working", status="pending",
                               confidence=0.8, sample_count=8,
                               payload=json.dumps(dict(candidate, light_targets=newer_targets)))
        db.add(newer)
        await db.commit()
    async with _lighting_client(app) as owner:
        assert (await owner.post(f"{_BRIGHTNESS}/accept/{newer.id}")).status_code == 200
        assert (await owner.post(f"{_BRIGHTNESS}/accept/{older['id']}")).status_code == 410
    assert json.loads(path.read_bytes())["explicit_brightness"] == {_SLOT: newer_targets}


async def test_mode_change_after_database_claim_cannot_save(lighting_http, monkeypatch):
    app, candidate, path = lighting_http
    service = app.state.rule_engine
    offer = await service.emit_brightness_suggestion(candidate)
    claimed, release = asyncio.Event(), asyncio.Event()
    claim = service.accept_brightness_suggestion

    async def pause_after_claim(**kwargs):
        result = await claim(**kwargs)
        claimed.set()
        await release.wait()
        return result

    before = path.read_bytes()
    monkeypatch.setattr(service, "accept_brightness_suggestion", pause_after_claim)
    async with _lighting_client(app) as owner:
        task = asyncio.create_task(owner.post(f"{_BRIGHTNESS}/accept/{offer['id']}"))
        try:
            await asyncio.wait_for(claimed.wait(), timeout=5)
            app.state.automation.current_mode = "relax"
        finally:
            release.set()
            response = await task
        assert (response.status_code, response.json()["detail"]) == (410, "context_changed")
        review = await owner.post(f"{_BRIGHTNESS}/review/{offer['id']}")
        assert review.json()["state"] == "context_changed"
    assert path.read_bytes() == before and app.state.hue.calls == []


@pytest.mark.parametrize("age,expected", [(3599.999999, 200), (3600, 410), (3660, 410)])
async def test_real_claim_expiry_boundary(lighting_http, ml_db, monkeypatch, age, expected):
    app, candidate, path = lighting_http
    service = app.state.rule_engine
    offer = await service.emit_brightness_suggestion(candidate)
    sid = offer["id"]
    time = datetime(2026, 12, 4, 15, tzinfo=timezone.utc)

    class FixedTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return time

    async with ml_db() as db:
        await db.execute(update(RuleSuggestion).where(RuleSuggestion.id == sid)
                         .values(fired_at=time - timedelta(seconds=age)))
        await db.commit()
    monkeypatch.setattr(rule_engine_service, "datetime", FixedTime)
    before = path.read_bytes()
    async with _lighting_client(app) as owner:
        response = await owner.post(f"{_BRIGHTNESS}/accept/{sid}")
        assert response.status_code == expected
        if expected == 410:
            assert response.json()["detail"] == "expired"
            assert (await owner.post(f"{_BRIGHTNESS}/review/{sid}")).json()["state"] == "expired"
            assert path.read_bytes() == before and app.state.hue.calls == []


async def test_sweep_races_in_flight_acceptance_without_overwriting_resolution(lighting_http, monkeypatch):
    app, candidate, path = lighting_http
    service = app.state.rule_engine
    offer = await service.emit_brightness_suggestion(candidate)
    sid = offer["id"]
    time = datetime.fromisoformat(offer["fired_at"]) + timedelta(minutes=59, seconds=59)
    paused, release = asyncio.Event(), asyncio.Event()

    class ControlledTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return time

    async def broadcast(topic, data):
        if topic == "brightness_suggestion_dismissed" and data["id"] == sid:
            paused.set()
            await release.wait()

    monkeypatch.setattr(rule_engine_service, "datetime", ControlledTime)
    monkeypatch.setattr(service._ws_manager, "broadcast", broadcast)
    async with _lighting_client(app) as owner:
        accept = asyncio.create_task(owner.post(f"{_BRIGHTNESS}/accept/{sid}"))
        try:
            await asyncio.wait_for(paused.wait(), timeout=5)
            time += timedelta(seconds=1)
            assert await service.expire_stale_pending() == 0
            review = (await owner.post(f"{_BRIGHTNESS}/review/{sid}")).json()
            assert review["state"] == "resolved"
            assert review["offer"]["status"] == "accepted"
        finally:
            release.set()
            receipt = (await accept).json()
    assert receipt["preference_confirmed"] == ["3", "4"]
    assert receipt["blocked"] == ["3", "4"] and app.state.hue.calls == []
    assert json.loads(path.read_bytes())["explicit_brightness"] == {_SLOT: _TARGETS}


def _selection(revision, **updates):
    return {"revision": revision, "mode": "working", "period": "day", "weather_class": "rain",
            "expected_brightness": _TARGETS, **updates}


async def _revision(client):
    response = await client.post(f"{_CONFIRMED}/read")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    return response.json()["confirmation_revision"]


@pytest.mark.parametrize("peer,url,headers", [
    ("192.168.1.3", _OWNER_URL, {}),
    ("127.0.0.1", _LOCAL_URL, {"Origin": _LOCAL_URL}),
    ("192.168.1.3", _OWNER_URL, {"Origin": _OWNER_URL}),  # Forged origin without a session.
    ("192.168.1.3", _OWNER_URL, {"Origin": _OWNER_URL, "Cookie": "homehub_guest_session=fixture-guest"}),
    ("192.168.1.3", _OWNER_URL, {"Origin": _OWNER_URL, "Cookie": f"{owner_session.COOKIE}=unknown"}),
    ("192.168.1.3", _OWNER_URL, {**_OWNER_HEADERS, "Origin": "https://other.test"}),
    ("192.168.1.3", _OWNER_URL, {**_OWNER_HEADERS, "Host": "other.test"}),
    ("192.168.1.3", _OWNER_URL, {"Cookie": _OWNER_HEADERS["Cookie"]}),
    ("192.168.1.3", "http://hub.test", {**_OWNER_HEADERS, "Origin": "http://hub.test"}),
    ("192.168.1.3", _OWNER_URL, {**_OWNER_HEADERS, "X-Forwarded-Proto": "https"}),
    ("192.168.1.3", _OWNER_URL, {**_OWNER_HEADERS, **_TUNNEL}),
    ("127.0.0.1", _OWNER_URL, {"Origin": _OWNER_URL, **_EXPLICIT_KEY}),
    ("127.0.0.1", _OWNER_URL, {**_OWNER_HEADERS, **_TUNNEL, **_EXPLICIT_KEY,
                             "X-Skill-Token": "fixture-skill"}),
])
async def test_confirmed_controls_reject_every_non_owner_request(lighting_http, peer, url, headers):
    app, _, path = lighting_http
    learner = app.state.lighting_learner
    await learner.write_learned_prefs(_TARGETS, "working", "day", "rain")
    snapshot = path.read_bytes()
    revision = learner.get_preference_report(include_revision=True)["confirmation_revision"]
    async with _lighting_client(app, peer=peer, url=url, headers=headers) as client:
        assert (await client.post(f"{_CONFIRMED}/read")).status_code == 403
        assert (await client.patch(_CONFIRMED, json=_selection(revision, brightness=90))).status_code == 403
        assert (await client.request("DELETE", _CONFIRMED, json=_selection(revision))).status_code == 403
    assert path.read_bytes() == snapshot
    assert app.state.hue.calls == app.state.automation.stamps == []


@pytest.mark.parametrize("headers,peer,allowed", [
    (_OWNER_HEADERS, "192.168.1.3", True),
    (_EXPLICIT_KEY, "192.168.1.3", True),
    ({**_EXPLICIT_KEY, **_TUNNEL, "X-Skill-Token": "fixture-skill"}, "127.0.0.1", True),
    ({}, "127.0.0.1", False),
    ({}, "192.168.1.3", False),
    ({"Origin": _OWNER_URL}, "192.168.1.3", False),
    ({**_OWNER_HEADERS, "Origin": "https://other.test"}, "192.168.1.3", False),
    ({"Cookie": "homehub_guest_session=fixture-guest"}, "192.168.1.3", False),
    ({**_OWNER_HEADERS, **_TUNNEL}, "127.0.0.1", False),
    ({**_EXPLICIT_KEY, **_TUNNEL}, "127.0.0.1", False),
])
async def test_confirmed_acceptance_requires_genuine_owner_or_client_authority(lighting_http, headers, peer, allowed):
    app, candidate, path = lighting_http
    service = app.state.rule_engine
    before = path.read_bytes()
    offer = await service.emit_brightness_suggestion(candidate)
    async with _lighting_client(app, peer=peer, headers=headers) as client:
        response = await client.post(f"/api/rules/brightness-suggestion/accept/{offer['id']}")
    assert response.status_code == (200 if allowed else 401)
    if allowed:
        assert response.json()["preference_saved"] == ["3", "4"]
        assert response.json()["preference_confirmed"] == ["3", "4"]
        assert json.loads(path.read_bytes())["explicit_brightness"] == {_SLOT: _TARGETS}
    else:
        assert [row["id"] for row in await service.get_suggestion_history(status="pending")] == [offer["id"]]
        assert path.read_bytes() == before
        assert app.state.hue.calls == app.state.automation.stamps == []


def test_learning_controls_and_brightness_accept_are_absent_from_public_allowlists():
    for method, path in [
        ("POST", f"{_CONFIRMED}/read"), ("PATCH", _CONFIRMED), ("DELETE", _CONFIRMED),
        ("POST", "/api/rules/brightness-suggestion/accept/17"),
        ("POST", "/api/rules/brightness-suggestion/dismiss/17"),
        ("POST", "/api/rules/brightness-suggestion/review/17"),
        ("DELETE", "/api/learning/reset"),
    ]:
        assert not guest_gateway._is_allowed_api(method, path)
        assert not tunnel_proxy._is_allowed(method, path)


async def test_owner_corrects_and_forgets_exact_pair_without_dispatching(lighting_http, monkeypatch):
    app, _, path = lighting_http
    manager = app.state.model_manager
    manager.save_model("lighting_prefs", {
        "schema_version": 2, "explicit_brightness": {},
        "effective": {
            _SLOT: {"2": {"bri": 72}, "3": {"ct": 370}, "4": {"hue": 0, "sat": 80}},
            "working:day:any": {"3": {"bri": 100}},
        },
    })
    learner = app.state.lighting_learner
    learner._load_existing()
    await learner.write_learned_prefs(_TARGETS, "working", "day", "rain")
    scanner = AsyncMock()
    recalculate = AsyncMock()
    dispatch = AsyncMock()
    monkeypatch.setattr(learner, "recalculate", recalculate)
    monkeypatch.setattr(app.state.rule_engine, "scan_and_emit_brightness_suggestions", scanner)
    monkeypatch.setattr(rules, "dispatch_manual_light", dispatch)
    async with _lighting_client(app, peer="127.0.0.1", url=_LOCAL_URL,
                                headers={**_OWNER_HEADERS, "Origin": _LOCAL_URL}) as client:
        assert "confirmation_revision" not in (await client.get("/api/learning/lighting")).json()
        revision = await _revision(client)
        stale = _selection(revision, expected_brightness={"3": 131, "4": 131}, brightness=90)
        response = await client.patch(_CONFIRMED, json=stale)
        assert response.status_code == 409
        assert response.json() == {"outcome": "not_committed", "reason": "stale"}
        unconfirmed = _selection(revision, expected_brightness={"2": 72}, brightness=90)
        assert (await client.patch(_CONFIRMED, json=unconfirmed)).status_code == 409
        response = await client.patch(_CONFIRMED, json=_selection(revision, brightness=90))
        assert response.json() == {"outcome": "committed", "follow_up_failed": False}
        assert json.loads(path.read_bytes()) == {
            "schema_version": 2,
            "effective": {_SLOT: {"2": {"bri": 72}, "3": {"bri": 90, "ct": 370},
                                  "4": {"bri": 90, "hue": 0, "sat": 80}},
                          "working:day:any": {"3": {"bri": 100}}},
            "explicit_brightness": {_SLOT: {"3": 90, "4": 90}},
        }
        revision = await _revision(client)
        response = await client.request("DELETE", _CONFIRMED, json=_selection(
            revision, expected_brightness={"3": 90, "4": 90},
        ))
        assert response.json() == {"outcome": "committed", "follow_up_failed": False}
    restored = LightingPreferenceLearner(manager).get_preference_report()
    assert restored["preferences"] == {
        _SLOT: {"2": {"bri": 72}, "3": {"ct": 370}, "4": {"hue": 0, "sat": 80}},
        "working:day:any": {"3": {"bri": 100}},
    }
    assert restored["explicit_brightness"] == {}
    scanner.assert_not_called()
    recalculate.assert_not_called()
    dispatch.assert_not_called()
    assert app.state.hue.calls == app.state.automation.stamps == []


async def test_confirmed_mutation_fences_aba_reset_and_restart(lighting_http):
    app, _, path = lighting_http
    learner = app.state.lighting_learner
    await learner.write_learned_prefs(_TARGETS, "working", "day", "rain")
    async with _lighting_client(app) as client:
        initial = await _revision(client)
        await learner.recalculate()
        assert await _revision(client) == initial
        assert (await client.patch(_CONFIRMED, json=_selection(initial, brightness=110))).status_code == 200
        assert (await client.patch(_CONFIRMED, json=_selection(
            await _revision(client), expected_brightness={"3": 110, "4": 110}, brightness=130,
        ))).status_code == 200
        assert (await client.request("DELETE", _CONFIRMED, json=_selection(initial))).status_code == 409
        before_reset = await _revision(client)
        reset = learner.begin_reset()
        blocked = (await client.post(f"{_CONFIRMED}/read")).json()
        assert blocked["persistence_blocked"] and "confirmation_revision" not in blocked
        assert (await client.patch(_CONFIRMED, json=_selection(before_reset, brightness=110))).status_code == 409
        learner.finish_reset(reset)
        await learner.write_learned_prefs(_TARGETS, "working", "day", "rain")
        assert (await client.request("DELETE", _CONFIRMED, json=_selection(before_reset))).status_code == 409
        before_restart = await _revision(client)
        app.state.lighting_learner = LightingPreferenceLearner(app.state.model_manager)
        snapshot = path.read_bytes()
        assert await _revision(client) != before_restart
        assert (await client.request("DELETE", _CONFIRMED, json=_selection(before_restart))).status_code == 409
        assert path.read_bytes() == snapshot


@pytest.mark.parametrize("updates", [
    {"revision": "invalid"}, {"mode": "working:day"}, {"period": "now"},
    {"weather_class": "rain:desk"}, {"zone_at_time": "\n"}, {"zone_at_time": False},
    {"expected_brightness": {"3": 130}}, {"expected_brightness": {"3": 130, "4": 131}},
    {"expected_brightness": {"3": "130", "4": 130}}, {"expected_brightness": {"8": 130}},
    {"brightness": True}, {"brightness": "131"}, {"brightness": 131.0}, {"brightness": 0},
    {"brightness": 255}, {"brightness": 130}, {"brightness": None}, {"unrecognized": True},
])
async def test_malformed_corrections_do_not_touch_preferences(lighting_http, updates):
    app, _, path = lighting_http
    await app.state.lighting_learner.write_learned_prefs(_TARGETS, "working", "day", "rain")
    meta = path.with_name("model_meta.json")
    before = path.read_bytes(), meta.read_bytes()
    async with _lighting_client(app) as client:
        selection = _selection(await _revision(client), brightness=140)
        assert (await client.patch(_CONFIRMED, json={**selection, **updates})).status_code == 422
        assert (path.read_bytes(), meta.read_bytes()) == before


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
@pytest.mark.parametrize("fault,status,expected_outcome", [
    ("before_replace", 503, "not_committed"),
    ("after_replace", 200, "committed"),
    ("ambiguous", 503, "unknown"),
])
async def test_confirmed_change_receipt_matches_atomic_commit(lighting_http, monkeypatch, method, fault, status,
                                                             expected_outcome):
    app, _, path = lighting_http
    await app.state.lighting_learner.write_learned_prefs(_TARGETS, "working", "day", "rain")
    original = path.read_bytes()
    real_replace = lighting_learner.os.replace

    def replace(source, target):
        if target != path:
            real_replace(source, target)
            return
        if fault == "after_replace":
            real_replace(source, target)
        elif fault == "ambiguous":
            target.write_bytes(b"fixture unrecognized contents")
        raise OSError("synthetic replace failure")

    monkeypatch.setattr(lighting_learner.os, "replace", replace)
    async with _lighting_client(app) as client:
        revision = await _revision(client)
        body = _selection(revision, **({"brightness": 110} if method == "PATCH" else {}))
        response = await client.request(method, _CONFIRMED, json=body)
        assert response.status_code == status
        assert response.json()["outcome"] == expected_outcome
        report = (await client.post(f"{_CONFIRMED}/read")).json()
    if fault == "before_replace":
        assert report["confirmation_revision"] == revision
        assert path.read_bytes() == original
    elif fault == "after_replace":
        assert response.json()["follow_up_failed"] is True
        assert report["confirmation_revision"] != revision
        expected = {_SLOT: {"3": 110, "4": 110}} if method == "PATCH" else {}
        assert report["explicit_brightness"] == json.loads(path.read_bytes())["explicit_brightness"] == expected
    else:
        assert report["persistence_blocked"]
        assert "confirmation_revision" not in report and "explicit_brightness" not in report
    assert app.state.hue.calls == app.state.automation.stamps == []
