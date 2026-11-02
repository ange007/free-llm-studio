---
id: rig-bridge-2026-11-02-after-an-unclean-host-stop-the-rig-resumes-where-it-stood
project: free-llm-studio
status: done
priority: P1
severity: major
source: measurement
estimate_h: 6
evidence:
  - "serv1 stopped uncleanly three times (last -x: boots 2026-11-01 15:56 and 17:20 marked crash; journal of boot -1 ends mid-line 2026-11-01 19:15:45; down until 2026-11-02 10:43) - a power or network loss"
  - "room fac0a94c (vbb-dx-docs-drift-readme-projectmap-examples-s5-ch...): last action 2026-11-01T15:18 UTC, canvas wrote execution_status=error at 15:24 UTC right after the 17:19 EET reboot (no AgentErrorEvent, no model error); at 16:30 UTC the rig set a goal that went 'interrupted' at iteration 0; since then only tag updates - the room never worked again and the panel lists it as error"
  - "gateway LXC 104 /etc/litellm/.git had 5 empty object files and HEAD pointing at an empty commit (5ae8a5f) after the crash: litellm-snapshot failed 'could not parse HEAD' until the operator moved master back to the last whole commit 9df46b6 by hand (backup /root/litellm-git-before-repair-2026-11-02.tgz)"
  - "after the 2026-11-02 boot: litellm-config-backup failed (ipcc 'Connection refused' - pve cluster not up yet), model-outcomes on CT 109 timed out at start, rig-backup-stale-check found guest archives older than 26 h (the nightly vzdump fell in the outage); each needed a manual restart"
acceptance: "tests/test_resume_after_unclean_stop_2026_11_02.py: (1) a room whose canvas status became error with no agent or model error event while the canvas restarted (its error stamp after the canvas start, its last action before it) is resumed once from its last state, and nothing counts that error or the down time as a room failure, stall, silence or attempt; (2) a git store the rig writes on a host whose HEAD or objects a crash emptied is repaired to its last whole commit by the writer itself, with a log line; both fail before the change and pass after it, and the stall/handover/park tests stay green."
---

# After an unclean host stop the rig resumes where it stood

A power or network loss stopped serv1 three times on 2026-11-01. Work did not continue from where it stood: a room the canvas marked
`error` at the restart was never resumed (evidence 2), a host git store was left broken (evidence 3), and boot-time timers failed and
waited for a person (evidence 4).

## What changes

1. Find every rule that reads a room's `error`/silence/stall after a restart (stall guard, nofinish resume, admission, parks, the panel's
   gave-up states) and list them. A canvas restart is a known event (container start time); an `error` written around it with no agent or
   model error is "interrupted by the host", not a room failure: resume once, count nothing.
2. Down time is not silence: the stall and silence clocks skip the interval the host was down (boot time minus last journal entry).
3. Host git stores the rig writes (`litellm-snapshot` on 104, others the same way): on "could not parse HEAD"/empty objects, move the
   ref back to the last whole commit from the reflog, keep a tarball of `.git`, log it; never lose the working files.
4. Boot-time timers: units that need the pve cluster or a slow first run retry after boot instead of failing (`Restart=on-failure` with a
   delay, or `After=` the cluster), so nobody restarts them by hand.

## Out of scope

The backup schedule itself; the reasons rooms gave up that are not about the restart (action budget, attempts caps).

## Done (2026-11-02)

One reading `rigcore.common.hoststop.interrupted`, made into an `interrupted-by-host` error event by `common.lastevent` so every reader
of a room's end agrees (resumed once through `run`, no failure, no attempt); every silence clock reads `hoststop.quiet_age`; the record
`/var/lib/rig/host-stops.json` is written by canvas-lane-follow. `rigcore.common.gitstore` runs before `litellm-snapshot` on 104 (rig drop-in).
`litellm-config-backup.service` (serv1, now in the repo) waits for pve-cluster and the guests and retries; `model-outcomes.service` retries.
The missed nightly backup is filed apart: rig-host-2026-11-02-a-nightly-backup-that-fell-in-an-outage-is-not-run-after-boot.
Rule: docs/OPERATOR.md, "After an unclean host stop the rig resumes where it stood".
