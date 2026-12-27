"""AI Personality Layer routes — mood readings, calibration, settings, vibe.

Phase A emotion sensing is shadow-log only: read the live mood vector, store
self-report calibration rows against detector readings, and expose 7-day
history. Phase C v1 adds `/vibe` as a constrained text/Siri lighting command
surface; mood-ring actuation remains gated behind Phase B.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api._guards import clamp_client_timestamp, finish_opt_out
from backend.api.auth import require_api_key, source_from_request
from backend.api.routes.routines import load_setting, save_setting
from backend.database import async_session
from backend.models import AppSetting, MoodCalibration, MoodSample
from backend.services.personality.mood_palette import mood_to_hsv

logger = logging.getLogger("home_hub.personality")

router = APIRouter(prefix="/api/personality", tags=["personality"])

# Settings keys live in app_settings so the toggles survive restarts and
# Phase B's mood-ring service can read them independently of the route.
SETTING_PERSONALITY_ENABLED = "personality_enabled"
SETTING_EMOTION_ENABLED = "emotion_enabled"
SETTING_DESKTOP_EMOTION_ENABLED = "desktop_emotion_enabled"
# Independent of desktop_emotion_enabled: presence is "is someone at the
# desk", emotion is "what's their mood." Privacy implications differ
# enough that the user can opt into one without the other.
SETTING_DESKTOP_PRESENCE_ENABLED = "desktop_presence_enabled"
SETTING_MOOD_RING_ENABLED = "mood_ring_enabled"
SETTING_MOOD_RING_LIGHT_ID = "mood_ring_light_id"
SETTING_CALIBRATION_BIAS = "mood_calibration_bias"

# Minimum self-report samples before we fit a per-user bias vector — under
# this we'd be overfitting to noise.
MIN_CALIBRATION_SAMPLES_FOR_BIAS_FIT = 10


def _emotion_service(request: Request):
    return getattr(request.app.state, "emotion_service", None)


# ---------------------------------------------------------------------------
# Mood reading
# ---------------------------------------------------------------------------

@router.get("/mood/current")
async def get_mood_current(request: Request) -> dict:
    """Return the live mood vector or null when stale / disabled."""
    svc = _emotion_service(request)
    if svc is None:
        return {"vector": None, "enabled": False, "reason": "service_unavailable"}
    if not svc.enabled:
        return {"vector": None, "enabled": False, "reason": "emotion_disabled"}
    vec = svc.get_current()
    if vec is None:
        return {
            "vector": None,
            "enabled": True,
            "reason": "no_fresh_face",
        }
    h, s, b = mood_to_hsv(
        vec["valence"], vec["arousal"], vec["focus"], vec["confidence"],
    )
    return {
        "vector": vec,
        "enabled": True,
        "preview_hsv": {"hue": h, "sat": s, "bri": b},
    }


@router.get("/mood/history")
async def get_mood_history(hours: int = 24) -> dict:
    """Return mood_samples rows for the last ``hours`` hours.

    Capped at 168 (7 days) to match the rolling retention window. Returns
    a list of dicts in ascending timestamp order for easy charting.
    """
    hours = max(1, min(168, int(hours)))
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)

    async with async_session() as session:
        result = await session.execute(
            select(
                MoodSample.timestamp, MoodSample.valence, MoodSample.arousal,
                MoodSample.focus, MoodSample.confidence,
            )
            .where(MoodSample.timestamp >= cutoff)
            .order_by(MoodSample.timestamp.asc())
        )
        rows = result.all()

    return {
        "hours": hours,
        "count": len(rows),
        "samples": [
            {
                "timestamp": r.timestamp.isoformat(),
                "valence": r.valence,
                "arousal": r.arousal,
                "focus": r.focus,
                "confidence": r.confidence,
            }
            for r in rows
        ],
    }


# ---------------------------------------------------------------------------
# Calibration
# ---------------------------------------------------------------------------

class CalibrationSubmit(BaseModel):
    """User's self-report against the detector's live reading.

    Sliders run -1..1 for V/A and 0..1 for F. The server rejects
    self-reports outside those ranges. Detector fields are optional — the UI snapshots
    them from /mood/current at form open and posts them back.
    """
    self_valence: float = Field(ge=-1.0, le=1.0)
    self_arousal: float = Field(ge=-1.0, le=1.0)
    self_focus: float = Field(ge=0.0, le=1.0)
    detected_valence: Optional[float] = None
    detected_arousal: Optional[float] = None
    detected_focus: Optional[float] = None
    detected_confidence: Optional[float] = None


@router.post("/calibration", dependencies=[Depends(require_api_key)])
async def post_calibration(payload: CalibrationSubmit) -> dict:
    """Save one self-report row and refit the per-axis bias if enough samples."""
    async with async_session() as session:
        row = MoodCalibration(
            self_valence=payload.self_valence,
            self_arousal=payload.self_arousal,
            self_focus=payload.self_focus,
            detected_valence=payload.detected_valence,
            detected_arousal=payload.detected_arousal,
            detected_focus=payload.detected_focus,
            detected_confidence=payload.detected_confidence,
        )
        session.add(row)
        await session.commit()

    bias = await _maybe_refit_bias()
    return {"status": "ok", "bias": bias}


@router.get("/calibration/history")
async def get_calibration_history(limit: int = 50) -> dict:
    limit = max(1, min(500, int(limit)))
    async with async_session() as session:
        result = await session.execute(
            select(MoodCalibration)
            .order_by(desc(MoodCalibration.timestamp))
            .limit(limit)
        )
        rows = result.scalars().all()

    return {
        "count": len(rows),
        "samples": [
            {
                "timestamp": r.timestamp.isoformat(),
                "self": {"valence": r.self_valence, "arousal": r.self_arousal, "focus": r.self_focus},
                "detected": (
                    {
                        "valence": r.detected_valence,
                        "arousal": r.detected_arousal,
                        "focus": r.detected_focus,
                        "confidence": r.detected_confidence,
                    }
                    if r.detected_valence is not None
                    else None
                ),
            }
            for r in rows
        ],
    }


async def _maybe_refit_bias() -> dict:
    """Compute a per-axis bias = mean(self - detected) over recent samples.

    Only refit once we have at least MIN_CALIBRATION_SAMPLES_FOR_BIAS_FIT
    matched (detector-non-null) self-reports. Bias is persisted to
    app_settings; takes effect at next server restart (when
    ``EmotionService.start()`` calls ``_load_bias()``). Phase B prep
    will add ``await self._load_bias()`` inside ``set_enabled`` for
    live-reload, but Phase A only reloads at boot.
    """
    async with async_session() as session:
        result = await session.execute(
            select(MoodCalibration)
            .where(MoodCalibration.detected_valence.is_not(None))
            .order_by(desc(MoodCalibration.timestamp))
            .limit(200)
        )
        rows = result.scalars().all()

    if len(rows) < MIN_CALIBRATION_SAMPLES_FOR_BIAS_FIT:
        return {
            "valence": 0.0, "arousal": 0.0, "focus": 0.0,
            "samples_used": len(rows),
            "fit": False,
            "reason": f"need_at_least_{MIN_CALIBRATION_SAMPLES_FOR_BIAS_FIT}_samples",
        }

    def _mean_delta(self_attr: str, det_attr: str) -> float:
        deltas = [
            getattr(r, self_attr) - getattr(r, det_attr)
            for r in rows
            if getattr(r, det_attr) is not None
        ]
        return sum(deltas) / len(deltas) if deltas else 0.0

    bias = {
        "valence": max(-0.5, min(0.5, _mean_delta("self_valence", "detected_valence"))),
        "arousal": max(-0.5, min(0.5, _mean_delta("self_arousal", "detected_arousal"))),
        # Focus is one-sided [0, 1] so we cap the magnitude harder.
        "focus": max(-0.3, min(0.3, _mean_delta("self_focus", "detected_focus"))),
    }
    await save_setting(SETTING_CALIBRATION_BIAS, bias)
    return {**bias, "samples_used": len(rows), "fit": True}


# ---------------------------------------------------------------------------
# Blendshape ingest (Phase A — GH#64 dual-source capture)
#
# Latitude camera_service feeds EmotionService.on_blendshape directly via
# its in-process callback. The desktop pc_agent (backend/services/pc_agent/
# emotion_capture.py) runs FaceLandmarker locally and POSTs the same
# 52-float blendshape dict here. Privacy contract: raw frames never cross
# the network; only the derived float dict + confidence + timestamp do.
# Mirrors `camera_service.py` lines 18-25.
# ---------------------------------------------------------------------------

class BlendshapeSubmit(BaseModel):
    """One desktop-captured FaceLandmarker reading."""

    blendshapes: dict[str, float] = Field(..., min_length=1)
    # Note: FaceLandmarker has no top-level detector score. For the desktop
    # source, native FaceLandmarker success uses 1.0; when the full-range
    # BlazeFace fallback supplies presence, its detector score is sent instead.
    # Latitude has its own detector semantics, so do not compare magnitudes
    # across sources for confidence-weighted logic.
    face_confidence: float = Field(..., ge=0.0, le=1.0)
    source: Literal["desktop", "latitude"] = "desktop"
    timestamp: Optional[datetime] = None


@router.post("/blendshape", dependencies=[Depends(require_api_key)])
async def post_blendshape(payload: BlendshapeSubmit, request: Request) -> dict:
    """Ingest a blendshape reading from the desktop pc_agent.

    LAN-bypass at `auth.py:90` covers Anthony's 192.168.86.30 desktop —
    the `require_api_key` dependency stays for shape consistency and
    future-proofing if this ever needs to accept tunnel-origin traffic.

    The desktop posts only the 52 derived float values plus a confidence
    scalar and a timestamp; raw frames live in-memory on the desktop and
    are dereferenced after the FaceLandmarker pass. This route is the
    network boundary for that contract.
    """
    svc = _emotion_service(request)
    if svc is None:
        raise HTTPException(status_code=503, detail="emotion_service unavailable")

    # Pydantic enforces dict[str, float] coercion but not per-value ranges;
    # validate [0, 1] bounds inline.
    for name, value in payload.blendshapes.items():
        if not 0.0 <= value <= 1.0:
            raise HTTPException(
                status_code=400,
                detail=f"blendshape '{name}' out of range [0, 1]: {value}",
            )

    # Latitude uses a local callback, never this desktop endpoint.
    if payload.source != "desktop":
        return {"status": "ignored"}

    # A future timestamp can suppress Latitude readings until the clock catches up.
    ts = clamp_client_timestamp(
        payload.timestamp, source=f"{payload.source}:blendshape",
    )
    accepted = await svc.on_blendshape(
        payload.blendshapes,
        float(payload.face_confidence),
        ts,
        source=payload.source,
    )
    return {"status": "ok" if accepted else "ignored"}


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

class VibeCommand(BaseModel):
    """Free-form natural-language lighting command from Shortcut/Alexa."""

    transcript: str = Field(min_length=1, max_length=500)
    timing: Literal["arrival_if_away", "now"] = "arrival_if_away"


@router.post("/vibe", dependencies=[Depends(require_api_key)])
async def post_vibe_command(payload: VibeCommand, request: Request) -> dict:
    """Parse a free-form vibe command and stage/apply lighting.

    iOS Shortcuts post here over the Cloudflare tunnel with strict two-token
    auth. If the apartment is away and timing is the default, the parsed vibe
    is stored for the next geofence/camera arrival; otherwise it applies now.
    """
    router_svc = getattr(request.app.state, "vibe_router", None)
    if router_svc is None:
        raise HTTPException(status_code=503, detail="vibe_router unavailable")
    source = source_from_request(request, fallback="ios_shortcut:vibe")
    try:
        return await router_svc.handle_request(
            transcript=payload.transcript,
            timing=payload.timing,
            source=source,
        )
    except Exception as exc:
        from backend.services.personality.vibe_router import VibeRouterError
        if isinstance(exc, VibeRouterError):
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        logger.exception("Vibe command failed")
        raise HTTPException(status_code=500, detail="Vibe command failed") from exc

class PersonalitySettings(BaseModel):
    personality_enabled: Optional[bool] = None
    emotion_enabled: Optional[bool] = None
    desktop_emotion_enabled: Optional[bool] = None
    desktop_presence_enabled: Optional[bool] = None
    mood_ring_enabled: Optional[bool] = None
    mood_ring_light_id: Optional[str] = None


# Keep the committed preferences and this process's live gate in write order.
_settings_lock = asyncio.Lock()


async def _settings_snapshot(session: AsyncSession, changes: dict) -> dict:
    """Read the seven stored settings once and stage only the submitted fields."""
    toggles = (
        SETTING_PERSONALITY_ENABLED,
        SETTING_EMOTION_ENABLED,
        SETTING_DESKTOP_EMOTION_ENABLED,
        SETTING_DESKTOP_PRESENCE_ENABLED,
        SETTING_MOOD_RING_ENABLED,
    )
    keys = (*toggles, SETTING_MOOD_RING_LIGHT_ID, SETTING_CALIBRATION_BIAS)
    result = await session.scalars(select(AppSetting).where(AppSetting.key.in_(keys)))
    rows = {row.key: row for row in result}
    for key, value in changes.items():
        field = "light_id" if key == SETTING_MOOD_RING_LIGHT_ID else "enabled"
        if key not in rows:
            rows[key] = AppSetting(key=key)
            session.add(rows[key])
        rows[key].value = {field: value}

    values = {key: row.value for key, row in rows.items()}
    return {
        **{key: (values.get(key) or {}).get("enabled", False) for key in toggles},
        "mood_ring_light_id": (values.get(SETTING_MOOD_RING_LIGHT_ID) or {}).get("light_id", "1"),
        "calibration_bias": values.get(SETTING_CALIBRATION_BIAS) or {
            "valence": 0.0, "arousal": 0.0, "focus": 0.0,
        },
    }


@router.get("/settings")
async def get_settings() -> dict:
    async with _settings_lock, async_session() as session:
        return await _settings_snapshot(session, {})


@router.post("/settings", dependencies=[Depends(require_api_key)])
async def post_settings(payload: PersonalitySettings, request: Request) -> dict:
    """Apply a partial update atomically. Desktop presence keeps its own preference."""
    changes = payload.model_dump(exclude_none=True)
    sensing = {
        SETTING_PERSONALITY_ENABLED, SETTING_EMOTION_ENABLED,
        SETTING_DESKTOP_EMOTION_ENABLED, SETTING_DESKTOP_PRESENCE_ENABLED,
    }
    async with _settings_lock:
        if not sensing.intersection(changes) or any(value is not False for value in changes.values()):
            return await _save_preferences(changes, request)

        return await finish_opt_out(_save_preferences(changes, request))


def emotion_sources(state: dict) -> tuple[bool, bool]:
    """Apply the same two explicit opt-ins at startup and on every edit."""
    master = state[SETTING_PERSONALITY_ENABLED] is True
    return (
        master and state[SETTING_EMOTION_ENABLED] is True,
        master and state[SETTING_DESKTOP_EMOTION_ENABLED] is True,
    )


async def _save_preferences(changes: dict, request: Request) -> dict:
    gates = {SETTING_PERSONALITY_ENABLED, SETTING_EMOTION_ENABLED, SETTING_DESKTOP_EMOTION_ENABLED}
    edited = gates.intersection(changes)
    service = _emotion_service(request) if edited else None
    try:
        async with async_session() as session:
            state = await _settings_snapshot(session, changes)
            latitude, desktop = emotion_sources(state)
            if service is None and (latitude or desktop) and any(changes[key] for key in edited):
                raise HTTPException(status_code=503, detail="Emotion service unavailable")
            if service is not None:
                live_latitude, live_desktop = await service.selected_sources()
                # An edit of one input must not reopen a different input
                # that stopped after a storage or camera failure.
                if SETTING_PERSONALITY_ENABLED not in edited:
                    if SETTING_EMOTION_ENABLED not in edited:
                        latitude = latitude and live_latitude
                    if SETTING_DESKTOP_EMOTION_ENABLED not in edited:
                        desktop = desktop and live_desktop
                # Revoke before commit. Only a confirmed save may add a source.
                if (live_latitude and not latitude) or (live_desktop and not desktop):
                    await service.set_enabled(
                        latitude and live_latitude,
                        desktop_enabled=desktop and live_desktop,
                    )
            await session.commit()
        if service is not None and (latitude or desktop):
            await service.set_enabled(latitude, desktop_enabled=desktop)
        return state
    except (Exception, asyncio.CancelledError):
        # A failed commit can leave the old opt-in stored. Keep this process
        # off until another explicit gate update or a restart.
        if service is not None:
            await service.set_enabled(False)
        raise


@router.post("/nudge/fire", dependencies=[Depends(require_api_key)])
async def fire_calibration_nudge(request: Request) -> dict:
    """Bypass all gates and fire one calibration nudge end-to-end.

    Use for verifying the WS toast + ntfy.sh push surfaces after deploy
    without waiting for a scheduled bucket time. Returns the dispatched
    payload so the caller can confirm the actions / click_url shape.
    """
    svc = getattr(request.app.state, "calibration_nudge", None)
    if svc is None:
        raise HTTPException(status_code=503, detail="calibration_nudge unavailable")
    payload = await svc.fire_now(bucket="test")
    return {"status": "ok", "fired": payload}


@router.get("/nudge/status")
async def get_calibration_nudge_status() -> dict:
    """Read-only snapshot for the runbook + dashboard.

    Returns per-bucket paired-sample counts, total paired, the last-nudge
    record, and the target gates. No auth required — pure read.
    """
    from backend.services.personality.calibration_nudge import (
        BUCKETS,
        BUCKET_TARGET,
        COUNT_LOOKBACK_DAYS,
        NUDGE_STATE_KEY,
        _bucket_for_minute_of_day,
    )
    from sqlalchemy import text

    async with async_session() as session:
        result = await session.execute(text(
            "SELECT "
            "  CAST(strftime('%H', timestamp, 'localtime') AS INTEGER) * 60 + "
            "  CAST(strftime('%M', timestamp, 'localtime') AS INTEGER) AS mod "
            "FROM mood_calibration "
            "WHERE detected_valence IS NOT NULL "
            "  AND timestamp >= datetime('now', :cutoff)"
        ), {"cutoff": f"-{COUNT_LOOKBACK_DAYS} days"})
        mods = [row[0] for row in result.fetchall() if row[0] is not None]

    per_bucket: dict[str, int] = {name: 0 for name, *_ in BUCKETS}
    for mod in mods:
        b = _bucket_for_minute_of_day(int(mod))
        if b is not None:
            per_bucket[b] += 1

    nudge_state = (await load_setting(NUDGE_STATE_KEY)) or {}
    return {
        "total_paired": len(mods),
        "per_bucket": per_bucket,
        "bucket_target": BUCKET_TARGET,
        "buckets": [
            {"name": n, "fire_hour": h, "fire_minute": m}
            for n, h, m, _ws, _we in BUCKETS
        ],
        "last_nudge_at_utc": nudge_state.get("last_nudge_at_utc"),
        "last_nudge_bucket": nudge_state.get("last_nudge_bucket"),
    }
