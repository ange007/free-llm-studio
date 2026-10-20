---
id: rig-model-2026-09-22-where-the-days-66-million-tokens-went
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "Day total from the gateway's own snapshot, 2026-09-22: **1730 calls, 300 failed (17.3%),
    65,865,148 input tokens, $0.0153 spent.** The money is nothing. The tokens are the whole story."
  - "Two lanes carry almost all of it, both served by `openai/glm-5.3-flash` at zero cost:
    `plan` — 645 calls, 37,388,933 input tokens → **57,967 tokens per call**;
    `review` — 427 calls, 21,655,210 input tokens → **50,715 tokens per call**.
    Together 1072 calls and 59.0M tokens, 90% of the day."
  - "`room_share` for the same day: 1782 total, **994 from rooms (55.8%)**, 213 bridge, 575 other."
  - "Completed tasks that day: zero. Room 902c23b8 ran 609 events to the 300-iteration cap and changed
    no source file; its four writes were a PLAN document twice and `/tmp/x` twice."
  - "300 failed calls, 17.3% of the day. The largest single block is an alias recorded as `?` with 267
    calls and 267 failures. `lane-does-not-exist-rigproof` (8) is a deliberate probe; `reasoning` (7)
    and `review` (4) resolving to their own name rather than a model are not."
acceptance: "a day's input tokens per completed task is recorded and falls - measured the same way,
  from the same snapshot, after the symbol index and sub-agent delegation are both in use."
generated_by: measurement
proposed_on: 2026-09-22
---

# Where the day's 66 million tokens went

The owner asked where the budget went when almost nothing was done. The answer is that nothing was
*spent* — $0.0153 — and 65.9M input tokens were consumed anyway, because the work runs on free lanes
and the cost is paid in context rather than money.

**~55,000 input tokens on every single call.** That is the number that explains the day. A room takes
a step, and the whole conversation so far is re-sent. Room 902c23b8 took 234 search-and-read steps to
locate code; at that rate those steps alone are ~12M tokens, a fifth of the entire day, and they
produced no edit.

So the rig is not short of budget. It is short of **progress per call**, and every mechanism that
reduces calls is worth more than any that reduces price.

## What this reframes

Three pieces of work already open all attack the same number, and this is the measurement that ranks
them:

* `rig-tools-2026-09-22-nothing-can-answer-where-is-this-class` — a symbol query answers in one call
  what takes three to five. Biggest single lever: ~150 calls a room, ~7M tokens.
* `room-delegation-01` / sub-agent delegation — a sub-agent's reads never enter the room's context, so
  the expensive part of reading stops compounding.
* The slice discipline in `DISPATCH_BRIEF` — stops a room surveying until the budget is gone.

## The part that is not about context at all

**17.3% of calls failed.** 267 of them under an alias recorded as `?`, which means the usage reader
could not name the lane — those are worth identifying before anything else, because a failed call
costs its input tokens and returns nothing. `reasoning` and `review` also appear as their own
`served` value, which is what a lane resolving to nothing looks like.

That is a separate investigation from the context work and should not be folded into it.

## Closed 2026-10-13 (triage): obsolete

Reason: One-day measurement, no fix attached; levers have own tasks; re-measure if needed
