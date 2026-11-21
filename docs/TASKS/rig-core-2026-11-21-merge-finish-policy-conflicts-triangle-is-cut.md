---
id: rig-core-2026-11-21-merge-finish-policy-conflicts-triangle-is-cut
project: free-llm-studio
source: measurement
severity: minor
depends_on: rig-core-2026-11-21-telegram-commands-ring-is-cut
evidence:
  - "Module-level import edges inside the cycle (rigcore, origin/future, 2026-11-21): merge/finish.py:26 -> policy, :32 -> conflicts; merge/conflicts.py:22 -> finish, :23 -> policy; merge/policy.py:30 -> finish."
acceptance: "tests/test_rigcore_import_cycles_2026_11_21.py passes with this cycle's entry deleted from tests/rigcore-import-cycles-ratchet.json (and fails with it kept), and the tests that import the changed modules stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 4
files: devtools-stacks/rig-core/rigcore/merge/policy.py, devtools-stacks/rig-core/rigcore/merge/conflicts.py
new_files: devtools-stacks/rig-core/rigcore/merge/finishcore.py
---

# merge.finish is imported by policy and conflicts and imports both: a leaf takes what they use

## Why

The modules merge.conflicts, merge.finish, merge.policy import each other at module level (edges below, measured 2026-11-21). Such a ring works only through import order.

## What changes

1. Read the edges below. For the back edge, open the importing module and list every name it uses from the other module (`grep -n '<alias>\.' <file>`). Write the list into your notes.
2. Create devtools-stacks/rig-core/rigcore/merge/finishcore.py: the shared leaf. Move into it exactly those definitions (functions, constants, small classes), unchanged, and give the leaf NO import of any module of the cycle.
3. In both modules replace the use by the leaf's name (`import rigcore.<pkg>.<leaf> as _<leaf>`); keep the old name re-exported in the module that owned it if another module of rigcore imports it from there (grep the whole of devtools-stacks and tests/ for the moved names before deleting any).
4. Delete this cycle's entry from tests/rigcore-import-cycles-ratchet.json. Do not touch the body of `_git_finish_branch_locked`: another refactor splits it.

## How to verify

Run tests/test_rigcore_import_cycles_2026_11_21.py (it fails until the entry is deleted and the cycle really is gone), then every tests/ file that imports one of the changed modules (grep -l 'rigcore.merge' tests/ (finish.py is the largest, 1067 lines; policy 1242)).

## Out of scope

Behaviour changes, renames of public names, other cycles, formatting.

