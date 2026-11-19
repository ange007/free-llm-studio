---
id: free-llm-2026-10-27-finish-the-identity-cutover-c6-to-c8c
severity: critical
priority: P0
project: free-llm
status: done
evidence:
  - "2026-10-27 identity-shadow --days 3 on 104: provider 126+178 rows, 10+12 diffs, all 'new names a provider the old missed' (opencode_go, cloudflare); price_class: last_chance.entry_is_free differs 13/126, row_is_free 49/2576 (29 github_copilot old free / new included), model_info.free 35/126 (gemma old no / new free), provider_of:885 6/126; last-chance membership 0 diffs; panel chips 2380 -> 2575 (181 merges); host/host_owner spend rows 0"
  - "Design docs/research/2026-10-20-one-identity-layer-design.md (C1..C11): C1-C5 live on 104; C6, C7, C8a/c, C9-C11 not done and never filed (model-usage-json:340 'Until C6'; model-daily-cap:1922 route.split('/')[0]; last_chance.py:136/149 and quota_gate marker_free/provider_of:885 keep their own free rules; GENERIC_PREFIX literal in provider_map.py:43)"
  - "2026-10-26 core 7846609: a route string matched a live link of one provider to another provider's row (two providers sharing openai/) - the class of bug C6/C7 removes"
acceptance: "(1) each string reader of design C6 calls the identity function for its subject; an identity-shadow run before the commit shows only intended differences; (2) last_chance.row_is_free/entry_is_free and quota_gate marker_free/provider_of call identity.price_class; the copilot (included vs free) and gemma (model_info.free vs price) differences are decided by the owner and recorded in the core CHANGELOG; model-plan --dry-run identical before and after; (3) route-keyed outcomes/latency/cache stores read basket|product first and the legacy key second, and the writer emits the new key in one install; (4) a test bans route.split('/')[0] and GENERIC_PREFIX literals outside identity; (5) identity-shadow is re-run after each step and its result recorded in this file."
---

# Finish the identity cutover: string readers, route-keyed pools, gateway price rules

Owner rule (2026-10-21): provider and model identification live in ONE core layer used by the gateway, the planner and the panel. Steps C1-C5
are live; the rest stopped without a task. Order: C6 per file (model-usage-json, model-daily-cap, quota_gate, model-watch, model-outcomes,
laneread, now.fallbacks, the panel's allmodels/models._pick), then C8c (gateway free rules -> identity.price_class; a quiet hour, the money guard
stays fail-closed), then C7/C10 (route-keyed pools and stores, dual read, one-install writer, a legacy aging window), then R4/R5 (modelident a
thin call, accept the 181 chip merges), then C11 (remove the literals). One commit per file; identity-shadow before and after each step - a
manual gate, never a timer (docs/OPERATOR.md section 8). Effort about 5 days.

## Batch 2026-11-10 (owner order: one batch, one test run, one ship)

Done in core (branch `fix/one-source-1110`, see the core CHANGELOG entry "which provider, which band: decided in one place"):
- C6, the core string readers: `model-usage-json` (with `known_endpoints`; an unmapped endpoint is `unknown`), `provider-state` (spend groups select
  `identity.SPEND_SELECT` with the real `model_id`, `known_endpoints`, `identity.of_route` over the live config; the route table and its head guess are
  gone), `model-daily-cap` (day rows, tokens, requests, owner cap, deny scope; `deployment_basket(exact=)` deleted), `policy-drift`, `budget_gate`,
  `llm-stats` (429 share per account, not per prefix), `model-watch` (verdicts filed under the provider the endpoint proves), `quota_gate` (events:
  `_event_provider`, no model-prefix fallback; pools: `identity.upstream_id`).
- C8c, partly: `last_chance.row_is_free` / `entry_is_free` and `quota_gate.provider_of` / `provider_spent`, `modelplan.quota`, `local_window` lost the
  `:free` literal - the free band is the registry's `free_tier` of a `free_only` meter (`provider_map.in_free_band`). The switch to
  `identity.price_class` is NOT made: it changes the copilot (free flag vs included) and gemma (flag vs price) rows; the owner's decision is pending.
