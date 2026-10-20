---
id: rig-model-2026-09-22-a-half-hour-cap-cannot-guard-a-twenty-a-day-quota
project: free-llm
source: measurement
severity: critical
depends_on: []
evidence:
  - "`model-daily-cap` exists to do exactly this job and runs every 30 minutes. Its own log, 2026-09-22:
    `removed gemini/gemini-3.6-flash: 345 of 20 in a day (rule \"gemini-3.6-flash\")` and
    `removed gemini/gemini-3.5-flash: 267 of 20 in a day`. It parked them correctly - **after they had
    been used 17x and 13x over their daily allowance.**"
  - "The granularity is the defect. The allowance is 20 requests a day; the guard samples every 30
    minutes from `LiteLLM_SpendLogs`. A single room spends 20 calls in about two minutes, so by the
    first sample the quota is already gone and the provider is answering 429."
  - "Parking is not free either: the same run logged `Wrote /etc/litellm/config.yaml in one step` and
    `Proxy restart: ok` at 08:18:54. Rewriting the config and restarting the router is what makes an
    alias briefly absent - and three rooms died the same night on
    `LLMBadRequestError: Invalid model name passed in model=review`, which is precisely that window."
  - "Coverage is partial. Cross-referencing `config.yaml` against `providers.yaml`: **43 distinct
    models declared, 16 `model_capacity` entries**. 23 models carried traffic in 24 h with **no
    declared capacity at all** - 107 calls `nemotron-3-ultra-550b-a55b`, 20 `qwen3:8b`, 16
    `gpt-oss-120b`, 16 `ling-3.0-flash-vl:free`, 14 `codestral-2508`, and 18 more, 253 calls in total.
    `model-daily-cap` can only park what it has a number for, so none of those can ever be capped."
  - "`unknown_capacity_grace: 20` in `providers.yaml` is what an unknown model is treated as. Nothing
    reports which models are relying on that grace, so a model with no real limit written down is
    indistinguishable from one deliberately set to 20."
  - "Ten declared models were never called in 24 h, several with real headroom that is simply unused:
    `gpt-5.6-luna` (capacity 341), `qwen3.8-max` (27), `kimi-k3` (16), plus `deepseek-v4-pro`,
    `devstral-medium-latest`, `glm-5.2:free`, `grok-4.7`, `mistral-medium-latest` with no capacity
    recorded."
  - "A standing error in every run, unrelated but visible: `[!!] not in the catalogue: github_copilot -
    re-run model-catalog without --provider`."
acceptance: "a model whose daily allowance is 20 is withdrawn from the chains before it exceeds it -
  shown by a run where the recorded count at withdrawal is at or under the allowance, not multiples of
  it; and the list of models with no declared capacity is reported somewhere a person sees."
generated_by: measurement
proposed_on: 2026-09-22
---

# A half-hour cap cannot guard a twenty-a-day quota

The mechanism is right and the arithmetic is not. `model-daily-cap`'s own docstring names this exact
failure as its reason for existing — *"Gemini's twenty-a-day was spent on benchmarking and every tier
kept routing to it, paying a 429 per step before falling through"* — and it still happens, because a
30-minute sample cannot bound a 20-request budget.

## The full chain, as measured tonight

1. Gemini flash models are capped at 20 requests a day (`model_capacity`).
2. Rooms spend **345** and **267** calls through them.
3. Thirty minutes later `model-daily-cap` notices and withdraws them.
4. Withdrawing rewrites `config.yaml` and restarts the proxy.
5. During that restart the `review` alias is momentarily absent, and rooms calling it receive
   `Invalid model name passed in model=review`.
6. Rooms without an active lane-wait die there.

So the guard that exists to prevent the outage also supplies its final step. That is not an argument
for removing it — it is an argument for catching the spend *before* the 429, so the withdrawal happens
on a quiet router rather than a busy one.

## What would actually bound it

The gateway already knows the count at call time; only the guard is late. Options, cheapest first:

* **Count in the call path, not on a timer.** A pre-call hook that refuses a deployment already at its
  daily allowance costs nothing extra — the router is deciding anyway — and it bounds the spend at the
  allowance rather than at 17x it. `enable_pre_call_checks: true` is already set, so the hook point
  exists.
* **Sample proportionally.** A 20/day model needs a sample far tighter than 30 minutes; a 14400/day
  model does not. The interval could follow the smallest allowance in play rather than one flat 30.
* **Withdraw without a restart.** If a deployment can be taken out of a chain without rewriting
  `config.yaml` and bouncing the router, step 5 disappears entirely.

## And the models nobody has numbers for

Twenty-three models are carrying real traffic with no declared capacity, silently treated as
`unknown_capacity_grace: 20`. Two things follow, and the owner asked for both:

* **Report them.** A model with no recorded limit should be named — in the panel, in the overseer
  digest, wherever a person looks — so its real allowance can be found from the provider's
  documentation and written down, rather than inherited from a default nobody chose.
* **Use the spare.** Ten declared models went uncalled for a full day, three of them with recorded
  headroom (`gpt-5.6-luna` 341/day, `qwen3.8-max` 27, `kimi-k3` 16). When a lane's models are spent,
  those are candidates the chains do not currently reach.

## Checked, 2026-09-27 - the sibling counter fix does not make the pre-call guard small

Asked to check whether fixing `rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal`
(the counter half, done this session - `model-usage-json`'s `allowances[]` now reads a model's own
`model_capacity` instead of its provider's blended `capacity`) shrinks this task's own core ask, "a
pre-call hook that refuses a deployment already at its daily allowance". It does not, and the two fixes do
not overlap:

* the counter fix corrects a **dashboard/scheduler snapshot** - `usage.json`, refreshed every 15 minutes,
  read by `rig-autodispatch` at **dispatch time**, to decide whether to *start a new room* on a lane. Its
  own tolerance for staleness is the whole point (`SNAPSHOT_MAX_MIN`); the file being a few minutes old is
  fine because the question it answers is coarse and infrequent.
* this task's ask is a check **inside the router's own request path**, once per call, for a request
  already in flight on an already-running room. It has none of that slack: `enable_pre_call_checks` runs
  synchronously before every single call, so the count it reads has to be current to the request, not to
  the last 15-minute snapshot - the exact gap `model-daily-cap`'s 30-minute sample already fails on, at a
  much smaller allowance (20/day, spent in about two minutes by one room).
* nothing this session added gives the router a *fast* current count. `model_cap_for()` only chooses which
  ceiling applies once a count already exists; the count itself still comes from `LiteLLM_SpendLogs` over
  `psql`, the same query `model-daily-cap` already pays 30 minutes at a time specifically because it is
  too slow to run on every call (`model-usage-json` itself takes a live Postgres round trip per snapshot,
  not per request). A real pre-call guard needs its own fast counter - in-process or shared across
  workers, incremented on every accepted call, read with no query - which is new work this fix does not
  touch and does not make smaller.

So: not done here. What would make it small is a follow-up that gives the pre-call hook a cheap counter to
ask. The gateway already has the right shape of extension point, live: `rpm_gate.py`, `cooldown_bound.py`,
`local_window.py` and `chain_deadline.py` are all `litellm.integrations.custom_logger.CustomLogger`
subclasses hooked at `async_pre_call_hook`, so a `daily_cap.py` alongside them is a small module, not a new
kind of thing. But `rpm_gate.py` says plainly why it "keeps no counter of its own" - it reads the router's
*own* per-minute cache (`Router.cache`, `ttl=60`, written by `_update_usage`) rather than counting
anything itself, because a request-path check has to be fast, and nothing on this gateway keeps a fast,
concurrent-safe *daily* count the same way: `model-daily-cap` and `model-usage-json` both pay a live
Postgres round trip, on a timer, for exactly that reason. The new work a pre-call daily guard needs is
that counter - in-process or shared across the proxy's workers, incremented once per accepted call,
decayed at UTC midnight, read with no query - and neither this session's counter fix nor any existing
module provides it.

## Closed 2026-10-13 (triage): obsolete

Reason: quota_gate.py:36,110 holds model after first 429 incl. PerDay quotaId, in memory, no restart
