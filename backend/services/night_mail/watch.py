"""A bounded, owner-started scan. No browser timers, raw logs or jobs at startup."""

from __future__ import annotations

from collections import deque
import math
import re
import threading
import time

from . import outlook, packets, quality, receiver
from .library import Conflict, Invalid, require

DURATIONS = range(5, 481)  # Presets or a local finish time, always at most eight hours.
WHIPS = ("scope", "short", "long")
# Allow room for tuner startup and USB release around reserved passes.
MARGIN = 12
PICTURE_SECONDS = 210


def weather_order(site):
    from .book import geography

    channels = receiver.FREQUENCIES["weather"]
    if not site:
        return list(channels)
    chart = geography()
    city = next(p for p in chart["places"] if p[0] == site)
    lat = math.radians(city[2] / 1000)

    def distance(row):
        dy, dx = (math.radians((row[j + 2] - city[j]) / 1000) for j in (2, 3))
        return math.sin(dy / 2) ** 2 + math.cos(lat) * math.cos(lat + dy) * math.sin(dx / 2) ** 2

    ordered = [162400000 + 25000 * row[3] for row in sorted(chart["radio"], key=distance)]
    return list(dict.fromkeys(hz for hz in ordered + list(channels) if hz in channels))


def plan(root, site, now, *, preview=False):
    from .book import sites

    require(type(site) is int and (site == 0 or site in sites()))
    weather = weather_order(site)
    return {
        "site": site,
        "now": now,
        "weather": weather,
        "forecast": outlook.status(root, now, extended=preview)
        if root is not None
        else {"updated": None, "through": None},
        "passes": outlook.windows(root, site, now, extended=preview)
        if root is not None and site
        else [],
    }


