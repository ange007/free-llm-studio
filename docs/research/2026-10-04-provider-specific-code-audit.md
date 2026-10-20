# Provider- and model-specific code: audit and plan (2026-10-04)

Read-only audit of origin/main `d2753a9` (archive: «fix: a room that cannot hand its task over is not replaced every hour»). Nothing was changed except this file and the task files it lists.

Owner principle (2026-10-04): the rig must not depend on a particular provider or model. Behaviour is derived from what a provider
answers (status, body, `Retry-After`, `retryDelay`, quota metrics, measured latency). A provider quirk is allowed only as an optional
setting, in one place, documented and visible in the panel; never as `if provider == ...` in code.

Scope searched: `devtools-stacks/litellm/` (all scripts and `*.py` gates), `rig-core/rigcore/`, `oh-telegram/` (bridge.py, goal-watch.py),
`host-scripts/` (incl. review-server, rig-autodispatch), `review-panel/panel.js`. Pattern: the provider and model literals listed in the
brief plus deepseek and llama. Plain data in `providers.yaml`, the registry and the catalogue was skipped. Comments and docstrings that
only tell a story were skipped; every hit below is code that READS a name (a conditional, a dict key, a set, a prefix test).

## 1. Findings in one paragraph

The rig is mostly **already** universal in its newest gates: `lane_wait.py`, `lead_gate.py`, `lead_lane.py`, `stream_deadline.py`,
`chain_deadline.py`, `cooldown_bound.py`, `last_chance_gate.py` and `latency_plan.py` contain no provider branch except two
`ollama` prefixes (they read measured latency, `Retry-After`, and `providers.yaml`). `oh-telegram/` has no hit at all. `rigcore/`
has two real hits. The hard-coding is concentrated in three shapes:

1. **The same naming map copied everywhere.** "LiteLLM prefix -> basket" (`nvidia_nim -> nim`, `gemini -> google`, `openrouter ->
   openrouter-free`, `ollama_chat -> ollama`) is written out at **14 sites in 11 files**; the reverse (basket -> prefix) in 6
   files; "host -> basket" in 2; "basket -> endpoint + key env" in 8 CLIs; the `x-opencode-session` header at 6 sites in three
   different implementations. The registry (`providers-registry.json`) already carries `id`, `prefix`, `allowance`, `api_base`, `env`,
   `access`, so every one of these is derivable. `rigcore/panel/providers.py:allowance_of` and `panel.js` (`map.prefixes`) already do
   it right; the gateway tools do not.
2. **One-off quota watchers.** `opencode-usage`, `openrouter-watch`, `cloudflare-watch` and `copilot_quota.py` each write their own file
   in their own schema, and `quota_gate`, `model-usage-json`, `model-plan`, `quota-replan`, `litellm-usage-push` and the panel's
   `now.py` each know each file by name. A fifth provider costs a new script plus edits in six readers.
3. **"The local floor" is spelled `ollama`.** `provider == "ollama"` / `startswith("ollama")` in ~70 places; the registry already says
   `access: local`.

Real quirks that cannot be derived (a header, a request-body rule, a reset clock, a sign-in flow) are few: about eight.

## 2. Summary count by file

Counts are distinct classified sites, tallied by hand from section 3 (a table copy counts once per file; it is not a grep line count: a raw case-insensitive grep finds 1530 matches in 120 files, almost all comments and data). Classes: a = a generic mechanism replaces it,
b = real quirk, to become an adapter entry, c = data, fine where it is.

