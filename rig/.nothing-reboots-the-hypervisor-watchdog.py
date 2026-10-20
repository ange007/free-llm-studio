#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Make PID 1 feed the watchdog, so a wedged host resets itself with no userspace help.

WRITTEN BLIND, 2026-09-13. `serv1` (192.168.1.152) was unreachable for the whole session that produced
this file - `timeout 15 ssh -o ConnectTimeout=8 root@192.168.1.152 "echo ok"` ->
`Connection timed out during banner exchange`. Nothing here has been run against the real hypervisor.
What *has* been done: the file is `ast.parse`-clean, the drop-in it writes is validated with
`configparser` before it is installed, every sysctl key is checked against `/proc/sys` before it is
written, and the whole install has been dry-run against a synthetic `--root` tree with four different
watchdog situations. **Run `--check` first on the real host and read it before `--arm`.** `--arm` is the
only mode that changes the machine's behaviour, and after it the machine will reboot itself if PID 1
stops answering for the timeout.

WHY, in one paragraph
---------------------
26.08.2026's fixes were all *mitigations that need userspace to still work*: a soft NFS mount, a memory
collector on a timer, a heavy-run lock, a restart policy on the guest agent. On 13.09.2026 the same host
went dead again and none of them produced a recovery. A watchdog is different in kind: the kernel resets
the board unless something keeps writing to `/dev/watchdog`, and it needs nothing from the wedged system
to do it. That is the owner's second ask - «або принаймні щоб сервер перезавантажувався» - literally.

THE PART THAT IS NOT OBVIOUS
----------------------------
A stock Proxmox node **already runs a watchdog**, and it is why "add a watchdog" is the wrong sentence.
`watchdog-mux` is installed and running on every PVE install whether or not HA is used; it loads
`softdog`, opens the device, sets a 10-second timeout and pokes it about once a second. So the hardware
watchdog on this host is very probably already armed - and it fired nothing, because `watchdog-mux` is a
tiny daemon that touches no filesystem and keeps poking happily while `pvedaemon`, `pveproxy` and
`journald` sit in D state. **The watchdog was measuring the wrong thing: the liveness of its own feeder.**

So this does not add a watchdog. It moves the feeding to PID 1 (`RuntimeWatchdogSec=` in
`/etc/systemd/system.conf.d/`), because PID 1 stalling *is* the condition worth rebooting for: on 26.08
`systemctl reboot` itself hung on systemd, which is direct evidence that in that state PID 1 could not
complete its own work and would not have fed a watchdog either.

Only one process can hold `/dev/watchdogN`. So there are exactly two safe shapes, and `--check` says
which one applies here:

* **two devices** - a real hardware watchdog (`iTCO_wdt` on Intel, `sp5100_tco` on AMD) plus `softdog`.
  `watchdog-mux` keeps the one it has, systemd takes the other. Nothing is disabled. Preferred.
* **one device** - systemd cannot have it without `watchdog-mux` giving it up. With no cluster and no HA
  resources (`pvecm`/`/etc/pve/ha/`), `watchdog-mux` protects nothing here, and `--take-device` stops,
  disables and masks it. Refused outright if a cluster or an HA resource exists, because there it is the
  fencing mechanism and taking it would be a genuine fault.

THE TIMEOUT, AND WHY 240s
-------------------------
systemd pokes at half the configured value, so 240s means a poke every 120s and a reset 240s after the
last one.

* Not shorter than ~60s: under real memory pressure - the 26.08 condition - a healthy host can stall for
  tens of seconds in reclaim. Rebooting a hypervisor and every guest on it over a 30-second hiccup is
  worse than the fault being fixed.
* Not longer than a few minutes: the whole point is recovery without a human. 240s to fire plus ~3 min to
  boot is under ten minutes unattended, against "dead until somebody notices" - which tonight was hours.
* 240s also sits under the `iTCO_wdt` v2/v3 ceiling (613s), so the driver will not silently clamp it.
  `softdog` accepts anything. Either way the script prints the timeout the driver *accepted*, read back
  from `/sys/class/watchdog/<dev>/timeout`, rather than the one we asked for.
