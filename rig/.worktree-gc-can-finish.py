#!/usr/bin/env python3
"""Let `sk-worktree gc` finish its job: judge a tree by what it holds, not by its bookkeeping.

THE MEASUREMENT (192.168.1.247, 2026-09-21, `sk-worktree-gc.timer` running hourly and healthy):

  15 trees under /opt/data/cloud/mega/Domains/.worktrees, 1.1 GB, against ONE live conversation.
  Every hour the gc logged, for every single tree, "a tree with no registration and no note, left
  for a person" - and removed nothing, ever.

Two independent defects put every tree in that state and keep it there:

1. THE NOTE IS NEVER WRITTEN FOR A ROOM'S TREE. `scaffold_tree` is the only writer of
   `$ROOT/<key>/.sk-worktree-<app>`, and it runs only from `add` and `prep`. Rooms do not use either:
   the agent server creates the worktree itself inside the canvas container and the bridge only
   repairs its pointers afterwards (`worktree_rebase_to_local` in oh-telegram/bridge.py - it writes
   the two `gitdir` files and never calls sk-worktree at all). Measured: of the 15 trees, exactly TWO
   had a note, and one of those two (93547f2e) held `branch=` EMPTY, written by a `prep` that ran when
   the tree's pointer was already the container's `/workspace/...` path, so `branch --show-current`
   answered nothing and the note recorded that nothing. A note that exists and says nothing is worse
   than no note: it passes the `-f` test and then fails the read.

2. THE REGISTRATION IS DESTROYED BY THIS GC ITSELF. A tree created in the container carries
   `/workspace/<project>/.git/worktrees/<name>` in its admin `gitdir` - a path that exists nowhere on
   the application host - so `git worktree prune` deregisters it as dead. `gc_project` runs exactly
   that prune at the end of every pass, hourly. Measured: three trees (3931ac24, 3c5e6555, bf532be6)
   still carried `/workspace/...` pointers and answered `fatal: not a git repository`; two more
   (01638acd, 2151c8b0) had no `.git` left at all.

   Worse, the surviving registration LIES about which tree it belongs to. Three vicus trees
   (5ff61f5c, 93547f2e, 94243826) all carry the same in-tree pointer at the project's one `vicus`
   admin entry, so `git -C <tree> branch --show-current` answers the LIVE room's branch for all three
   - 93547f2e reported `task/...-5ff61f5c` while its own branch, `task/...-93547f2e`, exists and is
   what its 7 uncommitted files belong to. That is the same shared-pointer trap `repair_pointers`
   documents. Git never allowed a second checkout of one branch; one entry is being read by three
   directories.

3. AND EVEN A TREE WITH A GOOD NOTE IS NEVER COLLECTED. The old rule removed a tree only when
   `rev-parse --verify <branch>` FAILED - "merged and deleted". Nothing on this rig deletes a task
   branch. ec726fc7 has a correct registration and a correct note and would still have sat there
   forever. The rule had no notion of "the room is gone".

WHAT THIS CHANGES

  * A tree's branch is asked of the project's own refs FIRST, by the tree's own key - the one fact a
    broken pointer cannot corrupt, because it comes from the path on disk. Every branch this rig
    creates carries it (`task/<slug>-<key8>`, `openhands/<uuid>`). A candidate from any source is
    accepted only if it carries the key, which is exactly the identity rule `repair_pointers` already
    established for the same reason.
  * "Does the room still exist" is answered by a roster the devtools host writes into the shared trees
    root (`$ROOT/.live-rooms`), because the application host cannot reach the canvas API - measured
    this session: 192.168.1.232:8000 and :3000 give no route from 105, and 105 holds no ssh key for
    .232. A MISSING OR STALE ROSTER AUTHORISES NOTHING: the pass says so and collects nothing.
  * What a tree holds is measured against its branch through a THROWAWAY index
    (`GIT_INDEX_FILE` + `--git-dir`/`--work-tree`), so a tree whose own pointers are broken can still
    be judged, and no live index is touched. `status` is used rather than `diff-index` because
    read-tree leaves no stat information and `diff-index` on its own then calls every file modified -
    measured while writing this: it reported 1103 differences for a tree that is byte-identical to
    master.
  * A tree is removed only when ALL of: its room is gone, it holds no uncommitted change, and its
    branch is not ahead of the default branch. Anything else is KEPT and written to
    `$ROOT/.kept-trees` for the owner.
  * Trees of no project at all are swept. `gc_project` only ever looks at `$ROOT/<key>/<leaf>` for a
    leaf that IS a project here, so the four `hookguard-probe` directories - `git init` leftovers of
    the hook-guard proving runs, holding a `.git` with zero commits and not one file - were invisible
    to nine hourly passes. They are removed only when the room is gone and there is no file in them.
  * A key directory that holds only scaffolding symlinks is removed. `rmdir` cannot: room 27193055's
    directory has outlived every pass because of one `libs -> /workspace/libs` link.
  * `gc --dry-run` says what it would do and does nothing.

Idempotent: every replacement is checked for already being in place.
"""

