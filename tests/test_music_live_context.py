from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend.services.desk_monitor import DeskMonitor
from backend.services.music_curator import CuratorFact, MusicCuratorContext, MusicCuratorContextBuilder
from backend.services.music_discovery import MusicDiscoveryService
from backend.services.music_live_context import MusicLiveContextService
from backend.services.music_semantics import LastFmSemanticAnalyzer

NOW = datetime(2026, 9, 16, 18, 0, tzinfo=timezone.utc)


class FakeDiscovery:
    enabled = True

    def __init__(self):
        self.calls = []

    async def preview(self, mode, *, policy="gentle", count=6, tracks_per_artist=3, intent=None, **options):
        self.calls.append({
            "mode": mode, "policy": policy, "count": count,
            "tracks_per_artist": tracks_per_artist, "intent": intent, **options,
        })
        return SimpleNamespace(
            status="shadow_ready",
            to_dict=lambda: {
                "status": "shadow_ready", "mode": mode, "policy": policy,
                "clusters": [], "shadow": True, "actuation_allowed": False,
            },
        )


class FakeBuilder:
    supported_modes = ("gameday", "gaming", "social")

    def __init__(self, contexts):
        self.contexts = contexts
        self.calls = []

    async def build(self, mode):
        self.calls.append(mode)
        return self.contexts[mode]


def _context(mode, facts=None, suppression=None, generated_at=NOW):
    return MusicCuratorContext(
        mode=mode, generated_at=generated_at, facts=facts or {},
        suppression_reason=suppression,
    )


def _automation(*, mode, game=None, qualification=None, candidate_mode=None, age=1.0):
    class Automation:
        house_state = "home"
        current_mode = mode
        current_game = game
        last_activity_change = NOW - timedelta(minutes=40)

        def is_dnd_active(self):
            return False

        def get_activity_context(self):
            return {
                "current_activity": mode,
                "current_activity_source": "process",
                "current_activity_source_key": "process:desktop",
                "process_evidence_by_device": {"desktop": {"revision": 4, "committed_mode": mode}},
                "process_observations_by_device": {
                    "desktop": {
                        "observed_mode": mode, "device": "desktop",
                        "source": "process", "revision": 4,
                        "candidate_mode": candidate_mode,
                        "gaming_qualification": qualification,
                        "received_at": NOW.isoformat(),
                        "age_seconds": age,
                    }
                },
            }

    return Automation()


@pytest.mark.asyncio
async def test_gaming_adapter_exposes_only_fresh_foreground_game_as_trusted_identity():
    state = SimpleNamespace(
        automation=_automation(
            mode="gaming", game="valheim", qualification="foreground_game",
            candidate_mode="gaming", age=2.0,
        ),
        weather_service=None, music_mapper=SimpleNamespace(mapping={"gaming": []}),
        music_bandit=None, sonos=None,
    )
    state.desk_monitor = DeskMonitor()
    state.automation._last_process_observation_by_device = {"desktop": SimpleNamespace(revision=4)}
    state.desk_monitor.activity(state.automation, 4, "game", "valheim.exe")
    builder = MusicCuratorContextBuilder(state, now_fn=lambda: NOW)

    context = await builder.build("gaming")

    assert context.facts["gaming_identity_trusted"].value is True
    assert context.facts["game"].value == "valheim"
    assert context.facts["game"].usable is True
    assert context.facts["game"].source == "automation_engine:desktop_foreground_game"


@pytest.mark.asyncio
async def test_gaming_adapter_does_not_trust_background_game_identity():
    state = SimpleNamespace(
        automation=_automation(
            mode="gaming", game="valheim", qualification="background_game_not_foreground",
            candidate_mode="working", age=2.0,
        ),
        weather_service=None, music_mapper=SimpleNamespace(mapping={"gaming": []}),
        music_bandit=None, sonos=None,
    )
    builder = MusicCuratorContextBuilder(state, now_fn=lambda: NOW)

    context = await builder.build("gaming")

    assert context.facts["gaming_identity_trusted"].value is False
    assert context.facts["game"].value == "valheim"
    assert context.facts["game"].usable is False
    assert context.facts["game"].source == "automation_engine:untrusted_game_context"


