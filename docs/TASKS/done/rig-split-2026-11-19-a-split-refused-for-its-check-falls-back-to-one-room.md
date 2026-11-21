---
id: rig-split-2026-11-19-a-split-refused-for-its-check-falls-back-to-one-room
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "Implemented by the deploy commit 565489a1 (2026-11-19), whose message did not name the task: a stage gets a derived check or the task runs whole (run_whole, tasks.whole_fallback_max_h); tests/test_split_check_derived_or_run_whole.py, tests/test_split_stage_check_rules_stay_safe.py. Closed by the 2026-11-21 triage."
source: review
severity: moderate
evidence:
  - "Dispatcher journal on the rig host, command: journalctl --since '-30 min' | grep -a 'its split was refused for its form' (read 2026-11-19 11:25 UTC): 15 distinct tasks (14 pie-js, 1 vue-block-builder) held with 'stage 1: its check is the whole task's check `npx vitest run <one test file>`; only the LAST stage carries it', for example pie-js-90, pie-js-47, pie-js-65, pie-js-55 stage s1, pie-js-54 stage s5; each line ends 'the rig's own limit, asked again when the rig or the brief changes'. The panel state has no dispatch code for them (every one is only in the journal)."
  - "devtools-stacks/rig-core/rigcore/split.py:822-824 - validate_plan refuses a stage whose check equals the whole task's check when it is not the last stage; devtools-stacks/rig-core/rigcore/split.py:840-841 refuses a stage whose check runs the spec that proves the whole task."
  - "devtools-stacks/rig-core/rigcore/split.py:667-678 (_repair_stage) mends it only by deriving a spec from a NON-test source file listed in the stage's files, and only while the stage has room (len(files)+len(new) < MAX_FILES_PER_STAGE); when the task's one test is the whole proof and a stage lists no other source or is full, no mend applies."
  - "devtools-stacks/rig-core/rigcore/split.py:1675-1680 - after two mend passes and the model's retries the result is status 'refused' and the task waits for 'the next rig version or brief' (setting lifecycle.who_fixes); devtools-stacks/rig-core/rigcore/split.py:1471 (_run_whole) already exists as the way a one-stage plan is run uncut, writing run_whole: on the task, but a refused plan does not use it."
acceptance: "tests/test_split_refused_for_its_check_runs_the_task_whole.py (new) passes and fails before the change: run_split on a task whose plan the model gives as two stages where stage 1 carries the whole task's check (fake planner, scratch repository as in tests/test_split_asks_the_whole_door_2026_11_05.py) either returns a plan whose stages all pass validate_plan (the early stage gets a check of its own spec, a new test file written by its first step) or, when no such check can be made by rule, returns the 'whole' status and writes run_whole to the task when its estimate_h is at most the new setting tasks.whole_fallback_max_h (default 12), and stays 'refused' for a task whose estimate_h is above it; other refusal reasons (a missing file, an unrunnable check) are unchanged."
generated_by: agent
proposed_on: 2026-11-19
files: devtools-stacks/rig-core/rigcore/split.py, devtools-stacks/rig-core/rigcore/common/settings.py
new_files: tests/test_split_refused_for_its_check_runs_the_task_whole.py
estimate_h: 5
assumptions:
  - "How large a task may still run whole -> a new registered setting tasks.whole_fallback_max_h (default 12 hours of estimate_h); a larger task stays refused for the owner, so the rig never starts a room it already measured as too big."
  - "Deriving a stage-specific check is preferred to the whole-task fallback, because it keeps the split -> the room first tries to give the early stage the check of the one new test file its steps write, and uses the fallback only when that cannot be done by rule."
---

# A split refused for its check falls back to one room

## What it is / what it should become

Fifteen task ids (some of them stages) are held by the splitter's form gate: its plan gives an early stage the check that proves the whole task, and only the last stage may carry that. The rig has no further mend, so the task waits for "the next rig version or brief" and never reaches a room, although many of them are single-test tasks (one new test file is the whole proof) that one room could carry out.

Two ways out, in this order. First, give the early stage a check of its own when a rule can: the test file its steps create. Second, when that cannot be made, run the task whole (`run_whole`, as `_run_whole` already does for a one-stage plan) provided it is not larger than the setting allows. A task too large for one room keeps the refusal, with the same sentence.

## How to check it is done

`python3 -m pytest tests/test_split_refused_for_its_check_runs_the_task_whole.py tests/test_split_asks_the_whole_door_2026_11_05.py` passes; the new file fails on the base. Afterwards, with the room's notes, the command of the first evidence line over 30 minutes lists fewer tasks, and the notes name those that stay and why (too large, another rule).

## Boundaries

No new model call and no change to the other form rules (`does not exist`, `not runnable`, `never collected`). Do not write `run_whole` into any project's task files by hand and do not restart the dispatcher: the next tick reads the new rule.
