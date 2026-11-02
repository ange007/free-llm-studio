---
id: rig-merge-2026-11-02-a-merge-and-a-close-by-hand-check-the-whole-tree-out-over-nfs
project: free-llm-studio
status: done
priority: P2
severity: major
source: measurement
estimate_h: 4
evidence:
  - "2026-11-02, CT 109, /opt/data/projects (NFS from VM 105): `git worktree add --detach` of kontrl (1878 files) took 88.3 s and `worktree remove --force` 21.9 s; pie-js (961 files) 28.4 s + 16.4 s; the commit itself 0.6-1.5 s (probe script, no ref moved)"
  - "the same cost made every panel task edit of kontrl take about two minutes (actions.log 2026-11-02 15:17-15:30: kontrl edits 40-75 s apart, run one after another); `split.commit_files` now builds its commit with a scratch index (`split.commit_object`, 0.3 s on kontrl)"
  - "devtools-stacks/rig-core/rigcore/merge/squash.py:55 still builds every task's squash commit in a scratch worktree (`git worktree add --detach <merge_checkout> <base_sha>`)"
  - "devtools-stacks/rig-core/rigcore/panel/taskclose.py:36 the owner's close by hand moves the task file through a scratch checkout under PROJECTS_ROOT/.worktrees when the tree is dirty"
acceptance: "tests/test_merge_squash_without_checkout_2026_11_02.py::test_a_squash_of_a_clean_branch_builds_no_worktree fails before the change and passes after it (a clean squash is built with `git merge-tree --write-tree` and `commit-tree`, the scratch worktree only for a conflict), and the rest of the merge tests stay green."
files: devtools-stacks/rig-core/rigcore/merge/squash.py, devtools-stacks/rig-core/rigcore/merge/finish.py, devtools-stacks/rig-core/rigcore/panel/taskclose.py, tests/test_merge_squash_without_checkout_2026_11_02.py
---

# A merge and a close by hand check the whole tree out over NFS

The panel's task edit took two minutes on kontrl because the rig checked the whole project out into a scratch worktree on the NFS share to commit one
file (evidence 1, 2); that path is fixed. The merge (evidence 3) and the owner's close by hand (evidence 4) still do the same.

## What changes

1. Measure first: time one merge of a kontrl task on the live rig (the shell `squash.py` builds: worktree add, squash, commit, remove) and write the
   numbers into this file.
2. `merge/squash.py`: when the branch merges cleanly onto the base, build the tree with `git merge-tree --write-tree <base> <branch>` and the commit with
   `commit-tree` (the task file's move applied to that tree with a scratch index, as `split.commit_object` does); keep the scratch worktree only for a
   conflict the resolver works in.
3. `panel/taskclose.py`: move the task file through `split.commit_files` instead of its own scratch checkout.

## Out of scope

The resolver's conflict flow, the archive refs, the squash message format.

## Outcome (2026-11-02, branch perf/merge-no-checkout)

Measured on CT 109 over the NFS share, on throwaway `--shared` clones (no live ref moved), the old build per merge or close:

| step | kontrl (1878 files) | pie-js (960 files) |
|---|---|---|
| worktree add | 82.1 s | 25.9 s |
| merge --squash | 0.8 s | 0.5 s |
| move + commit | 0.1 s | 0.2 s |
| worktree remove | 20.6 s | 8.1 s |
| new merge build (canvas container, real scripts) | 0.34 s + commit 0.08 s | 0.30 s + commit 0.80 s |
| new close build (CT 109) | 0.39 + 0.28 s | 0.15 + 0.19 s |

Same tree as the old build (probe: `SAME TREE` for both). ~10-20 merges a day (`merges.jsonl`: 146 from 10-14 to 11-02, 100 in the last
week); closes by hand are rare (11 since 10-08). Done: `merge/squash.py` builds with `git --attr-source=<base> merge-tree --write-tree` /
`git apply --cached` in a scratch index under /tmp, writes out only `docs/TASKS`, commits with `commit-tree`; `panel/taskclose.py` commits through
`split.commit_object`. The conflict flow kept its codes; the scratch worktree is not used for a conflict either (the resolver works in its own tree).
