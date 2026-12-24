"""Synthetic providers exercise nomination only, before track qualification."""
from unittest.mock import AsyncMock

import pytest

from backend.services.recommendation_service import RecommendationService


@pytest.fixture
def source(monkeypatch):
    # The injected transport disables HTTP client creation.
    service = RecommendationService("fake", recent_seed_https=AsyncMock())
    service.tags = []
    service.lookups = []

    async def artists(tag, *, limit):
        service.tags.append(tag)
        return [f"{tag} artist {i}" for i in range(limit)]

    async def tracks(artist, *, limit):
        service.lookups.append((artist, limit))
        return [
            {"artist_name": artist, "track_name": f"Song {i}", "catalog_verified": True,
             "playback_capability": "metadata_only"}
            for i in range(limit)
        ]

    monkeypatch.setattr(service, "_load_profile", AsyncMock(side_effect=AssertionError))
    monkeypatch.setattr(service, "_query_lastfm_tag_artists", artists)
    monkeypatch.setattr(service, "_search_itunes_tracks", tracks)
    return service


@pytest.mark.parametrize("intent,styles", [
    ("league", ("orchestral", "cinematic", "instrumental")),
    ("valheim", ("nordic folk", "nordic", "neofolk")),
    ("rust", ("industrial ambient", "dark ambient", "ambient industrial")),
])
async def test_style_only_provider_inputs_and_mixed_nomination(source, intent, styles):
    rows = await source.discover_game_candidates(intent, count=6, tracks_per_artist=3)
    assert source.tags == list(styles)
    assert len(rows) == 6
    assert [r["seed_artist"] for r in rows] == [f"tag:{tag}" for tag in styles] * 2
    assert all(r["source"] == "lastfm_mood_tag+itunes_search" for r in rows)
    assert all(t["playback_capability"] == "metadata_only" for r in rows for t in r["tracks"])
    assert [artist for artist, _ in source.lookups] == [r["artist_name"] for r in rows]
    assert sum(limit for _, limit in source.lookups) <= 36


async def test_launches_mix_artists_per_game_and_retain_provider_rank(source):
    a = await source.discover_game_candidates("league", count=3)
    b = await source.discover_game_candidates("league", count=3)
    assert {r["artist_name"] for r in a}.isdisjoint(r["artist_name"] for r in b)
    assert a[0]["seed_artist"] != b[0]["seed_artist"]
    assert a[0]["source_match"] > b[0]["source_match"]
    assert (await source.discover_game_candidates("rust", count=1))[0]["source_match"] == 0.75


async def test_same_familiar_artist_kept_and_tracks_rotate(source, monkeypatch):
    monkeypatch.setattr(source, "_query_lastfm_tag_artists",
                        AsyncMock(return_value=[" Familiar ", "FAMILIAR"]))
    starts = []
    for _ in range(3):
        rows = await source.discover_game_candidates("valheim")
        assert len(rows) == 1
        assert rows[0]["artist_name"].casefold() == "familiar"
        starts.append(rows[0]["tracks"][0]["track_name"])
    assert len(set(starts)) == 3


@pytest.mark.parametrize("count,width", [(12, 3), (200, 200), (2, 2), (1, 100), (0, 1), (1, 0)])
async def test_total_budget(source, count, width):
    rows = await source.discover_game_candidates("rust", count=count, tracks_per_artist=width)
    assert len(rows) <= min(count, 12)
    assert len(source.lookups) <= 12
    assert sum(limit for _, limit in source.lookups) <= 36
    assert sum(len(r["tracks"]) for r in rows) <= 36


async def test_partial_results_after_timeout(source, monkeypatch):
    monkeypatch.setattr(source, "_query_lastfm_tag_artists", AsyncMock(
        side_effect=[TimeoutError, ["Miss", "Found"], []],
    ))
    monkeypatch.setattr(source, "_search_itunes_tracks", AsyncMock(
        side_effect=[TimeoutError, [{"track_name": "Synthetic"}]],
    ))
    rows = await source.discover_game_candidates("league")
    assert [row["artist_name"] for row in rows] == ["Found"]


async def test_invalid_or_unconfigured_has_no_provider_requests(source):
    for intent in ("gaming", "League", "untrusted title", "relax", None):
        assert await source.discover_game_candidates(intent) == []
    source._lastfm_key = None
    assert await source.discover_game_candidates("league") == []
    assert source.tags == source.lookups == []
