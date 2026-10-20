# Review: gateway no-stall design (P1-P4)

Reviewed: `docs/research/2026-10-04-gateway-no-stall-design.md` and the four task files
`docs/TASKS/proposed/rig-model-2026-10-04-gateway-p1..p4-*`. Independent reviewer, no part in the design.
Everything below was re-measured read-only on 2026-10-04 at about 11:20 EEST: the spend log on CT 104
(`su postgres -c "psql -d litellm"`), the litellm journal, the installed litellm 1.99.0 source
(`/root/.local/share/uv/tools/litellm/lib/python3.12/site-packages/litellm`), the live
`/etc/litellm/config.yaml`, and the running `agent-canvas` container on CT 109. Nothing was written on any host
except a temporary SQL file in CT 104's `/tmp`, which was removed in the same command. No key or token appears
here.

The spend-log window is the design's own: `"startTime"` between 2026-10-03 08:00 and 2026-10-04 08:00 UTC. The
journal window is 2026-10-03 11:00 to 2026-10-04 11:00 EEST.

## Verdict

| Piece | Verdict | One-line reason |
|---|---|---|
| P2 `lane_wait` | **build, changed** (first) | The idea is right. The seam as written is wrong: `async_function_with_fallbacks` is re-entered on every fallback hop, so the wait would fire mid-chain. |
| P4 test + metrics | **build, changed** (with P2) | Tier 1b, against the real Router, is the part that matters. Stand-ins would have missed both seam bugs found here. Metric 1 counts the wrong thing. |
| P1 `pace_gate` | **drop as designed**. Build a small reactive version inside `quota_gate` only if the P4 numbers ask for it. | The flood was a planner artefact: one throttled model sat at the head of four lanes, and that is already fixed (2.3% caller 429s since 10:06). The token bucket needs a rate nobody knows (r0 = 3 is below the 7.75/min that was sustained for a whole hour), a new wrap on the hottest path, and an exclusion/re-pick loop. |
| P3 `lane_adapt` | **drop as a runtime overlay**. Rebuild it as a `model-plan` change. | Its reorder seam is not on the normal fallback path, so it would do nothing. Its timeout wrap order is backwards. `model-plan` already demotes slow routes by measured p95 (`slow_tail`, `fast_second`), so this would be a second order mechanism and a second state file. |

Callbacks in `litellm_settings.callbacks` today: **9** (`lead_gate`, `last_chance_gate`, `strip_thinking`,
`rpm_gate`, `cooldown_bound`, `local_window`, `stream_deadline`, `chain_deadline`, `quota_gate`).

- The design as written ends with **11**: rpm_gate goes, lane_wait, pace_gate and lane_adapt come in. It also adds
  4 new class-level Router wraps: `async_function_with_fallbacks`, `async_get_available_deployment`, a second
  `_get_timeout`, and `_get_fallback_model_group_from_fallbacks`.
- This review's version ends with **9**: rpm_gate goes, lane_wait comes in, and pacing (if ever needed) is a few
  lines in `quota_gate`. It adds **1** Router wrap.

## 1. Claims checked

