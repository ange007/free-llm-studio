---
id: rig-host-2026-11-10-a-timer-fires-between-a-ship-writing-a-script-and-installing-rigcore
project: free-llm-studio
source: measurement
severity: minor
priority: P3
estimate_h: 1
evidence:
  - "Ship d12cbf2c, 2026-11-10 06:41:07 UTC: canvas-lane-follow.timer fired after rig-ship had written the new /usr/local/bin/canvas-lane-follow and before
    `rig-core/install --ref d12cbf2ccf53` re-pointed the rigcore symlink: `AttributeError: module 'rigcore.common.places' has no attribute 'RESUMABLE_STATES'`,
    the unit failed and its OnFailure notice fired. A manual start at 06:48 (release in place) finished clean."
  - "rig-ship stops only rig-autodispatch.timer while files change (`CT 109: rig-autodispatch.timer stopped while files change, restarted after`); every other
    CT 109 timer whose script imports rigcore (canvas-lane-follow, goal-watch, rig-worktree-gc, rig-overseer, shared-checkout-write-watch, ...) can run in the window."
acceptance: "A ship that changes rigcore installs the rigcore release BEFORE it writes any host script that imports rigcore (or holds every such timer for the window,
  read from the unit list, not a hand list); a test of rig-ship's plan order proves it, and the next ship that adds a rigcore name used by a host script logs no failed unit."
generated_by: operator
proposed_on: 2026-11-10
---

# A timer fires between a ship writing a script and installing rigcore

A host script that reads a name new in this release fails once, in the minutes between rig-ship writing the script and the rigcore installer re-pointing the
symlink. It recovers on its next tick, but the failure notice is noise and one tick of the job is lost. Order the release first (it is backward compatible with
the old scripts) or hold every rigcore-importing timer for the window.

## Outcome (2026-11-10, shipped 6e7d4725)

One rule in rig-ship, not a per-unit list: a host step that runs a library installer (rigcore on CT 109, modelplan on LXC 104) holds, from
before its first write until the installer is done, every active timer on that host whose service runs a file naming the library - read
from the host's unit list (`systemctl show -p ExecStart` + `grep -I`) - behind its own dead-man `rig-ship-hold-<lib>-<sha8>` (30 min), and
starts them again after, failed or not (`rigship_journal.script_timers_hold` / `script_timers_release`, journal `timers_hold` /
`timers_release`). Test of the order: `tests/test_rig_ship_holds_library_timers.py` (hold < first write < rigcore install < release; a failed
installer still releases; a step without an installer holds nothing; the hold script against a fake systemd arms its dead-man before it
stops anything and skips the dispatch timer). Live, ship 6e7d4725 (07:56:47-07:57:09 UTC): `109: held 24 timer(s) naming rigcore`
(canvas-lane-follow, goal-watch, rig-overseer, room-outcome-audit, ... ), released 22 s later, no unit failed on CT 109 in the window or
after (`systemctl list-units --failed` empty), canvas-lane-follow's next run at 07:57:26 finished clean. OPERATOR.md: "The library hold".
