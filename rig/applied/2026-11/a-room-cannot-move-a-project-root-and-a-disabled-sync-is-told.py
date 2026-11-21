#!/usr/bin/env python3
"""Install the project-root guard (LXC 109) and the disabled-sync alert (VM 105) from this repo.

Incident 2026-10-05: a room renamed a top-level project directory; Docker made an empty one in its
place, the cloud sync disabled itself, nothing noticed for ~37 h.

Run it ON the host it is for, from a checkout of this repo (the files are copied byte for byte from
the repo, never regenerated):

  LXC 109 (canvas hooks):  installs deny-project-root-ops.py, the patched deny-shared-checkout-writes.py
                           and hooks-dispatch.py into /root/.openhands-canvas/hooks/
  (the MEGA-only sync alert this script once installed on VM 105 was replaced by projects-root-watch)

Which one applies is decided by which target directory exists; both may.

  python3 rig/a-room-cannot-move-a-project-root-and-a-disabled-sync-is-told.py            # dry run (default)
  python3 rig/a-room-cannot-move-a-project-root-and-a-disabled-sync-is-told.py --apply
  python3 rig/a-room-cannot-move-a-project-root-and-a-disabled-sync-is-told.py --rollback

--apply keeps `<file>.bak-project-root-ops` (the first-ever original, never overwritten) beside each
file it replaces; --rollback restores those and removes files that did not exist before. Running a
guard needs no restart: the dispatcher loads the guards per call. Not done here, by design: the
compose change for the app stacks (devtools-stacks/app-stacks/*/docker-compose.yml) - it takes effect
only when the stack is recreated, which is the owner's decision.
"""
import hashlib
import os
import shutil
import sys

REPO = os.environ.get("REPO_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS_DIR = os.environ.get("HOOKS_DIR", "/root/.openhands-canvas/hooks")
BIN_DIR = os.environ.get("BIN_DIR", "/usr/local/bin")
SUFFIX = ".bak-project-root-ops"
NEW_MARK = SUFFIX + "-absent"          # a marker file: the target did not exist before this ran

CW = os.path.join(REPO, "devtools-stacks", "canvas-workspace")
PLAN = [
    (HOOKS_DIR, os.path.join(CW, "deny-project-root-ops.py"), "deny-project-root-ops.py", 0o755),
    (HOOKS_DIR, os.path.join(CW, "deny-shared-checkout-writes.py"), "deny-shared-checkout-writes.py", 0o755),
    (HOOKS_DIR, os.path.join(CW, "hooks-dispatch.py"), "hooks-dispatch.py", 0o755),
]


def md5(path):
    with open(path, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def targets():
    for directory, source, name, mode in PLAN:
        if os.path.isdir(directory):
            yield source, os.path.join(directory, name), mode


def apply(dry):
    done = 0
    for source, target, mode in targets():
        if not os.path.isfile(source):
            sys.exit("FAIL: %s is not in the repo checkout" % source)
        same = os.path.isfile(target) and md5(source) == md5(target)
        print("  %s %s  (repo md5 %s)" % ("=" if same else "->", target, md5(source)))
        if same or dry:
            continue
        if os.path.isfile(target):
            if not os.path.exists(target + SUFFIX):
                shutil.copy2(target, target + SUFFIX)
        else:
            open(target + NEW_MARK, "w").close()
        tmp = target + ".tmp-project-root-ops"
        shutil.copyfile(source, tmp)
        os.chmod(tmp, mode)
        os.replace(tmp, target)
        done += 1
    if dry:
        print("dry run - nothing written; --apply to install")
    else:
        for _source, target, _mode in targets():
            print("  %s md5 %s" % (target, md5(target)))
        print("installed %d file(s)" % done)


def rollback():
    for _source, target, _mode in targets():
        if os.path.exists(target + SUFFIX):
            os.replace(target + SUFFIX, target)
            print("  restored %s (md5 %s)" % (target, md5(target)))
        elif os.path.exists(target + NEW_MARK):
            if os.path.exists(target):
                os.remove(target)
            print("  removed %s (it did not exist before)" % target)
        else:
            print("  nothing to roll back for %s" % target)
            continue
        if os.path.exists(target + NEW_MARK):
            os.remove(target + NEW_MARK)


def main():
    args = sys.argv[1:]
    if "--rollback" in args:
        rollback()
    else:
        apply(dry="--apply" not in args)


if __name__ == "__main__":
    main()
