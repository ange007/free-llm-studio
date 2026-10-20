#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Close the boot race that let `/mnt/pve/mega-domains` stay silently empty after a reboot.

WHAT HAPPENED, MEASURED FROM THE JOURNAL OF THE 02:12 BOOT
-----------------------------------------------------------
    02:12:14  the host boots
    02:12:26  `Mounting mnt-pve-mega\x2ddomains.mount` starts          (boot +12s)
    02:12:29  `Starting pve-guests.service`
    02:12:30  CT 104 starts
    02:12:56  `Failed to mount ... ` - `x-systemd.mount-timeout=30` expired (boot +42s)
    02:13:19  **VM 105 is started** - the machine that serves this export (boot +65s)
    02:13:19  CT 101 starts, 02:13:22 CT 109 starts - both bind the mountpoint
    03:04:57  a human mounts it by hand, 52 minutes later

The mount is not merely racing a slow VM 105. **It is attempted 53 seconds before VM 105 is even
launched, and it has already given up 23 seconds before that launch.** `nofail` then let the boot
continue with an empty directory on the root filesystem, CT 101 and CT 109 bind-mounted *that*, and
between 02:14 and 02:17 an agent wrote 3.7 MB / 202 files of the Domains tree onto the hypervisor's own
root disk. `rig-root-sane`, the empty-mountpoint write guard added on 26.08 for exactly this, did not
stop it.

THE TRADEOFF, HONESTLY
----------------------
*Too short* reproduces the race, and 30s does so on every single cold boot - it is not a rare event, it
is guaranteed, because of the 53-second ordering above.

*Too long* is usually said to delay boot. Here it does not, and that was measured rather than assumed:
`systemctl show` on the generated unit gives `RequiredBy=` (empty) and `WantedBy=remote-fs.target`, with
no `Before=remote-fs.target`. That is `nofail` behaving as documented - the unit is wanted, not required,
and is not ordered before the target - so a longer timeout costs the boot nothing at all. The real cost
of a long timeout is different and smaller: while the unit sits `activating`, the retry helper below
must leave it alone, so recovery from a genuinely dead VM 105 starts later.

**The trap: raising `x-systemd.mount-timeout` alone would have been a fix that looks right and does
nothing.** `mount.nfs` gives up on its own first - `man 5 nfs`, checked on this host (nfs-utils 2.8.3):
"the default value for foreground mounts is 2 minutes". With `retry` unset, the effective first attempt
is 120s no matter what systemd is told. So both numbers move together:

* `retry=3`   - mount.nfs keeps trying for 180s, spanning boot+12s to boot+192s, which covers VM 105
                being launched at boot+65s and taking about two minutes to serve NFS.
* `x-systemd.mount-timeout=240` - systemd stays the outer bound, comfortably above mount.nfs's 180s so
                the failure is a clean "gave up" rather than a SIGTERM mid-mount. 240 is also the number
                already chosen for `RuntimeWatchdogSec` on this host, so there is one number to remember.

AND A RETRY, BECAUSE A SINGLE ATTEMPT IS STILL A SINGLE ATTEMPT
---------------------------------------------------------------
A longer first attempt is not a retry. `rig-mega-mount-guard` runs a minute after boot and every minute
after that, and it is deliberately narrow about when it acts:

* `activating`  - leave it alone. systemd is already trying; a second mounter helps nothing.
* not mounted   - `systemctl start --no-block` the unit. `--no-block` so the guard never itself blocks
                  for the mount timeout, and `start` rather than `restart` so a healthy mount is never
                  torn down.
