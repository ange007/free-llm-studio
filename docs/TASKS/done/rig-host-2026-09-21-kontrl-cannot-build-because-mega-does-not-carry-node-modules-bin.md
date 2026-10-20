---
id: rig-host-2026-09-21-kontrl-cannot-build-because-mega-does-not-carry-node-modules-bin
project: free-llm
source: measurement
severity: major
evidence:
  - "`kontrl-ssr-1` on the application host was in a restart loop with **2,540 restarts** when found on
    2026-09-21, every sibling container up 40h. Its log: `[ssr] unhandledRejection: Error
    [ERR_MODULE_NOT_FOUND]: Cannot find module '/app/dist/server/server-entry.js' imported from
    /app/server.js`."
  - "`/opt/data/cloud/mega/Domains/kontrl/dist/` did not exist at all - the SSR bundle had never been
    built, so `npm run ssr:serve` could never succeed."
  - "Building it failed at the first step: `npm run build` in `kontrl-app-1` answered `sh: 1: cross-env:
    not found`."
  - "**The title's diagnosis is wrong, and that is the most useful thing in this file.** The canonical
    checkout's `node_modules/.bin` is complete and always was: 87 packages under
    `/opt/data/cloud/mega/Domains/kontrl/node_modules` declare a `bin`, **88 entries are present, 0
    missing**, `cross-env` and `vite` among them, all valid symlinks dated Sep 5. MEGA cannot have
    damaged them because MEGA never sees them - `kontrl/.megaignore` carries `-dnG:node_modules`, and
    `mega-sync` reports the pair at 87.56 MB / 4,078 files while `node_modules` alone is 846 MB / 1,175
    packages."
  - "What was actually broken was **which directory the container was reading**. `docker inspect
    kontrl-app-1`: `/app` <- `/opt/data/cloud/mega/Domains/.worktrees/86ba2a06-55fb-41b9-9572-ce95cdde9b34/
    kontrl` - an agent room's task tree - and with **no** `/app/node_modules`, `/app/vendor` or
    `/app/public/build` mount, which are exactly the three that `docker-compose.worktree.yml` exists to
    add. A git worktree cannot have `node_modules` of its own: it is gitignored, so `git worktree add`
    does not bring it. All fourteen other kontrl/vicus containers were on their canonical checkout."
  - "By the time it was found that tree had been **deleted** by the hourly `sk-worktree-gc.timer`, so the
    container was bind-mounted onto nothing: `docker exec kontrl-app-1 ...` answered `current working
    directory is outside of container mount namespace root -- possible container breakout detected`.
    Nothing in the rig looks for that state."
  - "The cause is one line. `sk-run` keeps `-f docker-compose.yml [-f docker-compose.worktree.yml]` in
    `$COMPOSE_FILES` and appends the overlay whenever `--in=<key>` names a tree - but its `e2e` verb runs
    a bare `docker compose up -d db app web`, with `$SRC` already pointing at the room's tree. That
    recreates the **persistent** app and web services on the tree, without the dependencies, and leaves
    them there for the gc to orphan. `up` and `restart` inherit `$SRC` the same way and would move the
    whole stack - ssr, queue, scheduler, reverb - onto one room's branch."
  - "The room half, measured separately and worth as much: **every one of the eleven trees** under
    `.worktrees` had no `node_modules` at all, bar two left by rooms that had run their own install. The
    live room `ec726fc7` (vicus) sat in `/workspace/.worktrees/ec726fc7-.../vicus` where `ls node_modules`
    was `No such file or directory`, while `/workspace/vicus/node_modules/.bin` held 50 entries three
    directories away; `npx --no-install vite` there answered `npm error npx canceled due to missing
    packages`. That is the hour an agent lost on a test task it could not run."
acceptance: "`npm run build` completes in the kontrl container and `dist/server/server-entry.js` exists;
  `docker start kontrl-ssr-1` then stays up rather than restarting. And the underlying rule is written
  down: how an npm script is expected to find its binaries in a MEGA-synced tree, so the next project does
  not rediscover this."
generated_by: measurement
proposed_on: 2026-09-21
done_on: 2026-09-21
---

# It was never the sync. It was which directory the container had been left reading

Two failures stacked, and the visible one pointed at the wrong layer. A container restarting forever
because a file is missing; a build that cannot run to produce it; and, underneath both, a service
container quietly reading an agent room's task tree instead of the project.

`node_modules` is *excluded* from the MEGA sync in every project (`-dnG:node_modules`), so it never
travels and its symlinks are never at risk. It exists exactly once per project, in the canonical checkout
on the application host, and there it is intact. `cross-env: not found` was the truth about a **git
worktree**, which cannot have `node_modules` at all — and the container had been pointed at one by
`sk-run`'s `e2e` verb and never pointed back.

So there were two things to fix, one at each end of the same mistake: a tree used as a mount source
before it has dependencies, and a tree used as a mount source after it has been deleted.

## What changed

`rig/.worktree-overlay-for-persistent-services.py` → `sk-run`

- `e2e`'s `docker compose up -d db app web` and its two `docker compose exec` calls take
  `$COMPOSE_FILES`, so a tree woken as a service gets the read-only `vendor`, `node_modules` and
  `public/build` the overlay is for.
- `up` and `restart` `unset SRC DB_DATABASE`. They manage the *persistent* stack — the comment on `up`
  says so outright — and a room's tree is served by the one-off `run --rm` containers every other verb
  already uses.

`rig/.worktree-node-modules-link.py` → `sk-worktree`

- `link_deps()` gives a tree a **relative** symlink `node_modules -> ../../../<project>/node_modules`.
  Relative because the same directory is read at three prefixes — `/opt/data/cloud/mega/Domains` on both
  hosts, `/workspace` and `/projects` in the canvas container — and an absolute path is right at one and
  wrong at the other two. It is called from `scaffold_tree` (new trees), from `repair` (on demand) and
  from the `gc_project` loop, which the hourly `sk-worktree-gc.timer` already runs over every tree, so
  trees the agent server made for itself are backfilled with nobody running anything. A tree holding a
  **real** `node_modules` directory — a room that installed — is left alone.
- `unpin_orphans()` recreates a container whose `/app` source is missing and was inside the trees root,
  on the canonical source its own compose project names. Narrow by construction: a live e2e run, whose
  tree exists, is invisible to it.

`rig/README-mega-sync.md` gains **"Where an npm script finds its binaries"** — the rule the acceptance
asked for, including the two hazards this design accepts (the tree-side link is shared and writable
where the container overlay is read-only, and two lanes building at once share `node_modules/.vite`).

## Proof

```
$ sk-run  (SSH_ORIGINAL_COMMAND="npm kontrl build")
dist/server/server-entry.js                            5,732.06 kB
✓ built in 27.04s
---EXIT:0---

