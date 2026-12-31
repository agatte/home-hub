"""A physical Desk handoff and a later path release share the real mode composer."""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

from backend.api.routes import automation as route
from backend.api.schemas.automation import ScreenColorReport
from backend.services import screen_sync
from tests.test_kitchen_navigation_handoff import Walk


@pytest_asyncio.fixture
async def trip(monkeypatch, mock_hue, mock_hue_v2, mock_ws):
    walk = Walk(monkeypatch, mock_hue, mock_hue_v2, mock_ws)
    walk.start = walk.start.replace(hour=21)
    walk.now = walk.start
    walk.engine._current_mode = "idle"
    walk.engine._persist_override_state = AsyncMock()
    try:
        yield walk
    finally:
        await walk.engine.close()


async def _watch(trip):
    result = await trip.engine.report_activity(
        "watching", "process", factors=[{"key": "device", "value": "desktop"}],
    )
    assert result["semantic_disposition"] == "accepted"


async def _observe(trip, source):
    await trip.engine.notify_presence_observation(trip.fusion.get_source_reading(source))


def _path(trip):
    return tuple(
        state["bri"] if state["on"] else "off"
        for state in (trip.bridge._lights[lid] for lid in "134")
    )


async def _depart(trip, *, dest="couch", confidence=0.99, renew=False, report_time=20):
    await trip.tick(0, "desk")
    await _observe(trip, "desktop")
    await _watch(trip)
    assert trip.engine._desk_activity_owner is not None
    trip.bridge.set_light.reset_mock()
    for t in range(2, 31, 2):
        await trip.tick(t, dest if t >= 28 else None)
        if dest == "couch" and t >= 28:
            reading = trip.fusion.get_source_reading("latitude")
            trip.fusion.on_observation(replace(reading, face_confidence=confidence))
            assert trip.fusion.latest_strong_zone() == "couch"
        await _observe(trip, "desktop")
        await _observe(trip, "latitude")
        if renew and t <= report_time < t + 2:
            trip.now = trip.start + timedelta(seconds=report_time)
            await _watch(trip)
        if t == 28:
            await trip.engine.notify_camera_commit()
    assert trip.engine._desk_authority_decision.disposition == "loss_dwell"
    assert not ({"3", "4"} & trip.engine._transit_light_overrides.keys())
    assert _path(trip) == ((120, 60, 60) if trip.start.hour == 21 else (100, 40, 40))


@pytest.mark.parametrize("hour,rest", [(21, 45), (23, 35)])
@pytest.mark.parametrize("dest,confidence", [("couch", 0.25), ("couch", 0.99), ("bed", None)])
@pytest.mark.parametrize("first", ["deadline", "desktop", "latitude"])
async def test_departure_release_at_loss_deadline(trip, hour, rest, dest, confidence, first):
    trip.start = trip.start.replace(hour=hour)
    await _depart(trip, dest=dest, confidence=confidence)
    engine = trip.engine
    await trip.tick(32, dest)
    if first == "deadline":
        assert await engine._reconcile_desk_activity_from_physical_source()
    else:
        await _observe(trip, first)
    assert engine._desk_activity_owner is None
    assert engine.current_mode == "idle" and engine._mode_source_key == "time"
    assert _path(trip) == (100 if hour == 23 else rest, "off", "off")
    assert not await engine._reconcile_desk_activity_from_physical_source()
    for t in range(34, 121, 2):
        await trip.tick(t, dest)
        await _observe(trip, "latitude")
        await _observe(trip, "desktop")
        if t in (60, 120):
            await engine._apply_mode(engine.current_mode)
    assert not engine._transit_light_overrides
    assert _path(trip) == (rest, "off", "off")
    assert trip.commands("3") == trip.commands("4")
    assert [c["on"] for c in trip.commands("3")] == [True, False]


@pytest.mark.parametrize("change", [
    "desk", "manual_mode", "away", "dnd", "disabled", "external_off", "newer_activity",
])
async def test_observation_release_rechecks_after_await(trip, monkeypatch, change):
    await _depart(trip)
    engine = trip.engine
    await trip.tick(32, "couch")
    trip.bridge.set_light.reset_mock()

    async def change_owner(**kwargs):
        assert engine._desk_authority_decision.disposition == "released"
        if change == "desk":
            await trip.tick(34, "desk")
        elif change == "manual_mode":
            engine._manual_override = True
            engine._override_mode = "working"
        elif change == "dnd":
            monkeypatch.setattr(engine, "is_dnd_active", lambda: True)
        elif change == "disabled":
            engine._enabled = False
        elif change == "newer_activity":
            engine._current_mode = "gaming"
        elif change == "away":
            engine._away_hold = True
        else:
            engine._external_off_detected = True

    monkeypatch.setattr(engine, "_evaluate_physical_context_relax", change_owner)
    await _observe(trip, "desktop")
    assert engine.current_mode != "idle"
    trip.bridge.set_light.assert_not_awaited()


async def test_later_manual_owner_survives_camera_first_release(trip):
    await _depart(trip)
    trip.engine.mark_light_manual("1", {"on": False})
    await trip.tick(32, "couch")
    trip.bridge.set_light.reset_mock()
    await _observe(trip, "latitude")
    assert not trip.commands("1")
    assert "1" in trip.engine.manual_light_overrides
    assert trip.commands("3") == trip.commands("4")
    assert [c["on"] for c in trip.commands("3")] == [False]


@pytest.mark.parametrize("zone", ["bed", "couch"])
@pytest.mark.parametrize("hold", [None, "dnd", "queued"])
async def test_paused_chromatic_frame_holds_until_next_eligible_video(trip, monkeypatch, zone, hold):
    class Wall(datetime):
        @classmethod
        def now(cls, tz=None):
            return trip.now.astimezone(tz)

    for module in (screen_sync, route):
        monkeypatch.setattr(module, "datetime", Wall)
    engine = trip.engine
    sync = screen_sync.ScreenSyncService(trip.bridge, target_light_ids=["2", "5"])
    sync.set_lighting_authority_validator(engine.lighting_transition_boundary, engine.validate_screen_sync_lease)
    engine._screen_sync = sync
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        automation=engine, presence=trip.fusion, screen_sync=sync,
    )))
    await _watch(trip)

    async def frame(media):
        return await route.receive_screen_color(
            ScreenColorReport(r=255, g=180, b=80, source="desktop", foreground_media=media), req,
        )

    await trip.tick(0, "desk")
    await engine.notify_camera_commit()
    assert (await frame(True))["applied"]
    assert trip.commands("2")[-1]["bri"] == 94
    original_at = sync.last_color_at
    trip.bridge.set_light.reset_mock()
    for t in range(5, 36, 5):
        await trip.tick(t, zone)
        await engine.notify_camera_commit()
        paused = await frame(False)
        assert not paused["applied"] and paused["reason"] == "watching_foreground_not_media"
        assert sync.last_color_at == original_at
        assert sync.held_owned_light_ids() == {"2", "5"}
    assert not trip.commands("2") and not trip.commands("5")
    await trip.tick(40, zone)
    if hold:
        trip.bridge.set_light.reset_mock()
        engine._dnd._persist = AsyncMock()
        if hold == "dnd":
            await engine.enable_dnd(1)
        async with engine.lighting_transition_boundary.serialized():
            pending = asyncio.create_task(frame(True))
            await asyncio.sleep(0)
            if hold == "queued":
                assert not pending.done()
                await engine.enable_dnd(1)
        assert not (await pending)["applied"]
        assert sync.last_color_at == original_at
        if hold == "dnd":
            assert sync.held_owned_light_ids() == {"2", "5"}
        else:
            assert not sync.held_owned_light_ids()
        await engine.clear_dnd()
        trip.bridge.set_light.assert_not_awaited()
        await trip.tick(42, zone)
    assert (await frame(True))["applied"]
    assert not sync.held_owned_light_ids()
    assert trip.commands("2")[-1]["bri"] <= 30
    assert trip.commands("5")[-1]["bri"] <= 18


@pytest.mark.parametrize("block", ["scene", "dnd", "disabled"])
@pytest.mark.parametrize("queued", [True, False])
async def test_release_does_not_recompose_over_another_owner(trip, block, queued):
    await _depart(trip)
    await trip.tick(32, "couch")
    engine = trip.engine
    trip.bridge.set_light.reset_mock()
    scene = ("watching", "night", "test", "bridge")

    def protect():
        if block == "scene":
            engine._active_scene_override_key = scene
        elif block == "dnd":
            engine.is_dnd_active = lambda: True
        else:
            engine._enabled = False

    if queued:
        async with engine.lighting_transition_boundary.serialized():
            job = asyncio.create_task(_observe(trip, "desktop"))
            await asyncio.sleep(0)
            assert not job.done()
            protect()
        await job
    else:
        protect()
        await _observe(trip, "desktop")
    if block == "scene":
        assert engine._active_scene_override_key == scene
    trip.bridge.set_light.assert_not_awaited()


@pytest.mark.parametrize("paused", [False, True])
@pytest.mark.parametrize("destination", ["bed", "couch", "absent"])
async def test_established_desktop_viewing_survives_desk_loss(trip, monkeypatch, paused, destination):
    from backend.api import _guards
    from backend.api.routes.camera import PresenceObservation, post_observation
    from backend.services import automation_engine
    from backend.services.pc_agent import activity_detector as detector
    from tests.test_activity_detector import _make_detector

    class Wall(datetime):
        @classmethod
        def now(cls, tz=None):
            return trip.now.astimezone(tz) if tz else trip.now.replace(tzinfo=None)

    for module in (screen_sync, route, _guards, automation_engine, detector):
        monkeypatch.setattr(module, "datetime", Wall)
    monkeypatch.setattr(detector, "time", SimpleNamespace(monotonic=lambda: float(t)))
    monkeypatch.setattr(detector, "get_game_processes", lambda: set())
    monkeypatch.setattr(detector, "_device_role", lambda: "desktop")
    activity = _make_detector(
        processes={"firefox.exe"}, fg_proc="firefox.exe",
        fg_title="Example - YouTube", idle_seconds=52,
    )
    activity._poll_lol_champion = lambda *_: None
    activity._pause_media = lambda *_: pytest.fail("unexpected media action")
    activity._browser_playback_status = lambda *_: "playing" if playing else "paused"
    engine = trip.engine
    sync = screen_sync.ScreenSyncService(trip.bridge, target_light_ids=["2", "5"])
    sync.set_lighting_authority_validator(engine.lighting_transition_boundary, engine.validate_screen_sync_lease)
    engine._screen_sync = sync
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        automation=engine, presence=trip.fusion, screen_sync=sync,
    )))
    for t in range(0, 41, 5):
        trip.now = trip.start + timedelta(seconds=t)
        playing = not paused or t in {0, 40}
        # A Desk-confirming observation must actually precede the accepted
        # report. Otherwise the physical owner never exists.
        bed = t > 0 and destination == "bed"
        await post_observation(PresenceObservation(
            source="desktop", captured_at=trip.now, face_present=t == 0,
            detection_source="face" if not t else "pose" if bed else None,
            zone="desk" if not t else "bed" if bed else None,
        ), req)
        if t and destination == "couch":
            # Latitude publishes through fusion in-process.
            from backend.services.presence_fusion import PresenceReading

            trip.fusion.on_observation(PresenceReading(
                source="latitude", captured_at=trip.now, face_present=True,
                detection_source="yolo", zone="couch", face_confidence=0.99,
            ))
            await _observe(trip, "latitude")
            if t == 5:
                await engine.notify_camera_commit()
        mode = activity.detect()
        assert mode == "watching"
        if activity.has_changed(mode) or t % 15 == 0:
            result = await route.report_activity(route.ActivityReport(
                mode=mode, source="process", factors=activity.build_factors(),
                detected_at=trip.now.isoformat(),
            ), req)
            assert result["accepted_mode"] == "watching"
        if t == 0:
            assert engine._desk_activity_owner is not None
        if t == 30:
            trip.bridge.set_light.reset_mock()
            accepted = engine._last_process_semantic_by_device["desktop"]
            reported_at = engine._last_mode_source_report_at["process:desktop"]
        if t >= 35:
            assert engine._desk_activity_owner is None
            assert engine._last_process_semantic_by_device["desktop"] is accepted
            assert engine._last_mode_source_report_at["process:desktop"] == reported_at
        assert engine.current_mode == "watching"
        if t >= 35:
            assert not any(trip.commands(lid) for lid in ("1", "3", "4", "6"))
        frame = await route.receive_screen_color(
            ScreenColorReport(r=255, g=180, b=80, source="desktop", foreground_media=playing), req,
        )
        if not playing:
            assert not frame["applied"] and sync.held_owned_light_ids() == {"2", "5"}
        if t == 40:
            assert frame["applied"]
            assert trip.bridge._lights["2"]["bri"] <= 30
            assert trip.bridge._lights["5"]["bri"] <= 18


