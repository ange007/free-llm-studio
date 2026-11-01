# Soft time bounds: one tolerance rule for "is this route fast enough here" (design, 2026-11-01)

Status: DESIGN ONLY. No code was changed, committed or pushed. For an independent review before implementation.
Code read: core `origin/main` 63d0a5e2 (the installed planner release `5e80cc0a5c7d` has the same md5 for `ordering.py`,
`evidence.py`, `stability.py`, `chain.py`). Live data: gateway CT 104, `reliability.json` `_latency` (3-day window, as of
2026-10-31T02:45Z), and the spend log, queried read-only. The replay ran `model-plan --check --no-verify` only.

Owner's request (2026-11-01): "make the time bounds more dynamic, within a few percent. A 28 s bound instead of 25 s does
not matter much for strong models."

## 0. Summary

* **The hard bound is rarely what decides today.** Across 14 lanes and 7 latency windows (the current one and six past
  3-day windows from 2026-10-21 to 2026-10-30), a 10 % or 20 % tolerance **changes no chain member and no position on any
  lane**. It changes only who *may* lead: `interactive` admits nim's `nemotron-3.5-super-vl-120b` (p95 28.0 s against 25 s),
  and only when a second fix is made as well. Even then the route does not lead, because `gemini-3.6-flash` has the shorter
  expected wait (11.4 s against 15.6 s).
* **The owner's 28-vs-25 case is blocked by two rules, not one.** The first is the bound. The second is a one-call probe
  verdict ("did not answer the probe in time"), which gives the route `_unproven` and +8 lead penalty, even though 2,840
  measured calls put its p50 at 3.3 s. A tolerance on its own would change nothing for this route.
* **The other cited cases are far over the bound and stay out at any tolerance up to 50 %.** step-5-preview is 1.82x the
  120 s bound on `strong` and 3.65x the 60 s bound on `code`. deepseek-v4.1-flash is 1.55x, and its p50 is 2.45x the p50
  leg. nemotron `:free` on openrouter is 2.72x the 25 s bound on `interactive`.
* **Qwen3.8-27B leads `strong` at p95 130.6 s through the time-box**, not through the bound. Its 45 s box gives a step p95
  of 45 s, and every rule that reads it agrees today. The inventory still finds five places where the rules can disagree
  (§2.5).
* **Proposal.**
  * One function, `evidence.speed_debt(item, pol, bound, lane)`, and one policy knob, `bound_tolerance` (default
    **0.2**).
  * Inside the band a route may lead. It is ranked by rating less a proportional penalty: `TIE_WINDOW x debt`, at most
    5 points, so it can never pass a route rated more than one tie window higher.
  * Measured traffic (n >= `LATENCY_MIN_CALLS`) supersedes the probe and bench verdicts.
  * Deleted: the two inline comparisons, the bench "patience" legs, and one duplicate box read.
  * No timeout moves, so the chain budgets hold as they are.

## 1. Rule inventory: everything that answers "is this route fast enough for this lane / this place"

File:line is in core `litellm/` at 63d0a5e2. "read p95" means the route's 3-day p95 of successful calls
(`model-reliability` `_latency`, `endTime - link start`, every lane mixed). Where a time-box applies, the box's step p95 is
read in its place.

### 1a. The bound itself

| # | Rule | What it gives | Source of the number |
|---|---|---|---|
| B1 | `modelplan/ordering.py:51` `lane_head_bound` | Seconds a head's p95 may be | Taken in this order: tier `head_p95_seconds`; then role `head_p95_max` (`lane_roles.py:89` `_THINKS` = ROOM_PATIENCE 300, `:92` `_ROOM_WAITS` = HALF_CHAIN 120); then, for a lane that hurries, `lane_roles.head_timeout` (`:336`); then policy `head_p95_seconds` / `settings.HEAD_P95_SECONDS` 60 (`settings.py:80`). **Live:** interactive 25 (the head's own cut); code, bulk, condense, fast, last-chance 60; strong, reasoning 120; plan, review, lead, plan-paid, review-static, arbiter 300 |
| B2 | `modelplan/evidence.py:205` `head_p95_limit` | The "standard" bound (60) | Used wherever no lane is passed |

### 1b. A measured route compared with a bound: the same question, answered several ways

