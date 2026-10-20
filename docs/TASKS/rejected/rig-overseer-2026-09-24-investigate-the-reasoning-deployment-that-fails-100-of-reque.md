---
id: rig-overseer-2026-09-24-investigate-the-reasoning-deployment-that-fails-100-of-reque
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "Block B: reasoning 811 req 811 failed usd 0.000000"
  - "Lanes: reasoning ok 5.9s nvidia_nim/nvidia/nemotron-3-super-120b-a12b"
acceptance: "The 'reasoning' deployment either routes to a working model or is removed from the gateway"
generated_by: rig-overseer
proposed_on: 2026-09-24
status: rejected
closed_on: 2026-10-18
triage: "Duplicate of rig-model-2026-09-22-the-spend-log-has-four-answers-for-who-served-this-call (open). Re-measured 2026-10-18 on the gateway spend log (24 h, read-only): rows whose model column is a lane alias are all failures (model=review model_group=review failure 4; model=reasoning empty group failure 1; no success row), because a call that never routed is filed under the alias while a success carries the deployment, so an alias row reads 100% failed by construction. The digest's wording is tracked in rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults (2026-10-18)"
---

# Investigate the 'reasoning' deployment that fails 100% of requests

A deployment named 'reasoning' appears in the gateway's daily activity with 811 requests and 811 failures (100% failure rate), yet the reasoning lane is healthy on nemotron-3-super-120b-a12b. This deployment is receiving significant traffic but never succeeds, indicating a misrouted or orphaned configuration.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-24; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

> Seen again on 2026-10-04 - this is pass 1 that has reported the same fault.

> Seen again on 2026-10-10 - this is pass 2 that has reported the same fault.

## Closed 2026-10-18 (triage): duplicate of rig-model-2026-09-22-the-spend-log-has-four-answers-for-who-served-this-call

Duplicate of rig-model-2026-09-22-the-spend-log-has-four-answers-for-who-served-this-call (open). Re-measured 2026-10-18 on the gateway spend log (24 h, read-only): rows whose model column is a lane alias are all failures (model=review model_group=review failure 4; model=reasoning empty group failure 1; no success row), because a call that never routed is filed under the alias while a success carries the deployment, so an alias row reads 100% failed by construction. The digest's wording is tracked in rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults
