import asyncio
import io
import json
import sqlite3
import ssl
import sys
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, current_thread
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend import models
from backend.services import apple_music_lastfm_recent_source as reader
from scripts import preview_lastfm_recommendations as pilot

ACCOUNT = "synthetic_account"
KEY = "8d" * 16
PRIVATE_TITLE = "Personal History Title"
PRIVATE_SEED = "Private Seed One"
SECOND_SEED = "Private Seed Two"
BASELINE_SEED = "Private Imported Seed"
ARTIST = "Public Candidate"
TRACK = "Public Catalog Track"


@pytest.fixture
def snapshot(tmp_path):
    path = tmp_path / "offline snapshot #1.sqlite"
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as conn:
        models.Base.metadata.create_all(conn, tables=[model.__table__ for model in pilot.TABLES])
    with Session(engine) as session:
        session.add(models.TasteProfile(
            genre_distribution={}, mode_genre_map={"gaming": ["rock"]},
            top_artists=[{"name": BASELINE_SEED, "genres": ["rock"]}],
            import_track_count=5, import_artist_count=1, last_import_at=datetime.now(timezone.utc),
        ))
        session.add(models.MusicFeedbackEvent(
            client_event_id="reject-track", action="not_for_me", target_kind="track",
            artist_name=ARTIST, target_track_name="Rejected Track", provider="itunes_search",
            provider_id="22", mode="gaming", source="fixture",
        ))
        session.add(models.MusicApprovalEvent(
            client_event_id="revoke-track", action="revoke", provider="itunes_search",
            provider_id="23", media_type="track", title="Revoked Track", source="fixture",
        ))
        session.commit()
    engine.dispose()
    return path


def history_row(artist, *, age=40, now_playing=False):
    return {
        "artist": {"#text": artist}, "name": PRIVATE_TITLE,
        "date": {"uts": str(int(time.time()) - age)},
        "@attr": {"nowplaying": "true" if now_playing else "false"},
    }


class Response(io.BytesIO):
    status = 200


@pytest.fixture
def mocked_providers(monkeypatch, provider_delays):
    class Opener:
        requests = []
        setups = []
        page = [
            history_row("Now Playing Seed", now_playing=True),
            history_row("Expired Seed", age=7 * 86400 + 60),
            history_row(BASELINE_SEED, age=20), history_row(PRIVATE_SEED, age=30),
            history_row(SECOND_SEED, age=40), history_row("Over Seed Limit", age=50),
        ]
        similar = [ARTIST, PRIVATE_SEED, PRIVATE_TITLE, BASELINE_SEED]
        failure = None
        setup_callback = None
        open_callback = None
        catalog_artists = {ARTIST}

        def open(self, request, *, timeout):
            url = urlsplit(request.full_url)
            params = {key: values[0] for key, values in parse_qs(url.query).items()}
            self.requests.append((url.scheme, url.netloc, url.path, params, timeout))
            if self.open_callback:
                self.open_callback(params)
            if self.failure:
                raise self.failure
            if params.get("method") == "user.getrecenttracks":
                data = {"recenttracks": {"@attr": {"user": ACCOUNT, "page": "1"},
                                         "track": self.page}}
            elif params.get("method") == "artist.getsimilar":
                data = {"similarartists": {"artist": [
                    {"name": name, "match": "0.97"} for name in self.similar
                ]}}
            elif params["term"] in self.catalog_artists:
                data = {"results": [
                    {"artistName": artist, "trackName": title, "trackId": identifier}
                    for artist, title, identifier in [
                        ("Wrong Artist", "Wrong Artist Track", 99),
                        (ARTIST, TRACK, 21),
                        (ARTIST, "Rejected Track", 22),
                        (ARTIST, "Revoked Track", 23),
                    ]
                ]}
            else:
                data = {"results": []}
            return Response(json.dumps(data).encode())

    opener = Opener()

    def build(*handlers):
        opener.setups.append(handlers)
        if opener.setup_callback:
            opener.setup_callback()
        return opener

    monkeypatch.setattr(reader, "build_opener", build)
    return opener


