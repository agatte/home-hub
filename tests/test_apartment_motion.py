import asyncio
import sqlite3
import struct
import time
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api import apartment_motion, owner_session
from backend.main import app

_URL = "/api/owner/apartment-motion"
_VERSION = "a" * 64
_ORIGIN = "https://home.example"
_FETCH = {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "same-origin", "Sec-Fetch-Dest": "empty"}
_FRAME = {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "iframe"}
_CATALOG = '{"fps":30}'
_JPEG = b"\xff\xd8private-%d\xff\xd9"
_PNG = b"\x89PNG\r\n\x1a\nimage-%d"
_WEBP = b"RIFF\x00\x00\x00\x00WEBPimage-%d"


def _packet(*frames):
    offsets = [0]
    for frame in frames:
        offsets.append(offsets[-1] + len(frame))
    return struct.pack(f"<{len(offsets)}I", *offsets) + b"".join(frames)


def _verify_private(response):
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["cross-origin-resource-policy"] == "same-origin"
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.fixture
def motion(monkeypatch, tmp_path):
    package = tmp_path / "fixture.sqlite3"
    with closing(sqlite3.connect(package)) as db, db:
        db.executescript("""
            CREATE TABLE metadata(version TEXT, catalog TEXT);
            CREATE TABLE frames(id INTEGER PRIMARY KEY, data BLOB);
            CREATE TABLE fire(codec TEXT, block INTEGER, data BLOB, PRIMARY KEY(codec, block));
        """)
        db.execute("INSERT INTO metadata VALUES (?, ?)", (_VERSION, _CATALOG))
        db.executemany("INSERT INTO frames VALUES (?, ?)", [(1, _JPEG % 1), (9, _JPEG % 9)])
        db.executemany(
            "INSERT INTO fire VALUES (?, ?, ?)",
            [
                ("png", 14, _packet(*(_PNG % frame for frame in range(8)))),
                ("webp", 0, _packet(*(_WEBP % frame for frame in range(8)))),
            ],
        )
    monkeypatch.setattr(apartment_motion.settings, "HOME_HUB_APARTMENT_MOTION_FILE", str(package))
    monkeypatch.setattr(owner_session.settings, "HOME_HUB_OWNER_ALLOWED_ORIGINS", _ORIGIN)
    monkeypatch.setattr(owner_session, "SESSION_DB_PATH", tmp_path / "sessions.sqlite3")
    monkeypatch.setattr(owner_session, "_sessions", {"fixture-owner": time.monotonic() + 60})
    client = TestClient(app, base_url=_ORIGIN)
    client.cookies.set(owner_session.COOKIE, "fixture-owner")
    return client, package


def test_motion_owner_gets_exact_packaged_bytes(motion):
    client, package = motion
    manifest_before = package.stat().st_mtime_ns
    status = client.get(_URL, headers=_FETCH)
    assert status.status_code == 200
    assert status.json()["version"] == _VERSION
    assert status.json()["power"] == {}
    assert type(status.json()["now"]) is int

    catalog = client.get(f"{_URL}/{_VERSION}/catalog", headers=_FETCH)
    assert catalog.status_code == 200 and catalog.text == _CATALOG
    assert catalog.headers["content-type"] == "application/json"

    frames = client.get(f"{_URL}/{_VERSION}/frames/9,1,9", headers=_FETCH)
    assert frames.status_code == 200
    assert frames.content == _packet(_JPEG % 9, _JPEG % 1, _JPEG % 9)

    png = client.get(f"{_URL}/{_VERSION}/fire/png/14", headers=_FETCH)
    assert png.status_code == 200 and png.content == _packet(*(_PNG % frame for frame in range(8)))
    webp = client.get(f"{_URL}/{_VERSION}/fire/webp/0", headers=_FETCH)
    assert webp.status_code == 200 and webp.content == _packet(*(_WEBP % frame for frame in range(8)))
    for response in (status, catalog, frames, png, webp):
        _verify_private(response)

    assert package.stat().st_mtime_ns == manifest_before


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {**_FETCH, "Sec-Fetch-Site": "same-site"},
        {**_FETCH, "Sec-Fetch-Site": "cross-site"},
        _FRAME,
        {**_FETCH, "Host": "elsewhere.example"},
        {**_FETCH, "Origin": "https://elsewhere.example"},
        {**_FETCH, "Origin": "null"},
        {**_FETCH, "X-Forwarded-For": "127.0.0.1"},
        {**_FETCH, "X-Tunnel-Origin": "cloudflare"},
    ],
)
def test_motion_denies_invalid_context_before_opening_package(motion, monkeypatch, headers):
    client, _ = motion

    def unexpected():
        pytest.fail("An unauthorized request tried to open the package")

    monkeypatch.setattr(apartment_motion, "_package", unexpected)
    for suffix in ("", "/lighting", f"/{_VERSION}/catalog", f"/{_VERSION}/frames/1", f"/{_VERSION}/fire/webp/0"):
        response = client.get(_URL + suffix, headers=headers)
        assert response.status_code == 404
        _verify_private(response)


