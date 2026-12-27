"""
Tests for the multi-light ScreenSyncService.

Dual-region screen sync drives L2 from the left half of the screen and L5
from the right half. These tests verify the three properties that make
that independence real:

  - per-light EMA smoothing state (L2 and L5 don't share `_last_hue`)
  - per-(mode, light_id) brightness caps (gaming L2=240, gaming L5=60)
  - unknown light ids are silently dropped (defense for typo'd payloads)
"""
from datetime import timedelta

import pytest

from backend.services import screen_sync as ss
from backend.services.light_state_calculator import resolve_activity_state


class _FakeHue:
    """Minimal hue stub that records the last set_light call per light_id."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def set_light(self, light_id: str, state: dict) -> bool:
        self.calls.append((light_id, state))
        return True

    def last_for(self, light_id: str) -> dict:
        for lid, state in reversed(self.calls):
            if lid == light_id:
                return state
        raise KeyError(f"no call for {light_id}")


def _prime_gaming(sync, period: str = "day", state: dict | None = None) -> dict:
    """Model AutomationEngine supplying its accepted composed plan."""
    state = state or resolve_activity_state("gaming", period)
    sync.publish_accepted_gaming_state(state)
    return state


@pytest.mark.asyncio
async def test_per_light_ema_state_independent():
    """L2's smoothing must not leak into L5's smoothing state."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    _prime_gaming(sync)

    # L2 sees a pure red sequence.
    for _ in range(5):
        await sync.apply_color("2", 220, 40, 40, mode="watching")
    l2_state = hue.last_for("2")

    # L5 sees a pure blue sequence (first time L5 is touched — EMA starts
    # from 0 for L5, not from L2's red prior).
    await sync.apply_color("5", 40, 40, 220, mode="watching")
    l5_state = hue.last_for("5")

    # Sanity: L2 settled around red-ish hue (≈ 65535 wrap or 0), L5 around blue
    # hue (~43000–44000 in Hue's 0-65535 space, which is ~240° in degrees).
    # The point is that L5's first smoothed value should be ~30% of pure blue
    # from a starting prior of 0, not pulled by L2's red EMA.
    assert l5_state["bri"] != l2_state["bri"], (
        "L5 brightness should reflect blue's value, not L2's red prior"
    )
    # The per-light state dicts should each hold a non-zero last value.
    assert sync._last_hue["2"] != sync._last_hue["5"]


@pytest.mark.asyncio
async def test_generic_gaming_uses_base_brightness_and_fixture_caps():
    """Canonical L2 stays bright while L5 respects its clear-housing cap."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    _prime_gaming(sync)

    # Sample color is irrelevant; repeated frames should keep the same output.
    for _ in range(20):
        await sync.apply_color("2", 255, 255, 255, mode="gaming")
        await sync.apply_color("5", 255, 255, 255, mode="gaming")

    l2_bri = hue.last_for("2")["bri"]
    l5_bri = hue.last_for("5")["bri"]

    assert l2_bri > l5_bri, f"L2 should outshine L5 (L2={l2_bri}, L5={l5_bri})"
    assert l2_bri == resolve_activity_state("gaming", "day")["2"]["bri"]
    assert l5_bri == resolve_activity_state("gaming", "day")["5"]["bri"]


@pytest.mark.asyncio
async def test_generic_gaming_reconciles_invalidated_targets_once_per_light():
    """A stale sent-state assumption is repaired once without losing freshness."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    _prime_gaming(sync, "day")

    await sync.apply_color("2", 0, 0, 0, mode="gaming", period="day")
    await sync.apply_color("5", 0, 0, 0, mode="gaming", period="day")
    assert sync._last_sent_state["2"]["bri"] == 240
    assert sync._last_sent_state["5"]["bri"] == 90

    # Simulate a normal-automation bridge write invalidating only L2. L5's
    # cached physical-state assumption remains independently valid.
    sync.invalidate_sent_state(["2"])
    assert "2" not in sync._last_sent_state
    assert sync._last_sent_state["5"]["bri"] == 90

    calls_before_reconcile = len(hue.calls)
    await sync.apply_color("2", 255, 0, 0, mode="gaming", period="day")
    reconciled_at = sync.last_color_at
    assert len(hue.calls) == calls_before_reconcile + 1
    assert hue.last_for("2")["bri"] == 240

    # Both targets now match their canonical cache. Identical generic reports
    # deduplicate, but every valid report still refreshes ownership time.
    calls_after_reconcile = len(hue.calls)
    await sync.apply_color("2", 0, 255, 0, mode="gaming", period="day")
    await sync.apply_color("5", 0, 0, 255, mode="gaming", period="day")
    assert len(hue.calls) == calls_after_reconcile
    assert sync.last_color_at is not None
    assert reconciled_at is not None
    assert sync.last_color_at >= reconciled_at


@pytest.mark.asyncio
async def test_watching_daylight_reconciles_after_automation_invalidation():
    """A normal automation write must invalidate the daylight dedup cache too."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])

    assert await sync.apply_watching_daylight("5", zone="desk") is True
    assert hue.last_for("5")["bri"] == 50
    calls_after_first = len(hue.calls)

    assert await sync.apply_watching_daylight("5", zone="desk") is True
    assert len(hue.calls) == calls_after_first

    sync.invalidate_sent_state(["5"])
    assert "5" not in sync._last_daylight_state
    assert await sync.apply_watching_daylight("5", zone="desk") is True
    assert len(hue.calls) == calls_after_first + 1
    assert hue.last_for("5")["bri"] == 50


@pytest.mark.asyncio
async def test_watching_daylight_desk_uses_useful_l2_base_only():
    """Desk Watching lifts diffuse L2 without re-lifting glare-prone L5."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])

    assert await sync.apply_watching_daylight("2", zone="desk") is True
    assert await sync.apply_watching_daylight("5", zone="desk") is True
    assert hue.last_for("2")["bri"] == 120
    assert hue.last_for("5")["bri"] == 50

    # Today's lived case: bedroom lux 92.1 vs 127.3 baseline gives 1.1408x;
    # cloudy weather adds 1.04x. L2 should land near useful room-light level
    # while L5 remains on its existing ScreenSync glare ceiling.
    sync.invalidate_sent_state(["2", "5"])
    assert await sync.apply_watching_daylight(
        "2", zone="desk", lux_multiplier=1.1408, weather_condition="clouds",
    ) is True
    assert await sync.apply_watching_daylight(
        "5", zone="desk", lux_multiplier=1.1408, weather_condition="clouds",
    ) is True
    assert hue.last_for("2")["bri"] == 142
    assert hue.last_for("5")["bri"] == 50


