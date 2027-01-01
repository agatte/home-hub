# HomeHub Execution Map

> **Status:** Living execution/orchestration guidance; not product authority.
> [Current routing](#current-gate-aware-routing) covers the active work. The [October table](#historical-routing-2026-10-10) is historical. Confirm later decisions on the owning issues and use separate evidence for deployment and physical acceptance.
> **Evidence baselines:** [`audits/ARCHITECTURE_ORCHESTRATION_AUDIT_2026_09_22.md`](audits/ARCHITECTURE_ORCHESTRATION_AUDIT_2026_09_22.md) and [`audits/LIGHTING_AUTHORITY_AUDIT_2026_10_04.md`](audits/LIGHTING_AUTHORITY_AUDIT_2026_10_04.md). Security remediation is tracked under #284 and canonical children #285-#296.
> **Product authority:** [`PROJECT_SPEC.md`](PROJECT_SPEC.md).

Use the [native workflow](PROJECT_ADMIN_HUB.md#native-homehub-workflow) for ordinary delivery. Start with the next useful outcome. A hold applies to the operation it protects. Continue unrelated engineering through verification and eligible integration.

**Recovery sequence.** Preserve the [B2 restore](https://github.com/agatte/home-hub/issues/97#issuecomment-7743783886) and owner-confirmed WD backup and independent restore. Both manual database proofs are complete. Do not repeat setup or proofs. Keep F: excluded. Use [#97](https://github.com/agatte/home-hub/issues/97) for routine protection and failure delivery. A database restore does not establish coverage for unique work, Vault history and settings, Canvas or essential Latitude configuration.

**Physical changes.** Protect existing checkouts, ignored data, local customizations and all Vault siblings. The [workspace holds](LOCAL_WORKSPACE.md#canonical-workspace) and exact-target authority remain. Keep #500 draft-only and #486 paused. Preserve the [original December 12 audit](https://github.com/agatte/home-hub/issues/365#issuecomment-7666714777) for the final cleanup phase and the [#563 boot issue](https://github.com/agatte/home-hub/issues/563#issuecomment-7667178446). No repeat audit, Valheim migration, rollout or access change. [Option B](https://github.com/agatte/home-hub/issues/504#issuecomment-7717434867) follows cleanup and audit. [Approved MCP reads](../.agents/skills/homehub-diagnose/SKILL.md) are available under #631. The Desktop Commander restriction remains and Phase 2 is disabled.

[Previous sequence and qualification evidence](https://github.com/agatte/home-hub/blob/5135f323c41416b7edbc137c6674bf8c29089951/docs/EXECUTION_MAP.md).

## Current gate-aware routing

> **Last reconciled:** 2026-12-31 (release, board and acceptance routing)

Start with the owning issue and its latest decisions. The table identifies
independent work and what would unlock the next step. It does not rank the
whole backlog or convey permission to act on a host.

| Work / owner | Current gate | Narrow next step |
|---|---|---|
| [#504](https://github.com/agatte/home-hub/issues/504) native workflow | Setup and [#692](https://github.com/agatte/home-hub/issues/692) preview workflow delivered | Reuse the existing preview for design feedback. Keep the CI pilot paused. |
| [#365](https://github.com/agatte/home-hub/issues/365) continuity | Natural delivery through #695 verified on Dec 15 | Use reviewed source directly. Check mirror delivery only when needed and authorized. |
| [#344](https://github.com/agatte/home-hub/issues/344) Projects | Issue enrollment enabled | Use [Active & Review](https://github.com/users/agatte/projects/1/views/1) for current work, [Needs attention](https://github.com/users/agatte/projects/1/views/3) for the wider queue and [Full inventory](https://github.com/users/agatte/projects/1/views/8) for membership checks. |
| [#142](https://github.com/agatte/home-hub/issues/142) roadmap | Deferred ideas grouped by feature | Start with the open owner and follow the original proposal links for evidence and constraints. |
| [#97](https://github.com/agatte/home-hub/issues/97) recovery | Both manual database restores passed. WD timer enabled | Confirm the first scheduled completion when available. Preserve proofs. No repeat setup. Keep cloud receipts parked and distinguish local failures from delivered alerts. |
| [#489](https://github.com/agatte/home-hub/issues/489) layout and [#486](https://github.com/agatte/home-hub/issues/486) retention | History filed on D, originals retained on C | Preserve the [current layout](LOCAL_WORKSPACE.md#canonical-workspace) and local recovery copies. Full relocation and space reclamation are separate. Keep deletion paused. |
| [#217](https://github.com/agatte/home-hub/issues/217) Canvas | Historical C source unresolved | Keep original and D assets protected until identity and independent recovery are established. |
| [#666](https://github.com/agatte/home-hub/issues/666) releases | The release issue records the last owner-confirmed server and Windows versions separately | Check for newer owner results across active releases before preparing a [pinned release](PROJECT_SPEC.md#deployment-workflow). A stopped preflight leaves the starting version unchanged. Keep [room checks](https://github.com/agatte/home-hub/issues/137) separate. |
| [#137](https://github.com/agatte/home-hub/issues/137) Couch and Kitchen | Combined comparison available on demand | Compare radar, camera and combined readings during an ordinary Couch → sink → Couch trip. Held locations count as unknown. No automatic control. |
| [#458](https://github.com/agatte/home-hub/issues/458) camera reliability and [#80](https://github.com/agatte/home-hub/issues/80) room evidence | Manual Sleep and explicit wake observed. Uncalibrated camera brightness. | Keep reclined detection, room agreement and camera brightness separate. No thresholds or automatic actions follow from a trial. |
| [#244](https://github.com/agatte/home-hub/issues/244) bedroom lighting and [#154](https://github.com/agatte/home-hub/issues/154) Watching | Physical comfort and transitions | Compare the same activity before and after a refresh or room change. Distinguish a projector limit from a brightness reset. |
| [#679](https://github.com/agatte/home-hub/issues/679) individual controls | Natural phone acceptance | Check which source owns each lamp. A lamp already off and a new Off request during League follow different rules. |
| [#461](https://github.com/agatte/home-hub/issues/461) phone, [#14](https://github.com/agatte/home-hub/issues/14) replay and [#36](https://github.com/agatte/home-hub/issues/36) scenes | Deployed surfaces need device checks | Reuse normal phone and kiosk use. Check labels, saved choices and missing-data messages. Keep the cloud task hold below. |
| [#14](https://github.com/agatte/home-hub/issues/14) replay | Cloud product admission held for the quick-navigation task | Require [supported write, effort and task recovery](https://github.com/agatte/home-hub/issues/504#issuecomment-7641750429) and applicable approval. No retry or reassignment around the hold. |
| [#563](https://github.com/agatte/home-hub/issues/563) Windows | Boot identity blocks that part of the final audit | Resume the original audit in sequence with the exact evidence linked above. |
| [#631](https://github.com/agatte/home-hub/issues/631) Latitude | Read-only MCP active | Use the approved diagnostic summary. Owner execution and deferred Option B remain separate. |
| [#274](https://github.com/agatte/home-hub/issues/274) audio ownership and [#273](https://github.com/agatte/home-hub/issues/273) queue lifecycle | Partial adoption | Check remaining ownership and rollback evidence separately from closed #276 and #337. No device writes. |
| [#253](https://github.com/agatte/home-hub/issues/253) Game Day | Sleeping protection and room evidence | Include speech, ducking and celebration volume from #7 in the same live game check. |
| [#240](https://github.com/agatte/home-hub/issues/240) navigation replay | Natural capture required | Evaluate an eligible capture before claiming historical reproduction. |
| [#284](https://github.com/agatte/home-hub/issues/284) security and [#287](https://github.com/agatte/home-hub/issues/287) identity | Decision and rollout boundaries | Confirm current child scope, evidence and approval before changes to trust or credentials. |

## Dated product checkpoints

<details>
<summary>Earlier checkpoints and superseded release notes</summary>

Read the following entries as evidence at their stated dates. Use current
issues and PRs for later integration, release and physical acceptance.

> **Latest owner direction — 2026-11-23, functional parity and Classic retirement (#461/#157):** [#461's top-level current roadmap](https://github.com/agatte/home-hub/issues/461) and [Dashboard Redesign Vision](DASHBOARD_REDESIGN_VISION.md#single-interface-completion-and-classic-retirement--owner-decision-2026-11-23) now explicitly target **one HomeHub interface, eventual removal of Classic**, not two maintained dashboards. Last independently verified live build `5522ca7b` (#545, HTTP 200); owner likes the Home appearance but rejected the remaining Control-to-Classic handoffs. [#546](https://github.com/agatte/home-hub/pull/546) at `626d05df` has passed [CI](https://github.com/agatte/home-hub/actions/runs/45304206629) and mocked phone/kiosk interaction checks; it is open, not deployed at this checkpoint. Immediate next step: final review and scoped rollout of actual Control/room/scene activation, then remaining scene tools, Music, routines/household, Settings/Insights and app-wide cohesion. After real-device acceptance and capability/dependency audit, retire obsolete Classic route/layout/styles with rollback retained. Preserve :8000/:8443, localhost kiosk, existing owner sessions, guest/security boundaries and #192 separate scope. This supersedes earlier product-completion sequencing below, not historical evidence or safety gates.
> **Newer focused #461 checkpoint — 2026-11-23 (supersedes the earlier Nov 23 release paragraph below for the *owner dashboard*, not guest/access):** [HomeHub access and redesign handoff](HOMEHUB_ACCESS_AND_REDESIGN_HANDOFF_2026_11_23.md) records the now-deployed redesigned root from [PR #541](https://github.com/agatte/home-hub/pull/541), `/classic` fallback, dual 8000 HTTP / 8443 private HTTPS listeners sharing one backend, the unchanged `http://localhost:8000` Firefox kiosk, mDNS `homehub-dashboard.local`, and the Google Wi-Fi `.lan` DNS limitation. [PR #542](https://github.com/agatte/home-hub/pull/542) then shipped durable one-year owner device sessions at `b1e9db02`: owner-run Latitude deploy reported healthy (13s); independent LAN health returned HTTP 200 with matching build; the owner reports Safari now appears to remain unlocked. **Actual iPhone visual feedback:** redesigned Home is “better” but not accepted as finished. **Next action is the UI/UX redesign #461/#157**, with owner feedback on Home, real L1–L6 lighting, modes/Auto and kiosk composition—not another auth/DNS/port detour. Keep separate #540 guest Return Home and #192 Apartment Canvas evidence gates. No deploy/new network/security changes are authorized by this checkpoint.
> **Focused 2026-11-23 #461 release / guest / security checkpoint — newer than the Nov 16 status, NOT a full map refresh:** [#461's current owner and evidence record](https://github.com/agatte/home-hub/issues/461#issuecomment-7112328879) controls. The redesigned Home, iPhone CA-verified HTTPS/owner login, kiosk, and functional L1–L6 sliders have **owner-witnessed** positive evidence; mode/Return to Auto fix [PR #538](https://github.com/agatte/home-hub/pull/538) is merged at `04d4d4f` with green frontend CI and **owner-reported Latitude deployment**, but exact new production marker/postflight and the finished UI remain **unverified/not owner-accepted**. Owner specifically rejects the cluttered, prototype-like wording and overly Classic-derived visual treatment; Dashboard UI [#461](https://github.com/agatte/home-hub/issues/461)/[#157](https://github.com/agatte/home-hub/issues/157) stays primary until the real iPhone/kiosk experience is accepted. Immediate dependency: **restore previously accepted invited guest lighting/music functionality**. [#232's Sep 5 real-device acceptance](https://github.com/agatte/home-hub/issues/232#issuecomment-5553816679) is historical truth, but live Nov 23 `/api/guest/status` reports configured guest Wi-Fi/public URL with `gateway_reachable=false`, `public_reachable=false`, `guest_app_ready=false`. Latitude owner independently found `home-hub-guest-gateway.service` loaded but **disabled, inactive/dead**, `Result=success`, `ConditionResult=no`, with `127.0.0.1:8003` refusing connections; **cause not yet established**. Next gate is narrow read-only unit/condition/Travel-Return marker/sanitized journal/ingress inspection, then **separate permission before enabling or starting a public-facing service** and a bounded invited guest scene/music plus permission-boundary retest. Preserve intentional guest safelist/session access WITHOUT sharing owner password, and Google Guest isolation. October [#284](https://github.com/agatte/home-hub/issues/284) audit already recorded the original WS/private-IP trust findings; scoped owner WSS command fixes are integrated, but general RFC1918 REST bypasses and the full [#287](https://github.com/agatte/home-hub/issues/287)/[#293](https://github.com/agatte/home-hub/issues/293) cohort migration remain separate Runtime & Infrastructure work unless a verified guest/public exposure blocks release. No unapproved host/network/credential/device changes or Obsidian manual refresh; this paragraph is a dated navigation pointer, not independent runtime proof.
> **Focused 2026-11-16 #461 release/security and knowledge checkpoint (not a full routing-table refresh):** The owner's four-step sequence in [#461](https://github.com/agatte/home-hub/issues/461) controls: smallest functional redesigned default Home + independent guarded L1–L6 and `/classic`; only demonstrated anonymous-WS/private-IP/client-cohort security blockers; separately authorized Latitude integration and real kiosk/iPhone/Hue acceptance; broader #287/#293 root/PID1 migration afterward. The isolated compiled `/owner-entry` authenticates in offline browser tests, but the existing `/` still starts legacy REST/unauthenticated WS and attempts `/sw.js`; the protected release correctly denies `/` and `/classic` ([2026-11-16 blocker evidence](https://github.com/agatte/home-hub/issues/461#issuecomment-6931537602)). Sources are uncommitted on protected Sandbox `work/461-minimal-home-20261115` at `4d56f6fb`; no product release or physical acceptance. The [#284](https://github.com/agatte/home-hub/issues/284) October 4 audit **already documented** H2 anonymous WS and M1–M3 network/browser trust; those findings were not new discoveries in November. The [#399](https://github.com/agatte/home-hub/issues/399)/[#422](https://github.com/agatte/home-hub/issues/422) hourly Obsidian delivery was accepted on dated October 22–31 real-host evidence; current mirror SHA is **UNKNOWN**, not proved current. Edit canonical Git/docs/issues only; do not write the managed Vault or manually trigger its task. This is a dated, limited pointer, not a substitute for fresh code/runtime/issue checks.
> **Limited status reconciliation — 2026-11-12:** Knowledge mirror issues [#399](https://github.com/agatte/home-hub/issues/399) and [#422](https://github.com/agatte/home-hub/issues/422) closed October 31 after dated acceptance; current Vault alignment is unverified. [#131](https://github.com/agatte/home-hub/issues/131) has three merged synthetic/source-only feedback milestones, **not** live learning acceptance. [#431](https://github.com/agatte/home-hub/issues/431) has default-off Last.fm groundwork, **not** authorized account reads or deployment. [#461](https://github.com/agatte/home-hub/issues/461)/[#157](https://github.com/agatte/home-hub/issues/157) have merged Quiet Atlas work, with real iPhone/kiosk acceptance and release separate. [#504](https://github.com/agatte/home-hub/issues/504) has integrated CI/Codex process improvements, but genuine throughput and owner-supervision outcomes remain open. These are pointer updates only; the October 10 routing table below is **not** freshly revalidated in full.
>
> **2026-10-10 issue/gate checkpoint (GitHub state, not automatic runtime proof):** #337 ShareLink authority and #276 audio sprint are now **closed**; #274/#273 remain open for audio ownership follow-up. #276's latest recorded deployment notes still distinguish served UI from unverified audible Apple Music acceptance: closure alone is not evidence that the physical music test passed. #334 Blue Yeti is **closed following separately recorded operator-present unplug/replug acceptance**, with documented limits on negative evidence. #339 Project Admin navigation is completed; #365 owns remaining knowledge-quality/Obsidian design, #358 owns Windows Vault reboot persistence, and #344 owns optional Projects auto-add. #240 remains evidence-gated, #253 remains live-game/room gated, and #284/#287 security rollout needs its own authorization. Consult each live issue and operating runtime before interpreting any closed ticket as a deployment/physical guarantee.
>
> **Historical 2026-10-07 release checkpoint (not a current queue or deploy claim):** #285/#286, #322–#324 and Project Admin recovery PR #329 had been merged through `0f4b2c2`; no supported production rollout was established at that checkpoint. The former #246 → #283 → #276 implementation order is superseded. Durable per-change proof remains in Git/PRs and the owning issues; current runtime evidence must still be checked.

Use the [current routing table](#current-gate-aware-routing) above. Retain the #431/#254 listening, #131 genuine-use and #217 physical acceptance decisions with their owners.

</details>

## How to use this map

1. Read `AGENTS.md` and the relevant portion of `PROJECT_SPEC.md` first.
2. Use this file for sequencing, readiness, dependencies, and handoff depth.
3. Before executing any packet, cheaply re-check its named code files, owning GitHub issue, and current Git status. This map is guidance, not proof that nothing changed after the reconciliation SHA.
4. Current code/runtime evidence outranks stale status prose. Production/deployment/physical claims still require live evidence.
5. Resolve a stale assumption from current evidence. Ask only if it changes scope, safety or an unresolved product decision.

Readiness vocabulary:

- **EXECUTION_READY** — architecture/product decision is resolved enough for a bounded worker.
- **ARCHITECTURE_READY** — direction is resolved but a bounded design pass remains.
- **DECISION_NEEDED** — a real product/authority choice is still missing.
- **EVIDENCE_GATED** — current real-world/runtime evidence is required first.
- **IMPLEMENTATION_COMPLETE** — accepted implementation work is complete; only an explicit operational/evidence gate remains.
- **PARKED** — valid retained work, but not worth detailed planning now.

## Current architectural checkpoint

The 2026-09-22 Astra audit found that HomeHub's main execution risk is **uneven enforcement and stale contracts**, not the absence of another whole-home framework.

Findings at the time of the audit follow. Check the current routing table before using them as a plan.

- Existing ownership/lifecycle chokepoints should be extended, not bypassed with new parallel frameworks.
- Scene Curator foundations, shared music intelligence, central Sonos ownership, and cross-Activity desk comfort already exist in code; future work must reconcile/extend them rather than rebuild them.
- Existing mode-match/fusion accuracy is not independent user-outcome evidence and must not be used as #131 autonomy-graduation proof.
- Sonos ownership serializes participating HomeHub writers, but read-then-write device operations are not atomic against an external Sonos controller.
- #240's bounded navigation-replay architecture is implemented through bounded capture/export and fixed-evidence semantic diff. The first real evidence-backed fixture remains capture-gated; no synthetic fixture satisfies that gate.
- The 2026-10-04 security audit is preserved under #284. Canonical implementation packets are #285-#296; later duplicate batches #297-#321 were closed as duplicates during reconciliation. #322 is the unique sunrise/lighting correctness child.
- The 2026-10-04 lighting audit found a strong central transition/applicator architecture but several delayed/transient semantic-authority gaps. #323 owns shared final-write revalidation for Try-It/ScreenSync/Rust/native-scene waits; #324 separately owns per-light Away/off convergence after partial Hue failures.
- Authentication/security identity must remain separate from lighting ownership: valid credentials never override DND, Away/Sleeping, manual, scene/effect, ScreenSync, transit, fixture-comfort or registered external-owner authority.

## Historical routing (2026-10-10)

This is **not a universal ranked backlog**. The owning issue and [Project Admin Hub](PROJECT_ADMIN_HUB.md) provide the live route; inspect dependencies, existing active work and authorization gates before selecting the next task.

| Work / owner | Current gate | Narrow next step / model |
|---|---|---|
| [#274](https://github.com/agatte/home-hub/issues/274) Sonos ownership; [#273](https://github.com/agatte/home-hub/issues/273) queue lifecycle | Open follow-up / physical evidence depends on owner | Recheck live status and preserve audio/device acceptance separately from closed #276/#337; no assumed playback proof or device write. |
| [#253](https://github.com/agatte/home-hub/issues/253) Game Day | **EVIDENCE_GATED** | Collect natural Colts-game/room acceptance and #7 volume evidence before closing; no synthetic substitute. |
| [#240](https://github.com/agatte/home-hub/issues/240) navigation replay | **EVIDENCE_GATED** | Obtain one eligible natural capture before historical-reproduction claims; Luna-class evidence bookkeeping, Sol only for a real divergence. |
| [#284](https://github.com/agatte/home-hub/issues/284) security; [#287](https://github.com/agatte/home-hub/issues/287) identity foundation | Decision, dependency, credential/rollout gates | Recheck owning security children and live exposure; Sol Medium/High when authorized; do not prematurely enforce trust migration. |
| [#365](https://github.com/agatte/home-hub/issues/365) knowledge workflow | Read-only audit; optional host-automation decision | Validate fresh-chat retrieval and current gate accuracy; preserve completed [#358](https://github.com/agatte/home-hub/issues/358) Vault durability as historical acceptance. No unauthorized host writes or automatic refresh. |
| [#344](https://github.com/agatte/home-hub/issues/344) Projects auto-add | Optional feature/configuration gate | Investigate native issue-only workflow separately; do not create duplicate backlog automation. |

[#246](https://github.com/agatte/home-hub/issues/246), [#283](https://github.com/agatte/home-hub/issues/283), [#336](https://github.com/agatte/home-hub/issues/336), [#337](https://github.com/agatte/home-hub/issues/337), [#276](https://github.com/agatte/home-hub/issues/276), [#334](https://github.com/agatte/home-hub/issues/334), and [#339](https://github.com/agatte/home-hub/issues/339) are closed. #285/#286 and #322–#324 are also merged/closed. #334 has separately recorded physical Blue Yeti acceptance; **do not extend that evidence to other devices or use any other issue closure as physical acceptance proof**. Follow remaining linked owners and live runtime evidence.

These correctness/security tasks are not blocked by #240's real-world capture. Do not expand replay merely to unblock unrelated bounded work.

## Implementation packet references (historical and open)

Detailed implementation contracts and current status belong to the owning GitHub issues and dated audits. **Some packets below are completed historical references, not permission to reimplement them.** Re-check current code, issue state and operational gates before execution.

### Security program — #284 / canonical children #285-#296

- #285 immediate containment and #286 safe source exports are merged/closed. #285 remains inside the merged-but-not-deployed production boundary; #286 is Project Admin export tooling and does not itself require a Latitude rollout.
- #287-#293 define the staged identity/browser/native/gateway/WebSocket migration. Preserve additive support before enforcement; retire private-IP/loopback/shared-key trust only after legitimate clients are ready.
- #294-#296 own camera lifecycle, constrained media/SSRF surfaces, and evidence-backed Hue identity verification.
- Duplicate planning issues #297-#321 are closed as duplicates; do not reopen them unless new evidence invalidates the canonical split.
- **Workers:** Sol Medium/High per remaining #287-#296 owning issue. Use Astra only for a genuinely unresolved architecture/review need, not routine implementation.

### #322 — sunrise final-write ownership

- **Status:** MERGED/CLOSED at `c251c18560fcbe2eb9843f2bbd1e73437d88b68b`; production rollout/physical acceptance remain within the current merged-but-not-deployed release boundary.
- Every delayed ramp step must re-check DND, Away/external-off, manual, scene/effect, transit, ScreenSync/protected-light and lifecycle authority at the final write boundary.
- No catch-up/replay after cancellation or restart; do not create new wake/occupancy authority.
- **Historical implementation model:** Sol High.
- **Reopen only if:** new evidence shows the existing owned lighting paths cannot express the accepted Morning behavior without changing product semantics.

### #323 — delayed/transient final-write authority

- **Status:** MERGED/CLOSED at `6b221ac9304340afc1e2eda445afac8db3ab2dc1`; production rollout/physical acceptance remain within the current merged-but-not-deployed release boundary.
- Extend the existing Hue transition/ownership architecture with one semantic generation/lease revalidation seam; do not create a universal device lease manager.
- First migrations: scene Try-It reversion, ScreenSync write-after-wait, Rust flinch restore, native-scene acknowledgement.
- A stale writer that loses authority must not mutate Hue or refresh its ownership/freshness.
- **Historical implementation model:** Sol High.
- **Reopen only if:** new evidence shows contradictory ownership precedence or that the seam weakens Game Day/manual/Away/ScreenSync/external-owner behavior.

### #324 — Away/off convergence

- **Status:** MERGED/CLOSED via PR #330 at `0f4b2c2326d082d434678de937088a3641b4d7f8`; production rollout/real-Hue acceptance remain within the current merged-but-not-deployed release boundary.
- Preserve Away suppression while tracking per-light OFF acknowledgements and bounded unresolved-light retry/reconnect behavior.
- A stale Away retry must not survive a newer Home lifecycle generation.
- Reuse structured per-light success/failure discipline rather than another boolean-only whole-home API.
- **Historical implementation model:** Sol High.
- **Reopen only if:** new evidence shows safe convergence would require weakening Away suppression or replaying historical lighting state.

### #246 — durable per-light manual ownership (closed implementation)

- **Status 2026-10-08:** Closed. The following is retained as historical implementation guidance, not an actionable task. Verify any release/physical claim separately.
- Preserve still-valid manual light holds across ordinary backend reconstruction.
- Restore metadata only; do not replay Hue state or persist the whole engine.
- Authority surfaces: `EngineState`, `LightOverrideManager`, `AutomationEngine._persist_override_state()/load_override_state()`, `LightApplicator.protected_light_ids()`, bootstrap ordering.
- Validate fresh/expired/malformed restore, clear-after-restore, delayed-save ordering, and protected-light behavior.
- **Worker:** Sol Medium.
- **Escalate if:** safe persistence requires changing mode-level ownership semantics, writing physical targets on restore, or cannot serialize mark/clear/expiry durably.

### #283 — microphone recovery and truthful capability health (closed implementation)

- **Status 2026-10-08:** Closed after PR #333. Post-deployment physical unplug/replug acceptance belongs to [#334](https://github.com/agatte/home-hub/issues/334); the following is historical guidance.
- Recover closed/unavailable PyAudio streams with bounded retry/backoff.
- Distinguish worker alive, microphone usable, classifier permitted, and last successful observation.
- Reset partial sensing evidence after capture loss; never fabricate observations or widen Social authority.
- **Worker:** Sol Medium.
- **Escalate if:** recovery requires process-wide supervisor redesign, forced cross-thread termination, or new sensing authority.

### #276 — Sonos writer audit (merged), remaining sprint gates

- **Status 2026-10-08:** Writer audit and two concurrency fixes merged via PR #335. #336 is closed; [#337](https://github.com/agatte/home-hub/issues/337) remains the open bounded ShareLink task. #276/#274 retain wider physical and ownership acceptance. The bullets below describe the earlier audit packet, not remaining unimplemented audit work.
- Inventory every Sonos mutation path and map owner, dimensions, guard, final mutation boundary, cancellation, restart behavior, and tests.
- Add only missing fake-device concurrency cases; do not invent another ownership service.
- Distinguish HomeHub-lock guarantees from external-controller races and worker-thread settlement.
- **Worker:** Sol High.
- **Escalate if:** an unowned production writer, contradictory lease semantics, destructive cleanup, or absolute guarantee over an unavoidable external race is discovered.

### Remaining contract reconciliation + #245 closeout

- The October 4 security duplicate batches are reconciled: #285-#296 are canonical and #297-#321 are closed as duplicates.
- Older stale umbrellas still worth a cheap reconciliation pass include #142, #244, #247, #253, #254, #276, plus #149 and the #157/#192/#217/#270 Dashboard/Canvas chain.
- For #245, current code/test evidence suggests the original background-game arbitration premise may already be superseded; verify before implementing.
- **Workers:** Luna-class for prescribed docs/issue reconciliation and #245 deterministic code/test closeout.

## Architecture-ready work

| Work | Design question | Next model |
|---|---|---|
| #131 per-action autonomy | First action-specific outcome/provenance lifecycle; independent outcome evidence; reversal/demotion semantics | **Sol Medium** |
| #138 Winding Down | Durable lifecycle session/overlay preserving underlying Activity and ownership across restart/cancel/end | **Sol High** |
| #139 Morning | Separate accepted wake, confirmed Morning, optional brief, and overnight path assistance | **Sol Medium** |
| #19 outage recovery | Conservative context reacquisition from bounded outage facts; never blind output replay | **Sol Medium** |
| #74 healed-outage history | Durable bounded outage observations/classification uncertainty | **Sol Medium** |
| #262 command/intent layer | Small provider-neutral command envelope + dispatcher that cannot carry caller-asserted permission | **Sol Medium** |
| #132 suggestions | Pending suggestion lifecycle, expiry/context invalidation, explicit accept/reject/modify/defer | **Sol Medium** |
| #51 operational alerts | Fault identity, acknowledgement, recovery/clear, severity and per-surface delivery | **Sol Medium** |
| #140/#141 events/guests | Temporary event authority + guest capability queues beneath lifecycle/manual/privacy controls | **Sol Medium** |
| #134 weather ambience | Relax/context eligibility composed with shared audio ownership | **Sol Medium** |
| #116 fusion metrics | Lane-specific evaluation using independent labels/objectives rather than mode agreement | **Sol Medium** |
| #36 Scene Browser | Expose existing eligibility/provenance without creating a second curator | **Sol Medium** |
| #187 cloud semantics | Bounded weather taxonomy using current provider context | **Sol Medium** |

## Decision-needed boundaries

### #131 graduation policy

Before thresholds are designed, choose the first action/context and define what counts as a meaningful correction/reversal. Do not derive graduation from broad confidence or the absence of complaints.

### #273/#274/#276 audio residual guarantee

Safe destructive stale-queue cleanup remains blocked by the lack of a device/provider primitive stronger than read-then-write preflight. A future architecture decision must state precisely what guarantee HomeHub claims against **external** Sonos-controller races. Preserve the current no-cleanup fallback meanwhile.

## Major evidence gates

| Work | Missing evidence before implementation/expansion |
|---|---|
| #129/#130 living room | Post-L6 quiet/listening/settled couch sessions: composition, repetition, corrections, autonomous-vs-manual presentation |
| #136/#243/#244 desk comfort | Remaining evening/night perceived balance and ScreenSync relevance |
| #137 → #13 kitchen | Missed dark visits, false activations, premature fades, correction rate on current inference |
| #202 Bed comfort | Fixture-specific evening/night/late-night ceilings including ScreenSync/non-bedroom lights |
| #236 Apple Health | Representative nights of latency, freshness, brief wakes, interaction vetoes and source differences |
| #117 predictor | Recent labeled serving rows, feature distributions, model version and per-class confusion |
| #253/#7 Game Day | Current real-game timing/no-spoiler behavior plus volume/intelligibility/end-to-end acceptance |
| #149 Travel | Hardened Return Home round-trip, restoration ordering and fresh post-return sensing |
| #40/#134 ambience | Acceptable long-form source quality and supported Sonos continuity |
| #160/#241/#55 security | Current dependency/CSP exposure; historical advisory counts are not current evidence |

Other evidence-gated or parked work is fully classified in **Section 5** of the dated audit. Consult that table before creating new backlog or purchasing hardware.

## Shared primitives worth reusing

- **Action outcome identity (#131):** action/context/policy/decision/session plus explicit response, reversal, correction and uncertainty. Music provenance is a precedent, not a universal schema.
- **Versioned incident evidence envelope (#240):** normalized source-qualified evidence/time/reasons; do not turn a living-room snapshot into global mutable state.
- **Durable outage observation (#74 → #19):** startup/host identity, bounded failure/recovery observations, affected components and classification uncertainty.
- **Suggestion lifecycle (#132):** pending/accepted/rejected/deferred/expired with context identity and dedupe.
- **Operational alert lifecycle (#51):** share delivery plumbing where useful but keep severity/ack/recovery distinct from suggestions.
- **Writer authority manifest (#276):** owner/dimensions/guard/final mutation/cancellation/restart/test.
- **Narrow clock/tick seam (#240):** wall time for persisted timestamps; monotonic time for deadlines/dwell.
- **Command envelope (#262):** domain/action/validated params/authenticated provenance/request ID/query-vs-action; never caller-supplied trust.

## Abstractions intentionally deferred

- #16 generic action-sequence executor until at least two accepted experiences demonstrably duplicate sequencing semantics.
- A universal device lease manager: Hue and Sonos have different observation/mutation guarantees.
- A generic AI task runtime until a second real task proves common needs.
- A universal physical-source model: #192 geometry truth must not become live occupancy authority.
- Whole-engine persistence: #246 only needs narrow manual-owner durability.

## #240 - accepted deterministic navigation-replay architecture

**Accepted design:** [`audits/REPLAY_ARCHITECTURE_2026_09_22.md`](audits/REPLAY_ARCHITECTURE_2026_09_22.md).

**Status:** The bounded navigation-v1 implementation is complete through deterministic trace/forensics, privacy-preserving capture/export, and fixed-evidence semantic diff. Slice 6 operational isolation is accepted: the real-host E2E on 2026-10-02 passed (`1 passed, 44 deselected in 31.57s`, pytest exit `0`, clean post-test Sandbox inventory). Slice 9's diff machinery is implemented, but its real-fixture half remains **EVIDENCE_GATED** because no eligible bounded natural capture has been obtained and no retained July input stream/checkpoint is complete enough to claim historical reproduction.

Supported v1 profile:

`normalized source-qualified physical observations -> PresenceFusion -> retained Working / House-State authority -> TransitLightingService -> LightOverrideManager -> recording adapter result -> Working/day restoration through LightApplicator`

Boundaries:
- target incident family: July 14-31 desktop-inactive repeated-transit behavior;
- first honest fixture: a new bounded natural daytime navigation capture, not a fabricated/reconstructed July sequence;
- one backend boot; explicit/retained Working intent; desktop sensing unavailable;
- no active scene/effect/ScreenSync owner;
- ScreenSync, DeskExit evening/corridor, Sonos, Game Day, raw inference, dashboard replay, and whole-home simulation are out of v1;
- replay starts after ingress timestamp normalization at `PresenceFusion.on_observation(PresenceReading)`;
- replay stops at final per-light request, recording adapter result, and resulting simulated owner/cache/navigation state.

Implementation order:
1. **COMPLETE (Luna Low)** - exact navigation-v1 consumption/state/clock/side-effect manifest: [`replay/NAVIGATION_V1.md`](replay/NAVIGATION_V1.md).
2. **COMPLETE** - versioned navigation-v1 bundle schema + strict validator/fixture-only reader (`4003d23`), including exact checkpoint-state enforcement, member/digest/order/session validation, explicit incomplete/unsupported errors, and raw-media rejection.
3. **COMPLETE** - replay-safe DecisionClock injection for PresenceFusion, TransitLightingService, and LightOverrideManager plus passive camera-threshold import cleanup. The replay-excluded legacy ScreenSync wall read in LightApplicator remains unchanged per the exact Slice 1 manifest. Independent Sol Medium review found no blockers; advancing-clock and exact-deadline tests cover separate read opportunities.
4. **COMPLETE** - narrow Activity/Working composition extraction with production-equivalence tests (`f83d771`). Passive shared policy/composition helpers now preserve strict expiry boundaries, property short-circuits, learner-await/read ordering, lux hysteresis continuity, and normal ScreenSync/application ownership. Independent Sol Medium review found no blockers.
5. **COMPLETE** - deterministic scheduler + checkpoint model. Replay now has an offline virtual UTC/monotonic clock, stable deadline/enqueue ordering, same-time append semantics, cancellation and exception behavior, recorded-input delivery without synthesized cadence, and typed quiescent checkpoint continuation. Non-empty wall-clock adjustments are rejected until their capture semantics are explicitly defined. Sol High implementation plus independent review found no blockers; 32 replay scheduler/bundle tests, Ruff, and diff-check are green.
6. **COMPLETE / OPERATIONAL ISOLATION ACCEPTED (Sol High)** - offline composition root wires the bounded production decision participants to data-only recording light/event sinks, restores exact checkpoint state, preserves mode/per-light expiry and Working restoration ordering, rejects unmapped acknowledgement timing, and locks the reviewed project/external import closure. The operational runner now uses a fresh transient Windows Sandbox plus a broker-created zero-capability AppContainer child; the stage is read-only, networking/device-facing channels are disabled, no production/Home/credential/database mapping is exposed, and no writable host export path exists while the replay child runs. Guest completion is positively proven before a fresh writable export mapping is added. The controlled real-host E2E passed on 2026-10-02 with pytest exit `0` and clean post-test Sandbox inventory; focused validation is `44 passed, 1 skipped` and the broader replay suite is `90 passed, 1 skipped`.
7. **COMPLETE** - deterministic trace/forensics + synthetic contract replay (`8b5b9d4`), with explicit certainty classes, causal/evidence links, reason codes, and gate states.
8. **COMPLETE** - bounded privacy-preserving capture/exporter (`e0da717`), opt-in only, quiescent-cut guarded, field-allowlisted, and bounded to 15 minutes / 16 MiB by default.
9. **DIFF COMPLETE / REAL FIXTURE EVIDENCE_GATED** - `backend/replay/diff.py` performs deterministic FIXED-EVIDENCE COUNTERFACTUAL alignment and rejects changed FACT streams; one eligible real capture is still required for evidence-backed golden assertions.
10. **COMPLETE** - accepted handoff/status and usage documentation. Residual work is an evidence acquisition gate, not another implementation slice.

Important findings to preserve during implementation:
- Transit internal `active` state is not proof that a write succeeded; the manager may suppress or receive zero successful acknowledgements.
- Direct navigation writes through `LightOverrideManager` have different guards from normal `LightApplicator` writes. Replay must expose that distinction rather than normalize it away.
- Transit currently lacks DeskExit's explicit unknown-physical-authority gate. Treat this as a separate correctness finding, not a replay-extraction change.
- Missing required initial state/order must yield an incomplete/uncertain replay, never healthy/Home/empty defaults.
- Counterfactual output is explicitly **FIXED-EVIDENCE COUNTERFACTUAL**; it cannot infer changed human behavior or environmental feedback.

The accepted design contains the full bundle schema, virtual wall/monotonic time rules, initial-state matrix, trace schema, no-actuation proof, counterfactual limits, capture contract, implementation slices, landing order, and acceptance criteria.

## Model economy

Use the [admin hub](PROJECT_ADMIN_HUB.md#codex-delegation-and-usage-check-504) for current preferences and launcher holds.

## Update discipline

Change this map only when the route or dependency changes. Date the affected
scope. Keep implementation evidence on the PR, decisions on the owning issue
or spec, and earlier audits intact. No recurring reconciliation deadline.
