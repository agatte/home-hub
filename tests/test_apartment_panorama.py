import json
import sqlite3
from contextlib import closing

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api import apartment_motion as motion
from backend.api.apartment_panorama import LAYERS, LIMITS, has_panorama
from scripts.add_apartment_panorama import prepare

BASE = "/api/owner/apartment-motion"
FETCH = {"Sec-Fetch-Mode": "same-origin", "Sec-Fetch-Dest": "empty"}
WEBP = b"RIFF" + (18).to_bytes(4, "little") + b"WEBPVP8L\x06\0\0\0\x2f" + (
    2719 | (1559 << 14)
).to_bytes(4, "little") + b"\0"


@pytest.fixture
def inputs(tmp_path):
    base = tmp_path / "original.sqlite3"
    with closing(sqlite3.connect(base)) as db, db:
        db.execute("CREATE TABLE metadata(version TEXT, catalog TEXT)")
        db.execute("INSERT INTO metadata VALUES (?, '{}')", ("a" * 64,))
    pack = tmp_path / "Pack"
    pack.mkdir()
    for layer in LAYERS:
        (pack / f"{layer}.webp").write_bytes(WEBP)
    info = {key: {"peak": 5.5, "bytes": len(WEBP)} for key in LAYERS}
    (pack / "layers.json").write_text(json.dumps(info), encoding="utf8")
    lut = tmp_path / "lut.bin"
    lut.write_bytes(bytes(LIMITS["lut"]))
    return base, pack, lut, tmp_path / "extended.sqlite3"


def test_private_layers(inputs, monkeypatch):
    base, _, lut, output = inputs
    version = prepare(*inputs)
    assert version != "a" * 64
    with closing(sqlite3.connect(base)) as db:
        assert not has_panorama(db)
        assert db.execute("SELECT version FROM metadata").fetchone() == ("a" * 64,)
    with pytest.raises(FileExistsError):
        prepare(*inputs)
    app = FastAPI()
    app.include_router(motion.router)
    client = TestClient(app)
    monkeypatch.setattr(motion.settings, "HOME_HUB_APARTMENT_MOTION_FILE", str(output))
    monkeypatch.setattr(motion, "valid_same_origin_owner_read", lambda request: False)
    root = f"{BASE}/{version}/panorama"
    assert client.get(f"{root}/Room", headers=FETCH).status_code == 404
    monkeypatch.setattr(motion, "valid_same_origin_owner_read", lambda request: True)
    assert client.get(f"{root}/Room").status_code == 404
    assert client.get(f"{BASE}/{'a'*64}/panorama/Room", headers=FETCH).status_code == 409
    assert client.get(f"{BASE}/{version}/catalog", headers=FETCH).json()["panorama"] is True
    assert client.get(f"{root}/meta", headers=FETCH).json() == {"peaks": dict.fromkeys(LAYERS, 5.5)}
    assert client.get(f"{root}/lut", headers=FETCH).content == lut.read_bytes()
    for layer in LAYERS:
        response = client.get(f"{root}/{layer}", headers=FETCH)
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["content-type"] == "image/webp"
        assert response.content == WEBP
    assert client.get(f"{root}/unknown", headers=FETCH).status_code == 404
    with closing(sqlite3.connect(output)) as db, db:
        db.execute("UPDATE panorama SET data = zeroblob(5)")
    for name in ("Room", "lut", "meta"):
        assert client.get(f"{root}/{name}", headers=FETCH).status_code == 404


@pytest.mark.parametrize("case", ["lut", "dimensions", "peak"])
def test_invalid_pack_does_not_create_output(inputs, case):
    _, pack, lut, output = inputs
    if case == "lut":
        lut.write_bytes(b"short")
    elif case == "dimensions":
        (pack / "Room.webp").write_bytes(WEBP[:21] + bytes(5))
    else:
        meta = pack / "layers.json"
        meta.write_text(meta.read_text(encoding="utf8").replace("5.5", "0"), encoding="utf8")
    with pytest.raises(ValueError):
        prepare(*inputs)
    assert not output.exists()
