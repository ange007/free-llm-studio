---
id: rig-bridge-2026-09-14-unbind-loses-the-race-to-its-own-earlier-save
project: free-llm
source: measurement
severity: major
evidence:
  - "Found while building and live-verifying rig-bridge-64's revive_topic() (oh-telegram/bridge.py):
    a real, disposable Telegram topic was bound with a conversation_id, its topic deleted for real,
    then unbind(chat_id, thread) was called followed shortly by bind(chat_id, cid, thread=<new>,
    ...) for a different thread - the same two-call shape /reload already uses at bridge.py:12053-12055
    (`unbind(chat_id, thread); thread = create_topic(...); bind(chat_id, cid, thread=thread,
    named=True)`)."
  - "Measured live, inside the real container (`docker exec oh-telegram python3`, real state.json):
    the old binding, popped by unbind()'s bare `STATE['bindings'].pop(...)`, reappeared in STATE
    before the following bind() call finished - logged live as `тема: rb64-liv лишаю в
    -1004363991898:11203 (названа), нову не займаю` (bind()'s own duplicate-topic guard, keeping
    the *old*, supposedly-unbound topic over the new one)."
  - "Root cause read from save_state()/_merge_state() (bridge.py ~147-330): save_state() re-reads
    state.json under lock and merges it with the in-memory dict via `_merge_state(disk, st)`, whose
    bindings-section rule is 'a binding with a conversation beats one without'
    (`if not ours_one.get(\"conversation_id\") and val.get(\"conversation_id\"): mine[key] = val`).
    `ours_one = mine.get(key) or {}` makes a key unbind() just removed indistinguishable from a key
    that was merely never given a conversation_id - both read as `{}`. Since disk still holds the
    fuller (conversation_id-bearing) copy from unbind()'s own binding's last save, the very next
    save_state() call (the following bind()'s own write) hands the popped entry straight back into
    STATE before the function that called unbind() has finished."
  - "The fix already exists in this same file for exactly this failure shape: forget_key(st, section,
    key) (bridge.py ~205-209) pops the key *and* records it in `st['removed']`, which
    _apply_tombstones() (called last, inside _merge_state) strips back out of the merged result
    regardless of what disk still says - documented at prune_dead_topics()'s own call site
    (bridge.py ~3062-3070, citing rig-bridge-40) for the identical bug in a different function.
    unbind() itself (bridge.py ~11478) was never updated to use it."
  - "rig-bridge-64's own revive_topic() was written with forget_key() from the start once this was
    found, and passed live verification (real topic created, real topic deleted, real revive, real
    resend) specifically because it does not call unbind(). unbind() itself, and every one of its
    five other call sites (bridge.py:11906, 12053, 12761, 12925, 12933 - /reload among them), still
    uses the bare pop and is presumed to carry the same race whenever a save_state() call follows
    closely enough behind (no intervening refresh_state()/load_state() to refresh _DISK_SEEN)."