@pytest.mark.parametrize("deadline_first", [False, True])
async def test_same_desktop_watching_renewal_during_older_release_await(
    trip, monkeypatch, deadline_first,
):
    engine = trip.engine
    allow_deadline, finished = asyncio.Event(), asyncio.Event()
    reconcile = engine._reconcile_desk_activity_from_physical_source

    async def ordered_reconciliation():
        if asyncio.current_task() is not engine._desk_authority_expiry_task:
            return await reconcile()
        await allow_deadline.wait()
        result = await reconcile()
        finished.set()
        return result

    monkeypatch.setattr(engine, "_reconcile_desk_activity_from_physical_source", ordered_reconciliation)
    await _depart(trip, dest="bed", renew=True)
    await trip.tick(35, "bed")
    previous = engine._desk_activity_owner
    entered, resume = asyncio.Event(), asyncio.Event()
    original = engine._evaluate_physical_context_relax
    sync = screen_sync.ScreenSyncService(trip.bridge, target_light_ids=["2", "5"])
    sync.set_lighting_authority_validator(engine.lighting_transition_boundary, engine.validate_screen_sync_lease)
    engine._screen_sync = sync
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        automation=engine, presence=trip.fusion, screen_sync=sync,
    )))

    async def wait_before_handoff(**kwargs):
        if kwargs["trigger"] == "presence:desktop":
            entered.set()
            await resume.wait()
        return await original(**kwargs)

    monkeypatch.setattr(engine, "_evaluate_physical_context_relax", wait_before_handoff)
    pending = asyncio.create_task(_observe(trip, "desktop"))
    await asyncio.wait_for(entered.wait(), timeout=2)
    try:
        trip.now += timedelta(seconds=0.1)
        assert previous is not None
        if deadline_first:
            allow_deadline.set()
            engine._desk_authority_wakeup.set()
            await asyncio.wait_for(finished.wait(), timeout=2)
            assert engine._desk_activity_owner is None
        await _watch(trip)
        assert engine._desk_activity_owner == (None if deadline_first else previous)
        result = await route.receive_screen_color(
            ScreenColorReport(r=255, g=180, b=80, source="desktop", foreground_media=True), req,
        )
        assert result["applied"]
        accepted = engine._last_process_semantic_by_device["desktop"]
        trip.bridge.set_light.reset_mock()
    finally:
        resume.set()
    await pending
    allow_deadline.set()
    assert engine._desk_activity_owner is None
    assert engine.current_mode == "watching"
    assert engine._last_process_semantic_by_device["desktop"] is accepted
    assert engine._last_mode_source_report_at["process:desktop"] == accepted.received_at
    assert not trip.commands("2") and not trip.commands("5")
    assert _path(trip) == (45, "off", "off")


@pytest.mark.parametrize("evidence", ["missing", "stale", "future", "different_device"])
async def test_unavailable_continuation_cannot_keep_abandoned_desk(trip, evidence):
    await _depart(trip)
    engine = trip.engine
    await trip.tick(32, "couch")
    semantics = engine._last_process_semantic_by_device
    accepted = semantics.pop("desktop")
    if evidence != "missing":
        stamp = trip.now - timedelta(seconds=301) if evidence == "stale" else trip.now + timedelta(seconds=1)
        if evidence == "different_device":
            semantics["latitude"] = replace(accepted, device="latitude", received_at=trip.now)
        else:
            semantics["desktop"] = replace(accepted, received_at=stamp)
    await _observe(trip, "desktop")
    assert engine.current_mode == "idle"
    assert engine._desk_activity_owner is None
    assert _path(trip) == (45, "off", "off")


@pytest.mark.parametrize("mode", ["gaming", "working", "social", "watching"])
async def test_accepted_desktop_activity_during_loss_keeps_its_original_epoch(trip, mode):
    engine = trip.engine
    for t in range(0, 36, 5):
        await trip.tick(t, "desk" if not t else "bed")
        await _observe(trip, "desktop")
        if t % 15 == 0:
            result = await engine.report_activity(
                mode, "process", factors=[{"key": "device", "value": "desktop"}],
            )
            assert result["semantic_disposition"] == "accepted"
        if t == 30:
            report = engine._last_process_semantic_by_device["desktop"]
            assert engine._desk_activity_owner is not None
            revision = engine._mode_transition_revision
            trip.bridge.set_light.reset_mock()
    assert engine._desk_activity_owner is None
    assert engine._last_process_semantic_by_device["desktop"] is report
    assert engine._mode_transition_revision == revision
    assert engine.current_mode == mode and engine._mode_source_key == "process:desktop"
    trip.bridge.set_light.assert_not_awaited()


@pytest.mark.parametrize("renew", [True, False])
async def test_disputed_release_abstains_then_resolves_with_couch(trip, renew):
    from backend.services.presence_fusion import PresenceReading

    await _depart(trip, renew=renew)
    engine = trip.engine
    owner = engine._desk_activity_owner
    await trip.tick(32, "couch")
    trip.bridge.set_light.reset_mock()
    trip.fusion.on_observation(PresenceReading(
        source="desktop", captured_at=trip.now, face_present=True, zone="desk", detection_source="face",
    ))
    await _observe(trip, "desktop")
    assert engine._desk_authority_decision.disposition == "conflict"
    assert engine._desk_activity_owner is owner
    trip.bridge.set_light.assert_not_awaited()
    await trip.tick(34, "couch")
    await _observe(trip, "latitude")
    assert engine._desk_activity_owner is None
    assert engine.current_mode == ("watching" if renew else "idle")
    assert _path(trip) == (45, "off", "off")
    assert trip.commands("3") == trip.commands("4")
    assert [cmd["on"] for cmd in trip.commands("3")] == [False]


@pytest.mark.asyncio
@pytest.mark.parametrize("block", ["dnd", "disabled", "open"])
@pytest.mark.parametrize("queued", [False, True])
async def test_camera_commit_obeys_existing_and_queued_locks(trip, monkeypatch, block, queued):
    from backend.api import _guards
    from backend.api.routes.camera import PresenceObservation, post_observation

    class Wall(datetime):
        @classmethod
        def now(cls, tz=None):
            return trip.now.astimezone(tz)

    monkeypatch.setattr(_guards, "datetime", Wall)
    engine = trip.engine
    engine._dnd._persist = AsyncMock()
    # Exercise the stale Desk owner on lock entry and an independent
    # activity session when the camera write can actually queue.
    if queued or block == "open":
        await _watch(trip)
    await trip.tick(0, "desk")
    await _observe(trip, "desktop")
    if not queued and block != "open":
        await _watch(trip)
    for t in range(2, 27, 2):
        await trip.tick(t)
        await _observe(trip, "desktop")
        await _observe(trip, "latitude")
    assert _path(trip) == (120, 60, 60)

    async def lock():
        if block == "dnd":
            await engine.enable_dnd(1)
        if block == "disabled":
            engine.enabled = False

    trip.now = trip.start + timedelta(seconds=27)
    if not queued:
        await lock()
    trip.bridge.set_light.reset_mock()
    trip.now += timedelta(seconds=1)
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        automation=engine, presence=trip.fusion,
    )))
    async with engine.lighting_transition_boundary.serialized():
        task = asyncio.create_task(post_observation(PresenceObservation(
            source="desktop", captured_at=trip.now, face_present=False,
            detection_source="pose", zone="bed",
        ), req))
        await asyncio.sleep(0)
        if queued:
            assert not task.done()
            await lock()
    await task
    assert trip.fusion.latest_strong_zone() == "bed"
    if block == "open":
        assert trip.commands("2") and trip.commands("5")
    else:
        trip.bridge.set_light.assert_not_awaited()


@pytest.mark.parametrize("block,foreground", [
    ("dnd", True), ("dnd", False), ("dnd", None),
    ("disabled", True), ("disabled", False), ("disabled", None), ("expired_media", False),
])
async def test_frames_received_during_lock_cannot_cross_expiry_or_revive_old_hold(
    trip, monkeypatch, block, foreground,
):
    from backend.services import dnd_manager

    class Wall(datetime):
        @classmethod
        def now(cls, tz=None):
            return trip.now.astimezone(tz)

    for module in (screen_sync, route, dnd_manager):
        monkeypatch.setattr(module, "datetime", Wall)
    engine = trip.engine
    engine._dnd._persist = AsyncMock()
    sync = screen_sync.ScreenSyncService(trip.bridge, target_light_ids=["2", "5"])
    sync.set_lighting_authority_validator(engine.lighting_transition_boundary, engine.validate_screen_sync_lease)
    engine._screen_sync = sync
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        automation=engine, presence=trip.fusion, screen_sync=sync,
    )))

    async def frame(media):
        return await route.receive_screen_color(
            ScreenColorReport(r=255, g=180, b=80, source="desktop", foreground_media=media), req,
        )

    await _watch(trip)
    await trip.tick(0, "desk")
    assert (await frame(True))["applied"]
    original = sync.last_color_at
    if block == "dnd":
        await engine.enable_dnd(1)
    elif block == "disabled":
        engine.enabled = False
    await trip.tick(1, "bed")
    await trip.tick(59.95, "bed")
    assert not sync.fresh_owned_light_ids()
    trip.bridge.set_light.reset_mock()
    async with engine.lighting_transition_boundary.serialized():
        task = asyncio.create_task(frame(foreground))
        await asyncio.sleep(0)
        assert not sync.held_owned_light_ids()
        trip.now += timedelta(seconds=0.1)
        assert not engine.is_dnd_active()
        if block == "disabled":
            engine.enabled = True
    assert not (await task)["applied"]
    assert not sync.fresh_owned_light_ids() and sync.last_color_at == original
    trip.bridge.set_light.assert_not_awaited()
    await engine.reapply_current_mode(force_resend=True)
    assert (trip.commands("2")[-1]["bri"], trip.commands("5")[-1]["bri"]) == (20, 12)
    assert (await frame(True))["applied"]
    assert trip.commands("2")[-1]["bri"] <= 30


