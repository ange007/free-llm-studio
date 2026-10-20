#!/usr/bin/env python3
"""rig-host-2026-09-14: fix the admin-side half of a worktree's git link, not just the in-tree half.

Measured 2026-09-14/15 on 192.168.1.247 (VM 105), reading the live registrations directly:

  * A tree's link to its repository runs two ways. `<tree>/.git` holds `gitdir: <path to
    <repo>/.git/worktrees/<name>>`; that directory's own `gitdir` file holds the path back to
    `<tree>/.git`. `git worktree prune` reads the *second* one to decide whether a tree is gone.
  * `sk-worktree`'s `scaffold_tree()` already rewrote the first pointer from absolute to relative
    when the agent server (which creates a tree from inside the canvas container, where the
    canonical repository is mounted at `/workspace/<project>` rather than this host's path) wrote
    it wrong. It never touched the second. Confirmed live: `components/pie-js`'s admin entries
    `pie-js`, `pie-js2`, `pie-js3`, `pie-js4` and `vicus`'s own `vicus` entry all held
    `/workspace/.worktrees/<key>/<leaf>/.git` - a path that exists nowhere on this host - at the
    time this was written. One `git worktree prune` in `components/pie-js` had already deregistered
    three live rooms this way (`01638acd`, `45359022`, `6f21908a` - see `rig-host-68`'s own closing
    note, which found and hand-repaired it), and a fresh casualty had already recurred by the time
    this task was picked up: `kontrl`'s live room `27193055` (branch
    `task/kontrl-kontrl-ts-16e-vue-components-27193055`, checked out since the same day) had its
    entire `.git/worktrees/kontrl/` admin directory removed by a `prune` that ran after this bug,
    not before it - `sk-worktree gc` runs `worktree prune` for kontrl and vicus on every call.
  * `libs/php-foundation`'s single entry held a *different* wrong path - an absolute one with an
    extra `libs/` segment - and `git worktree list` there already answered `prunable` for it: same
    defect, same consequence, different exact string.
  * `scaffold_tree()`'s fix only runs through `prep`, and `prep` has been skipped entirely for a
    component since `rig-host-68` (`is_component "$app" || ... sk-worktree prep`), so that whole
    class - every entry under `components/`/`libs/` - never got even the *first* half fixed, let
    alone the second.

What this changes, all in `devtools-stacks/app-host-scripts/sk-worktree`:

1. `project_dir()`, new: resolves a project name to its canonical `.git` directory whether given
   bare (`vicus`), already-qualified (`components/pie-js`), or just its own leaf
   (`pie-js`/`php-foundation`).
2. `repair_pointers()`, new: fixes both directions of the link for one tree, using
   `realpath --relative-to` (available: GNU coreutils 9.7 on this host) rather than hand-computed
   `../` counts, which break the moment a project's path has a different number of segments
   (`vicus` vs `components/pie-js` vs `libs/php-foundation` are 1, 2 and 2 segments respectively -
   confirmed live by testing `realpath --relative-to` against all three shapes before writing this).
   Guarded against a collision found live - a stale, already-orphaned tree can claim the same admin
   name a live room now holds (measured: a dead `pie-js` tree and the live `pie-js1` room both had
   an in-tree pointer naming `pie-js1`) - by only acting once the tree's own branch (answerable
   without the admin side at all) matches the branch the admin entry's `HEAD` already names.
3. `scaffold_tree()` calls `repair_pointers()` instead of doing half the job inline. Same behaviour
   for every existing caller (`add`, and `prep` for an application), plus the second half.
4. A new `repair [project]` subcommand: the same fix, for a tree of any project including a
   component, without any of `scaffold_tree`'s Laravel side effects (storage/, .env, keys) - which
   is why this cannot simply call `prep`.
5. `gc`'s per-project body (`gc_project()`, new, factored out of the `for app in kontrl vicus`
   loop): calls `repair_pointers()` on every tree before deciding whether to remove it or prune,
   and the loop that calls it now also walks every `components/*` and `libs/*` project, not only
   kontrl and vicus - `gc` had never once cleaned a component's trees (`.worktrees/3931ac24.../
   pie-js`, deregistered since Sep 10, 533 entries of `node_modules`, still there).

Idempotent: each replacement asserts the exact current text; a second run reports "already
patched" and writes nothing. `bash -n` stands in for `ast.parse` here - this is a shell script, and
that is the same class of check (does the patched text still parse) applied to the language it is
actually written in.

Usage:  python3 rig/.rig-host-2026-09-14-worktree-admin-gitdir.py [path-to-sk-worktree]
Default path is the repo mirror devtools-stacks/app-host-scripts/sk-worktree.
A backup is written next to the file as <name>.bak-worktree-admin-gitdir, with the original mode
preserved - this is an executable forced-command script.
"""
import io
import os
import pathlib
import shutil
import subprocess
import sys

