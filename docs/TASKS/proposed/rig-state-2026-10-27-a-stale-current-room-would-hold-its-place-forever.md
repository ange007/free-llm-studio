---
id: rig-state-2026-10-27-a-stale-current-room-would-hold-its-place-forever
project: free-llm-studio
source: measurement
severity: important
priority: P2
estimate_h: 3
depends_on: []
evidence:
  - "CT 109, rig-state build 21955, 2026-10-27: 15 open tasks are held (role `current`, rule d) by a PAUSED room silent 30-100 h (`live: stuck`): e953d752 2366 min, 625a3fc8 3192, 2c5428a0 3308, 5c91621b 1805, 19a8e666 6054, 22db557a 5231, d1b5c1df 4865, ...; the model reads these tasks `paused` (rig) or by their cause, and `roles.holds_a_place` gives every `current` attempt a project place."
  - "Today the dispatcher frees those places by `places.stale` / `HOLD_SILENT_MIN` (6 h: dispatcher/rooms.room_still_holds -> not holding), and the design deletes HOLD_SILENT_MIN in step 12 and has the dispatcher read `holds_place` in step 8. `places.task_moved_on`'s docstring records the same trap once already: ef420d6f held one of pie-js's two places from 00:35 on 2026-10-21 and no automatic path woke it."
acceptance: "Before step 8: one rule says what happens to a holder that is paused past its lane's stuck limit - resumed (the stall guard's ladder), or not holding a place, or closed by its close plan - and the model, the dispatcher and the pages read that same rule; a tier-1 test replays e953d752 (paused, silent 39 h, current) and shows the task's project place free or the room resumed, never held with nobody acting."
generated_by: operator agent (one-state)
proposed_on: 2026-10-27
---

# A stale current room would hold its place forever after step 8

The page fixes of 2026-10-27 made the pages and the model agree that these tasks are `paused` on their old room. The dispatcher does not
agree (the room is stale after 6 h and holds nothing, so the task is dispatchable and the next room continues the same branch). That split is
outside the page shadow (it compares pages, not the dispatcher), and step 8 would resolve it the wrong way: `holds_place` is true for every
`current` attempt, live or not. Decide the rule here, with the owner's 6 h hold and the stall guard's ladder in view.
