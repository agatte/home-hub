"""Wake scheduling and feedback with disposable settings, lights and audio."""
import asyncio
from contextlib import nullcontext
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, MagicMock, Mock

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
        apply_wake_lights=AsyncMock(return_value=LightApplyResult(successful={"2"})),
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


async def test_live_schedule_rejects_defaults_while_starting():
    app = FastAPI()
    app.include_router(automation.router)
    path = "/api/automation/schedule"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://fixture") as client:
        assert (await client.get(path)).json() == TimeScheduleConfig().model_dump()
        assert (await client.get(path + "?require_live=true")).status_code == 503


async def test_live_schedule_read_waits_for_commit_and_publish(hub, monkeypatch):
    entered, release = asyncio.Event(), asyncio.Event()

    async def save(key, values):
        entered.set()
        await release.wait()

    monkeypatch.setattr(automation, "save_setting", save)
    monkeypatch.setattr(automation, "_schedule_lock", asyncio.Lock())
    hub.lights.schedule_config = automation.ScheduleConfig()
    hub.lights.update_schedule_config.side_effect = lambda data: setattr(hub.lights, "schedule_config", data)
    pending = asyncio.create_task(automation.edit_schedule("weekday", {"wake_hour": 4}, hub.req))
    await asyncio.wait_for(entered.wait(), 1)
    try:
        read = asyncio.create_task(automation.get_schedule(hub.req, require_live=True))
        await asyncio.sleep(0)
        assert not read.done()
    finally:
        release.set()
        await asyncio.wait_for(pending, 1)
    assert (await asyncio.wait_for(read, 1))["weekday"]["wake_hour"] == 4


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
    hub.lights.apply_wake_lights.assert_not_awaited()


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
    hub.lights.apply_wake_lights.assert_not_awaited()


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
    hub.lights.apply_wake_lights.assert_not_awaited()


async def change_while_queued(hub, engine, change):
    if change in ("disable", "reenable"):
        await routines.toggle_morning_routine(hub.req)
        if change == "reenable":
            await routines.toggle_morning_routine(hub.req)
    elif change == "reschedule":
        await update(hub, 8, 15)
    elif change == "dnd":
        engine.is_dnd_active = Mock(return_value=True)
    elif change == "new_owner":
        engine._current_mode = "working"
    elif change == "volume":
        await update(hub, 6, 40, volume=25)


async def start_wake(hub, manual):
    if manual:
        return asyncio.create_task(routines.test_morning_routine(hub.req))
    return await hub.scheduler._execute_task(hub.morning.wake_job, MONDAY)


@pytest.mark.parametrize("manual", [False, True], ids=["scheduled", "manual"])
@pytest.mark.parametrize("owned", [True, False])
@pytest.mark.parametrize("change", ["unchanged", "disable", "reenable", "reschedule", "dnd"])
async def test_queued_speech_rechecks_admission_before_starting(hub, manual, owned, change):
    from backend.services.tts_service import TTSService

    tts = TTSService(
        SimpleNamespace(connected=True), MagicMock(), "127.0.0.1",
        audio_ownership=object() if owned else None,
    )
    admitted = AsyncMock(return_value=True)
    tts._speak_with_ownership = tts._speak_without_ownership = admitted
    queued = asyncio.Event()

    async def speak(*args, **kwargs):
        queued.set()
        return await tts.speak(*args, **kwargs)

    hub.tts.speak.side_effect = speak
    async with tts._speak_lock:
        pending = await start_wake(hub, manual)
        await asyncio.wait_for(queued.wait(), 1)
        assert pending in tts._speech_tasks
        admitted.assert_not_awaited()
        await change_while_queued(hub, hub.lights, change)
    result = await asyncio.wait_for(pending, 1)
    permitted = change != "dnd" if manual else change == "unchanged"
    assert admitted.await_count == hub.lights.apply_wake_lights.await_count == int(permitted)
    if manual:
        assert result["status"] == ("ok" if permitted else "partial_failure")
    else:
        assert hub.morning.wake_job.last_status == ("ok" if permitted else "error")
    assert not tts._speech_tasks
    assert await tts.speak("next unrelated announcement") is True
    assert admitted.await_count == int(permitted) + 1


