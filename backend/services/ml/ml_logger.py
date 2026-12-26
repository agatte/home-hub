"""ML decision logger — records every mode decision with reasoning.

Every mode switch (ML, rule engine, time-based, or manual) gets a
decision log entry explaining why. This provides explainability,
enables shadow-mode accuracy evaluation, and feeds the metrics
dashboard.

Each log call is fire-and-forget: errors are logged but never
re-raised so ML logging never disrupts the automation loop.
"""

import asyncio
import logging
from collections import Counter, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from sqlalchemy import Integer, Text, delete, func, select, tuple_, type_coerce, update

from backend.database import async_session
from backend.models import ActivityEvent, MLDecision, MLMetric
from backend.services.ml.confidence_fusion import MODE_ACCURACY_SOURCES
from backend.services.ml.feature_builder import PREDICTABLE_MODES

logger = logging.getLogger("home_hub.ml")


_FUSION_PAGE_SIZE = 512
_COMPARISON_SOURCES = ("rule_engine", "process")


def _count_fusion_batch(rows, totals, correct, *, compare: bool) -> None:
    """Count the same trusted votes for both reports, including legacy rows."""
    sources = _COMPARISON_SOURCES if compare else MODE_ACCURACY_SOURCES
    for row in rows:
        actual, factors = row[:2]
        if compare:
            predicted = row[2]
            totals["fusion"] += 1
            if predicted == actual:
                correct["fusion"] += 1

        if not isinstance(factors, dict):
            continue
        details = factors.get("signal_details") or {}
        # Tuning skips malformed details. Comparison still surfaces a bad read.
        if not compare and not isinstance(details, dict):
            continue
        for source in sources:
            signal = details.get(source)
            if not isinstance(signal, dict):
                continue
            status = signal.get("vote_status")
            if status is not None:
                if status not in ("agrees", "disagrees"):
                    continue
            elif signal.get("stale") or signal.get("untrusted"):
                continue
            mode = signal.get("mode")
            if not mode:
                continue
            totals[source] += 1
            if mode == actual:
                correct[source] += 1


async def _fusion_counts(
    cutoff: datetime, *, compare: bool,
) -> tuple[Counter[str], Counter[str]]:
    """Read short SQLite pages, discarding any scan that spans a commit."""
    columns = [MLDecision.actual_mode, MLDecision.factors]
    if compare:
        columns.append(MLDecision.predicted_mode)
    query = select(*columns).where(
        MLDecision.decision_source == "fusion",
        MLDecision.actual_mode.isnot(None),
        MLDecision.quarantined.is_(False),
    )
    # Preserve the exact stored timestamp, including legacy text without
    # fractional seconds. A datetime round-trip can skip ties on the next page.
    stamp = type_coerce(MLDecision.timestamp, Text)
    key = tuple_(stamp, MLDecision.id)
    pages = (
        query.add_columns(stamp, MLDecision.id)
        .order_by(stamp, MLDecision.id)
        .limit(_FUSION_PAGE_SIZE)
    )

    async with async_session() as session:
        conn = await session.connection()
        driver = (await conn.get_raw_connection()).driver_connection

        async def version():
            # data_version sees commits on other connections. total_changes
            # also covers sessions sharing one in-memory SQLite connection.
            return (await conn.exec_driver_sql(
                "SELECT data_version, total_changes() FROM pragma_data_version"
            )).one()

        # Retry once, then use one statement for a coherent snapshot under
        # continuous writes. Core execute buffers raw rows in aiosqlite before
        # we decode JSON in small batches, so decoding holds no open cursor.
        for can_page in (True, True, False):
            totals, correct = Counter(), Counter()
            initial = await version() if can_page else None
            # A rollback of writes already pending on a shared connection
            # changes neither counter. Read those rows in one statement.
            paged = can_page and not driver.in_transaction
            statement = pages if paged else query
            after = None
            while True:
                # Retaining the cutoff alongside the seek can rescan old pages.
                start = MLDecision.timestamp >= cutoff if after is None else key > after
                with await conn.execute(statement.where(start)) as result:
                    if after is not None and await version() != initial:
                        break
                    count = 0
                    for batch in result.partitions(64):
                        _count_fusion_batch(batch, totals, correct, compare=compare)
                        count += len(batch)
                        if paged:
                            after = batch[-1][-2:]
                        await asyncio.sleep(0)
                    if not paged or count < _FUSION_PAGE_SIZE:
                        return totals, correct


