---
id: rig-model-2026-09-15-widening-the-pool-is-a-nightly-habit-not-an-answer-to-a-collapse
project: free-llm-studio
source: owner-request
severity: minor
evidence:
  - "Owner's own question, 2026-09-15: «якщо маршрут закінчився то чому ми не намагаємось знайти інші
    моделі, чи їх просто не може бути доступних, бо всі сервіси та ліміти пусті?» - asked while three of
    four agent lanes were dead."
  - "The rig does widen its pool, but only on a nightly timer: `model-widen.timer` fires once a day
    (`systemctl list-timers` on the gateway: next run 09-15 03:25, last 09-14 03:28), and `model-widen`'s
    own docstring describes the cadence as designed - «Measure a few unmeasured models every night, so the
    pool stops being three routes wide... a night's work is a dozen cheap checks and a handful of real
    ones.» It also states plainly that it «changes nothing in the live config» - it writes measurements
    where the planner will read them next time it runs."
  - "The pool is not empty and the measurements are not the bottleneck: `bench-big.json` on the gateway
    carries 74 models with `tools_ok: true` and 116 still unmeasured. What is missing from a chain is
    filtered out by the tier's own floors, the deny-list (40+ entries) and the rule that two links in a row
    may not share a provider - not by an absence of candidates."
  - "What was actually exhausted on 2026-09-15 was live provider capacity, simultaneously: every dead
    lane's head was an opencode-go model returning nothing («no answer to judge» for glm-5.2, glm-5.3 and
    hy4-preview in `model-guard`'s own log), matching that subscription's weekly window reading 100%; nvidia_nim
    answered 404 on the `code` chain's own hops; gemini timed out on `review`. No amount of re-planning over
    the same measured pool produces a working route when the providers behind it are all down at once."
  - "So the honest answer to the owner's question is 'both, in that order': there are more models, and the
    nightly widen keeps adding them - but at the moment of a collapse the planner has nothing new to work
    with, because widening happens on a clock rather than in response to the collapse."
acceptance: "when a re-plan cannot fill a lane's chain to `chain_depth` from the measured pool - not when a
  timer says so - the rig measures unmeasured candidates on demand, bounded (a small number of cheap
  tool-call probes, the same gate `model-widen` already uses, with a hard cap on how many and how long so a
  collapse does not turn into a probing storm), and re-plans with whatever that finds. Proven by
  reproducing a state where a lane's chain is short for lack of eligible candidates, showing the on-demand
  pass runs, and showing the chain afterwards is longer or the log says precisely why nothing new
  qualified. Explicitly out of scope: probing during a provider-wide outage where the candidates themselves
  cannot answer - the bound exists so that case costs a handful of requests and stops."
generated_by: owner-request
proposed_on: 2026-09-15
priority: P2
estimate_h: 4
triage: "modelplan/stability.py `widen_lane` relaxes rules, no on-demand probe; marginal, conflicts with no-probes-on-idle (unverified) (2026-10-13)"
---

# The pool grows on a clock, and a collapse does not wait for the clock

`model-widen` is a good mechanism aimed at the right problem — 116 of the fleet's models have never been
measured, and every night a few more earn a verdict, so the chains stop collapsing onto the same three
routes. It is deliberately cheap and deliberately nightly.

What it is not is a response. When three lanes die inside an hour, the planner re-plans against exactly the
measurements it had before, and either finds a route or does not. Nothing asks "is there something
unmeasured that could stand in right now?" until the next night's run — by which time the incident is over
and the rooms that died during it are already waiting for a person.

This is a smaller gap than it looks, because on 2026-09-15 the real cause was that the providers themselves
were down, not that the measured pool was too small — no on-demand widening would have saved those rooms.
It is filed anyway because the two cases are indistinguishable from inside the planner today: "the chain is
short because every candidate is denied/floored out" and "the chain is short because the providers behind
every candidate are down" produce the same short chain and the same silence.
