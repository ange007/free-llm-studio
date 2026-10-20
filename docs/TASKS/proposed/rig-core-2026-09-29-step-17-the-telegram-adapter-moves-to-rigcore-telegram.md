---
id: rig-core-2026-09-29-step-17-the-telegram-adapter-moves-to-rigcore-telegram
project: free-llm
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-16-owner-decisions-move-to-rigcore-decide
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 1.1, 3.1): telegram 106 functions 4,173 lines including handle (1,242 lines) and handle_callback (664);
  after this step it registers TelegramTransport itself instead of bridge.py doing it.'
acceptance: The Telegram adapter lives in rigcore/telegram/{transport,stream,topics,ask,commands,callbacks,poller}.py
  and registers itself as the notify transport, the `_legacy` ratchet is 0 for every module except loop, and with
  telegram.off set the rig runs with no Telegram call; `rig/rigcore-move-check` passes against the parent commit,
  `rig/run-tests` tiers 1-3 are green on Linux with the parent's test count plus this step's new tests (layer test
  and `_legacy` ratchet included), `devtools-stacks/rig-core/install` reports every module and bridge.py md5-equal
  to origin/main on 109, and after the install `rig/panel-smoke` passes, `automerge_conditions()` for three recently
  reviewed rooms prints the same before and after, the next goal-watch run exits 0 and one real room reaches its
  card with no Traceback in `docker logs oh-telegram`.
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 8
triage: "2026-10-19: done in code on installed (refactor/bridge-slim-2, 2026-10-18): rigcore/telegram/{transport,topics,stream,ask,access,media,commands*,callbacks,poller}.py, the adapter registers itself as the notify transport (transport.py:524), the _legacy ratchet is 0 (tests/rigcore-legacy-ratchet.json), bridge.py is 186 lines, release f8f4cf43 (archive: «Merge branch 'fix/paused-room-reason' into ship/pr») live with 0 Traceback in 20 h. Open: with telegram.off set the rig runs with no Telegram call (only the NullTransport test, tests/test_rigcore_notify_step09.py, exists - awaiting live proof), rig/panel-smoke and the automerge_conditions() before/after"
---

# Step 17: The telegram adapter moves to rigcore telegram

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

`handle` and `handle_callback` move whole. Splitting them is a later task, for when they are next changed.
