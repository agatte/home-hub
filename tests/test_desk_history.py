"""Synthetic Desk history. All bridge traffic and SQLite rows stay in memory."""

import asyncio
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.api.routes import host
from backend.services import desk_history as history
from backend.services import desk_monitor
from tests import test_desk_monitor as monitor

room = monitor.room
rig = monitor.rig
UTC = timezone.utc
START = datetime(2026, 12, 20, 19, 30, tzinfo=UTC)
TICK = timedelta(seconds=5)


@pytest.fixture
def store(rig, monkeypatch):
    db = sqlite3.connect(":memory:", check_same_thread=False)
    service = history.DeskHistory(rig.app.state)

    @contextmanager
    def memory(*, write):
        yield db

    monkeypatch.setattr(service, "_open", memory)
    try:
        yield service, db
    finally:
        db.close()


async def test_sample_shares_monitor_and_keeps_actual_lamps_distinct_from_activity(rig, store):
    service, db = store
    monitor._desk(rig)
    await rig.engine.set_manual_override("gameday", source="gameday:auto")
    await monitor._activity(rig, "watching", foreground_kind="game", candidate_mode="gaming",
                            pending_mode="gaming", pending_dwell_age=36, foreground="private.exe",
                            title="private window", candidate_reason="private decision")
    assert not (await monitor._send(rig))["applied"]
    rig.primary["dimming"]["brightness"] = 11.81
    lamps = {row["id_v1"]: row for row in rig.rows}
    lamps["/lights/2"]["color_temperature"].update(mirek_valid=True, mirek=286)
    lamps["/lights/5"]["on"]["on"] = False
    lamps["/lights/5"]["dimming"]["brightness"] = 0
    before = (len(rig.calls), len(rig.bulbs))
    reads = rig.v2.light_resources.await_count
    sample, live = await asyncio.gather(service.sample(rig.app.state), monitor.read(rig))
    assert db.execute("SELECT count(*) FROM sqlite_master").fetchone() == (0,)
    captured = datetime.fromisoformat(sample["captured_at"])
    assert captured.tzinfo == UTC
    assert datetime.fromisoformat(sample["hue"]["observed_at"]) <= captured
    assert sample["room"] == live["room"] == {"mode": "gameday", "source": "schedule"}
    assert sample["desk"] == live["desk"] == {"mode": "watching", "qualified": True, "reason": "qualified"}
    assert sample["desktop"]["pending"] == "gaming"
    assert sample["desktop"]["pending_age_s"] == 36
    assert sample["desktop"]["committed"] == "watching"
    assert sample["screen"] == live["screen"]
    assert sample["screen"]["reason"] == "activity_mismatch"
    assert sample["hue"]["shade"]["ct"] == 286
    assert sample["hue"]["glass"]["on"] is False
    assert sample["hue"]["glass"]["brightness"] == 0
    assert sample["hue"]["gradient"] == live["hue"]["gradient"]
    assert sample["hue"]["gradient"]["brightness"] == 11.81
    assert "private" not in str(sample) and rig.link not in str(sample)
    service._record(rig.engine, sample)
    assert await service.history(captured, captured + TICK, 1) == [sample]
    assert (len(rig.calls), len(rig.bulbs)) == before
    assert rig.v2.light_resources.await_count == reads + 1


async def test_native_effect_is_bridge_evidence_only(rig, store):
    service, _ = store
    rig.primary["effects"]["status"] = "fire"
    sample = await service.sample(rig.app.state)
    lamp = sample["hue"]["gradient"]
    assert lamp["effect"] == "fire" and not lamp["points"] and lamp["ct"] is None
    service._record(rig.engine, sample)
    at = datetime.fromisoformat(sample["captured_at"])
    assert await service.history(at, at + TICK, 1) == [sample]
    lamp["effect"] = "private"
    assert "effect" not in history._project(sample)["hue"]["gradient"]
    assert not rig.calls


