"""
Tests for the /api/automation/screen-color route handler dispatch logic.

Mirror semantics: a single ``{r, g, b}`` payload writes to every lamp in
``sync.target_lights``. Per-light EMA + caps still differentiate output;
this test file covers the dispatch surface only.
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest

import backend.services.screen_sync as screen_sync_module
from backend.api.routes.automation import (
    get_screen_sync_status,
    receive_screen_color,
    report_activity,
)
from backend.api.schemas.automation import ActivityReport, ScreenColorReport
from backend.services.automation_engine import AutomationEngine
from backend.services.light_state_calculator import resolve_activity_state
from backend.services.presence_fusion import PresenceFusion, PresenceReading
from backend.services.screen_sync import LaptopLoopbackCapture, ScreenSyncService


class _FakeHue:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def set_light(self, light_id: str, state: dict) -> bool:
        self.calls.append((light_id, state))
        return True

    def lights_touched(self) -> list[str]:
        return [lid for lid, _ in self.calls]

    def last_for(self, light_id: str) -> dict:
        for lid, state in reversed(self.calls):
            if lid == light_id:
                return state
        raise KeyError(f"no call for {light_id}")


def _fake_engine(
    current_mode: str,
    manual_light_overrides=None,
    period: str = "day",
    weather_condition=None,
):
    """Minimal fake automation engine — just the attributes the route reads."""
    return SimpleNamespace(
        current_mode=current_mode,
        manual_light_overrides=manual_light_overrides or set(),
        _get_time_period=lambda: period,
        _get_current_weather_condition=lambda: weather_condition,
    )


def _owned_watching_engine(device: str):
    engine = _fake_engine("watching")
    engine.get_activity_context = lambda: {
        "current_activity": "watching",
        "current_activity_source_key": f"process:{device}",
        "current_activity_fresh": True,
        "process_evidence_by_device": {
            device: {
                "committed_mode": "watching",
                "age_seconds": 0.0,
            },
        },
    }
    return engine


def _make_request(engine, sync, camera=None):
    """Build the minimal request shape the handler reads."""
    if engine.current_mode == "gaming":
        period = engine._get_time_period()
        sync.publish_accepted_gaming_state(
            resolve_activity_state("gaming", period),
        )
    state = SimpleNamespace(
        automation=engine,
        screen_sync=sync,
        camera_service=camera,
    )
    app = SimpleNamespace(state=state)
    return SimpleNamespace(app=app)


@pytest.mark.asyncio
async def test_generic_gaming_report_applies_canonical_target_states():
    """One report writes both targets without adopting sampled RGB."""
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    engine = _fake_engine("gaming")
    req = _make_request(engine, sync)

    report = ScreenColorReport(r=220, g=40, b=40)
    result = await receive_screen_color(report, req)  # type: ignore[arg-type]

    assert result["applied"] is True
    assert set(result["lights"]) == {"2", "5"}
    assert set(hue.lights_touched()) == {"2", "5"}
    expected = resolve_activity_state("gaming", "day")
    l2 = hue.last_for("2")
    l5 = hue.last_for("5")
    assert l2["ct"] == expected["2"]["ct"] == 286
    assert l5["ct"] == expected["5"]["ct"] == 286
    assert "hue" not in l2 and "sat" not in l2
    assert "hue" not in l5 and "sat" not in l5


@pytest.mark.asyncio
async def test_unpublished_gaming_plan_reports_no_application():
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    req = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                automation=_fake_engine("gaming"),
                screen_sync=sync,
            ),
        ),
    )

    result = await receive_screen_color(
        ScreenColorReport(r=220, g=40, b=40), req,
    )  # type: ignore[arg-type]

    assert result["applied"] is False
    assert result["lights"] == []
    assert hue.calls == []
    assert sync.fresh_owned_light_ids() == set()


@pytest.mark.asyncio
async def test_desktop_gaming_rejects_laptop_frames_before_any_light_write():
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    req = _make_request(_fake_engine("gaming"), sync)

    rejected = await receive_screen_color(
        ScreenColorReport(r=220, g=40, b=40, source="laptop"), req,
    )  # type: ignore[arg-type]
    accepted = await receive_screen_color(
        ScreenColorReport(r=220, g=40, b=40, source="desktop"), req,
    )  # type: ignore[arg-type]

    assert rejected == {
        "status": "ok",
        "applied": False,
        "reason": "laptop_source_requires_latitude_watching",
        "reported_source": "laptop",
        "authoritative_source": "desktop",
        "authority_reason": "desktop_gaming",
    }
    assert accepted["applied"] is True
    assert set(hue.lights_touched()) == {"2", "5"}


@pytest.mark.asyncio
async def test_rust_cannot_consume_laptop_luma_from_rejected_latitude_session():
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    engine = _fake_engine("gaming")
    engine.current_game = "rust"
    req = _make_request(engine, sync)

    result = await receive_screen_color(
        ScreenColorReport(r=0, g=0, b=0, luma=0, source="laptop"), req,
    )  # type: ignore[arg-type]

    assert result["applied"] is False
    assert result["reason"] == "laptop_source_requires_latitude_watching"
    assert hue.calls == []


@pytest.mark.asyncio
async def test_manual_override_on_one_light_skips_only_that_one():
    """L2 stamped → skip L2 but L5 still mirrors the screen color."""
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    engine = _fake_engine("gaming", manual_light_overrides={"2"})
    req = _make_request(engine, sync)

    report = ScreenColorReport(r=220, g=40, b=40)
    result = await receive_screen_color(report, req)  # type: ignore[arg-type]

    assert result["applied"] is True
    assert result["lights"] == ["5"]
    assert result.get("skipped") == ["2"]
    assert hue.lights_touched() == ["5"]


@pytest.mark.asyncio
async def test_desktop_watching_holds_last_media_color_on_non_media_foreground():
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    engine = _owned_watching_engine("desktop")
    engine._get_time_period = lambda now=None: "evening"
    req = _make_request(engine, sync)

    applied = await receive_screen_color(
        ScreenColorReport(
            r=1, g=1, b=100, source="desktop", foreground_media=True,
        ),
        req,
    )  # type: ignore[arg-type]
    calls_after_media = list(hue.calls)
    last_color_after_media = sync.last_color_at

    held = await receive_screen_color(
        ScreenColorReport(
            r=43, g=24, b=49, source="desktop", foreground_media=False,
        ),
        req,
    )  # type: ignore[arg-type]

    assert applied["applied"] is True
    assert held == {
        "status": "ok",
        "applied": False,
        "reason": "watching_foreground_not_media",
        "reported_source": "desktop",
    }
    assert hue.calls == calls_after_media
    assert sync.last_color_at == last_color_after_media
    assert sync.held_owned_light_ids() == {"2", "5"}

    resumed = await receive_screen_color(
        ScreenColorReport(
            r=1, g=1, b=100, source="desktop", foreground_media=True,
        ),
        req,
    )  # type: ignore[arg-type]
    assert resumed["applied"] is True
    assert sync.held_owned_light_ids() == set()


@pytest.mark.asyncio
@pytest.mark.parametrize("manual_activity", [False, True])
@pytest.mark.parametrize("zone,age,manual,expected", [
    ("desk", 0, set(), {"2", "5"}),
    ("desk", 0, {"2"}, {"5"}),
    ("desk", 12, set(), set()),
    ("couch", 0, set(), set()),
    ("bed", 0, set(), set()),
    (None, 0, set(), set()),
])
async def test_white_page_replaces_video_only_at_fresh_physical_desk(
    zone, age, manual, expected, manual_activity,
):
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    engine = _owned_watching_engine("desktop")
    engine._get_time_period = lambda now=None: "night"
    req = _make_request(engine, sync)
    await receive_screen_color(
        ScreenColorReport(r=1, g=1, b=100, foreground_media=True), req,
    )
    # Establish a real non-media hold first so the replacement must release it.
    await receive_screen_color(
        ScreenColorReport(r=43, g=24, b=49, foreground_media=False), req,
    )
    engine.manual_light_overrides = manual
    presence = PresenceFusion()
    presence.on_observation(PresenceReading(
        source="desktop", captured_at=datetime.now(timezone.utc) - timedelta(seconds=age),
        face_present=True, face_confidence=0.95, detection_source="face", zone=zone,
    ))
    req.app.state.presence = presence
    if manual_activity:
        engine._manual_override = True
        engine.get_activity_context = lambda: {
            "current_activity": "working",
            "current_activity_source_key": "process:desktop",
            "current_activity_fresh": True,
            "process_evidence_by_device": {},
        }
    hue.calls.clear()
    result = await receive_screen_color(
        ScreenColorReport(r=245, g=245, b=245, foreground_media=False), req,
    )
    assert set(hue.lights_touched()) == expected
    assert result["applied"] is bool(expected)
    assert engine.current_mode == "watching"
    if expected:
        assert sync.held_owned_light_ids() == set()
        for light in expected:
            assert hue.last_for(light)["sat"] < 30


@pytest.mark.asyncio
async def test_white_page_abstains_if_desk_is_lost_before_final_write():
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2"])
    engine = _owned_watching_engine("desktop")
    engine._get_time_period = lambda now=None: "night"
    req = _make_request(engine, sync)
    presence = PresenceFusion()
    presence.on_observation(PresenceReading(
        source="desktop", captured_at=datetime.now(timezone.utc),
        face_present=True, detection_source="face", zone="desk",
    ))
    req.app.state.presence = presence
    entered, release, frame_ready = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def block():
        async with sync._transition_boundary.serialized():
            entered.set()
            await release.wait()

    original = sync.apply_color

    async def queued_frame(*args, **kwargs):
        frame_ready.set()
        return await original(*args, **kwargs)

    sync.apply_color = queued_frame
    blocker = asyncio.create_task(block())
    await entered.wait()
    frame = asyncio.create_task(receive_screen_color(
        ScreenColorReport(r=245, g=245, b=245, foreground_media=False), req,
    ))
    try:
        await asyncio.wait_for(frame_ready.wait(), timeout=2)
        presence.on_observation(PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=False, zone=None,
        ))
    finally:
        release.set()
        await blocker
    result = await frame
    assert result["applied"] is False
    assert hue.calls == []


@pytest.mark.asyncio
async def test_legacy_watching_report_without_foreground_media_still_applies():
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    req = _make_request(_owned_watching_engine("desktop"), sync)

    result = await receive_screen_color(
        ScreenColorReport(r=1, g=1, b=100, source="desktop"), req,
    )  # type: ignore[arg-type]

    assert result["applied"] is True
    assert set(hue.lights_touched()) == {"2", "5"}


@pytest.mark.asyncio
async def test_gaming_ignores_non_media_foreground_flag():
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    req = _make_request(_fake_engine("gaming"), sync)

    result = await receive_screen_color(
        ScreenColorReport(
            r=1, g=1, b=100, source="desktop", foreground_media=False,
        ),
        req,
    )  # type: ignore[arg-type]

    assert result["applied"] is True
    assert set(hue.lights_touched()) == {"2", "5"}


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["working", "sleeping"])
async def test_off_mode_drops_silently(mode):
    """Off modes, including sleeping, drop samples without Hue writes."""
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    engine = _fake_engine(mode)
    req = _make_request(engine, sync)

    report = ScreenColorReport(r=220, g=40, b=40)
    result = await receive_screen_color(report, req)  # type: ignore[arg-type]

    assert result["applied"] is False
    assert hue.calls == []


@pytest.mark.asyncio
async def test_process_watching_release_closes_screen_color_gate(
    mock_hue, mock_hue_v2, mock_ws,
):
    """A committed desktop idle release stops later screen-color writes."""
    presence = PresenceFusion()
    presence.on_observation(PresenceReading(
        source="desktop",
        captured_at=datetime.now(timezone.utc),
        face_present=True,
        face_confidence=0.95,
        zone="desk",
    ))
    sync = ScreenSyncService(
        hue_service=mock_hue, target_light_ids=["2", "5"],
    )
    engine = AutomationEngine(
        hue=mock_hue,
        hue_v2=mock_hue_v2,
        ws_manager=mock_ws,
        screen_sync=sync,
        presence_fusion=presence,
    )
    req = _make_request(engine, sync)
    req.app.state.presence = presence
    desktop_factors = [{"key": "device", "value": "desktop"}]

    await engine.report_activity(
        mode="watching", source="process", factors=desktop_factors,
    )
    applied = await receive_screen_color(
        ScreenColorReport(r=40, g=80, b=220, source="desktop"), req,
    )
    assert applied["applied"] is True

    await engine.report_activity(
        mode="idle", source="process", factors=desktop_factors,
    )
    lights_after_release = [
        light.copy() for light in await mock_hue.get_all_lights()
    ]

    dropped = await receive_screen_color(
        ScreenColorReport(r=220, g=40, b=40, source="desktop"), req,
    )

    assert engine.current_mode == "idle"
    assert dropped["applied"] is False
    assert await mock_hue.get_all_lights() == lights_after_release


@pytest.mark.asyncio
async def test_watching_route_bed_without_posture_uses_projector_envelope():
    presence = PresenceFusion()
    presence.on_observation(PresenceReading(
        source="desktop",
        captured_at=datetime.now(timezone.utc),
        face_present=False,
        detection_source="pose",
        zone="bed",
        pose_visible_landmarks=17,
    ))
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    engine = _owned_watching_engine("desktop")
    engine._get_time_period = lambda now=None: "evening"
    req = _make_request(engine, sync)
    req.app.state.presence = presence

    for _ in range(30):
        result = await receive_screen_color(
            ScreenColorReport(
                r=255, g=255, b=255, source="desktop", foreground_media=True,
            ),
            req,
        )

    assert result["applied"] is True
    assert hue.last_for("2")["bri"] <= 40
    assert hue.last_for("5")["bri"] <= 22


@pytest.mark.asyncio
async def test_watching_route_explicit_desk_keeps_brighter_envelope():
    presence = PresenceFusion()
    presence.on_observation(PresenceReading(
        source="desktop",
        captured_at=datetime.now(timezone.utc),
        face_present=True,
        face_confidence=0.95,
        detection_source="face",
        zone="desk",
    ))
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    engine = _owned_watching_engine("desktop")
    engine._get_time_period = lambda now=None: "evening"
    req = _make_request(engine, sync)
    req.app.state.presence = presence

    for _ in range(30):
        await receive_screen_color(
            ScreenColorReport(
                r=255, g=255, b=255, source="desktop", foreground_media=True,
            ),
            req,
        )

    assert hue.last_for("2")["bri"] > 40


@pytest.mark.asyncio
async def test_all_lights_overridden_returns_skip_list():
    """If every target lamp is stamped, applied=False with both in skipped."""
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    engine = _fake_engine("gaming", manual_light_overrides={"2", "5"})
    req = _make_request(engine, sync)

    report = ScreenColorReport(r=220, g=40, b=40)
    result = await receive_screen_color(report, req)  # type: ignore[arg-type]

    assert result["applied"] is False
    assert set(result["skipped"]) == {"2", "5"}
    assert hue.calls == []


def _calibrated_bedroom_lux(ema, baseline=127.0, *, age_s=0.0):
    """A calibrated bedroom LuxChannel for the route to read (D4 Part E)."""
    from backend.services.lux_channel import LuxChannel
    ch = LuxChannel("bedroom", baseline_lux=baseline)
    captured_at = datetime.now(timezone.utc) - timedelta(seconds=age_s)
    ch.update(ema, captured_at=captured_at)
    return ch


@pytest.mark.asyncio
async def test_generic_gaming_brightness_ignores_screen_and_lux():
    """Dark samples and bedroom lux cannot reduce canonical day brightness."""
    # Camera reads bright (mult < 1) in BOTH runs — proves it's not the source.
    bright_camera = SimpleNamespace(
        zone=None, posture=None, ema_lux=180.0, baseline_lux=127.0,
    )
    engine = _fake_engine("gaming", period="day")

    async def run(bedroom_ema):
        hue = _FakeHue()
        sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
        req = _make_request(engine, sync, camera=bright_camera)
        req.app.state.bedroom_lux = _calibrated_bedroom_lux(bedroom_ema)
        # Black frame should still produce the canonical gaming base.
        for _ in range(30):
            await receive_screen_color(ScreenColorReport(r=0, g=0, b=0), req)
        return next(s["bri"] for lid, s in reversed(hue.calls) if lid == "2")

    l2_dark = await run(80.0)
    l2_bright = await run(180.0)

    expected = resolve_activity_state("gaming", "day")["2"]["bri"]
    assert l2_dark == expected
    assert l2_bright == expected


@pytest.mark.asyncio
async def test_uncalibrated_bedroom_lux_is_neutral():
    """No calibration → no scaling (lux_mult 1.0), route still applies cleanly."""
    from backend.services.lux_channel import LuxChannel
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    engine = _fake_engine("gaming", period="day")
    req = _make_request(engine, sync)
    req.app.state.bedroom_lux = LuxChannel("bedroom")  # uncalibrated
    result = await receive_screen_color(ScreenColorReport(r=0, g=0, b=0), req)
    assert result["applied"] is True


@pytest.mark.asyncio
async def test_desktop_watching_day_is_neutral_and_ignores_screen_rgb():
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    engine = _owned_watching_engine("desktop")
    engine._get_time_period = lambda now=None: "day"
    req = _make_request(engine, sync)
    req.app.state.bedroom_lux = _calibrated_bedroom_lux(127.0)

    first = await receive_screen_color(
        ScreenColorReport(r=0, g=40, b=255, foreground_media=True), req
    )
    second = await receive_screen_color(
        ScreenColorReport(r=255, g=20, b=0, foreground_media=True), req
    )

    assert first["profile"] == second["profile"] == "daylight_neutral"
    for light_id in ("2", "5"):
        state = hue.last_for(light_id)
        assert state["ct"] == 333
        assert "hue" not in state and "sat" not in state


@pytest.mark.asyncio
async def test_desktop_watching_day_brightness_tracks_room_lux_not_video():
    async def run(ema_lux: float):
        hue = _FakeHue()
        sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
        engine = _owned_watching_engine("desktop")
        engine._get_time_period = lambda now=None: "day"
        req = _make_request(engine, sync)
        req.app.state.bedroom_lux = _calibrated_bedroom_lux(ema_lux)
        await receive_screen_color(
            ScreenColorReport(r=255, g=0, b=255, foreground_media=True), req
        )
        return hue.last_for("2")["bri"], hue.last_for("5")["bri"]

    dark_l2, dark_l5 = await run(40.0)
    bright_l2, bright_l5 = await run(180.0)
    assert dark_l2 > bright_l2
    assert dark_l5 >= bright_l5
    assert dark_l5 <= 70  # clear fixture may dim, never daylight-lift


@pytest.mark.asyncio
async def test_desktop_watching_evening_keeps_dynamic_screen_rgb():
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    engine = _owned_watching_engine("desktop")
    engine._get_time_period = lambda now=None: "evening"
    req = _make_request(engine, sync)

    result = await receive_screen_color(
        ScreenColorReport(r=20, g=80, b=240, foreground_media=True), req
    )

    assert result.get("profile") != "daylight_neutral"
    for light_id in ("2", "5"):
        state = hue.last_for(light_id)
        assert "hue" in state and "sat" in state
        assert "ct" not in state


@pytest.mark.asyncio
async def test_watching_lux_lift_holds_through_short_desktop_gap():
    """A late desktop lux sample should not make L2 pulse back to neutral."""
    async def run(age_s):
        hue = _FakeHue()
        sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
        engine = _fake_engine("watching", period="day")
        req = _make_request(engine, sync)
        req.app.state.bedroom_lux = _calibrated_bedroom_lux(40.0, age_s=age_s)
        for _ in range(30):
            await receive_screen_color(ScreenColorReport(r=0, g=0, b=0), req)
        return next(s["bri"] for lid, s in reversed(hue.calls) if lid == "2")

    fresh = await run(5.0)
    held = await run(120.0)
    assert held == fresh


@pytest.mark.asyncio
async def test_watching_lux_lift_falls_back_after_stale_reset_window():
    """Past the LuxChannel reset horizon, screen sync uses neutral lux."""
    async def run(age_s):
        hue = _FakeHue()
        sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
        engine = _fake_engine("watching", period="day")
        req = _make_request(engine, sync)
        req.app.state.bedroom_lux = _calibrated_bedroom_lux(40.0, age_s=age_s)
        for _ in range(30):
            await receive_screen_color(ScreenColorReport(r=0, g=0, b=0), req)
        return next(s["bri"] for lid, s in reversed(hue.calls) if lid == "2")

    held = await run(120.0)
    stale = await run(360.0)
    assert held > stale


class _FakePresence:
    """Minimal PresenceFusion stand-in returning a fixed fused zone/posture."""

    def __init__(self, zone=None, posture=None) -> None:
        self._zone = zone
        self._posture = posture

    def latest_zone(self, max_age_s: int = 30):
        return self._zone

    def latest_posture(self, max_age_s: int = 30):
        return self._posture


@pytest.mark.asyncio
async def test_watching_desk_cap_fires_off_fused_zone():
    """The watching-at-desk L2 cap (180) must fire off the FUSED desk zone
    (PresenceFusion), not the Latitude couch camera. Post-2026-05-27 the
    Latitude sees the couch, so the route reads ``app.state.presence`` — a
    fresh desktop face makes ``latest_zone()`` return "desk". A white frame at
    the desk drives L2 well above the dim base watching cap (80); with no fused
    desk zone it stays clamped to it."""
    async def run(presence):
        hue = _FakeHue()
        sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
        engine = _fake_engine("watching", period="night")
        req = _make_request(engine, sync)
        if presence is not None:
            req.app.state.presence = presence
        # White frame → max luma → L2 target rides its cap; converge the EMA.
        for _ in range(40):
            await receive_screen_color(ScreenColorReport(r=255, g=255, b=255), req)
        return next(s["bri"] for lid, s in reversed(hue.calls) if lid == "2")

    desk = await run(_FakePresence(zone="desk", posture="slouched"))
    couch = await run(None)  # no fusion → camera fallback (zone None) → cap 80

    assert desk > 80, (
        f"watching-at-desk should lift L2 above the dim 80 cap via the fused "
        f"zone (got {desk}); if ≤80 the route is ignoring app.state.presence"
    )
    assert couch <= 80, f"no desk zone → L2 holds the dim watching cap (got {couch})"
    assert desk > couch


class _FakeActivityEngine:
    def __init__(
        self,
        current_mode: str = "watching",
        result: dict | None = None,
        context: dict | None = None,
    ) -> None:
        self.reports: list[tuple[str, str, list[dict] | None]] = []
        self.current_mode = current_mode
        self.result = result or {
            "reported_mode": "watching",
            "semantic_disposition": "accepted",
            "reason": "accepted",
            "semantic_mode": "watching",
            "authoritative_mode": "watching",
            "included_in_fusion": True,
        }
        self.context = context or {
            "current_activity": "watching",
            "current_activity_source_key": "process:latitude",
            "current_activity_fresh": True,
        }

    async def report_activity(self, mode: str, source: str, factors=None, detected_at=None) -> dict:
        self.reports.append((mode, source, factors))
        return self.result

    def get_activity_context(self) -> dict:
        return self.context


class _DispositionActivityEngine:
    current_mode = "working"

    async def report_activity(self, mode: str, source: str, factors=None, detected_at=None) -> dict:
        return {
            "reported_mode": mode,
            "observed_source": "process:desktop",
            "semantic_disposition": "rejected",
            "reason": "recent_desk_presence",
            "semantic_mode": "working",
            "authoritative_mode": "working",
            "included_in_fusion": False,
        }


class _FakeLoopback:
    def __init__(self, running: bool = False) -> None:
        self.running = running
        self.starts = 0
        self.stops = 0

    async def start(self) -> None:
        self.running = True
        self.starts += 1

    async def stop(self) -> None:
        self.running = False
        self.stops += 1


@pytest.mark.asyncio
async def test_latitude_streaming_activity_owns_loopback_without_physical_presence():
    engine = _FakeActivityEngine()
    presence = PresenceFusion()
    loopback = _FakeLoopback()
    req = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                automation=engine,
                presence=presence,
                laptop_loopback=loopback,
            )
        )
    )

    active = ActivityReport(
        mode="watching",
        source="process",
        detected_at="2026-09-15T13:00:00-04:00",
        factors=[
            {"key": "device", "value": "latitude"},
            {"key": "playback_active", "value": True},
            {"key": "foreground", "value": "firefox"},
            {"key": "detection_method", "value": "mpris"},
            {"key": "streaming_service", "value": "hulu"},
        ],
    )
    await report_activity(active, req)  # type: ignore[arg-type]
    await asyncio.sleep(0)

    assert presence.get_source_reading("latitude_streaming") is None
    assert presence.latest_zone() is None
    assert presence.is_strongly_present_any() is False
    assert presence.is_present_within_seconds(8) is False
    assert loopback.running is True
    assert loopback.starts == 1
    assert req.app.state.latitude_streaming_context == {
        "active": True,
        "service": "hulu",
        "player": "firefox",
        "detection_method": "mpris",
        "detected_at": "2026-09-15T13:00:00-04:00",
        "authoritative_watching": True,
    }

    idle = ActivityReport(
        mode="idle",
        source="process",
        factors=[
            {"key": "device", "value": "latitude"},
            {"key": "playback_active", "value": False},
        ],
    )
    engine.current_mode = "idle"
    engine.result = {
        "reported_mode": "idle",
        "semantic_disposition": "accepted",
        "reason": "accepted",
        "semantic_mode": "idle",
        "authoritative_mode": "idle",
        "included_in_fusion": True,
    }
    engine.context = {
        "current_activity": "idle",
        "current_activity_source_key": "process:latitude",
        "current_activity_fresh": True,
    }
    await report_activity(idle, req)  # type: ignore[arg-type]

    assert presence.latest_zone() is None
    assert loopback.running is False
    assert loopback.stops == 1
    assert req.app.state.latitude_streaming_context["active"] is False
    assert req.app.state.latitude_streaming_context["service"] is None
    assert req.app.state.latitude_streaming_context["authoritative_watching"] is False


def test_legacy_media_reading_cannot_establish_physical_presence():
    presence = PresenceFusion()
    now = datetime.now(timezone.utc)

    presence.on_observation(PresenceReading(
        source="latitude_streaming",
        captured_at=now,
        face_present=True,
        face_confidence=1.0,
        zone="couch",
    ))

    assert presence.get_source_reading("latitude_streaming") is None
    assert presence.latest_zone() is None
    assert presence.is_strongly_present_any() is False
    assert presence.is_present_within_seconds(8) is False

    presence.on_observation(PresenceReading(
        source="latitude",
        captured_at=now,
        face_present=True,
        detection_source="yolo",
        zone="couch",
    ))

    assert presence.latest_zone() == "couch"
    assert presence.is_strongly_present_any() is True
    assert presence.is_present_within_seconds(8) is True


@pytest.mark.asyncio
async def test_rejected_latitude_watching_does_not_start_loopback_or_presence():
    engine = _FakeActivityEngine(
        current_mode="gaming",
        result={
            "reported_mode": "watching",
            "semantic_disposition": "rejected",
            "reason": "source_priority",
            "semantic_mode": None,
            "authoritative_mode": "gaming",
            "included_in_fusion": False,
        },
        context={
            "current_activity": "gaming",
            "current_activity_source_key": "process:desktop",
            "current_activity_fresh": True,
        },
    )
    presence = PresenceFusion()
    loopback = _FakeLoopback()
    req = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                automation=engine,
                presence=presence,
                laptop_loopback=loopback,
            )
        )
    )

    response = await report_activity(
        ActivityReport(
            mode="watching",
            source="process",
            factors=[
                {"key": "device", "value": "latitude"},
                {"key": "playback_active", "value": True},
            ],
        ),
        req,  # type: ignore[arg-type]
    )
    await asyncio.sleep(0)

    assert response["semantic_disposition"] == "rejected"
    assert loopback.starts == 0
    assert loopback.running is False
    assert presence.get_source_reading("latitude_streaming") is None


class _BlockingStartLoopback(_FakeLoopback):
    def __init__(self) -> None:
        super().__init__()
        self.release_start = asyncio.Event()

    async def start(self) -> None:
        self.starts += 1
        await self.release_start.wait()
        self.running = True


@pytest.mark.asyncio
async def test_latitude_activity_post_does_not_wait_for_loopback_start():
    engine = _FakeActivityEngine()
    loopback = _BlockingStartLoopback()
    state = SimpleNamespace(automation=engine, laptop_loopback=loopback)
    req = SimpleNamespace(app=SimpleNamespace(state=state))
    active = ActivityReport(
        mode="watching",
        source="process",
        factors=[
            {"key": "device", "value": "latitude"},
            {"key": "playback_active", "value": True},
        ],
    )

    response = await asyncio.wait_for(
        report_activity(active, req),  # type: ignore[arg-type]
        timeout=0.1,
    )
    await asyncio.sleep(0)

    assert response["status"] == "ok"
    assert loopback.starts == 1
    assert loopback.running is False

    loopback.release_start.set()
    start_task = state.latitude_streaming_loopback_start_task
    await asyncio.wait_for(start_task, timeout=0.1)
    assert loopback.running is True


@pytest.mark.asyncio
async def test_latitude_watching_retraction_cancels_pending_auto_start():
    engine = _FakeActivityEngine()
    loopback = _BlockingStartLoopback()
    state = SimpleNamespace(automation=engine, laptop_loopback=loopback)
    req = SimpleNamespace(app=SimpleNamespace(state=state))
    active = ActivityReport(
        mode="watching",
        source="process",
        factors=[
            {"key": "device", "value": "latitude"},
            {"key": "playback_active", "value": True},
        ],
    )
    await report_activity(active, req)  # type: ignore[arg-type]
    await asyncio.sleep(0)
    start_task = state.latitude_streaming_loopback_start_task

    engine.current_mode = "idle"
    engine.result = {
        "reported_mode": "idle",
        "semantic_disposition": "accepted",
        "reason": "accepted",
        "semantic_mode": "idle",
        "authoritative_mode": "idle",
        "included_in_fusion": True,
    }
    engine.context = {
        "current_activity": "idle",
        "current_activity_source_key": "process:latitude",
        "current_activity_fresh": True,
    }
    await report_activity(
        ActivityReport(
            mode="idle",
            source="process",
            factors=[
                {"key": "device", "value": "latitude"},
                {"key": "playback_active", "value": False},
            ],
        ),
        req,  # type: ignore[arg-type]
    )
    await asyncio.sleep(0)

    assert start_task.cancelled() is True
    assert loopback.running is False
    assert loopback.stops == 0
    assert state.latitude_streaming_loopback_started is False


@pytest.mark.asyncio
async def test_activity_route_returns_truthful_semantic_disposition():
    req = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(automation=_DispositionActivityEngine()),
        ),
    )
    response = await report_activity(
        ActivityReport(
            mode="idle", source="process",
            factors=[{"key": "device", "value": "desktop"}],
        ),
        req,  # type: ignore[arg-type]
    )

    assert response["accepted_mode"] == "working"
    assert response["reported_mode"] == "idle"
    assert response["semantic_disposition"] == "rejected"
    assert response["reason"] == "recent_desk_presence"
    assert response["authoritative_mode"] == "working"
    assert response["included_in_fusion"] is False


@pytest.mark.asyncio
async def test_activity_route_passes_semantic_disposition_to_league_service():
    class LeagueSpy:
        def __init__(self):
            self.calls = []

        async def on_activity_report(self, report, disposition):
            self.calls.append((report, disposition))

    league = LeagueSpy()
    engine = _DispositionActivityEngine()
    req = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                automation=engine,
                lol_champion_service=league,
            ),
        ),
    )
    report = ActivityReport(mode="gaming", source="process", factors=None)

    await report_activity(report, req)  # type: ignore[arg-type]

    assert league.calls[0][0] == report
    assert league.calls[0][1]["semantic_disposition"] == "rejected"
    assert league.calls[0][1]["reason"] == "recent_desk_presence"


@pytest.mark.asyncio
async def test_desktop_screen_color_stays_bedroom_when_service_can_write_all_lamps():
    hue = _FakeHue()
    sync = ScreenSyncService(
        hue_service=hue,
        target_light_ids=["2", "5", "1", "3", "4", "6"],
    )
    engine = _fake_engine("watching")
    req = _make_request(engine, sync)

    result = await receive_screen_color(
        ScreenColorReport(r=40, g=80, b=220, source="desktop"), req,
    )  # type: ignore[arg-type]

    assert result["applied"] is True
    assert set(result["lights"]) == {"2", "5"}
    assert set(hue.lights_touched()) == {"2", "5"}


@pytest.mark.asyncio
async def test_laptop_watching_screen_color_targets_living_room_and_kitchen():
    hue = _FakeHue()
    sync = ScreenSyncService(
        hue_service=hue,
        target_light_ids=["2", "5", "1", "3", "4", "6"],
    )
    engine = _fake_engine("watching")
    req = _make_request(engine, sync)

    result = await receive_screen_color(
        ScreenColorReport(r=40, g=80, b=220, source="laptop"), req,
    )  # type: ignore[arg-type]

    assert result["applied"] is True
    assert set(result["lights"]) == {"1", "3", "4"}
    assert set(hue.lights_touched()) == {"1", "3", "4"}


@pytest.mark.asyncio
async def test_laptop_loopback_body_validates_and_drives_living_room_targets():
    loopback = LaptopLoopbackCapture()
    body = loopback._report_body((40, 80, 220))
    report = ScreenColorReport.model_validate(body)
    hue = _FakeHue()
    sync = ScreenSyncService(
        hue_service=hue,
        target_light_ids=["2", "5", "1", "3", "4"],
    )
    req = _make_request(_owned_watching_engine("latitude"), sync)

    result = await receive_screen_color(report, req)  # type: ignore[arg-type]

    assert body == {"r": 40, "g": 80, "b": 220, "source": "laptop"}
    assert result["applied"] is True
    assert set(hue.lights_touched()) == {"1", "3", "4"}


@pytest.mark.asyncio
async def test_laptop_loopback_rejection_is_throttled_and_exposed_in_status(
    monkeypatch, caplog,
):
    class _RejectedResponse:
        def __init__(self) -> None:
            self.raise_calls = 0

        def raise_for_status(self) -> None:
            self.raise_calls += 1
            httpx.Response(
                503,
                request=httpx.Request("POST", "http://localhost/screen-color"),
            ).raise_for_status()

    class _RejectedClient:
        def __init__(self) -> None:
            self.requests = []
            self.response = _RejectedResponse()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args) -> None:
            return None

        async def post(self, url, json):
            self.requests.append((url, json))
            return self.response

    client = _RejectedClient()
    monkeypatch.setattr(
        "backend.services.screen_sync.httpx.AsyncClient", lambda **_kwargs: client,
    )
    caplog.set_level(logging.WARNING, logger="home_hub.screen_sync")
    loopback = LaptopLoopbackCapture()

    await loopback._deliver_color((1, 2, 3))
    await loopback._deliver_color((1, 2, 3))

    health = loopback.delivery_health
    assert client.requests == [
        (loopback._url, {"r": 1, "g": 2, "b": 3, "source": "laptop"}),
        (loopback._url, {"r": 1, "g": 2, "b": 3, "source": "laptop"}),
    ]
    assert client.response.raise_calls == 2
    assert health["consecutive_failures"] == 2
    assert "503 Service Unavailable" in health["last_error"]
    assert len([
        record for record in caplog.records
        if "Laptop loopback delivery failed" in record.getMessage()
    ]) == 1

    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    req = _make_request(_owned_watching_engine("latitude"), sync)
    req.app.state.laptop_loopback = loopback

    status = await get_screen_sync_status(req)  # type: ignore[arg-type]

    assert status["laptop_loopback_delivery"] == health


@pytest.mark.asyncio
async def test_laptop_loopback_capture_failure_is_throttled_and_exposed_in_status(
    monkeypatch, caplog,
):
    def _capture_failure():
        raise RuntimeError("Unable to open display: :0")

    monkeypatch.setattr(
        screen_sync_module, "_capture_dominant_color", _capture_failure,
    )
    caplog.set_level(logging.WARNING, logger="home_hub.screen_sync")
    loopback = LaptopLoopbackCapture()

    assert await loopback._capture_color() is None
    assert await loopback._capture_color() is None

    health = loopback.capture_health
    assert health["consecutive_failures"] == 2
    assert "Unable to open display: :0" in health["last_error"]
    assert len([
        record for record in caplog.records
        if "Laptop loopback capture failed" in record.getMessage()
    ]) == 1

    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    req = _make_request(_owned_watching_engine("latitude"), sync)
    req.app.state.laptop_loopback = loopback

    status = await get_screen_sync_status(req)  # type: ignore[arg-type]
    assert status["laptop_loopback_capture"] == health


@pytest.mark.asyncio
async def test_laptop_loopback_capture_recovery_resets_failure_count(monkeypatch):
    samples = [RuntimeError("capture unavailable"), (1, 2, 3)]

    def _capture_sample():
        sample = samples.pop(0)
        if isinstance(sample, Exception):
            raise sample
        return sample

    monkeypatch.setattr(
        screen_sync_module, "_capture_dominant_color", _capture_sample,
    )
    loopback = LaptopLoopbackCapture()

    assert await loopback._capture_color() is None
    assert await loopback._capture_color() == (1, 2, 3)
    assert loopback.capture_health["consecutive_failures"] == 0
    assert loopback.capture_health["last_error"] is None
    assert loopback.capture_health["last_success_at"] is not None


def test_laptop_loopback_linux_mss_defaults_to_latitude_xwayland_display(
    monkeypatch,
):
    monkeypatch.setattr(screen_sync_module.sys, "platform", "linux")
    monkeypatch.delenv("DISPLAY", raising=False)
    assert screen_sync_module._mss_capture_kwargs() == {"display": ":0"}

    monkeypatch.setenv("DISPLAY", ":7")
    assert screen_sync_module._mss_capture_kwargs() == {"display": ":7"}


@pytest.mark.asyncio
async def test_latitude_owned_watching_rejects_desktop_and_accepts_laptop():
    hue = _FakeHue()
    sync = ScreenSyncService(
        hue_service=hue,
        target_light_ids=["2", "5", "1", "3", "4"],
    )
    engine = _owned_watching_engine("latitude")
    req = _make_request(engine, sync)

    rejected = await receive_screen_color(
        ScreenColorReport(r=40, g=80, b=220, source="desktop"), req,
    )  # type: ignore[arg-type]
    accepted = await receive_screen_color(
        ScreenColorReport(r=40, g=80, b=220, source="laptop"), req,
    )  # type: ignore[arg-type]

    assert rejected == {
        "status": "ok",
        "applied": False,
        "reason": "non_authoritative_source",
        "reported_source": "desktop",
        "authoritative_source": "laptop",
        "authority_reason": "accepted_latitude_watching",
    }
    assert accepted["applied"] is True
    assert accepted["authoritative_source"] == "laptop"
    assert set(accepted["lights"]) == {"1", "3", "4"}
    assert set(hue.lights_touched()) == {"1", "3", "4"}


@pytest.mark.asyncio
async def test_desktop_owned_watching_uses_desktop_bedroom_targets():
    hue = _FakeHue()
    sync = ScreenSyncService(
        hue_service=hue,
        target_light_ids=["2", "5", "1", "3", "4"],
    )
    engine = _owned_watching_engine("desktop")
    req = _make_request(engine, sync)

    rejected = await receive_screen_color(
        ScreenColorReport(r=40, g=80, b=220, source="laptop"), req,
    )  # type: ignore[arg-type]
    accepted = await receive_screen_color(
        ScreenColorReport(r=40, g=80, b=220, source="desktop"), req,
    )  # type: ignore[arg-type]

    assert rejected["reason"] == "non_authoritative_source"
    assert rejected["authoritative_source"] == "desktop"
    assert accepted["applied"] is True
    assert accepted["authoritative_source"] == "desktop"
    assert set(accepted["lights"]) == {"2", "5"}
    assert set(hue.lights_touched()) == {"2", "5"}


@pytest.mark.asyncio
async def test_manual_watching_uses_fresh_desktop_desk_authority():
    hue = _FakeHue()
    sync = ScreenSyncService(
        hue_service=hue,
        target_light_ids=["2", "5", "1", "3", "4"],
    )
    engine = _fake_engine("watching")
    engine.get_activity_context = lambda: {
        "current_activity": "idle",
        "current_activity_source_key": "process:desktop",
        "current_activity_fresh": True,
        "process_evidence_by_device": {},
    }
    presence = PresenceFusion()
    presence.on_observation(PresenceReading(
        source="desktop",
        captured_at=datetime.now(timezone.utc),
        face_present=True,
        face_confidence=0.95,
        zone="desk",
    ))
    req = _make_request(engine, sync)
    req.app.state.presence = presence

    result = await receive_screen_color(
        ScreenColorReport(r=40, g=80, b=220, source="desktop"), req,
    )  # type: ignore[arg-type]

    assert result["applied"] is True
    assert result["authority_reason"] == "fresh_desktop_desk_presence"
    assert set(result["lights"]) == {"2", "5"}


@pytest.mark.asyncio
async def test_screen_sync_status_exposes_watching_source_authority():
    hue = _FakeHue()
    sync = ScreenSyncService(
        hue_service=hue,
        target_light_ids=["2", "5", "1", "3", "4"],
    )
    req = _make_request(_owned_watching_engine("latitude"), sync)

    status = await get_screen_sync_status(req)  # type: ignore[arg-type]

    assert status["source_authority_enforced"] is True
    assert status["authoritative_source"] == "laptop"
    assert status["authority_reason"] == "accepted_latitude_watching"
    assert status["authoritative_targets"] == ["1", "3", "4"]


@pytest.mark.asyncio
@pytest.mark.parametrize("zone,age,face", [
    ("bed", 0, True), ("couch", 0, True),
    (None, 0, False), ("desk", 12, True), (None, 0, True),
])
@pytest.mark.parametrize("period", ["day", "night"])
async def test_acknowledged_desk_page_loses_ownership_but_media_resumes(
    zone, age, face, period, mock_hue, mock_hue_v2, mock_ws,
):
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    engine = _owned_watching_engine("desktop")
    engine._manual_override = True
    engine._get_time_period = lambda now=None: period
    req = _make_request(engine, sync)
    presence = PresenceFusion()
    req.app.state.presence = presence
    presence.on_observation(PresenceReading(
        source="desktop", captured_at=datetime.now(timezone.utc),
        face_present=True, detection_source="face", zone="desk",
    ))
    page = ScreenColorReport(r=245, g=245, b=245, foreground_media=False)
    assert (await receive_screen_color(page, req))["applied"]
    assert sync.fresh_owned_light_ids() == {"2", "5"}
    assert sync._desk_page_source_by_light == {"2": "desktop", "5": "desktop"}
    protection = AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)
    protection._current_mode = "watching"
    protection._screen_sync = sync
    protection.manual_light_overrides["5"] = datetime.now(timezone.utc)
    assert protection._protected_light_ids() == {"2", "5"}
    lease = sync._transition_boundary.authority.issue("reconcile", ["2"])
    # Represent the current evidence after aging; fusion correctly rejects
    # retrograde observations injected after a newer Desk observation.
    if age:
        presence = PresenceFusion()
        req.app.state.presence = presence
    presence.on_observation(PresenceReading(
        source="desktop", captured_at=datetime.now(timezone.utc) - timedelta(seconds=age),
        face_present=face, detection_source="face", zone=zone,
    ))
    hue.calls.clear()
    for _ in range(2):
        assert not (await receive_screen_color(page, req))["applied"]
    assert hue.calls == []
    assert engine.current_mode == "watching"
    assert sync.fresh_owned_light_ids() == set()
    assert sync.held_owned_light_ids() == set()
    assert sync._last_sent_state == {}
    assert sync._last_daylight_state == {}
    async with sync._transition_boundary.serialized():
        assert not sync._transition_boundary.authority.valid(lease)
    # Camera/mode reconciliation now sees only the independent manual lease.
    assert protection._protected_light_ids() == {"5"}
    color = ScreenColorReport(r=210, g=20, b=15, foreground_media=True)
    assert (await receive_screen_color(color, req))["applied"]
    assert sync._desk_page_source_by_light == {}
    if period == "night":
        assert hue.last_for("2")["sat"] > 30
        assert hue.last_for("2")["bri"] <= sync.get_cap("watching", "2", zone, None, period)
    hue.calls.clear()
    await receive_screen_color(page, req)
    assert hue.calls == []
    # Both neutral CT and HSB media have acknowledged targets to hold.
    assert sync.held_owned_light_ids() == {"2", "5"}
    assert sync.fresh_owned_light_ids() == {"2", "5"}


@pytest.mark.asyncio
async def test_desk_page_revocation_is_per_light_and_preserves_real_media():
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    await sync.apply_color("2", 245, 245, 245, "watching", period="night",
                           desk_neutral_page=True)
    await sync.apply_color("5", 20, 20, 200, "watching", period="night")
    hue.calls.clear()
    sync.revoke_desk_page_targets("desktop", ["2", "5"])
    sync.refresh_watching_hold("desktop", ["2", "5"])
    assert hue.calls == []
    assert sync.fresh_owned_light_ids() == {"5"}
    assert sync.held_owned_light_ids() == {"5"}


@pytest.mark.asyncio
async def test_neutral_video_keeps_saturation_easing_outside_desk_page():
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2"])
    await sync.apply_color("2", 10, 10, 220, "watching", zone="bed", period="night")
    vivid = hue.last_for("2")["sat"]
    await sync.apply_color("2", 245, 245, 245, "watching", zone="bed", period="night")
    assert 30 < hue.last_for("2")["sat"] < vivid
    await sync.apply_color("2", 220, 10, 10, "watching", zone="bed", period="night")
    assert hue.last_for("2")["sat"] > 30


@pytest.fixture
def desk_fill_rig(mock_hue_v2, mock_ws):
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    presence = PresenceFusion()
    presence.on_observation(PresenceReading(
        source="desktop", captured_at=datetime.now(timezone.utc),
        face_present=True, detection_source="face", zone="desk",
    ))
    engine = AutomationEngine(hue=hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
                              screen_sync=sync, presence_fusion=presence)
    engine._current_mode = "watching"
    engine._effect_manager._tracker_known = True  # Synthetic reconciled bridge ownership.
    engine._manual_override = True  # Semantic manual Watching is allowed.
    engine._override_mode = "watching"
    engine._get_time_period = lambda now=None: "night"
    # These tests force a period and assert its steady-state brightness, not
    # the wall-clock-dependent approach to the next period. Fix only the
    # schedule input to the real floor calculator, outside either ramp.
    # Keep the real clock for fresh presence and physical acceptance checks.
    desk_floor_for_period = engine._desk_floor_for_period
    def steady_desk_floor(period, now, **kwargs):
        schedule_now = now.replace(hour=12, minute=0, second=0, microsecond=0)
        return desk_floor_for_period(period, schedule_now, **kwargs)
    engine._desk_floor_for_period = steady_desk_floor
    req = _make_request(engine, sync)
    req.app.state.presence = presence
    return req, engine, sync, presence, hue


def test_desk_clock_supports_hour_boundary(desk_fill_rig):
    _, engine, *_ = desk_fill_rig
    now = datetime(2026, 1, 1, 5, 59, 57, tzinfo=timezone.utc)
    assert list(engine._watching_period_edges(now, engine._get_time_period())) == [(3, "night")]


@pytest.mark.asyncio
@pytest.mark.parametrize("period,floor", [("evening", 110), ("night", 90), ("late_night", 70)])
async def test_qualified_manual_watching_diffuse_fill(desk_fill_rig, period, floor):
    req, engine, sync, presence, hue = desk_fill_rig
    engine._get_time_period = lambda now=None: period
    # This asserts steady-state endpoints, not the sunset interpolation.
    # Leave real presence timestamps and the separate ramp tests untouched.
    engine._twilight_progress = lambda period, now: None
    result = await receive_screen_color(ScreenColorReport(r=0, g=0, b=0), req)
    assert result["applied"]
    expected = floor if period == "evening" else int(floor * sync._smoothing_alpha_for("watching", period))
    assert hue.last_for("2")["bri"] == expected
    # Existing EMA and max-step remain in force; an already-settled target holds.
    sync._last_bri["2"] = float(floor)
    assert (await receive_screen_color(ScreenColorReport(r=0, g=0, b=0), req))["applied"]
    assert hue.last_for("2")["bri"] == floor
    assert ("ct" in hue.last_for("2")) is (period == "evening")
    if period == "evening":
        assert hue.last_for("5")["bri"] <= 30
        return
    assert hue.last_for("5")["bri"] <= sync.get_floor("watching", "5", zone="desk", period=period)


@pytest.mark.asyncio
@pytest.mark.parametrize("blocker", ["missing", "stale", "pose", "couch", "bed", "conflict",
    "manual_l2", "dnd", "away", "sleeping", "scene", "disabled", "external", "return", "effect", "laptop"])
async def test_desk_fill_fail_closed(desk_fill_rig, blocker):
    req, engine, sync, presence, hue = desk_fill_rig
    if blocker in {"missing", "stale", "pose", "couch", "bed"}:
        presence = PresenceFusion()
        req.app.state.presence = presence
        if blocker != "missing":
            presence.on_observation(PresenceReading(
                source="desktop", captured_at=datetime.now(timezone.utc) - timedelta(seconds=9 if blocker == "stale" else 0),
                face_present=True, detection_source="pose" if blocker == "pose" else "face",
                zone=blocker if blocker in {"couch", "bed"} else "desk"))
    if blocker == "conflict":
        presence.on_observation(PresenceReading(source="latitude",
            captured_at=datetime.now(timezone.utc) - timedelta(seconds=1),
            face_present=True, detection_source="yolo", zone="couch"))
    if blocker == "manual_l2":
        engine.manual_light_overrides["2"] = datetime.now(timezone.utc)
    if blocker == "dnd":
        engine.is_dnd_active = lambda: True
    if blocker == "away":
        engine._away_hold = True
    if blocker == "sleeping":
        engine._current_mode = "sleeping"
        engine._override_mode = "sleeping"
    if blocker == "scene":
        engine._active_scene_override_key = ("watching", "night", "test", "test")
    if blocker == "disabled":
        engine._enabled = False
    if blocker == "external":
        engine._external_off_detected = True
    if blocker == "return":
        engine._host_return_hold = True
    if blocker == "effect":
        engine._effect_manager._active_name = "test"
        engine._effect_manager._active_lights = ["2"]
    await receive_screen_color(ScreenColorReport(r=0, g=0, b=0,
        source="laptop" if blocker == "laptop" else "desktop"), req)
    l2 = [state for lid, state in hue.calls if lid == "2"]
    assert not l2 or l2[-1]["bri"] < 90


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["replace", "missing", "aba", "stale", "conflict", "latitude_aba", "dnd", "manual", "scene", "away"])
@pytest.mark.parametrize("period,light", [("night", "2"), ("evening", "2"), ("evening", "5")])
async def test_diffuse_fill_revalidated_after_queue_wait(desk_fill_rig, change, period, light):
    req, engine, sync, presence, hue = desk_fill_rig
    engine._get_time_period = lambda now=None: period
    sync._targets = [light]
    entered, release, ready = asyncio.Event(), asyncio.Event(), asyncio.Event()
    async def block():
        async with sync._transition_boundary.serialized():
            entered.set()
            await release.wait()
    method = "apply_watching_daylight" if period == "evening" else "apply_color"
    original = getattr(sync, method)
    async def queued(*args, **kwargs):
        if args[0] == light:
            assert kwargs["physical_acceptance"] is not None
            ready.set()
        return await original(*args, **kwargs)
    setattr(sync, method, queued)
    blocker = asyncio.create_task(block())
    await entered.wait()
    task = asyncio.create_task(receive_screen_color(ScreenColorReport(r=0, g=0, b=0), req))
    try:
        await asyncio.wait_for(ready.wait(), 2)
        if change == "replace":
            presence.on_observation(PresenceReading(source="desktop", captured_at=datetime.now(timezone.utc),
                face_present=True, detection_source="face", zone="desk"))
        elif change in {"missing", "aba"}:
            original_reading = presence.get_source_reading("desktop")
            presence.invalidate_source("desktop")
            if change == "aba":
                presence.on_observation(original_reading)
        elif change == "stale":
            import backend.api.routes.automation as route
            # Keep the immutable publication; make only its freshness fail.
            original_fresh = route._reading_is_fresh
            route._reading_is_fresh = lambda reading, age: False
        elif change == "conflict":
            presence.on_observation(PresenceReading(source="latitude", captured_at=datetime.now(timezone.utc),
                face_present=True, detection_source="yolo", zone="couch"))
        elif change == "latitude_aba":
            # A competing strong source must revoke even if it disappears before dispatch.
            presence.on_observation(PresenceReading(source="latitude", captured_at=datetime.now(timezone.utc),
                face_present=True, detection_source="yolo", zone="couch"))
            presence.invalidate_source("latitude")
        elif change == "dnd":
            engine.is_dnd_active = lambda: True
        elif change == "manual":
            engine.manual_light_overrides[light] = datetime.now(timezone.utc)
        elif change == "scene":
            engine._active_scene_override_key = ("watching", "night", "test", "test")
        elif change == "away":
            engine._away_hold = True
    finally:
        release.set()
        await blocker
    try:
        await task
    finally:
        if change == "stale":
            route._reading_is_fresh = original_fresh
    assert light not in hue.lights_touched()


@pytest.mark.asyncio
async def test_diffuse_fill_source_loss_at_bridge_dispatch(desk_fill_rig):
    req, engine, sync, presence, hue = desk_fill_rig
    boundary = sync._transition_boundary
    original = boundary.run_write
    async def invalidate_before_dispatch(*args, **kwargs):
        presence.on_observation(PresenceReading(source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=False, zone=None))
        return await original(*args, **kwargs)
    boundary.run_write = invalidate_before_dispatch
    await receive_screen_color(ScreenColorReport(r=0, g=0, b=0), req)
    assert "2" not in hue.lights_touched()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["missing", "latitude_aba", "unchanged", "lux_update", "lux_calibration_aba", "lux_expiry"])
@pytest.mark.parametrize("rgb", [(0, 0, 0), (255, 255, 255), (200, 0, 10)])
async def test_diffuse_fill_at_final_hue_acceptance(desk_fill_rig, change, monkeypatch, rgb, period="night", light="2"):
    from threading import Event, Thread
    from backend.services.hue_service import HueService

    req, engine, sync, presence, _ = desk_fill_rig
    engine._get_time_period = lambda now=None: period
    if period == "evening":
        sync._targets = [light]
    if change.startswith("lux_"):
        from backend.services.lux_channel import LuxChannel
        engine._current_mode = "gaming"
        engine._manual_override = False
        engine._override_mode = None
        channel = LuxChannel("bedroom", 127)
        channel.update(37)
        engine._bedroom_lux = req.app.state.bedroom_lux = channel
        sync.publish_accepted_gaming_state({
            "2": {"on": True, "bri": 40, "hue": 46920, "sat": 190},
            "5": {"on": True, "bri": 14, "hue": 48000, "sat": 165},
        })
    hue = HueService("memory", "memory")
    hue._connected = True
    calls = []
    def bridge(lid, command):
        assert not presence._physical_source_gate._is_owned()
        calls.append((str(lid), command))
        return [[{"success": {f"/lights/{lid}/state/{key}": value}}
                 for key, value in command.items()]]
    hue._bridge = SimpleNamespace(set_light=bridge)
    boundary = sync._transition_boundary
    hue.set_transition_boundary(boundary)
    sync._hue = hue
    original = boundary.validate_dispatch
    validations = 0
    raced = False
    def validate(validator):
        nonlocal validations, raced
        result = original(validator)
        validations += 1
        # Hue's final on-loop check has returned True. Publish from another
        # thread before the atomic receipt (or old unguarded worker release).
        final = validations == (2 if hasattr(validator, "accept_command") else 1)
        if result[0] and final and not raced:
            raced = True
            published = Event()
            def publish():
                if change == "missing":
                    presence.invalidate_source("desktop")
                elif change == "latitude_aba":
                    presence.on_observation(PresenceReading(source="latitude",
                        captured_at=datetime.now(timezone.utc), face_present=True,
                        detection_source="yolo", zone="couch"))
                    presence.invalidate_source("latitude")
                elif change == "lux_update":
                    channel.update(37)
                elif change == "lux_calibration_aba":
                    channel.set_baseline(200)
                    channel.set_baseline(127)
                elif change == "lux_expiry":
                    import backend.services.lux_channel as lux_module
                    monkeypatch.setattr(lux_module, "monotonic", lambda: 10**20)
                published.set()
            worker = Thread(target=publish)
            worker.start()
            assert published.wait(2)
            worker.join(2)
            assert not worker.is_alive()
        return result
    monkeypatch.setattr(boundary, "validate_dispatch", validate)
    await receive_screen_color(ScreenColorReport(r=rgb[0], g=rgb[1], b=rgb[2]), req)
    assert raced
    assert any(lid == light for lid, _ in calls) is (change == "unchanged")
    if change != "unchanged":
        assert light not in hue._inflight_until
        assert light not in sync.fresh_owned_light_ids()


@pytest.mark.asyncio
@pytest.mark.parametrize("rgb", [(0, 0, 0), (255, 255, 255), (200, 0, 10)])
@pytest.mark.parametrize("lose_source", [False, True])
async def test_gaming_camera_floor_is_gated_even_with_injected_flag(desk_fill_rig, rgb, lose_source):
    """Generic frames refresh an accepted plan, not Watching's RGB envelope."""
    req, engine, sync, presence, hue = desk_fill_rig
    engine._current_mode = "gaming"
    engine._manual_override = False
    engine._override_mode = None
    from backend.services.lux_channel import LuxChannel
    engine._bedroom_lux = LuxChannel("bedroom", baseline_lux=127)
    engine._bedroom_lux.update(37)
    base = {"2": {"on": True, "bri": 40, "hue": 46920, "sat": 190},
            "5": {"on": True, "bri": 14, "hue": 48000, "sat": 165}}
    sync.publish_accepted_gaming_state(base)
    original = sync.apply_color
    async def inspect(*args, **kwargs):
        assert kwargs["desk_diffuse_fill"] is False
        assert kwargs["physical_acceptance"] is None
        if lose_source:
            presence.invalidate_source("desktop")
        # Even a mistakenly enabled flag cannot reach the RGB floor pipeline.
        kwargs["desk_diffuse_fill"] = True
        return await original(*args, **kwargs)
    sync.apply_color = inspect
    result = await receive_screen_color(ScreenColorReport(r=rgb[0], g=rgb[1], b=rgb[2]), req)
    assert result["applied"]
    for lid in ("2", "5"):
        assert {key: hue.last_for(lid)[key] for key in base[lid]} == base[lid]