$ ls -l /opt/data/cloud/mega/Domains/kontrl/dist/server/server-entry.js
-rw-r--rw- 1 root root 5737251 Sep 21 15:34 .../dist/server/server-entry.js

$ docker start kontrl-ssr-1 && docker inspect kontrl-ssr-1 --format '...'
status=running restarts=0 started=2026-09-21T15:36:58Z
kontrl-ssr-1 Up 9 minutes

$ curl -H 'Host: kontrl.now' http://127.0.0.1/
http=200 bytes=57848
```

57,848 bytes is the rendered page; `sk-run`'s own comment records 3,411 bytes as the empty shell this
service returns when SSR is not working.

The room end, from inside `agent-canvas`, over NFS, in the **live** room's own workdir:

```
$ cd /workspace/.worktrees/ec726fc7-2708-4cdf-bc44-c3307dc2d34e/vicus
node_modules -> ../../../vicus/node_modules
--- .bin entries: 50
vite/5.4.21 linux-x64 node-v22.23.2
Version 1.63.0
vite resolves to /workspace/vicus/node_modules/vite/package.json
require.resolve('@playwright/test') -> /workspace/vicus/node_modules/@playwright/test/index.js
```

`@playwright/test` is the exact import whose absence was reported as `Cannot find package`. The room's
branch (`task/vicus-vicus-settings-59-dotted-glo-ec726fc7`), its admin `gitdir` pointers and its `git
status` were identical before and after the repair pass.

The container path survives the tree-side link — which had to be checked, because the overlay's mount
destination is now a symlink. With `SRC=<tree>` and both compose files:

```
/app/node_modules is: symbolic link
/app/node_modules/.bin/vite
OVERLAY_OK
vite/5.4.21 linux-x64 node-v20.19.2
```

`unpin_orphans` was proved in a throwaway compose project, not by argument: a container started on a
directory under the trees root, the directory deleted under it (`cat: can't open '/app/marker'`), the
installed function run, and afterwards `src=.../unpinleaf` with `/app/marker` reading `canonical`; a
second run is a no-op. **The first version of that function failed this test and claimed it had not** —
it omitted `-p "$proj"`, so compose derived a project name from the compose file's directory, built a
stray `zz-unpin-test-app-1` in a project of its own, and left the orphan exactly as it was while printing
"recreated". It now passes the project name from the container's own label and reports the `/app` source
it actually ends on rather than the one it attempted.

## Left undone, on purpose

- **Nothing restores the stack if an `e2e` run is killed.** The overlay fix stops `e2e` creating a
  *dependency-less* container, and `unpin_orphans` cleans up after the tree is gone, but between those
  two the persistent `app`/`web` of a project stay on the last room that ran e2e against it, serving that
  room's branch to anyone who opens the site. Filed as
  `docs/TASKS/proposed/rig-host-2026-09-21-an-e2e-run-leaves-the-persistent-stack-on-one-rooms-branch.md`.
- **`vendor` is not linked into trees, only `node_modules`.** PHP work reaches the tree through `sk-run`,
  which has the overlay; the measured failure was node's. Composer's autoloader resolving through a
  symlinked `vendor` was not tested and should not be assumed.
- **The two hazards named in the README were not engineered away**: a room's `npm install` in its tree
  writes into the project's one real `node_modules`, and concurrent lanes share `node_modules/.vite`.
  Neither has been observed biting; both are now written down rather than fixed.
