"""Explicit selected playback under the caller's shared manual audio lock.

Existing queue entries are preserved as opaque identity evidence, not owned
music. Only the new suffix earns continuation authority. Never retry or clear.
"""
from __future__ import annotations

import hashlib
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import urlsplit

from soco.exceptions import SoCoUPnPException

from backend.services.music_continuation import MAX_CONTINUATION_TRACKS
from backend.services.music_manual_policy import selected_play_volume
from backend.services.music_mix_execution import MixStartResult, _item_matches
from backend.services.music_queue_identity import (
    apple_song_id, play_source_fingerprint, same_manual_source, selected_apple_source,
)
from backend.services.music_repeat_selection import _song_resources
from backend.services.music_favorite_execution import _resolve_live_container, to_didl_string
from backend.services.music_selected_plan import MAX_CATALOG_TRACKS, MAX_SELECTED_TRACKS, _exact_song
from backend.services.music_sustained_listening import (
    MANUAL_READ_SECONDS, MAX_MANUAL_QUEUE_TRACKS, MAX_QUEUE_TRACKS, _read_rows_sync,
)

_NORMALIZABLE_MODES = {
    "NORMAL", "SHUFFLE", "SHUFFLE_NOREPEAT", "REPEAT_ALL",
    "REPEAT_ONE", "SHUFFLE_REPEAT_ONE",
}
_IDLE = {"STOPPED", "NO_MEDIA_PRESENT"}
_ORDINARY_SCHEMES = {
    "x-sonos-http", "x-sonosapi-hls-static", "x-sonosapi-hls",
    "x-sonosapi-stream", "x-sonosapi-radio",
}


@dataclass(frozen=True)
class ManualStartProof:
    first: tuple
    uid: str
    volume: int
    device: object
    rows: tuple[str, ...]
    offset: int


def ordinary_source(sonos, evidence):
    if not isinstance(evidence, dict):
        return False
    uid = evidence.get("queue_uid")
    size = evidence.get("queue_size")
    state = evidence.get("transport_state")
    volume = evidence.get("volume")
    if (
        not uid or not evidence.get("queue_update_id")
        or type(size) is not int or not 0 <= size <= MAX_MANUAL_QUEUE_TRACKS
        or evidence.get("coordinator") is not True
        or evidence.get("mute") is not False
        or type(volume) is not int or not 0 <= volume <= 100
        or evidence.get("play_mode") not in _NORMALIZABLE_MODES
        or state not in _IDLE | {"PLAYING", "PAUSED_PLAYBACK"}
    ):
        return False
    proof = play_source_fingerprint(evidence)
    if proof is None:
        return False
    uri, track, _, metadata = proof
    if not uri:
        return state in _IDLE and not any(proof)
    if uri == f"x-rincon-queue:{uid}#0":
        return size > 0
    try:
        source = urlsplit(uri)
        if source.scheme in _ORDINARY_SCHEMES:
            return bool(source.path.strip("/ "))
        if source.scheme in {"http", "https"}:
            return (
                bool(source.netloc and source.path.strip("/ "))
                and track == uri
                and sonos._stopped_http_music_metadata_matches(metadata, uri)
            )
    except ValueError:
        pass
    # TV/line-in/group follower/unknown source: no new takeover semantics.
    return False


def _verified_manual_stop(before, after):
    """A native Stop may reset the selected track while retaining its queue/source.

    Only accept the observed zero-cursor transition. The loaded source, queue
    revision, volume, mute, mode, and coordinator must remain exactly stable.
    The caller separately rechecks every queue row and current authority.
    """
    expected = dict(before, transport_state="STOPPED")
    if same_manual_source(expected, after):
        return True
    if (
        not isinstance(after, dict)
        or type(before.get("queue_track")) is not int
        or before["queue_track"] <= 0
        or type(after.get("queue_track")) is not int
        or after["queue_track"] != 0
    ):
        return False
    # Track-local fields do not identify a selected item at index zero.
    for key in ("queue_track", "queue_track_uri", "duration", "metadata", "title"):
        if key not in after or key not in before or type(after[key]) is not type(before[key]):
            return False
        expected[key] = after[key]
    return same_manual_source(expected, after)


