"""Separately enrolled Fire through real Hue services and a memory-only bridge."""
import asyncio
from copy import deepcopy
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from backend.services import gradient_effect as effects
from tests import test_hue_fixtures as hue

room = hue.room
VALUES = ["candle", "fire", "no_effect"]


def _set_status(r, value):
    if "effects" in r.primary:
        r.primary["effects"]["status"] = value
    if "effects_v2" in r.primary:
        r.primary["effects_v2"]["status"]["effect"] = value


async def _apply(r):
    # Intentionally sticky. An ordinary color, gradient or Off does not
    # implicitly stop a native effect, even when its own PUT was ACKed.
    _, command = r.calls[-1]
    if "effects" in command:
        _set_status(r, command["effects"]["effect"])
    if "effects_v2" in command:
        _set_status(r, command["effects_v2"]["action"]["effect"])
    if "dimming" in command:
        r.primary["dimming"] = deepcopy(command["dimming"])
    if "on" in command:
        r.primary["on"]["on"] = r.inventory[hue.NUMBER]["state"]["on"] = command["on"]["on"]


@pytest.fixture
async def native(room):
    r = room
    r.primary["effects"].update(effect_values=VALUES.copy())
    r.primary["effects_v2"] = {
        "status": {"effect": "no_effect"}, "action": {"effect_values": VALUES.copy()},
    }
    r.token = await r.enroll()
    r.link = r.registry.selected(r.token)
    r.on_write = lambda: _apply(r)
    r.accepted = 0
    r.live = True
    return r


async def _start(r, bri=97, *, effect="fire", binding=None, veto=False, producer="bedroom_gradient_frame"):
    boundary = r.boundary
    lease = boundary.authority.issue(producer, [hue.NUMBER])

    def current():
        return r.live and boundary.authority.valid(lease)

    def accept():
        if not veto and current():
            r.accepted += 1
            return object()

    current.accept_command = accept
    current.dispatch_lease = lease
    async with boundary.serialized():
        return await boundary.run_write(
            lambda: r.registry.set_gradient_effect(binding or r.link, effect, bri=bri),
            validator=current, light_ids=[hue.NUMBER],
        )


async def _stop(r):
    async with r.boundary.serialized():
        return await r.registry.release_gradient_effect(r.link, lambda: r.live)


def _pending(r):
    return r.registry.gradient_effect_pending(r.link)


async def _command(r, **kwargs):
    return await r.owner.put(hue.COMMAND, json={"token": r.token, **kwargs})


def _writes(r):
    return [payload for _, payload in r.calls]


@pytest.mark.parametrize("row,capable,expected", [
    ({}, False, None),
    ({"effects": {"status": "fire", "status_values": VALUES}}, False, "fire"),
    ({"effects": {"status": "no_effect", "effect_values": ["fire"]}}, False, "no_effect"),
    ({"effects": {"status": "no_effect", "effect_values": "fire,no_effect"}}, False, "no_effect"),
    ({"effects": {"status": "fire", "effect_values": [*VALUES, None]}}, False, "fire"),
    ({"effects": {"status": "fire", "effect_values": VALUES}}, True, "fire"),
    ({"effects_v2": {"action": {"effect_values": VALUES}, "status": {"effect": "fire"}}}, True, "fire"),
    ({"effects": {"effect_values": ["fire"]},
      "effects_v2": {"action": {"effect_values": ["no_effect"]}}}, False, None),
    ({"effects": {"status": "fire"}, "effects_v2": {"status": {"effect": "no_effect"}}}, False, None),
    ({"effects": {"status": "fire"}, "effects_v2": {"status": None}}, False, None),
    ({"effects": {"status": "candle", "effect_values": VALUES}}, True, None),
])
def test_capability_and_readback_are_independent(row, capable, expected):
    assert effects.start_capable(row) is capable
    assert effects.status(row) == expected


