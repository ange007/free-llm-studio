---
id: rig-review-2026-10-04-the-regression-check-punishes-the-rooms-own-task-file
project: free-llm
source: measurement
severity: moderate
evidence:
  - "c262813d goal record `round_regressions`: round 1 reset to d14ad0c, reason `files outside the task (1): docs/TASKS/vicus-prod-47-no-checkout.md`; the next fix message (03:59:55) says «Round 2 of 2 ... Round 1 was worse than round 0 ... your round 1 changes are gone»."
  - "92ef9061: reset for `phpunit.xml, routes/web.php, src/Auth/Models/User.php` on a task that adds tests for Auth."
  - "`rigcore/gate/rounds.py:131-136` treats any changed file not in the best round, not named in the task and not a lock file as outside. The room's own brief tells it to write out-of-scope files into the task file and evidence into `docs/plans/PLAN-<task>.md`."
acceptance: "`worse_reasons` ignores the room's own task file and plan file (`docs/TASKS/<task>*.md`, `docs/plans/PLAN-<task>*.md`) and any file listed under the task's `## Out of scope`. A round whose only «outside» files are those is not reset. Reset events do not consume a review fix round. A test shows the c262813d round-1 file list is not judged worse."
generated_by: rig-triage
proposed_on: 2026-10-04
---

# The regression check punishes the room's own task file

A reset throws away the room's work and spends a round. Doing it for the file the rig told the room to edit is a
rig bug, not a quality signal. Scope-widening for real source files (92ef9061) is a judgment call and is left
to the reviewer.

## Closed 2026-10-11

Fixed by 3690fd84 (archive: «fix: the rig bugs that kept reviews from ever approving a branch») (item 5: the regression check ignores the room's own task and plan file); tests/test_regression_check_ignores_the_rooms_own_docs.py.