def test_asset_access_is_revoked_by_owner_lock(motion):
    client, _ = motion
    anonymous = TestClient(app, base_url=_ORIGIN)
    assert anonymous.get(_URL, headers=_FETCH).status_code == 404
    assert client.get(f"{_URL}/{_VERSION}/frames/1", headers=_FETCH).status_code == 200
    assert client.delete("/api/owner/session", headers={"Origin": _ORIGIN}).status_code == 200
    client.cookies.set(owner_session.COOKIE, "fixture-owner")
    denied = client.get(f"{_URL}/{_VERSION}/frames/1", headers=_FETCH)
    assert denied.status_code == 404
    _verify_private(denied)


def test_motion_guard_checks_session_on_event_loop_and_reads_assets_in_worker(motion, monkeypatch):
    client, _ = motion
    original_guard = apartment_motion.valid_same_origin_owner_read
    original_package = apartment_motion._package
    checked = []

    def check_session(request):
        assert asyncio.current_task() is not None
        checked.append("session")
        return original_guard(request)

    def open_package():
        with pytest.raises(RuntimeError, match="no running event loop"):
            asyncio.get_running_loop()
        checked.append("package")
        return original_package()

    monkeypatch.setattr(apartment_motion, "valid_same_origin_owner_read", check_session)
    monkeypatch.setattr(apartment_motion, "_package", open_package)
    response = client.get(f"{_URL}/{_VERSION}/frames/1", headers=_FETCH)
    assert response.status_code == 200
    assert checked == ["session", "package"]


def test_revoked_cold_owner_session_cannot_rehydrate_on_either_assets_route(motion, monkeypatch):
    client, package = motion
    walkthrough = package.with_name("walkthrough.html")
    walkthrough.write_text("<!doctype html><title>Private fixture</title>", encoding="utf-8")
    monkeypatch.setattr(owner_session.settings, "HOME_HUB_APARTMENT_WALKTHROUGH_FILE", str(walkthrough))
    token = "cold-persistent-owner"
    owner_session._persist_session(token, int(time.time()) + 60)
    assert token not in owner_session._sessions
    client.cookies.set(owner_session.COOKIE, token)
    assert client.delete("/api/owner/session", headers={"Origin": _ORIGIN}).status_code == 200

    client.cookies.set(owner_session.COOKIE, token)
    denied = client.get("/api/owner/apartment-walkthrough", headers=_FRAME)
    assert denied.status_code == 404
    assert denied.content == b""
    assert denied.headers["cache-control"] == "private, no-store"
    assert token not in owner_session._sessions

    for suffix in ("", "/lighting", f"/{_VERSION}/catalog", f"/{_VERSION}/frames/1", f"/{_VERSION}/fire/webp/0"):
        response = client.get(_URL + suffix, headers=_FETCH)
        assert response.status_code == 404
        _verify_private(response)
        assert token not in owner_session._sessions


@pytest.mark.parametrize("configured", ["", "fixture.sqlite3", "wrong.txt", "missing.sqlite3"])
def test_ineligible_package_falls_back(motion, monkeypatch, configured):
    client, package = motion
    if configured.startswith("wrong") or configured.startswith("missing"):
        configured = str(package.with_name(configured))
    monkeypatch.setattr(apartment_motion.settings, "HOME_HUB_APARTMENT_MOTION_FILE", configured)
    for suffix in ("", "/lighting", f"/{_VERSION}/catalog"):
        response = client.get(_URL + suffix, headers=_FETCH)
        assert response.status_code == 404
        _verify_private(response)


