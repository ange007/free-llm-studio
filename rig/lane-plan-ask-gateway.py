#!/usr/bin/env python3
"""Install the lane plan-ask watcher on the gateway (LXC 104) - the gateway end of F5, the lane auto-react
(docs/plans/PLAN-fl-orchestrate-integration.md).

The panel host (109) records a sustained gateway hold as plan-ask.json and litellm-usage-push carries it to
/etc/litellm/ here every 15 minutes. This installs the watcher that turns a fresh, unseen ask into the plan run
the panel asked for - `gateway_store.request_plan()`, the one door for a plan run:

  /usr/local/bin/lane-plan-ask            the watcher (the tool this script installs)
  /etc/systemd/system/lane-plan-ask.service
  /etc/systemd/system/lane-plan-ask.timer

All three are NEW files; a file at neither its 'to' md5 (already installed) nor absent stops the install, nothing
written. Writes only with --apply. On a real host the units are daemon-reloaded and the timer enabled after the
files land. `--rollback --apply` disables the timer and removes the files this script created. Nothing is
restarted and no lane, no providers.yaml and no config.yaml is written: the studio only asks, the planner acts
(I5).

Usage:  python3 this.py [--source-dir DIR] [--root DIR]            dry run
        python3 this.py [--source-dir DIR] [--root DIR] --apply
        python3 this.py --rollback [--root DIR] [--apply]
"""
import argparse
import ast
import hashlib
import os
import shutil
import subprocess
import sys

SLUG = "lane-plan-ask-gateway"
ABSENT = "absent"
L = "devtools-stacks/litellm/"
TIMER = "lane-plan-ask.timer"
# (repo file, live path, 'from' md5 = the live file now (None: a new file), 'to' md5 = the repo's file, mode)
ORDER = [
    (L + "lane-plan-ask", "/usr/local/bin/lane-plan-ask", ABSENT, "8cdb44d88ffb7e2d7d1c62e5ee416fb1", 0o755),
    (L + "lane-plan-ask.service", "/etc/systemd/system/lane-plan-ask.service", ABSENT, "821f25d3b50f9a7635e4a8a48898dd2e", 0o644),
    (L + "lane-plan-ask.timer", "/etc/systemd/system/lane-plan-ask.timer", ABSENT, "0e316bd964283b4c9ee1fc2946df9d24", 0o644),
]
STEPS = """
Installed. As root on the gateway (the timer is already running):
  1. lane-plan-ask --check                  want: "no ask at /etc/litellm/plan-ask.json - nothing to do" (there is none yet)
  2. systemctl status %s                   want: the unit fired, exit 0, the line above in the journal
  3. the plan-ask.json from the panel arrives with the next litellm-usage-push cycle (every 15 min); on the next
     timer tick the watcher asks the planner for a run and the journal carries "the plan run answered rc=0".
Rollback:  python3 this.py --rollback --apply
""" % TIMER


def md5(path):
    with open(path, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def say(text):
    print(text)


def plan(source, root):
    """`[(repo, src, live, state, mode, to)]` with state `new` | `current`; raises SystemExit on a file nobody planned for."""
    rows, bad = [], []
    for repo, live, old, new, mode in ORDER:
        src, target = os.path.join(source, repo), root + live
        if not os.path.isfile(src):
            bad.append("%s: the source file is missing" % repo)
            continue
        if new.startswith("TO_"):
            bad.append("%s: the script still holds the placeholder 'to' md5" % repo)
            continue
        if md5(src) != new:
            bad.append("%s: the source is not the 'to' md5 %s (the repo file changed: re-measure it)" % (repo, new))
            continue
        have = md5(target) if os.path.isfile(target) else None
        if have == new:
            state = "current"
        elif have is None:
            state = "new"
        else:
            bad.append("%s: the live file is not absent or the installed md5 (it is %s)" % (live, have))
            continue
        rows.append((repo, src, target, state, mode, new))
    if bad:
        for line in bad:
            say("  STOP " + line)
        raise SystemExit(2)
    for repo, src, _t, _s, _m, _n in rows:
        if not repo.endswith((".service", ".timer")):
            with open(src, encoding="utf-8") as handle:
                ast.parse(handle.read(), repo)                  # compile the tool before anything is written
    return rows


def write(src, target, mode):
    backup = target + ".bak-" + SLUG
    if os.path.isfile(target) and not os.path.exists(backup):
        shutil.copy2(target, backup)                              # the FIRST backup is kept
    temporary = target + ".tmp-" + SLUG
    shutil.copyfile(src, temporary)
    os.chmod(temporary, mode)
    os.replace(temporary, target)


def systemd(*argv):
    done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    say("  %s: %s" % (" ".join(argv), "ok" if done.returncode == 0 else "FAILED " + done.stdout.strip()))
    return done.returncode == 0


def install(source, root, apply, real_host):
    rows = plan(source, root)
    todo = [row for row in rows if row[3] == "new"]
    for _repo, _s, target, state, _m, to in rows:
        say("  %-8s %s (to %s)" % (state, target, to[:8]))
    if not todo:
        say("already installed" + ("; the timer is enabled by the first run" if real_host else ""))
        return 0
    if not apply:
        say("dry run: %d file(s) would be written%s; --apply writes them" % (
            len(todo), " and the timer would be enabled" if real_host else ""))
        return 0
    wrote_units = False
    for _repo, src, target, _state, mode, _to in todo:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        write(src, target, mode)
        say("  written %s" % target)
        wrote_units = wrote_units or target.endswith((".service", ".timer"))
    if real_host:
        ok = True
        if wrote_units:
            ok = systemd("systemctl", "daemon-reload") and ok
        ok = systemd("systemctl", "enable", "--now", TIMER) and ok
        if not ok:
            say("the files are written, but a systemd step failed - finish it by hand")
            return 1
    say(STEPS)
    return 0


def rollback(root, apply, real_host):
    if real_host:
        say("  %s: %s" % ("systemctl disable --now " + TIMER, "" if apply else "would run"))
        if apply:
            ok = systemd("systemctl", "disable", "--now", TIMER)
            ok = systemd("systemctl", "daemon-reload") and ok
            if not ok:
                say("the files are removed where they were there, but a systemd step failed - finish it by hand")
                return 1
    done = 0
    for _repo, live, _old, _new, _mode in ORDER:
        target = root + live
        if os.path.isfile(target):
            say("  %s %s" % ("remove" if apply else "would remove", live))
            if apply:
                os.remove(target)
            done += 1
        else:
            say("  %s: not there, nothing to undo" % live)
    if not apply:
        say("dry run: --apply removes %d file(s)" % done)
    else:
        say("Rolled back. The carried plan-ask.json and the seen state in /var/lib/litellm are inert without the unit; remove them by hand if you like.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--rollback", action="store_true")
    parser.add_argument("--root", default="")
    parser.add_argument("--source-dir", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    args = parser.parse_args(argv)
    real_host = args.root == ""
    if args.rollback:
        return rollback(args.root, args.apply, real_host)
    return install(args.source_dir, args.root, args.apply, real_host)


if __name__ == "__main__":
    sys.exit(main())
