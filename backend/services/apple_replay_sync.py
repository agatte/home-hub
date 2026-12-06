"""Opt-in weekly Replay capture into one bounded local app_settings value."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import SQLAlchemyError

from backend.database import async_session
from backend.models import AppSetting
from backend.services.apple_replay_page import (
    TRACK_COUNT,
    TRACK_ID_PATTERN,
    ReplayLink,
    ReplayPageError,
    ReplayTrack,
    fetch_replay_page,
    parse_replay_link,
    parse_replay_page,
    valid_track_text,
)

logger = logging.getLogger("home_hub.apple_replay")
SETTING_KEY = "apple_replay_rank_capture_v1"
REFRESH_INTERVAL = timedelta(days=7)
RETRY_INTERVAL = timedelta(days=1)
FRESHNESS = timedelta(days=21)
MAX_HISTORY = 4
_CHECK_SECONDS = 3600
TrackId = Annotated[str, StringConstraints(strict=True, pattern=rf"^{TRACK_ID_PATTERN}$")]
SourceKey = Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$")]


class _StoredModel(BaseModel, extra="forbid"):
    model_config = ConfigDict(hide_input_in_errors=True)


class _StoredTrack(_StoredModel):
    track_id: TrackId
    title: str = Field(strict=True, repr=False)
    artist: str = Field(strict=True, repr=False)

    @field_validator("title", "artist")
    @classmethod
    def validate_text(cls, value, info):
        if not valid_track_text(value, 300 if info.field_name == "title" else 200):
            raise ValueError("invalid Replay metadata")
        return value


class _Attempt(_StoredModel):
    source: SourceKey
    year: int = Field(strict=True, ge=2019, le=2099)
    started_at: AwareDatetime


class _RankChange(_StoredModel):
    captured_at: AwareDatetime
    ordered_ids: list[TrackId] = Field(min_length=TRACK_COUNT, max_length=TRACK_COUNT)


class _Snapshot(_StoredModel):
    source: SourceKey
    year: int = Field(strict=True, ge=2019, le=2099)
    checked_at: AwareDatetime
    tracks: list[_StoredTrack] = Field(min_length=TRACK_COUNT, max_length=TRACK_COUNT, repr=False)
    rank_history: list[_RankChange] = Field(min_length=1, max_length=MAX_HISTORY, repr=False)

    def is_for(self, link: ReplayLink) -> bool:
        return self.source == link.source_key and self.year == link.year


class _State(_StoredModel):
    version: Literal[1] = 1
    attempt: _Attempt
    good: _Snapshot | None = Field(default=None, repr=False)


def _decode(payload: dict | None) -> _State | None:
    if payload is None:
        return None
    state = _State.model_validate(payload)
    good = state.good
    if good is None:
        return state
    ids = [track.track_id for track in good.tracks]
    if (
        good.rank_history[-1].ordered_ids != ids
        or good.rank_history[-1].captured_at > good.checked_at
        or any(len(set(change.ordered_ids)) != TRACK_COUNT for change in good.rank_history)
        or any(
            left.captured_at >= right.captured_at or left.ordered_ids == right.ordered_ids
            for left, right in zip(good.rank_history, good.rank_history[1:])
        )
    ):
        raise ValueError("invalid Replay rank history")
    return state


class AppleReplaySync:
    """Refresh and read only the currently granted annual link's rank evidence."""

    def __init__(
        self,
        link: ReplayLink,
        *,
        session_factory=async_session,
        fetch: Callable[[ReplayLink], Awaitable[bytes]] = fetch_replay_page,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._link = link
        self._session_factory = session_factory
        self._fetch = fetch
        self._clock = clock

    @classmethod
    def from_config(cls, enabled: bool, read_url: Callable[[], str | None]) -> AppleReplaySync | None:
        if enabled is not True:
            return None
        try:
            return cls(parse_replay_link(read_url()))
        except ReplayPageError:
            logger.warning("Apple Replay sync inactive: missing or invalid annual link")
            return None

    async def _load(self) -> dict | None:
        async with self._session_factory() as session:
            return await session.scalar(select(AppSetting.value).where(AppSetting.key == SETTING_KEY))

    async def _replace(self, previous: dict | None, state: _State) -> bool:
        """Commit a claim or publish only if this exact row has not changed."""
        value = state.model_dump(mode="json")
        if previous is None:
            statement = insert(AppSetting).values(key=SETTING_KEY, value=value).on_conflict_do_nothing(
                index_elements=[AppSetting.key],
            )
        else:
            statement = (
                update(AppSetting)
                .where(AppSetting.key == SETTING_KEY, AppSetting.value == previous)
                .values(value=value)
            )
        async with self._session_factory() as session:
            result = await session.execute(statement)
            await session.commit()
            return result.rowcount == 1

    async def fresh_tracks(self, now: datetime) -> tuple[ReplayTrack, ...]:
        try:
            state = _decode(await self._load())
        except (SQLAlchemyError, ValueError):
            return ()
        good = state.good if state else None
        if good is None or not good.is_for(self._link) or not timedelta(0) <= now - good.checked_at < FRESHNESS:
            return ()
        return tuple(ReplayTrack(track.track_id, track.title, track.artist) for track in good.tracks)

    async def refresh_if_due(self) -> None:
        """Claim before I/O so restarts and competing refreshes cannot repeat it."""
        try:
            await self._refresh()
        except ReplayPageError:
            # Never send the originating exception (or its request/data) to logging.
            logger.warning("Apple Replay refresh failed: request or page rejected")
        except Exception:
            logger.warning("Apple Replay refresh failed: local sync error")

    async def _refresh(self) -> None:
        previous = await self._load()
        state = _decode(previous)
        now = self._clock()
        link = self._link
        good = state.good if state else None
        same_source = good is not None and good.is_for(link)
        if same_source and now - good.checked_at < REFRESH_INTERVAL:
            return
        if state is not None:
            attempt = state.attempt
            # An in-flight claim excludes even a differently configured writer.
            age = now - attempt.started_at
            if age < timedelta(minutes=1) or (
                attempt.source == link.source_key and attempt.year == link.year and age < RETRY_INTERVAL
            ):
                return
        claim = _State(
            attempt=_Attempt(source=link.source_key, year=link.year, started_at=now), good=good,
        )
        if not await self._replace(previous, claim):
            return
        tracks = parse_replay_page(await self._fetch(link), link)
        checked_at = max(now, self._clock())
        ids = [track.track_id for track in tracks]
        history = list(good.rank_history) if same_source else []
        changed = not history or history[-1].ordered_ids != ids
        if changed:
            history = [
                *history[-(MAX_HISTORY - 1):],
                _RankChange(captured_at=checked_at, ordered_ids=ids),
            ]
        snapshot = _Snapshot(
            source=link.source_key, year=link.year, checked_at=checked_at, rank_history=history,
            tracks=[
                _StoredTrack(track_id=track.track_id, title=track.title, artist=track.artist)
                for track in tracks
            ],
        )
        published = claim.model_copy(update={"good": snapshot})
        if await self._replace(claim.model_dump(mode="json"), published):
            logger.info("Apple Replay refresh succeeded; ranks %s", "changed" if changed else "unchanged")

    async def run(self) -> None:
        """Run under the backend lifespan; a late startup catches up if due."""
        while True:
            await self.refresh_if_due()
            await asyncio.sleep(_CHECK_SECONDS)
