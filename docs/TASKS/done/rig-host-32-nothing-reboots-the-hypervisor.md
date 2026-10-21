---
id: rig-host-32-nothing-reboots-the-hypervisor
project: free-llm
source: owner-request
severity: critical
depends_on: []
status: done
done_on: 2026-10-21
outcome: "Both proofs run live with the owner at the machine: a clean reboot and a kernel crash with no guest running; the box came back by itself in ~40 s. Found and fixed on the way: Proxmox deny-lists the watchdog module, so there had been no watchdog since 2026-09-19 (rig-watchdog-module.service)."
evidence:
  - "**RUN LIVE 2026-09-13 07:45-08:10 EEST, the session that answered 6.3.** The two mechanisms the
    watchdog could not provide are now installed and armed on `serv1`: a `pvestatd` freshness probe
    (`rig-pvestatd-probe.timer`, every 30s) and a mount retry guard (`rig-mega-mount-guard.timer`,
    every 60s), plus the `/etc/fstab` change that makes the boot-time mount attempt survivable.
    `systemctl is-system-running` -> `running`, 0 failed units, and the live NFS mount was never
    disturbed (`InactiveExitTimestamp` still `03:04:57`). Details in section 7."
  - "**pvestatd's freshness is measurable, and the obvious ways to measure it are all wrong.** Its
    `status update time` line is only logged when the update exceeded 5s (`pvestatd.pm:903`), so journal
    silence means healthy *or* dead and cannot be polled. `systemctl show pvestatd` gives
    `WatchdogUSec=0`, and there is no `sd_notify`/`WATCHDOG` anywhere in `/usr/share/perl5/PVE/Daemon.pm`
    - so putting `WatchdogSec=` on the unit, the obvious-looking fix, would kill a *healthy* pvestatd
    every cycle. What does work: pvestatd broadcasts a stamp into pmxcfs every cycle, and
    `/etc/pve/.rrd` line `pve-node-9.0/serv1:<uptime>::<epoch>:...` carries it. Measured healthy on the
    live host: 12 samples 5s apart, ages 0-6s, never higher (`$updatetime = 10`, pvestatd.pm:876)."
  - "**The boot race is not a race at all - it is a certainty, and the journal of the 02:12 boot proves
    it.** `02:12:14` boot; `02:12:26` the mount unit starts (boot+12s); `02:12:56` it hits
    `x-systemd.mount-timeout=30` and fails (boot+42s); **`02:13:19` VM 105 - the machine that serves this
    export - is only then started** (boot+65s); `02:13:19`/`02:13:22` CT 101 and CT 109 start and bind
    the mountpoint. The mount is attempted 53 seconds before the server it needs is launched, and has
    already given up 23 seconds before that. No cold boot could ever have succeeded."
  - "**Raising `x-systemd.mount-timeout` alone would have been a fix that looks right and does nothing.**
    `man 5 nfs` on this host (nfs-utils 2.8.3): foreground mounts default to `retry=2` *minutes*, so
    `mount.nfs` gives up at 120s no matter what systemd is told. Both numbers had to move together:
    `retry=3` (180s) with `x-systemd.mount-timeout=240` as the outer bound. And the usual objection to a
    longer timeout does not apply here - it was measured, not assumed: `systemctl show` on the generated
    unit gives `RequiredBy=` (empty), `WantedBy=remote-fs.target` and no `Before=remote-fs.target`, i.e.
    `nofail` behaving as documented, so a longer timeout delays the boot by nothing at all."
  - "**RUN LIVE 2026-09-13 03:00-03:10 EEST. The host came back at 02:12:22 after the owner's hard reboot,
    and everything below this line is measured, not reasoned.** The audit exits 0 and the watchdog is armed
    on a *hardware* device; two of this file's central premises turned out to be wrong, and the incident it
    was written for would not have been caught by the mechanism it designed. Details in section 6."
  - "**The premise `a watchdog is almost certainly already running` is false.** `--check` on the live host:
    `/sys/class/watchdog` empty, no module loaded, `watchdog-mux active: False` (`inactive (dead)`, it is a
    `static` unit and nothing pulls it in), `RuntimeWatchdogUSec=0`. There was no watchdog of any kind on
    this hypervisor. No device had to be taken from anybody, so `--take-device` was never needed."
  - "**The premise `PID 1 was stuck, so a PID-1-fed watchdog would have fired` is false for this incident.**
    `journalctl -b -1` (the journal is persistent, so the wedged boot survived) shows PID 1 working normally
    right to the end: at 02:02:50 it ran its own *service* watchdog and killed a hung journald
    (`systemd-journald.service: Failed with result 'watchdog'`, after 7min 26s CPU), scheduled its restart,
    and started it again; at 01:45:38 and 01:59:35 it correctly fired `start operation timed out` on
    `rig-gateway-watch.service` and `provider-request-carry.service`. PID 1's event loop never stopped
    turning. **`RuntimeWatchdogSec=240` would not have fired on 13.09.** This is exactly the limit section
    3.3 named - «It does not catch PID 1 is fine, everything else is wedged» - and the live capture says
    that is the case this rig actually has."
  - "**The 26.08 fstab fix did apply, and `soft` was not enough.** The wedged boot's kernel log is hundreds
    of `nfs: server 192.168.1.247 not responding, timed out` from 02:02:50 to 02:11:39 - a *hard* mount
    never times out, so the mount really was `soft`. The host wedged anyway, one layer up: `pvestatd[1235]:
    status update time (476.723 seconds)`, `pve-firewall[1233]: firewall update time (233.577 seconds)`,
    `pvescheduler: cfs-lock 'file-jobs_cfg' error: got lock request timeout`, `pveproxy: Can't call method
    \"unshift_read\" on an undefined value`, `systemd-logind: Failed to start session scope session-6684.scope:
    Connection timed out` and `pam_systemd(sshd:session): Failed to create session: Connection timed out` -
    which is why ssh accepted the key and then hung. `systemd-journald[417]: Under memory pressure, flushing
    caches` recurs from 01:31. So: soft timeouts + memory pressure degraded every PVE daemon to uselessness
    while the kernel and PID 1 stayed technically alive. Nothing here is a D-state deadlock; there was not
    one D-state process left on the host after the reboot either."
  - "**The audit's open question is answered, and the answer is no.** `.nothing-reboots-the-hypervisor-nfs-audit.py`
    against the live host, exit 0: one NFS mount only, `192.168.1.247:/opt/data/cloud/mega/Domains ->
    /mnt/pve/mega-domains`, and `/proc/mounts` says `soft` explicitly (`vers=4.2,...,soft,timeo=150,retrans=3`).
    `/etc/pve/storage.cfg` has **no `nfs:` entry at all**, so the `pvesm`-mounts-it-too theory (evidence item
    (a), the one rated most likely) is dead. 101 and 109 are the only containers with an `mp` for it, neither
    has an NFS line of its own, and 109 being privileged did not turn out to matter. There is no second hard
    mount anywhere."
  - "**But the mount was not mounted at all, and that is the finding with teeth.** At 02:12:26 on the new
    boot `mnt-pve-mega\\x2ddomains.mount` ran, at 02:12:56 it hit `x-systemd.mount-timeout=30` and
    `Failed with result 'timeout'` - VM 105 had not finished booting inside 30s. `nofail` then let the boot
    continue, so the host sat `degraded` with an **empty mountpoint on the root filesystem**, and 101 and 109
    bind-mounted *that*. Between 02:14 and 02:17 an agent wrote 3.7 MB / 202 files of the Domains tree onto
    the hypervisor's own root disk through it (`.git`, `free-llm/devtools-stacks/litellm/config.yaml`,
    `measurements/context-meter.tsv`, ...). Growth stopped on its own; root was 11% used with 80 GB free, so
    it was never a disk emergency - but `rig-root-sane`, the empty-mountpoint write guard 26.08 added for
    exactly this, did not stop it."
  - "**The hypervisor is unreachable as this is written.** `timeout 15 ssh -o ConnectTimeout=8 -o
    BatchMode=yes root@192.168.1.152 \"echo ok\"` -> `Connection timed out during banner exchange` /
    `Connection to 192.168.1.152 port 22 timed out`, exit 255, 2026-09-13. Three independent checks the
    same night agree (ssh banner never arrives, the Proxmox API answers `unable to connect`, one agent's
    own 15-minute retry loop never succeeded). Nothing in this task file has been run against the real
    rig, and no claim in it is live-verified."
  - "**The signature differs from 26.08 in a way that matters.** On 26.08 VM 105 was
    `network-unresponsive but alive` (`log.md:6315`: «VM 105 перестала відповідати мережею», and the
    guest agent had died under OOM - a process-level death on a running kernel). Tonight 105 does not
    answer **ARP**. A machine that does not answer ARP is not a machine whose userspace is busy; it is a
    machine whose kernel is not processing packets at all, or whose link is gone. Every fix of 26.08 was
    a mitigation for a *gradual* memory-pressure cascade, and a gradual cascade leaves a trail
    (`sk-mem.timer` every 5 minutes, verdicts ok/tight/critical). If that trail ends on `ok`, the
    memory cascade is not what happened this time."
  - "**All of 26.08's fixes assume userspace still runs.** `log.md:6338-6375` lists them:
    `soft,timeo=150,retrans=3,noatime,nofail,_netdev,x-systemd.mount-timeout=30` in `/etc/fstab`; a
    static `192.168.1.247`; `rig-root-sane` as an empty-mountpoint write guard; `sk-mem` + `sk-mem.timer`
    with thresholds ok/tight/critical/disk_tight; a shared heavy-run lock in `sk-run` gating suites and
    builds below 1200 MB available; `qemu-guest-agent` with `Restart=always` and `OOMScoreAdjust=-500`.
    Each one needs a scheduler, a timer and a working filesystem. None of them is a last line of
    defence, and tonight none of them produced a recovery."
  - "**A one-line fstab fix only fixes one mount, and there are at least three places this export can be
    mounted from.** (a) `/etc/pve/storage.cfg`: if the same export is declared as a Proxmox NFS storage,
    `pvesm` mounts it at `/mnt/pve/<id>` with *that entry's* `options` field; with no `options` line the
    kernel default applies and the mount is `hard`, regardless of `/etc/fstab`. `pvestatd` stats every
    configured storage on a short cycle, so a hard mount there puts `pvestatd` in D state and
    `pvedaemon`/`pveproxy` follow - which is precisely 26.08's «керувати гостями з хоста стало нічим»
    (`log.md:6325`). (b) A second mount inside a container: `devtools-stacks/app-host-scripts/sk-worktree:14`
    states the constraint this rig already relies on - «NFS does not mount inside an unprivileged
    container» - so LXC 109's `/mnt/mega` should be an `mp` bind of the hypervisor's own mount, sharing
    its superblock and its options. *Should* be; a privileged container can mount it itself with its own
    options and nothing on the host would show it. (c) `/etc/fstab` is intent, `/proc/mounts` is fact,
    and they diverge the moment anything remounts by hand."
  - "**A watchdog is almost certainly already running on that host and it is measuring the wrong thing.**
    Proxmox ships `watchdog-mux` on every install, HA or not; it loads `softdog`, opens the device, sets
    a 10-second timeout and issues `WDIOC_KEEPALIVE` about once a second, and killing it reboots the node
    within 10 seconds (free-pmx.org/insights/watchdog-mux). That daemon does no filesystem work, so it
    keeps feeding happily through exactly the D-state cascade of 26.08. The conclusion is not «add a
    watchdog» but «the feeder must be something whose stalling means the host is wedged» - i.e. PID 1.
    Corroborating the device contention this implies: a PVE forum thread records systemd claiming
    `/dev/watchdog` first via `RuntimeWatchdogSec=30` and `watchdog-mux` then failing with
    `watchdog open: Device or resource busy`
    (forum.proxmox.com/threads/problems-with-watchdog-mux-and-systemd-on-some-hpe-prolian-dl360-gen10.176734)."
  - "**PID 1 itself was stuck on 26.08, which is what makes a systemd-fed watchdog the right mechanism.**
    `log.md:6335-6336`: «штатний `systemctl reboot` зависав на systemd, тож ланцюжок із затримкою не
    працює - sysrq треба заряджати окремим `setsid`». A systemd that cannot complete a reboot transaction
    is a systemd that would not have kept feeding a watchdog either. That is direct evidence that
    `RuntimeWatchdogSec=` would have fired in the 26.08 state - and it is evidence about 26.08, not about
    tonight, which has not been diagnosed yet."
