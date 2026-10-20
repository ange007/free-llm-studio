---
id: rig-overseer-2026-10-12-investigate-deepseek-v4-1-flash-100-failure-rate-on-nvidia-n
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "nvidia_nim/deepseek-ai/deepseek-v4.1-flash 82 req 82 failed usd 0.000000"
acceptance: "The failure rate for nvidia_nim/deepseek-ai/deepseek-v4.1-flash drops below 5% over a 10-minute period as measured by lane probes or deployment-level metrics."
generated_by: rig-overseer
proposed_on: 2026-10-12
status: rejected
closed_on: 2026-10-18
triage: "The guard did react (health.json of 2026-10-18: 0 of 11 ok, factor 0.5, rests_today 4; fallback link only, review-fb7 and reasoning-fb6). Same fault as rig-overseer-2026-10-08-investigate-deepseek-v4-1-flash-84-failure-rate-on-nvidia-ni and rig-overseer-2026-09-20-investigate-failure-cluster-in-long-tail-deployments (open), filed twice with different titles (2026-10-18)"
---

# Investigate deepseek-v4.1-flash 100% failure rate on nvidia_nim

The nvidia_nim/deepseek-ai/deepseek-v4.1-flash deployment had 82 requests and 82 failures (100% failure rate) with zero cost, indicating a persistent issue not triggering lane health alerts or fallback mechanisms, despite the model being actively routed.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-10-12; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Closed 2026-10-18 (triage): the guard did react; duplicate of rig-overseer-2026-09-20-investigate-failure-cluster-in-long-tail-deployments

The guard did react (health.json of 2026-10-18: 0 of 11 ok, factor 0.5, rests_today 4; fallback link only, review-fb7 and reasoning-fb6). Same fault as rig-overseer-2026-10-08-investigate-deepseek-v4-1-flash-84-failure-rate-on-nvidia-ni and rig-overseer-2026-09-20-investigate-failure-cluster-in-long-tail-deployments (open), filed twice with different titles
