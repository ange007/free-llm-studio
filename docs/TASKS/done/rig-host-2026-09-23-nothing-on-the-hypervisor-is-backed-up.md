---
id: rig-host-2026-09-23-nothing-on-the-hypervisor-is-backed-up
project: free-llm
source: measurement
severity: major
evidence:
  - "Checked on serv1 on 2026-09-23 before migrating the gateway. `/etc/pve/jobs.cfg` has no vzdump job,
    and neither does `/etc/pve/vzdump.cron`. `pvesm list local --content backup` lists no backup of
    any guest. `/var/lib/vz/dump` holds a single file, a log from 2026-02-12 for CT 101. The owner
    believed a backup existed."
  - "What that leaves unprotected:
    - LXC 104, the gateway: the LiteLLM Postgres with the virtual keys and the spend log, and the policy.
    - LXC 109, devtools: canvas, bridge, panel.
    - LXC 110, the local model.
    - VM 105, the app host.
    - VM 100, Home Assistant.
    Some of the rig's configuration is mirrored to MEGA by stacks-backup and env-backup, but the
    databases are not, and neither are the containers."
  - "The first backup was taken by hand on 2026-09-23 00:16: `vzdump 104 --mode snapshot --compress zstd
    --storage local`. `local` is on the same NVMe as the guests, so this protects against a bad change,
    not against the disk."
acceptance: "a scheduled vzdump job covers at least 104, 109, 110 and 105, with a stated retention, and
  its last run is visible where the rig reports health - proven by the job's first scheduled run and a
  test restore of one container to a spare ID that boots and answers; and a stated decision on where a
  second copy lives off this disk (MEGA, another machine, or none, with the reason)."
generated_by: measurement
proposed_on: 2026-09-23
---

# Nothing on the hypervisor is backed up

Found while preparing to move the gateway to LXC 111. The owner's plan leaned on "we have a backup in
case"; there was none. The pre-migration snapshot of 104 was taken by hand.

The shape of the fix is small: a Proxmox backup job (Datacenter → Backup) in snapshot mode, nightly or
weekly, `keep-last` a few. The decision that matters more is where a second copy goes. Space on `local`
guards against our own mistakes. It does not guard against the NVMe dying, and that disk carries every
guest.

## Outcome (2026-09-27, serv1)

**Storage measured first, retention chosen from it.** `pvesm status`: `local` (the backup target, a plain
directory on the same NVMe as every guest) is 98,497,780 KiB (93.94 GiB) total. Before this task it held
17.99% used - one manual backup of 104 from 2026-09-23 (7,337,529,911 B), an OMV iso and two `vztmpl`
(~1.39 GiB together), and a stray CT-101 log. Real `df --output=used -B1 /` inside each guest:
104 18.31 GiB, 109 29.10 GiB (rootfs only - `mp0`'s MEGA bind mount is excluded from every vzdump mode by
default, "additional mount points... are not included in backups" per `man vzdump`, proven live below),
110 12.38 GiB, 105 28.80 GiB. Two real zstd archives exist to derive a compression ratio from: 104's
manual backup (6.83 GiB from 18.31 GiB used, ratio 0.373 - mostly LiteLLM/Python code and text) and a
fresh real backup of 110 taken for this task (see Proof below, 8.94 GiB from 12.38 GiB used, ratio
0.722 - Ollama model weights barely compress at all). 109 and 105 were **not** backed up for real during
this task (only 110's proof run was authorized); their archive sizes are estimated from the same two
ratios, weighted toward the code/text end since neither runs model weights: 109 ≈ 29.10 × 0.45 ≈ 13.10
GiB, 105 ≈ 28.80 × 0.50 ≈ 14.40 GiB. One full nightly set (104+109+110+105) ≈ **43.3 GiB, estimate**.

At `keep-last=2`, two full sets (≈86.5 GiB) plus the 8.22 GiB of fixed content already on `local` (iso,
`vztmpl`, the preserved manual backup below) is ≈94.7 GiB - more than `local`'s entire 93.94 GiB capacity,
0% free, **does not fit** - even before allowing for the estimate being wrong. At `keep-last=1`, one set
(≈43.3 GiB) plus that same 8.22 GiB of fixed content
is ≈51.5 GiB, 54.8% of `local` - 45.2% free, with ≈19 GiB of slack before the 25%-free floor is even
reached (i.e. 109 and 105 could compress ~44% worse than estimated and this would still hold). **Chosen:
`keep-last=1`, no `keep-weekly`** - one generation of all four mandated guests, not fewer guests kept
longer, because the deliverable requires covering 104/109/110/105 every night and the disk genuinely does
not hold a second generation of all four. This is thinner than the task file's own suggested example
(`keep-last=3`/`keep-weekly=2`); that example does not fit this disk and is not what was created.

The one pre-existing manual backup of 104 (2026-09-23) was **not deleted** - `prune-backups` would
eventually count it against `keep-last=1` and remove it as the second-oldest 104 archive, which the task
rules this out. It was moved to `/var/lib/vz/dump-preserved/vzdump-lxc-104-2026_09_23-00_16_57.*` (same
disk, outside `local`'s managed `backup` content path - confirmed gone from `pvesm list local --content
backup` afterward), so retention never touches it.

**The job**, created with `pvesh create /cluster/backup`, confirmed via `pvesh get
/cluster/backup/rig-nightly` and `/etc/pve/jobs.cfg`:

    id rig-nightly, node serv1, schedule 03:30, vmid 110,104,109,105 (fixed processing order - the CTs
    first, VM 105 last, so a stall in 105 never delays the others), mode snapshot, compress zstd,
    storage local, prune-backups keep-last=1, repeat-missed 0, mailnotification failure (deprecated
    field, ignored), notification-mode notification-system (no target configured - no mail, no PVE
    notification-system message either; "mailnotification off" in practice), script
    /usr/local/bin/rig-backup-notify.

`pvescheduler` is `active`/`enabled`, so 03:30 tonight is this job's first real scheduled firing - not yet
observed at the time of writing (this task closes on the manual-run proof the deliverable explicitly
allows instead: "Trigger the job once now... using the same settings"). `rig-backup-stale-check.timer`
(next section) will say so within 12h if that first real firing does not happen.

**Visibility.** `devtools-stacks/host-scripts/rig-backup-notify`, installed at
`/usr/local/bin/rig-backup-notify` on serv1, reuses the exact channel every other host-resident guard on
serv1 already uses (`rig-notify-unit-failed`'s pattern: `pct exec 104 -- rig-notify`, falling back to
serv1's own local `rig-notify` - notices-file only there, no Telegram token on the hypervisor itself).
Two paths, both tested live:
- As the job's vzdump `--script` hook: only `job-abort` and `backup-abort` call `notify()`; every other
  phase (`job-init`, `job-start`, `backup-start`, `backup-end`, `job-end`, ...) is a silent no-op, proven
  by calling all three directly - `job-init`, `backup-start snapshot 110` and `job-end` printed and
  notified nothing, `backup-abort snapshot 999` recorded a notice.
- `rig-backup-stale-check.timer` (`OnBootSec=10min`, `OnUnitActiveSec=12h`), independent of the job
  entry or `pvescheduler` even existing: `rig-backup-notify --check-stale` compares the newest
  `vzdump-*-<vmid>-*` archive per guest against 36h. Run live, before the manual 104 backup was moved
  out of `local`'s dump directory and before 109/105 had ever been backed up at all: correctly named 104
  (96.3h old), 109 and 105 (no backup found) as stale, said nothing about 110 (fresh from the proof run
  below), and recorded one combined notice - `notices.jsonl` shows it, Telegram itself was muted only
  because the panel already has `notify_infra` switched off, an existing, orthogonal setting. After the
  manual backup's move, the same check would read 104 as "no backup found" too, same as 109/105, until
  tonight's job writes a fresh one for all four - the intended behaviour: a relocated, preserved archive
  must not read as a current one.

**Proof (LXC 110, the smallest guest).** `vzdump 110 --mode snapshot --compress zstd --storage local
--notes-template 'rig-backup nightly job proof-run'`: finished in 54s, guest never stopped (`pct status
110` stayed `running` throughout), archive `vzdump-lxc-110-2026_09_27-00_33_07.tar.zst`,
9,598,395,554 B. Restored to a spare CT: `pct restore 190 <archive> --storage local-lvm --unique 1`
(same storage as the original, per the deliverable; `--unique` for a fresh MAC) - then, **before ever
starting it**, `pct set 190 --onboot 0` and `pct set 190 --net0 name=eth0,bridge=vmbr0,link_down=1` so it
could not clash with the live 110 at its real DHCP address. `pct start 190` came up; `systemctl
is-system-running` first read `starting` because `networking.service` was retrying DHCP against the
deliberately-severed link (expected, not a restore fault) - stopping that one unit gave `running` (rc 0).
`systemctl is-active ollama` → `active`; `df -h /` inside CT 190 showed 13G used, matching the original
guest's 12.38 GiB. `pct stop 190 && pct destroy 190` - confirmed gone from `pct list`.

**Second copy: none, for now - by measurement.** MEGA (mounted on devtools/CT 109 at
`/mnt/pve/mega-domains` → `/mnt/mega`) measured 32 GiB total, 29 GiB used, **1.1-1.2 GiB free (97%
full)** - checked twice, consistent - nowhere near the ≈43.3 GiB/night this set runs, not even large
enough for 110 alone (8.94 GiB). No other machine in this rig is independent of serv1's own NVMe: VM 105
(the "app host") is itself a guest on the same disk this backup job protects against, so copying backups
there fails the entire point of a second copy. Recommendation: either free real, dedicated space on MEGA
(sized for at least one full nightly set with slack, so ≥60-70 GiB) or provision genuinely separate
physical storage (NAS/USB/object store) of similar size - whichever the owner chooses to invest in. Not
implemented here, per the task's own instruction.

**A neighbouring problem, not fixed here**: every `vzdump`/`pct restore`/`pvesm status` call during this
task printed a thin-pool overcommit warning on `local-lvm` (`pve/data`'s thin pool is nominally
provisioned to 414.01 GiB against 16.00 GiB really free in the volume group; the pool itself already
reads 84.30% used, under this task's own 25%-free floor) - filed separately as
`docs/TASKS/proposed/rig-host-2026-09-27-the-guest-disk-pool-is-thin-provisioned-past-its-own-free-
space.md`, since it is one layer below anything a backup schedule protects and was not created or
touched by this task.
