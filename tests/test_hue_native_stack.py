"""Owner route to actual TLS pools against a synthetic loopback Hue bridge."""

import json
import logging

import pytest

from backend.services.hue_service import HueService
from backend.services.hue_v2_service import HueV2Service
from backend.services.light_state_calculator import ALL_LIGHT_IDS
from tests import test_hue_fixtures as owner
from tests import test_hue_https as https

certs = https.certs
lab = https.lab
room = owner.room


def _inventory(lights):
    lights["7"].update(
        name="Bedroom Gradient", uniqueid="01:02:03:04:05:06:07:08-0b",
        state={"reachable": True, "on": True, "bri": 36},
    )


def _native(envelope):
    for n, row in enumerate(envelope["data"], start=1):
        row.update(owner.light(n, gradient=n == 7), id=https._rid(n))
    # An unrelated, native-only resource is outside legacy effect ownership.
    envelope["data"].append({"id": https._rid(99), "type": "light"})


@pytest.mark.asyncio
@pytest.mark.parametrize("partial_ack", [False, True])
async def test_owner_to_verified_bridge_and_cold_effect_handoff(lab, room, caplog, partial_ack):
    caplog.set_level(logging.DEBUG)
    lab.mutate_v1, lab.mutate_v2 = _inventory, _native
    v1 = room.v1 = HueService(https.IP, https.KEY)
    v1.limit_inventory(ALL_LIGHT_IDS)
    await v1.connect()
    v2 = room.v2 = HueV2Service(https.IP, https.KEY, bridge_id=v1.bridge_id)
    v2.limit_inventory(ALL_LIGHT_IDS)
    try:
        await v2.connect()
        assert v1.secure and v2.secure and v1.bridge_id == v2.bridge_id == https.ID
        await room.boot()
        effects = room.engine._effect_manager
        effects._tracker_known = False
        effects._startup_observation_pending = True
        assert set(v2.mapped_light_ids) == set(ALL_LIGHT_IDS)
        assert {r["light_id"] for r in await v1.get_all_lights()} == set(ALL_LIGHT_IDS)
        before = await room.report()
        discovered, = before["fixtures"]
        assert discovered["role"] is None and discovered["eligible"]
        assert discovered["name"] == "Bedroom Gradient" and discovered["max_points"] == 5
        result = await room.owner.put(owner.ASSIGN, json={"token": discovered["token"], "enabled": True})
        assert result.status_code == 200
        linked, = (await room.report())["fixtures"]
        assert linked["role"] == owner.ROLE and linked["token"] != discovered["token"]
        assert not effects.authority_known
        assert all(r[0] == "GET" for r in lab.requests)
        destination = https.V2 + "/light/" + https._rid(7)
        if partial_ack:
            lab.partial_path = destination
        result = await room.owner.put(owner.COMMAND, json={
            "token": linked["token"], "points": ["#FF9E32", "#C44168", "#5744D9"],
        })
        assert result.status_code == (409 if partial_ack else 200), result.text
        assert effects.authority_known
        write, = [req for req in lab.requests if req[0] == "PUT"]
        assert write[1:3] == (destination, https.KEY)
        assert list(write[3]) == ["gradient"]
        stops = write[3]["gradient"]["points"]
        assert len(stops) == 3 and all(set(p["color"]) == {"xy"} for p in stops)
        actual, = (await room.report())["fixtures"]
        assert actual["manual"] is not partial_ack
        assert actual["points"] == discovered["points"]  # Only the observed readback.
        assert all(name == https.ID for name in lab.names[1:])
    finally:
        await v2.close()
        await v1.close()
    for value in (https.KEY, https.IP, https.ID, https._rid(7), owner.uid(1007)):
        assert value not in caplog.text and value not in json.dumps(actual)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", [https.LIGHTS, https.V2 + "/light", https.LIGHTS + "/1/state"])
