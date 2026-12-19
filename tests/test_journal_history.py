"""Synthetic owner sessions and in-memory records only."""
import time
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.api import owner_session
from backend.api.routes import journal
from backend.models import LivingRoomDecisionRecord, SceneActivation
from backend.services import journal_history as history

ORIGIN = "https://home.example"
FETCH = {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "same-origin", "Sec-Fetch-Dest": "empty"}
STAMP = datetime(2026, 12, 19, 1, 30, 0, 123456, tzinfo=timezone.utc)
DAY = date(2026, 12, 18)
VERSION = "living_room_capability_snapshot.v1"


def checkpoint(stamp=STAMP, **overrides):
    snapshot = {
        "version": VERSION, "effective_mode": "working", "effective_source": "process",
        "decision_pipeline_health": {"status": "healthy", "freshness": "fresh"},
        "apartment_away": False, "sleeping_active": False,
        "manual_mode_override": {
            "present": False, "authoritative": True, "status": "healthy",
            "freshness": "not_applicable", "stale_fallback": False, "source": "secret",
        },
        "manual_light_override": {"active": True, "freshness": "not_applicable"},
        "living_room_presence": {"state": "secret"}, "current_activity": "secret",
        **overrides,
    }
    return LivingRoomDecisionRecord(
        evaluated_at=stamp, behavior="living_room_scene_curator_shadow_eligibility",
        outcome="safe_fallback", reason_codes=["secret"], snapshot_version=VERSION,
        snapshot=snapshot, decision={"private": "secret"}, semantic_fingerprint="secret",
    )


def scene(stamp, name, source="custom"):
    return SceneActivation(timestamp=stamp, scene_name=name, source=source, scene_id="secret")


@pytest.fixture
def session(db_engine, monkeypatch):
    factory = async_sessionmaker(db_engine)
    monkeypatch.setattr(history, "async_session", factory)
    return factory


async def seed(session, *records):
    async with session.begin() as db:
        db.add_all(records)


async def test_only_two_bounded_selects_no_raw_data_or_identifiers(session, db_engine):
    await seed(session, scene(STAMP, None, "api:secret"), scene(STAMP, "Sunset", "secret"),
               checkpoint(), checkpoint(STAMP + timedelta(seconds=1), effective_mode="away",
                                        apartment_away=True, effective_source="api:secret"))
    sql = []
    event.listen(db_engine.sync_engine, "before_cursor_execute",
                 lambda conn, cursor, statement, *args: sql.append(statement))
    result = await history.read_history(DAY, STAMP + timedelta(seconds=2))
    assert len(sql) == 2 and all(q.startswith("SELECT ") and "LIMIT" in q for q in sql)
    assert "secret" not in str(result)
    assert result["scenes"] == {"truncated": False, "items": [
        {"timestamp": STAMP.isoformat(), "name": "Sunset", "source": None},
        {"timestamp": STAMP.isoformat(), "name": None, "source": "api"},
    ]}
    away, working = result["checkpoints"]["items"]
    assert away["state"] == dict(house="away", activity=None, source=None,
                                 mode_override=False, light_override=True)
    assert working == {"timestamp": STAMP.isoformat(), "state": dict(
        house="home", activity="working", source="process", mode_override=False, light_override=True,
    )}


@pytest.mark.parametrize(("day", "start", "hours"), [
    (date(2026, 3, 8), 5, 23), (date(2026, 11, 1), 4, 25),
])
async def test_local_calendar_includes_both_fall_hours_and_excludes_next_midnight(session, day, start, hours):
    first = datetime(day.year, day.month, day.day, start, tzinfo=timezone.utc)
    end = first + timedelta(hours=hours)
    delta = timedelta(microseconds=1)
    times = [first - delta, first, first + timedelta(minutes=90),
             first + timedelta(minutes=150), end - delta, end]
    await seed(session, *(checkpoint(t) for t in times), *(scene(t, "Synthetic") for t in times))
    result = await history.read_history(day, end)
    for key in ["scenes", "checkpoints"]:
        assert [row["timestamp"] for row in result[key]["items"]] == [
            t.isoformat() for t in reversed(times[1:-1])
        ]


async def test_independent_caps_stable_ties_and_future_exclusion(session, monkeypatch):
    monkeypatch.setattr(history, "_SCENE_LIMIT", 2)
    monkeypatch.setattr(history, "_CHECKPOINT_LIMIT", 1)
    earlier = STAMP - timedelta(microseconds=1)
    await seed(session, scene(earlier, "A"), *(scene(STAMP, name) for name in ["B", "C"]),
               scene(STAMP + timedelta(microseconds=1), "Future"), checkpoint(earlier),
               checkpoint(effective_mode="sleeping", sleeping_active=True))
    result = await history.read_history(DAY, STAMP)
    assert result["scenes"]["truncated"] and result["checkpoints"]["truncated"]
    assert [item["name"] for item in result["scenes"]["items"]] == ["C", "B"]
    assert result["checkpoints"]["items"][0]["state"]["house"] == "sleeping"


async def test_caps_never_select_one_winner_from_a_split_tie(session, monkeypatch):
    monkeypatch.setattr(history, "_SCENE_LIMIT", 2)
    monkeypatch.setattr(history, "_CHECKPOINT_LIMIT", 1)
    later = STAMP + timedelta(microseconds=1)
    await seed(session, scene(STAMP, "A"), scene(STAMP, "B"), scene(later, "C"),
               checkpoint(), checkpoint(effective_mode="sleeping", sleeping_active=True))
    result = await history.read_history(DAY, later)
    assert result["checkpoints"] == {"truncated": True, "items": []}
    assert result["scenes"]["truncated"]
    assert [item["name"] for item in result["scenes"]["items"]] == ["C"]


async def test_stale_disabled_contradictory_unknown_and_malformed_break_the_record(session, db_engine):
    invalid = [
        {"apartment_away": 0}, {"sleeping_active": None}, {"effective_mode": "idle"},
        {"effective_mode": "sleeping"}, {"effective_mode": "away", "apartment_away": 1},
        {"apartment_away": True, "effective_mode": "away", "sleeping_active": 0},
        {"apartment_away": True}, {"effective_mode": "winding_down"}, {"version": "v2"},
        {"decision_pipeline_health": {"status": "healthy", "freshness": "stale"}},
        {"decision_pipeline_health": {"status": "disabled", "freshness": "fresh"}},
        {"decision_pipeline_health": {"status": "degraded", "freshness": "fresh"}},
    ]
    fallback = checkpoint()
    fallback.snapshot.pop("sleeping_active")
    wrong_version = checkpoint()
    wrong_version.snapshot_version = "v2"
    await seed(session, checkpoint(), fallback, wrong_version, *(checkpoint(**row) for row in invalid))
    async with db_engine.begin() as conn:
        await conn.exec_driver_sql("UPDATE living_room_decision_records SET snapshot='{' WHERE id=1")
    rows = (await history.read_history(DAY, STAMP))["checkpoints"]["items"]
    assert len(rows) == len(invalid) + 3
    assert all(row == {"timestamp": STAMP.isoformat(), "state": None} for row in rows)


async def test_mode_and_light_flags_require_real_json_booleans_and_usable_evidence(session):
    records = [checkpoint() for _ in range(4)]
    mode, light = "manual_mode_override", "manual_light_override"
    records[0].snapshot[mode]["present"] = True
    records[0].snapshot[light]["active"] = False
    records[1].snapshot[mode]["present"] = 1
    records[1].snapshot[light]["active"] = 0
    records[2].snapshot[mode]["stale_fallback"] = True
    records[2].snapshot[light]["freshness"] = "stale"
    records[3].snapshot.pop(mode)
    records[3].snapshot.pop(light)
    await seed(session, *records)
    result = await history.read_history(DAY, STAMP)
    assert [(row["state"]["mode_override"], row["state"]["light_override"])
            for row in result["checkpoints"]["items"]] == [(None, None)] * 3 + [(True, False)]


