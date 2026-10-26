#!/usr/bin/env python3
"""Install the room-floor and churn changes on devtools (LXC 109): four files, each only from the md5 it was
measured on, a .bak-<slug> beside each, and --rollback.

Measured 2026-10-06 (spend log on 104 + the conversations on 109, 48-72 h): rooms of panel tasks built from a
worker profile pay 12-19k tokens before work; 13 of 14 recent pie-js rooms were heirs (fix rounds) of a task room
made before the worker profiles existed, copied its `default` profile, and paid 40-43k (67 tool schemas, six
keyword skills) against a 45k condenser trigger - so they condensed every 8-15 actions. What lands here:

  hooks/dedupe-reads.py   the second unchanged read of a file is refused with a pointer, when the event log shows
                          no condensation since the first; a read after a condensation is free
  01-workspace.md.tmpl    rule 11 says "second" (the live skill is rendered from it: run oh-workspace-skill)
  rig-tools/canvas_ui_tool.py   the condenser's summary prompt asks for FILES_READ and COMMANDS_RUN
                          (agent-canvas must be RECREATED to import it)
  canvas-agent-profiles   profiles with the whole tool set get a condenser trigger 25000 above the settings'
                          (run it afterwards; it rewrites default/backend/frontend/lite)

Not installed by this script, because it has its own installer: `rigcore/dispatch.py` (heir_profile, the same
trigger for rooms built from the settings) - `devtools-stacks/rig-core/install --ref <sha> ...`, then restart the
studio-bridge bridge.

    python3 room-floor-and-churn-devtools.py [--repo DIR]             check, change nothing (default)
    python3 room-floor-and-churn-devtools.py [--repo DIR] --apply     write
    python3 room-floor-and-churn-devtools.py --rollback [--apply]     put the .bak-<slug> copies back
"""
import argparse
import hashlib
import os
import shutil
import sys
import tempfile

SLUG = "room-floor"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (repo path, live path, md5 the live file must have now, mode when the file is new)
FILES = [
    ("devtools-stacks/canvas-workspace/dedupe-reads.py", "/root/.openhands-canvas/hooks/dedupe-reads.py",
     "c83c3a030b10d0bc84b3662f8aca95cb", 0o755),
    ("devtools-stacks/oh-skills/01-workspace.md.tmpl", "/usr/local/share/oh-skills/01-workspace.md.tmpl",
     "3c466a770c56c845c8dd8393fdcd83bd", 0o644),
    ("devtools-stacks/canvas-workspace/rig-tools/canvas_ui_tool.py",
     "/root/canvas-workspace/rig-tools/canvas_ui_tool.py", "8294e9302ce9bc7dc31912469ee8ca2b", 0o644),
    ("devtools-stacks/host-scripts/canvas-agent-profiles", "/usr/local/bin/canvas-agent-profiles",
     "82407fb4724f0060d9d359ec6a998302", 0o755),
]


def md5(data):
    return hashlib.md5(data).hexdigest()


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


def write(path, data):
    """Same directory, the old mode kept, os.replace; a .bak-<slug> of what was there, once."""
    mode = os.stat(path).st_mode & 0o7777
    bak = path + ".bak-" + SLUG
    if not os.path.exists(bak):
        shutil.copy2(path, bak)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".")
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def install(repo, apply):
    rc = 0
    for repo_rel, live, before, _mode in FILES:
        want = read(os.path.join(repo, repo_rel))
        if not os.path.exists(live):
            print("[!!] %s: not there - nothing to replace, not written" % live)
            rc = 1
            continue
        have = read(live)
        if have == want:
            print("[ok] %s: already installed (md5 %s)" % (live, md5(want)[:8]))
        elif md5(have) != before:
            print("[!!] %s: live md5 %s is neither the expected %s nor the new %s - drift, not written"
                  % (live, md5(have)[:8], before[:8], md5(want)[:8]))
            rc = 1
        elif not apply:
            print("[ ? ] %s: would change, md5 %s -> %s" % (live, before[:8], md5(want)[:8]))
        else:
            write(live, want)
            print("[->] %s: md5 %s -> %s (backup %s.bak-%s)" % (live, before[:8], md5(read(live))[:8], live, SLUG))
    return rc


def rollback(repo, apply):
    rc = 0
    for repo_rel, live, before, _mode in FILES:
        bak = live + ".bak-" + SLUG
        if not os.path.exists(bak):
            print("[--] %s: no backup, nothing to roll back" % live)
            continue
        if md5(read(bak)) != before:
            print("[!!] %s: the backup is not the md5 this install expected (%s), not restored" % (bak, md5(read(bak))[:8]))
            rc = 1
            continue
        if md5(read(live)) == before:
            print("[ok] %s: already the old copy" % live)
        elif md5(read(live)) != md5(read(os.path.join(repo, repo_rel))):
            print("[!!] %s: live is neither the old nor the installed copy - changed since, not restored" % live)
            rc = 1
        elif not apply:
            print("[ ? ] %s: would restore the old copy (md5 %s)" % (live, before[:8]))
        else:
            write(live, read(bak))
            print("[->] %s: restored, md5 %s" % (live, md5(read(live))[:8]))
    return rc


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default=HERE)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    rc = (rollback if args.rollback else install)(args.repo, args.apply)
    if not args.apply:
        print("(dry run - nothing written; add --apply)")
    elif not args.rollback and rc == 0:
        print("next: oh-workspace-skill; canvas-agent-profiles; recreate agent-canvas (the owner's call while rooms "
              "run); rig-core install + restart the bridge")
    return rc


if __name__ == "__main__":
    sys.exit(main())
