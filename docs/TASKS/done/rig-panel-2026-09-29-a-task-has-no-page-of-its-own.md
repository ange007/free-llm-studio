---
id: rig-panel-2026-09-29-a-task-has-no-page-of-its-own
project: free-llm
source: measurement
severity: important
evidence:
  - "2026-09-29: one task's story was spread over the review card (one attempt), the /tasks row (possibly another attempt, see rig-panel-2026-09-29-the-tasks-page-names-an-older-attempt-as-the-latest), /dash rooms, notices, actions.log and run-snapshots/*.goal.json. pie-js-12 alone had 3 attempts (d7f3fbf3, 4be7d8c9, earlier), 5 review rounds and 3 fix rounds, and was then split into 5 stages."
acceptance: "a /task/<project>/<id> page shows: header (status, who acts next, branch, base, latest attempt), a timeline (attempts, rooms, review rounds with verdict, findings and model, fix rounds with lane and model, gate runs with tests/validate/lint/autofix/hygiene, merge, demo rebuild), the merge checklist, files and diff (reusing the review page's views), and the actions; every task link in the panel opens it; proven by tier-3 tests and by pie-js-12's page showing all its attempts and stages."
generated_by: measurement
proposed_on: 2026-09-29
---

# A task has no page of its own

Part of docs/research/2026-09-29-panel-information-architecture.md.

Build it on data already recorded: goal records, actions.log, room-audit. Do not add a new store.

## Closed 2026-10-11

Built by 85a35f53 (archive) ('the task page with its Review section (slice 4)') and refined by 7fb8e48a (archive: «panel: phone dark evidence of the merged inbox and task page»), de5b944b (archive: «panel: live review 3 must-fix - queue agrees with the inbox, real…») and 6e1237f1 (archive: «panel: tier 3 reads a closed fold with text_content»): devtools-stacks/review-panel/pages/task.html with rigcore/panel/taskpage.py (header, attempts, review rounds with verdict and findings, merge checklist, stages, actions); tests/test_panel_taskpage.py and tests/tier3/test_task_page.py.
