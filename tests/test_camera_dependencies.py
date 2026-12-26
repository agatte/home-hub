"""Check deployment profiles even in lean CI without MediaPipe."""

from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


def test_camera_providers():
    root = Path(__file__).resolve().parents[1]

    def providers(platform, version, *files):
        # Evaluate the x64 target even when the test host uses the other OS.
        windows = platform == "win32"
        target = {
            "sys_platform": platform,
            "python_version": version.rsplit(".", 1)[0],
            "python_full_version": version,
            "implementation_version": version,
            "os_name": "nt" if windows else "posix",
            "platform_system": "Windows" if windows else "Linux",
            "platform_machine": "AMD64" if windows else "x86_64",
        }
        result = []
        for name in files:
            for line in (root / name).read_text(encoding="utf-8").splitlines():
                spec = line.partition("#")[0].strip()
                if not spec:
                    continue
                req = Requirement(spec)
                package = canonicalize_name(req.name)
                if package in {"mediapipe", "openvino"} or package.startswith("opencv-"):
                    if not req.marker or req.marker.evaluate(target):
                        result.append((package, str(req.specifier)))
        return sorted(result)

    media = ("mediapipe", "==0.10.33")
    headless = ("opencv-python-headless", "==4.13.0.92")
    # Representative staging and development interpreters, not runtime pins.
    full = [media, ("opencv-contrib-python", "==4.13.0.92")]
    assert providers("win32", "3.13.15", "requirements.txt", "requirements-desktop.txt") == full
    assert providers("win32", "3.13.15", "requirements-test.txt") == [headless]
    for version in ("3.12.3", "3.13.15"):
        assert providers("linux", version, "requirements.txt") == full
        assert providers("linux", version, "requirements.txt", "requirements-camera-shadow.txt") == [
            *full,
            ("openvino", "==2026.3.0"),
        ]
        assert providers("linux", version, "requirements-test.txt") == [headless]
