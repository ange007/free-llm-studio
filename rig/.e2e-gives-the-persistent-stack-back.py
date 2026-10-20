#!/usr/bin/env python3
r"""The e2e slot borrows the live site and now gives it back: a trap, and a lease the gc reads.

Measured on 192.168.1.247 (VM 105), 2026-09-21, against the live scripts and the
running kontrl/vicus stacks:

  * `sk-run`'s `e2e` verb is the one verb that cannot use a one-off container -
    playwright talks to the app *through* nginx, so php-fpm has to be serving,
    and `run --rm app <cmd>` replaces the container's command so it never does.
    So `e2e` points the **persistent** `app`/`web` services at `$SRC`, the room's
    task tree, and runs the suite against them.
  * Nothing ever pointed them back.  `kontrl-app-1` was found with `/app` <-
    `.worktrees/86ba2a06-55fb-41b9-9572-ce95cdde9b34/kontrl` while all fourteen
    other kontrl/vicus containers sat on their canonical checkout; the room that
    put it there had finished long enough ago that the hourly gc had already
    deleted the tree, and `docker exec` into the container answered "current
    working directory is outside of container mount namespace root -- possible
    container breakout detected".  `kontrl-ssr-1` had crash-looped 2,540 times
    behind it.
  * While the tree still exists the failure is worse, not better: `kontrl-web-1`
    proxies to `kontrl-app-1` and carries the traefik labels for
    `Host("kontrl.now")`, so for as long as the pin lasts **the site serves one
    room's unmerged branch to anyone who opens it**.

Option 2 of the write-up (a `-e2e-<key>` compose project per run) is correct by
construction and was refused: a second nginx and a second php-fpm per concurrent
run on a host that already needed a `heavy_guard` because one frontend build
took it down.  What is installed here is options 1 and 3 together, because
neither covers all three ways a run can end:

  1. **A trap in `sk-run`.**  `trap e2e_lease_release EXIT` plus
     `trap 'exit 143' HUP INT TERM`, installed the moment the lease is taken and
     before the `up -d` that moves the containers.  `run()` ends in `exit 0`, and
     an EXIT trap fires on an explicit `exit` - verified, not assumed, in a
     throwaway project.  This is the fast path: the stack is back within seconds
     of the suite ending.
  2. **A lease.**  `/var/lib/sk-e2e/leases/<project>`, naming the project, its
     base compose file, the tree, the pid, the **boot id** and a deadline of
     `MAX_SECONDS + 300`.  `/var/lib`, not `/run`: a reboot keeps a container's
     bind mount, so the pin outlives the boot and the record of it has to too.
     A pid alone would be a lie after a reboot, when the numbers start again
     from the bottom; the boot id makes "is the run still going" answerable.
  3. **`sk-worktree gc` reads it.**  The sweep lives inside `unpin_orphans`,
     which is already where "a container left on a tree" is handled and already
     runs hourly - one mechanism, extended, rather than a second one beside it.
     `unpin_orphans` only ever saw a pin whose tree had been *deleted*; the lease
     is what makes the window between "the run is over" and "the gc removed the
     tree" - the window where the site is actually serving a room's branch -
     visible at all.

The restore itself is one line of behaviour: `docker compose -p <proj> -f <base>
up -d app web` with `SRC` unset.  The base file names `${SRC:-<canonical>}` as
the source, so with no `SRC` compose sees a changed configuration and puts the
service back on the canonical directory; the worktree overlay is never named,
because it only ever mounted shared dependencies into the tree being left.  It
is written once, in `sk-worktree restore_stack()`, and `sk-run`'s trap calls
`sk-worktree unpin <project>` rather than keeping a second copy of it.

**Concurrency.**  A second `e2e` run against the same project is **refused**.
Two lanes sharing one persistent stack is not slow, it is wrong: lane B's `up -d`
recreates the very container lane A's `exec` is running inside, so A's remaining
tests execute against B's tree, and whichever finishes first restores the stack
to canonical under the other.  Both suites then report on code they did not test,
which is worse than a run that refuses to start.  The refusal names the tree that
holds the stack and points at the verbs that use their own one-off containers.

The refusal is decided by the lease - `sk-worktree lease <project>`, which is the
same `lease_live()` the sweep uses, so the two cannot drift apart on what a live
run is.  `flock` on `/var/lock/sk-e2e-<project>.lock` (fd 8; `heavy_guard` holds
fd 9) is taken only around the read-then-write of the lease and closed before the
containers move.  Holding it for the run was the first shape and is wrong: the
`docker compose exec` started by the run inherits fd 8, so after a `kill -9` of
`sk-run` the lock would go on refusing every later run for up to `MAX_SECONDS` -
long after the gc had put the stack back.  A lease whose holder is gone is simply
taken over, with a line in the journal saying so.

Idempotent: every replacement asserts the exact current text, reports "already
patched" when its result is already there, and refuses outright when neither is
found.

Usage:  python3 rig/.e2e-gives-the-persistent-stack-back.py [directory]
The directory holds `sk-run` and `sk-worktree`; it defaults to the repo mirror
`devtools-stacks/app-host-scripts`, and on the application host it is
`/usr/local/bin`.  A backup is left beside each file as
`<name>.bak-e2e-gives-the-persistent-stack-back`, with the mode preserved - these
are executable, and one of them is an ssh forced command.
"""
import io
import os
import pathlib
import shutil
import subprocess
import sys

