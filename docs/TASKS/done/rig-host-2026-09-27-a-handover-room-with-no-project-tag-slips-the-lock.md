---
id: rig-host-2026-09-27-a-handover-room-with-no-project-tag-slips-the-lock
project: free-llm
source: measurement
severity: minor
evidence:
  - "rig-autodispatch's project lock (BUSY_STATES/TROUBLED_STATES check in run()) keys busy_projects and
    troubled_projects off `room.get('project')` from the panel's `/api/dash/rooms` rows; a row with an
    empty project string is never added to either map (`if status in BUSY_STATES and project:`), so it
    locks nothing."
  - "A separate, already-in-progress fix in bridge.py addresses a handover/continuation room losing its
    project tag (and lineage/key attribution) - see commit f7c8f46 (archive: «fix: a hand-over's continuation room lost its project, lineage and…»), 'fix: a hand-over's continuation
    room lost its project, lineage and key attribution', on origin/main at the time this was written."
  - "This was noted, not fixed, while patching rig-autodispatch for the 2026-09-27 breaker/cap/gap change
    (docs/TASKS or the accompanying commit): the scheduler's own guards - the project lock and the new
    failure breaker's per-room judging - both assume a room's project tag is present and correct. If a
    handover room is missing its tag, the project lock silently does not hold that project (a second
    machine dispatch could land on the same project while the handover room is still working), and the
    failure breaker's scheduler_failure_streak() falls back to `entry.get('project')` (this scheduler's
    own dispatched-state record) before the row's own project, which covers the case where the row itself
    lost the tag but not the reverse."
acceptance: "Once the bridge.py fix for the missing project tag lands and is verified live (a handover
  room's row carries a non-empty `project` on /api/dash/rooms), re-check that rig-autodispatch's project
  lock actually holds that project during a live handover - no code change expected here unless that
  check finds an unresolved gap."
generated_by: rig-autodispatch-2026-09-27-breaker-replaces-cap-and-gap
proposed_on: 2026-09-27
status: done
outcome: "fixed by f7c8f46 (archive: «fix: a hand-over's continuation room lost its project, lineage and…») (a handover heir inherits the project tag); measured 2026-09-27 02:06 UTC: rig-autodispatch logs projects locked: 61d5eee1 on components/pie-js - the heir itself holds the lock."
---

# A handover room with no project tag slips rig-autodispatch's project lock

While changing `rig-autodispatch` per the owner's 2026-09-27 decision (MAX_PER_DAY -> 200, MIN_GAP_MIN ->
0, the new failure breaker, BUSY_STATES gaining `waiting_for_confirmation`), a related bug was called out
as being fixed separately, by another agent, in `bridge.py`: a handover/continuation room can lose its
project tag (and lineage and key attribution). That commit (`f7c8f46` (archive: «fix: a hand-over's continuation room lost its project, lineage and…»)) was already on `origin/main` when
this task file's own patch was written, and `bridge.py` was deliberately left untouched here per
instruction.

This file exists only to record the one place the two changes touch: `rig-autodispatch`'s project lock
(`busy_projects`/`troubled_projects` in `run()`) and its new failure breaker both read `project` off the
panel's room rows, and a row with no project tag locks nothing and cannot be judged by project. Nothing in
this patch works around that - it reads the data the panel already gives it, same as before.

## What to do
Nothing yet. Once `bridge.py`'s fix for the missing tag is live, confirm with a real handover room that
`/api/dash/rooms` reports its project correctly and that the project lock holds during the handover. If it
still does not (e.g. a window between the old room ending and the tag being set on the new one), that is a
new, narrower finding for a separate task - this one is closed by confirming there is no gap, not by
writing more code speculatively now.

## Out of scope
Changing `bridge.py` itself - that is the other agent's change, already in flight.
