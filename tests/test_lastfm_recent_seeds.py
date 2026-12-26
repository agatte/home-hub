"""Offline fixtures through the listening request, discovery, and catalog path."""
from __future__ import annotations

import asyncio
import io
import json
import logging
import pickle
from copy import deepcopy
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from backend.services import apple_music_lastfm_recent_source as reader
from backend.services import music_discovery as discovery_module
from backend.services import recommendation_service as recommendations
from backend.services.lastfm_recent_seeds import (
    LOOKBACK_SECONDS,
    SEED_USE_SECONDS,
    LastFmNamedRecentSource,
    RecentListeningSeedAdapter,
)
from backend.services.music_discovery import MusicDiscoveryService
from backend.services.music_listening_choices import build_listening_choices
from backend.services.music_requests import MusicRequest, MusicRequestService
from backend.services.music_semantics import LastFmSemanticAnalyzer
from backend.services.playlist_catalog import VerifiedMusicCandidate
from tests.test_apple_music_lastfm_recent_source import KEY, NOW, USER, document
from tests.test_music_discovery import FakeTasteProvider, _artist, _artist_candidate, _snapshot

PRIVATE_ARTIST = "Fictional Private Artist"
PRIVATE_TITLE = "Fictional Private Title"
SECOND_ARTIST = "Second Fictional Artist"


def row(artist=PRIVATE_ARTIST, title=PRIVATE_TITLE, second=NOW - 5, **extra):
    return {"artist": {"#text": artist}, "name": title, "date": {"uts": str(second)}, **extra}


def encoded(payload):
    return json.dumps(payload).encode()


class OwnerFixture:
    def __init__(self, source, *, allowed=True):
        self.source = source
        self.allowed = allowed

    def permits_recent_listening(self, source, mode):
        return self.allowed and source is self.source and mode == "gaming"


@pytest.mark.asyncio
async def test_named_source_bounds_exact_dedup_and_partial_coverage():
    seen = []
    payload = document(
        row(second=NOW - 50), row(), row(PRIVATE_ARTIST.lower()),
        row(SECOND_ARTIST), row(title="Another track"), row(title=""),
        row(artist=""), row(title="x" * 201), row(artist="a|b"),
        row(second=NOW + 1), row(second=NOW - LOOKBACK_SECONDS - 1),
        row(second="tomorrow"), row(**{"@attr": {"nowplaying": "true"}}),
        row(**{"@attr": {"nowplaying": True}}), row(artist="a\nb"), None,
        total="99999999",
    )

    def fetch(request):
        parsed = urlsplit(request.full_url)
        assert (parsed.scheme, parsed.netloc, parsed.path) == (
            "https", "ws.audioscrobbler.com", "/2.0/",
        )
        seen.append(parse_qs(parsed.query))
        return encoded(payload)

    source = LastFmNamedRecentSource(USER, KEY, fetch_bytes=fetch, limit=20)
    adapter = RecentListeningSeedAdapter(source, OwnerFixture(source), clock=lambda: NOW)
    assertions = await adapter.collect("gaming")
    assert [(r.artist, r.title, r.second) for r in assertions] == [
        (PRIVATE_ARTIST, PRIVATE_TITLE, NOW - 5),
        (SECOND_ARTIST, PRIVATE_TITLE, NOW - 5),
        (PRIVATE_ARTIST, "Another track", NOW - 5),
        (PRIVATE_ARTIST, PRIVATE_TITLE, NOW - 50),
    ]
    assert await adapter.collect("gaming") == ()
    assert seen == [{
        "method": ["user.getrecenttracks"], "user": [USER], "api_key": [KEY],
        "format": ["json"], "limit": ["20"], "page": ["1"],
    }]
    for value in (source, adapter, assertions):
        assert all(private not in repr(value) for private in (KEY, USER, PRIVATE_ARTIST, PRIVATE_TITLE))
    for value in (source, adapter):
        with pytest.raises(reader.LastFmRecentUnavailable):
            pickle.dumps(value)


