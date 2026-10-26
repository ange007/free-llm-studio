---
id: rig-bridge-2026-10-27-a-room-the-rig-ended-keeps-its-project-place
project: free-llm-studio
source: measurement
severity: important
depends_on: []
evidence:
  - "Room 689747e6 (components/pie-js, pie-js-collaboration-op-stream): docker logs studio-bridge 20:18:42 'pause: 689747e6 paused by handover:
    зроблено 262 дій; злитим кімнатам вистачало 258, а на голові кімнати немає зеленого запуску'; 20:18:44 'передача: 689747e6: стеля
    викликів - кімната не зупинилась, claim не звільняю'. The canvas shows it paused at 20:34:18 (16 min later)."
  - "Its goal record on CT 109: ceiling_cut true, action_budget_cut {steps 262, budget 258}, ladder_state {rung split, by actions} with no
    `told`: lanes.end_ladder never ran, the work was not committed, the claims were not released."
  - "Since then: 'рев'ю: 0e114731: правки чекають - components/pie-js: кімната(и) 689747e6, dad32c47 тримає місце (ліміт 2)' (21:57 .. 23:06);
    rig-autodispatch 'components/pie-js 50 task(s) skipped: room(s) dad32c47, 689747e6 working there (limit 2)'; the pie-js-30 s4 scratch
    refused 'room 689747e6 already changes packages/element/src/pie-editor.ts' (the overlap check reads the rooms that hold a place)."
  - "No heir: the action budget ends a room into the re-split (`handover._end_burned`), so the room it blocks is its own task's next stages
    and every other pie-js task. A paused room holds its place for HOLD_SILENT_MIN (6 h) after its last step (`places.stale`); `ceiling_cut`
    freed nothing (`places.rig_stopped`: 'it does not free the room's place'). `_end_over_ceiling` (handover.py:784-798) gave the stop 3 s
    and returned 'asked again on its next step' - `nudge_budget` (supervise/nudges.py:648) asks only when new actions arrive, and a paused
    room takes none: the ending would never finish."
acceptance: "A room the rig ended on purpose, once that ending finished, holds no place and no overlap for any reader (`places.stale`, the
  one rule of admission, the panel and the dispatcher); an ending whose stop came late is finished on the room's next poll (commit, claims,
  end told) without a second pause. tests/test_owner_fix_lands_2026_10_27.py (B part)."
generated_by: operator
proposed_on: 2026-10-27
done_on: 2026-10-27
---

# A room the rig ended keeps its project place

## Fix (one rule each)
- `places.ended_by_rig(held)`: `ceiling_cut`, `ladder_state` rung split or park, and `told` - the rig's own ending of the room finished.
  `places.stale` treats it like a handed-over or parked room: a silent such room holds nothing. While the end is not finished the room
  still holds (its uncommitted work is not yet on the branch the new stages are briefed from).
- `handover.end_unfinished` / `finish_end`: `maybe_auto_handover`, run on every poll of a room, finishes a pending ending once the room is
  not running (`_end_over_ceiling(stop=False)`: no second pause record), so the commit, the claims and `lanes.end_ladder` happen minutes after
  the stop instead of never.
- Not done: an heir inheriting the predecessor's slot - an heir already does (`places.admit(replaces=)`); the defect was the ending, not a
  hand-over.

## After shipping (operator)
On its next poll after the bridge restarts, 689747e6's ending finishes by itself: its work is committed to
task/components-pie-js-pie-js-collaboration-op-stre-689747e6, its claims are released, the split is announced, and from then on it holds no
pie-js place. Check `docker logs studio-bridge | grep 689747e6` for "the end of its ladder finished after the stop (split)". Nothing to
press; do not resume it (its task goes to the re-split).