| # | Claim in the design | Result | Evidence |
|---|---|---|---|
| 1 | NIM throttles per model, not per key | **Verified, and stronger than stated** | See below the table. |
| 1a | "193 429s on other NIM models", "3,901 of 7,510 NIM attempts failed" | **Refuted** | See below the table. |
| 2 | Native `rpm` filters rather than queues | **Verified** | `router.py:10802-10805`: a deployment at or over its `rpm` goes into `invalid_model_indices`, then `continue`. When every deployment is invalid, a `RouterRateLimitErrorBasic` is raised (`:10861`). The same holds for `optional_pre_call_checks: enforce_model_rate_limits` (`model_rate_limit_check.py:280`: it raises `RateLimitError`). Nothing queues. |
| 3 | rpm_gate "never produced a successful wait" (27 "stayed saturated" lines) | **Refuted** | Same journal window: **21** lines read `rpm_gate: reasoning was saturated, <room> waited N ms and got budget` (waits of 6.8-24.9 s). **6** lines read "stayed saturated ... falls through". The design's 27 is the sum of both. The conclusion still holds, for a different reason: 27 engagements out of thousands of completions. Since the 10:06 restart its own summary line reads "500 eligible, 0 waited". |
| 4 | 30,986 "No deployments" lines against ~11,094 requests | **Counts verified, meaning refuted** | See below the table. |
| 5 | Failure rows have zero duration | **Verified** | Window: 8,508 failure rows, 8,431 with `endTime = startTime`, max 0.001 s. 6,578 success rows, none zero, max 249.7 s. The 35 NIM Timeout rows are also zero, so the zero is a property of the logging, as the design says. |
| 6 | "Try again in 60 seconds" is the configured cooldown, not the time remaining | **Verified** | `cooldown_cache.py:180-197`: `get_min_cooldown` returns the smallest `cooldown_time` *duration* (or the default). |
| 7 | `allowed_fails_policy` gives 12 instant 429s per deployment per cooldown cycle; the TTL is refreshed | **Verified** | `cooldown_handlers.py:547-596`: with a router policy set, `failed_calls` is set again with `ttl=cooldown_time` on every failure, and a cooldown starts only when the count goes over 12. Nobody wrote down why it is 12: `model-bootstrap:405` and `rig/.cooldown-429b.py` both set **1**, with the note "This is the line that cost 21.5M tokens on 2026-09-07 while set to 100". |
| 8 | The room SDK is told how long to back off through `Retry-After` | **Refuted** | See below the table. |
| 9 | The room client times out at 300 s, so a 240 s chain fits | **Verified, with one hole** | See below the table. |
| 10 | P3 reorders by wrapping `_get_fallback_model_group_from_fallbacks` | **Refuted** | That method is called only for context-window and content-policy fallbacks (`router.py:6432`, `:6465`). The normal fallback path calls the module-level `get_fallback_model_group` (`:6499`, imported from `fallback_event_handlers.py:217`). The wrap would never reorder a normal fallback. |
| 11 | P3: register `lane_adapt` after `chain_deadline` "so chain_deadline's cap still applies last" | **Refuted (backwards)** | `chain_deadline.py:175` captures `Router._get_timeout` when it is imported. A module imported after it wraps *its* wrapper, so it multiplies *after* the cap and can go past the remaining budget. For the cap to apply last, the multiplier must be installed first. |
| 12 | P1: "model-plan is untouched" by the `providers.yaml` edits | **Refuted** | See below the table. |
| 13 | Since `widen_lane` shipped (10:06), traffic is healthy | **Verified (the access log is better evidence than the spend log)** | Access log since 10:06 EEST: 942 × 200, **22 × 429** (2.3%). Spend log 08h UTC: 402 `mistral-code-latest` rows, and super only 21 attempts (it is now the *last* link of four lanes). |

Details behind the table:

- **Row 1 (per model).** Per minute over the window, NIM rows only (`model like 'nvidia_nim/%'`):
  - In the **377 minutes** where super had 5 or more failures, the other NIM models made **637 attempts with 14
    failures**, and those 14 were Timeouts.
  - The other NIM models had only **3** provider `RateLimitError` rows in the whole 24 h (glm-5.3 2, kimi-k3 1).
- **Row 1a (the miscount).** `custom_llm_provider='nvidia_nim'` also tags 189 rows that are not NIM:
  `gemini/...` 127 (the "VertexAIError 429 122"), `openrouter/...` 40, `mistral/...` 20+. The real NIM figures
  are 7,301 attempts and 3,705 failures. Super had 3,600 provider 429s plus 65 router `RouterRateLimitError`.
  This does not change the conclusion. It does change P4's baselines (see section 5).
