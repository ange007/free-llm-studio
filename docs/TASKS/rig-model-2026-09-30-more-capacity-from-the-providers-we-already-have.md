---
id: rig-model-2026-09-30-more-capacity-from-the-providers-we-already-have
project: free-llm-studio
source: owner
severity: minor
evidence:
  - "Owner, 2026-09-30: 'what other options do we have to squeeze capabilities out of the services we have? Which
    other services would be useful to connect?'"
  - "providers.yaml per_model_providers: groq, google and mistral count rpm/tpm per model, not per account
    (2026-09-23). Every extra distinct model there is extra capacity. The config holds 26 nvidia_nim, 17 gemini,
    10 groq, 4 mistral and 7 ollama deployments, but several strong models (nemotron-ultra-nim, oss-groq) are on
    no escalation path."
  - "Rooms spend most prompt tokens re-sending the same prefix (room 8d7a5ef7: 34M prompt tokens, 2.4M cache
    reads). TPM, not RPM, is the binding limit on groq and gemini."
  - "The provider shortlist (rig-model-04-provider-candidates-2026-09-14) is two weeks old, and free tiers change
    monthly (Cerebras became a card-required trial in July 2026)."
acceptance: "Each item is measured, not assumed, and ends as a config change with before/after numbers or a
  written 'no':
  (1) cache hit rate per lane and deployment from the spend log (cache_read / prompt tokens), and which prefix
  breaks it (skills order, timestamps, tool list order); make the room prefix byte-stable and re-measure;
  (2) for per-model providers, list the models on our keys that are unused or on no lane and have tool calling;
  add them as extra deployments of existing lanes where the tool-call probe passes;
  (3) OpenRouter: check whether the account has the one-time credit that raises the :free daily request cap,
  and what the cap is today on its own docs; if not, state the cost for the owner to decide;
  (4) move work that needs no big model (snippets, classification, lint explanations, file summaries) to the
  local Ollama (LXC 110) lanes where quality allows, and measure how much cloud quota that frees;
  (5) refresh the provider shortlist against each provider's own docs today (free with tool calling, limits,
  card required or not); the owner decides on sign-ups. Never create accounts or keys in this task."
generated_by: owner
proposed_on: 2026-09-30
priority: P1
estimate_h: 4
triage: "Item 1 done in repo (f793579c (archive: «gateway: Mistral deployments get prompt_cache_key = room id (cache…») Mistral prompt_cache_key, test_mistral_prompt_cache_key.py; after-number not recorded); item 5 partly in docs/research/2026-10-01; items 2, 3, 4 not shown (item 4's twin small-jobs was rejected); cache share by model (0-93%, 7 days to 10-18) is filed as rig-model-2026-10-18-prompt-cache-share-differs-by-model-from-zero-to-93-percent (2026-10-18); item 2 measured for the `code` lane on 2026-10-19: no model rated 55 or over can lead it with the keys we hold, so the answer there is 'no' with numbers (section 'Outcome, item (2)'), and the planner now says so itself (core e8f27485, not pinned); the owner's two decisions of 2026-10-19 for the code lane (a time-box for the slow best-rated route, one floor per lane for the degraded flag) are built and rehearsed on branch feat/code-lane-timebox-pin, core 8990df17, not merged and not installed (section 'Outcome, owner decisions of 2026-10-19')"
---

# More capacity from the providers we already have

Most of the gain is in what we already pay nothing for: a stable prefix that the provider can cache, more
distinct models on providers that limit per model, and small work kept off the cloud. New providers come
last and only after a fresh check of their own terms.

## Candidates from a 2026-09-30 search (verify each against the provider's own docs before acting)

- GitHub Models (free, rate-limited, same GitHub account as github_copilot): a separate basket from Copilot.
- Ollama Cloud free tier; Z.ai GLM directly (GLM-Flash); Mistral Codestral on the Experiment tier (reported 1B
  tokens/month): check whether codestral is on any room lane today.
- OpenRouter `openrouter/free`: routes to any free model that supports the needed capability (tool calling),
  a possible last fallback; Qwen3 Coder :free with a 1M context.
