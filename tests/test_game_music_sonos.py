"""Synthetic Apple queue and player only. No network or discovery."""
import asyncio
import hashlib
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.services.audio_ownership import AUDIO_DIMENSIONS, AudioOwnershipService
from backend.services.game_music_sonos import GameMusicSonos
from backend.services.playlist_catalog import VerifiedMusicCandidate
from backend.services.sonos_service import SonosService

pytestmark = pytest.mark.asyncio


def _song(song):
    uri = f"https://music.apple.com/us/album/test/1?i={song}"
    return VerifiedMusicCandidate(
        "itunes_search", song, "track", "title", uri, "itunes_search+sonos_share_link",
        metadata={"artist_name": "artist", "apple_music_canonical": f"song:{song}",
                  "playback_verification": "live_verified"},
        playback_capability="supported", playback_adapter="sonos_apple_music_share_link",
        playback_reference=uri,
    )


PAIR = (_song("11"), _song("22"))


def _yes():
    return True


class Speaker:
    connected = True
    is_coordinator = True
    uid = "synthetic"
    volume = 15
    mute = False
    state = "STOPPED"
    track = 0
    revision = 1
    pos = 1
    verified = True
    append_hook = staticmethod(lambda: None)
    prepare_unloaded = staticmethod(SonosService.prepare_unloaded)
    _canonical_apple_music_share_link = staticmethod(SonosService._canonical_apple_music_share_link)
    clamp_prepared_volume = SonosService.clamp_prepared_volume

    def __init__(self):
        self.device = self
        self.contentDirectory = self.avTransport = self
        self.songs = []
        self.events = []

    def _uri(self, index):
        return f"x-sonos-http:song:{self.songs[index]}?sid=204"

    def _xml(self, indices):
        rows = "".join(f"<item><res>{self._uri(i)}</res></item>" for i in indices)
        return f"<DIDL-Lite>{rows}</DIDL-Lite>"

    def Browse(self, args, timeout):
        return {"TotalMatches": len(self.songs), "NumberReturned": len(self.songs),
                "UpdateID": str(self.revision), "Result": self._xml(range(len(self.songs)))}

    def _queue_item_snapshot_sync(self, index, timeout):
        return str(self.revision), len(self.songs), self._xml([index])

    def _prepare_evidence_sync(self):
        return {
            "queue_uid": self.uid, "queue_size": len(self.songs), "queue_update_id": str(self.revision),
            "queue_first_item_hash": hashlib.sha256(self._xml([0]).encode()).hexdigest() if self.songs else None,
            "play_mode": "NORMAL", "volume": self.volume, "mute": self.mute, "coordinator": self.is_coordinator,
            "transport_state": self.state, "queue_track": self.track,
            "current_uri": "x-rincon-queue:synthetic#0" if self.track else "",
            "queue_track_uri": self._uri(self.track - 1) if self.track else "",
            "metadata": "", "media_metadata": "", "title": "",
            "position": f"0:00:{self.pos:02}", "duration": "0:03:00",
        }

    async def get_prepare_evidence(self):
        return self._prepare_evidence_sync()

    async def _safe_mutation_call(self, fn, *args):
        return fn(*args)

    def _add_apple_music_share_link_sync(self, uri):
        self.events.append("append")
        self.songs.append(uri.split("=")[1])
        self.revision += 1
        self.append_hook()
        return len(self.songs)

    def _play_queue_item_if_unchanged_sync(self, index, size, snapshot, **proof):
        assert proof["still_current"]() and snapshot == self._queue_item_snapshot_sync(index, 1)
        self.events.append("play")
        self.track = index + 1
        self.state = "PLAYING"
        return True

    async def _verify_queue_playback_started(self, index, size, snapshot, **proof):
        return self.verified and self.track == index + 1 and self._uri(index) in proof["expected_resources"]

    def Seek(self, args, timeout):
        self.events.append("seek")
        self.track = dict(args)["Target"]
        self.pos = 0

    def Play(self, args, timeout):
        self.events.append("play")
        self.state = "PLAYING"
        self.pos = 1

    def pause(self):
        self.events.append("pause")
        self.state = "PAUSED_PLAYBACK"
        return True

    async def set_volume_if_playback_unchanged(self, evidence, target, still_allowed):
        assert still_allowed() and evidence == self._prepare_evidence_sync()
        self.events.append("lower")
        self.volume = target
        return True