def terminal(monkeypatch, snapshot, *, mode="gaming", consent="PREVIEW", argv=None, hidden=None):
    monkeypatch.setattr(sys, "argv", argv if argv is not None else ["preview"])
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        monkeypatch.setattr(stream, "isatty", lambda: True)
    answers = iter((str(snapshot), ACCOUNT, mode, consent))
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))
    monkeypatch.setattr(pilot.getpass, "getpass", hidden or (lambda _prompt: KEY))
    return pilot.main()


def test_terminal_preview_uses_canonical_database_and_only_confirmed_queries(
    snapshot, mocked_providers, monkeypatch, capsys, caplog,
):
    original = snapshot.read_bytes()
    check_snapshot = pilot._check_snapshot
    integrity_checks = []

    async def check(engine, *args):
        @event.listens_for(engine.sync_engine, "before_cursor_execute")
        def record_check(_conn, _cursor, sql, _params, _context, _many):
            if "quick_check" in sql:
                integrity_checks.append(sql)

        if sys.platform == "win32":
            with pytest.raises(PermissionError), snapshot.open("r+b"):
                pytest.fail("snapshot writer was allowed")
        async with engine.connect() as conn:
            assert (await conn.exec_driver_sql("PRAGMA query_only")).scalar() == 1
            assert (await conn.exec_driver_sql("PRAGMA journal_mode")).scalar() == "delete"
            with pytest.raises(OperationalError, match="readonly"):
                await conn.exec_driver_sql("DELETE FROM taste_profile")
            await conn.exec_driver_sql("PRAGMA query_only=OFF")
            with pytest.raises(OperationalError, match="readonly"):
                await conn.exec_driver_sql("DELETE FROM taste_profile")
        await check_snapshot(engine, *args)

    monkeypatch.setattr(pilot, "_check_snapshot", check)
    assert terminal(monkeypatch, snapshot) == 0
    stdout, stderr = capsys.readouterr()
    assert pilot.LABEL in stdout
    assert f"{ARTIST} | {TRACK} [iTunes 21, score " in stdout
    assert "50 completed" in stdout and "last seven days" in stdout
    assert "two seed artist" in stdout and "eight derived artist" in stdout
    for sensitive in (ACCOUNT, KEY, PRIVATE_TITLE, PRIVATE_SEED, BASELINE_SEED,
                      "Wrong Artist Track", "Rejected Track", "Revoked Track", str(snapshot)):
        assert sensitive not in stdout + stderr + caplog.text
    recent, similar, catalog = mocked_providers.requests
    assert recent == (
        "https", "ws.audioscrobbler.com", "/2.0/",
        {"method": "user.getrecenttracks", "user": ACCOUNT, "api_key": KEY,
         "limit": "50", "page": "1", "format": "json"}, 12,
    )
    assert similar[:3] == recent[:3]
    assert similar[3] == {
        "method": "artist.getsimilar", "artist": PRIVATE_SEED, "limit": "8",
        "api_key": KEY, "format": "json",
    }
    assert catalog == (
        "https", "itunes.apple.com", "/search",
        {"term": ARTIST, "media": "music", "entity": "song", "limit": "9"}, 12,
    )
    assert all(isinstance(handlers[0], reader.ProxyHandler) and not handlers[0].proxies
               for handlers in mocked_providers.setups)
    assert integrity_checks == [
        f"PRAGMA main.quick_check('{model.__tablename__}')" for model in pilot.TABLES
    ]
    assert snapshot.read_bytes() == original
    assert list(snapshot.parent.iterdir()) == [snapshot]


async def test_snapshot_uri_bypasses_engine_url_decoding(snapshot, mocked_providers, monkeypatch):
    create_async_engine = pilot.create_async_engine

    def decode_engine_url(url, **kwargs):
        return create_async_engine(unquote(url), **kwargs)

    monkeypatch.setattr(pilot, "create_async_engine", decode_engine_url)
    try:
        result = await pilot._run(str(snapshot), ACCOUNT, KEY, "gaming")
    except Exception as exc:
        pytest.fail(
            f"Synthetic preview failed before completion ({type(exc).__name__})", pytrace=False,
        )
    assert result == 0
    assert len(mocked_providers.requests) == 3


