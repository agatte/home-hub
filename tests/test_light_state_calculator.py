"""
Unit tests for the pure light-state calculator.

These hit the calculator module directly — no engine construction,
no mocked services. The engine retains thin shims that delegate
here, so behavior in production is whatever these tests assert.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest


@pytest.mark.parametrize("mode", ["gaming", "relax", "social"])
@pytest.mark.parametrize("period,floor", [("evening", 160), ("night", 120), ("late_night", 95)])
@pytest.mark.parametrize("lux,scale", [(37, 1.1), (127, 1), (220, .9), (None, 1)])
def test_colored_desk_fill_is_only_a_bounded_brightness_floor(mode, period, floor, lux, scale):
    from backend.services.light_state_calculator import apply_desk_camera_fill
    for bri in (1, 120, 200, 254):
        state = {"2": {"on": True, "bri": bri, "hue": 46920, "sat": 190},
                 "5": {"on": True, "bri": 14, "hue": 48000, "sat": 165}}
        out = apply_desk_camera_fill(state, mode, period, lux, 127, eligible=True)
        assert out["2"] == {**state["2"], "bri": max(bri, round(floor * scale))}
        assert out["5"] == state["5"]
        assert state["2"]["bri"] == bri


@pytest.mark.parametrize("change", [{"on": False}, {"ct": 370}, {"hue": -1},
    {"hue": float("nan")}, {"sat": 255}, {"sat": None}, {"bri": 0}])
def test_colored_desk_fill_preserves_off_and_invalid_or_mixed_targets(change):
    from backend.services.light_state_calculator import apply_desk_camera_fill
    state = {"2": {"on": True, "bri": 1, "hue": 46920, "sat": 190, **change}}
    assert apply_desk_camera_fill(state, "gaming", "night", 37, 127, eligible=True) is state

from backend.services.light_state_calculator import (
    ACTIVITY_LIGHT_STATES,
    ALL_LIGHT_IDS,
    AUTOMATIC_EFFECT_LIGHT_IDS,
    BED_RECLINED_L1_NIGHT_DEFAULT,
    DEFAULT_MODE_BRIGHTNESS,
    DESK_L5_COMFORT_CEILING,
    EFFECT_AUTO_MAP,
    GAME_LIGHT_PROFILES,
    GAMING_DAYTIME_FUNCTIONAL_ENVELOPES,
    GAMING_FIXTURE_ROLES,
    GAMING_L5_GLARE_CAP,
    GameLightingProfile,
    GamingContext,
    LIGHT_IDS,
    LUX_MULT_EPSILON,
    TZ,
    apply_brightness_multiplier,
    apply_functional_weather_brightness,
    apply_general_desk_lux_balance,
    apply_gaming_day_surround_brightness,
    apply_lux_multiplier,
    apply_weather_adjust,
    apply_zone_overlay,
    classify_weather,
    enforce_fixture_comfort_invariants,
    enforce_post_sunset_ct_warmth,
    enforce_watching_day_l5_comfort,
    get_fixture_comfort_brightness_ceiling,
    get_time_period,
    interpolate_gaming_light_state,
    interpolate_gaming_state,
    is_zone_posture_freshness_ok,
    path_light_brightness,
    resolve_gaming_lighting,
    resolve_activity_state,
)
from backend.services.automation_engine import DaySchedule, ScheduleConfig
from backend.services.effect_manager import WEATHER_SKIP_MODES


# ---------------------------------------------------------------------------
# get_time_period — schedule-aware
# ---------------------------------------------------------------------------


@pytest.fixture
def schedule():
    """Default weekday/weekend schedule used in production."""
    return ScheduleConfig()


class TestGeneralVisualComfortState:
    def test_general_is_fixture_specific_across_all_periods(self):
        for period in ("day", "evening", "night", "late_night"):
            state = ACTIVITY_LIGHT_STATES["general"][period]
            assert state["2"]["bri"] > state["5"]["bri"]
            assert state["3"] == state["4"]
            assert state["6"] == {"on": False}

    def test_general_day_removes_legacy_l5_glare_level(self):
        state = ACTIVITY_LIGHT_STATES["general"]["day"]
        assert state["5"]["bri"] == 90
        assert state["5"]["bri"] < 220
        assert state["2"]["bri"] == 190

    def test_general_after_dark_is_warm_and_steps_l5_down(self):
        evening = ACTIVITY_LIGHT_STATES["general"]["evening"]
        night = ACTIVITY_LIGHT_STATES["general"]["night"]
        late = ACTIVITY_LIGHT_STATES["general"]["late_night"]
        for state in (evening, night, late):
            assert state["2"]["ct"] >= 333
            assert state["5"]["ct"] >= state["2"]["ct"]
        assert evening["5"]["bri"] > night["5"]["bri"] > late["5"]["bri"]


class TestGeneralDeskLuxBalance:
    def test_calibrated_baseline_reduces_only_desk_pair(self):
        state = ACTIVITY_LIGHT_STATES["general"]["day"]
        out = apply_general_desk_lux_balance(state, 127.0, 127.0)
        assert out["2"]["bri"] == 152
        assert out["5"]["bri"] == 72
        assert out["1"] == state["1"]
        assert out["3"] == state["3"]
        assert out["4"] == state["4"]
        assert state["2"]["bri"] == 190

    def test_dark_bedroom_can_recover_authored_maxima(self):
        state = ACTIVITY_LIGHT_STATES["general"]["day"]
        out = apply_general_desk_lux_balance(state, 20.0, 127.0)
        assert out["2"]["bri"] == 190
        assert out["5"]["bri"] == 90

    def test_uncalibrated_lux_abstains(self):
        state = ACTIVITY_LIGHT_STATES["general"]["day"]
        assert apply_general_desk_lux_balance(state, 80.0, None) is state


class TestDeskFixtureComfortInvariant:
    @pytest.mark.parametrize(
        ("period", "incoming", "expected"),
        [
            ("day", 220, 90),
            ("evening", 140, 75),
            ("night", 113, 60),
            ("late_night", 75, 40),
        ],
    )
    def test_desk_l5_uses_cross_activity_ceiling(self, period, incoming, expected):
        state = {
            "2": {"on": True, "bri": 254},
            "5": {"on": True, "bri": incoming},
        }

        out = enforce_fixture_comfort_invariants(
            state, "working", period, "desk",
        )

        assert out["5"]["bri"] == expected
        assert out["2"]["bri"] == 254
        assert state["5"]["bri"] == incoming
        assert expected == DESK_L5_COMFORT_CEILING[period]

    def test_non_desk_does_not_invent_a_comfort_context(self):
        state = {"5": {"on": True, "bri": 220}}
        assert enforce_fixture_comfort_invariants(
            state, "working", "day", "couch",
        ) is state
        assert get_fixture_comfort_brightness_ceiling(
            "5", "working", "day", None,
        ) is None

    def test_watching_day_retains_stronger_existing_guard_without_zone(self):
        state = {"5": {"on": True, "bri": 109}}
        out = enforce_fixture_comfort_invariants(
            state, "watching", "day", None,
        )
        assert out["5"]["bri"] == ACTIVITY_LIGHT_STATES["watching"]["day"]["5"]["bri"]

    def test_gaming_director_daytime_state_is_bounded_at_desk(self):
        resolved = resolve_gaming_lighting(
            GamingContext(game_slug=None, schedule_type="weekday", period="day"),
        )
        assert resolved.state["5"]["bri"] == 180

        out = enforce_fixture_comfort_invariants(
            resolved.state, "gaming", "day", "desk",
        )
        assert out["5"]["bri"] == 90
        assert out["2"]["bri"] == resolved.state["2"]["bri"]


class TestGetTimePeriod:
    """``get_time_period`` honors weekday vs weekend boundaries."""

    def test_weekday_morning_is_day(self, schedule):
        # Monday 10am — past the ramp window, before evening.
        now = datetime(2026, 4, 13, 10, 0, tzinfo=TZ)
        assert get_time_period(schedule, now) == "day"

    def test_weekday_evening_is_evening(self, schedule):
        now = datetime(2026, 4, 13, 19, 0, tzinfo=TZ)
        assert get_time_period(schedule, now) == "evening"

    def test_weekday_winddown_is_night(self, schedule):
        now = datetime(2026, 4, 13, 22, 0, tzinfo=TZ)
        assert get_time_period(schedule, now) == "night"

    def test_weekday_late_night_after_23(self, schedule):
        now = datetime(2026, 4, 13, 23, 30, tzinfo=TZ)
        assert get_time_period(schedule, now) == "late_night"

    def test_weekday_pre_dawn_is_late_night(self, schedule):
        # 03:00 wraps into the late_night window (≥23 OR <wake_hour).
        now = datetime(2026, 4, 14, 3, 0, tzinfo=TZ)
        assert get_time_period(schedule, now) == "late_night"

    def test_weekend_ramp_window_is_day(self, schedule):
        # Saturday 09:00, weekend ramp 08:00 + 120min.
        now = datetime(2026, 4, 18, 9, 0, tzinfo=TZ)
        assert get_time_period(schedule, now) == "day"

    def test_summer_sunset_extends_day_past_wallclock_evening(self, schedule):
        now = datetime(2026, 9, 7, 18, 10, tzinfo=TZ)
        sunset = datetime(2026, 9, 7, 20, 7, 56, tzinfo=TZ).timestamp()
        assert get_time_period(schedule, now, sunset_ts=sunset) == "day"

    def test_sun_still_out_remains_day(self, schedule):
        now = datetime(2026, 9, 7, 19, 30, tzinfo=TZ)
        sunset = datetime(2026, 9, 7, 20, 7, 56, tzinfo=TZ).timestamp()
        assert get_time_period(schedule, now, sunset_ts=sunset) == "day"

    def test_actual_sunset_starts_evening(self, schedule):
        now = datetime(2026, 9, 7, 20, 8, tzinfo=TZ)
        sunset = datetime(2026, 9, 7, 20, 7, 56, tzinfo=TZ).timestamp()
        assert get_time_period(schedule, now, sunset_ts=sunset) == "evening"

    def test_winter_sunset_can_start_evening_before_six(self, schedule):
        now = datetime(2026, 1, 12, 17, 40, tzinfo=TZ)
        sunset = datetime(2026, 1, 12, 17, 35, tzinfo=TZ).timestamp()
        assert get_time_period(schedule, now, sunset_ts=sunset) == "evening"

    def test_wrong_day_sunset_falls_back_to_schedule(self, schedule):
        now = datetime(2026, 9, 7, 18, 10, tzinfo=TZ)
        stale = datetime(2026, 9, 6, 20, 9, tzinfo=TZ).timestamp()
        assert get_time_period(schedule, now, sunset_ts=stale) == "evening"

    def test_sunset_does_not_change_night_or_late_night(self, schedule):
        sunset = datetime(2026, 9, 7, 20, 7, 56, tzinfo=TZ).timestamp()
        assert get_time_period(
            schedule, datetime(2026, 9, 7, 22, 0, tzinfo=TZ), sunset_ts=sunset,
        ) == "night"
        assert get_time_period(
            schedule, datetime(2026, 9, 7, 23, 30, tzinfo=TZ), sunset_ts=sunset,
        ) == "late_night"


# ---------------------------------------------------------------------------
# resolve_activity_state — lookup + late_night fallback
# ---------------------------------------------------------------------------


class TestResolveActivityState:
    """Mode + period → per-light state dict."""

    def test_known_mode_period(self):
        state = resolve_activity_state("working", "day")
        assert state == ACTIVITY_LIGHT_STATES["working"]["day"]

    def test_plant_wash_is_canonical_and_every_mode_state_covers_it(self):
        assert LIGHT_IDS["plant_wash"] == "6"
        assert ALL_LIGHT_IDS == ("1", "2", "3", "4", "5", "6")

        for mode_state in ACTIVITY_LIGHT_STATES.values():
            period_states = (
                mode_state.values() if "day" in mode_state else (mode_state,)
            )
            for state in period_states:
                assert set(state) == set(ALL_LIGHT_IDS)

        for profile in GAME_LIGHT_PROFILES.values():
            for state in profile.values():
                assert set(state) == set(ALL_LIGHT_IDS)

    def test_plant_wash_modes_are_deliberate_and_non_uniform(self):
        states = [
            ACTIVITY_LIGHT_STATES["gaming"]["evening"]["6"],
            ACTIVITY_LIGHT_STATES["working"]["night"]["6"],
            ACTIVITY_LIGHT_STATES["relax"]["day"]["6"],
            ACTIVITY_LIGHT_STATES["relax"]["night"]["6"],
            ACTIVITY_LIGHT_STATES["cooking"]["day"]["6"],
        ]
        assert len({tuple(sorted(state.items())) for state in states}) == len(states)
        assert ACTIVITY_LIGHT_STATES["relax"]["day"]["6"]["bri"] == 185
        assert ACTIVITY_LIGHT_STATES["working"]["night"]["6"] == {"on": False}

    def test_automatic_effect_scopes_preserve_original_five_lights(self):
        assert AUTOMATIC_EFFECT_LIGHT_IDS == ("1", "2", "3", "4", "5")
        for periods in EFFECT_AUTO_MAP.values():
            for target in periods.values():
                if target is not None:
                    assert target["lights"] is not None
                    assert "6" not in target["lights"]

    def test_generic_gaming_state_is_detached_from_canonical(self):
        state = resolve_activity_state("gaming", "day")
        assert state["2"]["bri"] == 240

        state["2"]["bri"] = 189
        state["extra"] = {"on": False}

        fresh = resolve_activity_state("gaming", "day")
        assert fresh["2"]["bri"] == 240
        assert "extra" not in fresh
        assert ACTIVITY_LIGHT_STATES["gaming"]["day"]["2"]["bri"] == 240

    def test_learner_style_overlay_does_not_leak_to_later_resolution(self):
        state = resolve_activity_state("gaming", "day")
        pre = state["2"]
        state["2"] = {**pre, **{"bri": 189}}

        assert state["2"]["bri"] == 189
        assert resolve_activity_state("gaming", "day")["2"]["bri"] == 240

    def test_additional_period_aware_mode_is_detached(self):
        state = resolve_activity_state("watching", "night")
        canonical_bri = ACTIVITY_LIGHT_STATES["watching"]["night"]["2"]["bri"]
        state["2"]["bri"] = canonical_bri + 100

        fresh = resolve_activity_state("watching", "night")
        assert fresh["2"]["bri"] == canonical_bri
        assert (
            ACTIVITY_LIGHT_STATES["watching"]["night"]["2"]["bri"]
            == canonical_bri
        )

    def test_game_profile_state_is_detached(self):
        state = resolve_activity_state("gaming", "day", game="rust")
        canonical_bri = GAME_LIGHT_PROFILES["rust"]["day"]["2"]["bri"]
        state["2"]["bri"] = canonical_bri + 50

        fresh = resolve_activity_state("gaming", "day", game="rust")
        assert fresh["2"]["bri"] == canonical_bri
        assert GAME_LIGHT_PROFILES["rust"]["day"]["2"]["bri"] == canonical_bri

    def test_flat_mode_state_is_detached(self):
        state = resolve_activity_state("social", "day")
        canonical_bri = ACTIVITY_LIGHT_STATES["social"]["2"]["bri"]
        state["2"]["bri"] = canonical_bri + 50

        assert resolve_activity_state("social", "night")["2"]["bri"] == canonical_bri
        assert ACTIVITY_LIGHT_STATES["social"]["2"]["bri"] == canonical_bri

    def test_repeated_resolutions_do_not_alias_each_other(self):
        first = resolve_activity_state("gaming", "day")
        second = resolve_activity_state("gaming", "day")

        assert first is not second
        assert first["2"] is not second["2"]
        first["2"]["bri"] = 189
        assert second["2"]["bri"] == 240

    def test_late_night_falls_back_to_night(self):
        # Cooking has no late_night entry; should return its night state.
        state = resolve_activity_state("cooking", "late_night")
        assert state == ACTIVITY_LIGHT_STATES["cooking"]["night"]

    def test_late_night_uses_explicit_when_defined(self):
        # Relax has its own late_night entry — should NOT fall back.
        state = resolve_activity_state("relax", "late_night")
        assert state == ACTIVITY_LIGHT_STATES["relax"]["late_night"]
        assert state != ACTIVITY_LIGHT_STATES["relax"]["night"]

    def test_working_late_night_is_distinct(self):
        """Working has a true late_night state — warm + functional, kitchen off."""
        state = resolve_activity_state("working", "late_night")
        night = resolve_activity_state("working", "night")
        assert state != night
        # L1 keeps the night fill level but warms further.
        assert state["1"]["bri"] == 45
        assert state["1"]["ct"] == 454
        # L2 stays the dominant task light, slightly below the night level.
        assert state["2"]["bri"] == 95
        assert state["2"]["ct"] == 400
        # Kitchen stays off — desk-only late-night functional lighting.
        assert state["3"]["on"] is False
        assert state["4"]["on"] is False

    def test_flat_mode_ignores_period(self):
        # Social is flat — no period dimension. Returns the same dict.
        assert resolve_activity_state("social", "day") == ACTIVITY_LIGHT_STATES["social"]
        assert resolve_activity_state("social", "night") == ACTIVITY_LIGHT_STATES["social"]

    def test_unknown_mode_returns_empty(self):
        assert resolve_activity_state("nonexistent_mode") == {}


# ---------------------------------------------------------------------------
# apply_brightness_multiplier — pure scaling
# ---------------------------------------------------------------------------


class TestApplyBrightnessMultiplier:

    def test_unity_multiplier_noop(self):
        state = {"1": {"on": True, "bri": 200, "ct": 300}}
        out = apply_brightness_multiplier(state, "working", {"working": 1.0})
        assert out == state

    def test_per_light_dict_scales_each(self):
        state = {
            "1": {"on": True, "bri": 200, "ct": 300},
            "2": {"on": True, "bri": 100, "ct": 300},
        }
        out = apply_brightness_multiplier(state, "working", {"working": 0.5})
        assert out["1"]["bri"] == 100
        assert out["2"]["bri"] == 50

    def test_off_light_brightness_untouched(self):
        state = {"1": {"on": False}, "2": {"on": True, "bri": 100}}
        out = apply_brightness_multiplier(state, "working", {"working": 2.0})
        assert "bri" not in out["1"]
        assert out["2"]["bri"] == 200

    def test_clamps_to_valid_range(self):
        state = {"1": {"on": True, "bri": 200}}
        out = apply_brightness_multiplier(state, "working", {"working": 5.0})
        assert out["1"]["bri"] == 254  # Clamped, not 1000.

    def test_default_unity_when_mode_missing(self):
        state = {"1": {"on": True, "bri": 100}}
        # Mode not in the dict — defaults to 1.0 (no-op).
        out = apply_brightness_multiplier(state, "unknown", {})
        assert out == state


# ---------------------------------------------------------------------------
# apply_lux_multiplier — hysteresis state owned by caller
# ---------------------------------------------------------------------------


class TestApplyLuxMultiplier:

    def test_non_lux_mode_noop(self):
        # Only relax adapts now (2026-05-30, room-correct scope). cooking /
        # social / gaming / watching / working all bypass — the living-room
        # camera can't see the rooms those modes happen in.
        state = {"1": {"on": True, "bri": 200}}
        out_state, out_mult, _ = apply_lux_multiplier(state, "cooking", 50.0, 1.0)
        assert out_state is state
        assert out_mult == 1.0

    def test_gaming_no_longer_adapts(self):
        # Gaming dropped from LUX_MODES 2026-05-30: it's a bedroom-desk mode
        # the living-room couch camera can't see, so couch lux must not scale
        # it (was cross-room contamination). Now a no-op.
        state = {"1": {"on": True, "bri": 100}}
        out_state, out_mult, _ = apply_lux_multiplier(
            state, "gaming", lux_reading=40.0, last_multiplier=1.0,
        )
        assert out_state is state
        assert out_mult == 1.0

    def test_watching_no_longer_adapts(self):
        # Watching (projector, bedroom) dropped from LUX_MODES same as gaming.
        state = {"1": {"on": True, "bri": 100}}
        out_state, out_mult, _ = apply_lux_multiplier(
            state, "watching", lux_reading=40.0, last_multiplier=1.0,
        )
        assert out_state is state
        assert out_mult == 1.0

    def test_no_reading_noop(self):
        state = {"1": {"on": True, "bri": 200}}
        out_state, out_mult, _ = apply_lux_multiplier(state, "relax", None, 1.0)
        assert out_state is state
        assert out_mult == 1.0

    def test_dark_room_lifts_brightness(self):
        # Lux below baseline → multiplier > 1.0 → brighter.
        state = {"1": {"on": True, "bri": 100}}
        out_state, out_mult, _ = apply_lux_multiplier(
            state, "relax", lux_reading=40.0, last_multiplier=1.0,
        )
        assert out_mult > 1.0
        assert out_state["1"]["bri"] > 100

    def test_bright_room_dims(self):
        state = {"1": {"on": True, "bri": 100}}
        out_state, out_mult, _ = apply_lux_multiplier(
            state, "relax", lux_reading=180.0, last_multiplier=1.0,
        )
        assert out_mult < 1.0
        assert out_state["1"]["bri"] < 100

    def test_hysteresis_within_epsilon_keeps_old_multiplier(self):
        # lux=70 → mult = lerp between (40,1.20) and (90,1.00) at 0.6 → 1.08.
        # If last was 1.07, the diff is 0.01 < LUX_MULT_EPSILON (0.08), so
        # we keep 1.07.
        state = {"1": {"on": True, "bri": 100}}
        out_state, out_mult, _ = apply_lux_multiplier(
            state, "relax", lux_reading=70.0, last_multiplier=1.07,
        )
        assert out_mult == 1.07  # Hysteresis won.
        # And state was scaled by 1.07.
        assert out_state["1"]["bri"] == int(100 * 1.07)

    def test_hysteresis_outside_epsilon_uses_new_multiplier(self):
        state = {"1": {"on": True, "bri": 100}}
        # lux=40 → 1.20; last was 1.0 → diff 0.20 > LUX_MULT_EPSILON (0.08)
        # → use 1.20.
        out_state, out_mult, _ = apply_lux_multiplier(
            state, "relax", lux_reading=40.0, last_multiplier=1.0,
        )
        assert out_mult == pytest.approx(1.20)
        assert out_state["1"]["bri"] == int(100 * 1.20)

    def test_sub_perceptual_drift_does_not_repush(self):
        # Lux jitter shifts the multiplier by ~5% (within the 8% dead-band
        # raised 2026-05-17). The new multiplier must stay clamped to the
        # last one — these sub-perceptual shifts were the cause of the
        # ~230 bri re-pushes per 30min during a stable room.
        state = {"1": {"on": True, "bri": 100}}
        # lux=60 → ~1.12, last=1.07 → diff 0.05 < 0.08 → keep 1.07.
        out_state, out_mult, _ = apply_lux_multiplier(
            state, "relax", lux_reading=60.0, last_multiplier=1.07,
        )
        assert out_mult == 1.07

    def test_lux_mult_epsilon_constant_sanity(self):
        # Lock in 0.08 — lowering this re-introduces the bri-spam regression
        # (2026-05-17 incident). Raise the value if needed; don't lower it
        # without revisiting the spam analysis in the notifier plan.
        assert LUX_MULT_EPSILON == 0.08

    def test_weather_baseline_shift_pushes_across_dead_band(self):
        """The exact symptom from 2026-05-18: thunderstorm + small lux drop
        gets dead-band suppressed without the shift. Shift raises baseline
        so the same reading produces a multiplier that crosses 8% epsilon.

        Tests steady-state (same weather_class on both ticks) — class-change
        bypass is tested separately in
        ``test_weather_class_change_bypasses_dead_band``.
        """
        state = {"1": {"on": True, "bri": 100}}
        # Real values: ema_lux=134, baseline=143, last_mult=1.0.
        # No shift: effective = 134 - 143 + 90 = 81 → between (40,1.20)(90,1.00)
        # frac=0.82 → raw_mult = 1.036. Diff from 1.0 is 0.036 < 0.08 → 1.0.
        _, mult_clear, _ = apply_lux_multiplier(
            state, "relax", lux_reading=134.0,
            last_multiplier=1.0, baseline_lux=143.0,
            weather_class="clear", last_weather_class="clear",
        )
        assert mult_clear == 1.0  # Dead-band suppressed.
        # With thunderstorm +30: effective_baseline=173.
        # effective = 134 - 173 + 90 = 51 → between (40,1.20)(90,1.00)
        # frac=(51-40)/50=0.22 → raw_mult = 1.20 + 0.22*(-0.20) = 1.156.
        # Diff from 1.0 is 0.156 > 0.08 → applied even at steady state.
        _, mult_storm, _ = apply_lux_multiplier(
            state, "relax", lux_reading=134.0,
            last_multiplier=1.0, baseline_lux=143.0,
            weather_class="thunderstorm", last_weather_class="thunderstorm",
        )
        assert mult_storm > 1.05
        assert mult_storm > mult_clear

    def test_weather_shift_monotonic_storm_intensity(self):
        """Heavier weather → bigger lift at near-baseline lux."""
        state = {"1": {"on": True, "bri": 100}}
        # Pin last_weather_class == weather_class so the dead-band is
        # what's under test (not the class-change bypass).
        common = dict(
            state=state, mode="relax",
            lux_reading=134.0, last_multiplier=1.0, baseline_lux=143.0,
        )
        _, mult_clear, _ = apply_lux_multiplier(
            **common, weather_class="clear", last_weather_class="clear",
        )
        _, mult_clouds, _ = apply_lux_multiplier(
            **common, weather_class="clouds", last_weather_class="clouds",
        )
        _, mult_rain, _ = apply_lux_multiplier(
            **common, weather_class="rain", last_weather_class="rain",
        )
        _, mult_storm, _ = apply_lux_multiplier(
            **common, weather_class="thunderstorm",
            last_weather_class="thunderstorm",
        )
        assert mult_clear <= mult_clouds <= mult_rain <= mult_storm

    def test_weather_shift_noop_when_none(self):
        """No weather_class arg → behavior matches pre-Layer-2 path."""
        state = {"1": {"on": True, "bri": 100}}
        # Both calls pin last_weather_class to match weather_class so the
        # class-change bypass doesn't muddy the equivalence check.
        _, mult_no_arg, _ = apply_lux_multiplier(
            state, "relax", lux_reading=60.0,
            last_multiplier=1.0, baseline_lux=90.0,
            last_weather_class=None,
        )
        _, mult_clear, _ = apply_lux_multiplier(
            state, "relax", lux_reading=60.0,
            last_multiplier=1.0, baseline_lux=90.0,
            weather_class="clear", last_weather_class="clear",
        )
        assert mult_no_arg == mult_clear

    def test_weather_class_change_bypasses_dead_band(self):
        """The 2026-05-19 18:46 ET regression: weather class transitions must
        force-apply the new multiplier even when the resulting delta is inside
        the LUX_MULT_EPSILON (0.08) dead-band. Pinned to the diagnosed case:
        lux=123.6, baseline=143.47. No-shift mult=1.0794. Rain shift +15.0
        raises effective_baseline to 158.47, effective_lux=55.13, frac=0.3026
        between (40,1.20)(90,1.00), raw_mult=1.1394. Δ=0.060 < 0.08, so the
        steady-state dead-band would suppress; the class change must override.
        """
        state = {"1": {"on": True, "bri": 100}}
        # Steady-state on "clouds" with last_multiplier ≈ no-shift raw — a
        # same-class call obeys epsilon and clamps to last.
        _, mult_steady, class_steady = apply_lux_multiplier(
            state, "relax", lux_reading=123.6,
            last_multiplier=1.0794, baseline_lux=143.47,
            weather_class="clouds", last_weather_class="clouds",
        )
        # Within dead-band → clamps to last.
        assert mult_steady == pytest.approx(1.0794)
        assert class_steady == "clouds"

        # Transition clouds → rain at the SAME lux: shift raises raw_mult to
        # ~1.139, Δ=0.060 < 0.08 → would have been suppressed pre-fix.
        # Class change bypasses the epsilon and the new value lands.
        _, mult_transition, class_transition = apply_lux_multiplier(
            state, "relax", lux_reading=123.6,
            last_multiplier=1.0794, baseline_lux=143.47,
            weather_class="rain", last_weather_class="clouds",
        )
        assert mult_transition == pytest.approx(1.1394, abs=1e-3)
        assert class_transition == "rain"
        # And the new class is returned so the engine can remember it.
        assert class_transition != class_steady

    def test_weather_class_returned_for_engine_state(self):
        """The third tuple element echoes weather_class so the engine can
        store it back for next-tick comparison."""
        state = {"1": {"on": True, "bri": 100}}
        _, _, returned_class = apply_lux_multiplier(
            state, "relax", lux_reading=60.0,
            last_multiplier=1.0, baseline_lux=90.0,
            weather_class="rain", last_weather_class=None,
        )
        assert returned_class == "rain"

        # When mode is non-LUX, the early-return preserves last_weather_class
        # so the engine doesn't desync its hysteresis on a cooking tick.
        _, _, preserved = apply_lux_multiplier(
            state, "cooking", lux_reading=60.0,
            last_multiplier=1.0,
            weather_class="rain", last_weather_class="clouds",
        )
        assert preserved == "clouds"


# ---------------------------------------------------------------------------
# apply_zone_overlay — desk lift + bed-reclined lower
# ---------------------------------------------------------------------------


class TestApplyZoneOverlay:

    def _state(
        self, l1_bri: int = 80, l2_bri: int = 30, l5_bri: int = 15,
    ) -> dict:
        return {
            "1": {"on": True, "bri": l1_bri, "ct": 400},
            "2": {"on": True, "bri": l2_bri, "ct": 400},
            "3": {"on": False},
            "4": {"on": False},
            "5": {"on": True, "bri": l5_bri, "ct": 454},
        }

    def test_desk_watching_lifts_l2(self):
        state = self._state(l2_bri=20)  # Below the day target of 160.
        out = apply_zone_overlay(state, "watching", "day", "desk", None)
        assert out["2"]["bri"] == 160
        # L1 and glare-prone L5 stay on their fixture-specific baselines.
        assert out["1"]["bri"] == 80
        assert out["5"]["bri"] == 15

    @pytest.mark.parametrize(
        ("period", "l2_target"),
        (("day", 160), ("evening", 110), ("night", 90), ("late_night", 70)),
    )
    def test_desk_watching_never_lifts_l5(self, period, l2_target):
        state = self._state(l2_bri=10, l5_bri=12)
        out = apply_zone_overlay(state, "watching", period, "desk", None)
        assert out["2"]["bri"] == l2_target
        assert out["5"]["bri"] == 12

    def test_desk_only_lifts_for_watching(self):
        # Working at desk: no lift (rule is watching-specific).
        state = self._state(l2_bri=20)
        out = apply_zone_overlay(state, "working", "day", "desk", None)
        assert out is state

    def test_desk_lift_is_lift_only(self):
        # Already brighter than target → leave alone.
        state = self._state(l2_bri=200)
        out = apply_zone_overlay(state, "watching", "day", "desk", None)
        assert out is state

    def test_bed_reclined_lowers_l1_l2_at_night(self):
        state = self._state(l1_bri=80, l2_bri=80)
        out = apply_zone_overlay(state, "watching", "night", "bed", "reclined")
        # night ratios: L1 = 25*1.0 = 25, L2 = 8.
        assert out["1"]["bri"] == 25
        assert out["2"]["bri"] == 8

    def test_bed_reclined_works_across_modes(self):
        # The rule fires for every non-sleeping mode. L1 ratios are mode-
        # agnostic; L2 floors are mode-conditional — working keeps a
        # readable floor for terminal text, everything else goes to the
        # watching/projector dim.
        state = self._state(l1_bri=80, l2_bri=80)

        # Working: L2 floor = 35 (readable but dim).
        out_working = apply_zone_overlay(
            state, "working", "night", "bed", "reclined",
        )
        assert out_working["1"]["bri"] == 25
        assert out_working["2"]["bri"] == 35

        # Relax: L2 floor = 8 (projector / no-screen dim).
        out_relax = apply_zone_overlay(
            state, "relax", "night", "bed", "reclined",
        )
        assert out_relax["1"]["bri"] == 25
        assert out_relax["2"]["bri"] == 8

        # Gaming, social, cooking, idle, gameday all take the watching floor too.
        for non_working_mode in ("gaming", "social", "cooking", "idle", "gameday"):
            out = apply_zone_overlay(
                state, non_working_mode, "night", "bed", "reclined",
            )
            assert out["2"]["bri"] == 8, (
                f"mode={non_working_mode} expected L2=8, got {out['2']['bri']}"
            )

    def test_bed_reclined_working_floors_per_period(self):
        # Working+bed+reclined floors: 50 / 35 / 25 across evening / night /
        # late_night. Repro of the 2026-05-08 scenario — Anthony in bed
        # reclined at 12:46 AM with terminal foregrounded; system is in
        # working mode; L2 must dim to 25 (not the working baseline 160,
        # not the watching dim 5).
        state = self._state(l1_bri=160, l2_bri=189)

        out_evening = apply_zone_overlay(
            state, "working", "evening", "bed", "reclined",
        )
        assert out_evening["2"]["bri"] == 50

        out_night = apply_zone_overlay(
            state, "working", "night", "bed", "reclined",
        )
        assert out_night["2"]["bri"] == 35

        out_late = apply_zone_overlay(
            state, "working", "late_night", "bed", "reclined",
        )
        assert out_late["2"]["bri"] == 25

    def test_bed_reclined_watching_floors_unchanged(self):
        # Regression guard: watching's existing 18 / 8 / 5 floors must
        # not have shifted when adding the working-mode branch.
        state = self._state(l1_bri=200, l2_bri=200)

        out_evening = apply_zone_overlay(
            state, "watching", "evening", "bed", "reclined",
        )
        assert out_evening["2"]["bri"] == 18

        out_night = apply_zone_overlay(
            state, "watching", "night", "bed", "reclined",
        )
        assert out_night["2"]["bri"] == 8

        out_late = apply_zone_overlay(
            state, "watching", "late_night", "bed", "reclined",
        )
        assert out_late["2"]["bri"] == 5

    def test_bed_reclined_skips_sleeping(self):
        state = self._state(l1_bri=80, l2_bri=80)
        out = apply_zone_overlay(state, "sleeping", "night", "bed", "reclined")
        assert out is state

    def test_bed_reclined_lower_only(self):
        # Already below the target — don't raise.
        state = self._state(l1_bri=10, l2_bri=2)
        out = apply_zone_overlay(state, "watching", "night", "bed", "reclined")
        assert out is state

    def test_l1_night_knob_scales_evening_and_late_night(self):
        # Override L1 night to 50 → evening = 50*1.8 = 90, night = 50, late = 30.
        state = self._state(l1_bri=200, l2_bri=200)
        out_eve = apply_zone_overlay(
            state, "watching", "evening", "bed", "reclined",
            bed_reclined_l1_night=50,
        )
        out_night = apply_zone_overlay(
            state, "watching", "night", "bed", "reclined",
            bed_reclined_l1_night=50,
        )
        assert out_eve["1"]["bri"] == 90
        assert out_night["1"]["bri"] == 50

    def test_no_zone_or_posture_noop(self):
        state = self._state()
        out = apply_zone_overlay(state, "watching", "night", None, None)
        assert out is state

    def test_flat_state_passes_through(self):
        # Scene-override payloads don't carry per-light shape; pass through.
        flat = {"on": True, "bri": 100}
        out = apply_zone_overlay(flat, "watching", "night", "bed", "reclined")
        assert out is flat

    # ── Branch 3: bed zone, posture None or upright ─────────────────
    # Fires when the user is in the bed area during working/idle at
    # evening/night/late_night but pose can't confirm "reclined" (face-
    # only detection or sitting upright). Dims to bedside-reading
    # levels — moderate, not full reclined depth.

    def test_bed_only_working_evening_posture_none_dims(self):
        state = self._state(l1_bri=100, l2_bri=180)
        out = apply_zone_overlay(state, "working", "evening", "bed", None)
        assert out["1"]["bri"] == 60
        assert out["2"]["bri"] == 50

    def test_bed_only_working_late_night_posture_upright_dims(self):
        state = self._state(l1_bri=90, l2_bri=160)
        out = apply_zone_overlay(state, "working", "late_night", "bed", "upright")
        assert out["1"]["bri"] == 30
        assert out["2"]["bri"] == 25

    def test_bed_only_idle_also_fires(self):
        # Mode=idle with posture=None → same dimming as working.
        state = self._state(l1_bri=100, l2_bri=180)
        out_none = apply_zone_overlay(state, "idle", "night", "bed", None)
        assert out_none["1"]["bri"] == 40
        assert out_none["2"]["bri"] == 35
        # Mode=idle with posture=upright → also fires.
        out_upright = apply_zone_overlay(state, "idle", "night", "bed", "upright")
        assert out_upright["1"]["bri"] == 40
        assert out_upright["2"]["bri"] == 35

    def test_bed_only_branch_2_takes_precedence_when_reclined(self):
        # When posture commits "reclined", the existing aggressive
        # branch fires; Branch 3's milder targets are never reached.
        state = self._state(l1_bri=100, l2_bri=180)
        out = apply_zone_overlay(state, "working", "night", "bed", "reclined")
        # Branch 2 working+night: L1 = 25*1.0 = 25, L2 = 35 (working floor).
        # Branch 3 night for working: L1 = 40, L2 = 35. L2 happens to
        # match — what matters is L1 took the lower Branch 2 path (25 vs
        # 40), proving Branch 2 fired first.
        assert out["1"]["bri"] == 25
        assert out["2"]["bri"] == 35

    def test_bed_only_skipped_for_active_modes(self):
        # Brief bed visits during gaming/watching/social/cooking shouldn't
        # trigger the bedside-reading dim — those modes own their own
        # zone behavior (or none).
        state = self._state(l1_bri=100, l2_bri=180)
        for mode in ("gaming", "watching", "social", "cooking"):
            out = apply_zone_overlay(state, mode, "night", "bed", None)
            assert out is state, f"mode={mode} should not trigger Branch 3"

    def test_bed_only_skipped_when_day(self):
        # No daytime dimming — natural light handles it.
        state = self._state(l1_bri=100, l2_bri=180)
        out_none = apply_zone_overlay(state, "working", "day", "bed", None)
        out_upright = apply_zone_overlay(state, "working", "day", "bed", "upright")
        assert out_none is state
        assert out_upright is state

    def test_bed_only_lower_only(self):
        # Already at or below target → leave alone (preserves a learned
        # override that already went lower).
        state = self._state(l1_bri=20, l2_bri=15)
        out = apply_zone_overlay(state, "working", "night", "bed", None)
        assert out is state

    def test_bed_only_skipped_when_zone_desk(self):
        # Desk + posture=None should fall through (Branch 1 only fires
        # for watching, Branch 3 only fires for zone=bed).
        state = self._state(l1_bri=100, l2_bri=180)
        out = apply_zone_overlay(state, "working", "night", "desk", None)
        assert out is state


# ---------------------------------------------------------------------------
# is_zone_posture_freshness_ok
# ---------------------------------------------------------------------------


class TestZonePostureFreshness:

    def test_recent_commit_is_fresh(self):
        now = datetime(2026, 4, 13, 12, 0, tzinfo=timezone.utc)
        committed = now - timedelta(seconds=60)
        assert is_zone_posture_freshness_ok(committed, now) is True

    def test_old_commit_is_stale(self):
        now = datetime(2026, 4, 13, 12, 0, tzinfo=timezone.utc)
        # ZONE_POSTURE_FRESHNESS_SECONDS = 300, so 600s old is stale.
        committed = now - timedelta(seconds=600)
        assert is_zone_posture_freshness_ok(committed, now) is False

    def test_none_is_not_fresh(self):
        assert is_zone_posture_freshness_ok(None) is False


# ---------------------------------------------------------------------------
# Weather adjustment — classify + apply
# ---------------------------------------------------------------------------


class TestWatchingDayL5Comfort:
    @pytest.mark.parametrize("condition", ("clouds", "rain", "snow"))
    def test_environmental_layers_cannot_raise_l5_above_canonical(self, condition):
        state = resolve_activity_state("watching", "day")
        state = apply_functional_weather_brightness(state, "watching", "day", condition)
        state = apply_zone_overlay(state, "watching", "day", "desk", None)

        out = enforce_watching_day_l5_comfort(state, "watching", "day")
        canonical = ACTIVITY_LIGHT_STATES["watching"]["day"]["5"]["bri"]
        assert out["5"]["bri"] <= canonical
        assert out["2"]["bri"] > out["5"]["bri"]

    def test_non_day_watching_is_unchanged(self):
        state = resolve_activity_state("watching", "night")
        out = enforce_watching_day_l5_comfort(state, "watching", "night")
        assert out is state


class TestWeatherAdjust:

    def test_no_condition_noop(self):
        state = {"1": {"on": True, "bri": 100, "ct": 300}}
        out = apply_weather_adjust(state, None)
        assert out is state

    def test_rain_dims_and_cools_ct_lights(self):
        state = {"1": {"on": True, "bri": 100, "ct": 300}}
        out = apply_weather_adjust(state, "rain")
        assert out["1"]["bri"] == 85   # -15
        assert out["1"]["ct"] == 250   # -50

    def test_rain_shifts_hue_for_hsb_lights(self):
        state = {"1": {"on": True, "bri": 100, "hue": 8000, "sat": 100}}
        out = apply_weather_adjust(state, "rain")
        assert out["1"]["bri"] == 85
        assert out["1"]["hue"] == 12000  # +4000
        assert out["1"]["sat"] == 130    # +30

    def test_off_lights_pass_through(self):
        state = {
            "1": {"on": False},
            "2": {"on": True, "bri": 100, "ct": 300},
        }
        out = apply_weather_adjust(state, "rain")
        assert out["1"] == {"on": False}
        assert out["2"]["bri"] == 85

    @pytest.mark.parametrize("condition", ["rain", "thunderstorm", "clouds"])
    def test_aesthetic_weather_cannot_erase_low_authored_accents(self, condition):
        state = {"3": {"on": True, "bri": 30, "ct": 400}}
        out = apply_weather_adjust(state, condition)
        assert out["3"]["bri"] >= 21

    def test_snow_cannot_multiply_low_authored_accents(self):
        state = {"3": {"on": True, "bri": 8, "ct": 400}}
        out = apply_weather_adjust(state, "snow")
        assert out["3"]["bri"] == 10

    def test_classify_thunderstorm(self):
        assert classify_weather("thunderstorm with rain", {}) == "thunderstorm"

    def test_classify_rain(self):
        assert classify_weather("light rain", {}) == "rain"
        assert classify_weather("drizzle", {}) == "rain"

    def test_classify_snow(self):
        assert classify_weather("snow", {}) == "snow"

    def test_classify_clouds(self):
        assert classify_weather("overcast clouds", {}) == "clouds"

    @pytest.mark.parametrize("description", [
        "few clouds", "a few clouds", "minimal cloud cover", "scattered clouds",
        "partly cloudy", "partly cloudy and breezy", "clear sky",
    ])
    @pytest.mark.parametrize("weather", [{}, {"sky_cover": None}, {"sky_cover": {"value": 100}}])
    def test_sparse_or_partial_clouds_are_neutral_without_coverage_authority(self, description, weather):
        """Descriptions suffice; missing or raw grid context cannot invent a boost."""
        assert classify_weather(description, weather) is None

    @pytest.mark.parametrize("description", [
        "mostly cloudy", "cloudy", "clouds", "broken clouds", "overcast", "overcast clouds",
    ])
    def test_classify_nws_cloudy_variants(self, description):
        """Keep substantial cloud cover and legacy coarse cloudy descriptions compensated."""
        assert classify_weather(description, {}) == "clouds"

    @pytest.mark.parametrize(("description", "expected"), [
        ("partly cloudy with thunderstorm and rain", "thunderstorm"),
        ("few clouds with light rain", "rain"),
        ("partly cloudy with drizzle", "rain"),
        ("partly cloudy with snow", "snow"),
    ])
    def test_precipitation_still_precedes_cloud_taxonomy(self, description, expected):
        assert classify_weather(description, {}) == expected

    @pytest.mark.parametrize(("minutes_to_sunset", "expected"), [
        (-31, None), (-30, "golden_hour"), (0, "golden_hour"),
        (30, "golden_hour"), (31, None),
    ])
    def test_golden_hour_keeps_clear_description_window(self, minutes_to_sunset, expected):
        now = datetime(2026, 10, 10, 18, 0, tzinfo=TZ)
        weather = {"sunset": (now + timedelta(minutes=minutes_to_sunset)).timestamp()}
        with patch("backend.services.light_state_calculator.datetime", wraps=datetime) as clock:
            clock.now.return_value = now
            assert classify_weather("clear sky", weather) == expected
            assert classify_weather("partly cloudy", weather) is None
            assert classify_weather("few clouds", weather) is None
            assert classify_weather("mostly cloudy", weather) == "clouds"

    def test_classify_clear_outside_golden_hour(self):
        # No sunset payload → can't be golden hour, returns None.
        assert classify_weather("clear sky", {}) is None

    def test_classify_unknown_returns_none(self):
        assert classify_weather("foggy with sprinkles", {}) is None


# ---------------------------------------------------------------------------
# Functional-mode weather brightness — opposite sign from apply_weather_adjust
# ---------------------------------------------------------------------------


class TestFunctionalWeatherBrightness:

    @pytest.mark.parametrize("description", ["few clouds", "partly cloudy", "clear sky"])
    @pytest.mark.parametrize("mode", ["gaming", "working", "watching"])
    def test_neutral_cloud_descriptions_do_not_boost_functional_lights(self, description, mode):
        state = resolve_activity_state(mode, "day")
        condition = classify_weather(description, {})
        assert apply_functional_weather_brightness(state, mode, "day", condition) is state

    @pytest.mark.parametrize("description", ["few clouds", "partly cloudy"])
    def test_neutral_clouds_do_not_shift_lux_baseline(self, description):
        state = {"1": {"on": True, "bri": 100, "ct": 350}}
        kwargs = dict(lux_reading=60.0, baseline_lux=90.0, last_multiplier=0.0)
        neutral = apply_lux_multiplier(state, "relax", weather_class=None, **kwargs)
        actual = apply_lux_multiplier(
            state, "relax", weather_class=classify_weather(description, {}), **kwargs,
        )
        assert actual == neutral

    def test_aesthetic_modes_pass_through(self):
        """relax/social/cooking never get the functional weather boost —
        their palettes are intentional, not visibility-driven."""
        state = {"1": {"on": True, "bri": 100, "hue": 8000, "sat": 100}}
        for mode in ("relax", "social", "cooking", "sleeping", "idle"):
            out = apply_functional_weather_brightness(state, mode, "day", "rain")
            assert out is state

    def test_unmapped_bucket_passes_through(self):
        """No (mode, period, condition) entry → no-op. Late-night gaming
        has no rain/clouds/snow entries, so all of those pass through."""
        state = {"1": {"on": True, "bri": 100, "hue": 8000, "sat": 100}}
        for cond in ("rain", "clouds", "snow"):
            out = apply_functional_weather_brightness(
                state, "gaming", "late_night", cond,
            )
            assert out is state
        # watching evening also has no entries
        out = apply_functional_weather_brightness(
            state, "watching", "evening", "thunderstorm",
        )
        assert out is state

    def test_none_condition_passes_through(self):
        state = {"1": {"on": True, "bri": 100, "hue": 8000, "sat": 100}}
        out = apply_functional_weather_brightness(state, "gaming", "day", None)
        assert out is state

    def test_unmapped_condition_passes_through(self):
        state = {"1": {"on": True, "bri": 100, "hue": 8000, "sat": 100}}
        out = apply_functional_weather_brightness(
            state, "gaming", "day", "golden_hour",
        )
        assert out is state

    def test_rain_brightens_gaming_day_by_fifteen_percent(self):
        state = {"2": {"on": True, "bri": 100, "hue": 8000, "sat": 100}}
        out = apply_functional_weather_brightness(state, "gaming", "day", "rain")
        assert out["2"]["bri"] == 114  # int(100 * 1.15) = int(114.999…) = 114

    def test_clouds_thunderstorm_snow_multipliers(self):
        state = {"2": {"on": True, "bri": 100, "hue": 8000, "sat": 100}}
        assert apply_functional_weather_brightness(
            state, "gaming", "day", "clouds",
        )["2"]["bri"] == 110
        assert apply_functional_weather_brightness(
            state, "gaming", "day", "thunderstorm",
        )["2"]["bri"] == 120
        assert apply_functional_weather_brightness(
            state, "gaming", "day", "snow",
        )["2"]["bri"] == 105

    def test_working_day_thunderstorm_applies(self):
        """Working mode now gets a weather boost (Layer 1 extension)."""
        state = {"2": {"on": True, "bri": 100, "hue": 8000, "sat": 100}}
        out = apply_functional_weather_brightness(
            state, "working", "day", "thunderstorm",
        )
        assert out["2"]["bri"] == 118  # int(100 * 1.18)

    def test_gaming_evening_thunderstorm_applies(self):
        """Gaming evening now gets a smaller boost during severe weather."""
        state = {"2": {"on": True, "bri": 100, "hue": 8000, "sat": 100}}
        out = apply_functional_weather_brightness(
            state, "gaming", "evening", "thunderstorm",
        )
        assert out["2"]["bri"] == 110  # int(100 * 1.10)

    def test_watching_day_rain_applies_smaller(self):
        """Watching's projector mode gets a smaller daytime lift to preserve
        cinematic dim intent."""
        state = {"2": {"on": True, "bri": 100, "hue": 8000, "sat": 100}}
        out = apply_functional_weather_brightness(
            state, "watching", "day", "rain",
        )
        assert out["2"]["bri"] == 106  # int(100 * 1.06)

    def test_learner_has_learned_skips_specific_lights(self):
        """The Layer-5 fade-out: lights with a learned preference bypass the
        heuristic boost while peers without learning still get it."""
        state = {
            "1": {"on": True, "bri": 100, "hue": 8000, "sat": 100},
            "2": {"on": True, "bri": 100, "hue": 8000, "sat": 100},
        }
        out = apply_functional_weather_brightness(
            state, "gaming", "day", "rain",
            learner_has_learned={"1"},
        )
        assert out["1"]["bri"] == 100  # untouched — learner owns this bucket
        assert out["2"]["bri"] == 114  # heuristic still applies

    def test_hue_and_sat_untouched(self):
        state = {"1": {"on": True, "bri": 100, "hue": 8000, "sat": 100}}
        out = apply_functional_weather_brightness(state, "gaming", "day", "rain")
        assert out["1"]["hue"] == 8000
        assert out["1"]["sat"] == 100

    def test_per_light_dict_uses_l2_as_functional_weather_lever(self):
        state = {
            "1": {"on": True, "bri": 130, "hue": 47000, "sat": 180},
            "2": {"on": True, "bri": 240, "hue": 46920, "sat": 180},
            "3": {"on": True, "bri": 30,  "hue": 50000, "sat": 180},
            "4": {"on": True, "bri": 30,  "hue": 50000, "sat": 180},
            "5": {"on": True, "bri": 180, "hue": 48500, "sat": 160},
        }
        out = apply_functional_weather_brightness(state, "gaming", "day", "rain")
        assert out["1"]["bri"] == 130
        assert out["2"]["bri"] == 254
        assert out["3"]["bri"] == 30
        assert out["4"]["bri"] == 30
        assert out["5"]["bri"] == 180

    def test_clamps_to_254(self):
        state = {"2": {"on": True, "bri": 240, "hue": 46920, "sat": 180}}
        out = apply_functional_weather_brightness(
            state, "gaming", "day", "thunderstorm",
        )
        assert out["2"]["bri"] == 254  # 240 * 1.20 = 288 → clamped

    def test_off_lights_pass_through(self):
        state = {
            "1": {"on": False},
            "2": {"on": True, "bri": 100, "hue": 8000, "sat": 100},
        }
        out = apply_functional_weather_brightness(state, "gaming", "day", "rain")
        assert out["1"] == {"on": False}
        assert out["2"]["bri"] == 114

    def test_lux_and_weather_layers_are_mode_disjoint(self):
        # Post-2026-05-30 room-correct scoping: lux adaptation fires ONLY for
        # relax (the couch/living-room mode the camera sees), while functional
        # weather brightness fires for gaming/working/watching. The two layers
        # no longer overlap on any single mode, so neither double-applies.
        state = {"2": {"on": True, "bri": 180, "hue": 48500, "sat": 160}}
        # Gaming: lux is a no-op (dropped from LUX_MODES); weather still lifts.
        after_lux_gaming, _, _ = apply_lux_multiplier(
            state, "gaming", lux_reading=60.0, last_multiplier=1.0, baseline_lux=90.0,
        )
        assert after_lux_gaming is state  # lux skipped gaming entirely
        weather_gaming = apply_functional_weather_brightness(
            state, "gaming", "day", "rain",
        )
        assert weather_gaming["2"]["bri"] > 180  # weather layer applies to gaming
        # Relax: lux lifts (lux=60, baseline=90 → mult 1.12); weather is a no-op.
        after_lux_relax, _, _ = apply_lux_multiplier(
            state, "relax", lux_reading=60.0, last_multiplier=1.0, baseline_lux=90.0,
        )
        assert after_lux_relax["2"]["bri"] == int(180 * 1.12)
        weather_relax = apply_functional_weather_brightness(
            after_lux_relax, "relax", "day", "rain",
        )
        # relax isn't a functional-weather mode → bri unchanged by that layer.
        assert weather_relax["2"]["bri"] == after_lux_relax["2"]["bri"]


class TestGamingDaySurroundBrightness:

    @pytest.mark.parametrize(("description", "expected_l1", "expected_kitchen"), [
        ("few clouds", 130, 30),
        ("partly cloudy", 130, 30),
        ("mostly cloudy", 155, 50),
        ("overcast", 155, 50),
    ])
    def test_description_taxonomy_controls_surround_floors(self, description, expected_l1, expected_kitchen):
        condition = classify_weather(description, {})
        state = self._after_weather(self._state(), condition)
        out = apply_gaming_day_surround_brightness(state, "gaming", "day", condition)
        assert out["1"]["bri"] == expected_l1
        assert out["3"]["bri"] == out["4"]["bri"] == expected_kitchen

    @staticmethod
    def _state(game=None):
        return resolve_activity_state("gaming", "day", game=game)

    @staticmethod
    def _after_weather(state, condition):
        return apply_functional_weather_brightness(
            state, "gaming", "day", condition,
        )

    @pytest.mark.parametrize(
        ("condition", "expected_l1", "expected_kitchen"),
        [
            ("clear", 130, 30),
            ("clouds", 155, 50),
            ("rain", 170, 70),
            ("thunderstorm", 180, 75),
        ],
    )
    def test_weather_floors(self, condition, expected_l1, expected_kitchen):
        state = self._after_weather(self._state(), condition)
        out = apply_gaming_day_surround_brightness(
            state, "gaming", "day", condition,
        )
        assert out["1"]["bri"] == expected_l1
        assert out["3"]["bri"] == out["4"]["bri"] == expected_kitchen

    def test_misleading_high_lux_cannot_cancel_rain_floor(self):
        state = self._after_weather(self._state(), "rain")
        out = apply_gaming_day_surround_brightness(
            state, "gaming", "day", "rain",
            lux_reading=139.30, baseline_lux=73.97,
        )
        assert out["1"]["bri"] == 170
        assert out["3"]["bri"] == out["4"]["bri"] == 70

    def test_dark_lux_lifts_within_caps_and_preserves_pair(self):
        state = self._state()
        state["3"]["bri"] = 80
        state["4"]["bri"] = 60
        out = apply_gaming_day_surround_brightness(
            state, "gaming", "day", "clear",
            lux_reading=20.0, baseline_lux=90.0,
        )
        assert out["1"]["bri"] == 169
        assert out["3"]["bri"] == out["4"]["bri"] == 85
        assert out["1"]["bri"] <= 190

    def test_lift_caps_never_dim_pre_lifted_values(self):
        state = self._state()
        state["1"]["bri"] = 220
        state["3"]["bri"] = 100
        state["4"]["bri"] = 95
        out = apply_gaming_day_surround_brightness(
            state, "gaming", "day", "thunderstorm",
        )
        assert out["1"]["bri"] == 220
        assert out["3"]["bri"] == out["4"]["bri"] == 100

    def test_only_surround_brightness_changes(self):
        state = self._state()
        original = {lid: light.copy() for lid, light in state.items()}
        out = apply_gaming_day_surround_brightness(
            state, "gaming", "day", "rain",
        )
        assert out["2"] == original["2"]
        assert out["5"] == original["5"]
        for lid in ("1", "3", "4"):
            assert {k: v for k, v in out[lid].items() if k != "bri"} == {
                k: v for k, v in original[lid].items() if k != "bri"
            }

    def test_game_profile_keeps_colors_and_receives_floor(self):
        state = self._state("rust")
        original = {lid: light.copy() for lid, light in state.items()}
        out = apply_gaming_day_surround_brightness(
            state, "gaming", "day", "rain",
        )
        assert out["1"]["bri"] == 170
        assert out["3"]["bri"] == out["4"]["bri"] == 70
        for lid in ("1", "3", "4"):
            assert out[lid]["hue"] == original[lid]["hue"]
            assert out[lid]["sat"] == original[lid]["sat"]

    def test_mode_multiplier_composes_before_floor(self):
        multiplied = apply_brightness_multiplier(
            self._state(), "gaming", {"gaming": 1.2},
        )
        out = apply_gaming_day_surround_brightness(
            multiplied, "gaming", "day", "clear",
            brightness_multiplier=1.2,
        )
        assert out["1"]["bri"] == 156
        assert out["3"]["bri"] == out["4"]["bri"] == 36

    def test_clear_weather_respects_reduced_mode_multiplier(self):
        multiplied = apply_brightness_multiplier(
            self._state(), "gaming", {"gaming": 0.5},
        )
        out = apply_gaming_day_surround_brightness(
            multiplied, "gaming", "day", "clear",
            brightness_multiplier=0.5,
        )
        assert out["1"]["bri"] == 65
        assert out["3"]["bri"] == out["4"]["bri"] == 15

    @pytest.mark.parametrize(
        ("multiplier", "expected_l1", "expected_kitchen"),
        [
            (0.5, 85, 35),
            (1.2, 204, 84),
            (1.5, 254, 105),
        ],
    )
    def test_rain_envelope_scales_with_mode_multiplier(
        self, multiplier, expected_l1, expected_kitchen,
    ):
        state = apply_brightness_multiplier(
            self._state(), "gaming", {"gaming": multiplier},
        )
        state = self._after_weather(state, "rain")
        out = apply_gaming_day_surround_brightness(
            state, "gaming", "day", "rain",
            brightness_multiplier=multiplier,
        )
        assert out["1"]["bri"] == expected_l1
        assert out["3"]["bri"] == out["4"]["bri"] == expected_kitchen

    @pytest.mark.parametrize("period", ["evening", "night", "late_night"])
    def test_other_periods_are_unchanged(self, period):
        state = resolve_activity_state("gaming", period)
        assert apply_gaming_day_surround_brightness(
            state, "gaming", period, "thunderstorm",
            lux_reading=20.0, baseline_lux=90.0,
        ) is state


# ---------------------------------------------------------------------------
# path_light_brightness — baseline-relative D1 navigation brightness
# ---------------------------------------------------------------------------


class TestPathLightBrightness:
    """Darkness-scaled path light: d = clamp((baseline-lux)/baseline, 0, 1),
    bri = round(lo + d*(hi-lo)). Anchors from the curator design pass."""

    def test_room_at_baseline_lands_on_lo(self):
        # lux == baseline → d=0 → minimal path light (the lo anchor).
        assert path_light_brightness(
            74.0, 74.0, "evening", kind="desk_exit_kitchen", fallback=120,
        ) == 55  # desk_exit_kitchen evening lo

    def test_pitch_black_lands_on_hi(self):
        # lux == 0 → d=1 → max navigational boost (the hi anchor).
        assert path_light_brightness(
            0.0, 74.0, "evening", kind="desk_exit_kitchen", fallback=120,
        ) == 140  # desk_exit_kitchen evening hi

    def test_dark_room_interpolates(self):
        # lux=15, baseline=74 → d≈0.797 → 30 + 0.797*(70-30) ≈ 62.
        assert path_light_brightness(
            15.0, 74.0, "night", kind="desk_exit_kitchen", fallback=60,
        ) == 62

    def test_brighter_than_baseline_clamps_to_lo(self):
        # lux > baseline (room brighter than calibrated) → d clamps to 0,
        # never goes below lo (no negative boost).
        assert path_light_brightness(
            200.0, 74.0, "late_night", kind="corridor_kitchen", fallback=40,
        ) == 25  # corridor_kitchen lo

    def test_none_lux_returns_fallback(self):
        assert path_light_brightness(
            None, 74.0, "evening", kind="transit_l1", fallback=120,
        ) == 120

    def test_none_baseline_returns_fallback(self):
        assert path_light_brightness(
            40.0, None, "evening", kind="transit_l1", fallback=120,
        ) == 120

    def test_nonpositive_baseline_returns_fallback(self):
        # Guards a division-by-zero / nonsense calibration.
        assert path_light_brightness(
            40.0, 0.0, "evening", kind="transit_kitchen", fallback=80,
        ) == 80

    def test_missing_anchor_returns_fallback(self):
        # No curve row for (transit_l1, late_night) — transit maps its
        # late_night tier onto the "night" row, so this key is intentionally
        # absent and must degrade to the fixed fallback.
        assert path_light_brightness(
            10.0, 74.0, "late_night", kind="transit_l1", fallback=60,
        ) == 60

    def test_l1_night_floor_respected(self):
        # transit_l1 night lo is the floor-corrected 45 (L1 ≥45 night-
        # visibility floor) — a bright room must never drive L1 below it.
        assert path_light_brightness(
            74.0, 74.0, "night", kind="transit_l1", fallback=60,
        ) == 45

    def test_corridor_l1_dark_caps_at_hi(self):
        # Validated-comfortable late-night L1 ceiling is 100, not above.
        assert path_light_brightness(
            0.0, 74.0, "late_night", kind="corridor_l1", fallback=100,
        ) == 100


class TestGameLightProfiles:
    """Per-game lighting profile resolution (Rust 'Rusted Ember')."""

    def test_rust_profile_selected_only_for_gaming(self):
        from backend.services.light_state_calculator import (
            GAME_LIGHT_PROFILES,
            get_mode_state_table,
        )
        assert get_mode_state_table("gaming", "rust") is GAME_LIGHT_PROFILES["rust"]
        # Generic gaming when no game / unknown game.
        assert get_mode_state_table("gaming", None) is ACTIVITY_LIGHT_STATES["gaming"]
        assert get_mode_state_table("gaming", "valorant") is ACTIVITY_LIGHT_STATES["gaming"]
        # Profile never leaks into other modes.
        assert get_mode_state_table("working", "rust") is ACTIVITY_LIGHT_STATES["working"]

    def test_rust_state_is_ember_with_paired_moss_kitchen(self):
        from backend.services.light_state_calculator import resolve_activity_state
        for period in ("day", "evening", "night", "late_night"):
            st = resolve_activity_state("gaming", period, "rust")
            # L2 ember matches the screen_sync RUST_EMBER constants (lock-step).
            from backend.services.screen_sync import RUST_EMBER_HUE, RUST_EMBER_SAT
            assert st["2"]["hue"] == RUST_EMBER_HUE and st["2"]["sat"] == RUST_EMBER_SAT
            # Kitchen pair rule: L3 == L4, muted moss.
            assert st["3"] == st["4"], f"kitchen pair must match in {period}"
            assert st["3"]["hue"] == 20000
            # L1 stays above the night hallway-spill visibility floor.
            assert st["1"]["bri"] >= 45

    def test_rust_dims_toward_late_night(self):
        from backend.services.light_state_calculator import resolve_activity_state
        day_l2 = resolve_activity_state("gaming", "day", "rust")["2"]["bri"]
        late_l2 = resolve_activity_state("gaming", "late_night", "rust")["2"]["bri"]
        assert late_l2 < day_l2


class TestGamingCompositionResolver:
    """#203 pure Gaming Director resolver; production routing stays legacy."""

    RUST_LEGACY_SNAPSHOTS = {
        "day": {
            "1": {"on": True, "bri": 120, "hue": 5500, "sat": 215},
            "2": {"on": True, "bri": 150, "hue": 6000, "sat": 200},
            "3": {"on": True, "bri": 35, "hue": 20000, "sat": 100},
            "4": {"on": True, "bri": 35, "hue": 20000, "sat": 100},
            "5": {"on": True, "bri": 105, "hue": 6500, "sat": 195},
            "6": {"on": True, "bri": 130, "hue": 39500, "sat": 140},
        },
        "evening": {
            "1": {"on": True, "bri": 70, "hue": 5500, "sat": 215},
            "2": {"on": True, "bri": 130, "hue": 6000, "sat": 200},
            "3": {"on": True, "bri": 40, "hue": 20000, "sat": 100},
            "4": {"on": True, "bri": 40, "hue": 20000, "sat": 100},
            "5": {"on": True, "bri": 80, "hue": 6500, "sat": 195},
            "6": {"on": True, "bri": 120, "hue": 64000, "sat": 185},
        },
        "night": {
            "1": {"on": True, "bri": 70, "hue": 5500, "sat": 215},
            "2": {"on": True, "bri": 120, "hue": 6000, "sat": 200},
            "3": {"on": True, "bri": 38, "hue": 20000, "sat": 100},
            "4": {"on": True, "bri": 38, "hue": 20000, "sat": 100},
            "5": {"on": True, "bri": 58, "hue": 6500, "sat": 195},
            "6": {"on": True, "bri": 90, "hue": 65000, "sat": 195},
        },
        "late_night": {
            "1": {"on": True, "bri": 50, "hue": 5000, "sat": 220},
            "2": {"on": True, "bri": 100, "hue": 6000, "sat": 200},
            "3": {"on": True, "bri": 28, "hue": 20000, "sat": 100},
            "4": {"on": True, "bri": 28, "hue": 20000, "sat": 100},
            "5": {"on": True, "bri": 46, "hue": 6000, "sat": 195},
            "6": {"on": True, "bri": 60, "hue": 65000, "sat": 185},
        },
    }

    @staticmethod
    def _profile(slug: str, state: dict[str, dict[str, object]]) -> GameLightingProfile:
        return GameLightingProfile(
            game_slug=slug,
            variants={(None, "day"): state},
            fixture_roles=GAMING_FIXTURE_ROLES,
        )

    @staticmethod
    def _dim_signature() -> dict[str, dict[str, object]]:
        return {
            light_id: {"on": True, "bri": 1, "hue": 5000, "sat": 200}
            for light_id in ALL_LIGHT_IDS
        }

    def test_weekday_and_weekend_daytime_use_distinct_functional_envelopes(self):
        weekday = resolve_gaming_lighting(GamingContext(None, "weekday", "day"))
        weekend = resolve_gaming_lighting(GamingContext(None, "weekend", "day"))

        assert weekday.state == GAMING_DAYTIME_FUNCTIONAL_ENVELOPES["weekday"]
        assert weekend.state == GAMING_DAYTIME_FUNCTIONAL_ENVELOPES["weekend"]
        assert weekday.state["1"]["bri"] > weekend.state["1"]["bri"]
        assert weekday.fallback_reason == "no_game_generic_schedule_period"

    def test_after_dark_generic_variant_is_shared_across_schedule_types(self):
        weekday = resolve_gaming_lighting(GamingContext(None, "weekday", "evening"))
        weekend = resolve_gaming_lighting(GamingContext(None, "weekend", "evening"))

        assert weekday.selected_variant == weekend.selected_variant == (None, "evening")
        assert weekday.state == weekend.state == ACTIVITY_LIGHT_STATES["gaming"]["evening"]

    def test_no_game_and_unknown_game_fall_back_to_generic(self):
        no_game = resolve_gaming_lighting(GamingContext(None, "weekend", "day"))
        unknown = resolve_gaming_lighting(GamingContext("unknown", "weekend", "day"))

        assert no_game.selected_profile.game_slug is None
        assert unknown.selected_profile.game_slug is None
        assert no_game.state == unknown.state
        assert unknown.fallback_reason == "unknown_game_generic_schedule_period"

    def test_missing_game_variant_uses_generic_period_candidate(self):
        profiles = {
            "limited": GameLightingProfile(
                game_slug="limited",
                variants={(None, "night"): ACTIVITY_LIGHT_STATES["gaming"]["night"]},
                fixture_roles=GAMING_FIXTURE_ROLES,
            ),
        }
        result = resolve_gaming_lighting(
            GamingContext("limited", "weekday", "day"), profiles=profiles,
        )

        assert result.selected_profile.game_slug is None
        assert result.fallback_reason == "missing_game_variant_generic_schedule_period"

    def test_malformed_game_profile_defensively_falls_back(self):
        malformed = self._dim_signature()
        malformed.pop("6")
        profiles = {"broken": self._profile("broken", malformed)}
        result = resolve_gaming_lighting(
            GamingContext("broken", "weekday", "day"), profiles=profiles,
        )

        assert result.selected_profile.game_slug is None
        assert result.fallback_reason == "malformed_game_profile_generic_schedule_period"
        assert result.state == GAMING_DAYTIME_FUNCTIONAL_ENVELOPES["weekday"]

    @pytest.mark.parametrize("schedule_type", ("weekday", "weekend"))
    def test_malformed_generic_day_profile_uses_neutral_canonical_daytime_fallback(
        self, schedule_type,
    ):
        malformed = self._dim_signature()
        malformed.pop("6")
        generic = GameLightingProfile(
            game_slug=None,
            variants={(None, "day"): malformed},
            fixture_roles=GAMING_FIXTURE_ROLES,
        )
        result = resolve_gaming_lighting(
            GamingContext(None, schedule_type, "day"), generic_profile=generic,
        )

        assert result.selected_variant == (schedule_type, "day")
        assert result.fallback_reason == (
            f"no_game_defensive_canonical_{schedule_type}_daytime_fallback"
        )
        assert result.state == GAMING_DAYTIME_FUNCTIONAL_ENVELOPES[schedule_type]

    def test_no_schedule_only_fallback_exists(self):
        result = resolve_gaming_lighting(GamingContext(None, "weekday", "unknown"))

        assert result.selected_variant == (None, "night")
        assert result.fallback_reason == "no_game_defensive_canonical_night_fallback"

    def test_weekday_daytime_forces_functional_fixtures_neutral_and_on(self):
        profiles = {"dim": self._profile("dim", self._dim_signature())}
        result = resolve_gaming_lighting(
            GamingContext("dim", "weekday", "day"), profiles=profiles,
        )

        envelope = GAMING_DAYTIME_FUNCTIONAL_ENVELOPES["weekday"]
        for light_id in ("1", "2", "3", "4", "5"):
            assert result.state[light_id] == envelope[light_id]
        assert result.state["6"]["hue"] == 5000
        assert result.state["6"]["bri"] == envelope["6"]["bri"]

    def test_weekday_daytime_authored_off_cannot_disable_functional_anchor_or_kitchen(self):
        state = self._dim_signature()
        state["1"] = {"on": False, "bri": 0}
        state["3"] = {"on": False, "bri": 0}
        state["4"] = {"on": True, "bri": 1, "hue": 1000, "sat": 200}
        state["6"] = {"on": False, "bri": 0}
        profiles = {"off": self._profile("off", state)}

        result = resolve_gaming_lighting(
            GamingContext("off", "weekday", "day"), profiles=profiles,
        )

        envelope = GAMING_DAYTIME_FUNCTIONAL_ENVELOPES["weekday"]
        assert result.state["1"] == envelope["1"]
        assert result.state["3"] == result.state["4"] == envelope["3"]
        assert result.state["6"] == envelope["6"]

    def test_weekend_daytime_keeps_only_l6_as_the_bounded_signature_surface(self):
        state = self._dim_signature()
        state["6"] = {"on": True, "bri": 190, "hue": 6000, "sat": 120}
        profiles = {"weekend": self._profile("weekend", state)}

        result = resolve_gaming_lighting(
            GamingContext("weekend", "weekend", "day"), profiles=profiles,
        )

        envelope = GAMING_DAYTIME_FUNCTIONAL_ENVELOPES["weekend"]
        for light_id in ("1", "2", "3", "4", "5"):
            assert result.state[light_id] == envelope[light_id]
        assert result.state["6"] == {"on": True, "bri": 190, "hue": 6000, "sat": 120}

    def test_fixture_invariants_keep_kitchen_atomic_and_l5_glare_limited(self):
        state = self._dim_signature()
        state["3"]["bri"] = 80
        state["4"] = {"on": True, "bri": 160, "ct": 250}
        state["5"]["bri"] = 254
        profiles = {"fixture-test": self._profile("fixture-test", state)}
        result = resolve_gaming_lighting(
            GamingContext("fixture-test", "weekend", "day"), profiles=profiles,
        )

        assert result.state["3"] == result.state["4"]
        assert result.state["5"]["bri"] == GAMING_L5_GLARE_CAP
        assert result.selected_profile.fixture_roles["6"] == "architectural_game_signature"

    @pytest.mark.parametrize(
        "mutate",
        (
            lambda state: state["1"].update(bri="bad"),
            lambda state: state["1"].update(bri=255),
            lambda state: state["1"].update(on=1),
            lambda state: state["1"].pop("sat"),
            lambda state: state["1"].update(hue=65536),
            lambda state: state["1"].update(sat=255),
            lambda state: state["1"].update(ct=100),
            lambda state: state["1"].update(ct=250),
            lambda state: state["1"].update(unsupported=True),
        ),
    )
    def test_malformed_game_fields_fall_back_without_runtime_error(self, mutate):
        state = self._dim_signature()
        mutate(state)
        profiles = {"broken": self._profile("broken", state)}
        result = resolve_gaming_lighting(
            GamingContext("broken", "weekend", "day"), profiles=profiles,
        )

        assert result.fallback_reason == "malformed_game_profile_generic_schedule_period"
        assert result.state == GAMING_DAYTIME_FUNCTIONAL_ENVELOPES["weekend"]

    @pytest.mark.parametrize("period", ("day", "evening", "night", "late_night"))
    def test_rust_compatibility_profile_preserves_exact_legacy_snapshots(self, period):
        result = resolve_gaming_lighting(GamingContext("rust", "weekday", period))

        assert result.state == self.RUST_LEGACY_SNAPSHOTS[period]
        assert result.selected_profile.game_slug == "rust"
        assert result.selected_profile.preserve_legacy_output is True
        assert result.legacy_daytime_exception is (period == "day")

    def test_transition_endpoints_are_detached_color_safe_copies(self):
        ct = {"on": True, "bri": 100, "ct": 250}
        off = {"on": False, "bri": 0}
        start = interpolate_gaming_light_state(ct, off, 0.0)
        end = interpolate_gaming_light_state(ct, off, 1.0)

        assert start == ct and start is not ct
        assert end == off and end is not off

    def test_on_off_intermediate_handoff_keeps_light_on_until_exact_endpoint(self):
        on = {"on": True, "bri": 100, "hue": 5000, "sat": 180}
        off = {"on": False, "bri": 0, "hue": 5000, "sat": 180}

        assert interpolate_gaming_light_state(on, off, 0.5)["on"] is True
        assert interpolate_gaming_light_state(on, off, 1.0) == off
        assert interpolate_gaming_light_state(off, on, 0.0) == off
        assert interpolate_gaming_light_state(off, on, 1.0) == on

    @pytest.mark.parametrize(
        ("left_hue", "right_hue", "quarter_hue"),
        ((65000, 1000, 65384), (1000, 65000, 616)),
    )
    def test_hsb_interpolation_uses_shortest_hue_wheel_path(
        self, left_hue, right_hue, quarter_hue,
    ):
        left = {"on": True, "bri": 100, "hue": left_hue, "sat": 200}
        right = {"on": True, "bri": 100, "hue": right_hue, "sat": 200}

        assert interpolate_gaming_light_state(left, right, 0.25)["hue"] == quarter_hue
        assert interpolate_gaming_light_state(left, right, 0.5)["hue"] == 232

    def test_cross_color_space_transition_requires_explicit_phased_handoff(self):
        ct = {"on": True, "bri": 100, "ct": 250}
        hsb = {"on": True, "bri": 200, "hue": 5000, "sat": 180}

        with pytest.raises(ValueError, match="explicit phased handoff"):
            interpolate_gaming_light_state(ct, hsb, 0.5)
        with pytest.raises(ValueError, match="explicit phased handoff"):
            interpolate_gaming_state({"1": ct}, {"1": hsb}, 0.5)

    def test_resolver_state_is_detached_and_deterministic(self):
        context = GamingContext(None, "weekday", "day")
        first = resolve_gaming_lighting(context)
        second = resolve_gaming_lighting(context)

        assert first.state == second.state
        assert first.state is not second.state
        assert first.state["1"] is not second.state["1"]
        first.state["1"]["bri"] = 1
        assert resolve_gaming_lighting(context).state == GAMING_DAYTIME_FUNCTIONAL_ENVELOPES["weekday"]