@pytest.mark.parametrize("owned", [True, False])
@pytest.mark.parametrize("stage", ["synthesis", "dispatch"])
@pytest.mark.parametrize("change", ["disable", "reenable", "dnd", "quieter", "mute"])
async def test_stale_briefing_cannot_dispatch_or_restore_sonos(hub, owned, stage, change):
    from backend.services.audio_ownership import AudioOwnershipService
    from backend.services.tts_service import TTSService

    entered, resume = asyncio.Event(), asyncio.Event()
    clip = SimpleNamespace(name="briefing.mp3")

    async def pause(at):
        if at == stage:
            entered.set()
            await resume.wait()

    async def generate(text):
        await pause("synthesis")
        return clip

    async def status():
        await pause("dispatch")
        return {"volume": 17}

    authority = None
    if owned:
        authority = AudioOwnershipService(
            setting_loader=AsyncMock(return_value=None), setting_saver=AsyncMock(),
        )
        run = authority.run_if_valid

        async def run_after_wait(lease, dimensions, operation):
            # Make the last check wait until the ownership lock has been won.
            async def under_lock():
                await pause("dispatch")
                return await operation()

            return await run(lease, dimensions, under_lock)

        authority.run_if_valid = run_after_wait

    sonos = SimpleNamespace(
        connected=True, get_status=status,
        get_current_playback_snapshot=AsyncMock(return_value=object()),
        get_playback_ownership_evidence=AsyncMock(return_value={"volume": 17}),
        play_uri=AsyncMock(return_value=False), play_uri_if_unchanged=AsyncMock(return_value=False),
        set_volume=AsyncMock(), restore_playback=AsyncMock(),
        restore_tts_snapshot_if_unchanged=AsyncMock(),
    )
    tts = TTSService(sonos, MagicMock(), "127.0.0.1", audio_ownership=authority)
    tts._generate_audio = generate
    tts._schedule_cleanup = Mock()
    hub.morning._tts = tts
    await update(hub, 6, 40, volume=90)
    work = await start_wake(hub, manual=False)
    await asyncio.wait_for(entered.wait(), 1)
    quieter = change in ("quieter", "mute")
    if quieter:
        await update(hub, 6, 40, volume=0 if change == "mute" else 45)
    else:
        await change_while_queued(hub, hub.lights, change)
    resume.set()
    await asyncio.wait_for(work, 1)

    sonos.play_uri.assert_not_awaited()
    sonos.play_uri_if_unchanged.assert_not_awaited()
    sonos.set_volume.assert_not_awaited()
    sonos.restore_playback.assert_not_awaited()
    sonos.restore_tts_snapshot_if_unchanged.assert_not_awaited()
    if owned:
        assert not (await authority.snapshot())["leases"]
        assert sonos.get_playback_ownership_evidence.await_count == (2 if stage == "dispatch" else 0)
    tts._schedule_cleanup.assert_called_once_with(clip)
    assert not tts.is_speaking
    assert hub.lights.apply_wake_lights.await_count == int(quieter)


async def test_manual_speech_waits_for_pending_volume_save(hub):
    await update(hub, 6, 40, volume=90)
    queued, dispatch = asyncio.Event(), asyncio.Event()
    decisions = []

    async def speak(text, *, volume, admission):
        assert volume == 90
        queued.set()
        await dispatch.wait()
        decisions.append(await admission())
        return False

    hub.tts.speak.side_effect = speak
    work = await start_wake(hub, manual=True)
    await asyncio.wait_for(queued.wait(), 1)
    async with hub.morning.schedule_lock:
        dispatch.set()
        await asyncio.sleep(0)
        assert not decisions
        hub.morning.configure_schedule(hub.scheduler, hour=6, minute=40, enabled=True, volume=0)
    assert (await asyncio.wait_for(work, 1))["status"] == "partial_failure"
    assert decisions == [False]
    hub.lights.apply_wake_lights.assert_awaited_once()


@pytest.mark.parametrize("manual", [False, True], ids=["scheduled", "manual"])
@pytest.mark.parametrize("new_volume", [0, 45, 90, 95])
async def test_queued_volume_edit_only_vetoes_louder_speech(hub, manual, new_volume):
    await update(hub, 6, 40, volume=90)
    dispatches = []

    async def speak(text, *, volume, admission):
        if volume == 90:
            await update(hub, 6, 40, volume=new_volume)
        if not await admission():
            return False
        dispatches.append(volume)
        return True

    hub.tts.speak.side_effect = speak
    work = await start_wake(hub, manual)
    result = await work
    permitted = new_volume >= 90
    assert dispatches == ([90] if permitted else [])
    if manual:
        assert result["status"] == ("ok" if permitted else "partial_failure")
    else:
        assert hub.morning.wake_job.last_status == ("ok" if permitted else "error")
    hub.lights.apply_wake_lights.assert_awaited_once()
    assert (await routines.test_morning_routine(hub.req))["status"] == "ok"
    assert dispatches[-1] == new_volume


