#!/usr/bin/env python3
"""A roster cannot judge a tree that did not exist when it was written.

THE HAZARD, measured rather than imagined (2026-09-21/22, 192.168.1.247 and .232):

`sk-worktree-rooms.timer` refreshes `$ROOT/.live-rooms` every five minutes. `sk-worktree-gc.timer`
runs hourly. `rig-autodispatch.timer` opens a room - and therefore a worktree - every twenty minutes.
Observed live this session: a roster written at 23:54 named one room; the next refresh, at 00:00,
named two - `4bb5600b` had appeared in between.

So there is a window of up to five minutes in which a room exists and the roster does not know it.
A room's tree in that window is brand new, clean, and its branch is not yet ahead of anything - which
is precisely the state this gc collects. If the hourly pass lands in that window, it deletes the
worktree of a room that is running in it. Over a day that is roughly six opportunities.

The tree's own age settles it without asking anything that can be stale: a directory whose mtime is
NEWER than the roster's `asof` came into being after the roster was written, so the roster's silence
about its room is not evidence of anything. Such a tree is left for the next pass, by which time the
roster has caught up. The same mtime test also protects a tree that is being actively written to.

This costs one hour of delay for a genuinely dead tree and removes the only way this gc could destroy
live work. Applied to both deleting loops - the per-project sweep and the trees-of-no-project sweep.

Idempotent: the replacement is checked for already being in place.
"""

import hashlib
import os
import shutil
import subprocess
import sys

LIVE = os.environ.get("SK_WORKTREE_PATH", "/usr/local/bin/sk-worktree")
SLUG = "worktree-gc-a-tree-newer-than-its-roster"
MARK = "newer than the roster that would judge it"

# The helper, added beside the other roster functions.
OLD_HELPER = '''room_alive() { grep -Fxq "$1" "$ROSTER" 2>/dev/null; }
'''

NEW_HELPER = '''room_alive() { grep -Fxq "$1" "$ROSTER" 2>/dev/null; }

# A roster can only speak about rooms that existed when it was written. A directory whose mtime is
# newer than the roster's `asof` came into being, or was last written to, after that - so the
# roster's silence about its room is not evidence of anything, and it must not authorise a deletion.
#
# This is the one way this gc could destroy live work: `rig-autodispatch` opens a room every twenty
# minutes, the roster is refreshed every five, and a room's tree inside that window is new, clean and
# not ahead of anything - exactly what is collected. Observed live 2026-09-21: a roster naming one
# room at 23:54, naming two at 00:00, `4bb5600b` having appeared in between.
#
# Costs one hour of delay for a genuinely dead tree, which is nothing, and the tree is taken on the
# next pass.
tree_predates_roster() {
  tpr_asof=$(sed -n 's/^asof=//p' "$ROSTER" 2>/dev/null | head -1)
  case "$tpr_asof" in ''|*[!0-9]*) return 1 ;; esac
  tpr_born=$(stat -c %Y "$1" 2>/dev/null || echo 0)
  case "$tpr_born" in ''|*[!0-9]*) tpr_born=0 ;; esac
  [ "$tpr_born" -le "$tpr_asof" ]
}
'''

# Guard 1: the per-project sweep.
OLD_SWEEP = '''  room_alive "$st_key" && return 0
'''

NEW_SWEEP = '''  room_alive "$st_key" && return 0
  if ! tree_predates_roster "$st_wt"; then
    echo "a tree newer than the roster that would judge it, left for the next pass: $st_wt"
    return 0
  fi
'''

# Guard 2: the trees-of-no-project sweep.
OLD_NOPROJ = '''        room_alive "$key" && continue
        if [ -n "$(find "$wt" -mindepth 1 -type f -not -path '*/.git/*' -print -quit 2>/dev/null)" ]; then
'''

NEW_NOPROJ = '''        room_alive "$key" && continue
        if ! tree_predates_roster "$wt"; then
          echo "a tree newer than the roster that would judge it, left for the next pass: $wt"
          continue
        fi
        if [ -n "$(find "$wt" -mindepth 1 -type f -not -path '*/.git/*' -print -quit 2>/dev/null)" ]; then
'''

REPLACEMENTS = [
    ("the tree_predates_roster helper", OLD_HELPER, NEW_HELPER),
    ("the per-project guard", OLD_SWEEP, NEW_SWEEP),
    ("the trees-of-no-project guard", OLD_NOPROJ, NEW_NOPROJ),
]


def main():
    if not os.path.exists(LIVE):
        sys.exit("no %s here - run this on the application host (192.168.1.247)" % LIVE)
    original = open(LIVE, encoding="utf-8").read()
    if "rig-host-gc-can-finish" not in original:
        sys.exit("rig/.worktree-gc-can-finish.py has not been installed - this guards it, run it first")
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
