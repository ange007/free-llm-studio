---
id: rig-overseer-2026-10-08-reconcile-code-lane-health-ok-with-code-deployment-100-failu
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "LANES block: code ok 12.4s gemini/gemini-3.5-flash-lite"
  - "BLOCK B: code 26 req 26 failed usd 0.000000"
acceptance: "The 'code' deployment entry in Block B shows 0 failed requests, or the code lane correctly reports a failure state if the ghost deployment is still active."
generated_by: rig-overseer
proposed_on: 2026-10-08
status: rejected
closed_on: 2026-10-18
triage: "Duplicate of rig-model-2026-09-22-the-spend-log-has-four-answers-for-who-served-this-call (open). Re-measured 2026-10-18 on the gateway spend log (24 h, read-only): rows whose model column is a lane alias are all failures (model=review model_group=review failure 4; model=reasoning empty group failure 1; no success row), because a call that never routed is filed under the alias while a success carries the deployment, so an alias row reads 100% failed by construction. The lane itself is healthy by design: model-guard reads the lane's live calls across its whole chain (guard.json: code ok, 85 live calls, 3 failed). The digest's wording is tracked in rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults (2026-10-18)"
---

# Reconcile code lane health (ok) with code deployment 100% failure rate

The Lanes block reports the code lane as 'ok' using gemini/gemini-3.5-flash-lite, but Block B shows a 'code' deployment entry with 26 requests and 26 failures. This contradiction means either the lane is misreporting health or the deployment entry is a stale/ghost route still receiving traffic.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-10-08; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Closed 2026-10-18 (triage): duplicate of rig-model-2026-09-22-the-spend-log-has-four-answers-for-who-served-this-call

Duplicate of rig-model-2026-09-22-the-spend-log-has-four-answers-for-who-served-this-call (open). Re-measured 2026-10-18 on the gateway spend log (24 h, read-only): rows whose model column is a lane alias are all failures (model=review model_group=review failure 4; model=reasoning empty group failure 1; no success row), because a call that never routed is filed under the alias while a success carries the deployment, so an alias row reads 100% failed by construction. The lane itself is healthy by design: model-guard reads the lane's live calls across its whole chain (guard.json: code ok, 85 live calls, 3 failed). The digest's wording is tracked in rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults
