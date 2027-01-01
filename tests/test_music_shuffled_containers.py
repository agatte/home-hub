"""Owner-initiated Sonos containers on a simulated speaker. No external catalog calls."""
from types import SimpleNamespace

import pytest
from soco.data_structures import DidlPlaylistContainer, DidlResource

from backend.services.audio_ownership import VOLUME
from backend.services.hosting_music import play_for_host
from backend.services.music_sustained_listening import SustainedListening
from backend.services.playlist_catalog import SonosFavoritesCatalog
from tests.test_music_search import MODES, allowed, browse, setup

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("fast_simulated_sonos_poll")]


async def _selection(monkeypatch, route, source, mode, volume=38, *, queue_only=False):
    search, device = await setup(monkeypatch, volume=volume)
    state = search.state
    device.play_mode = mode
    state.listening_session._sustained = SustainedListening(None)
    device.saved_tracks = ["121", "122", "123"]
    device.cloud_tracks = ["cloud-track", "122", "123"]
    if source == "favorite":
        uri = device.cloud_uri = "x-rincon-cpcontainer:cloud"
        title = "Example favorite"
        reference = DidlPlaylistContainer(
            title, "FV:2", "FV:2/1", resources=[DidlResource(uri, "x-rincon-cpcontainer:*:*:*")],
        )
        device.music_library = SimpleNamespace(
            get_sonos_favorites=lambda: [SimpleNamespace(title=title, reference=reference)],
        )
        state.sonos.get_favorites.return_value = [{"source": source, "title": title, "uri": uri}]
    if route == "household":
        item, = await SonosFavoritesCatalog(state.sonos).search(None)

        async def play():
            return await play_for_host(state, item.provider_id, item.title, allowed)
    else:
        page = await browse(search, "playlist")
        assert page["items"][0]["kind"] == source

        async def play():
            if queue_only:
                return await search.play("owner", allowed, page["token"], 0, queue_only=True)
            return await search.play("owner", allowed, page["token"], 0)

    return state, device, play


def _insert_block(device, position, fault=None):
    """Position is one-based. At 32 the block spans a page boundary."""
    device.ids = [str(i) for i in range(1000, 1070)]
    if fault in ("duplicate", "rotated", "reported_repeat"):
        # Removing either adjacent copy would restore the original queue.
        block = device.cloud_tracks if hasattr(device, "cloud_uri") else device.saved_tracks
        device.ids[position - 1:position + 2] = block
    device.index = 50
    device.track = device.resource(device.ids[device.index - 1])
    read = device.Browse
    enqueue = device.AddURIToQueue

    device.post_add_reads = 0

    def page(args, **kwargs):
        request = dict(args)
        if (request["ObjectID"] == "Q:0" and len(device.ids) == 73 and len(device.writes) == 2
                and request["StartingIndex"] == 0 and request["RequestedCount"] == 32):
            device.post_add_reads += 1
            if fault == "unstable" and device.post_add_reads == 2:
                # Same revision, different block. Prior entries still align.
                device.ids[position] = "990"
        response = read(args, **kwargs)
        if dict(args)["ObjectID"] == "Q:0":
            start = int(dict(args)["StartingIndex"]) + 1
            header, *items = response["Result"].split("<item>")
            response["Result"] = header + "".join(
                f'<item id="Q:0/{n}" parentID="Q:0">{item}' for n, item in enumerate(items, start)
            )
        return response

    def insert(args, **kwargs):
        response = enqueue(args, **kwargs)
        count = int(response["NumTracksAdded"])
        old, added = device.ids[:-count], device.ids[-count:]
        start = position - 1
        device.ids = old[:start] + added + old[start:]
        if position <= device.index:
            device.index += count
        response["FirstTrackNumberEnqueued"] = str(position)
        if fault == "prior":
            device.ids[-1] = "990"
        elif fault == "cursor":
            device.index -= 1
        elif fault == "mode":
            device.play_mode = "NORMAL"
        elif fault == "count":
            response["NumTracksAdded"] = "1"
        elif fault == "length":
            response["NewQueueLength"] = "72"
        elif fault == "reorder":
            device.ids[7], device.ids[8] = device.ids[8], device.ids[7]
            response["FirstTrackNumberEnqueued"] = "33"
        elif fault in ("append_receipt", "duplicate"):
            response["FirstTrackNumberEnqueued"] = "71"
        elif fault in ("receipt", "unstable", "rotated"):
            response["FirstTrackNumberEnqueued"] = "33"
        elif fault == "saved_row":
            device.ids[start + 1] = "990"
        return response

    device.Browse = page
    device.AddURIToQueue = insert


