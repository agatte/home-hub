"""Display-only sensor tests with no network, device or owner data."""

import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from backend.services import presence_lite as lite

pytestmark = pytest.mark.asyncio


class Flag(SimpleNamespace):
    pass


class Sensor(SimpleNamespace):
    pass


class Setting(SimpleNamespace):
    pass


@pytest.fixture
def stream(monkeypatch):
    entities = [
        Flag(key=1, object_id="occupancy"),
        Sensor(key=2, object_id="illuminance", unit_of_measurement="lx"),
        Flag(key=3, object_id="target_1_active"),
        Sensor(key=4, object_id="target_1_x", unit_of_measurement="mm"),
        Sensor(key=5, object_id="target_1_y", unit_of_measurement="mm"),
        Flag(key=6, object_id="zone_1_occupancy"),
        Flag(key=7, object_id="zone_2_occupancy"),
        Flag(key=8, object_id="private_name"),
        Flag(key=9, object_id="occupancy", device_id=2),
    ]
    for zone in (1, 2):
        for axis in "xy":
            for edge in ("begin", "end"):
                entities.append(Setting(key=len(entities)+1, object_id=f"zone_{zone}_{edge}_{axis}"))
    info = SimpleNamespace(project_name=lite._PROJECT, project_version="1.3.0")
    client = SimpleNamespace(
        connect=AsyncMock(),
        device_info_and_list_entities=AsyncMock(return_value=(info, entities, [])),
        subscribe_states=Mock(), disconnect=AsyncMock(),
    )
    api = SimpleNamespace(APIClient=Mock(return_value=client), SensorInfo=Sensor,
                          NumberInfo=Setting, BinarySensorInfo=Flag)
    monkeypatch.setitem(sys.modules, "aioesphomeapi", api)
    now = [100]
    monkeypatch.setattr(lite, "monotonic", lambda: now[0])
    reader = lite.LiteReader("10.0.0.5")

    def send(key, value, missing=False, device_id=0):
        cb = client.subscribe_states.call_args.args[0]
        cb(SimpleNamespace(key=key, state=value, missing_state=missing, device_id=device_id))

    return reader, client, info, entities, now, send


async def start(reader):
    assert await reader.snapshot() == {"status": "waiting"}
    await reader._task


async def test_legacy_firmware_no_phantom_empty_zones_or_old_axis(stream):
    reader, client, _, _, now, send = stream
    await start(reader)
    for key, value in enumerate([True, 12.5, True, -400, 200, True, False, "ignored"], 1):
        send(key, value)
    for key, value in enumerate([0, 600, 0, 700, 0, 0, 0, 0], 10):
        send(key, value)
    send(1, False, device_id=7)
    assert await reader.snapshot() == {
        "status": "ok", "firmware": "1.3.0", "occupied": True, "assumed": None,
        "lux": 12.5, "targets": [{"slot": 1, "x_mm": -400, "y_mm": 200}],
        "zone_configured": [True, False, None, None], "zones": [True, None, None, None],
    }
    now[0] += 3
    send(4, 250)
    assert (await reader.snapshot())["targets"] == []
    send(5, 200)
    assert len((await reader.snapshot())["targets"]) == 1
    send(3, False)
    send(3, True)
    assert not (await reader.snapshot())["targets"]
    now[0] += 10
    assert await reader.snapshot() == {"status": "offline"}
    send(1, True)
    assert not reader._values
    client.disconnect.assert_awaited_once_with(force=True)


@pytest.mark.parametrize("failure", ["project", "duplicate", "exception", "cancel", "disconnect", "silent"])
async def test_failed_connections_do_not_publish_or_retry(stream, failure):
    reader, client, info, entities, now, send = stream
    if failure == "project":
        info.project_name = "other"
    if failure == "duplicate":
        entities.append(Flag(key=91, object_id="occupancy"))
    if failure == "exception":
        client.connect.side_effect = RuntimeError("private host")
    if failure == "cancel":
        client.connect.side_effect = asyncio.Event().wait
        await reader.snapshot()
        await asyncio.sleep(0)
        await reader.close()
    else:
        await start(reader)
    if failure == "disconnect":
        send(1, True)
        await client.connect.call_args.kwargs["on_stop"](False)
    if failure == "silent":
        now[0] += 20
    for _ in range(2):
        assert await reader.snapshot() == {"status": "offline"}
    await reader.close()
    client.connect.assert_awaited_once()
    client.disconnect.assert_awaited_once_with(force=True)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1, "1", True])
async def test_bad_lux_missing_flags_and_unverified_positions(stream, bad):
    reader, _, info, entities, _, send = stream
    info.project_version = "untrusted text"
    entities[3].unit_of_measurement = "cm"
    await start(reader)
    send(1, True, missing=True)
    send(2, bad)
    send(3, True)
    send(4, 123)
    send(5, 456)
    data = await reader.snapshot()
    assert data["occupied"] is data["lux"] is data["firmware"] is None
    assert data["targets"] == []
    await reader.close()