@pytest.mark.parametrize("pause", ["lock", "worker"])
@pytest.mark.parametrize("via", ["observation", "deadline"])
@pytest.mark.parametrize("returned", ["none", "camera", "camera_and_report", "report_then_camera"])
async def test_queued_bed_release_yields_to_new_same_session_desk(trip, monkeypatch, via, returned, pause):
    from contextlib import asynccontextmanager

    from backend.api import _guards
    from backend.api.routes.camera import PresenceObservation, post_observation
    from tests.test_ws_manual_light_guard import soft_latched_bridge

    class Wall(datetime):
        @classmethod
        def now(cls, tz=None):
            return trip.now.astimezone(tz)

    monkeypatch.setattr(_guards, "datetime", Wall)
    engine = trip.engine
    prior_beat = returned == "report_then_camera"
    await _depart(trip, dest="bed", renew=True, report_time=17.1 if prior_beat else 20)
    if not prior_beat:
        await _watch(trip)
    assert engine._deferred_path_owner is not None
    _, hue, _, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    engine._hue = hue
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        automation=engine, presence=trip.fusion,
    )))

    async def post(desk):
        await post_observation(PresenceObservation(
            source="desktop", captured_at=trip.now, face_present=desk,
            detection_source="face" if desk else "pose", zone="desk" if desk else "bed",
            pose_visible_landmarks=None if desk else 17,
        ), req)

    trip.now = trip.start + timedelta(seconds=32)

    @asynccontextmanager
    async def stalled():
        if pause == "lock":
            async with engine.lighting_transition_boundary.serialized():
                yield
            return
        original = asyncio.to_thread

        async def suspend(fn, *args, **kwargs):
            if fn.__name__ == "guarded_call":
                queued.set()
                await release.wait()
            return await original(fn, *args, **kwargs)

        monkeypatch.setattr(asyncio, "to_thread", suspend)
        try:
            yield
        finally:
            release.set()

    queued, release = asyncio.Event(), asyncio.Event()
    async with stalled():
        pending = [asyncio.create_task(
            post(False) if via == "observation" else engine._reconcile_desk_activity_from_physical_source()
        )]
        await asyncio.sleep(0)
        if pause == "worker":
            await asyncio.wait_for(queued.wait(), 3)
        assert not pending[0].done() and engine._desk_activity_owner is None
        if prior_beat:
            trip.now += timedelta(milliseconds=100)
            pending.append(asyncio.create_task(_watch(trip)))
            await asyncio.sleep(0)
            assert not pending[-1].done()
        if returned != "none":
            trip.now = trip.start + timedelta(seconds=32.2)
            pending.append(asyncio.create_task(post(True)))
            await asyncio.sleep(0)
            if returned == "camera_and_report":
                pending.append(asyncio.create_task(_watch(trip)))
                await asyncio.sleep(0)
                assert engine._desk_activity_owner == (
                    engine._mode_transition_revision, "watching", "process:desktop",
                )
            else:
                assert engine._desk_activity_owner is None
    await asyncio.gather(*pending)
    assert [cmd["bri"] for lid, cmd in calls if lid == 2] == ([20] if returned == "none" else [90])
    assert all([cmd["on"] for lid, cmd in calls if lid == key] == [False] for key in (3, 4))


async def _night_video(trip, monkeypatch, configured):
    from tests.test_ws_manual_light_guard import soft_latched_bridge

    class Wall(datetime):
        @classmethod
        def now(cls, tz=None):
            return trip.now.astimezone(tz)

    for module in (screen_sync, route):
        monkeypatch.setattr(module, "datetime", Wall)
    await trip.tick(0, "bed")
    engine = trip.engine
    await _watch(trip)
    _, hue, _, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    engine._hue = hue
    engine.persist_manual_light_ownership = AsyncMock()
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    sync = screen_sync.ScreenSyncService(hue, target_light_ids=configured)
    sync.set_lighting_authority_validator(engine.lighting_transition_boundary, engine.validate_screen_sync_lease)
    engine._screen_sync = sync
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        automation=engine, presence=trip.fusion, screen_sync=sync,
    )))

    async def frame(media, rgb=(255, 180, 80)):
        return await route.receive_screen_color(
            ScreenColorReport(r=rgb[0], g=rgb[1], b=rgb[2], source="desktop", foreground_media=media), req,
        )

    return frame, sync, calls


@pytest.mark.parametrize("hour,zone", [
    (19, "bed"), (21, "desk"), (21, "bed"), (23, "desk"), (23, "bed"),
])
@pytest.mark.parametrize("refresh", ["heartbeat", "camera", "pause", "round_trip"])
async def test_same_watching_context_keeps_the_acknowledged_video_levels(
    trip, monkeypatch, hour, zone, refresh,
):
    trip.start = trip.start.replace(hour=hour)
    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    await trip.tick(1, zone, poll=False)
    await trip.engine.reapply_current_mode()
    # A steady white frame settles near the current ceiling on each lamp.
    for t in range(2, 52, 2):
        await trip.tick(t, zone, poll=False)
        assert (await frame(True, (255, 255, 255)))["applied"]
    before = [sync.fresh_authoritative_state(lid) for lid in "25"]
    assert all(target and "hue" in target and "ct" not in target for target in before)
    if refresh == "pause":
        for t in (52, 56, 60):
            await trip.tick(t, zone, poll=False)
            assert not (await frame(False))["applied"]
        assert sync.held_owned_light_ids() == {"2", "5"}
    if refresh == "round_trip":
        # Both location changes occur between video frames, with no static write.
        await trip.tick(51, "bed" if zone == "desk" else "desk", poll=False)
        await trip.engine.notify_camera_commit()
        await trip.tick(52, zone, poll=False)
    calls.clear()
    if refresh in {"camera", "round_trip"}:
        await trip.engine.notify_camera_commit()
    else:
        await trip.engine.reapply_current_mode(force_resend=False)
    assert not [lid for lid, _ in calls if lid in (2, 5)]
    assert (await frame(True, (255, 255, 255)))["applied"]
    assert [sync.fresh_authoritative_state(lid) for lid in "25"] == before


@pytest.mark.parametrize("hour,zone,limits,expected", [
    (13, "desk", None, (160, 70)),
    (19, "bed", None, (30, 15)),
    (21, "bed", None, (20, 12)),
    (23, "bed", None, (20, 12)),
    (19, "bed", (11, 7), (11, 7)),
    (21, "desk", (11, 7), (90, 12)),
])
async def test_expired_video_returns_to_the_current_static_plan_once(
    trip, monkeypatch, hour, zone, limits, expected,
):
    trip.start = trip.start.replace(hour=hour)
    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    if limits:
        for lid, cap in zip("25", limits):
            sync.set_cap_override("watching", "bed", "reclined", cap, lid)
    await trip.tick(1, zone, poll=False)
    await trip.engine.reapply_current_mode()
    for t in range(2, 18, 2):
        await trip.tick(t, zone, poll=False)
        assert (await frame(True, (0, 0, 0)))["applied"]
    calls.clear()
    await trip.tick(23, zone, poll=False)
    await trip.engine.reapply_current_mode(force_resend=False)
    assert not [lid for lid, _ in calls if lid in (2, 5)]
    for t in (24, 60):
        await trip.tick(t, zone, poll=False)
        assert not sync.fresh_owned_light_ids()
        await trip.engine.reapply_current_mode(force_resend=False)
    for lid, bri in zip((2, 5), expected):
        updates = [state for key, state in calls if key == lid]
        assert [state["bri"] for state in updates] == [bri]
        assert updates[0]["on"] and "ct" in updates[0] and "hue" not in updates[0]


@pytest.mark.parametrize("seconds,prune", [(3, True), (9, True), (30, True), (9, False)])
async def test_video_preserves_the_static_safety_plan_for_a_later_scene(
    trip, monkeypatch, seconds, prune,
):
    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    engine = trip.engine
    await engine.reapply_current_mode()
    assert (await frame(True))["applied"]
    await trip.tick(seconds, "bed", poll=False)
    engine.lighting_transition_boundary.wait_for_settle = AsyncMock()
    engine._hue_v2.activate_scene = AsyncMock(return_value=True)
    engine._hue_v2.stop_effect_all = AsyncMock(return_value=True)
    engine._scene_overrides = {"relax": {"night": "fixture-scene"}}
    calls.clear()
    if prune:
        assert sync.fresh_owned_light_ids() == ({"2", "5"} if seconds < 8 else set())
    assert await engine.set_manual_override("relax", source="api:fixture")
    if not prune:
        # Discovering expiry inside the transition invalidates its checkpoint.
        # The independent reapply may proceed after the owner has been pruned.
        engine._hue_v2.activate_scene.assert_not_awaited()
        assert not sync.fresh_owned_light_ids()
        await engine.reapply_current_mode(force_resend=False)
    engine._hue_v2.activate_scene.assert_awaited_once_with("fixture-scene")
    assert engine._active_scene_override_key == ("relax", "night", "fixture-scene", "bridge")
    if prune and seconds >= 8:
        assert not sync.fresh_owned_light_ids()
        for lid, bri in ((2, 20), (5, 12)):
            safety = [cmd for key, cmd in calls if key == lid]
            assert [cmd["bri"] for cmd in safety] == [bri]
            assert "ct" in safety[0] and "hue" not in safety[0]


@pytest.mark.parametrize("change", ["period", "ceiling"])
@pytest.mark.parametrize("stage", ["queue", "worker"])
async def test_expired_watching_cannot_bypass_a_newer_ceiling(trip, monkeypatch, change, stage):
    trip.start = trip.start.replace(hour=22, minute=59)
    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    engine = trip.engine
    engine.update_mode_brightness({"watching": 1.5})
    await trip.tick(51, "bed", poll=False)
    await engine.reapply_current_mode()
    assert (await frame(True, (0, 0, 0)))["applied"]
    await trip.tick(59.75, "bed", poll=False)
    calls.clear()
    boundary = engine.lighting_transition_boundary

    def change_limit():
        if change == "period":
            trip.now += timedelta(seconds=0.5)
        else:
            sync.set_cap_override("watching", "bed", "reclined", 11)

    if stage == "queue":
        async with boundary.serialized():
            task = asyncio.create_task(engine.reapply_current_mode(force_resend=False))
            await asyncio.sleep(0)
            assert not task.done()
            change_limit()
        await task
    else:
        validate = boundary.validate_dispatch
        visits = 0

        def tighten_after_preflight(validator):
            nonlocal visits
            result = validate(validator)
            if result[0] and any(lid == "2" for lid, _ in validator.dispatch_lease.light_generations):
                visits += 1
                if visits == 2:
                    change_limit()
            return result

        monkeypatch.setattr(boundary, "validate_dispatch", tighten_after_preflight)
        await engine.reapply_current_mode(force_resend=False)
        assert visits == 2
    assert not [cmd for lid, cmd in calls if lid == 2]
    await engine.reapply_current_mode(force_resend=False)
    assert [cmd["bri"] for lid, cmd in calls if lid == 2] == [25 if change == "period" else 11]


@pytest.mark.parametrize("hour", [18, 21])
async def test_first_frame_revoked_before_dispatch_keeps_the_existing_static_plan(
    trip, monkeypatch, hour,
):
    trip.start = trip.start.replace(hour=hour, minute=1)
    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    engine = trip.engine
    await engine.reapply_current_mode()
    calls.clear()
    boundary = engine.lighting_transition_boundary
    validate = boundary.validate_dispatch
    paused = False

    def pause_after_preflight(validator):
        nonlocal paused
        result = validate(validator)
        if result[0] and not paused:
            paused = True
            sync.refresh_watching_hold("desktop", ["2", "5"])
        return result

    monkeypatch.setattr(boundary, "validate_dispatch", pause_after_preflight)
    assert not (await frame(True))["applied"]
    assert paused and not calls and not sync.fresh_owned_light_ids()
    await engine.reapply_current_mode(force_resend=False)
    assert not [lid for lid, _ in calls if lid in (2, 5)]


@pytest.mark.parametrize("block", ["dnd", "disabled"])
@pytest.mark.parametrize("changed", [False, True])
async def test_video_mismatch_after_quiet_time_needs_the_same_unreplaced_lamp(
    trip, monkeypatch, block, changed,
):
    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    engine = trip.engine
    engine._dnd._persist = AsyncMock()
    await engine.reapply_current_mode()
    assert (await frame(True))["applied"]
    await trip.tick(1, "bed", poll=False)
    if block == "dnd":
        await engine.enable_dnd(10)
    else:
        engine.enabled = False
    calls.clear()
    if changed:
        # Another writer now owns an equal-valued physical receipt for Shade.
        sync.synchronize_physical_state("2", sync.fresh_authoritative_state("2"))
    await trip.tick(10, "bed", poll=False)
    assert not sync.fresh_owned_light_ids()
    await engine.reapply_current_mode(force_resend=False)
    assert not [lid for lid, _ in calls if lid in (2, 5)]
    if block == "dnd":
        await engine.clear_dnd()
    else:
        engine.enabled = True
    await _watch(trip)
    await trip.tick(15, "bed", poll=False)
    await _watch(trip)
    expected = [(5, 12)] if changed else [(2, 20), (5, 12)]
    assert sorted((lid, cmd["bri"]) for lid, cmd in calls if lid in (2, 5)) == expected
    assert all("ct" in cmd and "hue" not in cmd for lid, cmd in calls if lid in (2, 5))


