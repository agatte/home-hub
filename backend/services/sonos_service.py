"""
Sonos speaker service — wraps SoCo for local UPnP control.
"""
import asyncio
import hashlib
import logging
import random
import re
import time
from contextlib import nullcontext
from datetime import datetime, timezone
from urllib.parse import urljoin
from typing import TYPE_CHECKING, Any, Callable, Optional

from backend.config import settings
from backend.services.circuit_breaker import CircuitBreaker, CircuitBreakerOpen
from backend.services.music_queue_identity import selected_apple_source
from backend.services.music_learning_provenance import (
    capture_owned_music_session,
)

if TYPE_CHECKING:
    # Avoid runtime import cost — automation_engine pulls in
    # light_state_calculator + effect_manager, which is heavier than this
    # module needs at load time. String-annotated below.
    from soco import SoCo
    from soco.snapshot import Snapshot
    from backend.services.automation_engine import AutomationEngine
    from backend.services.event_logger import EventLogger
    from backend.services.heartbeat import HeartbeatRegistry

logger = logging.getLogger("home_hub.sonos")

STATUS_FRESHNESS_SECONDS = 10.0
ASSISTED_FINAL_BUDGET_SECONDS = 3.0
ASSISTED_START_VERIFY_SECONDS = 6.0
ASSISTED_START_POLL_SECONDS = 0.25
ASSISTED_START_SAMPLE_BUDGET_SECONDS = 1.0
ASSISTED_START_MIN_ADVANCE_SECONDS = 1.0

_AUDIO_OWNERSHIP_PROOF_KEYS = (
    "queue_uid",
    "queue_update_id",
    "queue_size",
    "queue_first_item_hash",
    "play_mode",
    "transport_state",
    "current_uri",
    "queue_track",
    "queue_track_uri",
)

_PLAYBACK_OWNERSHIP_PROOF_KEYS = (
    *_AUDIO_OWNERSHIP_PROOF_KEYS,
    "volume",
    "mute",
)

_SOURCE_TRANSPORT_PROOF_KEYS = _AUDIO_OWNERSHIP_PROOF_KEYS


# play_uri() makes the speaker fetch arbitrary URLs. Keep generic URL
# playback deliberately narrow so callers cannot use the speaker as an SSRF
# probe. The generic source is HomeHub-local TTS/static audio; admin-curated
# ambient internet streams are admitted separately by exact URL below.
_ALLOWED_PLAY_URI_PATTERNS: tuple[re.Pattern, ...] = (
    re.compile(
        rf"^http://{re.escape(settings.LOCAL_IP)}(:\d+)?/",
        re.IGNORECASE,
    ),
)

# Exact-URL allowlist for admin-curated ambient internet-radio streams.
# Nature-stream hostnames are unpredictable (Shoutcast/Icecast CDN hosts on
# odd ports, sometimes raw IPs), so widening the host-pattern allowlist would
# open SSRF surface. Instead the AmbientSoundService registers the exact set
# of stream URLs from its (admin-edited) library via register_allowed_stream_uris;
# only those precise URLs are playable. Membership is exact-match, not prefix.
_ALLOWED_STREAM_URIS: set[str] = set()


def _confirmed_unmuted(response: Any) -> bool:
    """An absent or malformed UPnP result cannot authorize playback."""
    if not isinstance(response, dict):
        return False
    mute = response.get("CurrentMute")
    return mute is False or mute == "0" or (type(mute) is int and mute == 0)


def _absolute_album_art_url(album_art: str, device_ip: Optional[str]) -> str:
    """Turn Sonos relative album-art paths into browser-loadable URLs."""
    if not album_art:
        return ""
    if album_art.startswith(("http://", "https://")):
        return album_art
    if not device_ip:
        return album_art
    return urljoin(f"http://{device_ip}:1400", album_art)


def register_allowed_stream_uris(uris: set[str]) -> None:
    """Replace the curated ambient-stream allowlist (exact-match URLs).

    Called by AmbientSoundService on config load and on every stream-library
    change. SSRF-safe: only the precise URLs the admin curated become playable
    — no host/prefix widening.
    """
    global _ALLOWED_STREAM_URIS
    _ALLOWED_STREAM_URIS = set(uris)


def is_allowed_play_uri(uri: str) -> bool:
    """True if a URI is on the allowlist for sonos.play_uri().

    Enforced inside ``play_uri`` as defense-in-depth so every current or
    future caller remains constrained even if it forgets to pre-validate.

    Accepts locally-served assets (LOCAL_IP) and exact-match members of the
    curated ambient-stream allowlist. Promotional catalog preview hosts are
    intentionally not generic playback sources.
    """
    if not uri:
        return False
    if uri in _ALLOWED_STREAM_URIS:
        return True
    return any(p.match(uri) for p in _ALLOWED_PLAY_URI_PATTERNS)