* The failure this is for took minutes to develop on 26.08, so nothing is lost by waiting four.

`RebootWatchdogSec` is written at its default (10min) deliberately and not shortened: it arms the
watchdog *during* a shutdown, and a PVE host legitimately takes minutes to stop its guests. A short value
here would reset the box in the middle of shutting guests down - the exact unclean write this is supposed
to avoid.

BLAST RADIUS - the honest part
------------------------------
A watchdog reset is a power cut. It is not a clean reboot and never will be:

* Guests are reset mid-write. They are crash-consistent, not clean: ext4 journals replay, Postgres and
  SQLite recover *if* their writes were honoured. **That "if" is a live question on this rig**: a guest
  disk configured `cache=writeback` or `cache=unsafe` has acknowledged writes sitting in host RAM, and a
  reset loses them - that is real corruption, not a journal replay. `--check` cannot see `qm config`
  from here; the task file makes checking the cache mode of 105's disks a precondition of arming.
* It destroys the evidence. A reset leaves no shutdown record, so unless the journal is persistent the
  next morning has a rebooted host and no reason. Hence the sysctl part below and the
  `journalctl --list-boots` step in the runbook.
* It can loop. If the machine wedges *after* PID 1 starts and before anything useful runs, it resets
  again, forever, and a looping hypervisor is worse than a stopped one. The mount options that made this
  possible (`nofail,_netdev,x-systemd.mount-timeout=30`) are already in place; the runbook says to prove
  a normal boot after arming, not to assume it.
* It does nothing for the case where PID 1 is fine and everything else is wedged. That is the limitation
  to be honest about: this catches "PID 1 cannot run", which is what the evidence of 26.08 points at, and
  nothing else. If a live capture shows PID 1 healthy while the host is unusable, the answer is a
  different one - the `watchdog` daemon with a real probe (`pvesm status`), at the price of a much
  higher false-positive risk. Not written here, because writing it blind would be guessing.

The sysctl drop-in (skip it with `--no-sysctl`) covers the failure the watchdog cannot: a kernel that has
already given up. `kernel.panic=10` turns a panic from "hangs forever" into "reboots in 10s" - a panicked
kernel does not feed a watchdog either, but 10s beats 240s. `kernel.panic_on_oops=1` makes an oops take
the same path (tradeoff: an oops that might have been survivable now costs a reboot of every guest; on an
unattended box that is the better end of the trade). `kernel.sysrq=1` because 26.08's recovery *depended*
on `echo b > /proc/sysrq-trigger` working, and nothing has ever checked that the mask allows it.

Deliberately NOT set, with reasons: `kernel.hung_task_panic` - a 120-second D state is a routine NFS
stall on this rig and would reboot the host constantly; `kernel.softlockup_panic`/`hardlockup_panic` -
plausible but unmeasured here, and each one is a new way to lose every guest at once.

THE GUEST (`--profile guest`)
-----------------------------
Same script, run inside VM 105. It needs a watchdog device in the VM first, which is a hypervisor-side
change and a VM stop/start (`qm set 105 --watchdog model=i6300esb,action=reset`; watchdogs do not
hotplug) - the task file carries the procedure. Then `--load-module i6300esb --arm` inside the guest.
`qemu-guest-agent`'s `Restart=always` does not overlap with this at all: it restarts a *process* after it
dies, and both outages were the guest kernel becoming unreachable, where there is no process to restart.
Worth having because both incidents started at 105 and not at the hypervisor: if 105 resets itself in 4
minutes, the hypervisor may never reach the state where its own watchdog matters. It is not a substitute
for the hypervisor's - QEMU performs that reset, and QEMU is a process on the host that may itself be
wedged.

