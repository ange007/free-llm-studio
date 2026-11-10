---
id: rig-core-2026-11-10-the-owner-decides-what-each-room-status-means
project: free-llm-studio
status: done
resolved_on: 2026-11-10
outcome: "The owner decided on 2026-11-10 and places.py now holds it: paused is live on the state pages too (holds its place until stale); stuck releases its project place and the dispatcher hold (RELEASED_STATES); starting, waiting_for_confirmation and idle hold the place and are live everywhere, and none counts as working now (WORKING_STATES, BUSY_NOW = running; HANDS_ON keeps the regate, merge pass and action lockout waiting for a room that may be writing). test_the_owner_decisions_hold pins each status's sets."
source: review
severity: moderate
estimate_h: 2
files: devtools-stacks/rig-core/rigcore/common/places.py, docs/OPERATOR.md, tests/test_one_room_status_table_2026_11_10.py
evidence:
  - "devtools-stacks/rig-core/rigcore/common/places.py holds one table of room statuses (HOLD_STATES, SILENT_STATES, LANE_STATES, WORKING_STATES,
    BUSY_FOR_DISPATCH, ALIVE_ON_PANEL, LIVE_ON_PANEL, BUSY_NOW, FAILED_STATES, RESUMABLE_STATES); its module docstring and docs/OPERATOR.md
    (the load governor rule) show which status is in which set."
  - "tests/test_one_room_status_table_2026_11_10.py's docstring lists five statuses whose readers disagree: paused, stuck, starting,
    waiting_for_confirmation, idle."
  - "The load governor (devtools-stacks/host-scripts/rig-load-governor:127) pauses rooms in places.LANE_STATES, so every room it pauses moves into
    the paused row: it holds its project for dispatch (BUSY_FOR_DISPATCH) but is not live on the state pages (LIVE_ON_PANEL)."
acceptance: "tests/test_one_room_status_table_2026_11_10.py::test_the_owner_decisions_hold (new) asserts each of the five statuses is in exactly the
  sets the owner chose below; it fails before the change and passes after it, and the rest of that test file stays green."
generated_by: agent
proposed_on: 2026-11-10
---

# The owner decides what each room status means to every reader

Five room statuses mean different things to different readers (evidence 2). Behaviour is NOT changed until the owner answers the questions
below; this task waits in the proposals for those answers (readiness check: ready, 2026-11-10 dry run).

## Questions for the owner (one answer each)
1. `paused` (also every room the load governor pauses): holds its project for dispatch and is alive on the rooms page, but is not live on the
   state pages and holds a place only until stale. Should it be live on the state pages too, or stop holding the project?
2. `stuck`: holds the project and a place, counts as failed, is not alive on the rooms page. Keep the hold, or release the project once stuck?
3. `starting`: counts as working but holds no project for dispatch, so dispatch may start a second room on that project in the gap. Should
   `starting` hold the project?
4. `waiting_for_confirmation`: holds the project and counts as working, spends no lane, is not live on the state pages. Should the state pages
   show it as live?
5. `idle`: holds the project and is live, but is neither working nor busy now. Keep, or count it as working?

## What changes once answered
1. `devtools-stacks/rig-core/rigcore/common/places.py`: move each status into the sets the owner chose; update the table in its docstring.
2. `docs/OPERATOR.md`: the same table under the load governor rule.
3. `tests/test_one_room_status_table_2026_11_10.py`: add `test_the_owner_decisions_hold`.

## Out of scope
The readers themselves (they import the sets), the load governor's thresholds.

## Outcome (2026-11-10)
The owner answered; the sets in `rigcore.common.places`, its docstring table and the OPERATOR.md table now say:
- `paused`: `LIVE_ON_PANEL` added (still `BUSY_FOR_DISPATCH`, `ALIVE_ON_PANEL`, `SILENT_STATES`: holds its place until stale). The Now page and the lane
  count leave it out (`ON_PAUSE`), because they count rooms running now; `panel.states` keeps its stall-guard and dead readings on `SAYS_RUNNING`.
- `stuck`: out of `HOLD_STATES` and `BUSY_FOR_DISPATCH`, in the new `RELEASED_STATES` (`places.released` and `holds_place` answer at once). Its tree is still
  kept (`treekeep.HELD_STATES`, `rig-worktree-gc`); `RESUMABLE_STATES` and `FAILED_STATES` are unchanged.
- `starting`: into `HOLD_STATES`, `BUSY_FOR_DISPATCH`, `ALIVE_ON_PANEL`, `LIVE_ON_PANEL`, `AWAKE_STATES`; out of `WORKING_STATES`.
- `waiting_for_confirmation`: into `LIVE_ON_PANEL`; out of `WORKING_STATES` and `BUSY_NOW`.
- `idle`: unchanged (already holds, live, not working).
- New `HANDS_ON` (running, starting, waiting_for_confirmation) for the readers that protect a tree or branch (regate, merge pass, panel `continue`, the
  action lockout, review-server's busy test): they behave as before.
