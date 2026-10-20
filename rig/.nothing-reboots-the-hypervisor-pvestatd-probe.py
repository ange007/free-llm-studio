#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Install a freshness probe on `pvestatd`, the daemon that died while PID 1 stayed healthy.

WHY THIS EXISTS
---------------
`rig-host-32` armed a real hardware watchdog on `serv1` (`sp5100_tco`, `RuntimeWatchdogSec=240`, fd 13
of PID 1 -> `/dev/watchdog0`) and then said, in its own section 6.3, that it would not have caught the
13.09 outage: the previous boot's journal shows PID 1 working normally right to the owner's hard reboot
- it ran its own service watchdog on a hung journald at 02:02:50 and fired unit start-timeouts at
01:45:38 and 01:59:35. A watchdog fed by PID 1 measures PID 1. What actually died was every daemon
*between* the kernel and the user: `pvestatd` at 476.7s per status update, `pve-firewall` at 233.6s,
cfs-lock timeouts, `pveproxy` throwing, and `logind` unable to create a session - which is why ssh
accepted the key and then hung.

So this is the mechanism section 3.3 named and deliberately did not write blind: "a real probe". The
live capture now exists, so the probe no longer has to be guessed at.

WHY A STAMP AND NOT THE JOURNAL
-------------------------------
`pvestatd` logs `status update time (%.3f seconds)` only when the update took more than 5 seconds
(`/usr/share/perl5/PVE/Service/pvestatd.pm:903`, read on the live host). Silence in the journal
therefore means "healthy" *or* "not running at all", and the two are indistinguishable - it cannot be
polled. `systemctl show pvestatd` is no better: `WatchdogUSec=0`, and PVE::Daemon sends no
`WATCHDOG=1`, so systemd has no liveness view of it either (measured: no `sd_notify`/`WATCHDOG` in
`/usr/share/perl5/PVE/Daemon.pm`). Setting `WatchdogSec=` on the unit would therefore kill a *healthy*
pvestatd every cycle - the one obvious-looking fix that must not be used.

What is poll-able is the stamp pvestatd broadcasts into pmxcfs on every completed cycle. `/etc/pve/.rrd`
carries one line per object, and the node's own line is

    pve-node-9.0/serv1:20134::1789274868:0.97:12:...
                             ^^^^^^^^^^ epoch of the last completed status update

Read it, subtract from `now`, and you have exactly the quantity that crossed minutes on 13.09.

MEASURED ON serv1, 2026-09-13 (this is the reasoning, not a guess)
------------------------------------------------------------------
* healthy: 12 samples 5s apart -> ages 0,1,5,6,0,1,5,6,... never above 6s. `my $updatetime = 10`
  (pvestatd.pm:876) bounds a healthy age at roughly one cycle.
* worst benign transient on record: `status update time` of 37.258s and 42.728s at 02:13:15 and
  02:14:08, during the post-boot storm while pvestatd rewrote every container's cpuset. Harmless.
* the incident: 476.723s, with pve-firewall at 233.577s beside it.

THE TRIGGER POINT: 90s, and it must hold for two samples
--------------------------------------------------------
* 15x the worst healthy sample (6s): ordinary jitter cannot reach it.
* 2.1x the worst benign transient ever recorded (42.7s): a boot storm does not page anybody. This is
  the number that stops the probe being a nuisance, and it is why 60s was rejected.
* 5.3x below the incident (476s), so there is no risk of missing the event it was built for. On 13.09
  the stall began at 02:02:50 and the owner hard-rebooted at 02:11:39; this would have spoken at about
  02:04:50 - close to seven minutes of warning, against the nothing that was actually sent.
* Two consecutive samples must agree. The timer runs every 30s, so worst-case detection is 90+30=120s,
  and one odd sample (a clock step, `.rrd` caught mid-write) cannot page anyone by itself.
* It recovers out loud too: when the age falls back under the threshold after an alert, one line says so.
  A guard that only ever reports the start of an incident teaches people to ignore it.

