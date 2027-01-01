"""
Music discovery and mode-playlist mapping endpoints.
"""
import hashlib
import logging
from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from backend.api.auth import require_api_key, require_api_key_strict
from backend.api.auth import TUNNEL_ORIGIN_HEADER, require_localhost
from backend.api.owner_session import COOKIE, valid_same_origin_owner_read, valid_session
from backend.api.schemas.music import ModePlaylistAdd, ModePlaylistEntry
from backend.config import DATA_DIR
from backend.rate_limit import limiter
from backend.services.music_curator import MusicCuratorError
from backend.services.music_requests import MusicRequest
from backend.services.music_mapper import SUPPORTED_MODES, VALID_VIBES

router = APIRouter(prefix="/api/music", tags=["music"])
logger = logging.getLogger("home_hub.music_routes")


@router.get("/lastfm-shadow/status", dependencies=[
    Depends(require_api_key_strict), Depends(require_localhost),
])
async def lastfm_shadow_status(request: Request) -> dict:
    """Anonymous cached status only; direct loopback, no refresh operation."""
    service = getattr(request.app.state, "lastfm_shadow", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Status unavailable")
    return service.status()

# Upload guards for /import. The parser is plistlib (expat under the hood),
# which doesn't resolve external entities but does honor internal <!ENTITY>
# declarations — so a "billion laughs" payload can still blow up RAM during
# parse. The size cap + entity scan close that together without a defusedxml
# dependency, since legitimate Apple/iTunes plists never declare entities.
MAX_IMPORT_BYTES = 50 * 1024 * 1024  # ~2x a heavy Apple Music library
_IMPORT_CHUNK_BYTES = 1024 * 1024
_ALLOWED_IMPORT_CONTENT_TYPES = (
    "application/xml",
    "text/xml",
    "text/plain",
    "application/octet-stream",
)


@router.get("/mode-playlists")
async def get_mode_playlists(request: Request) -> dict:
    """
    Get all mode-to-playlist mappings and available Sonos favorites.

    Returns all mappings per mode (multiple per mode, each with a vibe tag)
    plus the list of Sonos favorites to choose from.
    """
    mapper = request.app.state.music_mapper
    sonos = request.app.state.sonos

    favorites = []
    if sonos.connected:
        try:
            favorites = await sonos.get_favorites()
        except Exception:
            pass

    raw = mapper.mapping
    mappings = {}
    for mode in SUPPORTED_MODES:
        entries = raw.get(mode, [])
        mappings[mode] = [
            ModePlaylistEntry(
                id=e["id"],
                mode=mode,
                favorite_title=e["favorite_title"],
                vibe=e.get("vibe"),
                auto_play=e.get("auto_play", False),
                priority=e.get("priority", 0),
            ).model_dump()
            for e in entries
        ]

    return {"mappings": mappings, "favorites": favorites}


@router.post("/mode-playlists", dependencies=[Depends(require_api_key)])
async def add_mode_playlist(body: ModePlaylistAdd, request: Request) -> dict:
    """Add a new mode-to-playlist mapping with an optional vibe tag."""
    if body.mode not in SUPPORTED_MODES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported mode '{body.mode}'. Must be one of: {', '.join(SUPPORTED_MODES)}",
        )
    if body.vibe and body.vibe not in VALID_VIBES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid vibe '{body.vibe}'. Must be one of: {', '.join(VALID_VIBES)}",
        )

    mapper = request.app.state.music_mapper
    mapping_id = await mapper.add_mapping(
        mode=body.mode,
        favorite_title=body.favorite_title,
        vibe=body.vibe,
        auto_play=body.auto_play,
        priority=body.priority,
    )
    return {
        "status": "ok",
        "id": mapping_id,
        "mode": body.mode,
        "favorite_title": body.favorite_title,
        "vibe": body.vibe,
    }


@router.delete("/mode-playlists/{mapping_id}", dependencies=[Depends(require_api_key)])
async def remove_mode_playlist(mapping_id: int, request: Request) -> dict:
    """Remove a specific playlist mapping by ID."""
    mapper = request.app.state.music_mapper
    removed = await mapper.remove_mapping_by_id(mapping_id)
    if not removed:
        raise HTTPException(status_code=404, detail=f"No mapping with id {mapping_id}")
    return {"status": "ok", "id": mapping_id}


