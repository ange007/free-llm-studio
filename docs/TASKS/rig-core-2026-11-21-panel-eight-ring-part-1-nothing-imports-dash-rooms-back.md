---
id: rig-core-2026-11-21-panel-eight-ring-part-1-nothing-imports-dash-rooms-back
project: free-llm-studio
source: measurement
severity: minor
depends_on: rig-core-2026-11-21-panel-dispatching-pageactions-pair-is-cut
evidence:
  - "Module-level import edges inside the cycle (rigcore, origin/future, 2026-11-21): panel/dash_rooms.py:14,16,18,20 -> worktrees, dash_tables, roomstops, roomadmission; panel/roomstops.py:20 -> dash_rooms; panel/taskrows.py:21 -> dash_rooms; panel/worktrees.py:25 -> dash_rooms; panel/dash_tables.py:27,30 -> roomadmission, taskrows; panel/roomadmission.py:26,29 -> roomstops, taskrows; panel/roomguard.py:20,22,23 -> worktrees, roomstops, roomadmission; panel/roomstops.py:21 -> roomsweeps; panel/roomsweeps.py:18 -> roomstops; panel/worktrees.py:26-27 -> roomguard, roomstops."
acceptance: "tests/test_rigcore_import_cycles_2026_11_21.py passes with this cycle's entry deleted from tests/rigcore-import-cycles-ratchet.json (and fails with it kept), and the tests that import the changed modules stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 4
files: devtools-stacks/rig-core/rigcore/panel/roomstops.py, devtools-stacks/rig-core/rigcore/panel/taskrows.py, devtools-stacks/rig-core/rigcore/panel/worktrees.py
new_files: devtools-stacks/rig-core/rigcore/panel/dashrooms_leaf.py
---

# Eight-module panel ring, part 1: roomstops, taskrows and worktrees stop importing dash_rooms

## Why

The modules panel.dash_rooms, dash_tables, roomadmission, roomguard, roomstops, roomsweeps, taskrows, worktrees import each other at module level (edges below, measured 2026-11-21). Such a ring works only through import order.

## What changes

1. Read the edges below. For the back edge, open the importing module and list every name it uses from the other module (`grep -n '<alias>\.' <file>`). Write the list into your notes.
2. Create devtools-stacks/rig-core/rigcore/panel/dashrooms_leaf.py: the shared leaf. Move into it exactly those definitions (functions, constants, small classes), unchanged, and give the leaf NO import of any module of the cycle.
3. In both modules replace the use by the leaf's name (`import rigcore.<pkg>.<leaf> as _<leaf>`); keep the old name re-exported in the module that owned it if another module of rigcore imports it from there (grep the whole of devtools-stacks and tests/ for the moved names before deleting any).
4. Delete this cycle's entry from tests/rigcore-import-cycles-ratchet.json. This task does NOT delete the ring's entry from the JSON: it rewrites the entry to the members still in a cycle after the cut (the next task removes the rest). The three back edges into dash_rooms (roomstops:20, taskrows:21, worktrees:25) are the target; the leaf takes what those three use from dash_rooms.

## How to verify

Run tests/test_rigcore_import_cycles_2026_11_21.py (it fails until the entry is deleted and the cycle really is gone), then every tests/ file that imports one of the changed modules (grep -l 'rigcore.panel.dash_rooms\|rigcore.panel.roomstops\|rigcore.panel.taskrows\|rigcore.panel.worktrees' tests/).

## Out of scope

Behaviour changes, renames of public names, other cycles, formatting.