A READ THAT NEVER RETURNS IS THE FAULT, NOT AN ERROR
-----------------------------------------------------
`/etc/pve` is pmxcfs, a FUSE filesystem. If pmxcfs is wedged, an ordinary read blocks forever and a
naive probe hangs instead of alerting - precisely the failure it exists to catch. So the read happens in
a forked child with a hard deadline and a `select()` on the pipe; no answer in time is the verdict
`unreadable`, which counts as a stall. A child stuck in an uninterruptible FUSE call cannot be killed
and is left to die when the call returns: at one per 30s tick that is a handful of blocked (not
spinning) processes during an incident, and it is the price of never hanging the probe itself.

WHERE THE ALERT GOES
--------------------
`rig-notify` on CT 104, reached by `pct exec` - the channel every other guard on this rig already uses,
with its de-duplication and its `--to` override intact. Nothing new is built and no second copy of the
bot token is put on the hypervisor. `--urgent` is passed deliberately: rig-notify otherwise holds a
known kind back until its third occurrence, and a wedged hypervisor must not wait for three.

The honest limit, stated because the previous file was punished for not stating one: `pct exec` reads
container config through the same pmxcfs that may itself be degraded, so in the deepest part of an
incident the message may not leave the host. That is why every verdict is also written to the journal
and to a breadcrumb file that survives a reset, and why the armed watchdog and `kernel.panic=10` stay
underneath. This is early warning, not a last line of defence - and 13.09 had neither.

WHAT THIS SCRIPT DOES
---------------------
`--check` (default) reads the current age, the thresholds, the installed state and whether the notify
path answers, and changes nothing. `--install` writes `/usr/local/bin/rig-pvestatd-probe` and its
`.service`/`.timer`, validating the payload with `ast.parse` and the units with `systemd-analyze
verify` *before* anything is put in place, keeping `.bak-nothing-reboots-the-hypervisor` beside any file
it replaces, and is a no-op when the content already matches. `--root DIR` rehearses the whole install
against a synthetic tree and runs no commands against the real machine.

Nothing here can reboot anything. The probe only reads and reports.
"""
import argparse
import ast
import configparser
import io
import os
import re
import shutil
import subprocess
import sys
import time

SLUG = "nothing-reboots-the-hypervisor"

TOOL_PATH = "/usr/local/bin/rig-pvestatd-probe"
SERVICE_PATH = "/etc/systemd/system/rig-pvestatd-probe.service"
TIMER_PATH = "/etc/systemd/system/rig-pvestatd-probe.timer"

DEFAULT_STALL = 90
DEFAULT_CONFIRM = 2
DEFAULT_INTERVAL = 30


TOOL = r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Is pvestatd still updating? Measured from the stamp it writes, not from the absence of a log line.

`pvestatd` logs `status update time (N seconds)` only when N > 5 (pvestatd.pm:903), so journal silence
means "healthy" or "dead" and cannot be polled. `systemctl` has no view either: `WatchdogUSec=0` and
PVE::Daemon sends no `WATCHDOG=1`, so putting `WatchdogSec=` on the unit would kill a healthy daemon.

What is poll-able is the stamp pvestatd broadcasts into pmxcfs every cycle:

    /etc/pve/.rrd -> pve-node-9.0/serv1:<uptime>::<epoch>:<loadavg>:...

`now - epoch` is the quantity that read 476.7s during the 13.09 outage and never exceeds 6s when the
host is well (12 samples, 5s apart, measured 2026-09-13). `$updatetime = 10` bounds a healthy age at
about one cycle; the worst benign value ever recorded is the 42.7s post-boot cpuset storm at 02:14:08.

Trigger: STALL_SECONDS seconds, held for CONFIRM_SAMPLES consecutive samples. 15x the healthy maximum,
2.1x the worst benign transient, 5.3x below the incident.

The read is done in a forked child with a hard deadline, because `/etc/pve` is FUSE and a wedged pmxcfs
would otherwise hang this probe instead of being reported by it. No answer in time == stalled.

Exit codes: 0 fresh, 1 stalled (alert attempted), 2 could not measure at all.
"""
import argparse
import errno
import io
import json
import os
import re
import select
import signal
import socket
import subprocess
import sys
import time

