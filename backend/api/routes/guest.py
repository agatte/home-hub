"""
Guest endpoints — credentials and assets surfaced for the /guest landing
page and the home dashboard's GuestWifiWidget.
"""
import asyncio
import logging
import time
from typing import Literal, Optional

import httpx

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.api._guards import _check_hue_available
from backend.api.auth import is_direct_localhost, require_api_key
from backend.api.routes.scenes import (
    SCENE_PRESETS,
    _activate_scene_safely,
    _curated_effect_target,
    _log_scene_activation,
)
from backend.config import settings
from backend.services.audio_ownership import (
    MANUAL_QUEUE_DIMENSIONS,
    MANUAL_TRANSPORT_DIMENSIONS,
    MANUAL_VOLUME_DIMENSIONS,
)

logger = logging.getLogger("home_hub.guest")

router = APIRouter(prefix="/api/guest", tags=["guest"])


async def _run_guest_audio(request: Request, dimensions, *, reason: str, operation):
    ownership = getattr(request.app.state, "audio_ownership", None)
    if ownership is None:
        return await operation()
    return await ownership.run_manual(
        dimensions,
        source="guest",
        reason=reason,
        operation=operation,
    )


# Curated scenes safelisted for guest activation. Map short guest-facing
# names → curated SCENE_PRESETS keys. Anything not in this map is rejected
# even if it's a valid scene — guests do not get the full scene browser.
# Curated specifically for "guest at a party" — vibrant, dynamic palettes,
# nothing workspace-bright or sleep-quiet. Display order in the UI matches
# insertion order (CPython dict ordering is stable).
GUEST_SCENE_WHITELIST: dict[str, str] = {
    "party":  "house_party",
    "neon":   "neon_tokyo",
    "miami":  "miami_vice",
    "arcade": "arcade",
    "aurora": "northern_lights",
    "sunset": "sunset_strip",
}

# Global cooldown shared across all guests. Two visitors fighting over the
# lights still get rate-limited together; the goal is to prevent rapid
# strobing, not to track per-IP fairness.
#
# Each cooldown gets its own asyncio.Lock so the check-and-set is atomic:
# without the lock, two requests arriving inside the same event-loop tick
# can both observe `elapsed >= cooldown`, both apply the action, and only
# one ever updates the timestamp — defeating the cooldown entirely.
GUEST_SCENE_COOLDOWN_SECONDS = 15
_last_guest_scene_at: float = 0.0
_guest_scene_lock = asyncio.Lock()

# Music vibe nudge — guests pick a vibe (hype/singalong/throwback), backend
# resolves to a Sonos favorite title and plays it. Mapping is configurable
# via app_settings["guest_vibe_playlists"]; if the key is unset we fall back
# to GUEST_VIBE_DEFAULTS which targets the favorites Anthony actually has.
# `label` is the visitor-facing tile name (Bebas-display style).
GUEST_VIBE_LABELS: dict[str, str] = {
    "hype":       "Hype",
    "singalong":  "Sing-along",
    "throwback":  "Throwback",
}
GUEST_VIBE_DEFAULTS: dict[str, str] = {
    "hype":       "It's Lit!",
    "singalong":  "2000s Hits Essentials",
    "throwback":  "Replay-all-time",
}
GUEST_VIBE_SETTINGS_KEY = "guest_vibe_playlists"
GUEST_VIBE_COOLDOWN_SECONDS = 15
_last_guest_vibe_at: float = 0.0
_guest_vibe_lock = asyncio.Lock()

# Wave 2 in-scene tuning. Effects are layered on top of the active scene
# via Hue v2 set_effect_all (all-lights). Mutually exclusive on the frontend
# (tap +Sparkle while +Candle is active → sparkle replaces). Cooldown is
# separate from scene/vibe — guests should be able to layer an effect right
# after picking a scene.
GUEST_OVERLAY_EFFECTS = {"candle", "sparkle"}
GUEST_EFFECT_COOLDOWN_SECONDS = 3
_last_guest_effect_at: float = 0.0
_guest_effect_lock = asyncio.Lock()

# Brightness rocker bumps every on-light by ±10% multiplicatively, clamped
# to the per-mode ceiling (254 × mode_brightness_config[current_mode]).
# 800ms throttle keeps a hammered + button from queueing 20 PUTs to the
# bridge. Min-step floor of 20 ensures perceptible change even at low bri
# where pure 10% rounds to 3-4 units (invisible against ambient light).
GUEST_BRIGHTNESS_STEP = 1.10
GUEST_BRIGHTNESS_MIN_STEP = 20
GUEST_BRIGHTNESS_COOLDOWN_SECONDS = 0.8
_last_guest_brightness_at: float = 0.0
_guest_brightness_lock = asyncio.Lock()

# Toast TTS — guests submit a short text, system speaks it through Sonos
# with a sparkle lighting flourish. Trust-the-room v1: no profanity filter,
# no host-approval gate. Just a length cap + global cooldown. Volume is
# hardcoded above the typical music level so the toast carries over a
# loud room; revisit if it's too aggressive in quieter contexts.
GUEST_TOAST_COOLDOWN_SECONDS = 60
GUEST_TOAST_MAX_CHARS = 120
GUEST_TOAST_MAX_NAME_CHARS = 30
GUEST_TOAST_VOLUME = 25
_last_guest_toast_at: float = 0.0
_guest_toast_lock = asyncio.Lock()

