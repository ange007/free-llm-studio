---
id: rig-sandbox-2026-10-31-a-room-tree-resolves-workspace-packages-to-the-canonical-tree
project: free-llm-studio
status: proposed
priority: P1
evidence:
  - "/workspace/.worktrees/91e32427-.../pie-js/node_modules -> ../../../components/pie-js/node_modules; @pie-js/core resolves to the canonical packages/core, whose dist/types/plugin.d.ts (2026-10-14) has no 'locales'; the room's own dist (2026-10-29) has it"
  - "validate on 91e32427: TS2353 'locales' does not exist in type 'PiePlugin' on both plugin index.ts files -> validate_ok false"
acceptance: "a monorepo room tree's workspace links point at the room's own packages (a per-tree node_modules/@scope overlay, or validate resolving through tsconfig paths to src); the canonical dist is rebuilt after each merge into a library package; a test reproduces the TS2353 case"
---

# A room's tree resolves workspace packages to its own sources, not the canonical tree
