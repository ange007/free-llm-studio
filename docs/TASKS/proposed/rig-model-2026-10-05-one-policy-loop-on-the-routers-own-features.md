---
id: rig-model-2026-10-05-one-policy-loop-on-the-routers-own-features
severity: critical
priority: P0
project: free-llm-studio
source: independent-review
depends_on:
  - rig-model-2026-10-03-five-policy-writers-share-no-lock
evidence:
  - "docs/research/2026-10-05-structural-review.md §1.2 and §3.1 item 2: providers.yaml is written by 9
    scripts (litellm-unpin, model-daily-cap, model-guard, model-refusals, model-repair, model-setup,
    opencode-usage, openrouter-watch, provider-apply), not the 5 the 10-03 task counted; 21 of 22 rig timers
    on 104 are model or provider policy (live list 2026-10-05)."
  - "LiteLLM's own health routing is off while four scripts do health from outside: config.yaml:889
    enable_health_check_routing: false, :957 background_health_checks: false, :943 routing_strategy:
    simple-shuffle."
  - "Compensating modules: model-repair (988, superseded by model-guard per its header), litellm-reload's
    'only once for several callers' (627), litellm-snapshot (37), last-chance-scrub (135), quota-replan (331),
    prune_guard.py (92), rig-stale-holds (685)."
  - "Per-key lane access is enforced by callbacks (last_chance_gate.py 97, lead_gate.py 98) although LiteLLM
    virtual keys carry a `models` allow-list and the keys are already minted (room_keys.py, last-chance-key)."
  - "Copied helpers across the writers: _atomic_write x4 (identical), ensure_block_deny x4, live_traffic x2
    (0.91), replan x4, settle x2."
acceptance: "(1) One `model-policy` timer on 104 runs guard, refusals, daily-cap/quota, unpin, prune,
  quota-replan and last-chance-scrub as stages under one lock, writes providers.yaml once atomically, plans
  once and reloads once; no other script writes providers.yaml or config.yaml (tier-1 grep test); the
  stage scripts' timers are removed; (2) model-repair is retired; (3) background_health_checks and
  enable_health_check_routing are on with a health_check_model per lane, and model-guard's liveness probe
  is removed where the router's check covers it, proven by a forced dead deployment leaving the lane within
  one health interval in a test gateway; (4) last-chance and lead access is a key allow-list and both
  callbacks are deleted, proven by a refused call from a key without the lane; (5) at least 5,000 lines
  leave litellm/; (6) 7 days live: no YAML parse error, no lost deny or lift in the journal, lane success
  rate per day not lower than the 7 days before (llm-stats)."
generated_by: independent-review
proposed_on: 2026-10-05
estimate_h: 40
triage: "No model-policy script; config.yaml:889 `enable_health_check_routing:false`, :957 `background_health_checks:false`; big, split before taking (2026-10-13)"
---

# One policy loop on the router's own features

## Why

The gateway is about 31k lines, a quarter of the rig, and its output is "which 2-4 free deployments serve each lane, best first". Nine scripts write the policy file on their own timers. Five more modules exist only to clean up after them. Meanwhile the router's own health routing is switched off.

This task makes s3 of the five-writers task mandatory, not optional, and adds the stock features that make several stages unnecessary.

## Stages

- **s1:** the five-writers task's s1 and s2 (one lock, one atomic write, retire model-repair), if not already done.
- **s2: one loop.** `model-policy` calls the existing scripts' logic as functions, in a fixed order, and plans once. The individual timers go.
- **s3: router features.**
  - Turn on health checks and health-check routing in a test gateway first and measure the false-out rate for a week.
  - Remove the liveness half of model-guard and model-health that the router now covers.
  - Keep model-guard's agent-sized request probe if the router's check cannot send one.
- **s4: key allow-lists.** Replace `last_chance_gate` and `lead_gate` with the `models` field on the minted keys.
- **s5: delete the compensators.** `litellm-snapshot`, `litellm-reload`'s multi-caller coalescing, `prune_guard`'s multi-remover role and `rig-stale-holds`' gateway half, once a single writer makes them redundant.

## Out of scope

- The planner's ordering passes. That is `rig-model-2026-09-29-model-plan-is-4500-lines-in-one-script`, slice 6 in the review.
- The provider map and adapter (PA s01-s09).

## Progress 2026-11-10 (s1, s2 shipped; s3 planned; s4 not done, why; s5 nothing redundant yet)

Core b0f61d07 (`model-policy`), rig f6f64e1d (`installed`); rule: docs/OPERATOR.md "One policy loop".

