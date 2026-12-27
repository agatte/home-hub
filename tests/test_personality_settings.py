"""Personality settings stay fresh without a separate query per key."""
import asyncio
from datetime import datetime, timezone
from itertools import product
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException, Request
from sqlalchemy import event, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.api.routes import personality, routines
from backend.models import AppSetting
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
        yield update, service, camera, app.state
    finally:
        await service.close()


def assert_gate(service, camera, enabled):
    assert service.enabled is enabled
    camera.set_emotion_enabled.assert_called_with(enabled)
    if enabled:
        assert service._poll_task is not None and not service._poll_task.done()
    else:
        assert service._poll_task is None
        assert service.get_current() is None


@pytest.mark.parametrize("master,emotion", list(product((False, True), repeat=2)))
async def test_live_gate_matches_startup_for_all_partial_updates(sensing, master, emotion):
    update, service, camera, _ = sensing
    for new_master, new_emotion in product((None, False, True), repeat=2):
        if new_master is None and new_emotion is None:
            continue
        await update(personality_enabled=master, emotion_enabled=emotion,
                     desktop_presence_enabled=True, desktop_emotion_enabled=False)
        result = await update(personality_enabled=new_master, emotion_enabled=new_emotion)
        saved = await personality.get_settings()
        assert result == saved
        assert saved["personality_enabled"] is (master if new_master is None else new_master)
        assert saved["emotion_enabled"] is (emotion if new_emotion is None else new_emotion)
        assert saved["desktop_presence_enabled"] is True
        assert saved["desktop_emotion_enabled"] is False
        assert_gate(service, camera, saved["personality_enabled"] and saved["emotion_enabled"])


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
    update, service, camera, state = sensing
    await update(personality_enabled=True)
    state.emotion_service = None
    with pytest.raises(HTTPException) as err:
        await update(emotion_enabled=True)
    assert err.value.status_code == 503
    state.emotion_service = service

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

    async def delayed_enable(enabled):
        if enabled:
            started.set()
            await release.wait()
        await apply(enabled)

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
    assert_gate(service, camera, key.startswith("desktop_"))


async def test_interrupted_mixed_change_fails_closed_and_releases_lock(sensing, monkeypatch):
    update, service, camera, _ = sensing
    await update(personality_enabled=True, emotion_enabled=True)
    started = asyncio.Event()
    apply = service.set_enabled

    async def interrupt_once(enabled):
        if not started.is_set():
            started.set()
            await asyncio.Event().wait()
        await apply(enabled)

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
        assert_gate(service, camera, saved["personality_enabled"] and saved["emotion_enabled"])


async def test_presence_only_camera_can_still_shut_down(sensing):
    presence_only = SimpleNamespace(enabled=True)
    service = EmotionService(None, None, presence_only, personality.async_session)
    await service.start(True)
    assert not service.enabled
    await service.close()
    assert presence_only.enabled
