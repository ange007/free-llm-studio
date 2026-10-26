---
id: rig-host-2026-10-03-backups-share-the-thin-pool-with-every-guest
project: free-llm-studio
source: incident
severity: important
evidence:
  - "2026-10-03 ~20:00 UTC pve/data reached 100%: VM 105 io-error, LXC 109 and 110 remounted read-only (ext4
    emergency_ro), 111 I/O errors in dmesg incl. LXC 104 (dm-6). Recovered by fstrim /mnt/backup (46.4 GiB), qm
    resume 105, pct stop/e2fsck/start of 109 and 110 (owner approved), pct fstrim of all guests (~91 GiB)."
  - "The `backup` storage created 2026-09-30 is a 150G thin LV inside pve/data; the sum of thin sizes is 515 GiB on a
    338 GiB pool (lvcreate warned). Nightly vzdump writes ~25-30 GiB; keep-last=2 deleted old dumps but with no
    discard the blocks never returned, so the LV reached 143 GiB used for 101 GiB of files."
  - "rig-storage-guard warned daily, into the muted `infra` category. Fixed 95d0f5d (archive: «fix: a full thin pool can no longer pass silently»): discard on /mnt/backup, daily
    rig-guest-trim, hourly guard, critical at 90% which bypasses a muted category."
  - "After the fixes the pool sits at 85%; backups are ~103 GiB of it."
acceptance: "(1) backups live outside pve/data: another disk, a NAS share, or the existing off-host-copy task (owner
  chooses; options with sizes and cost listed); (2) until then, the backup LV is sized so that pool data <= 75% with a
  full nightly run in flight, or keep-last drops to 1 for the large guests (105, 109); (3) the owner decides whether
  `infra` notices stay muted - storage critical bypasses it either way; (4) a restore drill for one guest proves the
  backups are usable."
generated_by: incident
proposed_on: 2026-10-03
priority: P1
estimate_h: 3
triage: "Pool-full fixes shipped (95d0f5d5 (archive: «fix: a full thin pool can no longer pass silently») critical bypass, discard, guest-trim, keep-last=1); restic state backup built (rig/state-backup-*.py) but /mnt/backup is still a pve/data LV; no off-pool disk, no guest restore drill, infra-mute decision open (2026-10-18)"
---

# Backups share the thin pool with every guest

The backups that should protect the guests were what filled the pool and took them down.

## Audit 2026-10-26 (REAL)

Measured 2026-10-26: /mnt/backup is still the LV pve/backup (150 GB, 42 % used, 58 GB) inside the same thin pool as every guest (pool 73 % full), so a pool-full event takes the backups with the guests. The restic state backup and keep-last=1 exist; no off-pool disk, no guest restore drill, infra-mute decision still open.

**Owner, 2026-10-26:** "поки нічого" - asked with the measured state (pve/data 73.26%, ~440 GB promised on 338 GB; the backup LV 150 GB is a thin volume in the same pool, 41% used; rig-backup offsite to MEGA built but not enabled: no owner passphrase slot). Left as is by the owner; do not ask again without a new measurement (pool past 85%, or a backup failure).
