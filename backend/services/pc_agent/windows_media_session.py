"""Windows browser playback evidence for HomeHub desktop agents.

Uses Global System Media Transport Controls (GSMTC) only on Windows. Imports of
the modular PyWinRT projection stay inside the async read so Linux/server and
ordinary test environments do not need desktop-only packages.
"""
from __future__ import annotations

import asyncio
import logging
import re
import sys
import time
import unicodedata
from typing import Optional

from backend.services.pc_agent.game_list import (
    BROWSER_PROCESSES,
    WATCHING_TITLE_KEYWORDS,
)

logger = logging.getLogger("home_hub.windows_media_session")

MEDIA_SESSION_TIMEOUT_SECONDS = 1.0
MEDIA_SESSION_CACHE_SECONDS = 1.0
AUDIO_ONLY_BROWSER_TITLE_KEYWORDS = ("youtube music",)
_NONPLAYING = frozenset({"paused", "opened", "closed", "stopped", "changing"})

# Do not use GSMTC playback_type as browser-video authority. A live Firefox
# YouTube probe on 2026-09-04 reported Music while genuine video was playing.
# Playback status is therefore combined with foreground video-site context.


def _normalized_title(title: str) -> str:
    """Match equivalent text without retaining foreground titles."""
    return unicodedata.normalize("NFC", " ".join(title.split())).casefold()


_SITE = "|".join(re.escape(site) for site in WATCHING_TITLE_KEYWORDS)
_SEPARATOR = r" [-\u2013\u2014|] "
_BROWSER_SUFFIX = re.compile(
    _SEPARATOR + r"(?:mozilla firefox|google chrome|brave|microsoft edge)(?: \(private browsing\))?$"
)
_SITE_SUFFIX = re.compile(_SEPARATOR + rf"({_SITE})$")
# A leading brand word can be the literal title of a document or search.
# Permit the service-specific Prime Video form, not generic brand prefixes.
_SITE_PREFIX = re.compile(r"^(prime video): ")


def _foreground_titles(window_title: str) -> tuple[set[str], bool]:
    """Complete title labels and whether the page has a recognized site decoration."""
    window = _normalized_title(window_title)
    page = _BROWSER_SUFFIX.sub("", window)
    titles = {window, page}
    site = None
    for label in (page, re.sub(r"^\(\d+\) ", "", page)):
        titles.add(label)
        match = _SITE_SUFFIX.search(label) or _SITE_PREFIX.match(label)
        if match:
            site = match.group(1)
            video = label[:match.start()] or label[match.end():]
            titles.add(video)
            if site in {"netflix", "hulu"}:
                titles.add(video.removeprefix("watch "))
    return titles - {""}, site is not None


def _browser_source(source: str, process: str) -> bool:
    stem = re.escape(process.removesuffix(".exe"))
    return re.search(rf"(?<![a-z0-9]){stem}(?![a-z0-9])", source.lower()) is not None


def browser_title_looks_like_video(
    process_name: Optional[str], window_title: Optional[str],
) -> bool:
    """Return whether foreground browser chrome supports video intent."""
    if process_name not in BROWSER_PROCESSES or not window_title:
        return False
    title_lower = _normalized_title(window_title)
    if any(keyword in title_lower for keyword in AUDIO_ONLY_BROWSER_TITLE_KEYWORDS):
        return False
    return any(keyword in title_lower for keyword in WATCHING_TITLE_KEYWORDS)


