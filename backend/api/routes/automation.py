"""
Automation control endpoints — activity reporting, mode overrides, and config.

Receives activity reports from the PC agent (process detection) and ambient
monitor (Blue Yeti mic). Provides the frontend with current automation state
and manual override controls.
"""
import asyncio
import gzip
import logging
import re
import time
from datetime import datetime, timezone
from functools import partial
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import StrictFloat, StrictInt, TypeAdapter, ValidationError

from backend.api.auth import (
    TUNNEL_ORIGIN_HEADER, require_api_key, require_owner_or_explicit_key, source_from_request,
)
from backend.api.routes import host
from backend.config import settings
from backend.rate_limit import limiter

from backend.api.routes.routines import load_setting, save_and_publish, save_setting
from backend.api.schemas.automation import (
    ActivityReport,
    AutomationConfig,
    AutomationEnableEdit,
    AutomationStatus,
    AutomationTimeoutEdit,
    BrightnessMultiplier,
    DNDRequest,
    LaptopLoopbackToggle,
    ManualOverride,
    MicCalibrationResult,
    ModeBrightnessConfig,
    ModeVolumeCurve,
    ModeVolumeCurvesConfig,
    RustEventReport,
    ScreenColorReport,
    TimeScheduleConfig,
)
from backend.services.mode_volume_service import (
    MODE_VOLUME_CURVES_KEY,
    ModeVolumeService,
)
from backend.services.automation_constants import (
    # Canonical home is automation_constants (engine re-exports for back-compat).
    DND_STATE_KEY as DND_STATE_KEY,
    SCREEN_SYNC_MODES,
    SCREEN_SYNC_FRESH_SECONDS,
    SOURCE_STALE_SECONDS,
    DaySchedule,
    ScheduleConfig,
)
from backend.services.light_state_calculator import lux_to_multiplier
from backend.services.desk_monitor import ScreenSample, monitor_for
from backend.services.desk_visual_comfort import DESK_WATCHING_FILL, is_neutral_page
from backend.services.lux_channel import LUX_EMA_STALE_RESET_SECONDS
from backend.services.presence_fusion import DEFAULT_FRESHNESS_S, PresenceFusion, PresenceReading
from backend.services.agent_health_monitor import SUPERVISOR_SILENT_SECONDS

SCHEDULE_CONFIG_KEY = "time_schedule_config"
_schedule_lock = asyncio.Lock()
_brightness_lock = asyncio.Lock()
_brightness_values = TypeAdapter(dict[str, BrightnessMultiplier])
_volume_lock = asyncio.Lock()
_watching_lock = asyncio.Lock()
BRIGHTNESS_CONFIG_KEY = "mode_brightness_config"
SCREEN_SYNC_LAPTOP_KEY = "screen_sync_laptop_enabled"
WATCHING_POSTURE_KEY = "watching_posture_config"
RUST_LIGHTING_KEY = "rust_lighting_config"
RUST_EVENT_CONFIG_KEY = "rust_event_config"
OVERRIDE_STATE_KEY = "override_state"

# Settings-page defaults for the watching-posture tuning knobs. The values
# here mirror the hardcoded fall-back in screen_sync.py and automation_engine
# so a fresh SQLite row reads back the same numbers the in-code defaults use.
WATCHING_POSTURE_DEFAULTS = {
    "reclined_sync_cap": 25,   # screen-sync max_bri when watching+bed+reclined
    "reclined_l1_night": 25,   # L1 ambient at night; evening/late_night scale
    "upright_sync_cap":  60,   # screen-sync max_bri when watching+bed+upright
}

logger = logging.getLogger("home_hub.automation")

router = APIRouter(prefix="/api/automation", tags=["automation"])

BEDROOM_SCREEN_SYNC_TARGETS = ("2", "5")
LIVING_ROOM_SCREEN_SYNC_TARGETS = ("1", "3", "4")
BEDROOM_LUX_HOLD_SECONDS = float(LUX_EMA_STALE_RESET_SECONDS)


def _factor_value(factors: list[dict] | None, key: str):
    for factor in factors or []:
        if isinstance(factor, dict) and factor.get("key") == key:
            return factor.get("value")
    return None


def _is_latitude_streaming_report(report: ActivityReport) -> bool:
    return (
        report.source == "process"
        and _factor_value(report.factors, "device") == "latitude"
        and _factor_value(report.factors, "playback_active") is not None
    )


async def _handle_latitude_streaming_side_effects(
    report: ActivityReport, request: Request, result: dict,
) -> None:
    if not _is_latitude_streaming_report(report):
        return

    engine = getattr(request.app.state, "automation", None)
    streaming_present = _latitude_owns_watching_context(report, result, engine)
    playback_active = bool(_factor_value(report.factors, "playback_active"))
    request.app.state.latitude_streaming_context = {
        "active": playback_active,
        "service": (
            _factor_value(report.factors, "streaming_service")
            if playback_active else None
        ),
        "player": _factor_value(report.factors, "foreground"),
        "detection_method": _factor_value(report.factors, "detection_method"),
        "detected_at": report.detected_at,
        "authoritative_watching": streaming_present,
    }

    loopback = getattr(request.app.state, "laptop_loopback", None)
    if loopback is None:
        return

    auto_started = bool(getattr(
        request.app.state, "latitude_streaming_loopback_started", False,
    ))
    if streaming_present:
        if not loopback.running:
            start_task = getattr(
                request.app.state,
                "latitude_streaming_loopback_start_task",
                None,
            )
            if start_task is None or start_task.done():
                request.app.state.latitude_streaming_loopback_started = True
                start_task = asyncio.create_task(
                    loopback.start(),
                    name="latitude-streaming-loopback-start",
                )
                request.app.state.latitude_streaming_loopback_start_task = start_task

                def _start_done(task: asyncio.Task) -> None:
                    if getattr(
                        request.app.state,
                        "latitude_streaming_loopback_start_task",
                        None,
                    ) is task:
                        request.app.state.latitude_streaming_loopback_start_task = None
                    if task.cancelled():
                        return
                    error = task.exception()
                    if error is not None:
                        request.app.state.latitude_streaming_loopback_started = False
                        logger.warning(
                            "Latitude streaming loopback start failed: %s",
                            error,
                        )

                start_task.add_done_callback(_start_done)
        return

    start_task = getattr(
        request.app.state, "latitude_streaming_loopback_start_task", None,
    )
    if start_task is not None and not start_task.done():
        start_task.cancel()
    if auto_started and loopback.running:
        await loopback.stop()
    request.app.state.latitude_streaming_loopback_started = False


def _latitude_owns_watching_context(
    report: ActivityReport, result: dict, engine,
) -> bool:
    """True only for an accepted, fresh Latitude-owned Watching context.

    The raw detector report is deliberately insufficient: it may have lost
    engine arbitration to an active desktop session. Physical presence is not
    part of this media/source-ownership decision.
    """
    if not (
        report.mode == "watching"
        and bool(_factor_value(report.factors, "playback_active"))
        and result.get("semantic_disposition") == "accepted"
        and result.get("semantic_mode") == "watching"
        and result.get("authoritative_mode") == "watching"
    ):
        return False

    context_reader = getattr(engine, "get_activity_context", None)
    if not callable(context_reader):
        return False
    context = context_reader()
    return (
        context.get("current_activity") == "watching"
        and context.get("current_activity_fresh") is True
        and context.get("current_activity_source_key") == "process:latitude"
    )


def _screen_sync_target_lights(report: ScreenColorReport, sync) -> list[str]:
    available = set(sync.target_lights)
    if report.source == "laptop":
        targets = [lid for lid in LIVING_ROOM_SCREEN_SYNC_TARGETS if lid in available]
        if targets:
            return targets
    targets = [lid for lid in BEDROOM_SCREEN_SYNC_TARGETS if lid in available]
    return targets or sync.target_lights


def _reading_is_fresh(reading: PresenceReading | None, max_age_s: float) -> bool:
    if reading is None:
        return False
    captured_at = reading.captured_at
    if captured_at.tzinfo is None:
        captured_at = captured_at.replace(tzinfo=timezone.utc)
    age_s = (datetime.now(timezone.utc) - captured_at).total_seconds()
    return -2.0 <= age_s <= max_age_s


def _desktop_desk_status(presence) -> tuple[bool | None, str]:
    """One physical qualification and its reason at sample time, independent of the screen."""
    if presence is None:
        return None, "presence_unavailable"
    reading = presence.get_source_reading("desktop")
    if reading is None:
        return False, "desktop_missing"
    if reading.source != "desktop":
        return False, "desktop_unqualified"
    if not _reading_is_fresh(reading, 8.0):
        return False, "desktop_not_fresh"
    if reading.zone == "bed" and reading.detection_source == "pose":
        return False, "desktop_other_zone"
    if reading.face_present is False:
        return False, "desktop_no_face"
    if reading.face_present is not True:
        return False, "desktop_unqualified"
    if reading.detection_source == "segmenter":
        return False, "desktop_person_only"
    if reading.detection_source not in {None, "face"}:
        return False, "desktop_unqualified"
    if reading.zone != "desk":
        return False, "desktop_unlocalized"
    zone = presence.latest_zone(max_age_s=8)
    if zone != "desk":
        return False, "zone_conflict" if zone in {"couch", "bed"} else "fused_unconfirmed"
    contrary = presence.get_source_reading("latitude")
    if (contrary is not None and _reading_is_fresh(contrary, 8.0)
            and contrary.zone in {"couch", "bed"}
            and presence._is_strongly_present(contrary)):
        return False, "zone_conflict"
    return True, "qualified"


def _qualified_desktop_desk(presence) -> bool:
    """Only explicit physical qualification can satisfy an output guard."""
    return _desktop_desk_status(presence)[0] is True


def _desk_ct_claim_current(app_state, engine, presence, light_id, period, binding) -> bool:
    """Recheck an acknowledged Desk CT target, not an uncommitted frame.

    Fresh independent camera observations may keep a previously acknowledged
    target qualified. They cannot extend a queued command's immutable receipt.
    Do not acquire ownership or perform IO from this predicate.
    """
    if (
        getattr(app_state, "automation", None) is not engine
        or getattr(app_state, "presence", None) is not presence
        or engine.current_mode != "watching"
        or engine._get_time_period() != period
        or (period != "evening" and engine.bedroom_gradient_binding is not binding)
        or engine.house_state != "home"
        or engine._enabled is not True
        or engine.is_dnd_active()
        or light_id in engine.manual_light_overrides
        or light_id in engine._transit_light_overrides
        or any(getattr(engine, flag, False) for flag in (
            "_external_off_detected", "_away_hold", "_host_return_hold",
            "_gaming_scene_transition_pending", "_active_scene_override_key",
            "_gaming_scene_override", "_active_effect_name",
        ))
        or not _qualified_desktop_desk(presence)
    ):
        return False
    authority = _watching_screen_sync_authority(engine, presence)
    return authority["enforced"] and authority["source"] == "desktop"