async def test_expired_video_retries_only_the_failed_static_lamp(trip, monkeypatch):
    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    engine = trip.engine
    await engine.reapply_current_mode()
    assert (await frame(True))["applied"]
    await trip.tick(8, "bed", poll=False)
    assert not sync.fresh_owned_light_ids()
    calls.clear()
    write = engine._hue.set_light
    attempts = []

    async def fail_first(lid, cmd):
        attempts.append(lid)
        if lid == "2" and attempts.count(lid) == 1:
            return False
        return await write(lid, cmd)

    monkeypatch.setattr(engine._hue, "set_light", fail_first)
    for _ in range(3):
        await engine.reapply_current_mode(force_resend=False)
    assert attempts.count("2") == 2 and attempts.count("5") == 1
    assert sorted((lid, cmd["bri"]) for lid, cmd in calls if lid in (2, 5)) == [(2, 20), (5, 12)]


async def test_static_sunset_is_unchanged_without_a_video_in_this_watching_session(
    trip, monkeypatch,
):
    trip.start = trip.start.replace(hour=18, minute=1)
    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    engine = trip.engine

    async def static_levels():
        calls.clear()
        await engine.reapply_current_mode()
        return {lid: cmd["bri"] for lid, cmd in calls if lid in (2, 5)}

    # At one minute into the ordinary sunset ramp, neither fixture has
    # received any video. A projector handback must not cut this ramp short.
    assert await static_levels() == {2: 68, 5: 68}
    assert (await frame(True, (0, 0, 0)))["applied"]
    await trip.tick(9, "bed", poll=False)
    assert not sync.fresh_owned_light_ids()
    assert await static_levels() == {2: 40, 5: 22}
    assert await engine.set_manual_override("working", source="api:fixture")
    assert await engine.set_manual_override("watching", source="api:fixture")
    # Nine seconds later the normal glass-lamp ramp has stepped down once.
    assert await static_levels() == {2: 68, 5: 67}


@pytest.mark.parametrize("hour,zone,levels", [
    (19, "bed", (40, 22)), (23, "couch", (25, 15)), (23, None, (25, 15)),
])
async def test_video_timeout_respects_projector_ceiling_with_high_watching_multiplier(
    trip, monkeypatch, hour, zone, levels,
):
    trip.start = trip.start.replace(hour=hour)
    trip.engine.update_mode_brightness({"watching": 1.5})
    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    await trip.tick(1, zone, poll=False)
    await trip.engine.reapply_current_mode()
    assert (await frame(True, (0, 0, 0)))["applied"]
    calls.clear()
    for t in (9, 60):
        await trip.tick(t, zone, poll=False)
        await trip.engine.reapply_current_mode(force_resend=False)
    assert not sync.fresh_owned_light_ids()
    for lid, expected in zip((2, 5), levels):
        assert [cmd["bri"] for key, cmd in calls if key == lid] == [expected]


@pytest.mark.parametrize("choice", [{"on": False}, {"bri": 7}])
async def test_expired_video_yields_only_the_unclaimed_lamp(trip, monkeypatch, choice):
    from tests.test_ws_manual_light_guard import phone_command

    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    engine = trip.engine
    await engine.reapply_current_mode()
    assert (await frame(True))["applied"]
    assert await phone_command(engine, engine._hue, choice) == "acknowledged"
    calls.clear()
    await trip.tick(10, "bed", poll=False)
    await engine.reapply_current_mode(force_resend=False)
    assert not sync.fresh_owned_light_ids()
    assert [(lid, state["bri"]) for lid, state in calls if lid in (2, 5)] == [(5, 12)]
    assert "2" in engine.manual_light_overrides
    assert (await frame(True))["lights"] == ["5"]
    assert not [lid for lid, _ in calls if lid == 2]


async def test_sleep_retires_the_old_video_and_rejects_a_late_frame(trip, monkeypatch):
    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    engine = trip.engine
    await engine.reapply_current_mode()
    assert (await frame(True))["applied"]
    calls.clear()
    # Exercise real Sleep entry and stop before the timed fade.
    engine.lighting_transition_boundary.wait_for_settle = AsyncMock()
    engine._sleep_fade = AsyncMock()
    engine._persist_override_state.return_value = True
    assert await engine.set_manual_override("sleeping", source="api:fixture")
    assert not sync.fresh_owned_light_ids()
    for lid in (2, 5):
        assert [cmd["bri"] for key, cmd in calls if key == lid] == [20]
    calls.clear()
    await trip.tick(12, "desk", poll=False)
    assert not (await frame(True))["applied"]
    assert not calls


@pytest.mark.parametrize("origin,destination,first", [
    ("desk", "bed", (23, 14)), ("bed", "desk", (94, 16)),
])
async def test_watching_location_change_still_seeds_the_new_context(
    trip, monkeypatch, origin, destination, first,
):
    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    await trip.tick(1, origin, poll=False)
    await trip.engine.reapply_current_mode()
    assert (await frame(True))["applied"]
    await trip.tick(2, destination, poll=False)
    await trip.engine.notify_camera_commit()
    calls.clear()
    assert (await frame(True))["applied"]
    assert [sync.fresh_authoritative_state(lid)["bri"] for lid in "25"] == list(first)


@pytest.mark.parametrize("configured", [["2", "5"], ["1", "2", "3", "4", "5"]])
@pytest.mark.parametrize("pause", [True, False])
async def test_pause_cancels_every_unstarted_lamp_of_a_first_video_frame(
    trip, monkeypatch, configured, pause,
):
    frame, sync, calls = await _night_video(trip, monkeypatch, configured)
    async with trip.engine.lighting_transition_boundary.serialized():
        video = asyncio.create_task(frame(True))
        await asyncio.sleep(0)
        assert not video.done()
        if pause:
            assert not (await frame(False))["applied"]
    result = await video
    assert result["applied"] is not pause
    assert [lid for lid, cmd in calls] == ([] if pause else [2, 5])
    assert sync.fresh_owned_light_ids() == (set() if pause else {"2", "5"})
    assert not sync.held_owned_light_ids()
    if pause:
        assert sync.last_color_at is None
        assert (await frame(True))["applied"]
        assert [lid for lid, cmd in calls] == [2, 5]


@pytest.mark.parametrize("change", ["same", "release", "new_source", "expired", "first_hold", "owner"])
@pytest.mark.parametrize("second", [4, 8, 10, 22])
async def test_phone_off_queued_across_a_continuous_pause(trip, monkeypatch, change, second):
    from tests.test_ws_manual_light_guard import phone_command

    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    engine = trip.engine
    assert (await frame(True))["applied"]
    acknowledged = sync.last_color_at
    if change != "first_hold":
        for t in range(2, second, 2):
            trip.now = trip.start + timedelta(seconds=t)
            assert not (await frame(False))["applied"]
    else:
        trip.now = trip.start + timedelta(seconds=second - 2)
        assert (await frame(True))["applied"]
        acknowledged = sync.last_color_at
    calls.clear()
    boundary = engine.lighting_transition_boundary
    async with boundary.serialized():
        raw = boundary.authority.issue("trial", ["2"])
        intent = boundary.authority.issue("trial", ["2"], intent_only=True)
        off = asyncio.create_task(phone_command(engine, engine._hue, {"on": False}))
        await asyncio.sleep(0)
        assert not off.done()
        trip.now = trip.start + timedelta(seconds=second + (8 if change == "expired" else 0))
        if change == "release":
            sync.clear_watching_hold("desktop", ["2"])
        elif change == "new_source":
            sync.refresh_watching_hold("laptop", ["2"])
        else:
            if change == "owner":
                boundary.authority.invalidate(["2"])
            assert not (await frame(False))["applied"]
        assert not boundary.authority.valid(raw)
        assert not boundary.authority.valid(intent)
    assert await off == ("acknowledged" if change == "same" else "denied")
    assert sync.last_color_at == acknowledged
    assert calls == ([(2, {"on": False})] if change == "same" else [])
    if change == "same":
        assert sync.held_owned_light_ids() == {"5"}
        assert engine._state.manual_light_targets["2"] == {"on": False}


@pytest.mark.parametrize("reports", [2, 3])
@pytest.mark.parametrize("configured", [["2", "5"], ["1", "2", "3", "4", "5"]])
async def test_only_newest_queued_video_frame_can_start_each_lamp(trip, monkeypatch, configured, reports):
    frame, sync, calls = await _night_video(trip, monkeypatch, configured)
    queued = []
    colors = [(255, 0, 0), (0, 0, 255), (0, 255, 0)]
    async with trip.engine.lighting_transition_boundary.serialized():
        for rgb in colors[:reports - 1] + colors[-1:]:
            queued.append(asyncio.create_task(frame(True, rgb)))
            await asyncio.sleep(0)
            assert not queued[-1].done()
    results = await asyncio.gather(*queued)
    assert all(not item["applied"] for item in results[:-1])
    assert results[-1]["lights"] == ["2", "5"]
    assert [lid for lid, _ in calls] == [2, 5]
    assert calls[0][1]["hue"] == calls[1][1]["hue"] != 0
    assert sync.fresh_owned_light_ids() == {"2", "5"}


@pytest.mark.parametrize("secondary", ["desktop", "laptop"])
@pytest.mark.parametrize("separate", [True, False])
async def test_watching_frame_order_is_scoped_to_the_selected_lamps(secondary, separate):
    from tests.test_screen_sync_route import _FakeHue, _make_request, _owned_watching_engine

    hue = _FakeHue()
    sync = screen_sync.ScreenSyncService(hue, ["1", "2", "3", "4", "5"] if separate else ["2", "5"])

    async def submit(source, rgb):
        engine = _owned_watching_engine("desktop" if source == "desktop" else "latitude")
        engine._get_time_period = lambda: "night"
        return await route.receive_screen_color(
            ScreenColorReport(r=rgb[0], g=rgb[1], b=rgb[2], source=source, foreground_media=True),
            _make_request(engine, sync),
        )

    async with sync._transition_boundary.serialized():
        first = asyncio.create_task(submit("desktop", (255, 0, 0)))
        await asyncio.sleep(0)
        second = asyncio.create_task(submit(secondary, (0, 255, 0)))
        await asyncio.sleep(0)
        assert not first.done() and not second.done()
    early, late = await asyncio.gather(first, second)
    disjoint = separate and secondary == "laptop"
    assert early["applied"] == disjoint
    assert set(late["lights"]) == ({"1", "3", "4"} if disjoint else {"2", "5"})
    assert sorted(hue.lights_touched()) == (["1", "2", "3", "4", "5"] if disjoint else ["2", "5"])
    if not disjoint:
        assert hue.last_for("2")["hue"] == hue.last_for("5")["hue"] != 0


@pytest.mark.parametrize("left", [False, True])
async def test_queued_desk_heartbeat_cannot_paint_after_bed(trip, left):
    await trip.tick(0, "desk")
    await _observe(trip, "desktop")
    await _watch(trip)
    await trip.tick(14, "desk")
    await _observe(trip, "desktop")
    trip.engine._forget_dedup_light("2")
    trip.bridge.set_light.reset_mock()
    async with trip.engine.lighting_transition_boundary.serialized():
        pending = asyncio.create_task(_watch(trip))
        await asyncio.sleep(0)
        assert not pending.done()
        if left:
            await trip.tick(14.2, "bed", poll=False)
    await pending
    assert [cmd["bri"] for cmd in trip.commands("2")] == ([] if left else [90])


