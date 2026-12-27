"""Wake scheduling and feedback with disposable settings, lights and audio."""
import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from backend.api.routes import automation, routines
from backend.api.schemas.automation import TimeScheduleConfig
from backend.services.light_applicator import LightApplyResult
from backend.services.morning_routine import MorningRoutineService
from backend.services.scheduler import AsyncScheduler, PERSIST_KEY, TZ


MONDAY = datetime(2026, 10, 5, 6, 40, tzinfo=TZ)


@pytest.fixture
def hub(monkeypatch):
    stored = {}

    async def save(key, values):
        stored[key] = values

    monkeypatch.setattr(routines, "save_setting", save)
    scheduler = AsyncScheduler()
    scheduler.set_persistence(save)
    lights = SimpleNamespace(
        is_dnd_active=Mock(return_value=False),
        _apply_state=AsyncMock(return_value=LightApplyResult(successful={"2"})),
        apply_sunrise_light_step=AsyncMock(return_value=LightApplyResult(successful={"2"})),
        update_schedule_config=Mock(),
    )
    tts = SimpleNamespace(speak=AsyncMock(return_value=True))
    morning = MorningRoutineService(tts, lights)
    morning.configure_schedule(scheduler, hour=6, minute=40, volume=0, enabled=True)
    state = SimpleNamespace(morning_routine=morning, scheduler=scheduler, automation=lights)
    return SimpleNamespace(
        req=SimpleNamespace(app=SimpleNamespace(state=state)), scheduler=scheduler,
        morning=morning, lights=lights, tts=tts, stored=stored,
    )


def update(hub, hour=0, minute=15, **options):
    config = routines.RoutineConfig(hour=hour, minute=minute, **options)
    return routines.update_morning_config(config, hub.req)


@pytest.mark.parametrize("data", [
    {}, {"hour": 0}, {"minute": 30}, {"hour": "", "minute": 40},
    {"hour": 24, "minute": 0}, {"hour": 0, "minute": 60},
])
def test_rejects_incomplete_or_invalid_time(data):
    with pytest.raises(ValidationError):
        routines.RoutineConfig(**data)


@pytest.mark.parametrize(("hour", "minute", "ramp", "days"), [
    (0, 0, "23:30", [0, 1, 2, 3, 6]),
    (0, 29, "23:59", [0, 1, 2, 3, 6]),
    (0, 30, "00:00", [0, 1, 2, 3, 4]),
    (23, 59, "23:29", [0, 1, 2, 3, 4]),
])
async def test_boot_and_reload_share_calendar_and_history(hub, hour, minute, ramp, days):
    for task in (hub.morning.sunrise_job, hub.morning.wake_job):
        task.last_run = MONDAY
        task.last_status = "error"
        task.last_error = "earlier failure"
    await update(hub, hour, minute)
    report = (await routines.list_routines(hub.req))["routines"]
    sunrise, wake = report
    assert (sunrise["time"], sunrise["weekdays"]) == (ramp, days)
    assert wake["time"] == f"{hour:02d}:{minute:02d}"
    assert wake["weekdays"] == [0, 1, 2, 3, 4]
    assert wake["volume"] == 0
    assert all(task["last_run"] == MONDAY.isoformat() for task in report)
    assert all((task["last_status"], task["last_error"]) == ("error", "earlier failure")
               for task in report)
    assert (await routines.toggle_morning_routine(hub.req))["enabled"] is False
    assert all(t["next_run"] is None for t in hub.scheduler.get_tasks())
    reboot = AsyncScheduler()
    morning = MorningRoutineService(hub.tts, hub.lights)
    morning.configure_schedule(reboot, **hub.stored[routines.MORNING_CONFIG_KEY])
    assert all(t["enabled"] is False for t in reboot.get_tasks())
    assert reboot.get_tasks()[0]["time"] == ramp
    assert morning._morning_volume == 0
    assert (await routines.toggle_morning_routine(hub.req))["enabled"] is True
    assert all(t["enabled"] is True for t in hub.scheduler.get_tasks())


@pytest.mark.parametrize("toggle", [False, True])
async def test_failed_save_changes_nothing(hub, monkeypatch, toggle):
    before = hub.scheduler.get_tasks()
    monkeypatch.setattr(routines, "save_setting", AsyncMock(side_effect=OSError("disk full")))
    with pytest.raises(OSError):
        await (routines.toggle_morning_routine(hub.req) if toggle else update(hub, volume=12))
    assert hub.scheduler.get_tasks() == before
    assert hub.morning._morning_volume == 0
    assert not hub.stored


