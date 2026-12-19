#!/usr/bin/env python3
"""Build one private, local Quiet Atlas motion package from reviewed frame packs."""

from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from dataclasses import dataclass
import hashlib
import json
import math
import mmap
from pathlib import Path
import runpy
import sqlite3
import struct
import sys


SLOT_COUNT = 211
FIRE_SLOT_COUNT = 120
FIRE_BLOCK_SIZE = 8
FIRE_DIMENSIONS = (432, 768, 4)
MAX_FRAME_BYTES = 2 * 1024 * 1024
MAX_PACKET_BYTES = 3 * 1024 * 1024
MAX_JPEG_BYTES = (MAX_PACKET_BYTES - 4 * 7) // 6
MAX_CATALOG_BYTES = 512 * 1024
DEVICES = {"desktop": (1280, 720), "phone": (864, 486)}
PHASES = (
    "desk-off",
    "desk-from-cinema",
    "desk-already-on",
    "cinema-off",
    "cinema-both",
    "cinema-already-on",
    "rest-desk",
    "rest-cinema",
    "rest-both",
    "rest-from-desk-both",
)
STARTUP_PHASES = {"cinema-off", "cinema-both"}
SWITCH_ENDPOINTS = {
    "cinema-switch": ((-70, -0.154, 1, 0), (-21, -0.193, 0, 1)),
    "desk-switch": ((-21, -0.193, 0, 1), (-70, -0.154, 1, 0)),
}
BARE_PHASES = {
    *STARTUP_PHASES,
    "cinema-already-on",
    "desk-already-on",
    "desk-from-cinema",
    "rest-cinema",
    "rest-both",
    "rest-from-desk-both",
}
STILL_PHASES = {
    "rest": "rest-both",
    "desk": "desk-off",
    "cinema": "cinema-off",
    "desk-both": "desk-already-on",
    "cinema-both": "cinema-both",
}
SAMPLE_BOUNDS = ((-70.01, -20.99), (-0.196, -0.111), (0, 1), (0, 1), (-1, 5.84), (-1, 7))
SESSION_PHASES = ("desk-off", "cinema-both", "rest-both")


@dataclass(frozen=True)
class Pack:
    path: Path
    offsets: tuple[int, ...]
    samples: tuple[tuple[float, ...], ...] | None

    def frame(self, image: mmap.mmap, slot: int) -> bytes:
        return image[self.offsets[slot] : self.offsets[slot + 1]]


@dataclass(frozen=True)
class Track:
    plates: Pack
    bare: Pack | None


def check_offsets(offsets, count, file_size, *, sparse=False):
    """Validate the whole index before any offset can touch image data."""
    if (
        not isinstance(offsets, (list, tuple))
        or len(offsets) != count + 1
        or any(type(value) is not int for value in offsets)
        or offsets[0] != 0
        or offsets[-1] != file_size
        or file_size <= 0
    ):
        raise ValueError("invalid frame index")
    minimum = 0 if sparse else 1
    if any(not minimum <= b - a <= MAX_FRAME_BYTES for a, b in zip(offsets, offsets[1:])):
        raise ValueError("invalid frame offset or length")
    return tuple(offsets)


def read_samples(samples):
    if not isinstance(samples, list) or len(samples) != SLOT_COUNT:
        raise ValueError("invalid sample count")
    rows = []
    for input_row in samples:
        if not isinstance(input_row, list) or len(input_row) != len(SAMPLE_BOUNDS):
            raise ValueError("invalid sample fields")
        if any(type(value) not in (str, float, int) for value in input_row):
            raise ValueError("invalid sample number")
        row = tuple(float(value) for value in input_row)
        if any(
            not math.isfinite(value) or not low <= value <= high
            for value, (low, high) in zip(row, SAMPLE_BOUNDS)
        ):
            raise ValueError("sample outside the reviewed motion bounds")
        rows.append(row)
    return tuple(rows)


def read_pack(directory: Path, stem: str, *, sparse=False) -> Pack:
    index = directory / f"{stem}.json"
    frames = directory / f"{stem}.jpgpack"
    try:
        if index.stat().st_size > 128 * 1024:
            raise ValueError("frame index too large")
        metadata = json.loads(index.read_bytes())
        if not isinstance(metadata, dict):
            raise ValueError("invalid frame metadata")
        offsets = check_offsets(
            metadata.get("offsets"), SLOT_COUNT, frames.stat().st_size, sparse=sparse
        )
        samples = (
            None if sparse and "samples" not in metadata else read_samples(metadata.get("samples"))
        )
        return Pack(frames, offsets, samples)
    except (OSError, ValueError) as exc:
        raise ValueError(f"{stem}: {exc}") from exc


