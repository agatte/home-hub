"""
AwayManager (D2/D6, GH#107) — leave/arrive behaviors, idempotency,
persistence restore, TTS quiet-hours gating, and the new engine hooks
(arm_away_suppression / reapply_current_mode).
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services import occupancy_persistence
from backend.services.away_manager import (
    AWAY_CONFIG_KEY,
    AWAY_STATE_KEY,
    LEAVE_FADE_TRANSITIONTIME,
    AwayManager,
    HomeReconciliationIndeterminate,
    HomeReconciliationRejected,
    OccupancyTransitionError,
)
from backend.services.presence_fusion import (
    STRONG_PRESENCE_FRESHNESS_S,
    PresenceFusion,
    PresenceReading,
)

pytestmark = pytest.mark.asyncio


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

class FakeEngine:
    """Just the surface AwayManager touches."""

    def __init__(self, *, mode="working", dnd=False, period="evening"):
        self._external_off_detected = False
        self._away_hold = False
        self._host_return_hold = False
        self._mode = mode
        self._dnd = dnd
        self._period = period
        self.signal_presence = AsyncMock(side_effect=self._clear)
        self.reapply_current_mode = AsyncMock()
        self.prepare_home_occupancy_transition = AsyncMock()
        self.armed_by: list[str] = []

    async def _clear(self, source):
        if self._host_return_hold:
            return
        self._external_off_detected = False
        self._away_hold = False

    @property
    def host_return_hold_active(self):
        return self._host_return_hold

    def arm_host_return_suppression(self, source: str) -> None:
        self._host_return_hold = True
        self._external_off_detected = True
        self._away_hold = True

    async def complete_host_return(self, source: str, *, release_away: bool):
        self._host_return_hold = False
        if release_away:
            self._external_off_detected = False
            self._away_hold = False

    def arm_away_suppression(self, source: str) -> None:
        self._external_off_detected = True
        self._away_hold = True
        self.armed_by.append(source)

    @property
    def current_mode(self) -> str:
        return self._mode

    def is_dnd_active(self) -> bool:
        return self._dnd

    def _get_time_period(self) -> str:
        return self._period


class FakeSettings:
    """In-memory save_setting/load_setting pair."""

    def __init__(self, initial=None):
        self.store = dict(initial or {})

    async def save(self, key, value):
        self.store[key] = value

    async def load(self, key):
        return self.store.get(key)


def _make_manager(
    *,
    engine=None,
    settings=None,
    sonos_state="STOPPED",
    sonos_connected=True,
    hue_connected=True,
    vibe_router=None,
    presence=None,
):
    engine = engine or FakeEngine()
    settings = settings or FakeSettings()

    hue = MagicMock()
    hue.connected = hue_connected
    hue.breaker_open = False
    hue.known_light_ids = set()
    hue._transition_boundary = None
    hue.get_all_lights = AsyncMock(return_value=[{"light_id": "1"}])
    hue.set_light = AsyncMock(return_value=True)

    sonos = MagicMock()
    sonos.connected = sonos_connected
    sonos.get_status = AsyncMock(return_value={"state": sonos_state})
    sonos.pause = AsyncMock(return_value=True)

    tts = MagicMock()
    tts.speak = AsyncMock(return_value=True)

    notifier = MagicMock()
    notifier.emit_alert = AsyncMock(return_value=True)

    mgr = AwayManager(
        engine=engine,
        hue_getter=lambda: hue,
        sonos_getter=lambda: sonos,
        tts_getter=lambda: tts,
        notifier_getter=lambda: notifier,
        save_setting=settings.save,
        load_setting=settings.load,
        vibe_router_getter=lambda: vibe_router,
        presence_getter=lambda: presence,
    )
    return mgr, engine, settings, hue, sonos, tts, notifier


# ---------------------------------------------------------------------------
# Leave
# ---------------------------------------------------------------------------

class TestLeave:
    async def test_leave_arms_suppression_before_lights_off(self):
        mgr, engine, settings, hue, sonos, tts, notifier = _make_manager()

        result = await mgr.handle_event("leave", "ios_shortcut")

        assert result == {"status": "ok", "away": True, "changed": True}
        assert mgr.away is True
        assert engine._external_off_detected is True
        assert engine.armed_by == ["geofence:ios_shortcut"]
        hue.set_light.assert_awaited_once_with(
            "1", {"on": False, "transitiontime": LEAVE_FADE_TRANSITIONTIME}
        )

    async def test_leave_pauses_sonos_only_when_playing(self):
        mgr, *_, sonos, _tts, _n = _make_manager(sonos_state="PLAYING")
        await mgr.handle_event("leave", "ios_shortcut")
        sonos.pause.assert_awaited_once()

        mgr2, *_, sonos2, _tts2, _n2 = _make_manager(sonos_state="PAUSED_PLAYBACK")
        await mgr2.handle_event("leave", "ios_shortcut")
        sonos2.pause.assert_not_awaited()

    async def test_leave_emits_exactly_one_notification(self):
        mgr, *_, notifier = _make_manager()
        await mgr.handle_event("leave", "ios_shortcut")
        notifier.emit_alert.assert_awaited_once()
        kwargs = notifier.emit_alert.await_args.kwargs
        assert kwargs["kind"] == "away"
        assert kwargs["force"] is False

    @pytest.mark.parametrize("enabled,lights_ok", [(True, True), (True, False), (False, True)])
    async def test_leave_notice_only_claims_confirmed_actions(self, enabled, lights_ok):
        mgr, _, settings, hue, sonos, _, notifier = _make_manager(sonos_state="PLAYING")
        settings.store[AWAY_CONFIG_KEY] = {"pause_music_on_leave": enabled}
        hue.set_light.return_value = lights_ok

        notice_before_pause = []

        async def pause():
            notice_before_pause.append(notifier.emit_alert.await_count)
            return False

        sonos.pause.side_effect = pause
        try:
            await mgr.handle_event("leave", "test")
            notifier.emit_alert.assert_awaited_once()
            body = notifier.emit_alert.await_args.kwargs["body"]
            assert "music paused" not in body.lower()
            assert ("Lights off." in body) is lights_ok
            assert ("Some lights may still be on." in body) is not lights_ok
            assert notice_before_pause == ([1] if enabled else [])
        finally:
            await mgr.close()

    async def test_leave_persists_state(self):
        mgr, _engine, settings, *_ = _make_manager()
        await mgr.handle_event("leave", "ios_shortcut")
        saved = settings.store[AWAY_STATE_KEY]
        assert saved["away"] is True
        assert saved["since_utc"] is not None

    async def test_duplicate_leave_is_noop(self):
        mgr, _engine, _settings, hue, sonos, _tts, notifier = _make_manager()
        await mgr.handle_event("leave", "ios_shortcut")
        result = await mgr.handle_event("leave", "ios_shortcut")
        assert result["changed"] is False
        # Actuation happened exactly once.
        hue.set_light.assert_awaited_once()
        notifier.emit_alert.assert_awaited_once()

    async def test_sonos_failure_does_not_abort_lights_off(self):
        mgr, _engine, _settings, hue, sonos, *_ = _make_manager(sonos_state="PLAYING")
        sonos.pause.side_effect = RuntimeError("boom")
        await mgr.handle_event("leave", "ios_shortcut")
        hue.set_light.assert_awaited_once()
        assert mgr.away is True


# ---------------------------------------------------------------------------
# Arrive
# ---------------------------------------------------------------------------

class TestArrive:
    async def test_arrive_releases_suppression_and_reapplies(self):
        mgr, engine, *_ = _make_manager()
        await mgr.handle_event("leave", "ios_shortcut")
        assert engine._external_off_detected is True

        result = await mgr.handle_event("arrive", "ios_shortcut")

        assert result == {"status": "ok", "away": False, "changed": True}
        assert mgr.away is False
        assert engine._external_off_detected is False
        engine.signal_presence.assert_awaited_with("geofence:ios_shortcut")
        engine.reapply_current_mode.assert_awaited_once_with(force_resend=True)

    async def test_arrive_prepares_awake_lifecycle_before_persisting_home(self):
        mgr, engine, _settings, *_ = _make_manager()
        await mgr.handle_event("leave", "ios_shortcut")
        original_save = mgr._save_setting

        async def ordered_save(key, value):
            if key == AWAY_STATE_KEY and value.get("away") is False:
                assert engine.prepare_home_occupancy_transition.await_count == 1
            await original_save(key, value)

        mgr._save_setting = ordered_save
        await mgr.handle_event("arrive", "ios_shortcut")

        engine.prepare_home_occupancy_transition.assert_awaited_once_with(
            "ios_shortcut"
        )

    async def test_arrive_speaks_welcome_when_allowed(self):
        mgr, _engine, _settings, _hue, _sonos, tts, _n = _make_manager()
        await mgr.handle_event("leave", "ios_shortcut")
        await mgr.handle_event("arrive", "ios_shortcut")
        tts.speak.assert_awaited_once_with("Welcome home.")

    @pytest.mark.parametrize(
        "engine_kwargs",
        [
            {"dnd": True},
            {"mode": "sleeping"},
            {"period": "late_night"},
        ],
    )
    async def test_arrive_tts_suppressed(self, engine_kwargs):
        engine = FakeEngine(**engine_kwargs)
        mgr, _e, _settings, _hue, _sonos, tts, _n = _make_manager(engine=engine)
        await mgr.handle_event("leave", "ios_shortcut")
        await mgr.handle_event("arrive", "ios_shortcut")
        tts.speak.assert_not_awaited()

    async def test_arrival_never_claims_a_failed_refresh_or_rejected_vibe(self):
        router = MagicMock()
        router.apply_pending_arrival = AsyncMock(return_value={"status": "not_applied", "applied": False})
        mgr, engine, *_, notifier = _make_manager(vibe_router=router)
        engine.reapply_current_mode.side_effect = RuntimeError("offline")
        await mgr.handle_event("leave", "test")
        await mgr.handle_event("arrive", "test")
        body = notifier.emit_alert.await_args.kwargs["body"].lower()
        assert "lighting refresh failed" in body and "staged vibe not applied" in body
        assert "lighting restored" not in body and "staged vibe applied" not in body

    async def test_arrive_applies_pending_vibe_once(self):
        vibe_router = MagicMock()
        vibe_router.apply_pending_arrival = AsyncMock(
            return_value={"status": "ok", "plan": {"mode": "social"}}
        )
        mgr, _engine, _settings, _hue, _sonos, _tts, notifier = _make_manager(
            vibe_router=vibe_router,
        )
        await mgr.handle_event("leave", "ios_shortcut")
        notifier.emit_alert.reset_mock()

        await mgr.handle_event("arrive", "ios_shortcut")

        vibe_router.apply_pending_arrival.assert_awaited_once_with(
            source="arrival:ios_shortcut",
        )
        body = notifier.emit_alert.await_args.kwargs["body"]
        assert "staged vibe applied" in body
    async def test_duplicate_arrive_while_home_does_not_release_soft_suppression(self):
        """Region jitter is not permission to fight intentional darkness."""
        mgr, engine, *_ = _make_manager()
        engine._external_off_detected = True  # soft Hue-app all-off latch

        result = await mgr.handle_event("arrive", "ios_shortcut")

        assert result == {"status": "ok", "away": False, "changed": False}
        assert engine._external_off_detected is True
        engine.signal_presence.assert_not_awaited()
        engine.reapply_current_mode.assert_not_awaited()

    async def test_unknown_event_rejected(self):
        mgr, *_ = _make_manager()
        result = await mgr.handle_event("hover", "ios_shortcut")
        assert result["status"] == "error"


# ---------------------------------------------------------------------------
# Persistence restore
# ---------------------------------------------------------------------------

class TestRestore:
    async def test_load_state_rearms_suppression_when_away(self):
        since = datetime.now(timezone.utc).isoformat()
        settings = FakeSettings({
            AWAY_STATE_KEY: {"away": True, "since_utc": since, "source": "x"},
        })
        mgr, engine, *_ = _make_manager(settings=settings)

        await mgr.load_state()

        assert mgr.away is True
        assert engine._external_off_detected is True
        assert engine.armed_by == ["away_manager:restore"]

    async def test_load_state_noop_when_home(self):
        mgr, engine, *_ = _make_manager()
        await mgr.load_state()
        assert mgr.away is False
        assert engine._external_off_detected is False


# ---------------------------------------------------------------------------
# Explicit Auto reacquisition
# ---------------------------------------------------------------------------


class TestAutoReacquisition:
    @staticmethod
    def _strong_desktop() -> PresenceReading:
        return PresenceReading(
            source="desktop",
            captured_at=datetime.now(timezone.utc),
            face_present=True,
            face_confidence=0.8,
            detection_source="face",
            zone="desk",
        )

    async def test_auto_with_fresh_presence_releases_soft_latch_and_reapplies(self):
        presence = PresenceFusion()
        presence.on_observation(self._strong_desktop())
        mgr, engine, *_ = _make_manager(presence=presence)
        engine._external_off_detected = True

        result = await mgr.reacquire_home_after_auto(source="api:test")

        assert result == {
            "released": True, "reapplied": True, "reason": "released",
        }
        assert engine._external_off_detected is False
        engine.signal_presence.assert_awaited_once_with("auto:api:test")
        engine.reapply_current_mode.assert_awaited_once_with(force_resend=True)

    async def test_auto_without_presence_keeps_soft_latch_dark(self):
        mgr, engine, *_ = _make_manager(presence=PresenceFusion())
        engine._external_off_detected = True

        result = await mgr.reacquire_home_after_auto(source="api:test")

        assert result["released"] is False
        assert result["reason"] == "no_strong_trusted_presence"
        assert engine._external_off_detected is True
        engine.signal_presence.assert_not_awaited()
        engine.reapply_current_mode.assert_not_awaited()

    @pytest.mark.parametrize("blocker", ["dnd", "sleeping", "manual", "hard_hold"])
    async def test_auto_preserves_protected_authority(self, blocker):
        engine = FakeEngine(
            mode="sleeping" if blocker == "sleeping" else "idle",
            dnd=blocker == "dnd",
        )
        if blocker == "manual":
            engine.manual_override = True
        if blocker == "hard_hold":
            engine._away_hold = True
        presence = PresenceFusion()
        presence.on_observation(self._strong_desktop())
        mgr, _engine, *_ = _make_manager(engine=engine, presence=presence)
        engine._external_off_detected = True

        result = await mgr.reacquire_home_after_auto(source="api:test")

        expected = {
            "dnd": "dnd",
            "sleeping": "sleeping",
            "manual": "manual_override",
            "hard_hold": "hard_away_hold",
        }[blocker]
        assert result["released"] is False
        assert result["reason"] == expected
        assert engine._external_off_detected is True
        engine.signal_presence.assert_not_awaited()
        engine.reapply_current_mode.assert_not_awaited()

    async def test_auto_cannot_release_real_away(self):
        presence = PresenceFusion()
        mgr, engine, settings, *_ = _make_manager(presence=presence)
        await mgr.handle_event("leave", "ios_shortcut")
        presence.on_observation(self._strong_desktop())

        result = await mgr.reacquire_home_after_auto(source="api:test")

        assert result["released"] is False
        assert result["reason"] == "away"
        assert mgr.away is True
        assert settings.store[AWAY_STATE_KEY]["away"] is True
        assert engine._away_hold is True

    async def test_auto_already_clear_is_writer_free(self):
        presence = PresenceFusion()
        presence.on_observation(self._strong_desktop())
        mgr, engine, *_ = _make_manager(presence=presence)

        result = await mgr.reacquire_home_after_auto(source="api:test")

        assert result["released"] is False
        assert result["reason"] == "already_clear"
        engine.signal_presence.assert_not_awaited()
        engine.reapply_current_mode.assert_not_awaited()


# ---------------------------------------------------------------------------
# Physical occupancy reconciliation
# ---------------------------------------------------------------------------


class TestPhysicalOccupancyReconciliation:
    @staticmethod
    def _desktop_reading(at: datetime, *, present: bool = True) -> PresenceReading:
        return PresenceReading(
            source="desktop",
            captured_at=at,
            face_present=present,
            face_confidence=0.8 if present else 0.0,
            detection_source="face",
            zone="desk" if present else None,
        )

    async def test_post_leave_strong_presence_establishes_persisted_home(self):
        presence = PresenceFusion()
        mgr, engine, settings, _hue, _sonos, tts, notifier = _make_manager(
            presence=presence,
        )
        await mgr.handle_event("leave", "ios_shortcut")
        leave_at = mgr._since
        assert leave_at is not None

        reading = self._desktop_reading(leave_at + timedelta(seconds=1))
        presence.on_observation(reading)
        result = await mgr.handle_presence_observation(reading)

        assert result["changed"] is True
        assert result["source"] == "camera:desktop"
        assert mgr.away is False
        assert settings.store[AWAY_STATE_KEY] == {
            "away": False,
            "since_utc": None,
            "source": "camera:desktop",
        }
        engine.signal_presence.assert_awaited_with("camera:desktop")
        engine.reapply_current_mode.assert_awaited_once_with(force_resend=True)
        # Physical occupancy correction may be a guest who never arrived; do
        # not run the geofence welcome sequence.
        tts.speak.assert_not_awaited()
        assert notifier.emit_alert.await_count == 1  # LEAVE only

    async def test_home_reacquisition_edge_releases_soft_suppression(self):
        presence = PresenceFusion()
        mgr, engine, *_ = _make_manager(presence=presence)
        now = datetime.now(timezone.utc)
        absent = self._desktop_reading(now - timedelta(seconds=2), present=False)
        returned = self._desktop_reading(now)
        presence.on_observation(absent)
        engine._external_off_detected = True
        presence.on_observation(returned)

        result = await mgr.handle_presence_observation(returned)

        assert result["reason"] == "physical_reacquisition"
        assert result["suppression_released"] is True
        assert result["output_reapplied"] is True
        assert engine._external_off_detected is False
        engine.signal_presence.assert_awaited_once_with("camera:desktop")
        engine.reapply_current_mode.assert_awaited_once_with(force_resend=True)

    async def test_steady_presence_does_not_fight_intentional_soft_all_off(self):
        presence = PresenceFusion()
        mgr, engine, *_ = _make_manager(presence=presence)
        now = datetime.now(timezone.utc)
        first = self._desktop_reading(now - timedelta(seconds=2))
        steady = self._desktop_reading(now)
        presence.on_observation(first)
        engine._external_off_detected = True
        presence.on_observation(steady)

        result = await mgr.handle_presence_observation(steady)

        assert result["reason"] == "steady_presence_suppression_held"
        assert engine._external_off_detected is True
        engine.signal_presence.assert_not_awaited()
        engine.reapply_current_mode.assert_not_awaited()

    async def test_first_positive_after_fusion_start_does_not_invent_return_edge(self):
        presence = PresenceFusion()
        mgr, engine, *_ = _make_manager(presence=presence)
        reading = self._desktop_reading(datetime.now(timezone.utc))
        engine._external_off_detected = True
        presence.on_observation(reading)

        result = await mgr.handle_presence_observation(reading)

        assert result["reason"] == "steady_presence_suppression_held"
        assert engine._external_off_detected is True
        engine.reapply_current_mode.assert_not_awaited()

    async def test_weak_then_strong_home_presence_does_not_relight_soft_all_off(self):
        presence = PresenceFusion()
        mgr, engine, *_ = _make_manager(presence=presence)
        now = datetime.now(timezone.utc)
        weak = PresenceReading(
            source="latitude",
            captured_at=now - timedelta(seconds=1),
            face_present=True,
            face_confidence=0.30,
            detection_source="face",
            zone=None,
        )
        strong = PresenceReading(
            source="latitude",
            captured_at=now,
            face_present=True,
            face_confidence=0.85,
            detection_source="face",
            zone="couch",
        )
        presence.on_observation(weak)
        engine._external_off_detected = True
        presence.on_observation(strong)

        result = await mgr.handle_presence_observation(strong)

        assert result["reason"] == "steady_presence_suppression_held"
        assert engine._external_off_detected is True
        engine.signal_presence.assert_not_awaited()
        engine.reapply_current_mode.assert_not_awaited()

    async def test_stale_absence_marker_cannot_relight_soft_all_off(self):
        presence = PresenceFusion()
        mgr, engine, *_ = _make_manager(presence=presence)
        now = datetime.now(timezone.utc)
        absent = self._desktop_reading(now, present=False)
        presence.on_observation(absent)
        presence._last_global_absence_observed_at = now - timedelta(
            seconds=STRONG_PRESENCE_FRESHNESS_S + 1,
        )
        engine._external_off_detected = True

        returned = self._desktop_reading(now)
        presence.on_observation(returned)
        result = await mgr.handle_presence_observation(returned)

        assert result["reason"] == "steady_presence_suppression_held"
        assert engine._external_off_detected is True
        engine.signal_presence.assert_not_awaited()
        engine.reapply_current_mode.assert_not_awaited()

    async def test_pre_leave_strong_presence_cannot_reverse_departure(self):
        presence = PresenceFusion()
        mgr, engine, settings, *_ = _make_manager(presence=presence)
        await mgr.handle_event("leave", "ios_shortcut")
        leave_at = mgr._since
        assert leave_at is not None

        reading = self._desktop_reading(leave_at - timedelta(seconds=1))
        presence.on_observation(reading)
        result = await mgr.handle_presence_observation(reading)

        assert result["changed"] is False
        assert result["reason"] == "pre_leave_presence"
        assert mgr.away is True
        assert settings.store[AWAY_STATE_KEY]["away"] is True
        assert engine._away_hold is True

    async def test_weak_camera_reading_has_no_occupancy_authority(self):
        presence = PresenceFusion()
        mgr, engine, settings, *_ = _make_manager(presence=presence)
        await mgr.handle_event("leave", "ios_shortcut")
        leave_at = mgr._since
        assert leave_at is not None

        reading = PresenceReading(
            source="latitude",
            captured_at=leave_at + timedelta(seconds=1),
            face_present=True,
            face_confidence=0.30,
            detection_source="face",
            zone=None,
        )
        presence.on_observation(reading)
        result = await mgr.handle_presence_observation(reading)

        assert result["changed"] is False
        assert result["reason"] == "no_strong_trusted_presence"
        assert mgr.away is True
        assert settings.store[AWAY_STATE_KEY]["away"] is True
        assert engine._away_hold is True

    async def test_physical_home_survives_restart_and_next_leave_is_not_duplicate(self):
        presence = PresenceFusion()
        mgr, _engine, settings, *_ = _make_manager(presence=presence)
        await mgr.handle_event("leave", "ios_shortcut")
        leave_at = mgr._since
        assert leave_at is not None
        reading = self._desktop_reading(leave_at + timedelta(seconds=1))
        presence.on_observation(reading)
        await mgr.handle_presence_observation(reading)

        mgr2, engine2, _settings2, *_ = _make_manager(
            settings=settings, presence=presence,
        )
        await mgr2.load_state()
        assert mgr2.away is False
        assert engine2._away_hold is False

        result = await mgr2.handle_event("leave", "ios_shortcut:later")
        assert result == {"status": "ok", "away": True, "changed": True}
        assert settings.store[AWAY_STATE_KEY]["away"] is True

    async def test_host_return_hold_defers_physical_presence(self):
        presence = PresenceFusion()
        mgr, engine, settings, *_ = _make_manager(presence=presence)
        await mgr.handle_event("leave", "travel:kiosk")
        engine.arm_host_return_suppression("host:returning-home")
        leave_at = mgr._since
        assert leave_at is not None
        reading = self._desktop_reading(leave_at + timedelta(seconds=1))
        presence.on_observation(reading)

        result = await mgr.handle_presence_observation(reading)

        assert result["status"] == "deferred_returning_home"
        assert mgr.away is True
        assert settings.store[AWAY_STATE_KEY]["away"] is True
        assert engine._host_return_hold is True

    async def test_home_persistence_failure_keeps_away_suppression(self):
        presence = PresenceFusion()
        mgr, engine, settings, *_ = _make_manager(presence=presence)
        await mgr.handle_event("leave", "ios_shortcut")
        original_save = settings.save

        async def fail_home(key, value):
            if value.get("away") is False:
                raise RuntimeError("sqlite unavailable")
            await original_save(key, value)

        mgr._save_setting = fail_home
        leave_at = mgr._since
        assert leave_at is not None
        reading = self._desktop_reading(leave_at + timedelta(seconds=1))
        presence.on_observation(reading)

        with pytest.raises(OccupancyTransitionError):
            await mgr.handle_presence_observation(reading)

        assert mgr.away is True
        assert engine._away_hold is True
        assert settings.store[AWAY_STATE_KEY]["away"] is True

    async def test_leave_persistence_failure_does_not_publish_runtime_away(self):
        mgr, engine, settings, *_ = _make_manager()

        async def fail_away(key, value):
            raise RuntimeError("sqlite unavailable")

        mgr._save_setting = fail_away
        with pytest.raises(OccupancyTransitionError):
            await mgr.handle_event("leave", "ios_shortcut")

        assert mgr.away is False
        assert engine._away_hold is False
        assert AWAY_STATE_KEY not in settings.store


async def test_legacy_occupancy_imports_preserve_identity():
    assert AWAY_STATE_KEY is occupancy_persistence.AWAY_STATE_KEY
    assert OccupancyTransitionError is occupancy_persistence.OccupancyTransitionError
    assert issubclass(OccupancyTransitionError, RuntimeError)


@pytest.mark.parametrize("leaving", [True, False], ids=["leave", "physical-home"])
@pytest.mark.parametrize("legacy_id", [None, "previous-return"], ids=["untagged", "tagged"])
@pytest.mark.parametrize(
    "outcome", ["saved", "pre-commit-error", "matching", "mismatched", "unreadable"],
)
async def test_ordinary_occupancy_persistence(leaving, legacy_id, outcome, caplog):
    class WriteError(OccupancyTransitionError):
        pass

    now = datetime.now(timezone.utc)
    prior = {
        "away": not leaving,
        "since_utc": None if leaving else (now - timedelta(seconds=2)).isoformat(),
        "source": "previous-event",
    }
    if legacy_id is not None:
        prior["home_reconciliation_id"] = legacy_id
    presence = PresenceFusion()
    settings = FakeSettings({AWAY_STATE_KEY: prior})
    mgr, engine, _, hue, sonos, tts, notifier = _make_manager(
        settings=settings, presence=presence, sonos_state="PLAYING",
    )
    await mgr.load_state()

    events = []
    write_error = WriteError("save failed")
    read_error = OSError("read failed")
    source = "ios_shortcut" if leaving else "camera:desktop"
    transition = f"{'AWAY' if leaving else 'HOME'} ({source})"
    expected = {"away": leaving, "since_utc": None, "source": source}
    if leaving and legacy_id is not None:
        expected["home_reconciliation_id"] = legacy_id
    mismatched = {}

    def assert_original_runtime_state():
        assert mgr.away is (not leaving)
        assert engine._away_hold is (not leaving)
        assert engine._external_off_detected is (not leaving)

    async def save(key, payload):
        assert key == AWAY_STATE_KEY
        assert_original_runtime_state()
        events.append("save")
        if leaving:
            assert datetime.fromisoformat(payload["since_utc"]) >= now
            expected["since_utc"] = payload["since_utc"]
        assert payload == expected
        if outcome == "mismatched":
            mismatch = "home_reconciliation_id" if leaving and legacy_id else "source"
            mismatched.update(payload, **{mismatch: "other-event"})
            await settings.save(key, mismatched)
        elif outcome != "pre-commit-error":
            await settings.save(key, payload)
        if outcome != "saved":
            raise write_error

    async def load(key):
        saved = await settings.load(key)
        if key != AWAY_STATE_KEY:
            return saved
        assert_original_runtime_state()
        events.append("read-back")
        if outcome == "unreadable":
            raise read_error
        if outcome == "matching":
            saved = dict(saved, extra_field="ignored")
            if not leaving:
                del saved["since_utc"]  # A missing field compares as None.
        return saved

    def arm(source):
        assert settings.store[AWAY_STATE_KEY] == expected
        assert mgr.away is True
        events.append("arm")
        arm_original(source)

    async def release(source):
        assert settings.store[AWAY_STATE_KEY] == expected
        assert mgr.away is False
        assert engine._away_hold is True
        events.append("release")
        await engine._clear(source)

    async def lights_off(*args):
        assert engine._away_hold is True
        events.append("off")
        return True

    async def relight(**kwargs):
        assert engine._away_hold is False
        assert engine._external_off_detected is False
        events.append("relight")

    mgr._save_setting = save
    mgr._load_setting = load
    persist = AsyncMock(wraps=mgr._persist_occupancy_strict)
    mgr._persist_occupancy_strict = persist
    arm_original = engine.arm_away_suppression
    engine.arm_away_suppression = MagicMock(side_effect=arm)
    engine.prepare_home_occupancy_transition.side_effect = lambda _: events.append("prepare")
    engine.signal_presence.side_effect = release
    engine.reapply_current_mode.side_effect = relight
    hue.set_light.side_effect = lights_off
    sonos.pause.side_effect = lambda: events.append("pause")
    notifier.emit_alert.side_effect = lambda **_: events.append("notify")

    if leaving:
        event = mgr.handle_event("leave", source)
    else:
        reading = TestPhysicalOccupancyReconciliation._desktop_reading(now)
        presence.on_observation(reading)
        event = mgr.handle_presence_observation(reading)

    expected_events = ["save"] if leaving else ["prepare", "save"]
    if outcome != "saved":
        expected_events.append("read-back")
    succeeded = outcome in {"saved", "matching"}
    if succeeded:
        result = await event
        assert result["changed"] is True
        assert result["away"] is leaving
        assert mgr.away is leaving
        assert engine._away_hold is leaving
        assert engine._external_off_detected is leaving
        assert mgr._last_home_reconciliation_id == (legacy_id if leaving else None)
        expected_events.extend(
            ["arm", "off", "notify", "pause"] if leaving else ["release", "relight"]
        )
    else:
        with pytest.raises(OccupancyTransitionError) as failure:
            await event
        assert type(failure.value) is OccupancyTransitionError
        if outcome == "unreadable":
            assert str(failure.value) == (
                f"{transition} persistence failed and read-back was unavailable"
            )
            assert failure.value.__cause__ is read_error
        else:
            assert str(failure.value) == f"{transition} did not commit durably"
            assert failure.value.__cause__ is write_error
        assert_original_runtime_state()
        assert mgr._last_home_reconciliation_id == legacy_id

    expected_stored = {"pre-commit-error": prior, "mismatched": mismatched}.get(outcome, expected)
    assert settings.store[AWAY_STATE_KEY] == expected_stored
    persist.assert_awaited_once_with(expected, transition=transition)
    assert events == expected_events
    tts.speak.assert_not_awaited()

    records = [
        record for record in caplog.records
        if record.name == "home_hub.away" and record.levelno >= logging.WARNING
    ]
    expected_logs = [] if outcome == "saved" else [
        (logging.ERROR, f"{transition} persistence raised: save failed"),
    ]
    if outcome == "matching":
        expected_logs.append(
            (logging.WARNING, f"{transition} committed despite a write-path exception")
        )
    assert [(record.levelno, record.getMessage()) for record in records] == expected_logs
    if records:
        assert records[0].exc_info[1] is write_error


# ---------------------------------------------------------------------------
# Strict Latitude Return Home reconciliation
# ---------------------------------------------------------------------------

class TestHomeReconciliation:
    async def test_prepare_holds_suppression_until_activation(self):
        mgr, engine, settings, *_ = _make_manager()
        await mgr.handle_event("leave", "travel:kiosk")
        engine.arm_host_return_suppression("host:returning-home")
        prepared = await mgr.reconcile_home(
            source="return_home:hostctl", reconciliation_id="return-1"
        )
        assert prepared["committed"] is True
        assert settings.store[AWAY_STATE_KEY]["away"] is False
        assert engine._external_off_detected is True
        assert engine._host_return_hold is True
        activated = await mgr.activate_home_reconciliation(
            source="return_home:hostctl", reconciliation_id="return-1"
        )
        assert activated["activated"] is True
        assert activated["effects_required"] is True
        assert engine._external_off_detected is False
        assert engine._host_return_hold is False

    async def test_prepare_awake_failure_keeps_return_home_indeterminate(self):
        mgr, engine, settings, *_ = _make_manager()
        await mgr.handle_event("leave", "travel:kiosk")
        engine.arm_host_return_suppression("host:returning-home")
        engine.prepare_home_occupancy_transition.side_effect = RuntimeError(
            "override state unavailable"
        )

        with pytest.raises(HomeReconciliationIndeterminate):
            await mgr.reconcile_home(
                source="return_home:hostctl", reconciliation_id="return-awake-fail"
            )

        assert mgr.away is True
        assert settings.store[AWAY_STATE_KEY]["away"] is True
        assert engine._host_return_hold is True

    async def test_same_id_retry_after_newer_leave_is_superseded(self):
        mgr, engine, settings, *_ = _make_manager()
        await mgr.handle_event("leave", "travel:kiosk")
        engine.arm_host_return_suppression("host:returning-home")
        await mgr.reconcile_home(
            source="return_home:hostctl", reconciliation_id="return-race"
        )
        await mgr.handle_event("leave", "ios_shortcut:newer-leave")
        retry = await mgr.reconcile_home(
            source="return_home:hostctl", reconciliation_id="return-race"
        )
        assert retry["superseded_by_away"] is True
        assert settings.store[AWAY_STATE_KEY]["away"] is True
        activated = await mgr.activate_home_reconciliation(
            source="return_home:hostctl", reconciliation_id="return-race"
        )
        assert activated["away"] is True
        assert engine._away_hold is True
        assert engine._host_return_hold is False

    async def test_host_hold_defers_geofence_arrive(self):
        mgr, engine, settings, *_ = _make_manager()
        await mgr.handle_event("leave", "travel:kiosk")
        engine.arm_host_return_suppression("host:returning-home")
        result = await mgr.handle_event("arrive", "ios_shortcut")
        assert result["status"] == "deferred_returning_home"
        assert mgr.away is True
        assert settings.store[AWAY_STATE_KEY]["away"] is True
        assert engine._host_return_hold is True

    async def test_write_exception_with_matching_readback_is_prepared(self):
        mgr, engine, settings, *_ = _make_manager()
        await mgr.handle_event("leave", "travel:kiosk")
        engine.arm_host_return_suppression("host:returning-home")
        original_save = settings.save
        async def commit_then_raise(key, value):
            await original_save(key, value)
            if value.get("away") is False:
                raise RuntimeError("connection lost after commit")
        mgr._save_setting = commit_then_raise
        result = await mgr.reconcile_home(
            source="return_home:hostctl", reconciliation_id="return-lost"
        )
        assert result["committed"] is True
        assert engine._host_return_hold is True
        assert engine._external_off_detected is True

    async def test_persistence_failure_is_definitive(self):
        mgr, engine, settings, *_ = _make_manager()
        await mgr.handle_event("leave", "travel:kiosk")
        original_save = settings.save
        async def fail_home(key, value):
            if value.get("away") is False:
                raise RuntimeError("sqlite commit failed")
            await original_save(key, value)
        mgr._save_setting = fail_home
        with pytest.raises(HomeReconciliationRejected):
            await mgr.reconcile_home(
                source="return_home:hostctl", reconciliation_id="return-fail"
            )
        assert mgr.away is True
        assert engine._away_hold is True

    async def test_slow_arrival_effect_is_cancelled_by_newer_leave(self):
        vibe = MagicMock()
        vibe.apply_pending_arrival = AsyncMock(return_value=True)
        mgr, engine, _settings, _hue, _sonos, tts, _notifier = _make_manager(
            vibe_router=vibe,
        )
        started = asyncio.Event()
        release = asyncio.Event()
        async def slow_reapply(*args, **kwargs):
            started.set()
            await release.wait()
        engine.reapply_current_mode = AsyncMock(side_effect=slow_reapply)
        effects = asyncio.create_task(
            mgr.run_arrival_effects(source="return_home:hostctl", away_minutes=1)
        )
        await started.wait()
        leave = asyncio.create_task(mgr.handle_event("leave", "ios_shortcut:newer"))
        result = await asyncio.wait_for(leave, timeout=1)
        assert result["away"] is True
        await effects
        vibe.apply_pending_arrival.assert_not_awaited()
        tts.speak.assert_not_awaited()
        release.set()


# ---------------------------------------------------------------------------
# Real engine hooks
# ---------------------------------------------------------------------------

class TestEngineHooks:
    @pytest.fixture
    def engine(self):
        from backend.services.automation_engine import AutomationEngine
        hue = MagicMock()
        hue.connected = True
        hue_v2 = MagicMock()
        ws = MagicMock()
        ws.broadcast = AsyncMock()
        return AutomationEngine(hue=hue, hue_v2=hue_v2, ws_manager=ws)

    async def test_arm_away_suppression_idempotent_and_cleared_by_presence(
        self, engine,
    ):
        assert engine._external_off_detected is False
        engine.arm_away_suppression("geofence:test")
        assert engine._external_off_detected is True
        assert engine._away_hold is True
        engine.arm_away_suppression("geofence:test")  # idempotent
        assert engine._external_off_detected is True

        await engine.signal_presence("geofence:test")
        assert engine._external_off_detected is False
        assert engine._away_hold is False

    async def test_host_return_hold_ignores_generic_presence_until_host_release(self, engine):
        engine.arm_host_return_suppression("host:returning-home")
        await engine.signal_presence("camera:latitude")
        assert engine.host_return_hold_active is True
        assert engine._external_off_detected is True
        assert engine._away_hold is True

        await engine.complete_host_return("return_home:test", release_away=True)
        assert engine.host_return_hold_active is False
        assert engine._external_off_detected is False
        assert engine._away_hold is False

    async def test_hard_hold_survives_residual_process_reports(self, engine):
        """The leak found live 2026-06-10: post-departure `working`
        heartbeats (foreground process lingers ~10 min) must NOT clear a
        geofence-armed suppression, must NOT actuate lights, and must NOT
        fire mode-change callbacks (music auto-play to an empty apartment).
        """
        engine._apply_mode = AsyncMock()
        callback = AsyncMock()
        engine.register_on_mode_change(callback)

        engine.arm_away_suppression("geofence:test")
        await engine.report_activity("working", source="process")

        assert engine._external_off_detected is True
        assert engine._away_hold is True
        engine._apply_mode.assert_not_awaited()
        callback.assert_not_awaited()

        # The working→idle transition at ~10 min must not re-light either
        # (this is the path that bypassed dedup via force_resend).
        await engine.report_activity("idle", source="process")
        engine._apply_mode.assert_not_awaited()
        callback.assert_not_awaited()
        assert engine._external_off_detected is True

    async def test_soft_suppression_still_cleared_by_activity(self, engine):
        """Hue-app path (_check_external_off) keeps its original
        semantics: a non-idle report clears the flag and resumes
        actuation."""
        engine._apply_mode = AsyncMock()
        engine._external_off_detected = True  # soft — no hold

        await engine.report_activity("working", source="process")

        assert engine._external_off_detected is False
        engine._apply_mode.assert_awaited_once()

    async def test_auto_reacquire_idle_projects_home_general_and_time_based(self, engine):
        presence = PresenceFusion()
        presence.on_observation(PresenceReading(
            source="desktop",
            captured_at=datetime.now(timezone.utc),
            face_present=True,
            face_confidence=0.8,
            detection_source="face",
            zone="desk",
        ))
        mgr, *_ = _make_manager(engine=engine, presence=presence)
        engine._current_mode = "idle"
        engine._external_off_detected = True
        engine._apply_time_based = AsyncMock()

        result = await mgr.reacquire_home_after_auto(source="api:test")

        assert result["released"] is True
        assert result["reapplied"] is True
        assert engine.house_state == "home"
        assert engine.activity == "general"
        engine._apply_time_based.assert_awaited_once()

    async def test_auto_reacquire_preserves_fresh_stronger_semantic_mode(self, engine):
        presence = PresenceFusion()
        presence.on_observation(PresenceReading(
            source="desktop",
            captured_at=datetime.now(timezone.utc),
            face_present=True,
            face_confidence=0.8,
            detection_source="face",
            zone="desk",
        ))
        mgr, *_ = _make_manager(engine=engine, presence=presence)
        engine._current_mode = "working"
        engine._mode_source = "process"
        engine._mode_source_key = "process:desktop"
        engine._external_off_detected = True
        engine._apply_mode = AsyncMock()

        result = await mgr.reacquire_home_after_auto(source="api:test")

        assert result["released"] is True
        assert engine.activity == "working"
        engine._apply_mode.assert_awaited_once_with("working", force_resend=True)

    async def test_arm_invalidates_dedup_cache(self, engine):
        """Camera-walk-in release (geofence missed) must not dedup-skip
        the re-light against pre-departure cached values."""
        engine._last_applied_per_light = {"1": {"on": True, "bri": 200}}
        engine.arm_away_suppression("geofence:test")
        assert engine._last_applied_per_light == {}

    async def test_apply_mode_chokepoint_blocks_all_actuation(self, engine):
        """The 2026-06-10 live leak #2: the transit clear-revert (and any
        other direct _apply_mode caller) re-lit a suppressed apartment.
        _apply_mode itself must no-op while suppressed."""
        engine._apply_state = AsyncMock()
        engine._effect_manager.reconcile = AsyncMock()

        # Underlying Working must not override the hard Away owner.
        engine._current_mode = "working"
        assert engine.effective_mode == "working"
        engine.arm_away_suppression("geofence:test")
        assert engine.effective_mode == "away"
        await engine._apply_mode("working", force_resend=True)
        engine._apply_state.assert_not_awaited()
        engine._effect_manager.reconcile.assert_not_awaited()

        await engine.signal_presence("camera")
        assert engine.effective_mode == "working"
        await engine._apply_mode("working", force_resend=True)
        # An unknown EffectManager tracker takes the serialized release path;
        # it need not pass through the steady-state _apply_state helper.
        engine._effect_manager.reconcile.assert_awaited_once()
        engine._apply_state.assert_not_awaited()

    async def test_transit_apply_gated_while_suppressed(self, engine):
        """Transit/desk-exit triggers are absence-shaped and churn while
        away (observed live: transit cycling ~70s post-LEAVE). The apply
        verb must no-op while suppressed — no bridge writes, no stamps."""
        engine.arm_away_suppression("geofence:test")
        await engine.apply_transit_override(
            {"1": {"on": True, "bri": 55}}, trigger="transit",
        )
        assert engine._transit_light_overrides == {}

    async def test_timeout_clear_override_gated_while_suppressed(self, engine):
        """pr-review block finding 2026-06-10: clear_override's idle branch
        calls _apply_time_based → _apply_state DIRECTLY (not _apply_mode),
        and run_loop fires clear_override(source='timeout_4h') BEFORE the
        external-off continue — a manual override expiring 4h into an away
        window re-lit the empty apartment. _apply_state must be gated too."""
        engine._apply_per_light = AsyncMock()
        engine._apply_uniform = AsyncMock()
        engine._effect_manager.reconcile = AsyncMock()
        await engine.set_manual_override("relax", source="api:test")
        engine._apply_per_light.reset_mock()
        engine._apply_uniform.reset_mock()

        engine.arm_away_suppression("geofence:test")
        engine._current_mode = "idle"  # the normal away state (PC idled)
        await engine.clear_override(source="timeout_4h")

        engine._apply_per_light.assert_not_awaited()
        engine._apply_uniform.assert_not_awaited()
        assert engine._external_off_detected is True
        assert engine._away_hold is True

    async def test_user_override_releases_suppression(self, engine):
        """Explicit user mode pick while away = deliberate remote
        actuation (dog-sitter case) — releases the hold and renders."""
        engine._apply_mode = AsyncMock()
        engine.arm_away_suppression("geofence:test")

        await engine.set_manual_override("social", source="api:1.2.3.4")

        assert engine._external_off_detected is False
        assert engine._away_hold is False
        engine._apply_mode.assert_awaited_once_with("social", force_resend=True)

    async def test_autonomous_override_blocked_while_suppressed(self, engine):
        """Autonomous setters must not pierce the suppression via direct
        set_manual_override calls (run_loop is gated; this guards the
        rest)."""
        engine._apply_mode = AsyncMock()
        engine.arm_away_suppression("geofence:test")

        await engine.set_manual_override("relax", source="ambient_relax")

        assert engine._manual_override is False
        assert engine._external_off_detected is True
        assert engine._away_hold is True
        engine._apply_mode.assert_not_awaited()

    async def test_reapply_current_mode_uses_effective_mode_and_forces(
        self, engine,
    ):
        engine._apply_mode = AsyncMock()
        await engine.set_manual_override("relax", source="api:test")
        engine._apply_mode.reset_mock()

        await engine.reapply_current_mode(force_resend=True)

        engine._apply_mode.assert_awaited_once_with("relax", force_resend=True)


class TestOffConvergence:
    async def test_partial_failure_retries_only_unresolved(self, monkeypatch):
        monkeypatch.setattr("backend.services.away_manager.OFF_RETRY_DELAYS", (0, 0, 0))
        mgr, engine, _, hue, *_ = _make_manager()
        hue.get_all_lights.return_value = [{"light_id": "1"}, {"light_id": "2"}]
        outcomes = iter([True, False, False, True])

        async def write(lid, state):
            assert engine._away_hold and engine._external_off_detected
            assert state == {"on": False, "transitiontime": LEAVE_FADE_TRANSITIONTIME}
            return next(outcomes)

        hue.set_light.side_effect = write
        await mgr.handle_event("leave", "test")
        assert mgr.status()["off_convergence"]["unresolved_ids"] == ["2"]
        assert mgr.status()["off_convergence"]["failed_ids"] == ["2"]
        await mgr._off_task
        assert [c.args[0] for c in hue.set_light.await_args_list] == ["1", "2", "2", "2"]
        status = mgr.status()["off_convergence"]
        assert status["outcome"] == "converged"
        assert status["unresolved_count"] == 0
        assert status["attempts"] == 3
        assert engine._away_hold
        await mgr.close()

    @pytest.mark.parametrize("inventory", [[], None])
    async def test_unknown_inventory_exhausts_without_success(self, monkeypatch, inventory):
        monkeypatch.setattr("backend.services.away_manager.OFF_RETRY_DELAYS", (0, 0))
        mgr, engine, _, hue, *_ = _make_manager()
        if inventory is None:
            hue.connected = False
        else:
            hue.get_all_lights.return_value = inventory
        await mgr.handle_event("leave", "test")
        await mgr._off_task
        status = mgr.status()["off_convergence"]
        assert status["outcome"] == "exhausted"
        assert status["inventory_known"] is False
        assert status["attempts"] == 3
        hue.set_light.assert_not_awaited()
        assert engine._away_hold and engine._external_off_detected
        await mgr.close()

    async def test_reconnect_discovers_current_ids_and_off_only(self, monkeypatch):
        monkeypatch.setattr("backend.services.away_manager.OFF_RETRY_DELAYS", (0, 0))
        mgr, engine, _, hue, *_ = _make_manager(hue_connected=False)
        hue.known_light_ids = {"1"}
        await mgr.handle_event("leave", "test")
        assert mgr.status()["off_convergence"]["unresolved_ids"] == ["1"]
        hue.connected = True
        hue.get_all_lights.return_value = [{"light_id": "1"}, {"light_id": "7"}]
        await mgr._off_task
        assert [c.args[0] for c in hue.set_light.await_args_list] == ["1", "7"]
        assert mgr.status()["off_convergence"]["outcome"] == "converged"
        assert engine._away_hold
        await mgr.close()

    async def test_breaker_open_skips_writes_then_recovers(self, monkeypatch):
        monkeypatch.setattr("backend.services.away_manager.OFF_RETRY_DELAYS", (0,))
        mgr, _, _, hue, *_ = _make_manager()
        hue.breaker_open = True
        await mgr.handle_event("leave", "test")
        hue.get_all_lights.assert_not_awaited()
        hue.set_light.assert_not_awaited()
        hue.breaker_open = False
        await mgr._off_task
        assert mgr.status()["off_convergence"]["outcome"] == "converged"
        await mgr.close()

    async def test_restart_rearms_before_inventory_and_never_replays_on(self):
        settings = FakeSettings({AWAY_STATE_KEY: {"away": True}})
        mgr, engine, _, hue, *_ = _make_manager(settings=settings)

        async def inventory():
            assert engine._away_hold and engine._external_off_detected
            return [{"light_id": "9", "on": True, "bri": 200}]

        hue.get_all_lights.side_effect = inventory
        await mgr.load_state()
        hue.set_light.assert_awaited_once_with(
            "9", {"on": False, "transitiontime": LEAVE_FADE_TRANSITIONTIME})
        assert mgr.status()["off_convergence"]["outcome"] == "converged"
        await mgr.close()

    async def test_home_cancels_pending_retry_and_fences_old_generation(self):
        mgr, engine, _, hue, *_ = _make_manager()
        hue.set_light.return_value = False
        await mgr.handle_event("leave", "test")
        generation = mgr._off_generation
        task = mgr._off_task
        await mgr.handle_event("arrive", "test")
        await asyncio.gather(task, return_exceptions=True)
        hue.set_light.reset_mock()
        await mgr._attempt_off(generation)
        hue.set_light.assert_not_awaited()
        assert not engine._away_hold
        assert mgr.status()["off_convergence"]["outcome"] == "superseded"
        await mgr.close()

    async def test_duplicate_leave_does_not_spawn_task_and_close_drains(self):
        mgr, engine, _, hue, *_ = _make_manager()
        hue.set_light.return_value = False
        await mgr.handle_event("leave", "test")
        task = mgr._off_task
        await mgr.handle_event("leave", "duplicate")
        assert mgr._off_task is task
        await mgr.close()
        assert task.done() and mgr._off_task is None
        assert engine._away_hold

    async def test_count_and_time_bounds(self, monkeypatch):
        monkeypatch.setattr("backend.services.away_manager.OFF_RETRY_DELAYS", (0, 0))
        mgr, _, _, hue, *_ = _make_manager()
        hue.set_light.return_value = False
        await mgr.handle_event("leave", "test")
        await mgr._off_task
        assert hue.set_light.await_count == 3
        assert mgr.status()["off_convergence"]["outcome"] == "exhausted"
        await mgr.close()

        mgr, _, _, hue, *_ = _make_manager()
        hue.set_light.return_value = False
        await mgr.handle_event("leave", "test")
        mgr._off_deadline = 0
        await mgr._off_task
        assert hue.set_light.await_count == 1
        assert mgr.status()["off_convergence"]["outcome"] == "exhausted"
        await mgr.close()

    async def test_one_light_exception_does_not_skip_other_targets(self, monkeypatch):
        monkeypatch.setattr("backend.services.away_manager.OFF_RETRY_DELAYS", ())
        mgr, _, _, hue, *_ = _make_manager()
        hue.get_all_lights.return_value = [{"light_id": "1"}, {"light_id": "2"}]
        hue.set_light.side_effect = [RuntimeError("fake failure"), True]
        await mgr.handle_event("leave", "test")
        await mgr._off_task
        status = mgr.status()["off_convergence"]
        assert status["acknowledged_ids"] == ["2"]
        assert status["failed_ids"] == ["1"]
        await mgr.close()


    async def test_delayed_off_revalidates_inside_final_boundary(self):
        from backend.services.lighting_transition_boundary import LightingTransitionBoundary
        mgr, _, _, hue, *_ = _make_manager()
        boundary = LightingTransitionBoundary(hue)
        hue._transition_boundary = boundary
        mgr._away = True
        mgr._engine.arm_away_suppression("test")
        generation = mgr._off_generation
        async with boundary.serialized():
            delayed = asyncio.create_task(mgr._attempt_off(generation))
            # Inventory completion proves the attempt has reached lock contention.
            for _ in range(3):
                await asyncio.sleep(0)
            assert hue.get_all_lights.await_count == 1
            await mgr.handle_event("arrive", "test")
        await delayed
        hue.set_light.assert_not_awaited()
        await mgr.close()
