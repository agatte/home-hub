"""Private Desk monitor, through the real HTTP routes and in-memory Hue services."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from backend.api import guest_gateway, owner_session, tunnel_proxy
from backend.api.routes import automation, host
from backend.services import desk_monitor
from backend.services.automation_constants import SCREEN_SYNC_FRESH_SECONDS, SOURCE_STALE_SECONDS
from backend.services.presence_fusion import PresenceFusion, PresenceReading
from backend.services.screen_sync import ScreenSyncService
from tests import test_hue_fixtures as hue
from tests.conftest import MockWebSocketManager

room = hue.room
PATH = "/api/automation/desk-monitor"
SAMPLE = {
    "source": "desktop", "r": 1, "g": 2, "b": 3, "foreground_media": False,
    "desk_frame": {"activity": "gaming", "bands": [[10, 50, 91], [140, 10, 11]]},
}


@pytest.fixture
async def rig(room, monkeypatch):
    r = room
    r.app.include_router(automation.router)
    state = r.app.state
    state.hue_v2 = r.v2
    r.link = await r.enroll()
    r.v2.light_resources = AsyncMock(wraps=r.v2.light_resources)
    r.v1.discovery_inventory = AsyncMock(wraps=r.v1.discovery_inventory)
    r.tick = 100.0
    monkeypatch.setattr(desk_monitor, "monotonic", lambda: r.tick)
    monkeypatch.setattr(owner_session.settings, "HOME_HUB_SKILL_TOKEN", "test-skill")
    engine = r.engine
    engine._get_time_period = lambda now=None: "day"
    engine._ws_manager = MockWebSocketManager()
    state.presence = engine._presence_fusion = PresenceFusion()
    r.boundary.authority.bind_source_gate(state.presence.physical_source_acceptance_gate)
    state.screen_sync = engine._screen_sync = ScreenSyncService(r.v1, target_light_ids=["2", "5", "1", "3", "4"])
    state.screen_sync.set_lighting_authority_validator(r.boundary, engine.validate_screen_sync_lease)
    try:
        yield r
    finally:
        await engine.close()


async def read(r):
    response = await r.owner.get(PATH)
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"]
    assert response.headers["cross-origin-resource-policy"] == "same-origin"
    return response.json()


def test_read_is_outside_guest_and_tunnel_inventories():
    assert not guest_gateway._is_allowed_api("GET", PATH)
    assert not tunnel_proxy._is_allowed("GET", PATH)
    assert [(r.path, r.methods) for r in automation.router.routes if r.path == PATH] == [(PATH, {"GET"})]


@pytest.mark.parametrize("host_name", ["127.0.0.1", "192.168.1.12", "203.0.113.1"])
async def test_no_session_bypass_even_on_private_network(rig, host_name):
    transport = httpx.ASGITransport(app=rig.app, client=(host_name, 3001))
    async with httpx.AsyncClient(transport=transport, base_url=hue.ORIGIN) as client:
        for headers in ({}, {"X-API-Key": "invalid"}, {"cookie": "guest=dummy"}):
            assert (await client.get(PATH, headers=headers)).status_code == 401
        rig.v2.light_resources.assert_not_awaited()
        assert (await client.get(PATH, headers={"X-API-Key": "test-only-api"})).status_code == 200
        assert (await client.post(PATH, json={})).status_code == 405
    assert not rig.calls and not rig.bulbs


@pytest.mark.parametrize("header", [
    "X-Tunnel-Origin", "Forwarded", "X-Forwarded-For", "X-Forwarded-Proto", "X-Real-IP",
])
async def test_direct_only_even_with_credentials(rig, header):
    result = await rig.owner.get(PATH, headers={
        "X-API-Key": "test-only-api", "X-Skill-Token": "test-skill", header: "cloudflare",
    })
    assert result.status_code == 403
    rig.v2.light_resources.assert_not_awaited()


@pytest.mark.parametrize("event", ["logout", "travel", "returning", "owner_change"])
async def test_authorization_rechecked_after_hue_wait(rig, monkeypatch, event):
    async def revoke():
        if event == "logout":
            owner_session._sessions["owner"] = 0
        elif event == "travel":
            rig.app.state.travel_armed = True
        elif event == "returning":
            monkeypatch.setattr(host, "RETURNING_HOME_STATE_FILE", SimpleNamespace(exists=lambda: True))
        else:
            monkeypatch.setattr(owner_session.settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS", "https://other.invalid")

    rig.on_scan = revoke
    response = await rig.owner.get(PATH)
    assert response.status_code in (401, 403)
    assert "hue" not in response.json()
    assert (await rig.owner.get(PATH)).status_code in (401, 403)
    rig.v2.light_resources.assert_awaited_once()


async def test_inventory_projection_one_read_zero_writes_and_no_identifiers(rig):
    r = rig
    rows = {row["id_v1"]: row for row in r.rows}
    shade = rows["/lights/2"]
    shade["dimming"]["brightness"] = 90.94
    shade["color_temperature"].update(mirek_valid=True, mirek=286)
    glass = rows["/lights/5"]
    glass["on"]["on"] = False
    glass["dimming"]["brightness"] = 0
    r.primary["dimming"]["brightness"] = 11.81
    r.rows.reverse()
    before = r.engine._mode_transition_revision
    checkpoint = r.boundary.authority.issue("test", None)
    data = await read(r)
    assert data["desktop"]["age_s"] is None and data["screen"]["swatches"] == []
    assert data["screen"]["outcome"] is None and not data["screen"]["fresh"]
    lights = data["hue"]
    assert lights["fresh"] and datetime.fromisoformat(lights["observed_at"]).tzinfo
    assert lights["shade"] == dict(available=True, on=True, brightness=90.94, ct=286, points=[])
    assert lights["glass"] == dict(available=True, on=False, brightness=0, ct=None, points=["#FFF9DB"])
    assert lights["gradient"] == dict(
        available=True, on=True, brightness=11.81, ct=None, points=["#FEFF89", "#FF7B95"], effect="no_effect",
    )
    assert not any(private in str(data) for private in (
        r.link, hue.ID, hue.uid(28), "enrollment_id", "Bedroom Gradient", "uniqueid", "test-only-api",
    ))
    r.v2.light_resources.assert_awaited_once()
    r.v1.discovery_inventory.assert_not_awaited()
    assert not r.calls and not r.bulbs and r.engine._mode_transition_revision == before
    async with r.boundary.serialized():
        assert r.boundary.authority.valid(checkpoint)


async def test_start_to_start_throttle_coalesces_parallel_viewers(rig):
    async def latency():
        rig.tick += .21

    rig.on_scan = latency
    readings = await asyncio.gather(*(read(rig) for _ in range(12)))
    assert len({data["hue"]["observed_at"] for data in readings}) == 1
    rig.v2.light_resources.assert_awaited_once()
    rig.tick = 101.999
    assert (await read(rig))["hue"]["age_s"] == 1.789
    rig.v2.light_resources.assert_awaited_once()
    rig.tick = 102.0
    rig.primary["on"]["on"] = False
    assert (await read(rig))["hue"]["gradient"]["on"] is False
    assert rig.v2.light_resources.await_count == 2


@pytest.mark.parametrize("problem", ["error", "duplicate", "timeout", "reconnect", "no_pool"])
async def test_failed_or_ambiguous_read_discards_prior_state_and_throttles_failure(rig, problem):
    assert (await read(rig))["hue"]["fresh"]
    rig.tick += 2
    if problem == "error":
        rig.errors = [{"description": "private fixture error"}]
    elif problem == "duplicate":
        rig.rows.append(rig.rows[0])
    elif problem == "timeout":
        rig.v2.light_resources.side_effect = TimeoutError("private fixture error")
    elif problem == "reconnect":
        async def swap():
            rig.v2._connected = False
        rig.on_scan = swap
    else:
        rig.v2._connected = False
    for _ in range(2):
        status = await read(rig)
        lights = status["hue"]
        assert not lights["fresh"] and lights["observed_at"] is lights["age_s"] is None
        assert "private fixture error" not in str(status)
        for role in ("shade", "glass", "gradient"):
            assert lights[role] == dict(available=False, on=None, brightness=None, ct=None, points=[])
    assert rig.v2.light_resources.await_count == (1 if problem == "no_pool" else 2)
    assert not rig.calls and not rig.bulbs


@pytest.mark.parametrize("problem", ["missing", "replaced", "device", "capability", "power", "level", "unlinked"])
async def test_enrollment_exact_and_an_unavailable_lamp_does_not_mask_others(rig, problem):
    if problem == "missing":
        rig.rows = [row for row in rig.rows if row is not rig.primary]
    elif problem == "replaced":
        rig.primary["id"] = hue.uid(63)
    elif problem == "device":
        rig.primary["owner"]["rid"] = hue.uid(41)
    elif problem == "capability":
        rig.primary["gradient"]["points_capable"] = 3
    elif problem == "power":
        rig.primary["on"]["on"] = 1
    elif problem == "level":
        rig.primary["dimming"]["brightness"] = True
    else:
        rig.registry._install(None)
    lights = (await read(rig))["hue"]
    assert lights["shade"]["available"] and lights["glass"]["available"]
    assert lights["gradient"] == dict(available=False, on=None, brightness=None, ct=None, points=[])


@pytest.mark.parametrize("during", [True, False])
async def test_relink_invalidates_cached_and_inflight_read_without_new_bridge_call(rig, during):
    async def relink():
        link = rig.engine.bedroom_gradient_binding
        rig.registry._install(None)
        rig.registry._install(link)

    if during:
        rig.on_scan = relink
    else:
        assert (await read(rig))["hue"]["fresh"]
        await relink()
    assert not (await read(rig))["hue"]["gradient"]["available"]
    rig.v2.light_resources.assert_awaited_once()
    assert not rig.calls and not rig.bulbs


@pytest.mark.parametrize("face,source,zone,age,expected,reason", [
    (True, "face", "desk", 8, True, "qualified"),
    (True, None, "desk", -2, True, "qualified"),
    (True, "face", "desk", 8.000001, False, "desktop_not_fresh"),
    (True, "face", "desk", -2.000001, False, "desktop_not_fresh"),
    (False, None, "desk", 0, False, "desktop_no_face"),
    (None, None, "desk", 0, False, "desktop_unqualified"),
    (True, "segmenter", None, 0, False, "desktop_person_only"),
    (True, "face", None, 0, False, "desktop_unlocalized"),
    (True, None, None, 0, False, "desktop_unlocalized"),
    (False, "pose", "bed", 0, False, "desktop_other_zone"),
    (True, "pose", "desk", 0, False, "desktop_unqualified"),
])
def test_desk_reason_preserves_strict_qualification(monkeypatch, face, source, zone, age, expected, reason):
    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    monkeypatch.setattr(automation, "datetime", SimpleNamespace(now=lambda tz: now))
    presence = PresenceFusion(clock=SimpleNamespace(utc_now=lambda: now))
    presence.on_observation(PresenceReading(
        "desktop", now - timedelta(seconds=age), face_present=face,
        detection_source=source, zone=zone,
    ))
    qualified, label = automation._desktop_desk_status(presence)
    assert qualified is expected and label == reason
    assert desk_monitor.desk_reason(qualified, label) == reason
    assert automation._qualified_desktop_desk(presence) is expected


@pytest.mark.parametrize("offset,expected", [(-1, False), (1, False), (-9, True)])
def test_desk_reason_distinguishes_conflict_even_if_desktop_is_newer(offset, expected):
    now = datetime.now(timezone.utc)
    presence = PresenceFusion()
    presence.on_observation(PresenceReading(
        "desktop", now, face_present=True, detection_source="face", zone="desk",
    ))
    presence.on_observation(PresenceReading(
        "latitude", now + timedelta(seconds=offset), face_present=True,
        detection_source="yolo", zone="couch",
    ))
    assert automation._desktop_desk_status(presence) == (
        expected, "qualified" if expected else "zone_conflict",
    )
    assert automation._qualified_desktop_desk(presence) is expected


async def test_desk_reader_unavailable_is_distinct_from_missing_observation(rig):
    assert (await read(rig))["desk"] == {
        "qualified": False, "mode": None, "reason": "desktop_missing",
    }
    rig.app.state.presence = None
    assert (await read(rig))["desk"] == {
        "qualified": None, "mode": None, "reason": "presence_unavailable",
    }
    assert not automation._qualified_desktop_desk(None)
    assert not rig.calls and not rig.bulbs


def _desk(r):
    r.app.state.presence.on_observation(PresenceReading(
        "desktop", datetime.now(timezone.utc), face_present=True,
        face_confidence=.99, detection_source="face", zone="desk",
    ))


async def _activity(r, mode, **factors):
    data = {"source": "process", "mode": mode, "factors": [
        {"key": k, "value": v} for k, v in {"device": "desktop", **factors}.items()
    ]}
    result = await r.owner.post("/api/automation/activity", json=data)
    assert result.status_code == 200


async def _send(r, frame=SAMPLE):
    result = await r.owner.post("/api/automation/screen-color", json=frame)
    assert result.status_code == 200
    return result.json()


async def test_game_day_distinguishes_pending_game_mismatched_frame_and_current_readback(rig):
    r = rig
    _desk(r)
    await r.engine.set_manual_override("gameday", source="gameday:auto")
    await _activity(r, "watching", foreground_kind="game", candidate_mode="gaming",
                    pending_mode="gaming", pending_dwell_age=36, foreground="private.exe",
                    title="private window", candidate_reason="private decision")
    assert not (await _send(r))["applied"]
    r.primary["dimming"]["brightness"] = 11.81
    before = (len(r.calls), len(r.bulbs))
    status = await read(r)
    assert (len(r.calls), len(r.bulbs)) == before
    assert "private" not in str(status)
    assert status["room"] == {"mode": "gameday", "source": "schedule"}
    assert status["desk"] == {"mode": "watching", "qualified": True, "reason": "qualified"}
    desktop = status["desktop"]
    assert desktop["foreground"] == "game"
    assert desktop["pending"] == desktop["candidate"] == "gaming"
    assert desktop["committed"] == "watching" and desktop["pending_age_s"] == 36
    assert status["screen"] == {
        "activity": "gaming", "target": "watching", "outcome": "skipped",
        "reason": "activity_mismatch", "age_s": 0, "fresh": True,
        "swatches": ["#0A325B", "#8C0A0B"],
    }

    await _activity(r, "gaming", foreground_kind="game")
    assert (await _send(r))["gradient_applied"]
    status = await read(r)
    assert status["desk"]["mode"] == status["desktop"]["committed"] == "gaming"
    assert status["desktop"]["pending"] is None
    assert status["screen"]["outcome"] == "accepted"
    # The fake acknowledges the write but keeps reporting its earlier level.
    assert status["hue"]["gradient"]["brightness"] == 11.81
    assert r.calls[-1][1]["dimming"]["brightness"] >= 35


async def test_no_foreground_title_or_stale_palette_and_no_laptop_overwrite(rig):
    _desk(rig)
    await _activity(rig, "gaming", foreground_kind="private.exe", pending_mode="private",
                    candidate_mode="private", candidate_reason="private window")
    await _send(rig)
    before = await read(rig)
    assert "private" not in str(before)
    assert before["desktop"]["foreground"] is before["desktop"]["pending"] is None
    await _send(rig, {"source": "laptop", "r": 9, "g": 12, "b": 3})
    assert (await read(rig))["screen"] == before["screen"]
    rig.tick += SCREEN_SYNC_FRESH_SECONDS
    screen = (await read(rig))["screen"]
    assert screen["age_s"] == SCREEN_SYNC_FRESH_SECONDS and not screen["fresh"]
    assert screen["swatches"] == []
    now = rig.engine._now()
    rig.engine._now = lambda: now + timedelta(seconds=SOURCE_STALE_SECONDS + 1)
    assert not (await read(rig))["desktop"]["fresh"]


async def test_no_palette_and_protected_reports_are_not_gradient_success(rig):
    _desk(rig)
    await _activity(rig, "gaming")
    await _send(rig, {"r": 11, "g": 22, "b": 33, "foreground_media": False})
    screen = (await read(rig))["screen"]
    assert screen["outcome"] == "skipped" and screen["reason"] == "no_palette"
    rig.engine._enabled = False
    await _send(rig)
    assert (await read(rig))["screen"]["reason"] == "protected"


async def test_newer_frame_owns_the_result_if_older_request_finishes_last(rig, monkeypatch):
    entered, resume = asyncio.Event(), asyncio.Event()
    original = automation._apply_screen_color

    async def delayed(report, request, sample):
        if report.desk_frame:
            entered.set()
            await resume.wait()
            return {"gradient_applied": True}
        return await original(report, request, sample)

    monkeypatch.setattr(automation, "_apply_screen_color", delayed)
    task = asyncio.create_task(_send(rig))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        assert (await read(rig))["screen"]["outcome"] == "pending"
        await _send(rig, {"r": 2, "g": 4, "b": 8})
    finally:
        resume.set()
        await task
    screen = (await read(rig))["screen"]
    assert screen["swatches"] == [] and screen["reason"] == "no_palette"


@pytest.mark.parametrize(("name", "kind", "label"), [
    ("valheim.exe", "game", "valheim"),
    ("league of legends.exe", "game", "league_of_legends"),
    ("rustclient.exe", "game", "rust"),
    ("leagueclient.exe", "game", None),
    ("private.exe", "game", None),
    ("valheim.exe", "other", None),
])
async def test_only_known_foreground_game_categories_reach_history(rig, name, kind, label):
    await _activity(rig, "gaming", foreground_kind=kind, foreground=name)
    reading = await read(rig)
    assert reading["desktop"]["game"] == label
    assert name not in str(reading)
    await _activity(rig, "gaming", foreground_kind="other", matched_game_process=name)
    assert (await read(rig))["desktop"]["game"] is None
