"""
Application bootstrap — startup and shutdown lifecycle.

Hosts the FastAPI ``lifespan`` context manager that wires every
service in dependency order, kicks off polling tasks, and tears
everything down cleanly. Lives in its own module so ``main.py``
can stay focused on app construction, middleware, and routing.

Construction order is intentional and dependency-respecting (see
``docs/Audit_Summary.txt`` → "Backend DI cleanup"). Dependencies
flow in via constructor kwargs; no post-construction
``service._attr = dep`` back-fills.
"""
from __future__ import annotations

import asyncio
import logging
import re
import subprocess
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from datetime import datetime, timezone

from fastapi import FastAPI

from backend.config import PROJECT_ROOT, STATIC_DIR, TTS_DIR, read_apple_replay_url, settings
from backend.database import init_db
from backend.services.automation_engine import AutomationEngine
from backend.services.event_logger import EventLogger
from backend.services.hue_fixtures import HueFixtures
from backend.services.hue_service import HueService
from backend.services.light_state_calculator import ALL_LIGHT_IDS
from backend.services.hue_v2_service import HueV2Service
from backend.services.library_import_service import LibraryImportService
from backend.services.mode_volume_service import ModeVolumeService
from backend.services.morning_routine import MorningRoutineService
from backend.services.music_mapper import MusicMapper
from backend.services.recommendation_service import RecommendationService
from backend.services.scheduler import AsyncScheduler, ScheduledTask
from backend.services.lol_champion_service import LoLChampionService
from backend.services.screen_sync import LaptopLoopbackCapture, ScreenSyncService
from backend.services.sonos_service import SonosService
from backend.services.tts_service import TTSService
from backend.services.websocket_manager import WebSocketManager
from backend.utils.logger import logger  # noqa: F401 — triggers logging setup

# Logger name kept as "home_hub.main" intentionally — these lifecycle
# messages predate this module, and existing log-tail / alert tooling
# (if any) keys on the historical name. A future commit can rename it
# alongside whatever consumes these lines.
app_logger = logging.getLogger("home_hub.main")


async def _safe_shutdown(name: str, factory) -> None:
    """
    Run a teardown step and log+continue on failure.

    `factory` is a zero-arg callable that returns the awaitable — that way
    an AttributeError while building the coroutine (e.g. attribute missing
    on app.state) is caught too, not just exceptions raised during execution.
    """
    try:
        await factory()
    except Exception as e:
        app_logger.error("shutdown step %r failed: %s", name, e, exc_info=True)


def _start_desk_history(state):
    """Share one collector across both listeners. Disabled installs open no store."""
    state.desk_history = None
    if not settings.HOME_HUB_DESK_HISTORY_ENABLED:
        return None

    from backend.services.desk_history import DeskHistory

    state.desk_history = DeskHistory(state)
    return asyncio.create_task(state.desk_history.run(state), name="desk_history")


async def _stop_desk_history(state, task):
    state.desk_history = None
    if task is not None:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def _capture_build_identity() -> tuple[str, str | None]:
    """Trusted startup checkout observation, not loaded-code attestation.

    Intentionally stale across deployments that do not restart the backend.
    Resolve mutable HEAD only once; abbreviation uses that immutable commit.
    Unknown Git identity uses the existing UUID short-ID fallback, never a SHA.
    """
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "rev-parse", *args], cwd=PROJECT_ROOT,
            capture_output=True, text=True, timeout=2, check=True,
        ).stdout.strip()

    full = None
    try:
        candidate = git("HEAD^{commit}")
        if re.fullmatch(r"[0-9a-f]{40}", candidate, flags=re.ASCII):
            full = candidate
            short = git("--short", full)
            if (re.fullmatch(r"[0-9a-f]{4,40}", short, flags=re.ASCII)
                    and full.startswith(short)):
                return short, full
    except (subprocess.SubprocessError, OSError, UnicodeError):
        pass
    return uuid.uuid4().hex[:8], full


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown lifecycle for the application."""
    app.state.bootstrap_ready = False
    app_logger.info("Starting Home Hub...")

    app.state.build_id, app.state.build_sha = _capture_build_identity()
    app_logger.info(f"Build ID: {app.state.build_id}")

    # Initialize database
    await init_db()
    app_logger.info("Database initialized")

    # WebSocket manager
    ws_manager = WebSocketManager()
    app.state.ws_manager = ws_manager

    # Heartbeat registry — long-running tasks call .tick(name) once per
    # iteration; /health flags any whose age > 2x expected interval. Has
    # to live before service construction so each service can be wired
    # via set_heartbeat_registry().
    from backend.services.heartbeat import HeartbeatRegistry
    heartbeats = HeartbeatRegistry()
    app.state.heartbeats = heartbeats

    # Source-trust registry — sanity (not just liveness) per source. Services
    # push one observation per poll via .observe(name, {...}); /health merges
    # the verdict with heartbeat + breaker state. The ML quarantine gate
    # consults verdict(source) before logging a learnable sample so a live-but-
    # garbage source (the 2026-05-27 lux-pin) can't poison the predictor again.
    from backend.services.source_trust import SourceTrust, register_audio_ml
    source_trust = SourceTrust()
    app.state.source_trust = source_trust
    # audio_ml has no backend service object (fed by ambient_monitor POSTs to
    # /api/learning/audio-decision), so register its sanity predicate here. The
    # camera lane self-registers from CameraService on enable/resume.
    register_audio_ml(source_trust)

    # Hue Bridge (v1 — basic light control)
    hue = HueService(
        bridge_ip=settings.HUE_BRIDGE_IP,
        username=settings.HUE_USERNAME,
        bridge_id=settings.HUE_BRIDGE_ID,
    )
    hue.limit_inventory(ALL_LIGHT_IDS)
    await hue.connect()
    app.state.hue = hue
    app_logger.info(f"Hue bridge: {'connected' if hue.connected else 'NOT connected'}")

    # Hue v2 API (native scenes + dynamic effects)
    hue_v2 = HueV2Service(
        bridge_ip=settings.HUE_BRIDGE_IP,
        username=settings.HUE_USERNAME,
        bridge_id=hue.bridge_id or settings.HUE_BRIDGE_ID,
    )
    hue_v2.limit_inventory(ALL_LIGHT_IDS)
    if hue.connected:
        await hue_v2.connect()
    app.state.hue_v2 = hue_v2
    app_logger.info(
        f"Hue v2 API: {'connected' if hue_v2.connected else 'NOT connected'}"
    )

    from backend.services.lighting_transition_boundary import (
        LightingTransitionBoundary,
    )
    lighting_transition_boundary = LightingTransitionBoundary(hue)
    hue.set_transition_boundary(lighting_transition_boundary)
    app.state.lighting_transition_boundary = lighting_transition_boundary

    # Sonos speaker
    sonos = SonosService(sonos_ip=settings.SONOS_IP)
    await sonos.discover()
    app.state.sonos = sonos
    app_logger.info(f"Sonos: {'connected' if sonos.connected else 'NOT connected'}")

    # TTS service
    TTS_DIR.mkdir(parents=True, exist_ok=True)
    tts = TTSService(
        sonos_service=sonos,
        static_dir=STATIC_DIR,
        local_ip=settings.LOCAL_IP,
        voice=settings.TTS_VOICE,
        default_volume=settings.TTS_VOLUME,
    )
    app.state.tts = tts

    # Screen sync service — receiver for RGB colors posted by the desktop
    # pc_agent (or laptop loopback). Holds per-light smoothing state for all
    # sync-capable lamps; the route scopes desktop/Rust to L2+L5 and Latitude
    # laptop watching to L1+L3+L4. The capture loop lives elsewhere.
    screen_sync = ScreenSyncService(
        hue_service=hue,
        target_light_ids=["2", "5", "1", "3", "4"],
        transition_boundary=lighting_transition_boundary,
    )
    app.state.screen_sync = screen_sync

    # Laptop loopback — opt-in screen capture that runs in-process on the
    # laptop and POSTs to localhost (TV-on-laptop escape hatch). Default off.
    laptop_loopback = LaptopLoopbackCapture()
    app.state.laptop_loopback = laptop_loopback

    # Automation engine — load persisted schedule + brightness config
    from backend.api.routes.routines import load_setting, save_setting
    from backend.api.routes.automation import (
        SCHEDULE_CONFIG_KEY, BRIGHTNESS_CONFIG_KEY, SCREEN_SYNC_LAPTOP_KEY,
        WATCHING_POSTURE_KEY, WATCHING_POSTURE_DEFAULTS, RUST_LIGHTING_KEY,
        RUST_EVENT_CONFIG_KEY,
        _dict_to_schedule_config,
    )
    from backend.services.automation_engine import ScheduleConfig

    saved_schedule = await load_setting(SCHEDULE_CONFIG_KEY)
    schedule_config = (
        _dict_to_schedule_config(saved_schedule)
        if saved_schedule
        else ScheduleConfig()
    )
    saved_brightness = await load_setting(BRIGHTNESS_CONFIG_KEY)
    saved_watching_posture = await load_setting(WATCHING_POSTURE_KEY)
    saved_rust_lighting = await load_setting(RUST_LIGHTING_KEY)
    saved_rust_event = await load_setting(RUST_EVENT_CONFIG_KEY)

    from backend.services.audio_ownership import AudioOwnershipService
    audio_ownership = AudioOwnershipService(
        setting_loader=load_setting,
        setting_saver=save_setting,
    )
    await audio_ownership.load()
    app.state.audio_ownership = audio_ownership
    sonos.attach_audio_ownership(audio_ownership)
    tts.attach_audio_ownership(audio_ownership)
    await tts.recover_stale_interruption()
    app_logger.info("Audio ownership authority initialized")

    # Event logger — captures mode transitions, light adjustments, Sonos events
    event_logger = EventLogger()
    app.state.event_logger = event_logger
    # Background retry loop for transient DB errors (SQLite WAL locks).
    # Registered to tasks below so the existing cancel-and-wait path tears it down.
    event_logger_retry_task = await event_logger.start()

    # Screen-sync writes the bridge directly (bypassing the engine), so wire
    # the event logger into it now that it exists — synced colors get
    # throttled-logged to light_adjustments with trigger='screen_sync'
    # (closes audit syncfight-3; screen_sync was constructed earlier above).
    screen_sync.set_event_logger(event_logger)

    # Event query service — read-only aggregation over event tables
    from backend.services.event_query_service import EventQueryService
    app.state.event_query_service = EventQueryService()

    # Weather service (NWS API — no key required, free alerts). Constructed
    # before AutomationEngine so it flows in via the constructor; previously
    # this lived after automation and was back-filled, which is the
    # late-binding pattern this section now avoids.
    from backend.services.weather_service import WeatherService
    weather_service = WeatherService(
        latitude=settings.WEATHER_LATITUDE,
        longitude=settings.WEATHER_LONGITUDE,
        location_label=settings.WEATHER_LOCATION_LABEL,
        preferred_stations=settings.WEATHER_PREFERRED_STATIONS,
    )
    app.state.weather_service = weather_service
    # Own weather freshness in the backend rather than dashboard polling.
    # start() schedules background work and never waits for NWS at boot.
    await weather_service.start()
    # Wire weather into the event logger so log_light_adjustment captures
    # weather_class for the LightingLearner weather-aware retrain (Layer 3).
    event_logger.set_weather_service(weather_service)
    logger.info("Weather service initialized (NWS API)")

    # ML services — model manager + learners + fusion. All built before
    # AutomationEngine so engine takes them via constructor kwargs (no
    # post-construction `automation._x = y` back-fills).
    from backend.services.ml.model_manager import ModelManager
    from backend.services.ml.lighting_learner import LightingPreferenceLearner
    from backend.services.ml.ml_logger import MLDecisionLogger
    from backend.services.ml.confidence_fusion import ConfidenceFusion

    model_manager = ModelManager()
    await model_manager.load_all()
    app.state.model_manager = model_manager

    lighting_learner = LightingPreferenceLearner(model_manager)
    model_manager.register_learner(lighting_learner)
    app.state.lighting_learner = lighting_learner
    # One-shot recalc on boot. Cheap (DB scan + EMA over ≤14d of user-trigger
    # rows, typically <2s). Ensures the persisted lighting_prefs.json reflects
    # the *current* learning logic — important when the collapse / EMA rules
    # change between deploys and the nightly recalc at 04:00 hasn't run yet.
    try:
        await lighting_learner.recalculate()
    except Exception:
        logger.exception("Boot-time lighting_learner.recalculate() failed")

    ml_logger = MLDecisionLogger(ws_manager=ws_manager)
    ml_logger.set_source_trust_registry(source_trust)
    app.state.ml_logger = ml_logger

    # Behavioral predictor — graceful degradation if lightgbm missing.
    behavioral_predictor = None
    try:
        from backend.services.ml.behavioral_predictor import BehavioralPredictor
        behavioral_predictor = BehavioralPredictor(model_manager)
        model_manager.register_learner(behavioral_predictor)
        app_logger.info(
            "Behavioral predictor initialized (status=%s)",
            behavioral_predictor._status,
        )
    except ImportError:
        app_logger.warning(
            "lightgbm not installed — behavioral predictor disabled"
        )
    app.state.behavioral_predictor = behavioral_predictor

    confidence_fusion = ConfidenceFusion()
    confidence_fusion.set_source_trust_registry(source_trust)
    app.state.confidence_fusion = confidence_fusion
    app_logger.info("Confidence fusion initialized")

    # Presence fusion — multi-source attendance / zone / posture merger.
    # No dependencies; sources register against it after they're built
    # (Latitude camera_service callback below, desktop pc_agent via
    # /api/camera/observation POST endpoint). Constructed unconditionally
    # so the merged surface is always available — when no source has
    # reported yet, it degrades to "not at desk, no posture committed",
    # matching the no-camera baseline.
    from backend.services.presence_fusion import PresenceFusion
    presence = PresenceFusion()
    app.state.presence = presence
    event_logger.set_presence_fusion(presence)
    app_logger.info("Presence fusion initialized")

    # Bedroom lux channel (D4) — per-room ambient lux for the bedroom, fed by
    # the desktop pc_agent's webcam lux POSTs (/api/camera/desktop/lux). The
    # living-room channel lives on camera_service; this is the bedroom's, so
    # bedroom modes (gaming/working/watching) can adapt against a room-correct
    # baseline. Seeded from the saved calibration; None baseline until the
    # desktop cam is calibrated, in which case the channel returns no usable
    # reading. #136 consumes it only when fresh physical Desk authority is
    # established; other rooms never inherit bedroom-camera brightness.
    from backend.services.lux_channel import LuxChannel
    _lux_cal = await load_setting("desktop_lux_calibration_config") or {}
    app.state.bedroom_lux = LuxChannel(
        "bedroom", baseline_lux=_lux_cal.get("baseline_lux"),
    )
    app_logger.info(
        "Bedroom lux channel initialized (calibrated=%s)",
        _lux_cal.get("baseline_lux") is not None,
    )

    # Music bandit — Thompson sampling playlist selection. Built before
    # MusicMapper so it can be passed via constructor.
    from backend.services.ml.music_bandit import MusicBandit
    music_bandit = MusicBandit(model_manager)
    model_manager.register_learner(music_bandit)
    app.state.music_bandit = music_bandit
    app_logger.info("Music bandit initialized (%d arms)", len(music_bandit._arms))

    app_logger.info("ML services initialized")

    # Rule engine — learns time-based mode patterns, nudges user.
    # Takes confidence_fusion via constructor (was previously back-filled).
    from backend.services.rule_engine_service import RuleEngineService
    rule_engine = RuleEngineService(
        ws_manager=ws_manager,
        confidence_fusion=confidence_fusion,
        ml_logger=ml_logger,
    )
    app.state.rule_engine = rule_engine

    # Music mapper — takes music_bandit via constructor (was back-filled).
    # Phase B (2026-05-12): weather_service threaded in so the bandit picks
    # context-aware playlists per (mode, period, weather_class, title) arm key.
    music_mapper = MusicMapper(
        sonos_service=sonos,
        ws_manager=ws_manager,
        event_logger=event_logger,
        music_bandit=music_bandit,
        weather_service=weather_service,
        # GAMEDAY_SPEC §10.3 — pregameday→gameday transition handler needs
        # TTS access for the stakes-tier announcement at T-30.
        tts_service=tts,
        audio_ownership=audio_ownership,
        setting_loader=load_setting,
    )
    await music_mapper.load_from_db()
    music_mapper.game_music_enabled = settings.GAME_MUSIC_AUTOPLAY
    app.state.music_mapper = music_mapper

    # Ambient sound service — takes weather_service via constructor for real
    # this time (was previously passed as a getattr that returned None, then
    # back-filled).
    from backend.services.ambient_sound_service import AmbientSoundService
    ambient_sound = AmbientSoundService(
        ws_manager=ws_manager,
        weather_service=weather_service,
        sonos=sonos,
        audio_ownership=audio_ownership,
    )
    await ambient_sound.load_from_db()
    ambient_sound.scan_sounds()
    app.state.ambient_sound = ambient_sound

    # Effect manager — owns Hue v2 dynamic-effect lifecycle (stop/start
    # ordering, same-effect skip, weather-effect fallback). Constructed
    # before AutomationEngine so it can be passed in via DI.
    from backend.services.effect_manager import EffectManager
    effect_manager = EffectManager(
        hue_v2=hue_v2, weather_service=weather_service,
        transition_boundary=lighting_transition_boundary,
    )
    app.state.effect_manager = effect_manager

    # Automation engine — every collaborator now flows in via the
    # constructor. Replaces the previous shape that took 4 args and
    # back-filled 8 more attributes after construction.
    automation = AutomationEngine(
        hue=hue, hue_v2=hue_v2, ws_manager=ws_manager,
        schedule_config=schedule_config,
        mode_brightness=saved_brightness or None,
        event_logger=event_logger,
        weather_service=weather_service,
        sonos=sonos,
        screen_sync=screen_sync,
        music_mapper=music_mapper,
        rule_engine=rule_engine,
        lighting_learner=lighting_learner,
        ml_logger=ml_logger,
        behavioral_predictor=behavioral_predictor,
        confidence_fusion=confidence_fusion,
        effect_manager=effect_manager,
        presence_fusion=presence,
        bedroom_lux=app.state.bedroom_lux,
    )
    app.state.automation = automation
    # Off-dashboard skip emitter — wire after both event_logger and
    # automation exist so poll_state_loop can label skips with the
    # current mode. Pre-2026-05-25, only dashboard ws skips emitted
    # event_type="skip" rows; physical/Alexa/Sonos-app skips were
    # invisible to the music bandit's reward signal.
    sonos.attach_event_logger(event_logger, automation)
    await automation.load_scene_overrides()
    await automation.load_dnd_state()
    # Restore the exact role before the engine considers any persisted hold.
    app.state.hue_fixtures = HueFixtures(
        hue, hue_v2, automation, lighting_transition_boundary,
        load_setting=load_setting, save_setting=save_setting,
        travel_armed=lambda: getattr(app.state, "travel_armed", False),
    )
    await app.state.hue_fixtures.restore()
    await automation.load_override_state()
    # Rehydrate the latest pending rule-suggestion across restarts. Without
    # this, a deploy mid-suggestion would drop the in-memory pointer and
    # the kiosk would lose the Home banner on WS reconnect. Mirrors the
    # load_override_state() pattern above.
    await rule_engine.restore_pending_on_boot()

    # Music mapper consults automation.is_dnd_active() to suppress auto-play
    # / weather suggestions during a DND window — wired post-construction
    # because both services need to exist before the link is established.
    music_mapper.set_automation(automation)
    ambient_sound.set_automation(automation)

    # Away mode shelved 2026-05-21 — three pivots (Hue REST polling,
    # Hue v2 SSE behavior_instance events, ARP-based LAN presence) all
    # failed against either Signify's third-party API gating or iOS sleep
    # behavior on this apartment's router topology. The Hue iOS app's
    # native Home & Away automations (which turn entire-home lights on/off
    # via bridge recipes) integrate cleanly with the existing
    # `_check_external_off` mechanism in automation_engine.run_loop —
    # autonomous setters skip while the apartment is dark. See memory
    # entry `project_away_mode_shelved.md` before attempting another
    # presence-detection design.

    # Mode-change callbacks — runtime event subscriptions, separate from
    # dependency injection. Registered after automation exists.
    #
    # GameDayService (Phase B slice A) does NOT register a mode-change
    # callback — it sets modes (T-30 pre-kickoff, T+30 post-game clear),
    # it doesn't listen. Its instantiation lives further down with the
    # other late-stage services (~line 620). Music for `gameday` comes via
    # mode_playlists + MusicMapper's existing on_mode_change auto-play —
    # no callback ordering surgery needed. See docs/GAMEDAY_SPEC.md §3.2.
    automation.register_on_mode_change(music_mapper.on_mode_change_wrapper)
    automation.register_on_mode_change(ambient_sound.on_mode_change_wrapper)
    ml_logger.set_forecast_exit_reader(automation.forecast_exit)
    automation.register_on_mode_change(ml_logger.on_mode_change)

    # League champion → bedroom-lamp color override. Service is gaming-mode-
    # gated internally; the mode-change callback clears its state when the
    # engine leaves gaming so screen-sync resumes on the bedroom lamps.
    lol_champion = LoLChampionService(
        hue_service=hue, automation_engine=automation, ws_manager=ws_manager,
    )
    app.state.lol_champion_service = lol_champion
    automation.register_external_light_owner(lol_champion)
    automation.register_on_mode_change(lol_champion.on_mode_change)

    # Rust damage-reaction (Phase 2): L2/L5 flinch + under-fire glow driven by
    # the desktop agent's screen-edge vignette detection. Restore persisted
    # feel knobs; the release loop is added to `tasks` below.
    from backend.services.rust_event_service import RustEventService
    rust_event = RustEventService(
        hue_service=hue, screen_sync=screen_sync,
        automation_engine=automation, ws_manager=ws_manager,
    )
    if saved_rust_event:
        rust_event.apply_config(saved_rust_event)
    app.state.rust_event = rust_event

    # Per-mode Sonos volume curves (GH#17). Fades the speaker to a mode-shaped
    # target on transition. Pure-policy split: see mode_volume_policy.py.
    # ambient_sound passed in so the service can skip its fade when ambient is
    # mirroring (ambient has its own per-mode volume policy, see
    # ambient_sound_service._sync_sonos_volume).
    mode_volume = ModeVolumeService(
        sonos,
        automation,
        tts_service=tts,
        ambient_sound_service=ambient_sound,
        audio_ownership=audio_ownership,
    )
    mode_volume.game_music_enabled = music_mapper.game_music_enabled
    automation.register_on_mode_change(mode_volume.on_mode_change)
    app.state.mode_volume = mode_volume

    # "Good night" TTS on entry into sleeping mode. Suppressed when the
    # watching_sleep_guard fires (Anthony's already asleep — speaking
    # "Good night" at 03:00 would wake him up). The callback fan-out
    # only passes `mode`, so we read the source off the engine itself —
    # set_manual_override stamps `_override_source` BEFORE firing
    # callbacks, so `automation.override_source` is current.
    async def _sleeping_tts(new_mode: str, **_kwargs) -> None:
        if new_mode != "sleeping":
            return
        if automation.override_source == "watching_sleep_guard":
            return

        async def _speak_then_reassert_sleeping_silence() -> None:
            cancelled = False
            try:
                await tts.speak("Good night.", volume=10)
            except asyncio.CancelledError:
                cancelled = True
                raise
            finally:
                # TTS is a stronger temporary volume owner and may cancel the
                # in-flight mode ramp. Once the intentional Good-night speech
                # finishes, Sleeping must still converge to its authoritative 0.
                if not cancelled and automation.current_mode == "sleeping":
                    await mode_volume.on_mode_change("sleeping")

        asyncio.create_task(_speak_then_reassert_sleeping_silence())

    automation.register_on_mode_change(_sleeping_tts)

    # Pregameday → gameday audio dispatch (GAMEDAY_SPEC §10.3). Fires at the
    # T-30 flip when the engine transitions from pregameday into gameday.
    # Closure-tracks the previous mode since callback fan-out only passes
    # the new mode. Reads playoff stakes from app_settings (populated by
    # the Tuesday playoff_state_refresh ScheduledTask in Phase 4) and
    # dispatches TTS + (conditionally) Sonos hype via music_mapper.
    _pregame_state = {"prev_mode": None}

    async def _pregame_audio_dispatch(new_mode: str, **_kwargs) -> None:
        prev = _pregame_state["prev_mode"]
        _pregame_state["prev_mode"] = new_mode
        if not (prev == "pregameday" and new_mode == "gameday"):
            return
        try:
            from backend.services.pregame_audio_policy import compute_pregame_audio
        except ImportError:
            app_logger.exception("pregame_audio_policy import failed")
            return

        # Pull stakes + game context. Defensive: missing/stale state falls
        # back to "standard" tier, which announces the kickoff but skips hype.
        playoff_state = await load_setting("gameday_playoff_state") or {}
        try:
            game = app.state.gameday.current_state()
        except Exception:
            game = None
        opponent = (game and game.opponent) or "the opponent"

        # Apartment-context suppressions read off the engine in real time
        # (sleeping mode + DND silence audio even for a fully-committed game).
        decision = compute_pregame_audio(
            opponent=opponent,
            season_week=int(playoff_state.get("season_week") or 1),
            is_preseason=bool(playoff_state.get("is_preseason") or False),
            playoff_probability=playoff_state.get("playoff_probability"),
            is_eliminated=bool(playoff_state.get("is_eliminated") or False),
            division_gap_games=playoff_state.get("division_gap_games"),
            sleeping_mode=(automation.current_mode == "sleeping"),
            dnd_active=automation.is_dnd_active(),
            line_index=int(playoff_state.get("season_week") or 0),
        )
        app_logger.info(
            "pregame audio: tier=%s tts=%s sonos_hype=%s opponent=%s",
            decision.tier, bool(decision.tts_line),
            decision.sonos_hype_play, opponent,
        )
        asyncio.create_task(music_mapper.dispatch_pregame_audio(decision))

    automation.register_on_mode_change(_pregame_audio_dispatch)

    # Apply persisted watching-posture tuning (settings-page sliders for the
    # projector-safe caps + reclined L1 night ambient).
    posture_cfg = {**WATCHING_POSTURE_DEFAULTS, **(saved_watching_posture or {})}
    screen_sync.set_cap_override(
        "watching", "bed", "reclined", posture_cfg["reclined_sync_cap"]
    )
    screen_sync.set_cap_override(
        "watching", "bed", "upright", posture_cfg["upright_sync_cap"]
    )
    automation.set_bed_reclined_l1_night(posture_cfg["reclined_l1_night"])

    # Restore persisted Rust luma-brightness tuning (no-redeploy knob —
    # PUT /api/automation/rust-lighting). Partial or full; merges over defaults.
    if saved_rust_lighting:
        screen_sync.apply_rust_config(saved_rust_lighting)

    # Restore laptop loopback state from persisted setting (default off)
    saved_loopback = await load_setting(SCREEN_SYNC_LAPTOP_KEY)
    if saved_loopback.get("enabled", False):
        await laptop_loopback.start()
        app_logger.info("Laptop screen sync loopback resumed from saved state")

    # Library import service (Apple Music XML → taste profile)
    library_import = LibraryImportService()
    app.state.library_import = library_import

    # Recommendation service (Last.fm + iTunes Search API)
    rec_service = RecommendationService(
        lastfm_api_key=settings.LASTFM_API_KEY,
    )
    app.state.recommendation_service = rec_service

    # Music Curator (#254) - shadow-only semantic discovery over provider-
    # verified, already-playable Sonos favorites.  The intent provider emits a
    # intent brief only; catalog verification and ranking are separate, and
    # this service has no playback or mapping mutation capability.
    from backend.services.music_curator import (
        UnavailableMusicIntentProvider,
        MusicCurator,
        MusicCuratorContextBuilder,
    )
    from backend.services.apple_replay_sync import AppleReplaySync
    from backend.services.music_discovery import MusicDiscoveryService
    from backend.services.music_assisted_playback import MusicAssistedPlaybackService
    from backend.services.music_feedback import MusicFeedbackService
    from backend.services.music_requests import MusicRequestService
    from backend.services.music_semantics import LastFmSemanticAnalyzer
    from backend.services.music_taste import MusicTasteService
    from backend.services.music_trust import MusicApprovalService, MusicTrustPolicy
    from backend.services.playlist_catalog import (
        APPLE_MUSIC_SHARELINK_CAPABILITY_KEY,
        AppleMusicShareCatalog,
        CompositeMusicCatalog,
        SonosFavoritesCatalog,
    )
    sonos_favorites_catalog = SonosFavoritesCatalog(sonos)
    apple_sharelink_capability = (
        await load_setting(APPLE_MUSIC_SHARELINK_CAPABILITY_KEY) or {}
    )
    verified_household_id = (
        str(apple_sharelink_capability.get("household_id") or "").strip() or None
        if apple_sharelink_capability.get("verified") is True
        else None
    )
    music_apple_catalog = AppleMusicShareCatalog(
        sonos,
        lookup_source=rec_service,
        verified_household_id=verified_household_id,
    )
    app.state.music_apple_catalog = music_apple_catalog
    app_logger.info(
        "Apple Music ShareLink catalog initialized "
        "(no second provider credential required, playback_verified=%s)",
        music_apple_catalog.playback_verified,
    )
    music_catalog = CompositeMusicCatalog(
        sonos_favorites_catalog, music_apple_catalog,
    )
    app.state.music_catalog = music_catalog
    music_feedback = MusicFeedbackService()
    app.state.music_feedback = music_feedback
    music_approval = MusicApprovalService()
    app.state.music_approval = music_approval
    music_trust_policy = MusicTrustPolicy()
    app.state.music_trust_policy = music_trust_policy
    apple_replay = AppleReplaySync.from_config(
        settings.APPLE_REPLAY_SYNC_ENABLED, read_apple_replay_url,
    )
    music_taste = MusicTasteService(
        apple_replay_reader=apple_replay.fresh_tracks if apple_replay is not None else None,
    )
    app.state.music_taste = music_taste
    music_discovery = MusicDiscoveryService(
        source=rec_service,
        taste_provider=music_taste,
        semantic_analyzer=LastFmSemanticAnalyzer(rec_service),
        playable_catalog=music_catalog,
    )
    app.state.music_discovery = music_discovery
    music_context_builder = MusicCuratorContextBuilder(
        app.state, setting_loader=load_setting,
    )
    from backend.services.music_live_context import MusicLiveContextService
    music_live_context = MusicLiveContextService(
        app_state=app.state,
        context_builder=music_context_builder,
        discovery=music_discovery,
    )
    app.state.music_live_context = music_live_context
    music_requests = MusicRequestService(
        app_state=app.state,
        catalog=music_catalog,
        taste_provider=music_taste,
        discovery=music_discovery,
        approval_service=music_approval,
        trust_policy=music_trust_policy,
    )
    app.state.music_requests = music_requests
    music_assisted_playback = MusicAssistedPlaybackService(
        app_state=app.state,
        catalog=music_catalog,
        taste_provider=music_taste,
        approval_service=music_approval,
        trust_policy=music_trust_policy,
        setting_loader=load_setting,
    )
    app.state.music_assisted_playback = music_assisted_playback
    from backend.services.music_continuation import ContinuationPlanner
    from backend.services.music_selected_plan import SelectedListeningPlanner
    from backend.services.music_session_service import ListeningSessionService
    app.state.music_listening_session = ListeningSessionService(
        app.state, SelectedListeningPlanner(
            catalog=music_catalog, taste_provider=music_taste, approval_service=music_approval,
        ),
        continuation_planner=ContinuationPlanner(
            source=rec_service, catalog=music_catalog, taste_provider=music_taste,
            approval_service=music_approval,
        ),
    )
    music_curator = MusicCurator(
        context_builder=music_context_builder,
        intent_provider=UnavailableMusicIntentProvider(),
        catalog=music_catalog,
        bandit=music_bandit,
        taste_provider=music_taste,
    )
    app.state.music_curator = music_curator
    app_logger.info(
        "Music curator initialized (shadow-only, intent_provider_configured=%s)",
        music_curator.configured,
    )

    # Plant app integration (external app, cached 10 min). The service
    # refuses to construct against http:// without the explicit
    # PLANT_APP_ALLOW_INSECURE escape hatch — catch and skip rather
    # than crashing the lifespan.
    if settings.PLANT_APP_API_URL and settings.PLANT_APP_EMAIL:
        from backend.services.plant_app_service import PlantAppService
        try:
            plant_service = PlantAppService(
                api_url=settings.PLANT_APP_API_URL,
                email=settings.PLANT_APP_EMAIL,
                password=settings.PLANT_APP_PASSWORD or "",
                allow_insecure=settings.PLANT_APP_ALLOW_INSECURE,
            )
            app.state.plant_service = plant_service
            logger.info("Plant app service initialized")
        except ValueError as e:
            logger.error("Plant app disabled — %s", e)

    # Bar app integration (Home Bar on LAN, cached 10 min)
    if settings.BAR_APP_URL:
        from backend.services.bar_app_service import BarAppService
        bar_service = BarAppService(api_url=settings.BAR_APP_URL)
        app.state.bar_service = bar_service

        # When Home Hub enters "social" mode, auto-activate bar party mode
        async def _bar_mode_callback(new_mode: str, **kwargs) -> None:
            if new_mode == "social":
                await bar_service.notify_party_mode(True)
            elif new_mode != "social":
                # Only deactivate if we previously activated
                pass  # Don't auto-deactivate — let the host control this

        automation.register_on_mode_change(_bar_mode_callback)
        logger.info("Bar app service initialized (%s)", settings.BAR_APP_URL)

    # Pi-hole DNS stats (optional)
    if settings.PIHOLE_API_URL and settings.PIHOLE_API_KEY:
        from backend.services.pihole_service import PiholeService
        pihole_service = PiholeService(
            api_url=settings.PIHOLE_API_URL,
            api_key=settings.PIHOLE_API_KEY,
        )
        app.state.pihole_service = pihole_service
        logger.info("Pi-hole service initialized")

    # Morning routine — load persisted config from DB, fall back to .env defaults
    from backend.api.routes.routines import load_morning_config
    saved_config = await load_morning_config()

    morning = MorningRoutineService(
        tts_service=tts,
        automation_engine=automation,
        weather_service=getattr(app.state, "weather_service", None),
        google_maps_key=settings.GOOGLE_MAPS_API_KEY,
        home_address=settings.HOME_ADDRESS,
        work_address=settings.WORK_ADDRESS,
        morning_volume=saved_config.get("volume", settings.MORNING_VOLUME),
    )
    app.state.morning_routine = morning

    # Scheduler
    scheduler = AsyncScheduler()

    morning_hour = saved_config.get("hour", settings.MORNING_ROUTINE_HOUR)
    morning_minute = saved_config.get("minute", settings.MORNING_ROUTINE_MINUTE)
    morning_enabled = saved_config.get("enabled", True)

    # Sunrise ramp — 30 minutes before morning routine
    ramp_total = morning_hour * 60 + morning_minute - 30
    if ramp_total < 0:
        ramp_total += 1440  # Wrap past midnight
    ramp_hour, ramp_minute = divmod(ramp_total, 60)

    scheduler.add_task(ScheduledTask(
        name="sunrise_ramp",
        hour=ramp_hour,
        minute=ramp_minute,
        weekdays=[0, 1, 2, 3, 4],
        callback=morning.sunrise_ramp,
        enabled=morning_enabled,
    ))

    scheduler.add_task(ScheduledTask(
        name="morning_routine",
        hour=morning_hour,
        minute=morning_minute,
        weekdays=[0, 1, 2, 3, 4],  # Monday-Friday
        callback=morning.execute,
        enabled=morning_enabled,
    ))

    # Nightly ML retrain at 4:00 AM
    scheduler.add_task(ScheduledTask(
        name="ml_nightly_training",
        hour=4,
        minute=0,
        weekdays=[0, 1, 2, 3, 4, 5, 6],
        callback=model_manager.retrain_all,
        enabled=True,
    ))

    # Apartment Logbook — nightly narrative journal at 2:00 AM.
    # Reads yesterday's events from activity_events / light_adjustments /
    # sonos_playback_events / scene_activations and writes a Markdown file
    # to data/journal/YYYY-MM-DD.md. Pure read; no actuation.
    from backend.services.journal_service import JournalService
    journal_dir = PROJECT_ROOT / "data" / "journal"
    journal_service = JournalService(journal_dir=journal_dir)
    app.state.journal_service = journal_service

    scheduler.add_task(ScheduledTask(
        name="journal_nightly",
        hour=2,
        minute=0,
        weekdays=[0, 1, 2, 3, 4, 5, 6],
        callback=journal_service.run_nightly,
        enabled=True,
    ))

    # Nightly fusion weight tuning at 3:30 AM — runs 30 min before the model
    # retrain so yesterday's fusion decisions (which carry per-source signal
    # details in `factors`) feed into the weight update before the newly
    # trained models start producing tomorrow's decisions.
    async def fusion_weight_tuning() -> None:
        metrics = await ml_logger.compute_per_source_metrics(days=14)
        if metrics:
            acc = {src: r["accuracy"] for src, r in metrics.items()}
            confidence_fusion.update_weights_from_accuracy(acc)
            persisted = await ml_logger.persist_accuracy_metrics(
                metrics, window_days=14,
            )
            app_logger.info(
                "fusion_weight_tuning: updated %d weights, persisted %d ml_metrics rows",
                len(acc), persisted,
            )
        else:
            app_logger.info(
                "fusion_weight_tuning: no usable per-source accuracy data yet — weights unchanged, no rows persisted",
            )

    scheduler.add_task(ScheduledTask(
        name="fusion_weight_tuning",
        hour=3,
        minute=30,
        weekdays=[0, 1, 2, 3, 4, 5, 6],
        callback=fusion_weight_tuning,
        enabled=True,
    ))

    # Predictor auto-demote at 3:45 AM — counterpart to the diversity gate
    # on /predictor/promote. If a promoted predictor's recent shadow
    # outputs collapse (single-class / near-single-class over 7d), flip
    # back to shadow automatically so the apartment doesn't get driven by
    # a degenerate model. Anti-flap baked into check_and_demote_if_degenerate
    # (only confirmed-collapse reasons trigger; insufficient_samples /
    # no_predictions are treated as "don't know yet"). Runs after weight
    # tuning (3:30) and before the 4:00 retrain so the upcoming retrain
    # has a chance to fix the underlying issue.
    async def predictor_auto_demote_check() -> None:
        if behavioral_predictor is None:
            return
        result = await behavioral_predictor.check_and_demote_if_degenerate(ml_logger)
        app_logger.info("predictor_auto_demote_check: %s", result)

    scheduler.add_task(ScheduledTask(
        name="predictor_auto_demote_check",
        hour=3,
        minute=45,
        weekdays=[0, 1, 2, 3, 4, 5, 6],
        callback=predictor_auto_demote_check,
        enabled=True,
    ))

    # Event/calibration-table retention sweep. CLAUDE.md documents the policy
    # but nothing was deleting old rows — activity_events, light_adjustments,
    # sonos_playback_events, scene_activations, and ml_decisions all grew
    # unbounded. Weekly aggregation into summaries (per spec) is deferred;
    # this task just keeps the rolling window honest. Runs at 03:00 — after
    # the journal (02:00) has read yesterday's events and before the fusion
    # weight tuning (03:30) reads its 14-day window.
    async def retention_sweep() -> None:
        from sqlalchemy import text as _sql_text
        from backend.database import async_session
        # Per-table retention (days). ml_decisions logs ~75k rows/day (one row
        # per fusion lane, every poll) and would plateau ~4.6 GB at 90 days, so
        # it gets a tighter 21-day window — still safely above the 14-day span
        # the 03:30 fusion weight-tune reads. Apple Health shadow data is 30d;
    # the remaining targets stay at 90 days.
        targets = (
            ("activity_events", "timestamp", 90),
            ("light_adjustments", "timestamp", 90),
            ("sonos_playback_events", "timestamp", 90),
            ("scene_activations", "timestamp", 90),
            ("ml_decisions", "timestamp", 21),
            ("living_room_decision_records", "evaluated_at", 90),
            # Health data is calibration-only and intentionally short-lived.
            ("apple_health_sleep_evidence", "first_received_at", 30),
        )
        deleted_total = 0
        async with async_session() as session:
            for table, ts_col, days in targets:
                try:
                    # table/ts_col/days are hard-coded literals above, not input.
                    result = await session.execute(
                        _sql_text(
                            f"DELETE FROM {table} WHERE {ts_col} < "
                            f"datetime('now', '-{int(days)} days')"
                        )
                    )
                    deleted_total += result.rowcount or 0
                except Exception as exc:
                    app_logger.warning(
                        "retention_sweep: failed to prune %s: %s", table, exc,
                    )
            await session.commit()
        app_logger.info(
            "retention_sweep: pruned %d rows "
            "(ml_decisions 21d, Apple Health shadow 30d, other targets 90d)",
            deleted_total,
        )

    scheduler.add_task(ScheduledTask(
        name="retention_sweep",
        hour=3,
        minute=0,
        weekdays=[0, 1, 2, 3, 4, 5, 6],
        callback=retention_sweep,
        enabled=True,
    ))

    # Playoff-state refresh (GAMEDAY_SPEC §10.5) — Tuesday 06:00 ET. Pulls
    # ESPN team schedule, derives record + season_week, persists to
    # app_settings["gameday_playoff_state"] so the pregameday audio handler
    # has real stakes inputs. Phase 4 ships with playoff_probability=None
    # (graceful fallback to standard tier); future iteration backfills it
    # from ESPN's predictor endpoint.
    from backend.services.playoff_state_refresh import (
        refresh_playoff_state,
        REFRESH_HOUR_ET,
        REFRESH_MINUTE_ET,
        REFRESH_WEEKDAY,
    )

    async def playoff_state_refresh() -> None:
        # routines.save_setting handles the DB write — passed as a callable
        # so playoff_state_refresh stays DB-layer-agnostic for testing.
        from backend.api.routes.routines import load_setting, save_setting
        await refresh_playoff_state(
            save_setting,
            load_setting_fn=load_setting,
        )

    scheduler.add_task(ScheduledTask(
        name="playoff_state_refresh",
        hour=REFRESH_HOUR_ET,
        minute=REFRESH_MINUTE_ET,
        weekdays=[REFRESH_WEEKDAY],
        callback=playoff_state_refresh,
        enabled=True,
    ))

    # Calibration nudge tasks (GH#58) — registered here so scheduler.load_state
    # below restores their last_run across deploys. The backing service is
    # constructed later (after NotifierService); callbacks look it up
    # lazily via app.state.calibration_nudge at fire time, which is
    # guaranteed to be populated by the time the scheduler ticks.
    from backend.services.personality.calibration_nudge import (
        BUCKETS as NUDGE_BUCKETS,
    )

    def _make_nudge_callback(bucket_name: str):
        async def _cb() -> None:
            svc = getattr(app.state, "calibration_nudge", None)
            if svc is not None:
                await svc.maybe_fire(bucket_name)
        return _cb

    for _bname, _bhour, _bminute, _ws, _we in NUDGE_BUCKETS:
        scheduler.add_task(ScheduledTask(
            name=f"calibration_nudge_{_bname}",
            hour=_bhour,
            minute=_bminute,
            weekdays=[0, 1, 2, 3, 4, 5, 6],
            callback=_make_nudge_callback(_bname),
            enabled=True,
        ))

    app.state.scheduler = scheduler

    # Persist scheduler task status across restarts so /health.scheduler_tasks
    # survives deploys (without this, last_run resets to None on every boot
    # and overnight runs look like "never fired" from the dashboard).
    from backend.api.routes.routines import load_setting, save_setting
    scheduler.set_persistence(save_setting)
    await scheduler.load_state(load_setting)

    # Game Day service (Phase B slice A) — ESPN polling + Colts game state
    # + auto-flip to gameday mode at T-30 / auto-clear at T+30. Subscribers
    # for play events / state transitions register here in later slices
    # (Slice B: CelebrationOrchestrator). Public read-only via /api/gameday/*.
    from backend.services.gameday_service import GameDayService
    from backend.services.gameday_viewer_sync import (
        DEFAULT_HULU_PROGRAM_TIME_OFFSET_SECONDS,
        GAMEDAY_VIEWER_SYNC_SETTING_KEY,
        GameDayViewerSync,
    )
    gameday = GameDayService(
        automation_engine=automation,
        ws_manager=ws_manager,
    )
    viewer_sync_config = await load_setting(GAMEDAY_VIEWER_SYNC_SETTING_KEY) or {}
    raw_program_offset = viewer_sync_config.get(
        "hulu_program_time_offset_seconds",
        DEFAULT_HULU_PROGRAM_TIME_OFFSET_SECONDS,
    )
    try:
        program_time_offset = float(raw_program_offset)
    except (TypeError, ValueError):
        program_time_offset = DEFAULT_HULU_PROGRAM_TIME_OFFSET_SECONDS
        app_logger.warning(
            "Invalid persisted Game Day viewer program-time offset %r; "
            "using default %.1fs",
            raw_program_offset,
            program_time_offset,
        )
    gameday_viewer_sync = GameDayViewerSync(
        ws_manager=ws_manager,
        program_time_offset_seconds=program_time_offset,
    )
    await gameday_viewer_sync.start()
    gameday.set_viewer_sync(gameday_viewer_sync)
    await gameday.connect()
    app.state.gameday = gameday
    app.state.gameday_viewer_sync = gameday_viewer_sync
    app_logger.info("GameDayService + GameDayViewerSync initialized")

    # CelebrationOrchestrator (Phase B Slice B) — subscribes to GameDayService
    # play + state-transition events and runs light + TTS celebration sequences.
    # Cooldown enforced internally (8s between any two sequences). Light
    # sequence values are placeholders; iterate with lighting-curator subagent
    # before preseason 2026-08-13 (regular season opens Sunday 2026-09-13).
    from backend.services.celebration_orchestrator import CelebrationOrchestrator
    celebration = CelebrationOrchestrator(
        hue_service=hue,
        tts_service=tts,
        ws_manager=ws_manager,
        gameday_service=gameday,
        automation_engine=automation,
        # camera_service late-bound below — opt-in service is constructed
        # later in this lifespan; we call set_camera_service() once it's
        # available.
        camera_service=None,
        # event_logger mirrors every set_light from a celebration sequence
        # into the `light_adjustments` table (trigger="celebration:<key>"),
        # so gameday choreography shows up in get_state_history / the
        # nightly journal / DB analytics. Without this, those writes only
        # land in journalctl.
        event_logger=event_logger,
        transition_boundary=automation.lighting_transition_boundary,
        viewer_sync=gameday_viewer_sync,
    )
    gameday.register_on_play_event(celebration.on_play_event)
    gameday.register_on_state_transition(celebration.on_state_transition)
    app.state.celebration_orchestrator = celebration
    app_logger.info("CelebrationOrchestrator subscribed to GameDayService")

    # NotifierService — pushes "what just changed and why" to the user's
    # desktop (custom toast widget over WS) and phone (ntfy.sh push).
    # Watches mode flips + effective brightness shifts on the engine and
    # surfaces top-3 fusion factors as the "why." Suppression: DND,
    # 10s coalesce, 30s boot delay, and user-initiated mode flips
    # (api:* / manual / alexa:* / guest:*) — Anthony pressed it, no toast.
    from backend.services.notifier_service import NotifierService
    notifier = NotifierService(
        ws_manager=ws_manager,
        automation_engine=automation,
        ntfy_topic=settings.NTFY_TOPIC,
        ntfy_server=settings.NTFY_SERVER,
    )
    await notifier.start()
    app.state.notifier = notifier
    automation.register_on_mode_change(notifier.on_mode_change)

    # AgentHealthMonitor — Latitude-side watchdog over the desktop agent
    # supervisor's heartbeats (POSTed to /api/automation/agent-health). Task #2
    # made the supervisor self-heal hung threads; this catches the case it
    # can't — the supervisor going silent entirely (crash / desktop asleep /
    # network drop), which on 2026-06-03 degraded presence for hours unnoticed.
    # Fires a DND-respecting alert via the notifier; suppressed while the
    # desktop is expected offline (sleeping / apartment-empty).
    from backend.services.agent_health_monitor import AgentHealthMonitor
    agent_health_monitor = AgentHealthMonitor(
        automation_engine=automation,
        notifier=notifier,
    )
    app.state.agent_health_monitor = agent_health_monitor

    # AwayManager — explicit away/home occupancy state (D2/D6, GH#107),
    # fed by the iOS Shortcut geofence webhook at /api/presence/geofence.
    # LEAVE: lights off + run_loop suppression (reuses external-off) +
    # one notification. ARRIVE: signal_presence + forced mode reapply +
    # optional welcome TTS. Constructed after notifier (it notifies) and
    # after automation/hue/sonos/tts exist; state restored so a restart
    # while away doesn't resume autonomous control of an empty apartment.
    from backend.api.routes.routines import (
        load_setting as _away_load_setting,
        save_setting as _away_save_setting,
    )
    from backend.services.away_manager import AwayManager
    away_manager = AwayManager(
        engine=automation,
        hue_getter=lambda: hue,
        sonos_getter=lambda: sonos,
        tts_getter=lambda: tts,
        notifier_getter=lambda: app.state.notifier,
        save_setting=_away_save_setting,
        load_setting=_away_load_setting,
        vibe_router_getter=lambda: getattr(app.state, "vibe_router", None),
        presence_getter=lambda: presence,
        audio_ownership=audio_ownership,
    )
    music_mapper.set_away_manager(away_manager)
    await away_manager.load_state()
    returning_home_marker = (
        Path.home() / ".local" / "state" / "home-hub" / "returning-home"
    )
    if returning_home_marker.exists():
        # The host layer is intentionally transitional. Even if persisted
        # occupancy was stale Home, core startup must not actuate until the
        # strict Return Home reconciliation proves durable/runtime agreement.
        automation.arm_host_return_suppression("host:returning-home")
        app_logger.info(
            "RETURNING_HOME marker present at boot — automation suppression held"
        )
    app.state.away_manager = away_manager

    # VibeRouter — GH#107 NL layer. iOS Shortcut/Alexa text commands are
    # parsed into a validated lighting plan, staged while away, and consumed
    # by AwayManager on arrival. Deterministic rules run before Anthropic.
    from backend.services.personality.vibe_router import VibeRouter
    vibe_router = VibeRouter(
        app_state=app.state,
        save_setting=_away_save_setting,
        load_setting=_away_load_setting,
        anthropic_api_key=settings.ANTHROPIC_API_KEY,
        anthropic_model=settings.ANTHROPIC_MODEL,
    )
    app.state.vibe_router = vibe_router
    # Bounded auto-remediation — the only backend path that turns a
    # source-trust diagnosis into a state change. Constructed after notifier
    # (it notifies on every decision) and after automation/source_trust exist.
    # Inert unless REMEDIATION_ENABLED; propose-only until REMEDIATION_AUTONOMOUS.
    from backend.services.remediation_service import RemediationService
    remediation = RemediationService(
        app,
        enabled=settings.REMEDIATION_ENABLED,
        autonomous=settings.REMEDIATION_AUTONOMOUS,
        max_auto_per_day=settings.REMEDIATION_MAX_AUTO_PER_DAY,
        action_cooldown_seconds=settings.REMEDIATION_ACTION_COOLDOWN_SECONDS,
    )
    app.state.remediation = remediation
    app_logger.info(
        "Remediation subsystem: enabled=%s autonomous=%s",
        settings.REMEDIATION_ENABLED, settings.REMEDIATION_AUTONOMOUS,
    )

    # Late-bind brightness-suggestion collaborators on rule_engine. Built
    # in this order because rule_engine is constructed early but the notifier
    # comes online here. Public base URL defaults to the Latitude LAN address.
    # Suggestion actions deliberately carry no reusable API credential; LAN
    # taps may use the existing LAN policy, while cellular taps fail closed.
    rule_engine.set_brightness_suggestion_deps(
        lighting_learner=lighting_learner,
        notifier_service=notifier,
        public_base_url=(
            f"http://{settings.LOCAL_IP}:8000"
            if getattr(settings, "LOCAL_IP", None)
            else "http://192.168.86.210:8000"
        ),
        automation=automation,
        presence=presence,
    )

    # CalibrationNudgeService — accumulates paired mood_calibration rows
    # toward the Phase A→B Spearman gate (GH#58). Five per-bucket
    # ScheduledTasks were registered upstream (before scheduler.load_state)
    # with lazy callbacks; this is where the service backing them comes
    # online. The lazy-lookup pattern lets the task last_run state persist
    # across deploys while keeping the service-construction order natural.
    from backend.services.personality.calibration_nudge import (
        CalibrationNudgeService,
    )
    from backend.api.routes.routines import load_setting as _nudge_load_setting
    from backend.api.routes.routines import save_setting as _nudge_save_setting
    from backend.database import async_session as _nudge_async_session

    calibration_nudge = CalibrationNudgeService(
        notifier_service=notifier,
        automation_engine=automation,
        async_session_factory=_nudge_async_session,
        save_setting=_nudge_save_setting,
        load_setting=_nudge_load_setting,
        deeplink_base=(
            f"http://{settings.LOCAL_IP}:8000"
            if getattr(settings, "LOCAL_IP", None)
            else "http://192.168.86.210:8000"
        ),
    )
    app.state.calibration_nudge = calibration_nudge

    # Background tasks
    tasks: list[asyncio.Task] = []
    from backend.services.lastfm_shadow import LastFmShadowService
    lastfm_shadow = LastFmShadowService(
        enabled=settings.LASTFM_SHADOW_ENABLED,
        username=settings.LASTFM_SHADOW_USERNAME,
        api_key=settings.LASTFM_API_KEY,
        poll_minutes=settings.LASTFM_SHADOW_POLL_MINUTES,
    )
    app.state.lastfm_shadow = lastfm_shadow
    lastfm_shadow_task = lastfm_shadow.start()
    if lastfm_shadow_task is not None:
        tasks.append(lastfm_shadow_task)

    # Wire heartbeat registry into every service that runs a polling
    # loop. Each service publishes liveness via .tick(name) once per
    # iteration; /health reads heartbeats.snapshot() to flag stale tasks.
    event_logger.set_heartbeat_registry(heartbeats)
    event_logger.set_source_trust_registry(source_trust)
    hue.set_heartbeat_registry(heartbeats)
    hue_v2.set_heartbeat_registry(heartbeats)
    sonos.set_heartbeat_registry(heartbeats)
    automation.set_heartbeat_registry(heartbeats)
    scheduler.set_heartbeat_registry(heartbeats)
    rule_engine.set_heartbeat_registry(heartbeats)
    agent_health_monitor.set_heartbeat_registry(heartbeats)

    # Register expected polling cadences. Camera self-registers on enable
    # and deregisters on disable / pause (handled in CameraService) so
    # legitimate downtime isn't flagged stale.
    heartbeats.register("event_logger_retry", 30.0)
    if hue.connected:
        heartbeats.register("hue", 0.5)
    if hue_v2.connected and hue_v2._v2_to_v1:
        # SSE delivers events on physical light changes (sub-second cadence
        # during a slider drag, otherwise minutes-quiet). Stale window
        # budgets the full silence→reconnect cycle: 90s silence timeout
        # (_STREAM_SILENT_RECONNECT_SECONDS) + 1s backoff sleep + up to
        # ~10s for TCP+TLS handshake against the bridge's self-signed
        # cert under load. /health only goes degraded if the reconnect
        # cycle itself can't establish a working stream in time.
        heartbeats.register("hue_v2_stream", 100.0)
    if sonos.connected:
        heartbeats.register("sonos", 2.0)
    heartbeats.register("automation", 60.0)
    heartbeats.register("scheduler", 30.0)
    heartbeats.register("rule_engine", 6 * 3600.0)
    heartbeats.register("transit_lighting", 2.0)
    heartbeats.register("desk_exit_kitchen", 2.0)
    heartbeats.register("agent_health_monitor", 60.0)  # CHECK_INTERVAL_S

    # Event logger retry task was started above — register for teardown here.
    tasks.append(event_logger_retry_task)

    if hue.connected:
        tasks.append(asyncio.create_task(hue.poll_state_loop(ws_manager)))

    # v2 EventStream — pushes external light changes (Hue app, wall dimmer)
    # at ~150ms latency instead of waiting for the next 0.5s v1 poll. The
    # stream loop is fail-soft: if the bridge SSE drops, v1 polling
    # automatically returns to 0.5s cadence (via set_v2_stream_active).
    if hue_v2.connected and hue_v2._v2_to_v1:
        tasks.append(asyncio.create_task(
            hue_v2.event_stream_loop(ws_manager, hue)
        ))
    else:
        app_logger.info(
            "v2 EventStream not spawned (hue_v2.connected=%s, mapped=%d)",
            hue_v2.connected, len(hue_v2._v2_to_v1),
        )

    if sonos.connected:
        tasks.append(asyncio.create_task(sonos.poll_state_loop(ws_manager)))
        tasks.append(asyncio.create_task(app.state.music_listening_session.run_loop()))
        if music_mapper.game_music_enabled:
            from backend.services.game_music import GameMusic
            from backend.services.game_music_sonos import GameMusicSonos

            player = GameMusicSonos(sonos, audio_ownership)
            mode_volume.game_music_owned = player.playing_owned
            game_music = GameMusic(app.state, player, load_setting, save_setting)
            tasks.append(asyncio.create_task(game_music.run(), name="game_music"))

    tasks.append(asyncio.create_task(scheduler.run_loop()))
    tasks.append(asyncio.create_task(rule_engine.run_generation_loop()))
    # Hourly scan for weather-aware brightness-suggestion candidates.
    # See LightingPreferenceLearner.scan_for_suggestions + RuleEngineService
    # .scan_and_emit_brightness_suggestions for the full pipeline.
    tasks.append(asyncio.create_task(rule_engine.brightness_scan_loop()))
    tasks.append(asyncio.create_task(gameday.poll_state_loop()))
    tasks.append(asyncio.create_task(notifier.poll_loop()))
    tasks.append(asyncio.create_task(agent_health_monitor.poll_loop()))
    # Re-evaluate ambient sound whenever the cached weather class changes
    # (rain ↔ clear, etc.). Same loop seeds the first _evaluate ~5s after
    # startup, which re-arms playback when load_from_db rehydrates
    # last_playing=True across a deploy.
    tasks.append(asyncio.create_task(ambient_sound.weather_watch_loop()))

    # Camera presence detection (opt-in, runs on Latitude webcam)
    camera_enabled_setting = await load_setting("camera_enabled")
    app.state.latitude_camera_configured = bool(
        camera_enabled_setting and camera_enabled_setting.get("enabled", False)
    )
    if camera_enabled_setting and camera_enabled_setting.get("enabled", False):
        try:
            from backend.services.camera_service import CameraService
            camera_service = CameraService(ws_manager, automation, ml_logger)
            camera_service.set_heartbeat_registry(heartbeats)
            camera_service.set_source_trust_registry(source_trust)
            await camera_service.start()
            if camera_service.enabled:
                app.state.camera_service = camera_service
                automation.register_on_mode_change(camera_service.on_mode_change)
                automation.set_camera_service(camera_service)
                event_logger.set_camera_service(camera_service)
                ambient_sound.set_camera_service(camera_service)
                # Feed PresenceFusion the Latitude lane. Desktop lane is
                # POST-driven via /api/camera/observation.
                camera_service.register_observation_callback(presence.on_observation)
                camera_service.register_observation_invalidation_callback(
                    presence.invalidate_source
                )
                camera_service.register_observation_invalidation_callback(
                    automation.notify_presence_source_invalidated
                )
                camera_service.register_occupancy_observation_callback(
                    away_manager.handle_presence_observation
                )
                # Store the poll task on the service so close()/respawn
                # can cancel + await it cleanly. Also append to the
                # lifespan tasks list so shutdown waits on it.
                camera_service._poll_task = asyncio.create_task(camera_service.poll_loop())
                tasks.append(camera_service._poll_task)
                app_logger.info("Camera presence detection started")
            else:
                app_logger.warning("Camera service failed to start (webcam unavailable?)")
        except ImportError:
            app_logger.warning("mediapipe/opencv not installed — camera service disabled")
    else:
        app_logger.info("Camera service disabled (camera_enabled=false)")

    # Camera watchdog — supervises the poll_loop and respawns the service
    # when the lane goes silent (V4L2 wedge after suspend/resume, failed
    # boot start with camera_enabled=true, etc.). Always running; reads
    # camera_enabled live, so a user enabling the camera later still gets
    # supervision without a restart. Inert when disabled.
    try:
        from backend.services.camera_service import camera_watchdog_loop
        tasks.append(asyncio.create_task(camera_watchdog_loop(app)))
        app_logger.info("Camera watchdog started")
    except ImportError:
        # camera_service import only fails when mediapipe/opencv are
        # missing — same condition that disables the service above.
        pass

    # Late-bind camera into the celebration orchestrator. Used by the
    # volume policy to dial TTS down when no one is home (camera absent
    # ≥5 minutes). When camera is disabled / unavailable, the policy
    # treats the apartment as occupied (no penalty).
    celebration.set_camera_service(getattr(app.state, "camera_service", None))

    # Transit lighting — brighten kitchen/living-room when Anthony steps out
    # of the bedroom (camera detects absence). 10-min hard timeout protects
    # against runaway if the camera mis-fires.
    from backend.services.transit_lighting_service import TransitLightingService
    transit_lighting = TransitLightingService(
        automation_engine=automation,
        camera_service=getattr(app.state, "camera_service", None),
        presence_fusion=presence,
    )
    transit_lighting.set_heartbeat_registry(heartbeats)
    app.state.transit_lighting = transit_lighting
    tasks.append(asyncio.create_task(transit_lighting.poll_loop()))
    app_logger.info("Transit lighting service started")

    # Rust under-fire release loop (Phase 2) — clears the danger glow ~2s after
    # the last damage ping so the lamps hand back to the normal luma sync.
    tasks.append(asyncio.create_task(rust_event.release_loop()))

    # Desk-exit kitchen — when Anthony leaves the desk in productive evening/
    # night, brighten the kitchen pair (L3 + L4) and hold until he returns.
    # Distinct from transit (kitchen-only, time-of-day scaled, hold-until-
    # return instead of 10-min auto-fade). Transit cedes the kitchen pair
    # during the same window so the two don't fight.
    from backend.services.desk_exit_kitchen_service import DeskExitKitchenService
    desk_exit_kitchen = DeskExitKitchenService(
        automation_engine=automation,
        camera_service=getattr(app.state, "camera_service", None),
        presence_fusion=presence,
    )
    desk_exit_kitchen.set_heartbeat_registry(heartbeats)
    app.state.desk_exit_kitchen = desk_exit_kitchen
    tasks.append(asyncio.create_task(desk_exit_kitchen.poll_loop()))
    app_logger.info("Desk-exit kitchen service started")

    # AI Personality Layer (Phase A — shadow-log only).
    # EmotionService consumes face blendshapes from camera_service when
    # emotion_enabled and persists the derived mood vector to mood_samples.
    # No actuation in Phase A; gated by personality_enabled + emotion_enabled
    # settings (both default false). Mood-ring light + vibe intent + toast
    # suggestions layer on in later phases.
    try:
        from backend.database import async_session as personality_session_factory
        from backend.services.personality.emotion_service import EmotionService
        emotion_service = EmotionService(
            ws_manager=ws_manager,
            automation_engine=automation,
            camera_service=getattr(app.state, "camera_service", None),
            session_factory=personality_session_factory,
        )
        # Compose the two opt-in toggles: personality_enabled is the master
        # kill switch; emotion_enabled is the sub-toggle for the camera-
        # driven half. Both must be true for EmotionService to actually run.
        personality_setting = await load_setting("personality_enabled")
        emotion_setting = await load_setting("emotion_enabled")
        emotion_on = (
            (personality_setting or {}).get("enabled", False)
            and (emotion_setting or {}).get("enabled", False)
        )
        await emotion_service.start(emotion_enabled=emotion_on)
        app.state.emotion_service = emotion_service
        app_logger.info(
            "EmotionService initialized (enabled=%s)", emotion_on,
        )
    except Exception:
        app_logger.exception("EmotionService failed to initialize — personality disabled")

    # Shadow-only living-room CapabilitySnapshot -> DecisionContext gate.
    # Constructed after every read-side dependency exists. The builder gets
    # only narrow snapshot callables; the gate never receives a Hue, Sonos,
    # TTS, notifier, scene, or automation writer interface.
    from backend.database import async_session as living_room_session_factory
    from backend.services.living_room_context import (
        LivingRoomDecisionGate,
        LivingRoomDecisionRecorder,
        LivingRoomSnapshotBuilder,
    )
    from backend.services.living_room_atmosphere import (
        LivingRoomAtmosphereCurator,
    )

    def _heartbeat_row(name: str) -> dict:
        return next(
            (row for row in heartbeats.snapshot() if row["name"] == name),
            {},
        )

    def _camera_status_snapshot() -> dict:
        service = getattr(app.state, "camera_service", None)
        status = service.get_status() if service is not None else {}
        return {**status, "heartbeat": _heartbeat_row("camera")}

    def _living_room_lux_snapshot() -> dict:
        service = getattr(app.state, "camera_service", None)
        if service is None:
            return {}
        observed_at = getattr(service, "_last_lux_update", None)
        age_seconds = (
            max(
                0.0,
                (datetime.now(timezone.utc) - observed_at).total_seconds(),
            )
            if observed_at is not None else None
        )
        return {
            "value": getattr(service, "_ema_lux", None),
            "observed_at": (
                observed_at.isoformat() if observed_at is not None else None
            ),
            "age_seconds": age_seconds,
        }

    def _hue_status_snapshot() -> dict:
        breaker = hue.breaker.snapshot()
        return {
            "configured": bool(settings.HUE_BRIDGE_IP and settings.HUE_USERNAME),
            "connected": hue.connected,
            "breaker_state": breaker["state"],
            "consecutive_failures": breaker["consecutive_failures"],
            "last_success_at": breaker["last_success_at"],
            "heartbeat": _heartbeat_row("hue"),
        }

    def _policy_context() -> dict:
        return {
            "dnd_active": automation.is_dnd_active(),
            "apartment_away": away_manager.away,
            "sleeping_active": automation.current_mode == "sleeping",
            "manual_mode_active": automation.manual_override,
            "manual_mode": automation.override_mode,
            "manual_mode_source": automation.override_source,
        }

    def _ownership_context() -> dict:
        context = automation.get_light_ownership_context()
        context["transit"] = {
            "active": transit_lighting.active,
            "light_ids": sorted(transit_lighting._owned_lights),
        }
        desk_ids: set[str] = set()
        if desk_exit_kitchen.active:
            desk_ids.update({"3", "4"})
        if desk_exit_kitchen._corridor_active:
            desk_ids.update(
                set(automation._transit_light_overrides) & {"1", "3", "4"}
            )
        context["desk_exit"] = {
            "active": desk_exit_kitchen.active
            or desk_exit_kitchen._corridor_active,
            "light_ids": sorted(desk_ids),
        }
        return context

    def _mood_status() -> dict:
        service = getattr(app.state, "emotion_service", None)
        return service.health_status() if service is not None else {
            "enabled": False,
        }

    snapshot_builder = LivingRoomSnapshotBuilder(
        latitude_configured=lambda: bool(
            getattr(app.state, "latitude_camera_configured", False)
        ),
        camera_status=_camera_status_snapshot,
        presence_sources=presence.get_sources,
        living_room_lux=_living_room_lux_snapshot,
        hue_status=_hue_status_snapshot,
        weather_status=weather_service.get_cache_snapshot,
        sonos_status=sonos.get_cached_status_snapshot,
        activity_context=automation.get_activity_context,
        policy_context=_policy_context,
        ownership_context=_ownership_context,
        pipeline_status=automation.get_pipeline_status,
        mood_status=_mood_status,
    )
    living_room_gate = LivingRoomDecisionGate(
        snapshot_builder,
        LivingRoomDecisionRecorder(living_room_session_factory),
    )
    living_room_atmosphere = LivingRoomAtmosphereCurator(
        enabled=settings.LIVING_ROOM_ATMOSPHERE_ENABLED,
        session_factory=living_room_session_factory,
        log_activation=event_logger.log_scene_activation,
    )
    await living_room_atmosphere.load_recent_history()
    automation.set_living_room_decision_gate(living_room_gate)
    automation.set_living_room_atmosphere_curator(living_room_atmosphere)
    app.state.living_room_decision_gate = living_room_gate
    app.state.living_room_atmosphere_curator = living_room_atmosphere
    await living_room_gate.start()
    tasks.append(asyncio.create_task(automation.run_loop()))
    app_logger.info(
        "Living-room decision gate initialized (shadow-only); atmosphere=%s",
        "enabled" if settings.LIVING_ROOM_ATMOSPHERE_ENABLED else "observe-only",
    )

    app_logger.info("Home Hub is ready")

    app.state.bootstrap_ready = True
    replay_task = (
        asyncio.create_task(apple_replay.run(), name="apple_replay_sync")
        if apple_replay is not None else None
    )
    history_task = None
    try:
        history_task = _start_desk_history(app.state)
        yield
    finally:
        # Clear before shutdown I/O, including exceptional lifespan unwinding.
        app.state.bootstrap_ready = False
        # Revoke delayed/transient Hue work before the first shutdown await.
        lighting_transition_boundary.authority.close()
        await _stop_desk_history(app.state, history_task)
        if replay_task is not None:
            replay_task.cancel()
            await asyncio.gather(replay_task, return_exceptions=True)

    # Shutdown
    app_logger.info("Shutting down Home Hub...")
    from backend.api.routes.scenes import close_scene_trials
    await _safe_shutdown("scene_trials", close_scene_trials)
    await _safe_shutdown("rust_event", rust_event.close)

    # 1. Stop producers that feed the background loops. If any one raises, the
    #    others still run because _safe_shutdown swallows per-step errors.
    await _safe_shutdown("laptop_loopback", laptop_loopback.stop)
    await _safe_shutdown("music_mapper", music_mapper.close)
    ambient_sound = getattr(app.state, "ambient_sound", None)
    if ambient_sound is not None:
        await _safe_shutdown("ambient_sound", ambient_sound.shutdown)
    await _safe_shutdown("tts", tts.close)

    # 2. Cancel background tasks, then bounded-wait for them to finish. A hung
    #    task can't block shutdown forever.
    for task in tasks:
        task.cancel()
    # Cancel AutomationEngine-owned delayed fixture-comfort work in the same
    # lifecycle phase so it cannot outlive managed background writers.
    await _safe_shutdown("away_manager", away_manager.close)
    await _safe_shutdown("automation", automation.close)
    try:
        await asyncio.wait_for(
            asyncio.gather(*tasks, return_exceptions=True),
            timeout=5.0,
        )
    except asyncio.TimeoutError:
        still_running = [
            getattr(t.get_coro(), "__qualname__", "?")
            for t in tasks
            if not t.done()
        ]
        app_logger.error(
            "shutdown: %d tasks still running after 5s timeout: %s",
            len(still_running), still_running,
        )

    # 3. Close long-lived/service-owned work last — poll loops that used them
    #    are already cancelled, so there's no race. Cancel queued viewer-sync
    #    waits before Game Day shuts down so deploys cannot replay them later.
    await _safe_shutdown("celebration_orchestrator", celebration.close)
    await _safe_shutdown("gameday_viewer_sync", gameday_viewer_sync.close)
    await _safe_shutdown("weather_service", weather_service.close)
    await _safe_shutdown("hue_v2", hue_v2.close)
    await _safe_shutdown("hue", hue.close)
    await _safe_shutdown("rec_service", rec_service.close)
    await _safe_shutdown("gameday", gameday.close)
    notifier_inst = getattr(app.state, "notifier", None)
    if notifier_inst is not None:
        await _safe_shutdown("notifier", notifier_inst.close)
    camera = getattr(app.state, "camera_service", None)
    if camera is not None:
        await _safe_shutdown("camera", camera.close)
    transit = getattr(app.state, "transit_lighting", None)
    if transit is not None:
        await _safe_shutdown("transit_lighting", transit.close)
    desk_exit = getattr(app.state, "desk_exit_kitchen", None)
    if desk_exit is not None:
        await _safe_shutdown("desk_exit_kitchen", desk_exit.close)
    emotion = getattr(app.state, "emotion_service", None)
    if emotion is not None:
        await _safe_shutdown("emotion_service", emotion.close)
