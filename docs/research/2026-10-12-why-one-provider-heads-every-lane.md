# Why one provider heads every agent lane (analysis, 2026-10-12)

Task: `docs/TASKS/proposed/rig-model-2026-09-23-only-two-providers-can-lead-an-agent-lane.md`.
Code line: c446f860 (archive: «Close the app-host disk task in code; strip a trailing space that…») (md5 of `model-plan`, `quota_state.py`, `lane_roles.py` equal on CT 104). Read-only: `model-plan --check`
(writes nothing), the spend log (SELECT), the state files. To test fixes I ran `--check` on 104 with the functions replaced
IN PROCESS (harness piped over ssh stdin; nothing installed, no config written, no restart, no model called). One scratch
file `/tmp/cand.json` was written on 104 and deleted.

## 1. Verdict

NOT a correct measurement as a whole. It is a mix, and two of the causes are defects of the mechanism:

| Cause | Measured or defect | Share of the effect |
| --- | --- | --- |
| A. A daily-reset deny written for `gemini-3.5-flash` (20/day) also bans `gemini-3.5-flash-lite` (500-1000/day, 0 failures) because `denied()` matches the deny pattern by bare substring | DEFECT | Removes the best non-NIM head today; plan head flips to google when fixed |
| B. `quota_state.is_scarce` reads a DAILY 1000-requests band as monthly (`period_days` defaults to 30), so openrouter-free is "scarce" and leaves every room lane | DEFECT (since 6640a5f3 (archive: «feat: one quota state, one lane-membership setting, a /providers card…»), 2026-10-05) | Removes the third provider the task asked for |
| C. Candidates on other providers have never been measured at our size, and nothing can measure them: gateway tool verdict needs a deployment, a deployment needs a lane | DEFECT of the loop (no audition path) | Keeps ling-3.1-flash (rated 83.1/70.5), cohere, llm7 out of every head |
| D. Google's non-lite models allow 20 requests a day (Google's own 429s), groq 8000 tokens/min, llm7 30000 per request, cloudflare 10k neurons/day, mistral 402 until 11-01, sambanova 402 | MEASURED, correct | Legitimate exclusions |
| E. Google flash-lite models do lead in the hours they have allowance: 28 percent of room calls in 3 days were google, 100 percent in 10-11 10:00-16:00 UTC. At 21:25 UTC (snapshot) Google's Pacific day is almost over, 3.1-flash-lite has spent its 500 | MEASURED, time of day | The "all NIM" snapshot is partly the end of Google's day |

So "NIM heads everything" is true at the snapshot, and over 3 days NIM carried 71 percent of room calls, but the part that no
fresh install could justify is A, B, C. Owner overrides were not needed for any of this.

## 2. Q1 - live state (2026-10-11 21:25 UTC, `model-plan --check`)

Running config (`config.running.yaml`, written 23:28 local) holds TWO deployments per agent group (weight 20 head, weight 1 standby):
code = nemotron-3-super (nim) + glm-5.3 (nim); plan = glm-5.3 + nemotron-super; review/reasoning = glm-5.3 + nemotron-super;
strong = kimi-k3 + nemotron-3-ultra. Every head is NIM. Fallbacks: `code-fb1` gemini-3-flash-preview, fb2 glm-5.3, fb3 glm-5.3-flash;
`reasoning/review-fb2` gemini-3-flash-preview; `plan-fb4` gemini-flash-lite-latest; `strong-fb5` gemini-3.8-flash.

`--check` proposal (one head per lane, then first links):

| lane | head | p50 / p95 s (n) | fb1, fb2, fb3 |
| --- | --- | --- | --- |
| code | nemotron-3-super (nim) | 1.9 / 7.1 (232) | glm-5.3, glm-5.3-flash, gemini-3-flash-preview |
| plan | glm-5.3 (nim) | 21.8 / 299.6 (785) | nemotron-super, glm-5.3-flash, gemini-flash-lite-latest |
| review | glm-5.3 | same | nemotron-super, glm-5.3-flash, gemini-flash-lite-latest |
| reasoning | glm-5.3 | same | nemotron-super, glm-5.3-flash, gemini-flash-lite-latest |
| strong | kimi-k3 (nim) | 128.7 / 266.2 (129) | nemotron-3-ultra, glm-5.3, laguna-xs-2.1 |

Planner summary lines: `nim leads 5 agent lanes`; `providers with a head that passes`: code nim; plan, reasoning, strong, review NONE
(every head there is "left alone" because nothing is as fit: glm-5.3 is over the 60 s head bound, penalty 8).