@pytest.fixture
def equipment():
    speaker = Speaker()
    owner = AudioOwnershipService(setting_loader=AsyncMock(return_value={}), setting_saver=AsyncMock())
    return GameMusicSonos(speaker, owner), speaker, owner


async def test_owned_switch_adjust_and_exit(equipment):
    player, speaker, owner = equipment
    assert await player.observe() == ("neutral", 15)
    assert await player.update("rust", PAIR, 12, _yes) == "started"
    assert await player.observe() == ("owned", 12)
    assert player.played_ids == ("11",)
    assert await player.update("rust", (), 18, _yes) == "playing"
    assert await player.update("rust", (), 8, _yes) == "lowered"
    assert await player.update("valheim", (_song("33"), _song("44")), 20, _yes) == "started"
    assert player.played_ids == ("33",)
    assert await player.stop(_yes) == "paused"
    assert player.has_session() and await player.observe() == ("neutral", 8)
    assert speaker.songs == ["11", "22", "33", "44"]
    assert speaker.events == ["append", "append", "play", "lower", "append", "append", "seek", "pause"]
    assert owner.capture_selected_manual_intent() == 0


async def test_natural_progress_no_restart(equipment, monkeypatch):
    player, speaker, _ = equipment
    now = 10
    monkeypatch.setattr("backend.services.game_music_sonos.monotonic", lambda: now)
    speaker.pos = 58
    original = speaker._prepare_evidence_sync

    def short_song():
        return dict(original(), duration="0:01:00")

    speaker._prepare_evidence_sync = short_song
    assert await player.update("rust", PAIR, 15, _yes) == "started"
    now += 3
    speaker.track, speaker.pos = 2, 1
    assert await player.observe() == ("owned", 15)
    assert player.played_ids == ("11", "22")
    speaker.state = "STOPPED"
    assert await player.observe() == ("stopped", 15)
    assert await player.update("rust", PAIR, 15, _yes) == "suppressed"
    assert speaker.events == ["append", "append", "play"]


@pytest.mark.parametrize("field,value", [
    ("volume", 20), ("mute", True), ("state", "STOPPED"), ("state", "PAUSED_PLAYBACK"),
    ("revision", 20), ("track", 2), ("is_coordinator", False), ("device", None),
])
async def test_external_changes_never_pause(equipment, field, value):
    player, speaker, _ = equipment
    assert await player.update("rust", PAIR, 15, _yes) == "started"
    setattr(speaker, field, value)
    assert await player.stop(_yes) == "suppressed"
    assert speaker.events == ["append", "append", "play"]


@pytest.mark.parametrize("event", ["manual", "forget", "replacement", "intent", "reject"])
async def test_revocation_during_append(equipment, event):
    player, speaker, owner = equipment
    admitted = True

    def interrupt():
        nonlocal admitted
        if event == "manual":
            owner.record_manual_intent(AUDIO_DIMENSIONS)
        elif event == "forget":
            player.forget()
        elif event == "replacement":
            speaker.songs[0] = "999"
        elif event == "intent":
            admitted = False
        else:
            raise TimeoutError

    speaker.append_hook = interrupt
    assert await player.update("rust", PAIR, 15, lambda: admitted) == "indeterminate"
    assert speaker.events == ["append"]
    assert speaker.songs and await player.stop(_yes) == "idle"


