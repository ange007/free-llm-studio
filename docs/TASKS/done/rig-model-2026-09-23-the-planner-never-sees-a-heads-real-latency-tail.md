---
id: rig-model-2026-09-23-the-planner-never-sees-a-heads-real-latency-tail
project: free-llm
source: measurement
severity: minor
depends_on: []
evidence:
  - "LiteLLM_SpendLogs, 3 days to 2026-09-23 18:40 EEST, grouped by deployment: `nvidia_nim/deepseek-ai/
    deepseek-v4.1-flash` 1033 calls, p50 49.2 s, p95 192.4 s, 445 over 60 s. That route headed code, plan
    and reasoning in the morning audit, and after the re-plan it is still `plan-fb1` and the standby
    inside the `plan` group. `openrouter/openrouter/free` has 194 calls, p50 8.7 s and p95 119.1 s, and now
    heads plan and reasoning."
  - "`model-plan` scores speed from the 30k bench (`big_latency`: openrouter/free 4.7 s) or a two-token
    probe (1.1 s). The spend log's distribution for the route it is about to make a head is never read.
    `reliability_of()` reads failures from the same log, but not durations."
acceptance: "`model-plan --verify` shows each agent head's measured p50/p95 from the spend log, and a
  route whose p95 exceeds the lane's step budget (`max_step_seconds`, else `tail_step_seconds`) does not
  lead or take the `-fb1`/standby slot while a route within budget passes every other condition."
generated_by: measurement
proposed_on: 2026-09-23
---

# The planner never sees a head's real latency tail

The planner already reads failures from the spend log, and it can read durations the same way. Two
agent-lane routes answer most requests and still spend a large share of their time over a minute: a
room pays that on every step. The rate the planner uses to judge them comes from a single 30k request
or a two-token probe.

## Closed 2026-10-13 (triage): done

Evidence: latency_plan.py:54,328; modelplan/evidence.py:187 `slow_tail`/`head_p95_limit`; marked.py:239; c315256f (archive: «fix: a link's timeout follows its own p90, so a fast link that hangs…»), 30da1f02 (archive: «fix: the hang timeout is per (lane, deployment), never applies to…»)
