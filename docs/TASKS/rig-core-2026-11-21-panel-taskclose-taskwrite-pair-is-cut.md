---
id: rig-core-2026-11-21-panel-taskclose-taskwrite-pair-is-cut
project: free-llm-studio
source: measurement
severity: minor
depends_on: rig-core-2026-11-21-panel-rooms-stores-pair-is-cut
evidence:
  - "Module-level import edges inside the cycle (rigcore, origin/future, 2026-11-21): panel/taskclose.py:26 -> taskwrite; panel/taskwrite.py:23 -> taskclose."
acceptance: "tests/test_rigcore_import_cycles_2026_11_21.py passes with this cycle's entry deleted from tests/rigcore-import-cycles-ratchet.json (and fails with it kept), and the tests that import the changed modules stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/panel/taskclose.py, devtools-stacks/rig-core/rigcore/panel/taskwrite.py
new_files: devtools-stacks/rig-core/rigcore/panel/taskcommit.py
---

# panel.taskclose and panel.taskwrite no longer import each other

## Why

The modules panel.taskclose, panel.taskwrite import each other at module level (edges below, measured 2026-11-21). Such a ring works only through import order.

## What changes

1. Read the edges below. For the back edge, open the importing module and list every name it uses from the other module (`grep -n '<alias>\.' <file>`). Write the list into your notes.
2. Create devtools-stacks/rig-core/rigcore/panel/taskcommit.py: the shared leaf. Move into it exactly those definitions (functions, constants, small classes), unchanged, and give the leaf NO import of any module of the cycle.
3. In both modules replace the use by the leaf's name (`import rigcore.<pkg>.<leaf> as _<leaf>`); keep the old name re-exported in the module that owned it if another module of rigcore imports it from there (grep the whole of devtools-stacks and tests/ for the moved names before deleting any).
4. Delete this cycle's entry from tests/rigcore-import-cycles-ratchet.json. tests/test_task_close_moves_as_a_commit.py loads both.

## How to verify

Run tests/test_rigcore_import_cycles_2026_11_21.py (it fails until the entry is deleted and the cycle really is gone), then every tests/ file that imports one of the changed modules (grep -l 'taskclose\|taskwrite' tests/).

## Out of scope

Behaviour changes, renames of public names, other cycles, formatting.

