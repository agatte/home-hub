"""One transient, display-only ESPHome subscription. No automation or history."""

import asyncio
from math import isfinite
import re
from time import monotonic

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
        self._closed = False
        self._fields = {}
        self._values = {}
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
        if name.endswith("_active") and value is not True:
            for axis in ("x", "y"):
                self._values.pop(name.removesuffix("active") + axis, None)

    async def _drop(self):
        self._closed = True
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

    async def snapshot(self) -> dict:
        if self._closed:
            return {"status": "offline"}
        if self._task is None:
            self._task = asyncio.create_task(self._connect())
        now = monotonic()
        get = self._values.get
        # Flags report changes only. They are last-reported states within
        # this connection, never evidence that a new radar scan occurred.
        latest = max((ts for key, ts in self._times.items() if key not in _SETTINGS), default=None)
        if (latest is None and now - self._started >= 20) or (latest is not None and now - latest >= 10):
            await self.close()
            return {"status": "offline"}
        if latest is None:
            return {"status": "waiting"}
        targets = []
        for slot in _SLOTS:
            key = f"target_{slot}_"
            x, y = get(key + "x"), get(key + "y")
            updated = min(self._times.get(key + a, float("-inf")) for a in ("x", "y"))
            if (get(key + "active") is True and x is not None and y is not None
                    and -6000 <= x <= 6000 and 0 <= y <= 6000 and (x or y)
                    and now - updated < 3):
                targets.append({"slot": slot, "x_mm": round(x), "y_mm": round(y)})
        lux = get("illuminance")
        if lux is not None and (lux < 0 or now - self._times["illuminance"] >= 10):
            lux = None
        configured = [self._configured(n) for n in _ZONES]
        return {
            "status": "ok", "firmware": self._firmware, "lux": lux,
            "occupied": get("occupancy"), "assumed": get("assumed_present"),
            "targets": targets, "zone_configured": configured,
            "zones": [get(f"zone_{n}_occupancy") if configured[n - 1] is True else None for n in _ZONES],
        }
