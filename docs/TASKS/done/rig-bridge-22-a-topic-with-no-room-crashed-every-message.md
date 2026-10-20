---
id: rig-bridge-22-a-topic-with-no-room-crashed-every-message
project: free-llm
source: owner-report
severity: critical
evidence:
  - "owner, live tonight: all chats broken after a command, bot replies 'Впало на обробці команди. Дивись логи містка.'"
  - "bridge container log: `handler failed: Traceback ... File bridge.py line 11504, in handle: cid = b[\"conversation_id\"] KeyError: 'conversation_id'` - three occurrences at 21:01:18, 21:01:34, 21:06:27, all identical"
  - "measured on the live state file: 3 of 12 bindings had no `conversation_id` - two named after real, known rooms (`kontrl-tariff-34-benefits-not-editable`, `foundation-test-11-inverted-coverage`), one a stage-only 'continue with clean context' stub with no room ever attached"
  - "root cause read from the code: `set_topic_label()` (bridge.py ~2860) writes a binding with only `topic_name` - never `conversation_id` - and `create_topic()` calls it immediately after creating the Telegram topic, before any conversation is necessarily bound. Any caller that creates a topic and does not immediately complete a real `bind()` afterward leaves that binding permanently half-built: truthy (so the existing `if not b:` guard does not catch it), and the very next message in that topic throws"
acceptance: "a binding with a topic_name and no conversation_id gives the user a real, actionable message instead of crashing; the three broken bindings measured tonight are repaired (two reattached to their real rooms, one cleared for a fresh /new); the fix is proven live, not just read"
generated_by: owner-report
---

# Every message in three real Telegram topics crashed, and the cause is a gap between two functions

`create_topic()` names a topic and remembers its label; nothing about that guarantees a room ever gets
bound to it. Whatever caller relies on both happening together - almost certainly the panel's own dispatch
path, since two of the three broken topics are named after real dispatched tasks - can fail or race between
the two steps, and when it does, the topic is left in a state `handle()` had no way to describe: not empty
(`if not b:` doesn't fire), not complete either.

## Fixed

**The crash site** (`bridge.py`, in `handle()`): a binding missing `conversation_id` now gets
`"Ця тема створена, але жодної розмови до неї не привʼязано. /new <задача>, щоб почати, або /use <id>,
якщо розмова вже існує."` instead of an unhandled `KeyError`.

**The three live bindings**, repaired by matching against rooms this rig already knows about:

```
-1004363991898:10711  kontrl-tariff-34-benefits-not-editable   -> conversation_id a4f69e5c-7b9c-4036-...
-1004363991898:10741  foundation-test-11-inverted-coverage     -> conversation_id fcca452d-ac46-4ddd-...
-1004363991898:10588  "продовжити цю ж задачу з чистим контекстом" (stage stub, no real room) -> cleared
```

**Proven live**, after a real container restart (not inferred from the source):

```
md5 outside container == md5 inside container   (the bind mount picked up the patched file)
bindings: 12 -> 11 (the cleared stub)
missing conversation_id: 3 -> 0
container logs since restart: clean - no "handler failed", normal polling activity only
```

## Not yet done - the actual race, one layer up

This fixes the symptom (a crash) and the three known instances, but not why a topic can be created without
its conversation ever getting bound. The likely source is the panel's `dispatch_task` path creating a
Telegram topic and a room in two steps that can fail independently - worth its own look, matching the
pattern `rig-canvas-19` already found in the worktree-isolation mechanism: infrastructure that assumes two
things happen together without anything that enforces it. Left for whoever picks up the native-migration
work, since Phase 3's webhook-based event delivery changes this exact path anyway.
