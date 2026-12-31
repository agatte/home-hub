"""Synthetic public metadata only. Every provider read is intercepted here."""
import asyncio
import json
from dataclasses import asdict, replace
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest
from soco.plugins.sharelink import ShareLinkPlugin

from backend.services import music_catalog_search as catalog

ARTIST = dict(wrapperType="artist", artistId=42, artistName="Dôme",
              artistLinkUrl="https://music.apple.com/us/artist/dome/42?uo=4")
ALBUM = dict(ARTIST, wrapperType="collection", collectionType="Album", trackCount=2,
             collectionId="100", collectionName="午後",
             collectionViewUrl="https://music.apple.com/us/album/%E5%8D%88%E5%BE%8C/100?uo=4")


def song(number=1, **changes):
    identity = 10 + number
    return {
        **ALBUM, "wrapperType": "track", "kind": "song",
        "trackId": identity, "trackName": f"Study {number}", "trackNumber": number,
        "trackExplicitness": "explicit", "discNumber": 1, "discCount": 1,
        "trackViewUrl": f"https://music.apple.com/us/album/午後/100?uo=4&i={identity}",
        "previewUrl": "unused preview", "artworkUrl100": "unused artwork", **changes,
    }


@pytest.fixture(autouse=True)
def apple(monkeypatch):
    class Apple:
        calls = []
        rows = []
        failure = None
        payload = None

        def read(self, request, *, still_authorized):
            assert still_authorized() is True
            self.calls.append(urlsplit(request.full_url))
            if self.failure:
                raise self.failure
            if self.payload is not None:
                return self.payload
            return json.dumps({"resultCount": len(self.rows), "results": self.rows}).encode()

    provider = Apple()
    monkeypatch.setattr(catalog, "_read_https", provider.read)
    return provider


async def find(kind="song", term="Dôme + 午後 & ☀️"):
    return await catalog.search(term, kind, still_authorized=lambda: True)


async def expand(item):
    return await catalog.lookup(item, still_authorized=lambda: True)


@pytest.mark.parametrize("kind,entity,row", [
    ("song", "song", song()), ("album", "album", ALBUM), ("artist", "musicArtist", ARTIST),
])
async def test_one_submitted_search_and_exact_lookup(apple, kind, entity, row):
    apple.rows = [row]
    choice, = await find(kind)
    assert choice.kind == kind and choice.artist == "Dôme"
    assert "unused" not in str(asdict(choice))
    assert not hasattr(choice, "preview_url") and not hasattr(choice, "artwork_url")
    assert "uo=" not in choice.url and "Dôme" not in repr(choice)
    submitted, = apple.calls
    assert submitted.scheme == "https"
    assert (submitted.netloc, submitted.path) == ("itunes.apple.com", "/search")
    assert parse_qs(submitted.query) == {
        "country": ["US"], "term": ["Dôme + 午後 & ☀️"], "media": ["music"],
        "entity": [entity], "limit": ["20"],
    }
    if kind != "song":
        apple.rows = [dict(row, artistLinkUrl=None), song()]
    first, = await expand(choice)
    assert first.kind == "song" and first.identity == "11"
    assert len(apple.calls) == 2
    lookup = apple.calls[1]
    assert (lookup.netloc, lookup.path) == ("itunes.apple.com", "/lookup")
    assert parse_qs(lookup.query) == {
        "country": ["US"], "id": [choice.identity], "entity": ["song"],
        "limit": [{"song": "1", "artist": "15", "album": "50"}[kind]],
    }


@pytest.mark.parametrize("url", [
    "https://music.apple.com/us/album/example/100?i=11&uo=4#fragment",
    "https://music.apple.com/us/album/example/100?uo=4&i=11",
    "https://music.apple.com/us/song/example/11?at=abc",
])
async def test_exact_song_link_with_actual_soco_adapter(apple, url):
    apple.rows = [song(trackViewUrl=url)]
    choice, = await find()
    assert choice.url.endswith("/100?i=11")
    writes = []

    def add(arguments, **kwargs):
        writes.append(dict(arguments)["EnqueuedURI"])
        return {"FirstTrackNumberEnqueued": "1"}

    fake = SimpleNamespace(avTransport=SimpleNamespace(AddURIToQueue=add))
    ShareLinkPlugin(fake).add_share_link_to_queue(choice.url)
    assert writes == ["song%3a11"]


@pytest.mark.parametrize("changes", [
    {"trackId": True}, {"trackId": "011"}, {"trackId": 11.0}, {"trackId": "１１"},
    {"kind": "music-video"}, {"isStreamable": False}, {"collectionId": "999"},
    {"isStreamable": "false"}, {"isStreamable": 1},
    {"trackViewUrl": "https://music.apple.com/us/album/a/100?i=11&i=11"},
    {"trackViewUrl": "https://music.apple.com/us/album/a/100?i=11&%69=12"},
    {"trackViewUrl": "https://music.apple.com/us/album/a/100?i=11x"},
    {"trackViewUrl": "https://music.apple.com/us/album/a/100?i=12"},
    {"trackViewUrl": "https://music.apple.com/us/album/a/100"},
    {"trackViewUrl": "https://music.apple.com/us/song/a/11?i=11"},
    {"trackViewUrl": "https://music.apple.com/us/song/a/11", "collectionViewUrl": None},
    {"trackViewUrl": "https://music.apple.com/us/song/a/11", "collectionId": "999"},
    {"trackViewUrl": "https://music.apple.com@other.example/us/song/a/11"},
    {"trackViewUrl": "https://music.apple.com/us/song/a/11\n"},
    {"trackViewUrl": "http://music.apple.com/us/song/a/11"},
])
async def test_no_guessed_or_ambiguous_song(apple, changes):
    apple.rows = [song(**changes)]
    assert await find() == ()


