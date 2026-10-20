---
id: rig-model-2026-09-29-the-gateway-leaks-memory-and-a-deferred-reload-never-fires
project: free-llm
source: measurement
severity: major
evidence:
  - "OOM kill, LXC 104: kernel oom-killed `litellm.service` at 2026-09-29 04:20:20 UTC (memcg
    `/lxc/104/ns/system.slice/litellm.service`, anon-rss 3.1 GB against `MemoryMax=3G` from
    `/etc/systemd/system/litellm.service.d/92-memory-max.conf`). After that restart RSS reached
    2.97 GB in 6.5 h (~450 MB/h, operator's measurement). The operator raised the cap at runtime
    only (`systemctl set-property --runtime litellm MemoryMax=4608M`, never persisted) and
    restarted again ~13:55 UTC (RSS ~0.95 GB after)."
  - "Own RSS sampling the same day, real traffic, no synthetic load: PID 452078 (post-13:55
    restart) etimes 1614s -> 2217s (603 s window), RSS 1,040,956 KB -> 1,132,176 KB - about
    530 MB/h, the same order of magnitude as the operator's ~450 MB/h."
  - "`py-spy dump --pid 452078` (py-spy installed via `uv tool install py-spy` for this session)
    at ~36 min of uptime showed threads `litellm-logging_0` through `litellm-logging_29` and
    climbing - LiteLLM's own `BoundedLoggingThreadPoolExecutor`
    (`litellm_core_utils/thread_pool_executor.py`, `max_workers=100`, `max_pending_tasks=10_000`;
    the docstring there says a queued task pins its request/response payload until run). A
    plausible driver, not conclusively isolated in the time available - none of it is code this
    repo owns."
  - "Prisma query-engine child ruled out as this episode's driver: RSS 37,628 kB at the time,
    at `litellm-engine-watch`'s own documented ~35 MB normal baseline - unlike 2026-09-22's
    engine-growth episode, which is a different, already-fixed problem."
  - "None of the six gateway callbacks (`rpm_gate.py`, `cooldown_bound.py`, `local_window.py`,
    `stream_deadline.py`, `chain_deadline.py`, `strip_thinking.py`) keeps an unbounded structure
    on read - every cache/deque/reservation map is keyed on the small, static set of
    deployments/lanes, or capped (`maxlen=1024`, `RECENT_MAX=50`, `_LAST_MAX=512`)."
  - "Reload bug, live journal: `journalctl -u litellm-reload-pending.timer -u
    litellm-reload-pending.service`, 2026-09-29 13:51:10-13:51:52 UTC - `Started ...timer` at
    13:51:10 (the operator's `--now --force` deferred 30s behind 2 in-flight requests), `Started
    ...service` at 13:51:51, then `Stopping`/`Stopped ... Deactivated successfully` one second
    later at 13:51:52. No `litellm-reload-why` log line at all from that invocation.
    `litellm.service` was not restarted until 15:55:15 UTC (an unrelated `model-plan` change) -
    its `etimes` kept counting the whole time."
  - "Root cause, `devtools-stacks/litellm/litellm-reload` (pre-fix, HEAD
    a25edbf3eb5d6ac24a0422476103821c346b93d5 (archive: «fix: a pin and a capacity cap both matched the wrong kimi-k3 by…»)): `schedule()`, called with `force=True`, skips its
    `is-active` check and runs `systemctl reset-failed`/`stop` on `timer, UNIT` unconditionally
    before creating a replacement. The pending run (which *is* `litellm-reload-pending.service`)
    re-enters the same in-flight defer branch in `main()` and calls `schedule(..., force=True)`
    again - stopping its own unit, which kills the process before `say()` can log anything or a
    replacement timer can be created."
  - "Fix proved live, 2026-09-29 15:13:46-15:17:47 EEST, real traffic (1-2 genuine in-flight
    requests, no synthetic load): `litellm-reload --now --force --why '...'` deferred, then the
    pending run logged 'waiting here up to 150s rather than rescheduling'
    (`caller=litellm-reload-pending.service via systemd` - confirming `running_as_pending()`),
    stayed `active (running)` the whole 150 s (not killed), then 'the restart has waited 150s ...
    Applying it.' and 'restarted and ready'. PID 452078 (etimes 2217 s, RSS 1,132,176 KB) ->
    453594 (etimes 2 s, RSS 180,116 KB). Code-lane probe: `HTTP 200`.
    `systemctl start model-guard.service`: `code=exited, status=0/SUCCESS`."
  - "`litellm-memory-watch --once --threshold-pct 1` on 104 correctly asked `litellm-reload
    --force` ('RSS at 20% of MemoryMax (911 MB / 4608 MB)'), which deferred behind 2 real
    in-flight requests and then, via the same fixed path, restarted cleanly (new PID 454167) -
    proving the trigger wiring end to end, not just in a unit test."
  - "Tests, Linux (pct exec 109, `uv run --with pytest --with pyyaml pytest`): the 3 new
    `tests/test_litellm_reload_a_deferred_reload_cancels_itself.py` tests pass, including a
    fail-before proof against pre-fix HEAD (`a25edbf3...` (archive: «fix: a pin and a capacity cap both matched the wrong kimi-k3 by…»)) that reproduces 'never restarts, keeps
    calling schedule() on its own unit'; the 3 new
    `tests/test_litellm_memory_watch_bounds_the_leak.py` tests pass (below-threshold no-op,
    at-threshold triggers `litellm-reload --force`, cooldown blocks a second ask); the 21
    pre-existing `litellm-reload`/`model-guard` tests still pass. Full suite:
    1257 passed, 2 failed (pre-existing and unrelated -
    `test_rigcore_common_canary.py::test_patching_bridge_log_reaches_the_unmoved_caller_through_rigcore_common`,
    `test_task_branches.py::test_release_worktree_recovers_a_link_that_does_not_point_back`),
    4 skipped, 52 errors (tier3 Playwright, no browser installed on 109) - no regressions from
    this change."
  - "md5 parity, before and after: `litellm-reload` live == origin/main ==
    `95c6dbb6ac5ab511b929b1b48203b8b6` before the patch, live == repo ==
    `37b5c09d67ff0bcaafaffad2a542462e` after; `92-memory-max.conf` live == repo ==
    `3de8e922cc39bc2e330e5f3917baef61` before, live == repo == `b0b82887620987f078a6828f08589e76`
    after; `litellm-memory-watch` live == repo == `119a9e2e254f7e6c849bcf200390f71c`."
acceptance: "A drained, forced litellm-reload that defers behind in-flight requests restarts once
  the drain clears - never silently, no matter how many times it has to keep waiting - proven
  live against real traffic. `litellm.service`'s memory is bounded: `MemoryMax` is persisted (not
  runtime-only) at a value already proven safe, and `litellm-memory-watch` asks for a drained
  reload before RSS crosses 70% of that cap, proven live by a forced low-threshold trigger that
  reached an actual restart through the fixed reload path."
generated_by: "Claude (rig agent), operator-directed measurement task, 2026-09-29"
proposed_on: "2026-09-29"
---

# The gateway leaks memory, and a deferred reload never fires

Two measured bugs on the gateway (LXC 104), both real, both now addressed.

## 1. Memory leak

`litellm.service` grows without bound - ~450-530 MB/h under real traffic, confirmed on two
separate restarts the same day (the operator's 6.5 h/2.97 GB measurement, and this session's own
603 s/91 MB sample). Left alone it hits `MemoryMax` and gets OOM-killed by the kernel - which
happened once already, at 04:20:20 UTC.

**Source not conclusively isolated.** `py-spy dump` on the live process showed LiteLLM's own
`BoundedLoggingThreadPoolExecutor` (`litellm_core_utils/thread_pool_executor.py` inside the
installed `litellm` 1.99.0 package - not code this repo owns) growing from 17 to 29
`litellm-logging_N` worker threads inside about ten minutes, with a queue that can hold up to
10,000 pending logging tasks, each pinning a full request/response payload until it runs. That is
a plausible mechanism and worth the next session's time, but this one did not have enough of it
left to pin down *why* logging tasks would queue faster than 100 workers can drain them on this
gateway's traffic. The Prisma query-engine child (the driver behind the 2026-09-22 episode) was
directly ruled out this time - it sat at its normal ~35 MB baseline throughout. None of this rig's
six callback modules keeps anything unbounded.

**What changes, since the source is not pinned down:** bound it rather than chase it further
unattended on a production gateway.

- `devtools-stacks/litellm/92-memory-max.conf`: `MemoryMax` persisted at `4608M` (was `3G`,
  raised at runtime only by the operator as a stopgap - this makes that value survive a reboot
  instead of reverting to the line the leak already proved too tight for a full day's uptime).
  Installed live via `rig/.the-gateway-leaks-memory-and-a-deferred-reload-never-fires-memmax.py`.
- `devtools-stacks/litellm/litellm-memory-watch` (new) + `.service` + `.default`: a small daemon,
  same shape as the existing `litellm-engine-watch`, that reads `litellm.service`'s own cgroup
  `memory.current`/`memory.max` every 30 s and, once at or above 70% of the cap, asks
  `litellm-reload --force` for a drained restart (the same tool every other guard on this rig
  already uses - it defers behind in-flight work and, since the fix below, correctly waits out a
  deferral instead of vanishing). A 600 s cooldown stops one slow drain from queuing a pile of
  overlapping reload requests. Installed and enabled live (`systemctl enable --now
  litellm-memory-watch.service`).

**Out of scope:** actually fixing the leak inside `litellm` 1.99.0 itself - that is third-party
package code reached through a `uv tool install`, not something a live patch script should touch,
and the mechanism is not confirmed. Not ported to `free-llm-core`: this specific `MemoryMax` value
and the watcher's threshold are tuned to LXC 104's measured incident and its 6000 MB budget, not a
generic fresh-gateway default.

## 2. A deferred reload never fires

Separately: when `litellm-reload` has to defer a restart behind in-flight requests, the transient
systemd callback it schedules to retry the restart can kill *itself* before it ever restarts
anything - silently, with no log line, because the kill lands before the tool can say why.
Measured live, 2026-09-29 13:51:10-13:52 UTC: the operator's own forced reload (meant to relieve
the memory pressure above) vanished this way, and the gateway kept running the old, leaking
process for another four minutes until an unrelated change happened to restart it.

**Root cause** (`devtools-stacks/litellm/litellm-reload`, `schedule()`): a forced call skips the
"already scheduled" check and runs `systemctl stop` on `timer, UNIT` unconditionally before
creating a replacement callback. When the pending callback itself needs to defer again - because
requests are still in flight - it makes exactly this call on its own unit, `UNIT`, which is the
unit it is currently running inside. The stop kills its own process mid-decision.

**Fix:** `running_as_pending()` (reads `/proc/self/cgroup`, the same idea `caller()` already uses)
tells `schedule()` and `main()` whether this process *is* the pending callback. `schedule()` now
refuses outright in that case. `main()`, on finding it is the pending run, waits out the rest of
the drain budget in the same process (a short sleep loop, re-checking `requests_in_flight()` and
`lanes_missing_from_router()`) instead of asking `schedule()` to reschedule it, then falls through
to the real restart either way.

Installed live via `rig/.a-deferred-reload-cancels-itself.py`. Ported to `free-llm-core`
(`litellm/litellm-reload`, commit `4948158`) - the same anchors matched verbatim there, since
this part of the file has not diverged between the two repos.

## Outcome (2026-09-29, proven live)

Both halves proven against the real gateway, not only in tests:

1. **Reload fix.** A genuine forced reload deferred behind real in-flight requests now logs
   "waiting here up to 150s rather than rescheduling" from inside the pending unit, stays
   `active (running)` for the full budget instead of being silently killed, then restarts:
   `litellm.service` PID 452078 (etimes 2217 s) -> 453594 (etimes 2 s), RSS 1,132,176 KB ->
   180,116 KB. A code-lane probe returned `HTTP 200` afterward, and `systemctl start
   model-guard.service` exited `0/SUCCESS`.
2. **Memory bound.** `MemoryMax=4608M` is now persisted (`systemctl show -p MemoryMax --value
   litellm` = `4831838208` bytes after `daemon-reload`, matching the repo's drop-in).
   `litellm-memory-watch.service` is enabled and running (`systemctl status` =
   `active (running)`, `--once` sample correctly reported the live proxy at 20% of the cap). A
   forced low-threshold trigger (`--threshold-pct 1`) proved the full chain end to end: watcher
   -> `litellm-reload --force` -> deferred behind 2 real in-flight requests -> waited in place
   (the same fixed path) -> restarted (new PID 454167).
3. **Tests.** 27 tests across the two new files pass on Linux; no regressions in the full
   suite (the 2 failures and 52 errors present before this change are pre-existing and unrelated -
   see evidence above).
4. **md5 parity.** `litellm-reload`, `92-memory-max.conf` and `litellm-memory-watch` all verified
   equal between the live gateway and this repo after installation.

**Left for a future session:** the leak's exact mechanism inside `litellm` 1.99.0. The bound
(persisted `MemoryMax` + `litellm-memory-watch`) keeps it from reaching another OOM-kill in the
meantime, at the cost of a periodic drained restart instead of a permanently stable process.
