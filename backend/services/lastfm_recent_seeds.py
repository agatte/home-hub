"""One-request Last.fm listening assertions for ephemeral artist retrieval."""
from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from threading import Event
from typing import Protocol
from urllib.request import Request

from backend.services.apple_music_lastfm_recent_source import (
    MAX_TRACKS,
    LastFmRecentUnavailable,
    RecentHTTPS,
    _read_recent_tracks,
)
from backend.services.apple_music_lastfm_shadow_feasibility import (
    MAX_UNIX_SECOND,
    MIN_UNIX_SECOND,
    _unix_second,
)

LOOKBACK_SECONDS = 7 * 86400
SEED_USE_SECONDS = 30
MAX_SEED_ARTISTS = 2
MAX_IDENTITY_LENGTH = 200
MAX_ITUNES_ID = 2**63 - 1
RECENT_LISTENING_DISCOVERY_SOURCE = "lastfm_recent_adjacency+itunes_search"


def _identity(value: object) -> str:
    if (type(value) is str and 0 < len(value) <= MAX_IDENTITY_LENGTH
            and value.isprintable() and "|" not in value):
        return value.strip()
    return ""


def seeded_itunes_id(value: object) -> str | None:
    """Accept JSON integers or their canonical decimal spelling for exact-ID checks."""
    if type(value) is int:
        return str(value) if 0 < value <= MAX_ITUNES_ID else None
    if (type(value) is str and 0 < len(value) <= 19 and value.isascii()
            and value.isdecimal() and value[0] != "0" and int(value) <= MAX_ITUNES_ID):
        return value
    return None


@dataclass(frozen=True, slots=True, repr=False)
class RecentListeningAssertion:
    """Provider-reported text and time, with unknown Sonos overlap."""

    artist: str
    title: str
    second: int


class LastFmNamedRecentSource:
    """One bounded recent page per read, with caller-supplied account and transport."""

    __slots__ = ("_username", "_api_key", "_fetch_bytes", "_limit", "_read_https")

    def __init__(
        self, username: str, api_key: str, *,
        fetch_bytes: Callable[[Request], bytes] | None = None,
        limit: int = MAX_TRACKS,
        read_https: RecentHTTPS | None = None,
    ) -> None:
        self._username = username
        self._api_key = api_key
        self._fetch_bytes = fetch_bytes
        self._limit = limit
        self._read_https = read_https

    def __reduce_ex__(self, protocol):
        raise LastFmRecentUnavailable()

    def _read(
        self, *, now_seconds: int, still_authorized: Callable[[], bool] | None = None,
    ) -> tuple[RecentListeningAssertion, ...]:
        try:
            if type(now_seconds) is not int or not MIN_UNIX_SECOND <= now_seconds < MAX_UNIX_SECOND:
                raise LastFmRecentUnavailable()
            _, meta, tracks = _read_recent_tracks(
                self._username, self._api_key, self._limit, self._fetch_bytes,
                still_authorized=still_authorized, read_https=self._read_https,
            )
            if meta.get("page", "1") != "1":
                raise LastFmRecentUnavailable()
            playing = 0
            assertions = {}
            for row in tracks:
                if type(row) is not dict:
                    continue
                marker = row.get("@attr", {})
                status = marker.get("nowplaying", "false") if type(marker) is dict else None
                if status == "true":
                    playing += 1
                    continue
                if status != "false":
                    continue
                date = row.get("date")
                second = _unix_second(date.get("uts")) if type(date) is dict else None
                if second is None or not 0 <= now_seconds - second <= LOOKBACK_SECONDS:
                    continue
                artist_row = row.get("artist")
                artist = _identity(artist_row.get("#text")) if type(artist_row) is dict else ""
                title = _identity(row.get("name"))
                if artist and title:
                    assertions.setdefault(
                        (artist.casefold(), title.casefold(), second),
                        RecentListeningAssertion(artist, title, second),
                    )
            if playing > 1 or len(tracks) - playing > self._limit:
                raise LastFmRecentUnavailable()
            return tuple(sorted(assertions.values(), key=lambda row: -row.second))
        except Exception:
            pass
        # Raise outside the handler so a third-party exception is not attached.
        raise LastFmRecentUnavailable()


class RecentListeningAuthorization(Protocol):
    """Caller-owned, thread-safe check of current and revocable owner/account scope."""

    def permits_recent_listening(self, source: LastFmNamedRecentSource, mode: str) -> bool: ...


class RecentListeningSeedAdapter:
    """A one-shot read for one discovery request. Holds no observations or cache."""

    __slots__ = ("_source", "_authorization", "_clock", "_started", "_used")

    def __init__(
        self,
        source: LastFmNamedRecentSource,
        authorization: RecentListeningAuthorization,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._source = source
        self._authorization = authorization
        self._clock = clock
        self._started: float | None = None
        self._used = False

    def __reduce_ex__(self, protocol):
        raise LastFmRecentUnavailable()

    def active(self, mode: str, *, oldest_second: int | None = None) -> bool:
        try:
            now = self._clock()
            return (
                self._started is not None
                and 0 <= now - self._started < SEED_USE_SECONDS
                and (oldest_second is None or 0 <= int(now) - oldest_second <= LOOKBACK_SECONDS)
                and self._authorization.permits_recent_listening(self._source, mode) is True
            )
        except Exception:
            return False

    async def collect(self, mode: str) -> tuple[RecentListeningAssertion, ...]:
        if self._used:
            return ()
        self._used = True
        try:
            started = self._started = self._clock()
            if self.active(mode):
                cancelled = Event()

                def allowed():
                    return not cancelled.is_set() and self.active(mode)

                def read():
                    if not allowed():
                        return ()
                    return self._source._read(now_seconds=int(started), still_authorized=allowed)

                try:
                    rows = await asyncio.wait_for(
                        asyncio.to_thread(read),
                        timeout=SEED_USE_SECONDS,
                    )
                finally:
                    cancelled.set()
                if self.active(mode):
                    return rows
        except Exception:
            pass
        return ()
