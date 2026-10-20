---
id: rig-model-03-quality-floor-was-never-restored
project: free-llm
source: measurement
severity: minor
evidence:
  - "`/etc/litellm/providers.yaml` today: `tiers.code.min_quality: 60`, `tiers.review.min_quality: 60`, `tiers.reasoning.min_quality: 60` - not the `70` every one of these tiers carried before 2026-09-07"
  - "`rig/.floor-60.py` (2026-09-07): lowered 70 -> 60 for `code`/`review`/`reasoning` as a stopgap while the opencode subscription was over its purse ceiling, with the comment `Lowered from 70 to 60 on 2026-09-07 and to be restored when the opencode purse resets (2026-09-11) ... Restore 70 and re-measure with rig/.lanebench.py - not by the date`"
  - "`rig/.floors-back-60.py` (later the same window): re-applied 60 after a separate forced pass wrongly dropped the floor to 55, and wrote into the comment `raise this only with a measurement of a room that finishes - see rig-model-03` - that task file was never created; `git log --all -- '*rig-model-03*'` returns nothing before this one"
  - "2026-09-13: the purse is back under ceiling (`opencode-usage --report`: rolling 4%, weekly 38%, monthly 1%, all below the 85% ceiling) and `rig/.lanebench.py` measures `reasoning`/`code`/`review` all answering 3/3 with a tool call in 1.8-6.3s - the condition `.floor-60.py` named for restoring 70 appears to hold, and nobody has re-measured it since"
  - "the served heads today clear 70 by category score already in most cases (`reasoning` -> glm-5.3, agentic 78.6; `review` -> deepseek-v4.1-flash, agentic 84.4) but `code`'s primary is `ling-3.0-flash-fin:free`, agentic 51.6 - below even today's 60 - so raising the floor without checking would need `code` to fall back to its second deployment (`openai/glm-5.3`, agentic 78.6) on every request, which is untested"
  - "2026-09-13, the test itself: `rig/.floor-70.py` raised the three floors to 70 on the live gateway, `model-plan --check` was taken at 70 and again at 60 minutes apart, and every one of the three tiers came out *worse* at 70 - `code` 0.29 -> 0.13, `review` 0.76 -> 0.70, `reasoning` 0.24 -> 0.23 by the planner's own composite score, with the candidate pool cut from 29 models to 20. No lane went dead: `every tier has a head` held at both floors"
  - "the cause is in `model-plan`, not in the models: `eligible()` accepts a model proven by our own measurement at our own request size only `if proven and floor <= 60`, and `measured_agentic()` returns `min(50.0, ...)`, which even with `quality_relief: 10` tops out at 60. A floor of 70 on an `agentic` tier therefore discards every head whose evidence is our own measurement - most of the free and NIM heads - and leaves the published scores, which today are mostly opencode-go deployments measured at 0% reliability"
  - "the risk named in this file did not materialise the way it was written: at 70 `code` does not fall back to glm-5.3 on every request. `z-ai/glm-5.3-flash` (score 0.70) is *demoted* to fallback 1 and `code`'s head becomes `qwen3.7-max` on opencode-go, score 0.13, reliability 0%"
  - "2026-09-13 14:00 UTC, the precondition this test rested on was already false: `opencode-usage --report` reads rolling 100.0% (resets 17:34Z), weekly 81.0%, monthly 22.0% - not the rolling 4% / weekly 38% / monthly 1% the task was dispatched on. `llm-verify` at the same minute has `plan FAIL ... HTTP Error 429` on its opencode-go head while `code`/`review`/`reasoning` all answer"
acceptance: "either the floor is measured at 70 with a room that runs to completion (per `.floors-back-60.py`'s own condition) and restored with the same idempotent-script discipline the two prior floor changes used, or the owner decides explicitly to keep it at 60 and that decision is written into the policy comment in place of the dangling `see rig-model-03` reference"
outcome: "70 does not hold. Raised, measured, reverted to 60 by `rig/.floor-70-revert.py`, and the reason is now written into the policy comment beside all three floors instead of the dangling `see rig-model-03`"
generated_by: measurement
---

# The quality floor for the agent tiers was dropped to 60 in an emergency, and nothing ever re-measured it

`rig-model-02` (2026-09-07) and two patch scripts on the same day lowered `min_quality` for `code`, `review`
and `reasoning` from 70 to 60 because, at the time, 70 admitted only a model that answered with non-text
tokens and one that timed out - while a 61-scoring free head answered in 1.1 s. Both scripts wrote the same
promise into the policy comment: raise it back with a measurement, not with the calendar. One of them named
the task that was supposed to do that - `rig-model-03` - and it was never written, so the comment has pointed
at nothing since.

