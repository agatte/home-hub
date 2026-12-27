"""
Tests for the rule engine — rule generation, checking, CRUD, suggestions.

Uses in-memory SQLite with seeded activity events.
"""
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.api.routes import rules as routes
from backend.models import ActivityEvent, LearnedRule, RuleSuggestion
from backend.services.rule_engine_service import RuleEngineService

TZ = ZoneInfo("America/Indiana/Indianapolis")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

class MockWS:
    def __init__(self):
        self.broadcasts = []

    async def broadcast(self, msg_type, data):
        self.broadcasts.append((msg_type, data))


class MockNotifier:
    def __init__(self):
        self.suggestions = []

    async def emit_suggestion(self, **kwargs):
        self.suggestions.append(kwargs)


@pytest.fixture
def tuesday_morning(monkeypatch):
    base = datetime(2026, 4, 21, 10, 30, tzinfo=TZ)

    class FixedTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return base.astimezone(tz)

    monkeypatch.setattr("backend.services.rule_engine_service.datetime", FixedTime)
    return base


@pytest.fixture
async def empty_db_and_service(monkeypatch, db_engine):
    session_factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr("backend.services.rule_engine_service.async_session", session_factory)

    # Tests run at unpredictable wall-clock times — clear the office-hours
    # blackout so existing time-sensitive tests don't depend on what hour
    # of what day pytest happens to fire. Blackout behavior gets its own
    # tests below.
    monkeypatch.setattr(
        "backend.services.rule_engine_service._BLACKOUT_SLOTS", frozenset()
    )

    ws = MockWS()
    service = RuleEngineService(ws_manager=ws, min_confidence=0.70, min_samples=3)
    return db_engine, service, ws, session_factory


@pytest.fixture
async def db_and_service(empty_db_and_service):
    """In-memory DB with predictable activity events + RuleEngineService."""
    _, _, _, session_factory = empty_db_and_service
    now = datetime.now(timezone.utc)
    async with session_factory() as session:
        # Strong pattern: gaming on current weekday at current hour (5 events)
        for i in range(5):
            ts = now - timedelta(weeks=i)
            session.add(ActivityEvent(
                timestamp=ts, mode="gaming", previous_mode="idle",
                source="process", duration_seconds=3600,
            ))

        # Weak pattern: mixed modes at hour+1 (no clear winner)
        next_hour = now.replace(minute=0, second=0) + timedelta(hours=1)
        for i, mode in enumerate(["working", "gaming", "relax", "watching"]):
            session.add(ActivityEvent(
                timestamp=next_hour - timedelta(weeks=i),
                mode=mode, previous_mode="idle",
                source="process", duration_seconds=1800,
            ))

        # Idle-only pattern at hour+2 (should be excluded)
        idle_hour = now.replace(minute=0, second=0) + timedelta(hours=2)
        for i in range(4):
            session.add(ActivityEvent(
                timestamp=idle_hour - timedelta(weeks=i),
                mode="idle", previous_mode="working",
                source="process", duration_seconds=600,
            ))

        await session.commit()

    return empty_db_and_service


# ---------------------------------------------------------------------------
# Rule generation
# ---------------------------------------------------------------------------