@pytest.mark.asyncio
async def test_stale_foreground_report_does_not_authorize_game_identity():
    state = SimpleNamespace(
        automation=_automation(
            mode="gaming", game="valheim", qualification="foreground_game",
            candidate_mode="gaming", age=31.0,
        ),
        weather_service=None, music_mapper=SimpleNamespace(mapping={"gaming": []}),
        music_bandit=None, sonos=None,
    )
    context = await MusicCuratorContextBuilder(state, now_fn=lambda: NOW).build("gaming")
    assert context.facts["gaming_identity_trusted"].value is False
    assert context.facts["game"].usable is False


@pytest.mark.asyncio
async def test_social_adapter_uses_bounded_session_phase_not_ever_changing_age():
    state = SimpleNamespace(
        automation=_automation(mode="social"), weather_service=None,
        music_mapper=SimpleNamespace(mapping={"social": []}), music_bandit=None,
        sonos=None,
    )
    context = await MusicCuratorContextBuilder(state, now_fn=lambda: NOW).build("social")
    assert context.facts["social_active"].value is True
    assert context.facts["social_session_phase"].value == "steady"


@pytest.mark.asyncio
async def test_gameday_music_context_uses_held_schedule_without_refreshing_provider():
    class Automation:
        house_state = "home"
        current_mode = "gameday"
        def is_dnd_active(self):
            return False

    class GameDay:
        def current_state(self):
            return None
        def peek_upcoming_schedule(self, limit=1):
            return [{
                "opponent": "Houston Texans",
                "colts_are_home": True,
                "kickoff_utc": NOW + timedelta(days=2),
            }][:limit]
        async def get_upcoming_schedule(self, limit=1):
            raise AssertionError("music context must not refresh ESPN schedule")

    state = SimpleNamespace(
        automation=Automation(), gameday=GameDay(), weather_service=None,
        music_mapper=SimpleNamespace(mapping={"pregameday": []}),
        music_bandit=None, sonos=None,
    )
    builder = MusicCuratorContextBuilder(
        state, setting_loader=lambda key: _none_async(), now_fn=lambda: NOW,
    )
    context = await builder.build("gameday")
    assert context.facts["opponent"].value == "Houston Texans"
    assert context.facts["opponent"].source == "gameday_schedule_cache"


async def _none_async():
    return None


@pytest.mark.asyncio
async def test_live_gaming_valheim_specializes_only_from_trusted_game_fact():
    context = _context("gaming", facts={
        "game": CuratorFact("valheim", "automation_engine:desktop_foreground_game", usable=True),
        "gaming_identity_trusted": CuratorFact(True, "automation_engine:desktop_process"),
    })
    discovery = FakeDiscovery()
    service = MusicLiveContextService(
        app_state=SimpleNamespace(automation=SimpleNamespace(current_mode="gaming")),
        context_builder=FakeBuilder({"gaming": context}), discovery=discovery,
    )

    result = await service.preview(policy="explore", count=4, tracks_per_artist=2)

    assert result["status"] == "shadow_ready"
    assert result["live_context"]["semantic_request"] == "valheim"
    assert discovery.calls == [{
        "mode": "gaming", "policy": "explore", "count": 4,
        "tracks_per_artist": 2, "intent": "valheim", "game_quiet": True,
    }]


@pytest.mark.asyncio
async def test_untrusted_game_fact_keeps_generic_gaming_semantics():
    context = _context("gaming", facts={
        "game": CuratorFact("valheim", "automation_engine:untrusted_game_context", usable=False),
    })
    discovery = FakeDiscovery()
    service = MusicLiveContextService(
        app_state=SimpleNamespace(automation=SimpleNamespace(current_mode="gaming")),
        context_builder=FakeBuilder({"gaming": context}), discovery=discovery,
    )
    status = await service.status()
    assert status["semantic_request"] == "gaming"
    assert "no trusted foreground" in status["semantic_reason"]


