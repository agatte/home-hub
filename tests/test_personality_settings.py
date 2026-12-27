"""Personality settings stay fresh without a separate query per key."""
import asyncio
from datetime import datetime, timedelta, timezone
from itertools import product
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException, Request
from sqlalchemy import event, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.api.routes import personality, routines
from backend.models import AppSetting, MoodSample
from backend.services.personality import emotion_service
from backend.services.personality.emotion_service import EmotionService


async def test_settings_read_one_fresh_snapshot(db_engine, monkeypatch):
    sessions = async_sessionmaker(db_engine, expire_on_commit=False)
    monkeypatch.setattr(personality, "async_session", sessions)
    monkeypatch.setattr(routines, "async_session", sessions)
    defaults = {
        "personality_enabled": False,
        "emotion_enabled": False,
        "desktop_emotion_enabled": False,
        "desktop_presence_enabled": False,
        "mood_ring_enabled": False,
        "mood_ring_light_id": "1",
        "calibration_bias": {"valence": 0.0, "arousal": 0.0, "focus": 0.0},
    }
    assert await personality.get_settings() == defaults

    bias = {"valence": 0.2, "arousal": -0.1, "focus": 0.4}
    async with sessions.begin() as session:
        session.add_all([
            AppSetting(key="personality_enabled", value={"enabled": True}),
            AppSetting(key="desktop_presence_enabled", value={"enabled": True}),
            AppSetting(key="emotion_enabled", value=None),
            AppSetting(key="desktop_emotion_enabled", value={"enabled": None}),
            AppSetting(key="mood_ring_light_id", value={"light_id": "7"}),
            AppSetting(key="mood_calibration_bias", value=bias),
            AppSetting(key="unrelated", value={"enabled": True}),
        ])

    reads = []

    @event.listens_for(db_engine.sync_engine, "before_cursor_execute")
    def capture(conn, cursor, statement, parameters, context, executemany):
        reads.append(parameters)

    expected = {
        **defaults,
        "personality_enabled": True,
        "desktop_presence_enabled": True,
        "desktop_emotion_enabled": None,
        "mood_ring_light_id": "7",
        "calibration_bias": bias,
    }
    assert await personality.get_settings() == expected
    assert len(reads) == 1
    assert set(reads[0]) == (defaults.keys() - {"calibration_bias"}) | {"mood_calibration_bias"}

    result = await personality.post_settings(
        personality.PersonalitySettings(desktop_presence_enabled=False),
        Request({"type": "http"}),
    )
    assert result == {**expected, "desktop_presence_enabled": False}
    assert await personality.get_settings() == result


@pytest.fixture
async def sensing(db_engine, monkeypatch):
    sessions = async_sessionmaker(db_engine, expire_on_commit=False)
    monkeypatch.setattr(personality, "async_session", sessions)
    monkeypatch.setattr(routines, "async_session", sessions)
    monkeypatch.setattr(personality, "_settings_lock", asyncio.Lock())
    camera = Mock(spec=["register_blendshape_callback", "set_emotion_enabled"])
    service = EmotionService(None, None, camera, sessions)
    app = SimpleNamespace(state=SimpleNamespace(emotion_service=service))
    request = Request({"type": "http", "app": app})

    async def update(**changes):
        return await personality.post_settings(personality.PersonalitySettings(**changes), request)

    await service.start(False)
    try:
        yield update, service, camera, request
    finally:
        await service.close()


def assert_gate(service, camera, latitude, desktop=False):
    enabled = latitude or desktop
    assert service.enabled is enabled
    camera.set_emotion_enabled.assert_called_with(latitude)
    if enabled:
        assert service._poll_task is not None and not service._poll_task.done()
    else:
        assert service._poll_task is None
        assert service.get_current() is None


def assert_saved_gate(service, camera, saved):
    master = saved["personality_enabled"]
    assert_gate(service, camera, master and saved["emotion_enabled"], master and saved["desktop_emotion_enabled"])


