"""Pure event traces. No discovery, playback, host or persistence."""

from dataclasses import replace

import pytest

from backend.services.game_music_session import GameMusicSession


@pytest.fixture
def session():
    return GameMusicSession()


def observe(session, **updates):
    event = dict(
        now=10.0, gaming=True, game="valheim", allowed=True, speaker="owned",
        manual_revision=1, volume=16, period="day",
    )
    return session.update(**(event | updates))


def start(session):
    decision = observe(session, speaker="neutral")
    assert (decision.action, decision.game, decision.volume) == ("start", "valheim", 16)
    assert session.complete(decision, success=True)
    return decision


def test_duplicate_claims_and_completion_are_single_use(session):
    first = observe(session, speaker="neutral")
    assert observe(session, speaker="neutral").action == "hold"
    assert not session.current(replace(first))
    assert session.current(first)
    assert session.complete(first, success=True)
    assert not session.complete(first, success=True)
    assert observe(session).action == "hold"


@pytest.mark.parametrize("game", ["league_of_legends", "rust", "valheim"])
def test_fresh_named_games_are_eligible_only_from_neutral(session, game):
    assert observe(session, speaker="unknown", game=game).action == "hold"
    decision = observe(session, speaker="neutral", game=game)
    assert decision.action == "start" and decision.game == game


@pytest.mark.parametrize("game", ["leagueclient.exe", "gaming", "unknown", None])
def test_unidentified_foreground_never_starts(session, game):
    assert observe(session, game=game, speaker="neutral").action == "hold"


def test_switch_uses_new_game_and_cancels_old_generation(session):
    first = observe(session, speaker="neutral")
    second = observe(session, speaker="neutral", game="rust")
    assert not session.complete(first, success=True)
    assert second.generation > first.generation and second.action == "start"
    assert session.complete(second, success=True)
    switch = observe(session, game="league_of_legends")
    assert (switch.action, switch.game) == ("switch", "league_of_legends")
    assert observe(session, game="league_of_legends").action == "hold"
    assert session.complete(switch, success=True)
    assert observe(session, game="league_of_legends").action == "hold"


@pytest.mark.parametrize("event", [
    {"speaker": "paused"}, {"speaker": "stopped"}, {"speaker": "external"},
    {"speaker": "unknown"}, {"speaker": "neutral"}, {"manual_revision": 2},
    {"allowed": False}, {"volume": 0}, {"period": "unknown"},
])
def test_loss_of_authority_never_moves_speaker_or_restarts_mid_game(session, event):
    start(session)
    pending = observe(session, game="rust")
    decision = observe(session, **event)
    assert decision.action == "interrupt" and decision.volume is None
    assert not session.current(decision)
    assert not session.complete(pending, success=True)
    assert observe(session, game="rust", speaker="neutral").action == "hold"
    assert observe(session, game=None, speaker="neutral").action == "hold"
    assert observe(session, gaming=False, speaker="neutral").action == "hold"
    start(session)


@pytest.mark.parametrize("speaker", ["paused", "stopped", "external", "owned", "ended"])
def test_no_takeover_at_entry_even_if_player_later_becomes_empty(session, speaker):
    assert observe(session, speaker=speaker).action == "interrupt"
    assert observe(session, speaker="neutral").action == "hold"


@pytest.mark.parametrize("exit_event", [{"gaming": False}, {"game": None}])
def test_exit_or_stale_observation_releases_once_with_no_added_grace(session, exit_event):
    start(session)
    release = observe(session, now=10.01, **exit_event)
    assert (release.action, release.game, release.volume) == ("release", "valheim", None)
    assert observe(session, now=11, **exit_event).action == "hold"
    assert session.complete(release, success=True)
    assert observe(session, now=12, speaker="neutral", **exit_event).action == "hold"


def test_manual_pause_wins_even_on_exit(session):
    start(session)
    assert observe(session, gaming=False, speaker="paused").action == "interrupt"


def test_expiry_invalidates_unsettled_start(session):
    pending = observe(session, speaker="neutral")
    assert observe(session, game=None, speaker="neutral").action == "hold"
    assert not session.complete(pending, success=True)


def test_only_verified_end_allows_continuation(session):
    start(session)
    end = observe(session, speaker="ended", period="night")
    assert end.action == "continue" and end.volume == 12
    assert observe(session, speaker="ended", period="night").action == "hold"
    assert session.complete(end, success=True)
    assert observe(session, speaker="owned", period="night", volume=12).action == "hold"
    assert observe(session, speaker="stopped").action == "interrupt"


@pytest.mark.parametrize("period,volume,expected", [
    ("day", 49, 25), ("evening", 26, 22), ("night", 25, 12),
    ("late_night", 25, 8), ("late_night", 3, 3), ("day", 1, 1),
])
def test_startup_only_lowers_volume(session, period, volume, expected):
    decision = observe(session, speaker="neutral", period=period, volume=volume)
    assert decision.volume == expected


def test_quieter_period_adjusts_without_replacing_current_music(session):
    start(session)
    night = observe(session, period="night")
    assert night.action == "adjust" and night.volume == 12
    late = observe(session, period="late_night")
    assert not session.current(night)
    assert late.action == "adjust" and late.volume == 8
    assert session.complete(late, success=True)
    assert observe(session, period="day", volume=8).action == "hold"


@pytest.mark.parametrize("evt", [
    {"manual_revision": -1}, {"volume": True}, {"volume": 101},
    {"now": float("nan")}, {"now": 9}, {"allowed": None},
])
def test_bad_input_fences_pending_action(session, evt):
    first = observe(session, speaker="neutral")
    assert observe(session, speaker="neutral", **evt).action == "interrupt"
    assert not session.current(first)


def test_uncertain_result_does_not_retry(session):
    decision = observe(session, speaker="neutral")
    assert session.complete(decision, success=False)
    assert observe(session, speaker="neutral").action == "hold"


def test_exit_does_not_erase_manual_fence_until_release_settles(session):
    start(session)
    release = observe(session, gaming=False)
    assert session.current(release)
    assert observe(session, gaming=False, manual_revision=2).action == "interrupt"
    assert not session.complete(release, success=True)
    assert observe(session, manual_revision=2, speaker="neutral").action == "start"


def test_exit_allows_next_session_with_new_manual_baseline(session):
    start(session)
    release = observe(session, gaming=False)
    assert session.complete(release, success=True)
    assert observe(session, manual_revision=5, speaker="neutral").action == "start"


def test_paused_exit_does_not_require_a_second_non_gaming_poll(session):
    start(session)
    assert observe(session, gaming=False, speaker="paused").action == "interrupt"
    assert observe(session, speaker="neutral").action == "start"
