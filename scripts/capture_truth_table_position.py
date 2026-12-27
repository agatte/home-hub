"""Capture the annotated Latitude frame and presence state for one position.

Desktop snapshots are disabled. Camera status still reports presence from
enabled sources. Results go under data/diagnostics/truthtable/<label>/.

Usage:
    python scripts/capture_truth_table_position.py <label>

Example:
    python scripts/capture_truth_table_position.py 02_bed_chair_out
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx


BASE = os.environ.get("HOME_HUB_URL", "http://192.168.86.210:8000")
API_KEY = os.environ.get("HOME_HUB_API_KEY", "")
HEADERS = {"X-API-Key": API_KEY} if API_KEY else {}


def _get(path: str, **kwargs) -> httpx.Response:
    return httpx.get(f"{BASE}{path}", headers=HEADERS, timeout=8, **kwargs)


def main(label: str) -> int:
    out_dir = Path("data/diagnostics/truthtable") / label
    out_dir.mkdir(parents=True, exist_ok=True)
    capture_ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    print(f"[{label}] capturing at {capture_ts}")

    print("  Desktop snapshots are disabled. Capturing Latitude and presence only.")
    r = _get("/api/camera/snapshot?annotate=true")
    have_image = r.status_code == 200 and r.headers.get("content-type", "").startswith("image/")
    if have_image:
        (out_dir / f"latitude_{capture_ts}.jpg").write_bytes(r.content)
        print(f"  Latitude snapshot: {len(r.content)} bytes")
    else:
        print(f"  Latitude snapshot FAILED: {r.status_code} {r.text[:150]}")

    r = _get("/api/camera/status")
    if r.status_code == 200:
        status = r.json()
        (out_dir / f"camera_status_{capture_ts}.json").write_text(
            json.dumps(status, indent=2)
        )
        sources = (status.get("presence") or {}).get("sources", {})
        for src, info in sources.items():
            print(
                f"  {src}: face_present={info.get('face_present')} "
                f"face_conf={info.get('face_confidence')} "
                f"zone={info.get('zone')} posture={info.get('posture')} "
                f"detection_source={info.get('detection_source')} "
                f"age_s={info.get('age_s')}"
            )
    else:
        print(f"  Camera status failed: {r.status_code}")
        return 1

    if not have_image:
        return 1
    print(f"[{label}] done -> {out_dir}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python scripts/capture_truth_table_position.py <label>", file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
