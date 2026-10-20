---
id: rig-overseer-2026-10-14-investigate-nvidia-nim-moonshotai-kimi-k3-11-failure-rate-an
project: free-llm
source: rig-overseer
severity: minor
evidence:
  - "Block B: nvidia_nim/moonshotai/kimi-k3 106 req 12 failed usd 0.000000"
  - "Block B: nvidia_nim/openai/gpt-oss-20b 9 req 4 failed usd 0.000000"
  - "ROOMS: 0aae3abd running ... nvidia_nim/moonshotai/kimi-k 2893s refusals 1"
acceptance: Task files exist for both deployments documenting root cause and mitigation, or the deployments are paused/removed from routing.
generated_by: rig-overseer
proposed_on: 2026-10-14
status: rejected
closed_on: 2026-10-18
triage: "Noise. 12 failures in 106 calls (11%) on kimi-k3 and 4 of 9 on gpt-oss-20b are ordinary free-tier rates, which model-health weighs per route (blame, factor) and acts on only past 12 attempts; neither route has rows in health.json of 2026-10-18. The ASK prompt itself says high failure on this fleet is normal weather unless the guard did not react. Long-tail failures are rig-overseer-2026-09-20-investigate-failure-cluster-in-long-tail-deployments (open) (2026-10-18)"
---

# Investigate nvidia_nim/moonshotai/kimi-k3 11% failure rate and nvidia_nim/openai/gpt-oss-20b 44% failure rate

Two deployments in Block B show elevated failure rates (kimi-k3: 12/106, gpt-oss-20b: 4/9) but neither appears in lane health data, probe results, or existing task files. The kimi-k3 deployment is actively used by a running room (0aae3abd) with 1 refusal, suggesting user-facing impact.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-10-14; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Closed 2026-10-18 (triage): normal free-tier weather; duplicate of rig-overseer-2026-09-20-investigate-failure-cluster-in-long-tail-deployments

Noise. 12 failures in 106 calls (11%) on kimi-k3 and 4 of 9 on gpt-oss-20b are ordinary free-tier rates, which model-health weighs per route (blame, factor) and acts on only past 12 attempts; neither route has rows in health.json of 2026-10-18. The ASK prompt itself says high failure on this fleet is normal weather unless the guard did not react. Long-tail failures are rig-overseer-2026-09-20-investigate-failure-cluster-in-long-tail-deployments (open)
