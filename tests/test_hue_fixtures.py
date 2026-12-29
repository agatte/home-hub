"""Real discovery, owner routing and CLIP v2 projection with synthetic Hue resources."""

import asyncio
from copy import deepcopy
import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

from fastapi import FastAPI
import httpx
import pytest

from backend.api import owner_session
from backend.api.routes import host, hue_fixtures, lights
from backend.services.automation_engine import AutomationEngine
from backend.services.hue_fixtures import GradientBinding, HueFixtures
from backend.services.hue_service import HueService
from backend.services.hue_v2_service import HueV2Service
from backend.services.light_state_calculator import ALL_LIGHT_IDS

ID = "001122334455aabb"
ORIGIN = "https://owner.invalid"
PATH = "/api/lighting/fixtures"
ASSIGN = PATH + "/bedroom-gradient"
COMMAND = ASSIGN + "/state"
NUMBER = "28"
ROLE = "bedroom_gradient"


def uid(n):
    return str(UUID(int=n))


def light(n, gradient=False):
    base = {
        "type": "light", "id_v1": f"/lights/{n}", "id": uid(n),
        "owner": {"rid": uid(n + 1000), "rtype": "device"},
        "on": {"on": True}, "dimming": {"brightness": 14.2}, "mode": "normal",
        "effects": {"status": "no_effect"}, "dynamics": {"status": "none"},
        "color": {
            "xy": {"x": .35, "y": .36},
            "gamut": {
                "red": {"x": .6915, "y": .3083},
                "green": {"x": .17, "y": .7},
                "blue": {"x": .1532, "y": .0475},
            },
        },
        "color_temperature": {"mirek_schema": {"mirek_minimum": 153, "mirek_maximum": 500}},
    }
    if gradient:
        base["gradient"] = {
            "points_capable": 5, "mode": "interpolated_palette",
            "mode_values": ["interpolated_palette", "interpolated_palette_mirrored"],
            "points": [{"color": {"xy": {"x": x, "y": y}}} for x, y in ((.4, .45), (.5, .29))],
        }
    return base


class Room:
    def __init__(self):
        self.v1 = HueService("offline.invalid", "test")
        self.v2 = HueV2Service("offline.invalid", "test")
        self.v1._bridge = self
        for service in (self.v1, self.v2):
            service.limit_inventory(ALL_LIGHT_IDS)
            service._connected = True
            service._verified_id = ID
        self.inventory = {}
        self.rows = []
        for i in (1, 2, 3, 4, 5, 6, 15, int(NUMBER)):
            self.add(i, gradient=i in {2, int(NUMBER)})
        self.primary = self.rows[-1]
        self.calls = []
        self.bulbs = []
        self.storage = {}
        self.scenes = []
        self.errors = []
        self.result = None
        self.on_scan = None
        self.on_write = None
        self.on_save = None
        self.persist = AsyncMock()
        self.app = FastAPI()
        self.app.include_router(hue_fixtures.router)
        self.app.include_router(lights.router)

    def add(self, number, gradient=False):
        self.rows.append(light(number, gradient))
        self.inventory[str(number)] = {
            "name": "Bedroom Gradient",
            "uniqueid": f"01:02:03:04:05:06:07:{number:02x}-0b",
            "state": {"on": True, "bri": 36, "reachable": True},
        }

    def get_api(self):
        return {"lights": deepcopy(self.inventory)}

    def set_light(self, lid, state):
        self.bulbs.append((lid, deepcopy(state)))
        self.inventory[str(lid)]["state"].update(state)
        return [[{"success": {f"/lights/{lid}/state/{key}": val}} for key, val in state.items()]]

    async def v2_request(self, request):
        path = request.url.path
        if request.method == "GET":
            if path == "/light":
                if self.on_scan:
                    await self.on_scan()
                return httpx.Response(200, json={"data": self.rows, "errors": self.errors})
            if path.startswith("/scene"):
                return httpx.Response(200, json={"data": self.scenes, "errors": self.errors})
        assert request.method == "PUT"
        self.calls.append((path, json.loads(request.content)))
        if self.on_write:
            await self.on_write()
        if self.result is not None:
            if isinstance(self.result, Exception):
                raise self.result
            return httpx.Response(self.result[0], json=self.result[1])
        _, rtype, rid = path.split("/")
        return httpx.Response(200, json={"errors": [], "data": [{"rid": rid, "rtype": rtype}]})

    async def load(self, key):
        return deepcopy(self.storage.get(key, {}))

    async def save(self, key, value):
        if self.on_save:
            await self.on_save()
        self.storage[key] = deepcopy(value)

    async def boot(self):
        self.engine = engine = AutomationEngine(self.v1, self.v2, None)
        engine._effect_manager._tracker_known = True
        engine._effect_manager._startup_observation_pending = False
        engine._persist_override_state = self.persist
        engine._current_mode = "working"
        self.boundary = engine.lighting_transition_boundary
        self.v1.set_transition_boundary(self.boundary)
        self.registry = HueFixtures(
            self.v1, self.v2, engine, self.boundary, load_setting=self.load, save_setting=self.save,
            travel_armed=lambda: getattr(self.app.state, "travel_armed", False),
        )
        self.app.state.hue_fixtures = self.registry
        self.app.state.hue = self.v1
        self.app.state.automation = engine
        await self.registry.restore()

    async def report(self):
        response = await self.owner.get(PATH)
        assert response.status_code == 200
        assert "no-store" in response.headers["cache-control"]
        assert response.headers["cross-origin-resource-policy"] == "same-origin"
        assert not any(v in response.text for v in (
            ID, uid(28), uid(1028), "uniqueid", "enrollment_id", "bridge_id", "resource_id",
            "01:02:03:04:05:06:07:",
        ))
        return response.json()

    async def candidate(self):
        return next(f for f in (await self.report())["fixtures"] if f["id"] == NUMBER)

    async def enroll(self):
        token = (await self.candidate())["token"]
        response = await self.owner.put(ASSIGN, json={"token": token, "enabled": True})
        assert response.status_code == 200 and response.json() == {"status": "acknowledged"}
        linked = await self.candidate()
        assert linked["role"] == ROLE and linked["token"] != token
        return linked["token"]


