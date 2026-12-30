"""Pins for the narrow data/control surface exposed through the guest gateway."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call

import pytest
from fastapi import HTTPException

import backend.api.routes.guest as guest


def _request(*, hue=None, sonos=None, automation=None, bar=None, plants=None):
    state = SimpleNamespace(
        hue=hue,
        sonos=sonos,
        automation=automation,
        bar_service=bar,
        plant_service=plants,
    )
    return SimpleNamespace(
        app=SimpleNamespace(state=state),
        client=SimpleNamespace(host="127.0.0.1"),
    )


@pytest.mark.asyncio
async def test_guest_state_projects_only_safe_fields() -> None:
    hue = SimpleNamespace(
        connected=True,
        get_all_lights=AsyncMock(return_value=[{
            "light_id": "1", "name": "Lamp", "on": True, "bri": 120,
            "hue": 2000, "sat": 100, "bridge_secret": "nope",
        }]),
    )
    sonos = SimpleNamespace(
        connected=True,
        get_status=AsyncMock(return_value={
            "state": "PLAYING", "track": "Song", "artist": "Artist",
            "album": "Album", "volume": 18, "mute": False,
            "art_url": "http://192.168.86.50/art.jpg",
        }),
    )
    automation = SimpleNamespace(
        current_mode="social", mode_source="manual", manual_override=True,
        override_source="guest",
    )
    body = await guest.get_guest_state(
        _request(hue=hue, sonos=sonos, automation=automation)
    )

    assert body["mode"] == "social"
    assert body["manual_override"] is True
    assert body["source"] == "guest"
    assert body["lights"] == [{
        "light_id": "1", "name": "Lamp", "on": True, "bri": 120,
        "hue": 2000, "sat": 100,
    }]
    assert body["sonos"]["has_art"] is True
    assert "art_url" not in body["sonos"]
    assert "bridge_secret" not in body["lights"][0]


@pytest.mark.asyncio
@pytest.mark.parametrize("direction,sign", [("up", 1), ("down", -1)])
async def test_guest_volume_never_reverses_or_jumps(monkeypatch, direction, sign):
    sonos = SimpleNamespace(connected=True, get_status=AsyncMock(), set_volume=AsyncMock(return_value=True))
    for current in range(101):
        monkeypatch.setattr(guest, "_last_guest_sonos_at", float("-inf"))
        sonos.get_status.return_value = {"volume": current}
        sonos.set_volume.reset_mock()
        body = await guest.guest_sonos_volume(direction, _request(sonos=sonos))
        allowed = [n for n in range(5, 31) if 0 < (n - current) * sign <= 2]
        expected = (max(allowed) if sign > 0 else min(allowed)) if allowed else current
        assert body["volume"] == expected, (direction, current)
        if allowed:
            sonos.set_volume.assert_awaited_once_with(expected)
        else:
            sonos.set_volume.assert_not_awaited()


@pytest.mark.parametrize("volume", [None, True, -1, 101, "bad"])
async def test_guest_volume_requires_a_reading(monkeypatch, volume):
    monkeypatch.setattr(guest, "_last_guest_sonos_at", float("-inf"))
    sonos = SimpleNamespace(connected=True, get_status=AsyncMock(return_value={"volume": volume}),
                            set_volume=AsyncMock())
    with pytest.raises(HTTPException) as error:
        await guest.guest_sonos_volume("up", _request(sonos=sonos))
    assert error.value.status_code == 502
    sonos.set_volume.assert_not_awaited()


@pytest.mark.asyncio
async def test_guest_kitchen_touches_only_kitchen_pair() -> None:
    hue = SimpleNamespace(
        connected=True,
        breaker_open=False,
        set_light=AsyncMock(return_value=True),
    )
    automation = SimpleNamespace(
        mark_light_manual=MagicMock(),
        persist_manual_light_ownership=AsyncMock(),
    )
    result = await guest.guest_kitchen(
        guest.KitchenRequest(enabled=False, scene="party"),
        _request(hue=hue, automation=automation),
    )

    assert result == {"status": "ok", "enabled": False}
    assert hue.set_light.await_count == 2
    calls = [(call.args[0], call.args[1]) for call in hue.set_light.await_args_list]
    assert calls == [("3", {"on": False}), ("4", {"on": False})]
    assert automation.mark_light_manual.call_count == 2
    assert automation.persist_manual_light_ownership.await_count == 2


@pytest.mark.asyncio
async def test_guest_kitchen_restore_rejects_non_guest_scene() -> None:
    hue = SimpleNamespace(connected=True, breaker_open=False)
    with pytest.raises(Exception) as exc:
        await guest.guest_kitchen(
            guest.KitchenRequest(enabled=True, scene="focus"),
            _request(hue=hue),
        )
    assert getattr(exc.value, "status_code", None) == 400


@pytest.mark.asyncio
async def test_guest_handback_cannot_clear_newer_host_override() -> None:
    automation = SimpleNamespace(
        override_source="api:192.168.86.30",
        clear_override=AsyncMock(),
    )
    with pytest.raises(Exception) as exc:
        await guest.guest_handback(_request(automation=automation))
    assert getattr(exc.value, "status_code", None) == 409
    automation.clear_override.assert_not_awaited()


@pytest.mark.asyncio
async def test_guest_handback_clears_only_guest_owned_override() -> None:
    automation = SimpleNamespace(
        override_source="guest",
        clear_override=AsyncMock(),
    )
    result = await guest.guest_handback(_request(automation=automation))
    assert result == {"status": "ok"}
    automation.clear_override.assert_awaited_once_with(source="guest_handback")


@pytest.mark.asyncio
async def test_guest_invite_refuses_when_public_ingress_is_offline(monkeypatch) -> None:
    monkeypatch.setattr(guest.settings, "GUEST_PUBLIC_URL", "https://guest.example.test")
    calls = []

    async def fake_gateway_call(method, path):
        calls.append((method, path))
        return {"public_url": "https://guest.example.test"}

    monkeypatch.setattr(guest, "_guest_gateway_call", fake_gateway_call)
    monkeypatch.setattr(guest, "_guest_public_reachable", AsyncMock(return_value=False))
    with pytest.raises(Exception) as exc:
        await guest.create_guest_invite()
    assert getattr(exc.value, "status_code", None) == 503
    assert calls == [("GET", "/internal/status")]


@pytest.mark.asyncio
async def test_guest_status_distinguishes_loopback_from_public_readiness(monkeypatch) -> None:
    monkeypatch.setattr(guest.settings, "GUEST_PUBLIC_URL", "https://guest.example.test")
    monkeypatch.setattr(
        guest,
        "_guest_gateway_call",
        AsyncMock(return_value={"public_url": "https://guest.example.test", "active_sessions": 2}),
    )
    monkeypatch.setattr(guest, "_guest_public_reachable", AsyncMock(return_value=False))
    body = await guest.get_guest_access_status()
    assert body["gateway_reachable"] is True
    assert body["public_reachable"] is False
    assert body["guest_app_ready"] is False
    assert body["active_sessions"] == 2


@pytest.mark.asyncio
async def test_guest_vibes_accept_queueable_cloud_favorites(monkeypatch) -> None:
    monkeypatch.setattr(guest, "_resolve_vibe_mapping", AsyncMock(return_value={
        "hype": "It's Lit!",
        "singalong": "2000s Hits Essentials",
        "throwback": "Replay-all-time",
    }))
    sonos = SimpleNamespace(
        connected=True,
        get_favorites=AsyncMock(return_value=[
            {"title": "It's Lit!", "source": "favorite", "uri": "x-rincon-cpcontainer:playlist"},
            {"title": "AJR", "source": "favorite", "uri": "display-only", "playback_supported": False},
        ]),
    )
    body = await guest.list_guest_vibes(_request(sonos=sonos))
    by_name = {item["name"]: item for item in body["vibes"]}
    assert by_name["hype"]["available"] is True
    assert set(by_name) == {"hype", "singalong", "throwback"}


@pytest.mark.asyncio
async def test_guest_vibe_rejects_nonqueueable_cloud_favorite_before_play(monkeypatch) -> None:
    monkeypatch.setattr(guest, "_last_guest_vibe_at", 0.0)
    monkeypatch.setattr(guest, "_resolve_vibe_mapping", AsyncMock(return_value={
        "hype": "AJR",
        "singalong": "2000s Hits Essentials",
        "throwback": "Replay-all-time",
    }))
    sonos = SimpleNamespace(
        connected=True,
        get_favorites=AsyncMock(return_value=[{"title": "AJR", "source": "favorite", "uri": "display-only", "playback_supported": False}]),
        play_favorite=AsyncMock(return_value=True),
    )
    with pytest.raises(Exception) as exc:
        await guest.activate_guest_vibe("hype", _request(sonos=sonos))
    assert getattr(exc.value, "status_code", None) == 409
    assert "does not expose a queueable Sonos resource" in getattr(exc.value, "detail", "")
    sonos.play_favorite.assert_not_awaited()


@pytest.mark.asyncio
async def test_guest_vibe_plays_queueable_cloud_favorite(monkeypatch) -> None:
    monkeypatch.setattr(guest, "_last_guest_vibe_at", 0.0)
    monkeypatch.setattr(guest, "_resolve_vibe_mapping", AsyncMock(return_value={
        "hype": "It's Lit!",
        "singalong": "2000s Hits Essentials",
        "throwback": "Replay-all-time",
    }))
    sonos = SimpleNamespace(
        connected=True,
        get_favorites=AsyncMock(return_value=[
            {"title": "It's Lit!", "source": "favorite", "uri": "x-rincon-cpcontainer:playlist"}
        ]),
        play_favorite=AsyncMock(return_value=True),
    )
    automation = SimpleNamespace(set_manual_override=AsyncMock(return_value=False))
    body = await guest.activate_guest_vibe("hype", _request(sonos=sonos, automation=automation))
    assert body["status"] == "partial" and body["hold_applied"] is False
    assert body["playlist"] == "It's Lit!"
    sonos.play_favorite.assert_awaited_once_with("It's Lit!")
    automation.set_manual_override.assert_awaited_once_with("social", source="guest")


@pytest.mark.asyncio
async def test_guest_vibe_plays_saved_sonos_playlist(monkeypatch) -> None:
    monkeypatch.setattr(guest, "_last_guest_vibe_at", 0.0)
    monkeypatch.setattr(guest, "_resolve_vibe_mapping", AsyncMock(return_value={
        "hype": "It's Lit!",
        "singalong": "2000s Hits Essentials",
        "throwback": "Chill 2",
    }))
    sonos = SimpleNamespace(
        connected=True,
        get_favorites=AsyncMock(return_value=[{"title": "Chill 2", "source": "playlist"}]),
        play_favorite=AsyncMock(return_value=True),
    )
    automation = SimpleNamespace(set_manual_override=AsyncMock(return_value=True))
    body = await guest.activate_guest_vibe("throwback", _request(sonos=sonos, automation=automation))
    assert body["status"] == "ok" and body["hold_applied"] is True
    assert body["playlist"] == "Chill 2"
    sonos.play_favorite.assert_awaited_once_with("Chill 2")
    automation.set_manual_override.assert_awaited_once_with("social", source="guest")


@pytest.mark.parametrize("action,value", [
    (guest.step_guest_brightness, 1),
    (guest.adjust_guest_brightness, "up"),
])
@pytest.mark.parametrize("writes", [[True, False, True], [False, False, False], [True, True, True]])
async def test_guest_brightness_claims_only_acknowledged_lights(monkeypatch, action, value, writes):
    monkeypatch.setattr(guest, "_last_guest_brightness_at", float("-inf"))
    lights = [{"light_id": str(i), "on": True, "bri": 100} for i in range(3)]
    hue = SimpleNamespace(
        connected=True, breaker_open=False, get_all_lights=AsyncMock(return_value=lights),
        set_light=AsyncMock(side_effect=writes),
    )
    automation = SimpleNamespace(
        current_mode="social", _mode_brightness={}, mark_light_manual=MagicMock(),
        persist_manual_light_ownership=AsyncMock(),
    )
    request = _request(hue=hue, automation=automation)
    accepted = [str(i) for i, ok in enumerate(writes) if ok]
    if not accepted:
        with pytest.raises(HTTPException) as error:
            await action(value, request)
        assert error.value.status_code == 502
    else:
        body = await action(value, request)
        assert body["updated"] == [{"id": light, "bri": 120} for light in accepted]
        assert body["failed"] == [str(i) for i, ok in enumerate(writes) if not ok]
        assert body["status"] == ("ok" if all(writes) else "partial")
    assert hue.set_light.await_count == len(writes)
    assert automation.mark_light_manual.call_args_list == [call(light) for light in accepted]
    assert automation.persist_manual_light_ownership.await_count == len(accepted)


@pytest.mark.parametrize("refusal", [False, RuntimeError("unknown outcome")])
async def test_scene_succeeds_without_a_confirmed_guest_hold(monkeypatch, refusal):
    monkeypatch.setattr(guest, "_last_guest_scene_at", float("-inf"))
    activate = AsyncMock(return_value=True)
    monkeypatch.setattr(guest, "_activate_scene_safely", activate)
    monkeypatch.setattr(guest, "asyncio", SimpleNamespace(sleep=AsyncMock()))
    hue = SimpleNamespace(connected=True, breaker_open=False, get_all_lights=AsyncMock(return_value=[]))
    hold = AsyncMock(side_effect=[refusal])
    request = _request(hue=hue, automation=SimpleNamespace(set_manual_override=hold))
    request.app.state.ws_manager = AsyncMock()
    result = await guest.activate_guest_scene("party", request)
    assert result["status"] == "partial"
    assert result["hold_applied"] is (False if refusal is False else None)
    assert result["scene"] == guest.SCENE_PRESETS["house_party"]["display_name"]
    activate.assert_awaited_once()
    hold.assert_awaited_once_with("social", source="guest")


async def test_brighter_never_dims_a_light_already_over_the_ceiling(monkeypatch):
    monkeypatch.setattr(guest, "_last_guest_brightness_at", float("-inf"))
    hue = SimpleNamespace(
        connected=True, breaker_open=False, set_light=AsyncMock(return_value=True),
        get_all_lights=AsyncMock(return_value=[{"light_id": "2", "on": True, "bri": 178}]),
    )
    automation = SimpleNamespace(current_mode="social", _mode_brightness={"social": 0.5})
    result = await guest.step_guest_brightness(2, _request(hue=hue, automation=automation))
    assert result["ceiling"] == 127
    assert result["updated"] == []
    hue.set_light.assert_not_awaited()


@pytest.mark.parametrize("direction", ["up", "down"])
async def test_missing_brightness_cannot_move_a_light_or_claim_ownership(monkeypatch, direction):
    monkeypatch.setattr(guest, "_last_guest_brightness_at", float("-inf"))
    invalid = [{}, {"bri": 0}, {"bri": None}, {"bri": False}, {"bri": 255}]
    lights = [{"light_id": str(i), "on": True, **row} for i, row in enumerate(invalid)]
    hue = SimpleNamespace(connected=True, breaker_open=False, set_light=AsyncMock(),
                          get_all_lights=AsyncMock(return_value=lights))
    automation = SimpleNamespace(current_mode="social", _mode_brightness={}, mark_light_manual=MagicMock())
    result = await guest.adjust_guest_brightness(direction, _request(hue=hue, automation=automation))
    assert result["updated"] == []
    hue.set_light.assert_not_awaited()
    automation.mark_light_manual.assert_not_called()
