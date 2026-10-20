---
id: rig-bridge-2026-09-29-a-task-gets-many-telegram-topics
project: free-llm
source: owner
severity: important
evidence:
  - "Owner decision 2026-09-29: 'a Telegram topic = a task. Reviewers, sub-agents, fix rounds, handover
    continuations must not have their own topics. Delete all duplicates and everything extra.' Measured
    on devtools 109 (`/opt/stacks/oh-telegram/data/state.json`, `bindings` keyed `<chat>:<thread_id>`):
    955 topic bindings - 852 bound to conversations that no longer have a live goal record (old/deleted
    rooms, reviewers, continuations), 46 with no conversation id at all, 57 belonging to 14 tasks (43 of
    them duplicates, e.g. 'room 73ced2d1' x6, 'foundation-i18n-15-locales-in-the-boot-bundle' x5)."
  - "Re-measured live at cleanup time (`rig/topic-cleanup-20260929.py inventory`, same host, ~6 h later
    the same day, 956 bindings): the split had moved with the rig's own churn (669 no-cid, 241 dead
    conversation, 4 untitled-but-alive, 35 tasks with 41 bound topics / 6 duplicates) but the shape is
    identical - most topics a task ever gets are never the one kept."
  - "The no-cid share is not itself an anomaly in the bridge's design, it is the majority path: reading
    bridge.py, `room_topic_target()` (~line 766) creates a topic for a panel-dispatched room and records
    the (chat, thread) in the room's own card file
    (`run-snapshots/cards/<cid>.json` -> `topic`), *never* in `STATE['bindings'][key]['conversation_id']`
    - only `create_topic()` -> `set_topic_label()` touches that binding, and it writes `topic_name` alone.
    So `bound_conversation_ids()` (bridge.py:17165), which several call sites use to decide 'does this
    room already have a topic', only sees the minority of topics that went through the classic
    `bind()` path (3 of 955 in the live measurement) - it cannot see the rest, which is most of them."
  - "The 429/connection-reset pattern the owner named as a likely re-creation cause is real and current:
    `docker logs oh-telegram --since 168h` (2026-09-29) has 9 `editForumTopic -> 429` lines and 5
    `editForumTopic failed: ('Connection aborted.', ConnectionResetError(104, 'Connection reset by
    peer'))` lines. `rename_topic()` (bridge.py ~3327) does not retry or re-check on either failure - it
    simply returns False - but several callers respond to a failed/absent rename by falling through to
    `create_topic()` instead (e.g. the `/reload` handler at bridge.py:15375 explicitly deletes and
    recreates a topic to clear scrollback; the handover path at bridge.py:5142 always makes a fresh topic
    for a continuation). Each such path adds one more topic to the same task."
  - "`/var/lib/review-server/actions.log` (2026-09-27 through 2026-09-29, 16 lines) confirms the same
    tasks keep re-attempting with a new conversation id each time, e.g. `kontrl-tariff-34-benefits-not-editable`:
    16e641ba -> 3e0b594c (09-27 19:35) -> aa43442d (09-28 21:34); `vicus-prod-47-no-checkout`:
    decbf9ea -> 479478ed (09-28 00:10), decbf9ea -> 8d7a5ef7 (09-29 08:11) - the same task had three
    conversations, and per `state.json['rooms']` at cleanup time, three were simultaneously 'running' -
    each got its own topic before any of them finished."
acceptance: "one topic per task for its whole life: attempts, handovers, fix rounds, reviewers and
  sub-agents post into the task topic; no topic is created on a retry after 429/connection reset; finished
  tasks' topics are closed (closeForumTopic) and deleted after N days; proven by tests and by a week with
  topic count == task count."
generated_by: owner-request
proposed_on: 2026-09-29
---

# A task gets many Telegram topics

## What the cleanup did (this task's own deliverable)

`rig/topic-cleanup-20260929.py`, run on devtools 109 inside the `oh-telegram` container:

1. `inventory` (read-only) classified every binding in `state.json`. The owner's plan described
   resolving a topic's conversation from `bindings[key]['conversation_id']` alone; live measurement
   showed that misses most of the rig's actual topics (see evidence above - `create_topic()` never sets
   it), so the script also resolves through each room's card file
   (`run-snapshots/cards/<cid>.json['topic']`), which is where most of the rig's topics are actually
   tracked. A binding's conversation, once resolved either way, is checked against
   `run-snapshots/*.goal.json` (the live goal record) to find its task (project + title); topics that
   share a task are deduplicated to the one bound to the task's currently running room
   (`state.json['rooms']`, most recently adopted), else the newest attempt named in
   `/var/lib/review-server/actions.log`'s "continues prior attempt" lines, else the goal record's own
   newest mtime.
2. `delete`, throttled ~3 s/call, resumable via the inventory file's own `progress.deleted_keys`,
   treating `TOPIC_ID_INVALID` as already gone, honouring 429 `retry_after` - run while the bridge kept
   serving.
3. `prune-bindings`, run only once the bridge was stopped for a short window: backs up `state.json`
   first, drops only the binding keys the delete pass actually finished, verifies the result parses
   before replacing the live file.

