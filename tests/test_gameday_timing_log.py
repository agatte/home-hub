"""Silent checks of timing evidence at the Game Day dispatch boundaries."""
import asyncio
import json
import logging
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.gameday_viewer_sync import GameDayViewerSync, ViewerReleaseResult
from tests.test_celebration_orchestrator import _make_orchestrator, _provider_td, _viewer_sync
from tests.test_gameday_viewer_sync import FakeTime, _dt, _record_hulu, _trust_chrome_hulu


def _timing(caplog):
    return [
        json.loads(record.message.removeprefix("gameday_timing "))
        for record in caplog.records if record.message.startswith("gameday_timing ")
    ]


def _room(caplog, sync):
    caplog.set_level(logging.INFO, logger="home_hub.celebration")
    orch, hue, tts, _, game = _make_orchestrator(viewer_sync=sync)
    game.celebration_eligibility.return_value = (True, "ok")
    orch._compute_target_volume = MagicMock(return_value=20)
    orch._render_tts_text = AsyncMock(return_value="private speech")
    return orch, hue, tts


@pytest.mark.asyncio
async def test_wait_tracks_provider_batch_target_and_first_dispatch_only(caplog):
    clock = FakeTime()
    sync = GameDayViewerSync(
        clock=clock.clock, monotonic=clock.monotonic, program_time_offset_seconds=29,
    )
    media = clock.wall - 30
    await _trust_chrome_hulu(sync, clock, media)
    orch, hue, tts = _room(caplog, sync)
    play = _provider_td()
    play.timestamp = _dt(media - 28)
    play.viewer_anchor = play.timestamp + timedelta(seconds=2)
    play.description = "private description"
    sync._viewer_state = {"opponent": "private frame"}
    await orch.on_play_event(play)
    pending = list(orch._viewer_sync_wait_tasks)
    await asyncio.sleep(0)
    assert len(pending) == 1
    assert not hue.set_light.called and not tts.speak.called
    clock.advance(1)
    await _record_hulu(sync, clock, media + 3)
    await asyncio.gather(*pending)
    rows = _timing(caplog)
    assert [r["phase"] for r in rows[:3]] == ["received", "wait_finished", "trigger"]
    assert sorted(r["phase"] for r in rows[3:]) == ["light_dispatch", "speech_dispatch"]
    assert hue.set_light.await_count > 1 and tts.speak.await_count == 1
    assert rows[0]["provider_ts"] == media - 28
    assert rows[0]["anchor_ts"] == media - 26
    assert rows[0]["translated_target_ts"] == media + 3
    assert rows[0]["media_ts"] == media + 2
    assert rows[0]["sample_age_s"] == 0 and rows[0]["lag_s"] == 30
    assert rows[0]["reason"] == "normal"
    assert rows[1]["outcome"] == "visible" and rows[1]["media_ts"] == media + 3
    assert all(row["event_ts"] == play.timestamp.timestamp() for row in rows)
    assert all(isinstance(row["at_ts"], float) for row in rows)
    assert "private" not in json.dumps(rows)


@pytest.mark.asyncio
async def test_seek_has_no_trigger_or_dispatch(caplog):
    sync = _viewer_sync(ViewerReleaseResult.SKIPPED_BY_SEEK)
    sync.snapshot.return_value = {"reason": "forward_seek", "authoritative": False}
    orch, hue, tts = _room(caplog, sync)
    await orch.on_play_event(_provider_td())
    await asyncio.gather(*orch._viewer_sync_wait_tasks)
    rows = _timing(caplog)
    assert [r["phase"] for r in rows] == ["received", "wait_finished"]
    assert rows[-1]["outcome"] == "skipped_by_seek"
    assert rows[-1]["authoritative"] is False and rows[-1]["media_ts"] is None
    assert not hue.set_light.called and not tts.speak.called


@pytest.mark.asyncio
async def test_diagnostic_failure_cannot_change_dispatch_or_invent_speech(caplog):
    sync = _viewer_sync(ViewerReleaseResult.VISIBLE)
    sync.snapshot.side_effect = RuntimeError("private failure")
    orch, hue, tts = _room(caplog, sync)
    orch._compute_target_volume.return_value = None
    await orch.on_play_event(_provider_td())
    await asyncio.gather(*orch._viewer_sync_wait_tasks)
    assert hue.set_light.called and not tts.speak.called
    assert [r["phase"] for r in _timing(caplog)] == ["trigger", "light_dispatch"]
    assert "private failure" not in caplog.text
