---
id: rig-host-2026-09-21-an-e2e-run-leaves-the-persistent-stack-on-one-rooms-branch
project: free-llm
source: measurement
severity: major
depends_on:
  - rig-host-2026-09-21-kontrl-cannot-build-because-mega-does-not-carry-node-modules-bin
evidence:
  - "`sk-run`'s `e2e` verb deliberately wakes the **persistent** services rather than a one-off
    container - its own comment explains why (`run --rm app <cmd>` replaces the container's command, so
    php-fpm never starts and nginx has nothing to proxy to). With `--in=<key>` it does that with `$SRC`
    naming the room's task tree, so `<project>-app-1` and `<project>-web-1` are recreated on that room's
    branch."
  - "Nothing puts them back. There is no post-run step, no trap, and a killed or crashed run has no exit
    path at all: `run()` ends in `exec`-like fashion (`timeout ...; echo ---EXIT:$rc---; exit 0`)."
  - "Measured 2026-09-21 on 192.168.1.247: `kontrl-app-1` was found with `/app` <-
    `.worktrees/86ba2a06-55fb-41b9-9572-ce95cdde9b34/kontrl`, a room's tree, while all fourteen other
    kontrl/vicus containers were on their canonical checkout. Nobody had noticed; the room that put it
    there had finished long enough ago that the hourly gc had already deleted the tree."
  - "The visible consequence, while the tree still exists, is worse than the invisible one: `kontrl-web-1`
    proxies to `kontrl-app-1`, and `kontrl-web-1` carries the traefik labels for `Host(\"kontrl.now\")`.
    So for as long as the pin lasts, **the site serves one room's unmerged branch to anyone who opens
    it** - including to another room doing UI work, and to the owner."
  - "The two halves already fixed by the parent task bound the damage but do not remove it: `e2e` now
    passes `$COMPOSE_FILES`, so the tree at least has its dependencies; and `sk-worktree gc`'s
    `unpin_orphans` recreates a container whose tree has been *deleted*. Between those two - tree alive,
    run over - nothing acts."
acceptance: "After an `sk-run <project> e2e --in=<key>` run finishes, is interrupted, or is killed, the
  project's persistent `app` and `web` containers are back on the canonical checkout. Proven by:
  inspecting `/app` of both containers after a completed run and after a `kill -9` of the sk-run process
  mid-run, and by `curl -H 'Host: <project>.now'` returning the canonical branch's page in both cases."
generated_by: measurement
proposed_on: 2026-09-21
---

# The e2e slot borrows the live site and does not give it back

`e2e` is the one verb that cannot use a one-off container: playwright talks to the app *through* nginx,
so the app has to be a real running service with php-fpm serving. That is a reasonable design. What is
not reasonable is that the borrowing is permanent and silent — the containers keep the room's tree until
something else happens to recreate them, and the only thing that ever does is a person, or (since
2026-09-21) the gc noticing that the tree has been deleted.

Three shapes of fix, none obviously right, which is why this is filed rather than done:

1. **Restore on exit.** A `trap` in `sk-run` that recreates `app`/`web` with `$SRC` unset. Cheapest, and
   it covers the ordinary path and most signals — but not `kill -9`, not an OOM kill, and not a reboot,
   and `run()`'s `exit 0` shape means the trap has to be installed carefully to fire at all.
2. **A separate e2e project.** `docker compose -p <project>-e2e-<key>` with its own app and web, so the
   room's branch never touches the containers the site is served from. Correct by construction, and the
   reason it was not done here: a second nginx and a second php-fpm per concurrent e2e run on a host with
   7 GB free and a `heavy_guard` that already exists because one frontend build took the machine down.
3. **A lease, checked by something that outlives the run.** Write `<project> -> <tree>` when e2e pins the
   stack, and have `sk-worktree gc` (hourly, already running, already the place `unpin_orphans` lives)
   restore any pin older than one run's `MAX_SECONDS`. Cheapest correct-under-kill-9 option; the cost is
   that the site can serve a room's branch for up to an hour.

Worth deciding together with whether `e2e` should refuse to run at all while another lane holds the same
project's stack, which is a race this same mechanism makes possible and which nothing currently detects.

## Done, 2026-09-21 — options 1 and 3 together

The owner chose the trap **and** the lease, and not option 2: a second nginx and a second php-fpm per
concurrent run is not affordable on a host that already needed a `heavy_guard` because one frontend build
took it down. Neither of the two chosen halves covers all three ways a run can end, which is why both are
installed — the trap is fast and covers the ordinary exit and ordinary signals; the lease is what a
`kill -9`, an OOM kill and a reboot leave behind.

Installed by `rig/.e2e-gives-the-persistent-stack-back.py` into `sk-run` and `sk-worktree` (99 and 153
added lines; the repo mirrors and `/usr/local/bin` are byte-identical, `md5sum` checked before and after).

### What changed

`sk-run`

