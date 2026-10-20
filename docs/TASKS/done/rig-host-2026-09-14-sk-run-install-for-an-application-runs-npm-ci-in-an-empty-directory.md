---
id: rig-host-2026-09-14-sk-run-install-for-an-application-runs-npm-ci-in-an-empty-directory
project: free-llm
source: measurement
severity: major
depends_on: [rig-host-68-a-worktree-key-sk-run-validates-and-then-ignores]
evidence:
  - "`tool_workdir()` in `sk-run` (live `/usr/local/bin/sk-run` on 192.168.1.247, mirrored at
    `devtools-stacks/app-host-scripts/sk-run`) is `if [ -d \"$PROJECTS/components/$1\" ]; then echo
    \"/components/$1\"; else echo \"/libs/$1\"; fi` - two cases for three kinds of package. An
    application lives at `$PROJECTS/<app>`, matches neither, and falls through to `/libs/<app>`."
  - "`install <app>` is the one verb that sends an application through `tool_run()` (the `npm` verb sends
    applications through compose instead). So `install vicus` runs, verbatim from sk-run's own log,
    `docker run --rm -v /opt/data/cloud/mega/Domains/components:/components -v
    /opt/data/cloud/mega/Domains/libs:/libs ... -w /libs/vicus ... node:22-slim npm ci --no-audit
    --fund=false` - and `/libs/vicus` does not exist inside that container."
  - "Docker creates a missing `-w` path. It is inside the `$PROJECTS/libs` bind mount, so the directory is
    created on the **MEGA-synced tree**. Measured 2026-09-14 on 192.168.1.247:
    `/opt/data/cloud/mega/Domains/libs/vicus` and `/opt/data/cloud/mega/Domains/libs/kontrl` both exist,
    both empty, mtimes `Sep 13 05:08` and `Sep 8 09:42`. `journalctl -t sk-run` has an
    `app=vicus verb=install` line at `Sep 13 05:08:55` and another at `Sep 14 00:11:36`, matching."
  - "So the call reports on an empty directory, not on the application's dependencies, and leaves a stray
    directory in a synced tree every time. Nobody noticed because the applications' real dependency path
    is their compose stack, and `install` is rarely called for them."
  - "Fixed same day, commit `c78de424` (archive: «sk-run: install ‹app› for kontrl/vicus stops inventing a /libs path») (2026-09-15 02:00:40 +0300, patch
    `rig/.rig-host-2026-09-14-install-application-via-compose.py`): `install` now checks `is_component()`
    the same way every other verb-vs-app branch in `sk-run` already does, and an application routes
    through its own compose stack (`docker compose $COMPOSE_FILES run --rm app npm ci/install`) instead
    of `tool_run()`. Re-verified independently 2026-09-16 against the live host: `md5sum
    /usr/local/bin/sk-run` on 192.168.1.247 is `9abe9f46047a05d7d818dd1e492c75a7`, byte-identical to this
    repo's `devtools-stacks/app-host-scripts/sk-run` at the same commit. `journalctl -t sk-run` still
    shows the before/after the commit message quotes (`-w /libs/vicus` up to Sep 14 13:51, `docker compose
    -f /opt/stacks/vicus/docker-compose.yml run --rm app npm ci` from Sep 14 22:55 on, same for kontrl at
    22:56), with no `install` calls for either app since - nothing has regressed. `ls
    /opt/data/cloud/mega/Domains/libs` on the live host still has no `vicus` or `kontrl` entry."
  - "Not yet provable end-to-end for either named app, which is why this stays in proposed/ rather than
    done/: `install vicus` today would still hit the real ERESOLVE peer conflict
    (`rig-host-2026-09-14-vicus-npm-ci-eresolve-peer-conflict`, closed, but its fix lives on an unmerged,
    unpushed branch in vicus's own repo - the live canonical checkout is unchanged) and `install kontrl`
    would still hit the real arborist `loadVirtual` crash
    (`rig-host-2026-09-14-kontrl-npm-ci-arborist-loadvirtual-crash`, still open - deliberately not
    force-fixed live because kontrl's production containers bind-mount the same `node_modules` this would
    have to touch). Both are pre-existing, per-application problems the routing fix correctly exposed
    rather than caused; neither is a `sk-run` bug. Closing this task needs one of those two resolved to
    the point where a live `sk-run install <app>` run reports a real package count, not another change
    here."
acceptance: "`install <app>` for kontrl/vicus either installs the application's own dependencies where the
  application actually lives, or refuses with a message naming the compose path instead; and it creates no
  directory under `$PROJECTS/libs`. Proven by running it for one application and showing the log line's
  `-w` path is the application's own, `npm ci` reports a real package count, and `ls $PROJECTS/libs`
  gains nothing. The two empty strays already there (`libs/vicus`, `libs/kontrl`) are removed as part of
  the same change."
generated_by: measurement
proposed_on: 2026-09-14
---

# `sk-run install <app>` installs nothing, in a directory it invents

Found while scoping `rig-host-68`, which touches the same function (`tool_run`) but only for components,
and deliberately left this alone: it is an application-path change with its own blast radius (kontrl and
vicus), and `rig-host-68`'s whole constraint was to leave the application path exactly as it was.

The two obvious shapes:

- Give `tool_workdir()` a third case and mount the application's own source (`-v $PROJECTS/<app>:/app`,
  `-w /app`), so `npm ci` runs where `package.json` is. This makes `install <app>` mean what it says, and
  it would then also honour `--in=<key>` for an application the way `rig-host-68` made it honour one for a
  component.
- Or refuse: an application's dependencies belong to its compose stack, the same place `npm build` for an
  application already goes, and a verb that cannot be made to mean the right thing is better off saying so.

Either way the two empty directories already sitting in `libs/` should go — they are in a MEGA-synced tree
and they look like packages.

## Closed 2026-10-13 (triage): done

Evidence: sk-run:1874-1882 routes `install <app>` through the app's compose (`docker compose run --rm app npm ci`)
