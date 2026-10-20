# shellcheck shell=bash
# sk-run-deps.sh - the dependency guards, the keyed composer install and the canonical vendor refresh of sk-run
# (sourced by it, never run alone). Functions only; they read sk-run's globals at call time.
# Installed beside sk-validate.py as /usr/local/lib/sk-run-deps.sh.

# The verbs that run a room tree's code in an application's stack (`tests`, `phpunit`, `npm`, `unit`, `e2e`) call
# this first, naming what they depend on. Only a tree with the overlay has anything to check.
app_deps_guard() {
  [ -n "${SK_VENDOR:-}" ] || return 0
  for ad_kind in "$@"; do
    case "$ad_kind" in
      composer)
        [ -z "$VENDOR_STALE" ] ||
          vendor_missing "$app" "$WT_DIR" "$PROJECTS/$app" ;;
      node)
        # The overlay mounts the canonical node_modules. There is no keyed copy for an application: a branch that
        # changes package-lock.json cannot be tested here until one exists (docs/TASKS/proposed).
        ad_tree="$(lock_sha "$WT_DIR/package-lock.json")"
        if [ -n "$ad_tree" ] && [ "$ad_tree" != "$(lock_sha "$PROJECTS/$app/package-lock.json")" ]; then
          deny "this tree's package-lock.json ($(printf %.8s "$ad_tree")) is not the canonical checkout's, whose node_modules this stack mounts read-only: the node verbs would test against the wrong packages, and install_deps installs an application tree's composer packages only. Run the PHP verbs (tests, phpunit), or test the front end in a component's slot"
        fi ;;
    esac
  done
}


ensure_test_db() {
  # This runs before the verb has changed directory, so compose needs the file named outright — without it the
  # command did nothing and every test in the suite failed on a database that was never created.
  DC="docker compose $COMPOSE_FILES"

  $DC exec -T db psql -U "$app" -tc \
    "select 1 from pg_database where datname = '$TEST_DB'" 2>/dev/null | grep -q 1 ||
    $DC exec -T db createdb -U "$app" "$TEST_DB" 2>&1 | tail -1

  # A suite that uses RefreshDatabase builds the schema itself; one that only truncates does not, and fails on
  # every case with «relation does not exist». Migrating once, when the table is absent, covers both.
  $DC exec -T db psql -U "$app" -d "$TEST_DB" -tc \
    "select 1 from information_schema.tables where table_name = 'migrations'" 2>/dev/null | grep -q 1 && return 0
  echo "  [i] preparing the schema in $TEST_DB"
  $DC run --rm $TEST_ENV app php artisan migrate --force 2>&1 | tail -3
}