@pytest.mark.asyncio
async def test_watching_daylight_non_desk_keeps_generic_l2_base():
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])

    assert await sync.apply_watching_daylight("2", zone=None) is True
    assert hue.last_for("2")["bri"] == 70


@pytest.mark.asyncio
async def test_unknown_light_id_is_noop():
    """Typo'd light ids must not silently apply to a real light."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])

    await sync.apply_color("99", 220, 40, 40, mode="gaming")
    assert hue.calls == []


@pytest.mark.asyncio
async def test_watching_zone_cap_overrides_per_light():
    """Bed+reclined caps differ per light (L2=25, L5=20)."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])

    # Run enough frames for EMA to converge near the cap.
    for _ in range(30):
        await sync.apply_color(
            "2", 255, 255, 255, mode="watching", zone="bed", posture="reclined"
        )
        await sync.apply_color(
            "5", 255, 255, 255, mode="watching", zone="bed", posture="reclined"
        )

    l2_bri = hue.last_for("2")["bri"]
    l5_bri = hue.last_for("5")["bri"]

    # Caps are 25 / 20; EMA on pure white will sit at the cap.
    assert l2_bri <= 25
    assert l5_bri <= 20
    assert l2_bri >= l5_bri


@pytest.mark.asyncio
async def test_set_cap_override_targets_l2_by_default():
    """The watching-posture sliders write L2-only — back-compat with existing call sites."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])

    # Slider raises L2's reclined cap from 25 → 50. L5's stays at 20.
    sync.set_cap_override("watching", "bed", "reclined", 50)

    assert sync.get_cap("watching", "2", "bed", "reclined") == 50
    assert sync.get_cap("watching", "5", "bed", "reclined") == 20


@pytest.mark.asyncio
async def test_target_lights_exposes_both():
    """`target_light` returns the primary (L2); `target_lights` returns the full list."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    assert sync.target_light == "2"
    assert sync.target_lights == ["2", "5"]


@pytest.mark.asyncio
async def test_per_source_write_timestamps_survive_newer_other_source():
    hue = _FakeHue()
    sync = ss.ScreenSyncService(
        hue_service=hue,
        target_light_ids=["1", "2", "3", "4", "5"],
    )

    await sync.apply_color(
        "1", 220, 40, 40, mode="watching", source="laptop"
    )
    laptop_stamp = sync.last_color_at_by_source["laptop"]
    await sync.apply_color(
        "2", 40, 40, 220, mode="watching", source="desktop"
    )

    assert sync.last_source == "desktop"
    assert sync.last_color_at_by_source["laptop"] == laptop_stamp
    assert sync.last_color_at_by_source["desktop"] >= laptop_stamp


@pytest.mark.asyncio
async def test_per_light_sat_boost_for_watching():
    """L2 gets +20% sat boost; L5 stays neutral. Same RGB → different sat output."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])

    # Feed identical strongly-saturated red to both lights; both EMA states
    # start at 0 so the first frame is `alpha * target` for each axis.
    await sync.apply_color("2", 220, 40, 40, mode="watching")
    await sync.apply_color("5", 220, 40, 40, mode="watching")

    l2_state = hue.last_for("2")
    l5_state = hue.last_for("5")

    # Both should be in HSB mode with the same hue (red is red).
    assert abs(l2_state["hue"] - l5_state["hue"]) < 100, (
        f"hue should match for same RGB: L2={l2_state['hue']} L5={l5_state['hue']}"
    )
    # L2's sat should be higher than L5's because of the +20% boost.
    assert l2_state["sat"] > l5_state["sat"], (
        f"L2 should be more saturated than L5 (L2={l2_state['sat']}, L5={l5_state['sat']})"
    )


@pytest.mark.asyncio
async def test_watching_l5_luma_comp_dampens_yellow_more_than_blue():
    """L5's perceptual-luminance comp scales high-luma hues (yellow/green) down
    more than low-luma hues (blue/red). Tested at moderate-bright inputs
    where the comp visibly differentiates before the L5 cap clamps both."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])

    # High-luma yellow should be damped more than low-luma blue.
    for _ in range(20):
        await sync.apply_color("5", 160, 160, 0, mode="watching")
    yellow_bri = hue.last_for("5")["bri"]

    # Same channel intensity, low-luma blue receives less compensation.
    hue2 = _FakeHue()
    sync2 = ss.ScreenSyncService(hue_service=hue2, target_light_ids=["2", "5"])
    _prime_gaming(sync2, "evening")
    for _ in range(20):
        await sync2.apply_color("5", 0, 0, 160, mode="watching")
    blue_bri = hue2.last_for("5")["bri"]

    # Both land within the watching L5 envelope; allow EMA convergence slack.
    assert 38 <= yellow_bri <= 76
    assert 38 <= blue_bri <= 76
    # Preserve the existing compensation direction for watching.
    assert yellow_bri < blue_bri


@pytest.mark.asyncio
async def test_generic_gaming_l5_base_stays_within_period_caps():
    """L5 holds each canonical base at or below the existing period cap."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    _prime_gaming(sync, "day")

    # Different periods resolve different bases; the sample cannot add dynamics.
    for _ in range(20):
        await sync.apply_color("5", 0, 0, 255, mode="gaming", period="day")
    day_bri = hue.last_for("5")["bri"]

    # Evening base is also 75, below its period-specific cap.
    hue2 = _FakeHue()
    sync2 = ss.ScreenSyncService(hue_service=hue2, target_light_ids=["2", "5"])
    _prime_gaming(sync2, "evening")
    for _ in range(20):
        await sync2.apply_color("5", 0, 0, 255, mode="gaming", period="evening")
    evening_bri = hue2.last_for("5")["bri"]

    # The composed schedule may change the authored L5 role by period.
    assert day_bri == resolve_activity_state("gaming", "day")["5"]["bri"]
    assert evening_bri == resolve_activity_state("gaming", "evening")["5"]["bri"]




@pytest.mark.asyncio
async def test_watching_desk_night_dark_frame_gets_small_floor_lift():
    """Desk watching should not let dark frames drag L2 to projector-dim levels."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    for _ in range(30):
        await sync.apply_color("2", 0, 0, 0, mode="watching", period="night")
    non_desk = hue.last_for("2")["bri"]

    hue2 = _FakeHue()
    sync2 = ss.ScreenSyncService(hue_service=hue2, target_light_ids=["2", "5"])
    for _ in range(30):
        await sync2.apply_color(
            "2", 0, 0, 0, mode="watching", zone="desk", period="night",
        )
    desk = hue2.last_for("2")["bri"]

    assert 9 <= non_desk <= 11
    assert 28 <= desk <= 31
    assert desk > non_desk

