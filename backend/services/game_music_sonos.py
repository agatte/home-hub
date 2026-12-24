"""Opt-in game music. The coordinator serializes observations and commands.

Only start on an unloaded speaker. Native NORMAL queue advance supplies a
bounded mix. STOPPED never proves a natural end and paused queues are retained.
"""
import asyncio
from dataclasses import replace
from time import monotonic
from xml.etree import ElementTree as ET

from backend.services.audio_ownership import AUDIO_DIMENSIONS
from backend.services.music_continuation import QueuedSong
from backend.services.music_favorite_execution import _prepared_queue, _queue_prefix_sync
from backend.services.music_mix_execution import _item_matches
from backend.services.music_queue_identity import play_source_fingerprint, same_manual_source
from backend.services.music_selected_plan import _exact_song
from backend.services.music_sustained_listening import (
    MAX_SAMPLE_GAP, MAX_VALIDATION_AGE, NEAR_END_SECONDS, QueueProof,
    _same_track, continuous_progress, sample_cursor, should_refill,
)
from backend.services.playlist_catalog import VerifiedMusicCandidate


def _require(condition):
    if not condition:
        raise ValueError("Game playback proof unavailable")


def _members(sonos, candidates, *, minimum=2):
    _require(isinstance(candidates, tuple) and minimum <= len(candidates) <= 6)
    songs = []
    for member in candidates:
        _require(isinstance(member, VerifiedMusicCandidate))
        song = QueuedSong(member.provider_id, member.title, member.metadata["artist_name"])
        _require(song.artist and song.title and _exact_song(member, song.provider_id, song.title, song.artist))
        _require(sonos._canonical_apple_music_share_link(member.uri) == f"song:{song.provider_id}")
        songs.append(song)
    _require(len({song.provider_id for song in songs}) == len(songs))
    return tuple(songs)


def _neutral(sonos, evidence):
    return (sonos.prepare_unloaded(evidence) and evidence.get("queue_uid")
            and play_source_fingerprint(evidence) == ("", "", "", "")
            and type(evidence["volume"]) is int and evidence["volume"] <= 100)