* mounted, but the listing is empty or never returns - **report, do not act.** Unmounting a hung NFS
  mount is precisely how a diagnosis becomes a second deadlock (`[[nfs-hard-deadlock]]`, and this task
  file's own section 2.1: «a `ls /mnt/mega` at this point is how you join the deadlock»).
* not mounted **and there are files under the mountpoint** - the 13.09 damage happening again, live.
  That is said immediately and loudly, on the first occurrence, because every minute of it is more data
  landing on the wrong disk.

Why a retry timer and not `x-systemd.automount`, which is the other obvious answer: automount turns an
empty directory into *every access blocking until the mount succeeds or times out*. During an incident
like 13.09 that converts a visible, harmless empty directory into a fresh crop of stuck processes -
which is the failure mode this whole task is about. It also interacts badly with the container bind
mounts, since a bind of an autofs mountpoint captures the trigger rather than the eventual NFS mount. A
timer is deterministic, observable in the journal, and cannot deadlock anything.

WHAT THIS DOES NOT FIX, STATED PLAINLY
--------------------------------------
CT 101 and CT 109 bind the mountpoint at boot+65s and boot+68s. The mount cannot possibly be up by then,
because VM 105 is only launched at boot+65s. **No timeout and no retry can change that** - on a cold
boot those two containers will always bind whatever the directory is at that instant, and they keep that
bind for their whole lifetime. The structural fixes are to give the guests a startup order (`qm set 105
--startup order=1,up=120` and a later order for 101/109) or to restart the two containers once the mount
lands. Both change how this hypervisor boots its guests, so neither is done here on a live host without
the owner. The guard therefore *detects and reports* the divergence - it compares the container's
`st_dev` for `/mnt/mega` against the host mount's device from `/proc/self/mountinfo` - and names the
remedy (`pct reboot 101 109`) rather than performing it.

VALIDATION BEFORE ANYTHING IS WRITTEN
-------------------------------------
The payload is `ast.parse`d, the units go through `systemd-analyze verify`, and the candidate `/etc/fstab`
is checked with `findmnt --verify --tab-file` *before* it replaces the real one, with
`.bak-nothing-reboots-the-hypervisor` kept beside it. Only the options field of the one line for this
mountpoint is touched; every other byte of fstab is preserved. `--root` rehearses the whole thing against
a synthetic tree.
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

SLUG = "nothing-reboots-the-hypervisor"

MOUNTPOINT = "/mnt/pve/mega-domains"
FSTAB = "/etc/fstab"
TOOL_PATH = "/usr/local/bin/rig-mega-mount-guard"
SERVICE_PATH = "/etc/systemd/system/rig-mega-mount-guard.service"
TIMER_PATH = "/etc/systemd/system/rig-mega-mount-guard.timer"

DEFAULT_MOUNT_TIMEOUT = 240
DEFAULT_RETRY = 3
DEFAULT_INTERVAL = 60


TOOL = r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Make sure /mnt/pve/mega-domains is really mounted, and say so when it is not.

On the 02:12 boot of 13.09 this mount was attempted at boot+12s, gave up at boot+42s, and VM 105 - the
machine that serves the export - was not started until boot+65s. `nofail` let the boot continue with an
empty directory on the root filesystem; two containers bind-mounted it and 3.7 MB went onto the wrong
disk before anybody noticed, 52 minutes later.

This runs a minute after boot and every minute after, and is deliberately narrow about acting:
  activating              -> leave systemd alone, it is already trying
  not mounted             -> `systemctl start --no-block` (never `restart`: a healthy mount is not torn
                             down, and --no-block means this tool never blocks for the mount timeout)
  mounted but empty/hung  -> report only. Unmounting a hung NFS mount is how you join the deadlock.
  not mounted + files under the mountpoint -> say it at once; that is data landing on the root disk now.

Mount state is read from /proc/self/mountinfo, which is procfs and cannot block. Only the directory
listing touches NFS, and that is done in a forked child with a hard deadline.

Exit codes: 0 healthy, 1 not mounted (a start was requested), 2 mounted but unusable, 3 still settling.
"""
import argparse
import errno
import io
import json
import os
import select
import signal
import socket
import subprocess
import sys
import time

MOUNTPOINT = os.environ.get("RIG_MOUNTPOINT", "__MOUNTPOINT__")
UNIT = "__UNIT__"
SERVER = "__SERVER__"
MOUNTINFO = os.environ.get("RIG_MOUNTINFO", "/proc/self/mountinfo")
STATE_DIR = os.environ.get("RIG_MOUNT_STATE", "/var/lib/rig-mega-mount-guard")
STATE = os.path.join(STATE_DIR, "state.json")

BIND_CONTAINERS = ["101", "109"]     # the only guests with an `mp` for this export (measured 13.09)
CONTAINER_PATH = "/mnt/mega"

IO_TIMEOUT = 15                      # a listing that takes longer than this is a hung mount
ALERT_AFTER = 3                      # consecutive failed minutes before anyone is paged
RENOTIFY_SECONDS = 1800
NOTIFY_CT = "104"
NOTIFY_BIN = "/usr/local/bin/rig-notify"
NOTIFY_TIMEOUT = 45


def run(command, timeout=30):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError) as error:
        return subprocess.CompletedProcess(command, 255, "", str(error))


def in_child(work, seconds):
    """Run `work()` in a forked child with a hard deadline; None means it never came back.

    NFS I/O on a wedged mount is exactly what must not hang this guard, and a child stuck in an
    uninterruptible call is abandoned rather than waited for.
    """
    try:
        read_fd, write_fd = os.pipe()
    except OSError:
        return None
    pid = os.fork()
    if pid == 0:
        try:
            os.close(read_fd)
            os.write(write_fd, json.dumps(work()).encode("utf-8"))
        except BaseException:
            pass
        finally:
            try:
                os.close(write_fd)
            except OSError:
                pass
            os._exit(0)
    os.close(write_fd)
    chunks, deadline, timed_out = [], time.time() + seconds, False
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
            break
        chunks.append(chunk)
    try:
        os.close(read_fd)
    except OSError:
        pass
    if timed_out:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    try:
        os.waitpid(pid, os.WNOHANG)
    except OSError as error:
        if error.errno != errno.ECHILD:
            pass
    if timed_out:
        return None
    try:
        return json.loads(b"".join(chunks).decode("utf-8"))
    except ValueError:
        return None


def mount_record():
    """The mountpoint's line from /proc/self/mountinfo: (major:minor, fstype, source) or None.

    procfs, so this cannot block however dead the NFS server is - which is the whole point of not
    using `stat` or `findmnt` here.
    """
    try:
        with io.open(MOUNTINFO, encoding="utf-8") as handle:
            lines = handle.readlines()
    except OSError:
        return None
    for line in lines:
        fields = line.split()
        if len(fields) < 10 or fields[4] != MOUNTPOINT:
            continue
        try:
            separator = fields.index("-")
        except ValueError:
            continue
        fstype = fields[separator + 1] if len(fields) > separator + 1 else "?"
        source = fields[separator + 2] if len(fields) > separator + 2 else "?"
        return {"devno": fields[2], "fstype": fstype, "source": source}
    return None


def listing():
    try:
        return sorted(os.listdir(MOUNTPOINT))[:5]
    except OSError as error:
        return {"error": str(error)}


def unit_state():
    done = run(["systemctl", "show", UNIT, "-p", "ActiveState", "-p", "SubState"], timeout=20)
    values = {}
    for line in (done.stdout or "").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values.get("ActiveState", "unknown"), values.get("SubState", "unknown")


def container_binds(host_devno):
    """Are CT 101/109 bound to the real mount, or to the empty directory they inherited at boot?

    The host side comes from mountinfo (no I/O). st_dev inside the container is compared against it.
    """
    expected = None
    if host_devno and ":" in host_devno:
        major, minor = host_devno.split(":", 1)
        try:
            expected = int(major) * 256 + int(minor)
        except ValueError:
            expected = None
    findings = []
    for ct in BIND_CONTAINERS:
        done = run(["pct", "exec", ct, "--", "stat", "-c", "%d", CONTAINER_PATH], timeout=25)
        got = (done.stdout or "").strip()
        if done.returncode != 0 or not got.isdigit():
            findings.append((ct, None, "could not read: %s" % ((done.stderr or got).strip()[:60])))
        elif expected is not None and int(got) != expected:
            findings.append((ct, int(got), "BOUND TO THE WRONG DEVICE"))
        else:
            findings.append((ct, int(got), "ok"))
    return expected, findings


def prio(level):
    """A `<N>` prefix systemd turns into a real journal priority (SyslogLevelPrefix, on by default).

    Only when stderr really is the journal (systemd sets JOURNAL_STREAM), so `--check` stays readable.
    A missing mount is then findable with `journalctl -p err`.
    """
    return "<%d>" % level if os.environ.get("JOURNAL_STREAM") else ""


def load():
    try:
        with io.open(STATE, encoding="utf-8") as handle:
            found = json.load(handle)
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def save(data):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with io.open(STATE + ".tmp", "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=1, sort_keys=True)
        os.replace(STATE + ".tmp", STATE)
    except OSError as error:
        print("could not write %s: %s" % (STATE, error), file=sys.stderr)


def tell(text, to_chats=None):
    command = ["pct", "exec", NOTIFY_CT, "--", NOTIFY_BIN, "--urgent"]
    for chat in (to_chats or []):
        command += ["--to", chat]
    command.append(text)
    done = run(command, timeout=NOTIFY_TIMEOUT)
    if done.returncode == 0:
        return True, ((done.stdout or "").strip()[:200] or "sent")
    return False, ((done.stderr or done.stdout or "").strip()[:200] or "exit %s" % done.returncode)


def assess():
    """The whole verdict, with no side effects. Returns (code, headline, detail dict)."""
    active, sub = unit_state()
    record = mount_record()
    detail = {"unit": "%s/%s" % (active, sub), "mount": record}
    if record is None:
        if active == "activating":
            return "settling", "the mount unit is still trying (%s/%s)" % (active, sub), detail
        stray = in_child(listing, IO_TIMEOUT)     # local dir, so this returns at once
        detail["under_mountpoint"] = stray
        if isinstance(stray, list) and stray:
            return ("damage",
                    "NOT MOUNTED and there are files under %s - they are going to the root disk"
                    % MOUNTPOINT, detail)
        return "absent", "%s is not mounted (unit %s/%s)" % (MOUNTPOINT, active, sub), detail
    entries = in_child(listing, IO_TIMEOUT)
    detail["listing"] = entries
    if entries is None:
        return "hung", "mounted from %s but a listing did not return in %ss" % (
            record.get("source"), IO_TIMEOUT), detail
    if isinstance(entries, dict):
        return "hung", "mounted but unreadable: %s" % entries.get("error"), detail
    if not entries:
        return "empty", "mounted from %s but the directory is empty" % record.get("source"), detail
    return "ok", "mounted from %s, %s visible" % (record.get("source"), entries[0]), detail


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="report and exit; never acts, never alerts")
    parser.add_argument("--to", action="append", default=[], help="route alerts elsewhere (rig-notify --to)")
    parser.add_argument("--no-containers", action="store_true", help="skip the CT 101/109 bind check")
    parser.add_argument("--quiet", action="store_true", help="print nothing when healthy")
    args = parser.parse_args()

    node = socket.gethostname().split(".")[0]
    now = int(time.time())
    code, headline, detail = assess()

    if args.check:
        print("mountpoint : %s" % MOUNTPOINT)
        print("unit       : %s" % detail.get("unit"))
        print("mountinfo  : %s" % json.dumps(detail.get("mount")))
        print("verdict    : %s - %s" % (code.upper(), headline))
        if detail.get("listing") is not None:
            print("listing    : %s" % json.dumps(detail.get("listing")))
        if detail.get("under_mountpoint") is not None:
            print("stray files: %s" % json.dumps(detail.get("under_mountpoint")))
        if not args.no_containers and code == "ok":
            expected, findings = container_binds((detail.get("mount") or {}).get("devno"))
            print("host devno : %s (st_dev %s)" % ((detail.get("mount") or {}).get("devno"), expected))
            for ct, got, note in findings:
                print("  CT %-4s  st_dev %-8s %s" % (ct, got, note))
        print("state      : %s" % (json.dumps(load(), sort_keys=True) or "(none)"))
        return {"ok": 0, "settling": 3, "absent": 1, "damage": 1, "hung": 2, "empty": 2}[code]

    state = load()
    failures = int(state.get("failures", 0))
    alerted_at = float(state.get("alerted_at", 0) or 0)
    notes = []

    if code == "settling":
        save({"failures": failures, "alerted_at": alerted_at, "last_check": now, "last": code})
        if not args.quiet:
            print("settling: %s" % headline)
        return 3

    if code == "ok":
        if alerted_at:
            ok, sent = tell("%s: %s is mounted again (%s)." % (node, MOUNTPOINT, headline), args.to)
            notes.append("recovery %s (%s)" % ("sent" if ok else "not sent", sent))
            alerted_at = 0
        failures = 0
        if not args.no_containers:
            expected, findings = container_binds((detail.get("mount") or {}).get("devno"))
            wrong = [ct for ct, _got, note in findings if note == "BOUND TO THE WRONG DEVICE"]
            if wrong and (now - float(state.get("bind_alerted_at", 0) or 0)) > 6 * 3600:
                ok, sent = tell(
                    "%s: CT %s still has %s bound to the local disk, not to the NFS mount - they bound "
                    "the mountpoint at boot before it was a mount. Nothing is being written to the "
                    "mirror from there. Remedy: pct reboot %s"
                    % (node, "/".join(wrong), CONTAINER_PATH, " ".join(wrong)), args.to)
                notes.append("bind divergence %s (%s)" % ("reported" if ok else "NOT reported", sent))
                state["bind_alerted_at"] = now
        save({"failures": 0, "alerted_at": alerted_at, "last_check": now, "last": code,
              "bind_alerted_at": state.get("bind_alerted_at", 0)})
        if not args.quiet or notes:
            print("ok: %s%s" % (headline, "; " + "; ".join(notes) if notes else ""))
        return 0

    failures += 1

    if code in ("absent", "damage"):
        done = run(["systemctl", "start", "--no-block", UNIT], timeout=25)
        notes.append("requested start of %s (exit %s)" % (UNIT, done.returncode))

    urgent_now = code == "damage"                       # data is landing on the root disk right now
    if (urgent_now or failures >= ALERT_AFTER) and (now - alerted_at) > RENOTIFY_SECONDS:
        ok, sent = tell(
            "%s: %s. This is the 13.09 boot race - the mount is attempted 53s before VM 105 is even "
            "started. %s attempt(s) so far; the guard keeps retrying every minute. If CT 101/109 were "
            "started while it was empty they are bound to the local disk and need `pct reboot`."
            % (node, headline, failures), args.to)
        alerted_at = now
        notes.append("alert %s (%s)" % ("sent" if ok else "COULD NOT BE SENT", sent))

    save({"failures": failures, "alerted_at": alerted_at, "last_check": now, "last": code,
          "bind_alerted_at": state.get("bind_alerted_at", 0)})
    print("%s%s: %s%s" % (prio(3 if code in ("absent", "damage") else 4), code.upper(), headline,
                          "; " + "; ".join(notes) if notes else ""), file=sys.stderr)
    return 1 if code in ("absent", "damage") else 2


if __name__ == "__main__":
    sys.exit(main())
'''


SERVICE = """[Unit]
Description=Keep %(mountpoint)s really mounted (rig-host-32: the boot race that wrote 3.7MB to the root disk)
After=pve-cluster.service
Wants=pve-cluster.service

[Service]
Type=oneshot
ExecStart=%(tool)s --quiet
# The guard never blocks on the mount itself (`systemctl start --no-block`, and every NFS read is done
# in a forked child with a 15s deadline), so this ceiling should never be reached.
TimeoutStartSec=180
# "not mounted" is a non-zero exit and is the normal case while it retries; it is not a unit failure.
SuccessExitStatus=0 1 2 3
"""

TIMER = """[Unit]
Description=Check %(mountpoint)s every %(interval)ss (rig-host-32)

[Timer]
# VM 105 is only launched at boot+65s, so there is nothing to find before then.
OnBootSec=90s
OnUnitActiveSec=%(interval)ss
AccuracySec=5s
Unit=rig-mega-mount-guard.service

[Install]
WantedBy=timers.target
"""


def unit_name_for(mountpoint):
    done = subprocess.run(["systemd-escape", "--path", "--suffix=mount", mountpoint],
                          capture_output=True, text=True)
    if done.returncode == 0 and done.stdout.strip():
        return done.stdout.strip()
    return mountpoint.strip("/").replace("-", "\\x2d").replace("/", "-") + ".mount"


def render_tool(mountpoint, unit, server):
    body = (TOOL.replace("__MOUNTPOINT__", mountpoint)
                .replace("__UNIT__", unit.replace("\\", "\\\\"))
                .replace("__SERVER__", server))
    ast.parse(body)
    return body


def validate_unit(text, path):
    parser = configparser.RawConfigParser(strict=False, allow_no_value=True)
    parser.optionxform = str
    parser.read_string(text)
    wanted = "Timer" if path.endswith(".timer") else "Service"
    if wanted not in parser.sections() or "Unit" not in parser.sections():
        raise ValueError("%s is missing [Unit] or [%s]" % (path, wanted))
    return True


def patch_options(options, mount_timeout, retry):
    """Rewrite only the two tokens that matter, preserving order and every other option."""
    tokens = [token for token in options.split(",") if token]
    out, seen_timeout, seen_retry = [], False, False
    for token in tokens:
        if token.startswith("x-systemd.mount-timeout="):
            out.append("x-systemd.mount-timeout=%d" % mount_timeout)
            seen_timeout = True
        elif token.startswith("retry="):
            out.append("retry=%d" % retry)
            seen_retry = True
        else:
            out.append(token)
    if not seen_retry:
        # next to the other timing options, before the systemd ones, so the line still reads well
        insert_at = len(out)
        for index, token in enumerate(out):
            if token.startswith("x-systemd.") or token == "_netdev":
                insert_at = index
                break
        out.insert(insert_at, "retry=%d" % retry)
    if not seen_timeout:
        out.append("x-systemd.mount-timeout=%d" % mount_timeout)
    return ",".join(out)


def rewrite_fstab(text, mountpoint, mount_timeout, retry):
    """Return (new_text, before, after) touching only the options field of this mountpoint's line."""
    lines = text.splitlines(keepends=True)
    for index, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            continue
        fields = line.split()
        if len(fields) < 4 or fields[1] != mountpoint:
            continue
        before = fields[3]
        after = patch_options(before, mount_timeout, retry)
        if before == after:
            return text, before, after
        head, _sep, tail = line.partition(before)
        lines[index] = head + after + tail
        return "".join(lines), before, after
    raise ValueError("no /etc/fstab line for %s" % mountpoint)


def run_cmd(command, timeout=60):
    environment = dict(os.environ, LC_ALL="C", LANG="C")   # verdicts are parsed; do not localise them
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout,
                              env=environment)
    except (subprocess.TimeoutExpired, OSError) as error:
        return subprocess.CompletedProcess(command, 255, "", str(error))