import hashlib
import os
import shutil
import subprocess
import sys

# Overridable so the patch can be proven against a copy before it is let near the live file.
LIVE = os.environ.get("SK_WORKTREE_PATH", "/usr/local/bin/sk-worktree")
SLUG = "worktree-gc-can-finish"
MARK = "rig-host-gc-can-finish"

# --------------------------------------------------------------------------- the helpers

HELPERS = r'''
# ------------------------------------------------------------------ rig-host-gc-can-finish: worth
#
# What follows answers three questions about one tree, each of them from a source a broken pointer
# cannot corrupt. See rig/.worktree-gc-can-finish.py for the measurement that made them necessary.

# The roster of rooms that still exist, written into the shared trees root by the devtools host,
# which is the only side that can reach the canvas API (105 has no route to 192.168.1.232:8000 and no
# ssh key for it - measured 2026-09-21). Format: `asof=<epoch>` and then one conversation id a line.
ROSTER="${SK_ROSTER:-$ROOT/.live-rooms}"
ROSTER_MAX_AGE="${SK_ROSTER_MAX_AGE:-10800}"
# Where the trees kept BECAUSE THEY HOLD WORK are written for the owner to be told about.
KEPT="${SK_KEPT:-$ROOT/.kept-trees}"
SK_GC_DRY_RUN="${SK_GC_DRY_RUN:-}"

# A roster nobody has refreshed is not evidence that a room is gone - it is evidence that the writer
# stopped. It must never authorise a deletion, so this is a hard gate in front of every one of them.
roster_fresh() {
  [ -f "$ROSTER" ] || return 1
  r_asof=$(sed -n 's/^asof=//p' "$ROSTER" 2>/dev/null | head -1)
  case "$r_asof" in ''|*[!0-9]*) return 1 ;; esac
  [ "$(( $(date +%s) - r_asof ))" -lt "$ROSTER_MAX_AGE" ]
}

room_alive() { grep -Fxq "$1" "$ROSTER" 2>/dev/null; }

default_branch() {
  git -C "$1" rev-parse --verify --quiet master >/dev/null 2>&1 && { echo master; return 0; }
  echo main
}

# A tree's OWN branch. The project's refs are asked first and the tree's own git last, because the
# tree's own git is the thing that lies: three vicus directories share one admin entry and all three
# answer the live room's branch. The key comes from the path, so it cannot be shared or stale, and a
# candidate from any source is accepted only if it carries that key - full, or the eight-character
# prefix sk-run truncates keys to. Empty output means nothing in this repository refers to this tree.
tree_branch() {
  tb_wt="$1"; tb_pd="$2"; tb_app="$3"
  tb_key=$(basename "$(dirname "$tb_wt")")
  tb_short="${tb_key%%-*}"
  for tb_cand in \
    "$(git -C "$tb_pd" for-each-ref --format='%(refname:short)' refs/heads 2>/dev/null \
       | grep -E -- "(${tb_key}|${tb_short})\$" | head -1)" \
    "$(git -C "$tb_wt" branch --show-current 2>/dev/null)" \
    "$(sed -n 's/^branch=//p' "$(dirname "$tb_wt")/.sk-worktree-$tb_app" 2>/dev/null)" \
    "$(sed -n 's/^branch=//p' "$tb_wt/.sk-worktree" 2>/dev/null)"
  do
    [ -n "$tb_cand" ] || continue
    case "$tb_cand" in *"$tb_key"|*"$tb_short") : ;; *) continue ;; esac
    git -C "$tb_pd" rev-parse --verify --quiet "$tb_cand" >/dev/null 2>&1 || continue
    echo "$tb_cand"
    return 0
  done
  return 1
}

# How many commits this branch carries that the default branch does not.
branch_ahead() {
  [ -n "${2:-}" ] || { echo 0; return 0; }
  ba_base="$(default_branch "$1")"
  git -C "$1" rev-list --count "$ba_base..$2" 2>/dev/null || echo 0
}

# What this directory holds that <branch> does not - asked WITHOUT the tree's own git pointers, which
# may be broken or borrowed, and without touching any live index.
#
# `status` rather than `diff-index`: read-tree fills an index with no stat information, and
# diff-index then calls every file modified. Measured while writing this - 1103 "differences" for a
# directory that is byte-identical to master. `status` refreshes first, and the second column of its
# porcelain output is precisely "working tree against the index", i.e. against the branch we read in.
# Entries whose worktree column is blank are index-against-HEAD noise and are dropped.
# Prints a count, or `?` when git cannot read the tree at all.
tree_changes() {
  tc_wt="$1"; tc_pd="$2"; tc_br="$3"
  tc_idx="$(mktemp -u "${TMPDIR:-/tmp}/sk-wt-idx.XXXXXX")"
  if ! GIT_INDEX_FILE="$tc_idx" git --git-dir="$tc_pd/.git" --work-tree="$tc_wt" \
       read-tree "$tc_br" 2>/dev/null; then
    rm -f "$tc_idx"; echo "?"; return 0
  fi
  GIT_INDEX_FILE="$tc_idx" git --git-dir="$tc_pd/.git" --work-tree="$tc_wt" \
    status --porcelain 2>/dev/null \
    | grep -v '^?? node_modules' | grep -vE '^.[ ]' | grep -c . || true
  rm -f "$tc_idx"
}

# One line per tree that is being kept although its room is gone, for the owner to be told about.
keep_note() {
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "$4" "$5" "$6" >> "$KEPT.new"
}

# The judgement this gc exists to make. A tree that holds work is kept AND REPORTED - never silently
# removed; a tree that holds nothing, whose branch is not ahead of anything, and whose room no longer
# exists, is garbage and goes.
sweep_tree() {
  st_wt="$1"; st_pd="$2"; st_app="$3"
  st_key=$(basename "$(dirname "$st_wt")")
  if ! roster_fresh; then
    echo "no fresh roster of live rooms ($ROSTER) - nothing is collected this pass: $st_wt"
    return 0
  fi
  room_alive "$st_key" && return 0
  st_br="$(tree_branch "$st_wt" "$st_pd" "$st_app" || true)"
  st_base="$(default_branch "$st_pd")"
  st_changed="$(tree_changes "$st_wt" "$st_pd" "${st_br:-$st_base}")"
  if [ "$st_changed" = "?" ]; then
    keep_note "$st_key" "$st_app" "${st_br:-(none)}" "?" "?" "git cannot read this tree"
    echo "a tree git cannot read at all, kept and reported: $st_wt"
    return 0
  fi
  if [ "${st_changed:-0}" -gt 0 ]; then
    keep_note "$st_key" "$st_app" "${st_br:-unreferenced}" "$st_changed" \
              "$(branch_ahead "$st_pd" "${st_br:-}")" "uncommitted changes"
    echo "a tree with $st_changed uncommitted change(s), kept and reported: $st_wt"
    return 0
  fi
  st_ahead="$(branch_ahead "$st_pd" "${st_br:-}")"
  if [ "${st_ahead:-0}" -gt 0 ]; then
    keep_note "$st_key" "$st_app" "$st_br" 0 "$st_ahead" "unmerged commits"
    echo "a tree whose branch is $st_ahead commit(s) ahead of $st_base, kept and reported: $st_wt"
    return 0
  fi
  if [ -n "$SK_GC_DRY_RUN" ]; then
    echo "would remove (holds nothing, nothing unmerged, no room): $st_wt"
    return 0
  fi
  git -C "$st_pd" worktree remove --force "$st_wt" >/dev/null 2>&1
  rm -rf "$st_wt" "$(dirname "$st_wt")/.sk-worktree-$st_app"
  rmdir "$(dirname "$st_wt")" 2>/dev/null
  echo "removed a tree holding nothing, whose room is gone: $st_wt${st_br:+ (branch $st_br, not ahead of $st_base)}"
}

'''