@pytest.mark.parametrize("api", ["effects", "effects_v2"])
async def test_fire_requires_explicit_level_and_verified_release_before_color(native, api):
    r = native
    r.primary.pop("effects" if api == "effects_v2" else "effects_v2")
    for bri in (140, 114, 97, 66):
        assert await _start(r, bri)
        assert _pending(r)
        assert await r.registry.gradient_effect_status(r.link, bri=bri) == "fire"
        assert await r.registry.gradient_effect_status(r.link, bri=bri + 10) is None
        effect = {"effect": "fire"}
        assert r.calls[-1] == ("/light/" + r.link.resource_id, {
            api: effect if api == "effects" else {"action": effect},
            "dimming": {"brightness": round(bri * 100 / 254, 2)},
        })
    assert r.accepted == 4
    response = await _command(r, points=["#983311", "#2255aa"])
    assert response.status_code == 200
    stop, palette = _writes(r)[4:]
    clear = {"effect": "no_effect"}
    assert stop == {api: clear if api == "effects" else {"action": clear}}
    assert set(palette) == {"gradient"} and not _pending(r)
    assert await r.registry.gradient_effect_status(r.link) == "no_effect"
    assert r.engine.bedroom_gradient_manual(r.link)
    assert not r.bulbs and not r.v1._power_writes


@pytest.mark.parametrize("bad", [True, 0, 255, -1, None, 4.2, "45", {}, []])
async def test_reject_invalid_level_before_acceptance(native, bad):
    assert not await _start(native, bad)
    assert not _pending(native) and not native.calls and not native.accepted


@pytest.mark.parametrize("reason", [
    "unadvertised", "no_stop", "conflict", "foreign", "external_fire", "dark", "disconnected",
    "owner", "resource", "endpoint", "lost_gradient", "travel", "wrong_writer", "copy", "other",
])
async def test_never_reserve_an_ineligible_target(native, reason):
    r = native
    options = {}
    if reason == "unadvertised":
        r.primary.pop("effects_v2")
        r.primary["effects"].pop("effect_values")
    elif reason == "no_stop":
        r.primary["effects"]["effect_values"] = r.primary["effects_v2"]["action"]["effect_values"] = ["fire"]
    elif reason == "conflict":
        r.primary["effects"]["status"] = "fire"
    elif reason in ("foreign", "external_fire"):
        _set_status(r, "fire" if reason == "external_fire" else "candle")
    elif reason == "dark":
        r.primary["on"]["on"] = r.inventory[hue.NUMBER]["state"]["on"] = False
    elif reason == "disconnected":
        r.inventory[hue.NUMBER]["state"]["reachable"] = False
    elif reason == "owner":
        r.primary["owner"]["rid"] = hue.uid(456)
    elif reason == "resource":
        r.primary["id"] = hue.uid(789)
    elif reason == "endpoint":
        r.inventory[hue.NUMBER]["uniqueid"] = r.inventory["1"]["uniqueid"]
    elif reason == "lost_gradient":
        r.primary.pop("gradient")
    elif reason == "travel":
        r.app.state.travel_armed = True
    elif reason == "wrong_writer":
        options["producer"] = "websocket_manual"
    elif reason == "copy":
        options["binding"] = replace(r.link)
    elif reason == "other":
        options["effect"] = "candle"
    assert not await _start(r, **options)
    assert not r.calls and not r.accepted and not _pending(r)
    assert not await r.registry.set_gradient_effect(r.link, "fire", bri=97)
    assert not await r.registry.release_gradient_effect(r.link, lambda: True)


@pytest.mark.parametrize("reason", ["guard", "raw", "travel", "resource", "capability", "external", "save", "accept"])
async def test_reservation_veto_never_takes_over_an_external_fire(native, reason):
    r = native

    async def change():
        r.on_save = None
        if reason == "guard":
            r.live = False
        elif reason == "raw":
            r.boundary.authority.invalidate([hue.NUMBER])
        elif reason == "travel":
            r.app.state.travel_armed = True
        elif reason == "resource":
            r.primary["id"] = hue.uid(800)
        elif reason == "capability":
            r.primary["effects"]["effect_values"] = r.primary["effects_v2"]["action"]["effect_values"] = []
        elif reason == "external":
            _set_status(r, "fire")
        elif reason == "save":
            raise RuntimeError("synthetic store failure")

    r.on_save = change
    assert not await _start(r, veto=reason == "accept")
    assert not _pending(r) and not r.calls and not r.accepted
    r.live, r.app.state.travel_armed = True, False
    _set_status(r, "fire")
    assert await _stop(r)
    assert not r.calls and not r.storage.get(effects._SETTING)

