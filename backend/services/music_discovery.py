"""Explainable, non-actuating music discovery for shared Music Intelligence (#257)."""
from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Protocol
from urllib.parse import unquote_plus

from backend.services.lastfm_recent_seeds import (
    MAX_SEED_ARTISTS,
    RECENT_LISTENING_DISCOVERY_SOURCE,
    SEED_USE_SECONDS,
    RecentListeningSeedAdapter,
    seeded_itunes_id,
)
from backend.services.music_semantics import (
    DeterministicSemanticIntentResolver,
    MusicSemanticAnalyzer,
    SemanticIntent,
    SemanticMusicMatch,
)
from backend.services.music_taste import (
    CandidateTasteMatch,
    MusicTasteProvider,
    MusicTasteSnapshot,
    _key,
    _track_key,
)
from backend.services.music_trust import MusicApprovalService
from backend.services.playlist_catalog import MusicCatalog, VerifiedMusicCandidate

DISCOVERY_POLICIES = ("gentle", "explore")
DISCOVERY_SOURCE_CACHE_TTL = timedelta(hours=1)
# A deliberate calming request should favor matched mood tags over artist
# similarity. This applies only when the semantic provider returned evidence.
EXPLICIT_RELAX_SEMANTIC_WEIGHT = 0.60
EXPLICIT_RELAX_SOURCE_TIMEOUT_SECONDS = 14.0
EXPLICIT_RELAX_SEMANTIC_TIMEOUT_SECONDS = 1.8
EXPLICIT_RELAX_TRACK_BUDGET = 36
EXPLICIT_RELAX_TRACK_WINDOW_SECONDS = 10.0


class MusicDiscoverySource(Protocol):
    @property
    def enabled(self) -> bool: ...

    async def discover_artist_candidates(
        self,
        mode: str,
        *,
        count: int = 8,
        tracks_per_artist: int = 3,
    ) -> list[dict]: ...


class RecentSeedDiscoverySource(Protocol):
    def __call__(
        self, mode: str, seed_artists: tuple[str, ...], *,
        excluded_artists: set[str], tracks_per_artist: int, still_authorized: Callable[[], bool],
        permits_catalog_artist: Callable[[str], bool],
    ) -> Awaitable[list[dict]]: ...


@dataclass(frozen=True)
class DiscoveryTrack:
    provider: str
    provider_id: str
    catalog_verified: bool
    playback_capability: str
    playback_adapter: Optional[str]
    playback_reference: Optional[str]
    playback_reason: Optional[str]
    artist_name: str
    track_name: str
    album_name: Optional[str]
    preview_url: Optional[str]
    artwork_url: Optional[str]
    external_url: Optional[str]
    taste_classification: str
    taste_preference: float
    taste_sources: tuple[str, ...]
    album_provider_id: Optional[str] = None
    album_external_url: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["taste_sources"] = list(self.taste_sources)
        return data


@dataclass(frozen=True)
class DiscoveryArtistCluster:
    artist_name: str
    seed_artist: str
    source: str
    source_match: float
    score: float
    artist_classification: str
    artist_preference: float
    artist_depth: int
    novelty_ratio: float
    semantic_score: Optional[float]
    semantic_intent: Optional[str]
    semantic_source: Optional[str]
    semantic_tags: tuple[str, ...]
    matched_semantics: tuple[str, ...]
    tracks: tuple[DiscoveryTrack, ...]
    reasons: tuple[str, ...]
    _score_without_replay: float | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        score = self.score if self._score_without_replay is None else self._score_without_replay
        return {
            "artist_name": self.artist_name,
            "seed_artist": self.seed_artist,
            "source": self.source,
            "source_match": round(self.source_match, 4),
            "score": round(score, 4),
            "artist_classification": self.artist_classification,
            "artist_preference": round(self.artist_preference, 4),
            "artist_depth": self.artist_depth,
            "novelty_ratio": round(self.novelty_ratio, 4),
            "semantic_score": (
                round(self.semantic_score, 4) if self.semantic_score is not None else None
            ),
            "semantic_intent": self.semantic_intent,
            "semantic_source": self.semantic_source,
            "semantic_tags": list(self.semantic_tags),
            "matched_semantics": list(self.matched_semantics),
            "tracks": [track.to_dict() for track in self.tracks],
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True)
class MusicDiscoveryResult:
    status: str
    mode: str
    policy: str
    generated_at: datetime
    clusters: tuple[DiscoveryArtistCluster, ...]
    source: str
    taste_available: bool
    shadow: bool = True
    actuation_allowed: bool = False
    source_cache_hit: bool = False
    note: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "mode": self.mode,
            "policy": self.policy,
            "generated_at": self.generated_at.isoformat(),
            "shadow": self.shadow,
            "actuation_allowed": self.actuation_allowed,
            "source": self.source,
            "taste_available": self.taste_available,
            "source_cache_hit": self.source_cache_hit,
            "note": self.note,
            "clusters": [cluster.to_dict() for cluster in self.clusters],
        }