class TestRuleGeneration:
    """Test regenerate_rules() pattern detection."""

    async def test_generates_rule_from_clear_pattern(self, db_and_service):
        _, service, _, session_factory = db_and_service
        stats = await service.regenerate_rules()
        assert stats["created"] >= 1

        rules = await service.get_rules()
        gaming_rules = [r for r in rules if r["predicted_mode"] == "gaming"]
        assert len(gaming_rules) >= 1
        assert gaming_rules[0]["confidence"] >= 70

    async def test_skips_low_confidence_slots(self, db_and_service):
        _, service, _, _ = db_and_service
        await service.regenerate_rules()
        rules = await service.get_rules()
        # The mixed-mode slot (25% each) should NOT produce a rule
        confidences = [r["confidence"] for r in rules]
        assert all(c >= 70 for c in confidences)

    async def test_excludes_idle_predictions(self, db_and_service):
        _, service, _, _ = db_and_service
        await service.regenerate_rules()
        rules = await service.get_rules()
        modes = [r["predicted_mode"] for r in rules]
        assert "idle" not in modes

    async def test_upsert_on_regenerate(self, db_and_service):
        _, service, _, _ = db_and_service
        await service.regenerate_rules()
        rules_first = await service.get_rules()
        await service.regenerate_rules()
        rules_second = await service.get_rules()
        # Same number of rules (upserted, not duplicated)
        assert len(rules_first) == len(rules_second)

    async def test_idle_events_do_not_dilute_confidence(self, db_and_service):
        """Idle/away events in a slot shouldn't push non-skip modes below the
        confidence threshold (regression: live data had working=3, idle=10 in
        the same bucket and no rule generated because 3/13 = 23%)."""
        _, service, _, session_factory = db_and_service
        now = datetime.now(timezone.utc)
        target = now.replace(minute=30, second=0, microsecond=0) + timedelta(hours=5)
        # Recur by Indianapolis wall time. Subtracting weeks from UTC timestamps
        # shifts the local hour across DST and splits a single learned-rule slot.
        local_target = target.astimezone(TZ)
        async with session_factory() as session:
            for i in range(3):
                weekly_target = (local_target - timedelta(weeks=i)).astimezone(timezone.utc)
                session.add(ActivityEvent(
                    timestamp=weekly_target,
                    mode="working", previous_mode="idle",
                    source="process", duration_seconds=3600,
                ))
            for i in range(10):
                weekly_target = (local_target - timedelta(weeks=i)).astimezone(timezone.utc)
                session.add(ActivityEvent(
                    timestamp=weekly_target - timedelta(seconds=(i + 1) * 2),
                    mode="idle", previous_mode="working",
                    source="process", duration_seconds=60,
                ))
            await session.commit()

        await service.regenerate_rules()
        rules = await service.get_rules()
        local_target = target.astimezone(TZ)
        matching = [
            r for r in rules
            if r["day_of_week"] == local_target.weekday() and r["hour"] == local_target.hour
        ]
        assert len(matching) == 1
        assert matching[0]["predicted_mode"] == "working"
        assert matching[0]["confidence"] == 100  # 3 working / 3 non-skip = 100%
        assert matching[0]["sample_count"] == 3  # skip modes excluded from count

    @pytest.mark.parametrize("anchor_utc", [
        datetime(2026, 11, 2, 0, 30, tzinfo=timezone.utc),  # EST fall-back
        datetime(2026, 3, 9, 0, 30, tzinfo=timezone.utc),   # EDT spring-forward
    ])
    def test_weekly_rule_fixture_preserves_local_slot_across_dst(self, anchor_utc):
        """Weekly recurrence stays in one Indianapolis day/hour across DST."""
        local_anchor = anchor_utc.astimezone(TZ)
        instants = [
            (local_anchor - timedelta(weeks=i)).astimezone(timezone.utc)
            for i in range(3)
        ]
        slots = {
            (value.astimezone(TZ).weekday(), value.astimezone(TZ).hour)
            for value in instants
        }
        assert slots == {(local_anchor.weekday(), local_anchor.hour)}
        assert len({value.astimezone(TZ).utcoffset() for value in instants}) == 2

    async def test_ambient_noise_downweighted_so_process_signal_wins(self, db_and_service):
        """Per-source weighting should let a process-driven working signal
        cross the confidence threshold even with ambient noise in the slot.
        Raw: 10 working / 17 = 59%, no rule. Weighted: 10.0 / (10.0 + 3.5) =
        74%, rule fires. Regression from live bug where ambient=social events
        flooded working buckets and no rules formed outside Monday mornings."""
        _, service, _, session_factory = db_and_service
        now = datetime.now(timezone.utc)
        target = now.replace(minute=30, second=0, microsecond=0) + timedelta(hours=6)
        async with session_factory() as session:
            # 10 process=working events (weighted 10.0)
            for i in range(10):
                session.add(ActivityEvent(
                    timestamp=target - timedelta(seconds=i * 5),
                    mode="working", previous_mode="idle",
                    source="process", duration_seconds=5,
                ))
            # 7 ambient=social events (weighted 3.5 — raw count would pull
            # working confidence below 70%, weighted keeps it above)
            for i in range(7):
                session.add(ActivityEvent(
                    timestamp=target - timedelta(seconds=i * 3 + 1),
                    mode="social", previous_mode="idle",
                    source="ambient", duration_seconds=1,
                ))
            await session.commit()

        await service.regenerate_rules()
        rules = await service.get_rules()
        local_target = target.astimezone(TZ)
        matching = [
            r for r in rules
            if r["day_of_week"] == local_target.weekday() and r["hour"] == local_target.hour
        ]
        assert len(matching) == 1
        assert matching[0]["predicted_mode"] == "working"
        assert matching[0]["confidence"] >= 70
        # sample_count is raw event count for non-skip modes: 10 + 7 = 17
        assert matching[0]["sample_count"] == 17

    async def test_deletes_stale_rules(self, db_and_service):
        engine, service, _, session_factory = db_and_service
        await service.regenerate_rules()
        rules_before = await service.get_rules()
        assert len(rules_before) >= 1

        # Delete all activity events so no rules qualify
        async with session_factory() as session:
            from sqlalchemy import delete
            await session.execute(delete(ActivityEvent))
            await session.commit()

        stats = await service.regenerate_rules()
        assert stats["deleted"] >= 1
        rules_after = await service.get_rules()
        assert len(rules_after) == 0


# ---------------------------------------------------------------------------
# Rule checking
# ---------------------------------------------------------------------------

class TestRuleChecking:
    """Test check_rules() nudge behavior."""

    async def test_suggests_when_idle_and_match(self, db_and_service):
        _, service, ws, session_factory = db_and_service

        # Insert a rule for right now (clear any existing for this slot first)
        now = datetime.now(TZ)
        async with session_factory() as session:
            from sqlalchemy import delete
            await session.execute(
                delete(LearnedRule).where(
                    LearnedRule.day_of_week == now.weekday(),
                    LearnedRule.hour == now.hour,
                )
            )
            session.add(LearnedRule(
                day_of_week=now.weekday(), hour=now.hour,
                predicted_mode="gaming", confidence=0.85, sample_count=7,
            ))
            await session.commit()

        result = await service.check_rules("idle")
        assert result is not None
        assert result["predicted_mode"] == "gaming"
        suggestions = [b for b in ws.broadcasts if b[0] == "mode_suggestion"]
        assert len(suggestions) >= 1

    async def test_mode_suggestion_emits_actionable_notification(self, db_and_service):
        _, service, _, session_factory = db_and_service
        notifier = MockNotifier()
        service.set_brightness_suggestion_deps(
            notifier_service=notifier,
            public_base_url="http://homehub.test",
        )

        now = datetime.now(TZ)
        async with session_factory() as session:
            from sqlalchemy import delete
            await session.execute(
                delete(LearnedRule).where(
                    LearnedRule.day_of_week == now.weekday(),
                    LearnedRule.hour == now.hour,
                )
            )
            session.add(LearnedRule(
                day_of_week=now.weekday(), hour=now.hour,
                predicted_mode="working", confidence=0.90, sample_count=12,
            ))
            await session.commit()

        result = await service.check_rules("idle")

        assert result is not None
        assert len(notifier.suggestions) == 1
        payload = notifier.suggestions[0]
        assert payload["suggestion_id"] == result["suggestion_id"]
        assert payload["title"] == "Mode suggestion"
        assert payload["accept_url"].endswith(
            f"/api/rules/suggestion/accept/{result['suggestion_id']}"
        )
        assert payload["dismiss_url"].endswith(
            f"/api/rules/suggestion/dismiss/{result['suggestion_id']}"
        )
        assert "api_key" not in payload
        assert payload["extra"]["suggestion_kind"] == "mode"
        assert payload["extra"]["predicted_mode"] == "working"

    async def test_no_suggestion_when_active(self, db_and_service, tuesday_morning):
        _, service, ws, session_factory = db_and_service
        await _seed_rule(session_factory, "working", day_of_week=1, hour=10)

        assert await service.check_rules("gaming") is None
        assert not ws.broadcasts
        suggestion = await service.check_rules("idle")
        assert suggestion["predicted_mode"] == "working"

    async def test_cooldown_prevents_repeat(self, db_and_service):
        _, service, ws, session_factory = db_and_service
        now = datetime.now(TZ)
        async with session_factory() as session:
            session.add(LearnedRule(
                day_of_week=now.weekday(), hour=now.hour,
                predicted_mode="working", confidence=0.80, sample_count=5,
            ))
            await session.commit()

        first = await service.check_rules("idle")
        assert first is not None
        second = await service.check_rules("idle")
        assert second is None  # cooldown

    async def test_no_suggestion_for_disabled_rule(self, db_and_service):
        _, service, _, session_factory = db_and_service
        now = datetime.now(TZ)
        async with session_factory() as session:
            session.add(LearnedRule(
                day_of_week=now.weekday(), hour=now.hour,
                predicted_mode="relax", confidence=0.90, sample_count=10,
                enabled=False,
            ))
            await session.commit()

        result = await service.check_rules("idle")
        assert result is None


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------

class TestRuleCRUD:
    """Test get/update/delete operations."""

    async def test_get_rules(self, db_and_service):
        _, service, _, session_factory = db_and_service
        async with session_factory() as session:
            session.add(LearnedRule(
                day_of_week=0, hour=10, predicted_mode="working",
                confidence=0.75, sample_count=4,
            ))
            await session.commit()

        rules = await service.get_rules()
        assert len(rules) >= 1
        assert rules[0]["predicted_mode"] == "working"

    async def test_update_rule_toggles(self, db_and_service):
        _, service, _, session_factory = db_and_service
        async with session_factory() as session:
            session.add(LearnedRule(
                day_of_week=1, hour=14, predicted_mode="gaming",
                confidence=0.80, sample_count=5,
            ))
            await session.commit()

        rules = await service.get_rules()
        rule_id = rules[-1]["id"]
        result = await service.update_rule(rule_id, enabled=False)
        assert result["enabled"] is False

    async def test_delete_rule(self, db_and_service):
        _, service, _, session_factory = db_and_service
        async with session_factory() as session:
            session.add(LearnedRule(
                day_of_week=2, hour=8, predicted_mode="working",
                confidence=0.90, sample_count=10,
            ))
            await session.commit()

        rules = await service.get_rules()
        rule_id = rules[-1]["id"]
        assert await service.delete_rule(rule_id) is True
        assert await service.delete_rule(rule_id) is False  # already gone


# ---------------------------------------------------------------------------
# Suggestions
# ---------------------------------------------------------------------------

async def _seed_rule(
    session_factory, predicted_mode: str = "gaming", *, day_of_week: int = 0, hour: int = 12,
) -> int:
    """Insert a learned rule and return its ID."""
    async with session_factory() as session:
        rule = LearnedRule(
            day_of_week=day_of_week, hour=hour, predicted_mode=predicted_mode,
            confidence=0.85, sample_count=7,
        )
        session.add(rule)
        await session.commit()
        return rule.id


async def _seed_pending(
    session_factory, rule_id: int,
    predicted_mode: str = "gaming",
    fired_at: datetime | None = None,
) -> int:
    """Insert a pending RuleSuggestion + return its id."""
    if fired_at is None:
        fired_at = datetime.now(timezone.utc)
    async with session_factory() as session:
        row = RuleSuggestion(
            rule_id=rule_id, fired_at=fired_at, predicted_mode=predicted_mode,
            confidence=0.85, sample_count=7, current_mode_at_fire="idle",
            status="pending",
        )
        session.add(row)
        await session.commit()
        return row.id