@pytest.fixture
async def room(monkeypatch):
    for name in ("STATE_FILE", "RETURNING_HOME_STATE_FILE"):
        monkeypatch.setattr(host, name, SimpleNamespace(exists=lambda: False))
    monkeypatch.setattr(owner_session.settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS", ORIGIN)
    monkeypatch.setattr(owner_session.settings, "HOME_HUB_API_KEY", "test-only-api")
    monkeypatch.setattr(owner_session, "_sessions", {"owner": float("inf")})
    def empty_store():
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE owner_sessions (token_hash TEXT, expires_at INTEGER)")
        return db

    monkeypatch.setattr(owner_session, "_open_session_store", empty_store)
    r = Room()
    headers = {
        "Origin": ORIGIN, "Sec-Fetch-Site": "same-origin",
        "Sec-Fetch-Dest": "empty", "Sec-Fetch-Mode": "same-origin",
    }
    async with (
        httpx.AsyncClient(base_url="https://test.invalid", transport=httpx.MockTransport(r.v2_request)) as client,
        httpx.AsyncClient(base_url=ORIGIN, transport=httpx.ASGITransport(app=r.app),
                          cookies={owner_session.COOKIE: "owner"}, headers=headers) as owner,
    ):
        r.v2._client, r.owner = client, owner
        await r.v2._build_id_map()
        await r.boot()
        yield r


async def test_discovery_visible_owner_only_non_actuating(room):
    r = room
    r.owner.headers.pop("origin")  # A normal same-origin GET can omit it.
    snapshot = await r.report()
    r.owner.headers["origin"] = ORIGIN
    assert snapshot["secure"] and not snapshot["missing"] and snapshot["status"] == "ready"
    a, b = snapshot["fixtures"]
    assert (a["id"], b["id"]) == ("15", "28")  # Never assume light 7.
    assert a["name"] == b["name"] and not a["eligible"] and b["eligible"]
    assert b["brightness"] == 14 and len(b["points"]) == 2 and b["max_points"] == 5
    assert (await r.owner.put(ASSIGN, json={"token": a["token"], "enabled": True})).status_code == 409
    r.add(37, gradient=True)
    assert len((await r.report())["fixtures"]) == 3
    token = await r.enroll()
    assert r.registry.selected(token).light_id == NUMBER
    r.inventory[NUMBER]["name"] = "New name"
    renamed = await r.candidate()
    assert renamed["token"] == token and renamed["name"] == "New name"
    assert sum(f["eligible"] for f in (await r.report())["fixtures"]) == 1
    assert all(f["id"] not in ALL_LIGHT_IDS for f in snapshot["fixtures"])
    assert len(r.storage) == 1 and not r.calls and not r.bulbs


@pytest.mark.parametrize("header,value", [
    ("Origin", "https://elsewhere.invalid"), ("X-Tunnel-Origin", "cloudflare"),
    ("X-Tunnel-Origin", "anything"), ("X-Forwarded-For", "127.0.0.1"),
    ("Host", "elsewhere.invalid"), ("Cookie", ""),
])
async def test_owner_context_required_even_with_key(room, header, value):
    r = room
    token = await r.enroll()
    for method, path, data in (("GET", PATH, None), ("PUT", ASSIGN, {"enabled": False, "token": token}),
                               ("PUT", COMMAND, {"token": token, "on": True})):
        res = await r.owner.request(method, path, json=data, headers={header: value, "X-API-Key": "test-only-api"})
        assert res.status_code == 403
    assert r.registry.selected(token) and not r.calls


@pytest.mark.parametrize("name,val", [
    ("Sec-Fetch-Site", "same-site"), ("Sec-Fetch-Mode", "navigate"), ("Sec-Fetch-Dest", "document"),
])
async def test_no_navigation_or_other_site_read(room, name, val):
    assert (await room.owner.get(PATH, headers={name: val})).status_code == 403


@pytest.mark.parametrize("kind", [
    "missing", "number", "endpoint", "device", "resource", "capability", "mode", "duplicate tag",
])
async def test_replaced_assignment_is_never_a_writer(room, kind):
    r = room
    token = await r.enroll()
    link = r.registry.selected(token)
    if kind == "missing":
        r.rows.pop()
    if kind == "number":
        r.inventory["45"] = r.inventory.pop(NUMBER)
        r.primary["id_v1"] = "/lights/45"
    if kind == "endpoint":
        r.inventory[NUMBER]["uniqueid"] += "-changed"
    if kind == "device":
        r.primary["owner"]["rid"] = uid(203)
    if kind == "resource":
        r.primary["id"] = uid(99)
    if kind == "capability":
        r.primary["gradient"]["points_capable"] = 2
    if kind == "mode":
        r.primary["gradient"]["mode_values"].pop()
    if kind == "duplicate tag":
        r.inventory["15"]["uniqueid"] = r.inventory[NUMBER]["uniqueid"]
    report = await r.report()
    assert report["missing"]
    old = report["fixtures"][0]
    assert old["token"] == token and old["role"] == ROLE and not old["reachable"]
    assert old["on"] is None and old["points"] == []
    assert not any(row["eligible"] for row in report["fixtures"])
    assert await r.registry.get_light(link) is None
    assert (await r.owner.put(COMMAND, json={"token": token, "on": True})).status_code != 200
    assert (await r.owner.put(ASSIGN, json={"token": token, "enabled": False})).status_code == 200
    assert not r.engine.bedroom_gradient_binding
    assert not r.calls


@pytest.mark.parametrize("mutation", ["clone", "null", "error", "alternate", "uuid", "malformed", "empty ID"])
async def test_incomplete_or_untrusted_inventory_denies_actions(room, mutation):
    r = room
    token = await r.enroll()
    if mutation == "clone":
        r.rows.append({**r.primary, "id": uid(81)})
    if mutation == "null":
        r.primary["type"] = None
    if mutation == "error":
        r.errors = [{"description": "private failure"}]
    if mutation == "alternate":
        r.v2._verified_id = "abcdef0123456789"
    if mutation == "uuid":
        r.rows.append({"type": "light", "id": uid(28)})
    if mutation == "malformed":
        r.primary["id_v1"] = "/lights//28"
    if mutation == "empty ID":
        r.primary["id"] = " "
    snapshot = await r.report()
    assert snapshot["status"] == "unavailable" and snapshot["fixtures"] == []
    assert (await r.owner.put(COMMAND, json={"token": token, "brightness": 17})).status_code != 200
    assert not r.calls


async def test_offline_restoration_and_aba(room):
    r = room
    before = await r.candidate()
    token = await r.enroll()
    link = r.registry.selected(token)
    r.v2._connected = False
    await r.boot()
    assert r.engine.bedroom_gradient_binding == link
    assert (await r.report())["status"] == "unavailable"
    r.v2._connected = True
    restored = await r.candidate()
    assert restored["role"] == ROLE and token != restored["token"]
    assert (await r.owner.put(COMMAND, json={"token": token, "brightness": 17})).status_code == 409
    assert (await r.owner.put(ASSIGN, json={"token": restored["token"], "enabled": False})).status_code == 200
    assert (await r.owner.put(ASSIGN, json={"token": before["token"], "enabled": True})).status_code == 409
    replacement = await r.enroll()
    assert r.registry.selected(replacement).enrollment_id != link.enrollment_id
    assert not r.registry.current(link) and not r.calls


@pytest.mark.parametrize("field,value", [
    ("max_points", True), ("light_id", "3"), ("light_id", "027"), ("bridge_id", "abc"),
    ("resource_id", "bad"), ("modes", []), ("enrollment_id", None), ("tag", {}), ("unknown", "other"),
])
async def test_broken_saved_role_never_overwrites_or_adopts(room, field, value):
    await room.enroll()
    record = next(iter(room.storage.values()))
    record[field] = value
    await room.boot()
    assert room.engine.bedroom_gradient_binding is None
    assert (await room.report())["status"] == "unavailable"
    assert next(iter(room.storage.values())) == record
    assert "unlink_token" not in await room.report()


async def test_revocation_during_discovery_or_link(room):
    r = room
    candidate = await r.candidate()

    async def revoke():
        owner_session._sessions["owner"] = 0

    r.on_scan = revoke
    assert (await r.owner.get(PATH)).status_code == 403
    owner_session._sessions["owner"] = float("inf")
    r.on_scan = revoke
    res = await r.owner.put(ASSIGN, json={"token": candidate["token"], "enabled": True})
    assert res.status_code == 403 and not r.storage and not r.calls


async def test_concurrent_enrollment_and_cancelled_persistence(room):
    r = room
    entered, release = asyncio.Event(), asyncio.Event()

    async def stall():
        entered.set()
        await release.wait()

    r.on_save = stall
    token = (await r.candidate())["token"]
    a = asyncio.create_task(r.registry.assign(token, True, context_valid=lambda: True))
    await asyncio.wait_for(entered.wait(), 2)
    b = asyncio.create_task(r.registry.assign(token, True, context_valid=lambda: True))
    a.cancel()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await a
    assert await b == "changed"
    assert GradientBinding.restore(next(iter(r.storage.values()))) == r.engine.bedroom_gradient_binding
    assert not r.calls


async def test_save_failure_preserves_authority(room):
    async def fail():
        raise OSError("synthetic settings failure")
    token = await room.enroll()
    room.on_save = fail
    result = await room.owner.put(ASSIGN, json={"token": token, "enabled": False})
    assert result.status_code == 409 and result.json()["detail"] == "unconfirmed"
    assert room.registry.selected(token) and not room.calls


@pytest.mark.parametrize("bad", [
    {}, {"mode": "interpolated_palette"}, {"on": 1}, {"on": "true"}, {"on": None},
    {"on": False, "brightness": 13}, {"brightness": 0}, {"brightness": 101}, {"brightness": 2.5},
    {"color": "#000000"}, {"points": ["#123456"]}, {"points": ["#abcdef"] * 6},
    {"points": ["#FF8822", "#000000"]}, {"points": ["#abcd01", "#0abc22"], "mode": "not_available"},
    {"resume": False}, {"resume": True, "on": True}, {"id": "1", "on": True},
    {"points": ["#ff8800", "#9a7236"], "color": "#ff8800"},
])
async def test_bad_actions_are_rejected_before_device_access(room, bad):
    token = await room.enroll()
    room.on_scan = AsyncMock()
    result = await room.owner.put(COMMAND, json={"token": token, **bad})
    assert result.status_code == 422
    room.on_scan.assert_not_awaited()
    assert not room.calls


# Cross-layer coverage through the actual engine, transition boundary and CLIP adapter.
@pytest.mark.parametrize("intent,field", [
    ({"brightness": 1}, "dimming"), ({"brightness": 100}, "dimming"),
    ({"on": False}, "on"), ({"color": "#FF0149"}, "color"),
    ({"points": ["#f98a3d", "#df7ea1"]}, "gradient"),
    ({"points": ["#f18886", "#fedccb", "#123456", "#aabbcc", "#332211"],
      "mode": "interpolated_palette_mirrored"}, "gradient"),
])
async def test_native_owner_action_and_real_resume(room, intent, field):
    r = room
    token = await r.enroll()
    link = r.registry.selected(token)
    response = await r.owner.put(COMMAND, json={"token": token, **intent})
    assert response.status_code == 200, response.text
    assert response.json() == {"status": "acknowledged"}
    assert len(r.calls) == 1 and not r.bulbs
    path, payload = r.calls[0]
    assert path == "/light/" + uid(28) and set(payload) == {field}
    if "points" in intent:
        assert payload[field]["mode"] == intent.get("mode", "interpolated_palette")
        assert len(payload[field]["points"]) == len(intent["points"])
    assert r.engine.bedroom_gradient_manual(link)
    # This simulated bridge acknowledged the request but reports the old
    # state. The UI must never be told the requested state was observed.
    report = await r.candidate()
    assert report["on"] is True and report["brightness"] == 14
    assert report["manual"]
    assert not r.engine._manual_light_overrides
    assert (await r.owner.put(COMMAND, json={"token": token, "resume": True})).status_code == 200
    assert not (await r.candidate())["manual"] and len(r.calls) == 1
    assert r.persist.await_count == 2


@pytest.mark.parametrize("intent", [{"brightness": 4}, {"color": "#ea701a"},
                                    {"points": ["#123456", "#321456"]}])
async def test_edit_when_dark_does_not_power_on(room, intent):
    room.inventory[NUMBER]["state"]["on"] = room.primary["on"]["on"] = False
    token = await room.enroll()
    response = await room.owner.put(COMMAND, json={"token": token, **intent})
    assert response.status_code == 200, response.text
    assert len(room.calls) == 1 and "on" not in room.calls[0][1]
    assert not (await room.candidate())["on"]


@pytest.mark.parametrize("result", [
    (200, {"errors": [{"type": 3}], "data": [{"rid": uid(28), "rtype": "light"}]}),
    (200, {"data": [{"rid": uid(28), "rtype": "light"}]}),
    (200, {"errors": [], "data": []}),
    (200, {"errors": [], "data": [{"rid": uid(28), "rtype": "light"}] * 2}),
    (200, {"errors": [], "data": [{"rid": uid(28), "rtype": "scene"}]}),
    (200, {"errors": [], "data": [{"rid": uid(6), "rtype": "light"}]}),
    (206, {"errors": [], "data": [{"rid": uid(28), "rtype": "light"}]}),
    (500, {"data": [{"rid": uid(28), "rtype": "light"}], "errors": []}),
    TimeoutError(), httpx.ReadError("fixture-private-outcome"),
])
async def test_uncertain_receipt_never_sets_manual_or_retries(room, result):
    token = await room.enroll()
    room.result = result
    res = await room.owner.put(COMMAND, json={"token": token, "on": False})
    assert res.status_code == 409 and res.json()["detail"] == "unconfirmed"
    assert not (await room.candidate())["manual"] and len(room.calls) == 1
    assert not room.v1._power_writes
    room.persist.assert_not_awaited()


@pytest.mark.parametrize("change", ["travel", "return", "session", "owner", "endpoint", "fault", "stream"])
async def test_last_moment_replacement_or_lock_prevents_put(room, change, monkeypatch):
    r = room
    token = await r.enroll()
    count = 0

    async def intervene():
        nonlocal count
        count += 1
        if count != 2:
            return
        if change == "travel":
            r.app.state.travel_armed = True
        if change == "return":
            monkeypatch.setattr(host, "RETURNING_HOME_STATE_FILE", SimpleNamespace(exists=lambda: True))
        if change == "session":
            owner_session._sessions["owner"] = 0
        if change == "owner":
            r.primary["owner"]["rid"] = uid(222)
        if change == "endpoint":
            r.primary["id"] = uid(333)
        if change == "fault":
            raise TimeoutError()
        if change == "stream":
            r.primary["mode"] = "streaming"

    r.on_scan = intervene
    res = await r.owner.put(COMMAND, json={"token": token, "color": "#BA81AC"})
    assert count == 2 and res.status_code in (403, 409, 503)
    assert not r.engine.bedroom_gradient_manual(r.registry.selected(token))
    assert not r.calls and not r.bulbs


async def test_lock_after_submission_does_not_grant_hold_or_replay(room):
    r = room
    token = await r.enroll()

    async def revoke():
        owner_session._sessions["owner"] = 0

    r.on_write = revoke
    res = await r.owner.put(COMMAND, json={"token": token, "brightness": 9})
    assert res.status_code == 403 and len(r.calls) == 1
    assert not r.engine.bedroom_gradient_manual(r.registry.selected(token))


async def test_no_direct_or_stale_write_outside_delegated_boundary(room):
    r = room
    token = await r.enroll()
    link = r.registry.selected(token)
    assert not await r.registry.set_light(link, {"on": True})
    async with r.boundary.serialized():
        assert not await r.registry.set_light(link, {"on": True})
        assert not await r.boundary.run_write(lambda: r.registry.set_light(link, {"on": True}))
        assert not await r.boundary.run_write(
            lambda: r.registry.set_light(link, {"on": True}), validator=lambda: True,
        )
    assert not r.calls


async def test_adopted_power_identity_and_native_command_order(room):
    r = room
    assert {l["light_id"] for l in await r.v1.get_power_lights()} == set(ALL_LIGHT_IDS)
    _, existing = await r.v1.observe_power()
    token = await r.enroll()
    assert not r.v1.power_observation_current(existing)
    readings, observed = await r.v1.observe_power()
    assert {l["light_id"] for l in readings} == set(ALL_LIGHT_IDS) | {NUMBER}
    assert r.v1.known_light_ids == set(ALL_LIGHT_IDS)
    assert r.v1.power_observation_current(observed)

    async def inflight():
        _, overlapping = await r.v1.observe_power()
        assert overlapping.generation is None
        assert not r.v1.power_observation_current(observed)

    r.on_write = inflight
    assert (await r.owner.put(COMMAND, json={"token": token, "on": False})).status_code == 200
    assert not r.v1.power_observation_current(observed)
    _, after = await r.v1.observe_power()
    assert r.v1.power_observation_current(after)
    r.inventory[NUMBER]["uniqueid"] += "-other"
    assert await r.v1.get_power_lights() == []
    assert (await r.owner.put(ASSIGN, json={"token": token, "enabled": False})).status_code == 200
    assert not r.v1.power_observation_current(after)
    assert {l["light_id"] for l in await r.v1.get_power_lights()} == set(ALL_LIGHT_IDS)


async def test_filter_legacy_inventory_effects_and_native_scenes(room):
    r = room
    await r.enroll()
    assert set(r.v2.mapped_light_ids) == set(ALL_LIGHT_IDS)
    assert r.v2.v2_to_v1_id(uid(28)) is None
    assert await r.v1.get_light(NUMBER) is None
    assert not await r.v1.set_light(NUMBER, {"on": True})
    assert not await r.v2.set_effect(NUMBER, "candle")
    assert await r.v1.set_all_lights({"bri": 51})
    assert {str(n) for n, _ in r.bulbs} == set(ALL_LIGHT_IDS)
    assert await r.v2.observe_no_effects(set(ALL_LIGHT_IDS))
    assert r.calls == []
    allowed = {"type": "scene", "id": uid(900), "metadata": {"name": "Dawn"},
               "actions": [{"target": {"rid": uid(1), "rtype": "light"}}]}
    r.scenes = [deepcopy(allowed)]
    assert (await r.v2.get_scenes())[0]["id"] == uid(900)
    r.scenes[0]["actions"].append({"target": {"rid": uid(28), "rtype": "light"}})
    assert not await r.v2.activate_scene(uid(900)) and not r.calls
    assert await r.v2.get_scenes(force_refresh=True) == []
    r.scenes = [allowed]
    assert await r.v2.activate_scene(uid(900))
    assert r.calls == [("/scene/" + uid(900), {"recall": {"action": "active"}})]


@pytest.mark.parametrize("state,adopted", [
    ({"on": False}, True), ({"on": False, "transitiontime": 2}, True),
    ({"on": True}, False), ({"bri": 30}, False), ({"on": False, "bri": 40}, False),
])
async def test_group_actions_are_scoped_to_authorized_lamps(room, state, adopted):
    r = room
    await r.enroll()
    result = await r.owner.post("/api/lights/all", json=state)
    assert result.status_code == 200, result.text
    status = result.json()
    assert status["status"] == "ok", status
    assert set(status["updated"]) == set(ALL_LIGHT_IDS) | ({NUMBER} if adopted else set())
    assert {str(n) for n, _ in r.bulbs} == set(ALL_LIGHT_IDS)
    assert len(r.calls) == int(adopted)
    if adopted:
        assert r.calls[0][0] == "/light/" + uid(28)
        assert r.calls[0][1]["on"] == {"on": False}


async def test_group_missing_reply_is_partial_once(room):
    r = room
    await r.enroll()
    r.result = TimeoutError()
    result = await r.owner.post("/api/lights/all", json={"on": False})
    assert result.status_code == 200
    status = result.json()
    assert status["status"] == "partial_failure" and status["uncertain"] == [NUMBER]
    assert len(r.calls) == 1 and len(r.bulbs) == 6


async def test_user_adjustment_at_cold_start_without_prior_activity(room):
    r = room
    r.engine._effect_manager._tracker_known = False
    r.engine._effect_manager._startup_observation_pending = True
    token = await r.enroll()
    assert not r.engine._effect_manager.authority_known and not r.calls and not r.bulbs
    result = await r.owner.put(COMMAND, json={"token": token, "points": ["#de4411", "#ff7777"]})
    assert result.status_code == 200, result.text
    assert r.engine._effect_manager.authority_known
    assert len(r.calls) == 1 and not r.bulbs


async def test_unlink_during_outage_is_local_and_cannot_be_promoted_to_control(room):
    r = room
    assert "unlink_token" not in await r.report()
    active = await r.enroll()
    r.v2._connected = False
    await r.boot()
    offline = await r.report()
    assert offline["status"] == "unavailable" and not offline["secure"]
    assert offline["fixtures"] == [] and offline["missing"] is False
    proof = offline["unlink_token"]
    assert len(proof) == 64 and active != proof and r.registry.selected(proof) is None
    r.v2._connected = True
    new = await r.candidate()
    assert new["token"] != proof and "unlink_token" not in await r.report()
    for state in ({"on": True}, {"brightness": 50}, {"resume": True}):
        res = await r.owner.put(COMMAND, json={"token": proof, **state})
        assert res.status_code == 409
    assert (await r.owner.put(ASSIGN, json={"token": proof, "enabled": True})).status_code == 409
    r.v2._connected = False
    remove = {"token": proof, "enabled": False}
    assert (await r.owner.put(ASSIGN, json=remove, headers={"Cookie": ""})).status_code == 403
    assert r.engine.bedroom_gradient_binding
    assert (await r.owner.put(ASSIGN, json=remove)).status_code == 200
    assert not r.engine.bedroom_gradient_binding
    assert "unlink_token" not in await r.report()
    r.v2._connected = True
    await r.boot()
    assert not (await r.candidate())["role"] and not r.engine.bedroom_gradient_binding
    replacement = await r.enroll()
    assert (await r.owner.put(ASSIGN, json=remove)).status_code == 409
    assert r.registry.selected(replacement)
    assert not r.calls and not r.bulbs


@pytest.mark.parametrize("operation", ["scene", "effect", "release"])
@pytest.mark.parametrize("change", ["same", "renumbered", "moved", "missing", "cancelled"])
async def test_legacy_v2_commands_recheck_the_exact_targets(room, change, operation):
    r = room
    await r.enroll()
    scene = uid(501)
    r.scenes = [{"type": "scene", "id": scene, "metadata": {"name": "Dusk"}, "actions": [
        {"target": {"rtype": "light", "rid": uid(1)}},
        {"target": {"rtype": "light", "rid": uid(2)}},
    ]}]
    assert len(await r.v2.get_scenes()) == 1
    valid = True

    async def newer_decision():
        nonlocal valid
        valid = False

    if change == "renumbered":
        r.inventory["29"] = r.inventory.pop("2")
        r.rows[1]["id_v1"] = "/lights/29"
    elif change == "moved":
        r.rows[1]["id"], r.rows[-1]["id"] = r.rows[-1]["id"], r.rows[1]["id"]
    elif change == "missing":
        r.rows.pop(1)
    elif change == "cancelled":
        r.on_scan = newer_decision

    def send():
        if operation == "scene":
            return r.v2.activate_scene(scene)
        if operation == "release":
            return r.v2.stop_effect("2")
        return r.v2.set_effect("2", "candle")

    async with r.boundary.serialized():
        sent = await r.boundary.run_write(send, validator=lambda: valid)
    assert sent is (change == "same")
    assert len(r.calls) == int(change == "same")
    if r.calls:
        assert r.calls[0][0] == ("/scene/" + scene if operation == "scene" else "/light/" + uid(2))


@pytest.mark.parametrize("interrupt", ["none", "power", "level", "relink", "revoked"])
async def test_delayed_all_off_never_overwrites_a_later_owner_decision(room, interrupt):
    r = room
    token = await r.enroll()
    inventory = r.v1.get_all_lights
    paused, resume = asyncio.Event(), asyncio.Event()

    async def delayed_inventory(*args, **kwargs):
        paused.set()
        await resume.wait()
        return await inventory(*args, **kwargs)

    r.v1.get_all_lights = delayed_inventory
    group = asyncio.create_task(r.owner.post("/api/lights/all", json={"on": False}))
    await asyncio.wait_for(paused.wait(), 2)
    r.v1.get_all_lights = inventory
    try:
        if interrupt in ("power", "level"):
            action = {"brightness": 52}
            if interrupt == "power":
                action["on"] = True
            assert (await r.owner.put(COMMAND, json={"token": token, **action})).status_code == 200
        elif interrupt == "relink":
            response = await r.owner.put(ASSIGN, json={"token": token, "enabled": False})
            assert response.status_code == 200
            await r.enroll()
        elif interrupt == "revoked":
            owner_session._sessions["owner"] = 0
    finally:
        resume.set()
        response = await asyncio.wait_for(group, 5)

    result = response.json()
    assert response.status_code == 200
    if interrupt == "revoked":
        assert not r.bulbs and not result["updated"]
        assert set(result["blocked"]) == set(ALL_LIGHT_IDS) | {NUMBER}
    else:
        assert len(r.bulbs) == 6
        assert set(result["updated"]) & set(ALL_LIGHT_IDS) == set(ALL_LIGHT_IDS)
    if interrupt == "none":
        assert result["status"] == "ok" and NUMBER in result["updated"]
        assert r.calls == [("/light/" + uid(28), {"on": {"on": False}})]
    else:
        assert result["status"] == "partial_failure" and NUMBER in result["blocked"]
        assert not any(command.get("on") == {"on": False} for _, command in r.calls)
        assert len(r.calls) == int(interrupt in ("level", "power"))


@pytest.mark.parametrize("change", ["same", "moved", "missing", "cancelled"])
@pytest.mark.parametrize("release", [True, False])
async def test_group_effects_share_one_live_inventory_without_adding_lamps(room, change, release):
    r = room
    await r.enroll()
    reads = 0
    current = True

    async def checkpoint():
        nonlocal reads, current
        reads += 1
        if change == "cancelled":
            current = False

    r.on_scan = checkpoint
    if change == "moved":
        r.rows[1]["id_v1"] = "/lights/26"
    if change == "missing":
        r.rows.pop(0)
    operation = r.v2.stop_effect_all if release else lambda: r.v2.set_effect_all("candle")
    async with r.boundary.serialized():
        sent = await r.boundary.run_write(operation, validator=lambda: current)
    assert reads == 1
    assert sent is (change == "same")
    expected = {"/light/" + uid(i) for i in range(1, 7)} if sent else set()
    assert {path for path, _ in r.calls} == expected
    assert len(r.calls) == len(expected)


async def test_stream_cannot_attribute_an_unassigned_lamp_to_the_old_desk_mapping(room):
    ws = AsyncMock()
    room.v1._last_states["2"] = {"light_id": "2", "on": False}
    update = {"type": "light", "id": uid(2), "id_v1": "/lights/29", "on": {"on": True}}
    await room.v2._dispatch_stream_events([{"data": [update]}], ws, room.v1)
    assert not room.v1._last_states["2"]["on"] and not ws.broadcast.called
    update["id_v1"] = "/lights/2"
    await room.v2._dispatch_stream_events([{"data": [update]}], ws, room.v1)
    assert room.v1._last_states["2"]["on"]
    ws.broadcast.assert_awaited_once()


@pytest.mark.parametrize("when", ["normal", "scheduled", "inventory", "ack"])
async def test_travel_during_regular_room_apply_keeps_shutdown_dark(room, monkeypatch, when):
    """The detached host helper is armed before Away finishes saving."""
    r = room
    await r.enroll()
    monkeypatch.setattr(host, "_schedule_travel", lambda: "synthetic-test")
    r.app.state.away_manager = SimpleNamespace(handle_event=AsyncMock(return_value={"changed": False}))

    async def arm():
        out = await host.enter_travel(SimpleNamespace(app=r.app))
        assert out["status"] == "arming" and r.app.state.travel_armed

    if when == "scheduled":
        await arm()
    elif when == "inventory":
        r.on_scan = arm
    elif when == "ack":
        r.on_write = arm
    await r.engine._apply_mode("working", force_resend=True)
    assert len(r.calls) == int(when in {"normal", "ack"})
    if r.calls:
        assert r.calls[0][1]["on"] == {"on": True}
    assert bool(r.engine._bedroom_gradient.fixture.last_command) is (when == "normal")
    # Even after Travel arms, the established departure owner can darken it.
    r.on_scan = r.on_write = None
    r.engine.arm_away_suppression("synthetic-test")
    lamp, send = r.engine.capture_bedroom_gradient_departure()
    assert lamp == NUMBER
    assert await send(3, still_away=lambda: True)
    assert r.calls[-1][1]["on"] == {"on": False}


@pytest.mark.parametrize("start_missing", [False, True])
@pytest.mark.parametrize("reappears", [False, True])
@pytest.mark.parametrize("action", ["group", "release", "transition", "individual"])
async def test_fixed_effect_group_needs_all_six_at_start_and_dispatch(
    room, start_missing, reappears, action,
):
    r = room
    absent = r.rows.pop(5)
    if not start_missing:
        r.rows.append(absent)
    await r.v2._build_id_map()
    if start_missing and reappears:
        r.rows.append(absent)
    elif not start_missing and not reappears:
        r.rows.pop()
    expected = action == "individual" or (not start_missing and reappears)
    if action == "transition":
        manager = r.engine._effect_manager
        ok = await manager.reconcile("candle", establish_safety=AsyncMock(return_value=True))
        assert manager.authority_known is expected
    elif action == "group":
        ok = await r.v2.set_effect_all("candle")
    elif action == "release":
        ok = await r.v2.stop_effect_all()
    else:
        ok = await r.v2.set_effect("2", "candle")
    assert ok is expected
    assert len(r.calls) == ({"transition": 12, "individual": 1}.get(action, 6) if expected else 0)
    assert all(path in {"/light/" + uid(n) for n in range(1, 7)} for path, _ in r.calls)


@pytest.mark.parametrize("absent", [None, *ALL_LIGHT_IDS, NUMBER, "15"])
async def test_first_linked_power_read_needs_complete_room_even_before_polling(room, absent):
    r = room
    await r.enroll()
    await r.boot()
    assert not r.v1.known_light_ids
    for data in r.inventory.values():
        data["state"]["on"] = False
    if absent:
        r.inventory.pop(absent)
    # A missing role is unknown. An unassigned discovery is irrelevant.
    assert await r.engine._check_external_off() is (absent in {None, "15"})
    assert not r.calls and not r.bulbs


@pytest.mark.parametrize("interruption", ["navigation", "later_press"])
async def test_owner_off_during_navigation_receipt(room, interruption):
    r = room
    await r.enroll()
    inventory = r.v1.get_all_lights
    engine = r.engine

    async def delayed_inventory():
        r.v1.get_all_lights = inventory
        lights = await inventory()
        targets = {lid: {"on": True, "bri": 90} for lid in ("1", "3", "4")}
        assert await engine.apply_transit_override(targets) == set(targets)
        if interruption == "later_press":
            newer = await r.owner.put("/api/lights/3?intent=individual_fixture", json={"on": True})
            assert newer.status_code == 200
        return lights

    r.v1.get_all_lights = delayed_inventory
    result = (await r.owner.post("/api/lights/all", json={"on": False})).json()
    expected = {"3"} if interruption == "later_press" else set()
    assert set(result["blocked"]) == expected
    assert set(result["updated"]) == (set(ALL_LIGHT_IDS) | {NUMBER}) - expected
    assert not engine._transit_light_overrides
    assert {lid for lid in ALL_LIGHT_IDS if r.inventory[lid]["state"]["on"]} == expected


@pytest.mark.parametrize("first", [True, False])
async def test_latest_group_press_wins_before_inventory(room, first):
    inventory = room.v1.get_all_lights

    async def delay():
        room.v1.get_all_lights = inventory
        newer = await room.owner.post("/api/lights/all", json={"on": not first})
        assert newer.json()["status"] == "ok"
        return await inventory()

    room.v1.get_all_lights = delay
    result = await room.owner.post("/api/lights/all", json={"on": first})
    assert set(result.json()["blocked"]) == set(ALL_LIGHT_IDS)
    assert len(room.bulbs) == len(ALL_LIGHT_IDS)
    assert all(state["on"] is not first for _, state in room.bulbs)