| file | hits | a | b | c |
|---|---|---|---|---|
| litellm/model-plan | 17 | 11 | 4 | 2 |
| litellm/quota_gate.py | 8 | 5 | 3 | 0 |
| litellm/model-daily-cap | 4 | 4 | 0 | 0 |
| litellm/model-usage-json | 4 | 3 | 0 | 1 |
| litellm/strip_thinking.py | 5 | 1 | 3 | 1 |
| litellm/provider-state | 4 | 2 | 2 | 0 |
| litellm/model-probe | 2 | 2 | 0 | 0 |
| litellm/model-score | 2 | 2 | 0 | 0 |
| litellm/model-setup | 4 | 3 | 1 | 0 |
| litellm/model-bootstrap | 4 | 3 | 0 | 1 |
| litellm/model-catalog | 4 | 3 | 1 | 0 |
| litellm/model-watch | 4 | 3 | 1 | 0 |
| litellm/model-repair | 3 | 2 | 1 | 0 |
| litellm/model-context-bench | 3 | 3 | 0 | 0 |
| litellm/tool_probe.py | 3 | 2 | 1 | 0 |
| litellm/chain-audit | 2 | 2 | 0 | 0 |
| litellm/budget_gate.py | 2 | 2 | 0 | 0 |
| litellm/last_chance.py, last-chance-scrub | 2 | 2 | 0 | 0 |
| litellm/provider-discover | 1 | 0 | 1 | 0 |
| litellm/provider-apply | 1 | 0 | 1 | 0 |
| litellm/opencode-usage, openrouter-watch, cloudflare-watch, copilot_quota.py, copilot-signin | 5 | 4 | 1 | 0 |
| litellm/oh-model-audit, nim-triage | 2 | 2 | 0 | 0 |
| litellm/local_window.py, latency_plan.py, prune_guard.py, model-autoroute, policy-drift | 6 | 6 | 0 | 0 |
| litellm/model-guard, model-refusals | 2 | 2 | 0 | 0 |
| litellm/quota-replan, rig-health, model-prune | 2 | 2 | 0 | 0 |
| litellm/rig-api, rig-run, review-server (sign-in tables) | 3 | 0 | 3 | 0 |
| host-scripts/rig-autodispatch | 1 | 1 | 0 | 0 |
| host-scripts/litellm-usage-push | 1 | 1 | 0 | 0 |
| rig-core/rigcore/gateway.py | 1 | 1 | 0 | 0 |
| rig-core/rigcore/panel/now.py | 1 | 1 | 0 | 0 |
| canvas-workspace/gen-image, litellm/workstation-key, llm-verify, oh-model-bench | 4 | 0 | 0 | 4 |
| oh-telegram/bridge.py, goal-watch.py, rigcore (other) | 0 | 0 | 0 | 0 |
| **total** | **107** | **75** | **23** | **9** |

Clean (no provider branch in code, verified by grep): `lane_wait.py`, `lead_gate.py`, `lead_lane.py`, `stream_deadline.py`,
`chain_deadline.py`, `cooldown_bound.py`, `last_chance_gate.py`, `oh-telegram/*`, `rigcore/lanes.py`, `rigcore/handover.py`,
`rigcore/review/*` (they only name models in comments).

Copies of one table (the biggest single smell):

| table | sites |
|---|---|
| prefix -> basket (`nvidia_nim->nim`, `gemini->google`...) | model-usage-json:391, rig-autodispatch:1158, tool_probe.py:304, model-context-bench:204, chain-audit:109, policy-drift:58, model-watch:243, provider-state:160, budget_gate.py:56, model-daily-cap:755, :763, :999, :1648 (14 sites, 11 files) |
| basket -> prefix | model-plan:39 and :317, model-bootstrap:44, quota_gate.py:88, last-chance-scrub:49, tool_probe.py:308 (6 files) |
| host -> basket | model-usage-json:343, rig-autodispatch:1145 |
| basket -> chat URL + key env | model-probe:138, model-score:104, nim-triage:28, model-setup:102, model-bootstrap:44-54, model-plan:113 and :53 (KEY_ENV, API_BASE) |
| `x-opencode-session` | model-plan:71, model-probe:213, model-score:235, provider-state:298, model-catalog:387, plus a host check at model-catalog:158 |
| `SIGNIN_AUTH_PROVIDER` / sign-in verbs | provider-apply:55, provider-state:389, review-server:1723, rig-api:111, rig-run:82 |
| local prefixes `("ollama","openai/local","hosted_vllm")` | budget_gate.py:47, prune_guard.py:33, latency_plan.py:136, local_window.py:50 |

## 3. The table of hits

