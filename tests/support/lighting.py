"""Shared lighting authority race fixtures."""
import asyncio
from contextlib import asynccontextmanager


@asynccontextmanager
async def independent_blocker(boundary):
    """Queue producers from a task that never inherits the lock owner's context."""
    entered, release = asyncio.Event(), asyncio.Event()

    async def block():
        async with boundary.serialized():
            entered.set()
            await release.wait()

    task = asyncio.create_task(block())
    await entered.wait()
    try:
        yield
    finally:
        release.set()
        await task