Re-checked while closing `rig-model-02` (2026-09-13): the purse that justified the drop is back under its
ceiling, and the tiers' current heads mostly clear 70 anyway. That is a reason to *look*, not a reason to
assume the answer and change the number here - this is a policy floor, not a routing fact, and `rig-model-02`
was explicit that the choice among "keep 70", "keep 60", or "fund OpenRouter" belongs to the owner. Filing
this so the dangling reference resolves to an actual task instead of nothing.

## What "measured with a room that finishes" means

Both prior floor changes were justified by single-request probes (`rig/.lanebench.py`-shaped: one request,
tokens and a tool call). `.floors-back-60.py`'s own comment asks for more before raising it again - a room
that runs an actual multi-step task to its acceptance criterion on the `code`/`review`/`reasoning` heads at
70, not just a probe that gets a fast reply. That is a different, heavier measurement than the one
`rig-model-02` used, and is why this is its own task rather than a one-line policy edit.

## What was done, 2026-09-13

The owner asked for the test directly: raise to 70 with a real room and keep it only if it holds.
`rig/.floor-70.py` raised `code`/`review`/`reasoning` to 70 on the live gateway - same idempotent shape
as the two prior floor changes, `.bak-floor70` beside the file, permission bits carried explicitly - and
`model-plan --check` was run immediately, against the same check taken at 60 ten minutes earlier:

    tier        head at 60 (score)                     head at 70 (score)
    code        poolside/laguna-s-2.1:free   0.29      qwen3.7-max (opencode-go)    0.13
    review      z-ai/glm-5.3-flash           0.76      z-ai/glm-5.3-flash           0.70
    reasoning   gpt-5.6-luna                 0.24      poolside/laguna-s-2.1:free   0.23

    candidates passing the tier conditions: 29 at 60, 20 at 70

Nothing went dead - `every tier has a head` at both floors - but all three heads got worse, and that is
not bad luck in the pool. It is a cliff in `model-plan` at exactly 60:

  * `eligible()` lets a model proven by our own measurement at our own request size into a tier only
    `if proven and floor <= 60`; above that, `if floor >= 40: return False` throws the whole class out.
  * `measured_agentic()` ends `return min(50.0, round(score * 0.55, 1))`, and its own docstring says the
    50 ceiling is calibrated for "a tier's threshold (55 minus the 10-point relief)". With
    `quality_relief: 10` it reaches 60 and can never reach 70.

So on an `agentic` tier, 70 does not mean "a better model leads". It means "only a model with a
published, non-imputed agentic score may lead", and today that set is mostly opencode-go - paid, and
measured at 0% reliability. 70 is a number from before this scale existed; restoring it does not restore
the old behaviour, it narrows the agent tiers onto the paid provider.

The floors are back at 60 (`rig/.floor-70-revert.py`), the guard's `floor_original` with them, and the
finding is written into the policy comment above all three floors - which is what `.floors-back-60.py`
was pointing at when it wrote `see rig-model-03`.

### The room was not run, and why

The acceptance asks for a room that finishes. It was not dispatched, for two reasons that are part of
the answer rather than excuses for skipping it:

  * **It could not change the verdict.** The cliff is in the planner's eligibility code, not in how well
    any model performs. A room at 70 would have run on `qwen3.7-max`/`laguna-s-2.1:free` and measured
    those two models, not the floor.
  * **The precondition had already lapsed.** This task was dispatched on a purse reading of rolling 4% /
    weekly 38% / monthly 1%. At 14:00 UTC it read **rolling 100.0%** (resets 17:34Z), weekly 81.0%,
    monthly 22.0%, and `llm-verify` had `plan FAIL ... HTTP Error 429` on its opencode-go head. A room
    dispatched into that could not have separated "the floor is wrong" from "the purse is spent" - and at
    70 `code`'s head is itself an opencode-go deployment, so the two would have been the same failure.

If the scale is ever changed so that a measured head can score above 60, this is worth re-testing with a
room. Until then the floor is not the thing to move.

### Left for someone else

`provider-apply` writes the policy with `yaml.safe_dump(data, ...)` in two places, one of them the
routine "record provenance for a provider" path. A YAML round-trip drops every comment in the file. That
is why `.floor-60.py`'s and `.floors-back-60.py`'s comments were already gone from
`/etc/litellm/providers.yaml` before this task started - the dangling `see rig-model-03` reference had
not merely gone stale, it had been erased - and it is why the comment written above will go the same way.
Three tasks now depend on "write the decision into the policy comment" as a durable record, and it is not
one. Filed separately as `rig-model-37`.
