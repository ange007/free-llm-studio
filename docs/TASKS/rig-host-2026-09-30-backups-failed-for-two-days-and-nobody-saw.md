---
id: rig-host-2026-09-30-backups-failed-for-two-days-and-nobody-saw
project: free-llm-studio
source: measurement
severity: major
evidence:
  - "2026-09-30: the last good backup of devtools 109 (bridge, panel, canvas) was 2026-09-27 03:41. On
    09-28 it failed in tar, with serv1's root filesystem (storage `local`, /var/lib/vz/dump) at about 95%
    and 68 GB of archives in it, and the failure left the snapshot `vzdump` behind with 109 locked
    `snapshot-delete`. On 09-29 it failed at once: 'CT is locked (snapshot-delete)'. App host VM 105
    also failed on 09-29 ('vma_queue_write: write error - Broken pipe', out of space)."
  - "rig-backup-notify recorded both failures as notices, but Telegram infra notices are muted on the
    panel (notify_infra), and the notices feed has no action tier for a backup failure. Nobody saw it."
  - "The same day 109's own disk was 100% full (125 MB free of 40 GB): containerd images 22 GB, /root 11 GB."
  - "Fixed by hand 2026-09-30: unlocked 109 and deleted the stale snapshot; grew 109 rootfs 40 -> 70 GB
    online; created thin LV pve/backup (150 GB, ext4, /mnt/backup) as Proxmox storage `backup`; moved
    the 24 archives there (serv1 root 95% -> 20%); pointed rig-nightly and home-nightly at `backup`,
    rig-nightly keep-last=2 with exclude-path /var/lib/containerd; started fresh backups of 109 and 105."
  - "lvcreate warned: the sum of thin volume sizes (515 GiB) exceeds pool pve/data (338 GiB). Real use is
    about 52% before the backups, and about 75% with them. A thin pool that fills stops every VM."
acceptance: "(1) a backup failure, or a guest with no successful backup in 26 h, raises one action-tier notice
  on the panel (not muted by notify_infra) naming the guest and the error; (2) a daily check raises a warn
  notice when the thin pool pve/data passes 80% data or 60% metadata, when any guest root filesystem passes
  85%, or when serv1's root or the backup storage passes 85%; (3) the panel's rig-status strip shows the last
  backup per guest and the pool usage; (4) an off-host copy of the latest backup of 105 and 109 is decided
  with the owner (target and schedule); proven by a forced-failure test run and a threshold test."
generated_by: measurement
proposed_on: 2026-09-30
priority: P1
estimate_h: 2
triage: "Items 1-2 done and tested (75e7e87c (archive: «fix: a backup failure names the guest and the error; a daily storage…»), 95d0f5d5 (archive: «fix: a full thin pool can no longer pass silently»)); off-site copy code and tests exist (8f3320bd (archive: «feat: state backup - restic per host, manifests per component, a…»), ef380ff8 (archive: «fix: state backup pre-install review - off-site copy reaches the…»)) but live install and owner decision unverified; panel last-backup-per-guest strip (3) not built (2026-10-18)"
---

# Backups failed for two days and nobody saw

The rig backed up its own hosts, then silently stopped: it ran out of space, left a lock behind, and
sent notices into a muted channel. The backup storage now sits in the same thin pool as the guests, so
the pool itself must be watched.

## Status 2026-09-30 - items (1) and (2) VERIFIED; (3) panel strip and (4) off-host copy remain open

(1) `rig-backup-notify`: the backup-abort notice now appends the vzdump log's last ERROR line (or last
line) for that guest, and `--check-stale` defaults to 26 h (was 36). Severity is `--urgent` = tier
`action` (rigcore NOTICE_TIER); `notify_infra` only mutes the Telegram leg, never the notices feed.
Live proof on serv1: `rig-backup-notify backup-abort snapshot 109` -> row `severity urgent, source
rig-backup-notify, text "... guest 109 FAILED (mode snapshot) on serv1: <log line>"` in CT 104's
notices.jsonl while Telegram said "muted: notify_infra".
(2) New `rig-storage-guard` (+ .service/.timer, daily 05:15 +-15 min): thin pool pve/data >80% data or
>60% metadata, serv1 `/` or /mnt/backup >85%, root fs of 104,105,109,110 >85% (stopped/unreadable guests
skipped, not guessed). Warn tier (`--severity warning --kind storage-threshold`). Live: real run rc=0 with
pool 76.3%, and forced proofs: DATA_LIMIT lowered to 50 flags "thin pool pve/data data 76.3% (limit
50%)"; `--pool pve/nonexistent` -> rc 1 and a recorded notice.
Installed by `rig/.backup-failures-name-the-error-and-storage-guard.py` (anchored hunks; idempotent);
md5 live == repo: rig-backup-notify 222b14aa..., rig-storage-guard 55c0ef4c..., service e847dd05...,
timer b5e776df.... Tests: tests/test_rig_storage_guard.py (12), tests/test_rig_backup_notify_names_the_
guest_and_the_error.py (6, incl. pre-fix regression); tier 1 green on 109 slot hostfix.
Known: VM 100's `/dev/root` reads 100% by design (tiny boot partition), so 100 is not in the default
guest list.

## Audit 2026-10-26 (PARTLY)

Met: items 1-2 (rig-backup-notify, rig-storage-guard, tests); backups run daily and succeed (rig-backup 02:50, rig-backup-store 05:30 on 24, 25, 26 October; vzdump of 105 on 2026-10-26 03:37, 100 04:31). Remains: (3) the panel rig-status strip with last backup per guest and pool use is not built (no last_backup field in the panel), and (4) the off-site copy decision and install (offsite code exists, 8f3320bd, ef380ff8; nothing in /etc/rig.conf names a target).