| # | Rule | Metric | Threshold | Consumers |
|---|---|---|---|---|
| R1 | `ordering.py:150` `over_lane_bound` | n >= 20 (`LATENCY_MIN_CALLS`, `settings.py:82`). Read p95, box-aware with the lane (`boxed_in` :141). **Plus a p50 leg** when the bound is over 60: p50 > min(bound/2, 120). **Plus** the route is in `slow-routes.json` (model-refusals "mostly late", at most 6 h old) and bound <= 120 | Hard: `> bound` | `head_blocked` :168, which feeds `head_order` :184, `stability.may_lead` :234 (and through it `within_bound` :322, `step_off_failing_head`, `keep_head_tenure`, `plan_gate.hold_members` `head_ok`), `preview.lead_block` :415, `served.demote_non_serving_head` :68/:100, `served` supply audit :180, `lane_order.keep_apart` band :162, `bound_wins` :121, `busy_fallback` :351. Also used directly by `slow_over_weak` :273, `floor_reason` :316 (**"answers, but slower than this lane's N s bound"**) and `one_head_per_provider`'s stalled branch :811/:817 |
| R2 | `evidence.py:294` `slow_tail` and `:315` `_slow_by_p95`, via `ordering.py:136` `tail_of` | n >= 20. Read p95, box read through `timebox(item, pol, bound)` **without the lane**. **No p50 leg** | 0 when <= bound; 1 when <= max(120, bound); else 2. Combined with the adapt `slow` mark by `max` | The 3rd key of `head_order` (after lead_penalty and busy, before rating); `fast_second` :24; `single_shot_order` :330; `one_head_per_provider` :832/:853 (`bar_tail`, `leadable`, `lighter`, `spare`); `lead_reasons` :604/:639 (**"real p95 X s over the Y s head bound"**); `marked.py:264`/`:303` (lead lane order, slow free links) |
| R3 | `evidence.py:239` `timebox` (written by `writer.py:492` `box_head`) | Box shares come from `ttft_over` (else `over`) at grid 45/50/55/60 (`settings.py:99`), plus box cuts already made. Applies only when raw p95 > bound, or a box is held (held only where bound <= 60) | Shortest T with T <= bound, p50 x 4 <= T (`TIMEBOX_PACE_RATIO`), cut share <= 15 % (`timebox_max_cut_share`, tier may override), step = T+10 when the share is over 5 %, else min(p95, T), and step <= bound | Not an admission. It is a construction whose step p95 R1 and R2 read in place of the raw p95 |
| R4 | `ordering.py:227` `measured_p95` / `:237` `p95_rank` | Box read through `timebox(item, pol)`: **no bound (standard 60), no lane**. Raw p95 when `pol` is None | Ranking by speed, not a bound | `head_order` speed-first key (`code`), `stability.clearly_faster` :297, `one_head_per_provider` stalled :817 (raw) |

### 1c. The same question answered from weaker evidence

| # | Rule | Metric | Threshold | Effect |
|---|---|---|---|---|
| P1 | `chain.py:341-387` | The probe: catalogue `probe_slow` (`model-catalog:614`), this run's `_slow` (`chain.py:88`, probe timeout 30 s), or probe latency > local yardstick (45 s or the floor's latency). Skipped when `patient` (bound > 120) | Binary | `_unproven` (+8 `lead_penalty` :524). `lead_reasons` :626 prints **"did not answer the probe in time"**. A single probe outranks thousands of measured calls |
| P2 | `chain.py:346-354` `over_budget` | Bench seconds per solved task (`stores.step_seconds` :42) | > max(`patience_for` :55, i.e. tier `max_step_seconds` or `DEFAULT_PATIENCE[want]` 45/15/3/10 (`settings.py:20`), `tail_step_seconds` 40) | `_over_budget` and `_unproven` (+8) |
| P3 | `ordering.py:663` `smart_first`, `:690` `quick_enough` | Bench seconds (else bench-big latency) | <= `patience_for` | Keeps the route out of the "smarter first" lift |
| P4 | `scoring.py:199` speed measure | `probe_slow` gives speed 0 | A continuous score, not a bound | Out of scope (the same probe-over-traffic defect; noted in §7) |

### 1d. Different questions that stay separate (the tolerance must not touch them)

