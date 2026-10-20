#!/usr/bin/env python3
r"""A task tree gets the project's node_modules, and a removed tree stops holding a container hostage.

Measured on 192.168.1.247 (VM 105) and 192.168.1.232, 2026-09-21:

  * Every one of the eleven task trees under
    `/opt/data/cloud/mega/Domains/.worktrees` had **no `node_modules` at all**,
    except two left over from rooms that had run their own install.  A tree
    cannot have one: `node_modules` is gitignored (`/node_modules` line 24 of
    kontrl's `.gitignore`), so `git worktree add` does not bring it, and it is
    846 MB, so nothing can copy it per room - `sk-worktree`'s own header already
    says so ("the dependencies ... are never copied").
  * So an agent room cannot run anything.  The live room `ec726fc7` (vicus) sat
    in `/workspace/.worktrees/ec726fc7-.../vicus` where `ls node_modules` is
    "No such file or directory", while `/workspace/vicus/node_modules/.bin` held
    50 entries three directories away.  `npx --no-install vite` in the tree:
    `npm error npx canceled due to missing packages`.
  * The container half of this is already solved and the tree half is not:
    `docker-compose.worktree.yml` bind-mounts the canonical `vendor`,
    `node_modules` and `public/build` read-only into a tree, but only for a
    container started with that overlay.  A room working in its tree directly -
    which is what the agent actually does - gets nothing from it.

A **relative** symlink, on purpose.  The same directory is read at three
prefixes: `/opt/data/cloud/mega/Domains` on both hosts, `/workspace` and
`/projects` inside the canvas container.  An absolute path is correct at one of
them and wrong at the other two; from `$ROOT/<key>/<leaf>` three levels up is the
Domains root under every one of them.

Verified live before this was written, because the container path had to survive
it: with `node_modules -> ../../../kontrl/node_modules` in the tree and
`SRC=<tree> docker compose -f docker-compose.yml -f docker-compose.worktree.yml
run --rm app`, `/app/node_modules` is reported by the container as a symbolic
link, `/app/node_modules/.bin/vite` resolves, and `npx --no-install vite
--version` answers `vite/5.4.21 linux-x64 node-v20.19.2`.  Docker resolves the
destination rather than fighting it, and the read-only overlay still wins.

The link is never created over a real directory: a room that ran its own install
owns its tree's copy, and that is the only case where a tree's dependencies may
legitimately differ from the project's.

Second, unrelated in mechanism and identical in cause - both are a tree used as
a mount source outliving or preceding its contents:

  * `kontrl-app-1` was found bind-mounted at `/app` onto
    `.worktrees/86ba2a06-55fb-41b9-9572-ce95cdde9b34/kontrl`, a directory this
    very `gc` had already deleted.  `docker exec` into it answered `current
    working directory is outside of container mount namespace root -- possible
    container breakout detected`; `npm run build`, every test and the whole
    kontrl stack were unusable until the container was recreated by hand.
    `sk-run`'s `e2e` verb is what pins a persistent container to a tree (fixed
    separately, in .worktree-overlay-for-persistent-services.py); this end is the
    safety net, because a crashed or killed e2e run leaves the same state and
    nothing else looks for it.

`unpin_orphans` only ever touches a container whose `/app` source is **missing**
and **inside the trees root**, and only recreates it from its own compose project
with `$SRC` unset - i.e. back onto the canonical checkout the base file names.  A
live e2e run, whose tree exists, is invisible to it.

Both new functions are called from places that already run: `scaffold_tree` (so
a tree gets its link when it is created), the `repair` sweep, and the
`gc_project` loop - which the hourly `sk-worktree-gc.timer` runs, so existing
trees are backfilled without anyone running anything.

Idempotent: each replacement asserts the exact current text, and the script
reports "already patched" and changes nothing if it is not found.

Usage:  python3 rig/.worktree-node-modules-link.py [path-to-sk-worktree]
Default path is the repo mirror devtools-stacks/app-host-scripts/sk-worktree.
A backup is written next to the file as <name>.bak-worktree-node-modules-link,
with the original mode preserved.
"""
import io
import os
import pathlib
import shutil
import sys

