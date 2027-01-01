"""No real providers, speakers, lights or account credentials."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from backend.services.personality.vibe_router import (
    PENDING_ARRIVAL_VIBE_KEY, RESERVATIONS_KEY, VIBE_DAILY_COST_CAP_KEY,
    VibeRouter, VibeRouterError,
)
from scripts.eval_vibe_intents import CASES, rule_intent

pytestmark = pytest.mark.asyncio
COMMAND = "Help me unwind with soft lights"


def make_router(*, away=False):
    store = {}

    async def load(key):
        return store.get(key)

    async def save(key, value):
        store[key] = value

    router = VibeRouter(
        app_state=SimpleNamespace(away_manager=SimpleNamespace(away=away)),
        save_setting=save, load_setting=load, openai_api_key="fixture",
    )
    router.apply_plan = AsyncMock(return_value=True)
    router._daily_spend_usd = AsyncMock(return_value=0)
    router._log_request = AsyncMock()
    return router, store


def response(text='{"intent":"relax"}', *, status="completed", kind="output_text", code=200):
    return httpx.Response(code, request=httpx.Request("POST", "https://example.invalid"), json={
        "status": status,
        "output": [
            {"type": "reasoning"},
            {"type": "message", "role": "assistant", "status": "completed",
             "content": [{"type": kind, "text": text}]},
        ],
        "usage": {"input_tokens": 200, "output_tokens": 10},
    })


@pytest.mark.parametrize("away", [False, True])
async def test_no_action_does_not_change_queued_plan_or_call_provider(away):
    router, store = make_router(away=away)
    store[PENDING_ARRIVAL_VIBE_KEY] = {"transcript": "sunset"}
    blocked = [text for text, expected in CASES if expected in ("hold", "sleeping")]
    blocked += [
        "Show me the party scene settings", "Give me a list of party lighting options",
        "I want a reminder to set the party lights", "Set party mood for next Friday",
        "Set the lights for a party at 7 pm", "Set kitchen lights to 10%",
        "Turn on the lights in the kitchen", "Turn on kitchen lighting",
        "Set cozy lights in an hour", "Friends", "guests", "people over",
        "Set cozy lights in a minute", "Set lights in the office for work",
        "Don’t start a party", "What is dinner lighting", "Turn off the party lights",
        "Set party or sunset lighting", "I don't want neon", "Set the lights for game day",
        "Set party lights?", "Make it a party without music", "I bought a cookbook",
        "Can you tell me about the party scene", "Set cozy lighting but not neon",
        "Make the lights cozy and play jazz", "Set lights for gaming and cooking",
        "Do not set the mood for friends", "Set the party lights to stay off",
    ]
    with patch.object(httpx.AsyncClient, "post") as post:
        for phrase in blocked:
            with pytest.raises(VibeRouterError, match="No lighting change"):
                await router.handle_request(transcript=phrase, source="test")
    post.assert_not_called()
    router.apply_plan.assert_not_awaited()
    assert store == {PENDING_ARRIVAL_VIBE_KEY: {"transcript": "sunset"}}


async def test_baseline_rules_and_bounded_fallback():
    router, store = make_router()
    for phrase, expected in CASES:
        if expected in ("hold", "sleeping") or rule_intent(phrase) is None:
            continue
        plan, _, cost = await router.parse(phrase)
        assert (plan.scene_id or plan.mode) == expected and cost == 0
    assert [phrase for phrase, _ in CASES if rule_intent(phrase) is None] == [
        "Set lighting for meal preparation", COMMAND,
    ]
    with patch.object(httpx.AsyncClient, "post", return_value=response()) as post:
        first, second = await asyncio.gather(router.parse(COMMAND), router.parse(COMMAND.upper()))
        assert post.await_count == 1
        assert post.await_args.args == ("https://api.openai.com/v1/responses",)
        packet = post.await_args.kwargs["json"]
        assert packet["input"] == COMMAND.lower()
        assert packet["store"] is False and "tools" not in packet
        assert packet["max_output_tokens"] == 64
        assert first[0].mode == "relax" and first[0].scene_id is None
        assert first[0].parser == "openai"
        assert first[2] == pytest.approx(0.000025)
        assert second == (first[0], True, 0.0)
    assert store[RESERVATIONS_KEY]["daily"] == 1


@pytest.mark.parametrize("bad", [
    response(status="incomplete"), response(kind="refusal"), response(code=429),
    response('{"intent":"sleeping"}'), response('{"intent":"social"}'),
    response('{"intent":"gameday"}'), response('{"intent":"house_party"}'),
    response('{"intent":"relax","apply":true}'), response('{"intent":"hold"}'),
    response("untrusted"), httpx.ReadTimeout("untrusted"),
])
async def test_refuse_or_fail_closed_and_charge_attempt(bad):
    router, store = make_router(away=True)
    with patch.object(httpx.AsyncClient, "post", side_effect=[bad]):
        with pytest.raises(VibeRouterError) as error:
            await router.handle_request(transcript=COMMAND, source="test")
        assert "untrusted" not in str(error.value)
    assert store[RESERVATIONS_KEY]["daily"] == 1
    assert PENDING_ARRIVAL_VIBE_KEY not in store
    assert not router._cache
    router.apply_plan.assert_not_awaited()


async def test_concurrent_budget_survives_restart():
    router, store = make_router()
    store[VIBE_DAILY_COST_CAP_KEY] = {"usd": 0.001}
    with patch.object(httpx.AsyncClient, "post", return_value=response(code=503)) as post:
        results = await asyncio.gather(router.parse(COMMAND), router.parse("Set soft lighting"),
                                       return_exceptions=True)
        assert all(isinstance(result, VibeRouterError) for result in results)
        restarted, fresh = make_router()
        fresh.update(store)
        with pytest.raises(VibeRouterError, match="budget"):
            await restarted.parse(COMMAND)
        fresh[VIBE_DAILY_COST_CAP_KEY] = {"usd": 0.5}
        fresh[RESERVATIONS_KEY]["monthly"] = 5000
        with pytest.raises(VibeRouterError, match="budget"):
            await restarted.parse(COMMAND)
        assert post.await_count == 1
        assert (await restarted.parse("sunset"))[2] == 0


async def test_block_old_unsafe_pending_plan():
    router, store = make_router()
    for phrase, mode, scene in [
        ("Do not start a party", "social", "house_party"),
        ("sunset", "social", "sunset_strip"), ("Set the lights for sleep", "sleeping", None),
    ]:
        store[PENDING_ARRIVAL_VIBE_KEY] = {
            "transcript": phrase, "plan": {"mode": mode, "scene_id": scene},
        }
        with pytest.raises(VibeRouterError):
            await router.apply_pending_arrival(source="test")
        assert store[PENDING_ARRIVAL_VIBE_KEY]["transcript"] == phrase
    router.apply_plan.assert_not_awaited()
