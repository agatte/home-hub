"""Read the desktop inbox locally. Only sanitized stay summaries go to the owner listener."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import ssl
from contextlib import closing
from pathlib import Path
from threading import Event

import httpx

from backend.services.pc_agent.desk_monitor import ORIGIN

# Opt-in folder on the same local volume as the desktop installation.
INBOX = Path(
    os.environ.get("NIGHT_MAIL_INBOX") or Path(Path(__file__).resolve().anchor) / "Itineraries"
)
SYNC = "/api/night-mail/sync"
POLL_SECONDS = 30
logger = logging.getLogger("home_hub.pc_agent.night_mail")


def enabled(server_url: str) -> bool:
    # A dev supervisor, an arbitrary URL or a tunnel must never receive this feed.
    if server_url.rstrip("/") not in {"http://192.168.86.210:8000", ORIGIN}:
        return False
    if (
        not INBOX.is_absolute()
        or INBOX.drive.startswith("\\")
        or not (INBOX / "NightMail.json").is_file()
    ):
        return False
    if not os.environ.get("HOME_HUB_API_KEY"):
        logger.warning("Night Mail sync disabled. Desktop Home Hub API key unavailable.")
        return False
    return True


def _read_json(path: Path, limit: int):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a local file")
    with path.open("rb") as src:
        raw = src.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("File too large")
    return json.loads(raw)


def _initial_book(folder: Path) -> dict | None:
    """Optional one-time handoff from a desktop edition with no receiver media."""
    from backend.services.night_mail.library import digest, validate

    config = folder / "NightMail.json"
    if not config.exists() or (folder / "NightMail.seeded").exists():
        return None
    settings = _read_json(config, 4096)
    if not isinstance(settings, dict) or set(settings) != {"game"}:
        raise ValueError("Invalid game location")
    if not settings["game"]:
        return None
    game = Path(settings["game"])
    if (
        not game.is_absolute()
        or game.drive.startswith("\\")
        or game.is_symlink()
        or game.is_junction()
    ):
        raise ValueError("Use a local game directory")
    db = game / "Night Mail.sqlite3"
    if db.is_symlink() or not db.is_file():
        raise ValueError("Missing game book")
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        if conn.execute("select 1 from mail limit 1").fetchone():
            return None  # Capture IDs are local to each installation.
        raw, check = conn.execute("select doc,sha from saves order by rev desc limit 1").fetchone()
    if len(raw) > 1_000_000 or check != digest(raw):
        raise ValueError("Unreadable book")
    doc = validate(json.loads(raw))
    if doc["links"] or doc["marks"]:
        return None  # Capture IDs are local to each installation.
    notes = _read_json(game / "first-letters.json", 250_000)
    if not isinstance(notes, dict) or any(
        not isinstance(row, dict) or set(row) - {"at", "words", "correctedZ"}
        for row in notes.values()
    ):
        raise ValueError("Unreadable first letters")
    return {"doc": doc, "notes": notes}


def _snapshot(folder: Path) -> list:
    result = []
    if folder.is_symlink() or folder.is_junction():
        raise ValueError("Use a local inbox")
    for pdf in folder.iterdir():
        if pdf.suffix.lower() == ".pdf" and not pdf.is_symlink() and pdf.is_file():
            stat = pdf.stat()
            result.append((pdf.name, stat.st_size, stat.st_mtime_ns, stat.st_ino))
    return sorted(result)


class Sync:
    """Delivery is acknowledged only after the server has durably accepted the scan."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.signature = None
        self.last_sent = None
        self.pending = None

    def tick(self, client: httpx.Client) -> None:
        from backend.services.pc_agent.night_mail_itinerary import _UNREADABLE, scan

        signature = _snapshot(self.folder)
        if signature != self.signature:
            report = scan(self.folder)
            if signature != _snapshot(self.folder):
                return  # A PDF was still being copied. Re-read on the next pass.
            self.pending = report if report != self.last_sent else None
            self.signature = None if _UNREADABLE in report["warnings"] else signature
        if self.pending is None:
            return

        payload = {"scan": self.pending}
        if self.last_sent is None:
            seed = _initial_book(self.folder)
            if seed is not None:
                payload["seed"] = seed
        response = client.post(SYNC, json=payload)
        response.raise_for_status()
        if response.json().get("ok") is not True:
            raise ValueError("No sync acknowledgement")
        self.last_sent = self.pending
        self.pending = None
        if "seed" in payload:
            # Only an empty receipt, so restarting won't resend private notes.
            (self.folder / "NightMail.seeded").touch(exist_ok=False)
        logger.info("Night Mail sync completed")


def run_agent(stop_event: Event) -> None:
    # Never follow redirects or use the inherited HTTP proxy for this private request.
    sync = Sync(INBOX)
    warned = False
    with httpx.Client(
        base_url=ORIGIN,
        headers={"X-Night-Mail": "desktop-1", "X-API-Key": os.environ["HOME_HUB_API_KEY"]},
        verify=ssl.create_default_context(),
        trust_env=False,
        follow_redirects=False,
        timeout=8,
    ) as client:
        while not stop_event.is_set():
            try:
                sync.tick(client)
                warned = False
            except Exception:
                # Input paths, PDF text, dates, credentials and server errors stay out of logs.
                if not warned:
                    logger.warning(
                        "Night Mail sync pending. Check inbox, reader and direct HTTPS access."
                    )
                warned = True
            stop_event.wait(POLL_SECONDS)
