# PLAN: the `code` lane is ranked by a coding rating and our own outcomes

Status: design only, 2026-10-07. Nothing here is implemented.

## Owner decision (2026-10-07)

The owner asked whether `code` should be equated with `reasoning` and `review`, since a weaker coder that follows instructions and takes corrections should manage the code lane. Decision:

- `code` is ranked by a CODING rating plus our own measured room outcomes.
- The `code` floor comes from our data (the share of merged rooms per model).
- The minimum window for any lane a room can run on is our measured step.
- `review` and `reasoning` stay on the general rating, with a higher floor.

Standing rules: universal and self-configuring from data on a fresh install; no provider or model names in code conditionals; light code; one source of truth; a replacement deletes what it replaces.

## 0. What the code does today (verified)

- `DEFAULT_CATEGORY` already says `code: coding`, `review: coding`, `reasoning: agentic` (`devtools-stacks/litellm/model-plan:283-297`).
- `providers.yaml` overrides it. The `code` tier sets `rating_category: agentic` and `min_quality: 55` (the planner printed floor 60), `request_tokens: 70000` (`devtools-stacks/litellm/providers.yaml:159-182`). So today `code` is judged on the agentic scale, the same as review and reasoning.
- The head of `code` on 104 is `glm-5.3`: coding 60.7, agentic 77.5, overall 70.0. Second is `nemotron-3-super-120b-a12b`: coding 40.9, agentic **11.2**, overall 53.4. The "11" the owner quotes is the agentic score of a model that is mediocre on coding (40.9) and was nevertheless its own `code` fallback. The agentic scale is the wrong ruler for this lane.
- `published_rating` / `rating_of` (`model-plan:3116`, `:652`) already handle any `rating_category`: the imputed discount is 0.85, and the fallback is `overall` when the category is missing. `rating_match.py` already lists `coding` in `SCORED` (`:46-47`). Switching the category is therefore a config deletion, not new matching code.
- Floor and ranking sit in the same constants: `quality_class` (`:3130`), `below_floor_head` (`:3354`), `head_order` (`:3290`). A model under `min_quality` may lead only when nothing clearing it can (`slow_over_weak`).

## 1. Coding ratings: sources, coverage, matching

Live on 104 (`/etc/litellm/quality-index.json`, 857 rows; `model-catalog.json`, 1315 deployments):

| field | rows | note |
|---|---|---|
| `overall` | 769 | |
| `coding` | 665 | **330 of them imputed** (fitted from other benchmarks, discounted 0.85) |
| `agentic` | 389 | |
| `evalplus` | 122 | HumanEval+ percent, a different scale (e.g. Qwen2.5-Coder-32B = 82.1); not comparable, not used by the planner |

The 55 deployments the gateway actually routes (the `model_list` of `config.yaml`):

- `coding` is present on 44, of which 3 are imputed.
- `agentic` is present on 42, of which 8 are imputed.
- `overall` is present on 45; 2 deployments have no catalogue row at all.

Coding is therefore the best-covered specific rating for what we route, and less imputed than agentic.

Scale warning. BenchLM's coding scale is harsh for small coders:

| model | coding | note |
|---|---|---|
| `qwen2.5coder32binstruct` | 20.0 | imputed |
| `qwen3coder480ba35b` | 41.9 | |
| `qwen3codernext` | 39.9 | |
| `glm-5.3` | 60.7 | |

A fixed `min_quality: 55` on `coding` would exclude every small coder. That is the owner's point, and it is why the floor must come from data (section 2c), not from a constant.

Changes in matching: none.

- `code` tier: delete `rating_category: agentic`. The default `coding` applies.
- `review` / `reasoning` tiers: `rating_category: overall` (the general rating, section 4).
- Deployments with no coding score fall back to `overall`, as `published_rating` already does. A deployment with neither is `quality_class` 2 (unrated) and is covered by the cold-start rule.
- `quality-index-build` stays as it is.

## 2. Our outcomes become a per-model signal

### 2a. What exists

`host-scripts/model-outcomes` is live on 109 (timer every 3 h; last run 17 min before measurement). It reads goal records (`/opt/stacks/oh-telegram/data/run-snapshots/*.goal.json`) and the spend log per room key. It writes `/var/lib/review-server/model-outcomes.json`, per model: `n`, `merged`, `success_rate`, `merged_rate_wilson_lb`, `error/partial/empty/escalated_rate`, `by_kind`.

Measured 2026-10-07 (30-day window, 73 rooms):

