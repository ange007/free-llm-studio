---
id: rig-overseer-2026-10-10-investigate-ollama-chat-granite4-tiny-h-100-failure-rate-9-9
project: free-llm
source: rig-overseer
severity: minor
evidence:
  - "ollama_chat/granite4:tiny-h 9 req 9 failed usd 0.000000"
acceptance: Deployment is either removed from routing, assigned to a lane with active probing, or a task file explains why its failures are expected and harmless.
generated_by: rig-overseer
proposed_on: 2026-10-10
status: rejected
closed_on: 2026-10-18
triage: "False premise. litellm/config.yaml of 2026-10-18 lists ollama_chat/granite4:tiny-h under code-local, fast-local, agent and snippet-fb5, and health.json and reliability.json both carry it (ollama_chat|granite4:tiny-h), so lanes and probing do see it; 9 failures in a day on a local fallback is under the 12-attempt minimum model-health needs before it acts (2026-10-18)"
---

# Investigate ollama_chat/granite4:tiny-h 100% failure rate (9/9) with no lane or room impact visible

The ollama_chat/granite4:tiny-h deployment failed all 9 requests today, but it does not appear in any lane configuration, and no room shows refusals tied to it. This deployment is silently failing without triggering health checks, lane pauses, or room errors — indicating it is either unused in routing or its failures are not being attributed.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-10-10; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Closed 2026-10-18 (triage): false premise: granite4:tiny-h is in four lanes and tracked

False premise. litellm/config.yaml of 2026-10-18 lists ollama_chat/granite4:tiny-h under code-local, fast-local, agent and snippet-fb5, and health.json and reliability.json both carry it (ollama_chat|granite4:tiny-h), so lanes and probing do see it; 9 failures in a day on a local fallback is under the 12-attempt minimum model-health needs before it acts
