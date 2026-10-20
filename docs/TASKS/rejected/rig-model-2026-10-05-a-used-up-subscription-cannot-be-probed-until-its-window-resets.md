---
id: rig-model-2026-10-05-a-used-up-subscription-cannot-be-probed-until-its-window-resets
project: free-llm
source: measurement
severity: minor
depends_on: [rig-model-2026-10-04-provider-map-s04-one-quota-source]
evidence:
  - "GET https://opencode.ai/zen/go/v1/usage on 2026-10-05 17:22 EEST: rolling 0 % (resets 19:22Z), weekly 0 % (resets 2026-10-12 00:00Z), monthly
    100 % with status `rate-limited` (resets 2026-10-11 22:23:59Z). The monthly window of the paid subscription is used up 6 days before it renews, so
    the subscription's models cannot be probed (capability_carry, at most 5 a day per provider) until 2026-10-11."
acceptance: "After 2026-10-11 22:24 UTC the first quota-watch run shows the monthly window below 100 %, quota-replan re-plans once, capability_carry
  probes at most 5 of the subscription's models that day, and the confirmed ones appear in the plan_membership file's lanes for that provider."
generated_by: provider-quota branch
proposed_on: 2026-10-05
---

# The subscription is spent for the month; its models enter the lanes only after the reset and a probe

## Why
The owner's subscription is paid and active until 11.10, but its monthly allowance is already 100 % used. The quota gate holds it until the
reset, and the planner plans it at zero capacity; its models are probed by the generic tool probe (`capability_carry`) after the reset, not before:
a probe now would be refused with the same rate limit and spend one of the five daily probes.

## What changes
Nothing to write: watch the first run after the reset. If the owner wants the lane used before the reset, the only lever is a larger plan.

## Out of scope
An owner-set field for the subscription's end date: the provider's own monthly `resetsAt` is the period end, so none is needed.

## Closed 2026-10-13 (triage): obsolete

Reason: Watch item, "nothing to write"; window reset 2026-10-11 22:24Z has passed