## Progress (2026-09-29)

Ran end to end on devtools 109, chat -1004363991898 (the group forum), bridge kept serving through
steps 1-2:

- Inventory (955 topic bindings + 1 chat-root binding, 956 total): 669 no-cid, 241 dead-conversation,
  4 alive-but-untitled, 41 topics across 35 live tasks (6 of them duplicates) -> kept 36 (1 root + 35
  tasks), marked 920 for deletion. Kept/delete sets verified disjoint and exhaustive before deleting
  anything.
- Delete pass (throttled 3 s + 429 `retry_after` backoff, ~55 min wall clock - Telegram rate-limited
  harder than the throttle alone predicts): 919 deleted, 1 already gone (a manual connectivity probe
  done before the real pass), 0 failed.
- Bridge stop window for `prune-bindings`: 10.6 s (`docker logs --since 2m` showed no in-flight merge
  before stopping, per the gate in the plan). `state.json` had drifted to 424 bindings by the time of
  the prune (an hour of the rig's own normal churn during the throttled delete pass) - the prune only
  ever drops keys the delete pass itself finished, so it dropped 384 of those and left the 40 bindings
  actually current, unaffected by the stale inventory snapshot. Backup:
  `state.json.bak-topic-cleanup-20260929`.
  - Verified after restart: `docker ps` up, no traceback/exception/critical in the first 4 minutes of
    logs, none of the 36 kept topics logged as "зник" (disappeared - the bridge's own liveness signal
    for a topic that no longer exists), and all 36 kept binding keys still present in the live
    `state.json`.

One correction to the owner's plan worth recording: the plan's classification (bindings'
`conversation_id` alone) would have deleted the majority of live task topics - see the card-file finding
above. The counts above are from the corrected classification, not the owner's original 852/46/57/14/43
figures, which were measured about 6 hours earlier the same day and had already moved with the rig's own
work (51 rooms were active at cleanup time).

## Why it keeps happening (root cause, for the refactor track)

**Not in scope for this task** - `devtools-stacks/oh-telegram/bridge.py` is owned by a refactor agent
working on it concurrently (per this session's own instructions); nothing below was edited, only read.

The bridge has two independent, unsynchronized places where "does this task have a topic" gets answered:

- The classic path: `/new`, `/use`, and the handover flow all go through `bind()`, which sets
  `bindings[key]['conversation_id']` and is genuinely careful about one-conversation-one-topic (it even
  removes a second binding to the same conversation - see the long comment above `bind()`).
- The panel-dispatch path: `room_topic_target()` creates a topic the first time a dispatched room needs
  one and remembers it in the room's *card* record, not in `bindings`. `bound_conversation_ids()` - the
  function multiple call sites use to check "has this conversation already got a topic" - only reads
  `bindings`, so it is blind to every topic created this way. A room that came in through the panel and
  later gets touched by any bind()-based path (a handover, an explicit `/use`, `/reload`) has no way to
  find its own already-existing topic through that check, and a new one gets made.

On top of that, `rename_topic()` swallows both a 429 and a connection reset by returning `False` with no
retry, and at least two callers (`/reload`, the handover opener) treat "couldn't confirm the existing
topic" as license to call `create_topic()` again rather than re-checking - each retry after one of those
9+5 logged failures this week is a plausible extra topic for a task that already had one.

## What the fix needs (not done here)

- One lookup `bound_conversation_ids()` (or its replacement) that is a bridge, not a bridge component of
  half the paths: it has to see card-recorded topics too, or every panel-dispatched task is invisible to
  duplicate-prevention.
- `rename_topic()` retrying transient failures (429 honouring `retry_after`, one retry on connection
  reset) before a caller is allowed to conclude the topic needs recreating.
- The handover/`/reload` paths reusing the task's existing topic (rename + clear, not delete + recreate)
  once the lookup above can actually find it.
- A closing/expiry policy: `closeForumTopic` when a task's goal record is marked done, delete after N
  days closed - so this cleanup does not need to be repeated by hand next quarter.

## Update 2026-10-03

Covered by rig-bridge-2026-10-03-every-conversation-opens-its-own-telegram-topic (done): one topic per task
(reviewers, heirs, re-dispatches), made once under a lock, and dead topics are dropped in one step. Left open
here: closing finished tasks' topics (closeForumTopic) and deleting them after N days, and the week-long
"topic count == task count" measurement. Not closed for that reason.

## Closed 2026-10-11 - duplicate of rig-bridge-2026-10-05-one-topic-per-task-through-one-function

The owner decision (a topic = a task) was built as rigcore.topics.topic_for (86a390d2 (archive: «fix: one Telegram topic per task, made once under a lock»), a35bff35 (archive: «fix: one Telegram topic per task, made once under a lock»), 11a27f3d (archive: «fix: one function decides a task's Telegram topic, every path asks it»), topic-merge migration, tests/test_one_telegram_topic_per_task.py, tests/test_one_topic_per_task_function.py). The 10-05 file follows this one and carries what is still open (closing a finished task's topic, the topic-count == task-count week, the panel's topic_links()).