@pytest.mark.parametrize("payload", [
    encoded(document(row(), row())),
    encoded(document(row(), user="other_user")),
    encoded(document(row(**{"@attr": {"nowplaying": "true"}}),
                     row(**{"@attr": {"nowplaying": "true"}}))),
    b" " * (reader.MAX_RESPONSE_BYTES + 1),
    b"not JSON",
    encoded({"recenttracks": {"@attr": {"user": USER, "page": "2"}, "track": [row()]}}),
], ids=["row-limit", "account-mismatch", "two-now-playing", "byte-limit", "invalid-json", "wrong-page"])
def test_named_source_refuses_bad_pages_with_fixed_diagnostics(payload):
    source = LastFmNamedRecentSource(USER, KEY, limit=1, fetch_bytes=lambda req: payload)
    with pytest.raises(reader.LastFmRecentUnavailable) as failure:
        source._read(now_seconds=NOW)
    assert str(failure.value) == "Last.fm recent summary unavailable"
    assert failure.value.__context__ is None


@pytest.mark.parametrize("account", [12, 12.0, True, ["12"], {"text": "12"}, None, " 12", "１２"])
def test_named_source_requires_string_account_match(account):
    source = LastFmNamedRecentSource(
        "12", KEY, fetch_bytes=lambda req: encoded(document(row(), user=account)),
    )
    with pytest.raises(reader.LastFmRecentUnavailable):
        source._read(now_seconds=NOW)


def test_named_source_only_folds_valid_account_spellings():
    source = LastFmNamedRecentSource(
        USER, KEY, fetch_bytes=lambda req: encoded(document(row(), user=USER.upper())),
    )
    assert len(source._read(now_seconds=NOW)) == 1
    source = LastFmNamedRecentSource(
        USER, KEY, fetch_bytes=lambda req: encoded(document(row(), user="ſ" + USER[1:])),
    )
    with pytest.raises(reader.LastFmRecentUnavailable):
        source._read(now_seconds=NOW)


@pytest.fixture
def pipeline(monkeypatch):
    private_queries = []
    catalog_queries = []
    profile = SimpleNamespace(top_artists=[{"name": "Library Artist"}, {"name": PRIVATE_ARTIST}])
    feedback = [
        SimpleNamespace(
            action="not_for_me", provider="itunes_search", artist_name=artist,
            target_kind=kind, target_track_name=track,
        )
        for artist, kind, track in [
            ("Rejected Candidate", "artist", ""),
            ("Seeded Candidate", "track", "Rejected Song"),
            ("Rejected Seed", "artist", ""),
            ("Wrong Artist", "track", PRIVATE_TITLE),
        ]
    ]
    snapshot = _snapshot(artists=[_artist(PRIVATE_ARTIST, play_count=16)], feedback=feedback)

    class Catalog:
        async def search(self, intent, *, limit):
            return []

    class Approvals:
        async def latest_actions(self, candidates):
            return {
                (track.provider, track.provider_id): "revoke"
                for track in candidates if track.provider_id == "23"
            }

    async def load_profile(self):
        return profile

    async def baseline_similar(self, name, *, persist_cache):
        assert name == "Library Artist" and not persist_cache
        return [{"name": "Baseline Candidate", "match": 0.6}]

    def public_catalog(request):
        artist = request.url.params["term"]
        catalog_queries.append(artist)
        items = {
            "Baseline Candidate": [(11, "Library Neighbor")],
            "Seeded Candidate": [(21, "Qualified Song"), (22, "Rejected Song"), (23, "Revoked Song")],
            "Rejected Candidate": [(31, "Another Song")],
        }[artist]
        # The title can be identical. The wrong artist must never enter the result.
        results = [{"artistName": "Wrong Artist", "trackName": items[0][1], "trackId": 99}]
        results.extend({
            "artistName": artist, "trackName": title, "trackId": identity,
            "collectionId": identity + 100, "collectionName": f"Album {identity}",
            "collectionViewUrl": f"https://music.apple.com/us/album/id{identity + 100}?i={identity}",
        } for identity, title in items)
        return httpx.Response(200, json={"results": results})

    def private_adjacency(request, *, still_authorized):
        assert still_authorized()
        params = parse_qs(urlsplit(request.full_url).query)
        assert params["method"] == ["artist.getsimilar"]
        name, = params["artist"]
        private_queries.append(name)
        return encoded({"similarartists": {"artist": [
            {"name": "Baseline Candidate", "match": 1},
            {"name": "Seeded Candidate", "match": 0.95},
            {"name": "Rejected Candidate", "match": 0.93},
            {"name": PRIVATE_ARTIST, "match": 0.99},
            {"name": PRIVATE_TITLE, "match": 0.99},
            {"name": "Live " + PRIVATE_TITLE, "match": 0.98},
        ]}})

    monkeypatch.setattr(recommendations.RecommendationService, "_load_profile", load_profile)
    monkeypatch.setattr(recommendations.RecommendationService, "_get_similar_artists", baseline_similar)
    monkeypatch.setattr(recommendations.RecommendationService, "_get_seed_artists",
                        lambda self, profile, mode: ["Library Artist"])
    monkeypatch.setattr(reader, "_read_https", private_adjacency)
    return SimpleNamespace(
        private_queries=private_queries, catalog_queries=catalog_queries, profile=profile,
        snapshot=snapshot, catalog=Catalog(), approvals=Approvals(), transport=public_catalog,
    )


