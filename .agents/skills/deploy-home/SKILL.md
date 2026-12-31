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
release. Use the latest verified release as a review anchor, not a fixed machine
state. Include plausible intermediate releases from the reviewed range
when safe. No routine chat sweep or new tracker. A PR base, stopped
preflight or Windows update cannot establish a successful deployment.

### Select the installed release inside the paste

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