async def test_changed_song_or_foreign_row_cannot_revalidate(apple):
    apple.rows = [song()]
    choice, = await find()
    for row in (song(2), song(trackName="Other"), song(artistId=1234)):
        apple.rows = [row]
        assert await expand(choice) == ()
    apple.rows = [song(), song(trackName="Different edition")]
    with pytest.raises(catalog.CatalogUnavailable):
        await expand(choice)


async def test_artist_lookup_is_bounded_and_requires_exact_artist(apple):
    apple.rows = [dict(ARTIST, artistLinkUrl=None)]
    artist, = await find("artist")
    assert artist.url == ""
    apple.rows = [ARTIST, song(77, artistId=900), song(1)] + [song(n) for n in range(1, 24)]
    assert len(await find()) == 20
    results = await expand(artist)
    assert [s.identity for s in results] == [str(n) for n in range(11, 26)]
    apple.rows = [dict(ARTIST, artistId=900), song()]
    assert await expand(artist) == ()


async def test_album_order_completeness_and_compilations(apple):
    apple.rows = [ALBUM]
    album, = await find("album")
    apple.rows = [ALBUM, song(2, artistId=65), song(9, collectionId=901,
                  trackViewUrl="https://music.apple.com/us/album/other/901?i=19"), song(1)]
    a, b = await expand(album)
    assert [a.identity, b.identity] == ["11", "12"]
    assert catalog.complete_album(album, (a, b))
    for change in ({"identity": "012"}, {"identity": "１２"}, {"identity": "777"},
                   {"track_number": True}, {"url": ""}):
        assert not catalog.complete_album(album, (replace(a, **change), b))
    for items in ((), (a,), (a, a), (b, a), (a, replace(b, track_number=3)),
                  (a, replace(b, album_id="900")), (a, replace(b, disc_number=3)),
                  (a, replace(b, track_count=3)), (a, replace(b, disc_count=0))):
        assert not catalog.complete_album(album, items)
    second = replace(b, disc_number=2, disc_count=2, track_number=1, track_count=1)
    first = replace(a, disc_count=2, track_count=1)
    assert catalog.complete_album(album, (first, second))
    assert not catalog.complete_album(album, (second, first))
    apple.rows = [dict(ALBUM, trackCount=3), song(1), song(2)]
    assert await expand(album) == ()
    apple.rows = [song(n, trackCount=51) for n in range(1, 52)]
    long_album = replace(album, track_count=51)
    tracks = await expand(long_album)
    assert len(tracks) == 50 and not catalog.complete_album(long_album, tracks)


async def test_no_search_for_invalid_or_unauthorized_input(apple):
    for kind, term in (("playlist", "x"), ("song", " "), ("song", "a\nb"), ("album", "x" * 121)):
        with pytest.raises(catalog.CatalogUnavailable):
            await find(kind, term)
    with pytest.raises(catalog.CatalogUnavailable):
        await catalog.search("example", "song", still_authorized=lambda: False)
    assert not apple.calls
    assert await find() == ()


async def test_dropped_authority_before_result_or_late_dispatch(monkeypatch):
    calls = []
    active = True

    def lose_access(request, *, still_authorized):
        nonlocal active
        calls.append(still_authorized)
        active = False
        return b'{"resultCount":0,"results":[]}'

    monkeypatch.setattr(catalog, "_read_https", lose_access)
    with pytest.raises(catalog.CatalogUnavailable):
        await catalog.search("example", "song", still_authorized=lambda: active)
    active = True
    assert len(calls) == 1 and not calls[0]()


async def test_cancellation_revokes_delayed_worker(monkeypatch):
    dispatched = asyncio.Event()
    callbacks = []

    async def delayed(read, request, *, still_authorized):
        callbacks.append(still_authorized)
        dispatched.set()
        await asyncio.Future()

    monkeypatch.setattr(catalog, "asyncio", SimpleNamespace(to_thread=delayed))
    task = asyncio.create_task(find())
    await dispatched.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not callbacks[0]()


@pytest.mark.parametrize("payload", [
    b"", b"private", b'{"results":[]}', b'{"resultCount":true,"results":[{}]}',
    b'{"resultCount":2,"results":[]}', b'{"resultCount":1,"results":["private"]}',
    b'{"resultCount":2,"resultCount":0,"results":[]}', b'{"resultCount":1,"results":[{}]}',
    pytest.param(b'{"resultCount":0,"results":[]}' + b" " * catalog.MAX_RESPONSE_BYTES,
                 id="oversized"),
])
async def test_bad_provider_envelope(apple, payload):
    apple.payload = payload
    with pytest.raises(catalog.CatalogUnavailable) as raised:
        await find()
    assert "private" not in str(raised.value) and len(apple.calls) == 1


@pytest.mark.parametrize("code", [429, 503, None])
async def test_fixed_failure_without_retry_or_raw_error(apple, code, caplog):
    apple.failure = (HTTPError("private", code, "private", {}, None)
                     if code else TimeoutError("private"))
    with pytest.raises(catalog.CatalogUnavailable) as raised:
        await find()
    assert isinstance(raised.value, catalog.CatalogLimited) == (code == 429)
    assert not str(raised.value) and not caplog.records and len(apple.calls) == 1
