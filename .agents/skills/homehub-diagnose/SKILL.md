---
name: homehub-diagnose
description: Diagnose HomeHub runtime, service, API or log issues, mode or sensor behavior, SQL errors, local database discrepancies and stale saved reports.
---

# HomeHub Diagnose

For live Latitude questions during assigned work, use `homehub_status` from
`homehub_diagnostics` first, including feature development, troubleshooting,
release preparation and verification. Reuse a relevant fresh sample across
workers. For local tests or historical reports use the relevant local evidence.

If discovery is missing, follow the private Operations playbook's Latitude
diagnostics section for the same approved client. Respect [#631](https://github.com/agatte/home-hub/issues/631).
Stop on denial, disabled access or trust failure. No alternate transport.
This approval grants no shell, raw journal, database or general API access.
Use the matching reference for interpretation and offline reproduction.

- Queries, saved reports or stale data: `references/reports.md`.
- Runtime/API/device/deploy/connectivity: `references/runtime.md`.
- House/activity mode, presence/camera, ML/fusion, overrides:
  `references/automation.md`.
- Recent warnings, tracebacks, restarts, or named log patterns:
  `references/logs.md`.

Treat unavailable, stale and missing fields as unknown. Keep other work
moving. Ask for a single bounded owner check only if missing evidence
changes the decision and cannot be obtained from existing receipts.

Explain the causal chain and uncertainty, classify the finding when useful, and
recommend the smallest next action. Live writes, restarts, or deploys remain
separate actions unless already authorized.
