"""One synthetic scheduled session, through the real recorder and both consumers."""
import asyncio
import hashlib
from datetime import datetime, timedelta, timezone

import httpx

from backend import bootstrap
from backend.api import desk_diagnostics as api
from backend.api.routes import journal
from backend.services.desk_history import DeskHistory
from tests import test_desk_monitor as desk

room = desk.room
rig = desk.rig


async def test_game_day_history_without_an_open_monitor(rig, monkeypatch, tmp_path):
    app = rig.app
    app.include_router(api.router)
    app.include_router(journal.router)
    token = "A" * 43
    verifier = hashlib.sha256(token.encode()).hexdigest()
    for key, value in {
        "HOME_HUB_SERVER_TLS_HOST": "192.0.2.1", "HOME_HUB_SERVER_TLS_PORT": 8443,
        "HOME_HUB_SERVER_TLS_CERTFILE": "example", "HOME_HUB_SERVER_TLS_KEYFILE": "example",
        "HOME_HUB_DESK_HISTORY_ENABLED": True, "HOME_HUB_DESK_READ_SHA256": verifier,
    }.items():
        monkeypatch.setattr(api.settings, key, value)
    desk._desk(rig)
    await rig.engine.set_manual_override("gameday", source="gameday:auto")
    await desk._activity(rig, "gaming", foreground_kind="game", foreground="valheim.exe",
                         title="never retain this")
    assert (await desk._send(rig))["gradient_applied"]
    writes = len(rig.calls), len(rig.bulbs)
    start = datetime.now(timezone.utc) - timedelta(seconds=1)
    recorder = DeskHistory(app.state, path=tmp_path / "history.sqlite3")
    app.state.desk_history = recorder
    # The new SQLite file can exist before its first schema transaction commits.
    saved_once = asyncio.Event()
    save = recorder._save

    async def signal_save(engine, snapshot):
        await save(engine, snapshot)
        saved_once.set()

    monkeypatch.setattr(recorder, "_save", signal_save)
    task = asyncio.create_task(recorder.run(app.state))
    try:
        await asyncio.wait_for(saved_once.wait(), timeout=8)
        end = datetime.now(timezone.utc)
        assert await recorder.history(start, end, 1)
        transport = httpx.ASGITransport(app=app)
        route = "/api/diagnostics/desk/"
        async with httpx.AsyncClient(transport=transport, base_url="https://192.0.2.1:8443",
                                     headers={"Authorization": "Bearer " + token}) as reader:
            live = await reader.get(route + "live")
            assert live.status_code == 200
            assert live.json()["desktop"]["game"] == "valheim"
            query = {"start": start.isoformat(), "end": end.isoformat(), "limit": 1}
            saved = await reader.get(route + "history", params=query)
            assert saved.status_code == 200
            assert "never retain this" not in saved.text and "valheim.exe" not in saved.text
            snapshot, = saved.json()["snapshots"]
            assert snapshot["room"]["mode"] == "gameday"
            assert snapshot["desk"]["mode"] == "gaming"
            assert snapshot["screen"]["outcome"] == "accepted"
            assert snapshot["hue"]["fresh"]
            cursor = datetime.fromisoformat(snapshot["captured_at"])
            day = cursor.astimezone(journal.TZ).date()
            path = f"/api/journal/history/{day}/desk"
            params = {"at": cursor.isoformat()}
            assert (await reader.get(path, params=params)).status_code == 403
            response = await rig.owner.get(path, params=params)
            assert response.status_code == 200
            sample = response.json()["sample"]
            assert sample["captured_at"] == snapshot["captured_at"]
            assert sample["desktop"]["game"] == "valheim"
            for key in ("shade", "glass", "gradient"):
                assert sample["hue"][key]["brightness"] == snapshot["hue"][key]["brightness"]
            assert (len(rig.calls), len(rig.bulbs)) == writes
    finally:
        await bootstrap._stop_desk_history(app.state, task)
