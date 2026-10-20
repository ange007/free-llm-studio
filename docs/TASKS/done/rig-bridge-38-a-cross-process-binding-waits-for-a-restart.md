---
id: rig-bridge-38-a-cross-process-binding-waits-for-a-restart
project: free-llm
source: measurement
severity: minor
evidence:
  - "Found live, adjacent to `rig-bridge-37`'s proof, not sought out: a binding written into
    `/opt/stacks/oh-telegram/data/state.json` by another process was not picked up by the running bridge.
    `refresh_state()` logged no `стан: підхопив` line, `last_ts` never advanced, and the room's messages were
    not relayed until the bridge was restarted - after which the same binding was polled immediately, with no
    other change."
  - "`refresh_state()`'s own docstring states that cross-process bindings are supposed to merge in without a
    restart - this is a real gap against its own stated contract, not a misunderstanding of intended behaviour."
  - "`rig-bridge-37`'s live proof (room `f559c51f`, topic 10995) was taken after the restart, on a binding the
    bridge genuinely owned by that point - so that proof stands on its own, and does not depend on this bug
    being present or absent."
acceptance: "a binding written to state.json by a process other than the running bridge is picked up (or
  explicitly refused with a logged reason) within refresh_state()'s normal polling interval, without requiring
  a restart - proven by writing a binding externally while the bridge is running and observing it relay a
  message without any restart in between."
generated_by: measurement
---

# `refresh_state()` promises cross-process merges and does not do them

The bridge's own `refresh_state()` is documented to merge bindings written by another process into its live
state without a restart. Measured live tonight: it does not. A binding written externally sat unpicked-up -
no `стан: підхопив` log line, `last_ts` unmoved, the room's own messages unrelayed - until the bridge was
restarted, at which point the identical binding was polled immediately with nothing else different.

## What to check before fixing anything

Read `refresh_state()` in full and find where its merge logic actually diverges from its docstring's promise -
likely one of: a cache keyed on process start time rather than a real freshness check, a comparison that
never matches an externally-written record's shape, or a code path that reads `state.json` but never actually
merges what it finds into the in-memory structure the poll loop consults. Reproduce first (write a binding
externally, confirm the bridge does not pick it up without a restart) before changing anything, the same
discipline `rig-bridge-37` used for its own root cause.

## Why this matters beyond tidiness

Any mechanism that writes a binding from outside the bridge process - a provisioning script, a panel action,
a future admin tool - currently only takes effect after someone thinks to restart `oh-telegram`. That is an
easy step to forget, and the failure mode (a real binding, silently not working) looks identical to a dozen
other bridge bugs already found tonight rather than announcing itself.

---

# Done - 2026-09-13

Patch: `rig/bridge-refresh-state-merges.py`. Installed live on 109, `oh-telegram` restarted once to load
it, healthy. Repo mirror `devtools-stacks/oh-telegram/bridge.py` is byte-identical to the live file
(`md5 a65bb302...`).

## Which of the three shapes it was, measured before anything was changed

Not the first one the task guessed at. `_STATE_SEEN` is a real mtime comparison, re-read every pass, and
a binding written under a key the bridge had never seen was picked up in **nine seconds**:

    11:31:00  probe: wrote binding -1004363991898:11025 -> f559c51f (last_ts 2026-09-13T10:00:00)
    11:31:09  bridge: стан: підхопив 1 записів, зроблених іншим процесом
    11:31:25  probe: last_ts now 2026-09-13T10:17:43  <- events fetched and relayed, no restart

It is the other two, and they compound into the symptom that was reported.

**Shape 2 - the comparison never matches a real external record.** `if key not in ours` was the whole of
the binding merge, so only *insertions* were taken. The ordinary way a room reaches a topic from outside
is not an insertion: the bridge already holds the topic's binding, because the bridge made the topic, and
the other process writes the conversation into the binding that is already there. That is an update, and
it was dropped in silence. Measured on the same key, once the bridge held it:

    11:33:15  probe: set -1004363991898:11025 last_ts=2026-09-13T10:00:00, topic_name=ЗОВНІШНЯ-ЗМІНА-38
    11:35:09  bridge log for the whole window: empty. No `стан: підхопив`, last_ts unmoved on our side,
              nothing relayed - the task's three symptoms, exactly as reported
    11:37:46  the bridge's next save_state wrote its own copy back over the file:
              last_ts 2026-09-13T10:17:43, topic_name "rig-bridge-38 зовнішня привязка"

