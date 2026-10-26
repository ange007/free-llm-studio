#!/usr/bin/env python3
"""Install the 2026-10-06 bridge/canvas review fixes on devtools (LXC 109): three files, each only from the md5 it
was measured on, a .bak-<slug> beside each, and --rollback.

  rig-tools/canvas_ui_tool.py   the condenser runs on RIG_CONDENSER_LANE; a revoked key is asked about once
                                (agent-canvas must be RECREATED to import it)
  agent-canvas/compose.yaml     RIG_CONDENSER_LANE=plan (same recreate: `docker compose up -d` in /opt/stacks/agent-canvas)
  review-server                 pick_recommended_attempt reads the recorded test run (restart review-server)

Not installed by this script, because it has its own installer: `rigcore/dispatch.py` (a switch_llm usage_id per
target) and `rigcore/review/reviewer.py` (a heir on the target lane when a switch cannot stick) -
`devtools-stacks/rig-core/install --ref <sha> ...`, then restart the studio-bridge bridge.

    python3 bridge-review-2026-10-06-fixes-devtools.py [--repo DIR]             check, change nothing (default)
    python3 bridge-review-2026-10-06-fixes-devtools.py [--repo DIR] --apply     write
    python3 bridge-review-2026-10-06-fixes-devtools.py --rollback [--apply]     put the .bak-<slug> copies back
"""
import argparse
import hashlib
import os
import shutil
import sys
import tempfile

SLUG = "review-2026-10-06"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (repo path, live path, md5 the live file must have now)
FILES = [
    ("devtools-stacks/canvas-workspace/rig-tools/canvas_ui_tool.py",
     "/root/canvas-workspace/rig-tools/canvas_ui_tool.py", "7e3d05add2ef0e14fb9a147af27bbbdc"),
    ("devtools-stacks/agent-canvas/compose.yaml", "/opt/stacks/agent-canvas/compose.yaml",
     "1b6c13b1b459102f4270b6c7ac50fbf3"),
    ("devtools-stacks/host-scripts/review-server", "/usr/local/bin/review-server",
     "0afc03b821116f18b9a0f4afbb7f14a5"),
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
    for repo_rel, live, before in FILES:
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
    for repo_rel, live, before in FILES:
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
        print("next: restart review-server; recreate agent-canvas (the owner's call while rooms run); "
              "rig-core install + restart the studio-bridge bridge")
    return rc


if __name__ == "__main__":
    sys.exit(main())