@pytest.mark.parametrize(
    ("period", "light_id", "cap", "floor"),
    [
        ("evening", "2", 40, 15),
        ("evening", "5", 22, 10),
        ("night", "2", 30, 10),
        ("night", "5", 18, 8),
        ("late_night", "2", 25, 8),
        ("late_night", "5", 15, 6),
    ],
)
def test_watching_non_desk_projector_envelope(period, light_id, cap, floor):
    sync = ss.ScreenSyncService(_FakeHue(), target_light_ids=["2", "5"])

    # Unknown-not-Desk and Bed-without-posture must both fail into the same
    # provisional projector-safe envelope. Desktop Bed intentionally carries no
    # posture today, so requiring reclined/upright would never activate it.
    for zone in (None, "bed", "couch"):
        assert sync.get_cap("watching", light_id, zone, None, period) == cap
        assert sync.get_floor(
            "watching", light_id, zone=zone, posture=None, period=period,
        ) == floor


def test_non_desk_lower_runtime_cap_is_not_ambient_lifted():
    sync = ss.ScreenSyncService(_FakeHue(), target_light_ids=["2"])
    sync.set_cap_override("watching", "bed", "reclined", 10)

    cap = sync.get_cap(
        "watching", "2", "bed", "reclined", "evening",
        lux_multiplier=1.4, weather_condition="rain",
    )
    floor = sync.get_floor(
        "watching", "2", zone="bed", posture="reclined", period="evening",
        lux_multiplier=1.4, weather_condition="rain",
    )
    assert cap == 10
    assert floor == 10


def test_unknown_bed_keeps_selected_limits_without_raising_ordinary_brightness():
    sync = ss.ScreenSyncService(_FakeHue(), target_light_ids=["2", "5"])
    periods = ("day", "evening", "night", "late_night")

    def caps(zone):
        return [sync.get_cap("watching", "2", zone, None, period) for period in periods]

    ordinary, desk = caps("bed"), caps("desk")
    for value in (24, 25, 26, 90):
        sync.set_cap_override("watching", "bed", "reclined", value)
        assert caps("bed") == [min(value, prior) for prior in ordinary]
        assert caps("desk") == desk
    sync.set_cap_override("watching", "bed", "upright", 12)
    assert caps("bed") == [12] * 4


def test_non_desk_static_bed_cap_is_not_ambient_lifted():
    sync = ss.ScreenSyncService(_FakeHue(), target_light_ids=["2"])

    assert sync.get_cap(
        "watching", "2", "bed", "reclined", "evening",
        lux_multiplier=1.4, weather_condition="rain",
    ) == 25


def test_gaming_desk_l5_cap_uses_shared_fixture_comfort_ceiling():
    sync = ss.ScreenSyncService(_FakeHue(), target_light_ids=["2", "5"])

    assert sync.get_cap("gaming", "5", "desk", None, "day") == 56
    assert sync.get_cap("gaming", "5", "desk", None, "evening") == 46



def test_watching_desk_preserves_brighter_monitor_envelope():
    sync = ss.ScreenSyncService(_FakeHue(), target_light_ids=["2", "5"])

    assert sync.get_cap("watching", "2", "desk", None, "evening") == 140
    assert sync.get_cap("watching", "2", "desk", None, "night") == 110
    assert sync.get_cap("watching", "2", "desk", None, "late_night") == 80


@pytest.mark.asyncio
async def test_watching_projector_cap_is_hard_after_ema():
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue, target_light_ids=["2"])

    # Simulate a stale bright Desk-context EMA. The old code smoothed from this
    # value and could send above the newly-lower cap for several frames.
    sync._last_bri["2"] = 120.0
    await sync.apply_color(
        "2", 255, 255, 255, mode="watching", zone=None, period="evening",
    )

    assert hue.last_for("2")["bri"] <= 40
    assert sync._last_bri["2"] <= 40


@pytest.mark.asyncio
async def test_projector_cap_plus_one_bypasses_deadband():
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue, target_light_ids=["2"])

    # Physical/cache state is one unit above the new night cap. The hard EMA
    # clamp must still produce a real corrective Hue write instead of letting
    # the normal +/-1 deadband preserve an out-of-envelope physical state.
    sync._last_bri["2"] = 31.0
    sync._last_sent_state["2"] = {"hue": 0, "sat": 0, "bri": 31}
    await sync.apply_color(
        "2", 255, 255, 255, mode="watching", zone=None, period="night",
    )

    assert hue.last_for("2")["bri"] == 30
    assert sync._last_sent_state["2"]["bri"] == 30
    assert sync._last_bri["2"] == 30


@pytest.mark.asyncio
async def test_desk_to_non_desk_transition_clamps_first_frame():
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue, target_light_ids=["2"])

    for _ in range(20):
        await sync.apply_color(
            "2", 255, 255, 255, mode="watching", zone="desk", period="evening",
        )
    assert hue.last_for("2")["bri"] > 40

    await sync.apply_color(
        "2", 255, 255, 255, mode="watching", zone=None, period="evening",
    )
    assert hue.last_for("2")["bri"] <= 40
    assert sync._last_bri["2"] <= 40