SLUG = "e2e-gives-the-persistent-stack-back"

DEFAULT = (
    pathlib.Path(__file__).resolve().parent.parent
    / "devtools-stacks"
    / "app-host-scripts"
)

BASE = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT

# =========================================================================== sk-run

RUN_LEASE_OLD = r'''run() {
  log "app=$app verb=$verb arg=${arg:-} -> $*"
  cd "$dir" || deny "cannot enter $dir"
  timeout "$MAX_SECONDS" "$@" 2>&1
  rc=$?
  echo "---EXIT:$rc---"
  exit 0   # the transport succeeded; the caller reads the exit marker
}

case "$verb" in
'''

RUN_LEASE_NEW = r'''run() {
  log "app=$app verb=$verb arg=${arg:-} -> $*"
  cd "$dir" || deny "cannot enter $dir"
  timeout "$MAX_SECONDS" "$@" 2>&1
  rc=$?
  echo "---EXIT:$rc---"
  exit 0   # the transport succeeded; the caller reads the exit marker
}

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

case "$verb" in
'''

RUN_E2E_OLD = r'''    heavy_guard -s
    cd "$dir" || deny "cannot enter $dir"
    # $COMPOSE_FILES, not a bare `docker compose`: with --in=<key> set, $SRC already names the room's
'''

RUN_E2E_NEW = r'''    heavy_guard -s
    cd "$dir" || deny "cannot enter $dir"
    # Before the containers move, never after: the lease is what the hourly gc reads when this process
    # does not live long enough to run its own trap, and the trap it installs is what restores the site
    # in the ordinary case. One `e2e` run per project at a time; the refusal explains itself.
    e2e_lease_take
    # $COMPOSE_FILES, not a bare `docker compose`: with --in=<key> set, $SRC already names the room's
'''

# ====================================================================== sk-worktree

WT_CONST_OLD = r'''ROOT=/opt/data/cloud/mega/Domains/.worktrees
CANON=/opt/data/cloud/mega/Domains
STACKS=/opt/stacks
'''

