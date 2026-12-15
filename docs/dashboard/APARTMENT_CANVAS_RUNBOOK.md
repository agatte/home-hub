# Apartment Canvas storage and job runbook (#217)

This is the current operational route for private Apartment Canvas artifacts.
Recover the latest [#217 checkpoint](https://github.com/agatte/home-hub/issues/217)
and task/process ownership before execution. Storage cutover does not reopen
parked atmospheric work or close the original visual/live-state acceptance.

## Storage contract

| Purpose | Exact location |
|---|---|
| Windows artifact root | `D:\HomeHub-Data\artifacts\apartment-canvas` |
| Protected Sandbox artifact alias | `C:\Work\ApartmentCanvasData` |
| Historical artifact cutover test configuration | `C:\Users\Anthony\Documents\ChatGPT\PC Recovery & Performance Audit\ApartmentCanvas-Cutover-Test.wsb` |
| Last recorded original, location unconfirmed. Preserve if located | `C:\Users\Anthony\Documents\home-hub-project\apartment-canvas` |

The [subsequent D workspace configuration](../LOCAL_WORKSPACE.md#canonical-workspace)
maps the development project separately. Absence under the guest project
does not establish loss of the old host folder. [Preserve the discrepancy](https://github.com/agatte/home-hub/issues/217#issuecomment-7722142905)
until reconciled with authorized migration evidence.

The Sandbox C: alias above is the D: mapping, not the old repository-relative
artifact folder. All future artifact inputs, frames, encoder staging, media,
logs and evidence belong under that alias. If it is absent, stop. Never create
an ordinary replacement directory or fall back to
`C:\Work\home-hub-project\apartment-canvas`. Do not expand host mappings or
alter the protected configuration as part of a job.

Repository, Python, Blender, Node and pinned worktree paths below intentionally
remain on C:. This milestone moves **artifacts**, not the development toolchain.

The owner supplied a successful D: Blender read/PNG write and HD sample/full
run. The current Sandbox exposes the artifact alias, but does not expose the
owner-named WSB at the older `C:\Work\PC-Performance-Audit` mapping. Consequently,
job evidence is not an independent inspection of that host file or every host
scheduled task. The typed Host Bridge offers no arbitrary file/task access.
Do not use unrestricted host RDC to fill that gap.

## Current normal job: existing neutral HD delivery

The active package is `local-neutral-interaction-hd`; its `run.ps1` resolves
artifacts relative to its own folder and refuses any parent other than the
approved Sandbox alias before writing. The job is pinned to the clean worktree
`C:\Work\home-hub-project\worktrees\217-hero-lounge-motion-20261208` at
`9a38278eda7ded98ff3030a32402bbd912649ddb`. Do not move that pin or clean a dirty
checkout to make a job pass. Use the current [workspace recovery procedure](../LOCAL_WORKSPACE.md).

After registry/process contention and the exact worktree have been checked,
the following is the normal **existing-delivery verification**. It requires
existing render/decode gates to prevent a storage check from commissioning a
new render. Missing evidence is a stop, not permission to render.

```powershell
if ($env:USERNAME -ne 'WDAGUtilityAccount') { throw 'Protected Sandbox only' }
$work = 'C:\Work\home-hub-project\worktrees\217-hero-lounge-motion-20261208'
$d = 'C:\Work\ApartmentCanvasData\local-neutral-interaction-hd'
if (!(Test-Path -LiteralPath $d -PathType Container)) { throw 'D: mapping/package missing' }
foreach ($name in @('render-s04\scene-sync.json', 'gate-s04.json',
    'sample-visual-reviewed.txt', 'video-sample.json', 'video-full.json',
    'opening-s04.mp4', 'reveal-start-s04.mp4', 'reveal-mid-s04.mp4',
    'reveal-end-s04.mp4', 'late-lounge-s04.mp4', 'media\calibrated.mp4',
    'media\overview.png', 'media\lounge.png', 'manifest.json')) {
    if (!(Test-Path -LiteralPath (Join-Path $d $name) -PathType Leaf)) {
        throw "Existing delivery evidence missing: $name"
    }
}
Set-Location -LiteralPath $work
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$d\run.ps1" -Stage sample-check
if ($LASTEXITCODE -ne 0) { throw 'Sample check failed' }
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$d\run.ps1" -Stage full
if ($LASTEXITCODE -ne 0) { throw 'Full media verification failed' }
```

`sample-check` verifies the source/indexed encoder frames, including copied
frames, and checks the retained numeric gate. With `video-full.json` present,
`full` skips rendering and decodes/verifies the existing HD clip and exact
posters via `prepare_media.py`. This is not a newly rendered sequence or a
fresh sample-quality/temporal review. New timestamped stage logs and appended
`stages.log` are under the D-mapped HD folder. Inspect their contents and expected
results, not just the launcher exit code.

The source scene, source video and seals are sibling packages under the same
artifact alias. The HD MP4 and posters are in `local-neutral-interaction-hd/media`.
The accepted scene SHA-256 is
`7feb719a7f32518521e50fdda20d7aeedf66027d7f68524a52fd2e352a1a0340`;
original calibrated MP4 is
`59bb74b7c5676e447efa2e3b63ddc947ce5271c4a522864da196be4821e0c69d`;
HD MP4 is
`af0e28ad46431d5f42710c1654f94ac9396e16cdcb92b9ac25510f5d5345c150`.

The package's updated `TESTING.md` covers optional browser playback testing.
The browser stage writes evidence and is not required to prove storage routing.
Do not overwrite prior browser evidence just to repeat the cutover test. Owner
playback/usability acceptance and physical device tests remain separate.

## Script maintenance and compatibility

[Maintained script source](../../scripts/apartment_canvas_hd/README.md) contains
`media.py`, `prepare_media.py` and `run.ps1`. Copy reviewed changes into the private
D package only after preservation, exact-source checks and process quiescence.
Do not execute those source copies from the repository. No generator for the HD
media scripts was found in the inspected maintained repo or artifact script
references; completed task prompts are historical, not generators to resume.

Keep both compatibility fixes:

1. Verify the source frame against its recorded index and SHA-256; an existing
   encoder target may be a hard link or a copy with the same recorded SHA-256.
   Different bytes remain an error.
2. Translate only the exact expected legacy Sandbox paths in `source.path`,
   `source.prior_seal`, and `reference_scene.path` before comparing the entire
   saved manifest. Unrelated paths, hashes, decoder settings and other content
   must still match. Do not rewrite historical manifests on disk.

Run `python -B -m unittest discover -s tests -p test_apartment_canvas_storage_cutover.py -v`
from a verified checkout for synthetic source regression coverage. On Windows,
this also checks that a wrong-root launch refuses without writing a stage log.
The real D-side run separately exercises the complete scripts with actual media.

`cutover-originals` contains preserved originals of both scripts and the original
stage log; never update them. The original HD `SHA256SUMS.txt` remains historical:
compatibility fixes, revised operating notes/launcher and new logs mean it does
not seal the current entire package. Record new script hashes and evidence
separately rather than silently replacing provenance.

## Continuation and remaining dependencies

For Dot or another coordinator: use this storage route and the newest #217
checkpoint, then check live registry/worktree/process ownership. Do not resume
a completed task with its old C-root prompt. HD task
`0be33a8532494c4ab052db045b05b03a` completed; its pending gate is owner playback
review, not more rendering. The storage task is separately owned by ChatGPT.

The old C artifact tree contains retained runnable scripts, but is no longer an
approved job target. Historical manifests/reports and archived experiment
instructions still contain old paths; preserve their evidence. The only active
HD old-root literal is the exact compatibility matcher above, not a filesystem
input. The pinned draft fallback is read from D by sibling-relative paths; keep
its sealed source, media and provenance unchanged.

Archived render/review/viewer tools are not certified by the HD cutover run.
Before an archived pipeline is explicitly reopened, port any execution paths
and verify that pipeline against D; do not blindly use its historical commands.
No permanent scheduler, new watcher, host task edit or host WSB edit is part of
this cutover. Host launcher/scheduled-task coverage remains unverified where
not exposed by approved tools; this is not a whole-host migration claim.

## Verification and retirement gate

December 10, 2026 Eastern: **IMPLEMENTED, TECHNICALLY VERIFIED and OPERATIONALLY
VALIDATED for the current mapped HD job**. [Exact evidence and remaining gates](https://github.com/agatte/home-hub/issues/217#issuecomment-7610214876).
Seventeen regression tests and PowerShell parsing passed. Normal sample/full
verification passed from the pinned worktree. A separate D-side
`storage-cutover-posters-20261210` proof used the same full launcher and accepted
video to write new posters and a manifest; both PNG hashes matched the active
delivery. Neither job rerendered the sequence. All 921 sealed input entries
reverified; the 10,825-file original C-tree metadata and selected file hashes,
plus all three `cutover-originals` hashes, remained unchanged.

Owner acceptance and exact-folder retirement remain separate. The only active
HD old-root use is manifest-string compatibility, not a filesystem read. No
active #217 task appeared in the exposed automation list; host scheduled tasks
and the protected WSB file remain outside this inspection, as noted above.


The private evidence directory for this operation is
`D:\HomeHub-Data\artifacts\apartment-canvas\storage-cutover-20261210`
(Sandbox: `C:\Work\ApartmentCanvasData\storage-cutover-20261210`). It preserves
pre-edit scripts/notes, original C-tree metadata, compatibility tests and job
results. See #217 for the actual completed results and any open gates.

**Keep `C:\Users\Anthony\Documents\home-hub-project\apartment-canvas` in place.**
A successful job does not authorize deletion. Before separately requesting
retirement of that exact folder, reconcile any active host launchers/task
references, unique content and copy integrity, check process quiescence, and
present the evidence and remaining limitations. No space reclamation or original
folder retirement is claimed by this runbook.