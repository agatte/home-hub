"""Keep the boat log with each private save, without changing legacy save rows."""

import copy
import datetime as dt

# Keep coordinates and puzzle state only. No location strings, notes or receiver media.
LIMITS = {
    "port": 6,
    "lane": 2,
    "berth": 2,
    "dial": 100,
    "x": 1000,
    "visits": 127,
    "press": 63,
    "turn": 23,
    "record": 2**53 - 1,
    "flags": 31,
}
STEPS = ("dial", "river", "works", "sky", "paper", "sent")


def check(entries, require, ymd):
    require(type(entries) is dict and len(entries) <= 400)
    for day, entry in entries.items():
        ymd(day)
        require(type(entry) is dict)
        require(entry.keys() - {"sealed"} == LIMITS.keys() | {"step"})
        if "sealed" in entry:
            stamp = entry["sealed"]
            require(
                type(stamp) is dict and set(stamp) == {"port", "berth", "visits", "flags", "record"}
            )
            require(stamp["port"] != 3)
            for key, value in stamp.items():
                require(type(value) is int and 0 <= value <= LIMITS[key])
        require(entry["step"] in STEPS and entry["port"] != 3)
        for name, maximum in LIMITS.items():
            require(type(entry[name]) is int and 0 <= entry[name] <= maximum)


def pack(doc):
    """A pre-boat server can still read all its letters after an owner rollback."""
    plain = copy.deepcopy(doc)
    log = {}
    for stay in plain["stays"]:
        if "voyages" in stay:
            log[stay["id"]] = stay.pop("voyages")
    cursor = plain["resume"]
    if cursor and cursor["phase"] == "sail":
        log["resume"] = cursor["id"]
        cursor["phase"] = "cover"
    return plain, log


def unpack(doc, log, require):
    require(type(log) is dict)
    if "resume" in log:
        require(doc["resume"] and log["resume"] == doc["resume"]["id"])
        doc["resume"]["phase"] = "sail"
    for stay in doc["stays"]:
        if stay["id"] in log:
            stay["voyages"] = log[stay["id"]]
    return doc


def rejoin(doc, log, require):
    """Preserve a later legacy cursor except at the matching unfinished crossing."""
    require(type(log) is dict)
    prior = log.pop("resume", None)
    cursor = doc.get("resume")
    if cursor and cursor.get("id") == prior and cursor.get("phase") == "cover":
        for stay in doc["stays"]:
            if stay["id"] == prior:
                day = dt.date.fromisoformat(stay["a"]) + dt.timedelta(days=stay["night"])
                voyage = log.get(prior, {}).get(day.isoformat())
                if voyage and voyage["step"] != "sent":
                    log["resume"] = prior
    return unpack(doc, log, require)


def companion(root):
    """An optional name lives on the host only and never enters the shared assets."""
    if root:
        path = root / "companion.txt"
        try:
            if not path.is_symlink() and path.is_file() and path.stat().st_size <= 96:
                name = path.read_text("utf8").strip()
                if 1 <= len(name) <= 20 and name.isalpha():
                    return name
        except (OSError, UnicodeError):
            pass
    return "Fig"
