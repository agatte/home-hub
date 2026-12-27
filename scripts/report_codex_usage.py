"""Read-only, aggregate Codex task usage from the HomeHub Sandbox registry.

Reads task.json, state.json, turn boundaries, usage and an optional saved report.
Never reads prompt files, model responses, commands, credentials or a Codex config.
Token counts are CLI telemetry, NOT account billing or rate-limit balances.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re

DEFAULT_REGISTRY = Path(r"C:\Work\PC-Performance-Audit\.rdc-sandbox-state\codex-runs")
TASK_ID = re.compile(r"[0-9a-f]{32}\Z")
MODEL_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}\Z")
REQUESTED_EFFORTS = ("low", "medium", "high", "xhigh", "max")
TOKEN_FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens")
MAX_METADATA_BYTES = 128 * 1024
MAX_EVENT_LINE = 2 * 1024 * 1024


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("missing UTC timestamp")
    date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if date.tzinfo is None:
        raise ValueError("timezone required")
    return date.astimezone(timezone.utc)


def _metadata(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_METADATA_BYTES:
        raise ValueError("invalid metadata file")
    result = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(result, dict):
        raise ValueError("metadata must be an object")
    return result


def _usage_logs(task_folder: Path, attempts: object = None) -> tuple[dict[str, int], int, bool]:
    totals = dict.fromkeys(TOKEN_FIELDS, 0)
    turns = 0
    partial = False
    seen = set()
    for attempt in task_folder.glob("attempt-*"):
        if attempt.is_symlink():
            partial = True
            continue
        if not attempt.is_dir():
            continue
        seen.add(attempt.name)
        events = attempt / "events.jsonl"
        if events.is_symlink() or not events.is_file():
            partial = True
            continue
        pending = False
        before = turns
        with events.open(encoding="utf-8-sig", errors="replace") as handle:
            while line := handle.readline(MAX_EVENT_LINE + 1):
                if len(line) > MAX_EVENT_LINE:
                    partial = True
                    # Drain the rest of this record without buffering it or
                    # treating a JSON-looking suffix as another event.
                    while line and not line.endswith("\n"):
                        line = handle.readline(64 * 1024)
                    continue
                # Skip unrelated payloads. JSON can also spell the type with
                # Unicode escapes, so keep those on the normal decoding path.
                if (
                    "turn.started" not in line and "turn.completed" not in line
                    and "\\u" not in line and line.endswith("\n")
                ):
                    continue
                try:
                    event = json.loads(line)
                except (ValueError, RecursionError):
                    partial = True
                    continue
                if not isinstance(event, dict):
                    continue
                if event.get("type") == "turn.started":
                    partial |= pending
                    pending = True
                if event.get("type") != "turn.completed":
                    continue
                pending = False
                usage = event.get("usage")
                if not isinstance(usage, dict):
                    partial = True
                    continue
                fields = [usage.get(name) for name in TOKEN_FIELDS]
                if (
                    any(type(value) is not int or value < 0 for value in fields)
                    or fields[1] > fields[0]
                ):
                    partial = True
                    continue
                turns += 1
                for name, value in zip(TOKEN_FIELDS, fields):
                    totals[name] += value
        if pending or turns == before:
            partial = True
    # The launcher records the retry before creating its directory. Older
    # state files may omit the count. Bound the check by the disk scan.
    if attempts is not None and (type(attempts) is not int or attempts != len(seen)):
        partial = True
    if any(f"attempt-{n:03d}" not in seen for n in range(1, len(seen) + 1)):
        partial = True
    return totals, turns, partial


def _aggregate_version(report: dict) -> str:
    # Only published counters participate. Sliding endpoints and previous
    # comparison results would change on an otherwise identical repeat.
    counters = {key: report[key] for key in (
        "tasks", "modes", "statuses", "tasks_without_usage", "tasks_with_partial_logs",
        "skipped_invalid_task_records", "tasks_by_utc_day", "requested_model_overrides",
        "requested_efforts", "turns_with_usage", "tokens",
    )}
    payload = json.dumps(counters, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _complete(report: dict) -> bool:
    return (
        report["turns_with_usage"] > 0
        and report["tasks_without_usage"] == 0
        and report["tasks_with_partial_logs"] == 0
        and report["skipped_invalid_task_records"] == 0
        and set(report["statuses"]) <= {"completed", "failed", "superseded"}
    )


def summarize(registry: Path, now: datetime, days: int = 7) -> dict:
    """Aggregate metadata only. No individual task IDs, prompts or paths in output."""
    if days < 1 or days > 90:
        raise ValueError("days must be from 1 to 90")
    if registry.is_symlink() or not registry.is_dir():
        raise ValueError("registry directory is missing or unsafe")
    now = now.astimezone(timezone.utc)
    since = now - timedelta(days=days)
    totals = dict.fromkeys(TOKEN_FIELDS, 0)
    modes: Counter[str] = Counter()
    statuses: Counter[str] = Counter()
    dates: Counter[str] = Counter()
    explicit_models: Counter[str] = Counter()
    requested_efforts: Counter[str] = Counter()
    tasks = 0
    tasks_without_usage = 0
    tasks_with_partial_logs = 0
    skipped_invalid = 0
    turns = 0

    for folder in registry.iterdir():
        if not TASK_ID.fullmatch(folder.name) or folder.is_symlink() or not folder.is_dir():
            continue
        try:
            task = _metadata(folder / "task.json")
            created = _timestamp(task.get("created_utc"))
            if not since <= created <= now:
                continue
            mode = task.get("mode")
            if mode not in ("Read", "Write"):
                raise ValueError("unknown task mode")
            state = _metadata(folder / "state.json")
            status = state.get("status")
            if not isinstance(status, str) or status not in (
                "completed", "failed", "superseded", "queued", "running",
                "interrupted-or-unverified", "queued-stale",
            ):
                status = "unknown"
            used, nturns, partial = _usage_logs(folder, state.get("attempts"))
        except (OSError, ValueError, TypeError, OverflowError, RecursionError):
            skipped_invalid += 1
            continue
        tasks += 1
        modes[mode] += 1
        statuses[status] += 1
        dates[created.date().isoformat()] += 1
        turns += nturns
        if nturns == 0:
            tasks_without_usage += 1
        elif partial:
            tasks_with_partial_logs += 1
        model = task.get("model")
        if isinstance(model, str) and MODEL_NAME.fullmatch(model):
            explicit_models[model] += 1
        else:
            explicit_models["launcher default (unresolved)"] += 1
        effort = task.get("effort")
        if any(key != "effort" and key.lower() == "effort" for key in task):
            requested_efforts["invalid"] += 1
        elif "effort" not in task:
            requested_efforts["unknown (legacy metadata)"] += 1
        elif effort == "":
            requested_efforts["CLI default (unresolved)"] += 1
        elif isinstance(effort, str) and effort in REQUESTED_EFFORTS:
            requested_efforts[effort] += 1
        else:
            requested_efforts["invalid"] += 1
        for name in TOKEN_FIELDS:
            totals[name] += used[name]

    input_total = totals["input_tokens"]
    cached = totals["cached_input_tokens"]
    result = {
        "window_utc": {"from": since.isoformat(), "to": now.isoformat()},
        "tasks": tasks,
        "modes": dict(sorted(modes.items())),
        "statuses": dict(sorted(statuses.items())),
        "tasks_without_usage": tasks_without_usage,
        "tasks_with_partial_logs": tasks_with_partial_logs,
        "skipped_invalid_task_records": skipped_invalid,
        "tasks_by_utc_day": dict(sorted(dates.items())),
        "requested_model_overrides": dict(sorted(explicit_models.items())),
        "requested_efforts": dict(sorted(requested_efforts.items())),
        "turns_with_usage": turns,
        "tokens": {
            **totals,
            "uncached_input_tokens": input_total - cached,
            "cached_input_fraction": round(cached / input_total, 4) if input_total else None,
        },
        "interpretation": (
            "CLI usage, not billing, remaining quota or verified resolved model or effort. "
            "Cached input is included in input_tokens; do not add them together."
        ),
    }
    result["aggregate_version"] = _aggregate_version(result)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument(
        "--compare-with", type=Path, metavar="REPORT",
        help=(
            "Compare to a saved UTF-8 report from this registry with the same --days. "
            "aggregate_changed covers observed counters even when coverage is incomplete. "
            "Compares aggregate values only. Cannot verify registry identity or atomic snapshots."
        ),
    )
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc)
    if args.compare_with is not None:
        try:
            previous = _metadata(args.compare_with)
            window = previous["window_utc"]
            start, end = _timestamp(window["from"]), _timestamp(window["to"])
            if end > now or end - start != timedelta(days=args.days):
                raise ValueError
            if previous["aggregate_version"] != _aggregate_version(previous):
                raise ValueError
            complete = _complete(previous)
        except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
            parser.error("expected a valid earlier usage report with matching --days")
    try:
        result = summarize(args.registry, now, args.days)
    except ValueError as error:
        parser.error(str(error))
    except OSError:
        parser.error("unable to read registry")
    if args.compare_with is not None:
        # Even an incomplete week can show a late turn. Keep that observation
        # separate from whether a comparison of complete totals is possible.
        changed = previous["aggregate_version"] != result["aggregate_version"]
        result["aggregate_changed"] = changed
        if complete and _complete(result):
            result["comparison"] = "changed" if changed else "unchanged"
        else:
            result["comparison"] = "inconclusive"
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
