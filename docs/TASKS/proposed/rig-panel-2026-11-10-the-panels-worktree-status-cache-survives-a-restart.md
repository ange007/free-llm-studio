---
id: rig-panel-2026-11-10-the-panels-worktree-status-cache-survives-a-restart
severity: critical
priority: P0
project: free-llm-studio
source: measurement
estimate_h: 3
files: devtools-stacks/host-scripts/review-server, devtools-stacks/rig-core/rigcore/common/branchfacts.py, tests/test_panel_worktree_status_survives_restart_2026_11_10.py
check: python3 -m pytest tests/test_panel_worktree_status_survives_restart_2026_11_10.py
evidence:
  - "CT 109, 2026-11-10, ps sampling for 290 s right after a review-server restart: review-server spawned 469 git processes (~97/min), mostly `git status --porcelain --untracked-files=no` per worktree over NFS; the canvas shells after their fix (f988b26e) spawned ~28/min"
  - "the panel worktree-status cache (rig 3010a0d1, branchfacts / review-server) is memory-only, so every ship, which restarts review-server, empties it and the next minutes re-ask every worktree"
acceptance: "tests/test_panel_worktree_status_survives_restart_2026_11_10.py fails before the change and passes after it: a status answer cached before a simulated restart is served after it without a git call while the worktree HEAD and index mtime are unchanged, and is re-asked once either changes; the existing panel git-cache tests stay green."
generated_by: agent
proposed_on: 2026-11-10
---

# The panel worktree-status cache survives a restart

## Why
Every ship restarts review-server and empties its in-memory git cache, so for minutes after it asks `git status` of every worktree again over NFS (evidence 1, 2).

## What changes
1. `branchfacts` (or the review-server cache it backs): persist the worktree-status and branch-facts entries to a small file through filestore (keyed by worktree path + HEAD sha + index mtime), load it at start.
2. Entries whose key no longer matches are dropped on read; the file is rewritten at most once a minute.
3. The new test as in the acceptance.

## Out of scope
What the panel shows; the canvas shells (already batched in f988b26e).
