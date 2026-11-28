# shellcheck shell=bash
# sk-run-tools.sh - toolchain, mounts and dependency helpers of sk-run (sourced by it, never run alone).
# Functions and constants only; they read sk-run's globals ($verb, $arg, $WT_DIR, $PROJECTS, ...) at call time.
# Installed beside sk-validate.py as /usr/local/lib/sk-run-tools.sh.

# The dependency volume of a package. Docker allows `[a-zA-Z0-9][a-zA-Z0-9_.-]*` - no `@` - so a scope
# gets `_at_` in its place (`@foundation` -> nodedeps__at_foundation); every other package keeps the
# volume name it always had. Without one, `npm install` writes node_modules into the MEGA-synced tree.
dep_volume() {
  case "$1" in @*) echo "nodedeps__at_${1#@}" ;; *) echo "nodedeps_$1" ;; esac
}

# The toolchains a project may ask for, by short name: the installed toolchain packs (sk-toolchains/<name>/pack.toml,
# read by rigpacks.py - the one owner, beside this file; the image table before 2026-10-25); asking for anything that
# is not a pack is refused, because the image is the one thing a caller could otherwise use to run arbitrary code as
# root on this host. A name that is not the pack-name shape never reaches the file system.
RIG_PACKS_PY="${RIG_PACKS_PY:-$(dirname "${BASH_SOURCE[0]}")/rigpacks.py}"
tool_image() {
  python3 "$RIG_PACKS_PY" base "$1" 2>/dev/null || echo ""
}

# a-component-gate-can-go-green: a toolchain may be an image the rig builds. With a Dockerfile in its
# pack the call runs on `rig-<name>:<first 12 of that file's md5>`, built here on first use,
# under a lock so that two calls do not build it twice; an edit to the file is a new tag and nothing else
# is. Measured 2026-09-24: node:22-slim has no font, `canvas` then measures `100px sans-serif` as wide as
# `10px`, and four pie-js text tests fail on `future` itself - the node22 Dockerfile adds pinned DejaVu,
# the four pass and the other 439 do not change. No Dockerfile: the plain image, exactly as before.
# 2026-10-23: one builder for this script and for proj-test, which runs the same image (rigpacks.py since
# 2026-10-25), and it moves the pack's stable names (image.aliases) onto the build. The browser's libraries are in the
# one node image, so `e2e` no longer asks for a variant of its own.
# 2026-11-25 (packs on demand): an image is here only while active work needs it, so a call may meet it missing. It is never built
# inside the call any more (a room's tool call waited up to 16 minutes, or failed raw): `rigpacks.py ready` starts the background warm-up
# and the call answers that the toolchain is being prepared - wait and retry, do not install it (packdemand.cold_answer, exit 3).
tool_image_built() {
  tib_out="$(timeout 120 python3 "$RIG_PACKS_PY" ready "$name" 2>&1)"
  tib_rc=$?
  [ "$tib_rc" != 3 ] || deny "$(printf '%s\n' "$tib_out" | tail -n 1)"
  [ "$tib_rc" = 0 ] ||
    deny "the $name toolchain image could not be built: $(printf '%s' "$tib_out" | tail -n 2 | tr '\n' ' ')"
  image="$(printf '%s\n' "$tib_out" | tail -n 1)"
  [ "$(printf '%s\n' "$tib_out" | wc -l)" -gt 1 ] && log "$(printf '%s\n' "$tib_out" | head -n 1)"
  return 0
}

# A read-only dependency volume still has one directory a suite writes on startup: vite-plugin-svelte
# saves node_modules/.vite/_svelte_metadata.json, and a read-only volume answered `EROFS` before a single
# test ran (measured on pie-js, 2026-09-24). A tmpfs over that directory alone; nothing reaches the volume.
vite_cache_tmpfs() {
  vct="$(docker volume inspect -f '{{.Mountpoint}}' "$1" 2>/dev/null)"
  [ -n "$vct" ] && [ -d "$vct/.vite" ] && [ ! -L "$vct/.vite" ] && printf ' --tmpfs %s/.vite' "$2"
  return 0
}

