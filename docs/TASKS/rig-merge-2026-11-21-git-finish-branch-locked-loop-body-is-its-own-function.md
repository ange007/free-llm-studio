---
id: rig-merge-2026-11-21-git-finish-branch-locked-loop-body-is-its-own-function
project: free-llm-studio
source: measurement
severity: moderate
depends_on: rig-merge-2026-11-21-git-finish-branch-locked-has-a-characterization-test
evidence:
  - "devtools-stacks/rig-core/rigcore/merge/finish.py:779-1024 - the loop body, 246 lines."
acceptance: "tests/test_git_finish_branch_locked_2026_11_21.py stays green and gains a check that `_finish_one_project` exists, and tests/test_tree_lease_2026_10_26.py stays green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/merge/finish.py
---

# _git_finish_branch_locked: the per-project loop body becomes `_finish_one_project`

## Why

246 of the function's 294 lines are the body of one `for project in (projects or []):` loop. Moving the body out leaves a loop of a few lines and gives the next stage something small to cut.

## What changes

1. In rigcore/merge/finish.py cut the body of the loop (lines 780-1024) into `_finish_one_project(cid, project, branch, title, source, ...)`; the values the loop accumulated across projects (the result list, any early-exit flag) are returned or passed in. Each phase is cut out UNCHANGED: same statements in the same order; a local the next phase needs becomes a field of the carrier or a return value; no rename, no reformat, no comment edit, no new behaviour.
2. Add a test to tests/test_git_finish_branch_locked_2026_11_21.py: `_finish_one_project` exists and `_git_finish_branch_locked` is at most 60 lines.

## How to verify

Run tests/test_git_finish_branch_locked_2026_11_21.py first (green before you start), then the two existing tests.

## Out of scope

Splitting `_finish_one_project` itself (the next stage).

