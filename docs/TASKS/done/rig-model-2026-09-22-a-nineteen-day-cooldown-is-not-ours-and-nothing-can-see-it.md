---
id: rig-model-2026-09-22-a-nineteen-day-cooldown-is-not-ours-and-nothing-can-see-it
project: free-llm
source: measurement
severity: critical
depends_on: []
evidence:
  - "**The 19.8-day cooldown is opencode.ai's, not Google's.** Measured over 7 days of
    `LiteLLM_SpendLogs`, retry values parsed out of `metadata->'error_information'->>'error_message'`:
    `openai` 90 rows carrying a value, min 120.0 s, max **1714459 s**, avg 1428773 s, 89 of 90 over 300 s,
    75 over an hour; the router's own `<empty>`-provider rows 83 values, max **1710806 s**;
    `gemini` 39 values, min 0 s, **max 59 s**, avg 23.3 s, none over 300 s. Google's `retryDelay` has never
    once exceeded a minute on this gateway."
  - "The largest single group: 74 rows, alias `review`, provider `openai`, retry 1714459 s, and 82 rows
    alias `review`, provider empty, `RouterRateLimitError`, `No deployments available for selected model,
    Try again in 1710806 seconds. Passed model=review. pre-call-checks=True, cooldown_list=[4 deployments]`.
    1,714,459 s is 19.84 days - a value shaped like an absolute epoch delta leaking through a field that is
    read as a duration, which the router then honours as a cooldown."
  - "**`router_settings.cooldown_time` is 60 and is not what is in force.** `/etc/litellm/config.yaml`
    carries `cooldown_time: 60`, `allowed_fails: 4`, `allowed_fails_policy.RateLimitErrorAllowedFails: 12`,
    `retry_policy.RateLimitErrorRetries: 1`. LiteLLM prefers the provider's retry-after over the configured
    value, so one refusal retired four deployments for 19.8 days while the file says one minute."
  - "**Nothing on this rig reads a cooldown.** `grep -rlisF` over `/usr/local/bin`, `/etc/litellm/*.py` and
    `/usr/local/lib/free-llm`: `retry-after` and `Retry-After` match only `/usr/local/bin/uv`. `Try again
    in` matches nothing at all. `retry_after` matches six tools - `model-daily-cap`, `model-guard`,
    `model-plan`, `model-widen`, `policy-drift`, `rig-health` - and in every one of them it is the *policy's
    own* `paused:` field, a UTC date we write ourselves (`model-daily-cap:1556 due = str(rule.get(
    \"retry_after\") or \"\")`, `policy-drift:71 \"a pause is active while the UTC date is before
    retry_after\"`). The provider's header and the router's cooldown list are two different things from that
    field, and neither has a reader."
  - "`model-refusals` is the tool closest to this job - it runs every 30 minutes and withdraws routes that
    refuse real requests - and `grep -n -i 'retry.after|retry_after|cooldown|Try again in|seconds'` over it
    returns **nothing**. It reasons entirely from spend-log failure rates, so a deployment that is cooled
    down and therefore making no calls at all looks, to it, like a deployment with no failures."
  - "Consequence, measured: the alias stays advertised. `/v1/models` listed `review` throughout, while the
    router held 4 of its deployments in `cooldown_list` and answered every call
    `No deployments available`. Two different dead states - `Invalid model name` (absent from the router)
    and `No deployments available` (present, nothing healthy) - and `/v1/models` cannot tell them apart,
    because it lists model groups, not healthy ones."
acceptance: "a deployment held in the router's cooldown for longer than one fallback chain is worth is
  reported by name, with its remaining cooldown, somewhere a person and `model-plan` both read - and a lane
  all of whose deployments are cooled down stops being advertised as available, or is advertised with that
  fact attached. Proven by putting one deployment into a long cooldown deliberately and showing both, not by
  waiting for the next incident."
generated_by: measurement
proposed_on: 2026-09-22
---

# A nineteen-day cooldown is not ours, and nothing on the rig can see it

## First, a correction to the record

`rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal` reads as though the 19.8-day
cooldown came from Google alongside the Gemini 429s. It did not. Measured over seven days:

    provider  values   min        max          avg        >300s   >3600s
    openai        90   120.0 s    1714459 s    1428773 s     89       75
    <empty>       83   120.0 s    1710806 s    1690195 s     82       82
    gemini        39       0 s         59 s       23.3 s      0        0

Google's refusals carry a `retryDelay` that has never exceeded **59 seconds** on this gateway. The
1,714,459-second value comes from `openai` - which on this rig means `https://opencode.ai/zen/go/v1`, the
paid subscription lane, refusing with `Go usage limit exceeded`. The router's `<empty>`-provider rows at
1,710,806 s are its own restatement of the same number once it had put those deployments in
`cooldown_list`.

That matters for what to do about it. A Gemini quota needs a per-model day counter. A 19.8-day
subscription-window refusal being honoured as a per-deployment cooldown needs a ceiling.

## The gap

`cooldown_time: 60` is in the config and is not what happens. LiteLLM honours the upstream value, so a
single refusal from a monthly-window provider retires a deployment for longer than any fallback chain can
bridge, longer than `wait_for_lane`'s 70-minute bound, and longer than the incident that caused it.

And once it has, **no tool on this rig can find out**. The search is exhaustive above and the result is
blunt: the only occurrences of `retry_after` are our own `paused:` dates, and `Try again in` - the exact
phrase the router prints - appears in no tool at all. A deployment cooled down for 19.8 days is:

* invisible to `model-refusals`, which reads failure *rates*, and a cooled-down deployment makes no calls,
  so its rate is a clean zero;
* invisible to `model-daily-cap`, which counts a daily allowance, and this is not an allowance;
* invisible to `model-plan`, which plans from the catalogue and the policy, neither of which knows;
* invisible to `/v1/models`, which lists model *groups* - `review` was advertised the whole time.

## The two dead states, which are not the same

Rooms died on both, twenty minutes apart, and a fix that handles one does not handle the other:

* **`Invalid model name passed in model=review`** - the alias is not in the running router. Usually
  transient: `config.yaml` is rewritten and the restart deferred (up to `PENDING_MAX = 900` s). Waiting is
  right.
* **`No deployments available for selected model, Try again in 1710806 seconds`** - the alias is in the
  router and every deployment is cooled down. Waiting is wrong; the deployment is functionally retired and
  the lane needs rebuilding or the cooldown needs overriding.

Anything that treats "the lane is unavailable" as one condition will get one of these two wrong.

## What is correct here and should be left alone

* honouring the provider's retry-after *in principle*. Ignoring a provider that says "not for a while" is
  how an account gets suspended rather than throttled. The defect is that there is no ceiling and no
  visibility, not that the value is respected.
* `allowed_fails_policy.RateLimitErrorAllowedFails: 12`. `rpm_gate.py`'s own measurement notes that
  lowering it would make the router learn a provider's 429 sooner but changes routing for every caller;
  leaving it at 12 pending its own measurement is the right call and is documented as such.
* `rpm_gate.py` reading the router's own `_async_get_healthy_deployments` rather than keeping a second set
  of books. That is the one place on the rig that does consult cooldown state, and it does it by asking the
  router instead of guessing.

## Done, 2026-09-22 - what was chosen, and the proof

**Both, split by who owns the decision.** The bound lives in the proxy, because the cooldown list exists
nowhere else (no `redis_host`; no proxy endpoint lists it). The withdrawal lives with the owner of the
quota whose reset we know - `opencode-usage`, which already flips `paid: opencode-go` above 85% and back
below 40% - rather than in `model-refusals`/`model-guard`, which would have been a second switch for the
same account. `model-refusals` is left alone: its denies are about request *size*, and it already declines
to judge a window that is all rate limits.

* `rig/a-nineteen-day-cooldown-is-bounded-and-seen.py` (gateway): `/etc/litellm/cooldown_bound.py`, a
  callback that wraps `CooldownCache.add_deployment_to_cooldown` - a cooldown longer than **900 s** is
  held for 900 s, each clamp is logged, and the router's own `get_active_cooldowns()` is published to
  `/run/litellm/cooldowns.json`; `/usr/local/bin/model-cooldowns` (the reader); `rig-health` and
  `usage.json` (`cooldowns`, additive, docs/contract.md section 2) report it.