# `install --in=<key>` for PHP: composer install from the TREE's own composer.lock into the keyed cache slotenv
# owns (key = the lock's hash + the toolchain's NAME), never into the tree and never into the canonical checkout.
# $1 the tree, $2 the toolchain name (the key), $3 the image to run in, $4 where the tree sits in the container.
# The image has to be the one the tests run in: composer resolves against that php and those extensions
# (`php83` has composer and the usual extensions - $SK_IMAGES/php83 - and an application's own `<app>-app` image is
# the stack's, which has them already). /libs and /components are visible, because a path repository is a relative
# symlink out of vendor/ (vendor/kontrl/foundation -> ../../../libs/php-foundation) that only resolves with them.
#
# `--no-scripts --no-plugins`, deliberately: a tree's composer.json is a room's text, and its scripts and plugins
# would run as root on this host with network access. The one thing scripts do that a test needs is Laravel's
# `package:discover`, which writes bootstrap/cache/packages.php in the TREE; without it Laravel builds that file at
# boot (the tree's bootstrap/cache is writable and `sk-worktree prep` makes it). Nothing the scripts write lands in
# vendor/. A package that needs a composer plugin to place its files is outside what this installs.
#
# A hit costs one hash. A miss waits for the heavy queue, looks again (the run ahead may have installed the same
# lock), makes room (free space, LRU cap), installs into a temp directory beside the entry, and publishes it with
# one rename - first writer wins. Any failure is a non-zero marker the gate reads as UNMEASURED, never as a red.
install_php() {
  ip_tree="$1"; ip_tc="$2"; ip_image="$3"; ip_work="$4"
  ip_lock="$ip_tree/composer.lock"; ip_verb="install"; ip_lib=""
  if lib_unlocked "$ip_tree"; then
    # A library does not commit its lock: resolve from the manifest, into the slot's own (ignored) composer.lock,
    # and cache the vendor/ under the manifest + toolchain + age bucket (lib_key_file), not under a lock hash.
    ip_lib=yes; ip_verb="update --prefer-stable"; ip_lock="$(lib_key_file "$ip_tree" "$ip_tc")"
  fi
  [ -f "$ip_lock" ] || deny "$ip_tree has no composer.lock: composer would resolve today's versions, not the ones the branch names"
  [ ! -L "$ip_tree/vendor" ] || deny "$ip_tree/vendor is a link: the installed vendor/ is mounted over it, so remove the link first"
  [ -r "$SLOTENV" ] || deny "$SLOTENV is not installed on this host: the keyed dependency cache is its"
  ip_hit="$(python3 "$SLOTENV" deps get composer "$ip_lock" "$ip_tc" 2>/dev/null)"
  if [ -z "$ip_hit" ]; then
    heavy_guard -x
    ip_hit="$(python3 "$SLOTENV" deps get composer "$ip_lock" "$ip_tc" 2>/dev/null)"
  fi
  if [ -n "$ip_hit" ]; then
    echo "vendor: installed for this composer.lock already ($ip_hit) - composer install skipped"
    [ -z "$ip_lib" ] || { rm -f "$ip_lock"; lib_resolved_versions "$ip_tree"; }
    echo "---EXIT:0---"
    exit 0
  fi
  ip_tmp="$(python3 "$SLOTENV" deps begin composer "$ip_lock" "$ip_tc" 2>&1)" ||
    deny "no room for another installed vendor/: $ip_tmp"
  log "install php app=$app tree=$ip_tree toolchain=$ip_tc image=$ip_image tmp=$ip_tmp"
  timeout 900 docker run --rm --memory 2g --memory-swap 2g \
    -v "$PROJECTS/components:/components:ro" -v "$PROJECTS/libs:/libs:ro" \
    -v "$ip_tree:$ip_work" -v "$ip_tmp:$ip_work/vendor" -w "$ip_work" \
    -e COMPOSER_ALLOW_SUPERUSER=1 -e COMPOSER_HOME=/tmp/composer -e COMPOSER_NO_INTERACTION=1 \
    --entrypoint composer "$ip_image" $ip_verb --no-interaction --no-progress --no-scripts --no-plugins --prefer-dist 2>&1
  ip_rc=$?
  if [ "$ip_rc" = 0 ] && [ ! -f "$ip_tmp/autoload.php" ]; then
    echo "composer exited 0 but wrote no vendor/autoload.php: not publishing"
    ip_rc=1
  fi
  if [ "$ip_rc" = 0 ]; then
    if ip_out="$(python3 "$SLOTENV" deps commit composer "$ip_lock" "$ip_tc" "$ip_tmp" 2>&1)"; then
      echo "vendor: installed from this composer.lock and cached as $ip_out"
    else
      echo "vendor: could not be published: $ip_out"
      ip_rc=1
    fi
  fi
  [ "$ip_rc" = 0 ] || python3 "$SLOTENV" deps abort "$ip_tmp" >/dev/null 2>&1
  [ -z "$ip_lib" ] || { rm -f "$ip_lock"; [ "$ip_rc" != 0 ] || lib_resolved_versions "$ip_tree"; }
  echo "---EXIT:$ip_rc---"
  exit 0
}