- `e2e_lease_take()` runs **before** the `up -d` that moves the containers, so there is no window in
  which the stack is pinned and nothing is recorded to put it back. It writes
  `/var/lib/sk-e2e/leases/<project>`: `project`, `compose` (the base file), `tree`, `key`, `pid`, `boot`
  (the kernel's boot id), `started`, `deadline` (`MAX_SECONDS + 300`).
- Then `trap e2e_lease_release EXIT` plus `trap 'exit 143' HUP INT TERM`. `run()` ends in `exit 0`, and
  an EXIT trap does fire on an explicit `exit` — verified in a throwaway project rather than assumed.
- `e2e_lease_release()` calls `sk-worktree unpin <project>`, so "put the stack back" exists once, in the
  script that already owned the other half of it. It runs once even though EXIT fires after a signal
  trap, and it prints only when the news is bad: the exit marker has already gone out by then, and the
  MCP wrapper discards everything after it.

`sk-worktree`

- `lease_live()` — one definition of "a run still holds this stack", asked by the refusal and by the
  sweep, so the two cannot drift apart. A pid, **the same boot id**, an `sk-run` command line, and the
  deadline not yet passed. The boot id is not decoration: after a reboot the pid numbers start again
  from the bottom and the recorded one belongs to something unrelated.
- `restore_stack()` — `docker compose -p <proj> -f <base> up -d app web` with `SRC` unset (the base file
  names `${SRC:-<canonical>}`, so dropping `SRC` is the whole of it); only services the stack actually
  declares; a `--force-recreate` retry only if the first pass left the mount on a tree; and it reports
  what the mount *is* afterwards, never what was attempted.
- `unpin_orphans()` gained the lease sweep. It used to see only a pin whose tree had been **deleted**;
  the lease is what makes the window between "the run ended" and "the gc removed the tree" — the window
  in which the site is actually serving a room's branch — visible at all.
- Two verbs: `sk-worktree unpin [project]` and `sk-worktree lease <project>`.

### The concurrent-lane race: `e2e` refuses, and why

A second `e2e` on a project whose stack is already held is **denied**. Two lanes sharing one persistent
stack is not slow, it is wrong: lane B's `up -d` recreates the very container lane A's `exec` is running
inside, so A's remaining tests run against B's tree, and whichever ends first restores the stack to
canonical under the other. Two suites reporting on code neither of them tested is worse than a run that
will not start. The message names the tree that holds the stack and points at the verbs with their own
one-off containers.

The refusal is decided by the **lease**, not by holding a lock for the length of the run. Holding it was
the first shape and was wrong: `docker compose exec` inherits the file descriptor, so after a `kill -9`
of `sk-run` the lock would go on refusing every later run for up to `MAX_SECONDS` — long after the gc had
already put the stack back. `flock` on `/var/lock/sk-e2e-<project>.lock` is now taken only around the
read-then-write of the lease and closed before the containers move. A lease whose holder is gone is taken
over, with a line in the journal saying so.

### Proved by experiment, in a throwaway project (`zz-leasetest`) — not on kontrl or vicus

The throwaway had `db`, `app`, `web` and the same `${SRC:-<canonical>}:/app` shape the real stacks use,
with an `npx` inside the container that sleeps for a controllable time, so a run could be watched or
killed at will.

```
clean exit      t=0   /app <- /opt/stacks/zz-leasetest/canon
                t=12  /app <- .../.worktrees/zzlease01/zz-leasetest   lease=yes
                t=44  /app <- /opt/stacks/zz-leasetest/canon          lease=removed
                first lane output: fake npx in the TASK TREE ... ---EXIT:0---

second lane     exit=2, DENIED: another e2e run holds zz-leasetest's app and web containers
                (on /opt/.../.worktrees/zzlease01/zz-leasetest). ...

kill -9         pinned at t=12; kill -9 <sk-run pid>; no trap can have run
                /app <- .../.worktrees/zzlease01/zz-leasetest   lease present, pid=1254948
                sk-worktree lease zz-leasetest -> exit=1
                sk-worktree gc ->
                  zz-leasetest: app was on .../.worktrees/zzlease01/zz-leasetest,
                    now on /opt/stacks/zz-leasetest/canon
                  an e2e run ended without giving the stack back: ... and is on the
                    canonical checkout again
                /app <- /opt/stacks/zz-leasetest/canon   lease=removed
                and the next e2e run started normally: ---EXIT:0---

reboot          the lease lives on /dev/sda1 / ext4, not tmpfs
 (simulated)    a lease rewritten as a previous boot would leave it (boot=0000...,
                pid=1, which is alive and is not sk-run) -> sk-worktree lease exit=1,
                and the sweep gave the stack back
                a lease from THIS boot with a live sk-run -> lease exit=0, the sweep
                left both the pin and the lease alone
```

The real reboot was **not** exercised: the host was carrying a live room (`ec726fc7`, vicus) throughout.
What was exercised instead is every part of the reboot path that can be tested without one — the storage
the record sits on, and the boot-id rule that makes a recycled pid read as dead.

A defect found and fixed in the first version of this work, worth keeping: `exec 8>"$lock" 2>/dev/null`
makes **both** redirections permanent, so every later line's stderr went to `/dev/null` — including
`deny()`'s. The refused lane exited 2 with no message at all, which is exactly the failure a refusal must
not have. `{ exec 8>"$lock" && ok=yes; } 2>/dev/null` is a brace group, not a subshell: the descriptor
still belongs to the shell and only the group's stderr is quiet.

### Afterwards

All fifteen kontrl/vicus containers on their canonical checkout; `kontrl-ssr-1` 0 restarts;
`curl -H 'Host: kontrl.now'` 200 / 57,848 bytes and `Host: vicus.now` 200 / 4,184 bytes (its landing
page, which has no SSR service); the live room's tree
`.worktrees/ec726fc7-2708-4cdf-bc44-c3307dc2d34e/vicus` present and untouched; the throwaway stack, its
tree and its lease removed.

### Not covered

- A reboot, actually performed. See above.
- The gc is hourly, so after a `kill -9` the site can serve a room's branch for up to an hour. That is
  the accepted cost of option 3, named in the write-up above; the trap is what keeps the ordinary case
  down to seconds.
- `heavy_guard`'s fd 9 is still held for the length of the run and is still inherited by children. It is
  a shared lock and it is meant to be held while the heavy work runs, so it is not the same defect — but
  it is the same shape, and worth a look if a queued run is ever seen waiting on a dead one.
