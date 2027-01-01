"""One owner-enabled operation to queue a signed, exact HomeHub release."""

import os
import re
import stat
import subprocess
import time
from contextlib import suppress
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from backend import release_state
from backend.api.desk_diagnostics import _direct_tls
from backend.api.routes import host

router = APIRouter(include_in_schema=False)
_ROOT = Path(__file__).resolve().parents[2]
_PATH = "/api/operations/release"
_HEADERS = {"Cache-Control": "private, no-store", "Cross-Origin-Resource-Policy": "same-origin"}


def _error(status: int) -> HTTPException:
    return HTTPException(status, "Release request unavailable", headers=_HEADERS)


def _public_key() -> bytes:
    """Reopen the separately provisioned verifier on every signed request."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent = os.open(Path.home() / ".config", flags)
    try:
        folder = os.open("home-hub", flags, dir_fd=parent)
        try:
            fd = os.open("release-v1.pub", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=folder)
        finally:
            os.close(folder)
    finally:
        os.close(parent)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
                or info.st_size not in (64, 65)):
            raise ValueError
        data = os.read(fd, 66)
        if len(data) != info.st_size or not re.fullmatch(rb"[0-9a-f]{64}\n?", data):
            raise ValueError
        return bytes.fromhex(data.decode("ascii"))
    finally:
        os.close(fd)


def release_enabled() -> bool:
    """Activation signal only. The signed request independently checks every guard."""
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        Ed25519PublicKey.from_public_bytes(_public_key())
        return True
    except Exception:
        return False


def _field(request: Request, name: str, pattern: str) -> str:
    values = request.headers.getlist("x-release-" + name)
    if len(values) != 1 or not re.fullmatch(pattern, values[0]):
        raise _error(401)
    return values[0]


def _launch(base: str, target: str, *, reviewed_app: bool) -> None:
    # The transient user service survives the backend restart. No client input
    # selects the executable, environment, command or working directory.
    flags = ["--reviewed-app"] if reviewed_app else []
    bus = f"/run/user/{os.getuid()}"
    subprocess.run(
        ["/usr/bin/systemd-run", "--user", "--collect", "--unit=home-hub-routine-release",
         "--property=Type=exec", "--property=RuntimeMaxSec=30min",
         "--property=StandardOutput=null", "--property=StandardError=null",
         f"--working-directory={_ROOT}", str(_ROOT / "venv/bin/python"),
         "-B", "-m", "backend.routine_release_worker", *flags, base, target],
        check=True, timeout=8, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, env={"XDG_RUNTIME_DIR": bus,
                                        "DBUS_SESSION_BUS_ADDRESS": f"unix:path={bus}/bus"},
    )


def _queue(request: Request) -> JSONResponse:
    base = _field(request, "base", "[0-9a-f]{40}")
    target = _field(request, "target", "[0-9a-f]{40}")
    timestamp = _field(request, "time", "[1-9][0-9]{9}")
    run = _field(request, "run", "[1-9][0-9]{0,18}")
    signature = _field(request, "signature", "[0-9a-f]{128}")
    if abs(int(time.time()) - int(timestamp)) > 60:
        raise _error(401)
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        key = Ed25519PublicKey.from_public_bytes(_public_key())
    except Exception:
        raise _error(404) from None
    # Only the signed domain may attest full-range review. No request
    # parameter or unsigned header can promote an ordinary release.
    fields = f"{base}\n{target}\n{timestamp}\n{run}".encode("ascii")
    proof = bytes.fromhex(signature)
    reviewed_app = False
    try:
        key.verify(proof, b"homehub-release-v1\n" + fields)
    except InvalidSignature:
        try:
            key.verify(proof, b"homehub-release-reviewed-v2\n" + fields)
        except InvalidSignature:
            raise _error(401) from None
        reviewed_app = True

    state = request.app.state
    automation = getattr(state, "automation", None)
    game = getattr(state, "gameday", None)
    if (getattr(state, "bootstrap_ready", False) is not True
            or getattr(state, "build_sha", None) != base
            or base == target or "0" * 40 in (base, target)
            or getattr(state, "travel_armed", False)
            or getattr(automation, "host_return_hold_active", False)
            or getattr(automation, "current_mode", None) in (None, "sleeping", "gaming", "pregameday", "gameday")
            or game is None or game.provider_health().get("live_summary_required") is not False
            or host.STATE_FILE.exists() or host.RETURNING_HOME_STATE_FILE.exists()):
        raise _error(409)
    if not release_state.reserve(base, target, run, timestamp):
        raise _error(409)
    try:
        _launch(base, target, reviewed_app=reviewed_app)
    except Exception:
        # A lost acknowledgement may mean the worker already owns the job.
        with suppress(Exception):
            release_state.transition(base, target, "uncertain")
        raise _error(503) from None
    return JSONResponse({"phase": "queued", "target": target}, status_code=202, headers=_HEADERS)


@router.post(_PATH + "/{tail:path}")
async def reject_extra_path():
    # Never redirect a signed POST, including a trailing slash.
    raise _error(404)


@router.post(_PATH)
async def request_release(request: Request) -> JSONResponse:
    if (not _direct_tls(request) or any(h in request.headers for h in (
            "cookie", "referer", "sec-fetch-site", "authorization", "x-api-key"))):
        raise _error(403)
    if (request.scope.get("raw_path") != _PATH.encode("ascii")
            or request.scope["query_string"] or "transfer-encoding" in request.headers
            or request.headers.getlist("content-length") != ["0"]):
        raise _error(400)
    async for part in request.stream():
        if part:
            raise _error(400)
    try:
        return await run_in_threadpool(_queue, request)
    except HTTPException:
        raise
    except Exception:
        raise _error(503) from None