Why-column: the commit that introduced the line (`git log -S`), subject shortened. "mirror" commits `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») (2026-09-10 initial
import "The rig, as it stands") and `1d72e2b` (archive: «mirror: model-plan, as it actually runs on the gateway») (2026-09-13 "mirror: model-plan") mean the line predates the repo history of the
rig; the reason is then the surrounding comment, quoted where it exists.

### 3.1 The gates on the request path

| # | file:line | what it does | why it exists | class | generic replacement / what it deletes |
|---|---|---|---|---|---|
| 1 | litellm/quota_gate.py:62-63, 151-160, 330-341 | reads `openrouter-credits.json` (`free_left`/`free_reset`) and `cloudflare-credits.json` (`left`/`limit`/`reset`, floor 10%) by file name, one branch per provider in `return_time` and `spent_now` | `ee022b6` (archive: «wip: room lanes widen + quota gate») wip: room lanes widen + quota gate; `38dae5b` (archive: «fix: a spent OpenRouter band is not asked by probes, a 402 allowance…») fix: a spent OpenRouter band is not asked by probes | a | one uniform `quota-state.json` row `{basket, left, limit, reset, free_only}` written by the watchers; gate reads a table. Deletes `OPENROUTER_FILE`, `CLOUDFLARE_FILE`, `CLOUDFLARE_FLOOR`, both branches |
| 2 | quota_gate.py:70 `MONTHLY = ("mistral",)` | a 402 on a "monthly" basket is rechecked daily, reset = first of next month | `38dae5b` (archive: «fix: a spent OpenRouter band is not asked by probes, a 402 allowance…») (a 402 allowance is a pause) | b | adapter `reset: calendar_month` on the Mistral entry; or derive from a body/header reset when given |
| 3 | quota_gate.py:78 `HOLD_PROVIDERS = ("nvidia_nim",)` and :285 `"nim/"` | holds a model after its own 429, per key+model pool, for providers that throttle per model | `884ea3a` (archive: «gateway: quota_gate holds a model that answered 429 (NIM per-model…») gateway: quota_gate holds a model that answered 429 (NIM per-model throttle) | a | `providers.yaml` already has `per_model_providers: [groq, google, mistral]` (`ceaafe4` (archive: «fix: the gateway's limits are the providers' own, per model»), same concept, NIM missing). In flight (task 429-hold) - see section 6; do not duplicate |
| 4 | quota_gate.py:88 `PREFIX_OF`, :390-396 `provider_of` special case `"cloudflare" in base` | prefix -> basket; cloudflare found by its `api_base` | `ee022b6` (archive: «wip: room lanes widen + quota gate»), `884ea3a` (archive: «gateway: quota_gate holds a model that answered 429 (NIM per-model…») | a | registry `prefix` + `allowance` + `api_base` host; slice s01 |
| 5 | quota_gate.py:211-224 `learn_429` (`free-models-per-day`, `"openrouter" in model`, `X-RateLimit-Reset`) | reads OpenRouter's 429 body to learn the day band is spent | `38dae5b` (archive: «fix: a spent OpenRouter band is not asked by probes, a 402 allowance…») | a | generic: any 429 body or header giving a reset (`Retry-After`, `X-RateLimit-Reset`, `retryDelay`, `reset_at`) holds that pool until then; the string `free-models-per-day` becomes the optional adapter hint "this body means day-spent" (b). In flight with the 429 hold |
| 6 | quota_gate.py:227-264, 343-347 `_copilot`, `_copilot_spent`, key `github_copilot` | asks `copilot_quota` whether Copilot's monthly requests are used | `2c7ad22` (archive: «feat: GitHub Copilot as the rig's last hope - discovery, quota from…») feat: GitHub Copilot as the rig's last hope | a | one quota-state row written by the Copilot source; gate stops importing a provider module. Deletes the loader and `github_copilot` key |
| 7 | litellm/budget_gate.py:47, 56 | `LOCAL_PREFIXES`, `PROVIDER_BUCKET` (3rd copy "on purpose") | `db5bfb8` (archive: «feat: a sweep weighs its cost against the day's remaining allowance…») feat: a sweep weighs its cost against the day's remaining allowance | a | s01 map + s03 local flag |
| 8 | litellm/last_chance.py:41 `SAME_ACCOUNT` (`openrouter/openrouter-free`, `opencode/opencode-go`, `nvidia_nim/nim`) | two names for one account | `f4de27a` (archive: «feat: pay-as-you-go money is spent only by an explicit last rung») pay-as-you-go money is spent only by an explicit last rung | a | registry `id` vs `allowance` pairs; deletes the tuple; also last-chance-scrub:49 `PROVIDER_ALIAS` |
| 9 | litellm/strip_thinking.py:182, 201 `CACHE_KEY_PROVIDERS = ("mistral/",)` | adds `prompt_cache_key` = room id (cache hit 0-20% -> 99%) | `f793579` (archive: «gateway: Mistral deployments get prompt_cache_key = room id (cache…») Mistral deployments get prompt_cache_key | b | adapter `body: {prompt_cache_key: room}` |
| 10 | strip_thinking.py:221, 236 `EMPTY_TURN_PROVIDERS = ("mistral/",)` | gives an empty assistant turn a non-empty form (Mistral answers 400 otherwise) | `4d4508c` (archive: «fix: chain_deadline counts the SDK retries; Mistral gets no empty…») chain_deadline counts the SDK retries; Mistral gets no empty assistant turn | b | adapter `body: {empty_assistant_turn: fix}` |
| 11 | strip_thinking.py:171 `REASONING_PREAMBLE_FAMILIES = ("nemotron",)` | strips plain-text reasoning preamble for one model family | `baaf2b2` (archive: «fix: nemotron's plain-text reasoning preamble leaked past…») nemotron's plain-text reasoning preamble leaked past strip_thinking | b | adapter `model_quirks: {pattern: nemotron, strip: preamble}` (model-keyed row, not provider-keyed) |
| 12 | strip_thinking.py:49, 300 `AGENT_TIERS` containing `"devstral"`, `"mistral"` | which lane aliases get a reasoning-effort param | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») (initial), `5941431` (archive: «Answer strip_thinking.py's three questions on 1.99.0 (rig-canvas-20)») | a | lane alias list read from `config.yaml` tiers; deletes two names |
| 13 | strip_thinking.py:120-127, 331 `DEEPSEEK_MARKUP_RE` | removes DeepSeek tool-call markup from content | `df2b160` (archive: «fix: DeepSeek's own tool-call markup reaches the panel as leftover…») DeepSeek's own tool-call markup reaches the panel | c | already content-keyed (the regex matches the alphabet, not the model name); fine, but list it in the adapter table for visibility |
| 14 | litellm/local_window.py:50, 70, 173 | `ollama_chat/` prefix; window repair for local rows; `_free_by_name` at :90 reads OpenRouter's `/free` and `:free` | `an-alias-route-has-a-window-the-lookup-can-read` task | a | `access == local` and `price == 0`; the `:free` test is a price test |
| 15 | litellm/latency_plan.py:136 | skips `ollama/` and `ollama_chat/` rows when planning timeouts | `99119a9` (archive: «gateway no-stall: lane_wait replaces rpm_gate; timeouts and places…») gateway no-stall | a | s03 local flag |
| 16 | litellm/prune_guard.py:33 | local prefixes: a probe failure on the local floor is not evidence | `76792e4` (archive: «rig-model-48: one answer to 'is this safe to remove', for both…») rig-model-48 | a | s03 |

### 3.2 The planner (`model-plan`, 6026 lines)

| # | file:line | what it does | why it exists | class | replacement |
|---|---|---|---|---|---|
| 17 | model-plan:38-53 `PREFIX`, `API_BASE` | basket -> LiteLLM prefix and base | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | a | registry `prefix`, `api_base` (s01) |
| 18 | model-plan:113-121 `KEY_ENV` | basket -> env var | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…»), `1d72e2b` (archive: «mirror: model-plan, as it actually runs on the gateway») | a | registry `env` (s01) |
| 19 | model-plan:55-111 `_opencode_session`, `SERVING_HEADERS = {"opencode.ai": ...}` | adds `x-opencode-session` to deployments on that host (51 failures over three days when one entry missed it) | `1d72e2b` (archive: «mirror: model-plan, as it actually runs on the gateway») mirror; comment: "ox-alpha ... 51 `missing x-opencode-session` failures" | b | adapter `headers` keyed by host; one helper `serving_headers()` used by model-plan, model-probe, model-score, provider-state, model-catalog (s05) |
| 20 | model-plan:317 `PROVIDER_ALIAS` | basket -> prefix (copy of #17) | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | a | s01 |
| 21 | model-plan:556, 2712, 2760, 2816-2848, 2931, 3042, 3523, 3617-3694, 4975, 5212, 5342 (about 25 tests of `provider == "ollama"`) | the local floor is placed last, never first, never counted against a quota, never benched like a cloud model | accumulated: `rig-bridge-2026-09-28-review-that-converges-context-floor`, `ollama_local_window` task | a | `provider_is_local(item)` from registry `access: local`; deletes 25 literals (s03) |
| 22 | model-plan:1358-1520 `ollama_base`, `ollama_endpoints`, `ollama_local_window` | forces `ollama_chat/`, `num_ctx`, `max_input_tokens`, base URL on every Ollama deployment | `rig-local-window-2026-09-23` | b | local-runtime adapter entry (`num_ctx`, `think: off`, `api: chat`) read from registry; the code becomes "apply the `local` adapter" |
| 23 | model-plan:692-695 `openrouter-free` <-> `openrouter` siblings | one account, two baskets | `f4de27a` (archive: «feat: pay-as-you-go money is spent only by an explicit last rung») | a | registry `allowance` groups (#8) |
| 24 | model-plan:813-818, 902-904, 4053, 4423-4431 `opencode_purse`, `is opencode-go` | purse windows ($12/5h, $30/week, $60/month) and a free-daily figure applied to the one provider with a purse | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…»); `23e2a39` (archive: «fix: paid_fallback_only is a gate on the file, and a spent purse has…») paid_fallback_only is a gate on the file, and a spent purse has a consequence | a | generic "purse" = quota-state rows with several windows (`kind: purse`), written by the watcher; planner reads `windows[]`, not a provider name (s04) |
| 25 | model-plan:1820 `exclude_providers: ["cloudflare","opencode-go"]` | tier default excludes two providers | design comment | c | data in the tier table; fine, but it should live in `providers.yaml` `tiers:` (it does for others) |
| 26 | model-plan:1959-2029, 5229 `_load_copilot_quota`, `prov != "github_copilot"`, `last_hope_capacity` | Copilot's live quota and per-model verdicts shape the lane | `2c7ad22` (archive: «feat: GitHub Copilot as the rig's last hope - discovery, quota from…») Copilot as the rig's last hope | a/b | quota-state row (generic) + `last_hope:` in `providers.yaml` (exists); the model-verdict probe (`copilot_quota.verified`) is the generic "probe once, remember the refusal" - move it behind `provider-state`. Deletes the loader and three branches |
| 27 | model-plan:2561 `INDEX_VENDORS = ("nvidia","meta","google",...)` | strips a vendor namespace from model ids for rating match | rating-match work | c | data (vendor list), but should sit with `rating_match.py` |
| 28 | model-plan:4298 `LOCAL_SERVICES = ("ollama","ollama_chat","lmstudio")` | what counts as local | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…»), `1d72e2b` (archive: «mirror: model-plan, as it actually runs on the gateway») | a | s03 |
| 29 | model-plan:3821 docstring + `model_limits:` reader | per-model figures per provider | `ceaafe4` (archive: «fix: the gateway's limits are the providers' own, per model») the gateway's limits are the providers' own, per model | c | data in `providers.yaml`; the reader is generic |

### 3.3 Basket/prefix maps, copied

| # | file:line | what it does | why | class | replacement |
|---|---|---|---|---|---|
| 30 | model-daily-cap:755, 763, 999, 1648 | four copies of prefix -> basket | `db5bfb8` (archive: «feat: a sweep weighs its cost against the day's remaining allowance…») (PROVIDER_BUCKET), earlier `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | a | s01 module. Deletes 4 dicts |
| 31 | model-usage-json:343-352 (host -> basket), :391-396 (prefix -> basket) | names a served call's account by host or prefix | `f1384f5` (archive: «model-usage-json: catch the repo up to what has actually been live…») catch the repo up; `7de74d8` (archive: «fix: a service is named by its endpoint, not its protocol») a service is named by its endpoint, not its protocol | a | registry `api_base` host and `prefix`; a host table is exactly `api_base` of each entry. Deletes both |
| 32 | model-usage-json:215-292 `purse`, `band`, `cloudflare` blocks, hand-built rows `lane: opencode-go / openrouter / cloudflare` | publishes each side file as a `limits.rows` entry by name | `df9a8d1` (archive: «panel: one box per provider setting, a followable Save, and a…») panel: ... a Cloudflare Workers AI basket; earlier | a | map over `quota-state.json` rows; one loop. Deletes three blocks |
| 33 | host-scripts/rig-autodispatch:1145-1163 | copy of #31 (host table, prefix table) for the room-start budget gate | `e6bbcdd` (archive: «fix: the budget gate refuses per lane, and can refuse at all») the budget gate refuses per lane | a | same s01 module (it already reads the registry elsewhere) |
| 34 | provider-state:160 `BUCKET` | prefix -> basket | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | a | s01 |
| 35 | tool_probe.py:304-309 | prefix <-> basket both ways | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | a | s01 |
| 36 | model-context-bench:204-205, 233, 165 `"openrouter.ai" in url` | prefix -> basket; skips `ollama`; OpenRouter by URL | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | a | s01 + s03 |
| 37 | chain-audit:109-111, 133, 147 | prefix -> cap; `== "ollama"` | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | a | s01 + s03 |
| 38 | policy-drift:58-59 | prefix -> basket | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | a | s01 |
| 39 | model-watch:243 | prefix -> basket | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | a | s01 |
| 40 | model-autoroute:47 `LOCAL_MARK = "ollama"` | marks local | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | a | s03 |
| 41 | rigcore/gateway.py:53-54 | `paid = openrouter/ without :free, or mistral/` for the panel's lane list | `ba69d1d` (archive: «refactor: rig-core step 07 - the canvas, serverkit and gateway…») rig-core step 07 (moved from review-server) | a | a deployment is paid iff its priced `input_cost_per_token` > 0 or `paid:` says so; the gateway already returns `model/info` price. Mistral is not even paid today (free key): this is a wrong answer, not just a name |
| 42 | model-guard:312, model-refusals:164 `ROUTER_PREFIXES` | strips a router prefix from a route string | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | a | registry `prefix` list; or `route.split("/",1)` |