# What a room tree's own node_modules lacks that the shared volume has: a node_modules that is there but
# half-installed. The npm script's runner first (measured 2026-09-23 on 0c6429f5: `.bin/vitest ->
# ../vitest/vitest.mjs` and no `vitest`, `---EXIT:216---`), then every dependency the tree's own
# package.json files declare, by its entry file (a-component-gate-can-go-green-deps, 2026-09-24:
# af4b7d15 had no `fabric` and died of `Bus error` in a second; 0b043ca4 had fabric 6.9.1 without the
# `dist/index.min.mjs` its exports name, and 35 of 37 files failed to collect). A dependency the volume
# does not have either is the room's own new one and is not counted. Prints the names, or nothing.
tree_lacks_deps() {
  tld_vol="$(docker volume inspect -f '{{.Mountpoint}}' "$2" 2>/dev/null)"
  [ -n "$tld_vol" ] || return 0
  python3 - "$1" "$tld_vol" "$verb" "${arg:-test}" 2>/dev/null <<'TLD_PY'
import glob, json, os, sys
tree, vol, verb, script = sys.argv[1:5]

def load(p):
    try:
        with open(p) as fh:
            return json.load(fh)
    except Exception:
        return {}

def entry(pj):
    def pick(x):
        if isinstance(x, str):
            return x
        if isinstance(x, dict):
            for k in ("import", "default", "require", "node"):
                got = pick(x.get(k))
                if got:
                    return got
        return None
    exp = pj.get("exports")
    got = pick(exp.get(".") if isinstance(exp, dict) and "." in exp else exp)
    return got or pj.get("module") or pj.get("main") or "index.js"

def whole(base, name):
    d = os.path.join(base, name)
    pj = load(os.path.join(d, "package.json"))
    if not pj:
        return False
    e = entry(pj)
    if not isinstance(e, str) or os.path.isabs(e) or ".." in e.split("/"):
        return True
    # A package with no entry file of its own at all (a CLI, a types-only one) is judged by package.json.
    if not any(k in pj for k in ("exports", "module", "main")) and not os.path.exists(os.path.join(d, "index.js")):
        return True
    return os.path.exists(os.path.join(d, e))

root = load(os.path.join(tree, "package.json"))
lacks = []
if verb == "npm":
    words = str((root.get("scripts") or {}).get(script) or "").split()
    run = words[0] if words else ""
    if run and os.path.exists(os.path.join(vol, ".bin", run)) and not os.path.exists(os.path.join(tree, "node_modules", ".bin", run)):
        lacks.append(run)
dirs = [tree]
ws = root.get("workspaces") or []
if isinstance(ws, dict):
    ws = ws.get("packages") or []
for pat in ws:
    if isinstance(pat, str) and ".." not in pat and not pat.startswith("/"):
        dirs += [d for d in sorted(glob.glob(os.path.join(tree, pat))) if os.path.isfile(os.path.join(d, "package.json"))]
local = set(filter(None, (load(os.path.join(d, "package.json")).get("name") for d in dirs)))
for d in dirs:
    pj = load(os.path.join(d, "package.json"))
    for field in ("dependencies", "devDependencies"):
        for name in (pj.get(field) or {}):
            if name in local or name in lacks or name.startswith("@types/"):
                continue
            if whole(os.path.join(d, "node_modules"), name) or whole(os.path.join(tree, "node_modules"), name):
                continue
            if whole(vol, name):
                lacks.append(name)
if lacks:
    print(" ".join(lacks[:6]) + (" (+%d more)" % (len(lacks) - 6) if len(lacks) > 6 else ""))
    # The workspace packages' own node_modules would still shadow the volume: say which exist.
    for d in dirs[1:]:
        nm = os.path.join(d, "node_modules")
        if os.path.isdir(nm) and not os.path.islink(nm):
            print("nested:" + os.path.relpath(nm, tree))
TLD_PY
  return 0
}

# The rig's own directory in a project: `.freellm/`, and `.rig/` after it - the name it had until
# 2026-09-23, still read so that no project breaks before its owner renames it (`apps` says which ones).
rig_decl_file() {
  for rig_dir in .freellm .rig; do
    [ -r "$1/$rig_dir/$2" ] && { echo "$1/$rig_dir/$2"; return 0; }
  done
  return 0
}