@pytest.fixture
def listening(pipeline, monkeypatch, provider_delays):
    from contextlib import asynccontextmanager

    def seeded_catalog(request, *, still_authorized):
        assert still_authorized()
        url = urlsplit(request.full_url)
        assert (url.scheme, url.netloc, url.path) == ("https", "itunes.apple.com", "/search")
        assert set(parse_qs(url.query)) == {"term", "media", "entity", "limit"}
        return pipeline.transport(httpx.Request("GET", request.full_url)).content

    monkeypatch.setattr(recommendations, "_read_https", seeded_catalog)

    @asynccontextmanager
    async def open_services(*, with_analyzer=False):
        source = recommendations.RecommendationService(lastfm_api_key=KEY)
        await source._http.aclose()
        source._http = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: pipeline.transport(request),
        ))
        taste = FakeTasteProvider(pipeline.snapshot)
        discovery = MusicDiscoveryService(
            source=source, taste_provider=taste,
            semantic_analyzer=LastFmSemanticAnalyzer(source) if with_analyzer else None,
        )
        service = MusicRequestService(
            app_state=SimpleNamespace(), catalog=pipeline.catalog, taste_provider=taste,
            discovery=discovery, approval_service=pipeline.approvals,
        )
        try:
            yield service, discovery
        finally:
            await source.close()

    return open_services


REQUEST = MusicRequest(listening=True, mode="gaming")


@pytest.mark.asyncio
async def test_listening_cards_rank_verified_seeded_candidates_without_taste_or_cache_writes(
    listening, pipeline, caplog,
):
    def fetch(req):
        return encoded(document(
            row("Rejected Seed", second=NOW), row(), row(second=NOW - 6),
            row(title="Another Title"), row(SECOND_ARTIST, second=NOW - 10),
            row("Third Artist", second=NOW - 20), total="987654321",
        ))

    source = LastFmNamedRecentSource(USER, KEY, fetch_bytes=fetch)
    grant = RecentListeningSeedAdapter(source, OwnerFixture(source), clock=lambda: NOW)
    before = deepcopy(pipeline.snapshot)
    profile_before = deepcopy(pipeline.profile)
    with caplog.at_level(logging.INFO):
        async with listening() as (service, discovery):
            base = await service.preview(REQUEST, count=4)
            enriched = await service.preview(REQUEST, count=4, recent_listening=grant)
            reused = await service.preview(REQUEST, count=4, recent_listening=grant)
            assert discovery.status()["source_cache_entries"] == 1

    assert pipeline.private_queries == [PRIVATE_ARTIST, SECOND_ARTIST]
    assert pipeline.catalog_queries == ["Baseline Candidate", "Seeded Candidate", "Rejected Candidate"]
    baseline, = base.discovery.clusters
    seeded, unchanged = enriched.discovery.clusters
    assert unchanged == baseline
    assert reused.discovery.clusters == base.discovery.clusters
    assert seeded.artist_name == "Seeded Candidate" and seeded.score > baseline.score
    canonical = before.classify_candidate(VerifiedMusicCandidate(
        "", "", "artist", "Seeded Candidate", "", "",
        metadata={"artist_name": "Seeded Candidate"},
    ), mode="gaming")
    assert seeded.artist_depth == canonical.artist_depth
    assert seeded.artist_preference == canonical.preference
    track, = seeded.tracks
    assert (track.track_name, track.provider_id, track.taste_classification) == (
        "Qualified Song", "21", "exploratory",
    )
    assert track.catalog_verified and track.playback_capability == "metadata_only"
    payload = enriched.to_dict()
    choices = build_listening_choices(payload, limit=4)["choices"]
    assert [choice["id"] for choice in choices] == ["itunes_album:121", "itunes_album:111"]
    for private in (USER, KEY, PRIVATE_ARTIST, PRIVATE_TITLE, SECOND_ARTIST, str(NOW - 5)):
        assert private not in repr(payload)
        assert private not in caplog.text
    assert "Baseline+Candidate" in caplog.text
    assert "Seeded+Candidate" not in caplog.text
    assert "Rejected+Candidate" not in caplog.text
    assert pipeline.snapshot == before
    assert pipeline.profile == profile_before


