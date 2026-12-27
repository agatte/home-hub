"""Synthetic fixtures for the read-only, aggregation-only Codex usage report."""

from datetime import datetime, timedelta, timezone
import json

import pytest

from scripts import report_codex_usage as report


NOW = datetime(2026, 11, 11, 22, 44, tzinfo=timezone.utc)


def make_task(registry, index, created=NOW, mode="Write", model="", status="completed",
              usage=None, extra_events=()):
    folder = registry / f"{index:032x}"
    folder.mkdir()
    (folder / "task.json").write_text(json.dumps({
        "created_utc": created.isoformat(), "mode": mode, "model": model,
        "user_prompt": "SECRET-NOT-FOR-REPORT",
        "workdir": r"C:\secret\worktree",
    }), encoding="utf-8")
    (folder / "state.json").write_text(json.dumps({"status": status}), encoding="utf-8")
    (folder / "user-prompt.txt").write_text("PRIVATE-PROMPT-CONTENT", encoding="utf-8")
    (folder / "last-message.txt").write_text("PRIVATE-ANSWER-CONTENT", encoding="utf-8")
    if usage is not None:
        attempt = folder / "attempt-001"
        attempt.mkdir()
        events = [{"type": "turn.started"}] + list(extra_events) + [
            {"type": "turn.completed", "usage": usage},
        ]
        (attempt / "events.jsonl").write_text(
            "\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8"
        )
    return folder


def test_usage_is_aggregated_without_prompts_or_task_identifiers(tmp_path):
    make_task(tmp_path, 1, usage={
        "input_tokens": 1000, "cached_input_tokens": 900, "output_tokens": 70,
        "reasoning_output_tokens": 15,
    }, extra_events=[{"type": "item.completed", "payload": "SENSITIVE"}])
    make_task(tmp_path, 2, mode="Read", model="gpt-6-sol", usage={
        "input_tokens": 200, "cached_input_tokens": 50, "output_tokens": 30,
    })
    result = report.summarize(tmp_path, NOW)
    assert result["tasks"] == 2
    assert result["modes"] == {"Read": 1, "Write": 1}
    assert result["turns_with_usage"] == 2
    assert result["tokens"]["input_tokens"] == 1200
    assert result["tokens"]["cached_input_tokens"] == 950
    assert result["tokens"]["uncached_input_tokens"] == 250
    assert result["tokens"]["output_tokens"] == 100
    assert result["requested_model_overrides"] == {
        "gpt-6-sol": 1, "launcher default (unresolved)": 1
    }
    rendered = json.dumps(result)
    for secret in ("SENSITIVE", "PRIVATE", "SECRET", "worktree", "000000000000"):
        assert secret not in rendered


def test_bounded_event_lines_preserve_boundaries_and_escaped_types(tmp_path, monkeypatch):
    limit = 160
    monkeypatch.setattr(report, "MAX_EVENT_LINE", limit)
    folder = make_task(tmp_path, 1)
    attempt = folder / "attempt-001"
    attempt.mkdir()
    event = json.dumps({"type": "turn.completed", "usage": {
        "input_tokens": 3, "cached_input_tokens": 1, "output_tokens": 2,
    }})
    escaped = event.replace("turn.completed", r"turn\u002ecompleted")
    (attempt / "events.jsonl").write_bytes((
        event.ljust(limit - 1) + "\r\n"  # Exactly at the text limit after newline conversion.
        + event.ljust(limit) + "\n"  # Too long by one, already at the newline.
        + "x" * (limit + 1 + 65536) + event + "\n"
        + escaped + "\n"
        + event.ljust(limit)  # Final record has no newline.
    ).encode("utf-8"))
    assert report._usage_logs(folder) == (
        {"input_tokens": 9, "cached_input_tokens": 3, "output_tokens": 6}, 3, True,
    )