WT_CONST_NEW = r'''ROOT=/opt/data/cloud/mega/Domains/.worktrees
CANON=/opt/data/cloud/mega/Domains
STACKS=/opt/stacks
# Where `sk-run`'s e2e verb records that it has pointed a project's persistent app/web at a room's tree.
# Durable on purpose - /var/lib, not /run: a reboot keeps a container's bind mount, so the pin outlives
# the boot and the record of it must too. sk-run's own trap is the fast path; this file is what covers
# `kill -9`, an OOM kill and a reboot, and the hourly gc below is what reads it.
LEASES=/var/lib/sk-e2e/leases
'''

WT_RESTORE_ANCHOR = r'''# A persistent container still bind-mounted onto a tree that is gone.'''

WT_RESTORE_NEW = r'''# Is the lease for one project held by a run that is still going?
#
# One definition, two callers: `sk-run`'s e2e verb asks it before it refuses a second lane, and the
# hourly sweep below asks it before it takes a stack back. If the two ever disagreed, either a live run
# would have the site pulled out from under it, or a dead one would block every later run.
#
# A pid on its own would be a lie after a reboot, when the numbers start from the bottom again and
# something unrelated holds it; so the boot id has to match too, and the command line has to still be
# sk-run's - a pid can be recycled inside one boot as well. And a run past its deadline (MAX_SECONDS
# plus five minutes) owns nothing either way: `timeout` has already killed the command it was waiting on.
lease_live() {
  lease="$LEASES/$1"
  [ -f "$lease" ] || return 1
  l_pid=$(sed -n 's/^pid=//p' "$lease")
  l_boot=$(sed -n 's/^boot=//p' "$lease")
  l_deadline=$(sed -n 's/^deadline=//p' "$lease")
  case "$l_deadline" in ''|*[!0-9]*) l_deadline=0 ;; esac
  [ -n "$l_pid" ] && [ -n "$l_boot" ] || return 1
  [ "$l_boot" = "$(cat /proc/sys/kernel/random/boot_id 2>/dev/null)" ] || return 1
  [ -r "/proc/$l_pid/cmdline" ] || return 1
  tr '\0' ' ' < "/proc/$l_pid/cmdline" 2>/dev/null | grep -q sk-run || return 1
  [ "$(date +%s)" -lt "$l_deadline" ] || return 1
  return 0
}

# The /app source of a compose project's `app` container, by the project's own label rather than by a
# guessed container name.
app_mount() {
  c=$(docker ps -a --filter "label=com.docker.compose.project=$1" \
                  --filter "label=com.docker.compose.service=app" \
                  --format '{{.Names}}' 2>/dev/null | head -1)
  [ -n "$c" ] || return 0
  docker inspect "$c" --format '{{range .Mounts}}{{if eq .Destination "/app"}}{{.Source}}{{end}}{{end}}' 2>/dev/null
}

# Put one project's persistent `app` and `web` back on the canonical checkout.
#
# Unsetting SRC is the whole of it: the base compose file names ${SRC:-<canonical>} as the source, so
# without SRC compose sees a different configuration and recreates the service on the canonical
# directory. Only the *base* file is ever named here - the worktree overlay exists to mount shared
# dependencies into a tree, which is precisely what this call is leaving.
restore_stack() {
  proj="$1"; conf="$2"
  command -v docker >/dev/null 2>&1 || return 1
  if [ -z "$conf" ] || [ ! -f "$conf" ]; then
    echo "no compose file for '$proj' (${conf:-none}) - cannot unpin it, left for a person"
    return 1
  fi
  # Only services this stack actually declares: a demo stack created by `new-app` has an `app` and no
  # `web`, and `up -d web` against it fails outright instead of restoring the half that exists.
  have=$(docker compose -p "$proj" -f "$conf" config --services 2>/dev/null)
  targets=""
  for s in app web; do
    echo "$have" | grep -qx "$s" && targets="$targets $s"
  done
  if [ -z "$targets" ]; then
    echo "'$proj' has neither an app nor a web service in $conf - nothing to unpin"
    return 1
  fi
  before="$(app_mount "$proj")"
  ( unset SRC DB_DATABASE
    docker compose -p "$proj" -f "$conf" up -d $targets >/dev/null 2>&1 )
  after="$(app_mount "$proj")"
  case "$after" in
    "$ROOT"/*)
      # A plain `up -d` recreates only what the configuration changed, which is the light touch a live
      # site deserves. If the mount is still a tree, that was not enough, and only a forced recreate is.
      ( unset SRC DB_DATABASE
        docker compose -p "$proj" -f "$conf" up -d --force-recreate $targets >/dev/null 2>&1 )
      after="$(app_mount "$proj")"
      ;;
  esac
  case "$after" in
    ""|"$ROOT"/*)
      # Say what happened, not what was attempted.
      echo "$proj is STILL on a task tree after a recreate (${after:-no /app mount at all}) - left for a person"
      return 1
      ;;
  esac
  [ "$before" = "$after" ] || echo "$proj: app was on $before, now on $after"
  return 0
}

# A persistent container still bind-mounted onto a tree that is gone.'''

