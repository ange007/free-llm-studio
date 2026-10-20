---
id: overseer-opus-2026-09-13-every-non-gemini-deployment-prices-at-zero-so-the-paid-ceiling-cannot-bind
project: free-llm
source: overseer-opus-pass
severity: major
evidence:
  - "LiteLLM says it itself, at every boot. `journalctl -u litellm --since '2026-09-13 06:10'`: `register_model: model=<name> not in built-in cost map and no prefix/region variant matched; cache cost fields will default to 0`. **78 such warnings on the current boot**, 25 of them for named deployments (the rest are `model_id` hashes)."
  - "The miss list contains every provider the rig routes to **except** Gemini: `openai/deepseek-v4.1-flash`, `openai/glm-5.3`, `openai/glm-5.2`, `openai/glm-5.3-flash`, `openai/kimi-k2.7-code`, `openai/minimax-m3`, `openai/qwen3.7-max`, `openai/qwen3.8-max`, `nvidia_nim/nvidia/nemotron-3-super-120b-a12b`, `nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b`, `nvidia_nim/z-ai/glm-5.3-flash`, `nvidia_nim/meta/muse-glimmer-30b`, `openrouter/inclusionai/ling-3.0-flash-fin:free`, `openrouter/inclusionai/ling-3.0-flash-vl:free`, ... `grep -c gemini` over the same list: **0**."
  - "The spend log agrees exactly. `select custom_llm_provider, count(*), sum(spend), count(*) filter (where spend>0) from \"LiteLLM_SpendLogs\" group by 1` (all time): `nvidia_nim 20408 rows / $0.000000 / **0** rows with cost`; `openai 8664 / $0.000000 / **0**`; `ollama_chat 1397 / 0 / 0`; `ollama 1179 / 0 / 0`; `groq 3664 / $0.000025 / 1`. Against `gemini 6359 / $0.954645 / 938` and `openrouter 18149 / $8.892263 / 1114` and `mistral 4458 / $1.337371 / 98`."
  - "Per deployment, the paid opencode models specifically: `select model, count(*), sum(spend) from \"LiteLLM_SpendLogs\" where model like 'openai/%' group by 1` - `openai/gpt-oss-120b 1345 rows $0.000000`, `openai/kimi-k2.7-code 682 $0.000000`, `openai/glm-5.3-flash 336 $0.000000`, `openai/deepseek-v4.1-flash 111 $0.000000`, `openai/glm-5.3 39 $0.000000`, `openai/qwen3.8-max 24 $0.000000`. Only two historical rows anywhere under `openai/` ever carried a cost (`gpt-5.1-codex-mini $0.000046`, `gpt-5.6-luna-pro $0.004200`, both August)."
  - "These are opencode, and opencode is paid: `/etc/litellm/config.yaml` gives 16 deployments `api_base: https://opencode.ai/zen/go/v1`; `/etc/litellm/providers-state.json` marks `opencode` `\"paid_on\": true`; `rig-health` calls `deepseek-v4.1-flash` and `glm-5.3` paid in its `needs attention` block."
  - "The daily paid ceiling is computed from that same zero. `/usr/local/bin/model-watch`, `def budgets()`: caps come from `/model/info` `litellm_params.max_budget`, and `spent` is accumulated from `api(\"/spend/logs\", {...today...})` row `models` values. Live output of `model-watch --always`: `reasoning-paid $0.0000 of $0.02 (0%)`, `reasoning-paid-cheap $0.0000 of $0.02 (0%)`, `reasoning-paid-value $0.0000 of $0.01 (0%)`, `review-paid $0.0000 of $0.15 (0%)`. All four of those aliases resolve to opencode deployments, so the numerator is structurally 0 and the ceiling can never be reached."
  - "Opencode's real consumption is metered, but somewhere else and in different units. `/etc/litellm/opencode-usage.json` (mtime 07:00:43, refreshed by `opencode-usage.timer` every ~31 min): `{\"windows\": {\"rolling\": {\"percent\": 2.0, ...}, \"weekly\": {\"percent\": 38.0, \"resets_at\": \"2026-09-14T00:00:00.018Z\"}, \"monthly\": {\"percent\": 0.0, ...}}}`. It is a **percentage of a quota**, not dollars, and nothing in `rig-overseer`'s digest reads this file."
  - "Consequence, measured today: `select sum(spend), count(*) from \"LiteLLM_SpendLogs\" where \"startTime\" >= date_trunc('day', (now() at time zone 'UTC'))` -> `usd_today 0.000000 | rows_today 129`. A digest reporting `usd 0.000000` for today is arithmetically correct and tells the reader nothing about the 38% of an opencode weekly quota already consumed."
