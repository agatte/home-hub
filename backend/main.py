"""
Home Hub — FastAPI application.

Single backend that controls Hue lights, Sonos speaker, runs automation engine,
and serves the React frontend.

Startup / shutdown logic lives in ``backend.bootstrap`` — this module
focuses on app construction, middleware, and routing only.
"""
import asyncio
import ipaddress
import json
import logging
import re
from pathlib import Path, PurePosixPath
from typing import Optional
from urllib.parse import unquote

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import TypeAdapter, ValidationError
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from backend.api.auth import TUNNEL_ORIGIN_HEADER, TUNNEL_ORIGIN_VALUE
from backend.api.desk_diagnostics import router as desk_diagnostics_router
from backend.api.operations_diagnostics import router as operations_diagnostics_router
from backend.api.routine_release import router as routine_release_router
from backend.api.night_mail import router as night_mail_router
from backend.api.night_mail_game import router as night_mail_game_router
from backend.api.routes.automation import router as automation_router
from backend.api.routes.health import router as health_router
from backend.api.routes.sleep_evidence import router as sleep_evidence_router
from backend.api.routes.host import router as host_router
from backend.api.routes.hue_fixtures import router as hue_fixtures_router
from backend.api.routes.lights import router as lights_router
from backend.api.routes.music import router as music_router
from backend.api.routes.routines import router as routines_router
from backend.api.routes.scenes import router as scenes_router
from backend.api.routes.sonos import router as sonos_router
from backend.api.routes.plants import router as plants_router
from backend.api.routes.bar import router as bar_router
from backend.api.routes.analytics import router as analytics_router
from backend.api.routes.events import router as events_router
from backend.api.routes.gameday import router as gameday_router
from backend.api.routes.guest import router as guest_router
from backend.api.routes.journal import router as journal_router
from backend.api.routes.rules import router as rules_router
from backend.api.routes.pihole import router as pihole_router
from backend.api.routes.vitals import router as vitals_router
from backend.api.routes.weather import router as weather_router
from backend.api.routes.ambient import router as ambient_router
from backend.api.routes.learning import router as learning_router
from backend.api.routes.camera import router as camera_router
from backend.api.routes.debug import router as debug_router
from backend.api.routes.notification import router as notification_router
from backend.api.routes.remediation import router as remediation_router
from backend.api.routes.personality import router as personality_router
from backend.api.routes.presence import router as presence_router
from backend.bootstrap import lifespan
from backend.config import DATA_DIR, PROJECT_ROOT, STATIC_DIR, TTS_DIR, settings

# Empty DSN explicitly disables nonproduction ingestion, including SDK env fallback.
# Disable outbound HTTPX instrumentation independently of tracing: it adds URLs
# to error breadcrumbs even when traces_sample_rate is zero.
import sentry_sdk  # noqa: E402
from sentry_sdk.integrations.httpx import HttpxIntegration  # noqa: E402
from backend.utils.sentry_privacy import redact_http_client_breadcrumbs  # noqa: E402

sentry_sdk.init(
    dsn=settings.SENTRY_DSN if settings.APP_ENV == "production" else "",
    environment=settings.APP_ENV,
    traces_sample_rate=0.0,
    send_default_pii=False,
    include_local_variables=False,
    disabled_integrations=[HttpxIntegration],
    before_send=redact_http_client_breadcrumbs,
)

FRONTEND_DIST = PROJECT_ROOT / settings.FRONTEND_BUILD
from backend.schemas.ws import (
    LightCommand,
    LightCommandData,
    SonosCommand,
    SonosCommandData,
    WSCommand,
)
from backend.services.hue_service import HueService
from backend.services.light_state_calculator import ALL_LIGHT_IDS
from backend.services.ws_manual_light_guard import dispatch_manual_light, logger as manual_light_logger
from backend.services.sonos_service import SonosService
from backend.services.tracing import (
    coerce_inbound_id,
    new_request_id,
    request_id_var,
)
from backend.api.apartment_motion import router as apartment_motion_router
from backend.api.presence_lite import router as presence_lite_router
from backend.api.apartment_walkthrough import router as apartment_walkthrough_router
from backend.api.owner_session import (
    router as owner_router, send_state_if_authorized, valid_same_origin_owner_read, valid_session,
)
from backend.services.websocket_manager import SEND_TIMEOUT_SECONDS, WebSocketManager

