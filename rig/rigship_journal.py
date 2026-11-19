# -*- coding: utf-8 -*-
"""rigship_journal - what rig/rig-ship remembers on the operator machine: the lock, the journal, the exit codes and phases, the
dead-man timer scripts and the rollback commit. Loaded by rig/rig-ship after its self-check; rig/guard-committed checks this file
against HEAD too (a helper the tool imports is as trusted as the tool), so it is plain stdlib and holds no host or provider name.

State directory: $RIG_SHIP_STATE_DIR, else ~/.local/state/rig-ship (the operator's WSL, never a MEGA-synced tree):
  ship.lock       flock(2) held for the whole of a ship; the OS drops it when the process dies, so a held lock is a LIVE ship
  journal.jsonl   append-only, one JSON object per line, fsynced: begin / phase / host_begin / host_end / timer_stop / timer_start /
                  timers_hold / timers_release / end

A ship that has a `begin` and no `end` while nobody holds the lock is DEAD (killed, WSL crashed): the next ship names it, closes it
and carries its files into the drift check (pending_ships).
"""
import json
import os
import re
import shlex
import time

# ---- exit codes: how far a ship got ------------------------------------------------------------------------
OK = 0                # shipped, verified, recorded
VERIFY_FAILED = 1     # hosts were written, VERIFY did not pass (or could not read the hosts back); `installed` NOT moved
REFUSED = 2           # a rule refused it; nothing was touched
DRIFT = 3             # a live file is not what it should be; nothing was touched
USAGE = 4             # bad usage, an unreadable host before any write, a declined prompt; nothing was touched
LOCKED = 5            # another rig-ship holds the lock; nothing was touched
STAGE_FAILED = 6      # failed while staging, before any live file was written (stage dirs may be left on the hosts)
WRITE_FAILED = 7      # a write, an installer or a restart failed: hosts may be partly changed (the journal says which files)
RECORD_FAILED = 8     # shipped and verified, but a step of the record step failed or was refused: see the journal / --json
EXIT_TEXT = {OK: "shipped, verified, recorded", VERIFY_FAILED: "hosts written, verification failed, installed not moved",
             REFUSED: "refused, nothing touched", DRIFT: "live drift, nothing touched", USAGE: "usage or host unreadable, nothing touched",
             LOCKED: "another ship holds the lock, nothing touched", STAGE_FAILED: "failed while staging, no live file written",
             WRITE_FAILED: "a write or installer failed, hosts may be partly changed",
             RECORD_FAILED: "verified, but the record step failed or was refused"}
PHASES = ("plan", "check", "stage", "write", "verify", "record")
_CRASH_CODE = {"stage": STAGE_FAILED, "write": WRITE_FAILED, "verify": VERIFY_FAILED, "record": RECORD_FAILED}

DEADMAN_MINUTES = 30      # a ship that outlives this has other trouble; the dead-man only has to beat "dispatch stopped for days"


def state_dir():
    path = os.environ.get("RIG_SHIP_STATE_DIR") or os.path.join(os.path.expanduser("~"), ".local", "state", "rig-ship")
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


# ---- the lock ----------------------------------------------------------------------------------------------

class Locked(Exception):
    """Another rig-ship holds the lock; .holder is what it wrote there (a dict, maybe empty)."""

    def __init__(self, holder):
        Exception.__init__(self, "another rig-ship is running")
        self.holder = holder


class ShipLock:
    def __init__(self, directory):
        self.path = os.path.join(directory, "ship.lock")
        self.fd = None

    def acquire(self, note):
        import fcntl                                          # POSIX only: rig-ship refuses native Windows before it gets here
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            try:
                holder = json.loads(os.pread(fd, 4096, 0).decode("utf-8", "replace") or "{}")
            except ValueError:
                holder = {}
            os.close(fd)
            raise Locked(holder)
        os.ftruncate(fd, 0)
        os.pwrite(fd, json.dumps(note).encode("utf-8"), 0)
        self.fd = fd

    def release(self):
        if self.fd is not None:
            os.close(self.fd)                                 # closing the descriptor drops the flock
            self.fd = None


