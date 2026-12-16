"""Local observations only. No supervisor heartbeat or independent timer."""

import logging
import time
from collections import Counter


class LoopProgress:
    """One periodic loop per instance. Record fixed outcome labels only."""

    def __init__(self, logger: logging.Logger, label: str):
        self.logger = logger
        self.label = label
        self.counts: Counter[str] = Counter()
        self.previous = time.monotonic()

    def record(self, *outcomes: str) -> None:
        """Summarize on completed iterations, including gaps after resume."""
        self.counts.update(outcomes)
        now = time.monotonic()
        elapsed = now - self.previous
        if elapsed < 300:
            return
        self.previous = now
        summary = " ".join(f"{key}={n}" for key, n in sorted(self.counts.items()))
        self.counts.clear()
        try:
            self.logger.info("%s progress over %.0fs: %s", self.label, elapsed, summary)
        except Exception:
            # A broken handler must not change suspend or display decisions.
            pass