def test_preview_tls_ignores_environment_overrides(snapshot, mocked_providers, monkeypatch):
    key_log = snapshot.parent / "tls-keylog.txt"
    ca_file = snapshot.parent / "override.pem"
    ca_dir = snapshot.parent / "override-certs"
    ca_file.write_text("disposable invalid trust override", encoding="ascii")
    ca_dir.mkdir()
    for name, value in {
        "SSLKEYLOGFILE": str(key_log), "SSL_CERT_FILE": str(ca_file),
        "SSL_CERT_DIR": str(ca_dir), "REQUESTS_CA_BUNDLE": str(ca_file),
        "HTTPS_PROXY": "http://unused.invalid:8080", "ALL_PROXY": "http://unused.invalid:8080",
    }.items():
        monkeypatch.setenv(name, value)

    loads = []
    load_verify_locations = ssl.SSLContext.load_verify_locations

    def track_load(context, cafile=None, capath=None, cadata=None):
        loads.append((cafile, capath))
        return load_verify_locations(context, cafile, capath, cadata)

    def forbid_default_trust(_context):
        pytest.fail("preview used OpenSSL's environment-aware trust loader")

    def forbid_httpx(*_args, **_kwargs):
        pytest.fail("seeded-only preview constructed an HTTPX client")

    monkeypatch.setattr(ssl.SSLContext, "load_verify_locations", track_load)
    monkeypatch.setattr(ssl.SSLContext, "set_default_verify_paths", forbid_default_trust)
    monkeypatch.setattr("httpx.AsyncClient", forbid_httpx)
    assert terminal(monkeypatch, snapshot) == 0
    assert len(mocked_providers.requests) == 3
    for proxy, https, _redirect in mocked_providers.setups:
        assert isinstance(proxy, reader.ProxyHandler) and proxy.proxies == {}
        assert isinstance(https, reader.HTTPSHandler)
        assert https._context.verify_mode == ssl.CERT_REQUIRED
        assert https._context.check_hostname
        assert https._context.keylog_filename is None
    assert loads
    assert all(cafile != str(ca_file) and capath != str(ca_dir) for cafile, capath in loads)
    assert not key_log.exists()


def test_source_limits(snapshot, mocked_providers, monkeypatch, capsys, provider_delays):
    mocked_providers.page = [
        history_row(PRIVATE_SEED, age=20), history_row(SECOND_SEED, age=30),
        history_row("Third Seed", age=40), history_row("Recently Playing", now_playing=True),
        history_row("Expired Seed", age=7 * 86400 + 60),
    ]
    def adjacency(params):
        if "artist" in params:
            start = 0 if params["artist"] == PRIVATE_SEED else 8
            mocked_providers.similar = [f"Derived Artist {n:02}" for n in range(start, start + 8)]

    mocked_providers.open_callback = adjacency
    assert terminal(monkeypatch, snapshot) == 0
    assert provider_delays == [0.2] * 2 + [0.5] * 8
    requests = [row[3] for row in mocked_providers.requests]
    assert [params["artist"] for params in requests if "artist" in params] == [
        PRIVATE_SEED, SECOND_SEED,
    ]
    assert [params["term"] for params in requests if "term" in params] == [
        f"Derived Artist {n:02}" for n in range(8)
    ]
    assert "No candidates available" in capsys.readouterr().out


def test_provider_echo_of_account_or_key_is_never_sent_to_apple(
    snapshot, mocked_providers, monkeypatch, capsys, caplog,
):
    mocked_providers.similar = [ACCOUNT, KEY, ARTIST]
    assert terminal(monkeypatch, snapshot) == 0
    assert [params["term"] for _, _, _, params, _ in mocked_providers.requests
            if "term" in params] == [ARTIST]
    stdout, stderr = capsys.readouterr()
    assert TRACK in stdout
    assert ACCOUNT not in stdout + stderr + caplog.text
    assert KEY not in stdout + stderr + caplog.text


