---
id: rig-host-2026-10-03-the-thin-pool-is-full-and-takes-vm-105-and-lxc-109-down
project: free-llm
source: measurement
severity: major
evidence:
  - "Hypervisor serv1, 2026-10-03 ~23:00 EEST (20:00 UTC): `lvs pve/data` Data% 100.00 (twi-aotzD-, 337.86 GiB, metadata 3.87%); `pvesm status` local-lvm 354275328 of 354275328 KiB used."
  - "`qm status 105` = io-error; 192.168.1.247 does not answer ping; kernel: `Buffer I/O error on device dm-6`, `nfs: server 192.168.1.247 not responding, timed out`; `ls /mnt/mega` on 109 hangs; `df` on serv1 hangs on /mnt/pve/mega-domains."
  - "LXC 109 root is `ext4 rw,relatime,stripe=16,emergency_ro`: `touch /var/lib/x` -> Read-only file system. rig-autodispatch on 109 died with `OSError(30, 'Read-only file system')` at 19:59:16 UTC; model-outcomes sat in an NFS wait (state D, rpc_wait_bit_killable)."
  - "LXC 104 is still writable. Largest allocations: backup 95%, vm-109-disk-0 85%, vm-100-disk-0 83%, vm-106-disk-0 83%."
acceptance: "`lvs pve/data` Data% below 85, VM 105 running, 109 root mounted rw, the 15-minute timers on 109 succeeding."
generated_by: claude (host-fixes agent)
proposed_on: 2026-10-03
---

## Why

Everything on the rig hangs or goes read-only when the pool that backs the guests is out of blocks. Not caused by
the four host fixes (their installs wrote a few KB; a test slot on 109 is 124 MB), but it was found while verifying
them and blocks their live proof.

## What a person has to decide

Free space in the pool (old test slots under /var/lib/rig-slots on 109, ~100-330 MB each; `fstrim` of the guests;
the backup LV; a bigger pool), then remount 109 rw (`pct reboot 109` or `mount -o remount,rw /` inside) and start VM 105.
Stopping or restarting guests and deleting backups is the owner's call, so nothing was done here.

## Closed 2026-10-11

Resolved: checked 2026-10-11 on serv1, lvs pve/data reports Data 74.13 % (below the 85 % the task asks for), VM 105 and LXC 109 are running with 109's root rw, and a daily storage guard (95d0f5d5 (archive: «fix: a full thin pool can no longer pass silently»), rig-storage-guard) exists. Capacity planning of the pool is carried by the open backups-share-the-thin-pool task.
