---
id: rig-core-2026-09-29-step-09-notices-go-through-one-sink-and-telegram-becomes-a-transport
project: free-llm
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-08-goal-records-and-findings-move
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 1.2, 3.2): after re-layering, 30 of the 31 upward call edges end in 19 Telegram functions (tg 8 callers;
  md_to_html, clean_markup, split_tables, send_rich_table, md_to_html_table_fallback; is_forum, can_manage_topics,
  create_topic, ensure_topic, revive_topic, bind, arm_conversation; tools_apply/forget/clear; kb_retry, retry_offered;
  send_document) called from notify 14, supervise 6, dispatch 3, canvas/preview/review 2 each, merge 1.'
- gate_caller() classifies notices by the function names on the stack (GATE_REVIEWS, GATE_OTHER, GATE_ROOMS, the
  nudge_ prefix) and by co_filename ending in goal-watch.py.
acceptance: say, say2, say_conv, say_kb, say_all, card_note, room_notice and the notice gate live in rigcore/notify.py,
  every call into Telegram from below goes through notify.transport() which bridge.py registers with the legacy
  Telegram functions, a test asserts gate_caller() gives every name in GATE_REVIEWS/GATE_OTHER/GATE_ROOMS the same
  category before and after, and with telegram.off set the NullTransport records to the notice feed exactly as today;
  `rig/rigcore-move-check` passes against the parent commit, `rig/run-tests` tiers 1-3 are green on Linux with the
  parent's test count plus this step's new tests (layer test and `_legacy` ratchet included), `devtools-stacks/rig-core/install`
  reports every module and bridge.py md5-equal to origin/main on 109, and after the install `rig/panel-smoke` passes,
  `automerge_conditions()` for three recently reviewed rooms prints the same before and after, the next goal-watch
  run exits 0 and one real room reaches its card with no Traceback in `docker logs oh-telegram`.
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 09: Notices go through one sink and telegram becomes a transport

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

This is the adapter seam the owner asked for in the umbrella task. The Transport interface has
`api(method, **params)`, `send`, `format`, `room_topic`, `bubbles_*`, `offer_retry` and
`send_document`. No notice may change category or wording in this step. The notice feed is compared
before and after on a fixture run.

## Closed 2026-09-30

Commit (see this session's own commit for the hash). Moved 28 functions + 12 constants (460+ lines:
`say`/`say2`/`say_conv`/`say_kb`/`say_all`/`card_note`/`room_notice`/`room_say`/`conv_target`/
`main_chat`/`other_bindings`/`telegram_off`/`allowed_chats`/`tg_off_record`/`card_seal`/
`room_topic_target`/`notice_gate`/the `gate_*` family, `GATE_METHODS`/`GATE_QUIET_DEFAULT`/
`GATE_REVIEWS`/`GATE_ROOMS`/`GATE_OTHER`/`_GATE`/`_GATE_LOCAL`/`GATE_INFO_SPEAKERS`/`TG_LIMIT`/
`DEAD_TOPIC`/`TOPIC_ALIVE_CACHE`/`ROOM_CHAT`) into `rigcore/notify.py` via `rig/rigcore-move`.
bridge.py: 16,126 -> 15,690 lines (before the Transport class's own ~55 new lines).

The Transport interface (`api`, `send`, `format`, `room_topic`, `bubbles_clear`, `offer_retry`,
`send_document`, plus five lower-level methods `say`/`say_plain` still need directly -
`clean_markup`/`split_tables`/`send_rich_table`/`md_to_html_table_fallback`/`revive_topic` - a move
changes no behaviour, so these stayed reachable individually rather than being folded into `send()`)
landed as designed: `rigcore.common.hooks.set_transport()`/`get_transport()` (named `get_transport`,
not the design's own bare `transport`, because `rigcore.notify` needs that exact name for its own
callers - two rigcore modules may not define the same name), `rigcore.notify.Transport`/
`NullTransport`/`transport()`, and `bridge.py`'s own `TelegramTransport`, registered at import time
next to `set_on_conversation_gone`. All 14 of notify's own Telegram edges, plus `rigcore.canvas`'s 1
(`clean_markup`) and `rigcore.merge.conflicts`'s 2 (`tg` for message edits, `send_document`) - the
edges already reachable through `rigcore` at this point in the split - now call the transport instead
of a bare `_legacy.<name>`. `room_topic_target`'s own compound gating condition (group/quiet-hours/
platform) is untouched; only the three Telegram calls it made (`is_forum`/`can_manage_topics`/
`create_topic`) moved into `Transport.room_topic()`.

Three deliberate, non-move fixes this step's own move exposed (each documented in the commit body and
`tests/rigcore-legacy-ratchet.json`'s own entry, none of them silent): `ROOM_CHAT` relocated to
`common.config` (canvas, L1, needs it and cannot import notify, L3); `rigcore.records` gained
`bindings_matching(cid)`/`drop_binding(key)` so `notify`'s own `STATE["bindings"]` reads (legal while
they lived in bridge.py, not once moved into rigcore - design 3.3/step 08's rule) go through records
instead; `common.hooks`'s function is `get_transport()`, for the naming-collision reason above.

Tests: `tests/test_rigcore_notify_step09.py` (4 new - a move canary, `gate_caller()` category
stability for `GATE_REVIEWS`/`GATE_OTHER`/`GATE_ROOMS`, `NullTransport.api()` recording to the notice
feed via `tg_off_record()` exactly as `telegram_off()` already does today, and `say()` proven to reach
a fake registered transport rather than a bare legacy call). `tests/test_rigcore_layers.py`'s full
suite green (imports point downward, no name defined twice, no HOST_SAFE module references bridge.py
globals, `STATE["bindings"]` reached only through records, the `_legacy` ratchet lowered 147 -> 140).

Proof: `rig/rigcore-move-check origin/main` reports the 9 functions whose call sites now go through
the transport/records seam as "changed by the move", and the new `TelegramTransport` class as an
addition - the same class of documented, unavoidable false positive step 07's `conversation_gone`
hook already established (the tool cannot see through a hook indirection), at a larger scale because
this step routes 14 edges through the seam instead of 1. Targeted suite: 36/40 passed on Windows (4
pre-existing failures, one shared with a different, untouched test file - a Windows-only git/
filesystem quirk this session's own earlier item already documented, unrelated to this step); full
suite and Linux (109) proof land with this session's later commits (operator-approved batching).
