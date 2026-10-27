---
id: rig-merge-2026-10-27-one-commit-per-task-and-a-diff-scope-refusal-at-merge
project: free-llm-studio
source: review
severity: minor
estimate_h: 4
depends_on: []
evidence:
  - "moved from pie-js (pie-js-commit-hygiene-on-future and its stages s0, s1, rejected there on 2026-10-27 by the operator): its acceptance asks free-llm's docs/OPERATOR.md and merge gate for three rules no pie-js room can change; room 9172e81f wrote a docs/OPERATOR.md inside pie-js instead and its review refused it (branch kept as /var/backups/rig-operator-2026-10-27/pie-js-9172e81f-commit-hygiene.bundle on CT 109)"
  - "pie-js future, 2026-08-22..10-22: 585 commits, ~100 'робота агента: wip:' commits, 71 'route:' notes, ~40 task moves; agent commits c40956d (deleted packages/playground) and b65fa9b/f076e26 (deleted compose.demo.yaml, restored by 851df09) changed files outside their task"
  - "devtools-stacks/rig-core/rigcore/merge/finish.py:708-712 merges a room's branch with `--no-ff`, keeping every wip commit; gate/rounds.py `outside_task` judges a fix round's scope, but nothing refuses a MERGE for out-of-scope files"
acceptance: "A decision is recorded in docs/OPERATOR.md section 7 for (1) squashing a room's branch into one commit named by its task at merge, (2) refusing a merge whose diff touches files outside the task's files/new_files, its tests and its task file, (3) refusing debug*/wip*/zz-* files; each rule the owner accepts has a test under tests/ that fails before the merge-gate change and passes after."
files: devtools-stacks/rig-core/rigcore/merge/finish.py, devtools-stacks/rig-core/rigcore/gate/rounds.py, docs/OPERATOR.md
generated_by: agent
proposed_on: 2026-10-27
---

# One commit per task at merge, and a merge refused for files outside the task

An owner decision first, because it changes every project's history: squash or keep `--no-ff`, and whether out-of-scope files refuse a merge
or only warn. The scope rule must reuse `gate.rounds.outside_task` (one scope rule), not a second list. Filed by hand: the panel's door refused
every write on 2026-10-27 because the canonical free-llm-studio tree on CT 109 was dirty.

## Out of scope

Rewriting existing history.