@dataclass(frozen=True)
class _TasteCandidate:
    media_type: str
    title: str
    metadata: dict[str, Any]
    provider: str | None = None
    provider_id: str | None = None


def _empty_match() -> CandidateTasteMatch:
    return CandidateTasteMatch(
        classification="exploratory",
        familiarity=0.0,
        preference=0.0,
        artist_depth=0,
        positive_weight=0.0,
        negative_weight=0.0,
        sources=(),
    )


def _qualified_track_taste(
    raw_track: Any, *, artist_name: str, mode: str, snapshot: Any,
) -> Optional[CandidateTasteMatch]:
    """Shared catalog preconditions and taste gate before a song uses quota."""
    if not isinstance(raw_track, dict):
        return None
    track_name = str(raw_track.get("track_name") or "").strip()
    if (
        not track_name
        or not str(raw_track.get("provider_id") or "").strip()
        or not str(raw_track.get("provider") or "").strip()
        or not bool(raw_track.get("catalog_verified", True))
    ):
        return None
    match = _empty_match()
    if snapshot is not None:
        match = snapshot.classify_candidate(
            _TasteCandidate(
                media_type="track", title=track_name,
                metadata={"artist_name": artist_name, "track_name": track_name},
                provider=raw_track.get("provider"),
                provider_id=raw_track.get("provider_id"),
            ),
            mode=mode,
        )
    return None if match.classification == "rejected" else match


def _recent_text_key(value: str) -> str:
    # Match phrases in display text and URL slugs, including escaped URLs.
    return re.sub(r"[\W_]+", " ", unquote_plus(value).casefold()).strip()