@pytest.mark.asyncio
@pytest.mark.parametrize("period,ceiling", [("night", 70), ("late_night", 50)])
@pytest.mark.parametrize("mode", ["watching", "gaming", "relax", "social"])
@pytest.mark.parametrize("lose_source", [True, False])
async def test_manual_static_fill_fallback_at_hue_worker(desk_fill_rig, monkeypatch, period, ceiling, mode, lose_source):
    from threading import Event
    from backend.services.hue_service import HueService
    from backend.services.light_applicator import LightApplicator, mode_apply_epoch, mode_physical_validator, mode_light_receipts

    _, engine, sync, presence, _ = desk_fill_rig
    receipts = {}
    manual = mode == "watching"
    engine._current_mode = mode
    engine._manual_override = manual
    engine._override_mode = mode if manual else None
    if manual:
        assert engine._capture_mode_physical_validator() is None
    # Compose while Desk is present, then lose it after Hue's loop validation.
    states = {"2": {"on": True, "bri": 10, "ct": 400},
              "5": {"on": True, "bri": 14, "ct": 400}}
    if manual:
        states = engine._apply_zone_overlay(states, mode, period)
    else:
        from backend.services.lux_channel import LuxChannel
        engine._bedroom_lux = LuxChannel("bedroom", baseline_lux=127)
        engine._bedroom_lux.update(37)
        states["2"] = {"on": True, "bri": 10, "hue": 46920, "sat": 190}
        epoch = mode_apply_epoch.set((engine._mode_transition_revision, engine.effective_mode))
        physical = engine._capture_mode_physical_validator()
        assert physical is not None and physical()
        guard = mode_physical_validator.set(physical)
        receipt_token = mode_light_receipts.set(receipts)
        try:
            states = engine._compose_desk_camera_fill(states, mode, period)
        finally:
            mode_light_receipts.reset(receipt_token)
            mode_physical_validator.reset(guard)
            mode_apply_epoch.reset(epoch)
        ceiling = 132 if period == "night" else 105
        assert states["2"]["bri"] == ceiling
    hue = HueService("memory", "memory")
    hue._connected = True
    calls = []
    def bridge(lid, command):
        calls.append((str(lid), command))
        return [[{"success": {f"/lights/{lid}/state/{key}": value}}
                 for key, value in command.items()]]
    hue._bridge = SimpleNamespace(set_light=bridge)
    boundary = sync._transition_boundary
    hue.set_transition_boundary(boundary)
    app = object.__new__(LightApplicator)
    app._transition_boundary = boundary
    app._st = SimpleNamespace(last_applied_per_light={}, manual_light_overrides={}, transit_light_overrides={})
    app._suppressed = lambda: False
    app._owner_revision_getter = lambda: engine._mode_transition_revision
    app._current_mode_getter = lambda: engine.effective_mode
    app._overrides = SimpleNamespace(prune_expired_transit=lambda: None)
    app.protected_light_ids = lambda: set()
    app._hue_getter = lambda: hue
    app._invalidate_screen_sync_cache = lambda ids: None
    entered, release = Event(), Event()
    original = boundary.dispatch_snapshot_valid
    def paused(snapshot):
        entered.set()
        assert release.wait(5)
        return original(snapshot)
    monkeypatch.setattr(boundary, "dispatch_snapshot_valid", paused)
    async def apply():
        owner = mode_apply_epoch.set((engine._mode_transition_revision, engine.effective_mode))
        guard = mode_physical_validator.set(engine._capture_mode_physical_validator())
        receipt_token = mode_light_receipts.set(receipts)
        try:
            async with boundary.serialized():
                return await app._apply_per_light_locked(states, None)
        finally:
            mode_light_receipts.reset(receipt_token)
            mode_physical_validator.reset(guard)
            mode_apply_epoch.reset(owner)
    task = asyncio.create_task(apply())
    try:
        async with asyncio.timeout(5):
            while not entered.is_set():
                await asyncio.sleep(0.001)
        if lose_source:
            presence.invalidate_source("desktop")
    finally:
        release.set()
        await task
    if manual or not lose_source:
        command = next(command for lid, command in calls if lid == "2")
        assert command["bri"] == ceiling
        assert next(command["bri"] for lid, command in calls if lid == "5") == 14
        if not manual:
            assert (command["hue"], command["sat"]) == (46920, 190)
            assert "ct" not in command
    else:
        assert not calls  # Whole automatic apply is physically fenced.