@pytest.mark.asyncio
@pytest.mark.parametrize("condition", [
    "denied", "wrong_source", "transport_failed", "stale", "empty", "expired",
    "withdrawn", "withdrawn_during_catalog", "age_boundary", "explicit_mood", "non_listening",
    "approval_failed",
])
async def test_unusable_or_withdrawn_seeds_return_baseline(condition, listening, pipeline):
    now = NOW
    reads = []

    def fetch(req):
        nonlocal now
        reads.append(True)
        if condition == "transport_failed":
            raise RuntimeError(req.full_url + PRIVATE_TITLE)
        if condition == "expired":
            now += SEED_USE_SECONDS
        if condition == "withdrawn":
            authority.allowed = False
        if condition == "empty":
            return encoded(document())
        second = {
            "stale": NOW - LOOKBACK_SECONDS - 1, "age_boundary": NOW - LOOKBACK_SECONDS,
        }.get(condition, NOW - 5)
        return encoded(document(row(second=second)))

    source = LastFmNamedRecentSource(USER, KEY, fetch_bytes=fetch)
    authority = OwnerFixture(
        None if condition == "wrong_source" else source, allowed=condition != "denied",
    )
    adapter = RecentListeningSeedAdapter(source, authority, clock=lambda: now)
    request = {
        "explicit_mood": MusicRequest(listening=True, mode="gaming", semantic_request="energetic"),
        "non_listening": MusicRequest(listening=False, mode="gaming", kind="discovery"),
    }.get(condition, REQUEST)
    catalog = pipeline.transport

    def maybe_withdraw(request):
        nonlocal now
        if request.url.params["term"] == "Seeded Candidate":
            if condition == "withdrawn_during_catalog":
                authority.allowed = False
            if condition == "age_boundary":
                now += 1
        return catalog(request)

    pipeline.transport = maybe_withdraw
    if condition == "approval_failed":
        async def unavailable(candidates):
            if candidates:
                raise RuntimeError(PRIVATE_TITLE)
            return {}

        pipeline.approvals.latest_actions = unavailable
    async with listening() as (service, _):
        baseline = await service.preview(request, count=4)
        actual = await service.preview(request, count=4, recent_listening=adapter)
    assert actual.discovery.clusters == baseline.discovery.clusters
    assert len(reads) == int(condition not in {
        "denied", "wrong_source", "explicit_mood", "non_listening",
    })
    assert bool(pipeline.private_queries) == (
        condition in {"withdrawn_during_catalog", "age_boundary", "approval_failed"}
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["revoke", "expire"])
@pytest.mark.parametrize("phase", ["waiting", "in_flight"])
async def test_seeded_itunes_rechecks_after_waiting_and_response(change, phase, listening, pipeline):
    now = NOW
    recent = LastFmNamedRecentSource(USER, KEY, fetch_bytes=lambda req: encoded(document(row())))
    grant = OwnerFixture(recent)
    adapter = RecentListeningSeedAdapter(recent, grant, clock=lambda: now)
    assert await adapter.collect("gaming")

    def withdraw():
        nonlocal now
        if change == "revoke":
            grant.allowed = False
        else:
            now += SEED_USE_SECONDS

    async with listening() as (_, discovery):
        source = discovery._source

        async def search():
            return await source._search_itunes_tracks(
                "Seeded Candidate", still_authorized=lambda: adapter.active("gaming"),
            )

        if phase == "waiting":
            async with source._api_sem:
                pending = asyncio.create_task(search())
                await asyncio.sleep(0)
                assert not pending.done()
                withdraw()
            assert await pending == []
            assert pipeline.catalog_queries == []
        else:
            catalog = pipeline.transport

            def transport(request):
                response = catalog(request)
                if request.url.params["term"] == "Seeded Candidate":
                    withdraw()
                return response

            pipeline.transport = transport
            assert await search() == []
            assert pipeline.catalog_queries == ["Seeded Candidate"]
        assert (await source._search_itunes_tracks("Baseline Candidate"))[0]["provider_id"] == "11"