# What the project says it needs, or what its files imply: the built-in pack (node22, php83) the rig's own node/php runner runs it on.
# A `.freellm/toolchain` keeps the choice in the repository, where the code that needs it lives; without one, the packs' own `[detect]`
# decides (rigpacks.py runner-pack, packspec.runner_pack: the one rule, no file names here).
#
# `$2` is where the DECLARATION is read from: the canonical checkout (the base), never a room's own tree - a room
# that writes its own `.freellm/toolchain` would choose the container its own gate runs in. The files that imply a
# toolchain (package.json, composer.json) are still looked for in `$1`, the tree the call is about.
tool_of() {
  src="$1"
  to_out="$(python3 "$RIG_PACKS_PY" runner-pack "$1" "${2:-$1}" 2>&1)" ||
    deny "bad toolchain name in $(rig_decl_file "${2:-$1}" toolchain): $(printf '%s' "$to_out" | tail -n 1)"
  echo "$to_out"
}

# The suite a run of the rig's own node/php runner is, said as its first line (`---SUITE pack=<name>@<md5> suite= parser= tree=---`):
# the rig reads the output with the parser it names (rigcore.actions.parsers). A verb sets SK_SUITE="<family> <suite> <parser|auto>"
# (`auto`: the pack's own for the suite - vitest or jest from the project's package.json for a unit run) and `run` prints the line for
# the tree ($2); the pack is the one tool_mounts chose ($name) for a library, the family's default for an application's stack.
SK_SUITE=""
suite_header() {
  set -- $1 "$2"
  python3 "$RIG_PACKS_PY" header "${name:-$1}" "$2" "$3" "$4" 2>/dev/null || true
}

# The second member of `.rig/`, beside the toolchain above and for the same reason: what the project
# asks to become, kept in the repository next to the code, rather than in a list on one host that
# drifts the moment a project is renamed. One `key: value` per line, `#` comments:
#
#     kind:  php | static      what `new-app` may build - and the only two it accepts
#     serve: <subdirectory>    optional, relative to this project's root
#     name:  <stack name>      optional, default this project's own directory leaf
#
# Parsed, never sourced. This file comes out of a repository and this script is a forced command
# that can create containers; every value it yields still goes through the same checks the
# positional arguments have always gone through.
rig_deploy_field() {
  f="$(rig_decl_file "$1" deploy)"
  [ -n "$f" ] || return 0
  sed -n "s/#.*//; s/^[[:space:]]*$2[[:space:]]*:[[:space:]]*//p" "$f" \
    | head -n 1 | tr -d "[:space:]"
}

# Which project's declaration is about the stack called $1. Its own directory first - a top-level
# project declaring itself is the ordinary case - then the one project anywhere under $PROJECTS
# whose declaration names this stack, which is how a component reaches a stack it may not share a
# name with (`is_project_app` refuses `new-app pie-js`, and that is why `pie-js-demo` exists).
declaring_project() {
  if [ -f "$PROJECTS/$1/compose.demo.yaml" ] || [ -n "$(rig_decl_file "$PROJECTS/$1" deploy)" ]; then
    echo "$PROJECTS/$1"; return
  fi
  for base in "$PROJECTS"/*/ "$PROJECTS"/components/*/ "$PROJECTS"/libs/*/; do
    [ -n "$(rig_decl_file "${base%/}" deploy)" ] || continue
    [ "$(rig_deploy_field "${base%/}" name)" = "$1" ] || continue
    echo "${base%/}"
    return
  done
  # A project that ships `compose.demo.yaml` needs no name declared anywhere: its stack is
  # `<project>-demo`, because the project's own name is already the project's.
  case "$1" in
    *-demo)
      for base in "$PROJECTS"/*/ "$PROJECTS"/components/*/ "$PROJECTS"/libs/*/; do
        [ "$(basename "$base")" = "${1%-demo}" ] && [ -f "${base}compose.demo.yaml" ] || continue
        echo "${base%/}"
        return
      done
      ;;
  esac
}

# The source this call is actually about: the room's own tree when `--in=<key>` named one and the package is
# a component, the canonical checkout otherwise. `app_source` stays canonical on purpose — it answers "where
# does this package live", which is also the question `new-app` and the allowlist ask.
call_source() {
  if [ -n "${WT_DIR:-}" ] && is_component "$1"; then echo "$WT_DIR"; else app_source "$1"; fi
}

