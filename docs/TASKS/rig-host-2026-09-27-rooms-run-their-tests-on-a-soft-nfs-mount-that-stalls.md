---
id: rig-host-2026-09-27-rooms-run-their-tests-on-a-soft-nfs-mount-that-stalls
project: free-llm-studio
source: measurement
severity: major
evidence:
  - "Room af4b7d15 (pie-js-12) spent its 300 steps on 09-24 with every vitest run ending in 'Bus error
    (core dumped)' (events 920-971, 05:14-05:21 UTC), leaving five 600 MB core files from 'node (vitest)'
    in its tree. Nine more cores from vitest (123 MB each, 09-10) sat in libs/@foundation/app-kernel.
    All of it was in the MEGA-synced tree."
  - "Room trees live under /opt/data/cloud/mega/Domains. On LXC 109 that path is a bind of mp0, which is
    serv1's /mnt/pve/mega-domains, which is an NFS 4.2 mount of VM 105's own export with
    soft,timeo=150,retrans=3. A soft mount returns EIO on a timeout, and a process that has the file
    mmapped (node loading modules) gets SIGBUS - the Bus error the room saw."
  - "serv1's dmesg holds 392 'nfs: server 192.168.1.247 not responding' lines, in bursts:
    - 09-23 05:5x-06:1x;
    - 09-24 07:1x-07:5x (43 in one ten-minute window) and 13:4x-15:0x;
    - the last on 09-25 12:15 ('timed out').
    The 09-24 morning burst matches pie-js-12's crash window (dmesg -T clock, not aligned to the second)."
  - "Two room trees ended with a bare `.git` directory (fresh repo, 'master has no commits') instead of
    the worktree link, and were missing from `git worktree list`: af4b7d15 and 0c6429f5. pie-js-12's
    branch is 0 commits ahead of `future`, so its work never reached git, and a tar of the tree is at
    /root/salvage-pie-js-12-af4b7d15-20260927.tgz on LXC 109. pie-js-15's work had been committed
    (2 ahead) before its tree broke. How the link was lost is not established; a tree on a mount that
    returns EIO is the leading suspect."
  - "VM 105 serves the NFS with 2 cores, 14 GiB and a balloon of 8 GiB, while also running MEGA sync, the
    apps and sk-run's test runs. The hypervisor has 12 threads at load 1.3. nfsd runs 16 threads."
acceptance: "for 7 days serv1's dmesg shows no 'not responding' from 192.168.1.247, no room event shows
  'Bus error', and every room tree still passes `git rev-parse HEAD` when its room ends - with the lever
  that got there named and measured before and after."
generated_by: measurement
proposed_on: 2026-09-27
priority: P0
estimate_h: 6
triage: "Levers done: 4 cores, v3 mount, deny-test-runner hook (live in the canvas container, md5 = repo, refusals counted), tree-link repair (rigcore/gate/tree.py), 105 memory 11264 (live since the 2026-10-13 18:55 UTC start). Measured 2026-10-19: 1 'not responding' line (10-14 06:06 UTC) in 5.7 days since that restart, against 627 in the 10 days before; no room Bus error since the restart itself; swap still 100% but memory pressure 0. Built: rig-nfs-stall-proof (status/record, exit 0 = the 7-day acceptance met) with timer, test and rig-ship rows, plus the OPERATOR.md section with the two held-back levers (balloon 0, timeo=600) and their rollbacks. Open: install + enable the timer (operator), read `status --rooms` on or after 2026-10-21 09:06 serv1 time (earliest proof), close the task on exit 0; the tree-HEAD clause rests on room_tree_ready (2026-10-19)"
---

# Rooms run their tests on a soft NFS mount that stalls

## Done already (2026-09-27)
- `kernel.core_pattern=|/bin/false` on serv1, in `/etc/sysctl.d/62-rig-no-core-files.conf`. LXC shares
  the host kernel, so this stops rooms writing core files into synced trees. Revert by deleting the file.
- The 14 core files were deleted. pie-js-12 was requeued from the panel, so the next room starts from a
  fresh tree.

## Levers, cheapest first
1. **Give VM 105 more CPU.** 2 cores to 4 costs nothing on this host. It needs a VM restart, because CPU
   hotplug is off, so it waits for a window with no rooms running. Measure the rate of 'not responding'
   before and after.
2. **NFS v3 instead of v4.2** on serv1's mount. This is already named in the nfs-hard-deadlock notes as
   the lever against the DELEGRETURN wedge. It needs an unmount, so do it in the same window.
3. **Keep node_modules off NFS.** node_modules is where the mmapped files are. Room trees link to
   `components/<p>/node_modules` on the same mount. A per-project node_modules on local disk (LXC 109's
   ext4, or a docker volume the way sk-run already does it on the app host) takes the SIGBUS surface
   away even when NFS stalls.
4. **A tree that lost its worktree link** is flagged at the room's end and never torn down silently.

## Audit 2026-10-26 (PARTLY)

Levers done (4 cores, v3 mount, deny-test-runner hook, tree-link repair). Measured 2026-10-26: serv1 dmesg "nfs: server 192.168.1.247 not responding" last on 2026-10-22 18:15 (11 lines in total), 0 in the last 24 h (rig_status), the mount is soft,vers=3; VM 105 now has 11264 MB (memory overcommit fix applied). The 7-day clean window is not complete until about 2026-10-29. Remains: 7 days with no "not responding", no "Bus error" in room events, and the lever named with before/after.