- C11: `GENERIC_PREFIX` deleted (`provider_map.View` takes the registry's tables). `owns_bare_prefix` stays (the rig panel still reads it).
- Ratchet (acceptance 4): core `tests/spend-row-identity.py` fails on a new route-head split, a generic-prefix constant or a free-band literal.

Not done: C7 (the planner's route-keyed pools), C10 (latency, cache-share and outcomes stores keyed `basket|product` with a dual read) and the rig
R-steps (panel readers, model-outcomes, laneread) - a dual-read store migration needs its own install with the rig writer; left for a next batch.

## Batch 2026-11-10, part two (core 5593a65b, installed 71cd4932c)

- C8c done: `last_chance.row_is_free` / `entry_is_free`, the quota gate's spent hold (`holds_row`, `provider_spent`) and the planner's `settled_free`,
  `free_class`, `holds_model` read `identity.price_class` (a deployment: the stamped `model_info.price_class`). `marker_free`, `price_free`,
  `provider_map.free_marked` are deleted. Owner's decision applied: Copilot's 0x models are `included` (source `zero_rated`, `identity.costs_nothing`
  keeps their lane place; behind the free tail of the last-chance lane); a free flag beside a list price is priced. identity-shadow section 2 before:
  row_is_free 55/2669, entry_is_free 18/188, the gate's `:free` rule 31/188, model_info.free 55/188 differences; after (live, installed 71cd4932, 3 days): 0 on every reader (row_is_free, free_class, settled_free, measured_rating's listing class and purse rule over 2669 catalogue rows; entry_is_free and the gate's spent-hold inputs over 189 deployments). Lane heads unchanged; the last-chance lane's subscription rows sit behind the free links (goldens re-recorded).
- C7 done: the live chain (`ordering._read_live_lanes`, `previous_position`, `member_rows`, `live_since`, `key_of`), the member holds and
  `plan_gate.stamp_since` key a deployment (`identity.store_key`, `<store>|<deployment key>`); a record set by route still matches.
- C10 done, per store: outcomes (rig `model-outcomes` writes the store key for a call its address proves, the route otherwise; the planner sums the
  store-key cell and the legacy route cell, sign on the sum); latency (`model-reliability` groups by route and address and files the row under the
  store key; the planner reads the store key first, then the legacy spellings); cache share (`model-usage-json` via `cache_share.summarise(key_of=)`
  adds `key`; `row_of` reads the store key first). All three are rebuilt from the spend log each run, so no history is lost; the legacy reads are
  dropped once a run of each writer has passed (a later step).
- Ratchets: core `tests/spend-row-identity.py` (deleted free rules, a per-file count of free-flag readers, the free-literal allowance shrinks),
  `tests/store-keys-identity.py` (no planner reader looks a store up by the legacy route alone).
- Not done: R4/R5 (the panel's `models.settled_free`, `allmodels.cost_of`, `modelident`), and dropping the legacy reads (step 4 of C10).

## Batch 2026-11-10, part three (core 02e60b8, installed 98b1b847)

- C11 done. Core 02e60b8: `owns_bare_prefix` is gone from the registry entry, from `identity.Registry` (only `host_owner` is read) and from
  the provider_map, bench-key-migrate and test texts. `GENERIC_PREFIX` was already gone (part one).
- Rig: the panel's `GENERIC_PREFIX = "openai"` (panel/models.py, used by `lanes_by_model` and `allmodels._names_of`) is gone. The generic
  words are `carried_registry.generic_words(registry)`, the core identity's own rule (`endpoint.generic_prefixes`, and a word two entries
  carry). tests/test_carried_registry.py holds it equal to `identity.Registry.generic` on the shipped registry. The provider-names ratchet
  covers panel/models.py, allmodels.py and carried_registry.py, and provider_map/identity may now name no provider at all.
  tests/test_identity_cutover_c11_2026_11_10.py runs the pinned core's identity scripts. The golden fixture and docs/providers-registry.json
  follow (`host_owner`).
- identity-shadow --days 3 on 104, before (core b0f61d0) and after (core 02e60b8): every section equal. Provider differences: config 7,
  router 13, spend 135 in 23 kinds, store keys 59. price_class: 0 in 8 readers over 2669/162 rows. last-chance: 0 of 13. Panel chips:
  2467 / 2668 / 185 merged. Only the 3-day spend window moved (one row endpoint -> named, 10 more calls on one existing kind), and the
  registry hash changed (the registry file changed, intended). 0 unintended differences.
- R4/R5 NOT done, and why: `modelident` cannot become "a thin call" from the panel host. The core identity (`lib/identity.py`) imports
  `rating_match`, which imports `gateway_store`, and the panel host carries no gateway module (design R2: a checked copy needs both,
  or rating_match's pure name functions split out first). The catalogue rows carry no identity stamp the panel could read instead. The
  next step is in core: model-catalog stamps `identity.model_key` (`product`, `line`, `family`) on each catalogue row. Then the panel's
  merge key and chips read the stamp (one chip per product, the 185 merges accepted), and modelident.py and its suffix-copy test are
  deleted. `models.settled_free` / `allmodels.cost_of` read the stamped `price_class` the same way.

Status 2026-11-10: C6, C8c and C7/C10 are done (core 5593a65, identity-shadow of that day: price class 0 differences, last-chance 0). Left: R4/R5 (rig panel readers, modelident a thin call) and C11 (GENERIC_PREFIX and owns_bare_prefix literals in core/lib/identity.py, provider_map.py, providers-registry.json). The task stays proposed until those are done.

## Batch 2026-11-10, part four: R4/R5 done (core b112cb8, installed 457933a7) - the task is complete

- Core: `litellm/catalogue_stamp.py` writes two keys beside every row of `model-catalog.json`: `identity` (`product`, `line`, `family` from `identity.model_key`,
  and `name`, `rating_match.display_name`) and `price_class` (`class`, `source` from `modelplan.quota.row_class`, which is `identity.price_class` with the learned
  kinds and the owner's free accounts read). `model-catalog` stamps what it writes; `provider-discover` stamps in `carry_over` (all three of its writes). Test
  `tests/catalogue-stamp.py`; CHANGELOG "the catalogue says who each row is and what it costs".
- What `modelident` computed, and where it went: the merge key `k` -> the stamped `identity.family` (the same weights at any provider, a precision tail off by the
  registry's `model_words`); the canonical name (most common normalized id) -> the stamped `identity.name`, most common among the rows; `keyed`/`key`/`kind`/`as`
  (which published rating a row answers to, read off `matched_by`) -> `allmodels.ident_of` / `index_key`: a rating fact, not an identity, so it stays a parser of the
  row's own field; `variant_stems` and the copied `QUANT_VARIANT_SUFFIXES` -> gone (the registry's tail words are the core's). The panel's price rule (`settled_free`
  with kinds, free accounts, flat billing, `is_metered`) -> `models.settled_free(row)` reads the stamped class. `modelident.py`, its suffix-copy test and the
  `kinds`/`free_account`/`flat` arguments of `provider_models` and `price_split` are deleted. A row with no stamp (written before the stamp) is its own model, by
  its id, and unknown-priced; the catalogue was stamped in place once after the ship (`provider-discover --carry`, no network).
- identity-shadow --days 3 on 104, before (core 02e60b8) and after (core b112cb8, installed 457933a7): sections 1 (provider), 2 (price class), 3 (last-chance) and 6
  (registry hash) identical; section 4 (panel chips) identical (2467 / 2668 / 185); section 5 moved only with the 3-day spend window (424 -> 421 rows, 135 -> 133
  differences, the same kinds). 0 unintended differences.
- The panel, before and after, on the live mirror (`/api/dash/models`, `/api/dash/providers` on CT 109): card splits identical for 51 of 54 providers; three moved
  by the one rule: opencode-go-style `-free` marker rows and `:free`-tagged rows with no stated price are now free (opencode 0 -> 3 free, cline_pass 0 -> 10,
  opencode_zen 11 -> 27; the old panel read them paid or unknown, the planner read them free). Models table: 1062 -> 1195 models (the old key merged snapshots and
  sizes the core keeps apart: the accepted chip merges), 2669 rows both times; 806 of 1062 names carry identical rating, context, tool verdict and chips; the rest
  differ in a chip's cost class (`u` -> `p` / `f`: the core knows the account is metered, or the row tagged free) or in a held state that moved with the clock.
- Left (not in the acceptance): dropping the legacy route reads of the three stores (C10 step 4), once a run of each writer has passed: its own task,
  `free-llm-2026-11-10-drop-the-legacy-route-reads-of-the-three-stores`.
