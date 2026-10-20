---
id: rig-core-2026-09-29-step-12-lanes-handover-and-preview-move
project: free-llm
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-11-room-creation-moves-to-rigcore-dispatch
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 3.1): lanes 17 functions 297 lines, handover 17 functions 593 lines (maybe_auto_handover 250), preview
  12 functions 247 lines; lanes and supervise called each other (8 and 15 edges) until the shared helpers went to
  room in step 10.'
acceptance: Lane and tier functions live in rigcore/lanes.py, handover and refusal recovery in rigcore/handover.py
  and the demo preview in rigcore/preview.py; `rig/rigcore-move-check` passes against the parent commit, `rig/run-tests`
  tiers 1-3 are green on Linux with the parent's test count plus this step's new tests (layer test and `_legacy`
  ratchet included), `devtools-stacks/rig-core/install` reports every module and bridge.py md5-equal to origin/main
  on 109, and after the install `rig/panel-smoke` passes, `automerge_conditions()` for three recently reviewed rooms
  prints the same before and after, the next goal-watch run exits 0 and one real room reaches its card with no Traceback
  in `docker logs oh-telegram`.
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 12: Lanes handover and preview move

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

`_BUDGET_LAST`, the only `global`-rebound name, moves with `budget_watch`, which is its only writer.

## Closed 2026-10-11

Done by 6d2451da (archive: «refactor: rig-core step 12 - lanes, handover and preview move») (refactor: rig-core step 12 - lanes, handover and preview move): rigcore/lanes.py, rigcore/handover.py, rigcore/preview.py exist at HEAD and are installed on 109 (/usr/local/lib/free-llm/rigcore in the oh-telegram container), bridge.py md5-equal to the repo, no Traceback in 3 h of logs.