- **Row 4 (what the line counts).**
  - The counts reproduce exactly: 17,181 lines contain "No deployments available", 30,986 match
    `No deployments available|cooldown` (case-insensitive), and **11,095** are `Router:ERROR router.py:6538`.
  - But line 6538 is **not one line per request**. `run_async_fallback` calls
    `litellm_router.async_function_with_fallbacks(...)` again for every hop (`fallback_event_handlers.py:387`).
    Each nested level that fails writes its own line 6538. The last link has no fallbacks of its own, so it
    raises without writing one.
  - The request-level number is the access log: **3,120 + 5 = 3,125 responses with status 429** out of 7,950
    `POST /chat/completions` (39.3%).
  - The design reports "3,141 caller 429s **and** 11,094 chain-ending requests" as if they were two populations.
    The second is roughly 3.5 log lines per failed request.
- **Row 8 (Retry-After).** `agent-canvas`, `openhands/sdk/llm/utils/retry_mixin.py:105-115`: tenacity
  `stop_after_attempt(num_retries)` plus `wait_exponential(multiplier, min, max)`. Nothing reads the response
  headers. A `retry-after` on `LaneOutOfQuota` is still harmless and readable by a human, but it will not change
  the room's backoff.
- **Row 9 (the client timeout).** `canvas-llm-profiles` gives `timeout=300, num_retries=5`.
  - `CHAIN_SECONDS` 240 is derived as 300 minus rpm_gate's 30 minus 30 of margin.
  - The hole: the bridge key `oh-telegram-*` is both a `may_wait` caller and admitted to `lead`, whose budget is
    `LEAD_SECONDS` 900 (`lead_gate.py`, `chain_deadline.budget_for`).
  - That key is also handed to canvas rooms whose own key is missing. A wait bounded only by the request's
    `rig_chain` deadline could therefore hold a 300 s client for up to 880 s.
- **Row 12 (model-plan does read the policy).**
  - `model-plan share_account_rates` (from line 3622) reads `model_limits` and `per_model_providers`, and
    writes `rpm` onto **by-name** rows from them. Lane rows are popped; by-name rows are not.
  - Adding `nim` to `per_model_providers` splits the NIM account figure (40) into a pool per model. That
    *raises* every by-name NIM row's share.
  - A `{rpm: 3}` model limit puts `rpm` on the by-name super rows.
  - Both change the planner's output.

## 2. The pieces

### P2 `lane_wait`: build, changed

What is right:

- Waiting at the **end** of the chain is the correct place. That is exactly where rpm_gate was blind.
- Bounding the wait by `chain_deadline`'s clock is correct, and it never extends the clock.
- Re-entry counts for the same thing as the SDK retry it replaces. The `failed_calls` counters and cooldown
  bookkeeping on a re-walk are identical to what the room's own retry already causes today: a new HTTP request
  re-walks the same chain, minus the auth and pre-call hooks. So re-entry adds no new bookkeeping hazard. The
  SDK's blind 8-64 s retry is simply moved into the gateway, which knows when links return.

What must change:

1. **Wrap the outermost call only.**
   - As written, `_with_wait` would also run at fallback depth 1, 2, and so on.
   - A cooling mid-chain link (`reasoning-fb1`, whose own tail is already exhausted or marked attempted) would
     sleep *there* instead of letting the outer walk finish. A second outer wait would follow.
   - Wrap `Router.acompletion` instead (`router.py:2141`). The proxy calls it once per chat request, and
     fallback recursion never goes through it.
   - Or keep the seam and act only when `"fallback_depth" not in kwargs`. Depth-0 kwargs never carry it;
     `common_utils` adds it to a copy, `input_kwargs`.
   - `acompletion` is the smaller, clearer choice. It also limits the feature to chat completions with no
     extra test.
2. **Non-streaming callers only.**
   - Rooms call with `stream=False` (canvas profile defaults).
   - Add `not kwargs.get("stream")` to `may_wait`.
   - That removes P2's risk 1 and test scenario (e) entirely, instead of proving that a started stream is never
     re-run.
