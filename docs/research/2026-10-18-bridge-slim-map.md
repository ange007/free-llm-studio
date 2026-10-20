# bridge.py slim map (2026-10-18, slice 1)

`devtools-stacks/oh-telegram/bridge.py` was 10,614 lines / 488 KB on branch `installed` (32ef1a32 (archive: «Merge branch 'fix/paced-is-not-spent' into ship/pc»)). Measured with `ast` on
CT 109: 218 top-level defs = 7,912 lines, 2,056 blank lines, 1,044 comment-only lines, ~500 lines of constants. Design:
`2026-09-29-rig-core-module-design.md` (steps 14-18 are the ones this slice starts on).

## What the file was made of

| part | lines | state |
|---|---|---|
| thin wrappers over rigcore | 0 | none left: moved names reach the bridge only through `from rigcore.X import *` and `moves.json` forwarding, never through a wrapper def |
| dead (no caller in bridge, rigcore, host scripts, tests) | 6 names, ~60 lines | `card_answered`, `resend_card`, `CARD_ANSWERS`, `LEFT_WORK_JUNK`, `TEST_GREEN`, `TEST_RED`, `_THINK`, `_SHOT_SEEN` - deleted. Only historical `rig/.*.py` patch scripts name two of them |
| cards / supervise / decide (design steps 14-16) | ~1,700 as defs | moved in this slice, see below |
| constants read only by rigcore modules through `_legacy.` | 21 names | moved to the module that reads them in this slice |
| orphan comment blocks and blank runs left behind by earlier moves | 1,799 blank + 24 comment lines outside any def | deleted / collapsed |
| Telegram adapter (design `telegram`: 106 fn) | 4,065 as defs | stays (step 17) |
| events loop (design `loop`: 10 fn) | 815 | stays (step 18) |

## Done in this slice (`refactor/bridge-slim-1`)

| module | content | lines |
|---|---|---|
| `rigcore/cards.py` | card facts, buttons, footer, send, resolve, drive, `say_verdict`, `VERDICT_HUMAN` | 380 |
| `rigcore/supervise/nudges.py` | `nudge_*`, language rule, hints, event readers | 1,046 |
| `rigcore/supervise/stall.py` | stall and loop watch, revive, recovery, reviewer and host watch, `report_finished` | 837 |
| `rigcore/decide.py` | auto-merge pass, merge question, card buttons, `take_reviews` | 889 |
| constants into `gate/{validate,tests,hygiene}`, `merge/{policy,finish}`, `review/reviewer`, `handover`, `preview`, `findings`, `common/config` | 21 names read only through `_legacy.`, plus `_CARD_TICK` and `VERDICT_NONE` | - |

Result: bridge.py 10,614 -> 6,202 lines. `_legacy.` references in rigcore 57 -> 17 (ratchet lowered). Every new module is under the
1,200-line soft limit (largest: `supervise/nudges.py`, 1,046). Moved with `rig/rigcore-move`; `rigcore-move-check`
differs only on functions whose bare names were qualified to their owners or whose moved text changed an alias
(`stall_say` now reads bindings through `records.bindings_matching`, as `test_only_records_reaches_state_bindings_directly`
requires).

## What stays in bridge.py (6,202 lines)

- `handle` 1,236 lines (one function: every command and plain message), `handle_callback` 658, `events_loop` 514,
  `announce_orphans` 140, `render` 121, `telegram_loop` 86; 103 Telegram-adapter defs in all.
- ~1,040 lines outside any def: Telegram constants and tables, the `_legacy`/forwarding scaffold, the star re-exports.

## Proposed next slices

1. **Telegram transport and topics** (step 17a): `tg`, `_tg_post`, `md_to_html` family, `send_document`, `TelegramTransport`,
   topics (`ensure_topic`, `create_topic`, `bind`, `unbind`, `arm_conversation`). Removes the last 15 `_legacy.` references.
2. **Stream, tools and ask/kb** (step 17b): `render`, `stream_*`, `tools_*`, `progress_*`, `ask_*`, `kb_*`, `offer_*`.
3. **`handle` into a command table** (step 17c): 1,236 lines in one function become one function per command in
   `telegram/commands.py`, `handle_callback` (658) the same in `telegram/callbacks.py`. The size is the problem, not the place.
