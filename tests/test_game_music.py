"""Automatic music integration with actual ranking and simulated playback."""
from datetime import datetime, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest

from backend.services.desk_monitor import DeskMonitor
from backend.services.game_music import GameMusic
from backend.services.music_discovery import MusicDiscoveryService
from backend.services.music_semantics import LastFmSemanticAnalyzer
from backend.services.music_taste import MusicTasteSnapshot
from backend.services.music_trust import MusicTrustPolicy
from backend.services.playlist_catalog import VerifiedMusicCandidate


class Catalog:
    enabled = True

    def __init__(self):
        self.items = {}
        self.calls = []

    async def discover_game_candidates(self, intent, **kwargs):
        self.calls.append(intent)
        rows = []
        for index in range(getattr(self, "size", 7)):
            batch = getattr(self, "batch", 0)
            identity = str({"league": 100, "valheim": 200, "rust": 300}[intent] + batch * 10 + index)
            artist, title = f"Artist {index // 2}", f"{intent} {index}"
            url = f"https://music.apple.com/us/album/example/1?i={identity}"
            if batch and index >= 2:
                title = f"{title} edition {batch}"
            self.items[identity] = VerifiedMusicCandidate(
                "itunes_search", identity, "track", title, url, "test",
                metadata={"artist_name": artist, "playback_verification": "live_verified",
                          "apple_music_canonical": f"song:{identity}"},
                playback_capability="supported", playback_adapter="sonos_apple_music_share_link",
                playback_reference=url,
            )
            rows.append({"artist_name": artist, "seed_artist": "test", "source_match": 1.0,
                         "tracks": [{"provider": "itunes_search", "provider_id": identity,
                                     "artist_name": artist, "track_name": title}]})
        groups = {}
        for row in rows:
            groups.setdefault(row["artist_name"], {**row, "tracks": []})["tracks"].extend(row["tracks"])
        return list(groups.values())

    async def get_semantic_tags(self, artist, *, track_name, **kwargs):
        style = {"league": "orchestral", "valheim": "nordic folk", "rust": "industrial ambient"}
        tags = [style[track_name.split()[0]], "ambient"]
        if track_name.endswith(" 0"):
            tags.append("intense battle")
        return [{"name": name} for name in tags]

    async def resolve_tracks(self, artist, tracks):
        return {("itunes_search", t["provider_id"]): self.items[t["provider_id"]] for t in tracks}

    async def get_by_identity(self, provider, identity):
        return self.items[identity]


class Player:
    played_ids = ()
    speaker = "neutral"
    volume = 32

    def __init__(self):
        self.writes = []

    def needs_refill(self):
        return False

    def remaining_capacity(self):
        return 32

    async def observe(self):
        return self.speaker, self.volume

    async def update(self, game, candidates, cap, current):
        assert current() and cap <= self.volume
        self.volume = cap
        ids = tuple(c.provider_id for c in candidates)
        self.writes.append((game, ids, cap))
        if not ids:
            return "lowered"
        self.played_ids = ids[:1]
        self.speaker = "owned"
        return "started"

    async def stop(self, current):
        assert current() and self.speaker == "owned"
        self.writes.append("pause")
        self.speaker = "paused"
        return "paused"

    def forget(self):
        self.played_ids = ()


@pytest.fixture
def music(monkeypatch):
    monkeypatch.setattr("backend.services.game_music._time_period", lambda hour: "day")
    engine = NS(current_mode="gaming", house_state="home", is_dnd_active=lambda: False,
                get_time_period=lambda: "day", age=1)
    engine.get_activity_context = lambda: {
        "current_activity": engine.current_mode, "current_activity_source_key": "process:desktop",
        "process_evidence_by_device": {"desktop": {"revision": 4, "committed_mode": "gaming"}},
        "process_observations_by_device": {"desktop": {
            "revision": 4, "age_seconds": engine.age, "gaming_qualification": "foreground_game",
            "source": "process", "device": "desktop", "candidate_mode": "gaming", "observed_mode": "gaming",
        }},
    }
    engine._last_process_observation_by_device = {"desktop": NS(revision=4)}
    catalog = Catalog()
    taste = NS(snapshot=AsyncMock(return_value=MusicTasteSnapshot(
        datetime.now(timezone.utc), None, {}, {}, {}, {}, {},
    )))
    state = NS(
        bootstrap_ready=True, automation=engine, desk_monitor=DeskMonitor(),
        away_manager=NS(away=False), sonos=NS(connected=True, breaker_open=False),
        tts=NS(is_speaking=False), ambient_sound=NS(get_state=lambda: {}),
        music_assisted_playback=NS(_lifecycle_state=lambda: {}),
        music_mapper=NS(game_music_enabled=True, _manual_music_block_revision=0),
        audio_ownership=NS(capture_selected_manual_intent=lambda: 1),
        music_catalog=catalog, music_taste=taste, music_trust_policy=MusicTrustPolicy(),
        music_approval=NS(latest_actions=AsyncMock(return_value={
            ("itunes_search", "101"): "revoke", ("itunes_search", "103"): "approve",
        })),
        music_discovery=MusicDiscoveryService(
            source=catalog, taste_provider=taste, semantic_analyzer=LastFmSemanticAnalyzer(catalog),
            playable_catalog=catalog,
        ),
    )
    state.desk_monitor.activity(engine, 4, "game", "league of legends.exe")
    return GameMusic(state, Player(), AsyncMock(return_value={}), AsyncMock())


