"""The library must not pass old Hue choices off as a successful read."""
import asyncio
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

from backend.api.routes import scenes
from backend.services import hue_v2_service as hue


def scene(name="Dawn"):
    return {"id": "hue-1", "type": "scene", "metadata": {"name": name},
            "actions": [{"target": {"rtype": "light", "rid": "desk"}}]}


@pytest.fixture
def bridge(monkeypatch):
    clock = SimpleNamespace(now=1000)
    monkeypatch.setattr(hue, "time", SimpleNamespace(monotonic=lambda: clock.now))
    client = hue.HueV2Service("bridge.invalid", "test")
    client._connected = True
    client.limit_inventory(["1"])
    client._v2_to_v1 = {"desk": "1"}
    replies = [{"data": [scene()], "errors": []}]

    async def get(path):
        assert path == "/scene"
        msg = replies.pop(0)
        if isinstance(msg, Exception):
            raise msg
        if callable(msg):
            msg = await msg()
        return httpx.Response(200, json=msg, request=httpx.Request("GET", "https://bridge.invalid"))

    client._client = SimpleNamespace(get=get)
    return client, replies, clock


async def test_failed_refresh_drops_previous_choices_even_inside_cache_window(bridge):
    service, replies, _ = bridge
    assert (await service.get_scenes())[0]["name"] == "Dawn"
    replies.extend([httpx.ReadTimeout("slow"), {"data": [], "errors": []}])
    assert await service.get_scenes(force_refresh=True) == []
    assert await service.get_scenes() == []
    assert not replies


@pytest.mark.parametrize("failure", [
    httpx.ReadTimeout("slow"), {"errors": [{"description": "offline"}], "data": [scene()]},
    {"errors": []}, {"errors": [], "data": {}}, {"errors": [], "data": [None]},
    {"errors": [], "data": [scene("   ")]}, {"errors": [], "data": [scene(None)]},
    {"errors": [], "data": [dict(scene(), metadata={})]},
    {"errors": [], "data": [{k: v for k, v in scene().items() if k != "metadata"}]},
    {"errors": [], "data": [scene(), scene("Duplicate")]},
])
async def test_scene_list_separates_bridge_loss_and_empty_inventory(monkeypatch, bridge, failure):
    service, replies, clock = bridge
    app = FastAPI()
    app.state.hue_v2 = service
    app.include_router(scenes.router)

    async def saved():
        return [{"id": 7, "name": "Tea", "category": "cozy", "effect": None, "light_states": {}}]

    monkeypatch.setattr(scenes, "_saved_scenes", saved)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api:
        async def read():
            response = await api.get("/api/scenes")
            assert response.status_code == 200
            assert response.headers["cache-control"] == "no-store"
            body = response.json()
            assert any(row["source"] == "preset" for row in body["scenes"])
            assert any(row["id"] == "custom_7" for row in body["scenes"])
            names = [row["name"] for row in body["scenes"] if row["source"] == "bridge"]
            return names, body["hue_valid_for_ms"]

        assert await read() == (["Dawn"], 300_000)
        clock.now += 299.5
        assert await read() == (["Dawn"], 500)
        clock.now += 0.5
        replies.extend([failure, {"data": [scene("Dusk")], "errors": []}])
        assert await read() == ([], 0)
        assert await read() == (["Dusk"], 300_000)
        clock.now += 300
        replies.append({"data": [], "errors": []})
        assert await read() == ([], 300_000)
        service._connected = False
        assert await read() == ([], 0)
        assert not replies


@pytest.mark.parametrize("change", ["connection", "inventory"])
async def test_late_scene_reply_cannot_repopulate_replaced_inventory(bridge, change):
    service, replies, _ = bridge
    waiting = asyncio.Event()
    release = asyncio.Event()

    async def pending():
        waiting.set()
        await release.wait()
        return {"data": [scene("Old")], "errors": []}

    replies[:] = [pending, {"data": [scene("New")], "errors": []}]
    read = asyncio.create_task(service.get_scenes())
    await asyncio.wait_for(waiting.wait(), timeout=1)
    if change == "connection":
        service._client = SimpleNamespace(get=service._client.get)
    else:
        service._v1_to_v2 = {"1": "desk"}
        service.limit_inventory(["1"])
    release.set()
    assert await read == []
    assert (await service.get_scenes())[0]["name"] == "New"


