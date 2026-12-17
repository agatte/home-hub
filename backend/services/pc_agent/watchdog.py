"""Same-thread retry progress and content-free hang diagnostics."""

import threading
import time
from collections.abc import Callable
from typing import Optional

_BACKOFF_HEARTBEAT_INTERVAL = 10.0


def stage(label: str) -> None:
    """Mark a fixed code location without advancing the watchdog clock."""
    setattr(threading.current_thread(), "watchdog_stage", (label, time.monotonic()))


def wait_for_backoff(
    stop_event: threading.Event,
    duration: float,
    heartbeat: Optional[Callable[[], None]],
) -> bool:
    """Wait out network backoff while reporting only intentional progress.

    Long retry sleeps are sliced when supervised so they cannot look like a
    hung agent. Capture, color computation, and HTTP calls remain outside this
    helper; if any of those block, no heartbeat is emitted and the supervisor
    can still detect the hang. Standalone agents retain the original one-shot
    interruptible wait.
    """
    if heartbeat is None:
        return stop_event.wait(duration)

    stage("retry")
    heartbeat()
    remaining = duration
    while remaining > 0:
        wait_slice = min(remaining, _BACKOFF_HEARTBEAT_INTERVAL)
        if stop_event.wait(wait_slice):
            return True
        remaining -= wait_slice
        if remaining > 0:
            heartbeat()
    return False
