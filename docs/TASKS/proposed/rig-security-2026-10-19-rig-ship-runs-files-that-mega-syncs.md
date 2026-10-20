---
id: rig-security-2026-10-19-rig-ship-runs-files-that-mega-syncs
project: free-llm
source: independent-review
severity: critical
priority: P0
estimate_h: 2
depends_on: []
evidence:
  - "Opus review of docs/research/2026-10-19-ship-from-the-panel-design.md (branch design/panel-ship), 2026-10-19: rig/rig-ship repo_root() (rig-ship
    ~1106) runs the copy in the checkout it is started from. The main checkout ~/Domains/free-llm is synced through MEGA with /mnt/mega/free-llm on
    CT 109, and agent-canvas mounts the projects root at /workspace (agent-canvas/compose.yaml), so root on CT 109 - or a room agent that gets past
    the deny-*-writes hooks - can rewrite rig/rig-ship, which then runs with the operator's root ssh keys to every host at the next ship."
  - "Worktrees under .claude/worktrees are MEGA-ignored (-dpG:.claude/worktrees), which is why ships from a ship/* worktree are not exposed; ships from
    the main checkout are."
  - "Related, same review: the operator machine's local-runner runs Claude with bypassPermissions on task files that arrive through MEGA (task-file
    content written by rooms or by anyone with write access to /mnt/mega is executed as instructions with full permissions)."
acceptance: "(1) rig-ship refuses to run when its own file differs from the committed blob of the commit it ships from (git diff --quiet HEAD --
  rig/rig-ship), and when started from a MEGA-synced tree without an explicit operator flag; the documented way is a ship/* worktree or a detached
  worktree outside ~/Domains. (2) rig/core-pin and rig/slot-test get the same self-check. (3) [MOOT 2026-10-19: the local runner was removed, see OPERATOR.md "No local runner"] A decision and a fix for local-runner: it runs only on
  task files that are committed on `installed` (git objects, not working files), or without bypassPermissions. (4) Tests for the self-check."
generated_by: operator
proposed_on: 2026-10-19
---

# rig-ship runs files that MEGA syncs

The tool that installs on every host as root runs from a tree that MEGA syncs with the devtools container, where agents work. Whoever can
write that tree can change what runs with the operator's keys.
