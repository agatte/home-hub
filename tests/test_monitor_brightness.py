from __future__ import annotations

from datetime import datetime, timedelta
from enum import Enum
from types import SimpleNamespace

import pytest

from backend.services.pc_agent import monitor_brightness as mb


class _FakeVCP:
    def __init__(
        self,
        *,
        current: int = 29,
        maximum: int = 50,
        raw_caps: str = "",
        supported: bool = True,
        apply_write: bool = True,
    ) -> None:
        self.current = current
        self.maximum = maximum
        self.raw_caps = raw_caps
        self.supported = supported
        self.apply_write = apply_write
        self.set_calls: list[tuple[int, int]] = []

    def get_vcp_feature(self, code: int):
        assert code == 0x10
        if not self.supported:
            raise RuntimeError("synthetic VCP read failure")
        return self.current, self.maximum

    def set_vcp_feature(self, code: int, value: int) -> None:
        assert code == 0x10
        if not self.supported:
            raise RuntimeError("synthetic VCP write failure")
        self.set_calls.append((code, value))
        if self.apply_write:
            self.current = value

    def get_vcp_capabilities(self) -> str:
        return self.raw_caps


class _FakeGainVCP:
    def __init__(self, *, fail_once_code: int | None = None) -> None:
        self.values = {
            0x10: [25, 50],
            0x16: [50, 100],
            0x18: [50, 100],
            0x1A: [50, 100],
        }
        self.fail_once_code = fail_once_code
        self.set_calls: list[tuple[int, int]] = []

    def get_vcp_feature(self, code: int):
        current, maximum = self.values[code]
        return current, maximum

    def set_vcp_feature(self, code: int, value: int) -> None:
        self.set_calls.append((code, value))
        if self.fail_once_code == code:
            self.fail_once_code = None
            raise RuntimeError("synthetic gain write failure")
        self.values[code][0] = value

    def get_vcp_capabilities(self) -> str:
        return ""


class _FakeMonitor:
    def __init__(self, *, structured_caps=None, structured_error=None, vcp=None) -> None:
        self.structured_caps = structured_caps or {}
        self.structured_error = structured_error
        self.vcp = vcp or _FakeVCP()
        self.set_presets: list[object] = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get_vcp_capabilities(self):
        if self.structured_error is not None:
            raise self.structured_error
        return self.structured_caps

    def set_color_preset(self, preset) -> None:
        self.set_presets.append(preset)


@pytest.fixture(autouse=True)
def isolated_monitors(monkeypatch) -> None:
    def unexpected_probe():
        pytest.fail("Monitor access requires a fake monitor")

    monkeypatch.setattr(mb, "_HAS_MC", True)
    monkeypatch.setattr(mb, "monitorcontrol", SimpleNamespace(get_monitors=unexpected_probe))
    monkeypatch.setattr(mb, "_PRIMARY_MONITOR_INDEX", None)
    monkeypatch.setattr(mb, "_PRIMARY_LUMINANCE_MAX", None)


def test_brightness_scale_helpers_support_non_100_vcp_range():
    assert mb._raw_to_percent(29, 50) == 58
    assert mb._percent_to_raw(80, 50) == 40
    assert mb._percent_to_raw(100, 50) == 50
    assert mb._percent_to_raw(0, 50) == 0


def test_primary_luminance_max_reads_and_caches_monitor_vcp(monkeypatch):
    monitor = _FakeMonitor(vcp=_FakeVCP(current=29, maximum=50))
    fake_mc = SimpleNamespace(get_monitors=lambda: [monitor])
    monkeypatch.setattr(mb, "monitorcontrol", fake_mc)

    assert mb._primary_luminance_max() == 50
    monitor.vcp.maximum = 80
    assert mb._primary_luminance_max() == 50