@pytest.mark.parametrize("asset", ["catalog", "frames/1", "fire/webp/0"])
def test_only_owner_can_detect_package_version_change(motion, asset):
    client, package = motion
    stale_url = f"{_URL}/{_VERSION}/{asset}"
    original = client.get(stale_url, headers=_FETCH)
    assert original.status_code == 200

    new_version = "b" * 64
    with closing(sqlite3.connect(package)) as db, db:
        db.execute("UPDATE metadata SET version = ?", (new_version,))

    conflict = client.get(stale_url, headers=_FETCH)
    assert conflict.status_code == 409
    _verify_private(conflict)
    assert new_version not in conflict.text

    anonymous = TestClient(app, base_url=_ORIGIN)
    denied = anonymous.get(stale_url, headers=_FETCH)
    assert denied.status_code == 404
    _verify_private(denied)
    assert client.get(_URL, headers=_FETCH).json()["version"] == new_version
    updated = client.get(f"{_URL}/{new_version}/{asset}", headers=_FETCH)
    assert updated.status_code == 200 and updated.content == original.content


@pytest.mark.parametrize(
    "suffix",
    [
        "/malformed/catalog",
        f"/{'B' * 64}/frames/1",
        f"/{'b' * 63}/fire/webp/0",
        f"/{_VERSION}/frames/0",
        f"/{_VERSION}/frames/01",
        f"/{_VERSION}/frames/1,",
        f"/{_VERSION}/frames/1,2,3,4,5,6,7",
        f"/{_VERSION}/frames/20001",
        f"/{_VERSION}/frames/20000",
        f"/{_VERSION}/frames/1%2F..%2F9",
        f"/{_VERSION}/fire/gif/0",
        f"/{_VERSION}/fire/png/00",
        f"/{_VERSION}/fire/png/15",
    ],
)
def test_invalid_or_missing_asset_selection(motion, suffix):
    client, _ = motion
    response = client.get(_URL + suffix, headers=_FETCH)
    assert response.status_code == 404
    # Canonical malformed asset selectors enter the motion router.
    if "%2F" not in suffix:
        _verify_private(response)


def test_package_rejects_ambiguous_or_unbounded_data(motion):
    client, package = motion
    with closing(sqlite3.connect(package)) as db, db:
        db.execute("UPDATE metadata SET catalog = ?", ("x" * (512 * 1024 + 1),))
        db.execute("INSERT INTO frames VALUES (10, ?)", (b"\xff\xd8" + b"x" * 1048576 + b"\xff\xd9",))
        db.execute("UPDATE fire SET data = ? WHERE codec = 'webp'", (b"x" * 64,))
    assert client.get(f"{_URL}/{_VERSION}/catalog", headers=_FETCH).status_code == 404
    assert client.get(f"{_URL}/{_VERSION}/frames/10,10,10", headers=_FETCH).status_code == 404
    assert client.get(f"{_URL}/{_VERSION}/fire/webp/0", headers=_FETCH).status_code == 404

    with closing(sqlite3.connect(package)) as db, db:
        db.execute("INSERT INTO metadata VALUES (?, ?)", (_VERSION, _CATALOG))
    assert client.get(_URL, headers=_FETCH).status_code == 404


def test_only_fresh_named_read_only_observations_are_reported(motion, monkeypatch):
    client, _ = motion
    now = 2_000_000
    monkeypatch.setattr(apartment_motion.time, "time_ns", lambda: now * 1_000_000)
    observations = {
        "desk": {"state": "off", "source": "display_agent", "observedAt": now - 8000, "extra": "private"},
        "cinema": {"state": "on", "source": "receiver", "observedAt": now - 8001},
        "some_other_device": {"state": "on", "source": "test", "observedAt": now},
    }
    monkeypatch.setitem(app.dependency_overrides, apartment_motion.read_apartment_power, lambda: observations)
    status = client.get(_URL, headers=_FETCH)
    assert status.json() == {
        "version": _VERSION,
        "now": now,
        "power": {"desk": {"state": "off", "source": "display_agent", "observedAt": now - 8000}},
    }

    for update in (
        {"state": "unknown"}, {"observedAt": now + 1},
        {"source": "contains private path"}, {"observedAt": str(now)},
    ):
        observations["cinema"] = {"state": "on", "source": "receiver", "observedAt": now, **update}
        assert "cinema" not in client.get(_URL, headers=_FETCH).json()["power"]
    observations["cinema"] = {"state": "on", "source": "receiver", "observedAt": now}
    assert client.get(_URL, headers=_FETCH).json()["power"]["cinema"] == observations["cinema"]

def test_invalid_power_snapshot_is_treated_as_unknown(motion, monkeypatch):
    client, _ = motion
    monkeypatch.setitem(app.dependency_overrides, apartment_motion.read_apartment_power, lambda: None)
    assert client.get(_URL, headers=_FETCH).json()["power"] == {}