@pytest.mark.parametrize("route", ["search", "household"])
@pytest.mark.parametrize("source", ["playlist", "favorite"])
@pytest.mark.parametrize("mode,position,fault", [
    *((mode, 71, None) for mode in MODES),
    *((mode, position, fault) for mode in MODES if mode.startswith("SHUFFLE")
      for position, fault in ((32, None), (32, "receipt"), (32, "append_receipt"),
                              (1, "receipt"), (71, "receipt"))),
])
async def test_owner_container_preserves_mode_and_queue(monkeypatch, route, source, mode, position, fault):
    state, device, play = await _selection(monkeypatch, route, source, mode)
    _insert_block(device, position, fault)
    old = device.ids.copy()
    added = device.saved_tracks if source == "playlist" else device.cloud_tracks
    append = "AppendPlaylist" if source == "playlist" else "AppendCloud"
    result = await play()
    assert result == {"status": "started", "reason": "advancing_playback_verified"}
    if fault:
        assert device.post_add_reads >= 2
    assert device.ids == old[:position - 1] + added + old[position - 1:]
    assert device.index == position and device.track == device.resource(added[0])
    assert device.play_mode == mode and device.volume == 18
    assert device.writes[:2] == ["Stop", append]
    assert device.writes[2:] == ["Volume:18", "SetQueue", "Seek", "Play"]
    assert state.listening_session._sustained._active is None
    assert state.listening_session._sustained._retained is None


@pytest.mark.parametrize("route", ["search", "household"])
async def test_play_reuses_exact_enumerable_playlist(monkeypatch, route):
    _, device, play = await _selection(monkeypatch, route, "playlist", "SHUFFLE_NOREPEAT")
    _insert_block(device, 32, "reported_repeat")
    old = device.ids.copy()
    assert old[31:34] == device.saved_tracks
    assert (await play()) == {"status": "started", "reason": "manual_queue_reused"}
    assert device.ids == old
    assert device.index == 32 and device.track == device.resource(device.saved_tracks[0])
    assert device.play_mode == "SHUFFLE_NOREPEAT"
    assert device.writes == ["Stop", "Volume:18", "SetQueue", "Seek", "Play"]


@pytest.mark.parametrize("fault", ["reported_repeat", "duplicate"])
async def test_explicit_add_of_existing_playlist_needs_exact_receipt(monkeypatch, fault):
    _, device, add = await _selection(monkeypatch, "search", "playlist", "SHUFFLE_NOREPEAT", queue_only=True)
    _insert_block(device, 32, fault)
    old = device.ids.copy()
    assert old[31:34] == device.saved_tracks
    result = await add()
    if fault == "duplicate":
        assert result == {"status": "indeterminate", "reason": "container_queue_position"}
    else:
        assert result == {"status": "queued", "reason": "manual_queue_added"}
    assert device.ids == old[:31] + device.saved_tracks + old[31:]
    assert device.writes == ["AppendPlaylist"]
    assert device.index == 53 and device.track == device.resource(old[49])
    assert device.play_mode == "SHUFFLE_NOREPEAT" and device.volume == 38