def test_selector_skips_non_ddc_projector_and_selects_samsung_handle(monkeypatch):
    projector = _FakeMonitor(vcp=_FakeVCP(supported=False))
    samsung = _FakeMonitor(vcp=_FakeVCP(current=25, maximum=50))
    monkeypatch.setattr(
        mb, "monitorcontrol", SimpleNamespace(get_monitors=lambda: [projector, samsung])
    )

    assert mb._primary_monitor_index() == 1
    assert mb.get_current_brightness() == 50


def test_selector_refuses_ambiguous_multiple_ddc_monitors(monkeypatch):
    first = _FakeMonitor(vcp=_FakeVCP(current=20, maximum=50))
    second = _FakeMonitor(vcp=_FakeVCP(current=25, maximum=50))
    monkeypatch.setattr(mb, "monitorcontrol", SimpleNamespace(get_monitors=lambda: [first, second]))

    assert mb._primary_monitor_index() is None
    assert mb.set_brightness(40) is False
    assert first.vcp.set_calls == []
    assert second.vcp.set_calls == []


@pytest.mark.parametrize("connected", [False, True])
def test_cached_selection_refuses_a_second_ddc_responder(monkeypatch, connected):
    first = _FakeMonitor(vcp=_FakeGainVCP())
    second = _FakeMonitor(vcp=_FakeVCP(supported=False))
    monitors = [first, second] if connected else [first]
    monkeypatch.setattr(mb, "monitorcontrol", SimpleNamespace(get_monitors=lambda: monitors))
    assert mb.get_current_brightness() == 50

    if not connected:
        monitors.append(second)
    second.vcp.supported = True
    assert mb.set_brightness(60) is False
    assert mb.set_rgb_gain_warmth("night") is False
    assert mb.set_color_preset("day") is False
    assert mb.get_current_brightness() is None
    assert first.vcp.set_calls == second.vcp.set_calls == []
    assert first.set_presets == second.set_presets == []
    assert mb._PRIMARY_MONITOR_INDEX is mb._PRIMARY_LUMINANCE_MAX is None

    monitors[:] = [_FakeMonitor(vcp=_FakeVCP(maximum=80))]
    assert mb.set_brightness(50)
    assert monitors[0].vcp.set_calls == [(0x10, 40)]


def test_transient_luminance_probe_failure_is_not_cached_and_write_is_deferred(monkeypatch):
    calls = 0
    monitor = _FakeMonitor(vcp=_FakeVCP(current=29, maximum=50))

    def get_monitors():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("transient DDC probe failure")
        return [monitor]

    monkeypatch.setattr(mb, "monitorcontrol", SimpleNamespace(get_monitors=get_monitors))

    assert mb.set_brightness(20) is False
    assert monitor.vcp.set_calls == []
    assert mb._PRIMARY_MONITOR_INDEX is None
    assert mb._PRIMARY_LUMINANCE_MAX is None

    assert mb.set_brightness(20) is True
    assert monitor.vcp.set_calls == [(0x10, 10)]
    assert mb._PRIMARY_MONITOR_INDEX == 0
    assert mb._PRIMARY_LUMINANCE_MAX == 50


def test_get_current_brightness_returns_normalized_percent(monkeypatch):
    monitor = _FakeMonitor(vcp=_FakeVCP(current=29, maximum=50))
    monkeypatch.setattr(mb, "monitorcontrol", SimpleNamespace(get_monitors=lambda: [monitor]))

    assert mb.get_current_brightness() == 58


def test_set_brightness_scales_to_native_range_and_verifies(monkeypatch):
    monitor = _FakeMonitor(vcp=_FakeVCP(current=29, maximum=50, apply_write=True))
    monkeypatch.setattr(mb, "monitorcontrol", SimpleNamespace(get_monitors=lambda: [monitor]))

    assert mb.set_brightness(80) is True
    assert monitor.vcp.set_calls == [(0x10, 40)]
    assert monitor.vcp.current == 40