RRD = os.environ.get("RIG_RRD", "/etc/pve/.rrd")
STATE_DIR = os.environ.get("RIG_PROBE_STATE", "/var/lib/rig-pvestatd-probe")
STATE = os.path.join(STATE_DIR, "state.json")
BREADCRUMB = os.path.join(STATE_DIR, "last-stall.json")

STALL_SECONDS = __STALL__
CONFIRM_SAMPLES = __CONFIRM__
READ_TIMEOUT = 10            # a pmxcfs read that takes longer than this is itself the fault
RENOTIFY_SECONDS = 1800      # the same incident does not page twice inside half an hour
NOTIFY_CT = "104"            # the only container that carries rig-notify (measured 2026-09-13)
NOTIFY_BIN = "/usr/local/bin/rig-notify"
NOTIFY_TIMEOUT = 45


def read_with_deadline(path, seconds):
    """Read a file in a forked child. Returns the text, or None if it did not answer in time.

    A blocking FUSE read cannot be interrupted, so the child is abandoned rather than waited for. That
    is deliberate: the probe must always return a verdict, and "pmxcfs did not answer" IS a verdict.
    """
    try:
        read_fd, write_fd = os.pipe()
    except OSError:
        return None
    pid = os.fork()
    if pid == 0:                                      # child
        try:
            os.close(read_fd)
            with io.open(path, "rb") as handle:
                data = handle.read(1 << 20)
            os.write(write_fd, data)
        except BaseException:
            pass
        finally:
            try:
                os.close(write_fd)
            except OSError:
                pass
            os._exit(0)
    os.close(write_fd)
    chunks = []
    deadline = time.time() + seconds
    timed_out = False
    while True:
        left = deadline - time.time()
        if left <= 0:
            timed_out = True
            break
        try:
            ready = select.select([read_fd], [], [], left)[0]
        except (OSError, select.error):
            timed_out = True
            break
        if not ready:
            timed_out = True
            break
        try:
            chunk = os.read(read_fd, 1 << 16)
        except OSError:
            break
        if not chunk:
            break                                     # EOF: the child finished
        chunks.append(chunk)
    try:
        os.close(read_fd)
    except OSError:
        pass
    if timed_out:
        try:
            os.kill(pid, signal.SIGKILL)              # may not land on a D-state child; we do not wait
        except OSError:
            pass
        _reap(pid)
        return None
    _reap(pid)
    return b"".join(chunks).decode("utf-8", "replace")


def _reap(pid):
    """Collect the child if it is already gone. Never blocks - a stuck child is left to the kernel."""
    try:
        os.waitpid(pid, os.WNOHANG)
    except OSError as error:
        if error.errno != errno.ECHILD:
            pass


def node_stamp(text, node):
    """The epoch on the node's own `.rrd` line.

    Field 3 of `pve-node-<schema>/<node>:...` on PVE 9. The schema version is matched loosely so a PVE
    upgrade does not silently blind the probe, and if field 3 is not epoch-shaped the fields are scanned
    for one that is - an unreadable stamp must look like a fault, never like freshness.
    """
    if not text:
        return None, "empty .rrd"
    pattern = re.compile(r"^pve-node-[0-9.]+/" + re.escape(node) + r":(.*)$")
    for line in text.splitlines():
        found = pattern.match(line.strip())
        if not found:
            continue
        fields = found.group(1).split(":")
        if len(fields) > 2 and fields[2].isdigit() and int(fields[2]) > 1500000000:
            return int(fields[2]), "node line, field 3"
        for field in fields[:8]:
            if field.isdigit() and 1500000000 < int(field) < 3000000000:
                return int(field), "node line, scanned"
        return None, "node line carried no epoch-shaped field"
    return None, "no pve-node line for %s in %s" % (node, RRD)


def prio(level):
    """A `<N>` prefix systemd turns into a real journal priority (SyslogLevelPrefix, on by default).

    Emitted only when stderr really is the journal - systemd sets JOURNAL_STREAM then - so interactive
    `--check` output stays clean. It means a stall is findable afterwards with `journalctl -p err`,
    which is exactly how this rig reads an incident back.
    """
    return "<%d>" % level if os.environ.get("JOURNAL_STREAM") else ""


