---
id: rig-model-2026-09-23-the-gateway-restarts-for-bytes-the-proxy-never-reads
project: free-llm
source: measurement
severity: major
evidence:
  - "LXC 104 journal, 2026-09-16 00:00 to 2026-09-23 03:15: 354 starts of litellm.service. Per day:
    46, 71, 77, 58, 33, 23, 37. 166 stops ended in `stop-sigterm timed out` / SIGKILL. Stop to readiness
    summed to 9140 s; for 2026-09-20/21/22 that was 534 / 428 / 1821 s."
  - "Attribution: `model-daily-cap` 143, `model-repair` 133 (145 inside repair passes, counted by pass
    window), `model-guard` alias moves 34 (these first looked unattributed), pending callbacks 25,
    `model-guard` re-plans 5, crash/boot/OOM 5 (one OOM-kill at 2026-09-22 23:16 under MemoryMax=3G),
    `model-autoroute` 1."
  - "163 of 185 `model-daily-cap` rebuilds only re-parked a model that was already parked. The spend log
    says `gemini/gemini-3.6-flash` and the deny key is `gemini-3.6-flash`. So `model in blocked_now` was
    never true, and every 30-minute pass rewrote the entry with a fresh `spent N of M`. 118 of those
    passes restarted the proxy."
  - "The reload digest hashed the bytes of config.yaml and providers.yaml. The proxy never reads
    providers.yaml (ExecStart `--config config.yaml`, callbacks strip_thinking and rpm_gate). It does read
    `.env` and the callback modules, and those were not hashed."
  - "`model-guard` moved its `lane` alias 49 times. 28 moves were away from a lane the same pass had not
    measured badly, 7 were between two lanes that were both `ok`, and only 13 left a lane that was slow or
    dead."
acceptance: "Restarts per hour drop, and every hard config change still reaches the running proxy."
generated_by: measurement
proposed_on: 2026-09-23
---

# The gateway restarts for bytes the proxy never reads

## What was installed (rig/.fewer-gateway-restarts.py, 2026-09-23 03:15:48)

| file | change |
|---|---|
| `/usr/local/bin/litellm-reload` | `digest()` returns (hard, soft). Hard is parsed config.yaml (comments and key order ignored), `.env`, and the modules named as `module.attr` plus their local imports. It no longer covers providers.yaml. Soft is the per-deployment rpm/tpm, which `model-plan` re-derives on every write; a soft-only change waits up to 6 h (`RELOAD_SOFT_MAX_SECONDS`) and is otherwise carried by the next restart. `adopt()` migrates the state without a restart when nothing changed. Every decision goes to the journal: `journalctl -t litellm-reload-why`, with `caller=<unit> via <parents>`. |
| `/usr/local/bin/model-daily-cap` | `already_parked()` is used at all four park sites. It compares the name that `add_block` would write. |
| `/usr/local/bin/model-guard` | `point_agent_alias` keeps `lane` while its target is still ok (or no worse than the best lane) and not unfit. `recommended_lane` still follows `best_lane` on every pass. |

Pre-install checks, read-only on the host, against the real config:

- A config re-dumped with sorted keys and a comment gives the same hard digest.
- One rpm +1 changes the soft digest only.
- A fallback reorder, a removed row, or an edited rpm_gate.py each change the hard digest.
- The daily-cap re-park loop was reproduced in memory on the real policy. The old test reported
  "not parked" for `gemini/gemini-3.6-flash`; `already_parked` reported True.
- The first new daily-cap dry-run crashed (`UnboundLocalError`: a local called `parked` in `main`).
  That was caught before install, and the helper was renamed.
- The patch script ran a second time and reported every file already patched. Backups are
  `.bak-fewer-gateway-restarts`. Mode is 755 on all three files.

## Evaluated and not done

- **Hot changes through the API.** In 1.99.0, `/model/new`, `/model/update`, `/model/{id}/update`,
  `/model/delete` and `/config/update` all refuse unless `store_model_in_db` is set (read on the host in
  model_management_endpoints.py). `/router/settings` is GET-only. Switching to the DB would make a second
  source of truth beside the seven config.yaml writers, the trade already declined on 2026-09-22. Not
  switched.
- **Shortening the drain.** Idle keep-alives are not what it waits on, because uvicorn closes a
  connection with no request in progress at once. All 19 drains since TimeoutStopSec=150 were in
  `Waiting for connections to close`: p50 87 s, 6 killed at 150 s. The 150 s value is left alone. The
  outage it causes is filed as
  `rig-host-2026-09-23-every-gateway-restart-is-a-full-outage-for-its-whole-drain`.
- **A wider coalescing window.** MIN_GAP=180 s already coalesces the debounced callers. Most of the
  remaining storms are `model-repair`'s `--now` settles. Filed as
  `rig-model-2026-09-23-a-repair-pass-restarts-the-gateway-once-per-step`, because another agent
  changed model-repair on the host at 03:02 the same night.
- **model-plan's reshuffled chains.** 246 of 259 config changes in the week were hard changes, many of
  them reorders of equivalent fallbacks. Filed as
  `rig-model-2026-09-23-the-planner-reshuffles-equal-fallbacks-on-every-run`. model-plan was being
  edited by another agent.

## Live run, 03:15:48 to 10:09 (6.9 h)

| window | restarts |
|---|---|
| after install, 03:15-09:08 | 3 (0.51/h) |
| same hours 2026-09-22 | 4 |
| same hours 2026-09-21 | 3 |
| same hours 2026-09-20 | 10 |
| week before, average | 2.09/h |

- All three restarts carried real routing changes: `model-repair` pin lifts and re-plans, plus a
  `model-guard` re-plan that coalesced into one of them. After each restart, `--status` showed the
  applied hash equal to the current one. No hard change was left unapplied.
- `model-guard` ran 9 passes and moved the alias 0 times. Full sweeps at 04:58 and 06:54 recommended
  `reasoning` and then `plan` while the alias stayed on `review`, which was answering ok. The old rule
  would have moved it both times.
- `model-daily-cap` ran 12 passes, all "Nobody exhausted", with no rebuild and no restart.
  gemini-3.6-flash was at 11 of 20 at 10:09, so the re-park path never fired live.
- The rpm/tpm hold was never hit: every call in the window also carried a hard change.
- Prisma query-engine RSS stayed at 27-38 MB throughout.

## What this run does not prove

The window was mostly night, and the same hours of the three days before were already quiet (3-10
restarts). A 3 vs 4/3/10 comparison is consistent with the fix but not proof of it.

The two biggest fixes were not exercised by live traffic:

- **The daily-cap re-park:** no model hit its daily allowance in the window. That fix is proved in
  memory against the real policy and the installed code, not by a live exhaustion.
- **The soft hold:** no call in the window changed rpm/tpm alone.

Anyone re-checking this should read `journalctl -t litellm-reload-why` over a full weekday and count
`model-daily-cap.service` restarts. The week before this change averaged 20 a day.

md5 parity, repo == host: litellm-reload `f214e77a5545f5650c55ed989b896d3f`, model-daily-cap
`f69dca359e4a884ea5352150f2b9c476`, model-guard `dc76eb2be0683de7d3d8cb1a846098ca`.