### 3.4 Per-provider scripts (one-offs vs. mechanisms)

| # | file | what it is | why | class | verdict |
|---|---|---|---|---|---|
| 43 | opencode-usage (326 lines), model-watch:91-92, 168-211, 483-493 (`OPENCODE_API_BASE`, `is_opencode`) | polls `GET /zen/go/v1/usage`, writes `opencode-usage.json`, flips `paid: opencode-go` and re-plans at high/low marks | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…»); model-watch part `37af688` (archive: «rig-overseer-minimax-m3 + paid-ceiling(b): deny a dead opencode-go…») | a | **one-off**. The mechanism (a source -> windows with percent and reset -> two-mark hysteresis -> `paid:` switch -> replan) is generic; only the URL, auth and field names are quirks. s04 |
| 44 | openrouter-watch (262 lines) | polls `/api/v1/credits`, writes `openrouter-credits.json`, switches `paid:` off over a daily spend or a low balance | same era | a | **one-off**, same mechanism with money units instead of percent |
| 45 | cloudflare-watch (198 lines) | GraphQL or spend-log estimate of neurons, writes `cloudflare-credits.json` | `df9a8d1` (archive: «panel: one box per provider setting, a followable Save, and a…») | a | **one-off**; the GraphQL query is the only quirk, the estimate path is generic "tokens x unit price from the registry" |
| 46 | copilot_quota.py (388), copilot-signin (500) | quota from the account's own token; per-model verdicts by a tiny call; device-code sign-in | `2c7ad22` (archive: «feat: GitHub Copilot as the rig's last hope - discovery, quota from…»), `71179be` (archive: «rig-panel-75: sign-in contract for github_copilot and chatgpt») | a (quota, verdicts) / b (sign-in) | quota and verdicts: one-off form of the same quota source + `provider-state` probe. Sign-in is a real flow, an adapter entry |
| 47 | nim-triage (137), oh-model-audit (42-91 `nim()`, `google()`, `mistral()`, `openrouter_*()`), model-catalog (186-196), openrouter-tools-declared | each fetches one provider's model list by hand | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | a | `provider-discover` already lists any `class: openai_compatible` entry from the registry; the hand fetchers are the duplicate. Delete `nim()`, `google()`, `mistral()`, `openrouter_*()` |
| 48 | quality-index-build:114-128, 251 (OpenRouter and AA sources), tool_probe.py:176-189 (`google_declaration`, `judge_google`) | data sources for ratings; Google's own tool-support declaration | rating work | c / b | rating sources are data; `judge_google` is a quirk: Google's schema rejects some tool shapes, so it belongs to the same `declared tools` path as `openrouter-tools-declared` |
| 49 | quota-replan:61 `SEEN_IN = {"openrouter":..., "cloudflare":...}`, rig-health:69-82 `openrouter_balance`, litellm-usage-push:130, rigcore/panel/now.py:98-109, 260, 312 | each reader names the files | `38dae5b` (archive: «fix: a spent OpenRouter band is not asked by probes, a 402 allowance…»); `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | a | read `quota-state.json` rows. Deletes five name lists (s04) |
| 50 | model-probe:138-146, :213, model-score:104-112, :235, nim-triage:28, model-setup:33-47, :102-110, model-bootstrap:44-54, model-catalog:158, 387 | basket -> URL, key env, header; setup menu text | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | a | registry `api_base`, `env`, adapter headers (s05, s07) |
| 51 | model-setup:208, 311 `m.startswith("qwen2.5-coder")` -> "broken tool calls" | warning note on one model | `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | b | a measured verdict in `reliability.json` (`tools_ok: false`); the note is read from there |
| 52 | model-bootstrap:388-391, workstation-key:35, llm-verify:36, oh-model-bench:97 | lists of Claude model ids and lane names for the client key | client key set | c | data; keep, they name what a client may ask for |
| 53 | model-repair:249 `"free-models-per-day"`, :366 `"ollama" in stripped`, :537 `{"openrouter": ...credits.json}` | repair paths keyed on OpenRouter's body, on local, and on the credits file | `38dae5b` (archive: «fix: a spent OpenRouter band is not asked by probes, a 402 allowance…») | a | #5, #21, #49 |
| 54 | provider-discover:251-284, 452-502, provider-state:127-136, :298-301, :530-531 (`copilot`, `opencode.ai`) | discovery and state special cases for two providers | `2c7ad22` (archive: «feat: GitHub Copilot as the rig's last hope - discovery, quota from…»); opencode header `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») | b | adapter keys `discover: copilot` (already registry-keyed - good, keep), `headers` |
| 55 | provider-apply:55, :953-959; provider-state:389; review-server:1723; rig-api:111-116; rig-run:82 | `{"github_copilot": ..., "openai_codex": "chatgpt"}` sign-in table in five files | `71179be` (archive: «rig-panel-75: sign-in contract for github_copilot and chatgpt») rig-panel-75 sign-in contract | b | adapter `signin: {auth_provider, verbs}`; one reader (s08) |
| 56 | canvas-workspace/gen-image:25-29 | picks Google image models through OpenRouter | image tool | c | data, one tool, one purpose |
| 57 | review-panel/panel.js:895-910 | resolves a route to an account through `map.models`, `map.prefixes`, `map.shared` from the registry | panel | c | already the right shape; the gateway tools should copy it |

(Rows 30-42 each stand for several copies; the by-file counts in section 2 count each file once per distinct table.)

## 4. Generic behaviour the rig already has (do not re-implement)

- `Retry-After` and `retryDelay` are bounded by `cooldown_bound.py`; the lane waits in `lane_wait.py`; deadlines come from latency
  (`stream_deadline.py`, `chain_deadline.py`, `latency_plan.py`). None names a provider.
- `providers.yaml` already carries the per-provider facts as data: `per_model_providers`, `model_limits`, `provider_rpm/tpm`,
  `flat_rate_providers`, `paid`, `paused` with `retry_after`, `last_hope`, `copilot_owner_reserve`, `local_floor`.
- The registry already has `id`, `prefix`, `allowance`, `api_base`, `env`, `access` (`local`, `subscription`, ...), `class`, `limits`,
  `discover`. `rigcore/panel/providers.py:allowance_of` is the one correct reader.

## 5. Target design: one small provider adapter table

Place it in `providers-registry.json` as an optional `adapter` object on a provider entry (the registry is the "what a provider needs
to be added" file, the panel already renders it, and the settings registry `rig-panel-2026-10-04-settings-s01` will own its editing
and its `Setting` documentation). Absent = the generic path. Nothing in code may test a provider name.

```json
{"id": "opencode", "allowance": "opencode-go", "prefix": "openai/", "api_base": "https://opencode.ai/zen/go/v1",
 "adapter": {
   "headers":  {"x-opencode-session": {"file": "/etc/litellm/opencode-session", "default": "rig"}},
   "quota":    {"url": "{api_base}/usage", "auth": "bearer", "windows": {"rolling": "rollingUsage", "weekly": "weeklyUsage", "monthly": "monthlyUsage"}, "unit": "percent"},
   "reset":    "from_response"
 }},
{"id": "mistral", "adapter": {"reset": "calendar_month",
   "body": {"prompt_cache_key": "room", "empty_assistant_turn": "fix"}}},
{"id": "openrouter", "adapter": {"quota": {"url": "https://openrouter.ai/api/v1/credits", "auth": "bearer", "unit": "usd"},
   "day_spent_hint": "free-models-per-day"}},
{"id": "cloudflare", "adapter": {"quota": {"graphql": "aiInferenceAdaptiveGroups", "unit": "neurons", "estimate": "spend_log"}, "reset": "utc_day"}},
{"id": "github_copilot", "adapter": {"signin": {"auth_provider": "github_copilot", "verbs": ["start","status","forget"]},
   "quota": {"token_file": "...", "fields": {"left": "...", "reset": "limited_user_reset_date"}}}},
{"id": "ollama", "access": "local", "adapter": {"api": "chat", "num_ctx": 8192, "think": "off"}}
```

Model quirks (rare) live beside it: `model_quirks: [{pattern: "nemotron", strip: "preamble"}]` keyed by model pattern, not provider.

Rules:

1. **Derivable things are never in the adapter**: prefix, basket, base URL, key env, host, free/paid, local, per-model throttle
   (`per_model_providers`, one list), the 429 hold (derived from the response), the reset (from `Retry-After`/body/header first;
   `reset:` is the fallback clock when a provider states none).
2. **Only five adapter keys exist**: `headers`, `body`, `quota` (where to read a balance), `reset` (fallback clock), `signin`.
   A new key needs a note in the registry's `note` and a panel row.
3. **One reader**: `provider_map.py` next to the gates (a stdlib module that loads the registry once, mtime-cached, like `quota_gate`'s
   `_json`). API: `basket_of(route_or_host)`, `prefix_of(basket)`, `env_of`, `base_of`, `is_local(route)`, `adapter(basket)`.
   rigcore gets the same through `allowance_of` (it already exists).
4. **Visible in the panel**: `/providers` shows each entry's adapter keys as chips with their reason string. Editing waits on settings-s01.

What becomes deletable, per script:

| script | deletes |
|---|---|
| quota_gate.py | `PREFIX_OF`, `OPENROUTER_FILE`, `CLOUDFLARE_FILE`, `CLOUDFLARE_FLOOR`, `MONTHLY`, `_copilot*`, the cloudflare branch in `provider_of`, the openrouter-only guard in `learn_429` (the 429 body test moves to `adapter.day_spent_hint`) |
| budget_gate.py, prune_guard.py, latency_plan.py, local_window.py, model-autoroute, chain-audit | `LOCAL_PREFIXES`, `PROVIDER_BUCKET`, the `ollama` literals |
| model-plan | `PREFIX`, `API_BASE`, `KEY_ENV`, `PROVIDER_ALIAS`, `SERVING_HEADERS`, `_opencode_session`, ~25 `provider == "ollama"`, `LOCAL_SERVICES`, `_load_copilot_quota`, purse-by-name branches |
| model-daily-cap, model-usage-json, provider-state, tool_probe, model-context-bench, policy-drift, model-watch, last-chance-scrub, last_chance.py, rig-autodispatch | every private prefix/host/basket dict (14 copies) |
| opencode-usage, openrouter-watch, cloudflare-watch, copilot_quota (quota half) | merged into one `quota-watch` that reads `adapter.quota`; the four per-provider writers and file schemas go; `model-usage-json` loops over rows instead of three blocks; `now.py`, `quota-replan`, `rig-health`, `litellm-usage-push` lose their name lists |
| model-probe, model-score, model-setup, nim-triage, model-bootstrap, model-catalog, oh-model-audit | endpoint/env tables and the hand-written `nim()`/`google()`/`mistral()`/`openrouter_*()` list fetchers |
| strip_thinking.py | `CACHE_KEY_PROVIDERS`, `EMPTY_TURN_PROVIDERS`, `REASONING_PREAMBLE_FAMILIES`, two names in `AGENT_TIERS` |
| provider-apply, provider-state, review-server, rig-api, rig-run | five copies of the sign-in table |
| rigcore/gateway.py | the `paid` guess by prefix |

What cannot be made universal: the *source* of a balance (each provider's usage URL and its JSON field names) and Copilot's device
code flow. Those are the adapter's `quota` and `signin` keys, and they are data.

## 6. In-flight work: referenced, not duplicated

- **The 429 hold made universal in `quota_gate`** (another agent): rows 3 and 5 belong to it, including making the hold set read
  `per_model_providers` and learning the reset from `Retry-After`/body instead of an OpenRouter string. Slice s04 below starts
  after it lands and reads the same table; if it already deletes `HOLD_PROVIDERS` and `learn_429`'s OpenRouter test, tick those
  boxes there.
- **Settings registry** `rig-panel-2026-10-04-settings-s01-one-registry-and-one-store`: s09 (adapter chips and later editing) depends
  on it; nothing else here does.

## 7. Plan, ordered by risk x frequency

Risk = what a wrong or stale copy costs when it drifts; frequency = how often that code runs. Measured drift incidents: the 3-day
`x-opencode-session` outage (51 failures), `rig-panel-81` (a working lane printed as off because one reader keyed by `id`), the
`rigcore/gateway.py` guess that Mistral is paid.

| slice | what | risk | frequency | task |
|---|---|---|---|---|
| s01 | `provider_map.py` from the registry; migrate the request-path gates and the planner (quota_gate, budget_gate, last_chance, last-chance-scrub, model-plan maps) | high | every request, every plan | `rig-model-2026-10-04-provider-map-s01-one-map-for-the-gates` |
| s02 | migrate the remaining 11 copies of the prefix/host/basket map | high (drift) | each tool run | `rig-model-2026-10-04-provider-map-s02-delete-the-other-copies` |
| s03 | `is_local()` from `access: local`, delete about 70 `ollama` literals | medium | every plan | `rig-model-2026-10-04-provider-map-s03-the-local-floor-is-a-flag` |
| s04 | one `quota-watch` + `quota-state.json` (after the 429 hold lands); delete four watchers' schemas and six name lists | high | every 10-30 min, every request via the gate | `rig-model-2026-10-04-provider-map-s04-one-quota-source` |
| s05 | `adapter.headers` and one `serving_headers()` for 6 sites | high (outage) | every call to that host | `rig-model-2026-10-04-provider-map-s05-serving-headers-in-one-place` |
| s06 | `adapter.body` and `model_quirks` for strip_thinking | medium | every Mistral call | `rig-model-2026-10-04-provider-map-s06-body-quirks-are-settings` |
| s07 | CLI tools read endpoint, key env and base from the registry; delete hand list fetchers | low | per run | `rig-model-2026-10-04-provider-map-s07-cli-endpoints-from-the-registry` |
| s08 | `adapter.signin` replaces five tables; Copilot special cases in discover/state behind adapter keys | low | rare | `rig-model-2026-10-04-provider-map-s08-signin-and-copilot-in-the-adapter` |
| s09 | `rigcore/gateway.py` paid guess; panel shows adapter chips | low | per page | `rig-panel-2026-10-04-provider-map-s09-adapter-visible-in-the-panel` |

Each slice is deployable alone. s01 first because it creates the module the others import; s02 and s03 are mechanical migrations;
s04 and s05 are the high-value behaviour changes; s06-s09 are small.

## 8. Top 10 worst hard-codings

1. Prefix -> basket map copied 14 times in 11 files (section 2).
2. Basket -> prefix, key env and base URL copied in `model-plan`, `model-bootstrap`, `quota_gate`, `last-chance-scrub`, `tool_probe` and eight CLIs' URL tables.
3. `quota_gate.py` per-provider branches: two credits files, `MONTHLY`, an OpenRouter-only 429 reader, Copilot loader.
4. Four quota watchers that are one mechanism in four schemas, each read by name in six places (`model-usage-json` hand-builds three rows).
5. `provider == "ollama"` about 25 times in `model-plan` and about 45 more `startswith`/prefix tests elsewhere, while the registry already says `access: local`.
6. `x-opencode-session` at 6 sites in 3 implementations (already one 3-day outage).
7. `strip_thinking.py` Mistral body rules and the `nemotron` family rule, keyed by name in code.
8. The opencode purse: `opencode_purse`, `is_opencode`, `OPENCODE_API_BASE` in `model-plan` and `model-watch`.
9. Copilot threaded through `model-plan`, `provider-discover`, `provider-state` and `quota_gate` as four separate special cases.
10. Host -> basket tables in `model-usage-json` and `rig-autodispatch` (the room-start budget gate), and `rigcore/gateway.py:53` declaring Mistral paid.
