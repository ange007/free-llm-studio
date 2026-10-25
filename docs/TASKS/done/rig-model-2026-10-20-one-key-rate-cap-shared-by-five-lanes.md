---
id: rig-model-2026-10-20-one-key-rate-cap-shared-by-five-lanes
project: free-llm
source: operator
severity: major
priority: P1
estimate_h: 3
depends_on: []
evidence:
  - "Measured 2026-10-19 20:54 to 2026-10-20 12:20 UTC (read-only, spend log on 104): the hetzner key (registry rpm 10) served plan 168, strong 104, code 71, reasoning 66, review 5 and arbiter 3 calls. Peak 11 per clock minute (06:16 and 07:29 UTC), 12 per sliding 60 s, 2 minutes at 10 or more. No 429 yet: the margin is nil in the busiest minutes."
  - "The planner prints 'lanes uncapped' for every provider rpm (for example 'cohere: 20 rpm -> by name: none; lanes uncapped'). It applies a provider's rpm to by-name aliases only, so nothing keeps the sum of lane traffic on one key under the key's own limit."
  - "LiteLLM's per-deployment rpm counts each deployment separately, so five deployments on one key, each at rpm 10, can send 50 a minute. A per-deployment cap is not the answer on its own."
acceptance: "(1) Every account with a declared or learned per-key rpm is held under it across all its lanes. Use one account-level counter, for example the quota gate or lane_wait, which already hold accounts, rather than per-deployment rpm. A call that would pass the limit waits briefly or falls to the next link, recorded as a hold with its reason. (2) The planner's text says per account how many lanes share the key and the peak rpm it observed against the limit. (3) A test where five lanes on one 10 rpm key never send more than 10 in a minute. (4) A live read after a day: peak per key at or below its limit, and no 429."
generated_by: operator
proposed_on: 2026-10-20
---

# One key's rate cap is shared by five lanes

The hetzner key allows 10 requests a minute, and five room lanes use it at once. The busiest minute already reached 11. Nothing in the gateway holds the account to its own limit across lanes.
