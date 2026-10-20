# Stable lanes and allocation wave 2

Design, 2026-10-11. An independent review (section 6) found a live hazard; its required changes 1 and 2 are
implemented (stage S-1 in section 4). The rest is still design. It covers two proposals:
- `rig-model-2026-10-11-model-plan-rewrites-the-lane-membership-about-once-an-hour` (stability);
- `rig-model-2026-10-07-allocation-wave-2-no-hand-written-names` (allocation).

It draws on `rig-model-2026-10-07-models-are-allocated-by-measured-need-and-supply`,
`…-2026-10-06-a-plan-write-restarts-the-proxy-149-times-in-72-hours`, `…-2026-10-07-two-lane-liveness-probes-disagree`
and `docs/research/2026-10-07-model-allocation-review.md`.

Owner rules used throughout:
- `code` may be weaker but not slow; `review` and `reasoning` must be smart and may be slow.
- A monthly paid purse is for rare high-value work, planning and the last resort, paced over the month.
- No model or provider name is written by hand. Owner overrides come only from the panel.
- Each kind of data and setting has one entry and one exit point. Code stays light.

## 0. What was measured (gateway LXC 104, read-only, 2026-10-10/11)

**Restarts per day** (`litellm-reload-why`, "restarted and ready"):

| Day | 10-04 | 10-05 | 10-06 | 10-07 | 10-08 | 10-09 | 10-10 |
|---|---|---|---|---|---|---|---|
| Restarts | 53 | 48 | 47 | 48 | 7 | 12 | 22 |

The task's 172 restarts a week come mostly from before the 10-07/08 fixes: one writer (`b69d0978` (archive: «fix: one writer for the gateway config and policy, and…»)), a capability failure excludes (`4a5b084e` (archive: «fix: a spent provider is in no chain until its reset, and a…»)), the running proxy is asked (`acf02482` (archive: «fix: the running proxy must serve what the file names - every writer…»)). The rate is now rising again. The target below, under 40 a week, is about 6 a day.

**Who started a re-plan since 10-08:**
- **`quota-replan` "a slow mark moved"**:
  - 7 full `model-plan --apply --write` runs on 10-10 alone.
  - `model-plan --adapt` flips a row's slow flag, and quota-replan then re-runs the **whole** planner with live verification (`quota-replan:280-288`, `model-plan:1266-1313`).
  - That is the main source.
- **`model-repair`**:
  - It re-plans one tier per write (`model-repair:334`). On 10-10 09:36-09:39 it made three restarts in three minutes, for review, reasoning and fast.
  - Coalescing in `litellm-reload` merges only some of them.
- **Others:** `model-daily-cap` (`model-daily-cap:1656`), `model-guard` re-plan and `model-watch`, a few a day each.

**Sample diff** between `config.yaml.bak-plan` and `config.yaml` at 10-10 23:55, from one write:
- `fast` changed its head (gemini flash-lite to nemotron-super) and every `fast-fbN` row after it.
- `condense` gained glm-5.3 at the head, and all seven `condense-fbN` rows shifted.
- `code` changed its weighted standby, `bulk-fb2` and `review-static-fb4` changed, and `plan-fb5` disappeared.

Three causes show in that diff:
1. **Hysteresis covers the head only.** `hold_head` (`model-plan:5861`) has a margin, a failure share and 6 beaten passes. No fallback member has any hysteresis. The single-shot lanes (`fast`, `condense`, `bulk`) also have none worth the name.
2. **A narrow trigger re-plans everything.** A slow flag on one row re-derives all lanes with fresh live probes. A transient probe result then moves members in unrelated lanes.
3. **Rows are named by position** (`<lane>-fbN`). One insertion rewrites every row after it, so every membership change is a hard digest change in `litellm-reload` (`digest()`, `litellm-reload:71`). *Fixed in S-1: a link keeps its name (`gateway_store.link_names`).*

**Live allocation now** (`/etc/litellm/config.yaml`):
- `code`: gemini-3.1-flash-lite at the head (weighted 20), then 5 NIM links.
- `review` and `reasoning`: the same chain, glm-5.3 followed by 4 NIM links and 1 Gemini link.
- `strong`: 5 of 6 links on NIM.
- `plan`: Gemini first, then only NIM.

