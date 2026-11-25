# shellcheck shell=bash
# sk-run-verbs.sh - the larger verbs of sk-run: tree-rm, validate/lint/fix, npm, install, unit (sourced by it, never
# run alone). Each is one function; sk-run's dispatch calls it after the gate has accepted the call.
# Installed beside sk-validate.py as /usr/local/lib/sk-run-verbs.sh.

verb_tree_rm() {
    # a-merged-room-tree-is-removed: what is left on disk of a room's tree once git no longer knows it.
    # The canvas removes a merged room's tree as uid 10001, and files a room's test runs created as root
    # stop it half-way: the registration goes, the directory stays (ae2ee82f, 48 MB). This runs as root.
    # Refused while the tree is still registered - that is `git worktree remove`'s business, and it is
    # what keeps a live room's tree out of reach. A list git cannot read is a refusal, not "not listed".
    [ -n "$WT_KEY" ] || deny "tree-rm takes --in=<the room's tree id>"
    canon="$(app_source "$app")"
    keydir="$(basename "$(dirname "$WT_DIR")")"
    reg="$(git -c safe.directory='*' -C "$canon" worktree list --porcelain 2>&1)" ||
      deny "cannot read the worktrees of $canon: $(printf '%s' "$reg" | head -1)"
    if printf '%s\n' "$reg" | grep -q "^worktree .*/\.worktrees/$keydir/$app\$"; then
      # The rig's own scratch trees (the gate's fail-to-pass `f2p-<cid8>`, a `_`-key merge tree) hold no room's work and are
      # deregistered here, as root: the caller's `git worktree remove` runs as uid 10001 over NFS and stops at the first file a
      # test run made as root, leaving the registration, so this refusal left them on disk (2026-11-08: 203 trees, 7.4 GB).
      case "$keydir" in
        f2p-*|_*)
          git -c safe.directory='*' -C "$canon" worktree remove --force "$WT_DIR" >/dev/null 2>&1 ||
            { rm -rf "$WT_DIR"; git -c safe.directory='*' -C "$canon" worktree prune >/dev/null 2>&1; } ;;
        *) deny "$WT_DIR is still a registered worktree of $canon - git worktree remove it first" ;;
      esac
    fi
    size="$(du -sh "$WT_DIR" 2>/dev/null | cut -f1)"
    rm -rf "$WT_DIR"
    # The tree's generated directories a toolchain pack kept in volumes (packrun: rigtree_<key>_<dir>) go with it.
    for vol in $(docker volume ls -q --filter "name=^rigtree_${WT_KEY}_" 2>/dev/null); do docker volume rm "$vol" >/dev/null 2>&1; done
    parent="$(dirname "$WT_DIR")"
    rm -f "$parent"/.sk-worktree-* 2>/dev/null
    rmdir "$parent" 2>/dev/null
    log "tree-rm app=$app tree=$WT_DIR size=${size:-?}"
    if [ -e "$WT_DIR" ]; then
      echo "STILL THERE: $WT_DIR - $(find "$WT_DIR" -mindepth 1 -print -quit 2>/dev/null)"
      echo "---EXIT:1---"
      exit 0
    fi
    echo "removed: $WT_DIR (${size:-?}), as root on the app host"
    echo "---EXIT:0---"
    exit 0
}