SLUG = "worktree-node-modules-link"

DEFAULT = (
    pathlib.Path(__file__).resolve().parent.parent
    / "devtools-stacks"
    / "app-host-scripts"
    / "sk-worktree"
)

PATH = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT

# --------------------------------------------------------------------------- 1
# The two new functions, inserted ahead of scaffold_tree (which calls the first).
FUNCS_OLD = r'''# Outfitting a tree: what a fresh worktree cannot have by definition — the runtime directories from
'''
FUNCS_NEW = r'''# A tree's toolchain. `node_modules` is gitignored, so `git worktree add` cannot bring it, and it is
# 846 MB, so nothing can copy it per room — the header of this script already says the dependencies are
# never copied. It is also excluded from the MEGA sync outright (`-dnG:node_modules`), so it never
# travels and lives exactly once per project, here, in the canonical checkout.
#
# Without this every npm script that names a tool by bare name dies in a tree with
# `sh: 1: <tool>: not found` while the package sits complete three directories away. Measured
# 2026-09-21: all eleven trees under $ROOT had no node_modules, and the live room ec726fc7 could not
# resolve `vite` in its own vicus tree while /workspace/vicus/node_modules/.bin held 50 entries.
#
# RELATIVE, on purpose: this directory is read at three different prefixes — $CANON on both hosts,
# /workspace and /projects inside the canvas container — and an absolute path is right at one of them
# and wrong at the other two. From $ROOT/<key>/<leaf>, three levels up is the Domains root under all
# three.
#
# The container path is unaffected: docker-compose.worktree.yml still mounts the canonical node_modules
# read-only over /app/node_modules, and docker resolves a symlink at that destination rather than
# failing on it. Verified live with the overlay: /app/node_modules is a symbolic link, .bin/vite
# resolves through it, and `npx --no-install vite --version` answers vite/5.4.21.
link_deps() {
  dir="$1"      # a tree, e.g. $ROOT/<key>/<leaf>
  projdir="$2"  # the project's canonical directory
  [ -d "$dir" ] || return 0
  [ -d "$projdir/node_modules" ] || return 0
  # A room that ran its own install owns its tree's copy — that is the one case where a tree's
  # dependencies may legitimately differ from the project's, and it is not ours to replace.
  # (`-e` is false for a dangling link, so a link whose target moved is repaired below rather than kept.)
  if [ -e "$dir/node_modules" ] && [ ! -L "$dir/node_modules" ]; then return 0; fi
  rel="$(realpath --relative-to="$dir" "$projdir/node_modules" 2>/dev/null)"
  [ -n "$rel" ] || return 0
  [ "$(readlink "$dir/node_modules" 2>/dev/null)" = "$rel" ] && return 0
  ln -sfn "$rel" "$dir/node_modules" && echo "  $dir/node_modules -> $rel"
}

# A persistent container still bind-mounted onto a tree that is gone. `sk-run`'s e2e verb wakes the
# persistent app/web services with $SRC naming the room's tree; when this gc later removes that tree,
# the container is left mounted on nothing. Measured 2026-09-21: kontrl-app-1 held /app <-
# .worktrees/86ba2a06-.../kontrl, a directory gc had already deleted, and `docker exec` into it answered
# "current working directory is outside of container mount namespace root -- possible container breakout
# detected" — kontrl could not build, test or serve until it was recreated by hand.
#
# Narrow on purpose: a container is only touched when its /app source is MISSING and sat inside the
# trees root, and it is only ever put back on the canonical source its own compose file names (that is
# what unsetting SRC does). A live e2e run, whose tree exists, is invisible here.
unpin_orphans() {
  command -v docker >/dev/null 2>&1 || return 0
  for c in $(docker ps -a --format '{{.Names}}' 2>/dev/null); do
    src=$(docker inspect "$c" --format '{{range .Mounts}}{{if eq .Destination "/app"}}{{.Source}}{{end}}{{end}}' 2>/dev/null)
    [ -n "$src" ] || continue
    [ -d "$src" ] && continue
    case "$src" in "$ROOT"/*) : ;; *) continue ;; esac
    conf=$(docker inspect "$c" --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}' 2>/dev/null)
    svc=$(docker inspect "$c" --format '{{index .Config.Labels "com.docker.compose.service"}}' 2>/dev/null)
    # The project name comes from the container's own label, never from the compose file's directory.
    # `-p` looks redundant for kontrl and vicus, whose project name and directory name happen to match,
    # and it is not: without it compose derives the name from `dirname $conf` and, when the two differ,
    # builds a SECOND container in a project of its own while the orphan sits there untouched. Measured
    # while proving this function, in a throwaway project: it reported "recreated", the orphan still had
    # the deleted tree at /app, and a stray `zz-unpin-test-app-1` had appeared beside it.
    proj=$(docker inspect "$c" --format '{{index .Config.Labels "com.docker.compose.project"}}' 2>/dev/null)
    # Several -f files are recorded comma-separated; the first is the base one, and the base one is
    # exactly what "back to canonical" means — the overlay only ever belonged to the tree that is gone.
    conf="${conf%%,*}"
    if [ -z "$conf" ] || [ -z "$svc" ] || [ -z "$proj" ] || [ ! -f "$conf" ]; then
      echo "a container pinned to a removed tree, left for a person: $c ($src)"
      continue
    fi
    ( unset SRC DB_DATABASE
      docker compose -p "$proj" -f "$conf" up -d --force-recreate "$svc" >/dev/null 2>&1 )
    # Say what happened, not what was attempted: the first version of this function announced a
    # recreate it had not performed, which is the one thing a repair run must never do.
    now=$(docker inspect "$c" --format '{{range .Mounts}}{{if eq .Destination "/app"}}{{.Source}}{{end}}{{end}}' 2>/dev/null)
    if [ -z "$now" ] || [ -d "$now" ]; then
      echo "$c was pinned to a removed tree ($src); now on $now"
    else
      echo "$c is STILL pinned to a missing tree ($now) after a recreate attempt - left for a person"
    fi
  done
}

# Outfitting a tree: what a fresh worktree cannot have by definition — the runtime directories from
'''

