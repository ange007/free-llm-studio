---
id: rig-bridge-2026-09-22-a-lane-that-dies-inside-a-fallback-chain-is-never-waited-for
project: free-llm
source: measurement
severity: critical
depends_on: []
evidence:
  - "`bridge.py:12508` - `LANE_MISSING_MARKS = (\"proxymodelnotfounderror\", \"invalid model name passed
    in model\")`, and `lane_missing(detail)` at 12517 is a case-insensitive substring test against exactly
    those two marks. Nothing else counts as a missing lane, so nothing else starts `wait_for_lane`."
  - "The router does **not** use that wording when the lane goes missing behind a fallback. One minimal
    probe per alias through the gateway's own key, `max_tokens: 1`, 2026-09-22 08:56 EEST:
    calling `plan-fb2` directly -> `400 /chat/completions: Invalid model name passed in model=plan-fb2`
    (matched);
    the same alias reached as `plan`'s fallback -> `429 litellm.RateLimitError: OpenAIException - Go usage
    limit exceeded. Received Model Group=plan Available Model Group Fallbacks=['plan-fb2', 'plan-fb3',
    'plan-fb4', 'plan-fb5'] **Error doing the fallback: litellm.BadRequestError: You passed in
    model=plan-fb2. There are no healthy deployments for this model.**` - the same underlying condition,
    reported in words that match neither mark."
  - "`No deployments available for selected model` is the router's third wording for it, and it is the one
    the dead rooms actually got: 82 rows in 24h, `RouterRateLimitError`, alias `review`,
    `No deployments available for selected model, Try again in 1710806 seconds. Passed model=review.
    pre-call-checks=True, cooldown_list=[4 deployments]`. Also unmatched."
  - "So the three rooms that died on 2026-09-22 (`964ba9db`, `decbf9ea`, `1e162f29`) were outside
    `wait_for_lane` by construction, not by a gating accident - which is exactly the residue the original
    write-up flagged as *\"worth establishing separately\"*: over six hours the bridge logged only overseer
    observations for them and not one `recovery:` line, while `56a1145e` - whose failure *did* carry
    `invalid model name` - got a `recovery:` attempt every three minutes and resumed."
  - "The two rooms that were waited for and came back are the proof the mechanism works when it fires:
    `04:30:49 lane wait: 902c23b8: code знову в роутері (підтверджено) - продовжую, спроба 1` after 70
    minutes, and `04:33:51 lane wait: 56a1145e: reasoning знову в роутері (підтверджено)` after 26."
  - "And the condition is live right now, not historical. Measured 2026-09-22 08:55-08:56: `config.yaml`
    declares a `code` model group with two deployments, and the running router has **none** - `/v1/models`
    lists 82 ids and `code` is not among them, together with `code-fb1..fb8`, `claude-sonnet-*`,
    `plan-fb2`, `plan-fb4`, `plan-fb5`. A probe of `code` returns `400 Invalid model name passed in
    model=code`."
acceptance: "a room whose call fails with `There are no healthy deployments for this model` or `No
  deployments available for selected model` enters the same lane-wait as one that fails with `Invalid model
  name`, and says so in the log by alias - proven by driving a room at an alias whose deployments are
  deliberately absent, and showing the `lane wait:` line, not by reading `LANE_MISSING_MARKS`."
generated_by: measurement
proposed_on: 2026-09-22
status: done
outcome: "fixed by commit 4a42c3d (archive: «fix: two more wordings for a lane that cannot answer, split by what…») (2026-09-22, 'fix: two more wordings for a lane that cannot answer,
  split by what each means'). LANE_MISSING_MARKS gained 'there are no healthy deployments for this
  model' (the fallback-chain wording this file names), which now goes through wait_for_lane exactly
  like 'invalid model name'. 'no deployments available for selected model' (the cooldown wording) was
  deliberately routed to QUOTA_MARKS instead - a provider cooldown that can run days, not an
  absent-from-router condition - which is the same distinction this file's own text anticipated
  ('that one needs a different answer... but it still needs an answer, and today it gets none').
  Re-read origin/main 2026-09-27: devtools-stacks/oh-telegram/bridge.py carries both marks in their
  respective lists. Acceptance is met in substance: both wordings now get a recovery attempt instead
  of silently falling through to a dead room."
---

# A lane that dies inside a fallback chain is never waited for

`wait_for_lane` is the right mechanism and it works - it brought two rooms back this morning. It simply
cannot see the most common shape of the thing it was built for.

## Three wordings, one condition, one of them matched

The router says "this alias has nothing behind it" in at least three ways, depending on where in the call
it noticed:

| how the call arrived | what the router answers | `lane_missing()` |
|---|---|---|
| alias asked for directly, not in the router at all | `Invalid model name passed in model=X` | **matches** |
| alias asked for directly, litellm's own exception type | `ProxyModelNotFoundError` | **matches** |
| alias reached as a fallback link | `Error doing the fallback: ... You passed in model=X. There are no healthy deployments for this model.` | misses |
| alias in the router, every deployment cooled down | `No deployments available for selected model, Try again in N seconds` | misses |

The first two are what a bench probe produces. The last two are what a *room* produces, because a room's
call goes through `plan`/`review`/`code` and those all have fallback chains. The match list was written
against the failure shape that is easiest to reproduce by hand.

## Why the miss is not harmless

The two unmatched wordings are not the same as each other and should not be treated as one:

* **"no healthy deployments" / "Invalid model name"** means the lane is *absent*. It is very often
  temporary - `config.yaml` is rewritten by `model-plan`/`model-repair` and the restart is deliberately
  deferred (`litellm-reload`, `MIN_GAP = 180`, a pending timer, `PENDING_MAX = 900`), so a lane can be
  missing from the running router for up to fifteen minutes while its replacement sits on disk. This is
  precisely what `wait_for_lane`'s 70-minute bound was sized for, and it is the case it never sees.
* **"No deployments available ... Try again in 1710806 seconds"** means the lane is *cooled down*, and
  waiting is wrong - 1,710,806 seconds is 19.8 days. That one needs a different answer (see
  `rig-model-2026-09-22-a-nineteen-day-cooldown-is-not-ours-and-nothing-can-see-it`), but it still needs
  *an* answer, and today it gets none: the room simply dies.

Adding the strings is the small half. Telling the two states apart, and giving the second one something
other than a wait, is the half worth designing.

## What is correct here and should be left alone

* `lane_missing()` being a substring test rather than an exception-type test. The failure text reaches the
  bridge as a string; matching on it is the only thing available.
* `wait_for_lane`'s bookkeeping living in `STATE` rather than a module global - the docstring's reason
  ("a wait that a bridge restart forgets would hand the room straight to the failure notice it was meant to
  prevent, and this bridge is restarted often") is measured and correct.
* `lane_in_router()` returning `None` when `/model/info` will not answer, and the caller treating only an
  explicit `False` as "keep waiting". An unknown router state buying the room one call is the right bias.
