# Home Hub Agent Guide

Keep only durable HomeHub rules here. Load task-specific docs or repo skills when
their subject is actually involved.

## Authority and workspace

- `docs/PROJECT_SPEC.md` is authoritative for cross-system product direction,
  architecture, status boundaries, and roadmap. `docs/README.md` routes to
  subsystem specs; read only what the task needs.
- For backlog selection, cross-issue architecture planning, orchestration, or
  implementation handoff, read `docs/EXECUTION_MAP.md` after the relevant
  `PROJECT_SPEC.md` section. It is living execution guidance, not product
  authority; re-check the named code/issues before executing an older packet.
- Current code/runtime evidence decides whether documented behavior is shipped or
  healthy. Dated audits/incidents are historical evidence unless reconfirmed.
- Keep `.env.example` and `backend/config.py` aligned when environment settings
  change. Never expose or overwrite `.env` secrets.
- Before editing, inspect relevant Git/worktree state and diffs. Preserve unrelated
  tracked/untracked work; avoid broad resets, cleanup, rewrites, or reformatting.
- In the [witnessed D workspace](docs/LOCAL_WORKSPACE.md#canonical-workspace),
  host `D:\HomeHub-Data\workspace` maps to `C:\Work\home-hub-project`.
  Verify the active mapping before path-sensitive work. Preserve main,
  linked worktrees, historical roots and root file `=` if present.
- Prefer native Codex Cloud in the qualified `homehub-source-trial` environment
  for ordinary source-only development, coordinated by the assigned owner (see
  the [admin hub](docs/PROJECT_ADMIN_HUB.md#direct-dot-coordination)). Use a
  separate task checkout, approved repository scope and existing restricted
  network/credential policy; no private media, production connections or
  unapproved plugins. Reuse verified unchanged configuration and check material
  changes, not a fresh exhaustive audit for every feature. #664 qualifies one
  bounded source milestone; no universal isolation or release claim.
- Protected Windows Sandbox remains the approved Windows-specific development environment and local fallback. The active protected `.wsb` mappings are the filesystem security boundary; do not infer access beyond explicitly mapped folders, and do not treat stale workspace copies of a `.wsb` as authority.
- The earlier protected mapping makes the full Home Hub project root (`C:\Work\home-hub-project`) and OSRS project root (`C:\Work\osrs-flip-assistant-project`) normal writable development workspaces inside Sandbox; PC Recovery & Performance Audit remains writable. D:/E: forensic mappings and Git/Python/Java tool mappings remain read-only. Host Bridge Requests are writable and Responses are read-only. There is no whole-host `C:` mapping. That historical WSB SHA-256 is `1C3843E3A522E9E7DBF8A797921032EF7DF79008386012C436C0D1154D862980`.
- Generic RDC filesystem/shell access is allowed only inside the protected Sandbox boundary. Unrestricted RDC to the real host `C:` is prohibited. Real-host administration must use only the bounded Host Bridge allowlist; do not add arbitrary shell, path, registry, service/task, delete, disk, driver, credential, or other generic host-admin escape hatches.
- Normal issue-driven work may edit project files and create branches/worktrees as appropriate within the writable Home Hub and OSRS mappings, run tests, and use Codex there. Writable mapping does not waive project rules around unrelated work, secrets, Git/worktrees, consequential actions, production authority, or deployment. Codex inherits those same restrictions; delegation is not a bypass.
- Sandbox Codex tasks use the existing `.rdc-sandbox-state/Invoke-CodexProjectTask.ps1` entrypoint and repo-owned `scripts/CodexSandboxTask.ps1`. Before launching after an RDC timeout or fresh chat, inspect the persistent task registry and existing worker first. Exact recovery commands and stop gates: `docs/LOCAL_WORKSPACE.md` (Durable Sandbox Codex task recovery). Never use a stale RDC UUID, assume `codex` in PATH, or spawn a second worker on an unresolved Write task.
- Before destructive Windows operations, verify the exact target path, Git/worktree registration and cleanliness plus unique-state preservation when relevant, use the narrowest native operation available, and retain before/after or rollback evidence sufficient to prove what changed and what was preserved. The guarded worktree-removal rule below remains mandatory.
- Use an isolated worktree when overlap or branch isolation materially helps.
- Worktree deletion is safety-critical. Never recursively delete a worktree with `Remove-Item`, `rm`, `rmdir`, `rd`, `del`, or equivalent. The real-host guard remains `C:\RecoveryTools\Safe-RemoveGitWorktree.ps1 -Project home-hub -WorktreePath <absolute-path>` and is not replaced. The separately activated #504 Sandbox-only policy below is **not** permission to remove any worktree; every exact target requires an independent owner approval and full guard preflight.
- Production is the Latitude. Windows is the development/desktop-agent machine.
  Do not casually restart `home-hub-ambient.service`.
- **Sandbox-only worktree-retirement policy (#504; OWNER-ACTIVATED; EACH TARGET REQUIRES SEPARATE APPROVAL):** The reviewed policy wording merged in [PR #510](https://github.com/agatte/home-hub/pull/510), and the owner separately approved activation in [issue #504](https://github.com/agatte/home-hub/issues/504#issuecomment-6717817509) on 2026-11-08. This narrow exception applies **only** in the verified protected Windows Sandbox as `WDAGUtilityAccount`, to direct `C:\Work\home-hub-project\worktrees` children, via reviewed repo-local `scripts/safe_retire_worktree.py` with the effective cooperating Start/Resume/Worker lifecycle-lock launcher. Policy activation is **not** permission for any target removal, remote read/ref update or real-host administration. The first separately approved exact-target retirement completed on 2026-11-08 ([#504 acceptance](https://github.com/agatte/home-hub/issues/504#issuecomment-6725057403)); no other target is thereby approved. If protected environment or effective launcher identity is uncertain, stop. The real-host guard remains unchanged.
- **Every future Sandbox worktree retirement still requires separate exact-target owner authorization:** verify target/HEAD/branch, clean tracked/submodule/index/untracked and ignored contents, ancestry and fresh remote `master`, task registry plus legacy aliases and operator/process/host quiescence, and permission for any needed fetch-only ref alignment, remote read, and `--apply --verify-remote`. Never automatically clean, force, prune, raw-delete, retry an uncertain partial removal or assume cooperative locks protect against direct Git/editors, old launchers, host writers or path races. Only the guard's native `git worktree remove <exact-target>` may retire that target. See `docs/LOCAL_WORKSPACE.md` and #504.

## Practical execution and ownership

- **Short requests are enough.** For "Continue #N", open its latest decisions,
  relevant spec and exact active task/PR. For a feature name, identify the owner
  first. Check current source and conflicting work. Act on the next authorized
  outcome, even while a separate physical or recovery milestone waits. Use the
  [native workflow](docs/PROJECT_ADMIN_HUB.md#native-homehub-workflow) for
  project context, missing assets, task recovery and closeout. Keep private
  references in their approved location.

- **Native Codex first for engineering.** The owner can work directly in native
  Codex Cloud for eligible source work. ChatGPT Project is useful for planning,
  direct small checks and independent assessment. Dot and Work are optional,
  not mandatory intermediaries. One desktop diagnostic batch passed.
  Its exception expired. Preserve the host boundary.
- **One owner, one useful outcome.** Recover the owning issue, current task
  and approvals; finish the next meaningful batch. Use existing native task
  recovery/callbacks. If Dot is specifically assigned, record the approved
  handoff even while busy and verify admission before dispatch. No competing
  workers, presumed delivery or mandatory owner relay. Unrelated read-only
  checks and non-conflicting planning can continue.
- **Prefer standard tools and minimal moving parts.** HomeHub is a personal
  system. Do not build custom wrappers, extra services, test harnesses or
  permission mechanisms just for hypothetical risks. Extend established tools
  when a concrete unmet requirement warrants it. Keep safety measures tied to
  the actual data, device, lifecycle or security risk.
- **Do the work, not the ceremony.** Perform permitted routine diagnostics and
  checks directly; reuse relevant evidence. Combine coherent authorized steps
  rather than asking for repeated approvals or command relays. Prefer a useful
  end-to-end result over repeated artificial trials. Report the failing stage
  and actionable sanitized reason; never expose secrets. A successful test or
  plan is not operational acceptance.
- **Keep the actual boundaries.** The host, credentials, private data,
  consequential integration, production, device and destructive-operation
  rules in this guide remain in force. Do not route around a denied operation.
  If genuinely blocked, record its impact, owner and reopening condition.
  Otherwise continue through verification within the selected scope.
  See the [admin hub](docs/PROJECT_ADMIN_HUB.md#direct-dot-coordination).

## Durable knowledge workflow

For substantive work, follow [docs/KNOWLEDGE_WORKFLOW.md](docs/KNOWLEDGE_WORKFLOW.md)
without waiting for a separate documentation request. Read the smallest relevant
current authority set at task start; distinguish live evidence, accepted
decisions, implementation proof, dated history, and unverified hypotheses.
During investigation and implementation, capture material discoveries and their
evidence in the owning issue or reviewed docs. Before handoff, reconcile changed
decisions, dependencies, operational lessons, and remaining gates so a fresh
session can resume from GitHub/repo rather than chat history. Do not add a
parallel agent-memory database or rewrite unrelated documentation.

The Windows Obsidian `HomeHub Knowledge Vault` is a read-oriented mirror of
reviewed GitHub Markdown, not source authority or continuous assistant memory.
The existing hourly-plus-login updater was operationally verified on October 22,
2026 under #399/#422; consult their latest evidence before reporting current
host status. Never edit managed `HomeHub Source` directly. Existing scheduled
operation does not authorize a new manual refresh, task/bundle change or host
action. Model-assisted summaries are advisory and must cite current evidence;
local LLM experiments do not gain device, lifecycle or host authority.

## Model routing and delegation

- Use the cheapest credible current model likely to finish correctly after narrowing
  the task with repo/runtime evidence.
- Follow the dated model/effort and availability table in
  [docs/PROJECT_ADMIN_HUB.md](docs/PROJECT_ADMIN_HUB.md). Prefer GPT-6 Luna
  for bounded mechanical work, GPT-6.2 Sol for substantive engineering, and GPT-6.1 Terra selectively for visual/desktop
  reasoning or focused fixes when available.
- Sol Medium is the normal engineering target; High for difficult concurrency,
  lifecycle, ownership, performance, security/data-integrity or deep verification.
  Extra High only for demonstrated complexity or failed simpler attempts.
- GPT-6.3 Astra Medium/High is preferred for hard architecture, unresolved
  cross-service defects and consequential review when the native Work/Codex
  interface actually supports it. GPT-6.2 Astra and verified Sol remain
  fallbacks. Extra High/Max only for demonstrated need; Ultra/Persistent are
  optional separately bounded work, not routine dispatch. Model choice within
  authorized scope does not itself need another approval.
- Select the available model and explicit supported effort through native
  task controls. Record requested/configured/resolved settings distinctly.
  Native Cloud Sol 6.2 Medium is verified in #664; Astra 6.3 Work assessment
  returned, but Dot-to-Cloud Astra 6.3 execution is not yet witnessed. No
  special model-only trial is necessary. Use it on the next suitable task.
- For Windows-specific guarded Sandbox tasks, the active pinned CLI remains
  0.166.0 with #645 explicit -Model/-Effort (low/medium/high/xhigh/max or CLI
  default); verified 6.2 Sol/Astra are available. Staged 0.177.3 and the
  corrected result-publication candidate remain held under #504; no launcher
  activation, review bypass, silent model substitution or shared config change.
  Use Standard speed and task-driven selection, not a global model pin.
- **Default dispatch:** answer narrow Git/CI/status questions, one-line docs and
  deterministic checks with direct tools. A native Codex owner can perform
  substantial implementation and verification directly. If delegation is
  explicitly selected, use one scoped worker and recover its result first.
- **Before a new Codex task:** inspect the owning issue, live Git/PR and actual
  native task identity/status, or the Sandbox registry/worktree for a local
  task. Recover exact unresolved work before creating another task. Avoid
  repeated scouts/preflights; refresh only changed or essential facts.
- **Token and review discipline:** specify intended model/effort and why in the
  task brief, use explicit supported dispatch settings when available, and distinguish
  prompt-only effort from configured/resolved effort. Reserve higher effort for
  evidenced complexity. Direct coordinator review and relevant tests/CI are
  sufficient for genuinely low-risk changes; no mandatory separate model
  reviewer. Consequential security, lifecycle, data integrity, shared
  infrastructure, ownership or hardware changes still need proportional
  independent review. Never repeat/bypass a denied review or invalidate
  existing findings by changing routes. Use native task usage when exposed;
  for Sandbox only, `scripts/report_codex_usage.py` provides registry telemetry;
  cached input is part of input, not an extra cost, and launcher defaults do not
  identify the resolved model or account billing.
- Keep Codex model choice task-driven rather than pinning a repo/global default.
  Delegation prompts should name the recommended model/effort and why delegation
  helps, then give Goal, Context, Constraints, and Done When. Match review depth
  to risk; do not spend a stronger model on deterministic work without cause.

## Product and sensing invariants

- User-facing house states are Away, Home, Winding Down, and Sleeping. `Idle` is
  not user-facing; inactive maps to Away. Use `Likely: Getting Ready`, not
  `Guessing`.
- Physical evidence outranks weak software/process guesses. Software activity must
  not invent a physical room.
- Latitude person authority is YOLO-gated. MediaPipe localization may refine room
  or posture only after person authority; blinded/unknown evidence abstains.
- Desktop bedroom camera evidence may localize desk/bed only when source-qualified
  and fresh. Optional desktop signals may be absent and must age out cleanly.
- Sleeping wake authority is conservative: strong physical wake evidence may set
  Home immediately; trustworthy awake semantic activity may win; otherwise use
  General/Home before stronger activity after normal dwell. PC wake alone cannot
  exit Sleeping.

## Automation and lighting invariants

- `AutomationEngine` coordinates activity-mode policy. Travel is a host lifecycle,
  not another activity priority.
- Respect manual, transit, scene, away/external-off, ScreenSync, protected-light,
  and lifecycle ownership. Do not bypass established apply chokepoints without an
  explicitly owned write path.
- Preserve fresh source-qualified ScreenSync targets; do not assume it owns only
  L2/L5. Kitchen L3/L4 match in functional modes and guest party scenes.
- Never mix CT and HSB fields in one Hue bridge payload.
- Preserve transition/event-stream reconciliation so stale echoes do not cause
  brightness pops or UI snapback.
- Sleeping, DND, arrival, away, manual override, and reacquisition have distinct
  semantics; do not collapse them into one generic override.

## Completion and validation

For an approved bounded task, continue through investigation, reversible
implementation, proportional validation, and integration preparation until the
acceptance criteria are met. Do not stop after the first successful implementation
merely to ask for review.
Stop when the task is complete, a consequential action needs authorization, or
unresolved ambiguity would change the product contract.

Local tests use disposable fixtures and have no production authority. Run the
checks needed to prove touched contracts, fix failures caused by the requested
change, and rerun affected checks without asking at each step. Broaden testing
only when shared behavior, failures, or a release gate justify it.

Use a repo-local skill only when its description matches the task. Ordinary issue
implementation, CI inspection, and code search do not require a skill.

## Publishing and live-system boundaries

**Bounded low-risk authorization (#504, owner-approved November 10, 2026):**
When the owner selects an identifiable low-risk development milestone, that
request conditionally authorizes its in-scope commit, push, PR creation/update
and guarded merge without repeated approval prompts. The original milestone,
not the assistant's classification alone, determines scope. Before publication
and merge, verify exact current ref/base, intended paths and behavior, required
CI on the current head, proportionate review and clean mergeability. Fix
ordinary in-scope test/documentation defects and reverify without asking for
another "continue" or approval. A new SHA does not itself void the grant.
Stop on changed scope or risk, red/missing/uncertain checks, unresolved review,
conflicts, changed owner intent, or blocked branch rules. Never force a ref,
bypass required checks, or infer authority to merge an older draft-only PR.

Commit, push and merge remain separate **verified actions**, but one bounded
owner instruction may authorize all three conditionally. This is not blanket
permission for unrelated features. High-risk changes involving security,
data integrity, ownership, lifecycle safety or physical systems need their
own specific integration authorization. Deployment, database migrations or
live writes, service restarts, host/device/lighting writes, credentials,
private-data access, destructive operations and worktree retirement ALWAYS
require separate explicit authorization. Continue all currently authorized
checks in the present interaction; never request "continue" for routine CI
reading or promise background monitoring without a configured mechanism.

Start production investigation read-only. Prefer bounded read endpoints and
SELECT-only queries before live writes; never infer live health from committed
code alone.

Authorized production deployment must use `scripts/deploy.sh`; the `deploy-home`
skill owns the detailed release procedure. Never invent a parallel deploy path.
The Latitude checkout is intentionally pinned to the last deployed SHA between
releases. Keep its permanent `origin` and `master -> origin/master` tracking intact;
do not background-pull production merely to remove a behind count. Fetch-only is
safe for drift inspection; checkout advancement belongs to `deploy.sh`.

`.claude/` artifacts and dated agent/runbook material are historical only. Do not
load retired memories/loops unless the task specifically needs that evidence.
