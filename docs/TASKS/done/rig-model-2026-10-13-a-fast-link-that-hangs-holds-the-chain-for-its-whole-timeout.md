---
status: open
project: free-llm
area: gateway (latency_plan / model-plan --adapt)
filed: 2026-10-13
severity: major
---

# A fast link that hangs holds the chain for its whole timeout

## Measured (2026-10-12/13, canvas rooms since 2026-10-11 and gateway journal)

Rooms spend almost all of their active time waiting for LLM answers. Tests take 8 % of it.

Since 2026-10-11, 29 rooms made 3 988 LLM turns:
- 85 % of the turns answered in under 30 s, and together they took 361 min;
- 335 turns took longer than 2 min, and together they took about 2 670 min.

After 16:00 UTC on 2026-10-12, p90 was 146 s and p95 192 s. Turns longer than 120 s made up 78 % of all LLM time.

Over the last 6 h (gateway, llm-stats and journal):
- `strong-fb1` (a link whose adapt `p90` is 7.8 s and whose max is 347 s) timed out 76 times. It carries `timeout 120`, so each hang cost 120 s.
- `strong-fb2` usually fails at once (a 20/day model).
- The chain then lands on `strong-fb3`, which averages 164 s (77 calls, about 3.5 h of waiting in total).
- Some requests run out of the 240 s chain budget after one or two attempts (`chain_deadline ... after 1 attempt(s)`).

Earlier, from 01:00 to 16:00 UTC on 2026-10-12, between 15 and 40 requests an hour died on the chain deadline. Almost all of them were in `reasoning`, which a slow model headed then. After the planner changed that lane's head, this fell to 1–4 an hour.

## Why

`latency_plan.next_timeout` sets `clamp(max(base, 2 x p90), base, ceiling)`, where `base` is the row's configured timeout (120 s). A row's timeout can therefore grow above 120 s, but it never drops below it. For a link that normally answers in 8 s, 120 s is 15 x p90. A hang on such a link is waited out in full before the next link opens, and the budget for the links after it is gone.

## Wanted

- **Hang timeout.** A row's timeout follows its own measured latency in both directions. Use something like `max(FLOOR, k x p99)` or `max(FLOOR, k x p90)`, measured over the window. Choose the statistic and `k` from data, not by guess: for each deployment, measure what share of successful answers would have been cut. `FLOOR` must still cover a long legitimate answer (output tokens); check the big-output answers in the spend log.
- **Few samples.** Too few samples keeps today's behaviour.
- **Every row.** The rule is the same for every row, with no provider or model names.
- **Tie to the chain budget.** Once a lane's head has hung and been cut, the remaining links must still fit within 240 s.

## Acceptance

- A design note, and an independent review of it before it is installed.
- Unit tests of the rule, run on CT 109 only.
- Live, 24 h after the install:
  - `strong-fb1`-type hangs cost at most the new timeout;
  - room turns over 120 s fall measurably;
  - fewer requests die on the chain deadline;
  - no rise in answers cut short.