WT_SWEEP_OLD = r'''    if [ -z "$now" ] || [ -d "$now" ]; then
      echo "$c was pinned to a removed tree ($src); now on $now"
    else
      echo "$c is STILL pinned to a missing tree ($now) after a recreate attempt - left for a person"
    fi
  done
}
'''

WT_SWEEP_NEW = r'''    if [ -z "$now" ] || [ -d "$now" ]; then
      echo "$c was pinned to a removed tree ($src); now on $now"
    else
      echo "$c is STILL pinned to a missing tree ($now) after a recreate attempt - left for a person"
    fi
  done

  # The other half, and the one that acts while the damage is still visible: a lease left behind by an
  # e2e run. The loop above only ever sees a pin whose tree has been *deleted*; between "the run ended"
  # and "the gc removed the tree" - the window in which the site is actually serving a room's branch to
  # whoever opens it - the lease is the only evidence there is. sk-run's trap normally removes it within
  # seconds; what reaches here is a run that was `kill -9`ed, OOM-killed, or cut off by a reboot.
  [ -d "$LEASES" ] || return 0
  for lease in "$LEASES"/*; do
    [ -f "$lease" ] || continue
    proj=$(sed -n 's/^project=//p' "$lease")
    conf=$(sed -n 's/^compose=//p' "$lease")
    tree=$(sed -n 's/^tree=//p' "$lease")
    if [ -z "$proj" ]; then
      rm -f "$lease"
      echo "an unreadable e2e lease, removed: $lease"
      continue
    fi
    # A run still inside its own time budget owns the stack, and this sweep leaves it alone.
    lease_live "$proj" && continue
    case "$(app_mount "$proj")" in
      "$ROOT"/*)
        if restore_stack "$proj" "${conf:-$STACKS/$proj/docker-compose.yml}"; then
          rm -f "$lease"
          echo "an e2e run ended without giving the stack back: $proj was pinned to ${tree:-a task tree}, and is on the canonical checkout again"
        fi
        ;;
      *)
        rm -f "$lease"
        echo "a stale e2e lease for $proj, whose stack is already canonical: removed"
        ;;
    esac
  done
}
'''

WT_USAGE_OLD = r'''sk-worktree gc                               remove databases without trees and trees without branches
'''

WT_USAGE_NEW = r'''sk-worktree gc                               remove databases without trees and trees without branches
sk-worktree unpin  [project]                 give the persistent app/web back to the canonical checkout
sk-worktree lease  <project>                 print the tree an e2e run is holding, or exit 1 if none is
'''

WT_VERB_OLD = r'''  gc)
    # We remove what was left behind by itself: a database without a tree and a tree without a branch. Both
'''