**Writers found** (CT 104 `systemctl list-timers` and core `systemd/`, `litellm/*.timer`; a writer = writes `providers.yaml` /
`config.yaml` or asks `request_plan`):

| unit (timer) | when | what it wrote | runs (median / max, 2026-11-07..10) |
|---|---|---|---|
| quota-watch | 5 min | policy (`paid` off), plan | 4 s / 61 s |
| quota-replan | 5 min | plan when a provider is back; config in place (`--adapt`) | 2 s / 192 s |
| last-chance-scrub | 10 min | plan | 1 s / 8 s |
| model-refusals | 10 min | policy (deny, lift), plan | 1 s / 13 s |
| model-daily-cap | 30 min | policy (`write_policy`, three-way), plan | 2 s / 5 s |
| model-deny-recheck | 03:50 | the same tool `--recheck` | 2 s / 96 s |
| model-guard | 45 min | policy (deny, floors), config (alias), plan + measure | 3 s / 79 s |
| model-guard-sweep | 04:55 | the same, all lanes | 2 s / 12 s |
| model-repair | 2 h | plan (urgent, verified), config rollback | 19 s / 208 s |
| litellm-unpin | 04:20 | policy (deny), plan | 1 s |
| measured-rating | hourly | a narrow plan at most every `PLAN_REQUEST_HOURS` | 13 s / 288 s |
| model-prune | 10:20 | config rows, quarantine | 2734 s |
| model-watch | 09:20 | config (drop links) | 139 s / 1030 s |
| model-autoroute-* | daily/weekly | its own verified plan, config rollback | 94 s |

Not timers: the panel's provider-apply / model-favour / model-setup / allowance-rename (owner actions), model-guard's paused re-check
(`systemd-run`), rig-stale-holds `--lift` (runs model-daily-cap / model-repair).

**s1, done before this batch:** one lock (`gateway_store.plan_lock`), one atomic install through the doors, the tools' run locks on
`filestore.try_lock` (core dc7c269). **Retiring model-repair: not done, on purpose.** 11-05..09 it re-planned four lanes whose head
(`nvidia_nim/stepfun-ai/step-5-preview`) answered prose to a tool call; model-guard in the same days skipped most passes on its budget gate
and stored `tools_ok_guard=yes` for that head. It is a stage of the loop instead.

**s2, shipped.** `model-policy` (core) runs, every 5 min, in this order: quota-watch, quota-replan, model-daily-cap (`--recheck` at 03:50),
model-refusals, litellm-unpin (04:20), last-chance-scrub; then model-guard (`--rotate` 45 min, the sweep at 04:55) and model-repair (2 h).
Each is the tool's own `main()` in a thread, one at a time, with its old unit's arguments, environment file and a time budget. While the
loop runs, `gateway_store.open_door` hands it the stages' `update_policy` / `write_policy` (checked against the policy as the earlier
stages leave it, kept) and `request_plan` (waits). When the deciders have all ended or wait: ONE policy write (each kept change applied again
in order under the plan lock) and ONE planner run (`merge_plan_asks`), whose real result every waiting stage gets. model-guard and
model-repair measure after a repair, so each repair they make is a planner run of its own. The ten timers were deleted in the core and
retired on 104 by `rig/policy-loop-cutover` (backups in `/var/backups/rig-retired/20261110/`; the way back is `--rollback`). Left on their
own timers, with the reason: model-prune and model-watch (config rows only, no plan; a 45-60 min prune inside the loop would hold the
5-minute quota path), model-autoroute (weekly, verified, rollback), measured-rating (a measurement, a narrow plan at most every few hours).
Tests: core `tests/policy-loop.py`, the core's whole plain suite once on a CT 109 slot, rig `tests/test_one_policy_loop_2026_11_10.py`;
`rig/slot-test --affected` 5746 passed, 0 failed; planner goldens green on b0f61d07.

