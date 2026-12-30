"""No real files, credentials or network access required."""

import json
import sqlite3
import ssl
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
import pytest

from backend.services.night_mail.library import digest
from backend.services.pc_agent import night_mail_itinerary as reader
from backend.services.pc_agent import night_mail_sync as sync

SCAN = {"files": 1, "stays": [], "held": [], "warnings": []}
SEED = {"doc": {"edition": "window-2", "stays": [], "resume": None,
                "mix": {"music": 44, "effects": 40, "guide": 22, "receiver": 0, "muted": False},
                "marks": [], "links": {}, "holds": []}, "notes": {}}


def test_registration(monkeypatch):
    from backend.services.pc_agent import supervisor

    desk = SimpleNamespace(_agents={}, _server_url="http://192.168.86.210:8000")
    register = supervisor.AgentSupervisor._register_night_mail
    monkeypatch.setattr(supervisor, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.delenv("HOME_HUB_API_KEY", raising=False)
    register(desk)
    assert not desk._agents
    monkeypatch.setenv("HOME_HUB_API_KEY", "fixture")
    assert not sync.enabled("https://other.invalid")
    assert not sync.enabled("http://127.0.0.1:8000")
    with patch.object(Path, "is_file", return_value=False):
        assert not sync.enabled(desk._server_url)
    with patch.object(Path, "is_file", return_value=True):
        register(desk)
    assert desk._agents["night_mail"].target is sync.run_agent


def test_locked_transport_and_redacted_errors(monkeypatch, caplog):
    monkeypatch.setenv("HOME_HUB_API_KEY", "fixture")
    stop = Mock()
    stop.is_set.side_effect = [False, False, True]
    with patch.object(sync.httpx, "Client") as factory, patch.object(
        sync.Sync, "tick", side_effect=[OSError("sensitive"), None]
    ) as tick:
        sync.run_agent(stop)
    kwargs = factory.call_args.kwargs
    assert kwargs["base_url"] == "https://192.168.86.210:8443"
    assert kwargs["trust_env"] is False and kwargs["follow_redirects"] is False
    assert kwargs["verify"].verify_mode == ssl.CERT_REQUIRED
    assert kwargs["verify"].check_hostname
    assert kwargs["headers"] == {"X-API-Key": "fixture", "X-Night-Mail": "desktop-1"}
    assert tick.call_count == stop.wait.call_count == 2
    assert "pending" in caplog.text and "sensitive" not in caplog.text


def test_ack_retry_dedup_and_first_sync():
    worker = sync.Sync(Path("inbox"))
    sent = []
    outcomes = iter([307, 503, 202, 200, 200])

    def deliver(request):
        assert request.url == sync.ORIGIN + "/api/night-mail/sync"
        sent.append(json.loads(request.content))
        status = next(outcomes)
        return httpx.Response(status, json={"ok": status == 200})

    with (
        httpx.Client(base_url=sync.ORIGIN, transport=httpx.MockTransport(deliver)) as client,
        patch.object(sync, "_snapshot", return_value=["one"]) as snapshot,
        patch.object(reader, "scan", side_effect=[SCAN, SCAN, dict(SCAN, files=2)]) as scan,
        patch.object(sync, "_initial_book", return_value=SEED) as initial,
        patch.object(Path, "touch") as receipt,
    ):
        for failure in (httpx.HTTPStatusError, httpx.HTTPStatusError, ValueError):
            with pytest.raises(failure):
                worker.tick(client)
            receipt.assert_not_called()
        worker.tick(client)
        receipt.assert_called_once_with(exist_ok=False)
        worker.tick(client)
        snapshot.return_value = ["renamed"]
        worker.tick(client)
        snapshot.return_value = ["renamed", "two"]
        worker.tick(client)
        assert initial.call_count == 4
        assert scan.call_count == 3
    assert sent == [{"seed": SEED, "scan": SCAN}] * 4 + [{"scan": dict(SCAN, files=2)}]


def test_incomplete_copy_and_locked_file():
    worker = sync.Sync(Path("inbox"))
    client = Mock()
    client.post.return_value.json.return_value = {"ok": True}
    locked = dict(SCAN, warnings=[reader._UNREADABLE])
    with (
        patch.object(sync, "_snapshot", side_effect=[[1]] + [[2]] * 5),
        patch.object(reader, "scan", side_effect=[SCAN, locked, SCAN]),
        patch.object(sync, "_initial_book", return_value=None),
    ):
        worker.tick(client)
        client.post.assert_not_called()
        worker.tick(client)
        worker.tick(client)
    assert client.post.call_count == 2
    client.post.assert_called_with(sync.SYNC, json={"scan": SCAN})


@pytest.mark.parametrize("media", [True, False])
def test_seed_read_only_and_no_media(media):
    db = sqlite3.connect(":memory:")
    db.execute("create table mail(id)")
    db.execute("create table saves(rev,doc,sha)")
    raw = json.dumps(SEED["doc"])
    db.execute("insert into saves values(1,?,?)", (raw, digest(raw)))
    if media:
        db.execute("insert into mail values(1)")
    folder = Path.cwd()
    with (
        patch.object(Path, "exists", side_effect=[True, False, True, True]),
        patch.object(Path, "is_file", return_value=True),
        patch.object(sync, "_read_json", side_effect=[{"game": str(folder)}, {}]),
        patch.object(sync.sqlite3, "connect", return_value=db) as connect,
    ):
        assert sync._initial_book(folder) == (None if media else SEED)
        assert sync._initial_book(folder) is None  # Acknowledged by previous process.
        connect.assert_called_once()
        assert connect.call_args.args[0].endswith("?mode=ro")
