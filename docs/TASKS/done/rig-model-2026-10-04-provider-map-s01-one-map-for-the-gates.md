---
id: rig-model-2026-10-04-provider-map-s01-one-map-for-the-gates
project: free-llm
source: measurement
severity: important
status: proposed
depends_on: []
evidence:
  - "docs/research/2026-10-04-provider-specific-code-audit.md sections 2, 3.1 and 5: the prefix -> basket map is copied at 14 sites in 11 files, basket -> prefix in 6 files."
---

# One provider map, read from the registry, for the gates and the planner

Owner principle 2026-10-04: no behaviour depends on a provider or model name in code; a quirk is an optional, documented,
panel-visible setting in one place (the registry's `adapter`). Slice 1 of 9 in the audit, section 7.

## What to do
1. Add `devtools-stacks/litellm/provider_map.py` (stdlib only, mtime-cached read of `providers-registry.json`):
   `basket_of(route_or_host)`, `prefix_of(basket)`, `env_of`, `base_of`, `same_account(a, b)` (registry `id` vs `allowance`).
   It mirrors `rigcore/panel/providers.py:allowance_of`, which is already right.
2. Migrate to it: `quota_gate.py` (`PREFIX_OF`, the `"cloudflare" in base` branch in `provider_of`), `budget_gate.py`
   (`PROVIDER_BUCKET`), `last_chance.py` (`SAME_ACCOUNT`), `last-chance-scrub` (`PROVIDER_ALIAS`), `model-plan`
   (`PREFIX`, `API_BASE`, `KEY_ENV`, `PROVIDER_ALIAS`, the openrouter sibling test).
3. The gateway copy installs beside `quota_gate.py` (litellm loads callbacks by path; follow how `copilot_quota` is found).
   A missing registry is a loud start-up error: a wrong basket spends the wrong quota, so no silent fallback.
4. Do not touch the 429 hold in `quota_gate` (HOLD_PROVIDERS, learn_429): another agent is making it universal now.

## Acceptance
- For every entry of the live registry, `basket_of(prefix + "/x")` equals what the old dicts returned (a one-off comparison test over
  the registry, kept as a unit test).
- The migrated files contain no provider-name dict or tuple in code, only comments.
- `model-plan --dry-run` on 109 produces a config byte-identical to before (md5 of the written config).
- md5 parity repo vs gateway host after deploy; the quota_gate tests pass in the slot.

## Rules for every slice
- Tests run only in the 109/105 slots, never locally.
- Each slice deploys alone; the replacement deletes what it replaces in the same commit.

## Closed 2026-10-11

Done by b525c8bc (archive: «provider_map: one reader of the registry for the gates, the planner…»): devtools-stacks/litellm/provider_map.py is the one reader; tests/test_provider_map.py compares every old table (OLD_BUCKET, OLD_HOST, OLD_PREFIX_OF, ...) with what the registry derives, and tests/test_provider_names_are_not_in_code.py keeps provider names out of conditionals (its REMAINING list is down to four entries, none of them a gate table).