3. **Wait bound = `min(rig_chain deadline, rig_chain start + CHAIN_SECONDS) − MIN_LINK_SECONDS`.** Never derive it
   from `LEAD_SECONDS` (see row 9).
4. **Stagger the release.**
   - About 45 sleepers waking within 0-2 s of the same cooldown end will hit the returning link together.
   - Release waiters per lane in arrival order: an `asyncio.Condition` or one `Event` per lane, with one waiter
     re-walking per wake-up plus its jitter, and the rest re-checking `earliest_return`.
   - This is what makes P1 unnecessary as a token bucket.
5. **Drop the Retry-After rationale from the acceptance criteria** (row 8). Keep the precise "until T" text.
6. In the same change:
   - Add a `LANE_WAIT_CALLBACK` ensure next to `CHAIN_DEADLINE_CALLBACK` / `QUOTA_GATE_CALLBACK` in `model-plan`
     (around line 1465), so a fresh install lists it. rpm_gate was hand-listed and has no ensure.
   - Update the rpm_gate sentence in `model-plan`'s comment at line 471.
   - Leave `CHAIN_SECONDS` at 240 for now. Once rpm_gate's 30 s is gone it could become 270, but that is a
     separate, measured change.
7. Keep `rpm_gate.py` deletion as the second commit, as planned. That plan is right.

### P4 test + metrics: build, changed

- **Tier 1b is the gate, not an extra.** Both seam errors in this review are invisible to a stand-in Router
  unless the stand-in reproduces litellm's recursion. The P2 acceptance criteria must name a real-Router case:
  a three-link lane with every link cooled, exactly one wait, and the inner levels not sleeping. The test is to
  count sleeps per request.
- **Metric 1 is redefined.** Report caller-visible 429s per hour from the access log, together with the
  `lane_wait: waited / gave up` counts. Keep `router.py:6538` only as a secondary number labelled "per fallback
  level".
- **Metric 2 groups by `split_part(model,'/',1)` and model, not by `custom_llm_provider`** (row 1a).
- **Metric 3 needs a new baseline.**
  - The 39.3% figure belongs to the flood night.
  - After `widen_lane` it is already 2.3%, so the "<5%" target was met before any piece shipped.
  - P2's live proof therefore cannot be "the number falls". It must be: during the next real all-cooling
    episode, no caller 429 without a preceding `lane_wait` line, and the tier-1b scenarios green.
- Also in P4's queries: `order by 2+3 desc` (appendix Q1) orders by a constant in PostgreSQL, so the "abridged"
  table was unordered. Use `order by ok+fail desc`.

### P1 `pace_gate`: drop as designed

Why:

- **The cause has moved.** At flood time super was the head or the first fallback of four lanes, as six
  deployments. Now it is the *last* link of four lanes (live config: `reasoning|code|review|plan-fb2`). In
  08h UTC it saw 21 attempts.
- **No rate number exists.** 10-03 20h UTC: **465 ok out of 598 attempts in one hour** (7.75 a minute
  sustained). Then 143-199 an hour under hammering, and 238 in the quiet hour. A bucket at r0 = 3 (180 an hour)
  would have cut the best hour by 60%. H (that rejected calls count toward the limit) is possible but
  unsupported.
- **Mechanism cost.**
  - A wrap of `async_get_available_deployment` on every attempt.
  - An exclusion re-pick loop over `_excluded_deployment_ids`, which the router *pops* (`router.py:11292`) and
    otherwise uses for its own weighted failover.
  - A new snapshot file, AIMD state, and a side effect on `model-plan` (row 12).

If P4 metric 2 later shows a pool above 20% 429 for 30 minutes, build the **reactive** form inside `quota_gate`.
That module already owns "this provider takes no calls until T":

- It learns from a 429 in `async_log_failure_event` (`learn_429`).
- It filters in `async_filter_deployments`, the native per-request seam, with no wrap.
- `lane_wait` already reads it as an "until".

The form:

- On a provider 429 from a per-model provider, hold the pool (`api_key` env name, upstream model) for `h`
  seconds.
