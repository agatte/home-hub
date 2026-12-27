"""Tests for the LoL champion → bedroom-lamp color service.

The service consults the live AutomationEngine.current_mode, the
``champion_color_map`` app-setting, and writes through HueService. All
three are mocked here. Live integration ride-along belongs in a manual
post-deploy verification, not the unit suite.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any, Optional
from unittest.mock import AsyncMock, Mock

import pytest

from backend.api.schemas.automation import ActivityReport
from backend.services import lol_champion_service as lol_mod
from backend.services.lol_champion_service import (
    DEFAULT_FALLBACK_RGB,
    LoLChampionService,
    TARGET_LIGHT_IDS,
)
from backend.services.light_applicator import LightApplyResult
from backend.services.lighting_transition_boundary import LightingTransitionBoundary


class _FakeHue:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.observed = {}

    async def get_light(self, light_id: str) -> dict:
        return {"id": light_id, "reachable": True, **self.observed[light_id]}

    async def set_light(self, light_id: str, state: dict) -> bool:
        self.calls.append((light_id, state))
        self.observed.setdefault(light_id, {}).update(state)
        return True

    def last_for(self, light_id: str) -> dict:
        for lid, state in reversed(self.calls):
            if lid == light_id:
                return state
        raise KeyError(f"no call for {light_id}")


class _FakeEngine:
    def __init__(
        self, mode: str = "gaming", period: str = "night", zone: Optional[str] = None,
    ) -> None:
        self.current_mode = mode
        self._period = period
        self._zone = zone
        self.released: list[set[str]] = []
        self._last_applied_per_light: dict[str, dict] = {}
        self.reapplied = 0
        self.manual_light_overrides: set[str] = set()
        self._transit_light_overrides: dict[str, object] = {}
        self.reclaim_result: Optional[LightApplyResult] = None

    def _get_time_period(self) -> str:
        return self._period

    def _current_zone_posture(self):
        return self._zone, None

    async def reclaim_external_light_release(
        self, owner, light_ids: set[str], *, activity_guard=None,
    ) -> LightApplyResult:
        self.released.append(set(light_ids))
        return self.reclaim_result or LightApplyResult(successful=set(light_ids))

    async def reapply_current_mode(self, *, force_resend: bool = True) -> None:
        self.reapplied += 1


def _patch_setting(monkeypatch, mapping: Optional[dict[str, Any]]) -> AsyncMock:
    """Stub ``load_setting`` to return the given mapping when the service asks."""
    loader = AsyncMock(return_value=mapping)
    monkeypatch.setattr("backend.api.routes.routines.load_setting", loader)
    return loader


def _ahri_service(monkeypatch):
    hue = _FakeHue()
    engine = _FakeEngine(mode="gaming", period="night")
    svc = LoLChampionService(hue_service=hue, automation_engine=engine)
    _patch_setting(monkeypatch, {"Ahri": {"r": 255, "g": 105, "b": 180}})
    return svc, hue, engine


def _report(mode: str = "gaming", champion: Optional[str] = "Ahri") -> ActivityReport:
    factors: list[dict] = []
    if champion is not None:
        factors.append({
            "key": "champion",
            "label": "Champion",
            "value": champion,
            "display": champion,
            "impact": 1.0,
        })
    return ActivityReport(mode=mode, source="process", factors=factors or None)


# ---------------------------------------------------------------------------
# Apply / resolve
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_known_champion_uses_mapped_color(monkeypatch):
    svc, hue, _engine = _ahri_service(monkeypatch)

    await svc.apply("Ahri")

    # Both target lamps were written
    written_ids = {lid for lid, _ in hue.calls}
    assert written_ids == set(TARGET_LIGHT_IDS)
    assert svc.current_champion == "Ahri"
    assert svc.current_rgb == (255, 105, 180)
    # Both lamps are owned for screen-sync deferral
    assert svc.active_lights() == set(TARGET_LIGHT_IDS)
    for lid in TARGET_LIGHT_IDS:
        assert svc.is_owning(lid)


@pytest.mark.asyncio
async def test_unknown_champion_falls_back(monkeypatch):
    hue = _FakeHue()
    engine = _FakeEngine(mode="gaming", period="night")
    svc = LoLChampionService(hue_service=hue, automation_engine=engine)

    _patch_setting(monkeypatch, {"Lux": {"r": 255, "g": 220, "b": 90}})

    await svc.apply("NotInTheMap")

    assert svc.current_rgb == DEFAULT_FALLBACK_RGB
    assert hue.calls, "set_light must still be called with the fallback color"


@pytest.mark.asyncio
async def test_malformed_entry_falls_back(monkeypatch):
    hue = _FakeHue()
    engine = _FakeEngine(mode="gaming", period="night")
    svc = LoLChampionService(hue_service=hue, automation_engine=engine)

    # Entry missing 'b' channel — service should log and use fallback rather
    # than KeyError-ing during the activity report path.
    _patch_setting(monkeypatch, {"BrokenChamp": {"r": 100, "g": 50}})

    await svc.apply("BrokenChamp")

    assert svc.current_rgb == DEFAULT_FALLBACK_RGB


@pytest.mark.asyncio
async def test_brightness_scales_by_period(monkeypatch):
    """Late-night period must produce a dimmer write than day."""
    _patch_setting(monkeypatch, {"Lux": {"r": 255, "g": 220, "b": 90}})

    hue_day = _FakeHue()
    svc_day = LoLChampionService(hue_service=hue_day, automation_engine=_FakeEngine(period="day"))
    await svc_day.apply("Lux")

    hue_night = _FakeHue()
    svc_night = LoLChampionService(hue_service=hue_night, automation_engine=_FakeEngine(period="late_night"))
    await svc_night.apply("Lux")

    # L2 day bri should be higher than L2 late_night bri.
    assert hue_day.last_for("2")["bri"] > hue_night.last_for("2")["bri"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("period", "ceiling", "shade_min"),
    [("day", 56, 90), ("evening", 46, 75), ("night", 60, 60), ("late_night", 40, None)],
)
async def test_desk_l5_uses_shared_fixture_ceiling_even_for_low_luma_color(
    monkeypatch, period, ceiling, shade_min,
):
    hue = _FakeHue()
    engine = _FakeEngine(mode="gaming", period=period, zone="desk")
    svc = LoLChampionService(hue_service=hue, automation_engine=engine)
    _patch_setting(monkeypatch, {"Blue": {"r": 0, "g": 0, "b": 255}})

    await svc.apply("Blue")

    assert hue.last_for("5")["bri"] == ceiling
    if shade_min is not None:
        assert hue.last_for("2")["bri"] >= shade_min


@pytest.mark.asyncio
async def test_inflight_champion_lookup_cannot_write_after_gaming_exit(monkeypatch):
    hue = _FakeHue()
    engine = _FakeEngine(mode="gaming")
    svc = LoLChampionService(hue_service=hue, automation_engine=engine)
    lookup_started = asyncio.Event()
    allow_lookup = asyncio.Event()

    async def delayed_mapping(_key):
        lookup_started.set()
        await allow_lookup.wait()
        return {"Ahri": {"r": 255, "g": 105, "b": 180}}

    monkeypatch.setattr("backend.api.routes.routines.load_setting", delayed_mapping)
    task = asyncio.create_task(svc.on_activity_report(_report(champion="Ahri")))
    await lookup_started.wait()

    engine.current_mode = "working"
    await svc.on_mode_change("working")
    allow_lookup.set()
    await task

    assert hue.calls == []
    assert svc.active_lights() == set()


@pytest.mark.asyncio
@pytest.mark.parametrize("newer", ["dnd", "disabled", "owner", "clear", "selection", "observation"])
async def test_suspended_lookup_honors_the_latest_selection_and_authority(monkeypatch, newer):
    hue, engine = _FakeHue(), _FakeEngine()
    engine._transition_boundary = LightingTransitionBoundary(hue)
    observation = SimpleNamespace(revision=1)
    engine._last_process_observation_by_device = {"desktop": observation}
    svc = LoLChampionService(hue, engine)
    started, release = asyncio.Event(), asyncio.Event()

    async def colors(_key):
        if not started.is_set():
            started.set()
            await release.wait()
        return {"Ahri": {"r": 255, "g": 0, "b": 0}, "Lux": {"r": 0, "g": 255, "b": 0}}

    monkeypatch.setattr("backend.api.routes.routines.load_setting", colors)
    disposition = {
        "semantic_disposition": "accepted", "observed_source": "process:desktop", "observation_revision": 1,
    }
    old = asyncio.create_task(svc.on_activity_report(_report(), disposition))
    await asyncio.wait_for(started.wait(), timeout=1)
    if newer == "dnd":
        engine.is_dnd_active = lambda: True
    elif newer == "disabled":
        engine._enabled = False
    elif newer == "owner":
        engine._mode_transition_revision = 2
    elif newer == "clear":
        await svc.clear()
    elif newer == "selection":
        await svc.apply("Lux")
    else:
        observation.revision += 1
    release.set()
    await old
    if newer == "selection":
        assert svc.current_champion == "Lux" and svc.current_rgb == (0, 255, 0)
        assert len(hue.calls) == 2
        observation.revision += 1
        await svc.on_activity_report(_report(champion=None), disposition)
        assert svc.current_champion == "Lux"
    else:
        assert hue.calls == [] and svc.current_champion is None


@pytest.mark.asyncio
async def test_inflight_champion_does_not_send_second_lamp_or_retain_stale_ack(monkeypatch):
    hue, engine = _FakeHue(), _FakeEngine()
    engine._transition_boundary = LightingTransitionBoundary(hue)
    engine.forget_ambiguous_light_write = Mock()
    svc = LoLChampionService(hue, engine)
    _patch_setting(monkeypatch, {"Ahri": {"r": 255, "g": 105, "b": 180}})
    first_write = hue.set_light

    async def activate_dnd(light_id, target):
        engine.is_dnd_active = lambda: True
        return await first_write(light_id, target)

    hue.set_light = activate_dnd
    await svc.apply("Ahri")
    assert [lid for lid, _ in hue.calls] == ["2"]
    engine.forget_ambiguous_light_write.assert_called_once_with({"2"}, preserve_screen_sync=True)
    assert svc.active_lights() == set()
    assert svc.current_champion is None


@pytest.mark.asyncio
async def test_inflight_hue_write_cannot_reclaim_after_gaming_exit(monkeypatch):
    write_started = asyncio.Event()
    allow_write = asyncio.Event()

    class DelayedHue(_FakeHue):
        async def set_light(self, light_id: str, state: dict) -> bool:
            write_started.set()
            await allow_write.wait()
            return await super().set_light(light_id, state)

    hue = DelayedHue()
    engine = _FakeEngine(mode="gaming")
    svc = LoLChampionService(hue_service=hue, automation_engine=engine)
    _patch_setting(monkeypatch, {"Ahri": {"r": 255, "g": 105, "b": 180}})

    task = asyncio.create_task(svc.on_activity_report(_report(champion="Ahri")))
    await write_started.wait()
    engine.current_mode = "working"
    await svc.on_mode_change("working")
    allow_write.set()
    await task

    # The stale bridge request may have physically completed, but it cannot
    # resurrect League ownership after the stronger mode transition invalidated it.
    assert svc.active_lights() == set()
    assert svc.owned_light_targets() == {}


@pytest.mark.asyncio
async def test_partial_champion_write_owns_only_acknowledged_lamps(monkeypatch):
    class PartiallyFailingHue(_FakeHue):
        async def set_light(self, light_id: str, state: dict) -> bool:
            self.calls.append((light_id, state))
            return light_id == "2"

    hue = PartiallyFailingHue()
    engine = _FakeEngine()
    svc = LoLChampionService(hue_service=hue, automation_engine=engine)
    _patch_setting(monkeypatch, {"Ahri": {"r": 255, "g": 105, "b": 180}})

    await svc.apply("Ahri")

    assert svc.active_lights() == {"2"}
    assert set(svc.owned_light_targets()) == {"2"}


@pytest.mark.asyncio
async def test_only_acknowledged_champion_write_supersedes_screen_sync(monkeypatch):
    class PartiallyFailingHue(_FakeHue):
        async def set_light(self, light_id: str, state: dict) -> bool:
            self.calls.append((light_id, state))
            return light_id == "2"

    class SyncSpy:
        def __init__(self):
            self.superseded: list[str] = []

        def supersede_light(self, light_id: str) -> None:
            self.superseded.append(light_id)

    engine = _FakeEngine()
    engine._screen_sync = SyncSpy()
    svc = LoLChampionService(PartiallyFailingHue(), engine)
    _patch_setting(monkeypatch, {"Ahri": {"r": 255, "g": 105, "b": 180}})

    await svc.apply("Ahri")

    assert engine._screen_sync.superseded == ["2"]


@pytest.mark.asyncio
async def test_champion_write_serializes_on_shared_transition_boundary(monkeypatch):
    hue = _FakeHue()
    engine = _FakeEngine()
    engine._transition_boundary = LightingTransitionBoundary(hue)
    svc = LoLChampionService(hue, engine)
    _patch_setting(monkeypatch, {"Ahri": {"r": 255, "g": 105, "b": 180}})
    entered = asyncio.Event()
    release = asyncio.Event()

    async def holder():
        async with engine._transition_boundary.serialized():
            entered.set()
            await release.wait()

    holding = asyncio.create_task(holder())
    await entered.wait()
    applying = asyncio.create_task(svc.apply("Ahri"))
    await asyncio.sleep(0)
    assert hue.calls == []
    release.set()
    await holding
    await applying
    assert {light_id for light_id, _state in hue.calls} == {"2", "5"}


@pytest.mark.asyncio
async def test_clear_reapplies_released_lamps_from_engine_current_plan(monkeypatch):
    svc, _hue, engine = _ahri_service(monkeypatch)

    await svc.apply("Ahri")
    await svc.clear()

    assert engine.released == [{"2", "5"}]


# ---------------------------------------------------------------------------
# on_activity_report gating
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_on_activity_report_applies_in_gaming(monkeypatch):
    svc, hue, _engine = _ahri_service(monkeypatch)

    await svc.on_activity_report(_report(mode="gaming", champion="Ahri"))

    assert svc.current_champion == "Ahri"
    assert hue.calls


@pytest.mark.asyncio
async def test_on_activity_report_noop_outside_gaming(monkeypatch):
    hue = _FakeHue()
    engine = _FakeEngine(mode="working", period="night")
    svc = LoLChampionService(hue_service=hue, automation_engine=engine)

    _patch_setting(monkeypatch, {"Ahri": {"r": 255, "g": 105, "b": 180}})

    await svc.on_activity_report(_report(mode="working", champion="Ahri"))

    assert svc.current_champion is None
    assert hue.calls == []
    assert svc.active_lights() == set()


@pytest.mark.asyncio
async def test_on_activity_report_noop_without_champion_factor(monkeypatch):
    svc, hue, _engine = _ahri_service(monkeypatch)

    # Report has mode=gaming but no champion factor — League not in match,
    # or PC agent's Live Client poll returned 404.
    await svc.on_activity_report(_report(mode="gaming", champion=None))

    assert hue.calls == []


@pytest.mark.asyncio
async def test_on_activity_report_idempotent_same_champion(monkeypatch):
    svc, hue, _engine = _ahri_service(monkeypatch)

    report = _report(mode="gaming", champion="Ahri")
    await svc.on_activity_report(report)
    initial_call_count = len(hue.calls)

    # Second identical heartbeat shouldn't re-apply.
    await svc.on_activity_report(report)
    assert len(hue.calls) == initial_call_count


@pytest.mark.asyncio
async def test_partial_same_champion_failure_retries_only_missing_lamp(monkeypatch):
    class RecoveringHue(_FakeHue):
        def __init__(self):
            super().__init__()
            self.failed_l5 = False

        async def set_light(self, light_id: str, state: dict) -> bool:
            self.calls.append((light_id, state))
            if light_id == "5" and not self.failed_l5:
                self.failed_l5 = True
                return False
            return True

    hue = RecoveringHue()
    svc = LoLChampionService(hue_service=hue, automation_engine=_FakeEngine())
    _patch_setting(monkeypatch, {"Ahri": {"r": 255, "g": 105, "b": 180}})
    report = _report(champion="Ahri")

    await svc.on_activity_report(report)
    assert svc.active_lights() == {"2"}
    assert svc.current_champion is None
    await svc.on_activity_report(report)

    assert [lid for lid, _ in hue.calls].count("2") == 1
    assert [lid for lid, _ in hue.calls].count("5") == 2
    assert svc.active_lights() == {"2", "5"}
    assert svc.current_champion == "Ahri"


@pytest.mark.asyncio
async def test_partial_champion_switch_retries_only_mismatched_lamp(monkeypatch):
    class SwitchFailHue(_FakeHue):
        fail_next_l5 = False

        async def set_light(self, light_id: str, state: dict) -> bool:
            self.calls.append((light_id, state))
            if light_id == "5" and self.fail_next_l5:
                self.fail_next_l5 = False
                return False
            self.observed.setdefault(light_id, {}).update(state)
            return True

    hue = SwitchFailHue()
    svc = LoLChampionService(hue_service=hue, automation_engine=_FakeEngine())
    _patch_setting(monkeypatch, {
        "Ahri": {"r": 255, "g": 105, "b": 180},
        "Zed": {"r": 20, "g": 20, "b": 30},
    })
    await svc.apply("Ahri")
    hue.calls.clear()
    hue.fail_next_l5 = True

    await svc.apply("Zed")
    assert svc.current_champion == "Ahri"
    await svc.apply("Zed")

    assert [lid for lid, _ in hue.calls].count("2") == 1
    assert [lid for lid, _ in hue.calls].count("5") == 2
    assert svc.current_champion == "Zed"


@pytest.mark.asyncio
async def test_same_champion_schedule_change_writes_once_then_deduplicates(monkeypatch):
    engine = _FakeEngine(period="day")
    hue = _FakeHue()
    svc = LoLChampionService(hue_service=hue, automation_engine=engine)
    _patch_setting(monkeypatch, {"Lux": {"r": 255, "g": 220, "b": 90}})

    await svc.apply("Lux")
    hue.calls.clear()
    engine._period = "late_night"
    await svc.apply("Lux")
    # L2's period cap changes; L5 remains at its luma-compensated floor.
    assert [lid for lid, _ in hue.calls] == ["2"]
    hue.calls.clear()
    await svc.apply("Lux")
    assert hue.calls == []


@pytest.mark.asyncio
async def test_manual_release_makes_only_newly_eligible_lamp_retry(monkeypatch):
    svc, hue, engine = _ahri_service(monkeypatch)
    await svc.apply("Ahri")
    engine.manual_light_overrides = {"5"}
    await svc.apply("Ahri")
    hue.calls.clear()

    engine.manual_light_overrides.clear()
    await svc.apply("Ahri")

    assert [lid for lid, _ in hue.calls] == ["5"]


@pytest.mark.asyncio
async def test_rejected_missing_champion_does_not_release_accepted_does(monkeypatch):
    svc, _hue, _engine = _ahri_service(monkeypatch)
    await svc.apply("Ahri")

    missing = _report(champion=None)
    await svc.on_activity_report(
        missing, {"semantic_disposition": "rejected"},
    )
    assert svc.active_lights() == {"2", "5"}
    await svc.on_activity_report(
        missing,
        {
            "semantic_disposition": "accepted",
            "observed_source": "process:latitude",
        },
    )
    assert svc.active_lights() == {"2", "5"}
    await svc.on_activity_report(
        missing,
        {
            "semantic_disposition": "accepted",
            "observed_source": "process:desktop",
        },
    )
    assert svc.active_lights() == set()


async def _champion_on_real_boundary(monkeypatch):
    from backend.services.automation_engine import AutomationEngine

    hue = _FakeHue()
    engine = AutomationEngine(hue=hue, hue_v2=None, ws_manager=None)
    engine._current_mode = "gaming"
    engine._current_game = "league"
    engine._effect_manager._tracker_known = True
    engine._last_gaming_target = {lid: {"on": True, "bri": 51} for lid in TARGET_LIGHT_IDS}
    engine._last_process_observation_by_device["desktop"] = SimpleNamespace(revision=1)
    svc = LoLChampionService(hue, engine)
    engine.register_external_light_owner(svc)
    _patch_setting(monkeypatch, {"Ahri": {"r": 255, "g": 105, "b": 180}})
    await svc.apply("Ahri")
    assert svc.active_lights() == {"2", "5"}
    hue.calls.clear()
    return hue, engine, svc


@pytest.mark.asyncio
@pytest.mark.parametrize("newer", [
    "sleep", "dnd", "disabled", "game", "owner", "observation", "selection", "plan",
])
async def test_queued_clear_only_reclaims_a_current_selection_and_latest_plan(monkeypatch, newer):
    hue, engine, svc = await _champion_on_real_boundary(monkeypatch)
    disposition = {
        "semantic_disposition": "accepted", "observed_source": "process:desktop", "observation_revision": 1,
    }
    async with engine._transition_boundary.serialized():
        queued = asyncio.create_task(svc.on_activity_report(_report(champion=None), disposition))
        await asyncio.sleep(0)
        assert not queued.done()
        if newer == "sleep":
            engine._current_mode = "sleeping"
        elif newer == "dnd":
            engine.is_dnd_active = lambda: True
        elif newer == "disabled":
            engine._enabled = False
        elif newer == "game":
            engine._current_game = "valheim"
        elif newer == "owner":
            engine._current_mode = "sleeping"
            engine._current_mode = "gaming"
        elif newer == "observation":
            engine._last_process_observation_by_device["desktop"].revision += 1
        elif newer == "selection":
            await svc.apply("Ahri")
        else:
            engine._last_gaming_target = {lid: {"on": True, "bri": 29} for lid in TARGET_LIGHT_IDS}
    await queued
    if newer == "plan":
        assert {lid: state["bri"] for lid, state in hue.calls} == {"2": 29, "5": 29}
        assert svc.active_lights() == set()
    else:
        assert hue.calls == []
        assert svc.current_champion == "Ahri"
        assert svc.active_lights() == {"2", "5"}


@pytest.mark.asyncio
@pytest.mark.parametrize("clear", [False, True])
@pytest.mark.parametrize("revoked", [False, True])
async def test_glass_observation_keeps_activity_generation(monkeypatch, clear, revoked):
    hue, engine, svc = await _champion_on_real_boundary(monkeypatch)
    read = hue.get_light
    disposition = {
        "semantic_disposition": "accepted", "observed_source": "process:desktop",
        "observation_revision": 1,
    }

    async def observe(light_id):
        if revoked:
            engine._last_process_observation_by_device["desktop"].revision += 1
        return await read(light_id)

    monkeypatch.setattr(hue, "get_light", observe)
    await svc.on_activity_report(_report(champion=None if clear else "Lux"), disposition)
    glass = [state for lid, state in hue.calls if lid == "5"]
    if revoked:
        assert glass == []
        assert svc.current_champion == "Ahri"
    else:
        assert len(glass) == 1
        assert svc.current_champion == (None if clear else "Lux")


@pytest.mark.asyncio
async def test_cancelled_inflight_reclaim_cannot_deduplicate_next_champion(monkeypatch):
    hue, engine, svc = await _champion_on_real_boundary(monkeypatch)
    started, finish = asyncio.Event(), asyncio.Event()
    write = hue.set_light
    dispatched = set()
    original = svc.owned_light_targets()

    async def delayed(lid, state):
        dispatched.add(lid)
        if dispatched == {"2", "5"}:
            started.set()
        await finish.wait()
        return await write(lid, state)

    hue.set_light = delayed
    clearing = asyncio.create_task(svc.on_activity_report(_report(champion=None)))
    await asyncio.wait_for(started.wait(), timeout=1)
    clearing.cancel()
    await asyncio.sleep(0)
    assert not clearing.done()
    finish.set()
    with pytest.raises(asyncio.CancelledError):
        await clearing
    assert {lid: state["bri"] for lid, state in hue.calls} == {"2": 51, "5": 51}
    assert not svc.active_lights() and not svc.owned_light_targets()
    assert not engine._suspended_external_owner_ids
    assert not engine._last_applied_per_light
    hue.calls.clear()
    await svc.apply("Ahri")
    assert dict(hue.calls) == original
    assert svc.active_lights() == {"2", "5"}


@pytest.mark.asyncio
async def test_cancelled_waiting_glass_read_defers_replacement_until_next_report(monkeypatch):
    hue, engine, svc = await _champion_on_real_boundary(monkeypatch)
    async with engine._transition_boundary.serialized():
        clearing = asyncio.create_task(svc.on_activity_report(_report(champion=None)))
        await asyncio.sleep(0)
        assert not clearing.done()
        await svc.apply("Lux")
        # Lux can change the shade now. Its glass still needs a verified read.
        assert [lid for lid, _ in hue.calls] == ["2"]
        assert svc.owned_light_targets()["5"] is None
        clearing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await clearing
    await svc.apply("Lux")
    assert [lid for lid, _ in hue.calls] == ["2", "5"]
    assert svc.current_champion == "Lux"
    assert svc.owned_light_targets() == dict(hue.calls)


@pytest.mark.asyncio
async def test_cancelled_waiting_reclaim_preserves_newer_champion(monkeypatch):
    hue, engine, svc = await _champion_on_real_boundary(monkeypatch)
    # Suspend the release after its inventory read. Holding the shared
    # boundary here would prevent Lux from verifying its retained glass.
    waiting, resume = asyncio.Event(), asyncio.Event()
    reclaim = engine.reclaim_external_light_release

    async def delayed(*args, **kwargs):
        waiting.set()
        await resume.wait()
        return await reclaim(*args, **kwargs)

    monkeypatch.setattr(engine, "reclaim_external_light_release", delayed)
    clearing = asyncio.create_task(svc.on_activity_report(_report(champion=None)))
    await asyncio.wait_for(waiting.wait(), timeout=1)
    assert not clearing.done()
    await svc.apply("Lux")
    accepted = svc.owned_light_targets()
    clearing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await clearing
    assert svc.current_champion == "Lux"
    assert svc.owned_light_targets() == accepted == dict(hue.calls)
    assert svc.active_lights() == {"2", "5"}


@pytest.mark.asyncio
async def test_clear_rechecks_dnd_at_each_dispatch_and_retries_changed_lamp(monkeypatch):
    hue, engine, svc = await _champion_on_real_boundary(monkeypatch)
    write = hue.set_light

    async def activate_dnd(light_id, target):
        engine.is_dnd_active = lambda: True
        return await write(light_id, target)

    hue.set_light = activate_dnd
    await svc.on_activity_report(_report(champion=None))
    assert len(hue.calls) == 1
    changed = hue.calls[0][0]
    assert svc.active_lights() == {"2", "5"} - {changed}
    assert changed not in engine._last_applied_per_light
    engine.is_dnd_active = lambda: False
    hue.set_light = write
    await svc.apply("Ahri")
    assert [lid for lid, _ in hue.calls] == [changed, changed]


@pytest.mark.asyncio
async def test_scene_release_can_reclaim_while_activity_writes_are_blocked(monkeypatch):
    hue, engine, svc = await _champion_on_real_boundary(monkeypatch)
    engine._gaming_scene_transition_pending = True
    assert await svc.release_for_scene() is True
    assert {lid: state["bri"] for lid, state in hue.calls} == {"2": 51, "5": 51}
    assert svc.current_champion is None


@pytest.mark.asyncio
async def test_failed_reclaim_keeps_champion_ownership_retryable(monkeypatch):
    svc, _hue, engine = _ahri_service(monkeypatch)
    await svc.apply("Ahri")
    engine.reclaim_result = LightApplyResult(successful={"2"}, failed={"5"})

    assert await svc.clear() is False
    assert svc.active_lights() == {"5"}
    assert set(svc.owned_light_targets()) == {"5"}
    engine.reclaim_result = LightApplyResult(successful={"5"})
    assert await svc.clear() is True
    assert svc.active_lights() == set()


# ---------------------------------------------------------------------------
# Mode-change handler
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_on_mode_change_clears_when_leaving_gaming(monkeypatch):
    svc, _hue, _engine = _ahri_service(monkeypatch)

    await svc.apply("Ahri")
    assert svc.active_lights() == set(TARGET_LIGHT_IDS)

    await svc.on_mode_change("working")
    assert svc.active_lights() == set()
    assert svc.current_champion is None
    for lid in TARGET_LIGHT_IDS:
        assert not svc.is_owning(lid)


@pytest.mark.asyncio
async def test_on_mode_change_keeps_state_when_staying_in_gaming(monkeypatch):
    svc, _hue, _engine = _ahri_service(monkeypatch)

    await svc.apply("Ahri")
    await svc.on_mode_change("gaming")  # callback may fire for non-mode events too

    assert svc.current_champion == "Ahri"
    assert svc.is_owning("2")


# ---------------------------------------------------------------------------
# Factor extraction edge cases
# ---------------------------------------------------------------------------

def test_extract_champion_handles_missing_factors():
    report = ActivityReport(mode="gaming", source="process", factors=None)
    assert lol_mod._extract_champion(report) is None


def test_extract_champion_handles_empty_value():
    report = ActivityReport(
        mode="gaming",
        source="process",
        factors=[{"key": "champion", "value": "", "display": ""}],
    )
    assert lol_mod._extract_champion(report) is None


def test_extract_champion_falls_back_to_display():
    report = ActivityReport(
        mode="gaming",
        source="process",
        factors=[{"key": "champion", "display": "Zed"}],
    )
    assert lol_mod._extract_champion(report) == "Zed"
