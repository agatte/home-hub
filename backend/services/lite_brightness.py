"""Opt-in, light-only EPL input. It cannot start a mode or send Hue commands."""

import asyncio
from contextlib import suppress
from dataclasses import dataclass
from math import isfinite
from threading import RLock
from time import monotonic

from backend.services.presence_lite import _PROJECT

SETTING = "lite_brightness"
# The BH1750 firmware filters small changes. A connected, quiet device does
# not prove the age of its first value. Never renew a report on a timer.
MAX_AGE = 600
SETTLE = 30
FACTORS = {"dark": 1.10, "balanced": 1.0, "bright": 0.90}


@dataclass(frozen=True)
class LightSnapshot:
    generation: int
    band: str
    deadline: float


def _band(lux, prior):
    # A dead band on each side keeps small changes in reflected lamp light
    # from immediately reversing the previous decision.
    if lux <= 9 or (prior == "dark" and lux < 15):
        return "dark"
    if lux >= 45 or (prior == "bright" and lux > 32):
        return "bright"
    return "balanced"


def _light_key(api, entities):
    matches = [item for item in entities if not getattr(item, "device_id", 0)
               and item.object_id == "illuminance"]
    if len(matches) != 1:
        return None
    item = matches[0]
    if (not isinstance(item, api.SensorInfo) or item.unit_of_measurement != "lx"
            or sum(e.key == item.key for e in entities) != 1):
        return None
    return item.key


class LiteBrightness:
    """One private subscription independent of the map, editor and trial.

    Only the latest illuminance and band timing survive a callback. A new
    connection starts from scratch. No coordinate, occupancy or history store.
    """

    def __init__(self, address, allowed):
        self.address = address
        self._allowed = allowed
        self.enabled = False
        self._runner = None
        self._lock = RLock()
        self._generation = 0
        self._reset("off")
        self.preference_lock = asyncio.Lock()
        self.preference_confirmed = True

    def _reset(self, state):
        with self._lock:
            self._generation += 1
            self._state = state
            self._lux = self._since = self._received = self._band = None
            self._live = False
            self._connection = None

    def _receive(self, token, value):
        if token is not self._connection or token is None or not self._permitted():
            return
        with self._lock:
            if token is not self._connection:
                return
            now = monotonic()
            if (type(value) not in (int, float) or not isfinite(value)
                    or not 0 <= value <= 100000):
                self._reset("waiting")
                self._connection = token
                return
            if self._lux == value:
                return  # duplicate publication is not independent evidence
            if self._received is not None and not 0 <= now - self._received < MAX_AGE:
                self._band = self._since = None
            # Never inherit a hysteresis decision from an initial, possibly
            # cached number. Only independent reports can set a prior band.
            band = _band(value, self._band if self._live else None)
            self._live = self._lux is not None
            if band != self._band or self._since is None:
                self._since = now if self._live else None
            self._lux, self._band, self._received = value, band, now
            self._generation += 1

    def _phase(self, now):
        if self._received is None:
            return self._state
        if not 0 <= now - self._received < MAX_AGE:
            return "stale"
        if not self._live:
            return "waiting"
        return "ready" if now - self._since >= SETTLE else "settling"

    def pause(self):
        """Retire this connection synchronously, before any asynchronous cleanup."""
        if self.enabled:
            self._reset("paused")

    def _permitted(self):
        allowed = self.enabled and bool(self.address) and self._allowed() is True
        # A callback or owner check can see a hold before the listener's
        # next half-second tick. Retire that session as soon as it is seen.
        if not allowed and self._connection is not None:
            self.pause()
        return allowed

    def describe(self):
        permitted = self._permitted()
        with self._lock:
            now = monotonic()
            phase = self._phase(now)
            if not self.enabled:
                phase = "off"
            elif not self.address:
                phase = "not_configured"
            elif not permitted:
                phase = "paused"
            show = permitted and self._received is not None and now >= self._received
            return {"enabled": self.enabled, "status": phase,
                    "preference_confirmed": self.preference_confirmed,
                    "lux": self._lux if show else None,
                    "age_s": int(now - self._received) if show else None,
                    "band": self._band if phase == "ready" else None}

    def health(self):
        """Bounded installation check. No values, bands, zones or camera decisions."""
        info = self.describe()
        return {"enabled": self.enabled, "status": info["status"],
                "receiving": info["lux"] is not None and info["status"] != "stale",
                "preference_confirmed": self.preference_confirmed}

    def snapshot(self):
        if not self._permitted():
            return None
        with self._lock:
            if self._phase(monotonic()) == "ready":
                return LightSnapshot(self._generation, self._band, self._received + MAX_AGE)
        return None

    def _matches_locked(self, snapshot):
        # Called from the worker under the source gate and this channel lock.
        return (self.enabled and self._connection is not None
                and snapshot.generation == self._generation
                and self._received <= monotonic() < snapshot.deadline)

    def _disconnect(self, token):
        with self._lock:
            if self._connection is token:
                self._reset("offline")

    async def _listen(self):
        import aioesphomeapi as api

        if not self._permitted():
            return
        token = object()
        self._connection = token
        client = api.APIClient(self.address, 6053, password=None, client_info="HomeHub brightness",
                               provide_time=False, keepalive=3)

        async def stopped(*_):
            self._disconnect(token)

        try:
            async with asyncio.timeout(18):
                await client.connect(on_stop=stopped, login=True, log_errors=False)
                info, entities, _ = await client.device_info_and_list_entities()
                key = _light_key(api, entities)
                if (info.project_name != _PROJECT or info.project_version != "1.6.0"
                        or key is None or not self._permitted() or self._connection is not token):
                    return

                def update(report):
                    if (isinstance(report, api.SensorState) and report.key == key
                            and not getattr(report, "device_id", 0)):
                        self._receive(token, None if report.missing_state else report.state)

                self._state = "waiting"
                client.subscribe_states(update)
            while self._connection is token:
                await asyncio.sleep(0.5)
        finally:
            self._disconnect(token)
            with suppress(Exception):
                await asyncio.wait_for(client.disconnect(), 4)

    async def _run(self):
        listener = None
        retry_at = 0
        try:
            while self.enabled:
                if not self._permitted():
                    self.pause()
                    retry_at = 0
                    if listener is not None:
                        listener.cancel()
                        await asyncio.gather(listener, return_exceptions=True)
                        listener = None
                elif listener is None and monotonic() >= retry_at:
                    self._reset("connecting")
                    listener = asyncio.create_task(self._listen())
                elif listener is not None and listener.done():
                    # Never publish a transport error, device address or metadata.
                    await asyncio.gather(listener, return_exceptions=True)
                    if self._state != "paused":
                        self._reset("offline")
                        retry_at = monotonic() + 60
                    listener = None
                await asyncio.sleep(0.5)
        finally:
            self._reset("offline" if self.enabled else "off")
            if listener is not None:
                listener.cancel()
                await asyncio.gather(listener, return_exceptions=True)

    def start(self):
        self.enabled = True
        if self.address and (self._runner is None or self._runner.done()):
            self._reset("connecting")
            self._runner = asyncio.create_task(self._run(), name="lite_brightness")

    async def close(self):
        self.enabled = False
        self._reset("off")
        task, self._runner = self._runner, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