# Guest music transport is deliberately narrower than the generic Sonos API.
GUEST_SONOS_VOLUME_FLOOR = 5
GUEST_SONOS_VOLUME_CEILING = 30
GUEST_SONOS_VOLUME_STEP = 2
GUEST_SONOS_COOLDOWN_SECONDS = 0.35
_last_guest_sonos_at: float = 0.0
_guest_sonos_lock = asyncio.Lock()


class ToastRequest(BaseModel):
    """Guest-submitted toast payload — short message, optional name."""

    message: str = Field(min_length=1, max_length=GUEST_TOAST_MAX_CHARS)
    name: Optional[str] = Field(default=None, max_length=GUEST_TOAST_MAX_NAME_CHARS)


class KitchenRequest(BaseModel):
    """Bounded guest kitchen-pair toggle; restore requires an active scene."""

    enabled: bool
    scene: Optional[str] = None


async def _resolve_vibe_mapping() -> dict[str, str]:
    """Load the current vibe→favorite-title mapping from app_settings,
    falling back to GUEST_VIBE_DEFAULTS for any missing key. The settings
    table value is just a flat dict; future settings UI can edit it.
    """
    # Late import: avoids a startup-time circular with the routines module
    # which itself imports from backend.api.routes (via __init__).
    from backend.api.routes.routines import load_setting
    stored = await load_setting(GUEST_VIBE_SETTINGS_KEY)
    return {name: stored.get(name, default)
            for name, default in GUEST_VIBE_DEFAULTS.items()}


_WIFI_ESCAPE = str.maketrans({
    "\\": "\\\\",
    ";": "\\;",
    ",": "\\,",
    '"': '\\"',
    ":": "\\:",
})


def _wifi_uri(ssid: str, password: str, security: str) -> str:
    """Build the WIFI: URI per the de-facto QR spec.

    Special chars (`\\;,":`) must be escaped inside SSID/password fields.
    """
    return (
        f"WIFI:T:{security};"
        f"S:{ssid.translate(_WIFI_ESCAPE)};"
        f"P:{password.translate(_WIFI_ESCAPE)};"
        f"H:false;;"
    )


@router.get("/wifi")
async def get_guest_wifi() -> dict:
    """Return the configured guest-network QR payload.

    The public guest gateway is a separate capability. This endpoint never
    manufactures a LAN landing URL; the kiosk requests a short-lived invite
    only when the gateway is actually available.
    """
    ssid = settings.GUEST_WIFI_SSID
    password = settings.GUEST_WIFI_PASSWORD
    security = settings.GUEST_WIFI_SECURITY or "WPA"

    if not ssid or not password:
        return {"status": "ok", "configured": False}

    return {
        "status": "ok",
        "configured": True,
        "ssid": ssid,
        "password": password,
        "security": security,
        "qr_payload": _wifi_uri(ssid, password, security),
        "guest_app_configured": bool(settings.GUEST_PUBLIC_URL),
    }


async def _guest_gateway_call(method: str, path: str) -> dict:
    base = settings.GUEST_GATEWAY_INTERNAL_URL.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            response = await client.request(method, f"{base}{path}")
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Guest gateway unavailable") from exc
    if response.status_code >= 400:
        detail = "Guest gateway unavailable"
        try:
            detail = response.json().get("detail", detail)
        except Exception:
            pass
        raise HTTPException(status_code=response.status_code, detail=detail)
    return response.json()


async def _guest_public_reachable(public_url: str) -> bool:
    """Prove the configured public ingress reaches the guest gateway."""
    try:
        async with httpx.AsyncClient(timeout=3.0, follow_redirects=False) as client:
            response = await client.get(f"{public_url.rstrip('/')}/guest")
    except httpx.HTTPError:
        return False
    # An unauthenticated /guest request has one deliberate public signature:
    # the guest gateway answers 401. A DNS/Cloudflare error or wrong service
    # produces a different result and must not be advertised as ready.
    return response.status_code == 401


@router.post("/invite", dependencies=[Depends(require_api_key)])
async def create_guest_invite() -> dict:
    """Mint a one-use invite only when the public guest route is usable."""
    if not settings.GUEST_PUBLIC_URL:
        raise HTTPException(status_code=503, detail="Guest public URL not configured")
    gateway = await _guest_gateway_call("GET", "/internal/status")
    public_url = gateway.get("public_url") or settings.GUEST_PUBLIC_URL
    if not await _guest_public_reachable(public_url):
        raise HTTPException(status_code=503, detail="Guest public route unavailable")
    return await _guest_gateway_call("POST", "/internal/invite")


@router.post("/revoke", dependencies=[Depends(require_api_key)])
async def revoke_guest_sessions() -> dict:
    """Invalidate all outstanding guest invitations and sessions."""
    return await _guest_gateway_call("POST", "/internal/revoke")


@router.get("/status")
async def get_guest_access_status() -> dict:
    """Return non-secret guest-network/gateway readiness for Settings."""
    gateway = None
    gateway_reachable = False
    public_reachable = False
    if settings.GUEST_PUBLIC_URL:
        try:
            gateway = await _guest_gateway_call("GET", "/internal/status")
            gateway_reachable = True
            public_url = gateway.get("public_url") or settings.GUEST_PUBLIC_URL
            public_reachable = await _guest_public_reachable(public_url)
        except HTTPException:
            gateway = None
    return {
        "status": "ok",
        "wifi_configured": bool(settings.GUEST_WIFI_SSID and settings.GUEST_WIFI_PASSWORD),
        "ssid": settings.GUEST_WIFI_SSID or None,
        "security": settings.GUEST_WIFI_SECURITY or "WPA",
        "public_url": settings.GUEST_PUBLIC_URL or None,
        "gateway_configured": bool(settings.GUEST_PUBLIC_URL),
        "gateway_reachable": gateway_reachable,
        "public_reachable": public_reachable,
        "guest_app_ready": gateway_reachable and public_reachable,
        "active_sessions": (gateway or {}).get("active_sessions"),
    }


