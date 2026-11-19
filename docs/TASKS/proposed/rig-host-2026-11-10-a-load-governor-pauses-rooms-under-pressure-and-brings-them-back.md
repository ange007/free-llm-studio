---
id: rig-host-2026-11-10-a-load-governor-pauses-rooms-under-pressure-and-brings-them-back
project: free-llm-studio
source: measurement
severity: major
priority: P1
estimate_h: 6
files: devtools-stacks/host-scripts/rig-load-governor, devtools-stacks/rig-core/rigcore/common/holds.py, devtools-stacks/rig-core/rigcore/dispatcher/knobs.py, tests/test_load_governor_2026_11_10.py
check: python3 -m pytest tests/test_load_governor_2026_11_10.py
evidence:
  - "CT 109 (8 cores), 2026-11-09 22:28 UTC: load average 20.75 / 18.70 / 18.55; panel calls (`/api/now`, `/api/dash/rooms`, `/api/tasks`) timed out at 90 s; rig-ship's post-check failed twice on a panel that did not answer (HTTP 000 at load 25)."
  - "2026-11-10: after the panel's git fix (rig 3010a0d1) load stayed 14-24, now from test runs (rig-test-venv pytest workers at 70-80 % CPU each) and the rooms' own shell git calls."
  - "Nothing lowers the work when a host is overloaded: the dispatcher opens rooms up to a fixed `max_active` (4) and two per project (devtools-stacks/rig-core/rigcore/dispatcher/knobs.py), rooms keep stepping, test seats are a fixed count; the only pressure readers act elsewhere: `rig-update` refuses to start above memory pressure full avg10 > 5 (devtools-stacks/host-scripts/rig-update:2258, :3476) and `rig-vhost-nfs-guard` only reports (devtools-stacks/host-scripts/rig-vhost-nfs-guard)."
  - "The rig already has the two levers this needs: a dispatch switch the outage automation turns off and back on (docs/OPERATOR.md:1539, `server-outage-levers dispatch off`) and room holds with `pause_rooms` (devtools-stacks/rig-core/rigcore/common/holds.py)."
acceptance: "tests/test_load_governor_2026_11_10.py fails before the change and passes after it: from recorded pressure readings the governor (1) stops new rooms when a host's CPU or IO pressure (PSI some avg60) stays over the high mark for 2 readings, (2) then pauses the lowest-priority running room per further high reading, never more than all but one, between its steps, (3) resumes paused rooms one per reading and re-opens dispatch only after pressure stays under the low mark for 3 readings, (4) never resumes a room it did not pause and never touches an owner's hold; the rest of the holds tests stay green."
generated_by: agent
proposed_on: 2026-11-10
---

# A load governor pauses rooms under pressure and brings them back

## Why
When CT 109 or VM 105 is overloaded (evidence 1, 2) every room, test run and panel request gets slower at once, the panel stops answering
and ships fail their checks. Nothing in the rig lowers the work under pressure (evidence 3), although both levers exist (evidence 4).

## What changes
1. `devtools-stacks/host-scripts/rig-load-governor` (new, a timer on CT 109, every 60 s): reads PSI `cpu` and `io` `some avg60` of CT 109
   (its own `/proc/pressure`), of VM 105 and of serv1 (over the existing ssh routes the rig already uses; a read that fails counts as "no
   reading", never as pressure). High/low marks are settings in the settings registry (start: high 60 %, low 25 %), clocks in
   `rigcore/common/waits.py`.
2. Under high pressure, in this order, one step per reading: dispatch off (a governor hold with its own `who`, so an owner's switch is
   never undone); then pause the running room of the lowest task severity (latest started first among equals) through the same pause the
   panel uses, recorded as `paused_by: governor`.
3. Under low pressure for 3 readings: resume one governor-paused room per reading (oldest first), then lift the dispatch hold.
4. The panel's `now` page shows the governor's state in one line ("load: holding 2 rooms, dispatch off since 22:31").
5. `tests/test_load_governor_2026_11_10.py`: drive the decision function with recorded readings; assert the acceptance's four points.

## Out of scope
The test-seat count of `slotenv`/`sk-run` (a separate knob), the outage automation itself, killing processes.
