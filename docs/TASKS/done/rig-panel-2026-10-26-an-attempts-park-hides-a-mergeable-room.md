---
id: rig-panel-2026-10-26-an-attempts-park-hides-a-mergeable-room
project: free-llm
source: measurement
severity: major
evidence:
- 'goal record cbb5cab3 (components/vue-block-builder vbb-ux-delete-confirm-to-undo-toast): test_line "Tests: 1065 passed (1065)", test_green, review_verdict ok, merge_ok, merge_asked'
- 'live `parked.owner_hold_detail` on CT 109 2026-10-26: ("attempts", "parked for the owner (attempts): 6 rooms were opened for this version of the task file ...") while `parked.ready_unmerged` returns cbb5cab3; editsig entry rooms 6'
- 'devtools-stacks/rig-core/rigcore/common/parked.py owner_hold_detail (installed 0752476e): the park and the caps (`_cap_hold`) answer before `carried_room` and `ready_unmerged`; `panel/states.py` `ready_room` picks the mergeable room only for kind `ready_unmerged`, so `task_state` said gaveup/owner_park'
acceptance: owner_hold_detail answers ready_unmerged (or carried) before any park or cap, so the inbox shows the merge card; proven by tests/test_a_mergeable_room_outranks_a_park_2026_10_26.py (fails on 0752476e, passes after) with tests/test_owner_hold_caps_by_cause.py and the inbox tests unchanged.
generated_by: agent
proposed_on: 2026-10-26
touches: [rigcore/common/parked.py]
---

# An attempts park hides a mergeable room

## Why
The task waited for one thing - the owner's merge of a green, approved branch - and the inbox said "gave up" because the per-version attempts
cap answered first (evidence 1-3).

## What changed
`owner_hold_detail` asks the work that waits for the owner - a carried stage-0 branch, then a green approved unmerged branch - right after a hold
taken by hand and before every park, cap, ladder and rejection count. A counted failure does not undo a branch that works. Both answers still
hold every new room (`ready_unmerged` and `carried` are holds for the dispatcher and `admission.task_hold_refusal`); `admission.parked_hold`
already read them as "not a park", so a room already running on such a task is not paused by the sweep - the same as before for a task with no
park.

## Outcome (2026-10-26)
Branch `rig-fixes-1026`, commit "owner hold: a mergeable or carried room outranks every park and cap of its task". New tests 4/4 green on CT 109,
3 fail against 0752476e. Not shipped. After the ship, vbb-ux-delete-confirm-to-undo-toast should read `ready_unmerged` and show cbb5cab3's merge card.
