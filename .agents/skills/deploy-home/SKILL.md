---
name: deploy-home
description: Publish or deploy HomeHub changes. Use when the user asks to commit/push a release or deploy to Latitude.
---

# Deploy Home

Use current-session authorization and the repository's supported release path.
Finish reversible preparation before asking for any remaining consequential step.

Inspect canonical Git state, intended diff/ancestry, and relevant validation.
Preserve unrelated work and the canonical untracked `=` file. Commit or push only
when authorized, stage only intended files, and do not hide unrelated failures.
Keep a rehearsal inside its test environment. Never hand off a simulated
release as a live command. Verify the actual PR, head and required checks
before reporting release readiness. Distinguish integration from deployment.

## Prepare one release

Use [homehub-diagnose](../homehub-diagnose/SKILL.md) for a fresh MCP
baseline when preparing a Latitude release. Check the opening summary of
[#666](https://github.com/agatte/home-hub/issues/666) and newer owner receipts.
Coordinate pending releases before merging, including documentation changes
that move master. A repository-only change needs no standalone deployment.
Keep the last verified release as a review anchor when live coverage is missing.
Review the entire range and preserve pending activation steps.
Include plausible, tested intermediate starts across workstreams. Never
infer deployment from a PR, a stopped preflight or a Windows update.

### Choose one execution path

For an authorized routine release with a freshly confirmed active
Operations release key, follow the private Operations playbook. The
diagnostic tool only reads. A separate signed action binds the verified
installed base, reviewed master target and successful push run. Review
every intervening PR for actual effects and check the complete diff
against [the eligibility policy](../../../backend/release_policy.py).
When the installed revision includes backend/release_risk.py, use the
trusted installed revision in a local checkout containing both commits.
Run this offline before signing, substituting full reviewed hashes.

```text
python -B -m backend.routine_release_worker --check-only BASE TARGET
```

This checks the same complete Git range as the worker. Keep the working
copy on the installed policy. Do not run a proposed target's code to grant
itself authority. A failed local read calls for diagnosis. If the installed worker supports the reviewed
application tier, also check the full range with
`--check-only --reviewed-app BASE TARGET` when ordinary scope fails.
Use this for any feature, including future ones. A second independent
reviewer must confirm the exact range, access controls, response data,
device effects and all exclusions below. Record the result in #666.
Only then may the lead sign in the reviewed domain with `--reviewed-app`.
The signature attests review. No user prompt is needed for eligible work.
If neither tier qualifies, identify the exact blocker. Do not split the release or weaken guards.

Check actual effects independently, even on previously allowed paths.
Require independent review of new calculation helpers and changes to
previously unlisted feature logic. Confirm every affected PR, user intent,
save compatibility, data exposure, permissions, costs and device behavior.
The offline check is a conservative filter, not proof that a change is safe.
It can admit new calculation modules under backend/services and limited
implementation fixes in existing game, camera, music and lighting services.
A filename check alone cannot establish eligibility. The signing lead
records the decision, review and verification in the shared release issue.

Reviewed dashboard and listed feature modules can include camera, lighting,
Sonos and Game Day fixes, features and specifically approved activations.
Night Mail game JavaScript, CSS and index pages can include new chapters.
Review the exact policy for exceptions. Keep private editions, recordings,
itineraries, saves, generated runtimes and build tooling out of routine
updates. Never split changes to qualify. Verify served game assets and
save compatibility separately from the dashboard health check.
Check the installed policy and review effects even on listed paths. Confirm
the activation approval and preserve subsequent opt-outs. This action only
deploys code. It cannot write preferences or issue device commands. Separate
activation steps require an authorized supported control or owner handoff.
Exclude unreviewed changes, migrations, permissions, dependencies, credentials,
privacy changes, spending, destructive operations, infrastructure, release
controls and unapproved live effects. For an exception explain which effect
or path needs the owner and combine pending updates when possible.

Check the release receipt before submitting. Only one lead sends one
request. Queued, checking or deploying means wait and observe in the same
task. Never resubmit after an interruption, denial or ambiguous result.
A blocked preflight made no deployment. Resolve its cause and verify
the base before any new decision. Failed, uncertain or stale in-progress
receipts require reconciliation. A verified receipt must match the target
and run. Recheck the live state and affected features before closing.
The worker verifies the dashboard index, version, units and warning windows.
It cannot establish physical device behavior or all feature-specific checks.

### Select the installed release inside the owner paste

Embed [the selector](../../../scripts/deploy-preflight.sh) verbatim in the
fresh UTF-8 Bash block (LF only, no BOM) so older installations work. After the normal safety checks,
fetch origin/master, read live health and startup, then use this pattern
before any release effects. Supply literal full lowercase SHAs in the
reviewed array, one checkout:startup pair per tested path. Never populate
that list from live output, assume every ancestor is safe, or add a second
single-base guard. Serialize overlapping owner blocks with a nonblocking
`flock` on the same Git directory for the entire preflight through postflight.

```bash
base=$(select_deploy_start "$target" "$startup" "${reviewed[@]}") || exit 4
if [[ $base == "$target" ]]; then
    verify_installed
else
    deploy_and_verify_homehub "$base"
fi
```

Run under `set -euo pipefail` outside any conditional function or pipeline.
Define both callbacks with explicit `|| return 1` on each required check.
Use deploy_and_verify_homehub for the pinned upgrade and postflight.
Define verify_installed to run read-only service, tracking,
warning and feature checks. Report discrepancies without replaying writes.
Include a target:older-startup pair only for a verified retained backend.
For a combined release, skip only the installed component and separately
verify the others. Select restart and postflight expectations for the
matched pair. Recheck the selected state before invoking the existing
pinned deploy command. Never modify or pull the checkout to make it match.

### Review and test each path

1. Check the entire range from each allowed checkout to the reviewed master commit.
   Identify migrations, dependency changes, affected services and any Windows
   follow-up. Check the exact merge commit's push results. Explain expected
   interruptions. Check whether the selected changes could start streaming
   or the tunnel, enable the kiosk timer, or affect guests. Resolve any
   unapproved side effects before proceeding. Preserve inactive ambient audio.
   For each start check the deploy script and changed files for conditional
   restarts. Test active and inactive paths, required new invocations, unexpected
   restarts and guest access restrictions.
2. For an authorized rollout, give the owner one fresh private plain-text file
   containing only the tested Latitude paste block. Put any guidance inside the
   block in comments. Keep Markdown, prompts and shell headings out. If a new
   connection is needed, give `ssh homehub` first in its own Windows PowerShell
   block. Use the working Git for Windows SSH client if the inbox client fails.
3. Parse and exercise the delivered copy offline with synthetic responses.
   Check every allowed start, installed target, unknown or mismatched state,
   failed installed verification, combined continuation, failed preflight, service
   warning and an interrupted deployment. Confirm the verified starting and
   target commits appear in the final copy. Never resend a used block.

## Check the machine before and after

The owner-run preflight checks a clean tracked tree, `master`, permanent
`origin` and `origin/master` upstream. Report HEAD, `.last-deployed-sha` and
the backend startup SHA separately. Require HEAD and marker to agree and match
startup against the selected reviewed pair. A release that skipped a backend restart may leave it older.
Tracking may be ahead before deployment. Never pull to repair that difference.
If the target is already recorded, verify the result before proposing a
restart. Stop on any unexplained mismatch and identify the failing check.

Check lifecycle holds and the capabilities this release actually requires.
Identify the specific failed check and a safe next action. Do not change
Sleep, camera permissions, calibration or user activity to make a check pass.
An uncalibrated brightness reading alone does not establish a camera outage.

For Latitude camera checks embed the read-only
[camera check](../../../scripts/deploy_camera_check.py) in the paste. Pass
`check_camera_start(read, progress=...)` a callback that checks the selected
startup revision, unchanged service invocation, readiness and awake Home
state on **every** sample and returns the local health and camera status
dicts. Keep the preflight camera result in memory for `previous=` after
restart. Check full health separately. Never print the camera body.

On an enabled but missing service the helper gives the normal watchdog
one bounded recovery window, including on older builds. It issues no
commands. Stop on holds, changed settings, an unconfirmed Off or Lite
preference, a failed second heartbeat check or `CameraCheckFailed`.
Keep brightness warnings separate from
capture, and verify advancing per-source reports when testing detection.
An uncertain observation is not evidence that the service is down.

Use only `scripts/deploy.sh --expected-target` with the full reviewed lowercase
40-character commit ID. A changed remote target needs a new review of the
range. Never silently substitute the latest tip.

Afterward compare checkout, tracking and marker to the target. When the
backend should restart, verify a new service invocation and the target
startup SHA. When it should stay up, verify the same invocation and
startup SHA. A later unexpected restart needs its own explanation.

Have the owner-run block verify `/health`, affected services, served assets,
access boundaries and changed reads. In that block check the release journal
including the new invocation. Summarize warnings without copying private
entries into receipts.
A matching marker or zero exit alone cannot establish health. Distinguish
a preflight stop from a failed stage, rollback, service warning or unverified
postflight. On interruption, preserve the last confirmed result and reconcile
state before recovery. Do not replay an uncertain write. Windows activation
is separate and follows a verified server release when both are needed.

When the owner reports completion, a stop or an interruption, obtain a
fresh MCP sample during that task. Compare the Operations checkout, marker,
startup and health startup with the reviewed target. Check branch, tracked
cleanliness and the backend plus seven companion units against the plan.
Tracking is the last local fetch. Compare GitHub separately. Distinguish a
newer master from a failed deployment. Use the owner receipt for served
assets, activation and warning counts that MCP cannot establish. Confirm
partial results only within their coverage. Never redeploy for evidence.

Report the exact published/deployed SHA and any remaining limitation.