OLD_LOOP = '''        br=$(git -C "$wt" branch --show-current 2>/dev/null)
        # A deregistered tree no longer answers git — and `continue` used to stand here, so such
        # directories lived forever. We ask its own note.
        note="$(dirname "$wt")/.sk-worktree-$app"
        if [ -z "$br" ] && [ -f "$note" ]; then
          br=$(sed -n 's/^branch=//p' "$note")
        fi
        # The old place is inside the tree itself: that is how it was written before the note moved outside.
        if [ -z "$br" ] && [ -f "$wt/.sk-worktree" ]; then
          br=$(sed -n 's/^branch=//p' "$wt/.sk-worktree")
        fi
        if [ -z "$br" ]; then
        echo "a tree with no registration and no note, left for a person: $wt"
          continue
        fi
        git -C "$projdir" rev-parse --verify --quiet "$br" >/dev/null 2>&1 && continue
        git -C "$projdir" worktree remove --force "$wt" >/dev/null 2>&1
        rm -rf "$wt" "$(dirname "$wt")/.sk-worktree-$app"
        # And the key's directory if it has emptied: otherwise the list of trees shows directories with
        # nothing in them, and that looks like live trees.
        rmdir "$(dirname "$wt")" 2>/dev/null && echo "removed the empty key directory"
        echo "removed a tree without a branch: $wt"
'''