async def test_existing_owner_guard_no_store_window_and_revocation(monkeypatch):
    app = FastAPI()
    app.include_router(journal.router)
    monkeypatch.setattr(owner_session.settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS", ORIGIN)
    monkeypatch.setattr(owner_session, "_sessions", {"fixture": time.monotonic() + 120})
    reads = []
    revoke = False

    async def read(day, now):
        reads.append(day)
        if revoke:
            owner_session._sessions["fixture"] = 0
        return {"limited": "private"}

    monkeypatch.setattr(journal, "read_history", read)
    today = datetime.now(history.TZ).date()
    url = f"/api/journal/history/{today}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN) as client:
        assert (await client.get(url, headers=FETCH)).status_code == 403
        client.cookies.set(owner_session.COOKIE, "fixture")
        for headers in [
            {}, {**FETCH, "Sec-Fetch-Site": "cross-site"}, {**FETCH, "Sec-Fetch-Dest": "iframe"},
            {**FETCH, "Sec-Fetch-Mode": "navigate"}, {**FETCH, "Origin": "https://other.example"},
            {**FETCH, "X-Tunnel-Origin": "cloudflare"}, {**FETCH, "X-Forwarded-For": "192.0.2.1"},
        ]:
            response = await client.get(url, headers=headers)
            assert response.status_code == 403 and "private" not in response.text
            assert response.headers["cache-control"] == "private, no-store"
        for day in [today + timedelta(days=1), today - timedelta(days=7), "bad", "20261218"]:
            response = await client.get(f"/api/journal/history/{day}", headers=FETCH)
            assert response.status_code == 400
        assert not reads
        response = await client.get(f"/api/journal/history/{today - timedelta(days=6)}", headers=FETCH)
        assert response.status_code == 200 and response.json() == {"limited": "private"}
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["cross-origin-resource-policy"] == "same-origin"
        revoke = True
        response = await client.get(url, headers=FETCH)
        assert response.status_code == 403 and "private" not in response.text
        assert (await client.post(url, headers=FETCH)).status_code == 405
        assert len(reads) == 2


@pytest.mark.parametrize(("mode", "source", "category", "flag"), [
    ("relax", "physical_context_relax", "automatic_relax", False),
    ("gameday", "gameday:auto", "game_schedule", True),
    ("pregameday", "gameday:auto:pregame", "game_schedule", True),
    ("pregameday", "gameday:auto:synthetic:pregame", "game_test", True),
    ("social", "guest", "guest", True),
    ("working", "api:secret", "override", True),
    ("away", "api:awake", None, True),
    ("away", "api:asleep", None, True),
])
async def test_producer_to_journal_preserves_gate_without_claiming_person(session, mode, source, category, flag):
    from backend.services.living_room_context import (
        LivingRoomDecisionGate, LivingRoomDecisionRecorder, LivingRoomSnapshotBuilder,
    )

    held = ("sleeping" if source == "api:asleep" else "working") if mode == "away" else mode
    builder = LivingRoomSnapshotBuilder(
        latitude_configured=lambda: False, camera_status=dict, presence_sources=dict,
        living_room_lux=dict, hue_status=dict, weather_status=dict, sonos_status=dict,
        activity_context=lambda: {"effective_mode": mode, "effective_source": "manual"},
        policy_context=lambda: {
            "manual_mode_active": True, "manual_mode_source": source, "manual_mode": held,
            "apartment_away": mode == "away", "sleeping_active": held == "sleeping",
        },
        ownership_context=dict, pipeline_status=lambda: {"enabled": True}, mood_status=dict,
    )
    gate = LivingRoomDecisionGate(builder, LivingRoomDecisionRecorder(session))
    envelope = await gate.evaluate()
    when = datetime.fromisoformat(envelope.snapshot.evaluated_at)
    await seed(session, scene(when, "Guest preset", "guest"))
    result = await history.read_history(when.astimezone(history.TZ).date(), when)
    assert "secret" not in str(result)
    assert result["scenes"]["items"][0]["source"] == "guest"
    assert result["checkpoints"]["items"][0]["state"] == dict(
        house="away" if mode == "away" else "home", activity=None if mode == "away" else mode,
        source=category, mode_override=flag, light_override=False,
    )
