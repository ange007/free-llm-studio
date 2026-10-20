# NFS stalls and room tests: topology, measured cause, smallest change

Date 2026-10-12. Read-only analysis on installed line c446f860 (archive: «Close the app-host disk task in code; strip a trailing space that…»). Sources: serv1 (`mount`, fstab, `pct config 109`,
`journalctl -k`, `/proc`, `/sys/fs/cgroup/lxc/109`, `qm config/status 105`), VM 105 (`exportfs -v`, `/proc/fs/nfsd`,
journal of the previous boot), LXC 109 (`mount`, `/var/lib/review-server/room-failures.jsonl`, 412 records), repo scripts
(`sk-run`, `proj-test`, `rig-test-env`, `rig-vhost-nfs-guard`, `rig-mega-mount-guard`, canvas `compose.yaml`, hooks).
Nothing changed on any host; no test was run. Task files: `rig-host-2026-09-27-...soft-nfs-mount-that-stalls`,
`rig-host-2026-10-11-vm-105-reset-itself-and-left-no-trace`.

## 1. Topology today (measured)

```
VM 105 "docker" 192.168.1.247   real disk /opt/data/cloud/mega/Domains (ext4, 68% used) = the only copy of the trees
   |  exports to 192.168.1.152 ONLY (rw,sync,no_root_squash); nfsd 16 threads
   v  NFS v3 over TCP, soft,timeo=150,retrans=3,rsize/wsize=1M,noatime,local_lock=none
serv1 192.168.1.152  /mnt/pve/mega-domains          (fstab: nofail, x-systemd.mount-timeout=240)
   |  LXC mp0 bind: /mnt/pve/mega-domains -> /mnt/mega
   v
CT 109 "devtools"  /mnt/mega  AND  /opt/data/cloud/mega/Domains  (both show the SAME nfs mount, same options)
   |  agent-canvas container: ${WORKSPACE_ROOT}:/workspace  (+ /projects)   room trees: /workspace/.worktrees/<cid>/<project>
   v
rooms (OpenHands agents) edit, run git and, when they choose, run test binaries here
```

Facts that differ from the task file (09-27):
- The mount is already **v3**, not 4.2 (lever 2 of that task is done; the v4 DELEGRETURN wedge path no longer exists).
- VM 105 has **4 cores** (`qm config 105`: cores 4, memory 14336, balloon 8192, cpu host). Lever 1 is done; its guest
  boot started 2026-10-05 15:38 UTC (the journal keeps only that boot and the current one).
- nfsd has 16 threads and is not saturated: `th 16 0 ...` (second field, times all threads were busy, is 0) and
  `threads-timedout 0` in `pool_stats` (counters are only 4 h old, since the 10-11 reset, so this is weak evidence).
- 101 and 109 are the only guests with an mp for this export; 101 is not a room host.

Where tests run:
- **Rooms' sanctioned test path does not touch NFS for the files it runs.** `run_tests`/`unit`/`phpunit` go through
  serverkit-mcp -> ssh forced command `sk-run` on **VM 105**, in a container whose source is the local ext4 tree,
  with `node_modules` in a docker volume (`nodedeps_<pkg>`, sk-run:107-170) so nothing is mmapped from NFS.
  `proj-test` (slots, e2e) runs on 105 too. `rig-test-env` runs the rig's own suite in a 109 slot on 109's ext4
  (`rootfs local-lvm`, not NFS).
- **The path that does ride NFS is the agent's own shell in the canvas container**: `npx vitest`, `npm test`, `php` from
  a room tree under `/workspace/.worktrees/...`. Nothing blocks it: no hook in `devtools-stacks/canvas-workspace/`
  (deny-npm-install, deny-db-reset, ...) mentions vitest/phpunit/jest, and `skill-on-tool.py` only *suggests* the skill.
  Evidence it happens: pie-js-12 (09-24) hit "Bus error (core dumped)" on every vitest run, 14 core files (123-600 MB)
  from `node (vitest)` in the synced tree (task 09-27).
- Everything else a room does (read, edit, `git status/commit`, worktree link) is NFS I/O from 109 whether tests move or not.

## 2. Frequency and impact

serv1 kernel log (`journalctl -k`, +03:00 local; history starts 09-23 05:54 +03, the first line kept):

