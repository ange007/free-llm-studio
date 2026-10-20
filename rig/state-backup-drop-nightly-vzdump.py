#!/usr/bin/env python3
"""FINAL STEP of the state backup - run by the OPERATOR on the hypervisor, only after the first restore check has passed. Drops the nightly full vzdump job `rig-nightly`.

Owner decision, 2026-10-05: the nightly job `rig-nightly` (110, 104, 109, 105) backs up four guests, about 42 GB a night, into a pool it shares with the guests.
The state backup (restic, one repository per host, an encrypted copy on MEGA) replaces it. The weekly job `rig-weekly` (104, 109, 105, keep-last=1, no
bash_events) stays until the owner moves a guest to "no vzdump" after two passed restore drills. `home-nightly` (HA 100 and runtipi 101) is NOT touched: those two
guests have no other backup, and retiring that job needs its own task and plan.

NOTHING HERE RUNS BY ITSELF and nothing is installed by the other installers. Without --apply it only reports. With --apply it needs
--i-have-seen-the-restore-check-pass, and it refuses unless ALL of these hold:
  - a host has a `rig-backup verify` record (/var/lib/rig-backup/last-verify.json) that says ok, from the last 35 days (all four hosts)
  - the weekly job `rig-weekly` exists, its last run ended OK within 8 days, and every guest it covers has an archive from that run's time or later
  - `rig-backup check` on this host left /var/lib/rig-backup/last-check.json, under 35 days old and ok, with `owner_slots_ok` (every repository has the owner's
    passphrase slot) and `offsite_ok` (the off-site copy is whole, within budget and its upload to the cloud is proven)
  - every guest of a dropped job that neither `rig-weekly` nor a kept job covers has a recorded decision: either "rebuildable" (it holds nothing that cannot be
    rebuilt from the repository and its installers) or "manifest" (a rig-backup manifest now covers it). Record it with:
        python3 this.py --record-decision VMID --decision rebuildable --reason "text"

What --apply does, and what it leaves alone:
  - saves the dropped job's full definition to /var/lib/rig-backup/dropped-vzdump-jobs.json (0600), then `pvesh delete /cluster/backup/<id>`
  - writes the stale check's weekly limit as a drop-in, /etc/systemd/system/rig-backup-stale-check.service.d/weekly.conf: the guests of `rig-weekly`, 192 hours.
    Until now the check kept its nightly limit, because the nightly job still ran
  - deletes NO archive: the archives stay in /mnt/backup/dump until the owner removes them
  - rollback (`--rollback --apply`) recreates the job from the saved file and removes the drop-in

After it (by hand, once the owner has said which archives may go; never the archives of guests that only home-nightly covers):
    rm /mnt/backup/dump/vzdump-<kind>-<id>-*     # for a guest rig-weekly does not cover and the decision above says is rebuildable
    fstrim -v /mnt/backup ; for ct in <ids>; do pct fstrim $ct; done          # give the blocks back to the thin pool
    lvs --noheadings -o lv_name,data_percent pve/data                         # record the pool before and after

Usage:  python3 this.py                                   # report only
        python3 this.py --record-decision 110 --decision rebuildable --reason "..."
        python3 this.py --i-have-seen-the-restore-check-pass --apply
        python3 this.py --rollback --apply
"""
import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time

DROP = ["rig-nightly"]
KEEP = "rig-weekly"
SAVED = "/var/lib/rig-backup/dropped-vzdump-jobs.json"
MAX_AGE_DAYS = 35
WEEKLY_MAX_DAYS = 8
VERIFY_FILE = "/var/lib/rig-backup/last-verify.json"
CHECK_FILE = "/var/lib/rig-backup/last-check.json"
DECISIONS = "/var/lib/rig-backup/vzdump-drop-decisions.json"
JOB_STATE = "/var/lib/pve-manager/jobs/vzdump-%s.json"                 # what pvescheduler records of a job's last run
STALE_DROPIN = "/etc/systemd/system/rig-backup-stale-check.service.d/weekly.conf"
DROPIN = """# Written by rig/state-backup-drop-nightly-vzdump.py: the guests of the weekly job, and its limit (8 days). Removed by its --rollback.
[Service]
ExecStart=
ExecStart=/usr/local/bin/rig-backup-notify --check-stale --quiet --vmids %(vmids)s --max-age-hours %(hours)d
"""
# (name, command prefix that runs a command on that host; None = here)
HOSTS = [("hypervisor", None), ("gateway", ["pct", "exec", "104", "--"]), ("devtools", ["pct", "exec", "109", "--"]),
         ("apphost", ["qm", "guest", "exec", "105", "--"])]


def run(argv, **kw):
    return subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, **kw)


def jobs():
    done = run(["pvesh", "get", "/cluster/backup", "--output-format", "json"])
    if done.returncode != 0:
        sys.exit("cannot read /cluster/backup: " + done.stdout.strip()[-200:])
    return {j["id"]: j for j in json.loads(done.stdout)}


