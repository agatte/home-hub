---
name: regression-review
description: Review a HomeHub change, investigate a regression or design tests for an implementation or handoff.
---

# Regression review

Start with what the recipient can observe. Read the applicable agreement and
the implementation that actually runs. Check the call site and the current
signature. An old plan can describe a different version.

- Try to reproduce each suspected failure on the old copy. Pair a minimal
  example with the nearest passing case. Vary identity, order, units or a
  boundary where they could change the answer.
- Check what the affected row, returned value or saved file actually says.
  A warning elsewhere can coexist with an incorrect claim. Assert the fact
  independently of incidental wording. Check whether a rule applies before
  selection or only to the selected records.
- For stateful behavior, follow success with a failure and then a request
  that would reveal stale state. Compare with a successful continuation.
  A useful fallback can still mean the requested operation failed. Check
  which context the next request may rely on.
- Record the initial decision and evidence before expanding the suite.
  Separate confirmed defects, unverified risks and proposed policy changes.
  Keep valid failing checks even when both versions fail.

When a replacement arrives, read its accompanying documentation. Run the
same saved checks against the exact versions in question. Inspect mismatches
and verify which version the recipient will get. Say which defects remain
and which fixes have evidence.
