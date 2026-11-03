---
id: free-llm-2026-11-03-a-provider-can-hold-several-keys
project: free-llm-core
status: proposed
priority: P2
severity: moderate
source: measurement
estimate_h: 8
files: core/lib/identity.py, core/litellm/provider-apply, core/litellm/modelplan/candidates.py, core/litellm/modelplan/writer.py, core/litellm/quota_gate.py, devtools-stacks/rig-core/rigcore/panel/providers.py, tests/test_provider_several_keys_2026_11_03.py
check: rig/slot-test <slot> tests/test_provider_several_keys_2026_11_03.py
evidence:
  - "Hetzner Inference API (owner's screenshot of its docs, 2026-11-03): limits are applied per API key - 10 requests / 60 s, 4 M input and 100 k output tokens / 60 s. The rig's hetzner key serves 9 lanes and quota_gate held it 16 times in 24 h at the 10/min line (`hold HETZNER_INFERENCE_API_KEY * ... a limit per key`); hetzner answered 0 429s in 7 days because the gate holds first."
  - "Every key reader takes only the first entry of a provider's `env` list: core/lib/identity.py:379 `(entry.get('env') or [None])[0]`, core/litellm/provider-apply:995 and :1034; the panel has no field for a second key."
acceptance: "tests/test_provider_several_keys_2026_11_03.py: a provider entry with keys [A, B] gets one deployment per (model, key) in the plan, the quota gate counts and holds each key separately, a room's home spreads across the keys by their free share, the panel's /providers form adds and removes a second key (stored like the first, never printed), and a provider with one key plans exactly as today; fails before the change and passes after it."
---

# A provider can hold several keys

Free limits are often per key (or per project), and our best free coding model sits behind one key at 10 requests a minute shared by 9
lanes (evidence 1). The rig reads only one key per provider (evidence 2). Let a provider hold several keys: a deployment per (model, key),
the existing per-key quota gate, the room-start spread weighting keys by free share, and a panel field to add a key.

Before using it on a provider, read that provider's terms: several keys on one account to raise a limit may be against a fair-usage rule
(hetzner's API is "experimental" and its limit is "to ensure fair usage"). Fits steps S5/S6 of docs/research/2026-11-03-model-selection-plan.md.

## Out of scope

Paid keys; key rotation.
