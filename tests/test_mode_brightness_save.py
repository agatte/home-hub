"""Failed and overlapping mode edits must preserve confirmed settings."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.api.routes import automation, routines
from backend.api.schemas.automation import ModeBrightnessConfig, ModeVolumeCurvesConfig
from backend.services.automation_engine import AutomationEngine


@pytest.mark.asyncio
async def test_failed_brightness_save_does_not_change_the_next_edit(monkeypatch):
    initial = ModeBrightnessConfig(gaming=1.2).model_dump()
    stored = initial.copy()
    engine = SimpleNamespace(mode_brightness=initial.copy())
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(automation=engine)))
    applied = []

    def apply(values):
        applied.append(values)
        engine.mode_brightness = values.copy()

    async def save(key, values):
        assert key == automation.BRIGHTNESS_CONFIG_KEY
        if values["gaming"] == 1.4:
            raise RuntimeError("commit failed")
        stored.update(values)

    engine.update_mode_brightness = apply
    monkeypatch.setattr(automation, "save_setting", save)
    with pytest.raises(RuntimeError, match="commit failed"):
        await automation.update_mode_brightness(ModeBrightnessConfig(gaming=1.4), request)
    assert not applied
    assert await automation.get_mode_brightness(request) == stored == initial

    next_edit = {**await automation.get_mode_brightness(request), "working": 1.15}
    result = await automation.update_mode_brightness(ModeBrightnessConfig(**next_edit), request)
    assert result == {"status": "ok"}
    assert applied == [stored]
    assert stored == engine.mode_brightness == {**initial, "working": 1.15}


@pytest.mark.asyncio
async def test_disconnect_after_commit_keeps_brightness_edits_and_reads_in_order(monkeypatch):
    monkeypatch.setattr(automation, "_brightness_lock", asyncio.Lock())
    committed, release = asyncio.Event(), asyncio.Event()
    stored, applied = [], []
    engine = SimpleNamespace(mode_brightness=ModeBrightnessConfig().model_dump())
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(automation=engine)))

    def apply(values):
        applied.append(values)
        engine.mode_brightness = values.copy()

    async def save(key, values):
        stored.append(values)
        if len(stored) == 1:
            committed.set()
            await release.wait()

    engine.update_mode_brightness = apply
    monkeypatch.setattr(automation, "save_setting", save)
    first = ModeBrightnessConfig(gaming=1.4)
    second = ModeBrightnessConfig(gaming=1.4, working=1.15)
    writing = asyncio.create_task(automation.update_mode_brightness(first, request))
    await asyncio.wait_for(committed.wait(), 1)
    writing.cancel()
    reading = asyncio.create_task(automation.get_mode_brightness(request))
    following = asyncio.create_task(automation.update_mode_brightness(second, request))
    await asyncio.sleep(0)
    paused = not reading.done() and not following.done() and len(stored) == 1
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await writing
    seen, result = await asyncio.gather(reading, following)
    assert paused
    assert seen == first.model_dump()
    assert result == {"status": "ok"}
    assert applied == stored == [first.model_dump(), second.model_dump()]
    assert engine.mode_brightness == stored[-1]


@pytest.mark.asyncio
async def test_overlapping_volume_edits_preserve_both_curves(monkeypatch):
    monkeypatch.setattr(automation, "_volume_lock", asyncio.Lock())
    started, release = asyncio.Event(), asyncio.Event()
    stored = {}
    request = SimpleNamespace(headers={})

    async def load(key):
        return stored.copy()

    async def save(key, values):
        if "working" not in values:
            started.set()
            await release.wait()
        stored.clear()
        stored.update(values)

    monkeypatch.setattr(automation, "load_setting", load)
    monkeypatch.setattr(automation, "save_setting", save)
    gaming = dict(day=30, evening=20, night=10, fade_duration_s=2)
    working = {**gaming, "day": 15}
    a = asyncio.create_task(automation.update_mode_volume(ModeVolumeCurvesConfig(gaming=gaming), request))
    await asyncio.wait_for(started.wait(), 1)
    b = asyncio.create_task(automation.update_mode_volume(ModeVolumeCurvesConfig(working=working), request))
    await asyncio.sleep(0)
    release.set()
    results = await asyncio.gather(a, b)
    assert [r["status"] for r in results] == ["ok", "ok"]
    assert stored == {"gaming": gaming, "working": working}


@pytest.fixture
async def dashboard(db_engine, monkeypatch):
    monkeypatch.setattr(routines, "async_session", async_sessionmaker(db_engine, expire_on_commit=False))
    monkeypatch.setattr(automation, "_brightness_lock", asyncio.Lock())
    monkeypatch.setattr(automation, "_volume_lock", asyncio.Lock())
    app = FastAPI()
    app.include_router(automation.router)
    engine = AutomationEngine(None, None, None, mode_brightness={"gameday": 1.25, "pregameday": .8})
    engine.gaming_effect = "candle"
    app.state.automation = engine
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test/api/automation/") as client:
        yield client


@pytest.mark.parametrize("available", [True, False])
async def test_live_reads_never_confirm_fallback_defaults(available):
    app = FastAPI()
    app.include_router(automation.router)
    config = {"enabled": False, "override_timeout_hours": 7, "gaming_effect": "candle"}
    brightness = ModeBrightnessConfig(working=1.1).model_dump()
    if available:
        app.state.automation = SimpleNamespace(**config, mode_brightness=brightness)
    else:
        config = automation.AutomationConfig().model_dump()
        brightness = ModeBrightnessConfig().model_dump()

    # Direct callers omit the query argument, just like legacy GETs.
    request = SimpleNamespace(app=app)
    assert (await automation.get_config(request)).model_dump() == config
    assert await automation.get_mode_brightness(request) == brightness
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test/api/automation/") as client:
        for path, expected in (("config", config), ("mode-brightness", brightness)):
            assert (await client.get(path)).json() == expected
            assert (await client.get(path + "?require_live=false")).json() == expected
            result = await client.get(path + "?require_live=true")
            if available:
                assert result.status_code == 200 and result.json() == expected
            else:
                assert result.status_code == 503


async def test_stale_tabs_edit_only_the_selected_setting(dashboard):
    async def edit(path, change, expected):
        response = await dashboard.post(path, json=change)
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "config": expected}
        assert (await dashboard.get(path)).json() == expected

    previous = (await dashboard.get("config")).json()
    await edit("config", {"enabled": False}, {**previous, "enabled": False})
    await edit("config", {"override_timeout_hours": 5}, {
        "enabled": False, "override_timeout_hours": 5, "gaming_effect": "candle",
    })

    before = (await dashboard.get("mode-brightness")).json()
    await edit("mode-brightness", {"gaming": 1.2}, {**before, "gaming": 1.2})
    expected = {**before, "gaming": 1.2, "working": 1.1}
    await edit("mode-brightness", {"working": 1.1}, expected)
    assert await routines.load_setting(automation.BRIGHTNESS_CONFIG_KEY) == expected
    assert expected["gameday"] == 1.25 and expected["pregameday"] == .8

    hidden = {"pregameday": {"night": 17}}
    await routines.save_setting(automation.MODE_VOLUME_CURVES_KEY, hidden)
    curves = (await dashboard.get("mode-volume")).json()
    assert curves["pregameday"]["night"] == 17 and "gameday" in curves
    for field, value in (("day", 45), ("night", 0), ("fade_duration_s", 3)):
        curves["working"][field] = value
        await edit("mode-volume", {"working": {field: value}}, curves)
    # Unedited periods must continue to follow the policy defaults.
    assert await routines.load_setting(automation.MODE_VOLUME_CURVES_KEY) == {
        **hidden, "working": {"day": 45, "night": 0, "fade_duration_s": 3},
    }


@pytest.mark.parametrize("path, invalid", [
    ("config", [
        {"enabled": 0}, {"enabled": None}, {"enabled": "false"}, {"gaming_effect": "test"},
        {"enabled": True, "override_timeout_hours": 5}, {"enabled": True, "unknown": 1},
        *[{"override_timeout_hours": h} for h in (0, 13, False, "4", 1.5)],
    ]),
    ("mode-brightness", [
        {"idle": 1}, {"gaming": 1, "working": 1},
        *[{"working": v} for v in (.29, 1.51, True, "1.1", None)],
    ]),
    ("mode-volume", [
        {"idle": {"day": 20}}, {"working": {}}, {"working": {"dawn": 5}},
        {"working": {"day": 5, "night": 10}}, {"working": {"day": 5}, "relax": {"day": 7}},
        *[{"working": {"day": v}} for v in (-1, 101, 2.5, True, "5", None)],
        *[{"working": {"fade_duration_s": v}} for v in (0, 31)],
    ]),
])
async def test_one_known_field_with_a_valid_value_is_required(dashboard, path, invalid):
    before = (await dashboard.get(path)).json()
    for body in ({}, [], *invalid):
        response = await dashboard.post(path, json=body)
        assert response.status_code == 422, body
    assert (await dashboard.get(path)).json() == before
    assert await routines.load_setting(automation.MODE_VOLUME_CURVES_KEY) == {}
    assert await routines.load_setting(automation.BRIGHTNESS_CONFIG_KEY) == {}


@pytest.mark.parametrize("path, change", [
    ("config", {"enabled": False}),
    ("mode-brightness", {"working": 1.1}),
    ("mode-volume", {"working": {"day": 45}}),
])
async def test_edits_require_the_same_credentials_as_put(dashboard, monkeypatch, path, change):
    monkeypatch.setattr(automation.settings, "HOME_HUB_API_KEY", "test-key")
    monkeypatch.setattr(automation.settings, "HOME_HUB_SKILL_TOKEN", "test-skill")
    headers = {"X-Tunnel-Origin": "cloudflare", "X-API-Key": "test-key"}
    before = (await dashboard.get(path)).json()
    for send in (dashboard.put, dashboard.post):
        assert (await send(path, json=change, headers=headers)).status_code == 401
    assert (await dashboard.get(path)).json() == before
    headers["X-Skill-Token"] = "test-skill"
    assert (await dashboard.post(path, json=change, headers=headers)).status_code == 200


@pytest.mark.parametrize("path, first, next_edit", [
    ("mode-brightness", {"gaming": 1.2}, {"working": 1.1}),
    ("mode-volume", {"working": {"day": 45}}, {"working": {"night": 7}}),
])
async def test_failed_field_is_not_replayed_on_the_next_save(dashboard, monkeypatch, path, first, next_edit):
    before = (await dashboard.get(path)).json()
    with monkeypatch.context() as m:
        m.setattr(automation, "save_setting", AsyncMock(side_effect=RuntimeError("commit failed")))
        assert (await dashboard.post(path, json=first)).status_code == 500
    assert (await dashboard.get(path)).json() == before
    expected = {**before, **next_edit}
    if path == "mode-volume":
        expected["working"] = {**before["working"], **next_edit["working"]}
    saved = await dashboard.post(path, json=next_edit)
    assert saved.json() == {"status": "ok", "config": expected}
    assert (await dashboard.get(path)).json() == expected


@pytest.mark.parametrize("path", ["mode-brightness", "mode-volume"])
async def test_disconnect_during_put_cannot_let_a_post_merge_stale_values(dashboard, monkeypatch, path):
    started, release = asyncio.Event(), asyncio.Event()
    writes = []

    async def save(key, values):
        writes.append(values)
        if len(writes) == 1:
            started.set()
            await release.wait()
        await routines.save_setting(key, values)

    monkeypatch.setattr(automation, "save_setting", save)
    initial = (await dashboard.get(path)).json()
    if path == "mode-volume":
        first = {"working": {**initial["working"], "day": 45}}
        second = {"working": {"night": 7}}
        expected = {**initial, "working": {**first["working"], "night": 7}}
    else:
        first, second = {"gaming": 1.2}, {"working": 1.1}
        expected = {**initial, **first, **second}

    async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
        pending = tasks.create_task(dashboard.put(path, json=first))
        await started.wait()
        pending.cancel()
        following = tasks.create_task(dashboard.post(path, json=second))
        await asyncio.sleep(0)
        stalled = not pending.done() and not following.done() and len(writes) == 1
        release.set()
    assert stalled and pending.cancelled() and len(writes) == 2
    assert following.result().json() == {"status": "ok", "config": expected}
    assert (await dashboard.get(path)).json() == expected


async def test_dashboard_gets_no_invented_home_during_startup():
    app = FastAPI()
    app.include_router(automation.router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test/api/automation/") as client:
        defaults = (await client.get("status")).json()
        assert defaults["house_state"] == "home" and defaults["activity"] == "general"
        assert (await client.get("status?require_live=false")).json() == defaults
        assert (await client.get("status?require_live=true")).status_code == 503
        engine = AutomationEngine(None, None, None)
        try:
            app.state.automation = engine
            live = await client.get("status?require_live=true")
            assert live.status_code == 200
            assert live.json() == (await client.get("status")).json()
        finally:
            await engine.close()
