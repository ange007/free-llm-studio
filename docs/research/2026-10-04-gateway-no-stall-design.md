# Gateway no-stall design: pace, wait, adapt, prove

Status: DESIGN for independent review. Nothing was installed or changed on any host. All measurements are
read-only (spend log, journal, site-packages source, config files) on LXC 104 on 2026-10-04 about 11:00 EEST.
No key, token or chat id appears here; keys are named by environment variable only.

Owner's requirement: work never stops while models exist, even slow ones; a model that times out gets more
time and a later place but is never removed; a rate-limited provider is paced, not hammered.

## 0. Summary and order of work

| Order | Piece | What it does | Effort | Effect on room throughput |
|---|---|---|---|---|
| 1 | P2 `lane_wait` | When the whole chain is exhausted, wait for the earliest cooldown / pace slot (bounded by the chain deadline) instead of returning an instant 429; else a clear "all providers out of quota until T". Replaces `rpm_gate.py`. | S (one ~150-line module, minus 498 lines deleted) | Removes the 3,141 caller-visible 429s/24 h (40% of completions) that a room's SDK answers with five more attempts each (retry amplification). Cannot create capacity. |
| 2 | P4 invariant test + 3 numbers | Simulated "every link cooling or slow" test, plus the live metrics. Written first, it is P2's acceptance. | S | None by itself; it is what makes P1-P3 safe to ship. |
| 3 | P1 `pace_gate` | One token bucket per (key env var, upstream model), shared across every deployment and lane that uses it; AIMD learns the real limit; a pool with no token is treated like a cooling link. | M | Removes ~3,860 wasted NIM 429s/24 h (about half of the 7,510 NIM attempts); may raise NIM super's success rate (hypothesis H below). |
| 4 | P3 `lane_adapt` | Timeout x1.25 per timeout (ceiling = chain deadline), decays after 5 successes; demotion by reordering fallbacks only; one state file with one writer. | M-L | Smallest measured payoff (see 5.3): about 256 timeouts/week on 19k calls. |

Honest framing that governs the whole document: on the night of 2026-10-04 the lanes held one NIM model
(`nemotron-3-super-120b-a12b`) plus OpenRouter `:free` rows whose daily pool was spent. There was almost no
supply. None of the four pieces creates supply; supply comes from more links (the planner's `widen_lane`, which
shipped at 10:06 and has traffic healthy since: 90 min, NIM 413 ok / 18 fail, Mistral 409 ok / 0 fail). What the
four pieces change is what a room sees when supply is short: an instant 429 that its SDK retries into a storm,
versus a bounded wait or a precise "back at T".

## 1. Evidence