async def test_partial_http_responses_never_confirm_success(lab, path):
    v1 = HueService(https.IP, https.KEY)
    v2 = HueV2Service(https.IP, https.KEY)
    try:
        await v1.connect()
        await v2.connect()
        lab.partial_path = path
        if path == https.LIGHTS:
            assert not await v1.get_all_lights()
        elif path == https.V2 + "/light":
            with pytest.raises(ValueError):
                await v2.light_resources()
        else:
            assert not await v1.set_light("1", {"on": False})
            assert len([r for r in lab.requests if r[0] == "PUT"]) == 1
    finally:
        await v2.close()
        await v1.close()


@pytest.mark.asyncio
async def test_link_hold_and_all_off_survive_restart_without_replaying_a_command(lab, room, monkeypatch):
    """Join the real settings store, dispatcher, owner routes and both HTTPS pools."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from backend.api.routes import routines
    from backend.models import AppSetting
    from backend.services.automation_engine import AutomationEngine
    from backend.services.hue_fixtures import HueFixtures

    db = create_async_engine("sqlite+aiosqlite:///:memory:")
    monkeypatch.setattr(routines, "async_session", async_sessionmaker(db, expire_on_commit=False))

    def populate(rows):
        for item in rows.values():
            item["state"].update(reachable=True, bri=36)
        _inventory(rows)

    lab.mutate_v1, lab.mutate_v2 = populate, _native
    v1, v2 = HueService(https.IP, https.KEY), HueV2Service(https.IP, https.KEY)
    v1.limit_inventory(ALL_LIGHT_IDS)
    v2.limit_inventory(ALL_LIGHT_IDS)
    state = room.app.state
    state.hue = v1

    async def startup():
        await state.automation.close()
        await v1.connect()
        await v2.connect()
        assert v1.secure and v2.secure and v1.bridge_id == v2.bridge_id == https.ID
        engine = state.automation = AutomationEngine(v1, v2, None)
        engine._current_mode = "working"
        boundary = engine.lighting_transition_boundary
        v1.set_transition_boundary(boundary)
        state.hue_fixtures = HueFixtures(
            v1, v2, engine, boundary, load_setting=routines.load_setting, save_setting=routines.save_setting,
            travel_armed=lambda: getattr(state, "travel_armed", False),
        )
        await state.hue_fixtures.restore()
        await engine.load_override_state()
        report = await room.report()
        item, = report["fixtures"]
        return item

    def writes():
        return [(path, data) for method, path, _, data, _ in lab.requests if method == "PUT"]

    try:
        async with db.begin() as connection:
            await connection.run_sync(AppSetting.__table__.create)
        new = await startup()
        assert new["eligible"] and not new["role"] and not writes()
        selected = await room.owner.put(owner.ASSIGN, json={"token": new["token"], "enabled": True})
        assert selected.status_code == 200 and not writes()
        linked, = (await room.report())["fixtures"]
        token = linked["token"]
        reply = await room.owner.put(owner.COMMAND, json={"token": token, "points": ["#A84448", "#5744D9"]})
        assert reply.status_code == 200 and len(writes()) == 1
        restored = await startup()
        assert restored["role"] == owner.ROLE and restored["manual"] and restored["token"] != token
        stale = await room.owner.put(owner.COMMAND, json={"token": token, "on": True})
        assert stale.status_code == 409 and len(writes()) == 1
        released = await room.owner.put(owner.COMMAND, json={"token": restored["token"], "resume": True})
        assert released.status_code == 200 and len(writes()) == 1
        result = await room.owner.post("/api/lights/all", json={"on": False})
        assert result.status_code == 200 and result.json()["status"] == "ok", result.text
        assert set(result.json()["updated"]) == {*ALL_LIGHT_IDS, "7"}
        off = writes()[1:]
        assert len(off) == 7
        assert {path for path, data in off if data["on"] is False} == {
            https.LIGHTS + f"/{lid}/state" for lid in ALL_LIGHT_IDS
        }
        assert off[-1] == (https.V2 + "/light/" + https._rid(7), {"on": {"on": False}})
        final = await startup()
        # The bridge fake deliberately keeps reporting On after accepting Off.
        assert final["on"] is True and final["manual"] and len(writes()) == 8
        assert set(state.automation._manual_light_overrides) == set(ALL_LIGHT_IDS)
    finally:
        await state.automation.close()
        await v2.close()
        await v1.close()
        await db.dispose()