verb_validate() {
    # validate-code-in-the-project-runtime: the syntax and type check a room could not run itself - its
    # sandbox has no php. Every language in the project's own runtime, sources read-only, no network,
    # bounded; sk-validate.py maps the paths, refuses what is outside the project, and answers per file.
    # `lint` (rig-bridge-2026-09-29) is the same plumbing, running the project's OWN linter instead
    # (warnings only, never blocking); `fix` runs that linter's own fixer, source read-write, and only
    # ever in a room's own tree - the arg parser above already refused a bare `fix` with no --in.
    case "$cmd" in *'*'*|*'?'*|*'['*) deny "$verb takes plain paths - no wildcards" ;; esac
    is_project_app "$app" || deny "$verb checks a project's own code; '$app' is a stack sk-run created"
    # Not heavy_guard: its queue waits up to 15 minutes behind a build, and a check that waits that long
    # is not a check anybody runs. The memory floor is the part that matters, so it is kept.
    avail=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)
    [ "${avail:-0}" -ge 900 ] ||
      deny "host memory low: ${avail}MB available, a type check needs ~1.5 GB - host_reclaim light, then retry"
    canon="$(app_source "$app")"
    vroot="${WT_DIR:-$canon}"
    if is_component "$app"; then
      vkind=component
      if [ -n "$(tool_of "$vroot" "$canon")" ]; then
        tool_mounts "$app"
      else
        image=""; workdir="$(tool_workdir "$app")"
        mounts="-v $PROJECTS/components:/components -v $PROJECTS/libs:/libs"
        [ -n "${WT_DIR:-}" ] && mounts="$mounts -v $WT_DIR:$workdir"
      fi
    else
      vkind=application; image=""; mounts=""; workdir=""
    fi
    # The lint/validate containers run on the node and php packs' images (rigpacks.py: the default node and php packs). Nothing is built
    # here (the validate step has 330 s). Packs on demand (2026-11-25): the family the paths need is asked `ready` - its image when here; when
    # not, the warm-up is queued and the call answers "toolchain <pack> is being prepared ... wait and retry" (no more lint on the bare base
    # image, php:8.3-cli without the pack's extensions). A family the paths do not need keeps `ref` (its build, else its base: never run).
    vneed_php=""; vneed_node=""
    for vp in $VALIDATE_PATHS; do
      case "$vp" in *.php) vneed_php=y ;; */*.*|*.*) vneed_node=y ;; *) vneed_php=y; vneed_node=y ;; esac
    done
    validate_image php "$vneed_php"; php_image="$vi_image"
    validate_image node "$vneed_node"; node_image="$vi_image"
    vtree=""
    [ -n "${WT_DIR:-}" ] && vtree="$(basename "$(dirname "$WT_DIR")")"
    dir="$vroot"
    MAX_SECONDS=330
    run env SKV_PROJECT="$app" SKV_KIND="$vkind" SKV_ROOT="$vroot" SKV_CANON="$canon" SKV_TREE="$vtree" \
      SKV_WORKDIR="$workdir" SKV_MOUNTS="$mounts" SKV_TOOL_IMAGE="$image" SKV_PHP_IMAGE="$php_image" SKV_NODE_IMAGE="$node_image" \
      SKV_COMPOSE="$COMPOSE_FILES" SKV_MODE="$verb" python3 /usr/local/lib/sk-validate.py $VALIDATE_PATHS
}

# `validate_image <family> <needed>` sets vi_image: for a needed family the pack's image through `rigpacks.py ready` (exit 3: the pack is
# being prepared - the call is denied with that sentence; a deny inside $(...) would only end the subshell, hence the variable), else `ref`.
validate_image() {
  vi_image=""
  if [ -n "$2" ]; then
    vi_out="$(timeout 120 python3 "$RIG_PACKS_PY" ready "$1" 2>&1)"
    vi_rc=$?
    [ "$vi_rc" != 3 ] || deny "$(printf '%s\n' "$vi_out" | tail -n 1)"
    if [ "$vi_rc" = 0 ]; then
      vi_image="$(printf '%s\n' "$vi_out" | tail -n 1)"
      return 0
    fi
  fi
  vi_image="$(python3 "$RIG_PACKS_PY" ref "$1" 2>/dev/null)"
}

verb_npm() {
    app_deps_guard node
    # `type-check` and `vue3:readiness` only read the tree: the first is `vue-tsc --noEmit`, the second
    # a node script counting patterns removed in Vue 3. Both are named in tasks' acceptance criteria, so
    # without them those tasks cannot be proven in the place where they are proven.
    # The scripts allowed are packspec.NPM_SCRIPTS, the one list (beside this file as $SK_LIB/packspec.py, shipped with it): `lint:fix`
    # (writes inside the package's own `src`: the formatting sweeps efi-04, vbb-05) is in it, and packspec.NPM_WRITES keeps it out of checks.
    # Read as text (the tuple's quoted names), so the check needs no python and the file stays the one place that names them.
    sed -n '/^NPM_SCRIPTS = (/,/)$/p' "$SK_LIB/packspec.py" 2>/dev/null | grep -o '"[^"]*"' | tr -d '"' | grep -qxF -e "${arg:-test}" \
      || deny "npm script '$arg' not allowed"
    # A frontend build is the heaviest thing run here, and the host is the same one serving the live
    # sites. One such run already took all the memory: load average 137, ServerKit stopped answering,
    # the sites crawled. Hence: do not start without memory; yield the queue; cap node's heap.
    SK_SUITE="node npm=${arg:-test} auto"
    if is_component "$app"; then
      # A component's build is as heavy as an application's: same queue, same ceiling. Every other script shares the queue (design D5,
      # as proj-test's unit and typecheck do): a test run waits behind a build instead of running beside it.
      [ "${arg:-test}" = "build" ] || heavy_guard -s
      [ "${arg:-test}" = "build" ] && heavy_guard -x
      # rig-bridge-2026-10-03: `npm` needs node. A component with no package.json (poster-gen: composer.json,
      # `.freellm/toolchain` php) has no npm suite, and its php container has no npm - `npm run test` there
      # was "npm: not found", exit 127, which the gate read as a suite that failed to start. Say what npm
      # itself says of a package without the script; the gate takes that to its no-suite fallback.
      if [ ! -f "$(call_source "$app")/package.json" ] && [ -n "$(tool_of "$(call_source "$app")" "$(app_source "$app")")" ]; then
        echo "npm error Missing script: \"${arg:-test}\""
        echo "(no package.json in $(call_source "$app"): a $(tool_of "$(call_source "$app")" "$(app_source "$app")") project has no npm suite - not run in its container)"
        echo "---EXIT:1---"
        exit 1
      fi
      tool_run "$app" npm run "${arg:-test}"
    elif [ "${arg:-test}" = "build" ]; then
      # The threshold and the queue are shared by everything heavy: a check of its own saw only the
      # build, while another task's test suite could be running beside it — together they took the host
      # down.
      heavy_guard -x
      # A built bundle is not a served bundle: Node keeps the old module graph, so an `ssr`
      # service renders the previous build until it is restarted. Measured on kontrl: a fixed
      # import, a fresh dist, and the renderer still throwing the old ReferenceError - 3411 bytes
      # of empty shell where the page is 57816.
      run nice -n 19 ionice -c3 sh -c "docker compose $COMPOSE_FILES run --rm \
        -e NODE_OPTIONS=--max-old-space-size=1024 app npm run build && \
        { docker compose $COMPOSE_FILES ps --services 2>/dev/null | grep -qx ssr && \
          docker compose $COMPOSE_FILES restart ssr >/dev/null 2>&1 && \
          echo 'ssr restarted, so it serves the bundle that was just built' || true; }"
    else
      app_lib_deps_setup
      run docker compose $COMPOSE_FILES run --rm app npm run "${arg:-test}"
    fi
}

verb_install() {
    # Dependencies for a node stack. `npm ci` when a lock file exists, because a run has to measure the
    # versions the repository names rather than whatever resolved today; `npm install` only when there is
    # no lock. It writes into the container's own volume, never into the synced tree.
    src="$(call_source "$app")"
    # Node libraries: left alone. `npm ci` needs a committed package-lock.json and no convention of ignoring it
    # exists here (a room's tree without one already falls back to `npm install` below), so nothing is refused that a
    # library would need resolved.
    # A PHP package (composer.json, no package.json): composer install from the room tree's own composer.lock into
    # the keyed cache (install_php), which tool_mounts then lays over the tree's vendor/.
    if [ ! -f "$src/package.json" ] && is_component "$app" && [ -f "$src/composer.json" ]; then
      [ -n "${WT_DIR:-}" ] ||
        deny "install $app without --in=<tree id> would be the canonical checkout's own vendor/, which a person installs; a room's tree is install $app --in=<tree id>"
      name="$(tool_of "$src" "$(app_source "$app")")"
      case "$name" in php*) : ;; *) deny "'$app' declares toolchain '$name', which has no composer" ;; esac
      image="$(tool_image "$name")"
      [ -n "$image" ] || deny "toolchain '$name' is not on the allowlist"
      tool_image_built
      install_php "$src" "$name" "$image" "$(tool_workdir "$app")"
    fi
    # An application's room tree: its composer packages, in the stack's own app image. (Its node_modules is the
    # canonical checkout's, mounted by the overlay; the npm/unit/e2e verbs refuse a tree whose lock differs.)
    if ! is_component "$app" && [ -n "${WT_DIR:-}" ] && [ -f "$WT_DIR/composer.json" ]; then
      docker image inspect "$app-app" >/dev/null 2>&1 ||
        deny "the $app stack's app image $app-app does not exist (docker compose build app): composer has nothing to run in"
      install_php "$WT_DIR" "$app-app" "$app-app" /app
    fi
    [ -f "$src/package.json" ] || deny "'$app' has no package.json — nothing to install"
    [ -z "$arg" ] || [ "$arg" = tree ] || deny "install takes <project> [tree] [--in=<tree id>]"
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
        tool_run "$app" sh -c 'cp package-lock.json /tmp/lock.before && npm install --no-audit --fund=false; rc=$?; cmp -s package-lock.json /tmp/lock.before || { cp /tmp/lock.before package-lock.json; echo "package-lock.json was changed by npm and has been put back: this tree needs more than a relink"; exit 3; }; [ "$rc" -ne 0 ] || sha256sum package-lock.json | cut -d" " -f1 > node_modules/.sk-lock-sha; exit $rc'
      elif [ -f "$src/package-lock.json" ]; then
        if [ -n "${WT_DIR:-}" ] && [ -r "$SLOTENV" ]; then
          nm_cached="$(python3 "$SLOTENV" cache nm-get "$src/package-lock.json" 2>/dev/null || true)"
          if [ -n "$nm_cached" ] && [ -d "$nm_cached" ] &&
             rm -rf "$src/node_modules" && cp -a --reflink=auto "$nm_cached" "$src/node_modules" 2>/dev/null; then
            log "install: node_modules for $app seeded from the slotenv cache ($nm_cached)"
            run sh -c 'echo "node_modules: shared cache hit - npm ci skipped"'
          fi
          NM_CACHE_PUBLISH_SRC="$src"
        fi
        if [ -z "${WT_DIR:-}" ]; then
          # The shared volume, filled from the canonical checkout's lock: say which, so that a tree whose lock
          # differs is told so (nm_fallback_guard) instead of being tested against these packages.
          tool_run "$app" sh -c 'npm ci --no-audit --fund=false && sha256sum package-lock.json | cut -d" " -f1 > node_modules/.sk-lock-sha'
        else
          tool_run "$app" npm ci --no-audit --fund=false
        fi
      else
        tool_run "$app" npm install --no-audit --fund=false
      fi
    else
      # An application has no toolchain of its own the way tool_run() builds one: tool_workdir() only
      # knows components/ and libs/, so an application used to fall through to /libs/<app> - a path
      # nothing mounts in tool_run(), and Docker silently created it, empty, on the MEGA-synced tree
      # (measured 2026-09-14: libs/vicus, libs/kontrl). `npm` already sends an application through its
      # own compose stack for exactly this reason; `install` now does too, so this runs where
      # package.json actually is, in the same node_modules `npm run build` already writes to.
      if [ -f "$src/package-lock.json" ]; then
        run docker compose $COMPOSE_FILES run --rm app npm ci --no-audit --fund=false
      else
        run docker compose $COMPOSE_FILES run --rm app npm install --no-audit --fund=false
      fi
    fi
}

verb_unit() {
    # a-stage-is-done-when-its-check-passes: ONE vitest spec file, run in the project's own container and the room's
    # own tree - what a stage's `check: npx vitest run <spec>` means. The argument is a plain relative path (the
    # metacharacter filter above already refused everything a shell would act on); no flags reach vitest.
    case "$arg" in
      ""|/*|-*|*..*|*[!a-zA-Z0-9._/@-]*) deny "unit takes one relative spec path: unit <project> <path> [--in=<tree id>]" ;;
    esac
    [ -z "$arg2" ] || deny "unit takes one spec path"
    is_project_app "$app" || deny "unit runs a project's own spec; '$app' is a stack sk-run created"
    app_deps_guard node
    heavy_guard -s
    SK_SUITE="node unit vitest"
    if is_component "$app"; then
      tool_run "$app" npx --no-install vitest run "$arg"
    else
      app_lib_deps_setup
      run docker compose $COMPOSE_FILES run --rm app npx --no-install vitest run "$arg"
    fi
}

lib_lock_agrees() {   # $1 library, $2 directory under it ("" = root), $3 canonical dir, $4 tree dir: a tree whose lock differs would be measured on other packages
  if [ -f "$4/${2:+$2/}package-lock.json" ] &&
     [ "$(lock_sha "$3/${2:+$2/}package-lock.json")" != "$(lock_sha "$4/${2:+$2/}package-lock.json")" ]; then
    deny "library '$1' ${2:-root}: its package-lock.json differs from the canonical install the check mounts - the consumer would run other packages than the branch names (install_deps for the tree is a person's step)"
  fi
}

# `suite <application> <suite> --lib=<tree key>:<library>`: the merge gate's consumer check (rigcore.gate.consumers). The application's suite runs
# on its canonical checkout, but with the library's TREE (a room's, or the gate's landing tree: `.worktrees/<key>/<library>`) mounted over the
# canonical library in the app container, where the consumer resolves it (a vite alias into /libs/<name>, a composer path repository symlinked
# to ../../../libs/<name>); docker orders the nested destination itself, as for the library's own tests (tool_mounts). A tree has no
# node_modules: each directory of the canonical library that has one gets it back, read-only, but only when its lock is the tree's (else the
# check measures other packages than the branch names: refused). Nothing is trusted: the container is asked for the tree's own `.git` file, and
# a run whose answer differs says so (`override not effective`) and never runs the suite. The proof line closes the run (tree_report_foot).
# A canonical library with no node_modules of its own (its dependencies are in the `nodedeps_<name>` volume) gets that volume, read-only.
lib_overlay_setup() {
  [ "$LIB_VERB" = suite ] || deny "--lib is for the suite verb: suite <application> <suite> --lib=<tree key>:<library>"
  [ "$APP_KIND" = application ] || deny "--lib puts a library's tree under an application's /libs and /components: '$app' is not an application"
  lb_key="${LIB_SPEC%%:*}"; lb_name="${LIB_SPEC#*:}"
  case "$lb_key" in ""|*[!a-zA-Z0-9._-]*|.|..|*..*) deny "bad library tree key" ;; esac
  case "$lb_name" in ""|*[!A-Za-z0-9._@-]*|*..*) deny "bad library name" ;; esac
  is_component "$lb_name" || deny "--lib names a library under components/ or libs/: '$lb_name' is not one"
  lb_dir="$WT_ROOT/$lb_key/$lb_name"
  if [ ! -d "$lb_dir" ]; then
    lb_n=$(ls -d "$WT_ROOT/$lb_key"* 2>/dev/null | wc -l)
    [ "$lb_n" = 1 ] || deny "library tree key '$lb_key' matches $lb_n trees - be exact"
    lb_dir="$(ls -d "$WT_ROOT/$lb_key"* 2>/dev/null)/$lb_name"
  fi
  [ -f "$lb_dir/.git" ] || deny "no tree of '$lb_name' under key '$lb_key' (a git worktree of it is what the check mounts)"
  lb_real="$(readlink -f "$lb_dir" 2>/dev/null)"; lb_root="$(readlink -f "$WT_ROOT" 2>/dev/null)"
  case "$lb_real/" in "$lb_root"/?*) : ;; *) deny "library tree '$lb_key' resolves outside the trees root" ;; esac
  lb_at="$(tool_workdir "$lb_name")"
  lb_canon="$(app_source "$lb_name")"
  lb_file="$(mktemp "${TMPDIR:-/tmp}/sk-lib-overlay.XXXXXX")" || deny "cannot make the overlay file"
  SK_TMP_FILES="${SK_TMP_FILES:-} $lb_file"
  trap 'rm -f $SK_TMP_FILES' EXIT
  { echo "services:"; echo "  app:"; echo "    volumes:"; echo "      - \"$lb_real:$lb_at\""; } > "$lb_file"
  lb_has_nm=""
  for lb_nm in "$lb_canon/node_modules" "$lb_canon"/*/node_modules; do
    [ -n "$(ls -A "$lb_nm" 2>/dev/null)" ] || continue          # an empty directory is no install (vue-edit-form-inputs' canonical one, 2026-11-10)
    lb_rel="${lb_nm#"$lb_canon"/}"; lb_up="$(dirname "$lb_rel")"; [ "$lb_up" = . ] && lb_up=""
    lib_lock_agrees "$lb_name" "$lb_up" "$lb_canon" "$lb_real"
    echo "      - \"$lb_nm:$lb_at/$lb_rel:ro\"" >> "$lb_file"
    lb_has_nm=1
  done
  # The canonical checkout keeps no node_modules of its own when the package's dependencies live in its `nodedeps_<name>` volume (as
  # tool_mounts mounts it): a tree mounted over it then has neither node_modules nor a built output, and a consumer whose pretest builds
  # the sibling (efi-sibling) stops there with no test run (measured 2026-10-31, vue-edit-form-inputs under kontrl). That volume, read-only,
  # is the library's installed dependencies; same lock rule as above.
  if [ -z "$lb_has_nm" ]; then
    lb_vol="$(dep_volume "$lb_name")"
    if docker volume inspect "$lb_vol" >/dev/null 2>&1; then
      lib_lock_agrees "$lb_name" "" "$lb_canon" "$lb_real"
      echo "      - \"$lb_vol:$lb_at/node_modules:ro\"" >> "$lb_file"
      printf 'volumes:\n  %s:\n    external: true\n' "$lb_vol" >> "$lb_file"
    fi
  fi
  COMPOSE_FILES="$COMPOSE_FILES -f $lb_file"
  lb_want="$(md5sum < "$lb_real/.git" | cut -d' ' -f1)"
  lb_got="$(cd "$dir" && docker compose $COMPOSE_FILES run --rm --no-deps -T app cat "$lb_at/.git" 2>/dev/null | md5sum | cut -d' ' -f1)"
  [ "$lb_want" = "$lb_got" ] ||
    deny "override not effective: the $app container does not see the tree $lb_real at $lb_at - the consumer would be measured against the canonical library, which proves nothing"
  LIB_PROBE_LINE="CONSUMER_PROBE:ok library=$lb_name at=$lb_at tree=$lb_key"
  log "lib overlay app=$app library=$lb_name tree=$lb_real"
}