# ------------------------------------------------------------------
# Library import & taste profile
# ------------------------------------------------------------------

@router.post("/import", dependencies=[Depends(require_api_key)])
@limiter.limit("5/minute")
async def import_library(file: UploadFile, request: Request) -> dict:
    """
    Import an Apple Music / iTunes library XML file.

    Parses the plist XML, extracts artist data, genre distribution,
    and playlist signals, then builds and persists a taste profile.
    """
    if not file.filename or not file.filename.lower().endswith(".xml"):
        raise HTTPException(status_code=400, detail="File must be a .xml file")

    content_type = (file.content_type or "").lower().split(";", 1)[0].strip()
    if content_type and not any(
        content_type == allowed for allowed in _ALLOWED_IMPORT_CONTENT_TYPES
    ):
        raise HTTPException(
            status_code=400,
            detail=f"Unexpected content type: {content_type}",
        )

    declared_length = request.headers.get("content-length")
    if declared_length is not None:
        try:
            if int(declared_length) > MAX_IMPORT_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=f"File too large (max {MAX_IMPORT_BYTES // (1024 * 1024)}MB)",
                )
        except ValueError:
            pass

    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_IMPORT_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_IMPORT_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"File too large (max {MAX_IMPORT_BYTES // (1024 * 1024)}MB)",
            )
        chunks.append(chunk)
    content = b"".join(chunks)

    if b"<!ENTITY" in content:
        raise HTTPException(
            status_code=400,
            detail="Entity declarations are not allowed in import XML",
        )

    import_service = request.app.state.library_import

    imports_dir = DATA_DIR / "imports"
    imports_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = imports_dir / "library_import.xml"

    try:
        tmp_path.write_bytes(content)
        stats = await import_service.import_xml(tmp_path)
        return stats
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Import failed: {e}")
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


@router.get("/profile")
async def get_taste_profile(request: Request) -> dict:
    """Get the current taste profile summary."""
    import_service = request.app.state.library_import
    profile = await import_service.get_profile()

    if not profile:
        return {"profile": None, "message": "No library imported yet"}

    return {"profile": profile}


# ------------------------------------------------------------------
# Shadow discovery (#257)
# ------------------------------------------------------------------

@router.get("/discovery/status")
async def get_discovery_status(request: Request) -> dict:
    """Return non-actuating discovery capability without external calls."""
    discovery = getattr(request.app.state, "music_discovery", None)
    if discovery is None:
        raise HTTPException(status_code=503, detail="Music discovery not initialized")
    return discovery.status()


@router.get("/catalog/status")
async def get_music_catalog_status(request: Request) -> dict:
    """Return read-only provider/playback capability; never actuates Sonos."""
    apple = getattr(request.app.state, "music_apple_catalog", None)
    sonos = getattr(request.app.state, "sonos", None)
    if apple is None:
        raise HTTPException(status_code=503, detail="Provider music catalog not initialized")
    apple_status = apple.status()
    return {
        "shadow": True,
        "actuation_allowed": False,
        "providers": [
            {
                "provider": "sonos_favorite",
                "service": "Sonos favorites/playlists",
                "sonos_available": bool(getattr(sonos, "connected", False)),
                "credentials_required": False,
                "verification_state": "existing_sonos_catalog",
                "actuation_allowed": False,
            },
            apple_status,
        ],
    }