async def test_lighting_schedule_persists_before_publication(hub, monkeypatch):
    save = AsyncMock(side_effect=OSError("disk full"))
    monkeypatch.setattr(automation, "save_setting", save)
    config = TimeScheduleConfig()
    with pytest.raises(OSError):
        await automation.update_schedule(config, hub.req)
    hub.lights.update_schedule_config.assert_not_called()
    save.side_effect = None
    assert (await automation.update_schedule(config, hub.req))["status"] == "ok"
    hub.lights.update_schedule_config.assert_called_once()


async def test_lighting_edits_merge_with_newer_hours_and_validate_before_saving(hub, monkeypatch):
    save = AsyncMock()
    monkeypatch.setattr(automation, "save_setting", save)
    hub.lights.schedule_config = automation.ScheduleConfig()
    hub.lights.update_schedule_config.side_effect = lambda data: setattr(hub.lights, "schedule_config", data)
    await automation.edit_schedule("weekday", {"ramp_start_hour": 7}, hub.req)
    await automation.edit_schedule("weekday", {"wake_hour": 7}, hub.req)
    result = await automation.edit_schedule("weekend", {"evening_start_hour": 17}, hub.req)
    assert result["config"]["weekday"]["wake_hour"] == 7
    assert result["config"]["weekday"]["ramp_start_hour"] == 7
    assert result["config"]["weekend"]["evening_start_hour"] == 17
    assert save.await_args.args == (automation.SCHEDULE_CONFIG_KEY, result["config"])
    for invalid in ({}, {"other": 3}, {"ramp_start_hour": 6}):
        with pytest.raises(HTTPException) as exc:
            await automation.edit_schedule("weekday", invalid, hub.req)
        assert exc.value.status_code == 422
    assert save.await_count == 3
    assert hub.lights.update_schedule_config.call_count == 3


async def test_pending_save_blocks_old_dispatch_and_serializes_toggle(hub, monkeypatch):
    entered, release = asyncio.Event(), asyncio.Event()
    writes = []

    async def save(key, values):
        entered.set()
        await release.wait()
        writes.append(values)

    monkeypatch.setattr(routines, "save_setting", save)
    pending = asyncio.create_task(update(hub, volume=12))
    await asyncio.wait_for(entered.wait(), 1)
    assert hub.morning.wake_job.hour == 6
    queued = await hub.scheduler._execute_task(hub.morning.wake_job, MONDAY)
    toggle = asyncio.create_task(routines.toggle_morning_routine(hub.req))
    await asyncio.sleep(0)
    assert not queued.done() and not toggle.done()
    hub.tts.speak.assert_not_awaited()
    release.set()
    await asyncio.gather(pending, queued, toggle)
    expected = dict(hour=0, minute=15, volume=12, enabled=True)
    assert writes == [expected, dict(expected, enabled=False)]
    assert hub.morning.sunrise_job.enabled is False
    hub.tts.speak.assert_not_awaited()
    hub.lights._apply_state.assert_not_awaited()


async def test_toggle_off_then_on_never_revives_queued_ramp(hub):
    job = hub.morning.sunrise_job
    # Keep the old invocation queued at its durable dispatch stamp while
    # both edits finish. The job is enabled again when that write returns.
    async with hub.scheduler._persist_lock:
        queued = await hub.scheduler._execute_task(job, MONDAY - timedelta(minutes=30))
        await routines.toggle_morning_routine(hub.req)
        await routines.toggle_morning_routine(hub.req)
        assert not queued.done()
    await asyncio.wait_for(queued, 1)
    hub.lights.apply_sunrise_light_step.assert_not_awaited()
    assert job.last_run == MONDAY - timedelta(minutes=30)


@pytest.mark.parametrize("change", ["disable", "reschedule"])
async def test_reschedule_cancels_only_active_ramp_and_preserves_dispatch(hub, change):
    started = asyncio.Event()

    async def step(*args, **kwargs):
        started.set()
        return LightApplyResult(successful={"2"})

    hub.lights.apply_sunrise_light_step.side_effect = step
    when = MONDAY - timedelta(minutes=30)
    ramp = await hub.scheduler._execute_task(hub.morning.sunrise_job, when)
    await asyncio.wait_for(started.wait(), 1)
    assert hub.stored[PERSIST_KEY]["sunrise_ramp"]["last_run"] == when.isoformat()
    await update(hub, 6, 40, volume=20)
    assert not ramp.cancelling()
    if change == "disable":
        await routines.toggle_morning_routine(hub.req)
    else:
        await update(hub)
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(ramp, 1)
    assert hub.lights.apply_sunrise_light_step.await_count == 1
    assert hub.morning.sunrise_job.last_run == when
    assert not hub.morning._sunrise_active