* `rig/the-paid-switch-is-jammed-by-its-own-comment.py` (gateway): see the correction below.
* `rig/a-cooled-out-lane-is-not-dispatched-onto.py` (devtools): `rig-autodispatch` refuses a lane whose
  every alias is in `cooldowns.lanes_out`.

Proof, in order:

* **Faithful capture** (local upstream answering `429 Go usage limit exceeded`, `retry-after: 1714459`,
  litellm Router with the live `router_settings`): without the module both deployments held **1714459 s**,
  `No deployments available ... Try again in 1714459 seconds`; with it **900 s**, both published as
  clamped with the asked value; with `retry-after: 59` the bound left **59 s** untouched.
* **A real refusal, on purpose**, 23:26-23:27 EEST: 13 one-token calls to `reasoning-paid-cheap`
  (opencode.ai, purse at 100%). Calls 0-11 were `Go usage limit exceeded` (the router needs
  `RateLimitErrorAllowedFails` 12 before it cools); call 12 answered
  `No deployments available for selected model, Try again in 900.0 seconds`. Journal:
  `cooldown_bound: held reasoning-paid-cheap (openai/kimi-k2.7-code, codex-mini) for 900 s; the provider
  asked 1648602 s (19.1 d)`. `model-cooldowns`, `rig-health` (`[!] lane reasoning-paid-cheap is cooled
  out ...`, `[!] ... asked for a 19.1 d cooldown, held 15 min - that is a quota`) and `usage.json`
  (`lanes_out`, `chains_out`, back_in 883 s) all named it. The installed `rig-autodispatch` gate, fed
  that `usage.json`, answered `(False, 'lane reasoning-paid-cheap is cooled out: ... back in 12 min')`
  and still passed `review` (nim has 98.1% of its day left).
* **The withdrawal, live**: with the switch unjammed, `opencode-usage` at 23:27:58 printed
  `stepping off paid`, re-planned, and `config.yaml` went from **23** opencode.ai deployments of 85 to
  **6** of 75. It returns on its own once the monthly window resets (2026-10-11T22:23:59Z) below 40%.
* Query-engine RSS was sampled around every step: 33-34 MB throughout.

## Corrections to the evidence above

* **The value is not an epoch delta.** The first long row is 02:09:46 UTC, `Try again in 1714455
  seconds`; 02:09:46 + 1,714,455 s = 2026-10-11 22:24:01 UTC, and the monthly window resets at
  22:23:59Z. Today's real refusal asked 1,648,602 s at 20:27:17 UTC - the same instant, two seconds off.
  The provider's retry-after is an exact, correct duration to its monthly reset.
* **The quota's owner had been jammed since 2026-09-12.** `opencode-usage`'s `set_paid()` only rewrote
  an `opencode-go:` line not containing the word `paid`, and the comment it writes itself is
  `# paid for; managed by opencode-usage`. Journal: 597 runs at >= 85% with paid enabled, two flips ever
  (09-07 off, 09-12 on), and the refusal was silent. That, not the router, is why 23 routes kept
  refusing for a month-long window; the 19.8-day cooldown was the router's honest reaction to it.

## Not done here

* `/v1/models` still lists a cooled-out alias - it lists groups, and changing LiteLLM's endpoint was
  not attempted; the fact is attached in `usage.json`/`rig-health` instead, which is what the acceptance
  allows.
* `model-plan` reads `usage.json` but does not yet act on `cooldowns`.
* 6 opencode.ai deployments survive the step-off (`reasoning-paid`, `reasoning-paid-cheap`,
  `review-paid`, `bulk-fb1`, `fast-fb1`, `plan-paid-fb1`) and still refuse - now for at most 15 minutes
  at a time, and visibly. Filed as
  `rig-model-2026-09-22-six-subscription-routes-outlive-the-step-off-paid.md`.