def read_switch_tracks(directory: Path | None):
    if directory is None:
        return {}
    tracks = {}
    for phase, endpoints in SWITCH_ENDPOINTS.items():
        stems = {device: f"{phase}-{device}" for device in DEVICES}
        if not all(
            (directory / f"{stem}{extension}").is_file()
            for stem in stems.values()
            for extension in (".json", ".jpgpack")
        ):
            continue
        by_device = {device: read_pack(directory, stem) for device, stem in stems.items()}
        samples = by_device["desktop"].samples
        if samples != by_device["phone"].samples:
            raise ValueError(f"{phase}: layouts have different switch samples")
        if (samples[0][:4], samples[-1][:4]) != endpoints or samples[-1][4:] != (-1, -1):
            raise ValueError(f"{phase}: switch samples have unreviewed endpoints")
        tracks[phase] = by_device
    return tracks


def load_tracks(base: Path, startup: Path, bare: Path, replacement: Path | None):
    switches = read_switch_tracks(replacement)
    devices = {}
    for device in DEVICES:
        tracks = {}
        for phase in PHASES:
            stem = f"{phase}-{device}"
            original = read_pack(base, stem)
            if phase in STARTUP_PHASES:
                original_startup = read_pack(startup, stem)
                if original_startup.samples != original.samples:
                    raise ValueError(f"{stem}: Study 48 samples differ from the reference")
                original = read_pack(replacement, stem) if replacement else original_startup
                if original.samples != original_startup.samples:
                    raise ValueError(f"{stem}: replacement samples differ from Study 48")
            overlay = read_pack(bare, stem + "-bare", sparse=True) if phase in BARE_PHASES else None
            if overlay:
                if overlay.samples is not None and overlay.samples != original.samples:
                    raise ValueError(f"{stem}: bare samples differ from the reference")
                if phase in STARTUP_PHASES and not (
                    overlay.offsets[-2] == 0 and overlay.offsets[-1] > 0
                ):
                    raise ValueError(f"{stem}: expected only the published bare endpoint")
            tracks[phase] = Track(original, overlay)
        tracks.update(
            (phase, Track(by_device[device], None)) for phase, by_device in switches.items()
        )
        devices[device] = tracks
    return devices


@contextmanager
def mapped(path):
    with path.open("rb") as source, mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as image:
        yield image


def jpeg_dimensions(frame: bytes) -> tuple[int, int]:
    if not frame.startswith(b"\xff\xd8") or not frame.endswith(b"\xff\xd9"):
        raise ValueError("expected one complete JPEG plate")
    offset = 2
    while offset < len(frame) - 2 and frame[offset] == 0xFF:
        while offset < len(frame) and frame[offset] == 0xFF:
            offset += 1
        if offset + 3 > len(frame):
            break
        marker = frame[offset]
        if marker in (0xDA, 0xD9):
            break
        length = int.from_bytes(frame[offset + 1 : offset + 3], "big")
        if length < 2 or offset + 1 + length > len(frame):
            break
        if marker in (0xC0, 0xC1, 0xC2) and length >= 8:
            header = frame[offset + 3 : offset + 1 + length]
            if header[0] != 8 or header[5] != 3:
                break
            height = int.from_bytes(header[1:3], "big")
            width = int.from_bytes(header[3:5], "big")
            return width, height
        offset += 1 + length
    raise ValueError("missing supported JPEG dimensions")


def corners_for(screen_corners, dimensions, phase, slot, sample):
    if (
        sample[3] <= 0
        or (phase in STARTUP_PHASES | {"cinema-switch"} and slot < SLOT_COUNT - 1)
        or (phase == "desk-switch" and sample[5] != -1)
    ):
        return None
    yaw, shift = sample[:2]
    corners = screen_corners(*dimensions, yaw, shift, False)
    if corners is None:
        return None
    points = [float(value) + 0.5 for point in corners for value in point]
    if len(points) != 8 or any(not math.isfinite(value) or abs(value) > 10000 for value in points):
        raise ValueError("invalid projected projector corners")
    return [round(value, 2) for value in points]


def add_frame(db, frame, dimensions, seen, version):
    if len(frame) > MAX_JPEG_BYTES:
        raise ValueError("JPEG would exceed the six-frame endpoint limit")
    digest = hashlib.sha256(frame).digest()
    previous = seen.get(digest)
    if previous:
        if db.execute("SELECT data FROM frames WHERE id=?", (previous[0],)).fetchone()[0] != frame:
            raise ValueError("different frame bytes share a content digest")
        return previous[0]
    if jpeg_dimensions(frame) != dimensions:
        raise ValueError("JPEG dimensions differ from the reviewed layout")
    identifier = len(seen) + 1
    if identifier > 20000:
        raise ValueError("too many unique room frames")
    db.execute("INSERT INTO frames (id, data) VALUES (?, ?)", (identifier, frame))
    seen[digest] = (identifier, len(frame))
    version.update(digest)
    return identifier