def test_morning_ramp_uses_ct_and_never_hsb_green_path() -> None:
    from backend.services.light_state_calculator import morning_ramp

    start = morning_ramp(0, 120)
    middle = morning_ramp(60, 120)
    end = morning_ramp(120, 120)

    for state in (start, middle, end):
        assert "ct" in state
        assert "hue" not in state
        assert "sat" not in state

    assert start["ct"] == 400
    assert middle["ct"] == 325
    assert end["ct"] == 250
    assert start["bri"] == 80
    assert end["bri"] == 254


class TestWeatherCorrectness249:
    @pytest.mark.parametrize("mode", ["gaming", "working", "watching"])
    @pytest.mark.parametrize("condition", ["clouds", "rain", "thunderstorm", "snow"])
    def test_functional_weather_does_not_boost_l5_or_l6(self, mode, condition):
        state = {
            "2": {"on": True, "bri": 100, "ct": 333},
            "5": {"on": True, "bri": 80, "ct": 333},
            "6": {"on": True, "bri": 70, "ct": 333},
        }
        out = apply_functional_weather_brightness(state, mode, "day", condition)
        assert out["5"]["bri"] == 80
        assert out["6"]["bri"] == 70

    @pytest.mark.parametrize("period", ["evening", "night", "late_night"])
    @pytest.mark.parametrize("condition", ["clouds", "rain", "thunderstorm", "snow", "golden_hour"])
    def test_final_post_sunset_ct_never_below_333(self, period, condition):
        state = {"2": {"on": True, "bri": 80, "ct": 350}}
        weathered = apply_weather_adjust(state, condition)
        out = enforce_post_sunset_ct_warmth(weathered, period)
        assert out["2"]["ct"] >= 333

    def test_daytime_ct_is_not_forced_warm(self):
        state = {"2": {"on": True, "bri": 80, "ct": 250}}
        assert enforce_post_sunset_ct_warmth(state, "day") is state

    @pytest.mark.parametrize("condition", ["clouds", "rain", "thunderstorm", "snow"])
    def test_watching_functional_path_never_collapses_surround(self, condition):
        state = resolve_activity_state("watching", "day")
        out = apply_functional_weather_brightness(state, "watching", "day", condition)
        assert out["1"]["bri"] == state["1"]["bri"]
        assert out["3"]["bri"] == out["4"]["bri"] == state["3"]["bri"]
        assert out["5"]["bri"] == state["5"]["bri"]
        assert out["2"]["bri"] >= state["2"]["bri"]


