---
id: rig-host-2026-10-11-vm-105-reset-itself-and-left-no-trace
project: free-llm-studio
source: operator
severity: important
depends_on: []
evidence:
  - "VM 105 rebooted at 2026-10-11 17:14:55 UTC (20:14:55 serv1 local time). journalctl --list-boots: boot -1
    has its last entry at 17:14:55 and boot 0 starts at 17:16:27. The guest journal simply stops: there is no
    shutdown sequence, so it was not a clean reboot."
  - "It was not Proxmox. The QEMU process for 105 has been running since Sep 27 01:14:43, and the
    /var/log/pve/tasks index has no stop or reset for 105. The guest has kernel.panic=0, so a panic would
    have hung the guest, not rebooted it. The reset came from inside the VM: a triple fault, a guest-issued
    reset, or something with root."
  - "Signs beforehand: none in the guest journal (no OOM, hung task, soft lockup or RCU stall) and none in
    serv1's kernel log. serv1's journal is silent from 20:15:01 to 20:16:15, then `nfs: server
    192.168.1.247 not responding`, which was the VM coming back."
  - "Load at the time: two pie-js agents were running e2e on proj-test slots 1 and 2 at once (Playwright plus
    Chromium; e2e-mobile is capped at 3g). Earlier scopes that day peaked at 2-2.3 GB each. Apps ran as
    usual. The VM has memory 14336 MB with balloon 8192, so the host can squeeze it to 8 GB."
  - "serv1 at 21:48 the same day, with 105 ballooned to its full 14305 MB: 30 GB total, 24 GB used,
    6 GB available. The host, not the guest, is the side with little room left."
  - "/sys/fs/pstore and /var/lib/systemd/pstore are empty, and nothing captures the serial console, even
    though the kernel already prints to ttyS0 (console=ttyS0,115200)."
acceptance: "(1) The next unexpected reset of 105 leaves its reason somewhere readable after the reboot: the
  guest's serial console is logged on serv1 to a rotated file, and/or pstore/ramoops holds the last kernel
  messages; (2) the journal on 105 is persistent and synced often enough that the last minute before a
  reset survives (SyncIntervalSec measured); (3) the memory a guest can lose to ballooning is checked
  against what two e2e slots plus the apps need at peak, and the result is written down; (4) proj-test
  refuses to run a second e2e while one is running if (3) shows the two do not fit. Proven by a deliberate
  `echo b > /proc/sysrq-trigger` on a test VM or in a maintenance window the owner approves, with the
  captured log shown."
generated_by: operator
priority: P1
estimate_h: 2
triage: "rig-serial-log plus unit and test shipped (8357a8c1 (archive: «rig-apphost-guard: start/reset the app host from the hypervisor…»)), install on serv1 unverified; guest journald sync drop-in only in docs/research/2026-10-13-vm105-recovery.md; no balloon-vs-e2e peak check, no e2e gate, no reset proof (2026-10-18)"
---

# VM 105 reset itself and left no trace

The app host went down for about 90 s in the middle of a test run, and it came back without saying why.
The rooms, the demos and the NFS share that 109 reads all depend on it. One unexplained reset can be put
down to bad luck. A second one, with nothing captured, would leave us just as uninformed as now.

The first step is to make the next reset readable: a serial console log on serv1, pstore, and a persistent
journal. After that, check the one suspicious condition from this time, two e2e slots running at once on a
VM that can be ballooned down to 8 GB. Any reboot of 105, including a deliberate one to prove the capture
works, needs the owner's approval first.

## Audit 2026-10-26 (PARTLY)

Met: acceptance 1 - rig-serial-log@105.service is active on serv1 (and rig-apphost-guard watches 105). 105 now has memory 11264 MB with balloon 8192. Remains: the guest journald sync setting (only in docs/research/2026-10-13-vm105-recovery.md), the written balloon-vs-two-e2e peak check, the proj-test refusal of a second e2e, and the deliberate reset proof.