@router.get("/state")
async def get_guest_state(request: Request) -> dict:
    """Return the small live-state projection the guest UI is allowed to see."""
    automation = getattr(request.app.state, "automation", None)
    hue = getattr(request.app.state, "hue", None)
    sonos = getattr(request.app.state, "sonos", None)

    light_rows: list[dict] = []
    if hue and hue.connected:
        for light in await hue.get_all_lights():
            light_rows.append({
                key: light.get(key)
                for key in ("light_id", "name", "on", "bri", "hue", "sat", "ct")
                if key in light
            })

    sonos_state = {"state": "disconnected", "has_art": False}
    if sonos and sonos.connected:
        raw = await sonos.get_status()
        sonos_state = {
            "state": raw.get("state", "STOPPED"),
            "track": raw.get("track", ""),
            "artist": raw.get("artist", ""),
            "album": raw.get("album", ""),
            "volume": raw.get("volume"),
            "mute": raw.get("mute", False),
            "has_art": bool(raw.get("art_url")),
        }

    manual_override = bool(getattr(automation, "manual_override", None)) if automation else False
    override_source = getattr(automation, "override_source", None) if automation else None
    if manual_override:
        source = "guest" if override_source == "guest" else "host"
    else:
        source = getattr(automation, "mode_source", None) if automation else None

    return {
        "status": "ok",
        "mode": getattr(automation, "current_mode", "idle") if automation else "idle",
        "source": source,
        "manual_override": manual_override,
        "lights": light_rows,
        "sonos": sonos_state,
    }


@router.get("/art")
async def get_guest_album_art(request: Request) -> Response:
    """Proxy only the current Sonos album art; never accept a caller URL."""
    sonos = getattr(request.app.state, "sonos", None)
    if not sonos or not sonos.connected:
        raise HTTPException(status_code=404, detail="No album art")
    status = await sonos.get_status()
    art_url = status.get("art_url")
    if not art_url:
        raise HTTPException(status_code=404, detail="No album art")
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(art_url)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Album art unavailable") from exc
    if len(response.content) > 2 * 1024 * 1024:
        raise HTTPException(status_code=502, detail="Album art too large")
    media_type = response.headers.get("content-type", "image/jpeg").split(";", 1)[0]
    if not media_type.startswith("image/"):
        raise HTTPException(status_code=502, detail="Album art response was not an image")
    return Response(content=response.content, media_type=media_type, headers={"Cache-Control": "no-store"})


@router.get("/bar")
async def get_guest_bar(request: Request) -> dict:
    service = getattr(request.app.state, "bar_service", None)
    if not service:
        raise HTTPException(status_code=503, detail="Bar app not configured")
    data = await service.get_status()
    if not data:
        raise HTTPException(status_code=502, detail="Bar app data unavailable")
    if data.get("stale") is True:
        summary = {k: data.get(k) for k in ("total_bottles", "makeable_count")}
        return {"status": "ok", "bar_summary": {**summary, "stale": True}}
    summary = {k: data.get(k) for k in ("total_bottles", "makeable_count", "party_mode")}
    pick = data.get("suggested")
    if isinstance(pick, dict) and isinstance(pick.get("name"), str):
        summary["suggested"] = {"name": pick["name"]}
    return {"status": "ok", "bar_summary": summary}


class _BarDrink(BaseModel, strict=True):
    id: int = Field(gt=0)
    name: str
    category: str
    glass_type: str | None = None


class _BarMenu(BaseModel, strict=True):
    active: bool
    session_id: int | None = Field(None, gt=0)
    name: str | None = None
    last_call: bool = False
    recipes: list[_BarDrink] = Field(default_factory=list)