Why each head: code = `lane_roles.ROLES["code"]` ranks speed first inside 5 rating points; glm-5.3 (62.2) and glm-5.3-flash
(61.2) are blocked by `over_lane_bound` (p95 299.6 / 102.2 > 60 s), gemini-3-flash-preview (59.8) by `below_room_floor`
(capacity 20 < `room_lane_min_daily` 300), so nemotron-super (45.4, floor derived 45.2) is the only fast, rated, answering head.
plan/review/reasoning = nemotron-super is rated 54.2 (plan floor 60, derived floor 56.7) so `slow_over_weak` hands the head to the
best slower route that clears the floor: glm-5.3 ("speed is relaxed before quality").

Pool per lane (eligible = passes `eligible()`; harness over every catalogue row): code 22, plan 24, review 19, reasoning 19, strong 35,
out of 211 rows. Of those, non-NIM and not removed later: google (many at capacity 20), openrouter-free (removed as scarce, B),
google flash-lite (denied by A or spent). Groups of rows that never reach the pool: nim 35 "provider does not serve it (triage)", 21
unknown context, 9 other modality; cohere 28 (tool calling not shown) + 6 modality; cloudflare 18 (lane `exclude_providers`);
llm7 6 (request cap 30000) + 5 (probe 402); groq 4-5 (cap 7000); google 11 modality, 8-9 spent today, 2 no quota for the key.
Paused: mistral (402 budget, to 11-01), sambanova (402, owner), modelscope and opencode-go (quota window spent, back 10-12 16:00 UTC / 10-11 22:23).

## 3. Q2 - the top non-NIM candidates and the gate that stopped each

| # | candidate (rating) | gate | numbers | measured or guessed |
| --- | --- | --- | --- | --- |
| 1 | openrouter-free `inclusionai/ling-3.1-flash` (plan 83.1, review/reasoning/strong 70.5, code 55.0) | (a) pool: `scarce_names` removes the whole provider; (b) after B is fixed: `_tools_unknown` + `_unproven` = penalty 12 and `answer_evidence` "" blocks leading | account band 1000/day, 378 left (622 burnt today by DIRECT probes, `probe-spend.json`); `bench-big`: tools "unrouted: is in no deployment" (2026-10-04), 0 of 0 at 30k | (a) bug B. (b) never measured: no deployment, so no gateway verdict, so no traffic, so no answer evidence |
| 2 | google `gemini-3.5-flash-lite` (code 48.1, agentic 59.8, reasoning/overall ~55-64) | `denied()` substring match with deny `gemini-3.5-flash` ("daily limit (2026-10-11), spent 20 of 20", until 10-12, tiers code/review/reasoning/plan/fast/bulk) | spend log 3 d: 128, 53, 72 calls/day, 0 failures, p50 1.5 / p95 6.0 s; tools 3/3 via proxy (2026-10-11), 30k 2/2; the sibling `gemini-3.5-flash` served 4 calls today; lite last call 10-11 07:41 UTC, none since (14 h) | DEFECT A: nothing measured against it |
| 3 | google `gemini-3.1-flash-lite` (code 49.7, agentic 10.7) | own deny, learned 500/day reached | 500 calls on 10-11 UTC (500/500), 3 failures 3 d; p50 1.6 / p95 13.6 s; Pacific reset 07:00 UTC | measured, correct; returns at 07:00 UTC |
| 4 | google `gemini-3.8-flash` (overall 72.4, agentic 72.1) | `below_room_floor` (20 < 300); `over_lane_bound` | 20/day confirmed by Google 429 (13 429s in 3 d); p50 21.1 / p95 96-138 s | measured, correct |
| 5 | groq `qwen/qwen3.8-27b` (coding 60.8) | `over_request_cap`: `provider_request_cap groq 7000` | 8000 tokens/min per model, `bench-big`: HTTP 413 at 30k; our step p50 30.8k, p90 47.5k (`step-size.json`) | measured by the provider (413), correct |
| 6 | llm7 `GLM-5.3-Flash` (coding 59.5), `DeepSeek-V4-Flash` (55.8) | `provider_request_cap llm7 30000` (policy number) and "Daily token quota exceeded" 429 now; 5 other models 402 | step p50 30.8k > 30000; `bench-big` tools unrouted (2026-09-18) | cap is a guess (stated in policy, not in the bench); tools never measured |
| 7 | cohere `north-mini-code-1-0` (coding 40.1), `command-a-*` | `eligible()`: "tool calling is only inherited / not shown", context unknown (None), capacity 0 | `bench-big`: "unrouted: no gateway address for cohere" (2026-09-26) | NOT measured: never probed through the gateway |

Gates and thresholds:
- `room_lane_min_daily` 300 (`model-plan` ROOM_LANE_MIN_DAILY): a guess ("a room is hundreds of calls"). Sensible, but it also excludes
  `gemini-flash-lite-latest` whose declared 20/day comes from the blanket `model_capacity gemini: 20`, while the spend log shows 309
  successful calls today at 94 percent and p95 2.5 s: observed service beats a declared guess and nothing lets it.