@pytest.mark.parametrize("starting", [False, True])
@pytest.mark.parametrize("result", [
    (200, {"errors": [], "data": []}),
    (200, {"errors": [], "data": [{"rid": hue.uid(28), "rtype": "light"}] * 2}),
    (200, {"errors": [], "data": [{"rid": hue.uid(28), "rtype": "device"}]}),
    (200, {"errors": [], "data": [{"rid": hue.uid(2), "rtype": "light"}]}),
    (200, {"errors": [{"type": 7}], "data": [{"rid": hue.uid(28), "rtype": "light"}]}),
    (202, {"errors": [], "data": [{"rid": hue.uid(28), "rtype": "light"}]}),
    TimeoutError(),
])
async def test_unconfirmed_put_is_never_replayed_or_mistaken_for_success(native, starting, result):
    r = native
    if not starting:
        assert await _start(r)
    r.result = result
    if starting:
        assert not await _start(r)
    else:
        assert (await _command(r, color="#123456")).status_code == 409
    assert len(r.calls) == (1 if starting else 2)
    assert _pending(r) and not r.engine.bedroom_gradient_manual(r.link)
    r.result = None
    # A later independent cleanup can observe an already successful stop.
    assert await _stop(r)
    assert not _pending(r) and len(r.calls) == 2


@pytest.mark.parametrize("step", ["start", "level", "stop"])
@pytest.mark.parametrize("response", ["slow", "stuck", "revoked", "malformed", "foreign", "replaced"])
async def test_one_delayed_read_only_for_the_previous_state(native, monkeypatch, step, response):
    r = native
    if step != "start":
        assert await _start(r, 140)
    before = len(r.calls)
    seen = 0

    async def scan():
        nonlocal seen
        seen += 1
        if response == "slow" and seen == 2:
            await _apply(r)
        elif response == "replaced":
            r.primary["owner"]["rid"] = hue.uid(555)
        elif response == "malformed":
            r.primary["effects_v2"]["status"] = {}
        elif response == "foreign":
            _set_status(r, "candle")

    async def submitted():
        r.on_scan = scan

    async def settling(delay):
        assert delay == .5
        if response == "revoked":
            r.live = False

    r.on_write = submitted
    monkeypatch.setattr(effects, "asyncio", type("Clock", (), {
        "sleep": staticmethod(settling), "timeout": staticmethod(asyncio.timeout),
    }))
    result = await _stop(r) if step == "stop" else await _start(r, 66)
    assert result is (response == "slow")
    assert seen == (2 if response in {"slow", "stuck"} else 1)
    assert len(r.calls) == before + 1
    assert _pending(r) is not (step == "stop" and result)


@pytest.mark.parametrize("reason", ["travel", "revoked", "replace", "session", "status", "saving"])
async def test_no_stale_color_after_release_wait(native, reason):
    r = native
    assert await _start(r)

    async def change():
        await _apply(r)
        if reason == "travel":
            r.app.state.travel_armed = True
        elif reason == "revoked":
            r.boundary.authority.invalidate([hue.NUMBER])
        elif reason == "replace":
            r.registry._install(replace(r.link))
        elif reason == "session":
            hue.owner_session._sessions["owner"] = 0
        elif reason == "status":
            r.primary["effects_v2"]["status"]["effect"] = "fire"
        elif reason == "saving":
            r.on_save = AsyncMock(side_effect=OSError())

    r.on_write = change
    response = await _command(r, color="#6633aa")
    assert response.status_code in (403, 409)
    assert _writes(r)[1:] == [{"effects": {"effect": "no_effect"}}]
    assert not r.engine.bedroom_gradient_manual(r.link)
    if reason != "replace":
        assert _pending(r)


