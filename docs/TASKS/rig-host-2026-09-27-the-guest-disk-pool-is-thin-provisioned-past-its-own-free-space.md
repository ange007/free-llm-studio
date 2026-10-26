---
id: rig-host-2026-09-27-the-guest-disk-pool-is-thin-provisioned-past-its-own-free-space
project: free-llm-studio
source: measurement
severity: major
evidence:
  - "Found while setting up the nightly vzdump job (rig-host-2026-09-23-nothing-on-the-hypervisor-is-
    backed-up). Every `vzdump`/`pct restore`/`pvesm status` run on serv1 on 2026-09-27 printed: `WARNING:
    Sum of all thin volume sizes (414.01 GiB) exceeds the size of thin pool pve/data and the amount of
    free space in volume group (16.00 GiB)`, plus a standing `WARNING: Thin volume pve/vm-101-disk-0 maps
    28170649600 while the size is only 26843545600` on every single `pvesm`/`vzdump` call, unrelated to
    which guest was being touched."
  - "`pvesm status`: `local-lvm` (the thin pool every guest's rootfs lives on) is 354,275,328 KiB total,
    298,654,101 KiB used - 84.30% used, 15.7% free, already under the 25% floor this rig now holds its
    backup storage to, and this is the storage backups protect against losing, not the backup target
    itself."
  - "`lvs -o lv_name,lv_size,data_percent pve`: every guest disk is 77-99% full **inside its own thin
    volume** (100: 77.52%, 104: 77.22%, 105: 89.88%, 109: 99.18%, 110: 90.10%) - so the pool is not just
    thin-provisioned past its nominal size, the guests are close to using what they were nominally given
    too. `activation/thin_pool_autoextend_threshold` is unset (the WARNING says so on every call), so
    the pool will not auto-extend before it fills."
  - "Not fixed or touched by this session: the vzdump job that found it only reads from these volumes
    (a snapshot for the backup, briefly) and writes to the separate `local` storage - it does not change
    `local-lvm`'s overcommit at all. This is the pool guests run from, one layer below anything a
    backup schedule protects."
acceptance: "either the thin pool's nominal size no longer exceeds the volume group's real free space
  (shrink an oversized guest disk, migrate one guest's disk to different storage, or grow the volume
  group), or `activation/thin_pool_autoextend_threshold` is set to a value that gives a person time to
  react before the pool fills, and both changes are proven with `lvs`/`pvesm status` before and after,
  with no guest stopped to do it."
generated_by: measurement
proposed_on: 2026-09-27
priority: P1
estimate_h: 3
triage: "Monitoring only: rig-storage-guard warns at 80% data and 60% metadata, critical at 90% (75e7e87c (archive: «fix: a backup failure names the guest and the error; a daily storage…»), 95d0f5d5 (archive: «fix: a full thin pool can no longer pass silently»); test_rig_storage_guard.py) and rig-guest-trim; overcommit and autoextend threshold unchanged, no repo proof of either fix (2026-10-18)"
---

# The guest disk pool is thin-provisioned past its own free space

Found as a side effect while proving `rig-host-2026-09-23-nothing-on-the-hypervisor-is-backed-up`: every
`vzdump`, `pct restore` and `pvesm status` call against serv1 printed a thin-pool overcommit warning that
had nothing to do with the guest being backed up or restored. `pve/data`'s thin pool is nominally
provisioned for 414.01 GiB of guest disks (100, 104, 105, 109, 110 and the unused 101/102/103/106/107
disks) against a volume group with only 16.00 GiB genuinely free once every disk's *nominal* size is
counted, and every guest's disk is independently 77-99% full inside its own allocation. `pvesm status`
on the pool itself (not the backup target) already reads 84.30% used - under the same 25% floor the new
backup job was sized against.

This is a standing risk independent of backups: if enough guests write enough new data at once, the pool
can run out of real space with no guest anywhere near its own configured disk limit, which corrupts
whatever was writing at the time - potentially several guests together, since the pool is shared. A
scheduled backup does not create this risk and does not fix it either; it was simply the tool that kept
printing the warning loudly enough to notice. Worth its own measurement and its own fix, not folded into
the backup task that happened to surface it.

## Audit 2026-10-26 (REAL)

Measured 2026-10-26 on serv1: pve/data 337.86 GB at 73.16 % data and 3.02 % metadata; thin volumes provisioned 150 (backup) + 32 + 25 + 40 + 72 + 70 + 40 + 4 + 4 = about 440 GB on a 338 GB pool, about 130 % overcommit; VG free 16 GB so autoextend has little to extend into. rig-storage-guard warns at 80 %/60 % but neither the overcommit nor an autoextend setting changed.

**Owner, 2026-10-26:** "поки нічого" - asked with the measured state (pve/data 73.26%, ~440 GB promised on 338 GB; the backup LV 150 GB is a thin volume in the same pool, 41% used; rig-backup offsite to MEGA built but not enabled: no owner passphrase slot). Left as is by the owner; do not ask again without a new measurement (pool past 85%, or a backup failure).
