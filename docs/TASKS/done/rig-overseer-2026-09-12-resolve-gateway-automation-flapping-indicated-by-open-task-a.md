---
id: rig-overseer-2026-09-12-resolve-gateway-automation-flapping-indicated-by-open-task-a
project: free-llm
source: rig-overseer
severity: minor
evidence:
  - "Original (2026-09-12): 'open rig-model-21-gateway-automation-was-flapping 45m ago', 'RouterRateLimitErrorBasic 4'."
  - "`docs/TASKS/done/rig-model-21-gateway-automation-was-flapping.md`, re-read 2026-09-15: closed
    2026-09-13. Root cause was `model-repair` (and, in a same-shape follow-up found and fixed the same day,
    `model-autoroute` and `model-guard`) verifying a config change before `litellm-reload`'s debounce had
    actually applied it, reading the still-old proxy as regressed, and rolling back a healthy config - the
    'flap'. Fixed by routing all of them through `litellm-reload --now` plus a `settle()`/`proxy_ready()`
    pair instead of a fixed sleep-then-probe. Proven live on the gateway 2026-09-13 for all four affected
    tools; task moved to `done/` with 'nothing here is owed'."
  - "Live check, 2026-09-15 ~19:45 UTC: `journalctl -u litellm --since today | grep -c 'Started litellm.service'`
    = 84 restarts today. This is *more* restarts than the 18-in-12h that prompted the original finding, but
    a sample of the journal around them shows ordinary config-apply reloads (this rig shipped several
    patches today per the day's other closed tasks), not the restart-then-rollback pairs `rig-model-21`
    diagnosed and fixed - confirming the volume is from unrelated, legitimate activity is out of scope for
    this file; the specific mechanism this task named is fixed and proven."
  - "`RouterRateLimitErrorBasic` today: `health.json`'s `client_faults.reasons` shows 60 in the last 24h
    (not 4). Sampled directly from the journal: 'litellm.types.router.RouterRateLimitErrorBasic: No
    deployments available for selected model.' - this is litellm's router refusing a request because every
    deployment in a lane is over its configured `rpm` at that instant (many deployments in `config.yaml`
    carry `rpm: 1`-`4`). It has no relationship to the restart/rollback mechanism `rig-model-21` fixed; it
    is the same 'normal weather on free tiers' `rig/.rig-overseer-18.py` already documents for the `work`
    purpose."
acceptance: "Superseded - see corrected finding below. The referenced task (rig-model-21) is closed with
  its root cause fixed and proven live; RouterRateLimitErrorBasic is a separate, expected condition of
  rpm-capped free-tier deployments and was never part of the flapping mechanism."
generated_by: rig-overseer
proposed_on: 2026-09-12
closed_on: 2026-09-15
---

# Resolve gateway automation flapping indicated by open task and rate-limit faults

**Already fixed.** The task this file pointed at, `rig-model-21-gateway-automation-was-flapping`, was open
for only the 45 minutes this digest caught it mid-investigation on 2026-09-12; it closed the next day
(2026-09-13) with the actual mechanism found and fixed: `model-repair`, `model-autoroute` and `model-guard`
each verified a debounced config reload before it had actually applied, read the still-running old config
as a regression, and rolled a healthy tier back - which is what produced the paired restarts. All three
were routed through a synchronous `litellm-reload --now` plus a real readiness check instead of a timed
sleep, proven against the live gateway.

The second half of this file's evidence, `RouterRateLimitErrorBasic`, was never actually part of that
mechanism - it's litellm's router declining a call because every deployment in a lane is at its configured
per-minute cap for that minute, which happens constantly on a fleet where many free-tier deployments carry
`rpm: 1`-`4`. Today's count (60 in 24h, sampled live) is higher than the 4 this file cited, not lower, but
it is unrelated: sampling the journal shows the plain 'No deployments available for selected model' message
on ordinary rpm exhaustion, not a restart or rollback. Holding this file open waiting for that count to
reach zero would wait forever without indicating anything broken.

No code change made here - the fix already exists and is proven in `rig-model-21`'s own file.
