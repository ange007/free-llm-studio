#!/usr/bin/env python3
"""rig-host-68: make `--in=<key>` mean the room's own tree for a component too.

Measured on 192.168.1.247 (VM 105), 2026-09-14, against the live
`/usr/local/bin/sk-run` (md5 4a6c4a907b8881ef43de9c7e62f2a7be, the byte the
repo mirror now carries):

  * `grep -n SRC /usr/local/bin/sk-run` -> exactly one line, `360: export SRC="$WT_DIR"`.
    Nothing in the script ever reads it; only kontrl's and vicus's
    `docker-compose.worktree.yml` do, through compose's own variable substitution.
  * `tool_run()` - the only thing a component's `npm`/`install` reaches - recomputes
    its path with `app_source()`, which returns `$PROJECTS/components/$pkg` or
    `$PROJECTS/libs/$pkg` and never `$WT_DIR`.  So
    `npm pie-js build --in=01638acd` validated 01638acd's tree, then built
    `components/pie-js`, which stands `On branch future`.
  * Two live rooms are on the same component on different branches right now:
    `.worktrees/01638acd.../pie-js` on
    `task/components-pie-js-pie-js-15-a-placed-object-is-01638acd` (298 entries of
    its own `node_modules`, zero absolute symlinks in the whole tree) and
    `.worktrees/45359022.../pie-js` on the `-45359022` branch.  Both were proving
    `future` instead of themselves.

Four things this changes, all of them inside the component path except the two
key checks, which apply to every caller and which no key in use can fail:

1. `--in=.` / `--in=..` / any key containing `..` is refused.  The old character
   class (`*[!a-zA-Z0-9._-]*`) let `..` through: harmless while `$WT_DIR` was only
   a compose variable, not harmless the moment it becomes a bind-mount source.
2. The resolved tree must sit inside the trees root.  A worktree directory is
   created by the agent server as uid 10001; a symlink out of the root would
   otherwise name the mount source.  (`readlink -f` is a no-op on the real path
   here - measured - so kontrl/vicus see the same `$SRC` as before.)
3. `sk-worktree prep` is a Laravel scaffold (storage/framework/*, bootstrap/cache,
   .env, Passport keys).  It ran for components too, because a component has no
   `.env` and the test is `[ -f "$WT_DIR/.env" ] ||`.  Measured: one call of
   `npm pie-js type-check --in=01638acd` created `storage/` and `bootstrap/` inside
   a live room's pie-js tree (removed again by hand).  It is now skipped for
   components, which have nothing to prep.
4. `tool_run()` takes the room's tree as its source and bind-mounts it over the
   package's own path in the container.  `/components` and `/libs` stay canonical
   underneath, so a neighbour imported by `file:../<neighbour>` still resolves;
   docker orders nested destinations itself (verified on this host with busybox:
   the inner mount wins whichever order the flags are given in).
   `node_modules` follows the tree: its own when it has one, otherwise the shared
   `nodedeps_<pkg>` volume **read-only** - the same fallback shape `sk-worktree`'s
   own header already describes for vendor/node_modules - except for `install`,
   whose job is to write, and which writes into the room's own tree.  Nothing is
   duplicated per key: with 5.3G free of 32G there is no room for that, and the
   room's 298MB `node_modules` already exists.

Plus two repairs the above would otherwise trip over:

5. Verbs a component cannot serve now say so.  `tests`, `e2e`, `migrate`, `status`
   and the rest all end in `run()`'s `cd "$dir"` with `$dir=/opt/stacks/<pkg>`,
   which does not exist for a component - the caller got
   `DENIED: cannot enter /opt/stacks/pie-js`, which reads like a broken host
   rather than a wrong request.  `run_e2e` is one of the three MCP tools this
   task names, so this is the "or refuse plainly" half of its acceptance.
6. `tool_run()`'s dependency loop used `dir` as its loop variable and `run()`
   then `cd`-ed into whatever the loop happened to leave there - the last
   directory under `libs/`.  That is why a component call worked at all despite
   `/opt/stacks/<pkg>` not existing.  The loop variable is renamed and `dir` is
   set on purpose.

Idempotent: each replacement asserts the exact current text and the script
reports "already patched" and changes nothing if it is not found.

Usage:  python3 rig/.rig-host-68-worktree-source-for-components.py [path-to-sk-run]
Default path is the repo mirror devtools-stacks/app-host-scripts/sk-run.
A backup is written next to the file as <name>.bak-worktree-source-for-components,
with the original mode preserved - this is an executable forced-command script.
"""
import io
import os
import pathlib
import shutil
import sys