app_logger = logging.getLogger("home_hub.main")

# Pre-built adapter for the discriminated WS-command union — caching the
# TypeAdapter avoids rebuilding validation machinery on every frame.
_WS_COMMAND_ADAPTER: TypeAdapter[WSCommand] = TypeAdapter(WSCommand)


# --- Per-connection WebSocket rate limit -------------------------------------
#
# slowapi only binds to HTTP handlers; WebSockets need their own bucket.
# Today the WS is LAN-only (the tunnel proxy doesn't declare WS upgrade
# methods, so it's not publicly reachable). But the kiosk drags a slider
# faster than the bridge can ack, and a future remote-app feature might
# expose the WS through a tunneled path — either way, a small in-memory
# token bucket per client is cheap insurance.
#
# Implementation: track timestamps of the last N commands per WS object.
# 30 commands per 10 seconds is generous enough for slider drags (which
# emit ~20/s during a fast sweep) without leaving the door open to
# unlimited abuse.
import time  # noqa: E402
from collections import deque  # noqa: E402

_WS_RATE_LIMIT_WINDOW = 10.0  # seconds
_WS_RATE_LIMIT_MAX = 30       # commands per window


def _ws_rate_limit_check(bucket: deque[float]) -> bool:
    """Slide the window, return True if the command should be ALLOWED.

    Mutates `bucket` in place — call once per inbound command. The deque
    is bounded by the time window, not by maxlen; max-window-size is
    `_WS_RATE_LIMIT_MAX` items so it stays small.
    """
    now = time.monotonic()
    cutoff = now - _WS_RATE_LIMIT_WINDOW
    while bucket and bucket[0] < cutoff:
        bucket.popleft()
    if len(bucket) >= _WS_RATE_LIMIT_MAX:
        return False
    bucket.append(now)
    return True


# Rate limiter — prevents abuse from rogue LAN clients
from backend.rate_limit import limiter  # noqa: E402 — after route imports to avoid circular

