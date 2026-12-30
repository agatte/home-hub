"""Night Mail's local, read-only importer for confirmed work hotel stays.

This reader returns only town, local dates, a trip grouping key, and whether
there was a confirmed flight. Nothing here writes files or contacts a service.
"""

import hashlib
import logging
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from pypdf import PdfReader

# Malformed PDFs can trigger diagnostic messages containing document text.
_pdf_log = logging.getLogger("pypdf")
_pdf_log.addHandler(logging.NullHandler())
_pdf_log.propagate = False

_STATES = set("""
    AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA
    MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX
    UT VT VA WA WV WI WY
""".split())
_TOWN = re.compile(r"([A-Z][A-Z .'-]{0,59}) ([A-Z]{2}) [0-9]{5}(?:-[0-9]{4})?")
_DAY = r"(?:([A-Z]{3}),?\s*)?([0-9]{1,2}/[0-9]{1,2}/[0-9]{4})\b"
_IN = re.compile(r"\bCHECK[ -]?IN DATE\s*:")
_OUT = re.compile(r"\bCHECK[ -]?OUT DATE\s*:")
_DATES = re.compile(_IN.pattern + r"\s*" + _DAY + r"\s+" + _OUT.pattern + r"\s*" + _DAY)
_CONFIRMED = re.compile(r"^STATUS\s*:\s*CONFIRMED\b")
_CHANGED = re.compile(
    r"\b(?:CANCELL?ED|CANCELL?ATION(?!\s+(?:POLICY|TERMS|FEE|DEADLINE))|"
    r"REVISED|REVISION|RESCHEDULED|REISSUED|UPDATED|REFUNDED|VOIDED|VOID|"
    r"ITINERARY CHANGE|CHANGE OF ITINERARY|SCHEDULE CHANGE)\b"
)
_HYPHENS = str.maketrans("\u00ad\u2010\u2011\u2012\u2013\u2014", "------")
_REVIEW = "Check a canceled or revised itinerary before adding that trip."
_INCOMPLETE = "Check an incomplete or unconfirmed itinerary, or enter its dates manually."
_CONFLICT = "Two bookings disagree or overlap. Check their dates before adding them."
_UNREADABLE = "A PDF could not be read. Check the file or enter the trip manually."


@dataclass(frozen=True)
class _Booking:
    # Only sanitized data survives parsing. The date order is check-in, checkout, city.
    hotels: tuple[tuple[str, str, str], ...]
    flight: bool
    warning: str = ""

    @property
    def source(self):
        # Stable across copies, renames and early returns. No filename, document
        # digest or booking reference participates, even before hashing.
        a, _, city = self.hotels[0]
        return hashlib.sha256(f"night-mail/1/{a}/{city}".encode()).hexdigest()[:24]


def _iso(weekday, value):
    month, day, year = map(int, value.split("/"))
    d = date(year, month, day)
    if not 1970 <= year <= 2099 or (
        weekday and weekday != ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")[d.weekday()]
    ):
        raise ValueError("Check the dates")
    return d.isoformat()


def _parse(pages, name=""):
    # The current print template often repeats a complete itinerary in the
    # text layer of each page. Other versions split it across several pages.
    lines = [
        " ".join(s.split())
        for page in dict.fromkeys(pages)
        for s in unicodedata.normalize("NFKC", page).translate(_HYPHENS).upper().splitlines()
        if s.strip()
    ]
    filename = re.sub(r"[^A-Z]+", " ", name.upper())
    changed = bool(_CHANGED.search(filename) or re.search(r"\bCANCEL\b", filename))
    changed |= any(_CHANGED.search(s) for s in lines)
    valid = all(page.strip() for page in pages)
    flight = False
    hotels = set()
    blocks = 0
    for i, line in enumerate(lines):
        if "ADD FLIGHT" in line:
            if _CONFIRMED.match(line):
                flight = True
            else:
                valid = False
        if not _IN.search(line):
            continue
        blocks += 1
        dates = _DATES.search(line)
        place = _TOWN.fullmatch(lines[i - 3]) if i >= 3 else None
        status = lines[i + 3] if i + 3 < len(lines) else ""
        if not (_CONFIRMED.match(status) and "ADD HOTEL" in status):
            valid = False
        if not (dates and place and place[2] in _STATES):
            valid = False
            continue
        try:
            a, z = _iso(dates[1], dates[2]), _iso(dates[3], dates[4])
        except ValueError:
            valid = False
            continue
        if not 0 < (date.fromisoformat(z) - date.fromisoformat(a)).days <= 366:
            valid = False
            continue
        hotels.add((a, z, place[1].title() + ", " + place[2]))

    ordered = tuple(sorted(hotels))
    if not ordered or blocks != sum(s.count("ADD HOTEL") for s in lines):
        valid = False
    if blocks != sum(len(_OUT.findall(s)) for s in lines):
        valid = False
    if any(left[1] > right[0] for left, right in zip(ordered, ordered[1:])):
        valid = False
    warning = "" if valid else _INCOMPLETE
    return _Booking(ordered, flight, _REVIEW if changed else warning)


def _read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected an ordinary file")
    with path.open("rb") as stream:
        if not 0 < stream.seek(0, 2) <= 12 * 1024 * 1024:
            raise ValueError("Unexpected size")
        stream.seek(0)
        if stream.read(5) != b"%PDF-":
            raise ValueError("Not a PDF")
        stream.seek(0)
        pdf = PdfReader(stream)
        if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 40:
            raise ValueError("Unsupported PDF")
        pages = []
        for page in pdf.pages:
            text = page.extract_text()
            if len(text) > 250_000:
                raise ValueError("Unexpected page size")
            pages.append(text)
        return _parse(pages, path.stem)


def scan(folder):
    """Read direct children only. Leave held trips untouched for manual review."""
    try:
        files = [p for p in Path(folder).iterdir() if p.suffix.lower() == ".pdf"]
    except OSError:
        return {"files": 0, "stays": [], "held": [],
                "warnings": ["The itinerary folder is unavailable. Try again later."]}

    candidates = defaultdict(set)
    warnings = set()
    held = set()
    for path in files:
        try:
            booking = _read(path)
        except Exception:
            # Parser exceptions can include private text, paths and identifiers.
            warnings.add(_UNREADABLE)
            continue
        if booking.warning:
            warnings.add(booking.warning)
        if booking.hotels:
            candidates[booking.source].add(booking)
            if booking.warning:
                held.add(booking.source)

    # Never take the first or newest copy on faith. Also catch revisions
    # which moved the first arrival, changing the grouping key.
    intervals = []
    for source, versions in candidates.items():
        if len({(b.hotels, b.flight) for b in versions}) > 1:
            warnings.add(_CONFLICT)
            held.add(source)
        for booking in versions:
            intervals.extend((a, z, source) for a, z, _ in booking.hotels)
    end, previous = "", None
    for a, z, source in sorted(intervals):
        if a < end and source != previous:
            warnings.add(_CONFLICT)
            held.update((previous, source))
        if z > end:
            end, previous = z, source

    stays = []
    for source, versions in candidates.items():
        if source not in held:
            booking, = versions
            for a, z, city in booking.hotels:
                stays.append({"city": city, "a": a, "z": z,
                              "source": source, "flight": booking.flight})
    stays.sort(key=lambda stay: stay["a"])
    return {"files": len(files), "stays": stays, "held": sorted(held),
            "warnings": sorted(warnings)}
