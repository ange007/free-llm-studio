---
id: rig-model-2026-10-04-provider-map-s03-the-local-floor-is-a-flag
project: free-llm
source: measurement
severity: important
status: proposed
depends_on: [rig-model-2026-10-04-provider-map-s01-one-map-for-the-gates]
evidence:
  - "docs/research/2026-10-04-provider-specific-code-audit.md rows 14-16, 21-22, 28, 36-37, 40: about 25 `provider == \"ollama\"` tests in model-plan and about 45 more prefix tests elsewhere; the registry already has `access: local`."
---

# The local floor is a registry flag, not the word ollama

Slice 3 of 9 (audit section 7).

## What to do
Add `is_local(route_or_basket)` to `provider_map` (registry `access: local`). Replace the `provider == "ollama"` tests in `model-plan`
(placement, quota, bench skip, last place), `LOCAL_SERVICES`, and the prefix tuples in `budget_gate.py`, `prune_guard.py`,
`latency_plan.py`, `local_window.py`, `model-autoroute`, `chain-audit`, `model-context-bench`. `ollama_local_window` and
`ollama_endpoints` read `num_ctx`, chat API and think-off from the local entry's `adapter` instead of module constants.

## Acceptance
- Non-comment `ollama` lines in `model-plan` are only the adapter reader; the other files name no runtime.
- A second local runtime (a synthetic `access: local` registry entry for LM Studio) is placed last, never counted against a quota and
  never benched like a cloud model, with no code change (unit test with a synthetic registry).
- `model-plan --dry-run` config is identical on 109.

## Rules for every slice
- Tests run only in the 109/105 slots, never locally. Each slice deploys alone; the replacement deletes what it replaces.

## Closed 2026-10-11

Done by b525c8bc (archive: «provider_map: one reader of the registry for the gates, the planner…»): model-plan has no non-comment 'ollama' line left (grep over the file shows comments only); tests/test_provider_map.py test_the_local_floor_is_the_registry_flag_and_not_a_name and test_a_second_local_runtime_is_the_floor_with_no_code_change use a synthetic access: local registry entry.