@pytest.mark.asyncio
@pytest.mark.parametrize("response", ["exception", "oversized"])
async def test_seeded_itunes_transport_bounds_and_redacts_errors(response, monkeypatch, caplog):
    seen = []

    class Oversized(io.BytesIO):
        status = 200

    class Opener:
        def open(self, request, *, timeout):
            seen.append((request.full_url, timeout))
            if response == "exception":
                raise OSError(request.full_url + PRIVATE_TITLE + KEY)
            return Oversized(b" " * (reader.MAX_RESPONSE_BYTES + 1))

    def build(https, redirect):
        assert isinstance(https, reader.HTTPSHandler)
        assert isinstance(redirect, reader._NoRedirects)
        return Opener()

    monkeypatch.setattr(reader, "build_opener", build)
    source = recommendations.RecommendationService(lastfm_api_key=KEY)
    try:
        with caplog.at_level(logging.DEBUG):
            assert await source._search_itunes_tracks(PRIVATE_ARTIST, still_authorized=lambda: True) == []
    finally:
        await source.close()
    assert len(seen) == 1 and seen[0][1] == reader.REQUEST_TIMEOUT_SECONDS
    assert parse_qs(urlsplit(seen[0][0]).query)["term"] == [PRIVATE_ARTIST]
    for private in (seen[0][0], PRIVATE_ARTIST, PRIVATE_TITLE, KEY):
        assert private not in caplog.text


@pytest.mark.asyncio
async def test_seeded_clusters_skip_configured_semantics_and_drop_provider_echoes(
    listening, pipeline, caplog,
):
    tag_queries = []
    catalog = pipeline.transport

    def transport(request):
        if request.url.host == "ws.audioscrobbler.com":
            params = request.url.params
            tag_queries.append((params["method"], params["artist"], params.get("track")))
            tag = "energetic" if params["artist"] == "Baseline Candidate" else PRIVATE_ARTIST
            return httpx.Response(200, json={"toptags": {"tag": [{"name": tag, "count": 100}]}})
        response = catalog(request)
        if request.url.params["term"] != "Seeded Candidate":
            return response
        data = response.json()
        data["results"].insert(0, {
            "artistName": "Seeded Candidate", "trackName": "Catalog echo", "trackId": 90,
            "trackViewUrl": "https://music.apple.com/us/song/fictional-private-title/90",
        })
        return httpx.Response(200, json=data)

    pipeline.transport = transport
    recent = LastFmNamedRecentSource(USER, KEY, fetch_bytes=lambda req: encoded(document(row())))
    adapter = RecentListeningSeedAdapter(recent, OwnerFixture(recent), clock=lambda: NOW)
    async with listening(with_analyzer=True) as (service, discovery):
        baseline = await service.preview(REQUEST, count=4)
        baseline_cache = deepcopy(discovery._source._semantic_tag_cache)
        assert set(baseline_cache) == {("baseline candidate", ""), ("baseline candidate", "library neighbor")}
        assert tag_queries == [
            ("artist.gettoptags", "Baseline Candidate", None),
            ("track.gettoptags", "Baseline Candidate", "Library Neighbor"),
        ]
        caplog.clear()
        with caplog.at_level(logging.DEBUG):
            enriched = await service.preview(REQUEST, count=4, recent_listening=adapter)
        assert discovery._source._semantic_tag_cache == baseline_cache
    assert len(tag_queries) == 2
    seeded, unchanged = enriched.discovery.clusters
    assert unchanged == baseline.discovery.clusters[0]
    assert unchanged.semantic_tags == ("energetic",)
    assert seeded.semantic_score is None and seeded.semantic_tags == ()
    assert [track.provider_id for track in seeded.tracks] == ["21"]
    for private in (PRIVATE_ARTIST, PRIVATE_TITLE, USER, KEY, "Seeded+Candidate"):
        assert private not in caplog.text
        assert private not in repr(enriched.to_dict())