class GameMusicSonos:
    def __init__(self, sonos, ownership):
        self._sonos = sonos
        self._ownership = ownership
        self._generation = 0
        self.forget()

    def forget(self):
        self._generation += 1
        self._proof = self._cursor = self._token = self._device = self._manual = None
        self._paused = self._prefix = None
        self._started_at = None
        self.game = None
        self.played_ids = ()

    def _active(self):
        return (self._token is not None and self._sonos.connected
                and self._sonos.device is self._device
                and self._manual == self._ownership.capture_selected_manual_intent()
                and self._ownership.opportunistic_is_current(self._token))

    def has_session(self):
        return self._proof is not None and self._active()

    def playing_owned(self):
        return self._paused is None and self.has_session()

    def remaining_capacity(self):
        return 32 - (self._proof.total_tracks if self._proof else 0)

    def needs_refill(self) -> bool:
        """A planning hint only. Require observed progress since the start."""
        return bool(
            self.playing_owned() and self.remaining_capacity() and self._cursor
            and self._cursor.observed_at > self._started_at
            and 0 <= monotonic() - self._cursor.observed_at <= MAX_SAMPLE_GAP
            and should_refill(self._proof, self._cursor, started_at=self._started_at)
        )

    async def refill(self, candidates, current) -> int:
        """Append once to an advancing mix. Never select, resume or change volume.

        Return the confirmed append count. A declined plan keeps the old
        receipt. A disputed source or uncertain submission retires it.
        """
        if not self.needs_refill():
            return 0
        generation, original, cursor = self._generation, self._proof, self._cursor
        task = asyncio.current_task()
        validated = monotonic()
        attempted = disputed = confirmed = False

        def valid():
            return (not task.cancelling() and generation == self._generation
                    and self._proof is original and self._cursor is cursor
                    and self.playing_owned() and current() is True)

        def append():
            nonlocal attempted, disputed
            proof, prefix, previous = original, self._prefix, cursor
            sonos, device = self._sonos, self._device
            if not valid():
                return None
            rows = _queue_prefix_sync(device, proof.total_tracks, proof.revision)
            if rows != prefix:
                disputed = True
                return None
            for member, song in zip(candidates, songs):
                if not valid():
                    return None
                before = sonos._prepare_evidence_sync()
                fresh = sample_cursor(proof, before, now=monotonic())
                if not _same_track(previous, fresh) or not _same_track(cursor, fresh):
                    disputed = True
                    return None
                if not valid():
                    return None
                if not attempted and not 0 <= monotonic() - validated <= MAX_VALIDATION_AGE:
                    return None
                if fresh.duration - fresh.position < NEAR_END_SECONDS:
                    if not attempted:
                        return None
                    # Only time ran short. Recheck the verified prefix below.
                    break

                attempted = True
                size = sonos._add_apple_music_share_link_sync(member.uri)
                if type(size) is not int or size != proof.total_tracks + 1 or not valid():
                    return None
                after = sonos._prepare_evidence_sync()
                revision = after["queue_update_id"]
                if (not revision or revision == proof.revision
                        or not same_manual_source(dict(before, queue_size=size, queue_update_id=revision), after)):
                    return None
                rows = _queue_prefix_sync(device, size, revision)
                if (not rows or rows[:-1] != prefix
                        or not _item_matches((revision, size, rows[-1]), song.provider_id, size)):
                    return None
                proof = replace(proof, revision=revision, songs=proof.songs + (song,))
                prefix, previous = rows, fresh

            # The final browse may itself overlap a stop or another writer.
            evidence = sonos._prepare_evidence_sync()
            last = sample_cursor(proof, evidence, now=monotonic())
            if _same_track(previous, last) and _same_track(cursor, last) and valid():
                return proof, prefix, last
            return None

        async def operation():
            # Keep cancellation visible while the settled worker drains.
            return await asyncio.create_task(self._sonos._safe_mutation_call(append))

        try:
            songs = _members(self._sonos, candidates, minimum=1)
            if (len(songs) > self.remaining_capacity() or not valid()
                    or {s.provider_id for s in songs}.intersection(s.provider_id for s in original.songs)):
                return 0
            allowed, result = await self._ownership.run_if_opportunistic(self._token, operation)
            if not allowed or not result or not valid():
                return 0
            self._proof, self._prefix, self._cursor = result
            confirmed = True
            return self._proof.total_tracks - original.total_tracks
        except Exception:
            return 0
        finally:
            if generation == self._generation and (disputed or (attempted and not confirmed)):
                self.forget()

    async def _same_queue(self):
        proof = self._proof
        rows = await self._sonos._safe_mutation_call(
            _queue_prefix_sync, self._device, proof.total_tracks, proof.revision,
        )
        return rows is not None and rows == self._prefix and self.has_session()

    def _pause(self, evidence, valid):
        # The generic conditional cleanup helper accepts "already paused" (701).
        # That is not a receipt authorizing a later automatic launch.
        device = self._device
        _require(valid() and same_manual_source(evidence, self._sonos._prepare_evidence_sync()) and valid())
        device.pause()

    def _advance(self, evidence):
        cursor = sample_cursor(self._proof, evidence, now=monotonic())
        previous = self._cursor
        _require(cursor and self._active())
        if cursor.track == previous.track and cursor.position == previous.position:
            # Two immediate checks can share a whole-second player timestamp.
            _require(cursor.duration == previous.duration and cursor.observed_at - previous.observed_at <= 2)
            return
        _require(continuous_progress(previous, cursor))
        if cursor.track != previous.track:
            self.played_ids += (self._proof.songs[cursor.track - self._proof.offset - 1].provider_id,)
        self._cursor = cursor

    async def observe(self):
        try:
            generation = self._generation
            evidence = await self._sonos.get_prepare_evidence()
            _require(evidence and generation == self._generation)
            volume = evidence["volume"]
            _require(type(volume) is int and 0 < volume <= 100)
            if self._paused is not None:
                _require(self.has_session() and evidence == self._paused and await self._same_queue())
                return "neutral", volume
            if self._proof is None and _neutral(self._sonos, evidence):
                free = await self._ownership.capture_opportunistic(AUDIO_DIMENSIONS)
                return ("neutral" if free else "external"), volume
            state = evidence["transport_state"]
            if state == "PLAYING" and self._proof:
                self._advance(evidence)
                return "owned", volume
            self.forget()
            return {"PAUSED_PLAYBACK": "paused", "STOPPED": "stopped"}.get(state, "external"), volume
        except Exception:
            self.forget()
            return "unknown", 0

    async def stop(self, current):
        if self._proof is None or self._paused is not None:
            return "idle"
        return await self._run(None, (), None, current)

    async def update(self, game, candidates, volume_cap, current):
        if (game not in ("valheim", "rust", "league_of_legends")
                or type(volume_cap) is not int or not 0 < volume_cap <= 100):
            return "suppressed"
        return await self._run(game, candidates, volume_cap, current)

    async def _run(self, game, candidates, cap, current):
        generation = self._generation
        keep = False
        attempted = False
        sonos = self._sonos
        owner = self._ownership

        task = asyncio.current_task()

        def valid():
            return (not task.cancelling() and generation == self._generation
                    and self._active() and current() is True)

        try:
            start = self._proof is None
            retained = self._paused is not None
            change = game is not None and game != self.game
            songs = _members(sonos, candidates) if change else ()
            _require(change or candidates == ())
            if start:
                self._device = sonos.device
                self._manual = owner.capture_selected_manual_intent()
                initial = await sonos.get_prepare_evidence()
                _require(_neutral(sonos, initial) and current() is True
                         and generation == self._generation and sonos.device is self._device
                         and owner.capture_selected_manual_intent() == self._manual)
                token = await owner.capture_opportunistic(AUDIO_DIMENSIONS, claim=True)
                _require(generation == self._generation)
                self._token = token
            _require(valid())

            async def operation():
                nonlocal attempted
                evidence = await sonos.get_prepare_evidence()
                _require(valid() and evidence and evidence["queue_uid"] == str(self._device.uid))
                if start:
                    _require(initial == evidence)
                elif retained:
                    _require(evidence == self._paused)
                else:
                    self._advance(evidence)
                if not start:
                    _require(await self._same_queue() and valid())
                if game is None:
                    # A pause leaves the owner's volume intact. No fade-and-restore
                    # write after transport ownership has been relinquished.
                    attempted = True
                    await asyncio.create_task(sonos._safe_mutation_call(self._pause, evidence, valid))
                    after = await sonos.get_prepare_evidence()
                    _require(valid() and same_manual_source(dict(evidence, transport_state="PAUSED_PLAYBACK"), after))
                    self._paused = after
                    self.game = self._cursor = None
                    self.played_ids = ()
                    return "paused"

                if change:
                    _require(evidence["queue_size"] + len(songs) <= 32)
                lowered = evidence["volume"] > cap
                if lowered:
                    attempted = True
                    if start:
                        result = await sonos.clamp_prepared_volume(self._device, evidence, cap, valid)
                        _require(result["status"] == "ready")
                    else:
                        _require(await sonos.set_volume_if_playback_unchanged(
                            evidence, cap, still_allowed=lambda: valid() and self._device.is_coordinator and valid(),
                        ))
                        self._proof = replace(self._proof, volume=cap)
                    after = await sonos.get_prepare_evidence()
                    _require(valid() and same_manual_source(dict(evidence, volume=cap), after))
                    if retained:
                        _require(after["position"] == evidence["position"])
                    evidence = after
                if not change:
                    return "lowered" if lowered else "playing"

                attempted = True
                # _settled_thread_call may uncancel its own task while draining.
                # Keep the coordinator cancellation visible at every later write.
                return await asyncio.create_task(sonos._safe_mutation_call(
                    self._stage, evidence, songs, candidates, valid, retained,
                ))

            admitted, result = await owner.run_if_opportunistic(self._token, operation)
            _require(admitted and valid())
            if not change:
                keep = True
                return result

            proof, snapshot, resources, prefix = result
            verified = await sonos._verify_queue_playback_started(
                proof.offset, proof.total_tracks, snapshot, queue_uid=proof.uid,
                max_volume=proof.volume, still_current=valid, expected_resources=resources,
            )
            _require(verified and valid())
            evidence = await sonos.get_prepare_evidence()
            cursor = sample_cursor(proof, evidence, now=monotonic())
            _require(valid() and cursor and cursor.track == proof.offset + 1)
            self._proof, self._cursor, self.game = proof, cursor, game
            self._started_at = cursor.observed_at
            self._prefix, self._paused = prefix, None
            self.played_ids = (songs[0].provider_id,)
            keep = True
            return "started"
        except Exception:
            return "indeterminate" if attempted else "suppressed"
        finally:
            if not keep and generation == self._generation:
                self.forget()

    def _stage(self, evidence, songs, candidates, valid, retained):
        """Settled worker. Recheck exact prefix, transport and ownership per write."""
        sonos = self._sonos
        device = self._device
        offset = evidence["queue_size"]
        uid, volume = evidence["queue_uid"], evidence["volume"]
        _require(valid() and uid and str(device.uid) == uid)
        unchanged = (lambda a, b: a == b) if retained else same_manual_source
        prefix = _queue_prefix_sync(device, offset, evidence["queue_update_id"]) if offset else ()
        _require(prefix is not None and (not offset or prefix == self._prefix))
        for index, member in enumerate(candidates, offset):
            _require(valid() and unchanged(evidence, sonos._prepare_evidence_sync()) and valid())
            position = sonos._add_apple_music_share_link_sync(member.uri)
            _require(type(position) is int and position == index + 1 and valid())
            after = sonos._prepare_evidence_sync()
            revision = after["queue_update_id"]
            _require(revision and revision != evidence["queue_update_id"])
            rows = _queue_prefix_sync(device, position, revision)
            _require(rows and rows[:-1] == prefix and _item_matches(
                (revision, position, rows[-1]), member.provider_id, position,
            ))
            if offset:
                _require(unchanged(dict(evidence, queue_update_id=revision, queue_size=position), after))
            else:
                first = sonos._queue_item_snapshot_sync(0, 1.0)
                _require(_prepared_queue(after, first, uid=uid, volume=volume)
                         and _item_matches(first, songs[0].provider_id, position))
            prefix, evidence = rows, after

        proof = QueueProof(uid, revision, evidence["queue_first_item_hash"], volume, songs, offset)
        snapshot = sonos._queue_item_snapshot_sync(offset, 1.0)
        _require(proof.valid() and _item_matches(snapshot, songs[0].provider_id, proof.total_tracks)
                 and snapshot[0] == revision)
        resources = {node.text for node in ET.fromstring(prefix[offset])
                     if node.tag.rsplit("}", 1)[-1] == "res"}
        _require(valid() and unchanged(evidence, sonos._prepare_evidence_sync()) and valid())
        if offset:
            # Seek within our own queue. A switch during playback never sends Play.
            device.avTransport.Seek([("InstanceID", 0), ("Unit", "TRACK_NR"),
                                     ("Target", offset + 1)], timeout=1.0)
            if retained:
                # Only our own verified pause can enter here. Re-prove the new
                # selection before Play. A stop or a transport change abstains.
                selected = sonos._prepare_evidence_sync()
                _require(all(selected[key] == evidence[key] for key in (
                    "queue_uid", "queue_update_id", "queue_size", "queue_first_item_hash",
                    "current_uri", "coordinator", "play_mode", "transport_state", "volume", "mute",
                )))
                _require(selected["queue_track"] == offset + 1 and selected["queue_track_uri"] in resources
                         and selected["position"] in ("0:00:00", "00:00:00") and valid())
                device.avTransport.Play([("InstanceID", 0), ("Speed", 1)], timeout=1.0)
        else:
            _require(sonos._play_queue_item_if_unchanged_sync(
                0, proof.total_tracks, snapshot, queue_uid=uid, max_volume=volume,
                expected_source=play_source_fingerprint(evidence),
                still_current=valid, expected_resources=resources,
            ))
        return proof, snapshot, resources, prefix
