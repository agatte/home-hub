"""
Music recommendation service.

Uses Last.fm for similar-artist discovery and the iTunes Search API
for track metadata and 30-second preview URLs. Generates per-mode
recommendations based on the user's taste profile.
"""
import asyncio
import json
import logging
import math
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta, timezone
from threading import Event
from typing import Optional
from urllib.parse import quote_plus, urlencode
from urllib.request import Request

import httpx
from sqlalchemy import delete, select, update

from backend.database import async_session
from backend.models import (
    MusicArtist,
    Recommendation,
    RecommendationFeedback,
    TasteProfile,
)
from backend.services.apple_music_lastfm_recent_source import (
    RecentHTTPS,
    _read_https,
    _read_lastfm_json,
)
from backend.services.lastfm_recent_seeds import (
    MAX_SEED_ARTISTS,
    RECENT_LISTENING_DISCOVERY_SOURCE,
    seeded_itunes_id,
)
from backend.services.library_import_service import GENRE_MODE_MAP

logger = logging.getLogger("home_hub.music.recs")

LASTFM_BASE = "https://ws.audioscrobbler.com/2.0/"
ITUNES_SEARCH = "https://itunes.apple.com/search"
ITUNES_LOOKUP = "https://itunes.apple.com/lookup"

# Cache TTL for Last.fm similar-artist data
SIMILAR_CACHE_DAYS = 30
SEMANTIC_TAG_CACHE_TTL = timedelta(days=7)
SEMANTIC_TAG_EMPTY_CACHE_TTL = timedelta(hours=1)


# Only fixed public style tags go to Last.fm. Never interpolate desktop context.
_GAME_TAGS = {
    "league": ("orchestral", "cinematic", "instrumental"),
    "valheim": ("nordic folk", "nordic", "neofolk"),
    "rust": ("industrial ambient", "dark ambient", "ambient industrial"),
}


