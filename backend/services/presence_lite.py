"""Transient ESPHome viewer and explicit single-outline editor. No automation or history."""

import asyncio
from contextlib import suppress
import hmac
import json
from math import isfinite
import re
import secrets
from time import monotonic

from backend.services.lite_geometry import decode_polygon, valid_polygon

_PROJECT = "EverythingSmartTechnology.Everything Presence Lite"
_ZONES = range(1, 5)
_SLOTS = range(1, 4)
_FLAGS = {"occupancy", "assumed_present"} | {
    f"zone_{n}_occupancy" for n in _ZONES
} | {f"target_{n}_active" for n in _SLOTS}
_AXES = {f"target_{n}_{axis}" for n in _SLOTS for axis in ("x", "y")}
_BOUNDS = {
    f"zone_{n}_{edge}_{axis}"
    for n in _ZONES for axis in ("x", "y") for edge in ("begin", "end")
}
_POLYGONS = {f"polygon_zone_{n}" for n in _ZONES}
_SETTINGS = _BOUNDS | _POLYGONS
_EDITABLE = _POLYGONS | {"polygon_entry_1", "polygon_entry_2"}
_EDITOR_TIMEOUT = 10
_REVISION_KEY = secrets.token_bytes(32)


def _device_tag(info):
    mac = getattr(info, "mac_address", None)
    if (info.project_name != _PROJECT or info.project_version != "1.6.0" or not isinstance(mac, str)
            or not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", mac)
            or mac.lower() in {"00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff"}):
        return None
    return hmac.digest(_REVISION_KEY, mac.lower().encode(), "sha256")


def _editor_fields(api, entities):
    fields = {}
    keys = set()
    for item in entities:
        if getattr(item, "device_id", 0):
            continue
        if isinstance(item, api.TextInfo):
            if item.key in keys:
                raise ValueError("Ambiguous text key")
            keys.add(item.key)
        if item.object_id in _EDITABLE:
            if (not isinstance(item, api.TextInfo) or item.object_id in fields
                    or item.min_length != 0 or item.max_length != 255):
                raise ValueError("Unsupported polygon field")
            fields[item.object_id] = item.key
    if fields.keys() != _EDITABLE:
        raise ValueError("Incomplete Lite inventory")
    return {key: name.removeprefix("polygon_") for name, key in fields.items()}


def _revision(info, fields, states):
    # Bind this preview to the device, exact text and field keys without
    # exposing stable identifiers or keeping a server-side copy of the map.
    data = [info.mac_address, sorted(fields.items()), sorted(states.items())]
    return hmac.digest(_REVISION_KEY, json.dumps(data).encode(), "sha256").hex()


def _polygon_configured(value):
    """Reduce the LD2450's integer-mm polygon to a flag. Never retain its text."""
    if value == "":
        return False
    if not isinstance(value, str) or len(value) > 320:
        return None
    points = value.removesuffix(";").split(";")
    if not 3 <= len(points) <= 20 or not all(
        re.fullmatch(r"-?[0-9]{1,6}:-?[0-9]{1,6}", point) for point in points
    ):
        return None
    vertices = [tuple(map(int, point.split(":"))) for point in points]
    # A line or a collapsed polygon is not a usable zone.
    area = sum(x * b - y * a for (x, y), (a, b) in zip(vertices, vertices[1:] + vertices[:1]))
    return True if area else None


def _fields(api, entities):
    """Only the Lite's root entities with known types and units are displayable."""
    fields = {}
    for item in entities:
        if getattr(item, "device_id", 0):
            continue
        name = item.object_id
        if isinstance(item, api.BinarySensorInfo) and name in _FLAGS:
            pass
        elif isinstance(item, api.SensorInfo) and (
            (name == "illuminance" and item.unit_of_measurement == "lx")
            or (name in _AXES and item.unit_of_measurement == "mm")
        ):
            pass
        elif isinstance(item, api.NumberInfo) and name in _BOUNDS:
            pass
        elif name in _POLYGONS and isinstance(item, api.TextInfo):
            pass
        else:
            continue
        if item.key in fields or name in fields.values():
            raise ValueError("Ambiguous Lite entity")
        fields[item.key] = name
    if "occupancy" not in fields.values():
        raise ValueError("Missing room occupancy")
    return fields