def test_sidecar_appearing_before_dispatch_closes_run(
    snapshot, mocked_providers, monkeypatch, capsys,
):
    mocked_providers.setup_callback = lambda: snapshot.with_name(snapshot.name + "-wal").touch()
    assert terminal(monkeypatch, snapshot) == 1
    assert not mocked_providers.requests
    assert "Preview unavailable" in capsys.readouterr().out


@pytest.mark.parametrize("withdrawal", ["revoke", "expired", "cancel"])
async def test_dispatch_rechecks_grant_after_blocked_snapshot_check(
    withdrawal, snapshot, mocked_providers, monkeypatch, capsys,
):
    at_opener, entered, release, worker_done = Event(), Event(), Event(), Event()
    grants = []
    init = pilot.OwnerRunGrant.__init__
    unchanged = pilot.OfflineSnapshot.unchanged
    read_https = pilot._read_https

    def capture(grant, source, mode):
        init(grant, source, mode)
        grants.append(grant)

    def delay_check(offline_snapshot):
        if at_opener.is_set() and not entered.is_set():
            entered.set()
            assert release.wait(5)
        return unchanged(offline_snapshot)

    def observe_read(*args, **kwargs):
        try:
            return read_https(*args, **kwargs)
        finally:
            worker_done.set()

    monkeypatch.setattr(pilot.OwnerRunGrant, "__init__", capture)
    monkeypatch.setattr(pilot.OfflineSnapshot, "unchanged", delay_check)
    monkeypatch.setattr(pilot, "_read_https", observe_read)
    mocked_providers.setup_callback = at_opener.set
    task = asyncio.create_task(pilot._run(str(snapshot), ACCOUNT, KEY, "gaming"))
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        if withdrawal == "cancel":
            task.cancel()
            expected = asyncio.CancelledError
        else:
            if withdrawal == "expired":
                grants[0]._deadline = time.monotonic()
                expected = TimeoutError
            else:
                grants[0].revoke()
                expected = pilot.PreviewCancelled
            release.set()
        await asyncio.wait((task,), timeout=3)
        assert task.done()
        with pytest.raises(expected):
            await task
        release.set()
        assert await asyncio.to_thread(worker_done.wait, 3)
    finally:
        release.set()
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    assert not mocked_providers.requests
    assert not capsys.readouterr().out


@pytest.mark.parametrize("phase", ["preflight", "taste"])
@pytest.mark.parametrize("stop", ["expired", "cancel"])
async def test_sqlite_stops_long_query_and_closes_worker_before_dispatch(
    phase, stop, snapshot, mocked_providers, monkeypatch, capsys,
):
    started, entered, abandon = Event(), Event(), Event()
    grants, interrupted, workers = [], [], set()
    original = snapshot.read_bytes()
    init = pilot.OwnerRunGrant.__init__
    check_snapshot = pilot._check_snapshot
    set_progress_handler = pilot.Connection.set_progress_handler
    interrupt = pilot.Connection.interrupt

    def capture(grant, source, mode):
        init(grant, source, mode)
        grants.append(grant)

    async def inject_query(engine, *args):
        @event.listens_for(engine.sync_engine, "before_cursor_execute", retval=True)
        def replace_query(_conn, _cursor, sql, params, _context, _many):
            if not started.is_set() and (
                (phase == "preflight" and sql.startswith("PRAGMA main.quick_check("))
                or (phase == "taste" and "FROM music_artists" in sql)
            ):
                started.set()
                return ("WITH RECURSIVE numbers(n) AS (VALUES (0) UNION ALL "
                        "SELECT n+1 FROM numbers WHERE n < 1000000000) "
                        "SELECT sum(n) FROM numbers", ())
            return sql, params

        await check_snapshot(engine, *args)

    async def observe_progress(connection, handler, steps):
        def progress():
            if started.is_set():
                workers.add(current_thread())
                entered.set()
            return abandon.is_set() or handler()

        await set_progress_handler(connection, progress, steps)

    async def observe_interrupt(connection):
        interrupted.append(connection)
        await interrupt(connection)

    monkeypatch.setattr(pilot.OwnerRunGrant, "__init__", capture)
    monkeypatch.setattr(pilot, "_check_snapshot", inject_query)
    monkeypatch.setattr(pilot.Connection, "set_progress_handler", observe_progress)
    monkeypatch.setattr(pilot.Connection, "interrupt", observe_interrupt)
    task = asyncio.create_task(pilot._run(str(snapshot), ACCOUNT, KEY, "gaming"))
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        if stop == "expired":
            grants[0]._deadline = time.monotonic()
            expected = TimeoutError
        else:
            task.cancel()
            expected = asyncio.CancelledError
        await asyncio.wait((task,), timeout=3)
        assert task.done()
        with pytest.raises(expected):
            await task
    finally:
        abandon.set()
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    assert bool(interrupted) == (stop == "cancel")
    for worker in workers:
        await asyncio.to_thread(worker.join, 1)
        assert not worker.is_alive()
    assert not mocked_providers.requests
    assert not capsys.readouterr().out
    assert snapshot.read_bytes() == original
    assert list(snapshot.parent.iterdir()) == [snapshot]


