"""Order a fresh, server-generated Gaming preview. Never grant playback authority."""
from collections import Counter, deque
from collections.abc import Callable

from backend.services.playlist_catalog import AppleMusicShareCatalog

_THEMES = ('league', 'rust', 'valheim')


def _name(value):
    return value.strip().casefold() if isinstance(value, str) else ""


def _song_id(value):
    return isinstance(value, str) and value.isascii() and value.isdigit()


def _playable(track):
    if not (
        isinstance(track, dict)
        and track.get("provider") == AppleMusicShareCatalog.provider_name
        and _song_id(track.get("provider_id"))
        and track.get("catalog_verified") is True
        and track.get("playback_capability") == "supported"
        and track.get("playback_adapter") == AppleMusicShareCatalog.playback_adapter_name
        and track.get("playback_reason") == "provider_exact_match"
        and track.get("taste_classification") != "rejected"
        and _name(track.get("artist_name"))
        and _name(track.get("track_name"))
    ):
        return False
    from backend.services.sonos_service import SonosService

    try:
        canonical = SonosService._canonical_apple_music_share_link(track.get("playback_reference"))
    except Exception:
        return False
    return canonical == "song:" + track["provider_id"]


def _tracks(preview):
    if not isinstance(preview, dict) or preview.get("status") != "shadow_ready":
        return
    discovery = preview.get("discovery", preview)
    if not isinstance(discovery, dict) or discovery.get("mode") != "gaming":
        return
    if discovery.get("status") != "shadow_ready":
        return
    intent = None
    if "discovery" in preview:
        context = preview.get("live_context")
        if not isinstance(context, dict) or context.get("status") != "active":
            return
        if context.get("consumer") != "gaming":
            return
        intent = context.get("semantic_request")
        if intent not in _THEMES:
            return
    for cluster in discovery.get("clusters") or ():
        if not isinstance(cluster, dict) or cluster.get("artist_classification") == "rejected":
            continue
        if cluster.get("semantic_source") != "lastfm_track_tags":
            continue
        theme = cluster.get("semantic_intent")
        if theme not in _THEMES or (intent and theme != intent):
            continue
        artist = _name(cluster.get("artist_name"))
        for track in cluster.get("tracks") or ():
            if _playable(track) and _name(track["artist_name"]) == artist:
                yield track


class GameMusicRotation:
    """Keep the last 36 confirmed plays across sessions. Previewing is read-only."""

    def __init__(self, history=None):
        self._plays = deque(maxlen=36)
        if isinstance(history, list):
            for row in history[-self._plays.maxlen:]:
                if isinstance(row, dict) and _song_id(row.get("id")) and _name(row.get("artist")):
                    self._plays.append((row["id"], _name(row["artist"]), row.get("launch") is True))

    def history(self) -> list[dict]:
        return [{"id": song, "artist": artist, "launch": launch}
                for song, artist, launch in self._plays]

    def record(self, track: dict, *, launch: bool = True) -> None:
        """Call after a confirmed start. Mark later confirmed queue tracks launch=False."""
        if _playable(track):
            self._plays.append((track["provider_id"], _name(track["artist_name"]), launch))

    def select(
        self, preview: dict, *, limit: int = 6, eligible: Callable[[dict], bool] | None = None,
    ) -> list[dict]:
        """Return original eligible tracks in play order. Caller rechecks before acting."""
        songs, artists, starts = {}, {}, {}
        for pos, (song, artist, launch) in enumerate(self._plays):
            songs[song] = artists[artist] = pos
            if launch:
                starts[song] = pos

        pool = {}
        for track in _tracks(preview):
            if eligible is None or eligible(track) is True:
                pool.setdefault(track["provider_id"], track)

        counts = Counter()
        result = []

        def priority(song):
            artist = _name(pool[song]["artist_name"])
            # Prefer fresh songs. Rotate openers even when a whole queue has played.
            # Within each round spread artists, retaining discovery order for ties.
            return (
                song in songs,
                not result and bool(self._plays) and song == self._plays[-1][0],
                starts.get(song, -1) if not result else -1,
                counts[artist],
                artists.get(artist, -1),
                songs.get(song, -1),
            )

        while pool and len(result) < limit:
            track = pool.pop(min(pool, key=priority))
            artist = _name(track["artist_name"])
            counts[artist] += 1
            artists[artist] = len(self._plays) + len(result)
            result.append(track)
        return result
