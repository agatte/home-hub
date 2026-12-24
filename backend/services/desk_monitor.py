"""Current, private Desk diagnostics. No device commands or persisted samples."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from time import monotonic

from backend.services.automation_constants import (
    MODE_PRIORITY, SCREEN_SYNC_FRESH_SECONDS, SOURCE_STALE_SECONDS,
)
from backend.services.hue_gradient import capabilities, observed


_HUE_INTERVAL = 2.0
_MODES = {*MODE_PRIORITY, "general", "away", "relax", "morning", "winding_down"}
_SOURCES = {"process", "manual", "ambient", "time", "time_of_day", "camera", "fusion"}
_FOREGROUND = {"game", "media", "browser", "dev", "other", "none"}


# Diagnostic labels only. Never retain arbitrary executables, captions or launchers.
_GAMES = {
    "league of legends.exe": "league_of_legends",
    "leagueoflegends.exe": "league_of_legends",
    "rustclient.exe": "rust",
    "valheim.exe": "valheim",
}


def _category(value, allowed):
    return value if isinstance(value, str) and value in allowed else None


# Allowlist for both live and stored projections. A legacy boolean alone
# cannot tell us why the physical check succeeded or failed.
_DESK_REASONS = {
    "qualified": True,
    "presence_unavailable": None,
    "desktop_missing": False,
    "desktop_not_fresh": False,
    "desktop_no_face": False,
    "desktop_person_only": False,
    "desktop_unlocalized": False,
    "desktop_other_zone": False,
    "desktop_unqualified": False,
    "fused_unconfirmed": False,
    "zone_conflict": False,
}


def desk_reason(qualified, reason):
    if (isinstance(reason, str) and reason in _DESK_REASONS
            and _DESK_REASONS[reason] is qualified):
        return reason
    return None


@dataclass
class ScreenSample:
    """One desktop request. Its eventual result belongs only to that request."""

    stamp: float
    activity: str | None
    swatches: tuple[str, ...]
    target: str | None = None
    outcome: str = "pending"
    reason: str = "processing"

    def finish(self, result, foreground_media):
        mode = self.target
        # Ordinary L2/L5 success says nothing about the native gradient.
        if result.get("gradient_applied") is True:
            self.outcome, self.reason = "accepted", "accepted_or_unchanged"
        elif result.get("gradient_applied") is False:
            self.outcome, self.reason = "unconfirmed", "guard_or_bridge"
        else:
            self.outcome = "skipped"
            if self.reason != "processing":
                return
            if result.get("reason") == "non_authoritative_source":
                self.reason = "non_authoritative_source"
            elif self.activity is None:
                self.reason = "no_palette"
            elif mode not in ("gaming", "watching"):
                self.reason = "no_desk_media"
            elif mode != self.activity:
                self.reason = "activity_mismatch"
            elif foreground_media is not (mode == "watching"):
                self.reason = "foreground_mismatch"
            else:
                self.reason = "gradient_not_admitted"


def _screen(sample):
    age = monotonic() - sample.stamp if sample else None
    fresh = age is not None and 0 <= age < SCREEN_SYNC_FRESH_SECONDS
    return {
        "activity": sample.activity if sample else None,
        "target": sample.target if sample else None,
        "swatches": list(sample.swatches) if fresh else [],
        "outcome": sample.outcome if sample else None,
        "reason": sample.reason if sample else None,
        "age_s": round(age, 3) if age is not None else None, "fresh": fresh,
    }


def _lamp(row=None):
    missing = {"available": False, "on": None, "brightness": None, "ct": None, "points": []}
    if not row or row.get("mode") != "normal":
        return missing
    dimming = row.get("dimming")
    level = dimming.get("brightness") if isinstance(dimming, dict) else None
    if type(level) not in (int, float) or not 0 <= level <= 100:
        return missing
    data = observed(row)
    if data["on"] is None:
        return missing
    temperature = row.get("color_temperature")
    temperature = temperature if isinstance(temperature, dict) else {}
    ct = temperature.get("mirek")
    if temperature.get("mirek_valid") is not True or type(ct) is not int or not 153 <= ct <= 500:
        ct = None
    points = data["points"] or ([data["color"]] if data["color"] else [])
    return {
        "available": True, "on": data["on"], "brightness": round(level, 2),
        "ct": ct, "points": [] if ct is not None else points,
    }


def _lamps(rows, source):
    # One fully validated CLIP inventory. Match the original six by the
    # pinned legacy map and the extra lamp by its exact native enrollment.
    by_ref = {row.get("id_v1"): row for row in rows}
    lamps = {}
    for key, lid, rid in (("shade", "2", source.shade), ("glass", "5", source.glass)):
        row = by_ref.get("/lights/" + lid)
        lamps[key] = _lamp(row if row and row["id"] == rid else None)
    link = source.binding
    gradient = None
    if link is not None:
        row = by_ref.get("/lights/" + link.light_id)
        owner = row.get("owner") if row else None
        if (row and row["id"] == link.resource_id and isinstance(owner, dict)
                and owner.get("rtype") == "device" and owner.get("rid") == link.device_id
                and capabilities(row) == (link.max_points, link.modes)):
            gradient = row
    lamps["gradient"] = lamp = _lamp(gradient)
    if lamp["available"]:
        from backend.services.gradient_effect import status
        effect = status(gradient)
        if effect in ("fire", "no_effect"):
            lamp["effect"] = effect
            if effect == "fire":
                # Bridge points can be left over from the previous static scene.
                lamp.update(points=[], ct=None)
    return lamps


@dataclass(frozen=True, repr=False)
class _Source:
    """Break the two-second cache on reconnect, remapping or adoption ABA."""

    client: object
    bridge: str
    epoch: object
    binding: object | None
    shade: str | None
    glass: str | None

    @classmethod
    def get(cls, state):
        fixtures = getattr(state, "hue_fixtures", None)
        engine = getattr(state, "automation", None)
        v2 = getattr(state, "hue_v2", None)
        if (fixtures is None or v2 is None or engine is None or not fixtures.secure
                or fixtures._v2 is not v2 or fixtures._engine is not engine or v2._client is None):
            return None
        binding = engine.bedroom_gradient_binding
        if binding is not None and not fixtures.current(binding):
            return None
        return cls(v2._client, v2.bridge_id, engine._bedroom_gradient.epoch, binding,
                   v2._v1_to_v2.get("2"), v2._v1_to_v2.get("5"))


class DeskMonitor:
    """App-local state, shared by the direct HTTP and TLS listeners."""

    def __init__(self):
        self.screen = None
        self._foreground = (None, None, None)
        self._lock = asyncio.Lock()
        self._next_read = 0.0
        self._cache = None

    def activity(self, engine, revision, kind, foreground=None):
        latest = getattr(engine, "_last_process_observation_by_device", {}).get("desktop")
        if latest is not None and latest.revision == revision:
            game = _GAMES.get(foreground) if kind == "game" and isinstance(foreground, str) else None
            self._foreground = (revision, _category(kind, _FOREGROUND), game)

    def foreground_game(self, revision: int) -> str | None:
        """Return only the allowlisted game paired with this desktop observation."""
        observed, kind, game = self._foreground
        if type(revision) is int and revision > 0 and revision == observed and kind == "game":
            return game
        return None

    def begin(self, report):
        frame = report.desk_frame
        self.screen = ScreenSample(
            monotonic(), frame.activity if frame else None,
            tuple("#%02X%02X%02X" % band for band in frame.bands) if frame else (),
        )
        return self.screen

    async def read_hue(self, state):
        """Coalesce polls across viewers, including failures. Never fall back to a command."""
        missing = {
            "observed_at": None, "age_s": None, "fresh": False,
            "shade": _lamp(), "glass": _lamp(), "gradient": _lamp(),
        }
        async with self._lock:
            source = _Source.get(state)
            if source is None:
                self._cache = None
                return missing
            now = monotonic()
            if now >= self._next_read:
                # Start-to-start, so a 2s HUD poll never pays for Hue latency twice.
                self._cache = None
                self._next_read = now + _HUE_INTERVAL
                try:
                    rows = await asyncio.wait_for(state.hue_v2.light_resources(), timeout=_HUE_INTERVAL)
                    if source != _Source.get(state):
                        return missing
                    self._cache = (source, monotonic(), datetime.now(timezone.utc), _lamps(rows, source))
                except Exception:
                    # Keep the detector and sync view usable when the bridge is unavailable.
                    return missing
            if self._cache is None or self._cache[0] != source:
                return missing
            _, received, observed_at, lamps = self._cache
            age = monotonic() - received
            return {"observed_at": observed_at.isoformat(), "age_s": round(age, 3),
                    "fresh": 0 <= age < _HUE_INTERVAL, **lamps}

    def snapshot(self, engine, qualified, hue, reason=None):
        # ProcessObservation is the detector's report, independently of
        # which activity the engine accepted or the schedule is rendering.
        observation = engine._last_process_observation_by_device.get("desktop")
        age = None
        if observation is not None:
            age = (engine._now().astimezone(timezone.utc)
                   - observation.received_at.astimezone(timezone.utc)).total_seconds()
        revision, foreground, game = self._foreground
        fresh = age is not None and 0 <= age <= SOURCE_STALE_SECONDS
        dwell = observation.pending_dwell_age if observation else None
        scheduled = engine._scheduled_game_lighting()
        mode = engine.current_mode
        media = None
        if qualified:
            if scheduled:
                media = engine.scheduled_desk_mode()
            elif engine._bedroom_gradient._desktop_desk(mode):
                media = mode
        return {
            "room": {"mode": _category(engine.effective_mode, _MODES),
                     "source": "schedule" if scheduled else _category(engine.effective_source, _SOURCES)},
            "desk": {"mode": _category(media, _MODES), "qualified": qualified,
                     "reason": desk_reason(qualified, reason)},
            "desktop": {
                "candidate": _category(observation.candidate_mode, _MODES) if observation else None,
                "pending": _category(observation.pending_mode, _MODES) if observation else None,
                "committed": _category(observation.observed_mode, _MODES) if observation else None,
                "foreground": foreground if observation and observation.revision == revision else None,
                "pending_age_s": dwell if type(dwell) in (float, int) and 0 <= dwell < 86400 else None,
                "age_s": round(age, 3) if age is not None else None,
                "fresh": fresh,
                "game": game if fresh and observation.revision == revision else None,
            },
            "screen": _screen(self.screen),
            "hue": hue,
        }


def monitor_for(state):
    monitor = getattr(state, "desk_monitor", None)
    if not isinstance(monitor, DeskMonitor):
        state.desk_monitor = monitor = DeskMonitor()
    return monitor