NEW_LOOP = '''        # rig-host-gc-can-finish: the old rule asked the tree's own registration, then its note, and
        # removed it only if the branch they named had been DELETED. Every source was empty for almost
        # every tree (the note is written only by `add`/`prep`, which a room's tree never goes
        # through; the registration is destroyed by the `prune` at the end of this very function), and
        # the one removal condition never came true, because nothing on this rig deletes a task
        # branch. Both halves are replaced by one judgement that reads the tree itself.
        sweep_tree "$wt" "$projdir" "$app"
'''

OLD_GC_HEAD = '''    gc_project() {
      app="$1"; projdir="$2"
'''

NEW_GC_HEAD = '''    # rig-host-gc-can-finish: `--dry-run` says what this pass would remove and removes nothing -
    # the only safe way to read a destructive change before letting the timer run it.
    case "${2:-}" in --dry-run|-n) SK_GC_DRY_RUN=1 ;; esac
    : > "$KEPT.new"
    gc_project() {
      app="$1"; projdir="$2"
'''

OLD_TAIL = '''    # Key directories left empty by earlier removals.
    for keydir in "$ROOT"/*; do
      [ -d "$keydir" ] || continue
      rmdir "$keydir" 2>/dev/null && echo "removed an empty key directory: $keydir"
    done
'''

NEW_TAIL = '''    # rig-host-gc-can-finish: trees of no project at all. `gc_project` only ever looks at
    # $ROOT/<key>/<leaf> for a leaf that IS a project here, so a directory named after anything else
    # is invisible to it and lives forever. Measured 2026-09-21: four `hookguard-probe` trees -
    # throwaway `git init` checkouts left behind by the hook-guard proving runs, each holding a `.git`
    # with zero commits and not one file - had sat under $ROOT since the tests, through nine passes.
    #
    # Nothing here is judged against a branch, because there is no repository to judge it against: a
    # directory belonging to no project of this rig goes only when its room is gone AND there is no
    # file in it. Anything with content is reported and left, exactly like a tree that holds work.
    for keydir in "$ROOT"/*; do
      [ -d "$keydir" ] || continue
      key=$(basename "$keydir")
      for wt in "$keydir"/*; do
        [ -d "$wt" ] || continue
        leaf=$(basename "$wt")
        project_dir "$leaf" >/dev/null 2>&1 && continue
        if ! roster_fresh; then
          echo "no fresh roster - a tree of no project is left alone: $wt"
          continue
        fi
        room_alive "$key" && continue
        if [ -n "$(find "$wt" -mindepth 1 -type f -not -path '*/.git/*' -print -quit 2>/dev/null)" ]; then
          keep_note "$key" "$leaf" "(no such project)" "?" "?" "a tree of no project, holding files"
          echo "a tree of no project of this rig, holding files - kept and reported: $wt"
          continue
        fi
        if [ -n "$SK_GC_DRY_RUN" ]; then
          echo "would remove (a tree of no project of this rig, holding nothing): $wt"
          continue
        fi
        rm -rf "$wt"
        echo "removed a tree of no project of this rig, holding nothing: $wt"
      done
    done
    # Key directories that hold nothing that is a tree. `rmdir` alone cannot finish this: room
    # 27193055's directory has outlived every pass because of a single `libs -> /workspace/libs`
    # symlink, which is scaffolding this script itself puts there, not work, and which makes the
    # directory non-empty for `rmdir` and for nobody else.
    for keydir in "$ROOT"/*; do
      [ -d "$keydir" ] || continue
      key=$(basename "$keydir")
      rmdir "$keydir" 2>/dev/null && { echo "removed an empty key directory: $keydir"; continue; }
      roster_fresh || continue
      room_alive "$key" && continue
      [ -n "$(find "$keydir" -mindepth 1 \\( -type f -o -type d \\) -print -quit 2>/dev/null)" ] && continue
      if [ -n "$SK_GC_DRY_RUN" ]; then
        echo "would remove (a key directory holding only scaffolding links): $keydir"
        continue
      fi
      rm -rf "$keydir" && echo "removed a key directory holding only scaffolding links: $keydir"
    done
'''