@pytest.mark.asyncio
async def test_explicit_calm_still_abstains_without_track_evidence(listening, pipeline, monkeypatch):
    queries = []

    async def mood_candidates(*args, **kwargs):
        return [_artist_candidate("Unqualified Mood Candidate")]

    def tags(request):
        queries.append(request.url.params["method"])
        return httpx.Response(200, json={"toptags": {"tag": []}})

    pipeline.transport = tags
    recent = LastFmNamedRecentSource(
        USER, KEY, fetch_bytes=lambda req: pytest.fail("mood request read seeds"),
    )
    adapter = RecentListeningSeedAdapter(recent, OwnerFixture(recent), clock=lambda: NOW)
    async with listening(with_analyzer=True) as (_, discovery):
        monkeypatch.setattr(discovery._source, "discover_mood_candidates", mood_candidates)
        baseline = await discovery.preview("gaming", intent="calm", explicit_user_intent=True)
        seeded = await discovery.preview(
            "gaming", intent="calm", explicit_user_intent=True,
            recent_listening=adapter, approval_service=pipeline.approvals,
        )
    assert baseline.status == seeded.status == "no_candidates"
    assert baseline.clusters == seeded.clusters == ()
    assert queries == ["track.gettoptags"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("reverse_seed", "reverse_track"), [(False, True), (True, False), (True, True)])
async def test_seeded_taste_obeys_canonical_reversals_and_exact_revocation(
    reverse_seed, reverse_track, listening, pipeline,
):
    feedback = [SimpleNamespace(
        action="not_for_me", provider="itunes_search", artist_name="Rejected Candidate",
        target_kind="artist", target_track_name="",
    )]
    for artist, title, reverse in [
        (PRIVATE_ARTIST, PRIVATE_TITLE, reverse_seed),
        ("Seeded Candidate", "Qualified Song", reverse_track),
        ("Seeded Candidate", "Rejected Song", False),
    ]:
        actions = ["not_for_me", "fits_me", "fits_me"] if reverse else ["not_for_me"]
        feedback.extend(SimpleNamespace(
            action=action, provider="itunes_search", artist_name=artist,
            target_kind="track", target_track_name=title,
        ) for action in actions)
    pipeline.snapshot = _snapshot(feedback=feedback)
    transport = pipeline.transport

    def duplicate_title(request):
        data = transport(request).json()
        for item in data["results"]:
            if item["trackId"] == 23:
                item["trackName"] = "Qualified Song"
        return httpx.Response(200, json=data)

    pipeline.transport = duplicate_title
    recent = LastFmNamedRecentSource(USER, KEY, fetch_bytes=lambda req: encoded(document(row())))
    adapter = RecentListeningSeedAdapter(recent, OwnerFixture(recent), clock=lambda: NOW)
    async with listening() as (service, _):
        baseline = await service.preview(REQUEST, count=4)
        result = await service.preview(REQUEST, count=4, recent_listening=adapter)
    assert pipeline.private_queries == ([PRIVATE_ARTIST] if reverse_seed else [])
    candidates = [cluster for cluster in result.discovery.clusters if cluster.artist_name == "Seeded Candidate"]
    if reverse_seed and reverse_track:
        seeded, = candidates
        assert [track.provider_id for track in seeded.tracks] == ["21"]
    else:
        assert candidates == []
    assert baseline.discovery.clusters[0] in result.discovery.clusters


