---
id: rig-ops-2026-10-26-room-tool-takes-a-review-packet-file-for-the-worktree
project: free-llm-studio
status: proposed
evidence:
  - "rig-ops room('cbb5cab3') 2026-10-26: worktree.path = /opt/data/projects/.worktrees/cbb5cab3-.../REVIEW-PACKET-cbb5cab3-fd2dc25a.md, head = 'fatal: cannot change to ... Not a directory', dotgit_is_file false"
acceptance: "room() names the room's project checkout directory (the one holding .git) even when the room's .worktrees/<cid>/ directory also holds files such as REVIEW-PACKET-*.md; a test with such a file beside the checkout"
---

# The rig-ops room tool takes a review packet file for the worktree

`rig/mcp/rig_ops.py` `room()` picks the first entry of `/opt/data/projects/.worktrees/<cid>/` as the checkout. When the
reviewer left `REVIEW-PACKET-<cid8>-<sha8>.md` there, the tool reports a broken tree (`.git` neither file nor dir), which
reads like a lost worktree to whoever triages the room (rig-room-analysis step 3 says to tar the tree before touching it).
Pick the entry that is a directory holding `.git`, the same rule the canvas uses to name a room's workdir.