async def test_auto_mix_switch_lower_exit(music):
    await music.tick()
    game, ids, cap = music.player.writes[0]
    assert game == "league_of_legends" and cap == 25
    assert "103" in ids[:2] and set(ids) == {"102", "103", "104", "105", "106"}
    assert music.save.await_count == 1
    await music.tick()
    assert len(music.player.writes) == 1
    music.player.played_ids += (ids[1],)
    state = music.state
    state.automation.get_time_period = lambda: "late_night"
    await music.tick()
    assert music.player.writes[-1] == (game, (), 8)
    assert music.save.await_count == 2
    for exe, slug in [("valheim.exe", "valheim"), ("rustclient.exe", "rust")]:
        state.desk_monitor.activity(state.automation, 4, "game", exe)
        await music.tick()
        assert music.player.writes[-1][0] == slug
        assert music.player.volume == 8
    state.automation.age = 31
    await music.tick()
    assert music.player.writes[-1] == "pause"


@pytest.mark.parametrize("veto", ["busy", "dnd", "off", "away", "pause", "stale", "launcher"])
async def test_ineligible_no_discovery_no_play(music, veto):
    s = music.state
    if veto == "busy":
        music.player.speaker = "external"
    elif veto == "pause":
        music.player.speaker = "paused"
    elif veto == "dnd":
        s.automation.is_dnd_active = lambda: True
    elif veto == "away":
        s.away_manager.away = True
    elif veto == "off":
        s.music_mapper.game_music_enabled = False
    elif veto == "stale":
        s.automation.age = 31
    else:
        s.desk_monitor.activity(s.automation, 4, "game", "leagueclient.exe")
    await music.tick()
    assert not s.music_catalog.calls and not music.player.writes


async def test_manual_during_lookup_never_starts(music):
    async def changed(*args):
        music.state.audio_ownership.capture_selected_manual_intent = lambda: 2
        return {}
    music.state.music_approval.latest_actions.side_effect = changed
    await music.tick()
    await music.tick()
    assert not music.player.writes
    music.save.assert_not_awaited()


@pytest.mark.parametrize("event", ["exit", "error", "manual", "quiet"])
async def test_switch_interrupted_before_submission(music, event):
    await music.tick()
    state = music.state
    state.desk_monitor.activity(state.automation, 4, "game", "valheim.exe")

    async def interrupt(*args):
        if event == "error":
            raise TimeoutError
        if event == "exit":
            state.automation.current_mode = "working"
        if event == "manual":
            state.audio_ownership.capture_selected_manual_intent = lambda: 2
        if event == "quiet":
            state.automation.get_time_period = lambda: "late_night"
        return {}

    state.music_approval.latest_actions.side_effect = interrupt
    if event == "error":
        with pytest.raises(TimeoutError):
            await music.tick()
    else:
        await music.tick()
    if event == "manual":
        assert len(music.player.writes) == 1
    else:
        assert music.player.writes[-1] == "pause"


async def test_mode_volume_does_not_revoke_game_exit(music):
    from backend.services.mode_volume_service import ModeVolumeService
    state = music.state
    owner = NS(invalidate_opportunistic=AsyncMock())
    volume = ModeVolumeService(state.sonos, state.automation, audio_ownership=owner)
    volume.game_music_enabled = True
    volume.game_music_owned = lambda: True
    volume._apply = AsyncMock()
    for mode in ("gaming", "working", "idle"):
        await volume.on_mode_change(mode)
    owner.invalidate_opportunistic.assert_not_awaited()
    await volume.on_mode_change("sleeping")
    owner.invalidate_opportunistic.assert_awaited_once()