def build_tracks(db, tracks, seen, version, screen_corners):
    catalog = {}
    totals = {}
    for device, dimensions in DEVICES.items():
        entries = {}
        screens = {}
        totals[device] = {}
        for phase, track in tracks[device].items():
            entries[phase], screens[phase], totals[device][phase] = [], [], 0
            with mapped(track.plates.path) as image, mapped_or_empty(track.bare) as overlay:
                for slot, sample in enumerate(track.plates.samples):
                    try:
                        frame = track.bare.frame(overlay, slot) if track.bare else b""
                        frame = frame or track.plates.frame(image, slot)
                        identifier = add_frame(db, frame, dimensions, seen, version)
                        entries[phase].append(identifier)
                        screens[phase].append(
                            corners_for(screen_corners, dimensions, phase, slot, sample)
                        )
                        totals[device][phase] += len(frame)
                    except ValueError as exc:
                        raise ValueError(f"{phase}-{device} slot {slot}: {exc}") from exc
        catalog[device] = {
            "tracks": entries,
            "stills": {name: entries[phase][-1] for name, phase in STILL_PHASES.items()},
            "screens": {
                "tracks": screens,
                "stills": {name: screens[phase][-1] for name, phase in STILL_PHASES.items()},
            },
        }
    return catalog, totals


@contextmanager
def mapped_or_empty(pack):
    if pack is None:
        yield None
    else:
        with mapped(pack.path) as image:
            yield image


def fire_offsets(image):
    size = 4 * (FIRE_SLOT_COUNT + 1)
    if len(image) <= size:
        raise ValueError("incomplete fire pack")
    return check_offsets(struct.unpack_from("<121I", image), FIRE_SLOT_COUNT, len(image) - size)


def block_packet(frames):
    offsets = [0]
    for frame in frames:
        offsets.append(offsets[-1] + len(frame))
    return struct.pack(f"<{len(offsets)}I", *offsets) + b"".join(frames)


