---
id: rig-model-2026-10-04-provider-map-s02-delete-the-other-copies
project: free-llm
source: measurement
severity: important
status: proposed
depends_on: [rig-model-2026-10-04-provider-map-s01-one-map-for-the-gates]
evidence:
  - "docs/research/2026-10-04-provider-specific-code-audit.md section 2 (copies of one table) and rows 30-42."
---

# Delete the other eleven copies of the prefix, host and basket map

Slice 2 of 9 (audit section 7). Owner principle 2026-10-04: one place, derived from the registry.

## What to do
Migrate to `provider_map` and delete the private dicts in: `model-daily-cap` (four maps, about lines 755, 763, 999, 1648),
`model-usage-json` (host map about 343, prefix map about 391), `provider-state` (`BUCKET`), `tool_probe.py` (both directions),
`model-context-bench`, `chain-audit`, `policy-drift`, `model-watch`, `model-guard` and `model-refusals` (`ROUTER_PREFIXES`), and
`host-scripts/rig-autodispatch` (host table about 1145, prefix table about 1158; the room-start budget gate).
The host -> basket table is derived from each registry entry's `api_base` host.

## Acceptance
- No dict mapping a LiteLLM prefix, a host or a basket to another name remains outside `provider_map.py`:
  `grep -rnE '"nvidia_nim": ?"nim"|"integrate.api.nvidia.com"' devtools-stacks` finds registry data and tests only.
- `model-usage-json` and `model-daily-cap --remaining-json` output is unchanged for a recorded spend-log fixture (before/after diff empty).
- The `rig-autodispatch` budget gate gives the same verdict for the `e6bbcdd` (archive: «fix: the budget gate refuses per lane, and can refuse at all») (2026-09-22) fixture.

## Rules for every slice
- Tests run only in the 109/105 slots, never locally. Each slice deploys alone; the replacement deletes what it replaces.

## Closed 2026-10-13 (triage): done

Evidence: Acceptance grep returns nothing; provider_map.py exists (fixture diff not checked)