@pytest.mark.asyncio
async def test_seeded_provider_ids_are_checked_before_ledger_and_serialization(listening, pipeline):
    catalog = pipeline.transport
    actions = pipeline.approvals.latest_actions
    checked = []

    async def record_actions(candidates):
        checked.extend((item.provider, item.provider_id) for item in candidates)
        return await actions(candidates)

    pipeline.approvals.latest_actions = record_actions

    def malformed_ids(request):
        if request.url.params["term"] == "Baseline Candidate":
            return catalog(request)
        options = [
            True, False, -1, 0, 1.0, 1.25, "not-a-track-id", "１２", "-12", "+12", " 12",
            "12 ", "0", "023", "1e3", "1.0", "9" * 100, 2**63, str(2**63), {}, None,
            21, "23", str(2**63 - 1),
        ] if request.url.params["term"] == "Seeded Candidate" else []
        return httpx.Response(200, json={"results": [
            {"artistName": "Seeded Candidate", "trackName": f"Title {index}",
             "trackId": value, "collectionId": True}
            for index, value in enumerate(options)
        ]})

    pipeline.transport = malformed_ids
    recent = LastFmNamedRecentSource(USER, KEY, fetch_bytes=lambda req: encoded(document(row())))
    adapter = RecentListeningSeedAdapter(recent, OwnerFixture(recent), clock=lambda: NOW)
    async with listening() as (service, _):
        result = await service.preview(REQUEST, count=4, recent_listening=adapter)
    assert checked == [("itunes_search", value) for value in ["21", "23", str(2**63 - 1)]]
    seeded, _ = result.to_dict()["discovery"]["clusters"]
    assert [track["provider_id"] for track in seeded["tracks"]] == ["21", str(2**63 - 1)]
    assert all(track["album_provider_id"] is None for track in seeded["tracks"])


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["denied", "used", "timeout", "allowed"])
async def test_empty_baseline_only_reads_taste_for_permitted_bounded_supplement(
    state, listening, pipeline, monkeypatch,
):
    reads = []
    snapshots = []
    cancelled = asyncio.Event()

    def fetch(req):
        reads.append(True)
        return encoded(document(row()))

    async def empty(*args, **kwargs):
        return []

    async def snapshot():
        snapshots.append(True)
        if state == "timeout":
            try:
                await asyncio.Future()
            finally:
                cancelled.set()
        return pipeline.snapshot

    recent = LastFmNamedRecentSource(USER, KEY, fetch_bytes=fetch)
    adapter = RecentListeningSeedAdapter(
        recent, OwnerFixture(recent, allowed=state != "denied"), clock=lambda: NOW,
    )
    if state == "used":
        assert await adapter.collect("gaming")
        reads.clear()
    if state == "timeout":
        monkeypatch.setattr(discovery_module, "SEED_USE_SECONDS", 0.2)
    async with listening() as (_, discovery):
        monkeypatch.setattr(discovery._source, "discover_artist_candidates", empty)
        monkeypatch.setattr(discovery._taste_provider, "snapshot", snapshot)
        baseline = await discovery.preview("gaming")
        result = await asyncio.wait_for(discovery.preview(
            "gaming", recent_listening=adapter, approval_service=pipeline.approvals,
        ), timeout=2)
        assert not (await discovery.preview(
            "gaming", recent_listening=adapter, approval_service=pipeline.approvals,
        )).clusters
    assert reads == snapshots == ([True] if state in {"timeout", "allowed"} else [])
    assert cancelled.is_set() == (state == "timeout")
    assert pipeline.private_queries == ([PRIVATE_ARTIST] if state == "allowed" else [])
    if state == "allowed":
        assert result.taste_available and result.clusters
    else:
        assert result.status == baseline.status == "no_candidates"
        assert result.clusters == baseline.clusters == ()
        assert result.taste_available is baseline.taste_available is False


