"""One-use music actions with real manual controls and a simulated Sonos queue."""
import pytest

from backend.services.music_search import MusicSearch
from tests.test_music_search import MODES, allowed, browse, setup
from tests.test_music_shuffled_containers import _selection

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("fast_simulated_sonos_poll")]


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("source", ["song", "playlist", "favorite"])
@pytest.mark.parametrize("queue_first", [True, False])
async def test_play_uses_exact_queued_copy(monkeypatch, mode, source, queue_first):
    if source == "song":
        service, device = await setup(monkeypatch)
        device.play_mode = mode
        kind = "song"
    else:
        state, device, _ = await _selection(monkeypatch, "search", source, mode, volume=15)
        service = MusicSearch(state)
        kind = "playlist"
    token = (await browse(service, kind))["token"]
    first = await service.play("owner", allowed, token, 0, queue_only=queue_first)
    assert first["status"] == ("queued" if queue_first else "started")
    before = device.ids.copy()
    writes = device.writes.copy()
    if queue_first:
        assert len(writes) == 1 and writes[0].startswith("Append")
    assert (await service.play("owner", allowed, token, 0, queue_only=not queue_first))["reason"] == "selection_used"
    assert device.writes == writes
    for _ in range(2):
        token = (await browse(service, kind))["token"]
        result = await service.play("owner", allowed, token, 0)
        assert result == {"status": "started", "reason": "manual_queue_reused"}
        assert device.ids == before and device.index == 2 and device.state == "PLAYING"
        assert device.play_mode == mode
        assert sum(op.startswith("Append") for op in device.writes) == 1
    # An explicit Add still means one new copy, even after verified playback.
    token = (await browse(service, kind))["token"]
    next_add = await service.play("owner", allowed, token, 0, queue_only=True)
    assert len(device.ids) == len(before) * 2 - 1
    assert sum(op.startswith("Append") for op in device.writes) == 2
    assert device.writes[-1].startswith("Append")
    if source == "favorite" and mode.startswith("SHUFFLE"):
        assert next_add["status"] == "indeterminate"  # overlapping copies
    else:
        assert next_add["status"] == "queued"


@pytest.mark.parametrize("change", ["revision", "metadata", "rows"])
async def test_cloud_copy_needs_fresh_proof(monkeypatch, change):
    _, device, play = await _selection(monkeypatch, "household", "favorite", "SHUFFLE_NOREPEAT")
    assert (await play())["status"] == "started"
    if change == "revision":
        device.revision += 1
    elif change == "metadata":
        device.music_library.get_sonos_favorites()[0].reference.item_id = "FV:2/9"
    else:
        device.ids[-1] = "999"
    result = await play()
    assert result["reason"] != "manual_queue_reused"
    assert device.writes.count("Play") == 1


async def test_add_refuses_album_group_and_wrong_owner(monkeypatch):
    service, device = await setup(monkeypatch)
    album = await browse(service, "album")
    page = await service.browse("owner", allowed, token=album["token"], index=0)
    assert (await service.play("other", allowed, page["token"], 0, queue_only=True))["status"] == "suppressed"
    assert (await service.play("owner", allowed, page["token"], "group", queue_only=True))["status"] == "suppressed"
    assert not device.writes


@pytest.mark.parametrize("result", ["ready", "indeterminate", "refused"])
async def test_idle_reuse_reports_possible_volume_write(monkeypatch, result):
    service, device = await setup(monkeypatch, volume=38)
    device.state = "STOPPED"
    device.ids.append("11")
    speaker = service.state.sonos
    adjust = speaker.set_selected_play_volume

    async def change(*args, **kwargs):
        if result == "refused":
            return {"status": "refused", "reason": "volume_source_changed"}
        receipt = await adjust(*args, **kwargs)
        assert receipt["status"] == "ready"
        device.revision += 1
        if result == "indeterminate":
            return {"status": "indeterminate", "reason": "volume_unverified"}
        return receipt

    monkeypatch.setattr(speaker, "set_selected_play_volume", change)
    token = (await browse(service))["token"]
    outcome = await service.play("owner", allowed, token, 0)
    if result == "refused":
        assert outcome["status"] == "suppressed" and not device.writes
    else:
        assert outcome == {"status": "indeterminate", "reason": "volume_unverified"}
        assert device.writes == ["Volume:18"]
