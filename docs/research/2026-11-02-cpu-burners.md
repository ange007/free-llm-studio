# CPU burners on serv1 - agent-server, review-server, pvestatd (measured 2026-11-02 14:05-14:45 EET)

Read-only measurement: `top -H`, `/proc/<pid>/stat` deltas, `strace -c/-f` (host side, a few seconds each), docker logs, timing GETs.
Nothing was changed, restarted or installed; temp files removed. Several numbers below are per-request costs measured by
calling the API myself - they are labelled as such.

## Ranking by CPU cost

| # | Cause | Where | CPU it costs now | Fix | Expected saving |
|---|-------|-------|------------------|-----|-----------------|
| 1 | `bash_events/` holds 523 557 files (2.6 GB, the directory inode alone is 245 MB), and every `execute_bash_command` scans it | agent-server (CT 109 `/root/.openhands-canvas/agent-canvas/bash_events`) | ~one full core, constant (97-99 % of a core in every sample) | prune it, keep it pruned | agent-server from ~95 % to a small fraction of a core (estimate 15-25 %) |
| 2 | The rig issues ~1.3 `execute_bash_command` per second, around the clock - the source of #1's load | `rigcore/records.py:1086 open_plan_items` (2 shell calls per plan per room per goal-watch tick; goal-watch runs every 5 s) | indirect: each call = one 0.9 s scan of bash_events, plus the `find`/`grep`/`git` children | cache the plan count | removes ~90 % of the bash calls |
| 3 | `GET /api/tasks` is uncached and costs 3.4-3.7 s CPU per call | review-server `tasks()` (`rigcore/panel/taskrows.py:212`, route at `host-scripts/review-server:2430`) | ~4-8 % of a core on average, in bursts of a full core for 4-6 s | cache it | -80 % of review-server's own CPU |
| 4 | 232 conversations kept resident and leased; polling defeats idle eviction | agent-server (`conversation_service`, `event_service`) | est. 10-20 % of the agent core (lease renewal thread was among the 5 hottest threads) | 2 env settings + less polling | est. 10-20 % of a core |
| 5 | Polling of all ~270 conversations (events/count, GET, search limit=100 = 1.7 MB) | review-server `dash_rooms` + studio-bridge | ~12 req/s into agent-server; cheap one by one (3-80 ms) but they keep #4 alive | skip finished rooms | est. 5-10 % of a core |
| 6 | pvestatd | serv1 | **5-6 % of one core** (not 18 %; see below) = ~0.5 % of the host | none worth doing | - |

## 1. agent-server: bash_events directory (the main cause)

Measured:
- `openhands-agent-server` (docker `agent-canvas`, host pid 13367) holds 94-99 % of one core in every sample. `docker stats`: 101 %. It is
  GIL-bound: `strace -c -f` over 10 s = 179 000 futex calls (84 % of syscall time), 26 threads each at 10-30 %.
- `strace -c` over 10 s: 17 256 `getdents64`, 22 000 `openat`, 411 `execve`. 17 000 getdents per 10 s is ~10 directory scans of a
  ~1700-getdents directory, i.e. about one scan per second.
- `ls -f` on `/home/openhands/.openhands/agent-canvas/bash_events` (= `/root/.openhands-canvas/agent-canvas/bash_events` on CT 109):
  **523 499 files**, 2.6 GB, oldest 2026-10-19 02:27, newest now. Half are `BashCommand`, half `BashOutput`. About 9 500 new files per hour
  today (~4 700 commands per hour = 1.3 per second), 212 k on 2026-10-31.
- `bash_service.py` (`openhands/agent_server`) answers a command with `os.scandir(bash_events_dir)` over the whole directory
  (`_get_bash_event_sync`, `_search_bash_events_sync`, `_get_event_files_by_pattern` uses `glob.glob`). Nothing ever deletes the files
  except `clear_all_events`. Timed: one `os.scandir` pass over the directory = **0.94 s wall**.
