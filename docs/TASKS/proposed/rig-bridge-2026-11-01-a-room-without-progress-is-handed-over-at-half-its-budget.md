---
id: rig-bridge-2026-11-01-a-room-without-progress-is-handed-over-at-half-its-budget
project: free-llm-studio
status: proposed
priority: P1
severity: major
source: measurement
estimate_h: 5
files: devtools-stacks/rig-core/rigcore/handover.py, devtools-stacks/rig-core/rigcore/supervise/nudges.py, tests/test_no_progress_handover_2026_11_01.py
evidence:
  - "docs/research/2026-11-01-calls-per-merge.md section 5 cause 1: 66 non-merging rooms ran past 150 calls (median 3.2 h) and cost 16,915 of 37,973 calls in 7 days (46.9 %) and 534 M input tokens (50.8 %); merging rooms: median 43.5 calls, p90 171"
  - "same doc, cause 2: 35 rooms were handed over by the action budget ('N actions done; merged rooms needed M; no green run on the head') only after a median of 262 actions against a budget of 240; they cost 8,608 calls and only 5 of those tasks merged later"
  - "same doc section 7: unmerged rooms spend 70.8 % of actions on reads, 41 % of them repeats, and 15-16 % of actions after their last edit"
  - "handover.py:838-866 computes the action budget from merged rooms and cuts at 100 %+ of it; nudges.py:641-669 only tells the room at budget rungs"
acceptance: "tests/test_no_progress_handover_2026_11_01.py: a room with no edit committed and no green run of its head at 60 % of its action budget is handed over (with the existing handover note) while a room that edited or ran green in the last third keeps going; it fails before the change and passes after it, and the existing handover and nudges tests stay green."
---

# A room without progress is handed over at half its budget, not after it

Half of all model calls go to rooms that never merge and run past 150 calls (evidence 1); the action-budget cut that should stop
them lands after the budget is already spent (evidence 2). Decide earlier, on progress, not on the count alone.

## What changes

1. Find every rule that ends or warns a room for spending too much (action budget in `handover.py`, budget rungs in
   `supervise/nudges.py`, the call ceiling `common/callceiling.py`, `SECOND_CEILING_CALLS`, stall/loop advice) and list them in the
   commit message of the first commit; the new check replaces the cut's timing, it does not add a parallel rule.
2. Progress = an edit that changed the tree's diff, or a green run of the room's head, since the last check. At 60 % of the
   action budget with no progress in the last third, hand the room over (the existing handover path and note); otherwise keep the
   current 100 % cut.
3. The 60 % share is one config value next to the action budget's own settings.

## How to verify

`rig/slot-test <slot> tests/test_no_progress_handover_2026_11_01.py` plus the handover/nudges tests (`grep -l handover tests/`).

## Out of scope

The budget's own derivation from merged rooms; the handover note's text; model routing.