# `refresh-deps <library>`: the CANONICAL checkout's own `vendor/`, after a merge changed the composer.json of a PHP library whose lock
# git ignores. Without it that checkout keeps the vendor/ it was installed with, a person's `sk-run phpunit` on it fails on a class
# the merge's new dependency brings, and a green base reads red (php-foundation 2026-10-13: 15 errors, 3 failures, all "Class ... not
# found", while the room's own slot ran OK). It resolves the way `install --in` does for a slot - `composer update --prefer-stable
# --no-scripts --no-plugins` in the toolchain's image - and writes into the checkout's own ignored vendor/.
#   - The owner's composer.lock is NOT rewritten: it is saved before the run and put back after it (the same bytes, owner and mode,
#     whatever composer did, even on a failed run), so only vendor/ changes. The lock is git-ignored but MEGA-synced to the owner's
#     other machine; a lock composer rewrote would travel there. (`composer update <added packages>` was the other way: it still edits
#     the lock, and needs the added names worked out from a manifest diff.) The cost: vendor/ describes a fresh resolution the lock
#     does not - and the lock was already behind the merged composer.json; the owner's next `composer update` brings both level.
#   - Refused when the tree is not clean and on its base branch: uncommitted edits to composer.json (the owner is mid-change; a
#     resolve would bake an unfinished manifest into vendor/) or a checkout that stands on another branch.
#   - NODE is not done here. An `npm install` re-resolves the canonical node_modules every room links to and needs the owner's lock
#     removed to move at all; that is the owner's by hand, and the rig sends a notice instead (rigcore.merge.finish).
# A stamp of the manifest's hash, kept beside the dependencies, makes a call with an unchanged manifest a no-op. A library whose lock
# is committed is `install`'s, not this.
# $1 the canonical tree, $2 the toolchain's name, $3 the image to run in, $4 where the tree sits in the container.
refresh_canonical_deps() {
  rd_tree="$1"; rd_tc="$2"; rd_image="$3"; rd_work="$4"
  if lib_unlocked "$rd_tree"; then
    rd_want="$(lock_sha "$rd_tree/composer.json")"
    if [ "$(cat "$rd_tree/vendor/.sk-manifest" 2>/dev/null)" = "$rd_want" ] && [ -f "$rd_tree/vendor/autoload.php" ]; then
      echo "vendor: current for this composer.json - nothing to refresh"
      echo "---EXIT:0---"
      exit 0
    fi
    [ ! -L "$rd_tree/vendor" ] || deny "$rd_tree/vendor is a link: it is not this checkout's own"
    rd_git() { git -c safe.directory='*' -C "$rd_tree" "$@"; }
    rd_cur="$(rd_git symbolic-ref -q --short HEAD 2>/dev/null)"
    rd_base="$(head -n1 "$rd_tree/.freellm/branch" 2>/dev/null | tr -d ' \t\r')"
    if [ -n "$rd_base" ] && ! rd_git rev-parse --verify --quiet "refs/heads/$rd_base" >/dev/null 2>&1; then rd_base=""; fi
    for rd_b in $rd_base master main; do
      [ -n "$rd_base" ] && break
      if rd_git rev-parse --verify --quiet "refs/heads/$rd_b" >/dev/null 2>&1; then rd_base="$rd_b"; fi
    done
    case "$rd_cur" in task/*|openhands/*|review/*|"") ;; *) [ -n "$rd_base" ] || rd_base="$rd_cur" ;; esac
    [ -n "$rd_cur" ] && [ "$rd_cur" = "$rd_base" ] ||
      deny "$rd_tree stands on '${rd_cur:-no branch}', not on its base branch '${rd_base:-?}': refresh-deps writes the canonical vendor/ only from the base. Check out the base branch, then run it again"
    [ -z "$(rd_git status --porcelain -- composer.json 2>/dev/null)" ] ||
      deny "$rd_tree has uncommitted edits to composer.json: refresh-deps would bake an unfinished manifest into vendor/. Commit or discard them, then run it again"
    heavy_guard -x
    rd_bak="$(mktemp)"; rd_had=no
    if [ -f "$rd_tree/composer.lock" ]; then cp -p "$rd_tree/composer.lock" "$rd_bak" && rd_had=yes; fi
    log "refresh-deps php app=$app tree=$rd_tree toolchain=$rd_tc image=$rd_image"
    timeout 900 docker run --rm --memory 2g --memory-swap 2g \
      -v "$PROJECTS/components:/components:ro" -v "$PROJECTS/libs:/libs:ro" \
      -v "$rd_tree:$rd_work" -w "$rd_work" \
      -e COMPOSER_ALLOW_SUPERUSER=1 -e COMPOSER_HOME=/tmp/composer -e COMPOSER_NO_INTERACTION=1 \
      --entrypoint composer "$rd_image" update --prefer-stable --no-interaction --no-progress --no-scripts --no-plugins --prefer-dist 2>&1
    rd_rc=$?
    if [ "$rd_rc" = 0 ] && [ ! -f "$rd_tree/vendor/autoload.php" ]; then
      echo "composer exited 0 but wrote no vendor/autoload.php"
      rd_rc=1
    fi
    if [ "$rd_rc" = 0 ]; then
      printf '%s\n' "$rd_want" > "$rd_tree/vendor/.sk-manifest"
      lib_resolved_versions "$rd_tree"
    fi
    # The owner's lock goes back as it was, on every outcome: only vendor/ is this verb's to change.
    if [ "$rd_had" = yes ]; then cp -p "$rd_bak" "$rd_tree/composer.lock"; else rm -f "$rd_tree/composer.lock"; fi
    rm -f "$rd_bak"
    echo "---EXIT:$rd_rc---"
    exit 0
  fi
  deny "'$app' has no PHP library manifest whose lock git ignores: nothing for refresh-deps to do (a node library's node_modules is refreshed by hand)"
}

# `refresh-deps <application> [--restart] [--composer|--npm]`: the CANONICAL tree's installed dependencies, from the lock files its repository commits.
# The tree is bind-mounted at /app by every container of the stack, so a lock that moved (a library renamed, a package added) and
# a vendor/ that did not leaves the services crashing at boot: an application's queue restarted 659 times on 2026-10-18 after an
# operator commit of composer.json + composer.lock, which no rig merge saw
# (docs/TASKS/proposed/rig-apphost-2026-10-18-no-verb-refreshes-an-applications-vendor-after-a-lock-change.md).
# It acts only when `app-vendor-guard drift` says the tree differs from its locks (the one comparison; the timer asks it too):
#   - composer: `composer install` and NEVER update, in the stack's own `app` service (its image, its mounts, its php), no
#     dependencies started; npm: `npm ci`, the command `install` runs for an application. A lock that comes out different from what
#     it was is put back and the call fails (install does not write it; this is the guard against one that would).
#   - `--restart`: after a refresh that worked, `docker compose restart` of the services whose volumes mount the tree
#     (`app-vendor-guard services`: read from the resolved compose file, never a list) - not the database, not the mail catcher.
#     Without drift nothing is restarted: the flag is "and restart", not "restart".
# Refused while an e2e run holds the app's containers (restarting them would break that run); waits behind test runs and builds
# the way `install` does (heavy_guard -x). $1 $2: the flags, in either order - `--restart`, and `--composer` or `--npm` to refresh
# that kind alone (the guard's timer asks for `--restart --composer`: a node_modules that is newer than its lock is a person's).
APP_VENDOR_GUARD=/usr/local/bin/app-vendor-guard
refresh_app_deps() {
  ra_restart=no; ra_only=""
  for ra_flag in "$1" "$2"; do
    case "$ra_flag" in
      --restart) ra_restart=yes ;;
      --composer|--npm) [ -z "$ra_only" ] || deny "refresh-deps takes --composer or --npm, not both: without either it refreshes whatever differs"
                        ra_only="${ra_flag#--}" ;;
    esac
  done
  [ -x "$APP_VENDOR_GUARD" ] || deny "app-vendor-guard is not installed beside sk-run (rig-ship app-host-scripts)"
  is_application "$app" || deny "'$app' is not an application with a stack: refresh-deps has nothing to run it in"
  ra_dir="$STACKS/$app"; ra_tree="$(app_source "$app")"
  ra_wt="${SK_WORKTREE_BIN:-/usr/local/bin/sk-worktree}"
  if [ -x "$ra_wt" ] && ra_held="$("$ra_wt" lease "$app" 2>/dev/null)"; then
    deny "an e2e run holds ${app}'s containers${ra_held:+ ($ra_held)}: a refresh that restarts them would break that run. Wait for it"
  fi
  ra_drift="$("$APP_VENDOR_GUARD" drift "$app" ${ra_only:+--kind "$ra_only"} 2>&1)"; ra_rc=$?
  case "$ra_rc" in
    0) echo "vendor: $app's installed packages match its committed locks - nothing to refresh"
       echo "---EXIT:0---"; exit 0 ;;
    1) printf '%s\n' "$ra_drift" ;;
    *) deny "cannot compare $app's installed packages with its locks: $ra_drift" ;;
  esac
  ra_svcs=""
  if [ "$ra_restart" = yes ]; then
    ra_svcs="$("$APP_VENDOR_GUARD" services "$app" 2>&1)" || deny "cannot tell which services of $app mount its tree: $ra_svcs"
    [ -n "$ra_svcs" ] || deny "no service of $app's stack mounts $ra_tree: nothing to restart"
    case "$ra_svcs" in *[!a-zA-Z0-9_.$'\n'-]*) deny "a service name of $app has an unexpected character: $ra_svcs" ;; esac
    ra_svcs="$(printf '%s' "$ra_svcs" | tr '\n' ' ')"
  fi
  heavy_guard -x
  unset SRC DB_DATABASE SK_VENDOR
  ra_dc="docker compose -f $ra_dir/docker-compose.yml"
  ra_rc=0
  for ra_kind in composer npm; do
    printf '%s\n' "$ra_drift" | grep -q "^$ra_kind:" || continue
    case "$ra_kind" in
      composer) ra_lock="$ra_tree/composer.lock"; set -- composer install --no-interaction --no-progress ;;
      npm)      ra_lock="$ra_tree/package-lock.json"; set -- npm ci --no-audit --fund=false ;;
    esac
    ra_before="$(lock_sha "$ra_lock")"; ra_bak="$(mktemp)"; cp -p "$ra_lock" "$ra_bak" 2>/dev/null
    log "refresh-deps app=$app kind=$ra_kind restart=$ra_restart"
    timeout 1500 $ra_dc run --rm --no-deps -T -e COMPOSER_ALLOW_SUPERUSER=1 -e COMPOSER_NO_INTERACTION=1 app "$@" 2>&1
    ra_rc=$?
    if [ "$(lock_sha "$ra_lock")" != "$ra_before" ]; then
      cp -p "$ra_bak" "$ra_lock"
      echo "$ra_lock was changed by $ra_kind and has been put back: this needs a person's decision, not an install"
      ra_rc=3
    fi
    rm -f "$ra_bak"
    [ "$ra_rc" = 0 ] || break
  done
  if [ "$ra_rc" = 0 ]; then
    ra_after="$("$APP_VENDOR_GUARD" drift "$app" ${ra_only:+--kind "$ra_only"} 2>&1)" ||
      { echo "after the install $app still differs from its locks: $ra_after"; ra_rc=1; }
  fi
  if [ "$ra_rc" = 0 ] && [ "$ra_restart" = yes ]; then
    log "refresh-deps app=$app restart: $ra_svcs"
    timeout 300 $ra_dc restart $ra_svcs 2>&1
    ra_rc=$?
    [ "$ra_rc" != 0 ] || echo "restarted: $ra_svcs"
  fi
  echo "---EXIT:$ra_rc---"
  exit 0
}
