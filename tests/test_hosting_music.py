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


@pytest.mark.asyncio
async def test_household_browser_reads_without_origin(monkeypatch):
    from starlette.requests import Request
    from starlette.responses import HTMLResponse
    from backend import main
    from backend.api import owner_session
    from backend.api.routes import music as routes

    monkeypatch.setattr(owner_session.settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS", "https://home.test")
    monkeypatch.setattr(owner_session, "_valid_token", lambda value: value == "fixture")

    def request(path, method="GET"):
        return Request({"type": "http", "method": method, "scheme": "https", "path": path,
                        "headers": [(b"host", b"home.test"), (b"sec-fetch-site", b"same-origin"),
                                    (b"cookie", b"homehub_owner=fixture")]})

    for path in ("/api/music/hosting", "/api/music/hosting/live"):
        route = next(r for r in routes.router.routes if r.path == path)
        await route.dependencies[0].dependency(request(path))
    from fastapi import HTTPException

    for extra in ([(b"x-tunnel-origin", b"cloudflare")], [(b"origin", b"https://other.test")], []):
        denied = request("/api/music/hosting/live")
        if not extra:
            denied.scope["headers"].pop()  # missing owner cookie
        denied.scope["headers"].extend(extra)
        with pytest.raises(HTTPException) as result:
            await routes._require_hosting_read(denied)
        assert result.value.status_code == 401
    assert routes._listening_owner_scope(request("/api/music/hosting/lift", "POST")) is None
    response = await main.security_headers_middleware(
        request("/quiet-atlas/household"), AsyncMock(return_value=HTMLResponse("fixture"))
    )
    assert "microphone=(self)" in response.headers["Permissions-Policy"]


@pytest.mark.asyncio
async def test_suggests_only_a_matching_social_favorite():
    from backend.api.routes.music import hosting_music
    state = room()
    state.music_mapper = NS(mapping={"social": [{"auto_play": True, "favorite_title": "Garden"}]})
    request = NS(app=NS(state=state))
    result = await hosting_music(request, NS(headers={}))
    assert result["suggested"] == result["favorites"][0]["identity"]
    state.music_mapper.mapping["social"][0]["auto_play"] = False
    assert (await hosting_music(request, NS(headers={})))["suggested"] is None


@pytest.mark.asyncio
async def test_host_hold_explains_ambient_ownership_only_to_authorized_owner():
    state = room()
    state.ambient_sound.get_state = lambda: {"sonos_ambient_active": True}
    for authorized, reason in [(False, "room_unavailable"), (True, "ambient_playback_owned")]:
        assert await music.play_for_host(state, "fixture", "Garden", lambda: authorized) == {
            "status": "suppressed", "reason": reason,
        }
    state.sonos.get_favorites.assert_not_awaited()
