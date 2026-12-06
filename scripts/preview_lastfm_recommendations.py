"""Owner-operated, one-shot #431 music preview."""
from __future__ import annotations

import asyncio
import getpass
import os
import stat
import sys
import time
import warnings
from pathlib import Path
from threading import Event
from urllib.parse import parse_qs, urlsplit

from aiosqlite import Connection, connect
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from backend.models import (
    MusicApprovalEvent,
    MusicArtist,
    MusicFeedbackEvent,
    Recommendation,
    SonosPlaybackEvent,
    TasteProfile,
)
from backend.services.apple_music_lastfm_recent_source import (
    LastFmRecentUnavailable,
    _KEY,
    _USER,
    _read_https,
)
from backend.services.lastfm_recent_seeds import (
    RECENT_LISTENING_DISCOVERY_SOURCE,
    SEED_USE_SECONDS,
    LastFmNamedRecentSource,
    RecentListeningSeedAdapter,
)
from backend.services.music_discovery import MusicDiscoveryService
from backend.services.music_requests import REQUEST_MODES, MusicRequest, MusicRequestService
from backend.services.music_taste import MusicTasteService
from backend.services.music_trust import MusicApprovalService
from backend.services.playlist_catalog import CompositeMusicCatalog
from backend.services.recommendation_service import RecommendationService

LABEL = "Seeded-only preview. No baseline comparison. Catalog suggestions only."
CONSENT = (
    "This run sends the account and API key to Last.fm for one recent page "
    "(up to 50 completed rows plus one now-playing row). Only completed scrobbles "
    "from the last seven days can supply seeds. Up to two seed artist names go to "
    "Last.fm and up to eight derived artist searches go to Apple (iTunes Search). "
    "Providers may retain requests. Output stays in this terminal with no program "
    "persistence or playback. Ctrl+C withdraws permission. Withdrawal and the "
    "30-second run deadline stop new dispatch and discard pending results. "
    "Requests already sent may finish."
)
TABLES = (TasteProfile, MusicArtist, Recommendation, SonosPlaybackEvent,
          MusicFeedbackEvent, MusicApprovalEvent)
SQLITE_PROGRESS_STEPS = 1_000


class SnapshotUnavailable(ValueError):
    pass


class PreviewCancelled(ValueError):
    pass


def _open_snapshot(path: Path):
    if os.name != "nt":
        return path.open("rb")

    # Hold a Windows read handle that refuses writers and renames for this run.
    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel.CreateFileW
    create_file.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    )
    create_file.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.GetDriveTypeW.argtypes = (wintypes.LPCWSTR,)
    if kernel.GetDriveTypeW(path.anchor) != 3:  # DRIVE_FIXED
        raise SnapshotUnavailable()
    generic_read, share_read, open_existing, open_reparse_point = 0x80000000, 1, 3, 0x00200000
    handle = create_file(
        str(path), generic_read, share_read, None, open_existing, open_reparse_point, None,
    )
    if handle == wintypes.HANDLE(-1).value:
        raise SnapshotUnavailable()
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except OSError:
        kernel.CloseHandle(handle)
        raise
    return os.fdopen(descriptor, "rb")


class OfflineSnapshot:
    def __init__(self, name: str) -> None:
        path = Path(name)
        if (not path.is_absolute() or ".." in path.parts or path.drive.startswith("\\")
                or path.suffix.lower() not in {".db", ".sqlite", ".sqlite3"}
                or ":" in path.name or path.name.casefold() == "home_hub.db"):
            raise SnapshotUnavailable()
        self.path = path
        self._stamp = self._inspect()
        if path.resolve(strict=True) != path:
            raise SnapshotUnavailable()

    def check_header(self, file) -> None:
        info = os.fstat(file.fileno())
        if (info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size) != (
            self._stamp[0], self._stamp[1], self._stamp[3], self._stamp[4],
        ) or info.st_nlink != 1:
            raise SnapshotUnavailable()
        header = file.read(100)
        page_size = int.from_bytes(header[16:18], "big")
        if page_size == 1:
            page_size = 65536
        if (len(header) != 100 or header[:16] != b"SQLite format 3\0"
                or header[18:20] != b"\x01\x01"
                or page_size not in {2**exponent for exponent in range(9, 17)}
                or header[24:28] != header[92:96]
                or int.from_bytes(header[28:32], "big") * page_size != self._stamp[-1]
                or not self.unchanged()):
            raise SnapshotUnavailable()

    def _inspect(self) -> tuple[int, ...]:
        for path in (*reversed(self.path.parents), self.path):
            info = path.lstat()
            if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise SnapshotUnavailable()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise SnapshotUnavailable()
        for suffix in ("-wal", "-shm", "-journal"):
            try:
                self.path.with_name(self.path.name + suffix).lstat()
            except FileNotFoundError:
                continue
            raise SnapshotUnavailable()
        return (info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns, info.st_size)

    def unchanged(self) -> bool:
        try:
            return self._inspect() == self._stamp
        except (OSError, ValueError):
            return False

    @property
    def sqlite_uri(self) -> str:
        return f"{self.path.as_uri()}?mode=ro&immutable=1"