So the external write was not merely ignored. Ninety seconds later it was **gone from the file**, with
nothing in any log to say a write had been lost.

**Shape 3 - the file is read whole and two sections are merged, and the reading is what destroys the
rest.** `refresh_state()` merged `bindings` and `paired`. It got them from `load_state()`, which reads the
whole document and whose documented side effect is to refresh `_DISK_SEEN` - the snapshot `_merge_state()`
consults when saving to tell somebody else's addition from our own deletion:

    known = set((base.get(section) or {}).keys())
    if key not in mine and key not in known:      # <- an addition. Otherwise: our deletion, drop it.

The other six `MERGE_SECTIONS` were therefore read into a local variable, discarded, and then **deleted**
by our next save, because the snapshot now claimed we had seen them and kept nothing. Measured on the same
file the same evening:

    11:36:22  probe: task_views["rb38-probe-key"] written from outside
    11:37:46  after one refresh_state pass and one save: task_views["rb38-probe-key"] -> None

## The fix

`refresh_state()` now merges every section in `MERGE_SECTIONS` on the same rule `_merge_state()` already
applies when saving, so the reading half and the writing half of one merge agree instead of fighting; and a
binding we already hold is merged **field by field** rather than replaced.

Field by field is the point, and the old docstring's caution is kept rather than thrown away: the bindings
we hold carry live event cursors, and taking the file's older `last_ts` wholesale is precisely the "replay
the history into the chat" the merge exists to avoid - the 11:33 probe above set `last_ts` backwards, and a
naive fix would have re-sent seventeen minutes of a room's output. So ours wins wherever we hold a value;
theirs is taken only where we hold nothing. The single exception is the case this task is about: a topic of
ours with no conversation in it, and a conversation written into it from outside - then the room *and* its
cursor both come from them, because ours is about nothing. That is the same exception `_merge_state()`
already makes on the saving side, not a new policy. Tombstones are honoured, so widening the merge cannot
resurrect a key somebody deleted a minute ago.

## Acceptance, live, with no restart anywhere in the test

Bridge started 11:43:39, `RestartCount 0`; the whole test below ran inside that one uptime.

    11:44:43  probe: created topic 11032 "rig-bridge-38 приймання"
    11:44:45  probe: wrote, from outside, a binding with NO conversation (the shape the bridge itself
              makes for a topic it has just created) plus a task_views["rb38-survives"] key
    11:44:56  bridge: стан: підхопив 2 записів, зроблених іншим процесом
              <- two, not one: the old code would have taken the binding and then erased the other key
    11:45:42  probe: wrote the room into that existing binding - conversation_id f559c51f,
              last_ts 2026-09-13T10:00:00. This is the exact update that produced no log line at all
              before the fix.
    11:45:47  bridge: стан: підхопив 1 записів, зроблених іншим процесом      (five seconds later)
    11:45:48  bridge relayed: last_ts advanced 10:00:00 -> 2026-09-13T10:17:43.390094, i.e. the room's
              events were fetched and posted into topic 11032. Marker messages bracketing the test were
              11033 (before) and 11036 (after) - the ids between them are the relayed messages.
    11:47:19  task_views["rb38-survives"] still on disk after the bridge had saved the file.

The acceptance criterion asked for a binding written to `state.json` by a process other than the running
bridge to be picked up within `refresh_state()`'s normal polling interval, without a restart, proven by
observing it relay a message. Nine and five seconds, against a `POLL_SECONDS` of 20.

Test artifacts were removed the way the bridge's own deletion contract asks: the topics were deleted and
the keys removed with tombstones, not by editing them out from under a running process.

## Left alone deliberately

Sections outside `MERGE_SECTIONS` - `host_health`, `announced_conversations`, `pairing_until` - are still
taken wholesale from our copy by `save_state`, so an external write to one of those is still lost. That is
a `_merge_state()` question rather than a `refresh_state()` one, it was not measured tonight, and widening
a proven fix into an unproven one is how the first of these two bugs got written.
