# shellcheck shell=bash
# sk-run-e2e.sh - the e2e verb of sk-run: the persistent stack's lease, a component's Playwright run (sourced by it,
# never run alone). Functions and constants only; they read sk-run's globals at call time.
# Installed beside sk-validate.py as /usr/local/lib/sk-run-e2e.sh.

# The e2e slot's lease on the persistent stack.
#
# `e2e` is the only verb that points the *persistent* app and web services at a room's tree: playwright
# talks to the app through nginx, so php-fpm has to be serving, and a one-off `run --rm` container cannot
# serve anything - it replaces the container's own command. Until 2026-09-21 nothing ever pointed them
# back, and since web carries the traefik labels for Host("<app>.now"), the site went on serving one
# room's unmerged branch to anyone who opened it. Measured: kontrl-app-1 on .worktrees/86ba2a06-.../kontrl,
# a tree the hourly gc had already deleted, with kontrl-ssr-1 crash-looping 2,540 times behind it.
#
# Two mechanisms, because no single one covers all three ways a run can end:
#   * the trap below - the ordinary exit and ordinary signals, restored within seconds;
#   * the lease file, swept by `sk-worktree gc` (hourly) - `kill -9`, an OOM kill and a reboot, none of
#     which a trap can see.
# Taking the lease is also the exclusion between lanes: see e2e_lease_take().
E2E_LEASES=/var/lib/sk-e2e/leases
E2E_HELD=""

e2e_lease_take() {
  mkdir -p "$E2E_LEASES" 2>/dev/null || true
  # The lock is held only while this reads the existing lease and writes its own - never for the length
  # of the run. A lock held for the run is inherited by the `docker compose exec` this run starts, so
  # after a `kill -9` of this process it would go on refusing every later run for up to MAX_SECONDS,
  # long after the gc had already put the stack back. Who holds the stack is a question the lease
  # answers honestly after any kind of death; the lock only stops two lanes answering it at once.
  #
  # The brace group is not decoration. `exec 8>file 2>/dev/null` makes *both* redirections permanent -
  # every later line's stderr goes to /dev/null, including deny()'s. Measured while proving this: the
  # refused lane exited 2 with no message at all, which is exactly the failure a refusal must not have.
  # Braces are not a subshell, so fd 8 still belongs to this shell, and only the group's stderr is quiet.
  # fd 8, because heavy_guard already holds fd 9 for the whole run.
  e2e_lock_ok=no
  { exec 8>"/var/lock/sk-e2e-$app.lock" && e2e_lock_ok=yes; } 2>/dev/null
  if [ "$e2e_lock_ok" = yes ]; then
    flock -w 10 8 || log "e2e: no lock on ${app}'s lease within 10s, deciding without it"
  else
    log "e2e: cannot open /var/lock/sk-e2e-$app.lock, deciding without the lock"
  fi
  # "Is somebody else's run still going" is asked in one place for both callers - here and in the hourly
  # sweep - so the refusal and the sweep cannot drift apart on what a live lease is.
  if [ -x /usr/local/bin/sk-worktree ]; then
    if held="$(/usr/local/bin/sk-worktree lease "$app" 2>/dev/null)"; then
      # Refused, not queued, and deliberately: both runs share one persistent stack, so starting now
      # would recreate the very container the other run is executing inside. Its remaining tests would
      # run against this tree, and whichever run ended first would put the stack back under the other.
      # Two suites reporting on code neither of them tested is worse than a run that will not start.
      deny "another e2e run holds ${app}'s app and web containers${held:+ (on $held)}. They are the persistent services the site is served from, so a second run would recreate the container the first one is testing inside and both suites would report on the wrong tree. Wait for it, or use a verb with its own one-off container (tests, phpunit, npm)."
    fi
    [ -f "$E2E_LEASES/$app" ] &&
      log "e2e: taking over $app's lease from pid $(sed -n 's/^pid=//p' "$E2E_LEASES/$app"), whose run is gone"
  else
    log "e2e: sk-worktree is not installed, so a concurrent run cannot be detected"
  fi
  # /var/lib and not /run: a reboot keeps a container's bind mount, so the pin outlives the boot and the
  # record of it has to outlive it too. The boot id is what lets the reader tell "still running" from
  # "that pid belongs to something else now", which after a reboot is the usual case.
  now_s="$(date +%s)"
  ( umask 022
    printf 'project=%s\ncompose=%s\ntree=%s\nkey=%s\npid=%s\nboot=%s\nstarted=%s\ndeadline=%s\n' \
      "$app" "$dir/docker-compose.yml" "${SRC:-}" "${WT_KEY:-}" "$$" \
      "$(cat /proc/sys/kernel/random/boot_id 2>/dev/null)" "$now_s" \
      "$((now_s + MAX_SECONDS + 300))" > "$E2E_LEASES/$app" ) 2>/dev/null ||
    log "e2e: could not write the lease $E2E_LEASES/$app"
  { exec 8>&-; } 2>/dev/null   # the decision is made and recorded; nothing after this needs the lock
  E2E_HELD=yes
  # Installed before the `up -d` that moves the containers, so there is no window in which the stack is
  # pinned and nothing is registered to put it back. `run()` ends in `exit 0`, and an EXIT trap does fire
  # on an explicit exit; the signal traps exist because a signal on its own would skip it.
  trap e2e_lease_release EXIT
  trap 'exit 143' HUP INT TERM
  log "e2e lease app=$app tree=${SRC:-canonical} pid=$$"
}

