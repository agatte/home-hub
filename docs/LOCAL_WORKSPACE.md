# Home Hub Local Workspace

This document describes the Windows development-machine layout and ChatGPT
snapshot workflow. For ordinary source-only development, prefer native Cloud
under [the admin hub workflow](PROJECT_ADMIN_HUB.md#preferred-source-workflow--december-12-2026-504).
These Windows instructions apply when local execution is actually necessary.
They are operational guidance, not product authority; the cross-system product
contract remains `docs/PROJECT_SPEC.md`.

## Canonical workspace

The [December D workspace mapping](https://github.com/agatte/home-hub/issues/504#issuecomment-7637872508)
and [working directory evidence](https://github.com/agatte/home-hub/issues/674#issuecomment-7662609520)
supersede the earlier Documents layout for that configuration. Verify the
active mapping before any operation. Keep main, worktrees and their common
Git state together. The separate HomeHub Operations local project is a
coordination folder, not a source tree or a Sandbox mount.

| Host or proposal | Role |
|---|---|
| `D:\HomeHub-Data\workspace` | Witnessed as `C:\Work\home-hub-project` with main and worktrees. No second worktree move is indicated. |
| `D:\HomeHub-Data\artifacts\apartment-canvas` | Separate `C:\Work\ApartmentCanvasData` mapping. [Retained C original unresolved](https://github.com/agatte/home-hub/issues/217#issuecomment-7722142905). No fallback or retirement. |
| `Documents\HomeHub Knowledge Vault` | Live host-only Vault. Preserve settings, notes, managed source, every historical sibling and installed rollback. |
| `Documents\HomeHub Vault Storage` | Prior [#489](https://github.com/agatte/home-hub/issues/489) organizational choice. Same-volume moves require verified identity and ACL preservation. No space savings or activation. |
| Dedicated D Vault parent outside writable mappings | Alternative for owner review only. A cross-volume copy creates new identities. Existing same-volume checks cannot authorize it. Require a separately reviewed copy, verification, attended switch and rollback design retaining C originals. No junction into the project. |

Do not move linked checkouts as ordinary folders. Reconcile gitfiles, worktree
administration backlinks, refs, indexes, detached and ignored state, external
dependencies, task registry and all launcher paths before any change. Three
[unmatched folders and registration exceptions](https://github.com/agatte/home-hub/issues/504#issuecomment-7722152007)
are protected. The shortlisted CI checkout contains an ignored database and
log outside guard allowances. No repair, fetch, prune or removal is authorized.

Both Vault options require two independently verified complete restores on
WD local and encrypted B2 offsite, exact [transaction reconciliation](https://github.com/agatte/home-hub/issues/489#issuecomment-7722143857),
fresh source/destination evidence, old and new pinned updater paths, task XML,
principal and Start In, drained work, Obsidian registration, rollback and natural
delivery checks. Obtain separate approvals before any host or task action.
[WD qualification](https://github.com/agatte/home-hub/issues/97#issuecomment-7721919626)
still needs writer isolation, mount persistence and independent recovery.
F: is excluded. D working storage is not an independent backup.

### Protected Windows Sandbox / host boundary

Protected Windows Sandbox remains the approved environment for Windows-specific Home Hub development, local Codex execution and RDC shell/filesystem operations. Ordinary Cloud source work does not require it. The protected host-owned `.wsb` is the authority for what host filesystem state exists inside that environment; `-C`, an RDC allowed-directory setting, or a stale workspace copy of the `.wsb` is not a security boundary.

The historical C-based configuration below predates D cutover. Its pinned hash does not attest the current configuration. That mapping treats the Sandbox itself as the filesystem/blast-radius boundary. Host `C:\Users\Anthony\Documents\home-hub-project` maps to `C:\Work\home-hub-project` **writable**, and host `C:\Users\Anthony\Documents\osrs-flip-assistant-project` maps to `C:\Work\osrs-flip-assistant-project` **writable**. `C:\Work\PC-Performance-Audit` remains writable. D:/E: forensic sources and Git/Python/Java toolchains remain read-only. Host Bridge exposes `Exchange\Requests` as writable and `Exchange\Responses` as read-only. There is no whole-host `C:` mapping. Read-only mappings stay read-only unless the protected `.wsb` boundary is deliberately changed after review. The corrected protected WSB SHA-256 is `1C3843E3A522E9E7DBF8A797921032EF7DF79008386012C436C0D1154D862980`.

Real write/read/cleanup probes passed after reopening the exact protected WSB for both Home Hub and OSRS, and automatic Sandbox RDC reconnect remained healthy. Within those writable project roots, normal issue-driven development may edit files, create branches/worktrees as appropriate, run tests, and use Codex. The mapping grants filesystem write capability only; it does not waive Home Hub rules protecting unrelated work and secrets or the separate authorization gates for commit, push, merge, deploy, restart, credentials, hardware/device writes, and other consequential actions.

Unrestricted RDC to real host `C:` is prohibited. The real-host endpoint is the restricted Home Hub control plane, not a generic filesystem or shell surface. Real-host administration uses only the typed Host Bridge allowlist; do not create a generic command, arbitrary-path filesystem, registry, service/task, delete, disk/partition, driver, firmware, or credential bridge to solve convenience problems.

Codex may run inside the protected Sandbox and work normally within the writable Home Hub or OSRS project roots, using the documented externally-sandboxed invocation. It gains no extra host authority by delegation and must preserve unrelated work, avoid secret-bearing files, and leave commit/push/merge/deploy/restart and other consequential actions behind their normal authorization gates.

### Native Windows alternative — research only, December 12, 2026

**December 14 update.** Reuse the [strict fixture result](https://github.com/agatte/home-hub/issues/504#issuecomment-7656760246)
and [accepted diagnostic batch](https://github.com/agatte/home-hub/issues/504#issuecomment-7716524179).
The evaluation proposal below is historical. The ordinary-account diagnostic
exception expired. Neither result establishes the backend for another
session, general host authority or permission to replace the Sandbox.

The historical [Windows recovery checklist](WINDOWS11_RECOVERY_STATUS.md)
records the failed Windows 10 SSD/rebuild and the September 23/24 second
wipe/rebuild. The later recovery handoff attributes the second incident to
malformed assistant cleanup; the complete original commands and first
incident mechanism have not been established from surviving evidence. Do
not assume a single Codex bug or an upstream patch explains both incidents.
Recovery remains closed; no new forensic access or restoration is needed.

[Current native Codex Windows isolation](https://learn.chatgpt.com/docs/windows/windows-sandbox)
documents Microsoft Execution Containers (MXC), introduced in Windows 11
24H2 build 26100.9278 / 25H2 build 26200.9278. The app can prefer MXC without
a separate disposable Windows Sandbox or administrator-approved setup on
compatible devices, but it may fall back to legacy isolation. Native
[permission profiles](https://learn.chatgpt.com/docs/permissions) are beta;
their filesystem/network enforcement applies to sandboxed commands, not
all MCP, plugins, browser or computer-control authority. MXC permits host
loopback with managed networking; deny-read globs are process-start
snapshots. Effective mode, roots and network policy matter.

This is the leading prospective simpler local option, not approved local
host execution or proof of compatibility on Anthony's current machine.
If a genuine Windows-specific milestone needs it, propose a separately
approved small evaluation: confirm exact host build/native app/version and
effective MXC (not assumed fallback); use an independent disposable fixture
checkout with dummy outside-workspace sentinels, no production, private
network, credentials or broad filesystem access. Verify intended writes,
denied outside writes/reads using harmless fixtures and independent
restore/recovery evidence; never reproduce destructive commands against
real files. Verify the native coordinator's actual task lifecycle. Retain
current protected Sandbox and rollback until the owner accepts the
measured alternative. No unrestricted host RDC, weakened permissions,
admin/installation changes or retirement implied. Ordinary Cloud work can
continue without this evaluation.

### Durable Sandbox Codex task recovery (Project Admin, 2026-10-06)

The active guarded CLI remains 0.166.0. The staged 0.177.3 correction and
independent-review admission remain [held under #504](https://github.com/agatte/home-hub/issues/504#issuecomment-7645156352).
Do not activate or route around the hold; native Cloud tasks do not need this
launcher or its local registry.

The established Sandbox launcher is
C:\Work\PC-Performance-Audit\.rdc-sandbox-state\Invoke-CodexProjectTask.ps1.
It forwards to the repo-owned scripts\CodexSandboxTask.ps1. The matching
run-codex.cmd uses guest-local %USERPROFILE%\.codex-homehub-rdc for live Codex
SQLite/session state and keeps only auth synchronization plus task registry/
evidence on the host-backed .rdc-sandbox-state mapping. Windows Sandbox preserves
the guest profile across an in-guest restart; a full close/relaunch is disposable
and is not claimed as exact-thread-resumable. The runner sets Git safe.directory
to the validated task worktree only and does not require codex on ordinary PATH. It deliberately
uses native C:\Tools\Git\cmd instead of the historical git-shim, which changes
Sandbox SAC policy temporarily; that shim must not be invoked by Codex. This remains
Sandbox-only; real-host RDC is never a fallback.

**Active Git ingress correction — 2026-12-04 ([#642](https://github.com/agatte/home-hub/pull/642)):** For participating HomeHub linked worktrees, use the normal launcher without manually changing inherited Git settings. Start/Resume now accept only the exact single `GIT_CONFIG_COUNT=1`, `GIT_CONFIG_KEY_0=safe.directory`, `GIT_CONFIG_VALUE_0` triplet (or no Git variables), discard its value during admission/dispatch and restore the caller environment afterward. Other Git settings in this scope are refused without normalization; nonparticipating workspaces retain existing behavior. Worker still requires the original clean Git environment and all path, registration, queue and lifecycle checks. Never broaden the exception, log the value or weaken the guard. On recurrence, inspect effective script identity, variable names/shape and registry/liveness before retrying; do not assume an old launcher is current.

The reviewed script was installed with owner approval, leaving the dirty main checkout's HEAD, unrelated files and wrapper unchanged. Exact merged commit `1c35f5ef7adad24fbd52f0c997a41a826b225825`; installed script blob `458c11e6485b26f46ab7206992410a34acbc41f3`. Both pre/post-merge CI passed, Windows regression tests 38 passed plus 56 subtests, independent review found no blocker. Actual Start with the inherited triplet present before and after completed task `fd71a2bdefbe461583b65b90c4b325ba` without caller normalization; see [#504 witness and recovery evidence](https://github.com/agatte/home-hub/issues/504#issuecomment-7414882512) and [rollback checkpoint](https://github.com/agatte/home-hub/issues/504#issuecomment-7414771035). Resume is offline-tested, not live re-witnessed; injector identity and interrupted removal fault injection remain unverified. No new host/credential/security settings or production changes. Any subsequent safety-sensitive launcher activation requires its own approval; this checkpoint is not a blanket grant.

To start a task, place the prompt under Sandbox $env:TEMP. Run from the live
Sandbox (replace angle-bracket placeholders):

    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Work\PC-Performance-Audit\.rdc-sandbox-state\Invoke-CodexProjectTask.ps1" -WorkDir "C:\Work\home-hub-project\main" -PromptFile "<Sandbox TEMP prompt>" -Mode Write

Read mode is ephemeral for scouting; Write mode persists the thread.
Optional -Model and -Effort configure the per-task request. The owner-approved
[#645](https://github.com/agatte/home-hub/pull/645) engine and Start wrapper
are active with CLI 0.166.0; e.g. append -Model gpt-6.2-sol -Effort medium.
Allowed effort values: low, medium, high, xhigh, max (use only supported
combinations); omitted/blank retains CLI default. Exact-thread Resume uses
stored settings, not a new choice; legacy records lack explicit effort.
See [admin hub](PROJECT_ADMIN_HUB.md) for model routing, evidence and limits.
Installed engine blob 9318ba8e1e778460a8c1fc377a563431117eb281; wrapper
SHA256 C72DEDB4143CE9F90CDF1CDFA1E7DE108A753AA9B18E69C3D4265FCE1E0EC7C2.
Rollback and activation details: [#504](https://github.com/agatte/home-hub/issues/504#issuecomment-7418386039).
The initial cross-directory wrapper replacement failed; the intact original
was verified and a same-directory atomic replacement succeeded after a
fixture test. No permissions or lifecycle guards changed. Preserve the
original CLI and both exact launcher backups; no broad main sync or cleanup.
The starter returns task_id after
detaching its worker. Do not use the RDC output-process PID as a completion
signal. The task registry is under:
C:\Work\PC-Performance-Audit\.rdc-sandbox-state\codex-runs\<task-id>\.
It stores task.json (prompt hash, workdir, starting HEAD/status), prompt copies,
state.json (PID/start, thread, state), per-attempt JSONL events, stderr, result
and Git postflight, and last-message.txt when produced. Stored prompts/logs
are local task data; never include secrets or archive them publicly.

Recovery after chat/RDC loss or an in-guest Windows Sandbox restart:

1. Enumerate live RDC devices and identify Sandbox from WDAGUtilityAccount
   plus C:\Work. Never reuse a stale device UUID or use the real-host controller.
2. From that Sandbox invoke repo scripts\CodexSandboxTask.ps1 with
   -Action List, or -Action Status -TaskId <32-hex-task-id>, with the same
   PowerShell -NoProfile -ExecutionPolicy Bypass -File invocation form.
   Inspect registry state and logs, not the original RDC output handle.
3. If worker_alive is true, observe it; never spawn a duplicate. If completed,
   consume last-message.txt and verify saved Git postflight against live Git.
4. If the worker and possible Codex child/orphan processes are proven dead,
   and a non-ephemeral exact thread ID exists, use -Action Resume -TaskId <id>
   -VerifiedNoCodexProcess. Resume uses the saved thread, not --last, and
   checks returned identity. Only affirm this flag after process-tree checks.
5. If exact resume is impossible, including after a full Sandbox close/relaunch
   that discarded the guest-local Codex home, preserve partial edits and registry
   logs, explicitly supersede the old task with -Action Supersede -TaskId <id>
   -VerifiedNoCodexProcess -Reason <specific-reason>, and only then consider a
   replacement. Uncertain liveness is a stop condition, not a second worker.

The engine guards against two unresolved Write tasks on one workdir. Sandbox
ExecutionPolicy Bypass here does not change real-host policy or grant additional
machine, service, production, or credential authority.

**Acceptance exercise — 2026-10-06:** Live Sandbox was rediscovered as
WDAGUtilityAccount with C:\Work, not a remembered device UUID. A non-ephemeral
no-edit Codex task was detached from its original RDC output handle, then a
separate control step recovered the same worker (PID 8160; no duplicate),
persistent thread 01a11477-de7b-7903-884f-f357eb531744, and ultimately the
saved last-message.txt marker PROBE_RECOVERY_OK. Task ID:
cbc28c4c562f477d90a3f7a029742dcb. The one attempt exited zero, with
identical Git HEAD/status before and after (aac2dc638635c628560e68d883a068a072da7ad6).
At the time of the recovery probe the repo source and runner changes were
uncommitted; no production or device operation occurred.

Two earlier startup test artifacts remain preserved: a partial staging
failure under codex-runs\_startup-failures and a failed pre-thread task
df29b8b83ebe47fb95006983670b93d4 explicitly marked superseded after
process inspection. Those exposed and fixed PowerShell 5.1 native stderr
warning escalation and an invalid atomic JSON replacement backup path.
The final Codex agent could not get its *internal* git branch commands to
return quickly and reported the branch unavailable; the independent Git
snapshots confirmed master. Treat slow/internal Codex shell execution as a
separate future diagnostic, not as a missing task/thread/result. At this earlier checkpoint, a full Sandbox restart and forcibly interrupted-
thread resume had not yet been performed. The PR #329 acceptance exercise below
supersedes that gap.

**Follow-up Codex native-Git validation — 2026-10-06:** Inspection of the
legacy git-sac-wrapper.ps1 showed it temporarily changes Sandbox SAC policy.
It has **not** been edited or invoked for this fix. The current run-codex.cmd
removes git-shim from its PATH prefix and uses C:\Tools\Git\cmd directly,
with the selected worktree-specific safe.directory. A new no-edit Read task
(2c6fea68aa4e441aa0082c378f806f1c) exited zero, reported Git branch
master, and saved GIT_NATIVE_PROBE_OK in last-message.txt. This also resolves
the earlier Codex-internal git-command timeout in the tested case. The repo
engine additionally records per-attempt launcher stdout/stderr and holds
exclusive task/workdir file locks while Write workers run. PowerShell parsing passed. At this earlier checkpoint, intentional forced
termination and Sandbox restart were not yet tested.

**PR #329 recovery acceptance — 2026-10-07:** The lost-RDC-handle path was
retested with durable no-edit task `e687a0f04fbb4d129d8bcaa6f1e74f2a`.
After ignoring its launcher handle, a fresh control step rediscovered it only
from `codex-runs`, recovered thread
`01a1149c-98fa-7ec1-a6db-d98c2bfa789c`, and consumed the completed
`RECOVERY_HANDLE_PROBE_OK` result with exit code 0.

A first restart probe exposed a real design failure: putting live Codex SQLite
state under the host-mapped `.rdc-sandbox-state\codex-home` left the persisted
thread ID intact but exact resume failed with `list_turns is not supported yet`,
and `migrate-rollouts` then hit SQLite disk-I/O error 8714 on the mapped
`state_5.sqlite`. That failed task (`6ed9407ad6be4b0eb4442897b3e19f95`)
and all attempt evidence remain preserved; no cleanup was used to hide it.

The accepted fix keeps live Codex SQLite/session state in guest-local
`%USERPROFILE%\.codex-homehub-rdc` while task registry/evidence and auth remain
host-backed. Final restart task `5b2b00e094f646a9bdd4c765510afea8`
was rediscovered from the registry with worker PID 2096 and thread
`01a114a6-230c-78e3-9254-32dbb38d24a0`; a second Write launch in the same
worktree exited 1 and the original worker/thread remained unchanged. While that
worker was deliberately sleeping, `Restart-Computer -Force` rebooted the
Sandbox. A newly booted `WDAGUtilityAccount` Sandbox retained the guest-local
Codex home, reported the saved task as `interrupted-or-unverified` with no live
worker, and a process inspection found no Codex/task process. `-Action Resume
-VerifiedNoCodexProcess` launched attempt 2 with the exact persisted thread ID.
The resumed event stream began with the same `thread.started` UUID, exited 0,
and saved `SANDBOX_RESTART_RECOVERY_OK`, the expected branch, and
`NO_EDITS=TRUE`. Git postflight retained HEAD
`d47defc517c4250c21e420aace3fb60a4661eb09` and only the two candidate edits
that already existed before the probe. This proves in-guest restart recovery;
a full Windows Sandbox close/relaunch remains intentionally outside the exact-
thread contract because that lifecycle discards guest-local state.

For destructive operations, prove the exact path first; for Git/worktrees, also prove registration, cleanliness, ancestry/unique-state as applicable. Prefer the narrowest native operation over recursive/broad deletion and retain before/after or rollback evidence sufficient to show what changed and what was preserved. Worktree removal remains subject to the stricter `Safe-RemoveGitWorktree.ps1` rule below.

The canonical checkout moved from
`C:\Users\antho\Desktop\home-hub` on 2026-08-18. Windows agent launchers now
derive the checkout root from their own location, and the
`Home Hub Agent Supervisor` Scheduled Task has been re-registered against the
new `main` path.

## Project-adjacent machine state

Not every Home Hub-related path belongs inside the workspace. Keep these outside
unless a separate recovery explicitly covers them:

- The historical Windows 10 backup path was `C:\Users\antho\HomeHubBackups`.
  It is **not present** on the rebuilt Windows 11 machine. The old Windows
  restic layer was classified during recovery as unrecoverable historical
  infrastructure; do not recreate its secrets or task configuration from stale
  documentation. Any future offsite backup design is new infrastructure.
- `%LOCALAPPDATA%\home-hub` — installed Windows runtime launchers for the
  unified supervisor.
- `%LOCALAPPDATA%\HomeHub` — installed PyInstaller desktop-notifier runtime.
  `HomeHubNotifier.exe` is owned by the separate `Home Hub Desktop Notifier`
  At-Logon Scheduled Task because PyQt6 must run on the GUI main thread rather
  than inside the supervisor's thread-per-agent model.
- `main\.agents\skills\deploy-home\SKILL.md` — current repo-local deployment
  procedure. The old user-global `%USERPROFILE%\.codex\skills\deploy-home`
  location is not present on this rebuild.
- `%USERPROFILE%\.ssh` — user-global SSH configuration and keys. The
  existing Home Hub key remains valid. On this Windows 11 rebuild, use
  `C:\Program Files\Git\usr\bin\ssh.exe` for Home Hub SSH/deployment;
  the inbox `C:\Windows\System32\OpenSSH\ssh.exe` currently exits 255
  before connecting.
- Windows Scheduled Tasks and environment variables — machine configuration,
  not repository content. On the rebuilt Windows 11 machine the user-level
  `HOME_HUB_URL=http://192.168.86.210:8000` setting is required by the repo
  `home-hub` MCP registration so `backend.mcp_server` targets Latitude rather
  than its localhost fallback. This URL is not a secret; do not recreate an
  old `HOME_HUB_API_KEY` unless a current authenticated path actually requires
  one. Windows user-environment changes are inherited only by **newly launched**
  processes. After changing `HOME_HUB_URL`, restart the local MCP host,
  terminal, editor, Claude/Codex session, or other developer process that will
  launch `backend.mcp_server`; a Windows reboot is not required. Verify from a
  fresh process by checking that `backend.mcp_server.BASE_URL` resolves to
  Latitude and that at least one live MCP call such as `get_health()` succeeds.

Do not assume historical machine-local debris (including the old root file named
`=`) still exists. If encountered, preserve unrelated files until explicitly
classified rather than staging or deleting them casually.

## Recovery completion gate

Do **not** declare a Windows/Home Hub rebuild or recovery complete merely because
Git is clean, the Scheduled Task exists, or the supervisor processes are
running. A closeout must cross-check all three sources of authority:

1. `docs/WINDOWS11_RECOVERY_STATUS.md` for the current recovery checklist and
   evidence;
2. the **Historical migration status** section below for migration-era
   machine/workspace surfaces that may have fallen out of newer checklists; and
3. `docs/PROJECT_SPEC.md` for current project-adjacent Windows requirements.

At minimum, verify the canonical checkout/worktree state, both tracked dependency
layers, the unified supervisor and backend agent-health report, the separate
Desktop Notifier installation/task and WebSocket connection, the ChatGPT
snapshot helper with a **real canonical dirty-tree snapshot**, the Home Hub MCP
target from a fresh process, the supported SSH/deployment path, and every
machine-local component that is either intentionally retained or explicitly
retired. Restoring tracked source alone is insufficient: Scheduled Tasks,
`%LOCALAPPDATA%` runtimes, environment variables, SSH configuration, and other
user-global state require behavioral verification after an OS rebuild.

If an older component has been intentionally superseded or retired, record that
disposition rather than recreating it. If evidence is incomplete, leave recovery
open.

## Windows PC-agent runtime

The unified `Home Hub Agent Supervisor` Scheduled Task is the only permanent
Windows Home Hub **agent** task. The separate `Home Hub Desktop Notifier`
At-Logon task is also supported and permanent, but it is a GUI surface rather
than a supervisor agent because PyQt6 must own the GUI main thread. Do not delete
the notifier merely because the supervisor is described as the only permanent
agent task.

On the rebuilt Windows 11 machine the supervisor starts 30 seconds after Anthony
logs on and has a 5-minute watchdog trigger. Its installed task action is:

```text
C:\Windows\System32\wscript.exe
"C:\Users\Anthony\AppData\Local\home-hub\start-supervisor-hidden.vbs"
```

with [witnessed working directory](https://github.com/agatte/home-hub/issues/674#issuecomment-7662609520):

```text
D:\HomeHub-Data\workspace\main
```

The installed VBS calls
`%LOCALAPPDATA%\home-hub\start-supervisor.ps1`, which sets the canonical
project root and launches
`main\.venv\Scripts\pythonw.exe -m backend.services.pc_agent.supervisor`.
The venv launcher currently resolves to the installed Python 3.13 runtime. Do
not hard-code the historical `C:\Python313\pythonw.exe` path.

A Windows rebuild is not complete after installing `requirements.txt` alone.
The desktop supervisor also depends on the tracked Windows-only layer:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-desktop.txt
```

`requirements-desktop.txt` supplies the WinRT GSMTC packages used by browser
Watching detection and PyQt6 for desktop-only UI/notifier surfaces. On the
2026-09-21 recovery audit this entire layer was found missing even though the
supervisor process itself was healthy, which left every desktop browser playback
probe reporting `unavailable`. Verify imports/package health rather than treating
a running supervisor as proof that desktop dependencies are complete.

The Scheduled Task may show `Ready` even while its detached supervisor process
is healthy and running; verify the process identity and backend agent-health
report rather than treating task status alone as runtime health.

Do not recycle the Windows supervisor casually. When a restart is explicitly
authorized, prefer `scripts/restart-agents.ps1`, which snapshots native process
identities and verifies the replacement health report. On 2026-08-30 a
non-elevated shell hit `Access is denied` while that script attempted to manage
the Scheduled Task ACL; the task remained enabled/`Ready` and the old supervisor
remained live. Treat that as a permission boundary: re-inspect task/process
state and use an authorized/elevated recovery path rather than assuming the task
changed or falling back to an unverified PID-only kill. During the same 2026-08-30 deployment, a later exact-identity recycle succeeded without modifying the Scheduled Task; success was accepted only after backend agent health reported the replacement supervisor identity.

When reading UTF-8 logs from Windows PowerShell 5.1, use `-Encoding UTF8`, for
example:

```powershell
Get-Content .\logs\supervisor.log -Encoding UTF8 -Tail 80
```

Without the explicit encoding, characters such as em dashes and arrows may
display as mojibake even when the log file itself is valid UTF-8.

## ChatGPT snapshot helper

Repository files:

```text
main\
├── Create ChatGPT Snapshot.cmd
└── scripts\
    └── create-chatgpt-snapshot.ps1
```

Double-click `Create ChatGPT Snapshot.cmd` to create a ZIP in sibling
`snapshots\`.

The snapshot script:

- derives all paths from its own repository location;
- includes Git-tracked files plus allowlisted untracked source/docs/config;
- records branch, HEAD, Git status, and diff stats in
  `SNAPSHOT_MANIFEST.txt`;
- excludes `.env`/secret material, private keys, databases, logs, caches,
  dependency/build trees, the tracked ambient-audio and static 3D binary asset
  trees, nested archives, files over 25 MB, `.git`, and the unrelated root file
  named `=`;
- does not modify project files;
- opens `snapshots\` and copies the resulting ZIP path to the clipboard.

Snapshots transfer current source context to ChatGPT. They are not backups and
must not contain production data or secrets.

After a Windows rebuild, migration, or material snapshot-helper change, file
presence is not enough to call this workflow recovered. Run the helper from the
canonical `main` checkout while the working tree contains representative dirty
tracked changes and at least one allowlisted untracked source/docs/config file.
Inspect the resulting ZIP and require all of the following before closeout:

- `SNAPSHOT_MANIFEST.txt` records the correct branch, HEAD, Git status, and
  dirty-file context;
- allowlisted untracked source is actually present in the ZIP, not merely named
  in the manifest;
- real `.env` files, private keys, databases, logs, `.git`, caches, and other
  excluded runtime/secret material are absent (`.env.example` is expected and
  allowed);
- the helper exits successfully even when Git emits ordinary Windows
  line-ending advisories; and
- any test snapshot is removed afterward so recovery validation does not become
  permanent clutter.

## Supported Sandbox-native test route (#504)

Use the **existing protected Windows Sandbox** (`WDAGUtilityAccount`, mapped `C:\Work`) for focused local checks. Verify the exact checkout, Git status, available binaries, and Codex registry before any change. This route does **not** require global PATH changes, package installation, script-policy changes, or real-host access. Run from the intended HomeHub checkout (not automatically from the dirty `main`).

```powershell
Set-Location 'C:\Work\home-hub-project\worktrees\<owned-clean-checkout>'
$env:APP_ENV = 'testing'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
& 'C:\Work\home-hub-project\main\.venv\Scripts\python.exe' -B -m pytest tests/test_ci_change_scope.py -q -p no:cacheprovider --disable-warnings --maxfail=1
& 'C:\Work\PC-Performance-Audit\.rdc-sandbox-state\node\node.exe' --check frontend-svelte/tests/unit/quietAtlasControlDeepLinks.test.js
```

These are **examples**, not a requirement to create a new checkout. On November 8, 2026, both commands passed in the existing #504 Sandbox docs checkout: pytest **20 passed plus 30 subtests**, and Node syntax exit **0**, with no untracked project files afterward. The Python interpreter was **3.13.15** and the guest-local Node binary **v24.21.0** at that observation. Check existence/version before reuse after a Sandbox restart; never assume a `python`, `codex` or `ruff` command is globally available. Python's interpreter in `main\.venv` supplies dependencies but the selected checkout supplies the test source; verify imports for cross-checkout safety.

The repo-owned Codex task engine also supplies these exact paths automatically for admitted HomeHub tasks (including exact-thread resume), and prepends the existing Python executable directory only to the individual worker process when the executable exists. No other project, user/machine PATH, Git admission rule, credential state or task lifecycle is changed. Explicit executable invocation remains preferred. A missing tool is not an installation request; preserve the exact failure and use authorized CI fallback. Confirm the active Sandbox engine contains the reviewed change before claiming operational acceptance; source integration alone is not activation.

These smoke checks do **not** substitute for full backend safety regression, Svelte type/unit/build checks, browser/device acceptance or Linux behavior. If the existing dependencies are unavailable or Windows binary policy blocks a local command, record the precise blocker and rely on the **already-supported GitHub Linux PR CI** for full verification; do not launch an open-ended toolchain, Defender or host-security remediation. For actual frontend changes, CI runs Svelte checks, Vitest and production build; for shared/backend/CI/unknown changes and on `master`, preserve conservative full-suite checks. See [standard delivery loop](PROJECT_ADMIN_HUB.md#standard-change-delivery-loop-504-adopted-throughput-validation-pending) and [Check workflow](../.github/workflows/check.yml).

## Worktrees

### Sandbox worktree-retirement policy (#504; owner-activated, per-target approval required)

The implementation and lifecycle tests merged in [PR #508](https://github.com/agatte/home-hub/pull/508) (`b12a6e0e`); the follow-up [PR #509](https://github.com/agatte/home-hub/pull/509) (`faa6b750`) restored successful full `master` CI. The reviewed launcher was separately installed at the actual protected Sandbox entrypoint and verified through no-edit Read/Write, child-workdir, lifecycle-lock exclusion and interrupted-task exact-thread Resume probes. Issue [#504](https://github.com/agatte/home-hub/issues/504) contains dated acceptance evidence, **not** permission to remove a worktree. At that original implementation checkpoint, no live retirement had yet been authorized or executed; the later approved pilot retirement is recorded below.

The real-host `C:\RecoveryTools\Safe-RemoveGitWorktree.ps1` guard remains mandatory on the real host. The separate, narrowly scoped **Sandbox-only policy** is owner-activated; it does not replace that host procedure or grant blanket deletion authority.

#### Activation record and mandatory separate target approvals

The reviewed policy wording was merged in [PR #510](https://github.com/agatte/home-hub/pull/510) as `1e4ac6db1ae22ac0126bbc6e526ec4b55c3a38ee` with successful [post-merge full CI](https://github.com/agatte/home-hub/actions/runs/42432306306). On 2026-11-08, the owner then **separately approved policy activation**, explicitly recorded in [#504's activation decision](https://github.com/agatte/home-hub/issues/504#issuecomment-6717817509). Both governance requirements are satisfied. The earlier merge alone did **not** activate the policy. The first target-specific approval and completed retirement are documented below; policy activation alone approves no other target. Operators must confirm the current canonical text is aligned and obtain fresh, distinct target-scoped authorization before any apply, remote read, ref update or removal; uncertainty is a stop condition.

#### First guarded single-target retirement — November 8, 2026

After separate owner authorization for the exact target, including an operator Resource Monitor check reporting no associated host handles, the reviewed Sandbox guard ran once with `--apply --verify-remote` for `C:\Work\home-hub-project\worktrees\ci-pr-merge-scope-504-20261106` (branch `work/504-pr-merge-scope-20261106`, HEAD `c7ed184fb0e29baa82d144dadce93b173b826132`, verified master `aa9305143e5331ecbeb7b3ee6f18e6817aed2719`). The guard returned exit 0 and used only native Git worktree removal without force. [Approval, output and independent postflight](https://github.com/agatte/home-hub/issues/504#issuecomment-6725057403).

Independent postflight found the target directory and registration absent (166 remaining registrations, previously 167), the original Git branch preserved at its exact HEAD, and the unrelated Sandbox `main` checkout unchanged at `41f8a1d1f78587b39a3c753c0933cb931c0ef936` with three preexisting tracked edits. No branch deletion, broad cleanup or other worktree retirement was authorized. The host no-handles report and guest process checks were point-in-time evidence, not a permanent guarantee against concurrent writers. Each subsequent target requires its own approval, verification and guard execution.

Under the activated policy, a **separately approved single exact-target** operation may use `scripts/safe_retire_worktree.py` only inside the verified protected Windows Sandbox as `WDAGUtilityAccount`, for direct children of `C:\Work\home-hub-project\worktrees`. Username alone does not prove the active protected Sandbox mapping. The real-host guard remains mandatory on the real host; generic host C: access, direct deletion and broad cleanup remain prohibited.

Each target needs fresh, documented preflight and explicit owner approval covering all four safeguards:

1. **Exact Git/filesystem identity.** Check ancestors and tree for reparse points; the linked worktree registration/admin backlink and branch; clean tracked, submodule, index/hidden flags, untracked and ignored-cache inventory; unique state; exact HEAD and ancestry to current master. Preserve dirty `main` and every other worktree—no incidental reset, stash, fast-forward or overwrite.
2. **Operator and lifecycle quiescence.** Inspect global task metadata, including Read/Write, queued, stale, interrupted, older failed target/child tasks and historical aliases; independently inspect live worker/process trees, older launcher copies, direct Codex/Git, editors and real-host writers. The shared lifecycle lock protects *cooperating* launchers only. A stale or uncertain writer is a stop condition, even if the task registry is all terminal.
3. **Fresh remote authority.** Confirm exact GitHub `master` versus local `origin/master`. The helper never fetches. Obtain **separate authorization** for any needed fetch-only ref alignment and for the read-only `git ls-remote origin refs/heads/master` used by `--verify-remote`; reject mismatch or network/credential surprises. Offline dry-run is not current remote evidence.
4. **Exact apply and postflight.** Obtain a distinct owner decision naming target, expected HEAD/branch/master, approved remote read and explicit `--apply --verify-remote` arguments. The guard repeats registration, registry and full preflight under an exclusive target lifecycle lock; its only destructive step is native `git worktree remove <exact-target>` without force. Verify target/registration gone, branch unchanged and other registrations/main snapshot preserved. On refusal, timeout, unknown result or failed postflight, stop—no automatic cleanup, retry or rollback.

The protocol is **cooperative, not an OS security boundary**. It cannot exclude manual/legacy Git writers, malicious path swaps, alias history or concurrent real-host edits. A green test suite or another worktree's clean state does not establish a new candidate's safety. Policy activation did **not** preapprove the historical pilot `ci-pr-merge-scope-504-20261106`; it was later removed only under the separate documented target approval above.

#### Read-only pre-activation checkpoint — November 7, 2026

A metadata-only registry audit found **610 terminal tasks** (579 completed, 30 failed, 1 superseded), none unresolved/malformed and no noncanonical path spellings. Historical paths also include staging, snapshot and guest-profile locations outside registered worktrees; they cannot conclusively rule out all old aliases. A Sandbox process snapshot showed zero Codex workers, Git or recognized editors, not proof of ongoing or real-host quiescence.

The proposed pilot remained registered/clean at `c7ed184fb0e29baa82d144dadce93b173b826132` (`work/504-pr-merge-scope-20261106`), with one completed target task, no failed/unresolved target records, 998 ordinary tracked entries, zero hidden index flags/untracked items and ten known ignored cache entries. The reviewed helper passed a local **offline dry-run** (`apply=false`, `remote_verified=false`), and no worktree was removed. There were 167 registered worktrees, including two prunable and 36 detached; none is automatically eligible for retirement.

**At this November 7 checkpoint, remote freshness remained open:** Sandbox local `origin/master=b12a6e0e` lagged GitHub `master=faa6b750`; no fetch or remote query was done. These observations are dated and must be repeated before each target operation.

The helper defaults to dry-run. It uses existing Windows Python 3.13 and native
`C:\Tools\Git\cmd\git.exe`, with no install, fetch, force, prune, cache cleanup,
branch deletion or raw filesystem deletion. Each Git subprocess passes a
per-command safe.directory for the mapped checkout, without changing global
or repository Git configuration. It refuses:

- Any account other than Windows guest `WDAGUtilityAccount`, any target outside
  a direct child of `C:\Work\home-hub-project\worktrees`, main, project root,
  child paths, traversal, alternate drives and noncanonical paths.
- Reparse points/junctions/symlinks in target ancestry or tree, malformed/non-file
  `.git`, linked admin directory outside main's `.git\worktrees`, broken backlink,
  wrong common directory/root, or missing/duplicate/locked/prunable/detached or
  mismatched target registration.
- Dirty tracked/submodule state, any `assume-unchanged`/`skip-worktree`
  (including sparse-checkout) index flags, or any untracked content. All
  `git ls-files -v -z` tracked entries must have the ordinary `H` tag;
  unfamiliar flags or malformed output fail closed. Ignored files must
  match exact generated CPython 3.13 `__pycache__` filenames, pytest cache
  metadata/known cache entries, or Ruff cache metadata/version/numeric entries.
  This is a path whitelist, not content authentication. Unknown ignored files,
  including secrets and other versions/layouts, fail closed; no contents are read.
- Missing/malformed task registry or any global task in an active, queued,
  unverified or unknown state. Historical `failed` tasks outside the exact target
  and its lexical descendants are terminal; failed target/descendant tasks block.
  This is not proof that an unrelated failed task did not use an old path alias;
  operator review and quiescence are still required before live removal.
  Only task/state metadata is read, never prompts, logs, credentials or guest
  Codex databases. The proposed apply holds the shared root-worktree lifecycle
  key with Windows FileShare.None; a missing individual lock file is opened or
  created without creating lock directories. Malformed records also block.
- Missing exact lowercase 40hex `--expected-head` / `--expected-master`, wrong
  `--expected-branch`, local `origin/master` mismatch, or HEAD not an ancestor of
  that master. Squash/rebase-equivalent work is not sufficient proof.

Offline dry-run demonstrates **local ancestry only**. It never claims stale
`origin/master` is updated remote evidence. Apply also requires `--verify-remote`,
which performs a separately authorized read-only `git ls-remote origin
refs/heads/master` and demands that exact expected master. It never fetches or
advances local refs; stale local refs stop for a separately approved update.
The remote query uses existing Git configuration; no credential configuration
changes or interactive prompts are allowed. Do not use this option under a
no-network/no-credential-access task. At the historical pre-activation checkpoint, no network option was exercised.

Illustrative offline command after review (replace placeholders):

```powershell
& C:\Work\home-hub-project\main\.venv\Scripts\python.exe scripts\safe_retire_worktree.py 'C:\Work\home-hub-project\worktrees\<name>' --expected-head <40hex> --expected-branch <branch> --expected-master <40hex>
```

For any future separately approved target, `--apply` and `--verify-remote`
are both required. The original design checkpoint preserved
`ci-pr-merge-scope-504-20261106` at
`c7ed184fb0e29baa82d144dadce93b173b826132`, branch
`work/504-pr-merge-scope-20261106`; its later approved removal is documented above.

Before the sole destructive command, the helper repeats registry and full
target/main/registration preflight. It calls **only** native `git worktree remove
<exact-target>`, without force. If Git refuses (including ignored caches), stop
and retain the blocker; never auto-clean or force. Git failure/timeout can leave
uncertain partial state: inspect read-only before new authorization, never retry
or repair automatically.

After success it requires target path/registration absent, branch still at exact
expected HEAD, all other registration records unchanged, and main tracked/
untracked status plus listed-file size/mtime/inode metadata unchanged. It prints
sanitized phase/target/ref evidence and snapshot digests; retain stdout and exit
status in a separately approved operator evidence location. No file contents or
Git stderr are printed. Postflight failure stops without rollback; source can be
recovered from the preserved branch only under a new reviewed action. Ignored
generated cache bytes are not backed up or recoverable.

Safety review limits: this is a cooperative local guard, not an OS security
boundary. Protected mappings remain the boundary; guest username does not prove
the active WSB hash. The proposed lifecycle lease excludes cooperating Read/Write
launchers and workers, but not arbitrary editors/Git commands or legacy launchers. All target
users must be quiescent. Remote refs, filesystem paths and registrations can race
after checks. Metadata/status comparison detects ordinary main edits without
reading secrets; it cannot prove byte identity against same-size/restored-mtime
edits or verify untouched bytes throughout every other worktree. The only destructive operation is native Git's target removal; the helper
may also create a file in the existing Codex lock directory. Preservation
against concurrent or malicious writers is not guaranteed. Trusted Git executable/configuration and a
quiet environment are prerequisites. The original exact-workdir Write lease had
a P2 child-workdir/Read launch race; the local interlock proposal below addresses
cooperating launchers only. Operator quiescence and reviewed, verified launcher
rollout were required before first live use. At this original design checkpoint,
the pilot remained unexecuted and destructive and remote tests were mocked;
its later supervised retirement is documented above.

Local validation uses `unittest` with mocked filesystem/registry/remote/removal,
Ruff, in-memory Python compilation and `git diff --check`. No real
worktree, branch, cache or registration was removed by the initial design task.
This initial 2026-11-06 snapshot predates the reviewed PR #508 publication;
the newer exact-head status and acceptance gates are stated above.

Local proposal verification (2026-11-06, base
`0787b5e794827a1ff55b31db50a3bf9b38abda58`, branch
`work/504-sandbox-worktree-guard-20261106`): 23 offline unit tests passed using
the existing main venv Python; Ruff passed for the helper and its tests.
Tests cover path/link rejection, registration/admin anomalies, hidden
index flags, tracked/untracked and ignored state, SHA/branch/ancestry and
remote mismatch, nested Codex workdir registry states, lease API contract,
preflight races, dry-run, native refusal, and postflight
registration/branch/main changes. Windows API calls, network and
all destructive boundaries were mocked. A later supervising, real-target
DRY-RUN completed successfully without a removal or remote query. An initial
attempt correctly refused the host-mapped Git checkout until per-command
safe.directory was added; no Git global setting or credential was changed.

#### Local shared-worktree lifecycle interlock proposal (PR #508 follow-up)

Initially an uncommitted follow-up based on `20a1573ad8fce69184388ec03ecf78c115a3cac3`
on 2026-11-06; since 2026-11-07 it is published at PR #508 head
`5771ee638b82b78130c04168ceb3736e58a5df90`. The initial implementation
task itself performed no remote operation, live apply or worktree removal.
At the original PR-review checkpoint, the effective Sandbox entrypoint still
hardcoded the older `C:\Work\home-hub-project\main\scripts\CodexSandboxTask.ps1`;
a GitHub PR merge alone did not update it. The subsequently verified effective
launcher and live first-retirement acceptance are recorded above and in #504.

Both implementations use the existing, required `codex-run-locks` directory and
`lifecycle-<sha256>.lock`, hashing UTF-8 lowercase Windows-normalized absolute
root `c:\work\home-hub-project\worktrees\<name>`. Only ASCII-named direct
Sandbox siblings participate. Root and child workdirs share a case-insensitive
key. Every accepted workspace path, including main, OSRS, audit and TEMP, must
use an absolute ASCII C: spelling with canonical components: UNC/device paths,
ADS, short-name tildes, Unicode, dot traversal, duplicate/trailing separators,
trailing dots/spaces and reserved device components are refused before path I/O.
After allowed-root validation, all ancestors are inspected from volume root
down for reparse points before leaf existence checks or lifecycle classification.
Other permitted Sandbox locations omit the lifecycle lease only after these checks. Missing sibling roots cannot silently
fall back to that behavior. Missing/access-denied paths, reparse ancestry,
invalid names, missing registrations, nested repositories and wrong Git
common/root directories fail closed. No lifecycle directory is auto-created.
Participating launcher validation refuses inherited `GIT_*` variables to prevent
repository redirection; use a clean launcher environment.

Start and Resume acquire `FileAccess.Read` / `FileShare.Read` before target
validation, snapshots, queued-record writes or worker spawn, releasing in
`finally`. Worker independently acquires the same shared handle in both modes
before task-exclusive and legacy Write-workdir-exclusive handles. Acquisition
is immediate/nonblocking, in that order, with no wait/retry cycle. Worker reloads
state.json under the task lock and requires both queued status and the exact
launch generation token before marking running. Start and every Resume mint a
new token; delayed workers from older attempts and legacy tokenless queued
records fail closed. Resume and Supersede acquire the same task-exclusive lock
before reading or changing state. Supersede takes only that lock; Resume takes
lifecycle then task. Resume releases task ownership after persisting the token
and before spawning; a Supersede in this gap invalidates the child at admission.
There are no automatic retries or force transitions. Worker holds all handles
through Codex and postflight; an outer finally also covers initial state saves,
attempt-directory creation and failing result/postflight writes. After acquisition, every path verifies workdir
existence, exact registration, Git top-level and common directory. Worker cannot
mark `running` or invoke Codex before admission, including exact-thread Resume.

Retirement holds `ReadWrite` / `FileShare.None` through validation, repeated
registry/preflight, native removal and postflight. Registry is checked under
exclusive ownership and again before final full preflight. Cooperating launchers
cannot queue target tasks during this interval. Global queued, running,
unverified, or unknown task states block retirement regardless of workdir.
Historical `failed` records are terminal **only when their lexical workdirs
are outside the exact target and descendants**; failed target/child records
remain blockers for possible unique work. The live registry previously contained
30 failed task records, none lexically under the #507 pilot target, so rejecting
all failures globally would permanently prevent useful cleanup. Legacy alias
records are not canonically resolved, and a failed record outside the target
could conceal an old aliased workdir; review that historical uncertainty and
ensure all target users are quiescent before any separately approved apply.
Previously queued tasks block retirement; even if delayed or superseded out of band, a worker
cannot acquire during retirement and must reject a removed root after release.
Admission failure leaves it queued/unresolved, never falsely running. Do not
auto-resume or supersede it without existing process inspection.

Rollout gate: review/merge and separately authorized integration must establish
which script the main entrypoint actually invokes. Drain/inspect existing
workers and queued tasks, including child workdirs and Read mode. Old queued
records without generation tokens cannot be launched by the new Worker: inspect
process trees and explicitly supersede or recover through the existing gates;
never add tokens by hand or automatically retry. Verify all
Start/Resume/Worker paths use the protocol before separately authorized removal.
Older script copies, direct Codex launches, orphaned Codex children after worker
death, manual user/editor activity and uncooperative filesystem/Git writers
bypass this cooperative lock. Terminal records alone do not prove migration.
Operator quiescence, trusted lock-directory ancestry and fresh remote/target
authorization remain mandatory. Malicious concurrent path replacement is outside
this protocol. The host-only mandatory removal rule remains active.

`tests/test_codex_sandbox_lifecycle_lock.py` extracts functions using PowerShell
5.1 AST parsing without invoking the launcher or Codex. It covers case/root/child
keys, foreign locations, actual read-only registration validation, missing
workdirs, injected link/access failures and admission order. A disposable fixture
inside this worktree probes real Windows interoperability: two launcher shared
handles coexist and exclude Python exclusive acquisition; release permits later
exclusive acquisition; Python exclusive ownership excludes launcher admission;
simulated removed-registration validation fails after acquisition and releases
the handle. No real target lock or removal is used. Existing guard tests mock
all destructive/network operations.

P2 closure follow-up to independent read-only review
`1ee5635be05448d2af2043548e2283fe` (2026-11-06), originally local and
now published at `5771ee638b82b78130c04168ceb3736e58a5df90`: the alias
policy and global registry drain address P2 #1; locked state reload,
launch generation identity, serialized Resume/Supersede and exception-safe handle disposal address P2 #2. Deterministic
PowerShell fixtures execute extracted action blocks with launch/process stubs,
exercise Resume/Supersede contention and ordered transitions, reject completed,
superseded and older-generation queued workers, and check real task/lifecycle/
workdir handle release after setup/result-write failures. Reparse ancestry is
injected, without creating junctions or accessing aliased destinations.

Validation on 2026-11-06: Python 3.13.15 passed 23 guard unit tests and 10
launcher tests (33 total), including real Windows FileShare interop and task
exclusion. Ruff 0.15.10 and the Windows PowerShell 5.1.26100.9818 parser passed;
`git diff --check` passed. Fixtures never invoke the launcher entrypoint or Codex.
The initial five-file test task did not itself integrate the launcher or perform
any destructive action. The follow-up was published in PR #508 on 2026-11-07;
independent read-only reviews found no P0–P2 blockers for **review-only**
publication. Hosted Linux CI passed at exact head `5771ee638b82b78130c04168ceb3736e58a5df90`.
Neither fixture success nor GitHub review status proves effective launcher
integration or safe live removal. Reverify path-policy compatibility,
lock/generation admission, exceptional release and legacy migration before apply.
Residual TOCTOU: separate path-attribute checks are not handle-pinned
filesystem identity; hostile concurrent rename/reparse replacement
and noncooperating/legacy launchers remain outside this cooperative protocol.
A global registry scan is a conservative snapshot, not a global transaction;
new unrelated tasks can appear afterward. Target-scoped lifecycle exclusion
protects cooperating target admissions, not arbitrary registry or filesystem
writers. No live deletion-safety claim follows from fixture success.

#### Pre-merge policy and effective launcher checkpoint — 2026-11-07

[PR #508](https://github.com/agatte/home-hub/pull/508) is review-ready with full
hosted CI success at `5771ee638b82b78130c04168ceb3736e58a5df90`.
Review-ready and mergeable do **not** mean approved for policy activation,
effective launcher replacement, or any real worktree removal. Independent
read-only rollout review `72220f8286e64fe1972222581aee0b83` identified
policy language that could incorrectly imply automatic activation at merge;
the proposed `AGENTS.md` text now explicitly requires a separate
owner-approved policy-activation decision **after** verified launcher rollout.

The actual Sandbox entrypoint
`C:\Work\PC-Performance-Audit\.rdc-sandbox-state\Invoke-CodexProjectTask.ps1`
hardcodes `C:\Work\home-hub-project\main\scripts\CodexSandboxTask.ps1`.
Its current file and `origin/master` have the same old Git blob
`5d7e9d7bb3f6cef7887ccf0ae677936b16ed4403`; PR #508 proposes
`d85a12ff8dec90178fce7f063d4f05e94310656f`. A GitHub merge does not
update that effective Sandbox script. At this read-only checkpoint `main`
was `41f8a1d1`, 149 commits behind local `origin/master=0787b5e7`,
with two unrelated, dirty monitor-brightness files also changed upstream.
Do not fast-forward or overwrite them as an incidental launcher rollout.

For a future **separately authorized** narrow Sandbox script rollout, first
stop new admissions and confirm no active/queued/orphaned legacy workers.
Take a verified exact-file backup, replace only the effective `main`
launcher, verify source and destination byte hashes, then perform separately
approved disposable Start/Worker/Resume Read+Write and child-workdir tests
through the actual external entrypoint. At this checkpoint the existing
launcher SHA-256 is
`652B4681AF3155D164308454F3BB8AD9793EA6820108CAC8CDD0976B06CD8A69`;
the reviewed PR file SHA-256 is
`682E70FDF8E6EC5A0C15250EE652529D852C02F38F831A3E994B3331018DB60C`.
No replacement, backup write, integration test or rollout occurred during
this review. Any rollback also requires quiescence and task-state inspection.
Only afterward may the owner separately consider policy activation and an
exact-target removal, with fresh remote evidence and operator quiescence.

### Current registered-worktree checkpoint — 2026-10-07

The 2026-09-20 recovery-era statement below that `main` was the only registered worktree is historical, not current. The bounded Project Admin reconciliation found multiple registered task/diagnostic worktrees in the writable Sandbox project root.

Do **not** bulk-clean them. Completed-task worktrees such as `away-off-convergence-324`, `lighting-final-write-authority-323`, and `project-admin-codex-recovery-20261007` were clean at this checkpoint, but their branch tips are not necessarily ancestors of `master` because accepted work was integrated through different PR commits; any later retirement still requires exact registration, cleanliness, tree/ancestry or unique-state proof, and the guarded `Safe-RemoveGitWorktree.ps1` path. `security-containment-285-v2` was also clean with its remote branch already gone and is a likely later cleanup candidate after the same proof.

Several other worktrees are explicitly **not cleanup candidates** at this checkpoint because they contain local state: `lighting-sunrise-ownership-322` has modified backend files plus an untracked ownership test; `control-plane` has substantial untracked Project Admin/control-plane material; `publication-readiness-20261002`, `replay-capture-operator`, `replay-capture-operator-v2`, `replay-isolation`, and `security-containment-285` also contain modified/deleted/untracked evidence or diagnostics. Preserve them. Clean replay slice worktrees may be assessed later, but no worktree or branch was deleted during this reconciliation.

Canonical `main` itself was at local `dae3cd5a818ee03d8bc368f0b5cf04cbc4745774` and diverged from `origin/master` by one local commit versus five remote commits after fetch; do not reset it casually. The reconciliation therefore uses a fresh `project-admin-status-20261007` worktree based on remote `master` instead of rewriting that checkout.


Create useful worktrees as siblings of `main`, for example:

```text
D:\HomeHub-Data\workspace\worktrees\<worktree-name>
```

Before creating one, inspect `git worktree list` and the intended branch.
Preserve active work and never overwrite or clean unrelated work.

At the 2026-09-20 recovery closeout, `main` was the **only registered
worktree**. Four recovery-time checkouts were safely retired after verification
that they were clean, 7-12 commits behind `master`, and had zero unique commits:

- `ambient-ownership-279`
- `ambient-start-verify-279`
- `audio-ownership-274`
- `tts-audio-ownership-280`

Their local branch refs and matching `origin/*` branches were deliberately
preserved; only the redundant worktree directories were removed through the
guarded `C:\RecoveryTools\Safe-RemoveGitWorktree.ps1` path.

The historical `worktree-projector-kasa` is **not** registered or present on
the rebuilt machine. Pre-failure evidence identifies its single unique local
commit `a075399` as undeployed projector smart-plug hardware/configuration that
was outside the approved production slice. The current repository no longer has
the commit object; recovered worktree metadata confirms the old ref, but its
49,057-byte index is TRIM-zeroed and the recovered pack indexes are corrupt.
Current product authority still marks projector smart-outlet shutdown as
research-needed and requires a safe normal shutdown/cooling sequence first, so
do not recreate this historical experiment merely because the worktree existed.

## Historical migration status

The following describes the prior Windows 10 workspace migration completed on
2026-08-18. It is retained as historical evidence, not as a statement that every
machine-local artifact survived the later SSD failure:

- canonical checkout moved to `main`;
- obsolete registered worktrees were retired;
- dirty `physical-context-relax` work was archived during migration; the saved patch was later proven malformed, but the clean patchcheck implementation commit `819794b` is integrated in current `master`;
- obsolete playoff worktree debris was removed;
- legacy Claude loop Scheduled Tasks were removed;
- Windows launcher paths were made relocation-safe;
- the unified `Home Hub Agent Supervisor` was established;
- the snapshot helper was installed;
- a user-global `deploy-home` skill and `worktree-projector-kasa` existed at
  that time.

## Windows 11 recovery status — 2026-09-21

The canonical repository, unified supervisor runtime, Windows desktop agents,
desktop notifier, snapshot workflow, SSH path, and Home Hub MCP target have been
re-established and verified. The OpenRGB/peripheral-RGB path was intentionally
retired on 2026-09-20 because it added polling/runtime complexity for little
reliable value; do not recreate it. Historical local-only artifacts are not
assumed recoverable merely because metadata survived: `physical-context-relax`
is accounted for by its integrated clean commit, while the undeployed
`projector-kasa` experiment is explicitly classified above as unrecoverable and
not part of the current product contract. Current recovery authority lives in
`docs/WINDOWS11_RECOVERY_STATUS.md`; do not use the historical migration list
above to recreate missing machine-local artifacts automatically.

Keep backups, installed runtime launchers, SSH configuration, and other
user-global tooling outside this workspace unless a separate recovery explicitly
covers them.