def _manual_rows(device, size, revision):
    return _read_rows_sync(device, "Q:0", size, revision, manual=True)


def _rows(device, evidence):
    size = evidence["queue_size"]
    return _manual_rows(device, size, evidence["queue_update_id"]) if size else ()


def _exact_mix(sonos, plan):
    members = plan.candidates
    ids = tuple(item.provider_id for item in members)
    if plan.kind == "artist_mix":
        valid_size = 2 <= len(ids) <= MAX_SELECTED_TRACKS
    elif plan.kind == "catalog_selection" and plan.reason == "owner_search":
        valid_size = 1 <= len(ids) <= MAX_CATALOG_TRACKS
    else:
        return False
    if (
        plan.status != "verified_preview" or not valid_size
        or plan.actuation_allowed is not False or len(set(ids)) != len(ids)
        or plan.choice_id != plan.kind + ":" + ",".join(ids)
    ):
        return False
    return all(
        isinstance(item.metadata.get("artist_name"), str)
        and bool(item.metadata["artist_name"].strip())
        and _exact_song(item, item.provider_id, item.title, item.metadata["artist_name"])
        and sonos._canonical_apple_music_share_link(item.uri) == f"song:{item.provider_id}"
        for item in members
    )


def _exact_favorite(plan):
    if (
        plan.status != "verified_preview" or plan.kind != "favorite"
        or plan.actuation_allowed is not False or len(plan.candidates) != 1
    ):
        return False
    c = plan.candidates[0]
    return (
        c.provider == "sonos_favorite" and c.media_type == "favorite"
        and c.source in {"playlist", "favorite"} and bool(c.title and c.uri)
        and c.verified is True and c.catalog_verified is True
        and c.playback_capable and c.playback_adapter == "sonos_favorite_title"
        and c.playback_reference == c.title
        and plan.choice_id == "sonos_favorite:" + c.provider_id
        and c.provider_id == hashlib.sha256(f"{c.source}|{c.uri}".encode()).hexdigest()[:16]
    )


def _source_problem(expected, fresh):
    """Classify an already rejected observation without returning speaker data."""
    if not isinstance(fresh, dict) or fresh.keys() != expected.keys():
        return "readback"
    for check, keys in (
        ("ownership", ("queue_uid", "queue_update_id", "queue_size", "queue_first_item_hash", "coordinator")),
        ("mode", ("play_mode",)),
        ("state", ("transport_state", "volume", "mute")),
        ("cursor", ("queue_track",)),
        ("source", ("current_uri", "queue_track_uri")),
        ("metadata", ("media_metadata", "metadata", "title", "duration")),
    ):
        if any(expected.get(key) != fresh.get(key) for key in keys):
            return check
    return "readback"


def _prior_queue_intact(rows, updated, index, count=1):
    """Only one contiguous insertion. Native queue object IDs can follow their row number."""
    if updated[:index] != rows[:index] or len(updated) != len(rows) + count:
        return False
    for i in range(index, len(rows)):
        before, after = rows[i], updated[i + count]
        if before == after:
            continue
        item = ET.fromstring(before)
        if item.get("id") != f"Q:0/{i + 1}":
            return False
        item.set("id", f"Q:0/{i + 1 + count}")
        if ET.tostring(item, encoding="unicode") != after:
            return False
    return True


def _unique_container_index(rows, updated, count):
    """Find the only possible gap in resource order, then verify complete prior rows."""
    if count <= 0 or len(updated) != len(rows) + count:
        return None
    old = tuple(map(_resources, rows))
    new = tuple(map(_resources, updated))
    if not all(old) or not all(new):
        return None
    # A gap can start anywhere between the first required shift and
    # the end of the matching prefix. Overlap means ambiguous duplicates.
    right = next((i for i, value in enumerate(old) if new[i] != value), len(old))
    left = next((i + 1 for i in reversed(range(len(old))) if new[i + count] != old[i]), 0)
    if left != right or not _prior_queue_intact(rows, updated, left, count):
        return None
    return left


