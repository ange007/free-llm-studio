# One identity layer for providers, models and price classes (design v2, 2026-10-21)

Owner, 2026-10-20: «Сподіваюсь це виправлення буде правильне, глобальне та універсальне? Щоб в нас вірно працювало завжди ідентифікація провайдерів і моделей, і щоб це було централізовано а не з декількох місць».

Status: design v2, revised after an independent review ("build after changes"). Not built yet.

## Changes since review

1. **`price_class` order.**
   - The order is: tier marker, then included / `_prepaid` / flat billing, then free tier, then stated zero.
   - "Stated" means a catalogue price or a cost field the planner wrote, never a spend row's spend (`lane_policy.py:149-152`).
   - The writer stops writing zero costs for `_prepaid` rows (`writer.py:427-433`).
2. **`Who.by` separates `host` and `host_owner`.** A price class reached through either, or through None, is `unknown`, which counts as priced. The money guard treats a host match as all the entries that share the host (fail-closed).
3. **One `provider_of` per kind of subject; no guessing.**
   - The prefix rule applies only to the head of a written route (`litellm_params.model`).
   - For catalogue rows and store keys, the explicit provider field decides alone.
   - A generic word in a spend row's provider field never counts as explicit.
4. **`model_key`.**
   - `product` is the exact upstream id: lower-cased, without the route prefix, with the vendor dir, every `:tag` and the tier kept. It does not use `canon`.
   - A new `line` field strips the snapshot.
   - `family` is rating_match's weights key.
   - All three are dashed strings; `flat()` is used for index matching only.
5. **`model_words` keeps six roles apart, moved verbatim.** They are not unioned, and the planner goldens must not change.
6. **Route-keyed stores get a per-store migration.** Readers try the new key, then the legacy one. Each reader ships with its writer in one install. Legacy rows age out and are never re-keyed by guess.
7. **The panel's registry is the gateway's merged registry.**
   - `merge_registry` moves into `identity.py`.
   - The gateway publishes the merged file with a hash.
   - The carry step and review-server read only that file, with a hash parity check.
   - The byte-equal copy of `identity.py` (the `shared-copies.json` mechanism) stays.
8. **Writer stamps are dropped.** The functions are pure, and the deployment carries their inputs.
9. **A free-tier rule is added** (`preview.py:196-199`, and `tier_covers` in `measured_rating.listed_free` :202).
10. **Missed places added:**
    - core: `quota_gate.learn_429` :859 and `pool_of` :468, `modelplan/local.py:57`, `measured_rating.route_key` :124;
    - panel: `allmodels.use_of` :182-185, `allmodels` :304/:307, `models._pick` / `_index` :124-135, the kinds fallback :183, and `settled_free(flat)` :171.
11. **The shadow (C2) also compares** price class, last-chance membership and panel chip counts. It also reports dollars of spend attributed to None, host or host_owner, and checks the registry hash. Planned size: about 450-500 lines.
12. **New constraint:** endpoint normalisation drops only the scheme's default port. `127.0.0.1:1234`, `:8080` and `:11434` are three different local providers.

## Why

In two days the same class of bug appeared in several places, and each was patched separately:

1. **Bench and probe verdicts were filed under the wrong provider.** 27 of 31 `openai/<model>` deployments were filed under opencode-go, because `openai/` is a generic prefix that 20+ providers route through. Fixed in core 6b049bb by `store_basket_of_params`.
2. **Serving headers missed host spellings.** A port, capitals or an `api.` sub-domain were not matched. Strict-xfail tests are in `tests/test_serving_headers_one_place.py`.
3. **The planner's last-chance write guard flagged a Hetzner deployment.** The deployment is `openai/Qwen/Qwen3.8-27B` at Hetzner's base, and ModelScope, a last-chance provider, serves the same id. The cause is D7.
4. **The panel keeps its own copy of the core's quantization-suffix list** (`rigcore/panel/modelident.py`).
5. **OpenCode Go's `minimax-m3.1-flash` and `minimax-m3.1-flash-free` were merged.** They are different products: the first is included, the second is free.