@pytest.mark.parametrize("age_seconds,manual,expected_l2", [
    (0, False, 90),       # Fresh automatic Desk has its existing source fence.
    (15, False, 70),      # Fused Desk persists longer than the 8-second write fence.
    (0, True, 70),        # Manual Activity has no physical incremental write lease.
])
def test_static_increment_requires_fresh_owned_desk_fence(
    desk_fill_rig, age_seconds, manual, expected_l2,
):
    from backend.services.light_applicator import mode_physical_validator

    _, engine, _, presence, _ = desk_fill_rig
    engine._manual_override = manual
    engine._override_mode = "watching" if manual else None
    if age_seconds:
        presence.invalidate_source("desktop")
        presence.on_observation(PresenceReading(
            source="desktop",
            captured_at=datetime.now(timezone.utc) - timedelta(seconds=age_seconds),
            face_present=True, detection_source="face", zone="desk",
        ))
    assert presence.latest_zone() == "desk"  # Not enough for a brighter static lift.
    physical = engine._capture_mode_physical_validator()
    token = mode_physical_validator.set(physical)
    try:
        state = engine._apply_zone_overlay({
            "2": {"on": True, "bri": 10, "ct": 400},
            "5": {"on": True, "bri": 14, "ct": 400},
        }, "watching", "night")
    finally:
        mode_physical_validator.reset(token)
    assert state["2"]["bri"] == expected_l2
    assert state["5"]["bri"] == 14


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["manual", "gaming_frame"])
@pytest.mark.parametrize("change", ["unchanged", "source_loss", "source_aba", "lux_update",
    "lux_calibration_aba", "lux_expiry", "activity_aba", "owner_aba", "off"])
