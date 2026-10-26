---
id: rig-panel-2026-10-26-scratch-does-not-start-from-base
project: free-llm
source: measurement
severity: major
evidence:
- 'actions.log 2026-10-26 17:35:09 "з нуля components/pie-js/pie-js-30-...-s4 -> гілку task/components-pie-js-pie-js-30-a-mixed-selection--7da63aad скинуто на future"; 17:35:32 "room base f9ace640 -> on refs/rig/best/7da63aad-... (7b9f8b7c)" and "room base choice f9ace640 -> база: 7b9f8b7c5f23 - рання кімната 7da63aad закінчила погано"'
- 'goal record f9ace640: branch task/components-pie-js-pie-js-30-a-mixed-selection--f9ace640 (a second branch, not the reset one), start_head 7b9f8b7c, ok_calls 7, operator_stopped "parked red_gate_same", park_paused {kind: red_gate_same}'
- 'task-parks.json components/pie-js/pie-js-30-...-s4: kind red_gate_same, cid 2e79ccc0, at 1792908045 - the park the scratch dispatch had skipped (`dispatch_task` asks no hold when from_scratch)'
- 'devtools-stacks/rig-core/rigcore/panel/dispatching.py (installed 0752476e): `fresh_base = _worktrees.redispatch_base(project, task)` ran for a scratch dispatch too; `review/parkhold.py` `_own_work` exempts only `owner_started`, which a panel dispatch never wrote'
acceptance: a "from a clean base" dispatch never asks redispatch_base, writes cleared_on for a hold the owner's clear lifts (before the reset; a failed write resets nothing) and marks the room owner_started; proven by tests/test_scratch_starts_from_base_2026_10_26.py (fails on 0752476e, passes after).
generated_by: agent
proposed_on: 2026-10-26
touches: [rigcore/panel/dispatching.py, rigcore/panel/rungates.py]
---

# "From a clean base" does not start from the base

## Why
`reset_task_branch` resets the task's branch to the base, then `dispatch_task` asked `redispatch_base`, which saw the earlier room "ended badly"
and cut a NEW branch from that room's `refs/rig/best` checkpoint - the abandoned work (evidence 1-2). The dispatch also skipped the hold check for
the owner's start, but the parked-rooms sweep did not: it paused the new room after 7 calls (evidence 2-3). Two readings of one owner act.

## What changed (one rule: "from a clean base" is the owner's start from the base)
- `dispatch_task(from_scratch=True)` never asks `redispatch_base`: the reset branch is continued as it is (one branch per task).
- Before the reset, a hold the owner's "clear" lifts (`kind not in parked.NO_CLEAR`, the same test `rungates.override_of` uses) is lifted with the
  same `cleared_on` write (`dispatching.clear_task`, now also what "start anyway" in `rungates.run_now` calls - its own copy deleted). A failed
  write refuses before anything is reset.
- The room's goal record gets `owner_started: True`: the sweep (`parkhold._own_work`) leaves the owner's own start running, also under a hold no
  `cleared_on` lifts (the attempts cap).

## Out of scope
review-server's own card "clear" handler keeps its inline write (a host script, not rigcore); the same write, not changed here.

## Outcome (2026-10-26)
Branch `rig-fixes-1026`, commit "from a clean base: start from the base, lift what clear lifts, the room is the owner's". New tests 11/11 green on
CT 109; 10 fail against 0752476e (the sweep's existing `owner_started` exemption passes on both). Not shipped. Not exercised live: no scratch dispatch was made (operator: do not act on rooms).