def test_set_brightness_returns_false_when_monitor_ignores_write(monkeypatch):
    monitor = _FakeMonitor(vcp=_FakeVCP(current=29, maximum=50, apply_write=False))
    monkeypatch.setattr(mb, "monitorcontrol", SimpleNamespace(get_monitors=lambda: [monitor]))
    monkeypatch.setattr(mb, "BRIGHTNESS_VERIFY_DELAY_S", 0.0)

    assert mb.set_brightness(80) is False
    assert monitor.vcp.set_calls == [(0x10, 40)]


def test_brightness_does_not_verify_against_a_replacement_monitor(monkeypatch):
    selected = _FakeMonitor(vcp=_FakeVCP(current=35, maximum=100, apply_write=False))
    replacement = _FakeMonitor(vcp=_FakeVCP(current=80, maximum=200))

    def monitors():
        return [replacement if selected.vcp.set_calls else selected]

    monkeypatch.setattr(mb, "monitorcontrol", SimpleNamespace(get_monitors=monitors))
    monkeypatch.setattr(mb, "BRIGHTNESS_VERIFY_DELAY_S", 0.0)
    assert mb.get_current_brightness() == 35
    assert mb.set_brightness(80) is False
    assert selected.vcp.set_calls == [(0x10, 80)]
    assert replacement.vcp.set_calls == []
    assert mb.get_current_brightness() == 40


def test_brightness_rejects_a_changed_range_during_verification(monkeypatch):
    monitor = _FakeMonitor(vcp=_FakeVCP(current=35, maximum=100))
    write = monitor.vcp.set_vcp_feature

    def change_range(code, value):
        write(code, value)
        monitor.vcp.maximum = 200

    monitor.vcp.set_vcp_feature = change_range
    monkeypatch.setattr(mb, "monitorcontrol", SimpleNamespace(get_monitors=lambda: [monitor]))
    monkeypatch.setattr(mb, "BRIGHTNESS_VERIFY_DELAY_S", 0.0)
    assert mb.set_brightness(80) is False
    assert monitor.vcp.set_calls == [(0x10, 80)]
    assert mb.get_current_brightness() == 40


def test_failed_brightness_write_is_not_claimed_by_reconciler(monkeypatch):
    reconciler = mb.Reconciler()
    monkeypatch.setattr(mb, "get_current_brightness", lambda: 58)
    monkeypatch.setattr(mb, "set_brightness", lambda _target: False)
    monkeypatch.setattr(mb, "set_color_temperature", lambda _period: False)
    monkeypatch.setattr(mb.time, "time", lambda: 100.0)

    result = reconciler.reconcile("watching", "day", None, None)

    assert result == ("brightness_failed", "color_failed")
    assert reconciler._last_applied_brightness is None
    assert reconciler._manual_override_until == 0.0


def test_parse_samsung_raw_capability_color_presets():
    if mb.ColorPreset is None:
        pytest.skip("monitorcontrol not installed")
    raw = (
        "(prot(monitor)type(lcd)model(LEMON25)"
        "vcp(02 04 05 08 10 12 14(05 08 0B 0C) 16 18 1A 52 60(11 0F ) "
        "62 87 8D CC mswhql(1)mccs_ver(2.0)))"
    )

    assert mb._parse_color_presets_from_raw_capabilities(raw) == [
        mb.ColorPreset.COLOR_TEMP_6500K,
        mb.ColorPreset.COLOR_TEMP_9300K,
        mb.ColorPreset.COLOR_TEMP_USER1,
        mb.ColorPreset.COLOR_TEMP_USER2,
    ]


def test_supported_color_presets_falls_back_to_raw_vendor_caps(monkeypatch):
    if mb.ColorPreset is None:
        pytest.skip("monitorcontrol not installed")
    raw = "(vcp(10 12 14(05 08 0B 0C) mswhql(1)))"
    monitor = _FakeMonitor(
        structured_error=ValueError("invalid literal for int() with base 16: 'mswhql'"),
        vcp=_FakeVCP(raw_caps=raw),
    )
    monkeypatch.setattr(mb, "monitorcontrol", SimpleNamespace(get_monitors=lambda: [monitor]))

    assert mb._supported_color_presets() == [
        mb.ColorPreset.COLOR_TEMP_6500K,
        mb.ColorPreset.COLOR_TEMP_9300K,
        mb.ColorPreset.COLOR_TEMP_USER1,
        mb.ColorPreset.COLOR_TEMP_USER2,
    ]


