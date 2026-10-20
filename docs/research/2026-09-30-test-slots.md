# Parallel, resettable test slots for rooms, the gate and operator agents

Measured 2026-09-30: agents rebuilt a Linux environment from scratch at every step - clone, `uv`/`node`
download, Playwright chromium download - 10-20 minutes each time. pie-js e2e could not run at all (no
browser was ever installed for it). Rooms, the gate and operator agents test concurrently today, on the
same two hosts, with no shared cache and no concurrency limit beyond `sk-run`'s own.

## SLOT

A slot is `(project, key)` - `key` is a room cid, a task id, or an agent name. Its name is
`<project>__<sanitized key>` (mirrors `sk-run`'s own `--in=<key>` / `WT_KEY`, which is already this same
idea for PHP apps). A slot owns, and only it writes to:

- its checkout/worktree,
- its `node_modules` (unless served read-only from the shared cache, below),
- build output,
- a test database - PHP apps already get `<app>_test_<key>` via `sk-run`,
- one allocated port (e2e/preview),
- container names suffixed with the slot.

## SHARED, concurrency-safe

- `uv` cache, npm cache - both are safe under concurrent access by design (content-addressed).
- Playwright browsers, `PLAYWRIGHT_BROWSERS_PATH` - one shared download per browser version.
- Docker images, including a `mcr.microsoft.com/playwright:vX.Y.Z-jammy` image matching each node
  project's own `@playwright/test` version - resolved from `package.json`, pulled once, reused by
  every slot of that project.