@pytest.mark.asyncio
async def test_non_desk_projector_envelope_remains_dynamic():
    dark_hue = _FakeHue()
    dark_sync = ss.ScreenSyncService(dark_hue, target_light_ids=["5"])
    for _ in range(30):
        await dark_sync.apply_color(
            "5", 0, 0, 0, mode="watching", zone=None, period="night",
        )

    bright_hue = _FakeHue()
    bright_sync = ss.ScreenSyncService(bright_hue, target_light_ids=["5"])
    for _ in range(30):
        await bright_sync.apply_color(
            "5", 0, 0, 255, mode="watching", zone=None, period="night",
        )

    dark = dark_hue.last_for("5")["bri"]
    bright = bright_hue.last_for("5")["bri"]
    assert 7 <= dark <= 9
    assert dark < bright <= 18


@pytest.mark.asyncio
async def test_late_night_gaming_holds_canonical_l2_base():
    """A black frame cannot drag L2 from base brightness to the old floor."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    _prime_gaming(sync, "evening")
    _prime_gaming(sync, "late_night")

    # Pure black input must not affect the canonical output.
    for _ in range(30):
        await sync.apply_color("2", 0, 0, 0, mode="gaming", period="late_night")
    bri = hue.last_for("2")["bri"]

    # Canonical late-night L2 is 80; the old dynamic floor was 65.
    assert bri == 80, f"expected canonical late-night base 80, got {bri}"


@pytest.mark.asyncio
async def test_watching_l2_no_luma_comp():
    """L2 is NOT luma-compensated — yellow and blue settle at similar bri
    (modulo HSV value differences, which are the same for fully-saturated
    primaries at max channel = 255)."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    _prime_gaming(sync, "evening")

    for _ in range(20):
        await sync.apply_color("2", 255, 255, 0, mode="watching")
    yellow_bri = hue.last_for("2")["bri"]

    hue2 = _FakeHue()
    sync2 = ss.ScreenSyncService(hue_service=hue2, target_light_ids=["2", "5"])
    for _ in range(20):
        await sync2.apply_color("2", 0, 0, 255, mode="watching")
    blue_bri = hue2.last_for("2")["bri"]

    # Without luma comp, both fully-saturated primaries hit the same HSV v=1.0
    # and settle at the same L2 cap (240).
    assert abs(yellow_bri - blue_bri) <= 5, (
        f"L2 should not luma-compensate: yellow={yellow_bri} blue={blue_bri}"
    )


@pytest.mark.asyncio
async def test_watching_night_uses_responsive_transition_and_deadband():
    """Night watching should react promptly while skipping sub-perceptual repeats."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2"])

    for _ in range(30):
        await sync.apply_color("2", 0, 0, 0, mode="watching", period="night")
    first = hue.last_for("2")
    assert first["transitiontime"] == 15

    call_count = len(hue.calls)
    await sync.apply_color("2", 0, 0, 0, mode="watching", period="night")
    assert len(hue.calls) == call_count
    assert sync.last_color_at is not None


@pytest.mark.asyncio
async def test_watching_night_prime_respects_non_desk_projector_cap():
    """A mode-primed non-Desk frame cannot rise above the projector cap."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2"])
    sync.prime_from_mode_state(
        "watching",
        "night",
        {"2": {"on": True, "bri": 30, "ct": 454}},
    )

    await sync.apply_color("2", 255, 255, 255, mode="watching", period="night")
    state = hue.last_for("2")

    assert state["bri"] == 30
    assert state["transitiontime"] == 15
    assert sync._last_bri["2"] == pytest.approx(state["bri"], abs=1.0)


def test_watching_night_response_tuning_is_faster_than_legacy_glide():
    assert ss.ScreenSyncService._smoothing_alpha_for("watching", "night") == 0.35
    assert ss.ScreenSyncService._smoothing_alpha_for("watching", "late_night") == 0.35
    assert ss.ScreenSyncService._transitiontime_for("watching", "night") == 15


@pytest.mark.asyncio
async def test_watching_hold_extends_ownership_without_faking_color_freshness():
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])

    await sync.apply_color(
        "2", 1, 1, 100, mode="watching", source="desktop", period="night",
    )
    accepted_at = sync.last_color_at
    sync.refresh_watching_hold("desktop", ["2", "5"])

    # Only L2 has an acknowledged screen-sync state, so L5 cannot be invented
    # as held ownership just because it is present in the capability list.
    assert sync.held_owned_light_ids() == {"2"}

    stale_at = accepted_at - timedelta(seconds=ss.SCREEN_SYNC_FRESH_SECONDS + 1)
    sync._last_color_at = stale_at
    sync._last_color_at_by_light["2"] = stale_at

    assert sync.last_color_at == stale_at
    assert sync.fresh_owned_light_ids() == {"2"}
    assert sync.fresh_authoritative_state("2") == sync.authoritative_state("2")

    sync.clear_watching_hold("desktop")
    assert sync.held_owned_light_ids() == set()
    assert sync.fresh_owned_light_ids() == set()
    assert sync.fresh_authoritative_state("2") is None


@pytest.mark.asyncio
async def test_direct_writer_supersession_clears_cache_freshness_and_all_holds():
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    await sync.apply_color(
        "2", 1, 1, 100, mode="watching", source="desktop", period="night",
    )
    sync.refresh_watching_hold("desktop", ["2"])
    sync.refresh_watching_hold("laptop", ["2"])
    sync._last_daylight_state["2"] = {"ct": 333, "bri": 50}
    assert sync.fresh_authoritative_state("2") is not None

    sync.supersede_light("2")

    assert "2" not in sync._last_sent_state
    assert "2" not in sync._last_daylight_state
    assert "2" not in sync.last_color_at_by_light
    assert all(light_id != "2" for _source, light_id in sync._hold_refreshed_at)
    assert "2" not in sync.fresh_owned_light_ids()
    assert sync.fresh_authoritative_state("2") is None


@pytest.mark.asyncio
async def test_only_acknowledged_direct_write_supersedes_screen_authority(
    mock_hue, mock_hue_v2, mock_ws,
):
    from unittest.mock import AsyncMock, call
    from backend.services.automation_engine import AutomationEngine

    engine = AutomationEngine(mock_hue, mock_hue_v2, mock_ws)
    engine._current_mode = "relax"
    sync = ss.ScreenSyncService(hue_service=mock_hue, target_light_ids=["2"])
    engine._screen_sync = sync
    sync._last_sent_state["2"] = {"hue": 1, "sat": 2, "bri": 3}
    sync._record_source_write("desktop", "2")
    mock_hue.set_light = AsyncMock(side_effect=[False, True])
    target = {"on": True, "ct": 330, "bri": 100}

    failed = await engine._apply_state({"2": target})
    assert failed.failed == {"2"}
    assert sync.fresh_authoritative_state("2") == {
        "on": True, "hue": 1, "sat": 2, "bri": 3,
    }

    accepted = await engine._apply_state({"2": target})
    assert accepted.successful == {"2"}
    assert mock_hue.set_light.await_args_list == [call("2", target), call("2", target)]
    assert sync.fresh_authoritative_state("2") is None