def systemd_verify(service_text, timer_text):
    """`systemd-analyze verify` on copies in a temp dir, before either file is put in place."""
    import tempfile
    holding = tempfile.mkdtemp(prefix="rig-mount-verify-")
    service = os.path.join(holding, os.path.basename(SERVICE_PATH))
    timer = os.path.join(holding, os.path.basename(TIMER_PATH))
    with io.open(service, "w", encoding="utf-8") as handle:
        handle.write(service_text)
    with io.open(timer, "w", encoding="utf-8") as handle:
        handle.write(timer_text)
    done = run_cmd(["systemd-analyze", "verify", timer, service])
    shutil.rmtree(holding, ignore_errors=True)
    return done


def _verify_one(text):
    import tempfile
    handle, path = tempfile.mkstemp(prefix="fstab-candidate-")
    with io.open(handle, "w", encoding="utf-8") as fh:
        fh.write(text)
    done = run_cmd(["findmnt", "--verify", "--tab-file", path])
    os.unlink(path)
    return done


def verify_fstab(original_text, candidate_text):
    """`findmnt --verify` both versions and compare, before the real file is ever touched.

    Demanding an absolutely clean verdict would be wrong: `--verify` also reports *environmental*
    problems (a target directory that does not exist yet, an unresolvable UUID) on lines this script
    never touches, and one of those would block an otherwise perfect patch. What matters is that the
    edit introduces nothing new, so the two verdicts are compared and the candidate must be no worse.
    """
    before = _verify_one(original_text)
    after = _verify_one(candidate_text)
    ok = after.returncode <= before.returncode
    return ok, before, after


