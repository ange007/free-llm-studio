---
id: rig-overseer-2026-10-06-fix-routing-metadata-so-lane-names-do-not-appear-as-deployme
project: free-llm
source: rig-overseer
severity: minor
evidence:
  - "BLOCK B: reasoning 37 req 37 failed usd 0.000000"
  - "LANES: reasoning ok 6.0s nvidia_nim/z-ai/glm-5.3-flash"
acceptance: "The next day's BLOCK B no longer contains a row named 'reasoning' (or any other lane name) in the deployment table."
generated_by: rig-overseer
proposed_on: 2026-10-06
status: rejected
closed_on: 2026-10-18
triage: "Duplicate of rig-model-2026-09-22-the-spend-log-has-four-answers-for-who-served-this-call (open). Re-measured 2026-10-18 on the gateway spend log (24 h, read-only): rows whose model column is a lane alias are all failures (model=review model_group=review failure 4; model=reasoning empty group failure 1; no success row), because a call that never routed is filed under the alias while a success carries the deployment, so an alias row reads 100% failed by construction. The digest's wording is tracked in rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults (2026-10-18)"
---

# Fix routing metadata so lane names do not appear as deployments

Block B lists 'reasoning' as a deployment with 37 requests and 37 failures, but 'reasoning' is a lane name. This conflation corrupts per-deployment metrics and hides the actual model responsible for the failures.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-10-06; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

> Seen again on 2026-10-07 - this is pass 1 that has reported the same fault.

## Closed 2026-10-18 (triage): duplicate of rig-model-2026-09-22-the-spend-log-has-four-answers-for-who-served-this-call

Duplicate of rig-model-2026-09-22-the-spend-log-has-four-answers-for-who-served-this-call (open). Re-measured 2026-10-18 on the gateway spend log (24 h, read-only): rows whose model column is a lane alias are all failures (model=review model_group=review failure 4; model=reasoning empty group failure 1; no success row), because a call that never routed is filed under the alias while a success carries the deployment, so an alias row reads 100% failed by construction. The digest's wording is tracked in rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults
