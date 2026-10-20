# One door for Telegram (design, 2026-10-11, revised after independent review)

Status: revised design. Stages 1, 2, 3, 4 and 6 are built (section 9 says exactly what each changed; stage 4 in rig-notify only);
stage 5 is not. Claims about
code were read at the checkout the design was written on; numbers marked (analysis) come from the 2026-10-10 analysis
and have not been re-measured here (stage 0 re-measures them).

Review: go-with-changes. Every change it required is in this text; the ones that changed the shape of the design are
listed in section 11 so a reader of the first draft can see what moved.

## 1. Problem

Rig messages land in the group's General instead of the right forum topic, and the senders are many.

Measured (analysis, 2026-10-10):
- `room-outcome-audit` alone sent 384 room-scoped notices to General in one day. The other host scripts
  (`rig-autodispatch`, `review-server`, `canvas-lane-follow`, `site-watch`, `model-watch-notify`, `stack-update`,
  the `rig-*` guards) go the same way.
- 9 rooms of two tasks with live topics spoke into General on 2026-10-08. Cause A (a lineage parent with no record
  made `task_key` lose the task) is already fixed.

Read in the code:
- B. `rig-notify` knows no topics. `destination()` = panel `notify_chat` (unset) else the first `-` group entry in
  `TG_ALLOWED_CHATS` with no thread = General. Its own `_send_one` posts straight to `api.telegram.org`.
- C. The quiet-hours digest goes to `gate_destination()` (= `notify_chat` else `main_chat()`, no thread) in `gate_flush`
  and to every chat in rig-notify's `flush_queue`. During quiet hours `room_topic_target` sets `make=None`, so the
  topic is never created and the room falls to `room_topic_target -> gate_destination()`, which is the General route.
- D. `conv_target` returns `(main_chat(), None)` on any exception; a thread-less binding returns that binding's own chat
  (a private chat, which has no threads - correct); every other fallback is `room_topic_target -> gate_destination()`.
  `say_conv` then prefixes `[cid8]` and posts to General. `stall_say` falls back to `say_all` (General).
  `say_plain` handled a deleted topic but nothing handled TOPIC_CLOSED (no `reopenForumTopic` anywhere). Files
  (`send_document`, `send_file_to_chat`, `send_photo`) and `sendRichMessage` bypassed `tg()` and never revived a
  topic. `drain_outbox` (defined near bridge.py:2227) sent an unclaimed file to General on purpose.
- E. No single send function. Thread-setting code is duplicated in notify.py (`say_kb`, `card_note`, gate flush,
  `say_plain`) and bridge.py (~10 places). Further raw HTTP senders: `rig-mirror-drift` (curl) and
  `panel/settings.py messenger_test`. Notice rows did not record where they went.
- F. The bridge listens on 8099 inside the docker network only (`hook_server`, `X-Bridge-Token`, no route for messages).
  It sees `/canvas` read-write (the registry `task-topics.json` lives in its snapshot directory, the outbox in
  `/canvas`) and `/var/lib/rig` READ-ONLY (`oh-telegram/compose.yaml`). It therefore cannot write the panel settings
  or rig-notify's notices file. 104 and the hypervisor see none of the bridge's files; a carrier
  (`litellm-usage-push`, every 15 min) moves their `notices.jsonl` to 109 and carries the panel settings
  (`settings.json`) back out.

## 2. The single entry point

The bridge already has the choke point: `tg()` (pacing, the notice gate, 429 retry, chat migration). The door IS
`tg()`; it is not a new module and not a new `Transport`:

- Every send method goes through it: `sendMessage`, `sendPhoto`, `sendDocument`, `sendRichMessage`. A file is
  `tg(method, files={field: (name, path_or_bytes)}, ...)`, opened afresh for each attempt, so a retry into a revived
  topic sends the file again.
- `tg()` refuses a send into a forum chat that names no topic (that is its General) unless `general=True` or the call
  is the telegram loop's own reply to a person (`_GATE["reply"]`); the refusal is an answer
  (`{"ok": False, "no_topic": True}`) and a recorded row, never an exception and never a quiet fall into General.
