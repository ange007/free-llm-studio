---
id: rig-ops-2026-11-03-proposal-edit-writes-a-branch-the-checker-does-not-read
project: free-llm-studio
status: done
resolved_on: 2026-11-04
outcome: "proposal_edit and proposal_decide commit in a temp worktree on `installed` and record through rig/rig-ship <sha> --yes (its docs-only record step: moves installed, pushes it and main, refreshes both checkouts); refused when origin/installed is ahead of the local branch; a failed record names the commit. rig-ship itself unchanged. Not exercised against the live rig (the owner deploys)."
priority: P2
severity: moderate
source: measurement
estimate_h: 2
files: rig/mcp/rig_ops.py, tests/test_rig_ops_proposal_writes_live_line_2026_11_03.py
check: rig/slot-test <slot> tests/test_rig_ops_proposal_writes_live_line_2026_11_03.py
evidence:
  - "2026-11-03 ~19:40 UTC: rig-ops proposal_edit pushed five readiness rewrites to origin/main (f721108c, 8d73af8d, 85224ff2, 2afddafa, c6a4e7ec); task_check kept answering the old findings for all five, because the panel reads the canonical tree, which follows the branch `installed` and was refreshed only by the next rig-ship record (f1a48a64); then four answered ready, the fifth a minute later after the tree's sync."
  - "rig/mcp/rig_ops.py proposal_edit and proposal_decide work through a temp worktree on origin/main and push main; rig/rig-ship records `installed` and resets main to it, so a main-only commit is behind the live line until the next ship carries it."
  - "task_propose for project free-llm-studio answers that the rig's tree is not on a branch and its door writes nothing there (the rig's tasks go through a worktree and rig-ship), so no rig-ops tool can file or edit a rig task that the live line sees."
acceptance: "tests/test_rig_ops_proposal_writes_live_line_2026_11_03.py: for project free-llm-studio, proposal_edit and proposal_decide commit on top of `installed` and leave the canonical tree and CT 109's checkout holding the new file (through the record step rig-ship uses), so task_check right after an edit reads the edited text; fails before the change and passes after it."
---

# proposal_edit and proposal_decide write a branch the readiness check and the queue do not read

An operator or agent rewriting a rig proposal through rig-ops sees the readiness check answer the old text until someone ships, and a
promotion through proposal_decide does not reach the queue the dispatcher reads (evidence 1-2). Make both tools write where the panel and
the dispatcher read, the way rig-ship records a docs-only commit.

## Out of scope

Application projects (their trees are on a branch and the panel's door already writes them).