class LiteReader:
    """The owner route controls the lifetime. A stopped session never reconnects."""

    def __init__(self, host: str):
        self._host = host
        self._client = None
        self._task = None
        self._editor = None
        self._device = None
        self._closed = False
        self._fields = {}
        self._values = {}
        self._split = False
        self._times = {}
        self._firmware = None
        self._started = monotonic()

    def _update(self, state):
        name = self._fields.get(state.key)
        if self._closed or name is None or getattr(state, "device_id", 0):
            return
        value = None if state.missing_state else state.state
        if name in _FLAGS:
            if type(value) is not bool:
                value = None
        elif name in _POLYGONS:
            value = _polygon_configured(value)
        elif (name in _AXES and "assumed_present" in self._fields.values()
              and self._values.get("assumed_present") is not False):
            return
        elif type(value) not in (int, float) or not isfinite(value):
            value = None
        self._values[name] = value
        self._times[name] = monotonic()
        if name == "assumed_present" and value is not False:
            # v1.6 can hold occupancy and freeze active slots after target loss.
            for axis in _AXES:
                self._values.pop(axis, None)
                self._times.pop(axis, None)
        if name.endswith("_active"):
            # A second track can appear and disappear between viewer polls.
            flags = [self._values.get(f"target_{slot}_active") for slot in _SLOTS]
            if flags.count(True) > 1:
                self._split = True
            elif all(flag is False for flag in flags):
                self._split = False
        if name.endswith("_active") and value is not True:
            for axis in ("x", "y"):
                self._values.pop(name.removesuffix("active") + axis, None)

    def _latest(self):
        return max((ts for key, ts in self._times.items() if key not in _SETTINGS), default=None)

    def _viewing(self):
        latest = self._latest()
        return (not self._closed and self._device is not None and self._client is not None
                and self._client.api_version is not None and latest is not None
                and monotonic() - latest < 10)

    async def layout(self):
        result = await self._edit()
        return result if isinstance(result, dict) else None

    async def apply_zone(self, slot, points, revision, current):
        if (type(slot) is not str or f"polygon_{slot}" not in _EDITABLE
                or not valid_polygon(points) or not isinstance(revision, str)
                or not re.fullmatch("[0-9a-f]{64}", revision)):
            return "invalid"
        text = ";".join(f"{x}:{y}" for x, y in points)
        return await self._edit(slot, text, revision, current)

    async def _edit(self, slot=None, text=None, revision=None, current=None):
        if not self._viewing() or self._editor is not None:
            return "unavailable"
        self._editor = asyncio.create_task(self._exchange(slot, text, revision, current))
        try:
            return await self._editor
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            return "unavailable"
        finally:
            self._editor = None

    async def _exchange(self, slot, text, revision, current):
        """Fresh inventory and reports for each explicit preview or submission."""
        states = {}
        ready = asyncio.Event()
        sent = False
        stopped = False
        client = None

        async def disconnected(_expected):
            nonlocal stopped
            stopped = True
            ready.set()

        def receive(state):
            if (stopped or not isinstance(state, api.TextState) or getattr(state, "device_id", 0)
                    or state.key not in fields):
                return
            name = fields[state.key]
            # On 1.6.0 the restored template with no initial value explicitly
            # reports missing_state and empty text. Silence is never empty.
            value = state.state
            states[name] = None if state.missing_state and value != "" else value
            if (sent and name == slot) or (not sent and len(states) == len(fields)):
                ready.set()

        try:
            import aioesphomeapi as api

            async with asyncio.timeout(_EDITOR_TIMEOUT):
                client = api.APIClient(
                    self._host, 6053, password=None, client_info="HomeHub zone editor",
                    provide_time=False, keepalive=3,
                )
                await client.connect(on_stop=disconnected, login=True, log_errors=False)
                info, entities, _ = await client.device_info_and_list_entities()
                tag = _device_tag(info)
                if not self._viewing() or tag is None:
                    return "unavailable"
                if tag != self._device:
                    return "stale"
                fields = _editor_fields(api, entities)
                client.subscribe_states(receive)
                await ready.wait()
                if stopped or not self._viewing():
                    return "unavailable"
                observed = _revision(info, fields, states)
                if slot is None:
                    return {
                        "outlines": {k: decode_polygon(v) for k, v in states.items()},
                        "revision": observed,
                    }
                if observed != revision:
                    return "stale"
                if decode_polygon(states[slot]) is None:
                    return "unavailable"
                key = next(k for k, name in fields.items() if name == slot)
                ready.clear()
                if current() is not True or not self._viewing():
                    return "unavailable"
                if states[slot] == text:
                    return "confirmed"
                sent = True
                client.text_command(key, text)
                await ready.wait()
                if stopped or states[slot] != text or current() is not True or not self._viewing():
                    return "unconfirmed"
                return "confirmed"
        except asyncio.CancelledError:
            if not self._closed:
                raise
            return "unconfirmed" if sent else "unavailable"
        except Exception:
            return "unconfirmed" if sent else "unavailable"
        finally:
            stopped = True
            states.clear()
            if client is not None:
                with suppress(Exception):
                    await client.disconnect(force=True)

    async def _drop(self):
        self._closed = True
        self._device = None
        if self._editor and not self._editor.done():
            if not self._editor.cancelling():
                self._editor.cancel()
            await asyncio.gather(self._editor, return_exceptions=True)
        self._split = False
        self._values.clear()
        self._times.clear()
        self._fields.clear()
        if self._client:
            client, self._client = self._client, None
            await client.disconnect(force=True)

    async def _connect(self):
        async def stopped(_expected):
            await self._drop()

        try:
            import aioesphomeapi as api

            async with asyncio.timeout(18):
                self._client = client = api.APIClient(
                    self._host, 6053, password=None, client_info="HomeHub viewer",
                    provide_time=False, keepalive=3,
                )
                await client.connect(on_stop=stopped, login=True, log_errors=False)
                info, entities, _ = await client.device_info_and_list_entities()
                if self._closed or info.project_name != _PROJECT:
                    await self._drop()
                    return
                if re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", info.project_version):
                    self._firmware = info.project_version
                self._device = _device_tag(info)
                self._fields = _fields(api, entities)
                client.subscribe_states(self._update)
        except Exception:
            # Never send addresses, entity details or transport exceptions to the UI.
            await self._drop()

    async def close(self):
        await self._drop()
        if self._task and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    def _configured(self, index):
        # v1.6 uses only polygons. Never fall back to stale rectangles when
        # a polygon is empty or unknown on a device advertising both.
        if _POLYGONS.intersection(self._fields.values()):
            return self._values.get(f"polygon_zone_{index}")
        x1, x2, y1, y2 = (
            self._values.get(f"zone_{index}_{edge}_{axis}")
            for axis in ("x", "y") for edge in ("begin", "end")
        )
        if None in (x1, x2, y1, y2):
            return None
        return x1 != x2 and y1 != y2

    def _track(self, slot, now):
        key = f"target_{slot}_"
        active = self._values.get(key + "active")
        x, y = self._values.get(key + "x"), self._values.get(key + "y")
        track = {
            "slot": slot,
            "state": "active" if active is True else "inactive" if active is False else "unknown",
            "x_mm": None, "y_mm": None, "age_ms": None, "updated_axis": "none",
        }
        if (active is not True or x is None or y is None or not (x or y)
                or not (-6000 <= x <= 6000 and 0 <= y <= 6000)):
            return track
        # ESPHome can update each axis independently. Age is the time since
        # the latest coordinate report, never the age of a verified radar fix.
        dx, dy = now - self._times[key + "x"], now - self._times[key + "y"]
        track.update(x_mm=round(x), y_mm=round(y), age_ms=min(60000, int(min(dx, dy) * 1000)))
        if dx < 3 and dy < 3:
            track["updated_axis"] = "both"
        elif dx < 3:
            track["updated_axis"] = "x"
        elif dy < 3:
            track["updated_axis"] = "y"
        return track

    async def snapshot(self) -> dict:
        if self._closed:
            return {"status": "offline"}
        if self._task is None:
            self._task = asyncio.create_task(self._connect())
        now = monotonic()
        get = self._values.get
        # Flags report changes only. They are last-reported states within
        # this connection, never evidence that a new radar scan occurred.
        latest = self._latest()
        # v1.6 sends changes, including filtered illuminance. A quiet room can
        # have no entity updates for minutes on a healthy keepalive connection.
        # Keep the display only. The trial and editor still require _viewing().
        quiet_link = (self._device is not None
                      and getattr(self._client, "api_version", None) is not None)
        if ((latest is None and now - self._started >= 20)
                or (latest is not None and now - latest >= 10 and not quiet_link)):
            await self.close()
            return {"status": "offline"}
        if latest is None:
            return {"status": "waiting"}
        # Keep active slot diagnostics separate from the editor's fresh pairs.
        tracks = [self._track(slot, now) for slot in _SLOTS]
        targets = [
            {key: track[key] for key in ("slot", "x_mm", "y_mm")}
            for track in tracks if track["updated_axis"] == "both"
        ]
        lux = get("illuminance")
        extra = {}
        if lux is not None:
            age = now - self._times["illuminance"]
            if 0 <= lux <= 100000 and 10 <= age < 600:
                extra = {"last_lux": lux, "lux_age_s": int(age)}
            if not (0 <= lux <= 100000 and 0 <= age < 10):
                lux = None
        configured = [self._configured(n) for n in _ZONES]
        return {
            "status": "ok", "firmware": self._firmware, "lux": lux, **extra,
            "occupied": get("occupancy"), "assumed": get("assumed_present"),
            "targets": targets, "tracks": tracks, "zone_configured": configured,
            "zones": [get(f"zone_{n}_occupancy") if configured[n - 1] is True else None for n in _ZONES],
        }