def write_file(path, content, mode, root=None):
    """Idempotent; `.bak-<slug>` kept beside anything replaced. Honours `--root` for rehearsals."""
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


def do_check(args):
    unit = unit_name_for(args.mountpoint)
    print("== the boot race, as it stands on this host ==")
    print("  mount unit : %s" % unit)
    fstab_path = (args.root.rstrip("/") + FSTAB) if args.root else FSTAB
    try:
        with io.open(fstab_path, encoding="utf-8") as handle:
            text = handle.read()
        _new, before, after = rewrite_fstab(text, args.mountpoint, args.mount_timeout, args.retry)
        print("  fstab now  : %s" % before)
        print("  fstab would: %s" % after)
        print("  change     : %s" % ("none needed" if before == after else "YES"))
    except (OSError, ValueError) as error:
        print("  fstab      : could not read/parse: %s" % error)
    for path in (TOOL_PATH, SERVICE_PATH, TIMER_PATH):
        print("  %-44s %s" % (path, "present" if os.path.exists(path) else "ABSENT"))
    done = run_cmd(["systemctl", "is-active", "rig-mega-mount-guard.timer"])
    print("  timer is-active                              %s" % (done.stdout or done.stderr).strip())
    print()
    if os.path.exists(TOOL_PATH):
        done = run_cmd([TOOL_PATH, "--check"], timeout=120)
        print(done.stdout or done.stderr)
    return 0