An LXC gets nothing here and cannot: containers share the host kernel, `/dev/watchdog` is not theirs to
open, and a container cannot reset itself. The equivalent for 104/106/108/109 is a host-side check that
restarts the container, which is a different mechanism and not this one.
"""
import argparse
import ast
import configparser
import io
import json
import os
import pathlib
import subprocess
import sys

SLUG = "nothing-reboots-the-hypervisor"
SCRIPT = "rig/.nothing-reboots-the-hypervisor-watchdog.py"
DROPIN = "/etc/systemd/system.conf.d/60-rig-watchdog.conf"
SYSCTL = "/etc/sysctl.d/60-rig-panic-reboot.conf"
MODULES = "/etc/modules-load.d/60-rig-watchdog.conf"

SYSCTL_VALUES = [
    ("kernel.panic", "10", "a panicked kernel reboots in 10s instead of hanging forever"),
    ("kernel.panic_on_oops", "1", "an oops takes the same path as a panic"),
    ("kernel.sysrq", "1", "26.08's manual recovery needed `echo b > /proc/sysrq-trigger` to be allowed"),
]


# ----------------------------------------------------------------- measuring

class Host(object):
    """The machine, or a synthetic tree standing in for one.

    `--root` exists so the whole install can be rehearsed somewhere that is not a hypervisor. Under a
    root, nothing is executed: every command is reported as "would run".
    """

    def __init__(self, root=None):
        self.root = pathlib.Path(root).resolve() if root else None
        self.planned = []

    def path(self, absolute):
        if self.root is None:
            return pathlib.Path(absolute)
        return self.root / absolute.lstrip("/")

    def read(self, absolute, default=None):
        try:
            return self.path(absolute).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return default

    def exists(self, absolute):
        return self.path(absolute).exists()

    def glob(self, absolute_dir, pattern):
        base = self.path(absolute_dir)
        if not base.is_dir():
            return []
        return sorted(base.glob(pattern))

    def run(self, cmd, timeout=60):
        """Returns (ok, output). Under --root nothing runs; the command is recorded instead."""
        if self.root is not None:
            self.planned.append(" ".join(cmd))
            return False, "(--root: not run)"
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        except (OSError, subprocess.SubprocessError) as exc:
            return False, str(exc)[:200]
        return done.returncode == 0, ((done.stdout or "") + (done.stderr or "")).strip()


def watchdog_devices(host):
    """Every `/sys/class/watchdog/watchdogN` with the facts that decide which one systemd may have."""
    devices = []
    for entry in host.glob("/sys/class/watchdog", "watchdog*"):
        name = entry.name

        def attr(field):
            try:
                return (entry / field).read_text(encoding="utf-8").strip()
            except OSError:
                return ""

        devices.append({
            "name": name,
            "dev": "/dev/" + name,
            "identity": attr("identity") or "?",
            "state": attr("state") or "?",            # active = somebody has it open
            "timeout": attr("timeout"),
            "pretimeout": attr("pretimeout"),
            "bootstatus": attr("bootstatus"),         # 32 = "the last reset was mine"
            "nowayout": attr("nowayout"),
            "software": "software" in (attr("identity") or "").lower(),
        })
    return devices


def device_holders(host):
    """Which process has each watchdog device open, by walking `/proc/*/fd`.

    No `lsof`, no `fuser`: neither is guaranteed to be installed on a hypervisor and both would be one
    more thing to fail. Under `--root` a `fixture-holders.json` is read instead - a test seam, and it
    exists only so the refusal paths can be rehearsed.
    """
    if host.root is not None:
        raw = host.read("/fixture-holders.json")
        return json.loads(raw) if raw else {}
    holders = {}
    for proc in pathlib.Path("/proc").glob("[0-9]*"):
        try:
            comm = (proc / "comm").read_text(encoding="utf-8").strip()
        except OSError:
            continue
        try:
            fds = list((proc / "fd").iterdir())
        except OSError:
            continue
        for fd in fds:
            try:
                target = os.readlink(str(fd))
            except OSError:
                continue
            if target.startswith("/dev/watchdog"):
                holders.setdefault(target, []).append({"pid": proc.name, "comm": comm})
    return holders


def systemd_state(host):
    """What PID 1 currently does about a watchdog, asked of PID 1 rather than of a config file."""
    state = {"runtime_usec": None, "device": None, "asked": False}
    ok, out = host.run(["systemctl", "show", "-p", "RuntimeWatchdogUSec", "-p", "WatchdogDevice"])
    if not ok:
        return state
    state["asked"] = True
    for line in out.splitlines():
        if line.startswith("RuntimeWatchdogUSec="):
            state["runtime_usec"] = line.split("=", 1)[1].strip()
        elif line.startswith("WatchdogDevice="):
            state["device"] = line.split("=", 1)[1].strip()
    return state


def pve_context(host):
    """Is this a Proxmox node, is watchdog-mux running, and is anything relying on it?"""
    ctx = {"is_pve": host.exists("/etc/pve"), "mux_active": None, "cluster": False, "ha_resources": 0}
    if not ctx["is_pve"]:
        return ctx
    ok, out = host.run(["systemctl", "is-active", "watchdog-mux"])
    ctx["mux_active"] = (out.strip() == "active") if (ok or out) else None
    ctx["cluster"] = host.exists("/etc/pve/corosync.conf")
    resources = host.read("/etc/pve/ha/resources.cfg", "") or ""
    ctx["ha_resources"] = len([ln for ln in resources.splitlines()
                               if ln.strip() and not ln.strip().startswith("#")])
    return ctx


def hardware_candidates(host):
    """Which hardware watchdog driver this box would probably use, without loading anything.

    `modprobe --dry-run` resolves the module and does not insert it, so this is safe to run on a live
    hypervisor. Intel chipsets use `iTCO_wdt`, AMD ones `sp5100_tco`; `softdog` is the fallback that
    always exists and is weaker - it is a kernel timer, so it survives a D-state cascade (which is the
    case that matters here) but not a hard lockup with interrupts off.
    """
    found = []
    for module in ("iTCO_wdt", "sp5100_tco", "softdog"):
        ok, _ = host.run(["modprobe", "--dry-run", module])
        found.append({"module": module, "resolvable": ok})
    return found


# ----------------------------------------------------------------- deciding

def choose_device(devices, holders, ctx, take_device):
    """Which device systemd may take, or why none. Returns (device_or_None, reason, needs_mux_stop)."""
    if not devices:
        return None, ("no watchdog device exists at all - load one first: `--load-module softdog` "
                      "(or iTCO_wdt/sp5100_tco if --check resolved one)"), False

    def held_by_other(device):
        # `/dev/watchdog` is the alias of watchdog0, so a holder of the alias holds that device and only
        # that one. Counting it against every device would make a free watchdog1 look busy.
        who = list(holders.get(device["dev"], []))
        if device["name"] == "watchdog0":
            who += holders.get("/dev/watchdog", [])
        return [h for h in who if h.get("pid") != "1"]

    free_hardware = [d for d in devices if not d["software"] and not held_by_other(d)]
    if free_hardware:
        return free_hardware[0], "a hardware watchdog nobody is holding - the strongest option here", False
    free_any = [d for d in devices if not held_by_other(d)]
    if free_any:
        return free_any[0], "the only free device; software watchdog, weaker but real", False

    # Everything is held. On PVE that is almost certainly watchdog-mux.
    mux_devices = [d for d in devices
                   if any(h.get("comm", "").startswith("watchdog-mux") for h in held_by_other(d))]
    target = mux_devices[0] if mux_devices else devices[0]
    who = ", ".join("%s(%s)" % (h.get("comm"), h.get("pid")) for h in held_by_other(target))
    if not take_device:
        return None, ("every watchdog device is already held (%s on %s). Pass --take-device to stop, "
                      "disable and mask watchdog-mux and hand the device to PID 1 - read what --check "
                      "says about cluster/HA first" % (who, target["dev"])), False
    if ctx.get("cluster") or ctx.get("ha_resources"):
        return None, ("refusing --take-device: this node has %s, so watchdog-mux is the fencing "
                      "mechanism and taking its device would break HA, not fix anything"
                      % ("a cluster (corosync.conf)" if ctx.get("cluster")
                         else "%d HA resource(s)" % ctx["ha_resources"])), False
    return target, ("taking %s from %s - no cluster, no HA resources, so it fences nothing here"
                    % (target["dev"], who or "its current holder")), True


def dropin_text(device, timeout):
    return """# Installed by %s - see that file for the reasoning.