# An application's node test run (`npm test`, `unit`, a built-in suite rewritten to one) sees each library as the library's own runs do
# (tool_mounts): a canonical library checkout that keeps no install of its own (no node_modules, or an empty one) gets its `nodedeps_<name>`
# volume, read-only, with a tmpfs over its vite cache. 2026-11-10: kontrl's unit runs vue-edit-form-inputs' own suite (`npm test --prefix
# ../components/vue-edit-form-inputs`), whose canonical node_modules is an empty directory: its config did not load, exit 1 and no test named,
# on the base and with every branch. The library a consumer check mounts (lib_overlay_setup) is that function's, not this one's. Called by the
# verb once it has accepted its arguments (a refused call runs nothing).
app_lib_deps_setup() {
  [ "$APP_KIND" = application ] || return 0
  case "$verb" in npm) [ "${arg:-test}" != build ] || return 0 ;; unit) : ;; *) return 0 ;; esac
  ad_skip="${LIB_SPEC#*:}"; [ -n "$LIB_SPEC" ] || ad_skip=""
  ad_mounts=""; ad_tmpfs=""; ad_vols=""
  for ad_root in components libs; do
    for ad_dir in "$PROJECTS"/$ad_root/*/; do
      ad_pkg="$(basename "$ad_dir")"
      [ -f "$ad_dir/package.json" ] && [ "$ad_pkg" != "$ad_skip" ] || continue
      case "${ad_pkg#@}" in ""|*[!a-zA-Z0-9._-]*) continue ;; esac
      [ -z "$(ls -A "$ad_dir/node_modules" 2>/dev/null)" ] || continue          # the checkout's own install stands
      ad_vol="$(dep_volume "$ad_pkg")"
      docker volume inspect "$ad_vol" >/dev/null 2>&1 || continue
      ad_mounts="$ad_mounts      - \"$ad_vol:/$ad_root/$ad_pkg/node_modules:ro\"
"
      ad_vols="$ad_vols  $ad_vol:
    external: true
"
      ad_mp="$(docker volume inspect -f '{{.Mountpoint}}' "$ad_vol" 2>/dev/null)"
      if [ -n "$ad_mp" ] && [ -d "$ad_mp" ]; then
        # a suite writes vite's cache at start; a read-only volume answers EROFS (vite_cache_tmpfs): an empty .vite to lay a tmpfs on
        mkdir -p "$ad_mp/.vite" 2>/dev/null && [ ! -L "$ad_mp/.vite" ] && ad_tmpfs="$ad_tmpfs      - /$ad_root/$ad_pkg/node_modules/.vite
"
        ad_had="$(cat "$ad_mp/.sk-lock-sha" 2>/dev/null)"; ad_want="$(lock_sha "$ad_dir/package-lock.json")"
        [ -z "$ad_want" ] || [ "$ad_had" = "$ad_want" ] ||
          echo "NOTE: $ad_root/$ad_pkg's volume $ad_vol was not installed from its current package-lock.json - mounted as it is; a run of $ad_pkg's own suite refreshes it"
      fi
    done
  done
  [ -n "$ad_mounts" ] || return 0
  ad_file="$(mktemp "${TMPDIR:-/tmp}/sk-lib-deps.XXXXXX")" || deny "cannot make the library dependencies file"
  SK_TMP_FILES="${SK_TMP_FILES:-} $ad_file"
  trap 'rm -f $SK_TMP_FILES' EXIT
  { printf 'services:\n  app:\n    volumes:\n%s' "$ad_mounts"
    [ -z "$ad_tmpfs" ] || printf '    tmpfs:\n%s' "$ad_tmpfs"
    printf 'volumes:\n%s' "$ad_vols"; } > "$ad_file"
  COMPOSE_FILES="$COMPOSE_FILES -f $ad_file"
  log "library dependencies app=$app $(printf '%s' "$ad_mounts" | sed -n 's/.*"\([^:]*\):.*/\1/p' | tr '\n' ' ')"
}