async def test_per_light_comfort_receipt_at_memory_worker(desk_fill_rig, monkeypatch, path, change):
    """Actual Hue worker pauses after composition; only L2 owns the lux receipt."""
    from dataclasses import replace
    from threading import Event
    from backend.services.hue_service import HueService
    from backend.services.light_applicator import mode_apply_epoch, mode_light_receipts
    from backend.services.lux_channel import LuxChannel

    req, engine, sync, presence, _ = desk_fill_rig
    engine._current_mode = "gaming" if path == "gaming_frame" else "watching"
    engine._manual_override = path == "manual"
    engine._override_mode = "watching" if path == "manual" else None
    channel = LuxChannel("bedroom", 127)
    channel.update(37)
    engine._bedroom_lux = req.app.state.bedroom_lux = channel
    hue = HueService("memory", "memory")
    hue._connected = True
    calls = []
    def bridge(lid, command):
        assert not presence._physical_source_gate._is_owned()
        assert not channel._lock._is_owned()
        calls.append((str(lid), command.copy()))
        return [[{"success": {f"/lights/{lid}/state/{key}": value}}
                 for key, value in command.items()]]
    hue._bridge = SimpleNamespace(set_light=bridge)
    boundary = engine.lighting_transition_boundary
    hue.set_transition_boundary(boundary)
    sync._hue = engine._hue = hue
    assert sync._transition_boundary is boundary
    entered, release = Event(), Event()
    original = boundary.dispatch_snapshot_valid
    def paused(snapshot):
        entered.set()
        assert release.wait(5)
        return original(snapshot)
    monkeypatch.setattr(boundary, "dispatch_snapshot_valid", paused)
    baseline = {
        "1": {"on": True, "bri": 80, "ct": 400},
        "2": {"on": True, "bri": 70, "ct": 400},
        "3": {"on": True, "bri": 30, "ct": 400},
        "4": {"on": True, "bri": 30, "ct": 400},
        "5": {"on": True, "bri": 14, "ct": 400},
    }
    receipts = {}
    if path == "gaming_frame":
        baseline["2"] = {"on": True, "bri": 40, "hue": 46920, "sat": 190}
        sync.publish_accepted_gaming_state(baseline)
    async def apply():
        if path == "gaming_frame":
            return await receive_screen_color(ScreenColorReport(r=0, g=0, b=0), req)
        assert engine._capture_mode_physical_validator() is None
        epoch = mode_apply_epoch.set((engine._mode_transition_revision, engine.effective_mode))
        token = mode_light_receipts.set(receipts)
        try:
            states = engine._compose_desk_camera_fill(baseline, "watching", "night")
            assert states["2"]["bri"] == 99
            assert states["1"] == baseline["1"]
            return await engine._applicator.apply_state(states)
        finally:
            mode_light_receipts.reset(token)
            mode_apply_epoch.reset(epoch)
    task = asyncio.create_task(apply())
    try:
        async with asyncio.timeout(5):
            while not entered.is_set():
                await asyncio.sleep(.001)
        if change == "source_loss":
            presence.invalidate_source("desktop")
        elif change == "source_aba":
            reading = presence.get_source_reading("desktop")
            presence.on_observation(replace(reading))
            presence.on_observation(reading)
        elif change == "lux_update":
            channel.update(37)
        elif change == "lux_calibration_aba":
            channel.set_baseline(200)
            channel.set_baseline(127)
        elif change == "lux_expiry":
            # Advance only lux's monotonic receipt clock, not physical/frame age.
            import backend.services.lux_channel as lux_module
            monkeypatch.setattr(lux_module, "monotonic", lambda: 10**20)
        elif change == "activity_aba":
            previous = engine._override_mode
            engine._override_mode = "working"
            engine._override_mode = previous
        elif change in {"owner_aba", "off"}:
            boundary.authority.invalidate(["2"])
            if change == "off":
                engine.manual_light_overrides["2"] = datetime.now(timezone.utc)
            else:
                boundary.authority.invalidate(["2"])
    finally:
        release.set()
        await task
    l2 = [command for lid, command in calls if lid == "2"]
    assert bool(l2) is (change == "unchanged")
    if l2:
        assert l2[0]["bri"] == (99 if path == "manual" else 132)
        assert not ({"ct", "hue"} <= l2[0].keys())
    if change != "activity_aba":
        independent = {"1", "3", "4", "5"} if path == "manual" else {"5"}
        assert independent <= {lid for lid, _ in calls}
        assert next(command["bri"] for lid, command in calls if lid == "5") == 14
        if path == "manual":
            assert next(command for lid, command in calls if lid == "3") == next(
                command for lid, command in calls if lid == "4")
    if path == "gaming_frame":
        assert sync._accepted_gaming_targets["2"] == baseline["2"]