class TestSuggestions:
    """Test accept/dismiss suggestion flow (DB-backed)."""

    async def test_accept_returns_suggestion(self, db_and_service):
        _, service, _, session_factory = db_and_service
        rule_id = await _seed_rule(session_factory)
        sug_id = await _seed_pending(session_factory, rule_id)
        service._last_suggestion = {"suggestion_id": sug_id, "predicted_mode": "gaming"}

        result = await service.accept_suggestion(remote="1.2.3.4")
        assert result is not None
        assert result["predicted_mode"] == "gaming"
        assert result["status"] == "accepted"
        assert result["resolved_source"] == "user_accept:1.2.3.4"
        assert service.last_suggestion is None

    async def test_accept_none_when_empty(self, db_and_service):
        _, service, _, _ = db_and_service
        result = await service.accept_suggestion()
        assert result is None

    async def test_accept_none_when_already_resolved(self, db_and_service):
        """Second click loses the race (rowcount=0) → None (route maps to 410)."""
        _, service, _, session_factory = db_and_service
        rule_id = await _seed_rule(session_factory)
        await _seed_pending(session_factory, rule_id)

        first = await service.accept_suggestion(remote="1.2.3.4")
        assert first is not None
        second = await service.accept_suggestion(remote="1.2.3.4")
        assert second is None  # already accepted; no pending row to find

    async def test_accept_by_id_resolves_exact_pending_mode_suggestion(self, db_and_service):
        _, service, _, session_factory = db_and_service
        rule_id = await _seed_rule(session_factory, predicted_mode="working")
        older_id = await _seed_pending(
            session_factory,
            rule_id,
            predicted_mode="gaming",
            fired_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        )
        newer_id = await _seed_pending(
            session_factory,
            rule_id,
            predicted_mode="working",
        )
        service._last_suggestion = {
            "suggestion_id": newer_id,
            "predicted_mode": "working",
        }

        result = await service.accept_suggestion_by_id(older_id, remote="1.2.3.4")

        assert result is not None
        assert result["id"] == older_id
        assert result["predicted_mode"] == "gaming"
        assert result["status"] == "accepted"
        assert service.last_suggestion is not None
        assert service.last_suggestion["suggestion_id"] == newer_id

        latest = await service.get_latest_pending()
        assert latest is not None
        assert latest["id"] == newer_id

    async def test_accept_by_id_ignores_superseded_or_wrong_kind(self, db_and_service):
        _, service, _, session_factory = db_and_service
        rule_id = await _seed_rule(session_factory)
        mode_id = await _seed_pending(session_factory, rule_id)
        async with session_factory() as session:
            row = await session.get(RuleSuggestion, mode_id)
            row.status = "superseded"
            session.add(RuleSuggestion(
                rule_id=None,
                predicted_mode="working",
                confidence=0.8,
                sample_count=8,
                current_mode_at_fire="working",
                status="pending",
                kind="brightness",
                payload='{"light_id":"1"}',
            ))
            await session.commit()

        assert await service.accept_suggestion_by_id(mode_id) is None
        assert await service.get_latest_pending() is None

    async def test_dismiss_clears_and_broadcasts(self, db_and_service):
        _, service, ws, session_factory = db_and_service
        rule_id = await _seed_rule(session_factory, predicted_mode="relax")
        sid = await _seed_pending(session_factory, rule_id, predicted_mode="relax")
        service._last_suggestion = {"suggestion_id": sid, "predicted_mode": "relax"}

        result = await service.dismiss_suggestion(remote="1.2.3.4")
        assert result is not None
        assert result["status"] == "dismissed"
        assert result["resolved_source"] == "user_dismiss:1.2.3.4"
        assert service.last_suggestion is None
        dismissed = [b for b in ws.broadcasts if b[0] == "mode_suggestion_dismissed"]
        assert dismissed == [("mode_suggestion_dismissed", {"id": sid})]

    async def test_empty_dismiss_does_not_hide_an_interleaved_suggestion(self, db_and_service, monkeypatch):
        _, service, ws, session_factory = db_and_service
        rule_id = await _seed_rule(session_factory)

        @asynccontextmanager
        async def publish_after_query():
            async with session_factory() as session:
                yield session
            sid = await _seed_pending(session_factory, rule_id)
            service._last_suggestion = {"suggestion_id": sid}
            await ws.broadcast("mode_suggestion", service.last_suggestion)

        monkeypatch.setattr("backend.services.rule_engine_service.async_session", publish_after_query)
        state = SimpleNamespace(rule_engine=service)
        request = SimpleNamespace(app=SimpleNamespace(state=state), client=None)
        assert await routes.dismiss_suggestion(request) == {"status": "ok"}
        assert service.last_suggestion is not None
        assert ws.broadcasts == [("mode_suggestion", service.last_suggestion)]


class TestModeSuggestionRoutes:
    @pytest.mark.parametrize("exact", [True, False])
    @pytest.mark.parametrize("outcome", [True, False, None, TimeoutError()])
    async def test_accept_commits_once_and_reports_admission(self, db_and_service, exact, outcome):
        _, service, ws, session_factory = db_and_service
        rule_id = await _seed_rule(session_factory)
        sid = await _seed_pending(session_factory, rule_id, predicted_mode="watching")
        change_mode = AsyncMock(return_value=outcome)
        if isinstance(outcome, Exception):
            change_mode.side_effect = outcome
        state = SimpleNamespace(rule_engine=service, automation=SimpleNamespace(set_manual_override=change_mode))
        request = SimpleNamespace(app=SimpleNamespace(state=state), client=SimpleNamespace(host="test"))

        async def accept():
            if exact:
                return await routes.accept_suggestion_by_id(sid, request)
            return await routes.accept_suggestion(request)

        result = await accept()
        if outcome is True:
            assert result == {"status": "ok", "applied_mode": "watching"}
        else:
            assert result == {"status": "partial_failure", "feedback": "accepted", "applied_mode": None}
        assert ws.broadcasts == [("mode_suggestion_dismissed", {"id": sid})]
        async with session_factory() as session:
            row = await session.get(RuleSuggestion, sid)
            assert row.status == "accepted"
            assert row.resolved_source == "user_accept:test"
        with pytest.raises(HTTPException) as exc:
            await accept()
        assert exc.value.status_code == 410
        change_mode.assert_awaited_once_with("watching", source="rule_suggestion_accept:test")

    async def test_superseded_buttons_never_act_on_the_replacement(self, db_and_service):
        _, service, ws, session_factory = db_and_service
        rule_id = await _seed_rule(session_factory)
        old = await _seed_pending(session_factory, rule_id)
        async with session_factory() as session:
            row = await session.get(RuleSuggestion, old)
            row.status = "superseded"
            await session.commit()
        new = await _seed_pending(session_factory, rule_id, predicted_mode="watching")
        service._last_suggestion = {"suggestion_id": new}
        state = SimpleNamespace(rule_engine=service, automation=AsyncMock())
        request = SimpleNamespace(app=SimpleNamespace(state=state), client=None)

        with pytest.raises(HTTPException) as exc:
            await routes.accept_suggestion_by_id(old, request)
        assert exc.value.status_code == 410
        await routes.dismiss_suggestion_by_id(old, request)
        state.automation.set_manual_override.assert_not_awaited()
        assert ws.broadcasts == [("mode_suggestion_dismissed", {"id": old})]
        assert service.last_suggestion["suggestion_id"] == new
        assert (await service.get_latest_pending())["id"] == new


