---
id: rig-model-2026-10-17-a-paced-subscription-hides-its-free-models
project: free-llm
source: operator-audit
severity: major
priority: P1
estimate_h: 0.5
depends_on: []
evidence:
  - "model-plan --apply on LXC 104, 2026-10-17 23:10 EEST: 'opencode-go has a used-up quota window (today's pace: 3 of 3 percent used ...) until 2026-10-18 00:00 UTC - its models are in no lane until then' and 'opencode-go: 37 model(s) left out of every lane'. The 37 include longcat-2.5-preview-free and beam-free."
  - "The registry marks free models in that listing (`adapter.catalog.free_marker: -free`). Direct calls to both free models answered 200 the same evening while the Go usage meter stayed at rolling 0%."
  - "So the purse's daily pace, which exists to spread paid use over the month, also removes models that do not spend the purse."
acceptance: "(1) When a provider is paused for a used-up or paced quota window, models its catalog marks free (by the registry's free_marker, no provider names in code) stay eligible for lanes, unless their own calls are measured to move the meter. (2) A test: a paced provider with one free and one paid model plans the free one and leaves the paid one out. (3) Live: on a paced day, `model-plan --apply` lists the Go free models in at least one lane."
generated_by: operator-audit
triage: "Items 1-2 done by 825a0d54 (archive: «A spent subscription window no longer takes out the models its…») (10-17): registry free_marker keeps free models in a spent or paced window, tests in test_spent_provider_is_in_no_chain and test_quota_gate; live check and meter-moves exception remain (2026-10-18)"
---

The monthly pace of a paid subscription takes its free models out of every lane as well, though they cost the purse nothing.
