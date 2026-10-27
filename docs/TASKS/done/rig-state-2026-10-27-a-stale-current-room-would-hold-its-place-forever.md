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

## Outcome (operator, 2026-10-27, owner-delegated)

The rule: a silent room (paused, idle, stuck) holds its place and file claims only until `places.released` - `places.stale` lets it go (handed
over, ended by the rig, silent past `HOLD_SILENT_MIN` = `AUTODISPATCH_PAUSED_HOLD_H`, 6 h; an heir 1 h; never while a rig step is in flight).
The stall guard's ladder works inside those 6 h; the close plan closes the room later. One function, `places.holds_place`, answers "does it
hold": the dispatcher's `room_still_holds` reads it (`DISPATCH_HOLD_STATES` deleted), the model's `roles.holds_a_place` reads `released` (the
released holder stays the task's holder with `holds_place: false`), and the pages' room rows (`dash_rooms`, `dash_tables`) carry `released`,
so `states.task_state` answers `queued` / `released` on the pages and in the model alike (card text `tr_released`, uk and en). The 6 h stays
the env knob: `places.stale` is pure and read on three hosts. The design's step 12 keeps `HOLD_SILENT_MIN` (it is this rule now; the design
doc says so).

Evidence: `tests/test_stale_holder_releases_its_place_2026_10_27.py` replays e953d752 (paused, silent 39 h, current): the model keeps it as the
holder with `holds_place` false and the task `queued` / `released`, and the dispatcher's `room_still_holds` is false; the same room paused 1 h
holds and reads `paused`. Slot run on CT 109 with the related suites (test_state_model, test_state_corpus, test_panel_states,
test_rig_autodispatch_refusal_backoff, test_paused_project_lock, test_rig_stale_holds, test_project_parallel_dispatch, test_state_producer,
test_one_state_shadow_causes_2026_10_27, test_inbox_says_who_acts_2026_10_21, test_waits_registry_2026_10_23, test_rigcore_layers,
test_user_text_catalogue): 296 passed. The 17 current holders paused 5-101 h were each decided the same day (docs/OPERATOR.md section 7,
"A paused holder past the hold holds no place").
