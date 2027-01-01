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
  Verify the mapping for path-sensitive work. Preserve main, linked
  worktrees, historical roots and the root file `=` if present.
- Work in the assigned session. Use a verified checkout or GitHub tools for
  ordinary source work. The qualified Cloud source environment remains an
  option with its restricted network and credential policy. Keep private
  assets, production connections and unapproved plugins out of Cloud.
- Protected Windows Sandbox remains the approved Windows-specific development environment and local fallback. The active protected `.wsb` mappings are the filesystem security boundary; do not infer access beyond explicitly mapped folders, and do not treat stale workspace copies of a `.wsb` as authority.
- The earlier protected mapping makes the full Home Hub project root (`C:\Work\home-hub-project`) and OSRS project root (`C:\Work\osrs-flip-assistant-project`) normal writable development workspaces inside Sandbox; PC Recovery & Performance Audit remains writable. D:/E: forensic mappings and Git/Python/Java tool mappings remain read-only. Host Bridge Requests are writable and Responses are read-only. There is no whole-host `C:` mapping. That historical WSB SHA-256 is `1C3843E3A522E9E7DBF8A797921032EF7DF79008386012C436C0D1154D862980`.
- Generic RDC filesystem/shell access is allowed only inside the protected Sandbox boundary. Unrestricted RDC to the real host `C:` is prohibited. Real-host administration must use only the bounded Host Bridge allowlist; do not add arbitrary shell, path, registry, service/task, delete, disk, driver, credential, or other generic host-admin escape hatches.
- Normal issue-driven work may edit project files and create branches/worktrees as appropriate within the writable Home Hub and OSRS mappings, run tests, and use Codex there. Writable mapping does not waive project rules around unrelated work, secrets, Git/worktrees, consequential actions, production authority, or deployment. Codex inherits those same restrictions; delegation is not a bypass.
- Sandbox Codex tasks use the existing `.rdc-sandbox-state/Invoke-CodexProjectTask.ps1` entrypoint and repo-owned `scripts/CodexSandboxTask.ps1`. Before launching after an RDC timeout or fresh chat, inspect the persistent task registry and existing worker first. Exact recovery commands and stop gates: `docs/LOCAL_WORKSPACE.md` (Durable Sandbox Codex task recovery). Never use a stale RDC UUID, assume `codex` in PATH, or spawn a second worker on an unresolved Write task.
- The owner performs deliberate file and directory deletion on their PC.
  Do not run removal commands or indirect equivalents. A request to delete
  calls for checking scope and recovery and offering a safe owner step.
  Preserve stricter holds and worktree guards. This supersedes any earlier
  provision for agent-executed PC deletion. Ordinary authorized edits and
  non-destructive moves remain in scope.
- Before destructive Windows operations, verify the exact target path, Git/worktree registration and cleanliness plus unique-state preservation when relevant, use the narrowest native operation available, and retain before/after or rollback evidence sufficient to prove what changed and what was preserved. The guarded worktree-removal rule below remains mandatory.
- Use an isolated worktree when overlap or branch isolation materially helps.
- Worktree deletion is safety-critical. Never recursively delete a worktree with `Remove-Item`, `rm`, `rmdir`, `rd`, `del`, or equivalent. The real-host guard remains `C:\RecoveryTools\Safe-RemoveGitWorktree.ps1 -Project home-hub -WorktreePath <absolute-path>` and is not replaced. The separately activated #504 Sandbox-only policy below is **not** permission to remove any worktree; every exact target requires an independent owner approval and full guard preflight.
- Production is the Latitude. Windows is the development/desktop-agent machine.
  Do not casually restart `home-hub-ambient.service`.