@pytest.mark.parametrize("route", ["search", "household"])
@pytest.mark.parametrize("source,fault", [
    ("playlist", "saved_row"), ("playlist", "cursor"), ("playlist", "prior"),
    *((source, fault) for source in ("playlist", "favorite")
      for fault in ("reorder", "unstable")),
    ("favorite", "duplicate"),
    ("favorite", "rotated"), ("favorite", "length"), ("favorite", "count"),
    ("favorite", "mode"), ("favorite", "intent"), ("favorite", "prior"),
])
async def test_container_loses_proof_after_enqueue(monkeypatch, route, source, fault):
    state, device, play = await _selection(monkeypatch, route, source, "SHUFFLE")
    _insert_block(device, 32, fault)
    if fault == "intent":
        device.after_append = lambda: state.audio_ownership.record_manual_intent((VOLUME,))
    result = await play()
    assert result["status"] == "indeterminate"
    assert result["reason"] == {
        "saved_row": "container_queue_identity", "cursor": "song_queue_cursor",
        "prior": "container_queue_position", "duplicate": "container_queue_position",
        "rotated": "container_queue_position", "reorder": "container_queue_position", "unstable": "song_queue_rows",
        "length": "container_queue_receipt", "count": "container_queue_receipt",
        "mode": "song_queue_mode", "intent": "song_queue_authority",
    }[fault]
    append = "AppendPlaylist" if source == "playlist" else "AppendCloud"
    assert device.writes == ["Stop", append]
    if fault == "unstable":
        assert device.post_add_reads == 2
    assert state.listening_session._sustained._active is None


@pytest.mark.parametrize("route", ["search", "household"])
@pytest.mark.parametrize("source", ["playlist", "favorite"])
async def test_missing_live_container_blocks_before_speaker_writes(monkeypatch, route, source):
    _, device, play = await _selection(monkeypatch, route, source, "SHUFFLE", volume=7)
    if source == "playlist":
        device.get_sonos_playlists = lambda: []
    else:
        device.music_library.get_sonos_favorites = lambda: []
    assert (await play())["status"] == "suppressed"
    assert device.writes == []


async def test_cloud_fault_flags_only_this_owner_then_clears_on_success(monkeypatch):
    from soco.exceptions import SoCoUPnPException

    service, device = await setup(monkeypatch)
    uri = device.cloud_uri = "x-rincon-cpcontainer:example"
    title = "Example"
    reference = DidlPlaylistContainer(
        title, "FV:2", "FV:2/1", resources=[DidlResource(uri, "x-rincon-cpcontainer:*:*:*")],
    )
    device.music_library = SimpleNamespace(
        get_sonos_favorites=lambda: [SimpleNamespace(title=title, reference=reference)],
    )
    device.cloud_tracks = ["cloud-track"]
    service.state.sonos.get_favorites.return_value = [
        {"source": "favorite", "title": title, "uri": uri},
        {"source": "playlist", "title": "EXAMPLE", "uri": "other:entry"},
    ]
    initial = await browse(service, "playlist")
    assert initial["items"][0]["alternative"] == "playlist"
    assert not device.writes
    add = device.AddURIToQueue

    def reject(*args, **kwargs):
        device.writes.append("Rejected")
        raise SoCoUPnPException("private", "800", "private")

    device.AddURIToQueue = reject
    assert (await service.play("owner", allowed, initial["token"], 0))["reason"] == "manual_queue_error_800"
    fresh = await browse(service, "playlist")
    assert fresh["items"][0]["needs_check"] and fresh["items"][1]["possible_match"]
    assert uri not in str(fresh) and "other:entry" not in str(fresh)
    assert (await service.browse("other", allowed, kind="playlist"))["items"] == initial["items"]
    assert device.writes == ["Stop", "Rejected"]
    device.AddURIToQueue = add
    result = await service.play("owner", allowed, fresh["token"], 0)
    assert result["status"] == "started"
    assert (await browse(service, "playlist"))["items"] == initial["items"]


@pytest.mark.parametrize("fault", ["duplicate", "alias", "three", "mismatch", "unsupported", "pair"])
async def test_saved_hints_are_bounded_and_ignore_ambiguous_choices(monkeypatch, fault):
    service, device = await setup(monkeypatch)
    service.clock = lambda: 1
    first = {"source": "favorite", "title": "Weekend", "uri": "a"}
    other = dict(first, uri="b")
    rows = [first, other]
    if fault == "duplicate":
        rows.append(other)
    if fault == "alias":
        rows.append(dict(other, title="Different"))
    if fault == "three":
        rows.append(dict(first, uri="c"))
    if fault == "mismatch":
        other["title"] = "Weekend Live"
    if fault == "unsupported":
        other["playback_supported"] = False
    service.state.sonos.get_favorites.return_value = rows
    a, *rest = await SonosFavoritesCatalog(service.state.sonos).search(None)
    service.note_favorite("owner", a.provider_id, {"status": "suppressed", "reason": "sonos_muted"})
    assert not service._suspect
    service.note_favorite("owner", a.provider_id, {"status": "suppressed", "reason": "favorite_changed"})
    assert not service._suspect
    service.note_favorite("owner", a.provider_id, {"status": "indeterminate", "reason": "manual_queue_error_800"})
    page = await browse(service, "playlist")
    assert ("possible_match" in str(page)) == (fault == "pair")
    assert ("alternative" in str(page)) == (fault == "pair")
    if fault == "pair":
        service.note_favorite("owner", rest[0].provider_id, {"status": "indeterminate", "reason": "manual_queue_error_800"})
        assert "possible_match" not in str(await browse(service, "playlist"))
    service.clock = lambda: 121
    assert "needs_check" not in str(await browse(service, "playlist"))
    assert not device.writes


async def test_ambiguity_beyond_visible_limit_and_playlist_recovery(monkeypatch):
    service, device = await setup(monkeypatch)
    pl = service.state.sonos.get_favorites.return_value[0]
    rows = [{"title": f"000{i}", "uri": f"local:{i}"} for i in range(98)]
    rows += [pl, dict(pl, source="favorite", uri="cloud:1"), dict(pl, source="favorite", uri="cloud:2")]
    service.state.sonos.get_favorites.return_value = rows
    saved = await SonosFavoritesCatalog(service.state.sonos).search(None, limit=1000)
    identity = next(c.provider_id for c in saved if c.source == "playlist")
    service.note_favorite("owner", identity, {"status": "indeterminate", "reason": "manual_queue_error_800"})
    page = await browse(service, "playlist")
    assert len(page["items"]) == 100 and "possible_match" not in str(page)
    index = next(i for i, row in enumerate(page["items"]) if row["kind"] == "playlist")
    assert page["items"][index]["needs_check"]
    assert (await service.play("owner", allowed, page["token"], index))["status"] == "started"
    assert not service._suspect


@pytest.mark.parametrize("route", ["search", "household"])
@pytest.mark.parametrize("mode", ["NORMAL", "SHUFFLE_NOREPEAT"])
@pytest.mark.parametrize("existing,added", [(1, 600), (2047, 1)])
async def test_large_cloud_favorite_starts_once_with_prior_queue(monkeypatch, route, mode, existing, added):
    state, device, play = await _selection(monkeypatch, route, "favorite", mode, volume=15)
    device.ids = ["foreign"] + [str(i) for i in range(1000, 1000 + existing - 1)]
    old = device.ids.copy()
    device.cloud_tracks = [str(i) for i in range(4000, 4000 + added)]
    result = await play()
    assert device.ids == old + device.cloud_tracks
    assert result == {"status": "started", "reason": "advancing_playback_verified"}
    assert device.writes == ["Stop", "AppendCloud", "SetQueue", "Seek", "Play"]
    assert device.index == existing + 1 and device.track == device.resource("4000")
    assert device.play_mode == mode and device.volume == 15
    assert state.listening_session._sustained._active is None