So one account (NIM, 40 rpm) carries every room lane past the head. The `lanes:` block on the host sets the subscription purse (opencode-go) to `free: all`. That value came from the recommender, not the owner: `owner_set.free` is false. When its window resets, it goes back into the **room** lanes. Meanwhile `LEAD_TIER` keeps it out of `lead` by name. That is the reverse of the owner's rule.

**Repository drift:** the repository `providers.yaml` has no `lanes:` block, but the host has one. That needs reconciling before any stage writes policy. *Reconciled in S3: the repo copy carries the live `lanes:` block (opencode-go `strong_last` on both classes, set by the owner) in place of the old `paid:`/`lead:`/`last_chance:` blocks. Other drift stays (panel-added `enabled`, caps and capacities, denies, `pin_head: {}` live): the live file is the owner's.*

## 1. Stability: when a change is worth a restart

### 1.1 One gate, one decision per lane
Add one pure module, `plan_gate.py`, with one function, `decide(live_cfg, proposed_cfg, facts, pending, now, pol)`. The planner already builds `proposed` and `before`. Today it writes whenever they differ. With the gate, `main()` writes `gate.result` instead. `gate.result` is the live config plus only the changes the gate admits, so `decide` is the single exit for the lane layout.

**Classes of change for each lane, worked out from a diff by route identity rather than row name:**

| Class | Example | Applied |
|---|---|---|
| `dead` | The lane has no deployment that answers, the head is spent, denied or capability-failed, or the lane is empty | **now** |
| `remove` | A member is spent, denied, permanently refused (401/402/404) or keyless | **now**, as a removal only; nothing else moves. A link other than the first is **no restart** (S-1) |
| `owner` | A panel change (`owner_set`, pin, exclusion) or a policy write by `provider-apply` | **now** |
| `head` | A challenger replaces a live head that is alive | through `hold_head` (exists) plus dwell |
| `member` | A fallback is swapped for another model | deferred, needs margin plus dwell |
| `order` | The same members in a different order | deferred to the daily window. With the first link unchanged it is **no restart** (S-1) and may not need deferring |
| `soft` | Only rpm, tpm, timeout or adapt fields | never a restart (exists in `litellm-reload`) |

*S-1 note.* A change to the first link is still a restart, because the lane group holds a standby copy of that link.

**How deferred changes are kept and dropped:**
- They go to one store, `plan-pending` (new `gateway_store.STORES` entry: lane, change, first_seen, passes_seen).
- A deferred change that the next pass no longer proposes is dropped from `plan-pending`. This is the flip-flop filter: a change has to persist to be applied.
- Removals are applied as a minimal patch to the live chain. The dead link leaves the lane's `fallbacks` row (and its row leaves `model_list`). **Later rows keep their names; nothing closes up.** No re-rank happens, and the rest of the proposal for that lane waits. (Review change 1, implemented in S-1: closing up renamed every later row. That made a removal a restart, and the gap before the restart was the hazard in section 6.)

### 1.2 Rules for `member` and `head` (policy `stability:`, shipped defaults, names nothing)
- `margin`: a newcomer must beat the member it replaces by this much on the lane's own score (`stable_key` bucket), or by one quality class. The default is `TIE_WINDOW` (5 points), the band the planner already treats as "cannot tell apart".
- `dwell_hours`: a live member is kept at least this long, counted from the time it entered (default 24). The planner records entry times in `plan-pending` (`since` per route and lane). Without dwell a margin alone still flaps on noisy ratings.
- `persist_passes`: a deferred change must be proposed by N consecutive passes (default 3) before even the daily window applies it.
- `window`: the hour in which deferred changes are applied, at most one restart for all of them. The default is **derived**: the UTC hour with the fewest room calls over the last 7 days in the spend log. The owner can pin it from the panel. Outside the window, deferred changes wait.
- `max_restarts_per_day` (default 6): a ceiling for the non-urgent classes. `dead`, `remove` and `owner` are never counted against it. When the ceiling is hit, everything else waits for the window and the gate logs that.
- `hold_head` keeps its own rules (`head_hold:`: margin, failure_share, beaten_passes). `beaten_passes` becomes a dwell in hours, because the number of passes per hour changes with the triggers. The two holds read one `stability` block.