def test_unrelated_events_bypass_json_decoding(tmp_path, monkeypatch):
    folder = make_task(tmp_path, 1, usage={
        "input_tokens": 3, "cached_input_tokens": 1, "output_tokens": 2,
    }, extra_events=[{"type": "item.completed", "payload": "x" * 4096}])
    decoded = []
    loads = json.loads

    def record(line):
        decoded.append(line)
        return loads(line)

    monkeypatch.setattr(report.json, "loads", record)
    assert report._usage_logs(folder)[1] == 1
    assert [loads(line)["type"] for line in decoded] == ["turn.started", "turn.completed"]


def test_window_and_zero_token_reporting(tmp_path):
    make_task(tmp_path, 1, created=NOW - timedelta(days=8), usage={
        "input_tokens": 25, "cached_input_tokens": 20, "output_tokens": 5,
    })
    make_task(tmp_path, 2, created=NOW + timedelta(seconds=1), usage={
        "input_tokens": 25, "cached_input_tokens": 20, "output_tokens": 5,
    })
    make_task(tmp_path, 3, created=NOW - timedelta(days=2), mode="Read", usage=None)
    result = report.summarize(tmp_path, NOW, days=7)
    assert result["tasks"] == 1
    assert result["tasks_without_usage"] == 1
    assert result["tokens"]["input_tokens"] == 0
    assert result["tokens"]["cached_input_fraction"] is None


def test_malformed_and_invalid_usage_is_skipped_without_crash(tmp_path):
    valid = make_task(tmp_path, 1, usage={
        "input_tokens": 100, "cached_input_tokens": 10, "output_tokens": 20,
    })
    with (valid / "attempt-001" / "events.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("not-json\n")
        handle.write(json.dumps({"type": "turn.completed", "usage": {
            "input_tokens": 10, "cached_input_tokens": 20, "output_tokens": 3,
        }}) + "\n")
        handle.write(json.dumps({"type": "turn.completed", "usage": {
            "input_tokens": True, "cached_input_tokens": 0, "output_tokens": 1,
        }}) + "\n")
    bad = tmp_path / f"{2:032x}"
    bad.mkdir()
    (bad / "task.json").write_text("{invalid", encoding="utf-8")
    result = report.summarize(tmp_path, NOW)
    assert result["tasks"] == 1
    assert result["skipped_invalid_task_records"] == 1
    assert result["turns_with_usage"] == 1
    assert result["tokens"]["input_tokens"] == 100


def test_multiple_attempts_sum_consumed_tokens(tmp_path):
    folder = make_task(tmp_path, 1, usage={
        "input_tokens": 80, "cached_input_tokens": 75, "output_tokens": 5,
    })
    retry = folder / "attempt-002"
    retry.mkdir()
    (retry / "events.jsonl").write_text(json.dumps({
        "type": "turn.completed", "usage": {
            "input_tokens": 100, "cached_input_tokens": 90, "output_tokens": 10,
        },
    }), encoding="utf-8")
    totals = report.summarize(tmp_path, NOW)["tokens"]
    assert totals["input_tokens"] == 180
    assert totals["cached_input_tokens"] == 165
    assert totals["output_tokens"] == 15


@pytest.mark.parametrize("days", [0, -1, 91])
def test_invalid_windows_rejected(tmp_path, days):
    with pytest.raises(ValueError, match="days"):
        report.summarize(tmp_path, NOW, days=days)


def test_missing_registry_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="registry"):
        report.summarize(tmp_path / "absent", NOW)


def test_metadata_limits_and_unrecognized_model_are_not_leaked(tmp_path):
    make_task(tmp_path, 1, model="secret model string with spaces", usage={
        "input_tokens": 10, "cached_input_tokens": 5, "output_tokens": 1,
    })
    folder = make_task(tmp_path, 2, usage=None)
    (folder / "task.json").write_text("X" * (report.MAX_METADATA_BYTES + 1), encoding="utf-8")
    result = report.summarize(tmp_path, NOW)
    assert result["tasks"] == 1
    assert result["skipped_invalid_task_records"] == 1
    assert result["requested_model_overrides"] == {"launcher default (unresolved)": 1}