# A test result names what it tested (rig-apphost-2026-10-23-sk-run-tests-warns-on-a-dirty-canonical-tree). `sk-run tests vicus` runs the
# canonical tree as it stands - another session's uncommitted edits included - and five failures came from those edits while nothing said
# so. `tree_report_head <tree> <label>` prints, before the run, the commit and the uncommitted paths (modified, deleted, new and
# untracked; ignored files are not dirt) and sets TREE_DIRTY; `tree_report_foot` repeats the verdict at the end, right before
# ---EXIT:, where a reader of the tail of the output sees it. A clean tree gets one line, a dirty one the marker "tested a dirty tree".
TREE_DIRTY=0; TREE_SHA=""; TREE_PATH=""; TREE_CLEAN=no
tree_report_head() {
  local tree="$1" label="$2" rows
  TREE_DIRTY=0; TREE_SHA=""; TREE_PATH="$tree"; TREE_CLEAN=no
  git -c safe.directory='*' -C "$tree" rev-parse --git-dir >/dev/null 2>&1 || return 0
  TREE_SHA="$(git -c safe.directory='*' -C "$tree" rev-parse --verify HEAD 2>/dev/null)" || return 0
  rows="$(timeout 30 git -c safe.directory='*' -C "$tree" status --porcelain --untracked-files=normal 2>/dev/null)" || return 0
  TREE_DIRTY="$(printf '%s' "$rows" | grep -c . || true)"
  if [ "$TREE_DIRTY" -eq 0 ]; then
    TREE_CLEAN=yes
    echo "tested: $label $tree at commit ${TREE_SHA:0:9}, clean"
    return 0
  fi
  echo "NOTE: tested a dirty tree - the $label $tree is at commit ${TREE_SHA:0:9} plus $TREE_DIRTY uncommitted path(s); a failure may come from them, not from the commit:"
  printf '%s\n' "$rows" | head -n 12 | sed 's/^/    /'
  [ "$TREE_DIRTY" -le 12 ] || echo "    ... and $((TREE_DIRTY - 12)) more"
}
tree_report_foot() {
  local final rows tested=unverified
  [ "${TREE_DIRTY:-0}" -eq 0 ] || echo "NOTE: tested a dirty tree - this result is of commit ${TREE_SHA:0:9} plus $TREE_DIRTY uncommitted path(s) (listed at the top), not of the commit alone"
  [ -z "${LIB_PROBE_LINE:-}" ] || echo "$LIB_PROBE_LINE"          # a consumer check's proof that the library tree was the one mounted (lib_overlay_setup)
  if [ -n "$TREE_PATH" ]; then
    if [ "$TREE_CLEAN" = yes ] &&
       final="$(git -c safe.directory='*' -C "$TREE_PATH" rev-parse --verify HEAD 2>/dev/null)" &&
       [ "$final" = "$TREE_SHA" ] &&
       rows="$(timeout 30 git -c safe.directory='*' -C "$TREE_PATH" status --porcelain --untracked-files=normal 2>/dev/null)" &&
       [ -z "$rows" ]; then
      tested="$TREE_SHA"
    fi
    printf '\n---TESTED-HEAD:%s---\n' "$tested"
  fi
  return 0
}

# Dependencies a room's tree borrows are only right when they were installed from the lock the tree names.
# `lock_sha` is the one comparison (a hash of one file: milliseconds, nothing slowed when the locks agree).
lock_sha() {
  [ -f "$1" ] && sha256sum "$1" | cut -d' ' -f1
  return 0
}