- Effect, measured by calling the API: `POST /api/bash/execute_bash_command {"command":"true"}` takes **3.0-5.1 s** wall (20 calls
  averaged 3012 ms). Every room tool call that goes through the bash tool pays this. It grows linearly by ~1 s per 0.5 M files; at this
  rate it is +0.2 s per day.
- Cheap calls are not slowed (events/count 11 ms, GET conversation 19 ms, search limit=50 44 ms, 404s 3 ms), so the saturation is the
  bash path (threads in `asyncio.to_thread` scans), not the event loop. Hot threads sampled with `strace -p <tid>`: two of the four hottest
  were reading `bash_events/...BashOutput...`, one was doing lease renewals.

Caveat: I cannot split the 99 % exactly (no py-spy allowed). The scan rate (~1/s x ~1 s) alone accounts for a full core, so I rank it
first with high confidence; items 4 and 5 are estimates from request rates and syscall counts, not CPU readings.

Smallest fix:
1. Now, once: delete the old files, keep the last hour (everything is finished; the server keeps no in-memory pointer to them):
   inside CT 109 `find /root/.openhands-canvas/agent-canvas/bash_events -type f -mmin +60 -delete` under `nice -n 19 ionice -c3` (500 k unlinks,
   expect minutes; the directory inode stays 245 MB until recreated - a directory that big stays slow to scan even when empty; to
   really shrink it, move the directory away and recreate it while the agent-server is between runs, or at the next planned restart).
2. Keep it small: a timer unit through the rig scripts (not by hand) that runs the same `find -mmin +60 -delete` every 10-15 min.
   `devtools-stacks/sync/units.json` already lists `bash_events/` as a sync-excluded path, so it is known as scratch.
3. Cut the source (item 2 below).
Saving: the scan cost goes from ~0.9 s per command to a few ms (a directory of ~10 k files scans in ~20 ms). Predicted agent-server CPU 15-25 % of a core, and
bash tool calls drop from ~3 s to well under a second. A CT 109 weekly average of 45 % of 4 cores would fall by roughly 0.7-0.8 core.

## 2. who makes 1.3 bash calls per second

- docker logs, 5 min: 363-385 `POST /api/bash/execute_bash_command`, all from 172.20.0.4 (studio-bridge). `strace -e execve` of the
  agent-server shows the commands: `find /workspace/components/pie-js -name PLAN-...md -not -path '*/vendor/*' ...`, then
  `grep '^- \[ \]' <plan>`, `git rev-parse --git-common-dir`, `git symbolic-ref`, `git rev-list --count <base>..<task branch>`, `git status --porcelain`.
- That is `rigcore/records.py:open_plan_items()`: for each project and each plan named in a goal, **two** `execute_bash_command` calls (a
  `find` over the whole project tree, then the `grep`), run by goal-watch. `goal-watch.timer` is `OnUnitInactiveSec=5s`, so a pass starts
  five seconds after the previous one ends, forever; each pass runs the check per open room. The `find` on pie-js alone was 23 000
  syscalls in 8 s.
- The plan count only changes when somebody commits to the plan file.

Smallest fix: memoise `open_plan_items` per (project, plan name, branch head) in goal-watch's goal record (the rows are already "idempotent per
branch head" by design - see `goal-watch-run` header), or per room for 60-120 s; cache the resolved plan path (the `find`) for hours,
since closed plans only move once. Saving: the calls fall from ~1.3/s to a few per minute, which also removes the
`find`/`git` children on the NFS-backed workspace (these are children of the agent-server: ~5 execve/s).

## 3. review-server: uncached `/api/tasks`