async def test_desktop_game_stays_fresh_across_physical_dropout(rig, store):
    service, db = store
    rig.engine._get_time_period = lambda now=None: "evening"
    monitor._desk(rig)
    await monitor._activity(rig, "gaming", foreground_kind="game", foreground="valheim.exe",
                            candidate_mode="gaming")
    assert (await monitor.read(rig))["desk"]["qualified"] is True
    # A person without a localized face cannot authorize a media frame.
    rig.app.state.presence.on_observation(monitor.PresenceReading(
        "desktop", datetime.now(UTC), face_present=True, detection_source="segmenter",
    ))
    assert "gradient_applied" not in await monitor._send(rig)
    before = len(rig.calls), len(rig.bulbs)
    sample = await service.sample(rig.app.state)
    live = await monitor.read(rig)
    assert sample["desktop"]["committed"] == "gaming" and sample["desktop"]["fresh"]
    assert sample["desktop"]["game"] == "valheim"
    assert sample["screen"]["reason"] == "gradient_not_admitted"
    assert sample["desk"] == live["desk"] == {
        "mode": None, "qualified": False, "reason": "desktop_person_only",
    }
    service._record(rig.engine, sample)
    at = datetime.fromisoformat(sample["captured_at"])
    monitor._desk(rig)
    assert (await monitor.read(rig))["desk"]["reason"] == "qualified"
    assert (await service.history(at, at + TICK, 1))[0]["desk"] == sample["desk"]
    legacy = {**sample, "desk": {"mode": None, "qualified": False}}
    db.execute("UPDATE desk_samples SET snapshot=?", (json.dumps(legacy),))
    db.commit()
    assert (await service.history(at, at + TICK, 1))[0]["desk"] == {
        "mode": None, "qualified": False, "reason": None,
    }
    assert (len(rig.calls), len(rig.bulbs)) == before


async def test_partial_and_missing_observations_preserve_explicit_unknown(rig, store):
    service, _ = store
    rig.registry._install(None)
    sample = await service.sample(rig.app.state)
    assert sample["hue"]["shade"]["available"]
    assert not sample["hue"]["gradient"]["available"]
    rig.tick += 5
    rig.v2.light_resources.side_effect = OSError("private URL")
    failed = await service.sample(rig.app.state)
    assert failed["hue"]["observed_at"] is None and not failed["hue"]["fresh"]
    assert "private" not in str(failed)
    for name in ("shade", "glass", "gradient"):
        assert failed["hue"][name] == {
            "available": False, "on": None, "brightness": None, "ct": None, "points": [],
        }
    assert failed["desktop"]["pending_age_s"] is None
    assert not rig.calls and not rig.bulbs


@pytest.mark.parametrize("name,fresh,foreground,expected", [
    ("valheim", True, "game", "valheim"), ("rust", True, "game", "rust"),
    ("league_of_legends", True, "game", "league_of_legends"),
    ("private.exe", True, "game", None), ("rust", False, "game", None),
    ("valheim", True, "media", None), (None, True, "game", None),
])
async def test_privacy_projection_on_capture_storage_and_read(
    rig, store, monkeypatch, name, fresh, foreground, expected,
):
    service, db = store
    state = rig.app.state
    raw = await service.sample(state)
    raw["room"].update(source="private URL", token="private token")
    raw["desk"].update(reason="private reason")
    raw["desktop"].update(foreground=foreground, fresh=fresh, game=name, title="private window")
    raw["screen"].update(fresh=True, swatches=["#FFFF00", "private"], reason="private reason")
    raw["hue"]["gradient"].update(points=["private"], enrollment_id=rig.link)
    raw["unknown_future_field"] = "private"
    monkeypatch.setattr(desk_monitor.monitor_for(state), "snapshot", lambda *_: raw)
    sample = await service.sample(state)
    assert sample["desktop"]["game"] == expected
    assert sample["screen"]["swatches"] == sample["hue"]["gradient"]["points"] == []
    assert "private" not in str(sample) and rig.link not in str(sample)
    service._record(rig.engine, raw)
    stored = db.execute("SELECT snapshot FROM desk_samples").fetchone()[0]
    assert "private" not in stored and rig.link not in stored
    db.execute("UPDATE desk_samples SET snapshot=?", (json.dumps(raw),))
    db.commit()
    at = datetime.fromisoformat(raw["captured_at"])
    result = await service.history(at, at + TICK, 1)
    assert "private" not in str(result) and rig.link not in str(result)
    assert result[0]["desktop"]["game"] == expected


def _hold(rig, monkeypatch, event):
    if event == "travel":
        rig.app.state.travel_armed = True
    elif event == "host":
        monkeypatch.setattr(rig.engine, "_host_return_hold", True)
    elif event == "engine":
        monkeypatch.setattr(rig.app.state, "automation", None)
    else:
        monkeypatch.setattr(host, event, SimpleNamespace(exists=lambda: True))


@pytest.mark.parametrize("event", [
    "travel", "host", "STATE_FILE", "RETURNING_HOME_STATE_FILE", "engine",
])
async def test_hold_blocks_pending_and_new_reads_as_well_as_recording(rig, monkeypatch, store, event):
    service, db = store
    state = rig.app.state
    initial = await service.sample(state)
    service._record(rig.engine, initial)
    rig.tick += 5

    async def suspend():
        _hold(rig, monkeypatch, event)

    rig.on_scan = suspend
    with pytest.raises(history.DeskHistoryUnavailable):
        await service.sample(state)
    with pytest.raises(history.DeskHistoryUnavailable):
        await service.sample(state)
    with pytest.raises(history.DeskHistoryUnavailable):
        await service.history(START, START + TICK, 1)
    with pytest.raises(history.DeskHistoryUnavailable):
        service._record(rig.engine, initial)
    assert rig.v2.light_resources.await_count == 2
    assert db.execute("SELECT COUNT(*) FROM desk_samples").fetchone() == (1,)


async def test_travel_while_store_is_busy_rolls_back_and_masks_query(rig, monkeypatch, store):
    service, db = store
    state = rig.app.state
    sample = await service.sample(state)
    at = datetime.fromisoformat(sample["captured_at"])
    service._record(rig.engine, sample)

    def start_travel(sql):
        if sql.lstrip().startswith(("INSERT INTO", "SELECT captured_at")):
            state.travel_armed = True

    db.set_trace_callback(start_travel)
    with pytest.raises(history.DeskHistoryUnavailable):
        service._record(rig.engine, {**sample, "captured_at": (at + TICK).isoformat()})
    assert db.execute("SELECT COUNT(*) FROM desk_samples").fetchone() == (1,)
    state.travel_armed = False
    with pytest.raises(history.DeskHistoryUnavailable):
        await service.history(at, at + TICK, 1)
    assert state.travel_armed
    db.set_trace_callback(None)
    state.travel_armed = False
    assert await service.history(at, at + TICK, 1) == [sample]


async def test_utc_half_open_newest_unique_and_bounded_across_gap(rig, store, monkeypatch):
    service, db = store
    monkeypatch.setattr(history, "_MAX_ROWS", 4)
    now = START
    monkeypatch.setattr(history, "_now", lambda: now)
    records = []
    for sec in (0, 5, 10, 25, 30, 35):
        now = START + timedelta(seconds=sec)
        record = await service.sample(rig.app.state)
        records.append(record)
        service._record(rig.engine, record)
        service._record(rig.engine, {**record, "room": {"mode": None, "source": None}})
    assert db.execute("SELECT COUNT(*) FROM desk_samples").fetchone() == (4,)
    assert await service.history(START, now + TICK, 720) == records[-4:]
    local = (START + TICK * 2).astimezone(timezone(timedelta(hours=-5)))
    assert await service.history(local, now, 3) == records[2:5]
    assert await service.history(START, now, 2) == records[3:5]
    assert await service.history(now, now, 1) == []
    now += timedelta(days=7)
    assert await service.history(START, now, 720) == records[-1:]
    now += timedelta(microseconds=1)
    assert await service.history(START, now, 720) == []
    service._record(rig.engine, await service.sample(rig.app.state))
    assert db.execute("SELECT COUNT(snapshot) FROM desk_samples").fetchone() == (1,)
    rig.v2.light_resources.assert_awaited_once()