| # | Rule | Why it is a different question |
|---|---|---|
| D1 | `latency_plan.py:211` `slow_verdict` (adapt `slow` mark, read by `slow_tail` through `ADAPT_SLOW`) | Compares the route with itself: p90 of the last 30 min > 2x its own 24 h median and > its own 24 h p90, or 2 timeouts in 90 min. It answers "degrading now", not "fast enough for this lane" |
| D2 | `evidence.py:306` `late_routes` | Failure class (timeouts, 408, 504). A p95 of successes cannot see calls that never answered. It stays an override (debt = infinity), folded into the one function |
| D3 | `lane_roles.py:336` `head_timeout`, `:328` `chain_budget`, `:319` `first_token_budget`, `latency_plan.py:123` `ceiling_for`, `chain_deadline` | The enforced clock: row timeouts and the lane's wall clock. The tolerance never moves a timeout |
| D4 | `ordering.py:86/:128` `expected_wait` / `same_speed` (LATENCY_TIE_SHARE 0.2), `stability.py:297` `clearly_faster` (`speed_margin`) | Compare two routes with each other, not a route with a bound |

## 2. The owner's cases on live data

All values are from the gateway's `reliability.json` as of 2026-10-31T02:45Z. The ratio is the read p95 over the lane bound.

| Route | Lane, bound | n | p50 / p90 / p95 | Ratio | What decides today |
|---|---|---|---|---|---|
| nim nemotron-3.5-super-vl-120b | interactive 25 | 2840 | 3.3 / 15.4 / 28.0 | **1.12** | R1/R2 (bound) **and** P1 (catalogue probe slow, +8 penalty) |
| openrouter nemotron-3.5-super-vl:free | interactive 25 | 421 | 6.6 / 42.3 / 67.9 | 2.72 | R1. Far over |
| nim step-5-preview | code 60 / strong, reasoning 120 | 1026 | 56.0 / 175.2 / 218.7 | 3.65 / 1.82 (p50 leg 0.93) | R1. Far over; no box (p50 x 4 = 224 > 60) |
| nim deepseek-v4.1-flash | strong 120 | 24 | 147.0 / 177.9 / 185.5 | 1.55, p50 leg 2.45 | R1 (both legs). Far over |
| hetzner Qwen/Qwen3.8-27B | strong 120 (and code 60) | 3999 | 11.1 / 82.6 / 130.6 | raw 1.09, **read 0.38** | R3 time-box at 45 s |

### 2.1 Why Qwen3.8-27B passes on `strong`

`timebox(bound=120, lane="strong")` runs because the raw p95 is over the bound (130.6 > 120). At T = 45:

* The pace check passes: p50 x 4 = 44.4 <= 45. This is close: the 45 s box exists only while p50 stays under 11.25 s; past
  that it moves to the 50 s box.
* The cut share is (ttft_over[45] = 42, plus 61 earlier box cuts) / (3999 + 61) = 2.5 %. That is under the 15 % limit and
  under 5 %, so step = min(130.6, 45) = 45 <= 120.

`over_lane_bound` reads 45. `tail_of` reads the same box (no tier override on `strong`). `lead_reasons` recomputes it with
the lane. **The rules agree for this route today.** `writer.box_head` writes the head row's timeout as 45, under the lane's
120 s head timeout.

Spend-log context (daily, 10-23 to 10-31): this route answered after 120 s on 4.5–11.7 % of calls. The box cuts only the
calls with no first token by 45 s (2.5 %).

### 2.2 nemotron on `interactive`: three rules stack

* **P1, the probe.** Catalogue `probe_slow` gives `_unproven` and penalty 8 against `gemini-3.6-flash`'s 0. The plan says
  "gemini-3.6-flash leads - nemotron ... had reached the head with a lower rating or none (penalty 8 against 0)".
* **R1, the bound.** 28 > 25.
* **`expected_wait`, the ranking.** Even with both lifted, the lane is ranked by wait. gemini is 0.91 x 10.1 + 0.09 x 25 =
  11.4 s; nemotron is 0.98 x 15.4 + 0.02 x 25 = 15.6 s. The difference (4.2 s) is outside the tie band
  (max(2, 0.2 x 11.4) = 2.3 s).