acceptance: "One of: (a) `model-watch --always`'s `paid ceilings today` block shows a non-zero `$` figure for at least one opencode-backed alias after real traffic has gone through it - proving the numerator can move; or (b) the ceiling stops being expressed in dollars for those aliases and is instead checked against `opencode-usage.json`'s `weekly.percent`, with `model-watch` printing that percentage. Verified by one run of `pct exec 104 -- model-watch --always` whose `paid ceilings today` block is quoted, plus the `LiteLLM_SpendLogs` row count for the same aliases on the same day."
generated_by: overseer-opus-pass
proposed_on: 2026-09-13
---

# 25 named deployments are missing from the cost map, so the gateway prices them at zero - and the daily paid ceiling is computed from that zero

LiteLLM announces this on every restart and nobody is reading it:

    register_model: model=openai/deepseek-v4.1-flash not in built-in cost map and no prefix/region
    variant matched; cache cost fields will default to 0.

78 of those on the current boot. The clean way to see what it means is to ask the spend log which
providers have *ever* produced a row with a cost on it:

    provider      rows    sum(spend)   rows with cost > 0
    nvidia_nim   20408     0.000000            0
    openrouter   18149     8.892263         1114
    openai        8664     0.000000            0
    gemini        6359     0.954645          938
    (blank)       4581     0.000000            0
    mistral       4458     1.337371           98
    groq          3664     0.000025            1
    ollama_chat   1397     0.000000            0
    ollama        1179     0.000000            0

`openai/` here is **not** OpenAI. All 16 of those deployments point at
`api_base: https://opencode.ai/zen/go/v1`, and `providers-state.json` marks opencode `paid_on: true`.
8664 requests through a paid provider, and the gateway has recorded exactly zero dollars for all of them.

## Why this is more than a cosmetic accounting gap

`model-watch` prints a block called `paid ceilings today`:

    reasoning-paid         $0.0000 of $0.02  (0%)
    reasoning-paid-cheap   $0.0000 of $0.02  (0%)
    reasoning-paid-value   $0.0000 of $0.01  (0%)
    review-paid            $0.0000 of $0.15  (0%)

Its `budgets()` takes the cap from each deployment's `max_budget` and the numerator from
`/spend/logs`. Every one of those four aliases is an opencode deployment. The numerator is a column that
is always zero for them. **The ceiling is not "not yet reached"; it is unreachable.** A runaway on any
paid opencode lane would read `0%` the whole way.

This is the same failure shape `rig-overseer-29` documented for the nightly bench - a reader scoring a
field the producer never writes - but here the reader is a *spending control*, not a report line.

## The cost is measured, just not where anything looks

`opencode-usage.timer` refreshes `/etc/litellm/opencode-usage.json` every half hour, and it is currently:

    weekly.percent = 38.0   (resets 2026-09-14T00:00Z)
    rolling.percent = 2.0
    monthly.percent = 0.0

That is the real signal, and it is in percent of a quota rather than dollars - which is presumably
*why* the dollar column is empty for this provider, and is a perfectly reasonable thing for opencode to
be. The defect is that two mechanisms (the ceiling, and every digest line that says `usd`) are built on
the dollar column and quietly report `0` rather than "not priced here".

## A note for whoever writes the daily digest's prompt

