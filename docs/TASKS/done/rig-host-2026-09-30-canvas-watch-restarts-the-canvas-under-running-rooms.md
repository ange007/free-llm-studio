---
id: rig-host-2026-09-30-canvas-watch-restarts-the-canvas-under-running-rooms
project: free-llm
source: measurement
severity: important
evidence:
  - "109 journal 2026-09-29 16:28:42-16:29:22: canvas-watch printed 'список: 0.00 с' (the API answered) and
    'перезапускаю: 123 хвилин тиші - це зависання, а не простій (працює 12.0 г)', then `docker restart
    agent-canvas`. The unit description ('restarts when the list stalls') is stale: the trigger is the
    HANG_MINUTES=120 branch, which reads the on-disk event store only and never asks whether a room runs."
  - "That restart paused every running room (room 5ef39913 was mid-task); resume_canvas_restart_paused_
    rooms (f5f2e17 (archive: «feat: a canvas restart no longer leaves every running room paused for…»)) only runs on the next canvas-lane-follow timer tick."
acceptance: "canvas-watch never restarts the canvas while a room is running unless the API is proven down
  (3 consecutive failed checks across runs over >= 10 min); a restart logs the running rooms and starts
  canvas-lane-follow.service (whose resume pass resumes paused rooms) afterwards; proven with stubs
  (tests/test_canvas_watch_never_restarts_under_running_rooms.py, failing on the pre-fix script) and one
  live run on 109."
generated_by: measurement
proposed_on: 2026-09-30
---

# canvas-watch restarts the canvas under running rooms

A quiet event store is not an outage: a room waiting on a rate-limited model is silent for an hour and
still running. Only an API that does not answer, repeatedly, justifies pausing every room.

## Outcome (rig, 2026-09-30) - VERIFIED

Cause: the 16:28 restart was the `HANG_MINUTES=120` branch of `canvas-watch`, which reads only the
on-disk event store; it never asked whether a room runs (the service description about a "stalled
list" is stale - that trigger was removed earlier). Fix in `devtools-stacks/host-scripts/canvas-watch`
(`decide`, `record_health`, `running_rooms`, `main`): with a healthy API it never restarts while any
room is `running` or the running set is unknown; it restarts only with no room running (old hang/uptime
rules) or when the API is proven down - 3 consecutive failed checks across runs (state file
`/var/lib/canvas-watch/state.json`) spanning >= 10 min (`CANVAS_API_DOWN_CHECKS`/`_MINUTES`). A restart
logs the running rooms and then `systemctl start --no-block canvas-lane-follow.service`, whose
`resume_canvas_restart_paused_rooms` (f5f2e17 (archive: «feat: a canvas restart no longer leaves every running room paused for…»)) resumes what the restart paused.
Tests: `tests/test_canvas_watch_never_restarts_under_running_rooms.py` (8, stubs; the pre-fix script from
a459fb0 (archive: «fix: sk-worktree gc --dry-run is read-only, installed on 105») run with the incident's numbers does `docker restart`). Tier 1 green on 109 slot hostfix.
Live (109): installed by `rig/.canvas-watch-never-restarts-under-running-rooms.py` (2 anchored hunks,
`.bak-canvas-watch-never-restarts-under-running-rooms`), md5 live == repo `c935e3a93ce7532ea05285da702d2b24`
(a first install with looser hunks left dead code; it was rolled back to the backup, md5 fc485096, before
this one). Live module: `decide(12h, 123 min silent, API ok, room 5ef39913 running)` -> wait; API down
3 checks/30 min -> restart; a real `canvas-watch.service` run -> "кімнат у роботі: 0 ... не роблю нічого".
Not exercised live: an actual restart followed by the resume pass (would pause real rooms; covered by stub).