SLUG = "worktree-source-for-components"

DEFAULT = (
    pathlib.Path(__file__).resolve().parent.parent
    / "devtools-stacks"
    / "app-host-scripts"
    / "sk-run"
)

PATH = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT

# --------------------------------------------------------------------------- 1
KEY_OLD = """if [ -n "$WT_KEY" ]; then
  case "$WT_KEY" in
    *[!a-zA-Z0-9._-]*) deny "bad worktree key" ;;
  esac
fi
"""
KEY_NEW = """if [ -n "$WT_KEY" ]; then
  case "$WT_KEY" in
    *[!a-zA-Z0-9._-]*) deny "bad worktree key" ;;
    # `.` and `..` pass the character class above, and `--in=..` would then name the directory the trees
    # root sits in. That was inert while the key only chose a compose variable and a database name; it is
    # not inert now that it chooses a mount source.
    .|..|*..*) deny "bad worktree key" ;;
  esac
fi
"""

# --------------------------------------------------------------------------- 2,3
DIR_OLD = """  [ -d "$WT_DIR" ] || deny "worktree $WT_DIR does not exist"
  # The database key comes from the short name: hyphens inside a database name are awkward, and eight
  # characters of the id are unique across our tasks.
  WT_KEY="$(echo "$WT_KEY" | cut -c1-8)"
  # The worktree may not have been created by sk-worktree: the agent server makes its own, and such a
  # tree has no runtime directories, no .env and no Passport keys — the very first test fails with
  # "Please provide a valid cache path". The fix-up is idempotent: it copies only what is missing.
  [ -f "$WT_DIR/.env" ] || /usr/local/bin/sk-worktree prep "$app" "$WT_DIR" >/dev/null 2>&1 || true
"""
DIR_NEW = """  [ -d "$WT_DIR" ] || deny "worktree $WT_DIR does not exist"
  # This path is a mount source for a component, so it has to be the tree it claims to be and not a link
  # out of the root. The trees are created by the agent server as another user; resolving the path and
  # requiring it to stay inside the root is what keeps the key from naming somebody else's directory.
  # On this host `readlink -f` returns the path unchanged, so kontrl and vicus get the same $SRC as before.
  WT_ROOT_REAL="$(readlink -f "$WT_ROOT" 2>/dev/null)"
  WT_REAL="$(readlink -f "$WT_DIR" 2>/dev/null)"
  [ -n "$WT_ROOT_REAL" ] && [ -n "$WT_REAL" ] || deny "worktree '$WT_KEY' cannot be resolved"
  case "$WT_REAL/" in
    "$WT_ROOT_REAL"/*) : ;;
    *) deny "worktree '$WT_KEY' resolves outside the trees root" ;;
  esac
  WT_DIR="$WT_REAL"
  # The database key comes from the short name: hyphens inside a database name are awkward, and eight
  # characters of the id are unique across our tasks.
  WT_KEY="$(echo "$WT_KEY" | cut -c1-8)"
  # The worktree may not have been created by sk-worktree: the agent server makes its own, and such a
  # tree has no runtime directories, no .env and no Passport keys — the very first test fails with
  # "Please provide a valid cache path". The fix-up is idempotent: it copies only what is missing.
  #
  # Only for an application. `prep` is a Laravel scaffold, and the test for "already prepped" is the
  # absence of `.env` — which a component never has, so it ran on every single component call and left
  # `storage/framework/...` and `bootstrap/cache` inside a Vue package's tree (measured on pie-js).
  is_component "$app" ||
    [ -f "$WT_DIR/.env" ] || /usr/local/bin/sk-worktree prep "$app" "$WT_DIR" >/dev/null 2>&1 || true
"""

