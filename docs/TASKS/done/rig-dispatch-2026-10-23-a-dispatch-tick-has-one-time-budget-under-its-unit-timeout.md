---
id: rig-dispatch-2026-10-23-a-dispatch-tick-has-one-time-budget-under-its-unit-timeout
project: free-llm
source: measurement
severity: moderate
status: done
resolved_on: 2026-10-23
outcome: "TICK_BUDGET_S = the unit's TimeoutStartSec read from the unit file (knobs.unit_timeout_s) less 20 s, counted from begin_tick in main(); scout, split and plan start only if their deadline fits, else 'left for the next tick'; gateway_complete(deadline=) cuts each call to what is left. 4 tests added; narrow run green. Base suite runs are not under the budget. INSTALL PENDING (rigcore + rig-autodispatch)."
depends_on: []
evidence:
  - "devtools-stacks/systemd/rig-autodispatch.service:23 `TimeoutStartSec=420`: systemd kills a tick that runs longer"
  - "devtools-stacks/rig-core/rigcore/dispatcher/scouting.py:76-88 gives each plan step its own wall deadline (`plan_deadline_s`); nothing bounds the sum of scout, split, plan and base measurement inside one tick"
  - "rig-autodispatch journal, 2026-10-22 21:00 to 2026-10-23 10:05 UTC: 19 x `rig-autodispatch.service: Failed with result 'timeout'` (6 in the 21:00 hour), each killed during a scout, a split or a plan"
  - "Example: tick 2454331 started 09:58:38, scouted efi-api-options-shadowed-and-untyped in 71 s, began its split at 09:59:57 and was killed at 10:05:38; pie-js-plugin-locales and efi-api-options-shadowed-and-untyped each had two splits killed this way"
acceptance: "tests/test_rigcore_dispatcher.py::test_a_tick_does_not_start_a_step_it_cannot_finish_before_its_budget fails before the change and passes after it (with a tick budget of 400 s and 150 s left, a split whose deadline is 300 s is not started and the tick ends with a said line `left for the next tick`), and the rest of that test file stays green."
check: "python3 -m pytest -q tests/test_rigcore_dispatcher.py"
generated_by: agent
proposed_on: 2026-10-23
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/dispatcher/scouting.py, devtools-stacks/rig-core/rigcore/dispatcher/knobs.py, tests/test_rigcore_dispatcher.py
---

# A dispatch tick has one time budget under its unit's timeout

Each step of a tick has a deadline, but a tick can chain several (scout, then split, then plan, then a suite run on the base), and
the sum passes the unit's 420 s (evidence 1-2). systemd then kills the tick: 19 times in about 15 hours (evidence 3). The lead's
answer is lost, the split is asked again on a later tick, and for up to seven minutes nothing is decided (evidence 4).

## What changes

1. `tests/test_rigcore_dispatcher.py`: add the test in the acceptance, with a fake clock.
2. `devtools-stacks/rig-core/rigcore/dispatcher/knobs.py`: one `TICK_BUDGET_S`, read from the environment, default 400 (under the unit's 420).
3. `devtools-stacks/rig-core/rigcore/dispatcher/scouting.py`: before a step starts, compare its own deadline with what is left of the tick
   budget (started at the tick's start); when it does not fit, do not start it, say one line and leave it for the next tick. A step that
   starts gets `min(its deadline, what is left)`.

## How to verify

`python3 -m pytest -q tests/test_rigcore_dispatcher.py` on CT 109; after install, `journalctl -u rig-autodispatch --since -24h | grep -c "Failed with result 'timeout'"` reads 0.

## Out of scope

The unit's timeout value, the lead lane's models, the scout's prompts, what a split produces.
