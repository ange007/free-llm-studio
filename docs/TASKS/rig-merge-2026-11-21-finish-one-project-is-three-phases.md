---
id: rig-merge-2026-11-21-finish-one-project-is-three-phases
project: free-llm-studio
source: measurement
severity: moderate
depends_on: rig-merge-2026-11-21-git-finish-branch-locked-loop-body-is-its-own-function
evidence:
  - "devtools-stacks/rig-core/rigcore/merge/finish.py:1019 - the last block of the loop body (`a-merged-room-tree-is-removed`: the checkout is really gone, or the owner hears that it is not)."
acceptance: tests/test_git_finish_branch_locked_2026_11_21.py gains an ast check that no function this task touched is above 100 lines, passes after and fails before, and the earlier cases stay green.
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/merge/finish.py
---

# _finish_one_project is three phases (closing stage of the finish split)

## Why

After the previous stage `_finish_one_project` is about 250 lines; it must be cut by phase like the other long functions of the rig.

## What changes

1. Read `_finish_one_project`; cut it into three module-level functions along its own comment-headed steps (merge attempt, post-merge records, tree removal - the `a-merged-room-tree-is-removed` block at about line 1019 is the last), each at most 100 lines, with a small carrier for the shared locals. Each phase is cut out UNCHANGED: same statements in the same order; a local the next phase needs becomes a field of the carrier or a return value; no rename, no reformat, no comment edit, no new behaviour.
2. Add to tests/test_git_finish_branch_locked_2026_11_21.py: by ast no function of rigcore/merge/finish.py that this task touched is above 100 lines.

## How to verify

Run tests/test_git_finish_branch_locked_2026_11_21.py and the two existing tests; they must stay green.

## Out of scope

Any behaviour change; the other functions of finish.py.