async def test_reconnect_forgets_the_old_scene_list(bridge):
    service, replies, clock = bridge
    assert (await service.get_scenes())[0]["name"] == "Dawn"
    client = service._client

    async def close():
        pass

    client.aclose = close
    await service.close()
    service._client = SimpleNamespace(get=client.get)
    service._connected = True
    clock.now += 1
    replies.append({"data": [scene("Evening")], "errors": []})
    assert (await service.get_scenes())[0]["name"] == "Evening"


@pytest.mark.parametrize("result", [
    {"errors": [], "data": []}, {"errors": [], "data": [scene()]},
    {"errors": ["unavailable"], "data": []},
])
async def test_concurrent_readers_share_empty_failed_and_populated_results(bridge, result):
    service, replies, _ = bridge
    reads = []

    async def slow():
        reads.append(1)
        await asyncio.sleep(0)
        return result

    replies[:] = [slow] * 4
    values = await asyncio.gather(*(service.scene_inventory() for _ in range(4)))
    assert len(reads) == 1
    assert all(value == values[0] for value in values)
    if result["errors"]:
        assert values[0] == ([], 0)
    else:
        assert values[0][1] == 300_000
        assert await service.scene_inventory() == values[0]
        assert len(reads) == 1


async def test_bridge_budget_includes_lock_wait_and_keeps_presets(monkeypatch, bridge):
    service, replies, _ = bridge
    app = FastAPI()
    app.state.hue_v2 = service
    app.include_router(scenes.router)
    monkeypatch.setattr(scenes, "_saved_scenes", lambda: asyncio.sleep(0, result=[]))
    monkeypatch.setattr(scenes, "_HUE_SCENE_TIMEOUT", 0.03)
    started = asyncio.Event()

    async def slow():
        started.set()
        await asyncio.Event().wait()

    replies[:] = [slow]
    holder = asyncio.create_task(service.get_scenes())
    try:
        await asyncio.wait_for(started.wait(), 1)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api:
            response = await asyncio.wait_for(api.get("/api/scenes"), 1)
        result = response.json()
        assert result["hue_valid_for_ms"] == 0
        assert any(row["source"] == "preset" for row in result["scenes"])
    finally:
        holder.cancel()
        await asyncio.gather(holder, return_exceptions=True)


async def test_explicit_hue_refresh_rechecks_a_cached_scene(monkeypatch, bridge):
    service, replies, _ = bridge
    app = FastAPI()
    app.state.hue_v2 = service
    app.include_router(scenes.router)
    monkeypatch.setattr(scenes, "_saved_scenes", lambda: asyncio.sleep(0, result=[]))
    assert (await service.get_scenes())[0]["name"] == "Dawn"
    replies.append({"data": [scene("Dusk")], "errors": []})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api:
        response = await api.get("/api/scenes?refresh_hue=true")
    rows = [row for row in response.json()["scenes"] if row["source"] == "bridge"]
    assert [row["name"] for row in rows] == ["Dusk"]
    assert not replies


async def test_explicit_preflight_starts_after_the_selection_even_if_a_read_is_pending(bridge):
    service, replies, _ = bridge
    started = asyncio.Event()
    release = asyncio.Event()

    async def earlier_inventory():
        started.set()
        await release.wait()
        return {"data": [scene("Dawn")], "errors": []}

    replies[:] = [earlier_inventory, {"data": [scene("Dusk")], "errors": []}]
    earlier = asyncio.create_task(service.get_scenes())
    await asyncio.wait_for(started.wait(), 1)
    refresh = asyncio.create_task(service.get_scenes(force_refresh=True))
    await asyncio.sleep(0)
    release.set()
    assert (await earlier)[0]["name"] == "Dawn"
    assert (await refresh)[0]["name"] == "Dusk"
    assert not replies
