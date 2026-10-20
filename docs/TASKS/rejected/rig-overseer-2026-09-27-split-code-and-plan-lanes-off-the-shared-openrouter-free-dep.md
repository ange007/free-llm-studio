---
id: rig-overseer-2026-09-27-split-code-and-plan-lanes-off-the-shared-openrouter-free-dep
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "LANES: code ok 13.0s openrouter/openrouter/free 225 live calls"
  - "LANES: plan ok 26.7s openrouter/openrouter/free 8 live calls"
  - "ROUTES: 26 answering, 0 resting"
acceptance: "Code and plan lanes each have at least one dedicated deployment that is not shared with the other lane."
generated_by: rig-overseer
proposed_on: 2026-09-27
status: rejected
closed_on: 2026-10-18
triage: "Already as wanted. litellm/config.yaml of 2026-10-18: openrouter/openrouter/free is a member only of strong, strong-fb5, bulk-fb6, review-fb2 and reasoning-fb6, not of code or plan; code is served by openrouter/cohere/north-mini-code:free and nvidia_nim/nvidia/nemotron-3-super-120b-a12b, plan by gemini/gemini-3.5-flash-lite and the same north-mini, so each lane has a deployment the other does not (the acceptance sentence holds). See done/rig-model-2026-09-30-last-chance-on-openrouter-takes-its-free-band-off-every-lane and done/rig-model-2026-10-05-openrouter-is-one-provider-with-one-key (2026-10-18)"
---

# Split code and plan lanes off the shared openrouter/free deployment

Both code and plan lanes depend on the same free-tier deployment (openrouter/free) with 225 and 8 live calls respectively; a single quota exhaustion or outage kills both lanes at once.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-27; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

> Seen again on 2026-10-02 - this is pass 1 that has reported the same fault.

## Closed 2026-10-18 (triage): already true: no lane head is openrouter/free

Already as wanted. litellm/config.yaml of 2026-10-18: openrouter/openrouter/free is a member only of strong, strong-fb5, bulk-fb6, review-fb2 and reasoning-fb6, not of code or plan; code is served by openrouter/cohere/north-mini-code:free and nvidia_nim/nvidia/nemotron-3-super-120b-a12b, plan by gemini/gemini-3.5-flash-lite and the same north-mini, so each lane has a deployment the other does not (the acceptance sentence holds). See done/rig-model-2026-09-30-last-chance-on-openrouter-takes-its-free-band-off-every-lane and done/rig-model-2026-10-05-openrouter-is-one-provider-with-one-key
