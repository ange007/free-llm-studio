---
id: core-planner-2026-10-27-a-route-that-never-caches-is-paid-in-full-on-every-room-call
project: free-llm-studio
source: measurement
severity: moderate
depends_on: []
evidence:
  - "Gateway spend log on 104, 2026-10-19 23:44 .. 2026-10-26 21:42, agent-lane room calls with a reported cache (10,887): 22% are cold (under half cached) and carry 65% of all uncached tokens, 28.0k uncached each."
  - "31.5M uncached tokens (30% of the reported total) are same-model calls with no idle gap: 1,107 of 1,179 on openrouter, 1,079 of them `openrouter/cohere/north-mini-code:free` (mean prompt 24.8k, cached_tokens 0 on every call) and `openrouter/openrouter/free` (79% cold). A further 28.8M are cold calls right after a model switch (915 of 1,979)."
  - "Money is not the cost (22.9k room calls, 0.82 USD): it is tokens per minute and latency on free routes."
acceptance: "The planner's cache signal (evidence.cache_held_class, tie-break only, per the rule 'The prompt-cache class never outranks a rating') is fed by the measured cached share per route from the spend log, so that of two routes of equal rating a route that caches is ahead of one that never does, only on token-bound routes; and the share of cold calls in agent lanes (rig/prompt-prefix-ab.py, `uncached` block) falls from 22% over a week of rooms. No provider or model named in code."
generated_by: rig-room-2026-10-13-shrink-the-fixed-prefix
priority: P3
estimate_h: 3
---

# A route that never caches is paid in full on every room call

Find first whether `cache_held_class` already reads the per-route cached share or only a configured flag, and whether `room_sticky` also holds
across a lane's fallback links (915 cold model switches in the week). Read-only measurement script: the `uncached` block of `rig/prompt-prefix-ab.py`.