def describe_holder(holder):
    return "pid %s, ship %s of %s, since %s" % (holder.get("pid", "?"), holder.get("ship", "?"), (holder.get("sha") or "?")[:8], holder.get("at", "?"))


# ---- the journal -------------------------------------------------------------------------------------------

def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def new_ship_id(sha):
    return "%s-%s-%d" % (time.strftime("%Y%m%dT%H%M%S"), sha[:8], os.getpid())


class Journal:
    def __init__(self, directory, ship):
        self.path = os.path.join(directory, "journal.jsonl")
        self.ship = ship

    def add(self, event, ship=None, **info):
        entry = {"at": now_iso(), "ship": ship or self.ship, "event": event}
        entry.update(info)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            size = os.fstat(fd).st_size
            lead = b"\n" if size and os.pread(fd, 1, size - 1) != b"\n" else b""          # a crash cut the last line: this entry starts a line of its own
            os.write(fd, lead + (json.dumps(entry, sort_keys=True) + "\n").encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)
        return entry


def read_journal(directory):
    """Every entry, oldest first. A line a crash cut in half is skipped, never fatal."""
    path = os.path.join(directory, "journal.jsonl")
    out = []
    try:
        with open(path, "rb") as fh:
            for line in fh.read().decode("utf-8", "replace").splitlines():
                try:
                    got = json.loads(line)
                except ValueError:
                    continue
                if isinstance(got, dict) and got.get("ship") and got.get("event"):
                    out.append(got)
    except OSError:
        pass
    return out


def ships_of(entries):
    """[{id, sha, base, begin, end, events, targets, created, installers, exit}] in order of `begin`. `targets` are the files of every
    host a ship began to write (host_begin), `exit` is the `end` entry's code, None while the ship has no end."""
    order, byid = [], {}
    for e in entries:
        s = byid.get(e["ship"])
        if s is None:
            s = byid[e["ship"]] = {"id": e["ship"], "sha": None, "base": None, "begin": None, "end": None, "events": [],
                                   "targets": [], "created": [], "installers": [], "exit": None}
            order.append(s)
        s["events"].append(e)
        if e["event"] == "begin":
            s["begin"], s["sha"], s["base"] = e, e.get("sha"), e.get("base")
        elif e["event"] == "end":
            s["end"], s["exit"] = e, e.get("exit")
        elif e["event"] == "host_begin":
            for t in e.get("targets") or []:
                s["targets"].append(dict(t, host=e.get("host")))
                if t.get("created"):
                    s["created"].append((e.get("host"), t.get("live")))
            if e.get("installer"):
                s["installers"].append((e.get("host"), e["installer"]))
        elif e["event"] == "core_pin":
            s["installers"].append(("104", "core_pin " + str(e.get("commit", ""))[:12]))
    return [s for s in order if s["begin"] is not None]


def stale_ships(entries):
    """Ships with a begin and no end. Call only while holding the lock: then nobody is running them."""
    return [s for s in ships_of(entries) if s["end"] is None]


def timer_left_stopped(ship):
    """The (dead-man unit, timer) a ship may have stopped on CT 109 and never started again, or None. The ship journals its intent
    (`stopped` None: not known yet) before it acts and the result after (True / False), so a crash between the two still counts as
    "may be stopped"; starting an active timer is harmless."""
    stop = start = None
    for e in ship["events"]:
        if e["event"] == "timer_stop":
            stop, start = e, None
        elif e["event"] == "timer_start" and e.get("started"):
            start = e
    return (stop.get("deadman"), stop.get("timer")) if stop and stop.get("stopped") is not False and not start else None


def pending_ships(entries):
    """Ships whose files are on hosts but not in `installed`: the ones that began to write and did not end clean. A clean ship (exit 0)
    drift-checked all of them, so it clears the list. Includes dead ones (no `end`)."""
    out = []
    for s in ships_of(entries):
        if s["exit"] == OK:
            out = []
        elif s["targets"] or s["installers"]:
            out.append(s)
    return out


def pending_targets(pending):
    """[{host, live, path, created}] of the files of every pending ship, once per (host, live); the newest ship's word wins."""
    seen = {}
    for s in pending:
        for t in s["targets"]:
            seen[(t["host"], t["live"])] = t
    return list(seen.values())