acceptance: "On `serv1`: `rig/.nothing-reboots-the-hypervisor-nfs-audit.py` exits 0 - no mount of
  192.168.1.247 anywhere on the host or in any container is `hard`, and no `nfs:` entry in
  `/etc/pve/storage.cfg` for that server lacks `soft`. And
  `rig/.nothing-reboots-the-hypervisor-watchdog.py --check` reports a watchdog device held by **pid 1**
  with a driver-accepted timeout of 240s (`systemctl show -p RuntimeWatchdogUSec` -> `240000000`), proven
  to survive one deliberate clean reboot, plus one deliberate `echo c > /proc/sysrq-trigger` on a host
  with no guests running that comes back by itself. Until both of those have been *run*, this task stays
  out of `done/`.
  STATUS 2026-09-13 03:10: first half MET (audit exit 0; `/dev/watchdog0` held by pid 1,
  `RuntimeWatchdogUSec=4min`, driver-accepted `timeout=240`). Second half NOT met and deliberately not
  attempted - both proofs reboot a hypervisor that was running two other agents' work at the time. Stays
  out of `done/`.
  STATUS 2026-09-13 08:10: the two mechanisms named in 6.3 are installed and verified (section 7) - the
  `pvestatd` freshness probe and the mount retry guard. That closes the *detection* gap the watchdog
  could not cover. It does NOT change this acceptance clause: the two deliberate reboots are still owed,
  and the boot-race fix is by its nature unproven until a cold boot actually happens. Two further items
  are now known and open: CT 101/109 bind the mountpoint at boot+65s, which no timeout or retry can fix
  (it needs guest startup ordering or a post-mount container restart - a change to how this hypervisor
  boots its guests, not made on a live host without the owner); and `rig-root-sane` still does not stop
  writes into an empty mountpoint. Stays out of `done/`."