- `tg()` handles a closed or deleted topic for every method (section 4).
- `tg()` records what the send did beside its notice row (section 7).

What is added around it lives in `rigcore/notify.py` (layer 3, the module that already owns the speaker functions and
the `Transport` seam): `gate_destination()` (where about-the-rig messages go), `rig_thread(chat)` (the rig topic, made
once), `gate_receipt()`, and the wrappers `say*`, `card_note`, `say_conv`, `say_all`, which are thin. The registry key
`RIG_KEY` lives in `rigcore/topics.py` (layer 1) so the panel can read it without importing `notify`. `Transport` gains
one method, `is_forum(chat)`. There is no `door.py`: nothing needs a layer between `tg()` and the wrappers, and a
module that stdlib hosts could not import would not be the door for them anyway.

Hosts without `rigcore` (104, the hypervisor, VM 105 - `rig/state-backup-apphost.py` embeds a frozen rig-notify there)
never import any of this. `rig-notify` stays a stdlib script and the one sender for every host script; what it needs
to know (where the rig topic is) reaches it as a panel setting, section 3.

Enforced by a test (stage 1): no file outside an allowlist names `api.telegram.org` or `message_thread_id`. The
allowlist holds a per-file line cap; each later stage deletes an entry or lowers a cap, and nothing may add one
(`tests/test_one_door_for_telegram.py`).

## 3. Destination resolution

| Message about | Resolves to | Where |
|---|---|---|
| a task / a room | the task's registered topic: `topics.topic_for(task_key(cid))`; else its cards/bindings (oldest); else made once | the bridge (owns `task-topics.json`) |
| a conversation with no task record (a side conversation) | its card's topic if it has one, else the rig topic, text prefixed `[cid8]` | the bridge |
| the rig itself (guards, digest, stall with no room, `say_all`, an unclaimed outbox file) | the rig topic | the bridge; any host through `rig_topic` |
| a person who wrote in General | General (the reply exemption) | the telegram loop |

