---
id: rig-panel-2026-10-31-an-approved-mergeable-attempt-is-a-merge-card-and-owner-starts-queue
project: free-llm-studio
status: done
priority: P1
evidence:
  - "ebb293cb: merge_ok true, review ok x3, merge-tree clean, card room_stuck with actions scratch/continue/split/open/close (no merge)"
  - "2026-10-31 21:00-21:30Z: owner continue/scratch/whole answered 'lanes are full: 4 of 4' 6 times (again at 22:4x for fb221094) while /api/decide fix answered 'queued'; owner: 'rooms do not react to my actions'"
acceptance: "(1) inbox: a task whose current attempt's branch is merge_ok is a merge card whatever its heir room's state; (2) /api/dash/room continue and /api/dash/task dispatch|whole on a full rig answer 'queued' and the dispatcher serves owner starts before its own picks; tests in tier2"
---

# An approved mergeable attempt is a merge card, and owner starts queue when lanes are full

## Outcome (2026-11-01, branch `starts-queue`, based on installed bc25a4a0)

The doors that answered `full` to an owner's start (installed 73717fea line numbers):
- `/api/dash/room` run / continue: `review-server` -> `panel/roomadmission.admit_existing_room` -> `admit_room`, the sentence at
  `panel/roomadmission.py:178` ("the rig's lanes are full: N of M are working"), answered 409 at `review-server:2716`.
- `/api/dash/task` dispatch and "from scratch": `review-server:2572` -> `panel/dispatching.dispatch_task:148` ->
  `panel/roomguard.dispatch_project_guard:212/216`; the task list's "run now" with a lane or override: `panel/rungates.run_now:99`; its run
  dialog showed `full` as a blocking gate (`rungates.gates:67`).
- `/api/dash/task` whole: `panel/pageactions.task_owner_action:384-388` ("the split mark is gone, but the dispatch was refused").
- Telegram: `telegram/callbacks.py:420` (resume button), `:444` and `:459` (retry), `telegram/commands_room.py:204` (`/resume`) - the
  bridge's gate sentence `admission._sentence` "лейни зайняті" (`admission.py:126`).

What changed:
- ONE queue and ONE door: `rigcore/common/ownerstarts.py`. review-server applies `door_answer` to every answer of the two start paths
  (`_owner_door` in `_json`): a person's 409 `full` -> 202 `{ok, queued, position, text: "queued: the next free lane is yours"}` and an
  entry in `<PANEL_STATE>/owner-starts.json` (press order; the same room/task pressed again keeps its place); a press behind earlier presses
  waits untried (`wait_behind`); the rig's timers still hear 409; `admit` is never queued. `whole` that cleared its mark waits as a dispatch.
  Telegram's four doors call `admission.queue_owner_resume` (the gate's refusal now carries its code, `CodedRefusal`), which POSTs the panel
  door as the person (UA `owner-start (telegram)`). The per-door `full` refusals are gone for owners; `rungates.gates` marks `full` `queues`.
- Served first: `rig-autodispatch` calls `dispatcher/panelio.serve_owner_starts` right after the mode check (on/dry; not off, not a manual
  --dry-run), before the breaker, caps, fix rounds and its own picks: `GET /api/dash/owner-starts`, each entry POSTed back with
  `queued: <id>` (judged as the person who pressed: `door_caller`; a dispatch gets `override: owner`). Still full -> it stays first, the rest
  wait; otherwise settled (a refusal stays on the card 6 h, `waits.START_REFUSED_KEEP_S`). The pass opens nothing of its own while one waits.
- The card: `/api/inbox` cards and rig lines carry `queued`; `cards.js` `queuedHtml` («продовжити» у черзі (№1), N хв тому: наступний вільний
  лейн - твій), a later refusal in red; toasts in `cards.js`, `taskctl.js`, `review.js`.
- Clause 1: `panel/states.mergeable_attempt` - the current attempt (`task["room"]`) with a merge_ok branch is what `task_room` names unless a
  room is busy now, and `_judge` answers `mergeable/merge_ok` before every gave-up rule (idle-dead, stuck, error, out of steps, parked,
  empty rooms); conflicts and owner-decided refusals keep their own reason. `tests/test_panel_empty_rooms.py` updated for the newer rule.

Evidence (CT 109, `rig/slot-test starts-queue`):
- `tests/test_owner_starts_queue_2026_10_31.py` (6), `tests/test_an_approved_mergeable_attempt_is_a_merge_card_2026_10_31.py` (8),
  `tests/test_one_start_gate.py` (the timers' 409 kept), tier2 `tests/tier2/test_owner_starts_queue_2026_10_31.py` (7: 202 for continue,
  timer 409, press order, served-while-full stays then settles, dispatch/scratch/whole queued, non-full refusals pass, the inbox line),
  tier3 `tests/tier3/test_owner_start_queued_card_2026_10_31.py` (2) with test_inbox_page and the refused-card page: 21 passed.
- Related set after the rebase on bc25a4a0 (incl. test_rigcore_layers, test_user_text_catalogue, test_waits_registry_2026_10_23,
  test_an_owners_press_is_taken_at_once): 232 passed. `--affected` (baseline f87e9f33): 6343 passed, 3 failed, 3 skipped - 1 in the
  baseline, `test_panel_empty_rooms` (updated, 9 passed with the next), `test_panel_reads_through_owners` (the known order-dependent one;
  passes alone).
- Not proven live: nothing was installed.