@pytest.mark.parametrize("master,emotion,desktop", list(product((False, True), repeat=3)))
async def test_live_gate_matches_startup_for_all_partial_updates(sensing, master, emotion, desktop):
    update, service, camera, _ = sensing
    for new_master, new_emotion in product((None, False, True), repeat=2):
        if new_master is None and new_emotion is None:
            continue
        await update(personality_enabled=master, emotion_enabled=emotion,
                     desktop_presence_enabled=True, desktop_emotion_enabled=desktop)
        result = await update(personality_enabled=new_master, emotion_enabled=new_emotion)
        saved = await personality.get_settings()
        assert result == saved
        assert saved["personality_enabled"] is (master if new_master is None else new_master)
        assert saved["emotion_enabled"] is (emotion if new_emotion is None else new_emotion)
        assert saved["desktop_presence_enabled"] is True
        assert saved["desktop_emotion_enabled"] is desktop
        assert_saved_gate(service, camera, saved)


async def test_failed_batch_rolls_back_but_live_capture_stays_off(sensing, db_engine):
    update, service, camera, _ = sensing
    original = await update(personality_enabled=True, emotion_enabled=True,
                            desktop_presence_enabled=True)
    async with db_engine.begin() as conn:
        await conn.execute(text("""
            CREATE TRIGGER reject_master BEFORE UPDATE ON app_settings
            WHEN NEW.key = 'personality_enabled'
            BEGIN SELECT RAISE(ABORT, 'synthetic write failure'); END
        """))
    await service.on_blendshape({"jawOpen": 0.5}, 1.0, datetime.now(timezone.utc))
    assert service.get_current() is not None
    with pytest.raises(IntegrityError, match="synthetic write failure"):
        await update(personality_enabled=False, emotion_enabled=False,
                     desktop_presence_enabled=False)
    assert await personality.get_settings() == original
    assert_gate(service, camera, False)
    await service.on_blendshape({"jawOpen": 0.5}, 1.0, datetime.now(timezone.utc))
    await update(mood_ring_enabled=True)
    assert await personality.get_settings() == {**original, "mood_ring_enabled": True}
    assert_gate(service, camera, False)
    # Restart honors the previous committed preferences.
    restarted = EmotionService(None, None, camera, personality.async_session)
    try:
        master = await routines.load_setting("personality_enabled")
        emotion = await routines.load_setting("emotion_enabled")
        await restarted.start(master["enabled"] and emotion["enabled"])
        assert_gate(restarted, camera, True)
    finally:
        await restarted.close()


async def test_rejected_opt_in_never_starts_the_camera(sensing, monkeypatch):
    update, service, camera, request = sensing
    await update(personality_enabled=True)
    request.app.state.emotion_service = None
    with pytest.raises(HTTPException) as err:
        await update(emotion_enabled=True)
    assert err.value.status_code == 503
    request.app.state.emotion_service = service

    async def reject_commit(session):
        await session.flush()
        raise RuntimeError("commit refused")

    monkeypatch.setattr(personality.AsyncSession, "commit", reject_commit)
    with pytest.raises(RuntimeError, match="commit refused"):
        await update(emotion_enabled=True)
    assert not (await personality.get_settings())["emotion_enabled"]
    assert all(call.args == (False,) for call in camera.set_emotion_enabled.call_args_list)
    assert_gate(service, camera, False)


async def test_camera_failure_after_commit_stops_live_sensing_and_surfaces_error(sensing):
    update, service, camera, _ = sensing

    def reject_enable(enabled):
        if enabled:
            raise RuntimeError("camera failed")

    camera.set_emotion_enabled.side_effect = reject_enable
    with pytest.raises(RuntimeError, match="camera failed"):
        await update(personality_enabled=True, emotion_enabled=True)
    saved = await personality.get_settings()
    assert saved["personality_enabled"] and saved["emotion_enabled"]
    assert_gate(service, camera, False)
    await update(desktop_presence_enabled=True)
    assert_gate(service, camera, False)


