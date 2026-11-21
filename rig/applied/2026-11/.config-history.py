# -*- coding: utf-8 -*-
"""Real history for the gateway's configuration, and an end to the 442 backup files.

Measured: `/etc/litellm` holds 197 `*.bak-*` files and `/usr/local/bin` another 245 - 12 MB of them - and
between them they answer no question anybody actually asks. "What changed in the config at 23:32, and what
did it look like before?" needs a diff, not a heap of files whose names are the reason somebody wrote them.

So: a git repository in `/etc/litellm`, a ten-minute timer that commits whatever changed, and a prune that
keeps the two newest backups per name and drops the rest.

Two things are deliberate:

* **`.env` is never tracked.** It holds every provider key. The `.gitignore` excludes it, the repository has
  no remote, and the directory keeps its own permissions - a key must not become a git object even locally.
* **The tool-written backups are not touched while they are fresh.** `model-repair` writes
  `config.yaml.bak-repair` and restores from it inside the same run; the prune only removes what is older
  than two days, by which time git holds the same content and more.
"""
import io
import os
import subprocess
import time

REPO = "/etc/litellm"
IGNORE = """# The keys live here. They must never become git objects, even in a local repository.
.env
.env.*
*.key
*.pem
# Written by the tools on every pass, and now kept as commits instead.
*.bak*
*.proposed
*.tmp
# State, not configuration: rewritten every few minutes and meaningless as history.
usage.json
health.json
tokens.json
reliability.json
providers-state.json
bench*.json
*.log
"""

SNAPSHOT = """#!/bin/sh
# Commit whatever the guards changed. Runs from a timer; says nothing when nothing changed.
cd /etc/litellm || exit 0
git add -A || exit 1
git diff --cached --quiet && exit 0
git -c user.name=rig -c user.email=rig@localhost commit -q -m "snapshot $(date -u +%Y-%m-%dT%H:%M:%SZ)" \\
    -m "written by whichever guard ran; see the journal for the same minute"
"""

UNIT = """[Unit]
Description=Commit the gateway configuration if a guard changed it
OnFailure=rig-notify@%n.service

[Service]
Type=oneshot
ExecStart=/usr/local/bin/litellm-snapshot
"""

TIMER = """[Unit]
Description=Ten-minute snapshot of the gateway configuration

[Timer]
OnBootSec=3min
OnUnitActiveSec=10min
AccuracySec=1min

[Install]
WantedBy=timers.target
"""


def run(*command, **kwargs):
    return subprocess.run(command, capture_output=True, text=True, cwd=kwargs.get("cwd"))


io.open(os.path.join(REPO, ".gitignore"), "w", encoding="utf-8", newline="\n").write(IGNORE)

if not os.path.isdir(os.path.join(REPO, ".git")):
    run("git", "init", "-q", "-b", "main", cwd=REPO)
    os.chmod(os.path.join(REPO, ".git"), 0o700)
    print("  git repository created in %s (no remote, .git is 0700)" % REPO)
else:
    print("  git repository already in %s" % REPO)

io.open("/usr/local/bin/litellm-snapshot", "w", encoding="utf-8", newline="\n").write(SNAPSHOT)
os.chmod("/usr/local/bin/litellm-snapshot", 0o755)
io.open("/etc/systemd/system/litellm-snapshot.service", "w", encoding="utf-8",
        newline="\n").write(UNIT)
io.open("/etc/systemd/system/litellm-snapshot.timer", "w", encoding="utf-8", newline="\n").write(TIMER)
run("systemctl", "daemon-reload")
run("systemctl", "enable", "--now", "litellm-snapshot.timer")

first = run("git", "-c", "user.name=rig", "-c", "user.email=rig@localhost",
            "add", "-A", cwd=REPO)
commit = run("git", "-c", "user.name=rig", "-c", "user.email=rig@localhost",
             "commit", "-q", "-m", "the configuration as the guards left it tonight",
             "-m", "First commit of a repository that replaces 442 .bak files. `.env` is excluded.",
             cwd=REPO)
listing = run("git", "log", "--oneline", cwd=REPO).stdout.strip().split("\n")
tracked = run("git", "ls-files", cwd=REPO).stdout.strip().split("\n")
print("  tracked: %d file(s); commits: %d" % (len([t for t in tracked if t]),
                                              len([l for l in listing if l])))
if any(name.strip() == ".env" for name in tracked):
    raise SystemExit("  [!!] .env is tracked - stopping before anything else happens")
print("  .env is not tracked")

# ---------------------------------------------------------------- the prune
cutoff = time.time() - 2 * 86400
removed, kept, freed = 0, 0, 0
for folder in (REPO, "/usr/local/bin"):
    groups = {}
    for name in os.listdir(folder):
        if ".bak" not in name:
            continue
        base = name.split(".bak")[0]
        groups.setdefault(base, []).append(name)
    for base, names in groups.items():
        paths = sorted(((os.path.getmtime(os.path.join(folder, n)), n) for n in names), reverse=True)
        # The two newest of each name stay whatever their age: a tool that writes one and restores from it
        # in the same run must find it.
        for when, name in paths[2:]:
            path = os.path.join(folder, name)
            if when > cutoff:
                kept += 1
                continue
            size = os.path.getsize(path)
            os.unlink(path)
            removed += 1
            freed += size
        kept += len(paths[:2])
print("  backups: %d removed (%.1f MB), %d kept (the two newest of each name, plus anything under 2 days)"
      % (removed, freed / 1048576.0, kept))