@pytest.mark.parametrize("issue", ["busy", "retained", "mute", "away", "duplicate", "unverified", "mismatch"])
async def test_no_unproven_launch_or_clamp(equipment, issue):
    player, speaker, owner = equipment
    pair = PAIR
    if issue == "busy":
        speaker.state = "PLAYING"
    elif issue == "retained":
        speaker.songs.append("999")
    elif issue == "mute":
        speaker.mute = True
    elif issue == "away":
        await owner.set_lifecycle_away(True)
    elif issue == "duplicate":
        pair = (PAIR[0], PAIR[0])
    elif issue == "unverified":
        pair = (replace(PAIR[0], verified=False), PAIR[1])
    else:
        pair = (replace(PAIR[0], uri=PAIR[1].uri), PAIR[1])
    assert await player.update("rust", pair, 8, _yes) == "suppressed"
    assert not speaker.events and speaker.volume == 15


async def test_unverified_start_never_assumes_ownership(equipment):
    player, speaker, _ = equipment
    speaker.verified = False
    assert await player.update("rust", PAIR, 15, _yes) == "indeterminate"
    assert player.played_ids == ()
    assert await player.stop(_yes) == "idle"
    assert speaker.events == ["append", "append", "play"]


async def test_intervening_revision_aborts_switch_without_seek(equipment):
    player, speaker, owner = equipment
    assert await player.update("rust", PAIR, 15, _yes) == "started"
    speaker.append_hook = lambda: owner.record_manual_intent(AUDIO_DIMENSIONS)
    assert await player.update("valheim", (_song("33"), _song("44")), 15, _yes) == "indeterminate"
    assert speaker.events == ["append", "append", "play", "append"]
    assert await player.stop(_yes) == "idle"


async def test_lost_epoch_blocks_adjust(equipment):
    player, speaker, owner = equipment
    assert await player.update("rust", PAIR, 15, _yes) == "started"
    await owner.capture_opportunistic(AUDIO_DIMENSIONS, claim=True)
    assert await player.update("rust", (), 8, _yes) == "suppressed"
    assert speaker.events == ["append", "append", "play"]


async def test_cancelled_real_settled_worker_stops_after_first_append(equipment):
    import threading

    player, speaker, _ = equipment
    reached = asyncio.Event()
    resume = threading.Event()
    loop = asyncio.get_running_loop()

    def wait():
        loop.call_soon_threadsafe(reached.set)
        assert resume.wait(3)

    speaker.append_hook = wait
    speaker._safe_mutation_call = SonosService._settled_thread_call
    task = asyncio.create_task(player.update("rust", PAIR, 15, _yes))
    try:
        await asyncio.wait_for(reached.wait(), 2)
        task.cancel()
    finally:
        resume.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert speaker.events == ["append"]
    assert player.game is None


async def test_only_proven_automatic_pause_allows_another_launch(equipment):
    player, speaker, _ = equipment
    assert await player.update("rust", PAIR, 15, _yes) == "started"
    assert await player.stop(_yes) == "paused"
    assert await player.observe() == ("neutral", 15)
    assert await player.update("valheim", (_song("33"), _song("44")), 8, _yes) == "started"
    assert speaker.events[-5:] == ["lower", "append", "append", "seek", "play"]
    assert speaker.track == 3 and speaker.volume == 8
    assert await player.observe() == ("owned", 8)


@pytest.mark.parametrize("event", ["manual", "revision", "position", "stop", "forgotten", "prefix"])
async def test_revoke_pause_receipt_before_later_launch(equipment, event):
    player, speaker, owner = equipment
    assert await player.update("rust", PAIR, 15, _yes) == "started"
    assert await player.stop(_yes) == "paused"
    if event == "manual":
        owner.record_manual_intent(AUDIO_DIMENSIONS)
    elif event == "position":
        speaker.pos += 1
    elif event == "revision":
        speaker.revision += 1
    elif event == "forgotten":
        player.forget()
    elif event == "prefix":
        speaker.songs[1] = "999"
    else:
        speaker.state = "STOPPED"
    assert await player.update("valheim", PAIR, 8, _yes) != "started"
    assert speaker.volume == 15
    assert speaker.events == ["append", "append", "play", "pause"]
    assert not player.has_session()