def test_5000k_does_not_silently_fall_back_to_6500k():
    if mb.ColorPreset is None:
        pytest.skip("monitorcontrol not installed")
    supported = [
        mb.ColorPreset.COLOR_TEMP_6500K,
        mb.ColorPreset.COLOR_TEMP_9300K,
        mb.ColorPreset.COLOR_TEMP_USER1,
        mb.ColorPreset.COLOR_TEMP_USER2,
    ]
    assert mb._resolve_preset("COLOR_TEMP_6500K", supported) == mb.ColorPreset.COLOR_TEMP_6500K
    assert mb._resolve_preset("COLOR_TEMP_5000K", supported) is None


@pytest.mark.parametrize("new_maximum", [100, 200])
def test_color_preset_requires_support_on_the_selected_monitor(monkeypatch, new_maximum):
    class Preset(Enum):
        COLOR_TEMP_6500K = 5

    preset = Preset.COLOR_TEMP_6500K
    selected = _FakeMonitor(
        structured_caps={"color_presets": [preset]}, vcp=_FakeVCP(maximum=100),
    )
    monitors = [selected]
    monkeypatch.setattr(mb, "ColorPreset", Preset)
    monkeypatch.setattr(mb, "monitorcontrol", SimpleNamespace(get_monitors=lambda: monitors))
    assert mb._supported_color_presets() == [preset]

    replacement = _FakeMonitor(vcp=_FakeVCP(maximum=new_maximum))
    monitors[:] = [replacement]
    assert mb.set_color_preset("day") is False
    assert selected.set_presets == replacement.set_presets == []
    replacement.structured_caps = {"color_presets": [preset]}
    assert mb.set_color_preset("day") is True
    assert replacement.set_presets == [preset]


def test_set_color_preset_targets_selected_ddc_monitor_only(monkeypatch):
    if mb.ColorPreset is None:
        pytest.skip("monitorcontrol not installed")
    projector = _FakeMonitor(vcp=_FakeVCP(supported=False))
    samsung = _FakeMonitor(structured_caps={"color_presets": [mb.ColorPreset.COLOR_TEMP_6500K]})
    monkeypatch.setattr(
        mb, "monitorcontrol", SimpleNamespace(get_monitors=lambda: [projector, samsung])
    )

    assert mb.set_color_preset("day") is True
    assert projector.set_presets == []
    assert samsung.set_presets == [mb.ColorPreset.COLOR_TEMP_6500K]


def test_failed_color_attempt_stays_unapplied_and_retries_after_verify_interval(monkeypatch):
    calls: list[str] = []
    now = [100.0]
    reconciler = mb.Reconciler()
    monkeypatch.setattr(mb.time, "time", lambda: now[0])
    monkeypatch.setattr(mb, "_rgb_gain_matches_period", lambda _period: False)
    monkeypatch.setattr(mb, "set_color_temperature", lambda period: calls.append(period) or False)

    reconciler._maybe_apply_color_temperature("night")
    reconciler._maybe_apply_color_temperature("night")
    now[0] += mb.COLOR_REVERIFY_INTERVAL_S
    reconciler._maybe_apply_color_temperature("night")

    assert calls == ["night", "night"]
    assert reconciler._last_attempted_period_for_color == "night"
    assert reconciler._last_applied_period_for_color is None