def test_watching_prime_from_mode_state_seeds_hsb_when_available():
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])

    sync.prime_from_mode_state(
        "watching",
        "late_night",
        {"2": {"on": True, "bri": 110, "hue": 46920, "sat": 170}},
    )

    assert sync._last_bri["2"] == 110
    assert sync._last_hue["2"] == 46920
    assert sync._last_sat["2"] == 170
    assert sync._last_bri["5"] == 0


# -----------------------------------------------------------------------------
# Gaming-day ambient lift — lux × weather scaling on cap + floor
# -----------------------------------------------------------------------------


def test_scale_for_ambient_gaming_day_clouds_lifts_envelope():
    """Cloudy daytime gaming lifts L2's floor 130 → ~153 (1.07 lux × 1.10)."""
    out = ss.ScreenSyncService._scale_for_ambient(
        130, mode="gaming", period="day",
        lux_multiplier=1.07, weather_condition="clouds",
    )
    # 130 × 1.07 × 1.10 = 153.01 → int truncates to 153
    assert out == 153


def test_scale_for_ambient_watching_l2_now_lifts():
    """D4 task #7: watching L2 (fabric room-light) now tracks ambient too —
    the user wants the bedroom brighter when dark while watching, not just
    gaming. Bounded by the 1.40 combined ceiling."""
    out = ss.ScreenSyncService._scale_for_ambient(
        25, mode="watching", period="day",
        lux_multiplier=1.30, weather_condition="thunderstorm",
        light_id="2",
    )
    # watching-day thunderstorm = 1.10; 25 × min(1.40, 1.30 × 1.10 = 1.43) =
    # 25 × 1.40 = 35
    assert out == 35


def test_scale_for_ambient_evening_now_lifts():
    """D4 task #7: gaming evening L2 lifts — the gate is widened past day-only
    so the night-time room (when the user actually games) gets the top-up."""
    out = ss.ScreenSyncService._scale_for_ambient(
        150, mode="gaming", period="evening",
        lux_multiplier=1.20, weather_condition="rain",
        light_id="2",
    )
    # gaming-evening rain = 1.07; 150 × min(1.40, 1.20 × 1.07 = 1.284) =
    # 150 × 1.284 = 192.6 → 192
    assert out == 192

def test_scale_for_ambient_night_does_not_lift_l2():
    """Night keeps the darker mode envelope even when the bedroom reads dark."""
    out = ss.ScreenSyncService._scale_for_ambient(
        85, mode="gaming", period="night",
        lux_multiplier=1.30, weather_condition="thunderstorm",
        light_id="2",
    )
    assert out == 85


def test_scale_for_ambient_l5_excluded_from_lift():
    """L5's clear seeded-glass housing is a glare-prone point source, NOT a
    room-light lever — it is excluded from the ambient lift entirely and rides
    its static per-period caps regardless of mode/period/multiplier. This also
    closes the latent day-path gap (L5 day cap 75 × 1.40 = 105 > the 90 glare
    ceiling from build 4adce9f)."""
    for period in ("day", "evening", "night", "late_night"):
        out = ss.ScreenSyncService._scale_for_ambient(
            95, mode="gaming", period=period,
            lux_multiplier=1.30, weather_condition="thunderstorm",
            light_id="5",
        )
        assert out == 95, f"L5 must not be lifted (period={period})"


def test_scale_for_ambient_l2_ceiling_bounds_lift():
    """The 1.40 combined ceiling still bounds L2's lift so a dark-room storm
    can't run the fabric shade away (worst case lux 1.30 × weather 1.20)."""
    out = ss.ScreenSyncService._scale_for_ambient(
        150, mode="gaming", period="day",
        lux_multiplier=1.30, weather_condition="thunderstorm",
        light_id="2",
    )
    # 150 × min(1.40, 1.30 × 1.20 = 1.56) = 150 × 1.40 = 210
    assert out == 210


def test_scale_for_ambient_no_weather_uses_lux_only():
    """Clear weather (no FUNCTIONAL_WEATHER_BRIGHTNESS match) still applies lux."""
    out = ss.ScreenSyncService._scale_for_ambient(
        130, mode="gaming", period="day",
        lux_multiplier=1.20, weather_condition=None,
    )
    # 130 × 1.20 × 1.0 = 156
    assert out == 156


def test_get_floor_gaming_day_clouds_lifts_l2():
    """End-to-end check on the public get_floor entry point."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    floor = sync.get_floor(
        "gaming", "2", period="day",
        lux_multiplier=1.07, weather_condition="clouds",
    )
    # L2 gaming-day floor 130→150 (curator 6/02) × 1.07 lux × ~1.10 clouds.
    assert floor == 176


def test_get_cap_gaming_day_clouds_lifts_l2():
    """End-to-end check on get_cap — L2 cap 240 × 1.07 × 1.10 → clamped 254."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    cap = sync.get_cap(
        "gaming", "2", zone=None, posture=None, period="day",
        lux_multiplier=1.07, weather_condition="clouds",
    )
    # 240 × 1.07 × 1.10 = 282.5 → clamped to 254
    assert cap == 254


