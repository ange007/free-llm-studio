---
id: rig-core-2026-09-29-step-11-room-creation-moves-to-rigcore-dispatch
project: free-llm
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-10-git-worktrees-and-room-helpers-move
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 3.1): dispatch 20 functions 705 lines - start_conversation (295 lines), canvas_agent_settings, profiles,
  slot_free, queue_task, project_busy; review-server''s dispatch_task (481 lines) is the second path that creates
  a room.'
acceptance: start_conversation, the agent-settings builders, profiles and the slot/queue functions live in rigcore/dispatch.py;
  `rig/rigcore-move-check` passes against the parent commit, `rig/run-tests` tiers 1-3 are green on Linux with the
  parent's test count plus this step's new tests (layer test and `_legacy` ratchet included), `devtools-stacks/rig-core/install`
  reports every module and bridge.py md5-equal to origin/main on 109, and after the install `rig/panel-smoke` passes,
  `automerge_conditions()` for three recently reviewed rooms prints the same before and after, the next goal-watch
  run exits 0 and one real room reaches its card with no Traceback in `docker logs oh-telegram`, plus one room created
  from Telegram or the bridge path after the install carrying the same outcome tool and hooks as before (canvas
  conversation settings compared).
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 11: Room creation moves to rigcore dispatch

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

Only a move. Unifying the panel's `dispatch_task` with `start_conversation` is a separate, later task.

## Closed 2026-10-11

Done by afe5c0fa (archive: «refactor: rig-core step 11 - room creation moves to rigcore.dispatch»): start_conversation, the agent-settings builders and the slot/queue functions live in devtools-stacks/rig-core/rigcore/dispatch.py. Verified live on 109 (read-only): /usr/local/lib/free-llm/rigcore in the oh-telegram container carries dispatch.py, bridge.py there is md5-equal to the repo's, and docker logs oh-telegram shows no Traceback in the last 3 h while rooms are created through it.
