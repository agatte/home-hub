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

## Prepare one owner-run release

Check [#631](https://github.com/agatte/home-hub/issues/631) for access limits and
[#666](https://github.com/agatte/home-hub/issues/666) for the last verified server
release. Reconcile newer owner results and competing releases before writing
the handoff. Use the most recent successful postflight for the starting
revision. A PR base, a stopped preflight or a Windows update cannot establish it.

1. Check the entire range from that revision to the reviewed master commit.
   Identify migrations, dependency changes, affected services and any Windows
   follow-up. Check the exact merge commit's push results. Explain expected
   interruptions. Check whether the selected changes could start streaming
   or the tunnel, enable the kiosk timer, or affect guests. Resolve any
   unapproved side effects before proceeding. Preserve inactive ambient audio.
2. For an authorized rollout, give the owner one fresh private plain-text file
   containing only the tested Latitude paste block. Put any guidance inside the
   block in comments. Keep Markdown, prompts and shell headings out. If a new
   connection is needed, give `ssh homehub` first in its own Windows PowerShell
   block. Use the working Git for Windows SSH client if the inbox client fails.
3. Parse and exercise the delivered copy offline with synthetic responses.
   Check success, a newer starting revision, a failed preflight, a service
   warning and an interrupted deployment. Confirm the verified starting and
   target commits appear in the final copy. Never resend a used block.

## Check the machine before and after

The owner-run preflight checks a clean tracked tree, `master`, permanent
`origin` and `origin/master` upstream. Report HEAD, `.last-deployed-sha` and
the backend startup SHA separately. Match HEAD and marker to the last
verified checkout. Match the startup SHA to the last verified backend
start. A release that skipped a backend restart may leave it older.
Tracking may be ahead before deployment. Never pull to repair that difference.
If the target is already recorded, verify the result before proposing a
restart. Stop on any unexplained mismatch and identify the failing check.

Check lifecycle holds and the capabilities this release actually requires.
Identify the specific failed check and a safe next action. Do not change
Sleep, camera permissions, calibration or user activity to make a check pass.
An uncalibrated brightness reading alone does not establish a camera outage.

Use only `scripts/deploy.sh --expected-target` with the full reviewed lowercase
40-character commit ID. A changed remote target needs a new review of the
range. Never silently substitute the latest tip.

Afterward compare checkout, tracking and marker to the target. When the
backend should restart, verify a new service invocation and the target
startup SHA. When it should stay up, verify the same invocation and
startup SHA. A later unexpected restart needs its own explanation.

Verify `/health`, affected services, served assets, access boundaries
and the changed read surfaces. Check the journal for the release window
including the new invocation. Summarize warnings without copying private
entries into receipts.
A matching marker or zero exit alone cannot establish health. Distinguish
a preflight stop from a failed stage, rollback, service warning or unverified
postflight. On interruption, preserve the last confirmed result and reconcile
state before recovery. Do not replay an uncertain write. Windows activation
is separate and follows a verified server release when both are needed.

Report the exact published/deployed SHA and any remaining limitation.