class OwnerRunGrant:
    """Only the source constructed from this confirmation and its selected mode."""

    def __init__(self, source: LastFmNamedRecentSource, mode: str) -> None:
        self._source = source
        self._mode = mode
        self._deadline = time.monotonic() + SEED_USE_SECONDS
        self._revoked = Event()

    @property
    def remaining(self) -> float:
        return self._deadline - time.monotonic()

    def permits_recent_listening(self, source: LastFmNamedRecentSource, mode: str) -> bool:
        return source is self._source and mode == self._mode and not self.stopped()

    def stopped(self) -> bool:
        return self.remaining <= 0 or self._revoked.is_set()

    def check(self) -> None:
        if self.remaining <= 0:
            raise TimeoutError()
        if self._revoked.is_set():
            raise PreviewCancelled()

    def revoke(self) -> None:
        self._revoked.set()


async def _check_snapshot(
    engine: AsyncEngine, sessions: async_sessionmaker, mode: str,
    recommendations: RecommendationService,
) -> None:
    async with engine.connect() as conn:
        tables = {row[1] for row in await conn.exec_driver_sql("PRAGMA main.table_list")
                  if row[2] == "table"}
        for model in TABLES:
            table = model.__tablename__
            if table not in tables:
                raise SnapshotUnavailable()
            check = await conn.exec_driver_sql(f"PRAGMA main.quick_check('{table}')")
            if check.scalars().all() != ["ok"]:
                raise SnapshotUnavailable()
            await conn.execute(select(model).limit(0))
    async with sessions() as session:
        profiles = await session.scalars(select(TasteProfile.id).limit(2))
        if len(profiles.all()) != 1:
            raise SnapshotUnavailable()
    profile = await recommendations._load_profile()
    if (profile is None or not profile.top_artists or not profile.last_import_at
            or profile.import_track_count <= 0 or profile.import_artist_count <= 0):
        raise SnapshotUnavailable()
    recommendations._get_seed_artists(profile, mode)


async def _preview(
    snapshot: OfflineSnapshot, key: str, source: LastFmNamedRecentSource, mode: str,
    grant: OwnerRunGrant, read_https, private_text,
    connections: set[Connection],
) -> tuple[str, ...]:
    async def connect_snapshot() -> Connection:
        # SQLite must decode the filename after it has parsed its URI options.
        return await connect(snapshot.sqlite_uri, uri=True, timeout=0, check_same_thread=False)

    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=NullPool, hide_parameters=True,
        async_creator=connect_snapshot,
    )

    @event.listens_for(engine.sync_engine, "connect")
    def configure_read_only(connection, _record):
        connections.add(connection.driver_connection)
        connection.run_async(
            lambda db: db.set_progress_handler(grant.stopped, SQLITE_PROGRESS_STEPS),
        )
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA query_only=ON")
            cursor.execute("PRAGMA trusted_schema=OFF")
            cursor.execute("PRAGMA temp_store=MEMORY")
        finally:
            cursor.close()

    @event.listens_for(engine.sync_engine, "close")
    def forget_connection(connection, _record):
        connections.discard(connection.driver_connection)

    sessions = async_sessionmaker(engine, autoflush=False, expire_on_commit=False)
    recommendations = RecommendationService(
        key, profile_session_factory=sessions, recent_seed_https=read_https,
    )
    try:
        await _check_snapshot(engine, sessions, mode, recommendations)
        taste = MusicTasteService(session_factory=sessions)
        request = MusicRequestService(
            app_state=None, catalog=CompositeMusicCatalog(), taste_provider=taste,
            discovery=MusicDiscoveryService(
                source=recommendations, taste_provider=taste, recent_seed_only=True,
            ),
            approval_service=MusicApprovalService(session_factory=sessions),
        )
        result = await request.preview(
            MusicRequest(kind="discovery", mode=mode, listening=True,
                         source="terminal:owner_lastfm_preview"),
            count=4, recent_listening=RecentListeningSeedAdapter(source, grant),
        )
        lines = []
        if result.discovery:
            for cluster in result.discovery.clusters:
                if cluster.source != RECENT_LISTENING_DISCOVERY_SOURCE:
                    continue
                for track in cluster.tracks:
                    if (track.provider != "itunes_search" or not track.catalog_verified
                            or track.playback_capability != "metadata_only"
                            or not cluster.artist_name.isprintable()
                            or not track.track_name.isprintable()
                            or len(track.track_name) > 300
                            or private_text(f"{cluster.artist_name} {track.track_name}")):
                        continue
                    lines.append(
                        f"{cluster.artist_name} | {track.track_name} "
                        f"[iTunes {track.provider_id}, score {cluster.score:.3f}]"
                    )
        return tuple(lines)
    finally:
        try:
            await recommendations.close()
        finally:
            await engine.dispose()


