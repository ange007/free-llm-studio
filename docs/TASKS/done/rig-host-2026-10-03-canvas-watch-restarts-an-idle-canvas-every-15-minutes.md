---
id: rig-host-2026-10-03-canvas-watch-restarts-an-idle-canvas-every-15-minutes
project: free-llm
source: measurement
severity: important
evidence:
  - "109 `journalctl -u canvas-watch`, 2026-10-01 17:05, 17:21, 17:37, 17:53: `час роботи: 0.3 г | тиша: 137.5 хв` then 153.5, 169.5 - the uptime restarts at 0.3 h, the silence keeps growing, and every pass logs `перезапускаю`. Same on 10-02 16:40, 16:56, 17:11."
  - "56 `перезапускаю` lines between 2026-09-30 and 2026-10-03 19:26. Today: 00:44-03:46 (13), 09:02-13:06 (17), 16:08-19:26 (14), one every 15 minutes, the timer period."
  - "Cause in canvas-watch decide(): `idle >= HANG_MINUTES` (120) reads `newest_activity_minutes()`, the newest event mtime on disk, which a restart does not change; nothing recorded the restart. With no room running and no events for 2 h the check is true again 15 minutes after each restart. The loop ends only when some room writes an event."
  - "Bridge `agent-canvas ... Max retries exceeded / timed out` lines: 3301 in the last 3 h of the oh-telegram log, in per-second bursts at 16:07, 16:23, 16:38 ... which are the restart times (16:08, 16:23, 16:38) minus the 30 s the restart takes. The hours the analysis listed (00-03, 09-13, 16-19) are exactly the three restart loops."
  - "Other load on the canvas, measured 19:30: `docker stats` agent-canvas 103.8% CPU (the single `openhands-agent-server` process, 92% of one core, with 2-3 rooms running), 1.27 GiB of an 8 GiB limit, OOMKilled false, RestartCount 0, host load 2.6 on 4 cores, swap 1.5 of 2 GiB used. The only OOM kill in dmesg is litellm on 104 (2026-09-29). No docker stats history is kept, so earlier CPU is unknown."
acceptance: "(1) decide() never restarts for silence that predates the container's start, and never restarts for idleness within MIN_RESTART_GAP_HOURS (6 h) of the previous start; a dead API is exempt; (2) one warning notice per container start when the gap blocks a restart; (3) tests/test_canvas_watch_restart_loop_after_a_restart.py passes on 109, the installed file is md5-equal to the repo copy, and the canvas-watch passes after install restart nothing."
generated_by: claude (host-fixes agent)
proposed_on: 2026-10-03
---

## Why

A restart of the canvas pauses every conversation and makes the bridge fail ~50 calls a burst. canvas-watch's own
docstring says a restart needs proof, yet an idle canvas that had just been restarted looked "hung" again, because
the silence clock is the event store and a restart leaves it untouched. The "canvas unreachable in those hours" is
mostly this loop: it is down for ~30 s every 15 minutes.

## What changed

`devtools-stacks/host-scripts/canvas-watch`:
- silence is `min(silence, container uptime)`: measured from the later of the last event and the last start;
- an idle restart (not the API-down path) needs `CANVAS_MIN_RESTART_GAP_HOURS` (default 6) since the previous start;
- when the gap is the reason for waiting, one `rig-notify --severity warning` per container start.

## Out of scope

The canvas's own CPU saturation (one busy agent-server core) is not a canvas-watch matter. Nothing here restarts or
reconfigures agent-canvas.

## Outcome

Installed on 109 2026-10-03: live md5 before c935e3a93ce7532ea05285da702d2b24 (= origin/main), after
3e568c5d2bc34e046824f258d338eb21 (= repo). Backup `/usr/local/bin/canvas-watch.bak-canvas-watch-restart-loop`. Tier 1 on 109
(`rig-test-env 1 --slot host-fixes --load`) PASS. First pass after install: `2 room(s) running - a restart would pause
them` (wait); the canvas stays up since 19:26:05. The gap branch was proved by unit test only, not live (no idle window
with an uptime of 2-6 h yet).