## A. Inventory: who decides what today

### (a) Which provider, account or basket

Paths are in core `litellm/` unless marked "rig".

| # | Place | Rule | Main callers |
|---|---|---|---|
| 1 | `provider_map.View.at` :259 | exact `by_base` (case kept, trailing `/` stripped), then the longest base prefix, then the host (lower-cased, port kept). A shared host goes to `owns_bare_prefix`. `by_base` drops a base two entries share. | `entry_serving`, `entry_of`, `store_basket_of_params`, `is_local` |
| 2 | `entry_of` :305 | the name, then `View.at`, then the first word; `bare=True` sends generic `openai/` to the bare owner | ~40 |
| 3 | `entry_of_params` / `basket_of_params` :325/:342 | `View.at` (or `by_base` only when `exact`), then `entry_of(model, bare)` | quota_gate :426/:501/:874/:891/:947, key_health :201, limits :201, model-watch :164, provider-state :207, rig dispatcher/laneread.py:88 (`bare=True`) |
| 4 | `deployment_basket` :347 | exact `by_base`, else the non-generic head as written, else `''` | write.py :183, limits.basket_of_entry :393, model-usage-json :250, model-daily-cap :1088, policy-drift :92 |
| 5 | `store_basket_of_params` :363 | `View.at` (host fallback); a generic prefix with an unknown base gives None; no base gives the bare owner | tool_probe :352, model-context-bench :226 |
| 6 | `store_basket_of` :357 | `entry_of(word, bare)` | chain-audit :114 (`bare=True`), model-watch :210 |
| 7 | `names_of_params` :453 | exact `by_base`, plus the spellings of a non-generic head | limits.baskets_of_entry :378, which feeds last_chance.violations / scrub (marked.py:170, write.py:576); last-chance-scrub; limits :174/:288; write.py :365/:415; writer.py :78 |
| 8 | `names_of` / `account_names` / `same_account` :427/:438/:465 | entry, then its set of names | lane_policy (8 places), evidence, preview, quota.py, quota_gate.quota_row |
| 9 | `is_generic` :380, `GENERIC_PREFIX="openai"` :41 | the literal `"openai"`, plus any word two entries share | everywhere |
| 10 | `quota_gate.deployment_pool` :476, `provider_of` :866 | `basket_of_params`, else the model head (so `"openai"`) | filter, holds, events |
| 11 | model-usage-json `service_of` :338 | `basket_of(api_base)`, else `basket_of(provider, bare=True)` | per-service figures |
| 12 | `last_chance.names_of` :107 | `account_names` plus registry pairs | write guard, scrub, lead lane |
| 13 | route-string keys: `evidence.latency_record` :170, `cache_held_class` :195, `limits.route_key` :38 | `route_prefix + id`, so every provider behind `openai/` shares one key | latency, cache share, model-outcomes |
| 14 | rig panel: `allmodels._names_of` :287, `models.lanes_by_model` :97 (a copy of `GENERIC_PREFIX`, exact base), `allowance.accounts_of` :66, `now.fallbacks` :170 (`split("/")[0]`) | four rules of its own | /providers, fallbacks |
| 15 | rig host-scripts/model-outcomes :625/:655 | `served.split("/")[0]` | outcomes per provider |
| 16 | `quota_gate.pool_of` :468 | strips the head when it is generic or names the provider; the upstream half of a pool key | deployment_pool, holds |
| 17 | `modelplan/local.py:57` `local_entry_of_deployment` | `entry_of_params`, non-exact, so the host fallback applies | local endpoints |
| 18 | `measured_rating.route_key` :124 | `provider|id` from the catalogue row's provider (an explicit field; correct, listed for completeness) | :190/:381/:721/:751 |
| 19 | rig panel `allmodels.use_of` :182-185, :304/:307; `models._pick` / `_index` :124-135 | drop the first path segment, then fall back to the last segment (`_tail`) | usage, held, health and placed rows |
| 20 | rig `litellm-usage-push` :116, `review-server` :1677 | the panel reads the shipped `providers-registry.json`, never the host overlay (`provider_map.read_registry` :99-117); review-server falls back to `docs/providers-registry.json` | the whole panel |