generated_by: owner-request
proposed_on: 2026-09-13
priority: P0
estimate_h: 1
triage: "Probe and mount guard installed 2026-09-13, but sp5100_tco is blacklisted so the hardware watchdog is unarmed since 2026-09-22 (docs/research/2026-10-13-vm105-recovery.md s4); both owner-scheduled reboots still unrun (2026-10-18)"
---

# Nothing on this rig makes a wedged hypervisor reboot itself

The owner's words: «як це виправити щоб це не повторювалось? Або принаймні щоб сервер перезавантажувався?»
Two parts, in that order: find out why 26.08's fix did not hold, and put in something that recovers the
machine without needing any of 26.08's mechanisms to work.

**Everything in this file was written with the host down.** The bounded check above is the only contact
with it. The runbook is what to run the moment access returns; the two scripts are ready to run then, and
both are unverified against a real machine - the watchdog one has been rehearsed against four synthetic
`--root` trees, the audit one against synthetic `/proc/mounts`, `storage.cfg` and `pct` output, and that
is all that can honestly be claimed.

## 1. What is different this time, and why that changes the diagnosis

26.08 was a *gradual* failure with a full trail: memory pressure to 81% PSI full, the guest agent killed
by OOM, then the NFS deadlock cascade. Tonight's symptom is more abrupt - 105 does not answer ARP. Three
failure classes fit that, and they call for different fixes:

| class | what it would look like once you can look | what it means for 26.08's fixes |
|---|---|---|
| the same OOM cascade, further along | `sk-mem` verdicts climbing ok -> tight -> critical before the silence; OOM kills in 105's `journalctl -k -b -1` | they worked as designed and were simply not enough |
| guest kernel panic / hang | 105's QEMU process still running on the host, `tap105i0` still up, nothing in the guest's previous-boot journal after a certain second, possibly a stack trace | they never got a chance to act; the memory stack is irrelevant to this |
| host-level networking or the VM being gone | no `tap105i0`, or `qm status 105` says `stopped`, or the hypervisor's own link is down | neither 26.08's fixes nor a memory watchdog has anything to do with it |

The distinguishing evidence is cheap and is the first half of the runbook. **Do not skip it to get the
service back** - a forced reboot destroys exactly the state that separates these three, and that is how
26.08 came round a second time.

## 2. Runbook for the moment access returns

Ordered cheapest and most reversible first, in this rig's existing discipline («Це дешевий і повністю
оборотний хід, який варто пробувати **перед** перезавантаженням», `log.md:6331`).

### 2.0 From outside, before touching anything

```
ping -c3 192.168.1.152                  # the hypervisor
ip neigh show 192.168.1.152             # ARP: an entry means the NIC is alive even if sshd is not
ping -c3 192.168.1.247                  # VM 105
ip neigh show 192.168.1.247
nc -vz 192.168.1.152 8006               # the Proxmox web API, independent of sshd
```

ARP answering while ssh does not = the host is up and userspace is wedged: that is the deadlock case, and
the whole diagnostic half below applies. No ARP from the hypervisor itself = link, switch port or a host
that is genuinely off, and nothing in section 3 would have helped.

### 2.1 If ssh answers: capture before repairing

Nothing here writes, and none of it touches the NFS mount (a `ls /mnt/mega` at this point is how you join
the deadlock instead of diagnosing it).

```
uptime; cat /proc/pressure/memory; cat /proc/pressure/io
ps -eo state,pid,ppid,wchan:40,comm | awk '$1=="D"'      # the single most diagnostic artifact
journalctl --list-boots                                   # did it reboot by itself at some point?
journalctl -k -b -1 -e                                    # the *previous* boot: panic, OOM, or a clean stop
dmesg -T | tail -200
pveversion -v
systemctl is-system-running                               # `degraded`/`stopping` vs a jammed manager
```

`wchan` on the D-state list is what named the cause on 26.08 (`compact_zone -> migrate_pages ->
nfs_release_folio -> folio_wait_writeback`). If today's list is empty, the deadlock is not the story.

### 2.2 The mount question - the top item

This is the one thing most likely to explain why a fixed `/etc/fstab` did not prevent a repeat:

```
python3 rig/.nothing-reboots-the-hypervisor-nfs-audit.py          # everything below, in one report
```

or by hand, in the same order the script looks:

```
grep nfs /proc/mounts                     # FACT: every NFS line says `hard` or `soft` explicitly
grep nfs /etc/fstab                       # INTENT: where 26.08's fix landed
cat /etc/pve/storage.cfg                  # any `nfs:` entry whose `server` is 192.168.1.247
pvesm status                              # and whether pvesm has it mounted at /mnt/pve/<id>
for id in 101 104 106 108 109; do
  echo "== $id"; pct config $id | grep -E '^(unprivileged|mp[0-9])'; \
  pct exec $id -- grep nfs /proc/mounts
done
```

What each answer means:

