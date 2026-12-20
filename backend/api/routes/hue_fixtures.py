"""Direct owner-only discovery, enrollment and native gradient controls."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.api.auth import TUNNEL_ORIGIN_HEADER, require_direct_owner
from backend.api.owner_session import valid_same_origin_owner_read, valid_session
from backend.api.routes import host
from backend.services.hue_gradient import MAX_POINTS

router = APIRouter(prefix="/api/lighting/fixtures", tags=["lights"])
_PRIVATE = {
    "Cache-Control": "private, no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}
_Color = Annotated[str, Field(pattern=r"^#[a-fA-F0-9]{6}$", max_length=7)]


class _Target(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    token: str = Field(pattern=r"^[a-f0-9]{64}$", max_length=64)


class Assignment(_Target):
    enabled: bool


class Adjustment(_Target):
    on: bool | None = None
    brightness: int | None = Field(default=None, ge=1, le=100)
    color: _Color | None = None
    points: list[_Color] | None = Field(default=None, min_length=2, max_length=MAX_POINTS)
    mode: str | None = Field(default=None, min_length=1, max_length=48)
    resume: bool | None = None

    @model_validator(mode="after")
    def validate_action(self):
        keys = self.model_fields_set - {"token"}
        if (not keys or any(getattr(self, k) is None for k in keys)
                or ("resume" in keys and (self.resume is not True or keys != {"resume"}))
                or (self.on is False and keys != {"on"})
                or ("mode" in keys and "points" not in keys)
                or {"color", "points"} <= keys
                or self.color == "#000000" or "#000000" in (self.points or ())):
            raise ValueError("Invalid lamp action")
        return self

    def command(self, link) -> dict:
        state = {}
        if self.on is not None:
            state["on"] = self.on
        if self.brightness is not None:
            state["bri"] = round(self.brightness * 254 / 100)
        if self.color is not None:
            state["color"] = self.color
        if self.points:
            mode = self.mode or "interpolated_palette"
            if len(self.points) > link.max_points or mode not in link.modes:
                raise HTTPException(422, "Unsupported gradient", headers=_PRIVATE)
            state.update(gradient=tuple(self.points), gradient_mode=mode)
        return state


def _allowed(request: Request) -> bool:
    state = request.app.state
    if (TUNNEL_ORIGIN_HEADER in request.headers or getattr(state, "travel_armed", False)
            or getattr(state.automation, "host_return_hold_active", False)
            or host.STATE_FILE.exists() or host.RETURNING_HOME_STATE_FILE.exists()):
        return False
    if request.method == "GET":
        return (
            request.headers.get("sec-fetch-mode") == "same-origin"
            and request.headers.get("sec-fetch-dest") == "empty"
            and valid_same_origin_owner_read(request)
        )
    return valid_session(request)


def _check(request: Request) -> None:
    if not _allowed(request):
        raise HTTPException(403, "Owner access required", headers=_PRIVATE)


def _result(status: str) -> JSONResponse:
    if status == "acknowledged":
        return JSONResponse({"status": status}, headers=_PRIVATE)
    if status == "unavailable":
        raise HTTPException(503, "unavailable", headers=_PRIVATE)
    detail = {"denied": "conflict", "changed": "changed"}.get(status, "unconfirmed")
    raise HTTPException(409, detail, headers=_PRIVATE)


@router.get("")
async def fixtures(request: Request) -> JSONResponse:
    _check(request)
    data = await request.app.state.hue_fixtures.report()
    _check(request)
    return JSONResponse(data, headers=_PRIVATE)


@router.put("/bedroom-gradient", dependencies=[Depends(require_direct_owner)])
async def assign(payload: Assignment, request: Request) -> JSONResponse:
    _check(request)
    status = await request.app.state.hue_fixtures.assign(
        payload.token, payload.enabled, context_valid=lambda: _allowed(request),
    )
    _check(request)
    return _result(status)


@router.put("/bedroom-gradient/state", dependencies=[Depends(require_direct_owner)])
async def adjust(payload: Adjustment, request: Request) -> JSONResponse:
    _check(request)
    registry = request.app.state.hue_fixtures
    engine = request.app.state.automation
    link = registry.selected(payload.token)
    if link is None:
        return _result("changed")
    if not registry.current(link):
        return _result("unavailable")

    def context_valid():
        return registry.current(link) and _allowed(request)

    if payload.resume:
        result = await engine.resume_bedroom_gradient(link, context_valid=context_valid)
    else:
        result = await engine.dispatch_bedroom_gradient(
            link, payload.command(link), context_valid=context_valid,
        )
    _check(request)
    return _result(result.status)