def _watching_screen_sync_authority(engine, presence) -> dict:
    """Resolve the only screen source allowed to write during Watching.

    Accepted device-qualified activity is the primary ownership signal:
    Latitude media owns laptop loopback colors, while desktop media owns the
    desktop capture. Physical desk/couch evidence is a fallback for an
    explicit/manual Watching mode. A legacy engine that cannot expose activity
    context retains the pre-audit behavior for compatibility adapters/tests.
    """
    if getattr(engine, "current_mode", None) != "watching":
        return {
            "enforced": False,
            "source": None,
            "reason": "mode_does_not_require_source_arbitration",
        }

    context_reader = getattr(engine, "get_activity_context", None)
    if not callable(context_reader):
        return {
            "enforced": False,
            "source": None,
            "reason": "activity_context_unavailable",
        }

    context = context_reader()
    source_key = context.get("current_activity_source_key")
    if (
        context.get("current_activity") == "watching"
        and context.get("current_activity_fresh") is True
    ):
        if source_key == "process:latitude":
            return {
                "enforced": True,
                "source": "laptop",
                "reason": "accepted_latitude_watching",
            }
        if source_key == "process:desktop":
            return {
                "enforced": True,
                "source": "desktop",
                "reason": "accepted_desktop_watching",
            }

    evidence = context.get("process_evidence_by_device") or {}
    watching_devices = {
        device
        for device, row in evidence.items()
        if row.get("committed_mode") == "watching"
        and isinstance(row.get("age_seconds"), (int, float))
        and -2.0 <= row["age_seconds"] <= SOURCE_STALE_SECONDS
    }
    if watching_devices == {"latitude"}:
        return {
            "enforced": True,
            "source": "laptop",
            "reason": "fresh_latitude_watching_evidence",
        }
    if watching_devices == {"desktop"}:
        return {
            "enforced": True,
            "source": "desktop",
            "reason": "fresh_desktop_watching_evidence",
        }

    if presence is not None:
        latest_zone = presence.latest_zone(max_age_s=8)
        if latest_zone == "desk":
            desktop = presence.get_source_reading("desktop")
            if (
                _reading_is_fresh(desktop, 8.0)
                and desktop.face_present is True
                and desktop.zone == "desk"
            ):
                return {
                    "enforced": True,
                    "source": "desktop",
                    "reason": "fresh_desktop_desk_presence",
                }

        if latest_zone == "couch":
            latitude = presence.get_source_reading("latitude")
            if (
                _reading_is_fresh(latitude, 8.0)
                and latitude.face_present is True
                and latitude.zone == "couch"
            ):
                return {
                    "enforced": True,
                    "source": "laptop",
                    "reason": "fresh_latitude_couch_presence",
                }
    return {
        "enforced": True,
        "source": None,
        "reason": "no_authoritative_watching_source",
    }


def _bedroom_lux_multiplier(channel) -> float:
    """Return the bedroom lux multiplier, holding through short agent gaps."""
    if channel is None:
        return 1.0
    ema_lux = channel.ema_lux
    baseline_lux = channel.baseline_lux
    last_update = getattr(channel, "last_lux_update", None)
    if ema_lux is None or baseline_lux is None or last_update is None:
        return 1.0
    if last_update.tzinfo is None:
        last_update = last_update.replace(tzinfo=timezone.utc)
    age_s = (datetime.now(timezone.utc) - last_update).total_seconds()
    if age_s > BEDROOM_LUX_HOLD_SECONDS:
        return 1.0
    return lux_to_multiplier(ema_lux, baseline_lux)


def _agent_health_origin(body: dict) -> str:
    origin = body.get("origin") if isinstance(body, dict) else None
    if isinstance(origin, str) and origin.strip():
        return origin.strip().lower()
    return "desktop"


def _agent_health_clock(request: Request) -> float:
    """Use an app-injected clock in route tests; production uses wall time."""
    clock = getattr(request.app.state, "agent_health_clock", time.time)
    return clock()


def _stored_agent_health_report(value: dict) -> tuple[dict, float | None]:
    """Read a receipt envelope, accepting pre-freshness raw reports on boot."""
    if "report" in value and "received_at" in value:
        report = value.get("report")
        return (report if isinstance(report, dict) else {}), value.get("received_at")
    return value, None


def _origin_is_fresh(received_at: float | None, now: float) -> tuple[float | None, bool]:
    """All current reporters post about every 30s, so share watchdog's 5m bound."""
    if received_at is None:
        return None, False
    age = max(0.0, now - received_at)
    return age, age <= SUPERVISOR_SILENT_SECONDS


def _agent_snapshot(info: dict, origin_age: float | None, *, current: bool) -> dict:
    """Label reporter-calculated age and, for current agents, estimate it now."""
    snapshot = dict(info or {})
    at_report = snapshot.get("heartbeat_age")
    snapshot["heartbeat_age_at_report"] = at_report
    if current and at_report is not None and origin_age is not None:
        snapshot["heartbeat_age"] = at_report + origin_age
    return snapshot


def _merge_agent_health_reports(reports: dict[str, dict], *, now: float | None = None) -> dict:
    """Expose only fresh origins as current while retaining their last reports.

    Receipt time is server-owned. Every current reporter has a ~30-second
    cadence, so this shares the desktop watchdog's five-minute silence bound.
    """
    if not reports:
        return {"status": "no_report", "agents": {}, "origins": {}}

    now = time.time() if now is None else now
    origins: dict[str, dict] = {}
    current_reports: dict[str, tuple[dict, float | None]] = {}
    agents: dict[str, dict] = {}
    for origin, stored in reports.items():
        report, received_at = _stored_agent_health_report(stored)
        origin_age, fresh = _origin_is_fresh(received_at, now)
        historical = dict(report)
        historical["agents"] = {
            name: _agent_snapshot(info, origin_age, current=False)
            for name, info in (report.get("agents") or {}).items()
        }
        historical.update({
            "server_received_at": received_at,
            "origin_age_seconds": origin_age,
            "fresh": fresh,
        })
        origins[origin] = historical
        if not fresh:
            continue
        current_reports[origin] = (report, origin_age)
        for name, info in (report.get("agents") or {}).items():
            current_info = _agent_snapshot(info, origin_age, current=True)
            if name in agents:
                agents[f"{origin}:{name}"] = current_info
            else:
                agents[name] = current_info

    desktop, _ = current_reports.get("desktop", ({}, None))
    merged = {
        key: value for key, value in desktop.items()
        if key not in {"agents", "origin"}
    }
    classifier = merged.get("classifier")
    if isinstance(classifier, dict) and isinstance(classifier.get("audio"), dict):
        classifier = {**classifier, "audio": dict(classifier["audio"])}
        age = classifier["audio"].get("sample_age_seconds")
        origin_age = current_reports["desktop"][1] or 0.0
        age = age + origin_age if isinstance(age, (int, float)) else None
        classifier["audio"]["sample_age_seconds"] = age
        if classifier["audio"].get("stream_state") == "healthy" and (age is None or age > 60):
            classifier["audio"]["stream_state"] = "unavailable"
        merged["classifier"] = classifier
    merged["agents"] = agents
    merged["origins"] = origins
    return merged


@router.post("/activity", dependencies=[Depends(require_api_key)])
async def report_activity(report: ActivityReport, request: Request) -> dict:
    """
    Receive an activity report from the PC agent or ambient monitor.

    The automation engine decides whether to apply the mode change based on
    priority (gaming > social > watching > working > idle > away) and whether
    a manual override is active.
    """
    engine = getattr(request.app.state, "automation", None)
    if not engine:
        raise HTTPException(status_code=503, detail="Automation engine not initialized")

    engine_result = await engine.report_activity(
        report.mode, report.source, factors=report.factors,
        detected_at=report.detected_at,
    )
    # Third-party/legacy activity adapters returned None before #189. Keep the
    # route tolerant while the real engine now provides the richer contract.
    result = engine_result if isinstance(engine_result, dict) else {
        "reported_mode": report.mode,
        "semantic_disposition": "accepted",
        "reason": "legacy_engine",
        "semantic_mode": report.mode,
        "authoritative_mode": getattr(engine, "current_mode", report.mode),
        "included_in_fusion": False,
    }
    if result.get("observed_source") == "process:desktop":
        monitor_for(request.app.state).activity(
            engine, result.get("observation_revision"), _factor_value(report.factors, "foreground_kind"),
            _factor_value(report.factors, "foreground"),
        )
    await _handle_latitude_streaming_side_effects(report, request, result)

    # Fan the report to the LoL champion service so a champion factor (set
    # only when League's Live Client Data API returned 200) can drive the
    # bedroom-lamp color. Service is gaming-mode-gated internally; non-LoL
    # reports are a cheap no-op.
    lol_service = getattr(request.app.state, "lol_champion_service", None)
    if lol_service is not None:
        await lol_service.on_activity_report(report, result)

    return {
        "status": "ok",
        "source": report.source,
        # Retained for clients that used the original response shape.  Unlike
        # the old echo, it now reflects the accepted semantic (or None for a
        # retraction/rejection) rather than the submitted detector output.
        "accepted_mode": result.get("semantic_mode"),
        **result,
    }


