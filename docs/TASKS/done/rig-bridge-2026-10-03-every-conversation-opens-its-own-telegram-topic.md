---
id: rig-bridge-2026-10-03-every-conversation-opens-its-own-telegram-topic
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-10-03: rooms keep being created in Telegram - dozens if not hundreds of topics, most with almost no
    messages."
  - "oh-telegram log, last 72 h: 72 lines 'gate: <cid8>: its own topic now' for 28 distinct conversations, up to 4 per
    conversation (6d2a7c25, 59845d05, 0d2935bd, 81db992a, 88034336, be0b6c22, ff106025 x4 each). They include
    reviewer and side conversations with no goal record (fbe41d35: 'немає запису цілі?'). bindings in state.json: 95."
  - "126 x 'telegram editForumTopic -> 400 TOPIC_ID_INVALID' in the same 72 h: the bridge keeps editing topics that no
    longer exist."
  - "2026-09-29 the owner decided 'room topics = tasks: one topic per task, delete duplicates and everything extra';
    920 of 956 bindings were deleted then (0b14be9 (archive: «file: one Telegram topic per task, not per attempt/reviewer/handover»)), but the code path that opens a topic per conversation was not
    changed (rig-bridge-2026-09-29-a-task-gets-many-telegram-topics, still open)."
acceptance: "(1) find every code path that creates a forum topic (grep createForumTopic / 'its own topic now') and why
  the gate opens one per conversation, and why the same cid gets it up to 4 times; (2) one topic per TASK: a new room,
  a reviewer, a heir or a clean round for the same task posts into the task's existing topic; side conversations with
  no task (reviewers without a goal record, probes) open no topic at all; (3) a topic is created at most once per task
  (idempotent under concurrent passes) and is reused across re-dispatches; (4) editForumTopic on a deleted topic
  drops the binding once instead of retrying (126 x TOPIC_ID_INVALID); (5) a one-off cleanup lists empty or duplicate
  topics of the last week (dry run first, then the owner approves deletion); (6) tests for 2-4; after install, 24 h
  of logs show no 'its own topic now' for a task that already has a topic."
generated_by: owner
proposed_on: 2026-10-03
---

# Every conversation opens its own Telegram topic

The owner asked for one topic per task. The bridge still opens one per conversation, including reviewers and side
rooms, sometimes several times for the same one, so Telegram fills with near-empty topics.

## Outcome (2026-10-03)

**Paths that create a forum topic.** (1) `rigcore.notify.room_topic_target` via `conv_target` - the majority
path, a panel-dispatched room's first notice; the topic lived only in that conversation's card. (2) `/new`
(`bridge.py` ~7661, user-driven, binds the topic). (3) `/next` handover (~2894, user-driven). (4) `/reload`
(deletes and recreates the user's own topic). (5) `revive_topic` (recreates a topic that died, for a bound
cid). Only (1) is automatic; (2)-(5) stay as they are - each is an explicit owner action or repairs one
bound topic.

**Why one cid got up to 4 topics.** `room_topic_target` read the card, saw no topic, and created one with no
lock between the check and the write. `conv_target` is called from several threads and from goal-watch in the
same second (the log shows the 2-4 lines inside one second for 6d2a7c25, 0d2935bd, ff106025, ...), so each
caller saw "none" and made its own. The same keying by conversation (not task) made every re-dispatch and every
reviewer without a goal record (`fbe41d35`) a new topic.

**Fix.** `rigcore.records`: `task_key(cid)` (resolves review_of/inherit_of to the root; key = the record's
`task`, else `room:<cid>`, else None = side conversation), `task-topics.json` registry (`task_topic`,
`topic_set`), `topic_lock()` (RLock + flock, so bridge and goal-watch share it), `topic_forget`.
`notify.room_topic_target` checks and creates under that lock, reuses a topic found in the registry, in the
conversation's card, or in a sibling attempt's card (and registers it), and returns the notify destination for
a conversation with no task. `say_plain` and `rename_topic` (bridge.py) drop a topic that answers
TOPIC_ID_INVALID from bindings, registry and cards in one step.

**Finding on (4).** The 126 `TOPIC_ID_INVALID` lines were 126 distinct threads, each dropped once - the prune
sweep after the 2026-09-29 and later deletions - so the sweep itself did not loop. The real gaps were: a
topic found dead by `rename_topic` kept its binding, and a dead topic known only through a card (361 of them
are card-only) was never forgotten, so sends to it kept failing. Both are fixed.

**Tests.** `tests/test_one_telegram_topic_per_task.py`, 5 tests: reviewer/heir/re-dispatch share one topic,
6 concurrent passes make one, a goal-less conversation makes none, a sibling's card topic is reused, a dead
topic is dropped once and re-made once. All 5 fail on 25a4579 (archive: «fix: goal-watch stops overwriting the record, the guard stops asking…»), all 5 pass now; full tier 1 on 109 green.

**Cleanup dry run (acceptance 5), nothing deleted.** `rig/topic-cleanup-20260929.py inventory` on 109: 95
bindings, 41 tasks, 41 keep, 53 delete candidates (29 duplicates of a task's topic, 18 with no conversation, 5
with no goal record, 1 untitled). Card-only topics: 361, of which 273 belong to conversations with no goal
record; 50 tasks hold 38 topics beyond one per task. "Empty" topics cannot be measured without reading each
topic through the Telegram API; not done. Deletion needs the owner's approval.

**Install.** `devtools-stacks/rig-core/install --ref <sha on origin/main>` for rigcore, then write
`devtools-stacks/oh-telegram/bridge.py` in place on 109 (`cat`, not `os.replace`) and `docker restart
oh-telegram`. After 24 h: no `its own topic now` for a task that already has a topic.