@pytest.mark.asyncio
@pytest.mark.parametrize("lane", ["recent", "adjacency", "catalog"])
@pytest.mark.parametrize("change", ["revoke", "expire"])
async def test_named_transport_fences_after_opener_setup(lane, change, monkeypatch):
    """No provider dispatch if setup itself spans permission withdrawal."""
    import threading

    entered = threading.Event()
    release = threading.Event()
    seen = []
    now = NOW
    recent = LastFmNamedRecentSource(USER, KEY)
    owner = OwnerFixture(recent)
    adapter = RecentListeningSeedAdapter(recent, owner, clock=lambda: now)
    # For derivative lanes, model an already-started one-request grant.
    if lane != "recent":
        adapter._started = NOW

    class Opener:
        def open(self, request, *, timeout):
            seen.append(request.full_url)
            raise AssertionError("dispatch after permission withdrawal")

    def build(*args):
        entered.set()
        if not release.wait(5):
            raise AssertionError("test setup not released")
        return Opener()

    monkeypatch.setattr(reader, "build_opener", build)
    source = recommendations.RecommendationService(lastfm_api_key=KEY)
    def allowed():
        return adapter.active("gaming")
    if lane == "recent":
        pending = asyncio.create_task(adapter.collect("gaming"))
    elif lane == "adjacency":
        pending = asyncio.create_task(source._query_recent_seed_similar(PRIVATE_ARTIST, allowed))
    else:
        pending = asyncio.create_task(
            source._search_itunes_tracks("Seeded Candidate", still_authorized=allowed)
        )
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        if change == "revoke":
            owner.allowed = False
        else:
            now += SEED_USE_SECONDS
        release.set()
        assert await pending == {"recent": (), "adjacency": None, "catalog": []}[lane]
        assert seen == []
    finally:
        release.set()
        if not pending.done():
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
        await source.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("private_title", ["...", "+++", "\u266a", "\U0001f319"])
async def test_symbol_only_assertions_never_echo_to_catalog_or_results(
    private_title, listening, pipeline, monkeypatch,
):
    from urllib.parse import quote

    public_catalog = pipeline.transport
    encoded_title = quote(private_title, safe="")
    # Dots are not escaped by quote; explicitly exercise percent decoding.
    if private_title == "...":
        encoded_title = "%2E%2E%2E"

    def adjacency(request, *, still_authorized):
        assert still_authorized()
        return encoded({"similarartists": {"artist": [
            {"name": private_title, "match": 1},
            {"name": "Live " + private_title, "match": 1},
            {"name": "Encoded " + encoded_title, "match": 1},
            {"name": "Seeded Candidate", "match": 0.95},
        ]}})

    def catalog(request):
        name = request.url.params["term"]
        assert name in {"Baseline Candidate", "Seeded Candidate"}
        response = public_catalog(request)
        if name == "Baseline Candidate":
            return response
        payload = response.json()
        payload["results"][:0] = [
            {"artistName": name, "trackName": "Echo " + private_title, "trackId": 90},
            {"artistName": name, "trackName": "Encoded echo", "trackId": 91,
             "trackViewUrl": "https://music.apple.com/us/song/" + encoded_title + "/91"},
        ]
        return httpx.Response(200, json=payload)

    monkeypatch.setattr(reader, "_read_https", adjacency)
    pipeline.transport = catalog
    recent = LastFmNamedRecentSource(
        USER, KEY, fetch_bytes=lambda req: encoded(document(row(title=private_title))),
    )
    adapter = RecentListeningSeedAdapter(recent, OwnerFixture(recent), clock=lambda: NOW)
    async with listening() as (service, _):
        baseline = await service.preview(REQUEST, count=4)
        actual = await service.preview(REQUEST, count=4, recent_listening=adapter)
    assert pipeline.catalog_queries == ["Baseline Candidate", "Seeded Candidate"]
    seeded, unchanged = actual.discovery.clusters
    assert unchanged == baseline.discovery.clusters[0]
    assert seeded.artist_name == "Seeded Candidate"
    assert [track.provider_id for track in seeded.tracks] == ["21"]