@pytest.mark.asyncio
async def test_continuous_gaming_comfort_recomputes_without_cached_lift(desk_fill_rig):
    from backend.services.lux_channel import LuxChannel
    req, engine, sync, presence, hue = desk_fill_rig
    engine._current_mode = "gaming"
    engine._manual_override = False
    engine._override_mode = None
    channel = LuxChannel("bedroom", 127)
    channel.update(37)
    engine._bedroom_lux = req.app.state.bedroom_lux = channel
    # Exercise successive leases, real worker receipts and ACK cache publication,
    # not only the synchronous fake transport used by the route fixtures.
    from backend.services.hue_service import HueService
    hue = HueService("memory", "memory")
    hue._connected = True
    calls = []
    def bridge(lid, command):
        assert not presence._physical_source_gate._is_owned()
        assert not channel._lock._is_owned()
        calls.append((str(lid), command.copy()))
        return [[{"success": {f"/lights/{lid}/state/{key}": value}}
                 for key, value in command.items()]]
    hue._bridge = SimpleNamespace(set_light=bridge)
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    sync._hue = engine._hue = hue
    def last_for(lid):
        return next(command for target, command in reversed(calls) if target == lid)
    base = {"2": {"on": True, "bri": 40, "hue": 46920, "sat": 190},
            "5": {"on": True, "bri": 14, "hue": 48000, "sat": 165}}
    sync.publish_accepted_gaming_state(base)
    for rgb in [(0, 0, 0), (255, 255, 255), (200, 0, 10)]:
        result = await receive_screen_color(ScreenColorReport(r=rgb[0], g=rgb[1], b=rgb[2]), req)
        assert result["applied"]
        assert last_for("2")["bri"] == 132
        assert last_for("2")["hue"] == 46920
        assert last_for("5")["bri"] == 14
    presence.invalidate_source("desktop")
    await receive_screen_color(ScreenColorReport(r=255, g=255, b=255), req)
    assert last_for("2")["bri"] == 40
    assert sync._accepted_gaming_targets == base
    presence.on_observation(PresenceReading(source="desktop", captured_at=datetime.now(timezone.utc),
        face_present=True, detection_source="face", zone="desk"))
    channel.set_baseline(10)  # Bright relative to the new calibration.
    await receive_screen_color(ScreenColorReport(r=0, g=0, b=0), req)
    assert last_for("2")["bri"] == 108


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["general", "watching", "working", "gaming", "relax", "social", "cooking"])
async def test_manual_activity_real_pipeline_lends_only_l2(desk_fill_rig, mode):
    from backend.services.hue_service import HueService
    from backend.services.lux_channel import LuxChannel
    _, engine, sync, presence, _ = desk_fill_rig
    engine._current_mode = "idle" if mode == "general" else mode
    engine._manual_override = True
    engine._override_mode = mode
    engine._get_time_period = lambda now=None: "night"
    engine._get_desired_effect = lambda *args: None
    engine._effect_manager.needs_reconcile = lambda desired: False
    hue = HueService("memory", "memory")
    hue._connected = True
    calls = []
    def bridge(lid, command):
        calls.append((str(lid), command.copy()))
        return [[{"success": {f"/lights/{lid}/state/{key}": value}}
                 for key, value in command.items()]]
    hue._bridge = SimpleNamespace(set_light=bridge)
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    sync._hue = engine._hue = hue
    assert engine._capture_mode_physical_validator() is None
    await engine._apply_mode(mode, force_resend=True)
    baseline = dict(calls)
    assert baseline
    calls.clear()
    channel = LuxChannel("bedroom", 127)
    channel.update(37)
    engine._bedroom_lux = channel
    await engine._apply_mode(mode, force_resend=True)
    composed = dict(calls)
    assert composed.keys() == baseline.keys()
    for lid in baseline:
        if lid != "2":
            assert {k: v for k, v in composed[lid].items() if k != "transitiontime"} == {
                k: v for k, v in baseline[lid].items() if k != "transitiontime"}, (mode, lid)
    assert composed["2"]["bri"] >= baseline["2"]["bri"]
    assert composed["3"] == composed["4"]
    assert not ({"ct", "hue"} <= composed["2"].keys())
    assert composed["5"]["bri"] == baseline["5"]["bri"]


