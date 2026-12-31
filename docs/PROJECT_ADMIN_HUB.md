# HomeHub Project Admin Hub

> **Purpose:** Find the right source quickly. This is a navigation and workflow guide, **not** a product specification, live health report, or second backlog.
> **Established:** 2026-10-08. Implementation tracker: [#339](https://github.com/agatte/home-hub/issues/339).
> **Verified dashboard:** [Private HomeHub GitHub Project #1](https://github.com/users/agatte/projects/1), created and linked to `agatte/home-hub` on 2026-10-08 after authenticated owner/repository inventory found no existing Project. See [#339](https://github.com/agatte/home-hub/issues/339) for setup and remaining follow-up gates.

## Project continuity command center

Start here for the conversation-level view, then follow the owning source for live status:

| View | Where to look |
| --- | --- |
| Development journal and dated milestones | [DEVELOPMENT_JOURNAL.md](DEVELOPMENT_JOURNAL.md) |
| Active goals and exact gates | [Execution map](EXECUTION_MAP.md), [live project board](https://github.com/users/agatte/projects/1) and owning issues |
| Last successful deployment and remaining checks | [Release record](https://github.com/agatte/home-hub/issues/666), [owner-run procedure](PROJECT_SPEC.md#deployment-workflow) and [access limits](https://github.com/agatte/home-hub/issues/631) |
| Decisions and preferences | [Product specification](PROJECT_SPEC.md), subsystem specs and linked owner decisions |
| Ideas and discoveries | [Future development](Future_Development.md), owning issues and dated evidence |
| Resume an interrupted task | [Knowledge workflow](KNOWLEDGE_WORKFLOW.md), owning issue/PR checkpoints, [local workspace](LOCAL_WORKSPACE.md) and live task registry |
| Lessons and history | [Development journal](DEVELOPMENT_JOURNAL.md), [audits](audits/) and Git history |

This is the Vault-readable navigation layer for [#365](https://github.com/agatte/home-hub/issues/365), not a separate editable backlog or live runtime report. The journal uses reviewed dated summaries; detailed issue comments remain on GitHub. Existing scheduled Markdown delivery can carry these files without a host configuration change; current delivery must be verified separately.

## Native HomeHub workflow

Take a short request through the next usable outcome. “Continue #504” means resume from current evidence and do the work. The [delivery rules](../AGENTS.md#publishing-and-live-system-boundaries) cover ordinary integration. Do not turn one permission into a chain of confirmations.

### Using the project board

Start with [Active & Review](https://github.com/users/agatte/projects/1/views/1)
for work in progress. Use [Needs attention](https://github.com/users/agatte/projects/1/views/3)
for the wider queue. [Needs Approval](https://github.com/users/agatte/projects/1/views/4)
shows explicit approval requests. Check [Full inventory](https://github.com/users/agatte/projects/1/views/8)
before opening a new issue. For a deferred idea, check the [roadmap](https://github.com/agatte/home-hub/issues/142)
and its linked proposals first. A proposal closed after consolidation still
carries its original constraints. Report important decisions directly even if a card is stale.
Issues hold decisions and remaining work. PRs hold implementation and checks.
Reuse the same issue as scope grows. Update it when the outcome or next action
changes. Keep the project fields current where authorized. No owner card upkeep.

### Where context lives

| Entry | Use and boundary |
|---|---|
| Local HomeHub Operations | The desktop listed a separate folder with local recovery sheets and no source checkout. A short local AGENTS.md routes future chats to agatte/home-hub. Keep it a pointer. Never publish that folder. |
| Native Codex with the repository | Read current root AGENTS.md and applicable directory guidance, then the owning spec and issue. Use a verified source checkout or supported GitHub tools for a bounded change. Verify base and tests before publication. |
| Existing ChatGPT homehub Project | Preserve project-only memory, owner-installed short instructions, chats and Sources. Use for planning, previous reasoning and approved private visual context. The owner reported installation, not a synchronized copy of policy. |
| Knowledge and live state | GitHub owns decisions and review history. [Journal](DEVELOPMENT_JOURNAL.md) and [knowledge workflow](KNOWLEDGE_WORKFLOW.md) carry curated context. The read-only Vault is a delivery surface. Actual runtime or owner observation decides usability. |

Use an approved reference in place. If a missing asset would change the result, ask for just that decision or access. Never export private chats, run sheets, credentials or media to a PR, Cloud or a fixture.

### Resume and delivery

Find the owning issue and newest relevant decision, inspect current code and recover any existing task, PR or result. Reuse unchanged evidence. If a write was interrupted, check its actual effect before retrying. Resume at the first unfinished step. While a device, permission or physical observation is unavailable, continue independent work.

Automate everything permitted within the agreed scope. Group real decisions by outcome and explain affected targets, risks and rollback. Use supported controls and respect denials. A platform prompt, credential expiry, consistency window or device safety condition may matter. A project timer, handoff ceremony or fixed count of trials does not make the result safer.

Before asking for a manual action, test the actual entry point with disposable data under the intended shell and versions. Exercise prompts and input handling, cancellation, partial failure, diagnostics and resume. If a target-specific interaction remains untested, resolve it or identify that precise gap. Do not send speculative commands for the owner to debug. For recovery use the [attended and routine paths](WD_BACKUP_REPLICA.md#routine-restic-workflow).

### Acceptance ledger for #504

Use [#504](https://github.com/agatte/home-hub/issues/504) for work that actually reduces delay or supervision. Compare real use with the [original baseline](audits/PROJECT_ADMIN_504_ISSUE_SNAPSHOT_2026_12_10.md) when useful. Repeated passwords, manual receipts, avoidable approvals and owner troubleshooting count as failures even when the restore succeeds. A process change alone cannot demonstrate usability. Retain owner feedback and real outcomes. Do not invent milestones, collect unavailable timings, duplicate CI telemetry or make routine delivery wait for a scorecard.

[Previous eight-area ledger and measurements](https://github.com/agatte/home-hub/blob/5135f323c41416b7edbc137c6674bf8c29089951/docs/PROJECT_ADMIN_HUB.md#acceptance-ledger-for-504) · [current dependencies](EXECUTION_MAP.md#current-gate-aware-routing) · [natural Vault delivery](https://github.com/agatte/home-hub/issues/365#issuecomment-7725143345). Keep the [CI pilot paused](https://github.com/agatte/home-hub/issues/504#issuecomment-7725423257). Use existing notifications and active-session checks.

## Direct Dot coordination

Work directly in the assigned session. Dot, Work and Cloud are optional where available and authorized. If a transfer is requested, pass the goal, scope, location of current work and remaining decision once. Confirm ownership before another executor acts. A written checkpoint cannot wake a task.

### Preferred source workflow — December 12, 2026 (#504)

The [qualified Cloud route](https://github.com/agatte/home-hub/blob/5135f323c41416b7edbc137c6674bf8c29089951/docs/PROJECT_ADMIN_HUB.md#preferred-source-workflow--december-12-2026-504) remains available for eligible source work. Use the current authorized environment when it fits. Keep existing isolation, network and private-data limits. The [Windows diagnostic exception](https://github.com/agatte/home-hub/issues/504#issuecomment-7716524179) is spent. See [local workspace](LOCAL_WORKSPACE.md) for protected Windows work and launcher recovery.

## Start with the question

| Question | Where to look | Rule |
|---|---|---|
| What should HomeHub do, or what product decision was accepted? | [PROJECT_SPEC.md](PROJECT_SPEC.md), then the relevant subsystem specification | Cross-system product policy is authoritative in PROJECT_SPEC; do not elevate a brainstorm or old issue to policy. |
| What is the next bounded task, blocker, or acceptance gate? | [Open GitHub issues](https://github.com/agatte/home-hub/issues?q=is%3Aissue%20is%3Aopen) and the owning parent/child issue; [EXECUTION_MAP.md](EXECUTION_MAP.md) for dependencies and model/depth | Issue state and current evidence supersede dated execution snapshots. |
| What was implemented, reviewed, or merged? | Git commits, pull requests, CI, and the owning issue | A merged PR is not proof of deployment or physical acceptance. |
| What is actually deployed or healthy? | Direct Latitude/Windows version, health and operator evidence | Do not infer production state from a GitHub branch, release plan, or historical audit. |
| How should an agent operate safely? | [../AGENTS.md](../AGENTS.md), [LOCAL_WORKSPACE.md](LOCAL_WORKSPACE.md), and relevant runbooks | Use bounded low-risk conditional commit/push/merge authorization, with separate deployment, host/device, credentials and high-risk gates. |
| How do ChatGPT/Codex preserve knowledge across chats? | [KNOWLEDGE_WORKFLOW.md](KNOWLEDGE_WORKFLOW.md) and [#365](https://github.com/agatte/home-hub/issues/365) | Retrieve current sources first, capture verified discoveries, reconcile the owning docs/issues at handoff; no second memory store. |
| Why was a decision made, or what was rejected? | Subsystem specs, owning issues/PRs, and dated [audits](audits/) | Preserve historical evidence; add current cross-references instead of rewriting conclusions. |
| Where do speculative ideas go? | [Future_Development.md](Future_Development.md) | Ideas are not approved product commitments or implementation-ready tickets. |

The [documentation index](README.md) routes to subsystem material. [Roadmap issue #142](https://github.com/agatte/home-hub/issues/142) is a portfolio index, **not** a parallel execution queue.

## Standard change delivery loop (#504; adopted; throughput validation pending)

1. Implement the requested change and run checks that exercise the changed behavior. Fix in-scope failures directly. Review the final diff. Use independent review where [risk warrants it](../AGENTS.md#model-routing-and-delegation).
2. Publish the scoped PR. Follow required checks on its current head, handle review findings, merge when eligible and verify the integrated result. Match the Actions event, SHA, run and attempt (`pull_request` for the head, `push` for master). An empty filtered response is inconclusive. Do not force a ref, bypass protection, retry a denial or create another watcher.
3. Verify use where authorized. Give the owner the outcome, any remaining limitation and the smallest decision that matters. Follow [knowledge guidance](KNOWLEDGE_WORKFLOW.md) once if the next person needs information absent from the PR.

### Batch local Git reads during review

For a multi-file review, use the existing checkout and group independent
reads in one shell call. Pin the base and head commit IDs first. For example,
these two commands replace a pair of tree lookups and a hash per file.

```text
git --no-replace-objects --literal-pathspecs diff --no-ext-diff --no-textconv --raw --no-abbrev --no-renames -z BASE HEAD_SHA --
git --no-replace-objects --literal-pathspecs hash-object -- PATH1 PATH2 ...
```

- Run from the repository root. Read the first result as bytes. Each NUL-ended
  header gives both modes, both object IDs and the status, followed by a
  NUL-ended path. Compare the **entire** path set with the intended changes
  case-sensitively. Filtering the diff to expected files hides extra changes.
- For ordinary modified files with unchanged modes, pass the reviewed paths
  as separate arguments to the second command. Check one hash per input in
  order against the new object IDs. Review additions, deletions, links,
  submodules and mode changes separately. Stop on errors or missing records.
- To read several committed files, use `git --no-replace-objects cat-file --batch -Z`
  with a binary pipe where supported. Send one NUL-terminated `HEAD_SHA:path`
  per file. Verify each blob ID and type, then read the declared byte count
  and trailing NUL. Use individual reads if the client lacks `-Z`.

Keep the normal working tree, diff, review and CI checks. Repeat affected reads
if the head or local files change.

### December 10 delivery audit and proposed CI gate (#504)

The [audit and rollout sequence](https://github.com/agatte/home-hub/blob/5135f323c41416b7edbc137c6674bf8c29089951/docs/PROJECT_ADMIN_HUB.md#december-10-delivery-audit-and-proposed-ci-gate-504) is historical. [Required CI was activated](https://github.com/agatte/home-hub/issues/504#issuecomment-7607723250). Honor the current ruleset.

### Codex delegation and usage check (#504)

Use direct tools for mechanical work. Where selectable, default to Sol Medium for engineering, Sol High for complex lifecycle or data work and Astra Medium or High for difficult architecture or consequential review. Use the capable available session. Never install or change defaults to obtain a model label. Report actual settings or usage only when useful and evidenced. Do not infer past execution from a later configuration.

For a registry usage comparison, run [the usage report](../scripts/report_codex_usage.py) with `--compare-with prior.json` using a saved UTF-8 report from the same registry and the same `--days`. `aggregate_changed` reports changes in observed counters, including movement of the rolling window. Missing or partial usage makes `comparison` inconclusive even when a change is visible. Matching totals cannot prove identical source records, registry identity or billing.

Keep the [guarded Sandbox launcher and blocked review](https://github.com/agatte/home-hub/issues/504#issuecomment-7645156352) unchanged. [Historical routing, telemetry and activation evidence](https://github.com/agatte/home-hub/blob/5135f323c41416b7edbc137c6674bf8c29089951/docs/PROJECT_ADMIN_HUB.md#codex-delegation-and-usage-check-504).

## Workstreams: one primary owner, linked dependencies

These are navigation routes, not a rewrite of existing issue ownership:

| Workstream | Helpful entry points |
|---|---|
| Project Admin | [AGENTS.md](../AGENTS.md), [LOCAL_WORKSPACE.md](LOCAL_WORKSPACE.md), [#339](https://github.com/agatte/home-hub/issues/339) |
| House State & Automation | [PROJECT_SPEC.md](PROJECT_SPEC.md), [PRESENCE_LIGHTING_SCENARIOS.md](PRESENCE_LIGHTING_SCENARIOS.md) |
| Lighting & Atmosphere | [LIGHTING_EXPANSION.md](LIGHTING_EXPANSION.md), [#244](https://github.com/agatte/home-hub/issues/244) |
| Sensing & Intelligence | [ML_SPEC.md](ML_SPEC.md), [CONFIDENCE_FUSION.md](CONFIDENCE_FUSION.md), [#240](https://github.com/agatte/home-hub/issues/240) |
| Devices & Integrations | [PROJECT_SPEC.md](PROJECT_SPEC.md), [audio ownership #276](https://github.com/agatte/home-hub/issues/276), [Blue Yeti acceptance #334](https://github.com/agatte/home-hub/issues/334) |
| Dashboard UI | [DASHBOARD_REDESIGN_VISION.md](DASHBOARD_REDESIGN_VISION.md), [#157](https://github.com/agatte/home-hub/issues/157) |
| Game Day & Sports | [GAMEDAY_SPEC.md](GAMEDAY_SPEC.md), [GAMING_EXPERIENCE_SPEC.md](GAMING_EXPERIENCE_SPEC.md) |
| Runtime & Infrastructure | [LOCAL_WORKSPACE.md](LOCAL_WORKSPACE.md), [security program #284](https://github.com/agatte/home-hub/issues/284) |

## Operational dashboard: private GitHub Projects board

[**Open HomeHub Project #1**](https://github.com/users/agatte/projects/1). Authenticated GitHub CLI/GraphQL inventory confirmed no personal or repository-linked Projects before creation. The board is **private**, explicitly linked to `agatte/home-hub`, and initially contains all **89 open issues** inventoried on 2026-10-08. This is a dated coverage snapshot, not a promise that future issues will automatically appear. Do not create a second HomeHub board.

Keep **one project across workstreams** using existing GitHub issues, with these verified minimal fields:

- **Status:** Backlog, Ready, In Progress, In Review, Waiting, Done. Closing an implementation issue means its implementation is done, **not** that physical or production verification happened.
- **Workstream:** exactly one of the eight workstreams above; record cross-boundary dependencies in linked issues, not two owners.
- **Next Gate:** None, Decision, Evidence, CI/Review, Approval, Deployment, Physical Acceptance, Dependency. This is the *next* gate, not a substitute for full acceptance criteria.
- Reuse existing issue labels for priority, horizon, type and effort. Do not create a second priority/effort taxonomy in project fields.

The board has eight **saved views**.

- **Active & Review** — board view, `status:"In Progress","In Review"`.
- **Ready to Start** — `status:Ready`.
- **Needs attention** — `is:open -status:Backlog,Done -next-gate:Dependency`.
- **Needs Approval** — `is:open next-gate:Approval`.
- **Release & Physical Acceptance** — `is:open next-gate:Deployment,"Physical Acceptance"`.
- **Waiting & Gates** — `status:Waiting` (all waiting items, including evidence, dependency, deployment, and physical acceptance).
- **Parked/Research** — `status:Backlog`.
- **Full inventory** — all unarchived cards, including Done.

Initial conservative triage assigned a primary Workstream and Status to all 89 open issues (80 Backlog, 7 Waiting, 2 In Progress) and a specific Next Gate to 21. **No issue was marked Ready solely from horizon or priority labels.** Notable gates: [#334](https://github.com/agatte/home-hub/issues/334) Physical Acceptance, [#240](https://github.com/agatte/home-hub/issues/240) Evidence, and [#339](https://github.com/agatte/home-hub/issues/339) Approval for the remaining project-admin integration step. A merged PR is never itself proof of deployment or hands-on acceptance.

**Native enrollment and lifecycle configuration — Dec 14, 2026 (#344):** The owner enabled Auto-add to project for `agatte/home-hub` with `is:issue is:open`, and Item added to project for issue items only → Backlog. Item closed (issue and PR items) and Pull request merged (PR items) set Done; Auto-add sub-issues remains enabled. Auto-close issue and Pull request linked to issue are disabled, as is issue-status sync. [Saved configuration evidence](https://github.com/agatte/home-hub/issues/344#issuecomment-7720378251). Board status is not authority to close an issue. GitHub closing keywords and Development links are separate issue-lifecycle mechanisms; preserve outstanding deployment and physical acceptance.

[Actual coverage reconciliation](https://github.com/agatte/home-hub/issues/344#issuecomment-7720900455) compared two unfiltered All Work TSV exports to complete paginated repository issue metadata. The first represented 84 of 104 open issues; after the owner's scoped bulk addition the second represented all 104 exactly once, with six historical closed issues retained and no duplicate or foreign rows. All 20 newly added items had Backlog status. This verifies membership and default status following manual addition, **not** a genuine automatic enrollment event. Auto-add is not retroactive; if coverage is questioned, compare the unfiltered view's native TSV export to current open repository issues and add only missing items (restore archived entries where applicable).

[December 15 membership](https://github.com/agatte/home-hub/issues/344) covered 105 of 105 open issues, including #692. For a quick check use [open issues missing from the board](https://github.com/agatte/home-hub/issues?q=is%3Aissue%20is%3Aopen%20-project%3Aagatte%2F1) with project access. Confirm a known member appears in the positive filter first. Membership alone cannot establish card status or the enrollment event.

[Owner maintenance requirement](https://github.com/agatte/home-hub/issues/344#issuecomment-7721100825): no routine manual board updates by the owner. The owner reports completing the six focused cleanup/acceptance corrections; no post-correction export was inspected. Agents maintain authoritative issue/PR checkpoints and useful Project fields at meaningful boundaries only when an existing authorized Projects capability is available. The current ChatGPT GitHub connector cannot directly edit these fields; native Codex access is not yet established. Optional custom fields may lag rather than becoming a prerequisite to development. No duplicate board, new token, bot, artificial test issue or recurring owner data entry. Use ordinary genuine issue activity for the remaining auto-add witness. Verify saved-view behavior during ordinary use, not another recurring audit.

**Historical Project Admin checkpoint — 2026-10-10 (dated evidence):** The owner-authenticated Projects API confirmed **90 items**: all **88 open repository issues** and two historical closed issues (#337 and #339), both marked Done; zero open issues missing from the board. The current Status distribution is **80 Backlog, 8 Waiting, 2 Done** (none marked Ready, In Progress, or In Review without evidence). #287 was corrected from Done to Backlog/Decision after its offline-only prototype merge; #276 is Waiting/Deployment; #253 is Waiting/Physical Acceptance; #337 is Done/None. The existing saved view **Waiting & Gates** now shows every Waiting item. These are project-field/navigation changes, **not** product deployment or physical acceptance. Evidence: [#339 reconciliation](https://github.com/agatte/home-hub/issues/339#issuecomment-6101715547).

### Direct GitHub issue searches (fallback and cross-check)

These remain useful live cross-checks, not replacements for the saved Project views:

- [All open issues](https://github.com/agatte/home-hub/issues?q=is%3Aissue%20is%3Aopen)
- [Current-horizon candidates](https://github.com/agatte/home-hub/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22horizon%3Anow%22) — inspect actual readiness before starting
- [Priority P1 candidates](https://github.com/agatte/home-hub/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22priority%3Ap1%22)
- [Recently updated issues](https://github.com/agatte/home-hub/issues?q=is%3Aissue%20sort%3Aupdated-desc)
- [Open pull requests](https://github.com/agatte/home-hub/pulls?q=is%3Apr%20is%3Aopen)

## Dated orientation checkpoint — 2026-10-08

These are **examples of current routing**, not a permanent priority list. Recheck the issues before working:

- [#246](https://github.com/agatte/home-hub/issues/246) per-light manual override persistence and [#283](https://github.com/agatte/home-hub/issues/283) Blue Yeti implementation are **closed**; don't carry them as new implementation tasks. [#334](https://github.com/agatte/home-hub/issues/334) separately owns the Blue Yeti *post-deploy physical unplug/replug* acceptance gate.
- [#276](https://github.com/agatte/home-hub/issues/276) remains the central Sonos ownership sprint. [#336](https://github.com/agatte/home-hub/issues/336) Away pause implementation is closed; [#337](https://github.com/agatte/home-hub/issues/337) assisted ShareLink authority remains open. [#274](https://github.com/agatte/home-hub/issues/274) and [#273](https://github.com/agatte/home-hub/issues/273) preserve related ownership and queue-release limitations.
- [#240](https://github.com/agatte/home-hub/issues/240) remains gated on real evidence, not another speculative replay implementation.
- [#284](https://github.com/agatte/home-hub/issues/284) and children [#287–#296](https://github.com/agatte/home-hub/issues/284) hold the staged security program; dependencies and safety gates are issue-owned.
- No production deployment, physical acceptance, or credential/device action is established by this **documentation checkpoint**. Verify live runtime separately.

## Maintenance contract

At each meaningful change of a decision or gate, update **only the owning authority** and link to it:

1. **Product decision:** PROJECT_SPEC or subsystem spec, with the governing issue/PR linked.
2. **Implementation or acceptance:** issue/PR/CI; separate operational follow-up if a hands-on or release gate survives closure.
3. **Cross-issue dependency/order:** EXECUTION_MAP; keep only a concise, dated checkpoint and links, not duplicate issue bodies.
4. **Historical audit:** leave evidence intact; add a short current-status link, never silently overwrite its original findings.
5. **Idea/research:** Future_Development until promoted with an owner and smallest evidence gate.

Check navigation when the relevant routing changes or a discrepancy appears. Leave scheduled work and unrelated history alone.

### Read-only status drift check (pilot)

Run `python scripts/check_project_admin_drift.py --live` from the repository root for an **advisory** current-issue report. It reads only GitHub issue metadata via HTTPS; `GH_TOKEN` or `GITHUB_TOKEN` may be supplied by an authorized runner when the repository is private. No credential values are printed. For offline tests or disconnected operation, use `--snapshot path/to/issues.json` (a JSON list or `{"issues": [...]}` of issue number, state, and title). Add `--strict` only when the report should exit nonzero on drift.

This pilot checks open issue owners in the **current** execution-map routing table, historical packet headings explicitly marked `(closed implementation)`, and open issue titles beginning `Post-deploy physical acceptance:` that are missing from current hub/map navigation. Old reconciliation dates are advisory. This is **not** a whole-backlog completeness audit or a GitHub Projects configuration check; it never edits issues, assumes deployment, or claims a physical test passed. Keep scheduled delivery and any future CI enforcement as separately reviewed follow-ups.

**Assistant-maintained knowledge:** Follow [KNOWLEDGE_WORKFLOW.md](KNOWLEDGE_WORKFLOW.md) for the read/capture/reconcile loop in ordinary development work. This does not authorize background activity or broaden any Git/host gate. [#365](https://github.com/agatte/home-hub/issues/365) owns knowledge continuity and advisory quality checks; [#399](https://github.com/agatte/home-hub/issues/399)/[#422](https://github.com/agatte/home-hub/issues/422) were completed and closed October 31, 2026; present-day Vault freshness remains a separate read-only verification question.

**Optional knowledge browsing:** The permanent Windows Obsidian Vault is a read-oriented mirror of reviewed GitHub Markdown. Permanent Vault reboot persistence was accepted under [#358](https://github.com/agatte/home-hub/issues/358); existing hourly-plus-login automatic refresh and issue → reviewed docs → unattended mirror delivery were operationally verified October 22, 2026 under [#399](https://github.com/agatte/home-hub/issues/399)/[#422](https://github.com/agatte/home-hub/issues/422). Both issues closed October 31 after further snapshot/backup integrity and paired no-change evidence. Those are dated acceptances, not proof of current alignment, future continuity or permission for a real-host refresh. Issue bodies/comments are not directly mirrored; personal-note AI intake ([#400](https://github.com/agatte/home-hub/issues/400)) remains unimplemented. Do not create a second editable backlog or change the host task, managed files, backups, credentials or publication settings under documentation approval.
