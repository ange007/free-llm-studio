---
id: rig-overseer-2026-09-24-plan-lane-recommended-despite-known-tool-call-latency-on-z-a
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "Lanes: plan ok 16.8s nvidia_nim/z-ai/glm-5.3 tool call"
  - "Lanes: recommended: plan"
acceptance: "The plan lane either moves off z-ai/glm-5.3 or the guard stops recommending it while latency persists"
generated_by: rig-overseer
proposed_on: 2026-09-24
status: rejected
closed_on: 2026-10-18
triage: "Already fixed. guard.json of 2026-10-18: recommended_lane is review (nvidia_nim/stepfun-ai/step-5-preview, 13 live calls, 0 failed), the plan lane is served by gemini/gemini-3.5-flash-lite (probe 46k, tool call ok), and z-ai/glm-5.3 heads no lane; the planner admits heads by measured latency bound and p95 (97301244 (archive: «fix: when no head clears both the quality floor and the latency…»), 82e0b304 (archive: «feat: stable lanes S1 - a narrow fact re-plans narrowly, through one…»), 2561f95b (archive: «docs: kimi-k3 and glm-5.3 re-measured without SDK retries - still too…»), as closed in done/rig-overseer-2026-09-14-diagnose-tool-call-latency-on-nvidia-nim-z-ai-glm-5-3-flash-) (2026-10-18)"
---

# Plan lane recommended despite known tool-call latency on z-ai/glm-5.3

The model-guard recommends the plan lane (shown as 'recommended: plan') which runs on nvidia_nim/z-ai/glm-5.3 with 16.8s latency marked 'tool call'. This model has a known tool-call latency issue under investigation, yet the guard promotes it as the preferred lane.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-24; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

> Seen again on 2026-09-29 - this is pass 1 that has reported the same fault.

> Seen again on 2026-10-05 - this is pass 2 that has reported the same fault.

## Closed 2026-10-18 (triage): already fixed: the plan lane no longer rides z-ai/glm-5.3

Already fixed. guard.json of 2026-10-18: recommended_lane is review (nvidia_nim/stepfun-ai/step-5-preview, 13 live calls, 0 failed), the plan lane is served by gemini/gemini-3.5-flash-lite (probe 46k, tool call ok), and z-ai/glm-5.3 heads no lane; the planner admits heads by measured latency bound and p95 (97301244 (archive: «fix: when no head clears both the quality floor and the latency…»), 82e0b304 (archive: «feat: stable lanes S1 - a narrow fact re-plans narrowly, through one…»), 2561f95b (archive: «docs: kimi-k3 and glm-5.3 re-measured without SDK retries - still too…»), as closed in done/rig-overseer-2026-09-14-diagnose-tool-call-latency-on-nvidia-nim-z-ai-glm-5-3-flash-)
