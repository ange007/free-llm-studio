#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Detect the vhost/NFS-reclaim cycle on serv1 before it closes, and write down the way out of it.

WHAT HAPPENED
-------------
2026-09-22 01:50 the whole rig stopped. VM 105 (the app host, 192.168.1.247) answered no ping, `docker
ps` on 109 hung, serv1's load average went 22.7 -> 26.6. The guest was healthy throughout: through the
guest agent, `free -m` 13916 total / 11030 available, load 0.14, `nfs-server` active. The break was on
the hypervisor side of the wire: `bridge fdb show | grep 02:a8:8a:eb:7d:cf` returned nothing, `ip neigh
show 192.168.1.247` said INCOMPLETE, and `tap105i0` rx/tx counters were frozen in both directions over
5 s while the interface itself was UP, PROMISC and `master vmbr0 state forwarding`.

The stack of tid 2092 (`vhost-2042`, the vhost-net worker of VM 105's QEMU, pid 2042) named the cycle:

    rpc_wait_bit_killable <- rpc_wait_for_completion_task <- _nfs4_proc_delegreturn <-
    nfs4_proc_delegreturn <- nfs_do_return_delegation <- nfs_inode_evict_delegation <-
    nfs4_evict_inode <- evict <- prune_icache_sb <- super_cache_scan <- do_shrink_slab <-
    shrink_slab <- shrink_one <- shrink_node <- do_try_to_free_pages <- try_to_free_pages <-
    __alloc_frozen_pages_noprof <- alloc_pages_mpol <- alloc_pages_noprof <- alloc_skb_with_frags

Bottom-up: the vhost worker allocated an skb for a guest packet, fell into direct reclaim, the shrinker
chose the NFS superblock, evicting an NFS inode required returning an NFSv4 delegation - and the NFS
server that must answer DELEGRETURN is VM 105 itself, whose packets are moved by this very thread.

    vhost-net worker for VM 105  ->  skb allocation  ->  direct reclaim  ->  NFS shrinker
             ^                                                                    |
             |                                                                    v
        VM 105's packets  <-  192.168.1.247:2049 must answer DELEGRETURN  <-  NFS server = VM 105

MEASURED ON serv1, 2026-09-22 21:57 - 22:20 (this is the reasoning, not a guess)
--------------------------------------------------------------------------------
The topology is still exactly as the incident left it, and it is machine-readable:

  * `/proc/self/mountinfo`: `192.168.1.247:/opt/data/cloud/mega/Domains` on `/mnt/pve/mega-domains`,
    `nfs4 ... soft,fatal_neterrors=none,timeo=150,retrans=3,addr=192.168.1.247`.
  * `/proc/net/arp`: 192.168.1.247 -> `02:a8:8a:eb:7d:cf`.
  * `/proc/1935/cmdline`: `virtio-net-pci,mac=02:A8:8A:EB:7D:CF,netdev=net0,...`, and
    `/run/qemu-server/105.pid` is 1935.
    Those three files, all procfs or tmpfs and none of them capable of blocking, are enough to prove
    "this hypervisor mounts NFS from a guest it is hosting" without touching the mount.

  * the vhost worker is a thread of QEMU on this kernel (6.17.2-2-pve, `vhost_task`), not a standalone
    kernel worker: `/proc/1935/task/1996/comm` = `vhost-1935`. That is where the incident's tid 2092
    lived too (`vhost-2042` under pid 2042).
  * healthy value of `/proc/1935/task/1996/wchan`, sampled every 10 s for 633 s across both running
    guests (64 samples x 2 threads = 128 readings): `vhost_task_fn`, state `S`, with **no exceptions**
    - the sampled column has exactly one distinct value. The incident's value was
    `rpc_wait_bit_killable`, state `D`. The two are not close, which is why this needs no clever
    threshold - any state `D` on a vhost thread of a self-serving guest is the fault, and two
    consecutive samples is only there to refuse a one-off.
  * `/sys/kernel/debug/sunrpc/rpc_clnt/*/tasks`: **empty**, all 64 samples. During the incident it
    carried DELEGRETURN / ACCESS / SEQUENCE / SECINFO_NO_NAME at `a:call_connect_status q:xprt_sending`
    against `clnt[192.168.1.247:2049]`. Empty vs. parked is again not a close call.
  * the loaded gun, i.e. the cycle's first arrow: `allocstall_normal` + `allocstall_movable` = 25985
    direct-reclaim stalls since boot (19 h 22 m). Over the 633 s baseline the total moved by **138**,
    mean 2.19 per 10 s sample and a worst single-sample burst of **33**; `/proc/pressure/memory`
    `full avg10` was 0.00 in 61 of 64 samples and peaked at **0.14** (lifetime full-stall total 34.6 s
    in 69796 s = 0.05 % duty). So direct reclaim on this host ticks over at a few stalls a minute and
    is otherwise quiet - which is what makes 500 stalls inside one 30 s interval (15x the worst
    observed burst, ~76x the mean 30 s rate) and `full avg10 >= 10` (71x the observed peak) specific
    rather than noisy. The first 120 s window measured earlier showed a delta of exactly 0, which is
    why it was re-measured over ten times longer before a threshold was chosen from it.
  * the shrinker's ammunition: `nfs_inode_cache` active = 333308 objects, identical in all 64 samples.
    Every one of them is an inode the shrinker may choose, and on NFSv4 evicting one can mean a
    DELEGRETURN.

WHAT THE EXISTING GUARDS DID DURING THE INCIDENT - NOTHING, AND THAT IS NOT THEIR FAULT
---------------------------------------------------------------------------------------
serv1 already carries `rig-mega-mount-guard` and `rig-pvestatd-probe` (rig-host-32). Read from the
previous boot's journal:

  * `rig-pvestatd-probe` ran every 30 s from 02:26 to 02:35 and finished clean every time. pvestatd
    was never stalled. It measures the wrong quantity for this fault, correctly.
  * `rig-mega-mount-guard` said `DAMAGE: NOT MOUNTED and there are files under /mnt/pve/mega-domains`
    from 02:26:57 onward - but only because the operator had already run `umount -f -l` as recovery
    step 2. It is a mount-presence guard; during the 35 minutes the mount was present and wedged, it
    was quiet by design ("mounted but empty/hung -> report only").

So the fault has no detector at all today, which is what this installs. Neither of those two units has
an `OnFailure=` drop-in either, and `rig-notify@.service` does not exist on serv1 at all (checked
2026-09-22: `ls /etc/systemd/system/rig-notify@.service` -> No such file). This script installs that
template in the form serv1 can actually use - `pct exec 104 -- /usr/local/bin/rig-notify`, the same
channel `rig-hv-pull` and `rig-pvestatd-probe` already use from this host - and adds the drop-in to all
three guards, so a guard that dies stops being a silent guard.

WHAT THIS DELIBERATELY DOES NOT DO
-----------------------------------
The task file's acceptance clause asks for the mount to be gone from serv1, or to be remounted without
`fatal_neterrors=none`. Neither is done here, for two measured reasons:

 1. The mount cannot be torn down right now. `lsof +D /mnt/pve/mega-domains` shows six live processes
    with their cwd inside it (uid 10001, i.e. inside the containers that bind-mount it: worktrees for
    @foundation, vicus, pie-js, kontrl and two project checkouts). CTs 101 and 109 take the tree from
    this mount. Changing the mount options requires an unmount, and an unmount right now takes the
    rooms' working tree away underneath them. That is an owner's maintenance window, not a session's
    decision - and per the brief, an over-eager guard is worse than the fault.

 2. `fatal_neterrors=ENETDOWN:ENETUNREACH` is weaker than the task file believes, and it is worth
    saying so rather than shipping it as a fix. The option is real (the token is present in
    `/lib/modules/6.17.2-2-pve/kernel/fs/nfs/nfs.ko`, alongside `fatal_neterrors=none`, so the kernel
    would accept it) and it does turn ENETDOWN/ENETUNREACH into a fatal error instead of a retry. But
    the incident produced neither errno: with `ip neigh` INCOMPLETE the send fails EHOSTUNREACH, and
    after the operator pinned a permanent neighbour entry (recovery attempt 3) the sends *succeeded*
    into a black hole and produced no error at all - which is exactly why that attempt was watched for
    120 s with the wchan unchanged. An option that fires on two errnos the fault does not raise would
    have changed nothing on 22.09. It belongs in the maintenance window with the real fix (removing the
    mount, or moving it to NFSv3, which has no delegations and therefore no `nfs4_evict_inode ->
    delegreturn` edge at all), not on its own.

 3. Nothing here kills, unmounts, migrates or restarts anything by itself. The recovery is a separate
    tool that refuses to act without an explicit `--i-accept-the-unclean-stop`, because the action it
    performs is the unclean QEMU stop that [[crash-truncation-recovery]] records as the thing that
    empties files across the MEGA tree.

What it does install, beyond detection, is one conservative knob: `vm.min_free_kbytes`. It is 67584
(66 MB) on a 30 GB host with 24 GB committed to guests - the kernel's boot-time default, sized from RAM
before anything was pinned. Direct reclaim is arrow one of the cycle, and it is entered when an
allocation cannot be served above the low watermark. Raising the reserve to 262144 (256 MB, 0.8 % of
RAM, an order of magnitude below the ~5 % the kernel documents as the point where reservations start
causing premature OOM) gives kswapd headroom so the vhost worker's GFP_KERNEL skb allocation is far
likelier to be served from the free list instead of descending into `try_to_free_pages`. This lowers
the probability of arrow one. It does not remove the cycle, and this script says so rather than
pretending otherwise.

PATCH DISCIPLINE
-----------------
Same mechanics as `rig/.nothing-reboots-the-hypervisor-pvestatd-probe.py`, which installed the two
guards already on this host: the payloads are embedded here and rendered with their measured constants
substituted, `ast.parse` for Python and `bash -n` for shell before anything is written,
`systemd-analyze verify` for the units, mode set before an atomic `os.replace`, `.bak-vhost-nfs-guard`
beside anything that already existed, and a second run reports `unchanged` for every file.

MIRRORING
---------
Host-only, deliberately, and the same way its two neighbours on this host are handled.
`rig-hv-pull`'s MANIFEST pulls files that live under `devtools-stacks/host-scripts/`; it currently
carries exactly one entry (`litellm-usage-push`), and neither `rig-mega-mount-guard` nor
`rig-pvestatd-probe` is in it - their canonical text is the `rig/` patch script that installs them, and
they reach serv1 by `scp` + run. This follows that, unchanged: the repo copy of both tools is the
GUARD/UNWEDGE payload below.

    scp rig/.a-vhost-worker-in-nfs-reclaim-deadlocks-the-app-host.py root@192.168.1.152:/tmp/
    ssh root@192.168.1.152 python3 /tmp/.a-vhost-worker-in-nfs-reclaim-deadlocks-the-app-host.py --check
    ssh root@192.168.1.152 python3 /tmp/.a-vhost-worker-in-nfs-reclaim-deadlocks-the-app-host.py --install

`--root DIR` rehearses the whole install against a synthetic tree and runs no systemd command, the same
convention `rig-hv-pull` and the pvestatd probe already use.
"""
import argparse
import ast
import configparser
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile

SLUG = "vhost-nfs-guard"

GUARD_PATH = "/usr/local/bin/rig-vhost-nfs-guard"
UNWEDGE_PATH = "/usr/local/bin/rig-vhost-nfs-unwedge"
NOTIFY_HELPER_PATH = "/usr/local/bin/rig-notify-unit-failed"
NOTIFY_TEMPLATE_PATH = "/etc/systemd/system/rig-notify@.service"
SERVICE_PATH = "/etc/systemd/system/rig-vhost-nfs-guard.service"
TIMER_PATH = "/etc/systemd/system/rig-vhost-nfs-guard.timer"
SYSCTL_PATH = "/etc/sysctl.d/61-rig-vhost-nfs-reclaim.conf"

# Units that get the OnFailure drop-in. The two rig-host-32 guards are included on purpose: they have
# no drop-in today, so if either dies the hypervisor silently loses a guard.
DROPIN_UNITS = [
    "rig-vhost-nfs-guard.service",
    "rig-mega-mount-guard.service",
    "rig-pvestatd-probe.service",
]

# ------------------------------------------------------------------ measured constants (see docstring)
DEFAULT_CONFIRM = 2          # consecutive samples; the healthy value never wavered in 180 readings
DEFAULT_INTERVAL = 30        # seconds, matching rig-pvestatd-probe.timer
DEFAULT_ALLOCSTALL = 500     # direct-reclaim stalls in one interval; measured delta over 15 min was 0
DEFAULT_PSI_FULL = 10.0      # /proc/pressure/memory full avg10; measured 0.00, lifetime duty 0.05 %
DEFAULT_MIN_FREE_KB = 262144 # 256 MB reserve, up from the boot default 67584 on a 30 GB host


GUARD = r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Is a vhost worker of a guest we host blocked inside NFS on that same guest? Say so while it matters.

THE FAULT THIS WATCHES FOR
---------------------------
serv1 mounts an NFS export served by VM 105, and moves VM 105's packets in a vhost worker that is a
thread of VM 105's own QEMU. On 2026-09-22 01:50 that worker allocated an skb, fell into direct reclaim,
the shrinker evicted an NFS inode, the eviction needed a DELEGRETURN answered by 192.168.1.247 - and
192.168.1.247's packets are moved by the thread that is now waiting. Nothing inside the cycle can break
it: all three non-destructive recoveries failed, and the machine was only recovered by an unclean kill.

WHAT IT READS, AND WHY NONE OF IT CAN BLOCK
--------------------------------------------
Everything comes from procfs, tmpfs or debugfs. This guard never calls stat(), open() or readdir() on
the NFS mountpoint - touching it is how a tool joins the deadlock instead of reporting it.

  /proc/self/mountinfo     which NFS servers this host mounts from       (procfs, cannot block)
  /proc/net/arp            the MAC behind each of those server addresses (procfs, cannot block)
  /run/qemu-server/*.pid   the running guests                            (tmpfs)
  /proc/<pid>/cmdline      that guest's virtio MACs                      (procfs)
  /proc/<pid>/task/*/comm  its vhost-<pid> worker threads                (procfs)
  /proc/<pid>/task/*/stat  the thread state; D is the whole signal       (procfs)
  /proc/<pid>/task/*/wchan the kernel call it is parked in               (procfs, reads a saved stack)
  /sys/kernel/debug/sunrpc/rpc_clnt/*/tasks   RPCs parked on the transport   (debugfs, read in a
                           forked child with a deadline anyway - it takes the client lock briefly)
  /proc/vmstat             allocstall_* : direct reclaim, the cycle's first arrow
  /proc/pressure/memory    full avg10   : the same thing, normalised
  /proc/slabinfo           nfs_inode_cache: how much the shrinker has to choose from

If a MAC behind an NFS server address is also a MAC of a guest running here, the topology that makes the
deadlock possible exists. That is reported as a standing fact, not as an alert - it has been true since
the mount was created and paging about it every 30 s would teach nobody anything.

THE TRIGGERS, AND THE NUMBERS BEHIND THEM
------------------------------------------
1 vhost thread wedged (CRITICAL). Healthy = state S, wchan `vhost_task_fn`. Measured across both
  running guests every 10 s for 633 s: 128 readings, `vhost_task_fn`/S every time, one distinct value
  and no exceptions. The incident value was `rpc_wait_bit_killable`/D. So the rule is simply: state D,
  or a wchan in the NFS/RPC/reclaim family. Held for CONFIRM samples purely to refuse a single odd
  reading; at 30 s that is detection inside 90 s against an incident that ran 45 minutes.

2 QEMU main thread wedged (CRITICAL). The second stage of the same fault: on 22.09 `qm shutdown 105
  --timeout 240` answered `VM quit/powerdown failed` because the main thread was itself in
  `__vhost_worker_flush <- vhost_dev_flush <- vhost_net_ioctl`, waiting for the wedged worker. QMP and
  the guest agent both run through that thread, which is why the guest agent answered at 22:55 and was
  gone by 02:05. Once this fires, nothing but an unclean stop is left.

3 RPCs parked on the transport (CRITICAL). `/sys/kernel/debug/sunrpc/rpc_clnt/*/tasks` was empty in all
  64 samples of the healthy baseline. During the incident it held DELEGRETURN, ACCESS, SEQUENCE and
  SECINFO_NO_NAME at `a:call_connect_status q:xprt_sending`. The test is not "non-empty" - an RPC in
  flight is normal on a busy mount - it is "the same task id is still parked at the same place CONFIRM
  samples later", i.e. the queue is not draining.

4 Reclaim pressure (WARN, the early one). allocstall delta per interval, and /proc/pressure/memory
  full avg10. Measured over 633 s of a working host: 138 stalls in total, mean 2.19 per 10 s sample,
  worst single sample 33; full avg10 was 0.00 in 61 of 64 samples and peaked at 0.14; lifetime
  full-stall duty 34.6 s in 69796 s = 0.05 %. So the defaults - 500 stalls in one 30 s interval (15x
  the worst observed burst, ~76x the mean rate), or full avg10 >= 10 (71x the observed peak) - are far
  above anything this host does when it is well, and they mean "the cycle's first arrow is firing now".
  This is the tier that speaks while somebody can still act; it is a warning about conditions, not a
  report of the fault, and it says so in its text.

It recovers out loud too: when a condition clears after an alert, one line says so. A guard that only
reports the start of an incident teaches people to ignore it.

  rig-vhost-nfs-guard [--check] [--json] [--quiet] [--self-test]

Exit codes: 0 healthy, 1 vhost thread wedged, 2 QEMU main thread wedged, 3 RPCs parked,
4 reclaim pressure, 5 nothing measurable, 70 the guard itself failed (this one is NOT in the unit's
SuccessExitStatus, so OnFailure=rig-notify@ fires for it and only for it).
"""
import argparse
import glob
import io
import json
import os
import re
import socket
import subprocess
import sys
import time
import traceback

CONFIRM = __CONFIRM__
ALLOCSTALL_BURST = __ALLOCSTALL__
PSI_FULL_AVG10 = __PSIFULL__

PROC = os.environ.get("RIG_PROC", "/proc")
MOUNTINFO = os.environ.get("RIG_MOUNTINFO", "/proc/self/mountinfo")
ARP = os.environ.get("RIG_ARP", "/proc/net/arp")
QEMU_PIDDIR = os.environ.get("RIG_QEMU_PIDDIR", "/run/qemu-server")
SUNRPC = os.environ.get("RIG_SUNRPC", "/sys/kernel/debug/sunrpc/rpc_clnt")
VMSTAT = os.environ.get("RIG_VMSTAT", "/proc/vmstat")
PSI = os.environ.get("RIG_PSI", "/proc/pressure/memory")
SLABINFO = os.environ.get("RIG_SLABINFO", "/proc/slabinfo")

STATE_DIR = os.environ.get("RIG_VHOST_STATE", "/var/lib/rig-vhost-nfs-guard")
STATE = os.path.join(STATE_DIR, "state.json")
BREADCRUMB = os.path.join(STATE_DIR, "last-incident.json")

READ_TIMEOUT = 10            # a debugfs read that takes longer than this is itself a finding
RENOTIFY_SECONDS = 1800      # the same incident does not page twice inside half an hour
NOTIFY_CT = "104"            # the only container that carries rig-notify (measured 2026-09-13)
NOTIFY_BIN = "/usr/local/bin/rig-notify"
NOTIFY_TIMEOUT = 45

OK = 0
VHOST_WEDGED = 1
QEMU_WEDGED = 2
RPC_PARKED = 3
RECLAIM_PRESSURE = 4
UNMEASURABLE = 5
GUARD_BROKE = 70


# ------------------------------------------------------------------------------- pure classifiers
# Kept free of I/O on purpose: --self-test drives them with the captured text of the 22.09 incident
# and with the captured healthy baseline, which is the only way this can be proved without causing
# the fault.

HEALTHY_WCHAN = ("vhost_task_fn", "0", "")

# The families the incident stack walked through, bottom of the trace upward. `rpc_wait_bit_killable`
# is the exact value that was read off tid 2092.
WEDGE_WCHAN = re.compile(
    r"^(rpc_|xprt_|nfs|__?nfs|_?_?wait_on_bit|folio_wait|wait_on_page|congestion_wait|"
    r"shrink_|do_shrink|prune_icache|super_cache|evict|reclaim_|vhost_dev_flush|__vhost_worker_flush)"
)

PARKED_ACTIONS = ("call_connect", "call_connect_status", "call_transmit_status", "call_status",
                  "call_bind_status")
PARKED_QUEUES = ("xprt_sending", "xprt_pending", "xprt_binding", "xprt_backlog")


def classify_thread(state, wchan, expected=HEALTHY_WCHAN):
    """Pure. -> (verdict, why) with verdict in {ok, wedged, suspect}.

    State D is the signal by itself: in 180 healthy readings a vhost thread was never anything but S.
    TASK_KILLABLE - which is what `rpc_wait_bit_killable` parks in - shows as D in /proc, so the
    incident's own state is caught by this first branch even if the wchan symbol ever changes name.

    `expected` is the set of wchan values that are normal for this kind of thread. A vhost worker has
    exactly one (`vhost_task_fn`, measured 180 times), so anything else is at least worth printing.
    QEMU's main thread does not: measured live it sits in `poll_schedule_timeout.constprop.0`, its
    ordinary event loop, and it also legitimately moves around - so it is called with expected=None and
    only the two real signals apply to it. Getting this wrong in the other direction is how a guard
    prints "suspect" every 30 s and stops being read.
    """
    state = (state or "").strip()
    wchan = (wchan or "").strip()
    if state.startswith("D"):
        return ("wedged", "uninterruptible (D) in %s" % (wchan or "an unnamed kernel call"))
    if wchan and WEDGE_WCHAN.match(wchan):
        return ("wedged", "parked in %s, which is the NFS/RPC/reclaim family" % wchan)
    if expected and wchan not in expected:
        return ("suspect", "wchan %s, expected %s" % (wchan, "/".join(x for x in expected if x)))
    return ("ok", wchan or "-")


def parse_rpc_tasks(text):
    """Pure. net/sunrpc/debugfs.c tasks_show():
       <pid> <flgs> <status> <client> <rqstp> <timeout> <ops> <prog>v<ver> <proc> a:<action> q:<queue>
    """
    found = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("-pid-"):
            continue
        fields = line.split()
        if not fields or not fields[0].isdigit():
            continue
        action = ""
        queue = ""
        procedure = ""
        for index, field in enumerate(fields):
            if field.startswith("a:"):
                action = field[2:]
                if index >= 1:
                    procedure = fields[index - 1]
            elif field.startswith("q:"):
                queue = field[2:]
        found.append({"id": fields[0], "proc": procedure, "action": action, "queue": queue})
    return found


def parked_rpcs(tasks):
    """Pure. The ones sitting on the transport rather than progressing."""
    return [t for t in tasks
            if t["action"] in PARKED_ACTIONS or t["queue"] in PARKED_QUEUES]


def parse_mountinfo_nfs(text):
    """Pure. -> [{"mountpoint":..., "fstype":..., "server":..., "export":..., "options":...}]"""
    found = []
    for line in (text or "").splitlines():
        if " - " not in line:
            continue
        left, right = line.split(" - ", 1)
        fields = right.split()
        if len(fields) < 3:
            continue
        fstype, source, options = fields[0], fields[1], fields[2]
        if fstype not in ("nfs", "nfs4"):
            continue
        left_fields = left.split()
        mountpoint = left_fields[4] if len(left_fields) > 4 else "?"
        server = ""
        for option in options.split(","):
            if option.startswith("addr="):
                server = option[5:]
        if not server and ":" in source:
            server = source.split(":", 1)[0]
        found.append({"mountpoint": mountpoint, "fstype": fstype, "server": server,
                      "export": source, "options": options})
    return found


def parse_arp(text):
    """Pure. /proc/net/arp -> {ip: mac_lowercase}"""
    table = {}
    for line in (text or "").splitlines()[1:]:
        fields = line.split()
        if len(fields) >= 4 and ":" in fields[3]:
            table[fields[0]] = fields[3].lower()
    return table


MAC_IN_CMDLINE = re.compile(r"mac=([0-9A-Fa-f:]{17})")


def parse_macs(cmdline):
    """Pure. QEMU's -device virtio-net-pci,mac=.. -> the guest's NIC MACs, lowercased."""
    return set(m.lower() for m in MAC_IN_CMDLINE.findall(cmdline or ""))


def parse_vmstat(text):
    """Pure. -> the two direct-reclaim counters, summed."""
    total = 0
    seen = False
    for line in (text or "").splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[0].startswith("allocstall_"):
            try:
                total += int(fields[1])
                seen = True
            except ValueError:
                pass
    return total if seen else None


def parse_psi(text):
    """Pure. -> {"some_avg10": float, "full_avg10": float}"""
    out = {}
    for line in (text or "").splitlines():
        fields = line.split()
        if not fields:
            continue
        key = fields[0]
        for field in fields[1:]:
            if field.startswith("avg10="):
                try:
                    out["%s_avg10" % key] = float(field.split("=", 1)[1])
                except ValueError:
                    pass
    return out


def parse_nfs_inodes(text):
    for line in (text or "").splitlines():
        fields = line.split()
        if fields and fields[0] == "nfs_inode_cache":
            try:
                return int(fields[1])
            except (IndexError, ValueError):
                return None
    return None


# ------------------------------------------------------------------------------------------- I/O

def read_text(path, default=""):
    try:
        with io.open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return default


def read_with_deadline(path, seconds):
    """Read in a forked child; None means it never came back.

    debugfs takes the RPC client lock for the duration of the dump. That is brief in every normal
    case, but the whole point of this guard is the abnormal case, and a guard that hangs is the
    failure it exists to report. The child is abandoned rather than waited for: "it did not answer"
    is itself a verdict.
    """
    try:
        read_fd, write_fd = os.pipe()
    except OSError:
        return None
    pid = os.fork()
    if pid == 0:
        try:
            os.close(read_fd)
            os.write(write_fd, read_text(path).encode("utf-8", "replace")[:65536])
            os.close(write_fd)
        except BaseException:
            pass
        os._exit(0)
    os.close(write_fd)
    chunks = []
    deadline = time.time() + seconds
    try:
        import select
        while True:
            left = deadline - time.time()
            if left <= 0:
                break
            ready, _, _ = select.select([read_fd], [], [], left)
            if not ready:
                break
            piece = os.read(read_fd, 65536)
            if not piece:
                break
            chunks.append(piece)
    except OSError:
        pass
    finally:
        try:
            os.close(read_fd)
        except OSError:
            pass
    try:
        waited, _ = os.waitpid(pid, os.WNOHANG)
    except OSError:
        waited = pid
    if not waited and time.time() >= deadline:
        return None
    try:
        os.waitpid(pid, os.WNOHANG)
    except OSError:
        pass
    return b"".join(chunks).decode("utf-8", "replace")


def running_guests():
    """-> [{"vmid":..., "pid":..., "macs": set()}] from tmpfs and procfs only."""
    guests = []
    for path in sorted(glob.glob(os.path.join(QEMU_PIDDIR, "*.pid"))):
        vmid = os.path.basename(path)[:-4]
        try:
            pid = int(read_text(path).strip())
        except ValueError:
            continue
        cmdline = read_text(os.path.join(PROC, str(pid), "cmdline")).replace("\x00", " ")
        if not cmdline:
            continue
        guests.append({"vmid": vmid, "pid": pid, "macs": parse_macs(cmdline)})
    return guests


def thread_state(pid, tid):
    """/proc/<pid>/task/<tid>/stat field 3. Read from the end of the comm field, which may hold
    spaces and parentheses."""
    raw = read_text(os.path.join(PROC, str(pid), "task", str(tid), "stat"))
    if ")" not in raw:
        return ""
    tail = raw.rsplit(")", 1)[1].split()
    return tail[0] if tail else ""


def vhost_threads(pid):
    """-> [{"tid":..., "comm":..., "state":..., "wchan":...}] for the vhost workers of one QEMU."""
    found = []
    base = os.path.join(PROC, str(pid), "task")
    try:
        tids = os.listdir(base)
    except OSError:
        return found
    for tid in sorted(tids):
        comm = read_text(os.path.join(base, tid, "comm")).strip()
        if not comm.startswith("vhost-"):
            continue
        found.append({"tid": tid, "comm": comm,
                      "state": thread_state(pid, tid),
                      "wchan": read_text(os.path.join(base, tid, "wchan")).strip()})
    return found


def load_state():
    try:
        with io.open(STATE, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def save_state(state):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        tmp = STATE + ".tmp"
        with io.open(tmp, "w", encoding="utf-8") as handle:
            json.dump(state, handle, indent=1, sort_keys=True)
        os.replace(tmp, STATE)
    except OSError:
        pass


def tell(text, quiet=False):
    """Best-effort, the one channel every host-resident guard on serv1 already uses. Never fatal:
    a fault that was detected and could not be announced is still detected, and still in the journal."""
    if not quiet:
        print(text)
    try:
        subprocess.run(["pct", "exec", NOTIFY_CT, "--", NOTIFY_BIN, "--urgent", text],
                       capture_output=True, timeout=NOTIFY_TIMEOUT)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


# ------------------------------------------------------------------------------------- the sweep

def collect():
    """Everything the verdict is built from. No call here touches the NFS mountpoint."""
    report = {"at": int(time.time()), "host": socket.gethostname().split(".")[0]}

    mounts = parse_mountinfo_nfs(read_text(MOUNTINFO))
    arp = parse_arp(read_text(ARP))
    guests = running_guests()

    self_served = []
    for mount in mounts:
        mac = arp.get(mount["server"], "")
        for guest in guests:
            if mac and mac in guest["macs"]:
                self_served.append({"vmid": guest["vmid"], "pid": guest["pid"],
                                    "server": mount["server"], "mac": mac,
                                    "mountpoint": mount["mountpoint"],
                                    "fstype": mount["fstype"],
                                    "fatal_neterrors_none":
                                        "fatal_neterrors=none" in mount["options"]})
    report["nfs_mounts"] = [{"mountpoint": m["mountpoint"], "server": m["server"],
                             "fstype": m["fstype"]} for m in mounts]
    report["self_served"] = self_served

    threads = []
    for entry in self_served:
        pid = entry["pid"]
        for thread in vhost_threads(pid):
            verdict, why = classify_thread(thread["state"], thread["wchan"])
            threads.append(dict(thread, vmid=entry["vmid"], pid=pid, verdict=verdict, why=why))
        main_state = thread_state(pid, pid)
        main_wchan = read_text(os.path.join(PROC, str(pid), "wchan")).strip()
        main_verdict, main_why = classify_thread(main_state, main_wchan, expected=None)
        threads.append({"tid": str(pid), "comm": "qemu(main)", "state": main_state,
                        "wchan": main_wchan, "vmid": entry["vmid"], "pid": pid,
                        "verdict": main_verdict, "why": main_why, "main": True})
    report["threads"] = threads

    rpc = []
    rpc_unreadable = False
    for path in sorted(glob.glob(os.path.join(SUNRPC, "*", "tasks"))):
        text = read_with_deadline(path, READ_TIMEOUT)
        if text is None:
            rpc_unreadable = True
            continue
        rpc.extend(parse_rpc_tasks(text))
    report["rpc_tasks"] = len(rpc)
    report["rpc_parked"] = parked_rpcs(rpc)
    report["rpc_unreadable"] = rpc_unreadable

    report["allocstall"] = parse_vmstat(read_text(VMSTAT))
    report["psi"] = parse_psi(read_text(PSI))
    report["nfs_inode_cache"] = parse_nfs_inodes(read_text(SLABINFO))
    return report


def decide(report, previous):
    """-> (code, [lines]). `previous` is the last saved report; CONFIRM is applied against it."""
    lines = []
    code = OK

    if not report["self_served"]:
        # Not an alert. If the mount is ever moved off this host - the real fix - this is how the
        # guard notices it has nothing left to watch.
        lines.append("no NFS mount here is served by a guest of this host; the cycle cannot form")
        return (OK, lines)

    for entry in report["self_served"]:
        lines.append("topology: %s is mounted from %s = VM %s (%s), whose packets this host moves in "
                     "vhost-%s%s"
                     % (entry["mountpoint"], entry["server"], entry["vmid"], entry["mac"],
                        entry["pid"], "; fatal_neterrors=none" if entry["fatal_neterrors_none"] else ""))

    wedged = [t for t in report["threads"] if t["verdict"] == "wedged"]
    previous_wedged = set((t["pid"], t["tid"]) for t in (previous.get("threads") or [])
                          if t.get("verdict") == "wedged")
    confirmed = [t for t in wedged
                 if CONFIRM <= 1 or (t["pid"], t["tid"]) in previous_wedged]

    for thread in wedged:
        held = "CONFIRMED" if thread in confirmed else "first sample"
        lines.append("%s VM %s %s (tid %s): %s" % (held, thread["vmid"], thread["comm"],
                                                   thread["tid"], thread["why"]))

    main_wedged = [t for t in confirmed if t.get("main")]
    worker_wedged = [t for t in confirmed if not t.get("main")]

    if worker_wedged:
        code = VHOST_WEDGED
    if main_wedged and code == OK:
        code = QEMU_WEDGED
    if main_wedged and code == VHOST_WEDGED:
        code = VHOST_WEDGED     # the worker is the root; the main thread is its consequence

    if code == OK:
        parked_now = set(t["id"] for t in report["rpc_parked"])
        parked_before = set(t["id"] for t in (previous.get("rpc_parked") or []))
        still = parked_now & parked_before if CONFIRM > 1 else parked_now
        if still:
            code = RPC_PARKED
            sample = [t for t in report["rpc_parked"] if t["id"] in still][:4]
            lines.append("%d RPC(s) still parked since the last sample: %s"
                         % (len(still), ", ".join("%s %s a:%s q:%s"
                                                  % (t["id"], t["proc"], t["action"], t["queue"])
                                                  for t in sample)))
        elif parked_now:
            lines.append("%d RPC(s) parked on the transport, first sample - not an alert yet"
                         % len(parked_now))

    if report.get("rpc_unreadable"):
        lines.append("WARNING: a sunrpc tasks file did not answer within %ss; that is itself a "
                     "symptom, not a tooling error" % READ_TIMEOUT)
        if code == OK:
            code = RPC_PARKED

    if code == OK:
        burst = None
        if report.get("allocstall") is not None and previous.get("allocstall") is not None:
            burst = report["allocstall"] - previous["allocstall"]
        full10 = (report.get("psi") or {}).get("full_avg10")
        reasons = []
        if burst is not None and burst >= ALLOCSTALL_BURST:
            reasons.append("%d direct-reclaim stalls since the last sample (threshold %d; the worst "
                           "burst measured on a well host was 33)" % (burst, ALLOCSTALL_BURST))
        if full10 is not None and full10 >= PSI_FULL_AVG10:
            reasons.append("memory pressure full avg10=%.2f (threshold %.1f; the peak measured on a "
                           "well host was 0.14)" % (full10, PSI_FULL_AVG10))
        if reasons:
            code = RECLAIM_PRESSURE
            lines.append("the cycle's first arrow is firing: " + "; ".join(reasons)
                         + ". nfs_inode_cache=%s objects are what the shrinker would choose from."
                         % report.get("nfs_inode_cache"))
        elif burst is not None:
            lines.append("reclaim quiet: %d stalls since the last sample, full avg10=%s, "
                         "nfs_inode_cache=%s" % (burst, full10, report.get("nfs_inode_cache")))

    if not report["threads"]:
        lines.append("no vhost thread found for a self-serving guest - nothing could be measured")
        return (UNMEASURABLE, lines)

    suspect = [t for t in report["threads"] if t["verdict"] == "suspect"]
    if suspect:
        # Printed, never paged: a vhost worker somewhere other than vhost_task_fn is worth a human
        # eye, but it is not the fault and must not wake anybody.
        lines.append("note, not an alert: %s"
                     % "; ".join("VM %s %s %s" % (t["vmid"], t["comm"], t["why"]) for t in suspect))

    if code == OK:
        lines.append("%d vhost/QEMU threads, none wedged (%s)"
                     % (len(report["threads"]),
                        ", ".join("%s=%s/%s" % (t["comm"], t["state"], t["wchan"] or "-")
                                  for t in report["threads"])))
    return (code, lines)


HEADLINE = {
    VHOST_WEDGED: "DEADLOCK: a vhost worker is blocked in NFS on the guest it serves",
    QEMU_WEDGED: "DEADLOCK: QEMU's main thread is waiting on its own vhost worker",
    RPC_PARKED: "NFS RPCs are not draining against a guest-served export",
    RECLAIM_PRESSURE: "reclaim pressure on the hypervisor: the vhost/NFS cycle is one allocation away",
    UNMEASURABLE: "could not measure the vhost/NFS cycle at all",
}


def act(code, lines, report, quiet):
    """Alert, de-duplicate, and say so when it clears."""
    state = load_state()
    now = time.time()
    previous_code = state.get("code", OK)
    alerted_at = float(state.get("alerted_at") or 0)

    if code != OK:
        due = (code != previous_code) or (now - alerted_at >= RENOTIFY_SECONDS)
        text = "%s on %s. %s" % (HEADLINE.get(code, "vhost/NFS guard: code %d" % code),
                                 report["host"], " | ".join(lines))
        if code in (VHOST_WEDGED, QEMU_WEDGED):
            text += (" | recovery: rig-vhost-nfs-unwedge --check, then --run "
                     "--i-accept-the-unclean-stop (it is an unclean QEMU stop; files can truncate)")
        if due:
            tell(text[:1400], quiet=quiet)
            state["alerted_at"] = now
        elif not quiet:
            print(text)
        try:
            os.makedirs(STATE_DIR, exist_ok=True)
            with io.open(BREADCRUMB, "w", encoding="utf-8") as handle:
                json.dump({"at": report["at"], "code": code, "lines": lines,
                           "threads": report["threads"]}, handle, indent=1)
        except OSError:
            pass
    else:
        if previous_code != OK:
            tell("cleared on %s: %s is no longer true. %s"
                 % (report["host"], HEADLINE.get(previous_code, "code %d" % previous_code),
                    " | ".join(lines))[:1000], quiet=quiet)
        state["alerted_at"] = 0
        if not quiet:
            for line in lines:
                print(line)

    state["code"] = code
    state["last_check"] = int(now)
    state["last_report"] = {"threads": report["threads"], "rpc_parked": report["rpc_parked"],
                            "allocstall": report["allocstall"]}
    save_state(state)


# ------------------------------------------------------------------------------------- self-test

HEALTHY_RPC_TASKS = ""

# Captured verbatim from the task file's evidence: the shape
# /sys/kernel/debug/sunrpc/rpc_clnt/*/tasks carried during the 22.09 incident.
INCIDENT_RPC_TASKS = """-pid- flgs status -client- --rqstp- -timeout ---ops--
53342 0281      0 ffff8881 ffff8882        0 ffff8883  nfsv4 DELEGRETURN a:call_connect_status q:xprt_sending
53343 0281      0 ffff8881 ffff8884        0 ffff8883  nfsv4 ACCESS a:call_connect_status q:xprt_sending
53344 0281      0 ffff8881 ffff8885        0 ffff8883  nfsv4 SEQUENCE a:call_connect_status q:xprt_sending
53345 0281      0 ffff8881 ffff8886        0 ffff8883  nfsv4 SECINFO_NO_NAME a:call_connect_status q:xprt_sending
"""

BASELINE_MOUNTINFO = ("1753 32 0:228 / /mnt/pve/mega-domains rw,noatime shared:1329 - nfs4 "
                      "192.168.1.247:/opt/data/cloud/mega/Domains rw,vers=4.2,soft,"
                      "fatal_neterrors=none,proto=tcp,timeo=150,retrans=3,addr=192.168.1.247\n")
BASELINE_ARP = ("IP address       HW type     Flags       HW address            Mask     Device\n"
                "192.168.1.247    0x1         0x2         02:a8:8a:eb:7d:cf     *        vmbr0\n")
BASELINE_CMDLINE = ("/usr/bin/kvm -id 105 -device virtio-net-pci,mac=02:A8:8A:EB:7D:CF,"
                    "netdev=net0,bus=pci.0,addr=0x12,id=net0\n")


def self_test():
    """Drive the pure classifiers with captured state. No host is touched; nothing is reproduced."""
    checks = []

    def check(name, got, want):
        checks.append((name, got == want, got, want))

    # 1. the healthy baseline, measured on serv1 2026-09-22, 180 readings
    check("healthy vhost thread", classify_thread("S", "vhost_task_fn")[0], "ok")
    # 2. the incident: tid 2092 / vhost-2042, state D, wchan rpc_wait_bit_killable
    check("incident vhost thread", classify_thread("D", "rpc_wait_bit_killable")[0], "wedged")
    # 3. the same wchan even if the state were misread - the symbol alone is enough
    check("incident wchan alone", classify_thread("S", "rpc_wait_bit_killable")[0], "wedged")
    # 4. the second stage: QEMU's main thread in __vhost_worker_flush
    check("qemu main in vhost flush", classify_thread("D", "__vhost_worker_flush")[0], "wedged")
    # 5. the 26.08 variant of the same cascade, folio_wait_writeback under NFS
    check("26.08 writeback variant", classify_thread("D", "folio_wait_writeback")[0], "wedged")
    # 6. an ordinary running thread is not an alert
    check("running thread", classify_thread("R", "0")[0], "ok")
    # 6b. QEMU's main thread event loop, read live off serv1 2026-09-22: normal, must not be a finding
    check("qemu main event loop",
          classify_thread("S", "poll_schedule_timeout.constprop.0", expected=None)[0], "ok")
    # 6c. a vhost worker anywhere but vhost_task_fn is worth printing and not worth paging
    check("vhost worker somewhere else", classify_thread("S", "poll_schedule_timeout")[0], "suspect")

    # 7/8. RPC tasks: empty in all 90 healthy samples, four parked during the incident
    check("healthy rpc tasks", len(parked_rpcs(parse_rpc_tasks(HEALTHY_RPC_TASKS))), 0)
    incident_tasks = parse_rpc_tasks(INCIDENT_RPC_TASKS)
    check("incident rpc parsed", len(incident_tasks), 4)
    check("incident rpc parked", len(parked_rpcs(incident_tasks)), 4)
    check("incident rpc names DELEGRETURN",
          parked_rpcs(incident_tasks)[0]["proc"], "DELEGRETURN")

    # 9-11. the topology proof: mountinfo + arp + cmdline, all as captured on the live host
    mounts = parse_mountinfo_nfs(BASELINE_MOUNTINFO)
    check("mountinfo finds the export", [m["server"] for m in mounts], ["192.168.1.247"])
    check("mountinfo sees fatal_neterrors=none",
          "fatal_neterrors=none" in mounts[0]["options"], True)
    arp = parse_arp(BASELINE_ARP)
    check("arp resolves the server", arp.get("192.168.1.247"), "02:a8:8a:eb:7d:cf")
    check("cmdline gives the guest MAC",
          arp.get("192.168.1.247") in parse_macs(BASELINE_CMDLINE), True)

    # 12. the precursor parsers against real captured text
    check("vmstat sums both allocstall counters",
          parse_vmstat("allocstall_dma 0\nallocstall_normal 13973\nallocstall_movable 12012\n"),
          25985)
    check("psi full avg10",
          parse_psi("some avg10=0.00 avg60=0.00 avg300=0.00 total=35590854\n"
                    "full avg10=0.00 avg60=0.00 avg300=0.00 total=34622561\n")["full_avg10"], 0.0)
    check("nfs_inode_cache",
          parse_nfs_inodes("nfs_inode_cache     333308 333312    832   39    8 : tunables\n"), 333308)

    # 13. end to end through decide(): a synthesised report carrying the incident's thread state must
    #     come out as VHOST_WEDGED, and the healthy one as OK. CONFIRM is exercised by passing the
    #     same wedged thread as the previous sample.
    topology = [{"vmid": "105", "pid": 2042, "server": "192.168.1.247",
                 "mac": "02:a8:8a:eb:7d:cf", "mountpoint": "/mnt/pve/mega-domains",
                 "fstype": "nfs4", "fatal_neterrors_none": True}]
    wedged_thread = {"tid": "2092", "comm": "vhost-2042", "state": "D",
                     "wchan": "rpc_wait_bit_killable", "vmid": "105", "pid": 2042,
                     "verdict": "wedged", "why": "uninterruptible (D) in rpc_wait_bit_killable"}
    healthy_thread = {"tid": "1996", "comm": "vhost-1935", "state": "S",
                      "wchan": "vhost_task_fn", "vmid": "105", "pid": 1935,
                      "verdict": "ok", "why": "vhost_task_fn"}
    base = {"at": 0, "host": "serv1", "nfs_mounts": [], "self_served": topology,
            "rpc_tasks": 0, "rpc_parked": [], "rpc_unreadable": False,
            "allocstall": 25985, "psi": {"full_avg10": 0.0}, "nfs_inode_cache": 333308}
    incident = dict(base, threads=[wedged_thread])
    previous = dict(base, threads=[wedged_thread])
    code, lines = decide(incident, previous)
    check("decide(): incident -> VHOST_WEDGED", code, VHOST_WEDGED)
    code, lines = decide(incident, dict(base, threads=[]))
    check("decide(): first sample is not yet an alert", code, OK)
    code, lines = decide(dict(base, threads=[healthy_thread]), dict(base, threads=[healthy_thread]))
    check("decide(): healthy -> OK", code, OK)
    code, lines = decide(dict(base, threads=[healthy_thread], allocstall=25985 + ALLOCSTALL_BURST),
                         dict(base, threads=[healthy_thread]))
    check("decide(): a reclaim burst -> RECLAIM_PRESSURE", code, RECLAIM_PRESSURE)
    code, lines = decide(dict(base, threads=[healthy_thread],
                              psi={"full_avg10": PSI_FULL_AVG10}),
                         dict(base, threads=[healthy_thread]))
    check("decide(): memory pressure -> RECLAIM_PRESSURE", code, RECLAIM_PRESSURE)
    code, lines = decide(dict(base, threads=[healthy_thread],
                              rpc_parked=parked_rpcs(incident_tasks)),
                         dict(base, threads=[healthy_thread],
                              rpc_parked=parked_rpcs(incident_tasks)))
    check("decide(): parked RPCs held over two samples -> RPC_PARKED", code, RPC_PARKED)
    code, lines = decide(dict(base, threads=[healthy_thread], self_served=[]), base)
    check("decide(): no self-served mount -> OK", code, OK)

    width = max(len(n) for n, _, _, _ in checks)
    bad = 0
    for name, passed, got, want in checks:
        if not passed:
            bad += 1
        print("  %-*s  %s%s" % (width, name, "ok" if passed else "FAILED",
                                "" if passed else "  (got %r, wanted %r)" % (got, want)))
    print("\n%d checks, %d failed" % (len(checks), bad))
    return 0 if bad == 0 else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", default=True,
                        help="read the state and report it (default)")
    parser.add_argument("--json", action="store_true", help="print the whole collected report")
    parser.add_argument("--quiet", action="store_true", help="print only when something is wrong")
    parser.add_argument("--self-test", action="store_true",
                        help="drive the classifiers with the captured 22.09 state and the captured "
                             "healthy baseline; touches no host and reproduces nothing")
    parser.add_argument("--no-act", action="store_true",
                        help="decide but never notify and never write state")
    args = parser.parse_args()

    if args.self_test:
        return self_test()

    report = collect()
    previous = (load_state().get("last_report") or {})
    code, lines = decide(report, previous)

    if args.json:
        print(json.dumps(report, indent=1, sort_keys=True, default=str))

    if args.no_act:
        for line in lines:
            print(line)
        return code

    act(code, lines, report, args.quiet)
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:
        # 70 is deliberately outside the unit's SuccessExitStatus, so a broken guard is the one thing
        # that reaches OnFailure=rig-notify@. Every other exit code here is a finding, not a failure.
        traceback.print_exc()
        sys.exit(GUARD_BROKE)
'''


UNWEDGE = r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The way out of the vhost/NFS deadlock, written down so it is not re-derived at 02:00.

This is the recovery that worked on 2026-09-22 and on 2026-08-26, in the order it worked. It is not
automatic and it never will be: step 2 is an unclean stop of the app host, and an unclean stop of VM 105
is exactly what [[crash-truncation-recovery]] records as the thing that empties files across the MEGA
tree and then syncs the empties both ways. It needs a person's word, which is what
`--i-accept-the-unclean-stop` is.

WHY THE GENTLE ROUTES DO NOT WORK, SO NOBODY SPENDS THIRTY MINUTES REDISCOVERING IT
------------------------------------------------------------------------------------
All three were tried on 22.09 and all three failed:

  1. bouncing eth0 inside the guest through the guest agent - the guest reported the link back up with
     its address, and `bridge fdb` stayed empty.
  2. `umount -f -l /mnt/pve/mega-domains` on serv1 - the in-flight RPCs outlived the detached
     superblock; wchan unchanged after 10 s.
  3. `ip neigh replace <server> lladdr <mac> dev vmbr0 nud permanent`, so the send would succeed into a
     black hole and the soft timeout could fire - watched 120 s, wchan still `rpc_wait_bit_killable`.

Nothing inside the cycle can break the cycle. `qm shutdown` cannot either: QEMU's main thread is itself
in `__vhost_worker_flush <- vhost_dev_flush <- vhost_net_ioctl`, waiting for the wedged worker, and both
QMP and the guest agent run through that thread.

WHAT ACTUALLY WORKS
--------------------
`rpc_wait_bit_killable` returns on a fatal signal. SIGKILL to the QEMU process therefore aborts the RPC
rather than leaving the 26.08 zombie - which is the whole reason this is `kill -9` on the process and
not a `qm stop`.

  1. kill -9 <qemu pid>
  2. if <vmid>.scope survives, move the surviving thread out of it:
         echo <tid> > /sys/fs/cgroup/cgroup.procs
     A task in D state still migrates. The scope disappears by itself and nothing else is disturbed.
     Without this, `qm start` fails with `timeout waiting on systemd` - the VM cannot start because
     starting it needs memory, and reclaim is stuck on the NFS of the VM being started.
  3. if QEMU then fails with `Device or resource busy`:  ip link del tap<vmid>i0
  4. remove any permanent neighbour entry pinned during diagnosis: ip neigh del <server> dev vmbr0
  5. only if QEMU still wedges in compaction: echo never > /sys/kernel/mm/transparent_hugepage/enabled
  6. qm start <vmid>
  7. afterwards, before trusting anything: look for zero-length files across the MEGA tree. Do not
     assume an idle guest wrote nothing.

  rig-vhost-nfs-unwedge [--vmid 105] [--check] [--run --i-accept-the-unclean-stop] [--thp-off]

`--check` is the default and changes nothing: it prints the current state and the exact commands it
would run, in order, so they can also be run by hand if this tool is not trusted in the moment.
"""
import argparse
import glob
import io
import os
import re
import subprocess
import sys
import time

PROC = "/proc"
QEMU_PIDDIR = "/run/qemu-server"
CGROUP_ROOT = "/sys/fs/cgroup"
ARP = "/proc/net/arp"
MOUNTINFO = "/proc/self/mountinfo"

HEALTHY_WCHAN = ("vhost_task_fn", "0", "")

# The same families rig-vhost-nfs-guard uses, and for the same reason: "wedged" must mean the fault,
# not merely "somewhere I did not expect". QEMU's main thread sits in `poll_schedule_timeout` when it
# is perfectly well (measured live on serv1, 2026-09-22), and an earlier draft of this tool called that
# WEDGED - which would have emptied the `--run` refusal of all meaning on a healthy host.
WEDGE_WCHAN = re.compile(
    r"^(rpc_|xprt_|nfs|__?nfs|_?_?wait_on_bit|folio_wait|wait_on_page|congestion_wait|"
    r"shrink_|do_shrink|prune_icache|super_cache|evict|reclaim_|vhost_dev_flush|__vhost_worker_flush)"
)


def is_wedged(thread):
    """State D, or parked in the NFS/RPC/reclaim family. Nothing else counts."""
    if (thread.get("state") or "").startswith("D"):
        return True
    return bool(thread.get("wchan")) and bool(WEDGE_WCHAN.match(thread["wchan"]))


def read_text(path, default=""):
    try:
        with io.open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return default


def run(command, timeout=120):
    print("    $ %s" % " ".join(command))
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as error:
        print("      -> %s" % error)
        return 255
    for stream in (done.stdout, done.stderr):
        for line in (stream or "").strip().splitlines():
            print("      %s" % line)
    print("      -> exit %s" % done.returncode)
    return done.returncode


def qemu_pid(vmid):
    try:
        return int(read_text(os.path.join(QEMU_PIDDIR, "%s.pid" % vmid)).strip())
    except ValueError:
        return None


def thread_state(pid, tid):
    raw = read_text(os.path.join(PROC, str(pid), "task", str(tid), "stat"))
    if ")" not in raw:
        return ""
    tail = raw.rsplit(")", 1)[1].split()
    return tail[0] if tail else ""


def threads_of(pid):
    base = os.path.join(PROC, str(pid), "task")
    try:
        tids = sorted(os.listdir(base))
    except OSError:
        return []
    return [{"tid": tid,
             "comm": read_text(os.path.join(base, tid, "comm")).strip(),
             "state": thread_state(pid, tid),
             "wchan": read_text(os.path.join(base, tid, "wchan")).strip()} for tid in tids]


def nfs_servers():
    found = []
    for line in read_text(MOUNTINFO).splitlines():
        if " - " not in line:
            continue
        right = line.split(" - ", 1)[1].split()
        if len(right) >= 3 and right[0] in ("nfs", "nfs4"):
            for option in right[2].split(","):
                if option.startswith("addr="):
                    found.append(option[5:])
    return sorted(set(found))


def scope_path(vmid):
    for candidate in glob.glob(os.path.join(CGROUP_ROOT, "*", "%s.scope" % vmid)) + \
                     glob.glob(os.path.join(CGROUP_ROOT, "%s.scope" % vmid)):
        return candidate
    return None


def describe(vmid):
    pid = qemu_pid(vmid)
    print("VM %s" % vmid)
    print("  qemu pid                : %s" % (pid if pid else "NOT RUNNING (no pid file)"))
    wedged = []
    if pid:
        alive = os.path.isdir(os.path.join(PROC, str(pid)))
        print("  process present         : %s" % alive)
        if alive:
            all_threads = threads_of(pid)
            for thread in all_threads:
                worker = thread["comm"].startswith("vhost-")
                if not (worker or thread["tid"] == str(pid)):
                    continue
                bad = is_wedged(thread)
                if bad:
                    wedged.append(thread)
                odd = worker and not bad and thread["wchan"] not in HEALTHY_WCHAN
                print("  %-22s: state %s wchan %s %s"
                      % (thread["comm"] or "tid %s" % thread["tid"], thread["state"] or "?",
                         thread["wchan"] or "-",
                         "<-- WEDGED" if bad else ("<-- unexpected, but not the fault" if odd else "")))
            stuck = [t for t in all_threads if t["state"].startswith("D")]
            print("  threads in D state      : %d of %d" % (len(stuck), len(all_threads)))
    scope = scope_path(vmid)
    print("  cgroup scope            : %s" % (scope or "none"))
    if scope:
        procs = read_text(os.path.join(scope, "cgroup.procs")).split()
        print("  pids in the scope       : %s" % (" ".join(procs) or "(empty)"))
    tap = "tap%si0" % vmid
    print("  %-22s: %s" % (tap, "present" if os.path.exists("/sys/class/net/%s" % tap) else "absent"))
    for server in nfs_servers():
        for line in read_text(ARP).splitlines()[1:]:
            fields = line.split()
            if fields and fields[0] == server:
                print("  arp %-18s: %s flags %s dev %s" % (server, fields[3], fields[2], fields[-1]))
    return pid, wedged


def plan(vmid, pid, thp_off):
    tap = "tap%si0" % vmid
    steps = ["kill -9 %s   # rpc_wait_bit_killable returns on a fatal signal; this aborts the RPC"
             % (pid if pid else "<qemu pid>"),
             "if %s.scope survives: echo <surviving tid> > %s/cgroup.procs" % (vmid, CGROUP_ROOT),
             "if QEMU says 'Device or resource busy': ip link del %s" % tap]
    for server in nfs_servers():
        steps.append("ip neigh del %s dev vmbr0   # only if a permanent entry was pinned in diagnosis"
                     % server)
    if thp_off:
        steps.append("echo never > /sys/kernel/mm/transparent_hugepage/enabled")
    steps.append("qm start %s" % vmid)
    steps.append("then: check the MEGA tree for zero-length files before trusting anything")
    return steps


def do_run(vmid, pid, thp_off):
    if not pid:
        print("no QEMU pid for VM %s - there is nothing to kill. Try `qm start %s`." % (vmid, vmid))
        return 1

    print("\n[1/6] kill -9 %s" % pid)
    run(["kill", "-9", str(pid)])

    print("\n[2/6] waiting up to 60s for the process to go")
    for _ in range(60):
        if not os.path.isdir(os.path.join(PROC, str(pid))):
            break
        time.sleep(1)
    gone = not os.path.isdir(os.path.join(PROC, str(pid)))
    print("    process gone: %s" % gone)

    print("\n[3/6] the cgroup scope")
    scope = scope_path(vmid)
    if not scope:
        print("    %s.scope is already gone" % vmid)
    else:
        procs = read_text(os.path.join(scope, "cgroup.procs")).split()
        if not procs:
            print("    %s is empty; systemd will release it" % scope)
        for tid in procs:
            print("    moving %s out of the scope (a task in D state still migrates)" % tid)
            try:
                with io.open(os.path.join(CGROUP_ROOT, "cgroup.procs"), "w") as handle:
                    handle.write(tid)
            except OSError as error:
                print("      -> %s" % error)
        for _ in range(30):
            if not scope_path(vmid):
                break
            time.sleep(1)
        print("    scope now: %s" % (scope_path(vmid) or "gone"))

    print("\n[4/6] the orphaned tap")
    tap = "tap%si0" % vmid
    if os.path.exists("/sys/class/net/%s" % tap):
        run(["ip", "link", "del", tap])
    else:
        print("    %s is already gone" % tap)

    print("\n[5/6] permanent neighbour entries pinned during diagnosis")
    for server in nfs_servers():
        for line in read_text(ARP).splitlines()[1:]:
            fields = line.split()
            # /proc/net/arp flags: 0x6 == ATF_COM|ATF_PERM, i.e. a hand-pinned entry
            if fields and fields[0] == server and fields[2].lower() in ("0x6", "0x06"):
                run(["ip", "neigh", "del", server, "dev", fields[-1]])

    if thp_off:
        print("\n[5b] transparent hugepages off (compaction wedged QEMU on 26.08)")
        try:
            with io.open("/sys/kernel/mm/transparent_hugepage/enabled", "w") as handle:
                handle.write("never")
            print("    written")
        except OSError as error:
            print("    -> %s" % error)

    print("\n[6/6] qm start %s" % vmid)
    code = run(["qm", "start", str(vmid)], timeout=300)

    print("\nBefore trusting anything: look for zero-length files across the MEGA tree. An unclean stop"
          "\nof this guest has truncated files before, and MEGA then spreads the empties both ways.")
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--vmid", default="105", help="the wedged guest (default 105, the app host)")
    parser.add_argument("--run", action="store_true", help="actually perform the recovery")
    parser.add_argument("--i-accept-the-unclean-stop", dest="accepted", action="store_true",
                        help="required with --run: this is an unclean QEMU stop and files have been "
                             "truncated by one before")
    parser.add_argument("--thp-off", action="store_true",
                        help="also disable transparent hugepages (26.08 needed this; 22.09 did not)")
    parser.add_argument("--force", action="store_true",
                        help="run even when no thread looks wedged")
    args = parser.parse_args()

    pid, wedged = describe(args.vmid)

    print("\nthe plan, in order:")
    for index, step in enumerate(plan(args.vmid, pid, args.thp_off), 1):
        print("  %d. %s" % (index, step))

    if not args.run:
        print("\n(--check: nothing was changed. To perform it: "
              "rig-vhost-nfs-unwedge --vmid %s --run --i-accept-the-unclean-stop)" % args.vmid)
        return 0
    if not args.accepted:
        print("\nrefusing: --run needs --i-accept-the-unclean-stop. This kills the app host's QEMU "
              "with SIGKILL.", file=sys.stderr)
        return 2
    if not wedged and not args.force:
        print("\nrefusing: no vhost or main thread of VM %s looks wedged. Nothing here is the "
              "recovery for a guest that is merely slow. Use --force to override." % args.vmid,
              file=sys.stderr)
        return 3
    return do_run(args.vmid, pid, args.thp_off)


if __name__ == "__main__":
    sys.exit(main())
'''


NOTIFY_HELPER = r'''#!/bin/bash
# Tell a human that a unit failed on the hypervisor.
#
# serv1 has no local `rig-notify`; the channel every host-resident guard here already uses is
# `pct exec 104 -- /usr/local/bin/rig-notify` (see rig-hv-pull and rig-pvestatd-probe). This exists as
# a script rather than inline in the unit because the gateway's one-line ExecStart needs four levels of
# quoting to embed a journalctl pipeline, and a quoting mistake there fails silently - in the tool whose
# whole job is to stop failures being silent.
set -u
unit="${1:-}"
[ -n "$unit" ] || exit 0
tail_lines="$(journalctl -u "$unit" -n 6 --no-pager -o cat 2>/dev/null | tr '\n' '|' | cut -c1-600)"
exec timeout 60 pct exec 104 -- /usr/local/bin/rig-notify --urgent \
  "$unit failed on $(hostname -s): $tail_lines"
'''


NOTIFY_TEMPLATE = """[Unit]
Description=Tell a human that %i failed
# Written by rig/.a-vhost-worker-in-nfs-reclaim-deadlocks-the-app-host.py. serv1 carries no rig-notify
# of its own; the helper reaches the one in CT 104, the same channel rig-hv-pull already uses.

[Service]
Type=oneshot
ExecStart=/usr/local/bin/rig-notify-unit-failed %i
TimeoutStartSec=90
"""


DROPIN = """[Unit]
# A silent failure is not a failure anybody acts on. See rig-notify@.service.
OnFailure=rig-notify@%n.service
"""


SERVICE = """[Unit]
Description=Is a vhost worker blocked in NFS on the guest it serves? (22.09: the cycle that took the hypervisor down)
Documentation=file://{guard}
After=pve-cluster.service
Wants=pve-cluster.service

[Service]
Type=oneshot
ExecStart={guard} --quiet
# Bounded hard. Every read is procfs or debugfs, and the one debugfs read has its own 10s deadline in a
# forked child, so this ceiling can only be reached if the guard is itself broken - which is what
# OnFailure is for.
TimeoutStartSec=120
# 1..5 are findings, not unit failures: a wedged hypervisor is exactly when this must keep running.
# 70 is deliberately absent, so a traceback inside the guard reaches rig-notify@ and nothing else does.
SuccessExitStatus=0 1 2 3 4 5
# It has to be able to run while the host is at load average 26.
Nice=-5
"""


TIMER = """[Unit]
Description=Check the vhost/NFS reclaim cycle every {interval}s (22.09)

[Timer]
# VM 105 is only launched at boot+65s; there is no vhost thread to read before then.
OnBootSec=120s
OnUnitActiveSec={interval}s
AccuracySec=1s
Unit=rig-vhost-nfs-guard.service

[Install]
WantedBy=timers.target
"""


SYSCTL = """# Installed by rig/.a-vhost-worker-in-nfs-reclaim-deadlocks-the-app-host.py
#
# Arrow one of the 22.09 cycle is direct reclaim: the vhost worker asked for one page inside
# alloc_skb_with_frags, could not get it above the low watermark, and descended into
# try_to_free_pages -> the NFS shrinker -> a DELEGRETURN that only the wedged guest could answer.
#
# min_free_kbytes was 67584 (66 MB) - the kernel's boot-time default for this 30 GB host, chosen before
# 24 GB of it was committed to guests. 262144 (256 MB) is 0.8 % of RAM, an order of magnitude below the
# ~5 % at which reservations start causing premature OOM, and it gives kswapd the headroom to keep the
# vhost worker's GFP_KERNEL allocation out of direct reclaim.
#
# This lowers the probability of arrow one. It does NOT remove the cycle: the only thing that does is
# serv1 not mounting an export served by a guest it hosts. Measured before: 25985 allocstalls in
# 19h22m, delta 0 over a quiet 15 minutes. rig-vhost-nfs-guard reports the delta every 30 s, so the
# effect of this line is observable rather than assumed.
vm.min_free_kbytes = {min_free_kb}
"""


# ----------------------------------------------------------------------------------------- helpers

def render_guard(confirm, allocstall, psi_full):
    body = (GUARD.replace("__CONFIRM__", str(confirm))
                 .replace("__ALLOCSTALL__", str(allocstall))
                 .replace("__PSIFULL__", repr(float(psi_full))))
    ast.parse(body)
    return body


def render_unwedge():
    ast.parse(UNWEDGE)
    return UNWEDGE


def shell_ok(text):
    handle, path = tempfile.mkstemp(prefix="rig-%s-" % SLUG)
    try:
        os.write(handle, text.encode("utf-8"))
        os.close(handle)
        done = subprocess.run(["bash", "-n", path], capture_output=True, text=True, timeout=30)
        if done.returncode != 0:
            raise ValueError("bash -n refused the notify helper: %s" % done.stderr.strip()[:300])
        return text
    finally:
        os.unlink(path)


def validate_unit(text, path):
    parser = configparser.RawConfigParser(strict=False, allow_no_value=True)
    parser.optionxform = str
    parser.read_string(text)
    wanted = "Timer" if path.endswith(".timer") else "Service"
    if wanted not in parser.sections():
        raise ValueError("%s has no [%s] section" % (path, wanted))
    if "Unit" not in parser.sections():
        raise ValueError("%s has no [Unit] section" % path)
    return True


def write_file(path, content, mode, root=None):
    """Idempotent: identical content is a no-op; otherwise `.bak-<slug>` beside it (once), then a
    temp file in the same directory and an atomic os.replace."""
    target = (root.rstrip("/") + path) if root else path
    try:
        with io.open(target, encoding="utf-8") as handle:
            if handle.read() == content:
                return "unchanged"
    except OSError:
        pass
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if os.path.exists(target):
        backup = target + ".bak-" + SLUG
        if not os.path.exists(backup):
            shutil.copy2(target, backup)
    tmp = target + ".tmp-" + SLUG
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, target)
    return "written"


