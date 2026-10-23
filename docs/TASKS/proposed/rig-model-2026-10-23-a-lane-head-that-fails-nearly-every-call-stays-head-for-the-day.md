---
id: rig-model-2026-10-23-a-lane-head-that-fails-nearly-every-call-stays-head-for-the-day
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "Gateway usage of 2026-10-23 (day rows, LXC 104 at 11:52 UTC): alias condense served by nvidia_nim/stepfun-ai/step-5-preview - 37 calls, 36 failed, every failure `litellm.Timeout ... timeout value=120.0`; its fallback condense-fb3 (openrouter/cohere/north-mini-code:free) served 116 calls with 0 failures"
  - "Same day: alias strong served by nvidia_nim/z-ai/glm-5.3 - 28 calls, 27 failed, while it was the head"
  - "litellm journal, last 24 h: 864 lines `chain_deadline: 240 s of this request's 240 s spent ... not opening condense-fbN` - a condensation that spends 120 s on the dead head has too little of its 240 s left for a slow fallback and fails whole"
  - "core/litellm/modelplan/ordering.py:95-109 `head_blocked` keeps a head out only for latency (`over_lane_bound`), late routes, unusable size, paid or unfit; a head's share of failed calls is not among the reasons"
  - "Related, not the same: docs/TASKS/proposed/rig-model-2026-10-21-a-lane-that-times-out-moves-to-its-next-link.md moves one ROOM off a head after two timeouts; the condense lane is used by every room's condenser and the head stays for all of them"
acceptance: "tests/test_lane_head_defects.py::test_a_head_that_failed_most_of_its_recent_calls_does_not_lead fails before the change and passes after it (a head with 36 failures in its last 37 calls on the lane is not chosen as head when another link has answered; a head with 2 failures in 37 still is), and the rest of tests/test_lane_head_defects.py stays green."
check: "python3 -m pytest -q tests/test_lane_head_defects.py"
generated_by: agent
proposed_on: 2026-10-23
estimate_h: 4
files: core/litellm/modelplan/ordering.py, tests/test_lane_head_defects.py
---

# A lane head that fails nearly every call does not stay head for the day

The planner chose `step-5-preview` as head of the condense lane and kept it there while 36 of its 37 calls timed out (evidence 1);
every condensation waited 120 s on it before reaching a fallback that answers every time, and many ran out of their chain's 240 s
(evidence 3). The strong lane had the same with glm-5.3 (evidence 2). The head rule looks at latency and refusals, not at the share
of a head's calls that failed (evidence 4).

## What changes

The planner is core code: per docs/OPERATOR.md ("The core/rig split"), make the change in `free-llm-core` first, then re-pin this rig.

1. `tests/test_lane_head_defects.py`: add the test in the acceptance, built from usage rows like evidence 1 (one head, its failed and total
   calls; one fallback with answers).
2. `core/litellm/modelplan/ordering.py` `head_blocked` (or the evidence reader it calls): a head is blocked from leading when, over its
   recent calls on that lane (at least `LATENCY_MIN_CALLS`), the failed share is above a policy value (`head_fail_share_max`, default 0.5,
   read from the lane policy, not a literal per provider or model), and another link of the lane has answered in the same window.
3. The rule is universal: no provider or model name in the code.

## How to verify

`python3 -m pytest -q tests/test_lane_head_defects.py` in a CT 109 slot, in the core worktree and again after the re-pin.

## Out of scope

The per-room cool-down (its own task, evidence 5), the chain deadline, the condenser's prompt, the NIM key's rate cap.
