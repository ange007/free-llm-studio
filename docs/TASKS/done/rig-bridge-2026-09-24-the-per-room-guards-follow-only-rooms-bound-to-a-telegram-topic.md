---
id: rig-bridge-2026-09-24-the-per-room-guards-follow-only-rooms-bound-to-a-telegram-topic
project: free-llm
source: audit
severity: major
depends_on:
  - rig-bridge-2026-09-24-the-bridge-does-no-room-work-without-a-bot-token
evidence:
  - "`bridge.py` `events_loop()` at 6467fc9 (archive: «fix: a room ends with a card the owner can open»): the per-room work iterates `items = list(STATE[\"bindings\"].items())`
    and needs a `conversation_id` in a binding. A binding is a Telegram chat or topic."
  - "The guards inside that iteration: `recover_conversation` (quota -> another model), `tier_ladder`,
    `escalate_broken_tools`, `push_unfinished`, `maybe_redrive_goal` + `maybe_offer_merge`,
    `commit_progress_recover` (the no-commit ladder, rig-canvas-2026-09-16), `rereading`,
    `maybe_auto_handover`, `nudge_lost_call`, `nudge_silent_finish`, `nudge_heavy_context`,
    `nudge_stale_build`, `nudge_missing_tests`, `nudge_project_notes`, `goal_after_condense`,
    `capture_outcome`, `note_test_result`, `report_finished`."
  - "Panel-dispatched rooms, reviewers and conflict resolvers are created with no topic (`no_topic=True`,
    and the panel's `dispatch_task` has no binding at all), so none of these guards ever run for them. With
    no Telegram, every room on the rig is such a room."
  - "Partial cover that exists without a binding: `goal-watch.py` (redrive, commit left work, gate run,
    reviewer), `room-outcome-audit` (resume or hold error rooms, mark empty finishes), `canvas-lane-follow`
    (lane moves)."
acceptance: "A written table, in this file or beside the code, lists every guard in the per-binding block
  with its decision for a room that has no binding: 'runs for every room', 'already covered by <tool>', or
  'chat-only by nature (why)'. Every guard marked 'runs for every room' is shown to run against a
  panel-dispatched room on a rig with no Telegram token: at least `recover_conversation` on a quota error,
  `commit_progress_recover` on a room with N calls and no commit, and `maybe_auto_handover` on a heavy
  context, each proven by the room's own events or tags and not by a log line. Their messages go to the
  notices inbox or the room's panel row, not to a chat."
generated_by: claude-opus-5.5
proposed_on: 2026-09-24
---

# The per-room guards follow only rooms bound to a Telegram topic

The bridge grew its room guards one measured failure at a time, and each was placed inside the loop that
walks Telegram bindings. So "the rig recovers a room that hit a quota" really means "the rig recovers a
room that somebody opened from Telegram". A panel room, which is every room for a user without Telegram, gets
`goal-watch`'s redrive and `room-outcome-audit`'s resume, and none of the rest.

This is not strictly a "Telegram is not configured" failure: it holds even with a token, for panel rooms.
Without Telegram it covers every room on the rig.

## Shape

Iterate rooms, not bindings. A room is supervised when the canvas has it and a goal record or panel tag says
it is ours. The binding is only used to decide where messages go. For the few guards that genuinely need a
person in a chat (the ask buttons, confirmations), the panel room row shows the same state instead. That
row is a separate piece; see the room-actions task.

The existing `rig-canvas-2026-09-16-forward-the-no-commit-ladder-to-the-panel` assumes the ladder applies to
panel rooms. As of 6467fc9 (archive: «fix: a room ends with a card the owner can open») it does not.

Related: `docs/telegram-dependency-audit.md` (gap 4).

## Closed 2026-10-11

Fixed by c0b13fb0 (archive) ('every room of ours is supervised, bound to a Telegram topic or not'), with d2753a98 (archive: «fix: a room that cannot hand its task over is not replaced every hour») and 3d0b8bcf (archive: «fix: a room whose parent lost its record keeps its task and speaks in…») (a room without a topic keeps its task and speaks in its topic) and 508900ad (archive: «fix: the bridge starts its work loop before probing every Telegram…»); the supervision of an unbound panel room is the rigcore/dispatch + records path used by every panel-dispatched room today.