@pytest.mark.parametrize("twilight", [0.0, 0.5, 1.0])
def test_manual_general_twilight_never_dims_authored_l2(desk_fill_rig, twilight):
    """#370: a twilight lux balance may not undo manual L2 no-dimming."""
    from backend.services.light_applicator import mode_apply_epoch, mode_light_receipts
    from backend.services.lux_channel import LuxChannel

    _, engine, _, _, _ = desk_fill_rig
    engine._current_mode = "idle"
    engine._manual_override = True
    engine._override_mode = "general"
    engine._twilight_progress = lambda period, now: twilight
    channel = LuxChannel("bedroom", 127)
    channel.update(127)
    engine._bedroom_lux = channel
    authored = {"2": {"on": True, "bri": 200, "ct": 370},
                "5": {"on": True, "bri": 25, "ct": 420}}

    receipts = {}
    epoch = mode_apply_epoch.set((engine._mode_transition_revision, engine.effective_mode))
    scope = mode_light_receipts.set(receipts)
    try:
        result = engine._compose_desk_camera_fill(authored, "general", "evening")
    finally:
        mode_light_receipts.reset(scope)
        mode_apply_epoch.reset(epoch)

    assert engine._desk_fill_diagnostic["eligible"] is True
    assert result["2"]["bri"] >= authored["2"]["bri"], (twilight, result)
    assert result["5"] == authored["5"]
    assert authored["2"]["bri"] == 200


