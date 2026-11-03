---
id: rig-review-2026-11-03-an-improvement-task-with-nothing-left-to-do-lands-on-the-owner
project: free-llm-studio
status: proposed
priority: P2
severity: moderate
source: measurement
estimate_h: 4
files: devtools-stacks/rig-core/rigcore/review/improvements.py, devtools-stacks/rig-core/rigcore/onbase.py, devtools-stacks/rig-core/rigcore/common/parked.py, tests/test_improvement_task_nothing_left_2026_11_03.py
check: rig/slot-test <slot> tests/test_improvement_task_nothing_left_2026_11_03.py
evidence:
  - "2026-11-03 inbox: 4 of 15 'rig gave up' cards were review-improvement tasks (`<task>-improvements`, generated_by review-improvements): pie-js-document-source-by-reference-s1-...-improvements parked check_green_on_base (its check names one existing test, format.source-reference.test.ts, green on the base before any work); pie-js-30-a-mixed-selection-...-s4-...-improvements and pie-js-export-scale-...-s1-...-improvements parked 'empty' / 'unread' (check `proj-test components/pie-js unit`, the room left no commit on top)."
  - "components/pie-js/docs/TASKS holds 33 open improvement tasks and 1 done (vue-block-builder 2 open); 32 of them have not had a room yet, so each one that is already in place will reach the owner the same way."
  - "Since 2026-11-02 the reviewer's small exact fixes are applied by the rig (project.review_fixes, submit_review_v6 edits), so more of an improvement list is already in the code when its task runs."
acceptance: "tests/test_improvement_task_nothing_left_2026_11_03.py: (1) an improvement task (generated_by review-improvements) whose room ends with no commit and an outcome that names every item as already applied or not applicable is closed as done with that note (one commit moving the file, the outcome section listing the items), not parked empty; (2) an improvement task's check that names an existing test green on the base is measured as a regression check (as a whole-suite check is), not parked check_green_on_base; (3) a non-improvement task keeps today's empty and green-on-base parks; (4) render_improvement_task leaves out the items the reviewer's applied edits already made (review_patch_log of the reviewed room); fails before the change and passes after it."
---

# An improvement task with nothing left to do lands on the owner

Review-improvement tasks are lists ("apply each, or strike it with a reason") checked by tests that already pass, so a room that finds the
list already done leaves no commit and the task parks for the owner as empty or green-on-base (evidence 1). 33 more wait in pie-js
(evidence 2), and the reviewer's own applied fixes make it more common (evidence 3). Close such a task as done when its room says every
item is in place, measure its check as a regression check, and do not file items the rig already applied.

## Out of scope

How reviewers choose improvements; the empty-room rule for ordinary tasks.

## Outcome

Done 2026-11-03 on `fix/improvement-tasks`. An improvement task is told by `generated_by: review-improvements` (`taskfile.is_improvement_task`) in all three places: (1) `audit.judge.close_nothing_left` closes it as done (one commit, `## Outcome` listing the items) when its empty room names every item as already applied or not applicable; (2) `measure.base_class` makes its check on an existing test a regression check (read by `onbase.dispatch_verdict` and the readiness door); (3) `improvements.without_applied` leaves out what `review_patch_log` says was applied (read by `improvefile` and `render_improvement_task`). Ordinary tasks keep their parks. Tests: tests/test_improvement_task_nothing_left_2026_11_03.py. Rule recorded in docs/OPERATOR.md.
