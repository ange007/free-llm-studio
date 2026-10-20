---
id: rig-bridge-2026-10-05-one-topic-per-task-through-one-function
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-10-05: room b76e8411 (poster-gen-01) had its topic ending ..338 while its merge card sat in ..443. Measured on 109
    (state.json bindings 141, task-topics.json 82, cards 439): the room had THREE topics - the registry's (443, where the card
    goes), the predecessor's binding (880, where events and user text go) and its own card file's (338) - and its reviewer a
    fourth (293). The migration survey counts 56 tasks holding topics, 22 of them with more than one live topic."
  - "oh-telegram log 2026-10-04 17:23 onward: every continuation logs 'топік: <cid8> успадкувала тему N від <cid8>' followed by
    'топік: bind() got an unexpected keyword argument thread', then 'gate: <cid8>: its own topic now' (645a601b, d6ecd06f,
    c60ff195, 0660cc0f, 9c4681cb, f255c7df). rigcore/dispatch.py called `_legacy.bind(home, cid, thread=..)`; `_legacy`
    defines its own `bind(g)` (records bridge.py's globals), so `__getattr__` never reached the bridge's `bind`. The heir was
    never bound, its `inherit_of` was never written (the write sat after the failing call), and its first notice made it a
    task of its own (`room:<cid>`) with a topic of its own."
  - "The 19 distinct live extra topics made after the 2026-10-03 fix (installed 20:55) belong to 18 heirs and 1 reviewer; none to a
    first attempt. 82 more live extras (holders) were made before it, one per conversation."
  - "A reviewer's `review_of` was written after the canvas had created and started the room (reviewer.py), a resolver's
    `conflict_of` was never followed by `task_key`, and `/new`, `/next` and project creation made a topic themselves AND let
    `start_conversation` make a second one that nothing was bound to."
acceptance: "(1) one function, rigcore.topics.topic_for(key, candidates, make), decides a task's topic and every path that posts or
  creates a topic goes through it (notify.topic_target); (2) heirs, rounds, reviewers, resolvers reuse the task's topic and a
  new task gets one, made once; (3) a task with several recorded topics keeps the oldest live one and records the others as
  aliases that still resolve; (4) rig/topic-merge-20261005.py merges the existing duplicates (dry run, --apply, backups,
  idempotent) and deletes nothing in the chat; (5) tests for the function, for each path and for the b76e8411 replay;
  after install, 24 h of logs show no 'its own topic now' for a task that already has a topic and no 'bind() got an unexpected'."
generated_by: owner-request
proposed_on: 2026-10-05
---

# One topic per task, decided by one function

Follows `rig-bridge-2026-09-29-a-task-gets-many-telegram-topics` (owner decision: a topic = a task) and
`rig-bridge-2026-10-03-every-conversation-opens-its-own-telegram-topic` (the registry). Those made the registry; this
closes the paths that still bypassed it.

## What changed

- `rigcore/topics.py` (layer 1, host-safe, no provider or project names): `topic_for`, `topic_register`, `topic_adopt`,
  `topic_canonical`, `topic_resolve` (alias -> task's topic), `topic_dead` (the oldest alias takes over), `topic_merge_plan`
  (pure, for the migration), the registry lock. The registry keeps `{chat, thread, name, at, aliases}` per task key.
- `notify.topic_target(cid, name, make)` is the one entry for runtime: task key (reviewer, heir, resolver and `task_of` all
  resolve to the root) -> `topics.topic_for` -> registry, else topics its conversations already have (cards, bindings; the
  oldest wins), else `make` once. A conversation whose card still names another topic is healed: the old one becomes an alias.
  `room_topic_target` and `conv_target` are thin wrappers; `notify.topic_note` records a topic a person chose.
- `dispatch.start_conversation`: new `of=` (the room it serves) is written into the new room's record BEFORE the canvas creates
  it; the topic block asks `topic_target` and binds through `_legacy.lookup("bind")` (the shim's `bind` shadowed the bridge's);
  `topic_by_caller=True` for /new, /next and project creation, which make their own topic. Reviewer and resolver pass `of=`.
- `handover`: when the predecessor's binding is not on the task's topic, `records.move_binding` moves it there and the old
  topic becomes an alias. `bind()` records the topic it binds (`topic_note`); `/sync`, `/use` and `revive_topic` reuse the
  task's topic (`task_topic_or_new`); `/reload` and the dead-topic sweep call `topic_forget`; a message or button from an
  alias topic with no binding of its own is handled in the task's topic (`inbound_thread`).
- Removed from `records`: `task_topic`, `topic_set`, `topic_lock`, `topics_load`, `topics_path` (replaced by the above).

## Migration

`rig/topic-merge-20261005.py` (see its docstring): dry run by default; `--apply` rewrites the registry and the cards (safe while
the bridge runs); `--apply --bindings` also moves state.json bindings and needs the bridge stopped. Backups go to
`<data>/backups/topic-merge-<stamp>/`. It has no Telegram client. The owner decides which Telegram topics to delete; its dry run
lists them (aliases after the merge, topics of conversations with no task, bindings with no conversation).

## Install order

1. `devtools-stacks/rig-core/install --ref <sha on origin/main>` (rigcore + bridge.py together; restarts oh-telegram, and
   review-server because `topics` is host-safe).
2. `rig/topic-merge-20261005.py` dry run, read it, then `--apply` (registry and cards).
3. Optional, when the owner wants the relay in the kept topic too: stop oh-telegram, `--apply --bindings`, start it.
4. After 24 h: grep the log for `its own topic now` on a task that has a topic, and for `bind() got an unexpected`.

## Still open

Closing a finished task's topic (`closeForumTopic`) and deleting it after N days; the week-long "topic count == task count"
measurement; the panel's `topic_links()` reads bindings only and so shows no topic for a room that has none of its own.

## Closed 2026-10-13 (triage): done

Evidence: 11a27f3d (archive: «fix: one function decides a task's Telegram topic, every path asks it») rigcore/topics.py:139 topic_for; live "bind() got" 0 in 24h; "still open" items (close/delete topics, measurement) not done

Verifier condition: live 24 h shows `bind() got` = 0, but `its own topic now` appears 16 times; the sampled ones were stage tasks and dead-topic re-binds (legitimate), but it was not proven that none was a task that already had a topic. Check this before relying on the close. Open leftovers (not acceptance items): close/delete topics, measurement.
