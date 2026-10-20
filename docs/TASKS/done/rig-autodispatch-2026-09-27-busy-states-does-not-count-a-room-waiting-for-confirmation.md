---
id: rig-autodispatch-2026-09-27-busy-states-does-not-count-a-room-waiting-for-confirmation
project: free-llm
source: measurement
severity: moderate
depends_on: []
evidence:
  - "measured on origin/main, devtools-stacks/host-scripts/rig-autodispatch:176 -
    `BUSY_STATES = (\"running\", \"idle\", \"paused\", \"stuck\")`. A room whose canvas
    `execution_status` is `waiting_for_confirmation` is not in this tuple."
  - "used at :1095 to decide the project lock: `if status in BUSY_STATES and project: ... held`.
    A room paused on a security-analyzer confirmation therefore does not hold its project, and
    rig-autodispatch (or a person clicking dispatch) can start a second room on the same project
    while the first is mid-decision - the exact race BUSY_STATES exists to prevent for `running`."
  - "the twin constant in devtools-stacks/host-scripts/review-server (this task's own change,
    rig-bridge-2026-09-27-a-room-waiting-for-confirmation-is-telegram-only) had the identical gap
    and was fixed there: `ACTIVE_ROOM` (review-server:610) now reads `(\"running\", \"idle\",
    \"paused\", \"stuck\", \"waiting_for_confirmation\")`, and `dispatch_task()`'s own inline
    project-busy check (review-server:4921, previously a second hand-written copy of the same four
    states) now reads `if state in ACTIVE_ROOM` instead of repeating the tuple - so the two
    call sites in review-server agree with each other and with the panel's own room-lane/verdict
    classification of the same state."
  - "rig-autodispatch was explicitly out of scope for that change (owned by another agent per the
    task's own instruction: \"Do NOT edit /usr/local/bin/rig-autodispatch\"), so its BUSY_STATES
    was left exactly as measured, not touched."
acceptance: "BUSY_STATES in rig-autodispatch includes \"waiting_for_confirmation\" (or reads from a
  shared constant with the same list review-server's ACTIVE_ROOM now uses), and a room paused on a
  confirmation is confirmed - by a live case, not a read of the code - to hold its project lock the
  same way a running one does: rig-autodispatch (or the panel's own dispatch_task) refuses a second
  room on that project while the first is `waiting_for_confirmation`."
generated_by: measurement
proposed_on: 2026-09-27
status: done
outcome: "fixed by e270a55 (archive: «fix: rig-autodispatch's daily cap and dispatch gap throttled real…»): BUSY_STATES in rig-autodispatch includes waiting_for_confirmation (holds the project lock, not a lane); live md5 305363fe = origin/main."
---

# `BUSY_STATES` does not count a room waiting for confirmation

## What was measured

`rig-autodispatch`'s project lock reads:

```python
BUSY_STATES = ("running", "idle", "paused", "stuck")
...
if status in BUSY_STATES and project:
    # held
```

A room can now sit in `execution_status: waiting_for_confirmation` for as long as an operator takes to
answer it - potentially hours, across a quiet-hours window - and for that whole span it does not read
as busy here. `rig-autodispatch`'s 20-minute pass, or a person clicking dispatch in the panel, can start
a second room on the same project while the first is one decision away from continuing. Two rooms
editing one project's tree at once is exactly the failure `BUSY_STATES` exists to prevent for the
`running` case; a paused-on-a-decision room is not meaningfully different from a running one for this
purpose - it has not finished, has not given up, and is not free to be duplicated onto.

## Why this file and not a fix

`rig-autodispatch` was explicitly off-limits for the change that found this (another agent owns it).
The same gap existed in `review-server`'s own `ACTIVE_ROOM` constant and its `dispatch_task()`'s
project-busy check, and was fixed there in the same change (both now agree with the panel's own
`waiting_for_confirmation` handling). `rig-autodispatch`'s copy is untouched.

## What the fix likely is

Add `"waiting_for_confirmation"` to `BUSY_STATES` (devtools-stacks/host-scripts/rig-autodispatch:176).
Whoever picks this up should also weigh whether `rig-autodispatch` and `review-server` should read one
shared constant instead of keeping two hand-written tuples that have already drifted out of sync once
(this file's own evidence) - that is a design call for whoever owns `rig-autodispatch`, not assumed
here.
