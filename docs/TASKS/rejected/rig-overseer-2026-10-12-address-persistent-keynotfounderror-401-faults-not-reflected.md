---
id: rig-overseer-2026-10-12-address-persistent-keynotfounderror-401-faults-not-reflected
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "KeyNotFoundError 401 202"
  - "LANES: code ok 18.1s ... 34 live calls, 0 failed"
  - "230daebb running ... refusals 9"
acceptance: "Lane health probes or room refusal counts begin to reflect authentication failures (KeyNotFoundError 401) when they occur, so that failed routing due to missing keys triggers lane pausing or retry logic."
generated_by: rig-overseer
proposed_on: 2026-10-12
status: rejected
closed_on: 2026-10-18
triage: "Duplicate. A KeyNotFoundError 401 is a revoked virtual key used by a client; the cause is traced in done/rig-overseer-2026-09-14-investigate-authentication-failures-dominating-proxy-faults and done/overseer-opus-2026-09-13-the-401s-are-the-panels-own-key-blob-not-a-deployment-credential, the live source is the open proposed/rig-canvas-2026-10-03-a-finished-conversation-keeps-a-revoked-key-and-every-load-asks-the-gateway-with-it. model-health counts these as client_fault and charges no lane (docstring: 'ours: a malformed header, a missing key'), so lanes showing 0 failed is the design. health.json of 2026-10-18 shows KeyNotFoundError 401 at 1 in 24 h (202 on 10-12 is not reproducible) (2026-10-18)"
---

# Address persistent KeyNotFoundError 401 faults not reflected in lane or room metrics

202 KeyNotFoundError 401 faults occurred today (234 total faults), yet lanes show 0 failed live calls and rooms show refusal counts unrelated to authentication (e.g., 9, 9, 3, 4, 1), indicating the proxy is failing to route requests due to missing keys but this is not surfacing in health metrics used for lane decisions or retries.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-10-12; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Closed 2026-10-18 (triage): duplicate: KeyNotFoundError 401 is a known client fault, charged to nobody's health by design

Duplicate. A KeyNotFoundError 401 is a revoked virtual key used by a client; the cause is traced in done/rig-overseer-2026-09-14-investigate-authentication-failures-dominating-proxy-faults and done/overseer-opus-2026-09-13-the-401s-are-the-panels-own-key-blob-not-a-deployment-credential, the live source is the open proposed/rig-canvas-2026-10-03-a-finished-conversation-keeps-a-revoked-key-and-every-load-asks-the-gateway-with-it. model-health counts these as client_fault and charges no lane (docstring: 'ours: a malformed header, a missing key'), so lanes showing 0 failed is the design. health.json of 2026-10-18 shows KeyNotFoundError 401 at 1 in 24 h (202 on 10-12 is not reproducible)
