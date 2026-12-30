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


class Text(SimpleNamespace):
    pass


def add_polygons(stream):
    _, _, info, entities, _, _ = stream
    info.project_version = "1.6.0"
    sys.modules["aioesphomeapi"].TextInfo = Text
    for i in range(1, 5):
        entities.append(Text(key=100 + i, object_id=f"polygon_zone_{i}"))
    entities.extend([
        Flag(key=105, object_id="zone_3_occupancy"),
        Flag(key=106, object_id="zone_4_occupancy"),
        Flag(key=107, object_id="assumed_present"),
        Text(key=108, object_id="polygon_entry_1"),
        Text(key=109, object_id="polygon_exclusion_1"),
    ])


async def test_polygon_configuration_is_private_and_independent_of_occupancy(stream):
    add_polygons(stream)
    reader, _, _, _, now, send = stream
    await start(reader)
    polygon = "-750:100;750:100;750:300;-750:300;"
    for key, value in enumerate([polygon, "", "0:0;100:200;0:200", "untrusted"], 101):
        send(key, value)
    send(108, polygon)
    send(109, polygon)
    assert await reader.snapshot() == {"status": "waiting"}
    for key, value in enumerate([0, 600, 0, 700] * 2, 10):
        send(key, value)
    for key in (6, 7, 105, 106):
        send(key, key != 105)
    send(1, True)
    send(107, False)
    data = await reader.snapshot()
    assert data == {
        "status": "ok", "firmware": "1.6.0", "occupied": True, "assumed": False,
        "lux": None, "targets": [], "zone_configured": [True, False, True, None],
        "zones": [True, None, False, None],
    }
    assert polygon not in repr(reader._values)
    send(101, polygon, missing=True)
    data = await reader.snapshot()
    assert data["zone_configured"][0] is data["zones"][0] is None
    now[0] += 10
    send(101, polygon)
    assert await reader.snapshot() == {"status": "offline"}


@pytest.mark.parametrize("bad", [
    True, 1.5, "bad", "0:0;1:1", "0:0;1:1;2:2", "0:0;1:0;2:3;garbage",
    "0:0;1:0;2:3;" + "0:1;" * 18, "0:0;1:0;2:" + "3" * 1000,
])
async def test_invalid_polygon_never_enables_a_zone(stream, bad):
    add_polygons(stream)
    reader, _, _, _, _, send = stream
    await start(reader)
    send(101, bad)
    send(6, True)
    report = await reader.snapshot()
    assert report["zone_configured"][0] is report["zones"][0] is None
    await reader.close()


async def test_assumed_presence_keeps_reported_zone_but_drops_target_until_fresh_pair(stream):
    add_polygons(stream)
    reader, _, _, _, _, send = stream
    await start(reader)
    send(101, "-500:0;500:0;0:800")
    send(6, True)
    send(1, True)
    send(107, False)
    send(3, True)
    send(4, 60)
    send(5, 270)
    assert (await reader.snapshot())["targets"]
    send(107, True)
    send(4, 61)
    send(5, 275)
    data = await reader.snapshot()
    assert data["assumed"] is data["occupied"] is data["zones"][0] is True
    assert data["targets"] == []
    send(107, False)
    send(4, 70)
    assert (await reader.snapshot())["targets"] == []
    send(5, 290)
    assert (await reader.snapshot())["targets"] == [{"slot": 1, "x_mm": 70, "y_mm": 290}]
    send(107, True, missing=True)
    assert (await reader.snapshot())["targets"] == []
    await reader.close()


async def test_advertised_hold_must_be_known_clear_before_accepting_axes(stream):
    add_polygons(stream)
    reader, _, _, _, _, send = stream
    await start(reader)
    send(1, True)
    send(3, True)
    send(4, 115)
    send(5, 470)
    assert not (await reader.snapshot())["targets"]
    send(107, True)
    send(107, False)
    assert not (await reader.snapshot())["targets"]
    send(4, 120)
    send(5, 475)
    assert (await reader.snapshot())["targets"] == [{"slot": 1, "x_mm": 120, "y_mm": 475}]
    await reader.close()