class _FakeEventLogger:
    """Records log_light_adjustment calls (syncfight-3 logging tests)."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def log_light_adjustment(self, **kwargs) -> None:
        self.calls.append(kwargs)


@pytest.mark.asyncio
async def test_screen_sync_logs_throttled_adjustment():
    """apply_color records ONE throttled light_adjustments row per light per
    interval, tagged trigger='screen_sync' with the applied values (closes
    syncfight-3); rapid repeats within the interval are throttled, and each
    light throttles independently."""
    import datetime as _dt

    hue = _FakeHue()
    elog = _FakeEventLogger()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    sync.set_event_logger(elog)

    # First synced write to L2 logs once, tagged screen_sync, with applied values.
    await sync.apply_color("2", 0, 0, 255, mode="watching", period="evening")
    assert len(elog.calls) == 1
    row = elog.calls[0]
    assert row["light_id"] == "2"
    assert row["trigger"] == "screen_sync"
    assert row["mode_at_time"] == "watching"
    assert "bri_after" in row and "hue_after" in row and "sat_after" in row

    # A rapid second write (within the interval) is throttled — still 1 row.
    await sync.apply_color("2", 0, 0, 255, mode="watching", period="evening")
    assert len(elog.calls) == 1

    # L5 throttles independently → its first write logs (now 2 total).
    await sync.apply_color("5", 0, 0, 255, mode="watching", period="evening")
    assert len(elog.calls) == 2
    assert elog.calls[1]["light_id"] == "5"

    # Backdate L2's throttle past the interval → the next L2 write logs again.
    sync._last_log_at["2"] = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(
        seconds=ss.SCREEN_SYNC_LOG_INTERVAL_S + 1
    )
    await sync.apply_color("2", 0, 0, 255, mode="watching", period="evening")
    assert len(elog.calls) == 3


@pytest.mark.asyncio
async def test_screen_sync_no_event_logger_is_safe():
    """With no event logger wired (default None), apply_color must still write
    the bridge and not error — keeps the laptop-loopback + unit-test paths working."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    _prime_gaming(sync, "evening")
    # No set_event_logger call.
    await sync.apply_color("2", 0, 0, 255, mode="gaming", period="evening")
    assert hue.last_for("2")["bri"] > 0  # the bridge write still happened


@pytest.mark.asyncio
async def test_apply_rust_brightness_holds_ember_and_dims_when_dark():
    """Rust path holds the fixed ember color and maps luma → brightness.

    Pitch-black Rust (luma≈floor input) drops L2 to the period floor; a bright
    daytime scene lifts it toward the cap. Color stays ember regardless — the
    chaotic on-screen color is not synced.
    """
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])

    # Pitch-black night frame → night floor. EMA glides hue/sat/bri from the
    # 0 prior, so drive enough frames to converge (the glide itself is the
    # desired smooth handoff from the color path; steady state is exact ember).
    for _ in range(30):
        await sync.apply_rust_brightness("2", luma=5, period="night")
    dark = hue.last_for("2")
    assert abs(dark["hue"] - ss.RUST_EMBER_HUE) <= 5
    assert abs(dark["sat"] - ss.RUST_EMBER_SAT) <= 2
    assert abs(dark["bri"] - ss.RUST_BRI_ENVELOPE["2"]["night"][0]) <= 2, dark["bri"]

    # Bright daytime frame → day cap.
    for _ in range(30):
        await sync.apply_rust_brightness("2", luma=200, period="day")
    bright = hue.last_for("2")
    assert abs(bright["bri"] - ss.RUST_BRI_ENVELOPE["2"]["day"][1]) <= 2, bright["bri"]
    # Still ember — never the screen color.
    assert abs(bright["hue"] - ss.RUST_EMBER_HUE) <= 5


@pytest.mark.asyncio
async def test_apply_rust_brightness_l5_subordinate_to_l2():
    """L5 must dim WITH L2 and stay below it at the same luma/period — the
    fix for the static-L5-towers-over-dimming-L2 glare-pop (2026-06-08)."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    for period in ("day", "night", "late_night"):
        # Same bright scene to both lamps — converge each.
        for _ in range(30):
            await sync.apply_rust_brightness("2", luma=180, period=period)
            await sync.apply_rust_brightness("5", luma=180, period=period)
        assert hue.last_for("5")["bri"] < hue.last_for("2")["bri"], period
        # Same dark scene — L5 still ≤ L2 (both floor, L5's floor is lower).
        for _ in range(30):
            await sync.apply_rust_brightness("2", luma=4, period=period)
            await sync.apply_rust_brightness("5", luma=4, period=period)
        assert hue.last_for("5")["bri"] <= hue.last_for("2")["bri"], period


@pytest.mark.asyncio
async def test_apply_rust_brightness_unknown_light_is_noop():
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2"])
    await sync.apply_rust_brightness("5", luma=100, period="day")  # 5 not a target
    assert hue.calls == []


@pytest.mark.asyncio
async def test_rust_config_partial_merge_and_validation():
    """Runtime Rust knob: partial PUT merges, validates, and drives apply."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])

    base = sync.get_rust_config()
    assert base["envelope"]["2"]["night"] == list(ss.RUST_BRI_ENVELOPE["2"]["night"])
    assert base["ember"]["hue"] == ss.RUST_EMBER_HUE

    # Partial: bump only L2 night; everything else untouched.
    out = sync.apply_rust_config({"envelope": {"2": {"night": [50, 170]}}})
    assert out["envelope"]["2"]["night"] == [50, 170]
    assert out["envelope"]["2"]["day"] == base["envelope"]["2"]["day"]
    assert out["envelope"]["5"]["night"] == base["envelope"]["5"]["night"]

    # Validation: floor>cap swaps; unknown light/period ignored; clamps.
    out = sync.apply_rust_config(
        {"envelope": {"2": {"day": [240, 30]}, "9": {"night": [1, 2]},
                      "5": {"noon": [1, 2]}}}
    )
    assert out["envelope"]["2"]["day"] == [30, 240]
    assert "9" not in out["envelope"]
    assert "noon" not in out["envelope"]["5"]

    # luma dark<bright enforced.
    out = sync.apply_rust_config({"luma": {"dark": 100, "bright": 50}})
    assert out["luma"]["dark"] == 100 and out["luma"]["bright"] == 101

    # The live knob actually drives apply_rust_brightness.
    for _ in range(40):
        await sync.apply_rust_brightness("2", luma=255, period="night")
    assert abs(hue.last_for("2")["bri"] - 170) <= 3


