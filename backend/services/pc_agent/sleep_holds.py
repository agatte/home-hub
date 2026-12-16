"""Owner-operated leases for the Windows sleep watcher's automatic suspend."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import re
import stat
import sys
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

from backend.services.pc_agent import sleep_boot

REASONS = (
    "recovery",
    "extraction",
    "transfer",
    "backup",
    "render",
    "development",
    "streaming",
    "multiplayer",
)
BOOT_CONFLICT = "conflicting boot evidence"
MAX_HOLDS = 16
MAX_MINUTES = 720
MAX_BYTES = 4096
MS_PER_MINUTE = 60_000
_FORMAT = "homehub-sleep-holds-v3"
_ROOT = Path(__file__).resolve().parents[3]
_ID_PATTERN = re.compile(r"[0-9a-f]{32}")
_UINT64_LIMIT = 1 << 64


class HoldError(Exception):
    """An operator-facing failure whose message contains no local file data."""


@dataclass(frozen=True)
class Hold:
    id: str
    reason: str
    issued_ms: int
    expires_ms: int


@dataclass(frozen=True)
class HoldStatus:
    holds: tuple[Hold, ...] = ()
    now_ms: int | None = None
    problem: str | None = None

    @property
    def blocked(self) -> bool:
        return bool(self.holds or self.problem)

    def summary(self) -> str:
        reasons = ", ".join(sorted({hold.reason for hold in self.holds}))
        return "; ".join(part for part in (reasons, self.problem) if part)

    def remaining_seconds(self, hold: Hold) -> int | None:
        if self.now_ms is None or self.now_ms < hold.issued_ms:
            return None
        return (hold.expires_ms - self.now_ms + 999) // 1000


def _uptime_ms() -> int:
    counter = ctypes.windll.kernel32.GetTickCount64
    counter.restype = ctypes.c_uint64
    return counter()


@contextmanager
def _windows_lock(name: str):
    """Serialize cooperating processes across Windows sessions without waiting."""
    if sys.platform != "win32":
        yield False
        return

    try:
        kernel = ctypes.WinDLL("kernel32")
        kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        kernel.CreateMutexW.restype = ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel.WaitForSingleObject.restype = ctypes.c_uint32
        kernel.ReleaseMutex.argtypes = [ctypes.c_void_p]
        kernel.ReleaseMutex.restype = ctypes.c_int
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel.CloseHandle.restype = ctypes.c_int
        handle = kernel.CreateMutexW(None, False, name)
    except (AttributeError, OSError):
        handle = None
    if not handle:
        yield False
        return

    try:
        # WAIT_OBJECT_0 or WAIT_ABANDONED. The committed snapshot is atomic
        # across a writer's process exit, so an abandoned mutex can be used.
        try:
            acquired = kernel.WaitForSingleObject(handle, 0) in (0, 0x80)
        except OSError:
            acquired = False
        try:
            yield acquired
        finally:
            if acquired:
                kernel.ReleaseMutex(handle)
    finally:
        kernel.CloseHandle(handle)


def _entry(path: Path, kind):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT or not kind(
        info.st_mode
    ):
        raise HoldError("unexpected hold state path type")
    if kind is stat.S_ISREG and info.st_nlink != 1:
        raise HoldError("unexpected hold state link count")
    return info


def _unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def _tick_valid(value) -> bool:
    return type(value) is int and 0 <= value < _UINT64_LIMIT


def _valid_boot(value) -> bool:
    return isinstance(value, str) and bool(_ID_PATTERN.fullmatch(value)) and value[:16] != "0" * 16


def _read_snapshot(path: Path) -> tuple[str, list[Hold]] | None:
    info = _entry(path, stat.S_ISREG)
    if info is None:
        return None
    if info.st_size > MAX_BYTES:
        raise HoldError("hold state exceeds its size limit")
    with path.open("rb") as source:
        data = source.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HoldError("hold state exceeds its size limit")

    try:
        snapshot = json.loads(data, object_pairs_hook=_unique_keys)
        if snapshot.keys() != {"format", "boot", "holds"} or snapshot["format"] != _FORMAT:
            raise ValueError("unknown format")
        if not _valid_boot(snapshot["boot"]) or snapshot["boot"][16:] == "0" * 16:
            raise ValueError("invalid boot identity")
        rows = snapshot["holds"]
        if not isinstance(rows, list) or len(rows) > MAX_HOLDS:
            raise ValueError("invalid hold count")
        holds = [Hold(**row) for row in rows]
        ids = set()
        for hold in holds:
            if (
                not _ID_PATTERN.fullmatch(hold.id)
                or hold.id in ids
                or hold.reason not in REASONS
                or not _tick_valid(hold.issued_ms)
                or not _tick_valid(hold.expires_ms)
                or not 0 < hold.expires_ms - hold.issued_ms <= MAX_MINUTES * MS_PER_MINUTE
            ):
                raise ValueError("invalid hold")
            ids.add(hold.id)
    except (AttributeError, RecursionError, TypeError, ValueError):
        raise HoldError("malformed hold state") from None
    return snapshot["boot"], holds


class _HoldStore:
    def __init__(self, root: Path, clock=_uptime_ms, lock=_windows_lock, *, boot=None):
        self.root = root
        self.logs = root / "logs"
        self.directory = self.logs / "sleep_holds"
        self.state = self.directory / "holds.json"
        self.pending = self.directory / "holds.pending"
        self.boot = boot
        self.clock = clock
        self.lock = lock
        identity = hashlib.sha256(os.fsencode(os.path.normcase(root))).hexdigest()
        self.mutex_name = f"Global\\HomeHub.SleepHolds.{identity}"

    def _boot(self) -> str:
        try:
            value = self.boot() if self.boot is not None else None
        except (OSError, AttributeError, ValueError):
            value = None
        if not _valid_boot(value):
            raise HoldError("hold boot identity unavailable")
        return value

    def _read(self, boot: str) -> list[Hold]:
        if _entry(self.root, stat.S_ISDIR) is None:
            raise HoldError("hold source root unavailable")
        for path in (self.logs, self.directory):
            if _entry(path, stat.S_ISDIR) is None:
                return []
        snapshot = _read_snapshot(self.state)
        if snapshot is None or not snapshot[1]:
            return []
        try:
            return snapshot[1] if sleep_boot.same_boot(snapshot[0], boot) else []
        except ValueError:
            raise HoldError(BOOT_CONFLICT) from None

    def _write(self, boot: str, holds: list[Hold]) -> None:
        if self._boot() != boot:
            raise HoldError("hold boot identity changed")
        if boot[16:] == "0" * 16:
            # Rollover cannot mint a new anchor. Reuse the original only
            # within the same protected session under this checkout mutex.
            saved = _read_snapshot(self.state)
            if not saved or saved[0][:16] != boot[:16]:
                raise HoldError("full startup evidence unavailable")
            boot = saved[0]
        snapshot = {"format": _FORMAT, "boot": boot, "holds": [asdict(h) for h in holds]}
        data = json.dumps(snapshot, separators=(",", ":")).encode("ascii")
        if len(data) > MAX_BYTES:
            raise HoldError("hold state exceeds its size limit")
        for path in (self.logs, self.directory):
            if _entry(path, stat.S_ISDIR) is None:
                path.mkdir()
            _entry(path, stat.S_ISDIR)

        # Reuse only a validated snapshot left by an interrupted publish.
        # A partial or foreign staging file requires explicit operator inspection.
        try:
            staged = _read_snapshot(self.pending)
        except HoldError as error:
            raise HoldError(f"hold staging unavailable: {error}") from None
        with self.pending.open("xb" if staged is None else "r+b") as target:
            target.write(data)
            target.truncate()
            target.flush()
            os.fsync(target.fileno())
        self.pending.replace(self.state)

    def _now(self) -> int:
        try:
            now = self.clock()
        except (AttributeError, OSError):
            raise HoldError("hold clock unavailable") from None
        if not _tick_valid(now):
            raise HoldError("hold clock unavailable")
        return now

    def _status(self) -> HoldStatus:
        try:
            boot = self._boot()
            holds = self._read(boot)
            now = None
            try:
                if holds:
                    now = self._now()
            except HoldError as error:
                return HoldStatus(tuple(holds), problem=str(error))
            if self._boot() != boot:
                raise HoldError("hold boot identity changed")
        except OSError:
            return HoldStatus(problem="hold state IO unavailable")
        except HoldError as error:
            return HoldStatus(problem=str(error))
        if now is None:
            return HoldStatus()

        problem = (
            "hold clock precedes recorded grant"
            if any(now < hold.issued_ms for hold in holds)
            else None
        )
        return HoldStatus(tuple(hold for hold in holds if now < hold.expires_ms), now, problem)

    @contextmanager
    def admission(self):
        with self.lock(self.mutex_name) as acquired:
            if acquired:
                yield self._status()
            else:
                yield HoldStatus(problem="hold lock busy or unavailable")

    def status(self) -> HoldStatus:
        with self.admission() as status:
            return status

    def change(
        self,
        action: str,
        *,
        id: str | None = None,
        reason: str | None = None,
        minutes: int | None = None,
    ) -> Hold | None:
        with self.lock(self.mutex_name) as acquired:
            if not acquired:
                raise HoldError("hold lock busy or unavailable")
            try:
                boot = self._boot()
                holds = self._read(boot)
                match = next((hold for hold in holds if hold.id == id), None)
                if action == "release":
                    if match is not None:
                        self._write(boot, [hold for hold in holds if hold != match])
                    elif self._boot() != boot:
                        raise HoldError("hold boot identity changed")
                    return None

                now = self._now()
                if any(now < hold.issued_ms for hold in holds):
                    raise HoldError("hold clock precedes recorded grant")
                holds = [hold for hold in holds if now < hold.expires_ms]
                if action == "renew":
                    if match is None or match not in holds:
                        raise HoldError("hold missing or expired")
                    id, reason = match.id, match.reason
                    holds.remove(match)
                else:
                    if len(holds) >= MAX_HOLDS:
                        raise HoldError("hold limit reached")
                    id = uuid.uuid4().hex
                    if any(hold.id == id for hold in holds):
                        raise HoldError("hold ID collision; retry grant")

                expiry = now + minutes * MS_PER_MINUTE
                if not _tick_valid(expiry):
                    raise HoldError("hold clock out of range")
                hold = Hold(id, reason, now, expiry)
                self._write(boot, [*holds, hold])
                return hold
            except OSError:
                raise HoldError("hold state IO unavailable") from None


_STORE = _HoldStore(_ROOT, boot=sleep_boot.identity)


def suspend_admission():
    """Keep the admission snapshot and automatic suspend call under one lock."""
    return _STORE.admission()


def _duration(value: str) -> int:
    minutes = int(value)
    if not 1 <= minutes <= MAX_MINUTES:
        raise argparse.ArgumentTypeError(f"minutes must be 1 to {MAX_MINUTES}")
    return minutes


def _hold_id(value: str) -> str:
    if not _ID_PATTERN.fullmatch(value):
        raise argparse.ArgumentTypeError("expected a hold ID from grant or status")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    grant = commands.add_parser("grant")
    grant.add_argument("reason", choices=REASONS)
    grant.add_argument("--minutes", type=_duration, required=True)
    renew = commands.add_parser("renew")
    renew.add_argument("id", type=_hold_id)
    renew.add_argument("--minutes", type=_duration, required=True)
    release = commands.add_parser("release")
    release.add_argument("id", type=_hold_id)
    commands.add_parser("status")
    args = parser.parse_args(argv)
    sleep_boot.prepare()

    if args.action == "status":
        status = _STORE.status()
        if status.problem:
            print(f"Indeterminate: {status.problem}", file=sys.stderr)
        for hold in status.holds:
            seconds = status.remaining_seconds(hold)
            remaining = "unknown expiry" if seconds is None else f"{seconds}s remaining"
            print(f"{hold.id} {hold.reason} {remaining}")
        if not status.blocked:
            print("No active sleep holds")
        return int(status.problem is not None)

    try:
        hold = _STORE.change(**vars(args))
    except HoldError as error:
        print(error, file=sys.stderr)
        return 1
    if hold is not None:
        print(f"{hold.id} {hold.reason} {args.minutes}m")
    else:
        print(f"{args.id} released or already absent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
