---
id: rig-core-2026-09-29-step-15-room-supervision-moves-to-rigcore-supervise
project: free-llm
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-14-cards-move-to-rigcore-cards
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 3.1): supervise 64 functions 1,553 lines - nudges (nudge_*, language, hints) and stall/loop detection
  and recovery (stall_watch 88, loop_evidence 64, commit_progress_recover 66); 6 `_legacy` references left on Telegram
  names until step 17.'
acceptance: The nudge functions live in rigcore/supervise/nudges.py and stall/loop/recovery in rigcore/supervise/stall.py;
  `rig/rigcore-move-check` passes against the parent commit, `rig/run-tests` tiers 1-3 are green on Linux with the
  parent's test count plus this step's new tests (layer test and `_legacy` ratchet included), `devtools-stacks/rig-core/install`
  reports every module and bridge.py md5-equal to origin/main on 109, and after the install `rig/panel-smoke` passes,
  `automerge_conditions()` for three recently reviewed rooms prints the same before and after, the next goal-watch
  run exits 0 and one real room reaches its card with no Traceback in `docker logs oh-telegram`.
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 5
triage: "2026-10-19: modules done on installed (rigcore/supervise/nudges.py 1186 lines, stall.py 840; refactor/bridge-slim-1 to 3 merged 2026-10-18, release f8f4cf43 (archive: «Merge branch 'fix/paused-room-reason' into ship/pr») live, md5 equal, 0 Traceback in 20 h, goal-watch exit 0, a live card at 10:04). Open: rig/panel-smoke and the automerge_conditions() before/after were not run after the install (awaiting live proof)"
---

# Step 15: Room supervision moves to rigcore supervise

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

gate_caller() matches `nudge_*` by name, so no nudge is renamed. The step-09 test covers this.
