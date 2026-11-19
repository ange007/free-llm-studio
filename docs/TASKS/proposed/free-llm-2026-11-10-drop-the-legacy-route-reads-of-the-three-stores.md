---
id: free-llm-2026-11-10-drop-the-legacy-route-reads-of-the-three-stores
project: free-llm
status: proposed
source: measurement
severity: minor
priority: P3
estimate_h: 2
generated_by: operator
proposed_on: 2026-11-10
evidence:
  - "docs/TASKS/done/free-llm-2026-10-27-finish-the-identity-cutover-c6-to-c8c.md, part two: C10 is done per store with a dual read (the planner sums the store-key cell and the legacy route cell for outcomes; reads the store key first, then the legacy spellings, for latency and cache share); 'the legacy reads are dropped once a run of each writer has passed (a later step)'"
acceptance: "the outcomes, latency and cache-share readers of the planner read the store key (`identity.store_key`) alone; a record filed only under a route string is no longer read; core tests/store-keys-identity.py holds it, and a model-plan --dry-run before and after is identical on the live stores (every store rebuilt from the spend log by its writer since the dual read shipped)."
check: "python3 tests/store-keys-identity.py"
files: litellm/modelplan/outcome_rank.py, litellm/modelplan/limits.py, litellm/latency_plan.py, litellm/cache_share.py
---

# Drop the legacy route reads of the three stores

The three route-keyed stores (outcomes, latency, cache share) are rebuilt from the spend log by their writers, which now file every row a call's address proves under
the store key. The planner still reads the legacy route cell second, so a row nobody rewrites would still count. Once each writer has run since the dual read shipped
(check the stores hold no route-only row for a deployment the registry proves), remove the second read in each reader and the legacy spellings in
`store-keys-identity.py`. A row whose address proves no provider stays keyed by its route: that is not legacy, it is the unproven case.

Out of scope: the planner's pools and lanes (done in C7).

## Batch 2026-11-11 (core 8b9f6f0): latency and cache share done, outcomes left on purpose

Measured on the gateway (104) before removing anything, 2026-11-10 23:18 UTC:
- latency (`reliability.json` `_latency.deployments`): the last write (02:53 UTC) predated the store key, 0 of 40 rows keyed; one run of the writer
  (`model-reliability 7`, what `model-refresh` runs daily) made it 39 of 39. The planner reads the store key alone now (`evidence._store_names`: the store key of
  each id, else the route as written - the unproven case).
- cache share (usage.json `cache_share.models`): 22 of 24 rows keyed; the 2 left are calls with no `api_base` in the spend log (unproven, keyed by the route as the
  writer files them). Store key alone, same function.
- outcomes (`model-outcomes.json` `since.lane_routes`, a 30-day window of rooms): 11 cells still sit under a route string a proven provider writes - on `code`
  83 rooms (67 merged) under `openai/Qwen3.8-27B` / `openai/Qwen/Qwen3.8-27B` against 2 under `hetzner|qwen3.8-27b`; the writer keys only the rooms since the store
  key. Dropping the route cell now would take that evidence from the hetzner rows, so `limits.store_keys` keeps the second key (docstring says why).

Left: drop the second key of `limits.store_keys` for the outcomes readers (`outcome_rank.stored_sum`, `eligibility` / `report` merged-room evidence) once
`model-outcomes.json` holds no route-only cell of a proven deployment - by 2026-12-11 the window has aged out, or earlier if the rig's `model-outcomes`
re-keys its older rooms. Check: the same count (cells without `|` whose route a registry provider writes) is 0.
