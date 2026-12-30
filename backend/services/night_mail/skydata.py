"""Worldwide ISS ephemeris cache. Only UTC blocks and the ISS identifier leave this process."""

import datetime as dt
import gzip
import io
import json
import math
import sqlite3
import struct
from pathlib import Path
from urllib.request import Request, urlopen

UTC = dt.timezone.utc
BASE = dt.datetime(2026, 12, 30, tzinfo=UTC)
STRIDE = dt.timedelta(days=14)
MINUTE = dt.timedelta(minutes=1)
ROOT = Path(__file__).resolve().parent
ENDPOINT = "https://sscweb.gsfc.nasa.gov/WS/sscr/2/locations/iss/"
LIMIT = 11_000_000


def read_block(start, end, open_url=urlopen):
    """Require the returned minute grid, coordinate system and satellite to match exactly."""
    if not BASE <= start < end <= start + STRIDE or any(
        t.second or t.microsecond or t.tzinfo != UTC for t in (start, end)
    ):
        raise ValueError("Block bounds")
    names = ",".join(t.strftime("%Y%m%dT%H%M%SZ") for t in (start, end))
    request = Request(
        ENDPOINT + names + "/geo/",
        headers={
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "User-Agent": "NightMail/2 (public ISS orbit cache)",
        },
    )
    with open_url(request, timeout=12) as response:
        if response.geturl() != request.full_url:
            raise ValueError("Unexpected source")
        blob = response.read(LIMIT + 1)
    if len(blob) > LIMIT:
        raise ValueError("Orbit file too large")
    if blob.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(blob)) as z:
            blob = z.read(LIMIT + 1)
    if len(blob) > LIMIT:
        raise ValueError("Expanded orbit too large")
    status = json.loads(blob)[1]["Result"][1]
    if (status["StatusCode"], status["StatusSubCode"]) != ("SUCCESS", "SUCCESS"):
        raise ValueError("Incomplete orbit response")
    sat = status["Data"][1][0][1]
    geo = sat["Coordinates"][1][0][1]
    times = sat["Time"][1]
    if (
        sat["Id"] != "iss"
        or geo["CoordinateSystem"] != "GEO"
        or len(times) != (end - start) // MINUTE + 1
    ):
        raise ValueError("Wrong satellite, coordinates or coverage")
    result = bytearray()
    prev = None
    for i, ((_, stamp), point) in enumerate(
        zip(times, zip(*(geo[k][1] for k in "XYZ"), strict=True), strict=True)
    ):
        if dt.datetime.fromisoformat(stamp) != start + i * MINUTE:
            raise ValueError("Irregular orbit grid")
        if not (
            6600 < math.hypot(*point) < 7000
            and (prev is None or 410 < math.dist(prev, point) < 470)
        ):
            result.extend(bytes(6))
            prev = None
            continue
        prev = point
        result.extend(struct.pack("<hhh", *(round(x * 4) for x in point)))
    if result.count(bytes(6)) > len(times) * 0.15:
        raise ValueError("Orbit data unavailable")
    return bytes(result)


def connection(root):
    conn = sqlite3.connect(str(root / "WorldSky.sqlite3"), timeout=5)
    conn.execute("pragma journal_mode=persist")
    conn.execute(
        "create table if not exists block (start integer primary key, minutes integer, xyz blob)"
    )
    return conn


def cached(root=ROOT):
    if not (root / "WorldSky.sqlite3").is_file():
        return b""
    conn = connection(root)
    try:
        tail = bytearray()
        for i, minutes, data in conn.execute(
            "select start, minutes, xyz from block order by start"
        ):
            if i * 6 != len(tail) or minutes < 1 or minutes > 20160 or len(data) != minutes * 6:
                break
            tail.extend(data)
        return bytes(tail)
    finally:
        conn.close()


def refresh(root=ROOT, now=None, download=read_block):
    """Fixed public blocks, regardless of the contents of anyone's travel book."""
    finish = (
        (now or dt.datetime.now(UTC)).astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    )
    if finish <= BASE:
        return 0
    conn = connection(root)
    try:
        saved = dict(conn.execute("select start, minutes from block where length(xyz)=6*minutes"))
        blocks = []
        start = BASE
        while start < finish and start.year <= 2099:
            end = min(start + STRIDE, finish)
            index = (start - BASE) // MINUTE
            count = (end - start) // MINUTE
            if saved.get(index, 0) < count:
                blocks.append((start, end, index, count))
            start = end
        # Catch up after a gap. Shorter final request if a partial block was recently cached.
        for start, end, index, count in blocks:
            previous = saved.get(index, 0)
            if previous and previous < 20160:
                row = conn.execute("select xyz from block where start=?", (index,)).fetchone()
                prefix = bytes(row[0][: previous * 6])
            else:
                previous, prefix = 0, b""
            buf = download(start + previous * MINUTE, end)
            if len(buf) != 6 * (1 + count - previous):
                raise ValueError("Truncated orbit response")
            data = prefix + buf[6:]
            with conn:
                conn.execute(
                    "insert into block values (?,?,?) on conflict(start) do update set minutes=excluded.minutes,xyz=excluded.xyz where excluded.minutes>block.minutes",
                    (index, count, data),
                )
        return len(blocks)
    finally:
        conn.close()
