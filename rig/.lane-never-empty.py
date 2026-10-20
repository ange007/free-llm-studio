#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Install the refusal that stops a lane being written out of existence (gateway 192.168.1.162).

The measurements this is justified by, all from 2026-09-21 on the gateway (host clock EEST):

* `LiteLLM_SpendLogs` holds four calls to model `review` refused with
  `ProxyModelNotFoundError: Invalid model name passed in model=review` at 16:55:05, 17:05:09, 17:15:26 and
  17:25:38 UTC (19:55-20:25 EEST), every one carrying key alias `oh-telegram-1785886085`. That key's
  `models` column is empty - every model group - so this was not a permission. Two reviewer rooms died on
  them, permanently, on the first error.
* the journal carries the same refusal the same day for `code` (19:04:30), `reasoning` (19:22:24,
  20:07:24), `ministral8` (19:34:53), `ministral` (19:35:40) and `fast` (19:38:12): not one lane, a class.
* `model-repair` printed at 19:38:12 `reasoning BAD 0.0s Invalid model name` and then
  `not a regression: the proxy did not answer, so reasoning was not asked` - the repair tool sees the
  condition and declines to act on it, so nothing rolls the config back.
* `policy-drift`, which `litellm-reload` runs after every restart, cannot see this state at all: every
  check it makes walks the deployments the config holds, and a lane with no row is a row it never visits.
* `policy-drift` printed 20, 21 and 22 divergences of the form "`opencode-go` is routed as `<lane>` but is
  not in `enabled`" on the 19:28, 20:58, 21:28 and 21:58 runs. All false: `model-plan` plans from
  `enabled | {p for p, on in paid.items() if on}` and `opencode-go` is enabled by `paid: opencode-go:
  true`. The one true line in those lists ("denied `minimax-m3` is still routed as `reasoning-paid-value`")
  was printed underneath 21 false ones, every 30 minutes.

The mechanism, in `model-plan`, the only writer of `/etc/litellm/config.yaml`:

    entries = [e for e in (cfg.get("model_list") or []) if not ours(e.get("model_name"))]
    for alias, picked in plan.items():
        if not picked:
            continue                  # the lane's rows are already gone and nothing replaces them

  guarded only by `if not planned: return 1`, which needs *every* lane to be empty. The per-lane question
  ("does every tier still have something to route to?") is asked, but under `--check`, which returns before
  it can write anything - so the path that actually writes never asked it.

What this installs:
  * model-plan       refuse to serialise a config in which a lane the live config serves would have no
                     deployment: say so, notify, exit 1, leave the live config and the proxy untouched;
  * policy-drift     see a lane with zero deployments, and compute `enabled` the way the planner does;
  * model-daily-cap
    model-repair     let a `[!!]` line through the stdout filters of the two tools that call the planner,
                     so a refusal is not swallowed before it reaches the journal.

Idempotent: a file whose md5 already equals its repo copy is left alone.

    rig/.lane-never-empty.py              install
    rig/.lane-never-empty.py --check      say what would change, change nothing
"""
import argparse
import ast
import hashlib
import io
import os
import subprocess
import sys

SLUG = "lane-never-empty"
HOST = "root@192.168.1.162"
KEY = os.path.expanduser("~/.ssh/id_ed25519")
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "-i", KEY, HOST]
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "devtools-stacks", "litellm"))

# repo file -> (live path, a string present in the patched copy and in no earlier one)
FILES = [
    ("model-plan", "/usr/local/bin/model-plan",
     "refusing to write: %d lane(s) would be left with no deployment at all"),
    ("policy-drift", "/usr/local/bin/policy-drift",
     "has no deployment at all - the alias does not exist"),
    ("model-daily-cap", "/usr/local/bin/model-daily-cap", 'or "[!!]" in line'),
    ("model-repair", "/usr/local/bin/model-repair", 'or "[!!]" in l'),
]

# Written on the gateway and run there: a loop with variables in it does not survive being quoted into
# `ssh` from a Windows shell, so it is a file. It parses each candidate before it moves it, keeps the
# mode, and leaves a backup that is taken once and never overwritten by a re-run.
INSTALLER = r"""#!/bin/bash
set -u
slug="$1"; shift
rc=0
for live in "$@"; do
  new="$live.new-$slug"
  bak="$live.bak-$slug"
  if [ ! -f "$new" ]; then echo "[!!] $new is missing"; rc=1; continue; fi
  if ! python3 -c "import ast,io,sys; ast.parse(io.open(sys.argv[1],encoding='utf-8').read())" "$new"; then
    echo "[!!] $new does not parse - $live left alone"; rm -f "$new"; rc=1; continue
  fi
  [ -f "$bak" ] || cp -a "$live" "$bak"
  mode=$(stat -c %a "$live")
  chmod "$mode" "$new"
  mv "$new" "$live"
  echo "installed $live (mode $mode, backup $bak)"
