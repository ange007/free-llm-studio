# A credits provider is priced at zero, so its dollar budget cannot be measured

## Why
Measured on 104, 2026-10-07, after the USD meter was installed (6a117fb3 (archive: «fix: a cost estimate says how many calls the spend log has no price…»)):
- **Every Mistral call is priced at $0 by the gateway.** All 3,582 calls this month have spend 0, while the Mistral console showed $10.02 estimated for 4.07k requests on Oct 1–7.
- **So the estimate cannot measure the budget.** The new USD window falls back to it with no admin key: used 0, limit unknown, `unpriced_calls: 3582`. And a 402 "budget exhausted" cannot calibrate a dollar limit from a spend of 0.
- **The likely cause:** the planner or config writes `input_cost_per_token: 0` for a provider marked `billing: free`, which hides the list price. A credits provider is free to us but is charged against a budget at list price.

## Acceptance
- **Cost at list price for a budget provider.** A provider whose access is free credits (a budget, `unit: usd`) has its deployments costed at the model's list price (LiteLLM's model map or the registry's price), not 0. Spend rows then carry the cost and the USD estimate measures the budget. "Free to us" stays the separate flag the lane rules read (free/paid lanes), so its lanes and paid-only-as-fallback rules do not change.
- **Calibration.** The first `budget exhausted` 402 then learns a real dollar limit.
- **The panel** shows the spend in USD against that limit, and stops showing "unpriced calls" once prices exist.
- **No provider names in code.** The rule reads the registry's access/unit.

## Closed 2026-10-11

Fixed by c8fa3e44 (archive: «fix: a dollar-budget provider's free deployments are no longer priced…») (the planner reads the registry, lane_policy.is_usd_budget, and writes the catalogue price instead of input_cost_per_token 0 for a dollar-budget provider; the free flag the lane rules read is unchanged) and 6a117fb3 (archive: «fix: a cost estimate says how many calls the spend log has no price…») (a cost estimate says how many calls have no price); tests/test_credits_provider_is_priced.py, tests/test_credits_in_dollars.py.
