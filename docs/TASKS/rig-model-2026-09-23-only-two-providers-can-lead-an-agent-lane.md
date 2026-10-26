---
id: rig-model-2026-09-23-only-two-providers-can-lead-an-agent-lane
project: free-llm-studio
source: measurement
severity: major
depends_on: []
evidence:
  - "`model-plan --verify` on LXC 104, 2026-09-23 (md5 5d805df4), per-lane summary `providers with a head
    that passes`: review nim, openrouter-free; plan openrouter-free; code nim, openrouter-free; reasoning
    nim, openrouter-free. No other provider has a candidate that meets every lead condition on any agent
    lane."
  - "google: every eligible model fails `min_steps_per_minute: 3` x `step_context_tokens: 100000` against
    `model_tpm` 250000 (penalty 2, `250000 tokens/min < 3 steps x 100000`). Most models are also
    `model_capacity: 20` a day. Only gemini-3.5-flash-lite and 3.1-flash-lite have 1000 a day, and
    3.5-flash-lite's agentic rating is 51.8, under the strict 60. `midchain_unsafe` keeps google out of
    every fallback position."
  - "llm7 (`provider_request_cap` 30000), groq (13000) and cohere (100) cannot take a 70000-token
    `request_tokens` agent request, so none of their models is eligible. The only eligible mistral model on
    any agent lane is mistral-small-2603 on `plan`: reasoning 55.2, under the strict floor, and it is in no
    deployment, so it has no gateway tool verdict."
  - "Simulated loss of nim (`LITELLM_POLICY` = policy copy with `paused: nim`, `--verify`, nothing
    written): all four lanes are headed on openrouter-free and the first three links of each chain are
    one provider. plan/code/reasoning heads carry `daily allowance 1000, 1645 booked`: the account's
    1,000 a day against review 892 + plan 476 + code 225 + reasoning 26."
acceptance: "`model-plan --verify` lists at least three providers under `providers with a head that
  passes` for review, code and reasoning. With nim paused in a policy copy, the heads' booked demand on
  every provider stays at or under that provider's `capacity`."
generated_by: measurement
proposed_on: 2026-09-23
priority: P1
estimate_h: 4
triage: "M1-M4 are in the repo (d509e282 (archive: «fix: a tool-written deny names one model; a daily band is not a…») deny/monthly fixes; 6efb8424 (archive: «model-plan: auditions for providers nothing measured, and capacity…») auditions and observed capacity, chain.py:584, evidence.py:629, test_model_plan_auditions_and_observed_capacity.py); the 3-provider head and nim-paused demand acceptance is not measured (2026-10-18); measured 2026-10-19 and not met: providers with a head that passes review 1, code 2, reasoning 1, and with nim paused openrouter is booked 1,353 a day against 1,000 (section 'Status 2026-10-19')"
---

# Only two providers can lead an agent lane

The planner now spreads the agent heads across providers, two lanes each on nim and openrouter-free,
and each chain's first three links span both. That is as far as the evidence allows. A third provider
fails a lead condition on every model, and nothing was relaxed to make one pass. The consequence is
that losing nim leaves every lane on one account whose daily allowance is 1.6 times oversubscribed.

What would add a third provider. Each option is a measurement to take, not a floor to lower:

- **mistral:** route and measure (gateway tool check plus 30k) the mistral models that clear the agentic
  or reasoning floor. Today none is in a deployment, so none can earn a gateway verdict.
- **google:** re-measure what one agent step really weighs. `step_context_tokens: 100000` assumes the
  condenser's ceiling. If the p50 step is 46k (the size `model-guard` probes at), three steps fit in
  250k/min and the rule could be stated against the measured step instead of the ceiling.
- **The openrouter-free allowance:** confirm that 1,000 a day is the real account limit (it depends on
  credit held at OpenRouter) and what `model-daily-cap` does once the booked demand crosses it.

## Status 2026-10-12 (docs/research/2026-10-12-why-one-provider-heads-every-lane.md)

- **M1 done** (branch `fix/lane-head-defects`): a deny a tool wrote (`kind: temporal` with a `daily limit` reason, or `exact: true`)
  matches one model exactly, through `lane_policy.deny_matches`; `model-plan`, `model-daily-cap: allowance`, `model-widen`,
  `policy-drift` and `chain-audit` share it. Owner patterns keep the substring rule.
- **M2 done**: `quota_state.is_scarce` counts a window as monthly only when it declares a month (`quota_state.is_monthly`).
- **M3 open** (audition path for unmeasured routes) and **M4 open** (evidence raises a declared capacity): both change who gets live
  room traffic and need an independent design review first.

## Status 2026-10-12 (docs/research/2026-10-12-why-one-provider-heads-every-lane.md)

- M1 (an auto deny binds only its own model) and M2 (a daily band is not monthly) are installed. Head requirements (`head_gaps`) are installed.
- M3 (audition links) and M4 (observed service raises a declared capacity) are implemented on branch `feat/lanes-m3-m4`, not installed.
  M3 gives each room lane one late chain link to the best rated candidate of every provider none of whose routes is measured (a gateway tool
  verdict and a served call); settings `audition_per_lane` (default 1) and `audition_per_provider_day` (default 2). M4 raises a declared capacity
  to the best recent day of successful calls, faded (half-life 2 days) and capped (`observed_capacity_cap`, default 1000); it never lowers one.
- Still open: the acceptance (three providers with a head that passes) depends on the measurements the auditions produce; cohere, llm7 and
  cloudflare stay out for measured or policy reasons (402, request cap, `exclude_providers`, agent_unfit, unknown context), which are not
  lifted here.

## Status 2026-10-19 (measured on 104, read-only; `model-plan --check` of the live core 4b20577)

The acceptance is **not met**, and the numbers say why the third provider is not there:

- Providers with a head that passes: `code` nim and openrouter (2), `review` google (1), `reasoning` google (1), `plan` google, nim,
  openrouter (3), `strong` none. google passes on `review`/`reasoning`/`plan` through gemini-3.5-flash-lite (penalty 0, 500 a day learned);
  the lanes are headed by nim step-5-preview (penalty 12: tool rate 0.67, real p95 88 s over the 60 s bound) because quality ranks first.
- The per-minute token condition is not what holds google back on `code` any more: the planner reads the measured step (69,000 tokens,
  3 x 69,000 = 207,000 under google's 250,000 a minute), not 100,000. What holds it back there is the allowance (the flash models at 55 or
  over give 20 a day each; flash-lite 500 against a lane that needs 717) and `midchain_unsafe`. The first option of this task, re-measuring
  the step, is done in the planner; it did not add a head.
- With nim paused in a policy copy (`--check`, nothing written): `strong` is headed by nemotron-3-ultra:free (rated 39.3 under its floor
  70), `code` by north-mini-code (openrouter), `review`/`reasoning`/`plan` by gemini-3.5-flash-lite. Booked on openrouter: 797 (`code`)
  + 500 (`strong`) + 31 (`bulk`) + 25 (`condense`) = 1,353 a day against 1,000: 1.35 times over. Booked on google: 189 of 500: inside.
  So the second half of the acceptance fails on openrouter alone.
- The three-provider head for `code` specifically: the full list of what is rated 55 or over, route by route and why none may lead,
  is in `rig-model-2026-09-30-more-capacity-from-the-providers-we-already-have` (section 'Outcome, item (2) for the `code` lane'); `--check`
  prints it for any degraded lane now (core e8f27485, `[supply]`, not yet pinned).

## Audit 2026-10-26 (REAL)

Measured 2026-10-26 with `model-plan --verify` on CT 104: providers with a head that passes - code: google, openrouter (2); reasoning: google, nim, openrouter (3); review: google, nim (2); plan: google, nim; strong: none. The acceptance (three or more for review, code and reasoning) holds only for reasoning; nim's best code head fails its probe (real p95 197 s over the 60 s head bound).