# A LIBRARY that by convention does not commit its lock: composer.json says it is a library AND git ignores its
# composer.lock. Only then does `install` resolve from the manifest instead of refusing. The rule, in full:
#   - library: "type": "library", or no "type" at all together with none of the application markers (an `artisan`
#     file, bootstrap/app.php, public/index.php) - "project", "metapackage" and every other type are not;
#   - convention: `git check-ignore composer.lock` in the tree says the lock is ignored. A lock that is committed is
#     the tree's own and goes the old way (composer install from it); an application without a lock stays refused.
# $1 the tree. Succeeds (0) only for both. (Node: see the note at the `install` verb - not the same convention.)
lib_unlocked() {
  [ -f "$1/composer.json" ] || return 1
  python3 - "$1" <<'PYEOF' || return 1
import json, os, sys
root = sys.argv[1]
try:
    with open(os.path.join(root, "composer.json")) as fh:
        kind = json.load(fh).get("type")
except (OSError, ValueError, AttributeError):
    sys.exit(1)
if kind is not None and kind != "library":
    sys.exit(1)
if kind is None and any(os.path.exists(os.path.join(root, m)) for m in ("artisan", "bootstrap/app.php", "public/index.php")):
    sys.exit(1)
PYEOF
  git -c safe.directory='*' -C "$1" check-ignore -q composer.lock 2>/dev/null
}

# The key a resolved library's vendor/ is cached under: a file whose CONTENT is composer.json + the toolchain's name
# + the age bucket, so slotenv's lock hash (the hash of that content) is the key. The bucket is
# days-since-epoch divided by LIB_RESOLVE_MAX_AGE_DAYS (default 7): the same manifest resolves once per bucket, so
# runs within it are reproducible and the next bucket picks up what was released since. $1 the tree, $2 the toolchain.
lib_key_file() {
  lk_age="${LIB_RESOLVE_MAX_AGE_DAYS:-7}"
  case "$lk_age" in ""|*[!0-9]*|0) lk_age=7 ;; esac
  lk_file="$(mktemp)"
  { cat "$1/composer.json"; printf '\ntoolchain=%s\nbucket=%s\n' "$2" "$(( $(date +%s) / 86400 / lk_age ))"; } > "$lk_file"
  echo "$lk_file"
}

# One line per top-level require of the tree's composer.json (php and ext-* excluded): the version the tree's
# composer.lock resolved it to, so a result names what it ran against. $1 the tree.
lib_resolved_versions() {
  python3 - "$1" <<'PYEOF'
import json, os, sys
root = sys.argv[1]
try:
    man = json.load(open(os.path.join(root, "composer.json")))
    lock = json.load(open(os.path.join(root, "composer.lock")))
except (OSError, ValueError):
    sys.exit(0)
pkgs = [p for k in ("packages", "packages-dev") for p in lock.get(k, [])]
have = {}
for p in pkgs:                                   # a package a monorepo replaces is named by the package that replaces it
    for r in p.get("replace", {}):
        have.setdefault(r.lower(), "%s (replaced by %s)" % (p.get("version", "?"), p["name"]))
for p in pkgs:
    have[p["name"].lower()] = p.get("version", "?")
for sect in ("require", "require-dev"):
    for name in sorted(man.get(sect, {})):
        if name == "php" or name.startswith(("ext-", "lib-")):
            continue
        print("resolved %s %s %s" % (sect, name, have.get(name.lower(), "not in the lock")))
PYEOF
}

# The directory to lay over a PHP tree's vendor/, or nothing when none is right for it. $1 the tree, $2 the
# canonical checkout, $3 the toolchain's NAME (php83, kontrl-app: the cache key, never an image tag).
#   - the tree's composer.lock is the canonical checkout's: the canonical vendor/ (what it was installed from);
#   - it differs: only the keyed cache entry `install --in` made for exactly this lock and toolchain;
#   - no lock to compare: the canonical vendor/, as before.
# Never installs: a test verb that ran composer would run a branch's own scripts and wait on the network.
vendor_provider() {
  # A library whose lock is git-ignored has no lock to name its vendor/: the key `install` made from its manifest does.
  if lib_unlocked "$1"; then
    vp_key="$(lib_key_file "$1" "$3")"
    vp_hit="$([ -r "$SLOTENV" ] && python3 "$SLOTENV" deps get composer "$vp_key" "$3" 2>/dev/null)"
    rm -f "$vp_key"
    if [ -n "$vp_hit" ]; then echo "$vp_hit"; return 0; fi
  fi
  vp_sha="$(lock_sha "$1/composer.lock")"
  if [ -z "$vp_sha" ] || [ "$vp_sha" = "$(lock_sha "$2/composer.lock")" ]; then
    [ -f "$2/vendor/autoload.php" ] && echo "$2/vendor"
    return 0
  fi
  [ -r "$SLOTENV" ] && python3 "$SLOTENV" deps get composer "$1/composer.lock" "$3" 2>/dev/null
  return 0
}

