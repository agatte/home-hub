"""Reservations must survive overlapping calls and uncertain handler outcomes."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.models import RemediationLog
from backend.services import remediation_service as remediation


@pytest.fixture
def service(monkeypatch, db_engine):
    monkeypatch.setattr(remediation, "_ledger_lock", asyncio.Lock())
    sessions = async_sessionmaker(db_engine)
    monkeypatch.setattr(remediation, "async_session", sessions)

    def create(limit=1):
        svc = remediation.RemediationService(
            SimpleNamespace(state=SimpleNamespace(notifier=None)),
            enabled=True, autonomous=True, max_auto_per_day=limit, action_cooldown_seconds=1800,
        )
        svc._dispatch = AsyncMock(return_value=(True, "simulated"))
        return svc

    return create


@pytest.mark.parametrize("limit,second,why", [
    (1, "set_source_trust", "ceiling"),
    (2, "recover_camera", "cooldown"),
])
async def test_second_caller_cannot_spend_an_in_flight_slot(service, limit, second, why):
    first, other = service(limit), service(limit)
    entered, release = asyncio.Event(), asyncio.Event()

    async def pause(*args, **kwargs):
        entered.set()
        await release.wait()
        return True, "simulated"

    first._dispatch.side_effect = pause
    task = asyncio.create_task(first.execute_or_propose("recover_camera"))
    try:
        await asyncio.wait_for(entered.wait(), timeout=3)
        denied = await asyncio.wait_for(other.execute_or_propose(second), timeout=3)
        assert denied["result"] == "skipped"
        assert why in denied["detail"]
        other._dispatch.assert_not_awaited()
        status = await other.status()
        assert status["auto_executed_last_24h"] == 0
        assert status["auto_attempted_last_24h"] == 1
    finally:
        release.set()
        done = await task
    assert done["result"] == "executed"
    status = await other.status()
    assert status["auto_executed_last_24h"] == status["auto_attempted_last_24h"] == 1
    assert {row["id"] for row in status["recent"]} == {done["log_id"], denied["log_id"]}


@pytest.mark.parametrize("failed_sql", ["max(", "insert into remediation_log"])
async def test_limits_or_reservation_unavailable_blocks_dispatch(service, db_engine, failed_sql):
    svc = service()
    failed = []

    @event.listens_for(db_engine.sync_engine, "before_cursor_execute")
    def fail_once(conn, cursor, statement, parameters, context, executemany):
        if failed_sql in statement.lower() and not failed:
            failed.append(True)
            raise RuntimeError("simulated ledger failure")

    result = await svc.execute_or_propose("recover_camera")
    assert failed
    assert result["result"] == "skipped"
    svc._dispatch.assert_not_awaited()


@pytest.mark.parametrize("failure", [RuntimeError("handler"), asyncio.CancelledError()])
async def test_uncertain_effects_cannot_be_retried_after_restart(service, failure):
    svc = service()
    svc._dispatch.side_effect = failure
    if isinstance(failure, asyncio.CancelledError):
        with pytest.raises(asyncio.CancelledError):
            await svc.execute_or_propose("recover_camera")
    else:
        result = await svc.execute_or_propose("recover_camera")
        assert result["result"] == "error"

    async with remediation.async_session() as session:
        row = (await session.execute(select(RemediationLog))).scalar_one()
        assert row.result == ("error" if isinstance(failure, RuntimeError) else "pending")
    restarted = service()
    denied = await restarted.execute_or_propose("recover_camera")
    assert denied["result"] == "skipped"
    restarted._dispatch.assert_not_awaited()


async def test_simultaneous_different_actions_use_only_one_slot(service):
    handlers = [service(), service()]
    responses = await asyncio.gather(
        handlers[0].execute_or_propose("recover_camera"),
        handlers[1].execute_or_propose("set_source_trust"),
    )
    assert sorted(response["result"] for response in responses) == ["executed", "skipped"]
    assert sum(svc._dispatch.await_count for svc in handlers) == 1


async def test_status_cannot_rollback_a_flushed_reservation(service, monkeypatch):
    first, second = service(), service()
    flushed, finish = asyncio.Event(), asyncio.Event()
    commit = AsyncSession.commit
    sessions = remediation.async_session

    async def pause(session):
        flushed.set()
        await finish.wait()
        await commit(session)

    def tracked_session():
        assert not flushed.is_set() or finish.is_set(), "read opened during reservation"
        return sessions()

    monkeypatch.setattr(AsyncSession, "commit", pause)
    monkeypatch.setattr(remediation, "async_session", tracked_session)
    writing = asyncio.create_task(first.execute_or_propose("recover_camera"))
    await asyncio.wait_for(flushed.wait(), timeout=3)
    reading = asyncio.create_task(second.status())
    try:
        await asyncio.sleep(0)
        assert not reading.done()
    finally:
        finish.set()
        result, report = await asyncio.gather(writing, reading)
    assert result["result"] == "executed"
    assert report["auto_attempted_last_24h"] == 1
    assert len(report["recent"]) == 1
    assert (await second.execute_or_propose("set_source_trust"))["result"] == "skipped"
    second._dispatch.assert_not_awaited()


async def test_unavailable_history_is_distinct_from_empty(service, db_engine):
    svc = service()
    assert (await svc.status())["recent"] == []

    @event.listens_for(db_engine.sync_engine, "before_cursor_execute")
    def fail_read(conn, cursor, statement, parameters, context, executemany):
        if "order by remediation_log.timestamp" in statement.lower():
            raise RuntimeError("history unavailable")

    assert (await svc.status())["recent"] is None


@pytest.mark.parametrize("phase", ["reserve", "finalize"])
async def test_ambiguous_commit_never_duplicates_the_decision(service, monkeypatch, phase):
    svc = service()
    commit = AsyncSession.commit
    calls = 0

    async def fail(session):
        nonlocal calls
        calls += 1
        if phase == "finalize" and calls == 2:
            raise RuntimeError("could not finalize")
        await commit(session)
        if phase == "reserve" and calls == 1:
            raise RuntimeError("lost reservation acknowledgment")

    monkeypatch.setattr(AsyncSession, "commit", fail)
    result = await svc.execute_or_propose("recover_camera")
    history = (await svc.status())["recent"]
    assert len(history) == 1
    if phase == "reserve":
        svc._dispatch.assert_not_awaited()
        assert result["result"] == history[0]["result"] == "skipped"
    else:
        svc._dispatch.assert_awaited_once()
        assert result["result"] == "executed"
        assert result["audit_confirmed"] is False
        assert history[0]["result"] == "pending"
        assert (await svc.execute_or_propose("recover_camera"))["result"] == "skipped"
        svc._dispatch.assert_awaited_once()


async def test_rolled_back_id_cannot_finalize_another_pending_attempt(service, monkeypatch):
    failed, live, retry = service(), service(), service()
    commit = AsyncSession.commit
    moment = datetime(2026, 5, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(remediation, "datetime", SimpleNamespace(now=lambda tz: moment))

    async def fail_first(session):
        monkeypatch.setattr(AsyncSession, "commit", commit)
        raise RuntimeError("rolled back after flush")

    monkeypatch.setattr(AsyncSession, "commit", fail_first)
    action = "recover_camera"
    old_claim, failure = await failed._reserve(action, None, None, {})
    assert failure
    current, reason = await live._reserve(action, None, None, {"probe": True})
    assert reason is None
    assert old_claim[0] == current[0]
    await failed._record(
        action, None, tier="auto", result="skipped", reservation=old_claim,
        diagnosis_ref=None, params={}, detail=failure,
    )
    assert (await retry.execute_or_propose("set_source_trust"))["result"] == "skipped"
    retry._dispatch.assert_not_awaited()
    result = await live._record(
        action, None, tier="auto", result="executed", reservation=current,
        diagnosis_ref=None, params={"probe": True}, detail="done",
    )
    async with remediation.async_session() as session:
        row = await session.get(RemediationLog, result["log_id"])
        assert row.result == "executed"
        assert row.params == {"probe": True}
