# Windows automatic suspend holds

This is the source-only milestone for jobs that need the Windows PC to stay
awake. Independent review and separate owner approval are required before
using it with the installed supervisor. The CLI and supervisor must use the
same checkout and Windows owner account. [#563 owner scope](https://github.com/agatte/home-hub/issues/563#issuecomment-7666718379)

## Using holds after installation

From that checkout, set `$HomeHubPython` to the absolute path of its approved
Python interpreter. Run the following PowerShell commands as needed. Use the
ID printed by `grant` as `$HoldId`.

```powershell
& $HomeHubPython -m backend.services.pc_agent.sleep_holds grant backup --minutes 90
& $HomeHubPython -m backend.services.pc_agent.sleep_holds status
& $HomeHubPython -m backend.services.pc_agent.sleep_holds renew $HoldId --minutes 60
& $HomeHubPython -m backend.services.pc_agent.sleep_holds release $HoldId
```

Before starting the job, confirm `grant` succeeded and `status` shows that ID
with time remaining. Keep the ID for that job. Renew before expiry while work
remains. Renewal sets the duration from the time of renewal. Release when
the job finishes. Release is idempotent and affects only the supplied ID.
An expired hold requires a new grant. Each grant accepts 1–720 minutes and
one of `recovery`, `extraction`, `transfer`, `backup`, `render`, `development`,
`streaming` or `multiplayer`. Up to 16 holds can coexist, including multiple
holds for the same reason. Status shows each ID, reason and remaining time.

## Suspend decisions and failures

After 60 minutes of Sleeping and the usual recent-input check, the watcher
checks holds immediately before its automatic Windows suspend call. A hold or
uncertain state delays that attempt. The watcher rechecks on its existing
5-second poll while eligible and logs the reason at most once a minute. Once
the last hold is released or expires, the next eligible poll can suspend.
The watcher checks for shutdown and reads local input again after admission
I/O while it still owns the mutex. Shutdown skips the suspend call. Fresh
input starts a full 60-minute delay. A different mode cancels the timer.
Windows retains its manual sleep and wake controls.

The CLI and watcher use one nonblocking Windows mutex for the source checkout.
A successful grant is visible to a later admission check. Once the watcher
has admission, grants report busy while the watcher owns the mutex, including
during the Windows suspend call.
Retry a busy CLI operation and verify protection before starting or continuing
work that depends on it. Jobs started outside this sequence can race the
watcher. Windows can finish a power transition it already accepted even if a
later grant succeeds. The mutex coordinates operations
by the same local owner. Anyone able to edit that owner's runtime files or
act under that account can interfere with holds or use their IDs.

The fixed state path is `logs/sleep_holds/holds.json` under the resolved
checkout. It stores only bounded, validated records. Writers flush a fixed
staging file and publish by replacing the committed snapshot under the mutex.
An interrupted publish can leave `holds.pending`. Only the committed snapshot
governs admission. A valid staging snapshot can be reused on the next write.
Malformed staging blocks writes and needs owner review. Unreadable, oversized
or malformed committed state blocks automatic suspend until the evidence is
readable again. Status exits nonzero when admission is indeterminate. Path
checks reject links, reparse points and hard-linked state files. Keep these
paths under the owner's control during operations to avoid path-check races.

## Boot identity and native acceptance

Version 3 compares two signals. The CLI and watcher read up to 32 recent
Windows startup events at startup, outside the suspend decision. The newest
full start pairs Kernel-General 12 with Kernel-Boot 27 type 0. Type 1 and 2
resume records leave that pair unchanged. Event numbers only establish order.

Each process also checks a public fixed block twice with Windows
[boot-scoped memory protection](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptunprotectmemory)
in cross-process mode. The snapshot holds short hashes of both signals.
No account secrets are involved. Repeatability is checked locally. A changed
session signal alone never retires a hold. Both signals must change to
recognize a new boot, even at equal or greater uptime. A conflict delays
suspend and blocks writes. Status leaves files intact.

If history rolls over, a matching session keeps the original expiry on
GetTickCount64. The same session can reuse the saved startup pair. Without
a pair, a new store cannot issue holds. Missing or corrupt identity in an
existing snapshot blocks automatic suspend. Inspect the status before
relying on protection. An empty set needs no historical comparison.

## Windows verification

Before rollout, check independent CLI processes against the same isolated
checkout and account. Check lock contention, interrupted publication, clock
continuity and a competing grant during a simulated suspend. Check a real
transition separately with the owner present. Compare the original and
resumed session, Windows power events and the call return. A returned call
alone does not establish sleep. Keep other jobs out of that test. Preserve
the prior runtime files for rollback. No automatic job enrollment.