def test_requested_effort_distinguishes_legacy_default_and_invalid(tmp_path):
    make_task(tmp_path, 1)
    efforts = (
        "", "low", "medium", "high", "xhigh", "max",
        "PRIVATE-INVALID-EFFORT", "HIGH", " ", None, False, ["high"], {"effort": "high"}, "hi\u00adgh", "hi\u0000gh",
    )
    for index, effort in enumerate(efforts, 2):
        path = make_task(tmp_path, index) / "task.json"
        metadata = json.loads(path.read_text(encoding="utf-8"))
        metadata["effort"] = effort
        path.write_text(json.dumps(metadata), encoding="utf-8")

    path = make_task(tmp_path, 17) / "task.json"
    metadata = json.loads(path.read_text(encoding="utf-8"))
    metadata["Effort"] = "high"
    path.write_text(json.dumps(metadata), encoding="utf-8")
    result = report.summarize(tmp_path, NOW)
    assert result["requested_efforts"] == {
        "unknown (legacy metadata)": 1,
        "CLI default (unresolved)": 1,
        "low": 1, "medium": 1, "high": 1, "xhigh": 1, "max": 1,
        "invalid": 10,
    }
    assert result["tasks"] == 17
    assert "PRIVATE-INVALID-EFFORT" not in json.dumps(result)