@pytest.mark.parametrize("existing", [2048, 2049])
async def test_manual_full_queue_refused_before_stop(monkeypatch, existing):
    _, device, play = await _selection(monkeypatch, "search", "favorite", "SHUFFLE_NOREPEAT")
    device.ids = ["foreign"] * existing
    result = await play()
    assert result == {"status": "suppressed", "reason": "manual_queue_capacity"}
    assert not device.writes and device.ids == ["foreign"] * existing


async def test_cloud_receipt_over_capacity_does_not_retry_or_play(monkeypatch):
    _, device, play = await _selection(monkeypatch, "search", "favorite", "SHUFFLE_NOREPEAT")
    device.ids = ["foreign"] * 2046
    result = await play()
    assert device.ids == ["foreign"] * 2046 + device.cloud_tracks
    assert result == {"status": "indeterminate", "reason": "container_queue_over_capacity"}
    assert device.writes == ["Stop", "AppendCloud"]
    assert device.volume == 38 and device.play_mode == "SHUFFLE_NOREPEAT"


@pytest.mark.parametrize("source", ["favorite", "playlist"])
@pytest.mark.parametrize("mode", ["NORMAL", "SHUFFLE_NOREPEAT", "SHUFFLE"])
async def test_search_add_preserves_active_playback(monkeypatch, source, mode):
    state, device, play = await _selection(monkeypatch, "search", source, mode, queue_only=True)
    position = 71 if mode == "NORMAL" else 32
    _insert_block(device, position)
    old = device.ids.copy()
    track = device.track
    added = device.saved_tracks if source == "playlist" else device.cloud_tracks
    result = await play()
    assert result["status"] == "queued" and result["reason"] == "manual_queue_added"
    assert device.writes == ["AppendPlaylist" if source == "playlist" else "AppendCloud"]
    assert device.ids == old[:position - 1] + added + old[position - 1:]
    assert device.state == "PLAYING" and device.track == track
    assert device.index == (50 if position == 71 else 53)
    assert device.play_mode == mode and device.volume == 38
    assert state.listening_session._sustained._active is None


@pytest.mark.parametrize("size,valid,refill", [(511, True, True), (512, True, False), (513, False, False)])
async def test_larger_manual_queue_does_not_expand_automatic_refill(size, valid, refill):
    from backend.services.music_continuation import QueuedSong
    from backend.services.music_sustained_listening import PlaybackCursor, QueueProof, should_refill

    proof = QueueProof("speaker", "1", "first", 15, (QueuedSong("11", "Song", "Artist"),), offset=size - 1)
    assert proof.valid() is valid
    assert should_refill(proof, PlaybackCursor(10, size, 30, 180), started_at=0) is refill


@pytest.mark.parametrize("source", ["playlist", "favorite"])
async def test_queue_only_large_add_is_single_use_and_keeps_playing(monkeypatch, source):
    _, device, add = await _selection(monkeypatch, "search", source, "SHUFFLE_NOREPEAT", queue_only=True)
    old = device.ids.copy()
    tracks = [str(i) for i in range(4000, 4600)]
    if source == "playlist":
        device.saved_tracks = tracks
    else:
        device.cloud_tracks = tracks
    before = (device.track, device.index, device.volume, device.play_mode, device.state)
    assert await add() == {"status": "queued", "reason": "manual_queue_added"}
    assert (await add())["reason"] == "selection_used"
    assert device.ids == old + tracks
    assert device.writes == ["AppendPlaylist" if source == "playlist" else "AppendCloud"]
    assert (device.track, device.index, device.volume, device.play_mode, device.state) == before


@pytest.mark.parametrize("existing,added", [(2046, 3), (1, 2049)])
async def test_enumerable_playlist_exceeding_manual_limit_refuses_before_writes(monkeypatch, existing, added):
    _, device, play = await _selection(monkeypatch, "search", "playlist", "NORMAL")
    device.ids = ["foreign"] * existing
    device.saved_tracks = [str(i) for i in range(4000, 4000 + added)]
    assert await play() == {"status": "suppressed", "reason": "manual_queue_capacity"}
    assert not device.writes and device.ids == ["foreign"] * existing