class TestSuggestionPersistence:
    """Test the rule_suggestions table-backed lifecycle."""

    async def test_check_rules_inserts_pending_row(self, db_and_service):
        _, service, ws, session_factory = db_and_service
        now = datetime.now(TZ)
        async with session_factory() as session:
            session.add(LearnedRule(
                day_of_week=now.weekday(), hour=now.hour,
                predicted_mode="gaming", confidence=0.85, sample_count=7,
            ))
            await session.commit()

        result = await service.check_rules("idle")
        assert result is not None
        assert "suggestion_id" in result

        history = await service.get_suggestion_history()
        assert len(history) == 1
        assert history[0]["status"] == "pending"
        assert history[0]["predicted_mode"] == "gaming"
        assert history[0]["sample_count"] == 7
        assert history[0]["current_mode_at_fire"] == "idle"
        assert history[0]["confidence"] == 85  # percent in serialized payload

    async def test_supersede_marks_earlier_pending(self, db_and_service):
        """Two pending rows can't coexist — earlier one gets superseded."""
        _, service, _, session_factory = db_and_service
        now = datetime.now(TZ)
        # Use a different weekday than the live time slot. The old fixed
        # Monday/noon seed collided when CI ran on Monday at 12:xx Eastern.
        rule_id_a = await _seed_rule(
            session_factory, predicted_mode="working",
            day_of_week=(now.weekday() + 1) % 7,
        )
        first_id = await _seed_pending(
            session_factory, rule_id_a, predicted_mode="working",
        )

        # Inject a second rule for now's slot to force a fresh fire
        async with session_factory() as session:
            session.add(LearnedRule(
                day_of_week=now.weekday(), hour=now.hour,
                predicted_mode="relax", confidence=0.90, sample_count=10,
            ))
            await session.commit()

        result = await service.check_rules("idle")
        assert result is not None
        new_id = result["suggestion_id"]

        history = await service.get_suggestion_history()
        first_row = next(h for h in history if h["id"] == first_id)
        new_row = next(h for h in history if h["id"] == new_id)
        assert first_row["status"] == "superseded"
        assert first_row["resolved_source"] == f"superseded_by:{new_id}"
        assert new_row["status"] == "pending"

    async def test_expire_stale_pending_marks_old_rows(self, db_and_service):
        _, service, ws, session_factory = db_and_service
        rule_id = await _seed_rule(session_factory)
        old_fired = datetime.now(timezone.utc) - timedelta(minutes=90)
        sug_id = await _seed_pending(session_factory, rule_id, fired_at=old_fired)
        service._last_suggestion = {"suggestion_id": sug_id, "predicted_mode": "gaming"}

        count = await service.expire_stale_pending()
        assert count == 1
        assert service.last_suggestion is None

        history = await service.get_suggestion_history()
        assert history[0]["status"] == "expired"
        assert history[0]["resolved_source"] == "auto_expire"

        dismissed = [b for b in ws.broadcasts if b[0] == "mode_suggestion_dismissed"]
        assert len(dismissed) == 1

    async def test_expire_skips_fresh_pending(self, db_and_service):
        _, service, ws, session_factory = db_and_service
        rule_id = await _seed_rule(session_factory)
        fresh_fired = datetime.now(timezone.utc) - timedelta(minutes=30)
        await _seed_pending(session_factory, rule_id, fired_at=fresh_fired)

        count = await service.expire_stale_pending()
        assert count == 0
        history = await service.get_suggestion_history()
        assert history[0]["status"] == "pending"
        dismissed = [b for b in ws.broadcasts if b[0] == "mode_suggestion_dismissed"]
        assert len(dismissed) == 0

    async def test_restore_pending_on_boot_rebroadcasts(self, db_and_service):
        _, service, ws, session_factory = db_and_service
        rule_id = await _seed_rule(session_factory, predicted_mode="working")
        fresh_fired = datetime.now(timezone.utc) - timedelta(minutes=5)
        await _seed_pending(
            session_factory, rule_id, predicted_mode="working", fired_at=fresh_fired,
        )

        await service.restore_pending_on_boot()
        broadcasts = [b for b in ws.broadcasts if b[0] == "mode_suggestion"]
        assert len(broadcasts) == 1
        payload = broadcasts[0][1]
        assert payload["predicted_mode"] == "working"
        assert payload["confidence"] == 85
        assert service.last_suggestion is not None
        assert service.last_suggestion["predicted_mode"] == "working"

    async def test_restore_expires_stale_on_boot(self, db_and_service):
        _, service, ws, session_factory = db_and_service
        rule_id = await _seed_rule(session_factory)
        old_fired = datetime.now(timezone.utc) - timedelta(minutes=120)
        await _seed_pending(session_factory, rule_id, fired_at=old_fired)

        await service.restore_pending_on_boot()
        broadcasts = [b for b in ws.broadcasts if b[0] == "mode_suggestion"]
        assert len(broadcasts) == 0  # stale → expire path, no re-broadcast

        history = await service.get_suggestion_history()
        assert history[0]["status"] == "expired"

    async def test_restore_noop_when_no_pending(self, db_and_service):
        _, service, ws, _ = db_and_service
        await service.restore_pending_on_boot()
        assert len(ws.broadcasts) == 0
        assert service.last_suggestion is None

    async def test_get_suggestion_history_filters_and_paginates(self, db_and_service):
        _, service, _, session_factory = db_and_service
        rule_id = await _seed_rule(session_factory)
        base = datetime.now(timezone.utc)
        async with session_factory() as session:
            for i in range(20):
                status = "accepted" if i % 2 == 0 else "dismissed"
                session.add(RuleSuggestion(
                    rule_id=rule_id, fired_at=base - timedelta(minutes=i),
                    predicted_mode="gaming", confidence=0.85, sample_count=7,
                    status=status, resolved_at=base,
                    resolved_source=f"user_{status}:test",
                ))
            await session.commit()

        accepted = await service.get_suggestion_history(status="accepted", limit=5)
        assert len(accepted) == 5
        assert all(h["status"] == "accepted" for h in accepted)
        # Newest first
        fired_at_ts = [h["fired_at"] for h in accepted]
        assert fired_at_ts == sorted(fired_at_ts, reverse=True)

        all_recent = await service.get_suggestion_history(limit=20)
        assert len(all_recent) == 20

    async def test_get_latest_pending_returns_none_when_no_pending(self, db_and_service):
        _, service, _, session_factory = db_and_service
        rule_id = await _seed_rule(session_factory)
        # Seed a resolved row — should NOT count as latest pending
        async with session_factory() as session:
            session.add(RuleSuggestion(
                rule_id=rule_id, predicted_mode="gaming", confidence=0.85,
                sample_count=7, status="accepted",
                resolved_at=datetime.now(timezone.utc),
                resolved_source="user_accept:test",
            ))
            await session.commit()

        assert await service.get_latest_pending() is None

    async def test_get_latest_pending_returns_newest_pending(self, db_and_service):
        _, service, _, session_factory = db_and_service
        rule_id = await _seed_rule(session_factory)
        await _seed_pending(
            session_factory, rule_id,
            fired_at=datetime.now(timezone.utc) - timedelta(minutes=10),
        )
        newer_id = await _seed_pending(
            session_factory, rule_id,
            fired_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        )

        latest = await service.get_latest_pending()
        assert latest is not None
        assert latest["id"] == newer_id