# --------------------------------------------------------------------------- 2
SCAFFOLD_OLD = r'''  [ -d "$dir" ] || die "no such directory: $dir"
  repair_pointers "$dir" "$CANON/$app"
'''
SCAFFOLD_NEW = r'''  [ -d "$dir" ] || die "no such directory: $dir"
  repair_pointers "$dir" "$CANON/$app"
  # `project_dir` rather than "$CANON/$app": a component's tree leaf is `pie-js` while the project lives
  # at components/pie-js, and a link to a directory that is not there is worse than no link.
  link_deps "$dir" "$(project_dir "$app" 2>/dev/null || echo "$CANON/$app")"
'''

# --------------------------------------------------------------------------- 3
REPAIR_OLD = r'''      for dir in "$ROOT"/*/"$leaf"; do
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
'''
REPAIR_NEW = r'''      for dir in "$ROOT"/*/"$leaf"; do
        [ -d "$dir" ] || continue
        repair_pointers "$dir" "$pd"
        link_deps "$dir" "$pd"
      done
    else
      for pd in "$CANON"/*/ "$CANON"/components/*/ "$CANON"/libs/*/; do
        pd="${pd%/}"
        [ -d "$pd/.git" ] || continue
        leaf="$(basename "$pd")"
        for dir in "$ROOT"/*/"$leaf"; do
          [ -d "$dir" ] || continue
          repair_pointers "$dir" "$pd"
          link_deps "$dir" "$pd"
        done
      done
    fi
'''

