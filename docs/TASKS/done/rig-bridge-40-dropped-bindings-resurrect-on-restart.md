---
id: rig-bridge-40-dropped-bindings-resurrect-on-restart
project: free-llm
source: measurement
severity: minor
evidence:
  - "Found while proving `rig-bridge-38`'s fix, pre-existing and unrelated to that change - confirmed by
    reading the old code's behaviour directly: `topic 10765 зник` fired under the code as it stood *before*
    tonight's merge fix, at 10:16:45, and the same binding was still present at 11:43 - i.e. this bug predates
    and is independent of `rig-bridge-38`."
  - "The two call sites that drop a binding (the `topic_alive` sweep, and the duplicate-binding sweep) remove
    the key with a plain `pop` followed by `save_state` - they do not call `forget_key`, which is the function
    that actually records a tombstone."
  - "`_merge_state`'s own rule - 'a binding with a conversation carries more than one without' - then treats
    the removed key as a binding-with-no-conversation that lost to a fuller version still on disk, and restores
    it from the file the very next merge. The deletion is undone by the same save that was supposed to persist
    it."
  - "Both named sites confirmed in the current code before changing anything, 2026-09-13: `prune_dead_topics()`
    does `STATE[\"bindings\"].pop(key, None)` then `save_state(STATE)`, and `prune_duplicate_bindings()` does
    `rows.pop(key, None)` then `save_state(STATE)`. Both run at start-up, from `main()`, which is why a restart
    is the repro as well as the test."
  - "Standing evidence on the live rig at the start of the pass: `topic 10765 зник — привʼязку прибрано` in the
    bridge's own log at 04:57:44, 04:59:28, 10:04:00, 10:16:45, 11:38:55, 11:43:41 and 11:57:05 - seven starts,
    seven removals - with `bindings[\"-1004363991898:10765\"]` still in `data/state.json` after the last of them,
    together with 10762 and 10773, which were swept on the same passes. `removed` was empty: not one of those
    seven deletions had left a mark."
  - "Reproduced under control on LXC 109 with the unpatched code, so the two sweeps could be told apart. Two
    bindings planted on one idle conversation at thread ids that do not exist in Telegram (999001, 999002).
    One restart, four removals logged - `привʼязку прибрано як дубль: -1004363991898:999001` (13:09:52),
    `topic 999002 зник` and `topic 999001 зник` (13:09:53), and `topic 999002 зник під час надсилання`
    (13:10:09, a third bare-`pop` site) - and both keys still PRESENT in `state.json` afterwards, with `removed`
    still holding nothing about them."
  - "Fixed in `devtools-stacks/oh-telegram/bridge.py` and deployed to `/opt/stacks/oh-telegram/bridge.py` on
    LXC 109 by `rig/bridge-a-dropped-binding-stays-dropped.py` (`ast.parse` before install, `fsync` +
    `os.replace`, `.bak-a-dropped-binding-stays-dropped` beside the live file, second run reports `nothing to
    write`). Repo mirror and live file are byte-identical afterwards: md5 `cbf7afec3119abe5c24399b7a99162ce`
    on both."
  - "`rig-bridge-38` composes with it as hoped, checked in the code rather than assumed: `_apply_tombstones()`
    runs last inside `_merge_state()` on the writing side, and `refresh_state()` consults `_buried_keys()` on
    the reading side, so a `forget_key()` mark is honoured by both halves of the merge for `TOMBSTONE_TTL`."
  - "Verified live, same two planted bindings, patched code. One restart: `привʼязку прибрано як дубль:
    -1004363991898:999001` and `topic 999002 зник` fired once each (13:10:55), both keys `gone` from
    `state.json`, and `removed` now carried `bindings:-1004363991898:999001` and `...:999002`. A second real
    restart: no removal fired at all - there was nothing left to remove - and both keys were still gone.
    `docker ps` = `Up`, the bridge logged its own start line normally."
  - "Not changed, and each for its own measured reason. `bind()`'s duplicate removal keeps its bare `pop`: its
    own comment records that a tombstone was tried there and taken back out, because two processes agreeing
    about the same conversation buried each other's bindings and left it with no topic at all - that is a race
    between two writers, while the two sweeps fixed here run once at start against a topic Telegram has
    confirmed gone or a duplicate whose conversation keeps its newer binding. `unbind()` and the
    `зник під час надсилання` path at the send site are the same bare-`pop` shape and are recorded in the
    follow-up rather than swept in silently."
acceptance: "a binding removed by the topic-alive sweep or the duplicate sweep stays removed across a bridge
  restart - proven by removing one of each kind, restarting the bridge, and confirming neither reappears,
  using the same tombstone mechanism `forget_key` already provides for other deletions."
generated_by: measurement
---

# Two sweeps drop a binding without telling `_merge_state` it's gone

`rig-bridge-38`'s fix widened `_merge_state()` to merge every `MERGE_SECTIONS` entry and to honour tombstones
so a widened merge can't resurrect a real deletion. That fix is correct for what it was built for. Found
alongside it, not caused by it: two existing call sites already remove a binding by `pop`-ing it and calling
`save_state()` directly, without going through `forget_key()` - the one function that actually leaves a
tombstone `_merge_state` can recognise. Every restart, `_merge_state`'s own "fuller wins" rule then treats that
gap as an older, thinner record losing to whatever the file still remembers, and puts the binding back.

## What to check

Find both call sites (`topic_alive`'s sweep, the duplicate-binding sweep - both named in tonight's
investigation) and change them to call `forget_key()` instead of a bare `pop` + `save_state`, the same
tombstone path every other intentional deletion in the bridge already uses.

## Verification

Remove one binding via each sweep, restart the bridge, and confirm neither is back - the exact repro this
investigation already ran informally while proving `rig-bridge-38`. A real restart is the test; a merge that
looks right on paper but isn't exercised across a restart hasn't actually been checked.

## What was done (2026-09-13, LXC 109)

Two edits, one idea: `forget_key(STATE, "bindings", key)` in place of the bare `pop` in `prune_dead_topics()`
and in `prune_duplicate_bindings()`. Nothing else moved - both still call `save_state()` in the same place,
under the same lock, and log the same line.

Before and after on the same two planted bindings, one per sweep:

| | duplicate sweep (`999001`) | topic-alive sweep (`999002`) |
| --- | --- | --- |
| unpatched, after restart | logged removed, **PRESENT** in `state.json` | logged removed twice, **PRESENT** |
| patched, after restart | logged removed, **gone**, tombstoned | logged removed, **gone**, tombstoned |
| patched, after a second restart | nothing to remove, still gone | nothing to remove, still gone |

The third column of the unpatched row is the whole bug in one line: `topic 999002 зник` fired from the
start-up sweep at 13:09:53 and again from the send-time path at 13:10:09, sixteen seconds later, on a binding
that had just been "removed" twice.

## Left for a follow-up, not swept in here

Three more sites remove a binding with a bare `pop` + `save_state` and will resurrect it the same way:

* `unbind()` - every explicit unbind, including `/sync`'s own dead-topic path;
* the `зник під час надсилання` handler at the send site, which drops a binding when Telegram answers that
  the topic is gone (it fired in this very repro, at 13:10:09);
* the duplicate removal inside `bind()` - this one **deliberately** keeps its `pop`, and its comment says why.

The first two are the same fix as this one. They are named here rather than changed because this task's
acceptance names two sweeps and its proof exercises those two; a third and fourth site swept in unmeasured
would have been exactly the kind of claim this rig keeps having to re-check.

One property of the mechanism worth writing down, since nothing in the code says it: a tombstone also blocks
the key from being **re-added** for `TOMBSTONE_TTL` (600 s) - `_apply_tombstones()` pops it out of the merged
result whether it was resurrected or freshly written, and nothing clears a mark on re-add. That is harmless
for both sweeps fixed here (a topic Telegram reports gone will not be bound again, and a duplicate's
conversation keeps its newer topic), and it is the reason `bind()` was left alone.