WT_VERB_NEW = r'''  lease)
    # "Is an e2e run holding this project's persistent stack right now?" - the question `sk-run` asks
    # before it refuses a second lane, answered by the same function the sweep below uses. The tree on
    # stdout is for the refusal message; the exit status is the answer.
    proj="${2:-}"
    check_name "$proj"
    lease_live "$proj" || exit 1
    sed -n 's/^tree=//p' "$LEASES/$proj"
    exit 0
    ;;
  unpin)
    # With a project: what `sk-run`'s e2e trap calls the moment its run ends. Without one: the same sweep
    # the hourly gc finishes with. One implementation of "give the stack back", two callers, so the fast
    # path and the crash path cannot drift apart.
    proj="${2:-}"
    if [ -n "$proj" ]; then
      check_name "$proj"
      lease="$LEASES/$proj"
      conf="$STACKS/$proj/docker-compose.yml"
      if [ -f "$lease" ]; then
        from_lease=$(sed -n 's/^compose=//p' "$lease")
        [ -n "$from_lease" ] && conf="$from_lease"
      fi
      if restore_stack "$proj" "$conf"; then
        rm -f "$lease"
        echo "$proj: app and web are on the canonical checkout"
      fi
    else
      unpin_orphans
    fi
    ;;
  gc)
    # We remove what was left behind by itself: a database without a tree and a tree without a branch. Both
'''

CHANGES = {
    "sk-run": [
        ("the e2e lease and the trap that releases it", RUN_LEASE_OLD, RUN_LEASE_NEW),
        ("e2e takes the lease before it moves the containers", RUN_E2E_OLD, RUN_E2E_NEW),
    ],
    "sk-worktree": [
        ("where the lease lives", WT_CONST_OLD, WT_CONST_NEW),
        ("restore_stack(): one place that puts app/web back", WT_RESTORE_ANCHOR, WT_RESTORE_NEW),
        ("the gc sweeps leases, not only deleted trees", WT_SWEEP_OLD, WT_SWEEP_NEW),
        ("usage names the unpin verb", WT_USAGE_OLD, WT_USAGE_NEW),
        ("the unpin verb", WT_VERB_OLD, WT_VERB_NEW),
    ],
}


def patch(path, changes):
    if not path.is_file():
        sys.exit("no such file: %s" % path)
    text = io.open(str(path), encoding="utf-8").read()

    # "Already applied?" is asked first, and it is not the same question as "is the old text absent?":
    # every replacement here keeps its anchor, so the anchor alone proves nothing.
    pending = [(w, o, n) for w, o, n in changes if n not in text and o in text]
    already = [w for w, o, n in changes if n in text]
    missing = [w for w, o, n in changes if n not in text and o not in text]
    if missing:
        sys.exit(
            "refusing on %s: %s - neither the text this patch knows nor its replacement is there. "
            "The script has moved on; re-read it before patching."
            % (path, ", ".join(missing))
        )
    for what in already:
        print("  already there: %s" % what)
    if not pending:
        print("already patched: %s" % path)
        return False

    backup = path.with_name(path.name + ".bak-" + SLUG)
    if not backup.exists():
        # copy2 keeps the mode: one of these is an ssh forced command, and a backup that lost its mode
        # would be one nobody could restore by moving it back.
        shutil.copy2(str(path), str(backup))
        print("  backup: %s (mode %o)" % (backup, os.stat(str(backup)).st_mode & 0o7777))

    for what, old, new in pending:
        text = text.replace(old, new, 1)
        print("  patched: %s" % what)

    mode = os.stat(str(path)).st_mode
    io.open(str(path), "w", encoding="utf-8", newline="\n").write(text)
    os.chmod(str(path), mode)
    print("  wrote %s (mode kept %o)" % (path, mode & 0o7777))
    return True


def main():
    for name, changes in CHANGES.items():
        path = BASE / name
        print("%s:" % path)
        patch(path, changes)
        check = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
        print("  syntax: %s" % ("ok" if check.returncode == 0 else check.stderr[:400]))
        if check.returncode != 0:
            sys.exit("bash -n failed on %s" % path)


if __name__ == "__main__":
    main()