| Day (local) | `nfs: server 192.168.1.247 not responding, timed out` lines | Shape |
|---|---:|---|
| 09-23 | 21 | 05:54, 06:15 |
| 09-24 | 350 | five bursts 05:17-05:43, 07:07-07:52, 13:44-15:08 |
| 09-25 / 09-27 / 09-28 / 09-30 | 21 / 10 / 33 / 13 | single minutes |
| 10-01 | 89 | 04:52-05:09 and 14:04-14:05 |
| 10-03 | 57 | 22:55-23:05: a slow trickle, 1-8 lines per minute for 10 minutes |
| 10-06 | 21 | 21:49-21:50 |
| 10-11 | 12 | 20:16 only (VM 105 reset at 17:14:55 UTC = 20:14:55 local; back at 17:16:27) |
| **Total** | **627** | 10 days of 20 |

- **Last 3 days: 12 lines, one event** (the 10-11 reset). 09-24 was the bad day; the rate has dropped since 09-28
  but not to zero, and it survived both the move to v3 and the 4th core (10-06 and 10-11 are after the 4-core boot).
- **There are no "OK" lines at all (0 of 627), and that is meaningful.** On a *soft* mount the kernel prints
  "not responding, timed out" when it gives up and returns an error; "OK" is printed when a hard-mount wait ends.
  So each line is probably a request that **returned EIO to a process**, not a stall that healed (inferred from the
  absence of OK lines and the kernel's behaviour; I did not trace an individual request). 109 has no NFS messages of its
  own: it shares serv1's kernel and its `dmesg` shows the same lines. Durations cannot be read from pairs; they can be
  bounded: a soft timeout fires after roughly 15+30+45 = 90 s (timeo 15 s, linear backoff, 3 retrans), so a line
  suggests a stall of at least ~90 s, and the 09-24 bursts (5 to 70 min of repeated lines) are repeated stalls.
- **Room records.** `room-failures.jsonl` (412 records, 09-27 to 10-11) classes: test-red 102, tool-misuse 89,
  validate-fail 80, infra 74, unclassified 68, context-exhausted 52 ... The 74 `infra` records I read are LLM-gateway
  errors (RateLimit, ServiceUnavailable, Timeout, 403, bare failed-call counts); none names NFS. Only five records
  mention an NFS-like fault: 'Stale file handle' on pie-js 819c0fc8 (09-29, re-recorded 10-04), 'Bus error' on
  libs/@foundation f63860d6 (10-01 04:35Z and 06:40Z, 10-04). The 10-01 Bus errors were 3 h *after* the nearest NFS
  burst (01:52Z), and the room attributed them to vitest's thread pool and switched to `pool: forks`; so they
  are **not demonstrably NFS**. The seven rooms that all ended at 10-03 20:12Z, 7 min after the trickle, show LLM
  connection errors. I could not correlate any other room failure with an NFS burst; the one proven NFS casualty is
  still pie-js-12 on 09-24 (record predates the file's window).
- **Heavy jobs on 105.** 10-11 17:14: two pie-js e2e slots at once (task 10-11). 10-06 18:50 UTC: see section 3.
  The "disk full, / at 100%" episode of 10-11 is **not in the data I can reach**: today 105 `/` is 68%, serv1 `/` 20%,
  109 `/` 66%, and the previous boot's journal on 105 contains no "No space left" (my grep, not a full audit).
  It is not a cause I can support.

## 3. Root cause candidates

| Candidate | For | Against | Verdict |
|---|---|---|---|
| **A. serv1 starves guest 105 (host RAM over-commit and swap)** | serv1 now: 26.2 of 31.5 GB used, **swap 7.6 of 8.2 GB**, 5.2 GB available; `pswpout` 28.8 M pages since boot (~110 GB written), `allocstall_normal` 99810, `pgscan_direct` 360 M. VM 100 "hass" has 3.0 GB of its 6 GB swapped; 109's cgroup has 2.0 GB in swap, 735 k `memory.max` hits, 19 oom_kill, 5 oom_group_kill; QEMU 105 RSS 13.4 GB, balloon min 8 GB. 105 on 10-06 18:50 UTC logged a **96 s soft lockup** on CPU 3 in `clear_page_erms` (page allocation) and an RCU stall on CPU 1 in a TLB-flush IPI (`smp_call_function_many_cond`, from `do_wp_page`) while `runc:[2:INIT]` and `php` started a container. Both fit a guest whose vCPUs wait on the host for memory. 96 s is about the ~90 s soft timeout of the mount, and serv1 logged 21 lines at 21:49-21:50 local = 18:49-18:50Z. 10-11's reset left no guest-side warning (task 10-11), which fits a freeze that ended in a reset rather than a visible hang. | Not proven for the 09-24 bursts: 105's journal for that boot is gone (2 boots kept). Host PSI memory is quiet right now (avg300 0.01) although the cumulative `total` is large. The lockup does not itself say whether the wait is on host swap or on something else on the host. | **Primary candidate, best evidence; not yet a measurement of the host during a stall.** |
| B. 105 CPU-bound (2 cores) | Task 09-27 named it | 105 has had 4 cores since 10-05 and stalls continued (10-06, 10-11); CPU PSI `full` 0 now | Against |
| C. nfsd thread count | 16 is fine for one client | busy counter 0 (4 h of data) | Against, weakly |
| D. Disk full on 105 | The 10-11 episode was reported | Not corroborated; 68% today; no ENOSPC found in the old journal | Unsupported |
| E. Network | - | 105 is a VM on serv1's own bridge, no wire; a 96 s guest freeze explains the timeout without packet loss; nothing in serv1's kernel log | Against |
| F. v4.2 delegations | Original theory (09-22 wedge) | Mount is v3 and bursts continued (10-06, 10-11) | Does not explain what remains |
| G. 109 under memory pressure | 2 GB swapped, oom_group_kill 5 (one on 10-11 20:32: a `rig-test-flaky` scope) | Explains slow rooms in 109, not a 90 s unreachable server | Contributing noise |

Most likely mechanism: serv1 is over-committed (hass 6 GB + 105 14 GB + 109 12 GB limit + host daemons in 31 GB).
When a burst of allocation in 105 (a container start, a build, two Playwright slots) needs pages the host has
swapped out, the vCPUs stall inside the host, the guest logs soft lockups, nfsd cannot answer for ~90+ s, and
serv1's soft mount returns EIO to whatever was open, including `mmap`ed `node_modules` pages (SIGBUS) and the `.git`
link of a worktree. The 09-24 bursts and the 10-11 reset would be the same pressure at different strengths. What
I could not measure: the host's state during any burst (no sar or PSI history is kept).

## 4. Proposal

Three layers, in order of how much each removes. None needs a per-project rule.

### P1. Stop the agent's test binaries running over NFS (smallest change, no host mount change)

Make the canvas container refuse a test runner started from inside a room tree and say which verb to use. This is a
hook in the pattern of `deny-npm-install.py` (already wired through `hooks.json` / `hooks-dispatch.py`): deny a
terminal command whose argv contains a test runner (`vitest`, `jest`, `phpunit`, `pytest`, `playwright test`,
`npm test` / `npm run test*`) when the cwd is under `/workspace/.worktrees/`, with the message "use run_tests /
`sk-run unit|phpunit --in=<key>`: it runs on the app host where the files are local". The runner list is data (the
`NPM_SCRIPTS` / checkplan allowlist sk-run already uses), not a project name.
- Expected effect: removes the mmap/SIGBUS and core-file class (task 09-27: 14 cores, 3.5 GB; pie-js-12's whole
  budget of 300 steps) and the node CPU/memory load on 109's 12 GB. Does **not** remove stalls on read/edit/git.
- Risk: low (a deny with a pointer; the sanctioned path exists). One check is needed: every suite rooms run directly
  today has an `sk-run` verb (the 10-11 audit says libs/@foundation, php-foundation, pie-js, vue-block-builder yes;
  vue-edit-form-inputs `unit` ignores `--config`, python/go have none). So the hook denies only when a verb exists
  for the project's toolchain (`tool_of`) and passes otherwise.
- Measure: count `Bus error|core dumped|ESTALE|Input/output error` in room events before/after (today: one proven
  room, 09-24, plus 4-5 mentions); count denied-then-`run_tests` pairs; `find /workspace -name 'core*'` stays empty.
- Rollback: remove the hook entry; nothing else is touched.

### P2. Remove the cause: give serv1 RAM headroom so 105 is never starved (host change, owner's window)

Levers, none changes the NFS mount:
1. `qm set 105 --balloon 0` (or raise the minimum to 14336): the guest keeps its 14 GB instead of being squeezed to
   8 GB and re-inflated. Applies at the next guest start. Costs the host its reclaim option, so it only helps together
   with 2.
2. Trim the over-commit: 109's limit 12 GB toward its measured need (cgroup `memory.current` 8.0 GB now, of which
   file cache 3.6 GB and shmem 1.8 GB; agent-canvas container 1.6 GB), or shrink hass; target host swap well below
   8 GB and memory PSI avg300 below 0.1 during a room-heavy hour.