@pytest.mark.parametrize("manual", [False, True], ids=["scheduled", "manual"])
@pytest.mark.parametrize("stage", ["boundary", "dispatch"])
@pytest.mark.parametrize("change", [
    "unchanged", "volume", "disable", "reenable", "reschedule", "dnd", "new_owner",
])
async def test_wake_lights_recheck_authority_after_speech(hub, manual, stage, change):
    from backend.services.automation_engine import ALL_LIGHT_IDS, AutomationEngine
    from backend.services.lighting_transition_boundary import lighting_write_validator

    queued, release = asyncio.Event(), asyncio.Event()
    writes = []

    async def set_light(light_id, state):
        # Stand in for the bridge worker's readiness check after delegation.
        queued.set()
        await release.wait()
        allowed, _ = boundary.validate_dispatch(lighting_write_validator.get())
        if allowed:
            writes.append((light_id, state))
        return allowed

    engine = AutomationEngine(SimpleNamespace(connected=True, set_light=set_light), None, None)
    boundary = engine._transition_boundary
    hub.morning._automation = engine
    job = hub.morning.wake_job

    async def speak(*args, **kwargs):
        if stage == "boundary":
            queued.set()
        return True

    hub.tts.speak.side_effect = speak
    async with boundary.serialized() if stage == "boundary" else nullcontext():
        pending = await start_wake(hub, manual)
        await asyncio.wait_for(queued.wait(), 1)
        assert not pending.done() and not writes
        await change_while_queued(hub, engine, change)
        release.set()
    result = await asyncio.wait_for(pending, 1)
    hub.tts.speak.assert_awaited_once()
    permitted = change not in ("new_owner", "dnd") if manual else change in ("unchanged", "volume")
    expected = [(lid, {"on": True, "bri": 80, "ct": 400}) for lid in sorted(ALL_LIGHT_IDS)]
    assert sorted(writes) == (expected if permitted else [])
    if manual:
        assert result["status"] == ("ok" if permitted else "partial_failure")
        assert job.last_run is None
        return
    assert job.last_status == ("ok" if permitted else "error")
    assert hub.stored[PERSIST_KEY][job.name]["last_status"] == job.last_status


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
    hub.lights.apply_wake_lights.return_value = lights
    result = await routines.test_morning_routine(hub.req)
    assert result["status"] == status
    hub.tts.speak.assert_awaited_once_with("Good morning Anthony.", volume=0, admission=ANY)
    hub.lights.apply_wake_lights.assert_awaited_once_with(None)


async def test_dnd_during_weather_read_blocks_both_effects(hub):
    hub.lights.is_dnd_active.side_effect = [False, True]
    assert await hub.morning.execute() is False
    hub.tts.speak.assert_not_awaited()
    hub.lights.apply_wake_lights.assert_not_awaited()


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


@pytest.mark.parametrize("previous", [False, True])
@pytest.mark.parametrize("succeeds", [True, False])
async def test_morning_report_waits_for_disconnected_save(hub, monkeypatch, previous, succeeds):
    """An immediate status refresh must not present the pre-save schedule as final."""
    hub.morning.configure_schedule(hub.scheduler, hour=6, minute=40, volume=0, enabled=previous)
    saving, finish = asyncio.Event(), asyncio.Event()

    async def save(key, values):
        saving.set()
        await finish.wait()
        if not succeeds:
            raise OSError("failed to save")
        hub.stored[key] = values

    monkeypatch.setattr(routines, "save_setting", save)
    change = asyncio.create_task(update(hub, 7, 10, volume=11, enabled=not previous))
    await asyncio.wait_for(saving.wait(), 1)
    change.cancel()
    read = asyncio.create_task(routines.list_routines(hub.req))
    await asyncio.sleep(0)
    early = read.done()
    finish.set()
    with pytest.raises(asyncio.CancelledError if succeeds else OSError):
        await asyncio.wait_for(change, 1)
    rows = (await asyncio.wait_for(read, 1))["routines"]
    assert not early
    sunrise, wake = rows
    assert sunrise["enabled"] is wake["enabled"] is (not previous if succeeds else previous)
    assert (wake["time"], wake["volume"]) == (("07:10", 11) if succeeds else ("06:40", 0))
    hub.lights.apply_wake_lights.assert_not_awaited()
    hub.tts.speak.assert_not_awaited()


async def test_routine_report_during_startup(hub):
    hub.req.app.state.morning_routine = None
    assert (await routines.list_routines(hub.req))["routines"] == hub.scheduler.get_tasks()
    hub.req.app.state.scheduler = None
    assert await routines.list_routines(hub.req) == {"routines": []}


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