**Standby slot.** In the 01:54 run (mistral still paused) `fast_second` handed `-fb1` and the standby to
`command-a-03-2025`. That route has **no latency on record** and is rated 40.2 under the 51.6 floor; it won because an
unknown tail counts as 0 while a measured 12 %-over tail counts as 1. In the 02:01 run another link was "as fit", so nemotron
kept `-fb1`.

**Drift.** The route's 3-day p95 over the last 12 windows was 75.9, 79.5, 105.6, 34.2, 20.8 (n = 35), 38.3, 38.5, 40.4,
39.3, 29.2, 28.8 and 28.3 s. It is inside a 20 % band (<= 30 s) only in the last three windows, and inside a 10 % band in none.

### 2.3 Where "slower than this lane's N s bound" comes from

It comes from `ordering.py:316` (`floor_reason`), worded on R1. The "head bound" lines in the plan come from `fast_second`
(:37, :41), `single_shot_order` (:344-346), `one_head_per_provider` (:819, :833) and `lead_reasons` (:639), all worded on R2.
`writer.py:503` words the box.

### 2.4 Measurement resolution: what the data can tell apart

**Sampling error.** One-sided 95 % sampling error of a 3-day p95, using a lognormal from p50, p95 and n
(`u = exp(1.645 x 2.116 x sigma / sqrt(n)) - 1`, `sigma = ln(p95/p50)/1.645`):

* 7.5–9.4 % for every route with 700 or more calls (north-mini 7.5, Qwen x2 8.6, nemotron-nim 8.9, nemotron-ultra 9.0,
  stepfun 9.4).
* 17–27 % for routes with 388–645 calls.
* 35 % and more under 50 calls.

**Window drift.** The same route's 3-day p95 moves between adjacent windows:

* By 1–15 % while its load is steady: nemotron-nim 29.2 / 28.8 / 28.3; Qwen/Qwen3.8-27B 129.9–140.2.
* By 30–100 % on a load shift: stepfun 119.5 → 148.7 → 253.1 between 10-22 and 10-24; argon 24.9 → 31.3 within hours, at
  n of about 50.

**Consequence.** A band under about 10 % sits inside the noise of even the best-measured route, so it would flap on noise.
No band can absorb the drift; that is what the dwell is for (§5).

### 2.5 Places where the rules disagree (found while making the inventory)

1. R2 reads the box without the lane (`_slow_by_p95` calls `timebox(item, pol, bound=bound)`). R1 passes `lane=name`. A tier
   override (`plan: timebox_max_cut_share: 0` is live) is therefore honoured by R1 and ignored by R2. Today this has no
   effect: plan's bound is 300, and no route has p95 > 300 with p50 <= 15.
2. The p50 leg is in R1 only. A route with p50 > 120 s and p95 < 300 s is blocked from leading `plan` and `review`, yet
   counts as "inside the bound" for `tail_of` on `lead`, `review-static` and `arbiter`. deepseek-v4.1-flash (p50 147) is
   such a route. In the replay, unifying the legs removed one `lead` log line ("minimax stays in place of deepseek"); the
   chain did not change.
3. R4 boxes at the standard 60 s bound on every lane. `measured_p95` is lane-blind.
4. P1/P2/P3 outrank measured traffic. One probe or a 4-task bench beats 2,840 calls.
5. An unknown latency counts as tail 0, so it reads as faster than a measured route just over the bound (`fast_second`,
   §2.2).

## 3. The proposed single rule

### 3.1 Formula (one function, `modelplan/evidence.py`, level 2, beside `timebox`)

```
read_p95(item, pol, bound, lane)       # one reading of a route's speed for a lane, or None
    row = latency_record(item); None when n < LATENCY_MIN_CALLS
    box = timebox(item, pol, bound=bound, lane=lane)     # unchanged construction, ALWAYS with bound and lane
    return box.p95 if box else row.p95

speed_debt(item, pol, bound, lane)     # 0 inside, (0, 1] in the band, > 1 over
    if bound in (None, 0, inf) or read_p95 is None:  return 0          # unknown latency: as today
    if route is late (late_routes) and bound <= LINK_TIMEOUT_SECONDS: return inf
    excess = read_p95 / bound - 1
    if bound > head_p95_limit(pol):                                     # the p50 leg, now in ONE place
        excess = max(excess, p50 / min(bound / 2, LINK_TIMEOUT_SECONDS) - 1)
    tol = bound_tolerance(pol)                                          # policy `bound_tolerance`, default 0.2
    return 0 if excess <= 0 else (excess / tol if tol > 0 else inf)
```