@pytest.mark.parametrize(("mode", "consent", "argv", "status"), [
    ("gaming", "preview", None, 1),
    ("gaming", "PREVIEW ", None, 1),
    ("sleeping", "PREVIEW", None, 2),
    ("gaming", "PREVIEW", ["preview", KEY], 2),
])
def test_invalid_or_denied_run_does_not_open_snapshot_or_dispatch(
    mode, consent, argv, status, tmp_path, mocked_providers, monkeypatch, capsys,
):
    def forbidden(_self, _path):
        pytest.fail("opened snapshot without authorization")

    monkeypatch.setattr(pilot.OfflineSnapshot, "__init__", forbidden)
    assert terminal(monkeypatch, tmp_path / "missing.sqlite", mode=mode, consent=consent,
                    argv=argv) == status
    assert not mocked_providers.requests
    assert KEY not in capsys.readouterr().out


def test_hidden_input_fallback_denies_run(tmp_path, mocked_providers, monkeypatch, capsys):
    def no_hidden_input(_prompt):
        warnings.warn("Cannot hide input", pilot.getpass.GetPassWarning)
        pytest.fail("fallback input would echo a key")

    assert terminal(monkeypatch, tmp_path / "missing.sqlite", hidden=no_hidden_input) == 1
    assert not mocked_providers.requests
    assert "Hidden input unavailable" in capsys.readouterr().out


@pytest.mark.parametrize("damage", [
    "wal-header", "-wal", "-shm", "-journal", "missing-column", "view",
    "incomplete-profile", "duplicate-profile", "truncated", "uri", "live-name", "ambiguous-links",
])
def test_invalid_snapshot_rejected_before_provider(
    damage, snapshot, mocked_providers, monkeypatch, capsys,
):
    if damage == "wal-header":
        with sqlite3.connect(snapshot) as conn:
            assert conn.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        conn.close()
    elif damage.startswith("-"):
        snapshot.with_name(snapshot.name + damage).touch()
    elif damage in {"missing-column", "view", "incomplete-profile", "duplicate-profile"}:
        with sqlite3.connect(snapshot) as conn:
            if damage == "missing-column":
                conn.execute("ALTER TABLE music_approval_events DROP COLUMN title")
            elif damage == "view":
                conn.execute("ALTER TABLE music_approval_events RENAME TO original_approvals")
                conn.execute("CREATE VIEW music_approval_events AS SELECT * FROM original_approvals")
            elif damage == "incomplete-profile":
                conn.execute("UPDATE taste_profile SET last_import_at=NULL")
            else:
                conn.execute("INSERT INTO taste_profile "
                             "(genre_distribution, top_artists, mode_genre_map, created_at, "
                             "import_track_count, import_artist_count) "
                             "VALUES ('{}', '[]', '{}', '2026-12-05', 0, 0)")
        conn.close()
    elif damage == "truncated":
        snapshot.write_bytes(snapshot.read_bytes()[:-1])
    elif damage == "uri":
        snapshot = snapshot.as_uri()
    elif damage == "live-name":
        snapshot = snapshot.rename(snapshot.with_name("home_hub.db"))
    elif damage == "ambiguous-links":
        # The Sandbox mapped volume reports st_nlink=1 even for actual aliases.
        lstat = Path.lstat

        def linked(path, *args, **kwargs):
            info = lstat(path, *args, **kwargs)
            if path != snapshot:
                return info
            return type(info)((*info[:3], 2, *info[4:]))

        monkeypatch.setattr(Path, "lstat", linked)
    assert terminal(monkeypatch, snapshot) == 1
    assert not mocked_providers.requests
    stdout, stderr = capsys.readouterr()
    assert "Preview unavailable" in stdout
    assert str(snapshot) not in stdout + stderr