class TestWeatherMatrix249:
    @pytest.mark.parametrize("mode", ["gaming", "working", "watching", "relax"])
    @pytest.mark.parametrize("period", ["day", "evening", "night", "late_night"])
    @pytest.mark.parametrize("condition", ["clear", "clouds", "rain", "thunderstorm", "snow", "golden_hour"])
    def test_weather_matrix_preserves_core_fixture_invariants(self, mode, period, condition):
        state = resolve_activity_state(mode, period)
        if not state:
            return
        base = {lid: light.copy() for lid, light in state.items()}
        state = apply_functional_weather_brightness(state, mode, period, condition)
        state = apply_gaming_day_surround_brightness(state, mode, period, condition)
        if mode not in WEATHER_SKIP_MODES:
            state = apply_weather_adjust(state, condition)
        state = enforce_watching_day_l5_comfort(state, mode, period)
        state = enforce_post_sunset_ct_warmth(state, period)

        if "3" in state and "4" in state:
            assert state["3"].get("on") == state["4"].get("on")
            if state["3"].get("on", True):
                assert state["3"].get("bri") == state["4"].get("bri")
        if mode in ("gaming", "working", "watching"):
            assert state["5"].get("bri") == base["5"].get("bri")
            assert state["6"].get("bri") == base["6"].get("bri")
        if period != "day":
            for light in state.values():
                if light.get("on", True) and "ct" in light:
                    assert light["ct"] >= 333