SLUG = "worktree-admin-gitdir"

DEFAULT = (
    pathlib.Path(__file__).resolve().parent.parent
    / "devtools-stacks"
    / "app-host-scripts"
    / "sk-worktree"
)

PATH = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT

# --------------------------------------------------------------------------- 1
USAGE_OLD = """usage() {
  cat <<'TXT'
sk-worktree add  <project> <key> [branch]   create a tree (the branch defaults to task/<key>)
sk-worktree prep <project> <dir>            outfit an already created tree (runtime, .env, keys)
sk-worktree list                            what exists right now
sk-worktree rm   <project> <key>            remove a tree and its test database
sk-worktree db   <project> <key>            the name of the test database for this task
sk-worktree gc                              remove databases without trees and trees without branches
TXT
}

check_name() {
  case "$1" in
    *[!a-zA-Z0-9._-]*|"") die "bad name: $1" ;;
  esac
}

db_name() {
  echo "${1}_test_${2}"
}

# Outfitting a tree: what a fresh worktree cannot have by definition — the runtime directories from
# .gitignore, the untracked .env and the Passport keys from storage. Without them the first run fails with
# "Please provide a valid cache path", and without the keys every authorised test does (measured: 123 failures).
scaffold_tree() {
  dir="$1"
  app="$2"
  [ -d "$dir" ] || die "no such directory: $dir"
  # The pointer in a tree is absolute if the agent server created it: it writes the canvas path
  # (/workspace/<project>/.git/...), which does not exist here, and git in the tree stops answering.
  # A relative one is correct from both sides.
  if [ -f "$dir/.git" ]; then
    ptr=$(sed -n 's/^gitdir: //p' "$dir/.git")
    case "$ptr" in
      /*) name=$(basename "$ptr")
          printf 'gitdir: ../../../%s/.git/worktrees/%s
' "$app" "$name" > "$dir/.git"
          echo "  the pointer was made relative" ;;
    esac
  fi
"""
USAGE_NEW = """usage() {
  cat <<'TXT'
sk-worktree add    <project> <key> [branch]  create a tree (the branch defaults to task/<key>)
sk-worktree prep   <project> <dir>           outfit an already created tree (runtime, .env, keys)
sk-worktree repair [project]                 fix a tree's admin link both ways (all projects if none named)
sk-worktree list                             what exists right now
sk-worktree rm     <project> <key>           remove a tree and its test database
sk-worktree db     <project> <key>           the name of the test database for this task
sk-worktree gc                               remove databases without trees and trees without branches
TXT
}

check_name() {
  case "$1" in
    *[!a-zA-Z0-9._-]*|"") die "bad name: $1" ;;
  esac
}

db_name() {
  echo "${1}_test_${2}"
}

# A project's canonical git directory, from a name that may or may not already say where it lives
# (`vicus`, `components/pie-js`, or just `pie-js`/`php-foundation` on their own).
project_dir() {
  name="${1%/}"
  [ -d "$CANON/$name/.git" ] && { echo "$CANON/$name"; return 0; }
  for base in "$CANON/components/$name" "$CANON/libs/$name"; do
    [ -d "$base/.git" ] && { echo "$base"; return 0; }
  done
  return 1
}

# rig-host-2026-09-14: a tree's admin link runs both ways, and only one of the two directions used
# to get fixed. `<tree>/.git` points at the canonical repository's `.git/worktrees/<name>/`; that
# directory's own `gitdir` file points back at `<tree>/.git`, and it is the one `git worktree prune`
# reads to decide a tree is gone. The agent server writes both from inside the canvas container,
# where the canonical repository is mounted at its own path (`/workspace/<project>`) rather than
# this host's - so the *second* pointer came out holding a path that exists nowhere on this host,
# and a single prune in components/pie-js deregistered three live rooms in one call because of it.
# Measured 2026-09-14 on 192.168.1.247: `components/pie-js`'s admin entries `pie-js`, `pie-js2`,
# `pie-js3`, `pie-js4` and `vicus`'s own `vicus` entry all still held
# `/workspace/.worktrees/<key>/<leaf>/.git` at the time this was written; `libs/php-foundation`'s
# held an *absolute* path that was merely wrong in a different way (one extra `libs/` segment,
# `git worktree list` already showing it `prunable`) - both are the same defect, a pointer nobody
# guarantees resolves on the host that actually runs `prune`.
#
# The two directions are not symmetric, and testing this against a disposable repo mattered: a
# RELATIVE pointer, resolved against the file's own directory, is what makes the in-tree half work
# from both sides - but git does not extend that to the admin `gitdir` file. Proven live before this
# was written: writing a correct *relative* path there still left `git worktree list` reporting
# `prunable`, and `prune` removed it anyway ("gitdir file points to non-existent location"); writing
# the same tree's real, absolute, on-host path there was accepted immediately and survived `prune`.
# So the admin half is corrected to an absolute path - this host's own real path to the tree, which
# is exactly `$dir` already - while the in-tree half keeps the relative form scaffold_tree always used.
#
# `scaffold_tree` below already had the fix for the first direction. It only runs through `prep`,
# and `prep` has been skipped entirely for a component since rig-host-68 - so that whole class never
# got even the first half. This stands on its own, callable for a tree of any project, prepped or
# not, which is what the `repair` subcommand and `gc` use it for.
#
# Safe against a second thing found live, and a worse one found while proving it: a stale,
# already-orphaned tree can go on claiming the same admin name a live room now holds, after the two
# were shuffled by an earlier deregister-and-rebuild (measured: a dead `pie-js` tree and the live
# `pie-js1` room both had an in-tree pointer naming `pie-js1`; separately, on `vicus`, THREE tree
# directories - two of them long-dead, one genuinely live - all carried the exact same, already-
# relative, already-resolvable in-tree pointer, all naming the project's one and only `vicus` admin
# entry, because that single name gets reused by the next room every time this bug deregisters it).
#
# Asking a candidate tree its own branch does not distinguish that last case: `git -C <dir> branch
# --show-current` does not read anything of the tree's own - it follows the in-tree pointer straight
# to the admin entry and reports whatever HEAD is recorded THERE, so every stale tree sharing that
# same pointer reports the live room's own branch right back, and the check that was meant to verify
# one candidate against the admin entry ends up comparing the admin entry against itself. Measured
# causing exactly the harm this function exists to prevent, live, on 192.168.1.247: repairing vicus's
# three candidates in glob order moved the one working registration through all three uneventfully
# passing this check, ending on whichever came last - the live room's directory, `5ff61f5c`, was
# still on disk and its branch still had every commit, but the admin entry no longer named it.
# Restored by hand immediately (only the `gitdir` file had moved; `HEAD` was never touched, so no
# information was actually lost) before this comment and the fix below were written.
#
# So the identity check has to be independent of the pointer it is there to validate. A tree's own
# key - the directory `sk-worktree` and the agent server both use, `$ROOT/<key>/<leaf>` - is: it
# comes from the path on disk, not from following any git-internal link, and every branch this rig
# creates is already named with it (`task/<slug>-<key>` or `openhands/<key>`, confirmed against
# every entry found live). A candidate may only claim an admin entry whose own `HEAD` ends in that
# key - full or as the eight-character prefix sk-run itself truncates worktree keys to.
repair_pointers() {
  dir="$1"      # a tree, e.g. $ROOT/<key>/<leaf>
  projdir="$2"  # the project's canonical directory, e.g. $CANON/vicus or $CANON/libs/php-foundation
  [ -f "$dir/.git" ] || return 0
  ptr=$(sed -n 's/^gitdir: //p' "$dir/.git")
  name=$(basename "$ptr")
  [ -n "$name" ] || return 0
  admin="$projdir/.git/worktrees/$name"
  [ -d "$admin" ] || return 0
  key=$(basename "$(dirname "$dir")")
  short="${key%%-*}"
  admin_branch=$(sed -n 's#^ref: refs/heads/##p' "$admin/HEAD" 2>/dev/null)
  [ -n "$admin_branch" ] || return 0
  case "$admin_branch" in
    *"$key"|*"$short") : ;;
    *) return 0 ;;
  esac
  # In-tree half: relative, resolved against $dir itself - the form scaffold_tree already used.
  want_tree="$(realpath --relative-to="$dir" "$admin" 2>/dev/null)"
  if [ -n "$want_tree" ] && [ "$ptr" != "$want_tree" ]; then
    printf 'gitdir: %s\\n' "$want_tree" > "$dir/.git"
    echo "  $dir/.git: pointer corrected ($ptr -> $want_tree)"
  fi
  # Admin half: absolute, on purpose - see the comment above this function for why relative here
  # only looks correct and still loses the tree to the next prune.
  want_admin="$(realpath -m "$dir/.git" 2>/dev/null)"
  have_admin=$(cat "$admin/gitdir" 2>/dev/null)
  if [ -n "$want_admin" ] && [ "$have_admin" != "$want_admin" ]; then
    printf '%s\\n' "$want_admin" > "$admin/gitdir"
    echo "  $admin/gitdir: pointer corrected ($have_admin -> $want_admin)"
  fi
}

# Outfitting a tree: what a fresh worktree cannot have by definition — the runtime directories from
# .gitignore, the untracked .env and the Passport keys from storage. Without them the first run fails with
# "Please provide a valid cache path", and without the keys every authorised test does (measured: 123 failures).
scaffold_tree() {
  dir="$1"
  app="$2"
  [ -d "$dir" ] || die "no such directory: $dir"
  repair_pointers "$dir" "$CANON/$app"
"""

