---
id: rig-panel-2026-10-23-a-room-on-a-branch-that-holds-the-work-is-briefed-to-build-it-again
project: free-llm
source: measurement
severity: moderate
status: done
resolved_on: 2026-10-24
outcome: "a dispatch that continues a branch with commits briefs the room first, right after WORKDIR, on the branch state, its newest commits, at most 8 changed files and the open findings; the PLAN and STEPS are those of the whole task already partly on the branch; findings are cut at a word; the branch state sentence has one owner (handover_note.branch_state); a fresh branch's brief is unchanged"
depends_on: []
evidence:
  - "Room 3059ae98 (pie-js-30-s4, 2026-10-22 22:12) continued branch task/components-pie-js-pie-js-30-a-mixed-selection--d92c2ac7, which already held three commits of earlier rooms (35ee886, 842a9f1, 5b28229, its own first `git log`). Its brief (11 638 characters) was the full first-attempt brief - the PLAN and STEPS 'Create shared-tool-panel.test.ts first', 'move the field loop into one private method' - with '## Open review findings of the earlier room d92c2ac7 on this branch (fix these first)' appended at its very end."
  - "3059ae98 then ran 281 actions: 189 reads, 71 searches, 0 edits, and ended MaxIterationsReached (8.9M prompt tokens). Its condensation summaries say 'No changes applied yet; investigation ongoing'."
  - "devtools-stacks/rig-core/rigcore/panel/dispatching.py builds this brief: `worker_brief(...)` first, then `_handover_note.attempt_sections(carried, ..., continued=own)` appended last; the branch's own state (commits ahead of the base, files changed) is not in it. An heir of the same task gets it: `handover_note.heir_sections` writes 'Branch state: `<branch>`, N commits ahead of the base'."
  - "Each review finding is cut at 300 characters (`handover_note.finding_lines` width=300): 3059ae98's first finding ends 'the panel shows a concrete valu'."
check: "rig/slot-test <slot> tests/test_a_continued_branch_brief_says_what_the_branch_holds.py"
acceptance: "The new test tests/test_a_continued_branch_brief_says_what_the_branch_holds.py builds the brief of a dispatch that continues a branch with commits ahead of the base and open findings, and shows that the branch state (commits ahead, the files changed) and the findings come before the PLAN and STEPS, that the PLAN is introduced as the plan of the whole task already partly on the branch, and that a finding is not cut inside a word."
estimate_h: 2
files: devtools-stacks/rig-core/rigcore/panel/dispatching.py, devtools-stacks/rig-core/rigcore/panel/brief.py, devtools-stacks/rig-core/rigcore/common/handover_note.py
generated_by: agent
proposed_on: 2026-10-23
---

# A room on a branch that holds the work is briefed to build it again

A dispatched room that continues a task's branch reads a brief written for an empty branch: build the test, move the loop. The note
that the branch already has that work and only the findings are open comes last, after the plan (evidence 1, 3), and the room never
edited a line (evidence 2). The one other room in the window with work already on its branch and a fix brief (1497414b) also made 0
edits, so the brief is not the whole cause; but it is the part the rig controls.

## What changes

1. `panel/dispatching.py`: when `continued_branch` is set, count the commits ahead of the working base and the files they change
   (`common.basebranch.working_base` with `subprocess_runner(host_dir)`, `git diff --name-only <base>...HEAD`, at most 8 files).
2. `panel/brief.py` `worker_brief`: an optional `carried` block placed right after WORKDIR - the branch state line (the same wording as
   `handover_note.heir_sections`, one owner for that sentence) and the open findings - and, when it is given, the PLAN heading says the
   plan is the whole task's and the branch already holds part of it.
3. `common/handover_note.py` `finding_lines`: cut at a word boundary with an ellipsis.

## How to verify

The new test; then `rig/room-steps` on the next continued-branch dispatch: an edit within the first 40 actions.

## Out of scope

Heir and fix-round briefs (they already carry the branch state), the findings budget of 2400 characters, the review itself.