`rig-overseer`'s 2026-09-10 qualitative pass concluded, verbatim: *"The fleet is quiet on cost (usd
0.000000 across all deployments)"*. Today's figure is the same - `usd_today 0.000000 | rows_today 129` -
and it is equally true and equally uninformative. Any model handed only that number will keep drawing
that conclusion. This is a data-set problem, not a model-quality problem.

---

> A draft, not a task. Written by an Opus overseer pass on 2026-09-13 from live measurement on LXC 104,
> not from a digest. Every SQL result and journal line above is real output. Note that "unpriced" does
> not by itself mean "expensive" - what is claimed is that the rig cannot currently tell.

## Progress 2026-09-14 - promoted, fixed at the source, not yet live-verified

Took acceptance option **(b)**: the ceiling stops being expressed in dollars for opencode-backed aliases
and is checked against `opencode-usage.json`'s `weekly.percent` instead. Not option (a) (wiring
`GO_PRICES` into `input_cost_per_token`): `model-catalog`'s own comment on `GO_PRICES` says outright *"they
are not here for billing — a call costs us nothing"* - opencode-go is a flat $10/month subscription, so
giving LiteLLM's cost map a real per-token number would report notional spend as if it were real
out-of-pocket dollars, which it structurally is not. `GO_PRICES`/`purse_in`/`purse_out` already exist and
are already wired into `model-plan`'s *capacity* planning (`purse_capacity()`); they were never meant to
feed LiteLLM's own billing column, and the evidence in this file doesn't show any other paid provider
losing its cost data (`providers-state.json`: `opencode` is the only entry with `paid_on: true` - the
`nvidia_nim`/`ollama`/`openrouter-free` $0 rows this file also cites are genuinely free, not mispriced).

Fix, in `devtools-stacks/litellm/model-watch`:
- `budgets()` now also reports whether a capped deployment's `api_base` is opencode-go's
  (`https://opencode.ai/zen/go/v1`).
