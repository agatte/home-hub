"""Bounded, unauthenticated reader for an owner-provided Apple Replay share page."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

import httpx

TRACK_COUNT = 100
MAX_HTML_BYTES = 4 * 1024 * 1024
MAX_JSON_CHARS = 3 * 1024 * 1024
REQUEST_DEADLINE = 15
_HOST = "https://music.apple.com"
_PLAYLIST_URL = re.compile(
    rf"{re.escape(_HOST)}/[a-z]{{2}}/playlist/replay-(2019|20[2-9][0-9])/"
    r"(pl\.rp-[A-Za-z0-9_-]{8,128})"
)
TRACK_ID_PATTERN = r"[1-9][0-9]{0,19}"
_SONG_URL = re.compile(
    rf"{re.escape(_HOST)}/[a-z]{{2}}/(album|song)/"
    r"(?:[a-zA-Z0-9._~!$&'()*+,;=:@-]|%[0-9A-Fa-f]{2}){1,512}/"
    rf"({TRACK_ID_PATTERN})\?i=({TRACK_ID_PATTERN})"
)


class ReplayPageError(ValueError):
    """Only fixed, safe failure categories may be passed to logs."""


@dataclass(frozen=True)
class ReplayLink:
    url: str = field(repr=False)
    year: int
    playlist_id: str = field(repr=False)

    @property
    def source_key(self) -> str:
        return hashlib.sha256(self.playlist_id.encode("ascii")).hexdigest()


@dataclass(frozen=True, repr=False)
class ReplayTrack:
    track_id: str
    title: str
    artist: str

    def matches_catalog_identity(self, provider: object, provider_id: object, metadata: dict) -> bool:
        """Interpret the Apple catalog identity at the Replay adapter boundary."""
        return (
            provider == "itunes_search"
            and isinstance(provider_id, str)
            and provider_id == self.track_id
            and metadata.get("apple_music_canonical", f"song:{provider_id}") == f"song:{provider_id}"
        )


def parse_replay_link(value: str | None) -> ReplayLink:
    match = _PLAYLIST_URL.fullmatch(value) if isinstance(value, str) and len(value) <= 256 else None
    if not match:
        raise ReplayPageError("invalid annual Replay link")
    return ReplayLink(value, int(match[1]), match[2])


class _ReplayScript(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.found = False
        self.open = False
        self.payload: str | None = None

    def handle_starttag(self, tag, attrs) -> None:
        if tag != "script" or ("id", "serialized-server-data") not in attrs:
            return
        if (
            self.found
            or [value for name, value in attrs if name == "id"] != ["serialized-server-data"]
            or [value for name, value in attrs if name == "type"] != ["application/json"]
        ):
            raise ReplayPageError("ambiguous Replay script")
        self.found = self.open = True

    def handle_startendtag(self, tag, attrs) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_data(self, data) -> None:
        # HTMLParser hands script contents over as one raw text node.
        if self.open:
            if self.payload is not None or len(data) > MAX_JSON_CHARS:
                raise ReplayPageError("invalid Replay script payload")
            self.payload = data

    def handle_endtag(self, tag) -> None:
        if tag == "script":
            self.open = False


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ReplayPageError("duplicate Replay JSON key")
        result[key] = value
    return result


def _invalid_constant(_):
    raise ReplayPageError("non-JSON number in Replay script")


def valid_track_text(value: object, limit: int) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value) <= limit
        and bool(value.strip())
        and not re.search(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]", value)
    )


def _playlist_descriptor(descriptor: dict, link: ReplayLink, *, intent: bool = False) -> None:
    if (
        descriptor["kind"] != "playlist"
        or descriptor["identifiers"]["storeAdamID"] != link.playlist_id
    ):
        raise ReplayPageError("Replay playlist identity mismatch")
    # Live Apple pages may omit the URL on the navigation intent only.
    # The canonical URL, header and tracklist still must corroborate it.
    if intent and "url" not in descriptor:
        return
    page_link = parse_replay_link(descriptor["url"])
    if page_link.year != link.year or page_link.playlist_id != link.playlist_id:
        raise ReplayPageError("Replay playlist identity mismatch")


def _song(item: dict) -> ReplayTrack:
    descriptor = item["contentDescriptor"]
    url = descriptor["url"]
    title, artist = item["title"], item["artistName"]
    match = _SONG_URL.fullmatch(url) if isinstance(url, str) and len(url) <= 640 else None
    if (
        descriptor["kind"] != "song"
        or not match
        or match[3] != descriptor["identifiers"]["storeAdamID"]
        or (match[1] == "song" and match[2] != match[3])
        or not valid_track_text(title, 300)
        or not valid_track_text(artist, 200)
    ):
        raise ReplayPageError("invalid Replay song")
    return ReplayTrack(match[3], title, artist)


def parse_replay_page(body: bytes, link: ReplayLink) -> tuple[ReplayTrack, ...]:
    if len(body) > MAX_HTML_BYTES:
        raise ReplayPageError("Replay page too large")
    script = _ReplayScript()
    try:
        script.feed(body.decode("utf-8"))
        script.close()
        if script.open or script.payload is None:
            raise ReplayPageError("missing Replay script")
        root = json.loads(
            script.payload, object_pairs_hook=_unique_object, parse_constant=_invalid_constant,
        )
        entries = root["data"]
        if not isinstance(entries, list) or len(entries) != 1:
            raise ReplayPageError("ambiguous Replay page")
        entry = entries[0]
        _playlist_descriptor(entry["intent"]["contentDescriptor"], link, intent=True)
        page = entry["data"]
        canonical = parse_replay_link(page["canonicalURL"])
        if canonical.year != link.year or canonical.playlist_id != link.playlist_id:
            raise ReplayPageError("Replay page identity mismatch")
        sections = page["sections"]
        if not isinstance(sections, list) or not 2 <= len(sections) <= 32:
            raise ReplayPageError("invalid Replay sections")
        headers = [section for section in sections if section["itemKind"] == "containerDetailHeaderLockup"]
        tracklists = [section for section in sections if section["itemKind"] == "trackLockup"]
        if len(headers) != 1 or len(tracklists) != 1:
            raise ReplayPageError("ambiguous Replay sections")
        header_items = headers[0]["items"]
        if not isinstance(header_items, list) or len(header_items) != 1:
            raise ReplayPageError("ambiguous Replay header")
        header = header_items[0]
        _playlist_descriptor(header["contentDescriptor"], link)
        _playlist_descriptor(tracklists[0]["containerContentDescriptor"], link)
        items = tracklists[0]["items"]
        if (
            type(header["trackCount"]) is not int
            or header["trackCount"] != TRACK_COUNT
            or not isinstance(items, list)
            or len(items) != TRACK_COUNT
        ):
            raise ReplayPageError("incomplete Replay tracklist")
        tracks = tuple(_song(item) for item in items)
        if len({track.track_id for track in tracks}) != TRACK_COUNT:
            raise ReplayPageError("duplicate Replay song")
        return tracks
    except ReplayPageError:
        raise
    except (TypeError, ValueError, KeyError, RecursionError, AssertionError):
        raise ReplayPageError("invalid Replay page schema") from None


async def fetch_replay_page(link: ReplayLink, *, transport: httpx.AsyncBaseTransport | None = None) -> bytes:
    """Make one direct request without client request-summary logging or redirects."""
    if parse_replay_link(link.url) != link:
        raise ReplayPageError("invalid annual Replay link")
    # Bootstrap installs the existing HTTPcore trace filter. Sentry's HTTPX
    # integration is disabled. The low-level transport avoids HTTPX URL logs.
    if transport is None:
        transport = httpx.AsyncHTTPTransport(trust_env=False, retries=0)
    try:
        async with asyncio.timeout(REQUEST_DEADLINE), transport:
            request = httpx.Request(
                "GET", link.url,
                headers={
                    "Accept": "text/html", "Accept-Encoding": "identity",
                    "User-Agent": "HomeHub-AppleReplay/1",
                },
                extensions={"timeout": httpx.Timeout(5).as_dict()},
            )
            response = await transport.handle_async_request(request)
            try:
                if response.status_code != 200:
                    raise ReplayPageError("Replay HTTP response rejected")
                if response.headers.get("content-type", "").split(";")[0].strip().lower() != "text/html":
                    raise ReplayPageError("Replay response is not HTML")
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise ReplayPageError("unsupported Replay content encoding")
                length = response.headers.get("content-length")
                if length is not None and (
                    not re.fullmatch(r"[0-9]{1,8}", length) or not 0 < int(length) <= MAX_HTML_BYTES
                ):
                    raise ReplayPageError("invalid Replay content length")
                body = bytearray()
                async for chunk in response.aiter_raw():
                    if len(body) + len(chunk) > MAX_HTML_BYTES:
                        raise ReplayPageError("Replay page too large")
                    body.extend(chunk)
                if not body or (length is not None and len(body) != int(length)):
                    raise ReplayPageError("incomplete Replay response")
                return bytes(body)
            finally:
                await response.aclose()
    except ReplayPageError:
        raise
    except (TimeoutError, httpx.HTTPError, OSError):
        raise ReplayPageError("Replay request failed") from None
