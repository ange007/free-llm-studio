---
id: rig-panel-2026-09-28-a-note-sent-to-a-superseded-attempt-says-ok-and-goes-nowhere
project: free-llm
source: measurement
severity: important
evidence:
  - "2026-09-28 16:47: /api/tasks listed vicus-web-50 under cid dd27b3bd, the first attempt. Its canvas
    conversation had been deleted, and room 40b95573 had continued the task on the same branch on
    2026-09-27 16:17 (actions.log: `room branch continues prior attempt 40b95573 -> ... previous attempt
    dd27b3bd`)."
  - "POST /api/send {cid: dd27b3bd, note} answered {ok: true}. The bridge then retried every minute with
    `POST /conversations/dd27b3bd.../events -> 404 Conversation not found`, 6 times in 2 minutes, while
    the file sat in data/reviews/."
  - "POST /api/dash/room {action: requeue} on the same cid returned HTTP Error 400, because the
    conversation it would release is gone."
  - "Fixed by hand: the queued file moved to /root/salvage-20260928/, and the note was re-sent to
    40b95573, which picked it up at 17:13."
acceptance: "(1) /api/tasks names a task's latest attempt, never a superseded one; (2) /api/send and the
  room actions on a cid whose conversation is gone either redirect to the task's latest attempt on the same
  branch (saying so in the reply) or refuse, naming that attempt's cid; (3) the bridge gives up on a review
  file whose conversation returns 404 and says so once, instead of retrying every minute; each proven by a
  test and by one live send."
generated_by: measurement
proposed_on: 2026-09-28
---

# A note sent to a superseded attempt says ok and goes nowhere

One task had two attempts on one branch, and the panel handed out the older one, which was dead. The
owner's review note would have been lost without a word. The only visible sign was a bridge log line
repeating every minute.

## Outcome

Implemented in `devtools-stacks/host-scripts/review-server` (`_reidentify_to_latest_attempt()`, called
from `tasks()`; `_latest_open_attempt_cid()`; `conversation_confirmed_gone()`; wired into the
`/api/dash/room` and `/api/send` handlers) and `devtools-stacks/oh-telegram/bridge.py`
(`take_reviews()`'s per-file exception handler).

- (1) `_reidentify_to_latest_attempt()` calls `existing_task_branch()` - already the one place that
  decides which attempt of a task a fresh dispatch continues - for every top-level card, and swaps the
  card's identity fields to the recommended room's when a different one holds the same branch.
  **Proven live**: `GET /api/tasks` on 109 now lists `vicus-web-50-server-rendering` under cid
  `40b95573-410f-4240-b736-4b003ccb9f9e`, not `dd27b3bd` (branch
  `task/vicus-vicus-web-50-server-renderin-dd27b3bd`) - the exact case in evidence. Also proven by
  `test_reidentify_swaps_the_card_to_the_later_continuation` and two guard tests (already-recommended,
  different-branch).
- (2) `/api/send` and `/api/dash/room` (`run`/`stop`/`continue`/`requeue`) refuse - never redirect - a
  cid whose conversation is confirmed gone (HTTP 404, not a transient failure), naming the task's own
  later attempt when `_latest_open_attempt_cid()` finds one. **Proven live**: `POST /api/send` with
  `cid: dd27b3bd-111f-47b5-bb4a-ab18eb4e6c30` and an empty note (the task's own dry-run recipe) answered
  `{"ok": false, "error": "this room's own conversation is gone - the task's own later attempt is
  40b95573; send there instead"}` - refused before the pre-existing "nothing to send" guard could mask
  it, and no `data/reviews/dd27b3bd-....json` was written. `/api/dash/room`'s own path is proven by
  test only (`test_api_dash_room_requeue_refuses_a_gone_conversation_naming_the_later_attempt`) - not
  exercised live, per the instruction not to send anything to a real room's actions for this proof.
- (3) `take_reviews()`'s per-file exception handler now recognises a "404"/"not found" failure
  specifically and moves the file into `data/reviews/failed/`, logging once, instead of `continue`-ing
  with nothing removed (the old bug: a transient failure and a confirmed-gone conversation were handled
  identically, so the file was retried forever either way). **Proven live**: restarting `oh-telegram`
  with the fix already surfaced a real case within seconds - room `902c23b8`'s queued review answered
  404, and the log read `рев'ю: 902c23b8: розмова зникла (404) - 902c23b8-....json перенесено в
  failed/, більше не повторюю`; the file is confirmed moved into `data/reviews/failed/` on 109. Also
  proven by `test_take_reviews_moves_a_review_file_to_failed_on_a_404_and_does_not_retry` (shown failing
  against the pre-fix code first) and `test_take_reviews_still_retries_a_transient_failure` (a non-404
  failure is untouched).

`rig/run-tests` (tier 1) is green: 1201 passed, 1 pre-existing unrelated failure
(`test_task_branches.py::test_release_worktree_recovers_a_link_that_does_not_point_back`, reproducible
with none of this task's changes present, an order-dependent flake), 5 skipped (POSIX-only tests, on
Windows). Live md5s on 109 (bridge.py, review-server) equal the repo copies after install.