@pytest.mark.asyncio
async def test_gameday_reuses_existing_clutch_stakes_policy_for_semantic_flavor():
    context = _context("gameday", facts={
        "opponent": CuratorFact("Texans", "gameday_state"),
        "season_week": CuratorFact(15, "gameday_playoff_state"),
        "playoff_probability": CuratorFact(0.6, "gameday_playoff_state"),
        "division_gap_games": CuratorFact(1, "gameday_playoff_state"),
        "is_preseason": CuratorFact(False, "gameday_playoff_state"),
        "is_eliminated": CuratorFact(False, "gameday_playoff_state"),
    })
    discovery = FakeDiscovery()
    service = MusicLiveContextService(
        app_state=SimpleNamespace(automation=SimpleNamespace(current_mode="gameday")),
        context_builder=FakeBuilder({"gameday": context}), discovery=discovery,
    )

    status = await service.status()

    assert status["consumer"] == "gameday"
    assert status["semantic_request"] == "gameday_clutch"
    assert status["semantic_reason"] == "existing Game Day stakes tier: clutch"


@pytest.mark.asyncio
async def test_stale_gameday_stakes_do_not_drive_semantic_specialization():
    context = _context("gameday", facts={
        "season_week": CuratorFact(15, "gameday_playoff_state", usable=False),
        "division_gap_games": CuratorFact(0, "gameday_playoff_state", usable=False),
    })
    service = MusicLiveContextService(
        app_state=SimpleNamespace(automation=SimpleNamespace(current_mode="gameday")),
        context_builder=FakeBuilder({"gameday": context}), discovery=FakeDiscovery(),
    )
    status = await service.status()
    assert status["semantic_request"] == "gameday"
    assert status["semantic_reason"].endswith("standard")


@pytest.mark.asyncio
async def test_inactive_or_suppressed_live_context_never_calls_discovery():
    discovery = FakeDiscovery()
    inactive = MusicLiveContextService(
        app_state=SimpleNamespace(automation=SimpleNamespace(current_mode="working")),
        context_builder=FakeBuilder({}), discovery=discovery,
    )
    assert (await inactive.preview())["status"] == "inactive"

    suppressed_context = _context("social", suppression="dnd_active")
    suppressed = MusicLiveContextService(
        app_state=SimpleNamespace(automation=SimpleNamespace(current_mode="social")),
        context_builder=FakeBuilder({"social": suppressed_context}), discovery=discovery,
    )
    assert (await suppressed.preview())["status"] == "suppressed"
    assert discovery.calls == []


def test_context_signature_ignores_generation_timestamp_but_tracks_meaningful_fact_change():
    first = _context("social", facts={"current_track": CuratorFact("A", "sonos")}, generated_at=NOW)
    same = _context("social", facts={"current_track": CuratorFact("A", "sonos", "later")}, generated_at=NOW + timedelta(minutes=5))
    changed = _context("social", facts={"current_track": CuratorFact("B", "sonos")}, generated_at=NOW + timedelta(minutes=5))
    assert MusicLiveContextService._signature(first) == MusicLiveContextService._signature(same)
    assert MusicLiveContextService._signature(first) != MusicLiveContextService._signature(changed)


@pytest.mark.asyncio
async def test_same_live_context_reenters_discovery_so_fresh_taste_feedback_can_rerank():
    context = _context("social")
    discovery = FakeDiscovery()
    service = MusicLiveContextService(
        app_state=SimpleNamespace(automation=SimpleNamespace(current_mode="social")),
        context_builder=FakeBuilder({"social": context}), discovery=discovery,
    )
    await service.preview()
    await service.preview()
    assert len(discovery.calls) == 2
    assert all(call["intent"] == "social" for call in discovery.calls)


class SyntheticCatalog:
    enabled = True

    def __init__(self, labels):
        self.labels = labels

    async def discover_artist_candidates(self, mode, *, count, tracks_per_artist):
        assert mode == "gaming"
        return [{
            "artist_name": "Example",
            "seed_artist": "Seed",
            "source_match": 1.0,
            "tracks": [
                {"provider": "test", "provider_id": name, "track_name": name}
                for name in self.labels
            ],
        }]

    async def get_semantic_tags(self, artist_name, *, track_name=None, limit):
        assert track_name in self.labels  # Never borrow an artist's tags.
        tags = self.labels[track_name]
        if tags is None:
            raise TimeoutError
        return [{"name": tag} for tag in tags]

    async def snapshot(self):
        return None


