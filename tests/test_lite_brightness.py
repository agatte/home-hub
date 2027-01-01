"""Change-filtered illuminance, connection lifecycle and owner opt-in, without hardware."""

import asyncio
from types import SimpleNamespace
import sys
from unittest.mock import AsyncMock, Mock

import pytest

from backend.api import presence_lite as api
from backend.services import lite_brightness as light
from tests.test_presence_lite_owner import _ORIGIN, preview, private  # noqa: F401


@pytest.fixture
def meter(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(light, "monotonic", lambda: clock[0])
    allowed = [True]
    control = light.LiteBrightness("10.1.2.3", lambda: allowed[0])
    control.enabled = True
    control._reset("waiting")
    control._connection = token = object()

    def publish(value, seconds=0):
        clock[0] += seconds
        control._receive(token, value)

    return control, allowed, clock, publish


def test_cold_connect_and_duplicate_never_count_as_measurements(meter):
    control, _, clock, publish = meter
    publish(5)
    publish(5, 99)
    assert control.describe()["age_s"] == 99
    assert control.describe()["status"] == "waiting"
    assert control.snapshot() is None
    publish(4)
    assert control.describe()["status"] == "settling"
    clock[0] += 29.9
    assert control.snapshot() is None
    clock[0] += 0.1
    assert control.snapshot().band == "dark"
    prior = control.snapshot()
    publish(4, 570)
    assert control.describe()["status"] == "stale"
    assert control.snapshot() is None and not control._matches_locked(prior)
    publish(5)
    assert control.snapshot() is None


@pytest.mark.parametrize("bad", [True, -1, None, float("inf"), float("nan"), 100001, "zero"])
def test_unknown_cannot_be_dark_and_invalidates_receipt(meter, bad):
    control, _, clock, publish = meter
    publish(10)
    publish(0, 5)
    clock[0] += 35
    previous = control.snapshot()
    assert previous.band == "dark"
    publish(bad)
    assert control.snapshot() is None and not control._matches_locked(previous)
    assert control.describe()["lux"] is None
    publish(1, 50)
    assert control.snapshot() is None


@pytest.mark.parametrize("initial,actual", [(3, 14), (80, 33)])
def test_cached_initial_number_cannot_steer_the_first_real_decision(meter, initial, actual):
    control, _, clock, publish = meter
    publish(initial)
    publish(actual, 20)
    clock[0] += 30
    assert control.snapshot().band == "balanced"


def test_schmitt_bands_settle_only_after_last_change_and_expire(meter):
    control, _, clock, publish = meter
    publish(20)
    for value, expected in [(21, "balanced"), (8, "dark"), (13, "dark"),
                            (15, "balanced"), (49, "bright"), (36, "bright"),
                            (32, "balanced")]:
        publish(value, 1)
        clock[0] += 30
        assert control.snapshot().band == expected
    for value in (48, 20, 7, 17, 46, 8):
        publish(value, 19)
        assert control.snapshot() is None
    clock[0] -= 20
    assert control.snapshot() is None and control.describe()["lux"] is None


def test_connection_loss_clears_readings_and_rejects_late_callbacks(meter):
    control, allowed, clock, publish = meter
    publish(18)
    publish(23)
    clock[0] += 45
    report = control.snapshot()
    allowed[0] = False
    assert control.describe()["status"] == "paused"
    assert control.describe()["lux"] is None and control.snapshot() is None
    control._disconnect(control._connection)
    allowed[0] = True
    publish(60)
    assert control.describe()["status"] == "offline"
    assert control.describe()["lux"] is None
    assert not control._matches_locked(report)


@pytest.mark.parametrize("observed_by", ["callback", "panel", "automation"])
def test_short_lifecycle_hold_erases_session_even_between_listener_ticks(meter, observed_by):
    control, allowed, clock, publish = meter
    publish(18)
    publish(23)
    clock[0] += 45
    receipt = control.snapshot()
    assert receipt is not None
    allowed[0] = False
    if observed_by == "callback":
        publish(4)
    elif observed_by == "panel":
        assert control.describe()["lux"] is None
    else:
        assert control.snapshot() is None
    allowed[0] = True
    # Neither the old receipt nor data from the earlier connection can return.
    assert not control._matches_locked(receipt)
    publish(5, 35)
    assert control.describe()["lux"] is None
    assert control.snapshot() is None


async def test_travel_retires_light_before_awaiting_departure(meter, monkeypatch):
    control, _, _, publish = meter
    publish(4)
    observed = []

    async def departure(*_):
        observed.append(control.describe()["lux"])

    fake = SimpleNamespace(exists=lambda: False)
    monkeypatch.setattr(api.host, "STATE_FILE", fake)
    monkeypatch.setattr(api.host, "RETURNING_HOME_STATE_FILE", fake)
    monkeypatch.setattr(api.host, "_schedule_travel", lambda: "fixture")
    state = SimpleNamespace(lite_brightness=control, away_manager=SimpleNamespace(handle_event=departure))
    await api.host.enter_travel(SimpleNamespace(app=SimpleNamespace(state=state)))
    assert observed == [None]


class Sensor(SimpleNamespace):
    pass


@pytest.fixture
def device(monkeypatch):
    info = SimpleNamespace(project_name=light._PROJECT, project_version="1.6.0")
    items = [Sensor(object_id="illuminance", key=7, unit_of_measurement="lx")]
    client = SimpleNamespace(connect=AsyncMock(), disconnect=AsyncMock(), subscribe_states=Mock(),
                             device_info_and_list_entities=AsyncMock(return_value=(info, items, [])))
    package = SimpleNamespace(APIClient=Mock(return_value=client), SensorInfo=Sensor, SensorState=Sensor)
    monkeypatch.setitem(sys.modules, "aioesphomeapi", package)
    return info, items, client, package


@pytest.mark.parametrize("invalid", ["project", "firmware", "ambiguous", "key", "unit", "secondary"])
async def test_reject_unverified_or_ambiguous_inputs(meter, device, invalid):
    control, *_ = meter
    info, items, client, _ = device
    if invalid == "project":
        info.project_name = "unrelated"
    elif invalid == "firmware":
        info.project_version = "unknown"
    elif invalid == "ambiguous":
        items.append(Sensor(object_id="illuminance", key=9, unit_of_measurement="lx"))
    elif invalid == "key":
        items.append(Sensor(object_id="unrelated", key=7))
    elif invalid == "unit":
        items[0].unit_of_measurement = "m"
    else:
        items[0].device_id = 2
    await control._listen()
    client.subscribe_states.assert_not_called()
    client.disconnect.assert_awaited_once()


async def wait_for(predicate):
    async with asyncio.timeout(3):
        while not predicate():
            await asyncio.sleep(0.01)


async def test_only_light_retained_revoke_and_resume_new_session(device):
    _, _, client, package = device
    allowed = [False]
    control = light.LiteBrightness("10.1.2.3", lambda: allowed[0])
    try:
        control.start()
        await wait_for(lambda: control._state == "paused")
        client.connect.assert_not_called()
        allowed[0] = True
        await wait_for(lambda: client.subscribe_states.called)
        assert package.APIClient.call_args.kwargs["provide_time"] is False
        receive = client.subscribe_states.call_args.args[0]
        for report in (Sensor(key=8, state=4), Sensor(key=7, state=8, device_id=1),
                       SimpleNamespace(key=7, state=True)):
            receive(report)
        assert control.describe()["lux"] is None
        receive(Sensor(key=7, state=22, missing_state=False))
        assert control.describe()["lux"] == 22
        assert control.health() == {"enabled": True, "receiving": True,
                                    "status": "waiting", "preference_confirmed": True}
        allowed[0] = False
        assert control.health()["receiving"] is False
        await wait_for(lambda: client.disconnect.await_count == 1)
        allowed[0] = True
        await wait_for(lambda: client.subscribe_states.call_count == 2)
        receive(Sensor(key=7, state=4, missing_state=False))
        assert control.describe()["lux"] is None
    finally:
        await control.close()
    assert control.describe()["status"] == "off"
    assert client.disconnect.await_count == 2


async def test_fast_wake_reconnects_without_inheriting_old_listener(device):
    _, _, client, _ = device
    control = light.LiteBrightness("10.1.2.3", lambda: True)
    try:
        control.start()
        await wait_for(lambda: client.subscribe_states.called)
        old = client.subscribe_states.call_args.args[0]
        old(Sensor(key=7, state=18, missing_state=False))
        control.pause()  # Sleep and wake within a single listener tick
        old(Sensor(key=7, state=1, missing_state=False))
        await wait_for(lambda: client.subscribe_states.call_count == 2)
        assert client.disconnect.await_count == 1
        assert control.describe()["lux"] is None
        current = client.subscribe_states.call_args.args[0]
        old(Sensor(key=7, state=3, missing_state=False))
        current(Sensor(key=7, state=24, missing_state=False))
        assert control.describe()["status"] == "waiting"
        assert control.describe()["lux"] == 24
        assert control.snapshot() is None
    finally:
        await control.close()


async def test_transport_error_has_no_details_and_backs_off(device, caplog):
    _, _, client, _ = device
    client.connect.side_effect = OSError("do not disclose")
    control = light.LiteBrightness("10.1.2.3", lambda: True)
    try:
        control.start()
        await wait_for(lambda: control.describe()["status"] == "offline")
        await asyncio.sleep(0.6)
        client.connect.assert_awaited_once()
        assert "do not disclose" not in caplog.text + str(control.describe())
    finally:
        await control.close()


PATH = "/api/owner/presence-lite/brightness"
ON = {"enabled": True, "confirmed": True}


@pytest.fixture
async def owner(preview, device, monkeypatch):  # noqa: F811 - shared owner-session fixture
    client, viewer = preview
    from backend.main import app
    from backend.api.routes import routines
    state = app.state
    meter = api.install_brightness(state, {})
    monkeypatch.setattr(state, "lite_brightness", meter, raising=False)
    store = AsyncMock()
    monkeypatch.setattr(routines, "save_setting", store)
    try:
        yield client, meter, store, device[2], state
    finally:
        await meter.close()
        viewer.snapshot.assert_not_called()


async def change(client, enabled=True):
    return await client.post(PATH, json={**ON, "enabled": enabled}, headers={"origin": _ORIGIN})


async def test_confirmed_opt_in_no_viewer_or_automatic_retry(owner):
    client, meter, store, device, state = owner
    response = await client.get(PATH)
    assert response.json()["enabled"] is False
    private(response)
    device.connect.assert_not_called()
    response = await change(client)
    assert response.status_code == 200 and response.json()["enabled"] is True
    private(response)
    store.assert_awaited_once_with("lite_brightness", {"enabled": True})
    await wait_for(lambda: device.subscribe_states.called)
    device.subscribe_states.call_args.args[0](Sensor(key=7, state=12, missing_state=False))
    assert (await client.get(PATH)).json()["lux"] == 12
    state.automation.current_mode = "sleeping"
    paused = (await client.get(PATH)).json()
    assert paused["status"] == "paused" and paused["lux"] is None and not paused["eligible"]
    response = await change(client, False)
    assert response.json()["status"] == "off"
    device.disconnect.assert_awaited_once()
    assert meter._runner is None and store.await_count == 2


@pytest.mark.parametrize("key,value", [
    ("sec-fetch-site", "cross-site"), ("cookie", "wrong=owner"),
    ("x-forwarded-for", "127.0.0.1"), (api.TUNNEL_ORIGIN_HEADER, "guest"),
    ("origin", "https://foreign.example"),
])
async def test_private_read_and_change(owner, key, value):
    client, _, store, device, _ = owner
    headers = {"origin": _ORIGIN, key: value}
    for response in (await client.get(PATH, headers=headers),
                     await client.post(PATH, json=ON, headers=headers)):
        assert response.status_code == 404
        private(response)
    store.assert_not_awaited()
    device.connect.assert_not_called()


@pytest.mark.parametrize("data", [{"enabled": True}, {**ON, "enabled": 1},
                                   {**ON, "confirmed": 1}, {**ON, "host": "untrusted"}])
async def test_bounds(owner, data):
    client, _, store, device, _ = owner
    response = await client.post(PATH, json=data, headers={"origin": _ORIGIN})
    assert response.status_code == 400
    store.assert_not_awaited()
    device.connect.assert_not_called()


@pytest.mark.parametrize("address", ["8.8.8.8", "localhost", "::1", "", "127.0.0.1"])
async def test_invalid_host_is_never_used(owner, monkeypatch, address):
    _, _, _, device, state = owner
    monkeypatch.setattr(api.settings, "PRESENCE_LITE_HOST", address)
    meter = api.install_brightness(state, {"enabled": True})
    try:
        assert meter.describe()["status"] == "not_configured"
        assert meter._runner is None
        device.connect.assert_not_called()
    finally:
        await meter.close()


async def test_preference_failure_keeps_off_and_warns_until_confirmed(owner):
    client, meter, store, device, _ = owner
    await change(client)
    await wait_for(lambda: device.connect.called)
    store.side_effect = OSError("private")
    failure = await change(client, False)
    assert failure.status_code == 503 and "private" not in failure.text
    assert not meter.enabled and not (await client.get(PATH)).json()["preference_confirmed"]
    assert (await change(client)).status_code == 503
    assert not meter.enabled and store.await_count == 3
    store.side_effect = None
    assert (await change(client, False)).json()["preference_confirmed"] is True


@pytest.mark.parametrize("preference", [None, False, {"enabled": 1}, {"enabled": True, "host": "other"}])
async def test_uncertain_startup_preference_never_opens_a_connection(owner, preference):
    _, _, _, device, state = owner
    installed = api.install_brightness(state, preference)
    assert not installed.enabled and installed._runner is None
    assert installed.describe()["preference_confirmed"] is False
    device.connect.assert_not_called()


@pytest.mark.parametrize("hold", ["sleep", "masked_sleep", "away", "departing", "return", "travel", "starting"])
async def test_saved_opt_in_respects_each_lifecycle_hold(owner, hold):
    _, _, _, device, state = owner
    if hold == "sleep":
        state.automation.current_mode = "sleeping"
    elif hold == "masked_sleep":
        state.automation.override_mode = "sleeping"
    elif hold == "away":
        state.automation.house_state = "away"
    elif hold == "departing":
        state.away_manager.away = True
    elif hold == "return":
        state.automation.host_return_hold_active = True
    elif hold == "travel":
        state.travel_armed = True
    else:
        state.bootstrap_ready = False
    installed = api.install_brightness(state, {"enabled": True})
    try:
        await wait_for(lambda: installed._state == "paused")
        assert not installed.health()["receiving"] and installed.snapshot() is None
        device.connect.assert_not_called()
    finally:
        await installed.close()


async def test_pending_opt_out_survives_lost_response_and_blocks_duplicate_writes(owner):
    client, meter, store, device, _ = owner
    await change(client)
    await wait_for(lambda: device.subscribe_states.called)
    saving, finish = asyncio.Event(), asyncio.Event()

    async def wait_for_commit(key, data):
        assert key == "lite_brightness" and data == {"enabled": False}
        saving.set()
        await finish.wait()

    store.side_effect = wait_for_commit
    stop = asyncio.create_task(change(client, False))
    try:
        await asyncio.wait_for(saving.wait(), 3)
        assert not meter.enabled and not meter.preference_confirmed and meter._runner is None
        assert (await change(client)).status_code == 409
        stop.cancel()
        with pytest.raises(asyncio.CancelledError):
            await stop
        assert store.await_count == 2
    finally:
        finish.set()
    await wait_for(lambda: meter.preference_confirmed)
    assert not meter.enabled and meter._runner is None
    device.disconnect.assert_awaited_once()
