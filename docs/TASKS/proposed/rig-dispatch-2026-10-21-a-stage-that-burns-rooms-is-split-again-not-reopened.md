---
id: rig-dispatch-2026-10-21-a-stage-that-burns-rooms-is-split-again-not-reopened
project: free-llm
source: operator
severity: major
priority: P1
estimate_h: 4
depends_on: []
evidence:
  - "pie-js-30-s3 (2026-10-20/21) burned 8 rooms (~1400 calls, ~40M tokens) with no merge: 9b110f6a, a1b4f27a, 183b925a, ed73b1e6, 433bdfc1, bf193345, ef420d6f, plus fa6666f4 that never ran. Four ended MaxIterations (300). 433bdfc1 made its first edit at action 128 of 376; ed73b1e6 had 49 condensations and re-read 20 paths 4+ times."
  - "Every review returned the same finding (tool-panel.ts:427, DONE(2) not met). The task was parked 'rejected' at 14:20; the park was lifted with cleared_on at 22:13 and cost three more rooms."
  - "Rooms that never used the test tools while editing: bf193345 (59 terminal calls, 0 run_*), ef420d6f (17/0), 433bdfc1 (351/4), ed73b1e6 (585/9)."
acceptance: "(1) When a stage's rooms end MaxIterations or with the same review finding twice, the next step is a re-split of that stage (smaller stages, each with its own measurable check), not another room on the same brief; clearing a park does not reopen the same brief unchanged. (2) The re-split is the rig's (no owner action) unless the splitter says a person is needed. (3) A room that has edited files for N tool calls without running a test tool gets a nudge naming the test tool; the nudge threshold is data. (4) Tests; a read of the last 30 days: how many rooms a stuck stage cost before and after."
generated_by: operator
proposed_on: 2026-10-21
---

# A stage that burns rooms is split again, not reopened

pie-js-30-s3 cost eight rooms in two days on one brief. Each room explored, condensed and re-read, then hit the step limit or got the
same review finding. The rig answered by opening another room on the same brief; clearing the park reopened it unchanged.