def _game_preview(game, period, labels, *, music="evening"):
    catalog = SyntheticCatalog(labels)
    discovery = MusicDiscoveryService(
        source=catalog, taste_provider=catalog, semantic_analyzer=LastFmSemanticAnalyzer(catalog),
    )
    context = _context("gaming", facts={
        "game": CuratorFact(game, "automation_engine:desktop_foreground_game"),
        "local_period": CuratorFact(music, "home_clock"),
        "lighting_period": CuratorFact(period, "automation_engine"),
    })
    return MusicLiveContextService(
        app_state=SimpleNamespace(automation=SimpleNamespace(current_mode="gaming")),
        context_builder=FakeBuilder({"gaming": context}), discovery=discovery,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("period", ["day", "evening", "night", "late_night"])
async def test_league_veto_beats_mixed_tags_titles_and_artist_adjacency(period):
    service = _game_preview("league_of_legends", period, {
        "A": ["cinematic", "calm", "intense boss-battle"],
        "B": ["orchestral", "ambient", "high-energy"],
        "Battle of the Valley": ["peaceful", "fantasy"],
        "C": [],
        "D": None,
        "E": ["cinematic", "peaceful", "piano"],
        "F": ["orchestral", "fantasy", "strings", "calm"],
    })
    result = await service.preview()
    assert result["shadow"] and not result["actuation_allowed"]
    assert result["live_context"]["semantic_request"] == "league"
    cluster, = result["discovery"]["clusters"]
    assert [t["track_name"] for t in cluster["tracks"]] == ["F", "E"]


@pytest.mark.asyncio
@pytest.mark.parametrize("period", ["day", "evening", "night", "late_night"])
async def test_league_no_battle_fallback_even_when_every_track_fails(period):
    service = _game_preview("league_of_legends", period, {
        "A": ["orchestral", "peaceful", "epic combat score"],
        "B": ["intense", "fantasy", "calm"],
        "C": ["ambient"],
        "D": None,
    })
    for policy in ("gentle", "explore"):
        result = await service.preview(policy=policy)
        assert result["status"] == "no_candidates"
        assert result["discovery"]["clusters"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("game,theme", [
    ("league_of_legends", "cinematic fantasy"),
    ("valheim", "Nordic folk"),
    ("rust", "atmospheric industrial"),
])
@pytest.mark.parametrize("period", ["night", "late_night"])
async def test_game_nights_require_track_calm_and_theme(game, theme, period):
    labels = {"A": [theme, "instrumental"], "B": [theme, "calm", "intense electro"]}
    empty = await _game_preview(game, period, labels).preview()
    assert empty["status"] == "no_candidates"
    labels["C"] = [theme, "mellow", "instrumental"]
    result = await _game_preview(game, period, labels).preview()
    cluster, = result["discovery"]["clusters"]
    assert [t["track_name"] for t in cluster["tracks"]] == ["C"]
    day = await _game_preview(game, "day", {"A": labels["A"]}).preview()
    assert day["status"] == ("no_candidates" if game == "league_of_legends" else "shadow_ready")
    quiet = await _game_preview(game, "evening", {"A": labels["A"]}, music="night").preview()
    assert quiet["status"] == "no_candidates"


@pytest.mark.asyncio
@pytest.mark.parametrize("exe,expected", [
    ("valheim.exe", "valheim"), ("league of legends.exe", "league"),
    ("leagueoflegends.exe", "league"), ("rustclient.exe", "rust"),
    ("leagueclient.exe", "gaming"), ("other.exe", "gaming"),
])
async def test_actual_foreground_label_reaches_preview_without_a_lighting_profile(exe, expected):
    engine = _automation(mode="gaming", qualification="foreground_game", candidate_mode="gaming")
    engine.get_time_period = lambda: "night"
    engine._last_process_observation_by_device = {"desktop": SimpleNamespace(revision=4)}
    state = SimpleNamespace(automation=engine, desk_monitor=DeskMonitor())
    state.desk_monitor.activity(engine, 4, "game", exe)
    discovery = FakeDiscovery()
    service = MusicLiveContextService(
        app_state=state, context_builder=MusicCuratorContextBuilder(state, now_fn=lambda: NOW),
        discovery=discovery,
    )
    result = await service.preview()
    assert exe not in str(result)
    assert discovery.calls[0]["intent"] == expected
    if expected != "gaming":
        assert discovery.calls[0]["game_quiet"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("revision,age,qualification,kind", [
    (3, 1, "foreground_game", "game"),
    (4, 31, "foreground_game", "game"),
    (4, 1, "background_game_not_foreground", "game"),
    (4, 1, "foreground_game", "other"),
])
async def test_mismatched_game_evidence_never_falls_back_to_old_profile(
    revision, age, qualification, kind,
):
    engine = _automation(mode="gaming", game="rust", qualification=qualification,
                         candidate_mode="gaming", age=age)
    engine._last_process_observation_by_device = {"desktop": SimpleNamespace(revision=revision)}
    state = SimpleNamespace(automation=engine, desk_monitor=DeskMonitor())
    state.desk_monitor.activity(engine, revision, kind, "league of legends.exe")
    context = await MusicCuratorContextBuilder(state, now_fn=lambda: NOW).build("gaming")
    assert context.facts["gaming_identity_trusted"].value is False
    assert context.facts["game"].usable is False


@pytest.mark.asyncio
@pytest.mark.parametrize("alias", ["league", "lol", "League of Legends", "league_of_legends"])
async def test_league_aliases_veto_blended_track_and_title(alias):
    result = await _game_preview(alias, "day", {
        "Quiet Finale (BossFight remix)": ["cinematic", "calm"],
        "Rising": ["ambient", "orchestral battle-theme"],
    }).preview()
    assert result["live_context"]["semantic_request"] == "league"
    assert result["status"] == "no_candidates"


@pytest.mark.asyncio
async def test_missing_identity_has_battle_veto_without_forcing_calm_or_a_theme():
    result = await _game_preview(None, "day", {
        "Quiet Finale (BossFight remix)": ["calm"],
        "Rising": ["orchestral battle-theme"],
        "Other": ["energetic"],
    }).preview()
    assert result["live_context"]["semantic_request"] == "gaming"
    cluster, = result["discovery"]["clusters"]
    assert [t["track_name"] for t in cluster["tracks"]] == ["Other"]


@pytest.mark.asyncio
@pytest.mark.parametrize("period", ["day", "evening", "night", "late_night"])
async def test_league_requires_calm_instruments_and_filters_disputed_tracks(period):
    good = ["calm", "fantasy", "strings"]
    result = await _game_preview("league_of_legends", period, {
        "Siege": good, "Warzone": good, "Skirmish": good, "A": ["cinematic"], "B": ["calm", "fantasy"],
        "C": [*good, "epic bombastic"], "D": [*good, "not orchestral"],
        "E": [*good, "vocals"], "F": good,
    }).preview()
    cluster, = result["discovery"]["clusters"]
    assert [t["track_name"] for t in cluster["tracks"]] == ["F"]


@pytest.mark.asyncio
async def test_unidentified_game_still_observes_quiet_hours():
    result = await _game_preview(None, "night", {"A": ["metal"], "B": ["ambient"]}).preview()
    cluster, = result["discovery"]["clusters"]
    assert [t["track_name"] for t in cluster["tracks"]] == ["B"]


@pytest.mark.asyncio
@pytest.mark.parametrize("game,day,night", [
    ("league_of_legends", {"Strings", "Piano"}, {"Strings", "Piano"}),
    ("valheim", {"Fjord", "Saga"}, {"Fjord"}),
    ("rust", {"Wasteland", "Ruins"}, {"Wasteland"}),
])
async def test_same_catalog_across_games_and_both_quiet_clocks(game, day, night):
    catalog = {
        "Strings": ["calm", "orchestral", "strings"],
        "Piano": ["peaceful", "cinematic fantasy", "piano"],
        "Fjord": ["Nordic folk", "ambient"],
        "Saga": ["Viking metal"],
        "Wasteland": ["industrial", "ambient"],
        "Ruins": ["atmospheric", "survival"],
        "Raid": ["industrial ambient", "intense battle"],
        "Unknown": [],
    }
    for lighting, music, expected in [
        ("day", "day", day), ("evening", "night", night), ("late_night", "evening", night),
        (None, None, night),
    ]:
        result = await _game_preview(game, lighting, catalog, music=music).preview()
        cluster, = result["discovery"]["clusters"]
        assert {track["track_name"] for track in cluster["tracks"]} == expected
        assert cluster["semantic_intent"] == result["live_context"]["semantic_request"]
