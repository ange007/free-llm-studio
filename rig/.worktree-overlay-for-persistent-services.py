#!/usr/bin/env python3
r"""kontrl-ssr: stop `sk-run` waking the persistent stack on a tree without its dependencies.

Measured on 192.168.1.247 (VM 105), 2026-09-21, against the live
`/usr/local/bin/sk-run` and the running kontrl stack:

  * `kontrl-ssr-1` had restarted **2,540 times**, every sibling up 40h, on
    `Cannot find module '/app/dist/server/server-entry.js'` - nothing had ever
    built the SSR bundle, because the build could not run.
  * `npm run build` for kontrl answered `sh: 1: cross-env: not found`.  The
    canonical checkout is not the reason: `/opt/data/cloud/mega/Domains/kontrl/
    node_modules` holds 1,175 packages and its `.bin` is **complete** - 87
    packages declare a bin, 88 entries are present, 0 missing, `cross-env` and
    `vite` among them.  `node_modules` is excluded from the MEGA sync outright
    (`-dnG:node_modules` in the project's `.megaignore`; the sync carries
    87.56 MB / 4,078 files, node_modules alone is 846 MB), so it never travels
    and its symlinks are never at risk.
  * The container was reading somewhere else.  `docker inspect kontrl-app-1`:
    `/app` <- `/opt/data/cloud/mega/Domains/.worktrees/
    86ba2a06-55fb-41b9-9572-ce95cdde9b34/kontrl`, a room's task tree - and with
    **no** `/app/node_modules`, `/app/vendor` or `/app/public/build` mount, the
    three that `docker-compose.worktree.yml` exists to add.  A git worktree
    cannot have node_modules of its own: it is gitignored, so `git worktree add`
    does not bring it.  Every one of the other fourteen kontrl/vicus containers
    was on its canonical checkout.
  * By then that tree had been **deleted** (by the hourly `sk-worktree-gc`
    timer), so the container was bind-mounted onto nothing: `docker exec
    kontrl-app-1 ...` answered `current working directory is outside of
    container mount namespace root -- possible container breakout detected`.

`$COMPOSE_FILES` is where `sk-run` keeps `-f docker-compose.yml [-f
docker-compose.worktree.yml]`; the overlay half is appended only when a worktree
key was given, and it is the only thing that mounts the shared dependencies
read-only into a tree.  Three `docker compose` calls do not use the variable:

  1. `e2e`'s `docker compose up -d db app web`.  This is the one that did the
     damage.  With `--in=<key>` set, `$SRC` names the room's tree, so compose
     recreates the *persistent* `app` (and `web`) against it - without the
     overlay, because the base file alone was named.  That is both halves of the
     failure at once: no toolchain in the tree, and a long-lived service left
     pinned to a directory the gc will remove.
  2. and 3. `e2e`'s two `docker compose exec` calls, for the same reason.

`up` and `restart` are the other half.  Both manage the *persistent* stack - the
comment on `up` says so outright ("after the docker daemon restarts this is what
brings them back") - and both inherit `$SRC` when a key was given, so
`up --in=<key>` would move the whole stack, ssr and queue and scheduler
included, onto one room's branch and leave it there.  A room's tree is served by
one-off `run --rm` containers, which is what every other verb already uses; the
persistent stack belongs to the canonical checkout.  So these two drop `$SRC`
rather than gain the overlay.

Idempotent: each replacement asserts the exact current text, and the script
reports "already patched" and changes nothing if it is not found.

Usage:  python3 rig/.worktree-overlay-for-persistent-services.py [path-to-sk-run]
Default path is the repo mirror devtools-stacks/app-host-scripts/sk-run.
A backup is written next to the file as
<name>.bak-worktree-overlay-for-persistent-services, with the original mode
preserved - this is an executable forced-command script.
"""
import io
import os
import pathlib
import shutil
import sys

SLUG = "worktree-overlay-for-persistent-services"

DEFAULT = (
    pathlib.Path(__file__).resolve().parent.parent
    / "devtools-stacks"
    / "app-host-scripts"
    / "sk-run"
)

