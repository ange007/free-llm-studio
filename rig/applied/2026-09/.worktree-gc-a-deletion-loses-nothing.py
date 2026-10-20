#!/usr/bin/env python3
"""A missing file is not work in progress: stop counting deletions as a reason to keep a tree.

THE MEASUREMENT (192.168.1.247, 2026-09-21, first `sk-worktree gc --dry-run` after
rig/.worktree-gc-can-finish.py was installed):

  a tree with 1695 uncommitted change(s), kept and reported:
      /opt/data/cloud/mega/Domains/.worktrees/2151c8b0-.../kontrl

That directory contains ZERO files - `find -type f` outside `.git`/`node_modules` returns nothing.
It has no branch of its own, so it is measured against kontrl's `master`, and every one of master's
1695 tracked files shows as deleted from the working tree. Counting those as "uncommitted changes"
kept an empty directory and told the owner it held 1695 of them.

Split by the worktree column of `status --porcelain`, on the three trees this affected:

  2151c8b0 kontrl    0 files on disk   1695 counted   1695 deletions   0 real
  01638acd pie-js   29 files on disk    538 counted    536 deletions   2 real
  3931ac24 pie-js  201 files on disk    375 counted    369 deletions   6 real

The two pie-js trees are partial checkouts - most of `main` is simply absent from them - and the
report described them as holding 538 and 375 changes when what they actually hold is two files and
six.

WHY DELETIONS DO NOT COUNT

This gc exists to avoid destroying work that exists nowhere else. A file that is present in the
branch and absent from the working tree is not that: its content is in a commit, and `git checkout`
brings it back. A modification, an addition and an untracked file are the only states whose content
lives solely in that directory - lose the directory and they are gone.

So `tree_changes` now counts M, A, U, T and `??` in the worktree column, and not D. An empty
directory therefore measures 0 and is collected, which is the right answer, and `01638acd` and
`3931ac24` are still kept - on the two and six files they genuinely hold, named accurately.

Idempotent: the replacement is checked for already being in place.
"""

import hashlib
import os
import shutil
import subprocess
import sys

LIVE = os.environ.get("SK_WORKTREE_PATH", "/usr/local/bin/sk-worktree")
SLUG = "worktree-gc-a-deletion-loses-nothing"
MARK = "a deletion loses nothing"

OLD_DOC = '''# Entries whose worktree column is blank are index-against-HEAD noise and are dropped.
# Prints a count, or `?` when git cannot read the tree at all.
'''

NEW_DOC = '''# Entries whose worktree column is blank are index-against-HEAD noise and are dropped.
#
# Deletions are dropped too, because a deletion loses nothing: the file is in the branch's commit and
# `git checkout` brings it back. What this gc must never destroy is content that exists ONLY in this
# directory - a modification, an addition, an untracked file. Measured 2026-09-21, the first dry run
# after this judgement went in: the empty `2151c8b0/kontrl` was kept and reported as holding 1695
# "uncommitted changes", every one of them one of master's files being absent from a directory with
# no files at all; and two partial pie-js checkouts were described as holding 538 and 375 changes
# when what they hold is two files and six.
# Prints a count, or `?` when git cannot read the tree at all.
'''

OLD_COUNT = '''    | grep -v '^?? node_modules' | grep -vE '^.[ ]' | grep -c . || true
'''

NEW_COUNT = '''    | grep -v '^?? node_modules' | grep -cE '^(.[MAUT]|\\?\\?)' || true
'''

REPLACEMENTS = [
    ("the tree_changes reasoning", OLD_DOC, NEW_DOC),
    ("the tree_changes count", OLD_COUNT, NEW_COUNT),
]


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

    for name, old, new in REPLACEMENTS:
        if new in text:
            print("  %s: already in place" % name)
            continue
        if text.count(old) != 1:
            sys.exit("cannot place %s: found %d matches, expected exactly 1" % (name, text.count(old)))
        text = text.replace(old, new, 1)
        print("  %s: replaced" % name)

    if text == original:
        print("nothing changed")
        return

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
