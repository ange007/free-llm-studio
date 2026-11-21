---
id: rig-tests-2026-11-21-three-tests-red-after-the-panel-route-move
project: free-llm-studio
source: measurement
severity: minor
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 1
files: tests/test_a_room_outlives_its_tree_2026_10_14.py, tests/test_waits_registry_2026_10_23.py, devtools-stacks/host-scripts/rig-opencode
evidence:
  - "rig/slot-test on a clean origin/future bc2e1120 (2026-11-21): tests/test_a_room_outlives_its_tree_2026_10_14.py::test_the_panel_release_and_leak_sweep_and_delete_stop_the_room_first and ::test_the_panel_run_continue_and_admit_endpoint_refuses_a_merged_room_and_a_gone_tree fail - a source-text check looks for 'refusal = admit_existing_room(cid, info, caller)' in review-server, which the POST route moves of 2026-11-21 (786c1528, 44a6905c, c29ca93b, 6e6b6a09, e8c8fc92) took into rigcore.panel.routes_*."
  - "Same run: tests/test_waits_registry_2026_10_23.py::test_a_new_time_constant_is_not_added_without_a_row_in_the_registry fails - host-scripts/rig-opencode: CONTEXT_MIN, OUTPUT_MIN, PROBE_SECONDS (from 3e0e2da4) are neither in common/waits.py / common/budgets.py nor on the test's allow-list."
acceptance: "Both test files pass on CT 109 (rig/slot-test <slot> tests/test_a_room_outlives_its_tree_2026_10_14.py tests/test_waits_registry_2026_10_23.py). The room-outlives-its-tree checks read the moved route functions (the behaviour they pin - stop the room first, refuse a merged room and a gone tree - is still asserted, not dropped); the rig-opencode constants get a row in waits.py/budgets.py or an allow-list entry with the inventory row and reason the test asks for."
---

# Three tests are red after the panel route move and the opencode routes

The panel's POST routes moved out of review-server on 2026-11-21 and two source-text checks still look for the old lines; `rig-opencode` added three
numeric constants the waits registry does not know. Both are red on a clean `future`, so every full run reports them.

## How to check it is done

`rig/slot-test <slot> tests/test_a_room_outlives_its_tree_2026_10_14.py tests/test_waits_registry_2026_10_23.py` passes.

## Boundaries

Do not weaken what the checks prove; follow the code to where it moved.
