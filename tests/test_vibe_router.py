"""Tests for the staged-arrival VibeRouter (GH#107 NL layer)."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.api.routes.scenes import SCENE_PRESETS
from backend.services.effect_manager import EffectManager
from backend.services.light_applicator import LightApplyResult
from backend.services.personality.vibe_router import (
    PENDING_ARRIVAL_VIBE_KEY,
    VibePlan,
    VibeRouter,
    VibeRouterError,
)

pytestmark = pytest.mark.asyncio


class FakeSettings:
    def __init__(self):
        self.store = {}

    async def save(self, key, value):
        self.store[key] = value

    async def load(self, key):
        return self.store.get(key)


class FakeAutomation:
    def __init__(self, *, release_succeeds=True, events=None):
        self.current_mode = "idle"
        self.release_succeeds = release_succeeds
        self.events = events if events is not None else []
        self.set_manual_override = AsyncMock(side_effect=self._set_manual_override)
        self.mark_light_manual = MagicMock(side_effect=self._mark_light_manual)
        self.persist_manual_light_ownership = AsyncMock(
            side_effect=self._persist_manual_light_ownership,
        )
        self.establish_effect_release = AsyncMock(
            side_effect=self._establish_effect_release,
        )

    async def _set_manual_override(self, *_args, **_kwargs):
        self.events.append("mode")
        return True

    def _mark_light_manual(self, *_args, **_kwargs):
        self.events.append("manual_stamp")

    async def _persist_manual_light_ownership(self):
        self.events.append("persist_ownership")

    async def _establish_effect_release(
        self, _states, _transitiontime, release_light_ids,
    ) -> LightApplyResult:
        self.events.append("safe_scene")
        successful = set(release_light_ids) if self.release_succeeds else set()
        return LightApplyResult(successful=successful)


def _router(app_state, settings, db_engine, *, anthropic_api_key=None):
    return VibeRouter(
        app_state=app_state,
        save_setting=settings.save,
        load_setting=settings.load,
        session_factory=async_sessionmaker(
            db_engine, class_=AsyncSession, expire_on_commit=False,
        ),
        anthropic_api_key=anthropic_api_key,
    )


async def test_rules_parse_coming_home_with_friends(db_engine):
    settings = FakeSettings()
    router = _router(SimpleNamespace(), settings, db_engine)

    plan, cache_hit, cost = await router.parse(
        "I'm coming back to the apartment with friends, set the mood"
    )

    assert plan.mode == "social"
    assert plan.scene_id == "house_party"
    assert plan.parser == "rules"
    assert cache_hit is False
    assert cost == 0.0


async def test_ambiguous_parse_without_anthropic_key_fails_cleanly(db_engine):
    settings = FakeSettings()
    router = _router(SimpleNamespace(), settings, db_engine, anthropic_api_key="")

    with pytest.raises(VibeRouterError, match="ANTHROPIC_API_KEY"):
        await router.parse("make it feel like a private gallery opening")


async def test_handle_request_stages_when_away(db_engine):
    settings = FakeSettings()
    notifier = MagicMock()
    notifier.emit_alert = AsyncMock()
    app_state = SimpleNamespace(
        away_manager=SimpleNamespace(away=True),
        notifier=notifier,
    )
    router = _router(app_state, settings, db_engine)

    result = await router.handle_request(
        transcript="coming home with friends, party mood",
        source="ios_shortcut:vibe",
    )

    assert result["staged"] is True
    assert result["applied"] is False
    pending = settings.store[PENDING_ARRIVAL_VIBE_KEY]
    assert pending["plan"]["scene_id"] == "house_party"
    notifier.emit_alert.assert_awaited_once()


@pytest.mark.parametrize("staged", [False, True])
async def test_superseded_override_never_sends_a_scene_or_reports_success(db_engine, mock_hue, staged):
    settings = FakeSettings()
    automation = FakeAutomation()
    automation.set_manual_override = AsyncMock(return_value=False)
    router = _router(SimpleNamespace(automation=automation, hue=mock_hue), settings, db_engine, anthropic_api_key="")
    router._log_request = AsyncMock()
    with patch("backend.services.personality.vibe_router._activate_scene_safely") as scene:
        if staged:
            plan, *_ = await router.parse("party mood")
            await router.stage_for_arrival(plan, transcript="party mood", source="ios_shortcut")
            pending = settings.store[PENDING_ARRIVAL_VIBE_KEY]
            result = await router.apply_pending_arrival(source="arrival:ios_shortcut")
            assert result["status"] == "not_applied" and result["applied"] is False
            assert settings.store[PENDING_ARRIVAL_VIBE_KEY] == pending
        else:
            with pytest.raises(VibeRouterError, match="not applied"):
                await router.handle_request(transcript="party mood", source="ios_shortcut")
        scene.assert_not_awaited()
    automation.set_manual_override.assert_awaited_once()
    automation.mark_light_manual.assert_not_called()
    assert router._log_request.await_args.kwargs["applied"] is False


async def test_staged_replacement_survives_a_slow_arrival(db_engine):
    settings = FakeSettings()
    router = _router(SimpleNamespace(), settings, db_engine, anthropic_api_key="")
    first, *_ = await router.parse("party mood")
    second, *_ = await router.parse("sunset")
    await router.stage_for_arrival(first, transcript="party mood", source="app")
    entered, release = asyncio.Event(), asyncio.Event()

    async def slow_apply(plan, *, source):
        assert plan.mode == first.mode
        entered.set()
        await release.wait()
        return True

    router.apply_plan = slow_apply
    task = asyncio.create_task(router.apply_pending_arrival(source="arrival"))
    await asyncio.wait_for(entered.wait(), 1)
    newer = asyncio.create_task(router.stage_for_arrival(second, transcript="sunset", source="app"))
    await asyncio.sleep(0)
    release.set()
    await asyncio.gather(task, newer)
    assert settings.store[PENDING_ARRIVAL_VIBE_KEY]["plan"] == second.to_dict()


async def test_apply_pending_arrival_applies_mode_then_scene_and_clears(db_engine, mock_hue, mock_hue_v2, mock_ws):
    settings = FakeSettings()
    settings.store[PENDING_ARRIVAL_VIBE_KEY] = {
        "transcript": "party mood",
        "source": "ios_shortcut:vibe",
        "plan": VibePlan(
            mode="social",
            scene_id="house_party",
            acknowledgement="Party lighting ready.",
            confidence=0.9,
            parser="rules",
        ).to_dict(),
    }
    events = []
    automation = FakeAutomation(events=events)
    event_logger = MagicMock()
    event_logger.log_scene_activation = AsyncMock()
    effect_manager = EffectManager(mock_hue_v2)

    async def stop_effect_all():
        events.append("no_effect")
        return True

    mock_hue_v2.stop_effect_all = stop_effect_all
    app_state = SimpleNamespace(
        automation=automation,
        hue=mock_hue,
        hue_v2=mock_hue_v2,
        effect_manager=effect_manager,
        ws_manager=mock_ws,
        event_logger=event_logger,
    )
    router = _router(app_state, settings, db_engine)

    result = await router.apply_pending_arrival(source="arrival:ios_shortcut")

    assert result["plan"]["scene_id"] == "house_party"
    automation.set_manual_override.assert_awaited_once_with(
        "social", source="api:arrival:ios_shortcut"
    )
    automation.establish_effect_release.assert_awaited_once()
    assert events[:3] == ["mode", "safe_scene", "no_effect"]
    expected_stamps = [
        ((str(light_id), state), {})
        for light_id, state in SCENE_PRESETS["house_party"]["lights"].items()
    ]
    assert automation.mark_light_manual.call_args_list == expected_stamps
    automation.persist_manual_light_ownership.assert_awaited_once_with()
    assert events[3:] == ["manual_stamp"] * len(expected_stamps) + ["persist_ownership"]
    event_logger.log_scene_activation.assert_awaited_once()
    assert settings.store[PENDING_ARRIVAL_VIBE_KEY] == {}


async def test_apply_pending_arrival_retains_pending_vibe_when_safe_release_fails(
    db_engine, mock_hue, mock_hue_v2, mock_ws,
):
    settings = FakeSettings()
    pending = {
        "transcript": "party mood",
        "source": "ios_shortcut:vibe",
        "plan": VibePlan(
            mode="social",
            scene_id="house_party",
            acknowledgement="Party lighting ready.",
            confidence=0.9,
            parser="rules",
        ).to_dict(),
    }
    settings.store[PENDING_ARRIVAL_VIBE_KEY] = pending
    automation = FakeAutomation(release_succeeds=False)
    event_logger = MagicMock()
    event_logger.log_scene_activation = AsyncMock()
    app_state = SimpleNamespace(
        automation=automation,
        hue=mock_hue,
        hue_v2=mock_hue_v2,
        effect_manager=EffectManager(mock_hue_v2),
        ws_manager=mock_ws,
        event_logger=event_logger,
    )
    router = _router(app_state, settings, db_engine)

    with pytest.raises(
        VibeRouterError,
        match="safe effect release not established",
    ):
        await router.apply_pending_arrival(source="arrival:ios_shortcut")

    automation.set_manual_override.assert_awaited_once_with(
        "social", source="api:arrival:ios_shortcut"
    )
    automation.establish_effect_release.assert_awaited_once()
    automation.mark_light_manual.assert_not_called()
    automation.persist_manual_light_ownership.assert_not_awaited()
    event_logger.log_scene_activation.assert_not_awaited()
    assert settings.store[PENDING_ARRIVAL_VIBE_KEY] == pending


async def test_apply_plan_scopes_curated_effect_to_l1_through_l5(
    db_engine, mock_hue, mock_hue_v2, mock_ws,
):
    """Effect-bearing vibe presets must not turn Plant Wash into a bridge target."""
    settings = FakeSettings()
    automation = FakeAutomation()
    mock_hue_v2.mapped_light_ids = ["1", "2", "3", "4", "5", "6"]
    mock_hue_v2.set_effect = AsyncMock(return_value=True)
    mock_hue_v2.set_effect_all = AsyncMock(return_value=True)
    app_state = SimpleNamespace(
        automation=automation,
        hue=mock_hue,
        effect_manager=EffectManager(mock_hue_v2),
        ws_manager=mock_ws,
    )
    router = _router(app_state, settings, db_engine)
    plan = VibePlan(
        mode="relax",
        scene_id="ember",
        acknowledgement="Ember lighting ready.",
        confidence=1.0,
        parser="test",
    )

    with patch("backend.services.effect_manager.asyncio.sleep", new=AsyncMock()):
        await router.apply_plan(plan, source="test")

    mock_hue_v2.set_effect.assert_has_awaits([
        call(light_id, "fire") for light_id in ["1", "2", "3", "4", "5"]
    ])
    assert [args.args[0] for args in mock_hue_v2.set_effect.await_args_list] == [
        "1", "2", "3", "4", "5",
    ]
    mock_hue_v2.set_effect_all.assert_not_awaited()
    automation.persist_manual_light_ownership.assert_awaited_once_with()
    assert automation.events == (
        ["mode", "safe_scene"]
        + ["manual_stamp"] * automation.mark_light_manual.call_count + ["persist_ownership"]
    )


async def test_apply_plan_leaves_effect_free_curated_preset_without_starting_effect(
    db_engine, mock_hue, mock_hue_v2, mock_ws,
):
    settings = FakeSettings()
    automation = FakeAutomation()
    mock_hue_v2.set_effect = AsyncMock(return_value=True)
    mock_hue_v2.set_effect_all = AsyncMock(return_value=True)
    app_state = SimpleNamespace(
        automation=automation,
        hue=mock_hue,
        effect_manager=EffectManager(mock_hue_v2),
        ws_manager=mock_ws,
    )
    router = _router(app_state, settings, db_engine)
    plan = VibePlan("social", "house_party", "Party lighting ready.", 1.0, "test")

    await router.apply_plan(plan, source="test")

    mock_hue_v2.set_effect.assert_not_awaited()
    mock_hue_v2.set_effect_all.assert_not_awaited()
    automation.persist_manual_light_ownership.assert_awaited_once_with()
    assert automation.events == (
        ["mode", "safe_scene"]
        + ["manual_stamp"] * automation.mark_light_manual.call_count + ["persist_ownership"]
    )