3. Do not run two Playwright slots at once (task 10-11 acceptance 4): the one known large allocation burst on 105.
- Expected effect: no more soft lockups on 105 and with them the "timed out" lines, if A is the cause. This is also
  the first half of the 10-11 task; its second half (serial console log on serv1, pstore, persistent journal) should
  come first, because it will show whether A is right.
- Risk: moderate. Memory changes on the host that wedged on 09-22. Do them with no rooms running, with
  `rig-vhost-nfs-guard` and `rig-mega-mount-guard` active, and never by restarting 105 with rooms live (a 105 restart
  needs the owner's approval, task 10-11).
- Measure: daily count of `not responding` on serv1 (baseline 627 in 10 days, 12 in the last 3), swap used,
  `allocstall_normal` rate, `journalctl -k | grep -c 'soft lockup\|rcu.*stall'` on 105.
- Rollback: `qm set 105 --balloon 8192`, restore the old 109 memory value (each takes effect at that guest's next start).

### P3. Make a stall cost a delay, not an EIO (mount option; only if P1 + P2 leave EIOs)

Change the serv1 mount from `soft,timeo=150,retrans=3` (EIO after ~90 s) to `soft,timeo=600,retrans=2` (EIO after
about 3 minutes, so a 96 s freeze is a wait). Keep **soft**, not hard: the 09-22 wedge was a loop nothing inside it
could break, and a soft mount is what still returns control, so hard is the wrong direction.
- Effect: a 10-06 type stall (96 s) no longer reaches a process; a 5-minute one still does.
- Risk: **highest of the three.** `timeo` cannot be changed by `mount -o remount`; it needs `pct stop 109` (the bind
  mount), `umount`, `mount`, `pct start 109`. That is the unmount of a possibly hung NFS mount which
  `rig-mega-mount-guard` warns against. Only in a window with 105 healthy (PSI quiet, guards green). D-state on serv1
  processes lasts up to ~3 min instead of ~90 s during a stall, and `pct exec` and backups wait longer.
- Measure: same daily counter plus room-level EIO events.
- Rollback: restore the fstab line and repeat the same maintenance sequence.

### Not recommended
- **Run rooms on 105**: the trees are already local there; moving agents loses the 109 isolation and concentrates
  risk on the host that serves the share.
- **A local copy or cache of the tree on 109**: a second copy makes worktree `.git` links and MEGA sync ambiguous, to
  fix a stall that happens a few times a week.
- **More nfsd threads**: nothing in the counters says threads are the limit.
- **hard mount**: see P3.

## 5. Order of work and acceptance

1. Observability first (task 10-11 step 1) and a periodic sample on serv1 of swap used, `allocstall_normal` and memory
   PSI kept with the guard's state, so the next burst is attributable. Without it A stays "best evidence", not "measured".
2. P1. Safe at any time.
3. P2 in a window with no rooms; then 7 days of the daily counter. Accept when serv1 shows no `not responding` from
   192.168.1.247 for 7 days and swap stays below 50% (the 09-27 acceptance, with the lever named: host memory).
4. P3 only if EIOs remain; decide with the owner because of the unmount.

## 6. What the task files should say after this

- 09-27: levers 1 and 2 are **done** (4 cores, v3). Lever 3 (node_modules off NFS) holds for sk-run but not for an
  agent's own shell, hence P1. Lever 4 (flag a tree that lost its worktree link) is untouched here. Record that "OK"
  lines are absent because the mount is soft, so the line count approximates a count of EIOs.
- 10-11: add the 10-06 18:50 UTC 96 s soft lockup on 105 (same guest, no reset) as a second data point of a guest
  freeze, and the serv1 swap numbers above, to its evidence. Its acceptance (3) (balloon vs peak) should use P2's figures.