### 1.3 Narrow triggers plan narrowly
- **A slow flag** (`quota-replan`): it runs `model-plan --apply --write --lanes <lanes holding that row>`.
  - A slow head is a `head` change with `head_failed` reason "slow over the lane bound", so it applies now. This keeps "code may not be slow".
  - A slow fallback only reorders, and the reorder waits for the window. `chain_deadline` already limits how much time a slow link can take.
- **model-repair** collects every failed tier in a pass and calls the planner once, as `--tier a,b,c` with the class `dead`. That gives one write and one restart.
- **model-daily-cap, model-guard and model-watch** state their class: a removal or a dead lane.
- `model-plan` gets `--urgent <lane,…>` for these callers. All of them call it through `gateway_store.request_plan`, so there is still one entry point.

### 1.4 Probes during a write must not move incumbents
`--write` forces `--verify`, which probes live. An incumbent member that comes back busy (429) or times out on a probe with fresh answer evidence (`answered_now`) keeps its place. Only a refusal or a capability failure, from the single probe verdict of `…-two-lane-liveness-probes-disagree` (commit 924151a1 (archive: «model: one lane probe and one verdict for guard and repair»)), removes it. Without this rule, a busy minute counts as a membership change.

### 1.5 Dead-lane repair stays immediate
`dead` and `remove` bypass margin, dwell, window and ceiling, and `litellm-reload` keeps its drain. The measurement that guards this is the time from the guard's or repair's "dead" verdict to "restarted and ready". It must not grow: compare the 7 days before and after stage S1 from the journal.

### 1.6 Later, optional
LiteLLM's model add/update/delete API (`…-149-times-in-72-hours`) would make membership changes restart-free. It depends on measuring LiteLLM 1.99 with our callbacks. The gate stays useful either way, because a room also suffers when its model changes mid-task (`…-a-room-talks-to-three-models`).

The 30 s reconcile (section 6) already makes removals and chain reorders restart-free. After S-1, only an **added or changed** row needs that API.

## 2. Wave 2 allocation as data rules

### 2.1 One roles table (single entry for lane semantics)
Lane semantics are now spread over about 15 constants and policy keys:
- constants in `model-plan`: `AGENT_TIERS` 1070, `STATIC_CHAT_TIERS` 1076, `QUALITY_STRICT_TIERS` 1118, `PAID_BY_DESIGN_LANES` 1648, `FLOOR_QUANTILE` 3150, `EVIDENCE_LANES` 3152, `LONG_BOUND_LANES` 3375, `RELAX_FIRST` 3380, `AGENT_LANES` 3859, `DECISIVE_LANES` 3861, `DEFAULT_PATIENCE` 144;
- policy keys: `smart_first_tiers`, `paid_tiers`, `paid_fallback_only`, `require_tool_calls`, `volume_reserve.tiers`.

They become one shipped `roles:` block, read by one function, `role_of(lane)` in a small `lane_roles.py`:

```yaml
roles:                        # shipped default; the panel may override a field, recorded as owner_set
  code:      {shape: loop,     tools: true,  floor_q: 0.25, head_p95_s: 60,  relax_first: quality, rank: [speed, quality]}
  plan:      {shape: loop,     tools: true,  floor_q: 0.5,  head_p95_s: 60,  relax_first: speed,   rank: [quality, speed]}
  review:    {shape: decisive, tools: true,  floor_q: 0.5,  head_p95_s: 240, relax_first: speed,   rank: [quality]}
  reasoning: {shape: decisive, tools: true,  floor_q: 0.5,  head_p95_s: 240, relax_first: speed,   rank: [quality]}
  strong / lead / plan-paid / arbiter / review-static / last-chance: {shape: decisive, ...}
  fast / snippet / condense / bulk: {shape: single_shot, rank: [fits_request, speed], smallest_class_first: true}
```