class MusicDiscoveryService:
    """Ranks external discovery candidates using canonical HomeHub taste evidence."""

    def __init__(
        self,
        *,
        source: MusicDiscoverySource,
        taste_provider: MusicTasteProvider,
        semantic_analyzer: Optional[MusicSemanticAnalyzer] = None,
        intent_resolver: Optional[DeterministicSemanticIntentResolver] = None,
        playable_catalog: Optional[MusicCatalog] = None,
        recent_seed_only: bool = False,
    ) -> None:
        self._source = source
        self._taste_provider = taste_provider
        self._semantic_analyzer = semantic_analyzer
        self._intent_resolver = intent_resolver or DeterministicSemanticIntentResolver()
        self._playable_catalog = playable_catalog
        self._recent_seed_only = recent_seed_only
        self._source_cache: dict[
            tuple[str, int, int, Optional[str]], tuple[datetime, list[dict]]
        ] = {}

    @property
    def enabled(self) -> bool:
        return bool(getattr(self._source, "enabled", False))

    def status(self) -> dict[str, Any]:
        return {
            "shadow": True,
            "actuation_allowed": False,
            "source_enabled": self.enabled,
            "source": type(self._source).__name__,
            "policies": list(DISCOVERY_POLICIES),
            "source_cache_entries": len(self._source_cache),
            "semantic_enabled": bool(
                self._semantic_analyzer is not None
                and getattr(self._semantic_analyzer, "enabled", False)
            ),
            "semantic_analyzer": (
                type(self._semantic_analyzer).__name__
                if self._semantic_analyzer is not None else None
            ),
            "playable_catalog_enabled": self._playable_catalog is not None,
        }

    async def preview(
        self,
        mode: str,
        *,
        policy: str = "gentle",
        count: int = 6,
        tracks_per_artist: int = 3,
        intent: Optional[str] = None,
        explicit_user_intent: bool = False,
        game_quiet: bool | None = None,
        game_pool: bool = False,
        recent_listening: RecentListeningSeedAdapter | None = None,
        approval_service: MusicApprovalService | None = None,
    ) -> MusicDiscoveryResult:
        if policy not in DISCOVERY_POLICIES:
            raise ValueError(f"unsupported discovery policy: {policy}")
        now = datetime.now(timezone.utc)
        source_name = type(self._source).__name__
        semantic_intent = self._intent_resolver.resolve(mode=mode, request=intent)
        if not self.enabled:
            return MusicDiscoveryResult(
                status="source_unavailable",
                mode=mode,
                policy=policy,
                generated_at=now,
                clusters=(),
                source=source_name,
                taste_available=False,
                note="discovery source is not configured",
            )

        # Only a deliberate calm-mood request uses mood-tag retrieval.
        # Inferred live context and mixed/negated intents remain mode-based.
        explicit_relax = (
            explicit_user_intent
            and bool(intent and intent.strip())
            and semantic_intent.key == "relax"
        )
        game_preview = mode == "gaming" and game_quiet is not None
        cache_key = (
            mode, count, tracks_per_artist,
            "explicit_relax" if explicit_relax else None,
        )
        source_cache_hit = False
        raw: list[dict]
        cached = self._source_cache.get(cache_key)
        if self._recent_seed_only:
            raw = []
        elif game_pool:
            if not game_preview or intent not in ("league", "rust", "valheim"):
                raise ValueError("game source requires a specific Gaming context")
            raw = await asyncio.wait_for(
                self._source.discover_game_candidates(
                    intent, count=count, tracks_per_artist=tracks_per_artist,
                ),
                timeout=EXPLICIT_RELAX_SOURCE_TIMEOUT_SECONDS,
            )
        elif cached is not None and now - cached[0] <= DISCOVERY_SOURCE_CACHE_TTL:
            raw = list(cached[1])
            source_cache_hit = True
        else:
            query_count = (
                min(6, max(1, count))
                if explicit_relax
                else min(12, max(count + 3, count))
            )
            mood_source = getattr(self._source, "discover_mood_candidates", None)
            if explicit_relax and callable(mood_source):
                try:
                    raw = await asyncio.wait_for(
                        mood_source(
                            "relax",
                            count=query_count,
                            tracks_per_artist=tracks_per_artist,
                        ),
                        timeout=EXPLICIT_RELAX_SOURCE_TIMEOUT_SECONDS,
                    )
                except TimeoutError:
                    raw = []
            else:
                raw = await self._source.discover_artist_candidates(
                    mode,
                    count=query_count,
                    tracks_per_artist=tracks_per_artist,
                )
            if raw:
                self._source_cache[cache_key] = (now, list(raw))
        seeded_source = (
            getattr(self._source, "discover_recent_seed_candidates", None)
            if recent_listening is not None else None
        )
        use_recent_listening = (
            not game_preview and recent_listening is not None and approval_service is not None
            and callable(seeded_source) and not (intent and intent.strip())
        )
        if not raw and not use_recent_listening:
            return MusicDiscoveryResult(
                status="no_candidates",
                mode=mode,
                policy=policy,
                generated_at=now,
                clusters=(),
                source=source_name,
                taste_available=False,
                source_cache_hit=source_cache_hit,
            )

        snapshot = None
        taste_note = None
        if raw or self._recent_seed_only:
            try:
                snapshot = await self._taste_provider.snapshot()
            except Exception as exc:
                if self._recent_seed_only:
                    raise
                taste_note = f"taste snapshot unavailable: {type(exc).__name__}"

        clusters: list[DiscoveryArtistCluster] = []
        # Retrieval has its own 14s cap; share a further 10s/36-call budget
        # across all track checks, including cache hits and failed lookups.
        track_deadline = (
            asyncio.get_running_loop().time() + EXPLICIT_RELAX_TRACK_WINDOW_SECONDS
        )
        track_budget = EXPLICIT_RELAX_TRACK_BUDGET
        for candidate in raw:
            track_semantics = None
            if explicit_relax or game_preview:
                method = "analyze_game_track" if game_preview else "analyze_track_calm"
                qualify = getattr(self._semantic_analyzer, method, None)
                if not callable(qualify):
                    continue
                qualified = []
                for track in (candidate.get("tracks") or [])[:12]:
                    if _qualified_track_taste(
                        track, artist_name=str(candidate.get("artist_name") or "").strip(),
                        mode=mode, snapshot=snapshot,
                    ) is None:
                        continue
                    remaining = track_deadline - asyncio.get_running_loop().time()
                    if track_budget <= 0 or remaining <= 0:
                        break
                    track_budget -= 1
                    options = {}
                    if game_preview:
                        options = {
                            "game": intent, "quiet": game_quiet,
                            "album_name": str(track.get("album_name") or ""),
                        }
                    try:
                        match = await asyncio.wait_for(
                            qualify(
                                artist_name=candidate.get("artist_name", ""),
                                track_name=str(track["track_name"]).strip(),
                                **options,
                            ),
                            timeout=min(EXPLICIT_RELAX_SEMANTIC_TIMEOUT_SECONDS, remaining),
                        )
                    except Exception:
                        continue
                    if match.available:
                        qualified.append((track, match))
                    if len(qualified) >= max(1, min(12, tracks_per_artist)):
                        break
                if not qualified:
                    continue
                if game_preview:
                    qualified.sort(key=lambda pair: -pair[1].score)
                track_semantics = qualified[0][1]
                candidate = {**candidate, "tracks": [track for track, _ in qualified]}
            cluster = await self._build_cluster(
                candidate,
                mode=mode,
                policy=policy,
                snapshot=snapshot,
                semantic_intent=semantic_intent,
                track_semantics=track_semantics,
                explicit_intent=(
                    explicit_user_intent and bool(intent and intent.strip())
                ),
            )
            # A deliberate request for calm must not fall back to a high
            # adjacency score when tags are missing or don't match the mood.
            if (
                cluster is not None
                and explicit_relax
                and (
                    cluster.semantic_score is None
                    or not {"calm", "chill", "ambient"}.intersection(
                        cluster.matched_semantics
                    )
                    or cluster.semantic_score < 0.10
                )
            ):
                continue
            if cluster is not None:
                clusters.append(cluster)
        if use_recent_listening and (snapshot is not None or not raw):
            try:
                async with asyncio.timeout(SEED_USE_SECONDS) as deadline:
                    supplemental = await self._recent_listening_clusters(
                        mode, policy=policy, tracks_per_artist=tracks_per_artist,
                        semantic_intent=semantic_intent, snapshot=snapshot, baseline=raw,
                        recent_listening=recent_listening, approval_service=approval_service,
                        retrieve=seeded_source,
                    )
                    if not deadline.expired():
                        clusters.extend(supplemental)
            except Exception:
                # Supplemental retrieval is optional and its exceptions may
                # contain private provider data.
                pass
        clusters.sort(key=lambda item: (-item.score, item.artist_name.casefold()))
        clusters = clusters[: max(1, count)]
        return MusicDiscoveryResult(
            status="shadow_ready" if clusters else "no_candidates",
            mode=mode,
            policy=policy,
            generated_at=now,
            clusters=tuple(clusters),
            source=source_name,
            taste_available=snapshot is not None or (not raw and bool(clusters)),
            source_cache_hit=source_cache_hit,
            note=taste_note if raw else None,
        )

    async def _recent_listening_clusters(
        self, mode: str, *, policy: str, tracks_per_artist: int,
        semantic_intent: SemanticIntent, snapshot: MusicTasteSnapshot | None, baseline: list[dict],
        recent_listening: RecentListeningSeedAdapter, approval_service: MusicApprovalService,
        retrieve: RecentSeedDiscoverySource,
    ) -> list[DiscoveryArtistCluster]:
        assertions = await recent_listening.collect(mode)
        if not assertions or not recent_listening.active(mode):
            return []
        if snapshot is None:
            snapshot = await self._taste_provider.snapshot()
        if snapshot is None or not recent_listening.active(mode):
            return []
        seeds = {}
        for row in assertions:
            artist_key = _key(row.artist)
            artist = _TasteCandidate("artist", row.artist, {"artist_name": row.artist})
            track = _TasteCandidate("track", row.title, {"artist_name": row.artist})
            track_evidence = snapshot.tracks.get(_track_key(row.title, row.artist))
            if (artist_key in seeds
                    or snapshot.classify_candidate(artist, mode=mode).classification == "rejected"
                    or (track_evidence is not None and
                        snapshot.classify_candidate(track, mode=mode).classification == "rejected")):
                continue
            seeds[artist_key] = row
            if len(seeds) == MAX_SEED_ARTISTS:
                break
        if not seeds:
            return []

        oldest = min(row.second for row in seeds.values())

        def still_authorized() -> bool:
            return recent_listening.active(mode, oldest_second=oldest)

        excluded = {_key(row.artist) for row in assertions}
        excluded.update(_key(row["artist_name"]) for row in baseline if row.get("artist_name"))
        private_phrases = set()
        private_symbols = set()
        for row in assertions:
            for value in (row.artist, row.title):
                phrase = _recent_text_key(value)
                if phrase:
                    private_phrases.add(phrase)
                else:
                    # Punctuation and symbol-only titles still constitute
                    # private listening text; normalization must not erase them.
                    private_symbols.add(value.strip().casefold())
                    decoded = unquote_plus(value).strip().casefold()
                    if decoded:
                        private_symbols.add(decoded)

        def echoes_assertion(value: str) -> bool:
            normalized = f" {_recent_text_key(value)} "
            literal = value.casefold()
            decoded = unquote_plus(value).casefold()
            return (
                any(f" {phrase} " in normalized for phrase in private_phrases)
                or any(symbol in literal or symbol in decoded for symbol in private_symbols)
            )

        def permits_catalog_artist(value: str) -> bool:
            return (type(value) is str and bool(_recent_text_key(value))
                    and not echoes_assertion(value))

        candidates = await retrieve(
            mode, tuple(row.artist for row in seeds.values()), excluded_artists=excluded,
            tracks_per_artist=tracks_per_artist, still_authorized=still_authorized,
            permits_catalog_artist=permits_catalog_artist,
        )
        if not candidates or not still_authorized():
            return []

        qualified = []
        for candidate in candidates:
            artist_name = candidate["artist_name"]
            if not permits_catalog_artist(artist_name) or _key(artist_name) in excluded:
                continue
            tracks = []
            for track in candidate["tracks"]:
                provider_id = track.get("provider_id")
                if (track.get("provider") != "itunes_search" or type(provider_id) is not str
                        or not seeded_itunes_id(provider_id)):
                    continue
                if any(
                    value is not None and (type(value) is not str or echoes_assertion(value))
                    for value in (
                        track.get("track_name"), track.get("album_name"),
                        track.get("album_external_url"), track.get("preview_url"),
                        track.get("artwork_url"), track.get("external_url"),
                        track.get("playback_reference"),
                    )
                ):
                    continue
                if _qualified_track_taste(
                    track, artist_name=artist_name, mode=mode, snapshot=snapshot,
                ) is not None:
                    tracks.append(track)
            if tracks:
                qualified.append({
                    **candidate, "tracks": tracks, "seed_artist": "recent listening",
                    "source": RECENT_LISTENING_DISCOVERY_SOURCE,
                })
        if not qualified or not still_authorized():
            return []
        identities = [
            VerifiedMusicCandidate(
                track["provider"], track["provider_id"], "track", track["track_name"],
                "", RECENT_LISTENING_DISCOVERY_SOURCE,
            )
            for candidate in qualified for track in candidate["tracks"]
        ]
        actions = await approval_service.latest_actions(identities)
        clusters = []
        for candidate in qualified:
            if not still_authorized():
                return []
            tracks = [
                track for track in candidate["tracks"]
                if actions.get((track["provider"], track["provider_id"])) in (None, "approve")
            ]
            if not tracks:
                continue
            cluster = await self._build_cluster(
                {**candidate, "tracks": tracks}, mode=mode, policy=policy, snapshot=snapshot,
                semantic_intent=semantic_intent,
            )
            if cluster is not None:
                clusters.append(cluster)
        return clusters if still_authorized() else []

    async def _build_cluster(
        self,
        candidate: dict[str, Any],
        *,
        mode: str,
        policy: str,
        snapshot: Any,
        semantic_intent: SemanticIntent,
        explicit_intent: bool = False,
        track_semantics: Optional[SemanticMusicMatch] = None,
    ) -> Optional[DiscoveryArtistCluster]:
        artist_name = str(candidate.get("artist_name") or "").strip()
        seed_artist = str(candidate.get("seed_artist") or "").strip()
        source = str(candidate.get("source") or "unknown").strip() or "unknown"
        if not artist_name or not seed_artist:
            return None
        try:
            source_match = max(0.0, min(1.0, float(candidate.get("source_match", 0.0))))
        except (TypeError, ValueError):
            source_match = 0.0

        artist_match = _empty_match()
        if snapshot is not None:
            artist_match = snapshot.classify_candidate(
                _TasteCandidate(
                    media_type="artist",
                    title=artist_name,
                    metadata={"artist_name": artist_name},
                ),
                mode=mode,
            )
            if artist_match.classification == "rejected":
                return None

        tracks: list[DiscoveryTrack] = []
        exploratory_count = 0
        track_preferences: list[float] = []
        raw_tracks = [
            item for item in (candidate.get("tracks") or []) if isinstance(item, dict)
        ]
        playable_tracks = {}
        if self._playable_catalog is not None and raw_tracks:
            try:
                playable_tracks = await self._playable_catalog.resolve_tracks(
                    artist_name, raw_tracks,
                )
            except Exception:
                playable_tracks = {}

        for raw_track in raw_tracks:
            track_name = str(raw_track.get("track_name") or "").strip()
            provider_id = str(raw_track.get("provider_id") or "").strip()
            provider = str(raw_track.get("provider") or "").strip()
            catalog_verified = bool(raw_track.get("catalog_verified", True))
            track_match = _qualified_track_taste(
                raw_track, artist_name=artist_name, mode=mode, snapshot=snapshot,
            )
            if track_match is None:
                continue
            resolved_playable = playable_tracks.get((provider, provider_id))
            if resolved_playable is not None and resolved_playable.playback_capable:
                provider = resolved_playable.provider
                provider_id = resolved_playable.provider_id
                catalog_verified = resolved_playable.catalog_verified
                playback_capability = resolved_playable.playback_capability
                playback_adapter = resolved_playable.playback_adapter
                playback_reference = resolved_playable.playback_reference
                playback_reason = "provider_exact_match"
            else:
                playback_capability = str(
                    raw_track.get("playback_capability") or "metadata_only"
                ).strip()
                playback_adapter = raw_track.get("playback_adapter")
                playback_reference = raw_track.get("playback_reference")
                # Only the catalog resolver may attest an exact playable match.
                playback_reason = "no_exact_playable_provider_match"
            if track_match.classification == "exploratory":
                exploratory_count += 1
            track_preferences.append(track_match.preference)
            tracks.append(DiscoveryTrack(
                provider=provider,
                provider_id=provider_id,
                catalog_verified=catalog_verified,
                playback_capability=playback_capability,
                playback_adapter=(str(playback_adapter) if playback_adapter else None),
                playback_reference=(str(playback_reference) if playback_reference else None),
                playback_reason=playback_reason,
                artist_name=artist_name,
                track_name=track_name,
                album_name=raw_track.get("album_name"),
                album_provider_id=raw_track.get("album_provider_id"),
                album_external_url=raw_track.get("album_external_url"),
                preview_url=raw_track.get("preview_url"),
                artwork_url=raw_track.get("artwork_url"),
                external_url=raw_track.get("external_url"),
                taste_classification=track_match.classification,
                taste_preference=track_match.baseline_preference,
                taste_sources=track_match.baseline_sources,
            ))
        if not tracks:
            return None

        novelty_ratio = exploratory_count / len(tracks)
        semantic_match = track_semantics or SemanticMusicMatch(available=False)
        analyzer = self._semantic_analyzer
        if (source != RECENT_LISTENING_DISCOVERY_SOURCE and track_semantics is None
                and analyzer is not None and getattr(analyzer, "enabled", False)):
            try:
                semantic_coro = analyzer.analyze(
                    artist_name=artist_name,
                    track_name=tracks[0].track_name if tracks else None,
                    intent=semantic_intent,
                )
                semantic_match = (
                    await asyncio.wait_for(
                        semantic_coro,
                        timeout=EXPLICIT_RELAX_SEMANTIC_TIMEOUT_SECONDS,
                    )
                    if explicit_intent and semantic_intent.key == "relax"
                    else await semantic_coro
                )
            except Exception:
                semantic_match = SemanticMusicMatch(available=False)

        def cluster_score(avg_track_preference: float) -> float:
            score = 0.68 * source_match
            score += 0.14 * artist_match.preference
            score += 0.08 * avg_track_preference
            score += min(0.06, 0.015 * artist_match.artist_depth)
            if policy == "gentle":
                score += 0.06 * (1.0 - novelty_ratio)
            else:
                score += 0.08 * novelty_ratio
            score = max(0.0, min(1.0, score))
            if semantic_match.available:
                # Deliberate calm requests give semantic fit more weight than adjacency.
                semantic_weight = (
                    EXPLICIT_RELAX_SEMANTIC_WEIGHT
                    if explicit_intent and semantic_intent.key == "relax"
                    else 0.15
                )
                score = (1.0 - semantic_weight) * score + semantic_weight * semantic_match.score
            return max(0.0, min(1.0, score))

        source_reason = (
            f"Last.fm mood-tag candidate: {seed_artist.removeprefix('tag:').strip()}"
            if source == "lastfm_mood_tag+itunes_search"
            else f"Last.fm adjacency to {seed_artist} ({source_match:.2f})"
        )
        if source == RECENT_LISTENING_DISCOVERY_SOURCE:
            source_reason = "Artist adjacency from recent listening"
        reasons = [
            source_reason,
            f"{exploratory_count}/{len(tracks)} tracks new-to-HomeHub",
        ]
        if snapshot is not None:
            reasons.append(
                f"artist taste {artist_match.classification} ({artist_match.preference:+.2f})"
            )
            if artist_match.artist_depth:
                reasons.append(f"artist depth {artist_match.artist_depth}")
            explicit_actions = sorted({
                source.split(":", 2)[1]
                for source in artist_match.sources
                if source.startswith("explicit_feedback:") and ":" in source
            })
            if explicit_actions:
                labels = {
                    "fits_me": "Fits me",
                    "interesting": "Interesting",
                    "not_for_me": "Not for me",
                }
                reasons.append(
                    "explicit feedback: "
                    + ", ".join(labels.get(action, action) for action in explicit_actions)
                )
        if semantic_match.available:
            matched = ", ".join(semantic_match.matched_concepts) or "none"
            reasons.append(
                f"semantic {semantic_intent.key} match {semantic_match.score:.2f} "
                f"({matched})"
            )
        if policy == "explore":
            reasons.append("explicit exploration policy favors novel tracks")
        else:
            reasons.append("gentle policy favors established evidence when available")

        return DiscoveryArtistCluster(
            artist_name=artist_name,
            seed_artist=seed_artist,
            source=source,
            source_match=source_match,
            score=cluster_score(sum(track_preferences) / len(tracks)),
            artist_classification=artist_match.classification,
            artist_preference=artist_match.preference,
            artist_depth=artist_match.artist_depth,
            novelty_ratio=novelty_ratio,
            semantic_score=semantic_match.score if semantic_match.available else None,
            semantic_intent=semantic_intent.key if semantic_match.available else None,
            semantic_source=semantic_match.source if semantic_match.available else None,
            semantic_tags=semantic_match.tags if semantic_match.available else (),
            matched_semantics=(
                semantic_match.matched_concepts if semantic_match.available else ()
            ),
            tracks=tuple(tracks),
            reasons=tuple(reasons),
            _score_without_replay=cluster_score(
                sum(track.taste_preference for track in tracks) / len(tracks)
            ),
        )