class SonosService:
    """
    Controls a Sonos speaker via local UPnP using the SoCo library.

    Auto-discovers speakers on the network or uses a specified IP.
    Polls now-playing state and pushes changes to WebSocket clients.
    """

    def __init__(self, sonos_ip: Optional[str] = None) -> None:
        self._sonos_ip = sonos_ip
        self._device = None
        self._connected = False
        self._last_status: Optional[dict] = None
        self._last_successful_status: Optional[dict[str, Any]] = None
        self._last_successful_status_at: Optional[datetime] = None
        # Off-dashboard skip emitter — physical buttons, Alexa, Sonos app
        # don't route through main.py:_handle_sonos_command, so skips
        # initiated outside the dashboard were invisible to the bandit
        # until 2026-05-25. attach_event_logger() wires these in
        # post-bootstrap; poll_state_loop emits event_type="skip" with
        # the prior track's title when title changes mid-track.
        self._event_logger = None
        self._automation = None
        self._audio_ownership = None
        # Favorites/playlists cache (5-min TTL)
        self._favorites_cache: Optional[list] = None
        # Raw SoCo favorite objects, parallel to _favorites_cache, needed so
        # play_favorite can call add_to_queue with the original DidlObject
        # (which carries the DIDL metadata Sonos requires for cloud containers).
        self._favorites_objects_cache: Optional[list] = None
        self._favorites_cache_time: float = 0
        self._playlists_cache: Optional[list] = None
        self._playlists_cache_time: float = 0
        self._CACHE_TTL: float = 300.0
        self._heartbeat = None  # HeartbeatRegistry, set via set_heartbeat_registry
        # SoCo / UPnP calls go through this breaker so a slow speaker
        # can't wedge the polling loop or REST handlers indefinitely.
        # 5s call_timeout — Sonos is normally <200ms locally, but SoCo's
        # transport-info call has been observed to hang briefly during
        # speaker firmware updates.
        self._breaker = CircuitBreaker(
            name="sonos", failure_threshold=3, cooldown_seconds=30.0, call_timeout=5.0
        )
        # Ownership evidence reads are composite sync UPnP calls. A caller-level
        # timeout must not start another thread while the first read is still
        # physically running, so all callers share one settled in-flight task.
        self._playback_evidence_read_task: Optional[asyncio.Task] = None

    def set_heartbeat_registry(self, registry: "HeartbeatRegistry") -> None:
        """Inject the heartbeat registry (called from lifespan)."""
        self._heartbeat = registry

    def attach_event_logger(
        self,
        event_logger: "EventLogger",
        automation: "AutomationEngine",
    ) -> None:
        """Wire post-bootstrap dependencies for off-dashboard skip emission.

        Called from bootstrap.py once both event_logger and automation
        engine are constructed. Until called, poll_state_loop's skip-
        detection branch no-ops — services that don't attach (tests,
        partial-bootstrap probes) preserve the prior behavior.
        """
        self._event_logger = event_logger
        self._automation = automation

    def attach_audio_ownership(self, audio_ownership) -> None:
        """Wire the shared ownership authority for off-dashboard takeover."""
        self._audio_ownership = audio_ownership

    @property
    def breaker(self) -> CircuitBreaker:
        """Expose the breaker so /health can snapshot its state."""
        return self._breaker

    @property
    def breaker_open(self) -> bool:
        """True when the breaker is fast-failing — distinct from ``connected``.

        Mirror of ``HueService.breaker_open``; see that property for the
        full rationale. Route handlers should 503 on this so clients can
        distinguish "speaker temporarily unavailable" (retry-worthy) from
        "speaker errored on the request" (don't retry).

        Half-open returns False — the next call probes and may succeed.
        """
        return self._breaker.state == CircuitBreaker.OPEN

    async def _safe_call(
        self,
        fn,
        *args,
        call_timeout: float | None = None,
        **kwargs,
    ):
        """Run a sync SoCo read/call in a thread under the circuit breaker."""
        return await self._breaker.call(
            asyncio.to_thread,
            fn,
            *args,
            call_timeout=call_timeout,
            **kwargs,
        )

    @staticmethod
    async def _settled_thread_call(fn, *args, **kwargs):
        """Do not report cancellation until the underlying sync write has settled.

        asyncio.to_thread cannot cancel an already-running SoCo call. For
        ownership-sensitive mutations, returning on timeout/cancellation would
        let the authority lock go while that stale thread could still finish.
        Shield the worker and defer cancellation until the sync operation exits.
        """
        worker = asyncio.create_task(asyncio.to_thread(fn, *args, **kwargs))
        cancelled = False
        while not worker.done():
            try:
                await asyncio.shield(worker)
            except asyncio.CancelledError:
                cancelled = True
                task = asyncio.current_task()
                if task is not None and hasattr(task, "uncancel"):
                    task.uncancel()
                continue
            except Exception:
                # The worker has settled with an error. Consume it below so
                # deferred cancellation still wins over the device exception.
                break
        try:
            result = worker.result()
        except BaseException:
            if cancelled:
                raise asyncio.CancelledError
            raise
        if cancelled:
            raise asyncio.CancelledError
        return result

    async def _safe_mutation_call(
        self, fn, *args, call_timeout: float | None = None, **kwargs,
    ):
        """Run a sync Sonos mutation without releasing ownership early."""
        return await self._breaker.call(
            self._settled_thread_call,
            fn,
            *args,
            call_timeout=call_timeout,
            **kwargs,
        )

    @property
    def connected(self) -> bool:
        """Whether a Sonos speaker has been found."""
        return self._connected

    @property
    def device(self):
        """The underlying SoCo device object."""
        return self._device

    def _prepare_evidence_sync(self):
        import xml.etree.ElementTree as ET
        evidence = self._queue_ownership_evidence_sync()
        queue = self._device.contentDirectory.Browse([
            ('ObjectID', 'Q:0'), ('BrowseFlag', 'BrowseDirectChildren'),
            ('Filter', '*'), ('StartingIndex', 0), ('RequestedCount', 1), ('SortCriteria', '')])
        if (queue.get('TotalMatches') is None or not queue.get('UpdateID')
                or int(queue['TotalMatches']) != evidence['queue_size']
                or str(queue['UpdateID']) != evidence['queue_update_id']):
            raise ValueError('Unknown or changing queue')
        position = self._device.avTransport.GetPositionInfo([('InstanceID', 0)])
        media = self._device.avTransport.GetMediaInfo([('InstanceID', 0)])
        if (not {'CurrentURI', 'CurrentURIMetaData'}.issubset(media)
                or not {'TrackURI', 'TrackMetaData'}.issubset(position)):
            raise ValueError('Unknown source metadata')
        if (str(position.get('TrackURI') or '') != evidence['queue_track_uri']
                or str(media.get('CurrentURI') or '') != evidence['current_uri']):
            raise ValueError('Changing source')
        evidence['media_metadata'] = str(media.get('CurrentURIMetaData') or '')
        metadata = str(position.get('TrackMetaData') or '')
        evidence['metadata'] = metadata
        evidence['coordinator'] = self._device.is_coordinator is True
        evidence['mute'] = bool(self._device.mute)
        evidence['volume'] = int(self._device.volume)
        root = ET.fromstring(metadata) if metadata else None
        evidence['title'] = next((node.text or '' for node in root.iter()
                                 if node.tag.endswith('}title')), '') if root is not None else ''
        return evidence

    async def get_prepare_evidence(self):
        if not self.connected:
            return None
        try:
            return await self._safe_mutation_call(self._prepare_evidence_sync)
        except Exception:
            return None

    async def clamp_prepared_volume(self, device, expected, target, still_current):
        """Attempt one downward write only with exact source and readback proof."""
        attempted = False

        def clamp():
            nonlocal attempted
            try:
                if (self.device is not device or not isinstance(expected, dict)
                        or type(expected.get('volume')) is not int
                        or type(target) is not int or not 0 < target < expected['volume'] <= 100
                        or expected.get('coordinator') is not True or expected.get('mute') is not False
                        or expected.get('transport_state') not in {'STOPPED', 'NO_MEDIA_PRESENT'}
                        or expected.get('play_mode') != 'NORMAL'
                        or self._prepare_evidence_sync() != expected
                        or self.device is not device or not still_current()):
                    return {'status': 'refused', 'reason': 'volume_cap_evidence_changed'}
                attempted = True
                device.volume = target
                if (self.device is device and still_current()
                        and self._prepare_evidence_sync() == dict(expected, volume=target)
                        and self.device is device and still_current()):
                    return {'status': 'ready', 'reason': 'volume_cap_verified'}
            except Exception:
                pass
            return {'status': 'indeterminate' if attempted else 'refused',
                    'reason': 'volume_cap_unverified' if attempted else 'volume_cap_evidence_unavailable'}

        try:
            return await self._safe_mutation_call(clamp)
        except Exception:
            return {'status': 'indeterminate' if attempted else 'refused',
                    'reason': 'volume_cap_unverified' if attempted else 'volume_cap_evidence_unavailable'}

    async def set_selected_play_volume(
        self, device, expected, target, still_current, *, expected_play_mode="NORMAL",
    ):
        """One verified volume adjustment for a manually admitted selected Play.

        The caller must hold manual audio authority throughout this operation.
        This primitive neither grants authority nor unmutes the device.
        """
        from backend.services.music_manual_policy import selected_play_volume
        from backend.services.music_queue_identity import same_manual_source

        attempted = False

        def adjust():
            nonlocal attempted
            try:
                if (self.device is not device or not isinstance(expected, dict)
                        or expected.get('coordinator') is not True
                        or expected.get('mute') is not False
                        or expected.get('play_mode') != expected_play_mode
                        or (expected_play_mode != 'NORMAL' and expected.get('volume') <= target)
                        or expected.get('transport_state') not in {
                            'PLAYING', 'PAUSED_PLAYBACK', 'STOPPED', 'NO_MEDIA_PRESENT'}
                        or selected_play_volume(expected.get('volume'), target) != target
                        or expected.get('volume') == target
                        or not still_current()
                        or not same_manual_source(expected, self._prepare_evidence_sync())
                        or self.device is not device or not still_current()):
                    return {'status': 'refused', 'reason': 'volume_source_changed'}
                attempted = True
                device.volume = target
                if (self.device is device and still_current()
                        and same_manual_source(dict(expected, volume=target), self._prepare_evidence_sync())
                        and self.device is device and still_current()):
                    return {'status': 'ready', 'reason': 'volume_verified'}
            except Exception:
                pass
            return {'status': 'indeterminate' if attempted else 'refused',
                    'reason': 'volume_unverified' if attempted else 'volume_evidence_unavailable'}

        try:
            return await self._safe_mutation_call(adjust)
        except Exception:
            return {'status': 'indeterminate' if attempted else 'refused',
                    'reason': 'volume_unverified' if attempted else 'volume_evidence_unavailable'}

    @staticmethod
    def prepare_unloaded(evidence):
        return bool(evidence and evidence.get('coordinator') is True
                    and evidence.get('queue_size') == 0
                    and evidence.get('queue_update_id')
                    and evidence.get('play_mode') == 'NORMAL'
                    and evidence.get('mute') is False
                    and isinstance(evidence.get('volume'), int)
                    and evidence['volume'] > 0
                    and evidence.get('transport_state') in {'STOPPED', 'NO_MEDIA_PRESENT'}
                    and not evidence.get('current_uri')
                    and not evidence.get('queue_track_uri')
                    and not evidence.get('media_metadata')
                    and not evidence.get('metadata') and not evidence.get('title'))

    @staticmethod
    def prepare_eligible(evidence):
        from urllib.parse import urlsplit
        if not evidence:
            return False
        # Explicitly supported nonqueue music transports only. Unknown sources abstain.
        return (evidence.get('coordinator') is True
                and evidence.get('queue_size') == 0
                and bool(evidence.get('queue_update_id'))
                and evidence.get('play_mode') == 'NORMAL'
                and evidence.get('mute') is False
                and isinstance(evidence.get('volume'), int)
                and evidence['volume'] > 0
                and evidence.get('transport_state') == 'PAUSED_PLAYBACK'
                and bool(evidence.get('title'))
                and bool(evidence.get('queue_track_uri'))
                and not evidence['queue_track_uri'].lower().startswith(
                    ('x-rincon:', 'x-rincon-queue:', 'x-rincon-stream:', 'x-sonos-htastream:'))
                and urlsplit(evidence.get('current_uri', '')).scheme in
                    {'x-sonos-http', 'x-sonosapi-stream', 'x-sonosapi-hls',
                     'x-sonosapi-radio'})

    @staticmethod
    def _stopped_http_music_metadata_matches(metadata, source_uri):
        """Bind an HTTP source to its own DIDL music-track resource.

        HTTP by itself is not a source category. A stale title, unrelated
        metadata, or an arbitrary network stream must not allow an unload.
        """
        import xml.etree.ElementTree as ET

        if (not isinstance(metadata, str) or not metadata
                or len(metadata) > 65536):
            return False
        try:
            root = ET.fromstring(metadata)
        except ET.ParseError:
            return False
        for item in root.iter():
            if item.tag.rsplit('}', 1)[-1] != 'item':
                continue
            children = list(item)
            classes = [(child.text or '').strip() for child in children
                       if child.tag.rsplit('}', 1)[-1] == 'class']
            if classes != ['object.item.audioItem.musicTrack']:
                continue
            for child in children:
                if (child.tag.rsplit('}', 1)[-1] != 'res'
                        or (child.text or '').strip() != source_uri):
                    continue
                protocol = child.attrib.get('protocolInfo', '').split(':', 3)
                if (len(protocol) == 4
                        and protocol[0].lower() == 'http-get'
                        and protocol[2].lower().startswith('audio/')):
                    return True
        return False

    @staticmethod
    def prepare_stopped_eligible(evidence):
        """Allow explicit discard only for a stable, empty-queue stopped music source.

        STOPPED alone, stale metadata and unknown/non-music transports never
        establish source identity. This is only an eligibility predicate; it
        performs no device reads or writes and grants no playback authority.
        """
        from urllib.parse import urlsplit

        if not isinstance(evidence, dict):
            return False
        if not (evidence.get('coordinator') is True
                and type(evidence.get('queue_size')) is int
                and evidence['queue_size'] == 0
                and bool(evidence.get('queue_uid'))
                and bool(evidence.get('queue_update_id'))
                and evidence.get('play_mode') == 'NORMAL'
                and evidence.get('mute') is False
                and type(evidence.get('volume')) is int
                and evidence['volume'] > 0
                and evidence.get('transport_state') == 'STOPPED'):
            return False
        track_uri = evidence.get('queue_track_uri')
        current_uri = evidence.get('current_uri')
        if not isinstance(track_uri, str) or not isinstance(current_uri, str):
            return False
        if not current_uri:
            return False
        # An empty track URI or absent title is normal on some stopped speakers.
        # The transport's independently re-read CurrentURI must identify the source.
        if track_uri.lower().startswith((
                'x-rincon:', 'x-rincon-queue:', 'x-rincon-stream:',
                'x-sonos-htastream:')):
            return False
        try:
            source = urlsplit(current_uri)
        except ValueError:
            return False
        if source.scheme == 'http':
            # The observed stopped source uses direct HTTP for a music track.
            # Only trust it when CurrentURI, TrackURI, and an audio DIDL
            # resource all identify the exact same track. Never allow generic
            # HTTP streams, host-only URLs, or stale unrelated metadata.
            return (bool(source.netloc) and bool(source.path.strip('/ '))
                    and track_uri == current_uri
                    and SonosService._stopped_http_music_metadata_matches(
                        evidence.get('metadata'), current_uri))
        return (source.scheme in {'x-sonos-http', 'x-sonosapi-stream',
                                  'x-sonosapi-hls', 'x-sonosapi-radio'}
                and bool(source.path.strip('/ ')))

    @staticmethod
    def prepare_ineligible_reason(evidence):
        """Explain a refusal using only opaque codes; never grant authority or read devices."""
        from urllib.parse import urlsplit

        if not isinstance(evidence, dict) or not evidence:
            return 'source_evidence_unavailable'
        queue_size = evidence.get('queue_size')
        if (type(queue_size) is not int or queue_size < 0
                or not evidence.get('queue_update_id')):
            return 'source_queue_evidence_unavailable'
        if queue_size > 0:
            return 'source_queue_not_empty'
        if evidence.get('coordinator') is False:
            return 'source_not_coordinator'
        transport = evidence.get('transport_state')
        if transport == 'PLAYING':
            return 'source_playing'
        if transport == 'STOPPED' and any(evidence.get(key) for key in (
                'current_uri', 'queue_track_uri', 'title', 'metadata', 'media_metadata')):
            # Diagnostic only: prove all other stopped-source conditions with a
            # synthetic nonzero volume. Do not change eligibility or evidence.
            if (type(evidence.get('volume')) is int
                    and evidence['volume'] == 0
                    and SonosService.prepare_stopped_eligible({
                        **evidence, 'volume': 1})):
                return 'source_volume_zero'
            return 'source_stopped_but_loaded'
        if evidence.get('play_mode') not in (None, 'NORMAL'):
            return 'source_play_mode_not_normal'
        if evidence.get('mute') is True:
            return 'source_muted'
        if type(evidence.get('volume')) is int and evidence['volume'] == 0:
            return 'source_volume_zero'
        if transport == 'PAUSED_PLAYBACK':
            track_uri = evidence.get('queue_track_uri')
            if not track_uri or not evidence.get('title'):
                return 'source_missing_track_details'
            current_uri = evidence.get('current_uri', '')
            if not isinstance(track_uri, str) or not isinstance(current_uri, str):
                return 'source_not_eligible'
            try:
                scheme = urlsplit(current_uri).scheme
            except ValueError:
                return 'source_unsupported_transport'
            if (track_uri.lower().startswith((
                    'x-rincon:', 'x-rincon-queue:', 'x-rincon-stream:', 'x-sonos-htastream:'))
                    or scheme not in {'x-sonos-http', 'x-sonosapi-stream',
                                      'x-sonosapi-hls', 'x-sonosapi-radio'}):
                return 'source_unsupported_transport'
        return 'source_not_eligible'

    def _prepare_if_unchanged_sync(self, expected, still_allowed):
        def result(status, reason):
            return {'status': status, 'reason': reason}

        def matches(sample, stopped=False):
            if not stopped:
                return sample == expected
            # Stop can reset position and track number without changing the source.
            # Keep queue/source/metadata equality before issuing any unload.
            volatile = {'transport_state', 'position', 'duration', 'queue_track'}
            return (sample.get('transport_state') == 'STOPPED'
                    and all(sample.get(key) == value for key, value in expected.items()
                            if key not in volatile))

        fresh = self._prepare_evidence_sync()
        paused = self.prepare_eligible(fresh)
        stopped = self.prepare_stopped_eligible(fresh)
        if not (paused or stopped) or not matches(fresh) or not still_allowed():
            return result('refused', 'source_or_authority_changed')
        if paused:
            # Preserve the existing supported paused-source flow.
            self._device.avTransport.Stop([('InstanceID', 0)])
            # Sonos-app races cannot be atomically fenced by HomeHub's lock.
            fresh = self._prepare_evidence_sync()
            if not matches(fresh, stopped=True) or not still_allowed():
                return result('not_ready', 'changed_after_stop')
        else:
            # The source is already stopped; never Stop/Play as a workaround.
            # Recheck the exact transport/queue/source immediately before unload.
            # External Sonos controllers have no device-side atomic compare-and-set.
            fresh = self._prepare_evidence_sync()
            if (not self.prepare_stopped_eligible(fresh)
                    or not matches(fresh) or not still_allowed()):
                return result('refused', 'source_or_authority_changed')
        self._device.avTransport.SetAVTransportURI([
            ('InstanceID', 0), ('CurrentURI', ''), ('CurrentURIMetaData', '')])
        unloaded = self._prepare_evidence_sync()
        if (not still_allowed() or not self.prepare_unloaded(unloaded)
                or unloaded.get('queue_uid') != expected.get('queue_uid')
                or unloaded.get('queue_update_id') != expected.get('queue_update_id')
                or unloaded.get('volume') != expected.get('volume')):
            return result('not_ready', 'unload_not_verified')
        return result('ready', 'unloaded_verified_play_requires_separate_action')

    async def prepare_if_unchanged(self, expected, still_allowed):
        if not self.connected:
            return {'status': 'not_ready', 'reason': 'sonos_unavailable'}
        try:
            return await self._safe_mutation_call(
                self._prepare_if_unchanged_sync, dict(expected), still_allowed)
        except Exception:
            # No retry or fallback: Stop alone is never proof of readiness.
            return {'status': 'not_ready', 'reason': 'unload_unsupported_or_failed_recheck_required'}

    async def get_queue_context(self) -> dict[str, Any]:
        """Return fresh queue/play-mode facts for playback ownership policy.

        The assisted-playback policy uses this read-only surface to refuse
        takeover when Sonos is in repeat/shuffle or queue state cannot be read.
        """
        if not self._connected or not self._device:
            return {"available": False, "play_mode": None, "queue_size": None}
        try:
            play_mode = await self._safe_call(lambda: str(self._device.play_mode))
            queue_size = await self._safe_call(lambda: int(self._device.queue_size))
        except Exception as exc:
            logger.warning("Sonos queue-context read failed: %s", exc)
            return {"available": False, "play_mode": None, "queue_size": None}
        return {
            "available": True,
            "play_mode": str(play_mode or "").upper(),
            "queue_size": max(0, int(queue_size)),
        }

    async def get_queue_ownership_evidence(self) -> dict[str, Any] | None:
        """Return one fresh fingerprint for queue/source ownership."""
        if not self._connected or not self._device:
            return None
        try:
            return await self._safe_call(self._queue_ownership_evidence_sync)
        except Exception as exc:
            logger.warning("Sonos queue ownership evidence read failed: %s", exc)
            return None

    async def _settled_playback_ownership_evidence_read(
        self,
    ) -> dict[str, Any] | None:
        """Run one evidence read without abandoning its sync worker on timeout."""
        try:
            return await self._breaker.call(
                self._settled_thread_call,
                self._playback_ownership_evidence_sync,
            )
        except CircuitBreakerOpen:
            return None
        except Exception as exc:
            logger.warning("Sonos playback ownership evidence read failed: %s", exc)
            return None

    async def get_playback_ownership_evidence(
        self,
        *,
        call_timeout: float | None = None,
    ) -> dict[str, Any] | None:
        """Return one fresh direct-playback fingerprint with deduped settling.

        A short caller budget may expire before SoCo's sync read returns. The
        underlying read is shielded and retained so later callers join that same
        worker instead of piling up additional blocked threads.
        """
        if not self._connected or not self._device:
            return None

        task = getattr(self, "_playback_evidence_read_task", None)
        if task is None or task.done():
            task = asyncio.create_task(
                self._settled_playback_ownership_evidence_read(),
                name="sonos_playback_ownership_evidence",
            )
            self._playback_evidence_read_task = task

            def _clear_evidence_task(done: asyncio.Task) -> None:
                if getattr(self, "_playback_evidence_read_task", None) is done:
                    self._playback_evidence_read_task = None

            task.add_done_callback(_clear_evidence_task)

        timeout = (
            self._breaker.call_timeout
            if call_timeout is None
            else max(0.05, float(call_timeout))
        )
        try:
            return await asyncio.wait_for(
                asyncio.shield(task),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "Sonos playback ownership evidence read exceeded %.2fs; "
                "retaining the in-flight read",
                timeout,
            )
            return None
        except asyncio.CancelledError:
            # Caller cancellation must remain cancellation. An internally
            # cancelled shared task is instead an unavailable evidence sample.
            if task.cancelled():
                return None
            raise

    def _playback_ownership_evidence_sync(self) -> dict[str, Any]:
        evidence = self._queue_ownership_evidence_sync()
        evidence["volume"] = int(self._device.volume)
        evidence["mute"] = bool(self._device.mute)
        return evidence

    @staticmethod
    def _evidence_matches(
        current: dict[str, Any],
        expected: dict[str, Any],
        keys: tuple[str, ...],
    ) -> bool:
        return all(current.get(key) == expected.get(key) for key in keys)

    def _queue_ownership_evidence_sync(self) -> dict[str, Any]:
        device = self._device
        queue_uid = str(device.uid)
        settings_result = device.avTransport.GetTransportSettings([("InstanceID", 0)])
        transport = device.avTransport.GetTransportInfo([("InstanceID", 0)])
        media = device.avTransport.GetMediaInfo([("InstanceID", 0)])
        position = device.avTransport.GetPositionInfo([("InstanceID", 0)])
        browse = device.contentDirectory.Browse([
            ("ObjectID", "Q:0"),
            ("BrowseFlag", "BrowseDirectChildren"),
            ("Filter", "*"),
            ("StartingIndex", 0),
            ("RequestedCount", 1),
            ("SortCriteria", ""),
        ])
        queue_size = max(0, int(browse.get("TotalMatches") or 0))
        raw_first = str(browse.get("Result") or "") if queue_size else ""
        return {
            "queue_uid": queue_uid,
            "queue_update_id": str(browse.get("UpdateID") or ""),
            "queue_size": queue_size,
            "queue_first_item_hash": (
                hashlib.sha256(raw_first.encode("utf-8")).hexdigest()
                if raw_first else None
            ),
            "play_mode": str(settings_result.get("PlayMode") or "").upper(),
            "transport_state": str(
                transport.get("CurrentTransportState") or ""
            ).upper(),
            "current_uri": str(media.get("CurrentURI") or ""),
            "queue_track": max(0, int(position.get("Track") or 0)),
            "queue_track_uri": str(position.get("TrackURI") or ""),
            "position": str(position.get("RelTime") or ""),
            "duration": str(position.get("TrackDuration") or ""),
        }

    def get_cached_status_snapshot(self) -> dict[str, Any]:
        """Return held playback health without querying the player."""
        breaker = self._breaker.snapshot()
        observed_at = self._last_successful_status_at
        age_seconds = (
            max(
                0.0,
                (datetime.now(timezone.utc) - observed_at).total_seconds(),
            )
            if observed_at is not None
            else None
        )
        state = (
            self._last_successful_status.get("state")
            if self._last_successful_status is not None
            else None
        )
        if state == "PLAYING":
            coarse_state = "playing"
        elif state in {"STOPPED", "PAUSED_PLAYBACK"}:
            coarse_state = "stopped"
        else:
            coarse_state = "unknown"
        return {
            "configured": bool(self._sonos_ip or self._device),
            "connected": self._connected,
            "breaker_state": breaker["state"],
            "consecutive_failures": breaker["consecutive_failures"],
            "last_successful_status_at": (
                observed_at.isoformat() if observed_at is not None else None
            ),
            "age_seconds": round(age_seconds, 3) if age_seconds is not None else None,
            "fresh": (
                age_seconds is not None
                and age_seconds <= STATUS_FRESHNESS_SECONDS
            ),
            "state": coarse_state,
        }

    async def discover(self) -> None:
        """
        Find a Sonos speaker on the local network.

        Uses a specific IP if configured, otherwise auto-discovers via SSDP.
        """
        try:
            import soco

            if self._sonos_ip:
                self._device = await asyncio.to_thread(soco.SoCo, self._sonos_ip)
                # Validate connection by requesting device info
                await asyncio.to_thread(lambda: self._device.player_name)
                self._connected = True
                logger.info(
                    f"Connected to Sonos at {self._sonos_ip}: "
                    f"{self._device.player_name}"
                )
            else:
                devices = await asyncio.to_thread(soco.discover)
                if devices:
                    self._device = list(devices)[0]
                    self._connected = True
                    logger.info(
                        f"Discovered Sonos: {self._device.player_name} "
                        f"at {self._device.ip_address}"
                    )
                else:
                    logger.warning("No Sonos speakers found on the network")
                    self._connected = False

        except ImportError:
            logger.error("soco not installed — run: pip install soco")
            self._connected = False
        except Exception as e:
            logger.error(f"Failed to discover Sonos: {e}")
            self._connected = False

    async def get_status(self) -> dict[str, Any]:
        """
        Get current playback status.

        Returns:
            Dict with state, track, artist, album, art_url, volume, mute.
        """
        if not self._connected or not self._device:
            return {"state": "disconnected"}

        try:
            # Each property/method goes through the breaker independently.
            # A single slow get_status burst can therefore record up to four
            # failures, opening the breaker faster than a strict per-call
            # accounting would — that's a deliberate tradeoff in favor of
            # bailing out quickly when the speaker is unresponsive.
            transport, track, volume, mute = await asyncio.gather(
                self._safe_call(self._device.get_current_transport_info),
                self._safe_call(self._device.get_current_track_info),
                self._safe_call(lambda: self._device.volume),
                self._safe_call(lambda: self._device.mute),
            )

            status = {
                "state": transport.get("current_transport_state", "STOPPED"),
                "track": track.get("title", ""),
                "artist": track.get("artist", ""),
                "album": track.get("album", ""),
                "art_url": _absolute_album_art_url(
                    track.get("album_art", ""),
                    getattr(self._device, "ip_address", None),
                ),
                "duration": track.get("duration", "0:00:00"),
                "position": track.get("position", "0:00:00"),
                "volume": volume,
                "mute": mute,
            }
            self._last_successful_status = status
            self._last_successful_status_at = datetime.now(timezone.utc)
            return status
        except CircuitBreakerOpen:
            # Breaker self-narrates state transitions; the 2s poll loop
            # would otherwise log ERROR every cycle while the breaker is
            # open, flooding Sentry on any sustained Sonos outage.
            return {"state": "error", "error": "circuit breaker open"}
        except Exception as e:
            logger.error(f"Error getting Sonos status: {e}")
            return {"state": "error", "error": str(e)}

    async def get_current_media_uri(self) -> str | None:
        """Return the loaded Sonos media URI for internal ownership checks.

        Kept separate from ``get_status`` so provider/service URIs do not become
        part of the public Sonos/WebSocket status contract. ``None`` means the
        identity could not be read safely; callers must fail closed.
        """
        if not self._connected or not self._device:
            return None
        try:
            track = await self._safe_call(self._device.get_current_track_info)
            return str(track.get("uri") or "")
        except CircuitBreakerOpen:
            return None
        except Exception as exc:
            logger.warning("Sonos current media URI read failed: %s", exc)
            return None

    async def play(self) -> bool:
        """Resume playback."""
        if not self._connected or not self._device:
            return False
        try:
            await self._safe_mutation_call(self._device.play)
            return True
        except CircuitBreakerOpen:
            return False
        except Exception as e:
            logger.error(f"Sonos play error: {e}")
            return False

    async def seek_current(self, *, track: str, artist: str, album: str, duration: int, position: int) -> str:
        """Recheck speaker capability and current metadata inside manual ownership."""
        device = self._device
        if not self._connected or not device or not 0 <= position < duration < 360000:
            return "unavailable"

        def seek_once():
            actions = {part.strip().split("_")[-1] for action in device.available_actions
                       for part in action.split(",")}
            if not actions.intersection({"SeekTime", "Seek"}):
                return "unsupported"
            state = device.get_current_transport_info().get("current_transport_state")
            if state not in ("PLAYING", "PAUSED_PLAYBACK"):
                return "unavailable"
            info = device.get_current_track_info()
            if (device is not self._device or not self._connected
                    or (info.get("title"), info.get("artist", ""), info.get("album", "")) != (track, artist, album)
                    or self._parse_hms(info.get("duration")) != duration):
                return "changed"
            device.seek(position=f"{position // 3600}:{position // 60 % 60:02}:{position % 60:02}")
            return "sent"

        try:
            return await self._safe_mutation_call(seek_once)
        except Exception:
            # A transport timeout may have followed a successful seek. Never retry it.
            return "unconfirmed"

    async def pause(self) -> bool:
        """Pause playback."""
        if not self._connected or not self._device:
            return False
        try:
            await self._safe_mutation_call(self._device.pause)
            return True
        except CircuitBreakerOpen:
            return False
        except Exception as e:
            # UPnP 701 ("Transition not available") on pause means the
            # player is already not playing. Pause is idempotent — the
            # desired state IS the current state, so treat as success
            # instead of logging an ERROR Sentry event. The SoCo error
            # message format is stable: ``UPnP Error 701 received:
            # Transition not available from <ip>``.
            err = str(e)
            if "701" in err and "Transition not available" in err:
                return True
            logger.error("Sonos pause error: %s", e)
            return False

    def _pause_if_playback_unchanged_sync(
        self,
        expected: dict[str, Any],
        still_allowed: Callable[[], bool] | None = None,
        mutation_lock: Any = None,
    ) -> bool:
        with mutation_lock if mutation_lock is not None else nullcontext():
            current = self._playback_ownership_evidence_sync()
            if not self._evidence_matches(
                current, expected, _SOURCE_TRANSPORT_PROOF_KEYS
            ):
                return False
            if still_allowed is not None and not still_allowed():
                return False
            try:
                self._device.pause()
            except Exception as exc:
                # UPnP 701 means the exact still-owned transport is already
                # non-playing. For conditional cleanup that is an idempotent
                # success and, importantly, still acts as a settled command
                # boundary after the earlier accepted Play.
                err = str(exc)
                if "701" in err and "Transition not available" in err:
                    return True
                raise
            return True

    async def pause_if_playback_unchanged(
        self,
        expected: dict[str, Any],
        *,
        still_allowed: Callable[[], bool] | None = None,
        mutation_lock: Any = None,
    ) -> bool:
        """Pause only while the same source/transport fingerprint is current."""
        if not self._connected or not self._device:
            return False
        try:
            return bool(await self._safe_mutation_call(
                self._pause_if_playback_unchanged_sync,
                dict(expected or {}),
                still_allowed,
                mutation_lock,
            ))
        except CircuitBreakerOpen:
            return False
        except Exception as exc:
            logger.warning("Conditional Sonos pause failed: %s", exc)
            return False

    async def set_volume(self, volume: int) -> bool:
        """
        Set speaker volume.

        Args:
            volume: Volume level (0-100).
        """
        if not self._connected or not self._device:
            return False
        try:
            vol = max(0, min(100, volume))
            await self._safe_mutation_call(setattr, self._device, "volume", vol)
            return True
        except CircuitBreakerOpen:
            return False
        except Exception as e:
            logger.error(f"Sonos volume error: {e}")
            return False

    def _set_volume_if_playback_unchanged_sync(
        self,
        expected: dict[str, Any],
        target: int,
        still_allowed: Callable[[], bool] | None = None,
        mutation_lock: Any = None,
    ) -> bool:
        with mutation_lock if mutation_lock is not None else nullcontext():
            current = self._playback_ownership_evidence_sync()
            if not self._evidence_matches(
                current, expected, _PLAYBACK_OWNERSHIP_PROOF_KEYS
            ):
                return False
            if still_allowed is not None and not still_allowed():
                return False
            self._device.volume = max(0, min(100, int(target)))
            return True

    async def set_volume_if_playback_unchanged(
        self,
        expected: dict[str, Any],
        target: int,
        *,
        still_allowed: Callable[[], bool] | None = None,
        mutation_lock: Any = None,
    ) -> bool:
        """Set volume only while the exact playback fingerprint still matches."""
        if not self._connected or not self._device:
            return False
        try:
            return bool(await self._safe_mutation_call(
                self._set_volume_if_playback_unchanged_sync,
                dict(expected or {}),
                int(target),
                still_allowed,
                mutation_lock,
            ))
        except CircuitBreakerOpen:
            return False
        except Exception as exc:
            logger.warning("Conditional Sonos volume write failed: %s", exc)
            return False

    async def ramp_volume(
        self,
        target: int,
        steps: int = 6,
        interval: float = 1.0,
    ) -> bool:
        """Gradually change Sonos volume from current level to target.

        Args:
            target:   Destination volume 0-100.
            steps:    Number of intermediate writes (minimum 1).
            interval: Seconds between writes.
        Returns:
            True if the ramp completed; False on Sonos error.
        """
        if not self._connected or not self._device:
            return False
        try:
            status = await self.get_status()
            current = int(status.get("volume", target))
        except Exception as e:
            logger.error("ramp_volume: could not read current volume: %s", e)
            return False
        if current == target:
            return True
        steps = max(1, steps)
        step_size = (target - current) / steps
        try:
            for i in range(1, steps + 1):
                next_vol = max(0, min(100, round(current + step_size * i)))
                await self.set_volume(next_vol)
                if i < steps:
                    await asyncio.sleep(interval)
        except Exception as e:
            logger.error("ramp_volume error: %s", e)
            return False
        return True

    async def next_track(self) -> bool:
        """Skip to next track."""
        if not self._connected or not self._device:
            return False
        try:
            await self._safe_mutation_call(self._device.next)
            return True
        except CircuitBreakerOpen:
            return False
        except Exception as e:
            logger.error(f"Sonos next error: {e}")
            return False

    async def previous_track(self) -> bool:
        """Go to previous track."""
        if not self._connected or not self._device:
            return False
        try:
            await self._safe_mutation_call(self._device.previous)
            return True
        except CircuitBreakerOpen:
            return False
        except Exception as e:
            logger.error(f"Sonos previous error: {e}")
            return False

    def _play_uri_sync(
        self,
        uri: str,
        volume: Optional[int],
        meta: Optional[str],
        force_radio: bool,
    ) -> None:
        device = self._device
        if volume is not None:
            device.volume = max(0, min(100, int(volume)))
            logger.info("Sonos volume set to %s before play_uri", volume)
        logger.info("Sonos actual volume now: %s", device.volume)
        if not force_radio:
            # play_mode is persistent. Finite direct files must not inherit
            # SHUFFLE/repeat from an older queue owner.
            try:
                if device.play_mode != "NORMAL":
                    device.play_mode = "NORMAL"
            except Exception as exc:
                logger.warning("play_mode reset failed: %s", exc)
        if meta:
            device.play_uri(uri, meta=meta, force_radio=force_radio)
        else:
            device.play_uri(uri, force_radio=force_radio)

    def _play_uri_if_unchanged_sync(
        self,
        expected: dict[str, Any],
        uri: str,
        volume: Optional[int],
        meta: Optional[str],
        force_radio: bool,
        still_allowed: Callable[[], bool] | None = None,
        mutation_lock: Any = None,
    ) -> bool:
        with mutation_lock if mutation_lock is not None else nullcontext():
            current = self._playback_ownership_evidence_sync()
            if not self._evidence_matches(
                current, expected, _PLAYBACK_OWNERSHIP_PROOF_KEYS
            ):
                return False
            if still_allowed is not None and not still_allowed():
                return False
            self._play_uri_sync(uri, volume, meta, force_radio)
            return True

    async def play_uri_if_unchanged(
        self,
        expected: dict[str, Any],
        uri: str,
        *,
        volume: Optional[int] = None,
        meta: Optional[str] = None,
        force_radio: bool = False,
        still_allowed: Callable[[], bool] | None = None,
        mutation_lock: Any = None,
    ) -> bool:
        """Play a direct URI only if the exact preflight fingerprint survives."""
        if not is_allowed_play_uri(uri):
            logger.warning(
                "Refusing conditional play_uri for non-allowlisted URI: %s",
                uri[:200],
            )
            return False
        if not self._connected or not self._device:
            return False
        try:
            return bool(await self._safe_mutation_call(
                self._play_uri_if_unchanged_sync,
                dict(expected or {}),
                uri,
                volume,
                meta,
                force_radio,
                still_allowed,
                mutation_lock,
            ))
        except CircuitBreakerOpen:
            return False
        except Exception as exc:
            logger.warning("Conditional Sonos play_uri failed: %s", exc)
            return False

    def _play_uri_if_source_unchanged_sync(
        self,
        expected: dict[str, Any],
        uri: str,
        meta: Optional[str],
        force_radio: bool,
        still_allowed: Callable[[], bool] | None = None,
        mutation_lock: Any = None,
    ) -> bool:
        with mutation_lock if mutation_lock is not None else nullcontext():
            current = self._playback_ownership_evidence_sync()
            if not self._evidence_matches(
                current, expected, _SOURCE_TRANSPORT_PROOF_KEYS
            ):
                return False
            if still_allowed is not None and not still_allowed():
                return False
            self._play_uri_sync(uri, None, meta, force_radio)
            return True

    async def play_uri_if_source_unchanged(
        self,
        expected: dict[str, Any],
        uri: str,
        *,
        meta: Optional[str] = None,
        force_radio: bool = False,
        still_allowed: Callable[[], bool] | None = None,
        mutation_lock: Any = None,
    ) -> bool:
        """Play without rendering writes while source/transport proof survives."""
        if not is_allowed_play_uri(uri):
            logger.warning(
                "Refusing source-conditional play_uri for non-allowlisted URI: %s",
                uri[:200],
            )
            return False
        if not self._connected or not self._device:
            return False
        try:
            return bool(await self._safe_mutation_call(
                self._play_uri_if_source_unchanged_sync,
                dict(expected or {}),
                uri,
                meta,
                force_radio,
                still_allowed,
                mutation_lock,
            ))
        except CircuitBreakerOpen:
            return False
        except Exception as exc:
            logger.warning(
                "Source-conditional Sonos play_uri failed: %s",
                exc,
            )
            return False

    async def play_uri(
        self,
        uri: str,
        volume: Optional[int] = None,
        meta: Optional[str] = None,
        force_radio: bool = False,
    ) -> bool:
        """
        Play an audio file or stream from a URI.

        Args:
            uri: HTTP URL of the audio file to play.
            volume: If set, volume is applied atomically before playback starts.
            meta: Optional DIDL-Lite XML envelope. Sonos sources Now Playing's
                title/artist/album/album-art from this — without it, plain HTTP
                self-hosted HTTP audio may show empty Now Playing. Build via
                ``backend.services.didl_lite.build_track_didl_lite``.
                Empty string or None falls through to SoCo's default behavior.
            force_radio: Treat the URI as a continuous internet-radio stream.
                SoCo rewrites it to the ``x-rincon-mp3radio:`` scheme that Sonos
                firmware ≥6.4.2 requires for plain HTTP radio (a bare http(s)
                stream URL is otherwise rejected). Use for the ambient
                nature-radio streams; leave False for finite files (TTS, loops).

        URIs are validated by ``is_allowed_play_uri`` here as the last-line
        defense-in-depth against SSRF for every caller.
        """
        if not is_allowed_play_uri(uri):
            logger.warning(
                "Refusing play_uri for non-allowlisted URI: %s", uri[:200]
            )
            return False
        if not self._connected or not self._device:
            return False
        try:
            await self._safe_mutation_call(
                self._play_uri_sync,
                uri,
                volume,
                meta,
                force_radio,
            )
            return True
        except CircuitBreakerOpen:
            return False
        except Exception as e:
            logger.error(f"Sonos play_uri error: {e}")
            return False

    # Snapshot.snapshot()/.restore() bundle ~8-13 UPnP round-trips into one
    # sync call; the breaker's default 5s budget is sized for single calls.
    _SNAPSHOT_CALL_TIMEOUT = 15.0

    async def get_current_playback_snapshot(self) -> Optional["Snapshot"]:
        """Capture full player state for duck-and-resume via SoCo Snapshot.

        Captures ALWAYS — even when paused/stopped/idle — so restore()
        parks the TTS clip and returns the transport to its prior state
        (otherwise an idle-at-bedtime TTS leaves the transport sitting on
        the clip with nothing to stop it).

        Returns None on ANY failure (breaker open, UPnP error): TTS must
        still speak without a snapshot; tts_service keeps its own volume
        capture/restore as defense-in-depth.
        """
        if not self._connected or not self._device:
            return None
        try:
            # Lazy import, matching the module's no-soco-at-load policy.
            from soco.snapshot import Snapshot

            # snapshot_queue=False: play_uri doesn't clear the queue, so
            # the queue contents survive TTS without being re-captured.
            snap = Snapshot(self._device)
            await self._breaker.call(
                asyncio.to_thread, snap.snapshot,
                call_timeout=self._SNAPSHOT_CALL_TIMEOUT,
            )
            return snap
        except CircuitBreakerOpen:
            return None
        except Exception as e:
            logger.error(f"Sonos snapshot capture failed: {e}")
            return None

    async def restore_playback(self, snapshot: Optional["Snapshot"]) -> None:
        """Restore from a Snapshot taken by get_current_playback_snapshot.

        Snapshot.restore() pauses a still-playing TTS clip, rebuilds the
        transport (queue position + seek + play_mode for queue playback;
        URI + DIDL metadata for streams — its raw device.play_uri bypasses
        is_allowed_play_uri intentionally, the URI came from the device
        itself), restores volume/mute/EQ, then play()s only if the prior
        state was PLAYING / stop()s if STOPPED. The stream branch never
        touches play_mode, so repeat-all is never re-applied to a bare
        finite URI (the TTS-loop bug).

        Snapshot objects are single-use — never reuse across speak() calls.
        """
        if snapshot is None or not self._connected or not self._device:
            return
        try:
            await self._safe_mutation_call(
                snapshot.restore,
                call_timeout=self._SNAPSHOT_CALL_TIMEOUT,
            )
        except CircuitBreakerOpen:
            return
        except Exception as e:
            logger.error(f"Error restoring playback: {e}")

    @staticmethod
    def _tts_queue_unchanged(
        current: dict[str, Any],
        preflight: dict[str, Any],
    ) -> bool:
        return all(
            current.get(key) == preflight.get(key)
            for key in (
                "queue_uid",
                "queue_update_id",
                "queue_size",
                "queue_first_item_hash",
            )
        )

    @staticmethod
    def _tts_prior_source_matches(
        current: dict[str, Any],
        preflight: dict[str, Any],
        *,
        playing_queue: bool,
    ) -> bool:
        keys = [
            "queue_uid",
            "queue_update_id",
            "queue_size",
            "queue_first_item_hash",
            "queue_track",
            "queue_track_uri",
        ]
        if playing_queue:
            keys.append("play_mode")
        if not all(current.get(key) == preflight.get(key) for key in keys):
            return False

        prior_uri = str(preflight.get("current_uri") or "")
        current_uri = str(current.get("current_uri") or "")
        if current_uri == prior_uri:
            return True

        # HomeHub's existing neutral-speaker contract treats a blank URI and
        # this speaker's own empty queue URI as equivalent only while the queue
        # is empty. Canonicalizing to the empty queue avoids parking a finished
        # TTS direct-file URI on an otherwise idle speaker.
        if not prior_uri and int(preflight.get("queue_size") or 0) == 0:
            queue_uid = str(preflight.get("queue_uid") or "")
            return bool(queue_uid) and current_uri == f"x-rincon-queue:{queue_uid}#0"
        return False

    def _tts_source_restore_safe(
        self,
        current: dict[str, Any],
        preflight: dict[str, Any],
        tts_uri: str,
    ) -> tuple[bool, str]:
        if str(current.get("current_uri") or "") != str(tts_uri):
            return False, "source_changed"
        if not self._tts_queue_unchanged(current, preflight):
            return False, "queue_changed"
        state = str(current.get("transport_state") or "").upper()
        if state in {"PLAYING", "TRANSITIONING", "ZPSTR_BUFFERING"}:
            return True, "tts_active"
        if state == "PAUSED_PLAYBACK":
            return False, "transport_paused"
        if state == "STOPPED":
            position = self._parse_hms(current.get("position"))
            duration = self._parse_hms(current.get("duration"))
            if (
                position is not None
                and duration is not None
                and duration > 0
                and position >= max(duration - 1.0, duration * 0.8)
            ):
                return True, "tts_natural_end"
            return False, "transport_stopped_early"
        return False, f"transport_{state.lower() or 'unknown'}"

    def _tts_failed_play_restore_state(
        self,
        current: dict[str, Any],
        preflight: dict[str, Any],
        tts_uri: str,
        snapshot: "Snapshot",
    ) -> tuple[bool, bool, str]:
        """Classify only residue that a failed TTS start could have produced.

        Returns (safe_to_prepare, prior_source_already_intact, reason). A
        genuinely different source/transport is never claimed as TTS residue.
        """
        if not self._tts_queue_unchanged(current, preflight):
            return False, False, "queue_changed"

        current_uri = str(current.get("current_uri") or "")
        prior_uri = str(preflight.get("current_uri") or "")
        state = str(current.get("transport_state") or "").upper()
        prior_state = str(preflight.get("transport_state") or "").upper()

        if current_uri == prior_uri:
            core_keys = (
                "queue_uid",
                "queue_update_id",
                "queue_size",
                "queue_first_item_hash",
                "current_uri",
                "queue_track",
                "queue_track_uri",
            )
            if any(current.get(key) != preflight.get(key) for key in core_keys):
                return False, False, "prior_source_changed"
            if state != prior_state:
                return False, False, f"transport_{state.lower() or 'unknown'}"

            playing_queue = getattr(snapshot, "is_playing_queue", False) is True
            if self._tts_prior_source_matches(
                current, preflight, playing_queue=playing_queue,
            ):
                return False, True, "failed_play_prior_source_intact"

            # Finite direct TTS deliberately forces NORMAL before SetURI. On a
            # local queue, NORMAL is therefore the only source-policy drift we
            # may attribute to a failed start while the old source stayed put.
            if (
                playing_queue
                and str(current.get("play_mode") or "").upper() == "NORMAL"
                and str(preflight.get("play_mode") or "").upper() != "NORMAL"
            ):
                return True, False, "failed_play_play_mode_only"
            return False, False, "prior_source_policy_changed"

        if current_uri != str(tts_uri):
            return False, False, "source_changed"

        # A direct TTS URI with unchanged queue identity is ours when the
        # failed Play left transport in a normal start/failure state. A pause
        # is intentionally excluded because an off-dashboard user may have
        # paused the newly-installed URI and manual intent must win.
        if state in {
            "PLAYING",
            "TRANSITIONING",
            "ZPSTR_BUFFERING",
            "STOPPED",
            "NO_MEDIA_PRESENT",
            "",
        }:
            return True, False, "failed_play_tts_residue"
        if state == "PAUSED_PLAYBACK":
            return False, False, "transport_paused"
        return False, False, f"transport_{state.lower() or 'unknown'}"

    def _prepare_tts_snapshot_source_sync(
        self,
        snapshot: "Snapshot",
        preflight: dict[str, Any],
    ) -> tuple[bool, dict[str, Any] | None]:
        """Rebuild only the prior source state needed after TTS.

        This intentionally does not call SoCo Snapshot._restore_coordinator().
        That helper begins by pausing whatever is currently playing and then
        performs several opaque writes. Here each reconstruction path is
        narrower, and the exact prior source is re-proven before any final
        transport resume/stop decision.
        """
        device = self._device
        prior_uri = str(preflight.get("current_uri") or "")
        playing_queue = getattr(snapshot, "is_playing_queue", False) is True

        if playing_queue:
            track = int(
                getattr(snapshot, "playlist_position", 0)
                or preflight.get("queue_track")
                or 0
            )
            if not prior_uri or track <= 0:
                return False, None

            device.avTransport.SetAVTransportURI([
                ("InstanceID", 0),
                ("CurrentURI", prior_uri),
                ("CurrentURIMetaData", ""),
            ])
            source_selected = self._playback_ownership_evidence_sync()
            if (
                str(source_selected.get("current_uri") or "") != prior_uri
                or not self._tts_queue_unchanged(source_selected, preflight)
            ):
                return False, source_selected

            device.avTransport.Seek([
                ("InstanceID", 0),
                ("Unit", "TRACK_NR"),
                ("Target", track),
            ])
            track_selected = self._playback_ownership_evidence_sync()
            if (
                str(track_selected.get("current_uri") or "") != prior_uri
                or int(track_selected.get("queue_track") or 0) != track
                or str(track_selected.get("queue_track_uri") or "")
                != str(preflight.get("queue_track_uri") or "")
                or not self._tts_queue_unchanged(track_selected, preflight)
            ):
                return False, track_selected

            track_position = str(getattr(snapshot, "track_position", "") or "")
            if track_position:
                device.avTransport.Seek([
                    ("InstanceID", 0),
                    ("Unit", "REL_TIME"),
                    ("Target", track_position),
                ])

            target_mode = str(
                getattr(snapshot, "play_mode", "")
                or preflight.get("play_mode")
                or ""
            ).upper()
            if target_mode:
                device.play_mode = target_mode
                # Real Sonos may increment Queue UpdateID when restoring the
                # saved queue play mode even though queue contents/source are
                # unchanged. Rebase exactly that one self-caused increment;
                # any other source/track drift still fails the final proof.
                mode_selected = self._playback_ownership_evidence_sync()
                before_update = str(preflight.get("queue_update_id") or "")
                selected_update = str(
                    mode_selected.get("queue_update_id") or ""
                )
                if before_update != selected_update:
                    try:
                        one_self_update = (
                            int(selected_update) == int(before_update) + 1
                        )
                    except (TypeError, ValueError):
                        one_self_update = False
                    if one_self_update:
                        rebased = dict(preflight)
                        rebased["queue_update_id"] = selected_update
                        if self._tts_prior_source_matches(
                            mode_selected,
                            rebased,
                            playing_queue=True,
                        ):
                            logger.info(
                                "TTS restore rebased self-caused Sonos "
                                "Queue UpdateID %s -> %s",
                                before_update,
                                selected_update,
                            )
                            preflight["queue_update_id"] = selected_update

        elif prior_uri:
            metadata = str(getattr(snapshot, "media_metadata", "") or "")
            device.avTransport.SetAVTransportURI([
                ("InstanceID", 0),
                ("CurrentURI", prior_uri),
                ("CurrentURIMetaData", metadata),
            ])

            # SoCo's stock Snapshot restore restarts direct files at zero.
            # HomeHub has stronger preflight evidence, so finite direct sources
            # can resume at the captured position without ever seeking an
            # indefinite radio/stream URI.
            prior_position = str(preflight.get("position") or "")
            position_seconds = self._parse_hms(prior_position)
            duration_seconds = self._parse_hms(preflight.get("duration"))
            if (
                prior_position
                and position_seconds is not None
                and position_seconds > 0
                and duration_seconds is not None
                and duration_seconds > 0
                and position_seconds <= duration_seconds
            ):
                source_selected = self._playback_ownership_evidence_sync()
                if not self._tts_prior_source_matches(
                    source_selected,
                    preflight,
                    playing_queue=False,
                ):
                    return False, source_selected
                device.avTransport.Seek([
                    ("InstanceID", 0),
                    ("Unit", "REL_TIME"),
                    ("Target", prior_position),
                ])
        elif int(preflight.get("queue_size") or 0) == 0:
            queue_uid = str(preflight.get("queue_uid") or "")
            if not queue_uid:
                return False, None
            device.avTransport.SetAVTransportURI([
                ("InstanceID", 0),
                ("CurrentURI", f"x-rincon-queue:{queue_uid}#0"),
                ("CurrentURIMetaData", ""),
            ])
        else:
            return False, None

        prepared = self._playback_ownership_evidence_sync()
        if not self._tts_prior_source_matches(
            prepared,
            preflight,
            playing_queue=playing_queue,
        ):
            return False, prepared
        return True, prepared

    def _restore_tts_snapshot_if_unchanged_sync(
        self,
        snapshot: "Snapshot",
        preflight: dict[str, Any],
        tts_uri: str,
        tts_volume: int,
        restore_source_transport: bool,
        restore_volume: bool,
        play_failed: bool = False,
    ) -> dict[str, Any]:
        """Restore only TTS-owned dimensions after one final Sonos proof.

        The source/transport branch accepts an actively playing TTS clip or a
        proven near-end STOPPED clip. PAUSED/early STOPPED/direct source or queue
        changes are treated as newer external intent. Volume is restored only
        while the renderer still reports the exact TTS volume and unchanged mute
        state. TTS never rewrites EQ because it never changes EQ.
        """
        current = self._playback_ownership_evidence_sync()
        source_safe = False
        source_already_restored = False
        source_reason = "not_requested"
        if restore_source_transport:
            if play_failed:
                (
                    source_safe,
                    source_already_restored,
                    source_reason,
                ) = self._tts_failed_play_restore_state(
                    current, preflight, tts_uri, snapshot,
                )
            else:
                source_safe, source_reason = self._tts_source_restore_safe(
                    current, preflight, tts_uri,
                )

        volume_safe = False
        volume_reason = "not_requested"
        if restore_volume:
            if int(current.get("volume") or 0) != int(tts_volume):
                volume_reason = "volume_changed"
            elif bool(current.get("mute")) != bool(preflight.get("mute")):
                volume_reason = "mute_changed"
            else:
                volume_safe = True
                volume_reason = "tts_rendering_unchanged"

        source_restored = source_already_restored
        volume_restored = False
        observed_after = None

        if (
            restore_source_transport
            and getattr(snapshot, "is_playing_cloud_queue", False) is True
        ):
            source_safe = False
            source_reason = "unrestorable_cloud_queue"

        # Rebuild only the exact prior source state, then prove it before any
        # final transport action. This avoids SoCo Snapshot._restore_coordinator
        # pausing a source that may have become manual between proof and restore.
        if source_safe and getattr(snapshot, "is_coordinator", False):
            prepared_ok, prepared = self._prepare_tts_snapshot_source_sync(
                snapshot,
                preflight,
            )
            if not prepared_ok or prepared is None:
                source_reason = "restore_prepare_mismatch"
            else:
                desired = str(snapshot.transport_state or "").upper()
                prepared_state = str(
                    prepared.get("transport_state") or ""
                ).upper()
                if desired == "PLAYING":
                    # One final exact-source proof is immediately adjacent to
                    # Play inside this settled synchronous transaction.
                    if not self._tts_prior_source_matches(
                        prepared,
                        preflight,
                        playing_queue=(
                            getattr(snapshot, "is_playing_queue", False) is True
                        ),
                    ):
                        source_reason = "restore_prepare_mismatch"
                    else:
                        self._device.play()
                elif desired == "STOPPED" and prepared_state not in {
                    "STOPPED",
                    "NO_MEDIA_PRESENT",
                }:
                    if not self._tts_prior_source_matches(
                        prepared,
                        preflight,
                        playing_queue=(
                            getattr(snapshot, "is_playing_queue", False) is True
                        ),
                    ):
                        source_reason = "restore_prepare_mismatch"
                    else:
                        self._device.stop()

                observed_after = self._playback_ownership_evidence_sync()
                if not self._tts_prior_source_matches(
                    observed_after,
                    preflight,
                    playing_queue=(
                        getattr(snapshot, "is_playing_queue", False) is True
                    ),
                ):
                    source_reason = "restore_post_source_mismatch"
                else:
                    state = str(
                        observed_after.get("transport_state") or ""
                    ).upper()
                    if desired == "PLAYING" and state not in {
                        "PLAYING",
                        "TRANSITIONING",
                        "ZPSTR_BUFFERING",
                    }:
                        source_reason = "restore_transport_unverified"
                    elif desired == "STOPPED" and state not in {
                        "STOPPED",
                        "NO_MEDIA_PRESENT",
                    }:
                        source_reason = "restore_transport_unverified"
                    elif desired == "PAUSED_PLAYBACK" and state not in {
                        "PAUSED_PLAYBACK",
                        "STOPPED",
                    }:
                        source_reason = "restore_transport_unverified"
                    else:
                        source_restored = True
                        source_reason = f"restored_after_{source_reason}"

        if volume_safe and snapshot.volume is not None:
            self._device.volume = max(0, min(100, int(snapshot.volume)))
            volume_restored = True

        return {
            "source_transport_requested": bool(restore_source_transport),
            "source_transport_restored": source_restored,
            "source_transport_reason": source_reason,
            "volume_requested": bool(restore_volume),
            "volume_restored": volume_restored,
            "volume_reason": volume_reason,
            "observed": current,
        }

    async def restore_tts_snapshot_if_unchanged(
        self,
        snapshot: Optional["Snapshot"],
        *,
        preflight: dict[str, Any],
        tts_uri: str,
        tts_volume: int,
        restore_source_transport: bool,
        restore_volume: bool,
        play_failed: bool = False,
    ) -> dict[str, Any]:
        """Conditionally restore the dimensions still owned by one TTS lease."""
        if snapshot is None or not self._connected or not self._device:
            return {
                "source_transport_requested": bool(restore_source_transport),
                "source_transport_restored": False,
                "source_transport_reason": "unavailable",
                "volume_requested": bool(restore_volume),
                "volume_restored": False,
                "volume_reason": "unavailable",
                "observed": None,
            }
        try:
            return await self._safe_mutation_call(
                self._restore_tts_snapshot_if_unchanged_sync,
                snapshot,
                dict(preflight or {}),
                str(tts_uri),
                int(tts_volume),
                bool(restore_source_transport),
                bool(restore_volume),
                bool(play_failed),
                call_timeout=self._SNAPSHOT_CALL_TIMEOUT,
            )
        except CircuitBreakerOpen:
            return {
                "source_transport_requested": bool(restore_source_transport),
                "source_transport_restored": False,
                "source_transport_reason": "breaker_open",
                "volume_requested": bool(restore_volume),
                "volume_restored": False,
                "volume_reason": "breaker_open",
                "observed": None,
            }
        except Exception as exc:
            logger.error("Conditional TTS restore failed: %s", exc, exc_info=True)
            return {
                "source_transport_requested": bool(restore_source_transport),
                "source_transport_restored": False,
                "source_transport_reason": "restore_error",
                "volume_requested": bool(restore_volume),
                "volume_restored": False,
                "volume_reason": "restore_error",
                "observed": None,
            }

    async def _get_cloud_favorites_cached(self) -> list[dict[str, Any]]:
        """Fetch cloud favorites with TTL cache."""
        now = time.monotonic()
        if self._favorites_cache is not None and now - self._favorites_cache_time < self._CACHE_TTL:
            return self._favorites_cache

        results = []
        raw_objects = []
        try:
            favorites = await self._safe_call(
                self._device.music_library.get_sonos_favorites
            )
            for fav in favorites:
                # Use the exact same capability rule as play_favorite(): only
                # a resolved reference with concrete resources is queueable.
                # Apple Music artist/station shortcut favorites may expose a
                # display URI but still cannot be resolved by SoCo.
                ref = getattr(fav, "reference", fav)
                ref_resources = getattr(ref, "resources", None) or []
                uri = (
                    getattr(ref_resources[0], "uri", "")
                    if ref_resources
                    else getattr(fav, "uri", "")
                )
                results.append({
                    "title": fav.title,
                    "uri": uri,
                    "source": "favorite",
                    "playback_supported": bool(ref_resources),
                })
                raw_objects.append(fav)
        except CircuitBreakerOpen:
            return self._favorites_cache or []
        except Exception as e:
            logger.error(f"Error getting Sonos favorites: {e}")
            return self._favorites_cache or []

        self._favorites_cache = results
        self._favorites_objects_cache = raw_objects
        self._favorites_cache_time = now
        return results

    async def _get_sonos_playlists_cached(self):
        """Fetch Sonos playlists (raw SoCo objects) with TTL cache."""
        now = time.monotonic()
        if self._playlists_cache is not None and now - self._playlists_cache_time < self._CACHE_TTL:
            return self._playlists_cache

        try:
            playlists = await self._safe_call(
                self._device.get_sonos_playlists
            )
            self._playlists_cache = list(playlists)
            self._playlists_cache_time = now
            return self._playlists_cache
        except CircuitBreakerOpen:
            return self._playlists_cache or []
        except Exception as e:
            logger.error(f"Error getting Sonos playlists: {e}")
            return self._playlists_cache or []

    def invalidate_favorites_cache(self) -> None:
        """Clear the favorites/playlists cache so the next call fetches fresh data."""
        self._favorites_cache = None
        self._favorites_objects_cache = None
        self._favorites_cache_time = 0
        self._playlists_cache = None
        self._playlists_cache_time = 0

    async def get_favorites(self) -> list[dict[str, Any]]:
        """
        List Sonos favorites and Sonos playlists.

        Combines cloud-synced favorites with locally-created Sonos playlists
        (Era 100 / S2 firmware stores Apple Music items as playlists).

        Returns:
            List of dicts with title, uri, source, and playback_supported.
        """
        if not self._connected or not self._device:
            return []

        results = list(await self._get_cloud_favorites_cached())

        # Sonos playlists (where Apple Music items typically land)
        playlists = await self._get_sonos_playlists_cached()
        for pl in playlists:
            results.append({
                "title": pl.title,
                "uri": pl.get_uri() if hasattr(pl, "get_uri") else getattr(pl, "uri", ""),
                "source": "playlist",
                "playback_supported": True,
            })

        return results

    def _shuffle_and_play(
        self, device: "SoCo", still_allowed: Callable[[], bool] | None = None,
    ) -> bool:
        """Set SHUFFLE play mode and start at a random queue index.

        Belt-and-suspenders for "always shuffle on play": SoCo's ``SHUFFLE``
        play_mode randomizes advancement, but the underlying renderer may
        still play queue position 0 first — picking a random start index
        guarantees the first track varies between replays. ``SHUFFLE`` =
        shuffle + repeat-all per SoCo's enum, so playlists also loop.

        Called as a sync function via ``_safe_call`` so the network writes
        run on the SoCo thread the rest of the service uses.
        """
        try:
            queue_size = int(getattr(device, "queue_size", 0))
        except Exception as exc:
            # Catches AttributeError, ValueError, TypeError as expected; also
            # SoCo's RuntimeError on UPnP failures (test_queue_size_unreadable_
            # falls_back_to_zero exercises this path). Log at debug so a
            # storm of UPnP errors surfaces under -vv without blocking
            # playback when one slips through.
            logger.debug("queue_size read failed: %s", exc)
            queue_size = 0
        device.play_mode = "SHUFFLE"
        start = random.randint(0, queue_size - 1) if queue_size > 1 else 0
        # Queue add and play-mode writes can block while semantic Away wins.
        # Retain the accepted queue contents, but never start stale playback.
        if still_allowed is not None and not still_allowed():
            return False
        device.play_from_queue(start)
        return True

    def _replace_queue_if_unchanged_sync(
        self, item, expected: dict[str, Any],
        still_allowed: Callable[[], bool] | None = None,
    ) -> bool:
        """Replace the queue only if the fresh Sonos fingerprint still matches."""
        current = self._queue_ownership_evidence_sync()
        if any(
            current.get(key) != expected.get(key)
            for key in _AUDIO_OWNERSHIP_PROOF_KEYS
        ):
            return False
        if still_allowed is not None and not still_allowed():
            return False
        self._device.clear_queue()
        self._device.add_to_queue(item)
        return self._shuffle_and_play(self._device, still_allowed)

    async def play_favorite(
        self,
        title: str,
        *,
        expected_queue_evidence: dict[str, Any] | None = None,
        still_allowed: Callable[[], bool] | None = None,
    ) -> bool:
        """
        Play a Sonos favorite or playlist by title.

        Sonos playlists are matched first (saved-queue items), then cloud
        favorites. Both go through add_to_queue + play_from_queue using the
        raw SoCo DidlObject so SoCo can build the DIDL metadata internally.
        Non-queueable favorites (radio streams) fall back to play_uri with
        explicit metadata.

        Playback always starts in ``SHUFFLE`` mode at a random queue index —
        re-selecting a favorite picks a fresh track each time, and guests
        cycling through vibe tiles don't get stuck on the first few songs.

        Args:
            title: The favorite's display name (case-insensitive match).

        Returns:
            True if the favorite was found and playback started.
        """
        if not self._connected or not self._device:
            return False

        target = title.lower()

        # Check Sonos playlists first (where Apple Music items land)
        try:
            playlists = await self._get_sonos_playlists_cached()
            for pl in playlists:
                if pl.title.lower() == target:
                    if expected_queue_evidence is not None:
                        try:
                            replaced = await self._safe_mutation_call(
                                self._replace_queue_if_unchanged_sync,
                                pl,
                                dict(expected_queue_evidence),
                                still_allowed,
                            )
                        except Exception as exc:
                            logger.warning(
                                "Owned queue replacement failed for '%s': %s",
                                pl.title, exc,
                            )
                            return False
                        if not replaced:
                            logger.info(
                                "Owned queue replacement refused for '%s': "
                                "Sonos changed before mutation",
                                pl.title,
                            )
                            return False
                    else:
                        try:
                            await self._safe_mutation_call(self._device.clear_queue)
                            await self._safe_mutation_call(self._device.add_to_queue, pl)
                            await self._safe_mutation_call(self._shuffle_and_play, self._device)
                        except Exception as e:
                            logger.warning(
                                "Queue play failed mid-sequence for '%s': %s — retrying",
                                pl.title, e,
                            )
                            try:
                                await self._safe_mutation_call(self._device.add_to_queue, pl)
                                await self._safe_mutation_call(self._shuffle_and_play, self._device)
                            except Exception as e2:
                                logger.error(
                                    "Queue recovery also failed for '%s': %s",
                                    pl.title, e2,
                                )
                                return False
                    logger.info(f"Playing Sonos playlist: {pl.title} (shuffled)")
                    return True
        except Exception as e:
            logger.error(f"Error searching Sonos playlists: {e}")

        # Fall back to cloud favorites. Two paths depending on whether the
        # favorite's reference has populated .resources:
        #   Path A — populated (playlists, albums): hand the raw SoCo object
        #     to add_to_queue and let SoCo serialize the DIDL internally.
        #   Path B — empty .resources: Apple Music library artist/station
        #     "shortcut" favorites. These have no static playable URI; the
        #     Sonos app resolves them on-tap via the Apple Music wire protocol,
        #     which SoCo's MusicService machinery doesn't implement for Apple
        #     Music. We can't queue them via any standard SOAP action — we
        #     verified this empirically against AddURIToQueue (UPnP 804) and
        #     SetAVTransportURI (UPnP 714) with every URI scheme/flag/metadata
        #     combo we could find. Detect and report clearly so Anthony knows
        #     to remap the mode to a playlist favorite that does work.
        await self._get_cloud_favorites_cached()
        for fav_obj in (self._favorites_objects_cache or []):
            if fav_obj.title.lower() != target:
                continue

            ref = getattr(fav_obj, "reference", fav_obj)
            ref_resources = getattr(ref, "resources", None) or []

            if ref_resources:
                # Path A: queue the SoCo object directly.
                try:
                    if expected_queue_evidence is not None:
                        replaced = await self._safe_mutation_call(
                            self._replace_queue_if_unchanged_sync,
                            ref,
                            dict(expected_queue_evidence),
                            still_allowed,
                        )
                        if not replaced:
                            logger.info(
                                "Owned queue replacement refused for favorite '%s': "
                                "Sonos changed before mutation",
                                fav_obj.title,
                            )
                            return False
                    else:
                        await self._safe_mutation_call(self._device.clear_queue)
                        await self._safe_mutation_call(self._device.add_to_queue, ref)
                        await self._safe_mutation_call(self._shuffle_and_play, self._device)
                    logger.info(
                        f"Playing Sonos favorite via queue: {fav_obj.title} (shuffled)"
                    )
                    return True
                except Exception as e:
                    logger.error(
                        "Queue play failed for favorite '%s': %s",
                        fav_obj.title, e, exc_info=True,
                    )
                    return False

            # Path B: unsupported shortcut favorite (artist, station, etc.)
            ref_class = getattr(ref, "item_class", "unknown")
            logger.warning(
                "Cannot auto-play favorite '%s' — it's a shortcut to a %s "
                "container with no playable URI (Apple Music artist/station "
                "favorites require on-demand resolution that SoCo doesn't "
                "support). Re-map this mode to a playlist or album favorite.",
                fav_obj.title, ref_class,
            )
            return False

        favorites = await self._get_cloud_favorites_cached()
        available = [fav["title"] for fav in favorites]
        logger.warning(
            "Sonos favorite/playlist '%s' not found. Available: %s",
            title, available,
        )
        return False

    async def play_apple_music_share_link(
        self,
        provider_id: str,
        share_url: str,
        *,
        expected_queue_size: int | None = None,
        before_play=None,
        mutation_runner=None,
        verification_guard=None,
        verification_boundary_guard=None,
    ) -> bool:
        """Play one exact Apple Music share link through Sonos.

        This is a low-level execution primitive only. Callers remain responsible
        for HomeHub lifecycle/ownership/trust policy before invoking it. The
        public Apple track ID must exactly match the share link identity; there
        is no title matching, provider credential, or URI fallback. The existing
        queue and play mode are preserved; #272 owns any later replace/ownership
        semantics. An assisted caller supplies mutation_runner to hold shared
        Q/T authority through settled append and final Play. Stream verification
        runs after that operation releases its lock. An opt-in synchronous
        verification_boundary_guard freezes authority immediately on verifier
        return, without waiting for the shared lock. Legacy verification_guard
        remains available when no boundary callback is supplied. Callbacks inside setup must not reacquire
        the shared authority lock.
        """
        provider_id = str(provider_id or "").strip()
        share_url = str(share_url or "").strip()
        if not provider_id.isdigit() or not share_url:
            return False
        if not self._connected or not self._device:
            return False

        try:
            canonical = self._canonical_apple_music_share_link(share_url)
        except Exception:
            return False
        if canonical != f"song:{provider_id}":
            return False

        queue_number: int | None = None
        try:
            async def _setup():
                queue_number = await self._safe_mutation_call(
                    self._add_apple_music_share_link_sync, share_url,
                )
                if not isinstance(queue_number, int) or queue_number < 1:
                    return None
                if (
                    expected_queue_size is not None
                    and queue_number != int(expected_queue_size) + 1
                ):
                    logger.warning(
                        "Apple Music ShareLink queue changed during enqueue "
                        "(expected new position=%s, actual=%s); refusing play",
                        int(expected_queue_size) + 1, queue_number,
                    )
                    return None
                expected_snapshot = None
                queue_uid = None
                final_max_volume = None
                if expected_queue_size is not None:
                    expected_snapshot = await self._safe_call(
                        self._queue_item_snapshot_sync, queue_number - 1, 1.0,
                    )
                    if expected_snapshot is None:
                        logger.warning(
                            "Apple Music ShareLink appended item could not be fingerprinted; refusing play"
                        )
                        return None
                    queue_uid = await self._safe_call(lambda: str(self._device.uid))
                    if not queue_uid:
                        return None
                expected_source = None
                if expected_snapshot is not None:
                    expected_source = await self._safe_call(self._play_source_fingerprint_sync, 1.0)
                    if not selected_apple_source(expected_source, str(queue_uid), provider_id):
                        return None
                if before_play is not None:
                    guard_result = await before_play()
                    if isinstance(guard_result, dict):
                        if guard_result.get("reason") is not None:
                            logger.warning(
                                "Apple Music ShareLink pre-play authority changed; refusing play"
                            )
                            return None
                        final_max_volume = int(guard_result.get("volume_used") or 0)
                        if expected_source is not None and guard_result.get("_loaded_uri") != expected_source[1]:
                            return None
                    elif not guard_result:
                        logger.warning(
                            "Apple Music ShareLink pre-play authority changed; refusing play"
                        )
                        return None
                if expected_snapshot is not None:
                    # No await after the policy/intent/epoch guard: the owning
                    # event loop cannot announce newer intent before final Play.
                    # This bounded final UPnP
                    # transaction serializes in-process authority and rechecks
                    # external Sonos queue/transport/volume/mute immediately before play.
                    played = self._play_queue_item_if_unchanged_sync(
                        queue_number - 1,
                        int(expected_queue_size) + 1,
                        expected_snapshot,
                        queue_uid=str(queue_uid),
                        max_volume=final_max_volume, expected_source=expected_source,
                    )
                    if not played:
                        logger.warning(
                            "Apple Music ShareLink queue/transport changed at final play boundary; refusing play"
                        )
                        return None
                else:
                    await self._safe_mutation_call(self._device.play_from_queue, queue_number - 1)
                return queue_number, expected_snapshot, queue_uid, final_max_volume

            proof = await mutation_runner(_setup) if mutation_runner else await _setup()
            if proof is None:
                return False
            queue_number, expected_snapshot, queue_uid, final_max_volume = proof
            verified = True
            if expected_snapshot is not None:
                verified = await self._verify_queue_playback_started(
                    queue_number - 1, int(expected_queue_size) + 1, expected_snapshot,
                    queue_uid=str(queue_uid), max_volume=final_max_volume,
                )
            # Verification can fail because a newer manual Pause won. Always
            # consult authority so callers report that takeover truthfully.
            if verification_boundary_guard is not None:
                # No suspension between real proof and historical authority capture.
                # Also classify authority loss when the physical verifier fails.
                if not verification_boundary_guard():
                    return False
            elif verification_guard is not None and not await verification_guard():
                return False
            if not verified:
                return False
            logger.info(
                "Playing verified Apple Music share-link item id=%s at queue=%s",
                provider_id, queue_number,
            )
            return True
        except CircuitBreakerOpen:
            return False
        except Exception as exc:
            logger.error(
                "Exact Apple Music share-link playback failed: %s; "
                "any successful append is retained rather than risking removal "
                "of a concurrently edited user queue",
                exc, exc_info=True,
            )
            return False

    def _queue_item_snapshot_sync(
        self, index: int, timeout: float | None = None,
    ) -> tuple | None:
        kwargs = {} if timeout is None else {"timeout": timeout}
        response = self._device.contentDirectory.Browse(
            [
                ("ObjectID", "Q:0"),
                ("BrowseFlag", "BrowseDirectChildren"),
                ("Filter", "*"),
                ("StartingIndex", index),
                ("RequestedCount", 1),
                ("SortCriteria", ""),
            ],
            **kwargs,
        )
        if int(response.get("NumberReturned") or 0) != 1:
            return None
        return (
            str(response.get("UpdateID") or ""),
            int(response.get("TotalMatches") or 0),
            str(response.get("Result") or ""),
        )

    @staticmethod
    def _final_timeout(deadline: float) -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("assisted Sonos final transaction exceeded budget")
        return remaining

    def _play_source_fingerprint_sync(self, budget: float) -> tuple | None:
        deadline = time.monotonic() + budget
        media = self._device.avTransport.GetMediaInfo(
            [("InstanceID", 0)], timeout=self._final_timeout(deadline),
        )
        position = self._device.avTransport.GetPositionInfo(
            [("InstanceID", 0)], timeout=self._final_timeout(deadline),
        )
        fields = (media.get("CurrentURI"), position.get("TrackURI"),
                  media.get("CurrentURIMetaData"), position.get("TrackMetaData"))
        return fields if all(isinstance(value, str) for value in fields) else None

    def _play_queue_item_if_unchanged_sync(
        self, index: int, expected_queue_size: int, expected_snapshot: tuple,
        *, queue_uid: str, max_volume: int | None, expected_source: tuple,
        still_current=None, expected_resources=None,
        expected_play_mode="NORMAL",
    ) -> bool:
        """Bounded final queue/ownership proof and play with no HomeHub await.

        This deliberately runs on the event-loop thread only after the async
        lifecycle guard. Every Sonos network call receives the remaining shared
        budget, bounding the event-loop stall while preventing in-process
        lifecycle state from advancing between permission and actuation.
        """
        if expected_play_mode != "NORMAL" and not expected_resources:
            return False
        deadline = time.monotonic() + ASSISTED_FINAL_BUDGET_SECONDS
        def timeout() -> float:
            return self._final_timeout(deadline)

        settings_result = self._device.avTransport.GetTransportSettings(
            [("InstanceID", 0)], timeout=timeout(),
        )
        if str(settings_result.get("PlayMode") or "").upper() != expected_play_mode:
            return False
        transport = self._device.avTransport.GetTransportInfo(
            [("InstanceID", 0)], timeout=timeout(),
        )
        state = str(transport.get("CurrentTransportState") or "").upper()
        if state not in {"STOPPED", "NO_MEDIA_PRESENT"}:
            return False
        volume = self._device.renderingControl.GetVolume(
            [("InstanceID", 0), ("Channel", "Master")], timeout=timeout(),
        )
        current_volume = int(volume.get("CurrentVolume") or 0)
        mute = self._device.renderingControl.GetMute(
            [("InstanceID", 0), ("Channel", "Master")], timeout=timeout(),
        )
        if not _confirmed_unmuted(mute):
            return False
        if current_volume <= 0 or (max_volume is not None and current_volume != max_volume):
            return False
        snapshot = self._queue_item_snapshot_sync(index, timeout=timeout())
        if snapshot != expected_snapshot or snapshot[1] != int(expected_queue_size):
            return False

        # Recheck the positively admitted source immediately before replacing it.
        # Queue revision alone does not prove source ownership. UPnP is not CAS.
        if (expected_source is None or str(self._device.uid) != queue_uid
                or self._play_source_fingerprint_sync(timeout()) != expected_source):
            return False
        if still_current is not None and (not still_current() or self._device.is_coordinator is not True):
            return False
        uri = f"x-rincon-queue:{queue_uid}#0"
        self._device.avTransport.SetAVTransportURI(
            [("InstanceID", 0), ("CurrentURI", uri), ("CurrentURIMetaData", "")],
            timeout=timeout(),
        )
        media = self._device.avTransport.GetMediaInfo(
            [("InstanceID", 0)], timeout=timeout(),
        )
        if media.get("CurrentURI") != uri:
            return False
        if expected_play_mode != "NORMAL":
            settings = self._device.avTransport.GetTransportSettings(
                [("InstanceID", 0)], timeout=timeout(),
            )
            if str(settings.get("PlayMode") or "").upper() != expected_play_mode:
                return False
        if still_current is not None and (not still_current() or self._device.is_coordinator is not True):
            return False
        self._device.avTransport.Seek(
            [("InstanceID", 0), ("Unit", "TRACK_NR"), ("Target", index + 1)],
            timeout=timeout(),
        )

        # The explicit HomeHub request owns this bounded transport transaction
        # after the async guard. Re-prove the prepared source/track and every
        # externally mutable ownership fact after setup and immediately before
        # Play so a competing Sonos-app action that wins during setup aborts.
        media = self._device.avTransport.GetMediaInfo(
            [("InstanceID", 0)], timeout=timeout(),
        )
        if str(media.get("CurrentURI") or "") != uri:
            return False
        position = self._device.avTransport.GetPositionInfo(
            [("InstanceID", 0)], timeout=timeout(),
        )
        if (int(position.get("Track") or 0) != index + 1
                or (expected_resources is not None
                    and position.get("TrackURI") not in expected_resources)):
            return False
        settings_result = self._device.avTransport.GetTransportSettings(
            [("InstanceID", 0)], timeout=timeout(),
        )
        if str(settings_result.get("PlayMode") or "").upper() != expected_play_mode:
            return False
        transport = self._device.avTransport.GetTransportInfo(
            [("InstanceID", 0)], timeout=timeout(),
        )
        state = str(transport.get("CurrentTransportState") or "").upper()
        if state not in {"STOPPED", "NO_MEDIA_PRESENT"}:
            return False
        snapshot = self._queue_item_snapshot_sync(index, timeout=timeout())
        if snapshot != expected_snapshot or snapshot[1] != int(expected_queue_size):
            return False
        volume = self._device.renderingControl.GetVolume(
            [("InstanceID", 0), ("Channel", "Master")], timeout=timeout(),
        )
        mute = self._device.renderingControl.GetMute(
            [("InstanceID", 0), ("Channel", "Master")], timeout=timeout(),
        )
        current_volume = int(volume.get("CurrentVolume") or 0)
        if not _confirmed_unmuted(mute) or current_volume <= 0:
            return False
        if max_volume is not None and current_volume != max_volume:
            return False
        if still_current is not None and (not still_current() or self._device.is_coordinator is not True):
            return False
        self._device.avTransport.Play(
            [("InstanceID", 0), ("Speed", 1)], timeout=timeout(),
        )
        return True

    async def _verify_queue_playback_started(
        self, index: int, expected_queue_size: int, expected_snapshot: tuple,
        *, queue_uid: str, max_volume: int | None, still_current=None, expected_resources=None,
        expected_play_mode="NORMAL",
    ) -> bool:
        """Prove that the exact queued track actually entered advancing playback.

        A successful UPnP ``Play`` response is only command acceptance. For the
        assisted-playback contract we additionally require the same queue object
        and queue source to remain selected, transport to reach PLAYING, and the
        reported relative position to advance by at least one second inside a
        bounded window. Any ownership/source/queue/volume mismatch fails closed.
        """
        deadline = time.monotonic() + ASSISTED_START_VERIFY_SECONDS
        track_checks = (expected_resources,) if expected_resources is not None else ()
        if expected_play_mode != "NORMAL":
            if not expected_resources:
                return False
            track_checks = (expected_resources, expected_play_mode)
        first_playing_position: float | None = None
        saw_playing = False

        while time.monotonic() < deadline:
            if still_current is not None and not still_current():
                return False
            remaining = deadline - time.monotonic()
            sample_budget = min(ASSISTED_START_SAMPLE_BUDGET_SECONDS, remaining)
            if sample_budget <= 0:
                break
            try:
                sample = await self._breaker.call(
                    asyncio.to_thread,
                    self._playback_start_sample_sync,
                    index, expected_queue_size, expected_snapshot,
                    queue_uid, max_volume, sample_budget,
                    *track_checks,
                    call_timeout=sample_budget,
                )
            except Exception as exc:
                logger.warning("Assisted playback start verification failed: %s", exc)
                return False
            if sample is None:
                return False

            state = str(sample.get("state") or "").upper()
            position = sample.get("position")
            if state == "PLAYING":
                saw_playing = True
                if position is not None:
                    position = float(position)
                    if first_playing_position is None:
                        first_playing_position = position
                    elif position - first_playing_position >= ASSISTED_START_MIN_ADVANCE_SECONDS:
                        return True
            elif state == "PAUSED_PLAYBACK":
                return False
            elif saw_playing and state not in {"TRANSITIONING"}:
                return False
            elif state not in {"STOPPED", "NO_MEDIA_PRESENT", "TRANSITIONING"}:
                return False

            sleep_for = min(ASSISTED_START_POLL_SECONDS, max(0.0, deadline - time.monotonic()))
            if sleep_for > 0:
                await asyncio.sleep(sleep_for)
        return False

    def _playback_start_sample_sync(
        self, index: int, expected_queue_size: int, expected_snapshot: tuple,
        queue_uid: str, max_volume: int | None, budget_seconds: float, expected_resources=None,
        expected_play_mode="NORMAL",
    ) -> dict[str, Any] | None:
        """Return one bounded exact-owner playback-start sample or fail closed."""
        deadline = time.monotonic() + max(0.05, float(budget_seconds))

        def timeout() -> float:
            return self._final_timeout(deadline)

        settings_result = self._device.avTransport.GetTransportSettings(
            [("InstanceID", 0)], timeout=timeout(),
        )
        if str(settings_result.get("PlayMode") or "").upper() != expected_play_mode:
            return None

        media = self._device.avTransport.GetMediaInfo(
            [("InstanceID", 0)], timeout=timeout(),
        )
        expected_uri = f"x-rincon-queue:{queue_uid}#0"
        if str(media.get("CurrentURI") or "") != expected_uri:
            return None

        position = self._device.avTransport.GetPositionInfo(
            [("InstanceID", 0)], timeout=timeout(),
        )
        if (int(position.get("Track") or 0) != index + 1
                or (expected_resources is not None
                    and position.get("TrackURI") not in expected_resources)):
            return None

        snapshot = self._queue_item_snapshot_sync(index, timeout=timeout())
        if snapshot != expected_snapshot or snapshot[1] != int(expected_queue_size):
            return None

        volume = self._device.renderingControl.GetVolume(
            [("InstanceID", 0), ("Channel", "Master")], timeout=timeout(),
        )
        mute = self._device.renderingControl.GetMute(
            [("InstanceID", 0), ("Channel", "Master")], timeout=timeout(),
        )
        current_volume = int(volume.get("CurrentVolume") or 0)
        if not _confirmed_unmuted(mute) or current_volume <= 0:
            return None
        if max_volume is not None and current_volume != max_volume:
            return None

        transport = self._device.avTransport.GetTransportInfo(
            [("InstanceID", 0)], timeout=timeout(),
        )
        return {
            "state": str(transport.get("CurrentTransportState") or "").upper(),
            "position": self._parse_hms(position.get("RelTime")),
        }

    @staticmethod
    def _canonical_apple_music_share_link(share_url: str) -> str | None:
        from soco.plugins.sharelink import AppleMusicShare

        return AppleMusicShare().canonical_uri(share_url)

    def _add_apple_music_share_link_sync(self, share_url: str) -> int:
        from soco.plugins.sharelink import ShareLinkPlugin

        return ShareLinkPlugin(self._device).add_share_link_to_queue(share_url)

    async def poll_state_loop(self, ws_manager) -> None:
        """
        Continuously poll Sonos state and broadcast changes via WebSocket.

        Runs as a background task. Detects track changes, play/pause,
        volume adjustments from the Sonos app or physical controls. When
        attach_event_logger() has been called, also emits skip events for
        track changes that look like user skips (track changed while the
        prior track's last-observed position was below the natural-end
        threshold — see _classify_track_change).
        """
        logger.info("Starting Sonos state polling")

        while True:
            try:
                if self._heartbeat is not None:
                    self._heartbeat.tick("sonos")
                status = await self.get_status()

                # Only broadcast if something changed
                if status != self._last_status:
                    # Off-dashboard track-boundary detection before stamping
                    # _last_status. Best-effort - never raises.
                    if self._last_status is not None:
                        try:
                            await self._maybe_emit_skip(self._last_status, status)
                        except Exception:
                            logger.debug("skip-emit failed", exc_info=True)
                    self._last_status = status
                    await ws_manager.broadcast("sonos_update", status)

                await asyncio.sleep(2)
            except asyncio.CancelledError:
                logger.info("Sonos polling stopped")
                break
            except Exception as e:
                logger.error(f"Sonos polling error: {e}")
                await asyncio.sleep(5)

    @staticmethod
    def _parse_hms(s: Optional[str]) -> Optional[float]:
        """Parse Sonos' ``H:MM:SS`` / ``MM:SS`` time string into seconds.

        Returns None on empty / malformed input. SoCo returns ``"0:00:00"``
        when transport is idle and ``"NOT_IMPLEMENTED"`` for some sources
        (streams without duration). Both yield None.
        """
        if not s or s == "NOT_IMPLEMENTED":
            return None
        try:
            parts = [float(p) for p in s.split(":")]
        except ValueError:
            return None
        if len(parts) == 3:
            h, m, sec = parts
            return h * 3600 + m * 60 + sec
        if len(parts) == 2:
            m, sec = parts
            return m * 60 + sec
        return None

    async def _surrender_owned_queue_for_track_change(self, *, reason: str) -> None:
        """Surrender cleanup authority on any external track boundary."""
        if self._audio_ownership is None:
            return
        from backend.services.audio_ownership import MANUAL_TRANSPORT_DIMENSIONS
        try:
            await self._audio_ownership.invalidate_manual(
                MANUAL_TRANSPORT_DIMENSIONS,
                source="sonos_poll",
                reason=reason,
            )
        except Exception:
            logger.debug(
                "track-change audio ownership invalidation failed",
                exc_info=True,
            )

    async def _maybe_emit_skip(self, prev: dict, new: dict) -> None:
        """Emit ``event_type='skip'`` when a track change looks like a user skip.

        Heuristic: title changed AND the prior track's last-observed
        position was below the natural-end threshold. Natural end = within
        10s of duration OR position >= 80% of duration. Stream sources
        without a parsable duration are treated as natural-end (we can't
        tell skip from track-end on Spotify/Apple Music radio streams, so
        we err on the side of not polluting the bandit signal).

        Matches the bandit's PENALTY_SKIP window indirectly: the bandit's
        ``retrain`` only counts a skip when it follows an ``auto_play``
        within 30s (music_bandit.py:355–363). Skips outside that window
        land in the table but don't penalize the arm — same intent.

        Event logging is optional. When the shared audio ownership authority
        is attached, a confirmed off-dashboard skip also invalidates conflicting
        autonomous queue/transport leases before a later mode-exit cleanup can
        mistake the user-controlled session for HomeHub-owned state.
        """
        prev_title = (prev.get("track") or "").strip()
        new_title = (new.get("track") or "").strip()
        # No emission if title didn't actually change. Empty-string
        # transitions (idle → first track or last track → stop) also skip.
        if not prev_title or not new_title or prev_title == new_title:
            return
        # Only consider PLAYING-to-PLAYING transitions. A pause/stop in
        # between is the user actively controlling, not a skip signal.
        if prev.get("state") != "PLAYING" or new.get("state") != "PLAYING":
            return

        # Capture exact learning provenance before the manual-takeover
        # invalidation below removes the shared lease. This does not preserve
        # device authority; it only lets a later proven skip attach to the
        # HomeHub favorite/container that actually started the session.
        learning_session = await capture_owned_music_session(
            self._audio_ownership,
        )

        # Sonos exposes only coarse position evidence here, so HomeHub cannot
        # prove whether an off-dashboard boundary was a natural queue advance
        # or a physical/app Next/Previous. Manual intent must win: surrender
        # destructive queue/transport cleanup authority for every such boundary.
        await self._surrender_owned_queue_for_track_change(
            reason="off_dashboard_track_boundary",
        )

        position_s = self._parse_hms(prev.get("position"))
        duration_s = self._parse_hms(prev.get("duration"))
        if position_s is None or duration_s is None or duration_s <= 0:
            return  # ownership already surrendered; skip learning is ambiguous

        # Keep the historical broad heuristic only for preference logging.
        natural_end_threshold = max(duration_s - 10.0, 0.8 * duration_s)
        if position_s >= natural_end_threshold:
            return

        # Preference logging remains optional. mode_at_time mirrors the
        # dashboard-skip path; weather_class is best-effort downstream.
        if self._event_logger is not None:
            mode = self._automation.current_mode if self._automation else None
            try:
                await self._event_logger.log_sonos_event(
                    event_type="skip",
                    favorite_title=(
                        learning_session.favorite_title
                        if learning_session is not None else prev_title
                    ),
                    mode_at_time=(
                        learning_session.mode
                        if learning_session is not None else mode
                    ),
                    triggered_by="off_dashboard",
                    weather_class=(
                        learning_session.weather_class
                        if learning_session is not None else None
                    ),
                    session_id=(
                        learning_session.session_id
                        if learning_session is not None else None
                    ),
                    ownership_lease_id=(
                        learning_session.ownership_lease_id
                        if learning_session is not None else None
                    ),
                )
            except Exception:
                logger.debug("event_logger.log_sonos_event raised", exc_info=True)

        logger.info(
            "Sonos skip detected (off-dashboard): '%s' at %.0fs / %.0fs",
            prev_title, position_s, duration_s,
        )
