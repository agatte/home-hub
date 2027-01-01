"""A portable observation has a UTC time, type and small payload. It never contains raw aircraft or vessel messages."""

import base64
import hashlib
import io
import json
import struct
import time
import wave
import zlib
import threading
from .library import encode, require, Invalid, Conflict
from . import receiver

MAX_BYTES = 4_000_000
MODES = {"air", "weather", "picture", "sea", "fm"}
TYPES = {"weather": "audio/wav", "picture": "image/png"}


def b64(data):
    return base64.b64encode(data).decode("ascii")


def un64(text):
    require(type(text) is str and len(text) <= MAX_BYTES)
    return base64.b64decode(text, validate=True)


def png_check(data):
    """Strip metadata and allow only an actual browser-size decoded picture."""
    require(56 <= len(data) <= 500000 and data[:8] == b"\x89PNG\r\n\x1a\n")
    out = bytearray(data[:8])
    compressed = bytearray()
    off = 8
    channels = None
    saw_pixels = saw_depths = False
    while off < len(data):
        n = struct.unpack_from(">I", data, off)[0]
        tag = data[off + 4 : off + 8]
        block = data[off + 8 : off + 8 + n]
        end = off + 12 + n
        require(
            end <= len(data)
            and zlib.crc32(tag + block) == struct.unpack_from(">I", data, end - 4)[0]
        )
        if tag == b"IHDR":
            require(off == 8 and n == 13)
            w, h, depth, mode, c, f, i = struct.unpack(">IIBBBBB", block)
            require((w, h, depth, c, f, i) == (320, 240, 8, 0, 0, 0) and mode in (2, 6))
            channels = 3 if mode == 2 else 4
        elif tag == b"sBIT":
            # Canvas encoders may declare significant bits per channel. Validate
            # this optional metadata once, then keep only the original pixels.
            require(channels and not saw_depths and not saw_pixels and n == channels)
            require(all(1 <= depth <= 8 for depth in block))
            saw_depths = True
            off = end
            continue
        elif tag == b"IDAT":
            require(channels)
            saw_pixels = True
            compressed.extend(block)
        elif tag == b"IEND":
            require(n == 0 and end == len(data))
        else:
            require(tag in (b"pHYs", b"sRGB", b"gAMA", b"cHRM", b"iCCP", b"eXIf", b"tEXt"))
            off = end
            continue
        out.extend(data[off:end])
        off = end
    require(channels and tag == b"IEND" and compressed)
    expect = 240 * (1 + 320 * channels)
    decomp = zlib.decompressobj()
    img = decomp.decompress(compressed, expect + 1)
    require(len(img) == expect and decomp.eof and not decomp.unused_data)
    return bytes(out)


def validate(entry, data):
    require(
        type(entry) is dict
        and set(entry)
        == ({"mode", "start", "frequency", "seconds", "bins", "count", "altitudes", "site"}
            | ({"ps", "pi"} if entry.get("mode") == "fm" else set()))
    )
    m = entry["mode"]
    require(type(m) is str and m in MODES)
    for k in ["start", "frequency", "seconds", "count", "site"]:
        require(type(entry[k]) is int)
    require(1_577_836_800_000 <= entry["start"] <= int(time.time() * 1000) + 120000)
    require(0 <= entry["site"] < 10000000)
    require(
        entry["frequency"] in receiver.FREQUENCIES[m]
        and 1 <= entry["seconds"] <= receiver.LIMITS[m]
    )
    bins = entry["bins"]
    require(type(bins) is list and len(bins) == entry["seconds"])
    require(all(type(b) is int and 0 <= b <= (100 if m in TYPES else 200000) for b in bins))
    alt = entry["altitudes"]
    require(type(alt) is list and len(alt) == (6 if m == "air" else 0))
    require(all(type(b) is int and 0 <= b <= entry["count"] for b in alt))
    require(sum(alt) <= entry["count"])
    if m == "fm":
        require(entry["count"] >= 8 and receiver.rds.valid_label(entry["pi"], entry["ps"]))
    if m in TYPES:
        require(entry["count"] == 0 and type(data) is bytes)
        if m == "weather":
            require(len(data) == 44 + entry["seconds"] * 48000)
            with wave.open(io.BytesIO(data), "rb") as f:
                require(f.getparams()[:4] == (1, 2, 24000, 24000 * entry["seconds"]))
                require(len(f.readframes(f.getnframes())) + 44 == len(data))
        else:
            require(entry["seconds"] >= 36)
            data = png_check(data)
    else:
        require(data is None and entry["count"] == sum(bins) > 0)
    return entry, data


def wire(entry, data):
    entry = {k: v for k, v in entry.items() if k not in ("id", "file", "imported")}
    entry, data = validate(entry, data)
    body = {"format": "NightMail-Radio-1", "signal": entry, "media": b64(data) if data else None}
    payload = encode(body).encode()
    return encode(dict(body, check=hashlib.sha256(payload).hexdigest())).encode()