@router.post("/discovery/preview", dependencies=[Depends(require_api_key)])
@limiter.limit("4/hour")
async def preview_discovery(
    request: Request,
    mode: str = "gaming",
    policy: str = "gentle",
    count: int = 6,
    tracks_per_artist: int = 3,
    intent: str | None = None,
) -> dict:
    """Generate explainable suggestions only; never actuates or persists rows."""
    if count < 1 or count > 10:
        raise HTTPException(status_code=400, detail="count must be between 1 and 10")
    if tracks_per_artist < 1 or tracks_per_artist > 5:
        raise HTTPException(
            status_code=400, detail="tracks_per_artist must be between 1 and 5"
        )
    discovery = getattr(request.app.state, "music_discovery", None)
    if discovery is None:
        raise HTTPException(status_code=503, detail="Music discovery not initialized")
    try:
        kwargs = {
            "policy": policy,
            "count": count,
            "tracks_per_artist": tracks_per_artist,
        }
        if intent is not None:
            kwargs["intent"] = intent
            kwargs["explicit_user_intent"] = True
        result = await discovery.preview(mode, **kwargs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result.to_dict()


@router.post("/discovery/feedback", dependencies=[Depends(require_api_key)])
@limiter.limit("60/hour")
async def submit_discovery_feedback(request: Request) -> dict:
    """Persist deliberate discovery feedback; never actuates or trains the bandit."""
    feedback = getattr(request.app.state, "music_feedback", None)
    if feedback is None:
        raise HTTPException(status_code=503, detail="Music feedback not initialized")
    body = await request.json()
    source = request.headers.get("X-HomeHub-Source") or "dashboard:music_discovery"
    try:
        row, duplicate = await feedback.record(
            client_event_id=str(body.get("client_event_id") or ""),
            action=str(body.get("action") or ""),
            target_kind=str(body.get("target_kind") or "artist"),
            artist_name=str(body.get("artist_name") or ""),
            target_track_name=str(body.get("target_track_name") or "") or None,
            provider=str(body.get("provider") or ""),
            provider_id=str(body.get("provider_id") or ""),
            mode=str(body.get("mode") or "") or None,
            policy=str(body.get("policy") or "") or None,
            intent=str(body.get("intent") or "") or None,
            source=source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "ok", "duplicate": duplicate, "feedback": row}


# ------------------------------------------------------------------
# Live context shadow discovery (#264)
# ------------------------------------------------------------------

@router.get("/live-context/status")
async def get_live_music_context_status(request: Request) -> dict:
    """Resolve current HomeHub music context without provider discovery calls."""
    service = getattr(request.app.state, "music_live_context", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Live music context not initialized")
    return await service.status()


@router.post("/live-context/preview", dependencies=[Depends(require_api_key)])
@limiter.limit("4/hour")
async def preview_live_music_context(
    request: Request,
    policy: str = "gentle",
    count: int = 6,
    tracks_per_artist: int = 3,
) -> dict:
    """Run shared discovery from current trusted HomeHub context; never actuates."""
    if count < 1 or count > 10:
        raise HTTPException(status_code=400, detail="count must be between 1 and 10")
    if tracks_per_artist < 1 or tracks_per_artist > 5:
        raise HTTPException(status_code=400, detail="tracks_per_artist must be between 1 and 5")
    service = getattr(request.app.state, "music_live_context", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Live music context not initialized")
    try:
        return await service.preview(
            policy=policy, count=count, tracks_per_artist=tracks_per_artist,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ------------------------------------------------------------------
# Manual mood / deliberate-discovery requests (#265)
# ------------------------------------------------------------------

@router.get("/request/status")
async def get_music_request_status(request: Request) -> dict:
    """Return suggestion-only manual request capability."""
    service = getattr(request.app.state, "music_requests", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Music request service not initialized")
    return service.status()


# Only the six bounded listening presets in a direct owner session have
# the short browsing allowance. Free-form and structured previews stay separate.
async def _classify_mood_preview(request: Request):
    if _listening_owner_scope(request) is None:
        return
    try:
        body = await request.json()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid music request") from exc
    if (isinstance(body, dict) and body.keys() <= {"request", "listening", "count", "tracks_per_artist"}
            and body.get("listening") is True
            and body.get("request") in ("relaxing", "upbeat", "party", "focus", "new", "something familiar")
            and body.get("count", 6) == 6 and body.get("tracks_per_artist", 3) == 3):
        request.state.music_mood_button = True


def _preview_key(request: Request) -> str:
    from slowapi.util import get_remote_address

    client = get_remote_address(request)
    return "owner/" + client if getattr(request.state, "music_mood_button", False) else client


def _preview_limit(key: str) -> str:
    return "12/minute" if key.startswith("owner/") else "6/hour"


@router.post("/request/preview", dependencies=[Depends(require_api_key), Depends(_classify_mood_preview)])
@limiter.limit(_preview_limit, key_func=_preview_key)
async def preview_music_request(request: Request, response: Response) -> dict:
    """Resolve a manual music request and return verified suggestions only."""
    service = getattr(request.app.state, "music_requests", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Music request service not initialized")
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Invalid music request")
    try:
        count = int(body.get("count", 6))
        tracks_per_artist = int(body.get("tracks_per_artist", 3))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="count and tracks_per_artist must be integers") from exc
    source = request.headers.get("X-HomeHub-Source") or "dashboard:music_request"
    music_request = MusicRequest(
        request_text=str(body.get("request") or body.get("request_text") or ""),
        kind=str(body.get("kind") or "") or None,
        mode=str(body.get("mode") or "") or None,
        semantic_request=str(body.get("intent") or body.get("semantic_request") or "") or None,
        source=source,
        listening=body.get("listening") is True,
    )
    try:
        result = await service.preview(
            music_request, count=count, tracks_per_artist=tracks_per_artist,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    payload = result.to_dict()
    if music_request.listening:
        from backend.services.music_listening_choices import build_listening_choices

        payload["listening"] = build_listening_choices(payload, limit=count)
        response.headers["Cache-Control"] = "no-store"
        scope = _listening_owner_scope(request)
        session = getattr(request.app.state, "music_listening_session", None)
        if scope is None:
            payload["listening_selection"] = {"status": "unavailable", "reason": "owner_context_required"}
        elif session is None:
            payload["listening_selection"] = {"status": "unavailable", "reason": "service_unavailable"}
        else:
            payload["listening_selection"] = session.issue(
                result, owner_scope=scope, limit=count,
            )
    return payload


def _listening_owner_scope(request: Request) -> str | None:
    """Only an authenticated direct owner browser can receive or redeem a ticket."""
    if TUNNEL_ORIGIN_HEADER in request.headers or not valid_session(request):
        return None
    return hashlib.sha256(request.cookies[COOKIE].encode("utf-8")).hexdigest()


async def _require_listening_owner(request: Request) -> str:
    scope = _listening_owner_scope(request)
    if scope is None:
        raise HTTPException(status_code=401, detail="Owner session required")
    return scope


class CatalogQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["song", "artist", "album", "playlist"]
    term: str = Field(max_length=120)


class CatalogSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    index: Annotated[int, Field(ge=0, lt=100)] | Literal["group"]


def _search_service(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    service = getattr(request.app.state, "music_search", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Music search is unavailable")
    return service


@router.post("/search")
@limiter.limit("30/minute")
async def search_music(
    body: CatalogQuery, request: Request, response: Response, scope: str = Depends(_require_listening_owner),
) -> dict:
    term = body.term.strip()
    if (not term and body.kind != "playlist") or not body.term.isprintable():
        raise HTTPException(status_code=400, detail="Enter a music search")
    return await _search_service(request, response).browse(
        scope, lambda: _listening_owner_scope(request) == scope, kind=body.kind, term=term,
    )


@router.post("/search/tracks")
@limiter.limit("30/minute")
async def browse_songs(
    body: CatalogSelection, request: Request, response: Response, scope: str = Depends(_require_listening_owner),
) -> dict:
    return await _search_service(request, response).browse(
        scope, lambda: _listening_owner_scope(request) == scope, token=body.token, index=body.index,
    )


@router.post("/search/queue")
@limiter.shared_limit("20/hour", scope="music-search-write")
async def queue_search_selection(
    body: CatalogSelection, request: Request, response: Response, scope: str = Depends(_require_listening_owner),
) -> dict:
    # A distinct route keeps an older backend from treating Add as Play.
    if body.index == "group":
        raise HTTPException(status_code=400, detail="Choose one song, favorite or playlist to add")
    return await _search_service(request, response).play(
        scope, lambda: _listening_owner_scope(request) == scope, body.token, body.index, queue_only=True,
    )


@router.post("/search/play")
@limiter.shared_limit("20/hour", scope="music-search-write")
async def play_search_selection(
    body: CatalogSelection, request: Request, response: Response, scope: str = Depends(_require_listening_owner),
) -> dict:
    return await _search_service(request, response).play(
        scope, lambda: _listening_owner_scope(request) == scope, body.token, body.index,
    )


class HostingFavorite(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    identity: str = Field(pattern=r"^[0-9a-f]{16}$")
    title: str = Field(min_length=1, max_length=500)


class RoomLift(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    volume: int = Field(ge=1, le=29)
    session_id: int = Field(gt=0)


async def _require_hosting_read(request: Request) -> None:
    # Browser GETs can omit Origin. Keep command authorization separate.
    if TUNNEL_ORIGIN_HEADER in request.headers or not (
        valid_session(request) or valid_same_origin_owner_read(request)
    ):
        raise HTTPException(status_code=401, detail="Owner session required")


@router.get("/hosting", dependencies=[Depends(_require_hosting_read)])
async def hosting_music(request: Request, response: Response) -> dict:
    from backend.services.playlist_catalog import SonosFavoritesCatalog

    response.headers["Cache-Control"] = "no-store"
    state = request.app.state
    catalog = SonosFavoritesCatalog(state.sonos)
    choices = await catalog.search(object(), limit=10000)
    rows = [{"identity": c.provider_id, "title": c.title, "source": c.source} for c in choices]
    search = getattr(state, "music_search", None)
    if search is not None:
        hints = search.saved_hints(_listening_owner_scope(request), choices, catalog)
        for row, hint in zip(rows, hints):
            row.update(hint)
    mapper = getattr(state, "music_mapper", None)
    mapped = (mapper.mapping if mapper else {}).get("social", [])
    titles = {entry.get("favorite_title") for entry in mapped if entry.get("auto_play")}
    matches = [item.provider_id for item in choices if item.title in titles]
    return {
        "favorites": rows,
        "automatic": bool(titles),
        "suggested": matches[0] if len(matches) == 1 else None,
    }


@router.get("/hosting/live", dependencies=[Depends(_require_hosting_read)])
async def hosting_live(request: Request, response: Response) -> dict:
    from backend.api.routes.guest import _guest_gateway_call
    from backend.services.music_manual_policy import manual_volume_policy

    response.headers["Cache-Control"] = "no-store"
    state = request.app.state
    result = {"volume_cap": manual_volume_policy(state.automation)["volume_ceiling"]}
    bar = getattr(state, "bar_service", None)
    if bar:
        try:
            menu = await bar.guest_menu()
            if menu.get("active") is True:
                result.update(session_id=menu["session_id"], party=menu.get("name"),
                              last_call=menu.get("last_call"), drinks=len(menu["recipes"]))
            elif menu.get("active") is False:
                result["closed"] = True
        except (HTTPException, TypeError, KeyError):
            pass
    try:
        count = (await _guest_gateway_call("GET", "/internal/status")).get("active_sessions")
        if type(count) is int and count >= 0:
            result["sessions"] = count
    except HTTPException:
        pass
    return result


@router.post("/hosting/favorite")
@limiter.limit("20/hour")
async def hosting_play(body: HostingFavorite, request: Request, scope: str = Depends(_require_listening_owner)) -> dict:
    from backend.services.hosting_music import play_for_host

    result = await play_for_host(request.app.state, body.identity, body.title,
                                 lambda: _listening_owner_scope(request) == scope)
    search = getattr(request.app.state, "music_search", None)
    if search is not None and _listening_owner_scope(request) == scope:
        search.note_favorite(scope, body.identity, result)
    return result


@router.post("/hosting/lift")
@limiter.limit("6/hour")
async def hosting_lift(body: RoomLift, request: Request, scope: str = Depends(_require_listening_owner)) -> dict:
    from backend.services.hosting_music import lift_for_host

    return await lift_for_host(request.app.state, body.session_id, body.volume,
                               lambda: _listening_owner_scope(request) == scope)


class ListeningStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=128, strict=True)
    choice_id: str = Field(min_length=1, max_length=256, strict=True)


@router.post("/listening/start")
@limiter.limit("20/hour")
async def start_listening(
    body: ListeningStart, request: Request, response: Response,
    scope: str = Depends(_require_listening_owner),
) -> dict:
    service = getattr(request.app.state, "music_listening_session", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Listening session unavailable")
    response.headers["Cache-Control"] = "no-store"
    result = await service.start(
        body.token, body.choice_id, owner_scope=scope,
        authorized=lambda: _listening_owner_scope(request) == scope,
    )
    # Never log the ticket, owner scope, track identity or provider metadata.
    safe_reasons = {
        "advancing_playback_verified", "selection_unavailable", "selection_expired",
        "choice_not_visible", "selection_mode_changed", "authority_unavailable",
        "runtime_policy_refused", "audio_ownership_busy", "authority_changed",
        "volume_or_authority_unavailable", "selection_revalidation_failed",
        "sonos_busy", "sonos_queue_changed", "sonos_queue_owned", "sonos_muted",
        "sonos_volume_zero", "sonos_volume_above_policy", "sonos_unavailable",
        "sonos_status_unavailable", "sonos_source_unavailable",
        "queue_context_unavailable", "sonos_play_mode_owned",
        "volume_cap_source_changed", "volume_cap_evidence_changed",
        "volume_cap_evidence_unavailable", "volume_cap_authority_changed",
        "volume_cap_selection_changed", "volume_cap_unavailable",
        "volume_cap_unverified", "volume_cap_outcome_unknown", "volume_cap_refused",
        "playback_start_unverified", "execution_outcome_unknown",
        "initial_admission_failed", "append_unverified", "play_command_unverified",
        "authority_or_queue_changed_before_append", "authority_or_queue_changed_before_play",
        "authority_changed_at_verification", "authority_changed_during_planning",
        "repeat_append_unverified", "repeat_selection_unavailable",
        "source_preparation_unverified", "source_prepared_start_unverified",
        "repeat_queue_changed", "repeat_playback_start_unverified",
        "mix_member_not_verified", "current_taste_or_approval_veto",
        "favorite_identity_changed", "volume_policy_unavailable",
        "manual_source_unavailable", "manual_selection_unavailable",
        "manual_queue_changed", "manual_queue_capacity", "manual_playlist_unverified",
        "manual_append_unverified", "manual_queue_error_800", "manual_stop_unverified", "manual_play_mode_unverified",
        "manual_volume_unavailable", "volume_source_changed", "volume_unverified",
        "volume_evidence_unavailable", "manual_queue_changed_before_play",
        "manual_play_unverified", "travel_mode_active", "returning_home_active",
        "apartment_away", "house_authority_unavailable", "tts_active",
        "ambient_playback_owned", "invalid_selection",
    }
    logger.info(
        "Listening start: status=%s reason=%s",
        result.status if result.status in {"started", "suppressed", "indeterminate"} else "unknown",
        result.reason if result.reason in safe_reasons else "other",
    )
    return asdict(result)


# ------------------------------------------------------------------
# Narrow explicit assisted playback (#272)
# ------------------------------------------------------------------

def _prepare_service(request):
    from backend.services.music_prepare import MusicPrepareService
    state = request.app.state
    if not hasattr(state, 'music_prepare'):
        state.music_prepare = MusicPrepareService(state)
    return state.music_prepare


@router.get('/prepare/preview', dependencies=[Depends(require_api_key_strict)])
async def preview_prepare_music(request: Request) -> dict:
    return await _prepare_service(request).preview()


@router.post('/prepare/confirm', dependencies=[Depends(require_api_key_strict)])
async def confirm_prepare_music(request: Request) -> dict:
    body = await request.json()
    if not isinstance(body, dict) or set(body) != {'token'} or not isinstance(body['token'], str):
        raise HTTPException(status_code=422, detail='Only an opaque preview token is accepted')
    return await _prepare_service(request).confirm(body['token'])


@router.get("/assisted-playback/status")
async def get_assisted_playback_status(request: Request) -> dict:
    """Return the explicit-only assisted playback authority contract."""
    service = getattr(request.app.state, "music_assisted_playback", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Assisted playback not initialized")
    return service.status()


@router.post("/assisted-playback", dependencies=[Depends(require_api_key_strict)])
@limiter.limit("20/hour")
async def play_assisted_music(request: Request) -> dict:
    """Play one exact approved/proven candidate through existing authority."""
    service = getattr(request.app.state, "music_assisted_playback", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Assisted playback not initialized")
    try:
        body = await request.json()
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Request body must be valid JSON") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Request body must be a JSON object")
    source = request.headers.get("X-HomeHub-Source") or "dashboard:music_assisted"
    try:
        return await service.play_exact(
            client_event_id=str(body.get("client_event_id") or ""),
            provider=str(body.get("provider") or ""),
            provider_id=str(body.get("provider_id") or ""),
            source=source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/trust/approval", dependencies=[Depends(require_api_key)])
@limiter.limit("60/hour")
async def submit_music_trust_approval(request: Request) -> dict:
    """Persist exact-candidate approve/revoke evidence; never actuates playback."""
    service = getattr(request.app.state, "music_requests", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Music request service not initialized")
    try:
        body = await request.json()
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Request body must be valid JSON") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Request body must be a JSON object")
    source = request.headers.get("X-HomeHub-Source") or "dashboard:music_trust"
    try:
        return await service.record_trust_event(
            client_event_id=str(body.get("client_event_id") or ""),
            action=str(body.get("action") or ""),
            provider=str(body.get("provider") or ""),
            provider_id=str(body.get("provider_id") or ""),
            source=source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ------------------------------------------------------------------
# Recommendations
# ------------------------------------------------------------------

@router.get("/recommendations")
async def get_recommendations(mode: str, request: Request) -> dict:
    """Get pending recommendations for a mode."""
    rec_service = request.app.state.recommendation_service
    if not rec_service.enabled:
        return {"recommendations": [], "message": "Last.fm API key not configured"}

    recs = await rec_service.get_recommendations(mode)
    return {"recommendations": recs}


@router.post("/recommendations/generate", dependencies=[Depends(require_api_key)])
async def generate_recommendations(
    request: Request, mode: str = "gaming"
) -> dict:
    """Trigger recommendation generation for a mode."""
    rec_service = request.app.state.recommendation_service
    if not rec_service.enabled:
        raise HTTPException(
            status_code=503,
            detail="Last.fm API key not configured. Add LASTFM_API_KEY to .env",
        )

    recs = await rec_service.generate_recommendations(mode)
    return {"recommendations": recs, "count": len(recs)}


@router.post("/recommendations/{rec_id}/feedback", dependencies=[Depends(require_api_key)])
async def submit_feedback(rec_id: int, request: Request) -> dict:
    """Submit feedback on a recommendation (like or dismiss)."""
    body = await request.json()
    action = body.get("action")
    if action not in ("liked", "dismissed"):
        raise HTTPException(
            status_code=400, detail="Action must be 'liked' or 'dismissed'"
        )

    rec_service = request.app.state.recommendation_service
    found = await rec_service.update_feedback(rec_id, action)
    if not found:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    return {"status": "ok", "action": action}


@router.get("/taste")
async def get_music_taste(request: Request, limit: int = 10) -> dict:
    """Return read-only taste/familiarity diagnostics for Music Intelligence."""
    if limit < 1 or limit > 25:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 25")
    taste = getattr(request.app.state, "music_taste", None)
    if taste is None:
        raise HTTPException(status_code=503, detail="Music taste service not initialized")
    try:
        snapshot = await taste.snapshot()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Music taste snapshot unavailable") from exc
    return snapshot.summary(limit=limit)


@router.get("/curator/status")
async def get_curator_status(request: Request) -> dict:
    """Return shadow-curator capability/status without running the model."""
    curator = getattr(request.app.state, "music_curator", None)
    if curator is None:
        raise HTTPException(status_code=503, detail="Music curator not initialized")
    return curator.status()


@router.post("/curator/preview", dependencies=[Depends(require_api_key)])
@limiter.limit("6/hour")
async def preview_curator(
    request: Request, mode: str = "gameday", limit: int = 6,
) -> dict:
    """Generate a non-actuating, provider-verified curator preview.

    This endpoint may incur one bounded intent-provider call, so it is authenticated.
    The result is suggestions only: it cannot play Sonos, mutate mappings, or
    update bandit rewards.
    """
    curator = getattr(request.app.state, "music_curator", None)
    if curator is None:
        raise HTTPException(status_code=503, detail="Music curator not initialized")
    if not curator.supports_mode(mode):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported curator mode '{mode}'. Must be one of: "
                f"{', '.join(curator.supported_modes)}"
            ),
        )
    if limit < 1 or limit > 12:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 12")
    try:
        result = await curator.preview(mode, limit=limit)
    except MusicCuratorError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return result.to_dict()


@router.get("/bandit-status")
async def get_bandit_status(request: Request) -> dict:
    """Return the music bandit's arm landscape (Phase B visibility).

    Phase B groups arms by ``(mode, weather_class)`` so the top picks per
    mode can be inspected across weather classes — useful for MCP debugging
    and verifying context-aware selection without a full matrix UI.
    """
    bandit = getattr(request.app.state, "music_bandit", None)
    if bandit is None:
        return {"arm_count": 0, "total_selections": 0, "top_arms": {}}
    return bandit.get_status()
