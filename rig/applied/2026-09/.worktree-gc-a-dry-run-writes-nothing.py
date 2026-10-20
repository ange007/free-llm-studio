#!/usr/bin/env python3
"""`gc --dry-run` must not write the report file, because something downstream sends it.

THE MEASUREMENT (2026-09-21/22, while proving the cleanup):

  23:59:54 devtools sk-worktree-rooms[7300]:   told Telegram      <- 9 trees
  00:01:50 devtools sk-worktree-rooms[8210]:   told Telegram      <- 8 trees, the real ones

The owner was told twice. The first notice was produced by a `sk-worktree gc --dry-run`: the dry run
removed nothing, correctly, but still wrote `$ROOT/.kept-trees` - and `sk-worktree-rooms` on the
devtools host reads that file every five minutes and sends whatever is in it. So a run whose whole
purpose is to change nothing reached out and messaged a person, and named `2151c8b0/kontrl` among
the trees being kept, which the real pass then deleted a minute later.

A dry run may print. It may not leave state behind for another process to act on.

The report is printed to stdout instead, so `--dry-run` still shows exactly what would be reported.

Idempotent: the replacement is checked for already being in place.
"""

import hashlib
import os
import shutil
import subprocess
import sys

LIVE = os.environ.get("SK_WORKTREE_PATH", "/usr/local/bin/sk-worktree")
SLUG = "worktree-gc-a-dry-run-writes-nothing"
# Case-exact against NEW below. Got this wrong once: the marker read "a dry run..." while the text
# says "A dry run...", so the post-install assertion failed on an install that had in fact succeeded,
# and the next run could neither find the marker nor the anchor. The assertion earned its place.
MARK = "dry run leaves no state behind"

OLD = '''    {
      echo "asof=$(date +%s)"
      echo "host=$(hostname)"
      cat "$KEPT.new" 2>/dev/null
    } > "$KEPT"
'''

NEW = '''    # A dry run leaves no state behind for anyone else to act on. `sk-worktree-rooms` on the devtools
    # host reads $KEPT every five minutes and sends it to the owner, so writing it here would make a
    # run that changes nothing message a person - measured 2026-09-22, a dry run's report went out at
    # 23:59:54 naming a tree the real pass deleted at 00:01. Printing is what a dry run may do.
    if [ -n "$SK_GC_DRY_RUN" ]; then
      echo "--- would write $KEPT:"
      sed 's/^/    /' "$KEPT.new" 2>/dev/null
    else
      {
        echo "asof=$(date +%s)"
        echo "host=$(hostname)"
        cat "$KEPT.new" 2>/dev/null
      } > "$KEPT"
    fi
'''


def main():
    if not os.path.exists(LIVE):
        sys.exit("no %s here - run this on the application host (192.168.1.247)" % LIVE)
    original = open(LIVE, encoding="utf-8").read()
    if "rig-host-gc-can-finish" not in original:
        sys.exit("rig/.worktree-gc-can-finish.py has not been installed - this refines it, run it first")
    text = original

    if MARK in text:
        print("the change is already in %s - nothing to do" % LIVE)
        subprocess.run(["bash", "-n", LIVE], check=True)
        return

    if text.count(OLD) != 1:
        sys.exit("cannot place the guard: found %d matches, expected exactly 1" % text.count(OLD))
    text = text.replace(OLD, NEW, 1)
    print("  the dry-run guard on the report file: replaced")

    check = "/tmp/.sk-worktree-%s-check" % SLUG
    open(check, "w", encoding="utf-8").write(text)
    proof = subprocess.run(["bash", "-n", check], capture_output=True, text=True)
    if proof.returncode != 0:
        sys.exit("bash -n refused the patched script:\n%s" % proof.stderr)
    print("bash -n: the patched script parses")

    mode = os.stat(LIVE).st_mode
    backup = "%s.bak-%s" % (LIVE, SLUG)
    if not os.path.exists(backup):
        shutil.copy2(LIVE, backup)
        print("backup: %s" % backup)
    shutil.copy2(check, LIVE)
    os.chmod(LIVE, mode)
    os.unlink(check)

    now = open(LIVE, encoding="utf-8").read()
    if MARK not in now:
        sys.exit("the live file does not carry the change after install")
    if hashlib.md5(now.encode()).hexdigest() == hashlib.md5(
            open(backup, encoding="utf-8").read().encode()).hexdigest():
        sys.exit("the live file is identical to its backup - nothing was installed")
    subprocess.run(["bash", "-n", LIVE], check=True)
    print("installed: %s (md5 %s), backup %s"
          % (LIVE, hashlib.md5(now.encode()).hexdigest(), backup))


if __name__ == "__main__":
    main()
