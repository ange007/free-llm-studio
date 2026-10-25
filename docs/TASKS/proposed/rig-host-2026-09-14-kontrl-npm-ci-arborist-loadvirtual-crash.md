---
id: rig-host-2026-09-14-kontrl-npm-ci-arborist-loadvirtual-crash
project: free-llm-studio
source: measurement
severity: minor
depends_on: []
evidence:
  - "Found while proving `rig-host-2026-09-14-sk-run-install-for-an-application-runs-npm-ci-in-an-empty-directory`:
    once `sk-run install kontrl` was routed to run `npm ci` inside kontrl's own compose `app` service
    (`docker compose -f /opt/stacks/kontrl/docker-compose.yml run --rm app npm ci --no-audit --fund=false`,
    `/app` bind-mounted from `/opt/data/cloud/mega/Domains/kontrl`), it failed with `npm ERR! code EUSAGE`
    claiming no usable `package-lock.json` exists."
  - "That message is misleading: `package-lock.json` is present and valid inside the container
    (`/app/package-lock.json`, `lockfileVersion: 3`, confirmed by parsing it) - the real cause, from
    npm's own debug log, is a crash one layer down: `34 verbose loadVirtual TypeError: Cannot read
    properties of undefined (reading 'extraneous')` at
    `@npmcli/arborist/lib/arborist/load-virtual.js:316:30`, reached from `loadFromShrinkwrap` ->
    `Arborist.loadVirtual` -> `CI.exec`. `npm ci`'s EUSAGE text is npm's generic fallback when arborist's
    load step throws, not a real statement about the lockfile."
  - "`loadVirtual` builds its fast-path tree from `node_modules/.package-lock.json` (present:
    `/opt/data/cloud/mega/Domains/kontrl/node_modules/.package-lock.json`, 980630 bytes, mtime Sep 5
    11:33) rather than re-scanning 1180 real `node_modules` entries. A mismatch between that hidden state
    file and the real `package-lock.json`/`node_modules` contents is the known shape of this npm bug
    class. Reproduced twice, directly (`docker compose run --rm app npm ci`, no `sk-run` involved), so
    this is not caused by the routing fix that surfaced it - the same crash would hit anyone running a
    clean `npm ci` for kontrl today."
  - "Not touched here: repairing or deleting a live application's own `node_modules`/`.package-lock.json`
    is a different, riskier class of change than the routing bug this was found while fixing, and this
    host has a running kontrl in production."
  - "2026-09-15, attempted and stopped short of the destructive step: checked whether the canonical
    checkout's `node_modules` is independent of the live room (conversation `27193055`, worktree
    `/opt/data/cloud/mega/Domains/.worktrees/27193055-a727-4b07-85a1-8d79cb0986ba/kontrl`) before
    touching anything. It is not, and the risk is broader than just that one room: `sk-worktree`'s own
    header comment (`devtools-stacks/app-host-scripts/sk-worktree` lines 8-10) states plainly that a
    tree's `node_modules` (819 MB) is 'never copied — mounted read-only from the canonical directory,
    because with 3 GB free a copy per tree is impossible.' Confirmed live: the room's own worktree has
    no real `node_modules` directory at all - `ls` shows it as a *symlink*,
    `node_modules -> /workspace/kontrl/node_modules`, which is dangling on the bare host (`/workspace`
    doesn't exist there) but resolves inside whatever container mounts the canonical checkout at
    `/workspace/kontrl` - i.e. it points back at the exact same physical directory this task would
    `rm -rf`."
  - "More decisive than the worktree question: kontrl's own production `docker-compose.yml`
    (`/opt/stacks/kontrl/docker-compose.yml` on 192.168.1.247) bind-mounts
    `${SRC:-/opt/data/cloud/mega/Domains/kontrl}:/app` with no override, and `docker compose ls` shows
    exactly that project - `kontrl`, 8 services - currently `running`. `docker ps` at the time of
    checking showed `kontrl-app-1` (up 27h), `kontrl-ssr-1` (up 2d, running `npm run ssr:serve` as its
    foreground command), `kontrl-reverb-1`, `kontrl-queue-1` (up 39m), and `kontrl-scheduler-1` (up 2d)
    all live against this same canonical directory. `node_modules` there is a real directory, not a
    symlink (`/opt/data/cloud/mega/Domains/kontrl/node_modules/.package-lock.json`, 980630 bytes, mtime
    Sep 5 - matches what was found originally), so it is the one actually serving `ssr`'s live Node
    process, `reverb`'s broadcast server, and the queue worker right now, not merely a spare copy sitting
    next to a separate production tree. `rm -rf` on it would pull `node_modules` out from under multiple
    already-running production processes in real time, not just risk the live room's editing session -
    this is broader and more certain harm than the task file anticipated. Stopped here without running
    `rm -rf` or `npm install`; nothing under `/opt/data/cloud/mega/Domains/kontrl` or the live room's
    worktree was modified. This remains open: the fix likely needs a maintenance window (stop or at
    least accept a restart of `app`/`ssr`/`reverb`/`queue`/`scheduler`) rather than a live `docker compose
    run --rm app npm ci` against the shared tree."
acceptance: "`npm ci` (via `sk-run install kontrl` or the same `docker compose run --rm app npm ci`
  directly) completes without the `loadVirtual` TypeError and reports a real package count. Proven by
  running it and showing exit 0 with an 'added N packages' line, or by showing the node_modules/lock
  mismatch was the cause and is now consistent (e.g. after a clean `rm -rf node_modules && npm install`
  taken with its own backup, not folded into any other task)."
generated_by: measurement
proposed_on: 2026-09-15
priority: P2
estimate_h: 1
triage: "unverified: not re-run (touches the live dependency tree) (2026-10-13)"
---

# `npm ci` for kontrl crashes inside npm's own arborist, not on anything `sk-run` controls

Found on the way while proving `rig-host-2026-09-14-sk-run-install-for-an-application-runs-npm-ci-in-an-empty-directory`:
once that task made `install <app>` route through kontrl's own compose stack instead of an invented
`/libs/kontrl` path, `npm ci` finally ran against the real tree - and immediately crashed inside
`@npmcli/arborist`'s `loadVirtual` step, which npm then reports to the caller as the wrong thing
(`EUSAGE: no usable package-lock.json`) even though a valid one is right there.

The crash sits in code that trusts `node_modules/.package-lock.json` (npm's own cache of "what did I put
here last time") to skip re-reading 1180 real `node_modules` entries. Something in that file no longer
matches the real tree closely enough for `loadVirtualLink` to do its lookup, and it throws instead of
falling back to a full scan. This is exactly the shape of corruption an interrupted MEGA sync can leave
behind (see `memory/crash-truncation-recovery.md`), though that has not been confirmed as the specific
cause here - only that the mismatch is real and reproducible without `sk-run` in the loop at all.

Left alone here deliberately: touching a live application's own dependency tree to repair or regenerate
`.package-lock.json` is a different risk class than the routing bug this was found while fixing, and this
host runs the real kontrl. A safe repair (most likely: `rm -f node_modules/.package-lock.json` to force a
full re-scan instead of the virtual fast path, or a full `rm -rf node_modules && npm install` with its own
backup) belongs in its own task, proven on its own, with kontrl's running containers accounted for before
anything is removed.
