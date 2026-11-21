---
id: rig-core-2026-11-21-telegram-commands-ring-is-cut
project: free-llm-studio
source: measurement
severity: minor
depends_on: rig-core-2026-11-21-telegram-transport-star-is-cut
evidence:
  - "Module-level import edges inside the cycle (rigcore, origin/future, 2026-11-21): telegram/commands.py:33-35 -> commands_room, commands_settings, commands_view; telegram/commands_room.py:39 -> commands; telegram/commands_settings.py:21 -> commands; telegram/commands_view.py:17 -> commands_settings."
acceptance: "tests/test_rigcore_import_cycles_2026_11_21.py passes with this cycle's entry deleted from tests/rigcore-import-cycles-ratchet.json (and fails with it kept), and the tests that import the changed modules stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/telegram/commands.py, devtools-stacks/rig-core/rigcore/telegram/commands_room.py, devtools-stacks/rig-core/rigcore/telegram/commands_settings.py
new_files: devtools-stacks/rig-core/rigcore/telegram/commands_common.py
---

# telegram.commands_room and commands_settings no longer import telegram.commands

## Why

The modules telegram.commands, commands_room, commands_settings, commands_view import each other at module level (edges below, measured 2026-11-21). Such a ring works only through import order.

## What changes

1. Read the edges below. For the back edge, open the importing module and list every name it uses from the other module (`grep -n '<alias>\.' <file>`). Write the list into your notes.
2. Create devtools-stacks/rig-core/rigcore/telegram/commands_common.py: the shared leaf. Move into it exactly those definitions (functions, constants, small classes), unchanged, and give the leaf NO import of any module of the cycle.
3. In both modules replace the use by the leaf's name (`import rigcore.<pkg>.<leaf> as _<leaf>`); keep the old name re-exported in the module that owned it if another module of rigcore imports it from there (grep the whole of devtools-stacks and tests/ for the moved names before deleting any).
4. Delete this cycle's entry from tests/rigcore-import-cycles-ratchet.json. 

## How to verify

Run tests/test_rigcore_import_cycles_2026_11_21.py (it fails until the entry is deleted and the cycle really is gone), then every tests/ file that imports one of the changed modules (grep -l 'telegram.commands' tests/).

## Out of scope

Behaviour changes, renames of public names, other cycles, formatting.