_MONITOR_HEADERS = {
    "Cache-Control": "private, no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}


async def _require_monitor_read(request: Request):
    if any(header in request.headers for header in (
        TUNNEL_ORIGIN_HEADER, "forwarded", "x-forwarded-host", "x-forwarded-proto",
        "x-forwarded-for", "x-real-ip",
    )):
        raise HTTPException(403, "Direct connection required", headers=_MONITOR_HEADERS)
    await require_owner_or_explicit_key(request, request.headers.get("x-api-key"), None)
    state = request.app.state
    if (getattr(state, "travel_armed", False)
            or getattr(getattr(state, "automation", None), "host_return_hold_active", False)
            or host.STATE_FILE.exists() or host.RETURNING_HOME_STATE_FILE.exists()):
        raise HTTPException(403, "Monitor unavailable", headers=_MONITOR_HEADERS)


@router.get("/desk-monitor", dependencies=[Depends(_require_monitor_read)])
async def get_desk_monitor(request: Request) -> JSONResponse:
    """One private view of the current Desk activity, frame and Bridge readings."""
    state = request.app.state
    engine = getattr(state, "automation", None)
    if engine is None:
        raise HTTPException(503, "Monitor unavailable", headers=_MONITOR_HEADERS)
    monitor = monitor_for(state)
    hue = await monitor.read_hue(state)
    # The owner may have signed out or started Travel while Hue responded.
    await _require_monitor_read(request)
    if state.automation is not engine:
        raise HTTPException(503, "Monitor unavailable", headers=_MONITOR_HEADERS)
    presence = getattr(state, "presence", None)
    qualified, reason = _desktop_desk_status(presence)
    return JSONResponse(monitor.snapshot(engine, qualified, hue, reason), headers=_MONITOR_HEADERS)


@router.get("/camera-sleep")
async def camera_sleep(request: Request) -> JSONResponse:
    """The desktop camera may resume only on a fresh, ready mode snapshot."""
    state = request.app.state
    engine = getattr(state, "automation", None)
    sleeping = True
    if engine is not None and getattr(state, "bootstrap_ready", False) is True:
        # Away can mask Sleeping in house_state while the override still owns it.
        sleeping = (
            getattr(engine, "current_mode", None) in (None, "sleeping")
            or getattr(engine, "override_mode", "sleeping") == "sleeping"
            or getattr(engine, "house_state", None) in (None, "sleeping")
        )
    return JSONResponse({"sleeping": sleeping}, headers={"Cache-Control": "no-store"})


@router.get("/activity")
async def get_activity(request: Request) -> dict:
    """Get the current detected activity mode."""
    engine = getattr(request.app.state, "automation", None)
    if not engine:
        return {"mode": "idle", "source": "none"}

    context = engine.get_activity_context()
    return {
        # Backward-compatible ``mode`` now reflects the user-facing effective
        # activity/lifecycle state.  Keep raw detector evidence explicit for
        # diagnostics and agent investigations.
        "mode": engine.effective_mode,
        "source": engine.effective_source,
        "house_state": engine.house_state,
        "activity": engine.activity,
        "detected_mode": context["current_activity"],
        "detected_source": context["current_activity_source"],
        "process_evidence_by_device": context["process_evidence_by_device"],
        "process_observations_by_device": (
            context["process_observations_by_device"]
        ),
        "gaming": context["gaming"],
    }


@router.post("/agent-health", dependencies=[Depends(require_api_key)])
async def report_agent_health(request: Request) -> dict:
    """Receive health heartbeats from desktop and Latitude agents."""
    body = await request.json()
    origin = _agent_health_origin(body)
    reports = getattr(request.app.state, "agent_health_reports", None)
    if not isinstance(reports, dict):
        reports = {}
    received_at = _agent_health_clock(request)
    reports[origin] = {"report": body, "received_at": received_at}
    request.app.state.agent_health_reports = reports
    request.app.state.agent_health = _merge_agent_health_reports(reports, now=received_at)

    # The watchdog is desktop-supervisor-specific. Latitude service health is
    # exposed in the merged payload but must not reset desktop silence timers.
    if origin == "desktop":
        monitor = getattr(request.app.state, "agent_health_monitor", None)
        if monitor is not None:
            await monitor.record_report(body, received_at=received_at)
    return {"status": "ok", "origin": origin}


@router.get("/agent-health")
async def get_agent_health(request: Request) -> dict:
    """Get latest agent health reports + desktop watchdog freshness."""
    reports = getattr(request.app.state, "agent_health_reports", None)
    if not isinstance(reports, dict):
        legacy = getattr(request.app.state, "agent_health", None)
        reports = {"desktop": legacy} if isinstance(legacy, dict) else {}
    now = _agent_health_clock(request)
    health = _merge_agent_health_reports(reports, now=now)
    monitor = getattr(request.app.state, "agent_health_monitor", None)
    watchdog = monitor.snapshot(now=now) if monitor is not None else None
    return {**health, "watchdog": watchdog}

@router.get("/status")
async def get_status(request: Request, require_live: bool = False) -> AutomationStatus:
    """Legacy callers keep their defaults. The dashboard requires a running engine."""
    engine = _settings_engine(request, require_live=require_live)
    if not engine:
        return AutomationStatus()

    dnd = engine.dnd_status()
    return AutomationStatus(
        current_mode=engine.current_mode,
        mode_source=engine.mode_source,
        house_state=engine.house_state,
        activity=engine.activity,
        manual_override=engine.manual_override,
        override_mode=engine.override_mode,
        override_source=engine.override_source,
        override_user_owned=engine.override_user_owned,
        last_activity_change=(
            engine.last_activity_change.isoformat()
            if engine.last_activity_change
            else None
        ),
        automation_enabled=engine.enabled,
        manual_light_overrides=list(engine.manual_light_overrides),
        dnd_enabled=dnd["enabled"],
        dnd_expiry_utc=dnd["expiry_utc"],
        dnd_minutes_remaining=dnd["minutes_remaining"],
        time_period=engine.get_time_period(),
    )


@router.get("/dnd")
async def get_dnd_status(request: Request) -> dict:
    """Get current Do Not Disturb state."""
    engine = getattr(request.app.state, "automation", None)
    if not engine:
        return {
            "enabled": False,
            "expiry_utc": None,
            "minutes_remaining": 0,
            "duration_minutes": 0,
        }
    return engine.dnd_status()


@router.post("/dnd", dependencies=[Depends(require_owner_or_explicit_key)])
@limiter.limit("10/minute")
async def enable_dnd_route(req: DNDRequest, request: Request) -> dict:
    """Activate Do Not Disturb for the given duration (default 2h)."""
    engine = getattr(request.app.state, "automation", None)
    if not engine:
        raise HTTPException(status_code=503, detail="Automation engine not initialized")

    remote = getattr(request.client, "host", None) or "unknown"
    caller = source_from_request(request, fallback=f"api:{remote}")
    state = await engine.enable_dnd(req.duration_minutes, source=caller)
    return {"status": "ok", **state}


@router.delete("/dnd", dependencies=[Depends(require_owner_or_explicit_key)])
@limiter.limit("10/minute")
async def clear_dnd_route(request: Request) -> dict:
    """Clear Do Not Disturb immediately."""
    engine = getattr(request.app.state, "automation", None)
    if not engine:
        raise HTTPException(status_code=503, detail="Automation engine not initialized")

    remote = getattr(request.client, "host", None) or "unknown"
    caller = source_from_request(request, fallback=f"api:{remote}")
    state = await engine.clear_dnd(source=caller)
    return {"status": "ok", **state}


def _pipeline_encoding(request: Request, size: int) -> str | None:
    weights: dict[str, float] = {}
    for field in request.headers.getlist("accept-encoding"):
        for item in field.lower().split(","):
            coding, sep, weight = item.partition(";")
            coding = coding.strip()
            if coding not in {"gzip", "identity", "*"}:
                continue
            quality = 1.0
            if sep:
                match = re.fullmatch(r"q\s*=\s*(0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?)", weight.strip())
                if not match:
                    continue
                quality = float(match[1])
            # An explicit refusal wins even across repeated header fields.
            weights[coding] = min(quality, weights.get(coding, 1.0))

    gzip_q = weights.get("gzip", weights.get("*", 0.0))
    identity_q = weights.get("identity", weights.get("*"))
    if gzip_q == 0:
        return None if identity_q == 0 else "identity"
    if identity_q is not None and identity_q != gzip_q:
        return "gzip" if gzip_q > identity_q else "identity"
    # No explicit preference between the two. Skip small dashboard snapshots.
    return "gzip" if size >= 4096 else "identity"


class _PipelineRoute(APIRoute):
    """Compress only the dashboard's snapshot ring after FastAPI serializes it."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def respond(request: Request) -> Response:
            response = await handler(request)
            encoding = _pipeline_encoding(request, len(response.body))
            if encoding is None:
                return Response(status_code=406, headers={"Vary": "Accept-Encoding"})
            response.headers.add_vary_header("Accept-Encoding")
            if encoding == "gzip":
                response.body = await asyncio.to_thread(
                    gzip.compress, response.body, compresslevel=5, mtime=0,
                )
                response.headers["Content-Encoding"] = "gzip"
                response.headers["Content-Length"] = str(len(response.body))
            return response

        return respond


async def get_pipeline(request: Request) -> dict:
    """Get the current decision pipeline state and recent history."""
    engine = getattr(request.app.state, "automation", None)
    if not engine:
        return {
            "current": None,
            "history": [],
            "living_room_context": None,
        }
    gate = getattr(request.app.state, "living_room_decision_gate", None)
    living_room_context = gate.current_envelope() if gate is not None else None
    if living_room_context is not None:
        living_room_context = {
            **living_room_context,
            "atmosphere": engine.get_living_room_atmosphere_status(),
        }
    return {
        "current": engine._build_pipeline_state(),
        "history": list(engine.pipeline_history),
        "living_room_context": living_room_context,
    }


router.add_api_route(
    "/pipeline", get_pipeline, methods=["GET"], route_class_override=_PipelineRoute,
)


@router.get(
    "/living-room-context",
    dependencies=[Depends(require_api_key)],
)
async def get_living_room_context(request: Request) -> dict:
    """Return the exact already-evaluated shadow decision envelope."""
    gate = getattr(request.app.state, "living_room_decision_gate", None)
    if gate is None:
        raise HTTPException(
            status_code=503,
            detail="Living-room decision gate not initialized",
        )
    engine = getattr(request.app.state, "automation", None)
    return {
        **gate.current_status(),
        "atmosphere": (
            engine.get_living_room_atmosphere_status()
            if engine is not None else None
        ),
    }


@router.get(
    "/living-room-context/history",
    dependencies=[Depends(require_api_key)],
)
async def get_living_room_context_history(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
) -> dict:
    """Return bounded persisted decisions, newest first."""
    gate = getattr(request.app.state, "living_room_decision_gate", None)
    if gate is None:
        raise HTTPException(
            status_code=503,
            detail="Living-room decision gate not initialized",
        )
    engine = getattr(request.app.state, "automation", None)
    return {
        "limit": limit,
        "records": await gate.history(limit),
        "atmosphere_records": (
            await engine.get_living_room_atmosphere_history(limit)
            if engine is not None else []
        ),
    }


@router.post("/override", dependencies=[Depends(require_owner_or_explicit_key)])
@limiter.limit("10/minute")
async def set_override(override: ManualOverride, request: Request) -> dict:
    """
    Manually override the current automation mode.

    Set mode to 'auto' to clear the override and return to automatic detection.
    """
    engine = getattr(request.app.state, "automation", None)
    if not engine:
        raise HTTPException(status_code=503, detail="Automation engine not initialized")

    # Caller-context label for telemetry — answers "who flipped the override"
    # in journalctl after the fact. Includes the route's own client IP so we
    # can distinguish kiosk dashboard from dev desktop from external scripts.
    # The X-Source header (set by the Alexa lambda) overrides the IP-based
    # default so voice actions surface as `alexa:<intent>` instead of
    # `api:127.0.0.1` (the tunnel proxy's loopback).
    remote = getattr(request.client, "host", None) or "unknown"
    caller = source_from_request(request, fallback=f"api:{remote}")
    if override.mode == "auto":
        # Keep the original enrollment through the later Home reapply.
        accent_epoch = engine.bedroom_gradient_epoch if hasattr(type(engine), "bedroom_gradient_epoch") else None
        await engine.clear_override(
            source=caller,
            user_requested_auto=True,
        )
        # Explicit Auto is the reacquisition boundary for a stale soft
        # external-off latch. AwayManager remains the sole Home/Away owner and
        # decides whether fresh physical presence makes a relight safe.
        away_manager = getattr(request.app.state, "away_manager", None)
        if away_manager is not None:
            try:
                lighting = {"accent_epoch": accent_epoch} if accent_epoch is not None else {}
                await away_manager.reacquire_home_after_auto(source=caller, **lighting)
            except Exception:
                logger.exception(
                    "Auto override cleared but Home reacquisition check failed"
                )
        return {"status": "ok", "message": "Override cleared — returning to auto"}

    admitted = await engine.set_manual_override(
        override.mode, source=caller, user_requested_mode=True,
    )
    if admitted is not True:
        raise HTTPException(status_code=409, detail="Mode override not confirmed")
    result = {"status": "ok", "mode": override.mode, "source": "manual"}
    # An explicit, accepted Social request may reopen ordering even if Social
    # was already selected. Guest presets and automatic transitions may not.
    if override.mode == "social":
        bar = getattr(request.app.state, "bar_service", None)
        result["bar_opened"] = bool(bar and await bar.notify_party_mode(True))
    return result


def _capture_desk_frame(state, engine, presence, report, mode, game, accepted_at):
    """Pin the linked lamp before either ordinary lamp can await the Bridge."""
    capture = getattr(engine, "capture_desk_gradient", None)
    if report.source != "desktop" or not callable(capture):
        return None
    frame = report.desk_frame
    room_mode = engine.current_mode

    def current():
        if (state.automation is not engine
            or getattr(state, "presence", None) is not presence
            or engine.current_mode != room_mode or engine.current_game != game
            or not 0 <= time.monotonic() - accepted_at < SCREEN_SYNC_FRESH_SECONDS):
            return False
        if room_mode != mode:
            # This path checks the original accepted semantic timestamp, not
            # a liveness heartbeat that may belong to a rejected report.
            return engine.scheduled_desk_mode() == mode
        context = engine.get_activity_context()
        return (
            context.get("current_activity") == mode
            and context.get("current_activity_fresh") is True
            and context.get("current_activity_source_key") == "process:desktop"
        )

    foreground = (
        frame is not None and frame.activity == mode
        and report.foreground_media is (mode == "watching")
        and current()
    )
    return capture(
        source=report.source, mode=mode, bands=tuple(frame.bands) if foreground else None,
        foreground=foreground, accepted_at=accepted_at, context_valid=current,
        highlight=foreground and frame.highlight,
        valheim_fire=(
            foreground and frame.valheim_fire and room_mode == mode == "gaming"
            and game in (None, "valheim")
        ),
    )


async def _finish_desk_frame(response, submit):
    if submit is not None:
        try:
            response["gradient_applied"] = await submit() is True
        except Exception:
            logger.exception("Unable to apply desk gradient")
            response["gradient_applied"] = False
        response["applied"] |= response["gradient_applied"]
    return response


@router.post("/screen-color", dependencies=[Depends(require_api_key)])
async def receive_screen_color(report: ScreenColorReport, request: Request) -> dict:
    """Apply the existing ScreenSync decision and retain only the latest desktop result."""
    if report.source != "desktop":
        return await _apply_screen_color(report, request)
    sample = monitor_for(request.app.state).begin(report)
    try:
        result = await _apply_screen_color(report, request, sample)
    except (Exception, asyncio.CancelledError):
        sample.outcome, sample.reason = "unconfirmed", "interrupted"
        raise
    sample.finish(result, report.foreground_media)
    return result


async def _apply_screen_color(report: ScreenColorReport, request: Request, sample: ScreenSample | None = None):
    """
    Receive a screen color sample from the desktop pc_agent or laptop loopback.

    The current automation mode gates application: colors only reach lights
    if the mode is in SCREEN_SYNC_MODES (gaming, watching). Off-mode colors
    are accepted (so the agent doesn't error) but dropped silently — the
    response distinguishes via the ``applied`` field.

    Mirror dispatch: the single ``{r, g, b}`` is fan-out to the route-selected
    lamp set. Desktop/Rust stays on bedroom L2+L5; Latitude laptop watching
    uses L1+L3+L4 so the room around the TV responds. Per-light EMA,
    brightness caps, and luma compensation still differentiate output — the
    input color is shared, the on-bridge state isn't.
    """
    engine = getattr(request.app.state, "automation", None)
    sync = getattr(request.app.state, "screen_sync", None)
    if not engine or not sync:
        raise HTTPException(status_code=503, detail="Screen sync not initialized")

    # A frame received during a lock cannot change pause ownership or
    # become eligible while queued across natural expiry. The final lease
    # independently checks holds that start after this frame arrives.
    dnd = getattr(engine, "is_dnd_active", None)
    if getattr(engine, "enabled", True) is False or (callable(dnd) and dnd() is True):
        if sample:
            sample.reason = "protected"
        return {"status": "ok", "applied": False}

    frame_mode = engine.current_mode
    if sample and frame_mode in SCREEN_SYNC_MODES:
        sample.target = frame_mode
    frame_game = getattr(engine, "current_game", None)
    frame_accepted_at = time.monotonic()
    boundary = getattr(engine, "lighting_transition_boundary", None)
    frame_leases = {}
    neutral_desk_page = False
    desk_fill_reading = None
    desk_fill_revision = None
    desk_fill_latitude_revision = None
    desk_fill_acceptance = None
    gaming_comfort = None
    neutral_desk_lamps = False

    def desk_fill_eligible():
        current = getattr(request.app.state, "presence", None)
        if (current is not presence or current is None
            or engine.current_mode not in {"watching", "gaming"} or report.source != "desktop"
            or (engine.current_mode == "gaming" and frame_game is not None)
            or getattr(engine, "house_state", None) != "home"
            or getattr(engine, "_enabled", False) is not True
            or not callable(getattr(engine, "is_dnd_active", None))
            or engine.is_dnd_active()
            or any(getattr(engine, flag, False) for flag in (
                "_external_off_detected", "_away_hold", "_host_return_hold",
                "_gaming_scene_transition_pending", "_active_scene_override_key",
                "_gaming_scene_override", "_active_effect_name"))
            or ("2" in engine.manual_light_overrides
                and not (frame_mode == "watching" and (period == "evening" or night_binding is not None)))
            or not callable(getattr(engine, "validate_screen_sync_lease", None))
            or boundary is None
            or engine._get_time_period() != period
            or (night_binding is not None and period in {"night", "late_night"}
                and engine.bedroom_gradient_binding is not night_binding)):
            return False
        if not _qualified_desktop_desk(current):
            return False
        if desk_fill_reading is not None and (
            current.get_source_reading("desktop") is not desk_fill_reading
            or current.physical_source_generation("desktop") != desk_fill_revision
            or current.physical_source_generation("latitude") != desk_fill_latitude_revision
        ):
            return False
        # The enclosing @leased_frame revalidates its current lease/owners at
        # every dispatch check (including its refreshed acknowledgement lease).
        return True

    def final_frame_guard(light_id, support=None):
        def eligible():
            if support is not None and not support():
                return False
            if not 0 <= time.monotonic() - frame_accepted_at < SCREEN_SYNC_FRESH_SECONDS:
                return False
            if engine.current_mode != frame_mode or getattr(engine, "current_game", None) != frame_game:
                return False
            if (light_id == "2" or neutral_desk_lamps) and desk_fill_reading is not None and not desk_fill_eligible():
                return False
            current_presence = getattr(request.app.state, "presence", None)
            if frame_mode == "watching" and current_presence is not presence:
                return False
            if frame_mode == "watching" and zone == "desk" and presence is not None:
                bound_presence = getattr(engine, "_presence_fusion", None)
                if isinstance(bound_presence, PresenceFusion) and bound_presence is not presence:
                    return False
                # A fresh fill check may only tighten the original receipt.
                if desk_context is not None and not desk_context.current():
                    return False
                if current_presence.latest_zone() != "desk":
                    return False
            if neutral_desk_page:
                reader = getattr(current_presence, "get_source_reading", None)
                desktop_now = reader("desktop") if callable(reader) else None
                if (
                    not _reading_is_fresh(desktop_now, 8.0)
                    or desktop_now.face_present is not True
                    or desktop_now.zone != "desk"
                    or current_presence.latest_zone(max_age_s=8) != "desk"
                ):
                    return False
            current = _watching_screen_sync_authority(engine, current_presence)
            return not current["enforced"] or current["source"] == report.source
        return eligible

    clear_watching_hold = getattr(sync, "clear_watching_hold", None)
    if (
        report.source == "desktop"
        and engine.current_mode != "watching"
        and callable(clear_watching_hold)
    ):
        clear_watching_hold(report.source)

    if engine.current_mode not in SCREEN_SYNC_MODES:
        # No full-room ScreenSync under the Colts schedule. Only the already
        # activated native Desk lamp can accept desktop colors.
        if frame_mode in {"pregameday", "gameday"} and report.source == "desktop":
            media = engine.scheduled_desk_mode()
            if media in {"gaming", "watching"}:
                if sample:
                    sample.target = media
                state = request.app.state
                submit = _capture_desk_frame(
                    state, engine, getattr(state, "presence", None), report,
                    media, frame_game, frame_accepted_at,
                )
                return await _finish_desk_frame({"status": "ok", "applied": False}, submit)
        return {"status": "ok", "applied": False}

    # Away/external-off: a game/video left running keeps streaming colors
    # after a departure — while the apartment is suppressed, accept the
    # report but never re-light the sync target lamps with it.
    if getattr(engine, "_external_off_detected", False):
        if sample:
            sample.reason = "protected"
        return {"status": "ok", "applied": False}

    # Laptop frames originate solely from the Latitude loopback, whose valid
    # automatic ownership is Latitude Watching.  Reject them before the
    # generic Gaming/Rust paths so a rejected/stale Latitude report cannot
    # inject color or Rust luma into a desktop-owned game session.
    if engine.current_mode == "gaming" and report.source == "laptop":
        return {
            "status": "ok",
            "applied": False,
            "reason": "laptop_source_requires_latitude_watching",
            "reported_source": report.source,
            "authoritative_source": "desktop",
            "authority_reason": "desktop_gaming",
        }

    presence = getattr(request.app.state, "presence", None)
    source_authority = _watching_screen_sync_authority(engine, presence)
    authoritative_source = source_authority["source"]
    if (
        source_authority["enforced"]
        and report.source != authoritative_source
    ):
        if report.source == "desktop" and callable(clear_watching_hold):
            clear_watching_hold(report.source)
        return {
            "status": "ok",
            "applied": False,
            "reason": "non_authoritative_source",
            "reported_source": report.source,
            "authoritative_source": authoritative_source,
            "authority_reason": source_authority["reason"],
        }

    gradient_submit = _capture_desk_frame(
        request.app.state, engine, presence, report, frame_mode, frame_game, frame_accepted_at,
    )
    # Extend the existing qualified Desk neutral treatment into night only
    # for rooms with the new accent. Preserve other rooms and legacy profiles.
    night_binding = (
        getattr(engine, "bedroom_gradient_binding", None)
        if frame_mode == "watching" and report.source == "desktop" else None
    )

    # Watching mode intentionally has long dwell at night, but screen color
    # ownership should not inherit that stickiness. When the desktop reports
    # explicit non-media foreground content, retain the media hold except for
    # a qualified Desk white page below. None preserves legacy agent behavior.
    if engine.current_mode == "watching" and report.source == "desktop":
        targets = _screen_sync_target_lights(report, sync)
        # A fresh physical Desktop Desk plus a neutral white page may replace
        # unrelated video color even while manual/sticky Watching remains.
        # Unknown/Couch/Bed and chromatic non-media frames keep the old hold.
        reading = getattr(presence, "get_source_reading", None)
        desktop = reading("desktop") if callable(reading) else None
        qualified_desktop_desk = (
            presence is not None
            and desktop is not None
            and presence.latest_zone(max_age_s=8) == "desk"
            and _reading_is_fresh(desktop, 8.0)
            and desktop.face_present is True
            and desktop.zone == "desk"
        )
        neutral_desk_page = (
            report.foreground_media is False
            and is_neutral_page(report.r, report.g, report.b)
            and qualified_desktop_desk
        )
        if not qualified_desktop_desk:
            sync.revoke_desk_page_targets(report.source, targets)
        if report.foreground_media is False and not neutral_desk_page:
            refresh_hold = getattr(sync, "refresh_watching_hold", None)
            if callable(refresh_hold):
                refresh_hold(report.source, targets)
            return {
                "status": "ok",
                "applied": False,
                "reason": "watching_foreground_not_media",
                "reported_source": report.source,
            }
        if (report.foreground_media is True or neutral_desk_page) and callable(clear_watching_hold):
            clear_watching_hold(report.source, targets)

    # Retire lost Desk CT claims before capturing replacement leases. The
    # final boundary still rechecks qualifications and rejects later races.
    if callable(getattr(sync, "fresh_owned_light_ids", None)):
        sync.fresh_owned_light_ids()

    # Capture after this frame's synchronous hold release, before any wait.
    # Reserve the entire selected room before the first wait. A pause
    # or newer frame must also supersede work on lamps not yet reached.
    targets = _screen_sync_target_lights(report, sync)
    reserve = getattr(sync, "reserve_pending_frames", None)
    sequences = reserve(targets) if frame_mode == "watching" and callable(reserve) else {}
    frame_leases = {
        lid: boundary.authority.issue("screen_frame", [lid])
        for lid in sync.target_lights
    } if boundary is not None else {}

    # Pull zone + posture so the sync cap can differ between watching-at-desk
    # (brighter bias, L2 cap 180) and the dim couch/reclined variants. Source
    # from PresenceFusion, NOT the raw Latitude camera: since the 2026-05-27
    # living-room move the Latitude sees the COUCH (its ``zone`` is null when
    # nobody's there), so reading it directly hid the ``desk`` zone the desktop
    # pc_agent owns — the watching-desk L2 cap silently stopped firing for
    # screen-sync while the user watches at the desk. ``latest_zone()`` fuses
    # both physical sources: close-face desktop observations can resolve Desk,
    # calibrated distant desktop pose can resolve Bed, and weak Latitude face
    # evidence cannot claim Couch. Falls back to the raw camera if fusion isn't
    # wired (boot / tests). During evening/night Watching, any non-Desk result
    # (including Bed with posture=None or an abstaining zone=None) uses the
    # projector-safe fail-darker envelope in ScreenSyncService.
    def screen_position():
        if presence is None:
            camera = getattr(request.app.state, "camera_service", None)
            return ("couch" if getattr(camera, "zone", None) == "couch" else None), None
        paired = getattr(type(presence), "latest_zone_posture", None)
        if callable(paired):
            return paired(presence)
        if isinstance(presence, PresenceFusion):
            snapshot = presence.get_status()
            return snapshot["zone"], snapshot["posture"]
        return presence.latest_zone(), None

    zone, posture = screen_position()

    # Time period drives the per-period cap/floor envelope so the lamps
    # dim alongside the room as evening rolls into night.
    period = engine._get_time_period()

    # The ordinary Watching envelope also depends on Desk, independently
    # of the eight-second L2 fill. A queued frame must not carry a Desk
    # target past a source change or the original zone deadline. This
    # receipt can only reject writes, never qualify an increased fill.
    desk_context = None
    if (
        frame_mode == "watching" and report.source == "desktop" and zone == "desk"
        and boundary is not None and isinstance(presence, PresenceFusion)
    ):
        from backend.services.lighting_authority import DeskAcceptanceGuard

        started = time.monotonic()
        desktop = presence.get_source_reading("desktop")
        if desktop is not None:
            stamp = desktop.captured_at
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            remaining = DEFAULT_FRESHNESS_S - (datetime.now(timezone.utc) - stamp).total_seconds()
            desk_context = DeskAcceptanceGuard(
                engine, presence, started + remaining,
                source_readings=(("desktop", desktop),),
            )

    # Bind the immutable physical publication after cap context resolution.
    if (frame_game != "rust" and zone == "desk" and period in DESK_WATCHING_FILL
        and ("2" in _screen_sync_target_lights(report, sync)
             or (frame_mode == "watching" and (period == "evening" or night_binding is not None)
                 and "5" in _screen_sync_target_lights(report, sync)))
        and desk_fill_eligible()):
        desk_fill_reading = presence.get_source_reading("desktop")
        desk_fill_revision = presence.physical_source_generation("desktop")
        desk_fill_latitude_revision = presence.physical_source_generation("latitude")
        from backend.services.lighting_authority import DeskAcceptanceGuard
        # Freeze the original source lifetime; waiting for a frame/worker must
        # never renew it. The guard commits raw sources and lease atomically.
        captured_monotonic = time.monotonic()
        captured_now = datetime.now(timezone.utc)
        desktop_at = desk_fill_reading.captured_at
        if desktop_at.tzinfo is None:
            desktop_at = desktop_at.replace(tzinfo=timezone.utc)
        latitude = presence.get_source_reading("latitude")
        conflict_not_after = None
        if (latitude is not None and latitude.zone in {"couch", "bed"}
            and presence._is_strongly_present(latitude)):
            latitude_at = latitude.captured_at
            if latitude_at.tzinfo is None:
                latitude_at = latitude_at.replace(tzinfo=timezone.utc)
            latitude_age = (captured_now - latitude_at).total_seconds()
            if latitude_age <= 8.0:
                conflict_not_after = captured_monotonic + max(0.0, -latitude_age - 2.0)
        desk_fill_acceptance = DeskAcceptanceGuard(
            engine, presence, captured_monotonic + 8.0
            - (captured_now - desktop_at).total_seconds(),
            conflict_not_after=conflict_not_after,
            source_readings=(("desktop", desk_fill_reading), ("latitude", latitude)),
        )
        if frame_mode == "gaming":
            from backend.services.lux_channel import LuxChannel
            channel = getattr(request.app.state, "bedroom_lux", None)
            snapshot = channel.snapshot("bedroom", 30.0) if isinstance(channel, LuxChannel) else None
            if snapshot is not None:
                desk_fill_acceptance = desk_fill_acceptance.with_lux(channel, snapshot)
                comfort_now = engine._now()
                gaming_comfort = (snapshot, engine._desk_floor_for_period(
                    period, comfort_now, mode="gaming", colored=True,
                ), engine._twilight_progress(period, comfort_now))
            else:
                # Missing lux cannot lend a physical-only brightness receipt.
                desk_fill_reading = None
                desk_fill_acceptance = None


    neutral_desk_lamps = (
        frame_mode == "watching" and (period == "evening" or night_binding is not None)
        and desk_fill_reading is not None
    )
    handoff_progress = (
        engine._twilight_progress(period, engine._now())
        if neutral_desk_lamps and period == "evening" else None
    )

    # Rust profile: hold a fixed ember color and drive the bedroom lamps'
    # BRIGHTNESS from the screen's whole-frame luma, so the room dims as Rust's
    # day/night cycle goes dark (the user's "dark in game → dimmer room" ask).
    # Color is NOT synced — Rust has no coherent ambient color. Both L2 and L5
    # are luma-driven on per-light envelopes (L5 subordinate, ~50-55% of L2) so
    # the clear-housing accent dims WITH L2 instead of towering over it when L2
    # floors out (the glare-pop the curator flagged + live feedback confirmed
    # 2026-06-08). Other games use the stable canonical gaming state below.
    if getattr(engine, "current_game", None) == "rust":
        luma = report.luma
        if luma is None:
            # Transitional fallback for an agent that predates the `luma` field
            # — derive it from the dominant color (a worse signal than real
            # frame luma, but keeps the path live until the desktop agent
            # restart ships it).
            luma = int(0.299 * report.r + 0.587 * report.g + 0.114 * report.b)
        # Under-fire glow (Phase 2): while RustEventService says the player is
        # taking sustained damage, tint the ember toward danger-red instead of
        # re-flashing. None = normal ember.
        rust_event = getattr(request.app.state, "rust_event", None)
        tint = rust_event.tint_for("2") if (
            rust_event is not None and rust_event.under_fire
        ) else None

        applied_rust: list[str] = []
        skipped_rust: dict[str, str] = {}
        for target in BEDROOM_SCREEN_SYNC_TARGETS:
            if target not in sync.target_lights:
                skipped_rust[target] = "no_target"
                continue
            if target in engine.manual_light_overrides:
                skipped_rust[target] = "manual_override"
                continue
            accepted = await sync.apply_rust_brightness(
                target, luma, period=period, source=report.source, tint=tint,
                final_guard=final_frame_guard(target),
                authority_lease=frame_leases.get(target),
            )
            if accepted is not False:
                applied_rust.append(target)
        resp: dict = {
            "status": "ok", "applied": bool(applied_rust),
            "lights": applied_rust, "profile": "rust",
        }
        if skipped_rust:
            resp["skipped"] = skipped_rust
        return await _finish_desk_frame(resp, gradient_submit)

    # Watching ambient lift: lux + weather scale the cap+floor so dim content
    # in a dim room doesn't drag L2 to eye-strain dimness. Generic gaming
    # bypasses this dynamic envelope and holds its canonical base; watching
    # retains the existing per-light cap/floor scaling below.
    #
    # D4 Part E: source the lux from the BEDROOM desktop-webcam channel, NOT
    # the living-room Latitude camera — L2/L5 are bedroom lamps, and a bright
    # living room must not dim them (the cross-room contamination that got
    # gaming dropped from LUX_MODES; bit us live 2026-06-02, living-room
    # mult 0.897 was throttling the bedroom gaming floors). Falls back to
    # neutral 1.0 only when the channel is uncalibrated, never updated,
    # or stale past the LuxChannel stale-reset window. Short desktop-agent gaps
    # keep the last EMA value so L2 does not pulse between lifted and neutral.
    bedroom_lux = getattr(request.app.state, "bedroom_lux", None)
    lux_mult = _bedroom_lux_multiplier(bedroom_lux)
    weather_condition = engine._get_current_weather_condition()

    def watching_ceiling(light_id, brightness, *, daylight=False):
        # Current policy can veto the original level, never raise or replace
        # it. Bind this check only through the immediate raw commit. A fresh
        # non-Desk update while queued is fine if the level is still safe.
        receipt = None
        if desk_context is None and isinstance(presence, PresenceFusion) and boundary is not None:
            from backend.services.lighting_authority import DeskAcceptanceGuard

            receipt = DeskAcceptanceGuard(engine, presence, float("inf"))
        live_zone, live_posture = screen_position()
        lux = 1.0 if daylight else _bedroom_lux_multiplier(getattr(request.app.state, "bedroom_lux", None))
        weather = None if daylight else engine._get_current_weather_condition()

        def cap_at(slot):
            return sync.get_cap("watching", light_id, live_zone, live_posture, slot, lux, weather)

        # Anchor before sampling wall time. A worker can cross a period
        # change after the last policy check. The same bound applies to
        # a deadband refresh even when there is no new bridge command.
        anchor = time.monotonic()
        edges = getattr(type(engine), "_watching_period_edges", None)
        now = engine._now() if callable(edges) else None
        live_period = engine._get_time_period()
        cutoff = frame_accepted_at + SCREEN_SYNC_FRESH_SECONDS
        if now is not None:
            for seconds, later in edges(engine, now, live_period):
                if brightness > cap_at(later):
                    cutoff = min(cutoff, anchor + seconds)
                    break
        return cap_at(live_period), receipt, cutoff

    # Per-light skip gate. A lamp may sit out a frame because the user
    # dragged its slider (manual_light_overrides) or because the LoL
    # champion service owns it mid-match.
    lol_service = getattr(request.app.state, "lol_champion_service", None)
    applied: list[str] = []
    skipped: list[str] = []
    skip_reasons: dict[str, str] = {}
    # Only an admitted foreground frame at an activated Desk may tint the
    # supporting pair. Never transfer this privilege to custom replay targets.
    edges = report.desk_frame.edges if report.desk_frame else None
    use_edges = (
        edges is not None and zone == "desk" and report.source == "desktop"
        and frame_game not in ("rust", "league", "lol", "league_of_legends")
        and (frame_mode == "gaming" or period == "day" or neutral_desk_lamps)
        and callable(getattr(gradient_submit, "support_current", None))
    )

    def edge_claim(lid):
        live = gradient_submit.support_live
        return lambda: (
            live() and lid not in engine.manual_light_overrides
            and lid not in engine._transit_light_overrides
            and _qualified_desktop_desk(presence)
        )

    for light_id in targets:
        if light_id in engine.manual_light_overrides:
            skipped.append(light_id)
            skip_reasons[light_id] = "manual_override"
            continue
        if lol_service is not None and lol_service.is_owning(light_id):
            skipped.append(light_id)
            skip_reasons[light_id] = "lol_champion"
            continue
        edge_args = {}
        support = None
        acceptance = desk_context
        if desk_fill_acceptance is not None and (light_id == "2" or neutral_desk_lamps):
            acceptance = desk_fill_acceptance
        if use_edges and light_id in ("2", "5"):
            support = gradient_submit.support_current
            acceptance = gradient_submit.support_guard
            if light_id == "2" and gaming_comfort is not None:
                acceptance = acceptance.with_lux(*desk_fill_acceptance.lux)
            edge_args = {
                "desk_edge": edges[0 if light_id == "2" else 1],
                "desk_ct_claim_current": edge_claim(light_id),
            }
            if frame_mode == "gaming" and getattr(gradient_submit, "valheim_fire", False) is True:
                edge_args["valheim_fire"] = True
        elif neutral_desk_lamps:
            edge_args["desk_ct_claim_current"] = partial(
                _desk_ct_claim_current, request.app.state, engine, presence, light_id, period, night_binding,
            )
        if (
            engine.current_mode == "watching"
            and report.source == "desktop"
            and (period == "day" or neutral_desk_lamps)
        ):
            accepted = await sync.apply_watching_daylight(
                light_id,
                period=period,
                handoff_progress=handoff_progress,
                watching_ceiling=partial(watching_ceiling, daylight=True),
                physical_acceptance=acceptance,
                **edge_args,
                source=report.source,
                zone=zone,
                posture=posture,
                lux_multiplier=lux_mult,
                weather_condition=weather_condition,
                final_guard=final_frame_guard(light_id, support),
                authority_lease=frame_leases.get(light_id),
                frame_sequence=sequences.get(light_id),
                desk_neutral_page=neutral_desk_page,
            )
        else:
            accepted = await sync.apply_color(
                light_id,
                report.r,
                report.g,
                report.b,
                mode=frame_mode,
                source=report.source,
                zone=zone,
                posture=posture,
                period=period,
                lux_multiplier=lux_mult,
                weather_condition=weather_condition,
                final_guard=final_frame_guard(light_id, support),
                authority_lease=frame_leases.get(light_id),
                frame_sequence=sequences.get(light_id),
                desk_neutral_page=neutral_desk_page,
                watching_ceiling=watching_ceiling if frame_mode == "watching" else None,
                desk_diffuse_fill=light_id == "2" and desk_fill_reading is not None,
                physical_acceptance=acceptance,
                **edge_args,
                gaming_comfort=gaming_comfort if light_id == "2" else None,
            )
        if accepted is not False:
            applied.append(light_id)

    response: dict = {
        "status": "ok",
        "applied": bool(applied),
        "lights": applied,
    }
    if (
        engine.current_mode == "watching"
        and report.source == "desktop"
        and period == "day"
    ):
        response["profile"] = "daylight_neutral"
    if source_authority["enforced"]:
        response["authoritative_source"] = authoritative_source
        response["authority_reason"] = source_authority["reason"]
    if skipped:
        response["skipped"] = skipped
        response["skip_reasons"] = skip_reasons
        # ``reason`` retained for back-compat; reports the first skip's reason.
        response["reason"] = skip_reasons[skipped[0]]
    return await _finish_desk_frame(response, gradient_submit)


@router.get("/screen-sync/status")
async def get_screen_sync_status(request: Request) -> dict:
    """
    Current screen sync state — whether the mode gate is open, when the
    last color arrived, what posted it, and whether the laptop loopback is on.
    """
    engine = getattr(request.app.state, "automation", None)
    sync = getattr(request.app.state, "screen_sync", None)
    loopback = getattr(request.app.state, "laptop_loopback", None)

    enabled_mode = (
        engine.current_mode in SCREEN_SYNC_MODES if engine else False
    )
    last_color_at = (
        sync.last_color_at.isoformat()
        if sync and sync.last_color_at
        else None
    )
    last_source = sync.last_source if sync else None
    laptop_loopback_running = loopback.running if loopback else False
    source_authority = (
        _watching_screen_sync_authority(engine, getattr(
            request.app.state, "presence", None,
        ))
        if engine is not None
        else {
            "enforced": False,
            "source": None,
            "reason": "automation_unavailable",
        }
    )
    authoritative_source = source_authority["source"]
    authoritative_targets = None
    if sync is not None and authoritative_source in {"desktop", "laptop"}:
        authoritative_targets = _screen_sync_target_lights(
            ScreenColorReport(r=0, g=0, b=0, source=authoritative_source),
            sync,
        )

    return {
        "enabled_mode": enabled_mode,
        "current_mode": engine.current_mode if engine else None,
        "last_color_at": last_color_at,
        "last_source": last_source,
        "laptop_loopback_enabled": laptop_loopback_running,
        "laptop_loopback_delivery": (
            loopback.delivery_health if loopback is not None else None
        ),
        "laptop_loopback_capture": (
            loopback.capture_health if loopback is not None else None
        ),
        "source_authority_enforced": source_authority["enforced"],
        "authoritative_source": authoritative_source,
        "authority_reason": source_authority["reason"],
        "authoritative_targets": authoritative_targets,
        "last_source_authoritative": (
            last_source == authoritative_source
            if authoritative_source is not None and last_source is not None
            else None
        ),
    }


@router.put("/screen-sync/laptop-enabled", dependencies=[Depends(require_api_key)])
async def set_laptop_loopback(
    toggle: LaptopLoopbackToggle, request: Request
) -> dict:
    """
    Toggle the in-process laptop screen capture loopback.

    This is the escape hatch for the rare TV-on-laptop scenario. Default off.
    Persists across restarts via the `screen_sync_laptop_enabled` app_setting.
    """
    loopback = getattr(request.app.state, "laptop_loopback", None)
    if loopback is None:
        raise HTTPException(
            status_code=503, detail="Laptop loopback not initialized"
        )

    if toggle.enabled:
        await loopback.start()
    else:
        await loopback.stop()

    await save_setting(SCREEN_SYNC_LAPTOP_KEY, {"enabled": toggle.enabled})
    logger.info(f"Laptop screen sync loopback set to enabled={toggle.enabled}")

    return {"status": "ok", "enabled": toggle.enabled}


@router.post("/mic/calibrate", dependencies=[Depends(require_api_key)])
async def calibrate_mic(request: Request) -> MicCalibrationResult:
    """
    Calibrate the ambient noise baseline.

    Measures background noise for 5 seconds and sets the detection threshold
    to 2x the average (to avoid false positives from normal room noise).
    """
    # This endpoint is a placeholder — actual calibration runs on the
    # ambient_monitor script. The server stores the threshold for reference.
    return MicCalibrationResult(threshold=800, avg_floor=400.0)


def _settings_engine(request: Request, *, require_live: bool = True):
    engine = getattr(request.app.state, "automation", None)
    if require_live and not engine:
        raise HTTPException(status_code=503, detail="Automation engine not initialized")
    return engine


@router.get("/config")
async def get_config(request: Request, require_live: bool = False) -> AutomationConfig:
    """Read automation settings. Use require_live to exclude startup defaults."""
    engine = _settings_engine(request, require_live=require_live)
    if not engine:
        return AutomationConfig()

    return AutomationConfig(
        enabled=engine.enabled,
        override_timeout_hours=engine.override_timeout_hours,
        gaming_effect=engine.gaming_effect,
    )


@router.put("/config", dependencies=[Depends(require_api_key)])
async def update_config(config: AutomationConfig, request: Request) -> dict:
    """Update automation configuration."""
    engine = _settings_engine(request)
    engine.enabled = config.enabled
    engine.override_timeout_hours = config.override_timeout_hours
    engine.gaming_effect = config.gaming_effect

    logger.info(f"Automation config updated: enabled={config.enabled}")
    return {"status": "ok"}


@router.post("/config", dependencies=[Depends(require_api_key)])
async def edit_config(
    change: AutomationEnableEdit | AutomationTimeoutEdit, request: Request,
) -> dict:
    """Change one runtime setting without replaying the rest of a tab's snapshot."""
    engine = _settings_engine(request)
    if isinstance(change, AutomationEnableEdit):
        engine.enabled = change.enabled
    else:
        engine.override_timeout_hours = change.override_timeout_hours
    return {"status": "ok", "config": (await get_config(request, require_live=True)).model_dump()}


# ---------------------------------------------------------------------------
# Schedule config
# ---------------------------------------------------------------------------

def _dict_to_schedule_config(data: dict) -> ScheduleConfig:
    """Convert saved JSON dict to ScheduleConfig dataclass."""
    import dataclasses
    valid_fields = {f.name for f in dataclasses.fields(DaySchedule)}

    config = ScheduleConfig()
    if "weekday" in data:
        filtered = {k: v for k, v in data["weekday"].items() if k in valid_fields}
        config.weekday = DaySchedule(**filtered)
    if "weekend" in data:
        filtered = {k: v for k, v in data["weekend"].items() if k in valid_fields}
        config.weekend = DaySchedule(**filtered)
    return config


@router.get("/schedule")
async def get_schedule(request: Request, require_live: bool = False) -> dict:
    """Settings must see the published schedule, even after a lost save response."""
    async with _schedule_lock:
        return _schedule_snapshot(request, require_live=require_live)


def _schedule_snapshot(request: Request, *, require_live: bool) -> dict:
    engine = _settings_engine(request, require_live=require_live)
    if not engine:
        return TimeScheduleConfig().model_dump()

    sc = engine.schedule_config
    return {
        "weekday": {
            "wake_hour": sc.weekday.wake_hour,
            "wake_brightness": sc.weekday.wake_brightness,
            "ramp_start_hour": sc.weekday.ramp_start_hour,
            "ramp_duration_minutes": sc.weekday.ramp_duration_minutes,
            "evening_start_hour": sc.weekday.evening_start_hour,
            "winddown_start_hour": sc.weekday.winddown_start_hour,
            "late_night_start_hour": sc.weekday.late_night_start_hour,
        },
        "weekend": {
            "wake_hour": sc.weekend.wake_hour,
            "wake_brightness": sc.weekend.wake_brightness,
            "ramp_start_hour": sc.weekend.ramp_start_hour,
            "ramp_duration_minutes": sc.weekend.ramp_duration_minutes,
            "evening_start_hour": sc.weekend.evening_start_hour,
            "winddown_start_hour": sc.weekend.winddown_start_hour,
            "late_night_start_hour": sc.weekend.late_night_start_hour,
        },
    }


async def _save_schedule(request: Request, config: TimeScheduleConfig) -> dict:
    engine = getattr(request.app.state, "automation", None)
    if not engine:
        raise HTTPException(status_code=503, detail="Automation engine not initialized")
    values = config.model_dump()
    schedule = _dict_to_schedule_config(values)
    await save_and_publish(
        save_setting(SCHEDULE_CONFIG_KEY, values),
        lambda: engine.update_schedule_config(schedule),
    )
    logger.info("Time schedule updated")
    return {"status": "ok", "config": values}


@router.put("/schedule", dependencies=[Depends(require_api_key)])
async def update_schedule(config: TimeScheduleConfig, request: Request) -> dict:
    """Replace the time-based lighting schedule."""
    async with _schedule_lock:
        return await _save_schedule(request, config)


@router.post("/schedule/{day}", dependencies=[Depends(require_api_key)])
async def edit_schedule(
    day: Literal["weekday", "weekend"], updates: dict[str, int], request: Request,
) -> dict:
    """Merge a dashboard edit with the latest committed schedule."""
    async with _schedule_lock:
        values = _schedule_snapshot(request, require_live=True)
        if not updates or updates.keys() - values[day].keys():
            raise HTTPException(status_code=422, detail="Expected lighting schedule fields")
        values[day].update(updates)
        try:
            config = TimeScheduleConfig.model_validate(values)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="Invalid lighting schedule") from exc
        return await _save_schedule(request, config)


# ---------------------------------------------------------------------------
# Mode brightness
# ---------------------------------------------------------------------------

@router.get("/mode-brightness")
async def get_mode_brightness(request: Request, require_live: bool = False) -> dict:
    """Read brightness multipliers. Use require_live to exclude startup defaults."""
    async with _brightness_lock:
        engine = _settings_engine(request, require_live=require_live)
        if not engine:
            return ModeBrightnessConfig().model_dump()
        return engine.mode_brightness


async def _save_brightness(request: Request, changes: dict[str, float]) -> dict:
    async with _brightness_lock:
        engine = _settings_engine(request)
        # Game Day and Pregame have runtime multipliers outside the dashboard schema.
        try:
            brightness = _brightness_values.validate_python(
                {**engine.mode_brightness, **changes}, strict=True,
            )
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="Invalid mode brightness") from exc
        await save_and_publish(
            save_setting(BRIGHTNESS_CONFIG_KEY, brightness),
            lambda: engine.update_mode_brightness(brightness),
        )
        logger.info("Mode brightness updated: %s", brightness)
        return brightness


