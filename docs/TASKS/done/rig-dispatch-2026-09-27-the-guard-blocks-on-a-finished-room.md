---
id: rig-dispatch-2026-09-27-the-guard-blocks-on-a-finished-room
project: free-llm
source: owner
severity: important
evidence:
  - "Live, 2026-09-27: dispatch_task() answered `{\"ok\": false, \"error\": \"room 964ba9db is already
    on it (finished)\"}` after that room had been parked - a re-dispatch meant to continue the task's
    branch was refused solely because a `finished` room was ever tagged with the task, whatever it left
    behind."
  - "Live, same day: `{\"ok\": false, \"error\": \"room ea78bf37 is already working in components/pie-js
    (paused)\"}` for a hand-over predecessor whose work had already moved to its heir 61d5eee1 - the
    project stayed locked for a room nobody was coming back to."
  - "Consequence, both cases: the re-dispatch that continues a task's branch, and the owner's own \"з
    нуля\" button, only worked after the operator deleted the blocking room by hand."
acceptance: "the guard blocks only on rooms that are running, idle, waiting_for_confirmation, stuck, or
  paused-and-not-stale (the same staleness rule as rig-autodispatch's paused_is_stale() - handed over, or
  silent past 6h); finished, parked, merged, abandoned or errored rooms do not block; combined with the
  per-project count from rig-autodispatch-2026-09-27-a-project-can-run-rooms-in-parallel."
generated_by: owner
proposed_on: 2026-09-27
---

# The dispatch guard blocks on a finished room

`dispatch_task()`'s own guard (`review-server`) treated the mere existence of a room ever tagged with a
task as ownership of that task, regardless of the room's own state - and, separately, its one-room-per-
project loop treated `paused` as always holding the project, regardless of whether anything was still
going to happen with that room.

## Outcome (2026-09-27, agent build)

Fixed as one guard, `dispatch_project_guard()`, replacing both the old per-task "room already on it"
check and the old one-room-per-project loop in `dispatch_task()` (`devtools-stacks/host-scripts/
review-server`):

- `dispatch_room_holds(status, cid, updated_at)` is the one predicate both the per-task and the
  per-project half of the guard now use: `running`, `idle`, `waiting_for_confirmation`, `stuck` always
  hold; `paused` holds only while `dispatch_paused_is_stale()` says otherwise (handed over - the room's
  own goal record's `handed_over` field - or silent past `AUTODISPATCH_PAUSED_HOLD_H`, 6h by default,
  the exact same env var and default rig-autodispatch's own `paused_is_stale()` reads); every other
  status (`finished`, `error`, `stopped`, and anything else - `parked`/`merged`/`abandoned` are outcomes
  recorded as tags or by deleting the room, never a distinct `execution_status`) holds nothing.
- Combined with the per-project count/overlap rule from
  `rig-autodispatch-2026-09-27-a-project-can-run-rooms-in-parallel` in the same function: the rooms that
  still hold the project (per the predicate above) are counted against that project's own limit, and a
  second/third room is allowed only when the project is parallel-safe and the candidate task's evidence
  paths do not overlap what those rooms' branches change.
- The old best-effort "delete an empty finished room, or refuse" step in `dispatch_task()` is now pure
  hygiene (attempted only for `finished`/`error`/`stopped`, and only to clean up a room that left no
  trace at all) - it never blocks a dispatch by itself any more; `dispatch_project_guard()` is what
  decides that.

**Proof (synthetic, tests/test_project_parallel_dispatch.py, against a real scratch git repo and
fixture canvas conversations, never a stub of the guard itself):**
- a room on the *same* task with status `finished` no longer blocks (`test_guard_a_finished_room_on_the_
  same_task_does_not_block`) - the literal 964ba9db reproduction;
- a room on the same task with status `running` still blocks, unchanged
  (`test_guard_a_running_room_on_the_same_task_still_blocks`);
- a paused room whose goal record says `handed_over` does not block, even freshly updated
  (`test_guard_a_handed_over_paused_predecessor_does_not_block`) - the literal ea78bf37/61d5eee1
  reproduction;
- an ordinary freshly-paused room (no hand-over, no staleness) still blocks
  (`test_guard_a_freshly_paused_room_still_blocks`);
- `dispatch_room_holds()` is exercised directly over the full state matrix
  (`test_dispatch_room_holds_matrix`).

**Live parity and read-only verification on 109:** md5 of the installed `review-server` matches the repo
copy; the service restarted clean (`systemctl is-active` -> `active`, no errors in `journalctl`, `/api/
dash/tasks` answered 200); `rig/run-tests --tier 4` (panel-smoke, live, read-only) ran clean after
install, 0 findings. No real room was created, merged, fixed or deleted to prove this - the fixture
replay above is what proves the guard; the operator's own live re-dispatch of a real finished/paused
room (if one exists at the time) is the natural next confirmation, not performed here.
