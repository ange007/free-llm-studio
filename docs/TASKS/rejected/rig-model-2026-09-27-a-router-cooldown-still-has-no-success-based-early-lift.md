---
id: rig-model-2026-09-27-a-router-cooldown-still-has-no-success-based-early-lift
project: free-llm
source: measurement
severity: minor
status: proposed
superseded_by: rig-model-2026-10-04-gateway-p2-an-exhausted-lane-waits-for-its-earliest-return   # the review (2026-10-04) says P2 makes this obsolete: a request now waits for the cooldown end instead of needing an early lift; reject it at triage if P2 is installed
depends_on: []
evidence:
  - "LiteLLM's own `CooldownCache` (`litellm.router_utils.cooldown_cache`, installed version on the
    gateway) holds a deployment's cooldown as a plain TTL cache entry (`self.cache.set_cache(...,
    ttl=cooldown_time)`); the only way an entry leaves the cache before its TTL is
    `_corrected_active_cooldown()` reading it as expired, or a full process restart. There is no method
    that clears a cooldown on a success signal."
  - "cooldown_bound.py (/etc/litellm/cooldown_bound.py) already bounds the worst case: a provider's own
    asked cooldown longer than `RIG_COOLDOWN_CEILING` (900 s / 15 min) is held for the ceiling instead -
    this closed the historic 19.8-day cooldown incident (rig-model-2026-09-22). It does not, and by its
    own docstring does not attempt to, shorten a cooldown early on success; it is described there as
    needing no such lift because 900 s already sits below the cadence of the tools that own a quota
    decision."
  - "A cooling deployment is excluded from `_async_get_healthy_deployments`, so ordinary room/probe
    traffic through the router can never land on it and prove it healthy again before the TTL expires -
    the only thing that could clear it early is a direct-provider probe (bypassing the router, like
    `model-daily-cap`'s `probe_route()` or `model-repair`'s own probes) wired back into the router's
    in-process `CooldownCache`, which nothing currently does."
  - "Measured live 2026-09-27: `/run/litellm/cooldowns.json` shows 0 active cooldowns and an empty
    `clamped_recent` list, so this is not a currently-stuck case - it is a structural gap with no live
    incident behind it right now, unlike the three fixed in this same measurement pass."
---

# A router cooldown still only lifts on its (bounded) timer, never on an early success signal

## What to do

This is explicitly the kind of case the operator's brief asked not to fix without a design choice: the
cheapest true fix (an in-process hook that reads a direct-provider probe's success and calls something
equivalent to `CooldownCache.cache.in_memory_cache.delete_cache(CooldownCache.get_cooldown_cache_key(id))`
for the matching `model_id`) touches the router's internals a second time, in a different way than
`cooldown_bound.py` already does, and needs a decision about:

- which probes (if any) should be allowed to clear a cooldown early - `model-daily-cap`'s
  `probe_route()` and `model-repair`'s `probe()` already spend a direct-provider request per pass for a
  related reason (rig-model-90's account-level-quota ledger); reusing that same call to also clear a
  gateway-side cooldown needs the two processes' independent `model_id` bookkeeping to actually agree on
  which deployment a route names;
- whether the 900 s ceiling (already well below the 10-30 minute cadence of the tools that would supply
  the success signal) makes this gap worth closing at all, versus leaving it as a bounded, already-safe
  wait.

Given there is no live incident behind this today (0 active cooldowns, ceiling already holding), this is
lower priority than the three fixes made in the same pass as this file - filed for the record and for
whoever next measures a real cooldown-related complaint.

## Acceptance

Either: a measured cooldown, held past a demonstrated real recovery (a direct provider probe answering
`ok` while the router still holds the deployment in cooldown), justifies building the cross-process
signal described above - or a decision is recorded here that the 900 s ceiling is bound enough and this
is closed without code.

## Closed 2026-10-13 (triage): obsolete

Reason: File's own `superseded_by` = the target; cooldown_bound.py caps at 900 s

Replaced by / see: rig-model-2026-10-04-gateway-p2-an-exhausted-lane-waits-for-its-earliest-return.md