# ---------------------------------------------------------------------------
# Blackout slots (M-F 8am-4:59pm = at the office)
# ---------------------------------------------------------------------------

class TestBlackoutSlots:
    """Office-hour blackout: don't predict during M-F 8am-5pm."""

    async def test_check_rules_returns_none_in_blackout(
        self, db_and_service, monkeypatch
    ):
        _, service, _, session_factory = db_and_service
        # Re-enable the blackout (cleared by the global fixture). Pin "now"
        # to a known blackout slot: Wednesday 10am local.
        monkeypatch.setattr(
            "backend.services.rule_engine_service._BLACKOUT_SLOTS",
            frozenset({(2, 10)}),
        )

        class FakeNow:
            @staticmethod
            def now(tz=None):
                # Wednesday 10:00 local
                return datetime(2026, 4, 29, 10, 0, tzinfo=TZ)

        monkeypatch.setattr(
            "backend.services.rule_engine_service.datetime", FakeNow
        )

        async with session_factory() as session:
            session.add(LearnedRule(
                day_of_week=2, hour=10, predicted_mode="working",
                confidence=0.95, sample_count=20,
            ))
            await session.commit()

        result = await service.check_rules("idle")
        assert result is None

    async def test_regenerate_skips_blackout_slots(
        self, empty_db_and_service, monkeypatch, tuesday_morning
    ):
        _, service, _, session_factory = empty_db_and_service
        base = tuesday_morning
        monkeypatch.setattr(
            "backend.services.rule_engine_service._BLACKOUT_SLOTS",
            frozenset({(1, 10)}),  # Tuesday 10am
        )

        # Seed a strong working pattern at Tuesday 10am local.
        async with session_factory() as session:
            for i in range(5):
                ts = (base - timedelta(weeks=i)).astimezone(timezone.utc)
                session.add(ActivityEvent(
                    timestamp=ts, mode="working", previous_mode="idle",
                    source="process", duration_seconds=3600,
                ))
            await session.commit()

        await service.regenerate_rules()
        rules = await service.get_rules()
        assert rules == []

        monkeypatch.setattr("backend.services.rule_engine_service._BLACKOUT_SLOTS", frozenset())
        await service.regenerate_rules()
        [rule] = await service.get_rules()
        assert (rule["day_of_week"], rule["hour"], rule["predicted_mode"]) == (1, 10, "working")


# ---------------------------------------------------------------------------
# ml_logger integration + VALID_MODES guard
# ---------------------------------------------------------------------------

class MockMLLogger:
    def __init__(self):
        self.calls = []

    async def log_decision(self, **kwargs):
        self.calls.append(kwargs)
        return 1


class TestMLLoggerIntegration:
    """rule_engine writes a per-lane row to ml_decisions on each match."""

    async def test_log_decision_called_on_match(self, db_and_service):
        _, _, ws, session_factory = db_and_service

        mock_logger = MockMLLogger()
        service = RuleEngineService(
            ws_manager=ws,
            min_confidence=0.70,
            min_samples=3,
            ml_logger=mock_logger,
        )

        now = datetime.now(TZ)
        async with session_factory() as session:
            session.add(LearnedRule(
                day_of_week=now.weekday(), hour=now.hour,
                predicted_mode="watching", confidence=0.85, sample_count=8,
            ))
            await session.commit()

        await service.check_rules("idle")
        assert len(mock_logger.calls) == 1
        call = mock_logger.calls[0]
        assert call["decision_source"] == "rule_engine"
        assert call["predicted_mode"] == "watching"
        assert call["applied"] is False
        assert call["broadcast"] is False

    async def test_skips_rule_with_retired_mode(self, db_and_service):
        """Rule predicting a mode no longer in VALID_MODES must not vote —
        fusion would silently reject it anyway. Uses a synthetic retired
        name because the historical example (`away`) was un-retired
        2026-05-20 when Hue-bridge geofencing brought it back."""
        _, _, ws, session_factory = db_and_service

        class MockFusion:
            def __init__(self):
                self.signals = []

            def report_signal(self, *args, **kwargs):
                self.signals.append((args, kwargs))

        mock_fusion = MockFusion()
        mock_logger = MockMLLogger()
        service = RuleEngineService(
            ws_manager=ws,
            confidence_fusion=mock_fusion,
            ml_logger=mock_logger,
        )

        now = datetime.now(TZ)
        async with session_factory() as session:
            session.add(LearnedRule(
                day_of_week=now.weekday(), hour=now.hour,
                predicted_mode="legacy_retired_mode",
                confidence=0.95, sample_count=12,
            ))
            await session.commit()

        result = await service.check_rules("idle")
        assert result is None
        assert mock_fusion.signals == []
        assert mock_logger.calls == []

    async def test_regenerate_drops_retired_mode_rows(self, db_and_service):
        """Activity events with retired modes must not seed rules."""
        _, service, _, session_factory = db_and_service
        now = datetime.now(timezone.utc)
        target = now.replace(minute=30, second=0, microsecond=0) + timedelta(hours=7)
        async with session_factory() as session:
            for i in range(8):
                session.add(ActivityEvent(
                    timestamp=target - timedelta(weeks=i),
                    mode="legacy_retired_mode", previous_mode="idle",
                    source="process", duration_seconds=3600,
                ))
            await session.commit()

        await service.regenerate_rules()
        rules = await service.get_rules()
        modes = [r["predicted_mode"] for r in rules]
        assert "legacy_retired_mode" not in modes


