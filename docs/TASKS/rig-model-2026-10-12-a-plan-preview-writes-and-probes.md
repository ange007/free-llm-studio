---
id: rig-model-2026-10-12-a-plan-preview-writes-and-probes
project: free-llm-studio
source: measurement
severity: important
depends_on: []
evidence:
  - "docs/research/2026-10-12-model-plan-split-design.md: a bare `model-plan --apply` (documented as 'build the proposal into config.yaml.proposed and show the difference') also writes model-limits.json and can make live probe calls."
  - "docs/research/2026-10-12-why-one-provider-heads-every-lane.md: direct probes burnt 622 of openrouter-free's 1000 daily requests on 2026-10-11 - probes spend the quota rooms need."
acceptance: "(1) --apply without --write writes nothing outside config.yaml.proposed and calls no model unless --verify is given (test); (2) probe calls per provider per day are capped by a setting as a share of the provider's declared daily band, and the planner reuses spend-log evidence before probing; measured: probe share of openrouter-free's daily band under the cap for 3 days."
generated_by: operator
priority: P1
estimate_h: 2
triage: "Preview asks no model and stores no verdict (a0f38a53 (archive: «model-plan: a preview asks no model and persists no verdict»), test_a_plan_preview_asks_no_model_and_writes_no_store); probe cap is a fixed 5/day (plan_limits.PROBES_PER_DAY), not a band-share setting; no 3-day measure (2026-10-18)"
---

# A plan preview writes and probes, and probes spend the rooms' quota

## Audit 2026-10-26 (PARTLY)

Met: acceptance 1 (a0f38a53, test_a_plan_preview_asks_no_model_and_writes_no_store). Remains: acceptance 2 - the probe cap is a fixed 5/day (plan_limits.PROBES_PER_DAY), not a share of the provider's daily band, and no 3-day measure.
