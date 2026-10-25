---
id: rig-canvas-2026-10-15-every-bash-call-scans-all-bash-events
project: free-llm-studio
source: operator-audit
severity: major
depends_on: []
evidence:
  - "On CT 109, agent-canvas `/api/bash/execute_bash_command` plus `search_bash_events` (bash_service.py) scan the whole bash_events directory on every call. With 915k files, a trivial `echo` took 2.7-4.4 s; after pruning to 546k files (3-day retention via rig-worktree-gc, `canvas.bash_events_keep_days = 3`) it takes 1.0-1.7 s. Time grows roughly linearly with the file count."
  - "About 180k bash events a day. Most of them are probably the rig's own calls: the bridge's auto-merge checks, the gate and hygiene, not room work."
  - "The canvas has a built-in `bash_events_retention_seconds` option, which is unset here."
  - "The bridge's auto-merge pass made 7-8 canvas bash calls per row, so one pass took 20+ minutes. That pass was fixed on 2026-10-15 (fix/automerge-pass), but every other caller pays the same per-call cost."
acceptance: "(1) Check the upstream OpenHands agent-canvas / agent-server changelog and docs for a fix to the per-call directory scan, or for an index, and apply it if one exists (a canvas image update is a baked-image change: rebuild and check the md5 inside the container). (2) Otherwise set `bash_events_retention_seconds` to match the rig setting, or lower the rig retention, and measure. (3) Count bash events per caller for one day and cut the rig's own unneeded calls, for example by reading files through the NFS mount instead of the canvas shell where that is safe. (4) Target: a trivial canvas bash call under 0.5 s."
generated_by: operator-audit
---

The rig talks to project trees through the canvas shell, and each call currently costs a directory scan of
hundreds of thousands of files.