4. **`events_loop` phases** (step 18): 514 lines into named phase functions in `rigcore/loop.py`; then bridge.py is an entry point.
5. **Move tool writes layout**: `rig/rigcore-move` glues defs together (no blank lines) in every module it creates; fix it in
   `_movelib` and normalise the existing modules once (whitespace only, AST-equal), filed as a task.

# Slice 2 (2026-10-18, `refactor/bridge-slim-2`): the Telegram adapter leaves bridge.py

bridge.py 6,202 -> 1,178 lines (slice 1 + 2: 10,614 -> 1,178). `_legacy.` references in rigcore 17 -> 4 (ratchet lowered): two are
`_legacy.tg` in `rigcore/preview.py`, which another branch was editing, and two are the word in a `notify.py` docstring. Every new module is
under the 1,200-line soft limit (largest: `telegram/callbacks.py`, 841).

| module | content | lines |
|---|---|---|
| `telegram/transport.py` | `tg` and its helpers, markdown to HTML, table and file senders, `TelegramTransport` (registers itself at import) | 527 |
| `telegram/topics.py` | topics (`ensure_topic`, `create_topic`, `topic_alive`, `revive_topic`, sweeps), `bind`/`unbind`, the command menu | 477 |
| `telegram/stream.py` | `render`, the answer placeholder, the tool/progress card, the task list, the history dump | 494 |
| `telegram/ask.py` | asks, keyboards (`kb_*`), the project picker, the permission prompt, the retry offer | 669 |
| `telegram/media.py` | screenshots, outbox, inbox, voice, `/shot`'s browser session | 322 |
| `telegram/access.py` | who may act: pairing, allowed users, privileged commands and buttons | 126 |
| `telegram/commands.py` (+ `_room`, `_settings`, `_view`) | `handle`, the table, `relay_message`, 38 `cmd_<word>` functions | 441 + 542 + 313 + 306 |
| `telegram/callbacks.py` | `handle_callback`, `Tap`, 25 `cb_<data>` functions, two ordered tables | 841 |
| `telegram/poller.py` | `telegram_loop`, `announce_orphans` | 278 |
| `records.py` (+4 accessors), `supervise/nudges.py` (`revert_escalation`), `dispatch.py` (`arm_conversation`), `common/text.py` (`FENCE`) | small moves | - |

How the `_legacy.` references went: the modules above `notify` (dispatch, supervise, review, decide) now reach the adapter only through
`notify.transport()`, which gained `can_manage_topics`, `create_topic`, `ensure_topic`, `bind`, `kb_retry`, `tools_apply`, `tools_forget`
and `panel_answers_ask` (`api` and `offer_retry` were there). `arm_conversation` and `revert_escalation` never talked to Telegram and moved to
dispatch and supervise. The binding table is read and written through `records.binding_rows`, `put_binding`, `discard_binding` and
`binding_for_update`, never as `STATE["bindings"]`.

`handle` (1,236 lines) and `handle_callback` (658) were split by script, not by hand, and the result checked by AST: every branch body equals
the function that replaced it. The one added statement is `tap.thread = thread` in the project picker (the old `toast` was a closure over a
thread that branch rebinds). Found on the way, not changed (behaviour identical): the `/cancel` branch in `relay_message` can never run, so
`/cancel` during the new-project prompt answers "unknown command" (task filed).

Deleted: `REVIEWER_BRIEF` (no reader), the orphan comment blocks left by earlier moves (their evidence is in `docs/TASKS/done`), the unread
imports `base64` and `hashlib`. Pins changed on purpose: `tests/bridge-global-names.json` loses those three names; the door allowlist in
`tests/test_one_door_for_telegram.py` moves the bridge's `message_thread_id` lines to the modules that hold them.

## What stays in bridge.py (1,178 lines)

`events_loop` 514, `adopt_rooms` 82 (with `supervised_rooms`), `hook_server` 71 and `hook_touch`/`wake_watcher`, `main` 63, `poll_backoff` 25,
`auto_merge_loop`, the forwarding scaffold (`_rigcore_load_moves` and the star re-exports, ~200 lines) and about 15 constants and tables.

## Next slices

1. **`events_loop` phases** (step 18): 514 lines into named phase functions in `rigcore/loop.py`, with `adopt_rooms`, `supervised_rooms`,
   `hook_server`, `hook_touch`, `wake_watcher`, `auto_merge_loop`, `poll_backoff`, `main`; then bridge.py is the entry point.