- Double `h` on a 429 within the hold's tail, from 15 s up to `cooldown_time`. Halve it on a success.
- Every deployment of the pool, in every lane, is filtered while it is held.
- That gives at most one wasted 429 per pool per hold, with no rate constant. Together with item 4 of P2 it
  paces without hammering.
- About 30 lines added to `quota_gate.py`, no new callback.
- Optionally, `model-plan` can stamp `model_info.allowed_fails_policy: {RateLimitErrorAllowedFails: 1}` on
  per-model-throttled rows. That is a native per-deployment override in 1.99.0
  (`cooldown_handlers.py:90-176`), and it keeps the global 12 untouched.

### P3 `lane_adapt`: drop the runtime overlay, move it to `model-plan`

The owner's rule ("more time, a later place, never removed") is a rule about the **plan**. The plan has one
writer, and that writer already does half of this:

- `slow_tail()` and `fast_second()` (`model-plan` lines 465-551) move a route whose measured p95 is over
  `HEAD_P95_SECONDS` 60 behind an equally fit faster one.
- They never remove it: "Never a quality floor: the slow tail only breaks a tie".

The rebuild:

- **Timeout.**
  - Each replan, a row's `timeout` steps ×1.25 if the route had a Timeout-class failure in the window.
  - It steps ÷1.25, never below the lane default, if it had none and p99 < timeout/1.25.
  - It is capped at the chain budget.
  - The **current row value is the state**: no `lane-adapt.json`, no second writer, and nothing for
    `quota-replan` or `widen_lane` to collide with.
  - `chain_deadline._get_timeout` keeps capping at runtime, unchanged.
- **Order.** Add "Timeout share over N%" as a second input to `slow_tail`. Demotion stays a stable reorder done
  by the planner.
- **Never removed.** A property test on `plan_lane`: a timeout or latency input never shortens a chain.
- **Reaction time.** The planner's cadence (hours), not seconds. That is adequate for 256 timeouts a week
  (design 1.7). The design itself rates P3 as the smallest payoff.

## 3. The designer's open questions

1. **Is NIM's throttle per model with a sustained 2.5-3.5 a minute?**
   - Per model: **yes**, settled from the logs (row 1). No probe is needed for that.
   - The rate: **no**, not established. The 465-an-hour hour contradicts it.
   - Recommendation: do not encode a rate at all. Use the reactive pool hold above, which needs no number. If a
     bucket is ever built, the 143-199 an hour is a floor to start from, not a cap.
   - The direct probe is not worth its write risk while super is a last link.
2. **Who demotes a lane head?**
   - The planner. It already does, by p95 (`fast_second` also hands the standby slot to a faster route).
   - A runtime weight overlay of 20 → 1 would fight the planner's `HEAD_WEIGHT`/`STANDBY_WEIGHT` until the next
     reload, then silently reset.
   - A head that times out 100% of the time is exactly what a Timeout-share input to `slow_tail` catches, with
     one writer.
3. **Re-entering `async_function_with_fallbacks`?**
   - Not as written: it is re-entered by litellm itself on every hop (row 4), so the wrap must be depth-aware or
     moved to `Router.acompletion`.
   - With that change, re-entry is clean enough:
     - The bookkeeping matches a client retry.
     - The `rig_chain` record survives, because the metadata dict is shared by the shallow kwargs copy.
     - `chain_deadline._make_call` still refuses an attempt with less than 20 s left.
     - Streams are excluded by `may_wait`.
   - The proposed fallback, "wait inside the last link's `async_get_available_deployment`", is not needed.

## 4. Simpler alternatives considered

- **The planner was the real fix.** `widen_lane` (10:06) moved super from head to last link, and caller 429s went
  from 39% to 2.3%. Keeping a per-model-throttled route out of more than one lane head is the cheapest pacing
  there is. Worth one `model-plan` rule: at most one lane head per (key, model) pool among per-model-throttled
  providers.