async def test_read_and_next_writer_wait_for_live_transition(sensing, monkeypatch):
    update, service, camera, _ = sensing
    started, release = asyncio.Event(), asyncio.Event()
    apply = service.set_enabled

    async def delayed_enable(enabled, **options):
        if enabled:
            started.set()
            await release.wait()
        await apply(enabled, **options)

    monkeypatch.setattr(service, "set_enabled", delayed_enable)
    first = asyncio.create_task(update(personality_enabled=True, emotion_enabled=True))
    await asyncio.wait_for(started.wait(), timeout=2)
    sessions = Mock(wraps=personality.async_session)
    monkeypatch.setattr(personality, "async_session", sessions)
    reader = asyncio.create_task(personality.get_settings())
    second = asyncio.create_task(update(personality_enabled=False))
    await asyncio.sleep(0)
    reads_during_transition = sessions.call_count
    release.set()
    initial, observed, final = await asyncio.gather(first, reader, second)
    assert reads_during_transition == 0
    assert observed == initial
    assert observed["personality_enabled"] is True
    assert final["personality_enabled"] is False
    assert final["emotion_enabled"] is True
    assert await personality.get_settings() == final
    assert_gate(service, camera, False)


@pytest.mark.parametrize("key", [
    "personality_enabled", "emotion_enabled", "desktop_emotion_enabled", "desktop_presence_enabled",
])
async def test_interrupted_opt_out_finishes_once_before_releasing_the_lock(sensing, monkeypatch, key):
    update, service, camera, _ = sensing
    original = await update(personality_enabled=True, emotion_enabled=True,
                            desktop_presence_enabled=True, desktop_emotion_enabled=True)
    commit = personality.AsyncSession.commit
    started, release = asyncio.Event(), asyncio.Event()
    writes = 0

    async def paused(session):
        nonlocal writes
        writes += 1
        started.set()
        await release.wait()
        await commit(session)

    monkeypatch.setattr(personality.AsyncSession, "commit", paused)
    pending = asyncio.create_task(update(**{key: False}))
    await asyncio.wait_for(started.wait(), timeout=2)
    reader = asyncio.create_task(personality.get_settings())
    try:
        for _ in range(2):
            pending.cancel()
            await asyncio.sleep(0)
        assert not reader.done()
    finally:
        release.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(pending, timeout=2)
    saved = await asyncio.wait_for(reader, timeout=2)
    assert writes == 1
    assert saved == {**original, key: False}
    assert_saved_gate(service, camera, saved)


async def test_interrupted_mixed_change_fails_closed_and_releases_lock(sensing, monkeypatch):
    update, service, camera, _ = sensing
    await update(personality_enabled=True, emotion_enabled=True)
    started = asyncio.Event()
    apply = service.set_enabled

    async def interrupt_once(enabled, **options):
        if not started.is_set():
            started.set()
            await asyncio.Event().wait()
        await apply(enabled, **options)

    monkeypatch.setattr(service, "set_enabled", interrupt_once)
    pending = asyncio.create_task(update(personality_enabled=False, desktop_emotion_enabled=True))
    await asyncio.wait_for(started.wait(), timeout=2)
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending
    assert_gate(service, camera, False)
    saved = await personality.get_settings()
    assert saved["personality_enabled"] is True
    assert saved["desktop_emotion_enabled"] is False
    await update(personality_enabled=False)
    assert_gate(service, camera, False)


async def test_concurrent_gate_edits_preserve_both_preferences(sensing):
    update, service, camera, _ = sensing
    changes = [
        {"desktop_emotion_enabled": True}, {"desktop_emotion_enabled": False},
        {"personality_enabled": False}, {"personality_enabled": True},
        {"emotion_enabled": False}, {"emotion_enabled": True},
        {"personality_enabled": True, "emotion_enabled": False},
        {"personality_enabled": False, "emotion_enabled": True},
    ]
    for first, second in product(changes, repeat=2):
        before = await personality.get_settings()
        one, two = await asyncio.gather(update(**first), update(**second))
        assert one == {**before, **first}
        assert two == {**one, **second}
        saved = await personality.get_settings()
        assert saved == two
        assert_saved_gate(service, camera, saved)


async def test_presence_only_camera_can_still_shut_down(sensing):
    presence_only = SimpleNamespace(enabled=True)
    service = EmotionService(None, None, presence_only, personality.async_session)
    await service.start(True)
    assert not service.enabled
    await service.close()
    assert presence_only.enabled