@router.put("/mode-brightness", dependencies=[Depends(require_api_key)])
async def update_mode_brightness(
    config: ModeBrightnessConfig, request: Request
) -> dict:
    """Replace the dashboard brightness multipliers."""
    await _save_brightness(request, config.model_dump())
    return {"status": "ok"}


@router.post("/mode-brightness", dependencies=[Depends(require_api_key)])
async def edit_mode_brightness(changes: dict[str, StrictFloat], request: Request) -> dict:
    """Change one multiplier on the latest confirmed settings."""
    if len(changes) != 1 or changes.keys() - ModeBrightnessConfig.model_fields.keys():
        raise HTTPException(status_code=422, detail="Expected one brightness mode")
    return {"status": "ok", "config": await _save_brightness(request, changes)}


# ---------------------------------------------------------------------------
# Mode volume curves (GH#17 — per-mode Sonos volume targets + fade)
# ---------------------------------------------------------------------------

@router.get("/mode-volume")
async def get_mode_volume() -> dict:
    """Return the merged per-mode volume curves (defaults + persisted overrides)."""
    async with _volume_lock:
        persisted = await load_setting(MODE_VOLUME_CURVES_KEY)
        return ModeVolumeService.merged_config(persisted)


async def _save_volume(request: Request, overrides: dict, modes: list[str]) -> None:
    src = source_from_request(request, fallback="api:automation")
    await save_and_publish(
        save_setting(MODE_VOLUME_CURVES_KEY, overrides),
        lambda: logger.info("Mode volume curves updated by %s: %s", src, modes),
    )


