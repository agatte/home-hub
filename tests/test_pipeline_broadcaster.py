from unittest.mock import AsyncMock, Mock, call

import pytest

from backend.services import pipeline_broadcaster


@pytest.mark.asyncio
async def test_throttle_uses_elapsed_time_across_a_repeated_local_hour(monkeypatch):
    ws = AsyncMock()
    before = {"timestamp": "2026-11-01T01:59:59-04:00"}
    after = {"timestamp": "2026-11-01T01:00:00-05:00"}
    build = Mock(side_effect=[before, after])
    clock = Mock(side_effect=[0.0, 0.99, 1.0])
    monkeypatch.setattr(pipeline_broadcaster, "monotonic", clock)
    broadcaster = pipeline_broadcaster.PipelineBroadcaster(lambda: ws, build)

    await broadcaster.broadcast()
    await broadcaster.broadcast()
    assert broadcaster.history == [before]
    await broadcaster.broadcast()

    assert broadcaster.history == [before, after]
    assert ws.broadcast.await_args_list == [
        call("pipeline_state", before), call("pipeline_state", after),
    ]
