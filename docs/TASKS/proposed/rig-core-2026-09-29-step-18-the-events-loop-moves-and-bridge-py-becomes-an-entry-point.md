---
id: rig-core-2026-09-29-step-18-the-events-loop-moves-and-bridge-py-becomes-an-entry-point
project: free-llm
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-17-the-telegram-adapter-moves-to-rigcore-telegram
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 4.2): loop 10 functions 833 lines (events_loop 480, hook_server 71, refresh_state 58, main 59); 12 of
  43 recent commits touched events_loop, mostly to wire a new periodic pass.'
acceptance: events_loop, hook_server, refresh_state and main live in rigcore/loop.py, bridge.py is under 80 lines
  (path shim, re-exports kept for goal-watch, forwarding class, main()), rigcore/_legacy.py is deleted and the ratchet
  file says 0; `rig/rigcore-move-check` passes against the parent commit, `rig/run-tests` tiers 1-3 are green on
  Linux with the parent's test count plus this step's new tests (layer test and `_legacy` ratchet included), `devtools-stacks/rig-core/install`
  reports every module and bridge.py md5-equal to origin/main on 109, and after the install `rig/panel-smoke` passes,
  `automerge_conditions()` for three recently reviewed rooms prints the same before and after, the next goal-watch
  run exits 0 and one real room reaches its card with no Traceback in `docker logs oh-telegram`.
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 5
triage: "`events_loop` l.9894; `_legacy.py` still present. Ends with bridge.py under 80 lines. (2026-10-13)"
---

# Step 18: The events loop moves and bridge py becomes an entry point

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

The re-exports stay until step 19, because goal-watch still reads `b.<name>`. A pass registry for `events_loop` is a later change, not part of the move.
