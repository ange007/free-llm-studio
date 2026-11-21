---
id: rig-merge-2026-11-21-git-finish-branch-locked-has-a-characterization-test
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "tests/test_git_finish_branch_locked_2026_11_21.py (new, no source change) drives the real git_finish_branch over real scratch repositories (the harness of test_git_finish_branch_safe_merge.py) and passes on the base: a clean merge (one commit, the record, branch and tree gone), the gate refusal and the already-merged answer, a branch that does not exist (MISSING with merge_missing on the record), a conflict (aborted, base/branch/tree untouched, resolver room recorded), two projects where the second fails (first result and record kept) and two projects that both merge (the room is stopped once, both trees go). With the two existing tests and the ratchets: 68 passed on CT 109."
source: measurement
severity: moderate
evidence:
  - "devtools-stacks/rig-core/rigcore/merge/finish.py:753 - `_git_finish_branch_locked` is 294 lines (ast, origin/future 2026-11-21); 246 of them are one `for project in (projects or []):` loop (779-1024)."
  - "Only 2 files under tests/ load it (grep of origin/future 2026-11-21): tests/test_tree_lease_2026_10_26.py, tests/test_a_merge_that_adds_a_dependency_refreshes_the_canonical_vendor.py."
acceptance: "tests/test_git_finish_branch_locked_2026_11_21.py (new) passes on the base (a characterization test) and still passes after the two later stages; it covers the clean, missing-branch, conflict and two-project cases."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/merge/finish.py
new_files: tests/test_git_finish_branch_locked_2026_11_21.py
---

# _git_finish_branch_locked gets a characterization test before it is cut

## Why

`_git_finish_branch_locked` (rigcore/merge/finish.py:753, 294 lines) has only two tests that load it (tests/test_tree_lease_2026_10_26.py, tests/test_a_merge_that_adds_a_dependency_refreshes_the_canonical_vendor.py), so a cut could not be proved. This stage adds the proof and changes no source.

## What changes

1. Create tests/test_git_finish_branch_locked_2026_11_21.py on scratch git repositories in `tmp_path` (the style of tests/test_tree_lease_2026_10_26.py): a clean fast-forward merge of one branch into the base; a branch that does not exist (the owner-action answer); a conflicting branch (the merge is aborted and the tree left clean); a two-project call where the second project fails (the first project's result is kept in the answer). Each asserts the return value's keys and the final state of the base branch and of the worktree.
2. No source file changes.

## How to verify

Run the new file and the two existing tests.

## Out of scope

Any change of finish.py.