**s4, not done: the keys cannot carry it for every caller class without breaking one.** The two gates refuse every caller but a named few,
the master key included; a LiteLLM `models` list is the opposite shape. The master key bypasses `models` (the guard, repair, quota tools
and anything else holding it would gain the paid `last-chance` and `lead` lanes), a key with `models: []` is "all models", and that is how
keys are minted today: `room_keys.py` and `last-chance-key` mint `"models": []`, and seven code paths mint keys (`workstation-key`,
`room_keys.py`, `last-chance-key`, `rig-overseer`, `rig-update`, the panel's `idekey.py`, `rigcore.dispatch`). Moving to lists means every
existing key re-minted, every path above listing every lane but the two (or an access group the planner stamps on every row), and a key
made by hand in the LiteLLM UI silently getting the paid lanes: the gates are fail-closed, the lists fail open. Left as it is; revisit only
with an access group the planner writes and a refusal for the master key elsewhere.

**s5: nothing provably redundant yet.** `litellm-reload`'s coalescing still serves the panel, prune, watch, autoroute and the loop;
`litellm-snapshot` is the parse watchdog and record; `prune_guard` is untouched (prune is not a stage); rig-stale-holds' gateway half
watches whether the stages still lift what they own. Measure after s3 and a week of the loop.

**s3 measurement plan (not switched on live).** Live today: `enable_health_check_routing: false`, `background_health_checks: false`,
`health_check_interval: 900`, `allowed_fails: 4`, `cooldown_time: 60`, LiteLLM 1.99.0, 189 deployments.
1. A test gateway: a second LiteLLM on 104 (port 4001, its own unit, a copy of `config.running.yaml` with `background_health_checks:
   true`, `enable_health_check_routing: true`, `health_check_interval: 3600`), the same keys, no client pointed at it. Only the lane heads
   and first fallbacks (about 2-4 rows a lane) get a health check (`model_info.health_check_model` where a row is a wildcard), so the spend
   is bounded: 189 rows at a 5-minute interval would be ~54k calls a day on free allowances.
2. Every interval, record its `/health` answer per deployment (healthy / unhealthy, the error) beside the live gateway's evidence for the
   same row in the same window: real calls in the spend log (success / failure), `health.json`, `guard.json`.
3. Seven days. A false out = a row the router marks unhealthy while real calls through the live gateway succeeded within the same
   interval; a miss = a row with failing real calls the router keeps healthy. Also count the health calls per provider per day against
   each allowance (`budget_gate`).
4. A forced dead deployment on the test gateway (a lane head with a bad key) must leave the lane within one interval (the acceptance (3)).
5. Switch on live only if false outs are under 1% of the checks, misses are not more than model-health's, and the spend is under 5% of
   every free allowance; then remove the liveness half of model-guard / model-health the router covers, keeping guard's agent-size probe
   (the router's check cannot send a 46k-token tool request).

**Live, 2026-11-10 after the cutover (16:55 EET).** Every pass on its timer, exit 0; a pass runs only what is due (17:05 quota-watch +
quota-replan, 10 s; 17:10 + refusals, last-chance-scrub, 16 s; 17:30 + daily-cap; the first pass all seven stages, 64 s). Through 18:06 no
stage changed the policy (`0 policy write(s)` every pass). Planner runs before: 35 in the 7 days to 16:55 (quota-replan 22, model-repair 7,
model-daily-cap 6). A quota event, before (quota-replan's own unit, its last 12 "due back" events 11-05..10): planner done 21-281 s after the
run started, about 120 s at the median, the run every 5 min. After (the loop; a controlled event, as no provider was due back before tonight:
cloudflare put in quota-replan's waiting list with its return time past, through `update_json`, at 18:04:05): the 18:05:07 pass said
`due back: cloudflare` at 18:05:16, `one planner run for quota-replan (lanes: all): exit 0 in 82 s`, `Proxy restart: ok` and done at 18:06:38,
91 s from the pass's start; quota-replan dropped the row and recorded `last_replan` itself. `model-plan --check` clean, litellm ready, `lane`
and `code` answer after it.

## Progress 2026-11-11 (s3 measurement running; decide 2026-11-18)
Installed (7ff5c618, 22015fba): `litellm-health-test.service` on 104 (127.0.0.1:4001, no database, no callbacks, ~0.85 GB, 55 of 162 rows health-checked, interval
3600 s), `litellm-health-test-record.timer` (every 3720 s) and the tool `litellm-health-test` (`config`, `record`, `drill`, `report`); the register row is in
`docs/OPERATOR.md` section 8. Records: `/var/lib/litellm-health-test/records.jsonl`, `daily.json` (`switch` = the rule). First cycle (55 checks): 19 down
(Gemini and Orcarouter allowances spent, Ollama off, NIM 410s, Vercel 402), 26 rows with live evidence in the window, 0 wrong drops, 0 misses; model-health 3 misses.
Already visible: Groq's 72 health calls a day are 7.2% of its 1000/day allowance and llm7's 48 are 4.0%, so the 5% rule would fail on Groq at this list size.
Drill (the one forced dead head, test gateway only): arbiter's head (hetzner Qwen3.8-27B) given a bad key was called down 107 s after the unit started (inside one
interval) and 6 of 6 lane calls went to the next row (NIM step-5-preview), none to the dead head. It tested a check at start-up, not a deployment that dies
mid-interval; the test gateway cannot reload its config without a restart.
