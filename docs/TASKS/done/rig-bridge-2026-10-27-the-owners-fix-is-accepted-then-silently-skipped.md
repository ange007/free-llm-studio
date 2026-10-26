---
id: rig-bridge-2026-10-27-the-owners-fix-is-accepted-then-silently-skipped
project: free-llm-studio
source: measurement
severity: important
depends_on: []
evidence:
  - "Owner, 2026-10-27: tasks sent to work from the 'needs me' page keep coming back."
  - "CT 109, reviews/859ef521-*.decision.result: action fix, state done, 2026-10-26T21:54:39Z, 'Віддав дефекти задачі...'; the same for
    8a21936a at 21:59:59. Both notes still sat in reviews/ (859ef521-*.json, 8a21936a-*.json) at 23:00."
  - "docker logs studio-bridge: 22:28:09/17 'рев'ю: 859ef521 / 8a21936a: правки чекають - parked for the owner (ladder, room 8a21936a ...):
    ... розбивач не може різати файл цього етапу'; 12:45 .. 22:28:49, hourly: 'fixes: 859ef521: not the recommended attempt of task
    efi-a11y-combobox-label-and-focus-s2-combobox-trigger-aria (the panel recommends b2ed8f46) - skipping'."
  - "/api/dash/tasks row of the task: room 859ef521 (the inbox card), recommended_cid b2ed8f46 (/api/tasks, the fix sweep), cause read
    from 8a21936a (the newest record), owner_hold null - three attempts in one row."
  - "Goal records: b2ed8f46 created 2026-10-24T23:29Z, review_ok true, test_green false, test_head 70d9ba4; 859ef521 created
    2026-10-25T19:08Z, start_head 70d9ba4 (cut from b2ed8f46's head: worktrees.redispatch_base, 'рання кімната b2ed8f46 закінчила
    погано'), handed_over 8a21936a; 8a21936a created 2026-10-26T00:27Z, inherit_of 859ef521, ladder_state rung park, task_parked ladder."
  - "The bridge container has no /workspace (docker exec studio-bridge: CANVAS_PROJECT_ROOT /workspace isdir False). parked.cut_state
    (parked.py:271-278 on installed) answered 'no' for every file there, so lanes.end_ladder (lanes.py:596-599) turned the stage's
    `split` into the owner's `ladder` park with lanes.stage_not_cut, and admission's owner_hold_detail(root=/workspace) (admission.py:224,
    317) kept it; the panel and the dispatcher read the file (cut_state 'yes', measured with the installed code on CT 109) and held nothing."
acceptance: "One current attempt per task: an attempt a newer, live attempt replaced is not recommended unless it is mergeable or green; the
  fix sweep, the owner's fix and a waiting fix note ask one predicate; the owner's fix is refused with the reason or accepted with the same
  gate the mailbox pass uses (done / queued + why), and that pass wakes the room with the owner's authority; the bridge reads task files
  through the canvas shell. Checked by tests/test_owner_fix_lands_2026_10_27.py (A part) on CT 109."
generated_by: operator
proposed_on: 2026-10-27
done_on: 2026-10-27
---

# The owner's fix is accepted, then silently skipped

## Root causes (installed line)
1. `decide.card_act` "fix" (decide.py:388-391) posted the note and answered `done` unconditionally; the mailbox pass (decide.py:781) then
   asked `admission.may_resume(cid)` as an automatic caller, which a park refuses, and put the note back every pass for ever.
2. Three readers of "the task's attempt": the inbox card (`dash_tables.pick_task_room`, falling back to canvas order when the recommended
   room is not among the 40 newest conversations), the fix sweep and the dispatcher (`/api/tasks`, `taskrows.pick_recommended_attempt`,
   which ranked an older approved-but-red attempt over the newer attempt cut from its head), and the newest record (`records.latest_attempt`).
3. The bridge has no projects tree; `parked.cut_state` read "no file" as "cannot be cut" and made every stage ladder end a park.

## Fix
- `taskrows.pick_recommended_attempt`: `replaced_by_newer` (a not dead attempt began - the record's `created` - after the older one last
  worked - the canvas's `updated`, else its own start; the older one is not mergeable and not green) ranks right after "dead". Cards carry
  `started` (`started_of`) and `active`. An older room that worked again after the newer one began (0e114731 after 26a4895e) is not replaced.
- `admission.not_current_attempt`: the one predicate; `fix_round_startable`, `decide.card_fix` and `take_reviews` ask it.
- `decide.card_fix`: refused (not current: names the current one; done on the base; no branch) or the note goes marked `owner`; `done` only
  when `may_resume(grant=False, operator=True)` admits now, else `queued` with the reason; a park is named and stays for the rig's rooms.
  `take_reviews` wakes an owner note with `operator=True` and moves a note for a non-current attempt to `reviews/failed/`. The panel shows
  `queued` as "Прийнято, чекає: ...". `mailbox._combine` keeps `owner` when notes merge.
- `hooks.set_task_file_reader` / `admission.task_file_remote`: the bridge and goal-watch read the task file through the canvas shell;
  `parked.cut_state` answers `unknown` when that fails.

## Every rule that decides "the task's attempt" (found, and what became of each)
- `taskrows.pick_recommended_attempt` - THE rule (changed).
- `admission.fix_round_startable` / `sweeps.recommended_attempt_cids` / `dispatcher.panelio.recommended_attempts` / `superseded.stale_candidates`
  / `dash_tables` `recommended_cid` - read the rule through `/api/tasks` or `tasks()` (unchanged, now agree).
- `states.task_room` - an active room or the `ready_unmerged` one, else the rule's room (unchanged: those two are the same attempt the rule
  picks or one that is working now).
- `records.latest_attempt` - stays: "which open record continues a branch" (re-gate, re-identify an action), documented in OPERATOR.md.
- `dash_tables.pick_task_room` fallback to canvas order - left; proposed in rig-bridge-2026-10-27-leftovers-of-the-owner-fix-triage.

## Clocks retired or added
None retired. Added plumbing caches: `admission.TASK_VIEW_TTL_S` (60 s), `sweeps.RECOMMENDED_TTL_S` (120 s).

## After shipping (operator)
- `reviews/859ef521-*.json` is moved to failed/ on the next pass (859ef521 is not the current attempt). `reviews/8a21936a-*.json` is an
  automatic-authority note: it waits for a place on vue-edit-form-inputs, then starts a fix round on 8a21936a - unless removed. The stage's
  ladder ended; the rule says it is cut again (the stored `stage_not_cut` park now lifts in the bridge too). Remove that note to let the
  dispatcher cut s2, or leave it if the owner wants the round.