async def test_failed_history_save_blocks_dispatch(hub):
    hub.scheduler.set_persistence(AsyncMock(side_effect=OSError("disk full")))
    job = hub.morning.wake_job
    dispatched = await hub.scheduler._execute_task(job, MONDAY)
    await dispatched
    assert job.last_status == "error"
    hub.tts.speak.assert_not_awaited()
    hub.lights._apply_state.assert_not_awaited()


async def test_disable_during_speech_does_not_cancel_sonos_or_start_lighting(hub):
    entered, release = asyncio.Event(), asyncio.Event()

    async def speak(*args, **kwargs):
        entered.set()
        await release.wait()
        return True

    hub.tts.speak.side_effect = speak
    work = await hub.scheduler._execute_task(hub.morning.wake_job, MONDAY)
    await asyncio.wait_for(entered.wait(), 1)
    assert (await routines.test_morning_routine(hub.req))["status"] == "partial_failure"
    await routines.toggle_morning_routine(hub.req)
    assert not work.cancelling()
    release.set()
    await work
    hub.tts.speak.assert_awaited_once()
    hub.lights._apply_state.assert_not_awaited()


@pytest.mark.parametrize(("spoken", "lights", "status"), [
    (True, LightApplyResult(successful={"2"}), "ok"),
    (True, LightApplyResult(deduplicated={"2"}), "ok"),
    (False, LightApplyResult(successful={"2"}), "partial_failure"),
    (True, LightApplyResult(failed={"2"}), "partial_failure"),
    (True, LightApplyResult(skipped={"2"}), "partial_failure"),
])
async def test_manual_test_reports_partial_effects_without_retry(hub, spoken, lights, status):
    await routines.toggle_morning_routine(hub.req)
    hub.tts.speak.return_value = spoken
    hub.lights._apply_state.return_value = lights
    result = await routines.test_morning_routine(hub.req)
    assert result["status"] == status
    hub.tts.speak.assert_awaited_once_with("Good morning Anthony.", volume=0)
    hub.lights._apply_state.assert_awaited_once_with({"on": True, "bri": 80, "ct": 400})


async def test_dnd_during_weather_read_blocks_both_effects(hub):
    hub.lights.is_dnd_active.side_effect = [False, True]
    assert await hub.morning.execute() is False
    hub.tts.speak.assert_not_awaited()
    hub.lights._apply_state.assert_not_awaited()


async def test_old_and_new_dashboard_http_contracts_share_the_same_settings(hub, monkeypatch):
    app = FastAPI()
    app.include_router(routines.router)
    app.include_router(automation.router)
    app.dependency_overrides[routines.require_owner_or_explicit_key] = lambda: None
    app.dependency_overrides[automation.require_api_key] = lambda: None
    app.state = hub.req.app.state
    hub.lights.schedule_config = automation.ScheduleConfig()
    hub.lights.update_schedule_config.side_effect = lambda data: setattr(hub.lights, "schedule_config", data)
    monkeypatch.setattr(automation, "save_setting", routines.save_setting)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://fixture") as client:
        wake = "/api/routines/morning/config"
        assert (await client.put(wake, json={"hour": 0, "minute": 15})).status_code == 200
        assert (await client.post("/api/routines/morning/toggle")).json()["enabled"] is False
        result = (await client.post(wake, json={"volume": 15})).json()
        assert result["config"] == dict(volume=15, enabled=False, hour=0, minute=15)
        assert result["routine"]["time"] == "00:15"
        assert result["routine"]["enabled"] is False

        light = "/api/automation/schedule"
        assert (await client.put(light, json={"weekday": {"wake_hour": 4}})).status_code == 200
        assert (await client.post(light + "/daily", json={"wake_hour": 3})).status_code == 422
        result = (await client.post(light + "/weekend", json={"wake_hour": 7})).json()
        assert result["config"]["weekday"]["wake_hour"] == 4
        assert result["config"]["weekend"]["wake_hour"] == 7


