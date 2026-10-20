---
id: rig-host-2026-09-27-deleted-models-never-leave-the-thin-pool
project: free-llm
source: owner-request
severity: high
depends_on: []
evidence:
  - "**Measured 2026-09-27 01:40 EEST on serv1.** `lvs` showed pool `pve/data` at 84.34% (285 of 338 GiB),
    while `df -h /` inside the guests showed far less in use: CT 110 llm-local 13G used vs 72G mapped,
    CT 104 gateway 19G used vs 62G mapped. The difference is model files deleted inside the containers
    whose blocks were never discarded."
  - "`pct fstrim 110` -> `66 GiB trimmed`, `pct fstrim 104` -> `60.2 GiB trimmed`. Pool after all trims:
    42.7%. The two free-llm guests held ~126 GiB of the ~140 GiB of dead blocks on the whole host."
  - "The host `fstrim.timer` is enabled but does not reach LXC rootfs volumes; only `pct fstrim <id>` does.
    Since 2026-09-27 the host runs `/usr/local/sbin/guest-fstrim` weekly (Sun 05:30, `/etc/cron.d/guest-fstrim`).
    That is general host maintenance, not part of this rig."
status: rejected
closed_on: 2026-10-18
triage: "Already fixed by 95d0f5d5 (archive: «fix: a full thin pool can no longer pass silently») (fix: a full thin pool can no longer pass silently, 2026-10-03): host-scripts/rig-guest-trim runs daily at 02:30 (pct fstrim for every running CT, fstrim -a in running VMs, /mnt/backup mounted with discard) and rig-storage-guard runs hourly and sends a critical notice at 90%+ that a muted category cannot silence. Not done: refusing a model pull above a pool threshold - install-local-model.sh runs inside the guest, which cannot see the hypervisor pool, so the hourly guard is the control (2026-10-18)"
---

# Deleted models never leave the thin pool

## Why it matters

`local-lvm` is a thin pool shared with Home Assistant (VM 100) and every other guest. When it fills,
every guest on it gets write errors at once. Pulling and dropping models in CT 110 / CT 104 is the one
workload on this host that writes and deletes tens of GiB at a time, so between two weekly host trims a
couple of model swaps can push the pool back past 80%.

## What to do

- After any step of this rig that removes model files (model swap, `install-local-model.sh` re-runs,
  `ollama rm`, cache cleanup), return the space with `pct fstrim <ctid>` on the host.
- Before pulling a model, check the pool (`lvs --noheadings -o data_percent pve/data`) and refuse above a
  threshold instead of finding out through I/O errors.

## Acceptance

Pulling and then removing a 10+ GiB model leaves `pve/data` data_percent within 1% of where it started.

## Closed 2026-10-18 (triage): already fixed by 95d0f5d5 (archive: «fix: a full thin pool can no longer pass silently»)

Already fixed by 95d0f5d5 (archive: «fix: a full thin pool can no longer pass silently») (fix: a full thin pool can no longer pass silently, 2026-10-03): host-scripts/rig-guest-trim runs daily at 02:30 (pct fstrim for every running CT, fstrim -a in running VMs, /mnt/backup mounted with discard) and rig-storage-guard runs hourly and sends a critical notice at 90%+ that a muted category cannot silence. Not done: refusing a model pull above a pool threshold - install-local-model.sh runs inside the guest, which cannot see the hypervisor pool, so the hourly guard is the control
