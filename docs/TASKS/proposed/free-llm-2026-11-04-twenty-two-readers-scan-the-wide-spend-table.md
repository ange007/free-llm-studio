---
id: free-llm-2026-11-04-twenty-two-readers-scan-the-wide-spend-table
project: free-llm-studio
status: proposed
priority: P2
severity: moderate
source: measurement
estimate_h: 6
files: core/lib/spend_window.py, core/litellm/model-health, core/litellm/latency_plan.py, core/litellm/modelplan/rows.py, tests/test_spend_window_2026_11_04.py
check: rig/slot-test <slot> tests/test_spend_window_2026_11_04.py
evidence:
  - "2026-11-04 LXC 104: \"LiteLLM_SpendLogs\" holds 166,790 rows since 2026-10-01 in 914 MB (166 MB heap, 748 MB indexes and TOAST); the metadata column alone is 451 MB; 14 days are 73,218 rows."
  - "pg_stat_user_tables since the postgres start 2026-11-03 00:29 (~22 h): 4,508 sequential scans reading 241,428,796 rows, beside 110,413 index scans."
  - "22 core readers query that table on their own timers (core/litellm: model-health, model-reliability, model-usage, model-usage-json, model-guard, model-repair, model-refusals, model-daily-cap, quota-watch, provider-state, llm-stats, identity-shadow, latency_plan.py, lane_demand.py, lane_served.py, room_switches.py, cache_share.py, modelplan/rows.py, modelplan/write.py; core/lib: tool_probe.py, budget_gate.py), most of them the same few columns (model, deployment, start/end time, latency, status, key alias, lane) over overlapping windows."
acceptance: "tests/test_spend_window_2026_11_04.py: one core reader `spend_window(columns, since)` serves the narrow columns the readers use from one query per tick (or from a narrow table the gateway keeps beside the wide one), at least model-health, latency_plan and modelplan/rows read through it, and their outputs on a recorded window are identical before and after; the measured sequential rows read per hour on LXC 104 fall by >= 90 % (numbers in the outcome)."
---

# Twenty-two readers scan the wide spend table

The planner's inputs are a few columns of ~5,000 calls a day, but every reader asks the 914 MB table for them on its own clock, often by a
sequential scan (evidence 1-3). The plan replay showed the same cost at 2,052 steps (free-llm-2026-11-03-the-plan-replay-takes-two-hours-a-tree-for-a-week);
live it is CPU and IO on the gateway host every few minutes.

## What changes

One library, one entry point for every spend reader (owner, 2026-11-04): `core/lib/spend_window.py`, the same API on the gateway (direct SQL) and on CT 109 (the gateway's HTTP spend route), with only the columns
the readers use; the readers move onto it one by one, each with a before/after equality test on a recorded window. Tails and rates stay
exact (no averaging). The replay task then points its as-of rewrite at the same narrow source.

## Out of scope

Retention of the wide table's metadata (a separate decision: the rig's own readers use some metadata fields).