@pytest.mark.parametrize("change", ["confirmed", "unobserved", "sticky", "failed"])
async def test_manual_off_has_priority_even_if_cleanup_cannot_complete(native, change):
    r = native
    assert await _start(r)

    async def sticky():
        if change == "unobserved":
            return
        if "on" in r.calls[-1][1] or change == "confirmed":
            await _apply(r)
        elif change == "failed":
            raise TimeoutError()

    r.on_write = sticky
    response = await _command(r, on=False)
    assert response.status_code == 200 and r.engine.bedroom_gradient_manual(r.link)
    assert _writes(r)[1] == {"on": {"on": False}}
    if change == "unobserved":
        assert len(r.calls) == 2
    else:
        assert _writes(r)[2:] == [{"effects": {"effect": "no_effect"}}]
    assert _pending(r) is (change != "confirmed")


async def test_boot_restores_only_cleanup_obligation_and_never_actuates(native):
    r = native
    assert await _start(r)
    prior = r.link
    await r.boot()
    r.link = r.engine.bedroom_gradient_binding
    assert r.link == prior and r.link is not prior
    assert _pending(r) and not r.registry.gradient_effect_pending(prior)
    assert len(r.calls) == 1
    r.app.state.travel_armed = True
    assert not await _stop(r)
    assert _pending(r) and len(r.calls) == 1
    r.app.state.travel_armed = False
    r.live = False
    assert not await _stop(r) and len(r.calls) == 1
    r.live = True
    assert await _stop(r) and not _pending(r)
    assert await _stop(r) and len(r.calls) == 2


async def test_refuse_unlink_until_verified_dark_never_transfer_pending_marker(native):
    r = native
    assert await _start(r)
    intent = {"token": r.token, "enabled": False}
    assert (await r.owner.put(hue.ASSIGN, json=intent)).status_code == 503
    assert _pending(r) and len(r.calls) == 1
    r.primary["on"]["on"] = r.inventory[hue.NUMBER]["state"]["on"] = False
    assert (await r.owner.put(hue.ASSIGN, json=intent)).status_code == 200
    previous = r.link
    await r.enroll()
    await r.boot()
    r.link = r.engine.bedroom_gradient_binding
    assert r.link.enrollment_id != previous.enrollment_id
    assert not _pending(r) and await _stop(r)
    assert len(r.calls) == 1


async def test_cancelled_submit_drains_before_next_owner_and_retains_cleanup(native):
    r = native
    begun, resume = asyncio.Event(), asyncio.Event()

    async def delayed():
        assert r.storage[effects._SETTING] == {"enrollment_id": r.link.enrollment_id}
        begun.set()
        await resume.wait()
        await _apply(r)

    r.on_write = delayed
    start = asyncio.create_task(_start(r))
    await asyncio.wait_for(begun.wait(), 1)
    start.cancel()
    await asyncio.sleep(0)
    assert not start.done()
    resume.set()
    with pytest.raises(asyncio.CancelledError):
        await start
    assert len(r.calls) == 1 and _pending(r)
    r.on_write = lambda: _apply(r)
    assert await _stop(r) and not _pending(r) and len(r.calls) == 2

@pytest.mark.parametrize("change", [
    "legacy", "clear", "external_fire", "candle", "prism", "conflict", "missing", "malformed",
])
async def test_automatic_static_output_cannot_take_over_a_declared_effect(native, change):
    r = native
    if change == "legacy":
        r.primary.pop("effects")
        r.primary.pop("effects_v2")
    elif change == "external_fire":
        _set_status(r, "fire")
    elif change in {"candle", "prism"}:
        _set_status(r, change)
    elif change == "conflict":
        r.primary["effects"]["status"] = "fire"
    elif change == "missing":
        r.primary["effects"].pop("status")
    elif change == "malformed":
        r.primary["effects_v2"]["status"] = None
    await r.engine._apply_mode("working", force_resend=True)
    assert len(r.calls) == int(change in {"legacy", "clear"})
    # Direct owner controls retain their existing authority. No adoption of
    # a foreign effect or background no_effect write is allowed.
    assert (await _command(r, color="#882244")).status_code == 200
    assert (await _command(r, on=False)).status_code == 200
    assert set(_writes(r)[-2]) == {"color"}
    assert _writes(r)[-1] == {"on": {"on": False}}
    assert not _pending(r) and all("effects" not in p and "effects_v2" not in p for p in _writes(r))

