---
id: rig-dispatch-2026-11-01-a-stale-split-person-park-stops-every-new-room
project: free-llm-studio
status: proposed
priority: P1
severity: major
source: measurement
estimate_h: 3
files: tests/test_stale_park_does_not_stop_a_new_room_2026_11_01.py
evidence:
  - "docs/research/2026-11-01-calls-per-merge.md section 6: task pie-js-custom-field-renderer-in-plugin-api-s1-custom-type-renders-in-panel had a split_person park (task-parks.json, 2026-10-28 04:50, 'one stage is not a split'); on 10-31 the task file was edited, the dispatcher honoured the new task_sig and dispatched rooms 8a6fd80a, 085b7711, e1a809af, 53139aa3 (21:16-22:04); each worked ~10 min and was stopped with operator_stopped 'parked split_person' and park_paused.at = the old park; the loop ended only at attempts_day"
  - "the task has 15 rooms and 681 calls with no merge"
acceptance: "tests/test_stale_park_does_not_stop_a_new_room_2026_11_01.py: a park recorded for an older task_sig neither keeps the task from dispatch nor stops a room opened for the new task_sig, while a park for the current task_sig still does both; it fails before the change and passes after it, and the existing park tests stay green."
---

# A stale split_person park stops every new room of the edited task

The dispatcher and the room-stop path read the same park differently: the dispatcher sees the task file changed and dispatches,
the stop path still applies the old park and stops the room 10 minutes in, and the next pass dispatches again (evidence 1).

## What changes

1. Find every reader of `task-parks.json` / park records (dispatcher eligibility, the stop path that writes
   `operator_stopped: parked <kind>`, the panel's parked view) and list them with file:line.
2. Make them use one check "is this park for the task's current signature" (the dispatcher's), so a park for an older signature is
   inert everywhere (or is cleared when the file changes).
3. The test drives both paths with an old-signature park and a current one.

## How to verify

`rig/slot-test <slot> tests/test_stale_park_does_not_stop_a_new_room_2026_11_01.py` plus the park tests (`grep -l task-parks tests/`).

## Out of scope

The scout/split logic that wrote the park; attempts_day limits.
