---
name: regression-review
description: Review a HomeHub change, investigate a regression or design tests for an implementation or handoff.
---

# Regression review

Start with what the recipient can observe. Confirm the requested workspace
and data source before querying similarly named services. Read the applicable
agreement, the active call site and the current signature.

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
  For each confirmed defect, show the rule and how the implementation
  violates it. Label unverified risks and policy suggestions separately.
  Keep valid failing checks even when both versions fail.
- A follow-up can change the supplied example. Open the current input
  with its defaults before reusing an older check. Preserve the new values
  except for changes the user requested. Compare the saved inputs and
  assertions with the request. If two examples remain plausible, keep
  and label both inputs. Assert only what the current agreement establishes
  for each. Flag unresolved expectations.
- For a shared rule, trace where the same decision is used. Test what
  happens when inputs agree, conflict or are missing. Check which cases
  should change and which should retain their previous behavior.
- When each tool call tests one input, cover each distinct risk with a
  focused example and a nearby control. Skip equivalent permutations
  unless full coverage is required. Where available, batch larger sets
  or run a local test. Check which inputs produced each result. Say what
  you sampled.
- Complete required checks, then save and reopen each result when it is
  due, before optional exploration. Check the saved example and verdict
  again if a later finding changes either.

When a replacement arrives, read its accompanying documentation. Run the
same saved checks against the exact versions in question. Inspect mismatches
and verify which version the recipient will get. Say which defects remain
and which fixes have evidence.