async def _run(snapshot_name: str, account: str, key: str, mode: str) -> int:
    snapshot = OfflineSnapshot(snapshot_name)

    def private_text(value: str) -> bool:
        folded = value.casefold()
        return account.casefold() in folded or key.casefold() in folded

    def read_https(request, *, still_authorized):
        params = parse_qs(urlsplit(request.full_url).query)
        if any(private_text(value) for field in ("artist", "term")
               for value in params.get(field, ())):
            raise LastFmRecentUnavailable()

        def allowed() -> bool:
            return (still_authorized() is True and snapshot.unchanged()
                    and still_authorized() is True)

        return _read_https(request, still_authorized=allowed, direct=True)

    source = LastFmNamedRecentSource(account, key, read_https=read_https)
    grant = OwnerRunGrant(source, mode)
    try:
        with _open_snapshot(snapshot.path) as file:
            snapshot.check_header(file)
            grant.check()
            connections: set[Connection] = set()
            async with asyncio.timeout(grant.remaining):
                task = asyncio.create_task(_preview(
                    snapshot, key, source, mode, grant, read_https, private_text, connections,
                ))
                try:
                    lines = await asyncio.shield(task)
                except asyncio.CancelledError:
                    # SQLAlchemy can wait for aiosqlite to finish while closing a
                    # cancelled query. Stop SQLite before cancelling that task.
                    grant.revoke()
                    for connection in tuple(connections):
                        await connection.interrupt()
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                    raise
                except Exception:
                    grant.check()
                    raise
            if not snapshot.unchanged():
                raise SnapshotUnavailable()
            grant.check()
            print("\n".join((LABEL, *lines)) if lines else
                  f"{LABEL}\nNo candidates available for this run.")
        return 0
    finally:
        grant.revoke()


def main() -> int:
    if len(sys.argv) != 1 or not all(
        stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr)
    ):
        print("Run interactively in a terminal with no arguments or redirection.")
        return 2
    try:
        snapshot = input("Absolute path to your offline SQLite snapshot: ").strip()
        account = input("Your Last.fm account: ").strip()
        mode = input(f"Preview mode ({', '.join(REQUEST_MODES)}): ").strip()
        if not _USER.fullmatch(account) or mode not in REQUEST_MODES:
            print("Account or mode is invalid.")
            return 2
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            key = getpass.getpass("Last.fm API key (hidden): ")
        if not _KEY.fullmatch(key):
            print("Last.fm API key is invalid.")
            return 2
        print(CONSENT)
        if input("Confirm this is your consistent offline snapshot and authorize "
                 "this one run for the account and mode entered. Type PREVIEW: ") != "PREVIEW":
            print("Preview declined.")
            return 1
        return asyncio.run(_run(snapshot, account, key, mode))
    except (EOFError, KeyboardInterrupt, PreviewCancelled):
        print("Preview cancelled.")
    except TimeoutError:
        print("Preview timed out. Pending results discarded.")
    except getpass.GetPassWarning:
        print("Hidden input unavailable. Preview cancelled.")
    except Exception:
        # Errors can contain private paths, query text, credentials or DB values.
        print("Preview unavailable. Check the offline snapshot and its imported music profile.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
