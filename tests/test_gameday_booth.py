"""Commentary must never advance the viewer or acquire a second speaker."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.api.routes.gameday import get_viewer_sync
from backend.services import gameday_booth
from backend.services.gameday_booth import GameDayBooth
from backend.services.gameday_service import GameDayService, GameDayState, GameDayStateTransition
from backend.services.gameday_viewer_sync import GameDayViewerSync
from backend.services.music_mapper import MusicMapper
from backend.services.pregame_audio_policy import PregameAudioDecision
from tests.test_celebration_orchestrator import _make_orchestrator, _provider_td
from tests.test_gameday_viewer_sync import FakeTime, _dt, _record_hulu, _trust_chrome_hulu
from tests.test_gameday_viewer_sync_route import _request


@pytest.fixture
async def room(monkeypatch):
    voice = AsyncMock(return_value=None)
    monkeypatch.setattr(gameday_booth.gameday_voice, "synthesize", voice)
    time = FakeTime()
    ws = SimpleNamespace(broadcast=AsyncMock())
    sync = GameDayViewerSync(clock=time.clock, monotonic=time.monotonic, ws_manager=ws)
    game = GameDayService(SimpleNamespace(house_state="home", current_mode="gameday"), ws)
    game._current_game_id = "game-1"
    game._current_state = GameDayState(
        "in-progress", "Comets", datetime.now(timezone.utc), 14, 17, 2, "0:15", None, None,
    )
    orch, hue, tts, _, _ = _make_orchestrator(viewer_sync=sync)
    orch._gameday = game
    orch._compute_target_volume = lambda *args: 18
    booth = GameDayBooth(game, sync, ws, None, orch.speak_report)
    sync.booth = orch.booth = booth
    await _trust_chrome_hulu(sync, time, time.wall - 30)
    try:
        yield SimpleNamespace(**locals())
    finally:
        await orch.close()
        await booth.close()
        await sync.close()


async def settle(r):
    for _ in range(8):
        await asyncio.sleep(0)


async def show(r, **changes):
    state = r.game.current_state()
    data = dict(kickoff_utc=state.kickoff_utc.isoformat(), status="in-progress",
                opponent="Comets", score_colts=14, score_opp=17, quarter=2)
    data.update(changes)
    r.time.advance(1)
    r.sync.queue_state(data, _dt(r.time.wall - 30))
    await _record_hulu(r.sync, r.time, r.time.wall - 30)
    await settle(r)


async def test_drive_then_half_only_on_visible_transition(room):
    r = room
    await show(r, current_drive={"team": "colts", "plays": 5, "yards": 30})
    assert r.booth.snapshot()["kind"] == "drive"
    r.tts.speak.assert_not_called()
    await show(r, halftime=True)
    report = (await get_viewer_sync(_request(r.sync)))["commentary"]
    assert report["kind"] == "halftime" and "14" in report["text"]
    r.tts.speak.assert_awaited_once()
    assert r.tts.speak.await_args.args[0] == report["text"]
    guard = r.tts.speak.await_args.kwargs["admission"]
    assert await guard()
    await show(r, halftime=True)
    r.tts.speak.assert_awaited_once()
    r.game._automation.current_mode = "sleeping"
    assert not await guard()
    r.hue.set_light.assert_not_called()


@pytest.mark.parametrize("reason", ["seek", "stale", "wrong_game"])
async def test_async_result_is_discarded_if_picture_changed(room, monkeypatch, reason):
    r = room
    waiting = asyncio.Event()

    async def slow(*args, **kwargs):
        await waiting.wait()
        return "Future score"

    r.booth.api_key = "mock"
    monkeypatch.setattr(gameday_booth, "compose", slow)
    await show(r)
    await show(r, halftime=True)
    assert r.booth.calls == 1
    if reason == "seek":
        r.time.advance(1)
        await _record_hulu(r.sync, r.time, r.time.wall - 60)
    elif reason == "stale":
        r.time.advance(4)
    else:
        r.game._current_state = None
    waiting.set()
    await settle(r)
    assert not r.booth.snapshot()
    r.tts.speak.assert_not_called()


async def test_missing_scores_and_joining_half_do_not_announce(room):
    await show(room, halftime=True, score_verified=False)
    assert not room.booth.snapshot()
    await show(room, halftime=True)
    room.tts.speak.assert_not_called()


async def test_pregame_reuses_existing_audio_decision(room):
    r = room
    r.game._current_state.status = "pregame"
    r.game._current_state.colts_record = "9-4"
    decision = PregameAudioDecision("standard", "Here we go", False)
    result = await r.booth.pregame(decision)
    assert "Comets" in result.tts_line
    assert result.tts_line == r.booth.snapshot()["text"]
    assert not result.sonos_hype_play
    r.tts.speak.assert_not_called()


async def test_touchdown_wait_and_safe_final(room):
    r = room
    await show(r)
    play = _provider_td()
    play.timestamp = _dt(r.time.wall - 20)
    play.player = "Taylor"
    play.yards = 22
    await r.orch.on_play_event(play)
    await settle(r)
    r.tts.speak.assert_not_called()
    assert not r.booth.snapshot()
    tasks = list(r.orch._viewer_sync_wait_tasks)
    for _ in range(10):
        r.time.advance(1)
        await _record_hulu(r.sync, r.time, r.time.wall - 30)
    await asyncio.gather(*tasks)
    assert r.booth.snapshot()["kind"] == "celebration"
    assert r.tts.speak.await_args.args[0] == r.booth.snapshot()["text"]
    guard = r.tts.speak.await_args.kwargs["admission"]
    assert await guard()
    await show(r, status="final", score_colts=24)
    assert not await guard()
    assert r.booth.snapshot()["kind"] == "postgame"
    assert "24" in r.booth.final_line()
    r.tts.speak.assert_awaited_once()


@pytest.mark.parametrize("points", [14, 17])
async def test_nonwin_report_on_observed_finish_only(room, points):
    r = room
    await show(r, quarter=4)
    r.game._current_state.status = "final"
    await show(r, status="final", score_colts=points, quarter=4)
    r.tts.speak.assert_awaited_once()
    assert await r.tts.speak.await_args.kwargs["admission"]()
    assert r.tts.speak.await_args.args[0] == r.booth.final_line()
    r.hue.set_light.assert_not_called()


async def test_break_report_resumes_once_after_short_gap(room, monkeypatch):
    r = room
    waiting = asyncio.Event()

    async def slow(*args, **kwargs):
        await waiting.wait()
        return "Halftime."

    r.booth.api_key = "mock"
    monkeypatch.setattr(gameday_booth, "compose", slow)
    await show(r)
    await show(r, halftime=True)
    r.time.advance(4)
    waiting.set()
    await settle(r)
    r.tts.speak.assert_not_called()
    for _ in range(4):
        r.time.advance(1)
        await _record_hulu(r.sync, r.time, r.time.wall - 30)
        await settle(r)
    r.tts.speak.assert_awaited_once()
    assert r.booth.snapshot()["text"] == "Halftime."


@pytest.mark.parametrize("points", [14, 17, 21])
async def test_actual_final_callback_with_lights_running(room, points):
    r = room
    await show(r, quarter=4)
    state = r.game._current_state
    state.status = "final"
    state.score_colts = points
    active = asyncio.Event()
    done = asyncio.Event()

    async def lights(*args, **kwargs):
        active.set()
        await done.wait()
        return set()

    r.orch._run_light_steps_serialized = lights
    transition = GameDayStateTransition(
        "in-progress", "final", _dt(r.time.wall - 30), game_id="game-1",
    )
    if points > 17:
        await show(r, status="final", score_colts=points, quarter=4)
    task = asyncio.create_task(r.orch.on_state_transition(transition))
    try:
        await asyncio.wait_for(active.wait(), 1)
        if points <= 17:
            await show(r, status="final", score_colts=points, quarter=4)
        await settle(r)
        r.tts.speak.assert_awaited_once()
        assert r.tts.speak.await_args.args[0] == r.booth.final_line()
        assert await r.tts.speak.await_args.kwargs["admission"]()
    finally:
        done.set()
        await task


async def test_repeat_requires_a_distinct_earlier_released_score(room):
    r = room
    await show(r)
    play = _provider_td()
    play.yards = 7
    play.timestamp = _dt(r.time.wall - 31)
    context = {}
    r.booth.prepare(play, context, play.timestamp)
    r.booth.release(play, context)
    assert "again" not in r.booth.snapshot()["text"]
    play.timestamp = _dt(r.time.wall - 29)
    r.booth.prepare(play, context, play.timestamp)
    assert "again" not in await r.booth.prepare_line(context)
    play.event_id = "other"
    r.booth.prepare(play, context, play.timestamp)
    assert "again" in await r.booth.prepare_line(context)
    play.yards = None
    r.booth.prepare(play, context, play.timestamp)
    assert play.player not in await r.booth.prepare_line(context)


async def test_prepared_coral_never_speaks_across_seek(room, monkeypatch):
    r = room
    await show(r)
    r.booth.api_key = "mock"
    monkeypatch.setattr(gameday_booth, "compose", AsyncMock(return_value="Touchdown Colts!"))
    r.voice.return_value = b"pcm"
    play = _provider_td()
    play.timestamp = _dt(r.time.wall - 20)
    await r.orch.on_play_event(play)
    await settle(r)
    r.voice.assert_awaited_once_with("touchdown", "Touchdown Colts!", "mock")
    r.tts.prepare_pcm.assert_called_once_with("Touchdown Colts!", b"pcm")
    r.tts.speak.assert_not_called()
    tasks = list(r.orch._viewer_sync_wait_tasks)
    r.time.advance(1)
    await _record_hulu(r.sync, r.time, r.time.wall + 2)
    await asyncio.wait_for(asyncio.gather(*tasks), 2)
    r.tts.speak.assert_not_called()
    r.tts.discard_prepared.assert_awaited_once_with(r.tts.prepare_pcm.return_value)


@pytest.mark.parametrize("kind", ["halftime", "postgame", "pregame"])
async def test_report_rechecks_after_synthesis(room, kind):
    r = room
    r.booth.api_key = "mock"
    r.voice.return_value = b"pcm"
    admit = AsyncMock(side_effect=[True, False])
    assert not await r.booth.speak(r.tts, kind, "Game report", 16, admit)
    r.voice.assert_awaited_once_with(kind, "Game report", "mock")
    r.tts.speak.assert_not_called()
    r.tts.discard_prepared.assert_awaited_once()


async def test_voice_timeout_and_cap_use_standard_speech(room):
    r = room
    r.booth.api_key = "mock"

    async def slow(*args):
        await asyncio.Event().wait()

    r.voice.side_effect = slow
    r.booth.voice_calls = 23
    for _ in range(2):
        await r.booth.speak(r.tts, "halftime", "Colts", 16, AsyncMock(return_value=True), timeout=0.01)
    r.voice.assert_awaited_once()
    assert r.tts.speak.await_count == 2
    assert r.tts.speak.await_args.kwargs["prepared_audio"] is None


async def test_immediate_coral_and_marin_routing(room, monkeypatch):
    r = room
    await show(r)
    r.booth.api_key = "mock"
    r.voice.return_value = b"pcm"
    monkeypatch.setattr(gameday_booth, "compose", AsyncMock(return_value="Halftime."))
    play = _provider_td()
    play.timestamp = _dt(r.time.wall - 31)
    await r.orch.on_play_event(play)
    assert r.voice.await_args.args[0] == "touchdown"
    assert r.tts.speak.await_args.kwargs["prepared_audio"] == r.tts.prepare_pcm.return_value
    await show(r, halftime=True)
    assert r.voice.await_args.args[0] == "halftime"
    assert r.tts.speak.await_count == 2
    assert (await get_viewer_sync(_request(r.sync)))["commentary_voice_enabled"] is True


async def test_marin_pregame_real_dispatch_only(room):
    r = room
    r.game._current_state.status = "pregame"
    decision = PregameAudioDecision("standard", "Home game", False)
    report = await r.booth.pregame(decision)
    r.booth.api_key = "mock"
    r.voice.return_value = b"pcm"
    mapper = MusicMapper(r.hue, r.ws, tts_service=r.tts)
    result = await mapper.dispatch_pregame_audio(report, booth=r.booth)
    assert result["tts_fired"]
    r.voice.assert_awaited_once_with("pregame", report.tts_line, "mock")
    guard = r.tts.speak.await_args.kwargs["admission"]
    assert await guard()
    r.game._current_state.status = "in-progress"
    assert not await guard()
    await mapper.dispatch_pregame_audio(decision, booth=r.booth, synthetic=True)
    r.voice.assert_awaited_once()


async def test_deferred_muted_play_skips_voice(room):
    r = room
    await show(r)
    r.booth.api_key = "mock"
    r.booth.calls = 8
    play = _provider_td()
    play.timestamp = _dt(r.time.wall - 20)
    r.orch._compute_target_volume = lambda *args: None
    await r.orch.on_play_event(play)
    await settle(r)
    r.voice.assert_not_called()
    r.tts.speak.assert_not_called()


async def test_no_phantom_dispatch_when_late_speech_is_refused(room):
    r = room
    await show(r)
    r.booth.api_key = "mock"

    async def stale(*args):
        r.time.advance(6)
        return b"pcm"

    r.voice.side_effect = stale
    phases = []
    r.orch._log_timing = lambda phase, *args, **kw: phases.append(phase)
    play = _provider_td()
    play.timestamp = _dt(r.time.wall - 31)
    await r.orch.on_play_event(play)
    assert "trigger" in phases and "speech_dispatch" not in phases
    r.voice.assert_awaited_once()
    r.tts.speak.assert_not_called()
    r.tts.discard_prepared.assert_awaited_once()


async def test_shared_budget_reserved_for_audio(room, monkeypatch):
    r = room
    r.booth.api_key = "mock"
    compose = AsyncMock(return_value="Colts!")
    monkeypatch.setattr(gameday_booth, "compose", compose)
    for _ in range(12):
        await r.booth._line("pregame", {"opponent": "Comets"})
    for _ in range(25):
        await r.booth.prepare_voice(r.tts, "touchdown", "Colts!")
    assert compose.await_count == 8
    assert r.voice.await_count == 16
