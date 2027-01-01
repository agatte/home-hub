"""Direct owner access to the Lite viewer, editor and independent brightness input."""

import asyncio
from ipaddress import IPv4Address, IPv4Network
import json
from math import ceil
import re
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.requests import ClientDisconnect

from backend.api import owner_session
from backend.api.auth import TUNNEL_ORIGIN_HEADER
from backend.api.routes import host
from backend.config import settings
from backend.services.lite_geometry import valid_polygon

router = APIRouter(prefix="/api/owner", include_in_schema=False)
_HEADERS = {
    "Cache-Control": "private, no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}
_LAN = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
_IDLE = 5.0
_CHECK = 0.5
_TIMEOUT = 4.0
_EDITOR_TIMEOUT = 12.0
_SLOTS = {"zone_1", "zone_2", "zone_3", "zone_4", "entry_1", "entry_2"}


def _owner(request: Request) -> str:
    headers = request.headers
    if (
        TUNNEL_ORIGIN_HEADER in headers
        or headers.getlist("sec-fetch-site") != ["same-origin"]
        or headers.getlist("sec-fetch-mode") != ["same-origin"]
        or headers.getlist("sec-fetch-dest") != ["empty"]
        or len(headers.getlist("origin")) > 1
        or len(headers.getlist("host")) != 1
        or not (owner_session.valid_session(request) if request.method == "POST"
                else owner_session.valid_same_origin_owner_read(request))
    ):
        raise HTTPException(404, "Not Found", headers=_HEADERS)
    return request.cookies[owner_session.COOKIE]


def _allowed(state, engine, revision) -> bool:
    try:
        return (
            state.bootstrap_ready is True
            and state.automation is engine
            and type(revision) is int and engine._mode_transition_revision == revision
            and engine.house_state == "home"
            and engine.current_mode in ("idle", "working", "gaming", "watching", "relax", "social", "cooking")
            and state.away_manager.away is False
            and engine.host_return_hold_active is False
            and getattr(state, "travel_armed", False) is False
            and not host.STATE_FILE.exists()
            and not host.RETURNING_HOME_STATE_FILE.exists()
        )
    except (AttributeError, OSError, ValueError):
        return False


def _new_reader(address):
    from backend.services.presence_lite import LiteReader

    return LiteReader(address)


def _private_address(address):
    try:
        return bool(address and any(IPv4Address(address) in network for network in _LAN))
    except (ValueError, TypeError):
        return False


def install_brightness(state, preference):
    """Separate subscription. No viewer, zone reader or trial is created here."""
    from backend.services.lite_brightness import LiteBrightness

    engine = state.automation
    address = settings.PRESENCE_LITE_HOST

    def allowed():
        return (settings.PRESENCE_LITE_HOST == address
                and _allowed(state, engine, getattr(engine, "_mode_transition_revision", None))
                and getattr(engine, "override_mode", None) != "sleeping")

    meter = LiteBrightness(address if _private_address(address) else None, allowed)
    engine._lite_brightness = meter
    if preference is None or not isinstance(preference, dict) or (
        preference and (preference.keys() != {"enabled"} or type(preference["enabled"]) is not bool)
    ):
        meter.preference_confirmed = False
    elif preference.get("enabled") is True:
        meter.start()
    return meter


class _Comparison:
    """Optional, session-local comparison. No input is sent back to automation."""

    def __init__(self, outlines, rooms, mode):
        from backend.services.lite_camera_evidence import CameraEvidence
        from backend.services.lite_combined import CombinedObserver

        self.camera = CameraEvidence()
        self.observer = CombinedObserver(*outlines, *(int(key[-1]) for key in rooms))
        self.seconds = {"confirmed": 0., "conflict": 0., "unknown": 0.}
        self.labels = dict(room="unknown", camera="unknown", mode=mode, light="unknown")
        self.previous = None

    def _light(self, reader, now):
        # Repeated polls of one report cannot confirm a band or extend its life.
        value = reader._values.get("illuminance")
        stamp = reader._times.get("illuminance")
        if (type(value) not in (int, float) or not 0 <= value < float("inf")
                or type(stamp) not in (int, float) or not 0 <= now - stamp < 10):
            self.previous = None
            return "unknown"
        band = "low" if value <= 20 else "bright" if value >= 180 else "mid"
        prior = self.previous
        self.previous = stamp, band
        if prior and band == prior[1]:
            if stamp == prior[0]:
                return self.labels["light"]
            if 0 < stamp - prior[0] < 10:
                return band
        return "unknown"

    def tick(self, state, reader, now, elapsed):
        room = self.labels["room"]
        key = "unknown"
        if elapsed <= 1:
            if room in ("bed", "desk", "couch", "kitchen"):
                key = "confirmed"
            elif room == "conflict":
                key = "conflict"
        self.seconds[key] += elapsed
        camera, stamp = self.camera.sample(state, now)
        self.labels.update(camera=camera or "unknown", light=self._light(reader, now),
                           room=self.observer.sample(reader, now, camera, stamp))

    def result(self):
        return {**self.labels, **{k + "_s": int(v) for k, v in self.seconds.items()}}


class _Shadow:
    """Bound to one owner session and one already connected reader."""

    def __init__(self, token, observer, comparison=None):
        self.comparison = comparison
        self.token = token
        self.observer = observer
        self.last = time.monotonic()
        self.until = self.last + 900
        self.room = "unknown"
        self.seconds = {"couch": 0., "kitchen": 0., "unknown": 0.}

    def tick(self, reader, state=None):
        now = time.monotonic()
        elapsed = now - self.last
        # Never credit a stalled loop or a held point as confirmed coverage.
        key = self.room if elapsed <= 1 and self.room in self.seconds else "unknown"
        self.seconds[key] += elapsed
        self.last = now
        self.room = self.observer.sample(reader, now)
        if self.comparison:
            self.comparison.tick(state, reader, now, elapsed)

    def result(self):
        return JSONResponse({
            **({"comparison": self.comparison.result()} if self.comparison else {}),
            "status": "running", "remaining_s": ceil(self.until - time.monotonic()),
            "room": self.room, **{k + "_s": int(v) for k, v in self.seconds.items()},
        }, headers=_HEADERS)


class _View:
    """One app-local stream. It never publishes observations to automation."""

    def __init__(self, state, engine, revision, address):
        self.state = state
        self.engine = engine
        self.revision = revision
        self.address = address
        self.reader = _new_reader(address)
        self.viewers = {}
        self.shadow = None
        self.starting = None
        self.stop_epoch = 0
        self.pending = None
        self.editor = None
        self.editor_token = None
        self.closing = None
        self.watch = asyncio.create_task(self._watch())

    def active(self):
        now = time.monotonic()
        # Only a live, already authenticated session can extend this view.
        # A revoked cookie must not cause the guard to reopen session storage.
        self.viewers = {
            token: until for token, until in self.viewers.items()
            if now < until and now < owner_session._sessions.get(token, 0)
        }
        trial = self.shadow
        if trial and (now >= trial.until or now >= owner_session._sessions.get(trial.token, 0)):
            self.shadow = None
        return (
            self.closing is None and (bool(self.viewers) or self.shadow is not None) and self.state.lite_view is self
            and settings.PRESENCE_LITE_HOST == self.address
            and _allowed(self.state, self.engine, self.revision)
        )

    async def _watch(self):
        while self.active():
            if self.editor is not None and self.editor_token not in self.viewers:
                self.cancel_editor()
            if self.shadow:
                try:
                    if not self.reader._viewing():
                        break
                    self.shadow.tick(self.reader, self.state)
                except Exception:
                    break
            await asyncio.sleep(_CHECK)
        await self.close()

    def cancel_editor(self):
        if self.editor is not None and not self.editor.cancelling():
            self.editor.cancel()

    async def close(self):
        if self.state.lite_view is not self:
            return
        if self.closing is None:
            self.viewers.clear()
            self.shadow = None
            if self.watch is not asyncio.current_task():
                self.watch.cancel()
            if self.pending is not None:
                self.pending.cancel()
            self.cancel_editor()
            self.closing = asyncio.create_task(self._disconnect())
        await asyncio.shield(self.closing)

    async def _disconnect(self):
        try:
            if self.editor is not None:
                await asyncio.gather(self.editor, return_exceptions=True)
            await self.reader.close()
        finally:
            self.state.lite_view = None

    async def snapshot(self, token):
        self.viewers[token] = time.monotonic() + _IDLE
        if self.pending is None or self.pending.done():
            self.pending = asyncio.create_task(self._read())
        try:
            return await asyncio.shield(self.pending)
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                self.viewers.pop(token, None)
                raise
            return {"status": "paused"}

    async def _read(self):
        if not self.active():
            return {"status": "paused"}
        try:
            async with asyncio.timeout(_TIMEOUT):
                return await self.reader.snapshot()
        except Exception:
            # No exception text, sensor identifiers or previous good reading.
            return {"status": "offline"}


async def close_view(state):
    view = getattr(state, "lite_view", None)
    if view is not None:
        await view.close()


@router.get("/presence-lite")
async def presence_lite(request: Request):
    token = _owner(request)
    state = request.app.state
    address = settings.PRESENCE_LITE_HOST
    engine = getattr(state, "automation", None)
    revision = getattr(engine, "_mode_transition_revision", None)
    view = getattr(state, "lite_view", None)
    if view is not None and not view.active():
        await view.close()
        return JSONResponse({"status": "paused"}, headers=_HEADERS)
    if not address:
        return JSONResponse({"status": "disabled"}, headers=_HEADERS)
    if not _allowed(state, engine, revision):
        return JSONResponse({"status": "paused"}, headers=_HEADERS)
    try:
        if view is None:
            if not _private_address(address):
                return JSONResponse({"status": "disabled"}, headers=_HEADERS)
            state.lite_view = view = _View(state, engine, revision, address)
    except Exception:
        return JSONResponse({"status": "offline"}, headers=_HEADERS)
    result = await view.snapshot(token)
    try:
        _owner(request)
    finally:
        if not view.active():
            await view.close()
    if not view.active():
        return JSONResponse({"status": "paused"}, headers=_HEADERS)
    if result.get("status") == "offline":
        await view.close()
    return JSONResponse(result, headers=_HEADERS)


def _valid_revision(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError
    return fields


async def _private_json(request):
    # Keep private outlines out of framework validation errors and logs.
    if request.headers.getlist("content-type") != ["application/json"]:
        return None
    raw = bytearray()
    try:
        async with asyncio.timeout(_TIMEOUT):
            async for chunk in request.stream():
                if len(raw) + len(chunk) > 2048:
                    return None
                raw.extend(chunk)
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_fields)
    except (ClientDisconnect, ValueError, RecursionError, TimeoutError):
        return None
    return data


async def _edit_body(request):
    data = await _private_json(request)
    if (isinstance(data, dict) and data.keys() == {"slot", "points", "revision", "confirmed"}
            and data["confirmed"] is True and isinstance(data["slot"], str)
            and data["slot"] in _SLOTS and valid_polygon(data["points"])
            and _valid_revision(data["revision"])):
        return data
    return None


def _reply(status):
    return JSONResponse({"status": status}, headers=_HEADERS)


def _brightness_result(state, meter):
    from backend.services.couch_brightness import couch_input

    data = meter.describe()
    data["eligible"] = data["status"] == "ready" and couch_input(state.automation) is not None
    return JSONResponse(data, headers=_HEADERS)


@router.get("/presence-lite/brightness")
async def brightness_status(request: Request):
    _owner(request)
    state = request.app.state
    meter = getattr(state, "lite_brightness", None)
    if meter is None:
        raise HTTPException(503, "Light meter unavailable", headers=_HEADERS)
    return _brightness_result(state, meter)


@router.post("/presence-lite/brightness")
async def brightness_preference(request: Request):
    from backend.api.routes.routines import save_setting
    from backend.services.lite_brightness import SETTING

    token = _owner(request)
    data = await _private_json(request)
    if (not isinstance(data, dict) or data.keys() != {"enabled", "confirmed"}
            or data["confirmed"] is not True or type(data["enabled"]) is not bool):
        raise HTTPException(400, "Confirm the brightness choice", headers=_HEADERS)
    enabled = data["enabled"]
    state = request.app.state
    meter = getattr(state, "lite_brightness", None)
    if meter is None or (enabled and not meter.address):
        raise HTTPException(503, "Light meter unavailable", headers=_HEADERS)

    async def change():
        if meter.preference_lock.locked():
            raise HTTPException(409, "Brightness change in progress", headers=_HEADERS)
        async with meter.preference_lock:
            if (_owner(request) != token or state.lite_brightness is not meter
                    or state.bootstrap_ready is not True):
                raise HTTPException(409, "Check the current setting", headers=_HEADERS)
            meter.preference_confirmed = False
            if not enabled:
                await meter.close()
            try:
                await save_setting(SETTING, {"enabled": enabled})
            except Exception:
                raise HTTPException(503, "Brightness save unconfirmed", headers=_HEADERS) from None
            meter.preference_confirmed = True
            if enabled and state.bootstrap_ready is True and state.lite_brightness is meter:
                meter.start()

    # A closed browser cannot interrupt persistence halfway through an opt-out.
    await asyncio.shield(change())
    _owner(request)
    return _brightness_result(state, meter)


async def _editor(request, *, write, rooms=None, combined=False):
    token = _owner(request)
    view = getattr(request.app.state, "lite_view", None)

    def current():
        try:
            return (view is not None and view.active() and token in view.viewers
                    and _owner(request) == token)
        except HTTPException:
            return False

    # Neither opening the editor nor posting an edit starts or extends a view.
    if not current() or view.editor is not None or view.shadow is not None:
        return _reply("unavailable")
    if write:
        data = await _edit_body(request)
        if data is None:
            return _reply("invalid")
        if not current() or view.editor is not None or view.shadow is not None:
            return _reply("unavailable")

    async def run():
        if not current():
            return _reply("unavailable")
        async with asyncio.timeout(_EDITOR_TIMEOUT):
            if write:
                status = await view.reader.apply_zone(
                    data["slot"], data["points"], data["revision"], current
                )
                if current() and status in ("confirmed", "stale", "invalid", "unavailable"):
                    return _reply(status)
                return _reply("unconfirmed")
            layout = await view.reader.layout()
            if current() and isinstance(layout, dict) and _valid_revision(layout.get("revision")):
                outlines = layout.get("outlines")
                if isinstance(outlines, dict) and outlines.keys() == _SLOTS and all(
                    points is None or points == [] or valid_polygon(points)
                    for points in outlines.values()
                ):
                    if rooms:
                        return tuple(outlines[name] for name in rooms)
                    return JSONResponse(
                        {"revision": layout["revision"], "outlines": outlines}, headers=_HEADERS
                    )
            return _reply("unavailable")

    # Reserve the reader without awaiting or queueing another owner's stale edit.
    if rooms:
        view.starting = token
    view.editor_token = token
    view.editor = task = asyncio.create_task(run())

    async def watch_client():
        # Aborting a fetch need not cancel an ASGI handler. Stop any remaining
        # work even if another open tab keeps the underlying viewer alive.
        try:
            while (await request.receive())["type"] == "http.request":
                continue
        except (ClientDisconnect, OSError):
            pass
        if view.editor is task:
            view.cancel_editor()

    watcher = asyncio.create_task(watch_client())
    try:
        result = await task
    except asyncio.CancelledError:
        if asyncio.current_task().cancelling():
            raise
        result = None
    except Exception:
        # A failed confirmation may still have changed the device. Never retry.
        result = None
    finally:
        watcher.cancel()
        try:
            await asyncio.gather(watcher, return_exceptions=True)
        finally:
            view.editor = view.editor_token = None
    _owner(request)
    if result is None or not current():
        return _reply("unconfirmed" if write else "unavailable")
    if rooms:
        from backend.services.lite_room_trial import LiteRoomObserver

        if (view.starting != token or not isinstance(result, tuple)
                or not all(valid_polygon(points) for points in result)
                or view.reader._firmware != "1.6.0" or not view.reader._viewing()):
            return _reply("unavailable")
        comparison = _Comparison(result, rooms, view.engine.current_mode) if combined else None
        view.shadow = _Shadow(token, LiteRoomObserver(*result), comparison)
        return view.shadow.result()
    return result


@router.get("/presence-lite/layout")
async def presence_lite_layout(request: Request):
    return await _editor(request, write=False)


@router.post("/presence-lite/zone")
async def presence_lite_zone(request: Request):
    return await _editor(request, write=True)


@router.get("/presence-lite/shadow")
async def shadow_status(request: Request):
    token = _owner(request)
    view = getattr(request.app.state, "lite_view", None)
    if view and view.active() and view.shadow and view.shadow.token == token:
        if not view.reader._viewing():
            await view.close()
            return _reply("idle")
        return view.shadow.result()
    return _reply("idle")


@router.post("/presence-lite/shadow")
async def shadow_control(request: Request):
    token = _owner(request)
    view = getattr(request.app.state, "lite_view", None)
    epoch = view.stop_epoch if view else None
    data = await _private_json(request)
    if _owner(request) != token or view is not getattr(request.app.state, "lite_view", None):
        return _reply("unavailable")
    if data == {"action": "stop"}:
        if view:
            view.stop_epoch += 1
        if view and view.starting == token:
            view.starting = None
        if view and view.shadow and view.shadow.token == token:
            view.shadow = None
            if not view.active():
                await view.close()
        return _reply("idle")
    if (view and epoch == view.stop_epoch and isinstance(data, dict)
            and (data.keys() == {"action", "couch", "kitchen"}
                 or (data.keys() == {"action", "couch", "kitchen", "combined"}
                     and data["combined"] is True))
            and data["action"] == "start" and data["couch"] != data["kitchen"]
            and all(isinstance(k, str) and k.startswith("zone_") and k in _SLOTS
                    for k in (data["couch"], data["kitchen"]))):
        try:
            return await _editor(request, write=False, rooms=(data["couch"], data["kitchen"]),
                                 combined=data.get("combined", False))
        finally:
            if view and view.starting == token and view.editor is None:
                view.starting = None
    return _reply("unavailable")
