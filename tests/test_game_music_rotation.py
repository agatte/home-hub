"""Synthetic Gaming discovery only. No speaker, catalog calls or database."""
import json

import pytest

from backend.services.game_music_rotation import GameMusicRotation


def _song(number, artist="A"):
    return {
        "artist_name": artist, "track_name": f"Song {number}", "provider": "itunes_search",
        "provider_id": str(number), "catalog_verified": True, "playback_capability": "supported",
        "playback_reason": "provider_exact_match", "playback_adapter": "sonos_apple_music_share_link",
        "playback_reference": f"https://music.apple.com/us/album/example/1?i={number}",
        "taste_classification": "exploratory",
    }


def _preview(theme="league"):
    return {
        "status": "shadow_ready",
        "live_context": {"status": "active", "consumer": "gaming", "semantic_request": theme},
        "discovery": {
            "mode": "gaming", "status": "shadow_ready",
            "clusters": [
                {"artist_name": artist, "semantic_intent": theme,
                 "semantic_source": "lastfm_track_tags",
                 "tracks": [_song(i, artist) for i in ids]}
                for artist, ids in (("A", [11, 12, 13]), ("B", [21, 22]), ("C", [31]))
            ],
        },
    }


def _ids(tracks):
    return [int(t["provider_id"]) for t in tracks]


@pytest.mark.parametrize("theme", ["league", "rust", "valheim"])
def test_rotation_retains_rank_and_spreads_artists_without_consuming_preview(theme):
    preview = _preview(theme)
    rotation = GameMusicRotation()
    first = rotation.select(preview)
    assert _ids(first) == [11, 21, 31, 12, 22, 13]
    assert rotation.select(preview["discovery"], limit=2) == first[:2]
    assert first[0] is preview["discovery"]["clusters"][0]["tracks"][0]
    assert rotation.history() == []


def test_repeated_launches_cycle_before_repeating_across_restarts():
    history = []
    starts = []
    for _ in range(7):
        rotation = GameMusicRotation(history=history)
        song = rotation.select(_preview(), limit=1)[0]
        starts.append(song)
        rotation.record(song)
        history = json.loads(json.dumps(rotation.history()))
    assert _ids(starts) == [11, 21, 31, 12, 22, 13, 11]


def test_full_queue_does_not_restart_at_same_opener():
    rotation = GameMusicRotation()
    for index, track in enumerate(rotation.select(_preview())):
        rotation.record(track, launch=index == 0)
    assert _ids(rotation.select(_preview(), limit=1)) == [31]  # least recent artist


def test_rejected_or_missing_tracks_do_not_return_from_history():
    rotation = GameMusicRotation()
    rotation.record(_song(11))
    preview = _preview()
    preview["discovery"]["clusters"][0]["tracks"].pop(0)
    assert rotation.select(preview, eligible=lambda _: False) == []
    assert rotation.select(preview, eligible=lambda _: "unknown") == []
    assert _ids(rotation.select(preview, eligible=lambda t: t["artist_name"] == "B")) == [21, 22]


def test_bounded_history_does_not_persist_catalog_payloads():
    rotation = GameMusicRotation()
    for i in range(100):
        rotation.record(_song(i))
    history = rotation.history()
    assert len(history) == 36
    assert history[0] == {"id": "64", "artist": "a", "launch": True}
    assert GameMusicRotation([None, {}, *history, "bad"]).history() == history[1:]
    history.clear()
    assert len(rotation.history()) == 36


@pytest.mark.parametrize("field,value", [
    ("provider", "other"), ("provider_id", "abc"), ("catalog_verified", 1),
    ("playback_capability", "metadata_only"), ("playback_reason", "unknown"),
    ("playback_adapter", "other"), ("artist_name", "Other"), ("track_name", ""),
    ("taste_classification", "rejected"), ("playback_reference", None),
    ("playback_reference", "https://music.apple.com/us/album/example/1?i=12"),
])
def test_exact_catalog_and_taste_required_even_with_approval(field, value):
    preview = _preview()
    invalid = preview["discovery"]["clusters"][0]["tracks"][0]
    invalid[field] = value
    rotation = GameMusicRotation()
    assert all(t is not invalid for t in rotation.select(preview, eligible=lambda _: True))


def test_no_duplicate_song_or_cross_theme_or_rejected_artist():
    preview = _preview()
    a, b, c = preview["discovery"]["clusters"]
    a["tracks"].append(_song(11))
    b["semantic_intent"] = "rust"
    c["artist_classification"] = "rejected"
    assert _ids(GameMusicRotation().select(preview)) == [11, 12, 13]


def test_no_generic_stale_or_suppressed_substitution():
    rotation = GameMusicRotation()
    assert rotation.select(_preview("gaming")) == []
    assert rotation.select(_preview("gaming")["discovery"]) == []
    preview = _preview()
    preview["live_context"]["status"] = "suppressed"
    assert rotation.select(preview) == []
    preview["discovery"]["mode"] = "social"
    assert rotation.select(preview["discovery"]) == []


def test_prevent_immediate_repeat_even_if_that_means_reusing_the_previous_opener():
    rotation = GameMusicRotation()
    rotation.record(_song(11))
    rotation.record(_song(12), launch=False)
    result = rotation.select(_preview(), eligible=lambda t: t["provider_id"] in ("11", "12"))
    assert _ids(result) == [11, 12]