# --------------------------------------------------------------------------- 4
GC_OLD = r'''        repair_pointers "$wt" "$projdir"
        br=$(git -C "$wt" branch --show-current 2>/dev/null)
'''
GC_NEW = r'''        repair_pointers "$wt" "$projdir"
        # Backfill: this loop is what the hourly sk-worktree-gc.timer runs over every tree, so a tree
        # the agent server created for itself gets its toolchain here without anyone running anything.
        link_deps "$wt" "$projdir"
        br=$(git -C "$wt" branch --show-current 2>/dev/null)
'''

# --------------------------------------------------------------------------- 5
GCEND_OLD = r'''    # Key directories left empty by earlier removals.
    for keydir in "$ROOT"/*; do
      [ -d "$keydir" ] || continue
      rmdir "$keydir" 2>/dev/null && echo "removed an empty key directory: $keydir"
    done
    echo "cleanup finished"
'''
GCEND_NEW = r'''    # Key directories left empty by earlier removals.
    for keydir in "$ROOT"/*; do
      [ -d "$keydir" ] || continue
      rmdir "$keydir" 2>/dev/null && echo "removed an empty key directory: $keydir"
    done
    # Last, because everything above is what removes trees: a container still mounted on one of them is
    # unusable, and the error it gives names a container breakout rather than a missing directory.
    unpin_orphans
    echo "cleanup finished"
'''

# --------------------------------------------------------------------------- 6
USAGE_OLD = r'''sk-worktree repair [project]                 fix a tree's admin link both ways (all projects if none named)
'''
USAGE_NEW = r'''sk-worktree repair [project]                 fix a tree's admin link both ways, and link its dependencies
'''

CHANGES = [
    ("link_deps and unpin_orphans exist", FUNCS_OLD, FUNCS_NEW),
    ("a new tree gets the project's node_modules", SCAFFOLD_OLD, SCAFFOLD_NEW),
    ("repair links dependencies too", REPAIR_OLD, REPAIR_NEW),
    ("the hourly gc backfills every tree", GC_OLD, GC_NEW),
    ("gc unpins containers left on a removed tree", GCEND_OLD, GCEND_NEW),
    ("usage says what repair now does", USAGE_OLD, USAGE_NEW),
]


def main():
    if not PATH.is_file():
        sys.exit("no such file: %s" % PATH)
    text = io.open(str(PATH), encoding="utf-8").read()

    # "Already applied?" is asked FIRST, and it is not the same question as "is the old text absent?".
    # Two of the anchors below (the comment `scaffold_tree` follows, and `scaffold_tree`'s own first two
    # lines) are deliberately kept in their own replacements, so the old text is still there after a
    # successful patch. Asking `old in text` first therefore re-applied them on a second run and wrote
    # the new functions into the file twice - caught by running this script twice before installing it.
    pending = [(w, o, n) for w, o, n in CHANGES if n not in text and o in text]
    already = [w for w, o, n in CHANGES if n in text]
    missing = [w for w, o, n in CHANGES if n not in text and o not in text]
    if missing:
        sys.exit(
            "refusing: %s - the text this patch knows is not there and neither is its "
            "replacement. The script has moved on; re-read it before patching."
            % ", ".join(missing)
        )
    if not pending:
        print("already patched: %s" % PATH)
        return

    backup = PATH.with_name(PATH.name + ".bak-" + SLUG)
    if not backup.exists():
        shutil.copy2(str(PATH), str(backup))
        print("backup: %s (mode %o)" % (backup, os.stat(str(backup)).st_mode & 0o7777))

    for what, old, new in pending:
        text = text.replace(old, new, 1)
        print("patched: %s" % what)
    for what in already:
        print("already there: %s" % what)

    mode = os.stat(str(PATH)).st_mode
    io.open(str(PATH), "w", encoding="utf-8", newline="\n").write(text)
    os.chmod(str(PATH), mode)
    print("wrote %s (mode kept %o)" % (PATH, mode & 0o7777))


if __name__ == "__main__":
    main()
