#!/usr/bin/env python3
r"""A component room's merge gate can go green: fonts in the runner, a linked tree that runs, links that resolve.

THE MEASUREMENT (2026-09-24, app host 192.168.1.247, sk-run md5 65c1a90e10b87a14ae959fdd61fc6fb4,
pie-js `future` 4994da4)

  * Fonts. node:22-slim (the `node22` toolchain) has no font file at all. `canvas` then measures
    `100px sans-serif` exactly as wide as `10px sans-serif` (190.0 px for "the quick brown fox"), and four
    packages/plugin-text tests fail on `future` itself: 443 tests, 4 failed. The same tree in node:22-slim
    plus fontconfig-config 2.14.1-4 and fonts-dejavu-core 2.37-6 (Debian bookworm, pinned): 443 passed,
    and a per-test JSON diff of the two runs shows exactly those four changing, failed -> passed, and no
    other test id or status different.
  * A linked room tree cannot start. sk-worktree's link_deps gives a room tree
    `node_modules -> ../../../components/pie-js/node_modules`; tool_run mounts the tree at
    /components/pie-js, where that link names itself: `ls` answers "Too many levels of symbolic links",
    `sk-run npm pie-js test --in=0c6429f5` and `--in=00fee4fc` end `---EXIT:216---` after `> vitest run`
    in 1 s, and docker refuses to mount anything over the link (securejoin: too many levels of symbolic
    links).
  * The read-only borrow cannot start either. A tree with no node_modules gets the shared volume
    read-only, and vite-plugin-svelte writes node_modules/.vite/_svelte_metadata.json at startup:
    `EROFS: read-only file system`. A tmpfs over that one directory and the suite runs.
  * The canonical checkout's own node_modules - the one every room's link names - has twelve
    `@pie-js/*` links that are ABSOLUTE, into /workspace/.worktrees/14d01450-.../pie-js/packages/* (Sep 13,
    a tree long deleted; rig-host-2026-09-23-pie-js-workspace-links-point-into-a-deleted-room-tree).
    `npm install --no-audit --fund=false` in the node22 toolchain, as the directory's owner (10001), on a
    copy of that tree changes exactly those twelve entries to `../../packages/<name>` ("changed 12
    packages"), and nothing else: package-lock.json md5 a6e88c14... before and after, package.json equal.
    sk-run had no way to run it: its canonical `install` writes the shared volume, never the checkout.

WHAT CHANGES (sk-run)

  1. tool_image_built: a toolchain with a Dockerfile in /usr/local/lib/sk-images/<name>/ runs on
     `rig-<name>:<md5 of the Dockerfile, 12>`, built on first use under a lock. No Dockerfile, the plain
     image, as before. The node22 Dockerfile (devtools-stacks/app-host-scripts/images/node22/) is
     installed by this script.
  2. A room tree whose node_modules is the rig's link is mounted where the link resolves: at
     /.worktrees/<key>/<leaf>, the Domains layout the host and the canvas both see, with the shared
     volume read-only at the package's canonical node_modules. A link to anything else is refused with
     what it names. `install --in` through the link is refused: that write is what rewrote the canonical
     links.
  3. A tree whose own node_modules lacks the npm script's runner (the shared volume has it) runs on the
     shared volume, and says so on a NOTE line.
  4. Every read-only borrow of a volume gets a tmpfs over its node_modules/.vite, when the volume has one.
  5. `install <component> tree`: `npm install` in the canonical checkout's own node_modules, as its
     owner, in the component's toolchain; package-lock.json must come out byte-identical or it is put
     back and the call exits 3.

Idempotent (the slug is the marker), exact anchors, exits non-zero on a miss before writing, bash -n
before install, temp + os.replace, mode preserved, `.bak-<slug>`, post-install assertions.

Usage:  python3 .a-component-gate-can-go-green.py [--sk-run PATH] [--dockerfile SRC --images DIR]
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SLUG = "a-component-gate-can-go-green"
REPO = Path(__file__).resolve().parent.parent

ap = argparse.ArgumentParser()
ap.add_argument("--sk-run", default=str(REPO / "devtools-stacks" / "app-host-scripts" / "sk-run"))
ap.add_argument("--dockerfile", default="", help="the node22 Dockerfile to install (host run only)")
ap.add_argument("--images", default="/usr/local/lib/sk-images", help="where sk-run looks for Dockerfiles")
opts = ap.parse_args()

SK_RUN = Path(opts.sk_run)
if not SK_RUN.is_file():
    sys.exit("missing %s" % SK_RUN)

src = SK_RUN.read_text(encoding="utf-8")

EDITS = []


def edit(anchor, new, what):
    EDITS.append((anchor, new, what))


# ------------------------------------------------------------------ 1. a toolchain may be a rig-built image
edit('''    php83)  echo "php:8.3-cli" ;;
    *) echo "" ;;
  esac
}
''', '''    php83)  echo "php:8.3-cli" ;;
    *) echo "" ;;
  esac
}

# a-component-gate-can-go-green: a toolchain may be an image the rig builds. With a Dockerfile in
# $SK_IMAGES/<name>/ the call runs on `rig-<name>:<first 12 of that file's md5>`, built here on first use,
# under a lock so that two calls do not build it twice; an edit to the file is a new tag and nothing else
# is. Measured 2026-09-24: node:22-slim has no font, `canvas` then measures `100px sans-serif` as wide as
# `10px`, and four pie-js text tests fail on `future` itself - the node22 Dockerfile adds pinned DejaVu,
# the four pass and the other 439 do not change. No Dockerfile: the plain image, exactly as before.
SK_IMAGES=/usr/local/lib/sk-images

tool_image_built() {
  tib_dir="$SK_IMAGES/$name"
  [ -r "$tib_dir/Dockerfile" ] || return 0
  tib_tag="rig-$name:$(md5sum < "$tib_dir/Dockerfile" | cut -c1-12)"
  if ! docker image inspect "$tib_tag" >/dev/null 2>&1; then
    # fd 7: heavy_guard holds 9 for the whole run and the e2e lease takes 8.
    tib_out="$( { flock -w 600 7 || exit 1
                  docker image inspect "$tib_tag" >/dev/null 2>&1 ||
                    timeout 900 docker build -q -t "$tib_tag" "$tib_dir"; } 7>"/var/lock/sk-image-$name.lock" 2>&1 )" ||
      deny "the $name toolchain image $tib_tag could not be built from $tib_dir/Dockerfile: $(printf '%s' "$tib_out" | tail -n 2 | tr '\\n' ' ')"
    log "built $tib_tag from $tib_dir/Dockerfile"
  fi
  image="$tib_tag"
}

# A read-only dependency volume still has one directory a suite writes on startup: vite-plugin-svelte
# saves node_modules/.vite/_svelte_metadata.json, and a read-only volume answered `EROFS` before a single
# test ran (measured on pie-js, 2026-09-24). A tmpfs over that directory alone; nothing reaches the volume.
vite_cache_tmpfs() {
  vct="$(docker volume inspect -f '{{.Mountpoint}}' "$1" 2>/dev/null)"
  [ -n "$vct" ] && [ -d "$vct/.vite" ] && [ ! -L "$vct/.vite" ] && printf ' --tmpfs %s/.vite' "$2"
  return 0
}

# The npm script's own runner (`vitest` for `vitest run`), when the shared volume has it and the room's
# tree does not - a node_modules that is there but half-installed. Measured 2026-09-23 on 0c6429f5:
# `.bin/vitest -> ../vitest/vitest.mjs` and no `vitest` at all, and the suite ended `---EXIT:216---`.
tree_lacks_runner() {
  [ "$verb" = npm ] || return 0
  tlr="$(python3 -c 'import json, sys
s = str((json.load(open(sys.argv[1])).get("scripts") or {}).get(sys.argv[2]) or "").split()
print(s[0] if s else "")' "$1/package.json" "${arg:-test}" 2>/dev/null)"
  case "$tlr" in ""|*[!A-Za-z0-9._-]*) return 0 ;; esac
  tlr_vol="$(docker volume inspect -f '{{.Mountpoint}}' "$2" 2>/dev/null)"
  [ -n "$tlr_vol" ] && [ -e "$tlr_vol/.bin/$tlr" ] || return 0
  [ -e "$1/node_modules/.bin/$tlr" ] || echo "$tlr"
}
''', "tool_image")

edit('''  [ -n "$image" ] || deny "toolchain '$name' is not on the allowlist"
''', '''  [ -n "$image" ] || deny "toolchain '$name' is not on the allowlist"
  tool_image_built
''', "allowlist")

# ------------------------------------------------------------------ 2. the rig's link resolves in the container
edit('''  workdir="$(tool_workdir "$target")"

  mounts="-v $PROJECTS/components:/components -v $PROJECTS/libs:/libs"
''', '''  workdir="$(tool_workdir "$target")"

  # a-component-gate-can-go-green: a tree whose node_modules is the rig's link (sk-worktree link_deps,
  # `../../../<root>/<pkg>/node_modules`) cannot sit at $workdir: there the link names itself ("Too many
  # levels of symbolic links", `---EXIT:216---` in a second) and docker will not mount over it. It sits
  # where the link resolves instead - /.worktrees/<key>/<leaf>, the Domains layout the host and the
  # canvas see - and the package's canonical node_modules is the shared volume, read-only.
  wt_at="$workdir"
  if [ -n "$wt" ] && [ -L "$wt/node_modules" ]; then
    lk_canon="$(readlink -f "$(app_source "$target")/node_modules" 2>/dev/null)"
    [ -n "$lk_canon" ] && [ "$(readlink -f "$wt/node_modules" 2>/dev/null)" = "$lk_canon" ] ||
      deny "$wt/node_modules links to '$(readlink "$wt/node_modules")', which is not $target's own node_modules - remove the link (the shared volume is used then) or give the tree a real install"
    [ "$verb" = install ] &&
      deny "$wt/node_modules is the rig's link to $target's canonical node_modules: an install through it rewrites the links every room reads (that is how pie-js's @pie-js/* came to point into a deleted tree). Remove the link, then install --in again, to give this room its own"
    wt_at="/.worktrees/$(basename "$(dirname "$wt")")/$(basename "$wt")"
  fi

  mounts="-v $PROJECTS/components:/components -v $PROJECTS/libs:/libs"
''', "linked tree")

edit('''  [ -n "$wt" ] && mounts="$mounts -v $wt:$workdir"
''', '''  [ -n "$wt" ] && mounts="$mounts -v $wt:$wt_at"
''', "tree mount")

edit('''        if [ -d "$wt/node_modules" ] && [ -n "$(ls -A "$wt/node_modules" 2>/dev/null)" ]; then
          :
        elif [ "$verb" = "install" ]; then
          :
        elif docker volume inspect "$vol" >/dev/null 2>&1; then
          mounts="$mounts -v $vol:$workdir/node_modules:ro"
        fi
      elif [ "$pkg" = "$target" ]; then
''', '''        if [ "$wt_at" != "$workdir" ]; then
          # The rig's link, resolved above: the shared volume at the path it names.
          docker volume inspect "$vol" >/dev/null 2>&1 ||
            deny "$wt/node_modules is the rig's link to $target's node_modules, and the shared volume $vol does not exist yet: sk-run install $target"
          mounts="$mounts -v $vol:$workdir/node_modules:ro$(vite_cache_tmpfs "$vol" "$workdir/node_modules")"
        elif [ -d "$wt/node_modules" ] && [ -n "$(ls -A "$wt/node_modules" 2>/dev/null)" ]; then
          lacks="$(tree_lacks_runner "$wt" "$vol")"
          if [ -n "$lacks" ]; then
            echo "NOTE: $wt/node_modules has no working '$lacks' (the shared $vol has it) - this run uses the shared volume, read-only"
            mounts="$mounts -v $vol:$workdir/node_modules:ro$(vite_cache_tmpfs "$vol" "$workdir/node_modules")"
          fi
        elif [ "$verb" = "install" ]; then
          :
        elif docker volume inspect "$vol" >/dev/null 2>&1; then
          mounts="$mounts -v $vol:$workdir/node_modules:ro$(vite_cache_tmpfs "$vol" "$workdir/node_modules")"
        fi
      elif [ "$pkg" = "$target" ] && [ "${TOOL_OWN_DEPS:-}" = yes ]; then
        # `install <component> tree`: the checkout's own node_modules - the one the rooms' links name -
        # visible through the /components mount above, so nothing is mounted over it.
        :
      elif [ "$pkg" = "$target" ]; then
''', "target volume")

edit('''  # component. Say it outright instead, so the log line names the tree this call really read.
}
''', '''  # component. Say it outright instead, so the log line names the tree this call really read.
  workdir="$wt_at"
}
''', "workdir")

edit('''  run docker run --rm $mounts -w "$workdir" \\
''', '''  run docker run --rm $mounts ${TOOL_DOCKER_ARGS:-} -w "$workdir" \\
''', "docker args")

# ------------------------------------------------------------------ 5. install <component> tree
edit('''    heavy_guard -x
    if is_component "$app"; then
      if [ -f "$src/package-lock.json" ]; then
        tool_run "$app" npm ci --no-audit --fund=false
''', '''    [ -z "$arg" ] || [ "$arg" = tree ] || deny "install takes <project> [tree] [--in=<tree id>]"
    heavy_guard -x
    if is_component "$app"; then
      if [ "$arg" = tree ]; then
        # a-component-gate-can-go-green: the canonical checkout's own node_modules, which every room's
        # link names and which no sk-run call wrote before - `install` fills the shared volume. `npm
        # install` against the project's own lock, as the directory's owner: measured on a copy of
        # pie-js's, it rewrites the twelve @pie-js/* links that pointed into a deleted room tree to
        # `../../packages/<name>` and changes nothing else. A lock that comes out different is put back
        # and the call fails: then the tree needs more than this, and a person decides what.
        [ -z "${WT_DIR:-}" ] ||
          deny "install <component> tree is the canonical checkout's own node_modules; a room's tree is install <component> --in=<key>"
        [ -d "$src/node_modules" ] && [ ! -L "$src/node_modules" ] ||
          deny "$src has no node_modules of its own - nothing for the rooms' links to name, so nothing to repair"
        [ -f "$src/package-lock.json" ] ||
          deny "$src has no package-lock.json: npm would resolve today's versions into the node_modules every room links to"
        nm_owner="$(stat -c %u:%g "$src/node_modules")"
        case "$nm_owner" in *[!0-9:]*|"") deny "cannot read the owner of $src/node_modules" ;; esac
        TOOL_OWN_DEPS=yes
        TOOL_DOCKER_ARGS="--user $nm_owner -e HOME=/tmp"
        tool_run "$app" sh -c 'cp package-lock.json /tmp/lock.before && npm install --no-audit --fund=false; rc=$?; cmp -s package-lock.json /tmp/lock.before || { cp /tmp/lock.before package-lock.json; echo "package-lock.json was changed by npm and has been put back: this tree needs more than a relink"; exit 3; }; exit $rc'
      elif [ -f "$src/package-lock.json" ]; then
        tool_run "$app" npm ci --no-audit --fund=false
''', "install tree")

if SLUG in src:
    print("%s: %s already patched" % (SLUG, SK_RUN))
    patched = src
else:
    patched = src
    for anchor, new, what in EDITS:
        n = patched.count(anchor)
        if n != 1:
            sys.exit("anchor '%s': found %d times in %s, expected 1 - it changed since this was measured"
                     % (what, n, SK_RUN))
        patched = patched.replace(anchor, new, 1)

if patched != src:
    fd, tmp = tempfile.mkstemp(dir=str(SK_RUN.parent), prefix=".sk-run.tmp-")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(patched)
    check = subprocess.run(["bash", "-n", tmp], capture_output=True, text=True)
    if check.returncode != 0:
        os.unlink(tmp)
        sys.exit("bash -n refused the patched sk-run: %s" % check.stderr.strip()[:400])
    shutil.copymode(SK_RUN, tmp)
    backup = SK_RUN.with_name(SK_RUN.name + ".bak-" + SLUG)
    if not backup.exists():
        shutil.copy2(SK_RUN, backup)
    os.replace(tmp, SK_RUN)
    print("%s: %s patched (backup %s)" % (SLUG, SK_RUN, backup))

# ------------------------------------------------------------------ the node22 Dockerfile (host run)
if opts.dockerfile:
    df_src = Path(opts.dockerfile)
    if not df_src.is_file():
        sys.exit("missing %s" % df_src)
    body = df_src.read_bytes()
    if b"FROM node:22-slim@sha256:" not in body or b"fonts-dejavu-core=" not in body:
        sys.exit("%s is not the node22 runner Dockerfile this script expects" % df_src)
    dst_dir = Path(opts.images) / "node22"
    dst_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(str(dst_dir.parent), 0o755)
    os.chmod(str(dst_dir), 0o755)
    dst = dst_dir / "Dockerfile"
    if not dst.exists() or dst.read_bytes() != body:
        if dst.exists():
            shutil.copy2(dst, dst.with_name("Dockerfile.bak-" + SLUG))
        fd, tmp = tempfile.mkstemp(dir=str(dst_dir), prefix=".Dockerfile.tmp-")
        with os.fdopen(fd, "wb") as fh:
            fh.write(body)
        os.chmod(tmp, 0o644)
        os.replace(tmp, dst)
        print("%s: %s installed" % (SLUG, dst))
    else:
        print("%s: %s already installed" % (SLUG, dst))
    if dst.read_bytes() != body:
        sys.exit("post-install check failed: %s differs from %s" % (dst, df_src))
    print("  %s md5 %s" % (dst, hashlib.md5(body).hexdigest()))  # noqa: S324

# ------------------------------------------------------------------ post-install assertions
live = SK_RUN.read_text(encoding="utf-8")
for needle in ("tool_image_built() {", "\n  tool_image_built\n", "vite_cache_tmpfs() {", "tree_lacks_runner() {",
               'wt_at="/.worktrees/', '-v $wt:$wt_at', '  workdir="$wt_at"\n}', "${TOOL_DOCKER_ARGS:-}",
               'if [ "$arg" = tree ]; then', "TOOL_OWN_DEPS=yes"):
    if needle not in live:
        sys.exit("post-install check failed: %r is not in %s" % (needle, SK_RUN))
if live.count(SLUG) < 3:
    sys.exit("post-install check failed: the slug marker is missing from %s" % SK_RUN)
if subprocess.run(["bash", "-n", str(SK_RUN)]).returncode != 0:
    sys.exit("post-install check failed: bash -n")
if not os.access(str(SK_RUN), os.X_OK):
    sys.exit("post-install check failed: %s lost its mode" % SK_RUN)
print("  %s md5 %s" % (SK_RUN, hashlib.md5(live.encode("utf-8")).hexdigest()))  # noqa: S324
