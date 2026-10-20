---
id: rig-bridge-2026-09-28-the-decision-queue-stops-draining-after-a-restart
project: free-llm
source: measurement
severity: major
evidence:
  - "Measured live on 109, 2026-09-28. Before any restart that afternoon, on the then-running stock
    bridge.py, `take_reviews()` was cycling normally roughly every 60s - visible from its own
    repeated retry log line on a stale, unrelated review file: `рев'ю:
    902c23b8-38e4-4c82-b271-e7ce6ae839d2.json не застосувалось: POST .../events -> 404`, seen at
    13:18:17, 13:19:21, 13:20:04, 13:21:22."
  - "`docker restart oh-telegram` at 13:21:58 installed an unrelated fix
    (apply_conflict_patch()'s own safe-worktree rewrite, live md5 4eb3954a). After that restart, a
    fresh panel decision written at 13:35 UTC
    (`/opt/stacks/oh-telegram/data/reviews/d7f3fbf3-2f88-4300-8d8c-63e302ff8046.decision.json`,
    `{\"action\": \"merge\", \"branch\": \"task/components-pie-js-pie-js-12-a-template-is-not--
    c19f5a55\", \"base\": \"future\"}`) sat unprocessed for at least 7 minutes: no `.decision.result`,
    no `рев'ю:` log line at all, and the 902c23b8 retry noise itself had also stopped."
  - "No stuck git/bash process, no lock file under the project's `.git`, and no leftover
    `_merge-d7f3fbf3` integration worktree were found on 109 while it was stuck - ruling out a
    literal hang inside `git_finish_branch()`'s own subprocess calls."
  - "The live bridge was then restored to origin/main's own unmodified bridge.py (md5 87d4db66,
    confirmed byte-identical via `git show ec31538:devtools-stacks/oh-telegram/bridge.py | md5sum` (archive: «file: apply_conflict_patch() has the same blanket-dirt refusal…»))
    and restarted again at ~13:47. The same symptom reproduced on this pristine, unmodified code:
    6+ minutes later the same decision.json was still unprocessed, and `take_reviews()`'s own
    902c23b8-retry noise had still not resumed - proving the stall is not caused by the
    apply_conflict_patch() change (git_finish_branch(), take_reviews() and events_loop() were not
    touched by that change at all)."
  - "One thing visible in the log immediately after the second restart:
    `13:47:31 telegram editForumTopic -> 429, чекаю 38 с` (a Telegram rate-limit backoff) - not
    confirmed as the cause, but a plausible one if events_loop() is single-threaded and a
    synchronous backoff sleep elsewhere in the same iteration starves take_reviews() of turns after
    a fresh start re-does catch-up work (webhook batch replay, topic edits) that stock-code idle
    running does not."
acceptance: "A fresh bridge.py restart no longer leaves a panel decision unprocessed for more than
  a few event-loop cycles - proven by writing a decision.json right after a restart and watching it
  drain within, say, two minutes, on a live or a faithfully reproduced (webhook backlog + Telegram
  rate limiting) test."
generated_by: claude (rig-bridge-2026-09-28-apply-conflict-patch session, mid-task incident)
proposed_on: 2026-09-28
---

# The decision queue stops draining for several minutes after any oh-telegram restart

Reported live by the operator mid-session: a panel "merge" decision for room `d7f3fbf3` sat
unprocessed after a routine `docker restart oh-telegram` (installing an unrelated fix). Restoring
origin/main's own unmodified `bridge.py` and restarting again reproduced the identical stall, which
rules out the fix that was live at the time as the cause - `git_finish_branch()`,
`take_reviews()` and `events_loop()` were not touched by it.

What is confirmed:
- the stall follows a restart, not a particular code change;
- `take_reviews()`'s own characteristic retry noise (an unrelated stale review file for a since-
  deleted conversation, 902c23b8, that has been failing with a 404 for days) stops the moment a
  restart happens and does not resume for several minutes afterward - this is the strongest signal
  that `events_loop()` itself is not being given a turn to run `take_reviews()`, not that
  `take_reviews()` is crashing or refusing;
- no stuck subprocess, no lock file, no leftover integration worktree - so it is not a hang inside a
  single `oh_post()` call this task's own tools can see from outside the process.

What is not confirmed: whether the Telegram 429 backoff seen right after the second restart
(`editForumTopic -> 38s`) is the actual mechanism, whether it compounds across multiple rate-limited
calls in the same iteration, and whether `events_loop()`'s own per-iteration work (webhook batch
replay after a restart, `refresh_state()`) is large enough after a cold start to explain several
minutes of silence on its own without any rate limiting at all.

Out of scope for this write-up: actually diagnosing or fixing the stall - this was found while
addressing a separate task (`rig-bridge-2026-09-28-apply-conflict-patch-still-refuses-on-any-dirt`,
`docs/TASKS/done/`) under a strict time window, and left here as measured evidence for whoever picks
it up next, per this rig's "file the same turn you find something worth fixing" rule. Worth checking
first: instrumenting `events_loop()`'s own iteration timing (a `time.time()` bracket around each of
`refresh_state()`/`take_reviews()`/`follow_reviewers()`/whatever else runs in that loop) so the next
occurrence names exactly which step ate the minutes, rather than only "nothing happened here".

## Outcome (2026-09-28)

Found and fixed by the operator, with `py-spy`: `MainThread` was stuck in `prune_dead_topics` ->
`topic_alive` -> `tg` -> `_tg_pace` at startup, *before* `events_loop()` (and so `take_reviews()`)
had ever been started - not a hang inside the loop's own steady-state work, but a synchronous,
rate-limited Telegram probe of every known topic blocking the loop from starting at all after a
restart with enough accumulated topics/backoff to matter. Fixed in `508900a` (archive) ("the bridge starts its
work loop before probing every Telegram topic"): `events_loop()` now starts first, and the topic
prune runs in its own thread. Confirmed live: after rebasing the apply_conflict_patch fix onto
`508900a` and reinstalling it (see `rig-bridge-2026-09-28-apply-conflict-patch-still-refuses-on-any-
dirt.md`'s own Outcome), `take_reviews()`'s own periodic activity resumed within ~1s of the restart's
"listening on port" line, and stayed normal afterward. Acceptance met; this file moves to `done/`.