@router.put("/mode-volume", dependencies=[Depends(require_api_key)])
async def update_mode_volume(
    config: ModeVolumeCurvesConfig, request: Request
) -> dict:
    """Update per-mode Sonos volume curves.

    Partial updates supported — any mode set to None is left at its
    previous persisted value (or the default if no persisted value exists).
    """
    incoming = config.model_dump(exclude_none=True)
    async with _volume_lock:
        existing = await load_setting(MODE_VOLUME_CURVES_KEY) or {}
        merged = {**existing, **incoming}
        await _save_volume(request, merged, list(incoming))
    return {"status": "ok", "config": merged}


@router.post("/mode-volume", dependencies=[Depends(require_api_key)])
async def edit_mode_volume(changes: dict[str, dict[str, StrictInt]], request: Request) -> dict:
    """Persist one curve field. Resolve unedited defaults only for the response."""
    if len(changes) != 1 or changes.keys() - ModeVolumeCurvesConfig.model_fields.keys():
        raise HTTPException(status_code=422, detail="Expected one volume mode")
    mode, change = next(iter(changes.items()))
    if len(change) != 1 or change.keys() - ModeVolumeCurve.model_fields.keys():
        raise HTTPException(status_code=422, detail="Expected one volume curve field")
    async with _volume_lock:
        existing = await load_setting(MODE_VOLUME_CURVES_KEY) or {}
        overrides = {**existing, mode: {**existing.get(mode, {}), **change}}
        curves = ModeVolumeService.merged_config(overrides)
        try:
            for curve in curves.values():
                ModeVolumeCurve.model_validate(curve, strict=True)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="Invalid mode volume curve") from exc
        await _save_volume(request, overrides, [mode])
        return {"status": "ok", "config": curves}


