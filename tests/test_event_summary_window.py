"""Exercise the diagnostic aggregate against SQLite's stored UTC timestamps."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import aiosqlite
import pytest

from backend.api.routes import debug


@pytest.mark.asyncio
@pytest.mark.parametrize("fraction", [0, 123456])
async def test_summary_includes_the_rest_of_the_cutoff_day(monkeypatch, fraction):
    cutoff = datetime(2026, 7, 1, 12, 30, 45, fraction, tzinfo=timezone.utc)

    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return (cutoff + timedelta(days=7)).astimezone(tz)

    uri = f"file:synthetic-summary-{uuid4().hex}?mode=memory&cache=shared"
    monkeypatch.setattr(debug, "_RO_URI", uri)
    monkeypatch.setattr(debug, "datetime", Clock)
    async with aiosqlite.connect(uri, uri=True) as db:
        await db.executescript("""
            CREATE TABLE activity_events (mode TEXT, timestamp TEXT);
            CREATE TABLE light_adjustments (light_name TEXT, light_id TEXT, timestamp TEXT);
            CREATE TABLE sonos_playback_events (favorite_title TEXT, event_type TEXT, timestamp TEXT);
        """)
        for delta in (timedelta(microseconds=-1), timedelta(), timedelta(hours=2), timedelta(days=1)):
            stamp = (cutoff + delta).replace(tzinfo=None).isoformat(" ", timespec="microseconds")
            await db.execute("INSERT INTO activity_events VALUES ('working', ?)", (stamp,))
            await db.execute("INSERT INTO light_adjustments VALUES ('Desk', '1', ?)", (stamp,))
            await db.execute("INSERT INTO sonos_playback_events VALUES ('Mix', 'play', ?)", (stamp,))
        await db.commit()
        result = await debug.event_summary(days=7)

    assert result["mode_transitions"] == {"working": 3}
    assert result["light_adjustments"] == [{"light_name": "Desk", "light_id": "1", "count": 3}]
    assert result["sonos_events"] == [{"favorite_title": "Mix", "event_type": "play", "count": 3}]