def do_install(args):
    root = args.root
    unit = unit_name_for(args.mountpoint)
    body = render_tool(args.mountpoint, unit, args.server)
    service = SERVICE % {"mountpoint": args.mountpoint, "tool": TOOL_PATH}
    timer = TIMER % {"mountpoint": args.mountpoint, "interval": args.interval}
    validate_unit(service, SERVICE_PATH)
    validate_unit(timer, TIMER_PATH)
    print("payload : ast.parse clean (%d lines); unit for %s is %s"
          % (len(body.splitlines()), args.mountpoint, unit))

    if not root:
        done = systemd_verify(service, timer)
        verdict = (done.stdout + done.stderr).strip()
        if done.returncode != 0 and "Failed to" in verdict:
            print("systemd-analyze verify refused the units, nothing was written:\n%s" % verdict,
                  file=sys.stderr)
            return 1
        print("units   : systemd-analyze verify -> %s" % (verdict or "clean"))

    # --- fstab, the part that must never be got wrong ---
    if not args.no_fstab:
        fstab_path = (root.rstrip("/") + FSTAB) if root else FSTAB
        with io.open(fstab_path, encoding="utf-8") as handle:
            text = handle.read()
        candidate, before, after = rewrite_fstab(text, args.mountpoint, args.mount_timeout, args.retry)
        if before == after:
            print("fstab   : already %s" % after)
        else:
            ok, before_check, after_check = verify_fstab(text, candidate)
            if not ok:
                print("findmnt --verify is worse after the edit (%s -> %s), nothing was written:\n%s"
                      % (before_check.returncode, after_check.returncode,
                         (after_check.stdout + after_check.stderr).strip()), file=sys.stderr)
                return 1
            print("fstab   : findmnt --verify %s before -> %s after (no new problem); %s"
                  % (before_check.returncode, after_check.returncode,
                     ((after_check.stdout + after_check.stderr).strip().splitlines() or ["clean"])[-1]))
            print("          %s" % before)
            print("       -> %s" % after)
            print("  %-44s %s" % (FSTAB, write_file(FSTAB, candidate, 0o644, root)))

    print("  %-44s %s" % (TOOL_PATH, write_file(TOOL_PATH, body, 0o755, root)))
    print("  %-44s %s" % (SERVICE_PATH, write_file(SERVICE_PATH, service, 0o644, root)))
    print("  %-44s %s" % (TIMER_PATH, write_file(TIMER_PATH, timer, 0o644, root)))

    if root:
        print("\nrehearsal under %s: the real host was not touched and no command was run." % root)
        return 0

    for command in (["systemctl", "daemon-reload"],
                    ["systemctl", "enable", "--now", "rig-mega-mount-guard.timer"]):
        done = run_cmd(command)
        print("  %-44s exit %s %s" % (" ".join(command), done.returncode,
                                      (done.stderr or "").strip()[:120]))
        if done.returncode != 0:
            return 1
    done = run_cmd([TOOL_PATH, "--check"], timeout=120)
    print("\n%s" % (done.stdout or done.stderr))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", default=True, help="read-only report")
    mode.add_argument("--install", action="store_true", help="patch fstab, install the guard and timer")
    parser.add_argument("--mountpoint", default=MOUNTPOINT)
    parser.add_argument("--server", default="192.168.1.247")
    parser.add_argument("--mount-timeout", type=int, default=DEFAULT_MOUNT_TIMEOUT,
                        help="x-systemd.mount-timeout, seconds (default %s)" % DEFAULT_MOUNT_TIMEOUT)
    parser.add_argument("--retry", type=int, default=DEFAULT_RETRY,
                        help="mount.nfs retry, MINUTES (default %s; without this the systemd timeout "
                             "is capped at mount.nfs's own 2-minute default)" % DEFAULT_RETRY)
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL,
                        help="seconds between guard runs (default %s)" % DEFAULT_INTERVAL)
    parser.add_argument("--no-fstab", action="store_true", help="install the guard but leave fstab alone")
    parser.add_argument("--root", help="rehearse against a synthetic tree; runs no systemd commands")
    args = parser.parse_args()

    if args.retry * 60 > args.mount_timeout:
        print("refusing: retry=%smin (%ss) exceeds x-systemd.mount-timeout=%ss, so systemd would SIGTERM "
              "mount.nfs mid-attempt instead of letting it fail cleanly."
              % (args.retry, args.retry * 60, args.mount_timeout), file=sys.stderr)
        return 2
    if args.install or args.root:
        return do_install(args)
    return do_check(args)


if __name__ == "__main__":
    sys.exit(main())