def test_owner_activity_scene_is_minimal_and_independent_of_power(motion, monkeypatch, tmp_path):
    from datetime import datetime, timedelta, timezone

    from backend.api.routes import host
    from backend.services.presence_fusion import PresenceFusion, PresenceReading

    client, _ = motion
    report = {"observed_mode": "watching", "age_seconds": 2, "private": "never sent"}
    context = {
        "current_activity": "watching", "current_activity_source_key": "process:latitude",
        "current_activity_fresh": True, "process_observations_by_device": {"latitude": report},
    }
    engine = SimpleNamespace(house_state="home", host_return_hold_active=False, get_activity_context=lambda: context)
    presence = PresenceFusion()
    monkeypatch.setattr(app.state, "automation", engine, raising=False)
    monkeypatch.setattr(app.state, "presence", presence, raising=False)
    monkeypatch.setattr(app.state, "travel_armed", False, raising=False)
    monkeypatch.setattr(host, "STATE_FILE", tmp_path / "travel")
    monkeypatch.setattr(host, "RETURNING_HOME_STATE_FILE", tmp_path / "return")

    def check(scene, rest_mode=None):
        response = client.get(_URL, headers=_FETCH)
        _verify_private(response)
        expected = {"version": _VERSION, "now": response.json()["now"], "power": {}, "scene": scene}
        if rest_mode:
            expected["restMode"] = rest_mode
        assert response.json() == expected

    check("cinema")
    for key, value in (("current_activity_source_key", "process:desktop"),
                       ("current_activity_fresh", False), ("current_activity", "working")):
        with monkeypatch.context() as patch:
            patch.setitem(context, key, value)
            check("rest", "uncertain")
    report["observed_mode"] = "idle"
    check("rest", "uncertain")
    report["observed_mode"] = "watching"
    for age in (-1, None, True, 31):
        report["age_seconds"] = age
        check("rest", "uncertain")
    now = datetime.now(timezone.utc)
    presence.on_observation(PresenceReading("desktop", now - timedelta(seconds=10), face_present=True,
                                            detection_source="face", zone="desk"))
    check("rest", "uncertain")
    report["age_seconds"] = 2
    presence.on_observation(PresenceReading("desktop", now, face_present=True, detection_source="face", zone="desk"))
    check("desk")
    for key, value in (("house_state", "away"), ("house_state", "sleeping"), ("host_return_hold_active", True)):
        with monkeypatch.context() as patch:
            patch.setattr(engine, key, value)
            check("rest", "immediate")
    app.state.travel_armed = True
    check("rest", "immediate")
    app.state.travel_armed = False
    presence.on_observation(PresenceReading("desktop", now + timedelta(milliseconds=10), face_present=False))
    report["observed_mode"] = "idle"
    check("rest", "uncertain")
    presence.on_observation(PresenceReading("desktop", now + timedelta(milliseconds=20), face_present=False,
                                            detection_source="pose", zone="bed"))
    check("rest")
    host.RETURNING_HOME_STATE_FILE.touch()
    check("rest", "immediate")


@pytest.fixture
def hue_read(monkeypatch, tmp_path):
    from backend.api.routes import host
    from backend.services import desk_monitor

    engine = SimpleNamespace(house_state="away", host_return_hold_active=False)
    monkeypatch.setattr(app.state, "automation", engine, raising=False)
    monkeypatch.setattr(app.state, "travel_armed", False, raising=False)
    monkeypatch.setattr(host, "STATE_FILE", tmp_path / "travel")
    monkeypatch.setattr(host, "RETURNING_HOME_STATE_FILE", tmp_path / "return")
    report = {
        "fresh": True, "age_s": 0.125, "observed_at": "not included",
        "shade": {"available": True, "on": True, "brightness": 42.75,
                  "ct": 285, "points": ["#123456"], "id": "not included"},
        "glass": {"available": True, "on": True, "brightness": 37.2, "points": ["#FFF9DB"]},
        "gradient": {"available": True, "on": True, "brightness": 67.5,
                     "effect": "no_effect", "points": ["#FEFF89", "#FF7B95"]},
        "other": {"name": "not included"},
    }
    read = AsyncMock(return_value=report)
    monkeypatch.setattr(desk_monitor, "monitor_for", lambda state: SimpleNamespace(read_hue=read))
    return report, read, engine


