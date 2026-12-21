"""Add private lighting layers to a fresh copy of a reviewed apartment motion package."""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.api.apartment_panorama import LAYERS, LIMITS, has_panorama, validate
from scripts.build_apartment_motion_package import safe_output


def read(path, limit):
    with path.open("rb") as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise ValueError("oversized panorama input")
    return data


def prepare(base: Path, pack: Path, lut: Path, output: Path) -> str:
    base = base.resolve(strict=True)
    pack = pack.resolve(strict=True)
    output = safe_output(output, [pack])
    layers = json.loads(read(pack / "layers.json", 16384))
    peaks = {name: layers[name]["peak"] for name in LAYERS}
    assets = {"meta": json.dumps({"peaks": peaks}, allow_nan=False).encode(),
              "lut": read(lut, LIMITS["lut"])}
    for name in LAYERS:
        data = read(pack / f"{name}.webp", LIMITS[name])
        if len(data) != layers[name]["bytes"]:
            raise ValueError("panorama pack size mismatch")
        assets[name] = data
    digest = hashlib.sha256(b"homehub-panorama-v1\0")
    for name, data in assets.items():
        validate(name, data)
        digest.update(hashlib.sha256(data).digest())
    with closing(sqlite3.connect(f"{base.as_uri()}?mode=ro&immutable=1", uri=True)) as source:
        source.execute("PRAGMA trusted_schema=OFF")
        old, = source.execute("SELECT version FROM metadata LIMIT 2").fetchall()
        if has_panorama(source) or not re.fullmatch("[a-f0-9]{64}", old[0]):
            raise ValueError("expected an unextended motion package")
        digest.update(old[0].encode())
        version = digest.hexdigest()
        with output.open("xb"):
            pass
        with closing(sqlite3.connect(output)) as db, db:
            source.backup(db)
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            db.execute("CREATE TABLE panorama(name TEXT PRIMARY KEY, data BLOB NOT NULL)")
            db.executemany("INSERT INTO panorama VALUES (?,?)", assets.items())
            db.execute("UPDATE metadata SET version=?", (version,))
    return version


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("base", "pack", "lut", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    print(prepare(**vars(parser.parse_args())))