@pytest.mark.parametrize("target", [hue.NUMBER, None, "2"])
async def test_plain_expiry_predicate_cannot_cross_a_new_lamp_owner(native, target):
    r = native
    assert await _start(r)

    async def change_owner():
        r.on_scan = None
        r.boundary.authority.invalidate([target] if target else None)

    r.on_scan = change_owner
    permitted = target == "2"
    assert await _stop(r) is permitted
    assert len(r.calls) == 1 + int(permitted)
    assert _pending(r) is not permitted


async def test_unreadable_marker_neither_grants_release_nor_prevents_off(native):
    r = native
    assert await _start(r)
    r.storage[effects._SETTING] = {"enrollment_id": "malformed"}
    await r.boot()
    r.link = r.engine.bedroom_gradient_binding
    r.token = (await r.candidate())["token"]
    assert not await _stop(r) and not await _start(r)
    assert (await _command(r, on=False)).status_code == 200
    assert _writes(r)[1:] == [{"on": {"on": False}}]


async def test_travel_allows_only_shutdown_and_preserves_verified_release_for_later(native):
    r = native
    assert await _start(r)
    r.app.state.travel_armed = True
    assert not await _start(r, 66)
    assert not await _stop(r)
    assert await r.engine._bedroom_gradient.away_off(r.link, 0, lambda: True) is False
    r.engine._away_hold = True
    r.engine._external_off_detected = True
    assert await r.engine._bedroom_gradient.away_off(r.link, 0, lambda: True)
    assert [p["on"]["on"] for p in _writes(r)[1:]] == [False]
    assert _pending(r)

async def test_safe_unlink_retires_unreadable_marker_before_replacement(native):
    r = native
    r.storage[effects._SETTING] = {"enrollment_id": "malformed"}
    await r.boot()
    r.link = r.engine.bedroom_gradient_binding
    intent = {"token": (await r.candidate())["token"], "enabled": False}
    assert _pending(r) and (await r.owner.put(hue.ASSIGN, json=intent)).status_code == 200
    await r.enroll()
    await r.boot()
    r.link = r.engine.bedroom_gradient_binding
    r.token = (await r.candidate())["token"]
    assert not _pending(r) and not r.calls
    assert (await _command(r, color="#442211")).status_code == 200


async def test_capability_lost_at_ack_cannot_renew_fire_but_still_allows_release(native):
    r = native

    async def revoke_start():
        await _apply(r)
        r.primary["effects"]["effect_values"] = ["no_effect"]
        r.primary["effects_v2"]["action"]["effect_values"] = ["no_effect"]

    r.on_write = revoke_start
    assert not await _start(r, 97) and _pending(r)
    assert await r.registry.gradient_effect_status(r.link) == "fire"
    assert await r.registry.gradient_effect_status(r.link, bri=97) is None
    assert await _stop(r) and not _pending(r)
    assert _writes(r)[-1] == {"effects": {"effect": "no_effect"}}


@pytest.mark.parametrize("takeover", ["candle", "prism"])
async def test_owner_takeover_retires_stale_fire_without_stop(native, takeover):
    r = native
    assert await _start(r)
    _set_status(r, takeover)
    assert (await _command(r, color="#882244")).status_code == 200
    assert not _pending(r)
    assert len(r.calls) == 2 and set(_writes(r)[1]) == {"color"}
    _set_status(r, "fire")
    assert await _stop(r)
    assert len(r.calls) == 2
