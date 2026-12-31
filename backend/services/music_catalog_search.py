"""One owner-requested US catalog read. No persistence or playback authority."""
from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from dataclasses import dataclass, replace
from threading import Event
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit
from urllib.request import Request

from backend.services.apple_music_lastfm_recent_source import MAX_RESPONSE_BYTES, _read_https
from backend.services.lastfm_recent_seeds import seeded_itunes_id

_SEARCH = {"song": "song", "artist": "musicArtist", "album": "album"}
_LOOKUP = {"song": 1, "artist": 15, "album": 50}


class CatalogUnavailable(Exception):
    """The request could not establish a usable catalog response."""


class CatalogLimited(CatalogUnavailable):
    """Apple asked the caller to slow down."""


@dataclass(frozen=True, slots=True, repr=False)
class CatalogItem:
    kind: str
    identity: str
    title: str
    artist: str
    album: str
    url: str
    artist_id: str
    album_id: str
    track_count: int = 0
    track_number: int = 0
    disc_count: int = 0
    disc_number: int = 0


def _text(value, limit=300):
    if (not isinstance(value, str) or len(value) > limit
            or re.search(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]", value)):
        return ""
    return value.strip()


def _number(value):
    return value if type(value) is int and 0 < value < 10000 else 0


def _page(value, kind, identity):
    """Keep only an exact Apple page, its identity and any song selector."""
    if not isinstance(value, str) or not value or len(value) > 2048 or not identity:
        return None
    if re.search(r"[\x00-\x20\x7f\\]", value):
        return None
    try:
        page = urlsplit(value)
        if page.scheme != "https" or page.netloc != "music.apple.com":
            return None
        match = re.fullmatch(r"/us/" + kind + r"/([^/]+)/" + identity, page.path)
        if not match:
            return None
        slug = unquote(match[1], errors="strict")
        if slug in {".", ".."} or not slug.isprintable() or "/" in slug or "\\" in slug:
            return None
        ids = parse_qs(page.query, keep_blank_values=True).get("i", [])
        return f"https://music.apple.com/us/{kind}/{quote(slug, safe='')}/{identity}", ids
    except ValueError:
        return None


def _link(value, kind, identity):
    page = _page(value, kind, identity)
    return page[0] if page and not page[1] else ""


def _song_link(row, identity, album_id):
    # SoCo 0.31 requires ?i= first. An unmodified ?uo=4&i=... can add an
    # entire album. A /song/ page alone cannot establish its collection.
    ref = row.get("trackViewUrl")
    page = _page(ref, "album", album_id)
    if page and page[1] == [identity]:
        return page[0] + "?i=" + identity
    if _link(ref, "song", identity):
        album = _link(row.get("collectionViewUrl"), "album", album_id)
        if album:
            return album + "?i=" + identity
    return ""


def _item(row: dict, kind: str) -> CatalogItem | None:
    artist_id = seeded_itunes_id(row.get("artistId"))
    artist = _text(row.get("artistName"))
    if not artist_id or not artist:
        return None
    wrapper = row.get("wrapperType")
    if kind == "artist" and wrapper == "artist":
        link = _link(row.get("artistLinkUrl") or row.get("artistViewUrl"), kind, artist_id)
        return CatalogItem(kind, artist_id, artist, artist, "", link, artist_id, "")
    album_id = seeded_itunes_id(row.get("collectionId"))
    album = _text(row.get("collectionName"))
    if not album_id or not album:
        return None
    count = _number(row.get("trackCount"))
    if kind == "album" and wrapper == "collection" and row.get("collectionType") == "Album":
        link = _link(row.get("collectionViewUrl"), kind, album_id)
        return CatalogItem(kind, album_id, album, artist, album, link, artist_id, album_id, count)
    if kind != "song" or wrapper != "track" or row.get("kind") != "song":
        return None
    identity = seeded_itunes_id(row.get("trackId"))
    title = _text(row.get("trackName"))
    if not identity or not title or row.get("isStreamable", True) is not True:
        return None
    link = _song_link(row, identity, album_id)
    if not link:
        return None
    return CatalogItem(
        kind, identity, title, artist, album, link, artist_id, album_id, count,
        _number(row.get("trackNumber")), _number(row.get("discCount")),
        _number(row.get("discNumber")),
    )


def _unambiguous(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise CatalogUnavailable()
    return row


async def _rows(path: str, params: dict, still_authorized) -> list[dict]:
    cancelled = Event()

    def allowed():
        return not cancelled.is_set() and still_authorized() is True

    try:
        if not allowed():
            raise CatalogUnavailable()
        request = Request(
            "https://itunes.apple.com/" + path + "?" + urlencode({"country": "US", **params}),
            headers={"Accept": "application/json"},
        )
        # _read_https checks authority again immediately before dispatch.
        raw = await asyncio.to_thread(_read_https, request, still_authorized=allowed)
        if not allowed() or not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_RESPONSE_BYTES:
            raise CatalogUnavailable()
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unambiguous)
        rows = data["results"]
        if (not isinstance(rows, list) or type(data["resultCount"]) is not int
                or data["resultCount"] != len(rows)
                or any(not isinstance(r, dict) or not isinstance(r.get("wrapperType"), str)
                       for r in rows)):
            raise CatalogUnavailable()
        return rows
    except HTTPError as error:
        error.close()
        if error.code == 429:
            raise CatalogLimited() from None
        raise CatalogUnavailable() from None
    except Exception:
        raise CatalogUnavailable() from None
    finally:
        cancelled.set()


def _items(rows, kind):
    unique = {}
    for row in rows:
        item = _item(row, kind)
        if item and unique.setdefault(item.identity, item) != item:
            raise CatalogUnavailable()
    return tuple(unique.values())


async def search(term: str, kind: str, *, still_authorized) -> tuple[CatalogItem, ...]:
    term = _text(term, 120)
    if not term or not isinstance(kind, str) or kind not in _SEARCH:
        raise CatalogUnavailable()
    rows = await _rows("search", {
        "term": term, "media": "music", "entity": _SEARCH[kind], "limit": 20,
    }, still_authorized)
    return _items(rows, kind)[:20]


async def lookup(item: CatalogItem, *, still_authorized) -> tuple[CatalogItem, ...]:
    if (not isinstance(item, CatalogItem) or not isinstance(item.kind, str)
            or item.kind not in _LOOKUP or not isinstance(item.identity, str)
            or not seeded_itunes_id(item.identity)):
        raise CatalogUnavailable()
    limit = _LOOKUP[item.kind]
    rows = await _rows("lookup", {
        "id": item.identity, "entity": "song", "limit": limit,
    }, still_authorized)
    songs = _items(rows, "song")
    if item.kind == "song":
        return songs if songs == (item,) else ()
    parents = _items(rows, item.kind)
    if any(replace(parent, url=item.url) != item for parent in parents):
        return ()
    if item.kind == "artist":
        return tuple(s for s in songs if s.artist_id == item.identity)[:limit]
    matching = [s for s in songs if s.album_id == item.identity and s.album == item.title]
    matching.sort(key=lambda s: (s.disc_number, s.track_number))
    return tuple(matching[:limit])


def complete_album(album: CatalogItem, songs: tuple[CatalogItem, ...]) -> bool:
    """Only a complete, ordered album can be selected as a whole."""
    if (album.kind != "album" or album.identity != album.album_id
            or not isinstance(album.identity, str) or not seeded_itunes_id(album.identity)
            or not 1 <= len(songs) == _number(album.track_count) <= _LOOKUP["album"]
            or len({s.identity for s in songs}) != len(songs)):
        return False
    discs = Counter(s.disc_number for s in songs)
    for s in songs:
        # A compilation can have several artists. Match the release and its
        # ordered song identities, not a single shared performer.
        if (s.kind != "song" or s.album_id != album.identity or s.album != album.title
                or not isinstance(s.identity, str) or not seeded_itunes_id(s.identity)
                or not s.url or _song_link({"trackViewUrl": s.url}, s.identity, s.album_id) != s.url
                or not _number(s.track_number) or not _number(s.disc_number)
                or _number(s.disc_count) != len(discs)
                or _number(s.track_count) not in {album.track_count, discs[s.disc_number]}):
            return False
    return [(s.disc_number, s.track_number) for s in songs] == [
        (disc, number)
        for disc in range(1, len(discs) + 1)
        for number in range(1, discs[disc] + 1)
    ]
