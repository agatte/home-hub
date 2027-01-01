"""
Game Day routes — read-only state queries + a test endpoint for tuning.

Spec: docs/GAMEDAY_SPEC.md §4.3.

GET endpoints are unauthenticated (read-only, kiosk + LAN polling).
The POST test endpoint requires the API key the same way every write
endpoint does (auth bypass for localhost / RFC1918 / trusted-LAN).
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from backend.api.auth import require_api_key, require_localhost
from backend.services.gameday_service import GameDayService, gameday_state_payload
from backend.services.gameday_viewer_sync import (
    GAMEDAY_VIEWER_SYNC_SETTING_KEY,
    MAX_ABS_PROGRAM_TIME_OFFSET_SECONDS,
    GameDayViewerSync,
)
from backend.services.pregame_audio_policy import VALID_TIERS


class TestPregameRequest(BaseModel):
    """Body for POST /api/gameday/test/pregame (GAMEDAY_SPEC §10.6)."""
    opponent: str = Field(..., min_length=1, max_length=80)
    stakes_tier: str = Field("standard", description="Stakes tier override for the audio policy")


class ViewerClockReport(BaseModel):
    service: str = Field(..., min_length=1, max_length=40)
    player: str = Field(..., min_length=1, max_length=40)
    playback_status: Literal["Playing", "Paused", "Stopped"]
    media_timestamp: float = Field(..., gt=0)
    observed_at: datetime
    method: str = Field("mpris", max_length=40)


class ViewerSyncToggleRequest(BaseModel):
    enabled: bool


class ViewerSyncProgramOffsetRequest(BaseModel):
    seconds: float = Field(
        ...,
        ge=-MAX_ABS_PROGRAM_TIME_OFFSET_SECONDS,
        le=MAX_ABS_PROGRAM_TIME_OFFSET_SECONDS,
    )


logger = logging.getLogger("home_hub.api.gameday")

router = APIRouter(prefix="/api/gameday", tags=["gameday"])


_VALID_TEST_EVENTS = {
    "touchdown", "field_goal", "kickoff", "end_of_game_win", "end_of_game_loss",
    # Slice C+ score-type coverage (2026-05-15):
    "safety", "extra_point_good", "two_point_conv", "defensive_td", "return_td",
    # Phase 2 WPA momentum lane:
    "momentum",
}

# Map play-style test names to the PlayType enum values GameDayService accepts.
# End-of-game tests are handled separately because real final choreography is
# driven by a GameDayStateTransition, not a PlayEvent.
_TEST_EVENT_TO_PLAY_TYPE: dict[
    str,
    Literal[
        "touchdown", "field_goal", "kickoff",
        "safety", "extra_point_good", "two_point_conv", "defensive_td", "return_td",
        "momentum", "other",
    ],
] = {
    "touchdown": "touchdown",
    "field_goal": "field_goal",
    "kickoff": "kickoff",
    "safety": "safety",
    "extra_point_good": "extra_point_good",
    "two_point_conv": "two_point_conv",
    "defensive_td": "defensive_td",
    "return_td": "return_td",
    "momentum": "momentum",
}


def _service(request: Request) -> GameDayService:
    svc = getattr(request.app.state, "gameday", None)
    if svc is None:
        raise HTTPException(503, "GameDayService not initialized")
    return svc


def _viewer_sync(request: Request) -> GameDayViewerSync:
    svc = getattr(request.app.state, "gameday_viewer_sync", None)
    if svc is None:
        raise HTTPException(503, "GameDayViewerSync not initialized")
    return svc


@router.get("/state")
async def get_state(request: Request) -> dict[str, Any]:
    """Return the current Colts game snapshot or `{"status": "no-game"}`."""
    svc = _service(request)
    state = svc.current_state()
    if state is None:
        return {"status": "no-game"}
    return gameday_state_payload(state)


@router.get("/schedule")
async def get_schedule(request: Request) -> list[dict[str, Any]]:
    """Return the next 5 scheduled / in-progress Colts games."""
    svc = _service(request)
    return await svc.get_upcoming_schedule(limit=5)


@router.get("/viewer-sync")
async def get_viewer_sync(request: Request) -> dict[str, Any]:
    sync = _viewer_sync(request)
    booth = getattr(sync, "booth", None)
    return {**sync.snapshot(), "commentary_enabled": booth is not None,
            "commentary_voice_enabled": booth is not None and booth.voice_enabled,
            "commentary": booth.snapshot() if booth is not None else None}


@router.post("/viewer-clock", dependencies=[Depends(require_api_key)])
async def report_viewer_clock(body: ViewerClockReport, request: Request) -> dict[str, Any]:
    await require_localhost(request)
    if body.method.lower() != "mpris":
        raise HTTPException(400, "Only MPRIS viewer clocks are supported")
    return await _viewer_sync(request).record_sample(
        service=body.service, player=body.player,
        playback_status=body.playback_status, media_timestamp=body.media_timestamp,
        observed_at=body.observed_at,
    )


@router.post("/viewer-sync/enabled", dependencies=[Depends(require_api_key)])
async def set_viewer_sync_enabled(
    body: ViewerSyncToggleRequest, request: Request,
) -> dict[str, Any]:
    await _viewer_sync(request).set_enabled(body.enabled)
    return _viewer_sync(request).snapshot()


@router.post(
    "/viewer-sync/program-offset",
    dependencies=[Depends(require_api_key)],
)
async def set_viewer_sync_program_offset(
    body: ViewerSyncProgramOffsetRequest,
    request: Request,
) -> dict[str, Any]:
    sync = _viewer_sync(request)
    await sync.set_program_time_offset_seconds(body.seconds)

    # Persist only this Hulu/Chromium clock-domain calibration. Canonical ESPN
    # timestamps remain untouched and lower-latency/non-Hulu paths never read it.
    from backend.api.routes.routines import load_setting, save_setting

    config = await load_setting(GAMEDAY_VIEWER_SYNC_SETTING_KEY) or {}
    config["hulu_program_time_offset_seconds"] = (
        sync.program_time_offset_seconds
    )
    await save_setting(GAMEDAY_VIEWER_SYNC_SETTING_KEY, config)
    return sync.snapshot()


# IMPORTANT — /test/pregame MUST be registered BEFORE /test/{event}. FastAPI
# resolves routes in registration order; the wildcard {event} swallows
# `pregame` first and returns 400 before the dedicated handler runs.
# Caught by deploy-verifier 2026-05-15 on first ship.
@router.post("/test/pregame", dependencies=[Depends(require_api_key)])
async def test_pregame(body: TestPregameRequest, request: Request) -> dict[str, Any]:
    """Synthetic T-60 pregameday fire (GAMEDAY_SPEC §10.6).

    Flips automation to pregameday for 30 seconds, dispatches the audio
    policy with the supplied stakes_tier (TTS + optional Sonos hype),
    then auto-clears.
    """
    if body.stakes_tier not in VALID_TIERS:
        raise HTTPException(
            400,
            f"Unknown stakes_tier: {body.stakes_tier}. "
            f"Valid: {sorted(VALID_TIERS)}",
        )
    svc = _service(request)
    result = await svc.trigger_synthetic_pregame(
        opponent=body.opponent,
        stakes_tier=body.stakes_tier,
    )
    if result.get("status") != "ok":
        return result

    # Audio dispatch — short-circuits the stakes ladder via tier_override path.
    # Suppressions still apply (sleeping/DND) — the test endpoint inherits
    # apartment-context silence the same way a real game would.
    music_mapper = getattr(request.app.state, "music_mapper", None)
    automation = getattr(request.app.state, "automation", None)
    if music_mapper is not None:
        from backend.services.pregame_audio_policy import decision_for_tier
        sleeping = automation is not None and automation.current_mode == "sleeping"
        dnd = automation is not None and automation.is_dnd_active()
        decision = decision_for_tier(
            tier=body.stakes_tier,
            opponent=body.opponent,
            sleeping_mode=sleeping,
            dnd_active=dnd,
        )
        # Fire-and-forget — caller doesn't wait for TTS/Sonos to finish.
        import asyncio
        asyncio.create_task(
            music_mapper.dispatch_pregame_audio(decision, synthetic=True)
        )
        result["audio"] = {
            "tier": decision.tier,
            "tts_queued": bool(decision.tts_line),
            "sonos_hype_queued": decision.sonos_hype_play,
        }
    return result


@router.post("/test/{event}", dependencies=[Depends(require_api_key)])
async def test_event(event: str, request: Request) -> dict[str, Any]:
    """Fire a synthetic PlayEvent through the play-event subscribers.

    Used to tune CelebrationOrchestrator sequences without waiting for a
    real game. Until Slice B subscribes, no listeners — this just logs and
    returns ok. Auth-gated like all other write endpoints (localhost +
    RFC1918 LAN bypass).
    """
    if event not in _VALID_TEST_EVENTS:
        raise HTTPException(
            400,
            f"Unknown event: {event}. Valid: {sorted(_VALID_TEST_EVENTS)}",
        )
    svc = _service(request)
    if event in {"end_of_game_win", "end_of_game_loss"}:
        fired = await svc.trigger_synthetic_final(won=event == "end_of_game_win")
        return {"status": "ok", "event": event, "fired": fired}

    play_type = _TEST_EVENT_TO_PLAY_TYPE[event]
    play = await svc.trigger_synthetic_play(play_type)
    return {
        "status": "ok",
        "event": event,
        "fired": {
            "play_type": play.play_type,
            "description": play.description,
        },
    }
