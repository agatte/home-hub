"""Verify the accepted local input and reproduce its two display-order posters."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

from media import decode as decode_track

import cv2
import numpy as np
from PIL import Image, __version__ as pillow_version

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / "hero-to-lounge-calibrated-animation"
BLEND = (ROOT.parent / "cinematic-material-reference-calibration"
         / "cinematic-material-reference-calibration.blend")
MP4_HASH = "59bb74b7c5676e447efa2e3b63ddc947ce5271c4a522864da196be4821e0c69d"
BLEND_HASH = "7feb719a7f32518521e50fdda20d7aeedf66027d7f68524a52fd2e352a1a0340"
FPS = 18
COUNT = 96
SIZE = (1280, 960)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def decode(path):
    frames, _ = decode_track(path, COUNT)
    return frames


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", help="Create missing outputs")
    options = parser.parse_args()

    source = SOURCE / "calibrated.mp4"
    seal = dict(line.split()[::-1] for line in
                (SOURCE / "SHA256SUMS.txt").read_text(encoding="utf-8-sig").splitlines()
                if line.endswith("  calibrated.mp4"))
    assert seal == {"calibrated.mp4": MP4_HASH}
    assert digest(source) == MP4_HASH
    inputs = json.loads((ROOT / "inputs-before.json").read_text(encoding="utf8"))
    assert inputs["pins"][BLEND.name] == BLEND_HASH == digest(BLEND)
    media = ROOT / "media"
    video = media / "calibrated.mp4"
    frames = decode(video)
    verification = json.loads((ROOT / "video-full.json").read_text(encoding="utf8"))["calibrated"]
    assert digest(video) == verification["sha256"]
    assert [sha256(frame).hexdigest() for frame in frames] == [
        row["rgb_sha256"] for row in verification["association"]]
    manifest = {
        "decoder": {"backend": "OpenCV FFmpeg", "opencv": cv2.__version__,
                    "numpy": np.__version__, "pillow": pillow_version},
        "source": {"path": str(source), "sha256": MP4_HASH,
                   "prior_seal": str(SOURCE / "SHA256SUMS.txt")},
        "reference_scene": {"path": str(BLEND), "sha256": BLEND_HASH},
        "video": {**{key: value for key, value in verification.items()
                     if key not in {"association", "adjacent_mad", "pts_ms"}},
                  "path": "media/calibrated.mp4"},
        "posters": {},
    }
    for name, index in (("overview", 0), ("lounge", COUNT - 1)):
        path = media / f"{name}.png"
        png = BytesIO()
        Image.fromarray(frames[index]).save(png, format="PNG", compress_level=9)
        expected = png.getvalue()
        if options.prepare and not path.exists():
            with path.open("xb") as output:
                output.write(expected)
        assert path.read_bytes() == expected, path
        with Image.open(path) as image:
            assert image.mode == "RGB" and np.array_equal(np.asarray(image), frames[index])
        manifest["posters"][name] = {
            "path": f"media/{path.name}", "display_frame_one_based": index + 1,
            "pts_seconds": index / FPS, "bytes": len(expected),
            "sha256": sha256(expected).hexdigest(),
            "rgb_sha256": sha256(frames[index]).hexdigest(),
        }
    expected_manifest = json.dumps(manifest, indent=2) + "\n"
    path = ROOT / "manifest.json"
    if options.prepare and not path.exists():
        with path.open("x", encoding="utf-8", newline="\n") as output:
            output.write(expected_manifest)
    recorded = json.loads(path.read_text(encoding='utf-8'))
    previous_root = Path(r'C:\Work\home-hub-project\apartment-canvas')
    for section, field in (('source', 'path'), ('source', 'prior_seal'),
                           ('reference_scene', 'path')):
        expected_path = Path(manifest[section][field])
        previous_path = previous_root / expected_path.relative_to(ROOT.parent)
        if Path(recorded[section][field]) == previous_path:
            recorded[section][field] = str(expected_path)
    assert recorded == manifest
    print(expected_manifest, end="")


if __name__ == "__main__":
    main()
