---
id: free-llm-core-2026-11-09-reliability-counts-lane-failures-as-a-provider
project: free-llm-core
source: measurement
severity: moderate
estimate_h: 3
depends_on: []
files: litellm/model-reliability, tests/model-reliability-lane-rows.py
check: python3 tests/model-reliability-lane-rows.py
evidence:
  - "litellm/model-reliability groups the spend log by `coalesce(nullif(custom_llm_provider,''),'?')` (the `== provider reliability` table and the machine-readable `reliability` store), so a row the gateway answered itself - no deployment chosen, `custom_llm_provider` empty - is counted as a provider called `?` (`unknown` in the store)."
  - "Spend log of the reference gateway, 7 days to 2026-11-09 19:50 UTC: 3607 rows with an empty `custom_llm_provider`, all failures; by `metadata.error_information.error_class`: RouterRateLimitError 1527, LaneHeldOut 718, RouterRateLimitErrorBasic 420, Timeout 400, HTTPException 347, APIConnectionError 105, ServiceUnavailableError 62, Exception 12."
  - "Same window: 193 failure rows carry `custom_llm_provider = cohere`, of which only 9 have a cohere model (`cohere/north-mini-code-1-0`); the rest name `code` (100), `mistral/mistral-large-4` (34), `nvidia_nim/stepfun-ai/step-5-preview` (24), `openai/Qwen3.8-27B` (21), `openai/nemotron-3-ultra` (3), `nvidia_nim/nvidia/nemotron-3.5-super-vl-120b-a12b` (2): LiteLLM leaves the provider of the LAST link it tried on a failed walk's row, so the label belongs to another model."
  - "The provider of a route is derived in one place for the gateway's books: `provider_map.basket_of_params` / `provider_map.spend_route` and `spend_upstream` (lib and litellm/provider_map.py); `provider-state`'s `tally` already skips rows the gateway answered itself (`provider_map.spend_upstream`)."
acceptance: "tests/model-reliability-lane-rows.py fails before the change and passes after it: on a fixture of spend rows, the provider table shows no `?` provider, the gateway's own failures appear as one row per error class (e.g. `lane: LaneHeldOut`), and a failure row whose model is not the labelled provider's is counted under the provider its model routes to (`provider_map`), not under the label."
generated_by: agent
proposed_on: 2026-11-09
status: done
outcome: "Done by core 06cd618 (committed minutes after this was measured): spend rows are read through `identity`, model-reliability has no provider `?`, a section of lane failures by lane and error class, and failed rows read route first. Kept as the record of the measurement."
---

# model-reliability reports the gateway's own failures by error class and counts a failure under its model's provider

`model-reliability` turns 3607 failures the gateway answered itself into a provider called `?` (evidence 1, 2) and counts 184 failures of
other models against cohere (evidence 3), because it trusts `custom_llm_provider`, which LiteLLM fills from the last link a failed walk
tried. The provider ranking the planner reads (`reliability.json`) and the owner's report are both wrong by that much.

## What changes

1. `tests/model-reliability-lane-rows.py` (new; plain assertions, no network): feed the report's query results from a fixture (split the
   SQL from the grouping so the grouping is a function the test can call with rows) - rows with an empty provider and error classes,
   and rows labelled with one provider whose `model` is another provider's route.
2. `litellm/model-reliability`: group by the provider the row's MODEL routes to (`provider_map`, the one identity layer; no provider named in
   code); a row with no route (the gateway answered it: empty `custom_llm_provider` and a lane name or nothing as its model) goes to a
   separate block "lane-level failures" by `metadata->'error_information'->>'error_class'`, never into the provider table or `reliability.json`.
3. The machine-readable store keeps its shape (`{provider: {calls, ok_rate}}`) without the `unknown` key.

## How to verify

`python3 tests/model-reliability-lane-rows.py` on a test host (never on the operator's machine). Then on the gateway `model-reliability 7`
shows no `?` row and a lane-level block whose classes add up to the rows with an empty provider.

## Out of scope

The SQL window and the token-size table, the planner's use of `reliability.json`, LiteLLM's own labelling.
