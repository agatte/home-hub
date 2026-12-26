"""The mood chart needs only the displayed values, in time order."""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.api.routes import personality
from backend.models import MoodSample


async def test_mood_history_reads_only_chart_columns(db_engine, monkeypatch):
    sessions = async_sessionmaker(db_engine, expire_on_commit=False)
    monkeypatch.setattr(personality, "async_session", sessions)
    now = datetime(2026, 1, 15, 12, tzinfo=timezone.utc)
    cutoff = now - timedelta(hours=168)
    values = dict(valence=-0.2, arousal=0.4, focus=0.7, confidence=0.8)
    async with sessions.begin() as session:
        for ts in (now, cutoff, cutoff - timedelta(microseconds=1), now):
            session.add(MoodSample(timestamp=ts, factors={"face_conf": 0.9}, **values))

    columns = []

    @event.listens_for(db_engine.sync_engine, "before_execute")
    def record_columns(conn, clauseelement, multiparams, params, execution_options):
        columns.append(set(clauseelement.selected_columns.keys()))

    with patch.object(personality, "datetime") as clock:
        clock.now.return_value = now
        result = await personality.get_mood_history(hours=200)

    assert columns == [{"timestamp", "valence", "arousal", "focus", "confidence"}]
    assert result == {
        "hours": 168, "count": 3,
        "samples": [
            {"timestamp": ts.replace(tzinfo=None).isoformat(), **values}
            for ts in (cutoff, now, now)
        ],
    }
