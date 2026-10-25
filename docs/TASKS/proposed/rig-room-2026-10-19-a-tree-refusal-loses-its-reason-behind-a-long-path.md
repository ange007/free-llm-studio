---
id: rig-room-2026-10-19-a-tree-refusal-loses-its-reason-behind-a-long-path
project: free-llm-studio
source: agent
severity: minor
priority: P3
estimate_h: 0.5
depends_on: []
evidence:
  - "`rigcore.git.ensure_task_tree` answers a refusal as `дерево <checkout>: <said>[:200]` (git.py, the `RIG_TREE:refused:` branch). The shell's text is
    `<path> holds files that are not a git init skeleton`; with a long checkout path the 200-character cut removes the REASON and keeps the path."
  - "Measured 2026-10-19 on CT 109: tests/test_released_worktree_is_not_reinitialised.py::test_a_path_with_files_and_no_repository_is_refused_and_untouched
    fails with `rig/slot-test wtkeep ...` (the why ends `... holds files that are not a git init skeleto`) and passes with `rig/slot-test w ...`: the same
    code, five characters of slot name. The failure is in no baseline because the baseline slot name is short."
acceptance: "A refusal's reason survives any path length: the text puts the reason first, or cuts the path and not the reason, and the test passes under a
  slot named with 40 characters."
generated_by: agent
proposed_on: 2026-10-19
---

# A tree refusal loses its reason behind a long path

`ensure_task_tree` cuts the refusal text at 200 characters after the path. On a deep tree (`/mnt/mega/.worktrees/<36-character cid>/<project>` plus a long
mount prefix) the owner reads the path and a half sentence. Found while running `--affected` from a slot with a six-letter name.