OLD_FINISH = '''    unpin_orphans
    echo "cleanup finished"
'''

NEW_FINISH = '''    unpin_orphans
    # rig-host-gc-can-finish: a tree kept because it holds work is a decision the owner has to see.
    # It is written here; the devtools host, which is the side that can talk to Telegram, reads this
    # file and sends it down the notification path `rig-overseer` and `model-watch-notify` already
    # use. Written whole every pass, so a tree that has since been dealt with disappears from it.
    {
      echo "asof=$(date +%s)"
      echo "host=$(hostname)"
      cat "$KEPT.new" 2>/dev/null
    } > "$KEPT"
    kept_n=$(grep -c . "$KEPT.new" 2>/dev/null || echo 0)
    rm -f "$KEPT.new"
    if [ "${kept_n:-0}" -gt 0 ]; then
      echo "$kept_n tree(s) kept because they hold work - listed in $KEPT"
    else
      echo "no tree needed keeping"
    fi
    echo "cleanup finished"
'''

OLD_NOTE = '''    branch="${branch:-$(git -C "$dir" branch --show-current 2>/dev/null)}"
'''

NEW_NOTE = '''    branch="${branch:-$(git -C "$dir" branch --show-current 2>/dev/null)}"
    # rig-host-gc-can-finish: never record `branch=` empty. This note is the gc's fallback for when
    # the registration is gone, and a note that exists and says nothing is worse than no note - it
    # passes the `-f` test and then answers nothing. Measured 2026-09-21: of fifteen trees exactly two
    # had a note, and 93547f2e's held `branch=`, written by a `prep` that ran when the tree's pointer
    # was already the canvas container's `/workspace/...` path and git therefore answered nothing.
    [ -n "$branch" ] || branch="$(tree_branch "$dir" \\
        "$(project_dir "$app" 2>/dev/null || echo "$CANON/$app")" "$app" || true)"
'''

OLD_USAGE = '''sk-worktree gc                               remove databases without trees and trees without branches
'''

NEW_USAGE = '''sk-worktree gc     [--dry-run]               remove databases and trees that hold nothing and have no room
'''

REPLACEMENTS = [
    ("the usage line", OLD_USAGE, NEW_USAGE),
    ("scaffold_tree's note", OLD_NOTE, NEW_NOTE),
    ("the gc tree loop", OLD_LOOP, NEW_LOOP),
    ("the gc head", OLD_GC_HEAD, NEW_GC_HEAD),
    ("the gc tail sweeps", OLD_TAIL, NEW_TAIL),
    ("the gc finish", OLD_FINISH, NEW_FINISH),
]

ANCHOR_HELPERS = '\ncmd="${1:-}"\n'


def main():
    if not os.path.exists(LIVE):
        sys.exit("no %s here - run this on the application host (192.168.1.247)" % LIVE)
    original = open(LIVE, encoding="utf-8").read()
    text = original

    if MARK in text:
        print("the change is already in %s - nothing to do" % LIVE)
        # still verify it parses, so a half-applied file is caught
        subprocess.run(["bash", "-n", LIVE], check=True)
        return

    # 1. the helper block, once, immediately before the dispatch
    if ANCHOR_HELPERS not in text:
        sys.exit("cannot find the dispatch anchor in %s - refusing to guess" % LIVE)
    text = text.replace(ANCHOR_HELPERS, "\n" + HELPERS.strip("\n") + "\n\n" + ANCHOR_HELPERS.lstrip("\n"), 1)

    # 2. the replacements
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

    # 3. syntax-check BEFORE anything is installed
    check = "/tmp/.sk-worktree-%s-check" % SLUG
    open(check, "w", encoding="utf-8").write(text)
    proof = subprocess.run(["bash", "-n", check], capture_output=True, text=True)
    if proof.returncode != 0:
        sys.exit("bash -n refused the patched script:\n%s" % proof.stderr)
    print("bash -n: the patched script parses")

    # 4. backup beside the live file, preserving mode, then install
    mode = os.stat(LIVE).st_mode
    backup = "%s.bak-%s" % (LIVE, SLUG)
    if not os.path.exists(backup):
        shutil.copy2(LIVE, backup)
        print("backup: %s" % backup)
    shutil.copy2(check, LIVE)
    os.chmod(LIVE, mode)
    os.unlink(check)

    # 5. assert the live file carries the change and differs from the backup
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