async def test_three_launches_with_real_queue_adapter_and_rotating_openers(music):
    from backend.services.audio_ownership import AudioOwnershipService
    from backend.services.game_music_sonos import GameMusicSonos
    from tests.test_game_music_sonos import Speaker

    state = music.state
    state.sonos = Speaker()
    state.sonos.breaker_open = False
    state.audio_ownership = AudioOwnershipService(
        setting_loader=AsyncMock(return_value={}), setting_saver=AsyncMock(),
    )
    player = GameMusicSonos(state.sonos, state.audio_ownership)
    service = GameMusic(state, player, music.load, music.save)
    starts = []
    for _ in range(3):
        state.automation.current_mode = "gaming"
        await service.tick()
        assert state.sonos.state == "PLAYING"
        starts.append(player.played_ids[0])
        state.automation.current_mode = "working"
        await service.tick()
        assert state.sonos.state == "PAUSED_PLAYBACK"
    assert len(set(starts)) == 3
    assert state.sonos.events.count("pause") == state.sonos.events.count("play") == 3
    assert len(state.sonos.songs) == 15


@pytest.mark.parametrize("remaining", [0, 1, 2, 3])
async def test_full_queue_switch_cannot_strand_old_music(music, remaining):
    await music.tick()
    state = music.state
    state.desk_monitor.activity(state.automation, 4, "game", "valheim.exe")
    music.player.remaining_capacity = lambda: remaining
    await music.tick()
    if remaining < 2:
        assert music.player.writes[-1] == "pause"
    else:
        assert music.player.writes[-1][0] == "valheim"
        assert len(music.player.writes[-1][1]) == remaining


async def test_continuous_league_mix_only_records_heard_tracks(music, monkeypatch):
    from backend.services.audio_ownership import AudioOwnershipService
    from backend.services.game_music_sonos import GameMusicSonos
    from tests.test_game_music_sonos import Speaker

    now = 100
    monkeypatch.setattr("backend.services.game_music_sonos.monotonic", lambda: now)
    state = music.state
    speaker = state.sonos = Speaker()
    speaker.breaker_open = False
    evidence = speaker._prepare_evidence_sync
    speaker._prepare_evidence_sync = lambda: dict(evidence(), duration="0:00:12")
    state.audio_ownership = AudioOwnershipService(
        setting_loader=AsyncMock(return_value={}), setting_saver=AsyncMock(),
    )
    player = GameMusicSonos(speaker, state.audio_ownership)
    service = GameMusic(state, player, music.load, music.save)
    await service.tick()
    assert len(speaker.songs) == 5
    for position in range(1, 13):
        for second in (1, 5, 9, 11):
            now = 100 + (position - 1) * 12 + second - 1
            speaker.track, speaker.pos = position, second
            state.music_catalog.batch = len(state.music_catalog.calls)
            await service.tick()
            assert player.playing_owned()
    assert len(speaker.songs) > 12 and len(set(speaker.songs)) == len(speaker.songs)
    assert speaker.events.count("play") == 1 and "seek" not in speaker.events
    assert [e["id"] for e in service.rotation.history()] == speaker.songs[:12]
    assert sum(e["launch"] for e in service.rotation.history()) == 1
    state.automation.current_mode = "working"
    await service.tick()
    assert speaker.events[-1] == "pause"


@pytest.mark.parametrize("fault", ["sparse", "timeout", "manual", "exit", "quiet"])
async def test_refill_discovery_is_bounded_and_interruptible(music, fault):
    await music.tick()
    player = music.player
    player.needs_refill = lambda: True
    player.playing_owned = lambda: True
    player.refill = AsyncMock()
    state = music.state
    if fault != "sparse":
        state.music_catalog.batch = 1

    async def interrupt(*args):
        if fault == "manual":
            state.audio_ownership.capture_selected_manual_intent = lambda: 3
        if fault == "exit":
            state.automation.current_mode = "working"
        if fault == "quiet":
            state.automation.get_time_period = lambda: "night"
        if fault == "timeout":
            raise TimeoutError
        return {}

    if fault != "sparse":
        state.music_approval.latest_actions.side_effect = interrupt
    await music.tick()
    await music.tick()
    player.refill.assert_not_awaited()
    assert len(state.music_catalog.calls) == 2
    if fault == "exit":
        assert player.writes[-1] == "pause"
    elif fault == "quiet":
        assert player.volume == 12
    else:
        assert len(player.writes) == 1


async def test_revoked_results_cannot_consume_lookup_budget(music):
    state = music.state
    state.music_catalog.size = 12
    state.music_approval.latest_actions.return_value = {
        ("itunes_search", str(n)): "revoke" for n in range(101, 110)
    }
    await music.tick()
    assert set(music.player.writes[0][1]) == {"110", "111"}


async def test_revoke_while_looking_up_artist(music):
    approvals = music.state.music_approval.latest_actions
    approvals.side_effect = [{("itunes_search", "101"): "approve"}, {("itunes_search", "101"): "revoke"}]
    await music.tick()
    assert "101" not in music.player.writes[0][1]