@pytest.mark.asyncio
async def test_generic_gaming_full_spectrum_samples_keep_canonical_state_and_bri():
    """Dark/red/green/blue samples cannot sweep generic gaming output."""
    expected = resolve_activity_state("gaming", "day")
    samples = ((0, 0, 0), (255, 0, 0), (0, 255, 0), (0, 0, 255))

    for sample in samples:
        hue = _FakeHue()
        sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
        _prime_gaming(sync, "day", expected)
        await sync.apply_color("2", *sample, mode="gaming", period="day")
        await sync.apply_color("5", *sample, mode="gaming", period="day")

        l2 = hue.last_for("2")
        l5 = hue.last_for("5")
        assert l2["ct"] == expected["2"]["ct"] == 286
        assert l2["bri"] == expected["2"]["bri"]
        assert "hue" not in l2 and "sat" not in l2
        assert l5["ct"] == expected["5"]["ct"] == 286
        assert l5["bri"] == expected["5"]["bri"]
        assert "hue" not in l5 and "sat" not in l5


@pytest.mark.asyncio
async def test_generic_gaming_consumes_primed_composed_state():
    """ScreenSync never resolves a Gaming policy on a frame."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["5"])
    _prime_gaming(sync, "day", {"5": {"on": True, "bri": 200, "hue": 12345, "sat": 111}})
    await sync.apply_color("5", 0, 255, 0, mode="gaming", period="day")

    state = hue.last_for("5")
    assert (state["hue"], state["sat"]) == (12345, 111)
    assert state["bri"] == 200


@pytest.mark.asyncio
async def test_gaming_profile_and_schedule_reprime_replace_the_next_frame_target():
    """No frame may flash back to the prior generic/profile target."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2"])
    weekday = {"2": {"on": True, "bri": 205, "ct": 250}}
    weekend = {"2": {"on": True, "bri": 185, "hue": 5500, "sat": 145}}
    game_b = {"2": {"on": True, "bri": 155, "hue": 42000, "sat": 120}}

    _prime_gaming(sync, "day", weekday)
    await sync.apply_color("2", 1, 2, 3, mode="gaming", period="day")
    _prime_gaming(sync, "day", weekend)
    await sync.apply_color("2", 4, 5, 6, mode="gaming", period="day")
    _prime_gaming(sync, "night", game_b)
    await sync.apply_color("2", 7, 8, 9, mode="gaming", period="night")

    writes = [state for light_id, state in hue.calls if light_id == "2"]
    assert writes[-2]["hue"] == 5500
    assert writes[-1]["hue"] == 42000
    assert all(write.get("bri") != 240 for write in writes[1:])


@pytest.mark.asyncio
async def test_unprimed_gaming_frame_fails_safe_without_claiming_ownership():
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2"])

    await sync.apply_color("2", 255, 0, 0, mode="gaming", period="day")

    assert hue.calls == []
    assert sync.fresh_owned_light_ids() == set()


