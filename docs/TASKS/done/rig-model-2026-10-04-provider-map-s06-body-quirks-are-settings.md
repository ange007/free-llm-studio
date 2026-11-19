---
id: rig-model-2026-10-04-provider-map-s06-body-quirks-are-settings
severity: critical
priority: P0
project: free-llm-studio
source: measurement
status: done
depends_on: [rig-model-2026-10-04-provider-map-s01-one-map-for-the-gates]
evidence:
  - "docs/research/2026-10-04-provider-specific-code-audit.md rows 9-13: strip_thinking.py CACHE_KEY_PROVIDERS (f793579 (archive: «gateway: Mistral deployments get prompt_cache_key = room id (cache…»)), EMPTY_TURN_PROVIDERS (4d4508c (archive: «fix: chain_deadline counts the SDK retries; Mistral gets no empty…»)), REASONING_PREAMBLE_FAMILIES (baaf2b2 (archive: «fix: nemotron's plain-text reasoning preamble leaked past…»))."
estimate_h: 4
triage: "Name tuples still in strip_thinking.py:61,241,252,291 (provider/family names in code, violates policy) (2026-10-13)"
---

# Request-body quirks are adapter settings, not provider tuples in strip_thinking

Slice 6 of 9 (audit section 7). These are real quirks that cannot be derived; they stay, but as data.

## What to do
In `strip_thinking.py` replace `CACHE_KEY_PROVIDERS`, `EMPTY_TURN_PROVIDERS` and `REASONING_PREAMBLE_FAMILIES` with the registry's
`adapter.body` (`prompt_cache_key: room`, `empty_assistant_turn: fix`) and a `model_quirks` list (`pattern`, `strip: preamble`).
Replace the two lane names in `AGENT_TIERS` with the lane list read from the config. `DEEPSEEK_MARKUP_RE` stays (it is content-keyed,
not name-keyed) and is listed in the adapter table for visibility.

## Acceptance
- Behaviour unchanged for the three recorded cases (the fixtures of f793579 (archive: «gateway: Mistral deployments get prompt_cache_key = room id (cache…»), 4d4508c (archive: «fix: chain_deadline counts the SDK retries; Mistral gets no empty…»), baaf2b2 (archive: «fix: nemotron's plain-text reasoning preamble leaked past…»)) in a unit test.
- Removing the Mistral adapter object turns both Mistral rules off; adding it to another provider turns them on, with no code change.
- `grep -nE 'mistral|nemotron' strip_thinking.py` shows comments only.

## Rules for every slice
- Tests run only in the 109/105 slots, never locally. Each slice deploys alone; the replacement deletes what it replaces.

## Done 2026-11-10 (core 55a3e1e, live with core eafed4a)

`strip_thinking.py` reads Mistral's two rules from the registry's `adapter.body` (`prompt_cache_key: room`, `empty_assistant_turn: fix`) and the
preamble switch from the registry's `model_quirks` (`{"pattern": "nemotron", "strip": "preamble"}`), through `provider_map.body_rules` /
`model_rules`; the two dead lane names left `AGENT_TIERS` (no live lane carries them). `grep -nE 'mistral|nemotron' strip_thinking.py` shows two
docstring lines only. Core `tests/strip-thinking-reasoning-family.py` holds the three recorded cases and moves the adapter object to another
provider (both rules follow it, no code change); the rig's registry-literal scan no longer lists the file.