def created_targets(entries, sha):
    """{repo path: [(host, live)]} of the files a ship of commit `sha` created (no file there before): what a rollback must remove by hand."""
    out = {}
    for s in ships_of(entries):
        if s["sha"] == sha:
            for t in s["targets"]:
                if t.get("created") and t.get("path"):
                    out.setdefault(t["path"], [])
                    if (t["host"], t["live"]) not in out[t["path"]]:
                        out[t["path"]].append((t["host"], t["live"]))
    return out


# ---- phases and the result a ship prints --------------------------------------------------------------------

class Run:
    """One ship's account of itself: `phase()` journals and, with --json, prints one line per change; `end()` writes the result."""

    def __init__(self, journal=None, json_mode=False, emit=None, sha="", base=""):
        self.journal, self.json_mode, self.emit = journal, json_mode, emit
        self.sha, self.base = sha, base
        self.phases = {p: "pending" for p in PHASES}
        self.info = {}
        self.log = []
        self.code = None

    def note(self, **info):
        self.info.update(info)

    def phase(self, name, status, **info):
        self.phases[name] = status
        if self.journal:
            self.journal.add("phase", phase=name, status=status, **info)
        if self.json_mode and self.emit:
            self.emit(dict({"event": "phase", "phase": name, "status": status}, **info))

    def crash_code(self):
        for name in reversed(PHASES):
            if self.phases[name] == "running":
                return _CRASH_CODE.get(name, USAGE)
        return USAGE

    def end(self, code):
        if self.code is not None:
            return self.code
        self.code = code
        reached = [p for p in PHASES if self.phases[p] in ("ok", "running", "failed")]
        result = dict(self.info, event="result", sha=self.sha, base=self.base, exit=code if isinstance(code, int) else str(code),
                      meaning=EXIT_TEXT.get(code, str(code)), reached=reached[-1] if reached else "none", phases=dict(self.phases))
        if self.journal:
            self.journal.add("end", exit=code, reached=result["reached"], phases=result["phases"])
        if self.json_mode and self.emit:
            self.emit(dict(result, log=self.log))
        return code


# ---- the dead-man restart of the dispatch timer on CT 109 ---------------------------------------------------

def deadman_unit(sha):
    return "rig-ship-deadman-" + re.sub(r"[^0-9a-f]", "", sha[:8])


def script_timer_stop(timer, unit, minutes=DEADMAN_MINUTES):
    """Arm a transient systemd timer that starts `timer` again after `minutes`, THEN stop it. Prints STOPPED (stopped, dead-man armed),
    INACTIVE (it was not running: nothing to do) or FAILED (dead-man could not be armed: the timer is left running)."""
    return ("T=%s\nU=%s\n"
            "if systemctl is-active --quiet \"$T\"; then\n"
            "  systemd-run --quiet --on-active=%dmin --unit=\"$U\" systemctl start \"$T\" || { echo 'FAILED dead-man not armed'; exit 1; }\n"
            "  systemctl stop \"$T\" && echo STOPPED || { systemctl stop \"$U.timer\" 2>/dev/null; echo 'FAILED stop'; exit 1; }\n"
            "else echo INACTIVE; fi\n") % (shlex.quote(timer), shlex.quote(unit), int(minutes))


def script_timer_start(timer, unit):
    """Start `timer`; only when it is active again cancel the dead-man (a failed start leaves the dead-man to try again)."""
    return ("T=%s\nU=%s\n"
            "if systemctl start \"$T\" && [ \"$(systemctl is-active \"$T\")\" = active ]; then\n"
            "  systemctl stop \"$U.timer\" 2>/dev/null; systemctl reset-failed \"$U.service\" 2>/dev/null; echo RESTARTED\n"
            "else echo 'FAILED start'; exit 1; fi\n") % (shlex.quote(timer), shlex.quote(unit))