The rig topic:
- Key `rig:topic` in `task-topics.json` (`topics.RIG_KEY`), written by the bridge the first time anything asks for it
  (`rig_thread`, which uses `topics.topic_for` - the same registry lock, the same dead-topic handling, the same "made at
  most once for however many askers"). The bridge also asks once at startup, so it exists before the first message needs it.
- A chat with no topics has no rig topic and needs none: the destination is the bare chat. In a forum a destination with
  no thread is a refusal (section 2), never General. If the topic cannot be made (the bot is not an admin with Manage
  Topics) the destination is `(chat, None)`, the send is refused and recorded as `no-topic`, and the failed make is not
  retried for 10 minutes.
- The bridge cannot write `/var/lib/rig`, so the PANEL copies it: every 15 minutes (`profile_sweep_loop`)
  `rig_topic_sync()` writes `rig_topic = "chat:thread"` into the settings registry (registry key `rig_topic`, not
  hand-edited). The existing carrier takes `settings.json` to the other hosts on its next run.
- `rig-notify` (every host) reads `rig_topic` in `destination()`. With it set the notice goes there. With it unset and
  the destination a forum chat (asked of Telegram once an hour per chat, cached in `forum.json`), the notice is NOT sent
  bare: it waits in rig-notify's existing `queue.json` and flushes, as one digest, when `rig_topic` arrives. A chat with
  no topics is sent bare as before. A critical notice waits too in that one window (before the first bridge start plus
  two carrier runs); the alternative was General.
- No "carry to 109 and resend", no second path: the only thing that crosses hosts is a setting.

`notify_chat` (the owner's override): `chat:thread` is respected as written. A thread-less `notify_chat` that is a forum
chat means "the rig topic there" (`gate_destination` and `rig-notify` both apply it); if the rig topic lives in another
chat, the send is refused and recorded. The panel's list of choices labels a bare group "(General)"; an owner who picks it
now gets the rig topic of that chat, and the label should be reworded when the panel is next touched.

Room/task-scoped messages from host scripts (`rig-notify --room CID` / `--task KEY`) are stage 3 and need the registry,
so they exist only on 109:
- `rig-notify` writes one JSON file `{id, text, dest:{scope,id}, kind, severity, at}` (tmp + rename, mode 0644, owner
  root) into `/root/.openhands-canvas/notify-spool/`, the directory the bridge already shares as `/canvas` read-write.
  The bridge drains it in the same loop as the outbox (`drain_outbox`), sends through `tg()`, and moves the file aside.
- Bounded: at most 200 files and 512 KB. Past that the oldest fold into one line per destination ("N older notices for
  this task were dropped") and the spool is not grown. A file older than 1 h with no drain is reported once, to the rig
  topic. Sends are paced by `_tg_pace`; a drain pass sends at most 10 files.
- Outcomes go to the bridge's own `notify-spool/outcomes.jsonl` (id, outcome, chat, thread, message id; trimmed to its
  newest 512 KB), NOT into rig-notify's notice rows: the bridge cannot reach rig-notify's notices file (not mounted), and
  two writers to one file need a lock that does not exist across them. rig-notify's next run (`--flush`, every 15 min,
  and on every call) reads `outcomes.jsonl` and appends the matching outcome line to its own file, which it owns.
- On 104, the hypervisor and VM 105 a `--room/--task` flag is not an error: they know no rooms, so the notice goes to the
  rig topic with its subject in front of the text (built that way in stage 3; the first draft said exit 2).

## 4. Dead, closed and missing topics

`tg()` classifies the answer once, for every send method, files included:

| Answer | Action |
|---|---|
| ok | done; `gate_receipt` records chat, thread, message id |
| 429 | wait `retry_after` (<= 60 s), retry (twice) |
| migrate_to_chat_id | `migrate_chat`, retry once |
| TOPIC_CLOSED | the bridge closes topics itself (a finished task, `/close`, a duplicate binding), so a closed topic is normal. Rule: if the message is `info` (the bridge's own mirrored chatter: what the card already says) it is recorded for the panel only (`closed`), the topic stays closed. Otherwise (a warning, or a room's live relay - a room that is relaying is not finished) `reopenForumTopic` once and send. A refused reopen is `closed` in the row |
| thread not found / TOPIC_DELETED / TOPIC_ID_INVALID | forget the topic, `revive_topic` (the task's oldest live alias, else one new topic), retry once; later sends aimed at the old thread follow through a small map. The rig topic is made anew by `rig_thread` instead. Nothing to revive: `failed`, row says why |
| chat not found / bot kicked / forbidden | `failed`, no fallback chat |
| a forum chat and no thread | `no-topic`, refused before the call (section 2) |

Net: General is reached only with `general=True`, or by a reply to a person who wrote there. `conv_target`'s
`except -> main_chat()` branch is gone (an exception is `(None, None)` and `say_conv` records `failed`); `say_plain`'s
own dead-topic code is gone (`tg()` owns it).

## 5. Quiet hours and digest, per destination

The held list (`held-notices.json`, the bridge) and rig-notify's `queue.json` stay TWO stores: they live in different
processes on different hosts and there is no file both can write. What changes (stage 5) is what each digest says and
where it goes:
- items carry the symbolic destination (`task:KEY`, `rig`), not a resolved chat, so a task's topic is resolved - and
  made, if needed - at flush time outside quiet hours; that removes the quiet-hours `make=None`.
- one digest per destination ("Held during quiet hours (3)" in the task's topic; the rig items in the rig topic).
- Critical severity still goes through in quiet hours; `silent` for relay traffic is unchanged; a failed digest puts the
  items back. Stage 1 already sends both digests (`gate_flush`, rig-notify `flush_queue`) to the rig topic, not General.
- Both queues are bounded: rig-notify's `queue.json` keeps its newest 200 and folds the overflow into one counted line
  (done in stage 1, because it now also holds notices waiting for the rig topic); its flush is paced (1.1 s between
  messages). The bridge's held list is already capped at 300.

## 6. Dedup and fold: one notice per event (stage 4)

The 384/day must shrink, not move. Measured: `room-outcome-audit` calls `--no-hold`, so its Telegram leg has no repeat
control; the file leg already folds per `(host, dedup)` for 24 h (`merge_or_append`, with `repeats`/`last_at`).

Rules:
1. Fold key = `(destination, kind)` where `kind` is the caller's per-subject string (`room-outcome-audit` already passes a
   per-subject kind at its call sites). The first occurrence sends. A repeat inside `REPEAT_MERGE_WINDOW` (24 h) does
   NOT send: it is counted on the row (`repeats`, `last_at`). No edit-in-place of the Telegram message: an edit does not
   notify, so a count that grows in a message nobody re-reads is a silent loss of information.
2. Fold applies to NOTICES only. A room's relay and the owner's replies (the telegram loop's own thread,
   `_GATE["reply"]`, and relay traffic with no gate category) are exempt from the gate and from the fold - they are
   conversation, not events.
3. Severity and push are two things. `gate_severity` marks `say_conv`, `card_note` and `send_card` as `info`: that is the
   panel's unread-badge tier (`NOTICE_TIER`), it is NOT a decision not to push, and this design does not make `info`
   mean "never to Telegram". If the owner wants a push policy it is a separate setting, not a reading of severity.
4. Which notices file holds the fold state: each source folds in its own file. Bridge-origin notices
   (`bridge/...` kinds) fold in `notices-bridge.jsonl` (`_fs.path_lock`, as `gate_record` does); host-script notices fold
   in rig-notify's own notices file (`merge_or_append`, its own lock). The two never share a row (different `kind`
   namespaces), so there is no cross-process lock and none is invented.
5. rig-notify's separate repeat machinery (`recent()`, `hold_kind()`, `kinds.json`, `rollback_kind()`) is deleted in the
   stage that makes the fold carry it; `critical_due` folds into rule 1 with severity critical re-sending after its hour.

Target: one task shows at most one message per event class per 24 h in its topic; a day of `room-outcome-audit` produces
(distinct task x class pairs) messages, not 384. Stage 0 measures that number before anything is built.

## 7. Notice rows record where they went (stage 1)

`gate_receipt()` (called from `tg()` after every send) appends one line per notice id: `telegram` (`sent`, `no-topic`,
`closed`, `failed`), `detail`, `chat`, `thread`, `message_id`. A send with a notice row gets its line whether it arrived
or not; a send with no row (a room's relay, a file) is recorded only when it did not arrive, at most once per
(outcome, chat, thread) per 10 minutes, as its own row. The panel folds those fields onto the row
(`notice_rows`). rig-notify's own outcome line carries `chat`, `thread`, `message_ids` the same way. Live check, over any
hour: rows with `chat` set and `thread` empty for a forum chat should be zero, and `no-topic` rows show every send the
door refused.

## 8. Migration list

| Sender today | After | Deleted |
|---|---|---|
| `bridge.send_document/send_file_to_chat/send_photo/send_rich_table` | `tg(..., files=...)` | the four raw `requests.post` bodies and their own 429/thread handling (stage 1) |
| `drain_outbox` unclaimed files, `stall_say` fallback, `budget_watch`, `announce_orphans`, `say_all`, the quiet-hours digest | the rig topic via `gate_destination()` | `outbox_target` and its topic probe, the `say_all` fallback in `stall_say` (stage 1) |
| `conv_target`, `room_topic_target` | rig topic for a conversation with no task topic; exception = `(None, None)` | `conv_target`'s `except -> main_chat()` (stage 1) |
| `say_plain` dead-topic branch | `tg()` | the branch and `_revive` (stage 1) |
| `notify.say*`/`card_note`/gate flush and bridge per-site thread blocks | unchanged wrappers; their `message_thread_id` lines are the stage 2 deletions | the duplicates (stage 2) |
| `rig-notify` (all hosts) | stays the stdlib sender; reads `rig_topic`; holds for a forum with none | stage 4/6: `recent`, `hold_kind`, `rollback_kind`, `kinds.json` once the fold carries them |
| `room-outcome-audit` `tell()` | `rig-notify --room CID --kind <task>/<class>` (stage 3) | nothing in the script |
| `rig-autodispatch`, `review-server`, `canvas-lane-follow`, `canvas-watch`, `sk-worktree-rooms` room-scoped messages | `--room/--task` (stage 3) | - |
| `site-watch`, `model-watch-notify`, `stack-update.sh`, `rig-*` guards, unit-failed | unchanged calls; rig scope = the rig topic with no code change (stage 1) | - |
| `rig-mirror-drift` curl, `panel/settings.py messenger_test`, `rig/messenger.py` | `rig-notify` (stage 2; built) | their raw HTTP (deleted; `rig/messenger.py` was a dead pre-move splice fragment, deleted whole) |
| panel `notify_chat` | owner override; thread-less in a forum = the rig topic there | - |
| new setting `rig_topic` | written by the panel from the bridge's registry | - |

## 9. Staged rollout (each step deployable alone)

0. Measure (read-only). From the notices files: the 384 by `tell()` call site and distinct (task, class) pairs; every
   process that posts to Telegram. Output: the fold-key table and the baseline. No code change.
1. BUILT. The door, the rig topic and the rule, in one stage because the refusal needs somewhere to send:
   - `bridge.tg()` (`_tg_post`, `_no_general`, `_topic_answer`, `gate_receipt`): the forum/no-thread refusal, 429 and
     migrate, closed and deleted topics, receipts; files and `sendRichMessage` go through it; `is_forum` is cached 1 h.
   - `rigcore.notify`: `rig_thread`, `gate_destination` (rig topic), `rig_pair`, `is_rig_place`, `gate_receipt`,
     `Transport.is_forum`; `conv_target`/`say_conv`/`say_all`/`say_plain` re-pointed; `topics.RIG_KEY`.
   - bridge: `stall_say`, `drain_outbox` (no `outbox_target`), `announce_orphans`, `budget_watch` speak in the rig topic;
     `ensure_topic` treats the rig topic like General (it is not a place to work in); the rig topic is made at startup.
   - `rig_topic` setting, `rig_topic_sync` in the panel's 15-minute sweep, receipt fields folded by `notice_rows`.
   - `rig-notify`: `rig_topic`, the forum hold, the bounded and paced queue, `chat`/`thread` in its outcome line.
   - the repo test (section 2) with its allowlist.
2. BUILT. The last direct senders and the per-site thread blocks:
   - `bridge.tg(..., thread=)` sets `message_thread_id` (so do the topic-management calls); the 11 per-site `if thread: params[...]`
     blocks in `bridge.py` and `notify.py` (`Transport.api(..., thread=)`) are gone. Allowlist: `bridge.py` 27 -> 13 (the door itself and
     inbound reads), `notify.py` 7 -> 1 (the receipt).
   - `rig-mirror-drift`: its `curl` fallback and `chat()` are deleted; `tell()` calls `rig-notify --source rig-mirror-drift` with
     no chat (the rig topic), then ntfy. Entry removed.
   - `panel/settings.py messenger_test`: runs `rig-notify --self-test --json --to CHAT` (a bare chat that is the rig forum becomes the
     rig topic) and reports its message id or its refusal. Entry removed.
   - `rig/messenger.py`: not a sender in use - a pre-move splice fragment (`install.py` says nothing applies; the panel code is
     in `rigcore/panel/settings.py`). Deleted; entry removed.
   - Stays allowlisted: `rig-notify` (3 lines) and `rig/state-backup-apphost.py` (its embedded copy), the stdlib hosts' sender;
     `rig/topic-cleanup-20260929.py` (3 lines): a one-off that deletes topics (not a sender), whose output is the input of
     `topic-merge-20261005.py` and is cited by a proposed task. Kept as a record.
3. BUILT. Spool + drain; `rig-notify --room/--task`; the room-scoped scripts pass them:
   - `rig-notify`: `--room CID` / `--task KEY` (`dest`), `spool_put` (bounded: 200 files / 512 KB, overflow folded into one
     line per destination, merged with an earlier such line), `spool_ready` (the bridge's state directory exists: 109),
     `import_outcomes` (copies the bridge's outcome lines onto the rows; `spool-seen.json` holds the newest `at`).
     Without the bridge (104, hypervisor, 105) the flags are NOT a usage error: the notice goes to the rig topic,
     text prefixed `[cid8]` / `[task]`. `--to` bypasses the spool; quiet hours queue the labelled text as before.
   - `rigcore.notify`: `spool_say` (a room via `conv_target`, a task via its registered topic, else the rig topic with a
     label; no second notice row, no second gate; the notice's severity rides to `tg()` so `info` never reopens a closed
     topic), `drain_spool` (<= 10 files per pass, a refusal retried every 60 s for 1 h, then given up: outcome `failed` /
     `no-topic` and the rig topic told how many). A settled file is DELETED after its outcome line is written (nothing is
     "moved aside": the outcome line is the record, and a moved-aside folder would be one more thing to bound).
     `outcomes.jsonl` keeps its newest 2000 lines. `say_plain` returns the last answer. `bridge.py`: `SPOOL` and one call in
     the loop beside `drain_outbox`.
   - callers: `room-outcome-audit` (`tell(..., room=cid)` at 14 single-room sites; no shared default kind for them),
     `rig-autodispatch` (`room=` / `task=`, 8 sites), `review-server` out-of-steps, `canvas-lane-follow` auto-resume.
     `canvas-watch` and `sk-worktree-rooms` have no single room or task and stay as they are.
4. BUILT in rig-notify, NOT in the bridge's own gate. Fold: the first occurrence of (destination, kind) is sent; a repeat
   inside 24 h of that FIRST occurrence is counted on its row (`repeats`, `last_at`) and not sent. The window runs from the
   first occurrence, not the last (a sliding window would tell a problem that repeats every few minutes never again). A row
   whose last outcome is `failed` / `no-topic` is not folded into. `--urgent` and `--self-test` skip the fold. Deleted:
   `recent()`, `hold_kind()`, `rollback_kind()`, `sent.json`, `kinds.json`, `REPEAT_*`; `--no-hold` is ignored (other
   callers still pass it; harmless). Kept: `critical_due` / `critical.json` (a critical notice's own hourly rule, with its
   tests): folding it into rule 1 would have made a persistent critical incident one panel row per hour. NOT done: the
   bridge gate's own fold (`notice_gate`, `notices-bridge.jsonl`) - bridge-origin notices are not the 384/day.
5. Quiet hours per destination (section 5).
6. BUILT (done as part of stage 2). Last senders: `rig-mirror-drift`, `messenger_test`, `rig/messenger.py`; `rig-notify`'s own
   HTTP stays (stdlib hosts) with its allowlist cap.

Tests run only in the 109/105 slots, not locally (project rule).

## 10. Risks

- Missing Manage Topics right: the rig topic cannot be made, every about-the-rig message in a forum is refused and
  recorded as `no-topic` instead of landing in General - loud, visible in the panel, and the per-task topics need the
  same right already. Install precondition, not a fallback.
- The window before the rig topic exists on a host: its notices wait in `queue.json` (bounded) and flush when the carrier
  brings `rig_topic` (bridge start, then up to two 15-minute runs). Critical notices wait too.
- A new thread-less send site that is not a reply is refused and shows as `no-topic` rows; that is the intended failure
  mode, and the live check (hour of rows) finds the site.
- `info` chatter into a closed topic is dropped from Telegram (recorded for the panel): intended, the card has it.
- `rigcore` on 104/hypervisor is not needed: nothing in the door is imported there.
- Race on topic creation: covered by `registry_lock` (the rig topic uses `topic_for`).
- Large touch surface in `bridge.py` (10 k lines): stage 1 changes call sites behind unchanged wrapper names, so each
  later stage deletes code rather than moving it.

## 11. What the review changed in the first draft

`door.py`/`Transport` replaced by `tg()` and notify wrappers; old stages 2 (files) and 7 (receipts) merged into stage 1;
the rig topic moved into stage 1 (the refusal had nowhere to send before stage 4); the rig topic lives in the bridge's
registry and reaches other hosts as a panel setting (the bridge cannot write `/var/lib/rig`); outcomes of the spool go to
an outcome file, not into rig-notify's rows; "info never pushes" dropped; relay/reply exempt from gate and fold; TOPIC_CLOSED
gets an explicit rule; no `rigcore` import on stdlib hosts; every spool bounded and paced; thread-less `notify_chat` in a
forum validated; fold state named per notices file; fold = suppress + count, no edit-in-place; the repo test moved into
stage 1 with a shrinking allowlist.