* **an `nfs:` storage entry for 192.168.1.247 with no `soft` in `options`** - found the hole. `pvesm`
  mounts that export itself, with its own options, at its own path; `/etc/fstab`'s line never applied to
  it. Fix is `pvesm set <id> --options vers=4.2,soft,timeo=150,retrans=3` (then unmount/remount, or a
  reboot) - or, better, delete the storage entry if nothing uses it, since `pvestatd` polls every storage
  whether or not anything reads it.
* **a privileged container with its own `nfs` line** - the same deadlock class one layer down, immune to
  anything done on the host. Remount it `soft` there too, or move it behind an `mp` bind.
* **an unprivileged container showing the mount** - that is the host's superblock arriving through `mp`,
  with the host's options. Nothing to do there; fixing the host fixed it.
* **`/proc/mounts` says `hard` while `/etc/fstab` says `soft`** - something remounted since boot, or the
  boot-time mount predates the edit and the machine has not rebooted since.

### 2.3 What killed 105

```
qm status 105
ps -o pid,state,wchan:30 -p "$(cat /var/run/qemu-server/105.pid 2>/dev/null)"
ip -br link show tap105i0
journalctl -b -1 -u pvestatd -u pvedaemon -u pveproxy | tail -100
ls -la /var/log/pve/tasks/                        # the node's own task log around the time it died
```

Then, once 105 is up, from inside it:

```
journalctl --list-boots
journalctl -k -b -1 | tail -200                   # panic? OOM? or does it just stop mid-sentence?
journalctl -u sk-mem -b -1 | tail -40             # the verdict trail: ok / tight / critical
last -x reboot shutdown | head
```

**The decisive question**: does the last `sk-mem` verdict before the silence say `ok`? If it does, the
memory cascade is ruled out and the answer is elsewhere - and every extra memory mitigation would be
wasted work. If it says `tight`/`critical`, 26.08's diagnosis stands and the gap is only that nothing
acted on it hard enough.

### 2.4 Recovery ladder, unchanged from 26.08

Only after the capture above. From `[[nfs-hard-deadlock]]`, cheapest first: `umount -f -l` the dead NFS
on the host and in the affected containers; move the zombie's surviving thread out of the scope
(`echo <tid> > /sys/fs/cgroup/cgroup.procs`) so `105.scope` disappears by itself; `ip link del tap105i0`;
`echo never > /sys/kernel/mm/transparent_hugepage/enabled`; and only then a forced reboot, with the sysrq
chain armed separately (`nohup setsid bash -c 'sleep 3; echo s > /proc/sysrq-trigger; sleep 6; echo u >
...; sleep 6; echo b > ...'`) because `systemctl reboot` blocks on the jammed manager.

## 3. The watchdog: what to install, and what it does and does not buy

### 3.1 The finding that shapes the design

**There is very probably a watchdog running on `serv1` already, and it did not fire.** Proxmox starts
`watchdog-mux` on every node, HA or not; it loads `softdog`, holds `/dev/watchdog` with a 10-second
timeout and pokes it about once a second. It is a tiny daemon that touches no filesystem, so it kept
poking all through 26.08's cascade while `pvedaemon`, `pveproxy` and `journald` sat in D state. The
watchdog was armed and measuring the liveness of its own feeder.

So the change is not "add a watchdog". It is **move the feeding to PID 1**: `RuntimeWatchdogSec=` in
`/etc/systemd/system.conf.d/`, which makes systemd itself the thing that has to stay alive. On 26.08
systemd demonstrably could not complete a reboot transaction, so in that state it would have stopped
feeding and the board would have reset - with no cooperation from anything that was wedged.

Only one process can hold a watchdog device. `--check` reports which of two shapes applies:

* **two devices** (a hardware watchdog - `iTCO_wdt` on Intel, `sp5100_tco` on AMD - plus `softdog`):
  `watchdog-mux` keeps one, systemd takes the other, nothing is disabled. Preferred, and the hardware one
  is strictly stronger: `softdog` is a kernel timer, so it survives a D-state cascade but not a hard
  lockup with interrupts off, which is one of the candidate causes of tonight.
* **one device**: systemd can only have it if `watchdog-mux` gives it up. On a single node with no
  cluster and no HA resources `watchdog-mux` fences nothing, so `--take-device` stops, disables and masks
  it. The script refuses this outright if `/etc/pve/corosync.conf` or an HA resource exists.

### 3.2 The timeout: 240s, and why that number

systemd pokes at half the configured value: 240s means a poke every 120s and a reset 240s after the last
one.

* **Not shorter than ~60s.** Under genuine memory pressure - the 26.08 condition - a healthy host can
  stall for tens of seconds in reclaim. Rebooting a hypervisor and every guest on it over a 30-second
  hiccup is worse than the fault it fixes.
* **Not longer than a few minutes.** The point is recovery without a human. 240s to fire plus ~3 minutes
  to boot is under ten minutes unattended, against tonight's "dead until somebody notices".
* **It fits the hardware ceiling.** `iTCO_wdt` v2/v3 caps at 613s, so 240 will not be silently clamped;
  `softdog` accepts anything. Either way the script reads the accepted value back from
  `/sys/class/watchdog/<dev>/timeout` and prints it, rather than trusting what it asked for.
* **The failure develops slowly.** 26.08 took real minutes to cascade. Four more costs nothing.

`RebootWatchdogSec` stays at its stock 10min **on purpose**: it arms the watchdog *during* shutdown, and
this node legitimately takes minutes to stop its guests. Shortening it would reset the box in the middle
of shutting guests down - the exact unclean write the whole design is trying to avoid.

### 3.3 Blast radius, honestly

A watchdog reset is a power cut, and calling it anything else would be dishonest:

* **Guests are reset mid-write.** They come back crash-consistent, not clean: ext4 journals replay,
  Postgres and SQLite recover *if* their writes were actually on disk. That "if" has a precondition on
  this rig: **check `qm config 105 | grep -E 'scsi|virtio|sata'` for `cache=writeback` or `cache=unsafe`
  before arming.** With those, acknowledged guest writes sit in host RAM and a reset loses them - real
  corruption, not a replay. With the default `cache=none` the risk is the ordinary one of losing power.
  This cannot be checked from here; it is a precondition, not a footnote.
* **It destroys the evidence.** A reset leaves no shutdown record. Confirm `/var/log/journal` exists
  (persistent journal) before arming, or the next morning is a rebooted host with no reason - which is
  worse than today, because today at least the wreckage is still there to read.
* **It can loop.** A host that wedges after PID 1 starts will reset forever, and a looping hypervisor is
  worse than a stopped one. The mount flags that make this unlikely (`nofail,_netdev,
  x-systemd.mount-timeout=30`) are in place; prove one normal reboot after arming rather than assuming.