- Directories to diff against docs/providers-registry.json: github.com/mnfst/awesome-free-llm-apis,
  freellmapi.co.
- Not adopted: orchestrators (Microsoft Conductor, amux, LangGraph, CrewAI) and gateways (Bifrost, Portkey,
  FreeLLMAPI) duplicate what the rig and LiteLLM + model-plan already do. One open question worth a measured
  A/B later: whether a different worker harness (OpenCode, Goose) does better than OpenHands with weak models.

## Outcome, item (1): prompt-cache hit rate (2026-10-03)

Status: item (1) is done in the repo and not yet installed; items (2)-(5) are open. The file stays in
`proposed/`.

Source: LiteLLM spend log on LXC 104, `metadata.usage_object.prompt_tokens_details.cached_tokens` against
`prompt_tokens`, the three days to `max("startTime")` = 2026-10-03 19:11 UTC.

Before, per provider (calls with a previous call in the same room on the same deployment, within 5 min, 20k+
tokens, no condensation):

| provider | prompt tokens | cached / what the previous call could have left | reports cache |
| --- | --- | --- | --- |
| nvidia_nim (nemotron-3-super, 12 deployments) | 194M | 85% | yes; gpt-oss-20b, glm-5.3: always 0 |
| openrouter (nemotron :free and others) | 83M | 87%; `openrouter/free` 31-43% (it picks a different model per call) | yes |
| mistral (ministral-14b) | 28.6M | **32%** | yes, in blocks of 64 tokens |
| gemini (3.5-flash-lite) | 9M | 93% | yes, implicit |
| groq | 36k | 0% (34 calls, below the cache minimum) | not measurable |
| all | 315M | 74.8% overall | |

Per room, the 10 biggest by prompt tokens: 6f0a390a 68%, 69f6fdf6 59%, 030c6e08 83%, 50ab0d53 84%, 94b176d9 81%,
0877cd56 89%, de9f914d 81%, dc8598cc 83%, b803a76e 90%, 3dc446e3 89%. The two low rooms are the two that spent
28-36% of their calls on Mistral (`6f0a390a`: 217 calls at 36%, `69f6fdf6`: 198 calls at 28%); on nemotron the
same rooms are at 81-87%.

What is not the cause (measured, not assumed):
- the prefix inside a room is byte-stable: the `system_prompt` hash is identical in every room, tools and
  `dynamic_context` are fixed when the room starts, hooks (`dedupe-reads`, `big-read-guard`, ...) cannot rewrite
  history, and a one-call zero between two full hits happens (82 of 249 NIM zero calls) - that is a provider
  replica miss, not a changed prefix;
- deployment switches inside one model change nothing (NIM 85.0% same deployment, 85.9% other deployment);
- NIM and OpenRouter cache in coarse blocks (cached counts 52 032, 60 704, 65 040 = multiples of 4 336), so
  the ceiling is below 100% whatever the prefix does. A `prompt_cache_key` A/B on `fast` (NIM) and `plan-fb2`
  (OpenRouter) changed nothing: 83.6% -> 88.3% and 84.6% -> 82.6%, noise.

The proven breaker is Mistral's routing. Its hits are a constant 3 712 tokens (the system prompt, shared by
every room) or all-or-nothing; without a routing key a room's calls land on replicas that do not hold its
prefix. A six-call, 10 000-token growing-prefix test on lane `fast-fb4`, run twice: no key 19.6% and 0.0% cached
on calls 2-6; `extra_body.prompt_cache_key` 99.0% and 99.0%.

Fix: `strip_thinking.py`'s deployment hook adds `prompt_cache_key` = the room id (from the spend-log claim, else
the session id) to `mistral/` deployments only, via `extra_body` (LiteLLM drops it as a top-level parameter for
Mistral). Patch `rig/.mistral-prompt-cache-key.py`, test `tests/test_mistral_prompt_cache_key.py`. Mistral is
28.6M of 315M tokens; at 32% -> ~99% that is about 19M tokens a 3-day window not re-sent, 6% of all prompt
tokens, and it is the lane where the free tier's token limit bites first.

