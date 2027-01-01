"""Routine-only release boundary. Apply to all changed paths, with renames disabled."""
import re

# Only named feature modules. Review actual effects and existing preferences
# before signing. APIs, startup, shared automation and host code stay excluded.
_MODULES = {
    "backend/services/weather_class.py", "backend/services/music_queue_identity.py",
    "backend/services/hue_ack_summary.py", "backend/services/music_semantics.py",
    "backend/services/camera_reporting.py", "backend/services/camera_constants.py",
    "backend/services/camera_exposure.py", "backend/services/couch_brightness.py",
    "backend/services/lite_brightness.py", "backend/services/light_state_calculator.py",
    "backend/services/lighting_transition_boundary.py", "backend/services/sonos_service.py",
    "backend/services/game_music_sonos.py", "backend/services/game_music_rotation.py",
    "backend/services/gameday_commentary.py", "backend/services/gameday_viewer_sync.py",
}


def _night_mail(path: str) -> bool:
    # Allow new game chapters without enrolling the packer, private editions,
    # service workers or generated libraries. Review effects before signing.
    prefix = "frontend-svelte/static/night-mail/"
    if not path.startswith(prefix):
        return False
    parts = path[len(prefix):].split("/")
    if not all(re.fullmatch(r"[a-zA-Z0-9_-]+", part) for part in parts[:-1]):
        return False
    if any(part.lower() in {"vendor", "private", "generated", "node_modules"} for part in parts):
        return False
    name = parts[-1]
    if name == "index.html":
        return True
    if name.lower().startswith(("owner-", "service-worker", "serviceworker", "sw.", "worker.")):
        return False
    return bool(re.fullmatch(r"[a-zA-Z0-9_-]+\.(js|css)", name))


def eligible(paths: list[str], *, allow_companion_only=False) -> bool:
    """Baseline path check only. The worker also checks the committed changes."""
    if not paths or len(paths) > 150:
        return False
    runtime = False
    for path in paths:
        if (not isinstance(path, str) or not re.fullmatch(r"[A-Za-z0-9_@./+\[\]()-]{1,220}", path)
                or any(not part or part.startswith(".") for part in path.split("/"))):
            return False
        if path == "backend/services/night_mail/README.md":
            continue
        if path in _MODULES or _night_mail(path):
            runtime = True
        elif path.startswith("frontend-svelte/src/"):
            if (not path.endswith((".js", ".svelte", ".ts", ".css", ".html", ".json"))
                    or re.search(r"(?:^|/)(?:hooks|service-worker|\+server)[./]|\.server\.", path)
                    or "/server/" in path):
                return False
            runtime = True
        elif path.startswith("frontend-svelte/static/"):
            if not path.endswith((".png", ".webp", ".jpg", ".ico", ".woff2")):
                return False
            runtime = True
        elif not ((path.startswith("docs/") and path.endswith(".md")) or path in ("README.md", "AGENTS.md")
                  or path.startswith(("tests/", "frontend-svelte/tests/"))):
            return False
    return runtime or allow_companion_only