def read_record(prefix, path):
    """The JSON record at `path` on a host, or (None, why). A guest-agent exec wraps the output in JSON of its own: unwrapped here."""
    done = run((prefix or []) + ["cat", path])
    text = done.stdout
    try:
        outer = json.loads(text)
        if isinstance(outer, dict) and "exitcode" in outer:
            if outer.get("exitcode") != 0:
                return None, "no record"
            text = outer.get("out-data", "")
    except ValueError:
        pass
    if done.returncode != 0:
        return None, "no record"
    try:
        return json.loads(text), ""
    except ValueError:
        return None, "the record is not JSON"


def verify_state(prefix, now=None):
    """(ok, sentence) for one host's last restore check."""
    now = now or time.time()
    rec, why = read_record(prefix, VERIFY_FILE)
    if rec is None:
        return False, "no restore check record" if why == "no record" else "the restore check record is not JSON"
    age = (now - float(rec.get("at") or 0)) / 86400
    if not rec.get("ok"):
        return False, "the last restore check FAILED (%s)" % rec.get("date", "?")
    if age > MAX_AGE_DAYS:
        return False, "the last passed restore check is %d days old" % age
    return True, "restore check ok on %s" % rec.get("date", "?")


def check_state(now=None, path=None):
    """(ok, sentence) for this host's `rig-backup check`: the owner's passphrase slot in every repository, and the off-site upload."""
    now = now or time.time()
    rec, why = read_record(None, path or CHECK_FILE)
    if rec is None:
        return False, "no `rig-backup check` record (%s): run it on this host" % path
    age = (now - float(rec.get("at") or 0)) / 86400
    if age > MAX_AGE_DAYS:
        return False, "the last `rig-backup check` is %d days old" % age
    if not rec.get("ok"):
        return False, "the last `rig-backup check` found problems: %s" % "; ".join(rec.get("problems") or ["?"])[:200]
    if not rec.get("owner_slots_ok"):
        return False, "some repository has no owner passphrase slot (`rig-backup owner-key-command`)"
    if not rec.get("offsite_ok"):
        return False, "the off-site copy is not proven in the cloud: %s" % "; ".join(rec.get("problems") or ["?"])[:200]
    return True, "check ok on %s: owner slots in every repository, off-site upload proven" % rec.get("date", "?")


def vmids(job):
    return [v.strip() for v in str(job.get("vmid") or "").split(",") if v.strip()]


def archives(job):
    """{vmid: newest archive ctime} on the job's storage."""
    node = job.get("node") or socket.gethostname().split(".")[0]
    done = run(["pvesh", "get", "/nodes/%s/storage/%s/content" % (node, job.get("storage", "local")), "--content", "backup",
                "--output-format", "json"])
    if done.returncode != 0:
        return {}
    newest = {}
    for item in json.loads(done.stdout):
        v = str(item.get("vmid"))
        newest[v] = max(newest.get(v, 0), int(item.get("ctime") or 0))
    return newest