### Disagreements found in the code

- **D1. A hand-written deployment at `https://opencode.ai/zen/go/v1` with model `openai/x`.**
  - #5 (bench store) says opencode-go.
  - #7 (last-chance guard, paused-basket filter) gives an empty set.
  - #4 gives `''`.

  So the money guard sees no provider, while the bench files the row under opencode-go.
- **D2. Cloudflare.** The config holds `api_base: os.environ/CLOUDFLARE_API_BASE`, while the router and the spend log carry the resolved `https://api.cloudflare.com/client/v4/accounts/<id>/ai/v1`.
  - The exact readers (#4, #7) give `''`.
  - The `View.at` readers (#3, #11) give cloudflare.
- **D3. A spend row with provider `openai` and no known base.**
  - #11 gives opencode-go.
  - model-daily-cap gives `''`.
  - #10 gives `"openai"`.
  - #15 and `now.fallbacks` give `"openai"`, so 20+ providers count as one.
- **D4. One probe verdict filed three ways.** model-watch:210 files it under `openai|m`, tool_probe under `hetzner|m`, and chain-audit:114 reads opencode-go's cap for every `openai/` link.
- **D5. Host spellings.** `https://OpenCode.ai:443/x` and `opencode.ai:443` give None: the port is kept, and `by_base` is case-sensitive.
- **D6. One model at two providers.** Hetzner and ModelScope both serve `Qwen/Qwen3.8-27B` behind `openai/`, and they share one latency row, one cache-share row and one outcomes key (#13).
- **D7. The planner's own route-keyed identity (traced live, 2026-10-20).** This is the real cause of the last-chance write refusal over Hetzner: the guard is right, and the planner writes the wrong deployment.
  1. `preview.py:301` puts the spent accounts' rows into `_state.SPENT_ROWS`. ModelScope's `Qwen/Qwen3.8-27B` is among them, as a spent strong_last row.
  2. `ordering._read_live_lanes` (:340-358) reads the live chain keyed only by `litellm_params.model`, so Hetzner's `code-fb2` becomes `openai/Qwen/Qwen3.8-27B` with no endpoint. `previous_position` (:328, with its own inline route string at :336), `live_members` (:361) and `live_since` (:369) do the same.
  3. `stability.hold_members` (:346) builds its pool as `{_route_of(m): m for m in lane_pool(..., models + SPENT_ROWS)}`. `_route_of` (ordering:791) is `route_prefix(provider) + id`, so Hetzner and ModelScope collide on one key, and the later row wins: ModelScope, which is spent.
  4. The same pattern appears in `stability.urgent_order` (:378), `marked.hold_marked` (the pool dict at :85), the `marked` candidates (:283/:294) and its exempt sets (:138/:306). `plan_gate.stamp_since` (:56) and `lane_of` (:46) also key on `(lane, model)` only.
  5. `plan_gate.hold_members` (:80-140) then keeps "the live member" by that route, and `writer.py:405-417` writes it from `item["provider"]`, which is ModelScope, with ModelScope's base and key. The guard in `write.py:570-600` correctly refuses.

  The right key already exists: `limits.deployment_key` (:409) and `writer.leading_deployments` use `(model, api_base)`.
- **D8. A provider added by the host overlay** (`providers-registry.local.json`) exists for the gateway but not for the panel (#20). Every panel reading of it is "unknown provider".
- **D9. A shared host, off a path boundary.** `https://opencode.ai/zen/v1beta` (Zen, metered) does not match `https://opencode.ai/zen/v1` on a path boundary. It falls to the host and then to the host owner, Go (flat), and would read as "included".
- **D10. A v1 design defect.** v1's prefix rule applied to catalogue ids. An OpenRouter row `xai/grok-x` would have been filed under the direct, priced `xai` account, because `xai/`, `deepseek/` and `mistral/` are registry prefixes.

### (b) Which model

| Place | Rule | Disagrees |
|---|---|---|
| lib/rating_match.canon :64 | drops the vendor dir, the tags `:free :latest :cloud :batch :beta :extended :thinking :online :floor :nitro :exacto` (:76) and `-instruct/-it/-chat/-latest/-hf`; keeps `-free` | the dropped tags differ in price, so `canon` is no product key |
| rating_match.QUANT :55 | precision words plus free, cloud, batch, instruct, thinking-off | used by lane_served.family :46, which strips `-free` |
| rating_match.flat :88, scoring._flat_name, lane_served.family | letters and digits only | `x-2.5` and `x-25` are equal |
| rating_match.SNAPSHOT :58 | includes `preview` | `_NOISE_TAIL` treats `preview` as noise |
| settings `_NOISE_TAIL` :232, `_FLAT_QUANT` :238, `QUANT_VARIANT_SUFFIXES` :243 | three more word lists, roles explained at :239-242 | mxfp4, w4a16 and q4km are variants for quantization_variants but not noise for id_stem / near_index_key |
| rig panel/modelident.py:20 | a copy of `QUANT_VARIANT_SUFFIXES`, plus its own `_FREE_TAIL` and `_DATE` | `normalized()` strips `-free`, which merges the included model with its free twin |
| limits.route_key :38, tool_probe.deployment_for :385 | strip `:free` only | keep `-free` |
| quota_state.kind_of :575, panel models._tail :120 | fall back to the last path segment | — |

### (c) Price class

| Place | Rule |
|---|---|
| `last_chance.row_is_free` :143 | `free and not _prepaid`, or the id ends in `:free` |
| `last_chance.entry_is_free` :156 | `:free`, or a USD-budget account, or zero cost both ways |
| `modelplan/quota.settled_free` :227 / `free_class` :243 | stated price, then the learned kind, then a free account or local; `free_class` has no `:free` fallback |
| `measured_rating.listed_free` :196 / `included_of` :154 / `purse_account` :149 | marker, free tier or price pair; "included" means the class is subscription |
| `quota_gate.provider_of` :885 / `marker_free` :887 | `:free`, or the last segment is `free`; `marker_free` is a separate check |
| `preview.py:267` | `free_marked` for a whole window; `free` or `:free` for a free_only window |
| rig `models.settled_free` :164, `is_metered` :155, `allmodels.cost_of` :211 | copies of the core rules, plus included-as-prepaid, plus flat |
| preview.py:196-204 | sets `_free_tier` (free above a stated price); sets an included row to `free=True, _prepaid=True` |
| writer.py:427-433 | writes zero costs for any `item.free`, including `_prepaid` rows, so stated-zero fires before included |
| quota_gate.learn_429 :859 | a seventh rule: `:free` or a last segment of `free` |
| lane_policy.is_usd_budget :149-152 | 3,582 calls with spend 0 on a priced budget account: spend is never evidence of price |
| rig models.settled_free :171 (flat first), :183 (kinds tail fallback) | flat comes before the marker, so Go's `-free` shows as prepaid |

OpenRouter's `:free` is hard-coded in seven places; its registry entry has no `free_marker`.

## B. Design

### Module

`core/lib/identity.py`: about 450 lines, stdlib only, pure functions, no I/O, `merge_registry` included.
- It sits beside rating_match, outside modelplan, so the 800-line limit does not apply.
- `provider_map` keeps file reading and caching: `read_registry` becomes `identity.merge_registry(shipped, overlay)`, and `load()` holds an `identity.Registry`.
- The panel imports the same file as a byte-equal copy, deployed through `rig-core/shared-copies.json` and held equal by `test_core_copy_parity.py`. This is how `filestore.py` is shared today.

### API: one function per kind of subject

```python
reg = Registry(merged)               # the merged registry (shipped + overlay)
reg.entry(name) -> Entry|None        # exact basket / id / alias
reg.endpoint(url) -> Who             # by: endpoint | env_template | host | host_owner | None
of_params(reg, params) -> Who        # a written deployment's litellm_params, or a router deployment
of_spend(reg, row, deployments=None) -> Who
of_row(reg, row) -> Who              # a catalogue or measured row: row["provider"] alone
of_key(reg, key) -> Who              # a "basket|model" store key: the basket alone
of_route(reg, route, deployments, lane=None) -> Who
Who(entry, by, candidates)           # sure = by in {endpoint, env_template, prefix, named, config}
account_of(who), names_of(who), store_name(who), same(a, b)
model_key(upstream_id, who=None) -> Key(product, line, family)
price_class(subject, who, row=None, kinds=None, free_accounts=(), tier_open=None) -> (cls, source)
merge_registry(shipped, local), registry_hash(data)
```

### Rules per subject

- **`of_params`:**
  1. the endpoint of `api_base`;
  2. the head of `params["model"]` when it is not generic;
  3. otherwise None. There is no bare owner.
- **`of_spend`:**
  1. the endpoint of `api_base`, with the request suffix stripped;
  2. `custom_llm_provider` / `provider`, only when it is non-generic and an entry's name (`openai` is never explicit);
  3. a `model_id` join to the deployments, then `of_params`;
  4. otherwise None.
- **`of_row`, `of_key`:** the explicit field alone. No prefix is read from the id and no endpoint is used. An OpenRouter row `xai/grok-x` is OpenRouter's.
- **`of_route`**, only for strings that are written routes:
  1. a non-generic head;
  2. for a generic head, the deployments carrying exactly that route, the lane and its `-fbN` links first. One provider among them gives `config`;
  3. otherwise None.
- **Endpoint matching, in order:**
  1. the exact normalised base;
  2. a base on a path boundary: equal, or the url starts with `base + "/"`;
  3. an `env_derived` template (`{VAR}` matches `[^/]+`);
  4. a host only one entry has: `host`;
  5. the entry flagged `host_owner` for a shared host: `host_owner`, with `candidates` set to every entry on that host;
  6. otherwise None.
- **Normalisation:**
  - lower-case the scheme and the host;
  - drop the port only when it is the scheme's default (443 for https, 80 for http);
  - strip a trailing `/` and the request suffix;
  - a sub-domain matches only when an entry's `hosts` lists it.

### `price_class`, first match wins

0. `who` is not sure (by `host`, `host_owner` or None): **unknown**, which policy treats as priced.
1. The id ends with the entry's tier marker (`adapter.catalog.free_marker`; OpenRouter gets `":free"` as data): **free** (`marker`).
2. The row is included, `_included` or `_prepaid`, or the account bills flat or by subscription (`class: subscription`, flat billing): **included**.
3. The registry free tier covers the id and the account has answered (`tier_open`, from provider-state): **free** (`free_tier`), even above a stated price.
4. A stated zero, or a USD-budget account: **free** (`price` / `budget`). Stated zero means the catalogue price pair (0, 0), the catalogue's `free: true` from price, or a planner-written cost pair on a row that is not `_prepaid`. Spend-log spend is never read here.
5. A stated price above zero: **priced**.
6. The learned kind (quota_state kinds, by the key and the exact product): **free** or **priced**.
7. A free, non-metered account, or a local one: **free**.
8. Otherwise: **unknown**.

On a flat or subscription account, only rules 1 and 3 make a row free. So Go's `-free` model is free, and every other Go model is included.

**Writer:** `writer.py:427` writes zero costs only for class free from a source other than `budget`. An included row gets no cost fields at all, neither zero nor a price.

**Stamps: dropped.** The functions are pure, and the deployment carries their inputs (`api_base`, `model`, cost fields). A stamp would go stale on a registry or overlay change. The shadow proves that the writer and the readers agree.

### `model_key`, all dashed strings, nothing flattened

- **`product`:** the exact upstream id, lower-cased, with only the route prefix the Who's entry writes removed. The vendor dir, every `:tag` and the tier stay. Example: `openai/Qwen/Qwen3.8-27B` at Hetzner gives `qwen/qwen3.8-27b`.
- **`line`:** the product with a trailing snapshot removed (rating_match `SNAPSHOT` / `to_mmdd`). The tier stays.
- **`family`:** rating_match's weights key, `canon(product)` with the `weights_tail` stripped. The tier, tags and vendor dir go.
- **`flat()`** is used only for matching index keys (rating_match.Matcher, scoring). It is never an identity key, because `x-2.5` and `x-25` flatten to the same string.
- **Uses:**
  - `product`: chips, money windows, holds, price, store keys;
  - `line`: history across snapshots;
  - `family`: joins across providers (served-by, the panel's model row).

### `model_words`: roles apart, moved verbatim, not unioned

| Role | Today | Space | Read by |
|---|---|---|---|
| `weights_tail` | rating_match.QUANT :55 | dashed | family, lane_served |
| `serving_tags` | canon :76 | dashed | family |
| `snapshot` | rating_match.SNAPSHOT :58 | dashed | line, Matcher |
| `dash_noise` | settings._NOISE_TAIL :232 (`preview` is noise here) | dashed | scoring.id_stem |
| `flat_stem` | settings._FLAT_QUANT :238 | flat | scoring.key_stem |
| `rating_variant` | QUANT_VARIANT_SUFFIXES :243 (wider on purpose, :239-242) | flat | quantization_variants, panel variant_stems |

`it` and `chat` stay in the dashed lists only, because in flat space they eat name tails. Acceptance: the planner goldens stay byte-equal.

### Registry data (no names in code)

- **`endpoint`:** `default_ports`, `request_suffixes`, and `generic_prefixes ["openai"]`, which replaces the `GENERIC_PREFIX` literal.
- **`host_owner: true`** replaces `owns_bare_prefix`. Both are read until C11.
- **OpenRouter** gets `adapter.catalog.free_marker: ":free"`.
- **`model_words`:** as in the table above.

### The registry the panel reads

1. The gateway publishes `/etc/litellm/providers-registry.merged.json`: the merged registry plus `_hash`, the sha256 of its canonical JSON.
2. `provider_map.publish()` writes it. It is called by `provider-apply` and `litellm-reload` (the two writers of the registry and the overlay) and by the install.
3. `litellm-usage-push:116` carries the merged file.
4. `review-server:1677` reads only that file, with no docs fallback. A missing file shows on the panel as "registry not carried".
5. The panel checks `_hash` on read. The shadow compares the gateway's live `registry_hash(load())` with the carried one.

### Old functions

| Old | New |
|---|---|
| `View.at`, `entry_serving` | `reg.endpoint` |
| `entry_of_params`, `basket_of_params`, `store_basket_of_params`, `deployment_basket` | `of_params` / `of_spend`, with the same return shapes |
| `names_of_params` | `names_of(of_params(...))`; for `host` / `host_owner`, the union over `candidates` (fail-closed) |
| `store_basket_of`, `entry_of(bare)`, `limits.baskets_of_entry` / `basket_of_entry` | deleted |
| row_is_free, entry_is_free, free_class, settled_free, listed_free, included_of, quota_gate :885/:859, preview :196-204/:267, panel settled_free / cost_of | `price_class` |
| lane_served.family, id_stem, key_stem, modelident.normalized / identity | `model_key` + `model_words` |
| string readers: model-watch:210, chain-audit:114, model-usage-json:338, model-daily-cap:1088, quota_gate :468/:476/:874, local.py:57, laneread.py:88, now.fallbacks:170, model-outcomes:625/655, allmodels.use_of / :304 / :307, models._pick / _index | the `of_*` function for their subject |
| D7 route keys: ordering :328-369/:791, stability :346/:378, marked :85/:138/:283/:294/:306, plan_gate :46/:56/:80-140 | `(store_name(who), product)` |

## Migration (one change per commit)

### Core

- **C1:** `lib/identity.py`, the registry data, and `tests/identity-corpus.py`. No callers.
- **C2:** `litellm/identity-shadow`, read-only, about 450-500 lines. It reads the live config, the router's `/model/info`, the catalogue, 7 days of spend log, and the bench, probe, outcomes, latency and cache stores. It prints:
  1. the provider each old function gives next to the new one;
  2. `price_class` against each of the ten old free rules;
  3. last-chance membership, old (`violations`) against new;
  4. panel chip counts per provider, the old modelident `k` against the new `product`;
  5. 7-day spend in dollars per `Who.by`, including None, `host` and `host_owner`;
  6. the registry hash, gateway against carried.

  Run it on 104 for 2-3 days.
- **C3:** `merge_registry` moves into identity, plus `publish()` with `_hash`.
- **C4:** `View` delegates to `reg.endpoint`; the normalisation drops default ports only.
- **C5a-e:** the wrappers, one per commit: store_basket_of_params, basket_of_params, deployment_basket, names_of_params, then the deletion of `bare`. Each waits for a shadow run with only the intended diffs. names_of_params goes last.
- **C6:** the string readers, one commit per file, #16-17 included.
- **C7:** the D7 route-keyed pools. Each commit must be net-negative in ordering (at 794 lines) and marked.
- **C8a:** the writer's zero-cost rule, alone, because it changes spend. It goes after the money readers filter by class (see Risks).
- **C8b:** the planner's price rules.
- **C8c:** the gateway's: last_chance.entry_is_free, quota_gate :885/:859, marker_free.
- **C9a:** `model_words` moves verbatim; the goldens stay unchanged.
- **C9b:** `model_key` in lane_served, tool_probe.deployment_for and limits.route_key.
- **C10:** the route-keyed stores, per the table below.
- **C11:** remove the `GENERIC_PREFIX` and `owns_bare_prefix` literals, and shrink REMAINING in test_provider_names_are_not_in_code.py.

Line limits: evidence.py is at 799, chain.py and ordering.py at 794, against 800. identity is imported from outside the package, the way provider_map is, so test_modelplan_layers.py is not affected.

### Stores keyed by route (C10, each with its R step)

| Store | Writer | Readers | New key |
|---|---|---|---|
| outcomes / `EVIDENCE` (lane_routes) | rig model-outcomes :625/:655 | outcome_rank :139/:178, eligibility :243, report :47 (all via limits.route_key) | `basket|product` |
| latency `_latency.deployments` | model-reliability | evidence.latency_record :178 | same |
| cache share | model-usage-json | evidence.cache_held_class :201 | same |
| model-watch probe rows | model-watch :210 | evidence :360/:488/:538 | `basket|model` (bench-key-migrate, only where the endpoint proves the provider) |
| measured store | measured_rating :124 | the same file | unchanged (explicit provider field) |

The steps for each store:
1. The readers try the new key, then the legacy one.
2. The writer emits the new key. Steps 1 and 2 go out in one install: the core pin and the rig deploy together.
3. Legacy rows age out over the store's own window.
4. The legacy read is dropped.

An ambiguous or absent route gives None and is not recorded. Legacy rows are never re-keyed by guess.

### Rig

- **R1:** pin the core after each core step the rig depends on.
- **R2:** the shared-copies entry for identity.py, with a parity test. As built in C1 (core 861acf7), identity.py imports `rating_match` (for `canon` and `unsnap`), and rating_match imports `gateway_store` at load. So the panel copy needs both, or the pure name functions of rating_match move to a module without I/O first.
- **R3:** carry the merged registry (usage-push :116, review-server :1677), plus a test that nothing reads another registry file.
- **R4:** modelident becomes a thin call; delete the suffix-copy test.
- **R5:** the panel readers: models.settled_free :164-190 (including :171 and :183), is_metered, GENERIC_PREFIX, lanes_by_model, _pick / _index; allmodels._names_of / use_of / :304 / :307 and chip_of (one chip per product); accounts_of; now.fallbacks.
- **R6:** the model-outcomes writer, with C10's readers.
- **R7:** laneread.py:88.
- **R8:** split the serving-header xfails (port and capitals pass; a sub-domain needs a listing). Add test_identity_one_place.py: no `split("/")[0]` on a route or model, and no word lists or `GENERIC_PREFIX` literals outside identity.

## Test corpus

Built from the real merged registry, config, catalogue and spend-row shapes. Every reader must give the same answer for each row.

**Provider:**
- `openai/Qwen/Qwen3.8-27B` at Hetzner's base and at ModelScope's base: two providers, one family. The D7 pools keep both.
- `openai/x` with an unknown base: None. With no base: the config join.
- An OpenRouter catalogue row `xai/grok-x` is openrouter's. The store key `openrouter|deepseek/x` is openrouter's.
- A spend row with provider `openai`: not explicit.
- Cloudflare written as `os.environ/...` and as the resolved `/accounts/<id>/ai/v1/chat/completions`.
- Host spellings: capitals, `:443`, a trailing `/`, `/chat/completions`, an unlisted `api.` sub-domain, a look-alike domain.
- `127.0.0.1:1234`, `:8080` and `:11434`: three entries.
- Two plans on one host: `zen/v1`, `inference/go/openai/v1`, `zen/go/v1`. `zen/v1beta` gives `host_owner`, with price unknown.
- An overlay-only provider is seen by the panel, and the hashes are equal.

**Price:**
- At Go, `minimax-m3.1-flash` is included and its `-free` twin is free.
- A Zen row is priced.
- An included row with `free=True, _prepaid=True` is included.
- A budget account's row with spend 0 is free (budget). A priced account with spend 0 is priced.
- A free-tier row above a stated price is free while the tier is open, and priced when it is closed.

**Model:**
- `x:online` vs `x`: two products, one family. `vendor/x` vs `x` at one provider: two products.
- `x-2.5` vs `x-25`: two families. `x-20261001` and `x`: one line.
- `x`, `x-fp8`, `x-nvfp4`, `x-mxfp4`: one family. `x-8b` and `x-70b`: two.
- `openrouter-free` is openrouter's; `nim` and `nvidia_nim` are one account.

## Risks and rollout

- **C8a: included deployments lose their zero costs.** LiteLLM may then price a known id, and the spend of subscription calls rises. model-daily-cap, max_budget, the model-watch caps and the quota-watch money cap all read spend. Switch those readers to filter by `price_class` first, have the shadow report dollars per class, then flip the writer for one day under watch.
- **Unknown counts as priced.** Rows reached through `host`, `host_owner` or None can leave lanes through the paid switch. The shadow lists every one; fix them with registry data (an exact base, or `hosts`) before C8.
- **The fail-closed money guard can refuse writes.** Gate C5d on shadow item 3 being empty, and run `model-plan --dry-run` before and after.
- **Gateway gates.** Holds keyed by provider change. Deploy at a quiet hour, restart once, and check against `call_meter.snapshot`.
- **The lane_served keys change** when `family` moves to dashed. Consumers compare keys within one snapshot; the shadow checks that no family key is persisted elsewhere.
- **Stores.** The dual read and the single install avoid an evidence gap, and legacy rows age out.
- **A missing merged registry** is shown as missing on the panel, on purpose, not as stale data.
- **Rollback.** Each step is one commit, the wrappers keep their signatures, and the stores read both keys.
