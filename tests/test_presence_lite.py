"""Sensor viewer and editor tests with no network, device or owner data."""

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


def empty_track(slot, state="unknown"):
    return {"slot": slot, "state": state, "x_mm": None, "y_mm": None,
            "age_ms": None, "updated_axis": "none"}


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
        "tracks": [
            {"slot": 1, "state": "active", "x_mm": -400, "y_mm": 200,
             "age_ms": 0, "updated_axis": "both"},
            empty_track(2), empty_track(3),
        ],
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


async def test_quiet_v16_link_labels_last_light_without_renewing_radar_or_editor(stream):
    reader, client, info, _, now, send = stream
    info.project_version = "1.6.0"
    info.mac_address = "12:34:56:78:90:ab"
    client.api_version = (1, 10)
    await start(reader)
    for key, value in enumerate([True, 21.3, True, -400, 200], 1):
        send(key, value)
    assert (await reader.snapshot())["lux"] == 21.3
    assert reader._viewing()
    now[0] += 90
    quiet = await reader.snapshot()
    assert quiet["status"] == "ok" and quiet["targets"] == []
    assert quiet["lux"] is None and quiet["last_lux"] == 21.3 and quiet["lux_age_s"] == 90
    assert not reader._viewing()
    assert await reader.layout() is None
    now[0] += 510
    expired = await reader.snapshot()
    assert expired["lux"] is None and "last_lux" not in expired and "lux_age_s" not in expired
    send(2, 0.0)
    assert (await reader.snapshot())["lux"] == 0.0
    client.api_version = None
    now[0] += 10
    assert await reader.snapshot() == {"status": "offline"}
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
        "tracks": [empty_track(i) for i in (1, 2, 3)],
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


async def test_track_axes_expire_independently_and_keep_old_positions_out_of_editor(stream):
    add_polygons(stream)
    reader, _, _, _, now, send = stream
    await start(reader)
    send(107, False)
    send(3, True)
    send(4, -155)
    send(5, 354)
    track = {"slot": 1, "state": "active", "x_mm": -155, "y_mm": 354}
    for i in range(1, 17):
        now[0] += 0.5
        data = await reader.snapshot()
        assert data["tracks"][0] == {
            **track, "age_ms": i * 500, "updated_axis": "both" if i < 6 else "none",
        }
        assert bool(data["targets"]) == (i < 6)
    send(4, -151)
    now[0] += 0.25
    data = await reader.snapshot()
    assert data["tracks"][0] == {**track, "x_mm": -151, "age_ms": 250, "updated_axis": "x"}
    assert not data["targets"]
    now[0] += 3
    send(5, 360)
    data = await reader.snapshot()
    assert data["tracks"][0] == {
        **track, "x_mm": -151, "y_mm": 360, "age_ms": 0, "updated_axis": "y",
    }
    assert not data["targets"]
    for _ in range(8):
        now[0] += 8
        send(2, 13)
        data = await reader.snapshot()
    assert data["tracks"][0]["age_ms"] == 60000
    assert data["tracks"][0]["updated_axis"] == "none"
    assert not data["targets"]
    now[0] += 10
    assert await reader.snapshot() == {"status": "offline"}


@pytest.mark.parametrize("key,value,missing,state", [
    (3, False, False, "inactive"), (3, True, True, "unknown"),
    (4, 7000, False, "active"), (5, -10, False, "active"),
    (5, 100, True, "active"), (4, float("nan"), False, "active"),
    (107, True, False, "active"), (107, False, True, "active"),
])
async def test_invalidated_track_never_displays_coordinates(stream, key, value, missing, state):
    add_polygons(stream)
    reader, _, _, _, _, send = stream
    await start(reader)
    send(107, False)
    send(3, True)
    send(4, 220)
    send(5, 130)
    assert (await reader.snapshot())["targets"]
    send(key, value, missing=missing)
    data = await reader.snapshot()
    assert data["tracks"][0] == empty_track(1, state)
    assert not data["targets"]
    if key in (3, 107):
        send(107, False)
        send(3, True)
        send(4, 221)
        assert (await reader.snapshot())["tracks"][0] == empty_track(1, "active")
    await reader.close()