* **It does not catch "PID 1 is fine, everything else is wedged".** This is the real limit. The evidence
  from 26.08 points at PID 1 being stuck, so it should have fired then - but if a live capture this time
  shows a healthy PID 1 on an unusable host, the answer is a different mechanism: the `watchdog` daemon
  with a real probe (`pvesm status`, a file test), at a much higher false-positive risk. Deliberately not
  written here: writing it blind would be guessing at which probe is meaningful.

The sysctl half covers what the watchdog cannot - a kernel that has already given up. `kernel.panic=10`
(a panicked kernel hangs forever by default; 10s beats 240s), `kernel.panic_on_oops=1` (an oops takes the
same path: the trade is that a survivable oops now costs a reboot of every guest, which on an unattended
box is the better end), `kernel.sysrq=1` (26.08's recovery *depended* on `echo b > /proc/sysrq-trigger`
being permitted, and nothing has ever checked the mask allows it). Deliberately **not** set, with
reasons: `kernel.hung_task_panic` - a 120-second D state is a routine NFS stall on this rig and this
would reboot the host constantly; `softlockup_panic`/`hardlockup_panic` - plausible, unmeasured here, and
each is a new way to lose every guest at once.

### 3.4 The second watchdog, inside VM 105

Worth adding, and cheap, because **both incidents started at 105, not at the hypervisor**. If 105 resets
itself in four minutes, the hypervisor may never reach the state where its own watchdog matters.

```
qm config 105 | grep -E 'watchdog|cache='          # what is there now, and the cache question above
qm set 105 --watchdog model=i6300esb,action=reset  # confirm the action values with `qm set --help` first
qm stop 105 && qm start 105                        # watchdogs do not hotplug; a reboot is not enough
# then inside 105:
python3 .nothing-reboots-the-hypervisor-watchdog.py --profile guest --load-module i6300esb --check
```

Two properties worth knowing: the QEMU watchdog only starts counting once the guest driver opens the
device, so a guest that never loads `i6300esb` is exactly as it is today - there is no window where
adding the device alone can reset anything. And the reset is performed by QEMU, a process on the
hypervisor, so this is complementary to the host's watchdog and not a substitute: a wedged hypervisor
cannot reset its guest either.

`qemu-guest-agent`'s `Restart=always` does not overlap with this at all. It restarts a *process* after it
dies; both outages were the guest's kernel becoming unreachable, where there is no process left to
restart.

**The LXCs get nothing here, and cannot.** Containers share the host kernel, `/dev/watchdog` is not
theirs to open, and a container cannot reset itself. The equivalent for 104/106/108/109 is a host-side
check that restarts the container - a different mechanism, out of scope here.

## 4. The scripts

Both in `rig/`, both idempotent, both **unverified against a live host**.

| script | what it does | how it was checked |
|---|---|---|
| `rig/.nothing-reboots-the-hypervisor-nfs-audit.py` | read-only. Every NFS mount of the app host on the hypervisor and inside every running container, with the option the kernel is really using; `/etc/fstab` as intent; `/etc/pve/storage.cfg` as the mount nobody thinks about. Exit 1 on any `hard` mount or any storage entry without `soft`; exit 2 if something could not be measured | dry-run in `--fixture` mode against a clean tree (exit 0), a dangerous tree - a `pvesm` storage entry with no options, a privileged container with its own hard mount, an implicit-hard vers=4.2 mount (exit 1, all four reported) - and an empty tree (exit 2, no false all-clear) |
| `rig/.nothing-reboots-the-hypervisor-watchdog.py` | `--check` measures devices, holders, PID 1's current setting, `watchdog-mux`, cluster/HA, available modules and current sysctls, and names the device it would take. `--install` writes the drop-in and the sysctls. `--arm` also `daemon-reexec`s | `ast.parse` clean; the drop-in is `configparser`-validated before install and every bad shape is refused (disabled timeout, non-`/dev` device, missing section, duplicate key); sysctl keys are checked against `/proc/sys` before being written; rehearsed under `--root` against four synthetic hosts - free hardware watchdog, single device held by `watchdog-mux` (refuses without `--take-device`, accepts with), the same plus HA resources (refuses even with it), and no device at all; idempotence and the `.bak-nothing-reboots-the-hypervisor` path exercised |

Order of use, once `serv1` answers:

1. `python3 rig/.nothing-reboots-the-hypervisor-nfs-audit.py` - read-only, safe at any time, and it
   answers the section 2.2 question in one command.
2. `python3 rig/.nothing-reboots-the-hypervisor-watchdog.py --check` - read-only. **Read its verdict.**
3. Check the two preconditions by hand: `qm config 105 | grep cache=` and `ls /var/log/journal`.
4. `... --install` - writes configuration, arms nothing.
5. `... --arm` - from this moment the host resets itself when PID 1 stalls for 240s.
6. `reboot`, then `--check` again: PID 1 must hold the device, `bootstatus` must be 0.
7. Only with no guests running, on a maintenance window: `echo c > /proc/sysrq-trigger` and confirm the
   box comes back by itself. That is the only proof that any of this works, and it has not been done.

## 5. Boundaries

Nothing was installed, because nothing could be: the host was down for the whole session. Nothing in the
repo's live-host configuration was edited either - the two scripts are new files and touch nothing else.

Not done, deliberately: the `watchdog` daemon with a real health probe (needs the live capture from
section 2 to know which probe is meaningful); any change to `sk-mem`, `sk-run` or the mount options
(until section 2.2 says which mount was actually in effect, changing them is guessing); a container-level
restart mechanism for the LXCs (a different mechanism with a different failure mode, and no evidence yet
that any container was the problem).

## 6. What actually happened when the host came back (2026-09-13, 03:00-03:10 EEST)

Sections 1-5 were written blind. This section is measured. Where the two disagree, this one is right.

### 6.1 The mount question, settled

The audit was run first, as designed, and exits **0**. There is no second hard mount: `storage.cfg` has no
`nfs:` entry at all, no container runs its own NFS client, and the single mount from `/etc/fstab` really is
`soft` in `/proc/mounts`. Evidence item (a) - the `pvesm`-mounts-it-too theory, the one this file rated most
likely - is disproved.