# `suite <project> <suite> [argument] [--in=<tree id>]` (toolchain packs design 2026-10-25, section 3): a suite of a DECLARATIVE pack the
# project resolves to, run by the one executor (rigpacks.py run -> packrun.py) in the pack's image, never in a compose stack. Which packs a
# project has is read from the CANONICAL checkout (a room must not choose its own gate's container); the files run are the room's tree with
# --in. `<pack>:<suite>` names the pack; the argument skips sk-run's generic filter and is checked against the suite's own pattern by
# the executor (the metacharacter ban above still applies). A room tree's generated directories live in rigtree_<key>_* volumes.
verb_suite() {
  [ -n "$arg" ] || deny "suite takes <project> <suite> [argument] [--in=<tree id>] (sk-run suites $app lists the suites)"
  case "$arg" in *[!a-z0-9:-]*|:*|*:) deny "bad suite name '$arg': <suite> or <pack>:<suite>" ;; esac
  su_name="${arg##*:}"; su_pack=""
  case "$arg" in *:*) su_pack="${arg%%:*}" ;; esac
  su_canon="$(app_source "$app")"
  su_tree="${WT_DIR:-$su_canon}"
  su_line="$(python3 "$RIG_PACKS_PY" suites "$su_tree" "$su_canon" --all 2>&1)" || deny "the packs of '$app' cannot be read: $su_line"
  # a built-in pack's suite never gets here (suite_builtin_rewrite made it that runner's verb): only a declarative one runs below
  su_found="$(printf '%s\n' "$su_line" | awk -v p="$su_pack" -v s="$su_name" '$2 == s && $4 != "gate=builtin" && (p == "" || $1 == p || index($1, p "@") == 1) { print $1; exit }')"
  [ -n "$su_found" ] || deny "'$app' has no suite '$arg' - its packs have: $(printf '%s\n' "$su_line" | awk '{print $1 ":" $2}' | tr '\n' ' ')"
  set -- python3 "$RIG_PACKS_PY" run "$su_tree" "${su_found%%@*}" "$su_name" --decl "$su_canon"
  [ -z "$arg2" ] || set -- "$@" --arg "$arg2"
  case "$su_found" in *@*) set -- "$@" --dir "${su_found#*@}" ;; esac
  [ -z "${WT_DIR:-}" ] || set -- "$@" --overlay-key "$WT_KEY"
  # packs on demand (2026-11-25): a pack whose image is not here is warmed in the background and the call says so (exit 3), never built inside it
  su_cold="$(timeout 120 python3 "$RIG_PACKS_PY" ready "${su_found%%@*}" 2>&1)"
  [ $? != 3 ] || deny "$(printf '%s\n' "$su_cold" | tail -n 1)"
  dir="$su_tree"
  run "$@"
}