# --------------------------------------------------------------------------- 5
VERB_OLD = """dir="$STACKS/$app"
# A component has no stack of its own: `tool_run` builds its container from the declared toolchain.
if ! is_component "$app"; then
  [ -f "$dir/docker-compose.yml" ] || deny "no compose file for '$app'"
fi
"""
VERB_NEW = """dir="$STACKS/$app"
# A component has no stack of its own: `tool_run` builds its container from the declared toolchain.
if ! is_component "$app"; then
  [ -f "$dir/docker-compose.yml" ] || deny "no compose file for '$app'"
else
  # ...and therefore nothing else can run for it. Every other verb ends in `docker compose` against a
  # file that is not there, after `run` has tried to `cd /opt/stacks/<pkg>` — the caller saw
  # "DENIED: cannot enter /opt/stacks/pie-js", which reads like a broken host instead of a wrong request.
  case "$verb" in
    npm|install) : ;;
    *) deny "'$app' is a component: it has no compose stack, so there is nothing for '$verb' to run against (components take: npm, install)" ;;
  esac
fi
"""

# --------------------------------------------------------------------------- 4,6
RUN_OLD = """# One container for one call. The whole components directory is mounted because a package may depend on its
# neighbour by path (`file:../<neighbour>`) and then imports the neighbour's source; `node_modules` lives in
# a named volume per package, never in the source tree, which is synced to MEGA.
tool_run() {
  target="$1"; shift
  src="$(app_source "$target")"
  name="$(tool_of "$src")"
  [ -n "$name" ] || deny "'$target' declares no toolchain and has neither package.json nor composer.json"
  image="$(tool_image "$name")"
  [ -n "$image" ] || deny "toolchain '$name' is not on the allowlist"

  mounts="-v $PROJECTS/components:/components -v $PROJECTS/libs:/libs"
  for root in components libs; do
    for dir in "$PROJECTS"/$root/*/; do
      pkg="$(basename "$dir")"
      [ -f "$dir/package.json" ] || continue
      case "$pkg" in *[!a-zA-Z0-9._-]*) continue ;; esac
      if [ "$pkg" = "$target" ]; then
        docker volume create "nodedeps_$pkg" >/dev/null 2>&1
        mounts="$mounts -v nodedeps_$pkg:/$root/$pkg/node_modules"
      elif docker volume inspect "nodedeps_$pkg" >/dev/null 2>&1; then
        mounts="$mounts -v nodedeps_$pkg:/$root/$pkg/node_modules:ro"
      fi
    done
  done

  run docker run --rm $mounts -w "$(tool_workdir "$target")" \\
    -e NODE_OPTIONS=--max-old-space-size=1024 -e CI=1 "$image" "$@"
}
"""
RUN_NEW = """# The source this call is actually about: the room's own tree when `--in=<key>` named one and the package is
# a component, the canonical checkout otherwise. `app_source` stays canonical on purpose — it answers "where
# does this package live", which is also the question `new-app` and the allowlist ask.
call_source() {
  if [ -n "${WT_DIR:-}" ] && is_component "$1"; then echo "$WT_DIR"; else app_source "$1"; fi
}

# One container for one call. The whole components directory is mounted because a package may depend on its
# neighbour by path (`file:../<neighbour>`) and then imports the neighbour's source; `node_modules` lives in
# a named volume per package, never in the source tree, which is synced to MEGA.
tool_run() {
  target="$1"; shift
  src="$(call_source "$target")"
  name="$(tool_of "$src")"
  [ -n "$name" ] || deny "'$target' declares no toolchain and has neither package.json nor composer.json"
  image="$(tool_image "$name")"
  [ -n "$image" ] || deny "toolchain '$name' is not on the allowlist"

  # Set only when this call runs in a room's own tree; every decision below reads it rather than asking
  # about the key again.
  wt=""
  [ -n "${WT_DIR:-}" ] && [ "$src" = "$WT_DIR" ] && wt="$WT_DIR"
  workdir="$(tool_workdir "$target")"

  mounts="-v $PROJECTS/components:/components -v $PROJECTS/libs:/libs"
  # The room's tree goes on top of the canonical one at this package's own path. Docker orders nested
  # destinations itself, so /components and /libs stay canonical for the neighbours a package may import
  # by path, while the package under test is the branch the room actually stands on — which is the whole
  # point of the key the caller sent and which used to be validated and then dropped.
  [ -n "$wt" ] && mounts="$mounts -v $wt:$workdir"

  for root in components libs; do
    # Not `dir`: `run` below does `cd "$dir"`, and this loop used to decide, by accident, which directory
    # that was.
    for pkgdir in "$PROJECTS"/$root/*/; do
      pkg="$(basename "$pkgdir")"
      [ -f "$pkgdir/package.json" ] || continue
      case "$pkg" in *[!a-zA-Z0-9._-]*) continue ;; esac
      if [ "$pkg" = "$target" ] && [ -n "$wt" ]; then
        # The tree's own node_modules is the room's own: already installed by its own agent, workspace-linked
        # with relative links that stay inside the tree (measured on 01638acd: 302 entries, no absolute link
        # anywhere in the tree). Leave it alone. A tree that has none borrows the shared volume read-only —
        # enough to run, never enough for one room's install to land in another's. `install` is the exception:
        # writing is its whole job, and it writes into the room's own tree, where the room's own agent would
        # have written anyway. Nothing is duplicated per key; there is no disk for that.
        if [ -d "$wt/node_modules" ] && [ -n "$(ls -A "$wt/node_modules" 2>/dev/null)" ]; then
          :
        elif [ "$verb" = "install" ]; then
          :
        elif docker volume inspect "nodedeps_$pkg" >/dev/null 2>&1; then
          mounts="$mounts -v nodedeps_$pkg:$workdir/node_modules:ro"
        fi
      elif [ "$pkg" = "$target" ]; then
        docker volume create "nodedeps_$pkg" >/dev/null 2>&1
        mounts="$mounts -v nodedeps_$pkg:/$root/$pkg/node_modules"
      elif docker volume inspect "nodedeps_$pkg" >/dev/null 2>&1; then
        mounts="$mounts -v nodedeps_$pkg:/$root/$pkg/node_modules:ro"
      fi
    done
  done

  # The container's working directory is `-w`; this is only the host's, and `run` needs one that exists.
  # It used to be whatever the loop above left behind, because /opt/stacks/<pkg> does not exist for a
  # component. Say it outright instead, so the log line names the tree this call really read.
  dir="$src"
  run docker run --rm $mounts -w "$workdir" \\
    -e NODE_OPTIONS=--max-old-space-size=1024 -e CI=1 "$image" "$@"
}
"""

