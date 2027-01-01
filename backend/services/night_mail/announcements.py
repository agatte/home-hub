"""Read the latest unambiguous ISS Robot 36 notice from ARISS.

Cache only UTC bounds and one of two supported frequencies. An unrecognized
update supersedes an older announcement. A lost network connection leaves
the last verified notice available offline.
"""

import datetime as dt
import re
import sqlite3
from contextlib import closing
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import skydata

SOURCE = "https://www.ariss.org/upcoming-sstv-events.html"
_LIMIT = 128 * 1024
_DAY = 86_400_000
_FREQUENCIES = {"437.55": 437_550_000, "145.8": 145_800_000}
# Verified offline fallback for Expedition 75 Series 36. Never recur by date.
_SERIES_36 = (
    int(dt.datetime(2026, 12, 31, 9, 45, tzinfo=skydata.UTC).timestamp()) * 1000,
    int(dt.datetime(2027, 1, 8, 16, 30, tzinfo=skydata.UTC).timestamp()) * 1000,
    437_550_000,
)
_MONTHS = (
    "January February March April May June July August September October November December".split()
)
_DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _read():
    request = Request(SOURCE, headers={"User-Agent": "NightMail/2 (public SSTV events)"})
    try:
        with build_opener(_NoRedirect()).open(request, timeout=6) as response:
            if (
                response.status != 200
                or response.geturl() != SOURCE
                or response.headers.get_content_type() != "text/html"
            ):
                return b""
            return response.read(_LIMIT + 1)
    except HTTPError as exc:
        exc.close()
        if 300 <= exc.code < 500:
            return b""
        raise


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script"):
            self.skip = True
        if tag == "h2":
            self.parts.append("\n# ")
        elif tag in ("br", "h3", "p", "div"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self.skip = False
        if tag in ("h2", "h3", "p", "div"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _date(text, verb):
    m = re.fullmatch(
        verb + r" ([A-Za-z]+),? ([A-Za-z]+) (\d{1,2}),? (20\d\d) (?:at )?(\d{1,2}):(\d\d) UTC"
        r"(?: (\d{1,2}):(\d\d) ([ap]m) E([DS])T)?\s*\.?",
        text,
    )
    if not m:
        raise ValueError
    day, month, d, y, h, minute, local_hour, local_min, period, zone = m.groups()
    date = dt.datetime(
        int(y), _MONTHS.index(month) + 1, int(d), int(h), int(minute), tzinfo=skydata.UTC
    )
    if _DAYS[date.weekday()] != day:
        raise ValueError
    if local_hour:
        local = date - dt.timedelta(hours=5 if zone == "S" else 4)
        if (int(local_hour), int(local_min), period) != (
            local.hour % 12 or 12,
            local.minute,
            "am" if local.hour < 12 else "pm",
        ):
            raise ValueError
    return int(date.timestamp()) * 1000


def _parse(raw):
    """Treat malformed pages and dates as an unknown schedule."""
    try:
        return _notice(raw)
    except (ValueError, AssertionError):
        return None


def _notice(raw):
    """Only read a complete current entry. Never skip ahead into the archive."""
    if len(raw) > _LIMIT or b"</html>" not in raw.lower():
        return None
    page = _Page()
    page.feed(raw.decode("utf-8"))
    page.close()
    lines = [" ".join(line.split()) for line in "".join(page.parts).splitlines() if line.strip()]
    if lines.count("# Upcoming SSTV events") != 1:
        return None
    start = lines.index("# Upcoming SSTV events") + 1
    heading = r"(20\d\d-\d\d-\d\d) (?:SSTV )?Expedition \d+ Series \d+(?: [\"“][^\"”]{1,100}[\"”])?"
    if len(lines) < start + 4 or not (title := re.fullmatch(heading, lines[start])):
        return None
    if re.search(
        r"cancel|interrupt|delay|update|pause|suspend|offline|postpon|reschedul", title[0], re.I
    ):
        return None
    published = dt.datetime.fromisoformat(title[1]).replace(tzinfo=skydata.UTC)
    a = _date(lines[start + 1], "Begins")
    z = _date(lines[start + 2], "(?:Ends|Concludes)")
    if not (0 < z - a <= 21 * _DAY and 0 <= a - int(published.timestamp()) * 1000 <= 31 * _DAY):
        return None
    mode = re.fullmatch(
        r"Images will be transmitted (?:at|on) (437\.550?|145\.80{0,2}) MHz"
        r"(?: \(\+/- Doppler shift\)?)?,? (?:using|decode with) Robot 36(?: SSTV)?(?: mode)?"
        r"(?: for 36 seconds (?:transmission|on), (?:two|2) minutes off)?\.?",
        lines[start + 3],
        re.I,
    )
    if not mode:
        return None
    # Fail closed on unexpected extra lines, including cancellations, contact
    # interruptions and alternate times or transmitters. Never splice events.
    for line in lines[start + 4 :]:
        older = re.match(r"(20\d\d-\d\d-\d\d) (?:SSTV )?Expedition \d+ Series \d+", line)
        if older and older[1] < title[1]:
            break
        if not re.fullmatch(
            r"(?:(?:Don't forget to )?submit your (?:original decoded )?images to the SSTV gallery"
            r"(?: for (?:an? )?event certificate)?|Images will include a (?:special )?(?:crew )?"
            r"(?:holiday )?(?:photo|image)|Transmission 36 seconds on (?:2|two) minutes off)\.?",
            line,
            re.I,
        ):
            return None
    return a, z, _FREQUENCIES[mode[1].rstrip("0")]


def refresh(root, now_ms):
    """Called only within the worldwide forecast's throttled background refresh."""
    try:
        raw = _read()
    except (OSError, HTTPException):
        return
    event = _parse(raw)
    with closing(skydata.connection(root)) as db, db:
        db.execute(
            "create table if not exists sstv "
            "(slot integer primary key, seen integer, begin integer, finish integer, hz integer)"
        )
        db.execute(
            "insert into sstv values (1,?,?,?,?) on conflict(slot) do update set "
            "seen=excluded.seen, begin=excluded.begin, finish=excluded.finish, hz=excluded.hz "
            "where excluded.seen>=sstv.seen",
            (now_ms, *(event or (0, 0, 0))),
        )


def current(root, now_ms):
    """Return (start UTC ms, end UTC ms, frequency Hz) or no trusted notice."""
    if root is None:
        return None
    try:
        with closing(skydata.connection(root)) as db:
            row = None
            if db.execute(
                "select 1 from sqlite_master where type='table' and name='sstv'"
            ).fetchone():
                row = db.execute("select seen, begin, finish, hz from sstv where slot=1").fetchone()
    except (sqlite3.Error, OSError):
        return None
    if row is None:
        return _SERIES_36 if now_ms < _SERIES_36[1] else None
    if not all(type(v) is int for v in row):
        return None
    seen, a, z, hz = row
    if (
        0 <= now_ms - seen <= 7 * _DAY
        and now_ms < z
        and 0 < z - a <= 21 * _DAY
        and hz in _FREQUENCIES.values()
    ):
        return a, z, hz
    return None
