---
id: rig-dispatch-2026-10-14-preflight-reports-hook-drift-and-dispatches-anyway
project: free-llm-studio
source: operator-audit
severity: minor
depends_on: []
evidence:
  - "/var/lib/review-server/actions.log, 2026-10-14: 'dispatch preflight components/pie-js -> components/pie-js/.openhands/hooks.json has drifted from /root/canvas-workspace/hooks.json - the room's guard is not the one this rig applied' (00:40, 01:42). The same message appears for libs/php-foundation (00:45) and kontrl (14:24)."
  - "Each of these was followed by a successful dispatch within a minute, so rooms ran with a guard file that differs from the rig's."
  - "The same day, a room with no worktree escaped into the canonical kontrl tree (docs/TASKS/done/rig-room-2026-10-14-a-room-outlives-its-tree-and-writes-the-canonical-tree.md). Guard drift is the other way a room's guards can be weaker than intended."
acceptance: "(1) Find what differs between each project's .openhands/hooks.json and /root/canvas-workspace/hooks.json, and which one is right. (2) Either the preflight refuses a dispatch on drift, or the drift is repaired automatically from the rig's copy before the room starts. Logging and dispatching anyway is not acceptable. (3) A test covers it. (4) Over the next 24 h, no 'has drifted' line is followed by a dispatch."
generated_by: operator-audit
---

The dispatch preflight notices that a project's hook file differs from the rig's, says so, and starts the room anyway.
That room then runs with guards the rig did not choose.

## Cause (2026-10-14)
All five projects have the same hooks.json (md5 995508faf36e). It differs from the rig's copy (1759aecd6335) only in a
missing final newline, so the drift warning was false. The preflight now compares the stripped text. Item (2) is still
open: real drift would still only be a warning.