@pytest.mark.asyncio
async def test_generic_gaming_repeated_samples_dedupe_but_refresh_ownership():
    """Different frames do not rewrite Hue, but each report keeps sync fresh."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2"])
    _prime_gaming(sync, "day")

    await sync.apply_color("2", 255, 0, 0, mode="gaming", source="desktop", period="day")
    first_stamp = sync.last_color_at
    await sync.apply_color("2", 0, 255, 0, mode="gaming", source="desktop", period="day")
    await sync.apply_color("2", 0, 0, 255, mode="gaming", source="desktop", period="day")

    assert len(hue.calls) == 1
    assert sync.last_source == "desktop"
    assert sync.last_color_at is not None
    assert first_stamp is not None and sync.last_color_at >= first_stamp


@pytest.mark.asyncio
@pytest.mark.parametrize("period", ("day", "evening", "night", "late_night"))
async def test_generic_gaming_brightness_matches_base_bounded_by_cap(period):
    """Every period holds canonical brightness unless the fixture cap is lower."""
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    base = resolve_activity_state("gaming", period)
    _prime_gaming(sync, period, base)

    for light_id in ("2", "5"):
        await sync.apply_color(
            light_id, 0, 0, 0, mode="gaming", period=period
        )
        state = hue.last_for(light_id)
        assert state["bri"] == base[light_id]["bri"]
        assert state["bri"] > 0

@pytest.mark.asyncio
@pytest.mark.parametrize("lux", [0.85, 1.0, 1.3])
async def test_evening_neutral_pair_then_night_color_370(lux):
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    for period in ("day", "evening"):
        for light in ("2", "5"):
            assert await sync.apply_watching_daylight(light, zone="desk", period=period, lux_multiplier=lux)
        l2, l5 = hue.last_for("2"), hue.last_for("5")
        assert l2["bri"] >= (110 if period == "evening" else 102)
        assert l5["bri"] < l2["bri"]
        assert "hue" not in l2 and "sat" not in l5
        if period == "evening":
            assert l2["ct"] == resolve_activity_state("watching", period)["2"]["ct"]
            assert l5["bri"] <= 30
    previous = len(hue.calls)
    for light in ("2", "5"):
        assert await sync.apply_watching_daylight(light, zone="desk", period="evening", lux_multiplier=lux)
    assert len(hue.calls) == previous
    assert await sync.apply_color("2", 30, 220, 40, "watching", zone="desk", period="night")
    assert "hue" in hue.last_for("2") and "ct" not in hue.last_for("2")
    assert await sync.apply_watching_daylight("2", zone="desk", period="evening", lux_multiplier=lux)
    assert "ct" in hue.last_for("2") and "hue" not in hue.last_for("2")


@pytest.mark.asyncio
async def test_evening_desk_neutral_respects_lower_runtime_cap_370():
    hue = _FakeHue()
    sync = ss.ScreenSyncService(hue_service=hue, target_light_ids=["2", "5"])
    assert await sync.apply_watching_daylight(
        "2", zone="desk", posture="upright", period="evening",
        lux_multiplier=0.85,
    )
    assert hue.last_for("2")["bri"] == 110
    for cap in (109, 80):
        sync.set_cap_override("watching", "desk", "upright", cap)
        assert await sync.apply_watching_daylight(
            "2", zone="desk", posture="upright", period="evening",
            lux_multiplier=0.85,
        )
        assert hue.last_for("2")["bri"] == cap
        assert "hue" not in hue.last_for("2")


@pytest.mark.asyncio
@pytest.mark.parametrize("field,value", [
    ("reclined_sync_cap", 24), ("reclined_sync_cap", 25), ("reclined_sync_cap", 26),
    ("upright_sync_cap", 59), ("upright_sync_cap", 60), ("upright_sync_cap", 61),
])
async def test_explicit_projector_limits_survive_partial_update_and_reload(monkeypatch, field, value):
    from types import SimpleNamespace
    from backend.api.routes import automation as api

    def fresh():
        return ss.ScreenSyncService(_FakeHue(), target_light_ids=["2", "5"])

    def ceiling(sync):
        return sync.get_cap("watching", "2", "bed", None, "day")

    saved = dict(api.WATCHING_POSTURE_DEFAULTS)

    async def load(key):
        assert key == api.WATCHING_POSTURE_KEY
        return dict(saved)

    async def save(key, data):
        assert key == api.WATCHING_POSTURE_KEY
        saved.update(data)

    monkeypatch.setattr(api, "load_setting", load)
    monkeypatch.setattr(api, "save_setting", save)
    live = fresh()
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(screen_sync=live)))
    # An old record populated with defaults or an unrelated adjustment cannot
    # establish a location-only ceiling.
    await api.update_watching_posture({"reclined_l1_night": 20}, request)
    assert ceiling(live) == ceiling(fresh()) > 61
    result = await api.update_watching_posture({field: value}, request)
    assert ceiling(live) == value
    assert result["config"] == await api.get_watching_posture()
    assert set(result["config"]) == set(api.WATCHING_POSTURE_DEFAULTS)
    await api.update_watching_posture({"reclined_l1_night": 15}, request)
    reboot = fresh()
    api.apply_watching_posture(saved, reboot, None)
    assert ceiling(reboot) == ceiling(live) == value
    for lamp, zone in [("5", "bed"), ("2", "desk"), ("2", "couch"), ("2", None)]:
        assert reboot.get_cap("watching", lamp, zone, None, "day") == fresh().get_cap(
            "watching", lamp, zone, None, "day",
        )
    assert not live._hue.calls


def test_legacy_watch_limits_only_distinct_values_bound_bed():
    from backend.api.routes import automation as api

    ordinary = ss.ScreenSyncService(_FakeHue(), target_light_ids=["2", "5"]).get_cap(
        "watching", "2", "bed", None, "day",
    )
    for config, expected in [
        (None, ordinary), (dict(api.WATCHING_POSTURE_DEFAULTS), ordinary),
        ({**api.WATCHING_POSTURE_DEFAULTS, "upright_sync_cap": 36}, 36),
        ({"reclined_sync_cap": 12}, 12),
    ]:
        sync = ss.ScreenSyncService(_FakeHue(), target_light_ids=["2", "5"])
        api.apply_watching_posture(config, sync, None)
        assert sync.get_cap("watching", "2", "bed", None, "day") == expected


@pytest.mark.asyncio
async def test_partial_watching_save_preserves_other_stored_fields_privately(db_engine, monkeypatch):
    """A partial update owns only its public fields and internal selection history."""
    from types import SimpleNamespace

    from sqlalchemy.ext.asyncio import async_sessionmaker

    from backend.api.routes import automation as api, routines

    monkeypatch.setattr(
        routines, "async_session", async_sessionmaker(db_engine, expire_on_commit=False),
    )
    key = api.WATCHING_POSTURE_KEY
    other = {"inherited": [2, 5]}
    await routines.save_setting(key, {"unrelated": other})
    sync = ss.ScreenSyncService(_FakeHue(), target_light_ids=["2", "5"])
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(screen_sync=sync)))
    response = await api.update_watching_posture({
        "reclined_sync_cap": 25, "unrelated": {}, "unexpected": 9,
        "_selected_sync_caps": ["upright_sync_cap"],
    }, request)
    assert response["config"] == await api.get_watching_posture()
    assert set(response["config"]) == set(api.WATCHING_POSTURE_DEFAULTS)
    await api.update_watching_posture({"reclined_l1_night": 26}, request)
    saved = await routines.load_setting(key)
    assert saved.get("unrelated") == other
    assert "unexpected" not in saved
    assert saved["_selected_sync_caps"] == ["reclined_sync_cap"]
    restored = ss.ScreenSyncService(_FakeHue(), target_light_ids=["2", "5"])
    api.apply_watching_posture(saved, restored, None)
    assert restored.get_cap("watching", "2", "bed", None, "day") == 25
    assert not sync._hue.calls and not restored._hue.calls


@pytest.mark.asyncio
@pytest.mark.parametrize("disconnect", [False, True])
async def test_overlapping_watching_edits_survive_restart(db_engine, monkeypatch, disconnect):
    import asyncio
    from types import SimpleNamespace

    from sqlalchemy.ext.asyncio import async_sessionmaker

    from backend.api.routes import automation as api, routines

    monkeypatch.setattr(routines, "async_session", async_sessionmaker(db_engine))
    monkeypatch.setattr(api, "_watching_lock", asyncio.Lock(), raising=False)
    started, resume = asyncio.Event(), asyncio.Event()

    async def save(key, value):
        if not started.is_set():
            started.set()
            await resume.wait()
        await routines.save_setting(key, value)

    monkeypatch.setattr(api, "save_setting", save)
    sync = ss.ScreenSyncService(_FakeHue(), target_light_ids=["2", "5"])
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(screen_sync=sync)))
    first = asyncio.create_task(api.update_watching_posture({"reclined_sync_cap": 25}, request))
    await asyncio.wait_for(started.wait(), 2)
    if disconnect:
        first.cancel()
    second = asyncio.create_task(api.update_watching_posture({"upright_sync_cap": 19}, request))
    await asyncio.sleep(0)
    resume.set()
    if disconnect:
        with pytest.raises(asyncio.CancelledError):
            await first
    else:
        await first
    await second
    saved = await routines.load_setting(api.WATCHING_POSTURE_KEY)
    assert saved["_selected_sync_caps"] == ["reclined_sync_cap", "upright_sync_cap"]
    restored = ss.ScreenSyncService(_FakeHue(), target_light_ids=["2", "5"])
    api.apply_watching_posture(saved, restored, None)
    for service in (sync, restored):
        assert service.get_cap("watching", "2", "bed", "reclined", "day") == 25
        assert service.get_cap("watching", "2", "bed", "upright", "day") == 19
        assert not service._hue.calls