async def submit(request, *, source="desktop", shape="mouthSmileLeft", timestamp=None):
    return await personality.post_blendshape(
        personality.BlendshapeSubmit(
            blendshapes={shape: 1.0}, face_confidence=1.0, source=source, timestamp=timestamp,
        ),
        request,
    )


@pytest.mark.parametrize("master, latitude, desktop", [
    (False, True, True), (True, False, False), (True, True, False), (True, False, True),
])
async def test_only_opted_in_sources_can_supply_mood(sensing, master, latitude, desktop):
    update, service, camera, request = sensing
    await update(personality_enabled=master, emotion_enabled=latitude,
                 desktop_emotion_enabled=desktop, desktop_presence_enabled=True)
    assert_gate(service, camera, master and latitude, master and desktop)
    await service.on_blendshape({"mouthFrownLeft": 1.0}, 1.0, datetime.now(timezone.utc))
    if master and latitude:
        assert service.get_current()["valence"] < 0
    else:
        assert service.get_current() is None
    assert await submit(request) == {"status": "ok" if master and desktop else "ignored"}
    current = service.get_current()
    if master and latitude:
        assert current["factors"]["source"] == "latitude" and current["valence"] < 0
    elif master and desktop:
        assert current["factors"]["source"] == "desktop" and current["valence"] > 0
    else:
        assert current is None


async def test_desktop_endpoint_cannot_impersonate_latitude(sensing):
    update, service, _, request = sensing
    await update(personality_enabled=True, emotion_enabled=True, desktop_emotion_enabled=True)
    assert await submit(request, source="latitude") == {"status": "ignored"}
    assert service.last_vector is None


async def test_desktop_priority_expires_while_both_sources_are_enabled(sensing, monkeypatch):
    update, service, camera, request = sensing

    class Clock(datetime):
        stamp = datetime.now(timezone.utc)

        @classmethod
        def now(cls, tz):
            return cls.stamp.astimezone(tz)

    monkeypatch.setattr(emotion_service, "datetime", Clock)
    await update(personality_enabled=True, emotion_enabled=True, desktop_emotion_enabled=True)
    assert_gate(service, camera, True, True)
    assert await submit(request, timestamp=Clock.stamp) == {"status": "ok"}
    for elapsed, source in [(29, "desktop"), (1, "latitude")]:
        Clock.stamp += timedelta(seconds=elapsed)
        await service.on_blendshape({"mouthFrownLeft": 1.0}, 1.0, Clock.stamp)
        assert service.last_vector["factors"]["source"] == source


@pytest.mark.parametrize("revoked", ["desktop", "latitude"])
async def test_revoking_one_source_drops_its_smoothing_and_late_input(sensing, revoked, monkeypatch):
    update, service, camera, request = sensing
    # Both test sessions share one in-memory SQLite connection. Drive persistence
    # explicitly so cancelling a writer cannot close the settings transaction.
    monkeypatch.setattr(service, "poll_loop", asyncio.Event().wait)
    await update(personality_enabled=True, emotion_enabled=True, desktop_emotion_enabled=True)
    now = datetime.now(timezone.utc)
    if revoked == "desktop":
        assert await submit(request) == {"status": "ok"}
        assert service.get_current()["valence"] > 0
        await update(desktop_emotion_enabled=False)
        assert await submit(request) == {"status": "ignored"}
    else:
        await service.on_blendshape({"mouthSmileLeft": 1.0}, 1.0, now)
        assert service.get_current()["valence"] > 0
        await update(emotion_enabled=False)
        await service.on_blendshape({"mouthSmileLeft": 1.0}, 1.0, now)
    assert_gate(service, camera, revoked == "desktop", revoked == "latitude")
    assert service.last_vector is None
    await service._maybe_persist()
    async with personality.async_session() as session:
        assert (await session.scalar(select(MoodSample))) is None
    assert_saved_gate(service, camera, await personality.get_settings())
    if revoked == "desktop":
        await service.on_blendshape({"mouthFrownLeft": 1.0}, 1.0, datetime.now(timezone.utc))
    else:
        assert await submit(request, shape="mouthFrownLeft") == {"status": "ok"}
    assert service.get_current()["valence"] == pytest.approx(-0.5)