def run_command(command, timeout=120):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as error:
        return subprocess.CompletedProcess(command, 255, "", str(error))


def systemd_verify(units):
    holding = tempfile.mkdtemp(prefix="rig-%s-verify-" % SLUG)
    try:
        paths = []
        for path, text in units:
            here = os.path.join(holding, os.path.basename(path))
            with io.open(here, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
            paths.append(here)
        return run_command(["systemd-analyze", "verify"] + paths)
    finally:
        shutil.rmtree(holding, ignore_errors=True)


def md5(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def payloads(args):
    guard = render_guard(args.confirm, args.allocstall, args.psi_full)
    unwedge = render_unwedge()
    helper = shell_ok(NOTIFY_HELPER)
    service = SERVICE.format(guard=GUARD_PATH)
    timer = TIMER.format(interval=args.interval)
    sysctl = SYSCTL.format(min_free_kb=args.min_free_kb)
    validate_unit(service, SERVICE_PATH)
    validate_unit(timer, TIMER_PATH)
    validate_unit(NOTIFY_TEMPLATE, NOTIFY_TEMPLATE_PATH)
    return {"guard": guard, "unwedge": unwedge, "helper": helper, "service": service,
            "timer": timer, "sysctl": sysctl}


# -------------------------------------------------------------------------------------- the modes

def do_check(args):
    made = payloads(args)
    print("== what this script would install, and what is on this host now ==\n")
    for path, key in ((GUARD_PATH, "guard"), (UNWEDGE_PATH, "unwedge"),
                      (NOTIFY_HELPER_PATH, "helper"), (SERVICE_PATH, "service"),
                      (TIMER_PATH, "timer"), (SYSCTL_PATH, "sysctl")):
        live = ""
        try:
            with io.open(path, encoding="utf-8") as handle:
                live = handle.read()
        except OSError:
            pass
        same = "same" if live == made[key] else ("ABSENT" if not live else "DIFFERS")
        print("  %-52s %-7s  md5(rendered)=%s" % (path, same, md5(made[key])))
    live = ""
    try:
        with io.open(NOTIFY_TEMPLATE_PATH, encoding="utf-8") as handle:
            live = handle.read()
    except OSError:
        pass
    print("  %-52s %-7s  md5(rendered)=%s"
          % (NOTIFY_TEMPLATE_PATH,
             "same" if live == NOTIFY_TEMPLATE else ("ABSENT" if not live else "DIFFERS"),
             md5(NOTIFY_TEMPLATE)))
    for unit in DROPIN_UNITS:
        path = "/etc/systemd/system/%s.d/50-notify-on-failure.conf" % unit
        exists = os.path.exists(path)
        print("  %-52s %s" % (path, "present" if exists else "ABSENT"))

    print("\n  vm.min_free_kbytes live : %s (this would set %s)"
          % (run_command(["sysctl", "-n", "vm.min_free_kbytes"]).stdout.strip(), args.min_free_kb))
    done = run_command(["systemctl", "is-active", "rig-vhost-nfs-guard.timer"])
    print("  guard timer is-active   : %s" % (done.stdout or done.stderr).strip())

    if os.path.exists(GUARD_PATH):
        print("\n== what the installed guard sees right now ==")
        done = run_command([GUARD_PATH, "--no-act"], timeout=90)
        print(done.stdout or done.stderr)
    else:
        print("\n(the guard is not installed yet, so there is nothing to measure through it)")
    return 0


def do_install(args):
    root = args.root
    made = payloads(args)
    print("payloads   : ast.parse clean (guard %d lines, unwedge %d lines), bash -n clean (helper)"
          % (len(made["guard"].splitlines()), len(made["unwedge"].splitlines())))
    print("units      : [Unit]+[Service] / [Unit]+[Timer] present in all three")

    if not root:
        done = systemd_verify([(SERVICE_PATH, made["service"]), (TIMER_PATH, made["timer"]),
                               (NOTIFY_TEMPLATE_PATH, NOTIFY_TEMPLATE)])
        verdict = (done.stdout + done.stderr).strip()
        if done.returncode != 0 and "Failed to" in verdict:
            print("systemd-analyze verify refused the units:\n%s" % verdict, file=sys.stderr)
            return 1
        print("systemd-analyze verify: %s" % (verdict or "clean"))

    # The guard proves itself before it is allowed onto a timer.
    holding = tempfile.mkdtemp(prefix="rig-%s-selftest-" % SLUG)
    try:
        candidate = os.path.join(holding, "rig-vhost-nfs-guard")
        with io.open(candidate, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(made["guard"])
        os.chmod(candidate, 0o755)
        done = run_command([sys.executable, candidate, "--self-test"], timeout=120)
        print("\n== guard --self-test, before install ==\n%s" % (done.stdout or done.stderr))
        if done.returncode != 0:
            print("refusing to install: the guard's own self-test failed", file=sys.stderr)
            return 1
    finally:
        shutil.rmtree(holding, ignore_errors=True)

    print("\n== writing ==")
    for path, content, mode in ((GUARD_PATH, made["guard"], 0o755),
                                (UNWEDGE_PATH, made["unwedge"], 0o755),
                                (NOTIFY_HELPER_PATH, made["helper"], 0o755),
                                (NOTIFY_TEMPLATE_PATH, NOTIFY_TEMPLATE, 0o644),
                                (SERVICE_PATH, made["service"], 0o644),
                                (TIMER_PATH, made["timer"], 0o644),
                                (SYSCTL_PATH, made["sysctl"], 0o644)):
        print("  %-52s %s" % (path, write_file(path, content, mode, root)))
    for unit in DROPIN_UNITS:
        path = "/etc/systemd/system/%s.d/50-notify-on-failure.conf" % unit
        # Only for units that exist here; a drop-in for a unit this host does not run is dead weight.
        if root or os.path.exists("/etc/systemd/system/%s" % unit):
            print("  %-52s %s" % (path, write_file(path, DROPIN, 0o644, root)))
        else:
            print("  %-52s skipped (no such unit on this host)" % path)

    if root:
        print("\nrehearsal under %s: the real host was not touched and no command was run." % root)
        return 0

    for command in (["systemctl", "daemon-reload"],
                    ["sysctl", "-p", SYSCTL_PATH],
                    ["systemctl", "enable", "--now", "rig-vhost-nfs-guard.timer"]):
        done = run_command(command)
        print("  %-52s exit %s %s" % (" ".join(command), done.returncode,
                                      ((done.stdout or "") + (done.stderr or "")).strip()[:160]))
        if done.returncode != 0:
            return 1

    print("\n== post-install assertions ==")
    failures = []
    for path, content in ((GUARD_PATH, made["guard"]), (UNWEDGE_PATH, made["unwedge"]),
                          (NOTIFY_HELPER_PATH, made["helper"]),
                          (SERVICE_PATH, made["service"]), (TIMER_PATH, made["timer"]),
                          (SYSCTL_PATH, made["sysctl"])):
        with io.open(path, encoding="utf-8") as handle:
            live = handle.read()
        ok = live == content
        print("  %-52s live==rendered %s md5=%s" % (path, ok, md5(live)))
        if not ok:
            failures.append(path)
        backup = path + ".bak-" + SLUG
        if os.path.exists(backup):
            with io.open(backup, encoding="utf-8") as handle:
                if handle.read() == live:
                    failures.append("%s is identical to its backup" % path)

    done = run_command(["systemctl", "show", "rig-vhost-nfs-guard.timer",
                        "-p", "TimersMonotonic", "-p", "Unit", "-p", "UnitFileState"])
    print("  systemctl show timer: %s" % " ".join((done.stdout or "").split()))
    done = run_command(["systemctl", "show", "rig-vhost-nfs-guard.service",
                        "-p", "OnFailure", "-p", "SuccessExitStatus", "-p", "ExecStart"])
    for line in (done.stdout or "").strip().splitlines():
        print("  systemctl show service: %s" % line[:200])
    done = run_command(["sysctl", "-n", "vm.min_free_kbytes"])
    live_min_free = (done.stdout or "").strip()
    print("  vm.min_free_kbytes effective: %s (wanted %s)" % (live_min_free, args.min_free_kb))
    if live_min_free != str(args.min_free_kb):
        failures.append("vm.min_free_kbytes is %s, not %s" % (live_min_free, args.min_free_kb))

    done = run_command([GUARD_PATH, "--no-act"], timeout=90)
    print("\n== the guard against the live host ==\n%s" % (done.stdout or done.stderr))

    if failures:
        print("POST-INSTALL ASSERTIONS FAILED: %s" % "; ".join(failures), file=sys.stderr)
        return 1
    print("all post-install assertions passed")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", default=True,
                      help="read-only: what is installed here and what the guard sees (default)")
    mode.add_argument("--install", action="store_true",
                      help="write the guard, the recovery tool, the units and the sysctl, then "
                           "enable the timer")
    parser.add_argument("--confirm", type=int, default=DEFAULT_CONFIRM,
                        help="consecutive samples before anyone is paged (default %d)" % DEFAULT_CONFIRM)
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL,
                        help="seconds between checks (default %d)" % DEFAULT_INTERVAL)
    parser.add_argument("--allocstall", type=int, default=DEFAULT_ALLOCSTALL,
                        help="direct-reclaim stalls in one interval that count as a burst "
                             "(default %d; the measured healthy delta is 0)" % DEFAULT_ALLOCSTALL)
    parser.add_argument("--psi-full", type=float, default=DEFAULT_PSI_FULL,
                        help="/proc/pressure/memory full avg10 that counts as pressure "
                             "(default %.1f; measured healthy 0.00)" % DEFAULT_PSI_FULL)
    parser.add_argument("--min-free-kb", type=int, default=DEFAULT_MIN_FREE_KB,
                        help="vm.min_free_kbytes (default %d, up from the boot default 67584)"
                             % DEFAULT_MIN_FREE_KB)
    parser.add_argument("--root", help="rehearse the install against a synthetic tree; runs no command")
    args = parser.parse_args()

    if args.min_free_kb > 1600000:
        print("refusing: %s kB is above 5%% of this host's 30 GB, where a reservation starts causing "
              "premature OOM instead of preventing reclaim." % args.min_free_kb, file=sys.stderr)
        return 2
    if args.confirm < 1:
        print("refusing: --confirm below 1 means no sample is ever confirmed.", file=sys.stderr)
        return 2

    if args.install or args.root:
        return do_install(args)
    return do_check(args)


if __name__ == "__main__":
    sys.exit(main())
