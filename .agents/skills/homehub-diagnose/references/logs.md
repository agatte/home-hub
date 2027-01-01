# Service warnings

Use the [approved sample](../SKILL.md) for service state, changed invocations,
stale tasks and breakers. It does not include journal entries. Use existing
owner postflight counts for the release window and current invocation.
Without counts, report warning coverage as unknown.

If a specific warning would change the next action, prepare one bounded
owner-side summary for that unit, time window and severity. Return only
counts and sanitized categories. Never request raw logs. Check whether
the timing matches the symptom before attributing a cause.