# --------------------------------------------------------------------------- 2 (repair subcommand)
PREP_OLD = """    scaffold_tree "$dir" "$app"
    echo "outfitting done: $dir"
    ;;
  add)
"""
PREP_NEW = """    scaffold_tree "$dir" "$app"
    echo "outfitting done: $dir"
    ;;
  repair)
    # Fixes the admin link both ways for every tree of one project, or of every project with a tree,
    # without touching anything a Laravel `prep` would (no storage/, no .env, no keys) - a component
    # has none of that and none of it belongs there. This is what recovers a tree whose registration
    # scaffold_tree never got to, either because it predates this fix or because it is a component,
    # for which `prep` has been skipped since rig-host-68.
    target="${2:-}"
    if [ -n "$target" ]; then
      pd="$(project_dir "$target")" || die "no such project: $target"
      leaf="$(basename "$pd")"
      for dir in "$ROOT"/*/"$leaf"; do
        [ -d "$dir" ] || continue
        repair_pointers "$dir" "$pd"
      done
    else
      for pd in "$CANON"/*/ "$CANON"/components/*/ "$CANON"/libs/*/; do
        pd="${pd%/}"
        [ -d "$pd/.git" ] || continue
        leaf="$(basename "$pd")"
        for dir in "$ROOT"/*/"$leaf"; do
          [ -d "$dir" ] || continue
          repair_pointers "$dir" "$pd"
        done
      done
    fi
    echo "repair pass finished"
    ;;
  add)
"""

