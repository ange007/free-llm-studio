---
id: rig-dispatch-2026-11-09-an-empty-top-rung-on-a-green-committed-branch-parks-as-merge-ready
project: free-llm-studio
status: proposed
severity: major
source: measurement
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/common/cause.py, devtools-stacks/rig-core/rigcore/audit/judge.py, devtools-stacks/rig-core/rigcore/dispatcher/taskstate.py, tests/test_an_empty_top_rung_on_a_green_branch_is_merge_ready_2026_11_09.py
check: rig/slot-test <slot> tests/test_an_empty_top_rung_on_a_green_branch_is_merge_ready_2026_11_09.py
evidence:
  - "2026-11-09 (/api/dash/parks, the given-up cards): 6 of 18 were kind `empty` although the branch held commits and its own check ran green: efi-dx-no-served-playground room 6d6ed893 (3/3 spec runs green), vbb readme-registry room b06a7cd8 (3/3), pie-js text-on-phone room b1402884 (4 tests green), pie-js-67 room 6088833b (lint exit 0)."
  - "devtools-stacks/rig-core/rigcore/common/cause.py:120 classifies a room as `empty` when it made no commit of its own since its start head and the look found the tree clean: commits the branch inherited from an earlier room do not count, so a room that continued a good branch and changed nothing is `empty`."
  - "devtools-stacks/rig-core/rigcore/common/cause.py:205 decide_end, kind EMPTY: on the top rung (or after EMPTIES_PER_SIG empties) the answer is OWNER with park kind `empty`; the gate argument is never read in this branch."
  - "devtools-stacks/rig-core/rigcore/audit/judge.py:169 calls decide_end with the constant NO_GATE for an empty room, so the green gate on the branch is not even passed in; devtools-stacks/rig-core/rigcore/dispatcher/taskstate.py:144 does pass gate_of(room)."
acceptance: "tests/test_an_empty_top_rung_on_a_green_branch_is_merge_ready_2026_11_09.py (new) fails before the change and passes after it: decide_end for kind empty on the top rung with gate ok answers NONE (the work waits for the owner's merge, as for a committed room) and no `empty` park is written, while the same call with gate red, or with no commit over the base, still answers OWNER with park kind empty; tests/test_cause_classify_end.py and tests/test_empty_retry_by_cause.py stay green."
---

# An empty top rung on a green, committed branch parks as merge-ready, not as empty

A room that ends on the top rung without a commit of its own is parked as `empty` for the owner even when the branch it worked on already holds
commits and its check is green (evidence 1): the owner gets an "empty" card for work that only needs a merge decision.

## What changes

1. `tests/test_an_empty_top_rung_on_a_green_branch_is_merge_ready_2026_11_09.py` (new, same style as `tests/test_empty_retry_by_cause.py`): the cases in the acceptance.
2. `devtools-stacks/rig-core/rigcore/common/cause.py`, `decide_end`, branch `kind == EMPTY`: when `gate == OK` and the ledger says the branch holds commits over the
   base (add a ledger key, e.g. `branch_ahead`, read from facts the callers already have: `tip_ahead` in `classify_end`), answer `_step(NONE, "the work waits for
   the owner's merge")` exactly as the COMMITTED branch does, before the top-rung/empties rule. Any other gate keeps the present answer.
3. `devtools-stacks/rig-core/rigcore/audit/judge.py` (line 169): pass `gate_of(goal_row(cid), head)` instead of the constant NO_GATE, and the new ledger key
   from `ledger_of` (line 99-104). `devtools-stacks/rig-core/rigcore/dispatcher/taskstate.py` (line 140-146): the same ledger key.
4. The card text for the case says merge-ready (one line in the panel's catalogue where the `empty` park line is, if that is where the owner reads it).

## How to verify

`rig/slot-test <slot> tests/test_an_empty_top_rung_on_a_green_branch_is_merge_ready_2026_11_09.py`, then the two existing cause tests named in the acceptance.

## Out of scope

The classification of `empty` itself (`classify_end`), the ladder's rung rules, the red-gate and review paths, the park store.