#
# PID 1 feeds the watchdog. If systemd itself cannot run for %ds - the D-state cascade of 26.08.2026,
# where `systemctl reboot` hung on systemd - the kernel resets the board with no userspace involved.
# systemd pokes at half this value. RebootWatchdogSec is the stock 10min on purpose: it arms the
# watchdog during shutdown, and stopping this node's guests legitimately takes minutes.
[Manager]
RuntimeWatchdogSec=%d
RebootWatchdogSec=10min
WatchdogDevice=%s
""" % (SCRIPT, timeout, timeout, device)


def sysctl_text(pairs):
    lines = ["# Installed by %s - the failures a watchdog cannot catch." % SCRIPT,
             "# A panicked kernel stops feeding the watchdog too, but 10s beats waiting for the timeout;",
             "# and 26.08's manual recovery depended on sysrq being permitted at all.", ""]
    for key, value, why in pairs:
        lines.append("# %s" % why)
        lines.append("%s = %s" % (key, value))
    return "\n".join(lines) + "\n"


# ----------------------------------------------------------------- validating and writing

def validate_dropin(text):
    """The ini equivalent of `ast.parse`: refuse to install something systemd would read as garbage."""
    parser = configparser.RawConfigParser(strict=True)
    parser.read_string(text)
    if not parser.has_section("Manager"):
        raise ValueError("the drop-in has no [Manager] section")
    value = parser.get("Manager", "RuntimeWatchdogSec", fallback="")
    if value.strip() in ("", "0", "off"):
        raise ValueError("RuntimeWatchdogSec=%r would disable the watchdog, which is the opposite" % value)
    if not parser.get("Manager", "WatchdogDevice", fallback="").startswith("/dev/"):
        raise ValueError("WatchdogDevice must be a /dev path")
    return True


def validate_sysctl(host, pairs):
    """Only write keys this kernel actually has. A typo'd key makes systemd-sysctl noisy and does nothing."""
    kept, dropped = [], []
    for key, value, why in pairs:
        proc_path = "/proc/sys/" + key.replace(".", "/")
        if host.root is not None or host.exists(proc_path):
            kept.append((key, value, why))
        else:
            dropped.append(key)
    return kept, dropped


