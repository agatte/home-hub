"""Search through real Sonos queue validation with a synthetic speaker and Apple metadata."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
from soco.exceptions import SoCoUPnPException

from backend.services import music_catalog_search as apple
from backend.services.audio_ownership import VOLUME
from backend.services.music_search import MusicSearch
from backend.services.music_session_service import MAX_TICKETS, TICKET_TTL
from backend.services.playlist_catalog import AppleMusicShareCatalog
from tests.test_music_selected_manual_integration import session

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("fast_simulated_sonos_poll")]

SONGS = tuple(
    apple.CatalogItem(
        "song", identity, "Track " + identity, "Example", "Release",
        "https://music.apple.com/us/album/release/1?i=" + identity, "2", "1",
        2, number, 1, 1,
    )
    for number, identity in enumerate(("11", "12"), 1)
)
PARENTS = {
    "album": apple.CatalogItem("album", "1", "Release", "Example", "Release", "", "2", "1", 2),
    "artist": apple.CatalogItem("artist", "2", "Example", "Example", "", "", "2", ""),
}


def allowed():
    return True


async def setup(monkeypatch, *, volume=15, shuffle=False):
    state, device, _, _ = await session("artist_mix", house="home", volume=volume, shuffle=shuffle)
    state.automation.is_dnd_active = lambda: False
    device.household_id = "local"
    state.music_apple_catalog = AppleMusicShareCatalog(
        state.sonos, lookup_source=None, verified_household_id="local",
    )
    state.sonos.get_favorites = AsyncMock(return_value=[
        {"source": "playlist", "uri": device.playlist.resources[0].uri, "title": device.playlist.title},
        {"source": "favorite", "uri": "example:unavailable", "title": "Unusable", "playback_supported": False},
    ])

    async def search(term, kind, *, still_authorized):
        assert still_authorized()
        return SONGS if kind == "song" else (PARENTS[kind],)

    async def lookup(item, *, still_authorized):
        assert still_authorized()
        return (item,) if item.kind == "song" else SONGS

    monkeypatch.setattr(apple, "search", AsyncMock(side_effect=search))
    monkeypatch.setattr(apple, "lookup", AsyncMock(side_effect=lookup))
    return MusicSearch(state), device


async def browse(service, kind="song"):
    return await service.browse("owner", allowed, kind=kind, term="" if kind == "playlist" else "Example")


@pytest.mark.parametrize("kind,choice,expected", [
    ("song", 1, ["12"]), ("artist", 0, ["11"]), ("artist", "group", ["11", "12"]),
    ("album", "group", ["11", "12"]), ("playlist", 0, ["121", "122"]),
])
@pytest.mark.parametrize("volume", [7, 38])
async def test_search_to_verified_play_no_queue_clear_or_continuation(monkeypatch, kind, choice, expected, volume):
    service, device = await setup(monkeypatch, volume=volume)
    first = await browse(service, kind)
    assert first["status"] == "ready"
    assert not device.writes
    page = first
    if kind in PARENTS:
        assert (await service.play("owner", allowed, first["token"], 0))["reason"] == "choice_not_visible"
        page = await service.browse("owner", allowed, token=first["token"], index=0)
        assert page["group_size"] == 2
        assert not device.writes
    elif kind == "playlist":
        assert page["items"] == [{"kind":"playlist", "title":device.playlist.title}]
    result = await service.play("owner", allowed, page["token"], choice)
    assert result == {"status":"started", "reason":"advancing_playback_verified"}, (result, device.writes)
    assert device.ids == ["foreign", *expected]
    assert device.index == 2 and device.volume == min(volume, 18)
    assert device.writes[-3:] == ["SetQueue", "Seek", "Play"]
    assert device.writes.count("Play") == 1
    assert not any(write.startswith("Clear") for write in device.writes)
    if kind == "playlist":
        apple.search.assert_not_called()
        apple.lookup.assert_not_called()
    else:
        service.state.sonos.get_favorites.assert_not_called()
    before = device.writes[:]
    assert (await service.play("owner", allowed, page["token"], choice))["reason"] == "selection_used"
    assert device.writes == before


@pytest.mark.parametrize("condition,reason", [
    ("mute", "sonos_muted"), ("zero", "sonos_volume_zero"),
    ("dnd", "dnd_active"), ("sleep", "sleeping_active"), ("away", "apartment_away"),
    ("ambient", "ambient_playback_owned"), ("tts", "tts_active"), ("travel", "travel_mode_active"),
    ("other_home", "catalog_speaker_unverified"), ("wrong_lookup", "catalog_changed"),
    ("offline", "sonos_unavailable"), ("missing", "catalog_unavailable"),
    ("paused", "catalog_limited"), ("changed", "changed"),
])
async def test_uncertain_or_ineligible_never_writes(monkeypatch, condition, reason):
    service, device = await setup(monkeypatch, volume=0 if condition == "zero" else 15)
    state = service.state
    page = await browse(service)
    if condition == "mute":
        device.mute = True
    if condition == "sleep":
        state.automation.house_state = "sleeping"
    if condition == "dnd":
        state.automation.is_dnd_active = lambda: True
    if condition == "away":
        state.away_manager.away = True
    if condition == "ambient":
        state.ambient_sound.get_state = lambda: {"playing":True}
    if condition == "tts":
        state.tts.is_speaking = True
    if condition == "travel":
        state.music_assisted_playback._lifecycle_state = lambda: {"travel":True}
    if condition == "other_home":
        device.household_id = "other"
    if condition == "wrong_lookup":
        apple.lookup.side_effect = None
        apple.lookup.return_value = (SONGS[1],)
    if condition == "offline":
        state.sonos._connected = False
    if condition == "missing":
        apple.lookup.side_effect = apple.CatalogUnavailable()
    if condition == "paused":
        apple.lookup.side_effect = apple.CatalogLimited()
    if condition == "changed":
        async def newer(*_args, **_kwargs):
            state.audio_ownership.record_manual_intent((VOLUME,))
            return (SONGS[0],)
        apple.lookup.side_effect = newer
    result = await service.play("owner", allowed, page["token"], 0)
    assert (result["status"], result["reason"]) == ("suppressed", reason)
    assert device.writes == []


@pytest.mark.parametrize("change", ["incomplete","order","count","artist","identity","title"])
async def test_album_exact_order_and_members_are_rechecked(monkeypatch, change):
    service, device = await setup(monkeypatch)
    first = await browse(service, "album")
    page = await service.browse("owner", allowed, token=first["token"], index=0)
    altered = {
        "incomplete": SONGS[:1], "order": SONGS[::-1], "count": (*SONGS, SONGS[0]),
        "artist": (SONGS[0], replace(SONGS[1], artist="other")),
        "identity": (SONGS[0], replace(SONGS[1], identity="21")),
        "title": (SONGS[0], replace(SONGS[1], title="other")),
    }
    apple.lookup.side_effect = None
    apple.lookup.return_value = altered[change]
    assert (await service.play("owner", allowed, page["token"], "group"))["reason"] == "catalog_changed"
    assert not device.writes
    apple.lookup.return_value = SONGS[:1]
    partial = await service.browse("owner", allowed, token=first["token"], index=0)
    assert len(partial["items"]) == 1 and not partial["group_size"]


async def test_a_newer_owner_action_or_session_expiry_cannot_be_overridden(monkeypatch):
    service, device = await setup(monkeypatch)
    now = 100.0
    service.clock = lambda: now
    token = (await browse(service))["token"]
    assert (await service.play("other", allowed, token, 0))["reason"] == "selection_expired"
    assert (await service.play("owner", lambda: False, token, 0))["reason"] == "selection_expired"
    assert (await service.play("owner", allowed, token, -1))["reason"] == "choice_not_visible"
    now += TICKET_TTL
    assert (await service.play("owner", allowed, token, 0))["reason"] == "selection_expired"
    apple.lookup.assert_not_called()
    assert not device.writes


async def test_provider_cooldown_is_shared_with_details_and_excludes_sonos(monkeypatch):
    service, device = await setup(monkeypatch)
    now = 2.0
    service.clock = lambda: now
    token = (await browse(service, "artist"))["token"]
    for _ in range(17):
        assert (await browse(service))["status"] == "ready"
    held = await service.browse("owner", allowed, token=token, index=0)
    assert held == {"status":"suppressed", "reason":"catalog_limited", "retry_after":60}
    apple.lookup.assert_not_called()
    assert (await browse(service, "playlist"))["status"] == "ready"
    now += 60
    assert (await browse(service))["status"] == "ready"
    apple.search.side_effect = apple.CatalogLimited()
    assert (await browse(service))["retry_after"] == 60
    now += 20
    assert (await browse(service))["retry_after"] == 40
    assert apple.search.await_count == 20
    assert not device.writes


async def test_bounded_result_store_and_no_automatic_lookup(monkeypatch):
    service, device = await setup(monkeypatch)
    first = await browse(service, "playlist")
    for _ in range(MAX_TICKETS):
        await browse(service, "playlist")
    assert first["token"] not in service.pages
    assert len(service.pages) == MAX_TICKETS
    apple.search.assert_not_called()
    apple.lookup.assert_not_called()
    assert not device.writes


async def test_same_selection_cannot_issue_two_commands(monkeypatch):
    service, device = await setup(monkeypatch)
    token = (await browse(service))["token"]
    results = await asyncio.gather(*[service.play("owner", allowed, token, 0) for _ in range(2)])
    assert sorted(row["status"] for row in results) == ["started","suppressed"]
    assert device.writes.count("Play") == 1


@pytest.mark.parametrize("failure", ["fault","late_sleep","late_intent","prefix","wrong_song"])
async def test_no_retry_or_play_after_uncertain_append(monkeypatch, failure):
    service, device = await setup(monkeypatch)
    info = await browse(service, "album")
    token = (await service.browse("owner", allowed, token=info["token"], index=0))["token"]

    def interrupt():
        if failure == "fault":
            raise SoCoUPnPException("private fault", "800", "private details")
        if failure == "late_sleep":
            service.state.automation.house_state = "sleeping"
        if failure == "late_intent":
            service.state.audio_ownership.record_manual_intent((VOLUME,))
        if failure == "prefix":
            device.ids[0] = "21"
        if failure == "wrong_song":
            device.ids[-1] = "22"

    device.after_append = interrupt
    result = await service.play("owner", allowed, token, "group")
    assert result["status"] == "indeterminate"
    if failure == "fault":
        assert result["reason"] == "manual_queue_error_800"
    assert "private" not in str(result)
    assert device.writes == ["Stop", "Append:11"] and device.state == "STOPPED"
    assert (await service.play("owner", allowed, token, "group"))["reason"] == "selection_expired"
    assert device.writes == ["Stop", "Append:11"]


@pytest.mark.parametrize("kind", ["song", "playlist"])
async def test_playing_queue_cannot_advance_into_incomplete_selection(monkeypatch, kind):
    service, device = await setup(monkeypatch, volume=38)
    token = (await browse(service, kind))["token"]
    seen = []

    def boundary():
        seen.append(device.state)
        if device.state == "PLAYING":
            # The last existing track finishes immediately on append.
            device.index += 1
        service.state.automation.house_state = "sleeping"

    device.after_append = boundary
    result = await service.play("owner", allowed, token, 0)
    assert result["status"] == "indeterminate"
    assert seen == ["STOPPED"]
    assert device.index == 1 and device.state == "STOPPED"
    assert device.writes == ["Stop", "Append:11" if kind == "song" else "AppendPlaylist"]


async def test_unconfirmed_stop_prevents_append(monkeypatch):
    service, device = await setup(monkeypatch)
    token = (await browse(service))["token"]
    device.Stop = lambda *a, **kw: device.writes.append("UnconfirmedStop")
    result = await service.play("owner", allowed, token, 0)
    assert result == {"status": "indeterminate", "reason": "manual_stop_unverified"}
    assert device.ids == ["foreign"] and device.writes == ["UnconfirmedStop"]


@pytest.mark.parametrize("when", ["lookup", "waiting_for_audio", "stale_start"])
async def test_new_external_audio_or_stale_selection_wins_before_admission(monkeypatch, when):
    from backend.services import hosting_music
    from backend.services.audio_ownership import MANUAL_TRANSPORT_DIMENSIONS
    from types import SimpleNamespace

    service, device = await setup(monkeypatch)
    token = (await browse(service))["token"]
    authority = service.state.audio_ownership
    manual = authority.run_manual
    now = 100.0
    monkeypatch.setattr(hosting_music, "time", SimpleNamespace(monotonic=lambda: now))

    async def boundary():
        await authority.invalidate_manual(MANUAL_TRANSPORT_DIMENSIONS, source="sonos_poll",
                                          reason="off_dashboard_track_boundary")

    async def lookup(*args, **kwargs):
        if when == "lookup":
            await boundary()
        return (SONGS[0],)

    async def wait(*args, **kwargs):
        nonlocal now
        if when == "waiting_for_audio":
            await boundary()
        if when == "stale_start":
            now += 3.1
        return await manual(*args, **kwargs)

    apple.lookup.side_effect = lookup
    monkeypatch.setattr(authority, "run_manual", wait)
    result = await service.play("owner", allowed, token, 0)
    assert result == {"status": "suppressed", "reason": "changed"}
    assert not device.writes and device.ids == ["foreign"]


async def test_expire_even_without_another_request(monkeypatch):
    from backend.services import music_search
    service, device = await setup(monkeypatch)
    monkeypatch.setattr(music_search, "TICKET_TTL", 0.01)
    token = (await browse(service, "playlist"))["token"]
    assert token in service.pages
    await asyncio.sleep(0.05)
    assert not service.pages
    assert not device.writes


async def test_interruption_during_admission_persistence_vetoes_play(monkeypatch):
    from backend.services.audio_ownership import INTERRUPTION, VOLUME

    service, device = await setup(monkeypatch)
    token = (await browse(service))["token"]
    authority = service.state.audio_ownership
    pending = []

    async def announce(*args):
        if not pending:
            pending.append(asyncio.create_task(authority.acquire_interruption(
                owner="tts", purpose="announcement", dimensions=(INTERRUPTION, VOLUME),
            )))
            # Ingress happens before the announcement can acquire the shared lock.
            await asyncio.sleep(0)

    monkeypatch.setattr(authority, "_save_setting", announce)
    result = await service.play("owner", allowed, token, 0)
    assert len(pending) == 1
    assert await pending[0]
    assert not device.writes
    assert result == {"status": "suppressed", "reason": "changed"}


@pytest.mark.parametrize("condition", ["missing", "title", "duplicate", "later_missing", "exact"])
async def test_live_cloud_favorite_is_checked_before_stop_and_again_at_append(monkeypatch, condition):
    from types import SimpleNamespace

    from soco.data_structures import DidlPlaylistContainer, DidlResource

    service, device = await setup(monkeypatch)
    title = "Example cloud playlist"
    uri = device.cloud_uri = "x-rincon-cpcontainer:cloud"
    device.cloud_tracks = ["121", "122"]
    service.state.sonos.get_favorites.return_value = [{"source": "favorite", "title": title, "uri": uri}]
    container = DidlPlaylistContainer(
        title, "FV:2", "FV:2/1", resources=[DidlResource(uri, "x-rincon-cpcontainer:*:*:*")],
    )
    entry = SimpleNamespace(title="New name" if condition == "title" else title, reference=container)
    lookups = []

    def fetch():
        lookups.append(device.state)
        if condition == "missing" or (condition == "later_missing" and len(lookups) > 1):
            return []
        return [entry, entry] if condition == "duplicate" else [entry]

    device.music_library = SimpleNamespace(get_sonos_favorites=fetch)
    page = await browse(service, "playlist")
    assert page["items"] == [{"kind": "favorite", "title": title}]
    result = await service.play("owner", allowed, page["token"], 0)
    if condition == "exact":
        assert result["status"] == "started"
        assert device.writes[:2] == ["Stop", "AppendCloud"]
        assert lookups == ["PLAYING", "STOPPED"]
    elif condition == "later_missing":
        assert device.writes == ["Stop"] and result["status"] == "indeterminate"
    else:
        assert device.writes == []
        assert result == {"status": "suppressed", "reason": "favorite_changed"}
    apple.search.assert_not_called()
    apple.lookup.assert_not_called()


MODES = ("NORMAL", "SHUFFLE", "SHUFFLE_NOREPEAT", "REPEAT_ALL", "REPEAT_ONE", "SHUFFLE_REPEAT_ONE")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("volume", [7, 38])
@pytest.mark.parametrize("kind", ["song", "artist", "album"])
async def test_single_song_preserves_mode_and_exact_queue(monkeypatch, mode, volume, kind):
    service, device = await setup(monkeypatch, volume=volume)
    device.play_mode = mode
    page = await browse(service, kind)
    if kind != "song":
        page = await service.browse("owner", allowed, token=page["token"], index=0)
        assert page["group_size"] == 2
    assert not device.writes
    result = await service.play("owner", allowed, page["token"], 1)
    assert result == {"status": "started", "reason": "advancing_playback_verified"}
    assert device.ids == ["foreign", "12"]
    assert device.index == 2 and device.track == device.resource("12")
    assert device.play_mode == mode and device.volume == min(volume, 18)
    expected = ["Stop", "Append:12"] + (["Volume:18"] if volume > 18 else []) + ["SetQueue", "Seek", "Play"]
    assert device.writes == expected
    assert (await service.play("owner", allowed, page["token"], 1))["reason"] == "selection_used"
    assert device.writes == expected


@pytest.mark.parametrize("mode", MODES[1:])
@pytest.mark.parametrize("kind", ["album", "single_album", "artist", "playlist", "favorite"])
async def test_non_song_selection_still_requires_normal(monkeypatch, mode, kind):
    service, device = await setup(monkeypatch)
    device.play_mode = mode
    if kind == "single_album":
        apple.search.side_effect = apple.lookup.side_effect = None
        apple.search.return_value = (replace(PARENTS["album"], track_count=1),)
        apple.lookup.return_value = (replace(SONGS[0], track_count=1),)
    if kind == "favorite":
        service.state.sonos.get_favorites.return_value = [
            {"source": "favorite", "title": "Example", "uri": "x-rincon-cpcontainer:cloud"},
        ]
    search_kind = {"single_album": "album", "favorite": "playlist"}.get(kind, kind)
    page = await browse(service, search_kind)
    if search_kind == "playlist":
        assert page["items"][0]["kind"] == kind
        choice = 0
    else:
        page = await service.browse("owner", allowed, token=page["token"], index=0)
        assert page["group_size"] == (1 if kind == "single_album" else 2)
        choice = "group"
    result = await service.play("owner", allowed, page["token"], choice)
    assert result == {"status": "suppressed", "reason": "sonos_play_mode_owned"}
    assert device.writes == [] and device.ids == ["foreign"] and device.play_mode == mode


@pytest.mark.parametrize("stage", ["seek", "verification", "reorder", "intent"])
async def test_shuffled_song_loses_authority_without_retry(monkeypatch, stage):
    service, device = await setup(monkeypatch, shuffle=True)
    token = (await browse(service))["token"]
    seek = device.Seek
    settings = device.GetTransportSettings
    changed = False

    def after_seek(*args, **kwargs):
        seek(*args, **kwargs)
        if stage == "seek":
            device.play_mode = "REPEAT_ALL"
        elif stage == "reorder":
            device.ids.reverse()
            device.revision += 1
        elif stage == "intent":
            service.state.audio_ownership.record_manual_intent((VOLUME,))

    def during_verification(*args, **kwargs):
        nonlocal changed
        # A single different mode sample must veto even if the final read agrees.
        if stage == "verification" and "Play" in device.writes and not changed:
            changed = True
            return {"PlayMode": "SHUFFLE_NOREPEAT"}
        return settings(*args, **kwargs)

    device.Seek = after_seek
    device.GetTransportSettings = during_verification
    result = await service.play("owner", allowed, token, 0)
    assert result["status"] == "indeterminate"
    expected = ["Stop", "Append:11", "SetQueue", "Seek"]
    if stage == "verification":
        assert changed and result["reason"] == "playback_start_unverified"
        expected.append("Play")
    assert device.writes == expected
    assert (await service.play("owner", allowed, token, 0))["reason"] == "selection_expired"
    assert device.writes == expected


def _insert_on_speaker(device, position, fault=None):
    """A native queue with positional item IDs, including an older copy of song 11."""
    device.ids = [str(n) for n in range(1000, 1301)]
    device.ids[5] = "11"
    device.index = 80
    device.track = device.resource(device.ids[device.index - 1])
    read = device.Browse
    append = device.AddURIToQueue

    def browse_page(args, **kwargs):
        page = read(args, **kwargs)
        start = int(dict(args)["StartingIndex"]) + 1
        prefix, *items = page["Result"].split("<item>")
        page["Result"] = prefix + "".join(
            f'<item id="Q:0/{n}" parentID="Q:0">{item}' for n, item in enumerate(items, start)
        )
        return page

    def insert(args, **kwargs):
        response = append(args, **kwargs)
        device.ids.insert(position - 1, device.ids.pop())
        if position <= device.index:
            device.index += 1
        response["FirstTrackNumberEnqueued"] = str(position)
        if fault == "receipt":
            response["FirstTrackNumberEnqueued"] = "7"  # old copy, same Apple ID
        elif fault == "prefix":
            device.ids[0] = "999"
        elif fault == "suffix":
            device.ids[-1] = "999"
        elif fault == "wrong_song":
            device.ids[position - 1] = "12"
        elif fault == "mode":
            device.play_mode = "NORMAL"
        elif fault == "cursor":
            device.index += 1
        elif fault == "timeout":
            def unavailable(*args, **kwargs):
                raise TimeoutError("private speaker data")
            device.Browse = unavailable
        elif fault == "revision":
            device.revision -= 1
        return response

    device.Browse = browse_page
    device.AddURIToQueue = insert


@pytest.mark.parametrize("position", [1, 65, 151])
async def test_shuffled_insert_targets_only_new_copy(monkeypatch, position):
    service, device = await setup(monkeypatch, shuffle=True)
    _insert_on_speaker(device, position)
    original = list(device.ids)
    token = (await browse(service))["token"]
    result = await service.play("owner", allowed, token, 0)
    assert result == {"status": "started", "reason": "advancing_playback_verified"}
    assert device.ids == original[:position - 1] + ["11"] + original[position - 1:]
    assert device.index == position and device.track == device.resource("11")
    assert device.play_mode == "SHUFFLE"
    assert device.writes == ["Stop", "Append:11", "SetQueue", "Seek", "Play"]


@pytest.mark.parametrize("fault", [
    "receipt", "prefix", "suffix", "wrong_song", "mode", "cursor", "normal", "group", "timeout", "revision",
])
async def test_unverified_or_ordered_insert_never_plays(monkeypatch, fault):
    service, device = await setup(monkeypatch, shuffle=fault not in {"normal", "group"})
    _insert_on_speaker(device, 1 if fault != "prefix" else 65, fault)
    if fault == "group":
        album = await browse(service, "album")
        page = await service.browse("owner", allowed, token=album["token"], index=0)
        choice = "group"
    else:
        page = await browse(service)
        choice = 0
    result = await service.play("owner", allowed, page["token"], choice)
    assert result["status"] == "indeterminate"
    assert result["reason"] == {
        "receipt": "song_queue_first", "prefix": "song_queue_first",
        "suffix": "song_queue_rows", "wrong_song": "song_queue_identity",
        "mode": "song_queue_mode", "cursor": "song_queue_cursor",
        "timeout": "song_queue_snapshot", "revision": "song_queue_revision",
        "normal": "song_queue_receipt", "group": "manual_append_unverified",
    }[fault]
    assert device.writes == ["Stop", "Append:11"]
    assert (await service.play("owner", allowed, page["token"], choice))["reason"] == "selection_expired"
    assert device.writes == ["Stop", "Append:11"]


@pytest.mark.parametrize("failed_read,reason", [(2, "song_queue_target"), (3, "song_queue_version")])
async def test_final_snapshot_timeout_is_not_a_confirmed_change(monkeypatch, failed_read, reason):
    service, device = await setup(monkeypatch, shuffle=True)
    speaker = service.state.sonos
    read = speaker._queue_item_snapshot_sync
    calls = 0

    def snapshot(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == failed_read:
            raise TimeoutError("private device information")
        return read(*args, **kwargs)

    monkeypatch.setattr(speaker, "_queue_item_snapshot_sync", snapshot)
    token = (await browse(service))["token"]
    assert await service.play("owner", allowed, token, 0) == {
        "status": "indeterminate", "reason": reason,
    }
    assert device.writes == ["Stop", "Append:11"]


@pytest.mark.parametrize("case", [
    "end", "first", "other", "temporary", "duplicate", "reorder", "wrong_song",
    "version", "intent", "unstable", "timeout", "ordinary", "malformed",
])
async def test_shuffled_reconcile_once_without_readding(monkeypatch, case):
    service, device = await setup(monkeypatch, shuffle=case != "ordinary")
    _insert_on_speaker(device, 151)
    device.ids.extend(["1400", "1401", "1402"])
    if case != "duplicate":
        device.ids[5] = "1005"
    original = device.ids.copy()
    add = device.AddURIToQueue
    browse_page = device.Browse
    reads = 0

    def insert(*args, **kwargs):
        result = add(*args, **kwargs)
        result["FirstTrackNumberEnqueued"] = {
            "first": "1", "other": "116", "temporary": "151", "malformed": "151",
        }.get(case, "305")
        if case == "reorder":
            device.ids[40], device.ids[41] = device.ids[41], device.ids[40]
        if case == "wrong_song":
            device.ids[150] = "12"
        return result

    def page(args, **kwargs):
        nonlocal reads
        values = dict(args)
        if len(device.ids) == 305 and values["RequestedCount"] == 32 and not values["StartingIndex"]:
            reads += 1
            if reads == 2:
                if case == "version":
                    device.revision += 1
                if case == "timeout":
                    raise TimeoutError("private")
                if case == "intent":
                    service.state.audio_ownership.record_manual_intent((VOLUME,))
        result = browse_page(args, **kwargs)
        if case == "malformed":
            bad = device.resource("1040")
            value = "unverified" if reads == 1 else bad
            result["Result"] = result["Result"].replace(f"<res>{bad}</res>", f"<res>{value}</res><res/>")
        if reads == 1 and case in {"temporary", "unstable"}:
            result["Result"] = result["Result"].replace('id="Q:0/42"', 'id="Q:0/42" restricted="true"')
        return result

    device.AddURIToQueue = insert
    device.Browse = page
    token = (await browse(service))["token"]
    result = await service.play("owner", allowed, token, 0)
    if case in {"end", "first", "other", "temporary"}:
        assert result["status"] == "started"
        assert device.ids == original[:150] + ["11"] + original[150:]
        assert device.index == 151 and device.play_mode == "SHUFFLE"
        assert device.writes == ["Stop", "Append:11", "SetQueue", "Seek", "Play"]
    else:
        assert result["status"] == "indeterminate"
        assert reads == (1 if case == "ordinary" else 2)
        assert device.writes == ["Stop", "Append:11"]
        assert (await service.play("owner", allowed, token, 0))["reason"] == "selection_expired"
        assert device.writes == ["Stop", "Append:11"]
