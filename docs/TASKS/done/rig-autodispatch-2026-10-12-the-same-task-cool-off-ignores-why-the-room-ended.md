---
status: open
project: free-llm
area: rig-autodispatch
filed: 2026-10-12
---

# The same-task cool-off ignores why the room ended

## What happens

`rig-autodispatch` will not send a task again for `TASK_COOLOFF_H` (24 h) after a room was created for
it, whatever that room's outcome was (`recently_dispatched_tasks()` and the `if task in recent` check
in `eligible()`). The comment explains why: when this was written, the rig could not tell a room that
did the work from one that only produced a closing sentence.

The rig can tell them apart now. Every room has an `outcome` and a `fail_kind`, there is a review verdict,
the rejected-task ladder (`rigcore/common/ladder.py`) decides the next rung, and `basebroken.py` knows
when a base was red. The flat 24 h stacks on top of all of these and holds tasks whose cause is already
gone.

## Evidence (2026-10-12 ~20:10 UTC, dispatcher table)

- `kontrl-e2e-61-...-s0-make-the-check`: room 3f81a39d ended `partial`. The cause was the base, not the
  task: `tests/Unit/Tariff/BenefitsFieldTest.php:96` had a syntax error and PHPUnit exited with 255. That
  base was fixed in kontrl `b8900ff` hours ago, yet the table still says "dispatched 18.7 h ago (cool-off
  24 h)". The whole s0..s4 chain waits behind it.
- `kontrl-ts-16e-...-s0-make-the-check`: room 6043f85d finished `done` 2 h ago. Here the cool-off is
  harmless, because review or merge decides what comes next. It just gives the same answer for a
  different reason.
- At the time of the reading, 0 tasks were eligible. The 24 h held 2 of them; the rest were held by stage
  order, the one-room-per-project lock, and pf-04 waiting for its merge.

## Wanted

Make the cool-off depend on the cause, and keep a fixed time only where nothing else decides:

| how the room ended | re-send when |
|---|---|
| infra failure (no room, 5xx, provider outage) | next tick (already so for refused dispatches) |
| base red (`basebroken` hold or refund) | the base head changes and is green |
| review asked for changes, or rejected | the ladder decides (next rung); no time-based cool-off |
| `done` or approved, waiting for review or merge | never re-sent; it waits on the merge (already so) |
| no commit or barely started (failure breaker) | the 24 h cool-off stays, as a runaway guard |
| `partial` with commits | 6 h, or sooner with `cleared_on:` (a file mtime is no lever: MEGA sync and split commits touch it) |

Owner levers stay: editing the task file or using `cleared_on:` re-admits it now.

## Acceptance

- A unit test per row above in the rig-core tests (run in a 109 slot, not locally).
- On the live rig, a task whose room ended because the base was red becomes eligible on the first tick
  after the base turns green. Prove it with the dispatcher table line.
- The failure breaker and `MAX_PER_DAY` still stop a task that fails with no commits twice in a row.