- `node_modules` keyed by lockfile hash (sha256 of the lockfile content): a slot whose lockfile
  matches a cache entry gets a copy via `cp -a --reflink=auto` (near-instant copy-on-write where the
  filesystem supports it, a plain copy otherwise - never a hardlink, so a test that writes inside
  `node_modules` cannot corrupt another slot's copy). A slot whose lockfile differs builds its own
  entry and publishes it back to the cache under its own hash; a cache entry is never mutated in
  place.

## RESOURCES

- A per-slot `flock` (one job per slot at a time; a second call for the same slot waits, or is
  refused with a clear message past a timeout).
- A host-wide counting semaphore for heavy jobs, sized from the host:
  - 105 (measured 2026-09-30: 4 cores, ~14 GB total / ~8 GB available, 9 GB disk free) -> 2 heavy
    jobs, same figure the task gave.
  - 109 (measured 2026-09-30: 4 cores, 12 GB total / ~8 GB available, 32 GB disk free) -> 2 heavy
    jobs, same formula.
  - Implemented as N lock files (`heavy.0.lock` .. `heavy.N-1.lock`); a job takes the first free one.
    None free -> it joins a FIFO wait file and polls, printing "busy, waiting for `<slot>`" until a
    ticket frees or a timeout (default 15 minutes, matching `sk-run`) is hit.
  - On 105, a heavy job **also** takes `sk-run`'s own `/var/lock/sk-heavy.lock`, in the same
    shared/exclusive mode `sk-run` already uses (`-s` suites, `-x` builds) - this is the "reuse
    `sk-run`'s heavy-mode logic" requirement: a `proj-test` build and an `sk-run npm build` can never
    both hold the host at once, because they contend for the identical file. No second mechanism
    exists; the counting semaphore only adds the "at most 2 concurrent" cap `sk-run` did not need
    when it was the only caller.
- Per-job `docker run -m`/`--cpus` limits sized to leave the other slot room.

## LIFECYCLE

- **create**: on first use of a slot name.
- **reset**: slot tree back to its clean head (`git checkout -- .` + `git clean -fdx` scoped to the
  slot's own ignore rules), caches kept - seconds.
- **reset --full**: wipe the slot directory and recreate it empty.
- **gc**: remove slots idle more than `SLOTENV_GC_DAYS` (default 14).
- **reset --all**: `gc` every slot plus wipe the shared caches - back to nothing but images.
- **status**: slots (owner, age, disk, running job, queue position), cache versions.

## RUN: the gate (added 2026-10-07)

`rig-test-env run --slot X [--timeout S] [--memory-max SIZE] [--wait S] -- <pytest args>` is the only way to run
a suite in a loaded slot. On 2026-10-07 three pytest runs (~2.45 GB each) plus a `restic` hung in D state filled
LXC 109 (12 GB): memory pressure "full" ~64 % for 3 hours, 58 processes in D state, hypervisor load 127. "At most
2 at a time" had lived only in agent briefs; now the tool enforces it.

- **Semaphore**: `RIG_TEST_MAX_PARALLEL` (rig.conf, default 2) flock files `/run/rig-test-env/run-N.lock`. The
  kernel drops a flock when its holder dies, so a crash or kill -9 cannot leave a slot taken. A further run
  waits (`--wait`, default 900 s), printing who holds the slots and since when, and exits 4 if the wait runs out.
- **Memory admission**: also waits while `min(MemAvailable, memory.max - memory.current)` is below the per-run cap.
- **Cap**: a transient `systemd-run --scope` with `MemoryMax` (default 3G, `RIG_TEST_MEMORY_MAX`), `MemorySwapMax=0`
  and `OOMPolicy=kill`: an overrunning run dies inside its own scope, not the container. systemd is PID 1 in 109
  and `systemd-run` works there, so it was chosen over a hand-made cgroup directory (the scope is created, limited,
  killed and removed by systemd, with nothing of ours to clean up). Without systemd the same two limits are
  polled on the run's own process group (resident memory, killpg).
- **Timeout** (default 2700 s): `systemctl kill` of the whole scope, so grandchildren (restic, node) die too.
- Exit: pytest's own code; 124 timeout; 137 killed by memory cap; 4 gate closed; 3 no such slot; 2 bad argument.

Install (109, by the lead, no schema or service change): copy `devtools-stacks/app-host-scripts/rig-test-env` to
`/usr/local/bin/rig-test-env` (mode 755; `slotenv.py` and `rigconf.py` are already in `/usr/local/lib`). Optionally
add `RIG_TEST_MAX_PARALLEL=2` to `/etc/rig.conf` (2 is the default when absent). `/run/rig-test-env` is created on
first use. Note `rig/test-slots-clean-up-after-themselves-devtools.py` pins the md5 of the earlier rig-test-env
as its `to` file; it is for the already-done install and is not re-run for this one.

## ONE mechanism

`devtools-stacks/app-host-scripts/slotenv.py` is the shared library (slot paths, locks, semaphore,
caches, ports, lifecycle) - a single file with no dependency beyond the standard library, so it can be
copied to 105 and 109 unchanged and imported the same way from both.

Two front-ends:

- `proj-test` (105) - project suites for `components/*` and `libs/*` node projects: `unit`,
  `typecheck`, `build`, `e2e-desktop`. **The mobile e2e project is always excluded** - an 8 MP fixture
  at 2.625 dpr becomes a 55 MP canvas and kills the host (measured on pie-js's own mobile suite,
  memory `piejs-mobile-e2e-kills-wsl`). PHP apps are not reimplemented here: `proj-test` delegates to
  `sk-run`'s existing verbs for them.
- `rig-test-env` (109) - the rig's own suite, tiers 1-4 via `rig/run-tests`, with cached `uv`/`node`/
  chromium so a second slot's first run is seconds, not minutes.

`sk-run`'s `npm`/`install` verbs, for a `--in=<key>` call against a component, call into
`slotenv.py`'s node_modules cache (get before `npm ci`, put after) so a room's tree and an operator's
`proj-test` slot on the same lockfile share one cache entry - the same mechanism, not a parallel one.
`sk-run`'s own CLI, verbs and argument shapes are unchanged; the change is additive and fails open
(falls back to today's behaviour if `slotenv.py` is absent or errors).

Code reaches a slot by `slotenv.py load`: a git bundle/tar piped on stdin (109 cannot reach the git
mirror, so a caller does `git bundle create - <ref> | slotenv.py load ...`), an existing worktree
(`--in=<key>`, wraps it rather than copying it - this is how `sk-run` and room worktrees plug in), or
an owner-tree branch (`--branch future`, `git worktree add` from the canonical checkout).

## Out of scope

- A UI. `status` prints a table or `--json`.
- Cross-host slot migration (a slot lives on the host it was created on).
- Anything for the mobile e2e project - excluded by design, not merely by default.