# ---------------------------------------------------------------------------
# Historical projector settings. Desktop Bed supplies location only.
# A selected sync ceiling can only lower the existing Watching limit.
# The reclined L1 setting does not acquire location-only authority.
# ---------------------------------------------------------------------------

_WATCHING_SYNC_KEYS = ("reclined_sync_cap", "upright_sync_cap")


def _watching_values(saved: dict) -> dict:
    return {key: saved.get(key, default) for key, default in WATCHING_POSTURE_DEFAULTS.items()}


def _selected_sync_caps(saved: dict) -> set[str]:
    # Legacy saves expanded even partial requests to all defaults. Recover
    # only distinct values from those rows. New saves record the fields
    # actually submitted so an intentional factory value survives restart.
    selected = saved.get("_selected_sync_caps")
    if not isinstance(selected, list):
        selected = []
    return {
        key for key in _WATCHING_SYNC_KEYS if key in saved
        and (key in selected or saved[key] != WATCHING_POSTURE_DEFAULTS[key])
    }


def apply_watching_posture(saved, sync, engine) -> None:
    saved = saved or {}
    if sync is not None:
        for key in _selected_sync_caps(saved):
            sync.set_cap_override("watching", "bed", key.removesuffix("_sync_cap"), saved[key])
    if engine is not None:
        engine.set_bed_reclined_l1_night(_watching_values(saved)["reclined_l1_night"])