done
exit $rc
"""

REPORTER = r"""#!/bin/bash
set -u
slug="$1"; shift
for live in "$@"; do
  bak="$live.bak-$slug"
  if cmp -s "$live" "$bak"; then differs=same; else differs=different; fi
  printf '%s md5=%s vs-backup=%s mode=%s\n' "$live" "$(md5sum "$live" | cut -d' ' -f1)" "$differs" "$(stat -c %a "$live")"
done
"""


def run(argv):
    return subprocess.run(argv, capture_output=True, text=True)


def scp(local, remote_path):
    return run(["scp", "-q", "-o", "BatchMode=yes", "-i", KEY, local, "%s:%s" % (HOST, remote_path)])


def md5_of(path):
    return hashlib.md5(io.open(path, "rb").read()).hexdigest()


def remote_md5(paths):
    """md5 of each live file, by name. One call, no loop in a quoted string."""
    out = run(SSH + ["md5sum " + " ".join(paths)])
    found = {}
    for line in (out.stdout or "").splitlines():
        parts = line.split()
        if len(parts) == 2:
            found[parts[1]] = parts[0]
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="say what would change, change nothing")
    args = ap.parse_args()

    # 1. Every repo copy parses, and carries the change, before anything leaves this machine.
    for name, _live, marker in FILES:
        path = os.path.join(REPO, name)
        source = io.open(path, encoding="utf-8").read()
        try:
            ast.parse(source)
        except SyntaxError as error:
            print("[!!] %s does not parse: %s" % (path, error))
            return 1
        if marker not in source:
            print("[!!] the repo copy of %s does not carry the change - nothing to install" % name)
            return 1
        print("  parsed and carries the change: %s (%d bytes)" % (name, len(source)))

    live_paths = [live for _n, live, _m in FILES]
    before = remote_md5(live_paths)
    todo = [(n, live) for n, live, _m in FILES if before.get(live) != md5_of(os.path.join(REPO, n))]
    same = [live for _n, live, _m in FILES if live not in [t[1] for t in todo]]
    for live in same:
        print("  already installed: %s" % live)

    if args.check:
        for name, live in todo:
            print("  would install %s -> %s" % (name, live))
        print("\n%d file(s) would change, %d already carry it" % (len(todo), len(same)))
        return 0

    if todo:
        helper = os.path.join(HERE, ".%s.install.sh" % SLUG)
        io.open(helper, "w", encoding="utf-8", newline="\n").write(INSTALLER)
        if scp(helper, "/tmp/%s-install.sh" % SLUG).returncode:
            print("[!!] could not copy the installer to the gateway")
            return 1
        for name, live in todo:
            sent = scp(os.path.join(REPO, name), "%s.new-%s" % (live, SLUG))
            if sent.returncode:
                print("[!!] could not copy %s: %s" % (name, sent.stderr[:200]))
                return 1
        done = run(SSH + ["bash /tmp/%s-install.sh %s %s"
                          % (SLUG, SLUG, " ".join(live for _n, live in todo))])
        print((done.stdout or "").rstrip())
        if done.returncode:
            print("[!!] the install failed: %s" % (done.stderr or "")[:400])
            return 1
        os.remove(helper)

    # 2. The live file carries the change, and differs from the backup it was taken from.
    helper = os.path.join(HERE, ".%s.report.sh" % SLUG)
    io.open(helper, "w", encoding="utf-8", newline="\n").write(REPORTER)
    scp(helper, "/tmp/%s-report.sh" % SLUG)
    report = run(SSH + ["bash /tmp/%s-report.sh %s %s" % (SLUG, SLUG, " ".join(live_paths))])
    os.remove(helper)
    print("\n  post-install:")
    ok = True
    said = {}
    for line in (report.stdout or "").splitlines():
        bits = line.split()
        if len(bits) >= 3:
            said[bits[0]] = dict(part.split("=", 1) for part in bits[1:] if "=" in part)
    for name, live, _m in FILES:
        fact = said.get(live) or {}
        mine = md5_of(os.path.join(REPO, name))
        parity = fact.get("md5") == mine
        differs = fact.get("vs-backup") == "different"
        print("    %-22s parity with the repo: %-8s differs from the backup: %-9s mode %s"
              % (os.path.basename(live), "ok" if parity else "MISMATCH",
                 fact.get("vs-backup", "?"), fact.get("mode", "?")))
        if not parity or not differs:
            ok = False
    if not ok:
        print("[!!] at least one file did not take the change")
        return 1
    print("  every file matches its repo copy and differs from its .bak-%s" % SLUG)
    return 0


if __name__ == "__main__":
    sys.exit(main())