async def test_resolve_a_single_fused_zone_posture_for_watching(trip, monkeypatch):
    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    await trip.tick(1, "desk", poll=False)
    # The optional paired reader is authoritative even on a producer
    # fallback fixture where the older individual getters disagree.
    monkeypatch.setattr(type(trip.fusion), "latest_zone_posture", lambda self: ("bed", "reclined"), raising=False)
    observed = []
    apply = sync.apply_color

    async def capture(*args, **kwargs):
        observed.append((kwargs["zone"], kwargs["posture"]))
        return await apply(*args, **kwargs)

    monkeypatch.setattr(sync, "apply_color", capture)
    assert (await frame(True))["applied"]
    assert observed == [("bed", "reclined")] * 2
    assert trip.engine._current_zone_posture() == ("bed", "reclined")
    assert next(cmd["bri"] for lid, cmd in calls if lid == 2) <= 30


@pytest.mark.parametrize("lid", ["2", "5"])
@pytest.mark.parametrize("wait", ["boundary", "worker"])
@pytest.mark.parametrize("age,change", [
    (0, "bed"), (9, "bed"), (9, "couch"), (9, "lost"),
    (299.9, "expire"), (9, "same"), (0, "same"),
])
async def test_pending_watching_desk_color_expires_with_its_context(
    trip, monkeypatch, lid, wait, age, change,
):
    import time
    from backend.services import lighting_authority
    from backend.services.presence_fusion import PresenceReading

    frame, sync, calls = await _night_video(trip, monkeypatch, [lid])
    await trip.tick(1, "desk", poll=False)
    trip.now += timedelta(seconds=age)
    await _watch(trip)
    calls.clear()
    initial = trip.now
    start = time.monotonic()

    def elapsed():
        return start + (trip.now - initial).total_seconds()

    monkeypatch.setattr(lighting_authority, "_native_monotonic", elapsed)
    monkeypatch.setattr(route, "time", SimpleNamespace(monotonic=elapsed))
    boundary = trip.engine.lighting_transition_boundary

    def publish():
        trip.now += timedelta(milliseconds=200)
        if change == "lost":
            trip.fusion.invalidate_source("desktop")
        elif change in {"bed", "couch"}:
            trip.fusion.on_observation(PresenceReading(
                source="desktop" if change == "bed" else "latitude",
                captured_at=trip.now, zone=change,
                face_present=change == "couch", face_confidence=1.0,
                detection_source="pose" if change == "bed" else "yolo",
                pose_visible_landmarks=17,
            ))

    if wait == "boundary":
        async with boundary.serialized():
            pending = asyncio.create_task(frame(True))
            await asyncio.sleep(0)
            assert not pending.done()
            publish()
        result = await pending
    else:
        # Cross the final on-loop check, just before the native receipt.
        validate = boundary.validate_dispatch
        checked = 0

        def intercept(validator):
            nonlocal checked
            result = validate(validator)
            checked += 1
            if result[0] and checked == (2 if hasattr(validator, "accept_command") else 1):
                publish()
            return result

        monkeypatch.setattr(boundary, "validate_dispatch", intercept)
        result = await frame(True)
        assert trip.now != initial

    assert result["applied"] == (change == "same")
    if change == "same":
        assert len(calls) == 1 and sync.fresh_owned_light_ids() == {lid}
        return
    assert not calls and not sync.fresh_owned_light_ids()
    assert sync.last_color_at is None
    assert (await frame(True))["applied"]
    assert len(calls) == 1 and calls[0][1]["bri"] <= (30 if lid == "2" else 14)


@pytest.mark.parametrize("lid", ["2", "5"])
@pytest.mark.parametrize("period", ["night", "day", "evening"])
@pytest.mark.parametrize("change", ["bed", "manual", "replacement", "early", "normal"])
async def test_watching_target_requires_the_same_receipt_as_ownership(
    trip, monkeypatch, lid, period, change,
):
    from backend.services.lighting_authority import DeskAcceptanceGuard
    from backend.services.presence_fusion import PresenceReading

    frame, sync, calls = await _night_video(trip, monkeypatch, [lid])
    await trip.tick(0, "desk", poll=False)
    await trip.engine.reapply_current_mode(force_resend=True)
    if period == "night":
        trip.now += timedelta(seconds=9)
    assert (await frame(True, (255, 0, 0)))["applied"]
    prior = sync.fresh_authoritative_state(lid)
    assert prior["hue"] == 0
    sample = (sync._last_hue[lid], sync._last_sat[lid], sync._last_bri[lid])
    acknowledged = sync.last_color_at
    assert not (await frame(False))["applied"]
    assert sync.held_owned_light_ids() == {lid}
    calls.clear()
    # Exercise a real CT write after the first HSB target, not a deadband refresh.
    monkeypatch.setattr(trip.engine, "_get_time_period", lambda: period)
    commit = DeskAcceptanceGuard.commit
    checks = 0
    replacement = {"on": True, "ct": 330, "bri": 7}

    def intercept(guard, *args):
        nonlocal checks
        checks += 1
        if checks == (1 if change == "early" else 2):
            trip.now += timedelta(milliseconds=100)
            if change in {"bed", "early"}:
                trip.fusion.on_observation(PresenceReading(
                    source="desktop", captured_at=trip.now, face_present=False,
                    detection_source="pose", zone="bed", pose_visible_landmarks=17,
                ))
            elif change in {"manual", "replacement"}:
                trip.engine.mark_light_manual(lid, replacement)
                if change == "replacement":
                    sync.supersede_light(lid)
                    sync.synchronize_physical_state(lid, replacement)
        return commit(guard, *args)

    monkeypatch.setattr(DeskAcceptanceGuard, "commit", intercept)
    result = await frame(True, (0, 0, 255))
    assert checks == (1 if change == "early" else 2)
    assert len(calls) == (0 if change == "early" else 1)
    assert result["applied"] == (change == "normal")
    if change == "normal":
        target = sync.fresh_authoritative_state(lid)
        assert target["bri"] == calls[0][1]["bri"]
        assert ("ct" in target) == (period != "night")
        return
    assert (sync._last_hue[lid], sync._last_sat[lid], sync._last_bri[lid]) == sample
    assert sync.last_color_at == acknowledged
    if change == "early":
        # The worker definitively never sent anything. The older media is
        # still eligible for the intentional pause hold.
        assert sync.fresh_authoritative_state(lid) == prior
        assert not (await frame(False))["applied"]
        assert sync.held_owned_light_ids() == {lid}
        return
    assert sync.fresh_authoritative_state(lid) is None
    assert sync.authoritative_state(lid) == (replacement if change == "replacement" else None)
    if change in {"manual", "replacement"}:
        assert trip.engine._state.manual_light_targets[lid]["bri"] == 7
    assert not (await frame(False))["applied"]
    assert not sync.held_owned_light_ids()
    assert len(calls) == 1


@pytest.mark.parametrize("lid", ["2", "5"])
async def test_deadband_receipt_rejection_keeps_the_prior_physical_sample(trip, monkeypatch, lid):
    from backend.services.lighting_authority import DeskAcceptanceGuard

    frame, sync, calls = await _night_video(trip, monkeypatch, [lid])
    await trip.tick(0, "desk", poll=False)
    # Daylight CT remains identical across changes of video color.
    monkeypatch.setattr(trip.engine, "_get_time_period", lambda: "day")
    assert (await frame(True))["applied"]
    original = sync.fresh_authoritative_state(lid)
    stamp = sync.last_color_at
    calls.clear()
    trip.now += timedelta(seconds=1)
    monkeypatch.setattr(DeskAcceptanceGuard, "commit", lambda *args: None)
    assert not (await frame(True))["applied"]
    assert not calls and sync.last_color_at == stamp
    assert sync.fresh_authoritative_state(lid) == original


@pytest.mark.parametrize("change", ["pause", "green", "manual", "keep"])
@pytest.mark.parametrize("prior", [False, True])
async def test_ordinary_watching_rechecks_after_native_preflight(trip, monkeypatch, change, prior):
    import threading

    if change == "pause" and not prior:
        trip.start = trip.start.replace(hour=18, minute=1)
    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    if change == "pause" and not prior:
        await trip.engine.reapply_current_mode()
        assert {lid: cmd["bri"] for lid, cmd in calls if lid in (2, 5)} == {2: 68, 5: 68}
        calls.clear()
    if prior:
        assert (await frame(True, (0, 0, 255)))["applied"]
        calls.clear()
    previous = sync.last_color_at
    loop = asyncio.get_running_loop()
    ready, release = asyncio.Event(), threading.Event()
    boundary = trip.engine.lighting_transition_boundary
    original = boundary.dispatch_snapshot_valid

    def intercept(snapshot):
        loop.call_soon_threadsafe(ready.set)
        assert release.wait(3)
        return original(snapshot)

    monkeypatch.setattr(boundary, "dispatch_snapshot_valid", intercept)
    trip.now += timedelta(milliseconds=100)
    red = asyncio.create_task(frame(True, (255, 0, 0)))
    green = None
    try:
        await asyncio.wait_for(ready.wait(), 3)
        trip.now += timedelta(milliseconds=100)
        if change == "pause":
            assert not (await frame(False))["applied"]
        elif change == "green":
            green = asyncio.create_task(frame(True, (0, 255, 0)))
            await asyncio.sleep(0)
        elif change == "manual":
            trip.engine.mark_light_manual("2", {"on": False})
    finally:
        release.set()
    result = await red
    if change == "green":
        assert (await green)["lights"] == ["2", "5"]
        assert not result["applied"]
        assert [lid for lid, _ in calls] == [2, 5]
        assert calls[0][1]["hue"] == calls[1][1]["hue"] != 0
    elif change == "pause":
        assert not result["applied"] and not calls
        assert sync.last_color_at == previous
        assert sync.held_owned_light_ids() == ({"2", "5"} if prior else set())
        if not prior:
            # Neither lamp received video, so preserve the ordinary sunset ramp.
            await trip.engine.reapply_current_mode(force_resend=False)
            assert not [lid for lid, _ in calls if lid in (2, 5)]
    else:
        assert [lid for lid, _ in calls] == ([5] if change == "manual" else [2, 5])


@pytest.mark.parametrize("age,period", [(7.98, "night"), (7.98, "evening"), (299.98, "night")])
@pytest.mark.parametrize("elapsed", [0.019, 0.025])
async def test_watching_publication_cannot_extend_the_original_deadline(
    trip, monkeypatch, age, period, elapsed,
):
    import time
    from backend.services import lighting_authority

    frame, sync, calls = await _night_video(trip, monkeypatch, ["2"])
    await trip.tick(1, "desk", poll=False)
    trip.now += timedelta(seconds=age)
    await _watch(trip)
    assert (await frame(True, (255, 0, 0)))["applied"]
    calls.clear()
    original = sync.last_color_at
    sample = (sync._last_hue["2"], sync._last_sat["2"], sync._last_bri["2"])
    monkeypatch.setattr(trip.engine, "_get_time_period", lambda: period)
    commit = lighting_authority.DeskAcceptanceGuard.commit
    initial = time.monotonic()
    offset = 0

    def advance(guard, *args):
        nonlocal offset
        if calls:
            offset = elapsed
        return commit(guard, *args)

    monkeypatch.setattr(lighting_authority, "_native_monotonic", lambda: initial + offset)
    monkeypatch.setattr(route, "time", SimpleNamespace(monotonic=lambda: initial + offset))
    monkeypatch.setattr(lighting_authority.DeskAcceptanceGuard, "commit", advance)
    result = await frame(True, (0, 0, 255))
    assert len(calls) == 1 and offset == elapsed
    assert result["applied"] == (elapsed < 0.02)
    if period == "evening":
        assert calls[0][1]["ct"] == 400
    if elapsed > 0.02:
        assert (sync._last_hue["2"], sync._last_sat["2"], sync._last_bri["2"]) == sample
        assert sync.last_color_at == original
        assert sync.fresh_authoritative_state("2") is None
        assert not (await frame(False))["applied"]
        assert not sync.held_owned_light_ids()