Lane names are roles, not providers, so this does not break the no-names rule. Each existing constant is deleted as `role_of` replaces its reader. `tiers:` keeps only owner pins (`min_quality` and similar).

### 2.2 Ranking per role
- **Hard gates first** (exist): window, request cap, tool verdict at the lane's request size, spent, deny.
- **Floor:** the `floor_q` quantile of the gated pool on the role's rating category (exists, `resolve_lane_rules`).
- **Order above the floor follows `rank`:**
  - `code` takes the fastest measured p50 among routes within `margin` of the best quality. It is weaker but not slow, and it is never headed by a route over `head_p95_s`.
  - `review` and `reasoning` take the highest quality. Latency counts only beyond `head_p95_s`.
  - `single_shot` takes the smallest class that clears the floor and fits the request, ordered by latency (review change #7).
- **Outcome evidence:** with enough rooms (Wilson lower bound from `model-outcomes`), the merge rate ranks loop workers ahead of the public rating (acceptance item 7 of the measured-need task).

### 2.3 Provider spread and booking
- **Booking pass:** one pass books measured demand against measured supply for each provider across all lanes.
  - Demand comes from `lane-demand`: calls times tokens for each lane and shape over 7 days.
  - Supply comes from learned limits, the 429 behaviour, quota windows and credits.
  - It replaces `BOOKED` (head-only, requests), `capacity:` and `model_capacity:`.
- **Spread rule** (data, `spread:` defaults):
  - The head and the first fallback of every room lane are on different providers when one exists above the floor with headroom.
  - No provider carries more than `max_share` (default 0.5) of booked room-lane demand while another provider above the floor has headroom.
  - This is checked at write time and reported in `plan-membership`.
- **Mid-chain safety** (`midchain_unsafe: [google]`) becomes a measured verdict. A `tool_probe` case replays a two-turn conversation whose tool-call ids come from another provider. A route that refuses it gets `midchain: false`, with the date and evidence, and it expires.

### 2.4 Purse pacing, universal by kind
**Purse kind** comes from the registry and quota-state `billing` and its windows, never from a name:
- `free_daily`
- `credits` (USD or units)
- `flat` (a monthly or percent subscription)
- `metered` (pay-as-you-go)

**Rules:**
- **Limited purses stay out of room lanes.** `flat`, `credits` and scarce `free_daily` purses are never booked into `shape: loop` roles. They serve `decisive` roles: lead, plan-paid, arbiter, review-static, strong and last-chance.
  - This fixes the opencode-go inversion.
  - `lane_policy.recommend` treats a `percent` or monthly window as scarce, so the recommender writes `strong_last`.
  - `LEAD_TIER.exclude_providers` is deleted.
- **Daily ration** = what is left ÷ days to the window's reset. This exists for paced windows (`paced_names`, `quota-watch` `day_budget`). It is applied to every limited purse, and the planner books against the ration, not the window.
- **Over the ration:** a purse at its daily ration leaves the decisive chains for the rest of the day, through `quota_gate` at call time, with no re-plan. It stays in `last-chance` as the final rung while the window holds money.
- `metered` never enters a chain except `last-chance`, and only when the owner has turned it on (exists, `paid:` / `lanes:`).

### 2.5 Fitness verdicts replace name lists
`agent_unfit` (four names) and `admit` become stored verdicts: `tool_probe`, non-text answers and `model-outcomes`. Each has a date and evidence, and each expires (acceptance in wave 2). The existing `deny` store (kind, recheck_after) is the store to use, so no new one is needed.

## 3. Names written by hand now, and what replaces each

**In code:**

| Where | Name | Replacement |
|---|---|---|
| `model-plan:1807` | `LEAD_TIER exclude_providers: [cloudflare, opencode-go]` | Purse kind rule (2.4). Cloudflare: a measured verdict at lead's request size (`over_request_cap` / window) |
| `model-plan:99` | `SERVING_HEADERS {"opencode.ai": …}` | Registry `adapter.headers` (`…-provider-map-s05-serving-headers-in-one-place`) |
| `model-plan:2945-2946` | `INDEX_VENDORS` vendor list | Vendors derived from the keys of `quality-index` at load |
| `model-plan:736, 6259`; `last_chance.py:136, 151` | `":free"` id suffix means free | The catalogue's price or `free` flag from discovery; the suffix stays only inside the one adapter that produces it |
| `model-plan:1070-1118, 1648, 3150-3152, 3375, 3380, 3859-3861` | Lane-semantics constants (role names, not providers) | The `roles:` table (2.1) |

**In policy (repository `devtools-stacks/litellm/providers.yaml`):**

| Line | Key | Replacement |
|---|---|---|
| 20, 24 | `paid_tiers`, `paid_fallback_only` | Role `shape` plus purse kind (2.4) |
| 38 | `midchain_unsafe: [google]` | Measured midchain verdict (2.3) |
| 41-66 | `model_tpm`, `provider_tpm`, `model_rpm`, `provider_rpm` (gemini/gemma/groq…) | Learned limits from 429 headers and bodies (`plan_limits`, `…-learn-each-models-real-limit-from-its-429`); these stay as seed values only in the registry entry of each provider |
| 69 | `smart_first_tiers` | `roles.*.rank` |
| 85 | `volume_reserve.tiers` | Roles with `shape: loop` |
| 91-124 | `provider_request_cap`, `model_request_cap`, `per_model_providers`, `model_limits` | Registry adapter facts (`…-provider-map-s01..s06`) and learned caps (413 "Requested N") |
| 185-186 | `strong.exclude_providers: [cloudflare]`, `admit: [nemotron-3-ultra…]` | Request-size verdict and outcome evidence |
| 217-230 | `capacity:` per provider (google 14400 vs the measured 20/day) | Booking from measured supply (2.3) |
| 231 | `local_floor: qwen3:4b` | Registry `local: true` plus the largest local model whose tool verdict passes (`…-provider-map-s03-the-local-floor-is-a-flag`) |
| 232-259 | `model_capacity:` | Learned daily limits (Google 429 `…PerDay…` limit N) in `plan_limits` |
| 648 | `free_providers` | Registry `free` plus `lanes:` (`lane_policy.is_metered`) |
| 661 | `agent_unfit` | Verdicts (2.5) |
| 674 | `pin_head` (four stale model-repair pins, expired 09-29/30) | Delete. Pins come only from the panel, with `owner_set` |

**What stays:** `enabled`, `paused`, `deny` (written by tools, with expiry) and `lanes:` with `owner_set`. These are the owner's settings and the measured store.

**Static test:** it fails on any provider id, registry basket or catalogue model id found in a string literal of `model-plan`, `lane_policy.py`, `last_chance.py`, `plan_gate.py`, `lane_roles.py`, or in the shipped default policy. The panel-written keys are exempt.

## 4. Staged rollout (each stage small, deletes what it replaces, tests in the 109/105 slots only)

| Stage | Change | Proof (measured on 104) |
|---|---|---|
| S-1 | **Done in the repo 2026-10-11, not installed.** Review changes 1 and 2 (section 6): the proxy reads `config.running.yaml`; links keep their names; a removal or reorder is no restart | No `400 Invalid model name` across the next hard write. `/v1/models` equals the names in `config.yaml` after each restart. The `litellm-reload-why` restart count falls on the days when a link was only dropped |
| S0 | **Baseline counter.** Every write logs `plan-change lane=… class=…` from the diff classifier. Restarts per day go into quota-watch state for the panel. No behaviour change. | 3 days of class counts: how many writes were `order` or `member` against `dead` or `remove` |
| S1 | **Done in the repo 2026-10-11, not installed.** **Narrow triggers** (1.3): `model-plan --lanes a,b` (`--tier` takes a list); `--adapt` prints `adapt: re-plan lanes …` and quota-replan plans only those; model-repair asks once for all its dead tiers; `--urgent lane=route` carries the caller's dead head (model-repair, model-guard), so a head that reads busy on the planner's re-probe still leaves the head. Every caller asks through `gateway_store.request_plan` (model-repair, quota-replan, quota-watch, model-daily-cap, model-guard, model-refusals, model-autoroute) | `model-plan` restarts < 10 a day; repair still restarts within one pass |
| S2 | **Done in the repo 2026-10-11, not installed.** Per the independent review of this design, the gate is **margin + dwell only**: no `plan-pending` store, no `persist_passes`, no derived window, no `max_restarts_per_day` (after S-1 only a *new* row restarts, and margin + dwell bound those). `plan_gate.py`: `hold_members` keeps every live fallback the proposal dropped unless it no longer works (`member_dead`: conditions, capability, refused probe, midchain) or a newcomer is >= 5 points better (`clearly_better`) and it has served 24 h; `hold_head` takes the same dwell (the `beaten_passes` counter and `head-hold.json` are deleted). `since` is `model_info.since` on the row, carried by `stamp_since`, left out of the restart digest (`gateway_store.PLANNER_INFO`). A busy (429) or timed-out probe never removes a live member (1.4). `--urgent` lanes skip every hold. Policy `stability:` {margin, failure_share, dwell_hours}. The `code` rule (fastest p95 within 5 points) is left to S3/S6: it is a ranking rule, not a hold | **`model-plan` restarts < 40 a week**; deferred changes dropped versus applied, logged; dead-to-ready time no worse than the S0 week; fixture tests: a flip-flop gives 0 writes, and a dead head gives 1 write now |
| S3 | **Done in the repo 2026-10-11, not installed.** **`roles:` table** (2.1): `lane_roles.py`, keyed by role, read by `role_of` (precedence: policy `roles:` > a legacy lane list still in the policy > the shipped table, whose values equal the deleted constants and the five live lists). Deleted from `model-plan`: AGENT_LANES, AGENT_TIERS, STATIC_CHAT_TIERS, SINGLE_SHOT_LANES, QUALITY_STRICT_TIERS, PAID_BY_DESIGN_LANES, FLOOR_QUANTILE, EVIDENCE_LANES, LONG_BOUND_LANES, RELAX_FIRST, DECISIVE_LANES, CAPABILITY_LANES, DEFAULT_CATEGORY; every reader of `require_tool_calls`, `smart_first_tiers`, `paid_tiers`, `paid_fallback_only`, `volume_reserve.tiers` (planner, chain-audit, rig-health, quota-watch, policy-drift) asks the role. DEFAULT_PATIENCE stays: it is keyed by a tier's `want`, not by lane. **The `code` head rule** (owner): `rank: [speed, quality]` - within TIE_WINDOW (5) points of the best rating the fastest measured p95 leads, an unmeasured tail after every measured one, equal p95 by rating; a live code head gives way only to one rated within the margin whose p95 is `stability.speed_margin` (0.25) under its own, after the dwell. review/reasoning stay `[quality, speed]` until S6. **One recommender**: `lane_policy.recommend_for`; `provider-state` publishes it per provider, the panel shows it, `rigcore/panel/recommend.py` is deleted. The repo `providers.yaml` carries the live `lanes:` block | `--apply` preview on inputs recorded on 104 (2026-10-11 02:54), old and new planner each in its own process: **identical, every lane**. With the `code` lane removed from the live config (no incumbent to hold) both plan the same code chain too: the fastest route in the band (p95 7.7 s) already led it and gives the head to another provider by the one-head-per-provider rule |
| S4 | **Purse kind rule** (2.4): recommender scarce on percent or monthly windows, `LEAD_TIER` exclusion deleted, ration booking | opencode-go: 0 room-lane calls; its daily spend ≤ ration; the window reaches its reset unspent |
| S5 | **Booking and spread** (2.3); `capacity:` and `model_capacity:` deleted | No room lane has head and fb1 on one provider when an alternative exists; NIM 429s < 2% of NIM calls on the busiest day |
| S6 | **Role ranking** (2.2): review/reasoning quality (`rank: [quality]`, latency only beyond the lane bound), single_shot smallest class; code fast-within-margin is already in S3 | 7 days: code head p95 ≤ 60 s; review and reasoning heads in the top `floor_q` band; room merge rate not lower than the 7 days before |
| S7 | **Verdicts replace names** (2.5, midchain verdict); `agent_unfit`, `admit`, `midchain_unsafe` and stale `pin_head` deleted; static name test on | Static test green; no lane gained a model whose verdict fails |

**Order and scope:**
- S1 and S2 are the stability work. They are independent of wave 2 and should go first, because every later stage changes lanes and would otherwise cost restarts.
- S5 and S6 change which models serve rooms. Each is installed alone and measured for a week before the next.
- The route-shape changes in the measured-need task (review and reasoning stop carrying room steps, item 5) are a precondition of S6 for review and reasoning. Until then those lanes stay `shape: loop` in `roles:`.

## 5. Risks
- **A deferred `member` change can keep a weak but alive model for up to a day.** That is accepted by design. `head_failed` and `dead` still act immediately.
- **The derived quiet hour can drift as the workload shifts.** It is recomputed daily from the spend log and shown on the panel.
- **The classifier must identify routes by `(lane, provider, model)`, not by row name.** Otherwise the positional `-fbN` shift reads as a full rewrite. Test this explicitly. (After S-1 names no longer shift, but a link's number still says nothing about its place: read the order from the `fallbacks` row, as `gateway_store.chain_links` does.)

## 6. Independent review (2026-10-11) and what S-1 implemented

The review was verified against LiteLLM 1.99.0 on 104.

**What the running proxy does by itself.** Every 30 s (`PROXY_CONFIG_RELOAD_INTERVAL_SECONDS`, `proxy_server.py` `_update_llm_router`) it:
- re-reads its config file and deletes every router row whose id the file no longer has (`_delete_deployment`). A config row is never added back.
- re-applies `router_settings` through `Router.update_settings`. The allowed list holds `fallbacks`, `context_window_fallbacks` and `model_group_alias`, but **not** `content_policy_fallbacks`.
- upserts the DB model rows.

So a chain edit or a removed row is live within 30 s. Only a new or changed row (or a change outside those keys) needs a restart. Since `live_timeout.keep_ids_stable` (installed 2026-10-11), timeout, rpm and tpm are not part of a row's id.

**The hazard (live before S-1).** A write that needs a restart sat in `config.yaml` until the restart happened. `litellm-reload` waits up to `DEFER_MAX` 150 s for in-flight requests, and a coalesced restart can wait longer. During that gap the reconcile:
- deleted every row whose name or params had changed;
- pointed the fallbacks at names nothing served any more.

The result was `400 Invalid model name`, which model-guard saw at 00:12:48. Closing up `-fbN` names after a removal renamed every later row, so it triggered the hazard every time.

**Required change 1: done.**
- Links keep their names (`gateway_store.link_names`, used by `model-plan`; `last_chance._rechain` no longer renumbers).
- The chain order is read from the lane's `fallbacks` row (`gateway_store.chain_links` / `lane_chain`; `model-plan add_standbys` mirrors the first link in that order).
- `litellm-reload digest()` hashes `gateway_store.restart_view`'s `rest`: the config less `model_list` and less the values of the three live router keys. Rows are compared as a set (`rows_not_held`): a row the proxy does not hold is a restart, and a dropped one is not.
- Tested against a model of the reconcile (`tests/test_the_running_proxy_never_reconciles_a_write_that_needs_a_restart.py`). The renumbered write reproduces the dangling `code-fb2`. The kept-name write is served at once, and `litellm-reload` does not restart for it.

**Required change 2: done, in a variant of option A.**
- The proxy is started with `--config /etc/litellm/config.running.yaml` (`systemd/litellm.service`). Writers still write `config.yaml`.
- `gateway_store.publish` copies a write to the running copy at once only when the running proxy can apply it by itself (`needs_restart` false).
- Every other write is copied by the unit's `ExecStartPre=-/usr/local/bin/litellm-reload --publish`, between the stop and the start of any restart: litellm-reload's own, rig-update's, or `Restart=always`. The copy is not made before the stop, because uvicorn drains for up to TimeoutStopSec with the reconcile still running.
- The 150 s in-flight drain is unchanged. Every writer reaches `config.yaml` through `gateway_store.write_config`, `update_config` or `restore_config` (`tests/test_single_writer.py`), so all of them go through the publish gate:
  - directly: `model-plan`, `model-repair`/`model-autoroute` rollback, `provider-apply`, `model-prune`, `model-watch`, `model-guard`, `model-bootstrap`;
  - through `model-plan`: `model-daily-cap`, `quota-replan`, `model-refusals`, `last-chance-scrub`, `litellm-unpin`.
- Not chosen: renaming `config.yaml` to a `.next` staging file. Every reader and test of `config.yaml` would then have had to learn which of the two files is "the config".

**Fixed after an independent check of S-1 (same day).**
- *A failed copy was recorded as applied.* `ExecStartPre` is `-`, so a failed copy starts the proxy on the previous one. After the restart, `litellm-reload` now records the hash and rows of `config.running.yaml`, which is what was served, not `config.yaml`. When the copy predates the restart and differs, it notifies.
- *Row identity is the id's.* `Router.generate_model_id` (router.py:7613) hashes `litellm_params` in insertion order, so a row whose keys were only reordered is a new id. The reconcile deletes the old id and never adds the new one. `_row_digest` now builds the id part the same way: `model_name` plus params in written order, less timeout/rpm/tpm.
- *An absent live key is not live.* `update_settings` skips a missing key. Dropping `context_window_fallbacks` or `model_group_alias` entirely therefore keeps the old value until a restart. `restart_view` keeps each live key's presence; only its value is live.
- *No extra restart after a restart someone else made.* The rows held are the copy's rows, because the copy is written at every start, whoever restarts. `state["rows"]` is used only when there is no copy.

**Known costs.**
- Until `config.running.yaml` exists, the unit reads `config.yaml` as before: the hazard stays, and any row change restarts.
- A non-row hard change (callbacks, `.env`, modules) applied by a restart `litellm-reload` did not make still costs one more restart. The state hash also covers `.env` and the modules, which the copy cannot show.

**Install on 104** (gateway LXC; files as in the commit notes, md5-checked):
1. Back up the six files, `/etc/systemd/system/litellm.service` and `/var/lib/litellm-reload/state.json`.
2. Holding `/run/model-plan.lock`, install `gateway_store.py` and `last_chance.py` to `/etc/litellm/`, then `litellm-reload`, `model-plan`, `model-guard` and `model-watch` to `/usr/local/bin/`.
3. Run `litellm-reload --publish` and check that `cmp config.yaml config.running.yaml` reports nothing. The copy is harmless while the old unit reads `config.yaml`.
4. Install the unit, then `systemctl daemon-reload`.
5. `litellm-reload --now --force --why "install: the proxy reads config.running.yaml"`. This still waits for in-flight requests.
6. Verify:
   - `systemctl show litellm -p ExecStart` and `/proc/$(systemctl show -p MainPID --value litellm)/cmdline` both name `config.running.yaml`;
   - `/health/readiness` answers 200;
   - `litellm-reload --status` shows `0 not held`, and the state has `digest_version: 3`;
   - the names on `/v1/models` include every name in `config.yaml`.

**Rollback.**
1. Restore the unit, then `systemctl daemon-reload`.
2. Restore the six files and `/var/lib/litellm-reload/state.json` from the backup.
3. `rm /etc/litellm/config.running.yaml`.
4. `systemctl restart litellm`, then check `/health/readiness`.

**Review required changes 3-8 and the cuts.** Not in S-1's brief, and not copied here. Add them from the review text.

## Owner decisions (2026-10-11)

- **Dwell:** a live but weaker member stays at least 24 h; a challenger replaces it only with a margin of >= 5 points. A dead member leaves at once.
- **Purse past its daily ration:** stays in `last-chance` as the last resort; the day's overspend is taken from the following days, the monthly allowance is never exceeded.
- **Metered providers:** `last-chance` only, inside the panel's daily money ceiling (`usd_day`); never in room work lanes.
- **`code` lane:** the fastest (p95) candidate within 5 points of the best quality.
- **opencode-go:** set by the owner on the panel to `free: strong_last, paid: strong_last`.