@pytest.mark.parametrize("state", ["empty", "oversized", "failed", "timeout", "revoked", "interrupt"])
def test_empty_failed_or_cancelled_run_discards_pending_results(
    state, snapshot, mocked_providers, monkeypatch, capsys, caplog,
):
    expected_requests = 1
    if state == "empty":
        mocked_providers.page = []
    elif state == "oversized":
        mocked_providers.page = [history_row(PRIVATE_SEED) for _ in range(51)]
    elif state == "failed":
        mocked_providers.failure = RuntimeError(f"provider echoed {KEY} {PRIVATE_TITLE}")
    elif state == "timeout":
        expected_requests = 0
        monkeypatch.setattr(pilot, "SEED_USE_SECONDS", 0)
    elif state == "revoked":
        expected_requests = 0
        original = pilot.OwnerRunGrant.__init__

        def capture(grant, source, mode):
            original(grant, source, mode)
            mocked_providers.setup_callback = grant.revoke

        monkeypatch.setattr(pilot.OwnerRunGrant, "__init__", capture)
    elif state == "interrupt":
        expected_requests = 0
        def interrupt(coro):
            coro.close()
            raise KeyboardInterrupt

        monkeypatch.setattr(pilot.asyncio, "run", interrupt)
    status = terminal(monkeypatch, snapshot)
    assert status == (0 if state in {"empty", "oversized", "failed"} else 1)
    assert len(mocked_providers.requests) == expected_requests
    stdout, stderr = capsys.readouterr()
    assert KEY not in stdout + stderr + caplog.text
    assert PRIVATE_TITLE not in stdout + stderr + caplog.text
    assert TRACK not in stdout + stderr + caplog.text
    if status == 0:
        assert "No candidates available" in stdout
    elif state == "timeout":
        assert "timed out" in stdout
    else:
        assert "cancelled" in stdout


@pytest.mark.parametrize("withdrawal", ["revoke", "interrupt", "expired"])
async def test_withdrawal_drops_inflight_catalog_response(
    withdrawal, snapshot, mocked_providers, monkeypatch, capsys,
):
    entered, release = Event(), Event()
    grants = []
    init = pilot.OwnerRunGrant.__init__

    def capture(grant, source, mode):
        init(grant, source, mode)
        grants.append(grant)

    def delay_catalog(params):
        if "term" in params:
            entered.set()
            release.wait(timeout=5)

    monkeypatch.setattr(pilot.OwnerRunGrant, "__init__", capture)
    mocked_providers.open_callback = delay_catalog
    task = asyncio.create_task(pilot._run(str(snapshot), ACCOUNT, KEY, "gaming"))
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        if withdrawal == "revoke":
            grants[0].revoke()
            expected = pilot.PreviewCancelled
        elif withdrawal == "interrupt":
            task.cancel()
            expected = asyncio.CancelledError
        else:
            grants[0]._deadline = 0
            expected = TimeoutError
    finally:
        release.set()
    with pytest.raises(expected):
        await task
    assert len(mocked_providers.requests) == 3
    assert TRACK not in capsys.readouterr().out


def test_grant_requires_exact_source_and_mode_and_stays_revoked():
    source = pilot.LastFmNamedRecentSource(ACCOUNT, KEY)
    other = pilot.LastFmNamedRecentSource(ACCOUNT, KEY)
    grant = pilot.OwnerRunGrant(source, "gaming")
    assert grant.permits_recent_listening(source, "gaming")
    assert not grant.permits_recent_listening(other, "gaming")
    assert not grant.permits_recent_listening(source, "general")
    grant.revoke()
    assert not grant.permits_recent_listening(source, "gaming")
