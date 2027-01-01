# Runtime and API

Follow the [diagnosis skill](../SKILL.md) for access. Check sample time,
readiness, health and coverage independently. Inspect only relevant fields.

- Feature checks include heartbeats, Hue and Sonos breakers, model status,
  Game Day feed ages and failures, camera lux, replica and living room gate.
  A current heartbeat alone cannot confirm physical behavior.
- When Operations is sampled, compare service state, invocation and transition
  with the expected lifecycle. An inactive on-demand job can be normal.
- For deployment comparisons use [deploy-home](../../deploy-home/SKILL.md).
  Report what was observed, remaining uncertainty and the next useful step.

Never issue live writes for a diagnostic smoke test.