def parse(raw):
    require(0 < len(raw) <= MAX_BYTES)
    obj = json.loads(raw)
    require(
        type(obj) is dict
        and set(obj) == {"format", "signal", "media", "check"}
        and obj["format"] == "NightMail-Radio-1"
    )
    check = obj.pop("check")
    require(check == hashlib.sha256(encode(obj).encode()).hexdigest())
    return validate(obj["signal"], un64(obj["media"]) if obj["media"] is not None else None)


def store(shelf, entry, data):
    entry, data = validate(entry, data)
    record = shelf.keep(entry, data)
    return record


def ingest(shelf, raw):
    try:
        entry, data = parse(raw)
        return store(shelf, entry, data)
    except (
        ValueError,
        KeyError,
        TypeError,
        OverflowError,
        IndexError,
        RecursionError,
        EOFError,
        struct.error,
        wave.Error,
        zlib.error,
    ) as exc:
        raise Invalid("This capture is incomplete or unsupported. Your book is unchanged.") from exc


def observation(result, site, started):
    record = {
        k: result[k] for k in ("mode", "frequency", "seconds", "count", "bins", "altitudes")
    }
    if record["mode"] == "fm":
        if not result.get("pi") or not result.get("ps"):
            return None
        record.update(pi=result["pi"], ps=result["ps"])
    return dict(record, site=site, start=started)


class Station:
    """Single explicit listen. No polling USB or running a command until the owner starts."""

    def __init__(self, shelf, device=receiver):
        self.shelf = shelf
        self.device = device
        self.event = threading.Event()
        self.lock = threading.RLock()
        self.thread = None
        self.generation = time.time_ns() // 1000000
        self.state = {"status": "idle", "generation": 0}
        self.pending = None
        self.closed = False

    def health(self):
        return self.device.health()

    def read(self):
        with self.lock:
            return self.state.copy()

    def start(self, mode, frequency, seconds, site=0, replace_generation=None):
        require(
            type(mode) is str
            and mode in MODES
            and type(frequency) is int
            and frequency in receiver.FREQUENCIES[mode]
        )
        require(
            type(seconds) is int
            and 1 <= seconds <= receiver.LIMITS[mode]
            and type(site) is int
            and 0 <= site < 10000000
        )
        with self.lock:
            if self.closed or (self.thread and self.thread.is_alive()):
                raise Conflict("The receiver is still listening. Stop it before changing bands.")
            if self.pending is not None and (
                type(replace_generation) is not int or replace_generation != self.generation
            ):
                raise Conflict("Review the pending recording before listening again.")
            self.event.clear()
            self.generation += 1
            self.pending = None
            self.state = {
                "status": "listening",
                "site": site,
                "generation": self.generation,
                "mode": mode,
                "frequency": frequency,
                "seconds": seconds,
                "elapsed": 0,
                "count": 0,
                "bins": [],
            }
            self.thread = threading.Thread(
                target=self._capture, args=(mode, frequency, seconds, site), daemon=True
            )
            self.thread.start()
            return self.read()

    def stop(self, generation):
        with self.lock:
            if generation == self.generation and self.state["status"] == "listening":
                self.event.set()
            return self.read()

    def shutdown(self):
        with self.lock:
            self.closed = True
            self.event.set()
            worker = self.thread
        if worker and worker.is_alive():
            worker.join()

    def _capture(self, mode, frequency, seconds, site):
        first = None

        def update(item):
            nonlocal first
            with self.lock:
                if first is None:
                    first = round(1000 * (time.time() - item["elapsed"]))
                self.state.update(item)

        try:
            result = self.device.capture(mode, frequency, seconds, self.event, update)
            payload = result.pop("wav", None)
            started = first or round(1000 * (time.time() - seconds))
            record = observation(result, site, started)
            with self.lock:
                if self.event.is_set():
                    raise receiver.ReceiverError("cancelled", "Listening stopped.")
                self.state.update(result, start=started)
                if mode in TYPES:
                    self.pending = (record, payload)
                    self.state["status"] = "review"
                elif record and record["count"] > 0:
                    self._keep(record, None)
                else:
                    self.state.update(status="empty")
        except receiver.ReceiverError as exc:
            with self.lock:
                self.state.update(
                    status="stopped" if exc.code == "cancelled" else "error", message=str(exc)
                )
        except Exception:
            with self.lock:
                self.state.update(
                    status="error",
                    message="The capture did not finish saving. Check the receiver and free space, then retry.",
                )

    def _keep(self, entry, data):
        record = store(self.shelf, entry, data)
        self.pending = None
        self.state.update(status="saved", item=record)

    def review(self, generation):
        with self.lock:
            require(self.pending and generation == self.generation)
            return self.pending[1]

    def confirm(self, generation, weather=False, picture=None):
        with self.lock:
            if generation == self.generation and self.state["status"] == "saved":
                return self.read()
            require(self.pending and generation == self.generation)
            record, data = self.pending
            if record["mode"] == "weather":
                require(weather is True and picture is None)
            else:
                require(record["mode"] == "picture" and not weather)
                data = un64(picture)
            try:
                self._keep(record, data)
            except (EOFError, struct.error, wave.Error, zlib.error) as exc:
                raise Invalid("The recording is incomplete. Check it before saving.") from exc
            return self.read()
