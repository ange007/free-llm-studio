---
id: rig-model-2026-10-04-provider-map-s07-cli-endpoints-from-the-registry
project: free-llm-studio
source: measurement
severity: normal
status: proposed
depends_on: [rig-model-2026-10-04-provider-map-s01-one-map-for-the-gates]
evidence:
  - "docs/research/2026-10-04-provider-specific-code-audit.md rows 47, 50-51: eight CLIs carry a basket -> URL/key-env table; oh-model-audit and model-catalog hand-write nim(), google(), mistral(), openrouter_*() list fetchers."
priority: P2
estimate_h: 5
triage: "URL/key tables hand-written: model-probe:100-104, model-score:92-96, nim-triage:30-33, model-setup:114, model-catalog:203-253 (2026-10-13)"
---

# CLI tools take endpoint, key env and base URL from the registry

Slice 7 of 9 (audit section 7).

## What to do
`model-probe:138`, `model-score:104`, `nim-triage:28`, `model-setup:33,102`, `model-bootstrap:44-54` and `model-catalog` each carry a
basket -> URL/env table. `oh-model-audit` and `model-catalog` hand-write per-provider list fetchers that `provider-discover` already
replaces for every `class: openai_compatible` entry. Read `base_of` and `env_of` from `provider_map`; delete the tables and the
hand fetchers. `model-setup`'s `qwen2.5-coder` note reads the measured `tools_ok` verdict from `reliability.json` instead of a model name.

## Acceptance
- `model-probe nim:<id>`, `google:<id>` and `groq:<id>` call the same URLs with the same key env as before (recording opener test).
- A provider added only to the registry works in `model-probe`, `model-score` and `model-setup` with no edit to them.
- `oh-model-audit` lists the same models as `provider-discover` for NIM, Google, Mistral and OpenRouter on a recorded payload.

## Rules for every slice
- Tests run only in the 109/105 slots, never locally. Each slice deploys alone; the replacement deletes what it replaces.