@router.get("/watching-posture")
async def get_watching_posture() -> dict:
    """Return the current watching-posture tuning values.

    Reads from persisted storage if present, otherwise returns the defaults
    that match the in-code fallback in screen_sync.py and automation_engine.
    """
    async with _watching_lock:
        saved = await load_setting(WATCHING_POSTURE_KEY)
        return _watching_values(saved or {})


@router.put("/watching-posture", dependencies=[Depends(require_api_key)])
async def update_watching_posture(config: dict, request: Request) -> dict:
    """Update the watching-posture tuning values.

    Accepts any subset of the three keys; each value is clamped to 1..100.
    Writes through to the live screen_sync + automation engine so the change
    takes effect on the next reconciliation without a restart.
    """
    cleaned: dict[str, int] = {}
    for key in WATCHING_POSTURE_DEFAULTS:
        if key in config and config[key] is not None:
            cleaned[key] = max(1, min(100, int(config[key])))

    if not cleaned:
        raise HTTPException(status_code=400, detail="No valid keys provided")

    async with _watching_lock:
        saved = await load_setting(WATCHING_POSTURE_KEY) or {}
        merged = {**_watching_values(saved), **cleaned}
        selected = _selected_sync_caps(saved) | (cleaned.keys() & _WATCHING_SYNC_KEYS)
        # Replace only owned fields. Do not accept or expose any unrelated keys.
        record = {**saved, **merged, "_selected_sync_caps": sorted(selected)}
        await save_and_publish(
            save_setting(WATCHING_POSTURE_KEY, record),
            lambda: apply_watching_posture(
                record, getattr(request.app.state, "screen_sync", None),
                getattr(request.app.state, "automation", None),
            ),
        )

    logger.info(f"Watching posture tuning updated: {cleaned}")
    return {"status": "ok", "config": merged}