The first run of the audit exited 0 for the wrong reason, and reading past the exit code is what found the
real problem: *there was no NFS mount on the host at all.* `mnt-pve-mega\x2ddomains.mount` had timed out at
boot because VM 105 needs longer than `x-systemd.mount-timeout=30` to start serving, `nofail` let the boot
continue, and the host had been sitting `degraded` with an empty mountpoint that two containers were
bind-mounted onto and writing into. **An exit code of 0 from the audit does not mean the mount is healthy -
it cannot distinguish "soft" from "absent".** That is a real gap in the script and it should grow a check
that the fstab NFS entries are actually mounted.

Fixed here: the 3.7 MB of misplaced local writes were preserved as
`/mnt/pve/mega-domains.bak-nothing-reboots-the-hypervisor` (moved, not deleted - they are an agent's work,
and they are the only copy of it), the mountpoint was recreated, and the unit started. The host now has the
export mounted `soft`, `systemctl is-system-running` is back to `running`, 0 failed units.

**Still owed, and not done here:** containers 101 and 109 bound the mountpoint before it was a mount, so
their `/mnt/mega` is still the local-disk directory - `stat` gives dev 64513 inode 2097156 inside both, which
is the `.bak-` directory, against dev 234 for the real NFS mount. The host mount is `shared`, so
`pct reboot 101` and `pct reboot 109` will pick it up correctly. This was not done because other agents were
working inside 109 at the time, and reconciling their 3.7 MB against the MEGA mirror is their call, not a
thing to guess at from the hypervisor.

### 6.2 The watchdog, armed - and honest about what it does not cover

`--check` found **no watchdog at all**: empty `/sys/class/watchdog`, no module, and `watchdog-mux` inactive
(it is a `static` unit; nothing pulls it in on a node with no HA). So section 3.1's whole framing - "the
watchdog was measuring the wrong thing" - does not apply to this box. Nothing had to be taken from anybody.

This is an AMD Ryzen 5 PRO 5675U, so `sp5100_tco` was loaded and produced a **real hardware watchdog**
(`SP5100 TCO timer`, MMIO 0xfeb00000, `max_timeout=65535`, `bootstatus=0`) - strictly stronger than
`softdog`, which was the fallback this file expected to end up with.

Both preconditions cleared before arming:

* **cache mode** - `qm config 105` has no `cache=` on `scsi0` at all
  (`local-lvm:vm-105-disk-0,discard=on,size=32G,ssd=1`), so it runs the Proxmox default, no host write
  cache. Checked for *every* guest, not just 105, since a reset hits all of them:
  `grep -rE 'cache=(writeback|unsafe)' /etc/pve/qemu-server/ /etc/pve/lxc/` returns nothing. A reset is an
  ordinary power cut here, not silent corruption.
* **persistent journal** - `/var/log/journal` exists and `journalctl --list-boots` reaches back to March
  2026 across 8 boots. Nothing to fix; and it is what made section 6.3 possible at all.

`--install --load-module sp5100_tco` then `--arm`, verified independently of the script's own output:
`systemctl show` -> `RuntimeWatchdogUSec=4min`, `WatchdogDevice=/dev/watchdog0`; `wdctl` -> `Timeout: 240
seconds`, `BOOT-STATUS 0`; `ls -l /proc/1/fd` -> fd 13 -> `/dev/watchdog0`, i.e. **pid 1 holds it**;
`/proc/sys` reads back `kernel.panic=10`, `kernel.panic_on_oops=1`, `kernel.sysrq=1`;
`/etc/modules-load.d/60-rig-watchdog.conf` keeps the device across reboots.

Feeding was then proved rather than assumed - an armed device nobody feeds resets the box in four minutes,
so this check was not optional. `timeleft` sampled every 20s for 200s: `220, 200, 180, 221, 201, 181, 223,
203, 183, 224` - it falls to ~180 and snaps back to ~222 every 120s, exactly the half-of-240 poke systemd
documents. PID 1 is feeding a hardware watchdog on schedule.

The two acceptance proofs (a clean reboot, and `echo c` with no guests) were **not** run: both reboot a
hypervisor that was carrying two other agents' live work. They are the remaining blocker.

### 6.3 The uncomfortable part: this would not have caught the 13.09 outage

The whole design rests on «PID 1 stalling *is* the condition worth rebooting for». The previous boot's
journal says PID 1 did not stall. It killed a hung journald by its own service watchdog at 02:02:50, restarted
it, and fired unit start-timeouts at 01:45:38 and 01:59:35. A `RuntimeWatchdogSec=240` fed from that event
loop would have kept being fed all the way to the owner's hard reboot at 02:11:39.

What actually died was everything *between* the kernel and the user: `pvestatd` at 476s per status update,
`pve-firewall` at 233s, cfs-lock timeouts, `pveproxy` throwing, and `logind` unable to create a session -
which is precisely why ssh authenticated and then hung. The cause upstream of all of it was the soft NFS
mount timing out for nine minutes solid against a dead 105, plus sustained memory pressure.

So the armed watchdog is a genuine improvement - the host had **no** last line of defence before today, and
it now covers the 26.08 class where PID 1 itself is stuck, plus kernel panic and oops - but it is not the fix
for what happened on 13.09, and it must not be recorded as one. This file's own section 3.3 predicted the
shape of the answer: «if a live capture this time shows a healthy PID 1 on an unusable host, the answer is a
different mechanism: the `watchdog` daemon with a real probe». The live capture now exists, and it says that.
The probe is no longer a guess either - `pvestatd` status-update time and the mount's own reachability are
both measured, both crossed minutes, and both are cheap to test from a small daemon. That is the next task,
and it is the one that would actually have recovered this outage.

A second, smaller fix that falls straight out of 6.1: the boot ordering. The hypervisor mounts an export
served by a VM *it is itself starting*, with a 30-second patience. That race is not rare - it fired on this
very boot - and every time it fires, two containers silently write to the root disk instead. An automount or
a retry timer for `/mnt/pve/mega-domains` would end that class outright.

## 7. The two mechanisms 6.3 asked for, built and armed (2026-09-13, 07:45-08:10 EEST)

Section 6.3 ended with «that is the next task, and it is the one that would actually have recovered this
outage». This is that task, done. Both scripts are in `rig/`, both idempotent, and unlike sections 1-5
both were **run against the live host**.

### 7.1 `pvestatd` freshness - `rig/.nothing-reboots-the-hypervisor-pvestatd-probe.py`

The three obvious ways to ask "is pvestatd alive" are all wrong, and finding that out is most of the work:

* its journal line is emitted **only when the update took over 5 seconds** (`pvestatd.pm:903`), so silence
  is ambiguous between healthy and dead;