After: not measured yet - it needs the install on 104 and a room that reaches Mistral. Run, then compare
Mistral's cached share over the next day against 32%.

Left for other tasks, found here:
- a room's resume writes a second `SystemPromptEvent` whose `dynamic_context` differs in the time field's
  precision (`18:14` vs `18:14:04.430629Z`, the last section) and, in room 69f6fdf6, whose tool text differs;
  tool descriptions also carry the per-room worktree path, so no two rooms share a prefix past the system
  prompt (~4k tokens). Cost: one cold prefix per start or resume, under 1% of tokens; filed as
  `rig-canvas-2026-10-03-a-resume-and-a-new-room-share-no-prefix`.
- `nvidia_nim/openai/gpt-oss-20b` (7M tokens, `bulk` and `review-fb3`) reports no cache at all.

## Outcome, item (2) for the `code` lane: capacity at or over the bar (2026-10-19)

Question (owner, 2026-10-19): `guard.json` marks `code` degraded ("60% of the last 24 h's 1420 successful calls were served by a model
rated 44.6, under 55"); can the keys we already hold add capacity at or over the bar, without relaxing a lead condition (no lower
rating floor, no change to `min_steps_per_minute`, `step_context_tokens` or `request_tokens`)?

**Answer: no model rated 55 or over can lead `code` today, so there is no unused in-floor capacity to add. Nothing was relaxed or moved.**
Source: LXC 104 read-only on 2026-10-19 (`--check` of the live core 4b20577, the spend log, the `/etc/litellm` stores).

Two bars, and they are not the same number. The planner's floor for `code` is derived: 40.2 (the 0.25 quantile of coding on the 24
routes that pass the hard checks; the role ranks speed first). The degraded flag uses the constant `SERVED_MIN_RATING` = 55. The models
that serve the lane are over the floor and under the bar: nemotron-3-super 44.6 (68% of the week) and north-mini-code 43.9 (the head
since 10-18; 796 of 1,126 calls in the last 24 h). The question named the first, the live `guard.json` now names the second; the planner
changed the head and the OpenRouter day moves the share between them, the ratings do not move.

What the lane draws on, measured:

| | measured |
| --- | --- |
| lane demand | 1,734 calls/day (12,140 in 7 days); prompt p50 40k, p90 69k, p99 82k; busiest minute 22 calls (OpenRouter :free is 20/min); 28% of calls are 30k or under, 3.3% are 13k or under |
| OpenRouter :free | 969-1,281 calls/day (10-12 to 10-18) against an account allowance of 1,000, nearly all of it north-mini-code |
| nim | 580-3,365 calls/day (declared 57,600 = 40/min x 1,440); busiest minute in 24 h: 13 calls. Provider capacity is unused; the models on it that clear the bar are slow, not limited |
| `code` served at or over 55 | step-5-preview: 11% on 10-16, 28% on 10-17, 12% on 10-18, 0.1% on 10-19, since its p95 (88 s) put it behind the 60 s head bound |

Every kind of route the pool holds at 55 or over for `code` (26 routes; `model-plan --check` prints this now, as `[supply]`):

