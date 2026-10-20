---
id: rig-overseer-2026-10-08-investigate-deepseek-v4-1-flash-84-failure-rate-on-nvidia-ni
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "BLOCK B: nvidia_nim/deepseek-ai/deepseek-v4.1-flash 31 req 26 failed usd 0.000000"
  - "LANES block: paused: no"
acceptance: A task file exists for deepseek-v4.1-flash failure investigation or the deployment is paused/removed from lanes.
generated_by: rig-overseer
proposed_on: 2026-10-08
status: rejected
closed_on: 2026-10-18
triage: "The guard did react. health.json of 2026-10-18: nim|deepseek-v4.1-flash 0 of 11 ok in 24 h, all broken, blame_lower 0.741, factor 0.5, rests_today 4; the model is only a fallback link (review-fb7, reasoning-fb6 in litellm/config.yaml). Remaining question (a long-tail route that fails) is rig-overseer-2026-09-20-investigate-failure-cluster-in-long-tail-deployments (open) (2026-10-18)"
---

# Investigate deepseek-v4.1-flash 84% failure rate on nvidia_nim

nvidia_nim/deepseek-ai/deepseek-v4.1-flash failed 26 of 31 requests today (84%) but no lane pause, probe failure, or task file was created. The guard did not react to this deployment's collapse.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-10-08; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Closed 2026-10-18 (triage): the guard did react; duplicate of rig-overseer-2026-09-20-investigate-failure-cluster-in-long-tail-deployments

The guard did react. health.json of 2026-10-18: nim|deepseek-v4.1-flash 0 of 11 ok in 24 h, all broken, blame_lower 0.741, factor 0.5, rests_today 4; the model is only a fallback link (review-fb7, reasoning-fb6 in litellm/config.yaml). Remaining question (a long-tail route that fails) is rig-overseer-2026-09-20-investigate-failure-cluster-in-long-tail-deployments (open)