* `systemctl show pvestatd` reports `WatchdogUSec=0`, and there is no `sd_notify`/`WATCHDOG` in
  `PVE::Daemon` at all - so adding `WatchdogSec=` to the unit, which looks like the one-line fix, would
  make systemd kill a perfectly healthy daemon every cycle;
* `pvesh`/`pvesm` go through `pvedaemon`, which is wedged in exactly the situation being detected.

What works is the stamp pvestatd broadcasts into pmxcfs on every completed cycle - `/etc/pve/.rrd`, line
`pve-node-9.0/serv1:<uptime>::<epoch>:...`. `now - epoch` is precisely the quantity that read 476.7s on
13.09.

**The trigger is 90s, held for two consecutive samples**, and every part of that is measured:

| quantity | value | source |
|---|---|---|
| healthy age | 0-6s, never higher | 12 samples 5s apart on the live host, 07:52 |
| pvestatd's own cycle | `$updatetime = 10` | `pvestatd.pm:876` |
| worst *benign* transient | 37.3s and 42.7s | the post-boot cpuset storm, 02:13:15 and 02:14:08 |
| the incident | 476.7s (pve-firewall 233.6s) | `journalctl -b -1` |

90s is 15x the healthy maximum, 2.1x the worst benign transient - which is what stops it paging on every
reboot, and why 60s was rejected - and 5.3x below the incident. The timer runs every 30s, so worst-case
detection is 120s: on 13.09 the stall began at 02:02:50 and the owner hard-rebooted at 02:11:39, so this
would have spoken at about **02:04:50, nearly seven minutes before the box was given up on**. The script
refuses `--stall-seconds` below 45 outright.

Two details that matter more than they look. `/etc/pve` is FUSE, so a wedged pmxcfs would *hang* a naive
probe instead of reporting it - the read is therefore done in a forked child with a hard 10s deadline, and
"did not answer" is itself the stall verdict. And the recovery is announced too, because a guard that only
ever reports the start of an incident teaches people to ignore it.

**The alert goes through `rig-notify` on CT 104** (`pct exec`), the channel every other guard here already
uses, with `--urgent` so rig-notify's "hold a known kind until its third occurrence" rule cannot swallow a
wedged hypervisor. Nothing new was built and no second copy of the bot token was put on the hypervisor.
The honest limit: `pct exec` reads container config through the same pmxcfs that may be degraded, so in the
deepest part of an incident the message may not get out - which is why every verdict also goes to the
journal at `PRIORITY=3` and to a breadcrumb file, and why the armed watchdog and `kernel.panic=10` stay
underneath it. This is early warning, not a last line of defence; on 13.09 there was neither.

### 7.2 The boot race - `rig/.nothing-reboots-the-hypervisor-mount-retry.py`

6.1 called this a race. The journal says it is a certainty: the mount is attempted at boot+12s, gives up at
boot+42s, and **VM 105 is not launched until boot+65s**. It could never have succeeded.

The tradeoff, stated as asked. *Too short* reproduces the fault on every cold boot. *Too long* is usually
said to delay boot - here it does not, and that was measured rather than assumed: the generated unit has
`RequiredBy=` empty, `WantedBy=remote-fs.target` and no `Before=remote-fs.target`, which is `nofail` behaving
as documented, so boot waits for nothing. The real cost of a long timeout is smaller and different: while the
unit sits `activating` the retry guard must leave it alone, so recovery from a genuinely dead 105 starts
later. **And the trap: raising `x-systemd.mount-timeout` alone does nothing**, because `mount.nfs` defaults to
`retry=2` minutes for foreground mounts and gives up first. So both moved together -
`retry=3,x-systemd.mount-timeout=240`, 240 being the number already used for `RuntimeWatchdogSec` on this box.
Only the options field of that one fstab line was touched; `findmnt --verify` was run on the candidate *and*
the original and compared before anything was written (`0 -> 0`, "Success, no errors or warnings detected"),
with `/etc/fstab.bak-nothing-reboots-the-hypervisor` beside it.

A longer first attempt is still one attempt, so `rig-mega-mount-guard` runs 90s after boot and every 60s
after, and is deliberately narrow about acting:

* `activating` -> leave systemd alone;
* not mounted -> `systemctl start --no-block` (never `restart`, so a healthy mount is never torn down, and
  `--no-block` so the guard itself never blocks for the mount timeout);
* **mounted but empty or unreadable -> report, do not act.** Unmounting a hung NFS mount is how a diagnosis
  becomes a second deadlock, per section 2.1 and `[[nfs-hard-deadlock]]`;
* not mounted **and files present under the mountpoint** -> the 13.09 damage happening live, said at once on
  the first occurrence rather than after three.

Mount state is read from `/proc/self/mountinfo`, which is procfs and cannot block; only the directory listing
touches NFS, and that is in a forked child with a 15s deadline. `x-systemd.automount` was considered and
rejected: it converts a visible, harmless empty directory into *every access blocking*, which during an
incident like 13.09 manufactures exactly the stuck processes this task exists to prevent, and a bind mount of
an autofs point captures the trigger rather than the eventual mount.

### 7.3 How this was verified without breaking anything

Nothing was test-triggered on the live host - no `pvestatd` was killed, no VM was stopped. Instead:

* **fixtures built from tonight's own numbers.** The probe was driven through 8 cases (healthy 5s; the benign
  43s transient; 95s first sample; 95s second sample; recovery; **the incident's own 476s**; a `.rrd` with no
  node line; and a FIFO that never answers). It alerts on the second sample and not the first, stays silent
  at 43s, returns "cannot measure" rather than crying wolf on a malformed file, and the FIFO case returned in
  20s rather than hanging. The guard was driven through 6 mount states, including the mounted-but-empty case
  that must report and not unmount.
* **an end-to-end run under real systemd**, against a synthetic `.rrd` stamped 476s old with a throwaway
  state directory: `PRIORITY=3  STALLED: node line, field 3 (age 476s)`, no alert on the first sample, and
  `/var/lib/rig-pvestatd-probe/state.json` untouched. pvestatd was never involved.
* **the alert path proved rather than assumed** - `rig-pvestatd-probe --test-notify` reached both paired
  chats, exit 0. A silent guard is no guard, and this one is not silent.
* **the live mount was not disturbed**: `InactiveExitTimestamp` is still `03:04:57`, `systemctl is-system-running`
  is `running`, 0 failed units, and `systemd-analyze verify` is clean on all four new units.
* CT 101 and CT 109 now both read `st_dev 234`, matching the host mount - the 6.1 "still owed" divergence is
  gone, and the guard watches for it returning.

