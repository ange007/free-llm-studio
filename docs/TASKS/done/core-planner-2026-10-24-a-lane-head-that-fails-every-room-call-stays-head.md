---
status: done
closed: 2026-11-03
id: core-planner-2026-10-24-a-lane-head-that-fails-every-room-call-stays-head
project: free-llm-studio
source: review
severity: major
depends_on: []
evidence:
  - "2026-10-24, CT 109 spend of reviewer room 22318976 (second review of 2e79ccc0): head gemini/gemini-3.7-flash 2 calls, both failed; review-fb6 step-5-preview answered 28, review-fb3 Qwen3.8-27B (70.7) answered 27. Reviewer b0d16da0 (ae9e1bc3) was answered almost wholly by Qwen. gemini-3.7-flash heads both the `review` and `plan` lanes."
  - "Effect: three approvals were judged weak by the 70.7 link and went to the owner (fixed on the rig side in 2665fb45: a round answered under the ask is re-asked without that head). The head itself was never demoted."
acceptance: "A lane head whose calls from agent rooms fail (measured share over a window, from the spend/health data the planner already reads) loses the head of its lanes on the next plan, with no provider or model named in code; a test in free-llm-core pins it on a fixture shaped like the evidence. Then the rig's `review_unanswered` re-asks become rare (check the bridge log line 'answered by ..., not by ... that was asked' over a day)."
generated_by: agent
proposed_on: 2026-10-24
priority: P2
estimate_h: 3
---

# A lane head that fails every room call stays the head

The planner keeps gemini-3.7-flash at the head of `review` and `plan` while every call it gets from agent rooms fails, so the chain's
fallback links do the work. For a reviewer this means a weaker model answers than the one picked. Find why the health/rating signal
does not reach the head choice (core planner) and make a head that fails room calls step down from the data.

## Outcome (2026-11-03)

Closed as done, checked against core a848229 (the ref in the core clone; a fetch could not be run from the isolated worktree, and the ref equals the pin).

- The head steps down from the data: `litellm/modelplan/stability.py:248 step_off_failing_head` (a head that answered under half of its recent calls on the lane, `answering.head_failing`, gives way to the first link that may lead and goes behind the working links; no provider or model name in code), called from `modelplan/chain.py:648`; rules in policy `head_failing:`. Test: core `tests/head-failing.py`. Commits named in the triage: 2230fe6, 7bfb9b5, and the timeout leg 909a975, 560cf3a, 7ecaf2b.
- Left: the last acceptance clause is an operating check, not code: the bridge log line 'answered by ..., not by ... that was asked' should be rare over a day. Not measured here; if the re-asks stay frequent, file a new task with the lane and the window.