# ---------------------------------------------------------------------------
# Brightness suggestions — emit + accept + dismiss shape
# ---------------------------------------------------------------------------




class FakeAutomation:
    def __init__(
        self, mode="working", period="day", weather="rain", lux_weather=None,
    ):
        self.current_mode = mode
        self.current_weather_class = weather
        self.last_weather_class = weather if lux_weather is None else lux_weather
        self._period = period

    def get_time_period(self):
        return self._period


class FakePresence:
    def __init__(self, zone=None):
        self.zone = zone

    def latest_zone(self):
        return self.zone

class TestBrightnessSuggestion:
    """The WS payload + accept/dismiss serialization for kind="brightness"."""

    @pytest.mark.asyncio
    async def test_emit_returns_kind_and_payload(self, db_and_service):
        """The dict returned by emit_brightness_suggestion is what gets
        fanned out via WS to the dashboard — kind + payload must be
        present so BrightnessSuggestionCard.svelte can render."""
        _, service, _, _ = db_and_service
        service.set_brightness_suggestion_deps(
            automation=FakeAutomation(mode="working", period="day", weather="thunderstorm"),
        )
        candidate = {
            "light_id": "1",
            "mode": "working",
            "period": "day",
            "weather_class": "thunderstorm",
            "suggested_bri": 211,
            "sample_count": 5,
            "distinct_days": 3,
            "suggested_multiplier": 1.18,
        }
        result = await service.emit_brightness_suggestion(candidate)
        assert result is not None
        assert result["kind"] == "brightness"
        assert result["payload"]["light_id"] == "1"
        assert result["payload"]["mode"] == "working"
        assert result["payload"]["period"] == "day"
        assert result["payload"]["weather_class"] == "thunderstorm"
        assert result["payload"]["suggested_bri"] == 211
        # Standard suggestion fields still present (frontend store uses .id
        # for the accept/dismiss URL).
        assert "id" in result
        assert result["sample_count"] == 5
        assert result["payload"]["distinct_days"] == 3

    @pytest.mark.asyncio
    async def test_emit_dedupes_pending_same_bucket(self, db_and_service):
        """A second emit for the same (light, mode, period, weather)
        returns None so the bucket isn't double-surfaced."""
        _, service, _, _ = db_and_service
        service.set_brightness_suggestion_deps(
            automation=FakeAutomation(mode="working", period="day", weather="rain"),
        )
        candidate = {
            "light_id": "1", "mode": "working", "period": "day",
            "weather_class": "rain", "suggested_bri": 180,
            "sample_count": 5, "distinct_days": 3,
        }
        first = await service.emit_brightness_suggestion(candidate)
        assert first is not None
        second = await service.emit_brightness_suggestion(candidate)
        assert second is None  # pending row exists → no re-emit

    @pytest.mark.asyncio
    async def test_emit_room_payload_dedupes_by_room_context(self, db_and_service):
        """Room suggestions dedupe by room/mode/period/weather, not one light."""
        _, service, _, _ = db_and_service
        service.set_brightness_suggestion_deps(
            automation=FakeAutomation(mode="watching", period="night", weather="rain"),
        )
        candidate = {
            "scope": "room",
            "room": "bedroom",
            "mode": "watching",
            "period": "night",
            "weather_class": "rain",
            "target_pct": 28,
            "light_id": "2",
            "suggested_bri": 70,
            "light_targets": {"2": 70, "5": 72},
            "sample_count": 5,
            "distinct_days": 3,
        }
        first = await service.emit_brightness_suggestion(candidate)
        assert first is not None
        assert first["payload"]["scope"] == "room"
        assert first["payload"]["room"] == "bedroom"
        assert first["payload"]["light_targets"] == {"2": 70, "5": 72}

        second = await service.emit_brightness_suggestion({
            **candidate,
            "light_id": "5",
            "suggested_bri": 72,
        })
        assert second is None

    @pytest.mark.asyncio
    async def test_health_includes_brightness_scan_metadata(self, db_and_service):
        _, service, _, _ = db_and_service
        service._last_brightness_scan = {
            "scanned_at": "2026-07-12T12:00:00+00:00",
            "candidate_count": 2,
            "emitted_count": 1,
            "duplicate_count": 1,
            "rejection_counts": {"room_too_noisy": 3},
        }

        health = service.health()

        assert health["brightness_scan"]["candidate_count"] == 2
        assert health["brightness_scan"]["rejection_counts"] == {"room_too_noisy": 3}

    @pytest.mark.asyncio
    async def test_suggestion_history_includes_brightness_payload(self, db_and_service):
        _, service, _, _ = db_and_service
        service.set_brightness_suggestion_deps(
            automation=FakeAutomation(mode="watching", period="night", weather="rain"),
        )
        candidate = {
            "scope": "room",
            "room": "bedroom",
            "mode": "watching",
            "period": "night",
            "weather_class": "rain",
            "target_pct": 28,
            "light_id": "2",
            "suggested_bri": 70,
            "light_targets": {"2": 70, "5": 72},
            "sample_count": 5,
            "distinct_days": 3,
        }
        emitted = await service.emit_brightness_suggestion(candidate)
        assert emitted is not None

        history = await service.get_suggestion_history(status="pending", limit=10)

        row = next(r for r in history if r["id"] == emitted["id"])
        assert row["kind"] == "brightness"
        assert row["payload"]["scope"] == "room"
        assert row["payload"]["light_targets"] == {"2": 70, "5": 72}

    @pytest.mark.asyncio
    async def test_emit_skips_when_live_context_differs(self, db_and_service):
        _, service, _, _ = db_and_service
        service.set_brightness_suggestion_deps(
            automation=FakeAutomation(mode="relax", period="day", weather="rain"),
        )
        candidate = {
            "light_id": "1", "mode": "working", "period": "day",
            "weather_class": "rain", "suggested_bri": 180,
            "sample_count": 5, "distinct_days": 3,
        }

        assert await service.emit_brightness_suggestion(candidate) is None

    @pytest.mark.asyncio
    async def test_zone_candidate_requires_matching_current_zone(self, db_and_service):
        _, service, _, _ = db_and_service
        service.set_brightness_suggestion_deps(
            automation=FakeAutomation(mode="watching", period="night", weather="clear"),
            presence=FakePresence(zone="couch"),
        )
        candidate = {
            "light_id": "2", "mode": "watching", "period": "night",
            "weather_class": "clear", "zone_at_time": "desk",
            "suggested_bri": 90, "sample_count": 5, "distinct_days": 3,
        }

        assert await service.emit_brightness_suggestion(candidate) is None

        service.set_brightness_suggestion_deps(presence=FakePresence(zone="desk"))
        assert await service.emit_brightness_suggestion(candidate) is not None

    @pytest.mark.asyncio
    async def test_emit_uses_authoritative_weather_not_lux_hysteresis(self, db_and_service):
        _, service, _, _ = db_and_service
        service.set_brightness_suggestion_deps(
            automation=FakeAutomation(weather="rain", lux_weather="clouds"),
        )
        candidate = {
            "light_id": "1", "mode": "working", "period": "day",
            "weather_class": "rain", "suggested_bri": 180,
            "sample_count": 5, "distinct_days": 3,
        }
        assert await service.emit_brightness_suggestion(candidate) is not None

    @pytest.mark.asyncio
    async def test_emit_rejects_missing_authoritative_weather(self, db_and_service):
        _, service, _, _ = db_and_service
        service.set_brightness_suggestion_deps(
            automation=FakeAutomation(weather=None, lux_weather="rain"),
        )
        candidate = {
            "light_id": "1", "mode": "working", "period": "day",
            "weather_class": "rain", "suggested_bri": 180,
            "sample_count": 5, "distinct_days": 3,
        }
        assert await service.emit_brightness_suggestion(candidate) is None

    @pytest.mark.asyncio
    async def test_emit_rejects_weather_mismatch_even_if_lux_matches(self, db_and_service):
        _, service, _, _ = db_and_service
        service.set_brightness_suggestion_deps(
            automation=FakeAutomation(weather="clear", lux_weather="rain"),
        )
        candidate = {
            "light_id": "1", "mode": "working", "period": "day",
            "weather_class": "rain", "suggested_bri": 180,
            "sample_count": 5, "distinct_days": 3,
        }
        assert await service.emit_brightness_suggestion(candidate) is None

    @pytest.mark.asyncio
    async def test_weather_any_candidate_is_weather_agnostic(self, db_and_service):
        _, service, _, _ = db_and_service
        service.set_brightness_suggestion_deps(
            automation=FakeAutomation(weather=None, lux_weather="rain"),
        )
        candidate = {
            "light_id": "1", "mode": "working", "period": "day",
            "weather_class": "any", "suggested_bri": 180,
            "sample_count": 5, "distinct_days": 3,
        }
        assert await service.emit_brightness_suggestion(candidate) is not None

    @pytest.mark.asyncio
    async def test_accept_expires_when_context_no_longer_matches(self, db_and_service):
        _, service, _, session_factory = db_and_service
        service.set_brightness_suggestion_deps(
            automation=FakeAutomation(mode="working", period="day", weather="rain"),
        )
        candidate = {
            "light_id": "1", "mode": "working", "period": "day",
            "weather_class": "rain", "suggested_bri": 180,
            "sample_count": 5, "distinct_days": 3,
        }
        emitted = await service.emit_brightness_suggestion(candidate)
        assert emitted is not None

        service.set_brightness_suggestion_deps(
            automation=FakeAutomation(mode="working", period="day", weather="clear"),
        )
        resolved = await service.accept_brightness_suggestion(emitted["id"], remote="test")

        assert resolved is not None
        assert resolved["status"] == "expired"
        history = await service.get_suggestion_history(status="expired", limit=10)
        row = next(r for r in history if r["id"] == emitted["id"])
        assert row["resolved_source"] == "context_mismatch:test"

    @pytest.mark.asyncio
    async def test_accept_succeeds_when_context_still_matches(self, db_and_service):
        _, service, _, _ = db_and_service
        service.set_brightness_suggestion_deps(
            automation=FakeAutomation(mode="working", period="day", weather="rain"),
        )
        candidate = {
            "light_id": "1", "mode": "working", "period": "day",
            "weather_class": "rain", "suggested_bri": 180,
            "sample_count": 5, "distinct_days": 3,
        }
        emitted = await service.emit_brightness_suggestion(candidate)
        assert emitted is not None

        resolved = await service.accept_brightness_suggestion(emitted["id"], remote="test")

        assert resolved is not None
        assert resolved["status"] == "accepted"
        assert resolved["payload"]["suggested_bri"] == 180