@pytest.mark.parametrize("blocker", ["uncalibrated", "wrong_room", "future", "missing",
    "stale", "dnd", "scene", "transit", "manual_light", "sleeping", "off", "contrary"])
def test_manual_per_light_comfort_requires_real_qualified_inputs(desk_fill_rig, blocker):
    from backend.services.light_applicator import mode_apply_epoch, mode_light_receipts
    from backend.services.lux_channel import LuxChannel
    _, engine, _, presence, _ = desk_fill_rig
    channel = LuxChannel("living_room" if blocker == "wrong_room" else "bedroom",
                         None if blocker == "uncalibrated" else 127)
    if blocker != "missing":
        age = 31 if blocker == "stale" else -1 if blocker == "future" else 0
        channel.update(37, captured_at=datetime.now(timezone.utc) - timedelta(seconds=age))
    engine._bedroom_lux = channel
    if blocker == "dnd":
        engine.is_dnd_active = lambda: True
    elif blocker == "scene":
        engine._active_scene_override_key = ("watching", "night", "scene", "bridge")
    elif blocker == "transit":
        engine._transit_light_overrides["2"] = datetime.now(timezone.utc) + timedelta(minutes=1)
    elif blocker == "manual_light":
        engine.manual_light_overrides["2"] = datetime.now(timezone.utc)
    elif blocker == "sleeping":
        engine._override_mode = "sleeping"
    elif blocker == "contrary":
        presence.on_observation(PresenceReading(source="latitude", captured_at=datetime.now(timezone.utc),
            face_present=True, detection_source="yolo", zone="couch"))
    state = {"2": {"on": blocker != "off", "bri": 70, "ct": 400},
             "5": {"on": True, "bri": 14, "ct": 400}}
    receipts = {}
    epoch = mode_apply_epoch.set((engine._mode_transition_revision, engine.effective_mode))
    token = mode_light_receipts.set(receipts)
    try:
        assert engine._compose_desk_camera_fill(state, "watching", "night") == state
        assert not receipts
    finally:
        mode_light_receipts.reset(token)
        mode_apply_epoch.reset(epoch)