- **Native request prioritisation (`priority` → `schedule_acompletion`, `router.py:3626`)** polls only the
  *head* group's health before the call. It has the same blindness as rpm_gate, so it was rejected.
- **Native order-based fallbacks** (`litellm_params.order`, `router.py:6346-6380`) could in principle replace
  `<lane>-fbN` groups with one group of ordered deployments. That is a large planner change with its own risks.
  Noted, not recommended now.
- **Client-side: raise the canvas profiles' `num_retries` / `retry_max_wait`.** One profile edit, no gateway
  code. Its retries are blind to cooldown ends, and they go against `canvas-llm-profiles`' "write nothing but
  model/base_url/api_key/usage_id" rule. P2-changed is better, but this is the fallback if P2 cannot be made
  clean.
- **Made obsolete:**
  - `rpm_gate.py` (498 lines) and its five scripts, by P2.
  - The proposal `rig-model-2026-09-27-a-router-cooldown-still-has-no-success-based-early-lift`, by P2 (agreed
    with the design).
  - `pace_gate`, `lane_adapt` and `lane-adapt.json` are never created.

## 5. Order and concrete edits to the task files

Order:

1. P4 tier 1b and tier 1 for the P2 scenarios.
2. P2-changed, deployed alone, with 24 h of journal.
3. The second commit deleting rpm_gate.
4. The P3 rebuild in `model-plan`.
5. The P1 reactive hold only if metric 2 trips.

**P2 acceptance (replace items 1-4 and 6):**

> (1) `lane_wait` wraps `Router.acompletion` (or acts only at fallback depth 0). Tier 1b: in a real
> `litellm.Router` 1.99.0 three-link lane with every link cooled and the earliest return 15 s away, a room request
> sleeps exactly once (counted) and is answered.
> (2) With the earliest return past the bound it gets one 429 whose text says "out of quota until <ISO T>".
> (3) The bound is `min(deadline, start + CHAIN_SECONDS) − MIN_LINK_SECONDS`. Tier 1b: an `oh-telegram-*`
> request to `lead` never waits more than 220 s.
> (4) Streams, non-room callers and the master key never wait. A client hang-up cancels the sleep
> (`CancelledError` propagates).
> (4b) After one cooldown end with 20 waiters on one lane, at most one waiter re-walks per wake-up.
> (6) Metric: during the next all-cooling episode, every caller 429 on a room key is preceded by a
> `lane_wait: gave up ... until T` line. `model-plan` ensures `lane_wait.handler` is in `callbacks`.

**P4 acceptance:**

- Item 3: replace metric 1 with "access-log 429s per hour, plus lane_wait waited/gave-up". Router line 6538 is
  reported only as "per fallback level".
- Item 3: metric 2 groups by the model prefix, not `custom_llm_provider`.
- Item 4 baselines:
  - flood night 3,125 of 7,950 (39.3%)
  - post-`widen_lane` 22 of 968 (2.3%)
  - super 3,600 provider 429s out of 5,676 attempts
  - other NIM models 3 provider 429s
- Item 1: scenarios (e), (g), (h), (i) are removed. (e) is gone by construction; (g)-(i) belonged to the dropped
  designs.

**P1:** set `status: rejected` with a pointer to this review, or rewrite it as "reactive pool hold in
`quota_gate`, conditional on metric 2 > 20% for 30 min". Its acceptance becomes:

> one 429 per pool per hold, measured in tier 1b with six deployments of one model; no new callback; no edit to
> `providers.yaml`, or, if one is made, the `model-plan --dry-run` diff of by-name `rpm` is shown in the task.

**P3:** rewrite it as a `model-plan` task. Acceptance:

> (1) A row's `timeout` steps ×1.25 per replan after a Timeout-class failure in the window, and ÷1.25 after a
> clean window with p99 < timeout/1.25. It never goes below the lane default or above the chain budget.
> (2) The Timeout share is an input to `slow_tail`.
> (3) Property test: no timeout or latency input removes a route from a chain.
> (4) No new state file and no new gateway callback.
