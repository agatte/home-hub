"""Serve one owner-configured private walkthrough as an offline document."""

import stat
from pathlib import Path

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import FileResponse

from backend.api.owner_session import valid_same_origin_owner_read
from backend.config import settings

router = APIRouter(prefix="/api/owner", tags=["owner"])
_HEADERS = {
    "Cache-Control": "private, no-store",
    "Content-Security-Policy": (
        "sandbox allow-scripts; default-src 'none'; "
        "script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        "connect-src data: blob:; img-src data: blob:; media-src data: blob:; font-src data:; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-DNS-Prefetch-Control": "off",
    "X-Frame-Options": "SAMEORIGIN",
}


async def _authorized_walkthrough_file(request: Request) -> str | None:
    # Same-loop check with owner logout, before the worker reads the file.
    configured = settings.HOME_HUB_APARTMENT_WALKTHROUGH_FILE
    is_frame = (request.headers.get("sec-fetch-mode"), request.headers.get("sec-fetch-dest")) == (
        "navigate", "iframe",
    )
    is_probe = (request.headers.get("sec-fetch-mode"), request.headers.get("sec-fetch-dest")) == (
        "same-origin", "empty",
    )
    if (
        not configured
        or not (is_probe if request.method == "HEAD" else is_frame)
        or not valid_same_origin_owner_read(request)
    ):
        return None
    return configured


@router.api_route("/apartment-walkthrough", methods=["GET", "HEAD"], include_in_schema=False)
def apartment_walkthrough(
    request: Request,
    configured: str | None = Depends(_authorized_walkthrough_file),
) -> Response:
    if configured is None:
        return Response(status_code=404, headers=_HEADERS)

    path = Path(configured)
    if not path.is_absolute() or path.suffix.lower() not in (".html", ".htm"):
        return Response(status_code=404, headers=_HEADERS)
    try:
        file_stat = path.stat()
    except (OSError, ValueError):
        return Response(status_code=404, headers=_HEADERS)
    if not stat.S_ISREG(file_stat.st_mode) or not file_stat.st_size:
        return Response(status_code=404, headers=_HEADERS)
    if request.method == "HEAD":
        return Response(status_code=204, headers=_HEADERS)

    return FileResponse(
        path, stat_result=file_stat, media_type="text/html; charset=utf-8", headers=_HEADERS,
    )
