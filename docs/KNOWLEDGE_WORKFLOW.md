# HomeHub Agent Knowledge Workflow

> [#365](https://github.com/agatte/home-hub/issues/365) owns continuity. [Earlier workflow and trial evidence](https://github.com/agatte/home-hub/blob/5135f323c41416b7edbc137c6674bf8c29089951/docs/KNOWLEDGE_WORKFLOW.md) remain available for historical questions.
> **Authority:** [PROJECT_SPEC.md](PROJECT_SPEC.md) and subsystem specifications for product behavior; GitHub issues/PRs and Git/runtime for implementation, delivery and evidence. This page is an assistant workflow, not a second memory store or backlog.

## Purpose and limits

Make the next action easy to find. Preserve decisions and evidence once, close to the work. If the existing record answers the question, leave it alone.

The Windows `HomeHub Knowledge Vault` is a **read-oriented Obsidian snapshot** of reviewed GitHub Markdown. Only the source repository and owning GitHub issues should be edited. The existing guarded scheduled refresh has dated operational acceptance under [#399](https://github.com/agatte/home-hub/issues/399)/[#422](https://github.com/agatte/home-hub/issues/422). New manual refreshes or host configuration changes still follow the separately authorized procedure in [OBSIDIAN_PERSISTENT_VAULT.md](OBSIDIAN_PERSISTENT_VAULT.md); do not edit managed `HomeHub Source` directly or treat a local mirror's SHA as evidence of today's GitHub state.

## Choosing tools and keeping agents aligned

For unfamiliar work or recurring failures, one lead checks existing project
tools, then available integrations and the directory by product and capability.
Test the smallest uncertain step. Check actual access, setup, privacy, cost
and evidence before recommending a new service. Reuse the finding across the
team until something material changes. Skip routine surveys.

Refresh the current project instructions on assignment and before a consequential
handoff if guidance changed. Name the relevant rules in the brief. Relay any
material change to affected active work through the authorized lead. Leave idle
threads alone. One lead collects the result and verifies it at the source.

| Question | First check | Limit |
| --- | --- | --- |
| Did a HomeHub music action work? | Compare authorized Sonos observations before and after the HomeHub action. Check source, track, group, volume and playback options. | Direct playback bypasses the app. Use queue evidence and fixtures for duplicates, insertion position and long playlists. Catalog metadata cannot establish speaker state. See [#274](https://github.com/agatte/home-hub/issues/274). |
| Does the interface or camera motion work? | Reuse local browser tests, matched frames, timing and local Blender exports. | Verify bridge access first. Use only approved media for video tools. Still images cannot establish motion quality. |
| Are checks done? | One lead listens for PR check-suite changes where supported. Check state at listener startup, on events and after timeout or disconnect. | Verify the exact revision, event, run and attempt at GitHub. Monitor the separate merged push. Preserve required checks and existing holds. |
| Would a new service help? | Start with official library docs and local benchmarks. Evaluate Context7 for a specific version gap or CodSpeed for recurring performance comparisons. | Recheck account access, external reporting and cost before adoption. |
| Which AI provider does the app use? | [Lighting intent boundary](PERSONALITY_LAYER.md#lighting-intent-provider) and [synthetic evaluation](AI_SEMANTIC_LAYER.md#lighting-intent-trial). | Development tooling and household runtime configuration are separate decisions. |

## Entry points by question

| Need | Consult, then verify |
| --- | --- |
| Accepted behavior or cross-system decisions | [PROJECT_SPEC.md](PROJECT_SPEC.md), then owning subsystem spec and live code |
| Current task state, next gate, ownership | Owning GitHub issue and PR, [EXECUTION_MAP.md](EXECUTION_MAP.md) for dependencies; verify status live |
| Safe tools, Sandbox, release policy | [../AGENTS.md](../AGENTS.md), [LOCAL_WORKSPACE.md](LOCAL_WORKSPACE.md), relevant runbook |
| What actually runs on Windows or Latitude | Approved live runtime/version/health evidence; never infer from a merged commit |
| Historical causes or rejected directions | Relevant dated incident/audit and its newer issue/PR links |
| Unaccepted future ideas | [Future_Development.md](Future_Development.md) and [AI_SEMANTIC_LAYER.md](AI_SEMANTIC_LAYER.md) for AI research |
| Finding current project navigation and search | [PROJECT_ADMIN_HUB.md](PROJECT_ADMIN_HUB.md), then GitHub issues and repository search |

### Native project entry and closeout

Follow [the assigned session](PROJECT_ADMIN_HUB.md#native-homehub-workflow).
Read the relevant current instructions, issue and spec. Check newer decisions
and the actual task or PR before acting on an older note. Fetch more history
only to resolve a gap. Keep Project references in their approved context.

### Keeping an investigation within the available compute

A [lighting audit](audits/LIGHTING_AUTHORITY_AUDIT_2026_10_04.md#9-audit-integrity)
ran out of model usage before synthesis. For a broad review, return the first
verified finding with its source revision, reproduction and remaining doubt
before widening the search. A lead can reuse that evidence if the worker stops.
Give helpers distinct questions. Share the verified setup, revision and
relevant paths so each can start with its own check. Keep consequential
reviews independent.

On a follow-up, compare the affected inputs with the reviewed revision first.
Read changed sections and the failing step, expanding to dependencies when
needed. Run focused tests while iterating. Expand coverage for shared changes,
failures and integration. When several PRs must be current with the same base,
review them in parallel but stagger final branch updates so one merge does
not invalidate the next run. Use the wait for independent checks. Before
polling again, see whether the exact revision, event, run and attempt already
have a verified result. Confirm required checks on each final PR head and
the corresponding push to the default branch.

Before starting a large build, render or local model run, check other work
on that machine. If CPU or memory is tight, reduce your worker count or run
heavy jobs in sequence. Continue lighter work without stopping other sessions
or closing the owner's apps.

For visual changes, try a small representative scene or a short frame sample
first. Reuse a baseline only while its inputs match. Compare promising changes
in the full scene at the intended size with the same camera and settings.

### Cross-agent handoff

On interruption, inspect the last uncertain operation before retrying.
Use the same task if possible. If someone else must continue, link the result
and name any unresolved effect or authority. No separate handoff document,
scheduled wake or repeat assessment is required.

## Project continuity across conversations (#365)

- **Routine change.** Keep tests, review, implementation detail and check runs
  on the PR. Skip progress comments, approval transcripts, model reports and
  duplicate summaries.
- **Material decision or blocker.** Update the owning issue in place when
  useful. Say what changed, link supporting evidence and identify the next
  action. Preserve earlier evidence and owner decisions. Prefer a link over
  copying old checkpoints into every related issue.
- **Durable change.** Correct the smallest affected instruction, specification
  or runbook. Use the map for dependencies and the journal for lasting lessons
  worth browsing later. Neither needs a per-session entry. Leave dated audits
  intact. Keep private records out of GitHub.
- **Changed navigation.** In a source checkout run
  `python -B scripts/check_project_admin_drift.py --local --strict`.
  This checks links, routes and journal structure. Check live facts only
  where they matter. Depend on [actual delivery evidence](https://github.com/agatte/home-hub/issues/365#issuecomment-7725143345)
  for a Vault claim. Do not trigger a refresh to finish a source change.

## Where new knowledge belongs

| New information | Durable home |
| --- | --- |
| New cross-system accepted product policy | `docs/PROJECT_SPEC.md` through reviewed change |
| Accepted subsystem semantics/invariants | Owning subsystem spec + regression tests |
| Implementation bug, remediation, PR review and CI | Owning GitHub issue/PR, code/tests |
| Next gate, coordination or dependency across issues | Owning issues and concise dated `EXECUTION_MAP.md` pointer |
| Host workflow or runbook corrections | Relevant runbook / `LOCAL_WORKSPACE.md`, with authorization and evidence |
| Research or proposed model experiment | `Future_Development.md` or `AI_SEMANTIC_LAYER.md` and a bounded owner, clearly non-authoritative |
| Historical observation | Dated incident/audit plus newer status link, not rewritten history |

Update docs proportionally. A routine code change doesn't require touching every index. A factual contradiction does require a focused correction or tracked gate; do not silently resolve uncertain product behavior.

## Deterministic checks before an AI index

Use the existing **advisory** `python scripts/check_project_admin_drift.py --live` where live authenticated issue metadata is available, or `--snapshot <fixture.json>` for offline tests. It checks current issue routing, explicit closed packets and missing links to open physical acceptance gates. It does **not** prove board completeness, deployment or physical acceptance. Future enhancements should be read-only/report-first with fixed tests and reviewed corrections, not an LLM silently rewriting specs.

Add `--check-journal` for an advisory review of dates, links and repeated text. A later issue edit can be unrelated. Only investigate discrepancies that affect the decision at hand.

For model-assisted knowledge review, use bounded, sanitized evidence with source links, distinguish `supported`/`conflicted`/`unknown`, and reject invented current-status claims. A local LLM is optional: benchmark it against deterministic extraction and a cloud baseline before introducing a runtime, model downloads or system services. The bounded [local-model evaluation #366](https://github.com/agatte/home-hub/issues/366) belongs to Sensing & Intelligence, not Project Admin's knowledge authority. Follow the authority classes and provider-neutral policy in [AI_SEMANTIC_LAYER.md](AI_SEMANTIC_LAYER.md). AI output must not directly command HomeHub devices or claim physical presence.

## Independent synchronization and authorization gates

- Follow [publication and live-system boundaries](../AGENTS.md#publishing-and-live-system-boundaries). Group approvals for related effects within the authorized scope.
- The [prior Windows checks](https://github.com/agatte/home-hub/blob/5135f323c41416b7edbc137c6674bf8c29089951/docs/KNOWLEDGE_WORKFLOW.md#independent-synchronization-and-authorization-gates) are dated evidence. No manual host refresh follows from a documentation change.
- Any replacement bundle installation or Task Scheduler action change requires **separate explicit host authorization**; the existing task may not be manually started, overwritten, or repaired on this development approval. No generic host agent, blind Git update, Vault backup cleanup or wider real-host bridge authority is granted.
- Any new refresh mechanism must verify exact source commit, sealed manifest, target identity, ACLs and preservation of `.obsidian`, personal notes and previous snapshots. On unexpected state, refuse and retain evidence.
- Repo changes can be made while a host mirror is stale. Report the mirror's verified SHA, never suggest it is always current.