- **Sandbox-only worktree-retirement policy (#504; OWNER-ACTIVATED; EACH TARGET REQUIRES SEPARATE APPROVAL):** The reviewed policy wording merged in [PR #510](https://github.com/agatte/home-hub/pull/510), and the owner separately approved activation in [issue #504](https://github.com/agatte/home-hub/issues/504#issuecomment-6717817509) on 2026-11-08. This narrow exception applies **only** in the verified protected Windows Sandbox as `WDAGUtilityAccount`, to direct `C:\Work\home-hub-project\worktrees` children, via reviewed repo-local `scripts/safe_retire_worktree.py` with the effective cooperating Start/Resume/Worker lifecycle-lock launcher. Policy activation is **not** permission for any target removal, remote read/ref update or real-host administration. The first separately approved exact-target retirement completed on 2026-11-08 ([#504 acceptance](https://github.com/agatte/home-hub/issues/504#issuecomment-6725057403)); no other target is thereby approved. If protected environment or effective launcher identity is uncertain, stop. The real-host guard remains unchanged.
- **Every future Sandbox worktree retirement still requires separate exact-target owner authorization:** verify target/HEAD/branch, clean tracked/submodule/index/untracked and ignored contents, ancestry and fresh remote `master`, task registry plus legacy aliases and operator/process/host quiescence, and permission for any needed fetch-only ref alignment, remote read, and `--apply --verify-remote`. Never automatically clean, force, prune, raw-delete, retry an uncertain partial removal or assume cooperative locks protect against direct Git/editors, old launchers, host writers or path races. Only the guard's native `git worktree remove <exact-target>` may retire that target. See `docs/LOCAL_WORKSPACE.md` and #504.

## Practical execution and ownership

- Take a short request through a working result. Find the owning issue, latest
  relevant decisions, applicable spec and actual task or PR. Recover pending
  work before starting another attempt. Check the target of an uncertain
  write before retrying. Continue independent work around a real blocker.
- Do the routine work directly, including fixes, focused tests, review, CI
  follow-through and eligible integration. Use existing tools and reuse
  evidence while the relevant inputs hold. Do not require a second worker,
  a trial run on real data, a waiting period or an owner relay for each step.
- Ask once for the outstanding decisions that can be made together. Identify
  the affected data or system, effect, risk and recovery option. Honor exact
  scope, platform prompts, explicit denials and genuine expiry or freshness
  limits. Ask again only if something material changes or permission is missing.
- Automate permitted steps. If an owner console is unavoidable, first exercise
  the actual helper and interaction on disposable inputs in the intended
  shell, including cancellation, error handling and safe resume. Fix failures
  before handoff. Give one tested entry per necessary trust boundary and a
  short result. Keep secrets, private receipts and raw logs out of chat.
- For regression checks and handoffs, use the
  [review skill](.agents/skills/regression-review/SKILL.md). For a saved
  report or database discrepancy, start with
  [diagnosis](.agents/skills/homehub-diagnose/SKILL.md). Use the
  [Windows skill](.agents/skills/windows-shell/SKILL.md) for shell or
  export problems.

## Durable knowledge workflow

Leave the result where the work lives. A PR with tests often suffices.
Update the owning issue when its outcome, decision or next action changes.
Link evidence once. Avoid routine checkpoints, copied history or duplicate
closeouts. Change the [owning guidance](docs/KNOWLEDGE_WORKFLOW.md) when
future behavior changes.

The Windows Obsidian `HomeHub Knowledge Vault` is a read-oriented mirror of
reviewed GitHub Markdown, not source authority or continuous assistant memory.
The existing hourly-plus-login updater was operationally verified on October 22,
2026 under #399/#422. See [#489](https://github.com/agatte/home-hub/issues/489)
for the newer history layout and [#365](https://github.com/agatte/home-hub/issues/365)
for delivery evidence. Never edit managed `HomeHub Source` directly. Existing scheduled
operation does not authorize a new manual refresh, task/bundle change or host
action. Model-assisted summaries are advisory and must cite current evidence;
local LLM experiments do not gain device, lifecycle or host authority.

## Model routing and delegation

Handle routine work directly. For substantial work with independent pieces,
use a small team of native subagents when the benefit justifies the tokens.
Start with one to three helpers as needed. Give each a clear outcome, a
distinct scope and only the context it needs. One lead integrates. Reuse
results and avoid duplicate investigations. Reassess as scope changes without
asking the owner to classify tasks. Six helpers is the owner's requested
ceiling per session. Honor lower runtime limits. Do not create or message
separate chats without explicit permission.

Before a heavy local job, [check what else is running](docs/KNOWLEDGE_WORKFLOW.md#keeping-an-investigation-within-the-available-compute)
on the same machine. Stagger work when CPU or memory is tight.

For major visual redesigns, let designers explore three or four genuinely
different directions within the product and safety constraints. Share rough
interactive options together before polishing one. Explain the tradeoffs,
recommend a direction and let the owner choose or combine ideas. For
security choices, compare the real risk, user effort and recovery cost.
Prefer the simplest adequate protection. Keep required safeguards intact.

Report meaningful milestones in the main chat. Say who is working on what,
what changed or was discovered, what the owner can try and where a decision
matters. Use actual activity and results. Keep routine updates brief.

Use the current capable session and [available controls](docs/PROJECT_ADMIN_HUB.md).
Keep deterministic checks direct. Do not change defaults without explicit
owner direction. Do not retry a held
launcher or require telemetry for delivery. If a handoff is requested,
recover the existing task and send only the missing scope and evidence.
Direct review suffices for routine work. Obtain proportionate independent
review for consequential security, lifecycle, data integrity, shared
infrastructure, ownership or hardware changes. Preserve unresolved findings
and denied reviews.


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
- Manual Sleep holds until an explicit wake action. Stop both cameras on
  entry. For automatically detected Sleep, use the source-qualified wake
  rules in the product specification. PC wake alone cannot end Sleep.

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

Test changed behavior on disposable data. Broaden coverage when shared
behavior or a failure warrants it. Verify the usable outcome on the intended
surface when authorized. Reopen the delivered version and compare its
inputs with the latest relevant source. Check links from the recipient's
workspace and preserve the original failure evidence. Distinguish a passing
test, integrated source, deployment and observed use. Tell the owner what
works, what remains and any decision that actually blocks it.


## Publishing and live-system boundaries

**Bounded low-risk authorization (#504, owner-approved November 10, 2026):**
When the owner selects an identifiable low-risk development milestone, that
request conditionally authorizes its in-scope commit, push, PR creation/update
and guarded merge without repeated approval prompts. The owner's request sets
the scope. Check the base and diff before publication. Merge only after
final-head review, required CI success and clean mergeability. Fix ordinary
in-scope defects and reverify without another approval. A new SHA does not itself void the grant.
Stop on changed scope or risk, red/missing/uncertain checks, unresolved review,
conflicts, changed owner intent, or blocked branch rules. Never force a ref,
bypass required checks, or infer authority to merge an older draft-only PR.

One request can cover this whole sequence. High-risk integration, deployment,
migrations, live writes, restarts, host or device actions, credential or
private-data access, destructive work and worktree retirement require explicit
authority for those effects and targets. Group related steps when possible.
Follow required checks in-session. Never infer a background wake or expand a
denied operation.

For live HomeHub questions use the approved read-only `homehub_status` MCP
tool first. Follow [diagnosis](.agents/skills/homehub-diagnose/SKILL.md) for evidence gaps.
Before merging, check [#666](https://github.com/agatte/home-hub/issues/666)
for an outstanding owner update and coordinate any target change with its lead.
The [deploy-home skill](.agents/skills/deploy-home/SKILL.md) owns the technical procedure.
Use the dedicated signed action only for eligible routine changes with
confirmed activation and authorization. The owner runs other approved
updates. Both paths use pinned `scripts/deploy.sh`. Keep the production
checkout pinned between releases and preserve its origin and upstream.

`.claude/` artifacts and dated agent/runbook material are historical only. Do not
load retired memories/loops unless the task specifically needs that evidence.
