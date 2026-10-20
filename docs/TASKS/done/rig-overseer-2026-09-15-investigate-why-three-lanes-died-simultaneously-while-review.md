---
id: rig-overseer-2026-09-15-investigate-why-three-lanes-died-simultaneously-while-review
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "LANES: code dead 75.1s timed out, plan dead 75.1s timed out, reasoning dead 63.9s connection closed, review ok 4.3s"
  - "open task rig-model-63-a-lane-with-no-budget-waits-its-turn-instead-of-r 19h 30m ago"
acceptance: "All four lanes report ok in model-guard with latency under threshold, or a root-cause task is open with a fix in progress."
generated_by: rig-overseer
proposed_on: 2026-09-15
---

# Investigate why three lanes died simultaneously while review lane survives

Code, plan, and reasoning lanes all show dead with timeouts/connection errors on different models (openai/hy4-preview, nvidia_nim/z-ai/glm-5.3-flash x2). Only review lane is usable. An open task from 19 h ago (rig-model-63) already flagged a lane-budget wait issue; the failure has now broadened to three lanes, suggesting the root cause was not contained.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-15; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Closed 2026-10-11 - obsolete: the lanes and deployments it names no longer exist as described

A one-night digest of 2026-09-15 (code, plan and reasoning 'dead' on openai/hy4-preview and nvidia_nim/z-ai/glm-5.3-flash, 75 s timeouts). Checked 2026-10-11: the gateway's lanes are rebuilt around measured heads (gateway_lanes: code/review/reasoning/plan headed by nvidia_nim/nvidia/nemotron-3-super-120b-a12b and z-ai/glm-5.3, none of the named deployments); /etc/litellm/guard.json on 104 lists usable_lanes code, review, reasoning, plan with no dead verdict (a timeout on a head seen answering is 'slow', not 'dead', since 2fa9bc56 (archive: «fix: a guard probe that times out on a head seen answering is slow…»)); the root cause class it asked about (lane-wide failure from one saturated provider) is tracked by the open lane-latency and chain-wall-clock tasks.