# `suite <project> <suite> [arg]` when the suite is a BUILT-IN pack's (design 2.2, s6/s7): the pack's runner IS sk-run's own verbs, so the
# call becomes that verb (`rigpacks.py builtin`, from packspec.BUILTIN_SUITES - the one table proj-test and the rig read too): `unit` ->
# `npm test`, `typecheck` -> `npm typecheck|type-check`, `e2e-desktop <specs>` -> `e2e`, `tests <filter>` -> `tests`, `phpunit` -> `phpunit`,
# `deps` -> `install`. A declarative pack's suite of the same name wins (verb_suite runs it); a suite neither has is verb_suite's refusal.
suite_builtin_rewrite() {
  case "$arg" in ""|*[!a-z0-9:-]*|:*|*:) return 0 ;; esac
  sb_canon="$(app_source "$app")"
  sb_have="$(python3 "$RIG_PACKS_PY" suites "$sb_canon" "$sb_canon" 2>/dev/null |
             awk -v p="${arg%%:*}" -v s="${arg##*:}" -v named="$(case "$arg" in *:*) echo y ;; esac)" \
                 '$2 == s && (named == "" || $1 == p || index($1, p "@") == 1) { print $1; exit }')"
  [ -z "$sb_have" ] || return 0
  sb_step="$(python3 "$RIG_PACKS_PY" builtin "$sb_canon" "$sb_canon" "$arg" "$arg2" 2>/dev/null)" || return 0
  set -- $sb_step
  case "$2" in
    tests) ! is_component "$app" || deny "'$app' is a library: \`tests\` is an application's php artisan suite - its php suite is phpunit" ;;
    lint) [ -n "${3:-}" ] || deny "suite $app lint takes the paths to lint: suite $app lint <path>"
          VALIDATE_PATHS="$3" ;;
  esac
  log "suite app=$app $arg -> $2 ${3:-}"
  verb="$2"; arg="${3:-}"; arg2=""
}

# `suites <project>`: the suites of the project's packs, one line each (`<pack>[@<dir>] <suite> arg= gate= advisory= parser=`): the
# declarative packs' (the gate runs their gate=true ones) and the built-in packs' (`gate=builtin`: the rig's own gate runs those).
verb_suites() {
  dir="$(app_source "$app")"
  run python3 "$RIG_PACKS_PY" suites "$dir" "$dir" --all
}