def script_deadman_rearm(timer, unit, minutes=DEADMAN_MINUTES):
    """Push the dead-man out by a full window: cancel it, arm it again under the same name. A ship's steps add up to more than one window
    (writes 300 s a host, modelplan 600, rigcore 900, litellm-reload 300), and a dead-man that fires mid-install starts dispatch on
    half-written files. Prints REARMED, or FAILED (then the ship goes on, without a crash guard, and says so)."""
    return ("T=%s\nU=%s\n"
            "systemctl stop \"$U.timer\" 2>/dev/null; systemctl reset-failed \"$U.timer\" \"$U.service\" 2>/dev/null\n"
            "systemd-run --quiet --on-active=%dmin --unit=\"$U\" systemctl start \"$T\" && echo REARMED || { echo 'FAILED re-arm'; exit 1; }\n"
            % (shlex.quote(timer), shlex.quote(unit), int(minutes)))


def script_timer_recover(timer, unit):
    """What a LATER ship does about the timer a dead ship may have left stopped. Not a blind start: dispatch may be stopped on purpose by now.
    First lets a stop script of the dead ship that is still running on the host finish (up to 30 s; the pattern's bracket keeps pgrep from
    matching this very script), then reads the dead-man: still `waiting` = nothing started dispatch again, so start it and cancel the
    dead-man (RESTARTED; FAILED when it will not start); anything else = the dead-man fired already (it started dispatch) or was never armed:
    leave the timer alone, remove the dead-man (LEFT-ALONE)."""
    return ("T=%s\nU=%s\n"
            "for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do pgrep -f '[s]ystemd-run --quiet --on-active=' >/dev/null 2>&1 || break; sleep 2; done\n"
            "st=$(systemctl show \"$U.timer\" -p SubState --value 2>/dev/null)\n"
            "if [ \"$st\" = waiting ]; then\n"
            "  if systemctl start \"$T\" && [ \"$(systemctl is-active \"$T\")\" = active ]; then\n"
            "    systemctl stop \"$U.timer\" 2>/dev/null; systemctl reset-failed \"$U.service\" 2>/dev/null; echo RESTARTED\n"
            "  else echo 'FAILED start'; exit 1; fi\n"
            "else\n"
            "  systemctl stop \"$U.timer\" 2>/dev/null; systemctl reset-failed \"$U.timer\" \"$U.service\" 2>/dev/null\n"
            "  echo \"LEFT-ALONE dead-man was ${st:-gone}\"\n"
            "fi\n" % (shlex.quote(timer), shlex.quote(unit)))


# ---- the library hold: no timer runs a half-shipped host -------------------------------------------------------

def hold_unit(sha, library):
    return "rig-ship-hold-%s-%s" % (re.sub(r"[^a-z0-9]", "", library.lower()), re.sub(r"[^0-9a-f]", "", sha[:8]))


def script_timers_hold(library, unit, skip=(), minutes=DEADMAN_MINUTES, wait_s=0, also=()):
    """Hold, for a host's step that installs `library` (its writes and its installer), every active timer whose service runs a file naming
    `library` - read from the host's unit list, never a hand list. A dead-man (transient timer `unit`) starts them all again after `minutes`
    if this ship dies. Prints `HELD <timer>...` (possibly none) or FAILED (dead-man not armed: nothing was stopped, the ship goes on unheld).
    A stopped timer does not stop a run that has begun: before it answers the script waits up to `wait_s` for the services of the held timers (and those
    named in `also`: the dispatch service, whose timer the ship stops itself) that are active or activating, so no run is still importing when the first
    file is written (2026-11-19 19:15, rig-autodispatch: ModuleNotFoundError on a ship whose installer had failed)."""
    return ("L=%s\nU=%s\nSKIP=%s\nheld=\n"
            "settle() {\n"
            "  units=\"%s\"; for t in $held; do units=\"$units $(systemctl show -p Unit --value \"$t\" 2>/dev/null)\"; done\n"
            "  end=$(( $(date +%%s) + %d ))\n"
            "  for u in $units; do\n"
            "    while case \"$(systemctl is-active \"$u\" 2>/dev/null)\" in active|activating|reloading) true;; *) false;; esac; do\n"
            "      [ \"$(date +%%s)\" -lt \"$end\" ] || break; sleep 2\n"
            "    done\n"
            "  done\n"
            "}\n"
            "for t in $(systemctl list-units --type=timer --state=active --no-legend --plain 2>/dev/null | awk '{print $1}'); do\n"
            "  case \" $SKIP \" in *\" $t \"*) continue;; esac\n"
            "  case \"$t\" in rig-ship-*) continue;; esac\n"
            "  s=$(systemctl show -p Unit --value \"$t\" 2>/dev/null); [ -n \"$s\" ] || continue\n"
            "  for f in $(systemctl show -p ExecStart --value \"$s\" 2>/dev/null | grep -o '/[^ ;]*' | sort -u); do\n"
            "    if [ -f \"$f\" ] && grep -Iqs -e \"$L\" \"$f\"; then held=\"$held $t\"; break; fi\n"
            "  done\n"
            "done\n"
            "[ -n \"$held\" ] || { settle; echo HELD; exit 0; }\n"
            "systemd-run --quiet --on-active=%dmin --unit=\"$U\" systemctl start $held || { echo 'FAILED hold dead-man not armed'; exit 1; }\n"
            "systemctl stop $held; settle; echo \"HELD$held\"\n") % (shlex.quote(library), shlex.quote(unit), shlex.quote(" ".join(skip)),
                                                                   " ".join(also), int(wait_s), int(minutes))


