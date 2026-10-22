---
id: rig-bridge-2026-10-22-the-bridge-reads-a-lane-as-paid-from-provider-names
project: free-llm
source: operator
severity: major
priority: P1
estimate_h: 2
depends_on: []
evidence:
  - "`devtools-stacks/rig-core/rigcore/gateway.py` `litellm_tiers` (~line 59): `paid = (model.startswith(\"openrouter/\") and \":free\" not in model) or model.startswith(\"mistral/\")` - the bridge decides whether a lane costs money from two provider names written in code. Every other paid provider (vercel, zen, deepinfra, novita, a subscription purse) reads as free here."
  - "Callers rely on it for money decisions: `heir_lane` (a paid lane is never inherited), the 2026-10-22 ladder work (the plan call and the second free attempt must refuse a paid lane), the panel's lane views."
  - "The gateway already knows: the planner writes the price per deployment (cost fields, `model_info.free` on vendor-free rows since core 55da6f7) and core `lib/identity.py` has `price_class`."
acceptance: "(1) `litellm_tiers` reads a deployment's price class from what the planner wrote (`model_info.free` / a `price_class` the writer stamps, or `identity.price_class` over the row), never from a provider name; unknown counts as paid. (2) A test with a priced row of a provider never named in code reads as paid, and a free row as free. (3) No provider name in rigcore (`test_provider_names_are_not_in_code`)."
generated_by: operator
proposed_on: 2026-10-22
---

# The bridge reads a lane as paid from provider names

`litellm_tiers` decides "paid" by two provider prefixes in code. Any other priced provider looks free to the bridge, and the money rules of the
ladder (no paid lane inherited, the plan call and the second attempt on free lanes only) lean on that answer.
