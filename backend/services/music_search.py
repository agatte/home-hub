"""Private, explicit owner search. A query or a detail view never operates the speaker."""
from __future__ import annotations

import asyncio
import math
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field

from backend.services import music_catalog_search as apple
from backend.services.hosting_music import refused, run_manual_music
from backend.services.music_selected_manual_execution import execute_selected_manual
from backend.services.music_selected_plan import (
    MAX_CATALOG_TRACKS, MAX_SELECTED_TRACKS, SelectedListeningPlan, _exact_song, _same_favorite,
)
from backend.services.music_session_service import MAX_TICKETS, TICKET_TTL
from backend.services.playlist_catalog import SonosFavoritesCatalog, VerifiedMusicCandidate


@dataclass(repr=False)
class _Page:
    owner: str
    expires: float
    items: tuple[apple.CatalogItem | VerifiedMusicCandidate, ...]
    parent: apple.CatalogItem | None = None
    group: int = 0
    used: set[int | str] = field(default_factory=set)


def _summary(item):
    if isinstance(item, VerifiedMusicCandidate):
        return {"kind": item.source, "title": item.title}
    return {"kind": item.kind, "title": item.title, "artist": item.artist, "album": item.album,
            "url": item.url}


def _group_size(parent, items):
    if parent is None:
        return 0
    if parent.kind == "artist":
        return min(len(items), MAX_SELECTED_TRACKS) if len(items) >= 2 else 0
    if len(items) <= MAX_CATALOG_TRACKS and apple.complete_album(parent, items):
        return len(items)
    return 0


