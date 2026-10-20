---
id: rig-host-2026-10-11-the-app-host-root-disk-is-full
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "VM 105 (app host), read-only, 2026-10-11 ~20:30 UTC: `df -h /` -> `/dev/sda1 51G 49G 39M 100%` (259 MB free a few minutes earlier). Every room that builds, installs or runs e2e through sk-run / proj-test on 105 writes to this disk."
  - "Where it is: /var/lib 36G (docker 26G, rig-slots 9.5G, rig-cache 454M), /opt 7.5G (/opt/data 6.4G, /opt/stacks 1.2G), /srv/git 429M, /var/log 302M. `docker system df`: images 47 (13.95 GB, 4.5 GB reclaimable), build cache 206 entries 6.99 GB (5.0 GB reclaimable), volumes 14 (2.9 GB, 0.9 GB reclaimable)."
  - "The two guards that should have said so are themselves red on serv1: `systemctl --failed` lists rig-storage-guard.service and rig-backup-stale-check.service (read from the hypervisor on the same day, `rig_status` shows `/dev/sda1 51G 49G 259M 100%` under apphost)."
acceptance: "`df /` on 105 shows at least 15% free and stays there after two days of normal room traffic; the thing that fills it is named and bounded (a docker image / build-cache prune policy with a cap, a per-slot cap and a gc for /var/lib/rig-slots, and a look at /opt/data's 6.4 GB), each as a setting or a timer that is in the repo and installed; rig-storage-guard reports the app host's root disk at 85% as a warn and 95% as critical, and its unit is not failed on a normal day."
generated_by: rig-task-triage
proposed_on: 2026-10-11
---

# The app host's root disk is 100% full

Found while checking the live state for the 2026-10-11 ledger triage. VM 105 has 39 MB free of 51 GB. A docker build,
a `composer install` into a slot, an e2e run or a log write fails the moment it needs a block, and the failure will read
as a room's own problem. Nothing told anyone: the storage guard that covers guests' root disks is itself in the failed
list on serv1.

Not pruned here: this triage is read-only on hosts. The first step is the reclaimable 5 GB of build cache and 4.5 GB of
unused images, but the fix is the bound (a cap and a timer), not a one-off prune.

## Done in code (2026-10-11)

- Bound: `rig-apphost-gc` + `.timer` (hourly, app host): idle test slots (`SLOT_IDLE_HOURS`, `SLOTS_MAX_GB`; never a slot a
  run holds), docker build cache cap (`DOCKER_BUILD_CACHE_GB`) and dangling images; never volumes or used images. Keys are
  in `rig.conf.example`. The cause of the slot growth: `rig-test-env` sweeps on every call on 109, `proj-test` on 105 never
  swept and nothing ran `gc` there.
- Guard: `rig-storage-guard` already watched guest 105 (warn 85, critical 95) and did warn from 2026-10-05; its unit was
  "failed" only because it exited 1 whenever a limit was over. It now exits 0 when the notice was delivered. Limits are
  `GUEST_ROOT_WARN_PCT` / `GUEST_ROOT_CRIT_PCT`. `rig-backup-stale-check` failed from a script bug: it looked in the empty
  `/var/lib/vz/dump`, the archives are in `/mnt/backup/dump` (all four guests have one from 2026-10-11).
- `/opt/data` on 105 (6.4 GB) is `/opt/data/cloud`, the MEGA sync mirror of the projects; not for deletion.
- Not yet verified: `df /` on 105 at least 15% free after two days of normal traffic (check once the units are installed).
