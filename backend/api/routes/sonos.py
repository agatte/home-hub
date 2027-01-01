"""
Sonos speaker control endpoints — playback, volume, TTS, favorites, music mapping.
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from backend.api._guards import _check_sonos_available
from backend.api.auth import require_api_key, require_direct_owner, require_owner_or_explicit_key, source_from_request
from backend.api.schemas.sonos import SonosStatus, TTSRequest, VolumeRequest
from backend.rate_limit import limiter
from backend.services.audio_ownership import (
    MANUAL_QUEUE_DIMENSIONS,
    MANUAL_TRANSPORT_DIMENSIONS,
    MANUAL_VOLUME_DIMENSIONS,
)
from backend.services.music_learning_provenance import (
    OwnedMusicLearningSession,
    capture_owned_music_session,
)

router = APIRouter(prefix="/api/sonos", tags=["sonos"])


async def _log_manual_sonos(
    request: Request,
    event_type: str,
    favorite_title: Optional[str] = None,
    volume: Optional[int] = None,
    session: OwnedMusicLearningSession | None = None,
) -> None:
    """Fire-and-forget manual Sonos event logger."""
    event_logger = getattr(request.app.state, "event_logger", None)
    automation = getattr(request.app.state, "automation", None)
    if event_logger:
        mode = automation.current_mode if automation else None
        await event_logger.log_sonos_event(
            event_type=event_type,
            favorite_title=favorite_title,
            mode_at_time=mode,
            volume=volume,
            triggered_by=source_from_request(request, fallback="manual"),
            session_id=session.session_id if session is not None else None,
            ownership_lease_id=(
                session.ownership_lease_id if session is not None else None
            ),
        )


async def _run_manual_sonos(
    request: Request,
    dimensions,
    *,
    reason: str,
    operation,
    intent_revision: int | None = None,
):
    """Serialize manual intent and its Sonos operation against automation."""
    ownership = getattr(request.app.state, "audio_ownership", None)
    if ownership is None:
        return await operation()
    return await ownership.run_manual(
        dimensions,
        source=source_from_request(request, fallback="manual"),
        reason=reason,
        operation=operation,
        **({"intent_revision": intent_revision} if intent_revision is not None else {}),
    )


@router.get("/status", response_model=SonosStatus)
async def get_sonos_status(request: Request) -> dict:
    """Get current Sonos playback status (track, artist, volume, etc.)."""
    sonos = request.app.state.sonos
    _check_sonos_available(sonos)
    return await sonos.get_status()


@router.get("/ownership")
async def get_sonos_ownership(request: Request) -> dict:
    """Expose HomeHub's current audio leases for diagnostics."""
    ownership = getattr(request.app.state, "audio_ownership", None)
    if ownership is None:
        return {"enabled": False, "leases": []}
    return {"enabled": True, **(await ownership.snapshot())}


class TrackSeek(BaseModel):
    track: str = Field(min_length=1, max_length=1024)
    artist: str = Field(max_length=1024)
    album: str = Field(max_length=1024)
    duration: int = Field(strict=True, gt=0, lt=360000)
    position: int = Field(strict=True, ge=0, lt=360000)


@router.post("/seek", dependencies=[Depends(require_direct_owner)])
async def seek_track(body: TrackSeek, request: Request) -> dict:
    """Move within the displayed track without changing the queue or starting playback."""
    if body.position >= body.duration:
        raise HTTPException(422, "Position outside track")
    sonos = request.app.state.sonos
    _check_sonos_available(sonos)
    result = await _run_manual_sonos(
        request, MANUAL_TRANSPORT_DIMENSIONS, reason="manual_seek",
        operation=lambda: sonos.seek_current(**body.model_dump()),
    )
    return {"status": result or "unconfirmed"}


@router.post("/play", dependencies=[Depends(require_api_key)])
async def sonos_play(request: Request) -> dict:
    """Resume Sonos playback."""
    sonos = request.app.state.sonos
    _check_sonos_available(sonos)
    success = await _run_manual_sonos(
        request,
        MANUAL_TRANSPORT_DIMENSIONS,
        reason="manual_play",
        operation=sonos.play,
    )
    if success:
        await _log_manual_sonos(request, "play")
    return {"status": "ok" if success else "error"}