async def test_track_waits_for_reports_after_initial_assumption_flag(stream):
    add_polygons(stream)
    reader, _, _, _, _, send = stream
    await start(reader)
    send(3, True)
    send(4, 220)
    send(5, 130)
    assert (await reader.snapshot())["tracks"][0] == empty_track(1, "active")
    send(107, False)
    send(4, 220)
    assert (await reader.snapshot())["tracks"][0] == empty_track(1, "active")
    send(5, 130)
    assert (await reader.snapshot())["tracks"][0]["updated_axis"] == "both"
    await reader.close()


class TextState(SimpleNamespace):
    pass


_SHAPE = [[-6000, 0], [6000, 0], [100, 6000]]
_WIRE = "-6000:0;6000:0;100:6000"
_KEYS = {101: "zone_1", 102: "zone_2", 103: "zone_3", 104: "zone_4", 108: "entry_1", 110: "entry_2"}


@pytest.fixture
async def editor(stream, monkeypatch):
    add_polygons(stream)
    reader, client, info, entities, _, _ = stream
    entities.append(Text(key=110, object_id="polygon_entry_2"))
    info.mac_address = "02:00:00:00:00:01"
    for entity in entities:
        if isinstance(entity, Text):
            entity.min_length, entity.max_length = 0, 255
    # Connect a separate synthetic viewer before the editor's fresh inventory.
    api = sys.modules["aioesphomeapi"]
    api.TextState = TextState
    viewer = SimpleNamespace(
        connect=AsyncMock(), api_version=(1, 14), disconnect=AsyncMock(),
        device_info_and_list_entities=AsyncMock(return_value=(info, entities, [])),
        subscribe_states=Mock(),
    )
    api.APIClient.return_value = viewer
    await start(reader)
    viewer.subscribe_states.call_args.args[0](Flag(key=1, missing_state=False, state=True))
    api.APIClient.return_value = client
    states = {k: TextState(key=k, state="", missing_state=True) for k in _KEYS}
    monkeypatch.setattr(lite, "_EDITOR_TIMEOUT", 0.1)

    def subscribe(callback):
        for state in states.values():
            callback(state)

    def command(key, text):
        states[key] = TextState(key=key, state=text, missing_state=False)
        client.subscribe_states.call_args.args[0](states[key])

    client.subscribe_states.side_effect = subscribe
    client.text_command = Mock(side_effect=command)
    return reader, client, info, entities, states


@pytest.mark.parametrize("key", _KEYS)
async def test_first_outline_is_one_guarded_command_then_verified_live(editor, key):
    reader, client, _, _, _ = editor
    slot = _KEYS[key]
    initial = await reader.layout()
    assert initial["outlines"] == dict.fromkeys(_KEYS.values(), [])
    revision = initial["revision"]
    guard = Mock(return_value=True)
    assert await reader.apply_zone(slot, _SHAPE, revision, guard) == "confirmed"
    assert guard.call_count == 2
    client.text_command.assert_called_once_with(key, _WIRE)
    after = await reader.layout()
    assert after["outlines"] == {**initial["outlines"], slot: _SHAPE}
    assert after["revision"] != revision
    assert await reader.apply_zone(slot, _SHAPE, revision, guard) == "stale"
    assert await reader.apply_zone(slot, _SHAPE, after["revision"], guard) == "confirmed"
    assert client.text_command.call_count == 1
    assert client.disconnect.await_count == client.connect.await_count == 5
    assert _WIRE not in repr(vars(reader))
    assert reader._values == {"occupancy": True}