async def test_no_pause_receipt_after_uncertain_or_external_pause(equipment):
    player, speaker, _ = equipment
    assert await player.update("rust", PAIR, 15, _yes) == "started"

    def already_paused():
        speaker.state = "PAUSED_PLAYBACK"
        raise RuntimeError("701 Transition not available")

    speaker.pause = already_paused
    assert await player.stop(_yes) == "indeterminate"
    assert await player.observe() == ("paused", 15)
    assert not player.has_session()


TAIL = (_song("33"), _song("44"))


@pytest.fixture
async def progressing(equipment, monkeypatch):
    player, speaker, _ = equipment
    clock = SimpleNamespace(now=10)
    monkeypatch.setattr("backend.services.game_music_sonos.monotonic", lambda: clock.now)
    assert await player.update("rust", PAIR, 15, _yes) == "started"
    assert not player.needs_refill()
    clock.now += 2
    speaker.pos += 2
    assert await player.observe() == ("owned", 15)
    assert player.needs_refill()
    return (*equipment, clock)


async def test_refill_only_appends_and_preserves_release(progressing):
    player, speaker, _, _clock = progressing
    assert await player.refill(TAIL, _yes)
    assert speaker.events == ["append", "append", "play", "append", "append"]
    assert speaker.songs == ["11", "22", "33", "44"]
    assert (speaker.track, speaker.volume, player.remaining_capacity()) == (1, 15, 28)
    assert player.played_ids == ("11",)
    assert not player.needs_refill() and not await player.refill((_song("55"),), _yes)
    assert await player.observe() == ("owned", 15)
    assert await player.stop(_yes) == "paused"


@pytest.mark.parametrize("invalid", [(), (PAIR[1],), (TAIL[0], TAIL[0]),
                                      (replace(TAIL[0], verified=False),), TAIL * 4])
async def test_refill_rejected_pool_retains_control(progressing, invalid):
    player, speaker, _, _clock = progressing
    assert not await player.refill(invalid, _yes)
    assert player.playing_owned() and await player.stop(_yes) == "paused"
    assert speaker.events == ["append", "append", "play", "pause"]


@pytest.mark.parametrize("event", ["manual", "stop", "paused", "volume", "prefix", "jump", "stale", "source"])
async def test_refill_refuses_changed_proof(progressing, event):
    player, speaker, owner, clock = progressing
    if event == "manual":
        owner.record_manual_intent(AUDIO_DIMENSIONS)
    elif event == "stop":
        speaker.state = "STOPPED"
    elif event == "paused":
        speaker.state = "PAUSED_PLAYBACK"
    elif event == "volume":
        speaker.volume += 1
    elif event == "prefix":
        speaker.songs[1] = "999"
    elif event == "source":
        speaker.track += 1
    elif event == "stale":
        clock.now += 13
    else:
        speaker.pos += 20
    assert not await player.refill(TAIL, _yes)
    assert speaker.events == ["append", "append", "play"]
    assert not player.needs_refill()


@pytest.mark.parametrize("event", ["timeout", "stop", "revision", "manual", "changed", "withdraw", "seek"])
async def test_refill_uncertainty_no_later_command(progressing, event):
    player, speaker, owner, _clock = progressing
    allowed = True

    def interrupt():
        nonlocal allowed
        if event == "timeout":
            raise TimeoutError
        elif event == "stop":
            speaker.state = "STOPPED"
        elif event == "revision":
            speaker.revision -= 1
        elif event == "manual":
            owner.record_manual_intent(AUDIO_DIMENSIONS)
        elif event == "changed":
            speaker.songs[-1] = "999"
        elif event == "seek":
            speaker.pos += 10
        else:
            allowed = False

    speaker.append_hook = interrupt
    assert not await player.refill(TAIL, lambda: allowed)
    assert not player.has_session()
    assert not await player.refill(TAIL, _yes)
    assert await player.stop(_yes) == "idle"
    assert speaker.events == ["append", "append", "play", "append"]


