---
severity: moderate
priority: P2
estimate_h: 8
triage: "`openrouter-free` and `openrouter` still separate baskets (209 refs) (2026-10-13)"
---

# OpenRouter is one provider with one key: merge the `openrouter-free` and `openrouter` baskets

Owner, 2026-10-05: the card said "OpenRouter (free tier)" - a leftover of the old split of ONE account into a free basket and a paid basket.

Under the per-model price rule (a585b02 (archive: «feat: a model's price comes from its provider, an unpriced model is…»)) it is one provider with one key: each model's price comes from OpenRouter's own listing (`pricing.prompt` / `completion`, or the `:free` suffix), and the paid switch gates only the priced models.

## Done in this run

The registry entry is named "OpenRouter" (it was "OpenRouter (free tier)"). Nothing else: the two baskets are still two catalogue keys (`openrouter-free`, `openrouter`), two policy names (`enabled: openrouter-free`, `paid: openrouter`, `free_providers: openrouter-free`, `capacity: {openrouter-free, openrouter}`, `provider_rpm`) and one registry entry whose `allowance` is `openrouter-free` and `store_basket` `openrouter`.

## Why the merge was not done blind

The names are in the live config's `model_name`/route rows, in `quota-state.json` (`openrouter-free` carries the `free band` window with `free_only: true` and the `credit` window), in `quota_gate` (`learn_429` names the provider; REMAINING in the b525c8b (archive: «provider_map: one reader of the registry for the gates, the planner…») test), in `plan-membership.json`, in the spend log's provider column and in the panel's `allowance_of` (which already maps the registry id `openrouter` to the allowance `openrouter-free`). A rename of the basket moves all of them at once.

## Plan

1. The catalogue writes ONE list under one basket (`openrouter`); a row's `free` is its own (price or `:free`).
2. The registry entry keeps one `allowance`; its `adapter.quota` keeps the free daily band (1000 a day, `free_only`) and the credit window as two windows of that one basket, so `quota-watch` and the quota gate holds keep working (a `free_only` window holds the free models only; a priced model draws on the credit).
3. Every basket-name reference goes through `provider_map` (`names_of`), none by literal. Migration of the policy keys and of the live `quota-state.json` baskets in a `rig/` script with rollback; a read-only `model-plan --check` before and after gives the same lanes.
4. Delete what the merge replaces: the `openrouter-free` / `openrouter` split in `model-catalog` (`PROVIDERS`), the `-free` suffix rule in `quota_gate.spent_now`, the second `capacity` / `paid` / `free_providers` keys.

## Acceptance

Lanes unchanged on the live data; the `/providers` page shows one OpenRouter card whose free models are always eligible and whose priced ones follow the switch; the b525c8b (archive: «provider_map: one reader of the registry for the gates, the planner…») test passes with its REMAINING list shorter by `("quota_gate.py", "openrouter")`.


## Done (2026-10-18, branch `fix/allowance-names-say-what-they-are`)

Owner, 2026-10-18: the account is `openrouter`, "if we share free-llm with other people, everything must be correct".

- The registry names one allowance, `openrouter`, and lists `openrouter-free` under the new `aliases` field; `provider_map` reads an alias as the account (`names_of`, `account_names`, `entry_of`, `alias_table`, `rename_tree`). `store_basket` is gone from the entry: the stores and the policy use the allowance.
- `model-catalog` lists one basket, `openrouter`, every row with its own price class; the paid switch gates the priced rows, `lanes:` the two classes. `model-plan` reads a catalogue or a policy still filed under the old name as the new one.
- The `-free` suffix rule is deleted from `quota_gate` (a window's `free_only`, or a pause's `free_only: true`, takes out the free deployments only), `quota-watch` and the two copies of `split_account` (now `provider_map.free_band`: a registry meter, not a name).
- `devtools-stacks/litellm/allowance-rename` moves the live stores and the policy (dry run by default). The golden fixture was migrated by it and the planner's goldens re-recorded: the lanes (`config.yaml` goldens) are byte for byte the ones before; only names and column padding changed.
