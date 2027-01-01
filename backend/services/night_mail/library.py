"""Small private desktop save with version checks and the last two previous snapshots."""

import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import threading

from . import crossings

ROOT = Path(__file__).resolve().parent


class Invalid(ValueError):
    pass


class Conflict(RuntimeError):
    pass


def require(ok):
    if not ok:
        raise Invalid("The travel book did not pass validation.")


def ymd(s):
    require(isinstance(s, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", s))
    d = dt.date.fromisoformat(s)
    require(1970 <= d.year <= 2099)
    return d


def validate(doc):
    require(
        type(doc) is dict
        and set(doc) == {"edition", "stays", "resume", "mix", "marks", "links", "holds"}
    )
    require(
        doc["edition"] == "window-2" and type(doc["stays"]) is list and len(doc["stays"]) <= 1000
    )
    ids = set()
    occupied = []
    for t in doc["stays"]:
        require(
            type(t) is dict
            and not (
                t.keys()
                - {
                    "id",
                    "site",
                    "a",
                    "z",
                    "tz",
                    "night",
                    "done",
                    "returnDate",
                    "bookedA",
                    "bookedZ",
                    "source",
                    "flight",
                    "manual",
                    "skip",
                    "signed",
                    "approved",
                    "voyages",
                }
            )
        )
        require(type(t["site"]) is int and 100000 < t["site"] < 10000000)
        require(
            isinstance(t["id"], str)
            and re.fullmatch(r"[\d/-]{15,40}", t["id"])
            and t["id"] not in ids
        )
        parts = t["id"].split("/")
        require(len(parts) == 3 and parts[0] == str(t["site"]))
        require(0 <= (ymd(parts[2]) - ymd(parts[1])).days <= 366)
        ids.add(t["id"])
        for label in ("a", "bookedA"):
            start = ymd(t[label])
            end = ymd(t["z" if label == "a" else "bookedZ"])
            span = (end - start).days
            require(0 <= span <= 366)
            if label == "a":
                require(type(t["night"]) is int and 0 <= t["night"] < max(span, 1))
                if span and not t["skip"]:
                    occupied.append((start, end))
        require(isinstance(t["tz"], str) and re.fullmatch(r"[a-zA-Z0-9_+./-]{1,60}", t["tz"]))
        require(isinstance(t["source"], str) and re.fullmatch(r"(?:[a-f0-9]{24})?", t["source"]))
        require(all(type(t[k]) is bool for k in ["flight", "done", "skip", "manual"]))
        if "voyages" in t:
            crossings.check(t["voyages"], require, ymd)
        if "approved" in t:
            require(
                isinstance(t["approved"], str) and re.fullmatch(r"[\d./-]{1,60}", t["approved"])
            )
        if t.get("returnDate"):
            ymd(t["returnDate"])
        require(type(t["signed"]) is list and len(t["signed"]) <= 400)
        for day in t["signed"]:
            ymd(day)
    occupied.sort()
    require(all(l[1] <= r[0] for l, r in zip(occupied, occupied[1:])))
    resume = doc["resume"]
    if resume is not None:
        require(
            type(resume) is dict and set(resume) == {"id", "phase", "u"} and resume["id"] in ids
        )
        require(
            resume["phase"] in ("cover", "tune", "letter", "reply", "sail")
            and type(resume["u"]) in (int, float)
            and 0 <= resume["u"] <= 1
        )
    mix = doc["mix"]
    require(type(mix) is dict and set(mix) == {"music", "effects", "guide", "receiver", "muted"})
    require(
        type(mix["muted"]) is bool
        and all(
            type(mix[k]) is int and 0 <= mix[k] <= 100
            for k in ("music", "effects", "guide", "receiver")
        )
    )
    require(type(doc["marks"]) is list and len(doc["marks"]) <= 10000)
    for item in doc["marks"]:
        require(type(item) is int and 0 < item <= 2**53 - 1)
    require(type(doc["links"]) is dict and len(doc["links"]) <= 10000)
    for name, value in doc["links"].items():
        require(name.isdecimal() and len(name) <= 16 and (value in ids or value == "skip"))
    require(type(doc["holds"]) is list and len(doc["holds"]) <= 1500)
    require(all(type(h) is str and re.fullmatch(r"[a-f0-9]{24}", h) for h in doc["holds"]))
    return doc


def encode(value):
    return json.dumps(
        value, ensure_ascii=True, allow_nan=False, separators=(",", ":"), sort_keys=True
    )


def digest(payload):
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


class Shelf:
    def __init__(self, root=ROOT):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(
            ":memory:" if root is None else str(Path(root) / "Night Mail.sqlite3"),
            timeout=6,
            check_same_thread=False,
        )
        with self.db:
            self.db.execute("pragma journal_mode=persist")
            self.db.execute("pragma synchronous=full")
            self.db.execute(
                "create table if not exists saves (slot integer primary key, rev integer unique, doc text, sha text)"
            )
            self.db.execute(
                "create table if not exists mail (id integer primary key, stamp integer, summary text, media blob)"
            )
            self.db.execute(
                "create table if not exists crossings (slot integer primary key, rev integer unique, log text, sha text)"
            )
            self.db.execute("create unique index if not exists one_capture on mail(stamp)")

    def close(self):
        with self.lock:
            self.db.close()

    def load(self):
        with self.lock:
            rows = self.db.execute(
                "select s.rev,s.doc,s.sha,c.log,c.sha from saves s left join crossings c "
                "on s.slot=c.slot and s.rev=c.rev order by s.rev desc"
            ).fetchall()
            for i, (rev, payload, check, log, seal) in enumerate(rows):
                try:
                    require(check == digest(payload))
                    doc = json.loads(payload)
                    if log is not None:
                        require(seal == digest(log))
                        doc = crossings.unpack(doc, json.loads(log), require)
                    else:
                        # Older servers can write newer base saves after rollback, but
                        # never touch the boat table. Preserve that server's edits and
                        # rejoin only the latest validated log by immutable stay ID.
                        prior = self.db.execute(
                            "select rev,log,sha from crossings order by rev desc limit 1"
                        ).fetchone()
                        if prior and rev > prior[0]:
                            require(prior[2] == digest(prior[1]))
                            doc = crossings.rejoin(doc, json.loads(prior[1]), require)
                    return {
                        "rev": rows[0][0],
                        "doc": validate(doc),
                        "recovered": bool(i),
                    }
                except (Invalid, ValueError, KeyError, TypeError, AttributeError, OverflowError):
                    continue
            if rows:
                raise Invalid("Your existing save could not be read. No changes were made.")
            return {"rev": 0, "doc": None, "recovered": False}

    def save(self, rev, doc):
        require(type(rev) is int and rev >= 0)
        require(len(encode(validate(doc))) <= 1_000_000)
        plain, extra = crossings.pack(doc)
        payload, log = encode(plain), encode(extra)
        with self.lock, self.db:
            self.db.execute("begin immediate")
            saved = self.load()
            if saved["doc"] == doc and not saved["recovered"]:
                return {"rev": saved["rev"]}
            if rev != saved["rev"]:
                raise Conflict("Progress changed in another window. Your edits are still here.")
            # A still-open old tab strips unfamiliar fields. Refuse a silent loss.
            incoming = {s["id"]: s.get("voyages", {}) for s in doc["stays"]}
            for stay in (saved["doc"] or {}).get("stays", []):
                if not stay.get("voyages", {}).keys() <= incoming.get(stay["id"], {}).keys():
                    raise Conflict("Reopen the current book to keep the boat log.")
            rev += 1
            if saved["recovered"]:
                # Write to the damaged newest slot and leave the recovered snapshot intact.
                slot = self.db.execute(
                    "select slot from saves order by rev desc limit 1"
                ).fetchone()[0]
            else:
                slots = self.db.execute("select slot from saves order by rev").fetchall()
                slot = (
                    slots[0][0]
                    if len(slots) >= 3
                    else next(i for i in range(3) if (i,) not in slots)
                )
            self.db.execute(
                "insert into saves values(?,?,?,?) on conflict(slot) do update set rev=excluded.rev,doc=excluded.doc,sha=excluded.sha",
                (slot, rev, payload, digest(payload)),
            )
            self.db.execute(
                "insert into crossings values(?,?,?,?) on conflict(slot) do update set "
                "rev=excluded.rev,log=excluded.log,sha=excluded.sha",
                (slot, rev, log, digest(log)),
            )
        return {"rev": rev}

    def keep(self, record, media=None):
        with self.lock, self.db:
            summary = encode(record)
            self.db.execute("begin immediate")
            old = self.db.execute(
                "select id,summary,media from mail where stamp=?", (record["start"],)
            ).fetchone()
            if old:
                if old[1] == summary and old[2] == media:
                    return dict(record, id=old[0])
                raise Conflict(
                    "A different capture has the same start time. Both original files are safe."
                )
            cur = self.db.execute(
                "insert into mail(stamp,summary,media) values(?,?,?)",
                (record["start"], summary, media),
            )
            return dict(record, id=cur.lastrowid)

    def letters(self):
        with self.lock:
            return [
                dict(json.loads(r), id=i)
                for i, r in self.db.execute(
                    "select id,summary from mail order by stamp desc,id desc"
                )
            ]

    def media(self, key):
        require(type(key) is int and 0 < key < 2**53)
        with self.lock:
            row = self.db.execute("select media from mail where id=?", (key,)).fetchone()
            require(row is not None and row[0] is not None)
            return bytes(row[0])
