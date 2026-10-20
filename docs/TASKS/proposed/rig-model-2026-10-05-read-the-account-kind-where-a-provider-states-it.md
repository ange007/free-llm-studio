---
severity: moderate
priority: P2
estimate_h: 6
triage: "`kinds` learned only from refusals (quota_state.py:543,577); no plan/credits meter for Mistral or NIM (2026-10-13)"
---

# Read the account's allowance kind where a provider states it: Mistral's plan, NIM's credits, Gemini beyond a 429

Follow-up of `rig-model-2026-10-05-a-models-price-comes-from-its-provider-and-the-paid-switch-only-gates-paid-models` (a585b02 (archive: «feat: a model's price comes from its provider, an unpriced model is…»)).

A model whose listing states no price is free only while the ACCOUNT's allowance kind says free. Today that kind comes from two places only: a refusal's own text (`quota-state.json` `kinds`, written by `quota_gate._learn_kind` from the registry's `adapter.kinds` regexes - one entry has them, Google: a quota metric named for the free tier) and the owner's `free_providers`. So a Gemini key moved to a paid tier is noticed only when a free-tier 429 stops appearing - which is silence, not a reading - and Mistral and NIM are `free_providers` entries nobody re-checks.

## To do (each is a registry `adapter` entry, no code change per provider)

1. Mistral: the organisation's plan (Experiment / Scale) - find the endpoint or header that states it, read it with a `quota-watch` meter (`plan` field), and write the kind into the same `kinds` object (a meter-level `kind` mapping: plan name -> `free` | `paid`).
2. NIM: the credit balance of the account (the key's credits are what a "free" NIM account is made of) - a meter with `unit: credits`; the kind is `paid` when the credits are gone and the account is billed.
3. Google beyond refusals: the `free_tier` metric also appears in the response of a successful call's quota headers where the API sends them - measure one call and, if it is there, learn the kind on success too, so the reading is not tied to a limit being hit.
4. `quota-watch --print` shows the kinds; the `/providers` card says "тариф: безкоштовний (з відповіді 429)" per provider when every model of the key reads the same kind.

## Acceptance

For each of the three: the kind is recorded per (key, model) in `quota-state.json` without a refusal; flipping the account in the fixture flips the model's `free` in the next `model-plan --check`, and the lane membership follows; no provider name in code (the b525c8b (archive: «provider_map: one reader of the registry for the gates, the planner…») test). At most 5 probe calls per provider to find each endpoint.
