"""
Tests for the automation engine — mode priority, overrides, time periods.

These test the pure logic of the AutomationEngine without touching any real
hardware. Hue, Sonos, and WebSocket are all mocked.
"""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from backend.services.automation_engine import (
    MODE_PRIORITY,
    SOURCE_STALE_SECONDS,
    AutomationEngine,
    DaySchedule,
    _resolve_activity_state,
)
from backend.services.presence_fusion import PresenceFusion, PresenceReading
from backend.services.camera_service import CameraService, spawn_camera_service
from backend.services.automation_constants import (
    PRESERVE_PER_LIGHT_OVERRIDE_SOURCES,
)
from backend.services.ml.confidence_fusion import ConfidenceFusion
from backend.services.light_state_calculator import (
    ACTIVITY_LIGHT_STATES,
    ALL_LIGHT_IDS,
    GAMING_LIGHTING_PROFILES,
    GameLightingProfile,
    get_time_period_static as _get_time_period_static,
    resolve_activity_state,
)
from backend.services.screen_sync import ScreenSyncService

TZ = ZoneInfo("America/Indiana/Indianapolis")


@pytest.fixture
def engine(mock_hue, mock_hue_v2, mock_ws):
    return AutomationEngine(
        hue=mock_hue,
        hue_v2=mock_hue_v2,
        ws_manager=mock_ws,
    )


@pytest.fixture(autouse=True)
def saved_overrides(monkeypatch):
    """Capture real engine payloads without persisting them to household settings."""
    saved = []

    async def save_setting(_key, value):
        saved.append(dict(value))

    monkeypatch.setattr("backend.api.routes.routines.save_setting", save_setting)
    return saved


def _prime_gaming_sync(sync: ScreenSyncService, period: str = "day") -> None:
    sync.publish_accepted_gaming_state(resolve_activity_state("gaming", period))


# ---------------------------------------------------------------------------
# Mode priority
# ---------------------------------------------------------------------------

class TestModePriority:
    """Verify mode priority ordering is correct."""

    def test_gameday_is_highest(self):
        # gameday=6 (Decision 1.6 in docs/GAMEDAY_SPEC.md) — top auto-
        # detected slot, sits above gaming so a Colts game during a
        # Madden session still flips the room into team-color mode.
        assert MODE_PRIORITY["gameday"] == max(MODE_PRIORITY.values())

    def test_priority_ordering(self):
        assert MODE_PRIORITY["gameday"] > MODE_PRIORITY["gaming"]
        assert MODE_PRIORITY["gaming"] > MODE_PRIORITY["social"]
        assert MODE_PRIORITY["social"] > MODE_PRIORITY["watching"]
        assert MODE_PRIORITY["watching"] > MODE_PRIORITY["working"]
        assert MODE_PRIORITY["working"] > MODE_PRIORITY["idle"]

    def test_sleeping_is_lowest(self):
        assert MODE_PRIORITY["sleeping"] == 0

    def test_all_expected_modes_present(self):
        expected = {
            "sleeping", "idle", "working", "watching", "cooking",
            "social", "gaming", "gameday", "pregameday",
        }
        assert set(MODE_PRIORITY.keys()) == expected

    def test_pregameday_priority_matches_gameday(self):
        """GAMEDAY_SPEC §10.1 — pregameday shares priority 6 with gameday so
        same-source updates from gameday_service can flip between them."""
        assert MODE_PRIORITY["pregameday"] == MODE_PRIORITY["gameday"]


# ---------------------------------------------------------------------------
# Time period detection
# ---------------------------------------------------------------------------

class TestTimePeriod:
    """Test the static time period helper.

    The function lives in ``light_state_calculator`` since the
    extraction; patches target that module's ``datetime`` (the
    engine module re-exports the helper for back-compat).
    """

    @patch("backend.services.light_state_calculator.datetime")
    def test_morning_is_day(self, mock_dt):
        mock_dt.now.return_value = datetime(2026, 4, 12, 10, 0, tzinfo=TZ)
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        assert _get_time_period_static() == "day"

    @patch("backend.services.light_state_calculator.datetime")
    def test_afternoon_is_day(self, mock_dt):
        mock_dt.now.return_value = datetime(2026, 4, 12, 15, 0, tzinfo=TZ)
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        assert _get_time_period_static() == "day"

    @patch("backend.services.light_state_calculator.datetime")
    def test_evening(self, mock_dt):
        mock_dt.now.return_value = datetime(2026, 4, 12, 19, 0, tzinfo=TZ)
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        assert _get_time_period_static() == "evening"

    @patch("backend.services.light_state_calculator.datetime")
    def test_night(self, mock_dt):
        mock_dt.now.return_value = datetime(2026, 4, 12, 22, 0, tzinfo=TZ)
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        assert _get_time_period_static() == "night"

    @patch("backend.services.light_state_calculator.datetime")
    def test_early_morning_is_night(self, mock_dt):
        mock_dt.now.return_value = datetime(2026, 4, 12, 3, 0, tzinfo=TZ)
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        assert _get_time_period_static() == "night"


class TestEngineTimePeriodRampWindow:
    """Schedule-aware ``AutomationEngine._get_time_period``.

    Regression coverage for the ramp window falling through to "night":
    - Weekday Mon 06:30 (ramp 06:00 + 60min) → "day"
    - Weekend Sat 09:00 (ramp 08:00 + 120min) → "day"
    The morning ramp window is morning daylight, not nighttime.
    """

    @patch("backend.services.automation_engine.datetime")
    def test_weekday_mid_ramp_is_day(self, mock_dt, engine):
        # Monday 06:30 — inside the weekday ramp window (06:00–07:00)
        mock_dt.now.return_value = datetime(2026, 4, 13, 6, 30, tzinfo=TZ)
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        assert engine._get_time_period() == "day"

    @patch("backend.services.automation_engine.datetime")
    def test_weekend_mid_ramp_is_day(self, mock_dt, engine):
        # Saturday 09:00 — inside the weekend ramp window (08:00–10:00)
        mock_dt.now.return_value = datetime(2026, 4, 25, 9, 0, tzinfo=TZ)
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        assert engine._get_time_period() == "day"

    @patch("backend.services.automation_engine.datetime")
    def test_weekday_pre_ramp_is_night(self, mock_dt, engine):
        # 05:30 — after wake, before ramp_start. Pre-dawn, "night" is fine.
        mock_dt.now.return_value = datetime(2026, 4, 13, 5, 30, tzinfo=TZ)
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        assert engine._get_time_period() == "night"

    @patch("backend.services.automation_engine.datetime")
    def test_evening_unchanged(self, mock_dt, engine):
        mock_dt.now.return_value = datetime(2026, 4, 13, 19, 0, tzinfo=TZ)
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        assert engine._get_time_period() == "evening"

    @patch("backend.services.automation_engine.datetime")
    def test_late_night_unchanged(self, mock_dt, engine):
        mock_dt.now.return_value = datetime(2026, 4, 13, 23, 30, tzinfo=TZ)
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        assert engine._get_time_period() == "late_night"

    def test_cached_sunset_extends_backend_day_period(
        self, mock_hue, mock_hue_v2, mock_ws,
    ):
        sunset = datetime(2026, 9, 7, 20, 7, 56, tzinfo=TZ).timestamp()
        weather = MagicMock()
        weather.get_cached.return_value = {"sunset": sunset}
        engine = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
            weather_service=weather,
        )
        now = datetime(2026, 9, 7, 18, 10, tzinfo=TZ)
        assert engine._get_time_period(now) == "day"


# ---------------------------------------------------------------------------
# Activity state resolution
# ---------------------------------------------------------------------------

class TestActivityStateResolution:
    """Test _resolve_activity_state lookup."""

    def test_unknown_mode_returns_empty(self):
        assert _resolve_activity_state("nonexistent") == {}

    def test_gaming_returns_per_light_states(self):
        state = _resolve_activity_state("gaming", time_period="evening")
        assert isinstance(state, dict)
        assert set(state) == set(ALL_LIGHT_IDS)

    def test_time_period_matters(self):
        day = _resolve_activity_state("working", time_period="day")
        night = _resolve_activity_state("working", time_period="night")
        assert day["2"]["bri"] > night["2"]["bri"]

    def test_working_late_night_is_dimmer_than_night(self):
        night = _resolve_activity_state("working", time_period="night")
        late = _resolve_activity_state("working", time_period="late_night")
        assert late["2"]["bri"] < night["2"]["bri"]
        assert late["5"]["bri"] < night["5"]["bri"]
        ratio = late["2"]["bri"] / late["1"]["bri"]
        assert 1.0 <= ratio <= 3.0


# ---------------------------------------------------------------------------
# AutomationEngine — core behavior
# ---------------------------------------------------------------------------

class TestAutomationEngine:
    """Test the engine's mode management, overrides, and properties."""

    def test_initial_state(self, engine):
        assert engine.current_mode == "idle"
        assert engine.mode_source == "time"
        assert engine.house_state == "home"
        assert engine.activity == "general"
        assert engine.effective_mode == "general"
        assert engine.effective_source == "time_of_day"
        context = engine.get_activity_context()
        assert context["current_activity"] == "idle"
        assert context["effective_mode"] == "general"
        assert context["effective_source"] == "time_of_day"
        pipeline = engine._build_pipeline_state()
        assert pipeline["inputs"]["activity"]["mode"] == "idle"
        assert pipeline["resolution"]["winning_input"] == "time_of_day"
        assert pipeline["resolution"]["effective_mode"] == "general"
        assert pipeline["resolution"]["effective_source"] == "time_of_day"
        assert pipeline["output"]["mode"] == "general"
        assert engine.manual_override is False
        assert engine.enabled is True

    async def test_global_off_still_covers_every_canonical_light(self, engine, mock_hue):
        await engine._apply_state({"on": False})

        assert set(mock_hue._lights) == set(ALL_LIGHT_IDS)
        assert all(light["on"] is False for light in mock_hue._lights.values())

    def test_sleeping_projects_house_state_without_awake_activity(self, engine):
        engine._manual_override = True
        engine._override_mode = "sleeping"
        engine._override_source = "api:test"

        assert engine.house_state == "sleeping"
        assert engine.activity is None

    async def test_activity_report_updates_mode(self, engine):
        await engine.report_activity("gaming", source="pc_agent")
        assert engine.current_mode == "gaming"

    async def test_higher_priority_wins(self, engine):
        await engine.report_activity("working", source="pc_agent")
        assert engine.current_mode == "working"
        # Gaming has higher priority and should override
        await engine.report_activity("gaming", source="pc_agent")
        assert engine.current_mode == "gaming"

    async def test_lower_priority_does_not_override(self, engine):
        await engine.report_activity("gaming", source="pc_agent")
        rejected = await engine.report_activity("working", source="process")
        assert rejected["reason"] == "source_priority"
        assert engine.current_mode == "gaming"

        # The current owner can still lower its own priority.
        await engine.report_activity("working", source="pc_agent")
        assert engine.current_mode == "working"

    async def test_manual_override(self, engine, saved_overrides):
        await engine.report_activity("working", source="pc_agent")
        await engine.set_manual_override("relax")
        assert engine.current_mode == "relax"
        assert engine.manual_override is True
        assert engine.mode_source == "manual"
        assert len(saved_overrides) == 1
        assert saved_overrides[0]["override_mode"] == "relax"

    async def test_manual_override_held_process_change_has_no_authoritative_event(
        self, engine,
    ):
        engine._current_mode = "working"
        engine._mode_source = "process"
        engine._mode_source_key = "process:desktop"
        engine._manual_override = True
        engine._override_mode = "working"
        engine._override_source = "api:test"
        engine._event_logger = SimpleNamespace(log_mode_change=AsyncMock())
        engine._confidence_fusion = ConfidenceFusion()
        desktop = [{"key": "device", "value": "desktop"}]

        result = await engine.report_activity(
            "gaming", source="process", factors=desktop,
        )

        assert result["reason"] == "manual_override_held"
        assert result["semantic_mode"] == "gaming"
        assert result["authoritative_mode"] == "working"
        assert engine._current_mode == "gaming"
        assert engine.current_mode == "working"
        assert result["included_in_fusion"] is True
        assert engine._last_process_observation_by_device["desktop"].observed_mode == "gaming"
        assert engine._last_process_semantic_by_device["desktop"].committed_mode == "gaming"
        assert engine._confidence_fusion._signals["process"].mode == "gaming"
        engine._event_logger.log_mode_change.assert_not_awaited()

    async def test_manual_override_held_repeated_changes_stay_out_of_history(
        self, engine,
    ):
        engine._manual_override = True
        engine._override_mode = "working"
        engine._override_source = "api:test"
        engine._event_logger = SimpleNamespace(log_mode_change=AsyncMock())
        desktop = [{"key": "device", "value": "desktop"}]

        first = await engine.report_activity(
            "working", source="process", factors=desktop,
        )
        second = await engine.report_activity(
            "gaming", source="process", factors=desktop,
        )

        assert first["reason"] == "manual_override_held"
        assert second["reason"] == "manual_override_held"
        assert engine._current_mode == "gaming"
        assert engine.current_mode == "working"
        engine._event_logger.log_mode_change.assert_not_awaited()

    async def test_real_transition_after_override_clear_logs_once(self, engine):
        engine._manual_override = True
        engine._override_mode = "working"
        engine._override_source = "api:test"
        engine._event_logger = SimpleNamespace(
            log_mode_change=AsyncMock(),
            log_light_adjustment=AsyncMock(),
        )
        engine._persist_override_state = AsyncMock()
        desktop = [{"key": "device", "value": "desktop"}]

        await engine.report_activity("working", source="process", factors=desktop)
        engine._event_logger.log_mode_change.assert_not_awaited()

        await engine.clear_override(source="api:test")
        engine._event_logger.log_mode_change.reset_mock()
        await engine.report_activity("gaming", source="process", factors=desktop)

        assert engine.current_mode == "gaming"
        engine._event_logger.log_mode_change.assert_awaited_once_with(
            mode="gaming", previous_mode="working", source="process",
        )

    async def test_autonomous_override_displacement_still_logs_transition(
        self, engine,
    ):
        engine._current_mode = "idle"
        engine._mode_source = "time"
        engine._mode_source_key = "time"
        engine._manual_override = True
        engine._override_mode = "relax"
        engine._override_source = "ambient_relax"
        engine._override_time = datetime.now(tz=TZ)
        engine._event_logger = SimpleNamespace(log_mode_change=AsyncMock())
        desktop = [{"key": "device", "value": "desktop"}]

        await engine.report_activity("gaming", source="process", factors=desktop)

        assert engine.manual_override is False
        assert engine.current_mode == "gaming"
        engine._event_logger.log_mode_change.assert_awaited_once_with(
            mode="gaming", previous_mode="relax", source="process",
        )

    async def test_clear_override(self, engine):
        await engine.set_manual_override("relax")
        assert engine.manual_override is True
        await engine.clear_override()
        assert engine.manual_override is False

    async def test_explicit_sleeping_auto_establishes_home_general(self, engine):
        engine._current_mode = "working"
        engine._mode_source = "process"
        engine._mode_source_key = "process"
        engine._manual_override = True
        engine._override_mode = "sleeping"
        engine._override_source = "api:test"
        engine._external_off_detected = True
        engine._apply_mode = AsyncMock()
        engine._fire_mode_change_callbacks = AsyncMock()

        await engine.clear_override(
            source="api:test", user_requested_auto=True,
        )

        assert engine.manual_override is False
        assert engine._current_mode == "idle"
        assert engine.current_mode == "idle"
        assert engine.mode_source == "user_auto"
        assert engine.house_state == "home"
        assert engine.activity == "general"
        assert engine._home_awake_confirmed is True
        assert engine._external_off_detected is False
        assert engine._away_hold is False
        engine._apply_mode.assert_awaited_once_with("idle", force_resend=True)
        engine._fire_mode_change_callbacks.assert_awaited_once_with("idle", revision=engine._mode_transition_revision)

    async def test_explicit_sleeping_auto_persists_confirmed_awake(
        self, engine, saved_overrides,
    ):
        engine._manual_override = True
        engine._override_mode = "sleeping"
        engine._override_source = "api:test"
        engine._apply_mode = AsyncMock()
        engine._fire_mode_change_callbacks = AsyncMock()

        await engine.clear_override(
            source="api:test", user_requested_auto=True,
        )

        assert saved_overrides[-1]["manual_override"] is False
        assert saved_overrides[-1]["home_awake_confirmed"] is True

    async def test_restart_restores_confirmed_awake_without_override(
        self, engine, monkeypatch,
    ):
        async def fake_load_setting(_key):
            return {
                "manual_override": False,
                "home_awake_confirmed": True,
            }

        monkeypatch.setattr(
            "backend.api.routes.routines.load_setting", fake_load_setting,
        )
        await engine.load_override_state()

        assert engine._home_awake_confirmed is True
        result = await engine.report_activity(
            "sleeping", source="process",
            factors=[
                {"key": "device", "value": "desktop"},
                {"key": "idle", "value": 1000},
            ],
        )
        assert result["reason"] == "home_awake_confirmed"
        assert engine.house_state == "home"

    async def test_prepare_home_from_away_persists_cleared_awake_before_release(
        self, engine, saved_overrides,
    ):
        engine._away_hold = True
        engine._external_off_detected = True
        engine._home_awake_confirmed = True

        await engine.prepare_home_occupancy_transition("geofence:arrive")

        assert engine._home_awake_confirmed is False
        assert engine._away_hold is True
        assert engine._external_off_detected is True
        assert saved_overrides[-1]["home_awake_confirmed"] is False

    async def test_explicit_sleeping_auto_keeps_hard_away_dark(self, engine):
        engine._current_mode = "working"
        engine._manual_override = True
        engine._override_mode = "sleeping"
        engine._override_source = "api:test"
        engine._external_off_detected = True
        engine._away_hold = True
        engine._apply_mode = AsyncMock()
        engine._fire_mode_change_callbacks = AsyncMock()

        await engine.clear_override(
            source="api:test", user_requested_auto=True,
        )

        assert engine.manual_override is False
        assert engine._current_mode == "idle"
        assert engine.house_state == "away"
        assert engine.activity is None
        assert engine._home_awake_confirmed is False
        assert engine._external_off_detected is True
        assert engine._away_hold is True
        engine._apply_mode.assert_not_awaited()
        engine._fire_mode_change_callbacks.assert_not_awaited()

    async def test_explicit_auto_wakes_detected_non_override_sleeping(
        self, engine,
    ):
        # This regression owns state-transition semantics, not the asynchronous
        # Hue sleep fade. Stub application before creating detected Sleeping so
        # pytest does not leave an unrelated background fade task pending.
        engine._apply_mode = AsyncMock()
        await engine.report_activity("sleeping", source="process")
        assert engine.current_mode == "sleeping"
        assert engine.manual_override is False
        engine._apply_mode.reset_mock()
        engine._fire_mode_change_callbacks = AsyncMock()

        await engine.clear_override(
            source="api:test", user_requested_auto=True,
        )

        assert engine.manual_override is False
        assert engine.current_mode == "idle"
        assert engine.mode_source == "user_auto"
        assert engine.house_state == "home"
        assert engine.activity == "general"
        assert engine._home_awake_confirmed is True
        engine._apply_mode.assert_awaited_once_with("idle", force_resend=True)
        engine._fire_mode_change_callbacks.assert_awaited_once_with("idle", revision=engine._mode_transition_revision)

    async def test_explicit_sleeping_auto_is_user_authority_during_dnd(
        self, engine,
    ):
        engine._manual_override = True
        engine._override_mode = "sleeping"
        engine._override_source = "alexa:AutoIntent"
        engine._dnd._enabled = True
        engine._dnd._expiry = datetime.now(tz=TZ) + timedelta(hours=1)
        engine._apply_mode = AsyncMock()

        await engine.clear_override(
            source="alexa:AutoIntent", user_requested_auto=True,
        )

        assert engine.manual_override is False
        assert engine.house_state == "home"
        assert engine.activity == "general"
        assert engine._user_cleared_override_at is not None
        engine._apply_mode.assert_awaited_once_with("idle", force_resend=True)

    async def test_internal_sleeping_clear_stays_blocked_during_dnd(self, engine):
        engine._manual_override = True
        engine._override_mode = "sleeping"
        engine._override_source = "internal"
        engine._dnd._enabled = True
        engine._dnd._expiry = datetime.now(tz=TZ) + timedelta(hours=1)
        engine._apply_mode = AsyncMock()

        await engine.clear_override(source="internal")

        assert engine.manual_override is True
        assert engine.house_state == "sleeping"
        engine._apply_mode.assert_not_awaited()

    async def test_non_explicit_sleeping_clear_keeps_legacy_safe_behavior(
        self, engine,
    ):
        engine._current_mode = "working"
        engine._manual_override = True
        engine._override_mode = "sleeping"
        engine._override_source = "internal"
        engine._apply_mode = AsyncMock()

        await engine.clear_override(source="internal")

        assert engine.current_mode == "working"
        assert engine.house_state == "home"
        assert engine.activity == "working"
        engine._apply_mode.assert_not_awaited()

    async def test_fresh_semantic_activity_refines_general_after_explicit_wake(
        self, engine,
    ):
        engine._manual_override = True
        engine._override_mode = "sleeping"
        engine._override_source = "api:test"
        engine._apply_mode = AsyncMock()

        await engine.clear_override(
            source="api:test", user_requested_auto=True,
        )
        await engine.report_activity("working", source="process")

        assert engine.house_state == "home"
        assert engine.activity == "working"
        assert engine.current_mode == "working"

    async def test_confirmed_home_ignores_process_sleeping_after_wake(self, engine):
        engine._home_awake_confirmed = True
        engine._current_mode = "idle"
        engine._mode_source = "process"
        engine._mode_source_key = "process"
        engine._apply_mode = AsyncMock()
        engine._event_logger = SimpleNamespace(log_mode_change=AsyncMock())

        result = await engine.report_activity("sleeping", source="process")

        assert result["semantic_disposition"] == "rejected"
        assert result["reason"] == "home_awake_confirmed"
        assert engine.current_mode == "idle"
        assert engine.house_state == "home"
        assert engine.activity == "general"
        engine._apply_mode.assert_not_awaited()
        engine._event_logger.log_mode_change.assert_not_awaited()

    async def test_explicit_sleeping_transition_clears_confirmed_home(self, engine):
        engine._home_awake_confirmed = True
        engine._apply_mode = AsyncMock()

        await engine.set_manual_override("sleeping", source="api:test")

        assert engine._home_awake_confirmed is False
        assert engine.house_state == "sleeping"

    def test_away_transition_clears_confirmed_home(self, engine):
        engine._home_awake_confirmed = True

        engine.arm_away_suppression("test")

        assert engine._home_awake_confirmed is False
        assert engine.house_state == "away"

    @patch("backend.services.automation_engine.datetime")
    async def test_confirmed_general_overnight_uses_dim_awake_baseline(
        self, mock_dt, engine,
    ):
        now = datetime(2026, 8, 18, 3, 0, tzinfo=TZ)
        mock_dt.now.return_value = now
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        engine._home_awake_confirmed = True
        engine._apply_state = AsyncMock()
        engine._weather_adjust = MagicMock(side_effect=lambda state: state)

        await engine._apply_time_based()

        target = engine._apply_state.await_args.args[0]
        legacy = {
            "on": True,
            "bri": engine.schedule_config.weekday.wake_brightness,
            "hue": 6000,
            "sat": 200,
        }
        assert {light_id: target[light_id] for light_id in "12345"} == {
            light_id: legacy for light_id in "12345"
        }
        assert target["6"] == {"on": False}

    @pytest.mark.parametrize("awake_mode", ["working", "cooking"])
    @patch("backend.services.automation_engine.datetime")
    async def test_awake_manual_to_auto_at_midnight_keeps_general_lit(
        self, mock_dt, awake_mode, engine, mock_hue,
    ):
        now = datetime(2026, 11, 27, 0, 40, 50, tzinfo=TZ)
        mock_dt.now.return_value = now
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        engine._current_mode = "idle"
        engine._persist_override_state = AsyncMock()
        await engine.set_manual_override(awake_mode, source="api:test")
        assert any(mock_hue._lights[light_id]["on"] for light_id in "12345")

        await engine.clear_override(source="api:test", user_requested_auto=True)

        assert engine.house_state == "home"
        assert engine.activity == "general"
        assert any(mock_hue._lights[light_id]["on"] for light_id in "12345")
        assert engine._home_awake_confirmed is False

    @patch("backend.services.automation_engine.datetime")
    async def test_accepted_desktop_then_idle_and_expiry(self, mock_dt, engine, mock_hue):
        now = datetime(2026, 11, 27, 0, 40, tzinfo=TZ)
        mock_dt.now.return_value = now
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        mock_dt.fromisoformat.side_effect = datetime.fromisoformat
        factors = [
            {"key": "device", "value": "desktop"},
            {"key": "trusted_input_idle", "value": 1},
            {"key": "trusted_input_valid", "value": True},
        ]
        result = await engine.report_activity("working", "process", factors, now.isoformat())
        assert result["semantic_disposition"] == "accepted"
        assert engine._overnight_awake_at == now
        owner_revision = engine._mode_transition_revision
        mock_dt.now.return_value = now + timedelta(seconds=5)
        await engine.report_activity(
            "working", "process", factors, mock_dt.now.return_value.isoformat()
        )
        assert engine._overnight_awake_at == now + timedelta(seconds=5)
        assert engine._mode_transition_revision == owner_revision
        await engine.report_activity("idle", "process", factors, mock_dt.now.return_value.isoformat())
        assert engine.house_state == "home"
        assert engine.activity == "general"
        assert any(mock_hue._lights[light_id]["on"] for light_id in "12345")
        mock_dt.now.return_value = now + timedelta(hours=2)
        engine._apply_state = AsyncMock()
        await engine._apply_time_based()
        engine._apply_state.assert_not_awaited()

    @pytest.mark.parametrize("case", ["missing", "future", "stale", "invalid"])
    @patch("backend.services.automation_engine.datetime")
    async def test_unqualified_desktop_does_not_establish_overnight_evidence(
        self, mock_dt, case, engine,
    ):
        now = datetime(2026, 11, 27, 0, 40, tzinfo=TZ)
        mock_dt.now.return_value = now
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        mock_dt.fromisoformat.side_effect = datetime.fromisoformat
        factors = [
            {"key": "device", "value": "desktop"},
            {"key": "trusted_input_idle", "value": 1},
            {"key": "trusted_input_valid", "value": case != "invalid"},
        ]
        timestamp = {"missing": None, "future": (now + timedelta(seconds=1)).isoformat(),
                     "stale": (now - timedelta(hours=1)).isoformat(),
                     "invalid": now.isoformat()}[case]
        await engine.report_activity("working", "process", factors, timestamp)
        assert engine._overnight_awake_at is None

    @pytest.mark.parametrize("boundary", ["sleep", "away", "return", "disable"])
    async def test_overnight_evidence_cleared_at_authority_boundary(self, engine, boundary):
        engine._overnight_awake_at = datetime.now(tz=TZ)
        if boundary == "sleep":
            await engine.set_manual_override("sleeping", source="api:test")
        elif boundary == "away":
            engine.arm_away_suppression("test")
        elif boundary == "return":
            engine.arm_host_return_suppression("test")
        else:
            engine.enabled = False
        assert engine._overnight_awake_at is None

    @patch("backend.services.automation_engine.datetime")
    async def test_overnight_dnd_rejects_new_desktop_evidence(self, mock_dt, engine):
        now = datetime(2026, 11, 27, 0, 40, tzinfo=TZ)
        mock_dt.now.return_value = now
        mock_dt.fromisoformat.side_effect = datetime.fromisoformat
        engine._dnd._enabled = True
        engine._dnd._expiry = now + timedelta(hours=1)
        engine._apply_state = AsyncMock()
        factors = [
            {"key": "device", "value": "desktop"},
            {"key": "trusted_input_idle", "value": 1},
            {"key": "trusted_input_valid", "value": True},
        ]
        # DND has its own clock; freeze it with the engine clock so this
        # regression does not depend on the wall-clock time of the CI run.
        with patch("backend.services.dnd_manager.datetime", mock_dt):
            assert engine.is_dnd_active()
            result = await engine.report_activity(
                "working", "process", factors, now.isoformat(),
            )
        assert result["reason"] == "dnd_active"
        assert engine._overnight_awake_at is None
        engine._apply_state.assert_not_awaited()

    @patch("backend.services.automation_engine.datetime")
    async def test_overnight_external_off_revokes_evidence(self, mock_dt, engine, mock_hue):
        now = datetime(2026, 11, 27, 0, 40, tzinfo=TZ)
        mock_dt.now.return_value = now
        engine._overnight_awake_at = now
        await mock_hue.set_all_lights({"on": False})
        assert await engine._check_external_off()
        assert engine._overnight_awake_at is None
        await engine.report_activity("idle", "process")
        assert engine._external_off_detected
        assert not any(light["on"] for light in mock_hue._lights.values())

    @patch("backend.services.automation_engine.datetime")
    async def test_overnight_general_respects_manual_fixture(self, mock_dt, engine, mock_hue):
        now = datetime(2026, 11, 27, 0, 40, tzinfo=TZ)
        mock_dt.now.return_value = now
        engine._overnight_awake_at = now
        engine._state.manual_light_overrides["2"] = now
        await mock_hue.set_light("2", {"on": False})
        await engine._apply_time_based()
        assert not mock_hue._lights["2"]["on"]
        assert mock_hue._lights["1"]["on"]

    @patch("backend.services.automation_engine.datetime")
    async def test_overnight_auto_superseded_by_away_does_not_actuate(self, mock_dt, engine):
        now = datetime(2026, 11, 27, 0, 40, tzinfo=TZ)
        mock_dt.now.return_value = now
        engine._manual_override = True
        engine._override_mode = "working"
        engine._override_source = "api:test"
        engine._current_mode = "idle"
        engine._apply_mode = AsyncMock()

        async def persist_then_away():
            engine.arm_away_suppression("test")

        engine._persist_override_state = AsyncMock(side_effect=persist_then_away)
        await engine.clear_override(source="api:test", user_requested_auto=True)
        assert engine.house_state == "away"
        assert engine._overnight_awake_at is None
        engine._apply_mode.assert_not_awaited()

    @patch("backend.services.automation_engine.datetime")
    async def test_unconfirmed_idle_overnight_stays_dark(self, mock_dt, engine):
        now = datetime(2026, 8, 18, 3, 0, tzinfo=TZ)
        mock_dt.now.return_value = now
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        engine._apply_state = AsyncMock()
        engine._weather_adjust = MagicMock(side_effect=lambda state: state)

        await engine._apply_time_based()

        target = engine._apply_state.await_args.args[0]
        assert {light_id: target[light_id] for light_id in "12345"} == {
            light_id: {"on": False} for light_id in "12345"
        }
        assert target["6"] == {"on": False}

    @patch("backend.services.automation_engine.datetime")
    async def test_daytime_idle_renders_fixture_specific_general_composition(
        self, mock_dt, engine,
    ):
        now = datetime(2026, 8, 18, 10, 0, tzinfo=TZ)
        mock_dt.now.return_value = now
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        engine._apply_state = AsyncMock()
        engine._weather_adjust = MagicMock(side_effect=lambda state: state)

        await engine._apply_time_based()

        target = engine._apply_state.await_args.args[0]
        assert target == ACTIVITY_LIGHT_STATES["general"]["day"]
        assert target["2"]["bri"] > target["5"]["bri"]
        assert target["3"] == target["4"]
        assert target["6"] == {"on": False}
        engine._weather_adjust.assert_not_called()

    @patch("backend.services.automation_engine.datetime")
    async def test_general_sunset_evolves_room_instead_of_one_second_dim(
        self, mock_dt, engine,
    ):
        """Reproduce the 2026-11-05 17:37:26 General sunset collapse (#370)."""
        sunset = datetime(2026, 11, 5, 17, 37, 26, tzinfo=TZ)
        engine._weather_service = SimpleNamespace(
            get_cached=lambda: {"sunset": sunset.timestamp()},
        )
        engine._current_zone_posture = lambda: (None, None)
        engine._fixture_comfort_zone = lambda: None
        engine._apply_state = AsyncMock()
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)

        expected = [
            (-1, 190, 140, 90),
            (0, 190, 140, 90),
            (900, 180, 110, 67),
            (1800, 170, 80, 45),
        ]
        for seconds, l2, l1, kitchen in expected:
            mock_dt.now.return_value = sunset + timedelta(seconds=seconds)
            await engine._apply_time_based()
            state = engine._apply_state.await_args.args[0]
            assert state["2"]["bri"] == l2
            assert state["1"]["bri"] == l1
            assert state["3"]["bri"] == state["4"]["bri"]
            assert state["3"]["bri"] == kitchen
            assert state["5"]["bri"] <= 90
            assert state["6"] == {"on": False}
            if seconds >= 0:
                assert all(
                    light.get("ct", 333) >= 333
                    for light in state.values()
                    if light.get("on")
                )

    @patch("backend.services.automation_engine.datetime")
    async def test_general_sunset_wrong_day_falls_back_to_fixed_eighteen(
        self, mock_dt, engine,
    ):
        """Stale weather must not move sunset to a different local date."""
        now = datetime(2026, 11, 5, 17, 37, 26, tzinfo=TZ)
        engine._weather_service = SimpleNamespace(
            get_cached=lambda: {"sunset": (now - timedelta(days=1)).timestamp()},
        )
        engine._current_zone_posture = lambda: (None, None)
        engine._fixture_comfort_zone = lambda: None
        engine._apply_state = AsyncMock()
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)

        mock_dt.now.return_value = now
        await engine._apply_time_based()
        assert engine._apply_state.await_args.args[0]["2"]["bri"] == 190

        mock_dt.now.return_value = now.replace(hour=18, minute=0, second=0, microsecond=0)
        await engine._apply_time_based()
        assert engine._apply_state.await_args.args[0]["2"]["bri"] == 190

        mock_dt.now.return_value = now.replace(hour=18, minute=30)
        await engine._apply_time_based()
        assert engine._apply_state.await_args.args[0]["2"]["bri"] == 170

    @patch("backend.services.automation_engine.datetime")
    async def test_explicit_sleeping_auto_overnight_renders_awake_general(
        self, mock_dt, engine, mock_hue,
    ):
        now = datetime(2026, 8, 18, 3, 0, tzinfo=TZ)
        mock_dt.now.return_value = now
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        for light in mock_hue._lights.values():
            light["on"] = False
        engine._manual_override = True
        engine._override_mode = "sleeping"
        engine._override_source = "api:test"
        engine._external_off_detected = True

        await engine.clear_override(
            source="api:test", user_requested_auto=True,
        )

        assert engine.house_state == "home"
        assert engine.activity == "general"
        assert engine._home_awake_confirmed is True
        assert all(mock_hue._lights[light_id]["on"] for light_id in "12345")
        assert mock_hue._lights["6"]["on"] is False
        assert {
            mock_hue._lights[light_id]["bri"] for light_id in "12345"
        } == {engine.schedule_config.weekday.wake_brightness}

    @patch("backend.services.automation_engine.datetime")
    async def test_general_fallback_light_writes_are_labeled_general(
        self, mock_dt, engine,
    ):
        now = datetime(2026, 8, 27, 11, 0, tzinfo=TZ)
        mock_dt.now.return_value = now
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        logger = SimpleNamespace(log_light_adjustment=AsyncMock())
        engine._event_logger = logger

        await engine._apply_time_based()

        assert logger.log_light_adjustment.await_count > 0
        assert {
            call.kwargs["mode_at_time"]
            for call in logger.log_light_adjustment.await_args_list
        } == {"general"}

    async def test_confirmed_general_idle_heartbeats_keep_awake_baseline(
        self, engine,
    ):
        engine._home_awake_confirmed = True
        engine._current_mode = "idle"
        engine._apply_time_based = AsyncMock()

        await engine.report_activity("idle", source="process")
        await engine.report_activity("idle", source="process")

        assert engine.current_mode == "idle"
        assert engine.activity == "general"
        assert engine._apply_time_based.await_count == 2

    async def test_set_override_logs_source(self, engine, caplog):
        with caplog.at_level("INFO", logger="home_hub.automation"):
            await engine.set_manual_override("relax", source="api:192.168.1.30")
        msgs = [r.message for r in caplog.records if "Manual override set" in r.message]
        assert any("source=api:192.168.1.30" in m for m in msgs), msgs

    async def test_clear_override_logs_source(self, engine, caplog):
        await engine.set_manual_override("relax")
        with caplog.at_level("INFO", logger="home_hub.automation"):
            await engine.clear_override(source="api:127.0.0.1")
        msgs = [r.message for r in caplog.records if "Manual override cleared" in r.message]
        assert any("source=api:127.0.0.1" in m for m in msgs), msgs

    async def test_override_broadcasts(self, engine, mock_ws):
        await engine.set_manual_override("movie")
        # Should have broadcast at least one mode_update
        mode_broadcasts = [b for b in mock_ws.broadcasts if b[0] == "mode_update"]
        assert len(mode_broadcasts) >= 1
        payload = mode_broadcasts[-1][1]
        assert payload["mode"] == "movie"
        assert payload["house_state"] == "home"
        assert payload["activity"] == "movie"
        assert payload["manual_override"] is True
        assert payload["override_source"] == "internal"
        assert payload["override_user_owned"] is False

    async def test_explicit_user_override_is_distinguished_from_autonomous_latch(
        self, engine, mock_ws,
    ):
        await engine.set_manual_override("relax", source="physical_context_relax")

        assert engine.manual_override is True
        assert engine.override_source == "physical_context_relax"
        assert engine.override_user_owned is False
        payload = [
            body for event, body in mock_ws.broadcasts if event == "mode_update"
        ][-1]
        assert payload["override_source"] == "physical_context_relax"
        assert payload["override_user_owned"] is False

        # Explicit user intent may replace an autonomous latch immediately.
        await engine.set_manual_override("relax", source="api:test")

        assert engine.manual_override is True
        assert engine.override_source == "api:test"
        assert engine.override_user_owned is True
        payload = [
            body for event, body in mock_ws.broadcasts if event == "mode_update"
        ][-1]
        assert payload["override_source"] == "api:test"
        assert payload["override_user_owned"] is True

    def test_override_user_owned_is_presentation_truth_not_runtime_classification(
        self, engine,
    ):
        engine._manual_override = True
        for source in (
            "physical_context_relax", "ambient_relax", "internal",
            "gameday:auto", "gameday:auto:pregame",
        ):
            engine._override_source = source
            assert engine.override_user_owned is False

        for source in (
            "api:test", "alexa:SetModeIntent", "guest",
            "rule_suggestion_accept:relax",
        ):
            engine._override_source = source
            assert engine.override_user_owned is True

    def test_schedule_config_has_weekday_and_weekend(self, engine):
        config = engine.schedule_config
        assert hasattr(config, "weekday")
        assert hasattr(config, "weekend")
        assert isinstance(config.weekday, DaySchedule)
        assert isinstance(config.weekend, DaySchedule)

    def test_mode_brightness_defaults(self, engine):
        brightness = engine.mode_brightness
        assert "gaming" in brightness
        assert "working" in brightness
        assert all(0.3 <= v <= 1.5 for v in brightness.values())

    def test_override_timeout_clamps(self, engine):
        engine.override_timeout_hours = 0
        assert engine.override_timeout_hours >= 1


# ---------------------------------------------------------------------------
# User-respect cooldown — clicking "auto" suppresses autonomous pushes
# ---------------------------------------------------------------------------

class TestUserClearCooldown:
    """When the user presses 'auto' on the dashboard (api:* clear), the
    engine should suppress autonomous-source set_manual_override calls
    for USER_CLEAR_AUTO_PUSH_COOLDOWN_SECONDS so the choice actually sticks.

    User-initiated API calls (api:*) and rule-suggestion accepts
    (rule_suggestion_accept:*) bypass.
    """

    async def test_api_clear_arms_cooldown_stamp(self, engine):
        await engine.set_manual_override("relax", source="api:1.2.3.4")
        assert engine._user_cleared_override_at is None
        await engine.clear_override(source="api:1.2.3.4")
        assert engine._user_cleared_override_at is not None

    async def test_internal_clear_does_not_arm_cooldown(self, engine):
        # Auto-timeout-driven clears (timeout_4h) shouldn't suppress later
        # autonomous pushes — those represent override expiry, not user intent.
        await engine.set_manual_override("relax")
        await engine.clear_override(source="timeout_4h")
        assert engine._user_cleared_override_at is None

    async def test_cooldown_blocks_late_night_rescue(self, engine):
        await engine.clear_override(source="api:1.2.3.4")
        # Same instant — cooldown definitely active. Autonomous push suppressed.
        await engine.set_manual_override("relax", source="late_night_rescue")
        assert engine.manual_override is False

    async def test_cooldown_blocks_zone_posture_rule(self, engine):
        await engine.clear_override(source="api:1.2.3.4")
        await engine.set_manual_override("relax", source="zone_posture_rule")
        assert engine.manual_override is False

    async def test_cooldown_blocks_fusion_can_override(self, engine):
        await engine.clear_override(source="api:1.2.3.4")
        await engine.set_manual_override("watching", source="fusion_can_override")
        assert engine.manual_override is False

    async def test_cooldown_blocks_fusion_auto_apply(self, engine):
        await engine.clear_override(source="api:1.2.3.4")
        await engine.set_manual_override("watching", source="fusion_auto_apply")
        assert engine.manual_override is False

    async def test_cooldown_blocks_behavioral_predictor(self, engine):
        await engine.clear_override(source="api:1.2.3.4")
        await engine.set_manual_override("relax", source="behavioral_predictor")
        assert engine.manual_override is False

    async def test_cooldown_does_not_block_user_api_set(self, engine):
        # User picks a different mode via the dashboard — bypass the cooldown
        # they just armed.
        await engine.clear_override(source="api:1.2.3.4")
        await engine.set_manual_override("watching", source="api:1.2.3.4")
        assert engine.manual_override is True
        assert engine.override_mode == "watching"

    async def test_cooldown_does_not_block_rule_suggestion_accept(self, engine):
        await engine.clear_override(source="api:1.2.3.4")
        await engine.set_manual_override(
            "relax", source="rule_suggestion_accept:1.2.3.4",
        )
        assert engine.manual_override is True

    async def test_cooldown_expires_after_window(self, engine):
        from backend.services.automation_engine import (
            USER_CLEAR_AUTO_PUSH_COOLDOWN_SECONDS,
        )
        await engine.clear_override(source="api:1.2.3.4")
        # Fast-forward past the cooldown.
        engine._user_cleared_override_at = (
            datetime.now(tz=TZ)
            - timedelta(seconds=USER_CLEAR_AUTO_PUSH_COOLDOWN_SECONDS + 60)
        )
        await engine.set_manual_override("relax", source="late_night_rescue")
        assert engine.manual_override is True


# ---------------------------------------------------------------------------
# Priority-bypass — higher-priority detector signal displaces an autonomous
# (but not user) override. Closes the 2026-05-12 fusion_auto_apply idle-lock
# bug where 7 organic working/gaming/watching reports were swallowed by an
# idle override for 116min until manual user intervention.
# ---------------------------------------------------------------------------

class TestAutonomousOverrideDisplacement:
    async def test_higher_priority_displaces_fusion_auto_apply(self, engine):
        # 5/12 scenario: fusion locks idle@1; process reports gaming@5.
        await engine.set_manual_override("idle", source="fusion_auto_apply")
        assert engine.manual_override is True

        await engine.report_activity("gaming", source="process")

        assert engine.manual_override is False
        assert engine.current_mode == "gaming"
        assert engine._override_source is None
        assert engine._override_mode is None

    async def test_user_override_is_never_displaced(self, engine):
        # User explicitly chose relax via the dashboard — gaming process
        # signal must not auto-clear it.
        await engine.set_manual_override("relax", source="api:1.2.3.4")
        await engine.report_activity("gaming", source="process")

        assert engine.manual_override is True
        assert engine.override_mode == "relax"

    async def test_lower_priority_preserves_autonomous_override(self, engine):
        # fusion locked watching@3; working@2 should NOT displace.
        await engine.set_manual_override("watching", source="fusion_auto_apply")
        await engine.report_activity("working", source="process")

        assert engine.manual_override is True
        assert engine.override_mode == "watching"

    async def test_same_priority_preserves_autonomous_override(self, engine):
        # watching@3 == cooking@3 — strict-greater means override stays.
        await engine.set_manual_override("watching", source="fusion_auto_apply")
        await engine.report_activity("cooking", source="process")

        assert engine.manual_override is True
        assert engine.override_mode == "watching"

    async def test_zone_posture_relax_displaced_by_gaming(self, engine):
        # zone_posture_rule pinned relax; user returns and starts gaming.
        await engine.set_manual_override("relax", source="zone_posture_rule")
        await engine.report_activity("gaming", source="process")

        assert engine.manual_override is False
        assert engine.current_mode == "gaming"

    # ── Rescue-override priority floor (bug 2026-05-15) ───────────────
    # Rescue sources push manual-only modes (relax, sleeping) at default
    # priority 0; an `idle` sensor report (p=1) used to silently undo
    # them every 60s. RESCUE_OVERRIDE_SOURCES bumps their effective
    # priority to idle's level so idle/sleeping reports can't displace —
    # real activity signals (working+) still can.

    async def test_idle_does_not_displace_late_night_rescue_relax(self, engine):
        await engine.set_manual_override("relax", source="late_night_rescue")
        await engine.report_activity("idle", source="ambient")

        assert engine.manual_override is True
        assert engine.override_mode == "relax"
        assert engine.override_source == "late_night_rescue"

    async def test_idle_does_not_displace_zone_posture_rule_relax(self, engine):
        await engine.set_manual_override("relax", source="zone_posture_rule")
        await engine.report_activity("idle", source="ambient")

        assert engine.manual_override is True
        assert engine.override_mode == "relax"

    async def test_idle_does_not_displace_watching_sleep_guard_sleeping(self, engine):
        engine._apply_mode = AsyncMock()
        await engine.set_manual_override("sleeping", source="watching_sleep_guard")
        await engine.report_activity("idle", source="ambient")

        assert engine.manual_override is True
        assert engine.override_mode == "sleeping"

    async def test_working_still_displaces_rescue_relax(self, engine):
        # Regression guard: floor only protects against idle/sleeping
        # reports; real-activity signals must still win.
        await engine.set_manual_override("relax", source="late_night_rescue")
        await engine.report_activity("working", source="process")

        assert engine.manual_override is False
        assert engine.current_mode == "working"

    async def test_floor_does_not_apply_to_fusion_auto_apply(self, engine):
        # Regression guard: fusion_auto_apply is NOT in RESCUE_OVERRIDE_SOURCES.
        # When fusion sets relax (p=0), idle (p=1) should still displace —
        # matches the existing 2026-05-12 fusion bug fix semantics.
        await engine.set_manual_override("relax", source="fusion_auto_apply")
        await engine.report_activity("idle", source="ambient")

        assert engine.manual_override is False
        assert engine.current_mode == "idle"


# ---------------------------------------------------------------------------
# Sleeping floor — non-override sleeping must survive idle sensor reports.
# Closes flag b064a0 (2026-06-03): sleeping carries MODE_PRIORITY=0, the global
# floor, so the priority guard can never protect it; once a manual "good night"
# override lapsed and sleeping survived only as a detected _current_mode
# (re-asserted by the PC sleep-watcher via source=process), an audio_ml `idle`
# report (p=1) walked straight through and broke sleep — twice that day. Only a
# foreground process activity report (working/watching/gaming) may now wake it.
# ---------------------------------------------------------------------------

class TestSleepingFloor:
    async def _enter_detected_sleeping(self, engine):
        """Establish non-override sleeping (source=process, no manual override),
        mirroring the PC sleep-watcher re-asserting sleeping after the original
        Alexa override lapsed."""
        # These tests own the Sleeping floor semantics, not Hue fade timing.
        # Stub mode application so entering detected Sleeping cannot leave an
        # unrelated background _sleep_fade task pending at pytest teardown.
        engine._apply_mode = AsyncMock()
        await engine.report_activity("sleeping", source="process")
        assert engine.current_mode == "sleeping"
        assert engine.manual_override is False

    @staticmethod
    def _interactive_factors(
        *,
        device: str = "desktop",
        idle_seconds: float = 0.0,
        trusted_idle_seconds: float | None = None,
        trusted_input_valid: bool = True,
    ) -> list[dict]:
        trusted_idle = (
            idle_seconds if trusted_idle_seconds is None else trusted_idle_seconds
        )
        return [
            {"key": "device", "value": device},
            {"key": "idle", "value": idle_seconds},
            {"key": "input_idle_valid", "value": True},
            {"key": "trusted_input_idle", "value": trusted_idle},
            {"key": "trusted_input_valid", "value": trusted_input_valid},
        ]

    @staticmethod
    def _age_sleeping(engine, seconds: float = 30.0) -> None:
        """Move the Sleeping boundary back so later input is truly post-Sleep."""
        delta = timedelta(seconds=seconds)
        if engine._override_time is not None:
            engine._override_time -= delta
        if engine._last_activity_change is not None:
            engine._last_activity_change -= delta

    @staticmethod
    def _detected_now() -> str:
        return datetime.now(tz=TZ).isoformat()

    async def test_audio_ml_idle_does_not_break_detected_sleeping(self, engine):
        # The exact 2026-06-03 repro: audio_ml idle@1 vs non-override sleeping.
        await self._enter_detected_sleeping(engine)
        await engine.report_activity("idle", source="audio_ml")
        assert engine.current_mode == "sleeping"

    async def test_ambient_idle_does_not_break_detected_sleeping(self, engine):
        await self._enter_detected_sleeping(engine)
        await engine.report_activity("idle", source="ambient")
        assert engine.current_mode == "sleeping"

    async def test_camera_does_not_break_detected_sleeping(self, engine):
        # Even a non-idle mode from a non-process source can't wake sleep —
        # only the foreground process detector should.
        await self._enter_detected_sleeping(engine)
        await engine.report_activity("working", source="camera")
        assert engine.current_mode == "sleeping"

    async def test_process_idle_does_not_break_detected_sleeping(self, engine):
        # Same-source process, but idle (p==idle, not above) must not wake.
        await self._enter_detected_sleeping(engine)
        await engine.report_activity("idle", source="process")
        assert engine.current_mode == "sleeping"

    async def test_process_working_wakes_detected_sleeping(self, engine):
        await self._enter_detected_sleeping(engine)
        self._age_sleeping(engine)
        await engine.report_activity(
            "working", source="process", factors=self._interactive_factors(),
            detected_at=self._detected_now(),
        )
        assert engine.current_mode == "working"
        assert engine._home_awake_confirmed is True

    async def test_interactive_desktop_wake_persists_confirmation(
        self, engine, saved_overrides,
    ):
        await self._enter_detected_sleeping(engine)
        self._age_sleeping(engine)
        await engine.report_activity(
            "working", source="process", factors=self._interactive_factors(),
            detected_at=self._detected_now(),
        )

        assert saved_overrides[-1]["home_awake_confirmed"] is True
        assert saved_overrides[-1]["manual_override"] is False

    async def test_process_gaming_wakes_detected_sleeping(self, engine):
        await self._enter_detected_sleeping(engine)
        self._age_sleeping(engine)
        await engine.report_activity(
            "gaming", source="process", factors=self._interactive_factors(),
            detected_at=self._detected_now(),
        )
        assert engine.current_mode == "gaming"
        assert engine._home_awake_confirmed is True

    async def test_process_watching_wakes_detected_sleeping(self, engine):
        await self._enter_detected_sleeping(engine)
        self._age_sleeping(engine)
        await engine.report_activity(
            "watching", source="process", factors=self._interactive_factors(),
            detected_at=self._detected_now(),
        )
        assert engine.current_mode == "watching"
        assert engine._home_awake_confirmed is True

    async def test_latitude_watching_cannot_wake_detected_sleeping(self, engine):
        await self._enter_detected_sleeping(engine)
        result = await engine.report_activity(
            "watching", source="process",
            factors=self._interactive_factors(device="latitude"),
            detected_at=self._detected_now(),
        )
        assert result["reason"] == "sleeping_floor"
        assert engine.current_mode == "sleeping"
        assert engine._home_awake_confirmed is False

    async def test_desktop_missing_input_evidence_cannot_wake_sleeping(self, engine):
        await self._enter_detected_sleeping(engine)
        result = await engine.report_activity(
            "working", source="process",
            factors=[{"key": "device", "value": "desktop"}],
            detected_at=self._detected_now(),
        )
        assert result["reason"] == "sleeping_floor"
        assert engine.current_mode == "sleeping"

    async def test_desktop_invalid_trusted_input_cannot_wake_sleeping(self, engine):
        await self._enter_detected_sleeping(engine)
        self._age_sleeping(engine)
        result = await engine.report_activity(
            "watching", source="process",
            factors=self._interactive_factors(
                idle_seconds=0.0,
                trusted_idle_seconds=0.0,
                trusted_input_valid=False,
            ),
            detected_at=self._detected_now(),
        )
        assert result["reason"] == "sleeping_floor"
        assert engine.current_mode == "sleeping"
        assert engine._home_awake_confirmed is False

    async def test_desktop_input_at_boundary_cannot_wake_sleeping(self, engine):
        await self._enter_detected_sleeping(engine)
        result = await engine.report_activity(
            "gaming", source="process",
            factors=self._interactive_factors(idle_seconds=15.0),
            detected_at=self._detected_now(),
        )
        assert result["reason"] == "sleeping_floor"
        assert engine.current_mode == "sleeping"

    async def test_floor_persists_across_stale_owning_source(self, engine):
        # Sleep must stick even if the process source that set it goes stale —
        # the floor is deliberately NOT subject to SOURCE_STALE_SECONDS, so an
        # idle report long after the last process heartbeat still can't wake it.
        await self._enter_detected_sleeping(engine)
        stale = datetime.now(tz=TZ) - timedelta(seconds=SOURCE_STALE_SECONDS + 60)
        engine._last_mode_source_report_at["process"] = stale
        await engine.report_activity("idle", source="audio_ml")
        assert engine.current_mode == "sleeping"

    async def test_manual_sleeping_override_unaffected_by_floor(self, engine):
        # The floor is gated on `not manual_override`; a user/Alexa sleeping
        # override keeps its existing (downstream) protection.
        engine._apply_mode = AsyncMock()
        await engine.set_manual_override("sleeping", source="api:1.2.3.4")
        await engine.report_activity("idle", source="audio_ml")
        assert engine.manual_override is True
        assert engine.override_mode == "sleeping"

    async def test_missing_detected_at_cannot_wake_detected_sleeping(self, engine):
        await self._enter_detected_sleeping(engine)
        self._age_sleeping(engine)
        result = await engine.report_activity(
            "working", source="process", factors=self._interactive_factors(),
        )
        assert result["reason"] == "sleeping_floor"
        assert engine.current_mode == "sleeping"

    async def test_stale_detected_at_cannot_wake_detected_sleeping(self, engine):
        await self._enter_detected_sleeping(engine)
        self._age_sleeping(engine, seconds=60.0)
        stale = (datetime.now(tz=TZ) - timedelta(seconds=20)).isoformat()
        result = await engine.report_activity(
            "working", source="process", factors=self._interactive_factors(),
            detected_at=stale,
        )
        assert result["reason"] == "sleeping_floor"
        assert engine.current_mode == "sleeping"

    @pytest.mark.parametrize("mode", ["working", "watching", "gaming"])
    @pytest.mark.parametrize("owner", ["api:test", "alexa:SleepIntent", "manual"])
    async def test_interactive_desktop_cannot_release_manual_sleeping(
        self, engine, mode, owner, saved_overrides,
    ):
        engine._apply_mode = AsyncMock()
        engine._fire_mode_change_callbacks = AsyncMock()
        await engine.set_manual_override("sleeping", source=owner)
        self._age_sleeping(engine, seconds=5.66)
        engine._apply_mode.reset_mock()
        engine._fire_mode_change_callbacks.reset_mock()
        engine._sleep_fade_task = MagicMock()
        engine._sleep_fade_task.done.return_value = False

        for _ in range(2):
            result = await engine.report_activity(
                mode, source="process", factors=self._interactive_factors(),
                detected_at=self._detected_now(),
            )
            assert result["reason"] == "manual_override_held"
            assert result["authoritative_mode"] == "sleeping"
            assert engine.house_state == "sleeping"
            assert engine.override_source == owner
            assert engine._home_awake_confirmed is False
            assert saved_overrides[-1]["override_mode"] == "sleeping"
            engine._sleep_fade_task.cancel.assert_not_called()
            engine._apply_mode.assert_not_awaited()
            engine._fire_mode_change_callbacks.assert_not_awaited()

        await engine.clear_override(source="api:test", user_requested_auto=True)
        assert engine.house_state == "home"
        assert engine.activity == "general"
        assert engine._home_awake_confirmed is True
        engine._apply_mode.assert_awaited_once_with("idle", force_resend=True)

    @pytest.mark.parametrize("source", [
        "internal", "watching_sleep_guard", "guest", "api:arrival:home", "api:test",
    ])
    async def test_manual_sleep_rejects_indirect_replacement_and_clear(self, engine, source):
        engine._apply_mode = AsyncMock()
        await engine.set_manual_override("sleeping", source="api:test")
        engine._apply_mode.reset_mock()
        assert not await engine.set_manual_override("sleeping", source=source)
        assert not await engine.set_manual_override("relax", source=source)
        await engine.clear_override(source=source)
        assert engine.current_mode == "sleeping"
        assert engine.override_source == "api:test"
        engine._apply_mode.assert_not_awaited()

    @pytest.mark.parametrize("timestamp", ["old", None, 42, "broken"])
    async def test_restart_keeps_manual_sleep_through_trusted_input(
        self, engine, monkeypatch, saved_overrides, timestamp,
    ):
        engine._apply_mode = AsyncMock()
        await engine.set_manual_override("sleeping", source="api:test")
        saved = saved_overrides[-1]
        if timestamp == "old":
            timestamp = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        if timestamp is None:
            saved.pop("override_time_utc")
        else:
            saved["override_time_utc"] = timestamp
        monkeypatch.setattr(
            "backend.api.routes.routines.load_setting", AsyncMock(return_value=saved),
        )
        restored = AutomationEngine(MagicMock(), MagicMock(), AsyncMock())
        restored._apply_mode = AsyncMock()
        await restored.load_override_state()
        assert restored.current_mode == "sleeping"
        self._age_sleeping(restored)
        await restored.report_activity(
            "working", source="process", factors=self._interactive_factors(),
            detected_at=self._detected_now(),
        )
        assert restored.current_mode == "sleeping"
        assert restored.override_source == "api:test"
        restored._apply_mode.assert_not_awaited()

    async def test_failed_sleep_save_is_unconfirmed_and_stays_asleep(
        self, engine, monkeypatch,
    ):
        engine._apply_mode = AsyncMock()
        save = AsyncMock(side_effect=[OSError("save failed"), None])
        monkeypatch.setattr("backend.api.routes.routines.save_setting", save)
        assert not await engine.set_manual_override(
            "sleeping", source="api:test", user_requested_mode=True,
        )
        self._age_sleeping(engine)
        await engine.report_activity(
            "working", source="process", factors=self._interactive_factors(),
            detected_at=self._detected_now(),
        )
        assert engine.current_mode == "sleeping"
        engine._apply_mode.assert_awaited_once_with("sleeping", force_resend=True)
        assert await engine.set_manual_override(
            "sleeping", source="api:test", user_requested_mode=True,
        )
        assert save.await_count == 2
        assert save.await_args.args[1]["override_mode"] == "sleeping"

    async def test_override_read_failure_holds_sleep_until_explicit_wake(
        self, engine, monkeypatch, saved_overrides,
    ):
        engine._apply_mode = AsyncMock()
        monkeypatch.setattr(
            "backend.api.routes.routines.load_setting", AsyncMock(side_effect=OSError("read failed")),
        )
        await engine.load_override_state()
        assert engine.current_mode == "sleeping"
        assert engine.override_user_owned
        self._age_sleeping(engine)
        await engine.report_activity(
            "working", source="process", factors=self._interactive_factors(),
            detected_at=self._detected_now(),
        )
        assert engine.current_mode == "sleeping"
        engine._apply_mode.assert_not_awaited()
        assert saved_overrides == []
        await engine.clear_override(source="api:test", user_requested_auto=True)
        assert engine.current_mode == "idle"
        assert saved_overrides[-1]["manual_override"] is False

    async def test_absent_override_is_normal_startup(self, engine, monkeypatch):
        monkeypatch.setattr("backend.api.routes.routines.load_setting", AsyncMock(return_value={}))
        await engine.load_override_state()
        assert not engine.manual_override
        assert engine.current_mode == "idle"

    async def test_new_sleep_beats_earlier_request_stalled_during_presence(self, engine):
        engine._apply_mode = AsyncMock()
        engine._external_off_detected = True

        async def sleep_while_waiting(source):
            engine._external_off_detected = False
            await engine.set_manual_override("sleeping", source="api:test")

        engine.signal_presence = sleep_while_waiting
        assert not await engine.set_manual_override(
            "working", source="api:test", user_requested_mode=True,
        )
        assert engine.current_mode == "sleeping"
        engine._apply_mode.assert_awaited_once_with("sleeping", force_resend=True)

    async def test_camera_sleep_is_one_uncached_bit_through_boot_and_override(self, engine):
        import httpx
        from fastapi import FastAPI

        from backend.api.routes.automation import router

        app = FastAPI()
        app.include_router(router)
        engine._apply_mode = AsyncMock()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
        ) as client:
            async def check(expected):
                response = await client.get("/api/automation/camera-sleep")
                assert response.status_code == 200
                assert response.headers["cache-control"] == "no-store"
                assert response.json() == {"sleeping": expected}

            await check(True)
            app.state.automation = engine
            await check(True)
            app.state.bootstrap_ready = True
            await check(False)
            await engine.set_manual_override("sleeping", source="api:test")
            await check(True)
            engine._away_hold = True
            await check(True)
            engine._away_hold = False
            await engine.clear_override(source="api:test", user_requested_auto=True)
            await check(False)
            for field in ("current_mode", "override_mode", "house_state"):
                state = SimpleNamespace(current_mode="idle", override_mode=None, house_state="home")
                setattr(state, field, "sleeping")
                app.state.automation = state
                await check(True)
            app.state.automation = None
            await check(True)

    async def test_automatic_sleep_still_accepts_interactive_desktop_wake(self, engine):
        engine._apply_mode = AsyncMock()
        await engine.set_manual_override("sleeping", source="watching_sleep_guard")
        self._age_sleeping(engine)
        await engine.report_activity(
            "working", source="process", factors=self._interactive_factors(),
            detected_at=self._detected_now(),
        )
        assert engine.current_mode == "working"
        assert engine._home_awake_confirmed is True

    async def test_wireless_bed_input_cannot_release_manual_sleeping(self, engine):
        """Global recent input is weak when no trusted desk device moved."""
        engine._apply_mode = AsyncMock()
        await engine.set_manual_override("sleeping", source="api:test")
        self._age_sleeping(engine, seconds=300.0)
        engine._apply_mode.reset_mock()
        engine._external_off_detected = True

        result = await engine.report_activity(
            "watching", source="process",
            factors=self._interactive_factors(
                idle_seconds=0.0,
                trusted_idle_seconds=360.0,
            ),
            detected_at=self._detected_now(),
        )

        assert result["reason"] == "manual_override_held"
        assert engine.manual_override is True
        assert engine.override_mode == "sleeping"
        assert engine._external_off_detected is True
        engine._apply_mode.assert_not_awaited()

    async def test_pre_sleep_input_cannot_release_manual_sleeping(self, engine):
        """The input used to select Sleeping cannot immediately wake it again."""
        engine._apply_mode = AsyncMock()
        await engine.set_manual_override("sleeping", source="api:test")
        engine._apply_mode.reset_mock()
        engine._external_off_detected = True

        # Incident shape: ~12s after Sleeping, Desktop reports ~12s input idle.
        # The last real input therefore predates the Sleeping transition.
        engine._override_time -= timedelta(seconds=12)
        engine._last_activity_change = engine._override_time
        result = await engine.report_activity(
            "watching", source="process",
            factors=self._interactive_factors(idle_seconds=12.0),
            detected_at=self._detected_now(),
        )

        assert result["reason"] == "manual_override_held"
        assert engine.manual_override is True
        assert engine.override_mode == "sleeping"
        assert engine.current_mode == "sleeping"
        assert engine._home_awake_confirmed is False
        assert engine._external_off_detected is True
        engine._apply_mode.assert_not_awaited()

    async def test_pre_sleep_input_cannot_wake_detected_sleeping(self, engine):
        await self._enter_detected_sleeping(engine)
        self._age_sleeping(engine, seconds=12.0)

        result = await engine.report_activity(
            "working", source="process",
            factors=self._interactive_factors(idle_seconds=12.0),
            detected_at=self._detected_now(),
        )

        assert result["reason"] == "sleeping_floor"
        assert engine.current_mode == "sleeping"
        assert engine._home_awake_confirmed is False

    async def test_latitude_watching_does_not_release_manual_sleeping(self, engine):
        engine._apply_mode = AsyncMock()
        await engine.set_manual_override("sleeping", source="api:test")

        await engine.report_activity(
            "watching", source="process",
            factors=self._interactive_factors(device="latitude"),
            detected_at=self._detected_now(),
        )

        assert engine.manual_override is True
        assert engine.override_mode == "sleeping"
        assert engine._home_awake_confirmed is False

    async def test_dnd_blocks_interactive_desktop_wake(self, engine):
        await self._enter_detected_sleeping(engine)
        engine._dnd._enabled = True
        engine._dnd._expiry = datetime.now(tz=TZ) + timedelta(hours=1)

        result = await engine.report_activity(
            "gaming", source="process", factors=self._interactive_factors(),
            detected_at=self._detected_now(),
        )

        assert result["reason"] == "dnd_active"
        assert engine.current_mode == "sleeping"
        assert engine._home_awake_confirmed is False

    async def test_away_hold_blocks_interactive_desktop_wake(self, engine):
        await self._enter_detected_sleeping(engine)
        engine.arm_away_suppression("test")

        await engine.report_activity(
            "working", source="process", factors=self._interactive_factors(),
            detected_at=self._detected_now(),
        )

        assert engine.house_state == "away"
        assert engine._home_awake_confirmed is False
        assert engine._away_hold is True


# ---------------------------------------------------------------------------
# Per-light manual override preservation across mode changes
# ---------------------------------------------------------------------------

class TestPerLightOverridePreserve:
    """Per-light manual brightness/color overrides should survive autonomous
    mode pushes (late-night rescue, fusion, predictor, zone+posture rule)
    but get wiped when the user themselves picks a new mode.

    The user's invariant: "manual brightness sticks until I change it." Before
    this gate, every set_manual_override unconditionally cleared
    _manual_light_overrides, so e.g. a late-night autonomous push would erase
    a manually-set kitchen brightness from earlier in the day.
    """

    async def test_late_night_rescue_preserves_per_light(self, engine):
        engine.mark_light_manual("3")
        await engine.set_manual_override("relax", source="late_night_rescue")
        assert "3" in engine.manual_light_overrides

    async def test_zone_posture_rule_preserves_per_light(self, engine):
        engine.mark_light_manual("3")
        await engine.set_manual_override("relax", source="zone_posture_rule")
        assert "3" in engine.manual_light_overrides

    async def test_fusion_can_override_preserves_per_light(self, engine):
        engine.mark_light_manual("2")
        await engine.set_manual_override("watching", source="fusion_can_override")
        assert "2" in engine.manual_light_overrides

    async def test_fusion_auto_apply_preserves_per_light(self, engine):
        engine.mark_light_manual("2")
        await engine.set_manual_override("watching", source="fusion_auto_apply")
        assert "2" in engine.manual_light_overrides

    async def test_behavioral_predictor_preserves_per_light(self, engine):
        engine.mark_light_manual("3")
        await engine.set_manual_override("relax", source="behavioral_predictor")
        assert "3" in engine.manual_light_overrides

    async def test_user_dashboard_clears_per_light(self, engine):
        # User picking a new mode on the dashboard means "give me this mode's
        # full default state" — wipe the stamps so the new mode shows clean.
        engine.mark_light_manual("3")
        await engine.set_manual_override("relax", source="api:192.168.1.30")
        assert "3" not in engine.manual_light_overrides

    async def test_manual_source_clears_per_light(self, engine):
        engine.mark_light_manual("3")
        await engine.set_manual_override("relax", source="manual")
        assert "3" not in engine.manual_light_overrides

    async def test_guest_clears_per_light(self, engine):
        # Guest-mode party scene activation rewrites all lights anyway —
        # clearing per-light stamps is consistent with that takeover.
        engine.mark_light_manual("3")
        await engine.set_manual_override("social", source="guest")
        assert "3" not in engine.manual_light_overrides

    async def test_rule_suggestion_accept_clears_per_light(self, engine):
        engine.mark_light_manual("3")
        await engine.set_manual_override(
            "relax", source="rule_suggestion_accept:1.2.3.4",
        )
        assert "3" not in engine.manual_light_overrides

    async def test_user_clear_override_wipes_per_light(self, engine):
        # User pressing "auto" on the dashboard means "release my tweaks
        # too" — pair with the cooldown that already arms here.
        await engine.set_manual_override("relax", source="api:1.2.3.4")
        engine.mark_light_manual("3")
        await engine.clear_override(source="api:1.2.3.4")
        assert "3" not in engine.manual_light_overrides

    async def test_timeout_clear_preserves_per_light(self, engine):
        # The 4h override expiry isn't a user action; per-light stamps have
        # their own independent 4h expiry in run_loop.
        await engine.set_manual_override("relax", source="api:1.2.3.4")
        engine.mark_light_manual("3")
        await engine.clear_override(source="timeout_4h")
        assert "3" in engine.manual_light_overrides


# ---------------------------------------------------------------------------
# Zone+posture → relax rule
# ---------------------------------------------------------------------------

class _FakeCamera:
    """Minimal camera stub exposing the attributes the rule reads."""

    def __init__(self, zone=None, posture=None):
        self.zone = zone
        self.posture = posture


class _FakeCameraWithFreshness:
    """Camera stub that exposes the *_committed_at freshness timestamps.

    Mirrors the real CameraService surface that ``_apply_zone_overlay``
    uses for its freshness gate. Tests that exercise the gate should use
    this stub; tests that don't care about freshness can stick with the
    bare ``_FakeCamera`` (the gate falls through when the timestamp
    attribute is absent).
    """

    def __init__(
        self,
        zone=None,
        posture=None,
        zone_committed_at=None,
        posture_committed_at=None,
    ):
        self.zone = zone
        self.posture = posture
        self.zone_committed_at = zone_committed_at
        self.posture_committed_at = posture_committed_at


class _FakeMLLogger:
    """Capture log_decision calls for assertion."""

    def __init__(self):
        self.calls: list[dict] = []

    async def log_decision(self, **kwargs):
        self.calls.append(kwargs)


class TestProcessLaneMLDecisions:
    """Per-lane ml_decisions row for the process voter.

    Mirrors the rule_engine wiring shipped 2026-04-28. Closes the audit-#5
    gap where process was the only fusion voter without standalone rows,
    blinding per-source accuracy and the analytics constellation.
    """

    @pytest.fixture
    def engine(self, mock_hue, mock_hue_v2, mock_ws):
        eng = AutomationEngine(
            hue=mock_hue,
            hue_v2=mock_hue_v2,
            ws_manager=mock_ws,
        )
        eng._ml_logger = _FakeMLLogger()
        return eng

    async def test_process_source_logs_ml_decision(self, engine):
        await engine.report_activity("working", source="process")
        calls = engine._ml_logger.calls
        assert len(calls) == 1
        call = calls[0]
        assert call["decision_source"] == "process"
        assert call["predicted_mode"] == "working"
        assert call["confidence"] == 1.0
        assert call["applied"] is False
        assert call["broadcast"] is False

    async def test_ambient_source_does_not_log(self, engine):
        """Ambient/RMS aliases to audio_ml in fusion but is out of scope here."""
        await engine.report_activity("social", source="ambient")
        assert engine._ml_logger.calls == []

    async def test_camera_source_does_not_log(self, engine):
        """Camera has its own decision_source elsewhere; report_activity does
        not double-log it."""
        await engine.report_activity("idle", source="camera")
        assert engine._ml_logger.calls == []

    async def test_factors_carry_priority_and_agent_factors(self, engine):
        agent_factors = [{"sub": "foreground", "value": "code.exe"}]
        await engine.report_activity(
            "working", source="process", factors=agent_factors,
        )
        call = engine._ml_logger.calls[0]
        assert call["factors"]["engine_priority"] == MODE_PRIORITY["working"]
        assert call["factors"]["agent_factors"] == agent_factors

    async def test_missing_agent_factors_logs_empty_list(self, engine):
        await engine.report_activity("gaming", source="process")
        call = engine._ml_logger.calls[0]
        assert call["factors"]["agent_factors"] == []
        assert call["factors"]["engine_priority"] == MODE_PRIORITY["gaming"]

    async def test_logs_every_arrival_including_no_mode_change(self, engine):
        """Heartbeats (same-mode reports) still log — process is a voter,
        and analytics needs a row per signal arrival."""
        await engine.report_activity("working", source="process")
        await engine.report_activity("working", source="process")
        await engine.report_activity("working", source="process")
        assert len(engine._ml_logger.calls) == 3

    async def test_no_logger_attached_does_not_raise(
        self, mock_hue, mock_hue_v2, mock_ws,
    ):
        """If ml_logger isn't injected (test bootstraps that omit it),
        the engine still accepts process reports without errors."""
        eng = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
        )
        # _ml_logger defaults to None on construction; do not attach one.
        await eng.report_activity("working", source="process")
        assert eng.current_mode == "working"


class TestZonePostureRule:
    """Rule gates and dwell for the zone+posture → relax actuation."""

    @pytest.fixture
    def engine(self, mock_hue, mock_hue_v2, mock_ws):
        eng = AutomationEngine(
            hue=mock_hue,
            hue_v2=mock_hue_v2,
            ws_manager=mock_ws,
        )
        eng._ml_logger = _FakeMLLogger()
        eng._camera_service = _FakeCamera(zone="bed", posture="reclined")
        return eng

    # Thursday (weekday) 8pm — past evening_start_hour, eligible
    EVENING = datetime(2026, 4, 16, 20, 0, tzinfo=TZ)
    # Thursday 10am — morning, NOT eligible
    WEEKDAY_MORNING = datetime(2026, 4, 16, 10, 0, tzinfo=TZ)
    # Saturday 2pm — weekend afternoon, eligible
    WEEKEND_AFTERNOON = datetime(2026, 4, 18, 14, 0, tzinfo=TZ)

    async def _tick(self, engine, now, dwell_offset_seconds=0):
        """Run the rule at ``now`` with the dwell timer started in the past."""
        if dwell_offset_seconds > 0:
            engine._zone_posture_reclined_since = (
                now - timedelta(seconds=dwell_offset_seconds)
            )
        await engine._evaluate_zone_posture_rule(now)

    async def test_actuates_by_default_after_dwell(self, engine):
        """All gates pass, dwell met — rule actuates (default flipped True
        after the in-bed-watching-TV scenario surfaced)."""
        await self._tick(engine, self.EVENING, dwell_offset_seconds=301)
        calls = engine._ml_logger.calls
        assert len(calls) == 1
        assert calls[0]["decision_source"] == "zone_posture_rule"
        assert calls[0]["predicted_mode"] == "relax"
        assert calls[0]["applied"] is True
        assert engine.manual_override is True
        assert engine.override_mode == "relax"

    async def test_recent_process_working_vetoes_fire(self, engine):
        """Process attendance veto: PC reported `working` <10 min ago means
        the user is at the desk, not actually settling in. Dwell met but
        the fire is suppressed, the dwell timer resets, the refractory
        stamp is NOT burned (so the rule can fire fresh once attendance
        clears + 120s of pure bed-reclined elapse). Closes the 2026-05-12
        21:34 incident where the rule mis-fired while user was at PC.

        Note: is_recent_process_working() uses wall-clock datetime.now(),
        not the ``now`` arg passed into the rule. So _last_process_working_at
        must be anchored to real time, not the EVENING fixture.
        """
        engine._last_process_working_at = (
            datetime.now(tz=TZ) - timedelta(minutes=5)
        )
        assert engine.is_recent_process_working() is True

        await self._tick(engine, self.EVENING, dwell_offset_seconds=301)

        # No fire, no ml_decisions row, no override.
        assert engine._ml_logger.calls == []
        assert engine.manual_override is False
        # Dwell reset — a fresh window is required after attendance clears.
        assert engine._zone_posture_reclined_since is None
        # Refractory stamp NOT burned — the rule isn't locked out for 4h
        # on a vetoed fire (feedback_rule_refractory_burn_pattern.md).
        assert engine._zone_posture_last_fired_at is None

    async def test_stale_process_working_does_not_veto(self, engine):
        """Process working >10 min ago is stale — veto stands down and
        the rule fires normally. Regression guard: the veto is conditional
        on a fresh attendance signal, not a blanket suppression."""
        engine._last_process_working_at = (
            datetime.now(tz=TZ) - timedelta(minutes=30)
        )
        assert engine.is_recent_process_working() is False

        await self._tick(engine, self.EVENING, dwell_offset_seconds=301)

        assert len(engine._ml_logger.calls) == 1
        assert engine._ml_logger.calls[0]["predicted_mode"] == "relax"
        assert engine.override_mode == "relax"

    async def test_shadow_mode_when_apply_flag_false(self, engine):
        """settings.ZONE_POSTURE_RULE_APPLY=False → log only, no actuation.

        Regression guard for the shadow-mode escape hatch — ops can still
        flip the flag off in .env if the rule misfires in production.
        """
        with patch(
            "backend.services.automation_engine.settings.ZONE_POSTURE_RULE_APPLY",
            False,
        ):
            await self._tick(engine, self.EVENING, dwell_offset_seconds=301)
        assert engine.manual_override is False
        assert engine._ml_logger.calls[0]["applied"] is False

    async def test_projector_from_bed_does_not_trigger(self, engine):
        """Sitting up in bed to watch the projector: zone=bed but upright."""
        engine._camera_service = _FakeCamera(zone="bed", posture="upright")
        await self._tick(engine, self.EVENING, dwell_offset_seconds=301)
        assert engine._ml_logger.calls == []
        assert engine._zone_posture_reclined_since is None

    async def test_desk_zone_does_not_trigger(self, engine):
        engine._camera_service = _FakeCamera(zone="desk", posture="upright")
        await self._tick(engine, self.EVENING, dwell_offset_seconds=301)
        assert engine._ml_logger.calls == []

    async def test_ineligible_mode_does_not_trigger(self, engine):
        """Gaming / watching / sleeping etc. block the rule."""
        await engine.report_activity("gaming", source="pc_agent")
        await self._tick(engine, self.EVENING, dwell_offset_seconds=301)
        assert engine._ml_logger.calls == []

    async def test_non_social_override_suppresses(self, engine):
        """Any override OTHER than social blocks the rule unconditionally."""
        await engine.set_manual_override("gaming")
        await self._tick(engine, self.EVENING, dwell_offset_seconds=301)
        assert engine._ml_logger.calls == []
        assert engine._zone_posture_reclined_since is None

    async def test_fresh_social_override_suppresses(self, engine):
        """Social override younger than SOCIAL_MIN_AGE_SECONDS = fresh user
        intent. Rule respects it and stands down."""
        await engine.set_manual_override("social")
        # Override is 10 min old — under the 30-min min-age threshold.
        engine._override_time = self.EVENING - timedelta(minutes=10)
        await self._tick(engine, self.EVENING, dwell_offset_seconds=301)
        assert engine._ml_logger.calls == []
        assert engine._zone_posture_reclined_since is None

    async def test_old_social_override_can_be_superseded(self, engine):
        """Social override ≥SOCIAL_MIN_AGE old + bed-reclined dwell met:
        rule supersedes (covers the 'guest left, host stayed in social
        and went to bed' pattern observed 6× in 30 days)."""
        await engine.set_manual_override("social")
        # Backdate the override so it's 1h old — past the 30-min gate.
        engine._override_time = self.EVENING - timedelta(hours=1)
        # Social uses the longer 180s dwell, not 120s.
        await self._tick(engine, self.EVENING, dwell_offset_seconds=181)
        assert len(engine._ml_logger.calls) == 1
        assert engine._ml_logger.calls[0]["predicted_mode"] == "relax"
        assert engine._ml_logger.calls[0]["factors"]["effective_mode"] == "social"
        assert engine.override_mode == "relax"

    async def test_old_social_override_respects_longer_dwell(self, engine):
        """Past the social min-age gate, the 180s dwell still applies —
        a brief lie-down (120s) under stale social shouldn't trip."""
        await engine.set_manual_override("social")
        engine._override_time = self.EVENING - timedelta(hours=1)
        # 130s dwell — would trip under 120s but not 180s
        await self._tick(engine, self.EVENING, dwell_offset_seconds=130)
        assert engine._ml_logger.calls == []
        # Timer is set, waiting for more dwell
        assert engine._zone_posture_reclined_since is not None

    async def test_morning_does_not_trigger(self, engine):
        """Weekday morning: reclined on bed means 'still sleeping', not relax."""
        await self._tick(engine, self.WEEKDAY_MORNING, dwell_offset_seconds=301)
        assert engine._ml_logger.calls == []

    async def test_weekend_afternoon_triggers(self, engine):
        """Sat/Sun afternoon: eligible even though not 'evening'."""
        await self._tick(
            engine, self.WEEKEND_AFTERNOON, dwell_offset_seconds=301
        )
        assert len(engine._ml_logger.calls) == 1
        assert engine._ml_logger.calls[0]["factors"]["trigger"] == "weekend_afternoon"

    async def test_dwell_not_met_does_not_trigger(self, engine):
        """Under the 5-min threshold: start timer, don't fire yet."""
        await self._tick(engine, self.EVENING, dwell_offset_seconds=60)
        assert engine._ml_logger.calls == []
        # Timer is set, waiting for more time to elapse
        assert engine._zone_posture_reclined_since is not None

    async def test_refractory_suppresses_refire(self, engine):
        """Recent fire (within override_timeout_hours) blocks re-fire."""
        engine._zone_posture_last_fired_at = self.EVENING - timedelta(hours=1)
        await self._tick(engine, self.EVENING, dwell_offset_seconds=301)
        assert engine._ml_logger.calls == []

    async def test_conditions_breaking_resets_dwell(self, engine):
        """If posture flips mid-dwell, timer resets."""
        # Start dwell with good conditions
        engine._zone_posture_reclined_since = self.EVENING - timedelta(minutes=3)
        # Conditions break (user sat up)
        engine._camera_service = _FakeCamera(zone="bed", posture="upright")
        await engine._evaluate_zone_posture_rule(self.EVENING)
        assert engine._zone_posture_reclined_since is None

    async def test_stamp_set_before_set_manual_override_raises(self, engine):
        """Pre-fix bug: if set_manual_override raises (transient Hue error,
        broadcast failure, etc.), the rule's stamp assign + persist never
        run, so gate 2 keeps letting the rule re-fire on every dwell window
        within the supposed 4h refractory.

        Post-fix: stamp is committed BEFORE set_manual_override, so even
        when it raises, gate 2 holds.
        """
        async def _boom(*args, **kwargs):
            raise RuntimeError("simulated transient hue failure")

        engine.set_manual_override = _boom

        with pytest.raises(RuntimeError):
            await self._tick(engine, self.EVENING, dwell_offset_seconds=301)

        # The stamp must be in-memory despite the raise.
        assert engine._zone_posture_last_fired_at is not None

    async def test_gate_2_holds_after_set_manual_override_raises(self, engine):
        """End-to-end: after the rule's first fire raises mid-set_manual_override,
        a second tick within the refractory window should still suppress.
        """
        original_set_override = engine.set_manual_override

        async def _boom(*args, **kwargs):
            raise RuntimeError("simulated transient failure")

        engine.set_manual_override = _boom
        with pytest.raises(RuntimeError):
            await self._tick(engine, self.EVENING, dwell_offset_seconds=301)

        # Restore so the next call wouldn't raise — but gate 2 should still
        # short-circuit before reaching it.
        engine.set_manual_override = original_set_override
        engine._ml_logger.calls.clear()

        # Second tick a few minutes later, conditions still met, dwell hit.
        later = self.EVENING + timedelta(minutes=5)
        await self._tick(engine, later, dwell_offset_seconds=301)

        # Gate 2 should have suppressed: no new ml_decision row, no new fire.
        assert engine._ml_logger.calls == []


# ---------------------------------------------------------------------------
# Presence attribution on rule-fire ml_decisions (Commit 3 of multi-cam fusion)
# ---------------------------------------------------------------------------

class _FakePresenceFusion:
    """Minimal stand-in for PresenceFusion that returns a fixed sources dict."""

    def __init__(self, sources: dict) -> None:
        self._sources = sources

    def get_sources(self) -> dict:
        return self._sources


class TestPresenceAttribution:
    """``_attach_presence_attribution`` stamps zone_source / posture_source.

    The fusion-lane-auditor keys on these factors to confirm both presence
    sources (Latitude + desktop) are contributing to actual mode decisions,
    not just heartbeating into the camera lane.
    """

    def test_no_op_without_presence_fusion(self, engine):
        factors: dict = {}
        engine._attach_presence_attribution(
            factors, zone="bed", posture="reclined",
        )
        assert factors == {}

    def test_stamps_latitude_for_bed_reclined(self, engine):
        engine._presence_fusion = _FakePresenceFusion({
            "latitude": {
                "zone": "bed", "posture": "reclined", "fresh": True,
            },
            "desktop": {
                "zone": None, "posture": None, "fresh": False,
            },
        })
        factors: dict = {}
        engine._attach_presence_attribution(
            factors, zone="bed", posture="reclined",
        )
        assert factors["zone_source"] == "latitude"
        assert factors["posture_source"] == "latitude"

    def test_stamps_desktop_for_slouched(self, engine):
        engine._presence_fusion = _FakePresenceFusion({
            "latitude": {
                "zone": "desk", "posture": "upright", "fresh": True,
            },
            "desktop": {
                "zone": None, "posture": "slouched", "fresh": True,
            },
        })
        factors: dict = {}
        engine._attach_presence_attribution(
            factors, zone="desk", posture="slouched",
        )
        assert factors["zone_source"] == "latitude"
        assert factors["posture_source"] == "desktop"

    def test_stale_source_not_picked(self, engine):
        engine._presence_fusion = _FakePresenceFusion({
            "latitude": {
                "zone": "bed", "posture": "reclined", "fresh": False,
            },
        })
        factors: dict = {}
        engine._attach_presence_attribution(
            factors, zone="bed", posture="reclined",
        )
        assert factors["zone_source"] is None
        assert factors["posture_source"] is None

    def test_helper_survives_broken_presence_fusion(self, engine):
        class _Broken:
            def get_sources(self):
                raise RuntimeError("boom")

        engine._presence_fusion = _Broken()
        factors: dict = {}
        # Helper must swallow exceptions so a broken fusion never
        # destabilizes the rule fire that's calling it.
        engine._attach_presence_attribution(
            factors, zone="bed", posture="reclined",
        )
        assert factors == {}

    def test_skips_keys_when_value_is_none(self, engine):
        """Caller can omit zone or posture; only requested keys get stamped."""
        engine._presence_fusion = _FakePresenceFusion({
            "latitude": {
                "zone": "bed", "posture": "reclined", "fresh": True,
            },
        })
        factors: dict = {}
        engine._attach_presence_attribution(factors, posture="reclined")
        assert "zone_source" not in factors
        assert factors["posture_source"] == "latitude"


# ---------------------------------------------------------------------------
# Zone + posture overlay — watching-mode per-light brightness shaping
# ---------------------------------------------------------------------------

class TestZonePostureOverlay:
    """Per-light overlay tuning for watching+zone+posture combinations."""

    def _night_watching_state(self):
        # Matches the ACTIVITY_LIGHT_STATES["watching"]["night"] baseline.
        return {
            "1": {"on": True, "bri": 45, "ct": 454},
            "2": {"on": True, "bri": 20, "ct": 454},
            "3": {"on": False, "bri": 1},
            "4": {"on": False, "bri": 1},
        }

    def test_bed_reclined_night_lowers_l1_and_l2(self, engine):
        """Reclined in bed at night → L1 and L2 drop below baseline."""
        # Only exercise the historical calculation with a supplied pair.
        engine._current_zone_posture = lambda: ("bed", "reclined")
        out = engine._apply_zone_overlay(self._night_watching_state(), "watching", "night")
        assert out["1"]["bri"] == 25  # below baseline 45
        assert out["2"]["bri"] == 8   # below baseline 20
        # Kitchen L3/L4 untouched — still off.
        assert out["3"]["on"] is False
        assert out["4"]["on"] is False

    def test_bed_upright_night_unchanged(self, engine):
        """Upright in bed (sitting up, football game) → baseline preserved."""
        engine._camera_service = _FakeCamera(zone="bed", posture="upright")
        baseline = self._night_watching_state()
        out = engine._apply_zone_overlay(baseline, "watching", "night")
        assert out["1"]["bri"] == baseline["1"]["bri"]
        assert out["2"]["bri"] == baseline["2"]["bri"]

    def test_bed_reclined_day_unchanged(self, engine):
        """Day period has no reclined target — natural light handles it."""
        # Only exercise the historical calculation with a supplied pair.
        engine._current_zone_posture = lambda: ("bed", "reclined")
        baseline = {
            "1": {"on": True, "bri": 80, "ct": 320},
            "2": {"on": True, "bri": 70, "ct": 370},
        }
        out = engine._apply_zone_overlay(baseline, "watching", "day")
        assert out["1"]["bri"] == 80
        assert out["2"]["bri"] == 70

    def test_posture_none_does_not_lower(self, engine):
        """Face-only sessions (posture=None) fall through — never assume reclined."""
        engine._camera_service = _FakeCamera(zone="bed", posture=None)
        baseline = self._night_watching_state()
        out = engine._apply_zone_overlay(baseline, "watching", "night")
        assert out["1"]["bri"] == baseline["1"]["bri"]
        assert out["2"]["bri"] == baseline["2"]["bri"]

    def test_desk_lift_still_works(self, engine):
        """Regression — desk branch continues to raise L2 above dim baseline."""
        engine._camera_service = _FakeCamera(zone="desk", posture="upright")
        state = {
            "1": {"on": True, "bri": 45, "ct": 454},
            "2": {"on": True, "bri": 20, "ct": 454},
        }
        out = engine._apply_zone_overlay(state, "watching", "night")
        assert out["2"]["bri"] == 70  # zone_bri_by_period[night]

    def test_stale_commit_ignored(self, engine):
        """Commit older than the freshness window is treated as missing.

        Regression for the morning-after-sleep case: bed/reclined committed
        before sleeping must not drive the next day's lighting decisions.
        """
        stale = datetime.now(timezone.utc) - timedelta(hours=2)
        engine._camera_service = _FakeCameraWithFreshness(
            zone="bed",
            posture="reclined",
            zone_committed_at=stale,
            posture_committed_at=stale,
        )
        baseline = self._night_watching_state()
        out = engine._apply_zone_overlay(baseline, "watching", "night")
        # Stale → treated as no data → bed+reclined branch must NOT fire.
        assert out["1"]["bri"] == baseline["1"]["bri"]
        assert out["2"]["bri"] == baseline["2"]["bri"]

    def test_recent_raw_bed_cannot_lower_watching_lights(self, engine):
        recent = datetime.now(timezone.utc)
        engine._camera_service = _FakeCameraWithFreshness(
            zone="bed", posture="reclined", zone_committed_at=recent,
            posture_committed_at=recent,
        )
        original = self._night_watching_state()
        assert engine._apply_zone_overlay(dict(original), "watching", "night") == original

    def test_bed_reclined_lowers_in_working_mode(self, engine):
        """Historical paired input — lower L1/L2 even when mode=working.

        Regression: previously _apply_zone_overlay was watching-only, so
        a watching→working flip while reclined snapped L2 to working's
        bright ambient (~bri 173).

        Working takes the readable-floor table (L2=35 at night) — terminal
        text needs to be legible. Watching/relax/idle take the
        watching-projector dim (L2=8 at night).
        """
        # Only exercise the historical calculation with a supplied pair.
        engine._current_zone_posture = lambda: ("bed", "reclined")
        state = {
            "1": {"on": True, "bri": 60, "ct": 2270},
            "2": {"on": True, "bri": 130, "ct": 2700},
        }
        out = engine._apply_zone_overlay(state, "working", "night")
        assert out["1"]["bri"] == 25
        assert out["2"]["bri"] == 35

    def test_bed_reclined_lowers_in_relax_and_idle(self, engine):
        """Reclined-lower applies across non-task modes."""
        # Only exercise the historical calculation with a supplied pair.
        engine._current_zone_posture = lambda: ("bed", "reclined")
        state = {
            "1": {"on": True, "bri": 80, "ct": 454},
            "2": {"on": True, "bri": 60, "ct": 454},
        }
        for mode in ("relax", "idle", "social"):
            out = engine._apply_zone_overlay(state, mode, "night")
            assert out["1"]["bri"] == 25
            assert out["2"]["bri"] == 8

    def test_bed_reclined_sleeping_passes_through(self, engine):
        """Sleeping baseline is already below the reclined targets — no-op."""
        # Only exercise the historical calculation with a supplied pair.
        engine._current_zone_posture = lambda: ("bed", "reclined")
        state = {
            "1": {"on": True, "bri": 20, "ct": 454},
            "2": {"on": True, "bri": 5, "ct": 454},
        }
        out = engine._apply_zone_overlay(state, "sleeping", "night")
        assert out == state

    def test_desk_lift_only_for_watching(self, engine):
        """Desk lift stays watching-only — working at desk uses its own ambient."""
        engine._camera_service = _FakeCamera(zone="desk", posture="upright")
        state = {
            "1": {"on": True, "bri": 60, "ct": 2270},
            "2": {"on": True, "bri": 130, "ct": 2700},
        }
        out = engine._apply_zone_overlay(state, "working", "night")
        assert out == state


# ---------------------------------------------------------------------------
# Screen-sync posture-aware brightness cap
# ---------------------------------------------------------------------------

class TestScreenSyncPostureCap:
    """MODE_ZONE_MAX_BRIGHTNESS entries are keyed by light id."""

    def test_exact_posture_match_wins_per_light(self):
        from backend.services.screen_sync import MODE_ZONE_MAX_BRIGHTNESS
        assert MODE_ZONE_MAX_BRIGHTNESS[("watching", "bed", "reclined", "2")] == 25
        assert MODE_ZONE_MAX_BRIGHTNESS[("watching", "bed", "upright",  "2")] == 60
        # L5 caps are stepped down because the clear housing reads brighter.
        assert MODE_ZONE_MAX_BRIGHTNESS[("watching", "bed", "reclined", "5")] == 20
        assert MODE_ZONE_MAX_BRIGHTNESS[("watching", "bed", "upright",  "5")] == 50

    def test_desk_entry_preserved(self):
        from backend.services.screen_sync import MODE_ZONE_MAX_BRIGHTNESS
        assert MODE_ZONE_MAX_BRIGHTNESS[("watching", "desk", "day", "2")] == 180
        assert MODE_ZONE_MAX_BRIGHTNESS[("watching", "desk", "night", "2")] == 110
        assert MODE_ZONE_MAX_BRIGHTNESS[("watching", "desk", "2")] == 120


# ---------------------------------------------------------------------------
# Runtime-tunable watching-posture overrides
# ---------------------------------------------------------------------------

class TestWatchingPostureRuntimeTuning:
    """Settings-page sliders update screen-sync caps + engine L1 at runtime."""

    def test_screen_sync_cap_override_wins(self, mock_hue):
        sync = ScreenSyncService(mock_hue, target_light_ids=["2", "5"])
        # Default from hardcoded dict (L2 reclined cap = 25).
        assert sync.get_cap("watching", "2", "bed", "reclined") == 25
        # Override — settings slider dropped L2's reclined cap to 10.
        sync.set_cap_override("watching", "bed", "reclined", 10)
        assert sync.get_cap("watching", "2", "bed", "reclined") == 10
        # L5's parallel entry is untouched.
        assert sync.get_cap("watching", "5", "bed", "reclined") == 20
        # Sibling entries untouched.
        assert sync.get_cap("watching", "2", "bed", "upright") == 60
        assert sync.get_cap("watching", "2", "desk", "upright") == 120
        assert sync.get_cap("watching", "2", "desk", "upright", period="night") == 110

    def test_screen_sync_cap_fallback_order(self, mock_hue):
        sync = ScreenSyncService(mock_hue, target_light_ids=["2", "5"])
        # Posture missing — falls back through period-specific, then generic zone cap.
        assert sync.get_cap("watching", "2", "desk", None, period="day") == 180
        assert sync.get_cap("watching", "2", "desk", None, period="night") == 110
        assert sync.get_cap("watching", "2", "desk", None) == 120
        # Mode-only fallback (L2 working has no entry → default).
        assert sync.get_cap("working", "2", None, None) > 0

    def test_engine_l1_override_scales_reclined_night(self, engine):
        # Only exercise the historical calculation with a supplied pair.
        engine._current_zone_posture = lambda: ("bed", "reclined")
        state = {
            "1": {"on": True, "bri": 45, "ct": 454},
            "2": {"on": True, "bri": 20, "ct": 454},
        }
        engine.set_bed_reclined_l1_night(10)
        out = engine._apply_zone_overlay(state, "watching", "night")
        assert out["1"]["bri"] == 10  # night ratio = 1.0

    def test_engine_l1_override_scales_evening(self, engine):
        # Only exercise the historical calculation with a supplied pair.
        engine._current_zone_posture = lambda: ("bed", "reclined")
        state = {
            "1": {"on": True, "bri": 65, "ct": 400},
            "2": {"on": True, "bri": 40, "ct": 400},
        }
        engine.set_bed_reclined_l1_night(20)
        out = engine._apply_zone_overlay(state, "watching", "evening")
        # evening ratio = 1.8 → 20 * 1.8 = 36
        assert out["1"]["bri"] == 36

    def test_engine_l1_override_clamps(self, engine):
        engine.set_bed_reclined_l1_night(999)
        assert engine._bed_reclined_l1_night == 100
        engine.set_bed_reclined_l1_night(-5)
        assert engine._bed_reclined_l1_night == 1


# ---------------------------------------------------------------------------
# Process source device ownership — process reports from different machines
# should not all count as the same owner. This lets fresh Latitude/TV watching
# beat stale desktop gaming, while stale desktop work cannot demote an active
# Latitude watching session just because both reports use source="process".
# ---------------------------------------------------------------------------

class TestProcessSourceDeviceOwnership:
    async def test_latitude_watching_displaces_stale_desktop_gaming(self, engine):
        stale = datetime.now(tz=TZ) - timedelta(seconds=SOURCE_STALE_SECONDS + 60)
        engine._current_mode = "gaming"
        engine._current_game = "rust"
        engine._mode_source = "process"
        engine._mode_source_key = "process:desktop"
        engine._last_mode_source_report_at["process:desktop"] = stale

        await engine.report_activity(
            mode="watching",
            source="process",
            factors=[
                {"key": "device", "value": "latitude"},
                {"key": "foreground_kind", "value": "media"},
            ],
        )

        assert engine.current_mode == "watching"
        assert engine.current_game is None
        assert engine._mode_source_key == "process:latitude"

    async def test_desktop_working_does_not_demote_fresh_latitude_watching(self, engine):
        recent = datetime.now(tz=TZ) - timedelta(seconds=5)
        engine._current_mode = "watching"
        engine._mode_source = "process"
        engine._mode_source_key = "process:latitude"
        engine._last_mode_source_report_at["process:latitude"] = recent

        await engine.report_activity(
            mode="working",
            source="process",
            factors=[
                {"key": "device", "value": "desktop"},
                {"key": "foreground_kind", "value": "dev"},
            ],
        )

        assert engine.current_mode == "watching"
        assert engine._mode_source_key == "process:latitude"
        assert engine._last_mode_source_report_at["process:desktop"] is not None

# ---------------------------------------------------------------------------
# is_at_desk_fresh — camera-aware veto helper
# ---------------------------------------------------------------------------


class _FakeEnabledCamera:
    """Camera stub with the ``enabled`` flag the helper checks."""

    def __init__(
        self,
        zone=None,
        enabled=True,
        zone_committed_at=None,
        posture=None,
        posture_committed_at=None,
    ):
        self.zone = zone
        self.enabled = enabled
        self.zone_committed_at = zone_committed_at
        self.posture = posture
        self.posture_committed_at = posture_committed_at


class TestIsAtDeskFresh:
    """``is_at_desk_fresh`` is the camera-veto used by autonomous mode-setters."""

    def test_no_camera_returns_false(self, engine):
        engine._camera_service = None
        assert engine.is_at_desk_fresh() is False

    def test_disabled_camera_returns_false(self, engine):
        engine._camera_service = _FakeEnabledCamera(zone="desk", enabled=False)
        assert engine.is_at_desk_fresh() is False

    def test_zone_bed_returns_false(self, engine):
        recent = datetime.now(timezone.utc) - timedelta(seconds=5)
        engine._camera_service = _FakeEnabledCamera(
            zone="bed", enabled=True, zone_committed_at=recent,
        )
        assert engine.is_at_desk_fresh() is False

    def test_zone_none_returns_false(self, engine):
        engine._camera_service = _FakeEnabledCamera(zone=None, enabled=True)
        assert engine.is_at_desk_fresh() is False

    def test_zone_desk_fresh_returns_true(self, engine):
        recent = datetime.now(timezone.utc) - timedelta(seconds=5)
        engine._camera_service = _FakeEnabledCamera(
            zone="desk", enabled=True, zone_committed_at=recent,
        )
        assert engine.is_at_desk_fresh() is True

    def test_zone_desk_stale_returns_false(self, engine):
        # Past the freshness window (>60s default) → treated as no data.
        stale = datetime.now(timezone.utc) - timedelta(minutes=10)
        engine._camera_service = _FakeEnabledCamera(
            zone="desk", enabled=True, zone_committed_at=stale,
        )
        assert engine.is_at_desk_fresh() is False

    def test_camera_without_timestamp_falls_through(self, engine):
        """Plain stubs without commit timestamps bypass the freshness gate.

        Mirrors the same back-compat behavior as ``_fresh_camera_attr`` so
        legacy fakes don't have to grow timestamp surfaces.
        """
        engine._camera_service = _FakeCamera(zone="desk")
        engine._camera_service.enabled = True  # add enabled flag
        assert engine.is_at_desk_fresh() is True


# ---------------------------------------------------------------------------
# _apply_mode dedup — force_resend gates the cache-clear so periodic reapplies
# can no-op via dedup. Regression guard against the "every 60s, all lights
# rewritten" churn that filled light_adjustments at ~4 rows/min/light.
# ---------------------------------------------------------------------------


class TestApplyModeDedup:

    @staticmethod
    def _wrap_set_light(mock_hue) -> list[str]:
        """Wrap mock_hue.set_light to append every called light_id to a list."""
        calls: list[str] = []
        original = mock_hue.set_light

        async def counting(lid, state):
            calls.append(str(lid))
            return await original(lid, state)

        mock_hue.set_light = counting
        return calls

    async def _prime_working(self, engine, mock_hue):
        engine._current_mode = "working"
        engine._now = lambda: datetime(2026, 4, 13, 10, 0, tzinfo=TZ)
        assert engine.effective_mode == "working"
        calls = self._wrap_set_light(mock_hue)
        await engine._apply_mode("working", force_resend=True)
        assert calls, "The initial apply must reach the bridge before testing deduplication"
        calls.clear()
        return calls

    async def test_reapply_with_force_resend_false_is_noop(self, engine, mock_hue):
        calls = await self._prime_working(engine, mock_hue)
        await engine._apply_mode("working", force_resend=False)
        assert calls == [], (
            f"reapply with force_resend=False wrote to {calls}; dedup is broken"
        )

    async def test_force_resend_true_writes_after_no_state_change(self, engine, mock_hue):
        calls = await self._prime_working(engine, mock_hue)
        # force_resend=True bypasses dedup even when state hasn't changed.
        await engine._apply_mode("working", force_resend=True)
        assert len(calls) > 0

    async def test_default_force_resend_is_false(self, engine, mock_hue):
        calls = await self._prime_working(engine, mock_hue)
        await engine._apply_mode("working")  # no kwarg → default False
        assert calls == []

    async def test_same_mode_report_does_not_thrash_bridge(
        self, engine, mock_hue,
    ):
        """Regression test for the 2026-05-06 L2 churn audit.

        report_activity used to call _apply_mode(force_resend=True)
        unconditionally, which cleared _last_applied_per_light on every
        PC-agent heartbeat and produced ~3.5 no-op bridge writes per
        minute on L2 (logged with bri_before=null because the cache had
        just been wiped). The fix gates force_resend on
        old_mode != mode — same-mode heartbeats now ride the per-light
        dedup, so identical-state writes are suppressed. This test locks
        in that invariant.
        """
        # First report establishes the mode and pre-populates the cache
        # (the very first apply will go to the bridge — that's the one
        # legitimate write at session start).
        await engine.report_activity("working", source="process")

        # Wrap and count subsequent bridge writes only.
        calls = self._wrap_set_light(mock_hue)

        # Three same-mode heartbeats — what the PC agent does at 5s
        # cadence in steady state. With the fix, none of them should
        # reach the bridge (state hasn't changed, dedup catches them).
        await engine.report_activity("working", source="process")
        await engine.report_activity("working", source="process")
        await engine.report_activity("working", source="process")

        assert calls == [], (
            f"same-mode heartbeats wrote to {calls}; force_resend should be "
            f"False on no-mode-change reports so the dedup cache is preserved"
        )

    @patch("backend.services.automation_engine.datetime")
    async def test_confirmed_general_idle_heartbeats_do_not_thrash_bridge(
        self, mock_dt, engine, mock_hue,
    ):
        now = datetime(2026, 8, 18, 3, 0, tzinfo=TZ)
        mock_dt.now.return_value = now
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        engine._home_awake_confirmed = True

        await engine.report_activity("idle", source="process")
        calls = self._wrap_set_light(mock_hue)

        await engine.report_activity("idle", source="process")
        await engine.report_activity("idle", source="process")
        await engine.report_activity("idle", source="process")

        assert calls == [], (
            "confirmed General idle heartbeats should remain dedup-friendly"
        )

    async def test_mode_change_report_still_invalidates_cache(
        self, engine, mock_hue,
    ):
        """Counterpart to the above — when the mode actually changes,
        force_resend must still be True so any bridge drift accumulated
        during the prior mode (effects, external writes, override
        releases) gets re-corrected on the transition."""
        await engine.report_activity("working", source="process")

        calls = self._wrap_set_light(mock_hue)

        # Real mode change: working → gaming. Cache should be cleared,
        # bridge should receive new state.
        await engine.report_activity("gaming", source="process")

        assert len(calls) > 0, (
            "mode change should invalidate the cache and write new state "
            "to the bridge"
        )

    async def test_apply_mode_primes_screen_sync_with_final_state(
        self, engine,
    ):
        """Screen sync should start from the computed night baseline."""

        class _FakeScreenSync:
            def __init__(self) -> None:
                self.calls = []
                self.last_color_at = None
                self.target_lights = ["2", "5"]

            def prime_from_mode_state(self, mode, period, states) -> None:
                self.calls.append((mode, period, states))

        sync = _FakeScreenSync()
        engine._screen_sync = sync
        engine._get_time_period = lambda now=None: "night"

        # Direct actuation must use the currently owned effective mode.
        engine._current_mode = "watching"
        assert engine.effective_mode == "watching"
        await engine._apply_mode("watching", force_resend=True)

        assert sync.calls
        mode, period, states = sync.calls[-1]
        assert mode == "watching"
        assert period == "night"
        assert states["2"]["bri"] == 20
        assert states["5"]["bri"] == 12

    async def test_apply_mode_preserves_winddown_ramp_from_one_clock_sample(
        self, engine,
    ):
        """20:39 evening still interpolates Watching while sampling once."""

        class _FakeScreenSync:
            def __init__(self) -> None:
                self.calls = []
                self.last_color_at = None
                self.target_lights = ["2", "5"]

            def prime_from_mode_state(self, mode, period, states) -> None:
                self.calls.append((mode, period, states))

        fixed_now = datetime(2026, 8, 18, 20, 39, tzinfo=TZ)
        clock = MagicMock(return_value=fixed_now)
        engine._now = clock
        sync = _FakeScreenSync()
        engine._screen_sync = sync

        # Direct actuation must use the currently owned effective mode.
        engine._current_mode = "watching"
        assert engine.effective_mode == "watching"
        await engine._apply_mode("watching", force_resend=True)

        mode, period, states = sync.calls[-1]
        assert mode == "watching"
        assert period == "evening"
        assert states["2"]["bri"] == 27
        assert states["5"]["bri"] == 14
        # The physical admission fence and composed mode take separate snapshots.
        assert clock.call_count == 2

    async def test_gaming_resolver_ignores_generic_lighting_learner(
        self, monkeypatch, mock_hue, mock_hue_v2, mock_ws,
    ):
        """Gaming Director owns its palette; generic ML cannot rewrite it."""

        class _Learner:
            def get_overlay(self, mode, period, weather, *, zone=None):
                raise AssertionError("Gaming must not consult generic learner overlays")

            def has_weather_pref(self, mode, period, weather):
                raise AssertionError("Gaming must not consult generic learner weather prefs")

        class _Weather:
            def get_cached(self):
                return {"description": "clouds"}

            def get_actuator_context(self):
                return {
                    "weather": {"description": "clouds"},
                    "provenance": "station_observation",
                }

        sync = ScreenSyncService(
            hue_service=mock_hue, target_light_ids=["2", "5"],
        )
        engine = AutomationEngine(
            hue=mock_hue,
            hue_v2=mock_hue_v2,
            ws_manager=mock_ws,
            weather_service=_Weather(),
            lighting_learner=_Learner(),
            screen_sync=sync,
        )
        engine._current_mode = "gaming"
        engine._get_time_period = lambda now=None: "day"
        monkeypatch.setattr(
            AutomationEngine, "_gaming_schedule_type",
            staticmethod(lambda now: "weekday"),
        )

        await engine._apply_mode("gaming", force_resend=True)

        diagnostics = engine.get_gaming_diagnostics()
        assert diagnostics["schedule_type"] == "weekday"
        assert diagnostics["period"] == "day"
        assert set(sync._accepted_gaming_targets) == {"2", "5"}
        for light_id in ("2", "5"):
            assert sync._accepted_gaming_targets[light_id]["ct"] == 250
        assert mock_hue._lights["1"]["ct"] == 250
        assert mock_hue._lights["3"]["ct"] == 250
        assert mock_hue._lights["4"]["ct"] == 250


    async def test_non_gaming_weather_learner_remains_active(
        self, mock_hue, mock_hue_v2, mock_ws,
    ):
        """Non-Gaming modes still use learned overlays and weather fade-out."""

        class _Learner:
            def __init__(self):
                self.overlay_calls = []
                self.weather_pref_calls = []

            def get_overlay(self, mode, period, weather, *, zone=None):
                self.overlay_calls.append((mode, period, weather, zone))
                return {"1": {"bri": 150}}

            def has_weather_pref(self, mode, period, weather):
                self.weather_pref_calls.append((mode, period, weather))
                return {"1"}

        class _Weather:
            def get_cached(self):
                return {"description": "clouds"}

            def get_actuator_context(self):
                return {
                    "weather": {"description": "clouds"},
                    "provenance": "station_observation",
                }

        learner = _Learner()
        engine = AutomationEngine(
            hue=mock_hue,
            hue_v2=mock_hue_v2,
            ws_manager=mock_ws,
            weather_service=_Weather(),
            lighting_learner=learner,
        )
        engine._current_mode = "working"
        engine._get_time_period = lambda now=None: "day"

        await engine._apply_mode("working", force_resend=True)

        assert learner.overlay_calls == [("working", "day", "clouds", None)]
        assert learner.weather_pref_calls == [("working", "day", "clouds")]
        assert mock_hue._lights["1"]["bri"] == 150
        assert mock_hue._lights["3"]["bri"] == 140
        assert mock_hue._lights["4"]["bri"] == 140


# ---------------------------------------------------------------------------
# notify_camera_commit — re-apply lights when zone/posture transitions
# ---------------------------------------------------------------------------


class TestNotifyCameraCommit:
    """Verify notify_camera_commit triggers a fresh light apply.

    Repro of the 2026-05-08 01:35 EDT regression: service restart wiped
    camera state, lights settled at the working baseline (~bri 176)
    before zone/posture re-committed. The 60s periodic re-apply skips
    when manual override is on, so without this hook, lights stayed
    bright until the next mode change.
    """

    async def test_notify_writes_to_bridge_after_settled_state(
        self, engine, mock_hue,
    ):
        """The reproduction: lights are settled, manual override is on,
        camera commits zone/posture late, notify_camera_commit must
        force a re-apply so the overlay-aware state hits the bridge."""
        # Settle into working with a manual override (mirrors the live
        # 01:35 regression — mode_source=manual, no auto-reapply).
        await engine.set_manual_override("working", source="api:test")

        # Capture writes from this point forward only.
        calls: list[str] = []
        original = mock_hue.set_light

        async def counting(lid, state):
            calls.append(str(lid))
            return await original(lid, state)

        mock_hue.set_light = counting

        # Camera-commit notification — should bust dedup and re-apply.
        await engine.notify_camera_commit()

        assert len(calls) > 0, (
            "notify_camera_commit should clear the dedup cache and "
            "write to the bridge so the now-fresh zone/posture overlay "
            f"can take effect; got {calls}"
        )

    async def test_notify_no_op_when_mode_unset(self, engine, mock_hue):
        """If somehow current_mode is falsy, don't crash and don't write."""
        # Force-clear mode to simulate the very-early-startup edge case.
        engine._current_mode = None
        engine._manual_override = False
        engine._override_mode = None

        calls: list[str] = []
        original = mock_hue.set_light

        async def counting(lid, state):
            calls.append(str(lid))
            return await original(lid, state)

        mock_hue.set_light = counting

        # Should be a no-op, not an exception.
        await engine.notify_camera_commit()
        assert calls == []

    async def test_notify_uses_override_mode_when_active(
        self, engine, mock_hue,
    ):
        """current_mode resolves to the override when set — confirm the
        re-apply happens against the overridden mode, not the detected
        mode underneath."""
        # Prime PC-detected mode as gaming, then override to working.
        await engine.report_activity("gaming", source="process")
        await engine.set_manual_override("working", source="api:test")

        calls: list[tuple[str, dict]] = []
        original = mock_hue.set_light

        async def counting(lid, state):
            calls.append((str(lid), state))
            return await original(lid, state)

        mock_hue.set_light = counting

        await engine.notify_camera_commit()

        # Expect writes (force_resend=True clears dedup). The exact
        # state values are tested in TestZonePostureOverlay; here we
        # just confirm the apply ran for the override mode.
        assert len(calls) > 0


# ---------------------------------------------------------------------------
# Transit override revert respects manual override
# ---------------------------------------------------------------------------


class TestClearTransitOverrideRespectsManualOverride:
    """Regression for the in-bed-watching-TV bug: when transit lighting reverts
    after a brief camera flicker, it must reapply the EFFECTIVE (override-aware)
    mode — not the raw `_current_mode` which the PC activity detector keeps
    flooding with "working" while Anthony is reclined.

    Pre-fix path: relax override → camera flickers → transit fires (L1+L3+L4)
    → camera sees him → clear_transit_override → `_apply_mode(_current_mode)`
    snapped lights to working late_night × lux. Visible bug: bright lights
    over a relax override.
    """

    async def test_revert_uses_override_mode_when_override_active(self, engine):
        # Process detector says working; user override says relax.
        await engine.report_activity("working", source="pc_agent")
        await engine.set_manual_override("relax")
        assert engine.current_mode == "relax"
        assert engine._current_mode == "working"  # internal field stays "working"

        # Simulate transit lighting having raised L1+L3+L4.
        deadline = datetime.now(tz=TZ) + timedelta(minutes=10)
        engine._transit_light_overrides = {
            "1": deadline, "3": deadline, "4": deadline,
        }

        # Capture which mode `_apply_mode` is called with on revert.
        applied_modes: list[str] = []
        original = engine._apply_mode

        async def spy(mode, *, force_resend=False):
            applied_modes.append(mode)
            return await original(mode, force_resend=force_resend)

        engine._apply_mode = spy

        await engine.clear_transit_override()
        assert applied_modes == ["relax"], (
            f"expected revert to apply override mode 'relax', got {applied_modes}"
        )

    async def test_revert_uses_detected_mode_when_no_override(self, engine):
        # No override → revert reapplies whatever the detector reports.
        await engine.report_activity("working", source="pc_agent")
        assert engine.manual_override is False

        deadline = datetime.now(tz=TZ) + timedelta(minutes=10)
        engine._transit_light_overrides = {"1": deadline}

        applied_modes: list[str] = []
        original = engine._apply_mode

        async def spy(mode, *, force_resend=False):
            applied_modes.append(mode)
            return await original(mode, force_resend=force_resend)

        engine._apply_mode = spy

        await engine.clear_transit_override()
        assert applied_modes == ["working"]


# ---------------------------------------------------------------------------
# Log-tag uses override-aware mode. Regression for the 2026-05-11 entry #17
# false positive: light_adjustments rows stamped `mode_at_time=working` while
# carrying relax-palette HSB during a relax override. Bridge writes were
# correct (transit-revert uses `self.current_mode` at line 1500); only the
# DB log tag was wrong because `_apply_uniform` + `_apply_per_light` used
# `self._current_mode` (raw detected) instead of `self.current_mode`
# (override-aware property). Same footgun as the 4/26 incident captured in
# feedback_current_mode_field_footgun.md.
# ---------------------------------------------------------------------------


class TestLogAdjustmentTagsUseOverrideMode:
    """`log_light_adjustment(mode_at_time=...)` must match the override-aware
    `current_mode` property — i.e. mirror what was actually applied to the
    bridge — not the raw `_current_mode` detector field."""

    async def test_per_light_log_uses_override_mode_when_override_active(self, engine):
        await engine.report_activity("working", source="pc_agent")
        await engine.set_manual_override("relax")
        assert engine.current_mode == "relax"
        assert engine._current_mode == "working"

        engine._event_logger = AsyncMock()
        engine._event_logger.log_light_adjustment = AsyncMock()

        # Two differing states so the uniform short-circuit at line 1875
        # doesn't fire — we want to exercise the per-light log path.
        await engine._apply_per_light({
            "1": {"on": True, "bri": 100, "hue": 20000, "sat": 100},
            "2": {"on": True, "bri": 80, "hue": 8000, "sat": 200},
        })

        calls = engine._event_logger.log_light_adjustment.await_args_list
        assert len(calls) == 2, f"expected 2 log calls, got {len(calls)}"
        for call in calls:
            assert call.kwargs["mode_at_time"] == "relax", (
                f"log tag should be the override mode 'relax', "
                f"got {call.kwargs['mode_at_time']!r}"
            )

    async def test_uniform_log_uses_override_mode_when_override_active(self, engine):
        await engine.report_activity("working", source="pc_agent")
        await engine.set_manual_override("relax")
        assert engine.current_mode == "relax"
        assert engine._current_mode == "working"

        engine._event_logger = AsyncMock()
        engine._event_logger.log_light_adjustment = AsyncMock()

        await engine._apply_uniform(
            {"on": True, "bri": 100, "hue": 20000, "sat": 100},
        )

        calls = engine._event_logger.log_light_adjustment.await_args_list
        assert len(calls) >= 1, "expected at least one log call"
        for call in calls:
            assert call.kwargs["mode_at_time"] == "relax", (
                f"log tag should be the override mode 'relax', "
                f"got {call.kwargs['mode_at_time']!r}"
            )


# ---------------------------------------------------------------------------
# Screen-sync target protection (B3, audit 2026-05-30 syncfight-1). Screen
# sync writes L2/L5 straight to the bridge, bypassing the dedup cache; the
# mode-apply pipeline must skip those lamps while sync is fresh or it fights
# sync and the two lamps flicker. Freshness-gated so the engine reclaims them
# when sync goes quiet.
# ---------------------------------------------------------------------------


class TestScreenSyncTargetProtection:
    """`_protected_light_ids()` adds the sync target lamps while sync is
    fresh in a SCREEN_SYNC_MODE, and the apply pipeline honors that."""

    def _fake_sync(self, *, age_seconds, targets=("2", "5")):
        return SimpleNamespace(
            last_color_at=datetime.now(timezone.utc) - timedelta(seconds=age_seconds),
            target_lights=list(targets),
        )

    async def test_fresh_sync_protects_targets_in_gaming(self, engine):
        await engine.report_activity("gaming", source="pc_agent")
        engine._screen_sync = self._fake_sync(age_seconds=1.0)
        assert engine._protected_light_ids() == {"2", "5"}

        # Spy set_light (the conftest fake isn't a Mock and doesn't track L5).
        engine._hue.set_light = AsyncMock(return_value=True)
        engine._last_applied_per_light = {}  # force every light to be a write
        await engine._apply_per_light({
            "1": {"on": True, "bri": 65, "hue": 47000, "sat": 190},
            "2": {"on": True, "bri": 150, "hue": 46920, "sat": 190},
            "3": {"on": True, "bri": 40, "hue": 50000, "sat": 190},
            "4": {"on": True, "bri": 40, "hue": 50000, "sat": 190},
            "5": {"on": True, "bri": 120, "hue": 48000, "sat": 170},
        })
        written = {call.args[0] for call in engine._hue.set_light.await_args_list}
        assert "2" not in written and "5" not in written  # sync owns L2/L5
        assert {"1", "3", "4"} <= written  # ambient still applied

    async def test_stale_sync_reclaims_targets(self, engine):
        await engine.report_activity("gaming", source="pc_agent")
        engine._screen_sync = self._fake_sync(age_seconds=30.0)  # > 8s grace
        assert engine._protected_light_ids() == set()

        engine._hue.set_light = AsyncMock(return_value=True)
        engine._last_applied_per_light = {}
        await engine._apply_per_light({
            "1": {"on": True, "bri": 65, "hue": 47000, "sat": 190},
            "2": {"on": True, "bri": 150, "hue": 46920, "sat": 190},
            "5": {"on": True, "bri": 120, "hue": 48000, "sat": 170},
        })
        written = {call.args[0] for call in engine._hue.set_light.await_args_list}
        assert {"1", "2", "5"} <= written  # stale sync → engine reclaims L2/L5

    async def test_no_protection_outside_sync_modes(self, engine):
        # working is NOT a SCREEN_SYNC_MODE → a fresh sync push must not
        # protect (the engine owns the lamps in non-sync modes).
        await engine.report_activity("working", source="pc_agent")
        engine._screen_sync = self._fake_sync(age_seconds=1.0)
        assert engine._protected_light_ids() == set()

    async def test_protection_unions_manual_transit_sync(self, engine):
        await engine.report_activity("gaming", source="pc_agent")
        engine._screen_sync = self._fake_sync(age_seconds=1.0)
        engine._manual_light_overrides = {"1": datetime.now(timezone.utc)}
        engine._transit_light_overrides = {
            "3": datetime.now(timezone.utc) + timedelta(minutes=5),
        }
        # manual L1 + transit L3 + sync L2/L5
        assert engine._protected_light_ids() == {"1", "2", "3", "5"}

    async def test_uniform_automation_write_invalidates_all_sync_targets(self, engine):
        """Uniform normal-automation writes dirty both sync targets."""
        sync = ScreenSyncService(
            hue_service=engine._hue, target_light_ids=["2", "5"],
        )
        _prime_gaming_sync(sync)
        await sync.apply_color("2", 0, 0, 0, mode="gaming", period="day")
        await sync.apply_color("5", 0, 0, 0, mode="gaming", period="day")
        assert set(sync._last_sent_state) == {"2", "5"}

        engine._screen_sync = sync
        engine._current_mode = "working"
        engine._hue.set_light = AsyncMock(return_value=True)
        engine._last_applied_per_light = {}

        await engine._apply_uniform({"on": True, "bri": 160, "ct": 350})

        assert engine._hue.set_light.await_count == 6
        assert sync._last_sent_state == {}

    async def test_failed_uniform_write_preserves_sync_cache_and_retries(self, engine):
        """Failed writes preserve sync assumptions and never poison dedup."""
        sync = ScreenSyncService(
            hue_service=engine._hue, target_light_ids=["2", "5"],
        )
        _prime_gaming_sync(sync)
        await sync.apply_color("2", 0, 0, 0, mode="gaming", period="day")
        await sync.apply_color("5", 0, 0, 0, mode="gaming", period="day")
        cached = {lid: state.copy() for lid, state in sync._last_sent_state.items()}

        engine._screen_sync = sync
        engine._current_mode = "working"
        engine._hue.set_light = AsyncMock(return_value=False)
        engine._last_applied_per_light = {}

        await engine._apply_uniform({"on": True, "bri": 160, "ct": 350})

        assert engine._hue.set_light.await_count == 6
        assert sync._last_sent_state == cached
        assert engine._last_applied_per_light == {}

        engine._hue.set_light.reset_mock()
        await engine._apply_uniform({"on": True, "bri": 160, "ct": 350})
        assert engine._hue.set_light.await_count == 6

    async def test_successful_per_light_l2_write_invalidates_only_l2(self, engine):
        """A successful L2 automation write dirties only L2's sync cache."""
        sync = ScreenSyncService(
            hue_service=engine._hue, target_light_ids=["2", "5"],
        )
        _prime_gaming_sync(sync)
        await sync.apply_color("2", 0, 0, 0, mode="gaming", period="day")
        await sync.apply_color("5", 0, 0, 0, mode="gaming", period="day")

        engine._screen_sync = sync
        engine._current_mode = "working"
        engine._hue.set_light = AsyncMock(return_value=True)
        engine._last_applied_per_light = {}

        await engine._apply_per_light({
            "1": {"on": True, "bri": 80, "ct": 350},
            "2": {"on": True, "bri": 207, "hue": 46920, "sat": 180},
        })

        assert "2" not in sync._last_sent_state
        assert sync._last_sent_state["5"]["bri"] == 90

    async def test_failed_per_light_l2_write_preserves_l2_cache(self, engine):
        """A failed L2 automation write does not dirty L2's sync cache."""
        sync = ScreenSyncService(
            hue_service=engine._hue, target_light_ids=["2", "5"],
        )
        _prime_gaming_sync(sync)
        await sync.apply_color("2", 0, 0, 0, mode="gaming", period="day")
        await sync.apply_color("5", 0, 0, 0, mode="gaming", period="day")
        cached_l2 = sync._last_sent_state["2"].copy()

        engine._screen_sync = sync
        engine._current_mode = "working"
        engine._hue.set_light = AsyncMock(
            side_effect=lambda light_id, _state: light_id != "2",
        )
        engine._last_applied_per_light = {}

        await engine._apply_per_light({
            "1": {"on": True, "bri": 80, "ct": 350},
            "2": {"on": True, "bri": 207, "hue": 46920, "sat": 180},
        })

        assert sync._last_sent_state["2"] == cached_l2
        assert sync._last_sent_state["5"]["bri"] == 90

    async def test_mixed_per_light_results_invalidate_only_successful_target(self, engine):
        """Failed L2 and successful L5 writes reconcile independently."""
        sync = ScreenSyncService(
            hue_service=engine._hue, target_light_ids=["2", "5"],
        )
        _prime_gaming_sync(sync)
        await sync.apply_color("2", 0, 0, 0, mode="gaming", period="day")
        await sync.apply_color("5", 0, 0, 0, mode="gaming", period="day")
        cached_l2 = sync._last_sent_state["2"].copy()

        engine._screen_sync = sync
        engine._current_mode = "working"
        engine._hue.set_light = AsyncMock(
            side_effect=lambda light_id, _state: light_id == "5",
        )
        engine._last_applied_per_light = {}

        await engine._apply_per_light({
            "2": {"on": True, "bri": 207, "hue": 46920, "sat": 180},
            "5": {"on": True, "bri": 139, "hue": 48500, "sat": 160},
        })

        assert sync._last_sent_state["2"] == cached_l2
        assert "5" not in sync._last_sent_state

    async def test_automation_write_invalidates_only_changed_sync_targets(self, engine):
        """Automation bridge writes dirty per-light sync assumptions."""
        sync = ScreenSyncService(
            hue_service=engine._hue, target_light_ids=["2", "5"],
        )
        _prime_gaming_sync(sync)
        await sync.apply_color("2", 0, 0, 0, mode="gaming", period="day")
        await sync.apply_color("5", 0, 0, 0, mode="gaming", period="day")
        assert sync._last_sent_state["2"]["bri"] == 240
        assert sync._last_sent_state["5"]["bri"] == 90

        engine._screen_sync = sync
        engine._current_mode = "gaming"
        sync._last_color_at = datetime.now(timezone.utc) - timedelta(seconds=30)
        engine._hue.set_light = AsyncMock(return_value=True)
        engine._last_applied_per_light = {}

        # L2 is manually held and must not be touched or invalidated. Only the
        # actual normal-automation L5 write makes L5's sync cache unknown.
        engine._manual_light_overrides = {"2": datetime.now(timezone.utc)}
        await engine._apply_per_light({
            "2": {"on": True, "bri": 207, "hue": 46920, "sat": 180},
            "5": {"on": True, "bri": 139, "hue": 48500, "sat": 160},
        })

        engine._hue.set_light.assert_awaited_once()
        assert engine._hue.set_light.await_args.args[0] == "5"
        assert sync._last_sent_state["2"]["bri"] == 240
        assert "5" not in sync._last_sent_state

    async def test_working_to_gaming_reconciles_l2_l5_then_deduplicates(self, engine):
        """Mode transition writes are repaired once by the first fresh report."""
        sync = ScreenSyncService(
            hue_service=engine._hue, target_light_ids=["2", "5"],
        )
        _prime_gaming_sync(sync)
        await sync.apply_color("2", 0, 0, 0, mode="gaming", period="day")
        await sync.apply_color("5", 0, 0, 0, mode="gaming", period="day")
        sync._last_color_at = datetime.now(timezone.utc) - timedelta(seconds=30)

        engine._screen_sync = sync
        engine._current_mode = "working"
        engine._mode_source = "process"
        engine._hue.set_light = AsyncMock(return_value=True)

        # The transition's normal automation render writes its resolved gaming
        # state before fresh sync ownership exists, invalidating both targets.
        await engine.report_activity("gaming", source="process")
        assert "2" not in sync._last_sent_state
        assert "5" not in sync._last_sent_state

        engine._hue.set_light.reset_mock()
        await sync.apply_color("2", 20, 40, 220, mode="gaming", period="day")
        await sync.apply_color("5", 20, 40, 220, mode="gaming", period="day")
        repair_calls = engine._hue.set_light.await_args_list
        assert len(repair_calls) == 2
        repaired = {call.args[0]: call.args[1] for call in repair_calls}
        assert repaired["2"]["bri"] == sync._accepted_gaming_targets["2"]["bri"]
        assert repaired["5"]["bri"] == sync._accepted_gaming_targets["5"]["bri"]
        assert engine._protected_light_ids() == {"2", "5"}

        repaired_at = sync.last_color_at
        engine._hue.set_light.reset_mock()
        await sync.apply_color("2", 255, 255, 255, mode="gaming", period="day")
        await sync.apply_color("5", 255, 255, 255, mode="gaming", period="day")
        engine._hue.set_light.assert_not_awaited()
        assert sync.last_color_at is not None
        assert repaired_at is not None
        assert sync.last_color_at >= repaired_at


# ---------------------------------------------------------------------------
# Transit override + kitchen-pair atomicity. Regression guard for the
# 2026-05-09 21:44 ET Check J warn: 21 solo-L3 writes / zero L4 writes over
# 11 min while L4 had a manual brightness stamp. Two intertwined bugs:
#   (1) _prune_expired_transit_overrides removed _transit_light_overrides
#       entries on deadline expiry but left _last_applied_per_light populated
#       with transit values, so the next reconcile dedup-skipped on stale data.
#   (2) apply_transit_override wrote to L3 and L4 even when one was manually
#       stamped; the next _apply_per_light filter then re-protected only the
#       stamped one, splitting the kitchen pair.
# ---------------------------------------------------------------------------


class TestTransitOverrideKitchenPair:
    """Atomicity invariants on the transit-override entry/exit paths."""

    @pytest.fixture
    def engine(self, mock_hue, mock_hue_v2, mock_ws):
        engine = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
        )
        engine._effect_manager._tracker_known = True
        return engine

    async def test_prune_expired_pops_dedup_cache(self, engine):
        # Simulate a transit activation that has since expired: deadlines in
        # the past + dedup cache still seeded with transit-state values.
        past = datetime.now(tz=TZ) - timedelta(seconds=1)
        engine._transit_light_overrides = {"1": past, "3": past, "4": past}
        kitchen_state = {"on": True, "bri": 80, "ct": 360}
        living_state = {"on": True, "bri": 120, "ct": 360}
        engine._last_applied_per_light = {
            "1": living_state.copy(),
            "3": kitchen_state.copy(),
            "4": kitchen_state.copy(),
        }

        engine._prune_expired_transit_overrides()

        # Both dicts must be empty for the pruned lights — leaving stale dedup
        # entries causes the next reconcile to dedup-skip writes the cache
        # disagrees with the bridge on.
        assert engine._transit_light_overrides == {}
        assert engine._last_applied_per_light == {}

    async def test_prune_keeps_unexpired(self, engine):
        # Mixed deadlines: L3 expired, L4 still active — only L3's cache
        # entry should be popped.
        past = datetime.now(tz=TZ) - timedelta(seconds=1)
        future = datetime.now(tz=TZ) + timedelta(minutes=5)
        engine._transit_light_overrides = {"3": past, "4": future}
        kitchen_state = {"on": True, "bri": 80, "ct": 360}
        engine._last_applied_per_light = {
            "3": kitchen_state.copy(),
            "4": kitchen_state.copy(),
        }

        engine._prune_expired_transit_overrides()

        assert "3" not in engine._transit_light_overrides
        assert "4" in engine._transit_light_overrides
        assert "3" not in engine._last_applied_per_light
        assert engine._last_applied_per_light["4"] == kitchen_state

    async def test_apply_skips_kitchen_pair_when_l4_manual(self, engine, mock_hue):
        # L4 manually stamped (e.g., user pinned bri=114 earlier). Transit
        # navigation should NOT split the pendants by writing only L3.
        engine.mark_light_manual("4")
        l3_before = mock_hue._lights["3"].copy()
        l4_before = mock_hue._lights["4"].copy()

        # Standard navigation states (mirrors TransitLightingService output).
        states = {
            "1": {"on": True, "bri": 120, "ct": 360},
            "3": {"on": True, "bri": 80, "ct": 360},
            "4": {"on": True, "bri": 80, "ct": 360},
        }
        await engine.apply_transit_override(states, duration_seconds=600, transition_time=5)

        # L1 went through — bridge updated, override + cache seeded.
        assert mock_hue._lights["1"]["bri"] == 120
        assert "1" in engine._transit_light_overrides
        assert engine._last_applied_per_light["1"] == {"on": True, "bri": 120, "ct": 360}

        # L3 + L4 untouched — no bridge writes, no override seed, no cache seed.
        assert mock_hue._lights["3"] == l3_before
        assert mock_hue._lights["4"] == l4_before
        assert "3" not in engine._transit_light_overrides
        assert "4" not in engine._transit_light_overrides
        assert "3" not in engine._last_applied_per_light
        assert "4" not in engine._last_applied_per_light

    async def test_apply_skips_kitchen_pair_when_l3_manual(self, engine, mock_hue):
        # Symmetric: L3 stamped instead of L4. Same behavior.
        engine.mark_light_manual("3")
        l3_before = mock_hue._lights["3"].copy()
        l4_before = mock_hue._lights["4"].copy()

        states = {
            "1": {"on": True, "bri": 120, "ct": 360},
            "3": {"on": True, "bri": 80, "ct": 360},
            "4": {"on": True, "bri": 80, "ct": 360},
        }
        await engine.apply_transit_override(states, duration_seconds=600, transition_time=5)

        assert mock_hue._lights["3"] == l3_before
        assert mock_hue._lights["4"] == l4_before
        assert "3" not in engine._transit_light_overrides
        assert "4" not in engine._transit_light_overrides

    async def test_apply_proceeds_when_neither_kitchen_manual(self, engine, mock_hue):
        # Sanity: kitchen-pair guard does not fire when neither L3 nor L4 is
        # manually stamped — happy path stays intact.
        states = {
            "1": {"on": True, "bri": 120, "ct": 360},
            "3": {"on": True, "bri": 80, "ct": 360},
            "4": {"on": True, "bri": 80, "ct": 360},
        }
        await engine.apply_transit_override(states, duration_seconds=600, transition_time=5)

        assert mock_hue._lights["1"]["bri"] == 120
        assert mock_hue._lights["3"]["bri"] == 80
        assert mock_hue._lights["4"]["bri"] == 80
        assert set(engine._transit_light_overrides.keys()) == {"1", "3", "4"}
        assert set(engine._last_applied_per_light.keys()) == {"1", "3", "4"}

    async def test_apply_logs_to_light_adjustments_with_transit_trigger(
        self, engine, mock_hue,
    ):
        """Transit writes must land in light_adjustments with trigger='transit'.

        Regression guard for the 2026-05-12 incident: 107 transit on/off
        cycles in 30 min produced ZERO rows in light_adjustments because
        apply_transit_override skipped the event_logger call. Made the
        kitchen flicker invisible to analytics and DB queries.
        """
        engine._event_logger = AsyncMock()
        engine._event_logger.log_light_adjustment = AsyncMock()

        states = {
            "1": {"on": True, "bri": 120, "ct": 360},
            "3": {"on": True, "bri": 80, "ct": 360},
            "4": {"on": True, "bri": 80, "ct": 360},
        }
        await engine.apply_transit_override(
            states, duration_seconds=600, transition_time=5,
        )

        calls = engine._event_logger.log_light_adjustment.await_args_list
        assert len(calls) == 3, (
            f"expected 3 log calls (one per light), got {len(calls)}"
        )
        for call in calls:
            assert call.kwargs["trigger"] == "transit"
            assert call.kwargs["light_id"] in ("1", "3", "4")
            # mode_at_time mirrors what was actually applied (override-aware
            # current_mode property, not the raw _current_mode field).
            assert call.kwargs["mode_at_time"] == engine.current_mode

    async def test_apply_skipped_kitchen_does_not_log_kitchen_rows(
        self, engine, mock_hue,
    ):
        """When the kitchen-pair guard skips L3+L4 (manual stamp), only L1
        gets a log row. The skipped pair shouldn't show up in light_adjustments
        either — they weren't actually written to the bridge."""
        engine.mark_light_manual("4")
        engine._event_logger = AsyncMock()
        engine._event_logger.log_light_adjustment = AsyncMock()

        states = {
            "1": {"on": True, "bri": 120, "ct": 360},
            "3": {"on": True, "bri": 80, "ct": 360},
            "4": {"on": True, "bri": 80, "ct": 360},
        }
        await engine.apply_transit_override(
            states, duration_seconds=600, transition_time=5,
        )

        calls = engine._event_logger.log_light_adjustment.await_args_list
        light_ids = [c.kwargs["light_id"] for c in calls]
        assert light_ids == ["1"]
        assert calls[0].kwargs["trigger"] == "transit"


# ---------------------------------------------------------------------------
# is_recent_process_working — process-attendance veto for late-night rescue.
# Camera zone is brittle in dark rooms / pose-only conditions; a fresh PC-
# agent working report is an independent attendance signal. Regression
# guard for the 2026-05-07 incident where late_night_rescue fired during
# an active dev session because camera zone went stale.
# ---------------------------------------------------------------------------


class TestIsRecentProcessWorking:
    """``is_recent_process_working`` is the process-attendance veto."""

    def test_never_reported_returns_false(self, engine):
        assert engine._last_process_working_at is None
        assert engine.is_recent_process_working() is False

    def test_recent_report_returns_true(self, engine):
        engine._last_process_working_at = datetime.now(tz=TZ) - timedelta(seconds=30)
        assert engine.is_recent_process_working() is True

    def test_stale_report_returns_false(self, engine):
        engine._last_process_working_at = datetime.now(tz=TZ) - timedelta(minutes=30)
        assert engine.is_recent_process_working() is False

    def test_window_default_just_under_returns_true(self, engine):
        engine._last_process_working_at = datetime.now(tz=TZ) - timedelta(seconds=599)
        assert engine.is_recent_process_working() is True

    def test_window_default_just_over_returns_false(self, engine):
        engine._last_process_working_at = datetime.now(tz=TZ) - timedelta(seconds=601)
        assert engine.is_recent_process_working() is False

    def test_custom_window_seconds(self, engine):
        engine._last_process_working_at = datetime.now(tz=TZ) - timedelta(seconds=120)
        assert engine.is_recent_process_working(window_seconds=60) is False
        assert engine.is_recent_process_working(window_seconds=180) is True

    async def test_report_activity_stamps_process_working(self, engine):
        before = datetime.now(tz=TZ) - timedelta(seconds=1)
        await engine.report_activity(mode="working", source="process")
        assert engine._last_process_working_at is not None
        assert engine._last_process_working_at >= before

    async def test_report_activity_does_not_stamp_for_other_sources(self, engine):
        await engine.report_activity(mode="working", source="ambient")
        assert engine._last_process_working_at is None
        await engine.report_activity(mode="working", source="camera")
        assert engine._last_process_working_at is None

    async def test_report_activity_does_not_stamp_for_idle(self, engine):
        await engine.report_activity(mode="idle", source="process")
        assert engine._last_process_working_at is None

    async def test_report_activity_idle_is_vetoed_by_fresh_desk_presence(self, engine):
        recent = datetime.now(timezone.utc) - timedelta(seconds=5)
        engine._camera_service = _FakeEnabledCamera(
            zone="desk", enabled=True, zone_committed_at=recent,
        )
        engine._current_mode = "working"
        engine._mode_source = "process"

        await engine.report_activity(mode="idle", source="process")

        assert engine.current_mode == "working"
        assert engine._last_mode_source_report_at["process"] is not None
        assert engine._idle_entered_at is None

    async def test_report_activity_idle_clears_gaming_despite_fresh_desk_presence(self, engine):
        recent = datetime.now(timezone.utc) - timedelta(seconds=5)
        engine._camera_service = _FakeEnabledCamera(
            zone="desk", enabled=True, zone_committed_at=recent,
        )
        engine._current_mode = "gaming"
        engine._current_game = "Hades II"
        engine._mode_source = "process"

        await engine.report_activity(mode="idle", source="process")

        assert engine.current_mode == "idle"
        assert engine.current_game is None
        assert engine._idle_entered_at is not None

    async def test_report_activity_does_not_stamp_for_gaming(self, engine):
        await engine.report_activity(mode="gaming", source="process")
        assert engine._last_process_working_at is None


class TestLateNightRescueProcessVeto:
    """Late-night rescue should be vetoed when process-working is recent.

    Regression guard for 2026-05-07 23:13 EDT incident: camera zone went
    stale (38 min since last commit), is_at_desk_fresh() returned False,
    rescue fired despite PC agent reporting working 1.4s prior.
    """

    async def test_recent_process_working_blocks_rescue(self, engine):
        # Simulate the 2026-05-07 scenario: camera stale (False), process
        # reported working 30s ago. Rescue should be vetoed.
        engine._camera_service = None  # is_at_desk_fresh → False
        engine._last_process_working_at = datetime.now(tz=TZ) - timedelta(seconds=30)
        await engine.set_manual_override("relax", source="late_night_rescue")
        # The rescue path itself doesn't call set_manual_override under veto;
        # this test simulates what would happen if it did, just to confirm
        # the source isn't blocked. The actual gate-level test is below.
        # (set_manual_override always succeeds when called directly with
        # late_night_rescue source absent the user-clear cooldown.)
        assert engine.manual_override is True

    def test_veto_combination_both_signals_evaluated(self, engine):
        # When both signals are absent, both vetoes return False.
        engine._camera_service = None
        engine._last_process_working_at = None
        assert engine.is_at_desk_fresh() is False
        assert engine.is_recent_process_working() is False

    def test_veto_combination_camera_alone_protects(self, engine):
        # Camera at desk, process never reported — camera veto carries.
        recent = datetime.now(timezone.utc) - timedelta(seconds=5)
        engine._camera_service = _FakeEnabledCamera(
            zone="desk", enabled=True, zone_committed_at=recent,
        )
        engine._last_process_working_at = None
        assert engine.is_at_desk_fresh() is True
        assert engine.is_recent_process_working() is False

    def test_veto_combination_process_alone_protects(self, engine):
        # No camera, but process recently reported — process veto carries.
        engine._camera_service = None
        engine._last_process_working_at = datetime.now(tz=TZ) - timedelta(seconds=60)
        assert engine.is_at_desk_fresh() is False
        assert engine.is_recent_process_working() is True

    def test_veto_combination_both_stale_no_protection(self, engine):
        # Camera stale + process stale → neither veto fires (rescue eligible).
        stale = datetime.now(timezone.utc) - timedelta(minutes=10)
        engine._camera_service = _FakeEnabledCamera(
            zone="desk", enabled=True, zone_committed_at=stale,
        )
        engine._last_process_working_at = datetime.now(tz=TZ) - timedelta(minutes=20)
        assert engine.is_at_desk_fresh() is False
        assert engine.is_recent_process_working() is False


# ---------------------------------------------------------------------------
# fusion_auto_apply no-op guard (regression for 2026-05-12 idle-lock)
# ---------------------------------------------------------------------------

class _StickyDeskPresence:
    """Presence fake with a recent desk high-water mark but optional fresh miss."""

    def __init__(
        self,
        seconds_since_at_desk: float | None,
        *,
        at_desk_fresh: bool = False,
        zone: str | None = None,
    ) -> None:
        self._seconds_since_at_desk = seconds_since_at_desk
        self._at_desk_fresh = at_desk_fresh
        self._zone = zone

    def seconds_since_at_desk(self):
        return self._seconds_since_at_desk

    def is_at_desk_fresh(self, _max_age_s=300):
        return self._at_desk_fresh

    def is_strongly_present_any(self):
        return False

    def latest_zone(self):
        return self._zone

    def latest_posture(self):
        return None

    def latest_zone_posture(self):
        return self._zone, None

    def get_sources(self):
        return {}

class _StubFusion:
    """Minimal fusion stub: returns a fixed compute_fusion() result.

    The real ConfidenceFusion class has report_signal() side effects and an
    internal state machine; the run_loop only invokes compute_fusion(), so
    that's the only method we need.
    """

    def __init__(
        self, fused_mode, fused_confidence: float, *, can_override=False,
        auto_apply=False, evidence_status="sufficient",
    ):
        self._fm = fused_mode
        self._fc = fused_confidence
        self._can_override = can_override
        self._auto_apply = auto_apply
        self._evidence_status = evidence_status

    def compute_fusion(self):
        return {
            "schema_version": 2,
            "agreement_semantics": "support_consensus_v2",
            "evidence_status": self._evidence_status,
            "fused_mode": self._fm,
            "fused_confidence": self._fc,
            "agreement": 0.9 if self._evidence_status == "sufficient" else 0.0,
            "consensus": 0.9 if self._evidence_status == "sufficient" else 0.0,
            "coverage": 0.8 if self._evidence_status == "sufficient" else 0.0,
            "signals": {},
            "can_override": self._can_override,
            "auto_apply": self._auto_apply,
        }

    def report_signal(self, *args, **kwargs):
        return None


async def _drive_one_tick(engine: AutomationEngine) -> None:
    """Run exactly one iteration of ``run_loop`` and exit cleanly.

    Patches ``asyncio.sleep`` inside the engine module so the end-of-tick
    60s sleep raises ``CancelledError``; ``run_loop`` catches that and
    breaks. Our test scenarios never reach sleeping-mode-specific sleeps
    (lines 1570/1742/1748/1768/1775), so patching the module-level sleep
    is safe.
    """

    async def fake_sleep(_seconds):
        raise asyncio.CancelledError

    # Startup seeds desk attendance from the most recent process event.
    empty_history = SimpleNamespace(fetchone=lambda: None)
    with (
        patch("backend.database.async_session") as sessions,
        patch("backend.services.automation_engine.asyncio.sleep", side_effect=fake_sleep),
    ):
        sessions.return_value.__aenter__.return_value.execute = AsyncMock(return_value=empty_history)
        await engine.run_loop()


class TestDesktopUnavailableLightingPolicy:
    """P0 regressions for stale desktop/camera semantic evidence."""

    def test_daytime_idle_rule_is_ct_only(self, engine):
        rules = engine._build_time_rules(engine.schedule_config.weekday)
        daytime = next(
            state for _start, _end, state in rules
            if isinstance(state, dict) and state.get("bri") == 220
        )

        assert daytime == {"on": True, "bri": 220, "ct": 250}
        assert "hue" not in daytime
        assert "sat" not in daytime

    def test_stale_idle_is_not_a_safe_override_replacement(self, engine):
        now = datetime.now(tz=TZ)
        engine._current_mode = "idle"
        engine._mode_source = "process"
        engine._mode_source_key = "process"
        engine._last_mode_source_report_at["process"] = now

        assert engine._has_fresh_mode_replacement(now) is False

    async def test_expired_user_override_waits_for_fresh_replacement(
        self, monkeypatch, engine,
    ):
        monkeypatch.setattr(
            AutomationEngine, "_get_time_period", lambda self, now=None: "day",
        )
        await engine.set_manual_override("working", source="api:test")
        engine._override_time = (
            datetime.now(tz=TZ)
            - timedelta(hours=engine.override_timeout_hours + 1)
        )
        engine._current_mode = "idle"
        engine._mode_source = "process"
        engine._mode_source_key = "process"
        engine._last_mode_source_report_at["process"] = (
            datetime.now(tz=TZ) - timedelta(seconds=SOURCE_STALE_SECONDS + 1)
        )

        await _drive_one_tick(engine)

        assert engine.manual_override is True
        assert engine.current_mode == "working"
        assert engine._override_expiry_deferred is True
        assert engine._idle_entered_at is None

    async def test_expired_user_override_releases_to_fresh_mode(
        self, monkeypatch, engine,
    ):
        monkeypatch.setattr(
            AutomationEngine, "_get_time_period", lambda self, now=None: "day",
        )
        await engine.set_manual_override("relax", source="api:test")
        engine._override_time = (
            datetime.now(tz=TZ)
            - timedelta(hours=engine.override_timeout_hours + 1)
        )
        engine._current_mode = "working"
        engine._mode_source = "process"
        engine._mode_source_key = "process"
        engine._last_mode_source_report_at["process"] = datetime.now(tz=TZ)

        await _drive_one_tick(engine)

        assert engine.manual_override is False
        assert engine.current_mode == "working"

    async def test_autonomous_override_keeps_normal_timeout(
        self, monkeypatch, engine,
    ):
        monkeypatch.setattr(
            AutomationEngine, "_get_time_period", lambda self, now=None: "day",
        )
        await engine.set_manual_override("relax", source="ambient_relax")
        engine._override_time = (
            datetime.now(tz=TZ)
            - timedelta(hours=engine.override_timeout_hours + 1)
        )
        engine._current_mode = "idle"

        await _drive_one_tick(engine)

        assert engine.manual_override is False

    async def test_startup_restores_expired_user_override(
        self, monkeypatch, engine,
    ):
        saved = {
            "manual_override": True,
            "override_mode": "working",
            "override_source": "api:test",
            "override_time_utc": (
                datetime.now(timezone.utc)
                - timedelta(hours=engine.override_timeout_hours + 1)
            ).isoformat(),
        }

        async def fake_load_setting(_key):
            return saved

        monkeypatch.setattr(
            "backend.api.routes.routines.load_setting", fake_load_setting,
        )

        await engine.load_override_state()

        assert engine.manual_override is True
        assert engine.current_mode == "working"
        assert engine._override_expiry_deferred is True

    async def test_startup_drops_expired_autonomous_override(
        self, monkeypatch, engine,
    ):
        saved = {
            "manual_override": True,
            "override_mode": "relax",
            "override_source": "ambient_relax",
            "override_time_utc": (
                datetime.now(timezone.utc)
                - timedelta(hours=engine.override_timeout_hours + 1)
            ).isoformat(),
        }

        async def fake_load_setting(_key):
            return saved

        async def fake_persist():
            return None

        monkeypatch.setattr(
            "backend.api.routes.routines.load_setting", fake_load_setting,
        )
        monkeypatch.setattr(engine, "_persist_override_state", fake_persist)

        await engine.load_override_state()

        assert engine.manual_override is False
        assert engine._override_expiry_deferred is False


class TestRecentDeskAttendanceVeto:
    """Recent at-desk high-water marks suppress eager idle/relax automation."""

    @pytest.fixture
    def engine(self, mock_hue, mock_hue_v2, mock_ws):
        eng = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
        )
        eng._ml_logger = _FakeMLLogger()
        return eng

    def test_recent_high_water_mark_counts_when_latest_frame_misses(self, engine):
        engine._presence_fusion = _StickyDeskPresence(
            120, at_desk_fresh=False,
        )

        assert engine.is_at_desk_fresh() is False
        assert engine.is_recently_at_desk() is True
        assert engine._attendance_veto_reason() == "recent_desk_attendance"

    def test_stale_high_water_mark_does_not_count(self, engine):
        engine._presence_fusion = _StickyDeskPresence(
            601, at_desk_fresh=False,
        )

        assert engine.is_recently_at_desk() is False
        assert engine._attendance_veto_reason() is None

    async def test_idle_report_is_vetoed_by_recent_desk_attendance(self, engine):
        engine._presence_fusion = _StickyDeskPresence(
            120, at_desk_fresh=False,
        )
        engine._current_mode = "working"
        engine._mode_source = "process"
        engine._mode_source_key = "process:desktop"

        await engine.report_activity(
            mode="idle",
            source="process",
            factors=[{"key": "device", "value": "desktop"}],
        )

        assert engine.current_mode == "working"
        assert engine._last_mode_source_report_at["process:desktop"] is not None
        assert engine._idle_entered_at is None

    async def test_rejected_desktop_idle_keeps_accepted_semantic_and_fusion_age(
        self, engine,
    ):
        engine._confidence_fusion = ConfidenceFusion()
        engine._event_logger = SimpleNamespace(log_mode_change=AsyncMock())
        desktop = [{"key": "device", "value": "desktop"}]
        await engine.report_activity("working", source="process", factors=desktop)
        engine._event_logger.log_mode_change.reset_mock()
        accepted_at = engine._last_process_semantic_by_device["desktop"].received_at
        fusion_at = engine._confidence_fusion._signals["process"].timestamp

        engine._presence_fusion = _StickyDeskPresence(120, at_desk_fresh=False)
        result = await engine.report_activity(
            "idle", source="process", factors=desktop,
        )

        assert result["semantic_disposition"] == "rejected"
        assert result["reason"] == "recent_desk_presence"
        assert result["semantic_mode"] == "working"
        assert result["included_in_fusion"] is False
        assert engine._last_process_observation_by_device["desktop"].observed_mode == "idle"
        assert engine._last_process_semantic_by_device["desktop"].committed_mode == "working"
        assert engine._last_process_semantic_by_device["desktop"].received_at == accepted_at
        assert engine._confidence_fusion._signals["process"].timestamp == fusion_at
        engine._event_logger.log_mode_change.assert_not_awaited()
        factors = engine._ml_logger.calls[-1]["factors"]
        assert factors["semantic_disposition"] == "rejected"
        assert factors["included_in_fusion"] is False

        engine._presence_fusion = _StickyDeskPresence(None, at_desk_fresh=False)
        engine._apply_mode = AsyncMock()
        accepted = await engine.report_activity(
            "idle", source="process", factors=desktop,
        )

        refreshed_at = engine._last_process_semantic_by_device["desktop"].received_at
        assert accepted["semantic_disposition"] == "accepted"
        assert refreshed_at > accepted_at
        assert engine._confidence_fusion._signals["process"].timestamp == refreshed_at

    def test_fresh_semantic_beats_stale_higher_priority_semantic_for_fusion(
        self, engine,
    ):
        engine._confidence_fusion = ConfidenceFusion()
        stale_at = datetime.now(tz=TZ) - timedelta(
            seconds=SOURCE_STALE_SECONDS + 1,
        )
        fresh_at = datetime.now(tz=TZ) - timedelta(seconds=1)
        engine._record_process_semantic(
            "gaming", [{"key": "device", "value": "desktop"}], stale_at,
        )
        engine._record_process_semantic(
            "working", [{"key": "device", "value": "latitude"}], fresh_at,
        )

        semantic_mode, included = engine._sync_process_fusion()

        assert semantic_mode == "working"
        assert included is True
        assert engine._confidence_fusion._signals["process"].mode == "working"
        assert engine._confidence_fusion._signals["process"].timestamp == fresh_at

    async def test_latitude_idle_retracts_only_latitude_and_restores_desktop(
        self, engine,
    ):
        engine._confidence_fusion = ConfidenceFusion()
        desktop = [{"key": "device", "value": "desktop"}]
        latitude = [{"key": "device", "value": "latitude"}]
        await engine.report_activity("working", source="process", factors=desktop)
        desktop_at = engine._last_process_semantic_by_device["desktop"].received_at
        await engine.report_activity("watching", source="process", factors=latitude)
        assert engine._confidence_fusion._signals["process"].mode == "watching"

        result = await engine.report_activity("idle", source="process", factors=latitude)

        assert result["semantic_disposition"] == "retracted"
        assert result["semantic_mode"] == "working"
        assert result["authority_reconciled"] is True
        assert result["authoritative_mode"] == "working"
        assert engine._mode_source_key == "process:desktop"
        assert "latitude" not in engine._last_process_semantic_by_device
        assert engine._last_process_observation_by_device["latitude"].observed_mode == "idle"
        assert engine._confidence_fusion._signals["process"].mode == "working"
        assert engine._confidence_fusion._signals["process"].timestamp == desktop_at

    async def test_retraction_clears_fusion_when_only_retained_semantic_is_stale(
        self, engine,
    ):
        engine._confidence_fusion = ConfidenceFusion()
        stale_at = datetime.now(tz=TZ) - timedelta(
            seconds=SOURCE_STALE_SECONDS + 1,
        )
        desktop = [{"key": "device", "value": "desktop"}]
        latitude = [{"key": "device", "value": "latitude"}]
        engine._record_process_semantic("gaming", desktop, stale_at)
        await engine.report_activity("watching", source="process", factors=latitude)

        result = await engine.report_activity(
            "idle", source="process", factors=latitude,
        )

        assert result["semantic_disposition"] == "retracted"
        assert result["semantic_mode"] is None
        assert "process" not in engine._confidence_fusion._signals

    async def test_latitude_retraction_releases_ownerless_watching_to_general(
        self, engine,
    ):
        latitude = [{"key": "device", "value": "latitude"}]
        engine._apply_mode = AsyncMock()
        engine._fire_mode_change_callbacks = AsyncMock()
        engine._broadcast_mode = AsyncMock()
        await engine.report_activity(
            "watching", source="process", factors=latitude,
        )
        engine._apply_mode.reset_mock()
        engine._fire_mode_change_callbacks.reset_mock()
        engine._broadcast_mode.reset_mock()

        result = await engine.report_activity(
            "idle", source="process", factors=latitude,
        )

        assert result["semantic_disposition"] == "retracted"
        assert result["semantic_mode"] is None
        assert result["authority_reconciled"] is True
        assert result["authoritative_mode"] == "idle"
        assert engine.house_state == "home"
        assert engine.activity == "general"
        assert engine._mode_source == "time"
        assert engine._mode_source_key == "time"
        assert "process:latitude" not in engine._last_mode_source_report_at
        engine._apply_mode.assert_awaited_once_with("idle", force_resend=True)
        engine._fire_mode_change_callbacks.assert_awaited_once_with("idle", revision=engine._mode_transition_revision)
        engine._broadcast_mode.assert_awaited_once()

    async def test_latitude_retraction_hands_authority_to_fresh_desktop_semantic(
        self, engine,
    ):
        desktop = [{"key": "device", "value": "desktop"}]
        latitude = [{"key": "device", "value": "latitude"}]
        engine._apply_mode = AsyncMock()
        engine._fire_mode_change_callbacks = AsyncMock()
        engine._broadcast_mode = AsyncMock()
        await engine.report_activity("working", source="process", factors=desktop)
        desktop_at = engine._last_process_semantic_by_device["desktop"].received_at
        await engine.report_activity("watching", source="process", factors=latitude)
        engine._apply_mode.reset_mock()
        engine._fire_mode_change_callbacks.reset_mock()
        engine._broadcast_mode.reset_mock()

        result = await engine.report_activity(
            "idle", source="process", factors=latitude,
        )

        assert result["semantic_disposition"] == "retracted"
        assert result["semantic_mode"] == "working"
        assert result["authority_reconciled"] is True
        assert engine.current_mode == "working"
        assert engine._mode_source_key == "process:desktop"
        assert engine._last_mode_source_report_at["process:desktop"] == desktop_at
        assert "process:latitude" not in engine._last_mode_source_report_at
        engine._apply_mode.assert_awaited_once_with("working", force_resend=True)
        engine._fire_mode_change_callbacks.assert_awaited_once_with("working", revision=engine._mode_transition_revision)
        engine._broadcast_mode.assert_awaited_once()

    async def test_latitude_retraction_preserves_newer_replacement_liveness(
        self, engine,
    ):
        desktop = [{"key": "device", "value": "desktop"}]
        latitude = [{"key": "device", "value": "latitude"}]
        now = datetime.now(tz=TZ)
        semantic_at = now - timedelta(seconds=120)
        live_at = now - timedelta(seconds=5)
        engine._record_process_semantic("working", desktop, semantic_at)
        engine._last_mode_source_report_at["process:desktop"] = live_at
        engine._apply_mode = AsyncMock()
        engine._fire_mode_change_callbacks = AsyncMock()
        engine._broadcast_mode = AsyncMock()

        await engine.report_activity(
            "watching", source="process", factors=latitude,
        )
        result = await engine.report_activity(
            "idle", source="process", factors=latitude,
        )

        assert result["authority_reconciled"] is True
        assert engine.current_mode == "working"
        assert engine._mode_source_key == "process:desktop"
        assert engine._last_mode_source_report_at["process:desktop"] == live_at

    async def test_latitude_retraction_hands_same_watching_mode_to_desktop_owner(
        self, engine,
    ):
        desktop = [{"key": "device", "value": "desktop"}]
        latitude = [{"key": "device", "value": "latitude"}]
        engine._apply_mode = AsyncMock()
        engine._fire_mode_change_callbacks = AsyncMock()
        engine._broadcast_mode = AsyncMock()
        await engine.report_activity("watching", source="process", factors=desktop)
        desktop_at = engine._last_process_semantic_by_device["desktop"].received_at
        await engine.report_activity("watching", source="process", factors=latitude)
        assert engine._mode_source_key == "process:latitude"
        engine._apply_mode.reset_mock()
        engine._fire_mode_change_callbacks.reset_mock()
        engine._broadcast_mode.reset_mock()

        result = await engine.report_activity(
            "idle", source="process", factors=latitude,
        )

        assert result["semantic_mode"] == "watching"
        assert result["authority_reconciled"] is True
        assert engine.current_mode == "watching"
        assert engine._mode_source_key == "process:desktop"
        assert engine._last_mode_source_report_at["process:desktop"] == desktop_at
        engine._apply_mode.assert_not_awaited()
        engine._fire_mode_change_callbacks.assert_not_awaited()
        engine._broadcast_mode.assert_awaited_once()

    async def test_latitude_retraction_ignores_stale_remaining_semantic(
        self, engine,
    ):
        desktop = [{"key": "device", "value": "desktop"}]
        latitude = [{"key": "device", "value": "latitude"}]
        stale_at = datetime.now(tz=TZ) - timedelta(
            seconds=SOURCE_STALE_SECONDS + 1,
        )
        engine._record_process_semantic("working", desktop, stale_at)
        engine._apply_mode = AsyncMock()
        engine._fire_mode_change_callbacks = AsyncMock()
        engine._broadcast_mode = AsyncMock()
        await engine.report_activity("watching", source="process", factors=latitude)
        engine._apply_mode.reset_mock()
        engine._fire_mode_change_callbacks.reset_mock()
        engine._broadcast_mode.reset_mock()

        result = await engine.report_activity(
            "idle", source="process", factors=latitude,
        )

        assert result["semantic_mode"] is None
        assert result["authority_reconciled"] is True
        assert engine.current_mode == "idle"
        assert engine.activity == "general"
        assert engine._mode_source_key == "time"

    @pytest.mark.parametrize("override_mode", ["watching", "sleeping"])
    async def test_latitude_retraction_does_not_disturb_manual_authority(
        self, engine, override_mode,
    ):
        latitude = [{"key": "device", "value": "latitude"}]
        await engine.report_activity("watching", source="process", factors=latitude)
        engine._manual_override = True
        engine._override_mode = override_mode
        engine._override_source = "api:test"
        engine._apply_mode = AsyncMock()
        engine._fire_mode_change_callbacks = AsyncMock()
        engine._broadcast_mode = AsyncMock()

        result = await engine.report_activity(
            "idle", source="process", factors=latitude,
        )

        assert result["authority_reconciled"] is True
        assert engine.manual_override is True
        assert engine.current_mode == override_mode
        assert engine._current_mode == "idle"
        assert engine._mode_source_key == "time"
        engine._apply_mode.assert_not_awaited()
        engine._fire_mode_change_callbacks.assert_not_awaited()
        engine._broadcast_mode.assert_not_awaited()

    @pytest.mark.parametrize("gate", ["dnd", "away"])
    async def test_latitude_retraction_cleans_owner_without_actuation_under_gate(
        self, engine, gate,
    ):
        latitude = [{"key": "device", "value": "latitude"}]
        await engine.report_activity("watching", source="process", factors=latitude)
        if gate == "dnd":
            engine._dnd._enabled = True
            engine._dnd._expiry = datetime.now(tz=TZ) + timedelta(hours=1)
        else:
            engine._away_hold = True
            engine._external_off_detected = True
        engine._apply_mode = AsyncMock()
        engine._fire_mode_change_callbacks = AsyncMock()
        engine._broadcast_mode = AsyncMock()

        result = await engine.report_activity(
            "idle", source="process", factors=latitude,
        )

        assert result["authority_reconciled"] is True
        assert engine._current_mode == "idle"
        assert engine._mode_source_key == "time"
        if gate == "dnd":
            assert engine.is_dnd_active() is True
        else:
            assert engine.house_state == "away"
        engine._apply_mode.assert_not_awaited()
        engine._fire_mode_change_callbacks.assert_not_awaited()
        engine._broadcast_mode.assert_not_awaited()

    async def test_repeated_latitude_retraction_is_idempotent(self, engine):
        latitude = [{"key": "device", "value": "latitude"}]
        engine._apply_mode = AsyncMock()
        engine._fire_mode_change_callbacks = AsyncMock()
        engine._broadcast_mode = AsyncMock()
        await engine.report_activity("watching", source="process", factors=latitude)
        engine._apply_mode.reset_mock()
        engine._fire_mode_change_callbacks.reset_mock()
        engine._broadcast_mode.reset_mock()

        first = await engine.report_activity(
            "idle", source="process", factors=latitude,
        )
        second = await engine.report_activity(
            "idle", source="process", factors=latitude,
        )

        assert first["authority_reconciled"] is True
        assert second["authority_reconciled"] is False
        engine._apply_mode.assert_awaited_once_with("idle", force_resend=True)
        engine._fire_mode_change_callbacks.assert_awaited_once_with("idle", revision=engine._mode_transition_revision)
        engine._broadcast_mode.assert_awaited_once()

    async def test_periodic_tick_cannot_reapply_retracted_latitude_watching(
        self, monkeypatch, engine,
    ):
        monkeypatch.setattr(
            AutomationEngine, "_get_time_period", lambda self, now=None: "day",
        )
        latitude = [{"key": "device", "value": "latitude"}]
        engine._apply_mode = AsyncMock()
        await engine.report_activity("watching", source="process", factors=latitude)
        await engine.report_activity("idle", source="process", factors=latitude)
        assert engine._current_mode == "idle"
        engine._apply_mode.reset_mock()
        engine._apply_time_based = AsyncMock()

        await _drive_one_tick(engine)

        engine._apply_time_based.assert_not_awaited()
        # Idle ticks now use the guarded General projection, never Watching.
        engine._apply_mode.assert_awaited_once_with("idle")

    async def test_source_priority_rejection_keeps_one_existing_process_voter(
        self, engine,
    ):
        engine._confidence_fusion = ConfidenceFusion()
        engine._event_logger = SimpleNamespace(log_mode_change=AsyncMock())
        desktop = [{"key": "device", "value": "desktop"}]
        latitude = [{"key": "device", "value": "latitude"}]
        await engine.report_activity("gaming", source="process", factors=desktop)
        engine._event_logger.log_mode_change.reset_mock()
        original_at = engine._confidence_fusion._signals["process"].timestamp

        result = await engine.report_activity(
            "working", source="process", factors=latitude,
        )

        assert result["semantic_disposition"] == "rejected"
        assert result["reason"] == "source_priority"
        assert result["semantic_mode"] == "gaming"
        assert "latitude" not in engine._last_process_semantic_by_device
        assert engine._last_process_observation_by_device["latitude"].observed_mode == "working"
        assert engine._confidence_fusion._signals["process"].mode == "gaming"
        assert engine._confidence_fusion._signals["process"].timestamp == original_at
        engine._event_logger.log_mode_change.assert_not_awaited()

    async def test_dnd_rejection_has_no_authoritative_activity_event(self, engine):
        engine._confidence_fusion = ConfidenceFusion()
        engine._event_logger = SimpleNamespace(log_mode_change=AsyncMock())
        engine._dnd._enabled = True
        engine._dnd._expiry = datetime.now(tz=TZ) + timedelta(hours=1)

        result = await engine.report_activity(
            "working", source="process",
            factors=[{"key": "device", "value": "desktop"}],
        )

        assert result["semantic_disposition"] == "rejected"
        assert result["reason"] == "dnd_active"
        assert engine.current_mode == "idle"
        assert engine._last_process_semantic_by_device == {}
        assert "process" not in engine._confidence_fusion._signals
        engine._event_logger.log_mode_change.assert_not_awaited()

    async def test_sleeping_floor_rejection_has_no_authoritative_activity_event(
        self, engine,
    ):
        engine._confidence_fusion = ConfidenceFusion()
        engine._event_logger = SimpleNamespace(log_mode_change=AsyncMock())
        engine._current_mode = "sleeping"
        engine._mode_source = "process"
        engine._mode_source_key = "process:desktop"

        result = await engine.report_activity(
            "idle", source="process",
            factors=[{"key": "device", "value": "desktop"}],
        )

        assert result["semantic_disposition"] == "rejected"
        assert result["reason"] == "sleeping_floor"
        assert engine.current_mode == "sleeping"
        assert engine._last_process_semantic_by_device == {}
        assert "process" not in engine._confidence_fusion._signals
        engine._event_logger.log_mode_change.assert_not_awaited()

    async def test_disabled_process_report_records_raw_abstention_only(self, engine):
        engine._confidence_fusion = ConfidenceFusion()
        engine._event_logger = SimpleNamespace(log_mode_change=AsyncMock())
        engine._enabled = False

        result = await engine.report_activity(
            "working", source="process",
            factors=[{"key": "device", "value": "desktop"}],
        )

        assert result["semantic_disposition"] == "abstaining"
        assert result["reason"] == "automation_disabled"
        assert result["authoritative_mode"] == "idle"
        assert result["included_in_fusion"] is False
        assert engine._last_process_observation_by_device["desktop"].observed_mode == "working"
        assert engine._last_process_semantic_by_device == {}
        assert "process" not in engine._confidence_fusion._signals
        engine._event_logger.log_mode_change.assert_not_awaited()
        logged = engine._ml_logger.calls[-1]["factors"]
        assert logged["semantic_disposition"] == "abstaining"
        assert logged["reason"] == "automation_disabled"

    async def test_same_desktop_process_idle_releases_watching_at_desk(self, engine):
        engine._presence_fusion = _StickyDeskPresence(
            0, at_desk_fresh=True,
        )
        engine._current_mode = "watching"
        engine._mode_source = "process"
        engine._mode_source_key = "process:desktop"

        await engine.report_activity(
            mode="idle",
            source="process",
            factors=[{"key": "device", "value": "desktop"}],
        )

        assert engine.current_mode == "idle"
        assert engine._mode_source_key == "process:desktop"
        assert engine._idle_entered_at is not None

    async def test_same_desktop_process_idle_releases_watching_without_desk(self, engine):
        engine._presence_fusion = _StickyDeskPresence(
            None, at_desk_fresh=False,
        )
        engine._current_mode = "watching"
        engine._mode_source = "process"
        engine._mode_source_key = "process:desktop"

        await engine.report_activity(
            mode="idle",
            source="process",
            factors=[{"key": "device", "value": "desktop"}],
        )

        assert engine.current_mode == "idle"
        assert engine._idle_entered_at is not None

    async def test_manual_watching_authority_survives_process_release(self, engine):
        engine._presence_fusion = _StickyDeskPresence(
            0, at_desk_fresh=True,
        )
        engine._current_mode = "watching"
        engine._mode_source = "process"
        engine._mode_source_key = "process:desktop"
        await engine.set_manual_override("watching", source="api:127.0.0.1")

        await engine.report_activity(
            mode="idle",
            source="process",
            factors=[{"key": "device", "value": "desktop"}],
        )

        assert engine.manual_override is True
        assert engine.override_mode == "watching"
        assert engine.current_mode == "watching"
        assert engine._current_mode == "idle"

    async def test_stale_recent_desk_allows_idle_report(self, engine):
        engine._presence_fusion = _StickyDeskPresence(
            601, at_desk_fresh=False,
        )
        engine._current_mode = "working"
        engine._mode_source = "process"

        await engine.report_activity(mode="idle", source="process")

        assert engine.current_mode == "idle"
        assert engine._idle_entered_at is not None

    async def test_late_night_rescue_vetoes_recent_desk_attendance(
        self, monkeypatch, engine,
    ):
        monkeypatch.setattr(
            AutomationEngine, "_get_time_period", lambda self, now=None: "late_night",
        )
        engine._presence_fusion = _StickyDeskPresence(
            120, at_desk_fresh=False,
        )
        engine._current_mode = "working"

        await _drive_one_tick(engine)

        assert engine.manual_override is False
        call = engine._ml_logger.calls[0]
        assert call["decision_source"] == "late_night_rescue"
        assert call["applied"] is False
        assert call["factors"]["vetoed_by"] == "recent_desk_attendance"

    async def test_ambient_relax_vetoes_recent_desk_attendance(
        self, monkeypatch, engine,
    ):
        monkeypatch.setattr(
            AutomationEngine, "_get_time_period", lambda self, now=None: "evening",
        )
        engine._presence_fusion = _StickyDeskPresence(
            120, at_desk_fresh=False,
        )
        engine._current_mode = "idle"
        engine._idle_entered_at = datetime.now(tz=TZ) - timedelta(seconds=601)

        await _drive_one_tick(engine)

        assert engine.manual_override is False
        call = engine._ml_logger.calls[0]
        assert call["decision_source"] == "ambient_relax"
        assert call["applied"] is False
        assert call["factors"]["vetoed_by"] == "recent_desk_attendance"

    async def test_active_ambient_relax_releases_on_recent_desk_attendance(
        self, monkeypatch, engine,
    ):
        monkeypatch.setattr(
            AutomationEngine, "_get_time_period", lambda self, now=None: "evening",
        )
        engine._presence_fusion = _StickyDeskPresence(
            120, at_desk_fresh=False,
        )
        engine._current_mode = "idle"
        await engine.set_manual_override("relax", source="ambient_relax")

        await _drive_one_tick(engine)

        assert engine.manual_override is False
        assert engine.override_source is None
        assert engine.current_mode == "idle"

    async def test_active_ambient_relax_releases_on_recent_process_working(
        self, monkeypatch, engine,
    ):
        monkeypatch.setattr(
            AutomationEngine, "_get_time_period", lambda self, now=None: "evening",
        )
        engine._current_mode = "idle"
        engine._last_process_working_at = datetime.now(tz=TZ) - timedelta(seconds=30)
        await engine.set_manual_override("relax", source="ambient_relax")

        await _drive_one_tick(engine)

        assert engine.manual_override is False
        assert engine.current_mode == "idle"

    async def test_active_ambient_relax_stays_without_fresh_attendance(
        self, monkeypatch, engine,
    ):
        monkeypatch.setattr(
            AutomationEngine, "_get_time_period", lambda self, now=None: "evening",
        )
        engine._presence_fusion = _StickyDeskPresence(
            601, at_desk_fresh=False,
        )
        engine._current_mode = "idle"
        await engine.set_manual_override("relax", source="ambient_relax")

        await _drive_one_tick(engine)

        assert engine.manual_override is True
        assert engine.override_source == "ambient_relax"
        assert engine.current_mode == "relax"

    async def test_dnd_blocks_ambient_relax_attendance_release(
        self, monkeypatch, engine,
    ):
        monkeypatch.setattr(
            AutomationEngine, "_get_time_period", lambda self, now=None: "evening",
        )
        engine._presence_fusion = _StickyDeskPresence(
            120, at_desk_fresh=False,
        )
        engine._current_mode = "idle"
        await engine.set_manual_override("relax", source="ambient_relax")
        engine._dnd._enabled = True
        engine._dnd._expiry = datetime.now(tz=TZ) + timedelta(hours=1)

        await _drive_one_tick(engine)

        assert engine.manual_override is True
        assert engine.override_source == "ambient_relax"

    async def test_user_relax_is_not_released_by_attendance(
        self, monkeypatch, engine,
    ):
        monkeypatch.setattr(
            AutomationEngine, "_get_time_period", lambda self, now=None: "evening",
        )
        engine._presence_fusion = _StickyDeskPresence(
            120, at_desk_fresh=False,
        )
        engine._current_mode = "idle"
        await engine.set_manual_override("relax", source="api:test")

        await _drive_one_tick(engine)

        assert engine.manual_override is True
        assert engine.override_source == "api:test"

    async def test_ambient_relax_attendance_release_preserves_per_light_stamp(
        self, monkeypatch, engine,
    ):
        monkeypatch.setattr(
            AutomationEngine, "_get_time_period", lambda self, now=None: "evening",
        )
        engine._presence_fusion = _StickyDeskPresence(
            120, at_desk_fresh=False,
        )
        engine._current_mode = "idle"
        await engine.set_manual_override("relax", source="ambient_relax")
        engine.mark_light_manual("3")

        await _drive_one_tick(engine)

        assert engine.manual_override is False
        assert "3" in engine.manual_light_overrides

    async def test_fusion_auto_apply_vetoes_recent_desk_attendance(
        self, monkeypatch, engine,
    ):
        monkeypatch.setattr(
            AutomationEngine, "_get_time_period", lambda self, now=None: "evening",
        )
        engine._presence_fusion = _StickyDeskPresence(
            120, at_desk_fresh=False,
        )
        engine._current_mode = "idle"
        engine._confidence_fusion = _StubFusion(
            "working", 0.96, auto_apply=True,
        )

        await _drive_one_tick(engine)

        assert engine.manual_override is False
        call = engine._ml_logger.calls[0]
        assert call["decision_source"] == "fusion"
        assert call["applied"] is False
        assert call["factors"]["shadow_candidate"] == "auto_apply"
        assert call["factors"]["vetoed_by"] == "recent_desk_attendance"

    async def test_fusion_override_vetoes_recent_desk_attendance(
        self, monkeypatch, engine,
    ):
        monkeypatch.setattr(
            AutomationEngine, "_get_time_period", lambda self, now=None: "evening",
        )
        engine._presence_fusion = _StickyDeskPresence(
            120, at_desk_fresh=False,
        )
        engine._current_mode = "working"
        engine._confidence_fusion = _StubFusion(
            "idle", 0.96, can_override=True,
        )

        await _drive_one_tick(engine)

        assert engine.manual_override is False
        call = engine._ml_logger.calls[0]
        assert call["decision_source"] == "fusion"
        assert call["applied"] is False
        assert call["factors"]["vetoed_by"] == "recent_desk_attendance"

class TestFusionShadowOnlyAuthority:
    """Fusion remains observable but has no mode-actuation authority."""

    @pytest.fixture(autouse=True)
    def _pin_evening_period(self, monkeypatch):
        """Pin ``_get_time_period`` to ``"evening"`` for every test in this
        class. This isolates the fusion shadow-only assertions from the
        unrelated late-night rescue path, which may set an autonomous
        ``relax`` override before the fusion tick is evaluated. Fusion
        eligibility remains observable here, but fusion itself cannot
        actuate or set an override.
        """
        monkeypatch.setattr(
            AutomationEngine, "_get_time_period", lambda self, now=None: "evening",
        )

    @pytest.fixture
    def engine(self, mock_hue, mock_hue_v2, mock_ws):
        eng = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
        )
        eng._ml_logger = _FakeMLLogger()
        # No camera + no process-working stamp means former actuation
        # eligibility is recorded as an unvetoed shadow candidate.
        eng._camera_service = None
        eng._last_process_working_at = None
        return eng

    async def test_skips_when_predicted_equals_current(self, engine):
        engine._current_mode = "idle"
        engine._manual_override = False
        engine._confidence_fusion = _StubFusion(
            "idle", 0.96, auto_apply=True,
        )

        await _drive_one_tick(engine)

        assert engine.manual_override is False
        assert engine._override_mode is None

    async def test_insufficient_fusion_stays_observable_but_is_not_db_logged(self, engine):
        engine._current_mode = "idle"
        engine._manual_override = False
        engine._confidence_fusion = _StubFusion(
            None, 0.0, evidence_status="insufficient",
        )

        await _drive_one_tick(engine)

        assert engine._last_fusion_result["evidence_status"] == "insufficient"
        assert engine._last_fusion_result["fused_mode"] is None
        assert engine._ml_logger.calls == []

    async def test_auto_apply_result_cannot_set_manual_override(self, engine):
        engine._current_mode = "idle"
        engine._manual_override = False
        engine._confidence_fusion = _StubFusion(
            "working", 0.96, auto_apply=True,
        )
        engine.set_manual_override = AsyncMock(
            wraps=engine.set_manual_override,
        )

        await _drive_one_tick(engine)

        engine.set_manual_override.assert_not_awaited()
        assert engine.manual_override is False
        assert engine._last_fusion_result["auto_apply"] is True
        call = engine._ml_logger.calls[0]
        assert call["decision_source"] == "fusion"
        assert call["applied"] is False
        assert call["broadcast"] is False
        assert call["factors"]["action"] == "shadow"
        assert call["factors"]["shadow_candidate"] == "auto_apply"

    async def test_can_override_result_cannot_set_manual_override(self, engine):
        engine._current_mode = "working"
        engine._manual_override = False
        engine._confidence_fusion = _StubFusion(
            "watching", 0.93, can_override=True,
        )
        engine.set_manual_override = AsyncMock(
            wraps=engine.set_manual_override,
        )

        await _drive_one_tick(engine)

        engine.set_manual_override.assert_not_awaited()
        assert engine.manual_override is False
        assert engine._last_fusion_result["can_override"] is True
        call = engine._ml_logger.calls[0]
        assert call["decision_source"] == "fusion"
        assert call["applied"] is False
        assert call["broadcast"] is False
        assert call["factors"]["action"] == "shadow"
        assert call["factors"]["shadow_candidate"] == "override"

    async def test_camera_at_desk_veto_is_preserved_in_shadow(self, engine):
        recent = datetime.now(timezone.utc) - timedelta(seconds=5)
        engine._camera_service = _FakeEnabledCamera(
            zone="desk", enabled=True, zone_committed_at=recent,
        )
        engine._current_mode = "idle"
        engine._manual_override = False
        engine._confidence_fusion = _StubFusion(
            "working", 0.96, auto_apply=True,
        )

        await _drive_one_tick(engine)

        assert engine.manual_override is False
        call = engine._ml_logger.calls[0]
        assert call["factors"]["shadow_candidate"] == "auto_apply"
        assert call["factors"]["vetoed_by"] == "recent_desk_attendance"

    async def test_recent_process_working_veto_is_preserved_in_shadow(
        self, engine,
    ):
        engine._last_process_working_at = (
            datetime.now(tz=TZ) - timedelta(seconds=60)
        )
        engine._current_mode = "idle"
        engine._manual_override = False
        engine._confidence_fusion = _StubFusion(
            "watching", 0.96, auto_apply=True,
        )

        await _drive_one_tick(engine)

        assert engine.manual_override is False
        call = engine._ml_logger.calls[0]
        assert call["factors"]["shadow_candidate"] == "auto_apply"
        assert call["factors"]["vetoed_by"] == "process_working_recent"


# ---------------------------------------------------------------------------
# Watching → sleeping guard rule
# ---------------------------------------------------------------------------

class TestWatchingSleepGuard:
    """Auto-flip watching → sleeping after sustained late-night bed dwell.

    Catches the "fell asleep with YouTube on the projector" case the
    late_night_rescue can't reach (it's gated to working/idle and skips
    while a video player is foregrounded). Reference incident:
    2026-05-13 → 2026-05-14, watching held 7h 39m overnight.
    """

    @pytest.fixture
    def engine(self, mock_hue, mock_hue_v2, mock_ws):
        eng = AutomationEngine(
            hue=mock_hue,
            hue_v2=mock_hue_v2,
            ws_manager=mock_ws,
        )
        eng._camera_service = _FakeCamera(zone="bed", posture="reclined")
        eng._current_mode = "watching"
        eng._ml_logger = _FakeMLLogger()
        # This class verifies guard/dwell/refractory semantics, not Hue fade
        # timing. A real sleeping application starts a background _sleep_fade
        # task that can outlive an individual pytest event loop.
        eng._apply_mode = AsyncMock()
        return eng

    # 02:00 weekday — solidly inside the late_night window (23:00 → wake_hour 5).
    LATE_NIGHT = datetime(2026, 5, 14, 2, 0, tzinfo=TZ)
    # 21:00 weekday — evening, not late_night yet.
    EVENING = datetime(2026, 5, 14, 21, 0, tzinfo=TZ)
    DWELL_OFFSET_FIRES = 91 * 60   # one minute past the 90-min dwell
    DWELL_OFFSET_PARTIAL = 60 * 60  # 60 min — under the 90-min threshold

    @patch("backend.services.automation_engine.datetime")
    async def test_actuates_after_dwell(self, mock_dt, engine):
        """All gates pass + dwell met → flips to sleeping with the right
        source label."""
        mock_dt.now.return_value = self.LATE_NIGHT
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        engine._watching_sleep_dwell_since = (
            self.LATE_NIGHT - timedelta(seconds=self.DWELL_OFFSET_FIRES)
        )

        await engine._evaluate_watching_sleep_guard(self.LATE_NIGHT)

        assert engine.manual_override is True
        assert engine.override_mode == "sleeping"
        assert engine.override_source == "watching_sleep_guard"
        # Stamp burned for refractory.
        assert engine._watching_sleep_guard_last_fired_at == self.LATE_NIGHT
        # Dwell reset after fire.
        assert engine._watching_sleep_dwell_since is None
        # Asleep stamp set during the confident bed+reclined observation
        # — consumed downstream by `_is_likely_still_asleep` to gate the
        # morning brightness ramp + watching mode's day transition.
        assert engine._last_bed_reclined_during_watching_at == self.LATE_NIGHT
        # Observability row — same shape as zone_posture_rule emits, so the
        # rule-engine-misfire-auditor and /api/learning queries can see fires.
        assert len(engine._ml_logger.calls) == 1
        call = engine._ml_logger.calls[0]
        assert call["decision_source"] == "watching_sleep_guard"
        assert call["predicted_mode"] == "sleeping"
        assert call["applied"] is True
        assert call["factors"]["zone"] == "bed"
        assert call["factors"]["posture"] == "reclined"
        assert call["factors"]["dwell_seconds"] >= self.DWELL_OFFSET_FIRES

    @patch("backend.services.automation_engine.datetime")
    async def test_dnd_blocks_and_resets_dwell(self, mock_dt, engine):
        """DND silence → no fire, dwell reset, refractory NOT burned."""
        mock_dt.now.return_value = self.LATE_NIGHT
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        engine._watching_sleep_dwell_since = (
            self.LATE_NIGHT - timedelta(seconds=self.DWELL_OFFSET_FIRES)
        )
        # DND active for the next hour. State lives on the DndManager since
        # the GH#86 step-2 extraction; its is_active() reads the real clock
        # (dnd_manager module datetime isn't patched here), so anchor the
        # expiry to real now rather than the mocked engine clock.
        engine._dnd._enabled = True
        engine._dnd._expiry = datetime.now(tz=TZ) + timedelta(hours=1)

        await engine._evaluate_watching_sleep_guard(self.LATE_NIGHT)

        assert engine.manual_override is False
        assert engine._watching_sleep_dwell_since is None
        # CRITICAL: stamp NOT burned (per
        # feedback_rule_refractory_burn_pattern.md — silent rejection
        # must not lock the rule out for 4h).
        assert engine._watching_sleep_guard_last_fired_at is None

    @patch("backend.services.automation_engine.datetime")
    async def test_user_clear_cooldown_blocks_and_does_not_burn(
        self, mock_dt, engine,
    ):
        """User just tapped 'auto' → autonomous push silently blocked.
        Dwell reset and stamp NOT burned, so the rule re-arms cleanly
        once the cooldown expires."""
        mock_dt.now.return_value = self.LATE_NIGHT
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        engine._watching_sleep_dwell_since = (
            self.LATE_NIGHT - timedelta(seconds=self.DWELL_OFFSET_FIRES)
        )
        # User cleared override 5 minutes ago — well inside the 30-min
        # cooldown window.
        engine._user_cleared_override_at = (
            self.LATE_NIGHT - timedelta(minutes=5)
        )

        await engine._evaluate_watching_sleep_guard(self.LATE_NIGHT)

        assert engine.manual_override is False
        assert engine._watching_sleep_dwell_since is None
        assert engine._watching_sleep_guard_last_fired_at is None

    @patch("backend.services.automation_engine.datetime")
    async def test_refractory_blocks_refire(self, mock_dt, engine):
        """Recent fire (within override_timeout_hours) suppresses re-fire."""
        mock_dt.now.return_value = self.LATE_NIGHT
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        # Fired 1h ago — well under the 4h refractory.
        engine._watching_sleep_guard_last_fired_at = (
            self.LATE_NIGHT - timedelta(hours=1)
        )
        engine._watching_sleep_dwell_since = (
            self.LATE_NIGHT - timedelta(seconds=self.DWELL_OFFSET_FIRES)
        )

        await engine._evaluate_watching_sleep_guard(self.LATE_NIGHT)

        # Stamp held — no second fire.
        assert engine.manual_override is False
        # Dwell reset by gate 1.
        assert engine._watching_sleep_dwell_since is None

    @patch("backend.services.automation_engine.datetime")
    async def test_outside_late_night_does_not_trigger(self, mock_dt, engine):
        """21:00 evening — late_night gate fails, dwell reset, no fire.

        We only catch the 'asleep with YouTube on' case in the late-night
        window; a 9pm movie marathon is a normal use of watching mode."""
        mock_dt.now.return_value = self.EVENING
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        engine._watching_sleep_dwell_since = (
            self.EVENING - timedelta(seconds=self.DWELL_OFFSET_FIRES)
        )

        await engine._evaluate_watching_sleep_guard(self.EVENING)

        assert engine.manual_override is False
        assert engine._watching_sleep_dwell_since is None

    @patch("backend.services.automation_engine.datetime")
    async def test_fresh_watching_override_is_protected(self, mock_dt, engine):
        """Manual watching override younger than the supersede min-age =
        fresh user intent. Don't override what they just set."""
        mock_dt.now.return_value = self.LATE_NIGHT
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        await engine.set_manual_override("watching", source="api:test")
        # Override is 30 min old — under the 90-min supersede threshold.
        engine._override_time = self.LATE_NIGHT - timedelta(minutes=30)
        engine._watching_sleep_dwell_since = (
            self.LATE_NIGHT - timedelta(seconds=self.DWELL_OFFSET_FIRES)
        )

        await engine._evaluate_watching_sleep_guard(self.LATE_NIGHT)

        # Still on watching — guard didn't supersede.
        assert engine.override_mode == "watching"
        assert engine._watching_sleep_dwell_since is None

    @patch("backend.services.automation_engine.datetime")
    async def test_stale_watching_override_can_be_superseded(
        self, mock_dt, engine,
    ):
        """Watching override ≥90 min old + dwell met → guard fires.

        The reference incident: Anthony tapped watching at 22:26 and fell
        asleep — the override was hours old by 02:00."""
        mock_dt.now.return_value = self.LATE_NIGHT
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        await engine.set_manual_override("watching", source="api:test")
        # Override is 4 hours old — well past the 90-min gate.
        engine._override_time = self.LATE_NIGHT - timedelta(hours=4)
        engine._watching_sleep_dwell_since = (
            self.LATE_NIGHT - timedelta(seconds=self.DWELL_OFFSET_FIRES)
        )

        await engine._evaluate_watching_sleep_guard(self.LATE_NIGHT)

        assert engine.override_mode == "sleeping"
        assert engine.override_source == "watching_sleep_guard"

    @patch("backend.services.automation_engine.datetime")
    async def test_zone_not_bed_does_not_trigger(self, mock_dt, engine):
        mock_dt.now.return_value = self.LATE_NIGHT
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        engine._camera_service = _FakeCamera(zone="desk", posture="reclined")
        engine._watching_sleep_dwell_since = (
            self.LATE_NIGHT - timedelta(seconds=self.DWELL_OFFSET_FIRES)
        )

        await engine._evaluate_watching_sleep_guard(self.LATE_NIGHT)

        assert engine.manual_override is False
        assert engine._watching_sleep_dwell_since is None

    @patch("backend.services.automation_engine.datetime")
    async def test_dwell_not_met_does_not_fire(self, mock_dt, engine):
        """Under the 90-min threshold: don't fire, but DON'T reset the
        dwell either — let it keep accumulating."""
        mock_dt.now.return_value = self.LATE_NIGHT
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        engine._watching_sleep_dwell_since = (
            self.LATE_NIGHT - timedelta(seconds=self.DWELL_OFFSET_PARTIAL)
        )

        await engine._evaluate_watching_sleep_guard(self.LATE_NIGHT)

        assert engine.manual_override is False
        # Timer is still set — accumulating toward the threshold.
        assert engine._watching_sleep_dwell_since is not None

    @patch("backend.services.automation_engine.datetime")
    async def test_dwell_starts_on_first_qualifying_tick(
        self, mock_dt, engine,
    ):
        """First tick with all conditions met seeds the dwell timer."""
        mock_dt.now.return_value = self.LATE_NIGHT
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        # No prior dwell.
        assert engine._watching_sleep_dwell_since is None

        await engine._evaluate_watching_sleep_guard(self.LATE_NIGHT)

        assert engine._watching_sleep_dwell_since == self.LATE_NIGHT
        assert engine.manual_override is False

    @patch("backend.services.automation_engine.datetime")
    async def test_mode_not_watching_does_not_trigger(self, mock_dt, engine):
        mock_dt.now.return_value = self.LATE_NIGHT
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        engine._current_mode = "working"
        engine._watching_sleep_dwell_since = (
            self.LATE_NIGHT - timedelta(seconds=self.DWELL_OFFSET_FIRES)
        )

        await engine._evaluate_watching_sleep_guard(self.LATE_NIGHT)

        assert engine.manual_override is False
        assert engine._watching_sleep_dwell_since is None

    # ------------------------------------------------------------------
    # Dark-room continuation — 2026-05-15 regression coverage.
    #
    # Reference incident: 2026-05-14 → 2026-05-15. Watching held 7h+,
    # camera locked bed+reclined at 23:00 then lost pose detection past
    # 00:00 as the room darkened. Committed zone/posture cleared to
    # None for the rest of the night. Old strict gate 6 reset the dwell
    # on every dark-room tick and the guard never fired.
    #
    # New policy: once dwell has started, None (commit-cleared by
    # darkness) is tolerated; only active contradictions
    # (zone="desk", posture="upright") reset.
    # ------------------------------------------------------------------

    @patch("backend.services.automation_engine.datetime")
    async def test_dark_room_continuation_fires(self, mock_dt, engine):
        """Dwell started under bed+reclined, then camera commits cleared
        to None as the bedroom went dark — guard must still fire."""
        mock_dt.now.return_value = self.LATE_NIGHT
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        # Dwell already 91 min in — past the 90-min threshold.
        engine._watching_sleep_dwell_since = (
            self.LATE_NIGHT - timedelta(seconds=self.DWELL_OFFSET_FIRES)
        )
        # Camera has lost commits — the dark-bedroom scenario.
        engine._camera_service = _FakeCamera(zone=None, posture=None)

        await engine._evaluate_watching_sleep_guard(self.LATE_NIGHT)

        assert engine.manual_override is True
        assert engine.override_mode == "sleeping"
        assert engine.override_source == "watching_sleep_guard"
        assert engine._watching_sleep_guard_last_fired_at == self.LATE_NIGHT
        # Factors record what the camera *did* see at fire time so the
        # rule-engine-misfire-auditor and journal can see the dark-room
        # branch was taken (zone/posture both None).
        call = engine._ml_logger.calls[0]
        assert call["factors"]["zone"] is None
        assert call["factors"]["posture"] is None

    @patch("backend.services.automation_engine.datetime")
    async def test_dark_room_continuation_started_with_lock(
        self, mock_dt, engine,
    ):
        """Two-tick sequence: first tick locks bed+reclined and starts
        dwell, second tick under camera blackout 91 min later still fires.
        Closer to the real-world flow than the single-tick test above."""
        mock_dt.now.return_value = self.LATE_NIGHT
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        # Tick 1 — 91 minutes ago, full lock.
        start = self.LATE_NIGHT - timedelta(seconds=self.DWELL_OFFSET_FIRES)
        engine._camera_service = _FakeCamera(zone="bed", posture="reclined")
        await engine._evaluate_watching_sleep_guard(start)
        assert engine._watching_sleep_dwell_since == start
        # Tick 2 — room darkened, both commits cleared.
        engine._camera_service = _FakeCamera(zone=None, posture=None)
        await engine._evaluate_watching_sleep_guard(self.LATE_NIGHT)

        assert engine.override_mode == "sleeping"
        assert engine.override_source == "watching_sleep_guard"

    @patch("backend.services.automation_engine.datetime")
    async def test_initial_start_still_requires_full_lock(
        self, mock_dt, engine,
    ):
        """No prior dwell + zone=None → don't start the dwell. The
        tolerance only applies AFTER a confident bed+reclined lock has
        already been observed; starting from cold needs the real signal
        so we don't fire on someone unrelated."""
        mock_dt.now.return_value = self.LATE_NIGHT
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        engine._camera_service = _FakeCamera(zone=None, posture="reclined")
        assert engine._watching_sleep_dwell_since is None

        await engine._evaluate_watching_sleep_guard(self.LATE_NIGHT)

        assert engine.manual_override is False
        assert engine._watching_sleep_dwell_since is None

    @patch("backend.services.automation_engine.datetime")
    async def test_started_dwell_resets_on_zone_desk(self, mock_dt, engine):
        """Once dwell is running, a confident zone="desk" commit means
        the user moved — reset the dwell, don't keep counting."""
        mock_dt.now.return_value = self.LATE_NIGHT
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        engine._watching_sleep_dwell_since = (
            self.LATE_NIGHT - timedelta(seconds=self.DWELL_OFFSET_FIRES)
        )
        engine._camera_service = _FakeCamera(zone="desk", posture="reclined")

        await engine._evaluate_watching_sleep_guard(self.LATE_NIGHT)

        assert engine.manual_override is False
        assert engine._watching_sleep_dwell_since is None

    @patch("backend.services.automation_engine.datetime")
    async def test_started_dwell_resets_on_posture_upright(
        self, mock_dt, engine,
    ):
        """User sat up in bed — posture="upright" is an active
        contradiction and breaks the dwell, even with zone still bed."""
        mock_dt.now.return_value = self.LATE_NIGHT
        mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
        engine._watching_sleep_dwell_since = (
            self.LATE_NIGHT - timedelta(seconds=self.DWELL_OFFSET_FIRES)
        )
        engine._camera_service = _FakeCamera(zone="bed", posture="upright")

        await engine._evaluate_watching_sleep_guard(self.LATE_NIGHT)

        assert engine.manual_override is False
        assert engine._watching_sleep_dwell_since is None


# ---------------------------------------------------------------------------
# Asleep gate (`_is_likely_still_asleep`) + morning-ramp suppression
#
# Defense-in-depth coverage for the 2026-05-15 wake-up incident. Even with
# the watching_sleep_guard fix, both the morning brightness ramp (idle's
# 80→196 climb 06:00–07:00) and watching mode's late_night→day transition
# at 06:00 can wake the user if the guard ever fails to fire for any
# secondary reason. The asleep stamp is updated whenever the guard
# observes a confident bed+reclined lock during watching mode, and the
# helper drives both brightness-escalation suppressions.
# ---------------------------------------------------------------------------

class TestIsLikelyStillAsleep:
    """Unit coverage for the gate helper consumed by ramp + period gates."""

    NOW = datetime(2026, 5, 15, 6, 30, tzinfo=TZ)

    @pytest.fixture
    def engine(self, mock_hue, mock_hue_v2, mock_ws):
        eng = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
        )
        eng._camera_service = None  # no camera = no desk-attendance veto
        eng._last_process_working_at = None  # no recent PC working
        return eng

    def test_no_stamp_returns_false(self, engine):
        """Cold start — no observation, no suppression."""
        assert engine._last_bed_reclined_during_watching_at is None
        assert engine._is_likely_still_asleep(self.NOW) is False

    def test_fresh_stamp_returns_true(self, engine):
        """Stamp set 30 min ago, no attendance signal → still asleep."""
        engine._last_bed_reclined_during_watching_at = (
            self.NOW - timedelta(minutes=30)
        )
        assert engine._is_likely_still_asleep(self.NOW) is True

    def test_stale_stamp_failsafe(self, engine):
        """Stamp >12h old → failsafe clears the gate regardless of
        attendance. Covers "user left for the day without the camera
        ever seeing them re-enter the desk zone."""
        engine._last_bed_reclined_during_watching_at = (
            self.NOW - timedelta(hours=13)
        )
        assert engine._is_likely_still_asleep(self.NOW) is False

    def test_desk_attendance_releases_gate(self, engine):
        """Camera sees user at the desk fresh → gate released even with
        a recent asleep stamp. They're up."""
        recent = datetime.now(timezone.utc) - timedelta(seconds=5)
        engine._camera_service = _FakeEnabledCamera(
            zone="desk", enabled=True, zone_committed_at=recent,
        )
        engine._last_bed_reclined_during_watching_at = (
            self.NOW - timedelta(minutes=15)
        )
        assert engine._is_likely_still_asleep(self.NOW) is False

    def test_process_working_releases_gate(self, engine):
        """PC agent says user is working → release."""
        engine._last_process_working_at = (
            datetime.now(tz=TZ) - timedelta(seconds=60)
        )
        engine._last_bed_reclined_during_watching_at = (
            self.NOW - timedelta(minutes=15)
        )
        assert engine._is_likely_still_asleep(self.NOW) is False


class TestRelaxDriftFixtureScope:
    async def test_relax_drift_keeps_plant_wash_out_of_random_scope(self, engine):
        engine._scene_drift_enabled = True
        engine._current_mode = "relax"
        engine._last_activity_change = datetime.now(tz=TZ) - timedelta(
            minutes=engine._drift_interval_minutes + 1,
        )
        engine._apply_state = AsyncMock()
        engine._weather_adjust = MagicMock(side_effect=lambda state: state)

        with patch("backend.services.automation_engine.random.randint", return_value=0):
            await engine._maybe_drift()

        target = engine._apply_state.await_args.args[0]
        assert list(target) == ["1", "2", "3", "4", "5"]
        assert "6" not in target


class TestMorningRampAsleepGate:
    """The morning_ramp inside `_apply_time_based` honors the asleep gate.

    Captures the applied state via a patched `_apply_state` so we can
    assert what the ramp branch produced without touching the real Hue
    plumbing. Targets the 06:30 weekday window — solidly inside the
    06:00–07:00 ramp_start_hour → ramp_end window.
    """

    NOW = datetime(2026, 5, 15, 6, 30, tzinfo=TZ)

    @pytest.fixture
    def engine(self, mock_hue, mock_hue_v2, mock_ws):
        eng = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
        )
        eng._camera_service = None
        eng._last_process_working_at = None
        return eng

    @pytest.fixture
    def captured_states(self):
        """Stash for what _apply_state was called with."""
        return []

    async def _drive_with_capture(self, engine, captured, now):
        async def _capture_apply_state(state, transitiontime=None):
            captured.append(dict(state))

        with patch("backend.services.automation_engine.datetime") as mock_dt:
            mock_dt.now.return_value = now
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            engine._apply_state = _capture_apply_state  # type: ignore
            await engine._apply_time_based()

    async def test_ramp_runs_normally_without_stamp(
        self, engine, captured_states,
    ):
        """No asleep stamp → morning ramp runs as before. At 06:30 with
        ramp_start_hour=6 and 60-min duration, ramp progress is 50% —
        bri should be in the middle of the curve, well above the
        pre-ramp wake_brightness baseline."""
        assert engine._last_bed_reclined_during_watching_at is None

        await self._drive_with_capture(engine, captured_states, self.NOW)

        assert len(captured_states) == 1
        target = captured_states[0]
        assert target["6"] == {"on": False}
        state = target["1"]
        assert state["on"] is True
        assert state["bri"] > 60  # clearly past the pre-ramp dim hold

    async def test_ramp_suppressed_when_recently_in_bed(
        self, engine, captured_states,
    ):
        """Stamp 30 min ago, no attendance → ramp suppressed, pre-ramp
        dim held instead. The 2026-05-15 wake-up case: user asleep,
        ramp would have climbed brightness — we hold the dim
        wake_brightness state instead."""
        engine._last_bed_reclined_during_watching_at = (
            self.NOW - timedelta(minutes=30)
        )

        await self._drive_with_capture(engine, captured_states, self.NOW)

        assert len(captured_states) == 1
        target = captured_states[0]
        assert target["6"] == {"on": False}
        state = target["1"]
        # Pre-ramp dim shape from `_build_time_rules` (wake_hour → ramp
        # band): wake_brightness=40 with warm hue 6000, sat 200.
        assert state["on"] is True
        assert state["bri"] == 40  # DaySchedule.wake_brightness default
        assert state["hue"] == 6000
        assert state["sat"] == 200

    async def test_ramp_runs_when_desk_attendance_fresh(
        self, engine, captured_states,
    ):
        """Stamp set BUT camera sees user at the desk → ramp runs.
        Attendance veto wins — they're up even with a recent bed obs."""
        recent = datetime.now(timezone.utc) - timedelta(seconds=5)
        engine._camera_service = _FakeEnabledCamera(
            zone="desk", enabled=True, zone_committed_at=recent,
        )
        engine._last_bed_reclined_during_watching_at = (
            self.NOW - timedelta(minutes=30)
        )

        await self._drive_with_capture(engine, captured_states, self.NOW)

        target = captured_states[0]
        assert target["6"] == {"on": False}
        state = target["1"]
        assert state["bri"] > 60

    async def test_ramp_runs_when_process_working_recent(
        self, engine, captured_states,
    ):
        """Stamp set BUT PC agent reports working recent → ramp runs."""
        engine._last_process_working_at = (
            datetime.now(tz=TZ) - timedelta(seconds=60)
        )
        engine._last_bed_reclined_during_watching_at = (
            self.NOW - timedelta(minutes=30)
        )

        await self._drive_with_capture(engine, captured_states, self.NOW)

        target = captured_states[0]
        assert target["6"] == {"on": False}
        state = target["1"]
        assert state["bri"] > 60

    async def test_ramp_runs_when_stamp_stale_by_failsafe(
        self, engine, captured_states,
    ):
        """Stamp >12h old → failsafe drops it, ramp runs."""
        engine._last_bed_reclined_during_watching_at = (
            self.NOW - timedelta(hours=13)
        )

        await self._drive_with_capture(engine, captured_states, self.NOW)

        target = captured_states[0]
        assert target["6"] == {"on": False}
        state = target["1"]
        assert state["bri"] > 60



# ---------------------------------------------------------------------------
# Presence signal — clears the external-off suppression flag
# ---------------------------------------------------------------------------


class TestSignalPresence:
    """`signal_presence(source)` is the hook camera (and future audio)
    services use to clear `_external_off_detected` after the Hue iOS app's
    "Leaving home" automation turned all lights off. Without it the flag
    only clears on report_activity with mode != idle, which can't happen
    if the user walks back in but doesn't touch the PC."""

    async def test_clears_external_off_when_set(self, engine):
        engine._external_off_detected = True
        await engine.signal_presence("camera")
        assert engine._external_off_detected is False

    async def test_idempotent_when_flag_already_clear(self, engine):
        # Already cleared — second call shouldn't raise or flip state.
        engine._external_off_detected = False
        await engine.signal_presence("camera")
        assert engine._external_off_detected is False

    async def test_accepts_any_source_label(self, engine):
        # Source is a free-form telemetry tag, not validated. Camera today,
        # audio tomorrow, anything else later — all valid.
        engine._external_off_detected = True
        await engine.signal_presence("audio")
        assert engine._external_off_detected is False


class _PhysicalContextCamera:
    def __init__(self) -> None:
        self.enabled = True
        self._paused = False
        self.healthy = True
        self.last_detection_at = datetime.now(timezone.utc)

    async def on_mode_change(self, mode: str) -> None:
        if mode != "sleeping" and self._paused:
            self._paused = False
            self.healthy = False
            self.last_detection_at = None


class TestPhysicalContextRelax:
    @pytest.fixture
    def context(self, mock_hue, mock_hue_v2, mock_ws):
        presence = PresenceFusion()
        engine = AutomationEngine(
            hue=mock_hue,
            hue_v2=mock_hue_v2,
            ws_manager=mock_ws,
            presence_fusion=presence,
        )
        camera = _PhysicalContextCamera()
        engine.set_camera_service(camera)
        return engine, presence, camera

    @staticmethod
    def observe(
        presence: PresenceFusion,
        *,
        source: str,
        captured_at: datetime,
        face_present: bool,
        zone: str | None,
    ) -> PresenceReading:
        reading = PresenceReading(
            source=source,
            captured_at=captured_at,
            face_present=face_present,
            face_confidence=0.9 if face_present else 0.0,
            detection_source="face",
            zone=zone,
        )
        presence.on_observation(reading)
        return reading

    def observe_couch(self, presence: PresenceFusion, now: datetime) -> PresenceReading:
        return self.observe(
            presence, source="latitude", captured_at=now, face_present=True, zone="couch",
        )

    @staticmethod
    def process_factors(
        mode: str,
        *,
        device: str = "desktop",
        candidate_mode: str | None = None,
        idle_seconds: int = 0,
    ) -> list[dict]:
        candidate = candidate_mode or mode
        factors = [
            {"key": "device", "value": device},
            {"key": "candidate_mode", "value": candidate},
            {"key": "candidate_reason", "value": f"foreground_{mode}"},
            {"key": "idle", "value": idle_seconds},
        ]
        if candidate != mode:
            factors.extend([
                {"key": "pending_mode", "value": candidate},
                {"key": "pending_dwell_age", "value": 12.0},
            ])
        if mode == "gaming":
            factors.append({
                "key": "gaming_qualification",
                "value": "foreground_game",
            })
        return factors

    def establish_couch_contradiction(
        self,
        presence: PresenceFusion,
        *,
        now: datetime,
        desk_age_seconds: float,
        desktop_absence_age_seconds: float = 0,
        couch_age_seconds: float = 0,
        couch_zone: str | None = "couch",
        couch_face_present: bool = True,
    ) -> PresenceReading:
        self.observe(
            presence,
            source="desktop",
            captured_at=now - timedelta(seconds=desk_age_seconds),
            face_present=True,
            zone="desk",
        )
        self.observe(
            presence,
            source="desktop",
            captured_at=now - timedelta(seconds=desktop_absence_age_seconds),
            face_present=False,
            zone=None,
        )
        return self.observe(
            presence,
            source="latitude",
            captured_at=now - timedelta(seconds=couch_age_seconds),
            face_present=couch_face_present,
            zone=couch_zone,
        )

    @staticmethod
    def hold_process_mode(
        engine: AutomationEngine,
        mode: str,
        factors: list[dict],
        now: datetime,
    ) -> None:
        engine._current_mode = mode
        engine._mode_source = "process"
        engine._mode_source_key = (
            f"process:{next(f['value'] for f in factors if f['key'] == 'device')}"
        )
        engine._record_process_semantic(mode, factors, now)

    async def test_fresh_committed_latitude_couch_enters_relax(self, context):
        engine, presence, _ = context
        now = datetime.now(timezone.utc)
        reading = self.observe_couch(presence, now)

        await engine.notify_presence_observation(reading)

        assert engine._current_mode == "idle"
        assert engine.current_mode == "relax"
        assert engine.override_source == "physical_context_relax"

    async def test_no_latitude_evidence_leaves_idle_unchanged(self, context):
        engine, _, _ = context

        await engine._evaluate_physical_context_relax(
            now=datetime.now(tz=TZ),
            trigger="test",
        )

        assert engine.current_mode == "idle"
        assert engine.manual_override is False

    @pytest.mark.parametrize(
        ("enabled", "paused", "healthy", "age_seconds"),
        [
            (False, False, True, 0),
            (True, True, True, 0),
            (True, False, False, 0),
            (True, False, True, 9),
        ],
    )
    async def test_unavailable_or_stale_latitude_cannot_enter(
        self,
        context,
        enabled,
        paused,
        healthy,
        age_seconds,
    ):
        engine, presence, camera = context
        now = datetime.now(timezone.utc)
        camera.enabled = enabled
        camera._paused = paused
        camera.healthy = healthy
        self.observe(
            presence,
            source="latitude",
            captured_at=now - timedelta(seconds=age_seconds),
            face_present=True,
            zone="couch",
        )

        await engine._evaluate_physical_context_relax(now=now, trigger="test")

        assert engine.manual_override is False

    @pytest.mark.parametrize("mode", ["working", "watching", "gaming"])
    async def test_fresh_semantic_process_blocks_entry(self, context, mode):
        engine, presence, _ = context
        now = datetime.now(tz=TZ)
        self.observe_couch(presence, now)
        engine._record_process_semantic(
            mode,
            [{"key": "device", "value": "desktop"}],
            now,
        )

        await engine._evaluate_physical_context_relax(now=now, trigger="test")

        assert engine.manual_override is False

    async def test_process_age_31_to_299_does_not_block_entry(self, context):
        engine, presence, _ = context
        now = datetime.now(tz=TZ)
        self.observe_couch(presence, now)
        engine._record_process_semantic(
            "working",
            [{"key": "device", "value": "desktop"}],
            now - timedelta(seconds=31),
        )

        await engine._evaluate_physical_context_relax(now=now, trigger="test")

        assert engine.override_source == "physical_context_relax"
        assert SOURCE_STALE_SECONDS == 300

    async def test_fresh_process_immediately_preempts_active_fallback(self, context):
        engine, presence, _ = context
        now = datetime.now(timezone.utc)
        reading = self.observe_couch(presence, now)
        await engine.notify_presence_observation(reading)

        await engine.report_activity(
            "gaming",
            source="process",
            factors=[{"key": "device", "value": "desktop"}],
        )

        assert engine.current_mode == "gaming"
        assert engine.manual_override is False

    async def test_held_detector_report_preserves_raw_candidate_and_ownership(
        self, context, monkeypatch,
    ):
        from tests.test_activity_detector import _make_detector

        engine, _, _ = context
        monkeypatch.setenv("HOME_HUB_AGENT_DEVICE", "desktop")
        detector = _make_detector(
            processes={"rustclient.exe", "firefox.exe"}, fg_proc="rustclient.exe",
            browser_playback_status="playing",
        )
        with patch("backend.services.pc_agent.activity_detector.time.monotonic", return_value=0.0):
            mode = detector.detect()
            factors = detector.build_factors()
        await engine.report_activity(mode, "process", factors)
        detector._get_foreground_process_identity = lambda: (
            "firefox.exe", "Video - YouTube - Mozilla Firefox", None,
        )
        detector._get_foreground_window = lambda: (
            "firefox.exe", "Video - YouTube - Mozilla Firefox",
        )
        with patch("backend.services.pc_agent.activity_detector.time.monotonic", return_value=5.0):
            mode = detector.detect()
            factors = detector.build_factors()
        await engine.report_activity(mode, "process", factors)
        evidence = engine.get_activity_context()["process_evidence_by_device"]["desktop"]
        assert evidence["committed_mode"] == "gaming"
        assert evidence["candidate_mode"] == "watching"
        assert engine._mode_source_key == "process:desktop"

    async def test_working_couch_handoff_under_30_seconds_stays_blocked(
        self, context,
    ):
        engine, presence, _ = context
        now = datetime.now(timezone.utc)
        factors = self.process_factors(
            "working", candidate_mode="idle", idle_seconds=15,
        )
        self.hold_process_mode(engine, "working", factors, now)
        self.establish_couch_contradiction(
            presence, now=now, desk_age_seconds=29,
        )

        await engine._evaluate_physical_context_relax(now=now, trigger="test")

        assert engine.manual_override is False
        arbitration = engine.get_activity_context()[
            "physical_context_process_arbitration"
        ]
        assert arbitration["state"] == "veto"
        assert arbitration["reason"] == "desktop_process_intent_active"

    @pytest.mark.parametrize("mode", ["working", "gaming"])
    async def test_strong_couch_handoff_discounts_desktop_process_intent(
        self, context, mode,
    ):
        engine, presence, _ = context
        now = datetime.now(timezone.utc)
        factors = self.process_factors(
            mode,
            candidate_mode="idle" if mode == "working" else mode,
            idle_seconds=0,
        )
        self.hold_process_mode(engine, mode, factors, now)
        self.establish_couch_contradiction(
            presence, now=now, desk_age_seconds=31,
        )

        await engine._evaluate_physical_context_relax(now=now, trigger="test")

        assert engine.override_source == "physical_context_relax"
        assert engine.current_mode == "relax"
        context_row = engine.get_activity_context()
        arbitration = context_row["physical_context_process_arbitration"]
        assert arbitration["state"] == "discounted"
        assert arbitration["reason"] == "stale_desktop_process_discounted"
        assert arbitration["committed_mode"] == mode
        assert arbitration["candidate_mode"] == factors[1]["value"]
        assert arbitration["candidate_reason"] == f"foreground_{mode}"
        assert arbitration["idle_seconds"] == 0.0
        if mode == "gaming":
            assert arbitration["gaming_qualification"] == "foreground_game"
        assert set(context_row["process_evidence_by_device"]) == {"desktop"}

    async def test_repeated_working_heartbeats_remain_discounted_and_non_preempting(
        self, context,
    ):
        engine, presence, _ = context
        now = datetime.now(timezone.utc)
        factors = self.process_factors(
            "working", candidate_mode="idle", idle_seconds=15,
        )
        self.hold_process_mode(engine, "working", factors, now)
        self.establish_couch_contradiction(
            presence, now=now, desk_age_seconds=31,
        )
        await engine._evaluate_physical_context_relax(now=now, trigger="entry")

        await engine.report_activity("working", "process", factors)
        await engine.report_activity("working", "process", factors)

        assert engine.override_source == "physical_context_relax"
        assert engine.current_mode == "relax"
        evidence = engine.get_activity_context()["process_evidence_by_device"]
        assert len(evidence) == 1
        assert evidence["desktop"]["committed_mode"] == "working"
        assert engine.get_activity_context()[
            "physical_context_process_arbitration"
        ]["state"] == "discounted"

    async def test_discounted_heartbeat_respects_existing_couch_loss_debounce(
        self, context,
    ):
        engine, presence, _ = context
        now = datetime.now(timezone.utc)
        factors = self.process_factors("working")
        self.hold_process_mode(engine, "working", factors, now)
        self.establish_couch_contradiction(
            presence, now=now, desk_age_seconds=31,
        )
        await engine._evaluate_physical_context_relax(now=now, trigger="entry")
        loss_at = now + timedelta(seconds=2)
        self.observe(
            presence,
            source="latitude",
            captured_at=loss_at,
            face_present=False,
            zone=None,
        )
        await engine._evaluate_physical_context_relax(
            now=loss_at, trigger="loss_started",
        )
        engine._record_process_semantic("working", factors, loss_at)

        self.observe(
            presence,
            source="desktop",
            captured_at=loss_at + timedelta(seconds=29),
            face_present=False,
            zone=None,
        )
        await engine._evaluate_physical_context_relax(
            now=loss_at + timedelta(seconds=29), trigger="heartbeat",
        )
        assert engine.override_source == "physical_context_relax"

        self.observe(
            presence,
            source="desktop",
            captured_at=loss_at + timedelta(seconds=30),
            face_present=False,
            zone=None,
        )
        await engine._evaluate_physical_context_relax(
            now=loss_at + timedelta(seconds=30), trigger="loss_threshold",
        )
        assert engine.manual_override is False
        assert engine.current_mode == "working"

    def test_process_evidence_device_cardinality_is_bounded(self, context):
        engine, _, _ = context
        now = datetime.now(timezone.utc)

        for index in range(10):
            engine._record_process_semantic(
                "working",
                self.process_factors("working", device=f"device-{index}"),
                now + timedelta(milliseconds=index),
            )

        evidence = engine.get_activity_context()["process_evidence_by_device"]
        assert len(evidence) == 8
        assert "device-0" not in evidence
        assert "device-1" not in evidence

    async def test_fresh_desktop_face_restores_underlying_working_immediately(
        self, context,
    ):
        engine, presence, _ = context
        now = datetime.now(timezone.utc)
        factors = self.process_factors("working")
        self.hold_process_mode(engine, "working", factors, now)
        self.establish_couch_contradiction(
            presence, now=now, desk_age_seconds=31,
        )
        await engine._evaluate_physical_context_relax(now=now, trigger="entry")

        desk = self.observe(
            presence,
            source="desktop",
            captured_at=datetime.now(timezone.utc),
            face_present=True,
            zone=None,
        )
        await engine.notify_presence_observation(desk)

        assert engine.manual_override is False
        assert engine.current_mode == "working"
        assert engine.get_activity_context()[
            "physical_context_process_arbitration"
        ]["state"] == "veto"

    @pytest.mark.parametrize(
        ("couch_zone", "couch_face_present", "couch_age_seconds"),
        [(None, True, 0), ("couch", False, 0), ("couch", True, 9)],
    )
    async def test_weak_uncommitted_or_stale_couch_cannot_discount(
        self,
        context,
        couch_zone,
        couch_face_present,
        couch_age_seconds,
    ):
        engine, presence, _ = context
        now = datetime.now(timezone.utc)
        factors = self.process_factors("working")
        self.hold_process_mode(engine, "working", factors, now)
        self.establish_couch_contradiction(
            presence,
            now=now,
            desk_age_seconds=31,
            couch_zone=couch_zone,
            couch_face_present=couch_face_present,
            couch_age_seconds=couch_age_seconds,
        )

        await engine._evaluate_physical_context_relax(now=now, trigger="test")

        assert engine.manual_override is False
        assert engine.get_activity_context()[
            "physical_context_process_arbitration"
        ]["state"] == "veto"

    @pytest.mark.parametrize("absence", ["missing", "stale"])
    async def test_missing_or_stale_desktop_absence_cannot_discount(
        self, context, absence,
    ):
        engine, presence, _ = context
        now = datetime.now(timezone.utc)
        factors = self.process_factors("working")
        self.hold_process_mode(engine, "working", factors, now)
        self.observe(
            presence,
            source="desktop",
            captured_at=now - timedelta(seconds=31),
            face_present=True,
            zone="desk",
        )
        if absence == "stale":
            self.observe(
                presence,
                source="desktop",
                captured_at=now - timedelta(seconds=9),
                face_present=False,
                zone=None,
            )
        self.observe_couch(presence, now)

        await engine._evaluate_physical_context_relax(now=now, trigger="test")

        assert engine.manual_override is False
        assert engine.get_activity_context()[
            "physical_context_process_arbitration"
        ]["state"] == "veto"

    async def test_non_desktop_process_intent_is_never_discounted(self, context):
        engine, presence, _ = context
        now = datetime.now(timezone.utc)
        factors = self.process_factors("working", device="latitude")
        self.hold_process_mode(engine, "working", factors, now)
        self.establish_couch_contradiction(
            presence, now=now, desk_age_seconds=31,
        )

        await engine._evaluate_physical_context_relax(now=now, trigger="test")

        assert engine.manual_override is False
        arbitration = engine.get_activity_context()[
            "physical_context_process_arbitration"
        ]
        assert arbitration["state"] == "veto"
        assert arbitration["device"] == "latitude"

    @pytest.mark.parametrize("mode", ["working", "gaming"])
    async def test_desk_present_process_intent_remains_authoritative(
        self, context, mode,
    ):
        engine, presence, _ = context
        now = datetime.now(timezone.utc)
        factors = self.process_factors(mode)
        self.hold_process_mode(engine, mode, factors, now)
        self.observe_couch(presence, now)
        self.observe(
            presence,
            source="desktop",
            captured_at=now,
            face_present=True,
            zone="desk",
        )

        await engine._evaluate_physical_context_relax(now=now, trigger="test")

        assert engine.manual_override is False
        assert engine.get_activity_context()[
            "physical_context_process_arbitration"
        ]["state"] == "veto"

    async def test_watching_stays_authoritative_despite_couch_contradiction(
        self, context,
    ):
        engine, presence, _ = context
        now = datetime.now(timezone.utc)
        factors = self.process_factors(
            "watching", candidate_mode="idle", idle_seconds=900,
        )
        self.hold_process_mode(engine, "watching", factors, now)
        self.establish_couch_contradiction(
            presence, now=now, desk_age_seconds=31,
        )

        await engine._evaluate_physical_context_relax(now=now, trigger="test")

        assert engine.manual_override is False
        arbitration = engine.get_activity_context()[
            "physical_context_process_arbitration"
        ]
        assert arbitration["state"] == "veto"
        assert arbitration["committed_mode"] == "watching"
        assert arbitration["idle_seconds"] == 900.0

    @pytest.mark.parametrize("blocker", ["manual", "dnd", "away", "cooldown"])
    async def test_existing_authority_still_blocks_discounted_working_handoff(
        self, context, blocker,
    ):
        engine, presence, _ = context
        now = datetime.now(timezone.utc)
        factors = self.process_factors("working")
        self.hold_process_mode(engine, "working", factors, now)
        self.establish_couch_contradiction(
            presence, now=now, desk_age_seconds=31,
        )
        if blocker == "manual":
            await engine.set_manual_override("working", source="api:test")
        elif blocker == "dnd":
            engine._dnd._enabled = True
            engine._dnd._expiry = now + timedelta(hours=1)
        elif blocker == "away":
            engine._external_off_detected = True
        else:
            engine._user_cleared_override_at = now
            engine._user_clear_allows_physical_context_relax = False

        await engine._evaluate_physical_context_relax(now=now, trigger="test")

        assert engine.override_source != "physical_context_relax"
        if blocker == "manual":
            assert engine.override_source == "api:test"

    async def test_unsupported_activity_suggestion_does_not_displace(self, context):
        engine, presence, _ = context
        now = datetime.now(timezone.utc)
        reading = self.observe_couch(presence, now)
        await engine.notify_presence_observation(reading)

        await engine.report_activity("working", source="audio_ml")

        assert engine.current_mode == "relax"
        assert engine.override_source == "physical_context_relax"

    async def test_manual_dnd_and_away_each_block_entry(self, context):
        engine, presence, _ = context
        now = datetime.now(tz=TZ)
        self.observe_couch(presence, now)

        await engine.set_manual_override("working", source="api:test")
        await engine._evaluate_physical_context_relax(now=now, trigger="manual")
        assert engine.override_source == "api:test"

        await engine.clear_override(source="api:test")
        engine._external_off_detected = True
        await engine._evaluate_physical_context_relax(now=now, trigger="away")
        assert engine.manual_override is False

        engine._external_off_detected = False
        engine._dnd._enabled = True
        engine._dnd._expiry = now + timedelta(hours=1)
        await engine._evaluate_physical_context_relax(now=now, trigger="dnd")
        assert engine.manual_override is False

    async def test_presence_loss_releases_at_30s_without_brief_churn(self, context):
        engine, presence, _ = context
        now = datetime.now(tz=TZ)
        self.observe_couch(presence, now)
        await engine._evaluate_physical_context_relax(now=now, trigger="entry")
        self.observe(
            presence,
            source="latitude",
            captured_at=now + timedelta(seconds=1),
            face_present=False,
            zone="couch",
        )
        await engine._evaluate_physical_context_relax(
            now=now + timedelta(seconds=1),
            trigger="loss_started",
        )

        await engine._evaluate_physical_context_relax(
            now=now + timedelta(seconds=29),
            trigger="brief_loss",
        )
        assert engine.override_source == "physical_context_relax"

        await engine._evaluate_physical_context_relax(
            now=now + timedelta(seconds=30),
            trigger="loss",
        )
        assert engine.override_source == "physical_context_relax"

        await engine._evaluate_physical_context_relax(
            now=now + timedelta(seconds=31),
            trigger="loss_threshold",
        )
        assert engine.manual_override is False
        assert engine.current_mode == "idle"

    async def test_presence_loss_releases_at_exactly_30_continuous_seconds(
        self, context,
    ):
        engine, presence, _ = context
        now = datetime.now(tz=TZ)
        self.observe_couch(presence, now)
        await engine._evaluate_physical_context_relax(now=now, trigger="entry")
        loss_started_at = now + timedelta(seconds=2)
        self.observe(
            presence,
            source="latitude",
            captured_at=loss_started_at,
            face_present=False,
            zone="couch",
        )

        await engine._evaluate_physical_context_relax(
            now=loss_started_at,
            trigger="loss_started",
        )
        await engine._evaluate_physical_context_relax(
            now=loss_started_at + timedelta(seconds=29, milliseconds=999),
            trigger="before_threshold",
        )
        assert engine.override_source == "physical_context_relax"

        await engine._evaluate_physical_context_relax(
            now=loss_started_at + timedelta(seconds=30),
            trigger="at_threshold",
        )
        assert engine.manual_override is False
        assert engine.current_mode == "idle"

    async def test_loss_timer_survives_new_absent_observations_and_resets_on_couch(
        self, context,
    ):
        engine, presence, _ = context
        now = datetime.now(tz=TZ)
        couch = self.observe_couch(presence, now)
        await engine.notify_presence_observation(couch)
        loss_started_at = now + timedelta(seconds=1)
        absent = self.observe(
            presence,
            source="latitude",
            captured_at=loss_started_at,
            face_present=False,
            zone="couch",
        )
        await engine._evaluate_physical_context_relax(
            now=loss_started_at,
            trigger="first_loss",
        )

        later_absent = self.observe(
            presence,
            source="latitude",
            captured_at=loss_started_at + timedelta(seconds=20),
            face_present=False,
            zone=None,
        )
        await engine._evaluate_physical_context_relax(
            now=later_absent.captured_at,
            trigger="continued_loss",
        )
        assert engine._physical_context_presence_lost_at == absent.captured_at

        renewed = self.observe(
            presence,
            source="latitude",
            captured_at=loss_started_at + timedelta(seconds=25),
            face_present=True,
            zone="couch",
        )
        await engine._evaluate_physical_context_relax(
            now=renewed.captured_at,
            trigger="renewed_couch",
        )
        assert engine.override_source == "physical_context_relax"
        assert engine._physical_context_presence_lost_at is None

        second_loss = self.observe(
            presence,
            source="latitude",
            captured_at=loss_started_at + timedelta(seconds=26),
            face_present=False,
            zone="couch",
        )
        await engine._evaluate_physical_context_relax(
            now=second_loss.captured_at,
            trigger="second_loss",
        )
        assert engine._physical_context_presence_lost_at == second_loss.captured_at

    async def test_desktop_conflict_vetoes_entry_and_logs(self, context, caplog):
        engine, presence, _ = context
        now = datetime.now(tz=TZ)
        self.observe_couch(presence, now)
        self.observe(
            presence,
            source="desktop",
            captured_at=now,
            face_present=True,
            zone="desk",
        )

        with caplog.at_level("INFO"):
            await engine._evaluate_physical_context_relax(now=now, trigger="test")

        assert engine.manual_override is False
        assert "simultaneous fresh couch and desk" in caplog.text

    @pytest.mark.parametrize("zone", [None, "couch"])
    async def test_fresh_desktop_face_vetoes_entry_regardless_of_zone(
        self, context, zone,
    ):
        engine, presence, _ = context
        now = datetime.now(tz=TZ)
        self.observe_couch(presence, now)
        self.observe(
            presence,
            source="desktop",
            captured_at=now,
            face_present=True,
            zone=zone,
        )

        await engine._evaluate_physical_context_relax(now=now, trigger="test")

        assert engine.manual_override is False

    async def test_newer_idle_clears_device_veto_without_second_dwell(self, context):
        engine, presence, _ = context
        now = datetime.now(tz=TZ)
        self.observe_couch(presence, now)
        engine._record_process_semantic(
            "working",
            [{"key": "device", "value": "desktop"}],
            now,
        )
        await engine._evaluate_physical_context_relax(now=now, trigger="blocked")
        assert engine.manual_override is False

        await engine.report_activity(
            "idle",
            source="process",
            factors=[{"key": "device", "value": "desktop"}],
        )

        assert engine.override_source == "physical_context_relax"

    async def test_non_sleeping_clear_keeps_cooldown(self, context):
        engine, presence, _ = context
        now = datetime.now(tz=TZ)
        await engine.set_manual_override("relax", source="api:test")
        await engine.clear_override(source="api:test")
        self.observe_couch(presence, now)

        await engine._evaluate_physical_context_relax(now=now, trigger="test")

        assert engine.manual_override is False
        assert engine._user_clear_allows_physical_context_relax is False

    async def test_respawn_sleeping_resume_requires_new_real_camera_commit(
        self, mock_hue, mock_hue_v2, mock_ws,
    ):
        presence = PresenceFusion()
        engine = AutomationEngine(
            hue=mock_hue,
            hue_v2=mock_hue_v2,
            ws_manager=mock_ws,
            presence_fusion=presence,
        )
        stale_camera = CameraService(mock_ws, engine)
        engine.register_on_mode_change(stale_camera.on_mode_change)
        prior_latitude = PresenceReading(
            source="latitude", captured_at=datetime.now(timezone.utc),
            face_present=True, face_confidence=0.9, detection_source="face",
            zone="desk", posture="upright",
        )
        presence.on_observation(prior_latitude)
        assert presence.get_source_reading("latitude") is prior_latitude
        app = SimpleNamespace(
            state=SimpleNamespace(
                automation=engine,
                ws_manager=mock_ws,
                presence=presence,
                camera_service=stale_camera,
            )
        )

        async def start_camera(camera):
            camera._enabled = True
            camera._cap = MagicMock()

        with (
            patch.object(CameraService, "start", start_camera),
            patch.object(CameraService, "poll_loop", new_callable=AsyncMock),
        ):
            result = await spawn_camera_service(app, reason="test_respawn")
            await asyncio.sleep(0)

        assert result["status"] == "ok"
        pending_recompose = engine._fixture_comfort_expiry_task
        if pending_recompose is not None:
            await pending_recompose
        assert presence.get_source_reading("latitude") is None
        camera = app.state.camera_service
        assert camera is not stale_camera
        assert presence.on_observation in camera._observation_callbacks
        assert (
            presence.invalidate_source
            in camera._observation_invalidation_callbacks
        )
        assert (
            engine.notify_presence_source_invalidated
            in camera._observation_invalidation_callbacks
        )
        assert engine._presence_fusion is presence

        before_sleep = datetime.now(timezone.utc)
        camera._last_detection = "present"
        camera._last_detection_at = before_sleep
        camera._last_confidence = 0.9
        camera._last_detection_source = "face"
        camera._last_zone = "couch"
        camera._last_zone_at = before_sleep
        camera._face_anchor_at["couch"] = before_sleep
        desktop = self.observe(
            presence,
            source="desktop",
            captured_at=before_sleep,
            face_present=False,
            zone="desk",
        )
        stale = PresenceReading(
            source="latitude",
            captured_at=before_sleep,
            face_present=True,
            face_confidence=0.9,
            detection_source="face",
            zone="couch",
        )
        for callback in camera._observation_callbacks:
            callback(stale)
        assert presence.get_source_reading("latitude") is stale
        assert presence.get_source_reading("desktop") is desktop

        await camera.on_mode_change("sleeping")
        engine._manual_override = True
        engine._override_mode = "sleeping"
        engine._override_source = "api:test"
        camera._open_capture_async = AsyncMock(return_value=AsyncMock())

        await engine.clear_override(source="api:test", user_requested_auto=True)

        assert camera.healthy is False
        assert camera.zone is None
        assert presence.get_source_reading("latitude") is None
        assert presence.get_source_reading("desktop") is desktop
        await engine._evaluate_physical_context_relax(
            now=datetime.now(timezone.utc), trigger="immediate_resume",
        )
        assert engine._current_mode == "idle"
        assert engine.current_mode == "idle"
        assert engine.manual_override is False

        first_at = datetime.now(timezone.utc)
        camera._last_detection = "present"
        camera._last_detection_at = first_at
        camera._last_confidence = 0.9
        camera._last_detection_source = "face"
        camera._apply_zone_hysteresis("couch", present_observed=True)
        first = PresenceReading(
            source="latitude",
            captured_at=first_at,
            face_present=True,
            face_confidence=0.9,
            detection_source="face",
            zone=camera.zone,
        )
        for callback in camera._observation_callbacks:
            callback(first)
        await engine.notify_presence_observation(first)

        assert camera.healthy is True
        assert camera.zone is None
        assert engine.current_mode == "idle"
        assert engine.manual_override is False

        camera._candidate_zone_since = (
            datetime.now(timezone.utc) - timedelta(seconds=15)
        )
        camera._apply_zone_hysteresis("couch", present_observed=True)
        committed_at = datetime.now(timezone.utc)
        camera._last_detection_at = committed_at
        committed = PresenceReading(
            source="latitude",
            captured_at=committed_at,
            face_present=True,
            face_confidence=0.9,
            detection_source="face",
            zone=camera.zone,
        )
        for callback in camera._observation_callbacks:
            callback(committed)
        engine._apply_mode = AsyncMock()
        await engine.notify_presence_observation(committed)
        await camera._maybe_notify_camera_commit(
            zone_before=None, posture_before=None,
        )

        assert camera.zone == "couch"
        assert engine._current_mode == "idle"
        assert engine.current_mode == "relax"
        assert engine.override_source == "physical_context_relax"
        engine._apply_mode.assert_awaited_once_with("relax", force_resend=True)

    async def test_sleeping_clear_exempts_only_physical_context(self, context):
        engine, presence, camera = context
        engine._manual_override = True
        engine._override_mode = "sleeping"
        engine._override_source = "api:test"
        camera._paused = True
        engine.register_on_mode_change(camera.on_mode_change)

        await engine.clear_override(source="api:test", user_requested_auto=True)

        assert camera._paused is False
        assert camera.healthy is False
        await engine.set_manual_override("relax", source="ambient_relax")
        assert engine.manual_override is False

        camera.healthy = True
        camera.last_detection_at = datetime.now(timezone.utc)
        unknown = self.observe(
            presence,
            source="latitude",
            captured_at=datetime.now(timezone.utc),
            face_present=True,
            zone=None,
        )
        await engine.notify_presence_observation(unknown)
        assert engine.manual_override is False

        committed = self.observe(
            presence,
            source="latitude",
            captured_at=datetime.now(timezone.utc),
            face_present=True,
            zone="couch",
        )
        await engine.notify_presence_observation(committed)

        assert engine.override_source == "physical_context_relax"
        assert engine._user_clear_allows_physical_context_relax is True

    def test_source_preserves_per_light_overrides(self):
        assert "physical_context_relax" in PRESERVE_PER_LIGHT_OVERRIDE_SOURCES

    async def test_transient_desktop_face_does_not_churn_active_couch_relax_over_idle(
        self, context,
    ):
        engine, presence, _ = context
        now = datetime.now(tz=TZ)
        couch = self.observe_couch(presence, now)
        await engine.notify_presence_observation(couch)
        assert engine.override_source == "physical_context_relax"

        engine._apply_time_based = AsyncMock()
        engine._apply_mode = AsyncMock()

        # A single fresh desktop face can be a contradictory frame while the
        # committed Latitude couch evidence remains fresh.  It must not tear
        # down Relax to legacy Idle and then immediately re-enter Relax when
        # the next desktop heartbeat retracts the face.
        desk = self.observe(
            presence,
            source="desktop",
            captured_at=now + timedelta(seconds=1),
            face_present=True,
            zone="desk",
        )
        await engine.notify_presence_observation(desk)

        desktop_absent = self.observe(
            presence,
            source="desktop",
            captured_at=now + timedelta(seconds=2),
            face_present=False,
            zone=None,
        )
        await engine.notify_presence_observation(desktop_absent)

        assert engine.override_source == "physical_context_relax"
        assert engine.current_mode == "relax"
        assert engine.activity == "relax"
        engine._apply_time_based.assert_not_awaited()
        engine._apply_mode.assert_not_awaited()

    async def test_fresh_desktop_conflict_releases_after_couch_authority_is_gone(
        self, context,
    ):
        engine, presence, _ = context
        now = datetime.now(tz=TZ)
        couch = self.observe_couch(presence, now)
        await engine.notify_presence_observation(couch)
        self.observe(
            presence,
            source="latitude",
            captured_at=now + timedelta(seconds=1),
            face_present=False,
            zone=None,
        )
        desk = self.observe(
            presence,
            source="desktop",
            captured_at=now + timedelta(seconds=1),
            face_present=True,
            zone="desk",
        )

        await engine.notify_presence_observation(desk)

        assert engine.manual_override is False
        assert engine.current_mode == "idle"
        assert engine.activity == "general"

    @pytest.mark.parametrize("zone", [None, "couch"])
    async def test_fresh_desktop_face_holds_relax_while_couch_remains_qualified(
        self, context, zone,
    ):
        engine, presence, _ = context
        now = datetime.now(tz=TZ)
        couch = self.observe_couch(presence, now)
        await engine.notify_presence_observation(couch)
        desktop = self.observe(
            presence,
            source="desktop",
            captured_at=now,
            face_present=True,
            zone=zone,
        )

        await engine.notify_presence_observation(desktop)

        assert engine.manual_override is True
        assert engine.override_source == "physical_context_relax"
        assert engine.current_mode == "relax"

    async def test_away_release_clears_without_relighting(self, context):
        engine, presence, _ = context
        now = datetime.now(tz=TZ)
        couch = self.observe_couch(presence, now)
        await engine.notify_presence_observation(couch)
        engine._apply_mode = AsyncMock()
        engine._apply_time_based = AsyncMock()
        engine._external_off_detected = True

        await engine._evaluate_physical_context_relax(
            now=now, trigger="away",
        )

        assert engine.manual_override is False
        engine._apply_mode.assert_not_awaited()
        engine._apply_time_based.assert_not_awaited()

    async def test_commit_after_entry_does_not_repaint_idle_or_relax(self, context):
        engine, presence, _ = context
        now = datetime.now(tz=TZ)
        couch = self.observe_couch(presence, now)
        await engine.notify_presence_observation(couch)
        engine._apply_mode = AsyncMock()

        await engine.notify_camera_commit()

        engine._apply_mode.assert_not_awaited()

    async def test_explicit_user_mode_preempts_active_fallback(self, context):
        engine, presence, _ = context
        couch = self.observe(
            presence,
            source="latitude",
            captured_at=datetime.now(tz=TZ),
            face_present=True,
            zone="couch",
        )
        await engine.notify_presence_observation(couch)

        await engine.set_manual_override("working", source="api:test")

        assert engine.current_mode == "working"
        assert engine.override_source == "api:test"


# ---------------------------------------------------------------------------
class TestDeskFixtureComfortIntegration:
    @staticmethod
    def _desk_presence():
        presence = MagicMock()
        presence.latest_zone.return_value = "desk"
        presence.latest_posture.return_value = None
        presence.latest_zone_posture.return_value = ('desk', None)
        return presence

    async def test_working_learner_clear_overlay_cannot_relift_l5(
        self, engine, mock_hue,
    ):
        weather = MagicMock()
        weather.get_actuator_context.return_value = {
            "weather": {"description": "Clear"},
            "provenance": "station_observation",
        }
        learner = MagicMock()
        learner.get_overlay.return_value = {"5": {"bri": 113}}
        engine._weather_service = weather
        engine._lighting_learner = learner
        engine._presence_fusion = self._desk_presence()
        engine._current_mode = "working"
        engine._get_time_period = lambda now=None: "night"

        await engine._apply_mode("working")

        assert mock_hue._lights["5"]["bri"] == 60
        call = learner.get_overlay.call_args
        assert call.args[:3] == ("working", "night", "clear")
        assert call.kwargs["zone"] == "desk"

    async def test_gameday_late_desktop_desk_commit_reapplies_l5_comfort(
        self, engine, mock_hue,
    ):
        presence = PresenceFusion()
        engine._presence_fusion = presence
        engine._get_time_period = lambda now=None: "day"
        engine._manual_override = True
        engine._override_mode = "gameday"
        engine._override_source = "gameday:auto"

        # Game Day can legitimately settle before a physical zone is known.
        await engine._apply_mode("gameday")
        assert mock_hue._lights["5"]["bri"] == 200

        reading = PresenceReading(
            source="desktop",
            captured_at=datetime.now(timezone.utc),
            face_present=True,
            face_confidence=0.9,
            detection_source="face",
            zone="desk",
            posture="upright",
        )
        presence.on_observation(reading)
        await engine.notify_presence_observation(reading)
        await engine.notify_camera_commit()

        assert mock_hue._lights["5"]["bri"] == 90
        assert mock_hue._lights["2"]["bri"] == 200

    @pytest.mark.parametrize("mode", ["gameday", "pregameday"])
    async def test_game_day_brief_desk_dropout_keeps_l5_capped(
        self, engine, mock_hue, mode,
    ):
        presence = PresenceFusion()
        engine._presence_fusion = presence
        engine._get_time_period = lambda now=None: "day"
        presence.on_observation(PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=True, face_confidence=0.9, detection_source="face",
            zone="desk", posture="upright",
        ))
        # Direct actuation must use the currently owned effective mode.
        engine._current_mode = mode
        assert engine.effective_mode == mode
        await engine._apply_mode(mode)
        assert mock_hue._lights["5"]["bri"] == 90

        presence.on_observation(PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=False, face_confidence=0.0, detection_source="face",
            zone=None, posture=None,
        ))
        assert presence.latest_zone() is None

        await engine._apply_mode(mode, force_resend=True)
        assert mock_hue._lights["5"]["bri"] == 90

    async def test_gaming_brief_desk_dropout_keeps_screen_sync_l5_capped(
        self, engine, mock_hue,
    ):
        presence = PresenceFusion()
        sync = ScreenSyncService(
            mock_hue, target_light_ids=["2", "5"],
            transition_boundary=engine.lighting_transition_boundary,
        )
        engine._presence_fusion = presence
        engine._screen_sync = sync
        engine._current_mode = "gaming"
        engine._get_time_period = lambda now=None: "day"

        confirmed = PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=True, face_confidence=0.9, detection_source="face",
            zone="desk", posture="upright",
        )
        presence.on_observation(confirmed)
        await engine._apply_mode("gaming")
        assert sync._accepted_gaming_targets["5"]["bri"] == 56

        # One raw no-face frame removes instantaneous latest_zone(), but the
        # recent physical Desk high-water must keep the comfort target stable.
        presence.on_observation(PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=False, face_confidence=0.0, detection_source="face",
            zone=None, posture=None,
        ))
        assert presence.latest_zone() is None

        await engine._apply_mode("gaming", force_resend=True)
        assert sync._accepted_gaming_targets["5"]["bri"] == 56
        await sync.apply_color(
            "5", 220, 40, 40, mode="gaming", period="day",
        )
        assert mock_hue._lights["5"]["bri"] == 56

    async def test_sticky_desk_only_applies_fixture_ceiling_not_general_lux_balance(
        self, engine, mock_hue,
    ):
        presence = PresenceFusion()
        engine._presence_fusion = presence
        presence.on_observation(PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=True, face_confidence=0.9, detection_source="face",
            zone="desk", posture="upright",
        ))
        presence.on_observation(PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=False, face_confidence=0.0, detection_source="face",
            zone=None, posture=None,
        ))

        assert presence.latest_zone() is None
        assert engine._fixture_comfort_zone() == "desk"
        with patch(
            "backend.services.automation_engine._apply_general_desk_lux_balance",
        ) as desk_lux:
            engine._compose_general_state(
                resolve_activity_state("general", "day"), "day",
            )
        desk_lux.assert_not_called()

    async def test_sticky_desk_expiry_keeps_gaming_glass_ceiling(
        self, engine, mock_hue,
    ):
        presence = PresenceFusion()
        sync = ScreenSyncService(
            mock_hue, target_light_ids=["2", "5"],
            transition_boundary=engine.lighting_transition_boundary,
        )
        engine._presence_fusion = presence
        engine._screen_sync = sync
        engine._current_mode = "gaming"
        engine._get_time_period = lambda now=None: "day"

        confirmed = PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=True, face_confidence=0.9, detection_source="face",
            zone="desk", posture="upright",
        )
        presence.on_observation(confirmed)
        await engine._apply_mode("gaming")
        assert sync._accepted_gaming_targets["5"]["bri"] == 56

        unknown = PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=False, face_confidence=0.0, detection_source="face",
            zone=None, posture=None,
        )
        presence.on_observation(unknown)
        with patch(
            "backend.services.automation_engine.FIXTURE_COMFORT_DESK_STICKY_SECONDS",
            10.0,
        ), patch.object(presence, "seconds_since_at_desk", return_value=10.0) as desk_age:
            await engine.notify_presence_observation(unknown)
            expiry_task = engine._fixture_comfort_expiry_task
            assert expiry_task is not None
            desk_age.return_value = 11.0
            await asyncio.wait_for(expiry_task, timeout=3)

        assert engine._fixture_comfort_expiry_task is None
        assert sync._accepted_gaming_targets["5"]["bri"] == 56

    async def test_superseding_screen_sync_allows_steady_state_reconcile(
        self, engine, mock_hue,
    ):
        presence = PresenceFusion()
        sync = ScreenSyncService(
            mock_hue, target_light_ids=["2", "5"],
            transition_boundary=engine.lighting_transition_boundary,
        )
        engine._presence_fusion = presence
        engine._screen_sync = sync
        engine._current_mode = "gaming"
        engine._get_time_period = lambda now=None: "day"
        presence.on_observation(PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=True, face_confidence=0.9, detection_source="face",
            zone="desk", posture="upright",
        ))

        await engine._apply_mode("gaming")
        await sync.apply_color("5", 200, 20, 20, mode="gaming", period="day")
        assert "5" in engine._applicator.protected_light_ids()

        # Model a direct celebration pulse that bypasses AutomationEngine.
        await mock_hue.set_light("5", {"on": True, "bri": 254, "hue": 1000, "sat": 254})
        assert mock_hue._lights["5"]["bri"] == 254

        engine.supersede_screen_sync_lights({"5"})
        assert "5" not in engine._applicator.protected_light_ids()
        await engine.reapply_current_mode(force_resend=True)
        assert mock_hue._lights["5"]["bri"] == 56

    async def test_unrelated_source_invalidation_rearms_recent_desk_expiry(
        self, engine, mock_hue,
    ):
        presence = PresenceFusion()
        engine._presence_fusion = presence
        engine._get_time_period = lambda now=None: "day"
        engine._manual_override = True
        engine._override_mode = "gaming"
        engine._override_source = "api:test"
        presence.on_observation(PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=True, face_confidence=0.9, detection_source="face",
            zone="desk", posture="upright",
        ))
        await engine._apply_mode("gaming")
        assert mock_hue._lights["5"]["bri"] == 56

        unknown = PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=False, face_confidence=0.0, detection_source="face",
            zone=None, posture=None,
        )
        presence.on_observation(unknown)
        latitude_unknown = PresenceReading(
            source="latitude", captured_at=datetime.now(timezone.utc),
            face_present=False, face_confidence=0.0, detection_source="face",
            zone=None, posture=None,
        )
        presence.on_observation(latitude_unknown)
        with patch(
            "backend.services.automation_engine.FIXTURE_COMFORT_DESK_STICKY_SECONDS",
            0.2,
        ):
            await engine.notify_presence_observation(unknown)
            original_expiry = engine._fixture_comfort_expiry_task
            assert original_expiry is not None

            presence.invalidate_source("latitude")
            engine.notify_presence_source_invalidated("latitude")
            invalidation = engine._fixture_comfort_expiry_task
            assert invalidation is not None and invalidation is not original_expiry
            await invalidation

            rearmed = engine._fixture_comfort_expiry_task
            assert rearmed is not None and rearmed is not invalidation
            await rearmed

        assert engine._fixture_comfort_expiry_task is None
        assert mock_hue._lights["5"]["bri"] == 56

    async def test_presence_source_invalidation_recomposes_manual_gaming(
        self, engine, mock_hue,
    ):
        presence = PresenceFusion()
        engine._presence_fusion = presence
        engine._get_time_period = lambda now=None: "day"
        engine._manual_override = True
        engine._override_mode = "gaming"
        engine._override_source = "api:test"
        presence.on_observation(PresenceReading(
            source="latitude", captured_at=datetime.now(timezone.utc),
            face_present=True, face_confidence=0.9, detection_source="face",
            zone="desk", posture="upright",
        ))
        await engine._apply_mode("gaming")
        assert mock_hue._lights["5"]["bri"] == 56

        presence.invalidate_source("latitude")
        engine.notify_presence_source_invalidated("latitude")
        task = engine._fixture_comfort_expiry_task
        assert task is not None
        await task

        assert engine._fixture_comfort_expiry_task is None
        assert mock_hue._lights["5"]["bri"] == 56

    async def test_close_cancels_pending_fixture_comfort_expiry(
        self, engine,
    ):
        presence = PresenceFusion()
        engine._presence_fusion = presence
        presence.on_observation(PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=True, face_confidence=0.9, detection_source="face",
            zone="desk", posture="upright",
        ))
        unknown = PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=False, face_confidence=0.0, detection_source="face",
            zone=None, posture=None,
        )
        presence.on_observation(unknown)
        engine.reapply_current_mode = AsyncMock()
        engine._refresh_fixture_comfort_expiry_task()
        assert engine._fixture_comfort_expiry_task is not None

        await engine.close()
        await asyncio.sleep(0)

        assert engine._fixture_comfort_expiry_task is None
        engine.reapply_current_mode.assert_not_awaited()

    async def test_recent_desk_comfort_yields_to_current_physical_couch(
        self, engine, mock_hue,
    ):
        presence = PresenceFusion()
        engine._presence_fusion = presence
        engine._get_time_period = lambda now=None: "day"
        presence.on_observation(PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=True, face_confidence=0.9, detection_source="face",
            zone="desk", posture="upright",
        ))
        presence.on_observation(PresenceReading(
            source="latitude", captured_at=datetime.now(timezone.utc),
            face_present=True, face_confidence=0.9, detection_source="face",
            zone="couch", posture="upright",
        ))

        assert presence.seconds_since_at_desk() is not None
        assert engine._fixture_comfort_zone() == "couch"

    async def test_recent_desk_comfort_expires_but_glass_stays_capped_in_gaming(
        self, engine, mock_hue,
    ):
        presence = PresenceFusion()
        engine._presence_fusion = presence
        engine._get_time_period = lambda now=None: "day"
        presence.on_observation(PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=True, face_confidence=0.9, detection_source="face",
            zone="desk", posture="upright",
        ))
        presence.on_observation(PresenceReading(
            source="desktop", captured_at=datetime.now(timezone.utc),
            face_present=False, face_confidence=0.0, detection_source="face",
            zone=None, posture=None,
        ))
        presence._last_at_desk_at = (
            datetime.now(timezone.utc) - timedelta(seconds=31)
        )

        assert engine._fixture_comfort_zone() is None
        # Direct actuation must use the currently owned effective mode.
        engine._current_mode = "gaming"
        assert engine.effective_mode == "gaming"
        await engine._apply_mode("gaming", force_resend=True)
        assert mock_hue._lights["5"]["bri"] == 56

    @pytest.mark.parametrize("mode,cap,room", [("gaming", 56, 180), ("working", 90, 220)])
    async def test_glass_glare_unknown_then_confirmed_move(self, engine, mock_hue, mode, cap, room):
        presence = engine._presence_fusion = PresenceFusion()
        engine._current_mode = mode
        engine._now = lambda: datetime(2026, 4, 13, 13, 0, tzinfo=TZ)
        engine._get_time_period = lambda now=None: "day"

        def observe(zone):
            presence.on_observation(PresenceReading(
                source="desktop", captured_at=datetime.now(timezone.utc),
                face_present=zone == "desk", face_confidence=0.9 if zone == "desk" else 0.0,
                detection_source="pose" if zone == "bed" else "face", zone=zone, posture=None,
            ))

        async def level():
            await engine._apply_mode(mode, force_resend=True)
            return mock_hue._lights["5"]["bri"]

        assert await level() == room
        observe("desk")
        assert await level() == cap
        observe(None)
        with patch.object(presence, "seconds_since_at_desk", return_value=600):
            assert presence.latest_zone() is None
            assert not presence.is_at_desk_fresh()
            assert await level() == cap
            observe("bed")
            assert presence.latest_zone() == "bed"
            assert await level() == room
            observe(None)
            assert await level() == room
            observe("desk")
            assert await level() == cap

    @pytest.mark.parametrize("away", ["bed", "couch"])
    async def test_glass_glare_move_supersedes_recent_desk(self, engine, away):
        presence = engine._presence_fusion = PresenceFusion()
        now = datetime.now(timezone.utc)

        def observe(source, zone, age):
            presence.on_observation(PresenceReading(
                source=source, captured_at=now - timedelta(seconds=age),
                face_present=zone in ("desk", "couch"), face_confidence=0.95 if zone else 0,
                detection_source="pose" if zone == "bed" else "face", zone=zone, posture=None,
            ))

        observe("desktop", "desk", 6)
        source = "desktop" if away == "bed" else "latitude"
        observe(source, away, 4)
        observe(source, None, 3)
        if away == "couch":
            # The desktop report is newer for its source but predates the move.
            observe("desktop", "desk", 5)
            observe("desktop", None, 1)
        assert presence.latest_zone() is None
        assert engine._fixture_comfort_zone() == "desk"  # original 30-second grace
        assert engine._glass_ceiling_zone("gaming") is None
        assert engine._glass_ceiling_zone("working") is None
        observe("desktop", "desk", 0)
        assert engine._glass_ceiling_zone("gaming") == "desk"

    async def test_glass_glare_only_limits_brightness_after_desk(self, engine):
        presence = engine._presence_fusion = PresenceFusion()
        now = datetime.now(timezone.utc)

        def observe(source, zone, confidence, age=0):
            presence.on_observation(PresenceReading(
                source=source, captured_at=now - timedelta(seconds=age),
                face_present=bool(confidence), face_confidence=confidence,
                detection_source="face", zone=zone, posture=None,
            ))

        observe("desktop", "desk", 0.95, 600)
        assert not presence.retain_desk_glass_cap()
        observe("desktop", "desk", 0.95)
        observe("desktop", None, 0)
        observe("latitude", "couch", 0.1)
        with patch.object(presence, "seconds_since_at_desk", return_value=600):
            assert engine._glass_ceiling_zone("working") == "desk"
            assert engine._glass_ceiling_zone("gaming") == "desk"
            assert engine._glass_ceiling_zone("general") is None
            assert engine._current_zone_posture()[0] is None
            observe("latitude", "couch", 0.95)
            assert engine._glass_ceiling_zone("gaming") == "couch"
            observe("latitude", None, 0)
            assert engine._glass_ceiling_zone("gaming") is None

    async def test_social_direct_path_respects_desk_l5_ceiling(
        self, engine, mock_hue,
    ):
        engine._presence_fusion = self._desk_presence()
        engine._get_time_period = lambda now=None: "day"

        await engine._apply_social_style()

        assert mock_hue._lights["5"]["bri"] == 90

    async def test_legacy_uniform_path_differentiates_l5_at_desk(
        self, engine,
    ):
        engine._presence_fusion = self._desk_presence()
        engine._get_time_period = lambda now=None: "day"
        engine._apply_state = AsyncMock()

        await engine._apply_legacy_time_based_state(
            {"on": True, "bri": 180, "ct": 286},
        )

        target = engine._apply_state.await_args.args[0]
        assert target["2"]["bri"] == 180
        assert target["5"]["bri"] == 90


# Gaming resolver integration — GH#203 commit 2
# ---------------------------------------------------------------------------


class TestGamingResolutionIntegration:
    @staticmethod
    def _record_writes(mock_hue):
        calls: list[tuple[str, dict]] = []
        original = mock_hue.set_light

        async def record(light_id, state):
            calls.append((str(light_id), state.copy()))
            return await original(light_id, state)

        mock_hue.set_light = record
        return calls

    async def test_generic_weekday_gaming_uses_resolver_and_diagnostics(
        self, engine, mock_hue,
    ):
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 13, 0, tzinfo=TZ),
        )

        await engine.report_activity("gaming", source="pc_agent")

        gaming = engine.get_gaming_diagnostics()
        assert gaming["requested_game"] is None
        assert gaming["selected_profile"] is None
        assert gaming["schedule_type"] == "weekday"
        assert gaming["period"] == "day"
        assert gaming["transition_reason"] == "activity_entry"
        assert mock_hue._lights["3"]["bri"] >= 160
        assert engine._last_applied_per_light["3"] == engine._last_applied_per_light["4"]

    async def test_generic_weekday_gaming_respects_desk_l5_comfort(
        self, engine, mock_hue,
    ):
        presence = MagicMock()
        presence.latest_zone.return_value = "desk"
        presence.latest_posture.return_value = None
        presence.latest_zone_posture.return_value = ('desk', None)
        engine._presence_fusion = presence
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 13, 0, tzinfo=TZ),
        )

        await engine.report_activity("gaming", source="pc_agent")

        assert engine.get_gaming_diagnostics()["period"] == "day"
        assert mock_hue._lights["5"]["bri"] == 56
        assert mock_hue._lights["2"]["bri"] == 230

    async def test_weekend_daytime_resolves_separately(self, engine):
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 18, 13, 0, tzinfo=TZ),
        )

        await engine.report_activity("gaming", source="pc_agent")

        gaming = engine.get_gaming_diagnostics()
        assert gaming["schedule_type"] == "weekend"
        assert gaming["selected_variant"]["schedule_type"] == "weekend"

    async def test_profile_acquire_and_release_are_direct_compositions(
        self, engine, mock_hue,
    ):
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 13, 0, tzinfo=TZ),
        )
        calls = self._record_writes(mock_hue)
        await engine.report_activity("gaming", source="pc_agent")
        calls.clear()

        await engine.report_activity(
            "gaming", source="pc_agent", factors=[{"key": "game", "value": "rust"}],
        )
        assert engine.get_gaming_diagnostics()["transition_reason"] == "profile_acquire"
        assert engine.get_gaming_diagnostics()["selected_profile"] == "rust"
        assert calls

        calls.clear()
        await engine.report_activity("gaming", source="pc_agent")
        assert engine.get_gaming_diagnostics()["transition_reason"] == "profile_release"
        assert engine.get_gaming_diagnostics()["selected_profile"] is None
        assert calls

    async def test_failed_profile_acquisition_suspends_changed_screen_sync_plan(
        self, engine, mock_hue,
    ):
        sync = ScreenSyncService(
            mock_hue,
            target_light_ids=["2", "5"],
            transition_boundary=engine._transition_boundary,
        )
        engine._screen_sync = sync
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 13, 0, tzinfo=TZ),
        )
        await engine.report_activity("gaming", source="pc_agent")
        accepted = {
            light_id: target.copy()
            for light_id, target in sync._accepted_gaming_targets.items()
        }
        original = mock_hue.set_light

        async def fail_rust_handoff(light_id, state):
            if str(light_id) == "2" and state.get("ct") == accepted["2"].get("ct"):
                return False
            return await original(light_id, state)

        mock_hue.set_light = fail_rust_handoff
        await engine.report_activity(
            "gaming", source="pc_agent", factors=[{"key": "game", "value": "rust"}],
        )

        assert sync._accepted_gaming_targets == {}

    async def test_partial_sunset_apply_does_not_replay_old_bedroom_targets(
        self, engine, mock_hue,
    ):
        sync = ScreenSyncService(
            mock_hue, target_light_ids=["2", "5"],
            transition_boundary=engine._transition_boundary,
        )
        engine._screen_sync = sync
        sunset = datetime(2026, 11, 30, 17, 20, tzinfo=TZ)
        engine._weather_service = SimpleNamespace(
            get_cached=lambda: {"sunset": sunset.timestamp()},
            get_actuator_context=lambda: None,
        )
        engine._now = lambda: sunset - timedelta(seconds=1)
        engine._transition_boundary.wait_for_settle = AsyncMock()
        await engine.report_activity("gaming", source="pc_agent")
        before = {lid: target.copy() for lid, target in sync._accepted_gaming_targets.items()}
        assert before["2"]["ct"] == before["5"]["ct"] == 250
        original = mock_hue.set_light

        async def fail_accent(light_id, state):
            if str(light_id) == "6":
                return False
            return await original(light_id, state)

        mock_hue.set_light = fail_accent
        engine._now = lambda: sunset + timedelta(minutes=5)
        await engine._apply_mode("gaming")
        after = {lid: engine._last_applied_per_light[lid].copy() for lid in ("2", "5")}
        assert after["2"] != before["2"]
        assert after["2"]["ct"] == after["5"]["ct"] >= 333
        assert after["5"]["bri"] == 75
        assert sync._accepted_gaming_targets == {}
        calls = self._record_writes(mock_hue)
        await sync.apply_color("2", 255, 255, 255, mode="gaming", period="evening")
        await sync.apply_color("5", 255, 255, 255, mode="gaming", period="evening")
        assert not any(
            lid in before and state.get("ct") == before[lid]["ct"]
            for lid, state in calls
        ), calls
        assert calls == []
        # Successful retry re-establishes only acknowledged current targets.
        mock_hue.set_light = original
        await engine._apply_mode("gaming")
        assert sync._accepted_gaming_targets == after
        for lid in ("2", "5"):
            assert await sync.apply_color(lid, 0, 0, 255, mode="gaming", period="evening")
            assert mock_hue._lights[lid]["ct"] == after[lid]["ct"]

    async def test_overlapping_gaming_apply_cannot_republish_superseded_plan(
        self, engine, mock_hue,
    ):
        sync = ScreenSyncService(
            mock_hue, target_light_ids=["2", "5"],
            transition_boundary=engine._transition_boundary,
        )
        engine._screen_sync = sync
        sunset = datetime(2026, 11, 30, 17, 20, tzinfo=TZ)
        engine._weather_service = SimpleNamespace(
            get_cached=lambda: {"sunset": sunset.timestamp()},
            get_actuator_context=lambda: None,
        )
        engine._now = lambda: sunset + timedelta(minutes=5)
        engine._transition_boundary.wait_for_settle = AsyncMock()
        await engine.report_activity("gaming", source="pc_agent")
        initial = {lid: target.copy() for lid, target in sync._accepted_gaming_targets.items()}
        paused = asyncio.Event()
        resume = asyncio.Event()
        original_log = engine._applicator._log_successful_writes

        async def pause_first_log(entries):
            if not paused.is_set():
                paused.set()
                await resume.wait()
            await original_log(entries)

        engine._applicator._log_successful_writes = pause_first_log
        engine._now = lambda: sunset + timedelta(minutes=10)
        older = asyncio.create_task(engine._apply_mode("gaming"))
        try:
            await asyncio.wait_for(paused.wait(), timeout=5)
            older_l2 = engine._last_applied_per_light["2"].copy()
            original = mock_hue.set_light

            async def fail_newer(light_id, state):
                if str(light_id) == "1":
                    return False
                return await original(light_id, state)

            mock_hue.set_light = fail_newer
            engine._now = lambda: sunset + timedelta(minutes=20)
            await engine._apply_mode("gaming")
            assert engine._last_applied_per_light["2"] != older_l2
        finally:
            resume.set()
            await older
        assert "2" not in sync._accepted_gaming_targets
        # A genuinely unchanged, acknowledged fixture may remain replayable;
        # it must be the original accepted state and match the newer apply.
        for lid, target in sync._accepted_gaming_targets.items():
            assert target == initial[lid] == engine._last_applied_per_light[lid]
        calls = self._record_writes(mock_hue)
        assert not await sync.apply_color("2", 0, 0, 255, mode="gaming", period="evening")
        assert calls == []

    async def test_superseded_gaming_handoff_cannot_issue_later_phase(
        self, engine, mock_hue,
    ):
        from contextvars import ContextVar

        sync = ScreenSyncService(
            mock_hue, target_light_ids=["2", "5"],
            transition_boundary=engine._transition_boundary,
        )
        engine._screen_sync = sync
        sunset = datetime(2026, 11, 30, 17, 20, tzinfo=TZ)
        engine._weather_service = SimpleNamespace(
            get_cached=lambda: {"sunset": sunset.timestamp()},
            get_actuator_context=lambda: None,
        )
        engine._now = lambda: sunset - timedelta(seconds=1)
        await engine.report_activity("gaming", source="pc_agent")

        first_mask = asyncio.Event()
        resume = asyncio.Event()
        newer_prepared = asyncio.Event()
        original_suspend = sync.suspend_changed_gaming_targets

        def observe_prepare(*args, **kwargs):
            original_suspend(*args, **kwargs)
            if first_mask.is_set():
                newer_prepared.set()

        sync.suspend_changed_gaming_targets = observe_prepare

        async def wait_for_settle(_ids):
            if not first_mask.is_set():
                first_mask.set()
                await resume.wait()

        engine._transition_boundary.wait_for_settle = wait_for_settle
        writer = ContextVar("test_gaming_writer", default="newer")
        original_write = mock_hue.set_light
        stale_writes = []

        async def observe_write(light_id, state):
            if writer.get() == "older" and newer_prepared.is_set():
                stale_writes.append((str(light_id), state.copy()))
            return await original_write(light_id, state)

        mock_hue.set_light = observe_write

        async def run_older():
            token = writer.set("older")
            try:
                await engine._apply_mode("gaming")
            finally:
                writer.reset(token)

        engine._now = lambda: sunset + timedelta(minutes=5)
        older = asyncio.create_task(run_older())
        newer = None
        try:
            await asyncio.wait_for(first_mask.wait(), timeout=5)
            engine._now = lambda: sunset + timedelta(minutes=20)
            newer = asyncio.create_task(engine._apply_mode("gaming"))
            await asyncio.wait_for(newer_prepared.wait(), timeout=5)
        finally:
            resume.set()
            await older
            if newer is not None:
                await newer

        assert not stale_writes, stale_writes

    async def test_fresh_screen_sync_yields_changed_sunset_plan_after_expiry(
        self, engine, mock_hue,
    ):
        sync = ScreenSyncService(
            mock_hue, target_light_ids=["2", "5"],
            transition_boundary=engine._transition_boundary,
        )
        engine._screen_sync = sync
        sunset = datetime(2026, 11, 30, 17, 20, tzinfo=TZ)
        engine._weather_service = SimpleNamespace(
            get_cached=lambda: {"sunset": sunset.timestamp()},
            get_actuator_context=lambda: None,
        )
        engine._now = lambda: sunset - timedelta(seconds=1)
        engine._transition_boundary.wait_for_settle = AsyncMock()
        await engine.report_activity("gaming", source="pc_agent")
        for lid in ("2", "5"):
            assert await sync.apply_color(lid, 0, 0, 255, mode="gaming", period="day")
        assert sync.fresh_owned_light_ids() == {"2", "5"}

        engine._now = lambda: sunset + timedelta(minutes=5)
        await engine._apply_mode("gaming")
        assert sync._accepted_gaming_targets == {}
        assert sync.fresh_owned_light_ids() == {"2", "5"}
        # Suspended ordinary frames must not refresh the previous ownership.
        observed = sync._last_color_at_by_light.copy()
        for lid in ("2", "5"):
            assert not await sync.apply_color(lid, 0, 0, 255, mode="gaming", period="evening")
        assert sync._last_color_at_by_light == observed

        expired = datetime.now(timezone.utc) - timedelta(seconds=10)
        sync._last_color_at = expired
        sync._last_color_at_by_light = {"2": expired, "5": expired}
        await engine._apply_mode("gaming")
        assert sync._accepted_gaming_targets["2"]["ct"] >= 333
        assert sync._accepted_gaming_targets["5"]["ct"] == sync._accepted_gaming_targets["2"]["ct"]
        assert sync._accepted_gaming_targets["5"]["bri"] == 75
        for lid in ("2", "5"):
            assert await sync.apply_color(lid, 0, 0, 255, mode="gaming", period="evening")

    @pytest.mark.parametrize("protected", ["manual", "transit"])
    async def test_partial_failure_revokes_unchanged_protected_replay(
        self, engine, mock_hue, protected,
    ):
        sync = ScreenSyncService(
            mock_hue, target_light_ids=["2", "5"],
            transition_boundary=engine._transition_boundary,
        )
        engine._screen_sync = sync
        engine._now = lambda: datetime(2026, 11, 30, 19, 0, tzinfo=TZ)
        await engine.report_activity("gaming", source="pc_agent")
        before = sync._accepted_gaming_targets["2"].copy()
        owners = (engine.manual_light_overrides if protected == "manual"
                  else engine._transit_light_overrides)
        owners["5"] = datetime.now(timezone.utc) + timedelta(minutes=1)
        engine._last_applied_per_light.pop("1")
        original = mock_hue.set_light

        async def fail_unrelated(light_id, state):
            if str(light_id) == "1":
                return False
            return await original(light_id, state)

        mock_hue.set_light = fail_unrelated
        await engine._apply_mode("gaming")
        assert "5" in owners
        assert sync._accepted_gaming_targets == {"2": before}
        owners.pop("5")
        calls = self._record_writes(mock_hue)
        assert not await sync.apply_color("5", 0, 0, 255, mode="gaming", period="evening")
        assert calls == []
        mock_hue.set_light = original
        await engine._apply_mode("gaming")
        assert "5" in sync._accepted_gaming_targets

    async def test_leaving_gaming_clears_screen_sync_plan(self, engine, mock_hue):
        sync = ScreenSyncService(
            mock_hue,
            target_light_ids=["2", "5"],
            transition_boundary=engine._transition_boundary,
        )
        engine._screen_sync = sync
        await engine.report_activity("gaming", source="pc_agent")
        assert sync._accepted_gaming_targets

        await engine.report_activity("working", source="pc_agent")

        assert sync._accepted_gaming_targets == {}

    async def test_recognized_profiles_switch_without_generic_resolution(
        self, engine, monkeypatch,
    ):
        base = GAMING_LIGHTING_PROFILES["rust"]
        alpha = GameLightingProfile(
            game_slug="alpha",
            variants=base.variants,
            fixture_roles=base.fixture_roles,
            preserve_legacy_output=base.preserve_legacy_output,
        )
        beta_variants = {
            key: {lid: light.copy() for lid, light in value.items()}
            for key, value in base.variants.items()
        }
        beta_variants[(None, "day")]["1"]["bri"] = 201
        beta = GameLightingProfile(
            game_slug="beta",
            variants=beta_variants,
            fixture_roles=base.fixture_roles,
            preserve_legacy_output=base.preserve_legacy_output,
        )
        monkeypatch.setitem(GAMING_LIGHTING_PROFILES, "alpha", alpha)
        monkeypatch.setitem(GAMING_LIGHTING_PROFILES, "beta", beta)
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 13, 0, tzinfo=TZ),
        )

        await engine.report_activity(
            "gaming", source="pc_agent", factors=[{"key": "game", "value": "alpha"}],
        )
        await engine.report_activity(
            "gaming", source="pc_agent", factors=[{"key": "game", "value": "beta"}],
        )

        assert engine.get_gaming_diagnostics()["selected_profile"] == "beta"
        assert engine.get_gaming_diagnostics()["transition_reason"] == "game_switch"

    async def test_identical_heartbeats_and_unknown_game_switch_do_not_write(
        self, engine, mock_hue,
    ):
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 13, 0, tzinfo=TZ),
        )
        calls = self._record_writes(mock_hue)
        await engine.report_activity(
            "gaming", source="pc_agent", factors=[{"key": "game", "value": "unknown-a"}],
        )
        calls.clear()

        await engine.report_activity(
            "gaming", source="pc_agent", factors=[{"key": "game", "value": "unknown-a"}],
        )
        assert calls == []
        assert engine.get_gaming_diagnostics()["transition_reason"] == "steady"

        await engine.report_activity(
            "gaming", source="pc_agent", factors=[{"key": "game", "value": "unknown-b"}],
        )
        assert calls == []
        assert engine.get_gaming_diagnostics()["transition_reason"] == "steady"

    async def test_after_dark_schedule_rollover_with_shared_variant_is_a_noop(
        self, engine, mock_hue,
    ):
        calls = self._record_writes(mock_hue)
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 17, 20, 0, tzinfo=TZ),
        )
        await engine.report_activity("gaming", source="pc_agent")
        calls.clear()
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 18, 20, 0, tzinfo=TZ),
        )

        await engine.report_activity("gaming", source="pc_agent")

        assert calls == []
        gaming = engine.get_gaming_diagnostics()
        assert gaming["transition_reason"] == "steady"
        assert gaming["current_plan_differs_from_previous"] is False

    async def test_scheduled_period_change_and_ct_hsb_handoff_are_safe(
        self, engine, mock_hue,
    ):
        calls = self._record_writes(mock_hue)
        engine._transition_boundary.wait_for_settle = AsyncMock()
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 13, 0, tzinfo=TZ),
        )
        await engine.report_activity("gaming", source="pc_agent")
        calls.clear()
        engine._transition_boundary.wait_for_settle.reset_mock()
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 19, 0, tzinfo=TZ),
        )

        await engine.report_activity("gaming", source="pc_agent")

        assert engine.get_gaming_diagnostics()["transition_reason"] == "scheduled_evolution"
        # Only L6 crosses color space; the bedroom and functional surround stay warm.
        assert engine._transition_boundary.wait_for_settle.await_count == 2
        assert calls
        assert all(not ("ct" in state and "hue" in state) for _, state in calls)
        assert {lid for lid, state in calls if state.get("bri", 255) <= 20} == {"6"}
        assert all("ct" in state for lid, state in calls if lid in {"1", "2", "3", "4", "5"})
        assert {lid for lid, state in calls if "hue" in state} == {"6"}
        calls.clear()
        await engine.report_activity("gaming", source="pc_agent")
        assert calls == []
        assert engine.get_gaming_diagnostics()["transition_reason"] == "steady"

    @pytest.mark.parametrize("game", [None, "unknown_game"])
    @pytest.mark.parametrize("weather", [None, "rain"])
    async def test_winter_sunset_gaming_keeps_ct_surround_and_screen_plan(
        self, engine, mock_hue, game, weather,
    ):
        sync = ScreenSyncService(
            mock_hue, target_light_ids=["2", "5"],
            transition_boundary=engine._transition_boundary,
        )
        engine._screen_sync = sync
        sunset = datetime(2026, 11, 29, 17, 20, tzinfo=TZ)
        engine._weather_service = SimpleNamespace(
            get_cached=lambda: {"sunset": sunset.timestamp()},
            get_actuator_context=lambda: None,
        )
        engine._get_current_weather_condition = lambda: weather
        engine._now = lambda: sunset - timedelta(seconds=1)
        calls = self._record_writes(mock_hue)
        engine._transition_boundary.wait_for_settle = AsyncMock()
        factors = [{"key": "game", "value": game}] if game else []
        await engine.report_activity("gaming", source="pc_agent", factors=factors)
        before = {lid: mock_hue._lights[lid]["bri"] for lid in ("1", "2", "3", "4")}
        for seconds in (0, 420, 900, 1799, 1800, 1800):
            calls.clear()
            engine._now = lambda: sunset + timedelta(seconds=seconds)
            await engine.report_activity("gaming", source="pc_agent", factors=factors)
            for lid in ("1", "2", "3", "4"):
                target = engine._last_applied_per_light[lid]
                assert "ct" in target and "hue" not in target
                assert target["ct"] >= 333
                assert target["bri"] >= {"1": 145, "2": 178, "3": 100, "4": 100}[lid]
                assert target["bri"] <= before[lid]
                if seconds == 0:
                    assert target["bri"] == before[lid]
            assert engine._last_applied_per_light["3"] == engine._last_applied_per_light["4"]
            assert all(lid in {"5", "6"} for lid, s in calls if s.get("bri", 255) <= 20)
            if seconds > 0:
                assert not any(s.get("bri", 255) <= 20 for _, s in calls)
            assert sync._accepted_gaming_targets["2"] == engine._last_applied_per_light["2"]
            right = engine._last_applied_per_light["5"]
            assert right["ct"] == engine._last_applied_per_light["2"]["ct"]
            assert right["bri"] == 75
            assert sync._accepted_gaming_targets["5"] == right
        assert calls == []

    async def test_night_to_late_night_same_space_evolution_stays_deduplicable(
        self, engine, mock_hue,
    ):
        calls = self._record_writes(mock_hue)
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 22, 0, tzinfo=TZ),
        )
        await engine.report_activity("gaming", source="pc_agent")
        calls.clear()
        engine._transition_boundary.wait_for_settle = AsyncMock()
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 23, 0, tzinfo=TZ),
        )

        await engine.report_activity("gaming", source="pc_agent")

        assert engine.get_gaming_diagnostics()["transition_reason"] == "scheduled_evolution"
        assert engine._transition_boundary.wait_for_settle.await_count == 0
        assert calls
        assert {lid: state["ct"] for lid, state in calls if "ct" in state} == {
            "2": 400, "5": 454,
        }
        for lid, state in calls:
            if lid in {"2", "5"}:
                assert "hue" not in state and "sat" not in state
            else:
                assert "ct" not in state

        calls.clear()
        await engine.report_activity("gaming", source="pc_agent")
        assert calls == []
        assert engine.get_gaming_diagnostics()["transition_reason"] == "steady"

    async def test_handoff_holds_shared_boundary_across_every_phase(
        self, engine,
    ):
        previous = {
            light_id: {"on": True, "bri": 100, "ct": 250}
            for light_id in ALL_LIGHT_IDS
        }
        target = {
            light_id: {"on": True, "bri": 100, "hue": 40000, "sat": 180}
            for light_id in ALL_LIGHT_IDS
        }
        first_settle = asyncio.Event()
        release_settle = asyncio.Event()
        calls = 0

        async def wait_for_settle(_light_ids):
            nonlocal calls
            calls += 1
            if calls == 1:
                first_settle.set()
                await release_settle.wait()

        engine._transition_boundary.wait_for_settle = wait_for_settle
        handoff = asyncio.create_task(
            engine._apply_gaming_color_space_handoff(target, 20, previous)
        )
        await first_settle.wait()
        competing_entered = asyncio.Event()

        async def competing_writer():
            async with engine._transition_boundary.serialized():
                competing_entered.set()

        competitor = asyncio.create_task(competing_writer())
        await asyncio.sleep(0)
        assert not competing_entered.is_set()
        release_settle.set()
        await handoff
        await competitor
        assert competing_entered.is_set()

    async def test_failed_masking_write_blocks_final_recolor_and_retries(
        self, engine, mock_hue,
    ):
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 19, 0, tzinfo=TZ),
        )
        engine._effect_manager._tracker_known = True
        engine._current_mode = "working"
        engine._last_applied_per_light = {
            light_id: {"on": True, "bri": 150, "ct": 250}
            for light_id in ALL_LIGHT_IDS
        }
        calls = self._record_writes(mock_hue)
        original = mock_hue.set_light
        failed_once = False

        async def fail_accent_mask(light_id, state):
            nonlocal failed_once
            if str(light_id) == "6" and state.get("ct") == 250 and not failed_once:
                failed_once = True
                return False
            return await original(light_id, state)

        mock_hue.set_light = fail_accent_mask
        await engine.report_activity("gaming", source="pc_agent")

        assert engine._current_gaming_resolution is None
        assert not any(light_id == "6" and "hue" in state for light_id, state in calls)
        assert "6" in engine._gaming_handoff_retry_baseline

        calls.clear()
        await engine.report_activity("gaming", source="pc_agent")
        assert any(light_id == "6" and state.get("ct") == 250 for light_id, state in calls)
        assert any(light_id == "6" and "hue" in state for light_id, state in calls)
        assert engine._current_gaming_resolution is not None

    async def test_forced_gaming_entry_uses_pre_resend_ct_baseline(
        self, engine, mock_hue,
    ):
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 19, 0, tzinfo=TZ),
        )
        engine._effect_manager._tracker_known = True
        engine._current_mode = "working"
        engine._last_applied_per_light = {
            light_id: {"on": True, "bri": 150, "ct": 250}
            for light_id in ALL_LIGHT_IDS
        }
        calls = self._record_writes(mock_hue)

        await engine.report_activity("gaming", source="pc_agent")

        assert any(state.get("ct") == 250 and state.get("bri") <= 20 for _, state in calls)
        assert all(not ("ct" in state and "hue" in state) for _, state in calls)

    async def test_effect_reconcile_uses_staged_gaming_safety(
        self, engine, mock_hue,
    ):
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 19, 0, tzinfo=TZ),
        )
        engine._current_mode = "working"
        engine._last_applied_per_light = {
            light_id: {"on": True, "bri": 150, "ct": 250}
            for light_id in ALL_LIGHT_IDS
        }
        engine._effect_manager._tracker_known = False
        calls = self._record_writes(mock_hue)

        await engine.report_activity("gaming", source="pc_agent")

        assert any(state.get("ct") == 250 and state.get("bri") <= 20 for _, state in calls)
        assert all(not ("ct" in state and "hue" in state) for _, state in calls)
        assert engine._current_gaming_resolution is not None

    async def test_effect_handoff_safety_failure_does_not_accept_plan(
        self, engine, mock_hue,
    ):
        sync = ScreenSyncService(
            mock_hue,
            target_light_ids=["2", "5"],
            transition_boundary=engine._transition_boundary,
        )
        engine._screen_sync = sync
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 19, 0, tzinfo=TZ),
        )
        engine._current_mode = "working"
        engine._last_applied_per_light = {
            light_id: {"on": True, "bri": 150, "ct": 250}
            for light_id in ALL_LIGHT_IDS
        }
        engine._effect_manager._tracker_known = False
        original = mock_hue.set_light

        async def fail_mask(light_id, state):
            if str(light_id) == "6" and state.get("ct") == 250:
                return False
            return await original(light_id, state)

        mock_hue.set_light = fail_mask
        await engine.report_activity("gaming", source="pc_agent")

        assert engine._current_gaming_resolution is None
        assert engine._effect_manager._tracker_known is False
        assert sync._accepted_gaming_targets == {}

    async def test_native_gaming_scene_release_forces_composed_reconciliation(
        self, engine, mock_hue, mock_hue_v2,
    ):
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 19, 0, tzinfo=TZ),
        )
        await engine.report_activity("gaming", source="pc_agent")
        engine._scene_overrides = {"gaming": {"evening": "native-scene"}}

        async def activate_scene(_scene_id):
            for light in mock_hue._lights.values():
                light.update({"bri": 15, "hue": 1000, "sat": 254})
                light.pop("ct", None)
            return True

        mock_hue_v2.activate_scene = activate_scene
        await engine.report_activity("gaming", source="pc_agent")
        assert engine.get_gaming_diagnostics()["transition_reason"] == "scene_override"

        engine._scene_overrides["gaming"].pop("evening")
        calls = self._record_writes(mock_hue)
        await engine.report_activity("gaming", source="pc_agent")

        assert calls
        assert engine.get_gaming_diagnostics()["transition_reason"] == "scene_release"
        assert mock_hue._lights["1"]["bri"] == 145

    async def test_native_gaming_scene_release_retries_until_composition_is_accepted(
        self, engine, mock_hue, mock_hue_v2,
    ):
        sync = ScreenSyncService(
            mock_hue,
            target_light_ids=["2", "5"],
            transition_boundary=engine._transition_boundary,
        )
        engine._screen_sync = sync
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 19, 0, tzinfo=TZ),
        )
        await engine.report_activity("gaming", source="pc_agent")
        engine._scene_overrides = {"gaming": {"evening": "native-scene"}}

        async def activate_scene(_scene_id):
            for light in mock_hue._lights.values():
                light.update({"bri": 15, "hue": 1000, "sat": 254})
                light.pop("ct", None)
            return True

        mock_hue_v2.activate_scene = activate_scene
        await engine.report_activity("gaming", source="pc_agent")
        scene_marker = engine._gaming_scene_override.copy()
        assert sync._accepted_gaming_targets == {}
        engine._scene_overrides["gaming"].pop("evening")

        original = mock_hue.set_light

        async def fail_composed_release(light_id, state):
            if str(light_id) == "1":
                return False
            return await original(light_id, state)

        mock_hue.set_light = fail_composed_release
        await engine.report_activity("gaming", source="pc_agent")

        assert engine._gaming_scene_override == scene_marker
        diagnostics = engine.get_gaming_diagnostics()
        assert diagnostics["transition_reason"] == "scene_override"
        assert diagnostics["fallback_reason"] == "explicit_scene_override"
        assert engine._current_gaming_resolution is None
        assert sync._accepted_gaming_targets == {}

        mock_hue.set_light = original
        calls = self._record_writes(mock_hue)
        await engine.report_activity("gaming", source="pc_agent")

        assert calls
        assert engine._gaming_scene_override is None
        assert engine.get_gaming_diagnostics()["transition_reason"] == "scene_release"
        assert sync._accepted_gaming_targets == {
            light_id: engine._last_gaming_target[light_id]
            for light_id in sync.target_lights
        }
        calls.clear()
        await engine.report_activity("gaming", source="pc_agent")
        assert calls == []

    async def test_diagnostics_are_active_and_accepted_state_only(
        self, engine, mock_hue,
    ):
        engine._now = MagicMock(
            return_value=datetime(2026, 4, 13, 19, 0, tzinfo=TZ),
        )
        await engine.report_activity(
            "gaming", source="pc_agent", factors=[{"key": "game", "value": "rust"}],
        )
        await engine.report_activity("working", source="pc_agent")
        assert engine.get_gaming_diagnostics()["active"] is False
        assert engine.get_gaming_diagnostics()["selected_profile"] is None

        await engine.report_activity(
            "gaming", source="pc_agent", factors=[{"key": "game", "value": "rust"}],
        )
        engine._persist_override_state = AsyncMock()
        await engine.set_manual_override("relax", source="api:test")
        assert engine.get_gaming_diagnostics()["active"] is False
        assert engine.get_gaming_diagnostics()["selected_profile"] is None

        await engine.clear_override(source="api:test")
        original = mock_hue.set_light
        failed_once = False

        async def fail_profile_release(light_id, state):
            nonlocal failed_once
            if str(light_id) == "1" and not failed_once:
                failed_once = True
                return False
            return await original(light_id, state)

        mock_hue.set_light = fail_profile_release
        await engine.report_activity("gaming", source="pc_agent")
        diagnostics = engine.get_gaming_diagnostics()
        assert diagnostics["selected_profile"] == "rust"
        assert diagnostics["transition_reason"] == "steady"
@pytest.mark.asyncio
async def test_physical_context_relax_holds_when_latitude_authority_unknown(
    mock_hue, mock_hue_v2, mock_ws,
):
    presence = PresenceFusion()
    engine = AutomationEngine(
        hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
        presence_fusion=presence,
    )
    camera = _PhysicalContextCamera()
    camera.presence_authority_ready = True
    engine.set_camera_service(camera)
    now = datetime.now(timezone.utc)
    reading = PresenceReading(
        source="latitude", captured_at=now, face_present=True,
        face_confidence=0.9, detection_source="face", zone="couch",
    )
    presence.on_observation(reading)
    await engine.notify_presence_observation(reading)
    assert engine.current_mode == "relax"

    camera.presence_authority_ready = False
    await engine._evaluate_physical_context_relax(
        now=now + timedelta(seconds=60), trigger="authority_unknown",
    )
    assert engine.current_mode == "relax"
    assert engine.override_source == "physical_context_relax"
    assert engine._physical_context_presence_lost_at is None


class TestWeatherActuatorContext249:
    def test_stale_cached_weather_is_neutral_for_lighting(self, mock_hue, mock_hue_v2, mock_ws):
        weather = MagicMock()
        weather.get_cached.return_value = {"description": "Heavy thunderstorm"}
        weather.get_actuator_context.return_value = None
        engine = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
            weather_service=weather,
        )
        assert engine._get_current_weather_condition() is None
        assert engine.current_weather_class is None

    def test_fresh_actuator_weather_drives_lighting_classification(self, mock_hue, mock_hue_v2, mock_ws):
        weather = MagicMock()
        weather.get_cached.return_value = {"description": "Clear"}
        weather.get_actuator_context.return_value = {
            "weather": {"description": "Heavy rain"},
            "provenance": "station_observation",
        }
        engine = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
            weather_service=weather,
        )
        assert engine._get_current_weather_condition() == "rain"
        assert engine.current_weather_class == "rain"

    def test_fresh_clear_weather_is_concrete_rules_class(self, mock_hue, mock_hue_v2, mock_ws):
        weather = MagicMock()
        weather.get_actuator_context.return_value = {
            "weather": {"description": "Clear"},
            "provenance": "station_observation",
        }
        engine = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
            weather_service=weather,
        )
        # The lighting-effects classifier intentionally treats ordinary clear
        # as neutral, while Rules must match the learner's concrete class.
        assert engine._get_current_weather_condition() is None
        assert engine.current_weather_class == "clear"

    def test_rules_weather_class_fails_closed_without_actuator_authority(
        self, mock_hue, mock_hue_v2, mock_ws,
    ):
        class CachedOnlyWeather:
            @staticmethod
            def get_cached():
                return {"description": "Heavy rain"}

        engine = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
            weather_service=CachedOnlyWeather(),
        )
        assert engine.current_weather_class is None

    def test_unclassified_observed_weather_uses_learner_clear_bucket(
        self, mock_hue, mock_hue_v2, mock_ws,
    ):
        weather = MagicMock()
        weather.get_actuator_context.return_value = {
            "weather": {"description": "Haze"},
            "provenance": "station_observation",
        }
        engine = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
            weather_service=weather,
        )
        assert engine.current_weather_class == "clear"


class TestWeatherPipelineObservability249:
    @staticmethod
    def _engine(mock_hue, mock_hue_v2, mock_ws, description, mode, period):
        weather = MagicMock()
        payload = {"description": description}
        weather.get_cached.return_value = payload
        weather.get_actuator_context.return_value = {"weather": payload}
        engine = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
            weather_service=weather,
        )
        engine._current_mode = mode
        engine._mode_source = "process"
        engine._get_time_period = lambda now=None: period
        return engine

    @pytest.mark.parametrize(("description", "condition", "multiplier"), [
        ("Few Clouds", None, 1.0),
        ("Minimal Cloud Cover", None, 1.0),
        ("Partly Cloudy", None, 1.0),
        ("Mostly Cloudy", "clouds", 1.08),
        ("Overcast", "clouds", 1.08),
        ("Clear", None, 1.0),
        ("Rain", "rain", 1.12),
        ("Snow", "snow", 1.04),
        ("Thunderstorm", "thunderstorm", 1.18),
    ])
    def test_cloud_taxonomy_reports_actual_functional_policy(
        self, mock_hue, mock_hue_v2, mock_ws, description, condition, multiplier,
    ):
        engine = self._engine(mock_hue, mock_hue_v2, mock_ws, description, "working", "day")
        weather = engine._build_pipeline_state()["inputs"]["weather"]
        assert weather["condition"] == condition
        assert weather["functional_multiplier"] == multiplier
        assert weather["applies"] is (multiplier != 1.0)
        assert weather["policies"] == (["functional_brightness"] if multiplier != 1.0 else [])
        assert weather["functional_light_ids"] == (["2"] if multiplier != 1.0 else [])
        # Existing rules/learner consumers keep their concrete clear fallback;
        # no new class or migration is required for neutral cloud descriptions.
        assert engine.current_weather_class == (condition or "clear")

    def test_cached_only_description_fallback_keeps_partial_clouds_neutral(
        self, mock_hue, mock_hue_v2, mock_ws,
    ):
        class CachedOnlyWeather:
            @staticmethod
            def get_cached():
                return {"description": "Partly Cloudy"}

        engine = self._engine(mock_hue, mock_hue_v2, mock_ws, "Clear", "working", "day")
        engine._weather_service = CachedOnlyWeather()
        weather = engine._build_pipeline_state()["inputs"]["weather"]
        assert weather["condition"] is None
        assert weather["functional_multiplier"] == 1.0
        assert weather["applies"] is False

    def test_functional_pipeline_reports_policy_multiplier_and_fixture(self, mock_hue, mock_hue_v2, mock_ws):
        engine = self._engine(mock_hue, mock_hue_v2, mock_ws, "Heavy rain", "working", "evening")
        weather = engine._build_pipeline_state()["inputs"]["weather"]
        assert weather["applies"] is True
        assert weather["policies"] == ["functional_brightness"]
        assert weather["functional_multiplier"] == 1.05
        assert weather["functional_light_ids"] == ["2"]
        assert weather["aesthetic_transform"] is False
        assert weather["effect_override"] is None

    def test_watching_reports_only_functional_weather_policy(self, mock_hue, mock_hue_v2, mock_ws):
        engine = self._engine(mock_hue, mock_hue_v2, mock_ws, "Thunderstorm", "watching", "day")
        weather = engine._build_pipeline_state()["inputs"]["weather"]
        assert weather["policies"] == ["functional_brightness"]
        assert weather["functional_multiplier"] == 1.10
        assert weather["aesthetic_transform"] is False

    def test_relax_reports_aesthetic_policy(self, mock_hue, mock_hue_v2, mock_ws):
        engine = self._engine(mock_hue, mock_hue_v2, mock_ws, "Light rain", "relax", "evening")
        weather = engine._build_pipeline_state()["inputs"]["weather"]
        assert weather["policies"] == ["aesthetic_transform"]
        assert weather["functional_multiplier"] == 1.0
        assert weather["functional_light_ids"] == []
        assert weather["aesthetic_transform"] is True

    def test_clear_focused_mode_reports_no_active_weather_policy(self, mock_hue, mock_hue_v2, mock_ws):
        engine = self._engine(mock_hue, mock_hue_v2, mock_ws, "Clear", "working", "day")
        weather = engine._build_pipeline_state()["inputs"]["weather"]
        assert weather["applies"] is False
        assert weather["policies"] == []
        assert weather["functional_multiplier"] == 1.0
        assert weather["functional_light_ids"] == []

    def test_relax_storm_never_advertises_dynamic_effect(self, mock_hue, mock_hue_v2, mock_ws):
        engine = self._engine(
            mock_hue, mock_hue_v2, mock_ws,
            "Heavy thunderstorm", "relax", "evening",
        )
        weather = engine._build_pipeline_state()["inputs"]["weather"]
        assert weather["policies"] == ["aesthetic_transform"]
        assert weather["eligible_policies"] == ["aesthetic_transform"]
        assert weather["effect_override"] is None

    def test_successful_scene_suppresses_weather_but_keeps_eligibility(self, mock_hue, mock_hue_v2, mock_ws):
        engine = self._engine(
            mock_hue, mock_hue_v2, mock_ws,
            "Heavy rain", "working", "evening",
        )
        engine._scene_overrides = {"working": {"evening": "focus_scene"}}
        engine._scene_override_sources = {"working": {"evening": "bridge"}}
        engine._active_scene_override_key = (
            "working", "evening", "focus_scene", "bridge",
        )
        inputs = engine._build_pipeline_state()["inputs"]
        assert inputs["scene_override"]["active"] is True
        assert inputs["scene_override"]["applied"] is True
        assert inputs["weather"]["eligible_policies"] == ["functional_brightness"]
        assert inputs["weather"]["policies"] == []
        assert inputs["weather"]["applies"] is False
        assert inputs["weather"]["suppressed_by"] == "scene_override"


class TestGeneralBedroomLux136:
    @staticmethod
    def _channel(*, ema=127.0, baseline=127.0, fresh=True):
        return SimpleNamespace(
            ema_lux=ema,
            baseline_lux=baseline,
            is_fresh=lambda _max_age: fresh,
            last_lux_update=datetime.now(timezone.utc) - timedelta(seconds=0 if fresh else 301),
        )

    def test_desk_general_uses_fresh_bedroom_lux(self, mock_hue, mock_hue_v2, mock_ws):
        engine = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
            bedroom_lux=self._channel(),
        )
        engine._current_zone_posture = lambda: ("desk", None)
        state = resolve_activity_state("general", "day")
        out = engine._compose_general_state(state, "day")
        assert out["2"]["bri"] == 152
        assert out["5"]["bri"] == 72
        assert out["3"] == state["3"]

    def test_non_desk_general_does_not_use_bedroom_lux(self, mock_hue, mock_hue_v2, mock_ws):
        engine = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
            bedroom_lux=self._channel(ema=20.0),
        )
        engine._current_zone_posture = lambda: ("couch", None)
        state = resolve_activity_state("general", "day")
        out = engine._compose_general_state(state, "day")
        assert out["2"]["bri"] == 190
        assert out["5"]["bri"] == 90
    def test_stale_bedroom_lux_abstains(self, mock_hue, mock_hue_v2, mock_ws):
        engine = AutomationEngine(
            hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws,
            bedroom_lux=self._channel(ema=20.0, fresh=False),
        )
        engine._current_zone_posture = lambda: ("desk", None)
        state = resolve_activity_state("general", "day")
        out = engine._compose_general_state(state, "day")
        assert out["2"]["bri"] == 190
        assert out["5"]["bri"] == 90


# ---------------------------------------------------------------------------
# #253 — direct transient writer ownership gate
# ---------------------------------------------------------------------------

def test_transient_light_write_gate_blocks_away_and_scene(engine):
    engine._external_off_detected = True
    assert engine.transient_light_write_block_reason("1") == (
        "away/external-off suppressed"
    )

    engine._external_off_detected = False
    engine._active_scene_override_key = (
        "gameday", "day", "native-scene", "bridge",
    )
    assert engine.transient_light_write_block_reason("1") == (
        "scene override active"
    )


def test_transient_light_write_gate_blocks_manual_and_transit(engine):
    now = datetime.now(timezone.utc)
    engine._state.manual_light_overrides["2"] = now
    engine._state.transit_light_overrides["3"] = now + timedelta(minutes=5)

    assert engine.transient_light_write_block_reason("2") == "protected light 2"
    assert engine.transient_light_write_block_reason("3") == "protected light 3"


def test_transient_light_write_gate_blocks_external_owner(engine):
    owner = MagicMock()
    owner.owned_light_targets.return_value = {
        "4": {"on": True, "bri": 80, "ct": 300},
    }
    engine.register_external_light_owner(owner)

    assert engine.transient_light_write_block_reason("4") == "protected light 4"


def test_transient_light_write_gate_preserves_fresh_screen_sync(engine):
    sync = MagicMock()
    sync.fresh_owned_light_ids.return_value = {"5"}
    engine._screen_sync = sync
    engine._current_mode = "watching"

    assert engine.transient_light_write_block_reason("5") == "protected light 5"


def test_transient_light_write_gate_allows_unowned_light(engine):
    assert engine.transient_light_write_block_reason("6") is None


@pytest.mark.asyncio
async def test_reapply_preserves_screen_sync_frame_that_arrived_after_transient(
    engine, mock_hue,
):
    sync = ScreenSyncService(
        mock_hue,
        target_light_ids=["2", "5"],
        transition_boundary=engine.lighting_transition_boundary,
    )
    engine._screen_sync = sync
    engine._current_mode = "watching"
    engine._get_time_period = lambda now=None: "day"

    await engine._apply_mode("watching")
    # Model the last Game Day pulse, then the first fresh Watching frame that
    # wins the shared boundary before celebration cleanup re-applies the mode.
    await mock_hue.set_light(
        "5", {"on": True, "bri": 254, "hue": 1000, "sat": 254},
    )
    await sync.apply_color("5", 30, 90, 180, mode="watching", period="day")
    screen_owned = mock_hue._lights["5"].copy()
    assert "5" in engine._applicator.protected_light_ids()

    await engine.reapply_current_mode(force_resend=True)

    assert mock_hue._lights["5"] == screen_owned


class TestNightComfort370:
    """Offline composition matrix; final ownership is covered by real Hue suites."""

    @pytest.fixture
    def comfort_engine(self, mock_hue, mock_hue_v2, mock_ws):
        return AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)

    @pytest.mark.parametrize("skipped", ["2", "5"])
    @pytest.mark.parametrize("other_outcome", ["successful", "deduplicated"])
    async def test_skipped_gaming_target_is_not_published(
        self, comfort_engine, skipped, other_outcome,
    ):
        from backend.services.light_applicator import LightApplyResult

        engine = comfort_engine
        engine._current_mode = "gaming"
        engine._now = lambda: datetime(2026, 11, 5, 22, 0, tzinfo=TZ)
        engine._get_time_period = lambda now=None: "night"
        engine._get_desired_effect = lambda *args: None
        engine._effect_manager.needs_reconcile = lambda desired: False
        other = "5" if skipped == "2" else "2"
        engine._apply_state = AsyncMock(return_value=LightApplyResult(
            skipped={skipped}, **{other_outcome: {other}},
        ))
        hue = SimpleNamespace(set_light=AsyncMock(return_value=True))
        sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
        engine._screen_sync = sync
        # An older accepted game must also disappear for the skipped light.
        sync.publish_accepted_gaming_state({
            lid: {"on": True, "bri": 10, "hue": 1000, "sat": 100}
            for lid in ("2", "5")
        })
        await engine._apply_mode("gaming")
        composed = engine._apply_state.await_args.args[0]
        assert sync._accepted_gaming_targets == {other: composed[other]}
        for rgb in [(0, 0, 0), (255, 255, 255), (200, 0, 10)]:
            assert not await sync.apply_color(skipped, *rgb, "gaming", period="night")
        hue.set_light.assert_not_awaited()
        assert await sync.apply_color(other, 255, 0, 0, "gaming", period="night")
        assert hue.set_light.await_args.args[0] == other

    @pytest.mark.parametrize("protected", ["manual", "transit"])
    async def test_skipped_gaming_l2_cannot_relight_after_owner_release(
        self, mock_hue_v2, mock_ws, protected,
    ):
        from backend.services.hue_service import HueService

        hue = HueService("memory", "memory")
        hue._connected = True
        calls = []

        def bridge(lid, command):
            calls.append((str(lid), command.copy()))
            return [[{"success": {f"/lights/{lid}/state/{key}": value}}
                     for key, value in command.items()]]

        hue._bridge = SimpleNamespace(set_light=bridge)
        engine = AutomationEngine(hue=hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)
        hue.set_transition_boundary(engine.lighting_transition_boundary)
        sync = ScreenSyncService(hue, target_light_ids=["2", "5"],
                                 transition_boundary=engine.lighting_transition_boundary)
        engine._screen_sync = sync
        engine._current_mode = "gaming"
        engine._now = lambda: datetime(2026, 11, 5, 22, 0, tzinfo=TZ)
        engine._get_time_period = lambda now=None: "night"
        engine._get_desired_effect = lambda *args: None
        engine._effect_manager.needs_reconcile = lambda desired: False
        owners = (engine.manual_light_overrides if protected == "manual"
                  else engine._transit_light_overrides)
        owners["2"] = datetime.now(timezone.utc) + timedelta(minutes=1)
        # Explicit Off is the physical state held by the stronger owner.
        await hue.set_light("2", {"on": False})
        calls.clear()
        await engine._apply_mode("gaming")
        assert not any(lid == "2" for lid, _ in calls)
        assert "2" not in sync._accepted_gaming_targets
        assert "5" in sync._accepted_gaming_targets
        owners.pop("2")
        calls.clear()
        for rgb in [(0, 0, 0), (255, 255, 255), (200, 0, 10)]:
            assert not await sync.apply_color("2", *rgb, "gaming", period="night")
        assert calls == []
        # Only a subsequent accepted static write establishes L2 replay again.
        await engine._apply_mode("gaming")
        assert any(lid == "2" and cmd["on"] for lid, cmd in calls)
        assert "2" in sync._accepted_gaming_targets

    async def test_colored_gaming_increment_cannot_escape_into_frame_replay(self, comfort_engine):
        engine = comfort_engine
        engine._current_mode = "gaming"
        engine._now = lambda: datetime(2026, 11, 5, 22, 0, tzinfo=TZ)
        engine._get_time_period = lambda now=None: "night"
        engine._current_zone_posture = lambda: ("desk", None)
        engine._fixture_comfort_zone = lambda: "desk"
        engine._capture_mode_physical_validator = lambda: lambda: True
        engine._get_desired_effect = lambda *args: None
        engine._effect_manager.needs_reconcile = lambda desired: False
        engine._apply_state = AsyncMock(return_value=True)
        hue = SimpleNamespace(set_light=AsyncMock(return_value=True))
        sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
        engine._screen_sync = sync
        engine._bedroom_lux = self.channel("dark")
        await engine._apply_mode("gaming")
        composed = engine._apply_state.await_args.args[0]
        assert composed["2"]["bri"] == 132
        assert sync._accepted_gaming_targets["2"]["bri"] == 105
        assert sync._accepted_gaming_targets["5"] == composed["5"]
        # Losing Desk must not replay a cached physical-only camera increment.
        engine._current_zone_posture = lambda: (None, None)
        for rgb in [(0, 0, 0), (255, 255, 255), (200, 0, 10)]:
            assert await sync.apply_color("2", *rgb, "gaming", period="night", desk_diffuse_fill=True)
        assert hue.set_light.await_args.args[1]["bri"] == 105

    @pytest.mark.parametrize("mode", ["gaming", "relax", "social"])
    @pytest.mark.parametrize("context", ["desk", "bed", "couch", "projector", None,
        "manual", "manual_l2", "transit", "effect", "scene", "game", "no_epoch", "lost"])
    def test_colored_floor_requires_automatic_owned_desk(self, comfort_engine, mode, context):
        from backend.services.light_applicator import mode_apply_epoch, mode_physical_validator
        engine = comfort_engine
        engine._current_mode = mode
        engine._now = lambda: datetime(2026, 11, 5, 22, 0, tzinfo=TZ)
        engine._current_zone_posture = lambda: (context if context in {None, "bed", "couch", "projector"} else "desk", None)
        engine._bedroom_lux = self.channel("dark")
        if context == "manual":
            engine._manual_override = True
        elif context == "manual_l2":
            engine._manual_light_overrides["2"] = datetime.now(timezone.utc)
        elif context == "transit":
            engine._transit_light_overrides["2"] = datetime.now(timezone.utc) + timedelta(minutes=1)
        elif context == "effect":
            # Use the existing effect manager's public ownership projection.
            engine._effect_manager._active_name = "test"
        elif context == "scene":
            engine._gaming_scene_transition_pending = True
        elif context == "game":
            engine._current_game = "rust"
        state = {"2": {"on": True, "bri": 1, "hue": 46920, "sat": 190},
                 "5": {"on": True, "bri": 14, "hue": 48000, "sat": 165}}
        owner = mode_apply_epoch.set(None if context == "no_epoch" else (engine._mode_transition_revision, engine.effective_mode))
        physical = mode_physical_validator.set(lambda: context != "lost")
        try:
            out = engine._compose_desk_camera_fill(state, mode, "night")
        finally:
            mode_physical_validator.reset(physical)
            mode_apply_epoch.reset(owner)
        blocked = context != "desk" and not (context == "game" and mode != "gaming")
        assert out["2"]["bri"] == (1 if blocked else 132)
        assert {k: v for k, v in out["2"].items() if k != "bri"} == {k: v for k, v in state["2"].items() if k != "bri"}
        assert out["5"] == state["5"]

    @pytest.mark.parametrize("kind,expected", [("dark", 132), ("bright", 108), ("stale", 120), ("missing", 120)])
    @pytest.mark.parametrize("mode", ["gaming", "relax", "social"])
    def test_colored_floor_uses_bedroom_only(self, comfort_engine, mode, kind, expected):
        from backend.services.light_applicator import mode_apply_epoch, mode_physical_validator
        engine = comfort_engine
        engine._current_mode = mode
        engine._now = lambda: datetime(2026, 11, 5, 22, 0, tzinfo=TZ)
        engine._current_zone_posture = lambda: ("desk", None)
        engine._bedroom_lux = self.channel(kind)
        engine._camera_service = SimpleNamespace(enabled=True, ema_lux=120, baseline_lux=74,
                                                 last_lux_update=datetime.now(timezone.utc))
        state = {"2": {"on": True, "bri": 1, "hue": 6500, "sat": 200}}
        owner = mode_apply_epoch.set((engine._mode_transition_revision, engine.effective_mode))
        physical = mode_physical_validator.set(lambda: True)
        try:
            out = engine._compose_desk_camera_fill(state, mode, "night")
        finally:
            mode_physical_validator.reset(physical)
            mode_apply_epoch.reset(owner)
        assert out["2"] == {**state["2"], "bri": expected}

    @staticmethod
    def channel(kind, room="bedroom"):
        from backend.services.lux_channel import LuxChannel
        channel = LuxChannel(room, baseline_lux=100)
        if kind != "missing":
            channel.update(20 if kind == "dark" else 200,
                           captured_at=datetime.now(timezone.utc) - timedelta(seconds=60 if kind == "stale" else 0))
        return channel

    @pytest.mark.parametrize("mode", ["general", "working", "watching", "gaming", "relax", "social", "cooking"])
    @pytest.mark.parametrize("period", ["day", "evening", "night", "late_night"])
    def test_room_source_context_matrix(self, comfort_engine, mode, period):
        from itertools import product
        from backend.services.light_applicator import mode_apply_epoch, mode_physical_validator
        engine = comfort_engine
        engine._now = lambda: datetime(2026, 11, 5, 19, 0, tzinfo=TZ)
        if mode == "gaming":
            engine._current_mode = "gaming"
        floors = ({"evening": 160, "night": 120, "late_night": 95}
                  if mode == "gaming" else {"evening": 110, "night": 90, "late_night": 70})
        # 7 x 4 x 4 x 4 x 4 x 3 = 5,376 synthetic composition rows.
        for bedroom, latitude, zone, screen in product(
            ["dark", "bright", "stale", "missing"],
            ["dark", "bright", "stale", "missing"],
            ["desk", None, "couch", "bed"], ["white", "dark", "colored"],
        ):
            engine._bedroom_lux = self.channel(bedroom)
            living = self.channel(latitude, "living_room")
            engine._camera_service = SimpleNamespace(
                enabled=True, ema_lux=living.ema_lux, baseline_lux=living.baseline_lux,
                last_lux_update=living.last_lux_update,
            )
            engine._current_zone_posture = lambda: (zone, None)
            engine.__dict__.pop("_desk_lux_ratio", None)
            if screen == "white":
                l2 = {"on": True, "bri": 45, "ct": 333}
            elif screen == "dark":
                l2 = {"on": True, "bri": 1, "ct": 370}
            else:
                l2 = {"on": True, "bri": 1, "hue": 5000, "sat": 200}
            original = l2.copy()
            state = {"2": l2, "5": {"on": True, "bri": 14, "ct": 400},
                     "3": {"on": True, "bri": 45}, "4": {"on": True, "bri": 45}}
            token = mode_physical_validator.set(lambda: True)
            # A warm-white Gaming fixture needs the same explicit epoch
            # as its colored counterpart; the colored negative case still
            # deliberately has no owner epoch.
            owner = mode_apply_epoch.set((engine._mode_transition_revision, engine.effective_mode)
                                         if mode == "gaming" and screen != "colored" else None)
            try:
                out = engine._compose_desk_camera_fill(state, mode, period)
            finally:
                mode_apply_epoch.reset(owner)
                mode_physical_validator.reset(token)
            expected = original["bri"]
            if zone == "desk" and period in floors and screen != "colored":
                expected = round(floors[period] * (1.1 if bedroom == "dark" else .9 if bedroom == "bright" else 1))
            assert out["2"] == {**original, "bri": expected}, (mode, period, bedroom, latitude, zone, screen)
            assert out["5"] == state["5"]
            assert out["3"] == out["4"] == state["3"]
            assert state["2"] == original

    @pytest.mark.parametrize("room", ["bedroom", "living_room"])
    @pytest.mark.parametrize("bad", ["future", "stale", "nan", "negative", "zero_baseline", "missing", "naive", "wrong_room"])
    def test_invalid_camera_samples_abstain(self, comfort_engine, room, bad):
        now = datetime.now(timezone.utc)
        sample = SimpleNamespace(enabled=True, room=room, ema_lux=20, baseline_lux=100,
                                 last_lux_update=now)
        if bad == "future":
            sample.last_lux_update = now + timedelta(seconds=1)
        elif bad == "stale":
            sample.last_lux_update = now - timedelta(seconds=31)
        elif bad == "nan":
            sample.ema_lux = float("nan")
        elif bad == "negative":
            sample.ema_lux = -1
        elif bad == "zero_baseline":
            sample.baseline_lux = 0
        elif bad == "missing":
            sample.last_lux_update = None
        elif bad == "naive":
            sample.last_lux_update = now.replace(tzinfo=None)
        else:
            sample.room = "other_room"
        assert comfort_engine._read_room_lux(sample, room) == (None, None)
        assert comfort_engine._room_lux_diagnostics[room]["reason"] != "fresh"
        if room == "bedroom":
            from backend.services.light_applicator import mode_apply_epoch, mode_physical_validator
            engine = comfort_engine
            engine._current_mode = "gaming"
            engine._now = lambda: datetime(2026, 11, 5, 22, 0, tzinfo=TZ)
            engine._current_zone_posture = lambda: ("desk", None)
            engine._bedroom_lux = sample
            state = {"2": {"on": True, "bri": 1, "hue": 46920, "sat": 190}}
            owner = mode_apply_epoch.set((engine._mode_transition_revision, engine.effective_mode))
            physical = mode_physical_validator.set(lambda: True)
            try:
                assert engine._compose_desk_camera_fill(state, "gaming", "night")["2"]["bri"] == 120
            finally:
                mode_physical_validator.reset(physical)
                mode_apply_epoch.reset(owner)

    @pytest.mark.parametrize("owner", ["manual", "dnd", "away", "sleeping", "scene", "external_off", "host_return", "disabled", "lost_physical"])
    def test_stronger_context_blocks_new_lift(self, comfort_engine, owner):
        from backend.services.light_applicator import mode_physical_validator
        engine = comfort_engine
        engine._bedroom_lux = self.channel("dark")
        engine._current_zone_posture = lambda: ("desk", None)
        if owner == "manual":
            engine._manual_override = "working"
        elif owner == "dnd":
            engine.is_dnd_active = lambda: True
        elif owner == "away":
            engine._away_hold = True
        elif owner == "sleeping":
            engine._current_mode = "sleeping"
        elif owner == "scene":
            engine._active_scene_override_key = ("working", "night", "scene", "bridge")
        elif owner == "external_off":
            engine._external_off_detected = True
        elif owner == "host_return":
            engine._host_return_hold = True
        elif owner == "disabled":
            engine._enabled = False
        state = {"2": {"on": True, "bri": 10, "ct": 370}}
        token = mode_physical_validator.set(lambda: owner != "lost_physical")
        try:
            assert engine._compose_desk_camera_fill(state, "working", "night") == state
        finally:
            mode_physical_validator.reset(token)

    def test_latitude_relax_never_scales_bedroom(self, comfort_engine):
        engine = comfort_engine
        engine._camera_service = SimpleNamespace(enabled=True, ema_lux=0, baseline_lux=100,
                                                 last_lux_update=datetime.now(timezone.utc))
        state = resolve_activity_state("relax", "evening")
        out = engine._apply_lux_multiplier(state, "relax")
        assert out["2"] == state["2"] and out["5"] == state["5"]
        assert out["1"]["bri"] > state["1"]["bri"]
        assert out["3"] == out["4"]

    @pytest.mark.parametrize("period", ["evening", "night", "late_night"])
    def test_explicit_off_and_lux_hysteresis(self, comfort_engine, period):
        from backend.services.light_applicator import mode_physical_validator
        engine = comfort_engine
        engine._current_zone_posture = lambda: ("desk", None)
        engine._bedroom_lux = self.channel("dark")
        token = mode_physical_validator.set(lambda: True)
        try:
            off = {"2": {"on": False, "bri": 0, "ct": 370}}
            assert engine._compose_desk_camera_fill(off, "working", period) == off
            engine._bedroom_lux.update(49)
            state = {"2": {"on": True, "bri": 1, "ct": 370}}
            first = engine._compose_desk_camera_fill(state, "working", period)
            # Directly replace EMA to test band jitter independently of upstream EMA.
            engine._bedroom_lux._ema_lux = 51
            engine._desk_lux_ratio = .49
            second = engine._compose_desk_camera_fill(state, "working", period)
            assert first == second
        finally:
            mode_physical_validator.reset(token)


    @pytest.mark.parametrize("mode", ["general", "working", "watching", "gaming", "relax", "social", "cooking"])
    @pytest.mark.parametrize("period", ["evening", "night", "late_night"])
    async def test_authored_engine_composition(self, comfort_engine, mode, period):
        """Actual pipeline with a synthetic valid lease, not final acceptance proof."""
        engine = comfort_engine
        engine._current_mode = "idle" if mode == "general" else mode
        engine._get_time_period = lambda now=None: period
        engine._now = lambda: datetime(2026, 11, 5, 19, 0, tzinfo=TZ)
        engine._current_zone_posture = lambda: ("desk", None)
        engine._fixture_comfort_zone = lambda: "desk"
        engine._capture_mode_physical_validator = lambda: lambda: True
        engine._get_desired_effect = lambda *args: None
        engine._effect_manager.needs_reconcile = lambda desired: False
        engine._apply_state = AsyncMock()
        targets = []
        for kind in ["dark", "bright"]:
            engine._bedroom_lux = self.channel(kind)
            engine.__dict__.pop("_desk_lux_ratio", None)
            if mode == "general":
                # General's scheduler has no new physical lease. Exercise its
                # actual composition separately without claiming a new fence.
                from backend.services.light_applicator import mode_physical_validator
                token = mode_physical_validator.set(lambda: True)
                try:
                    state = engine._compose_general_state(resolve_activity_state(mode, period), period)
                finally:
                    mode_physical_validator.reset(token)
            else:
                await engine._apply_mode(mode)
                assert engine._apply_state.await_count > 0
                state = engine._apply_state.await_args.args[0]
            targets.append(state)
            cap = {"evening": 75, "night": 60, "late_night": 40}[period]
            assert not state["5"].get("on") or state["5"].get("bri", 0) <= cap
            assert state["3"] == state["4"]
            for light in state.values():
                assert not ("ct" in light and ("hue" in light or "sat" in light))
                assert light.get("ct", 333) >= 333
        if "ct" in targets[0]["2"] and targets[0]["2"].get("on"):
            if mode == "gaming":
                # The evening shade keeps its dark-room lift. Later warm
                # targets retain the same calibrated dark-room lift.
                dark, bright, shade, glass = {
                    "evening": (196, 178, 370, 370),
                    "night": (132, 108, 370, 425),
                    "late_night": (105, 86, 400, 454),
                }[period]
                assert [state["2"]["bri"] for state in targets] == [dark, bright]
                assert all(state["2"]["ct"] == shade and state["5"]["ct"] == glass
                           for state in targets)
                assert targets[0]["5"] == targets[1]["5"]
            else:
                assert targets[0]["2"]["bri"] > targets[1]["2"]["bri"]
        elif mode in {"gaming", "relax", "social"} and targets[0]["2"].get("on"):
            assert targets[0]["2"]["bri"] >= targets[1]["2"]["bri"]
            assert targets[0]["2"]["bri"] >= {"evening": 176, "night": 132, "late_night": 105}[period]
            assert targets[0]["2"]["hue"] == targets[1]["2"]["hue"]
            assert targets[0]["2"]["sat"] == targets[1]["2"]["sat"]
            engine._capture_mode_physical_validator = lambda: None
            await engine._apply_mode(mode)
            baseline = engine._apply_state.await_args.args[0]
            assert {lid: light for lid, light in targets[0].items() if lid != "2"} == {
                lid: light for lid, light in baseline.items() if lid != "2"
            }
            assert targets[0]["2"]["hue"] == baseline["2"]["hue"]
            assert targets[0]["2"]["sat"] == baseline["2"]["sat"]
        else:
            assert targets[0]["2"] == targets[1]["2"]

    @pytest.mark.parametrize("mode", ["general", "working", "watching", "gaming", "relax", "social", "cooking"])
    @pytest.mark.parametrize("boundary", ["sunset", "late_night"])
    def test_period_handoff_color_safe_and_bounded(self, comfort_engine, mode, boundary):
        engine = comfort_engine
        end = datetime(2026, 11, 5, 17, 37, 26, tzinfo=TZ) if boundary == "sunset" else datetime(2026, 11, 5, 23, 0, tzinfo=TZ)
        engine._weather_service = SimpleNamespace(get_cached=lambda: {"sunset": end.timestamp()})
        period = "evening" if boundary == "sunset" else "night"
        left, right = ("day", "evening") if boundary == "sunset" else ("night", "late_night")
        start = end if boundary == "sunset" else end - timedelta(minutes=30)
        states = []
        for seconds in [0, 1, 900, 1799]:
            now = start + timedelta(seconds=seconds)
            base = resolve_activity_state(mode, period)
            state = engine._compose_period_handoff(base, mode, period, now)
            states.append(state)
            for lid, light in state.items():
                assert not ("ct" in light and ("hue" in light or "sat" in light))
                if "bri" in light:
                    a = resolve_activity_state(mode, left).get(lid, {}).get("bri", 0)
                    b = resolve_activity_state(mode, right).get(lid, {}).get("bri", 0)
                    assert min(a, b) <= light["bri"] <= max(a, b)
        skipped = engine.__dict__.get("_period_handoff_diagnostic", {}).get("incompatible_lights", [])
        for lid in states[0]:
            if lid not in skipped and "bri" in states[0][lid] and "bri" in states[1][lid]:
                assert abs(states[0][lid]["bri"] - states[1][lid]["bri"]) <= 1

    @pytest.mark.parametrize("period,hour,next_period", [("evening", 21, "night"), ("night", 23, "late_night")])
    def test_floor_is_continuous_at_night_boundaries(self, comfort_engine, period, hour, next_period):
        from backend.services.light_applicator import mode_physical_validator
        engine = comfort_engine
        engine._bedroom_lux = self.channel("dark")
        engine._current_zone_posture = lambda: ("desk", None)
        state = {"2": {"on": True, "bri": 1, "ct": 370}}
        end = datetime(2026, 11, 5, hour, 0, tzinfo=TZ)
        token = mode_physical_validator.set(lambda: True)
        try:
            engine._now = lambda: end - timedelta(seconds=1)
            before = engine._compose_desk_camera_fill(state, "working", period)
            engine._now = lambda: end
            after = engine._compose_desk_camera_fill(state, "working", next_period)
            assert abs(before["2"]["bri"] - after["2"]["bri"]) <= 1
        finally:
            mode_physical_validator.reset(token)


    @pytest.mark.parametrize("owner", ["none", "manual_l2", "transit_l2", "source_lost"])
    async def test_real_general_scheduler_physical_context_and_owner(self, comfort_engine, mock_hue, owner):
        engine = comfort_engine
        now = datetime.now(timezone.utc)
        presence = PresenceFusion()
        engine._presence_fusion = presence
        presence.on_observation(PresenceReading(
            source="desktop", captured_at=now, face_present=True, face_confidence=.9,
            detection_source="face", zone="desk", posture="upright",
        ))
        engine._bedroom_lux = self.channel("dark")
        engine._bedroom_lux._last_update = now
        engine._current_mode = "idle"
        engine._get_desired_effect = lambda *args: None
        engine._effect_manager.needs_reconcile = lambda desired: False
        # Drive the real General scheduler while retaining the real physical
        # clock/source validator and ordinary mock-Hue LightApplicator.
        late = datetime(2026, 11, 5, 23, 30, tzinfo=TZ)
        mock_hue._lights["2"]["bri"] = 33
        if owner == "manual_l2":
            engine._state.manual_light_overrides["2"] = now
        elif owner == "transit_l2":
            engine._state.transit_light_overrides["2"] = now + timedelta(minutes=5)
        physical = engine._capture_mode_physical_validator()
        assert physical is not None and physical(), engine._physical_context_source_reading("desktop")
        original = engine._compose_general_state
        def compose(state, period, **kwargs):
            result = original(state, period, **kwargs)
            if owner == "source_lost":
                presence.invalidate_source("desktop")
            return result
        engine._compose_general_state = compose
        with patch("backend.services.automation_engine.datetime") as clock:
            clock.now.side_effect = lambda tz=None: late if tz == TZ else now
            clock.side_effect = lambda *a, **kw: datetime(*a, **kw)
            # Physical policy uses the independent injected engine clock.
            engine._now = lambda: now.astimezone(TZ)
            await engine._apply_time_based()
        if owner == "none":
            assert mock_hue._lights["2"]["bri"] >= 77, engine.__dict__.get("_desk_fill_diagnostic")
        else:
            assert mock_hue._lights["2"]["bri"] == 33


    @pytest.mark.parametrize("hour", [21, 23])
    @pytest.mark.parametrize("mode", ["watching", "gaming", "relax", "social"])
    async def test_watching_actual_pipeline_floor_boundary(self, comfort_engine, hour, mode):
        engine = comfort_engine
        engine._current_mode = mode
        engine._current_zone_posture = lambda: ("desk", None)
        engine._fixture_comfort_zone = lambda: "desk"
        engine._capture_mode_physical_validator = lambda: lambda: True
        engine._get_desired_effect = lambda *args: None
        engine._effect_manager.needs_reconcile = lambda desired: False
        engine._apply_state = AsyncMock()
        engine._bedroom_lux = self.channel("dark")
        boundary = datetime(2026, 11, 5, hour, 0, tzinfo=TZ)
        targets = []
        for now in [boundary - timedelta(seconds=1), boundary]:
            engine._now = lambda: now
            await engine._apply_mode(mode)
            targets.append(engine._apply_state.await_args.args[0]["2"]["bri"])
        assert abs(targets[0] - targets[1]) <= 1

    @pytest.mark.parametrize("kind,expected", [("dark", 130), ("bright", 85), ("stale", 100), ("missing", 100)])
    def test_latitude_living_surround_source_matrix(self, comfort_engine, kind, expected):
        engine = comfort_engine
        living = self.channel(kind, "living_room")
        engine._camera_service = SimpleNamespace(enabled=True, ema_lux=living.ema_lux,
                                                 baseline_lux=living.baseline_lux,
                                                 last_lux_update=living.last_lux_update)
        engine._bedroom_lux = self.channel("bright" if kind == "dark" else "dark")
        state = {lid: {"on": True, "bri": 100, "ct": 400} for lid in ["1", "2", "3", "4", "5", "6"]}
        out = engine._apply_lux_multiplier(state, "relax")
        assert out["1"]["bri"] == out["3"]["bri"] == out["4"]["bri"] == expected
        assert all(out[lid] == state[lid] for lid in ["2", "5", "6"])

    def test_swapped_room_channels_rejected(self, comfort_engine):
        engine = comfort_engine
        engine._bedroom_lux = self.channel("dark", "living_room")
        engine._camera_service = self.channel("dark", "bedroom")
        engine._camera_service.enabled = True
        assert engine._read_fresh_bedroom_lux() == (None, None)
        assert engine._read_fresh_camera_lux() == (None, None)


    @pytest.mark.parametrize("mode", ["general", "working", "watching", "cooking"])
    @pytest.mark.parametrize("lux", ["dark", "bright", "missing"])
    async def test_desk_lux_policy_is_continuous_at_sunset(self, comfort_engine, mode, lux):
        from backend.services.light_applicator import mode_physical_validator
        engine = comfort_engine
        sunset = datetime(2026, 11, 5, 17, 37, 26, tzinfo=TZ)
        engine._weather_service = SimpleNamespace(get_cached=lambda: {"sunset": sunset.timestamp()},
                                                 get_actuator_context=lambda: None)
        engine._current_mode = "idle" if mode == "general" else mode
        engine._current_zone_posture = lambda: ("desk", None)
        engine._fixture_comfort_zone = lambda: "desk"
        engine._capture_mode_physical_validator = lambda: lambda: True
        engine._get_desired_effect = lambda *args: None
        engine._effect_manager.needs_reconcile = lambda desired: False
        engine._apply_state = AsyncMock()
        engine._bedroom_lux = self.channel(lux)
        targets = []
        for now in [sunset - timedelta(seconds=1), sunset, sunset + timedelta(seconds=1)]:
            engine._now = lambda: now
            period = engine._get_time_period(now)
            if mode == "general":
                state = engine._compose_period_handoff(resolve_activity_state(mode, period), mode, period, now)
                token = mode_physical_validator.set(lambda: True)
                try:
                    state = engine._compose_general_state(state, period, now=now)
                finally:
                    mode_physical_validator.reset(token)
            else:
                await engine._apply_mode(mode)
                state = engine._apply_state.await_args.args[0]
            targets.append(state["2"]["bri"])
        assert max(targets) - min(targets) <= 1, (mode, lux, targets)

@pytest.mark.asyncio
async def test_active_neutral_detector_release_does_not_become_ambient_relax_370(mock_hue, mock_hue_v2, mock_ws, monkeypatch):
    from tests.test_activity_detector import _make_detector
    detector = _make_detector(processes={"rustclient.exe", "firefox.exe"}, fg_proc="rustclient.exe")
    detector._input_idle_valid = True
    clock = [0.0]

    class DaytimeClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 1, 15, tzinfo=tz)

    # Exercise neutral browsing rather than the intentional late-night browser
    # Working policy, independently of the test runner's local time zone.
    monkeypatch.setattr("backend.services.pc_agent.activity_detector.datetime", DaytimeClock)
    monkeypatch.setattr("backend.services.pc_agent.activity_detector.time.monotonic", lambda: clock[0])
    assert detector.detect() == "gaming"
    detector._get_foreground_process_identity = lambda: ("firefox.exe", "ChatGPT", None)
    detector._get_foreground_window = lambda: ("firefox.exe", "ChatGPT")
    for tick in range(5, 186, 5):
        clock[0] = tick
        mode = detector.detect()
    assert mode == "idle"
    # Restore the real clock before exercising async backend scheduling.
    monkeypatch.undo()
    engine = AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)
    engine._get_time_period = lambda *args: "evening"
    engine._current_mode = "gaming"
    engine._mode_source = "process"
    engine._mode_source_key = "process:desktop"
    engine._persist_override_state = AsyncMock()
    factors = detector.build_factors() + [{"key": "device", "value": "desktop"}]
    await engine.report_activity("idle", source="process", factors=factors, detected_at=datetime.now(tz=TZ).isoformat())
    assert engine.current_mode == "idle"
    assert engine.house_state == "home"
    assert engine._current_zone_posture() == (None, None)
    engine._idle_entered_at = datetime.now(tz=TZ) - timedelta(seconds=601)
    await _drive_one_tick(engine)
    assert engine.manual_override is False
    assert engine.current_mode == "idle"

@pytest.mark.asyncio
@pytest.mark.parametrize("case,blocked", [
    ("fresh", True), ("latitude", False), ("unknown", False),
    ("stale", False), ("future", False), ("missing_time", False),
    ("invalid_input", False), ("inactivity", False), ("aged_receipt", False),
])
async def test_neutral_ambient_relax_freshness_370(mock_hue, mock_hue_v2, mock_ws, case, blocked, monkeypatch):
    from dataclasses import replace

    now = datetime(2026, 12, 1, 19, 0, tzinfo=TZ)

    class EveningClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz is not None else now.replace(tzinfo=None)

    # Keep actual schedule and receipt-age decisions on the same evening clock.
    monkeypatch.setattr("backend.services.automation_engine.datetime", EveningClock)
    engine = AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)
    engine._persist_override_state = AsyncMock()
    assert engine._get_time_period() == "evening"
    detected = now - timedelta(seconds=20) if case == "stale" else now + timedelta(seconds=20) if case == "future" else now
    device = case if case in {"latitude", "unknown"} else "desktop"
    await engine.report_activity("idle", source="process", factors=[
        {"key": "device", "value": device},
        {"key": "idle", "value": 901 if case == "inactivity" else 0},
        {"key": "input_idle_valid", "value": case != "invalid_input"},
    ], detected_at=None if case == "missing_time" else detected.isoformat())
    if case == "aged_receipt":
        observation = engine._last_process_observation_by_device["desktop"]
        engine._last_process_observation_by_device["desktop"] = replace(observation, received_at=now - timedelta(seconds=20))
    engine._idle_entered_at = now - timedelta(seconds=601)
    await _drive_one_tick(engine)
    assert engine.manual_override is (not blocked)
    assert engine._current_zone_posture() == (None, None)
    if blocked:
        assert engine.house_state == "home" and engine.activity == "general"
    else:
        assert engine.override_source == "ambient_relax"


@pytest.mark.asyncio
@pytest.mark.parametrize("owner", ["away", "external", "sleeping", "manual", "return"])
async def test_neutral_report_preserves_lifecycle_370(mock_hue, mock_hue_v2, mock_ws, owner):
    engine = AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)
    engine._apply_mode = AsyncMock()
    engine._current_mode = "sleeping" if owner == "sleeping" else "gaming"
    engine._mode_source = "process"
    engine._mode_source_key = "process:desktop"
    if owner == "away":
        engine._away_hold = True
        engine._external_off_detected = True
    if owner == "external":
        engine._external_off_detected = True
    if owner == "return":
        engine._external_off_detected = True
        engine._host_return_hold = True
        engine._away_hold = True
    if owner == "manual":
        engine._manual_override = True
        engine._override_mode = "watching"
    await engine.report_activity("idle", source="process", detected_at=datetime.now(tz=TZ).isoformat(), factors=[
        {"key": "device", "value": "desktop"}, {"key": "idle", "value": 0},
        {"key": "input_idle_valid", "value": True},
    ])
    if owner == "sleeping":
        assert engine.current_mode == "sleeping"
    elif owner == "manual":
        assert engine.current_mode == "watching" and engine.manual_override
    elif owner in {"away", "return"}:
        assert engine._away_hold
    else:
        assert engine._external_off_detected
    engine._apply_mode.assert_not_awaited()

@pytest.mark.asyncio
async def test_real_composer_gaming_to_watching_surround_at_sunset_370(mock_hue, mock_hue_v2, mock_ws):
    from tests.test_screen_sync_route import _FakeHue, _make_request
    from backend.api.routes.automation import receive_screen_color, ScreenColorReport
    hue = _FakeHue()
    sync = ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    presence = PresenceFusion()
    presence.on_observation(PresenceReading(source="desktop", captured_at=datetime.now(timezone.utc), face_present=True, detection_source="face", zone="desk"))
    engine = AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws, screen_sync=sync, presence_fusion=presence)
    engine._apply_state = AsyncMock()
    engine._get_desired_effect = lambda *args: None
    engine._effect_manager.needs_reconcile = lambda desired: False
    engine._effect_manager._tracker_known = True
    engine._capture_mode_physical_validator = lambda: lambda: True
    req = _make_request(engine, sync)
    req.app.state.presence = presence
    # These are steady endpoints, not the ramp at the default evening start.
    # A real sunset progression is separately exercised through the route.
    sunset = datetime(2026, 12, 1, 17, 20, tzinfo=TZ)
    engine._weather_service = SimpleNamespace(
        get_cached=lambda: {"sunset": sunset.timestamp()},
        get_actuator_context=lambda: None,
    )
    for period, hour in (("day", 15), ("evening", 18)):
        engine._get_time_period = lambda *args: period
        engine._now = lambda: datetime(2026, 12, 1, hour, tzinfo=TZ)
        for mode in ("gaming", "watching"):
            engine._current_mode = mode
            engine._manual_override = True
            engine._override_mode = mode
            await engine._apply_mode(mode)
            state = engine._apply_state.await_args.args[0]
            assert set(state) == {"1", "2", "3", "4", "5", "6"}
            assert state["3"] == state["4"]
            assert state["1"]["on"] and state["6"]["on"]
            assert state["2"]["bri"] >= 110
            assert state["5"].get("bri", 0) < state["2"]["bri"]
            if mode == "gaming":
                sync.publish_accepted_gaming_state(state)
            targets = []
            for rgb in ((0, 0, 0), (255, 255, 255), (20, 255, 40)):
                assert (await receive_screen_color(ScreenColorReport(r=rgb[0], g=rgb[1], b=rgb[2], foreground_media=True), req))["applied"]
                targets.append({lid: {k: v for k, v in hue.last_for(lid).items() if k != "transitiontime"} for lid in ("2", "5")})
            assert targets[0] == targets[1] == targets[2]
            assert set(hue.lights_touched()) <= {"2", "5"}
            if mode == "watching" and period == "evening":
                assert 110 <= targets[0]["2"]["bri"] <= 180
                assert targets[0]["5"]["bri"] <= 30
                assert targets[0]["2"]["ct"] >= 333

@pytest.mark.asyncio
async def test_held_gaming_profile_reaches_backend_370(mock_hue, mock_hue_v2, mock_ws, monkeypatch):
    from tests.test_activity_detector import _make_detector
    detector = _make_detector(processes={"rustclient.exe"}, fg_proc="rustclient.exe")
    engine = AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)
    engine._apply_mode = AsyncMock()
    assert detector.detect() == "gaming"
    await engine.report_activity("gaming", source="process", factors=detector.build_factors())
    assert engine.current_game == "rust"
    detector._get_running_process_names = lambda: {"firefox.exe"}
    detector._get_foreground_process_identity = lambda: ("firefox.exe", "ChatGPT", None)
    detector._get_foreground_window = lambda: ("firefox.exe", "ChatGPT")
    assert detector.detect() == "gaming"
    revision = engine._mode_transition_revision
    engine._apply_mode.reset_mock()
    await engine.report_activity("gaming", source="process", factors=detector.build_factors())
    assert engine.current_game == "rust"
    assert engine._mode_transition_revision == revision
    engine._apply_mode.assert_awaited_once_with("gaming", force_resend=False)

@pytest.mark.asyncio
@pytest.mark.parametrize("override_source,remains", [("ambient_relax", False), ("api:manual", True)])
async def test_active_neutral_releases_only_ambient_soft_default_370(mock_hue, mock_hue_v2, mock_ws, override_source, remains):
    engine = AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)
    engine._get_time_period = lambda *args: "evening"
    engine._persist_override_state = AsyncMock()
    engine._manual_override = True
    engine._override_mode = "relax"
    engine._override_source = override_source
    await engine.report_activity("idle", source="process", detected_at=datetime.now(tz=TZ).isoformat(), factors=[
        {"key": "device", "value": "desktop"}, {"key": "idle", "value": 0},
        {"key": "input_idle_valid", "value": True},
    ])
    await _drive_one_tick(engine)
    assert engine.manual_override is remains
    assert engine.current_mode == ("relax" if remains else "idle")


@pytest.mark.asyncio
async def test_periodic_loop_does_not_dispatch_retired_camera_rules(ml_db, mock_hue, mock_hue_v2, mock_ws):
    engine = AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)
    engine._current_mode = "watching"
    engine._camera_service = _FakeCamera(zone="bed", posture="reclined")
    engine._evaluate_zone_posture_rule = AsyncMock()
    engine._evaluate_watching_sleep_guard = AsyncMock()
    engine._broadcast_pipeline = AsyncMock()
    await _drive_one_tick(engine)
    engine._broadcast_pipeline.assert_awaited()
    engine._evaluate_zone_posture_rule.assert_not_awaited()
    engine._evaluate_watching_sleep_guard.assert_not_awaited()


def test_no_fusion_cannot_create_a_bed_posture_from_living_room(mock_hue, mock_hue_v2, mock_ws):
    engine = AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)
    engine._camera_service = _FakeCamera(zone="bed", posture="reclined")
    assert engine._current_zone_posture() == (None, None)
    engine._presence_fusion = SimpleNamespace(
        latest_zone=lambda: "bed", latest_posture=lambda: "reclined",
    )
    assert engine._current_zone_posture() == ("bed", None)


def test_location_only_bed_ignores_a_distant_face_and_old_couch(mock_hue, mock_hue_v2, mock_ws):
    engine = AutomationEngine(hue=mock_hue, hue_v2=mock_hue_v2, ws_manager=mock_ws)
    engine._presence_fusion = fusion = PresenceFusion()
    now = datetime.now(timezone.utc)
    fusion.on_observation(PresenceReading(
        "latitude", now-timedelta(seconds=1), True, .99, "yolo", "couch", "reclined",
    ))
    fusion.on_observation(PresenceReading("desktop", now, True, .99, "pose", "bed", "slouched"))
    assert engine._current_zone_posture() == ("bed", None)
    assert not engine._is_likely_still_asleep(now)
    state = {"1": {"on": True, "bri": 45}, "2": {"on": True, "bri": 20}}
    assert engine._apply_zone_overlay(state, "watching", "night") == state