@router.post("/smart-play", dependencies=[Depends(require_api_key)])
async def sonos_smart_play(request: Request) -> dict:
    """Resume playback, or start a favorite if nothing is queued.

    Tries resume first. If Sonos is stopped with no track loaded,
    plays the first available favorite with a valid URI. The Alexa
    Custom Skill uses this path for PlayMusicIntent.
    """
    sonos = request.app.state.sonos
    _check_sonos_available(sonos)
    async def _manual_smart_play() -> dict:
        # Keep the read/decision/write transaction under the manual boundary.
        status = await sonos.get_status()
        if status.get("track"):
            if await sonos.play():
                return {"status": "ok", "action": "resumed"}

        favorites = await sonos.get_favorites()
        for fav in favorites:
            if fav.get("uri") and await sonos.play_favorite(fav["title"]):
                return {
                    "status": "ok",
                    "action": "favorite",
                    "title": fav["title"],
                }
        return {
            "status": "error",
            "detail": "No track queued and no playable favorites",
        }

    result = await _run_manual_sonos(
        request,
        MANUAL_QUEUE_DIMENSIONS,
        reason="manual_smart_play",
        operation=_manual_smart_play,
    )
    if result.get("status") == "ok":
        await _log_manual_sonos(request, "play")
    return result


@router.post("/pause", dependencies=[Depends(require_api_key)])
async def sonos_pause(request: Request) -> dict:
    """Pause Sonos playback."""
    sonos = request.app.state.sonos
    _check_sonos_available(sonos)
    success = await _run_manual_sonos(
        request,
        MANUAL_TRANSPORT_DIMENSIONS,
        reason="manual_pause",
        operation=sonos.pause,
    )
    if success:
        await _log_manual_sonos(request, "pause")
    return {"status": "ok" if success else "error"}


@router.post("/next", dependencies=[Depends(require_api_key)])
async def sonos_next(request: Request) -> dict:
    """Skip to next track."""
    sonos = request.app.state.sonos
    _check_sonos_available(sonos)
    ownership = getattr(request.app.state, "audio_ownership", None)
    intent_revision = (
        ownership.record_manual_intent(MANUAL_TRANSPORT_DIMENSIONS)
        if ownership is not None else None
    )
    session = await capture_owned_music_session(
        getattr(request.app.state, "audio_ownership", None)
    )
    success = await _run_manual_sonos(
        request,
        MANUAL_TRANSPORT_DIMENSIONS,
        reason="manual_next",
        intent_revision=intent_revision,
        operation=sonos.next_track,
    )
    if success:
        await _log_manual_sonos(
            request,
            "skip",
            favorite_title=(
                session.favorite_title if session is not None else None
            ),
            session=session,
        )
    return {"status": "ok" if success else "error"}


@router.post("/previous", dependencies=[Depends(require_api_key)])
async def sonos_previous(request: Request) -> dict:
    """Go to previous track."""
    sonos = request.app.state.sonos
    _check_sonos_available(sonos)
    ownership = getattr(request.app.state, "audio_ownership", None)
    intent_revision = (
        ownership.record_manual_intent(MANUAL_TRANSPORT_DIMENSIONS)
        if ownership is not None else None
    )
    session = await capture_owned_music_session(
        getattr(request.app.state, "audio_ownership", None)
    )
    success = await _run_manual_sonos(
        request,
        MANUAL_TRANSPORT_DIMENSIONS,
        reason="manual_previous",
        intent_revision=intent_revision,
        operation=sonos.previous_track,
    )
    if success:
        await _log_manual_sonos(
            request,
            "skip",
            favorite_title=(
                session.favorite_title if session is not None else None
            ),
            session=session,
        )
    return {"status": "ok" if success else "error"}


@router.post("/volume", dependencies=[Depends(require_api_key)])
async def set_sonos_volume(body: VolumeRequest, request: Request) -> dict:
    """Set Sonos volume (0-100)."""
    sonos = request.app.state.sonos
    _check_sonos_available(sonos)
    success = await _run_manual_sonos(
        request,
        MANUAL_VOLUME_DIMENSIONS,
        reason="manual_volume",
        operation=lambda: sonos.set_volume(body.volume),
    )
    if success:
        await _log_manual_sonos(request, "volume", volume=body.volume)
    return {"status": "ok" if success else "error", "volume": body.volume}


# ±5 per tap matches voice ergonomics — Sonos remote default of 2 is too
# small for "louder" / "quieter" to feel responsive, but anything bigger
# than 5 jumps too aggressively in a quiet room.
_VOLUME_STEP = 5