class MLDecisionLogger:
    """Logs ML decisions to the database and broadcasts via WebSocket."""

    # Retroactive backfill is capped so system-start, overnight, or
    # long-idle gaps can't be mislabeled with stale mode state.
    _BACKFILL_MAX_HOURS = 2

    def __init__(self, ws_manager: Any) -> None:
        self._ws_manager = ws_manager
        # Tracks the session state for windowed actual_mode backfill.
        # Populated by on_mode_change; prior mode + its start time.
        self._last_mode: Optional[str] = None
        self._last_transition_at: Optional[datetime] = None
        # Only committed shadow forecasts observed by this logger before
        # its first callback. Bound memory even if Idle lasts for days.
        self._startup_shadow_ids: deque[int] = deque(maxlen=512)
        self._forecast_exit_reader: Optional[Callable[[], Optional[tuple[datetime, datetime, str]]]] = None
        # SourceTrust registry — injected in bootstrap. When a decision's
        # source is untrusted at log time, the row is stamped quarantined so
        # it stays for forensics but drops out of training. None → fail-open
        # (every row trusted), so tests + minimal wiring keep logging.
        self._source_trust: Any = None

    def set_forecast_exit_reader(
        self, reader: Callable[[], Optional[tuple[datetime, datetime, str]]],
    ) -> None:
        """Bind the engine's direct Idle edge independently of callback order."""
        self._forecast_exit_reader = reader

    def set_source_trust_registry(self, registry: Any) -> None:
        """Inject the SourceTrust registry (called from bootstrap)."""
        self._source_trust = registry

    async def log_decision(
        self,
        predicted_mode: str,
        confidence: Optional[float],
        decision_source: str,
        factors: Optional[dict] = None,
        *,
        applied: bool = False,
        broadcast: bool = True,
    ) -> Optional[int]:
        """Record a mode decision and optionally broadcast via WebSocket.

        Args:
            predicted_mode: The mode that was predicted or chosen.
            confidence: Confidence score (0.0-1.0), or None for manual/time.
            decision_source: One of "ml", "rule", "time", "manual", "fusion".
            factors: Reasoning chain (JSON-serializable dict).
            applied: Whether the prediction was actually acted on.
            broadcast: Whether to emit the ml_decision WebSocket event.
                Set False for high-frequency shadow writes (fusion computes
                every 60s) to avoid flooding the pipeline view.

        Returns:
            The decision row ID, or None on failure.
        """
        # SQLAlchemy's default runs at flush, which can cross several
        # transitions. Bind a forecast to the interval that produced it.
        forecast_at = datetime.now(timezone.utc) if decision_source == "ml" else None
        # Quarantine gate: if the originating source is currently untrusted
        # (SourceTrust verdict), stamp the row so it stays for forensics but
        # is excluded from every learner's training set. Fail-open — an
        # untracked source, or no registry wired, leaves the row trusted.
        quarantined = False
        if self._source_trust is not None:
            try:
                verdict = self._source_trust.verdict(decision_source)
                if not verdict.get("trusted", True):
                    quarantined = True
                    reason = verdict.get("reason", "untrusted")
                    if factors is None:
                        factors = {}
                    factors = {**factors, "quarantine_reason": reason}
            except Exception:  # never let the gate break logging
                logger.debug("source-trust verdict failed; logging untagged", exc_info=True)

        try:
            async with async_session() as session:
                decision = MLDecision(
                    predicted_mode=predicted_mode,
                    confidence=confidence,
                    decision_source=decision_source,
                    factors=factors,
                    applied=applied,
                    quarantined=quarantined,
                )
                if forecast_at is not None:
                    decision.timestamp = forecast_at
                session.add(decision)
                await session.commit()
                if (
                    self._last_mode is None and decision_source == "ml"
                    and not applied and not quarantined and isinstance(factors, dict)
                    and factors.get("idle_shadow") is True
                ):
                    self._startup_shadow_ids.append(decision.id)

                if broadcast:
                    await self._ws_manager.broadcast(
                        "ml_decision",
                        {
                            "id": decision.id,
                            "predicted_mode": predicted_mode,
                            "confidence": confidence,
                            "decision_source": decision_source,
                            "applied": applied,
                        },
                    )
                return decision.id
        except Exception as exc:
            logger.error("Failed to log ML decision: %s", exc, exc_info=True)
            return None

    async def backfill_actual(self, actual_mode: str) -> None:
        """Fill in actual_mode on the most recent decision that lacks one.

        Kept for backwards compatibility. New callers should prefer
        ``backfill_actual_range`` which tags every shadow row in the
        session window, not just the last one.
        """
        try:
            async with async_session() as session:
                result = await session.execute(
                    select(MLDecision)
                    .where(MLDecision.actual_mode.is_(None))
                    .order_by(MLDecision.timestamp.desc())
                    .limit(1)
                )
                decision = result.scalar_one_or_none()
                if decision:
                    decision.actual_mode = actual_mode
                    await session.commit()
        except Exception as exc:
            logger.error("Failed to backfill actual mode: %s", exc, exc_info=True)

    async def backfill_actual_range(
        self, actual_mode: str, since: Optional[datetime],
        *, exclude_sources: Optional[tuple[str, ...]] = None,
    ) -> int:
        """Tag every decision row in [since, now] that lacks actual_mode.

        Fusion shadow-logs once per 60s, so single-row backfill would
        leave 99%+ of rows without ground truth. This bulk UPDATE tags
        every row in the just-ended session window with the mode that
        was actually active during it.

        The window is capped at ``_BACKFILL_MAX_HOURS`` so system-start,
        overnight sleeps, or long-idle gaps can't be mislabeled — rows
        older than the cap stay NULL and correctly drop out of
        ``compute_accuracy_by_source``.

        ``exclude_sources`` skips rows from listed ``decision_source``
        values — used by ``on_mode_change`` to hand off predictor rows
        (``decision_source='ml'``) to ``backfill_predictor_actual_range``,
        which tags them with the *entering* mode rather than the
        *leaving* mode.

        Returns the number of rows updated (0 on error or empty window).
        """
        try:
            now = datetime.now(timezone.utc)
            cap_cutoff = now - timedelta(hours=self._BACKFILL_MAX_HOURS)
            effective_since = max(since, cap_cutoff) if since else cap_cutoff

            async with async_session() as session:
                stmt = (
                    update(MLDecision)
                    .where(
                        MLDecision.actual_mode.is_(None),
                        MLDecision.timestamp >= effective_since,
                    )
                )
                if exclude_sources:
                    stmt = stmt.where(
                        MLDecision.decision_source.notin_(exclude_sources)
                    )
                result = await session.execute(
                    stmt.values(actual_mode=actual_mode)
                )
                await session.commit()
                return result.rowcount or 0
        except Exception as exc:
            logger.error(
                "Failed to backfill actual mode range: %s", exc, exc_info=True,
            )
            return 0

    async def backfill_predictor_actual_range(
        self, new_mode: str, since: Optional[datetime], *,
        until: Optional[datetime] = None, startup_ids: Optional[tuple[int, ...]] = None,
    ) -> int:
        """Tag predictor rows in [since, until) with the mode being entered.

        The behavioral predictor is gated to log only when the engine's
        current mode is ``idle`` (see ``automation_engine.py:~2124``).
        Each row's ``predicted_mode`` is a forecast of "the next non-idle
        mode that will activate". The semantically meaningful truth tag
        is therefore the ``new_mode`` being entered, not the ``idle``
        mode being left — which is what ``backfill_actual_range`` would
        have written. Caller (``on_mode_change``) gates this on a real
        idle → predictable-mode transition.

        Cap the window to ``_BACKFILL_MAX_HOURS`` to match the standard
        backfill — rows older than the cap stay NULL.

        Returns the number of rows updated (0 on error or empty window).
        """
        try:
            now = until or datetime.now(timezone.utc)
            cap_cutoff = now - timedelta(hours=self._BACKFILL_MAX_HOURS)
            effective_since = max(since, cap_cutoff) if since else cap_cutoff

            statement = update(MLDecision).where(
                MLDecision.decision_source == "ml",
                MLDecision.actual_mode.is_(None),
                MLDecision.timestamp >= effective_since,
                MLDecision.timestamp < now,
            )
            if startup_ids is not None:
                statement = statement.where(MLDecision.id.in_(startup_ids))
            async with async_session() as session:
                result = await session.execute(statement.values(actual_mode=new_mode))
                await session.commit()
                return result.rowcount or 0
        except Exception as exc:
            logger.error(
                "Failed to backfill predictor actual mode range: %s",
                exc, exc_info=True,
            )
            return 0

    async def on_mode_change(self, new_mode: str) -> None:
        """Mode-change callback — backfills the just-ended session window.

        Tags every decision row written between the previous transition
        (or a 2h cap, whichever is smaller) and now. Two passes:

        1. **Standard backfill** for non-predictor rows — tags with
           ``self._last_mode`` (the mode that was active during the
           window). Used by process / camera / fusion / audio_ml /
           rule_engine lanes.

        2. **Predictor backfill** for ``decision_source='ml'`` rows on
           idle → predictable-mode transitions — tags with ``new_mode``
           (the entering mode). The predictor logs only during idle,
           so its rows are forecasts of "what mode comes next"; the
           truth is the new mode being entered, not the idle mode being
           left. Skipped on transitions to non-predictable modes
           (sleeping, retired modes) so predictor rows stay NULL rather
           than getting a meaningless tag.

        Before the first callback only this session's explicit Idle
        shadow forecasts can qualify. Never infer a previous mode for
        ordinary lanes or include forecasts from an earlier process.
        """
        now = datetime.now(timezone.utc)
        previous, since = self._last_mode, self._last_transition_at
        edge = self._forecast_exit_reader() if self._forecast_exit_reader else None
        startup_ids = tuple(self._startup_shadow_ids)
        self._startup_shadow_ids.clear()
        self._last_mode = new_mode
        self._last_transition_at = now
        # A physical Desk release can enter Idle without notifying listeners.
        # Never stamp the pre-release activity across the intervening Idle.
        missed_idle = (
            previous not in (None, "idle") and since is not None
            and edge is not None and edge[2] == new_mode
            and since <= edge[0] < edge[1] <= now
        )
        if previous is not None and not missed_idle:
            await self.backfill_actual_range(previous, since, exclude_sources=("ml",))
        if new_mode in PREDICTABLE_MODES:
            if self._forecast_exit_reader is not None:
                if edge is None or edge[2] != new_mode:
                    return
                since, now, _ = edge
            if previous == "idle" or missed_idle:
                await self.backfill_predictor_actual_range(new_mode, since, until=now)
            elif previous is None and startup_ids and edge is not None:
                await self.backfill_predictor_actual_range(
                    new_mode, since, until=now, startup_ids=startup_ids,
                )

    async def get_recent(self, limit: int = 10) -> list[dict]:
        """Return recent decisions for the API."""
        try:
            async with async_session() as session:
                result = await session.execute(
                    select(MLDecision)
                    .order_by(MLDecision.timestamp.desc())
                    .limit(limit)
                )
                rows = result.scalars().all()
                return [
                    {
                        "id": r.id,
                        "timestamp": r.timestamp.isoformat() if r.timestamp else None,
                        "predicted_mode": r.predicted_mode,
                        "actual_mode": r.actual_mode,
                        "applied": r.applied,
                        "confidence": r.confidence,
                        "decision_source": r.decision_source,
                        "factors": r.factors,
                    }
                    for r in rows
                ]
        except Exception as exc:
            logger.error("Failed to fetch recent decisions: %s", exc, exc_info=True)
            return []

    async def compute_accuracy(self, days: int = 7) -> dict:
        """Compute prediction accuracy over a time window.

        Only considers rows where ``applied=True`` and both predicted_mode
        and actual_mode are filled in.

        Returns:
            Dict with ``total``, ``correct``, ``accuracy`` keys.
        """
        try:
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            async with async_session() as session:
                result = await session.execute(
                    select(
                        func.count().label("total"),
                        func.sum(
                            (MLDecision.predicted_mode == MLDecision.actual_mode).cast(
                                Integer
                            )
                        ).label("correct"),
                    )
                    .where(
                        MLDecision.applied.is_(True),
                        MLDecision.actual_mode.isnot(None),
                        MLDecision.quarantined.is_(False),
                        MLDecision.timestamp >= cutoff,
                    )
                )
                row = result.one()
                total = row.total or 0
                correct = row.correct or 0
                return {
                    "total": total,
                    "correct": correct,
                    "accuracy": correct / total if total > 0 else None,
                    "window_days": days,
                }
        except Exception as exc:
            logger.error("Failed to compute accuracy: %s", exc, exc_info=True)
            return {"total": 0, "correct": 0, "accuracy": None, "window_days": days}

    async def compute_per_source_metrics(
        self, days: int = 14,
    ) -> dict[str, dict[str, Any]]:
        """Per-signal accuracy + sample counts for fusion weight learning
        and the analytics dashboard.

        Walks ``ml_decisions`` rows where ``decision_source='fusion'`` and
        ``factors`` contains a ``signal_details`` dict (added by the
        automation engine at each fusion log site). Compare fresh, trusted
        mode votes against HomeHub's mode for that window. This measures
        agreement, not independent ground truth. Never grade physical presence
        against an activity label, even on historical rows.

        Returns ``{src: {"accuracy": float, "samples": int, "correct": int}}``
        — the richer shape needed for the ml_metrics dashboard. Sources with
        zero usable samples are omitted; the fusion weight method falls back
        to DEFAULT_WEIGHTS for anything missing.
        """
        try:
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            totals, correct = await _fusion_counts(cutoff, compare=False)

            return {
                src: {
                    "accuracy": correct.get(src, 0) / totals[src],
                    "samples": totals[src],
                    "correct": correct.get(src, 0),
                }
                for src in totals
                if totals[src] > 0
            }
        except Exception as exc:
            logger.error(
                "Failed to compute per-source metrics: %s", exc,
                exc_info=True,
            )
            return {}

    async def compute_accuracy_by_source(
        self, days: int = 14,
    ) -> dict[str, float]:
        """Flat ``{source: accuracy}`` view of per-source metrics.

        Thin wrapper over :meth:`compute_per_source_metrics` for callers
        that only need the accuracy values — primarily
        ``ConfidenceFusion.update_weights_from_accuracy``.
        """
        rich = await self.compute_per_source_metrics(days=days)
        return {src: r["accuracy"] for src, r in rich.items()}

    async def persist_accuracy_metrics(
        self,
        metrics: dict[str, dict[str, Any]],
        window_days: int = 14,
    ) -> int:
        """Persist per-source accuracy rows to ``ml_metrics``.

        Idempotent for a given UTC date: deletes today's existing rows
        for the same metric names before inserting, so repeated cron
        runs (or manual triggers later in the same day) leave one final
        row per source per day instead of accumulating duplicates.

        Args:
            metrics: Output of ``compute_per_source_metrics`` —
                ``{source: {"accuracy": float, "samples": int, "correct": int}}``.
            window_days: Window the accuracy was computed over; stamped
                into ``extra`` for downstream context.

        Returns:
            Number of rows written. ``0`` if the input is empty or on
            DB error.
        """
        metrics = {src: row for src, row in metrics.items() if src in MODE_ACCURACY_SOURCES}
        if not metrics:
            return 0
        today = datetime.now(timezone.utc).date()
        metric_names = [f"accuracy_{src}" for src in metrics]
        try:
            async with async_session() as session:
                await session.execute(
                    delete(MLMetric).where(
                        MLMetric.date == today,
                        MLMetric.metric_name.in_(metric_names),
                    )
                )
                for src, r in metrics.items():
                    session.add(MLMetric(
                        date=today,
                        metric_name=f"accuracy_{src}",
                        value=float(r["accuracy"]),
                        extra={
                            "samples": int(r["samples"]),
                            "correct": int(r["correct"]),
                            "window_days": int(window_days),
                        },
                    ))
                await session.commit()
            return len(metrics)
        except Exception as exc:
            logger.error(
                "Failed to persist accuracy metrics: %s", exc,
                exc_info=True,
            )
            return 0

    async def compute_prediction_diversity(
        self, days: int = 7, min_samples: int = 50,
        max_top_share: float = 0.95,
    ) -> dict[str, Any]:
        """Distribution of recent behavioral-predictor outputs.

        Gates `/predictor/promote` against single-class collapse. Origin
        incident (2026-04-27): 898/898 shadow predictions collapsed to one
        class with 0.64% real accuracy vs the 28.3% no-skill floor. Without
        a diversity gate, promotion would have driven autopilot from a
        broken model.

        Returns a dict with ``diverse`` (bool) plus diagnostics. A retrain
        that produces diverse outputs flips ``diverse`` to True automatically
        once ``min_samples`` rows have accumulated.
        """
        try:
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            async with async_session() as session:
                result = await session.execute(
                    select(MLDecision.predicted_mode, func.count().label("n"))
                    .where(
                        MLDecision.decision_source == "ml",
                        MLDecision.quarantined.is_(False),
                        MLDecision.timestamp >= cutoff,
                    )
                    .group_by(MLDecision.predicted_mode)
                )
                rows = result.all()
        except Exception as exc:
            logger.error(
                "Failed to compute prediction diversity: %s", exc, exc_info=True,
            )
            return {
                "diverse": False, "reason": "query_failed", "total": 0,
                "unique_modes": 0, "window_days": days,
            }

        total = sum(int(r.n) for r in rows)
        unique_modes = len(rows)
        mode_counts = {r.predicted_mode: int(r.n) for r in rows}
        top_share = max(mode_counts.values()) / total if total else 0.0

        base = {
            "total": total,
            "unique_modes": unique_modes,
            "mode_counts": mode_counts,
            "top_mode_share": round(top_share, 4),
            "window_days": days,
            "min_samples": min_samples,
            "max_top_share": max_top_share,
        }

        if total == 0:
            return {**base, "diverse": False, "reason": "no_predictions"}
        if total < min_samples:
            return {**base, "diverse": False, "reason": "insufficient_samples"}
        if unique_modes < 2:
            return {**base, "diverse": False, "reason": "single_class"}
        if top_share >= max_top_share:
            return {**base, "diverse": False, "reason": "near_single_class"}
        return {**base, "diverse": True, "reason": "ok"}

    async def compare_strategies(self, days: int = 14) -> dict:
        """A/B comparison of fusion vs rule-engine-only vs process-priority.

        All three strategies are evaluated on the same row set: fusion
        decisions with backfilled ``actual_mode``. For each row, we
        read the per-signal votes from ``factors.signal_details`` and
        compare each signal's mode vote to the eventual ``actual_mode``.
        Stale or missing signals are skipped for that row only.

        Returns a dict keyed by strategy with ``total``, ``correct``,
        and ``accuracy`` fields.
        """
        try:
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            totals, correct = await _fusion_counts(cutoff, compare=True)

            return {
                strat: {
                    "total": totals[strat],
                    "correct": correct[strat],
                    "accuracy": (
                        correct[strat] / totals[strat]
                        if totals[strat] > 0 else None
                    ),
                }
                for strat in ("fusion", *_COMPARISON_SOURCES)
            }
        except Exception as exc:
            logger.error(
                "Failed to compare strategies: %s", exc, exc_info=True,
            )
            raise

    async def compute_override_rate(
        self, days: int = 7, window_minutes: int = 5,
    ) -> dict:
        """Count user overrides vs cold manual switches.

        An *override* is a ``source='manual'`` activity event whose mode
        differs from the nearest preceding event (any source) within
        ``window_minutes``. A *cold switch* is any other manual event —
        either no prior event in the window, or the prior event already
        agreed with the user's choice.

        Phase 3's autonomy gate is <2 overrides/day sustained 30 days
        (docs/CONFIDENCE_FUSION.md). This is the primary tracking metric.
        """
        try:
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            window = timedelta(minutes=window_minutes)

            async with async_session() as session:
                result = await session.execute(
                    select(
                        ActivityEvent.timestamp,
                        ActivityEvent.mode,
                        ActivityEvent.source,
                    )
                    .where(ActivityEvent.timestamp >= cutoff)
                    .order_by(ActivityEvent.timestamp.asc())
                )
                rows = result.all()

            overrides = 0
            cold = 0
            total_manual = 0
            # Two-pointer walk: for each manual row, look back for the
            # nearest prior event still within the window.
            for i, row in enumerate(rows):
                if row.source != "manual":
                    continue
                total_manual += 1
                # SQLite returns naive datetimes; normalize.
                row_ts = row.timestamp
                if row_ts.tzinfo is None:
                    row_ts = row_ts.replace(tzinfo=timezone.utc)

                prior_mode = None
                for j in range(i - 1, -1, -1):
                    prior = rows[j]
                    prior_ts = prior.timestamp
                    if prior_ts.tzinfo is None:
                        prior_ts = prior_ts.replace(tzinfo=timezone.utc)
                    if row_ts - prior_ts > window:
                        break
                    prior_mode = prior.mode
                    break

                if prior_mode is not None and prior_mode != row.mode:
                    overrides += 1
                else:
                    cold += 1

            return {
                "total_manual": total_manual,
                "overrides": overrides,
                "cold_switches": cold,
                "overrides_per_day": overrides / days if days > 0 else 0,
                "window_minutes": window_minutes,
                "window_days": days,
            }
        except Exception as exc:
            logger.error(
                "Failed to compute override rate: %s", exc, exc_info=True,
            )
            raise
