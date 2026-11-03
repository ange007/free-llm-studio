---
id: free-llm-2026-11-03-the-plan-replay-takes-two-hours-a-tree-for-a-week
project: free-llm-studio
status: proposed
priority: P2
severity: moderate
source: measurement
estimate_h: 4
files: core/tool/model-plan-replay, core/litellm/plan_replay.py
check: rig/slot-test <slot> tests/test_plan_replay_speed_2026_11_03.py
evidence:
  - "2026-11-03, LXC 104, tool/model-plan-replay run --tree trees/inst --since 2026-10-27T17:00 --until 2026-11-03T17:00 --step 5: 1736 of 2052 steps in 6456 s (~3.7 s a step, ~2 h a week a tree); 235 full plans in that time."
  - "Two earlier runs (pre, s2) were stopped at 49m33s real with 15-18 min user CPU: two thirds of the wall time is waiting on the psql, git and child-process calls that rebuild each step's inputs, not on the planner."
  - "Every step rebuilds the same as-of inputs (config snapshot files from git, spend-log rows through psql with now() rewritten, model-health over the as-of log) once per TREE; the inputs do not depend on the tree, only the planner's decisions do. The result cache /tmp/rcache (276 MB) is keyed on the child-process call, so a second tree reuses it only where the calls are byte-identical."
acceptance: "tests/test_plan_replay_speed_2026_11_03.py pins that a run over N trees builds each step's inputs once (one spend-log read for the whole window, sliced in memory per step; one git read per snapshot commit, not per step) and hands the same inputs to every tree; a week at --step 5 over two trees finishes in under 20 min on LXC 104 (the measured time goes in the task's outcome), with results identical to today's per-tree run on a 1-day window."
---

# The plan replay takes two hours a tree for a week

The replay is how a model-selection change is proved before install (owner rule 2026-11-03), so its speed sets how fast such a change
ships. Today a week costs ~2 h per planner tree, mostly waiting on input rebuilds that are the same for every tree (evidence 1-3).

## What changes

One input pass per step, shared by all trees of the run: the spend log is read once for the window and sliced in memory; config snapshots
are read once per snapshot commit; the regenerated stores (health, reliability, usage) are computed once per step and handed to every tree.
`run` takes several `--tree` values and runs their planners on the same inputs (in parallel up to the host's free cores, under `nice`).

The data is small, the table is not: 14 days are 73,218 spend rows, but "LiteLLM_SpendLogs" is 914 MB (message and metadata JSON),
and every step re-reads its window through the as-of CTE (`plan_replay.asof_sql`) - one cached answer is ~200 KB of the same rows
(model, start, latency, lane, status) shifted by 5 minutes. So the run first copies the window (plus the readers' longest look-back) with
only the columns the readers use into one small scratch table (a few MB), and `asof_sql` points its CTE at that table instead of the
real one: the planner's own SQL stays unchanged and each step's read is milliseconds. No averaging: the readers take tails and rates
(p95 latency, Wilson bounds), which averages lose.

No result cache across runs: the `--cache` of child-process answers goes (2026-11-03 it held 369 MB plus 148 MB of per-step work dirs
in LXC 104's /tmp, which is tmpfs - RAM on an overcommitted host - and lasts only until a reboot). With one shared input pass a run needs no
cache to be fast. Scratch goes under a disk directory, not /tmp, and the run deletes it when it ends (also on a timeout or a kill).

## Out of scope

What the replay measures (its metrics and `diff`).