class WindowsMediaSessionProbe:
    """Short-lived cached GSMTC observations for browser playback truth."""

    def __init__(self) -> None:
        self._cache_at = float("-inf")
        self._cache: list[tuple[str, str, str]] = []

    @staticmethod
    async def _read_sessions() -> list[tuple[str, str, str]]:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as SessionManager,
        )

        manager = await asyncio.wait_for(
            SessionManager.request_async(),
            timeout=MEDIA_SESSION_TIMEOUT_SECONDS,
        )
        observations: list[tuple[str, str, str]] = []
        for session in manager.get_sessions():
            source = (session.source_app_user_model_id or "").lower()
            status = session.get_playback_info().playback_status.name.lower()
            media_title = ""
            try:
                properties = await asyncio.wait_for(
                    session.try_get_media_properties_async(),
                    timeout=MEDIA_SESSION_TIMEOUT_SECONDS,
                )
                media_title = (properties.title or "").strip()
            except Exception:
                pass
            observations.append((source, status, media_title))
        return observations

    def sessions(self) -> list[tuple[str, str, str]]:
        """Return a cached GSMTC snapshot; missing support fails closed."""
        now = time.monotonic()
        if now - self._cache_at < MEDIA_SESSION_CACHE_SECONDS:
            return self._cache
        if sys.platform != "win32":
            return []
        try:
            observations = asyncio.run(self._read_sessions())
        except (ImportError, ModuleNotFoundError):
            observations = []
        except Exception as exc:
            logger.debug("Windows media-session probe failed: %s", exc)
            observations = []
        self._cache = observations
        self._cache_at = now
        return observations

    def browser_playback_status(
        self,
        process_name: Optional[str],
        window_title: Optional[str],
    ) -> str:
        """Resolve GSMTC state for the foreground browser video page.

        "unmatched" means affirmative contrary evidence prevents uniquely
        attributing playback (wrong app, wrong title or conflicting states).
        A missing probe or unidentifiable session stays unavailable. Multiple
        untitled same-browser sessions stay ambiguous.
        """
        if not browser_title_looks_like_video(process_name, window_title):
            return "not_applicable"
        assert process_name is not None
        titles, has_video_site = _foreground_titles(window_title or "")
        all_sessions = self.sessions()
        sessions = [s for s in all_sessions if _browser_source(s[0], process_name)]
        if sessions:
            matches = [s for s in sessions if _normalized_title(s[2]) in titles]
            if matches:
                sessions = matches
            elif any(s[2] for s in sessions):
                return "unmatched"
            elif len(sessions) > 1:
                return "ambiguous"
            elif not has_video_site:
                # A keyword in ordinary work-page text cannot qualify a
                # single unnamed background session for playback or sleep.
                return "unmatched"
        else:
            # Only Firefox has a verified opaque-ID recovery path. Neither
            # another named app nor an opaque ID in a different foreground
            # browser is evidence for this tab.
            # The documented Firefox source has a 16-hex-digit app ID.
            # Keep titled reports from that family distinct from a missing
            # title, including when the user switches to another tab.
            opaque = [
                s for s in all_sessions
                if re.fullmatch(r"[0-9a-f]{16}", s[0].lower()) and s[2].strip()
            ]
            sessions = [s for s in opaque if _normalized_title(s[2]) in titles]
            if sessions and process_name != "firefox.exe":
                return "unmatched"
            if not sessions:
                named = [
                    title for src, _, title in all_sessions
                    if src.lower().endswith(".exe")
                    or any(_browser_source(src, app) for app in BROWSER_PROCESSES)
                ]
                # Neither a conflicting title nor a different identifiable
                # app is a probe outage. Unidentified or untitled opaque
                # sessions alone do not establish anything about this tab.
                if opaque or any(t.strip() for t in named) or (
                    named and len(named) == len(all_sessions)
                ):
                    return "unmatched"
                # A missing app ID cannot prove Playing or a foreground
                # pause. Preserve the previous screen veto for a reported
                # non-playing title contained in this window. Containment
                # is negative-only and cannot start or renew a session.
                window = _normalized_title(window_title or "")
                if any(
                    status in _NONPLAYING and title.strip()
                    and _normalized_title(title) in window
                    for _, status, title in all_sessions
                ):
                    return "unmatched"
                return "unavailable"

        statuses = {s[1] for s in sessions}
        # Changing is an observed transport transition, not a missing probe.
        if statuses - _NONPLAYING - {"playing"}:
            return "unavailable"
        return sessions[0][1] if len(statuses) == 1 else "unmatched"