app = FastAPI(
    title="Home Hub",
    description="Unified home automation dashboard — Hue lights, Sonos, smart automation.",
    version="2.0.0",
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS — allow frontend dev server, kiosk, and local network clients
_CORS_ORIGINS = [
    "http://localhost:8000",
    "http://localhost:3001",
    "http://127.0.0.1:8000",
    "http://192.168.86.210:8000",   # Latitude kiosk (production)
    "http://192.168.86.30:8000",    # Windows dev machine
    "http://192.168.86.30:3001",    # Vite dev server
    "http://192.168.86.209:8000",   # Android tablet
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_id_middleware(request, call_next):
    """
    Stamp every HTTP request with a correlation ID.

    Trusts an inbound X-Request-ID if it looks sane (printable, no
    whitespace, ≤64 chars); otherwise generates a fresh one. The ID
    rides into a ContextVar that the logging filter reads, and back
    out as a response header so callers can correlate end-to-end.
    """
    rid = coerce_inbound_id(request.headers.get("X-Request-ID"))
    token = request_id_var.set(rid)
    try:
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        return response
    finally:
        request_id_var.reset(token)


# Conservative CSP for the kiosk. Tighten over time:
#   - `'unsafe-inline'` on style-src is needed for Svelte component-scoped
#     inline styles + style="..." attributes in templates. SvelteKit 2 can
#     run without it if every component is refactored — out of scope here.
#   - `'unsafe-inline'` on script-src is needed because adapter-static
#     emits the SvelteKit hydration bootstrap as a literal inline <script>
#     block in build/index.html (the `__sveltekit_*` IIFE that fires
#     kit.start). Without it, every browser refuses to hydrate the page
#     and the kiosk goes black — happened once 2026-05-17. Phase-2 fix is
#     `kit.csp` in svelte.config.js (mode: 'hash') feeding hashes to this
#     middleware; not done yet because adapter-static's fallback-index
#     emit path needs verification first.
#   - `'self' blob:` on worker-src is for Threlte/three.js on /gameday.
#   - connect-src includes ws: for the in-page WebSocket (same-origin
#     covered by 'self' on modern browsers, but ws: makes it explicit).
#   - object-src 'none' + base-uri 'self' + form-action 'self' +
#     frame-ancestors 'none' close the legacy holes browsers leave open.
# When a console violation appears in production, copy the directive that
# fired and adjust here; don't blanket-allow 'unsafe-eval' or '*' sources.
_CSP = (
    "default-src 'self'; "
    "img-src 'self' data: blob:; "
    "style-src 'self' 'unsafe-inline'; "
    "script-src 'self' 'unsafe-inline'; "
    "connect-src 'self' ws: wss:; "
    "font-src 'self' data:; "
    "media-src 'self'; "
    "worker-src 'self' blob:; "
    "frame-src 'self' https://plant-care-app-gamma.vercel.app; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

_BAR_CSP_HOST_RE = re.compile(r"^[A-Za-z0-9.-]+$")


def _bar_csp_host(host: str) -> Optional[str]:
    """Return a CSP-safe host literal, or None for malformed Host input."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        normalized = host.rstrip(".").lower()
        return normalized if normalized and _BAR_CSP_HOST_RE.fullmatch(normalized) else None
    # Scoped IPv6 zone identifiers are unnecessary for HomeHub and Python's
    # ipaddress accepts arbitrary zone text. Never reflect them into CSP.
    if address.version == 6 and "%" in host:
        return None
    return f"[{address.compressed}]" if address.version == 6 else address.compressed


def _host_header_hostname(host_header: str) -> Optional[str]:
    """Extract a hostname from the raw HTTP Host header without URL rebuilding."""
    value = host_header.strip()
    if not value:
        return None
    if value.startswith("["):
        closing = value.find("]")
        if closing <= 1:
            return None
        hostname = value[1:closing]
        suffix = value[closing + 1 :]
        if suffix:
            if not suffix.startswith(":"):
                return None
            port = suffix[1:]
            if not port.isdigit() or not 0 < int(port) <= 65535:
                return None
        return hostname
    if "[" in value or "]" in value or value.count(":") > 1:
        return None
    if ":" not in value:
        return value
    hostname, port = value.rsplit(":", 1)
    if not hostname or not port.isdigit() or not 0 < int(port) <= 65535:
        return None
    return hostname


def _home_csp_for_request(request) -> str:
    """Allow the fixed Plants origin and Home Bar on this HomeHub host:8001."""
    hostname = _host_header_hostname(request.headers.get("host", ""))
    host = _bar_csp_host(hostname or "")
    if not host:
        return _CSP
    return _CSP.replace(
        "frame-src 'self' https://plant-care-app-gamma.vercel.app;",
        f"frame-src 'self' http://{host}:8001 https://plant-care-app-gamma.vercel.app;",
    )


@app.middleware("http")
async def security_headers_middleware(request, call_next):
    """
    Apply defense-in-depth response headers to every response.

    These are belt-and-suspenders on top of the LAN/tunnel auth model:
    they harden the browser side so an attacker who somehow gets a
    response served back can't pivot it into XSS, clickjacking, MIME
    sniffing, or referrer leakage. HSTS is only sent on tunnel-origin
    responses — over plain-HTTP LAN it's a no-op (browsers ignore HSTS
    on non-HTTPS) and sending it on LAN would just be confusing
    in dev tools.
    """
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault(
        "Referrer-Policy", "strict-origin-when-cross-origin"
    )
    # Only a direct HTTPS owner document may ask for local room metering.
    household = (
        request.url.path.rstrip("/") == "/quiet-atlas/household"
        and request.method == "GET" and request.url.scheme == "https"
        and TUNNEL_ORIGIN_HEADER not in request.headers
        and response.status_code == 200
        and response.headers.get("content-type", "").startswith("text/html")
        and (valid_session(request) or valid_same_origin_owner_read(request))
    )
    if household:
        response.headers["Cache-Control"] = "private, no-store"
    response.headers.setdefault(
        "Permissions-Policy",
        "camera=(), microphone=(self), geolocation=()" if household
        else "camera=(), microphone=(), geolocation=()",
    )
    response.headers.setdefault(
        "Content-Security-Policy", _home_csp_for_request(request)
    )
    is_tunnel = (
        request.headers.get("X-Tunnel-Origin", "").strip().lower()
        == "cloudflare"
    )
    if is_tunnel:
        response.headers.setdefault(
            "Strict-Transport-Security",
            "max-age=31536000; includeSubDomains",
        )
    return response


# Mount static files (TTS audio, ambient sounds, frontend build)
STATIC_DIR.mkdir(parents=True, exist_ok=True)
TTS_DIR.mkdir(parents=True, exist_ok=True)
(STATIC_DIR / "ambient").mkdir(parents=True, exist_ok=True)
# Long-form user-curated ambient MP3s live in data/ambient/ (gitignored).
# Mount under a distinct URL so the service can resolve files to the right
# prefix without filename collisions on the wire. check_dir=False makes the
# mount idempotent when the dir doesn't yet exist (fresh checkout).
(DATA_DIR / "ambient").mkdir(parents=True, exist_ok=True)
app.mount(
    "/static/ambient-long",
    StaticFiles(directory=str(DATA_DIR / "ambient"), check_dir=False),
    name="ambient-long",
)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Routes
app.include_router(health_router)
app.include_router(sleep_evidence_router)
app.include_router(host_router)
app.include_router(owner_router)
app.include_router(night_mail_router)
app.include_router(night_mail_game_router)
app.include_router(apartment_walkthrough_router)
app.include_router(apartment_motion_router)
app.include_router(presence_lite_router)
app.include_router(lights_router)
app.include_router(hue_fixtures_router)
app.include_router(scenes_router)
app.include_router(sonos_router)
app.include_router(automation_router)
app.include_router(desk_diagnostics_router)
app.include_router(operations_diagnostics_router)
app.include_router(routine_release_router)
app.include_router(music_router)
app.include_router(weather_router)
app.include_router(pihole_router)
app.include_router(plants_router)
app.include_router(bar_router)
app.include_router(routines_router)
app.include_router(events_router)
app.include_router(analytics_router)
app.include_router(gameday_router)
app.include_router(guest_router)
app.include_router(journal_router)
app.include_router(rules_router)
app.include_router(ambient_router)
app.include_router(learning_router)
app.include_router(camera_router)
app.include_router(vitals_router)
app.include_router(debug_router)
app.include_router(notification_router)
app.include_router(remediation_router)
app.include_router(personality_router)
app.include_router(presence_router)

# Unknown API/admin paths are terminal misses. Historically these fell through
# to the Pi-hole wildcard proxy (and then the SPA), which widened HomeHub into
# an unintended localhost routing surface. Typed /api/pihole/* routes above
# remain the only Pi-hole HTTP integration exposed by this app.
_API_MISS_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"]


@app.api_route("/api", methods=_API_MISS_METHODS, include_in_schema=False)
@app.api_route("/api/{path:path}", methods=_API_MISS_METHODS, include_in_schema=False)
@app.api_route("/admin", methods=_API_MISS_METHODS, include_in_schema=False)
@app.api_route("/admin/{path:path}", methods=_API_MISS_METHODS, include_in_schema=False)
async def reject_unmatched_backend_path() -> None:
    raise HTTPException(status_code=404, detail="Not Found")


def _resolve_frontend_candidate(path: str, root: Path = FRONTEND_DIST) -> Path:
    """Resolve an SPA path only when its canonical target stays under *root*.

    Starlette decodes the URL path before route dispatch, but a double-encoded
    traversal can still leave a percent-encoded segment behind. Decode a few
    bounded rounds, reject Windows/alternate-separator absolute forms, then use
    Path.resolve() + relative_to() so prefix siblings and existing symlink
    escapes cannot pass a string-prefix check. Missing *safe* paths are allowed
    through so the caller can serve index.html for client-side SPA routes.
    """
    decoded = path
    for _ in range(4):
        next_value = unquote(decoded)
        if next_value == decoded:
            break
        decoded = next_value

    if "\x00" in decoded or "\\" in decoded or ":" in decoded:
        raise ValueError("unsafe frontend path")

    pure = PurePosixPath(decoded)
    if pure.is_absolute() or any(part == ".." for part in pure.parts):
        raise ValueError("unsafe frontend path")

    root_resolved = root.resolve()
    candidate = root_resolved.joinpath(
        *(part for part in pure.parts if part not in ("", "."))
    ).resolve(strict=False)
    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError("frontend path escaped build root") from exc
    return candidate


async def serve_frontend(path: str) -> FileResponse:
    """Serve safe packaged files; safe misses fall through to index.html."""
    try:
        file_path = _resolve_frontend_candidate(path, FRONTEND_DIST)
        if file_path.is_file():
            return FileResponse(str(file_path))
        index_path = _resolve_frontend_candidate("index.html", FRONTEND_DIST)
        if index_path.is_file():
            return FileResponse(str(index_path))
    except (OSError, RuntimeError, ValueError):
        pass
    raise HTTPException(status_code=404, detail="Not Found")


# Serve the SvelteKit static build (must come after API terminal-miss routes).
# Path is controlled by settings.FRONTEND_BUILD (default frontend-svelte/build).
if FRONTEND_DIST.exists():
    app.mount("/_app", StaticFiles(directory=str(FRONTEND_DIST / "_app")), name="frontend-app")
    app.add_api_route("/{path:path}", serve_frontend, methods=["GET"])


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """
    WebSocket endpoint for real-time state sync.

    Clients receive light_update, sonos_update, connection_status,
    mode_update events. Clients can send light_command, sonos_command messages.

    The optional private-LAN WSS listener must not create a new anonymous
    household-state read surface. Existing HTTP/WS client cohorts on :8000
    retain their previous read behavior; actuator writes still require owner
    authorization for every frame on either transport.
    """
    if getattr(websocket, "scope", {}).get("scheme") == "wss" and not valid_session(websocket):
        await websocket.close(code=1008)
        return

    ws_manager: WebSocketManager = websocket.app.state.ws_manager

    # Connection-scoped correlation ID — frames belong to one ongoing
    # session, so a single ID per connection is the right granularity.
    # The client gets it via connection_status so it can echo it on
    # support tickets; logs across this connection share the tag.
    rid = new_request_id()
    rid_token = request_id_var.set(rid)

    # Per-connection rate-limit bucket (see _ws_rate_limit_check).
    ws_bucket: deque[float] = deque()

    await ws_manager.connect(websocket)

    async def _send_snapshot(message: dict) -> bool:
        """Serialize initial WSS state reads with logout (bounded send)."""
        try:
            allowed = await asyncio.wait_for(
                send_state_if_authorized(websocket, json.dumps(message)),
                timeout=SEND_TIMEOUT_SECONDS,
            )
            if allowed:
                return True
        except Exception:
            pass
        ws_manager.disconnect(websocket)
        try:
            await websocket.close(code=1008)
        except Exception:
            pass
        # Early exit is before the normal receive-loop finally block.
        request_id_var.reset(rid_token)
        return False

    # Send initial connection status
    hue = websocket.app.state.hue
    sonos = websocket.app.state.sonos
    automation = websocket.app.state.automation
    if not await _send_snapshot({
        "type": "connection_status",
        "data": {
            "hue": hue.connected,
            "sonos": sonos.connected,
            "build_id": websocket.app.state.build_id,
            "request_id": rid,
            # No authenticated command writer is available in this fallback.
            "light_command_results": valid_session(websocket),
        },
    }):
        return

    dnd = automation.dnd_status()
    if not await _send_snapshot({
        "type": "mode_update",
        "data": {
            "mode": automation.current_mode,
            "source": automation.mode_source,
            "manual_override": automation.manual_override,
            "override_source": automation.override_source,
            "override_user_owned": automation.override_user_owned,
            "dnd_enabled": dnd["enabled"],
            "dnd_expiry_utc": dnd["expiry_utc"],
            "dnd_minutes_remaining": dnd["minutes_remaining"],
            "time_period": automation.get_time_period(),
            # Fresh source-qualified context on each websocket connection.
            "house_state": automation.house_state,
            "activity": automation.activity,
        },
    }):
        return

    # Send current ambient sound state
    ambient = getattr(websocket.app.state, "ambient_sound", None)
    if ambient:
        if not await _send_snapshot({
            "type": "ambient_update",
            "data": ambient.get_state(),
        }):
            return

    # Send current presence state
    presence = getattr(websocket.app.state, "presence", None)
    if presence:
        if not await _send_snapshot({
            "type": "presence_update",
            "data": presence.get_status(),
        }):
            return

    try:
        while True:
            raw = await websocket.receive_text()

            # Rate-limit BEFORE parsing — a flood of garbage JSON shouldn't
            # cost us the validator allocations either.
            if not _ws_rate_limit_check(ws_bucket):
                try:
                    await websocket.send_text(json.dumps({
                        "type": "rate_limit",
                        "data": {
                            "max": _WS_RATE_LIMIT_MAX,
                            "window_s": _WS_RATE_LIMIT_WINDOW,
                        },
                    }))
                except Exception:
                    pass
                continue

            try:
                message = json.loads(raw)
            except (json.JSONDecodeError, ValueError):
                app_logger.warning("Malformed WebSocket JSON, ignoring")
                continue

            # Revalidate owner identity for every actuator frame; subscriptions stay open.
            if isinstance(message, dict) and (message.get("type") in {"sonos_command", "light_command"} and not valid_session(websocket)):
                if message["type"] == "light_command":
                    manual_light_logger.info("Manual light guard denied: reason=frame_session_invalid")
                data = message.get("data")
                command_id = data.get("command_id") if isinstance(data, dict) else None
                if message["type"] == "light_command" and type(command_id) is str and re.fullmatch(r"[A-Za-z0-9_-]{8,64}", command_id):
                    await websocket.send_text(json.dumps({
                        "type": "light_command_result",
                        "data": {"command_id": command_id, "status": "denied"},
                    }))
                else:
                    await websocket.send_text(json.dumps({
                        "type": "error", "data": {"reason": "unauthorized"},
                    }))
                continue

            try:
                command = _WS_COMMAND_ADAPTER.validate_python(message)
            except ValidationError as e:
                # include_context=False drops `ctx['error']` which holds a
                # ValueError that json.dumps can't serialize.
                details = e.errors(include_url=False, include_context=False)
                app_logger.warning("WebSocket validation failed: %s", details)
                try:
                    await websocket.send_text(json.dumps({
                        "type": "error",
                        "data": {"reason": "validation", "details": details},
                    }))
                    # New clients receive a result even when target validation
                    # fails. Reflect only a tightly validated correlation key,
                    # never unknown client payloads or claimed authority.
                    command_data = message.get("data") if isinstance(message, dict) else None
                    command_id = command_data.get("command_id") if isinstance(command_data, dict) else None
                    if (
                        isinstance(message, dict)
                        and message.get("type") == "light_command"
                        and type(command_id) is str
                        and re.fullmatch(r"[A-Za-z0-9_-]{8,64}", command_id)
                    ):
                        await websocket.send_text(json.dumps({
                            "type": "light_command_result",
                            "data": {"command_id": command_id, "status": "invalid"},
                        }))
                except Exception:
                    pass
                continue

            if isinstance(command, LightCommand):
                status = await _handle_light_command(
                    websocket.app, command.data, ws_manager,
                    context_valid=lambda: valid_session(websocket),
                    direct_owner_valid=lambda: _direct_ws_owner_valid(websocket),
                )
                # Only the originating client receives its correlated receipt.
                # A bridge acknowledgement is not proof of physical completion.
                if command.data.command_id is not None:
                    await websocket.send_text(json.dumps({
                        "type": "light_command_result",
                        "data": {
                            "command_id": command.data.command_id,
                            "light_id": command.data.light_id,
                            "status": status,
                        },
                    }))
            elif isinstance(command, SonosCommand):
                await _handle_sonos_command(websocket.app, command.data)

    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        app_logger.error("WebSocket command failed")
        ws_manager.disconnect(websocket)
    finally:
        request_id_var.reset(rid_token)


def _direct_ws_owner_valid(websocket: WebSocket) -> bool:
    return (
        websocket.headers.get(TUNNEL_ORIGIN_HEADER, "").strip().lower() != TUNNEL_ORIGIN_VALUE
        and valid_session(websocket)
    )


async def _handle_light_command(
    app, data: LightCommandData, ws_manager: WebSocketManager, *,
    context_valid=None, direct_owner_valid=None,
) -> str:
    """Process a validated light control command from a WebSocket client."""
    # The WebSocket client provides a target, never an authority claim.
    # Reuse the engine's serialized final-write boundary and owner generations.
    hue: HueService = app.state.hue
    automation = getattr(app.state, "automation", None)
    light_id = data.light_id
    state = data.model_dump(exclude={"light_id", "command_id", "intent"}, exclude_none=True)
    direct_owner = direct_owner_valid is not None and direct_owner_valid() is True
    individual_owner = data.intent == "individual_fixture" and direct_owner
    # The kitchen Together buttons send one plain power request per pendant.
    power_press = direct_owner and (individual_owner or light_id in {"3", "4"}) and (
        state.keys() - {"transitiontime"} == {"on"}
    )
    result = await dispatch_manual_light(
        automation, hue, light_id, state, owner_takeover=True,
        context_valid=direct_owner_valid if individual_owner or power_press else context_valid,
        allow_owner_manual_external_off=individual_owner, direct_power=power_press,
    )
    # Only finite categories. No command ID, session, device name or raw
    # payload. An acknowledgement is a transport receipt, not a lamp reading.
    if state.get("on") is False:
        operation = "off"
    elif state.get("on") is True:
        operation = "on_brightness" if "bri" in state else "on"
    else:
        operation = "brightness" if "bri" in state else "other"
    individual = data.intent == "individual_fixture"
    owner_check = "verified" if individual_owner else "not_verified"
    manual_light_logger.info(
        "WebSocket manual light: fixture=%s operation=%s individual=%s initial_owner=%s status=%s",
        light_id if light_id in ALL_LIGHT_IDS else "invalid", operation, individual,
        owner_check if individual and direct_owner_valid is not None else "not_checked",
        result.status,
    )
    if result.status != "acknowledged":
        return result.status

    # This is a bridge transport ACK, not physical readback.
    before = result.before if any(
        k in state for k in ("bri", "hue", "sat", "ct")
    ) else None

    # No post-write broadcast: the bridge is mid-transition right now and a
    # fresh get_light read returns an intermediate value that the slider
    # would snap to on drag-release. The polling loop already broadcasts
    # state and honors the in-flight window (hue_service.poll_state_loop),
    # and the frontend optimistically patched the local store before this
    # command was sent.

    # Log the manual adjustment (covers bri/hue/sat/ct changes)
    event_logger = getattr(app.state, "event_logger", None)
    if event_logger and before is not None:
        mode = automation.current_mode if automation else None
        try:
            await event_logger.log_light_adjustment(
                light_id=str(light_id),
                light_name=before.get("name"),
                bri_before=before.get("bri") if "bri" in state else None,
                bri_after=state.get("bri"),
                hue_before=before.get("hue") if "hue" in state else None,
                hue_after=state.get("hue"),
                sat_before=before.get("sat") if "sat" in state else None,
                sat_after=state.get("sat"),
                ct_before=before.get("ct") if "ct" in state else None,
                ct_after=state.get("ct"),
                mode_at_time=mode,
                trigger="ws",
            )
        except Exception:
            # Analytics must not turn an acknowledged Hue command into a
            # misleading missing receipt (and a possible user retry).
            app_logger.warning("Manual light event logging unavailable")
    return "acknowledged"


async def _handle_sonos_command(app, data: SonosCommandData) -> None:
    """Process a validated Sonos control command from a WebSocket client."""
    sonos: SonosService = app.state.sonos
    if not sonos.connected:
        return

    action = data.action
    from backend.services.audio_ownership import (
        MANUAL_TRANSPORT_DIMENSIONS,
        MANUAL_VOLUME_DIMENSIONS,
    )
    dimensions = (
        MANUAL_VOLUME_DIMENSIONS
        if action == "volume"
        else MANUAL_TRANSPORT_DIMENSIONS
    )
    from backend.services.music_learning_provenance import (
        capture_owned_music_session,
    )
    ownership = getattr(app.state, "audio_ownership", None)
    intent_revision = ownership.record_manual_intent(dimensions) if ownership else None
    learning_session = (
        await capture_owned_music_session(
            getattr(app.state, "audio_ownership", None)
        )
        if action in {"next", "previous"}
        else None
    )

    async def _manual_ws_operation() -> tuple[bool, Optional[str]]:
        if action == "play":
            return await sonos.play(), "play"
        if action == "pause":
            return await sonos.pause(), "pause"
        if action == "volume":
            # Validator guarantees data.volume is set for volume commands.
            return await sonos.set_volume(data.volume), "volume"
        if action == "next":
            return await sonos.next_track(), "skip"
        return await sonos.previous_track(), "skip"

    ownership = getattr(app.state, "audio_ownership", None)
    if ownership is not None:
        success, event_type = await ownership.run_manual(
            dimensions,
            source="websocket",
            reason=f"manual_ws_{action}",
            operation=_manual_ws_operation,
            intent_revision=intent_revision,
            superseded_result=(False, None),
        )
    else:
        success, event_type = await _manual_ws_operation()

    # Log the manual playback event
    if success and event_type is not None:
        event_logger = getattr(app.state, "event_logger", None)
        automation = getattr(app.state, "automation", None)
        if event_logger:
            mode = automation.current_mode if automation else None
            await event_logger.log_sonos_event(
                event_type=event_type,
                favorite_title=(
                    learning_session.favorite_title
                    if event_type == "skip" and learning_session is not None
                    else None
                ),
                mode_at_time=mode,
                volume=data.volume,
                triggered_by="manual",
                session_id=(
                    learning_session.session_id
                    if event_type == "skip" and learning_session is not None
                    else None
                ),
                ownership_lease_id=(
                    learning_session.ownership_lease_id
                    if event_type == "skip" and learning_session is not None
                    else None
                ),
            )
