from __future__ import annotations

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.models import MusicFeedbackEvent
from backend.services.music_feedback import MusicFeedbackService
from backend.services.music_taste import MusicTasteService
from backend.services.playlist_catalog import VerifiedMusicCandidate


@pytest.fixture
def feedback_service(db_engine):
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    return factory, MusicFeedbackService(session_factory=factory)


@pytest.mark.asyncio
async def test_record_is_idempotent_for_same_client_event(feedback_service):
    factory, service = feedback_service
    payload = dict(
        client_event_id="event-1",
        action="fits_me",
        target_kind="artist",
        artist_name="Wardruna",
        provider="itunes_search",
        provider_id="123",
        mode="gaming",
        policy="explore",
        intent="Valheim",
        source="dashboard:music_discovery",
    )
    first, first_duplicate = await service.record(**payload)
    second, second_duplicate = await service.record(**payload)
    async with factory() as session:
        count = await session.scalar(select(func.count()).select_from(MusicFeedbackEvent))

    assert first_duplicate is False
    assert second_duplicate is True
    assert first["id"] == second["id"]
    assert count == 1


@pytest.mark.asyncio
async def test_reused_event_id_with_different_feedback_is_rejected(feedback_service):
    _, service = feedback_service
    base = dict(
        client_event_id="event-2",
        target_kind="artist",
        artist_name="Wardruna",
        provider="itunes_search",
        provider_id="123",
    )
    await service.record(action="fits_me", **base)
    with pytest.raises(ValueError, match="already used"):
        await service.record(action="not_for_me", **base)


@pytest.mark.asyncio
async def test_track_feedback_requires_exact_track_identity(feedback_service):
    _, service = feedback_service
    with pytest.raises(ValueError, match="target_track_name"):
        await service.record(
            client_event_id="event-3",
            action="interesting",
            target_kind="track",
            artist_name="Artist",
            provider="itunes_search",
            provider_id="999",
        )


@pytest.mark.asyncio
async def test_durable_feedback_flows_into_canonical_taste_snapshot(feedback_service):
    factory, feedback = feedback_service
    taste = MusicTasteService(session_factory=factory)
    await feedback.record(
        client_event_id="event-taste-1",
        action="fits_me",
        target_kind="artist",
        artist_name="Wardruna",
        provider="itunes_search",
        provider_id="123",
        mode="gaming",
    )
    snapshot = await taste.snapshot()

    match = snapshot.classify_candidate(
        VerifiedMusicCandidate(
            provider="test",
            provider_id="wardruna",
            media_type="artist",
            title="Wardruna",
            uri="test://verified",
            source="test",
            metadata={"artist_name": "Wardruna"},
        ),
        mode="gaming",
    )
    assert match.classification == "exploratory"
    assert match.familiarity == 0.0
    assert match.preference > 0.7
    assert snapshot.artists["wardruna"].contexts["gaming"].preference > 0.7
