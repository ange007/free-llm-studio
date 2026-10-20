#!/usr/bin/env python3
"""rig-host-2026-09-14: `install <app>` for an application belongs to its compose stack.

Measured on 192.168.1.247 (VM 105), 2026-09-14, against the live
`/usr/local/bin/sk-run` (md5 de76525f7412d146013e6c9672464d59, the byte the
repo mirror carries after rig-host-68):

  * `tool_workdir()` has exactly two cases - `components/<name>` and
    `libs/<name>` - for three kinds of package. An application lives at
    `$PROJECTS/<app>` directly and matches neither, so it falls through to
    the `libs/<app>` branch.
  * `install <app>` is the one verb that sends an application through
    `tool_run()` (the `npm` verb already sends applications through compose
    instead, e.g. `docker compose $COMPOSE_FILES run --rm app npm run build`).
    So `install vicus` ran, verbatim from sk-run's own log, a container
    with `-w /libs/vicus` and no mount covering that path at all.
  * Docker creates a missing `-w` directory itself. `/libs` is bind-mounted
    from `$PROJECTS/libs` (the MEGA-synced tree), so the directory landed
    there: `/opt/data/cloud/mega/Domains/libs/vicus` and `.../libs/kontrl`,
    both empty, both matching an `app=<x> verb=install` line in
    `journalctl -t sk-run`.
  * An application's real dependencies already live in its own tree -
    confirmed on the host: `vicus/node_modules` (617 entries) and
    `kontrl/node_modules` (1180 entries) sit beside `package.json` and
    `package-lock.json` directly under `$PROJECTS/<app>`, the same place
    `npm run build` already writes to via the app service's own bind mount
    (`${SRC:-$PROJECTS/<app>}:/app`, `WORKDIR /app` in both Dockerfiles).

Fix: for an application (`! is_component "$app"`), `install` now runs
through the same compose stack the `npm` verb already uses instead of
`tool_run()` - `docker compose $COMPOSE_FILES run --rm app npm ci` (or
`npm install` with no lock file), inheriting `$COMPOSE_FILES`'s existing
`--in=<key>` handling (the worktree overlay mounts `node_modules`
read-only from canonical, so an install under a task's own tree fails
loudly instead of drifting silently - already true for `npm run build`,
now true for `install` too). The component branch (`tool_run`, unchanged)
still runs exactly as rig-host-68 left it.

Idempotent: the replacement asserts the exact current text and the script
reports "already patched" and changes nothing if it is not found.

Usage:  python3 rig/.rig-host-2026-09-14-install-application-via-compose.py [path-to-sk-run]
Default path is the repo mirror devtools-stacks/app-host-scripts/sk-run.
A backup is written next to the file as
<name>.bak-install-application-via-compose, with the original mode preserved
- this is an executable forced-command script.
"""
import io
import os
import pathlib
import shutil
import sys

SLUG = "install-application-via-compose"

DEFAULT = (
    pathlib.Path(__file__).resolve().parent.parent
    / "devtools-stacks"
    / "app-host-scripts"
    / "sk-run"
)

PATH = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT

INSTALL_OLD = """  install)
    # Dependencies for a node stack. `npm ci` when a lock file exists, because a run has to measure the
    # versions the repository names rather than whatever resolved today; `npm install` only when there is
    # no lock. It writes into the container's own volume, never into the synced tree.
    src="$(call_source "$app")"
    [ -f "$src/package.json" ] || deny "'$app' has no package.json — nothing to install"
    heavy_guard -x
    if [ -f "$src/package-lock.json" ]; then
      tool_run "$app" npm ci --no-audit --fund=false
    else
      tool_run "$app" npm install --no-audit --fund=false
    fi
    ;;
"""
INSTALL_NEW = """  install)
    # Dependencies for a node stack. `npm ci` when a lock file exists, because a run has to measure the
    # versions the repository names rather than whatever resolved today; `npm install` only when there is
    # no lock. It writes into the container's own volume, never into the synced tree.
    src="$(call_source "$app")"
    [ -f "$src/package.json" ] || deny "'$app' has no package.json — nothing to install"
    heavy_guard -x
    if is_component "$app"; then
      if [ -f "$src/package-lock.json" ]; then
        tool_run "$app" npm ci --no-audit --fund=false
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
    ;;
"""

CHANGES = [
    ("install routes an application through its own compose stack", INSTALL_OLD, INSTALL_NEW),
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
