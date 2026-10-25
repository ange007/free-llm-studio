---
id: free-llm-core-2026-10-25-core-timers-also-count-from-their-own-start
project: free-llm-core
source: operator
severity: major
status: done
resolved_on: 2026-10-25
outcome: "core facb35e (pinned b0d1fbb1): ten core timers carry OnActiveSec; the rig ratchet CORE_PENDING is empty"
depends_on: []
evidence:
  - "2026-10-25: three rig timers sat elapsed with no next run for ~5 h after the root rename window restarted them mid-uptime (rig-gateway-watch, rig-hv-pull, mega-revert-watch). The rig's 38 timers now carry OnActiveSec (f6c516f4); tests/test_every_timer_schedules_after_a_restart.py keeps the core's 10 as a ratchet that can only shrink."
  - "The core's timers with OnUnitActiveSec and no OnActiveSec: model-guard, model-health, model-repair, model-refusals, model-daily-cap, quota-watch, ollama-watchdog, quota-replan, litellm-reload-recheck, last-chance-scrub."
acceptance: "In the core repository every .timer with OnUnitActiveSec/OnUnitInactiveSec also has OnActiveSec equal to its OnBootSec (1min when none), with the core's own test; after rig/core-pin the rig's ratchet list is empty and its test asserts that."
generated_by: operator
proposed_on: 2026-10-25
priority: P2
estimate_h: 1
---

# The core's timers also count from their own start

A timer whose only triggers are boot-relative and unit-relative can be left with no next run after a restart in mid-uptime. Each core timer
gets the same `OnActiveSec` line the rig's timers got.
