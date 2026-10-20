---
id: rig-panel-2026-10-18-a-park-outlives-its-task
project: free-llm
source: operator-audit
severity: minor
priority: P2
estimate_h: 1
depends_on: []
evidence:
  - "/api/dash/task-parks on CT 109, 2026-10-18 21:00: 6 parks with active: true. Only pie-js-32-...-s2 has an open task file. foundation-test-14-...-s1,
    foundation-i18n-15, pie-js-24-s15 and vicus-e2e-60-...-s1 are in their projects' docs/TASKS/done/; big-1 has no task file anywhere. Parked
    10-07 to 10-18."
  - "The inbox (/api/inbox) builds its cards from open task files, so it correctly shows none of the five; the MCP parks() read and the task-parks
    endpoint still report them as active, so an agent or the operator counting parks sees 6 where the owner sees 1."
acceptance: "(1) A park whose task file is in done/ or gone is closed (active false, with why: 'task done' / 'task gone') by the existing stale sweep
  (rig-stale-holds) or at read time, not by hand. (2) task-parks and MCP parks() report only parks of open tasks by default; the closed ones are
  available with a flag. (3) A test with a park on a done task and one on a missing task."
generated_by: operator-audit
proposed_on: 2026-10-18
triage: "Fixed on branch fix/park-outlives-task, not installed (2026-10-18). rigcore.common.parkclose: task_state from the files (open/proposed = open, done/, none = gone, unreadable = unknown); rig-stale-holds --lift closes parks (closed_at, closed_why 'task done' / 'task gone'; a missing file on a second pass 30 min later); parked.read_parks drops closed parks; /api/dash/task-parks and MCP parks() hide them unless include_closed. Dry run on 109: 4 of the 5 close at once, big-1 on the pass after next. Same branch: rig-stale-holds no longer dies on 104 (no rigcore there; failing since the places/records import). Tests: tests/test_park_outlives_task_2026_10_18.py. Move to done/ after install."
---

# A park outlives its task

When a parked task is finished another way (merged by an heir, closed by the owner, or moved to done/), its park stays active forever. The inbox
hides it because it reads open task files, but the parks list and the MCP read still count it.
