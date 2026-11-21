---
id: rig-core-2026-11-21-gate-ring-base-check-hygiene-rounds-is-cut
project: free-llm-studio
source: measurement
severity: minor
depends_on: rig-core-2026-11-21-module-level-import-cycles-of-rigcore-only-fall
evidence:
  - "Module-level import edges inside the cycle (rigcore, origin/future, 2026-11-21): gate/base.py:24 -> gate.rounds; gate/rounds.py:32 -> gate.hygiene; gate/hygiene.py:23 -> gate.check; gate/check.py:36 -> gate.base."
acceptance: "tests/test_rigcore_import_cycles_2026_11_21.py passes with this cycle's entry deleted from tests/rigcore-import-cycles-ratchet.json (and fails with it kept), and the tests that import the changed modules stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/gate/base.py, devtools-stacks/rig-core/rigcore/gate/rounds.py
new_files: devtools-stacks/rig-core/rigcore/gate/leaf.py
---

# The gate ring base -> rounds -> hygiene -> check -> base is cut by a leaf

## Why

The modules gate.base, gate.check, gate.hygiene, gate.rounds import each other at module level (edges below, measured 2026-11-21). Such a ring works only through import order.

## What changes

1. Read the edges below. For the back edge, open the importing module and list every name it uses from the other module (`grep -n '<alias>\.' <file>`). Write the list into your notes.
2. Create devtools-stacks/rig-core/rigcore/gate/leaf.py: the shared leaf. Move into it exactly those definitions (functions, constants, small classes), unchanged, and give the leaf NO import of any module of the cycle.
3. In both modules replace the use by the leaf's name (`import rigcore.<pkg>.<leaf> as _<leaf>`); keep the old name re-exported in the module that owned it if another module of rigcore imports it from there (grep the whole of devtools-stacks and tests/ for the moved names before deleting any).
4. Delete this cycle's entry from tests/rigcore-import-cycles-ratchet.json. gate/base.py is 116 lines and is the natural leaf: what it takes from gate.rounds (line 24) is what moves out of base, into the new leaf or into rounds.

## How to verify

Run tests/test_rigcore_import_cycles_2026_11_21.py (it fails until the entry is deleted and the cycle really is gone), then every tests/ file that imports one of the changed modules (grep -l 'rigcore.gate' tests/).

## Out of scope

Behaviour changes, renames of public names, other cycles, formatting.

