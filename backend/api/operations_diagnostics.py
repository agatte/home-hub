"""Owner-enabled, direct HTTPS diagnostics for the local Operations client."""

import hashlib
import os
import re
import secrets
import stat
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from backend import release_state
from backend.api.desk_diagnostics import _direct_tls
from backend.api.routes import host
from backend.api.routine_release import release_enabled
from backend.operations_status import SERVICES, collect_status

router = APIRouter(include_in_schema=False)
_HEADERS = {
    "Cache-Control": "private, no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}
_lock = threading.Lock()
_next_read = 0.0


def _error(code: int) -> HTTPException:
    return HTTPException(code, "Operations diagnostics unavailable", headers=_HEADERS)


def _read_verifier() -> bytes:
    """Linux only. Reopen on every read to honor revocation without a restart."""
    directory = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    config = os.open(Path.home() / ".config", directory)
    try:
        folder = os.open("home-hub", directory, dir_fd=config)
        try:
            fd = os.open("ops-read.sha256", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=folder)
        finally:
            os.close(folder)
    finally:
        os.close(config)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
                or info.st_size not in (64, 65)):
            raise ValueError
        data = os.read(fd, 66)
        if len(data) != info.st_size or not re.fullmatch(rb"[0-9a-f]{64}\n?", data):
            raise ValueError
        return data[:64]
    finally:
        os.close(fd)


def _require_access(request: Request) -> None:
    if not _direct_tls(request):
        raise _error(403)
    if (request.scope["query_string"] or request.headers.getlist("content-length") not in ([], ["0"])
            or "transfer-encoding" in request.headers):
        raise _error(400)
    auth = request.headers.getlist("authorization")
    match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43})", auth[0]) if len(auth) == 1 else None
    if not match:
        raise _error(401)
    try:
        verifier = _read_verifier()
    except (AttributeError, OSError, RuntimeError, ValueError, NotImplementedError):
        raise _error(404) from None
    digest = hashlib.sha256(match[1].encode("ascii")).hexdigest().encode("ascii")
    if not secrets.compare_digest(digest, verifier):
        raise _error(401)
    state = request.app.state
    if (getattr(state, "travel_armed", False)
            or getattr(getattr(state, "automation", None), "host_return_hold_active", False)
            or host.STATE_FILE.exists() or host.RETURNING_HOME_STATE_FILE.exists()):
        raise _error(403)


@router.get("/api/diagnostics/operations")
def operations_status(request: Request) -> JSONResponse:
    """FastAPI dispatches this sync handler to a worker, never the event loop."""
    global _next_read
    _require_access(request)
    if not _lock.acquire(blocking=False):
        raise _error(429)
    try:
        now = time.monotonic()
        if now < _next_read:
            raise _error(429)
        _next_read = now + 2.0
        try:
            snapshot = collect_status(getattr(request.app.state, "build_sha", None))
            return JSONResponse({
                **{key: snapshot[key] for key in (
                    "checkout", "marker", "tracking", "startup", "tracked_clean", "branch_master"
                )},
                "services": {
                    unit: {key: snapshot["services"][unit][key]
                           for key in ("state", "transition_us", "run_id")}
                    for unit in SERVICES
                },
                "schema": "operations.v1",
                "release": release_state.snapshot(),
                "release_enabled": release_enabled(),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }, headers=_HEADERS)
        except Exception:
            # Never return collector exception text, paths or process output.
            raise _error(503) from None
    finally:
        _lock.release()
