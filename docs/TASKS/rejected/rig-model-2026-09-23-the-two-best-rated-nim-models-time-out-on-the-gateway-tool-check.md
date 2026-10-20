---
id: rig-model-2026-09-23-the-two-best-rated-nim-models-time-out-on-the-gateway-tool-check
project: free-llm
source: measurement
severity: minor
depends_on: []
evidence:
  - "`model-context-bench --tools-only nim:z-ai/glm-5.3` on LXC 104, 2026-09-23: gateway `None timed out via
    proxy:code-fb3` (90 s), direct `True 3/3 via direct:nim`."
  - "`model-context-bench --tools-only nim:deepseek-ai/deepseek-v4.1-flash`: gateway `None timed out via
    proxy:code-fb5`, direct `None The read operation timed out`."
  - "Both carry `tools_ok_guard: true` (model-guard at 46k on a lane alias) and the highest ratings on
    the agent lanes (glm-5.3 agentic 82.2, deepseek-v4.1-flash reasoning 78.5). `model-plan` scores their
    speed 0%. Without a gateway verdict they are `tool call not measured through the gateway`, lead
    penalty 12, so they can only be fallbacks. The audit that morning had deepseek-v4.1-flash heading
    code, plan and reasoning."
acceptance: "Either both routes carry a gateway tool verdict from a run whose timeout is at least the
  lane's real step budget, or the record says why they cannot (the step itself is too slow for the lane),
  and `model-plan --verify` prints that reason."
generated_by: measurement
proposed_on: 2026-09-23
---

# The two best-rated nim models time out on the gateway tool check

The direct call to glm-5.3 answers the tool fixture 3 times out of 3. Through the gateway it times out
at 90 s. Find out which is the case: the gateway path (deployment `timeout: 120`, the hooks) makes these
calls slower, or NIM was slow this afternoon. If they really need more than 90 s per tool call, they are
unfit to lead whatever the verdict says (`max_step_seconds: 45` on plan), and the record should say so.
If not, a verdict at a longer timeout would let the strongest-rated models back into contention for a
head.

## Closed 2026-10-13 (triage): obsolete

Reason: Single afternoon timeout of two named models; transient; head_gaps/audition mechanisms cover it

Replaced by / see: rig-model-2026-09-23-only-two-providers-can-lead-an-agent-lane.md
