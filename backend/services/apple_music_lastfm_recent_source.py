"""One-shot, read-only Last.fm recent scrobble assessment for HomeHub #431.

Opt-in reads only. The separate shadow service owns any runtime polling;
this adapter has no persistence or downstream action authority.
Server assertions do not prove Apple source, unique listens or preference.
"""
from __future__ import annotations

import json
import hashlib
import hmac
import os
import re
import ssl
import time
from _ssl import get_default_verify_paths as _openssl_verify_paths
from dataclasses import dataclass
from collections.abc import Callable
from urllib.parse import urlencode
from urllib.request import (
    HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener,
)

from backend.services.apple_music_lastfm_shadow_feasibility import (
    assess_lastfm_recent_pages, _unix_second,
)

ENDPOINT = "https://ws.audioscrobbler.com/2.0/"
MAX_RESPONSE_BYTES = 512_000
MAX_TRACKS = 50
REQUEST_TIMEOUT_SECONDS = 12
_USER = re.compile(r"[A-Za-z0-9_-]{2,32}\Z", re.ASCII)
_KEY = re.compile(r"[0-9a-fA-F]{32}\Z", re.ASCII)
RecentHTTPS = Callable[..., bytes]


class LastFmRecentUnavailable(ValueError):
    """Deliberately fixed diagnostics: never expose account, key, URL or music."""

    def __init__(self) -> None:
        super().__init__("Last.fm recent summary unavailable")


@dataclass(frozen=True, repr=False)
class LastFmRecentSummary:
    """Anonymous numbers only; no recording, listening-session or taste proof."""

    reported_scrobbles_total: int | None
    observations: int
    now_playing: int
    timestamped_scrobbles: int
    missing_date: int
    invalid_date: int
    repeated_utc_seconds: int
    last_24_hours: int
    last_7_days: int
    newest_age_hours: int | None
    source: str = "lastfm_reported_scrobbles_unverified"

    @property
    def verified_independent_plays(self) -> int:
        return 0

    @property
    def taste_eligible(self) -> bool:
        return False

    def __repr__(self) -> str:
        return "LastFmRecentSummary(<aggregate-only>)"


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise LastFmRecentUnavailable()


def _direct_tls_context() -> ssl.SSLContext:
    # The convenience loaders can honor SSLKEYLOGFILE and OpenSSL trust overrides.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.verify_flags |= ssl.VERIFY_X509_STRICT
    if os.name == "nt":
        for store in ("ROOT", "CA"):
            for cert, encoding, trust in ssl.enum_certificates(store):
                if encoding == "x509_asn" and (
                    trust is True or ssl.Purpose.SERVER_AUTH.oid in trust
                ):
                    context.load_verify_locations(cadata=cert)
    else:
        # CPython's raw paths are the compiled defaults, without environment lookup.
        _, cafile, _, capath = _openssl_verify_paths()
        context.load_verify_locations(
            cafile=cafile if os.path.isfile(cafile) else None,
            capath=capath if os.path.isdir(capath) else None,
        )
    return context


