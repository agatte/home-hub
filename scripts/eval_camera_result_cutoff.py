"""Synthetic #402 timing boundary. No camera, files, adapters or worker processes."""
from datetime import datetime, timezone
from threading import Event, Thread

from backend.services.camera_shadow import (
    InMemoryShadowResultSink,
    ShadowCoordinator,
    ShadowFrameMetadata,
)


def late_result(resume):
    entered, release = Event(), Event()

    class Deferred(InMemoryShadowResultSink):
        def prepare(self, result):
            entered.set()
            if not release.wait(5):
                raise TimeoutError
            super().prepare(result)

    sink = Deferred()
    coordinator = ShadowCoordinator([], sink)
    result = coordinator._drop_result(
        ShadowFrameMetadata("fixture", 1, datetime.now(timezone.utc), 1, 1)
    )
    prior = coordinator.generation
    thread = Thread(target=coordinator._emit, args=(result, prior))
    thread.start()
    try:
        assert entered.wait(2)
        coordinator.on_sleeping()
        if resume:
            coordinator.on_resume()
        assert not sink.results
    finally:
        release.set()
        thread.join(5)
        coordinator.stop()
    assert not thread.is_alive() and coordinator.shadow_errors == 0
    return len(sink.results)


if __name__ == "__main__":
    for resume in (False, True):
        print("resume", resume, "late results", late_result(resume))