@pytest.mark.parametrize("period", ["night", "evening"])
async def test_new_fill_cannot_replace_original_desk_frame_receipt(trip, monkeypatch, period):
    from backend.services import lighting_authority

    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    await trip.tick(1, "desk", poll=False)
    monkeypatch.setattr(trip.engine, "_get_time_period", lambda: period)
    init = lighting_authority.DeskAcceptanceGuard.__init__
    first = True

    def replace_desk(guard, *args, **kwargs):
        nonlocal first
        init(guard, *args, **kwargs)
        if first:
            first = False
            reading = trip.fusion.get_source_reading("desktop")
            trip.fusion.on_observation(replace(reading))

    monkeypatch.setattr(lighting_authority.DeskAcceptanceGuard, "__init__", replace_desk)
    assert not (await frame(True))["applied"]
    assert not first and not calls and not sync.fresh_owned_light_ids()
    assert (await frame(True))["lights"] == ["2", "5"]


@pytest.mark.parametrize("consumer", ["mode", "frame"])
async def test_lighting_reads_one_physical_sample_without_a_paired_producer(
    trip, monkeypatch, consumer,
):
    frame, _, _ = await _night_video(trip, monkeypatch, ["2", "5"])
    await trip.tick(1, "desk", poll=False)
    reading = trip.fusion.get_source_reading("desktop")
    trip.fusion.on_observation(replace(reading, posture="upright"))
    original = trip.fusion.latest_posture

    def interpose():
        trip.fusion.on_observation(replace(
            reading, face_present=False, zone="bed", detection_source="pose",
        ))
        return original()

    # An old two-call reader can observe Desk with the second sample's
    # posture. The existing aggregate samples once under the source gate.
    monkeypatch.setattr(trip.fusion, "latest_posture", interpose)
    if consumer == "mode":
        assert trip.engine._current_zone_posture() == ("desk", "upright")
    else:
        assert (await frame(True))["lights"] == ["2", "5"]
    assert trip.fusion.latest_zone() == "desk"


@pytest.mark.parametrize("block", ["dnd", "disabled"])
@pytest.mark.parametrize("callback,t", [
    ("loop", 12), ("loop", 60), ("expire", 30.1), ("invalidate", 12),
])
async def test_automatic_recompose_cannot_write_after_pause_ages_out(
    trip, monkeypatch, block, callback, t,
):
    from unittest.mock import MagicMock
    from backend import database
    from backend.services import dnd_manager
    from tests.test_automation_engine import _drive_one_tick

    frame, sync, calls = await _night_video(trip, monkeypatch, ["1", "2", "3", "4", "5"])
    engine = trip.engine
    monkeypatch.setattr(dnd_manager, "datetime", route.datetime)
    engine._dnd._persist = AsyncMock()
    engine._camera_service.zone = engine._camera_service.posture = None
    engine._check_external_off = AsyncMock(return_value=False)
    session = MagicMock()
    session.__aenter__.return_value.execute = AsyncMock(return_value=SimpleNamespace(fetchone=lambda: None))
    monkeypatch.setattr(database, "async_session", lambda: session)
    await trip.tick(0, "desk", poll=False)
    await engine.reapply_current_mode(force_resend=True)
    calls.clear()
    assert (await frame(True))["applied"]
    assert [cmd["bri"] for _, cmd in calls] == [94, 16]
    calls.clear()
    await trip.tick(2, poll=False)
    await frame(False)
    assert sync.held_owned_light_ids() == {"2", "5"}
    trip.now += timedelta(seconds=1)
    if block == "dnd":
        await engine.enable_dnd(2)
    else:
        engine.enabled = False
    for second in [5, 7.5, *range(10, int(t) + 1, 5)]:
        await trip.tick(second, poll=False)
        assert not (await frame(False))["applied"]
    await trip.tick(t, poll=False)
    assert not sync.fresh_owned_light_ids()

    async def fire():
        if callback == "loop":
            await _drive_one_tick(engine)
        elif callback == "expire":
            await engine._expire_fixture_comfort_desk_after(0)
        else:
            trip.fusion.invalidate_source("latitude")
            await engine._recompose_after_presence_invalidation("latitude")

    await fire()
    assert not calls
    if block == "dnd":
        await engine.clear_dnd()
    else:
        engine.enabled = True
    await fire()
    assert [cmd["bri"] for lid, cmd in calls if lid == 2] == [20]
    assert (await frame(True))["applied"]
    assert sync.fresh_authoritative_state("2")["bri"] <= 30


@pytest.mark.parametrize("producer", ["first", "camera"])
@pytest.mark.parametrize("age", [0, 9])
@pytest.mark.parametrize("change", ["bed", "couch", "unchanged", "dnd", "disabled", "manual"])
async def test_ordinary_watching_desk_plan_cannot_outlive_context(trip, producer, age, change):
    engine = trip.engine
    engine._dnd._persist = AsyncMock()
    await trip.tick(0, "desk", poll=False)
    trip.now += timedelta(seconds=age)
    if producer == "camera":
        await _watch(trip)
    trip.bridge.set_light.reset_mock()
    async with engine.lighting_transition_boundary.serialized():
        task = asyncio.create_task(_watch(trip) if producer == "first" else engine.notify_camera_commit())
        await asyncio.sleep(0)
        assert not task.done()
        if change in {"bed", "couch"}:
            await trip.tick(age + 0.25, change, poll=False)
        elif change == "manual":
            engine.mark_light_manual("2", {"on": False})
        elif change == "dnd":
            await engine.enable_dnd(1)
        elif change == "disabled":
            engine.enabled = False
    await task
    if change == "unchanged":
        assert [cmd["bri"] for cmd in trip.commands("2")] == [90 if age == 0 else 70]
    else:
        assert not trip.commands("2")
    if change in {"dnd", "disabled"}:
        trip.bridge.set_light.assert_not_awaited()
    if change in {"bed", "couch"} and age == 9:
        await engine.notify_camera_commit()
        assert [cmd["bri"] for cmd in trip.commands("2")] == [20]


@pytest.mark.parametrize("producer", ["first", "camera"])
@pytest.mark.parametrize("at", [0, 9, 299.9])
async def test_watching_desk_receipt_is_checked_after_worker_preflight(
    trip, monkeypatch, producer, at,
):
    from tests.test_ws_manual_light_guard import soft_latched_bridge

    engine = trip.engine
    await trip.tick(0, "desk", poll=False)
    trip.now += timedelta(seconds=at)
    if producer == "camera":
        await _watch(trip)
    _, hue, _, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    engine._hue = hue
    boundary = engine.lighting_transition_boundary
    hue.set_transition_boundary(boundary)
    validate = boundary.validate_dispatch
    changed = False

    def intercept(validator):
        nonlocal changed
        allowed, snapshot = validate(validator)
        if allowed and not changed:
            changed = True
            trip.now += timedelta(milliseconds=250)
            if at < 299:
                trip.fusion.invalidate_source("desktop")
        return allowed, snapshot

    monkeypatch.setattr(boundary, "validate_dispatch", intercept)
    if producer == "first":
        await _watch(trip)
    else:
        await engine.notify_camera_commit()
    assert changed
    assert not [state for lid, state in calls if lid == 2]


@pytest.mark.parametrize("lid", ["2", "5"])
@pytest.mark.parametrize("reply", ["missing", "partial", "timeout", "cancel"])
@pytest.mark.parametrize("replacement", [True, False])
async def test_uncertain_watching_write_retires_only_its_own_sample(
    trip, monkeypatch, lid, reply, replacement,
):
    from tests.test_ws_manual_light_guard import hold_native_ack

    frame, sync, calls = await _night_video(trip, monkeypatch, [lid])
    await trip.tick(0, "desk", poll=False)
    trip.now += timedelta(seconds=9)
    assert (await frame(True, (255, 0, 0)))["applied"]
    before = sync.last_color_at
    calls.clear()
    hue = trip.engine._hue
    write = hue._bridge.set_light

    def uncertain(light, command):
        result = write(light, command)
        if reply == "partial":
            return [[{"success": {f"/lights/{light}/state/on": True}}]]
        if reply == "timeout":
            raise TimeoutError
        return result if reply == "cancel" else None

    hue._bridge.set_light = uncertain
    hit, release = hold_native_ack(hue, lambda cmd: True)
    pending = asyncio.create_task(frame(True, (0, 0, 255)))
    other = {"on": True, "bri": 5, "ct": 330}
    try:
        await asyncio.wait_for(hit.wait(), 3)
        if replacement:
            sync.supersede_light(lid)
            sync.synchronize_physical_state(lid, other)
        if reply == "cancel":
            pending.cancel()
    finally:
        release.set()
    if reply == "cancel":
        with pytest.raises(asyncio.CancelledError):
            await pending
    else:
        assert not (await pending)["applied"]
    assert len(calls) == 1
    assert sync.last_color_at == before
    assert sync.authoritative_state(lid) == (other if replacement else None)
    assert sync.fresh_authoritative_state(lid) is None
    assert not (await frame(False))["applied"]
    assert not sync.held_owned_light_ids()
    assert len(calls) == 1


@pytest.mark.parametrize("stage", ["sample", "queue", "worker"])
@pytest.mark.parametrize("change", [
    "legacy", "weak", "unchanged", "equal", "unknown", "night", "upright",
    "weak_saved", "upright_saved", "equal_saved", "weak_default", "legacy_default",
])
async def test_watching_vetoes_only_levels_above_the_current_cap(trip, monkeypatch, stage, change):
    from backend.services.presence_fusion import PresenceReading

    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    entering_bed = change in {"legacy", "weak", "upright", "equal", "legacy_default"}
    await trip.tick(1, "couch" if entering_bed else "bed", poll=False)
    engine = trip.engine
    period = "evening"
    monkeypatch.setattr(engine, "_get_time_period", lambda now=None: period)
    # Seed the real evening Watching baseline (30/15), including smoothing.
    await engine.reapply_current_mode(force_resend=True)
    calls.clear()
    # Test the same saved ceiling before sampling and on Bed entry
    # during dispatch. A weak Couch posture alone cannot change the cap.
    saved = change.endswith("_saved")
    defaults = change.endswith("_default")
    change = change.removesuffix("_saved").removesuffix("_default")
    if change in {"legacy", "weak"} and not defaults:
        sync.set_cap_override("watching", "bed", "reclined", 24)
    if change == "upright":
        sync.set_cap_override("watching", "bed", "upright", 12)
    if change == "equal":
        sync.set_cap_override("watching", "bed", "reclined", 34, "2")
        sync.set_cap_override("watching", "bed", "reclined", 16, "5")
    changed = False

    def publish():
        nonlocal changed, period
        changed = True
        trip.now += timedelta(milliseconds=250)
        fusion = trip.fusion
        if entering_bed and change != "legacy":
            fusion.on_observation(replace(
                fusion.get_source_reading("desktop"), captured_at=trip.now,
                zone="bed", detection_source="pose", pose_visible_landmarks=17,
            ))
        if change == "unknown":
            fusion.invalidate_source("desktop")
        elif change == "night":
            period = "night"
        elif change in {"unchanged", "upright"}:
            fusion.on_observation(replace(
                fusion.get_source_reading("desktop"), captured_at=trip.now,
                posture="upright" if change == "upright" else None,
            ))
        else:
            legacy = change == "legacy"
            fusion.on_observation(PresenceReading(
                source="latitude", captured_at=trip.now, face_present=True,
                face_confidence=.92 if legacy else .30, detection_source="pose" if legacy else "face",
                zone="bed" if legacy else "couch", posture="reclined",
            ))

    boundary = engine.lighting_transition_boundary
    if stage == "sample":
        fusion_type = type(trip.fusion)
        reader = "latest_zone_posture" if hasattr(fusion_type, "latest_zone_posture") else "get_status"
        original = getattr(fusion_type, reader)

        def after_sample(fusion):
            snapshot = original(fusion)
            if not changed:
                publish()
            return snapshot

        monkeypatch.setattr(fusion_type, reader, after_sample)
    elif stage == "worker":
        validate = boundary.validate_dispatch

        def preflight(validator):
            result = validate(validator)
            if result[0] and not changed:
                publish()
            return result

        monkeypatch.setattr(boundary, "validate_dispatch", preflight)
    async with boundary.serialized():
        pending = asyncio.create_task(frame(True, (249, 124, 49)))
        await asyncio.sleep(0)
        assert not pending.done()
        if stage == "queue":
            publish()
    result = await pending
    assert changed
    expected = {
        "legacy": {5: 17}, "weak": {5: 17}, "upright": {5: 17}, "equal": {2: 34},
        "night": {2: 30, 5: 16} if stage == "sample" else {5: 17},
    }.get(change, {2: 34, 5: 17})
    if defaults:
        expected = {2: 34, 5: 17}
    if saved:
        # A pre-existing cap affects the target before the 40% evening
        # smoothing step. The first rise from 30 toward 34 is 31.
        expected = {"weak": {2: 24, 5: 17}, "upright": {2: 12, 5: 17}, "equal": {2: 31, 5: 15}}[change]
    assert [(lid, state["bri"]) for lid, state in calls] == list(expected.items())
    assert result["lights"] == [str(lid) for lid in expected]
    assert sync.fresh_owned_light_ids() == set(result["lights"])
    if change in {"legacy", "weak", "equal", "upright"}:
        assert engine._current_zone_posture() == ("bed", None)
    calls.clear()
    assert (await frame(True, (5, 250, 31)))["lights"] == ["2", "5"]
    for lid in ("2", "5"):
        assert sync.fresh_authoritative_state(lid)["bri"] <= sync.get_cap(
            "watching", lid, *engine._current_zone_posture(), period,
        )


