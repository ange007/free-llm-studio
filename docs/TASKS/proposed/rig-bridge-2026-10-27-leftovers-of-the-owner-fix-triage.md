---
id: rig-bridge-2026-10-27-leftovers-of-the-owner-fix-triage
project: free-llm-studio
source: measurement
severity: important
depends_on:
  - rig-bridge-2026-10-27-the-owners-fix-is-accepted-then-silently-skipped
evidence:
  - "The bridge container has no projects tree (docker exec studio-bridge: /workspace isdir False). Besides `parked.cut_state` (fixed through
    `hooks.task_file_read`), these bridge-side readers still open files under /workspace and so read 'no file': `handover._task_over`
    (handover.py:122, `taskfile.task_in_done(CANVAS_PROJECT_ROOT/...)`), `parked.task_sig` / `parked.cleared_since` / `parked.carried_room(root)`
    and `editsig.file_sig(root)` when admission or lanes pass `root=_config.CANVAS_PROJECT_ROOT` (admission.py task_hold_detail and
    parked_hold, lanes.end_ladder's attempt_decision)."
  - "`parked.auto_round_coming` reads the room's own `ladder_state` rung: 8a21936a carries rung `park` written by the bridge's wrong
    `stage_not_cut` ending, so after the park lifted the card still says `changes_returned` (the owner's) instead of the rig's re-split."
  - "`dash_tables.pick_task_room` keeps the canvas-order room when the recommended attempt is not among the 40 newest conversations it
    searches (`/api/conversations/search?limit=40`), while `places.ROOM_LIST_LIMIT` readers see 100: the inbox card can name another room."
  - "rig-autodispatch listed `scout components/vue-edit-form-inputs efi-a11y-...-s2  its ladder ended: ... it is cut into smaller stages`
    42 times in 30 h on 2026-10-26 without a split being made (the project was locked by 7f81255f/954d5c28 part of that time); not measured why."
acceptance: "Every bridge-side reader of a task file goes through `hooks.task_file_read` (or reads nothing and says unknown); a lifted park
  does not leave a room's stale rung deciding its card; the inbox and the fix sweep name the same room when the recommended one is older
  than the 40 newest conversations; the efi s2 re-split either happens or its hold names why."
generated_by: operator
proposed_on: 2026-10-27
---

# Leftovers of the owner-fix triage (2026-10-27)

Found while fixing `rig-bridge-2026-10-27-the-owners-fix-is-accepted-then-silently-skipped`,
`rig-bridge-2026-10-27-a-room-the-rig-ended-keeps-its-project-place` and `rig-bridge-2026-10-27-a-room-cannot-untrack-a-newly-ignored-file`;
not changed there to keep each fix one rule.

1. The rest of the bridge's task-file reads (list above): route them through the one reader, `hooks.task_file_read`, registered by the
   bridge and goal-watch; a read that fails answers "unknown", never "no file".
2. `parked.auto_round_coming`: a `park` rung on a room whose task `owner_hold_detail` no longer parks is the ladder's end the dispatcher
   acts on (split), not the owner's turn.
3. `dash_tables`: search as many conversations as `places.ROOM_LIST_LIMIT`, or build the recommended room's row from its record, so the
   card's room is the recommended one.
4. Measure why efi-a11y-...-s2's re-split did not run (dispatcher journal, `scouting` / `pick_after_split` lines) once the bridge's park
   lifts after the ship.