async def test_desktop_persistence_requires_current_opt_in(sensing, monkeypatch):
    update, service, _, request = sensing
    # Drive one persistence tick after each report, independently of task scheduling.
    monkeypatch.setattr(service, "poll_loop", asyncio.Event().wait)
    await update(personality_enabled=True, desktop_presence_enabled=True)
    for latitude, desktop in [(True, False), (False, True), (False, False)]:
        await update(emotion_enabled=latitude, desktop_emotion_enabled=desktop)
        await submit(request, shape="mouthSmileLeft" if desktop else "mouthFrownLeft")
        await service._maybe_persist()
    async with personality.async_session() as session:
        rows = list(await session.scalars(select(MoodSample)))
    assert [(row.factors["source"], row.valence) for row in rows] == [("desktop", 0.5)]
    assert (await personality.get_settings())["desktop_presence_enabled"] is True


@pytest.mark.parametrize("latitude", [True, False])
async def test_desktop_opt_out_survives_unavailable_service(sensing, latitude):
    update, service, _, request = sensing
    original = await update(personality_enabled=True, emotion_enabled=latitude,
                            desktop_emotion_enabled=True, desktop_presence_enabled=True)
    await service.close()
    request.app.state.emotion_service = None
    saved = await update(desktop_emotion_enabled=False)
    assert saved == {**original, "desktop_emotion_enabled": False}
    assert await personality.get_settings() == saved


async def test_desktop_only_restart_keeps_latitude_camera_off(sensing):
    update, service, camera, request = sensing
    await update(personality_enabled=True, desktop_emotion_enabled=True)
    await service.close()
    restarted = EmotionService(None, None, camera, personality.async_session)
    request.app.state.emotion_service = restarted
    try:
        await restarted.start(False, desktop_enabled=True)
        assert_gate(restarted, camera, False, True)
        assert await submit(request) == {"status": "ok"}
        assert restarted.get_current()["factors"]["source"] == "desktop"
    finally:
        await restarted.close()


@pytest.mark.parametrize("key", ["personality_enabled", "emotion_enabled", "desktop_emotion_enabled"])
async def test_camera_rebind_cannot_undo_a_concurrent_opt_out(sensing, monkeypatch, key):
    update, service, _, request = sensing
    polling, stopping, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def delayed_cleanup():
        try:
            polling.set()
            await asyncio.Event().wait()
        finally:
            stopping.set()
            await release.wait()

    monkeypatch.setattr(service, "poll_loop", delayed_cleanup)
    await update(personality_enabled=True, emotion_enabled=True, desktop_emotion_enabled=True)
    await asyncio.wait_for(polling.wait(), timeout=2)
    detach = asyncio.create_task(service.replace_camera(None))
    await asyncio.wait_for(stopping.wait(), timeout=2)
    staged, committing = asyncio.Event(), asyncio.Event()
    snapshot, commit = personality._settings_snapshot, personality.AsyncSession.commit

    async def stage(session, changes):
        result = await snapshot(session, changes)
        staged.set()
        return result

    async def record_commit(session):
        committing.set()
        await commit(session)

    monkeypatch.setattr(personality, "_settings_snapshot", stage)
    monkeypatch.setattr(personality.AsyncSession, "commit", record_commit)
    edited = asyncio.create_task(update(**{key: False}))
    try:
        await asyncio.wait_for(staged.wait(), timeout=2)
        committed_during_cleanup = committing.is_set()
    finally:
        release.set()
    await detach
    saved = await edited
    replacement = Mock(spec=["register_blendshape_callback", "set_emotion_enabled"])
    await service.replace_camera(replacement)
    assert saved[key] is False
    assert_saved_gate(service, replacement, saved)
    assert await submit(request) == {"status": "ok" if key == "emotion_enabled" else "ignored"}
    assert not committed_during_cleanup