PATH = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT

# --------------------------------------------------------------------------- 1
E2E_OLD = r'''    heavy_guard -s
    cd "$dir" || deny "cannot enter $dir"
    timeout 120 docker compose up -d db app web >/dev/null 2>&1
    sleep 2
    if [ -n "$arg" ]; then
      run docker compose exec -T -e PLAYWRIGHT_BASE_URL=http://web app         sh -lc "npx playwright install chromium >/dev/null 2>&1; npx playwright test \"$arg\""
    else
      run docker compose exec -T -e PLAYWRIGHT_BASE_URL=http://web app         sh -lc "npx playwright install chromium >/dev/null 2>&1; npx playwright test"
    fi
'''
E2E_NEW = r'''    heavy_guard -s
    cd "$dir" || deny "cannot enter $dir"
    # $COMPOSE_FILES, not a bare `docker compose`: with --in=<key> set, $SRC already names the room's
    # tree, and the base file alone gives that tree no vendor, no node_modules and no public/build --
    # the three mounts docker-compose.worktree.yml exists to add, and the only way a tree can have them
    # (node_modules is gitignored, so `git worktree add` cannot bring it, and it is 846 MB, so nothing
    # can copy it per room). Measured 2026-09-21: this line had left kontrl-app-1 serving
    # .worktrees/86ba2a06-.../kontrl with none of them, and `npm run build` answered
    # `sh: 1: cross-env: not found` while cross-env sat complete in the canonical checkout.
    timeout 120 docker compose $COMPOSE_FILES up -d db app web >/dev/null 2>&1
    sleep 2
    if [ -n "$arg" ]; then
      run docker compose $COMPOSE_FILES exec -T -e PLAYWRIGHT_BASE_URL=http://web app         sh -lc "npx playwright install chromium >/dev/null 2>&1; npx playwright test \"$arg\""
    else
      run docker compose $COMPOSE_FILES exec -T -e PLAYWRIGHT_BASE_URL=http://web app         sh -lc "npx playwright install chromium >/dev/null 2>&1; npx playwright test"
    fi
'''

# --------------------------------------------------------------------------- 2
UP_OLD = r'''  up)
    # No restart policy on these services by design, so after the docker daemon restarts this is what
    # brings them back. Idempotent: already-running containers are left alone.
    run docker compose up -d
    ;;
  restart)
    run docker compose restart
    ;;
'''
UP_NEW = r'''  up)
    # No restart policy on these services by design, so after the docker daemon restarts this is what
    # brings them back. Idempotent: already-running containers are left alone.
    #
    # Deliberately the canonical checkout, whatever --in=<key> said. These are the *persistent*
    # services -- ssr, queue, scheduler, reverb, web -- shared by everyone using this host, and $SRC
    # would move all of them onto one room's branch and leave them there. A room's tree is served by
    # the one-off `run --rm` containers every other verb uses, with the overlay that gives the tree
    # its dependencies. Measured 2026-09-21: a persistent container left pinned to a tree that the
    # hourly gc later removed answered every `docker exec` with "current working directory is outside
    # of container mount namespace root -- possible container breakout detected", and kontrl could not
    # build, test or serve until it was recreated by hand.
    unset SRC DB_DATABASE
    run docker compose up -d
    ;;
  restart)
    unset SRC DB_DATABASE
    run docker compose restart
    ;;
'''

CHANGES = [
    ("e2e wakes the persistent stack with the worktree overlay", E2E_OLD, E2E_NEW),
    ("up/restart manage the canonical stack, never a room's tree", UP_OLD, UP_NEW),
]


def main():
    if not PATH.is_file():
        sys.exit("no such file: %s" % PATH)
    text = io.open(str(PATH), encoding="utf-8").read()

    # "Already applied?" is asked first, and it is not the same question as "is the old text absent?":
    # a replacement that keeps part of its anchor would otherwise be applied again on a second run.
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
        # copy2 keeps the mode: this is an executable forced command, and a backup that lost its
        # mode would be one nobody could restore by moving it back.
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