| route | rating | why it does not lead or serve |
| --- | --- | --- |
| nim step-5-preview | 77.6 | eligible, in the chain at fb3. Real p95 88 s over the 60 s head bound: 12.4% of its 5,030 calls in 7 days take over 60 s, short outputs as often as long ones (p95 127 s under 200 output tokens), at every hour of the day, at 13 calls a minute against a limit of 40: the provider stalls, we do not queue it. Tool rate 0.67 < 1.0 |
| google gemini-3.8-flash, 3.7-flash, 3.6-flash, 3-flash-preview, 3.5-flash | 58-73 | eligible. 20 requests/day each (100 together, 6% of the lane's day) is under the 300 a room lane needs to head (`room_lane_min_daily`); `midchain_unsafe: google` keeps them out of fallback positions (tool-call identifiers do not survive a switch) |
| nim glm-5.3, glm-5.3-flash | 63.0, 61.8 | p95 866 s and 180 s; flash also fails at our request size |
| nim deepseek-v4.1-flash | 60.0 | no answer seen in 24 h; one measured call, 261 s |
| nim kimi-k2.6 | 60.8 | denied: NIM answers 404 (checked 2026-08-11, `recheck_after` 2026-11-16) |
| nim nemotron-3-ultra and its openrouter :free copy | 55.3 | denied, kind `capability`: "refuses our requests, 6/7 failed at ~58k" (2026-09-08), re-check due since 2026-10-07, and contradicted by traffic: 14 days, requests of 50k and over, nim 281 of 282 answered, openrouter 267 of 267. Its p95 is 129 s, so it would be a fallback and never a head. Filed: `rig-model-2026-10-19-a-capability-deny-that-traffic-contradicts-is-never-re-decided` |
| groq qwen3.8-27b | 61.4 | request cap 7,000 tokens and 8,000 tokens/min against 70,000 |
| llm7 GLM-5.3-Flash 59.5, kimi-k2.6 57.5, DeepSeek-V4-Flash-0731 55.8 | 56-60 | provider request cap 30,000 against the lane's 70,000 (they answer in 2.5-3.2 s); deepseek-v4-pro and minimax-m3: HTTP 402 |
| cloudflare (6 routes) | 55.8-60.5 | the lane excludes the provider (10k neurons/day cannot carry a 70k call) |
| openrouter dots-3-note-preview, inkling, inkling-small | 54-57 | 404 no endpoint; breaks the file_editor schema |
| google gemini-3.1-pro-preview | 60.2 | no quota on our key |

The per-minute token condition no longer holds google out: the planner reads the measured step (`step-size.json`, 69,000 tokens), and
3 x 69,000 = 207,000 is under 250,000. The 300,000 in `rig-model-2026-09-23-only-two-providers-can-lead-an-agent-lane` is out of date
on that point. What holds the flash models out is their daily allowance and the fallback rule, as the table says.

Not found: no free account we hold has a model that is rated 55 or over for coding, answers inside 60 s at p95 on 70k requests, calls
tools reliably and gives 300 or more calls a day. That is the missing piece, named. It is not a config change: it is an account or an
allowance we do not hold (for example a paid allowance on google or nim; the gemini flash set is 20 a day on the free tier).

What would change it, each an owner decision with its price, none applied:
- **Time-box step-5-preview** (77.6 against north-mini-code's 43.9; p50 7.7 s): lead `code` with it and give the link a 45-60 s timeout,
  so the 12.4% that stall fall to the standby. About 215 of the lane's 1,734 steps a day would wait 45-60 s plus the standby's 3.5 s,
  against none today, and a room loses its prompt cache on each switch. That meets the head bound by a timeout instead of by a
  measured p95, which changes the lead condition, so it is not done here.
- **Route by request size**: 28% of the lane's calls (about 490 a day) fit under llm7's 30,000 cap, where three routes rated 55.8-59.5
  answer in about 3 s with 1,200 a day. It needs the router to pre-check the context per request, and `request_tokens` to stop being a
  lane-wide ceiling; both are conditions the owner asked to keep.
- **One bar**: `SERVED_MIN_RATING` (55) against a derived floor (40.2 here, 57 for review and reasoning). Either `code` may be served
  by the bottom quartile of the pool (what its role says) and the flag should read the floor, or 55 is the rule and the role must
  change. Not touched: either way moves a floor.

The change (core e8f27485, branch `feat/agent-lane-capacity`, not merged, not pinned): `model-plan` says this itself.
`served.supply_audit` reads the pool right after each room lane is planned; for a degraded lane `--check` prints `[supply]` (how many
routes at or over the bar may lead it and their daily allowance, or that none can, what holds the eligible ones back, what refuses the
rest, grouped) and `guard.json` carries the one-clause form. Rehearsed on 104's live data (`MODELPLAN_LIB` to a copy of the package,
`--check`, nothing written): it prints the table above and changes no chain (a `diff` against the live `--check` shows only the
spend-log counters). With nim paused in a policy copy it reads `strong` the same way (head rated 39.3 under its floor 70; 25 routes at or
over 55, none may lead). Also fixed: `lead_reasons` said "real p95 10 s over the 60 s head bound" for gemini-3.5-flash-lite (p95 9.5 s) when
an `--adapt` mark held it slow; it now says "marked slow by `--adapt`".

Expected effect on the `code` lane's served share at or over 55: none. The effect is on the operator: the next degraded flag reads "none of
the 26 routes rated 55 or over may lead it" and `[supply]` names the reasons above, instead of an hour of queries.

Item (3), OpenRouter: the account's `:free` allowance is 1,000 a day (`openrouter-credits.json`, `free_limit` 1000, read 2026-10-05) and
`code` plus the other lanes use it fully, so it is the binding limit of the head; more needs credit (an owner decision on money). Item
(4), local Ollama lanes: not measured here; no local model holds a 70k request (`local_window`).

## Outcome, owner decisions of 2026-10-19 for the degraded `code` lane: a time-box, and one threshold

Branch `feat/code-lane-timebox-pin` (rig, from `installed`) pins core `8990df17` (branch `feat/code-lane-timebox` of free-llm-core, from `d6914082`, the installed pin).
Not merged, not pinned on `installed`, not installed; nothing live was touched.

**1. The time-box.** Measured on 104, 7 days to 2026-10-19, successful rows of the route rated 77.6 for `code` (5,034 answers), by the
answering LINK's own seconds (`latency_plan.LINK_SECONDS`: `endTime` less the `rig_link_start` stamp):

| cut | calls cut (all lanes) | calls cut (code lane, 1,095) | p95 of the calls that answer | step p95 with a fall to the lane's standby | mean step, raw 20.2 s |
| --- | --- | --- | --- | --- | --- |
| 45 s | 12.9% | 12.9% | 32.3 s | 49.3 s | 15.2 s |
| 50 s | 11.6% | 11.4% | 35.5 s | 54.0 s | 15.7 s |
| 55 s | 10.4% | 10.7% | 39.2 s | 58.7 s | 16.2 s |
| 60 s | 9.3% | 9.8% | 42.3 s | 63.3 s | 16.6 s |

(the standby is the `code` lane's nemotron link, quantile-matched: a cut share over 5% makes the step p95 a cut step, p95 = cut + the standby's
quantile (c - 0.05) / c; raw p95 85.5 s). The planner's own record is the 3-day window of `model-reliability`: 14.3% over 45 s, 12.8% over 50 s.
At 60 s the step p95 is over the 60 s head bound, so the rule takes the shortest cut whose step p95 (cut + 10 s) is inside it: 45 s here.

The premise "stall: short outputs as slow as long ones" does not hold on link seconds. The figures in the capacity analysis (12.4% over 60 s,
p95 127 s under 200 output tokens) are the REQUEST's duration, which for a fallback answer includes every earlier link: by request 12.4% / 127 s,
by link 9.3% / 40 s for the same rows. By link: calls under 200 output tokens are over 60 s in 2.6% of the cases, calls of 1,500 tokens and over
in 61% (p95 113 s); the p95 of the short half of outputs over the long half is 0.40; the calls over 60 s run at a median 24 tokens a second (typical
36), and 127 of the 465 (2.5% of all calls) have under 300 output tokens - that is the stall, the rest of the tail is long generation. So the
rule is gated on the cut share being bounded (the owner's wording: "when its timed-out share is bounded"), and the stall test exists as the
policy knob `timebox_min_stall_ratio` (default 0): the owner decides whether to ask for it (at 1.0 this route would not be boxed).

What was built (core `8990df17`): `modelplan.evidence.timebox` (the decision), `ordering.boxed_in` / `over_lane_bound` / `measured_p95` and
`evidence.slow_tail` read the step p95 inside the box, `writer.box_head` writes the lane's head row cut at the box (`model_info.adapt.box`),
`latency_plan.held_to` / `restore` keep the row there, `live_timeout.box_cut` and `chain_deadline` stamp every cut on the answering row
(`spend_logs_metadata.rig_box_cuts`, journal `box-cut:`), `model-reliability` counts the calls over 45/50/55/60 s, the short and long output
halves and the cuts. A cut link leaves no failure row; without the stamp the box would make the route read inside its bound and be given up.
`room_sticky` needed no change: the cut call is answered by another group, which is a fall (one in six keeps the room on the head, three in six
move it); tested.

**2. One threshold.** `served.lane_degraded` reads the lane's own floor (`tier.min_quality`, derived 40.2 for `code`) in place of
`SERVED_MIN_RATING` = 55, which is removed; `supply_audit` counts the pool at that floor. The floor is not raised.

**`--check` on 104** (read-only, 2026-10-19: a copy of each package under `MODELPLAN_LIB`, a temp copy of the stores with `LITELLM_CONFIG`
pointed there, `/etc/litellm` untouched; the branch's `model-reliability` run into the temp stores to write the new `_latency` fields; the same
stores for every row but the second):

| | `code` head | degraded flag | other lanes |
| --- | --- | --- | --- |
| core d6914082 (the installed pin) | `cohere/north-mini-code:free` 43.9 (fb1 nemotron-3-super nim 44.6; the 77.6 route over the bound) | `[degraded] code: 90% of 923 calls served by a model rated 43.9, under 55`, `[supply]` none of 26 routes rated 55+ may lead | plan: gemini-3.5-flash-lite; strong, review, reasoning: the 77.6 route (nothing else fits) |
| branch, reliability written before the box (no `over`) | unchanged | gone (43.9 is over the floor 40.2) | unchanged |
| branch, new `_latency` | the 77.6 route, boxed at 45 s (cut 14%, step p95 55 s), fb1 nemotron-3-super:free (openrouter), fb2 nemotron-3-super (nim), fb3 north-mini | none | plan: the same route, boxed (rated 83.4 for `plan`); strong, review, reasoning: it, unboxed (their bound is longer than 88 s); five lanes on one NIM route |
| same, `tiers.plan.timebox_max_cut_share: 0` | as the row above | none | plan: gemini-3.5-flash-lite as today; four lanes on the NIM route |

`--apply` on the third row writes the `code` and the `plan` head rows with `timeout: 45` and `adapt {base: 45, box: 45, cut: 0.143}`; no other row carries a box.

Expected served share of the `code` head: 83% (the share of attempts it answers inside 45 s: 4,382 of 5,251 over 7 days, the rest cut, rate-limited
or timed out), rated 77.6; the 17% fall to the standby (rated 44.6), none to a model under the floor. Served at or over 55 so far: 11% on 10-16, 28% on 10-17, 12% on
10-18, 0.1% on 10-19.

Side effects the owner should know before installing: (a) the rule is universal, so `plan` is headed by the same route (rated 83.4;
it leads today with gemini-3.5-flash-lite); `tiers.plan.timebox_max_cut_share: 0` in `providers.yaml` keeps `plan` as it is; (b) five room lanes would then
lead on one NIM route against 40 requests a minute (the `code` lane alone peaks at 22 a minute, its busiest minute on that route today 13): the
planner books the day (2,109 of 57,600), not the minute; a 429 falls to the standby like a cut; (c) the route's tool rate is 0.67 (penalty 12,
as in the three lanes it already heads); (d) a cut call costs its cut seconds plus a cold prompt cache on the standby.

Install, in order: `rig/core-pin` (done on the branch), merge the core branch, `rig-ship` (installs `chain_deadline.py`, `latency_plan.py`,
`live_timeout.py`, `model-reliability` and a modelplan release); the proxy restarts once (`chain_deadline` is imported at start; the box itself
is read live); run `model-reliability` once; then a planner `--write` for `code` (and `plan`, unless switched off).

## Audit 2026-10-26 (PARTLY)

Item 1 done (f793579c, Mistral prompt_cache_key). Items 2-4 not shown; item 5 partly in docs/research/2026-10-01. Cache share by model is filed as rig-model-2026-10-18-prompt-cache-share-differs-by-model-from-zero-to-93-percent. No commit since 2026-10-18 touches items 2-4; re-cut to the open items only.