def test_lighting_returns_only_three_observed_lamps(motion, hue_read):
    client, _ = motion
    report, read, _ = hue_read
    response = client.get(_URL + "/lighting", headers=_FETCH)
    _verify_private(response)
    assert response.json() == {"lighting": {"age_ms": 125, "lamps": {
        "shade": {"on": True, "brightness_pct": 42.75, "color": {"kind": "ct", "mirek": 285}},
        "glass": {"on": True, "brightness_pct": 37.2, "color": {"kind": "srgb", "stops": ["#FFF9DB"]}},
        "gradient": {"on": True, "brightness_pct": 67.5,
                     "color": {"kind": "srgb", "stops": ["#FEFF89", "#FF7B95"]}},
    }}}
    read.assert_awaited_once_with(app.state)
    assert [(route.path, route.methods) for route in apartment_motion.router.routes
            if route.path == _URL + "/lighting"] == [(_URL + "/lighting", {"GET"})]
    assert client.post(_URL + "/lighting", headers=_FETCH).status_code == 404
    read.assert_awaited_once_with(app.state)

    report["gradient"].update(effect="fire", ct=285)
    report["glass"]["on"] = False
    response = client.get(_URL + "/lighting", headers=_FETCH)
    lamps = response.json()["lighting"]["lamps"]
    assert lamps["gradient"] == {"on": True, "brightness_pct": 67.5, "color": {"kind": "fire"}}
    assert lamps["glass"] == {"on": False}

    report["gradient"].pop("effect")
    report["shade"]["available"] = False
    report["glass"].update(on=True, points=["#FFF9DB", "not a color"])
    lamps = client.get(_URL + "/lighting", headers=_FETCH).json()["lighting"]["lamps"]
    assert lamps == {
        "shade": None,
        "glass": {"on": True, "brightness_pct": 37.2, "color": None},
        "gradient": {"on": True, "brightness_pct": 67.5, "color": None},
    }


@pytest.mark.parametrize("override", [{"fresh": False}, {"age_s": 2}, {"age_s": -1},
                                      {"age_s": float("nan")}, {"age_s": True}])
def test_lighting_loss_or_staleness_returns_unknown(motion, hue_read, override):
    client, _ = motion
    report, _, _ = hue_read
    report.update(override)
    response = client.get(_URL + "/lighting", headers=_FETCH)
    assert response.status_code == 200 and response.json() == {"lighting": None}
    _verify_private(response)


def test_lighting_does_not_read_without_current_owner_package_or_during_hold(motion, hue_read):
    from backend.api.routes import host

    client, package = motion
    _, read, engine = hue_read
    anonymous = TestClient(app, base_url=_ORIGIN)
    assert anonymous.get(_URL + "/lighting", headers=_FETCH).status_code == 404

    app.state.travel_armed = True
    assert client.get(_URL + "/lighting", headers=_FETCH).json() == {"lighting": None}
    app.state.travel_armed = False
    engine.host_return_hold_active = True
    assert client.get(_URL + "/lighting", headers=_FETCH).json() == {"lighting": None}
    engine.host_return_hold_active = False
    host.RETURNING_HOME_STATE_FILE.touch()
    assert client.get(_URL + "/lighting", headers=_FETCH).json() == {"lighting": None}

    with closing(sqlite3.connect(package)) as db, db:
        db.execute("UPDATE metadata SET version = 'invalid'")
    response = client.get(_URL + "/lighting", headers=_FETCH)
    assert response.status_code == 404
    _verify_private(response)
    read.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["logout", "travel", "engine"])
async def test_lighting_read_rechecks_access_and_does_not_block_camera(motion, hue_read, change):
    report, read, _ = hue_read
    entered, release = asyncio.Event(), asyncio.Event()

    async def bridge_wait(state):
        assert state is app.state
        entered.set()
        await release.wait()
        return report

    read.side_effect = bridge_wait
    cookies = {owner_session.COOKIE: "fixture-owner"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url=_ORIGIN,
                                 cookies=cookies) as client:
        pending = asyncio.create_task(client.get(_URL + "/lighting", headers=_FETCH))
        try:
            await asyncio.wait_for(entered.wait(), 3)
            status = await asyncio.wait_for(client.get(_URL, headers=_FETCH), 3)
            assert status.status_code == 200 and status.json()["scene"] == "rest"
            assert "lighting" not in status.json() and not pending.done()
            if change == "logout":
                logout = await client.delete("/api/owner/session", headers={"Origin": _ORIGIN})
                assert logout.status_code == 200
            elif change == "travel":
                app.state.travel_armed = True
            else:
                app.state.automation = SimpleNamespace(host_return_hold_active=False)
        finally:
            release.set()
            result = await asyncio.wait_for(pending, 3)
    _verify_private(result)
    if change == "logout":
        assert result.status_code == 404 and "lighting" not in result.json()
    else:
        assert result.status_code == 200 and result.json() == {"lighting": None}