@router.get("/rust-lighting")
async def get_rust_lighting(request: Request) -> dict:
    """Return the live Rust luma-brightness config (envelope + ember + luma).

    Reads from the live screen_sync service so it reflects defaults merged with
    any persisted tweaks. Shape matches the PUT body. 503 if screen_sync isn't
    wired (boot/tests)."""
    sync = getattr(request.app.state, "screen_sync", None)
    if sync is None:
        raise HTTPException(status_code=503, detail="Screen sync not initialized")
    return {"status": "ok", "config": sync.get_rust_config()}


@router.put("/rust-lighting", dependencies=[Depends(require_api_key)])
async def update_rust_lighting(config: dict, request: Request) -> dict:
    """Live-tune the Rust luma-brightness profile WITHOUT a redeploy.

    Accepts a full or partial config — e.g. ``{"envelope": {"2": {"night":
    [50, 170]}}}`` bumps only L2's night range. The service validates/clamps,
    applies it to the live knobs (effective on the next screen-color frame,
    ~2.5s), and the full resolved config is persisted to app_settings so it
    survives restarts. This is the no-deploy tuning loop for "a tad dimmer /
    brighter" feedback."""
    sync = getattr(request.app.state, "screen_sync", None)
    if sync is None:
        raise HTTPException(status_code=503, detail="Screen sync not initialized")

    merged = sync.apply_rust_config(config)
    await save_setting(RUST_LIGHTING_KEY, merged)
    logger.info("Rust lighting config updated: %s", config)
    return {"status": "ok", "config": merged}


@router.post("/rust-event", dependencies=[Depends(require_api_key)])
async def receive_rust_event(report: RustEventReport, request: Request) -> dict:
    """Ingest a Rust in-game event from the desktop screen agent (Phase 2).

    Damage pings drive the L2/L5 flinch + under-fire glow. Cheaply gated to
    gaming+rust (the agent only posts during Rust anyway); off-context pings
    are accepted and dropped so the agent never errors."""
    rust_event = getattr(request.app.state, "rust_event", None)
    engine = getattr(request.app.state, "automation", None)
    if rust_event is None or engine is None:
        raise HTTPException(status_code=503, detail="Rust event service not initialized")

    if engine.current_mode != "gaming" or getattr(engine, "current_game", None) != "rust":
        return {"status": "ok", "reaction": "not_rust"}
    if report.type != "damage":
        return {"status": "ok", "reaction": "ignored_type"}

    result = await rust_event.report_damage(report.score, period=engine._get_time_period())
    return {"status": "ok", **result}


@router.get("/rust-event-config")
async def get_rust_event_config(request: Request) -> dict:
    """Return the live Rust event-reaction config (flinch/tint/cooldown knobs)."""
    svc = getattr(request.app.state, "rust_event", None)
    if svc is None:
        raise HTTPException(status_code=503, detail="Rust event service not initialized")
    return {"status": "ok", "config": svc.get_config()}


@router.put("/rust-event-config", dependencies=[Depends(require_api_key)])
async def update_rust_event_config(config: dict, request: Request) -> dict:
    """Live-tune the damage reaction (cooldown, release, threshold, flinch +
    tint colors) WITHOUT a redeploy. Partial-merge + validate + persist, same
    no-deploy loop as the brightness envelope. Applies to the next event."""
    svc = getattr(request.app.state, "rust_event", None)
    if svc is None:
        raise HTTPException(status_code=503, detail="Rust event service not initialized")
    merged = svc.apply_config(config)
    await save_setting(RUST_EVENT_CONFIG_KEY, merged)
    logger.info("Rust event config updated: %s", config)
    return {"status": "ok", "config": merged}


# ---------------------------------------------------------------------------
# Mode → Scene overrides (use Hue scenes instead of hardcoded light states)
# ---------------------------------------------------------------------------

VALID_MODES = {"gaming", "working", "watching", "relax", "cooking", "social"}
VALID_PERIODS = {"day", "evening", "night"}


@router.get("/mode-scenes")
async def get_mode_scene_overrides(request: Request) -> dict:
    """List all mode → scene overrides."""
    from backend.database import async_session
    from backend.models import ModeSceneOverride
    from sqlalchemy import select

    async with async_session() as session:
        result = await session.execute(select(ModeSceneOverride))
        overrides = result.scalars().all()

    return {
        "overrides": [
            {
                "mode": o.mode,
                "time_period": o.time_period,
                "scene_id": o.scene_id,
                "scene_source": o.scene_source,
                "scene_name": o.scene_name,
            }
            for o in overrides
        ]
    }


@router.put("/mode-scenes/{mode}/{time_period}", dependencies=[Depends(require_api_key)])
async def set_mode_scene_override(
    mode: str, time_period: str, request: Request
) -> dict:
    """Map a scene to a mode + time period, overriding default light states."""
    if mode not in VALID_MODES:
        raise HTTPException(status_code=400, detail=f"Invalid mode: {mode}")
    if time_period not in VALID_PERIODS:
        raise HTTPException(status_code=400, detail=f"Invalid period: {time_period}")

    body = await request.json()
    scene_id = body.get("scene_id")
    scene_source = body.get("scene_source", "bridge")
    scene_name = body.get("scene_name", "")

    if not scene_id:
        raise HTTPException(status_code=400, detail="scene_id is required")

    from backend.database import async_session
    from backend.models import ModeSceneOverride
    from sqlalchemy import select

    async with async_session() as session:
        result = await session.execute(
            select(ModeSceneOverride).where(
                ModeSceneOverride.mode == mode,
                ModeSceneOverride.time_period == time_period,
            )
        )
        existing = result.scalar_one_or_none()

        if existing:
            existing.scene_id = scene_id
            existing.scene_source = scene_source
            existing.scene_name = scene_name
        else:
            session.add(ModeSceneOverride(
                mode=mode,
                time_period=time_period,
                scene_id=scene_id,
                scene_source=scene_source,
                scene_name=scene_name,
            ))
        await session.commit()

    # Reload overrides cache in the automation engine
    engine = getattr(request.app.state, "automation", None)
    if engine:
        await engine.load_scene_overrides()

    logger.info("Mode scene override set: %s/%s → %s (%s)", mode, time_period, scene_name, scene_source)
    return {"status": "ok"}


@router.delete("/mode-scenes/{mode}/{time_period}", dependencies=[Depends(require_api_key)])
async def delete_mode_scene_override(
    mode: str, time_period: str, request: Request
) -> dict:
    """Remove a mode → scene override, reverting to default light states."""
    from backend.database import async_session
    from backend.models import ModeSceneOverride
    from sqlalchemy import select

    async with async_session() as session:
        result = await session.execute(
            select(ModeSceneOverride).where(
                ModeSceneOverride.mode == mode,
                ModeSceneOverride.time_period == time_period,
            )
        )
        existing = result.scalar_one_or_none()
        if existing:
            await session.delete(existing)
            await session.commit()

    # Reload overrides cache
    engine = getattr(request.app.state, "automation", None)
    if engine:
        await engine.load_scene_overrides()

    logger.info("Mode scene override removed: %s/%s", mode, time_period)
    return {"status": "ok"}


# Phone-presence detection (WiFi/ARP/iPhone Shortcut webhooks) was retired
# 2026-04-27 — iOS Shortcut flap was unfixable, BLE-on-iPhone is impractical
# without a custom app, and camera + activity signals already cover "is
# someone here?". Hue native geofencing handles arrival/departure lighting.
