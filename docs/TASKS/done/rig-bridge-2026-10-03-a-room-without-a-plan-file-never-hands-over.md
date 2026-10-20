---
id: rig-bridge-2026-10-03-a-room-without-a-plan-file-never-hands-over
project: free-llm
source: independent-review
severity: moderate
depends_on: []
evidence:
  - "maybe_auto_handover (rigcore/handover.py:405) computes left = open_plan_items(projects,
    plan_names(objective)) and returns None when `not left and row.get('test_green') is not False`
    (handover.py:461). open_plan_items returns None when the objective names no *PLAN*.md
    (rigcore/records.py:656-668). So a room with no plan file and an unmeasured or green run is never
    handed over at the context ceiling, however large its history is."
  - "context-exhausted is the top failure class: 21 of 71 failed rooms since 09-16 in
    room-failures.jsonl. 1 room in the goal records has handed_over set. Events per room: median 458,
    p90 1,566, max 3,403, against HANDOVER_EVENTS=1200 (config.py:357)."
acceptance: "maybe_auto_handover treats 'no plan file' (None) as unknown, not as finished: a room past
  HANDOVER_EVENTS with a dirty tree or a non-empty branch is handed over whether or not a plan file
  exists. Proven by a unit test with a plan-less fixture past the ceiling (handed over) and one with
  an empty branch and a clean tree (not handed over), and by the next live plan-less room past 1,200
  events whose goal record shows handed_over."
generated_by: independent-review
proposed_on: 2026-10-03
---

# A room without a plan file never hands over

## Why

The handover path is the rig's answer to context exhaustion. But it only fires for rooms whose objective names a `PLAN*.md`. "No plan file" and "every item closed" both come back as a falsy `left`, and the code reads both as "the work is finished". Most rooms dispatched from the panel do not name a plan file in their objective.

## What changes

At `handover.py:461`, distinguish `left is None` (unknown) from `left == 0` (closed). On unknown, fall through to the existing dirty-tree and branch checks. One finished slice, with unit tests. No other behaviour changes.

## Out of scope

- Done detection in goal-watch, which has the same None-as-closed reading at `goal-watch.py:394`. That is replaced by the executable check in `rig-bridge-2026-10-03-a-stage-is-done-when-its-check-passes`.


## Outcome

Proven cause: `maybe_auto_handover` read `open_plan_items(...) is None` ("no plan file named") as "every item is
closed" (`not left`) and returned before looking at the tree or the branch. On the pre-fix code a plan-less room
past 1200 events with a dirty tree is not handed over (the test returns None).

Fix (`rigcore/handover.py`): `left is None` is unknown. A counted 0 with a non-red run still means finished. For
unknown, the room is handed over when its tree is dirty or its branch carries commits (`branch_is_empty is False`);
the "wait for a boundary" rule is skipped for it (a plan-less room has no plan item whose closing marks one, and
nobody can commit before the end); an empty branch with a clean tree is not handed over.

Tests: `tests/test_a_room_without_a_plan_file_hands_over.py` (4 tests: dirty tree handed over, commits on a clean
tree handed over, empty branch + clean tree not, a counted closed plan still not). The first two fail on the old code.

Not yet proven: the live part of the acceptance, "the next live plan-less room past 1,200 events shows
`handed_over` in its goal record", needs the install.