@pytest.mark.parametrize("bad", [
    [], [[1, 1], [2, 2]], [[0, 0], [1, 1], [2, 2]],
    [[0, 0], [0, 1], [1, 1], [0, 0]], [[False, 0], *_SHAPE],
    [[0, 0], [10, 10], [10, 0], [0, 5]],  # crossing, nonzero signed area
    [[0, 0], [5, 0], [3, 0], [3, 3]],  # backtrack
    [[0, 0], [4, 0], [4, 5], [2, 0], [0, 5]],  # touch
    [[0, 0.0], *_SHAPE], [[6001, 1], *_SHAPE], [[-6001, 1], *_SHAPE],
    [[1, -1], *_SHAPE], [[1, 6001], *_SHAPE], [[1], *_SHAPE],
    [[x, x*x] for x in range(21)], "0:0;1:2;3:4", None,
])
async def test_unsafe_or_empty_polygon_never_opens_editor(editor, bad):
    reader, client, *_ = editor
    assert await reader.apply_zone("zone_1", bad, "a" * 64, lambda: True) == "invalid"
    client.connect.assert_not_called()


async def test_concave_maximum_and_allowlist(editor):
    reader, client, *_ = editor
    points = [[x, x*x] for x in range(19)] + [[0, 10]]
    assert lite.valid_polygon(points)
    assert lite.valid_polygon([[0, 0], [2, 1], [4, 0], [4, 4], [0, 4]])
    for bad in ("zone_5", "entry_3", "exclusion_1", "polygon_zone_1", 101, None):
        assert await reader.apply_zone(bad, _SHAPE, "a" * 64, lambda: True) == "invalid"
    client.connect.assert_not_called()


@pytest.mark.parametrize("failure", [
    "other_device", "bad_mac", "firmware", "project", "different_zone", "missing_entity",
    "child", "wrong_type", "duplicate_key", "duplicate_name", "short_text", "changed_key",
    "silent", "non_text_packet", "revoked", "missing_nonempty", "invalid_text",
])
async def test_apply_revalidates_inventory_device_all_reports_and_permission(editor, failure):
    reader, client, info, entities, states = editor
    revision = (await reader.layout())["revision"]
    expected = "unavailable"
    if failure == "other_device":
        info.mac_address = "02:00:00:00:00:02"
        expected = "stale"
    if failure == "bad_mac":
        info.mac_address = ""
    if failure == "project":
        info.project_name = "other"
    if failure == "firmware":
        info.project_version = "1.5.0"
    if failure == "different_zone":
        states[104] = TextState(key=104, state=_WIRE, missing_state=False)
        expected = "stale"
    if failure == "missing_entity":
        entities.pop()
    if failure == "child":
        states[101].device_id = 1
    if failure == "wrong_type":
        entities[-1] = Flag(object_id="polygon_entry_2", key=110)
    if failure == "duplicate_key":
        entities.append(Text(key=101, object_id="polygon_exclusion_2"))
    if failure == "duplicate_name":
        entities.append(Text(key=111, object_id="polygon_entry_2", min_length=0, max_length=255))
    if failure == "short_text":
        entities[-1].max_length = 20
    if failure == "changed_key":
        entities[-1].key = states[110].key = 111
        expected = "stale"
    if failure == "silent":
        states.pop(110)
    if failure == "non_text_packet":
        states[101] = Flag(key=101, state="", missing_state=False)
    if failure in ("missing_nonempty", "invalid_text"):
        states[101].state = _WIRE if failure == "missing_nonempty" else "broken"
        states[101].missing_state = failure == "missing_nonempty"
        layout = await reader.layout()
        assert layout["outlines"]["zone_1"] is None
        revision = layout["revision"]
    result = await reader.apply_zone("zone_1", _SHAPE, revision, lambda: failure != "revoked")
    assert result == expected
    client.text_command.assert_not_called()
    assert client.disconnect.await_count == client.connect.await_count


@pytest.mark.parametrize("failure", ["no_echo", "wrong", "other", "missing", "timeout", "revoked"])
async def test_unconfirmed_is_never_retried(editor, failure):
    reader, client, *_ = editor
    revision = (await reader.layout())["revision"]

    def command(key, text):
        if failure == "timeout":
            raise TimeoutError
        if failure != "no_echo":
            client.subscribe_states.call_args.args[0](TextState(
                key=102 if failure == "other" else key, state="" if failure == "wrong" else text,
                missing_state=failure == "missing",
            ))

    client.text_command.side_effect = command
    guard = Mock(side_effect=[True, failure != "revoked"])
    assert await reader.apply_zone("zone_1", _SHAPE, revision, guard) == "unconfirmed"
    client.text_command.assert_called_once_with(101, _WIRE)
    assert client.disconnect.await_count == 2