def install_file(host, absolute, text, report):
    """Idempotent write: same content is a no-op, otherwise `.bak-<slug>` then fsync + os.replace."""
    target = host.path(absolute)
    current = host.read(absolute)
    if current == text:
        report.append("  = %s already holds exactly this" % absolute)
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    if current is not None:
        backup = str(target) + ".bak-" + SLUG
        io.open(backup, "w", encoding="utf-8", newline="\n").write(current)
        report.append("  + kept the previous %s as %s" % (absolute, os.path.basename(backup)))
    tmp = str(target) + ".tmp-" + SLUG
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, str(target))
    report.append("  + wrote %s" % absolute)
    return True


# ----------------------------------------------------------------- reporting

def render_check(host, devices, holders, sd, ctx, modules, chosen, reason):
    if host.root is not None:
        print("--root rehearsal against %s: no command is run, so everything that needs one to answer"
              % host.root)
        print("reads as False / not resolvable. Only the files in the tree are real.")
        print("")
    print("watchdog devices:")
    if not devices:
        print("    (none - /sys/class/watchdog is empty; no module is loaded)")
    for device in devices:
        who = holders.get(device["dev"], []) + (holders.get("/dev/watchdog", [])
                                                if device["name"] == "watchdog0" else [])
        held = ", ".join("%s(pid %s)" % (h.get("comm"), h.get("pid")) for h in who) or "nobody"
        print("    %-12s %-22s state=%-8s timeout=%-5s bootstatus=%s" % (
            device["dev"], device["identity"][:22], device["state"],
            device["timeout"] or "?", device["bootstatus"] or "?"))
        print("                 held by: %s%s" % (held, "   <- SOFTWARE" if device["software"] else ""))
        if device["bootstatus"] not in ("", "0", "?"):
            print("                 bootstatus is not 0: this device reports it caused the last reset")

    print("")
    print("systemd (PID 1):")
    if not sd["asked"]:
        print("    could not ask systemctl - not a systemd host, or not root")
    else:
        usec = sd["runtime_usec"]
        armed = usec not in (None, "", "0", "infinity", "off")
        print("    RuntimeWatchdogUSec=%s  WatchdogDevice=%s  ->  %s" % (
            usec, sd["device"] or "(default)", "ARMED" if armed else "not feeding any watchdog"))

    print("")
    print("proxmox:")
    if not ctx["is_pve"]:
        print("    not a PVE node (no /etc/pve)")
    else:
        print("    watchdog-mux active: %s" % ctx["mux_active"])
        print("    cluster: %s    HA resources: %d" % (ctx["cluster"], ctx["ha_resources"]))
        if ctx["mux_active"] and not ctx["cluster"] and not ctx["ha_resources"]:
            print("    -> watchdog-mux is holding and feeding a watchdog that fences nothing on this")
            print("       node. That is the watchdog which did not reboot this host: its feeder never")
            print("       stops, because it does no work that can block.")

    print("")
    print("modules (modprobe --dry-run, nothing loaded):")
    for module in modules:
        print("    %-12s %s" % (module["module"], "available" if module["resolvable"] else "not resolvable"))

    print("")
    print("sysctl now:")
    for key, want, _why in SYSCTL_VALUES:
        have = (host.read("/proc/sys/" + key.replace(".", "/"), "") or "").strip() or "?"
        print("    %-22s = %-6s (this would set %s)" % (key, have, want))

    print("")
    if chosen:
        print("verdict: systemd would take %s - %s" % (chosen["dev"], reason))
    else:
        print("verdict: nothing to arm - %s" % reason)