- head p95 bound 60 s (policy `head_p95_seconds`): measured from the spend log (`latency_record`), sensible. It is the same bound that
  blocks glm-5.3 yet `slow_over_weak` then crowns glm-5.3 anyway for plan/review/reasoning.
- `step_context_tokens: 100000` is NOT a gate any more: `step_tokens()` uses the measured p90 (47,453). The TPM complaint in the task
  file (google 250000/min < 3 x 100000) is already fixed; 3 x 47.5k = 142k fits.
- `scarce_monthly_requests` 2000: a guess; fine for github_copilot (explicit `period_days: 30`), wrong for a daily band (B).
- `min_steps_per_minute 3`, `provider_rpm nim 40 / google 15`: documented provider figures, not binding today.
- Excluded for lack of measurement, not for a bad measurement: ling-3.1-flash, cohere, llm7 (rows 1, 6, 7), plus mistral models
  ("in no deployment", the task file's own item). That is the chain C.

## 4. Q3 - impact (spend log, 3 days to 2026-10-11 21:25 UTC)

- Room groups (code, plan, review, reasoning, strong): 4,449 calls. nvidia_nim 3,170 (71.3 percent), gemini 1,265 (28.4 percent), no
  provider 14. All groups, all providers: nim 60.1 percent, gemini 19.8, 18.0 percent rows with no provider (all failures).
- Room calls per day: 279, 172, 1,092, 2,918: the load rose tenfold in 3 days, so capacity per provider matters more every day.
- Hourly, 10-11: google carried 10:00-16:00 UTC (178, 14, 88, 194, 131, 106, 69 calls an hour, about 60 percent) and 0 from 17:00
  while NIM took 111-125 an hour: the whole fleet is on NIM for the last 7 hours of Google's day, and every day will repeat.
- NIM errors in room groups: 239 of 3,170 (7.5 percent). 408 timeouts dominate: deepseek-v4.1-flash 130 of 192 (since left the chain),
  kimi-k3 18, glm-5.3 9, glm-5.3-flash 6. 429 on NIM: 34 in 3 d (0.8 percent). nemotron-super: 0 of 1,262.
- NIM latency (success only): nemotron-super p50 2.1 / p95 8.1 s; glm-5.3 p50 25.3 / p95 307 s (863 calls, 258 over 60 s, 164 over 120 s);
  glm-5.3-flash p95 62 s; kimi-k3 p50 108 s; ultra p95 21 s. 22 of the 28 NIM hours in room groups (79 percent) were spent inside calls
  over 60 s. 21 of 48 distinct `room-*` keys had at least one NIM call over 120 s. No room key shows a failed call over 100 s, so I can
  show slow rooms, not stalled rooms: a room stall needs the room record, which I did not read.
- Meaning: the heads of plan/review/reasoning (glm-5.3) are the slow ones; they are chosen by `slow_over_weak` because the only fast
  NIM candidate is rated under the floor and no other provider can lead.

## 5. Q4 - proposal (mechanism only; no provider or model named in code)

### M1. A deny written for one model must not bind its siblings (fixes A)
- `model-plan: denied()` (loop over `pol["deny"]`, `str(pattern) in name`) and `model-daily-cap: add_block()`.
- Rule: an auto-written entry (`kind: temporal`, reason starts `daily limit`, or any entry carrying a new field `exact: true`) matches
  only when the pattern EQUALS one of `deny_names(item)`; hand-written family patterns keep the substring rule.
  `model-daily-cap` writes `exact: true`. Same family of bug as the already-fixed `capacity_for` kimi-k3 collision (see the comment at
  `capacity_for`), and `model-daily-cap: allowance()` has the same first-substring rule (declared order decides: `gemini-3.5-flash-lite`
  happens to be listed before `gemini-3.5-flash`) - give both one shared matcher.
- Proof (harness, `denied` replaced as above, then `model-plan --check`, same host state):
  `plan`: head `z-ai/glm-5.3` (nim, penalty 8, p95 299.6 s)  ->  `gemini-3.5-flash-lite` (google, penalty 0, p50 1.7 / p95 19.8 s (383));
  `plan` first 3: nim, nim, nim -> google, nim, nim; `providers with a head that passes`: code nim -> google, nim; plan none -> google, nim;
  code pool 6 -> 8 models; `review/reasoning` unchanged heads (glm-5.3, over the floor by `slow_over_weak`).

### M2. A daily band is not a monthly allowance (fixes B)
- `quota_state.py: is_scarce` (`window.get("period_days", 30)`). Count a window as monthly only if it names it: `period_days >= 20` or
  `kind` contains `month`. The state file today: github_copilot `kind monthly, period_days 30` (stays scarce); openrouter-free
  `kind "free band", period_days None, reset in 2.5 h` (stops being scarce); cloudflare/other windows are not in requests or not month.
- Capacity is already accounted per provider by `provider_headroom` / `BOOKED` (a lane head needs `cap - BOOKED >= max(300, demand)`),
  so no new rule is needed to keep a 1000/day account from heading four lanes.
- Proof (harness, M2 only on top of M1): `42 of them are scarce (github_copilot, openrouter-free)` -> `23 ... (github_copilot)`;
  code pool 8 -> 14, derived floors move 44.4 -> 44.8 and 56.7 -> 56.2 (the floor is a quantile of the pool, so a wider pool lowers it:
  note this circularity); `providers with a head that passes`: code google, nim, openrouter-free; plan google, nim, openrouter-free;
  reasoning, review, strong: openrouter-free (ling-3.1-flash, penalty 12, passes as a candidate but does not lead: no evidence, see M3);
  chain first links gain a second provider in 4 of 5 lanes (`first 3: nim, openrouter-free, nim`). Acceptance of the task file
  ("three providers under providers with a head that passes for review, code and reasoning") is met for code only; review and
  reasoning need M3 and M4.

### M3. An audition path for the unmeasured (fixes C)
- `model-plan: add_standbys()` already deploys a weight-1 standby beside a weight-20 head (about 5 percent of a lane's calls). Extend
  it: per room lane, one standby slot goes to the best-rated eligible candidate whose provider has NO head and whose route has no
  gateway tool verdict (`bench-big` `tools_path` starts `unrouted`) and no answer evidence. Real traffic then produces
  `answer_evidence` and `tool_probe` finally finds a deployment to address (`tool_probe.proxy_address` returns `proxy:<alias>`
  instead of `unrouted`). Gate it by `provider_headroom` and the p95 bound so a slow audition cannot cost a room more than
  `weight_standby / (head + standby)` of its calls. Expected: ling-3.1-flash, cohere north-mini-code, llm7 GLM-5.3-Flash leave
  "never measured" within a day, and `lead_penalty` drops 12 -> 0 or they are denied with a measured reason.
- This is the `mistral` item of the task file in general form: any provider, no list.

### M4. Evidence beats a declared guess in capacity
- `model-plan: capacity_for()` / `limit learned` (`plan_limits`): learned limits only lower a capacity (Google's 429). Add the other
  direction: a route's capacity is at least the successful calls it served in a day within the window (`gemini-flash-lite-latest`
  declared 20, served 309 on 10-11, 94 percent ok, p95 2.5 s). Then `below_room_floor` stops excluding a model that carries a lane.
  Not simulated; expected effect: a third google model with a measured p95 enters the head pool of code/plan.

### M5. Smaller points (file as tasks, not simulated)
- Direct probes spend an allowance-bound band: `probe-spend.json` shows openrouter-free 622 requests (13,684 tokens) today, 62 percent
  of the account's 1000/day, with zero gateway traffic. Cap direct probe spend per provider at a share of the learned band
  (`model-probe`, `provider-state`, `tool_probe.probe_spend_today`).
- `slow_over_weak` picks the best-rated slow route and ignores that it costs the room most of its wall time (glm-5.3 p50 21.8 s; 79
  percent of NIM time in calls over 60 s). Pick by rating only among those within `head_p95_seconds * k` of the lane's own long bound,
  else keep the fast head and let the floor relax (the owner rule of 2026-10-07 stays: quality before speed on plan/review/reasoning;
  this only bounds how slow).
- Time of day: `model-daily-cap` lifts a day-dated deny at 00:00 UTC, Google resets at 07:00 UTC (Pacific midnight). Not verified in
  the spend log; check the 429 count of google models 00:00-07:00 UTC before changing.

## 6. Order and risk
M1 first (smallest, two files, restores a measured model with 0 failures). M2 second (one line plus a test: copilot stays scarce,
a daily band does not). M3 and M4 after an Opus design review (they change who receives live room traffic). None of M1-M4 adds a
provider or model name; owner overrides stay in the panel (`lanes:` / `roles:`).

## 7. Limits of this analysis
- One snapshot at 21:25 UTC, the last hours of Google's Pacific day. A morning `--check` will show more google heads; the defects
  hold at any hour (A needs only an active deny, B is constant).
- The harness replaces functions in process; the real fix must be tested in the repo tests (not run here by rule).
- Spend-log p95 (my SELECT, success only) and the planner's p95 (`reliability.json`, 7-day, half-life 2 d) differ (3.5-flash-lite 6.0
  vs 19.8 s); the planner's figures are the ones the gates used and are quoted in the tables of section 2/5.
