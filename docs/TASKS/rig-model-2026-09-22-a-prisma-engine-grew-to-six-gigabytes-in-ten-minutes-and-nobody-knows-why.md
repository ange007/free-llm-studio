---
id: rig-model-2026-09-22-a-prisma-engine-grew-to-six-gigabytes-in-ten-minutes-and-nobody-knows-why
project: free-llm-studio
source: incident
severity: major
evidence:
  - "2026-09-22 23:01:09 litellm.service restarted (a coalesced litellm-reload carrying two changes: the
    new `cooldown_bound.handler` callback and a strip_thinking.py patch). By 23:10 its Prisma child
    `query-engine-debian-openssl-3.0.x` held 4.5 GB RSS, by 23:11 6.6 GB; systemd later logged `7.5G
    memory peak`. Every other stop that day logged 760-913 MB. CT 104 (cap 6000 MB) went into reclaim,
    host PSI memory `full avg10=28`, sshd timed out at banner exchange, `pct exec 104` timed out,
    `systemctl restart litellm` inside it timed out, /health/liveliness gave nothing in 10 s."
  - "Recovery: CT 104 cap raised to 8500 MB from the hypervisor (the engine filled that too), then
    kill -9 of the engine and the proxy from the hypervisor; systemd restarted it and liveliness was 200
    within 30 s with the engine at 33 MB."
  - "What was ruled out, measured: `/user/daily/activity` (model-usage-json, per key, 15-day window) runs
    ~300/h steadily all day and never blew a process up before. `/spend/logs` was called twice at 23:03
    from an ssh session off the workstation - not the 09:20 model-watch timer - but defaults to
    `summarize=true` (group_by on a date-filtered where), and the whole day is 3124 rows / ~9 MB of
    metadata, so it cannot explain gigabytes. The new callback, by its author's account, touches no DB
    (it wraps CooldownCache.add_deployment_to_cooldown and writes one JSON file under /run) - but that
    account is not a measurement, and it was loaded for the first time by exactly this process."
  - "Mitigation installed the same night: litellm.service drop-in `92-memory-max.conf`, MemoryMax=3G,
    MemorySwapMax=0 (rig/.a-runaway-engine-wedges-the-whole-gateway-container.py). A repeat now costs an
    OOM-kill of the proxy and a Restart=always, not the container. It does not explain anything."
acceptance: "the query that made the engine grow is named - by catching a repeat with the Prisma
  engine's own query log or pg_stat_statements / pg_stat_activity sampled while it grows - and either
  fixed or bounded at its caller; until then, a journal line from rig-notify when litellm.service is
  OOM-killed, so a repeat is counted rather than silently absorbed by the new bound. CT 104's cap goes
  back to 6000 MB (or is re-sized on a stated number) once the local model has moved out of it."
generated_by: incident
proposed_on: 2026-09-22
priority: P1
estimate_h: 3
triage: "Bound (92-memory-max.conf, 4608M), catcher (litellm-engine-watch, 947c18d3 (archive: «feat: a growing Prisma engine is photographed, and an OOM-kill of the…»)) and OOM-kill notice (rig-unit-failed) installed; CT 104 back at 6000 MB; culprit query still never caught or named, no repeat seen (2026-10-18)"
---

# A Prisma engine grew to six gigabytes in ten minutes, and nobody knows why

The gateway went down at night not because a provider failed but because its own database client ate
its container. The bound now in place turns the next one into a proxy restart instead of an outage -
which is the right shape for a failure, and also exactly the shape that stops anyone noticing it.

Two things to do. First, catch it: sample `pg_stat_activity` (query text, duration) and the engine RSS
together every few seconds while it grows - a repeat is likely, since whatever asked for that result set
presumably asks again. Second, make a repeat loud: the OOM-kill of `litellm.service` should reach
rig-notify, which `OnFailure=` may or may not see depending on whether Restart= swallows it - check,
don't assume.

The 8500 MB cap on CT 104 is temporary and was set under pressure; it should come back down with a
reason once the local model no longer lives in that container
(`rig-host-2026-09-22-the-local-model-shares-a-container-with-the-proxy-every-room-needs`).

## Status 2026-09-23: the catcher is installed and the OOM notice works; no query named yet

**Still open, which is why this stays in proposed.** The first clause of the acceptance needs a repeat
to happen: the query that grew the engine is named only once it has been caught. Everything below is in
place so that the next occurrence is caught, counted and reported.

### OnFailure= and Restart=always: measured, not assumed

Measured on CT 104 (systemd 257.13, 2026-09-23 00:11). The test unit was a transient
`oomtest-eat.service` with these settings:

- `MemoryMax=40M`, `MemorySwapMax=0`
- `Restart=always`, `RestartSec=3`, `StartLimitBurst=3`
- `OnFailure=` pointing at a marker unit

It allocated memory in 8 MB chunks.