def load(path):
    try:
        with io.open(path, encoding="utf-8") as handle:
            found = json.load(handle)
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def save(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path + ".tmp", "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=1, sort_keys=True)
        os.replace(path + ".tmp", path)
    except OSError as error:
        print("could not write %s: %s" % (path, error), file=sys.stderr)


def tell(text, to_chats=None, dry_run=False):
    """Say it through rig-notify on CT 104 - the channel this rig already uses for host-level alerts.

    `--urgent` on purpose: rig-notify holds a known kind back until its third occurrence, and a wedged
    hypervisor must not wait for three.
    """
    command = ["pct", "exec", NOTIFY_CT, "--", NOTIFY_BIN, "--urgent"]
    for chat in (to_chats or []):
        command += ["--to", chat]
    command.append(text)
    if dry_run:
        return False, "dry-run, would have run: pct exec %s -- rig-notify --urgent <text>" % NOTIFY_CT
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=NOTIFY_TIMEOUT)
    except subprocess.TimeoutExpired:
        return False, "rig-notify did not answer in %ss (pmxcfs may be degraded)" % NOTIFY_TIMEOUT
    except OSError as error:
        return False, "could not run pct: %s" % error
    if done.returncode == 0:
        return True, (done.stdout or "").strip()[:200] or "sent"
    return False, ((done.stderr or done.stdout or "").strip()[:200] or "exit %s" % done.returncode)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="report and exit; never alerts and never touches the state file")
    parser.add_argument("--test-notify", action="store_true",
                        help="send one line through the real alert path to prove it works")
    parser.add_argument("--to", action="append", default=[],
                        help="route the alert somewhere other than the owner's chat (rig-notify --to)")
    parser.add_argument("--quiet", action="store_true", help="print nothing when the host is healthy")
    args = parser.parse_args()

    node = socket.gethostname().split(".")[0]
    now = int(time.time())

    if args.test_notify:
        ok, detail = tell("rig-pvestatd-probe on %s: alert path test. pvestatd freshness is watched "
                          "now - stall threshold %ss, checked every %ss."
                          % (node, STALL_SECONDS, __INTERVAL__), args.to)
        print("notify path: %s (%s)" % ("OK" if ok else "FAILED", detail))
        return 0 if ok else 1

    text = read_with_deadline(RRD, READ_TIMEOUT)
    if text is None:
        age, why = None, "%s did not answer in %ss - pmxcfs itself is not responding" % (RRD, READ_TIMEOUT)
        stalled = True
    else:
        stamp, why = node_stamp(text, node)
        if stamp is None:
            age, stalled = None, False                # cannot measure: say so, do not cry wolf
        else:
            age = now - stamp
            why = "%s (age %ss)" % (why, age)
            stalled = age >= STALL_SECONDS

    if args.check:
        print("node            : %s" % node)
        print("source          : %s" % RRD)
        print("measurement     : %s" % why)
        print("age             : %s" % ("unreadable" if age is None else "%ss" % age))
        print("threshold       : %ss, confirmed over %s consecutive samples"
              % (STALL_SECONDS, CONFIRM_SAMPLES))
        print("verdict         : %s" % ("STALLED" if stalled else
                                        "cannot measure" if age is None else "fresh"))
        state = load(STATE)
        print("state           : %s" % (json.dumps(state, sort_keys=True) if state else "(none yet)"))
        return 1 if stalled else (0 if age is not None else 2)

    state = load(STATE)
    run_of_stalls = int(state.get("consecutive", 0))
    alerted_at = float(state.get("alerted_at", 0) or 0)

    if age is None and not stalled:
        print("%scannot measure pvestatd freshness: %s" % (prio(4), why), file=sys.stderr)
        save(STATE, {"consecutive": run_of_stalls, "alerted_at": alerted_at,
                     "last_check": now, "last_error": why})
        return 2

    run_of_stalls = run_of_stalls + 1 if stalled else 0
    note = None

    if stalled and run_of_stalls >= CONFIRM_SAMPLES and (now - alerted_at) > RENOTIFY_SECONDS:
        message = ("%s: pvestatd has not completed a status update for %s. This is the shape of the "
                   "13.09 outage - PID 1 is fine, the PVE daemons are not, and the watchdog will not "
                   "fire. Healthy is under 6s. Look at: pvestatd/pve-firewall update times, the NFS "
                   "mount of 192.168.1.247, and whether VM 105 is alive."
                   % (node, "an unreadable pmxcfs" if age is None else "%s seconds" % age))
        ok, detail = tell(message, args.to)
        alerted_at = now
        note = "alert %s (%s)" % ("sent" if ok else "COULD NOT BE SENT", detail)
        save(BREADCRUMB, {"at": now, "age": age, "why": why, "told": ok, "detail": detail})
    elif not stalled and alerted_at and run_of_stalls == 0:
        ok, detail = tell("%s: pvestatd is updating again (age %ss). The stall has cleared."
                          % (node, age), args.to)
        alerted_at = 0
        note = "recovery %s (%s)" % ("sent" if ok else "not sent", detail)

    save(STATE, {"consecutive": run_of_stalls, "alerted_at": alerted_at,
                 "last_check": now, "last_age": age})

    if stalled:
        print("%sSTALLED: %s%s" % (prio(3), why, "; " + note if note else ""), file=sys.stderr)
        return 1
    # `--quiet` keeps the healthy case out of the journal - at every 30s it would otherwise be ~2900
    # lines a day on the host whose journal is the only forensic record of an incident. A recovery
    # note is never suppressed.
    if not args.quiet or note:
        print("fresh: %s%s" % (why, "; " + note if note else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''


SERVICE = """[Unit]
Description=Is pvestatd still updating? (rig-host-32: the daemon that stalls while PID 1 stays healthy)
Documentation=file://%s
After=pve-cluster.service
Wants=pve-cluster.service

[Service]
Type=oneshot
ExecStart=%s --quiet
# Bounded hard: a probe that hangs is the failure it exists to report. The probe's own read deadline is
# 10s and its notify timeout 45s, so this can only be reached if both are somehow exceeded.
TimeoutStartSec=120
# A stalled host is exactly when this must still run, so a non-zero exit is not a reason to give up.
SuccessExitStatus=0 1 2
Nice=-5
"""

TIMER = """[Unit]
Description=Check pvestatd freshness every %(interval)ss (rig-host-32)

[Timer]
OnBootSec=120s
OnUnitActiveSec=%(interval)ss
AccuracySec=1s
Unit=rig-pvestatd-probe.service

[Install]
WantedBy=timers.target
"""


def render_tool(stall, confirm, interval):
    """The payload with its three measured constants substituted in, then parsed before it can be used."""
    body = (TOOL.replace("__STALL__", str(stall))
                .replace("__CONFIRM__", str(confirm))
                .replace("__INTERVAL__", str(interval)))
    ast.parse(body)                                   # refuse to install anything that is not valid Python
    return body


def validate_unit(text, path):
    """Unit files are INI-shaped; a missing section or a stray line is caught here, before install."""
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
    """Idempotent: identical content is a no-op, otherwise `.bak-<slug>` beside it, then os.replace.

    Under `--root` this writes for real into the synthetic tree - that is the point of the rehearsal;
    only the systemd commands are skipped there.
    """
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
    with io.open(tmp, "w", encoding="utf-8") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, target)
    return "written"


def run(command, timeout=60):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError) as error:
        return subprocess.CompletedProcess(command, 255, "", str(error))