def _unique_insert_index(rows, updated, identity):
    """A conflicting receipt cannot select an old copy or a reordered suffix."""
    matches = []
    for index, row in enumerate(updated):
        resources = _resources(row)
        if not resources:
            return None
        if any(apple_song_id(uri) == identity for uri in resources):
            matches.append(index)
    if len(matches) != 1 or not _prior_queue_intact(rows, updated, matches[0]):
        return None
    # The caller still verifies every resource at this position and the live source.
    return matches[0]


def _resources(row):
    try:
        node = ET.fromstring(row)
        values = tuple((child.text or "").strip() for child in node
                       if child.tag.rsplit("}", 1)[-1] == "res")
        return values if values and all(values) else None
    except (TypeError, ET.ParseError):
        return None


_OVER_CAPACITY = object()


@dataclass(frozen=True)
class _CloudCopy:
    """One volatile receipt for the queued copy, never a claim about today's cloud tracks."""
    device: object
    uid: str
    revision: str
    identity: tuple
    rows_digest: bytes
    offset: int


def _cloud_identity(candidate, item):
    return (candidate.provider_id, candidate.title, candidate.uri,
            hashlib.sha256(to_didl_string(item).encode()).digest())


def _rows_digest(rows):
    return hashlib.sha256("\0".join(rows).encode()).digest()


def _existing_song(rows, identity):
    for index, row in enumerate(rows):
        resources = _resources(row)
        if resources and all(apple_song_id(uri) == identity for uri in resources):
            return index
    return None


def _existing_playlist(rows, resources):
    values = tuple(map(_resources, rows))
    for index in range(len(rows) - len(resources) + 1):
        if values[index:index + len(resources)] == resources:
            return index
    return None


def _manual_saved_expansion(device, candidate):
    """Exact native saved playlist, independent of provider or Apple identity."""
    item = _resolve_live_container(device, candidate)
    identity = getattr(item, "item_id", "")
    match = re.fullmatch(r"SQ:([0-9]+)", identity) if isinstance(identity, str) else None
    if (
        item is None or not match or getattr(item, "parent_id", None) != "SQ:"
        or candidate.uri != "file:///jffs/settings/savedqueues.rsq#" + match.group(1)
    ):
        return None
    refs = getattr(item, "resources", None) or ()
    if not refs or refs[0].uri != candidate.uri:
        return None
    response = device.contentDirectory.Browse([
        ("ObjectID", identity), ("BrowseFlag", "BrowseDirectChildren"),
        ("Filter", "*"), ("StartingIndex", 0), ("RequestedCount", 1),
        ("SortCriteria", ""),
    ], timeout=3.0)
    revision = str(response.get("UpdateID") or "")
    count = int(response.get("TotalMatches") or 0)
    if count > MAX_MANUAL_QUEUE_TRACKS:
        return _OVER_CAPACITY
    if not revision or count < 1 or int(response.get("NumberReturned") or 0) != 1:
        return None
    rows = _read_rows_sync(device, identity, count, revision, manual=True)
    if rows is None:
        return None
    resources = tuple(_resources(row) for row in rows)
    if not all(resources):
        return None
    return item, (identity, revision, rows, resources)


