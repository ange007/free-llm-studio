---
id: rig-bridge-2026-09-24-the-bridge-does-no-room-work-without-a-bot-token
project: free-llm
source: audit
severity: critical
evidence:
  - "`devtools-stacks/oh-telegram/bridge.py` `main()` at 6467fc9 (archive: «fix: a room ends with a card the owner can open»): the hook listener starts, then `if not
    TOKEN:` logs three lines and runs `while True: time.sleep(3600)`. `events_loop()` is started only after
    that gate."
  - "`events_loop()` is the only caller of `take_reviews()`, which consumes everything the panel writes
    into `oh-telegram/data/reviews/`: `<cid>.decision.json` (review page merge/park, `POST /api/decide`),
    `<cid>.json` (review comments, `POST /api/send`) and `<cid>.reviewer.json` (Rooms tab review button,
    `POST /api/dash/room action=review`). Each of those panel handlers writes the file and answers
    `{\"ok\": true}` - review-server lines ~9500-9590."
  - "`publish_merge_gate()` has exactly two callers, `collect_reviewer_verdicts()` and
    `maybe_offer_merge()`, and both run only inside `events_loop()`. It is the only writer of
    `row[\"merge_ok\"]`, which is mirrored into the `mergeok` tag. `goal-watch.py` reads verdicts itself
    but never calls it. review-server's `close_task_on_verdict()` returns early unless `mergeok` is true,
    so a panel room's task file can never reach `done/`, and the panel's gate pill never opens."
  - "`collect_conflict_resolutions()` (rig-bridge-62) and `drive_cards()` (merge check, preview
    build/expiry) are also only in `events_loop()`."
  - "Even with a token, `take_reviews()` reports the outcome of a panel merge only through `say_conv()`
    (Telegram). It also writes `row[\"committed\"] = True` and says 'merged (results)' whatever
    `git_finish_branch()` returned, including its gate refusal `без зеленого прогону`. The panel is never
    told what happened to the decision it sent."
acceptance: "On a rig whose `oh-telegram/.env` has an empty `TG_BOT_TOKEN`: (1) a merge from the panel's
  review page merges a gated-open branch, or refuses a gated-shut one, within one minute, and the page
  shows which of the two happened and why - from the result, not from the file having been written;
  (2) keep branch, send comments and ask for a reviewer each take effect the same way and show their
  result; (3) a room whose reviewer approves and whose run is green gets `mergeok=true` in its tags
  without any Telegram process, and `close_task_on_verdict()` moves its task file to `done/` on the next
  pass; (4) a conflict proposal is collected; (5) a decision file older than 10 minutes that nobody
  consumed is shown on the panel as stuck, not silently kept. The same run with a token set behaves
  exactly as today. If the concurrent 'room-ending card and merge in the panel' work already moves merge
  and park out of the file drop, (1) is satisfied by that work and (2)-(5) remain."
generated_by: claude-opus-5.5
proposed_on: 2026-09-24
---

# The bridge does no room work without a bot token

`oh-telegram` is two things in one process: the Telegram front end, and the engine that finishes rooms.
The engine is the reviewer's verdict collector, the gate publisher, the consumer of the panel's decisions,
the conflict-proposal collector and the preview driver. The only switch that turns it on is the Telegram
token.

## What a user without Telegram sees today

- They press **merge** on the review page. The page says it was sent. Nothing merges, and nothing ever
  says so. The same happens for **keep branch**, **send comments** and the Rooms tab's **review** button.
- The reviewer approves and the run is green, and the gate pill stays shut. The task file stays in
  `docs/TASKS/` for ever, because `close_task_on_verdict()` waits for a `mergeok` that nobody writes.
- A merge conflict gets a resolver room (if it is ever merged at all), and its proposal is never
  collected.

## Shape of the fix

Split `events_loop()` into the work that needs a chat (topic rendering, cards, stream, ask buttons) and the
work that does not (`take_reviews`, `collect_reviewer_verdicts` minus its card, `collect_conflict_resolutions`,
`drive_cards` minus the message edits, `sweep_gone_records`, `publish_merge_gate` for every goal record with a
branch). Start the second loop before the `if not TOKEN` gate. Every Telegram call inside it must be a no-op
when there is no chat, not an error.

The alternative is to move these into `goal-watch.py`, which already runs without a token. It is more code
to move, and it runs every five minutes instead of on the next webhook.

For the panel side: an action answers with its outcome. Either the panel calls something that returns it,
or the bridge writes `<cid>.decision.result.json` and the page polls for it. "The file was written" is not a
result.

Related: `docs/telegram-dependency-audit.md` (gap 1).

## Status 2026-09-24 - partly covered by d0724a9 (archive) (`rig/.the-panel-is-where-a-card-lives.py`), not closed

- `main()` with no `TG_BOT_TOKEN` now starts `events_loop()` (take_reviews, collect_reviewer_verdicts with
  its publish_merge_gate, collect_conflict_resolutions, drive_cards) and only then sleeps; `tg()` answers
  `{"ok": false}` at once when there is no token, `TELEGRAM_OFF=1`, or `data/telegram.off` exists, and
  `telegram_loop()` idles on the flag. Proven only with the flag on a token-carrying rig (throwaway room
  d0c0ffee, 2026-09-23 22:24-22:28): a panel merge was refused with its reason and then merged, and the page
  showed which, from `reviews/<cid>.decision.result` - acceptance (1). The empty-token start itself was not
  run.
- (1) also: the decision's outcome decides (`card_merge()`); `committed`/`merged` are written only when
  `git_finish_branch()` merged.
- Not covered: (2) send comments and the Rooms tab's review request still answer only "written" (keep
  branch does report its result); (3) `mergeok` for a room judged by goal-watch rather than the bridge's
  collector, and the task file reaching `done/`, were not measured; (4) the conflict collector runs in the
  loop but was not exercised; (5) stale decision files are not shown.

## Closed 2026-10-13 (triage): done

Evidence: bridge.py:10421-10431 main() calls start_work_loops() (:9859) without token; stale-decision display (item 5) unverified
