---
id: rig-ladder-2026-11-19-the-final-attempt-skips-a-lane-whose-head-model-already-failed-the-task
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "attemptlane.task_failed_families: besides the rotation's model_failed_families, the family that served most calls (served_models via gateway.room_served_family) of every room that failed the task - empty (editsig or attempts.dead_end), cut short (steps_out / ceiling_cut), or a bad attempt by outcome.attempt_ended_badly (blocked, partial, wrong-task, done over a red/unmeasured run or with an unbacked quote) - is taken last by final_lane. Not counted: merged, operator-stopped, infra end (steps_out_skipped), review-approved rooms. A head is matched by the family the gateway's own served table names it (the table that names a room's served model), its index identity and its index-free identity (_head_ids); merged means mergetruth.is_merged. The suffix names the failed model; failed rooms with no served_models are counted in the why. tests/test_final_attempt_avoids_failed_model.py: 14 tests (one with the real canonical and room_served_family over a two-provider table), red on the base except the unchanged-behaviour cases; with the neighbours 96 passed on CT 109. Independent review (Opus): its two findings (namespace, merged_git) are fixed."
source: review
severity: moderate
evidence:
  - "Rig actions log, command: grep -a 'final attempt' (12 lines in total): 2026-11-18 08:48 'room lane c01bc3d2 -> reasoning - final attempt: ... lane strong - reasoning, head openai/Qwen3.8-27B rated 78.9' (task pie-js-64 stage s6) and 2026-11-19 09:43 'room lane f38f0835 -> reasoning - final attempt: ... lane code - reasoning, head openai/Qwen3.8-27B rated 63.4' (task pie-js-53 stage s2). Neither line carries the suffix '(its model failed the task before: no other lane clears the floor)'. Per the room review the code lane head, which served the earlier rooms of both tasks, is the same Qwen3.8-27B (not re-read from the gateway by this task)."
  - "devtools-stacks/rig-core/rigcore/panel/attemptlane.py:100-101 - the failed model families come only from fold_history(row)['model_failed_families'] of the task's rooms; devtools-stacks/rig-core/rigcore/panel/attemptlane.py:75-90 (final_lane) only prefers a lane whose head is not in that set, and appends the suffix above when it had to take one anyway."
  - "devtools-stacks/rig-core/rigcore/lanes.py:538-541 - model_failed_families is written in one place, the review-fix rotation (it adds the model the round was served by when a round is rejected). A room that ended through an empty room, a done over a bad run or a blocked outcome never adds its model, so the set is empty at the final attempt although the model failed."
  - "The same rooms' ladder record: devtools-stacks/rig-core/rigcore/common/ladder.py:293-308 (fold_history) only folds what the rotation wrote."
acceptance: "tests/test_final_attempt_avoids_failed_model.py (new) passes and fails before the change: with task rooms whose records show a served model and an outcome of blocked, empty or done-over-a-bad-run but no model_failed_families, attemptlane.final_lane (through final_attempt_lane with fake rows, tiers and ratings) does not return a lane whose head is that model while another free lane clears the floor, and when none does it returns the lane with the suffix naming the failed model; a task with no failed room still gets the strongest lane as before."
generated_by: agent
proposed_on: 2026-11-19
files: devtools-stacks/rig-core/rigcore/panel/attemptlane.py, devtools-stacks/rig-core/rigcore/common/ladder.py
new_files: tests/test_final_attempt_avoids_failed_model.py
estimate_h: 3
assumptions:
  - "The model a room was served by is on its goal record (the field lanes.py reads as served[current]) -> if it is missing for an ended room, that room is not counted and the notes say how many were missing."
  - "When no other lane clears the floor the final attempt still happens on the failed model's lane (as today), but the better answer when the task is large is to hand it to the splitter first -> that part is left to a later task; here only the choice of lane changes."
---

# The final attempt skips a lane whose head model already failed the task

## What it is / what it should become

The final attempt (one room on the strongest free lane before the owner card) is meant to avoid the model that already failed the task. The code has the rule, but its input, `model_failed_families`, is filled only when a review round of a room was rejected. A task that burned its rooms through other endings reaches the final attempt with an empty set, and the strongest lane then has the same head model as the lane that failed: the "final attempt" repeats the failure on another alias.

`final_attempt_lane` should also count, as failed, the model every ended room of the task was served by when that room's outcome was bad (blocked, partial, empty, done over a bad run), not only the rooms of the review-fix rotation.

## How to check it is done

`python3 -m pytest tests/test_final_attempt_avoids_failed_model.py` passes; the new file fails on the base.

## Boundaries

No change to the floors, to the rating index, to the lane pool or to when the final attempt is due (`parked.final_due`). No change to the review-fix rotation in `lanes.py`. Nothing is restarted.
