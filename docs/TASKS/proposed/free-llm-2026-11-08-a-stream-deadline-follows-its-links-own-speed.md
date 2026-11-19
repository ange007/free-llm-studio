---
id: free-llm-2026-11-08-a-stream-deadline-follows-its-links-own-speed
severity: critical
priority: P0
project: free-llm-studio
status: proposed
source: measurement
estimate_h: 4
files: core/litellm/chain_deadline.py, core/litellm/modelplan/candidates.py, tests/test_stream_deadline_per_link_2026_11_08.py
check: rig/slot-test <slot> tests/test_stream_deadline_per_link_2026_11_08.py
evidence:
  - "48 h to 2026-11-08: stream_deadline fired 281 times on room calls, median 121 s each (36,924 s), mostly on Qwen3.8-27B (158) and step-5-preview (102), whose own p50 is 13-18 s; fallback links served 28% of room calls but 53% of upstream time (p50 11-14 s, -fb2 p50 64 s)."
  - "The planner ranks links by rating and a median; step-5 (p50 13 s, p95 124 s) is preferred over beam-free (p50 12 s, p95 56 s) although its tail is twice as long."
acceptance: "tests/test_stream_deadline_per_link_2026_11_08.py: a link's stream deadline is derived from its own measured first-token/total p95 (with a floor and a cap) instead of one lane-wide value, so a hung stream on a link with p50 13 s is cut near 45 s, not 121-150 s; among links of equal rating the planner orders by p95, not only p50; fails before the change and passes after it; the planner goldens stay green or are re-recorded with the diff read."
---

# A stream deadline follows its link's own speed

Hung streams on fast-median links cost two minutes each before the fallback; derive the deadline from the link's own tail and let the tail break ties.
