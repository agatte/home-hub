# Concierge 0.1 offline evaluation

This is the standalone synthetic read slice for [HomeHub #262](https://github.com/agatte/home-hub/issues/262), scoped by the [owner transfer](https://github.com/agatte/home-hub/issues/262#issuecomment-7535912177) and [Dot checkpoint](https://github.com/agatte/home-hub/issues/262#issuecomment-7536024239). The base is `fb600596a9c2b8fd37884e104999e49abba3eed8`. The evaluator uses authored fixtures and a fixed clock. It imports no backend modules and makes no service, model, or device calls.

## Run in the admitted Sandbox worktree

```powershell
$py = 'C:\Work\home-hub-project\main\.venv\Scripts\python.exe'
& $py -B -m scripts.eval_concierge_offline
& $py -B -m scripts.eval_concierge_offline --case fall-dst-day-and-ambiguous-clock
& $py -B -m pytest --noconftest -p no:cacheprovider -q tests/test_concierge_offline.py
& $py -B -m ruff check --no-cache scripts/concierge_offline.py scripts/eval_concierge_offline.py tests/test_concierge_offline.py
```

The evaluator reports each named case and exits nonzero on failure. Every step checks its answer status, required and forbidden output fragments, and the exact reader trace, including zero reads for invalid scopes and action requests. The 46 named cases include coverage ending mid-minute and mid-second. Local labels retain seconds and fractional seconds when needed to distinguish an included event from the exclusive cutoff. The focused tests also check typed evidence references, confirm that invalid fixture data produces no claims or provider calls, and verify that evaluator failures affect the exit code.

## Fixture provenance and semantics

Every time, brightness, event and observation in the suite was authored for this worktree. The fixtures model differences found in the checked-in code at the base above.

| Fixture | Checked-in contract and projection |
| --- | --- |
| Current state | `AutomationStatus` has separate `house_state` and `activity`. The engine projects an occupied awake baseline as Home and General, and Away and Sleeping have no awake activity. A PC wake alone has no authority to exit Sleeping. An absent snapshot produces an unknown. The route's default status object cannot establish that the engine was available. [Automation schema](../backend/api/schemas/automation.py), [automation routes](../backend/api/routes/automation.py), [engine projection](../backend/services/automation_engine.py), [project spec](PROJECT_SPEC.md). |
| Historical evidence | The journal queries recorded events using Indianapolis midnight-to-midnight converted to UTC with an exclusive end. `ActivityEvent` is a recorded transition with nullable zone information. Fixtures use explicit synthetic room tags for filtering. Coverage is independently authored for the queried interval and a gap stays unknown. The journal generate route writes Markdown and requires an API key. [Journal service](../backend/services/journal_service.py), [journal routes](../backend/api/routes/journal.py), [event models](../backend/models.py). |
| Receipt and outcome | Bridge acknowledgement can precede or diverge from a physical light observation. The synthetic fixture models a receipt and an independently linked observation using separate IDs. The fixture link does not establish real telemetry availability. Missing or conflicting observations leave the outcome unknown. [Hue reconciliation in the project spec](PROJECT_SPEC.md), [event models](../backend/models.py). |
| Brightness preference | The learner distinguishes its effective preference map from exact `explicit_brightness` provenance. The editable snapshot read uses direct-owner authorization and `no-store`. The synthetic fixture simplifies this to per-light evidence in one fixed Relax/evening/any-weather bucket with separate confirmed and observed rows. The answer reports unknown confirmation for each observed-only light, including when another light has a confirmed preference. [Lighting learner](../backend/services/ml/lighting_learner.py), [learning routes](../backend/api/routes/learning.py), [direct-owner auth](../backend/api/auth.py). |

The five-minute current and preference snapshot age is an offline test policy. It applies to the copy's capture time. The historical result reports the archive capture and intersection with requested coverage. The reader compares UTC instants for freshness, half-open coverage, event order and receipt linking, and renders local offsets. Timezone-naive input to the read is rejected. A whole civil day can be 23, 24 or 25 hours. Explicit `HH:MM` endpoints must be on the same local date and unambiguous. The repeated fall hour is available through a whole-day read and each event keeps its offset. Explicit bounds during that repeated hour or the spring gap are rejected.

## Harness boundary

`Session.ask` takes a typed request with explicit read, action or mixed intent. Current state is house-wide. History takes one ISO date or `yesterday`, optionally a pair of local clock bounds and a known room. Preference reads require a known room. A date or room follow-up can reuse scope from the immediately preceding accepted read on the same topic. Requests on other topics, rejections, provider failures and provider timeout fallbacks clear the old scope. A scope-less follow-up after a fallback is rejected before any fixture read. Each session owns its own context in memory.

The optional fake planner must echo the exact validated read scope. The selected fixture collection must have unique typed evidence IDs whose kinds match their rows. Validation precedes filtering, claim rendering and provider invocation. The optional fake provider can propose only typed claim kinds with the exact evidence references that support them for that read. The harness withholds the answer on an invalid proposal. It generates the prose and returns its own typed claim references. On a provider `TimeoutError` it renders the deterministic fixture answer. The test simulates the exception without measuring or enforcing a provider deadline. This follows the constrained-claims precedent from [the #366 grounding evaluator](LOCAL_LLM_GROUNDING_EVAL_366.md).

The bounded correctness follow-up addresses the four findings from independent review `e64e908a9a7942ffb8a16c35c48cdde6` of implementation `28216413b17d40dbaf3838825c238f56`. The full offline evaluator passed 44 cases, the focused pytest suite passed 92 tests, and scoped Ruff checks passed in the admitted worktree. The updated local files are pending independent review.

The intent boundary starts with structured input. Free-form action detection, natural-language planning and inference quality are unqualified. Latency, production authorization and live behavior are also unqualified. A later approved benchmark needs independently held-out prompts, gold read scopes and evidence, plus human review of reasoning and abstention. Dot owns independent verification of the exact local diff before integration review. Any provider access, budget or consent remains a separate gate.