# The `install` verb checks package.json/package-lock.json before handing over to tool_run; it has to
# look at the same tree tool_run will read, or a lock file that only the canonical checkout has decides
# between `npm ci` and `npm install` for a branch that does not have one.
INSTALL_OLD = """    src="$(app_source "$app")"
    [ -f "$src/package.json" ] || deny "'$app' has no package.json — nothing to install"
"""
INSTALL_NEW = """    src="$(call_source "$app")"
    [ -f "$src/package.json" ] || deny "'$app' has no package.json — nothing to install"
"""

CHANGES = [
    ("worktree key cannot be . or ..", KEY_OLD, KEY_NEW),
    ("worktree path confined to the trees root; prep skipped for components", DIR_OLD, DIR_NEW),
    ("a component refuses the verbs it cannot serve", VERB_OLD, VERB_NEW),
    ("tool_run reads the room's own tree", RUN_OLD, RUN_NEW),
    ("install looks at the tree it will install into", INSTALL_OLD, INSTALL_NEW),
]


def main():
    if not PATH.is_file():
        sys.exit("no such file: %s" % PATH)
    text = io.open(PATH, encoding="utf-8").read()

    pending = [(what, old, new) for what, old, new in CHANGES if old in text]
    already = [what for what, old, new in CHANGES if old not in text and new in text]
    missing = [
        what for what, old, new in CHANGES if old not in text and new not in text
    ]
    if missing:
        sys.exit(
            "refusing: %s — the text this patch knows is not there and neither is its "
            "replacement. The script has moved on; re-read it before patching."
            % ", ".join(missing)
        )
    if not pending:
        print("already patched: %s" % PATH)
        return

    backup = PATH.with_name(PATH.name + ".bak-" + SLUG)
    if not backup.exists():
        # copy2 keeps the mode: this is an executable forced command, and a copy that lost its
        # mode would be a backup nobody could restore by moving it back.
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