def build_fire(db, webp_path, png_path, version):
    import cv2
    import numpy as np

    size = 4 * (FIRE_SLOT_COUNT + 1)
    total = {"webp": 0, "png": 0}
    with mapped(webp_path) as webp, mapped(png_path) as png:
        inputs = {"webp": (webp, fire_offsets(webp)), "png": (png, fire_offsets(png))}
        for block in range(FIRE_SLOT_COUNT // FIRE_BLOCK_SIZE):
            frames = {"webp": [], "png": []}
            for slot in range(block * FIRE_BLOCK_SIZE, (block + 1) * FIRE_BLOCK_SIZE):
                for codec, (source, offsets) in inputs.items():
                    frames[codec].append(source[size + offsets[slot] : size + offsets[slot + 1]])
                compressed, lossless = frames["webp"][-1], frames["png"][-1]
                if not (
                    compressed.startswith(b"RIFF")
                    and compressed[8:16] == b"WEBPVP8L"
                    and lossless.startswith(b"\x89PNG\r\n\x1a\n")
                ):
                    raise ValueError(f"invalid fire encoding at slot {slot}")
                first, second = (
                    cv2.imdecode(np.frombuffer(frame, np.uint8), cv2.IMREAD_UNCHANGED)
                    for frame in (compressed, lossless)
                )
                if (
                    first is None
                    or second is None
                    or first.shape != FIRE_DIMENSIONS
                    or first.shape != second.shape
                    or first.dtype != np.uint8
                    or first.dtype != second.dtype
                    or not np.array_equal(first[:, :, 3], second[:, :, 3])
                    or not np.array_equal(first[first[:, :, 3] > 0], second[second[:, :, 3] > 0])
                ):
                    raise ValueError(f"fire codecs differ in visible pixels at slot {slot}")
            for codec, items in frames.items():
                packet = block_packet(items)
                if len(packet) > MAX_PACKET_BYTES:
                    raise ValueError(f"fire block exceeds the endpoint limit: {codec}/{block}")
                db.execute(
                    "INSERT INTO fire (codec, block, data) VALUES (?, ?, ?)", (codec, block, packet)
                )
                version.update(hashlib.sha256(packet).digest())
                total[codec] += len(packet)
    return total


def safe_output(path, inputs):
    if not path.is_absolute() or path.suffix.lower() != ".sqlite3":
        raise ValueError("output must be an absolute private .sqlite3 filename")
    repo = Path(__file__).resolve().parents[1]
    parent = path.parent.resolve(strict=True)
    if parent.is_relative_to(repo) or any(parent.is_relative_to(root) for root in inputs):
        raise ValueError("output must be separate from the repository and source packs")
    return parent / path.name


def load_projector(renderer):
    # This is an explicitly chosen, trusted offline authoring script.
    original = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        screen_corners = runpy.run_path(str(renderer)).get("screen_corners")
    finally:
        sys.dont_write_bytecode = original
    if not callable(screen_corners):
        raise ValueError("the private renderer must define screen_corners")
    return screen_corners


def prepare(base, startup, bare, webp, png, renderer, output, *, replacement=None):
    base, startup, bare = (path.resolve(strict=True) for path in (base, startup, bare))
    replacement = replacement.resolve(strict=True) if replacement else None
    webp, png, renderer = (path.resolve(strict=True) for path in (webp, png, renderer))
    sources = [base, startup, bare]
    if replacement:
        sources.append(replacement)
    output = safe_output(output, sources)
    tracks = load_tracks(base, startup, bare, replacement)
    screen_corners = load_projector(renderer)
    seen = {}
    version = hashlib.sha256(b"homehub-apartment-motion-v1\0")
    # Exclusive creation prevents any overwrite. A failed build leaves an incomplete
    # artifact without metadata rather than publishing the version as ready.
    with output.open("xb"):
        pass
    with closing(sqlite3.connect(output)) as db, db:
        db.execute("CREATE TABLE metadata (version TEXT NOT NULL, catalog TEXT NOT NULL)")
        db.execute("CREATE TABLE frames (id INTEGER PRIMARY KEY, data BLOB NOT NULL)")
        db.execute(
            "CREATE TABLE fire (codec TEXT NOT NULL, block INTEGER NOT NULL, "
            "data BLOB NOT NULL, PRIMARY KEY(codec, block))"
        )
        catalog, totals = build_tracks(db, tracks, seen, version, screen_corners)
        contents = json.dumps(catalog, sort_keys=True, separators=(",", ":"), allow_nan=False)
        encoded = contents.encode("utf-8")
        if len(encoded) >= MAX_CATALOG_BYTES:
            raise ValueError("room catalog exceeds the private endpoint limit")
        version.update(hashlib.sha256(encoded).digest())
        fire_bytes = build_fire(db, webp, png, version)
        identifier = version.hexdigest()
        db.execute("INSERT INTO metadata (version, catalog) VALUES (?, ?)", (identifier, contents))
    sizes = dict(seen.values())
    layout_stats = {}
    for device, stat in totals.items():
        ids = {item for phase in SESSION_PHASES for item in catalog[device]["tracks"][phase]}
        repeated = sum(
            sizes[item] for phase in SESSION_PHASES[:2] for item in catalog[device]["tracks"][phase]
        )
        cold = sum(sizes[item] for item in ids)
        layout_stats[device] = {
            "three_moves_original_bytes": sum(stat[phase] for phase in SESSION_PHASES),
            "three_moves_deduplicated_bytes": cold,
            "three_moves_and_webp_fire_bytes": cold + fire_bytes["webp"],
            "repeat_desk_cinema_original_bytes": repeated,
            "repeat_desk_cinema_bytes_if_retained": 0,
        }
    return {
        "version": identifier,
        "frames": len(seen),
        "catalog_bytes": len(encoded),
        "package_bytes": output.stat().st_size,
        "fire_packet_bytes": fire_bytes,
        "session_payloads": layout_stats,
        "switch_tracks": [phase for phase in SWITCH_ENDPOINTS if phase in tracks["desktop"]],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True, help="reviewed base frame-packs")
    parser.add_argument("--startup", type=Path, required=True, help="reviewed Study 48 frame-packs")
    parser.add_argument("--bare", type=Path, required=True, help="reviewed bare frame-packs")
    parser.add_argument(
        "--replacement-startup", type=Path, help="compatible reviewed startup packs"
    )
    parser.add_argument("--webp", type=Path, required=True, help="lossless WebP fire pack")
    parser.add_argument("--png", type=Path, required=True, help="PNG fire pack")
    parser.add_argument("--renderer", type=Path, required=True, help="trusted offline renderer")
    parser.add_argument(
        "--output", type=Path, required=True, help="new private absolute .sqlite3 file"
    )
    args = parser.parse_args()
    try:
        result = prepare(
            args.base,
            args.startup,
            args.bare,
            args.webp,
            args.png,
            args.renderer,
            args.output,
            replacement=args.replacement_startup,
        )
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        parser.exit(1, f"Could not build the private motion package: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
