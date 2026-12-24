"""Exercise the real desktop activity → Music fact path with synthetic reports."""

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.api.routes.automation import report_activity
from backend.api.schemas.automation import ActivityReport
from backend.services.automation_engine import AutomationEngine
from backend.services.music_curator import MusicCuratorContextBuilder


@pytest.fixture
def state(mock_hue, mock_hue_v2, mock_ws, monkeypatch):
    engine = AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)
    monkeypatch.setattr(engine, "_apply_mode", AsyncMock())
    return SimpleNamespace(automation=engine)


async def _report(state, name, **changes):
    fields = {
        "device": "desktop", "foreground": name, "foreground_kind": "game",
        "candidate_mode": "gaming", "candidate_reason": "foreground_game",
        "gaming_qualification": "foreground_game",
        **changes,
    }
    factors = [{"key": k, "value": v} for k, v in fields.items()]
    request = SimpleNamespace(app=SimpleNamespace(state=state))
    return await report_activity(ActivityReport(mode="gaming", factors=factors), request)


async def _facts(state):
    context = await MusicCuratorContextBuilder(state).build("gaming")
    return context.facts


@pytest.mark.parametrize(("name", "game"), [
    ("league of legends.exe", "league_of_legends"),
    ("leagueoflegends.exe", "league_of_legends"),
    ("valheim.exe", "valheim"),
    ("rustclient.exe", "rust"),
])
async def test_fresh_games_are_music_only(state, name, game):
    await _report(state, name)
    facts = await _facts(state)
    assert facts["gaming_identity_trusted"].value is True
    assert facts["game"].usable and facts["game"].value == game
    assert name not in repr(facts)
    assert state.automation.current_game is None


@pytest.mark.parametrize(("name", "changes"), [
    ("leagueclient.exe", {"champion": "Synthetic"}),
    ("steam.exe", {}),
    ("unknown.exe", {"matched_game_process": "valheim.exe"}),
    ("valheim.exe", {"candidate_mode": "working"}),
    ("valheim.exe", {"foreground_kind": "other"}),
    ("valheim.exe", {"gaming_qualification": "background_game_not_foreground"}),
    ("valheim.exe", {"gaming_qualification": "foreground_runelite_java"}),
    ("valheim.exe", {"device": "latitude"}),
])
async def test_unqualified_or_unknown_game_is_generic(state, name, changes):
    await _report(state, name, **changes)
    facts = await _facts(state)
    assert facts["gaming_identity_trusted"].value is False
    assert "game" not in facts or not facts["game"].usable


async def test_latest_report_replaces_identity_without_changing_rust_lighting(state):
    await _report(state, "rustclient.exe", game="rust")
    assert (await _facts(state))["game"].value == "rust"
    assert state.automation.current_game == "rust"
    await _report(state, "leagueclient.exe")
    facts = await _facts(state)
    assert not facts["gaming_identity_trusted"].value
    assert "game" not in facts or not facts["game"].usable


@pytest.mark.parametrize("failure", ["expired", "future", "unaccepted", "missing", "replaced"])
async def test_game_requires_same_fresh_accepted_desktop_report(state, failure):
    await _report(state, "valheim.exe")
    engine = state.automation
    assert (await _facts(state))["game"].usable
    reports = engine._last_process_observation_by_device
    obs = reports["desktop"]
    if failure in {"expired", "future"}:
        delta = timedelta(seconds=-31 if failure == "expired" else 5)
        reports["desktop"] = replace(obs, received_at=obs.received_at + delta)
    elif failure == "unaccepted":
        engine._last_process_semantic_by_device.clear()
    elif failure == "missing":
        state.desk_monitor = None
    else:
        # New observation accepted by the engine before route publication.
        await engine.report_activity("gaming", source="process", factors=[
            {"key": "device", "value": "desktop"},
            {"key": "candidate_mode", "value": "gaming"},
            {"key": "gaming_qualification", "value": "foreground_game"},
        ])
    facts = await _facts(state)
    assert not facts["gaming_identity_trusted"].value
    assert "game" not in facts or not facts["game"].usable


async def test_rejected_game_cannot_replace_accepted_context(state, monkeypatch):
    await _report(state, "valheim.exe")
    assert (await _facts(state))["game"].value == "valheim"
    with monkeypatch.context() as m:
        m.setattr(state.automation, "is_dnd_active", lambda: True)
        result = await _report(state, "league of legends.exe")
        assert result["semantic_disposition"] == "rejected"
    facts = await _facts(state)
    assert not facts["gaming_identity_trusted"].value
    assert "game" not in facts or not facts["game"].usable
