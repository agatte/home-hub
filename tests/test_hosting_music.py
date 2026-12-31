"""Synthetic speaker and owner transactions only."""
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest

from backend.services import hosting_music as music


def room():
    async def run(_, **kwargs):
        assert kwargs["protect_interruptions"] and kwargs["admission_guard"]()
        return await kwargs["operation"]()
    authority = NS(run_manual=run, selected_manual_epoch=lambda: {},
                   record_manual_intent=lambda _: 1, capture_selected_manual_intent=lambda: 1,
                   opportunistic_is_current=lambda _: True)
    return NS(
        audio_ownership=authority, bootstrap_ready=True,
        automation=NS(current_mode="social", house_state="home", is_dnd_active=lambda: False,
                      _get_time_period=lambda: "night"),
        music_assisted_playback=NS(_lifecycle_state=lambda: {}), away_manager=NS(away=False),
        tts=NS(is_speaking=False), ambient_sound=NS(get_state=lambda: {}),
        bar_service=NS(guest_menu=AsyncMock(return_value={"active": True, "last_call": False, "session_id": 3})),
        sonos=NS(connected=True, breaker_open=False, get_favorites=AsyncMock(return_value=[
            {"title": "Garden", "source": "favorite", "uri": "fixture:music"}
        ]), get_playback_ownership_evidence=AsyncMock(return_value={
            "volume": 17, "mute": False, "transport_state": "PLAYING",
        }), set_volume_if_playback_unchanged=AsyncMock(return_value=True)),
    )


@pytest.mark.asyncio
async def test_favorite_exact_owner_and_failure(monkeypatch):
    state = room()
    item, = await music.SonosFavoritesCatalog(state.sonos).search(None)
    execute = AsyncMock(return_value=(NS(status="indeterminate", reason="manual_append_unverified"), None))
    monkeypatch.setattr(music, "execute_selected_manual", execute)
    for name, allowed in [("Garden", False), ("Other", True)]:
        assert (await music.play_for_host(state, item.provider_id, name, lambda: allowed))["status"] == "suppressed"
    execute.assert_not_called()
    result = await music.play_for_host(state, item.provider_id, "Garden", lambda: True)
    assert result["reason"] == "manual_append_unverified"
    execute.assert_awaited_once()
    assert execute.await_args.kwargs["ceiling"]() == 18
    assert execute.await_args.args[1].candidates[0].provider_id == item.provider_id


@pytest.mark.asyncio
async def test_room_level_bounds():
    state = room()
    for blocked in ("mute", "last_call", "away", "dnd", "manual", "closed"):
        state = room()
        if blocked == "mute":
            state.sonos.get_playback_ownership_evidence.return_value["mute"] = True
        elif blocked == "last_call":
            state.bar_service.guest_menu.return_value["last_call"] = True
        elif blocked == "away":
            state.away_manager.away = True
        elif blocked == "dnd":
            state.automation.is_dnd_active = lambda: True
        elif blocked == "manual":
            state.sonos.get_playback_ownership_evidence.return_value["volume"] = 16
        else:
            state.bar_service.guest_menu.return_value["active"] = False
        assert (await music.lift_for_host(state, 3, 17, lambda: True))["status"] == "suppressed"
        state.sonos.set_volume_if_playback_unchanged.assert_not_called()
    state = room()
    assert (await music.lift_for_host(state, 3, 17, lambda: True)) == {"status": "adjusted", "volume": 18}


@pytest.mark.asyncio
@pytest.mark.parametrize("scheme,path,owner,tunnel,enabled", [
    ("https", "/quiet-atlas/household", True, False, True),
    ("https", "/quiet-atlas/household", False, False, False),
    ("https", "/quiet-atlas/household", True, True, False),
    ("http", "/quiet-atlas/household", True, False, False),
    ("https", "/guest/bar", True, False, False),
])
async def test_mic_document_scope(monkeypatch, scheme, path, owner, tunnel, enabled):
    from starlette.responses import HTMLResponse
    from backend import main

    monkeypatch.setattr(main, "valid_session", lambda _: owner)
    request = NS(method="GET", url=NS(scheme=scheme, path=path, hostname="localhost"),
                 headers={main.TUNNEL_ORIGIN_HEADER: "cloudflare"} if tunnel else {})
    response = await main.security_headers_middleware(request, AsyncMock(return_value=HTMLResponse("fixture")))
    assert ("microphone=(self)" in response.headers["Permissions-Policy"]) is enabled


@pytest.mark.asyncio
async def test_owner_only_controls():
    from fastapi import HTTPException
    from backend.api.routes.music import _require_listening_owner

    with pytest.raises(HTTPException) as denied:
        await _require_listening_owner(NS(headers={"X-Tunnel-Origin": "cloudflare"}))
    assert denied.value.status_code == 401
