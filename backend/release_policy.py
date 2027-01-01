"""Routine-only release boundary. Apply to all changed paths, with renames disabled."""
import re

# Explicitly reviewed, computation-only modules. Broader changes need owner review.
_MODULES = {
    "backend/services/weather_class.py", "backend/services/music_queue_identity.py",
    "backend/services/hue_ack_summary.py", "backend/services/music_semantics.py",
}


def eligible(paths: list[str]) -> bool:
    if not paths or len(paths) > 150:
        return False
    runtime = False
    for path in paths:
        if (not isinstance(path, str) or not re.fullmatch(r"[A-Za-z0-9_@./+\[\]()-]{1,220}", path)
                or any(not part or part.startswith(".") for part in path.split("/"))):
            return False
        if path in _MODULES:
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
    return runtime
