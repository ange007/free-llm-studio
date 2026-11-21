---
id: rig-core-2026-11-21-rigcore-has-no-module-level-import-cycles
project: free-llm-studio
source: measurement
severity: minor
depends_on: rig-core-2026-11-21-panel-eight-ring-part-2-roomstops-roomsweeps-roomguard-worktrees
evidence:
  - "The ratchet allow-list of import cycles (a JSON file the first stage of this refactor creates under tests/) lists the cycles still allowed; the cycle tasks of this refactor each remove one."
acceptance: tests/test_rigcore_import_cycles_2026_11_21.py passes with an empty allow-list and fails when a test fixture module pair is made to import each other.
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 2
files: devtools-stacks/rig-core/rigcore
---

# rigcore has no module-level import cycle: the ratchet's list is empty (closing stage)

## Why

After the cycle tasks the JSON list must be empty; this stage proves it and turns the ratchet strict.

## What changes

1. Run the walk of tests/test_rigcore_import_cycles_2026_11_21.py: if a cycle is left, cut it as the other cycle tasks did (a leaf module both import).
2. Make tests/rigcore-import-cycles-ratchet.json `[]` and change the test so any cycle fails with the member list in the message (no allow-list branch left).

## How to verify

Run tests/test_rigcore_import_cycles_2026_11_21.py.

## Out of scope

Function-level imports.

