---
id: free-llm-core-2026-11-10-a-dead-head-of-a-seldom-asked-lane-stays-marked-failing
project: free-llm-core
status: done
resolved_on: 2026-11-10
outcome: "d1bc4ba: with fewer than streak calls in the hour, failing_marks reads the lane last streak calls over head_failing.streak_hours (24 h, settings.HEAD_FAILING_STREAK_HOURS); all failed keeps or sets the mark past max_age (setting needs one call in the hour: old calls alone mark nothing). The provider off-until-a-key rule is already one rule (the key held, modelplan.stores.keys_held; the live .env holds the ORCAROUTER key), nothing to merge."
source: measurement
severity: major
estimate_h: 2
files: litellm/latency_plan.py, litellm/modelplan/answering.py, litellm/modelplan/settings.py, tests/seldom-lane-dead-head.py
check: python3 tests/seldom-lane-dead-head.py
evidence:
  - "reliability.json _daily.deployments[openai/tencent/hy3-free]: 2026-11-06 [8 calls, 0 answered], 2026-11-08 [6, 0]; the config written 2026-11-10 01:38 heads lane lead with it. latency_plan.failing_verdict let a mark go at max_age (6 h) when the hour held fewer than streak (2) calls; lead gets 2-8 calls a day."
acceptance: "0 answered of the last 2 calls over 10 h keeps a standing mark past max_age; one answered call lets it go; tests/head-failing.py and tests/failing-head-hold.py stay green."
---

# A dead head of a seldom-asked lane stays marked failing

The streak leg needs streak calls inside one hour; a lane asked a few times a day never has them, so its dead head was released every max_age. The last streak calls over a day are now read when the hour is thin.
