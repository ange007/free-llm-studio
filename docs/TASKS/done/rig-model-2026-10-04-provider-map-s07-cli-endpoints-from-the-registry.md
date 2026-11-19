---
id: rig-model-2026-10-04-provider-map-s07-cli-endpoints-from-the-registry
status: done
resolved_on: 2026-11-10
severity: critical
priority: P0
project: free-llm-studio
source: measurement
depends_on: [rig-model-2026-10-04-provider-map-s01-one-map-for-the-gates]
evidence:
  - "docs/research/2026-10-04-provider-specific-code-audit.md rows 47, 50-51: eight CLIs carry a basket -> URL/key-env table; oh-model-audit and model-catalog hand-write nim(), google(), mistral(), openrouter_*() list fetchers."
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

## Batch 2026-11-10 (PARTLY)

Done in core: `provider_map.chat_endpoints` / `chat_base` (registry `api_base`, `adapter.openai_base` for a native or local provider, `env_of`) replace
the hand tables of `model-probe`, `model-score` (and its `model-probe --endpoints` subprocess), `nim-triage`; `model-setup` takes the key variable from
`env_of` and checks a key at `adapter.key_check` or `chat_base` + `/models`. `tests/registry-data-one-reader.py` holds the URLs and key variables the
hand tables had (nim, google, mistral, groq, openrouter, a local runtime). Not done: `model-catalog`'s and the rig's `oh-model-audit` hand-written
listing parsers (acceptance 3 needs a recorded payload per provider to compare against `provider-discover`), `model-setup`'s qwen note, and
`model-setup`'s wizard text (labels and day figures stay its own words).

## Batch 2026-11-10, part two (core 5593a65b, installed 71cd4932c)

The listing parsers are gone: a provider's listing is registry data (`adapter.listing`: url, auth `bearer`/`query`/`none`, root, id, strip, context,
methods, `prices: false`; `adapter.catalog` for a plan priced from its own listing), read by `provider_map.listing` / `listing_request` and
`listing_price.listed_items`. `model-catalog` lost nim, openrouter, google, mistral, groq (only the local runtime's lister stays), core `model-audit` and
the rig's `oh-model-audit` lost their parsers and prefix ladders (a configured route's account is `provider_map.basket_of_params`), `provider-discover`
reads the same items. One listing payload per provider was recorded on the gateway (keys never written; core `tests/fixtures/listings`); the new reading
equals the deleted parsers row for row (core `tests/registry-listing.py`, rig `tests/test_oh_model_audit_reads_the_registry_listing.py`); the one
difference found on the way - groq's listing prints its paid tier's prices - is `prices: false`. Still open: `model-setup`'s qwen note and wizard text.

## Outcome, the rest (2026-11-10)

`model-setup` (core): the wizard's services, labels, key variables, limits notes and capacities come from the registry entries the gateway ships (`installed`, access
free_tier / free_tier_topup / local); the priced option is the account a top-up opens. The `qwen2.5-coder` note is the bench's measured `tools_ok` verdict (bench-big,
through `capability_carry.bench_verdict`), no model name. The bench store, not reliability.json, holds that verdict. Slice done.