class GuestDrinkOrder(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    session_id: int = Field(gt=0)
    recipe_id: int = Field(gt=0)
    guest_name: str = Field(min_length=1, max_length=80)
    notes: str | None = Field(None, max_length=300)


class _DrinkProgress(BaseModel, strict=True):
    id: int = Field(gt=0)
    recipe_name: str
    status: Literal["pending", "making", "ready", "delivered", "cancelled"]


def _guest_bar_service(request: Request):
    # Only the isolated gateway verifies guest sessions and order ownership.
    if not is_direct_localhost(request) or request.headers.get("X-Source") != "guest_gateway":
        raise HTTPException(403, "Use the guest invitation to order")
    service = getattr(request.app.state, "bar_service", None)
    if not service:
        raise HTTPException(503, "Bar unavailable")
    return service


@router.get("/bar/menu")
async def guest_bar_menu(request: Request) -> _BarMenu:
    data = await _guest_bar_service(request).guest_menu()
    if data.get("active") is False:
        return _BarMenu(active=False)
    try:
        menu = _BarMenu.model_validate(data)
    except ValidationError as exc:
        raise HTTPException(502, "Menu unavailable") from exc
    if menu.session_id is None:
        raise HTTPException(502, "Menu unavailable")
    return menu


def _drink_progress(data: dict) -> _DrinkProgress:
    try:
        return _DrinkProgress.model_validate(data)
    except ValidationError as exc:
        raise HTTPException(502, "Order unavailable") from exc


@router.post("/bar/orders", status_code=201)
async def guest_order_drink(body: GuestDrinkOrder, request: Request) -> _DrinkProgress:
    data = await _guest_bar_service(request).place_guest_order(body.model_dump())
    if data.get("session_id") != body.session_id:
        raise HTTPException(409, "The party changed")
    return _drink_progress(data)


@router.get("/bar/orders/{order_id}")
async def guest_drink_progress(order_id: int, request: Request) -> _DrinkProgress:
    progress = _drink_progress(await _guest_bar_service(request).guest_progress(order_id))
    if progress.id != order_id:
        raise HTTPException(404, "Order unavailable")
    return progress


@router.get("/plants")
async def get_guest_plants(request: Request) -> dict:
    service = getattr(request.app.state, "plant_service", None)
    if not service:
        raise HTTPException(status_code=503, detail="Plant app not configured")
    data = await service.get_status()
    if not data:
        raise HTTPException(status_code=502, detail="Plant app data unavailable")
    return {"status": "ok", "plant_summary": data}


@router.get("/scenes")
async def list_guest_scenes() -> dict:
    """Return the safelisted party scenes with per-light preset states.

    The frontend uses the per-light states to render a 4-dot color preview
    next to each scene name (via `lightStateToCSS` in
    `$lib/utils/lightColor.js`). No Python-side color math needed.
    """
    return {
        "scenes": [
            {
                "name": guest_name,
                "display_name": SCENE_PRESETS[preset_id]["display_name"],
                "lights": SCENE_PRESETS[preset_id]["lights"],
            }
            for guest_name, preset_id in GUEST_SCENE_WHITELIST.items()
            if preset_id in SCENE_PRESETS
        ]
    }


async def _guest_hold(automation, mode: str) -> bool | None:
    """A completed scene or playlist must not be retried if the hold fails."""
    if automation is None:
        return False
    try:
        held = await automation.set_manual_override(mode, source="guest")
    except Exception:
        logger.exception("Could not confirm guest mode hold")
        return None
    return held if isinstance(held, bool) else None


@router.post("/scene/{name}", dependencies=[Depends(require_api_key)])
async def activate_guest_scene(name: str, request: Request) -> dict:
    """Activate one of a small set of guest-safelisted curated scenes.

    Validates `name` against `GUEST_SCENE_WHITELIST`, enforces a global
    cooldown, applies the matching curated preset, and requests a manual
    override on the automation engine tagged source="guest" so the next
    automation tick doesn't immediately revert.

    Returns 400 for unknown names, 429 (with Retry-After) when the
    cooldown is still active, 503 when the Hue bridge is offline.
    """
    global _last_guest_scene_at

    if name not in GUEST_SCENE_WHITELIST:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown guest scene '{name}'. Pick one of: "
                   f"{', '.join(sorted(GUEST_SCENE_WHITELIST))}",
        )

    # Atomic check-and-claim — hold the lock just long enough to claim
    # the timestamp slot. Two simultaneous requests can otherwise both
    # observe `elapsed >= cooldown` and both apply the scene.
    async with _guest_scene_lock:
        now = time.monotonic()
        elapsed = now - _last_guest_scene_at
        if elapsed < GUEST_SCENE_COOLDOWN_SECONDS:
            retry_after = int(GUEST_SCENE_COOLDOWN_SECONDS - elapsed) + 1
            raise HTTPException(
                status_code=429,
                detail=f"Cooling down — try again in {retry_after}s",
                headers={"Retry-After": str(retry_after)},
            )
        _last_guest_scene_at = now

    preset_id = GUEST_SCENE_WHITELIST[name]
    preset = SCENE_PRESETS[preset_id]

    hue = request.app.state.hue
    _check_hue_available(hue)

    ws_manager = request.app.state.ws_manager
    automation = getattr(request.app.state, "automation", None)
    effect_manager = getattr(request.app.state, "effect_manager", None)

    # Apply lights, then any paired effect. Mirrors scenes.py:activate_scene
    # but without the require_api_key gate around scene_id (guests don't
    # get to pick arbitrary scene IDs — only the safelist).
    success = await _activate_scene_safely(
        automation,
        effect_manager,
        preset["lights"],
        _curated_effect_target(preset.get("effect")),
    )
    if not success:
        raise HTTPException(
            status_code=409,
            detail="Guest scene aborted: safe effect release not established",
        )

    await asyncio.sleep(0.3)
    light_states = await hue.get_all_lights()
    for light in light_states:
        await ws_manager.broadcast("light_update", light)

    # Tag the override so journalctl shows guest-driven mode flips
    # (per project_override_caller_telemetry memory). Map party → social,
    # everything else → relax — best-fit existing modes for the lighting
    # vibe each preset establishes.
    held = await _guest_hold(automation, "social" if name == "party" else "relax")

    await _log_scene_activation(
        request, preset_id, preset.get("display_name"), "guest"
    )

    logger.info(
        "Guest activated scene '%s' (preset=%s) from %s",
        name, preset_id,
        request.client.host if request.client else "unknown",
    )

    return {
        "status": "ok" if held else "partial",
        "hold_applied": held,
        "scene": preset["display_name"],
        "cooldown_seconds": GUEST_SCENE_COOLDOWN_SECONDS,
    }