async def test_idempotent_toggle_and_partial_saves_keep_newer_settings(hub):
    await update(hub)
    off = routines.RoutineConfig(enabled=False)
    for _ in range(2):
        result = await routines.update_morning_config(off, hub.req)
        assert result["config"]["enabled"] is False
        assert result["routine"]["time"] == "00:15"
        assert result["routine"]["next_run"] is None
    response = await routines.update_morning_config(routines.RoutineConfig(volume=9), hub.req)
    assert response["config"] == dict(hour=0, minute=15, volume=9, enabled=False)
    await routines.update_morning_config(routines.RoutineConfig(enabled=True), hub.req)
    assert hub.stored[routines.MORNING_CONFIG_KEY] == dict(hour=0, minute=15, volume=9, enabled=True)
    assert hub.morning.sunrise_job.weekdays == [0, 1, 2, 3, 6]


@pytest.mark.parametrize("ramp", [18, 21])
def test_ramp_start_must_precede_evening(ramp):
    with pytest.raises(ValidationError, match="Ramp must start before evening"):
        TimeScheduleConfig(weekday={"ramp_start_hour": ramp, "evening_start_hour": 18})
    assert TimeScheduleConfig(weekday={"wake_hour": 7, "ramp_start_hour": 7}).weekday.wake_hour == 7


async def test_disconnect_after_commit_publishes_opt_out_before_unlock(hub, monkeypatch):
    committed, finish = asyncio.Event(), asyncio.Event()

    async def save(key, values):
        hub.stored[key] = values
        committed.set()
        await finish.wait()

    monkeypatch.setattr(routines, "save_setting", save)
    pending = asyncio.create_task(routines.toggle_morning_routine(hub.req))
    await asyncio.wait_for(committed.wait(), 1)
    pending.cancel()
    await asyncio.sleep(0)
    assert hub.morning.schedule_lock.locked()
    assert not hub.stored[routines.MORNING_CONFIG_KEY]["enabled"]
    finish.set()
    with pytest.raises(asyncio.CancelledError):
        await pending
    assert not hub.morning.wake_job.enabled
    assert not hub.morning.sunrise_job.enabled
    assert not hub.morning.schedule_lock.locked()


async def test_concurrent_lighting_writes_keep_commit_and_publication_in_order(hub, monkeypatch):
    entered, finish = asyncio.Event(), asyncio.Event()
    writes = []

    async def save(key, values):
        writes.append(values["weekday"]["wake_hour"])
        entered.set()
        await finish.wait()

    monkeypatch.setattr(automation, "save_setting", save)
    monkeypatch.setattr(automation, "_schedule_lock", asyncio.Lock())
    first = TimeScheduleConfig(weekday={"wake_hour": 4})
    second = TimeScheduleConfig(weekday={"wake_hour": 6})
    a = asyncio.create_task(automation.update_schedule(first, hub.req))
    await asyncio.wait_for(entered.wait(), 1)
    b = asyncio.create_task(automation.update_schedule(second, hub.req))
    await asyncio.sleep(0)
    assert writes == [4]
    finish.set()
    await asyncio.gather(a, b)
    assert writes == [4, 6]
    assert [call.args[0].weekday.wake_hour
            for call in hub.lights.update_schedule_config.call_args_list] == writes


async def test_late_old_completion_cannot_overwrite_newer_status(hub):
    started, finish = asyncio.Event(), asyncio.Event()

    async def older():
        started.set()
        await finish.wait()
        raise RuntimeError("old failure")

    job = hub.morning.wake_job
    job.callback = older
    old = await hub.scheduler._execute_task(job, MONDAY)
    await asyncio.wait_for(started.wait(), 1)
    job.callback = AsyncMock(return_value=True)
    later = MONDAY + timedelta(minutes=1)
    current = await hub.scheduler._execute_task(job, later)
    await current
    finish.set()
    await old
    assert hub.stored[PERSIST_KEY][job.name] == {
        "last_run": later.isoformat(), "last_status": "ok", "last_error": None,
    }


async def test_disabled_before_initial_step_cancels_waiting_writer(hub):
    entered, released = asyncio.Event(), asyncio.Event()
    writes = []

    async def blocked_step(*args, **kwargs):
        entered.set()
        await released.wait()
        writes.append(args)
        return LightApplyResult(successful={"2"})

    hub.lights.apply_sunrise_light_step.side_effect = blocked_step
    job = hub.morning.sunrise_job
    pending = await hub.scheduler._execute_task(job, MONDAY - timedelta(minutes=30))
    await asyncio.wait_for(entered.wait(), 1)
    await routines.toggle_morning_routine(hub.req)
    released.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(pending, 1)
    assert not writes
