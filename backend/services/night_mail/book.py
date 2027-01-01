"""One Latitude-owned Night Mail book, shared by the home and field processes."""

import datetime as dt
import gzip
import json
import os
from functools import lru_cache
from pathlib import Path
import re
import sqlite3
import stat
import threading
import time

from backend.paths import PROJECT_ROOT
from . import crossings, library, outlook, packets, skydata, watch
from .library import require, Invalid

EMPTY = {"files": 0, "stays": [], "held": [], "warnings": []}
TIMES = {"fm": 15, "air": 30, "weather": 15, "picture": 210, "sea": 45}


@lru_cache(maxsize=1)
def geography():
    root = Path(__file__).parent
    chart = PROJECT_ROOT / "frontend-svelte/static/night-mail/post/chart.gz"
    data = json.loads(gzip.decompress(chart.read_bytes()))
    places = {k: data[k] for k in ("states", "places", "radio")}
    places["zones"] = json.loads((root / "zones.json").read_bytes())
    require(len(places["zones"][1]) == len(places["places"]))
    return places


@lru_cache(maxsize=1)
def sites():
    return frozenset(row[0] for row in geography()["places"])


def check_locations(doc):
    for row in library.validate(doc)["stays"]:
        require(row["site"] in sites() and row["tz"] in geography()["zones"][0])


@lru_cache(maxsize=1)
def atlas():
    root = Path(__file__).parent
    places = geography()
    return {
        "placeData": packets.b64(
            gzip.compress(json.dumps(places, separators=(",", ":")).encode(), mtime=0)
        ),
        "trackData": packets.b64((root / "orbit.gz").read_bytes()),
        "archiveHash": (root / "orbit.sha256").read_text("ascii").strip(),
    }


def line(value, limit):
    return type(value) is str and 0 < len(value) <= limit and value.isprintable()


def validate_scan(scan):
    require(type(scan) is dict and set(scan) == set(EMPTY))
    require(type(scan["files"]) is int and 0 <= scan["files"] <= 10000)
    for key, limit in [("stays", 1000), ("held", 1500), ("warnings", 20)]:
        require(type(scan[key]) is list and len(scan[key]) <= limit)
    require(all(line(w, 180) for w in scan["warnings"]))
    for h in scan["held"]:
        require(type(h) is str and re.fullmatch(r"[a-f0-9]{24}", h))
    for row in scan["stays"]:
        require(type(row) is dict and set(row) == {"city", "source", "a", "z", "flight"})
        require(line(row["city"], 110) and re.fullmatch(r"[A-Za-z .'-]+, [A-Z]{2}", row["city"]))
        require(
            type(row["flight"]) is bool
            and type(row["source"]) is str
            and re.fullmatch(r"[a-f0-9]{24}", row["source"])
        )
        require(0 <= (library.ymd(row["z"]) - library.ymd(row["a"])).days <= 366)


def validate_seed(seed):
    require(type(seed) is dict and set(seed) == {"doc", "notes"})
    doc = library.validate(seed["doc"])
    # The desktop supplies the pre-boat seed. Only the direct owner plays.
    require(all("voyages" not in stay for stay in doc["stays"]))
    require(not doc["resume"] or doc["resume"]["phase"] != "sail")
    require(not doc["links"] and not doc["marks"] and type(seed["notes"]) is dict)
    require(len(seed["notes"]) <= 1000)
    for key, row in seed["notes"].items():
        require(
            re.fullmatch(r"[0-9/-]{15,40}", key)
            and type(row) is dict
            and set(row) in ({"at", "words"}, {"at", "words", "correctedZ"})
        )
        require(type(row["at"]) is str and re.fullmatch(r"[0-9/-]{15,40}", row["at"]))
        if row.get("correctedZ") is not None:
            library.ymd(row["correctedZ"])
        require(
            type(row["words"]) is list
            and len(row["words"]) == 2
            and all(line(w, 900) for w in row["words"])
        )


