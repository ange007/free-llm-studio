---
id: rig-panel-2026-09-29-a-room-list-cannot-tell-working-from-stuck-or-given-up
project: free-llm
source: measurement
severity: important
evidence:
  - "Owner, 2026-09-29: 'are the agents really working?' Three rooms (8f4423be, f54fe6b0, 6bd9c23a) had given up within minutes ('No changes... we likely cannot run tests', 'significant change', blocked). The panel listed them as finished and even 'merged', because an empty branch equals its base."
  - "Room rows show status and calls, but not the last activity age, the lane/model now, tokens against budget, or a gave-up flag."
acceptance: "the /dash rooms list shows per room: task, lane and model now, calls, tokens and budget, last event age (the canvas event timestamp), and flags for stuck (no event for N minutes while running), gave-up (finished, 0 commits, outcome blocked/partial/'no changes') and errored-infra; an empty branch is never labelled merged; rows link to the task page; proven by tier-3 tests and by the three rooms above showing gave-up."
generated_by: measurement
proposed_on: 2026-09-29
---

# A room list cannot tell working from stuck or given up

Part of docs/research/2026-09-29-panel-information-architecture.md.

The gave-up detection itself is shared with the bridge's 'continue on a stronger lane' rule (rig-bridge-2026-09-29-a-fix-that-failed-once-goes-to-a-smarter-model). Read it from the goal record; do not duplicate it.

## Closed 2026-10-11

Built by c6862b80 (archive) ('a room list that says what each room is and what became of it'), 89b109d3 (archive: «panel: fix the live review 2 must-fix list (question text, busy rule…»), 7bf9e2ae (archive: «panel: the Now page, the shared state vocabulary and /api/now (slices…») and f9f75c57 (archive: «fix: a stalled room is busy in a tool, not silent; one the guard gave…»): rigcore/panel/states.py gives every room one state (working / stuck / gave-up on MaxIterationsReached or held_gave_up / paused / errored), the rooms rows link to the task page; tests/test_panel_states.py, tests/test_panel_empty_rooms.py, tests/tier3/test_panel_rendering.py.
