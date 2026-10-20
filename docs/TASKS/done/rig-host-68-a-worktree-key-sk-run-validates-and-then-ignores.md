---
id: rig-host-68-a-worktree-key-sk-run-validates-and-then-ignores
project: free-llm
source: measurement
severity: major
status: done
closed: 2026-09-14
depends_on: []
evidence:
  - "rig-canvas-66 (item 3) asked to measure the disk/time cost of giving each room's overlay its own
    build output, on the assumption that source is already per-room (via the native git worktree,
    confirmed real: `/opt/data/cloud/mega/Domains/.worktrees/01638acd.../pie-js` exists, stands on
    `task/components-pie-js-pie-js-15-...`, and already has its own 302-entry `node_modules` the agent
    installed itself) and only `dist/`/`node_modules/.cache` are shared. Reading `sk-run` (mirrored at
    `devtools-stacks/app-host-scripts/sk-run`, confirmed identical to the live
    `/usr/local/bin/sk-run` on 192.168.1.247 in every line this task touches) end to end shows the real
    gap is upstream of that: for a **component** package (pie-js, and every other entry under
    `components/`/`libs/`), the ServerKit MCP path (`run_npm_script`, `install_deps`, `run_e2e` in
    `devtools-stacks/serverkit-mcp/server.py`, which call `sk-run npm|install <app> ... --in=<key>`)
    validates that the worktree named by `--in=<key>` exists (sk-run:325-341, `[ -d \"$WT_DIR\" ] || deny
    ...`), exports `SRC=$WT_DIR` (sk-run:350) - and then never reads `$SRC` again. Confirmed by grep: one
    match for `SRC=` in the whole file (the export itself), zero for `$SRC`."
  - "`tool_run()` (sk-run:104-129), the function every component `npm`/`install` verb actually calls
    (sk-run:450, :470, :472), computes its own source path fresh via `app_source(\"$target\")`
    (sk-run:52-60), which only ever returns the **canonical** `$PROJECTS/components/$1` or
    `$PROJECTS/libs/$1` - never `$WT_DIR`. Its mounts are `-v $PROJECTS/components:/components -v
    $PROJECTS/libs:/libs` (sk-run:112) plus one **globally shared** named volume `nodedeps_$pkg` per
    package (sk-run:118-123, e.g. `nodedeps_pie-js`, confirmed live on 192.168.1.247: `docker volume ls`
    shows it, `docker system df -v` reports 245.8MB, shared with `nodedeps_vue-block-builder` 144.4MB and
    `nodedeps_vue-edit-form-inputs` 301.2MB for the other components). So a call like
    `run_npm_script(app='pie-js', script='build', worktree='01638acd')` passes the existence check for
    that room's own tree and then silently builds/tests the **canonical checkout** - whatever branch it
    happens to be on (confirmed live 2026-09-14: `components/pie-js`'s canonical checkout is `On branch
    future`, not any task branch) - against the one node_modules every component task shares, not the
    room's own branch or its own already-installed dependencies at all."
  - "This is not the same gap rig-canvas-66 (item 3) described. The one concrete, quoted failure it cited
    (pie-js-15's own task file: a transient `Cannot find module '@pie-js/core'` mid-build, gone on retry)
    came from `npm run verify:release`, which is **not** on sk-run's own allowlist for the `npm` verb
    (`test|build|lint|type-check|type-check:checkjs|vue3:readiness|build:lib|build:types|test:vue2|test:coverage|lint:fix`
    - sk-run:435,437,441) - so that command cannot have gone through `tool_run()` at all, and must have run
    directly in the room's own sandbox, in its own worktree, where `node_modules` (confirmed real and
    per-room) and `packages/*/dist` (each package's own directory, `tsBuildInfoFile` a *relative* path per
    `packages/core/tsconfig.json`) are not shared with any other room by anything found so far. Its own
    'consistent with the concurrent agents ... rebuilding shared dist/ output' was offered as a plausible
    explanation, not a confirmed one, and the more likely cause of a same-command flake with 'no source
    change in between' is the monorepo's own internal build ordering (`prepare.mjs`, per
    `bef9d95 build: regenerate the example bundles, and make prepare.mjs own all seven` - a package's
    `dist/types` not yet written when a dependent package's typecheck runs, within one build, one room)."
  - "Disk headroom on the app host, measured 2026-09-14: `df -h /` reports 32G total, 25G used, **5.3G
    available (83% used)**. A fix that duplicates `nodedeps_<pkg>` per active worktree key would cost
    roughly 150-300MB per concurrently active room per component - not enormous for the one or two
    concurrent component tasks seen tonight, but a real bite out of a disk that already has under 6GB
    free, and the wrong lever regardless: the room's own worktree already has a real, agent-installed
    `node_modules` (confirmed on 01638acd) that costs nothing extra to reuse."
acceptance: "run_npm_script/install_deps/run_e2e, called with a worktree key for a component task, either
  operate against that room's own worktree (reusing its existing node_modules when present, matching a
  branch it actually stands on) or refuse plainly instead of silently substituting the canonical checkout;
  proven by dispatching (or reusing) two rooms on the same component with different branches and showing
  a build/test call with each one's own --in=<key> reads that room's own source, not the other's or
  canonical's."
generated_by: measurement
---

# `sk-run` checks a worktree key exists, then forgets it ever asked

`rig-canvas-66` (item 3) set out to measure the cost of giving each room's build output its own
directory, on the assumption that only `dist/`/`node_modules/.cache` are shared while source is already
isolated by the native git worktree. That assumption is correct for a room's **own** bash tool, run
directly in its own worktree — real evidence for this: `01638acd`'s own tree already has 302 entries under
`node_modules`, workspace-linked with relative symlinks (`@pie-js/core -> ../../packages/core`, entirely
inside that same worktree), and a build config (`tsBuildInfoFile`) that never leaves the package's own
directory.

What is actually shared, and shared unconditionally, is a different and narrower path: the three ServerKit
MCP tools that reach the app host over SSH (`run_npm_script`, `install_deps`, `run_e2e` for a
`components`/`libs` package). Each of these passes a worktree key (`--in=<key>`) into `sk-run`, which
spends real effort validating that a tree with that key exists (denying the call otherwise) and then, for
exactly this class of package, throws that effort away: the function that actually runs the container
(`tool_run`) recomputes its source path from scratch and always lands on the canonical checkout plus one
node_modules volume shared by every task that has ever touched that package. A room asking to prove its
own branch's tests pass this way is, without any error or warning, proving something about a different
tree instead — likely `future` or `main`, not its own branch — and two such calls for the same package,
run close together, are genuinely racing on the same directory and the same dependency volume, which
`rig-canvas-66`'s file lock/mutex framing would have been the right answer to, had this been the mechanism
behind the one concrete failure it quoted (it most likely was not — see evidence above).

## Closed 2026-09-14

Patch: `rig/.rig-host-68-worktree-source-for-components.py` (idempotent; asserts the exact text it
replaces and prints `already patched` on a second run). Live file `/usr/local/bin/sk-run` on VM 105
(192.168.1.247) backed up first to `/usr/local/bin/sk-run.bak-worktree-source-for-components`, mode
`-rwxr-xr-x` preserved on both the backup and the installed file. Repo mirror
`devtools-stacks/app-host-scripts/sk-run` is byte-identical to live afterwards
(`md5 de76525f7412d146013e6c9672464d59` on both).

The mirror was **not** identical to live when this task was opened, contrary to the evidence above: it
lagged by two hunks that were sitting uncommitted in the main checkout (`new-app`'s world-readable sweep,
and the `ssr` restart after a build). That was committed first, as a separate baseline, so this change's
own diff shows only this change.

### What was re-verified before changing anything

- One `SRC` in the whole live script (`360: export SRC="$WT_DIR"`), read by nothing in it. Only kontrl's
  and vicus's `docker-compose.worktree.yml` read it, through compose's own variable substitution.
- `components/pie-js`'s canonical checkout is still `On branch future`.
- Two live rooms are already on that component on different branches —
  `.worktrees/01638acd.../pie-js` on `...-01638acd` (298 entries of its own `node_modules`, **zero**
  absolute symlinks anywhere in the tree, so every workspace link survives being mounted at a different
  path) and `.worktrees/45359022.../pie-js` on `...-45359022`. Both were proving `future`.
- `df -h /`: 5.3-6.3G free of 32G, unchanged before and after this work.
- Docker orders nested bind-mount destinations itself: verified on this host with `busybox`, the inner
  mount wins whichever order the `-v` flags are given in, and a `:ro` volume over `node_modules` inside a
  bind-mounted tree is still read-only.

### What changed

1. `tool_run()` takes the room's own tree as its source and bind-mounts it over the package's own path in
   the container. `/components` and `/libs` stay canonical underneath, so a neighbour imported by
   `file:../<neighbour>` still resolves.
2. `node_modules` follows the tree: its own when it has one (nothing is mounted over it), otherwise the
   shared `nodedeps_<pkg>` volume **read-only** — the fallback shape `sk-worktree`'s own header already
   describes for `vendor`/`node_modules`. `install` is the exception: writing is its whole job, so it
   writes into the room's own tree, exactly where that room's own agent would have written. **Nothing is
   duplicated per key** — measured after the proof runs, `nodedeps_pie-js` is still 245.8MB and `df` is
   unchanged.
3. Verbs a component cannot serve now refuse plainly. `tests`, `e2e`, `migrate`, `status` and the rest all
   used to end in `run()`'s `cd "$dir"` with `$dir=/opt/stacks/<pkg>`, which does not exist for a
   component, so the caller got `DENIED: cannot enter /opt/stacks/pie-js` — a broken host, not a wrong
   request. This is the "or refuse plainly" half of the acceptance, and it covers `run_e2e`.
4. `--in=.`, `--in=..` and any key containing `..` are refused. The old character class
   (`*[!a-zA-Z0-9._-]*`) let them through; inert while `$WT_DIR` only chose a compose variable and a
   database name, not inert once it chooses a bind-mount source. The resolved tree must also sit inside
   the trees root (`readlink -f` is a no-op on the real path here, so kontrl/vicus see the same `$SRC`).
5. `sk-worktree prep` is skipped for components. It is a Laravel scaffold and its "already prepped" test
   is the absence of `.env` — which a component never has, so it ran on **every** component call.
   Measured: one call of `npm pie-js type-check --in=01638acd` created `storage/framework/...` and
   `bootstrap/cache` inside a live room's pie-js tree (removed again by hand). It no longer does.
6. `tool_run()`'s dependency loop used `dir` as its loop variable and `run()` then `cd`-ed into whatever
   the loop left behind. That accident is why a component call worked at all. The loop variable is
   renamed and `dir` is set on purpose to the source this call read.

### The acceptance, through the real MCP path

Two disposable pie-js worktrees were created on distinct branches (`zz-rig-host-68-alpha` /
`-beta`, 9.8M of source each, removed afterwards along with their branches — the live rooms were not
used as test subjects). Each carries its own `MARK` file and its own `vue3:readiness` script; the
canonical checkout has no such script, so "reads canonical" is visible as an npm error rather than as a
full test run. Every call below went through `serverkit-mcp` on LXC 109, i.e. the real
`ssh -i id_sk` forced-command path.

Before, on the unpatched live script:

```
SSH_ORIGINAL_COMMAND='npm pie-js vue3:readiness --in=zzh68alpha' /usr/local/bin/sk-run
npm error Missing script: "vue3:readiness"
---EXIT:1---
```

After:

```
### run_npm_script worktree='zzh68alpha'
    command : npm pie-js vue3:readiness --in=zzh68alpha
    exit    : 0 denied: False
    | MARK=ROOM-ALPHA
    | NODE_MODULES=THIS-TREES-OWN
    | NODE_MODULES_WRITABLE=yes

### run_npm_script worktree='zzh68beta'
    command : npm pie-js vue3:readiness --in=zzh68beta
    exit    : 0 denied: False
    | SOURCE-TREE=/components/pie-js
    | MARK=ROOM-BETA

### run_npm_script worktree=''
    command : npm pie-js vue3:readiness
    exit    : 1 denied: False
    | npm error Missing script: "vue3:readiness"

### run_e2e worktree='zzh68alpha'
    command : e2e pie-js --in=zzh68alpha
    denied  : True | output: DENIED: 'pie-js' is a component: it has no compose stack, so there is
              nothing for 'e2e' to run against (components take: npm, install)
```

`install_deps` writes into the room's own tree and a later `run_npm_script` sees it:

```
### install_deps worktree='zzh68beta'
    command: install pie-js --in=zzh68beta exit: 0 denied: False
### run_npm_script after install
    MARK=ROOM-BETA
    HAS_OWN_NODE_MODULES=true
```

and its logged command line names the tree, with the shared volume absent entirely:

```
app=pie-js verb=install -> docker run --rm -v .../components:/components -v .../libs:/libs
  -v .../.worktrees/zzh68beta/pie-js:/components/pie-js
  -v nodedeps_ep-builder:/components/ep-builder/node_modules:ro
  -v nodedeps_vue-block-builder:/components/vue-block-builder/node_modules:ro
  -v nodedeps_vue-edit-form-inputs:/components/vue-edit-form-inputs/node_modules:ro
  -w /components/pie-js ... node:22-slim npm ci --no-audit --fund=false
```

The read-only fallback for a tree with no dependencies of its own, from the same log:

```
-v .../.worktrees/zzh68alpha/pie-js:/components/pie-js
-v nodedeps_pie-js:/components/pie-js/node_modules:ro
```

Refusals:

```
e2e pie-js --in=zzh68alpha    -> DENIED: 'pie-js' is a component ... (components take: npm, install)
tests pie-js --in=zzh68alpha  -> DENIED: 'pie-js' is a component ...
npm pie-js ... --in=..        -> DENIED: bad worktree key
npm pie-js ... --in=.         -> DENIED: bad worktree key
npm pie-js ... --in=zzh68     -> DENIED: worktree key 'zzh68' matches 2 trees - be exact
npm pie-js ... --in=nosuchkey -> DENIED: worktree /opt/.../.worktrees/nosuchkey/pie-js does not exist
```

And on a real room, afterwards: `npm pie-js vue3:readiness --in=45359022` mounted
`.worktrees/45359022-8dc1-48e2-909c-5d13c887d4f1/pie-js:/components/pie-js` and left no `storage/`,
no `bootstrap/` and no `.sk-worktree-pie-js` behind.

### kontrl and vicus: verified untouched, not assumed

Their path is compose + `$SRC` + `docker-compose.worktree.yml`, and none of it is on any line this patch
changes. Empirically, the same command run through the unpatched live script and the patched one:

- `migrate-status kontrl --in=2151c8b0` — 11 lines of output each, `diff` clean apart from the random
  `kontrl-app-run-<hex>` container name, same `---EXIT:1---`, same pre-existing
  `Class "ElForastero\Transliterate\Map" not found` from that tree's vendor.
- `php-version vicus` and `php-version vicus --in=93547f2e` — `PHP 8.3.33 (cli)` and `---EXIT:0---` from
  both scripts, both with and without a key.
- The canonical (no `--in`) component path is byte-identical too: the logged `docker run` line for
  `npm pie-js vue3:readiness` with no key is the same string before and after the patch, shared
  `nodedeps_pie-js` mounted read-write exactly as before.
- The two key checks added in 4 are the only change any caller shares. No key in use can fail them: the
  keys in `sk-run`'s own log are conversation ids and short hex (`2151c8b0`, `985a9339`, `verify61`), none
  containing `..`, and `readlink -f` returns the trees root and every tree path unchanged on this host.

## Two things found on the way, filed separately

- `sk-run install <app>` for an **application** is broken and has been silently: `tool_workdir()` returns
  `/libs/<app>` for anything that is not under `components/`, so `install vicus` runs
  `docker run -w /libs/vicus ... npm ci` against a path that does not exist inside the container. Docker
  creates it — inside the `$PROJECTS/libs` bind mount, i.e. on the **MEGA-synced tree**. Measured:
  `/opt/data/cloud/mega/Domains/libs/vicus` (empty, mtime Sep 13 05:08) and `.../libs/kontrl` (empty,
  mtime Sep 8) exist and match `sk-run` log lines for exactly those two `install` calls. Left as-is here
  deliberately: it is an application-path change, not a component one.
- `git worktree prune` in `components/pie-js` deregisters **every live room's tree at once**. The admin
  `gitdir` files the agent server writes contain the canvas container's path
  (`/workspace/components/pie-js/.git/worktrees/...`), which does not exist on the app host, so prune
  judges all of them stale. Found by causing it during this work and repairing it immediately: the three
  entries (`pie-js`/01638acd, `pie-js1`/6f21908a, `pie-js2`/45359022) were rebuilt by hand
  (`gitdir`, `commondir`, `HEAD`) and each index restored with `git read-tree HEAD`, which never touches
  the working tree. Verified afterwards: `git worktree list` shows all three on their own branches, and
  01638acd's `git status` is the same ` M packages/element/src/pie-editor.ts` it showed beforehand. No
  branch was lost — prune removes admin entries, not refs. `sk-worktree prep` already contains the fix
  for the cause (it rewrites an absolute pointer to a relative one) but only runs for applications, and
  now, after change 5 above, deliberately never for components. The 4th pie-js tree, `3931ac24`, was
  already deregistered with a `/workspace/...` pointer before any of this and was left as found.
