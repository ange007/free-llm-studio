---
id: rig-tasks-2026-11-09-the-readiness-check-refuses-a-check-on-a-file-nobody-creates
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "Solved in the brief, not at the door. The door already reads an absent test the check runs as a new one (2026-10-31: the test the check runs is the one it creates, tests/test_taskready_stage_paths_2026_10_31.py), and the brief never reads new_files, so a refusal asking to declare the spec in new_files would not have told efi-7 or vbb-9 to write it. worker_brief now adds to DONE WHEN, for each test file the check runs that the room tree lacks and the steps do not already name: Not in your tree yet: <path>. Writing it, at exactly that path, is part of the task (prompts.new_test_rule). Item 3 (red_only) is not done: a stage-0 make-the-check stage (check_expect runs) is test-only by design and is carried to the last stage. Item 4: split.validate_plan already requires a stage check spec to be one of its own files and asks the door through stage_door_findings. Tests: tests/test_a_brief_says_the_check_test_is_to_be_written_2026_11_21.py (5, 2 red on the base); with every test of worker_brief/prompts and the ratchets 571 passed on CT 109 (1 failure also red on future: rig-tests-2026-11-21-two-tests-red-on-future)."
severity: major
source: measurement
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/common/taskready.py, tests/test_the_readiness_check_refuses_a_check_on_a_file_nobody_creates_2026_11_09.py
check: rig/slot-test <slot> tests/test_the_readiness_check_refuses_a_check_on_a_file_nobody_creates_2026_11_09.py
evidence:
  - "2026-11-09, vue-edit-form-inputs efi-7 (InputFactory/ValidationEngine under 500 lines): its check runs a size spec that is in `check` and in `files` but not in `new_files` and was never created; the room refactored 12 files and wrote no spec (room 35e5de99)."
  - "2026-11-09, vue-block-builder vbb-9 (BaseElement/Editor.vue under 500 lines): the same shape, the spec in check and files, not in new_files, never created; the room's diff is empty."
  - "2026-11-09, efi-validation-errors-on-mount stage s5-s2 and vbb-tests-docs-project-map: the stage's whole deliverable is a check with `check_expect: red` (a red-by-design spec) and no production file, so a stage that succeeds changes nothing the project runs."
  - "devtools-stacks/rig-core/rigcore/common/taskready.py:311-330 path_findings: an absent test file listed in `files` is read as a new one (`not is_test_file(path)` exempts it from `files_missing`), and only where it sits is judged (check_not_collected): a spec named in check and files but declared nowhere as new passes the door."
  - "devtools-stacks/rig-core/rigcore/common/taskready.py:294-308 check_findings: `check_expect` only switches off `check_on_base`; no rule asks what a `red` stage delivers besides the spec."
  - "devtools-stacks/rig-core/rigcore/split.py:753 validate_plan checks a planned stage before it is written and split.py:1009 writes its new_files; path_findings says it is the rule validate_plan shares, but split.py does not call it by name, so a stage can be written that the door then refuses."
acceptance: "tests/test_the_readiness_check_refuses_a_check_on_a_file_nobody_creates_2026_11_09.py (new) fails before the change and passes after it: check_ready answers a refusing finding for a task whose check runs a test file that is neither in the tree nor in new_files, and for a stage with check_expect red whose files list holds no file besides test files; a check on a file listed in new_files, a check_expect red task that also lists a production file, and a task whose check runs only existing files stay ready; the rest of tests/test_door_refuses_what_the_dispatcher_cannot_run_2026_11_05.py stays green."
---

# The readiness check refuses a task whose check names a file nobody creates, and a red stage with no production file

A task whose spec is named in `check` and `files` but not declared as new reaches a room that has nothing to run, and a stage that is only a red spec
delivers nothing the project uses (evidence 1-3). The door accepts both today (evidence 4, 5).

## What changes

1. `tests/test_the_readiness_check_refuses_a_check_on_a_file_nobody_creates_2026_11_09.py` (new, in the style of `tests/test_door_refuses_what_the_dispatcher_cannot_run_2026_11_05.py`): the cases in the acceptance.
2. `devtools-stacks/rig-core/rigcore/common/taskready.py` `path_findings`: for each test file the check runs (`specs`) that `exists` denies and `new_files` does not list, a finding
   `check_file_missing` (new rule: add it to `RULES`, to the module's rule list and to the catalogue of finding texts, one sentence that says to list the file in `new_files`).
3. Same file, `check_findings`: for `check_expect: red`, a finding `red_only` when every path in `files` and `new_files` is a test file (the stage delivers no production file):
   the sentence says to put the spec and the production fix in one stage with a green check.
4. `devtools-stacks/rig-core/rigcore/split.py` `validate_plan` (line 753): ask the same two findings for a planned stage (call `taskready.path_findings` and the new `red_only` rule, not a copy of them), so the splitter cuts the stage again instead of writing one the door refuses.

## How to verify

`rig/slot-test <slot> tests/test_the_readiness_check_refuses_a_check_on_a_file_nobody_creates_2026_11_09.py`, then `rig/slot-test <slot> tests/test_door_refuses_what_the_dispatcher_cannot_run_2026_11_05.py`.

## Out of scope

The park a room gets when it never wrote the spec (`docs/TASKS/proposed/rig-gate-2026-10-31-a-spec-the-room-never-wrote-is-not-an-uncollected-check.md`), the dispatcher's base run, existing tasks in the queue (they are re-read by the same door when next moved).
