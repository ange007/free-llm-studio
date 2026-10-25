---
id: rig-merge-2026-10-24-a-reconcile-round-asks-a-merge-the-room-may-not-make
project: free-llm
source: operator
severity: major
status: done
resolved_on: 2026-10-25
outcome: "the rig starts the base merge (git merge --no-commit) in the room's tree before a reconcile round and commits it only when no marker is left; the resolver is no longer refused for having no directory; tested on real git repos on CT 109"
priority: P2
estimate_h: 4
depends_on: []
evidence:
  - "`review.fixround.review_fix_note` tells a conflicting room \"Merge the base into your branch and resolve the conflicts\"; `canvas-workspace/deny-git-writes.py` refuses `git merge` (ALWAYS set) from a room. `redgate.red_gate_note`'s `base` item asks the room to reconcile its files with `git show <base>:<file>`, which leaves both sides changing the same hunks: `git merge-tree` still conflicts."
  - "CT 109 bridge log 2026-10-24: 1270df07 got 'the round goes with a task to reconcile with the base' at 00:27, 00:51, 09:12 and 10:17 - the conflict stayed."
  - "2026-10-24: 2e79ccc0's conflict now gets the same reconcile round (`cause.open_merge_conflicts`); the conflict resolver could not start ('a reviewer without a tree of its own (no directory)', 00:03:37)."
acceptance: "(1) Before a reconcile round the rig itself starts `git merge --no-commit <base head>` in the room's own tree (as `merge.conflicts.prepare_conflict_tree` does for a resolver), the brief names the files with markers, and the rig's commit of the room's work makes the merge commit only when no marker is left (else the round is red with the files). (2) The resolver start failure 'a reviewer without a tree of its own' is found and fixed, with the record of where its tree should come from. (3) Measured on one conflicting branch: after the round `git merge-tree` is clean."
generated_by: operator
proposed_on: 2026-10-24
---

# A reconcile round asks for a merge the room may not make

The rig hands a conflicting branch back to its room to reconcile, but the room cannot `git merge` and editing its own side does not clear a
three-way conflict. The round should start from a merge the rig made, with the markers in the tree.