@router.post("/scene/{name}/reset", dependencies=[Depends(require_api_key)])
async def reset_guest_scene(name: str, request: Request) -> dict:
    """Re-apply the baseline preset for an already-active guest scene.

    Skips the 15s scene cooldown — this isn't a new pick, it's a reset.
    Stops any v2 effect overlay the guest layered on top, then re-runs
    the same per-light + paired-effect flow as `/scene/{name}`.
    """
    if name not in GUEST_SCENE_WHITELIST:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown guest scene '{name}'. Pick one of: "
                   f"{', '.join(sorted(GUEST_SCENE_WHITELIST))}",
        )

    preset_id = GUEST_SCENE_WHITELIST[name]
    preset = SCENE_PRESETS[preset_id]

    hue = request.app.state.hue
    _check_hue_available(hue)

    ws_manager = request.app.state.ws_manager
    automation = getattr(request.app.state, "automation", None)
    effect_manager = getattr(request.app.state, "effect_manager", None)

    # Stop overlay effect first — if the guest layered candle/sparkle on top
    # of the scene, reset means "back to baseline" which includes whatever
    # effect (if any) the preset itself specifies.
    success = await _activate_scene_safely(
        automation,
        effect_manager,
        preset["lights"],
        _curated_effect_target(preset.get("effect")),
    )
    if not success:
        raise HTTPException(
            status_code=409,
            detail="Guest scene reset aborted: safe effect release not established",
        )

    await asyncio.sleep(0.3)
    light_states = await hue.get_all_lights()
    for light in light_states:
        await ws_manager.broadcast("light_update", light)

    logger.info(
        "Guest reset scene '%s' from %s",
        name,
        request.client.host if request.client else "unknown",
    )
    return {"status": "ok", "scene": preset["display_name"]}


def _playable_titles(favorites: list[dict]) -> set[str]:
    """Prefer Sonos capability over display URIs, including for cloud shortcuts."""
    return {
        str(item.get("title", "")).casefold()
        for item in favorites
        if item.get("playback_supported", item.get("source") == "playlist"
                    or (item.get("source") == "favorite" and item.get("uri")))
    }


@router.get("/vibes")
async def list_guest_vibes(request: Request) -> dict:
    """Return the guest music vibes with their current playlist mapping.

    The frontend renders one tile per vibe with the friendly label and a
    secondary line showing which Sonos favorite will play. Anthony can
    re-map any vibe by writing app_settings["guest_vibe_playlists"] —
    no UI for that yet, hand-edit the table.
    """
    mapping = await _resolve_vibe_mapping()
    sonos = getattr(request.app.state, "sonos", None)
    playable_titles: set[str] = set()
    if sonos and sonos.connected:
        favorites = await sonos.get_favorites()
        playable_titles = _playable_titles(favorites)
    return {
        "vibes": [
            {
                "name": name,
                "label": GUEST_VIBE_LABELS[name],
                "playlist_title": mapping[name],
                "available": mapping[name].casefold() in playable_titles,
            }
            for name in GUEST_VIBE_LABELS
        ]
    }


@router.post("/vibe/{name}", dependencies=[Depends(require_api_key)])
async def activate_guest_vibe(name: str, request: Request) -> dict:
    """Switch Sonos to the favorite mapped to this guest vibe.

    Validates `name` against GUEST_VIBE_LABELS, enforces a separate
    cooldown from the scene picker (lights and music are independent
    visitor controls), resolves the favorite title via _resolve_vibe_mapping,
    and calls SonosService.play_favorite. Requests a "social" manual override
    tagged source="guest" so the engine doesn't immediately roll the mode
    back to whatever was detected.

    Returns 400 for unknown names, 429 (with Retry-After) when the
    cooldown is still active, 502 if Sonos can't find the favorite, 503
    when Sonos isn't connected.
    """
    global _last_guest_vibe_at

    if name not in GUEST_VIBE_LABELS:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown guest vibe '{name}'. Pick one of: "
                   f"{', '.join(sorted(GUEST_VIBE_LABELS))}",
        )

    async with _guest_vibe_lock:
        now = time.monotonic()
        elapsed = now - _last_guest_vibe_at
        if elapsed < GUEST_VIBE_COOLDOWN_SECONDS:
            retry_after = int(GUEST_VIBE_COOLDOWN_SECONDS - elapsed) + 1
            raise HTTPException(
                status_code=429,
                detail=f"Cooling down — try again in {retry_after}s",
                headers={"Retry-After": str(retry_after)},
            )
        _last_guest_vibe_at = now

    sonos = getattr(request.app.state, "sonos", None)
    if not sonos or not sonos.connected:
        raise HTTPException(status_code=503, detail="Sonos not connected")

    mapping = await _resolve_vibe_mapping()
    favorite_title = mapping[name]
    favorites = await sonos.get_favorites()
    playable_titles = _playable_titles(favorites)
    if favorite_title.casefold() not in playable_titles:
        raise HTTPException(
            status_code=409,
            detail=(
                f"{favorite_title} does not expose a queueable Sonos resource. "
                "Choose a playlist/album favorite or a Sonos saved playlist instead."
            ),
        )

    started = await _run_guest_audio(
        request,
        MANUAL_QUEUE_DIMENSIONS,
        reason="guest_vibe_play",
        operation=lambda: sonos.play_favorite(favorite_title),
    )
    if not started:
        raise HTTPException(
            status_code=502,
            detail=f"Couldn't start '{favorite_title}' — favorite missing or unplayable",
        )

    automation = getattr(request.app.state, "automation", None)
    held = await _guest_hold(automation, "social")

    logger.info(
        "Guest activated vibe '%s' → favorite '%s' from %s",
        name, favorite_title,
        request.client.host if request.client else "unknown",
    )

    return {
        "status": "ok" if held else "partial",
        "hold_applied": held,
        "vibe": GUEST_VIBE_LABELS[name],
        "playlist": favorite_title,
        "cooldown_seconds": GUEST_VIBE_COOLDOWN_SECONDS,
    }


