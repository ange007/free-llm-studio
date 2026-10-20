---
id: overseer-opus-2026-09-13-room-outcome-audit-fails-open-and-says-it-was-closed
project: free-llm
source: overseer-opus-pass
severity: major
evidence:
  - "The verdict flipped across a reboot, on unchanged rooms. `journalctl -u room-outcome-audit` on LXC 109, last run before 109 restarted: `Sep 13 04:01:09 devtools room-outcome-audit[24098]: 767b2f21: pie-js-04-pie-path-event has no task file any more - it was closed` (and the same for 3931ac24, c55b54bc, 906b2a3f, fcca452d, a4f69e5c). First run after the restart, 19 minutes later, same six rooms: `Sep 13 04:20:52 devtools room-outcome-audit[5487]: 767b2f21 finished on plan and left pie-js-04-pie-path-event untouched (2017 min)` and `3931ac24 finished on code and left pie-js-16-one-class-with-270-members untouched (3285 min)`."
  - "The window is exact. First false line: `Sep 12 23:22:09`. Last: `Sep 13 04:01:09`. **4 h 39 min, 19 runs, 114 lines** (`journalctl -u room-outcome-audit --since '2026-09-12 00:00' | grep -c 'no task file any more'` -> `114`). Before 23:22 the same tool was producing the correct verdict: `Sep 12 00:07:09 ... 767b2f21 finished on plan and left pie-js-04-pie-path-event untouched (323 min)`."
  - "The cause is the mount, and the timing matches `rig-host-32` to the minute. That file records `mnt-pve-mega\\x2ddomains.mount` hitting its `x-systemd.mount-timeout=30` at 02:12:56 EEST = **23:12:56 UTC**, `nofail` letting the boot continue, and 101/109 bind-mounting the resulting empty directory. The first false verdict is at 23:22 UTC - the next 15-minute tick."
  - "`rig-overseer-29` independently recorded the same missing tree from the other side, the same night: `[!!] cannot list /mnt/mega/free-llm/docs/TASKS: FileNotFoundError` / `[!!] cannot list /mnt/mega/free-llm/docs/TASKS/done: FileNotFoundError`, and noted `task_movement()` was silently reporting `0 open, 0 in done/`."
  - "It is fixed **only** because LXC 109 was restarted. At 2026-09-13 07:15 EEST, `pct exec 109 -- uptime` -> `04:15:31 up 2 min`, and `pct exec 109 -- ls /mnt/mega/free-llm/docs/TASKS/proposed/` now lists all 11 files. Nothing in `room-outcome-audit` changed; the mount came back underneath it."
  - "The two rooms it exonerated for 4 h 39 min are real findings: `767b2f21` (2017 min untouched) and `3931ac24` (3285 min untouched). `/api/dash/rooms` shows both `finished`, with `calls 23 / refusals 12` and `calls 226 / refusals 136` respectively."
acceptance: "With the MEGA tree deliberately unavailable to the tool (e.g. point its task directory at a non-existent path in a one-off run, on a copy, not by unmounting anything), `room-outcome-audit` must **not** print `has no task file any more - it was closed` for any room. It must say it could not read the task directory, and exit non-zero. Verified by one such run whose output is quoted, plus one normal run on the live host showing the ordinary verdicts still appear."
generated_by: overseer-opus-pass
proposed_on: 2026-09-13
---

# `room-outcome-audit` fails open, and the sentence it fails open with is "it was closed"

For 4 hours and 39 minutes after the hard reboot, the tool whose job is to notice that a room finished
without doing its work reported that every room was fine. It did not error, did not warn, and did not
exit non-zero. It printed, 114 times:

    767b2f21: pie-js-04-pie-path-event has no task file any more - it was closed

Nineteen minutes after LXC 109 was restarted and `/mnt/mega` came back, the same tool, on the same
unchanged rooms, said:

    767b2f21 finished on plan and left pie-js-04-pie-path-event untouched (2017 min)
    3931ac24 finished on code and left pie-js-16-one-class-with-270-members untouched (3285 min)

Nothing about the rooms changed in those nineteen minutes. What changed is that the directory the tool
reads became readable again.

## Why this one is worth more than the outage that caused it

The outage is already written up (`rig-host-32`), and `rig-overseer-29` recorded the same missing tree
from the digest's side the same night. What neither covers is the **shape of the failure**, which is the
part that will repeat:

* the tool distinguishes "the task file is gone" from "the task file is untouched",
* it cannot distinguish either from "I cannot see the task directory at all",
* and it resolves that ambiguity in the *reassuring* direction, in a positively-worded sentence
  (`it was closed`) that a human skimming a journal or a Telegram digest reads as good news.

An empty directory and a directory full of closed tasks are indistinguishable to a `listdir`. That is
exactly how a bind-mount over a failed NFS mount presents itself, which is not a hypothetical on this
rig - it is what happened at 23:12:56 UTC on 2026-09-12.

## Scope

I have measured this in `room-outcome-audit` only, and the acceptance criterion is written for that tool
alone so it stays achievable. But the same read is done by at least `rig-overseer`'s `task_movement()`
(which reported `0 open, 0 in done/` rather than an error, per `rig-overseer-29`), so whoever picks this
up may want to check the other readers of `docs/TASKS` on 109 in the same pass. That is a suggestion, not
part of the acceptance.

## What is explicitly *not* proposed

Not "make the mount reliable" - that is `rig-host-32`'s job and it is blocked on two owner-scheduled
reboots. This is the cheaper, independent half: a watchdog that cannot see its input should say so.

---

> A draft, not a task. Written by an Opus overseer pass on 2026-09-13 from live journals on LXC 109,
> not from a digest. The journal lines, the 114 count and the uptime reading are real output.