- **Every cycle logged the same sequence:** `killed by the OOM killer` -> `Failed with result
  'oom-kill'` -> `Triggering OnFailure= dependencies` -> `Scheduled restart job`.
- **The marker ran 4 times:** once for each of the 3 OOM-kills that were auto-restarted, plus once
  for the final start-limit failure. `ExecStopPost` saw `SERVICE_RESULT=oom-kill` each time.
- **So on this systemd, OnFailure= fires on an OOM-kill even when Restart=always swallows it.** The
  existing `50-notify-on-failure.conf` is therefore the right path.

What that path used to *send* was the problem:

- It sent the last six journal lines of `litellm.service`. Those are usually uvicorn access lines
  carrying `api_key=<hash>`, and nothing in them says "oom-kill".
- A later drop-in cannot reset `OnFailure=` (measured: an empty assignment stays additive). So the fix
  went into the shared template, not into a second notifier.

### What is installed (`rig/.a-prisma-engine-is-photographed-while-it-grows.py`)

**`litellm-engine-watch` (a service on CT 104).**

- Every 5 s it reads RSS from `litellm.service`'s cgroup, using `/proc` only.
- When the engine is at or above 1024 MB, it writes `/var/log/litellm-engine-watch/engine-<ts>-<MB>MB.txt`.
  It writes another every 15 s while the engine stays above (at most 60 per episode, and the 150
  newest files are kept).
- Each snapshot contains:
  - the RSS of every process in the unit, plus `memory.current` / `memory.peak`
  - the engine's RSS trace
  - `pg_stat_activity` for every client backend (state, query, transaction and state ages, wait
    event, query text)
  - the Prisma engine's own `/metrics?format=json`
  - the last 180 s of the proxy's journal, with `api_key=`, Bearer and `sk-` values redacted
- It sends one rig-notify message per episode.

**`rig-unit-failed` (called by `rig-notify@.service` for every gateway unit).**

- It reads the Result from PID 1's journal line "Failed with result 'X'", not from `systemctl show`.
  The reason was measured at 00:21: the notifier for a stop timeout ran 18 s late (CT 104 was being
  backed up), systemd had already restarted the unit, and `Result` read `success`.
- An OOM-kill is headlined `was OOM-KILLED`, with a running count in
  `/var/lib/rig-unit-failed/counts.json`.
- It includes systemd's own `Consumed ..., N memory peak` line, and for litellm the newest engine
  snapshot.
- Uvicorn access lines are dropped and anything key-shaped is redacted.

### Proven

- **The OOM notice reaches the chat.**
  - A throwaway `rig-oom-selftest.service` (40M, Restart=always) was OOM-killed at 00:18:17 and again
    at 00:23:33.
  - Both times the journal line was `rig-oom-selftest.service was OOM-KILLED on openwebui - #N since
    ...; systemd restarts it ...`.
  - `rig-notify` answered `sent as 119390833/841, -1004363991898/12540`, then `/844, /12548`.
  - The live proxy was not touched.
- **The notice stays right when it runs late.**
  - While litellm was running again, `last_failure("litellm.service")` returned `('timeout',
    'Consumed 58.019s CPU time, 930.8M memory peak')` for the 00:21:31 stop.
  - At that moment `systemctl show -p Result` said `success`.
- **The sampler fires.**
  - With `LITELLM_ENGINE_WATCH_MB=20` and notify off for 22 s, the live service wrote 3 snapshots at
    00:17:11, 00:17:27 and 00:17:42 (engine pid 77069, 33-34 MB).
  - Each snapshot contained all five sections and 0 unredacted `api_key=` values.
  - The threshold was put back to 1024 afterwards. The proof files were moved to
    `/tmp/engine-watch-proof/` so that they cannot pose as evidence.
- **CT 104's memory cap is back to 6000 MB:** `pct config 104` shows `memory: 6000`, `swap: 2000`.

### Not proven

- **The query itself.** That needs a repeat.
- **A real OOM-kill of `litellm.service`.** It was deliberately not caused. The path it would take
  (the same template, the same helper, the same `OnFailure=` of `litellm.service`) is the one proven
  above.
- **The one litellm restart during this session was not ours.**
  - At 00:18:51, `litellm-reload --now --why model-plan` (another agent's change) had a stop timeout.
    That produced a real "failed (result: timeout)" message.
  - The installer's own "MainPID unchanged" check caught the restart and failed loudly rather than
    claim otherwise.

## Audit 2026-10-26 (PARTLY)

Met: bound (92-memory-max.conf 4608M), catcher (litellm-engine-watch), OOM-kill notice, CT 104 back at 6000 MB. 2026-10-26: query-engine RSS 166.7 MB, litellm NRestarts 0, no repeat seen in five weeks. Remains: the culprit query was never caught or named. Candidate to close as "not reproduced" if no repeat by 2026-11-15.
