"""Exercise the Required CI validator and its actual Check workflow wiring."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

import yaml  # Supplied by the existing uvicorn[standard] test dependency.

from scripts import ci_required_gate as gate

ROOT = Path(__file__).resolve().parents[1]
PULL_REQUEST = "pull_request"
FULL_EVENTS = ("push", "workflow_dispatch")
SUITES = ("lint", "test", "frontend")


def job_results(backend_scope="true", frontend_scope="true", **results):
    return {
        "scope": {
            "result": "success",
            "outputs": {"backend": backend_scope, "frontend": frontend_scope},
        },
        **{job: {"result": results.get(job, "success"), "outputs": {}} for job in SUITES},
    }


class CiRequiredGateTests(unittest.TestCase):
    def test_valid_pull_request_scopes(self):
        for needs in (
            job_results("false", "false", lint="skipped", test="skipped", frontend="skipped"),
            job_results("false", "false"),
            job_results("false", "true", lint="skipped", test="skipped"),
            job_results("false", "true", lint="skipped"),
            job_results(),
        ):
            with self.subTest(needs=needs):
                gate.validate(PULL_REQUEST, json.dumps(needs))

    def test_push_and_manual_require_full_scope_and_success(self):
        for event in FULL_EVENTS:
            with self.subTest(event=event):
                gate.validate(event, json.dumps(job_results()))
            for flags in (("false", "false"), ("false", "true"), ("true", "false")):
                with self.subTest(event=event, flags=flags):
                    with self.assertRaisesRegex(ValueError, "requires full CI scope"):
                        gate.validate(event, json.dumps(job_results(*flags)))
            for job in SUITES:
                with self.subTest(event=event, job=job):
                    with self.assertRaisesRegex(ValueError, f"{job} returned skipped"):
                        gate.validate(event, json.dumps(job_results(**{job: "skipped"})))

    def test_missing_or_unknown_event_fails(self):
        for event in (None, "", "merge_group", "pull_request_target", "Push"):
            with self.subTest(event=event):
                with self.assertRaisesRegex(ValueError, "event is missing or unsupported"):
                    gate.validate(event, json.dumps(job_results()))

    def test_missing_or_malformed_needs_fails(self):
        valid = json.dumps(job_results())
        for metadata in (None, "", "{", "null", "[]", "true", '"needs"', "{}",
                         '{"scope": null, ' + valid[1:],
                         valid[:-1] + ', "extra": NaN}',
                         json.dumps({**job_results(), "extra": {"result": "success"}})):
            with self.subTest(metadata=metadata):
                with self.assertRaises(ValueError):
                    gate.validate(PULL_REQUEST, metadata)

    def test_scope_and_selected_jobs_require_success(self):
        for job in ("scope", *SUITES):
            for result in ("failure", "cancelled", "skipped", "neutral", "unknown", "", None,
                           True, 0, [], {}):
                with self.subTest(job=job, result=result):
                    needs = job_results()
                    needs[job]["result"] = result
                    with self.assertRaisesRegex(ValueError, job):
                        gate.validate(PULL_REQUEST, json.dumps(needs))

    def test_frontend_is_required_in_frontend_only_scope(self):
        needs = job_results("false", "true", lint="skipped", test="skipped", frontend="skipped")
        with self.assertRaisesRegex(ValueError, "frontend returned skipped"):
            gate.validate(PULL_REQUEST, json.dumps(needs))

    def test_unselected_jobs_cannot_hide_errors(self):
        for job in SUITES:
            for result in ("failure", "cancelled", "neutral", "unknown"):
                with self.subTest(job=job, result=result):
                    with self.assertRaisesRegex(ValueError, job):
                        gate.validate(PULL_REQUEST, json.dumps(job_results(
                            "false", "false", **{job: result})))

    def test_missing_job_or_result_and_malformed_job_fail(self):
        for backend, frontend in (("true", "true"), ("false", "false")):
            for job in ("scope", *SUITES):
                needs = job_results(backend, frontend)
                del needs[job]
                with self.subTest(job=job, backend=backend, job_missing=True):
                    with self.assertRaisesRegex(ValueError, job):
                        gate.validate(PULL_REQUEST, json.dumps(needs))
                for bad_job in ({"outputs": {}}, None, [], "success"):
                    with self.subTest(job=job, backend=backend, bad_job=bad_job):
                        needs[job] = bad_job
                        with self.assertRaisesRegex(ValueError, job):
                            gate.validate(PULL_REQUEST, json.dumps(needs))

    def test_invalid_scope_outputs_fail(self):
        for outputs in (None, [], "true", {}):
            with self.subTest(outputs=outputs):
                needs = job_results()
                needs["scope"]["outputs"] = outputs
                with self.assertRaisesRegex(ValueError, "scope output"):
                    gate.validate(PULL_REQUEST, json.dumps(needs))

        for flag in ("backend", "frontend"):
            needs = job_results()
            del needs["scope"]["outputs"][flag]
            with self.subTest(flag=flag, flag_missing=True):
                with self.assertRaisesRegex(ValueError, f"scope output {flag}"):
                    gate.validate(PULL_REQUEST, json.dumps(needs))
            for value in (True, False, 0, 1, None, [], {}, "", "True", "FALSE", " false", "yes"):
                with self.subTest(flag=flag, value=value):
                    needs["scope"]["outputs"][flag] = value
                    with self.assertRaisesRegex(ValueError, f"scope output {flag}"):
                        gate.validate(PULL_REQUEST, json.dumps(needs))

        needs = job_results()
        del needs["scope"]["outputs"]
        with self.assertRaisesRegex(ValueError, "scope outputs are missing"):
            gate.validate(PULL_REQUEST, json.dumps(needs))

    def test_backend_only_scope_is_impossible(self):
        with self.assertRaisesRegex(ValueError, "backend scope requires frontend"):
            gate.validate(PULL_REQUEST, json.dumps(job_results("true", "false")))

    def test_cli_exit_and_diagnostics(self):
        command = [sys.executable, "-B", "-I", str(ROOT / "scripts" / "ci_required_gate.py")]
        # Give the child only fixture inputs and the Windows process prerequisite.
        env = {"SystemRoot": os.environ["SystemRoot"]} if os.name == "nt" else {}
        env["CI_EVENT_NAME"] = PULL_REQUEST
        for metadata, expected_code, message in (
            (None, 1, "needs metadata is missing"),
            (json.dumps(job_results()), 0, "Required CI passed"),
            (json.dumps(job_results(test="failure")), 1, "test returned failure"),
            (json.dumps(job_results(test="unrecognized-fixture-result")), 1,
             "test result is missing or invalid"),
        ):
            with self.subTest(metadata=metadata):
                if metadata is not None:
                    env["CI_NEEDS_JSON"] = metadata
                process = subprocess.run(command, cwd=ROOT, env=env, capture_output=True,
                                         text=True, timeout=15, check=False)
                self.assertEqual(process.returncode, expected_code, process.stderr)
                self.assertIn(message, process.stderr if expected_code else process.stdout)
                self.assertNotIn("unrecognized-fixture-result", process.stdout + process.stderr)

    def test_workflow_wires_gate_to_existing_scope_and_suites(self):
        path = ROOT / ".github" / "workflows" / "check.yml"
        # BaseLoader preserves GitHub's 'on' key and scalar spellings as strings.
        workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        self.assertEqual(workflow["on"], {
            "push": {"branches": ["master"]}, "pull_request": "", "workflow_dispatch": "",
        })
        jobs = workflow["jobs"]
        self.assertEqual(set(jobs), {"scope", *SUITES, "required-ci"})
        self.assertEqual(jobs["scope"]["outputs"], {
            flag: f"${{{{ steps.scope.outputs.{flag} }}}}" for flag in ("backend", "frontend")
        })
        for job, flag in (("lint", "backend"), ("test", "backend"), ("frontend", "frontend")):
            with self.subTest(job=job):
                self.assertEqual(jobs[job]["needs"], "scope")
                self.assertEqual(jobs[job]["if"], (
                    "${{ !cancelled() && (needs.scope.result != 'success' || "
                    f"needs.scope.outputs.{flag} == 'true') }}}}"
                ))
        self.assertEqual(jobs["required-ci"], {
            "name": "Required CI",
            "needs": ["scope", *SUITES],
            "if": "always()",
            "runs-on": "ubuntu-latest",
            "timeout-minutes": "3",
            "permissions": {"contents": "read"},
            "steps": [
                {"uses": "actions/checkout@v6", "with": {"persist-credentials": "false"}},
                {
                    "name": "Verify CI scope and results",
                    "env": {
                        "CI_EVENT_NAME": "${{ github.event_name }}",
                        "CI_NEEDS_JSON": "${{ toJSON(needs) }}",
                    },
                    "run": "python3 -I scripts/ci_required_gate.py",
                },
            ],
        })
