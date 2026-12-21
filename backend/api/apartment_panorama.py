"""Optional, bounded, owner-only lighting layers for the apartment motion package."""
from __future__ import annotations

import json
import sqlite3

LAYERS = ("Room", "Screen", "Hearth", "Shade", "Glass", "GradientLow", "GradientHigh")
LIMITS = {**dict.fromkeys(LAYERS, 3 * 1024 * 1024), "lut": 64**3 * 3, "meta": 2048}


def has_panorama(db: sqlite3.Connection) -> bool:
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='panorama'"
    ).fetchone() is not None


def validate(name: str, data: bytes) -> None:
    if not 0 < len(data) <= LIMITS[name]:
        raise ValueError("invalid panorama asset size")
    if name == "meta":
        meta = json.loads(data)
        peaks = meta.get("peaks") if isinstance(meta, dict) else None
        if (not isinstance(peaks, dict) or set(meta) != {"peaks"} or set(peaks) != set(LAYERS)
                or not all(type(n) in (int, float) and 0 < n <= 65535 for n in peaks.values())):
            raise ValueError("invalid panorama peaks")
    elif name == "lut":
        if len(data) != LIMITS[name]:
            raise ValueError("invalid panorama lookup table")
    else:
        # Single lossless VP8L chunk. Bound decoded dimensions before sending to the browser.
        size = int.from_bytes(data[16:20], "little")
        dimensions = int.from_bytes(data[21:25], "little")
        if (len(data) < 26 or data[:4] != b"RIFF"
                or int.from_bytes(data[4:8], "little") + 8 != len(data)
                or data[8:16] != b"WEBPVP8L" or data[20] != 0x2F
                or size + (size % 2) + 20 != len(data)
                or dimensions != (2719 | (1559 << 14))):
            raise ValueError("invalid lossless panorama layer")


def register(router) -> None:
    from fastapi import Response

    from backend.api.apartment_motion import _HEADERS, _package, _unavailable, _version

    @router.get("/{version}/panorama/{name}")
    def apartment_panorama(version: str, name: str):
        if name not in LIMITS:
            _unavailable()
        with _package() as db:
            _version(db, version)
            row = db.execute(
                "SELECT data FROM panorama WHERE name=? AND typeof(data)='blob' "
                "AND length(data) BETWEEN 1 AND ? LIMIT 1",
                (name, LIMITS[name]),
            ).fetchone()
            if row is None:
                _unavailable()
            validate(name, row[0])
        kind = {"meta": "application/json", "lut": "application/octet-stream"}
        return Response(row[0], media_type=kind.get(name, "image/webp"), headers=_HEADERS)