@pytest.mark.parametrize("hour", [21, 23])
@pytest.mark.parametrize("manual", [False, True])
@pytest.mark.parametrize("lock", [None, "dnd", "disabled"])
async def test_camera_recomposes_only_the_current_automatic_or_manual_watching_context(
    trip, monkeypatch, hour, manual, lock,
):
    from backend.api import _guards
    from backend.api.routes.camera import PresenceObservation, post_observation
    from tests.test_ws_manual_light_guard import soft_latched_bridge

    class Wall(datetime):
        @classmethod
        def now(cls, tz=None):
            return trip.now.astimezone(tz)

    monkeypatch.setattr(_guards, "datetime", Wall)
    trip.start = trip.start.replace(hour=hour)
    await trip.tick(0, "bed", poll=False)
    engine = trip.engine
    engine._dnd._persist = AsyncMock()
    if manual:
        assert await engine.set_manual_override("watching", source="api:fixture")
    else:
        await _watch(trip)
    if lock == "dnd":
        await engine.enable_dnd(1)
    elif lock == "disabled":
        engine.enabled = False
    _, hue, _, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    engine._hue = hue
    hue.set_transition_boundary(engine.lighting_transition_boundary)
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        automation=engine, presence=trip.fusion,
    )))

    async def post(desk):
        await post_observation(PresenceObservation(
            source="desktop", captured_at=trip.now, face_present=desk,
            detection_source="face" if desk else "pose", zone="desk" if desk else "bed",
            pose_visible_landmarks=None if desk else 17,
        ), req)

    async with engine.lighting_transition_boundary.serialized():
        trip.now += timedelta(seconds=1)
        older = asyncio.create_task(post(True))
        await asyncio.sleep(0)
        assert trip.fusion.latest_zone() == "desk"
        trip.now += timedelta(milliseconds=200)
        newer = asyncio.create_task(post(False))
        await asyncio.sleep(0)
        assert trip.fusion.latest_zone() == "bed"
        if lock is None:
            assert not older.done() and not newer.done()
    await asyncio.gather(older, newer)
    assert engine._manual_override == manual and engine.current_mode == "watching"
    if lock is None:
        assert [cmd["bri"] for lid, cmd in calls if lid == 2] == [20]
    else:
        assert not calls


@pytest.mark.parametrize("lock", ["dnd", "disabled"])
@pytest.mark.parametrize("choice", ["auto", "watching", "revoked"])
async def test_explicit_auto_restores_detected_watching_under_an_existing_lock(trip, choice, lock):
    await trip.tick(0, "bed", poll=False)
    engine = trip.engine
    engine._dnd._persist = AsyncMock()
    await _watch(trip)
    assert await engine.set_manual_override("cooking", source="api:fixture")
    assert trip.bridge._lights["3"]["on"]
    if lock == "dnd":
        await engine.enable_dnd(1)
    else:
        engine.enabled = False
    req = route.Request({
        "type": "http", "method": "POST", "path": "/override", "headers": [],
        "app": SimpleNamespace(state=SimpleNamespace(automation=engine)), "client": ("fixture", 80),
    })
    trip.bridge.set_light.reset_mock()
    async with engine.lighting_transition_boundary.serialized():
        mode = "watching" if choice == "watching" else "auto"
        task = asyncio.create_task(route.set_override(route.ManualOverride(mode=mode), req))
        await asyncio.sleep(0)
        if choice == "revoked":
            assert not task.done()
            engine._external_off_detected = True
    await task
    assert engine.current_mode == "watching" and engine._manual_override == (choice == "watching")
    if choice == "revoked":
        trip.bridge.set_light.assert_not_awaited()
    else:
        assert [cmd["bri"] for cmd in trip.commands("2")] == [20]
        assert all([cmd["on"] for cmd in trip.commands(lid)] == [False] for lid in ("3", "4"))


@pytest.mark.parametrize("hour,prior,current", [(20, [39, 21], [30, 18]), (22, [29, 17], [25, 15])])
@pytest.mark.parametrize("cross", [False, True])
async def test_period_veto_also_guards_a_deadband_refresh_without_retiring_the_hold(
    trip, monkeypatch, hour, prior, current, cross,
):
    trip.start = trip.start.replace(hour=hour, minute=59, second=59, microsecond=900000)
    frame, sync, calls = await _night_video(trip, monkeypatch, ["2", "5"])
    await trip.engine.reapply_current_mode(force_resend=True)
    bright = (240, 240, 240)
    for n in range(12):
        trip.now = trip.start + timedelta(milliseconds=6 * n)
        assert (await frame(True, bright))["applied"]
    await frame(False)
    stamp = sync.last_color_at
    sample = sync._last_bri.copy()
    calls.clear()
    async with trip.engine.lighting_transition_boundary.serialized():
        # A legacy foreground report does not explicitly end the pause.
        task = asyncio.create_task(frame(None, bright))
        await asyncio.sleep(0)
        assert not task.done()
        trip.now = trip.start + timedelta(milliseconds=250 if cross else 90)
    result = await task
    assert result["applied"] != cross
    assert [cmd["bri"] for _, cmd in calls] == ([] if cross or hour == 22 else prior)
    assert sync.held_owned_light_ids() == {"2", "5"}
    assert [sync.fresh_authoritative_state(lid)["bri"] for lid in ("2", "5")] == prior
    if cross:
        assert sync.last_color_at == stamp and sync._last_bri == sample
        assert (await frame(True, bright))["lights"] == ["2", "5"]
        assert [cmd["bri"] for _, cmd in calls] == current
    else:
        assert sync.last_color_at > stamp


@pytest.mark.parametrize("stage", ["validated", "send", "publication", "deadband"])
@pytest.mark.parametrize("lid", ["2", "5"])
@pytest.mark.parametrize("elapsed", [999, 1000, 2000])
@pytest.mark.parametrize("level", ["bright", "low", "equal"])
async def test_final_watching_clock_limit_survives_worker_and_publication(
    trip, monkeypatch, stage, lid, elapsed, level,
):
    from backend.services import lighting_authority

    # Evening sends while a warm night target deduplicates. The matched
    # samples below settle exactly at the next period's per-lamp cap.
    deadband = stage == "deadband"
    trip.start = trip.start.replace(hour=22 if deadband else 20, minute=59, second=58, microsecond=999000)
    frame, sync, calls = await _night_video(trip, monkeypatch, [lid])
    await trip.engine.reapply_current_mode(force_resend=True)
    matched = {"2": (27, 25), "5": (65, 15)} if deadband else {"2": (31, 30), "5": (75, 18)}
    gray, next_cap = matched[lid]
    channel = {"bright": 240, "low": 6, "equal": gray}[level]
    rgb = (channel,) * 3
    for n in range(12):
        trip.now = trip.start + timedelta(milliseconds=20 * n)
        assert (await frame(True, rgb))["applied"]
    previous = sync.fresh_authoritative_state(lid)
    stamp = sync.last_color_at
    sample = sync._last_bri.copy()
    calls.clear()
    anchor = trip.now = trip.start + timedelta(seconds=1)

    def mono():
        return 5000 + (trip.now - anchor).total_seconds()

    monkeypatch.setattr(route, "time", SimpleNamespace(monotonic=mono))
    monkeypatch.setattr(lighting_authority, "_native_monotonic", mono)
    sync._frame_clock = mono
    boundary = trip.engine.lighting_transition_boundary
    validate, commit = boundary.validate_dispatch, lighting_authority.DeskAcceptanceGuard.commit
    checks = commits = 0

    def after_validation(validator):
        nonlocal checks
        result = validate(validator)
        if result[0]:
            checks += 1
            if stage == "validated" and checks == 2:
                trip.now += timedelta(microseconds=elapsed)
        return result

    def before_commit(guard, *args):
        nonlocal commits
        commits += 1
        if stage != "validated" and commits == (2 if stage == "publication" else 1):
            trip.now += timedelta(microseconds=elapsed)
        return commit(guard, *args)

    with monkeypatch.context() as mp:
        mp.setattr(boundary, "validate_dispatch", after_validation)
        mp.setattr(lighting_authority.DeskAcceptanceGuard, "commit", before_commit)
        result = await frame(True, rgb)
    assert trip.now == anchor + timedelta(microseconds=elapsed)
    accepted = elapsed < 1000 or level != "bright"
    assert result["applied"] == accepted
    if not accepted:
        assert sync.last_color_at == stamp and sync._last_bri == sample
        if stage == "publication":
            assert len(calls) == 1 and sync.fresh_authoritative_state(lid) is None
        else:
            assert not calls and sync.fresh_authoritative_state(lid) == previous
    else:
        if level == "equal":
            assert sync.fresh_authoritative_state(lid)["bri"] == next_cap
        if deadband:
            assert not calls and sync.last_color_at > stamp
    trip.now += timedelta(milliseconds=10)
    assert (await frame(True, rgb))["applied"]
    assert sync.fresh_authoritative_state(lid)["bri"] <= sync.get_cap(
        "watching", lid, "bed", None, trip.engine._get_time_period(),
    )


