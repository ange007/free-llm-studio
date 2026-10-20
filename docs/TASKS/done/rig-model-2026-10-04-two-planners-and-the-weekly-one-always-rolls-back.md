---
id: rig-model-2026-10-04-two-planners-and-the-weekly-one-always-rolls-back
project: free-llm
source: operator
severity: minor
evidence:
  - "LXC 104: model-autoroute-apply.service (`/usr/local/bin/model-autoroute --apply`, weekly) has failed since 2026-09-27;
    every run rolls back its weekly proposal because `reasoning` and `fast` answer HTTP 400 during its own verification."
  - "Lanes are actually planned by model-plan (quality-first heads, widen_lane, lead, quota_gate, quota-replan since
    2026-10-04). Two planners write the same routing; one of them has not changed anything in a week."
  - "model-repair exits 1 whenever a lane is still dead after its repair (night 429s), which reads as a failed unit even
    when it did its job (it pinned code -> ministral8, review -> ministral until the heads answer again)."
  - "2026-10-04 design review: complexity is a liability; nothing new lands without deleting what it replaces."
acceptance: "(1) decide with evidence whether model-autoroute still does anything model-plan does not; if not, remove
  its timer/service/script (or fold the missing piece into model-plan) as part of the bridge/goal-watch simplification;
  (2) model-repair reports 'repaired, some lanes still waiting on quota' as success with a notice, and fails only when it
  could not act; (3) after the change `systemctl --failed` on 104 is empty on a normal day."
generated_by: operator
proposed_on: 2026-10-04
priority: P2
estimate_h: 3
triage: "model-autoroute and model-repair + timers still exist; whether weekly run still rolls back unverified (2026-10-13)"
---

# Two planners, and the weekly one always rolls back

The weekly autoroute planner has rolled back every proposal for a week while model-plan does the real planning; and
model-repair turns a successful repair into a red unit whenever night quotas leave a lane waiting.

## Update 2026-10-19 (measured on LXC 104, journal 2026-09-06..10-19)

### The weekly apply: what happened each week

| Sunday | Result | Cause |
|---|---|---|
| 09-06, 09-13, 09-20 | installed, verified | - |
| 09-27 | rolled back | `reasoning` and `fast` answered HTTP 400 (a measured failure) |
| 10-04 | rolled back | the deferred restart landed during verify: 429 on two tiers, `Connection refused` on two |
| 10-11 | rolled back, then unit exit 0 | readiness wait ran out at 180 s, six tiers `Connection refused` |
| 10-18 | rolled back, then exit 1 | same; the rollback's own reload timed out the same way |

Three weeks in a row the proposal was judged against a proxy that was not there.

### Race (fixed in this branch, `devtools-stacks/litellm/model-autoroute`)

10-18: the planner's write asked for a reload at 05:52:06; 3 requests were in flight, so the restart was deferred its full
150 s (`litellm-reload` DEFER_MAX) and began 05:54:36; the stop drained its 20 s (`TimeoutStopSec`) and was killed at
05:54:56; the new proxy logged `Application startup complete` at 05:55:07 - the same second the 180 s `settle()` wait
expired (05:52:07 + 180). `verify_tiers()` ran at 05:55:07, before the socket listened. The rollback repeated it (deferred
05:55:40 -> 05:57:41, start 05:58:01, ready ~05:58:12; settle gave up 05:58:11).

Start time, measured: 421 `litellm.service` starts in the 15 days to 10-19 (`Started` -> `Application startup complete`):
median 11 s, p90 14 s, p99 22 s, worst 85 s (a start with no preceding restart, 10-19 00:04). `Stopping` -> `Started`: 20-21 s
(the drain is always cut by the stop timeout). So a restart's startup is not what exceeds 180 s; the deferral is:
150 + 20 + 11 = 181 s on an ordinary busy proxy.

Fix: the wait is `DEFER_MAX + 20 + 90 + 10 = 270 s` (the arithmetic is in the code; same figure `model-repair` and `model-guard`
already use after the same failure on 10-17). A tier refused because the proxy is restarting (`Connection refused`, reset,
502/503/504, `Invalid model name`) is asked again once readiness returns; what still cannot be asked is "not measured": it is
reported, the proposal is not rolled back, the exit is 1 (so the failed unit still pages). A proxy that never became ready
after the settle is reported "installed but not verified" and nothing is judged. Only a measured failure rolls back.
`tests/test_model_autoroute_waits_for_the_proxy.py`.