def weekly_state(job, now=None, state_file=None, archive_times=None):
    """(ok, sentences) for the weekly job: it ran OK in the last WEEKLY_MAX_DAYS, and each guest has an archive from that run on."""
    now = now or time.time()
    try:
        state_file = state_file or JOB_STATE
        with open(state_file % KEEP, encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        return False, ["%s has never run (no %s)" % (KEEP, state_file % KEEP)]
    m = re.match(r"UPID:[^:]*:[0-9A-Fa-f]+:[0-9A-Fa-f]+:([0-9A-Fa-f]+):", state.get("upid") or "")
    started = int(m.group(1), 16) if m else 0
    if state.get("msg") != "OK" or state.get("state") != "stopped":
        return False, ["the last run of %s did not end OK (%s)" % (KEEP, state.get("msg") or state.get("state"))]
    if now - started > WEEKLY_MAX_DAYS * 86400:
        return False, ["the last run of %s is %d days old" % (KEEP, (now - started) // 86400)]
    have = archives(job) if archive_times is None else archive_times
    missing = [v for v in vmids(job) if have.get(v, 0) < started - 3600]
    if missing:
        return False, ["no archive from the %s run (or later) for guest(s) %s" % (KEEP, ", ".join(missing))]
    return True, []


def needing_decision(have):
    """The guests a dropped job covers that neither the weekly job nor a job that stays covers."""
    covered = set(vmids(have.get(KEEP, {})))
    for jid, job in have.items():
        if jid not in DROP:
            covered |= set(vmids(job))
    return sorted({v for jid in DROP if jid in have for v in vmids(have[jid])} - covered, key=int)


def decisions(path=None):
    try:
        with open(path or DECISIONS, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def record_decision(vmid, decision, reason, path=None):
    path = path or DECISIONS
    book = decisions(path)
    book[str(vmid)] = {"decision": decision, "reason": reason, "date": time.strftime("%Y-%m-%d")}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(book, fh, indent=1)


def job_to_argv(job):
    """`pvesh create /cluster/backup` arguments that recreate a job as read from `pvesh get`. Only options `create` accepts: `type` and
    `next-run` are what `get` adds (tests/test_state_backup_installers.py checks every name against `pvesh usage /cluster/backup`)."""
    argv = ["pvesh", "create", "/cluster/backup"]
    for key, value in sorted(job.items()):
        if key in ("next-run", "type"):
            continue
        if isinstance(value, dict):                          # prune-backups
            value = ",".join("%s=%s" % kv for kv in sorted(value.items()))
        if isinstance(value, list):
            for item in value:
                argv += ["--" + key, str(item)]
        else:
            argv += ["--" + key, str(value)]
    return argv


def write_dropin(job, path=None):
    path = path or STALE_DROPIN
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(DROPIN % {"vmids": ",".join(vmids(job)), "hours": WEEKLY_MAX_DAYS * 24})
    run(["systemctl", "daemon-reload"])


def remove_dropin(path=None):
    path = path or STALE_DROPIN
    if os.path.exists(path):
        os.unlink(path)
        run(["systemctl", "daemon-reload"])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--rollback", action="store_true")
    ap.add_argument("--i-have-seen-the-restore-check-pass", action="store_true", dest="seen")
    ap.add_argument("--record-decision", metavar="VMID")
    ap.add_argument("--decision", choices=["rebuildable", "manifest"])
    ap.add_argument("--reason", default="")
    args = ap.parse_args()
    if args.record_decision:
        if not args.decision or not args.reason.strip():
            sys.exit("--record-decision needs --decision {rebuildable,manifest} and a --reason")
        record_decision(args.record_decision, args.decision, args.reason.strip())
        print("recorded: guest %s is %s (%s)" % (args.record_decision, args.decision, args.reason.strip()))
        return 0
    if args.rollback:
        if not os.path.exists(SAVED):
            sys.exit("no %s: nothing to restore" % SAVED)
        saved = json.load(open(SAVED))
        for job in saved:
            argv = job_to_argv(job)
            print(("recreate " if args.apply else "would recreate ") + job["id"])
            if args.apply:
                done = run(argv)
                if done.returncode != 0:
                    sys.exit("pvesh create failed: " + done.stdout.strip()[-300:])
        if args.apply:
            remove_dropin()
            print("stale check back to its nightly limit")
        return 0
    have = jobs()
    problems = []
    if KEEP not in have:
        problems.append("the weekly job %s does not exist: the guests would have no full copy" % KEEP)
    else:
        ok, why = weekly_state(have[KEEP])
        print("%-11s %s" % (KEEP, "ran OK, an archive per guest" if ok else why[0]))
        problems += [] if ok else why
    for name, prefix in HOSTS:
        ok, why = verify_state(prefix)
        print("%-11s %s" % (name, why))
        if not ok:
            problems.append("%s: %s" % (name, why))
    ok, why = check_state()
    print("%-11s %s" % ("check", why))
    if not ok:
        problems.append("check: " + why)
    book = decisions()
    for vmid in needing_decision(have):
        d = book.get(vmid)
        print("%-11s %s" % ("guest " + vmid, "%s (%s)" % (d["decision"], d["reason"]) if d else "NO DECISION: nothing backs this guest up once the job is gone"))
        if not d:
            problems.append("guest %s is in no weekly job and no manifest: record --record-decision %s --decision rebuildable|manifest --reason ..." % (vmid, vmid))
    present = [j for j in DROP if j in have]
    print("jobs to drop: %s" % (", ".join(present) or "none (already gone)"))
    if not args.apply:
        print("\n(report only: add --i-have-seen-the-restore-check-pass --apply)")
        return 1 if problems else 0
    if problems:
        for p in problems:
            print("REFUSED: " + p)
        return 1
    if not args.seen:
        sys.exit("REFUSED: add --i-have-seen-the-restore-check-pass once you have read the restore check results above")
    if present:
        os.makedirs(os.path.dirname(SAVED), exist_ok=True)
        fd = os.open(SAVED, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump([have[j] for j in present], fh, indent=1)
    for job in present:
        done = run(["pvesh", "delete", "/cluster/backup/" + job])
        print("%s: %s" % (job, "deleted" if done.returncode == 0 else "FAILED " + done.stdout.strip()[-200:]))
    write_dropin(have[KEEP])
    print("stale check: the guests of %s, %d hours (%s)" % (KEEP, WEEKLY_MAX_DAYS * 24, STALE_DROPIN))
    print("\nDone. No archive was deleted. Saved definitions: %s (`--rollback --apply` recreates the jobs)." % SAVED)
    return 0


if __name__ == "__main__":
    sys.exit(main())
