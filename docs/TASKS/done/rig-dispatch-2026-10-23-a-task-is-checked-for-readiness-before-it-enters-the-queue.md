---
id: rig-dispatch-2026-10-23-a-task-is-checked-for-readiness-before-it-enters-the-queue
project: free-llm
source: owner
severity: major
depends_on: []
evidence:
  - "The owner (2026-10-23): will the tasks we add be understood by any model the rig runs? Rooms run on free models, weaker than the reviewers who write the tasks."
  - "rigcore/panel/taskedit.py apply(): moving a task to the queue checks only that `acceptance` is present and `severity` is known. Nothing checks that the evidence paths exist in the project, that the task names how to verify it, that it does not lean on material the room cannot see (a screenshot under free-llm/.scratch, 'see the review'), or that its size suits one room."
  - "2026-10-22: 40 pie-js tasks from an independent review were queued; several are estimated at 16-24 h, and their evidence cites review screenshots kept outside the project tree."
acceptance: "taskedit.apply (and any other road into the queue: the dispatcher's own pick of a task file) runs one readiness check, a pure function in rigcore/common: every evidence path that looks like `path:line` or `path` exists in the project's tree; the task names a check (a test name, a spec, or a proj-test/slot-test command) in its acceptance or body; no reference into another repository or a scratch directory; estimate_h above a setting (default 6) means the scout splits it before a working room (the dispatcher already scouts; the check makes it mandatory). A failing check refuses the move with each reason in the panel's language, and the proposed page shows a 'not ready' mark with the reasons. Tests: one per rule, plus the 40 pie-js files read as fixtures. The same function is the only door for every writer of a task:
  (1) the rig-ops MCP gets `task_check(project, task)` and `task_propose(project, fields)`, which validates, writes the file into
  docs/TASKS/proposed and commits it through the same owner-commit path the panel uses (no agent writes task files by hand);
  (2) the rooms' and reviewers' own proposals (`rigcore/panel/improvefile.py`) pass through it; (3) a skill
  `.claude/skills/rig-task-writing` teaches how to write a task a weaker model can carry out (template, one good and one bad
  example, what to name) and points at the check's messages instead of restating the rules. A test fails if the skill text
  or the MCP restates a rule the check owns (grep for the rule constants)."
generated_by: owner
proposed_on: 2026-10-23
priority: P1
estimate_h: 10
---

# A task is checked for readiness before it enters the queue

Tasks are written by strong reviewers and executed by weaker free models. A task a room can carry out on its own names
its files, says how to verify it, carries its evidence inside the project, and fits one room. Check that once, in one
place, at the door of the queue, instead of finding out from a room that gave up.

The owner asked (2026-10-23) for a skill or an MCP with the rules: both are doors to the one check, never a second copy of it.
Also note: the rig-ops MCP did not connect in the operator's session on 2026-10-22/23 (CONNECTION_CLOSED); fix that first.