### 3.2 Every consumer reads it

* **R1** `over_lane_bound(item, name, pol)` = `speed_debt(item, pol, lane_head_bound(name, pol), name) > 1`.
* **R2** `slow_tail(item, pol, bound, lane)` takes the max of the adapt mark (D1, unchanged) and the bound class:
  * 0 when debt <= 1;
  * 1 when read_p95 <= max(LINK, bound) x (1 + tol);
  * 2 otherwise.

  `tail_of` passes the lane.
* **Proportional penalty in `head_order`'s key.** The rating term becomes
  `rating - TIE_WINDOW x min(debt, 1)`. The pool filter (within `TIE_WINDOW` of the best raw rating) still uses the raw
  rating, so rating stays primary:
  * The penalty is at most one tie window, the same width inside which evidence already decides. It can never lift a
    route over one rated more than `TIE_WINDOW` higher.
  * At 2 % over the bound (debt 0.1 at tol 0.2) a route gives up 0.5 points; at the band's edge it gives up 5.
  * On `code` (speed first) and `interactive` (wait first) speed is already in the key ahead of the rating, so the term
    only matters on quality-ranked lanes (`strong`, `reasoning`, `review`, `plan`).
* **R4** `measured_p95(item, pol, name)` = `read_p95(item, pol, lane_head_bound(name, pol), name)`. It becomes lane-aware.
* **Evidence precedence.** When the route has n >= `LATENCY_MIN_CALLS`, the P1 probe legs (`_slow`, `probe_slow`,
  `latency > local_ms`) are not read in `chain.py`, and `quick_enough` is `speed_debt(lane) <= 1`. The probe still decides
  for unmeasured routes: it is the only evidence there, and `patient` stays for them.
* **P2/P3 bench seconds: deleted** (see 3.4). The replay with them dropped for every route changes no chain (§4).

### 3.3 Policy knob and default

