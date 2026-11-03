---
id: rig-sandbox-2026-10-31-a-room-tree-resolves-workspace-packages-to-the-canonical-tree
project: free-llm-studio
status: proposed
priority: P1
evidence:
  - "In the pie-js room 91e32427's worktree, node_modules is a link up to the canonical pie-js tree's node_modules; @pie-js/core resolves to the canonical core package, whose build output's type file plugin.d.ts (built 2026-10-14) has no 'locales'; the room's own build output (2026-10-29) has it"
  - "validate on 91e32427: TS2353 'locales' does not exist in type 'PiePlugin' on both plugin index.ts files -> validate_ok false"
acceptance: "tests/test_room_tree_workspace_links_2026_10_31.py reproduces the TS2353 case (a room tree whose workspace package link resolves to the canonical tree) and shows a monorepo room tree's workspace links point at the room's own packages (a per-tree node_modules/@scope overlay, or validate resolving through tsconfig paths to src) and that the canonical build output is rebuilt after each merge into a library package; it fails before and passes after, and the rest of that test file stays green."
check: "tests/test_room_tree_workspace_links_2026_10_31.py"
files: tests/test_room_tree_workspace_links_2026_10_31.py
---

# A room's tree resolves workspace packages to its own sources, not the canonical tree