e2e_lease_release() {
  [ "$E2E_HELD" = yes ] || return 0
  E2E_HELD=""   # EXIT fires after a signal trap as well; the restore runs once
  if [ -x /usr/local/bin/sk-worktree ]; then
    # One implementation of "put the persistent stack back", in the place that already owns the other
    # half of it (unpin_orphans, and the hourly sweep of these leases).
    out="$(/usr/local/bin/sk-worktree unpin "$app" 2>&1)"
  else
    # A half-installed host must still give the site back. The same narrow action: the base compose file,
    # SRC unset, so the services return to the source their own file names.
    ( unset SRC DB_DATABASE
      cd "$dir" && docker compose up -d app web >/dev/null 2>&1 )
    rm -f "$E2E_LEASES/$app"
    out="sk-worktree is not installed here; restored app and web from the base compose file"
  fi
  log "e2e unpin app=$app: ${out:-done}"
  # The caller's exit marker has already been printed by run(), and the MCP wrapper drops everything
  # after it - so this line is for a person reading the raw output, and only when it is bad news.
  case "$out" in
    *STILL*|*"left for a person"*) echo "$out" ;;
  esac
}

# `e2e <component> [spec] --in=<tree id>`: a component's own Playwright run, DESKTOP projects only.
#
# A component has no compose stack, so nothing here is the persistent app+web lease of the `e2e` verb above (that lease pins
# a stack another site is served from; there is none to pin). What stays is what protects the host: the exclusive heavy
# queue (a build and a browser, the heaviest thing here), a cgroup memory cap, and a fresh container per call.
#
# Which projects run is read from the tree's own Playwright config, never named here: a project is MOBILE when its name
# says so (`mobile`, `phone`, `tablet` - the words checkplan.is_mobile_name holds, a test pins them equal), when it sets
# `isMobile: true` or `hasTouch: true`, or when it uses a device descriptor that is not a `Desktop ...` one. Mobile projects are
# never run: an 8 MP fixture at 2.625 dpr is a 55 MP canvas, and it has killed hosts. Every other project is passed as
# `--project=<name>`. A config with no `projects` is one implicit project, run as it is unless the file itself says mobile.
# When the projects cannot be told apart the run is refused with the reason, not guessed.
#
# What runs is the component's own script when its root package.json has a `test:e2e` whose last step is `playwright test`
# (pie-js: build, prepare the bundles, then Playwright - the extra arguments land on that last step), else
# `playwright test --config <the config>`. The browser comes from the tree's own Playwright version, cached on a volume.
pw_select() {
  # $1 the tree, $2 the config path inside it. Prints `script|config`, then `project <name>` / `skip <name>` lines, or `error <why>`.
  python3 - "$1" "$2" <<'PYEOF'
import json, os, re, sys
root, cfg = sys.argv[1], sys.argv[2]
MOBILE_WORDS = re.compile(r"mobile|phone|tablet", re.I)
def strip(text):
    out, i, quote = [], 0, ""
    while i < len(text):
        ch = text[i]
        if quote:
            out.append(ch)
            if ch == "\\":
                out.append(text[i + 1:i + 2]); i += 1
            elif ch == quote:
                quote = ""
        elif ch in "'\"`":
            quote = ch; out.append(ch)
        elif text.startswith("//", i):
            j = text.find("\n", i); i = len(text) if j < 0 else j - 1
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2); i = len(text) if j < 0 else j + 1
        else:
            out.append(ch)
        i += 1
    return "".join(out)