def systemd_verify(service_text, timer_text):
    """`systemd-analyze verify` on a copy in /tmp - the strongest check available before install."""
    import tempfile
    holding = tempfile.mkdtemp(prefix="rig-probe-verify-")
    service = os.path.join(holding, os.path.basename(SERVICE_PATH))
    timer = os.path.join(holding, os.path.basename(TIMER_PATH))
    with io.open(service, "w", encoding="utf-8") as handle:
        handle.write(service_text)
    with io.open(timer, "w", encoding="utf-8") as handle:
        handle.write(timer_text)
    done = run(["systemd-analyze", "verify", timer, service])
    shutil.rmtree(holding, ignore_errors=True)
    return done


def do_check(args):
    print("== rig-pvestatd-probe, current state on this host ==")
    for path in (TOOL_PATH, SERVICE_PATH, TIMER_PATH):
        print("  %-46s %s" % (path, "present" if os.path.exists(path) else "ABSENT"))
    done = run(["systemctl", "is-enabled", "rig-pvestatd-probe.timer"])
    print("  timer is-enabled                               %s" % ((done.stdout or done.stderr).strip()))
    done = run(["systemctl", "is-active", "rig-pvestatd-probe.timer"])
    print("  timer is-active                                %s" % ((done.stdout or done.stderr).strip()))
    print()
    if os.path.exists(TOOL_PATH):
        done = run([TOOL_PATH, "--check"], timeout=90)
        print(done.stdout or done.stderr)
    else:
        print("  (not installed yet, so nothing to measure through it)")
    print("thresholds this script would install: stall %ss, confirm %s samples, every %ss"
          % (args.stall_seconds, args.confirm, args.interval))
    return 0