@pytest.mark.parametrize("start,end,limit", [
    (START, START + TICK, 0), (START, START + TICK, 721), (START, START + TICK, True),
    (START, START + TICK, 1.0), (START, START.replace(tzinfo=None), 1),
    (START.replace(tzinfo=None), START + TICK, 1), (START + TICK, START, 1),
])
async def test_reject_invalid_bounds_before_any_io(rig, start, end, limit):
    with pytest.raises(ValueError):
        await history.DeskHistory(rig.app.state).history(start, end, limit)
    rig.v2.light_resources.assert_not_awaited()


async def test_missing_store_read_only_and_store_errors_redacted(rig, monkeypatch):
    path = Mock()
    path.exists.return_value = False
    service = history.DeskHistory(rig.app.state, path=path)
    now = history._now()
    connect = Mock(side_effect=sqlite3.OperationalError("private location"))
    monkeypatch.setattr(sqlite3, "connect", connect)
    assert await service.history(now - TICK, now, 1) == []
    connect.assert_not_called()
    path.exists.return_value = True
    path.absolute.return_value.as_uri.return_value = "file:///synthetic.db"
    with pytest.raises(history.DeskHistoryUnavailable) as failure:
        await service.history(now - TICK, now, 1)
    assert "private" not in str(failure.value)
    assert connect.call_args.args == ("file:///synthetic.db?mode=ro",)
    path.touch.assert_not_called()
    rig.v2.light_resources.assert_not_awaited()


async def test_collector_survives_gap_and_failure_without_catch_up_then_cancels(
    rig, store, monkeypatch,
):
    service, db = store
    state = rig.app.state
    state.travel_armed = True
    delays = []
    clock = SimpleNamespace(t=0.0)
    clock.time = lambda: clock.t
    monkeypatch.setattr(history, "_now", lambda: START + timedelta(seconds=clock.t))
    original = service._record

    def record(engine, sample, stopped):
        if len(delays) == 1:
            clock.t += 6
            raise sqlite3.OperationalError("busy")
        clock.t += 0.5
        original(engine, sample, stopped)

    async def sleep(seconds):
        delays.append(seconds)
        state.travel_armed = False
        clock.t += seconds
        rig.tick += seconds
        if len(delays) == 4:
            raise asyncio.CancelledError

    monkeypatch.setattr(service, "_record", record)
    monkeypatch.setattr(history, "asyncio", SimpleNamespace(**{
        **vars(asyncio), "get_running_loop": lambda: clock, "sleep": sleep,
    }))
    with pytest.raises(asyncio.CancelledError):
        await service.run(state)
    assert delays == [5, 5, 4.5, 4.5]
    assert db.execute("SELECT COUNT(*) FROM desk_samples").fetchone() == (2,)
    assert rig.v2.light_resources.await_count == 3
    assert not rig.calls and not rig.bulbs


async def test_cancellation_during_insert_rolls_back_and_drains_writer(rig, store):
    service, db = store
    sample = await service.sample(rig.app.state)
    service._record(rig.engine, sample)
    loop = asyncio.get_running_loop()
    entered, release = asyncio.Event(), Event()

    def block_insert(sql):
        if sql.lstrip().startswith("INSERT INTO"):
            loop.call_soon_threadsafe(entered.set)
            release.wait(timeout=3)

    db.set_trace_callback(block_insert)
    task = asyncio.create_task(service.run(rig.app.state))
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done()
    finally:
        if not task.cancelling():
            task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=3)
    assert not db.in_transaction
    assert db.execute("SELECT captured_at FROM desk_samples").fetchall() == [(sample["captured_at"],)]