- For those aliases the `paid ceilings today` block prints `opencode_weekly_percent()` (read from
  `/etc/litellm/opencode-usage.json`'s `windows.weekly.percent`, the same file and field
  `model-plan`'s `purse_capacity()` already reads) instead of a dollar figure, and the ≥80% alert fires
  on that percentage.
- Every other (genuinely dollar-priced) paid deployment is unaffected - the dollar path is untouched.

**Still not fully live-verified, but for a different reason than originally recorded above.** Direct ssh
access to the real gateway (root@192.168.1.162, LXC 104) works fine - the earlier note about only reaching
an unrelated `openwebui` home-lab cluster was a false alarm from that session (the hostname really is
`openwebui`, a leftover from the container's template; `grep -c opencode_weekly_percent
/usr/local/bin/model-watch` on that host returns 2, confirming the fix described above is deployed live).

2026-09-14 ~20:27-20:41: three consecutive `model-watch --always` runs were attempted directly on LXC 104.
All three failed the same way, and not because of this fix - `docs/TASKS/proposed/rig-model-2026-09-14-
prisma-engine-death-crash-loops-the-gateway-every-2-3-minutes.md` (filed alongside this update) has the
full evidence: `litellm.service`'s Prisma query-engine child process is dying and failing to reconnect on
a ~2-3 minute cycle, 134 times since midnight, unrelated to anything in this file. The `code` lane's own
probe is slow enough (~114s, a fallback to `nvidia_nim/z-ai/glm-5.3-flash`) that it reliably outlives
the gateway's short up-windows between crashes, so every run so far has died with `Connection refused`
on the `review` lane onward, before ever reaching the `paid ceilings today` block this task needs to see.

What *is* confirmed: the fixed binary is genuinely running on the gateway (not just committed), the tool
executes and produces correctly-shaped output up through the point the crash-loop cuts it off, and same-day
`LiteLLM_SpendLogs` row count is 4606 (`select count(*) from "LiteLLM_SpendLogs" where "startTime" >
(now() at time zone 'UTC') - interval '1 day'`, run live 2026-09-14 ~20:26). What's still missing is the
one thing the acceptance criterion asks for: a `paid ceilings today` block actually printed. Left in
`docs/TASKS/` (not `done/`) until either the crash-loop task is fixed (giving `model-watch --always` a long
enough clean window to finish) or someone gets a lucky long up-window and captures the output.

## Closing status (2026-09-14, later the same day) - acceptance met, closing

The Prisma crash-loop task (`docs/TASKS/done/rig-model-2026-09-14-prisma-engine-death-crash-loops-the-
gateway-every-2-3-minutes.md`) landed its fix and mitigation earlier the same day. This session re-checked
gateway stability before touching `model-watch` at all, then let a full `--always` run finish uninterrupted.

**Stability check, done first:** `systemctl is-active litellm.service` -> `active`, same PID (105878) live
since 23:02:13 local. A `journalctl -u litellm.service` window covering 22:12-23:17 local showed the last
five restarts (22:30, 22:33, 22:36, 22:56, 23:00) were all the already-documented residual shutdown-race
case, each still visible as a `Stopping` -> `Started` cycle - but a subsequent `engine_process_death` at
23:06:25 produced **no restart at all** (no `Stopping` line, same PID continues), matching the fix's proven
behaviour for the dominant spontaneous-death case. `systemctl show litellm.service --property=TimeoutStopUSec`
confirmed the mitigation drop-in is live (`TimeoutStopUSec=15s`, not the original 90s). From 23:06:25 to the
run below, the gateway took no further restarts - a clean window long enough for `model-watch --always` to
finish end to end for the first time in this task's history.

**Access note:** the ssh key this session started with was not authorized on the gateway (the previous
session's throwaway key had been removed, as recorded). Re-authorized via
`mcp__Proxmox__update_container_ssh_keys` (`append` mode, so the two pre-existing keys - `rig-check@bridge`,
`ange007-wsl@desktop` - were untouched), removed again after this task's work was done, confirmed removed
(a fresh connection attempt afterward got `Permission denied`).

**The run, launched detached (`nohup`) and polled rather than time-boxed, completed in a bit over a minute
with exit code 0.** Full output:

    == the lanes
      plan       plan                                         1.2s <- a fallback answered
      code       nvidia_nim/z-ai/glm-5.3-flash               15.2s <- a fallback answered
      review     nvidia_nim/z-ai/glm-5.3-flash               17.4s <- a fallback answered
      reasoning  reasoning                                    5.2s <- a fallback answered
      fast       fast                                         0.8s <- a fallback answered
      bulk       bulk                                         1.0s <- a fallback answered
      critic     critic                                       0.5s <- a fallback answered

    == paid ceilings today
      reasoning-paid         100% of opencode's weekly quota (subscription, not $)
      reasoning-paid-cheap   100% of opencode's weekly quota (subscription, not $)
      reasoning-paid-value   100% of opencode's weekly quota (subscription, not $)
      review-paid            100% of opencode's weekly quota (subscription, not $)
      (7 verdicts written into /etc/litellm/probe.json)
      report: /var/lib/model-watch/report.json (7 problem(s), 0 rate-limited, 0 slow, 4 spend note(s))

All four opencode-paid aliases report a percentage of opencode's own weekly quota, not a stuck `$0.0000`.
Cross-checked against the source file directly: `/etc/litellm/opencode-usage.json` -> `windows.weekly.percent
= 100.0` (also `rolling.percent = 39.0`, `monthly.percent = 81.0`) - the printed figure is exactly that field,
not a hardcoded or stale value. (The weekly quota being genuinely at 100% is itself worth someone's attention,
but it is a fleet-usage fact, not a defect in what this task was verifying.)

**Same-day `LiteLLM_SpendLogs` row count** (same query as the earlier progress note, run live ~23:20 local /
20:20 UTC): `select count(*) from "LiteLLM_SpendLogs" where "startTime" > (now() at time zone 'UTC') -
interval '1 day'` -> **3550**.

Acceptance option (b) is satisfied: one full, clean `model-watch --always` run's `paid ceilings today` block
quoted above, reporting a percentage for all four opencode-backed aliases instead of `$0.0000`. Moved to
`docs/TASKS/done/`.
