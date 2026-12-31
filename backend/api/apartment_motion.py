"""Serve bounded, private animation data from the owner-configured package."""
from __future__ import annotations

import json
import re
import sqlite3
import stat
import struct
import time
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from pathlib import Path
from typing import NoReturn

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.api import apartment_panorama
from backend.api.auth import TUNNEL_ORIGIN_HEADER
from backend.api.owner_session import valid_same_origin_owner_read
from backend.config import settings

_HEADERS = {
    "Cache-Control": "private, no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}
_VERSION = re.compile(r"[0-9a-f]{64}")
_FRAME_ID = re.compile(r"[1-9][0-9]{0,4}")
_SOURCE = re.compile(r"[a-zA-Z0-9_-]{1,32}")
_LIGHT_COLOR = re.compile(r"#[a-fA-F0-9]{6}")
_MAX_CATALOG = 512 * 1024
_MAX_PACKET = 3 * 1024 * 1024
_MAX_FRAME_ID = 20_000
_POWER_MAX_AGE_MS = 8_000
_FIRE_BLOCKS = 15
_FIRE_OFFSETS = struct.Struct("<9I")
_PNG = b"\x89PNG\r\n\x1a\n"


def _unavailable() -> NoReturn:
    raise HTTPException(status_code=404, detail="Not Found", headers=_HEADERS)


async def _require_motion_owner(request: Request) -> None:
    # Keep the synchronous session/cache check on the ASGI event loop with
    # logout. The sync route handlers keep SQLite asset reads in the worker pool.
    # Same-origin fetches may omit Origin, but must carry browser Fetch Metadata.
    if (
        not settings.HOME_HUB_APARTMENT_MOTION_FILE
        or TUNNEL_ORIGIN_HEADER in request.headers
        or request.headers.get("sec-fetch-mode") != "same-origin"
        or request.headers.get("sec-fetch-dest") != "empty"
        or not valid_same_origin_owner_read(request)
    ):
        _unavailable()


router = APIRouter(
    prefix="/api/owner/apartment-motion",
    tags=["owner"],
    dependencies=[Depends(_require_motion_owner)],
    include_in_schema=False,
)


@contextmanager
def _package() -> Iterator[sqlite3.Connection]:
    # Read only the configured immutable file. Request parameters never form paths.
    path = Path(settings.HOME_HUB_APARTMENT_MOTION_FILE)
    if not path.is_absolute() or path.suffix.lower() != ".sqlite3":
        _unavailable()
    try:
        path = path.resolve(strict=True)
        if not stat.S_ISREG(path.stat().st_mode):
            _unavailable()
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro&immutable=1", uri=True)) as db:
            db.execute("PRAGMA trusted_schema = OFF")
            yield db
    except (OSError, RuntimeError, ValueError, sqlite3.Error):
        _unavailable()


def _version(db: sqlite3.Connection, expected: str | None = None) -> str:
    if expected is not None and not _VERSION.fullmatch(expected):
        _unavailable()
    rows = db.execute(
        "SELECT CASE WHEN length(version) = 64 THEN version END FROM metadata LIMIT 2"
    ).fetchall()
    if len(rows) != 1:
        _unavailable()
    value = rows[0][0]
    if not isinstance(value, str) or not _VERSION.fullmatch(value):
        _unavailable()
    if expected is not None and value != expected:
        raise HTTPException(status_code=409, detail="Apartment motion package changed", headers=_HEADERS)
    return value


def read_apartment_power() -> Mapping[str, object]:
    """Read-only observation hook. No authorized live producer is configured."""
    return {}


def _fresh_power(raw: object, now: int) -> dict[str, dict[str, object]]:
    if not isinstance(raw, Mapping):
        return {}
    fresh = {}
    for key in ("desk", "cinema"):
        item = raw.get(key)
        if not isinstance(item, Mapping):
            continue
        state = item.get("state")
        source = item.get("source")
        observed = item.get("observedAt")
        if (
            state in ("on", "off")
            and isinstance(source, str)
            and _SOURCE.fullmatch(source)
            and type(observed) is int
            and 0 <= now - observed <= _POWER_MAX_AGE_MS
        ):
            fresh[key] = {"state": state, "source": source, "observedAt": observed}
    return fresh


def _activity_scene(state) -> dict[str, str]:
    """Illustration only. Never synthesize display readings from activity."""
    from backend.api.routes import host
    from backend.api.routes.automation import _desktop_desk_status

    engine = getattr(state, "automation", None)
    if (engine is None or getattr(state, "travel_armed", False) is not False
            or engine.host_return_hold_active is not False
            or host.STATE_FILE.exists() or host.RETURNING_HOME_STATE_FILE.exists()
            or engine.house_state != "home"):
        return {"scene": "rest", "restMode": "immediate"}
    presence = getattr(state, "presence", None)
    qualified, reason = _desktop_desk_status(presence)
    if qualified:
        return {"scene": "desk"}
    if reason == "zone_conflict":
        return {"scene": "rest"}
    # Latitude reports playback every 15 s. A held Watching mode can outlive
    # playback, so require both accepted ownership and a current positive report.
    context = engine.get_activity_context()
    latest = context.get("process_observations_by_device", {}).get("latitude", {})
    age = latest.get("age_seconds")
    if (context.get("current_activity") == "watching"
            and context.get("current_activity_source_key") == "process:latitude"
            and context.get("current_activity_fresh") is True
            and latest.get("observed_mode") == "watching"
            and type(age) in (int, float) and 0 <= age <= 30):
        return {"scene": "cinema"}
    # A positive location elsewhere is a real transition. Losing a face alone
    # is not. Keep sensor details private and the old scene field compatible.
    if presence is not None and presence.latest_zone(max_age_s=8) in {"bed", "couch"}:
        return {"scene": "rest"}
    return {"scene": "rest", "restMode": "uncertain"}


def _package_version() -> str:
    with _package() as db:
        return _version(db)


@router.get("")
async def apartment_motion_status(
    request: Request,
    observations: Mapping[str, object] = Depends(read_apartment_power),
) -> JSONResponse:
    version = await run_in_threadpool(_package_version)
    await _require_motion_owner(request)
    now = time.time_ns() // 1_000_000
    power = _fresh_power(observations, now)
    result = {"version": version, "now": now, "power": power}
    if not power:
        result.update(_activity_scene(request.app.state))
    return JSONResponse(result, headers=_HEADERS)


def _reject_non_json_constant(_: str) -> NoReturn:
    raise ValueError("Non-JSON constant")


def _lamp_lighting(role: str, report: object) -> dict[str, object] | None:
    if not isinstance(report, Mapping) or report.get("available") is not True:
        return None
    if report.get("on") is False:
        return {"on": False}
    brightness = report.get("brightness")
    if report.get("on") is not True or type(brightness) not in (int, float) or not 0 <= brightness <= 100:
        return None

    effect, ct, points = report.get("effect"), report.get("ct"), report.get("points")
    color = None
    if role == "gradient" and effect == "fire":
        color = {"kind": "fire"}
    elif role != "gradient" or effect == "no_effect":
        if type(ct) is int and 153 <= ct <= 500:
            color = {"kind": "ct", "mirek": ct}
        elif isinstance(points, list) and 1 <= len(points) <= 5 and all(
            isinstance(point, str) and _LIGHT_COLOR.fullmatch(point) for point in points
        ):
            color = {"kind": "srgb", "stops": points}
    return {"on": True, "brightness_pct": brightness, "color": color}


def _lighting_projection(report: object) -> dict[str, object] | None:
    if not isinstance(report, Mapping) or report.get("fresh") is not True:
        return None
    age = report.get("age_s")
    if type(age) not in (int, float) or not 0 <= age < 2:
        return None
    return {
        "age_ms": round(age * 1000),
        "lamps": {
            role: _lamp_lighting(role, report.get(role)) for role in ("shade", "glass", "gradient")
        },
    }


def _lighting_held(state, engine) -> bool:
    from backend.api.routes import host

    return (
        engine is None or getattr(state, "automation", None) is not engine
        or getattr(state, "travel_armed", False) is not False
        or engine.host_return_hold_active is not False
        or host.STATE_FILE.exists() or host.RETURNING_HOME_STATE_FILE.exists()
    )


@router.get("/lighting")
async def apartment_motion_lighting(request: Request) -> JSONResponse:
    """Read grouped Hue observations without coupling to the camera status request."""
    from backend.services.desk_monitor import monitor_for

    await run_in_threadpool(_package_version)
    await _require_motion_owner(request)

    state = request.app.state
    engine = getattr(state, "automation", None)
    lighting = None
    if not _lighting_held(state, engine):
        report = await monitor_for(state).read_hue(state)
        await _require_motion_owner(request)
        if not _lighting_held(state, engine):
            lighting = _lighting_projection(report)
    return JSONResponse({"lighting": lighting}, headers=_HEADERS)


@router.get("/{version}/catalog")
def apartment_motion_catalog(version: str) -> Response:
    with _package() as db:
        _version(db, version)
        row = db.execute(
            "SELECT catalog FROM metadata "
            "WHERE typeof(catalog) = 'text' AND length(CAST(catalog AS BLOB)) BETWEEN 2 AND ?",
            (_MAX_CATALOG,),
        ).fetchone()
        if row is None:
            _unavailable()
        catalog = row[0]
        parsed = json.loads(catalog, parse_constant=_reject_non_json_constant)
        if not isinstance(parsed, dict):
            _unavailable()
        if apartment_panorama.has_panorama(db):
            parsed["panorama"] = True
            catalog = json.dumps(parsed, separators=(",", ":"), allow_nan=False)
            if len(catalog.encode()) > _MAX_CATALOG:
                _unavailable()
    return Response(catalog, media_type="application/json", headers=_HEADERS)


def _frame_ids(value: str) -> tuple[int, ...]:
    if len(value) > 35:
        _unavailable()
    parts = value.split(",")
    if not 1 <= len(parts) <= 6 or any(not _FRAME_ID.fullmatch(part) for part in parts):
        _unavailable()
    ids = tuple(map(int, parts))
    if any(frame_id > _MAX_FRAME_ID for frame_id in ids):
        _unavailable()
    return ids


@router.get("/{version}/frames/{ids}")
def apartment_motion_frames(version: str, ids: str) -> Response:
    frame_ids = _frame_ids(ids)
    unique_ids = tuple(dict.fromkeys(frame_ids))
    placeholders = ",".join("?" for _ in unique_ids)
    header_size = 4 * (len(frame_ids) + 1)
    with _package() as db:
        _version(db, version)
        sizes = dict(
            db.execute(
                f"SELECT id, length(data) FROM frames WHERE id IN ({placeholders}) "
                "AND typeof(data) = 'blob' LIMIT 7",
                unique_ids,
            ).fetchall()
        )
        if (
            set(sizes) != set(unique_ids)
            or any(size < 4 for size in sizes.values())
            or header_size + sum(sizes[frame_id] for frame_id in frame_ids) > _MAX_PACKET
        ):
            _unavailable()
        frames = dict(
            db.execute(
                f"SELECT id, data FROM frames WHERE id IN ({placeholders}) "
                "AND length(data) BETWEEN 4 AND ? LIMIT 7",
                (*unique_ids, _MAX_PACKET - header_size),
            ).fetchall()
        )
    if set(frames) != set(unique_ids) or any(
        not isinstance(image, bytes) or not image.startswith(b"\xff\xd8") or not image.endswith(b"\xff\xd9")
        for image in frames.values()
    ):
        _unavailable()
    offsets = [0]
    for frame_id in frame_ids:
        offsets.append(offsets[-1] + len(frames[frame_id]))
    payload = struct.pack(f"<{len(offsets)}I", *offsets)
    payload += b"".join(frames[frame_id] for frame_id in frame_ids)
    return Response(payload, media_type="application/octet-stream", headers=_HEADERS)


@router.get("/{version}/fire/{codec}/{block}")
def apartment_motion_fire(version: str, codec: str, block: str) -> Response:
    if codec not in ("webp", "png") or block not in {str(index) for index in range(_FIRE_BLOCKS)}:
        _unavailable()
    with _package() as db:
        _version(db, version)
        rows = db.execute(
            "SELECT data FROM fire WHERE codec = ? AND block = ? "
            "AND typeof(data) = 'blob' AND length(data) BETWEEN ? AND ? LIMIT 2",
            (codec, int(block), _FIRE_OFFSETS.size + 1, _MAX_PACKET),
        ).fetchall()
    if len(rows) != 1:
        _unavailable()
    payload = rows[0][0]
    offsets = _FIRE_OFFSETS.unpack_from(payload)
    if (
        offsets[0] != 0
        or offsets[-1] != len(payload) - _FIRE_OFFSETS.size
        or any(start >= end for start, end in zip(offsets, offsets[1:]))
    ):
        _unavailable()
    for start, end in zip(offsets, offsets[1:]):
        image = payload[_FIRE_OFFSETS.size + start:_FIRE_OFFSETS.size + min(end, start + 12)]
        if codec == "png" and not image.startswith(_PNG):
            _unavailable()
        if codec == "webp" and not (image.startswith(b"RIFF") and image[8:12] == b"WEBP"):
            _unavailable()
    return Response(payload, media_type="application/octet-stream", headers=_HEADERS)


apartment_panorama.register(router)