def test_color_reverify_repairs_gain_drift_without_period_change(monkeypatch):
    calls: list[str] = []
    matches = [True, False]
    now = [100.0]
    reconciler = mb.Reconciler()
    monkeypatch.setattr(mb.time, "time", lambda: now[0])
    monkeypatch.setattr(mb, "_rgb_gain_matches_period", lambda _period: matches.pop(0))
    monkeypatch.setattr(mb, "set_color_temperature", lambda period: calls.append(period) or True)

    reconciler._maybe_apply_color_temperature("late_night")
    assert calls == ["late_night"]

    now[0] += mb.COLOR_REVERIFY_INTERVAL_S
    reconciler._maybe_apply_color_temperature("late_night")
    assert calls == ["late_night"]

    now[0] += mb.COLOR_REVERIFY_INTERVAL_S
    reconciler._maybe_apply_color_temperature("late_night")
    assert calls == ["late_night", "late_night"]


def test_successful_color_attempt_marks_applied(monkeypatch):
    reconciler = mb.Reconciler()
    monkeypatch.setattr(mb, "set_color_temperature", lambda _period: True)

    reconciler._maybe_apply_color_temperature("day")

    assert reconciler._last_attempted_period_for_color == "day"
    assert reconciler._last_applied_period_for_color == "day"


@pytest.mark.parametrize("month,day", [(1, 15), (3, 8), (11, 1)])
def test_sun_cache_expires_at_local_midnight(month, day):
    midnight = datetime(2026, month, day, tzinfo=mb._INDY_TZ)
    rise = midnight.replace(hour=7)
    sunset = midnight.replace(hour=20)
    yesterday = timedelta(days=1)

    def period(now, sunrise, sundown):
        return mb._sun_aware_time_period(sunrise.timestamp(), sundown.timestamp(), now.timestamp())

    assert period(midnight.replace(minute=1), rise - yesterday, sunset - yesterday) == "late_night"
    evening = midnight.replace(hour=18)
    assert period(evening, rise, sunset) == "day"
    assert period(evening, rise - yesterday, sunset) == "evening"
    assert period(evening, rise, sunset - yesterday) == "evening"


def test_visual_comfort_curve_is_time_dominant_and_activity_bounded():
    assert mb.resolve_target("idle", "day", None, None) == 60
    assert mb.resolve_target("general", "evening", None, None) == 45
    assert mb.resolve_target("working", "night", None, None) == 35
    assert mb.resolve_target("watching", "night", None, None) == 25
    assert mb.resolve_target("working", "late_night", None, None) == 15
    assert mb.resolve_target("watching", "late_night", None, None) == 15
    assert mb.resolve_target("sleeping", "day", None, None) == 5
    for period in ("day", "evening", "night", "late_night"):
        values = [
            mb.resolve_target(mode, period, None, None)
            for mode in ("idle", "general", "working", "gaming", "watching", "relax", "social")
        ]
        assert max(values) - min(values) <= 10


@pytest.mark.parametrize(
    ("ema_lux", "baseline_lux"),
    [
        (None, None),
        (0.0, 100.0),
        (200.0, 100.0),
        (25.0, 75.0),
    ],
)
def test_late_night_screen_ceiling_is_activity_independent(ema_lux, baseline_lux):
    modes = ("idle", "general", "watching", "gaming", "working", "relax", "cooking", "social")
    targets = {
        mode: mb.resolve_target(mode, "late_night", ema_lux, baseline_lux)
        for mode in modes
    }

    assert len(set(targets.values())) == 1
    assert 5 < targets["gaming"] <= mb.TIME_PERIOD_BRIGHTNESS["late_night"]
    assert mb.resolve_target("sleeping", "late_night", ema_lux, baseline_lux) == 5