def script_library_probe(library, sha):
    """After a failed library installer: prints LIBRARY-NEW when the host's `library` link already points at the release of `sha` (the installer's
    swap is its one atomic step: it failed after it, the host runs the new release whole) or LIBRARY-OLD (it failed before it: the old one is live)."""
    return ("t=$(readlink /usr/local/lib/free-llm/%s 2>/dev/null)\n"
            "case \"$t\" in *%s*) echo LIBRARY-NEW;; *) echo LIBRARY-OLD;; esac\n") % (re.sub(r"[^a-z0-9]", "", library.lower()), re.sub(r"[^0-9a-f]", "", sha[:12]))


def script_timers_release(timers, unit):
    """Start the held timers again; only when every one is active cancel the hold's dead-man. Prints RELEASED or `FAILED start <timer>...`."""
    return ("U=%s\nT=%s\n"
            "systemctl start $T 2>/dev/null; bad=\n"
            "for t in $T; do [ \"$(systemctl is-active \"$t\")\" = active ] || bad=\"$bad $t\"; done\n"
            "if [ -z \"$bad\" ]; then systemctl stop \"$U.timer\" 2>/dev/null; systemctl reset-failed \"$U.service\" 2>/dev/null; echo RELEASED\n"
            "else echo \"FAILED start$bad\"; exit 1; fi\n") % (shlex.quote(unit), shlex.quote(" ".join(timers)))


def parse_held(out):
    """The timers a hold script stopped -> list, or None when it held nothing because it failed."""
    line = next((ln for ln in out.splitlines() if ln.startswith(("HELD", "FAILED"))), "")
    return line.split()[1:] if line.startswith("HELD") else None


# ---- the rollback commit ------------------------------------------------------------------------------------

ROLLBACK_SUBJECT = "rig-ship rollback: the tree of installed on top of the failed ship %s"


def build_rollback_commit(git, failed, installed):
    """A commit whose TREE is `installed`'s and whose PARENT is the failed sha, so shipping it with `--from <failed sha>` diffs the
    failed ship's state back to the installed one - every file of the failed ship (not just the tip commit of a branch), the rows its
    table added, the files it created (those are deletions: see created_targets). `git(*args)` runs git in the repo -> stdout text,
    or raises. Creates a commit object only: no branch, no ref moves. -> the new sha."""
    tree = git("rev-parse", "--verify", installed + "^{tree}").strip()
    msg = (ROLLBACK_SUBJECT % failed[:8]) + "\n\nTree of installed %s, parent %s. Ship with: rig/rig-ship <this sha> --from %s\n" % (installed[:12], failed[:12], failed)
    return git("-c", "user.name=rig-ship", "-c", "user.email=rig-ship@localhost", "commit-tree", tree, "-p", failed, "-m", msg).strip()
