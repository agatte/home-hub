"""Check deployment profiles even in lean CI without MediaPipe."""

from pathlib import Path

from packaging.requirements import Requirement


def test_camera_providers():
    root = Path(__file__).resolve().parents[1]

    def providers(platform, *files):
        result = []
        for name in files:
            for line in (root / name).read_text(encoding="utf-8").splitlines():
                if line.lower().startswith(("opencv-", "mediapipe")):
                    req = Requirement(line.partition("#")[0])
                    if not req.marker or req.marker.evaluate({"sys_platform": platform}):
                        result.append((req.name, str(req.specifier)))
        return sorted(result)

    media = ("mediapipe", "==0.10.33")
    headless = ("opencv-python-headless", "==4.13.0.92")
    assert providers("win32", "requirements.txt", "requirements-desktop.txt") == [
        media,
        ("opencv-contrib-python", "==4.13.0.92"),
    ]
    assert providers("linux", "requirements.txt") == [
        media,
        ("opencv-contrib-python", "==4.13.0.92"),
    ]
    for platform in ("win32", "linux"):
        assert providers(platform, "requirements-test.txt") == [headless]