class RecommendationService:
    """
    Generates per-mode music recommendations using Last.fm + iTunes APIs.

    Flow:
    1. Pull seed artists from TasteProfile matching the target mode's genres
    2. Query Last.fm for similar artists (cached in MusicArtist.similar_artists)
    3. Score candidates by genre overlap, feedback history, novelty
    4. Fetch iTunes metadata (preview URL, artwork) for top candidates
    5. Persist as Recommendation rows
    """

    def __init__(
        self, lastfm_api_key: Optional[str] = None, *,
        profile_session_factory=async_session, recent_seed_https: RecentHTTPS | None = None,
    ) -> None:
        self._lastfm_key = lastfm_api_key
        self._game_turns = dict.fromkeys(_GAME_TAGS, 0)
        self._profile_session_factory = profile_session_factory
        self._recent_seed_https = recent_seed_https
        # The owner preview uses only the injected transport for seeded requests.
        self._http = httpx.AsyncClient(timeout=15.0) if recent_seed_https is None else None
        # Semaphore for rate limiting external API calls
        self._api_sem = asyncio.Semaphore(1)
        self._semantic_tag_cache: dict[tuple[str, str], tuple[datetime, list[dict], timedelta]] = {}

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._http is not None:
            await self._http.aclose()

    @property
    def enabled(self) -> bool:
        """Whether recommendations are available (requires Last.fm API key)."""
        return bool(self._lastfm_key)

    async def _load_profile(self) -> Optional[TasteProfile]:
        """Load the current imported taste profile without mutating it."""
        async with self._profile_session_factory() as session:
            result = await session.execute(select(TasteProfile).limit(1))
            return result.scalar_one_or_none()

    async def discover_artist_candidates(
        self,
        mode: str,
        *,
        count: int = 8,
        tracks_per_artist: int = 3,
    ) -> list[dict]:
        """Return non-persisting, provider-verified discovery candidates.

        Last.fm supplies artist adjacency; iTunes verifies concrete track
        identities and metadata.  This method deliberately does not create or
        update Recommendation rows: the shared Music Intelligence layer owns
        ranking/explanations, while durable feedback remains explicit.
        """
        if not self._lastfm_key:
            return []
        profile = await self._load_profile()
        if not profile:
            return []
        seeds = self._get_seed_artists(profile, mode)
        if not seeds:
            return []

        owned_artists = {
            str(a.get("name") or "").strip().casefold()
            for a in profile.top_artists
            if isinstance(a, dict) and a.get("name")
        }
        return await self._discover_from_artist_seeds(
            seeds[:5], owned_artists, count=count, tracks_per_artist=tracks_per_artist,
        )

    async def discover_recent_seed_candidates(
        self, mode: str, seed_artists: tuple[str, ...], *,
        excluded_artists: set[str], tracks_per_artist: int, still_authorized: Callable[[], bool],
        permits_catalog_artist: Callable[[str], bool],
    ) -> list[dict]:
        """Retrieve a small separate pool with redacted provenance and no seed cache."""
        if not self.enabled or not seed_artists or not still_authorized():
            return []
        profile = await self._load_profile()
        if profile is None:
            return []
        owned = {
            str(a.get("name") or "").strip().casefold()
            for a in profile.top_artists
            if isinstance(a, dict) and a.get("name")
        }
        # The baseline already queried its mode-selected seeds. Other owned
        # artists can still be useful as seeds for finding unowned neighbors.
        baseline_seeds = {
            name.strip().casefold()
            for name in self._get_seed_artists(profile, mode)[:5]
        }
        seeds = tuple(name for name in seed_artists if name.casefold() not in baseline_seeds)
        return await self._discover_from_artist_seeds(
            seeds[:MAX_SEED_ARTISTS], owned | excluded_artists,
            count=4, tracks_per_artist=max(1, min(5, tracks_per_artist)),
            still_authorized=still_authorized, permits_catalog_artist=permits_catalog_artist,
        )

    async def _discover_from_artist_seeds(
        self, seeds: Sequence[str], excluded_artists: set[str], *,
        count: int, tracks_per_artist: int, still_authorized: Callable[[], bool] | None = None,
        permits_catalog_artist: Callable[[str], bool] | None = None,
    ) -> list[dict]:
        recent = still_authorized is not None
        if recent and permits_catalog_artist is None:
            return []
        candidates: dict[str, dict] = {}
        for seed_name in seeds:
            if still_authorized is not None:
                if not still_authorized():
                    return []
                similar = await self._query_recent_seed_similar(seed_name, still_authorized)
                if similar is None:
                    return []
            else:
                similar = await self._get_similar_artists(seed_name, persist_cache=False)
            for artist_info in similar:
                name = str(artist_info.get("name") or "").strip()
                if not name:
                    continue
                key = name.casefold()
                if key in excluded_artists or (recent and not permits_catalog_artist(name)):
                    continue
                try:
                    match = max(0.0, min(1.0, float(artist_info.get("match", 0.0))))
                except (TypeError, ValueError):
                    match = 0.0
                current = candidates.get(key)
                if current is None or match > current["source_match"]:
                    candidates[key] = {
                        "artist_name": name,
                        "seed_artist": "recent listening" if recent else seed_name,
                        "source_match": match,
                    }

        ranked = sorted(
            candidates.values(),
            key=lambda item: (-item["source_match"], item["artist_name"].casefold()),
        )
        if recent:
            ranked = ranked[:8]
        results: list[dict] = []
        for candidate in ranked:
            if still_authorized is not None and not still_authorized():
                return []
            search_options = {"still_authorized": still_authorized} if recent else {}
            tracks = await self._search_itunes_tracks(
                candidate["artist_name"], limit=tracks_per_artist, **search_options,
            )
            if still_authorized is not None and not still_authorized():
                return []
            if not tracks:
                continue
            results.append({
                **candidate,
                "source": (
                    RECENT_LISTENING_DISCOVERY_SOURCE if recent else "lastfm_similar+itunes_search"
                ),
                "tracks": tracks,
            })
            if len(results) >= max(1, count):
                break
        return results

    async def _query_recent_seed_similar(
        self, artist_name: str, still_authorized: Callable[[], bool],
    ) -> list[dict] | None:
        # The normal httpx request logger and similarity DB cache can expose
        # query names. Use the bounded Last.fm transport for these seeds.
        cancelled = Event()

        def allowed():
            return not cancelled.is_set() and still_authorized() is True

        def fetch():
            if not allowed():
                return None
            data = _read_lastfm_json({
                "method": "artist.getsimilar", "artist": artist_name,
                "api_key": self._lastfm_key, "limit": 8,
            }, still_authorized=allowed, read_https=self._recent_seed_https)
            rows = data["similarartists"]["artist"]
            if type(rows) is not list:
                return None
            return [
                row for row in rows[:8]
                if type(row) is dict and type(row.get("name")) is str
                and 0 < len(row["name"]) <= 200 and row["name"].isprintable()
                and math.isfinite(float(row.get("match", 0)))
            ]

        async with self._api_sem:
            try:
                result = await asyncio.to_thread(fetch)
                await asyncio.sleep(0.2)
                return result if allowed() else None
            except Exception:
                return None
            finally:
                cancelled.set()

    async def similar_tracks_for_artist(self, artist: str) -> list[dict]:
        """Read-only bounded adjacency for a user-selected session tail."""
        if not self.enabled or not isinstance(artist, str) or not artist.strip():
            return []
        similar = await self._get_similar_artists(artist, persist_cache=False)
        ranked = []
        seen = {artist.strip().casefold()}
        for row in similar:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or "").strip()
            try:
                score = float(row.get("match"))
            except (TypeError, ValueError):
                continue
            if not name or name.casefold() in seen or not math.isfinite(score) or not 0.5 <= score <= 1:
                continue
            seen.add(name.casefold())
            ranked.append((score, name))
        result = []
        for score, name in sorted(ranked, key=lambda item: -item[0])[:3]:
            for track in (await self._search_itunes_tracks(name, limit=2))[:2]:
                result.append({**track, "seed_artist": artist, "source_match": score})
        return result

    async def discover_game_candidates(
        self, intent: str, *, count: int = 8, tracks_per_artist: int = 3,
    ) -> list[dict]:
        """Nominate artists for automatic Gaming. Track qualification happens in discovery."""
        if not self.enabled or intent not in _GAME_TAGS or count <= 0 or tracks_per_artist <= 0:
            return []
        count = min(count, 12)
        turn = self._game_turns[intent]
        self._game_turns[intent] += 1
        tags = _GAME_TAGS[intent]
        first = turn % len(tags)
        groups = []
        for tag in tags[first:] + tags[:first]:
            try:
                artists = await asyncio.wait_for(
                    self._query_lastfm_tag_artists(tag, limit=8), timeout=3.3,
                )
            except TimeoutError:
                continue
            if artists:
                groups.append((tag, artists[:8]))

        # Interleave all three sources before the catalog budget can run out.
        # Keep the original tag rank for scoring, independent of retrieval order.
        candidates = {}
        for offset in range(8):
            for tag, artists in groups:
                if offset >= len(artists):
                    continue
                rank = (turn + offset) % len(artists)
                name = artists[rank].strip()
                if name:
                    candidates.setdefault(name.casefold(), (tag, rank, name))

        results = []
        remaining_tracks = 36
        width = min(12, max(tracks_per_artist, 36 // count))
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 4.0
        for tag, rank, name in list(candidates.values())[:min(12, count + 3)]:
            remaining = deadline - loop.time()
            if remaining <= 0 or not remaining_tracks or len(results) >= count:
                break
            limit = min(width, remaining_tracks)
            remaining_tracks -= limit
            try:
                tracks = await asyncio.wait_for(
                    self._search_itunes_tracks(name, limit=limit), timeout=min(2.0, remaining),
                )
            except TimeoutError:
                continue
            tracks = tracks[:limit]
            if tracks:
                start = turn % len(tracks)
                results.append({
                    "artist_name": name,
                    "seed_artist": f"tag:{tag}",
                    "source_match": max(0.0, 0.75 - 0.035 * rank),
                    "source": "lastfm_mood_tag+itunes_search",
                    "tracks": tracks[start:] + tracks[:start],
                })
        return results

    async def discover_mood_candidates(
        self,
        mood: str,
        *,
        count: int = 8,
        tracks_per_artist: int = 3,
    ) -> list[dict]:
        """Bounded, opt-in Last.fm mood-tag discovery; never writes history.

        This deliberate source differs from artist similarity. It checks the
        exact iTunes catalog identity of returned artists/tracks. Return a wider
        pool (9-12 songs) for track-level mood qualification in the discovery
        layer; artist tags only nominate candidates, never qualify songs.
        """
        if mood != "relax" or not self._lastfm_key:
            return []
        profile = await self._load_profile()
        if profile is None:
            return []
        owned = {
            str(artist.get("name") or "").strip().casefold()
            for artist in profile.top_artists
            if isinstance(artist, dict) and artist.get("name")
        }
        candidates: dict[str, dict] = {}
        for tag in ("chillout", "mellow", "acoustic"):
            artists = await self._query_lastfm_tag_artists(tag, limit=8)
            for rank, name in enumerate(artists):
                cleaned = str(name or "").strip()
                key = cleaned.casefold()
                if not key or key in owned or key in candidates:
                    continue
                candidates[key] = {
                    "artist_name": cleaned,
                    "seed_artist": f"tag:{tag}",
                    # Ranking within this provider list, NOT taste similarity.
                    "source_match": max(0.0, 0.75 - 0.035 * rank),
                }
        results: list[dict] = []
        # Allow a bounded provider budget; slow individual catalog lookups must
        # not consume the UI's entire request window or hide partial evidence.
        deadline = asyncio.get_running_loop().time() + 4.0
        for candidate in list(candidates.values())[:min(12, max(1, count + 3))]:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                break
            try:
                tracks = await asyncio.wait_for(
                    self._search_itunes_tracks(
                        candidate["artist_name"], limit=min(12, max(9, tracks_per_artist)),
                    ),
                    timeout=min(2.0, remaining),
                )
            except TimeoutError:
                continue
            if not tracks:
                continue
            results.append({
                **candidate,
                "source": "lastfm_mood_tag+itunes_search",
                "tracks": tracks,
            })
            if len(results) >= max(1, count):
                break
        return results

    async def generate_recommendations(
        self, mode: str, count: int = 10
    ) -> list[dict]:
        """
        Generate recommendations for a mode based on the taste profile.

        Args:
            mode: Activity mode to generate recommendations for.
            count: Number of recommendations to generate.

        Returns:
            List of recommendation dicts with artist, track, preview info.
        """
        if not self._lastfm_key:
            logger.warning("Last.fm API key not configured — skipping recommendations")
            return []

        # Load taste profile
        profile = await self._load_profile()

        if not profile:
            logger.warning("No taste profile found — import library first")
            return []

        # Get seed artists for this mode
        seeds = self._get_seed_artists(profile, mode)
        if not seeds:
            logger.info(f"No seed artists found for mode '{mode}'")
            return []

        logger.info(
            f"Generating {count} recommendations for '{mode}' from "
            f"{len(seeds)} seed artists"
        )

        # Get similar artists from Last.fm (with caching)
        candidates: dict[str, dict] = {}
        owned_artists = {a["name"].lower() for a in profile.top_artists}

        # Exclude artists already recommended in other modes
        async with async_session() as session:
            result = await session.execute(
                select(Recommendation.artist_name).where(
                    Recommendation.source_mode != mode,
                    Recommendation.status == "pending",
                )
            )
            other_mode_artists = {r[0].lower() for r in result.all()}

        for seed_name in seeds[:5]:
            similar = await self._get_similar_artists(seed_name)
            for artist_info in similar:
                name = artist_info["name"]
                name_lower = name.lower()
                # Skip artists already in library or recommended in other modes
                if name_lower in owned_artists or name_lower in other_mode_artists:
                    continue
                if name_lower not in candidates:
                    candidates[name_lower] = {
                        "name": name,
                        "match": artist_info.get("match", 0.5),
                        "seed": seed_name,
                    }

        if not candidates:
            logger.info(f"No new candidates found for mode '{mode}'")
            return []

        # Score candidates
        scored = await self._score_candidates(candidates, mode, profile)
        top = sorted(scored, key=lambda x: x["score"], reverse=True)[:count]

        # Fetch iTunes metadata for top candidates
        recommendations = []
        for candidate in top:
            itunes_data = await self._search_itunes(candidate["name"])
            rec = {
                "artist_name": candidate["name"],
                "track_name": itunes_data.get("track_name"),
                "album_name": itunes_data.get("album_name"),
                "preview_url": itunes_data.get("preview_url"),
                "artwork_url": itunes_data.get("artwork_url"),
                "itunes_url": itunes_data.get("itunes_url"),
                "source_mode": mode,
                "reason": f"Similar to {candidate['seed']} in your library",
                "score": candidate["score"],
                "status": "pending",
            }
            recommendations.append(rec)

        # Persist to database
        await self._save_recommendations(mode, recommendations)

        logger.info(
            f"Generated {len(recommendations)} recommendations for '{mode}'"
        )
        return recommendations

    async def get_recommendations(
        self, mode: str, status: str = "pending"
    ) -> list[dict]:
        """
        Get existing recommendations for a mode.

        Args:
            mode: Activity mode.
            status: Filter by status (pending, liked, dismissed).

        Returns:
            List of recommendation dicts.
        """
        async with async_session() as session:
            query = (
                select(Recommendation)
                .where(
                    Recommendation.source_mode == mode,
                    Recommendation.status == status,
                )
                .order_by(Recommendation.score.desc())
                .limit(20)
            )
            result = await session.execute(query)
            rows = result.scalars().all()

        return [
            {
                "id": r.id,
                "artist_name": r.artist_name,
                "track_name": r.track_name,
                "album_name": r.album_name,
                "preview_url": r.preview_url,
                "artwork_url": r.artwork_url,
                "itunes_url": r.itunes_url,
                "source_mode": r.source_mode,
                "reason": r.reason,
                "score": r.score,
                "status": r.status,
            }
            for r in rows
        ]

    async def update_feedback(self, rec_id: int, action: str) -> bool:
        """
        Record user feedback on a recommendation.

        Args:
            rec_id: Recommendation ID.
            action: Feedback action (liked, dismissed).

        Returns:
            True if the recommendation was found and updated.
        """
        async with async_session() as session:
            result = await session.execute(
                update(Recommendation)
                .where(Recommendation.id == rec_id)
                .values(status=action)
            )
            if result.rowcount == 0:
                return False

            session.add(RecommendationFeedback(
                recommendation_id=rec_id,
                action=action,
            ))
            await session.commit()

        logger.info(f"Recommendation {rec_id} marked as '{action}'")
        return True

    def _get_seed_artists(
        self, profile: TasteProfile, mode: str
    ) -> list[str]:
        """
        Get top artists whose genres match the target mode.

        Uses genre-based matching first, then falls back to a mode-specific
        offset into the artist list so different modes get different seeds.
        """
        mode_genres = set()
        for keyword in GENRE_MODE_MAP.get(mode, []):
            mode_genres.add(keyword.lower())

        # Also include user's mode_genre_map
        for genre in profile.mode_genre_map.get(mode, []):
            mode_genres.add(genre.lower())

        if not mode_genres:
            # Fallback: offset into artist list by mode to avoid duplicates
            mode_offset = list(GENRE_MODE_MAP.keys()).index(mode) if mode in GENRE_MODE_MAP else 0
            start = mode_offset * 5
            return [a["name"] for a in profile.top_artists[start:start + 5]]

        seeds = []
        for artist in profile.top_artists:
            artist_genres = {g.lower() for g in artist.get("genres", [])}
            if artist_genres & mode_genres:
                seeds.append(artist["name"])
                if len(seeds) >= 5:
                    break

        # If no genre match, offset by mode so each mode gets different artists
        if not seeds:
            mode_offset = list(GENRE_MODE_MAP.keys()).index(mode) if mode in GENRE_MODE_MAP else 0
            start = mode_offset * 3
            artists = profile.top_artists[start:start + 5]
            if not artists:
                artists = profile.top_artists[:5]
            seeds = [a["name"] for a in artists]

        return seeds

    async def _get_similar_artists(
        self, artist_name: str, *, persist_cache: bool = True,
    ) -> list[dict]:
        """
        Get similar artists from Last.fm (with DB cache).

        Returns:
            List of {name, match} dicts.
        """
        # Check cache
        async with async_session() as session:
            result = await session.execute(
                select(MusicArtist).where(MusicArtist.name == artist_name)
            )
            db_artist = result.scalar_one_or_none()

        if db_artist and db_artist.similar_artists and db_artist.similar_fetched_at:
            fetched_at = db_artist.similar_fetched_at.replace(tzinfo=timezone.utc)
            age = datetime.now(timezone.utc) - fetched_at
            if age < timedelta(days=SIMILAR_CACHE_DAYS):
                return db_artist.similar_artists

        # Query Last.fm
        similar = await self._query_lastfm_similar(artist_name)

        # Cache result for the legacy durable recommendation path only.
        # Shadow discovery may read this cache but never writes it.
        if similar and persist_cache:
            async with async_session() as session:
                if db_artist:
                    await session.execute(
                        update(MusicArtist)
                        .where(MusicArtist.name == artist_name)
                        .values(
                            similar_artists=similar,
                            similar_fetched_at=datetime.now(timezone.utc),
                        )
                    )
                await session.commit()

        return similar

    async def _query_lastfm_similar(
        self, artist_name: str, limit: int = 15
    ) -> list[dict]:
        """Query Last.fm API for similar artists."""
        async with self._api_sem:
            try:
                resp = await self._http.get(
                    LASTFM_BASE,
                    params={
                        "method": "artist.getsimilar",
                        "artist": artist_name,
                        "api_key": self._lastfm_key,
                        "format": "json",
                        "limit": limit,
                    },
                )
                await asyncio.sleep(0.2)  # Rate limit: 5 req/sec

                if resp.status_code != 200:
                    logger.warning(
                        f"Last.fm API error for '{artist_name}': {resp.status_code}"
                    )
                    return []

                data = resp.json()
                artists = data.get("similarartists", {}).get("artist", [])
                return [
                    {
                        "name": a["name"],
                        "match": float(a.get("match", 0.5)),
                    }
                    for a in artists
                    if isinstance(a, dict)
                ]

            except Exception as e:
                logger.error(f"Last.fm query failed for '{artist_name}': {e}")
                return []

    async def _query_lastfm_tag_artists(self, tag: str, *, limit: int = 8) -> list[str]:
        """Retrieve bounded provider-named artists for a specific mood tag."""
        async with self._api_sem:
            try:
                resp = await self._http.get(
                    LASTFM_BASE,
                    params={
                        "method": "tag.gettopartists",
                        "tag": tag,
                        "api_key": self._lastfm_key,
                        "format": "json",
                        "limit": max(1, min(12, limit)),
                    },
                    timeout=3.0,
                )
                await asyncio.sleep(0.2)
                if resp.status_code != 200:
                    logger.warning("Last.fm mood-tag search failed for %s: %s", tag, resp.status_code)
                    return []
                rows = resp.json().get("topartists", {}).get("artist", [])
                if not isinstance(rows, list):
                    return []
                return [
                    name for row in rows[:max(1, min(12, limit))]
                    if isinstance(row, dict)
                    if (name := str(row.get("name") or "").strip())
                ]
            except Exception as exc:
                logger.warning("Last.fm mood-tag search unavailable for %s: %s", tag, type(exc).__name__)
                return []

    async def get_semantic_tags(
        self,
        artist_name: str,
        *,
        track_name: Optional[str] = None,
        limit: int = 20,
    ) -> list[dict]:
        """Return bounded Last.fm top tags with an in-memory freshness cache."""
        if not self._lastfm_key:
            return []
        artist = str(artist_name or "").strip()
        track = str(track_name or "").strip()
        if not artist:
            return []
        cache_key = (artist.casefold(), track.casefold())
        now = datetime.now(timezone.utc)
        cached = self._semantic_tag_cache.get(cache_key)
        if cached is not None:
            fetched_at, rows, ttl = cached
            if now - fetched_at <= ttl:
                return list(rows[: max(1, limit)])
        rows = await self._query_lastfm_top_tags(
            artist, track_name=track or None, limit=max(1, min(30, limit))
        )
        ttl = SEMANTIC_TAG_CACHE_TTL if rows else SEMANTIC_TAG_EMPTY_CACHE_TTL
        self._semantic_tag_cache[cache_key] = (now, list(rows), ttl)
        return list(rows)

    async def _query_lastfm_top_tags(
        self,
        artist_name: str,
        *,
        track_name: Optional[str] = None,
        limit: int = 20,
    ) -> list[dict]:
        """Query Last.fm artist.getTopTags or track.getTopTags."""
        params = {
            "method": "track.gettoptags" if track_name else "artist.gettoptags",
            "artist": artist_name,
            "api_key": self._lastfm_key,
            "format": "json",
        }
        if track_name:
            params["track"] = track_name
        async with self._api_sem:
            try:
                resp = await self._http.get(LASTFM_BASE, params=params)
                await asyncio.sleep(0.2)
                if resp.status_code != 200:
                    logger.warning(
                        "Last.fm top-tags error for '%s'%s: %s",
                        artist_name,
                        f" / '{track_name}'" if track_name else "",
                        resp.status_code,
                    )
                    return []
                tags = resp.json().get("toptags", {}).get("tag", [])
                result: list[dict] = []
                for row in tags:
                    if not isinstance(row, dict):
                        continue
                    name = str(row.get("name") or "").strip()
                    if not name:
                        continue
                    try:
                        count = int(row.get("count") or 0)
                    except (TypeError, ValueError):
                        count = 0
                    result.append({"name": name, "count": max(0, count)})
                    if len(result) >= max(1, limit):
                        break
                return result
            except Exception as exc:
                logger.warning(
                    "Last.fm top-tags query failed for '%s'%s: %s",
                    artist_name,
                    f" / '{track_name}'" if track_name else "",
                    exc,
                )
                return []
    async def lookup_itunes_track(self, provider_id: str) -> dict:
        """Re-verify one exact Apple/iTunes song identity by numeric track ID."""
        provider_id = str(provider_id or "").strip()
        if not provider_id.isdigit():
            return {}
        async with self._api_sem:
            try:
                resp = await self._http.get(
                    ITUNES_LOOKUP,
                    params={"id": provider_id, "entity": "song"},
                )
                await asyncio.sleep(0.2)
                if resp.status_code != 200:
                    return {}
                for result in resp.json().get("results", []):
                    if not isinstance(result, dict):
                        continue
                    result_id = str(result.get("trackId") or "").strip()
                    artist = str(result.get("artistName") or "").strip()
                    track = str(result.get("trackName") or "").strip()
                    external_url = str(result.get("trackViewUrl") or "").strip()
                    if result_id != provider_id or not artist or not track or not external_url:
                        continue
                    return {
                        "provider": "itunes_search",
                        "provider_id": provider_id,
                        "catalog_verified": True,
                        "playback_capability": "metadata_only",
                        "playback_adapter": None,
                        "playback_reference": None,
                        "playback_reason": "provider_resolution_required",
                        "artist_name": artist,
                        "track_name": track,
                        "album_name": result.get("collectionName"),
                        "preview_url": result.get("previewUrl"),
                        "artwork_url": result.get("artworkUrl100"),
                        "external_url": external_url,
                    }
                return {}
            except Exception as exc:
                logger.warning("iTunes exact lookup failed for '%s': %s", provider_id, exc)
                return {}

    async def _search_itunes_tracks(
        self, artist_name: str, *, limit: int = 3,
        still_authorized: Callable[[], bool] | None = None,
    ) -> list[dict]:
        """Return verified iTunes tracks for exactly the requested artist."""
        async with self._api_sem:
            try:
                params = {
                    "term": artist_name,
                    "media": "music",
                    "entity": "song",
                    "limit": max(5, min(25, limit * 3)),
                }
                if still_authorized is None:
                    resp = await self._http.get(ITUNES_SEARCH, params=params)
                    await asyncio.sleep(0.5)
                    if resp.status_code != 200:
                        return []
                    data = resp.json()
                else:
                    if not still_authorized():
                        return []
                    # This request carries a derived artist name. Use the
                    # byte-capped HTTPS reader without HTTPX request logging.
                    request = Request(
                        ITUNES_SEARCH + "?" + urlencode(params),
                        headers={"Accept": "application/json"},
                    )
                    cancelled = Event()

                    def allowed():
                        return not cancelled.is_set() and still_authorized() is True

                    def fetch():
                        if allowed():
                            read = self._recent_seed_https or _read_https
                            return read(request, still_authorized=allowed)
                        return None

                    try:
                        raw = await asyncio.to_thread(fetch)
                    finally:
                        # A worker that has already entered HTTPS may still finish.
                        cancelled.set()
                    if raw is None or not still_authorized():
                        return []
                    await asyncio.sleep(0.5)
                    if not still_authorized():
                        return []
                    data = json.loads(raw)
                results = data.get("results", [])
                verified: list[dict] = []
                seen: set[str] = set()
                wanted = artist_name.strip().casefold()
                for result in results:
                    if not isinstance(result, dict):
                        continue
                    result_artist = str(result.get("artistName") or "").strip()
                    track_name = str(result.get("trackName") or "").strip()
                    provider_id = (
                        seeded_itunes_id(result.get("trackId")) if still_authorized is not None
                        else str(result.get("trackId") or "").strip()
                    )
                    if result_artist.casefold() != wanted or not track_name or not provider_id:
                        continue
                    if provider_id in seen:
                        continue
                    seen.add(provider_id)
                    verified.append({
                        "provider": "itunes_search",
                        "provider_id": provider_id,
                        "catalog_verified": True,
                        "playback_capability": "metadata_only",
                        "playback_adapter": None,
                        "playback_reference": None,
                        "playback_reason": "provider_resolution_required",
                        "artist_name": result_artist,
                        "track_name": track_name,
                        "album_name": result.get("collectionName"),
                        "album_provider_id": (
                            seeded_itunes_id(result.get("collectionId"))
                            if still_authorized is not None else str(result.get("collectionId") or "")
                        ),
                        "album_external_url": result.get("collectionViewUrl"),
                        "preview_url": result.get("previewUrl"),
                        "artwork_url": result.get("artworkUrl100"),
                        "external_url": result.get("trackViewUrl"),
                    })
                    if len(verified) >= max(1, limit):
                        break
                return verified
            except Exception as exc:
                if still_authorized is None:
                    logger.error("iTunes discovery search failed for '%s': %s", artist_name, exc)
                return []

    async def _search_itunes(self, artist_name: str) -> dict:
        """
        Search iTunes for an artist's top track with preview URL.

        Returns:
            Dict with track_name, album_name, preview_url, artwork_url, itunes_url.
        """
        async with self._api_sem:
            try:
                resp = await self._http.get(
                    ITUNES_SEARCH,
                    params={
                        "term": artist_name,
                        "media": "music",
                        "limit": 3,
                    },
                )
                await asyncio.sleep(0.5)  # iTunes undocumented rate limit

                if resp.status_code != 200:
                    return {}

                data = resp.json()
                results = data.get("results", [])
                if not results:
                    return {}

                # Pick the first result with a preview URL
                for result in results:
                    if result.get("previewUrl"):
                        return {
                            "track_name": result.get("trackName"),
                            "album_name": result.get("collectionName"),
                            "preview_url": result.get("previewUrl"),
                            "artwork_url": result.get("artworkUrl100"),
                            "itunes_url": result.get("trackViewUrl"),
                        }

                # Fallback: first result without preview
                r = results[0]
                return {
                    "track_name": r.get("trackName"),
                    "album_name": r.get("collectionName"),
                    "preview_url": None,
                    "artwork_url": r.get("artworkUrl100"),
                    "itunes_url": r.get("trackViewUrl"),
                }

            except Exception as e:
                logger.error(f"iTunes search failed for '{artist_name}': {e}")
                return {}

    async def _score_candidates(
        self,
        candidates: dict[str, dict],
        mode: str,
        profile: TasteProfile,
    ) -> list[dict]:
        """Score recommendation candidates."""
        # Load feedback history
        async with async_session() as session:
            result = await session.execute(
                select(Recommendation).where(
                    Recommendation.source_mode == mode,
                    Recommendation.status.in_(["liked", "dismissed"]),
                )
            )
            feedback = result.scalars().all()

        liked_artists = {r.artist_name.lower() for r in feedback if r.status == "liked"}
        dismissed_artists = {r.artist_name.lower() for r in feedback if r.status == "dismissed"}

        # Mode genres for scoring
        mode_genres = set()
        for keyword in GENRE_MODE_MAP.get(mode, []):
            mode_genres.add(keyword.lower())

        scored = []
        for name_lower, info in candidates.items():
            score = info["match"]  # Base: Last.fm similarity (0-1)

            # Boost if previously liked similar artist
            if name_lower in liked_artists:
                score += 0.3
            # Penalty if previously dismissed
            if name_lower in dismissed_artists:
                score -= 0.5

            scored.append({
                "name": info["name"],
                "score": round(score, 3),
                "seed": info["seed"],
            })

        return scored

    async def _save_recommendations(
        self, mode: str, recommendations: list[dict]
    ) -> None:
        """Persist recommendations to database (clears old pending for mode)."""
        async with async_session() as session:
            # Remove old pending recommendations for this mode
            await session.execute(
                delete(Recommendation).where(
                    Recommendation.source_mode == mode,
                    Recommendation.status == "pending",
                )
            )

            for rec in recommendations:
                session.add(Recommendation(**rec))

            await session.commit()
