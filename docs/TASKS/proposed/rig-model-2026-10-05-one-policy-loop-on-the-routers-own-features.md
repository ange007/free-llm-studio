---
id: rig-model-2026-10-05-one-policy-loop-on-the-routers-own-features
project: free-llm-studio
source: independent-review
severity: high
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
priority: P2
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
