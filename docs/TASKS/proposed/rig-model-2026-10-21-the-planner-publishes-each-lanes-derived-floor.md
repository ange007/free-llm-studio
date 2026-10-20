---
id: rig-model-2026-10-21-the-planner-publishes-each-lanes-derived-floor
project: free-llm-core
source: measurement
severity: minor
priority: P3
estimate_h: 2
depends_on: []
evidence:
  - "The floor of `code`, `review` and `reasoning` is derived by `modelplan.lane_rules.resolve_lane_rules` on every run (`_state.FLOORS`, `tier[\"min_quality\"]`) and printed only in the planner's report (`model-plan --check` on 2026-10-21: `floor review: derived 57`). `guard.json` `floors` holds the policy-pinned tiers only (`model-guard.floors()` reads `providers.yaml`), so no process outside the planner can read the number the lane admits a head by."
  - "rig-review-2026-10-20-a-weaker-reviewer-approves-alone needs the review lane's floor in the bridge. `independence.review_floor` stands in with the same quantile over the models the gateway serves: 59.9 against the planner's 57 on the live config (2026-10-21)."
acceptance: "The planner writes each lane's effective floor (policy-pinned or derived, with its source sentence) to a store the mirror carries to CT 109 and the panel (`litellm-usage-push`), e.g. `lane-floors.json` beside `guard.json`; `independence.review_floor` reads the review lane's number from it and keeps its own quantile only as the fallback for a gateway whose file is missing or older than a day. A test pins the file's shape and that the reader prefers it."
generated_by: measurement
proposed_on: 2026-10-21
---

# The planner publishes each lane's derived floor

Core change (free-llm-core `modelplan`), then a re-pin. Until then the review lane's floor in the bridge is a stand-in 2-3 points above the planner's own.
