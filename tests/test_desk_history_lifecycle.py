"""The service owns the sampler, independent of UI clients."""
import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

from backend import bootstrap
from backend.services import desk_history


async def test_disabled_without_storage_or_bridge(monkeypatch):
    state = SimpleNamespace()
    factory = Mock()
    monkeypatch.setattr(desk_history, "DeskHistory", factory)
    monkeypatch.setattr(bootstrap.settings, "HOME_HUB_DESK_HISTORY_ENABLED", False)
    task = bootstrap._start_desk_history(state)
    assert task is None and state.desk_history is None
    await bootstrap._stop_desk_history(state, task)
    factory.assert_not_called()


async def test_server_only_collector_closes_before_bridge(monkeypatch):
    state = SimpleNamespace()
    started = asyncio.Event()
    closed = asyncio.Event()

    class FakeHistory:
        def __init__(self, context):
            assert context is state

        async def run(self, context):
            assert context is state and context.desk_history is self
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                closed.set()

    monkeypatch.setattr(desk_history, "DeskHistory", FakeHistory)
    monkeypatch.setattr(bootstrap.settings, "HOME_HUB_DESK_HISTORY_ENABLED", True)
    task = bootstrap._start_desk_history(state)
    try:
        await asyncio.wait_for(started.wait(), 2)
        assert not task.done()
    finally:
        await bootstrap._stop_desk_history(state, task)
    assert task.cancelled() and closed.is_set() and state.desk_history is None
