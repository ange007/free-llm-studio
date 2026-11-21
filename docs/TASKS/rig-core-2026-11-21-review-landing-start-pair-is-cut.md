---
id: rig-core-2026-11-21-review-landing-start-pair-is-cut
project: free-llm-studio
source: measurement
severity: minor
depends_on: rig-core-2026-11-21-merge-finish-policy-conflicts-triangle-is-cut
evidence:
  - "Module-level import edges inside the cycle (rigcore, origin/future, 2026-11-21): review/landing.py:34 -> review.start; review/start.py:37 -> review.landing (it calls land_review_round at start.py:301)."
acceptance: "tests/test_rigcore_import_cycles_2026_11_21.py passes with this cycle's entry deleted from tests/rigcore-import-cycles-ratchet.json (and fails with it kept), and the tests that import the changed modules stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/review/landing.py, devtools-stacks/rig-core/rigcore/review/start.py
new_files: devtools-stacks/rig-core/rigcore/review/roundcore.py
---

# review.landing and review.start no longer import each other

## Why

The modules review.landing, review.start import each other at module level (edges below, measured 2026-11-21). Such a ring works only through import order.

## What changes

1. Read the edges below. For the back edge, open the importing module and list every name it uses from the other module (`grep -n '<alias>\.' <file>`). Write the list into your notes.
2. Create devtools-stacks/rig-core/rigcore/review/roundcore.py: the shared leaf. Move into it exactly those definitions (functions, constants, small classes), unchanged, and give the leaf NO import of any module of the cycle.
3. In both modules replace the use by the leaf's name (`import rigcore.<pkg>.<leaf> as _<leaf>`); keep the old name re-exported in the module that owned it if another module of rigcore imports it from there (grep the whole of devtools-stacks and tests/ for the moved names before deleting any).
4. Delete this cycle's entry from tests/rigcore-import-cycles-ratchet.json. Do not touch `land_review_round`: another refactor splits it.

## How to verify

Run tests/test_rigcore_import_cycles_2026_11_21.py (it fails until the entry is deleted and the cycle really is gone), then every tests/ file that imports one of the changed modules (grep -l 'rigcore.review' tests/).

## Out of scope

Behaviour changes, renames of public names, other cycles, formatting.

