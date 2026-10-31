---
id: free-llm-2026-11-01-opencode-zen-free-models-answer-only-inside-the-opencode-app
project: free-llm
status: proposed
priority: P3
severity: minor
source: measurement
estimate_h: 2
files: litellm/providers-registry.json, tests/zen-free-marker.py
check: python3 tests/zen-free-marker.py
evidence:
  - "litellm/providers-registry.json: the opencode_zen entry's adapter.catalog.free_marker is \"-free\", so every model whose id ends in -free is catalogued free=True, price 0 (the gateway's model-catalog.json on 2026-11-01 holds 11 such opencode-zen rows, among them ling-3.1-flash-free, agentic 81.7, and mimo-v2.6-flash-free, 75.9)"
  - "Direct probe 2026-11-01 from the gateway host, POST https://opencode.ai/zen/v1/chat/completions with an OpenCode account key, max_tokens 20: ling-3.1-flash-free -> HTTP 400 'Upstream request failed: Model is unavailable.'; mimo-v2.6-flash-free -> HTTP 429 FreeUsageLimitError 'Free usage limit reached. Free models work in OpenCode (https://opencode.ai); subscribe to OpenCode Go to keep going'"
  - "The planner leaves Zen out today only because the account is metered and paid use is off (model-plan --check: '[!] opencode: the registry says it bills per use and paid use is off for it'); once a Zen key is added, the -free rows would be planned as free routes that refuse every call"
acceptance: "A new script test tests/zen-free-marker.py asserts that the opencode_zen registry entry no longer makes its -free models free over the API (they are recorded as usable only inside the OpenCode app, and the catalogue builder writes them free=False); it fails before the change and passes after it, and tests/identity-corpus.py stays green."
---

# OpenCode Zen's -free models are not free through the API

OpenCode Zen names some models with a -free suffix and prices them at zero, and the registry turns that suffix into free=True
(evidence 1). Through the API those models refuse: one is unavailable, the other says free models work only inside the OpenCode app
(evidence 2). Nothing plans them today only by accident (evidence 3).

## What changes

1. `tests/zen-free-marker.py` (new): load `litellm/providers-registry.json`, find the entry `opencode_zen`, assert its catalogue adapter
   does not make API rows free by the `-free` suffix (or marks them app-only), and that a catalogue row built from it is free=False.
2. `litellm/providers-registry.json`, entry `opencode_zen`: drop `free_marker`, or keep it with an app-only note the catalogue builder
   honours; write in `limits.source` what the 2026-11-01 probe answered.
3. The catalogue builder, if it reads `free_marker`: honour the app-only note.

## How to verify

`python3 tests/zen-free-marker.py`: red before, green after. `python3 tests/identity-corpus.py` stays green.

## Out of scope

The `opencode` (Go) entry, the planner's eligibility rules, any other provider.
