---
id: rig-panel-2026-10-04-provider-map-s09-adapter-visible-in-the-panel
severity: critical
priority: P0
project: free-llm-studio
source: measurement
status: proposed
depends_on: [rig-model-2026-10-04-provider-map-s01-one-map-for-the-gates, rig-panel-2026-10-04-settings-s01-one-registry-and-one-store]
evidence:
  - "docs/research/2026-10-04-provider-specific-code-audit.md row 41 and section 5: rigcore/gateway.py:53 guesses paid from the prefix (openrouter/ without :free, or mistral/), which is wrong for the free Mistral key; adapter keys must be visible in the panel."
estimate_h: 2.5
triage: "rigcore/gateway.py:53 still guesses paid from `openrouter/`/`mistral/` prefix (policy violation); providers.html has no adapter chips (2026-10-13)"
---

# The adapter table is visible on /providers; the gateway's paid guess goes

Slice 9 of 9 (audit section 7). Editing the adapter is the settings registry's job (`rig-panel-2026-10-04-settings-s01`); this slice
is display only and does not duplicate it.

## What to do
1. `rigcore/gateway.py:53` replaces its prefix guess with the deployment's own price from `model/info` and the policy's `paid:` map.
2. `/providers` shows each entry's adapter keys (`headers`, `body`, `quota`, `reset`, `signin`) as chips with the reason string; the
   page dictionary words them in Ukrainian and English.

## Acceptance
- The lane list marks Mistral free when the policy says so and a priced deployment paid, with no prefix test (unit test from a live-shaped `model/info`).
- The live adapter entries (opencode, mistral, openrouter) render as chips with their reasons; an entry with no adapter shows none.

## Rules for every slice
- Tests run only in the 109/105 slots, never locally. Each slice deploys alone; the replacement deletes what it replaces.

## Outcome (2026-11-10)

1. `rigcore/gateway.py` has no prefix guess left: `litellm_tiers` reads each deployment's `model_info.price_class` (`ladder.deployment_class`).
2. `/providers` shows each entry's adapter keys as chips in the card's details (`provider_state.adapter_chips`, carried as `row.adapter`): the
   reason is the key's `<key>_source`, else its own `why`/`source`/`note`, else a short form of its value; the page words every live key in
   Ukrainian and English (`ad_<key>`); an entry with no adapter shows none (tests/test_providers_adapter_chips_2026_11_10.py).