- 26 rooms are unattributed (36%).
- Attributed weight is about 47, and about 4 of it is merged: a fleet merge share of **~8%**.
- By model: nemotron-3-super 0.96 of 14.7 (6.5%), gemini-3.5-flash-lite 0.89 of 4.75, nemotron-nano-omni 0.87 of 0.94, gpt-oss-20b 0 of 12.1, glm-5.3-flash 0 of 6.
- `merged_tokens_median` for nemotron-3-super reads 31,412,045 against about 1M for the others. This looks like a unit bug and is checked in M1.

Today nothing reads it: `model-plan` has no reference to `model-outcomes`.

### 2b. Definition (per room, credited by tokens)

- Unit: a ROOM's terminal outcome, not a step. A step is not an outcome.
  - good = `merged`
  - bad = `partial`, `blocked`, `wrong-task`, `escalated` (handed over), `empty`, `error`
  - excluded = `infra_excluded` (a gateway outage is not the model's failure; `infra_fault.py`)
- Attribution: a room's outcome is split across the models that served it in proportion to **tokens** from the spend log. Tokens are counted only on aliases of the evaluated lane (`code`, `code-fb*`), so a review call is never credited as coding. Today `model-outcomes` weights by call count (header lines 38-55); change it to `prompt+completion` tokens. A room that rotated lane mid-way (`rotate_worker`) credits each model with the share it spent.
- Per model, over the window: `n` (weight in rooms) and `m` (merged weight).
- Window: the existing `MODEL_OUTCOMES_SINCE_DAYS` (30). No half-life; the window is the decay. A model that stops being used ages out of the evidence by itself.

### 2c. Combination and floor (no model names, no per-lane constants)

Pooled rate `q` = sum of `m` / sum of `n` over the lane's evaluated models (today about 0.08).

Shrunk rate per model: `r = (m + n0*q) / (n + n0)`, with `n0 = n_min = 3` room-weights (the minimum sample, also the prior weight).

Effective rating: `R_eff = R_ext * clamp(r/q, 1-S, 1+S)`, with one global span `S = 0.4`.

- `R_ext` is the coding rating (prior); `r/q` is the evidence.
- Cold start (no evidence): `n=0` gives `r=q` and a multiplier of 1, so the external rating alone decides.
- `S` bounds how far evidence can move a rating, so a lucky small sample cannot lift a 20 above a
  60. `S` is the only new tunable and is not per lane.

Floor (replaces `min_quality` for `code`):

1. `proven` = models with `n >= n_min` and `r >= q` (they merge at least the fleet rate).
2. If `|proven| >= 3`: `floor = quantile(floor_quantile, R_ext of proven)`.
   - `floor_quantile` is a tier field: `0` for `code` (the weakest proven model sets the bar).
   - With `0` the lane admits any coder with proven merges, whatever its external rating.
3. Otherwise (cold start): the reference set is the top half of the eligible pool by `R_ext`, and `floor = quantile(floor_quantile, R_ext of that set)`. For `code` that is the pool's median: self-configuring, and higher than the final data floor, so a fresh install starts cautious.
4. `floor` never exceeds the cold-start floor, so evidence can only admit weaker proven models, never price everyone out.

An unrated model with proven merges clears the floor through `r` (replaces the "proven but unrated" bypass in `eligible()` for this lane). An unrated model with no evidence is `quality_class` 2.

### 2d. Cross-host path (evidence lives on 109, the planner on 104)

- 104 has no MEGA mirror (`/mnt/mega*` absent). `litellm-usage-push` carries 104 to 109 only.
- Precedent for 104 reading 109: `model-score` shells out to the devtools host over ssh. The host is derived from `SK_MCP_URL` (`devtools-stacks/litellm/model-score:45-72`).
- Plan: `quota-replan.service` (every 5 min, on 104) fetches the file before planning, with a small `model-outcomes-pull` step that copies it to `/etc/litellm/model-outcomes.json`. It is a registered store read through `gateway_store`, with the same ssh derivation as `model-score`. Failure is ignored and a stale file only ages out (see "stale" below). The file has no secrets: only room ids and model ids.
- The planner reads one function `evidence(name)` returning `{model: (n, m)}`. Missing or older than 2x the window means `{}`, and the lane plans exactly as on a fresh install.

## 3. Minimum window for every lane a room can run on

Measured: `step-size.json` p50 44,644, p90 51,928 (8,898 calls, 48 h). The canvas SDK minimum is 16,384 (`LLMContextWindowTooSmallError`). The incident is `docs/TASKS/proposed/rig-canvas-2026-10-07-one-short-window-lane-blinds-every-room.md`. Today `fast` has `request_tokens: 6000`.

Rule (one function, in `quota_state`, next to `step_tokens`, `quota_state.py:231`):

`room_min_window = max(canvas_min_window, ceil(step_p90 * (1 + step_headroom)))`

- Policy: `canvas_min_window` (default 16384) and `step_headroom` (default 0.25).
- Today that is `max(16384, 64,910)`. This reproduces the 70,000 hand-set in the yaml, but now from the measured step: it follows the data up and down.
- Applies to every lane a room can run on: every lane that is not single-shot (`SINGLE_SHOT_LANES` / `STATIC_CHAT_TIERS`, `model-plan:1073`) and not on a one-completion `tool_calls: false` tier. `fast` is not exempt just because it is cheap.

Enforcement, two places, one number:

1. Planner admission. `request_tokens_for(tier, pol)` (`:2472`) returns `room_min_window` for room lanes. `eligible()` (`:2666`), `over_request_cap`, `local_window_fits` and the pin gate (`312bc37` (archive: «fix: a pin passes the gates of the lane it leads, and a pin that…»)) all already call it, so head, fallbacks, pins, twins and standby are covered by construction. The `request_tokens` yaml entries for room lanes and `LEAD_TIER` / `LAST_CHANCE_TIER` (`:1641`, `:1803`) are deleted.
2. Rung and route chooser. The planner writes `model_info.room_min_window` for every lane in `config.yaml`, next to the `max_input_tokens` the canvas already reads. Then:
   - `review-server` `first_rung` caller (`:1887-1899`) already fetches `/model/info`. Today it only checks that the lane name exists. It additionally requires `max_input_tokens >= room_min_window`.
   - `rigcore.lanes.usable_worker_lanes` (`lanes.py:410`) applies the same filter, so `pick_lane` cannot rotate onto a short lane.
   - `ladder.routed_lane` stays a pure parser. A scout's `lane: fast` is dropped with the reason "lane window X under room minimum Y", and the room starts on its default rung.

One source of truth: the planner computes the number, the gateway carries it, and the chooser reads what the canvas reads.

## 4. `review` and `reasoning` without a second code path

The three tiers share one planner path. They differ only by tier fields:

| tier | `rating_category` | `evidence` | `floor_quantile` |
|---|---|---|---|
| `code` | `coding` (default) | on (section 2c multiplier) | 0 |
| `review`, `reasoning` | `overall` | off (`R_eff = R_ext`) | 0.5 |

- `lane_floor(tier, rows, evidence)` is the only floor function. It replaces the `min_quality` constant for these three tiers (the field stays for tiers that keep a constant).
- `review` / `reasoning` floor: the median external rating of the same reference set (proven models by merged rooms, else the top half of the pool). The floor is "at least the typical model that works here" and is higher than the `code` floor by construction (quantile 0.5 vs 0).
- `evidence: off` skips the multiplier only; there is no second implementation.
- Review quality has its own signal in `model-outcomes` (`review` table, `approval_per_round`). Not used here (follow-up); the merged-room reference set is enough for the floor.

## 5. Migration (each step deletes what it replaces)

- **M1 attribution.** In `model-outcomes`, weight the split by tokens on the evaluated lane's aliases; find why 26 of 73 rooms are unattributed (spend-log window vs `room_keys` aliases) and why `merged_tokens_median` reads 31M. Deletes: the call-count share.
- **M2 carry.** `model-outcomes-pull` and the `gateway_store` entry, called from `quota-replan`; add it to `docs/research/2026-10-07-store-inventory.md`.
- **M3 planner signal.**
  - Add `evidence()`, `effective_rating`, `lane_floor` in a small module `outcome_rating.py` beside `rating_match.py`; `model-plan` calls it from `published_rating` / `quality_class`.
  - `providers.yaml` and `providers.example.yaml`: delete `rating_category: agentic` and `min_quality` on `code`, set `rating_category: overall` and `floor_quantile` on `review` / `reasoning`.
  - Deletes: the `code` use of `measured_agentic()` and the `floor <= 60` relief for this lane. Both remain for tiers that keep a constant floor.
- **M4 window.** Add `room_min_window` and `model_info.room_min_window`, the two chooser filters. Deletes: `request_tokens` entries for room lanes in the yaml, `LEAD_TIER` / `LAST_CHANCE_TIER` request constants, and the "6000 on fast is fine" assumption.
- **M5 docs.** Update the lane comments in `providers.yaml` (the rig-model-03 block, "do not raise this" is obsolete); one line in the rig skill.

Tests (run only in the 109/105 slots, not locally; max 2 agents):

- `tests/test_model_outcomes.py`: token weighting; a mid-room lane switch splits 70/30; an infra fault is excluded.
- New planner tests:
  - cold start gives multiplier 1 and the pool-median floor;
  - 3 proven models give the data floor;
  - an unrated proven model clears it;
  - a 2-room sample is bounded by `S`;
  - stale evidence equals no evidence;
  - the same input gives `review` a higher floor than `code`.
- Ladder / `review-server` tests: `lane: fast` is rejected with the stated reason; a lane with a window under the minimum is not in `usable_worker_lanes`; a pin on a short lane is refused.
- Existing `model-plan --check` fixtures: the window rule reproduces 70,000 at p90 51,928.

Live verification (read-only first):

- `model-plan --check` on 104 before and after. Expect the `code` head to stay `glm-5.3`-class, and the floor line to print its source ("data floor 41.0 from 4 proven models" or "cold start, pool median").
- `curl /model/info`: every room lane carries `room_min_window` and `max_input_tokens >= it`; no lane the canvas could load is under 16,384.
- Dry run of `first_rung` with a task front-mattered `lane: fast`: the default rung and the reason.
- Re-run after 24 h: the multiplier values for the models in section 2a are sane (nemotron-3-super `r/q` near 0.8, gpt-oss-20b clamped to 0.6).

## 6. Risks

- **Cold start.** A fresh install has no outcomes, so `r = q`, the multiplier is 1 and the floor is the pool median: the same behaviour as today, with a derived floor instead of a hand-set one. A tier the pool cannot fill (fewer than 3 eligible) falls back to the policy `min_quality`.
- **Small samples.** The fleet merge share is only about 8%, and the biggest model has 14.7 room weights. `n0 = 3` shrinkage plus the span `S` bound the effect. The "proven" set needs `n >= 3`, which only a handful of models reach in 30 days: expect the cold-start floor for the first weeks. State the sample size in the plan's output line.
- **Feedback loop.** A model only collects evidence when it serves. Mitigations:
  - evidence counts every position (fallbacks, `strong` rotation), not only heads;
  - the multiplier starts neutral for unseen models, so a new model is not punished;
  - the window ages a bad streak out in 30 days;
  - the plan output names models with `n < n_min` as "unproven" so the owner sees what has no data. Not solved: an unproven weak model that never leads never gets evidence. An explicit exploration slot is out of scope; file it if the owner wants it.
- **Confounding.** Merge share depends on task difficulty and on review. `strong` rooms take large tasks. The pooled `q` is per lane and the multiplier is relative (`r/q`); tasks are not stratified. `by_kind` in `model-outcomes` is available if this proves to matter.
- **Attribution loss.** 36% of rooms are unattributed today. M1 must measure and cut it before the planner trusts the file. Until then, the `evidence()` weight is simply smaller.
- **Stale or missing file.** Falls back to cold start. A planner must never fail on it.
- **Window rule is a plan input, not a guarantee.** A step p90 that grows lifts the minimum and can drop short-context models from every room lane. This is intended; the plan prints which models fell out and why.
- **Scale drift.** BenchLM revises coding scores, and 50% are imputed (330 of 665). The evidence multiplier corrects for this over time; the 0.85 discount stays.

## Independent review (2026-10-07, Opus, no prior context)

Reviewed at `b472fa6d` (archive: «docs: plan for ranking the code lane by coding rating and our own…») against the code at that commit and live data on 104/109 (read-only).

**Verdict: GO-with-changes.** The core move (judge `code` on `coding`, not `agentic`) is right, cheap and well
evidenced. The window rule uses the wrong number and enforces it in three places. The evidence multiplier is not
supported by the data yet. Ship a smaller first cut (see "What to cut").

### Facts checked

Confirmed live:
- quality-index: 857 rows; overall 769, coding 665 (330 imputed), agentic 389, evalplus 122.
- 55 unique routed deployments (129 `model_list` entries).
- glm-5.3 coding 60.7 / agentic 77.5 / overall 70.0; nemotron-3-super coding 40.9 / agentic 11.2 / overall 53.4.
- model-outcomes: 73 rooms, 26 unattributed, 47.0 attributed weight, 4.01 merged (8.5%). Per-model figures match,
  including nemotron-3-super `merged_tokens_median` 31,412,045.
- step-size: p50 44,640, p90 51,922, 8,913 calls.
- Spend-log retention is 30d (`config.yaml:956`), so the 30-day window is not cut short by the log.

Wrong or imprecise:
- "`min_quality: 55` (the planner printed floor 60)". The repo yaml says 60 (`providers.yaml:181`) and live says 55.
  The difference is `model-guard` rewriting the floor (`model-guard:116-117,1203-1304`). The plan never mentions
  this second floor controller. See must-change 3.
- `qwen3coder480ba35b` coding 41.9 is imputed too, so it is effectively 35.6. The coding column mixes sources: benchlm,
  artificial-analysis and lmarena-derived. glm-5.3 has AA coding 74.8 against benchlm 60.7. This is one blended scale,
  not "BenchLM's".
- `slow_over_weak` is not a symbol in `model-plan`. `usable_worker_lanes` is at `lanes.py:362`, not `:410`.
- "This reproduces the 70,000": it does not. `ceil(51,922*1.25)` is 64,903, which is under 70,000. 70,000 is not a
  step percentile. It is the condenser ceiling: 45k settings plus `FULL_PREFIX_EXTRA_TOKENS` 25k
  (`canvas-agent-profiles:62,143-147`; `model-plan:1639` says so).

### Must change

1. **The room window must cover the condenser ceiling, not p90 x 1.25.**
   - A room grows to the condenser trigger (70k for the full profiles) before it condenses.
   - The p90 is measured on traffic that the ceiling already censors, so it cannot set a bound below that ceiling.
   - A 65k-window model admitted under the plan's rule fails every room that reaches 65-70k.
   - Rule: `room_min_window = max(canvas_min_window, condenser_ceiling + output_reserve, measured_step)`. The condenser
     ceiling is read from the same settings `canvas-agent-profiles` applies, so it is still data and not hand-set.
2. **Enforce the window once, in the planner. Drop the chooser filters and `model_info.room_min_window`.**
   - The plan makes `fast` a room lane that the planner holds to the minimum (s.3 "fast is not exempt"). It also
     adds `review-server`/`lanes.py` filters that reject `lane: fast` for a short window. Those two cannot both
     matter: if the planner enforces the rule, the filters never fire. That is two places for one decision.
   - The real question is which lanes are room lanes. Today the scout routes small tasks to `fast`
     (`rigcore/scout.py:56`, `small_lane: "fast"`), while `fast` also serves short single prompts
     (6,000-cap routes on 104). Choose one:
     - (a) the scout's `small_lane` defaults to `""` (the default rung) and `fast` stays a short-prompt lane; or
     - (b) `fast` becomes a room lane and loses its 6k routes.
   - (a) is one line and keeps `fast` useful. Either way, the planner is the single enforcement point.
3. **Resolve the floor and the rating once per run, at `lane_tier()` (`model-plan:3055`), not in `quality_class`.**
   - `min_quality` is read by at least eight consumers:
     - `eligible` (`:2709-2766`)
     - `clears_strict_floor` (`:2903-2921`)
     - `quality_class` (`:3130-3135`)
     - `below_floor_head` (`:3354`)
     - `floor_reason` (`:3366`)
     - `may_lead` (`:4970`)
     - the chain cut (`:5473`)
     - LEAD (`:1914`)
   - Rating is computed by two functions, `rating_of` (`:656`) and `published_rating` (`:3116`).
   - The plan's M3 hooks only `published_rating`/`quality_class`. `eligible` and `clears_strict_floor` would then
     still judge against the yaml constant: the same lane would have two floors.
   - Compute the derived floor once, before any lane is planned, from a pool that has passed the hard gates only.
     Write it into the in-memory tier as `min_quality`. If the floor's reference pool is the floor-filtered eligible
     set, the computation is circular.
   - Also decide what happens to `model-guard`'s floor stepping (`LANES` `:93`, `set_floor` `:379`) for lanes with a
     derived floor. Either delete it there, or the guard keeps rewriting a number the planner no longer reads, or
     fights it. The same applies to `quality_relief` (10 points off the floor for free models, `:2712-2714`): a
     derived floor should not also get a hand-set relief.
4. **Do not delete `LEAD_TIER.request_tokens` (`model-plan:1801-1804`).** `lead` is a single-shot 80k lane, not a room
   lane. The room-window rule does not apply to it. `LAST_CHANCE_TIER` is a room lane and does follow the rule.
5. **Carry 109 to 104 over the existing hypervisor carrier, not over ssh from 104.**
   - `litellm-usage-push` runs on serv1. It already `pct pull`s and `pct push`es between 104 and 109. It states the
     design: the gateway "never reaches out; it is pulled from" (`host-scripts/litellm-usage-push:188`).
   - Add one reverse leg: `pct pull 109 /var/lib/review-server/model-outcomes.json`, then `pct push 104
     /etc/litellm/model-outcomes.json`.
   - Do not hang the fetch on `quota-replan`. It only runs `model-plan` when a provider is due back (docstring
     `:1-35`), and the planner also runs from `model-guard`, `model-repair` and by hand.
   - Fail-safe stays as planned: missing or stale means cold start. Use a staleness bound tied to the producer's
     cadence (about 24 h, said in the plan output), not 2x30 days.
6. **Fix attribution for rotated rooms before any rate is trusted.**
   - With tokens counted "only on the lane's aliases", a room that failed rounds on `code`, was rotated to `strong`
     (`rotate_worker`) and merged there credits the `code` models with merged weight they did not earn. The rotation
     itself is evidence that they failed.
   - Use the goal record's `model_switches`: a model the room was rotated off scores that room as not merged.
   - Also define the join key. model-outcomes keys by served `provider/model`, and the same model at two providers
     differs: nemotron-3-super is 0.065 on nim and 0.32 on openrouter. Join on the route key the planner already
     uses (`provider_map.route_prefix + id`, as `answer_evidence` does).
7. **The multiplier as specified is noise-driven. Do not ship it in M3.**
   - With `q` about 0.085 and `n0 = 3`, the prior is worth 0.26 of a merge. One merge in 3 room-weights gives
     `r/q` = 2.46, clamped to 1.4. That lifts a 45-rated coder to 63, above glm-5.3 (60.7). The "a 20 cannot pass a
     60" example hides the realistic case.
   - Today nemotron 0.96/14.7 against gpt-oss-20b 0/12.1 is not distinguishable (Fisher p about 0.5). Separating 8%
     from 16% at 80% power needs roughly 200 rooms per model. The rig produces about 73 rooms a month in total.
   - Through `hold_head`, a quality-class flip replaces the head at once (`clearly_better`, `:5696-5698`), bypassing
     the 5-point margin and `beaten_passes`. Every 3-hourly outcome refresh could move heads.
   - If kept for later: use `n0 = k/q` (prior worth k merges, data-derived), and gate the multiplier on
     `sum n >= N_min` fleet-wide.

### Should change

- Change `DEFAULT_CATEGORY` (`model-plan:283-298`): `review` and `reasoning` become `overall`. Delete the yaml
  `rating_category` overrides rather than adding new ones. A fresh install then gets the rule from code, with one
  source.
- `review`/`reasoning` floor: take a quantile of the hard-gated pool on `overall`. Do not use the "proven by merged
  code rooms" reference set: that is the code lane's evidence judging a different capability.
- "proven = r >= q" is a knife-edge on a noisy rate. Membership flips as `q` moves, and with `floor_quantile 0` a
  single member sets the floor. A count rule is stable and readable: merged weight >= 1 on this lane inside the
  window.
- Weight by calls on the lane's aliases (as today, restricted to the lane), not tokens. Tokens over-weight the late,
  long-context part of a room and add no robustness.
- Count tasks, not rooms. `room-outcome-audit` re-dispatches empty rooms and ladders retry the same task, so one hard
  task can count several times against whichever models served it.

### What to cut (first cut that gets most of the value)

1. `code` and `review`/`reasoning`: switch the categories (a config deletion plus a `DEFAULT_CATEGORY` edit). This
   alone fixes the "11.2 agentic" problem.
2. `code` floor: a pool quantile of `coding` over the hard-gated pool. Also: a model with merged weight >= 1 on `code`
   in 30 days is admitted to the chain. It does not jump the head order.
   - This is "from our data", it works with 4 merges, and it cannot oscillate faster than merges age out.
   - It does not need `q`, `n0`, `S`, `proven` or quantile machinery.
3. Window: planner only, condenser-ceiling rule, plus the scout `small_lane` fix.
4. M1 attribution fixes and the reverse carry leg. Print the evidence beside each candidate in `--check` so the owner
   sees it.
5. Defer the `R_eff` multiplier and `outcome_rating.py` until the fleet has enough attributed rooms. Also defer the
   `model_info.room_min_window` field and both chooser filters.
