---
id: rig-rooms-2026-11-22-a-red-gate-that-waits-for-a-full-lane-is-answered-by-a-new-room-after-three-hours
project: free-llm-studio
status: done
resolved_on: 2026-11-22
outcome: "The rig owes a red gate a fix round (common.redgatedue.round_waits: red reason, check budget unspent, state not answered, the room not over). The bridge polls every RED_GATE_PLACE_POLL_S (120 s) while one is due (review.sweeps.sweep_red_gate_places: one read of the places), stamps the record (red_gate_wait: seen, polled, first free place) and sends the round as soon as it has a place; parked.waiting_rounds lists it so places.admit fix_first reserves the freed lane against new rooms (exempt from rooms.fix_hold_idle_h, bounded by RED_GATE_KEEP_S 900 s after the place or the last poll). The dispatcher holds the task with no clock while no place has come (cooloff.FIX_WAITS_PLACE, code fix_round_pending) and lets go FIX_FIRST_MAX_H (3 h) after the first free place, never after the dispatch; it reads all of it from the records it already holds (no canvas call per tick). A new room is the panel dispatch: a pending red-gate round on a room that said done is not a bad end (panel.worktrees.redispatch_base), so the branch is continued and the brief says what is red (red_gate_carry); the branch walk stops at a merged room and skips rooms whose work is over (newest_task_attempt). The first version (072572fb: a canvas question per red task, common.taskbranch on the goal-watch path) was replaced after its review the same day. Tests: tests/test_red_gate_waits_for_a_place_2026_11_22.py. Acceptance (3), the rig-split-report measurement, is for the day after the ship."
source: measurement
severity: medium
priority: P2
estimate_h: 4
depends_on: []
files:
  - devtools-stacks/rig-core/rigcore/common/cooloff.py
  - devtools-stacks/rig-core/rigcore/dispatcher/eligibility.py
  - devtools-stacks/rig-core/rigcore/common/cause.py
evidence:
  - "2026-11-21 UTC: one task, `pie-js-64-...-s4-move-metadata-autosave-controller-s7-finalize-delegation-spec`, got 4 rooms (be1b3679 00:43, 8b283329 06:28, 2c9324d0 09:44, 3b79f07d 14:40), each on its OWN branch (`...-be1b3679`, `-8b283329`, `-2c9324d0`, `-3b79f07d`). Every room said `done` with 11 passing tests of the same spec; none merged (goal records on CT 109: `outcome`, `merge_code`)."
  - "Each room ended the same way in the bridge log: `outcome: <cid>: done kept - its quote is not found (no acceptance quote in any output of the room's own calls ...), the rig measures the check on the head instead` (be1b3679 01:19:10, 8b283329 06:42:05, 2c9324d0 10:27:54, 3b79f07d 14:40:54). The gate was red (`merge_code: red` on be1b3679) and the red-gate fix round did not start: `fixes: <cid>: round not sent - lanes busy: 3 of 3`, and `red gates without a fix round: 6 (2c9324d0, 3b79f07d, 3fbd024e, 84cbc05b, 8b283329, be1b3679)` at 23:48."
  - "The rule that opens the next room is `cooloff.py:29-30,90-91`: `FIX_FIRST_MAX_H = 3.0` - a red gate holds new rooms for its fix round, but after 3 h with no round the hold is lifted and the dispatcher (`dispatcher/eligibility.py:69`) may send a new room, which the comment says continues the same branch (the work is kept). The gaps match: be1b3679 done 01:19 -> dispatched 05:50 (lanes full until then), 8b283329 done 06:42 -> 09:43, 2c9324d0 done 10:27 -> 14:26. The records show a fresh branch each time, so the work is not kept."
  - "The dispatcher stopped it only by the day cap: `waits (attempts_day): 4 rooms that worked were opened for this task in the last day` (14:44:57). 3 of the 4 rooms are extra; the same red-gate-no-round state holds 19cea9fa, d1b66d84 and 78e90bda (empty merge_why, no review ran)."
acceptance: "(1) A room whose gate is red only because the rig could not find its acceptance quote, and whose fix round is blocked only by a full lane, opens no new room: the hold lasts until the round has a place (or its budget is spent), not until a clock; or a new room, when one is opened, continues the SAME branch (its record `branch` equals the first room's). (2) A test over `cooloff.cooloff_hold` for a red gate 4 h old with `fix_startable` true and no place. (3) Measured with `rig/rig-split-report --days 3 --date <ship day>`: in the `tasks` table, `extra_rooms` of the `stage` and `deeper` classes after the date is at most half of the figure before it, and no task of a day has 3 or more rooms with the same `merge_code: red` cause."
generated_by: agent (rig room investigation 2026-11-22)
proposed_on: 2026-11-22
---

# A red gate that waits for a full lane is answered by a new room after three hours

`FIX_FIRST_MAX_H` was written as a safety net for a fix round that never comes. When the round does not come because all three lanes are busy, the net turns into a restart:
the next room redoes work that is already in the tree of the last one, on a fresh branch, and meets the same red gate (the acceptance quote not found). On 2026-11-21 that made
one stage 4 rooms for one controller and one spec. The report's `tasks` table makes it visible: 1 task, 4 rooms, 0 merged.

Do not change the budget numbers here. Decide who owns the wait (the fix round, with a place reserved, or the dispatcher with a same-branch continuation), and make the test say which.