vendor_missing() {
  deny "$1 has a composer.lock ($(lock_sha "$2/composer.lock" | cut -c1-8)) that no installed vendor/ was made from - the canonical checkout's is $(lock_sha "$3/composer.lock" | cut -c1-8). Run install_deps (sk-run install $1 --in=<tree id>) first: a test verb never installs"
}

# The shared node_modules volume stands in for a tree that has none of its own. It is `npm ci`'d from the canonical
# checkout's lock (stamped into the volume by `install`, else that lock itself), so a tree whose package-lock.json
# differs would be tested against the wrong packages. Only the test verbs ask; `install` is how it gets its own.
nm_fallback_guard() {
  case "$verb" in npm|unit|phpunit|e2e) : ;; *) return 0 ;; esac
  ng_tree="$(lock_sha "$1/package-lock.json")"
  [ -n "$ng_tree" ] || return 0
  ng_mp="$(docker volume inspect -f '{{.Mountpoint}}' "$2" 2>/dev/null)"
  ng_prov="$(cat "$ng_mp/.sk-lock-sha" 2>/dev/null)"
  [ -n "$ng_prov" ] || ng_prov="$(lock_sha "$3/package-lock.json")"
  if [ -n "$ng_prov" ] && [ "$ng_tree" != "$ng_prov" ]; then
    deny "this tree's package-lock.json ($(printf %.8s "$ng_tree")) is not the one the shared $2 was installed from ($(printf %.8s "$ng_prov")), so it would be tested against the wrong packages. Run install_deps (sk-run install $target --in=<tree id>) first: a test verb never installs"
  fi
  return 0
}

# $1 group, $2 package: the one check of a neighbour's `nodedeps_<name>` volume against that package's lock, and its refresh by `npm ci --ignore-scripts` in this
# call's node image ($image, set by tool_mounts) - nodedeps.py, the same file proj-test imports. A hash compare when the volume is fresh; a failed refresh
# says so in a NOTE and the call goes on with the volume it has. A host without the helper behaves as before.
neighbour_deps_fresh() {
  [ -r "$NODEDEPS" ] || return 0
  python3 "$NODEDEPS" ensure "$1" "$2" --image "$image" --projects "$PROJECTS" || true
}