async def test_refill_stale_plan_and_prewrite_withdrawal_keep_original(progressing):
    player, speaker, _, clock = progressing
    assert not await player.refill(TAIL, lambda: False)
    browse = speaker.Browse

    def delayed(*args, **kwargs):
        clock.now += 3.1
        speaker.pos += 3
        return browse(*args, **kwargs)

    speaker.Browse = delayed
    assert not await player.refill(TAIL, _yes)
    speaker.Browse = browse
    assert player.playing_owned() and await player.stop(_yes) == "paused"
    assert speaker.events == ["append", "append", "play", "pause"]


async def test_refill_honors_32_track_limit_across_switches(progressing):
    player, speaker, _, clock = progressing
    for n in range(5):
        group = tuple(_song(str(100 + 6*n + i)) for i in range(6 if n < 4 else 3))
        assert await player.update("valheim" if n % 2 == 0 else "rust", group, 15, _yes) == "started"
    assert player.remaining_capacity() == 3
    clock.now += 2
    speaker.pos += 2
    assert await player.observe() == ("owned", 15)
    assert player.needs_refill()
    assert not await player.refill(TAIL + (_song("55"), _song("66")), _yes)
    assert await player.refill(TAIL + (_song("55"),), _yes)
    assert player.remaining_capacity() == 0
    assert not player.needs_refill() and len(speaker.songs) == 32


async def test_stop_during_final_browse_never_confirms_refill(progressing):
    player, speaker, _, _clock = progressing
    browse = speaker.Browse

    def stopped(*args, **kwargs):
        rows = browse(*args, **kwargs)
        if len(speaker.songs) == 3:
            speaker.state = "STOPPED"
        return rows

    speaker.Browse = stopped
    assert not await player.refill((TAIL[0],), _yes)
    assert not player.has_session()
    assert speaker.events == ["append", "append", "play", "append"]


async def test_refill_near_boundary_retains_native_progress_and_release(equipment, monkeypatch):
    player, speaker, _ = equipment
    now = 10
    monkeypatch.setattr("backend.services.game_music_sonos.monotonic", lambda: now)
    original = speaker._prepare_evidence_sync
    speaker._prepare_evidence_sync = lambda: dict(original(), duration="0:00:09")
    assert await player.update("rust", PAIR, 15, _yes) == "started"
    now += 2
    speaker.pos = 3
    assert await player.observe() == ("owned", 15)
    assert player.needs_refill()
    now += 1
    speaker.pos = 4
    assert not await player.refill(TAIL, _yes)
    assert await player.observe() == ("owned", 15)
    assert not player.needs_refill()
    now += 6
    speaker.track, speaker.pos = 2, 1
    assert await player.observe() == ("owned", 15)
    assert await player.refill((TAIL[0],), _yes)
    now += 3
    speaker.pos = 4
    assert await player.observe() == ("owned", 15)
    now += 6
    speaker.track, speaker.pos = 3, 1
    assert await player.observe() == ("owned", 15)
    assert player.played_ids == ("11", "22", "33")
    assert await player.stop(_yes) == "paused"
    assert speaker.events == ["append", "append", "play", "append", "pause"]


async def test_last_seconds_keep_only_the_confirmed_prefix(equipment, monkeypatch):
    player, speaker, _ = equipment
    clock = SimpleNamespace(now=10)
    monkeypatch.setattr("backend.services.game_music_sonos.monotonic", lambda: clock.now)
    original = speaker._prepare_evidence_sync
    speaker._prepare_evidence_sync = lambda: dict(original(), duration="0:00:09")
    assert await player.update("rust", PAIR, 15, _yes) == "started"
    clock.now += 2
    speaker.pos += 2
    assert await player.observe() == ("owned", 15)

    def advance():
        clock.now += 1
        speaker.pos += 1

    speaker.append_hook = advance
    assert await player.refill(TAIL, _yes) == 1
    assert speaker.songs == ["11", "22", "33"]
    assert player.playing_owned() and player.remaining_capacity() == 29
    assert await player.stop(_yes) == "paused"
    assert speaker.events == ["append", "append", "play", "append", "pause"]