async def _claim_guest_sonos_slot() -> None:
    global _last_guest_sonos_at
    async with _guest_sonos_lock:
        now = time.monotonic()
        elapsed = now - _last_guest_sonos_at
        if elapsed < GUEST_SONOS_COOLDOWN_SECONDS:
            raise HTTPException(
                status_code=429,
                detail="Slow down a sec",
                headers={"Retry-After": "1"},
            )
        _last_guest_sonos_at = now


@router.post("/sonos/volume/{direction}", dependencies=[Depends(require_api_key)])
async def guest_sonos_volume(direction: str, request: Request) -> dict:
    """Adjust Sonos by one bounded step; guests cannot choose arbitrary volume."""
    if direction not in {"up", "down"}:
        raise HTTPException(status_code=400, detail="Direction must be up or down")
    await _claim_guest_sonos_slot()
    sonos = getattr(request.app.state, "sonos", None)
    if not sonos or not sonos.connected:
        raise HTTPException(status_code=503, detail="Sonos not connected")
    async def _manual_guest_volume() -> tuple[bool, int]:
        status = await sonos.get_status()
        current = status.get("volume")
        if type(current) is not int or not 0 <= current <= 100:
            raise HTTPException(status_code=502, detail="Sonos volume unavailable")
        if direction == "up":
            target = min(current + GUEST_SONOS_VOLUME_STEP, GUEST_SONOS_VOLUME_CEILING)
            if target <= current or target < GUEST_SONOS_VOLUME_FLOOR:
                return True, current
        else:
            target = max(current - GUEST_SONOS_VOLUME_STEP, GUEST_SONOS_VOLUME_FLOOR)
            if target >= current or target > GUEST_SONOS_VOLUME_CEILING:
                return True, current
        return await sonos.set_volume(target), target

    ok, target = await _run_guest_audio(
        request,
        MANUAL_VOLUME_DIMENSIONS,
        reason="guest_volume",
        operation=_manual_guest_volume,
    )
    if not ok:
        raise HTTPException(status_code=502, detail="Couldn't change Sonos volume")
    return {"status": "ok", "volume": target}


@router.post("/sonos/{action}", dependencies=[Depends(require_api_key)])
async def guest_sonos_transport(action: str, request: Request) -> dict:
    """Expose only play, pause, and next through the guest capability."""
    if action not in {"play", "pause", "next"}:
        raise HTTPException(status_code=400, detail="Unsupported guest Sonos action")
    await _claim_guest_sonos_slot()
    sonos = getattr(request.app.state, "sonos", None)
    if not sonos or not sonos.connected:
        raise HTTPException(status_code=503, detail="Sonos not connected")
    async def _manual_guest_transport() -> bool:
        if action == "play":
            return await sonos.play()
        if action == "pause":
            return await sonos.pause()
        return await sonos.next_track()

    ok = await _run_guest_audio(
        request,
        MANUAL_TRANSPORT_DIMENSIONS,
        reason=f"guest_{action}",
        operation=_manual_guest_transport,
    )
    if not ok:
        raise HTTPException(status_code=502, detail="Sonos command failed")
    return {"status": "ok", "action": action}


@router.post("/kitchen", dependencies=[Depends(require_api_key)])
async def guest_kitchen(body: KitchenRequest, request: Request) -> dict:
    """Toggle only the L3/L4 kitchen pair, restoring from a safelisted scene."""
    hue = request.app.state.hue
    _check_hue_available(hue)
    states: dict[str, dict]
    if body.enabled:
        if not body.scene or body.scene not in GUEST_SCENE_WHITELIST:
            raise HTTPException(status_code=400, detail="A valid active scene is required")
        preset = SCENE_PRESETS[GUEST_SCENE_WHITELIST[body.scene]]
        states = {light_id: preset["lights"][light_id] for light_id in ("3", "4")}
    else:
        states = {"3": {"on": False}, "4": {"on": False}}

    automation = getattr(request.app.state, "automation", None)
    for light_id, state in states.items():
        if not await hue.set_light(light_id, state):
            raise HTTPException(status_code=502, detail="Kitchen light update failed")
        if automation:
            automation.mark_light_manual(light_id, state)
            await automation.persist_manual_light_ownership()
    return {"status": "ok", "enabled": body.enabled}


@router.post("/handback", dependencies=[Depends(require_api_key)])
async def guest_handback(request: Request) -> dict:
    """Clear any guest-set manual override and return to host's automation.

    No cooldown — pressing twice is a harmless no-op on an already-cleared
    override. Tagged source="guest_handback" so journalctl distinguishes
    "guest pressed Hand It Back" from "host pressed Auto on the kiosk"
    (which lands as source=`api:<LAN-IP>`).
    """
    automation = getattr(request.app.state, "automation", None)
    if not automation:
        raise HTTPException(
            status_code=503, detail="Automation engine not initialized"
        )
    if getattr(automation, "override_source", None) != "guest":
        raise HTTPException(
            status_code=409, detail="Guest no longer owns the active override"
        )
    await automation.clear_override(source="guest_handback")
    logger.info(
        "Guest handed control back from %s",
        request.client.host if request.client else "unknown",
    )
    return {"status": "ok"}