def _read_https(
    request: Request, *, still_authorized: Callable[[], bool] | None = None,
    direct: bool = False,
) -> bytes:
    """Read a fixed provider HTTPS request with system TLS and no redirects."""
    if direct:
        opener = build_opener(ProxyHandler({}), HTTPSHandler(context=_direct_tls_context()),
                              _NoRedirects())
    else:
        opener = build_opener(HTTPSHandler(), _NoRedirects())
    # Setup may block. Fence the actual dispatch, not just worker entry.
    if still_authorized is not None and still_authorized() is not True:
        raise LastFmRecentUnavailable()
    with opener.open(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        if response.status != 200:
            raise LastFmRecentUnavailable()
        deadline = time.monotonic() + REQUEST_TIMEOUT_SECONDS
        chunks = []
        size = 0
        while True:
            if time.monotonic() >= deadline:
                raise LastFmRecentUnavailable()
            chunk = response.read1(min(16384, MAX_RESPONSE_BYTES + 1 - size))
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
            if size > MAX_RESPONSE_BYTES:
                raise LastFmRecentUnavailable()
        raw = b"".join(chunks)
        if not raw or len(raw) > MAX_RESPONSE_BYTES:
            raise LastFmRecentUnavailable()
        return raw


def _read_lastfm_json(
    params: dict, fetch_bytes: Callable[[Request], bytes] | None = None,
    *, still_authorized: Callable[[], bool] | None = None,
    read_https: RecentHTTPS | None = None,
) -> dict:
    request = Request(
        ENDPOINT + "?" + urlencode({**params, "format": "json"}),
        headers={"Accept": "application/json", "User-Agent": "HomeHub-readonly-431/1"},
        method="GET",
    )
    if fetch_bytes is None:
        read = read_https or _read_https
        raw = (read(request) if still_authorized is None
               else read(request, still_authorized=still_authorized))
    else:
        if still_authorized is not None and still_authorized() is not True:
            raise LastFmRecentUnavailable()
        raw = fetch_bytes(request)
    if still_authorized is not None and still_authorized() is not True:
        raise LastFmRecentUnavailable()
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_RESPONSE_BYTES:
        raise LastFmRecentUnavailable()
    data = json.loads(raw.decode("utf-8"))
    if type(data) is not dict or "error" in data:
        raise LastFmRecentUnavailable()
    return data


def _read_recent_tracks(
    username, api_key, limit, fetch_bytes, *, still_authorized=None, read_https=None,
):
    if (type(username) is not str or not _USER.fullmatch(username)
            or not isinstance(api_key, str) or not _KEY.fullmatch(api_key)
            or type(limit) is not int or not 1 <= limit <= MAX_TRACKS):
        raise LastFmRecentUnavailable()
    data = _read_lastfm_json({
        "method": "user.getrecenttracks", "user": username, "api_key": api_key,
        "limit": limit, "page": 1,
    }, fetch_bytes, still_authorized=still_authorized, read_https=read_https)
    envelope = data.get("recenttracks")
    if type(envelope) is not dict:
        raise LastFmRecentUnavailable()
    meta = envelope.get("@attr")
    account = meta.get("user") if type(meta) is dict else None
    if (type(account) is not str or not _USER.fullmatch(account)
            or account.casefold() != username.casefold()):
        raise LastFmRecentUnavailable()
    tracks = envelope.get("track")
    if type(tracks) is not list or len(tracks) > limit + 1:
        raise LastFmRecentUnavailable()
    return data, meta, tracks


def read_lastfm_recent_summary(
    username: str,
    api_key: str,
    *,
    limit: int = MAX_TRACKS,
    now_seconds: int | None = None,
    fetch_bytes: Callable[[Request], bytes] | None = None,
    _fingerprint_key: bytes | None = None,
) -> LastFmRecentSummary | _ObservedPage:
    """Return aggregated last-page exposure without retaining any track details.

    `fetch_bytes` is a synthetic-test injection point; the production default
    does a single explicit HTTPS GET with the supplied key. This function has
    no scheduling behavior of its own.
    """
    try:
        if now_seconds is None:
            now_seconds = int(time.time())
        if type(now_seconds) is not int or not 946684800 <= now_seconds < 4102444800:
            raise LastFmRecentUnavailable()

        data, meta, tracks = _read_recent_tracks(username, api_key, limit, fetch_bytes)

        assessed = assess_lastfm_recent_pages([data])
        if (assessed.now_playing_observations > 1
                or assessed.resource_observations - assessed.now_playing_observations > limit):
            raise LastFmRecentUnavailable()
        total_text = meta.get("total")
        total = (int(total_text) if type(total_text) is str
                 and total_text.isascii() and total_text.isdecimal()
                 and len(total_text) <= 9 else None)
        fingerprints = set()
        newest = 0
        recent_24 = recent_7 = 0
        for item in tracks:
            marker = item.get("@attr")
            if type(marker) is dict and marker.get("nowplaying") == "true":
                continue
            date = item.get("date")
            second = _unix_second(date.get("uts")) if type(date) is dict else None
            if second is None or second > now_seconds + 600:
                continue
            newest = max(newest, second)
            age = now_seconds - second
            if 0 <= age <= 86400:
                recent_24 += 1
            if 0 <= age <= 604800:
                recent_7 += 1
                if _fingerprint_key is not None:
                    artist = item.get("artist")
                    artist = artist.get("#text") if type(artist) is dict else None
                    title = item.get("name")
                    if (type(artist) is str and artist.strip()
                            and type(title) is str and title.strip()):
                        identity = json.dumps(
                            ["lastfm_reported_scrobbles_unverified", artist, title, second],
                            ensure_ascii=True, separators=(",", ":"),
                        ).encode("ascii")
                        fingerprints.add(hmac.digest(_fingerprint_key, identity, hashlib.sha256))
        summary = LastFmRecentSummary(
            reported_scrobbles_total=total,
            observations=assessed.resource_observations,
            now_playing=assessed.now_playing_observations,
            timestamped_scrobbles=assessed.timestamped_scrobble_observations,
            missing_date=assessed.missing_date_observations,
            invalid_date=assessed.invalid_timestamp_observations,
            repeated_utc_seconds=assessed.repeated_timestamp_observations,
            last_24_hours=recent_24,
            last_7_days=recent_7,
            newest_age_hours=max(0, (now_seconds - newest) // 3600) if newest else None,
        )
        if _fingerprint_key is not None:
            return _ObservedPage(summary, frozenset(fingerprints))
        return summary
    except Exception:
        # Third-party exception and request repr may contain sensitive query
        # parameters, account names, track text, exact dates, or raw JSON.
        raise LastFmRecentUnavailable() from None


@dataclass(frozen=True, repr=False)
class _ObservedPage:
    """Internal only: opaque observations, never serialize to public status."""

    summary: LastFmRecentSummary
    fingerprints: frozenset[bytes]


def read_lastfm_observed_page(username, api_key, *, fingerprint_key, **kwargs):
    if type(fingerprint_key) is not bytes or len(fingerprint_key) < 32:
        raise LastFmRecentUnavailable()
    return read_lastfm_recent_summary(
        username, api_key, _fingerprint_key=fingerprint_key, **kwargs)
