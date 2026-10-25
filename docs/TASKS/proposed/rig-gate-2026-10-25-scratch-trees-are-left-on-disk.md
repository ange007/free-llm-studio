---
id: rig-gate-2026-10-25-scratch-trees-are-left-on-disk
project: free-llm-studio
source: operator
severity: minor
priority: P3
estimate_h: 2
depends_on: []
evidence:
  - "2026-10-25, VM 105: 57 `.worktrees/f2p-<cid8>/` directories (2026-10-04 .. 10-24), most holding a whole checkout and a root-owned node_modules, none registered with git (f2p-07f0685b/pie-js: no `.git`, `git worktree list` of components/pie-js does not name it). `gate.base.remove_scratch_tree` runs `git worktree remove --force` then sk-run `tree-rm`; journal shows `tree-rm` lines for some (f2p-df4689a2, f2p-1e1b0012 gone) while f2p-c6cffa54/pie-js is still there after `tree-rm ... size=23M` at 20:17."
  - "Since rig-gate-2026-10-24 (`gate.landing`) the merge gate's `_<cid7>` scratch trees go through the same remover; a leftover one makes the gate measure the room's own tree again (logged), it does not fail."
acceptance: "Every scratch tree the rig makes (`f2p-`, `_<cid7>`) is gone after its pass, or the pass says why it is not (one log line naming the path and what is left); the 57 leftovers are removed once by a dry-run-first sweep; a test drives `remove_scratch_tree` against a tree holding a root-owned file the way sk-run leaves one."
generated_by: operator
proposed_on: 2026-10-25
---

# The gate's scratch trees are left on disk

`gate.base.fail_to_pass` builds `.worktrees/f2p-<cid8>/` and removes it afterwards; 57 such directories are still there, with node_modules. The
merge gate's merged tree (`gate.landing`, `_<cid7>`) uses the same remover. Find why the removal leaves them (an unregistered tree `tree-rm` should
take as root; a tree re-created by a later pass) and make it leave nothing.
