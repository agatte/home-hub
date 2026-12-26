"""Personality settings stay fresh without a separate query per key."""
from fastapi import Request
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.api.routes import personality, routines
from backend.models import AppSetting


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
