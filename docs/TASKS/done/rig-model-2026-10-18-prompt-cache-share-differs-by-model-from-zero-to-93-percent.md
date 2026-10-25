---
id: rig-model-2026-10-18-prompt-cache-share-differs-by-model-from-zero-to-93-percent
project: free-llm
source: owner-analysis
severity: minor
evidence:
  - "LiteLLM_SpendLogs on 104, 7 days to 2026-10-18, successful agent-lane calls (code, strong, review, reasoning) with prompt_tokens > 20000,
    cached_tokens from metadata.usage_object.prompt_tokens_details, grouped by served model. The same model class caches very differently:
    nvidia_nim/nemotron-3-super 7,259 calls / 317.9M tokens 89% cached (5% of calls zero); openrouter nemotron-3-super:free 2,671 / 138.3M 93%
    (2%); nvidia_nim/step-5-preview 2,818 / 128.6M 59% (43% zero); nvidia_nim/nemotron-3-ultra 2,898 / 108.2M 43% (50% zero) against the same
    model on openrouter :free 2,667 / 101.9M 67% (11% zero); openrouter/openrouter/free 764 / 37.5M 24% (73% zero); nvidia_nim/glm-5.3 805 /
    28.8M 25% (76% zero); glm-5.3-flash 719 / 29.6M 54%; openrouter cohere/north-mini-code:free 387 / 13.3M 0% (100% zero)."
  - "The six low models carry 346M of about 980M tokens in the table and left about 191M uncached; at nemotron-3-super's 89% they would have
    left about 38M. That is an upper bound (some of these routes may not cache at all), not a saving."
  - "Per day, nvidia_nim calls over 20k tokens: cached share 57% (10-12, 10-13) to 82% (10-14), zero-cache share of calls 18% to 40%.
    openrouter on 2026-10-18: 30% cached, 71% zero, against 59-86% on the days before."
  - "Of the nvidia_nim zero-cache calls over 20k tokens in 7 days (4,317 calls, 156M tokens): 2,740 / 88.8M where the previous call of the room
    also had none (a model that never reports cache), 898 / 34.7M right after the room's model switched, 498 / 25.3M where the previous call
    had hit (a replica miss in the middle of a room), 181 / 7.2M first call or a gap over 10 minutes."
  - "Earlier measurement (rig-model-2026-09-30-more-capacity-from-the-providers-we-already-have, outcome item 1, 2026-10-03) covered NIM,
    OpenRouter, Mistral and Gemini by provider, not by model: it found nemotron-3-super at 85% and noted gpt-oss-20b and glm-5.3 'always 0'.
    Mistral has no successful call of any lane in the last 3 days, so its prompt_cache_key fix (f793579c (archive: «gateway: Mistral deployments get prompt_cache_key = room id (cache…»)) cannot be re-measured now."
acceptance: "A reader (a script or a model-usage-json field, not a one-off query) writes, per served model over 7 days, the cached share, the zero-cache
  share and the token volume, and the panel or guard.json shows it. For each model that carries at least 5% of the agent-lane tokens and has a
  zero-cache share over 30%, the file records which of three causes it is: the provider never reports cache for that model (zero on every call),
  the rig broke the prefix (model switch, resume, a changed system or tool text), or a replica miss. One fix lands for the rig-caused share
  (for example, the ladder keeps a room on a model that holds its prefix when two candidates are within the same rating band), with the cached
  share of the affected model before and after on the same query over 3 days. No provider or model name in the rule: it reads the measured share."
generated_by: owner-analysis
proposed_on: 2026-10-18
priority: P2
estimate_h: 3
triage: "2026-10-19: on installed (e08faf09 (archive: «Merge branch 'feat/cache-by-model' into ship/cbm»), 2026-10-18 21:29; usage.json on 104 carries cache_share, written 15:33 today): reader cache_share.py, a column of the panel's usage table, a planner band tie-break. Measured on 104 (7 days, 21,428 calls): zero-cache tokens 218M = provider_no_cache 102M, rig_prefix 79M, replica_miss 37M; two models qualify, both provider_no_cache. Open: the before/after cached share of the affected model over 3 days on the same query (awaiting live proof, installed 2026-10-18 21:29) and the sticky-routing half: built 2026-10-19 as the gateway callback room_sticky (branches feat/room-sticky-routing in the core and the rig), not installed, see the last section"
---

# The prompt-cache share differs by model from 0 to 93%

The room's prompt is 33-47k tokens per call and between 7 % and 100 % of it is re-sent uncached depending on which model answered. The cache does
not change the price on a free provider, but it changes how fast a call starts and, on token-capped providers, how much of the minute's allowance the
call uses. Nothing in the rig reads the share per model, so the planner and the ladder cannot prefer a model that holds a room's prefix.

Scope: measure, show, and fix only the part the rig causes (a model switch inside a room restarts the cache: 898 calls and 34.7M tokens in 7 days on NIM alone;
the open task `rig-model-2026-10-03-a-room-talks-to-three-models` covers sticky routing and shares this evidence). The `prompt_cache_key` A/B of
2026-10-03 changed nothing on NIM and OpenRouter, so do not repeat it without a new reason.

Query used (run on 104 as `postgres`, `psql litellm`): group `LiteLLM_SpendLogs` by `model`, `sum(prompt_tokens)`, and
`sum((metadata->'usage_object'->'prompt_tokens_details'->>'cached_tokens')::numeric)`, `status = 'success'`, `prompt_tokens > 20000`,
`split_part(model_group,'-fb',1)` in the four agent lanes.

## Delivered 2026-10-18 (branch `feat/cache-by-model`, committed, not installed)

- Reader: `devtools-stacks/litellm/cache_share.py` (one query over the spend log, summarised per served model). `model-usage-json` writes it as
  `cache_share` in usage.json (additive, `docs/contract.md` section 2); the panel's usage table (Dash, Usage tab) has a "cached, 7d" column per served
  model with the zero share and the cause in its tooltip. The room lanes are the roles whose shape is `loop` (`lane_roles`), not a list of names: that
  is code, plan, review, reasoning and strong, so plan's calls are in the table where the task's query had four lanes.
- The cause of a zero-cache call is read from the room's previous call (the room is the key alias): the same model had none either = `provider_no_cache`;
  another model, no previous call, or idle over 10 minutes = `rig_prefix`; the same model hit = `replica_miss`. A model that carries >=5% of the tokens with
  >30% zero-cache calls gets the cause with the most zero-cache tokens (`never_reports` is True when it never cached once).
- Measured with the committed query on 104, 7 days, 21,428 calls, 944M tokens (tokens in M; held = cached share of the calls the rig did not break):

  | model | calls | Mtok | cached | zero calls | held | cause |
  |---|---|---|---|---|---|---|
  | nim nemotron-3-super | 6,617 | 299.6 | 89% | 5% | 91% | none needed (rig 7.4M of zero tokens, the largest rig cost) |
  | openrouter nemotron-3-super :free | 2,659 | 138.0 | 93% | 2% | 94% | none needed |
  | nim step-5-preview | 2,493 | 120.0 | 55% | 51% | 62% | provider_no_cache (27.0M streak, 12.6M rig, 7.5M miss) |
  | nim nemotron-3-ultra | 2,521 | 95.0 | 39% | 57% | 45% | provider_no_cache (27.7M streak, 13.2M rig, 8.2M miss) |
  | openrouter nemotron-3-ultra :free | 2,323 | 91.9 | 68% | 11% | 70% | none needed |
  | openrouter openrouter/free | 751 | 37.1 | 24% | 73% | 38% | below 5% of tokens (rig 13.2M, streak 8.6M) |
  | nim glm-5.3-flash | 716 | 29.5 | 55% | 54% | 65% | below 5% |
  | nim glm-5.3 | 811 | 29.0 | 25% | 77% | 31% | below 5% (streak 15.8M) |
  | nim kimi-k3 | 551 | 18.7 | 66% | 33% | 87% | below 5% (rig 4.5M of its zero tokens) |
  | openrouter north-mini-code :free | 384 | 13.2 | 0% | 100% | 0% | below 5%, `never_reports` |

  Zero-cache tokens by cause over all models: provider_no_cache 102.4M, rig_prefix 78.9M (model switch 68.6M, first call or resume 10.3M),
  replica_miss 36.7M. The two models that qualify are both the provider's: two NIM models that do not keep a cache across a room's steps (for nemotron-3-ultra the
  same weights hold 68-70% at the other provider; step-5-preview has no twin). The rig-caused 79M (8% of all tokens) is spread over every model (nemotron-3-super on NIM carries the
  most, 7.4M). Of the 4,248 model switches inside a room (calls over 20k tokens, previous call within 10 minutes) 1,532 (36%) were answered by a
  fallback link (`model_group` `<lane>-fbN`) and 2,716 (64%) by the lane group itself, i.e. the lane's own deployments answering in turn: the live `code`
  group holds a head at weight 20 and a standby at weight 1 (the standby copy that `STANDBY_WEIGHT` 0 removes on the other branch), and the head's route
  served only 384 calls of that size in 7 days. (The switch counts are from the task's four-lane query, run by hand at 20:1x; of the 2,716 group
  answers, 2,495 stayed in one lane and 221 changed lane, an escalation.)
- The fix that lands (a planner choice, so the part of the spread that is the rig's routing): the planner breaks a tie between routes of EQUAL rating by
  the route that keeps a room's prefix warm (`modelplan.evidence.cache_held_class`, a 5-class bucket of `held_share`, read from usage.json; a route with
  under 100 measured calls is the middle class; with no figure nothing is reordered). Two rules from the owner (2026-10-18, "we must not make better
  models lose their place"), which replaced the first version of this tie-break (cache first inside the whole 5-point window):
  1. Cache never outranks the rating. `ordering.head_order` sorts by the rating and only then by the cache class (it breaks the tie the class exists for: one
     model served by two providers has one rating); `ordering.banded` keeps the planner's own order inside the window and applies the class only among rows of
     EQUAL rating, so a route rated 0.5 higher keeps its place over a better-caching lower-rated one.
  2. Cache counts only where it saves something. `cache_held_class` is the middle class unless the route is token-bound (`limits.token_bound`, stamped on the
     row as `_token_bound` by `preview.build_pool`): its price or one of its limits is counted in TOKENS - a per-token price (`price_in`/`price_out`, a
     subscription's `purse_in`), `tpm` (policy `provider_tpm`/`model_tpm`/`model_limits`), a learned `tokens` limit (`plan_limits`), a free tier's `tpd`, or an
     account meter whose unit counts tokens (`neurons`; `requests`, `usd`, `percent`, `magicubes` and any unknown unit do not, `limits.UNIT_COUNTS_TOKENS`,
     held complete against the registry's units by a test). A route billed or limited per request, or free with no token limit, gets nothing from a cached
     prefix (its latency is already in the measured speed rank). A route with request AND token limits is token-bound. Nothing reads a provider or model name.
  On the live data of 104 (a read-only `model-plan --check` on a copy of the stores, the branch's cache_share written into the copy's usage.json): of 319
  planned rows 111 are token-bound (a tpm: 67; only a neurons meter: 17; only a per-token price or purse: 27) and 208 are neutral (free rows limited by rpm or a
  request band: 137; free rows with no limit information, a subscription of N requests, a per-call credit, a local runtime: 71). The measured examples above
  (NIM nemotron-3-ultra against its :free twin, step-5-preview) are request-limited free rows, so they are neutral now and nothing moves; only the
  token-bound routes keep a class (two Google rows measured at 3 and 4). The effect of the rule is therefore small until a token-limited provider shows a
  spread among equal-rated routes; the lane heads and orders of `--check` equal the installed planner's.
- Open, unverified: whether a token-limited provider counts cached tokens against its tokens-per-minute or tokens-per-day limit. If it does not, a warm prefix
  saves the limit as well as money; if it does, a cache hit saves nothing on a pure-TPM route and `token_bound` should read the price only. The same holds for
  `neurons`. Measure it by comparing a token-limited route's 429 headers (`x-ratelimit-remaining-tokens`) across a call with a warm and one with a cold prefix.
- Not delivered, by design: the room-sticky half (the rig-caused 79M). The switch is chosen by the gateway's router per request, so the only levers are
  the lane's membership and weights (branch `fix/lanes-serve-weakest-reland`: `STANDBY_WEIGHT` 1 -> 0, the head demoted when it does not serve) and a pin per
  room (`<lane>@n`, `room_pins`, bridge side). Design once that branch is installed: (1) re-measure `zero_switch` with the same reader (it should fall
  by the standby's share, about one request in 21, and by the demoted decorative heads); (2) the residual is the pin: the bridge pins a room to the lane's
  dominant served model (`lane_served`) at creation and re-pins only after 3 consecutive fallbacks, recording `model_switches`; a band tie-break by the
  room's own current model needs that served model at hand, which is `lane_served`'s figure, so it waits for that module rather than reading the spend log
  a second way. Acceptance to prove after install: `cache_share.models[].causes.zero_switch` over 3 days against the 68.6M above, and `held_share` of the
  nim nemotron-3-ultra route against 45%.
- Not proven: the effect of the tie-break on any cached share (it is not installed, and a planner pass moves a head only through `hold_head`); that
  `provider_no_cache` for the two NIM models is the provider and not the route's replica spread (the same weights hold 70% at the other provider, which
  says it is not the weights); the 7-day figure moves with the traffic mix (the first-day OpenRouter dip of 2026-10-18 is inside it).

## The sticky half, built 2026-10-19 (core branch `feat/room-sticky-routing`, rig branch `feat/room-sticky-routing`, not installed)

- The design above (a pin per room on the lane the room is served by, re-pinned after 3 falls) is built in the gateway, not the bridge: core
  `litellm/room_sticky.py`, one wrap of `Router.acompletion`; the room's key alias is the identity, so the bridge and the canvas change nothing
  and no `<lane>@n` aliases exist. Details, the baseline and the tests are in `rig-model-2026-10-03-a-room-talks-to-three-models` (section
  2026-10-19).
- The figure this task's acceptance names for the rig-caused share, `causes.zero_switch` of `cache_share`, is now read beside a direct count:
  usage.json `room_switches` (core `room_switches.py`): per lane the switches, the share of calls that followed another model, and the cache read
  after a switch against after the same model. Same window before and after the install.
