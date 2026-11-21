---
id: rig-merge-2026-11-21-git-finish-branch-locked-loop-body-is-its-own-function
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "The body of _git_finish_branch_locked's project loop (245 lines) is now _finish_one_project(d, project) over a small _Merge carrier (cid, branch, title, source, why, row_now, head_now, the results list and merged_projects set it fills, and room_stopped, written back at the end because one stop per room per merge spans the projects); the statements moved unchanged, de-indented by one level, except that the seven loop 'continue' statements are 'return' now (they end the project the way they ended the iteration). _git_finish_branch_locked is 51 lines (was 294). The characterization test gains the ast check (_finish_one_project exists, at most 60 lines for the locked merge) and stays green with the two existing tests; one source-text test of the dependency refresh reads _finish_one_project. 42 test files naming the merge and the ratchets: 498 passed, 2 skipped (CT 109)."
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

