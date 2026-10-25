---
id: rig-model-2026-09-23-the-measured-agentic-scale-tops-out-under-the-floor-model-guard-sets
project: free-llm-studio
source: measurement
severity: minor
depends_on: []
evidence:
  - "providers.yaml, 2026-09-23: `min_quality: 60` on code, review and reasoning, with the comment `auto:
    model-guard on 2026-09-23: the lanes answered at 55; trying 60 again`. `quality_relief: 10` gives a
    free model 50."
  - "`measured_agentic()` is capped at 50, and its docstring says why: 'enough for a tier's threshold (55
    minus the 10-point relief)'. At 60 that no longer holds. Live values: openrouter/free 40.7,
    nex-n2.5-pro:free 40.7, nemotron-3-super 39.1 (nim), nex-n2.5-mini:free 44.0. Every one of them has
    tools 1.0 through the gateway and passes at 30k."
  - "Before rig/.agent-lanes-survive-one-provider.py, those models were eligible only while their tool
    call was unmeasured (the `have is None` / 'proven at our size' branch of `eligible()`). Once
    measured, they fell below the floor. That patch applies the same 'proven at our size, floor <= 60'
    rule to both branches. The scale and the floor are unchanged."
acceptance: "One documented statement of what a measured-only model needs to clear the agent floor, and
  both `eligible()` and `model-guard`'s floor automation follow it. A model with a gateway tool verdict
  can never be less eligible than the same model without one."
generated_by: measurement
proposed_on: 2026-09-23
priority: P2
estimate_h: 2
triage: "`measured_agentic()` modelplan/scoring.py:60 ceiling 70; owner decision on floor open (cap value unverified) (2026-10-13)"
---

# The measured agentic scale tops out under the floor model-guard sets

`model-guard` moves the agent floor between 55 and 60 on its own, but `measured_agentic()` was
calibrated against 55. The patch above keeps measured models in the lanes at 60 by the rule that
already admitted them unmeasured. It does not settle which number is right. Two options: tie the
measured cap to the floor the guard is trying, or have the guard's floor apply to published ratings
only. The owner should choose. Note also that `clears_strict_floor` still ranks these relieved models
after strict ones, and they lead only because no strict candidate has a gateway tool verdict (see
rig-model-2026-09-23-the-two-best-rated-nim-models-time-out-on-the-gateway-tool-check).
