---
id: rig-bridge-64-a-room-whose-topic-died-never-says-so
project: free-llm
source: measurement
severity: major
evidence:
  - "Owner's own report, 2026-09-14: rooms known to exist (tracked, running) show no corresponding topic
    in Telegram. Confirmed live in the container logs: real `sendMessage -> {'error_code': 400,
    'description': 'Bad Request: message thread not found'}` at 13:01:40 and 13:10:09 (2026-09-13), and
    many `editForumTopic -> TOPIC_ID_INVALID`/`TOPIC_NOT_MODIFIED` failures across the whole day."
  - "say_plain() (bridge.py) already detects this: on a DEAD_TOPIC-matching error it pops the binding from
    STATE['bindings'] and logs 'topic %s зник під час надсилання - привʼязку прибрано' - confirmed for
    real topics 10762, 10773, 10765, 999001, 999002 on 2026-09-13. It does not create a new topic, and the
    message that triggered the discovery is simply never delivered."
  - "announce_orphans() is meant to be the safety net for exactly this - a conversation that exists but
    has nowhere to be seen - but its own 'is this ours' check (own.get('objective') or own.get('branch')
    or tags_now.get('branch') or tags_now.get('projects')) only asks whether the conversation is tracked
    work, never whether that work currently has a live binding to post into. Every properly dispatched
    room carries branch/project tags from creation (native worktree, this session's own work), so every
    room whose topic just died still satisfies this check and is skipped with 'наша задача, не оголошую' -
    confirmed live, this exact log line fires repeatedly for tracked rooms with no further investigation
    of whether their binding is still alive."
  - "Net effect: a room's only path back to visibility, after its topic dies, is some other, unrelated
    event happening to touch it and incidentally recreating a topic - not anything that treats the dead
    topic itself as the thing to fix. The gap between 'topic died' and 'something happened to notice and
    recreate one' is exactly the window the owner observed - a room silently invisible until, in their own
    words, 'after a sync' it reappeared."
acceptance: "a room whose topic has died is either given a fresh topic automatically the next time
  something tries to speak to it, or is surfaced by the orphan sweep as needing attention (not silently
  exempted for having tags) - proven by deliberately killing a real topic (delete it in Telegram) for a
  live tracked room and confirming the room becomes visible again within one orphan-sweep interval, with
  no manual /use needed."
generated_by: measurement
---

# Two mechanisms each assume the other one covers this

`say_plain()`'s dead-topic handling and `announce_orphans()`'s own-work exemption were each written
correctly for what they were checking, and the gap between them was never anyone's to close: the first
detects a topic dying but only cleans up, the second detects a conversation with no signal from the person
but treats "has tags" as proof it is accounted for, when what actually matters is "has tags AND a live
binding." A room can have both a goal record and a completely dead line to Telegram at the same time, and
today nothing distinguishes that from a room that is simply quiet because there is nothing to report yet.

## What to check before fixing

Read `say_plain()`'s dead-topic branch and `announce_orphans()`'s own-work check side by side. Decide
which side should close the gap - either `say_plain()` (or whatever calls it) creates a fresh topic and
re-binds the conversation the moment it discovers the old one is gone, rather than only cleaning up and
returning (this is probably the better fix: it restores visibility at the moment the problem is detected,
not on the next unrelated sweep) - or `announce_orphans()`'s exemption is narrowed to also require a live
binding (`bound_conversation_ids()` or a fresh check against `STATE['bindings']`) before skipping a room as
"ours", so a tag-carrying room with a dead binding still gets flagged rather than silently passed over.

Given the first is a repair at the point of failure and the second is a detector for whatever repair
missed, doing both is probably right - but read the actual call graph (who calls `say_plain`, whether it
has the context needed to create a topic there, versus the sweep's own cheaper position to check binding
liveness) before deciding where the primary fix belongs.

## What "closed" means

Reproduce the real failure rather than reason about it only: pick a live tracked room, delete its Telegram
topic directly (the same event today's incidents describe, whatever their real cause was), and confirm the
room becomes visible again - a new topic, or at minimum a clear orphan announcement - within one sweep
interval, with no `/use` or other manual step needed.

## Closed, 2026-09-14

Both mechanisms were changed, as the task's own read of the call graph expected - `say_plain()`'s repair
turned out to have enough context to do the whole job itself, and `announce_orphans()`'s exemption became
the safety net for whatever it misses.

**1. `say_plain()` (bridge.py) calls a new `revive_topic(chat_id, thread)` on `DEAD_TOPIC`, instead of only
popping the binding.** `revive_topic()` reads the dying binding's own entry *before* removing it -
`conversation_id`, `topic_name`, `named` - which is exactly enough context to act alone (no caller-level
change needed): `find_conversation()` for a title if the binding never had one of its own, `ensure_topic()`
to create the replacement (mirrors `/reload`'s own recreate-and-rebind, `bridge.py` ~12045-12056), `bind()`
to reattach the same conversation to the new thread, carrying `BINDING_PREFS` across by hand since `bind()`
only carries them from a *prior entry at the same key* and this is deliberately a new one. `say_plain()`
then resends the message that discovered the dead topic into the fresh one, so the room's visibility is
restored at the moment of detection - not on the next unrelated sweep. Bounded to one revive attempt per
top-level call (`_revive` parameter) so a topic that dies again immediately cannot recurse without bound.

**2. `announce_orphans()`'s "ours" exemption now also requires a live binding.** The tag check
(`objective`/`branch`/`projects`) is unchanged, but it no longer skips a room on tags alone - it also checks
`cid in bound_conversation_ids()`, read fresh at the point of the decision (not the sweep-tick's `known`
snapshot from the top of the function, which fix 1 could have already changed by the time this runs). A
tag-carrying room with no live binding now falls through to the same announcement a genuine orphan gets,
instead of being silently exempted forever.

**A defect found and fixed along the way, not a third named mechanism:** `revive_topic()`'s first version
called `unbind()` (its existing bare `STATE['bindings'].pop(...)`) before `bind()`-ing the new thread, and
this failed live, repeatably - the old, dead binding reappeared in `STATE` via `save_state()`'s own
"fuller wins" merge rule before the new bind finished, and `bind()`'s duplicate-topic guard then kept the
*old* topic over the new one, discarding the whole revive. Fixed by using `forget_key()` instead (the same
tombstone `prune_dead_topics()` already uses for the identical reason, `rig-bridge-40`). `unbind()` itself
was left as it was - out of this task's scope - and the general defect (five other call sites use the same
bare pop, `/reload` among them) is filed separately:
`docs/TASKS/proposed/rig-bridge-2026-09-14-unbind-loses-the-race-to-its-own-earlier-save.md`.

### Verification

**Offline, against the real merge machinery (no mocks on `save_state`/`forget_key`/`_merge_state`):**
imported the patched `bridge.py` standalone (its `if __name__ == "__main__"` guard means nothing starts)
with `STATE_PATH` pointing at a real temp `state.json` seeded with one binding, so `_DISK_SEEN` starts
consistent with disk exactly as a real process's does. Monkeypatched only `tg()` (to simulate a
`DEAD_TOPIC` response then a successful send), `find_conversation()`, and the network-backed pieces of
`announce_orphans()` (`all_conversations`, `oh_get`, `recall_goal`, `allowed_chats`, `ask_deadlines`,
`host_watch`, `say_kb`). Three checks, all passing: (1) `say_plain()` on a dead topic creates a new real
binding under a new thread, the old key is gone, and the triggering message is resent into the new thread;
(2) a conversation carrying tags but no binding is no longer silently exempted by `announce_orphans()` - it
reaches the same `say_kb()` announcement a genuine orphan gets; (3) a regression guard - a tagged
conversation that *is* still bound stays quiet, unchanged from before.

**Live, on the real rig (LXC 109, real Telegram, real `state.json`), the four real in-flight rooms
(`01638acd`, `6f21908a`, `93547f2e`, `2151c8b0`) never touched:** installed via the rig's own patch-script
convention (`rig/.a-room-whose-topic-died-never-says-so.py`, idempotent, `ast.parse`-checked,
`.bak-`-backed, mode preserved), restarted `oh-telegram` via `docker compose restart`, confirmed a clean
startup (no tracebacks) and the four real bindings unchanged in `state.json` afterward. Then, inside the
running container (`docker exec oh-telegram python3`, importing `bridge.py` as a module - its own
`__main__` guard means the server/poll loop never starts, matching how `rig-bridge-62`'s own live
verification worked): created a real, disposable Telegram topic in the same allowed group, bound it to a
synthetic conversation id, confirmed it alive with a real `sendMessage`, **deleted it for real** via the
Bot API (`deleteForumTopic`, `ok: true`), then called the real, patched `say_plain()` on that now-dead
thread. Live log: `topic 11208 зник під час надсилання — перестворено як 11210`. `STATE['bindings']`
afterward: the old key (`...11208`) gone, a new key (`...11210`) carrying the same synthetic conversation
id; a follow-up `sendMessage` into thread `11210` returned `ok: true`, confirming the revived topic actually
receives messages. Both test topics deleted and the synthetic binding removed (via `forget_key()`, not a
bare pop, for the reason explained above) afterward; a final restart showed a clean startup and the
original five bindings (four real rooms plus the group's own placeholder), byte-identical to before the
test.

`announce_orphans()`'s fix was not separately re-verified live beyond the offline check above: reproducing
it live would mean a real tracked room's topic dying with nothing else touching it before the sweep runs,
which is harder to construct safely against the real rig than the direct-call reproduction already run
offline against the same, unmodified, patched function. The offline check exercises the exact patched code,
including the fresh `bound_conversation_ids()` read, with real (unmocked) `recall_goal`-shaped inputs; a
future pass could still add a live version of it.

The repo's own mirror (`devtools-stacks/oh-telegram/bridge.py`) was updated to match the live file exactly
(`md5sum` identical) with the same patch script.
