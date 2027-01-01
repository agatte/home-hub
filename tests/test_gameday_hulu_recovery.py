"""Silent Chrome/Hulu replays through the real viewer clock and celebration gate."""
import asyncio
from unittest.mock import AsyncMock

import pytest

from backend.services.gameday_viewer_sync import GameDayViewerSync
from tests.test_celebration_orchestrator import _make_orchestrator, _provider_td
from tests.test_gameday_viewer_sync import FakeTime, _dt, _record_hulu, _trust_chrome_hulu


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario,arrival,visible_at", [
    ("steady", 0, 10),
    ("stutters", 0, 13),
    ("stutters", 6, 13),
    ("missing", 0, 10),
    ("missing", 4, 10),
    ("missing_stall", 0, 14),
    ("missing_jump", 0, None),
    ("paused", 0, 16),
    ("jump", 0, None),
])
async def test_hulu_recovery_gates_the_actual_touchdown(scenario, arrival, visible_at):
    clock = FakeTime()
    sync = GameDayViewerSync(
        clock=clock.clock, monotonic=clock.monotonic, program_time_offset_seconds=29,
    )
    await _trust_chrome_hulu(sync, clock, clock.wall - 30)
    start = clock.wall - 30
    play = _provider_td()
    play.timestamp = _dt(start + 10 - 29)  # Translated target is ten media seconds ahead.
    orch, _, tts, _, game = _make_orchestrator(viewer_sync=sync)
    game.celebration_eligibility.return_value = (True, "active game")
    orch._run_sequence = AsyncMock()
    gap = scenario.startswith("missing")
    media = start
    try:
        for second in range((visible_at or 8) + 1):
            if second:
                clock.advance(1)
                paused = scenario == "paused" and second <= 6
                frozen = scenario in {"stutters", "jump"} and second in {1, 3, 5}
                if (scenario == "jump" and second == 6) or (scenario == "missing_jump" and second == 5):
                    media += 20
                elif not (frozen or paused or (scenario == "missing_stall" and second <= 4)):
                    media += 1
                if gap and second <= 4:
                    # The watchdog wakes deferred plays even without a report.
                    async with sync._condition:
                        sync._condition.notify_all()
                else:
                    await _record_hulu(sync, clock, media, status="Paused" if paused else "Playing")

            if second == arrival:
                await orch.on_play_event(play)
            # Let the condition notification and wait_for continuation run.
            for _ in range(4):
                await asyncio.sleep(0)
            if (gap and second == 4) or (scenario == "stutters" and second == 6):
                assert not sync.snapshot()["authoritative"]
                assert sync.snapshot()["presentation_active"]
            if media < start + 10:
                orch._run_sequence.assert_not_awaited()
                assert sync.release_decision(play.timestamp).defer

        if visible_at is None:
            assert sync.release_decision(play.timestamp).drop
            orch._run_sequence.assert_not_awaited()
        else:
            assert media == start + 10
            orch._run_sequence.assert_awaited_once()
            assert orch._run_sequence.await_args.kwargs["viewer_delayed"]
        tts.speak.assert_not_awaited()
    finally:
        await orch.close()
        await sync.close()
