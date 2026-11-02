---
id: rig-host-2026-11-02-a-nightly-backup-that-fell-in-an-outage-is-not-run-after-boot
project: free-llm-studio
status: proposed
priority: P2
severity: minor
source: measurement
estimate_h: 1
evidence:
  - "serv1 /etc/pve/jobs.cfg (read 2026-11-02): vzdump job `rig-nightly` (110,104,109,105, schedule 03:30) has `repeat-missed 0`; `home-nightly` has no repeat-missed either"
  - "serv1 was down 2026-11-01 19:15 EET - 2026-11-02 10:43 EET, across the 03:30 run: no archive was made, and rig-backup-stale-check failed at 10:53 and 11:26 (guest archives over their limit) until the next nightly"
  - "rig/state-backup-hypervisor.py:212 creates the job with `--repeat-missed 0`"
acceptance: "the rig's nightly vzdump job is created with `--repeat-missed 1` by the installer that owns it (rig/state-backup-hypervisor.py or its successor), so a run missed while the host was down starts after boot; a test pins the flag; the live job is changed by that installer, not by hand"
---

# A nightly backup that fell in an outage is not run after boot

Found while fixing rig-bridge-2026-11-02-after-an-unclean-host-stop-the-rig-resumes-where-it-stood (its "Out of scope: the backup
schedule itself"). Proxmox runs a missed job at boot only with `repeat-missed 1`; the rig's job is created with `0`, so after an
outage over 03:30 the guests stay without a fresh archive for a day and the stale check fails twice, correctly, waiting for a person.

## What changes

The job's installer passes `--repeat-missed 1` (Proxmox `pvesh create /cluster/backup ... --repeat-missed 1`). The stale check stays
as it is: an archive older than its limit is a true fact.
