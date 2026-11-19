---
id: rig-room-2026-11-09-a-superseded-room-gets-no-review-autofix-or-merge-card
project: free-llm-studio
status: proposed
severity: major
source: measurement
estimate_h: 4
files: devtools-stacks/studio-bridge/goal-watch.py, devtools-stacks/rig-core/rigcore/gate/validate.py, devtools-stacks/rig-core/rigcore/common/budgets.py, tests/test_a_superseded_room_is_left_alone_2026_11_09.py
check: rig/slot-test <slot> tests/test_a_superseded_room_is_left_alone_2026_11_09.py
evidence:
  - "2026-11-09 (goal records and git log): room 8597df74 was superseded by 9adc673d on 2026-11-06 17:15, yet it went on through 32 review rounds to 11-09 and 130 commits, 113 of them lint autofix commits; the autofix flapped one unused EMPTY_SCHEMA_MESSAGE constant (removed by the fixer, restored by the room's fix round, over and over)."
  - "Room 9ac107fb was superseded on 2026-10-28 and still got a review patch and a merge card on 2026-11-05."
  - "devtools-stacks/studio-bridge/goal-watch.py:487-496: the per-room loop skips a room only when it is merged; a record with superseded_by goes on to the gate, hygiene, autofix (line 861) and the reviewer start like any other."
  - "devtools-stacks/rig-core/rigcore/gate/validate.py:416: autofix_gate_run's only guard is autofix_head == head_now (once per head); a fix that changes the same file on every head is never stopped. devtools-stacks/rig-core/rigcore/common/budgets.py:22 AUTO_FIX_ROUNDS_MAX = 2 caps the review's fix rounds, but autofix commits are not counted in it and no cap exists on review rounds in total."
  - "devtools-stacks/rig-core/rigcore/review/sweeps.py:145 (_round_ready) already refuses a fix round to a superseded record: the check exists in the sweeps and is missing in the watch loop."
acceptance: "tests/test_a_superseded_room_is_left_alone_2026_11_09.py (new) fails before the change and passes after it: the goal-watch pass opens no review, runs no autofix and asks no merge question for a record with superseded_by; autofix_gate_run stops (returns a line saying why, commits nothing) when its last 3 autofix commits changed the same file; a room that already has REVIEW_ROUNDS_MAX review rounds gets no further reviewer; the rest of tests/test_goal_watch_*.py stays green."
---

# A superseded room gets no review, autofix or merge card; autofix and review rounds are capped

Room 8597df74 was replaced by another attempt and kept working for three days: 32 review rounds and 130 commits, 113 of them an autofix flapping one
constant (evidence 1). A superseded attempt that is still reviewed also reaches the owner as a merge card (evidence 2).

## What changes

1. `tests/test_a_superseded_room_is_left_alone_2026_11_09.py` (new, same style as `tests/test_goal_watch_stops_measuring_dead_rooms.py`): the three cases in the acceptance.
2. `devtools-stacks/studio-bridge/goal-watch.py`, loop at line 487: next to the merged skip, `continue` for a record with `superseded_by` (one log line), so no gate,
   autofix, reviewer start or merge question follows.
3. `devtools-stacks/rig-core/rigcore/gate/validate.py`, `autofix_gate_run`: keep the files of the last autofix commits in the record (`autofix_files`);
   when the same single file was changed by 3 autofix commits in a row, do not run the fixer, record the line and say so on the card. The number is a
   named constant beside `AUTOFIX_MAX_LINES` (line 517).
4. `devtools-stacks/rig-core/rigcore/common/budgets.py`: `REVIEW_ROUNDS_MAX` (a count, with a settings entry like AUTO_FIX_ROUNDS_MAX at line 60) and its
   reader at the place a reviewer is started for a head: when the room already has that many review rounds, no reviewer, and the room is parked for the owner with one card.

## How to verify

`rig/slot-test <slot> tests/test_a_superseded_room_is_left_alone_2026_11_09.py`, then `rig/slot-test <slot> tests/test_goal_watch_*.py`.

## Out of scope

How a room becomes superseded (`devtools-stacks/rig-core/rigcore/superseded.py`, `merge/finish.py`), the lint rules themselves, the fix-round budget of the review.