Follow-up not done here: `model-repair` and `model-guard` carry their own copies of `settle`/`proxy_ready`/`proxy_fault` (and
autoroute now a third); one shared implementation in `gateway_store` would delete ~60 lines from each.

### Overlap: what autoroute still owns

Autoroute writes no routing itself. Its install is `gateway_store.request_plan()` = `model-plan --apply --write`, the same
call seven other tools make; it writes `config.yaml` tier aliases + `router_settings.fallbacks` and `plan-membership.json`
through the planner's writer, and never touches `providers.yaml`. Planner writes in the 15 days to 10-19: 371, by
`quota-replan` 234, `model-repair` 94, `model-daily-cap` 29, `model-guard` 3, other 9 - and `model-autoroute` 2.

It still owns, and nothing else schedules, the evidence the planner reads (`model-refresh`, steps 1-4):
`reliability.json` + `tokens.json` (model-reliability), `quality-index.json` (quality-index-build), `model-catalog.json`
(model-catalog), the registry merge (provider-discover), and weekly the 30k-prompt `bench-big.json`
(`model-context-bench --from-config`; the nightly `model-bench-refresh` re-measures tool calls only). Live mtimes on 10-19:
`reliability.json`, `quality-index.json`, `tokens.json` all 10-18 05:15 = the start of the weekly apply, no other writer.

Where the two fight (no key conflict, but):
1. The rollback (`restore_config`) writes a whole-file snapshot taken at the start of the install over anything a planner
   wrote since (10-18: snapshot 05:51, rollback 05:55; `quota-replan` runs every 5 min).
2. A planner restart during the verify window makes the probes refuse (the false rollbacks above; now "not measured").
3. The daily `--check` reports "there is a better layout" on 6 of 7 days (10-12 unchanged; 10-13..18 differ) because a fresh
   proposal ignores the dwell/margin hysteresis (`plan_gate`) the live planner applies: it measures that noise, and its
   instruction ("To install: model-autoroute --apply") invites the weekly run to undo the planner's held choices.

### Decision

The install + verify + rollback half is redundant with the event-driven planner and has been net negative since 09-27; the
evidence half is not redundant. Do NOT disable the timers as they are: disabling both stops the quality index, reliability,
catalogue and 30k bench silently, and the planner keeps ranking on stale files.

Proposed change (separate task, not done here): add `model-autoroute --refresh` = `model-refresh` with `SCORE=0` + the weekly
`model-context-bench`, no `request_plan`, no verify, no rollback; point `model-autoroute-check.timer` (daily) and a weekly
unit at it; then disable `model-autoroute-apply.timer` and delete the `--apply` install path and the daily "better layout"
notice. Until then the operator choice is: keep the apply timer (now safe against the race) or disable it and accept no
weekly 30k bench. Nothing was disabled live.

## Closed 2026-10-19

On `installed`: (1) the decision is the Decision section above, carried out by core pin 4b205774 (bd1299c1 (archive: «core: pin 4b205774»)) and 7a740974 (archive: «core-bound: the two model-autoroute-refresh units») / 29a2f0cc (archive: «rig-ship: the two model-autoroute-refresh units belong to LXC 104») (rig-ship rows): `model-autoroute --refresh` collects the evidence only (no proposal, no install, no verify, no rollback);
on LXC 104 `model-autoroute-refresh.timer` is enabled (next run Sunday 2026-10-25), `model-autoroute-check.timer` enabled, `model-autoroute-apply.timer` is disabled and "not enabled by install" in the repo unit; `--apply` stays for a run by hand.
The race that rolled the weekly apply back is fixed (48b4dd64 (archive: «model-autoroute: wait out a deferred restart and never judge a…»), tests/test_model_autoroute_waits_for_the_proxy.py). (2) core/litellm/model-repair ends `return 0` when it repaired or when lanes still wait on quota (it announces and exits non-zero only when it could not act or rolled back).
(3) `systemctl --failed` on LXC 104 is empty (read 2026-10-19). Not yet seen live: the first weekly `--refresh` run (2026-10-25).
