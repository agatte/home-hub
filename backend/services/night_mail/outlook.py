"""Offline ISS listening windows. Only a worldwide UTC range goes to SSCWeb.

Forecasts are estimates. Never add them to the travel book's historical orbit,
and never infer that a transmitter is active from a satellite's position.
"""

import datetime as dt
import math
import sqlite3
import struct
from contextlib import closing
from http.client import HTTPException

from . import announcements, skydata

_MINUTE = 60_000
_HOUR = 60 * _MINUTE
# Include an hour before the current UTC hour so a pass can be bracketed.
_SPANS = (169, 73, 38)
_LOOKAHEAD = 36 * _HOUR
_HALF = 105_000


def _start(updated):
    return (updated // _HOUR - 1) * _HOUR


def _reserve(root, now_ms):
    """Cross-process throttle. Row zero marks an attempt even while offline."""
    with closing(skydata.connection(root)) as db, db:
        db.execute("begin immediate")
        db.execute(
            "create table if not exists outlook "
            "(hours integer primary key, updated integer not null, xyz blob not null)"
        )
        for hours, updated, size in db.execute("select hours, updated, length(xyz) from outlook"):
            if hours and (hours not in _SPANS or size != 6 * (hours * 60 + 1)):
                continue
            wait = 6 * _HOUR if hours else 10 * _MINUTE
            if type(updated) is int and 0 <= now_ms - updated < wait:
                return False
        db.execute("insert or replace into outlook values (0, ?, x'')", (now_ms,))
    return True


def refresh(root, now_ms):
    """Refresh on a background worker. Offline or already fresh returns False."""
    if root is None:
        return False
    try:
        if not _reserve(root, now_ms):
            return False
        announcements.refresh(root, now_ms)
        start = dt.datetime.fromtimestamp(_start(now_ms) // 1000, skydata.UTC)
        for hours in _SPANS:
            try:
                xyz = skydata.read_block(start, start + dt.timedelta(hours=hours))
            except ValueError:
                # SSCWeb may only have a shorter range available. For a network
                # failure, skip further requests and retain the last good forecast.
                continue
            if len(xyz) != 6 * (hours * 60 + 1):
                continue
            # One slot per span. A short fallback mustn't displace a week of coverage.
            with closing(skydata.connection(root)) as db, db:
                db.execute(
                    "insert into outlook values (?, ?, ?) on conflict(hours) "
                    "do update set updated=excluded.updated, xyz=excluded.xyz "
                    "where excluded.updated>outlook.updated",
                    (hours, now_ms, xyz),
                )
            return True
    except (
        OSError,
        sqlite3.Error,
        HTTPException,
        EOFError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OverflowError,
    ):
        pass
    return False


def _cached(root, now_ms, *, extended=False):
    """Prefer fresh coverage of the entire watch, then the longest usable tail."""
    options = []
    try:
        if root is None or not (root / "WorldSky.sqlite3").is_file():
            return None
        with closing(skydata.connection(root)) as db:
            for hours, updated, xyz in db.execute(
                "select hours, updated, xyz from outlook where hours>0"
            ):
                if (
                    hours not in _SPANS
                    or type(updated) is not int
                    or updated > now_ms
                    or type(xyz) is not bytes
                    or len(xyz) != 6 * (hours * 60 + 1)
                ):
                    continue
                through = _start(updated) + hours * _HOUR
                if through > now_ms:
                    options.append((updated, through, xyz))
    except (OSError, sqlite3.Error):
        return None
    span = max(_SPANS) * _HOUR if extended else _LOOKAHEAD
    return max(options, key=lambda row: (min(row[1], now_ms + span), row[0]), default=None)


def status(root, now_ms, *, extended=False):
    """UTC milliseconds for cache age and horizon, both None when unusable."""
    data = _cached(root, now_ms, extended=extended)
    if data is None:
        return {"updated": None, "through": None}
    return {"updated": data[0], "through": data[1]}


def _elevations(xyz, lat, lon):
    # Same WGS84 observer as post/orbit.js. SSC GEO is Earth-fixed, in km.
    s, c = math.sin(math.radians(lat)), math.cos(math.radians(lat))
    sl, cl = math.sin(math.radians(lon)), math.cos(math.radians(lon))
    f = 1 / 298.257223563
    e2 = f * (2 - f)
    n = 6378.137 / math.sqrt(1 - e2 * s * s)
    prev = None
    for row in struct.iter_unpack("<hhh", xyz):
        point = tuple(v / 4 for v in row)
        if not 6600 < math.hypot(*point) < 7000 or (
            prev is not None and not 410 < math.dist(prev, point) < 470
        ):
            prev = None
            yield None
            continue
        x, y, z = prev = point
        along = cl * x + sl * y - n * c
        dz = z - n * (1 - e2) * s
        up = c * along + s * dz
        horizontal = math.hypot(cl * y - sl * x, c * dz - s * along)
        yield math.degrees(math.atan2(up, horizontal))


def _passes(xyz, start, now_ms, lat, lon, notice, horizon=_LOOKAHEAD):
    """Mirror travels/planning.js. Never interpolate through a missing minute."""
    known = False
    rise = peak = best = 0
    for i, elevation in enumerate(_elevations(xyz, lat, lon)):
        at = start + i * _MINUTE
        if elevation is None or elevation <= 0:
            a, z = peak - _HALF, peak + _HALF
            if (
                elevation is not None
                and best >= 15
                and rise <= a
                and z <= at - _MINUTE
                and now_ms <= a < now_ms + horizon
            ):
                hz = notice[2] if notice and notice[0] <= a and z <= notice[1] else 0
                yield dict(
                    start=a,
                    end=z,
                    peak=peak,
                    elevation=math.floor(best + 0.5),
                    frequency=hz,
                    announced=bool(hz),
                )
            known = elevation is not None
            rise = peak = best = 0
        elif known:
            rise = rise or at
            if elevation > best:
                peak, best = at, elevation


def windows(root, site, now_ms, *, extended=False):
    """No network or radio calls. Only announced windows carry a frequency."""
    if type(site) is not int or site <= 0:
        return []
    data = _cached(root, now_ms, extended=extended)
    if data is None:
        return []
    from .book import geography

    town = next((row for row in geography()["places"] if row[0] == site), None)
    if town is None:
        return []
    updated, _, xyz = data
    start = _start(updated)
    # Only the trip preview may look farther ahead. No itinerary dates go to the feed.
    horizon = max(_SPANS) * _HOUR if extended else _LOOKAHEAD
    first = max(0, (now_ms - start) // _MINUTE - 60)
    stop = first + horizon // _MINUTE + 121
    return list(
        _passes(
            xyz[first * 6 : stop * 6],
            start + first * _MINUTE,
            now_ms,
            town[2] / 1000,
            town[3] / 1000,
            announcements.current(root, now_ms),
            horizon,
        )
    )