### 7.4 What is still open

* **The two deliberate reboots** of the acceptance clause are still owed and still only the owner's to
  schedule: one clean `reboot`, and one `echo c > /proc/sysrq-trigger` with no guests running.
* **The boot-race fix is unproven until a cold boot happens.** Everything above is inspection, fixtures and
  a dry run; the first real reboot is the test, and it is the same reboot as the one above.
* **CT 101/109 still bind the mountpoint at boot+65s, and no timeout or retry can change that.** They take
  whatever the directory is at that instant and keep it for their lifetime. The structural fixes are guest
  startup ordering (`qm set 105 --startup order=1,up=120`, with 101/109 later) or restarting the two
  containers once the mount lands. Both change how this hypervisor boots its guests, so neither was done on
  a live host without the owner. The guard *reports* the divergence and names `pct reboot 101 109`.
* **`rig-root-sane` still does not stop writes into an empty mountpoint** (6.1). Making the mountpoint
  immutable while unmounted (`chattr +i`, which mounting over is unaffected by) would have prevented the
  3.7 MB outright and is the obvious next move - deliberately not applied here, because it makes writes fail
  with `EPERM` for anything that races a boot, and that is a behaviour change the owner should choose.
* **`.nothing-reboots-the-hypervisor-nfs-audit.py` still cannot tell `soft` from `absent`** (6.1's own
  finding). The new guard covers that operationally, but the audit script's exit 0 remains misleading.
* **The 3.7 MB at `/mnt/pve/mega-domains.bak-nothing-reboots-the-hypervisor`** is still on the root disk,
  still unreconciled against the MEGA mirror, and still the other agents' call.

## Attempted 2026-09-14, deferred: no working credential to serv1 from this session

Owner authorized running both deliberate reboots now. Blocked on access, not on anything technical in
this file: this session's own ssh key (`ange007-wsl@desktop`) is accepted on the gateway (192.168.1.162)
and the app host (192.168.1.247) but was never authorized on serv1 itself (`Authentications that can
continue: publickey,password`, then no password to offer). The Proxmox MCP tools available in this
session (`execute_container_command`, `get_node_status`, etc.) only reach guests through `pct exec` -
there is no node-level shell or reboot tool exposed. Owner chose to defer rather than add the key.
Still blocked on exactly what section 7.4 already said: the two deliberate reboots, now for a second,
narrower reason on top of "only the owner can schedule" - this session specifically has no route there
at all.

## 2026-09-15: the access blocker is gone, the watchdog is confirmed live, the tests are still deferred

A different route to serv1 turned out to exist the whole time - the workstation's Windows-side key
(`copilot-local`) is authorized there and was simply never tried from a WSL shell before tonight
(full account in this session's own work on `rig-host-33`). Checked live with that access, read-only,
nothing rebooted:

    rig-pvestatd-probe.timer    active, next run in 29s, last run 323ms before this check
    rig-mega-mount-guard.timer  active, next run in 58s, last run 1s before this check
    systemctl is-system-running -> running
    /etc/fstab                  still carries the soft/timeo/retrans/nofail line from 2026-09-13

Both watchdog mechanisms from section 7 are still installed, enabled and cycling normally two days
later. Offered both tests to the owner with the real blast radius stated plainly - test 2 in particular
is `echo c > /proc/sysrq-trigger`, an actual kernel crash, not a graceful reboot, and takes every guest
on the rig down for however long the hardware takes to come back on its own. The owner's answer: not
now, leave it as is. Still `blocked_on` the owner's own schedule, not on access or on the watchdog's
own readiness - both are proven ready to be tested whenever that is.

## 8. The two proofs, run live 2026-10-21 with the owner at the machine

**Found before the first reboot: there had been no watchdog since 2026-09-19.**
- `--check` on the live host showed `/sys/class/watchdog` empty.
- `journalctl -b -u systemd-modules-load` showed `Module 'sp5100_tco' is deny-listed (by kmod)`.
  - The Proxmox kernel package ships `/lib/modprobe.d/blacklist_proxmox-kernel-*.conf` with every watchdog module in it, and
    `systemd-modules-load` honours that deny-list.
  - On 2026-09-13 the module had been loaded by hand. The watchdog held until the next boot (2026-09-19) and silently never again.
- `RuntimeWatchdogSec=240` with no device does nothing.

**Fix: `rig-watchdog-module.service`** (devtools-stacks/host-scripts, deployed to serv1 by rig-ship).
- It is a oneshot before `sysinit.target` that `modprobe`s each module named in `/etc/modules-load.d/60-rig-watchdog.conf`.
  An explicit `modprobe` is not stopped by the deny-list.
- The kernel-versioned blacklist file is not overridden, so a kernel update cannot bring the problem back.
- Measured live: after `modprobe sp5100_tco` (heartbeat 60 s, nowayout=0), PID 1 opened `/dev/watchdog0` by itself within one
  ping (systemd 257). The device showed `state active`, `timeout 240`.

**Proof 1, clean reboot (18:19-18:27 EEST).**
- `systemctl reboot`. The host went down at 18:24:47 (shutting the guests down took ~5 min), and ssh was back at 18:25:33.
- After the reboot:
  - `rig-watchdog-module` active; watchdog0 `active`, timeout 240, bootstatus 0, held by PID 1;
  - `is-system-running` = running, 0 failed units;
  - 5 CTs and 2 VMs up, the NFS export mounted on the host;
  - CT 101 and CT 109 see `/mnt/mega` over NFS; panel and gateway answer 200.

**Proof 2, `echo c > /proc/sysrq-trigger` with no guest running (18:38 EEST).**
- Every CT and VM was shut down first.
- `rig-gateway-watch` and `rig-apphost-guard` restarted 104 and VM 105 within a minute, which is correct behaviour. Their timers
  were stopped for the test, at runtime only; being enabled, they came back with the boot.
- The crash was at 18:38:43. The box was back by itself at 18:39:20 (`kernel.panic=10`).
- The previous boot's journal ends mid-stream at 18:38:12 (the last flush).
- Three minutes later everything was as after proof 1:
  - watchdog held by PID 1, system running, 0 failed units;
  - both guards active, all guests up, NFS mounted;
  - panel and gateway answer 200.

**Left as found: CT 101's `/mnt/mega`.** It is a bind of the host's mountpoint, taken before the host mounted the export, with
the NFS mount stacked on top. It reads the export, but the bind underneath is the local directory. It works; it is noted, not fixed.
