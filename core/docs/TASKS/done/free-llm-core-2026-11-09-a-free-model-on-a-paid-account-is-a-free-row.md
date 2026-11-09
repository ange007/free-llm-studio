---
id: free-llm-core-2026-11-09-a-free-model-on-a-paid-account-is-a-free-row
project: free-llm-core
source: measurement
severity: major
estimate_h: 5
depends_on: []
files: litellm/modelplan/writer.py, litellm/modelplan/eligibility.py, litellm/modelplan/favour.py, litellm/quota_gate.py, litellm/pool_limits.py, tests/free-row-on-a-paid-account.py
check: python3 tests/free-row-on-a-paid-account.py
evidence:
  - "The paid rules are per account: litellm/modelplan/writer.py `paid_to_the_tail` takes `paid = {name for name, allowed in (pol.get('paid') or {}).items() if allowed}` and moves every row of such an account behind the free rows of a `paid: tail` lane; `paid: no` lanes refuse the account's rows outright. A model the account serves at price 0 is treated as a paid row."
  - "The reference catalogue (devtools-stacks/litellm/model-catalog.json in the rig, 2026-11-09) lists free (`free: true`, price 0) models on the four paid accounts: openrouter 16, vercel 18, github_copilot 26, opencode-go 4 (beam-free, crouton-alpha-free, iceman-contributor-free, longcat-2.5-free)."
  - "Measured 2026-11-09 on the reference gateway: 30 calls, 759,920 prompt tokens, to opencode-go crouton-alpha-free / beam-free / longcat-2.5-free (21:24-21:28 UTC); opencode-go's windows in /etc/litellm/quota-state.json read 21:23:25 rolling 2.0 / weekly 3.0 / monthly 96.0 and read 21:34:03 rolling 2.0 / weekly 3.0 / monthly 96.0 - the free models do not draw on the subscription."
  - "Owner 2026-11-09: such free models have limits of their own that are not published and show only when they are hit."
  - "litellm/quota_gate.py `learn_429` learns a spent day band only when the call's model or api_base contains the word `openrouter` - a provider rule in code, against the rule that a provider's quirk is data."
acceptance: "tests/free-row-on-a-paid-account.py fails before the change and passes after it: (1) a row whose listing price is 0 on an account listed under `paid` may lead a `paid: tail` lane and stand in a `paid: no` lane like any free row, while a priced row of the same account is placed as today; (2) a 429 on that free row holds that row (key and model, as `pool_limits.learned_row` does) and not the account's basket, so the account's priced rows stay usable; (3) `learn_429` names no provider; the planner goldens stay green."
generated_by: agent
proposed_on: 2026-11-09
---

# A free model on a paid account is placed and held as a free row

The planner treats every row of a paid account as paid (evidence 1), so the free models those accounts serve (evidence 2) cannot lead the
lanes where free models lead, although they cost the account nothing (evidence 3). They do have limits nobody publishes (evidence 4): the
gateway must learn them from their own refusals, per model, without holding the account's paid models with them.

## What changes

1. `tests/free-row-on-a-paid-account.py` (new): a policy with one paid account serving a price-0 model and a priced model; assert (1)-(3)
   of the acceptance with the planner's own fixtures (see `tests/owner-favour.py` for a planner fixture) and `quota_gate` / `pool_limits`
   called with a 429 text.
2. `litellm/modelplan/writer.py` / `eligibility.py`: "paid" is a property of the ROW: the account is paid AND the row's price (read through
   the one price layer, `lib/identity.py` / the catalogue price class - never a name) is above 0. `paid_to_the_tail` and the `paid: no`
   admission ask that one function.
3. `litellm/modelplan/favour.py`: the favour pass's own paid-tail refusal asks the same function (it exists for the same reason).
4. `litellm/quota_gate.py` / `litellm/pool_limits.py`: a 429 on a free row of a paid account is learned per (key, model) like any free
   provider's row, and never marks the account's basket spent; `learn_429` reads its "day band spent" wording from data (the provider's
   registry entry), not from the word `openrouter`.

## Out of scope

The subscription purse's pacing of priced rows, the owner favour feature itself, panel views.