@pytest.mark.parametrize("schedule_type", ["weekday", "weekend"])
@pytest.mark.parametrize("game", [None, "unknown_game", "valheim"])
def test_generic_gaming_twilight_keeps_functional_white(schedule_type, game):
    from backend.services.light_state_calculator import compose_generic_gaming_twilight

    day = resolve_gaming_lighting(GamingContext(game, schedule_type, "day")).state
    eve = resolve_gaming_lighting(GamingContext(game, schedule_type, "evening")).state
    start = compose_generic_gaming_twilight(day, eve, 0)
    middle = compose_generic_gaming_twilight(day, eve, 0.5)
    end = compose_generic_gaming_twilight(day, eve, 1)
    assert end == eve
    assert [eve[lid]["bri"] for lid in ("1", "2", "3", "4")] == [145, 205, 100, 100]
    for lid in ("1", "2", "3", "4"):
        assert start[lid] == day[lid]
        assert eve[lid]["bri"] <= middle[lid]["bri"] <= day[lid]["bri"]
        assert "ct" in middle[lid] and "hue" not in middle[lid]
    for state in (start, middle, end):
        assert state["5"]["ct"] == state["2"]["ct"]
        assert state["5"]["bri"] == 75 < state["2"]["bri"]
        assert "hue" not in state["5"]
    assert start["6"] == middle["6"] == end["6"]
    assert middle["3"] == middle["4"]
    assert compose_generic_gaming_twilight(day, eve, 0.5) == middle