class Book:
    def __init__(self, root, radio=None):
        self.root = root
        if root is not None:
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
            require(not root.is_symlink() and root.is_dir())
            if os.name == "posix":
                meta = root.stat()
                require(meta.st_uid == os.getuid() and not stat.S_IMODE(meta.st_mode) & 0o077)
            for f in ("Night Mail.sqlite3", "WorldSky.sqlite3"):
                require(not (root / f).is_symlink())
        self.shelf = library.Shelf(root)
        self.station = watch.WatchStation(self.shelf, **({"device": radio} if radio else {}))
        self.plan_lock = threading.Lock()
        self.forecast = None
        self.lookahead_lock = threading.Lock()
        self.lookahead_at = -1e12
        self.sky_lock = threading.Lock()
        self.last_check = -1e12
        self.sky_status = "cached"
        with self.shelf.db:
            self.shelf.db.execute(
                "create table if not exists itineraries (id integer primary key, scan text, notes text, received integer)"
            )

    def close(self):
        self.station.shutdown()
        self.shelf.close()

    def inbox(self):
        row = self.shelf.db.execute(
            "select scan,notes,received from itineraries where id=1"
        ).fetchone()
        if not row:
            return EMPTY, {}, None
        return json.loads(row[0]), json.loads(row[1]), row[2]

    def sync(self, p):
        require(set(p) in ({"scan"}, {"scan", "seed"}))
        validate_scan(p["scan"])
        seed = p.get("seed")
        if seed is not None:
            validate_seed(seed)
            check_locations(seed["doc"])
        db = self.shelf.db
        with self.shelf.lock, db:
            db.execute("begin immediate")
            _, notes, _ = self.inbox()
            if seed is not None:
                saved = self.shelf.load()
                current = saved["doc"]
                # An empty first browser visit must not outrun the one-time desktop import.
                if not current or (
                    not current["stays"] and not current["marks"] and not current["links"]
                ):
                    doc = seed["doc"].copy()
                    if current:
                        doc["mix"] = current["mix"]
                    data = library.encode(doc)
                    require(len(data) <= 1000000)
                    rev = saved["rev"] + 1
                    slot = db.execute("select slot from saves order by rev limit 1").fetchone()
                    db.execute(
                        "insert or replace into saves values(?,?,?,?)",
                        (slot[0] if slot else 0, rev, data, library.digest(data)),
                    )
                if not notes:
                    notes = seed["notes"]
            db.execute(
                "insert or replace into itineraries values (1,?,?,?)",
                (library.encode(p["scan"]), library.encode(notes), int(time.time() * 1000)),
            )
        return {"ok": True}

    def sky(self):
        if self.root is None:
            return b""
        try:
            return skydata.cached(self.root)
        except (OSError, sqlite3.Error):
            self.sky_status = "offline"
            return b""

    def look_ahead(self, retry=False):
        if self.root is None or not self.lookahead_lock.acquire(blocking=False):
            return
        if time.monotonic() - self.lookahead_at < (30 if retry else 600):
            self.lookahead_lock.release()
            return

        def run():
            try:
                outlook.refresh(self.root, int(time.time() * 1000))
            except Exception:
                # Public forecasts are optional. Do not log the request or block the book.
                pass
            finally:
                self.lookahead_lock.release()

        self.lookahead_at = time.monotonic()
        threading.Thread(target=run, name="Night Mail outlook", daemon=True).start()

    def check_sky(self):
        self.look_ahead()
        if self.root is None or time.monotonic() - self.last_check < 600:
            return
        if not self.sky_lock.acquire(blocking=False):
            return
        self.sky_status = "updating"
        self.last_check = time.monotonic()

        def run():
            try:
                skydata.refresh(self.root)
                self.sky_status = "current"
            except Exception:
                self.sky_status = "offline"
            finally:
                self.sky_lock.release()

        threading.Thread(target=run, daemon=True).start()

    def open(self, p, first):
        self.check_sky()
        sky = self.sky()
        with self.shelf.lock:
            scan, notes, received = self.inbox()
            saved = self.shelf.load()
            last = self.shelf.db.execute("select max(id) from mail").fetchone()[0]
            version = library.digest(library.encode([scan, last, len(sky), bool(notes)]))
            reply = dict(
                version=version, syncedAt=received, rev=saved["rev"], skyStatus=self.sky_status
            )
            if first:
                reply.update(
                    saved, travel=False, sample=False, companion=crossings.companion(self.root)
                )
            if first or p.get("version") != version or p.get("force"):
                reply.update(scan=scan, notes=notes, signals=self.shelf.letters(), fileErrors=0)
            if first or p.get("size") != len(sky):
                reply["sky"] = packets.b64(sky)
            return reply

    def dispatch(self, action, p):
        if action == "sync":
            return self.sync(p)
        if action in ("open", "check"):
            return self.open(p, action == "open")
        if action == "passes":
            require(not p)
            hour = int(time.time()) // 3600
            with self.plan_lock:
                if self.forecast and self.forecast[0] == hour:
                    return self.forecast[1]
                try:
                    a = dt.datetime.fromtimestamp((hour - 1) * 3600, skydata.UTC)
                    curve = skydata.read_block(a, a + dt.timedelta(hours=38))
                    if len(curve) != (38 * 60 + 1) * 6:
                        raise ValueError()
                except Exception as e:
                    raise Invalid(
                        "The ISS forecast is unavailable. Listening still works. Check again when online."
                    ) from e
                report = {"start": (hour - 1) * 3600000, "positions": packets.b64(curve)}
                self.forecast = (hour, report)
                return report
        if action == "touch":
            return {"ok": True}
        if action == "save":
            check_locations(p["doc"])
            return self.shelf.save(p["rev"], p["doc"])
        if action == "health":
            return self.station.health()
        if action in ("outlook", "watch"):
            preview = action == "outlook" and p.get("preview") is True
            if action == "outlook":
                require(set(p) == ({"site", "preview"} if preview else {"site"}))
            guide = watch.plan(self.root, p["site"], round(time.time() * 1000), preview=preview)
            if action == "watch":
                return self.station.watch(guide, p, self.root, self.lookahead_lock)
            self.look_ahead(retry=True)
            return dict(guide, updating=self.lookahead_lock.locked())
        if action == "skip":
            return self.station.skip(p["generation"])
        if action == "listen":
            require(p.get("seconds") == TIMES.get(p["mode"]) and p.get("seconds") is not None)
            return self.station.start(
                p["mode"],
                p["frequency"],
                p["seconds"],
                p.get("site", 0),
                p.get("replaceGeneration"),
            )
        if action == "report":
            return self.station.read()
        if action == "stop":
            if set(p) == {"requestId"}:
                return self.station.cancel_start(p["requestId"])
            return self.station.stop(p["generation"])
        if action == "review":
            return self.station.review(p["generation"])
        if action == "keep":
            return self.station.confirm(p["generation"], p.get("weather", False), p.get("picture"))
        if action == "signals":
            return {"signals": self.shelf.letters()}
        if action == "export":
            item = next((r for r in self.shelf.letters() if r["id"] == p["id"]), None)
            require(item is not None)
            data = self.shelf.media(item["id"]) if item["mode"] in packets.TYPES else None
            return packets.wire(item, data)
        if action == "media":
            return self.shelf.media(p["id"])
        if action == "import":
            return packets.ingest(self.shelf, p["packet"].encode("utf8"))
        raise Invalid("Unknown command.")