def test_late_night_activity_changes_do_not_write_brighter_or_override_manual_change(
    monkeypatch,
):
    clock = [100.0]
    brightness = [40]
    writes = []
    reconciler = mb.Reconciler()

    def set_fake_brightness(target):
        writes.append(target)
        brightness[0] = target
        return True

    monkeypatch.setattr(mb.time, "time", lambda: clock[0])
    monkeypatch.setattr(mb, "get_current_brightness", lambda: brightness[0])
    monkeypatch.setattr(mb, "set_brightness", set_fake_brightness)
    monkeypatch.setattr(reconciler, "_maybe_apply_color_temperature", lambda _period: None)

    for mode in ("watching", "gaming", "working"):
        reconciler.reconcile(mode, "late_night", None, None)
        clock[0] += 30.0

    assert writes == [15]

    # Preserve the existing hardware/manual change backoff rather than
    # fighting the user to enforce the automatic ceiling.
    brightness[0] = 20
    reconciler.reconcile("gaming", "late_night", None, None)
    assert reconciler._manual_override_until == clock[0] + mb.MANUAL_OVERRIDE_BACKOFF_S

    clock[0] += 30.0
    reconciler.reconcile("working", "late_night", None, None)
    assert writes == [15]


def test_late_night_ceiling_does_not_change_day_evening_or_night():
    assert mb.resolve_target("gaming", "day", None, None) == 65
    assert mb.resolve_target("gaming", "evening", None, None) == 50
    assert mb.resolve_target("gaming", "night", None, None) == 35
    assert mb.resolve_target("gaming", "late_night", None, None) == 15


@pytest.mark.parametrize("status", [{"calibrated": False}, {"calibrating": True}])
def test_lux_provider_drops_untrusted_readings_and_prior_cache(monkeypatch, status):
    body = {"ema_lux": 100, "baseline_lux": 80, "calibrated": True}
    response = SimpleNamespace(raise_for_status=lambda: None, json=lambda: body)
    client = SimpleNamespace(get=lambda url: response)
    monkeypatch.setattr(mb.httpx, "Client", lambda **kwargs: client)
    provider = mb.LuxProvider("http://unused")
    provider.refresh()
    assert provider.snapshot() == (100, 80)

    body.update(ema_lux=190, **status)
    provider.refresh()
    assert provider.snapshot() == (None, None)

    # Older status responses have no calibration flags.
    body = {"ema_lux": 90, "baseline_lux": 70}
    provider.refresh()
    assert provider.snapshot() == (90, 70)


def test_visual_comfort_curve_lux_only_nudges_within_ten_percent():
    assert mb.resolve_target("idle", "day", 200.0, 100.0) == 66
    assert mb.resolve_target("idle", "day", 0.0, 100.0) == 54


def test_rgb_gain_warmth_applies_and_verifies_primary_monitor(monkeypatch):
    vcp = _FakeGainVCP()
    monitor = _FakeMonitor(vcp=vcp)
    monkeypatch.setattr(mb, "monitorcontrol", SimpleNamespace(get_monitors=lambda: [monitor]))

    assert mb.set_rgb_gain_warmth("evening") is True
    assert vcp.values[0x16][0] == 50
    assert vcp.values[0x18][0] == 47
    assert vcp.values[0x1A][0] == 43


def test_rgb_gain_partial_failure_rolls_back(monkeypatch):
    vcp = _FakeGainVCP(fail_once_code=0x18)
    monitor = _FakeMonitor(vcp=vcp)
    monkeypatch.setattr(mb, "monitorcontrol", SimpleNamespace(get_monitors=lambda: [monitor]))

    assert mb.set_rgb_gain_warmth("night") is False
    assert {code: vcp.values[code][0] for code in (0x16, 0x18, 0x1A)} == {
        0x16: 50,
        0x18: 50,
        0x1A: 50,
    }


def test_color_temperature_prefers_rgb_gain_path(monkeypatch):
    monkeypatch.setattr(
        mb,
        "_read_primary_rgb_gains",
        lambda: {
            "red": (50, 100),
            "green": (50, 100),
            "blue": (50, 100),
        },
    )
    calls: list[str] = []
    monkeypatch.setattr(mb, "set_rgb_gain_warmth", lambda period: calls.append(period) or True)
    monkeypatch.setattr(
        mb,
        "set_color_preset",
        lambda _period: (_ for _ in ()).throw(AssertionError("preset fallback used")),
    )

    assert mb.set_color_temperature("late_night") is True
    assert calls == ["late_night"]