def test_cli_outputs_json_only(tmp_path, capsys):
    make_task(tmp_path, 1, created=datetime.now(timezone.utc), usage={
        "input_tokens": 50, "cached_input_tokens": 40, "output_tokens": 9,
    })
    assert report.main(["--registry", str(tmp_path), "--days", "7"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["tasks"] == 1
    assert payload["tokens"]["uncached_input_tokens"] == 10


USAGE = {"input_tokens": 50, "cached_input_tokens": 40, "output_tokens": 9}


@pytest.mark.parametrize("missing", ["directory", "started", "truncated", "gap"])
def test_partial_retries_keep_prior_usage(tmp_path, missing):
    task = make_task(tmp_path, 1, usage=USAGE)
    state = {"status": "completed", "attempts": 2 if missing in ("directory", "gap") else 1}
    (task / "state.json").write_text(json.dumps(state), encoding="utf-8")
    log = task / "attempt-001" / "events.jsonl"
    if missing == "gap":
        retry = task / "attempt-003"
        retry.mkdir()
        (retry / "events.jsonl").write_bytes(log.read_bytes())
    elif missing != "directory":
        with log.open("a", encoding="utf-8") as out:
            out.write('{"type":"turn.started"}\n' if missing == "started" else '{"type":"turn.co')
    current = report.summarize(tmp_path, NOW)
    assert current["turns_with_usage"] == (2 if missing == "gap" else 1)
    assert current["tasks_with_partial_logs"] == 1


def test_compare_rechecks_logs_once_even_when_task_stays_completed(tmp_path, capsys, monkeypatch):
    earlier = datetime.now(timezone.utc) - timedelta(minutes=5)
    task = make_task(tmp_path, 1, created=earlier, usage=USAGE)
    prior = report.summarize(tmp_path, earlier)
    saved = tmp_path / "PRIVATE-report.json"
    saved.write_text(json.dumps(prior), encoding="utf-8-sig")
    scans = []
    summarize = report.summarize

    def count(*args):
        scans.append(1)
        return summarize(*args)

    monkeypatch.setattr(report, "summarize", count)

    def compare(expected):
        scans.clear()
        assert report.main(["--registry", str(tmp_path), "--compare-with", str(saved)]) == 0
        captured = capsys.readouterr()
        assert scans == [1]
        assert not captured.err
        for secret in ("PRIVATE", "SECRET", task.name, str(tmp_path)):
            assert secret not in captured.out
        result = json.loads(captured.out)
        assert result["comparison"] == expected
        assert result["aggregate_changed"] is (expected == "changed")
        return result

    same = compare("unchanged")
    assert prior["window_utc"] != same["window_utc"]
    assert prior["aggregate_version"] == same["aggregate_version"]
    event = json.dumps({"type": "turn.completed", "usage": USAGE}) + "\n"
    with (task / "attempt-001" / "events.jsonl").open("a", encoding="utf-8") as log:
        log.write(event)
    fresh = compare("changed")
    assert fresh["aggregate_version"] != same["aggregate_version"]
    assert fresh["turns_with_usage"] == 2
    assert fresh["tokens"]["input_tokens"] == 100
    assert json.loads(saved.read_text(encoding="utf-8-sig")) == prior

    saved.write_text(json.dumps(fresh), encoding="utf-8")
    assert compare("unchanged")["turns_with_usage"] == 2
    retry = task / "attempt-002"
    retry.mkdir()
    (retry / "events.jsonl").write_text(event, encoding="utf-8")
    assert compare("changed")["turns_with_usage"] == 3


@pytest.mark.parametrize("problem", [
    "empty", "missing", "invalid", "partial", "unlogged retry", "running", "unknown",
])
def test_comparison_with_incomplete_data_on_either_side(tmp_path, capsys, problem):
    now = datetime.now(timezone.utc)
    sound = tmp_path / "sound"
    sound.mkdir()
    make_task(sound, 1, created=now, usage=USAGE)
    if problem != "empty":
        status = problem if problem in ("unknown", "running") else "completed"
        task = make_task(tmp_path, 1, created=now, status=status,
                         usage=None if problem == "missing" else USAGE)
        if problem == "invalid":
            (tmp_path / f"{2:032x}").mkdir()
        if problem == "partial":
            with (task / "attempt-001" / "events.jsonl").open("a", encoding="utf-8") as log:
                log.write('{"type":"turn.completed","usage":null}\n')
        if problem == "unlogged retry":
            (task / "attempt-002").mkdir()
    for baseline, registry in ((sound, tmp_path), (tmp_path, sound), (tmp_path, tmp_path)):
        saved = tmp_path / "previous.json"
        saved.write_text(json.dumps(report.summarize(baseline, now)), encoding="utf-8")
        assert report.main(["--registry", str(registry), "--compare-with", str(saved)]) == 0
        current = json.loads(capsys.readouterr().out)
        assert current["comparison"] == "inconclusive"
        assert current["aggregate_changed"] is (baseline != registry)
        if registry == tmp_path and problem in ("partial", "unlogged retry"):
            assert current["tasks_with_partial_logs"] == 1
            assert current["turns_with_usage"] == 1


@pytest.mark.parametrize("problem", [
    "absent", "bad JSON", "too large", "wrong period", "future", "incomplete", "edited",
])
def test_compare_rejects_bad_reports_without_disclosing_input(tmp_path, capsys, problem):
    now = datetime.now(timezone.utc)
    saved = tmp_path / "PRIVATE-path.json"
    if problem == "bad JSON":
        saved.write_text("{PRIVATE-data", encoding="utf-8")
    elif problem == "too large":
        saved.write_text("X" * (report.MAX_METADATA_BYTES + 1), encoding="utf-8")
    elif problem != "absent":
        previous = report.summarize(tmp_path, now + timedelta(days=int(problem == "future")),
                                    days=5 if problem == "wrong period" else 7)
        if problem == "incomplete":
            previous.pop("modes")
        elif problem == "edited":
            previous["tokens"] = "PRIVATE-data"
        saved.write_text(json.dumps(previous), encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        report.main(["--registry", str(tmp_path), "--compare-with", str(saved)])
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert "matching --days" in captured.err
    assert "PRIVATE" not in captured.err


def test_rolling_window_can_change_day_counts_with_identical_tokens(tmp_path, capsys):
    now = datetime.now(timezone.utc)
    earlier = now - timedelta(hours=2)
    make_task(tmp_path, 1, created=earlier - timedelta(days=7) + timedelta(hours=1), usage=USAGE)
    make_task(tmp_path, 2, created=now - timedelta(hours=1), usage=USAGE)
    previous = report.summarize(tmp_path, earlier)
    saved = tmp_path / "previous.json"
    saved.write_text(json.dumps(previous), encoding="utf-8")
    assert report.main(["--registry", str(tmp_path), "--compare-with", str(saved)]) == 0
    current = json.loads(capsys.readouterr().out)
    assert current["tasks"] == previous["tasks"] == 1
    assert current["tokens"] == previous["tokens"]
    assert current["tasks_by_utc_day"] != previous["tasks_by_utc_day"]
    assert current["comparison"] == "changed"