def objects(text, start):
    """The top-level {...} texts of the array that opens at text[start] == '['."""
    objs, depth, cur, quote, i = [], 0, None, "", start
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = ""
        elif ch in "'\"`":
            quote = ch
        elif ch in "[{(":
            depth += 1
            if ch == "{" and depth == 2:
                cur = i
        elif ch in "]})":
            if ch == "}" and depth == 2 and cur is not None:
                objs.append(text[cur:i + 1]); cur = None
            depth -= 1
            if depth == 0:
                break
        i += 1
    return objs
def mobile_marks(text):
    if re.search(r"\b(?:isMobile|hasTouch)\s*:\s*true\b", text):
        return True
    return any(not d.startswith("Desktop") for _q, d in re.findall(r"devices\s*\[\s*(['\"])(.+?)\1\s*\]", text))
try:
    text = strip(open(os.path.join(root, cfg), encoding="utf-8", errors="replace").read())
except OSError as exc:
    print("error cannot read %s: %s" % (cfg, exc)); sys.exit(0)
how = "config"
try:
    scripts = (json.load(open(os.path.join(root, "package.json"), encoding="utf-8")).get("scripts") or {})
except (OSError, ValueError):
    scripts = {}
last = re.split(r"&&|;", str(scripts.get("test:e2e", "")))[-1].strip()
if re.match(r"(npx\s+)?playwright\s+test\b", last):
    how = "script"
print(how)
found = re.search(r"\bprojects\s*:\s*\[", text)
if not found:
    if mobile_marks(text):
        print("error %s declares no projects and its settings are mobile ones" % cfg)
    else:
        print("implicit")
    sys.exit(0)
picked = 0
for obj in objects(text, found.end() - 1):
    name = re.search(r"\bname\s*:\s*(['\"`])([^'\"`]+)\1", obj)
    if not name:
        print("error a project of %s has no literal name, so it cannot be selected" % cfg); sys.exit(0)
    name = name.group(2)
    if MOBILE_WORDS.search(name) or mobile_marks(obj):
        print("skip " + name)
    elif not re.match(r"^[A-Za-z0-9._-]+$", name):
        print("error project name '%s' cannot be passed safely" % name[:40]); sys.exit(0)
    else:
        print("project " + name); picked += 1
if not picked:
    print("error every project of %s is a mobile one (or none is declared): nothing desktop to run" % cfg)
PYEOF
}

E2E_MAX_SPECS=30