class MusicSearch:
    """Keep only short-lived server results. Never persist searches, URLs or choices."""

    def __init__(self, state, *, clock=time.monotonic):
        self.state = state
        self.clock = clock
        self.pages: dict[str, _Page] = {}
        self._calls = deque()
        self._paused_until = 0.0
        self._suspect: dict[tuple[str, str], float] = {}

    def note_favorite(self, owner, identity, result):
        # Only a hint for the same owner. No names, URIs, queue inspection or
        # change to the candidate's authority, mapping or eligibility.
        if not owner or not identity:
            return
        key = owner, identity
        if result.get("status") == "started" and result.get("reason") == "advancing_playback_verified":
            self._suspect.pop(key, None)
        elif result.get("status") == "indeterminate" and result.get("reason") == "manual_queue_error_800":
            self._suspect.pop(key, None)
            if len(self._suspect) >= MAX_TICKETS:
                self._suspect.pop(next(iter(self._suspect)))
            until = self.clock() + TICKET_TTL
            self._suspect[key] = until

            def expire():
                if self._suspect.get(key) == until:
                    self._suspect.pop(key, None)

            asyncio.get_running_loop().call_later(TICKET_TTL, expire)

    def saved_hints(self, owner, items, catalog):
        # Only suggest a distinguishable pair in this result. Never use a
        # title for playback. The original selection and checks still apply.
        groups = defaultdict(list)
        hints = [{} for _ in items]
        now = self.clock()
        for i, item in enumerate(items):
            groups[" ".join(item.title.casefold().split())].append(i)
            remaining = self._suspect.get((owner, item.provider_id), 0) - now
            if remaining > 0:
                hints[i].update(needs_check=True, hint_seconds=math.ceil(remaining))
        for title, indices in groups.items():
            if len(indices) != 2 or catalog.saved_title_counts[title] != 2:
                continue
            i, j = indices
            a, b = items[i], items[j]
            if (a.uri == b.uri or a.provider_id == b.provider_id
                    or catalog.saved_uri_counts[a.uri] != 1 or catalog.saved_uri_counts[b.uri] != 1):
                continue
            for src, dst in ((i, j), (j, i)):
                if not hints[dst].get("needs_check") and (
                    items[src].source != items[dst].source or hints[src].get("needs_check")
                ):
                    hints[src]["alternative"] = items[dst].source
                    if hints[src].get("needs_check"):
                        hints[dst]["possible_match"] = True
        return hints

    def _prune(self):
        now = self.clock()
        self.pages = {key: page for key, page in self.pages.items() if now < page.expires}

    def _expire(self, token):
        # Drop the page even when the owner closes Music and never comes back.
        self.pages.pop(token, None)

    def _retry_after(self):
        # One allowance across clients and Apple operations. Sonos is independent.
        now = self.clock()
        while self._calls and self._calls[0] <= now - 60:
            self._calls.popleft()
        until = max(self._paused_until, self._calls[0] + 60 if len(self._calls) >= 18 else 0)
        return max(0, math.ceil(until - now))

    async def _apple(self, operation, *args, authorized):
        if self._retry_after():
            raise apple.CatalogLimited()
        self._calls.append(self.clock())
        try:
            return await asyncio.wait_for(operation(*args, still_authorized=authorized), timeout=15)
        except apple.CatalogLimited:
            self._paused_until = self.clock() + 60
            raise
        except TimeoutError:
            raise apple.CatalogUnavailable() from None

    def _page(self, token, owner, authorized):
        self._prune()
        page = self.pages.get(token)
        return page if page and owner and page.owner == owner and authorized() else None

    async def browse(self, owner, authorized, *, term="", kind="", token=None, index=None):
        if not owner or not authorized():
            return refused("owner_required")
        parent = None
        try:
            if token is not None:
                current = self._page(token, owner, authorized)
                if not current or type(index) is not int or not 0 <= index < len(current.items):
                    return refused("selection_expired")
                parent = current.items[index]
                if not isinstance(parent, apple.CatalogItem) or parent.kind not in {"album", "artist"}:
                    return refused("choice_not_visible")
                items = await self._apple(apple.lookup, parent, authorized=authorized)
                if self._page(token, owner, authorized) is not current:
                    return refused("selection_expired")
            elif kind == "playlist":
                speaker = getattr(self.state, "sonos", None)
                if not speaker or not speaker.connected or speaker.breaker_open:
                    return refused("sonos_unavailable")
                catalog = SonosFavoritesCatalog(speaker)
                saved = await catalog.search(object(), limit=10000)
                terms = term.casefold().split()
                items = tuple(item for item in saved if item.source in {"playlist", "favorite"}
                              and all(word in item.title.casefold() for word in terms))
                items = items[:100]
                if not items and not saved:
                    return refused("sonos_list_empty")
            else:
                items = await self._apple(apple.search, term, kind, authorized=authorized)
        except apple.CatalogLimited:
            return {**refused("catalog_limited"), "retry_after": self._retry_after()}
        except apple.CatalogUnavailable:
            return refused("catalog_unavailable")
        if not authorized():
            return refused("owner_required")
        if not items:
            return {"status": "empty", "items": []}
        self._prune()
        if len(self.pages) >= MAX_TICKETS:
            self.pages.pop(next(iter(self.pages)))
        receipt = secrets.token_urlsafe(32)
        group = _group_size(parent, items)
        self.pages[receipt] = _Page(owner, self.clock() + TICKET_TTL, items, parent, group)
        asyncio.get_running_loop().call_later(TICKET_TTL, self._expire, receipt)
        summaries = [_summary(item) for item in items]
        if token is None and kind == "playlist":
            for row, hint in zip(summaries, self.saved_hints(owner, items, catalog)):
                row.update(hint)
        return {"status": "ready", "token": receipt, "expires_in": TICKET_TTL,
                "items": summaries, "group_size": group}

    async def _song_plan(self, shown, source, authorized):
        fresh = await self._apple(apple.lookup, source, authorized=authorized)
        count = len(shown) if source.kind == "song" else _group_size(source, fresh)
        if count != len(shown) or fresh[:count] != shown:
            return None
        catalog = self.state.music_apple_catalog
        verified = []
        for item in shown:
            key = ("itunes_search", item.identity)
            tracks = await catalog.resolve_tracks(item.artist, [{
                "provider": key[0], "provider_id": item.identity, "track_name": item.title,
                "artist_name": item.artist, "album_name": item.album, "external_url": item.url,
            }])
            candidate = tracks.get(key)
            if not candidate or not _exact_song(candidate, item.identity, item.title, item.artist):
                return None
            verified.append(candidate)
        key = "catalog_selection:" + ",".join(item.identity for item in shown)
        return SelectedListeningPlan(key, "catalog_selection", "owner_search", tuple(verified))

    async def play(self, owner, authorized, token, index, *, queue_only=False):
        page = self._page(token, owner, authorized)
        if page is None:
            return refused("selection_expired")
        if not queue_only and index == "group" and page.group and page.parent:
            source = page.parent
            shown = page.items[:page.group]
        elif type(index) is int and 0 <= index < len(page.items):
            source = page.items[index]
            if isinstance(source, apple.CatalogItem) and source.kind != "song":
                return refused("choice_not_visible")
            shown = (source,)
        else:
            return refused("choice_not_visible")
        # Play and Add share a single use, consumed before the first await.
        if index in page.used:
            return refused("selection_used")
        page.used.add(index)
        speaker = getattr(self.state, "sonos", None)
        if speaker is None or not speaker.connected or speaker.device is None:
            return refused("sonos_unavailable")
        device = speaker.device
        catalog = getattr(self.state, "music_apple_catalog", None)
        plan = None

        def active():
            return (self.clock() < page.expires and self.pages.get(token) is page
                    and speaker is self.state.sonos and speaker.device is device and authorized()
                    and catalog is getattr(self.state, "music_apple_catalog", None))

        async def prepare(current):
            nonlocal plan
            if isinstance(source, VerifiedMusicCandidate):
                saved = await SonosFavoritesCatalog(speaker).get_by_identity(source.provider, source.provider_id)
                if not saved or not _same_favorite(source, saved):
                    return "favorite_changed"
                plan = SelectedListeningPlan(
                    "sonos_favorite:" + saved.provider_id, "favorite", "owner_search", (saved,),
                )
            else:
                try:
                    if (catalog is None or catalog._sonos is not speaker
                            or not catalog.playback_verified):
                        return "catalog_speaker_unverified"
                    plan = await self._song_plan(shown, source, current)
                except apple.CatalogLimited:
                    return "catalog_limited"
                except apple.CatalogUnavailable:
                    return "catalog_unavailable"
                if not plan:
                    return "catalog_changed"
            return None

        async def start(sonos, current, ceiling):
            result, _ = await execute_selected_manual(
                sonos, plan, still_current=current, ceiling=ceiling,
                single_song=type(index) is int and plan.kind == "catalog_selection", queue_only=queue_only,
            )
            return {"status": result.status, "reason": result.reason}

        result = await run_manual_music(self.state, active, start, prepare=prepare)
        if isinstance(source, VerifiedMusicCandidate) and authorized():
            self.note_favorite(owner, source.provider_id, result)
        if result["status"] == "indeterminate":
            self.pages.pop(token, None)
        if result["reason"] == "catalog_limited":
            result["retry_after"] = self._retry_after()
        return result
