---
id: rig-model-2026-09-23-the-bench-cannot-measure-an-openrouter-free-route-by-its-own-name
project: free-llm-studio
source: measurement
severity: minor
depends_on: []
evidence:
  - "`model-context-bench --tools-only openrouter-free:openrouter/free` on LXC 104, 2026-09-23 18:0x:
    `tool call: None  unrouted: openrouter/openrouter/free is in no deployment`, while `config.yaml` held
    that exact string in `review-fb2`, `reasoning` and `code-fb2`. The same command as
    `openrouter:openrouter/free` answered `tool call: True 3/3 via proxy:code-fb2`."
  - "Cause: `tool_probe.litellm_model_for()` looks for `provider|model` and `store_key_of()` maps every
    `openrouter/` deployment to `openrouter|...` through `PREFIX_TO_PROVIDER`. So a route that the planner
    names `openrouter-free:...` never matches a deployment, and its gateway verdict can only exist under
    the paid provider's key."
  - "bench-big.json holds both keys for the same routes, disagreeing: `openrouter-free|openrouter/free`
    tools None ('unrouted'); `openrouter|openrouter/free` tools True 1.0, 30k 2/2. The same split exists
    for nex-n2.5-mini:free, nemotron-3-super-120b-a12b:free, qwen3.8-27b:free and laguna-s-2.1:free."
acceptance: "`model-context-bench --tools-only openrouter-free:<a routed :free model>` measures through the
  gateway and files the verdict under one key that every reader agrees on."
generated_by: measurement
proposed_on: 2026-09-23
priority: P2
estimate_h: 2
triage: "tool_probe.py:318-335 `litellm_model_for` maps openrouter to paid key via `store_key_of` (bench-big split unverified) (2026-10-13)"
---

# The bench cannot measure an openrouter-free route by its own name

`model-plan` now merges the two records (`big_for`, rig/.agent-lanes-survive-one-provider.py), so the
planner reads the right verdict. Before that fix, a set-ordered lookup picked one of the two records
at random. The store itself still keeps two records for one route, and every other reader of
bench-big.json (`model-widen`, `model-guard`'s record, `rig-health`) meets the same split. Either key
the store by allowance (`openrouter-free` for a `:free` route), or have `litellm_model_for` accept the
`openrouter-free` name for an `openrouter/...:free` deployment, then migrate the duplicate records.