# ----------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", default=True,
                      help="measure and report only (default)")
    mode.add_argument("--install", action="store_true",
                      help="write the configuration but do not activate it")
    mode.add_argument("--arm", action="store_true",
                      help="write it and daemon-reexec: from here the host resets itself when PID 1 stalls")
    ap.add_argument("--timeout", type=int, default=240, help="RuntimeWatchdogSec, seconds (default 240)")
    ap.add_argument("--device", help="use this device instead of the one chosen automatically")
    ap.add_argument("--take-device", action="store_true",
                    help="on PVE with no cluster and no HA: stop, disable and mask watchdog-mux")
    ap.add_argument("--load-module", help="modprobe this watchdog module and make it load at boot")
    ap.add_argument("--no-sysctl", action="store_true", help="skip the panic/sysrq drop-in")
    ap.add_argument("--profile", choices=("hypervisor", "guest"), default="hypervisor",
                    help="guest = inside VM 105, where there is no watchdog-mux to consider")
    ap.add_argument("--root", help="rehearse against a synthetic tree; runs no commands, changes nothing real")
    args = ap.parse_args()

    host = Host(args.root)
    if args.load_module:
        ok, out = host.run(["modprobe", args.load_module])
        print("modprobe %s: %s" % (args.load_module, "ok" if ok else out))
        module_report = []
        install_file(host, MODULES, "# %s: keep the watchdog device across reboots\n%s\n"
                     % (SLUG, args.load_module), module_report)
        for line in module_report:
            print(line)

    devices = watchdog_devices(host)
    holders = device_holders(host)
    sd = systemd_state(host)
    ctx = pve_context(host) if args.profile == "hypervisor" else {
        "is_pve": False, "mux_active": None, "cluster": False, "ha_resources": 0}
    modules = hardware_candidates(host)

    if args.device:
        chosen = next((d for d in devices if d["dev"] == args.device), None)
        reason = "named on the command line"
        needs_mux_stop = False
        if chosen is None:
            print("no such watchdog device: %s" % args.device)
            return 2
    else:
        chosen, reason, needs_mux_stop = choose_device(devices, holders, ctx, args.take_device)

    if not (args.install or args.arm):
        render_check(host, devices, holders, sd, ctx, modules, chosen, reason)
        if host.planned:
            print("")
            print("--root: these would have run on a real host: %s" % "; ".join(sorted(set(host.planned))))
        return 0 if chosen else 1

    if chosen is None:
        print("refusing to install: %s" % reason)
        return 1

    dropin = dropin_text(chosen["dev"], args.timeout)
    validate_dropin(dropin)
    kept, dropped = ([], []) if args.no_sysctl else validate_sysctl(host, SYSCTL_VALUES)
    report = []
    install_file(host, DROPIN, dropin, report)
    if kept:
        install_file(host, SYSCTL, sysctl_text(kept), report)
    print("chosen device: %s (%s)" % (chosen["dev"], reason))
    for line in report:
        print(line)
    for key in dropped:
        print("  - skipped sysctl %s: this kernel has no such key" % key)

    if needs_mux_stop:
        for cmd in (["systemctl", "stop", "watchdog-mux"],
                    ["systemctl", "disable", "watchdog-mux"],
                    ["systemctl", "mask", "watchdog-mux"]):
            ok, out = host.run(cmd)
            print("  %s %s: %s" % ("+" if ok else "!", " ".join(cmd[1:]), "ok" if ok else out[:120]))

    ok, out = host.run(["systemd-analyze", "cat-config", "systemd/system.conf"])
    if ok and ("RuntimeWatchdogSec=%d" % args.timeout) not in out:
        print("!! systemd-analyze does not show our RuntimeWatchdogSec - something later overrides the")
        print("   drop-in. NOT arming; look at the tail of `systemd-analyze cat-config systemd/system.conf`.")
        return 1

    if not args.arm:
        print("")
        print("installed, NOT armed. `systemctl daemon-reexec` (or this script with --arm) activates it.")
        if host.planned:
            print("--root: would have run: %s" % "; ".join(sorted(set(host.planned))))
        return 0

    if not args.no_sysctl and kept:
        host.run(["sysctl", "--system"])
    ok, out = host.run(["systemctl", "daemon-reexec"])
    print("  %s daemon-reexec: %s" % ("+" if ok else "!", "ok" if ok else out[:200]))

    after = systemd_state(host)
    print("  PID 1 now reports RuntimeWatchdogUSec=%s on %s"
          % (after.get("runtime_usec"), after.get("device") or "(default)"))
    accepted = watchdog_devices(host)
    for device in accepted:
        if device["dev"] == chosen["dev"]:
            print("  the driver accepted timeout=%s (asked for %d) and state=%s"
                  % (device["timeout"], args.timeout, device["state"]))
    now_holding = device_holders(host).get(chosen["dev"], [])
    print("  %s is now held by: %s" % (chosen["dev"], ", ".join(
        "%s(pid %s)" % (h.get("comm"), h.get("pid")) for h in now_holding) or "nobody - CHECK THIS"))
    if host.planned:
        print("--root: would have run: %s" % "; ".join(sorted(set(host.planned))))
        print("--root rehearsal finished. Nothing was armed and no real machine was touched.")
        return 0
    print("")
    print("armed. From now on this host resets itself if PID 1 stops answering for %ds." % args.timeout)
    print("Prove one normal reboot before walking away: `reboot`, then `--check` again and confirm")
    print("bootstatus is 0 and PID 1 holds the device.")
    return 0


if __name__ == "__main__":
    # The file validates itself the way every patch script in this rig does.
    ast.parse(pathlib.Path(__file__).read_text(encoding="utf-8"))
    sys.exit(main())
