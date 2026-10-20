---
id: rig-bridge-2026-10-11-goal-watch-is-killed-by-every-oh-telegram-restart
title: 39 of 54 failed goal-watch runs were the oh-telegram container being recreated under a running pass
severity: minor
area: rig/bridge
status: proposed
opened: 2026-10-11
---

## What was measured

`journalctl -u goal-watch` on 109, 2026-10-03..10-10: 54 `Failed with result 'exit-code'`.
39 are `status=137` (SIGKILL of the `docker exec`), with no traceback before them - the journal just stops mid-pass.
Every one of the 39 has a `sbJoin ... ep=oh-telegram` line from dockerd within 15 s (39 of 39), i.e. the container was
(re)started at that moment (52 oh-telegram starts in 7 days; the current one began 2026-10-10 21:04:02, one second
after the 21:04:01 exit). One more run (10-04 17:23) failed with `container ... is not running` - the next trigger
landing in the same restart. The remaining 14 were a canvas outage, handled in
`tests/test_a_canvas_outage_skips_the_goal_watch_pass.py`.

The pass is idempotent (rows are written through `put()` per step), so a kill loses at most one step; the
`OnFailure=rig-notify` notice is noise.

## What to do

1. Find the 52 restarts a week (stack-update, rigcore `install`, `oh-apply-config`, compose recreate) and batch them.
2. In `goal-watch.service` add `SuccessExitStatus=137` (or have the installers `systemctl stop goal-watch.timer` around a
   restart), and have the trigger retry `docker exec` once when the container is not running.

## Acceptance

A deliberate `docker restart oh-telegram` during a goal-watch pass leaves `systemctl is-failed goal-watch` false and
sends no rig-notify message.

## Closed 2026-10-11

Fixed by 61855e46 (archive: «fix: a planned oh-telegram restart no longer kills a running…») (devtools-stacks/host-scripts/goal-watch-run, goal-watch-quiesce, systemd/goal-watch.service ExecStart=goal-watch-run): a pass killed because oh-telegram was recreated (137 / container not running) is skipped with exit 0, and the installers quiesce the pass around a planned restart. Verified live on 109 (read-only): both scripts and the unit are installed since 2026-10-10 23:20; journalctl -u goal-watch shows the last 'Failed with result' at 2026-10-10 21:40 and none since, only 'canvas unavailable, pass skipped' lines (cc19dc9a (archive: «fix: an unreachable or 5xx canvas skips the goal-watch pass instead…»)).