# One container for one call. The whole components directory is mounted because a package may depend on its
# neighbour by path (`file:../<neighbour>`) and then imports the neighbour's source; `node_modules` lives in
# a named volume per package, never in the source tree, which is synced to MEGA.
tool_mounts() {
  target="$1"
  src="$(call_source "$target")"
  name="$(tool_of "$src" "$(app_source "$target")")"
  [ -n "$name" ] || deny "'$target' declares no toolchain and has neither package.json nor composer.json (looked in $src, which holds: $(ls -A "$src" 2>/dev/null | head -n 6 | tr '\n' ' '))"
  image="$(tool_image "$name")"
  [ -n "$image" ] || deny "toolchain '$name' is not on the allowlist"
  tool_image_built

  # Set only when this call runs in a room's own tree; every decision below reads it rather than asking
  # about the key again.
  wt=""
  [ -n "${WT_DIR:-}" ] && [ "$src" = "$WT_DIR" ] && wt="$WT_DIR"
  workdir="$(tool_workdir "$target")"

  # a-component-gate-can-go-green: a tree whose node_modules is the rig's link (sk-worktree link_deps,
  # `../../../<root>/<pkg>/node_modules`) cannot sit at $workdir: there the link names itself ("Too many
  # levels of symbolic links", `---EXIT:216---` in a second) and docker will not mount over it. It sits
  # where the link resolves instead - /.worktrees/<key>/<leaf>, the Domains layout the host and the
  # canvas see - and the package's canonical node_modules is the shared volume, read-only.
  wt_at="$workdir"
  # The same for the per-tree overlay of a workspace monorepo (sk-worktree link_deps_overlay, marked `.rig-links`): a real directory of the same
  # relative links, whose links to the project's own packages name the tree's.
  if [ -n "$wt" ] && { [ -L "$wt/node_modules" ] || [ -f "$wt/node_modules/.rig-links" ]; }; then
    if [ -L "$wt/node_modules" ]; then
      lk_canon="$(readlink -f "$(app_source "$target")/node_modules" 2>/dev/null)"
      [ -n "$lk_canon" ] && [ "$(readlink -f "$wt/node_modules" 2>/dev/null)" = "$lk_canon" ] ||
        deny "$wt/node_modules links to '$(readlink "$wt/node_modules")', which is not $target's own node_modules - remove the link (the shared volume is used then) or give the tree a real install"
    fi
    [ "$verb" = install ] &&
      deny "$wt/node_modules is the rig's link to $target's canonical node_modules: an install through it rewrites the links every room reads (that is how pie-js's @pie-js/* came to point into a deleted tree). Remove the link, then install --in again, to give this room its own"
    wt_at="/.worktrees/$(basename "$(dirname "$wt")")/$(basename "$wt")"
  fi

  mounts="-v $PROJECTS/components:/components -v $PROJECTS/libs:/libs"
  # The room's tree goes on top of the canonical one at this package's own path. Docker orders nested
  # destinations itself, so /components and /libs stay canonical for the neighbours a package may import
  # by path, while the package under test is the branch the room actually stands on — which is the whole
  # point of the key the caller sent and which used to be validated and then dropped.
  [ -n "$wt" ] && mounts="$mounts -v $wt:$wt_at"
  # A PHP package's vendor/ is installed, never committed, so a room's tree has none: the one installed from the
  # tree's own composer.lock goes on top of it, read-only (vendor_provider: the canonical vendor/ when the locks
  # agree, else the keyed cache `install --in` filled), and composer's autoloader (which resolves from its own
  # directory) then loads the room's `src` and tests. A tree with its own vendor keeps it. A PHP toolchain with no
  # right vendor/ for the tree is refused by the verbs that need it, naming install_deps; a node project that
  # also carries a composer.json does not need one to run its own tests, and is left alone.
  if [ -n "$wt" ] && [ -f "$wt/composer.json" ] && [ ! -e "$wt/vendor/autoload.php" ] && [ ! -L "$wt/vendor" ]; then
    pv_dir="$(vendor_provider "$wt" "$(app_source "$target")" "$name")"
    if [ -n "$pv_dir" ]; then
      mounts="$mounts -v $pv_dir:$wt_at/vendor:ro"
    else
      case "$name:$verb" in php*:phpunit|php*:npm|php*:unit) vendor_missing "$target" "$wt" "$(app_source "$target")" ;; esac
    fi
  fi

  for root in components libs; do
    # Not `dir`: `run` below does `cd "$dir"`, and this loop used to decide, by accident, which directory
    # that was.
    for pkgdir in "$PROJECTS"/$root/*/; do
      pkg="$(basename "$pkgdir")"
      [ -f "$pkgdir/package.json" ] || continue
      # `@` is admitted as a scope prefix only; dep_volume() turns it into a name Docker accepts.
      case "${pkg#@}" in ""|*[!a-zA-Z0-9._-]*) continue ;; esac
      vol="$(dep_volume "$pkg")"
      if [ "$pkg" = "$target" ] && [ -n "$wt" ]; then
        # The tree's own node_modules is the room's own: already installed by its own agent, workspace-linked
        # with relative links that stay inside the tree (measured on 01638acd: 302 entries, no absolute link
        # anywhere in the tree). Leave it alone. A tree that has none borrows the shared volume read-only —
        # enough to run, never enough for one room's install to land in another's. `install` is the exception:
        # writing is its whole job, and it writes into the room's own tree, where the room's own agent would
        # have written anyway. Nothing is duplicated per key; there is no disk for that.
        if [ "$wt_at" != "$workdir" ]; then
          # The rig's link, resolved above: the shared volume at the path it names.
          docker volume inspect "$vol" >/dev/null 2>&1 ||
            deny "$wt/node_modules is the rig's link to $target's node_modules, and the shared volume $vol does not exist yet: sk-run install $target"
          nm_fallback_guard "$wt" "$vol" "$(app_source "$target")"
          mounts="$mounts -v $vol:$workdir/node_modules:ro$(vite_cache_tmpfs "$vol" "$workdir/node_modules")"
        elif [ -d "$wt/node_modules" ] && [ -n "$(ls -A "$wt/node_modules" 2>/dev/null)" ]; then
          lacks="$(tree_lacks_deps "$wt" "$vol")"
          if [ -n "$lacks" ]; then
            echo "NOTE: $wt/node_modules is missing or has a broken $(printf '%s\n' "$lacks" | sed -n 1p), which the shared $vol has whole - this run uses the shared volume, read-only"
            # And the workspace packages' own node_modules in the tree, which would shadow it: each gets
            # what the canonical checkout has at that place - its directory read-only, or nothing.
            for rel in $(printf '%s\n' "$lacks" | sed -n 's/^nested://p'); do
              case "$rel" in /*|*..*|*[!A-Za-z0-9._/@-]*) continue ;; esac
              if [ -d "$(app_source "$target")/$rel" ] && [ -n "$(ls -A "$(app_source "$target")/$rel" 2>/dev/null)" ]; then
                mounts="$mounts -v $(app_source "$target")/$rel:$workdir/$rel:ro"
              else
                mounts="$mounts --tmpfs $workdir/$rel"
              fi
            done
            nm_fallback_guard "$wt" "$vol" "$(app_source "$target")"
            mounts="$mounts -v $vol:$workdir/node_modules:ro$(vite_cache_tmpfs "$vol" "$workdir/node_modules")"
          fi
        elif [ "$verb" = "install" ]; then
          :
        elif docker volume inspect "$vol" >/dev/null 2>&1; then
          nm_fallback_guard "$wt" "$vol" "$(app_source "$target")"
          mounts="$mounts -v $vol:$workdir/node_modules:ro$(vite_cache_tmpfs "$vol" "$workdir/node_modules")"
        fi
      elif [ "$pkg" = "$target" ] && [ "${TOOL_OWN_DEPS:-}" = yes ]; then
        # `install <component> tree`: the checkout's own node_modules - the one the rooms' links name -
        # visible through the /components mount above, so nothing is mounted over it.
        :
      elif [ "$pkg" = "$target" ]; then
        docker volume create "$vol" >/dev/null 2>&1
        mounts="$mounts -v $vol:/$root/$pkg/node_modules"
      elif docker volume inspect "$vol" >/dev/null 2>&1; then
        # A neighbour's volume that was not installed from the lock the neighbour has now is rebuilt before it is mounted: this call may build the
        # neighbour (a `pretest` that runs ../<neighbour>'s build), and a stale volume made vue-block-builder's base "broken" (2026-10-23).
        neighbour_deps_fresh "$root" "$pkg"
        mounts="$mounts -v $vol:/$root/$pkg/node_modules:ro"
      fi
    done
  done

  # The container's working directory is `-w`; this is only the host's, and `run` needs one that exists.
  # It used to be whatever the loop above left behind, because /opt/stacks/<pkg> does not exist for a
  # component. Say it outright instead, so the log line names the tree this call really read.
  workdir="$wt_at"
}

# One container for one call, from what tool_mounts decided. Split out of one function so that `validate`
# reads the very same toolchain, image and mounts, and only makes them read-only
# (validate-code-in-the-project-runtime).
tool_run() {
  target="$1"; shift
  tool_mounts "$target"
  dir="$src"
  # `npm <component> <script> <package>`: the same command, from inside that package's directory
  [ -z "${NPM_PACKAGE:-}" ] || set -- sh -c 'cd "$1" && shift && exec "$@"' sh "$NPM_PACKAGE" "$@"
  # node's heap cap and CI mode are node's (design D8): a php container gets neither.
  tr_env=""
  [ "$(python3 "$RIG_PACKS_PY" runner "$name" 2>/dev/null)" = builtin:node ] && tr_env="-e NODE_OPTIONS=--max-old-space-size=1024 -e CI=1"
  run docker run --rm $mounts ${TOOL_DOCKER_ARGS:-} -w "$workdir" $tr_env "$image" "$@"
}