acceptance: "unbind() uses forget_key() (or an equivalent tombstoned removal) instead of a bare
  dict pop, and a live or offline reproduction shaped like this task's own evidence - bind a real or
  synthetic conversation to a topic, save, call unbind() immediately followed by a bind() to a
  different thread for the same conversation, inspect STATE afterward - shows the old binding stays
  gone rather than reappearing. /reload (bridge.py ~12045-12056), the caller most exposed to this
  since it does exactly this unbind-then-bind-elsewhere shape on every use, is exercised directly
  (a real or disposable topic, not a live task's own) and confirmed to end with exactly one binding
  for the conversation, not two."
generated_by: measurement
proposed_on: 2026-09-14
---

# `unbind()` can lose to a save its own earlier call already made

`save_state()`'s merge logic (`_merge_state()`) exists so that two processes writing `state.json` at
close to the same moment do not stomp each other - the comment at its own call site says "another
writer does not mix into ours". For the `bindings` section it applies one extra rule beyond the
generic "whoever wrote the key more recently wins": *a binding carrying a conversation always beats
one without*, so that a topic mid-creation (bound to a topic, not yet to a conversation) does not
lose its later, fuller entry to an earlier, thinner one written by a slower process.

That rule cannot tell "this key was intentionally deleted" apart from "this key was never given a
conversation". Both look identical to it: `mine.get(key) or {}`. So the very next `save_state()`
after a bare `.pop()` - if the key had a conversation on disk (which, for anything worth unbinding,
it did) - reads its own still-on-disk copy back in and treats it as "the fuller side", undoing the
removal before whichever function called `unbind()` even returns.

This exact shape - `unbind()` immediately followed by a `bind()` elsewhere for the same
conversation - is not hypothetical: it is `/reload`'s own documented way of recreating a topic
(`bridge.py` around line 12053), and it is what `rig-bridge-64`'s `revive_topic()` needed to do too.
It was measured live while building that fix: the old, supposedly-removed binding reappeared and won
out over the new one via `bind()`'s own duplicate-topic guard, silently discarding the revive. The
codebase already carries the correct fix for this failure shape - `forget_key()` plus the tombstone
`_apply_tombstones()` honours - applied to `prune_dead_topics()` for the identical reason
(`rig-bridge-40`, cited at its call site). `unbind()` itself was simply never brought in line with
it.

## Why this is not folded into rig-bridge-64

`rig-bridge-64` is about a dead topic never being noticed or repaired; this is a pre-existing,
narrower defect in the shared state-merge machinery, uncovered as a side effect while proving that
task's own fix and worked around there by not calling `unbind()` at all. Read the actual blast
radius before fixing - `/reload` and four other call sites use `unbind()` today and none of them
were audited here for how exposed each one actually is (the race needs a save_state() to land
between the pop and the next save; some callers may have more time between the two than others).

## What "closed" means

`unbind()` itself uses `forget_key()`. A reproduction - live or offline against a real state.json
and the real `save_state()`/`_merge_state()`, not a mocked one - shows a binding removed by
`unbind()` stays removed even when a `bind()` for the same conversation follows immediately after.
`/reload` specifically is re-verified end to end (its own unbind-then-recreate-then-bind sequence,
against a disposable topic) since it is the one shipped caller doing exactly the shape that
exposed this.

## Closed

`unbind()` (`bridge.py:11511-11520`) now calls `forget_key(STATE, "bindings", bkey(chat_id,
thread))` instead of `STATE["bindings"].pop(...)`, the same way `prune_dead_topics()`
(`rig-bridge-40`) and `revive_topic()` (`rig-bridge-64`) already do. No caller relies on
`unbind()`'s return value (it never returned anything meaningful - the old code didn't return the
popped entry either) or on any other side effect `forget_key()` doesn't also provide, so all five
call sites (`bridge.py:11946, 12093, 12801, 12965, 12973`, plus `revive_topic()`'s own manual
`forget_key()` call which is unaffected) keep their existing contract.

Verified with an offline reproduction against the *real* `bind()`/`unbind()`/`save_state()`/
`_merge_state()`/`forget_key()`/`_apply_tombstones()` from the patched `bridge.py`, imported live
and run against a real temp `state.json` on disk (no mocking of the merge/tombstone machinery):

1. Reproduced the bug itself first, on the pre-fix shape (a bare `.pop()` on `STATE["bindings"]`
   followed by `save_state()`): a binding carrying a `conversation_id`, popped from `STATE` and then
   saved, came back into `STATE` *within that same `save_state()` call* - confirming the exact
   mechanism the evidence describes (disk still holds the fuller, conversation_id-bearing copy from
   the binding's last save; `_merge_state()`'s "a binding with a conversation beats one without" rule
   can't tell that apart from a key that simply never got one, and hands it straight back).
2. Same scenario through the fixed `unbind()`: the binding stayed gone from `STATE` and from disk,
   and disk carried the `"removed": {"bindings:<key>": <timestamp>}` tombstone.
3. The `/reload` shape itself - `unbind(chat_id, old_thread)` immediately followed by
   `bind(chat_id, cid, thread=new_thread, named=True)` for the same conversation, exactly as
   `bridge.py:12093-12095` does - ended with exactly one binding for the conversation (the new
   thread's), not two, and the old thread's key did not reappear.

All three checks passed. Syntax re-checked with `ast.parse()` on the full, edited 712 189-byte
file after the change (it parses clean). This closes the follow-up `rig-bridge-40` itself named and
left open: "`unbind()` - every explicit unbind, including `/sync`'s own dead-topic path" carries the
identical bug and "is the same fix as this one."
