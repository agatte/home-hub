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


async def _selection(monkeypatch, route, source, mode, volume=38):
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
            return await search.play("owner", allowed, page["token"], 0)

    return state, device, play


def _insert_block(device, position, fault=None):
    """Position is one-based. The block spans a 32-track read boundary."""
    device.ids = [str(i) for i in range(1000, 1070)]
    device.index = 50
    device.track = device.resource(device.ids[device.index - 1])
    read = device.Browse
    enqueue = device.AddURIToQueue

    def page(args, **kwargs):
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
        elif fault == "receipt":
            response["FirstTrackNumberEnqueued"] = "33"
        elif fault == "saved_row":
            device.ids[start + 1] = "990"
        return response

    device.Browse = page
    device.AddURIToQueue = insert


@pytest.mark.parametrize("route", ["search", "household"])
@pytest.mark.parametrize("source", ["playlist", "favorite"])
@pytest.mark.parametrize("mode,position", [
    *((mode, 71) for mode in MODES),
    ("SHUFFLE", 32), ("SHUFFLE_NOREPEAT", 32), ("SHUFFLE_REPEAT_ONE", 32),
])
async def test_owner_container_preserves_mode_and_queue(monkeypatch, route, source, mode, position):
    state, device, play = await _selection(monkeypatch, route, source, mode)
    _insert_block(device, position)
    old = device.ids.copy()
    added = device.saved_tracks if source == "playlist" else device.cloud_tracks
    append = "AppendPlaylist" if source == "playlist" else "AppendCloud"
    result = await play()
    assert result == {"status": "started", "reason": "advancing_playback_verified"}
    assert device.ids == old[:position - 1] + added + old[position - 1:]
    assert device.index == position and device.track == device.resource(added[0])
    assert device.play_mode == mode and device.volume == 18
    assert device.writes[:2] == ["Stop", append]
    assert device.writes[2:] == ["Volume:18", "SetQueue", "Seek", "Play"]
    assert state.listening_session._sustained._active is None
    assert state.listening_session._sustained._retained is None


@pytest.mark.parametrize("route", ["search", "household"])
@pytest.mark.parametrize("source,fault", [
    ("playlist", "saved_row"), ("playlist", "cursor"), ("playlist", "prior"),
    ("favorite", "receipt"), ("favorite", "length"), ("favorite", "count"),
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
        "prior": "song_queue_rows", "receipt": "song_queue_rows",
        "length": "container_queue_receipt", "count": "container_queue_receipt",
        "mode": "song_queue_mode", "intent": "song_queue_authority",
    }[fault]
    append = "AppendPlaylist" if source == "playlist" else "AppendCloud"
    assert device.writes == ["Stop", append]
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
