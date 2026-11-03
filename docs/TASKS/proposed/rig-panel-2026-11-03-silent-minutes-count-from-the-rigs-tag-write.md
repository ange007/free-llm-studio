---
id: rig-panel-2026-11-03-silent-minutes-count-from-the-rigs-tag-write
project: free-llm-studio
status: proposed
priority: P3
severity: moderate
source: measurement
estimate_h: 2
files: devtools-stacks/rig-core/rigcore/panel/dash_rooms.py, devtools-stacks/rig-core/rigcore/state/model.py, tests/test_silent_minutes_are_the_rooms_own_2026_11_03.py
check: rig/slot-test <slot> tests/test_silent_minutes_are_the_rooms_own_2026_11_03.py
evidence:
  - "2026-11-03 01:2xZ: /api/now listed rooms 9098818e and 7db54611 as `waiting` / `resuming` with silent_min 51.6 and 116.6; the operator read them as dead rooms holding lanes and opened an investigation. Their event logs on CT 109 show steps until 01:24 (9098818e, 1623 events) and 01:17 (7db54611). The two silent_min values match 00:38:07 and 23:33:07, the moments the rig wrote tags to those rooms (the goal record's `updated`), not the rooms' last agent step."
acceptance: "tests/test_silent_minutes_are_the_rooms_own_2026_11_03.py: a room's silent_min on /api/now and /api/dash/rooms is measured from its own last agent event (or the canvas's last-activity time), never from a rig-side record or tag write; a room that steps every minute while the rig has not written its record for an hour reads silent_min under 2; fails before the change and passes after it."
---

# Silent minutes count from the rig's own tag write

The "silent" figure on the Now page made two working rooms look dead for an hour (evidence 1): it follows the time the rig last wrote the
room's record, not the room's last step. Read it from the room's own events.

## Out of scope

The stall guard (`supervise/stall.py`), which already reads the events and was right.