Measured (my own calls, CPU = delta of the review-server's utime+stime):

| endpoint | CPU per call | notes |
|----------|-------------|-------|
| `/api/tasks` | **3 440 / 3 710 ms** (wall 4.5-6.7 s, 713 KB) | the second call is as slow as the first: no cache |
| `/api/now` | 790 ms cold, 20 ms warm | cached |
| `/api/dash/rooms` | 230 / 180 ms (3.3 s wall cold) | `cached("dash_rooms", 30, ...)` |
| `/api/dash/tasks`, `/api/inbox` | 120-270 ms | |
| `/api/dash/lane`, `/api/dash/owner-starts` | 1-10 ms | |

- Inbound rate is low: in 110 s and a 90 s window only ~17 and ~9 requests. Who: `owner-start (telegram)` every ~17-20 s (2 ms),
  `rig-state-shadow` `/api/inbox` + `/api/dash/tasks` every ~55 s, `rig-autodispatch` every 3 min (owner-starts, lane, rooms, **tasks**, dash/tasks,
  3 `/api/tasks` calls within 16 s in one sample), `python-requests` (rigcore sweeps `review/sweeps.py:61`, `dispatcher/panelio.py:24`,
  `decide.py:542`), `room-superseded-close` (hourly), `rig-overseer`. About 4 `/api/tasks` calls per 3-4 minutes were seen: 4 x 3.5 s = ~14 s CPU
  per ~200 s = ~7 %.
- Per-process CPU: 1:42 min over 573 s = 18 % average (the 48 % at 13:47 was a burst moment; cold caches after each of the
  several restarts seen today, pid 1254028 -> 1539479 -> new, make the first minutes worse). 1-s sampling over 150 s showed ~1 core in
  bursts of 4-6 s (+80..95 ticks/s) separated by idle: total 13 %.
- Inside one `/api/tasks` call (strace of the handler thread): 22 000 syscalls in a few seconds, ~1 100 reads of `run-snapshots/<id>.goal.json`
  (every record re-reads goals), 270 reads of the same `brief-sigs.json`, 270 of `room-burn.jsonl`/`task-holds.json`, 280 `decision.result`, 264 `packed-refs`.
  Invariant files are re-read once per record: O(records x files). `tasks()` is also called by `taskdetail.py:137` and `dash_tables.py:254`
  (`current_attempts`), each time uncached.

Smallest fix: `return self._json(_legacy_panel.cached_warm("tasks", 20, tasks))` at `review-server:2430` (the stale answer is served at once and refreshed behind it,
`cached_warm` already exists at line 169), and make `current_attempts()`/`taskdetail` read the same cached value. Second step: read
`brief-sigs.json`, `task-holds.json`, `room-burn.jsonl` once per `tasks()` call instead of once per record. Saving: `/api/tasks`
CPU from ~4 per 3 min to ~1 per 20 s at worst (equal to or lower than now, and no more triple calls) = review-server ~18 % -> ~5 %; the
callers also stop waiting 5 s per call.

## 4. agent-server: 232 resident conversations, all leased

- `strace`: 232 of 269 conversation directories get an `owner_lease` renewal (mkdir, stat, `.owner_lease.lock` open O_TRUNC, flock, read
  `owner_lease.json`, write `owner_lease.tmp`, rename) every 15 s (`LEASE_RENEW_INTERVAL_SECONDS = 15`, hard-coded) - 464 renewals in 32 s. One
  thread sampled doing nothing else: 33 renewals in 5 s. Each is a `to_thread` hop that fights for the GIL.
- Idle eviction (default 20 min, `conversation_idle_ttl_seconds`) never ran: `docker logs agent-canvas | grep -c "Evicted idle"` = 0 in 3 h.
  Reason in the code: every access (`get_event_service` -> `event_service.touch()`) counts as activity, and the panel/bridge touch every one of the
  ~270 conversations once or more per ~75 s (bridge: 280 distinct ids, 4 hits each in 5 min, ~2.7 GET/s; 463 of them were 404s for deleted rooms in 10 min).
- `lease_ttl_seconds=0` is documented as "disables leasing entirely, appropriate for single-instance deployments" (`event_service.py:1025`: no lease is created
  when it is 0). This is a single instance.

Smallest fix (agent-canvas stack, `devtools-stacks/agent-canvas/compose.yaml`, `environment:` next to `OH_MAX_CONCURRENT_RUNS=2`; the config is read with the
`OH_` prefix): `OH_LEASE_TTL_SECONDS=0`. It takes effect at the next planned container restart (do not restart for it alone: 8 rooms live). Saving: the whole
lease thread load (est. 10-20 % of a core) and 232 x 4 file operations per 15 s on the disk. Note: with no lease a crash does not leave a stale lock to wait out.
Optional: `OH_CONVERSATION_IDLE_TTL_SECONDS` is already 20 min; it only helps once the polling in item 5 stops touching finished rooms.

## 5. polling that keeps everything alive

docker log, 5 min: 1 648 `events/count`, 836 `GET /conversations/<id>`, 526 `events/search`, 345 `conversations/search`, 363 bash = ~12 requests/s.
- `events/count` (5.5/s, all from 172.20.0.1 = host = review-server): `dash_rooms()` (`rigcore/panel/dash_rooms.py:103`) asks it for **every** conversation on
  each refresh; refresh is cached 30 s, but any caller (`/api/tasks` inside `tasks()`, `/api/dash/rooms`) re-triggers it.
  `conversations/search?limit=100` returns 1.7 MB (85 ms) and reads `base_state.json` for each of the 100 items (388 reads in 12 s).
- Fix: in `dash_rooms.one()` skip `events/count` (and `room_last_step`) for a conversation whose `execution_status` is finished/paused and whose
  `updated_at` did not change since the last answer - keep `{cid: (updated_at, steps)}` in the cache and ask only for running rooms. In the bridge
  stop polling ids the canvas answered 404 for (drop them from `state.json`). Saving: ~1 600 + ~400 requests per 5 min fewer and the finished
  rooms can be evicted (item 4). Estimate 5-10 % of a core; on its own this is small, it matters because it frees the idle eviction.
- Also: `studio-bridge` is at 26 % CPU (`docker stats`), `rig-state` 8 % (rebuilds every 20 s), `litellm` 12 %.

## 6. pvestatd

- 5.3 % lifetime average (11:35 CPU-minutes over 3.6 h); 6 % over 60 s and 5 % over 90 s measured. The 18 % reading was a transient (`top` 3 s).
  The pid is single-threaded.
- `strace -c` 30 s: 78 clone, 66 execve, 5 780 read, 3 155 lseek. Each ~5 s cycle: `lxc-info -n <ct> -p` for each of the 5 CTs
  (101, 104, 106, 109, 110; 8 runs in 40 s each) and `vgs`+`lvs` for the thin pool (4 runs). That is stock Proxmox behaviour (the update interval is hard-coded
  in `pvestatd`, no setting).
- The rig side: `rig-pvestatd-probe` runs every 30 s and costs 60 ms CPU per run (0.2 % of a core); `rig-apphost-guard` 3 s CPU cumulative since boot;
  `rig-mega-mount-guard` 1.9 s. Storage list has only `local`, `local-lvm`, `backup` (is_mountpoint), no NFS/MEGA storage, so no stale-mount scans.
- No change worth making. Saving of anything here is below 0.5 % of the host.

## What heats the server more than these three

`top` on serv1: `kvm -id 105` (VM 105, the app host) 191 % CPU, 6 h 26 min CPU in 3.4 h (~1.9 cores, constant) and `kvm -id 100` (hass) 32 %. Together they exceed the
three processes asked about by ~2x. The load average was 7-8 on 12 threads. I did not measure inside VM 105; worth a separate pass.

## Order to do it

1. Prune `bash_events` (once, niced) and add the pruning timer - biggest, risk-free, immediate.
2. Cache `open_plan_items` (goal-watch) - removes the load that refills it.
3. `cached_warm("tasks", 20, tasks)` in review-server.
4. `OH_LEASE_TTL_SECONDS=0` in the canvas compose, at the next restart; `dash_rooms` skip-finished.
