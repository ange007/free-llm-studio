---
id: rig-overseer-2026-09-14-diagnose-tool-call-latency-on-nvidia-nim-z-ai-glm-5-3-flash-
project: free-llm
source: rig-overseer
severity: minor
evidence:
  - "code slow 73.8s nvidia_nim/z-ai/glm-5.3-flash tool call"
  - "reasoning slow 57.8s nvidia_nim/z-ai/glm-5.3-flash tool call"
  - "review slow 72.1s nvidia_nim/z-ai/glm-5.3-flash tool call"
acceptance: "A task file records the root cause (deployment config, model-side tool timeout, or proxy overhead) and a mitigation is deployed or the deployment is paused for tool-call lanes."
generated_by: rig-overseer
proposed_on: 2026-09-14
---

# Diagnose tool-call latency on nvidia_nim/z-ai/glm-5.3-flash across code, reasoning, review lanes

Three lanes simultaneously report 'slow' (57–74s) on the same deployment with 'tool call' noted, while the plan lane on a different deployment is fast (1.3s). This isolates the regression to tool-call handling on this specific deployment.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-14; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Closed 2026-10-11 - obsolete: a one-day digest observation of a deployment that no longer leads those lanes

The draft saw code, reasoning and review all slow (57-74 s) on nvidia_nim/z-ai/glm-5.3-flash on 2026-09-14. Checked 2026-10-11: glm-5.3-flash is only a fallback link (code-fb3, review-fb1, reasoning-fb1, plan-paid) behind nemotron-3-super and z-ai/glm-5.3; the planner admits heads by measured latency bound and p95 (97301244 (archive: «fix: when no head clears both the quality floor and the latency…»), 82e0b304 (archive: «feat: stable lanes S1 - a narrow fact re-plans narrowly, through one…») and the stable-lanes work) and 2561f95b (archive: «docs: kimi-k3 and glm-5.3 re-measured without SDK retries - still too…») re-measured glm-5.3/kimi-k3 on NIM without SDK retries and recorded the result. No separate root-cause file is owed for the old head.