async def execute_selected_manual(
    sonos, plan, *, still_current, ceiling, continuation=(), single_song=False, queue_only=False,
):
    """Return (truthful receipt, optional exact start proof); caller owns audio lock."""
    attempted = False
    appended = 0
    reason = "manual_source_unavailable"
    device = sonos.device
    favorite = False
    reuse = None

    def current():
        return device is not None and sonos.device is device and still_current()

    def failure(check=None):
        diagnostic = reason
        if reuse is not None and check:
            diagnostic = "manual_queue_changed_before_play"
        elif check and (single_song or favorite) and attempted and reason not in {
            "manual_queue_error_800", "container_queue_over_capacity",
        }:
            # Reuse the queue diagnostics unless their wording assumes one song.
            prefix = "container_queue_" if favorite and check in {"receipt", "size", "identity", "position"} else "song_queue_"
            diagnostic = prefix + check
        return MixStartResult("indeterminate" if attempted else "suppressed", diagnostic, appended), None

    try:
        if not current():
            return failure()
        if not (_exact_mix(sonos, plan) or _exact_favorite(plan)):
            reason = "manual_selection_unavailable"
            return failure()
        direct = plan.reason == "owner_search"
        favorite = plan.kind == "favorite"
        keep_mode = (direct and single_song is True and plan.kind == "catalog_selection"
                     and len(plan.candidates) == 1 and not continuation)
        if type(queue_only) is not bool or (queue_only and not (
            direct and (keep_mode or favorite) and not continuation
        )):
            reason = "manual_selection_unavailable"
            return failure()
        may_reuse = not queue_only and (keep_mode or (favorite and plan.reason in {
            "owner_search", "owner_selection",
        }))
        evidence = await sonos.get_prepare_evidence()
        if (isinstance(evidence, dict) and type(evidence.get("queue_size")) is int
                and (evidence["queue_size"] > MAX_MANUAL_QUEUE_TRACKS
                     or (evidence["queue_size"] == MAX_MANUAL_QUEUE_TRACKS and not may_reuse))):
            reason = "manual_queue_capacity"
            return failure()
        if not ordinary_source(sonos, evidence):
            reason = "sonos_muted" if isinstance(evidence, dict) and evidence.get("mute") else reason
            return failure()
        play_mode = evidence["play_mode"] if keep_mode or favorite else "NORMAL"
        if (direct or play_mode != "NORMAL") and evidence["volume"] == 0:
            reason = "sonos_volume_zero"
            return failure()
        if direct and evidence["play_mode"] != play_mode:
            reason = "sonos_play_mode_owned"
            return failure()
        if selected_play_volume(evidence["volume"], ceiling()) is None:
            reason = "manual_volume_unavailable"
            return failure()
        uid = evidence["queue_uid"]
        if str(device.uid) != uid or not current():
            return failure()
        offset = evidence["queue_size"]
        rows = await sonos._safe_call(_rows, device, evidence)
        if rows is None or not same_manual_source(evidence, await sonos.get_prepare_evidence()) or not current():
            reason = "manual_queue_changed"
            return failure()

        batches = []
        capacity = MAX_MANUAL_QUEUE_TRACKS - offset
        if plan.kind in {"artist_mix", "catalog_selection"}:
            if may_reuse:
                reuse = _existing_song(rows, plan.candidates[0].provider_id)
            if reuse is None and len(plan.candidates) > capacity:
                reason = "manual_queue_capacity"
                return failure()
            members = list(plan.candidates)
            if not direct and isinstance(continuation, tuple) and len(continuation) <= MAX_CONTINUATION_TRACKS:
                try:
                    tail = []
                    seen = {item.provider_id for item in members}
                    names = {(item.metadata["artist_name"].casefold(), item.title.casefold()) for item in members}
                    for item in continuation:
                        artist = item.metadata.get("artist_name")
                        name = (artist.casefold(), item.title.casefold())
                        if (
                            not artist.strip() or item.provider_id in seen or name in names
                            or not _exact_song(item, item.provider_id, item.title, artist)
                            or sonos._canonical_apple_music_share_link(item.uri) != f"song:{item.provider_id}"
                        ):
                            raise ValueError("invalid optional continuation")
                        seen.add(item.provider_id)
                        names.add(name)
                        tail.append(item)
                    members.extend(tail[:max(0, MAX_QUEUE_TRACKS - offset - len(members))])
                except (AttributeError, TypeError, ValueError, KeyError):
                    pass
            for item in members:
                batches.append(((item.provider_id,), None,
                                lambda item=item: sonos._add_apple_music_share_link_sync(item.uri)))
        elif plan.candidates[0].source == "playlist":
            candidate = plan.candidates[0]
            expansion = await sonos._safe_call(_manual_saved_expansion, device, candidate)
            if expansion is _OVER_CAPACITY:
                reason = "manual_queue_capacity"
                return failure()
            if expansion is None or not current():
                reason = "manual_playlist_unverified"
                return failure()
            _, saved_snapshot = expansion
            resources = saved_snapshot[3]
            if may_reuse:
                reuse = _existing_playlist(rows, resources)
            if reuse is None and len(resources) > capacity:
                reason = "manual_queue_capacity"
                return failure()
            ids = (None,) * len(resources)

            def validated_playlist():
                fresh = _manual_saved_expansion(device, candidate)
                if fresh is None or fresh is _OVER_CAPACITY or fresh[1] != saved_snapshot:
                    return None
                # Refresh container before the final source/prefix proof.
                return fresh[0]

            batches.append((ids, resources, validated_playlist))

        else:
            # Cloud favorites do not provide an enumerable saved-playlist
            # expansion. Retain the established exact native object + receipt
            # contract, with complete prior-prefix and appended-row evidence.
            candidate = plan.candidates[0]
            batches.append((None, None, lambda: _resolve_live_container(device, candidate)))

        cloud = favorite and plan.candidates[0].source == "favorite"
        selected_ids = tuple(identity for ids, _, _ in batches for identity in (ids or ()))
        if cloud:
            # The browse copy can outlive a rename or removal in the Sonos app.
            # Verify the live title and resource before disturbing any queue.
            # append_one repeats this lookup immediately before the write.
            live = await sonos._safe_call(_resolve_live_container, device, candidate)
            if not live or not current():
                reason = "favorite_changed"
                return failure()
            cloud_identity = _cloud_identity(candidate, live)
            copy = getattr(sonos, "_manual_cloud_copy", None)
            if (
                may_reuse and isinstance(copy, _CloudCopy) and copy.device is device
                and copy.uid == uid and copy.revision == evidence["queue_update_id"]
            ):
                if copy.rows_digest != _rows_digest(rows):
                    # Identical revision with conflicting rows cannot establish a safe append either.
                    reason = "manual_queue_changed"
                    return failure()
                if copy.identity == cloud_identity and 0 <= copy.offset < len(rows):
                    reuse = copy.offset
            if reuse is None and capacity < 1:
                reason = "manual_queue_capacity"
                return failure()

        if reuse is not None:
            offset = reuse
            batches = []
        if (queue_only or reuse is not None) and evidence["current_uri"] == f"x-rincon-queue:{uid}#0":
            track = evidence["queue_track"]
            if (
                type(track) is not int or not 0 <= track <= len(rows)
                or (not track and evidence["transport_state"] not in _IDLE)
                or (track and evidence["queue_track_uri"] not in (_resources(rows[track - 1]) or ()))
            ):
                reason = "manual_queue_changed"
                return failure()

        async def stop_previous():
            nonlocal reason, evidence
            reason = "manual_stop_unverified"

            deadline = time.monotonic() + MANUAL_READ_SECONDS

            def stop_old():
                nonlocal attempted
                if (
                    not current() or _rows(device, evidence) != rows
                    or not same_manual_source(evidence, sonos._prepare_evidence_sync())
                    or not current() or time.monotonic() >= deadline
                ):
                    return False
                attempted = True
                device.avTransport.Stop([("InstanceID", 0)], timeout=3.0)
                return True
            if not await sonos._safe_mutation_call(stop_old):
                return False
            fresh = await sonos.get_prepare_evidence()
            if (
                not _verified_manual_stop(evidence, fresh)
                or not current()
                or await sonos._safe_call(_rows, device, fresh) != rows
                or not current()
            ):
                return False
            evidence = fresh
            return True

        # A playing queue could roll straight into a partially appended selection.
        # For direct Play and manual favorites, settle it before the first append, even at low volume.
        if (not queue_only and (direct or favorite) and evidence["transport_state"] == "PLAYING"
                and evidence["current_uri"] == f"x-rincon-queue:{uid}#0"
                and not await stop_previous()):
            return failure()

        inserted = False
        for ids, resources, operation in batches:
            size = len(rows)
            new_size = size + len(ids) if ids is not None else None
            reason = "manual_append_unverified"

            deadline = time.monotonic() + MANUAL_READ_SECONDS

            def append_one():
                nonlocal attempted, reason
                container = operation() if resources is not None or cloud else None
                if (resources is not None or cloud) and container is None:
                    return None
                if container is not None:
                    refs = getattr(container, "resources", None) or ()
                    if not refs or refs[0].uri != candidate.uri:
                        return None
                    if cloud and _cloud_identity(candidate, container) != cloud_identity:
                        reason = "favorite_changed"
                        return None
                    metadata = to_didl_string(container)
                if (
                    not current() or _rows(device, evidence) != rows
                    or not same_manual_source(evidence, sonos._prepare_evidence_sync())
                    or not current() or time.monotonic() >= deadline
                ):
                    return None
                attempted = True
                try:
                    if resources is None and not cloud:
                        return operation()
                    response = device.avTransport.AddURIToQueue([
                        ("InstanceID", 0), ("EnqueuedURI", candidate.uri),
                        ("EnqueuedURIMetaData", metadata),
                        ("DesiredFirstTrackNumberEnqueued", 0), ("EnqueueAsNext", 0),
                    ], timeout=5.0)
                except SoCoUPnPException as exc:
                    if str(exc.error_code) == "800":
                        reason = "manual_queue_error_800"
                    raise
                count = int(response["NumTracksAdded"])
                length = int(response["NewQueueLength"])
                if count > capacity or length > MAX_MANUAL_QUEUE_TRACKS:
                    reason = "container_queue_over_capacity"
                    return None
                position = int(response["FirstTrackNumberEnqueued"])
                if cloud:
                    if not 1 <= count <= capacity or length != size + count:
                        return None
                    return position, count
                if count != len(ids) or length != new_size:
                    return None
                return position

            position = await sonos._safe_mutation_call(append_one)
            if cloud:
                if not isinstance(position, tuple) or len(position) != 2:
                    return failure("receipt")
                position, count = position
                new_size = size + count
            if type(position) is not int:
                return failure("receipt")
            if not current():
                return failure("authority")
            # Never search by title or fall back to another copy of a song.
            # Validate the receipt before considering a position correction.
            inserted = position != size + 1
            if inserted:
                if not ((keep_mode or favorite) and play_mode.startswith("SHUFFLE") and 1 <= position <= size):
                    return failure("receipt")
                offset = position - 1
                reason = "manual_queue_changed_before_play"
            if keep_mode:
                reason = "song_queue_snapshot"
            first = await sonos._safe_call(sonos._queue_item_snapshot_sync, 0, 1.0)
            if not first:
                return failure("snapshot")
            if favorite and first[1] > MAX_MANUAL_QUEUE_TRACKS:
                reason = "container_queue_over_capacity"
                return failure()
            if first[1] != new_size:
                return failure("size")
            if not first[0] or first[0] == evidence["queue_update_id"]:
                return failure("revision")
            first_hash = hashlib.sha256(first[2].encode()).hexdigest()
            first_changed = size and position != 1 and first_hash != evidence["queue_first_item_hash"]
            if first_changed and not (favorite and play_mode.startswith("SHUFFLE")):
                return failure("first")
            if keep_mode:
                reason = "song_queue_pages"
            updated = await sonos._safe_call(_manual_rows, device, new_size, first[0])
            if updated is None:
                return failure("pages")
            if (keep_mode or favorite) and play_mode.startswith("SHUFFLE"):
                block_size = new_size - size
                corrected = False
                if not _prior_queue_intact(rows, updated, offset, block_size):
                    # One more read, never another add. Allow transient metadata
                    # to settle only at the reported slot with unchanged resources.
                    if not current():
                        return failure("authority")
                    confirmed = await sonos._safe_call(_manual_rows, device, new_size, first[0])
                    if not confirmed:
                        return failure("pages")
                    if not current():
                        return failure("authority")
                    if confirmed != updated:
                        confirmed_resources = tuple(map(_resources, confirmed))
                        if (not all(confirmed_resources)
                                or not _prior_queue_intact(rows, confirmed, offset, block_size)
                                or confirmed_resources != tuple(map(_resources, updated))):
                            return failure("rows")
                    else:
                        # Overrule the position only on two identical snapshots.
                        index = (_unique_container_index(rows, confirmed, block_size) if favorite
                                 else _unique_insert_index(rows, confirmed, ids[0]))
                        if index is None:
                            return failure("position" if favorite else "rows")
                        corrected = True
                        offset = index
                        position = index + 1
                        inserted = index != size
                    updated = confirmed
                if cloud and not corrected and _unique_container_index(rows, updated, block_size) != offset:
                    # Even an apparently valid receipt can point into a rotated
                    # duplicate. Cloud favorites have no track list to disprove it.
                    return failure("position")
                if first_changed and offset != 0:
                    return failure("first")
            elif updated[:size] != rows:
                return failure("rows")
            if favorite:
                actual_resources = tuple(_resources(row) for row in updated[offset:offset + (new_size - size)])
                if (
                    not actual_resources or any(row is None for row in actual_resources)
                    or (resources is not None and actual_resources != resources)
                ):
                    return failure("identity")
            else:
                actual_resources = _song_resources(updated[offset:offset + 1] if inserted else updated[size:])
                if (
                    actual_resources is None or len(actual_resources) != len(ids)
                    or any(any(apple_song_id(uri) != identity for uri in row)
                           for identity, row in zip(ids, actual_resources))
                    or (resources is not None and actual_resources != resources)
                ):
                    return failure("identity")
            if keep_mode:
                reason = "song_queue_readback"
            fresh = await sonos.get_prepare_evidence()
            expected = dict(evidence, queue_update_id=first[0], queue_size=new_size,
                            queue_first_item_hash=first_hash)
            if inserted and evidence["current_uri"] == f"x-rincon-queue:{uid}#0":
                # A retained current track shifts by the block length if the new row precedes it.
                track = evidence["queue_track"]
                if track:
                    if not 1 <= track <= size or evidence["queue_track_uri"] not in (
                        _resources(rows[track - 1]) or ()
                    ):
                        return failure("prior")
                    if track >= position:
                        expected["queue_track"] = track + (new_size - size)
            if not same_manual_source(expected, fresh):
                # Empty stopped source can expose its first newly enqueued
                # song automatically. Do not adopt an arbitrary loaded source.
                if not (
                    not queue_only and size == 0 and not any(play_source_fingerprint(evidence) or ())
                    and ordinary_source(sonos, fresh)
                    and ((
                        fresh["current_uri"] == f"x-rincon-queue:{uid}#0"
                        and fresh["queue_track"] == 1
                        and fresh["queue_track_uri"] in actual_resources[0]
                    ) if favorite else selected_apple_source(play_source_fingerprint(fresh), uid, ids[0]))
                    and all(fresh.get(k) == expected.get(k) for k in (
                        "queue_uid", "queue_update_id", "queue_size", "queue_first_item_hash",
                        "coordinator", "mute", "volume", "play_mode", "transport_state",
                    ))
                ):
                    return failure(_source_problem(expected, fresh) if keep_mode or favorite else None)
            if not current():
                return failure("authority")
            rows, evidence = updated, fresh
            appended += 1 if cloud else len(ids)

        if cloud and reuse is None and plan.reason in {"owner_search", "owner_selection"}:
            sonos._manual_cloud_copy = _CloudCopy(
                device, uid, evidence["queue_update_id"], cloud_identity, _rows_digest(rows), offset,
            )
        if queue_only:
            return MixStartResult("queued", "manual_queue_added", appended), None

        # Other sources and existing listening requests keep their stop timing.
        if evidence["transport_state"] not in _IDLE and not await stop_previous():
            return failure()

        # A manual new ordered selection needs NORMAL, even if the prior queue
        # was shuffled. Any observed reordering aborts instead of clearing.
        reason = "manual_play_mode_unverified"
        if evidence["play_mode"] != play_mode:
            if direct or favorite:
                return failure()

            deadline = time.monotonic() + MANUAL_READ_SECONDS

            def normal_mode():
                nonlocal attempted
                if (
                    not current() or _rows(device, evidence) != rows
                    or not same_manual_source(evidence, sonos._prepare_evidence_sync())
                    or not current() or time.monotonic() >= deadline
                ):
                    return False
                attempted = True
                device.avTransport.SetPlayMode([("InstanceID", 0), ("NewPlayMode", "NORMAL")], timeout=3.0)
                return True
            if not await sonos._safe_mutation_call(normal_mode):
                return failure()
            fresh = await sonos.get_prepare_evidence()
            if (
                not same_manual_source(dict(evidence, play_mode="NORMAL"), fresh)
                or await sonos._safe_call(_rows, device, fresh) != rows or not current()
            ):
                return failure()
            evidence = fresh

        reason = "manual_volume_unavailable"
        volume = selected_play_volume(evidence["volume"], ceiling())
        if volume is None or (direct and volume > evidence["volume"]) or not current():
            return failure()
        if volume != evidence["volume"]:
            receipt = await sonos.set_selected_play_volume(
                device, evidence, volume,
                lambda: current() and ceiling() is not None and volume <= ceiling(),
                expected_play_mode=play_mode,
            )
            # Reuse of an idle queue may reach this write without Stop or Add.
            attempted = attempted or receipt.get("status") != "refused"
            if receipt.get("status") != "ready":
                reason = receipt.get("reason", "manual_volume_unavailable")
                return failure()
            fresh = await sonos.get_prepare_evidence()
            if not same_manual_source(dict(evidence, volume=volume), fresh) or not current():
                reason = "volume_unverified"
                return failure()
            evidence = fresh

        def final_current():
            limit = ceiling()
            return current() and type(limit) is int and 0 < volume <= limit

        reason = "manual_queue_changed_before_play"
        if keep_mode and reuse is None:
            reason = "song_queue_target"
        if reuse is not None and favorite:
            # Recheck the exact saved selection before seeking into a prior queue.
            live = (await sonos._safe_call(_resolve_live_container, device, candidate) if cloud
                    else await sonos._safe_call(validated_playlist))
            if live is None or (cloud and _cloud_identity(candidate, live) != cloud_identity):
                reason = "favorite_changed"
                return failure()
        target = await sonos._safe_call(sonos._queue_item_snapshot_sync, offset, 1.0)
        if keep_mode and reuse is None:
            reason = "song_queue_version"
        first = await sonos._safe_call(sonos._queue_item_snapshot_sync, 0, 1.0)
        target_resources = _resources(rows[offset])
        if (
            not target_resources
            or not target or len(target) != 3 or target[1] != len(rows)
            or (not favorite and not _item_matches(target, selected_ids[0], len(rows)))
        ):
            return failure("target")
        if (
            target[0] != evidence["queue_update_id"]
            or not first or first[0] != target[0] or first[1] != target[1]
        ):
            return failure("version")
        if keep_mode and reuse is None:
            reason = "song_queue_final_rows"
        if await sonos._safe_call(_rows, device, evidence) != rows:
            return failure("final_rows")
        if keep_mode and reuse is None:
            reason = "song_queue_final_source"
        if not same_manual_source(evidence, await sonos.get_prepare_evidence()):
            return failure("final_source")
        if not final_current():
            return failure("authority")
        reason = "manual_play_unverified"
        attempted = True
        if not sonos._play_queue_item_if_unchanged_sync(
            offset, len(rows), target, queue_uid=uid, max_volume=volume,
            expected_source=play_source_fingerprint(evidence), still_current=final_current,
            expected_resources=target_resources, expected_play_mode=play_mode,
        ):
            return failure()
        if not await sonos._verify_queue_playback_started(
            offset, len(rows), target, queue_uid=uid, max_volume=volume,
            still_current=final_current, expected_resources=target_resources, expected_play_mode=play_mode,
        ) or not final_current():
            reason = "playback_start_unverified"
            return failure()
        fresh = await sonos.get_prepare_evidence()
        if (
            not isinstance(fresh, dict) or fresh.get("queue_uid") != uid
            or fresh.get("queue_update_id") != target[0] or fresh.get("queue_size") != len(rows)
            or fresh.get("current_uri") != f"x-rincon-queue:{uid}#0"
            or fresh.get("queue_track") != offset + 1 or fresh.get("queue_track_uri") not in target_resources
            or fresh.get("transport_state") != "PLAYING" or fresh.get("coordinator") is not True
            or fresh.get("mute") is not False or fresh.get("volume") != volume
            or fresh.get("play_mode") != play_mode
            or await sonos._safe_call(_rows, device, fresh) != rows or not final_current()
        ):
            reason = "playback_start_unverified"
            return failure()
        return (
            MixStartResult("started", "manual_queue_reused" if reuse is not None else "advancing_playback_verified",
                           appended,
                           appended - len(plan.candidates) if plan.kind == "artist_mix" else 0),
            # Later rows belong to the listener. Never authorize suffix continuation.
            None if reuse is not None or inserted or play_mode != "NORMAL" or len(rows) > MAX_QUEUE_TRACKS
            else ManualStartProof(first, uid, volume, device, rows, offset),
        )
    except Exception:
        return failure()