# --------------------------------------------------------------------------- 3 (gc)
GC_OLD = """  gc)
    # We remove what was left behind by itself: a database without a tree and a tree without a branch. Both
    # conditions are derived from the state rather than from bookkeeping: bookkeeping is what we forget to update.
    for app in kontrl vicus; do
      [ -d "$CANON/$app/.git" ] || continue
      compose="$STACKS/$app/docker-compose.yml"
      [ -f "$compose" ] || continue
      # 1. Databases without a tree.
      dbs=$(docker compose -f "$compose" exec -T db psql -U "$app" -d postgres -tAc \\
        "select datname from pg_database where datname like '"$app"_test_%'" 2>/dev/null)
      for db in $dbs; do
        key=${db#${app}_test_}
        [ -d "$ROOT/$key/$app" ] && continue
        docker compose -f "$compose" exec -T db psql -U "$app" -d postgres \\
          -c "DROP DATABASE IF EXISTS \\"$db\\"" >/dev/null 2>&1 &&
          echo "removed a database without a tree: $db"
      done
      # 2. Trees whose branch is gone (merged and deleted).
      for wt in "$ROOT"/*/"$app"; do
        [ -d "$wt" ] || continue
        br=$(git -C "$wt" branch --show-current 2>/dev/null)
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
        git -C "$CANON/$app" rev-parse --verify --quiet "$br" >/dev/null 2>&1 && continue
        git -C "$CANON/$app" worktree remove --force "$wt" >/dev/null 2>&1
        rm -rf "$wt" "$(dirname "$wt")/.sk-worktree-$app"
        # And the key's directory if it has emptied: otherwise the list of trees shows directories with
        # nothing in them, and that looks like live trees.
        rmdir "$(dirname "$wt")" 2>/dev/null && echo "removed the empty key directory"
        echo "removed a tree without a branch: $wt"
      done
      git -C "$CANON/$app" worktree prune 2>/dev/null
    done
"""
GC_NEW = """  gc)
    # We remove what was left behind by itself: a database without a tree and a tree without a branch. Both
    # conditions are derived from the state rather than from bookkeeping: bookkeeping is what we forget to update.
    #
    # One project's worth of this, callable for kontrl/vicus (which have a database to sweep too) and,
    # since rig-host-2026-09-14, for every components/libs project as well: this loop used to run
    # `for app in kontrl vicus` only, so no component's trees had ever been garbage-collected at all —
    # `.worktrees/3931ac24.../pie-js` sat there deregistered since Sep 10 holding 533 entries of
    # node_modules. `projdir` is the project's canonical directory; `app` is the tree's own leaf name
    # ($ROOT/<key>/<leaf>), which for a slashed project (components/pie-js) is not the same string.
    gc_project() {
      app="$1"; projdir="$2"
      compose="$STACKS/$app/docker-compose.yml"
      # 1. Databases without a tree. Nothing to sweep for a component: it has no compose stack.
      if [ -f "$compose" ]; then
        dbs=$(docker compose -f "$compose" exec -T db psql -U "$app" -d postgres -tAc \\
          "select datname from pg_database where datname like '"$app"_test_%'" 2>/dev/null)
        for db in $dbs; do
          key=${db#${app}_test_}
          [ -d "$ROOT/$key/$app" ] && continue
          docker compose -f "$compose" exec -T db psql -U "$app" -d postgres \\
            -c "DROP DATABASE IF EXISTS \\"$db\\"" >/dev/null 2>&1 &&
            echo "removed a database without a tree: $db"
        done
      fi
      # 2. Trees whose branch is gone (merged and deleted).
      for wt in "$ROOT"/*/"$app"; do
        [ -d "$wt" ] || continue
        # rig-host-2026-09-14: fix the admin link, both ways, before anything below asks git about
        # this tree - a foreign or stale pointer must not make the `prune` at the end of this function
        # mistake a live room for a gone one, which is exactly what one `gc` run did to three of them.
        repair_pointers "$wt" "$projdir"
        br=$(git -C "$wt" branch --show-current 2>/dev/null)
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
      done
      git -C "$projdir" worktree prune 2>/dev/null
    }
    for app in kontrl vicus; do
      [ -d "$CANON/$app/.git" ] || continue
      gc_project "$app" "$CANON/$app"
    done
    for pd in "$CANON"/components/*/ "$CANON"/libs/*/; do
      pd="${pd%/}"
      [ -d "$pd/.git" ] || continue
      gc_project "$(basename "$pd")" "$pd"
    done
"""