component_e2e() {
  [ -n "${WT_DIR:-}" ] ||
    deny "e2e <component> runs in a room's own tree: pass --in=<tree id>. It builds and writes bundles into the tree it runs in, which the canonical checkout must never get"
  is_project_app "$app" || deny "e2e runs a project's own Playwright suite; '$app' is a stack sk-run created"
  # One spec path, or several separated by commas (the merge gate runs the specs a branch touches plus the project's smoke set in one
  # call, `rigcore.gate.e2e`): each is a relative path that cannot start a flag or leave the tree, at most E2E_MAX_SPECS of them.
  case "$arg" in
    *..*|/*|-*|,*|*,|*,,*|*,/*|*,-*|*[!a-zA-Z0-9._/@,-]*) deny "e2e takes relative spec paths, comma separated: e2e <project> [spec[,spec...]] --in=<tree id>" ;;
  esac
  e2e_specs="$(printf '%s' "$arg" | tr ',' ' ')"
  [ "$(printf '%s' "$arg" | tr ',' '\n' | grep -c .)" -le "$E2E_MAX_SPECS" ] || deny "e2e takes at most $E2E_MAX_SPECS spec paths in one call"
  [ -z "$arg2" ] || deny "e2e takes its spec paths as one comma separated argument"
  e2e_cfg="$(cd "$WT_DIR" && find . -maxdepth 4 -name 'playwright.config.*' -not -path '*/node_modules/*' 2>/dev/null |
         sed 's|^\./||' | awk -F/ '{print NF" "$0}' | sort -n | sed -n '1s/^[0-9]* //p')"
  [ -n "$e2e_cfg" ] || deny "'$app' has no Playwright config (playwright.config.* within 3 directories of the tree's root), so there is no browser suite to run"
  e2e_sel="$(pw_select "$WT_DIR" "$e2e_cfg")"
  case "$e2e_sel" in *"error "*) deny "$(printf '%s\n' "$e2e_sel" | sed -n 's/^error //p' | head -n 1)" ;; esac
  e2e_how="$(printf '%s\n' "$e2e_sel" | sed -n 1p)"
  e2e_projects="$(printf '%s\n' "$e2e_sel" | sed -n 's/^project /--project=/p' | tr '\n' ' ')"
  e2e_skipped="$(printf '%s\n' "$e2e_sel" | sed -n 's/^skip //p' | tr '\n' ' ')"
  heavy_guard -x
  # `unit` and `npm` already borrow the node_modules a component's toolchain installs; so does this, on the same one node image
  # (rig-images.conf): it carries the browser's system libraries, the browser itself is in the sk_pw_browsers volume.
  tool_mounts "$app"
  dir="$src"
  e2e_name="sk-e2e-$app-$$"
  e2e_started="$(date +%s)"
  trap 'docker rm -f "$e2e_name" >/dev/null 2>&1' EXIT
  trap 'exit 143' HUP INT TERM
  if [ "$e2e_how" = script ]; then
    e2e_cmd="npm run test:e2e -- $e2e_projects --workers=2 ${e2e_specs:-}"
  else
    e2e_cmd="npx --no-install playwright test --config $e2e_cfg $e2e_projects --workers=2 ${e2e_specs:-}"
  fi
  echo "e2e $app in $WT_DIR: config $e2e_cfg, desktop projects: ${e2e_projects:-the implicit one}; not run (mobile): ${e2e_skipped:-none}"
  log "e2e component=$app tree=${WT_KEY:-} cfg=$e2e_cfg via=$e2e_how projects=${e2e_projects:-implicit} skipped=${e2e_skipped:-none}"
  # 3 GB, no swap: the cap is the memory guard - a runaway page is killed inside the container, not by the host's OOM killer.
  # /dev/shm is 64 MB by default and Chromium crashes on it. PLAYWRIGHT_BROWSERS_PATH is a volume: only the first run per
  # Playwright version pays the download.
  run sh -c '
    docker run --rm --name "$1" $2 --memory 3g --memory-swap 3g --shm-size 512m --cpus 3 -w "$3" \
      -e NODE_OPTIONS=--max-old-space-size=1024 -e CI=1 -e PLAYWRIGHT_BROWSERS_PATH=/pw-browsers \
      -v sk_pw_browsers:/pw-browsers "$4" \
      sh -c "npx --no-install playwright install chromium && $5; rc=\$?; echo \"e2e: container memory peak \$(( \$(cat /sys/fs/cgroup/memory.peak 2>/dev/null || echo 0) / 1048576 )) MiB (cap 3072 MiB)\"; exit \$rc"
    rc=$?
    echo "e2e: ran $(( $(date +%s) - $6 ))s"
    logger -t sk-run "e2e component done rc=$rc seconds=$(( $(date +%s) - $6 ))" 2>/dev/null
    exit $rc' sh "$e2e_name" "$mounts" "$workdir" "$image" "$e2e_cmd" "$e2e_started"
}

verb_e2e() {
    # baseURL is the internal nginx service, not the public *.now domain: the app
    # container has no route to the hosts traefik, and hitting nginx directly is the
    # same running app minus an unnecessary network+TLS hop. Browser binary matches
    # whatever this repo pins in package.json (kontrl 1.59.1, vicus 1.61.1 today) and
    # is cached in the playwright_browsers volume, so only the first run per app pays
    # the download; OS-level deps are already baked into the image.
    #
    # `app`s own depends_on is only db -- web depends on app, not the other way -- so a
    # bare `run --rm app` never brings web up and DNS lookup of "web" fails. Same wake as
    # any dev server: e2e starts it if idle, which is the correct behaviour here, not a
    # side effect to hide.
    # `run --rm app <cmd>` replaces the containers own command -- php-fpm never starts,
    # nginx gets nothing to proxy to, and the HTTP response is nginxs own error page, not
    # JSON. So this wakes app as a real, persistent service (php-fpm keeps serving) and
    # runs the test process alongside it with exec, the same container playwright ends up
    # talking to through nginx.
    if is_component "$app"; then component_e2e; fi
    app_deps_guard composer node
    heavy_guard -s
    cd "$dir" || deny "cannot enter $dir"
    # Before the containers move, never after: the lease is what the hourly gc reads when this process
    # does not live long enough to run its own trap, and the trap it installs is what restores the site
    # in the ordinary case. One `e2e` run per project at a time; the refusal explains itself.
    e2e_lease_take
    # $COMPOSE_FILES, not a bare `docker compose`: with --in=<key> set, $SRC already names the room's
    # tree, and the base file alone gives that tree no vendor, no node_modules and no public/build --
    # the three mounts docker-compose.worktree.yml exists to add, and the only way a tree can have them
    # (node_modules is gitignored, so `git worktree add` cannot bring it, and it is 846 MB, so nothing
    # can copy it per room). Measured 2026-09-21: this line had left kontrl-app-1 serving
    # .worktrees/86ba2a06-.../kontrl with none of them, and `npm run build` answered
    # `sh: 1: cross-env: not found` while cross-env sat complete in the canonical checkout.
    timeout 120 docker compose $COMPOSE_FILES up -d db app web >/dev/null 2>&1
    sleep 2
    if [ -n "$WT_KEY" ]; then
      # rig-apphost-2026-09-28-e2e-in-a-worktree-hits-an-empty-database: `e2e` is the only verb that points DB_DATABASE at the
      # per-worktree test database without ever creating it - `tests`/`phpunit`/`migrate-test`
      # all call `ensure_test_db` first, this one never did. A fresh, unmigrated
      # `<app>_test_<key>` database makes Laravel answer every request with its own HTML error
      # page, which is what `auth.setup.ts`'s `tokenRes.json()` chokes on - nothing to do with
      # PLAYWRIGHT_BASE_URL itself, which was already correct. Migrated-but-unseeded fails the
      # same way: PassportClientSeeder never ran, so the password-grant client does not exist
      # and every login 500s. Both are fixed once, here, guarded so a canonical (non-worktree)
      # run - already on the real, seeded dev database - is untouched.
      ensure_test_db
      docker compose $COMPOSE_FILES exec -T db psql -U "$app" -d "$TEST_DB" -tc \
          "select 1 from users limit 1" 2>/dev/null | grep -q 1 ||
        { echo "  [i] seeding $TEST_DB (empty users table)"
          docker compose $COMPOSE_FILES run --rm $TEST_ENV app php artisan db:seed --force 2>&1 | tail -5; }
    fi
    if [ -n "$arg" ]; then
      run docker compose $COMPOSE_FILES exec -T -e PLAYWRIGHT_BASE_URL=http://web app         sh -lc "npx playwright install chromium >/dev/null 2>&1; npx playwright test \"$arg\""
    else
      run docker compose $COMPOSE_FILES exec -T -e PLAYWRIGHT_BASE_URL=http://web app         sh -lc "npx playwright install chromium >/dev/null 2>&1; npx playwright test"
    fi
}
