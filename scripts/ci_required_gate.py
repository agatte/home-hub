"""Validate the GitHub Actions event and direct job results for Required CI."""

import json
import os
import sys


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def _reject_constant(_value: str) -> None:
    raise ValueError("invalid JSON constant")


def _checked_job(needs: dict, name: str, *, may_skip: bool = False) -> dict:
    job = needs.get(name)
    if not isinstance(job, dict):
        raise ValueError(f"{name} job metadata is missing or invalid")

    result = job.get("result")
    if result not in ("success", "failure", "cancelled", "skipped"):
        raise ValueError(f"{name} result is missing or invalid")
    allowed = ("success", "skipped") if may_skip else ("success",)
    if result not in allowed:
        raise ValueError(f"{name} returned {result}, expected {' or '.join(allowed)}")
    return job


def validate(event: str | None, needs_json: str | None) -> None:
    """Raise ValueError if the event, scope, or suite results cannot pass."""
    if event not in ("pull_request", "push", "workflow_dispatch"):
        raise ValueError("CI event is missing or unsupported")
    if not needs_json:
        raise ValueError("needs metadata is missing")
    try:
        needs = json.loads(needs_json, object_pairs_hook=_unique_object,
                           parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise ValueError("needs metadata is malformed JSON") from None
    if not isinstance(needs, dict):
        raise ValueError("needs metadata must be a JSON object")
    if needs.keys() - {"scope", "lint", "test", "frontend"}:
        raise ValueError("needs metadata contains unexpected jobs")

    outputs = _checked_job(needs, "scope").get("outputs")
    if not isinstance(outputs, dict):
        raise ValueError("scope outputs are missing or invalid")
    backend, frontend = outputs.get("backend"), outputs.get("frontend")
    for name, value in (("backend", backend), ("frontend", frontend)):
        if value not in ("true", "false"):
            raise ValueError(f"scope output {name} must be exactly true or false")
    if event != "pull_request" and (backend, frontend) != ("true", "true"):
        raise ValueError(f"{event} requires full CI scope")
    if (backend, frontend) == ("true", "false"):
        raise ValueError("backend scope requires frontend scope")

    for name, selected in (("lint", backend), ("test", backend), ("frontend", frontend)):
        _checked_job(needs, name, may_skip=selected == "false")


def main() -> int:
    try:
        validate(os.environ.get("CI_EVENT_NAME"), os.environ.get("CI_NEEDS_JSON"))
    except ValueError as error:
        print(f"Required CI failed. {error}.", file=sys.stderr)
        return 1
    print("Required CI passed. CI scope and job results are valid.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