async def test_close_interrupts_pending_validation_and_rejects_parallel_writes(editor):
    reader, client, *_ = editor
    revision = (await reader.layout())["revision"]
    waiting = asyncio.Event()
    client.subscribe_states.side_effect = lambda _: waiting.set()
    pending = asyncio.create_task(reader.apply_zone("entry_2", _SHAPE, revision, lambda: True))
    await waiting.wait()
    assert await reader.apply_zone("entry_2", _SHAPE, revision, lambda: True) == "unavailable"
    await reader.close()
    assert await pending == "unavailable"
    assert await reader.layout() is None
    client.text_command.assert_not_called()
    assert client.disconnect.await_count == 2


async def test_close_after_submission_has_unknown_result_and_no_retry(editor):
    reader, client, *_ = editor
    revision = (await reader.layout())["revision"]
    submitted = asyncio.Event()
    client.text_command.side_effect = lambda *_: submitted.set()
    pending = asyncio.create_task(reader.apply_zone("entry_1", _SHAPE, revision, lambda: True))
    await submitted.wait()
    await reader.close()
    assert await pending == "unconfirmed"
    assert await reader.apply_zone("entry_1", _SHAPE, revision, lambda: True) == "unavailable"
    client.text_command.assert_called_once_with(108, _WIRE)
    assert client.disconnect.await_count == 2


async def test_existing_polygon_and_explicit_empty_layout_do_not_touch_stream(editor):
    reader, client, _, _, states = editor
    states[101] = TextState(key=101, state=_WIRE + ";", missing_state=False)
    states[102] = TextState(key=102, state="", missing_state=False)
    first = await reader.layout()
    assert first["outlines"]["zone_1"] == _SHAPE
    assert first["outlines"]["zone_2"] == []
    changed = [[0, 0], [1, 1], [0, 5]]
    assert await reader.apply_zone("zone_1", changed, first["revision"], lambda: True) == "confirmed"
    client.text_command.assert_called_once_with(101, "0:0;1:1;0:5")
    assert (await reader.layout())["outlines"]["zone_1"] == changed
    assert reader._values == {"occupancy": True} and reader._task.done()


@pytest.mark.parametrize("failure", ["wrong_device", "waiting", "silent", "disconnected"])
async def test_preview_requires_active_matching_viewer(editor, stream, failure):
    reader, client, info, *_ = editor
    if failure == "wrong_device":
        info.mac_address = "02:00:00:00:00:02"
    if failure == "waiting":
        reader._times.clear()
    if failure == "silent":
        stream[4][0] += 10
    if failure == "disconnected":
        reader._client.api_version = None
    assert await reader.layout() is None
    client.text_command.assert_not_called()


@pytest.mark.parametrize("failure", ["silent", "disconnected", "postflight"])
async def test_viewer_expiry_during_editor_transaction(editor, stream, failure):
    reader, client, *_ = editor
    revision = (await reader.layout())["revision"]
    subscribe = client.subscribe_states.side_effect
    command = client.text_command.side_effect

    def read(callback):
        subscribe(callback)
        if failure == "silent":
            stream[4][0] += 10
        if failure == "disconnected":
            reader._client.api_version = None

    def send(key, text):
        command(key, text)
        reader._client.api_version = None

    client.subscribe_states.side_effect = read
    client.text_command.side_effect = send
    result = await reader.apply_zone("zone_2", _SHAPE, revision, lambda: True)
    if failure == "postflight":
        assert result == "unconfirmed"
        client.text_command.assert_called_once_with(102, _WIRE)
    else:
        assert result == "unavailable"
        client.text_command.assert_not_called()
