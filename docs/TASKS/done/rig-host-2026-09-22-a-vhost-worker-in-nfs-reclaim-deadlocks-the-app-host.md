---
id: rig-host-2026-09-22-a-vhost-worker-in-nfs-reclaim-deadlocks-the-app-host
project: free-llm
source: measurement
severity: critical
depends_on: []
blocked_on: "one maintenance window on serv1 with the rooms stopped. The acceptance clause below needs
  `/mnt/pve/mega-domains` unmounted, and it cannot be: `lsof +D` on 2026-09-22 22:0x found six live
  processes with their cwd inside it (uid 10001, i.e. inside CT 101/109, which bind-mount the tree -
  worktrees for @foundation, vicus, pie-js and kontrl, plus kontrl and JQueryFormStyler-Modern
  themselves). Detection, alerting and a runnable recovery are installed and proved (see the
  2026-09-22 22:1x evidence entries); the structural fix is what is still owed."
evidence:
  - "2026-09-22 ~01:50 the whole rig stopped: 192.168.1.247 (VM 105, app host) answered no ping, `docker
    ps -a` on devtools (192.168.1.232) hung, `agent-canvas` was gone from `docker ps`, and
    `docker cp` failed with `error while creating mount source path '/mnt/mega': mkdir /mnt/mega: file
    exists`. serv1 (192.168.1.152) load average 22.7 rising to 26.6."
  - "The guest was **healthy the whole time**. Through the guest agent: `192.168.1.247/24 on eth0`,
    `free -m` 13916 total / 11030 available, `uptime` load 0.14, `systemctl is-active nfs-server` =
    `active`. So this is not the 2026-08-26 OOM incident repeating - nothing on the guest was wrong."
  - "The break is the host-side data path. `bridge fdb show | grep 02:a8:8a:eb:7d:cf` returned nothing,
    `ip neigh show 192.168.1.247` said `INCOMPLETE`, and the counters were frozen in both directions:
    guest `eth0` TX 21368623 unchanged over 5 s, host `tap105i0` rx_packets 19597787 / tx_packets
    21368624 unchanged over 5 s. `tap105i0` itself was UP, PROMISC, `master vmbr0 state forwarding`."
  - "The stack of tid 2092 (`vhost-2042`, the vhost-net worker thread of VM 105's QEMU, pid 2042) names
    the deadlock exactly:
    `rpc_wait_bit_killable <- rpc_wait_for_completion_task <- _nfs4_proc_delegreturn <-
    nfs4_proc_delegreturn <- nfs_do_return_delegation <- nfs_inode_evict_delegation <- nfs4_evict_inode
    <- evict <- prune_icache_sb <- super_cache_scan <- do_shrink_slab <- shrink_slab <- shrink_one <-
    shrink_node <- do_try_to_free_pages <- try_to_free_pages <- __alloc_frozen_pages_noprof <-
    alloc_pages_mpol <- alloc_pages_noprof <- alloc_skb_with_frags`."
  - "Read bottom-up: the vhost worker allocated an skb for a guest packet, fell into direct reclaim, the
    shrinker chose the NFS superblock, evicting an NFS inode required returning an NFSv4 delegation - and
    the NFS server it must reach to return it is **VM 105 itself**, whose packets are moved by this very
    thread. `/sys/kernel/debug/sunrpc/rpc_clnt/*/tasks` shows the RPCs parked at
    `a:call_connect_status q:xprt_sending` against `clnt[192.168.1.247:2049]` - DELEGRETURN, ACCESS,
    SEQUENCE, SECINFO_NO_NAME."
  - "`soft,timeo=150,retrans=3` did not save it, contrary to what [[nfs-hard-deadlock]] concluded after
    2026-08-26. The mount also carries `fatal_neterrors=none`, which makes a network error a retry rather
    than a fatal condition, so the soft timeout never fires while the send keeps failing."
  - "Three non-destructive recoveries were tried and **all failed**, in this order: (1) bouncing `eth0`
    inside the guest through the guest agent - the guest reported the link back up with its address, the
    FDB stayed empty; (2) `umount -f -l /mnt/pve/mega-domains` on serv1 - the in-flight RPCs outlived the
    detached superblock, wchan unchanged after 10 s; (3) `ip neigh replace 192.168.1.247 lladdr
    02:a8:8a:eb:7d:cf dev vmbr0 nud permanent` to let the send succeed into a black hole so the soft
    timeout could fire - watched for 120 s, wchan still `rpc_wait_bit_killable`."
  - "There is no clean way out left. `qm shutdown 105 --timeout 240` answered `VM quit/powerdown failed`,
    and the QEMU main thread is itself blocked: `__vhost_worker_flush <- vhost_dev_flush <-
    vhost_net_ioctl <- __x64_sys_ioctl` - waiting for the same wedged worker. The guest agent, which
    answered at 22:55, answers `QEMU guest agent is not running` by 02:05. QMP and QGA both run through
    that thread."
  - "**RUN LIVE 2026-09-22 22:04-22:20 EEST. Detection is installed and armed; prevention is not, and
    the distinction is the point.** `rig-vhost-nfs-guard.timer` runs every 30 s on serv1 and reads the
    three files that prove the topology without touching the mount: `/proc/self/mountinfo` (the export
    and its `addr=`), `/proc/net/arp` (192.168.1.247 -> `02:a8:8a:eb:7d:cf`) and `/proc/1935/cmdline`
    (`virtio-net-pci,mac=02:A8:8A:EB:7D:CF`). It then reads the wchan and state of every `vhost-*`
    thread of that guest's QEMU. Live output: `topology: /mnt/pve/mega-domains is mounted from
    192.168.1.247 = VM 105 (02:a8:8a:eb:7d:cf), whose packets this host moves in vhost-1935;
    fatal_neterrors=none | 2 vhost/QEMU threads, none wedged`. Installed alongside:
    `rig-vhost-nfs-unwedge` (the recovery, refuses to act without `--i-accept-the-unclean-stop`),
    `rig-notify@.service` + `rig-notify-unit-failed` (serv1 had no notify template at all), and
    `OnFailure=rig-notify@%n.service` drop-ins on all three hypervisor guards including the two from
    rig-host-32, which had none."
  - "**The healthy baseline, so the thresholds are measured rather than chosen.** 64 samples 10 s apart
    over 633 s, both running guests: `/proc/<qemu>/task/<tid>/wchan` was `vhost_task_fn` and state `S`
    in all 128 readings - one distinct value, no exceptions. `/sys/kernel/debug/sunrpc/rpc_clnt/*/tasks`
    empty in all 64. `nfs_inode_cache` 333308 objects, identical in all 64. Direct reclaim
    (`allocstall_normal` + `allocstall_movable`) moved 138 in total, mean 2.19 per 10 s sample, worst
    single sample 33; `/proc/pressure/memory` `full avg10` was 0.00 in 61 of 64 and peaked at 0.14. The
    guard's precursor thresholds - 500 stalls in one 30 s interval, `full avg10 >= 10` - are 15x the
    worst observed burst and 71x the observed peak. A first 120 s window had shown a delta of exactly 0;
    it was re-measured over ten times longer before any number was taken from it."
  - "**The existing guards were silent for the whole incident, and correctly so.** Read from the
    previous boot's journal: `rig-pvestatd-probe` ran every 30 s from 02:26 to 02:35 and finished clean
    every time - pvestatd never stalled, so it measured the wrong quantity for this fault.
    `rig-mega-mount-guard` only spoke (`DAMAGE: NOT MOUNTED`) from 02:26:57, i.e. after the operator had
    already run `umount -f -l` as recovery attempt 2; during the 35 minutes the mount was present and
    wedged it was quiet by design (`mounted but empty/hung -> report only`). So this fault had no
    detector at all until now."
  - "**Correction to this file: dropping `fatal_neterrors=none` is weaker than stated below.** The
    option is real - `ENETDOWN:ENETUNREACH` is present as a token in
    `/lib/modules/6.17.2-2-pve/kernel/fs/nfs/nfs.ko` beside `fatal_neterrors=none`, and the live value
    is the kernel's default, not something `/etc/fstab` sets (fstab carries only
    `soft,timeo=150,retrans=3,noatime,nofail,retry=3,_netdev,x-systemd.mount-timeout=240`). But it makes
    exactly two errnos fatal, and the incident produced neither: with `ip neigh` INCOMPLETE the send
    fails EHOSTUNREACH, and after the permanent neighbour entry was pinned (recovery attempt 3) the
    sends succeeded into a black hole and raised no error at all - which is precisely why that attempt
    was watched for 120 s with the wchan unchanged. It would have changed nothing on 22.09. The
    stronger option for the same maintenance window is `vers=3`: NFSv3 has no delegations, so the
    `nfs4_evict_inode -> nfs_inode_evict_delegation -> DELEGRETURN` edge - the one that closes the cycle
    - cannot exist at all."
  - "**One conservative preventive knob was applied, and it is a probability reduction, not a fix.**
    `vm.min_free_kbytes` was 67584 (66 MB), the kernel's boot default for this 30 GB host, sized before
    24 GB of it was committed to guests. Raised to 262144 (256 MB, 0.8 % of RAM) in
    `/etc/sysctl.d/61-rig-vhost-nfs-reclaim.conf`, so kswapd has headroom and the vhost worker's
    GFP_KERNEL skb allocation is likelier to be served from the free list than to descend into
    `try_to_free_pages`. Effective value proved by `sysctl -n vm.min_free_kbytes` -> 262144. This
    attacks arrow one of the cycle. It does not remove the cycle, and the guard reports the allocstall
    delta every 30 s so the effect is observable rather than assumed."
acceptance: "serv1 no longer mounts an NFS export served by a guest it hosts on the same vhost path - either
  the mount is gone, or it carries options under which a dead server cannot park an RPC forever (no
  `fatal_neterrors=none`), proved by reading `/proc/mounts` on serv1; and a deliberate blackhole of
  192.168.1.247:2049 leaves `cat /proc/<qemu-pid>/task/<vhost-tid>/wchan` empty after 60 s."
generated_by: measurement
proposed_on: 2026-09-22
status: done
outcome: "structural lever applied in the 2026-09-27 maintenance window: serv1's fstab mount is vers=3 (no NFSv4 delegations, so no DELEGRETURN wedge), VM 105 went 2 -> 4 cores; findmnt on serv1 and LXC 109 reads vers=3. Stalls themselves are tracked in rig-host-2026-09-27-rooms-run-their-tests-on-a-soft-nfs-mount-that-stalls."
---

# The hypervisor mounts a filesystem served by a guest, and moves that guest's packets in the thread that faults on it

[[nfs-hard-deadlock]] recorded the 2026-08-26 version of this and concluded that changing the mount to
`soft,timeo=150,retrans=3,nofail` had defused it. It has not. The 2026-08-26 cascade needed VM 105 to
die first; this one needs nothing to be wrong with VM 105 at all. It is enough that serv1 wanted one page
of memory inside the vhost worker while the NFS shrinker had an inode to evict.

The cycle is structural, not incidental:

    vhost-net worker for VM 105  ->  skb allocation  ->  direct reclaim  ->  NFS shrinker
             ^                                                                    |
             |                                                                    v
        VM 105's packets  <-  192.168.1.247:2049 must answer DELEGRETURN  <-  NFS server = VM 105

Nothing inside the cycle can break it, which is why all three non-destructive recoveries failed. The
real fix is to remove one arrow: serv1 must not mount `192.168.1.247:/opt/data/cloud/mega/Domains` at
all. It is a PVE storage (`/mnt/pve/mega-domains`); if the hypervisor genuinely needs the tree, it
should reach it by some path that does not traverse the guest's own virtio queue, or the storage should
be marked so PVE does not touch it. (Note, measured 2026-09-22: the storage is no longer in
`/etc/pve/storage.cfg` at all - the mount now comes from `/etc/fstab` and a generated
`mnt-pve-mega\x2ddomains.mount`, so "PVE storage" is no longer the lever. CT 101 and CT 109 bind-mount
it, and they are what actually needs the tree.)

~~Dropping `fatal_neterrors=none` is a second, weaker guard: it makes the soft timeout able to fire,
which would at least turn a permanent deadlock into a 45-second stall.~~ **This was wrong** - see the
correction in the evidence above. It makes ENETDOWN and ENETUNREACH fatal, and the incident raised
neither (EHOSTUNREACH from an INCOMPLETE neighbour, then no error at all once a permanent entry was
pinned). The second lever that would actually work is `vers=3`: NFSv3 has no delegations, so
`nfs4_evict_inode -> DELEGRETURN` - the edge that closes the cycle - cannot exist.

Until one of those is done, every recovery of VM 105 costs an unclean kill of its QEMU - the one action
[[crash-truncation-recovery]] says empties files across the MEGA tree.

## Recovery — now a script on the hypervisor, not something to re-derive at 02:00

On serv1 (192.168.1.152), as root:

    rig-vhost-nfs-unwedge --vmid 105                                  # read-only: state + the plan
    rig-vhost-nfs-unwedge --vmid 105 --run --i-accept-the-unclean-stop

It refuses twice before it can act: without `--i-accept-the-unclean-stop` it exits 2, and if no vhost or
main thread of that guest is actually wedged it exits 3 (both proved live 2026-09-22 22:1x against the
running VM 105 and against stopped VM 107; nothing was disturbed). The acceptance flag exists because
step 1 is the unclean QEMU stop that [[crash-truncation-recovery]] records as the thing that empties
files across the MEGA tree and then syncs the empties both ways. It needs a person's word.

What it does, which is what worked on 22.09 and on 26.08, in that order:

    kill -9 <qemu pid>      # the vhost worker is a thread of this process, and rpc_wait_bit_killable
                            # does return on a fatal signal - so this aborts the RPC rather than
                            # leaving the 2026-08-26 zombie
    # if <vmid>.scope survives, move the surviving thread out of it before starting:
    #   echo <tid> > /sys/fs/cgroup/cgroup.procs
    #   (a task in D state still migrates; the scope then disappears by itself and `qm start` stops
    #    failing with `timeout waiting on systemd`)
    # if QEMU then fails with "Device or resource busy":  ip link del tap<vmid>i0
    ip neigh del 192.168.1.247 dev vmbr0      # only if a permanent entry was pinned during diagnosis
    # only if QEMU still wedges in compaction (26.08 needed this, 22.09 did not), --thp-off:
    #   echo never > /sys/kernel/mm/transparent_hugepage/enabled
    qm start <vmid>

Afterwards, before trusting anything: check the MEGA tree for zero-length files rather than assuming the
idle guest wrote nothing.

The three gentle routes are recorded in the script's own docstring so nobody spends thirty minutes
rediscovering that they do not work: bouncing the guest's `eth0` (FDB stayed empty), `umount -f -l` on
serv1 (the in-flight RPCs outlived the detached superblock), and pinning a permanent neighbour so the
soft timeout could fire (wchan unchanged after 120 s).

## What is outstanding

The acceptance clause is **not** met and this file stays in `proposed/`. Specifically:

* `/proc/mounts` on serv1 still reads `192.168.1.247:/opt/data/cloud/mega/Domains ... nfs4 ...
  soft,fatal_neterrors=none,...`. Unchanged, deliberately: changing a mount option needs an unmount, and
  six live processes inside CT 101/109 had their cwd under that tree at the time. That is a maintenance
  window with the rooms stopped, not a running session's call.
* the blackhole test in the acceptance clause (`cat /proc/<qemu-pid>/task/<vhost-tid>/wchan` empty after
  60 s) is a deliberate reproduction of the fault and was not performed. It can only honestly be run in
  the same window, after the mount has been changed, with nothing working through the tree.

What *is* done: the fault is detected within 90 s and announced through `rig-notify`, the precursor
(direct reclaim on the hypervisor) is reported every 30 s, the recovery is a script rather than a
memory, and the probability of arrow one is lowered by `vm.min_free_kbytes`. Installed and proved by
`rig/.a-vhost-worker-in-nfs-reclaim-deadlocks-the-app-host.py`.