**The knob.** One top-level `bound_tolerance` in `providers.yaml` (`settings.BOUND_TOLERANCE = 0.2` when absent; 0 restores
today's strict bound; a negative or garbage value falls back to the default). No per-tier override: the owner said not
hand-tuned per lane, and the bound itself is already per lane. Document it in `policy/providers.example.yaml`.

**Why 0.2:**
1. It is above the sampling error of every well-measured head route (about 9 %), so the band does not flap on noise.
2. The owner's example needs more than 12 %.
3. The cost is bounded by the enforced head timeout, which does not move (§5).
4. The replay shows a small effect (§4).
5. 0.15 is a defensible alternative. It admits the owner's case (1.12) and gives a slightly smaller worst case; the reviewer
   should pick.

**Considered and not recommended: a data-derived tolerance** `max(bound_tolerance, u95(n, p95/p50))`. It would widen the band
for thinly measured routes. Today it changes nothing at n >= 20 except admitting argon on some windows (n of about 50, read
24.9–43.2 against 25). It adds a distribution model, and it loosens exactly the routes we know least about. The uncertainty
that actually moves decisions is drift, not sampling (§2.4). `LATENCY_MIN_CALLS` stays the evidence-size gate.

### 3.4 What it deletes

* `ordering.py:157-165`: the inline p95/p50 comparisons and the late-routes leg of `over_lane_bound`. These move into
  `speed_debt`.
* `evidence.py:315-322`: `_slow_by_p95`'s own comparison and its lane-less box read.
* `ordering.py:637-639`: `lead_reasons`' own box recomputation. It reads `read_p95` instead.
* `ordering.py:690-695`: the bench leg of `quick_enough`, its `ceiling` and its `patience_for` call.
* `chain.py:346-354` (`over_budget`) and the `_over_budget` flag. This includes its texts at `ordering.py:623-624` and
  `chain.py:540-542`, and `settings.LANE_FLAGS`' `_over_budget`.
* `stores.step_seconds`, `stores.patience_for` and `settings.DEFAULT_PATIENCE`.
* The policy keys `tail_step_seconds` and tier `max_step_seconds` (also in `settings.DEFAULT_TIERS` :188/:197).
  **`litellm/model-value:72` reads `max_step_seconds`** for its report: update it or drop that column.
  * If the reviewer wants to keep bench patience for unmeasured routes, route it through the same `within(value, bound, pol)`
    instead. Do not keep a second comparison.

### 3.5 What does not change

* Every row timeout (`head_timeout`, the box seconds, `latency_plan` ceilings) and every chain budget.
* The time-box trigger (raw p95 > bound) and its construction (step <= bound, strict). A box is a cut, not a measurement.
  It is still preferred whenever it fits, because it makes the route faster.
* The adapt `slow` mark (D1), `head_failing`, the dwell (`plan_gate`), `expected_wait`, `clearly_faster`.

## 4. Read-only replay

**Method.**

* **Harness check.** `/usr/local/bin/model-plan --check --no-verify` and an unmodified copy of core `litellm/` in
  `/tmp/stb-proto` (`PYTHONPATH=. python3 model-plan --check --no-verify`) gave identical plans. The only differences were
  the 24 h served counters, which move between two runs a minute apart.
* **Prototype.** The patch was applied to the temp copy only. It implements §3.1/§3.2 with `STB_TOL` = tolerance and
  `STB_ONE` = evidence precedence: 1 = measured routes skip probe and bench, 2 = bench legs dropped for every route.
* **Past windows.** For the six past windows the latency table was rebuilt from the spend log with model-reliability's own
  SQL (3-day window, `startTime <= end`). It was written into a /tmp copy of reliability.json and read through
  `RELIABILITY_FILE`; everything else in those runs (quotas, served share, probes) is today's.
* **Tolerance 0.** With tolerance 0 the prototype equals the unmodified planner on every chain. The only difference is one
  `lead` log line, caused by the p50 leg now being in one place (§2.5 #2).

**Measured routes in or near a band** (n >= 20, ratio = read p95 / bound, box-aware):

| Route | interactive 25 | code 60 | strong / reasoning 120 |
|---|---|---|---|
| nemotron-3.5-super-vl-120b (nim) | **1.12** | 0.47 | 0.23 |
| Qwen/Qwen3.8-27B (hetzner) | 5.22 | 0.75 (box 45) | 0.38 (box 45) |
| Qwen3.8-27B (hetzner) | 6.72 | 0.92 (box 55) | 0.46 (box 55) |
| minimax-m3.1-flash (vercel) | 2.49 | 1.00 (box 50) | 0.52 |
| nemotron-3.5-super-vl:free (openrouter) | 2.72 | 0.92 (box 45) | 0.57 |
| flint-v1.0:free (n 55) | 5.00 | 2.08 | **1.04** (rejected by its probe: HTTP 503) |
| gemini-4-argon (n 48) | 1.00 | 0.41 | 0.21 |
| step-5-preview (nim) | 8.75 | 3.65 | 1.82 |
| deepseek-v4.1-flash (nim, n 24) | 7.42 | 3.09 | 1.55 (p50 leg 2.45) |

**Membership, place and admission by tolerance** (14 lanes; "may lead" is the plan's "providers with a head that passes"):

| Latency window ending | Tol 0 | 10 % | 20 % | 10 %, evidence precedence | 20 %, evidence precedence |
|---|---|---|---|---|---|
| now (10-31 02:45Z) | baseline | no change | no change in chains; the "-fb1 nemotron over the 25 s bound" note goes | no change in chains; `reasoning` may lead: + nim | no change in chains; `reasoning` + nim; **`interactive` may lead: google → google, nim** |
| 10-30 12:00 | baseline | no change | no change | `reasoning` + nim | `reasoning` + nim; `interactive` + nim |
| 10-29 00:00 | baseline | no change | no change | `reasoning` + nim | `reasoning` + nim; `interactive` + nim |
| 10-27 00:00 | baseline | no change | no change | no change | no change |
| 10-25 00:00 | baseline | no change | no change | no change | no change |
| 10-23 00:00 | baseline | no change | no change | no change | no change |
| 10-21 00:00 | baseline | no change | no change | no change | no change |

**Heads in every variant of the current window** (unchanged): code Qwen/Qwen3.8-27B@hetzner (boxed 45), strong
Qwen/Qwen3.8-27B@hetzner (boxed 45), reasoning nemotron-3.5-super-vl:free@openrouter, review gemini-3.6-flash, plan
Qwen3.6-35B-A3B-FP8@hetzner, interactive gemini-3.6-flash.

**Heads in past windows** (they differ by window, never by tolerance):

* strong was step-5-preview on 10-21 (raw p95 106.8 s, inside the bound) and on 10-23 (raw p95 148.7 s, 1.24x, led
  **boxed at 50 s**, step p95 50 s). It was Qwen afterwards.
* code was gemini-3.5-flash-lite on 10-25 and 10-27.

**Dropping the bench legs** for every route (`STB_ONE=2`) adds no change beyond `STB_ONE=1`.

**Reading.**

* A tolerance alone changes nothing that runs. With evidence precedence, the planner stops calling nim's nemotron
  "unproven" on `reasoning`, and at 20 % it is admissible on `interactive`. It is not the head there; it is already
  `-fb1`.
* The proportional penalty was never exercised: no quality-ranked lane had an in-band route inside a tie window of the best.
* Where a route is 10–25 % over a room lane's bound, the time-box already admits it whenever its tail can be boxed:
  step-5-preview on `strong` 10-23, Qwen today, minimax and nemotron:free on `code` today. The band adds a decision only for
  a route that cannot be boxed: the lanes that hurry (`interactive`, where the grid never fits), or a route whose own p50 is
  slow (p50 x 4 > 60 s).

## 5. Risks

* **Room wall time per step.**
  * A head in the band is still cut at the lane's unchanged head timeout. The extra cost is the extra share of calls that
    reach the cut, times that cut.
  * `strong`: a hypothetical unboxable head at debt 1 (p95 144) answers after 120 s on about 7–8 % of calls, against 5 % for
    a head at exactly 120. That is about 3 points x 120 s, or 3–4 s per step on average, which is 5–7 min over a 100-step
    room. On today's data every such route is boxable, so the box (45–60 s) cuts first.
  * `interactive`: nemotron-nim answered after 25 s on 4.3–11 % of calls per day (10-24 to 10-30), against at most 5 % at the
    bound. That is up to +6 points x 25 s, about 1.5 s per call, inside a 50 s chain.
  * The cut is "no content yet" (`stream_deadline`) and nemotron's first-token p95 is 17.6 s, so its real cut share is below
    5 %. The bound compares the whole-call p95, which is pessimistic for streamed calls.
* **Time-box.** It is unchanged and still preferred: a route in the band whose tail can be boxed is still boxed (trigger at
  the raw bound). The grid (45–60) never fits `interactive` (25), so there the head timeout is the only cut. Fragility to
  watch: on `strong` and `code` the 45 s box exists only while p50 <= 11.25 s.
* **chain_budget 270 (`strong` = 120 head + 120 link + 30).** Unchanged: no timeout moves, and a head in the band costs at
  most the same 120 s as today's head at the bound. `interactive`'s 50 s budget (25 + 25) is likewise unchanged.
* **Flapping.** No new hysteresis.
  * `within_bound` evicts a live head only at debt > 1. Once evicted it comes back only through `clearly_better` (rating
    margin 5) after the new head's 24 h tenure (`keep_head_tenure`), so this source gives at most one flip a day.
  * A live head inside the band is kept: today any excess would evict it at the next run.
* **Degradation lag.** The 3-day window trails a load shift, so a band keeps a degrading route admitted somewhat longer.
  step-5-preview on `strong` read 0.99 (window to 10-22), then 1.24 raw but boxed at 50 s (10-23), then 2.1 and unboxable
  (10-24). The box, not a band, carried it through 10-23; a band would do the same for a route that cannot be boxed. The fast
  paths stay as they are: the adapt `slow` mark (30-min window, relative to the route's own median) and `head_failing`.
* **Metric mismatch, out of scope.** The bound compares a whole-call p95 measured across all lanes (prompt sizes differ:
  interactive 25k window, rooms 70k) with a per-lane cut on time to first content. This is a separate task; see §7.
* **Tests that pin the strict bound.** Fixtures sitting 0–20 % over a bound will flip at the 0.2 default. Pin
  `bound_tolerance: 0` where a test is about the strict edge, and add band cases (§6).

## 6. Test plan

Core tests are plain scripts in `tests/*.py`. Run them only on a CT 109 test slot copy of the core branch, never in
WSL/Windows. Iterate narrowly (`python3 tests/<script>.py`); the operator runs the full suite once per batch.

**New `tests/soft-time-bounds.py`** (fixture catalogue and reliability, as in `interactive-lane.py`):

1. **`speed_debt`.**
   * inside → 0; 1.1x at tol 0.2 → 0.5; 1.25x → over 1; tol 0 and over → infinity; n < 20 → 0;
   * a boxed route reads the box step p95;
   * the p50 leg applies on 120 s and 300 s lanes and not on 60 s lanes;
   * a late route on a bound <= 120 → infinity.
2. **R1 and R2 agree.** For every fixture route x lane, `over_lane_bound` is true exactly when `tail_of >= 1`, with no
   adapt mark. The tier `timebox_max_cut_share: 0` case is read the same way by both.
3. **Proportional penalty.** Two routes within `TIE_WINDOW`; the in-band one is rated +3. It leads at debt < 0.6 and not at
   0.6 or more. A route rated more than `TIE_WINDOW` higher is never passed by an in-bound one.
4. **Evidence precedence.** `probe_slow` with n >= 20 and inside the bound gives no `_unproven` and lead penalty 0. With
   n < 20 it gives `_unproven` as today.
5. **`interactive`.** A nemotron-like route (n 2840, 3.3 / 15.4 / 28.0) is admitted at 0.2 and not at 0.1. A gemini-like
   route (2.1 / 10.1 / 11.0, 91 %) still leads by expected wait. `fast_second` does not hand `-fb1` to an unmeasured route
   over an in-band measured one.
6. **`strong`.**
   * The Qwen-like box case is unchanged (box 45, step 45).
   * stepfun-like (56 / 175 / 219) and deepseek-like (147 / 178 / 185.5, n 24) routes stay blocked at 0.2.
   * `within_bound` keeps an in-band live head and evicts one at debt > 1.
7. **Policy.** No `bound_tolerance` gives 0.2; a negative or non-numeric value gives the default; 0 gives today's behaviour
   (re-run the replay's tol-0 equivalence as an assertion on fixtures).
8. **Deleted rules leave no reader.** grep `step_seconds`, `patience_for`, `max_step_seconds`, `tail_step_seconds`,
   `_over_budget` (`tests/state-flows-match-the-code.py` style).

**Existing scripts to re-run, and update where they pin the strict edge:** `interactive-lane.py`,
`strong-speed-bound-over-apart.py`, `lane-heads-capacity-bound-apart.py`, `model-plan-selection.py`, `head-tenure.py`,
`head-failing.py`, `keep-apart-peer-outside-chain.py`, `hung-head-first-token.py`, `held-fallback-takes-no-head-slot.py`,
`hold-member-identity.py`, `lane-floors-published.py`, `lane-needs-by-role.py`, `review-lane-overall.py`, `ttft-latency.py`.

**Live acceptance before and after install** (read-only `model-plan --check --no-verify` on CT 104):

* Expect zero chain diffs on today's data.
* Expect "may lead" diffs only on `reasoning` (+nim) and `interactive` (+nim).
* Expect "did not answer the probe in time" to be gone for routes with n >= 20.

## 7. Open questions and follow-ups for the reviewer

1. Default 0.2 or 0.15. Both admit the owner's case; 0.2 sits clearly above the measured sampling error.
2. Delete the bench "patience" rules outright (recommended; the replay shows no effect), or route them through the same
   `within()` for unmeasured routes.
3. A separate task (not this design): the bound compares a cross-lane whole-call p95 with a per-lane cut on first content.
   A per-lane, time-to-first-content p95 (`model-reliability` already has `ttft`) may be the right metric for lanes that
   hurry.
4. A separate task: the `scoring` speed measure also lets `probe_slow` (one call) zero out a route with thousands of
   measured calls (P4).

## Appendix: how the numbers were produced

* All runs were on CT 104. Temp files were in `/tmp/stb`, and the temp planner copy in `/tmp/stb-proto` was patched only
  there. Both were deleted afterwards.
* The spend-log queries ran with `default_transaction_read_only=on`. They covered: per-route daily n, p50 and p95 with the
  share over 25/27.5/30/60/66/72/120/132/144 s for 14 days; the rolling 3-day p95 for the last 12 windows; and
  model-reliability's latency SQL re-anchored at six past window ends.
* The live config, stores and policy were not written; only `--check --no-verify` was run.