@router.post("/effect/{name}", dependencies=[Depends(require_api_key)])
async def activate_guest_effect(name: str, request: Request) -> dict:
    """Layer a v2 effect overlay on the active scene, or stop it.

    `name` ∈ {candle, sparkle, stop}. All-lights only (per the v2 service
    today). Mutual exclusivity is enforced client-side: tapping the active
    chip again sends 'stop'; switching effects sends the new name (which
    replaces).
    """
    global _last_guest_effect_at

    if name != "stop" and name not in GUEST_OVERLAY_EFFECTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown overlay effect '{name}'. Pick one of: "
                   f"{', '.join(sorted(GUEST_OVERLAY_EFFECTS))} or 'stop'",
        )

    hue_v2 = getattr(request.app.state, "hue_v2", None)
    effect_manager = getattr(request.app.state, "effect_manager", None)
    automation = getattr(request.app.state, "automation", None)

    async with _guest_effect_lock:
        now = time.monotonic()
        elapsed = now - _last_guest_effect_at
        if elapsed < GUEST_EFFECT_COOLDOWN_SECONDS:
            retry_after = int(GUEST_EFFECT_COOLDOWN_SECONDS - elapsed) + 1
            raise HTTPException(
                status_code=429,
                detail=f"Cooling down — try again in {retry_after}s",
                headers={"Retry-After": str(retry_after)},
            )
        _last_guest_effect_at = now

    if not hue_v2 or effect_manager is None or automation is None:
        raise HTTPException(status_code=503, detail="Hue v2 service not available")

    success = await effect_manager.reconcile(
        None if name == "stop" else name,
        establish_safety=lambda release_ids: automation.establish_effect_release(
            None, 4, release_ids,
        ),
    )
    if not success:
        raise HTTPException(
            status_code=409,
            detail="Guest effect aborted: safe effect release not established",
        )

    logger.info(
        "Guest set overlay effect '%s' from %s",
        name,
        request.client.host if request.client else "unknown",
    )
    return {
        "status": "ok",
        "effect": name,
        "cooldown_seconds": GUEST_EFFECT_COOLDOWN_SECONDS,
    }


async def _apply_brightness_steps(
    request: Request, steps: int
) -> dict:
    """Apply N ±10% brightness steps to every on-light in one shot.

    Positive = brighter, negative = dimmer. Compounds the same per-step
    transformation as `/brightness/up`/`/brightness/down` (multiplicative
    with the GUEST_BRIGHTNESS_MIN_STEP perceptibility floor) so a 3-step
    batch lands at the same place 3 sequential up taps would.

    Claim manual ownership only for confirmed bridge writes.
    Raises 503 if the Hue bridge isn't reachable (not-connected OR breaker open).
    """
    hue = request.app.state.hue
    _check_hue_available(hue)

    automation = getattr(request.app.state, "automation", None)
    mode_mult = 1.0
    if automation:
        mode_mult = automation._mode_brightness.get(automation.current_mode, 1.0)
    ceiling = max(1, min(254, int(254 * mode_mult)))

    sign = 1 if steps > 0 else -1
    n_steps = abs(steps)
    multiplicative_delta = GUEST_BRIGHTNESS_STEP - 1.0  # 0.10

    lights = await hue.get_all_lights()
    updated: list[dict] = []
    failed = []
    for light in lights:
        current = light.get("bri")
        # Hue reports zero for unavailable brightness. Never brighten a dim request.
        if not light.get("on") or type(current) is not int or not 1 <= current <= 254:
            continue
        if sign > 0 and current >= ceiling:
            continue
        # Compound N times rather than `current * 1.10**N` so the
        # GUEST_BRIGHTNESS_MIN_STEP floor still kicks in at each step —
        # ensures perceptibility at low bri even on multi-step jumps.
        for _ in range(n_steps):
            delta = max(GUEST_BRIGHTNESS_MIN_STEP, round(current * multiplicative_delta))
            current = max(1, min(ceiling, current + sign * delta))
        if current == light["bri"]:
            continue
        light_id = light["light_id"]
        if await hue.set_light(light_id, {"bri": current}) is not True:
            failed.append(light_id)
            continue
        # Stamp manual override so the engine's next 60s tick doesn't
        # revert the tweak. The guest's existing override (set when they
        # picked the scene) keeps the mode pinned; this stamp keeps the
        # specific bri value pinned.
        if automation:
            automation.mark_light_manual(light_id)
            await automation.persist_manual_light_ownership()
        updated.append({"id": light_id, "bri": current})

    if failed and not updated:
        raise HTTPException(status_code=502, detail="No brightness changes were confirmed")
    logger.info(
        "Guest brightness %+d confirmed on %d lights, %d failed (ceiling=%d) from %s",
        steps, len(updated), len(failed), ceiling,
        request.client.host if request.client else "unknown",
    )
    return {
        "status": "partial" if failed else "ok",
        "updated": updated,
        "failed": failed,
        "ceiling": ceiling,
    }


async def _claim_guest_brightness_slot() -> None:
    global _last_guest_brightness_at
    async with _guest_brightness_lock:
        now = time.monotonic()
        elapsed = now - _last_guest_brightness_at
        if elapsed < GUEST_BRIGHTNESS_COOLDOWN_SECONDS:
            retry_after = max(1, int(GUEST_BRIGHTNESS_COOLDOWN_SECONDS - elapsed) + 1)
            raise HTTPException(
                status_code=429,
                detail="Slow down a sec",
                headers={"Retry-After": str(retry_after)},
            )
        _last_guest_brightness_at = now