@pytest.mark.parametrize("sunset", [False, True])
async def test_raw_watching_deadline_uses_the_configured_schedule(trip, monkeypatch, sunset):
    from backend.services import lighting_authority

    engine = trip.engine
    edge = trip.start.replace(hour=17, minute=23, second=17) if sunset else trip.start.replace(hour=20, minute=0)
    if sunset:
        engine._weather_service = SimpleNamespace(get_cached=lambda: {"sunset": edge.timestamp()})
    else:
        engine._schedule_config.weekday.winddown_start_hour = edge.hour
    trip.start = edge - timedelta(milliseconds=1001)
    frame, sync, calls = await _night_video(trip, monkeypatch, ["2"])
    await engine.reapply_current_mode(force_resend=True)
    if not sunset:
        for _ in range(12):
            assert (await frame(True, (240, 240, 240)))["applied"]
    calls.clear()
    anchor = trip.now = edge - timedelta(milliseconds=1)
    period = engine._get_time_period()
    assert period == ("day" if sunset else "evening")

    def mono():
        return 4000 + (trip.now - anchor).total_seconds()

    monkeypatch.setattr(route, "time", SimpleNamespace(monotonic=mono))
    monkeypatch.setattr(lighting_authority, "_native_monotonic", mono)
    sync._frame_clock = mono
    commit = lighting_authority.DeskAcceptanceGuard.commit

    def at_boundary(guard, *args):
        trip.now = edge
        return commit(guard, *args)

    with monkeypatch.context() as mp:
        mp.setattr(lighting_authority.DeskAcceptanceGuard, "commit", at_boundary)
        assert not (await frame(True, (240, 240, 240)))["applied"]
    assert not calls
    assert engine._get_time_period() == ("evening" if sunset else "night")
    assert (await frame(True, (240, 240, 240)))["applied"]
    assert len(calls) == 1 and calls[0][1]["bri"] <= (40 if sunset else 30)


@pytest.mark.parametrize("action,age", [("watching", 3), ("auto", 10)])
@pytest.mark.parametrize("lock", [None, "dnd", "disabled"])
@pytest.mark.parametrize("change", ["fixed", "bed", "repeat", "aba", "worker"])
async def test_direct_watching_retains_the_room_but_not_a_stale_desk_lift(
    trip, monkeypatch, action, age, lock, change,
):
    from tests.test_ws_manual_light_guard import soft_latched_bridge

    engine = trip.engine
    engine._dnd._persist = AsyncMock()
    await trip.tick(0, "desk", poll=False)
    await _watch(trip)
    assert await engine.set_manual_override("cooking", source="api:fixture")
    if lock == "dnd":
        await engine.enable_dnd(1)
    if lock == "disabled":
        engine.enabled = False
    req = route.Request({
        "type": "http", "method": "POST", "path": "/override", "headers": [],
        "app": SimpleNamespace(state=SimpleNamespace(automation=engine)), "client": ("fixture", 80),
    })
    _, hue, _, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    engine._hue = hue
    boundary = engine.lighting_transition_boundary
    hue.set_transition_boundary(boundary)
    original = trip.fusion.get_source_reading("desktop")
    trip.now = trip.start + timedelta(seconds=age)

    def publish(desk):
        trip.now += timedelta(milliseconds=100)
        trip.fusion.on_observation(replace(
            original, captured_at=trip.now, face_present=desk,
            zone="desk" if desk else "bed", detection_source="face" if desk else "pose",
        ))

    checks = 0
    validate = boundary.validate_dispatch

    def late_change(validator):
        nonlocal checks
        result = validate(validator)
        if result[0] and any(key == "2" for key, _ in validator.dispatch_lease.light_generations):
            checks += 1
            if checks == 2:
                publish(False)
        return result

    if change == "worker":
        monkeypatch.setattr(boundary, "validate_dispatch", late_change)
    async with boundary.serialized():
        task = asyncio.create_task(route.set_override.__wrapped__(route.ManualOverride(mode=action), req))
        await asyncio.sleep(0)
        assert not task.done()
        if change in {"bed", "aba"}:
            publish(False)
        if change in {"aba", "repeat"}:
            publish(True)
    assert (await task)["status"] == "ok"
    assert engine.current_mode == "watching" and engine._manual_override == (action == "watching")
    if change == "worker":
        assert checks == 2
    assert [cmd["bri"] for lid, cmd in calls if lid == 2] == ([70] if change == "fixed" else [])
    assert sorted(lid for lid, _ in calls if lid != 2) == [1, 3, 4, 5, 6]
    assert all(not cmd["on"] for lid, cmd in calls if lid in (3, 4))


def _learned_watching(trip, monkeypatch, *, calibrated):
    """Pause a real Watching composition at the preference log, before Desk fill."""
    from backend.api import _guards
    from backend.api.routes.camera import PresenceObservation, post_observation
    from backend.services import lux_channel
    from backend.services.light_applicator import mode_light_receipts
    from backend.services.ml.lighting_learner import LightingPreferenceLearner
    from tests.test_ws_manual_light_guard import soft_latched_bridge

    class Wall(datetime):
        @classmethod
        def now(cls, tz=None):
            return trip.now.astimezone(tz)

    for module in (_guards, lux_channel, screen_sync, route):
        monkeypatch.setattr(module, "datetime", Wall)
    engine = trip.engine
    _, hue, _, calls = soft_latched_bridge.__wrapped__(monkeypatch)
    engine._hue = hue
    boundary = engine.lighting_transition_boundary
    hue.set_transition_boundary(boundary)
    boundary.authority.bind_source_gate(trip.fusion.physical_source_acceptance_gate)
    sync = screen_sync.ScreenSyncService(hue, target_light_ids=["2", "5", "1", "3", "4"])
    sync.set_lighting_authority_validator(boundary, engine.validate_screen_sync_lease)
    engine._screen_sync = sync
    req = route.Request({
        "type": "http", "method": "POST", "path": "/override", "headers": [], "client": ("fixture", 80),
        "app": SimpleNamespace(state=SimpleNamespace(automation=engine, presence=trip.fusion, screen_sync=sync)),
    })
    cut = SimpleNamespace(entered=asyncio.Event(), resume=asyncio.Event(), calls=calls)

    async def post(desk):
        await post_observation(PresenceObservation(
            source="desktop", captured_at=trip.now, face_present=desk,
            detection_source="face" if desk else "pose", zone="desk" if desk else "bed",
            posture="upright" if desk else None, pose_visible_landmarks=None if desk else 17,
        ), req)

    async def choose(mode):
        return await route.set_override.__wrapped__(route.ManualOverride(mode=mode), req)

    async def log(**details):
        if details.get("decision_source") == "lighting_learner" and not cut.entered.is_set():
            cut.original = (mode_light_receipts.get() or {}).get("2")
            cut.entered.set()
            await cut.resume.wait()

    def arm():
        if calibrated:
            engine._bedroom_lux = lux_channel.LuxChannel("bedroom", 100)
            engine._bedroom_lux.update(100)
        monkeypatch.setattr(LightingPreferenceLearner, "_load_existing", lambda self: None)
        engine._lighting_learner = LightingPreferenceLearner(None)
        engine._lighting_learner._preferences = {"watching:night:any": {"1": {"bri": 48}}}
        engine._ml_logger = SimpleNamespace(log_decision=log)
        calls.clear()

    return post, choose, arm, cut


@pytest.mark.parametrize("action", ["watching", "camera"])
@pytest.mark.parametrize("age", [3, 10])
@pytest.mark.parametrize("change", ["fixed", "repeat", "return", "worker", "expiry"])
async def test_calibrated_watching_cannot_replace_the_original_desk_receipt(
    trip, monkeypatch, action, age, change,
):
    from backend.services import lighting_authority

    engine = trip.engine
    post, choose, arm, cut = _learned_watching(trip, monkeypatch, calibrated=True)
    await post(True)
    await _watch(trip)
    trip.now += timedelta(seconds=1)
    await choose("cooking")
    if action == "camera":
        trip.now += timedelta(seconds=1)
        await choose("watching")
    arm()
    trip.now = trip.start + timedelta(seconds=age)
    camera = engine.notify_camera_commit
    pending = asyncio.create_task(camera() if action == "camera" else choose(action))
    release = asyncio.Event()
    newer = []

    async def later_camera():
        await release.wait()
        await camera()

    commit = lighting_authority.DeskAcceptanceGuard.commit
    clock = lighting_authority._native_monotonic
    raw = []
    sample = None

    def before_commit(guard, authority, lease, lid, state, protect):
        nonlocal sample
        if lid == "2":
            raw.append(guard)
            if change == "expiry":
                sample = guard.deadline + 0.001
            if change == "worker":
                prior = trip.fusion.get_source_reading("desktop")
                trip.fusion.on_observation(replace(prior, captured_at=trip.now))
        return commit(guard, authority, lease, lid, state, protect)

    try:
        await asyncio.wait_for(cut.entered.wait(), 2)
        assert cut.original.current() and not cut.calls
        monkeypatch.setattr(engine, "notify_camera_commit", later_camera)
        monkeypatch.setattr(lighting_authority.DeskAcceptanceGuard, "commit", before_commit)
        monkeypatch.setattr(lighting_authority, "_native_monotonic", lambda: sample or clock())
        for desk in {"repeat": [True], "return": [False, True]}.get(change, []):
            trip.now += timedelta(milliseconds=100)
            newer.append(asyncio.create_task(post(desk)))
            await asyncio.sleep(0)
            assert trip.fusion.latest_zone() == ("desk" if desk else "bed")
            assert not cut.original.current()
        cut.resume.set()
        await pending
        assert sorted(lid for lid, _ in cut.calls if lid != 2) == [1, 3, 4, 5, 6]
        assert [cmd["bri"] for lid, cmd in cut.calls if lid == 1] == [48]
        expected = [90 if age == 3 else 70] if change == "fixed" else []
        assert [cmd["bri"] for lid, cmd in cut.calls if lid == 2] == expected
        if change in {"fixed", "worker", "expiry"}:
            assert len(raw) == 1 and raw[0].snapshot == cut.original.snapshot
            assert (raw[0].lux is not None) == (age == 3)
            if age == 3:
                assert raw[0].deadline < cut.original.deadline
            else:
                assert raw[0] is cut.original
        cut.calls.clear()
    finally:
        cut.resume.set()
        release.set()
        await asyncio.gather(pending, *newer)
    if change == "return":
        assert [cmd["bri"] for lid, cmd in cut.calls if lid == 2] == [90]


@pytest.mark.parametrize("choice", ["watching", "auto"])
@pytest.mark.parametrize("lock", ["dnd", "disabled"])
@pytest.mark.parametrize("change", ["fixed", "repeat", "desk", "return"])
async def test_explicit_bed_dimming_cannot_borrow_a_desk_lift_during_learning(
    trip, monkeypatch, choice, lock, change,
):
    engine = trip.engine
    post, choose, arm, cut = _learned_watching(trip, monkeypatch, calibrated=False)
    await post(False)
    await _watch(trip)
    trip.now += timedelta(seconds=1)
    await choose("cooking")
    trip.now += timedelta(seconds=1)
    engine._dnd._persist = AsyncMock()
    if lock == "dnd":
        await engine.enable_dnd(1)
    else:
        engine.enabled = False
    arm()
    trip.now += timedelta(seconds=1)
    pending = asyncio.create_task(choose(choice))
    try:
        await asyncio.wait_for(cut.entered.wait(), 2)
        async with engine.lighting_transition_boundary.serialized():
            if change != "fixed":
                trip.now += timedelta(milliseconds=200)
                await asyncio.wait_for(post(change != "repeat"), 2)
            cut.resume.set()
            await asyncio.sleep(0)
            assert not pending.done() and not cut.calls
            if change == "return":
                assert trip.fusion.latest_zone() == "desk"
                trip.now += timedelta(milliseconds=200)
                await asyncio.wait_for(post(False), 2)
                assert trip.fusion.latest_zone() == "bed"
    finally:
        cut.resume.set()
        await pending
    assert engine.current_mode == "watching" and engine._manual_override == (choice == "watching")
    assert sorted(lid for lid, _ in cut.calls if lid != 2) == [1, 3, 4, 5, 6]
    assert all(not cmd["on"] for lid, cmd in cut.calls if lid in (3, 4))
    expected = [20] if change in {"fixed", "repeat"} else []
    assert [cmd["bri"] for lid, cmd in cut.calls if lid == 2] == expected