All times UTC unless stated; the journal is in EEST (UTC+3). Windows are anchored to
`now() at time zone 'UTC'` because `"startTime"` is naive UTC (rpm_gate.py's docstring records the trap).
Runner: a script piped to `su postgres -c "psql -d litellm"` inside CT 104, `ssh root@192.168.1.152 "pct exec 104 -- ..."`.

### 1.1 The measured NIM limit

Q1: attempts per NIM model, last 24 h (`custom_llm_provider='nvidia_nim'`, 13 rows, abridged):

```
model                                            ok    fail  fail%  ok median s
nvidia_nim/nvidia/nemotron-3-super-120b-a12b    2013   3665   64.5    2.3
nvidia_nim/moonshotai/kimi-k3                    573     23    3.9   30.3
nvidia_nim/z-ai/glm-5.3                          519     16    3.0   30.4
nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b     467      0    0.0    2.7
```

(The operator's 3974 failures / 2005 successes reproduces as 3974 / 2010 on `model like '%nemotron-3-super%'` and
`status`; the 3665 above is the NIM provider alone, the rest being the same model through OpenRouter's name.)
Error classes of NIM failures: `RateLimitError` 429 3666; `VertexAIError` 429 122; `RouterRateLimitError` 66;
`Timeout` 408 36; others 3.

Finding 1: the throttle is per model, not per key. Four other models on the same key (`NVIDIA_NIM_API_KEY`) ran
at 0-4% failure in the same 24 h while super failed 64.5%. The "probably share one account limit" assumption is
not supported for these.

Q2: for every super 429, successes of any NIM model in the preceding 60 s (same key):

```
n_429 = 3903;  any-model ok in prior 60 s:   p10 1, p50 3, p90 10, p99 33
               super-only ok in prior 60 s:  p10 0, p50 3, p90 6,  p99 31
```

Finding 2: no per-minute count of successes marks the edge. The median 429 follows only 3 successes in the
minute; successes in one minute reached 57 (all NIM) and 63 (super alone) with no 429 at the top. The documented
`provider_rpm: nim: 40` in `providers.yaml` is contradicted by 57 successes in one minute.

Q3: failure share of super attempts against super attempts in the preceding 60 s (own demand):

```
attempts in prior 60 s   0-4    5-9    10-14   15-19   20-29   30-44   45-59   60+
calls                    490   1265    2609     978     263     320      56      7
fail %                  14.5   59.2    79.6    86.4    67.3    15.9     5.4    0.0
```

Q4: super ok per hour at saturation: 161, 169, 199, 238, 155, 147, 149, 143, against 450-760 attempts/hour
(10-03 21h to 10-04 04h). In 10-minute buckets 10-03 21:00-23:30, ok per bucket was 20-44 for 50-135 attempts.
After an idle period one bucket (10-03 20:30) carried 290 attempts and 267 ok (about 27/min) before collapsing;
10-04 00:10-00:50, with demand of 2-6 per minute, every attempt was accepted (50, 58, 27, 23, 42 of the same).

Finding 3 (a hypothesis, not a proof): behaviour is a token bucket with a burst credit of a few hundred and a
sustained refill of about 2.5-3.5 successful calls a minute (150-240 an hour) for this model, and demand above
the refill is rejected. Called H below; the canary in P1 tests it.

What the logs cannot say:

- `retry-after` / `x-ratelimit-*`: absent. NIM's 429 body is `{'status': 429, 'title': 'Too Many Requests'}`
  (0 of 3,899 NIM failure rows carry a retry-after; the 302 rows that mention `x-ratelimit` are the OpenRouter
  `free-models-per-day-high-balance` 429, limit 1000, embedded in a chain's final error text).
- "returned instantly (about 0 s)": Q5 shows all failure rows have `endTime = startTime` (8,444 of 8,521 failure
  rows in 24 h; max 0.00 s, including the 36 Timeout-class rows that must have waited their full timeout). The
  zero is a logging property, not a measurement. 429s are probably fast but this is unproven; see open question 1.

### 1.2 Which deployments share which key (names only)

Live `/etc/litellm/config.yaml` (86 deployments, mtime 10:06 EEST), parsed with PyYAML; `api_key` is an
`os.environ/<NAME>` reference and only the NAME is read.

| Key (env var) | Deployments | Distinct upstream models |
|---|---|---|
| `NVIDIA_NIM_API_KEY` | 31 | 9 |
| `MISTRAL_API_KEY` | 21 | 5 |
| `GEMINI_API_KEY` | 15 | 12 |
| `GROQ_API_KEY` | 7 | 3 |
| `LLM7_API_KEY` | 5 | 2 |
| (no key: local Ollama) | 7 | 2 |
| `OPENROUTER_API_KEY` | 0 now; 28 in the `config.yaml.bak-quota-20261004` config the flood ran under | 9 |

Now, on `NVIDIA_NIM_API_KEY`: `nemotron-3-super-120b-a12b` is four deployments (`code-fb2`, `plan-fb2`,
`reasoning-fb2`, `review-fb2`); `z-ai/glm-5.3` is nine (`arbiter`, `code`, `lead-fb2`, `plan`, `plan-paid`,
`reasoning`, `review`, `review-static`, `strong-fb2`); `kimi-k3` two (`lead`, `strong`);
`nemotron-3-ultra-550b-a55b` six; `nemotron-3-nano-omni-30b-a3b-reasoning` six; `minimax-m3`, `deepseek-v4-pro`,
`muse-glimmer-30b`, `laguna-xs-2.1` one each. On `MISTRAL_API_KEY`: `mistral-code-latest` is twelve deployments
(`code`, `code-fb1`, `plan`, `plan-fb1`, `reasoning`, `reasoning-fb1`, `review`, `review-fb1`, `strong`,
`strong-fb1`, `bulk-fb4`, `review-static-fb3`).

Under the flood-time config the same super model was six deployments (`code`, `code-fb1`, `plan`, `plan-fb1`,
`reasoning`, `review`) and `openrouter/openrouter/free` three (`code`, `reasoning-fb2`, `review-fb2`). That is why
four lanes (reasoning, code, review, plan) all reached one throttled model: it was the head or first fallback of
all of them, as six separate deployments with six separate router counters and cooldowns.

Of the spend-log calls to super in 24 h, by the lane asked (`model_group`): reasoning 1779 fail / 651 ok, code
1268 / 466, review 901 / 267, plan 25 / 18, and the fallbacks `code-fb1` 221, `review-fb1` 213, `reasoning-fb1` 91,
`plan-fb1` 61 successes.

### 1.3 What LiteLLM 1.99.0 supports natively (site-packages on CT 104)

Installed at `/root/.local/share/uv/tools/litellm/lib/python3.12/site-packages/litellm`, version 1.99.0.

- `rpm` / `tpm` on a deployment: per deployment id (`model_info.id`). `Router._pre_call_checks` removes a
  deployment over its `rpm` from the candidate list. It is a filter, not a queue; on a single-deployment lane group
  it empties the group and the router answers 429 at once. `model-plan`'s `share_account_rates` already records
  this: "A lane group holds one deployment, and `rpm` is enforced by filtering it out - which empties the group
  and returns a hard 429 instead of walking the chain (measured: 14 of 14 requests to `reasoning` refused)", and
  strips `rpm` from lane rows for that reason.
- `max_parallel_requests` (also derived from `rpm` by `utils.calculate_max_parallel_requests`: max_parallel >
  rpm > tpm/6 > default): an `asyncio.Semaphore` per deployment id (`client_initalization_utils.set_max_parallel_requests_client`),
  held for the duration of the call. It queues, but it limits concurrency, not rate, and per deployment, so six
  deployments of one upstream model get six semaphores.
- `optional_pre_call_checks: enforce_model_rate_limits` (`router_utils/pre_call_checks/model_rate_limit_check.py`):
  tpm/rpm/itpm/otpm per deployment, same granularity.
- `provider_budget_config` (`router_strategy/budget_limiter.py`): spend (USD) per provider, not requests.
- Nothing aggregates by api key or by upstream model across deployments, and nothing waits for a cooldown.
  `grep wait_for router.py router_utils/fallback_event_handlers.py` is empty (chain_deadline.py's docstring).

Conclusion for "where does the budget live": an own callback. Native `rpm` is the wrong granularity and the wrong
failure mode (filter, hard 429); `max_parallel_requests` is the wrong dimension.

### 1.4 How cooldown, `cooldown_bound` and the router interact today

Router settings (live): `cooldown_time: 60`, `allowed_fails: 4`, `num_retries: 2`,
`allowed_fails_policy: RateLimitErrorAllowedFails 12, InternalServerErrorAllowedFails 2, TimeoutErrorAllowedFails 3`,
`retry_policy` retries 1 for rate limit / 5xx / timeout, `routing_strategy: simple-shuffle`,
`enable_pre_call_checks: true`.

- Cooldown decision: `cooldown_handlers._should_cooldown_deployment`. With an `allowed_fails_policy` set, it goes to
  `should_cooldown_based_on_allowed_fails_policy`: a failure counter per deployment, TTL 60 s refreshed on every
  failure, cooldown only when it exceeds 12. So after every cooldown a deployment is allowed 12 more instant 429s
  (a hammering cost of about one deployment-allowance a minute: the observed 10-12 429s/min of 10-03 21h-10-04 04h
  matches, but I did not measure the counter; treat as consistent, not proven).
- `cooldown_bound.py` wraps `CooldownCache.add_deployment_to_cooldown` to bound a provider-asked cooldown at 900 s
  and publishes `/run/litellm/cooldowns.json` (pid, groups, active cooldowns with since / held / until / remaining).
  It never shortens a cooldown and never waits. Now: 0 active cooldowns, 80 groups.
- The router's "No deployments available ... Try again in 60 seconds" is `RouterRateLimitError` raised in
  `async_get_available_deployment` when the group's healthy list is empty. The "60" is
  `CooldownCache.get_min_cooldown`, which returns the configured duration of the shortest cooldown
  (or `default_cooldown_time`), not the time remaining. All 17,167 such journal lines in 24 h say "60 seconds".
  The router does not wait: `should_retry_this_error` raises as soon as there is no healthy deployment and a fallback
  exists, and the fallback walk of `async_function_with_fallbacks_common_utils` ends in an error when the last link
  also has none.
- `chain_deadline.py` (240 s, `lead` 900 s; per-attempt cap; `Router.make_call` refuses a new attempt with less than
  20 s left) already owns the request clock and is the natural source of "how long may I wait".
- `rpm_gate.py` (498 lines) is the existing wait: a pre-call hook, rooms and the bridge's shared key only, up to 30 s,
  waiting only when *no* link in the chain has budget at call time. In 24 h it logged 27 "stayed saturated for the
  whole 30 s bound, falls through" lines and no successful wait. It cannot help here because it decides before the
  call: the head still looks healthy until its 12th failure, so the gate admits, the head 429s, the walk hits the
  cooled fallbacks, and the request fails after the gate has been passed. It decides at the wrong place.

### 1.5 Why `reasoning-fb1` and siblings are separate groups that fail independently

`model-plan` writes each chain position as its own `model_name` (`<lane>-fb<N>`) and a fallbacks table where the
lane lists every link (`reasoning: [fb1, fb2]`) and each link lists the rest (`reasoning-fb1: [fb2]`;
`model-plan` around line 5355: "A caller that names a link - a room pinned to `reasoning-fb1` by an older bridge,
a workstation with a stale profile - otherwise sits on one deployment with nowhere to go: measured, an hour of
'No deployments available for selected model' against a chain whose head was answering in four seconds"). The
chain order is the planner's (quality first), not the shuffle's: a position is a single planned model.
`add_standbys` (model-plan 4431) then gives each lane head one more deployment, a copy of `<lane>-fb1`, with
`HEAD_WEIGHT = 20` against `STANDBY_WEIGHT = 1`, because an empty group "is not a hop: LiteLLM raises
`RouterRateLimitError` ... instead of falling through the chain" (14 refusals out of 14 requests, measured).

The cost: cooldown state is per deployment id, and "no deployments" is evaluated per group. A one-deployment group
with a cooled deployment is a hard error for that position at once, and a caller that names a link walks only that
link's tail. In the live config the lane heads (`reasoning`, `code`, `review`, `plan`) hold two deployments (NIM
glm-5.3 at weight 20 and the `mistral-code-latest` standby at weight 1) and `-fb1`/`-fb2` hold one each. The 30,986 "No deployments / cooldown" lines in the operator's count are therefore
not 30,986 failed requests: one failing request writes one line per cooling position it touches. The per-request
line (`Router:ERROR router.py:6538 ... Error occurred while trying to do fallbacks - No deployments available`)
numbers 11,094 in 24 h by hourly count: 242 (02h EEST), 27, 2,241, 2,733, 2,681, 3,030 (07h), 138, 0. The remaining
mentions are the same errors quoted inside chain errors ("Passed model=reasoning-fb1" 3,809, `code-fb2` 3,290,
`reasoning-fb4` 2,430, `code-fb3` 1,646, `reasoning-fb2` 1,422). My counts (journal since "24 hours ago", about 11:00
EEST) differ from the operator's because the window slid; the ratio holds.

### 1.6 What callers saw, request level (journal access log, EEST hours)

`POST /chat/completions`: 4,638 returned 200 and 3,141 returned 429 in 24 h (plus 15 408, 11 400, 3 401). Per hour,
200 / 429: 02h 75/211, 03h 1301/65, 04h 267/539, 05h 420/634, 06h 258/667, 07h 161/676, 08h 592/320, 09h 470/8,
10h 559/0. This is the client-visible number the room's SDK retries (`num_retries 5`, 8-64 s backoff, per
chain_deadline.py's docstring), so every returned 429 is followed by more traffic.

Spend log, rows with room key aliases (`room-%`): failure share by hour 10-03 21h 87%, 22h 86%, 23h 65%, 00h 4.5%,
01h 74.5%, 02h 79%, 03h 82%, 04h 82%, 05h 43%, 06h 5%, 07h 0.3% (rows are attempts, so an upper bound on
request-level failure).

### 1.7 Latency and timeouts (7 days)

```
deployment (model)                     ok     p50   p95   p99   max    Timeout rows
nemotron-3-super-120b-a12b (NIM)     12115    3.3  12.0  30.5   250      6
kimi-k3 (NIM)                          680   40.2 208.4 327.2   361    125
glm-5.3 (NIM)                          530   30.3 100.0 146.7   244     30
gpt-oss-20b (NIM)                     4316    6.6  59.5 215.8   350     59
nemotron-3-ultra-550b-a55b (NIM)      1431    3.0  22.9  54.9   255      0
mistral-code-latest                    662    1.4   7.2  12.5    44      1 (24h)
```

Rows carry `timeout: 120` (lane rows), 300 (lead), 60-90 (small providers). Successes beyond the row timeout
(kimi 361 s) exist because the timeout bounds a read, not a stream. Journal, 24 h: `chain_deadline:` 411 stops
(280 after 2 attempts, 94 after 4); "Timeout" mentioned 478 times. (Operator: 905 and 703 over a longer window.)

Housekeeping found on the way, out of scope here: 2,438 `KeyNotFoundError` rows in 24 h are invalid or deleted
proxy tokens (stale room keys); not a provider problem.

## 2. P2: an exhausted lane waits for its earliest return

### Design

New module `devtools-stacks/litellm/lane_wait.py`, registered in `litellm_settings.callbacks` of
`devtools-stacks/litellm/config.yaml` (replacing `rpm_gate.handler`). Like `chain_deadline.py`, the work is a
class-level wrap of the Router, once, guarded by a `_rig_*` flag.

Wrap `Router.async_function_with_fallbacks` (the outermost per-request entry; confirmed at router.py:6555):

```
async def _with_wait(self, *args, **kwargs):
    while True:
        try:
            return await _orig(self, *args, **dict(kwargs))      # a copy: the callee pops keys
        except Exception as error:
            if not exhausted(error): raise                       # see below
            until = earliest_return(self, chain_of(self, requested_group))
            left = chain_deadline.deadline_of(kwargs) - MIN_LINK_SECONDS - now()
            if not may_wait(kwargs) or until is None or until - now() > left:
                raise LaneOutOfQuota(until)                      # 429, Retry-After: until - now
            await sleep(until - now() + jitter(0, 2))            # woken early if a pace slot frees
```

- `exhausted(error)`: the final error is `RateLimitError`, `RouterRateLimitError` or `RouterRateLimitErrorBasic`, or
  its text contains "No deployments available" / "no healthy deployments", and the error is not a
  `_rig_chain_stop` (chain_deadline's own stop) and not a client error (4xx other than 429).
- `chain_of`: reuse `rpm_gate.chain_of` (walks `router.fallbacks`, bounded by MAX_CHAIN 16); move it into
  `lane_wait.py`.
- `earliest_return(router, chain)`: the minimum over every deployment of every group in the chain of
  `cooldown.timestamp + cooldown.cooldown_time` (from `router.cooldown_cache.get_active_cooldowns`, the same read
  `cooldown_bound.publish()` uses) and, once P1 exists, `pace_gate.next_free_at(pool)`. If a deployment has no
  cooldown and no pace pool (it 429'd but is still under its 12 allowed fails), its return is `now + backoff`
  with backoff 2, 4, 8 s. `quota_gate` removals (provider spent until T) contribute T from its own reader
  (`quota_gate.spent_now`); a T beyond the deadline gives an immediate `LaneOutOfQuota(T)`.
- `may_wait(kwargs)`: carries over `rpm_gate.waits_allowed` (room keys `room-<8hex>-`, the bridge's `oh-telegram-`
  key). Interactive chats and the master key keep today's instant answer, for the reasons in rpm_gate's docstring
  (open-webui has no timeout; maintenance tools have their own).
- The clock is `chain_deadline`'s `rig_chain` record in the request metadata. The wrapper never extends it: the
  first pass stamps it, every re-entry passes through `Router.make_call`, whose existing check refuses a new
  attempt with less than 20 s left. The wait therefore never outlives the request.
- `LaneOutOfQuota`: a `litellm.RateLimitError` subclass (status 429) with message "all providers for lane <name>
  are out of quota until <ISO T> (<n> s)" and the `retry-after` header set, so the room's SDK backs off for the
  right time instead of 8 s.
- One journal line per request that waited (`lane_wait: <alias> waited <s> s for <group> (cooldown|pace|quota)`,
  and `gave up ... until T`). Counting from the journal, like rpm_gate, so no second set of books.

### Files and functions

- Add `devtools-stacks/litellm/lane_wait.py`: `exhausted`, `earliest_return`, `chain_of` (moved), `may_wait`
  (moved), `_with_wait`, `LaneOutOfQuota`, `handler`.
- `devtools-stacks/litellm/chain_deadline.py`: add `deadline_of(kwargs)` (a two-line public wrapper over `_state`;
  `chain_deadline_of(litellm_params)` already exists for params; the wrapper takes call kwargs) and nothing else.
- `devtools-stacks/litellm/config.yaml` and the live `/etc/litellm/config.yaml`: replace `rpm_gate.handler` with
  `lane_wait.handler` in `litellm_settings.callbacks` (after `chain_deadline.handler`; the wrap order matters,
  see risk).
- Delete (a replacement deletes what it replaces): `rpm_gate.py` (498 lines), `.rpm-gate-test.py`,
  `.rpm-gate-cost.py`, `.rpm-gate-live.py`, `.rig-model-91-race-check.py`,
  `.rig-model-91-concurrency-flash3.py` under `devtools-stacks/litellm/`; the `RPM_WAIT_*`
  references in `chain_deadline.py`'s docstring and `litellm-reload`; `rpm_gate` mentions in `TROUBLESHOOTING.md`.
  The declared-`rpm` admission race (rig-model-91) it fixed concerns by-name groups with a declared `rpm`; with
  `lane_wait` the router's own refusal (`RouterRateLimitErrorBasic`) is an `exhausted` error and is waited out
  at the end of the chain, so the race loses its victim. Verify with the by-name `flash-3` test of rig-model-91
  before deleting; if it still fails keep only `deployment_admit` (about 60 lines) until P1 absorbs it.

### Expected effect

- Caller-visible 429s: 3,141 in 24 h (40% of completions) and 11,094 chain-ending "No deployments" requests.
  Each such request now waits up to the cooldown (60 s) and re-walks the chain, up to 220 s total, or returns one
  precise 429 with `retry-after`. Rooms stop turning each failure into five more requests (the amplification:
  peak 676 returned 429s/hour while 161-420 succeeded).
- It does not add capacity. When demand exceeds supply for hours (10-03 21h to 10-04 05h: about 650 attempts/h
  against about 150 ok/h) most waiting requests still end in `LaneOutOfQuota`. The gain there is that the room
  receives one accurate "back at T" per attempt window instead of a storm; the queue is bounded because every
  waiter dies at its own 220 s.
- Memory: 700 requests/h each sleeping up to 220 s is at most about 45 concurrent sleepers.

### Risk

1. Re-entering `async_function_with_fallbacks` re-runs the head's `make_call`. `chain_deadline` keeps one clock per
   request, so the loop is bounded, but a request that was a stream and had begun answering must never be retried:
   `exhausted` is false once any chunk was sent (the error is then not raised by the Router in this path; assert in
   the test that a started stream passes through).
2. Wrap order with `chain_deadline`/`stream_deadline` and the proxy's own timeout: a client that hangs up cancels
   the task during `sleep`; `CancelledError` must propagate (do not catch `BaseException`).
3. `LaneOutOfQuota` must be a class the room's SDK treats as a rate limit (status 429): check by name in the live
   smoke, not by assumption.
4. Waiting hides quota exhaustion from the bridge's watch. Mitigated by the journal line and P4's metrics.

### Rollback

One line: put `rpm_gate.handler` back in `callbacks` (it is deleted in the same commit, so the rollback is
`git revert` of that commit plus `litellm-reload`). Keep `rpm_gate.py` as a file for the first week and delete it
in a second commit once P4's numbers are in; the deletion is a separate, revertable step.

## 3. P1: pace each key and model

### Measured basis and the unit of pacing

The measured edge is per model (finding 1) and sustained about 2.5-3.5/min for super (finding 3); the documented
account figure (`provider_rpm: nim: 40`) was exceeded (57 in one minute) so it is no constraint on the data. The
pool is therefore `(key env var, upstream model)` for providers that count per model, and `(key env var, "*")` for
providers that count per account. `providers.yaml` already has both ideas: `provider_rpm`, `model_limits`,
`per_model_providers`; they are the single source of truth for the starting budget, so no new table.

### Design

New module `devtools-stacks/litellm/pace_gate.py`:

- A pool is identified by the deployment's `litellm_params.api_key` (the `os.environ/NAME` string, name only) and
  its upstream `model`. Deployments in different lanes that share a pool share one bucket (six super deployments,
  one bucket).
- Token bucket: rate `r` tokens/min, burst `b` = 2 (a short burst, not the few hundred that H suggests the
  provider tolerates: the burst credit is not ours to spend, because spending it is what empties it).
- Taking a token: wrap `Router.async_get_available_deployment` (router.py: the one method every attempt passes
  through). After the router picked a deployment, `take(pool)`; if it fails the pick is excluded
  (`_excluded_deployment_ids` in the request kwargs, the "weighted failover exclusion" hook the router already
  honours) and the router picks again; when every candidate of the group is paced out the wrapper raises
  `RouterRateLimitError` like a cooled group, so the walk moves to the next link at once and, if it was the last,
  `lane_wait` waits for `pace_gate.next_free_at(pool)`. Short waits inside one link are not added: a link that has
  no token is skipped, the chain is the queue.
- The "queue for seconds" the owner asked for happens in `lane_wait` (one wait loop, one place), not in a second
  queue here. That is also what makes pacing and cooldown the same mechanism: a pool with no token is a virtual
  cooldown ending at `next_free_at`.
- AIMD: on a 429 from a pool, `r = max(1, r / 2)` and the pool is paced out for one refill interval; after 20
  consecutive successes with no 429, `r = min(r_max, r + 1)`. `r0` and `r_max` come from `providers.yaml`
  (`model_limits.<provider>.<model>.rpm` as `r0`; the provider figure as `r_max`; nothing declared means no pool,
  no behaviour change). State lives in memory; a snapshot goes to `/run/litellm/pace.json` for the panel and the
  P4 report (pid, pool, r, tokens, last 429), never read back as truth: a restart restarts from `r0`.
- Concurrency is not limited: successes take 2.3 s median, so at 3/min the in-flight count is about 0.1.

### Declarative change

In `devtools-stacks/litellm/providers.yaml`: add `nim` to `per_model_providers`, and
`model_limits: nim: nemotron-3-super-120b-a12b: {rpm: 3}` with a comment citing section 1.1. `model-plan`'s
`share_account_rates` keeps ignoring lane rows' `rpm` (it pops it); `pace_gate` reads the policy itself through the
loader `quota_gate.py` already uses (`POLICY_FILE`, YAML, fail open), so the planner is untouched and there is no
second writer.

### Files and functions

- Add `pace_gate.py` (`pool_of(deployment)`, `Bucket.take/next_free_at/on_429/on_success`, wrapper of
  `Router.async_get_available_deployment`, snapshot writer, `handler`).
- `devtools-stacks/litellm/providers.yaml`: the two entries above.
- `devtools-stacks/litellm/config.yaml`: add `pace_gate.handler` to `callbacks`.
- A success/429 feed: `CustomLogger.async_log_success_event` / `async_log_failure_event` in the handler, matched by
  `kwargs["model_info"]["id"]` to a pool (no extra wrap).
- Delete: nothing in this piece is a replacement except that, once the by-name `rpm` race fix of `rpm_gate`
  (`deployment_admit`) is subsumed (see P2), nothing of `rpm_gate` stays. Also candidate for removal after a week:
  the `RateLimitErrorAllowedFails: 12` setting in the live config (it exists to let the router "learn" a limit the
  pacer now knows). Do not remove it in this change: it is the safety net if the pacer is wrong.

### Expected effect

- Removes the 3,666 NIM super 429s/day (plus 193 on other NIM models; 3,901 of 7,510 NIM attempts failed that day), each of which
  also counts toward a cooldown.
- Hypothesis H: if the provider's limiter counts rejected requests, pacing should raise super's successes per hour
  above the 143-199 seen under hammering, toward the 238 of the lightly loaded hour. This is the one number the
  canary measures: super ok per hour with the pacer on (2 h at `rpm: 3`) against the 150 baseline. If ok/h stays at
  or below baseline, pacing only saves wasted calls and does not help throughput; say so in the task outcome.
- Without the pacer, P2 waits would send each woken request into the same wall; with it the woken requests spread.

### Risk

1. A wrong `r0`. Too low under-uses (a lane that could do 5/min is held at 3, but AIMD raises it by 1 after 20
   clean successes, so the cost is minutes). Too high is today's behaviour. Mitigation: floor 1, AIMD, cap.
2. The wrapper sits on the hottest path of the gateway. Budget: `.rpm-gate-cost.py` measured the old fast path at
   150-230 us; require the same ceiling in the test.
3. `_excluded_deployment_ids` semantics in 1.99.0 (popped from `request_kwargs` inside the healthy-list
   computation): verify in the tier-1b test with the real Router before relying on it; if it is not clean, apply
   pacing to single-deployment groups only (all `-fb<N>` rows), which is where the flood happened.
4. Pool identity by `api_key` string: two rows using different env vars for the same account are two pools
   (safe direction: more permissive).

### Rollback

Remove `pace_gate.handler` from `callbacks` and reload; the providers.yaml entries are inert without the module.
`litellm-reload` is the existing path (drained).

## 4. P3: adaptive timeout and demotion, never removal

### Design

New module `devtools-stacks/litellm/lane_adapt.py`; one state file `/etc/litellm/lane-adapt.json`.

Slot key: `<group>|<litellm model>` (for example `reasoning-fb2|nvidia_nim/nvidia/nemotron-3-super-120b-a12b`).
Not the router's `model_info.id`, which is a hash of the row's params (including `timeout`) and changes whenever the
planner rewrites the row.

State per slot: `{mult: 1.0, wins: 0, demerits: 0, changed: <epoch>}`.

- On a `litellm.Timeout` for the slot (seen in `async_log_failure_event` and in the `make_call` wrap that
  chain_deadline already has): `mult = min(MAX_MULT, mult * 1.25)`, `demerits += 1`, `wins = 0`.
- On a success: `wins += 1`; at 5 consecutive wins `mult = max(1.0, mult / 1.25)`, `demerits = max(0, demerits - 1)`,
  `wins = 0`. A slot idle for 6 h (`changed` older) decays one step per check, so a stale penalty cannot outlive the
  evidence.
- Applying the timeout: wrap `Router._get_timeout` after chain_deadline's wrap (import order: `lane_adapt`
  registers after `chain_deadline`, so its wrapper is outermost and chain_deadline's cap on what is left of the
  budget still applies last, to the multiplied value). Ceiling is the chain budget itself (240 s), nothing separate.
  A `timeout: 120` row reaches the ceiling after 4 timeouts (1.25^4 = 2.44).
- Applying demotion: wrap `Router._get_fallback_model_group_from_fallbacks` (router.py, returns the fallback
  list for a group): return the same list stably sorted by the max `demerits` of the group's slots, so equal
  demerits keep the planner's order and nothing is ever dropped from the list. The head group (the requested lane
  name) is not movable by this: it holds the head at `weight` 20 and the standby at 1 (`HEAD_WEIGHT`,
  `STANDBY_WEIGHT`, model-plan 4336), so a head is demoted by lowering its in-memory `weight` to
  `max(1, 20 >> demerits)`; at 1 it shares the group 50/50 with the standby and stays in. Never zero, never
  removed. The change is made on the live router's row dict at load and on each state change, so a reload (which
  rebuilds the rows from the planner's file) starts clean and re-applies the overlay. (Open question 2.)
- The last live link is never removed: the module only reorders and stretches, it has no remove operation. The
  removal paths that exist (router cooldown, `quota_gate` spent providers, `model-plan` denial) are other owners;
  the invariant for them is covered by P2 (an all-cooling chain waits, an all-spent chain says "until T").

### Who owns what (no two writers on the lane order)

| Thing | Single writer | Mechanism | Readers |
|---|---|---|---|
| Lane membership and baseline order | `model-plan` (via `plan_lane`, `widen_lane`, `quota-replan` which only runs `model-plan --apply --write` under `/run/model-plan.lock`) | rewrites `/etc/litellm/config.yaml`, `litellm-reload` | everyone |
| Provider spent / back | `quota_gate` reads, `quota-replan` + `opencode-usage` + `model-daily-cap` write their own files | `async_filter_deployments` | `lane_wait` |
| Timeout multiplier, demerits | `lane_adapt` (inside the gateway process; atomic temp-and-rename, at most once per 30 s) | `/etc/litellm/lane-adapt.json` | `model-plan` read-only (may use `demerits` as a tie-break), the panel |

`quota-replan` and `widen_lane` never touch `lane-adapt.json`; `lane_adapt` never touches `config.yaml`. The
effective order is a pure function of (planner order, overlay): `sorted(planner_order, key=demerits)` is stable.
When `model-plan` rewrites the config and the router reloads, the in-memory state is rebuilt from the file at
import; slots that no longer exist are garbage collected at the next write. `model-plan` reading `demerits` is the
only coupling and is optional (not in the first version).

### Files and functions

- Add `lane_adapt.py` (`slot_of`, `load`, `save`, `on_timeout`, `on_success`, `_get_timeout`, `_fallback_group`,
  `handler`).
- `devtools-stacks/litellm/config.yaml`: add `lane_adapt.handler` after `chain_deadline.handler`.
- No change to `model-plan` in the first version.

### Expected effect (honest: the smallest of the four)

Seven-day Timeout-class rows: kimi-k3 125 of 805 attempts (15.5%), glm-5.3 30 of 560 (5.4%), gpt-oss-20b 59 of
4,375 (1.3%), others under 20: 256 timeouts a week out of about 19k NIM-class calls, of which a retry at a longer
timeout can recover only those whose real latency lies under the 240 s ceiling (kimi p99 327 s: some will not).
Chain stops: 411/24 h (280 after only two attempts: two slow links ate the budget); demotion makes the second and
later links the fast ones, which is where those stops come from. The aim is graceful behaviour for slow models
(never starve them) more than a throughput gain; this is why it comes last.

### Risk

1. Raising timeouts spends the request clock: one slow link at 240 s leaves nothing for the next. Mitigation: the
   ceiling is the *remaining* chain budget, and demotion pushes that link behind faster ones after the first
   timeout.
2. A flapping model ping-pongs. Mitigation: five wins to decay, `demerits` decays by 1 per 6 h idle, never a jump.
3. File corruption: write temp-and-rename; a unreadable file means no overlay (fail open, order and timeouts as the
   planner wrote them).
4. Unknown 1.99.0 detail: `_get_fallback_model_group_from_fallbacks` is called per fallback step; the wrap must be
   O(list) with no I/O. The state is read from memory only.

### Rollback

Remove `lane_adapt.handler` from `callbacks`, reload; delete `/etc/litellm/lane-adapt.json`. The config on disk was
never touched.

## 5. P4: the no-stall invariant as a test, and the live metrics

### The invariant

For any request that carries a chain clock (`rig_chain`), in any state of its chain: every link cooling, every link
slow, every link paced out, or a mix, the proxy returns within `deadline + 1 s` either an answer or a
`LaneOutOfQuota` whose "until T" equals the earliest instant any link could accept the request, and it never returns
the bare "No deployments available ... Try again in 60 seconds" while any link will return before the deadline.

### Test tiers

- Tier 1 (`rig/run-tests --tier 1`; litellm is not installed in the suite, per `tests/test_chain_deadline_overrun.py`
  and `tests/test_quota_gate.py`): `tests/test_gateway_no_stall.py` with a stand-in `Router` (the real module code,
  a fake clock, `sleep` injected) and a table of scenarios: (a) all links cooling, earliest return at 15 s: answered
  after one wait; (b) all cooling, earliest return beyond the deadline: `LaneOutOfQuota` with the right T and
  `Retry-After`; (c) head slow (timeout), later links fast: answer in time; (d) every link slow: error at the
  deadline, not after; (e) a started stream is never retried; (f) a non-room caller gets the instant answer; (g) pace:
  50 concurrent requests on a 3/min pool yield at most `burst + 3` calls to the provider stub per minute and the rest
  wait or fall to the next link; (h) lane_adapt: timeout x1.25 per step to the ceiling, decay after 5 wins, the last
  link never removed, stable order; (i) state file with two writers' shapes (planner order changed between loads)
  gives the same effective order.
- Tier 1b ("real Router, fake providers"; run only on the 109 slot with `uv run --with litellm==1.99.0`, marker
  `needs_litellm`, skipped elsewhere): the same scenarios against `litellm.Router` with `mock_response` /
  custom-provider stubs that return 429 or sleep, to prove the wraps hit the real seams
  (`async_function_with_fallbacks`, `async_get_available_deployment`, `_get_timeout`,
  `_get_fallback_model_group_from_fallbacks`, `_excluded_deployment_ids`). This is where 1.99.0 detail risks die.
- Tier 4 (live, read-only, `rig/model-lane-smoke`): after rollout, one real request per lane through the gateway
  with the lane artificially emptied is not allowed (read-only); instead assert the metrics below and that `lane_wait`
  appears in `callbacks` of the running proxy. No test run happens on the operator's workstation (memory: local runs
  killed WSL three times); 109/105 slots only, at most two agents.

### Live metrics after rollout

One read-only script, `devtools-stacks/litellm/llm-stats --stall` (the file exists; one more flag, no new tool),
prints three lines for a window (default 1 h and 24 h) and writes the same into the daily health notice:

1. `No deployments`: the count of `router.py:6538 ... No deployments available` journal lines per hour.
   Baseline: 11,094 per 24 h, peak 3,030/h. Target: below 1% of completions; after P2 every one of these is either
   a `lane_wait: waited` or a `lane_wait: gave up ... until T` line, so also report those.
2. 429 rate per key and per (key, model): spend log, `error_code='429'` over attempts per hour, grouped by the
   provider and model. Baseline: NIM super 64.5% (3,666/5,678), other NIM models 0-4%, OpenRouter 1,662 of
   3,620 attempts. Target: super under 10% once the pacer is on; any single pool above 20% for 30 min raises a notice.
3. Room calls that fail: the access log `POST /chat/completions ... 429` count over all `/chat/completions`
   per hour (request level, unlike the spend log). Baseline: 3,141 of 7,809 (40%); peak hour 676 429s against 161
   200s. Target: below 5% outside a real all-providers-out event, and every remaining 429 carries "until T".

Also watch, for the pacer, the `/run/litellm/pace.json` `r` per pool (a pool pinned at 1 for hours is a provider in
trouble, not a bug) and, for P3, how many slots have `mult > 1.5`.

## 6. Open questions (where I am least sure)

1. Is NIM's throttle really per model with a sustained 2.5-3.5/min, and does hammering lower it? Everything in P1's
   numbers rests on the spend log, whose failure rows carry no duration and no headers. A 429 might not be instant,
   and the "burst then collapse" shape could be NIM-side load shedding that varies by hour (the 00:10-00:50 UTC
   window was fully accepted at 2-6/min). A controlled probe of the provider (a few direct calls per minute for
   ten minutes, recording status, timing and headers) would settle it but is not read-only, so I did not run it.
   P1's canary is built to test H instead of assuming it.
2. Demotion of a lane head. A head group (`reasoning`) is requested by name; the fallbacks wrap can reorder only the
   links behind it, and the head is demoted by in-memory `weight` (20 down to 1, then 50/50 with its standby, never
   below). A slow head therefore keeps about half of the lane's first tries however badly it behaves, because the
   standby is the same planner's first fallback link. Is that enough, or should the planner own head changes via a
   `demerits` tie-break (a `model-plan` change, which reintroduces a second writer of the order through the
   config)? I chose the overlay because the two-writer problem is the one the owner named, but a head that times
   out 100% of the time deserves a harder rule than weight 1.
3. Re-entering `async_function_with_fallbacks` from a wrapper. It keeps the whole proxy request, hooks and logging
   in one pass, but it re-runs the router's pre-call bookkeeping (usage counters, `failed_calls` counters) for each
   pass, and I verified neither the streaming case nor that a re-run leaves `failed_calls` TTLs sane. The tier 1b
   test must cover both before it ships; if it cannot, the fallback design is to wait inside
   `async_get_available_deployment` of the last link only (a smaller seam, but blind to later links).

## 7. Order of work and cross-checks

1. P4 tier-1 test first (it fails), then P2 until green; deploy P2 alone, observe 24 h (metrics 1 and 3).
2. P1 with a 2 h canary on super only (`rpm: 3`), compare super ok per hour (H); then widen to the other pools.
3. P3 last, behind the metrics, after the first week of data on timeouts and demerits.

Existing mechanisms this must not duplicate (checked): `cooldown_bound` (stays, publishes the cooldown ends
`lane_wait` reads), `quota_gate` (stays, supplies "spent until T"), `chain_deadline` (stays, supplies the clock),
`model-plan share_account_rates` (stays, by-name groups; lane rows keep no `rpm`), `rig-model-2026-09-27-a-router-
cooldown-still-has-no-success-based-early-lift` (a proposal this design makes unnecessary for the cases that
matter: a waiting request retries at the cooldown's end and a success on a paced pool restores its rate; close it
when P2 ships), `rig-model-2026-10-03-five-policy-writers-share-no-lock` (the ownership table in section 4 keeps
`lane-adapt.json` out of that set).

## Appendix A: the queries behind section 1

Runner: `su postgres -c "psql -d litellm"` inside CT 104, through `ssh root@192.168.1.152 "pct exec 104 -- bash -c ..."`,
SQL piped in base64; read-only `select`s. `W` below stands for
`"startTime" > (now() at time zone 'UTC') - interval '24 hours'`. The spend log held 144,645 rows,
2026-08-03 to 2026-10-04 07:59 UTC, when the first query ran.

```sql
-- Q1 per model, ok/fail/fail%, median seconds
select model, count(*) filter (where status='success') ok, count(*) filter (where status='failure') fail,
  percentile_cont(0.5) within group (order by extract(epoch from "endTime"-"startTime"))
    filter (where status='success') ok_med_s
from "LiteLLM_SpendLogs" where W and custom_llm_provider='nvidia_nim' group by 1 order by 2+3 desc;

-- error classes
select metadata->'error_information'->>'error_class', metadata->'error_information'->>'error_code', count(*)
from "LiteLLM_SpendLogs" where W and custom_llm_provider='nvidia_nim' and status='failure' group by 1,2 order by 3 desc;

-- Q2 for each super 429, successes of any NIM model (same key) in the preceding 60 s
with f as (select "startTime" t from "LiteLLM_SpendLogs" where model='nvidia_nim/nvidia/nemotron-3-super-120b-a12b'
             and status='failure' and metadata->'error_information'->>'error_code'='429' and W),
     s as (select "startTime" t, model from "LiteLLM_SpendLogs" where custom_llm_provider='nvidia_nim' and status='success'),
     j as (select f.t, count(s.t) any_ok, count(s.t) filter (where s.model like '%nemotron-3-super%') super_ok
           from f left join s on s.t between f.t - interval '60 seconds' and f.t group by f.t)
select count(*), percentile_cont(array[0.1,0.5,0.9,0.99]) within group (order by any_ok),
       percentile_cont(array[0.1,0.5,0.9,0.99]) within group (order by super_ok) from j;
-- result: n=3903, any_ok {1,3,10,33}, super_ok {0,3,6,31}

-- Q3 failure share against own attempts in the prior 60 s (self-join on super attempts, width_bucket into
-- 0,5,10,15,20,30,45,60,90): results in section 1.1.

-- Q4 per hour and per 10 minutes: count(*) filter (where status='success') / (status='failure') grouped by
-- date_trunc('hour', "startTime") and by date_trunc('hour') + floor(minute/10)*interval '10 minutes'.
-- per minute, minutes with a 429: 694 minutes seen, 410 with a super 429; max super ok in a minute 57;
-- other NIM models 1,585 ok and 193 429s in the same 24 h.

-- Q5 are failure durations real?
select status, count(*), count(*) filter (where "endTime"="startTime"), max(extract(epoch from "endTime"-"startTime"))
from "LiteLLM_SpendLogs" where W group by 1;
-- failure 8521 rows, 8444 zero duration, max 0.00 s; success 6651, none zero, max 249.68 s

-- who asked: model_group of super calls (reasoning, code, review, plan and their -fb1 links)
select model_group, status, count(*) from "LiteLLM_SpendLogs"
where W and model='nvidia_nim/nvidia/nemotron-3-super-120b-a12b' group by 1,2 order by 3 desc;

-- 7 day latency per deployment (section 1.7)
select model, count(*) filter (where status='success'),
  percentile_cont(array[0.5,0.95,0.99]) within group (order by extract(epoch from "endTime"-"startTime"))
    filter (where status='success'), count(*) filter (where metadata->'error_information'->>'error_class' ilike '%timeout%')
from "LiteLLM_SpendLogs" where "startTime" > (now() at time zone 'UTC') - interval '7 days'
  and call_type in ('acompletion','completion') group by 1 order by 2 desc limit 14;
```

Journal and files (CT 104):

```
journalctl -u litellm --since "24 hours ago" -o short-iso | grep "No deployments available for selected model" | grep "Router:ERROR" | cut -c1-13 | sort | uniq -c
journalctl -u litellm --since "24 hours ago" -o cat | grep -o 'POST /[a-z/_0-9.]* HTTP/1.1" [0-9]*' | sort | uniq -c | sort -rn
journalctl -u litellm --since "24 hours ago" -o cat | grep "rpm_gate: .*saturated"        # 27 lines, no successful wait
grep -n "..." /root/.local/share/uv/tools/litellm/lib/python3.12/site-packages/litellm/{router.py,router_utils/cooldown_handlers.py,router_utils/cooldown_cache.py,utils.py,router_utils/client_initalization_utils.py}
python3 (PyYAML) over /etc/litellm/config.yaml and config.yaml.bak-quota-20261004: group deployments by the api_key env NAME
cat /run/litellm/cooldowns.json   # pid, 80 groups, 0 cooldowns at 10:59 EEST
```

A temporary file written by one command (`/tmp/j24.txt` in CT 104, a journal copy) was removed in the next command.
No other write was made on any host.
