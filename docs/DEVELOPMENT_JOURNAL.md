# HomeHub Development Journal

> **Purpose:** a compact, dated reading view of meaningful development conversations, decisions, discoveries and recovery points. It is not a live task tracker, a raw chat archive or product authority. Recheck the linked owning issue, latest comments, PR and runtime before acting. [Continuity rules](KNOWLEDGE_WORKFLOW.md) · [Project command center](PROJECT_ADMIN_HUB.md) · [#365 trial](https://github.com/agatte/home-hub/issues/365).

## Resume and browse

- Active goals and gates: [Execution map](EXECUTION_MAP.md) and the [live project board](https://github.com/users/agatte/projects/1).
- Accepted decisions: [Product specification](PROJECT_SPEC.md) and relevant subsystem specs.
- Unimplemented ideas: [Future development index](Future_Development.md); do not silently promote ideas into active work.
- Historical lessons: [dated audits](audits/) and issue/PR evidence.
- Detailed chronological checkpoints: owning issue/PR comments. They are not directly mirrored here; links provide the detail on demand.

## Recent meaningful sessions

### 2026-12-31 — Check hosting and the installed release separately

[Household hosting](https://github.com/agatte/home-hub/pull/869) shows live
party and playback status. Guests with tickets still see Last Call and
closing notices. An earlier queue failure led to explicit favorite selection
for playback. Speaker tests used simulated devices and the optional room
level check used synthetic microphone readings.

The owner confirmed that the HomeHub and Home Bar releases passed their
deployment checks. The running HomeHub revision matched the intended build.
Use the latest confirmed result in [#666](https://github.com/agatte/home-hub/issues/666)
before preparing any further release.

**Next:** Verify playback and guest notices during
[hosting](https://github.com/agatte/home-hub/issues/140). Keep real provider,
guest gateway and optional browser microphone checks separate from the
deployment result. The [room comparison](https://github.com/agatte/home-hub/issues/137)
remains available on demand.

### 2026-12-30 — Separate the installed release from the room check

The [December 30 server release](https://github.com/agatte/home-hub/issues/666)
included [the comparison](https://github.com/agatte/home-hub/pull/866).
The earlier [Windows update](https://github.com/agatte/home-hub/pull/865)
followed its server check. Manual Sleep and explicit wake worked during
the owner check. Room recognition and camera brightness remain separate
questions. Several earlier pastes stopped before deployment because their
starting revision came from an older release.

**Next:** Use [#137](https://github.com/agatte/home-hub/issues/137) for
the optional room comparison. Start any future release from the latest
verified postflight. Do not replay the previous handoff.

### 2026-12-29 — Hosting through Household (#140, #141)

Guests can reach the party menu, order tracking and guest controls after
accepting an invitation. An accepted host Social request asks Home Bar
to open ordering. Check that result separately. Scene changes leave an
open bar available until the host ends it.

**Next:** Verify the guest experience on the phone through
[#141](https://github.com/agatte/home-hub/issues/141). Keep event and host
controls in [#140](https://github.com/agatte/home-hub/issues/140).

### 2026-12-15 — Reducing owner work after successful restores

The [B2 recovery](https://github.com/agatte/home-hub/issues/97#issuecomment-7743783886)
and owner-reported WD backup and independent restore succeeded. Repeated
passwords, manual receipts and helper troubleshooting made the process
unacceptable. [#504](https://github.com/agatte/home-hub/issues/504) now
favors direct delivery, tested interactions and a single record of each
decision. Preserve both proofs without replay.

**Next:** Use the [routine recovery design](WD_BACKUP_REPLICA.md#routine-restic-workflow)
for future work. Scheduling and alert delivery remain unverified.

### 2026-12-14 — Native entry, recovery boundaries and independent progress

[The owner corrected #504](https://github.com/agatte/home-hub/issues/504#issuecomment-7722544889)
after backup timing repeatedly displaced independent engineering. The
desktop listed HomeHub Operations and a separate project-only ChatGPT
homehub Project. A local instruction pointer now routes short requests to
the owning issue and repository. No private sources were transferred.
The existing drift checker gained a local link and journal check.
Fresh-session discovery and owner usability still need real-world evidence.

[One retirement candidate](https://github.com/agatte/home-hub/issues/504#issuecomment-7722152007)
contained an ignored database and log despite a clean ordinary status.
[The D mapping](https://github.com/agatte/home-hub/issues/217#issuecomment-7722142905)
changes how to interpret a missing historical C path. Keep the original
unresolved. [WD local and encrypted B2 offsite](https://github.com/agatte/home-hub/issues/97#issuecomment-7721919626)
are the intended destinations. Exclude F: and preserve the original audit.

**Next:** Observe a genuine short request and [natural delivery](https://github.com/agatte/home-hub/issues/365).
Keep the approved B2 proof first in recovery, then review WD isolation.
Neither operation authorizes Vault movement or worktree retirement.

### 2026-12-14 — Actionable backlog and native Projects enrollment (#344, #504, #365)

The owner installed the shortened native-Codex-first Project Instructions.
[PR #684](https://github.com/agatte/home-hub/pull/684) reconciled the
recovery-first roadmap; all five postmerge jobs passed. The stale #461,
#157 and #365 opening anchors now reflect actual acceptance rather than old
implementation gates. Read-only Sandbox triage identified 91 named
ancestor-aligned worktrees without an exact open-PR match, not retirement
eligibility. Preserve unique work and recovery-first safeguards.

The owner configured native issue-only enrollment, Backlog defaults and
one-way completion status, disabling automatic issue closure and PR-link
promotion. [#344 configuration](https://github.com/agatte/home-hub/issues/344#issuecomment-7720378251).
The [second All Work export](https://github.com/agatte/home-hub/issues/344#issuecomment-7720900455)
verified all 104 open issues exactly once (up from 84), plus six closed
issues; all 20 added items were Backlog. The owner reports correcting
six active cards. [Explicit preference](https://github.com/agatte/home-hub/issues/344#issuecomment-7721100825):
no recurring manual board maintenance. Issues/PRs remain authoritative;
optional fields may lag if direct authorized Projects access is unavailable.

**Next:** observe genuine auto-add behavior during ordinary issue activity;
no artificial issue or additional automation. Continue compatible #504 work
without making it wait for board fields or the time-gated #97 first proof.
Actual Vault delivery and overall workflow acceptance remain separate.

### 2026-12-14 — December 13–14 · Development setup, lighting and recoverable backups (#504, #679, #97)

The owner moved the Dec 12 audit after the setup and recovery milestones.
[PR #681](https://github.com/agatte/home-hub/pull/681) merged at `bd9c5788`;
[owner-reported Latitude postflight](https://github.com/agatte/home-hub/issues/679#issuecomment-7680438754)
was healthy. Natural lighting acceptance remains open. The D-compatible
[Sandbox restart](https://github.com/agatte/home-hub/issues/504#issuecomment-7689425314)
passed; retain the guarded fallback.

[PR #683](https://github.com/agatte/home-hub/pull/683) made practical native
engineering the default; full master CI passed. The
[accepted Phase 2A result](https://github.com/agatte/home-hub/issues/504#issuecomment-7716524179)
demonstrated four Windows diagnostic categories, two native one-time approvals
and no owner PowerShell relay. That finite grant is exhausted; strict MXC
and wider host/production access are not established. Reuse this useful result,
not another qualification exercise.

The old WD writer's 512 MiB limit cannot cover the 4.28 GiB snapshot.
The historical B2 repository is preserved but its password was not recovered.
Use standard signed Restic and a fresh private B2 bucket. The independent
password custody, saved reader, four trust corrections and prior reviewed
artifacts are preserved. The Dec 14 same-day attempt stopped before SQLite
open at producer-mode; do not repeat it. The owner reported roughly 4.5 hours
of backup command relays and selected direct native execution wherever permitted.
[Dot released ownership](https://github.com/agatte/home-hub/issues/97#issuecomment-7716769425);
HomeHub Operations accepted #97. The
[approved Option A first proof](https://github.com/agatte/home-hub/issues/97#issuecomment-7717887881) is
time-gated on the next successful normal producer, with a $1 estimated
ceiling, one scoped writer/init/backup and independent restore. No transfer,
restore or schedule change yet. Separate PC stability clearance is required
before the large Windows restore.

The [owner's revised sequence](https://github.com/agatte/home-hub/issues/504#issuecomment-7717434867)
puts recovery, consolidation, workflow/knowledge and the original audit
before Option B (native Latitude access and bounded release). Preserve
#631, #563's boot-identity hold and all credential, host and deletion gates.
Compatible source-only work can continue during the snapshot wait. Current
issue records outrank this dated summary; source publication is not Vault delivery.

**Next at this dated checkpoint:** Proceed with compatible work under #504 while retaining the scheduled #97 proof.

### 2026-12-12 — Website and kiosk maintenance (#666)

[PR #667](https://github.com/agatte/home-hub/pull/667) merged at `5b3ffb4e`.
Home labels its display previews as examples, kiosk navigation distinguishes
controls from read-only previews, and status copy distinguishes a selected
Sonos target from confirmed playback and report age from sensor time.
[Master CI passed all five checks](https://github.com/agatte/home-hub/actions/runs/49014604426).

The [maintenance audit](https://github.com/agatte/home-hub/issues/666#issuecomment-7658014434)
found that leaving Personalization during initialization could leave a mood
poll running. [PR #668](https://github.com/agatte/home-hub/pull/668)
merged at `a25dab55` and ties the five-second interval to the
mounted page, including the Quiet Atlas route. With delayed mocked responses,
the cumulative mood requests at 0, 5, 10 and 15 seconds after release fell
from 1/2/3/4 to 1/1/1/1. Mounted checks cover normal polling and teardown.
[Batch 2 scope](https://github.com/agatte/home-hub/issues/666#issuecomment-7658197786).
[Master CI passed all five checks](https://github.com/agatte/home-hub/actions/runs/49016407025).

The five-minute diagnostic weather poll now belongs to the connected Insights
board. The board owns cleanup and requests a report at each opening. In phone
and kiosk mocks, cold Home weather GETs fell from two to one.
[PR #669 and master CI](https://github.com/agatte/home-hub/issues/666#issuecomment-7658733595).

Batch 4 repaired stale frontend fixtures and navigation smoke checks on master
`83286cb1`. [PR #670 and master CI](https://github.com/agatte/home-hub/issues/666#issuecomment-7659051729).

The batch 5 candidate loads the read-only Bandit snapshot when both Music
tools and Listening insights are open. Both Music routes recorded one fewer
cold GET in phone and kiosk mocks. First reveal and explicit refresh each
read once. Reopening keeps the snapshot until the route exits.
[Batch 5 scope](https://github.com/agatte/home-hub/issues/666#issuecomment-7659051729).

Batch 5 awaits direct review and exact-head CI. Deployment and physical
phone and kiosk acceptance remain separate.

**Next at this dated checkpoint:** Review the Batch 5 head and CI before any separate device acceptance.

### 2026-12-12 — Settings connection freshness Cloud trial (#504)

After the owner narrowed the GitHub installation to four selected repositories,
the approved successor used the sole HomeHub checkout on the pinned source base.
Settings → Overview now offers a read-only **Refresh connections** button on
the existing bounded `/health` check. It shows the browser-local time of the
last valid response. A pending, failed or invalidated check leaves only a
historical timestamp and clears the HTTP-derived status. Live updates still
report the browser's own WebSocket independently.

Mounted tests use mocked health responses, visibility and time to cover
overlapping triggers, timeout, invalidation and recovery. [PR #664](https://github.com/agatte/home-hub/pull/664)
merged to 5abc4ac1 after exact-head CI and direct review; 601 tests and all
five master checks passed. Final authorization to green master took 18m04s
(50m55s from initial assignment including permission correction), no owner
prompt/result relay or separate model reviewer during implementation.
Production use and original #504 acceptance remain open. [Measured
closeout](https://github.com/agatte/home-hub/issues/504#issuecomment-7654929066).

**Next at this dated checkpoint:** Keep deployment and owner verification separate from the Cloud source result.

### 2026-12-12 — Workflow simplification and model routing (#504)

Owner selected native Cloud as the preferred ordinary source route after
#664. Keep one coordinator, native task recovery, focused direct review for
low-risk work and protected CI; reserve independent review for consequential
risk. Retain guarded Windows-specific execution; do not require it for Cloud.
Astra6.3 is a preferred native model for hard work; active Sandbox remains
0.166.0 and the staged 0.177.3 correction remains held. Current native Windows
MXC is a promising prospective simplification, not yet qualified or approved
on the host. Historical wipe recovery remains closed. No service, MCP,
credential, security, host or production changes. [Decision and evidence](https://github.com/agatte/home-hub/issues/504#issuecomment-7655469855)
· [Workflow](PROJECT_ADMIN_HUB.md#direct-dot-coordination)
· [Local boundary](LOCAL_WORKSPACE.md#protected-windows-sandbox--host-boundary).

**Next at this dated checkpoint:** Apply the routing decision to the next real task and record actual effort evidence.

### 2026-12-11 — Journal calendar rollover Cloud trial (#14, #504)

The approved source-only trial reproduced a stale TODAY label across Indianapolis
midnight with a fake clock. The Journal now reconciles its seven-date window at
midnight, on tab resume, and on Refresh. It keeps the selected date available
when it ages out and discards its recent-event coverage. Synthetic fixtures cover
both DST transitions, skipped days, request races, and timer/listener cleanup.
The scoped PR records the Cloud task identity and verification results. Broader
Replay acceptance and production validation remain open. [Acceptance packet](https://github.com/agatte/home-hub/issues/14#issuecomment-7607819152).

The aggregate CI source from #661 landed at `f25f2816`. The owner activated
the master ruleset, and this trial rechecked the effective PR requirement,
strict current-base `Required CI` from GitHub Actions, and required review-thread
resolution. Native auto-merge is disabled. Final-head review remains a separate
integration gate. [Protection activation receipt](https://github.com/agatte/home-hub/issues/504#issuecomment-7607723250).

**Next at this dated checkpoint:** Keep broader Replay and production validation open.

### 2026-12-10 — Apartment Canvas D: artifact cutover (#217)

The owner assigned this bounded storage milestone to ChatGPT. Future artifacts
use host `D:\HomeHub-Data\artifacts\apartment-canvas`, exposed as
`C:\Work\ApartmentCanvasData`; the original C: artifact folder remains intact
and cannot be retired without separate exact-folder approval. The
[canonical runbook](dashboard/APARTMENT_CANVAS_RUNBOOK.md) replaces old launch
routing and identifies intentional C: toolchain dependencies.

Direct work preserved both D-side compatibility fixes as maintained scripts,
updated active instructions/launcher, and added 17 passing synthetic regressions.
Normal mapped sample/full verification passed; a separate normal full-stage
proof wrote fresh matching posters and a manifest without rerendering the clip.
All 921 sealed input entries reverified; original C-tree metadata (10,825 files),
selected source/log hashes and `cutover-originals` were unchanged. [Evidence](https://github.com/agatte/home-hub/issues/217#issuecomment-7610214876).

Codex task `b3c2928ba11344179f19f5a7b3a7b963` failed before edits on missing
authentication; there was no completed delegation, independent model review or
completion-token telemetry. No credential changes/retries were attempted.
Protected WSB/host-task inspection, HD owner playback acceptance and retirement
remain separate gates. Atmospheric work stays parked; the managed Vault was
untouched and its delivery was not verified.

**Next at this dated checkpoint:** Collect owner playback evidence independently of original-folder retirement.

### 2026-12-10 — Delivery audit and aggregate CI candidate (#504)

The owner approved documenting the delivery audit and starting improvements.
In the 60-run CI sample, successful PR runs took a median of 4m12.5s and
master runs 4m26s. Recorded coordination failures show avoidable delay outside
CI, without establishing full delivery-time attribution. The sample covers Actions durations only. [Audit](https://github.com/agatte/home-hub/issues/504#issuecomment-7606672917) · [Owner approval](https://github.com/agatte/home-hub/issues/504#issuecomment-7606866837).

The source candidate adds `Required CI` using the existing scope and suite
results. The next gate is exact-head review and hosted CI evidence. Server
enforcement needs separate owner approval. The [staged proposal](PROJECT_ADMIN_HUB.md#december-10-delivery-audit-and-proposed-ci-gate-504)
also records direct execution ownership, coherent batches, and a prospective
source-only Codex Cloud trial. The managed Vault was untouched and delivery
was unverified.

**Next at this dated checkpoint:** Verify protection activation and the scoped Cloud trial before claiming improvement.

### 2026-12-10 — Normal Travel and app cycle acceptance (#149)

The owner accepted the normal Travel and app cycle. Retry and recovery
behavior remain outside that acceptance. The larger lifecycle candidate's
held review remains blocked. [Owner acceptance](https://github.com/agatte/home-hub/issues/149#issuecomment-7606196090).

**Next at this dated checkpoint:** Preserve the hold on retry and recovery behavior outside the normal cycle.

### 2026-12-08 — Milestone continuity and handoff correction (#504)

The Travel Mode assignment produced source-only [#656](https://github.com/agatte/home-hub/pull/656),
[#657](https://github.com/agatte/home-hub/pull/657) and [#658](https://github.com/agatte/home-hub/pull/658),
with green post-merge CI. Dot completed overnight engineering and
operation-specific wakes fired, but the primary assignment was not
reconciled after a separate task closed and attention moved to Lounge work.
The [continuation audit](https://github.com/agatte/home-hub/issues/149#issuecomment-7531751067)
records the gap and the independent-review blocker; the larger lifecycle
candidate is unmerged, undeployed and not accepted. Do not retry the blocked
review. Actual Return Home validation remains a separate gate.

The [Concierge admission checkpoint](https://github.com/agatte/home-hub/issues/262#issuecomment-7535912177)
then confused a temporary worker constraint with a reason not to prepare a
Dot handoff. The owner transferred #262 after [scope recovery](https://github.com/agatte/home-hub/issues/262#issuecomment-7536024239);
[guarded admission](https://github.com/agatte/home-hub/issues/262#issuecomment-7536048352)
followed the Lounge closeout. Clarify in the existing coordination contract:
prepare approved handoffs despite contention; continue non-conflicting
planning; reconcile the primary checkpoint at each closeout/focus switch.
No new scheduler, runtime or permissions. Long-term prompt-free continuity
and autonomous quota-reset recovery are still unproven; #504 remains open.

**Next at this dated checkpoint:** Measure continuation prompts and handoff losses in ordinary work.

### 2026-12-06 — Bounded Journal incident inspection (#14 / #504)

The Journal candidate reads the selected Indianapolis calendar day through
the existing activity, lighting and Sonos feeds. Each source reads at most
six overlapping pages. An exhausted query or a page that reaches past the
day's start can yield a bounded result. A rolling cutoff inside the day,
truncation, page drift or a tie spanning pages leaves coverage incomplete.
Offset queries cannot establish a stable snapshot. Review clarified that
recorded legacy modes can differ from the effective house state or activity
during an Away hold. The Journal labels those modes and ScreenSync triggers
as recorded evidence and keeps zero distinct from missing light settings.
Indianapolis clock times include EDT or EST. Paging and timeline ordering
retain the microseconds supplied by the feeds.

Sandbox verification passed the 21 existing event-query tests, 18 targeted
frontend tests, Svelte diagnostics, production build, and synthetic compiled
desktop and mobile checks. This is source-only verification, not a deploy,
real incident reconstruction or evidence of physical light changes. Broader
#14 acceptance remains open. See the [owner scope](https://github.com/agatte/home-hub/issues/14#issuecomment-7466544135),
[independent review](https://github.com/agatte/home-hub/issues/14#issuecomment-7466894232),
and [delivery trial](https://github.com/agatte/home-hub/issues/504) for exact
integration evidence.

**Next at this dated checkpoint:** Track integration evidence on #14 without inferring live acceptance.

### 2026-12-06 — Direct Dot orchestration (#504)

The owner selected direct Dot coordination after a native Work trial
completed three preflight-only executions without launching a worker.
Sandbox reads and launcher identity checks succeeded; premature turn
completion and hourly continuation gaps caused the observed stall.
[Work trial closure](https://github.com/agatte/home-hub/issues/504#issuecomment-7465946522).

Direct Dot ownership then delivered the real #431 synthetic evaluator
([#653](https://github.com/agatte/home-hub/pull/653)): transfer to merge
17m08s, to green master 22m29s, one guarded implementation and one independent
review, 108 tests plus 20 subtests, zero CI reruns or avoidable owner
continuation prompts. The owner reported receiving the completion
notification. [Trial evidence](https://github.com/agatte/home-hub/issues/504#issuecomment-7466316233).
No fallback wake was needed; post-turn resumption is untested. Adopt
the [direct coordination contract](PROJECT_ADMIN_HUB.md#direct-dot-coordination)
for assigned milestones, with Work optional and no additional permissions.
Original #504 acceptance, a second genuine trial, natural Vault delivery
of this change and real Music capture acceptance remain separate gates.

**Next at this dated checkpoint:** Observe the next genuine delivery and check natural Vault synchronization.

### 2026-12-06 — Native iPhone listening evidence qualification (#431)

The local evaluator matches fictional capture receipts to a bounded
ground-truth session and reports coverage, duplicates, no-play false positives,
unknowns and timing error as aggregates. Receipt arrival carries no start
evidence. Repeated plays require distinct, unambiguous matches. The
[controlled evaluation procedure](APPLE_MUSIC_LASTFM_NO_DEVELOPER_FEASIBILITY_431.md#future-owner-present-controlled-evaluation)
specifies a future owner-present test of locked/background and library coverage.

The Sandbox implementation used an isolated checkout. Coordinator
verification passed 108 tests plus 20 subtests and Ruff; a separate Codex
review found no blockers. [Implementation and review evidence](https://github.com/agatte/home-hub/issues/431#issuecomment-7466104048).

**Next:** Separately approved controlled iPhone qualification.
The synthetic checks leave iPhone and provider accuracy and original #431
acceptance open. [Owner scope](https://github.com/agatte/home-hub/issues/431#issuecomment-7465978495)

### 2026-12-05 — Apple Replay capture and local rank evidence (#431)

The owner approved weekly capture from a single annual Replay share link after
one successful retrieval showed 100 unique, ordered song IDs and the first
three ranks matched the owner’s screen. The local implementation starts
default-off, uses a private grant file, and stores the latest complete snapshot
and bounded rank changes in the existing SQLite settings table. Canonical taste
uses only the current exact song rank. Playback trust and listening evidence
retain their existing sources.

The implementation is in `apple-replay-sync-431-20261205` at base
`c3d8347425f99672be2b45d1705dc60886f31904`. Offline verification passed 66
focused tests and 938 tests across the broader music and scheduler paths.
Independent verification found and corrected a missing navigation-intent URL
on a live Apple page and a dropped provider identity in discovery. The corrected
parser retrieved 100/100 exact public-example IDs, and 87 focused Replay and
discovery tests passed. The pre-remediation independent run passed 154 tests.
Review `dcc900e7bb88473d8be4b4340220a5f9` held the candidate for exposed preview
scores and rank provenance, artist-wide bleed from track rejection, and
grant-file permission and symlink checks.

The local remediation retains Replay-adjusted ordering and reports scores,
preferences, and reasons calculated without Replay in shared previews.
Track rejection applies to the targeted track and direct artist rejection
applies to that artist. Negative preference still blocks the rank bonus.
The Latitude reader opens the grant without following symlinks or blocking
on FIFOs and checks file type, owner, and permissions on the opened descriptor
before a bounded read. Grant deletion or replacement takes effect on restart.
Privileged debug SQL and full SQLite backups can still expose stored ranks.

The Windows Sandbox run passed 966 Replay and affected music tests with
disposable data and blocked outbound network. One native POSIX filesystem
test was skipped. Simulated POSIX tests covered the open flags, file-type,
owner and mode checks, and refusal of symlink opens. Ruff and Git whitespace
checks passed.

The candidate remains uncommitted, pending review of the remediation,
separate integration authorization, native Latitude grant verification, first
live owner capture and a real weekly refresh. Individual native iPhone
playback acceptance under #431/#254 remains open.
[Operator validation](APPLE_REPLAY_SYNC_431.md)

**Next at this dated checkpoint:** Keep [#431](https://github.com/agatte/home-hub/issues/431) open for native playback and weekly refresh evidence.

### 2026-12-05 — Owner terminal recommendation preview (#431)

The owner selected a one-shot trial of the real recommendation pipeline.
[Bridge #649](https://github.com/agatte/home-hub/pull/649) merged at
`5bdc239d55c818c5282349f8ed5222450ca43859`. The terminal runner applies
canonical taste, imported profile and exact approval evidence from an
owner-supplied offline snapshot. It uses seeded discovery only to avoid the
ordinary baseline's separate queries. Output is local catalog suggestions.
The implementation and disposable provider/database verification are in
`431-owner-preview-20261205`. The actual owner trial has yet to run.

The local candidate addresses the three independent review findings with
explicit preview TLS trust, a grant recheck at dispatch, and a shared
deadline and interruption for SQLite preflight and canonical queries.
Guarded Windows checks passed 170 tests and 15 subtests with disposable
SQLite snapshots and mocked providers.
[Independent findings](https://github.com/agatte/home-hub/issues/431#issuecomment-7446899472).

**Next:** Coordinator verification under the owner's conditional integration
approval. The later trial requires the owner, a consistent rollback-journal
snapshot, a Last.fm key entered at the hidden prompt and explicit per-run
consent. [Owner instructions](APPLE_MUSIC_LASTFM_NO_DEVELOPER_FEASIBILITY_431.md#owner-terminal-preview-2026-12-05) · [Conditional approval](https://github.com/agatte/home-hub/issues/431#issuecomment-7443803828).

### 2026-12-05 — Confirmed preference activation candidate (#131)

[Stage 1 #647](https://github.com/agatte/home-hub/pull/647) merged and deployed at `d618bc903b68c5dac5ea1a5f76a8fb53d9d6236b`. Exact master CI passed, Latitude backend and tunnel active, build `d618bc90` healthy, invocation journal errors zero. Before and after: legacy, persistence unblocked, 15 stored contexts and 20 fixture-context entries. [Deployment](https://github.com/agatte/home-hub/issues/131#issuecomment-7439256092) and [owner browser witness](https://github.com/agatte/home-hub/issues/131#issuecomment-7439309023) establish the hardened Stage 1 operational rollback baseline; counts do not prove identical values or a live rollback exercise.

Stage 2 is the separately approved code-owned creation-gate change only. Genuine authorized acceptance may now create schema 2 and record exact confirmed targets; startup, recalculation, reset and legacy values do not invent confirmation. Tests exercise the enabled release default and explicitly disable the gate for the Stage 1 read/recalculate and reset contracts. No change to owner authority, lighting dispatch safeguards or correction/forget semantics. [Owner approval and scope](https://github.com/agatte/home-hub/issues/131#issuecomment-7439421940). Exact-head CI and review required before conditional integration; separate deployment approval, then real authorized acceptance and subsequent preference/provenance verification. No synthetic live acceptance or forced rollback. #131 remains open through its original per-action autonomy criteria.

**Next at this dated checkpoint:** Require deployment authority and actual preference provenance before acceptance.

### 2026-12-04 — Hardened brightness preference compatibility candidate (#131)

Stage 1 keeps the code gate for creating schema 2 off. Authorized legacy acceptance saves ordinary brightness with unknown provenance. Existing v2 files keep explicit confirmations under owner or explicit-key acceptance and reset. Edit and forget use direct owner access in Settings → Learning, affect future preference only, and retain raw-value and revision fences. Malformed explicit slots block persistence and preserve the original bytes. [Review findings](https://github.com/agatte/home-hub/issues/131#issuecomment-7429979207) · [Rollout scope](https://github.com/agatte/home-hub/issues/131#issuecomment-7429988765).

Claims expire at 60 minutes. Brightness claims and synchronous preference commits are serialized before dismissal broadcasts. A newer claim retires earlier pending offers that overlap in the same exact slot, and fences older queued physical requests for shared fixtures even if the newer save fails. Context, reset and freshness are checked before saving and before immediate dispatch. The persistence and physical portions of the receipt describe their respective outcomes.

Desktop and iPhone notifications offer **Review suggestion** only for a configured direct LAN HTTPS owner origin. Otherwise the notification supplies the exact ID for review in Settings → Learning → Suggestion History on home Wi-Fi. The owner can unlock in More, then review the same ID and explicitly respond. Already-sent mutation buttons fail authorization. The mounted Home keeps its normal house-state and Hue gates.

Offline verification passed 327 pytest tests and 28 subtests, with three full-entrypoint checks deselected. The final receipt delta passed its 95-test backend rerun and six native Node checks. The broader native run passed 20 checks. Ruff and the Git whitespace check passed. Local Vitest and the Svelte build tooling were absent. Independent delta review passed 84 backend and 17 native Node checks but reproduced two residual compatibility issues. The direct final fix requires browser-canonical owner origins (otherwise exact-ID history fallback) and displays two-part legacy effective slots as weather not recorded, never confirmed. Targeted regressions passed 25 backend and 18 native Node checks; Ruff and whitespace checks passed. [Review and fix evidence](https://github.com/agatte/home-hub/issues/131#issuecomment-7431702601). Hosted CI, integration approval, actual deployed legacy baseline and device validation remain pending.

**Next:** Independent delta review and hosted CI, then separate Stage 1 approval, deployment and verification with legacy storage. Verify actual desktop and iPhone notification behavior, direct LAN HTTPS trust, owner reload, kiosk loopback and receipt rendering. Stage 2 requires separate approval for the code-gate change. A later v2 rollback targets the verified hardened Stage 1 release. The earlier `6ab36119` witness covered file-format compatibility only. Power-loss durability, live behavior and owner acceptance remain pending. [Compatibility bridge #640](https://github.com/agatte/home-hub/pull/640).

### 2026-12-04 — Lighting preference compatibility bridge (#640 / #131)

[Draft #640](https://github.com/agatte/home-hub/pull/640) is the bounded response to verified loss of accepted brightness on recalculation. Initial schema-2 candidate was rejected because pre-bridge rollback could not read its envelope. The revised bridge retains the existing plain-map format on legacy acceptance/recalculation/reset, and reads and preserves an already-existing schema-2 snapshot without migration. Legacy acceptance is still an ordinary learned value; do not invent explicit provenance or backfill historical suggestions. Inferred colors remain adaptable; existing slot specificity is unchanged. Separate approved activation is required only after a separately approved bridge deployment is verified as a usable rollback target. No automatic rollback changes.

Lighting-only snapshot authority is the canonical file. Unique same-directory temporary file, file fsync, atomic replace, and POSIX directory fsync distinguish not committed, committed, and unknown outcomes. Metadata registration is prepared before the value commit and remains a projection (counts/version may describe an attempted commit). Known committed memory is published; unknown/malformed storage abstains and blocks writes. Windows atomic visibility is not power-loss durability; concurrent external writers/multiple learner instances are unsupported. Legacy and schema-2 empty snapshots remain valid; empty per-fixture records do not. Batch accepted targets must match the offer, including equal complete functional L3/L4 pairs, without silently expanding consent. Persistence outcome is separate from guarded physical application/acknowledgement. The shared receipt parser handles definite unsaved, uncertain and older receipts.

One reset request owns reset through all storage and database work; overlapping requests receive 409 before mutation. Failure releases request ownership but leaves the learning fence closed until deliberate retry/restart. Revision checks reject stale recalculation/acceptance/dispatch; successful reset atomically empties the current format. Existing adjustment history is not erased and may be inferred again, never reconstructed as explicit authority. Acknowledged physical writes are not undone. Exact-context revoke/default/inference and pair semantics remain a later product decision; no revoke endpoint or new capture.

Evidence: local worktree `131-explicit-preference-review-20261204` at `79e162ad`; current parent `ec9644a7` with unrelated upstream changes preserved. [Bridge implementation](https://github.com/agatte/home-hub/pull/640#issuecomment-7416246123) 227 tests +28 subtests and 73 focused; [review remediation](https://github.com/agatte/home-hub/pull/640#issuecomment-7426124032) 305 tests +28 subtests and 3 Node parser tests. [Independent delta review](https://github.com/agatte/home-hub/pull/640#issuecomment-7426813858) independently ran 302 tests +28 subtests and 3 parser tests, excluding three main-import WS tests; request changes for overlapping reset ordering and empty fixture records. Direct final narrow fix: reject second reset before mutation, release failed request ownership without opening the fence, validate nonempty per-fixture fields. 102 focused tests passed including paused-reset concurrency, failed retry, and byte-preserving malformed legacy/schema-2 cases. Earlier broad results belong to the earlier candidate; final head requires hosted CI (Vitest unavailable locally), proportionate final review and specific data-integrity integration approval. No production changes, deployment, activation or owner acceptance.

**Next at this dated checkpoint:** Review the exact #640 candidate and retain the [#131](https://github.com/agatte/home-hub/issues/131) data-integrity gate.

### 2026-12-04 — Codex execution recovery and learning review (#504 / #131)

The owner questioned low Codex utilization. Morning launches had been refused before registry admission by inherited Git configuration; direct tests were not model execution. Native CLI login status confirmed ChatGPT authentication. A previously reviewed process-local recovery enabled genuine #640 review `1a73c0acbf2d448fa8538babd2936ae2` (335,923 input / 291,072 cached / 3,380 output), which requested changes for rollback, partial persistence, reset interleaving and paired-target consistency. The seven-day registry report showed 96 completed tasks, 6 failed and one running at measurement; 93.35% cached input. [#504 audit](https://github.com/agatte/home-hub/issues/504#issuecomment-7413948230). Owner dashboard moved from 100% to 98% to 88% five-hour remaining during actual tasks; strong practical correlation, not exact account or charge attribution. [#641](https://github.com/agatte/home-hub/pull/641) established evidence-backed delegation reporting.

Owner-approved [#642](https://github.com/agatte/home-hub/pull/642) permanently handles the exact triplet at participating worktree Start/Resume ingress without weakening Worker or lifecycle checks. Sol implementation and fresh independent review completed; final Windows tests 38 passed plus 56 subtests, pre/post-merge CI green. Merged `1c35f5ef`; exact installed blob and rollback verified, unrelated dirty files preserved. Normal unnormalized Start completed genuine #131 design task `fd71a2bdefbe461583b65b90c4b325ba` (238,424 input / 194,432 cached / 3,702 output), no candidate changes. [Operational evidence](https://github.com/agatte/home-hub/issues/504#issuecomment-7414882512). Resume is offline-tested only; injector and removal-failure fault injection remain unverified. #504 original throughput acceptance remains open. No production changes.

**Next:** #131 remains primary; #640 stays draft pending rollback-compatible persistence, batch acceptance and reset/concurrency design. The [storage design checkpoint](https://github.com/agatte/home-hub/issues/131#issuecomment-7414883525) proposes a lighting-specific authoritative snapshot and legacy-readable projection, but old-writer invalidation and rollback/re-upgrade without silent resurrection remain unresolved. Preserve automatic rollback safety; no unapproved loss of preferences, new product semantics, live writes or integration.

**Model routing follow-up:** Owner requested a current 6.2 Sol/Astra and effort review. Official model guidance favors 6.2 Sol for most engineering, selective Astra for difficult design/review, Luna for bounded tasks and Terra for visual work. Live normal runner returned CLI 0.160.0, below official 0.166.0 minimum; new account entitlement and execution unverified. Installed wrapper/engine expose Model but no explicit Effort override. Preserve working 6.1 Sol, normal launcher, Standard speed and #131 primary; no global config change, install or launcher activation. Model targets and effort evidence policy updated in [PROJECT_ADMIN_HUB.md](PROJECT_ADMIN_HUB.md), [EXECUTION_MAP.md](EXECUTION_MAP.md) and AGENTS.md. [#504 live audit and sources](https://github.com/agatte/home-hub/issues/504#issuecomment-7416366264). Any upgrade or explicit effort contract needs separate approved integration; no new Codex task for this narrow documentation correction.

**Model/effort activation (later Dec 4):** Owner approved bounded upgrade. Pinned CLI 0.166.0 installed/verified, original 0.160.0 retained. Genuine 6.2 Sol implementation ea7bf00c (1,341,822 input / 1,302,400 cached / 9,331 output) and 6.2 Astra review e3ebd416 (181,932 / 146,304 / 1,665) completed. Astra reproduced PowerShell linguistic allowlist flaw; direct ordinal correction, Sol delta review 5dbb9cb2 (112,851 / 83,712 / 946), 27 independent Windows tests and pre/postmerge CI passed. [#645](https://github.com/agatte/home-hub/pull/645) merged abfdf3758; engine and wrapper installed with rollback copies, same-directory wrapper replacement resolved initial refusal. No production/credential/config or unrelated main changes. Live #131 review 0a31134abd5b46979d5e1831a46edc89 verified persisted and native gpt-6.2-astra/high arguments, turn running at witness; no server-resolved identity/effort claim, explicit live Resume unwitnessed. [#504 activation](https://github.com/agatte/home-hub/issues/504#issuecomment-7418386039), [dispatch](https://github.com/agatte/home-hub/issues/504#issuecomment-7418427629). #131 remains primary; bridge review is genuine product work, not a quota probe. See admin hub/LOCAL_WORKSPACE for current model and effort contract.

### 2026-12-01 — Continuity and evening Desk lighting candidate (#370)

Owner authorized offline implementation of [#370](https://github.com/agatte/home-hub/issues/370), with comfortable multitasking/sunset lighting as the acceptance criterion. Work remains uncommitted in `activity-continuity-370-20261201`, based on `206e8a8744fefb652b467680074ce4459494c3e1`; the four-file task03 candidate was preserved and extended. No network, production or host actions were authorized or performed.

Detector-to-backend regression reproduced active neutral input reaching Home/General and then incorrectly acquiring ambient Relax after the internal idle dwell. The candidate vetoes that soft default only with valid fresh desktop input; it does not infer a room or wake Sleeping. Continuity retains 180-second/300-second intent bounds, prevents pause-only re-entry after release, resets unsupported dwell gaps, and retains a committed Gaming profile across neutral foreground changes. A regression reproduced Rust disappearing from a held report before correction.

Pre-correction evening Desk ScreenSync tests failed the comfort proxy on dark, white and saturated frames (initial L2 writes 44/56 versus the existing 110 fill floor). The accepted provisional correction extends the existing neutral CT pathway to physically qualified evening Desk Watching, using authored period CT, existing fill/caps and subordinate L5. Unknown/Bed/projector and later-night color behavior remain separate. CT targets now participate in acknowledged ownership/hold reconciliation, and CT/HSB cache handoffs require a real color-space write. Queue and in-memory Hue-worker regressions cover source invalidation and competing ownership; no actual lamps were controlled.

Independent review task05 reproduced three additional blockers: retained Desk CT ownership after physical loss, indefinitely held Gaming on alternating competing candidates, and a two-second L5 sunset step bypassing the existing ramp. The recovered task06 and coordinator corrections separate ongoing acknowledged physical qualification from immutable command receipts, bound mixed departure without losing independently sustained replacement evidence, interpolate CT/brightness through the authoritative sunset handoff, and keep hard brightness caps above comfort floors. The coordinator reproduced the cap109 versus110 failure and added a regression. The final expanded eight-suite run passed 1,102 tests (Ruff and diff-check clean); targeted independent re-review is still required. Task04 and task06 ended nonzero without final reports; recovered bytes were tested directly. See [#370 evidence](https://github.com/agatte/home-hub/issues/370#issuecomment-7331183398).

The reported sunset recurrences cannot be reconstructed as a specific writer/source/foreground incident from this offline evidence. **Remaining gates:** finish recorded validation, separately authorize integration/deployment, then validate natural multitasking and sunset comfort. Projector calibration remains unchanged: with confirmed Bed/projector context, are its deliberately dim L2/L5 levels comfortable during dark video in evening versus later night? Do not raise unknown/projector caps from software activity alone. GitHub checkpoint and reviewed journal/Vault reconciliation remain pending publication authorization; see [the product decision](PROJECT_SPEC.md#product-experience-contract).

**Next at this dated checkpoint:** Keep the #370 sunset evidence gap explicit through publication review.

## November handoffs

The dashboard, music and maintenance decisions below capture their original
release order. For remaining device checks use [#461](https://github.com/agatte/home-hub/issues/461)
and [#254](https://github.com/agatte/home-hub/issues/254). Follow
[#365](https://github.com/agatte/home-hub/issues/365) for continuity. Confirm
the current build before acting on any older release note.

<details>
<summary>November 25–29 decisions, attempts and original next steps</summary>

### 2026-11-29 — Batched low-risk maintenance (#504 / #14 / #253)

Owner selected coherent low-risk maintenance batches, with Valheim explicitly shelved until requested again. Offline history parsing reproduced impossible date normalization and contradictory recent-activity counts. The candidate shares strict UTC/calendar validation between Journal and recent activity, rejects repeated event IDs and inconsistent totals, and adds regression assertions to the existing frontend unit suite. No stored event data, automation, or live devices are changed. See [#504](https://github.com/agatte/home-hub/issues/504) for exact test/release evidence and [#14](https://github.com/agatte/home-hub/issues/14) for remaining history provenance/coverage; neither is accepted merely by this correction. [#370](https://github.com/agatte/home-hub/issues/370) remains pending natural sunset acceptance.

Batch 1 [#611](https://github.com/agatte/home-hub/pull/611) merged at 7a3ee574 and full master CI passed. Batch 2 addresses read-only Game Day presentation: distinguish failed schedule reads from a successful empty list, discard retained schedule on a fresh feed, and display unknown scores rather than invented zeros; preserve viewer-clock authority and all actuation behavior. See #504 for candidate tests and integration gates. This does not establish #253 natural-game operational acceptance. Obsolete #432 closed unmerged with original branch and historical evidence preserved.

Batch 2 [#612](https://github.com/agatte/home-hub/pull/612) merged at 4b901d22 and full master CI passed. Batch 3 corrects Insights autonomy diagnostics: unavailable versus absent data, valid finite rate/accuracy values, and explicitly shadow-only fusion eligibility; the backend internal-error zero-metric ambiguity remains a separate finding. No learner, authority or actuation change. Closed CI-only #490 after proving its original source stack was merged with the identical tested tree; branch and history preserved.

Batch 3 [#613](https://github.com/agatte/home-hub/pull/613) merged at 062b2f3e and full master CI passed. Batch 4 closes the diagnostic error-response gap: read-only comparison and override-rate endpoints return sanitized HTTP 503 on computation failure, preserving successful zero-count payloads; missing signal votes can yield different sample counts. No learner, database query, storage, authority or actuation changes. #504 tracks validation; #131 real-use acceptance remains open.

Batch 4 [#614](https://github.com/agatte/home-hub/pull/614) merged at 67e9f3bd and full master CI passed. Batch 5 reconciles the existing Insights weather report store with the Home card validation contract: failed or malformed reads clear previous values, zero temperatures remain valid, and superseded or stopped requests cannot restore stale values. No provider, alert, actuator or Home card behavior changes. Receipt remains distinct from observation freshness; provider-side missing-measurement/default-icon ambiguity is a separate #247 finding.

Batch 5 [#615](https://github.com/agatte/home-hub/pull/615) merged at 4be8279f and full master CI passed. Batch 6 reconciles owner and guest Plants summaries with the existing service contract: clear failed reads, validate counts without invented health, display reported attention and incomplete health, and use the reported next-watering plant/label fields. Preserve the embedded app and guest access; upstream cached fallback freshness remains unresolved. No provider, watering, access-policy or device changes.

Batch 6 [#616](https://github.com/agatte/home-hub/pull/616) merged at 0a6f4bb0 and full master CI passed. Batch 7 corrects read-only Home Bar summary rendering: clear failed or missing summaries, ignore superseded summary reads, preserve actual zero and distinguish invalid counts, and show party mode only on an explicit true boolean. Existing app entry, URL and guest disclosure stay unchanged; provider cached fallback and the external suggestion-field contract remain unresolved. No party actions, provider or production changes.

Batch 7 [#617](https://github.com/agatte/home-hub/pull/617) merged at 3bec5891 and full master CI passed. Batch 8 corrects the read-only Pi-hole Household card: reject malformed status envelopes, clear failed/missing summaries, ignore superseded and post-destroy responses, and safely format reported counts and blocking percentages while preserving genuine zero. Backend default-zero and stale-cache fallback remain a separate limitation. No DNS, blocklist, filtering, access or provider changes.

Batch 8 [#618](https://github.com/agatte/home-hub/pull/618) merged at 21bc5b70 and full master CI passed. Batch 9 corrects read-only Learning remediation diagnostics: unknown mode and missing counts/history are distinct from disabled/zero/empty, rolling 24h wording is accurate, malformed or duplicate audit identities are rejected, and invalid/future timestamps are unknown. Backend DB-failure fallbacks (empty tail and fail-safe execution ceiling) remain a separate limitation; no changes to policy, execution, safety limits, storage, access or production.

Batch 9 [#619](https://github.com/agatte/home-hub/pull/619) merged at 116220fb and full master CI passed. Batch 10 corrects desktop/mobile Insights decision-board presentation: show a score only when sufficient fusion evidence matches the displayed actual mode, label it Fusion, distinguish unavailable scores from zero, and project internal idle using reported lifecycle (unknown without it). No fallback to a fusion winner as actual mode. Sonos startup STOPPED ambiguity is separately recorded: the live report is change-only and the board feeds heuristic pulse correlation, so changing feed semantics without an initial snapshot and correlation review is deferred. No engine, thresholds, lighting, playback, connection lifecycle or production changes.

Batch 10 [#620](https://github.com/agatte/home-hub/pull/620) merged at bb4a5487 and full master CI passed. Batch 11 corrects the global read-only vitals strip: neutral unknown before the first valid report, preserve reported severity, require valid health envelopes and numeric/boolean measurements, show fusion confidence only with sufficient evidence and a reported winner, and prevent superseded or post-destroy responses. Pi-hole cache/default-zero ambiguity and backend health roll-up remain separate limitations. No backend health thresholds, controls, cache, access or production changes.

Batch 11 [#621](https://github.com/agatte/home-hub/pull/621) merged at daee79e8 and full master CI passed. Batch 12 validates read-only Music Bandit diagnostics counts, nested mode/weather rankings and model parameter types/ranges before rendering, preserves the reported ranking order and zero/empty availability ambiguity, and ignores superseded or post-teardown responses. No backend, selection, learning, playback, access or production changes.

Batch 12 [#622](https://github.com/agatte/home-hub/pull/622) merged at 0925456 and full master CI passed. Batch 13 corrects read-only Insights narratives: validate date/content/flag shape, distinguish HTTP failures from the explicit empty report, preserve undated content, and use Indianapolis calendar arithmetic across midnight and DST. Future dates receive a neutral label; relative labels depend on the viewer clock at render time, not a server timestamp. Escaped Markdown rendering is unchanged. No narrative content, generation, storage, backend, access or production changes.

Batch 13 [#623](https://github.com/agatte/home-hub/pull/623) merged at 5f156691 and full master CI passed. Batch 14 corrects the active read-only Insights HistoryDrawer: recorded effective mode is distinct from shadow fusion candidates, unsupported or historical idle without lifecycle evidence stays unknown, missing/invalid/future history is not fabricated, and schema-v2 weighted consensus and coverage replace legacy lane headcounts. Reported input is labeled as such. No live decision, store, policy, access, lighting or playback changes; history remains the existing bounded snapshot ring, not a durable replay log. See #504 for validation and integration gates.

Batch 14 [#624](https://github.com/agatte/home-hub/pull/624) merged at 764fb3bf and full master CI passed. Batch 15 corrects read-only narrator highlight provenance: show explicit report dates and neutral report labels instead of live-sounding anomaly rings and today labels, preserve the reported reason, refresh on remount, and clear failed/malformed or superseded reads. No report generation, backend, automation, policy, lighting, playback or production changes. See #504 for candidate verification.

Batch 15 [#625](https://github.com/agatte/home-hub/pull/625) merged at 363489f8 and full master CI passed. Batch 16 replaces directional input-to-decision-to-light pulses on the active Insights desktop board with matching neutral timing-association rings, a local caveat and static reduced-motion marks. Unknown endpoints are not projected to the nucleus. No correlation algorithm, subscriptions, feeds, decision engine, device actions or production changes; temporal proximity remains a heuristic, not verified causal or physical evidence. See #504 for candidate verification.

Batch 16 [#626](https://github.com/agatte/home-hub/pull/626) merged at 9575aafe and full master CI passed. Batch 17 aligns read-only desktop/mobile Insights voter weights, reported stale factors and light-state presentation: valid zero explicitly carries a missing-weight default caveat, stale and unavailable weights are labeled, unreachable/unknown are distinct from reported off, and unsupported or incomplete color reports are neutral. Existing derived-store weight defaults and aggregate light impact remain limitations; no store, correlation, automation, lighting or production changes. See #504 for candidate verification.

Batch 17 [#627](https://github.com/agatte/home-hub/pull/627) merged at 05fd5532 and full master CI passed after a test-only raw-import compatibility correction. Batch 18 distinguishes missing/unreachable/unknown fixture reports from off on the Household schematic, preserves six positions and the Hue/connection gate, labels desired preview versus reported fallback states, and does not render invented brightness or unsupported color. No controls, stores, scene/try actions, access or production changes. See #504 for candidate verification.

Batch 18 [#628](https://github.com/agatte/home-hub/pull/628) merged at 1eaf717c and full master CI passed. Batch 19 clarifies the Household morning routine report: loading/failure/missing are distinct, schedule weekdays and time come from the report, offset-qualified next run is validated in Indianapolis time, and nonboolean enabled status is unknown. Empty scheduler responses cannot distinguish no task from scheduler unavailable. Existing toggle/test actions and scheduler are unchanged. See #504 for candidate verification.

**Next at this dated checkpoint:** Verify the candidate in #504 and retain the unknown scheduler state.

### 2026-11-28 — November 27–28 · Unified redesigned HomeHub delivered (#461 / #157)

**Owner intent:** finish the single redesigned experience rather than extend Music AI or unrelated infrastructure. The earlier Music correction and redesign checkpoint below is historical; the live [#461](https://github.com/agatte/home-hub/issues/461) and [#157](https://github.com/agatte/home-hub/issues/157) remain the acceptance authorities. Preserve previously accepted Home, Control, Settings and Music behavior.

**Actual-use corrections and decisions:** [#595](https://github.com/agatte/home-hub/pull/595) clarified Overview health versus live updates. Owner diagnostics established functioning Pi-hole DNS and API (healthy containers, DNS resolution, API stats 200, reachability flag changed false→true after stats); initial false-negative status is a separate display/reachability finding, not proven DNS outage. [#598](https://github.com/agatte/home-hub/pull/598) introduced guarded explicit manual handoff from ScreenSync, with separate high-risk approval. First live L2/L5 adjustment failed while effect safety reconciliation was incomplete; later successful owner adjustment confirmed recovery, not sustained ownership or independent Auto release. [Evidence](https://github.com/agatte/home-hub/issues/461#issuecomment-7231817533). Retain intermittent L2 safety-write rejection as a real reliability finding; do not weaken the guard. [#599](https://github.com/agatte/home-hub/pull/599) made successful control feedback quieter while retaining pending/denied/uncertain states and authoritative reports. [#600](https://github.com/agatte/home-hub/pull/600) corrected the narrow Plants frame allowlist and used an explicit external Bar link when HTTPS would block HTTP mixed content; owner accepted Plants inside HomeHub, Bar external option and Wi-Fi QR appearance. Fully embedded HTTPS Bar, font/unknown WebSocket warnings remain separate. [Household witness](https://github.com/agatte/home-hub/issues/461#issuecomment-7234658964).

**Delivered final surfaces:**

| Release | Outcome and evidence |
| --- | --- |
| [#596](https://github.com/agatte/home-hub/pull/596) Classic retirement, `7e7438b8` | Deployed redirect-only compatibility route (Home default; known apartment anchor → Control), shared capabilities preserved. Exact CI and compiled phone/kiosk/desktop redirect tests passed; actual bookmark/PWA/cache witness not independently recorded. [Deploy](https://github.com/agatte/home-hub/issues/461#issuecomment-7235504977). |
| [#601](https://github.com/agatte/home-hub/pull/601) Guest, `10a4939a` | Hospitality-focused welcome/navigation and consistent Wi-Fi/Bar/Plants/Vibe presentation; owner visually accepted. Existing guest authority and Vibe handling unchanged; invited guest permission trial not newly witnessed. [Acceptance](https://github.com/agatte/home-hub/issues/461#issuecomment-7236351473). |
| [#602](https://github.com/agatte/home-hub/pull/602) Game Day, `55dcbec0` | Coherent navigation and portrait layout; stadium, timing/audio/device logic preserved; visually accepted. Actual broadcast sync and effects not newly witnessed; #253 separate. [Acceptance](https://github.com/agatte/home-hub/issues/461#issuecomment-7244447067). |
| [#603](https://github.com/agatte/home-hub/pull/603) Activity Journal, `250a360f` | Date-led moments, bounded activity/light/music feeds, truthful partial/empty/unavailable states, preserved archived summaries and explicit generation. Visually accepted; live summary generation not individually tested. [Acceptance](https://github.com/agatte/home-hub/issues/461#issuecomment-7245738618). |
| [#604](https://github.com/agatte/home-hub/pull/604) Personalization, `a6673d31` | Observations, self-report, stored preferences, recorded patterns; estimates explicitly not actual feelings or physical lamp state. Original script/API behavior unchanged; no new sensing/learning/permissions. Owner visually accepted; no live calibration or toggle writes. [Acceptance](https://github.com/agatte/home-hub/issues/461#issuecomment-7247621056). |

**Current witnessed release:** `a6673d31cc27b2f9c3d9e11ca69f6c48ac7f18c3`, exact deployed HEAD/marker, service active, health and both Personalization paths HTTP 200; main backend recovered in 12 seconds. [Master CI](https://github.com/agatte/home-hub/actions/runs/46196032663) all four green; #604 417 regular +59 mounted tests, Svelte 0 errors/warnings, all 20 compiled viewport/state combinations passed without overflow, browser errors, unknown requests or HTTP/WS writes. Initial accessibility warning fixed by wrapping history strip, not suppressing the check. Existing dependency build warnings nonfatal. [Deployment](https://github.com/agatte/home-hub/issues/461#issuecomment-7247602723). No new product or host changes in this journal reconciliation.

**Closeout boundary:** all planned major visual redesign implementations live; final visual Personalization acceptance recorded. Reuse positive prior owner feedback (Home modes, linked kitchen, scene editor appearance, Guest owner return, audible Music start, recovered L2/L5 adjustments, Household). Do not claim every original actual-device check passed. Remaining #461 evidence: ordinary iPhone Safari/PWA portrait/landscape/accessibility, kiosk/desktop reconnect and Classic bookmark smoke where not already witnessed; sustained manual/Auto ownership, full L1–L6 coverage, saved scene Try It/cancel restoration and supported CRUD/effects, Music continuation/transport and overnight behavior as encountered. Preserve real invited-guest/broadcast-specific checks under their owners; Journal generation and Personalization writes not tested live. No artificial writes or overnight schedule manipulation. Broader #157 umbrella includes Apartment Canvas fidelity, semantic motion/reduced motion, ambient/idle, measured performance; assess existing evidence and owner scope before any umbrella closure, do not reopen speculative design work. Next: one concise consolidated actual-use acceptance reconciliation with owner, document residual gates under existing owners, then close only criteria supported by evidence. #590 consolidates the prior delayed journal update; scheduled Vault delivery still needs fresh witness, no manual refresh or host changes.

**Next at this dated checkpoint:** Reconcile the remaining owner decisions and observe natural journal delivery.

### 2026-11-26 — Music physical playback corrections (#461)

**Owner intent:** explicit authenticated Play is deliberate listening permission in occupied modes, including Sleeping; ordinary retained source/queue must not require a workaround. Recover zero volume to the period target (30/25/18/18), preserve positive volume below the cap and cap excess; no house-mode change, queue clear, unmute or extension to assisted/autonomous playback. [Manual intent](https://github.com/agatte/home-hub/pull/586#issuecomment-7195995542) · [Volume decision](https://github.com/agatte/home-hub/pull/586#issuecomment-7196153219).

**Meaningful corrections:** [#584](https://github.com/agatte/home-hub/pull/584) (merged `620c89ed`) made cross-artist playable mood mixes from individually qualified tracks after #580's album-only response. [#585](https://github.com/agatte/home-hub/pull/585) (`8bf5abd5`) introduced explicit selected-play downward volume cap after the nighttime 25%/18% mismatch; this did not yet recover zero. [#586](https://github.com/agatte/home-hub/pull/586) (`29041915`) recognized the physically observed HLS-static Apple Music queue resource and configured diagnostic logging. Fourth physical trial still failed; retained source, Sleeping and zero-volume owner evidence drove [#587](https://github.com/agatte/home-hub/pull/587), not broader AI research.

**Recovery and verification:** #587 merged `bdd4635600ef3d80d2b54f1da5a4f3229a5fcde6` at 14:19 ET; exact PR head `014d79bc`, 15 files, [CI #2369](https://github.com/agatte/home-hub/actions/runs/45871721056) all four jobs passed. Local and merged remote tree identical `06db7e2cbc127698c5b410071d9e0289d98e084c`; clean local `4733fde4` in `music-manual-intent-461-20261126`. Independent READ 433d2474a5b94ddfa9600eac2194e578 PASS after saved-playlist/queue budget fixes; 386 affected tests and 38 exact selected-integration tests after ten missing parameterized cases restored. [Review/test evidence](https://github.com/agatte/home-hub/pull/586#issuecomment-7199789099). No formal GitHub review threads; clean mergeability and branch rules verified. No new worker needed; prior Codex evidence reused. Master CI was started after merge.

**Fifth physical trial and root cause:** owner deployed #587 plus journal #588 at `61a968e5` (exact HEAD/marker, active service, HTTP 200, frontend build). Playback still failed: sanitized journal `indeterminate/manual_stop_unverified`. Queue append passed internal verification; Stop stage aborted before selected Play. Read-only samples showed STOPPED, six queued tracks, track index 0, volume 18, unmuted/NORMAL/coordinator, stable reads 0.15–0.23s. Owner-authorized isolated native Stop confirmed PLAYING track 1 → STOPPED track 0 in 0.02s; only track-local URI/index/position/duration/metadata/title and transport state changed, loaded source/queue revision/volume/mute/mode/coordinator remained stable. The old simulator preserved the cursor, hiding this defect. Offline replay reproduced the exact failure, then four mix/favorite × zero/18 volume regression cases failed before correction and passed afterward.

**Correction and integration:** [#589](https://github.com/agatte/home-hub/pull/589) changes only selected manual Stop postcondition and tests: positive-to-zero cursor reset with exact remaining source evidence, full queue-row recheck and ownership fences; global comparator unchanged. 52 selected integration tests and 907 broader music/Sonos/audio tests passed (one existing Starlette warning), Ruff/diff green; independent READ `1e3c0db2b74f42f69d48810cc9c97f66` PASS. Exact local blobs matched published head `01ef68f4`; [all four PR CI checks](https://github.com/agatte/home-hub/actions/runs/45906854862) passed, owner conditional merge approval recorded; merged `beee631f16c257dd8d7d26cbc49d2b7505a6a33d`, identical reviewed tree `5103187519cdd078abf9881cf763338b4781d6fa`. [Post-merge CI](https://github.com/agatte/home-hub/actions/runs/45909042176) all four passed. Live Stop observation was separate from the original failed request, residual non-atomic device timing remains.

**Owner-witnessed result and direction:** #589 master CI completed all four checks successfully. Following owner-run deployment instruction, owner confirmed actual audible playback on Nov 26. Exact live marker, selection/mode/volume and continuation were not independently witnessed; last exact witnessed marker was `61a968e5`. Owner then explicitly directed completion of remaining dashboard redesign rather than further Music research. Preserve the working playback and bounded queue evidence (512 total/96 Apple-owned suffix), external-only full albums, no destructive retry or autoplay; continuation/other occupied modes still await ordinary acceptance.

**Music appearance and unified review:** [#591](https://github.com/agatte/home-hub/pull/591) replaces the functional-but-unfinished Music page with artwork-led player, expressive mood discovery, clear Sonos versus external choices, secondary library/preferences tools; also removes redundant mapped-room Classic link. Existing player and light command scripts unchanged, listening logic preserved. 15 targeted + 9 mounted tests, Svelte check 0 errors/warnings, static build and isolated 320/360/390/1024/1440px playback/layout smoke passed. Exact seven tested blobs matched head `f3586912`; PR scope/frontend green, backend jobs intentionally skipped. Merged `485b48c79fbf68cf660eb62d32a8ae70d1bdafa7` with identical tree `44dacebbe531dfeff82fd95409ac7b19415608c9`, [all master CI green](https://github.com/agatte/home-hub/actions/runs/45932109017). Isolated rendered audit of 10 additional routes × 390/1280px passed without overflow, page errors or blocked write attempts; unmodeled read APIs returned fixture 503, no live functional acceptance. Major existing layouts preserved. Actual owner visual acceptance still open.

**Classic parity:** source review proves unconfigured fixtures outside L1–L6 are rejected by the same guarded WS manual path used by Classic and redesigned UI, and REST also rejects them. [#592](https://github.com/agatte/home-hub/pull/592) replaces misleading Other lights Classic handoff with honest read-only explanation, no command/authority change. 17 Vitest + 3 Node cutover checks passed; script byte-for-byte unchanged, compile/diff clean, exact tested three blobs at `befb0ecbcd4fbc0c96419bbd60d7e0c58345d3f3`, hosted CI pending at checkpoint. Household general rollback disclosure remains until unified acceptance and Classic retirement. Actual inventory unknown; do not add fixture authority from simulated L7.

**Next:** guarded #592 integration when green, single separately approved consolidated deployment, actual phone/kiosk/desktop owner journeys and lighting/scene/Music/household acceptance, then deliberate Classic removal with bookmark/cache/rollback verification. No new provider, host, or security work. Recurring Sandbox PATH dispatch gap captured under [#504](https://github.com/agatte/home-hub/issues/504#issuecomment-7208344267): verified explicit existing Python and Node paths used successfully; no global PATH or launcher changes. See [live #461 anchor](https://github.com/agatte/home-hub/issues/461) for exact current state. No manual Vault refresh; natural mirror delivery remains unverified. Journal candidate remains off product critical path.

### 2026-11-25 — Dashboard UI and Music Intelligence

**Owner intent:** one beautiful, functional HomeHub interface; retire Classic only after parity, explicit retirements and real acceptance. Owner confirmed the [six-stage order](https://github.com/agatte/home-hub/issues/461#issuecomment-7145394652): Home → Control/scenes → Settings/navigation → bounded Music → unified acceptance → Classic retirement.

**Completed slices:** [#568 Home](https://github.com/agatte/home-hub/issues/461#issuecomment-7146281166) (direct unframed mode buttons, restrained colors; visual acceptance); [#575 kitchen](https://github.com/agatte/home-hub/issues/461#issuecomment-7147702627) (Together/Individually, owner-reported operation/appearance); [#576 scenes](https://github.com/agatte/home-hub/issues/461#issuecomment-7148455690) (editor/preview visual acceptance, save and timed/cancel restoration still pending); #577 Settings, #578 mobile parent navigation and [#579 Guest owner return](https://github.com/agatte/home-hub/issues/461#issuecomment-7152556177) (owner return journey accepted; invited guest isolation, wider device coverage and physical mode checks remain in unified acceptance). Last witnessed deployed build ced2f7be; no fresh production probe in this summary. No further speculative redesign of accepted surfaces.

**Music decisions:** mood text → small selection of real albums/playlists/personal mixes → select and listen, without individual track approvals. Healthy familiar/new mix; similar-music continuation; passive listening plus optional feedback; contextual suggestions, not autoplay by default; optional remembered PC-game music preference; native Apple Music listening should inform taste and discoveries should be usable on iPhone away from home, with explicit output destination. Flow first, not cosmetic redesign. [Owner decisions](https://github.com/agatte/home-hub/issues/461#issuecomment-7152829910) · [Bounded contract](https://github.com/agatte/home-hub/issues/461#issuecomment-7152932187).

**Ideas and discoveries:** reuse existing recommendation/taste/semantic/discovery services ([source inventory](https://github.com/agatte/home-hub/issues/461#issuecomment-7152901093)). Scrobblie → Last.fm three-track trial is not active taste learning; top/loved tracks may be opt-in seed hints, not Apple IDs. Soulbeet is a design reference, not an integration dependency. Proposed discovery ratios/game modes are not accepted specifics. Named history, portable custom mixes and game automation remain separate gates. [Source research](https://github.com/agatte/home-hub/issues/254#issuecomment-7142027763).

**Recovery:** [#580](https://github.com/agatte/home-hub/pull/580) merged November 25 at ced2f7be28d52a738f89d0e8d4eeafaa7d007fc7, reviewed head 5dff7b3dd8d61cbf26ee9ebd27e5eba78bc79429; [final review](https://github.com/agatte/home-hub/pull/580#issuecomment-7177185660), 238 local tests/lint and [exact CI](https://github.com/agatte/home-hub/actions/runs/45717400831) green. [Owner-run deployment](https://github.com/agatte/home-hub/pull/580#issuecomment-7177929753) witnessed the exact marker, active service and HTTP 200; no fresh runtime probe here. Physical preparation passed, audible playback and continuation have not. Existing clean exact-head Sandbox checkout retained; recurring auth persistence #504, volume-zero #274 parked. Earlier fresh-chat recoveries preserved [interrupted test output](https://github.com/agatte/home-hub/issues/461#issuecomment-7153197554) and [candidate mismatch](https://github.com/agatte/home-hub/issues/461#issuecomment-7153363952); #570 remains unmerged, reuse only fitting primitives.

**Next:** [Latest demonstrated supply blocker](https://github.com/agatte/home-hub/pull/580#issuecomment-7180208603): the owner-run read-only relaxing preview returned two album choices, no favorite/mix, so a Sonos ticket cannot be issued for that response even with valid owner context. Full album playback is absent by design and unaccepted. Same-browser context and live qualifying cluster counts remain unverified. Obtain bounded provider/aggregate qualification evidence, choose the smallest legitimate supply/selection remedy, and then witness audible start/continuation. Do not re-login, clear queues, loosen authorization, revive provider research or declare ordinary nonempty queues accepted on this basis. Keep exact current #461 and linked PR checkpoints authoritative; separate high-risk integration/deployment/device gates and final unified acceptance/Classic retirement remain.

**Source revisions:** #461 @ 2026-11-25T23:42:15Z; #254 @ 2026-11-24T19:28:20Z

### 2026-11-25 — Project Admin continuity

**Owner intent:** preserve meaningful conversations across context limits without losing ideas, repeating work or drifting from the original objective. [Approved scope](https://github.com/agatte/home-hub/issues/365#issuecomment-7141844469).

**Progress:** #569/#571/#572/#574 established anchors, journal/command center and advisory checks; [natural Vault delivery PASS](https://github.com/agatte/home-hub/issues/365#issuecomment-7145070870) Nov 24 16:00 ET, both hashes matched pinned #572 source. [Trial #1](https://github.com/agatte/home-hub/issues/365#issuecomment-7153197996) recovered interrupted work/test output; [trial #2](https://github.com/agatte/home-hub/issues/365#issuecomment-7153400087) recovered primary objective and unfinished task from generic continuation with a stale opening status table later corrected. #581 added meaningful milestone/handoff consolidation, but [follow-up audit](https://github.com/agatte/home-hub/issues/365#issuecomment-7171956115) found another cutoff after only two visible user turns and stale summary despite detailed PR/issue evidence. Actual token/cost causes unknown. On Nov 25, bounded read-only retrieval recovered the latest three #461 comments by fetching four of 424 records, and three #580 comments of 13; this is comment-count evidence, not total token savings. Updated current #461 and #580 anchors, preserving dated histories; narrow retrieval and evidence reuse are explicit workflow rules.

**Historical recovery:** Owner-local selection of 145/529 conversations (136 initial, 9 supplementary); 233 initial candidates and six supplementary candidates screened, not exhaustive semantic coverage. The final local scan reported zero do-not-remember flags in the selected cohort; credential-like material was withheld and only privacy-reviewed excerpts shared. No raw export or conversation identifiers in the repo. [Pilot](https://github.com/agatte/home-hub/issues/365#issuecomment-7178906573) · [final scope/results](https://github.com/agatte/home-hub/issues/365#issuecomment-7180223782). Most historical requirements already had owners. Unique future candidates: sound-reactive miniature visualization and player-level Game Day storytelling in [Future Development](Future_Development.md); dated, scoped fixture color and bedtime-viewing preferences in [Lighting Expansion](LIGHTING_EXPANSION.md). Existing local-model research #366, opt-in note intake #400 and scene UX #36/#461 remain separate; no new implementation or purchase authorization. Historical approvals, incidents and personal details are not current authority. Stop further mining; 384 unselected conversations and unmatched/withheld messages are outside coverage.

**Source revisions:** #365 @ 2026-11-26T01:52:12Z

**Next:** apply bounded recovery and consolidate during ordinary product milestones; measure recovery elapsed time, records/bytes surfaced, repeat investigations and avoidable prompts, verify natural delivery of newer Markdown when relevant. Two genuine recoveries evidenced; consistent consolidation and quantitative efficiency not proven. Historical extraction screening is complete for the selected cohort; verify reviewed Markdown reaches the existing natural mirror. No automatic chat capture, new infrastructure or host changes.

</details>

## Earlier milestone / lesson

### 2026-11-14–15 — Preserve the redesign critical path

The owner-selected sequence separated the smallest safe redesigned Home release from broader #287/#293 security migration. Existing safety requirements still apply; independent hardening should not automatically become a redesign prerequisite. The owner had to correct the execution sequence more than once. [Controlling dated correction](https://github.com/agatte/home-hub/issues/461#issuecomment-6899745711). Time/cost attributable to context loss is unknown; do not fabricate a baseline.

## Maintenance

Keep recent entries focused on meaningful changes, not every message or PR. At meaningful slice closure, before an anticipated context transition, or first safe recovery after an unexpected cutoff, reconcile material changes into the existing dated summary; batch with authorized reviewed docs where practical. Use weekly reconciliation as a backstop, not a substitute. Replace repetitive status with concise links; promote enduring decisions to their owning spec, ideas to the future-development index and unique failures to dated evidence. Use roughly 30 days of detailed reading and 90 days of weekly detail as preferences, not deletion deadlines. Keep unresolved gates and unique evidence accessible. Do not delete historical issue comments, Git history, Vault snapshots or private exports. No raw chats, personal data, credentials, hidden reasoning, automatic transcript access, or implied permission. The journal is maintained through reviewed repo Markdown and the existing natural mirror, not by editing managed Obsidian files.