def _rotation(plan, whip, water, available, minutes):
    """Interleave quick samples with longer dwells. Never record FM programme audio."""
    weather = plan["weather"]
    # Step through all 100 channels in a dispersed order. A new day starts elsewhere.
    fm = receiver.FREQUENCIES["fm"]
    shift = (plan["now"] // 86400000 + plan["site"]) % len(fm)
    n = 0
    while True:
        if whip == "scope" and available.get("weather"):
            for hz in weather[2 * n : 2 * n + 2] if n < 4 else [weather[(n - 4) % len(weather)]]:
                yield "weather", hz, 15
        if water and available.get("sea"):
            yield "sea", 162000000, 45 if n == 0 or minutes == 5 else 120
        if available.get("air"):
            yield "air", 1090000000, 30 if n == 0 or minutes == 5 else 150
        if available.get("fm"):
            yield "fm", fm[(shift + n * 37) % len(fm)], 15
        n += 1


def _reserved(rows, now, ends, available):
    return [
        p
        for p in rows
        if p["announced"]
        and available.get("picture")
        and p["start"] >= now
        and p["end"] + MARGIN * 1000 <= ends
    ]


class _Deadline:
    """Bound capture and wake waits by monotonic time, including a stalled tuner."""

    def __init__(self, event, clock, end):
        self.event, self.clock, self.end = event, clock, end

    def is_set(self):
        return self.event.is_set() or self.clock.monotonic() >= self.end

    def wait(self, seconds):
        self.event.wait(max(0, min(seconds, self.end - self.clock.monotonic())))
        return self.is_set()


class WatchStation(packets.Station):
    """One station owns both manual and automatic listens, and the review queue."""

    def __init__(self, shelf, device=receiver, clock=time):
        super().__init__(shelf, device)
        self.clock = clock
        self.queue = []
        self.recent = deque(maxlen=32)
        self.summary = None

    def cancel_start(self, token):
        """A phone may stop a watch even before the start response arrives."""
        require(type(token) is str and re.fullmatch(r"[0-9a-f]{32}", token))
        with self.lock:
            if token not in self.recent:
                self.recent.append(token)
            if self.summary and self.summary["requestId"] == token:
                self.stop(self.generation)
            return self.read()

    def start(self, *args, **kwargs):
        with self.lock:
            if self.summary and self.pending:
                raise Conflict("Finish reviewing Night Watch first.")
            state = super().start(*args, **kwargs)
            self.summary = None
            return state

    def watch(self, guide, request, root=None, updating=None):
        require(set(request) - {"requestId"} == {"site", "minutes", "whip", "water"})
        token = request.get("requestId", "")
        require(
            type(token) is str
            and ("requestId" not in request or re.fullmatch(r"[0-9a-f]{32}", token))
        )
        minutes, whip, water = request["minutes"], request["whip"], request["water"]
        require(type(minutes) is int and minutes in DURATIONS)
        require(whip in WHIPS and type(water) is bool and (not water or whip == "scope"))
        with self.lock:
            if self.closed or (self.thread and self.thread.is_alive()) or self.pending:
                raise Conflict("Finish the current listen and review first.")
            if token:
                if token in self.recent:
                    raise Conflict("This watch was already requested or stopped.")
                self.recent.append(token)
            health = self.device.health()
            available = health["available"].copy()
            if health["usb"] == "absent" or health["driver"] in ("permission", "multiple", "other"):
                raise Invalid("Connect one accessible Nooelec and check USB again.")
            if not (
                available.get("air")
                or available.get("fm")
                or (whip == "scope" and available.get("weather"))
                or (water and available.get("sea"))
            ):
                raise Invalid("Check the radio tools on the Latitude before starting a watch.")
            if water and not available.get("sea"):
                raise Invalid("Turn off Ships or check AIS-catcher on the Latitude.")
            now = round(self.clock.time() * 1000)
            ends = now + minutes * 60000
            passes = _reserved(guide["passes"], now, ends, available)
            self.generation += 1
            self.event.clear()
            self.summary = dict(
                since=now,
                until=ends,
                whip=whip,
                water=water,
                completed=0,
                requestId=token,
                unavailable=[],
                nextPass=passes[0]["start"] if passes else None,
                attempts={},
                saved=[],
                reviews=0,
                outcome="listening",
            )
            self.state = dict(
                status="listening",
                generation=self.generation,
                site=guide["site"],
                watch=self.summary.copy(),
                elapsed=0,
                seconds=0,
                bins=[],
                count=0,
            )
            deadline = self.clock.monotonic() + minutes * 60
            self.thread = threading.Thread(
                target=self._run,
                args=(guide, minutes, passes, available, deadline, root, updating),
                name="Night Watch",
                daemon=True,
            )
            self.thread.start()
            return self.read()

    def _run(self, guide, minutes, passes, available, deadline, root, updating):
        stop = _Deadline(self.event, self.clock, deadline)
        best, candidates = {}, {}
        outcome, reason = "complete", ""
        rotation = _rotation(guide, self.summary["whip"], self.summary["water"], available, minutes)
        try:
            with self.device.keep_awake(stop) as held:
                while not stop.is_set():
                    if held.poll() is not None:
                        raise receiver.ReceiverError("power", "The temporary sleep hold ended.")
                    now = self.clock.time()
                    room = deadline - self.clock.monotonic()
                    # An online forecast may finish while the first sample is running.
                    # Never perform a network request in the capture loop.
                    if root and guide["site"] and updating and not updating.locked():
                        stamp = round(now * 1000)
                        refreshed = outlook.windows(root, guide["site"], stamp)
                        passes = _reserved(refreshed, stamp, self.summary["until"], available)
                        updating = None
                    if passes and passes[0]["end"] / 1000 < now + PICTURE_SECONDS - 6:
                        passes.pop(0)
                        continue
                    until = passes[0]["start"] / 1000 - now if passes else math.inf
                    if until <= 0 and room >= PICTURE_SECONDS:
                        slot = passes.pop(0)
                        mode, hz, seconds = "picture", slot["frequency"], PICTURE_SECONDS
                    else:
                        mode, hz, seconds = next(rotation)
                        limit = math.floor(min(room, until)) - MARGIN
                        if mode in ("air", "sea") and limit >= 15:
                            seconds = min(seconds, limit)
                        if seconds > limit:
                            if until < room and until > 0:
                                stop.wait(min(1, until))
                                continue
                            if room > MARGIN + 15 and available.get("air"):
                                mode, hz, seconds = "air", 1090000000, limit
                            else:
                                break
                    self.summary["nextPass"] = passes[0]["start"] if passes else None
                    try:
                        item, data = self._sample(mode, hz, seconds, guide["site"], stop, held)
                    except receiver.ReceiverError as exc:
                        if exc.code not in ("timeout", "tools") or stop.is_set():
                            raise
                        health = self.device.health()
                        if health["usb"] != "detected" or health["driver"] != "accessible":
                            raise
                        available[mode] = False
                        if mode == "picture":
                            passes.clear()
                        self.summary["unavailable"] = [*self.summary["unavailable"], mode]
                        if not (
                            available.get("air")
                            or available.get("fm")
                            or (self.summary["whip"] == "scope" and available.get("weather"))
                            or (self.summary["water"] and available.get("sea"))
                        ):
                            raise
                        rotation = _rotation(
                            guide, self.summary["whip"], self.summary["water"], available, minutes
                        )
                        continue
                    counts = self.summary["attempts"].copy()
                    counts[mode] = counts.get(mode, 0) + 1
                    self.summary.update(attempts=counts, completed=sum(counts.values()))
                    if not item:
                        continue
                    if mode in packets.TYPES:
                        score = (
                            quality.weather_score if mode == "weather" else quality.picture_score
                        )(data)
                        key = (mode, hz if mode == "weather" else item["start"])
                        if score > candidates.get(key, (0,))[0]:
                            candidates[key] = (score, item, data)
                            # Two weather channels and three picture windows at most.
                            keys = sorted(
                                (k for k in candidates if k[0] == mode),
                                key=lambda k: candidates[k][0],
                            )
                            if len(keys) > (2 if mode == "weather" else 3):
                                candidates.pop(keys[0])
                        self.summary["reviews"] = len(candidates)
                    elif item["count"]:
                        key = (mode, hz if mode == "fm" else 0)
                        if key in best or len(best) < 8 or mode != "fm":
                            if key not in best or best[key]["count"] < item["count"]:
                                best[key] = item
        except receiver.ReceiverError as exc:
            if exc.code != "cancelled":
                outcome, reason = "error", str(exc)
        except Exception:
            outcome, reason = (
                "error",
                "The receiver could not finish the watch. Check the radio tools.",
            )
        finally:
            with self.lock:
                saved = []
                for item in best.values():
                    try:
                        saved.append(packets.store(self.shelf, item, None)["id"])
                    except Exception:
                        outcome, reason = (
                            "error",
                            "A report could not be saved. Check storage on the Latitude.",
                        )
                if self.event.is_set() and outcome != "error":
                    outcome = "stopped"
                self.queue = [
                    (r, d)
                    for _, r, d in sorted(
                        candidates.values(), key=lambda x: (x[1]["mode"] != "picture", -x[0])
                    )
                ]
                self.summary.update(
                    outcome=outcome,
                    message=reason,
                    saved=saved,
                    nextPass=None,
                    finished=round(self.clock.time() * 1000),
                )
                self._advance()

    def _sample(self, mode, hz, seconds, site, stop, held):
        first = None

        def update(progress):
            nonlocal first
            with self.lock:
                if first is None:
                    first = round(1000 * (self.clock.time() - progress["elapsed"]))
                self.state.update(progress)

        with self.lock:
            self.state.update(
                mode=mode,
                frequency=hz,
                seconds=seconds,
                count=0,
                bins=[],
                elapsed=0,
                watch=self.summary.copy(),
            )
        result = self.device.capture(mode, hz, seconds, stop, update, held=held)
        started = first or round(1000 * (self.clock.time() - seconds))
        return packets.observation(result, site, started), result.get("wav")

    def _advance(self):
        self.generation += 1
        self.pending = self.queue.pop(0) if self.queue else None
        self.summary["reviews"] = len(self.queue) + int(bool(self.pending))
        self.state = dict(
            generation=self.generation,
            site=self.state["site"],
            watch=self.summary.copy(),
            status="review" if self.pending else "finished",
        )
        if self.pending:
            self.state.update(self.pending[0])

    def skip(self, generation):
        with self.lock:
            require(type(generation) is int and generation == self.generation and self.pending)
            if self.summary:
                self._advance()
            else:
                self.pending = None
                self.generation += 1
                self.state = {
                    "status": "empty",
                    "generation": self.generation,
                    "message": "Skipped.",
                }
            return self.read()

    def _keep(self, entry, data):
        if self.summary is None:
            return super()._keep(entry, data)
        record = packets.store(self.shelf, entry, data)
        self.summary["saved"] = [*self.summary["saved"], record["id"]]
        self._advance()