# Card-fill drag on /guest/vibe can span multiple levels in a single
# gesture; sequential up/down calls would chain 6 × 800ms = ~5s for a
# −3→+3 swing. This endpoint applies the whole delta in one POST. Same
# cooldown as up/down so spamming the gesture is still rate-limited.
GUEST_BRIGHTNESS_STEP_CAP = 6


@router.post("/brightness/step/{delta}", dependencies=[Depends(require_api_key)])
async def step_guest_brightness(delta: int, request: Request) -> dict:
    """Apply N ±10% brightness steps in one shot (delta ∈ -6..+6).

    Powers the /guest/vibe card-fill drag: frontend tracks its own level
    state and posts the resulting `target − current` on release. Same
    cooldown + same per-step semantics as `/brightness/up`/`/down`, so
    a multi-step batch lands where N sequential taps would.
    """
    if not -GUEST_BRIGHTNESS_STEP_CAP <= delta <= GUEST_BRIGHTNESS_STEP_CAP:
        raise HTTPException(
            status_code=400,
            detail=f"Delta must be in -{GUEST_BRIGHTNESS_STEP_CAP}..+{GUEST_BRIGHTNESS_STEP_CAP}",
        )

    await _claim_guest_brightness_slot()

    if delta == 0:
        return {"status": "ok", "delta": 0, "updated": [], "failed": [], "ceiling": None}

    return {"delta": delta, **await _apply_brightness_steps(request, delta)}


@router.post("/brightness/{direction}", dependencies=[Depends(require_api_key)])
async def adjust_guest_brightness(direction: str, request: Request) -> dict:
    """Bump every on-light's brightness ±10%, clamped to the mode ceiling.

    `direction` ∈ {up, down}. Multiplicative — each tap is `bri × 1.10` or
    `bri / 1.10`. Ceiling = `min(254, floor(254 × mode_multiplier))` where
    multiplier comes from `mode_brightness_config[current_mode]` (default 1.0).
    Off-lights are skipped — guests don't get to turn lights ON via this knob.
    """
    if direction not in {"up", "down"}:
        raise HTTPException(
            status_code=400,
            detail="Direction must be 'up' or 'down'",
        )

    await _claim_guest_brightness_slot()

    sign = 1 if direction == "up" else -1
    return {"direction": direction, **await _apply_brightness_steps(request, sign)}


@router.post("/toast", dependencies=[Depends(require_api_key)])
async def speak_guest_toast(body: ToastRequest, request: Request) -> dict:
    """Speak a guest-submitted toast through Sonos with a sparkle flourish.

    Composes "From {name}: {message}" if a name was provided, otherwise
    speaks the bare message. Wraps `TTSService.speak()` which already
    handles Sonos duck-and-resume. Sparkle runs concurrently for the
    duration of the speech to give a real "everyone listen" moment;
    if a guest had +Sparkle as a scene overlay before the toast, that
    overlay will end with the toast (re-tap +Sparkle to restore it).

    Returns 429 (with Retry-After) when the cooldown is still active,
    503 when TTS or Sonos can't run.
    """
    global _last_guest_toast_at

    async with _guest_toast_lock:
        now = time.monotonic()
        elapsed = now - _last_guest_toast_at
        if elapsed < GUEST_TOAST_COOLDOWN_SECONDS:
            retry_after = int(GUEST_TOAST_COOLDOWN_SECONDS - elapsed) + 1
            raise HTTPException(
                status_code=429,
                detail=f"Cooling down — try again in {retry_after}s",
                headers={"Retry-After": str(retry_after)},
            )
        _last_guest_toast_at = now

    message = body.message.strip()
    name = body.name.strip() if body.name else None
    if not message:
        raise HTTPException(status_code=400, detail="Message cannot be empty")
    text = f"From {name}: {message}" if name else message

    tts = getattr(request.app.state, "tts", None)
    if not tts:
        raise HTTPException(status_code=503, detail="TTS service not initialized")

    effect_manager = getattr(request.app.state, "effect_manager", None)
    automation = getattr(request.app.state, "automation", None)

    # Sparkle flourish uses the same safe transition boundary as every other
    # effect lifecycle path. If safety cannot be established, the toast still
    # speaks without lighting rather than risking a flash.
    if effect_manager is not None and automation is not None:
        try:
            await effect_manager.reconcile(
                "sparkle",
                establish_safety=lambda release_ids: (
                    automation.establish_effect_release(
                        None, 4, release_ids,
                    )
                ),
            )
        except Exception:
            logger.warning("Couldn't start sparkle for toast", exc_info=True)

    try:
        spoken = await tts.speak(
            text,
            volume=GUEST_TOAST_VOLUME,
            manual_source="guest",
            manual_reason="guest_toast_tts",
        )
    finally:
        if effect_manager is not None and automation is not None:
            try:
                await effect_manager.reconcile(
                    None,
                    establish_safety=lambda release_ids: (
                        automation.establish_effect_release(
                            None, 4, release_ids,
                        )
                    ),
                )
            except Exception:
                logger.warning("Couldn't stop sparkle after toast", exc_info=True)

    if not spoken:
        raise HTTPException(
            status_code=503, detail="Sonos couldn't play the toast — try again"
        )

    logger.info(
        "Guest toast '%s' (name=%s, %d chars) spoken from %s",
        message[:60], name or "-", len(message),
        request.client.host if request.client else "unknown",
    )
    return {
        "status": "ok",
        "spoken": text,
        "cooldown_seconds": GUEST_TOAST_COOLDOWN_SECONDS,
    }