2. **The two `_legacy.tg` in `preview.py`** become `notify.transport().api(...)` once the branch editing that file has landed (ratchet 4 -> 2).
3. **Split `review/reviewer.py`** (1,901 lines) so the layout pass can reach it; then the layout pass over `preview.py`, `gateway.py` and
   `panel/*` (the list is `UNNORMALISED` in `tests/test_rigcore_layout.py`).
4. **The scaffold**: the star re-exports and `moves.json` forwarding exist for old-style test stubs; deleting them is step 19.

# Slice 3 (2026-10-18, `refactor/bridge-slim-3`): the events loop leaves bridge.py

bridge.py 1,178 -> 177 lines (slice 1 + 2 + 3: 10,614 -> 177). `_legacy.` references in rigcore 4 -> 0 (ratchet at 0). `rigcore/loop.py` is 945 lines.

| module | content | lines |
|---|---|---|
| `loop.py` | `events_loop` as `_fast_passes`, the webhook wait, `_slow_passes`, `_poll_bindings`; one binding's turn is 13 named phases over a `_Poll`; `adopt_rooms`, `supervised_rooms`, `hook_server`, `hook_touch`, `wake_watcher`, `poll_backoff`, `auto_merge_loop`, `start_work_loops`, `main` | 945 |

How it was split: the 23 names moved with `rig/rigcore-move` (the 514-line `events_loop` stayed one function until the move was committed), then the
function was cut into phases by hand. Every pass keeps its own guard (`_guard` is the `try/except Exception: log(label, ...)` they all were); a
pass that had no guard still has none, so it still ends the cycle and the `finally` still clears the in-flight set. The new text was checked against
the old by running both with the same stubs over 58 scenarios (a finished, running, idle, stuck and failed turn, chat topics and rooms, every guard
raising, every unguarded call raising, a 404 on the event read three ways): 3,544 calls with their arguments, the log lines, the saved cursor, the
in-flight set and the next-poll keys are identical. The harness needs the old source and was not kept; `tests/test_rigcore_loop_phases.py` keeps
the order one finished turn walks, the guard format and the two failure rules.

Deleted on purpose (no reader anywhere): `TIER_HINTS`, `_TIER_RE` (and its loop variables) and `lanes._tier_pattern` (277 word stems that the
tier decision stopped using long ago), the bridge's own import of `maybe_sweep_parked_rooms`. `records.binding_entry` is new: the loop read
`STATE["bindings"]` directly, which only `records` may.

The two `_legacy.tg` in `preview.py` are `notify.transport().api(...)`, the 13 unread `from rigcore import _legacy` imports are gone and the
`_legacy.` count is 0. `rigcore/_legacy.py` and the bridge's `bind(globals())` stay for now: the move tool, its tests and `test_panel_dispatch_without_bridge`
use them, and nothing in rigcore reads through them.

Bug found in slice 2 and fixed here: `/cancel` during the new-project prompt (`commands.handle` now lets it through to `relay_message` while the
topic awaits `new_project`; `tests/test_cancel_during_the_new_project_prompt.py`).

## Step 19, what could go and what could not

The readers of the bridge namespace were counted, not assumed: 198 test files load the bridge, plus `goal-watch.py`, `conv-retire.py` and
`mcp-health.py` (each loads `/app/bridge.py`). For every star re-export the names it brings were looked up in all of those (as `.name` or as a quoted name).
Three modules had no reader at all (`telegram/commands_view`, `commands_settings`, `commands_room`: 35 names) and three had one or two
(`callbacks`: `handle_callback`, `inbound_thread`; `commands`: `handle`; `access`: `allowed_users`). Those stars are gone, the last three are
imports by name; `_due` and `_rigcore_fs` (unread aliases) too. 22 names left the pin in `tests/bridge-global-names.json`, with the reasons in that test's docstring.

Not removed: the other 39 star re-exports (633 of their names are read by some test or host script) and `moves.json` forwarding
(`_RigcoreForwardingModule`): 198 test files stub with `module.name = fake` and rely on it to reach the module that owns the name. Deleting them is a
change to those tests (stub the owner, `monkeypatch.setattr(canvas, "oh_get", ...)`), not to the bridge; the order by readers is the table above's
counts, fewest first. bridge.py is now the scaffold plus six lines of entry point; what is left to delete is exactly that scaffold.