@pytest.mark.asyncio
@pytest.mark.parametrize("ct", [False, True])
async def test_gaming_frame_comfort_never_dims_authored_target(desk_fill_rig, ct):
    from backend.services.lux_channel import LuxChannel
    req, engine, sync, _, hue = desk_fill_rig
    engine._current_mode = "gaming"
    engine._manual_override = False
    engine._override_mode = None
    channel = LuxChannel("bedroom", 10)
    channel.update(37)
    engine._bedroom_lux = req.app.state.bedroom_lux = channel
    color = {"ct": 400} if ct else {"hue": 46920, "sat": 190}
    sync.publish_accepted_gaming_state({"2": {"on": True, "bri": 200, **color}})
    await receive_screen_color(ScreenColorReport(r=0, g=0, b=0), req)
    assert hue.last_for("2")["bri"] == 200
    assert all(hue.last_for("2")[key] == value for key, value in color.items())
    assert not ({"ct", "hue"} <= hue.last_for("2").keys())

@pytest.mark.asyncio
@pytest.mark.parametrize("rgb", [(0, 0, 0), (255, 255, 255), (20, 255, 40)])
async def test_evening_desk_watching_comfort_370(desk_fill_rig, rgb):
    req, engine, sync, presence, hue = desk_fill_rig
    engine._get_time_period = lambda now=None: "evening"
    # Assert settled evening levels even when CI runs during the sunset fade.
    engine._evening_start = lambda now: now - timedelta(hours=1)
    result = await receive_screen_color(ScreenColorReport(r=rgb[0], g=rgb[1], b=rgb[2], foreground_media=True), req)
    assert result["applied"]
    l2, l5 = hue.last_for("2"), hue.last_for("5")
    assert 110 <= l2["bri"] <= 180
    assert 333 <= l2.get("ct", 0) <= 500
    assert 333 <= l5.get("ct", 0) <= 500
    assert "sat" not in l2 and "sat" not in l5
    assert l5["bri"] <= 30 and l5["bri"] < l2["bri"]


@pytest.mark.asyncio
@pytest.mark.parametrize("incoming", [False, True])
@pytest.mark.parametrize("change", ["missing", "stale", "contrary", "renewal", "unchanged"])
async def test_evening_ct_claim_revalidates_physical_source_370(desk_fill_rig, incoming, change, monkeypatch):
    req, engine, sync, presence, hue = desk_fill_rig
    engine._get_time_period = lambda now=None: "evening"
    engine._mode_source = "process"
    engine._mode_source_key = "process:desktop"
    engine._last_mode_source_report_at["process:desktop"] = datetime.now(timezone.utc)
    report = ScreenColorReport(r=20, g=255, b=40, foreground_media=True)
    assert (await receive_screen_color(report, req))["applied"]
    assert sync.fresh_owned_light_ids() == {"2", "5"}
    if change == "missing":
        presence.invalidate_source("desktop")
    elif change == "stale":
        # Age the actual accepted observation; PresenceFusion correctly rejects
        # attempts to replace it with an older out-of-order publication.
        import backend.api.routes.automation as route

        later = datetime.now(timezone.utc) + timedelta(seconds=9)

        class LaterDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                return later.astimezone(tz) if tz is not None else later.replace(tzinfo=None)

        monkeypatch.setattr(route, "datetime", LaterDatetime)
        monkeypatch.setattr(presence, "_sample_utc_now", lambda: later)
    elif change == "contrary":
        presence.on_observation(PresenceReading(source="latitude", captured_at=datetime.now(timezone.utc), face_present=True, zone="couch", detection_source="yolo"))
    elif change == "renewal":
        presence.on_observation(PresenceReading(source="desktop", captured_at=datetime.now(timezone.utc), face_present=True, zone="desk"))
    if incoming:
        await receive_screen_color(report.model_copy(update={"foreground_media": False}), req)
    # Reconciliation without a new frame must also release a lost receipt.
    assert sync.fresh_owned_light_ids() == (
        {"2", "5"} if change in {"unchanged", "renewal"} else set()
    )
    if change == "renewal":
        assert (await receive_screen_color(report, req))["applied"]
        assert sync.fresh_owned_light_ids() == {"2", "5"}


@pytest.mark.asyncio
@pytest.mark.parametrize("rgb", [(0, 0, 0), (255, 255, 255), (20, 255, 40)])
async def test_real_sunset_neutral_route_progression_370(desk_fill_rig, rgb):
    from types import SimpleNamespace
    from backend.services.automation_engine import TZ
    req, engine, sync, presence, hue = desk_fill_rig
    sunset = datetime(2026, 12, 1, 17, 37, 26, tzinfo=TZ)
    engine._weather_service = SimpleNamespace(get_cached=lambda: {"sunset": sunset.timestamp()})
    # Restore the real schedule-aware resolver hidden by the steady fixture.
    engine._get_time_period = type(engine)._get_time_period.__get__(engine)
    samples = []
    for seconds in (-1, 0, 900, 1799, 1800, 1801):
        now = sunset + timedelta(seconds=seconds)
        engine._now = lambda: now
        presence.on_observation(PresenceReading(source="desktop", captured_at=datetime.now(timezone.utc), face_present=True, zone="desk"))
        result = await receive_screen_color(
            ScreenColorReport(r=rgb[0], g=rgb[1], b=rgb[2], foreground_media=True), req,
        )
        assert result["applied"], (seconds, result)
        samples.append(dict(hue.last_for("5")))
    before, start, middle, near_end, end, after = samples
    assert (before["ct"], before["bri"]) == (start["ct"], start["bri"])
    assert start["ct"] < middle["ct"] < end["ct"]
    assert start["bri"] > middle["bri"] > end["bri"]
    assert abs(near_end["ct"] - end["ct"]) <= 1
    assert abs(near_end["bri"] - end["bri"]) <= 1
    assert end == after

@pytest.mark.asyncio
@pytest.mark.parametrize("light", ["2", "5"])
async def test_evening_desk_single_target_and_interruption_370(desk_fill_rig, light):
    req, engine, sync, presence, hue = desk_fill_rig
    engine._get_time_period = lambda now=None: "evening"
    sync._targets = [light]
    report = ScreenColorReport(r=10, g=255, b=20, foreground_media=True)
    assert (await receive_screen_color(report, req))["applied"]
    target = dict(hue.last_for(light))
    assert "ct" in target and "sat" not in target
    interruption = report.model_copy(update={"foreground_media": False})
    result = await receive_screen_color(interruption, req)
    assert result["reason"] == "watching_foreground_not_media"
    assert hue.last_for(light) == target
    assert sync.held_owned_light_ids() == {light}
    assert sync.fresh_authoritative_state(light) == {k: v for k, v in target.items() if k != "transitiontime"}
    assert (await receive_screen_color(report.model_copy(update={"r": 245, "g": 245, "b": 245, "foreground_media": False}), req))["applied"]
    assert hue.last_for(light) == target


@pytest.mark.asyncio
@pytest.mark.parametrize("context", ["missing", "stale", "bed", "night", "late_night"])
async def test_evening_neutral_does_not_replace_cinematic_context_370(desk_fill_rig, context):
    req, engine, sync, presence, hue = desk_fill_rig
    engine._mode_source = "process"
    engine._mode_source_key = "process:desktop"
    engine._last_mode_source_report_at["process:desktop"] = datetime.now(timezone.utc)
    engine._get_time_period = lambda now=None: context if context in {"night", "late_night"} else "evening"
    if context == "missing":
        presence.invalidate_source("desktop")
    elif context in {"stale", "bed"}:
        presence.invalidate_source("desktop")
        presence.on_observation(PresenceReading(source="desktop", captured_at=datetime.now(timezone.utc) - timedelta(seconds=20 if context == "stale" else 0), face_present=True, zone="bed" if context == "bed" else "desk"))
    await receive_screen_color(ScreenColorReport(r=10, g=255, b=20, foreground_media=True), req)
    assert "hue" in hue.last_for("2") and "ct" not in hue.last_for("2")

@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["missing", "latitude_aba", "unchanged"])
@pytest.mark.parametrize("rgb", [(0, 0, 0), (255, 255, 255), (20, 255, 40)])
@pytest.mark.parametrize("light", ["2", "5"])
async def test_evening_neutral_final_bridge_receipt_370(desk_fill_rig, change, monkeypatch, rgb, light):
    await test_diffuse_fill_at_final_hue_acceptance(desk_fill_rig, change, monkeypatch, rgb, period="evening", light=light)


@pytest.mark.asyncio
@pytest.mark.parametrize("prior_hold", [True, False])
async def test_fallback_lamps_do_not_inherit_another_sources_video_on_pause(monkeypatch, prior_hold):
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    now = datetime.now(timezone.utc)

    class Wall(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(screen_sync_module, "datetime", Wall)
    desktop = _make_request(_owned_watching_engine("desktop"), sync)
    laptop = _make_request(_owned_watching_engine("latitude"), sync)

    async def frame(source, media=True):
        return await receive_screen_color(
            ScreenColorReport(r=255, g=180, b=80, source=source, foreground_media=media),
            laptop if source == "laptop" else desktop,
        )

    if prior_hold:
        assert (await frame("desktop"))["applied"]
        await frame("desktop", False)
        assert sync.held_owned_light_ids() == {"2", "5"}
    assert (await frame("laptop"))["applied"]
    assert sync.last_source == "laptop"
    acknowledged = sync.last_color_at
    hue.calls.clear()
    for _ in range(11):
        now += timedelta(seconds=2)
        assert not (await frame("desktop", False))["applied"]
        assert not sync.held_owned_light_ids()
    assert sync.last_color_at == acknowledged
    assert not sync.fresh_owned_light_ids() and not hue.calls
    assert (await frame("desktop"))["applied"]
    for _ in range(11):
        now += timedelta(seconds=2)
        await frame("desktop", False)
        assert sync.held_owned_light_ids() == {"2", "5"}