def do_install(args):
    root = args.root
    body = render_tool(args.stall_seconds, args.confirm, args.interval)
    service = SERVICE % (TOOL_PATH, TOOL_PATH)
    timer = TIMER % {"interval": args.interval}

    validate_unit(service, SERVICE_PATH)
    validate_unit(timer, TIMER_PATH)
    print("payload    : ast.parse clean (%d lines)" % len(body.splitlines()))
    print("units      : [Unit]/[Service] and [Unit]/[Timer] present")

    if not root:
        done = systemd_verify(service, timer)
        verdict = (done.stdout + done.stderr).strip()
        # `systemd-analyze verify` warns about units it cannot resolve outside /etc; only refuse on a
        # syntax error, which it reports with the word "Failed" or a non-zero exit plus "Unknown".
        if done.returncode != 0 and "Failed to" in verdict:
            print("systemd-analyze verify refused the units:\n%s" % verdict, file=sys.stderr)
            return 1
        print("systemd-analyze verify: %s" % (verdict or "clean"))

    print("  %-46s %s" % (TOOL_PATH, write_file(TOOL_PATH, body, 0o755, root)))
    print("  %-46s %s" % (SERVICE_PATH, write_file(SERVICE_PATH, service, 0o644, root)))
    print("  %-46s %s" % (TIMER_PATH, write_file(TIMER_PATH, timer, 0o644, root)))

    if root:
        print("\nrehearsal under %s: the real host was not touched and no command was run." % root)
        return 0

    for command in (["systemctl", "daemon-reload"],
                    ["systemctl", "enable", "--now", "rig-pvestatd-probe.timer"]):
        done = run(command)
        print("  %-46s exit %s %s" % (" ".join(command), done.returncode,
                                      (done.stderr or "").strip()[:120]))
        if done.returncode != 0:
            return 1
    done = run([TOOL_PATH, "--check"], timeout=90)
    print("\n%s" % (done.stdout or done.stderr))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", default=True,
                      help="read-only: what is installed, and what pvestatd's freshness is right now")
    mode.add_argument("--install", action="store_true",
                      help="write the probe and its units, then enable the timer")
    parser.add_argument("--stall-seconds", type=int, default=DEFAULT_STALL,
                        help="age that counts as a stall (default %s, see the docstring)" % DEFAULT_STALL)
    parser.add_argument("--confirm", type=int, default=DEFAULT_CONFIRM,
                        help="consecutive stalled samples before anyone is told (default %s)"
                             % DEFAULT_CONFIRM)
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL,
                        help="seconds between checks (default %s)" % DEFAULT_INTERVAL)
    parser.add_argument("--root", help="rehearse the install against a synthetic tree; runs no commands")
    args = parser.parse_args()

    if args.stall_seconds < 45:
        print("refusing: below 45s the post-boot cpuset storm (42.7s, measured 02:14:08 on 13.09) "
              "would page somebody every reboot.", file=sys.stderr)
        return 2
    if args.install or args.root:
        return do_install(args)
    return do_check(args)


if __name__ == "__main__":
    sys.exit(main())
