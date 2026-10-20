---
id: rig-model-2026-10-04-gateway-p1-pace-each-provider-key-and-model
project: free-llm
source: operator
severity: major
status: rejected
depends_on: [rig-model-2026-10-04-gateway-p2-an-exhausted-lane-waits-for-its-earliest-return]
evidence:
  - "The design's pace_gate (a token bucket per (key env name, upstream model), AIMD, a wrap of
    Router.async_get_available_deployment and an exclusion re-pick loop) was written against the flood night: nemotron-3-super
    3,665 failures against 2,013 successes, one throttled model at the head of four lanes (six deployments)."
  - "Independent review 2026-10-04 (docs/research/2026-10-04-gateway-no-stall-design-review.md, section 2 P1): the flood was a
    planner artefact that widen_lane already fixed (super is now the LAST link of four lanes; caller 429s 39.3% -> 2.3%); no rate
    number exists (r0 = 3 is below the 7.75 a minute sustained for a whole hour, 465 ok of 598 attempts at 10-03 20h UTC); the
    bucket is a new wrap on the hottest path, an exclusion/re-pick loop over `_excluded_deployment_ids` (which the router pops
    and uses for its own failover), a new snapshot file and a side effect on model-plan (adding nim to per_model_providers
    splits the NIM figure into a pool per model and raises every by-name NIM row's share)."
  - "Owner decision 2026-10-04: P1 pace_gate is NOT built. The owner's 'wait before sending' behaviour is the two-level rpm
    limit (the router stops offering a model at its limit) plus lane_wait, with no pacing callback."
acceptance: "REJECTED, nothing built. The reactive form the review recommends - a hold on a throttled (key, model) pool inside
  quota_gate, no new callback, no rate constant - is filed as a conditional task:
  rig-model-2026-10-04-gateway-quota-gate-holds-a-throttled-pool-if-429s-return."
generated_by: claude
proposed_on: 2026-10-04
decided_on: 2026-10-04
---

# Pace each provider key and model: one budget across every deployment and lane that shares it

Rejected as designed (see the evidence). What replaced it:

- the owner's two-level rpm rule (`providers.yaml` header; `model-plan` `rpm_levels` / `effective_rpm`; 0 or absent = no
  limit at either level, the smaller of the two wins, the provider's is shared by all of its models and lanes) - a model at its
  limit is filtered by the router and `lane_wait` waits (tier 1b);
- `lane_wait` staggering waiters one per tick, which is what made the token bucket unnecessary (review P2 item 4);
- the conditional hold-off task named in the acceptance, to be built only if the 429 rate rises above 5% again.
