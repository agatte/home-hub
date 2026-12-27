---
name: homehub-diagnose
description: Diagnose HomeHub runtime, service, API or log issues, mode or sensor behavior, SQL errors, local database discrepancies and stale saved reports.
---

# HomeHub Diagnose

Start read-only and load only the reference for the implicated lane:

- Queries, saved reports or stale data: `references/reports.md`.
- Runtime/API/device/deploy/connectivity: `references/runtime.md`.
- House/activity mode, presence/camera, ML/fusion, overrides:
  `references/automation.md`.
- Recent warnings, tracebacks, restarts, or named log patterns:
  `references/logs.md`.

Use current production evidence for live questions; do not infer runtime truth
from code alone. Prefer bounded endpoints, journal windows, and SELECT-only data.

Explain the causal chain and uncertainty, classify the finding when useful, and
recommend the smallest next action. Live writes, restarts, or deploys remain
separate actions unless already authorized.