CHANGES = [
    ("usage/project_dir/repair_pointers/scaffold_tree calls repair_pointers", USAGE_OLD, USAGE_NEW),
    ("repair subcommand", PREP_OLD, PREP_NEW),
    ("gc repairs before pruning and covers components/libs", GC_OLD, GC_NEW),
]


def main():
    if not PATH.is_file():
        sys.exit("no such file: %s" % PATH)
    text = io.open(PATH, encoding="utf-8").read()

    pending = [(what, old, new) for what, old, new in CHANGES if old in text]
    already = [what for what, old, new in CHANGES if old not in text and new in text]
    missing = [what for what, old, new in CHANGES if old not in text and new not in text]
    if missing:
        sys.exit(
            "refusing: %s — the text this patch knows is not there and neither is its "
            "replacement. The script has moved on; re-read it before patching." % ", ".join(missing)
        )
    if not pending:
        print("already patched: %s" % PATH)
        return

    for what, old, new in pending:
        text = text.replace(old, new, 1)
    for what in already:
        print("already there: %s" % what)

    # Bytes in, bytes out: a text-mode pipe on Windows (where this is also exercised, against a
    # throwaway copy, before the same check runs for real on the Linux host) rewrites "\n" to
    # "\r\n" on the way in, and bash then trips on the \r. The file this writes is unaffected
    # either way — it always opens with newline="\n" below — this is only about the subprocess pipe.
    check = subprocess.run(["bash", "-n"], input=text.encode("utf-8"),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if check.returncode != 0:
        sys.exit("refusing: patched text fails `bash -n` — nothing written\n%s"
                  % check.stdout.decode("utf-8", "replace"))

    backup = PATH.with_name(PATH.name + ".bak-" + SLUG)
    if not backup.exists():
        # copy2 keeps the mode: this is an executable forced-command script, and a backup that
        # lost its mode would be one nobody could restore just by moving it back.
        shutil.copy2(str(PATH), str(backup))
        print("backup: %s (mode %o)" % (backup, os.stat(str(backup)).st_mode & 0o7777))

    mode = os.stat(str(PATH)).st_mode
    tmp = str(PATH) + ".tmp-" + SLUG
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, str(PATH))
    for what, old, new in pending:
        print("patched: %s" % what)
    print("wrote %s (mode kept %o)" % (PATH, mode & 0o7777))


if __name__ == "__main__":
    main()
