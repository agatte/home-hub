# Home Hub Documentation

For a short engineering request, use the [native HomeHub workflow](PROJECT_ADMIN_HUB.md#native-homehub-workflow).
For a resumed issue, check the latest decision and active task before acting.
For product behavior use the owning specification below.

**Looking for current work, decisions, or outstanding gates?** Start with the [Project Admin Hub](PROJECT_ADMIN_HUB.md), which routes to the authoritative specs, live GitHub issues/PRs, and operational evidence. It is a navigation guide, **not** another source of product or deployment truth. [Project Admin organization tracker: #339](https://github.com/agatte/home-hub/issues/339). For ChatGPT/Codex knowledge capture and handoffs use the [Agent Knowledge Workflow](KNOWLEDGE_WORKFLOW.md) ([#365](https://github.com/agatte/home-hub/issues/365)).

**Last issue/gate routing reconciliation:** October 8, 2026 (documentation-only; live production status not verified). See [`EXECUTION_MAP.md`](EXECUTION_MAP.md) for the living execution view. Dated evidence baselines include [`audits/ARCHITECTURE_ORCHESTRATION_AUDIT_2026_09_22.md`](audits/ARCHITECTURE_ORCHESTRATION_AUDIT_2026_09_22.md) and [`audits/LIGHTING_AUTHORITY_AUDIT_2026_10_04.md`](audits/LIGHTING_AUTHORITY_AUDIT_2026_10_04.md). Earlier reconciliations remain historical evidence.

## Document ownership

- [`PROJECT_SPEC.md`](PROJECT_SPEC.md) is the single authoritative source for
  cross-system product direction, experience policy, architecture, and
  roadmap. Its August 14, 2026 Product Experience Contract distinguishes
  `SHIPPED/CURRENT`, `DECIDED TARGET`, `RESEARCH NEEDED`, and `DEFERRED`.
- `SHIPPED/CURRENT` requires current committed-code evidence; where deployment
  matters it also requires reliable deployment/current-state evidence, and a
  health claim requires explicit production verification. Dated repository
  records alone do not establish current capability or health.
- Subsystem specs own detailed design and implementation constraints within
  their domain, while deferring to `PROJECT_SPEC.md` for cross-system policy:
  [`ML_SPEC.md`](ML_SPEC.md), [`GAMEDAY_SPEC.md`](GAMEDAY_SPEC.md),
  [`GAMING_EXPERIENCE_SPEC.md`](GAMING_EXPERIENCE_SPEC.md),
  [`PERSONALITY_LAYER.md`](PERSONALITY_LAYER.md), and
  [`PRESENCE_LIGHTING_SCENARIOS.md`](PRESENCE_LIGHTING_SCENARIOS.md).
- [`DASHBOARD_REDESIGN_VISION.md`](DASHBOARD_REDESIGN_VISION.md) owns the active
  Dashboard UI/UX target language and information-architecture direction for
  #157 while deferring cross-system policy to `PROJECT_SPEC.md`.
- [`EXECUTION_MAP.md`](EXECUTION_MAP.md) is the living cross-issue execution and
  orchestration view: readiness, sequencing, dependencies, model/depth handoffs,
  and links to detailed packets. It does not override `PROJECT_SPEC.md`, current
  code/runtime evidence, or the owning GitHub issue.
- [`Future_Development.md`](Future_Development.md) is a concise,
  non-authoritative idea and GitHub-issue index. Its entries and issue labels
  do not set roadmap priority.
- [`AI_SEMANTIC_LAYER.md`](AI_SEMANTIC_LAYER.md) is the non-authoritative
  research architecture for future generative/multimodal AI tasks. It does not
  grant model output lifecycle, room, or device authority.
- Dated incidents, audits, investigations, and cleanup plans are historical
  evidence. Preserve their original conclusions; add a current-status note or
  canonical cross-reference instead of rewriting history.

## Architecture and design

- [`DASHBOARD_REDESIGN_VISION.md`](DASHBOARD_REDESIGN_VISION.md) — active Dashboard redesign vision: living apartment canvas, contextual hierarchy, semantic motion, Analytics/inference-machine language, mobile/desktop composition, and explicit rejected precedents
- [`HOMEHUB_ACCESS_AND_REDESIGN_HANDOFF_2026_11_23.md`](HOMEHUB_ACCESS_AND_REDESIGN_HANDOFF_2026_11_23.md) — verified Nov 23 operational handoff: ports 8000/8443, kiosk, mDNS versus Pi-hole hostname limitations, owner device login persistence, live #541/#542 rollout evidence, and current #461 redesign resume point (dated evidence, not product policy)
- [`GAMING_EXPERIENCE_SPEC.md`](GAMING_EXPERIENCE_SPEC.md) — schedule-aware, game-specific Gaming presentation, fixture roles, bounded telemetry effects, and calibration policy
- [`CONFIDENCE_FUSION.md`](CONFIDENCE_FUSION.md) — multi-source confidence and activity fusion
- [`AI_SEMANTIC_LAYER.md`](AI_SEMANTIC_LAYER.md) - provider-neutral research architecture for grounded analysis, structured interpretation, shadow semantic tasks, and bounded natural-language actions
- [`PRESENCE_LIGHTING_SCENARIOS.md`](PRESENCE_LIGHTING_SCENARIOS.md) —
  historical presence/lighting decisions and subsystem implementation detail
- [`LIGHTING_EXPANSION.md`](LIGHTING_EXPANSION.md) — current expansion plan and installed L6/Plant Wash record; later hardware remains planned
- [`HomeHub_Travel_Mode_Design.docx`](HomeHub_Travel_Mode_Design.docx) - historical accepted proposal/reference for the Latitude HOME/TRAVEL contingency lifecycle tracked by #149; V1 HOME/TRAVEL/RETURNING_HOME behavior is shipped, while #145 now designates the Latitude as the always-home core and current runtime truth lives in `PROJECT_SPEC.md` plus the host-control code
- [`AGENT_STRATEGY.md`](AGENT_STRATEGY.md) — operational-agent strategy and retired monitoring loops
- [`Future_Development.md`](Future_Development.md) — non-authoritative issue
  and idea index

## Incidents and audits

- [`audits/HARDWARE_PURCHASE_DISCUSSION_2026_10_24.md`](audits/HARDWARE_PURCHASE_DISCUSSION_2026_10_24.md) — current purchase discussion checkpoint: $300–500 budget, desktop versus server priorities, local coding/knowledge AI goals, price evidence and unresolved questions; no hardware selected

- [`audits/HOME_SERVER_PURCHASE_AUDIT_2026_09_29.md`](audits/HOME_SERVER_PURCHASE_AUDIT_2026_09_29.md) — preserved September 29 home-server/AI purchase research; historical pricing and proposed capacity, not a purchase or migration approval

- [`audits/LIGHTING_AUTHORITY_AUDIT_2026_10_04.md`](audits/LIGHTING_AUTHORITY_AUDIT_2026_10_04.md) — dated read-only lighting ownership/lifecycle audit; preserves the strong central compositor findings, delayed/transient final-write gaps, rejected hypotheses, regression plan, and issue routing to #322/#323/#324
- [`audits/ARCHITECTURE_ORCHESTRATION_AUDIT_2026_09_22.md`](audits/ARCHITECTURE_ORCHESTRATION_AUDIT_2026_09_22.md) — dated read-only Astra reconciliation of authority docs, relevant code surfaces, and all 77 open GitHub issues; preserves detailed findings, issue classifications, execution packets, and the original #240 follow-up brief
- [`audits/REPLAY_ARCHITECTURE_2026_09_22.md`](audits/REPLAY_ARCHITECTURE_2026_09_22.md) — accepted Astra Medium design for #240's bounded deterministic navigation replay, including the evidence-capture gate, bundle/time/checkpoint contracts, structural no-actuation proof, and downstream Luna/Terra implementation slices
- [`DASHBOARD_UX_AUDIT_2026_08_18.md`](DASHBOARD_UX_AUDIT_2026_08_18.md) — dated pre-redesign Dashboard UI/UX audit and issue-reconciliation evidence; target direction now lives in `DASHBOARD_REDESIGN_VISION.md`
- [`INCIDENT_2026_07_DESKTOP_INACTIVE_LIGHTING.md`](INCIDENT_2026_07_DESKTOP_INACTIVE_LIGHTING.md) — lighting instability while Anthony was home but the desktop was inactive, plus its remediation plan
- [`REPO_CLEANUP_2026_07_31.md`](REPO_CLEANUP_2026_07_31.md) — cleanup inventory, deletion reasoning, retained local state, and regeneration commands
- [audits/PRODUCTION_AUTONOMY_EVIDENCE_AUDIT_2026_08_01.md](audits/PRODUCTION_AUTONOMY_EVIDENCE_AUDIT_2026_08_01.md) — dated, read-only production/autonomy evidence snapshot and implementation handoff
- [`archive/AUDIT_2026_05_05.md`](archive/AUDIT_2026_05_05.md) — archived full-system audit and resolved or deferred findings
- [`archive/Audit_Summary_2026-04-28.txt`](archive/Audit_Summary_2026-04-28.txt) — earlier archived audit summary

When code, production, and documentation disagree, record the evidence level
explicitly. Update `PROJECT_SPEC.md` for cross-system policy changes, update the
owning subsystem spec for implementation-detail changes, and do not use a
future issue or historical incident as proof of current behavior.