@router.post("/volume/{direction}", dependencies=[Depends(require_api_key)])
async def adjust_sonos_volume(direction: str, request: Request) -> dict:
    """Bump Sonos volume ±5, clamped to [0, 100].

    Owner-facing relative companion to `POST /volume`. Used by the Alexa
    skill ("louder" / "quieter").
    """
    if direction not in {"up", "down"}:
        raise HTTPException(status_code=400, detail="Direction must be 'up' or 'down'")

    sonos = request.app.state.sonos
    _check_sonos_available(sonos)

    async def _manual_volume_step() -> tuple[bool, int]:
        status = await sonos.get_status()
        _check_sonos_available(sonos)
        # A failed poll can return an error envelope while discovery still says connected.
        current = status.get("volume") if isinstance(status, dict) else None
        if (
            type(current) is not int or not 0 <= current <= 100
            or status.get("error")
            or status.get("state") not in (
                "PLAYING", "PAUSED_PLAYBACK", "STOPPED", "NO_MEDIA_PRESENT",
                "TRANSITIONING", "ZPSTR_BUFFERING",
            )
        ):
            raise HTTPException(status_code=503, detail="Sonos volume unavailable")
        sign = 1 if direction == "up" else -1
        target = max(0, min(100, current + sign * _VOLUME_STEP))
        if target == current:
            return True, current
        return await sonos.set_volume(target), target

    success, new_volume = await _run_manual_sonos(
        request,
        MANUAL_VOLUME_DIMENSIONS,
        reason="manual_volume_step",
        operation=_manual_volume_step,
    )
    if success:
        await _log_manual_sonos(request, "volume", volume=new_volume)
    return {
        "status": "ok" if success else "error",
        "volume": new_volume,
        "direction": direction,
    }


@router.post("/tts", dependencies=[Depends(require_owner_or_explicit_key)])
@limiter.limit("10/minute")
async def speak_text(body: TTSRequest, request: Request) -> dict:
    """
    Generate TTS audio and play it on the Sonos speaker.

    Implements duck-and-resume: if music is playing, it will pause,
    speak, then resume where it left off.
    """
    tts = request.app.state.tts
    sonos = request.app.state.sonos
    _check_sonos_available(sonos)

    success = await tts.speak(
        text=body.text,
        volume=body.volume,
        manual_source=source_from_request(request, fallback="manual"),
        manual_reason="manual_tts",
    )
    return {
        "status": "ok" if success else "error",
        "text": body.text,
    }


# ------------------------------------------------------------------
# Favorites & music mapping
# ------------------------------------------------------------------

class MusicMappingEntry(BaseModel):
    """A single mode-to-playlist mapping."""

    mode: str = Field(..., description="Activity mode name")
    favorite_title: str = Field(..., description="Sonos favorite name")
    auto_play: bool = Field(default=False, description="Auto-play on mode change")


@router.get("/favorites")
async def get_favorites(request: Request) -> dict:
    """List all Sonos favorites (playlists, stations, etc.)."""
    sonos = request.app.state.sonos
    _check_sonos_available(sonos)

    favorites = await sonos.get_favorites()
    return {"favorites": favorites}


@router.post("/favorites/refresh", dependencies=[Depends(require_owner_or_explicit_key)])
async def refresh_favorites(request: Request) -> dict:
    """Clear the favorites cache so the next fetch picks up new additions."""
    sonos = request.app.state.sonos
    _check_sonos_available(sonos)

    sonos.invalidate_favorites_cache()
    favorites = await sonos.get_favorites()
    return {"status": "ok", "favorites": favorites}


@router.post("/favorites/{title}/play", dependencies=[Depends(require_owner_or_explicit_key)])
async def play_favorite(title: str, request: Request) -> dict:
    """Play a Sonos favorite by title."""
    sonos = request.app.state.sonos
    _check_sonos_available(sonos)
    success = await _run_manual_sonos(
        request,
        MANUAL_QUEUE_DIMENSIONS,
        reason="manual_favorite_play",
        operation=lambda: sonos.play_favorite(title),
    )
    if not success:
        raise HTTPException(
            status_code=404,
            detail=f"Favorite '{title}' not found or playback failed",
        )
    await _log_manual_sonos(request, "play", favorite_title=title)
    return {"status": "ok", "playing": title}


@router.get("/music-map")
async def get_music_map(request: Request) -> dict:
    """Get the current mode-to-playlist mapping."""
    mapper = getattr(request.app.state, "music_mapper", None)
    if not mapper:
        return {"mapping": {}}
    return {"mapping": mapper.mapping}


@router.put("/music-map", dependencies=[Depends(require_api_key)])
async def update_music_map(entry: MusicMappingEntry, request: Request) -> dict:
    """Update a single mode-to-playlist mapping."""
    mapper = getattr(request.app.state, "music_mapper", None)
    if not mapper:
        raise HTTPException(status_code=503, detail="Music mapper not initialized")

    await mapper.add_mapping(entry.mode, entry.favorite_title, auto_play=entry.auto_play)
    return {"status": "ok", "mapping": mapper.mapping}
