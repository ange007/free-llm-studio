---
id: free-llm-2026-11-08-ide-clients-call-a-provider-model-by-name-past-the-lanes
project: free-llm-studio
status: proposed
priority: P1
severity: major
source: owner-request
estimate_h: 8
files: core/litellm/modelplan/write.py, core/lib/identity.py, core/litellm/gateway_store.py, tests/test_provider_model_names_2026_11_08.py
check: rig/slot-test <slot> tests/test_provider_model_names_2026_11_08.py
evidence:
  - "Today an IDE client reaches the gateway only through lane aliases: core/SETUP-PC.md:89-92 (`llm-claude` on the `lane` alias, `--lane code` to pin a session to a lane), :151 (`ANTHROPIC_MODEL=lane`); a workstation key carries free lanes only (:27) and `workstation-key --refresh` grants the lane aliases (:35-42)."
  - "The gateway config holds lane groups and their `-fbN` steps as `model_name` (core/litellm/gateway_store.py:228 `every model_name that is not a -fbN step`, :246 the names the proxy answers to); no deployment is addressable by its own provider and model, so a person cannot pick one model of one provider from an IDE."
  - "The upstream model id alone is ambiguous: `openai/Qwen3.8-27B` is served by two accounts with separate keys and limits (Hetzner and OpenCode, owner 2026-11-05); the one place that names a provider account is core/lib/identity.py (`of_params`, `account_of`, `model_key`, `store_name`)."
  - "Owner 2026-11-08: a high-priority way to work from an IDE with models named `provider:model`, past the lanes."
acceptance: "tests/test_provider_model_names_2026_11_08.py: the config writer adds one `model_name` `<provider>:<model>` per enabled free deployment, the provider part being identity's account name (two accounts serving the same upstream id get two names) and the model part identity's `model_key`; such a name routes to that one deployment with no fallbacks and no lane chain, still passes quota_gate (pace, 429 and budget holds answer a held deployment with 429 and a retry-after, never another model); `workstation-key --refresh` grants these names to a workstation key while a paid deployment's name stays refused; the names appear in `/v1/models` for that key; fails before the change and passes after it."
---

# IDE clients call a provider's model by name, past the lanes

A person in an IDE wants one specific model of one provider (a new free model, a model they trust for a job), not whatever a lane picks.
Lanes stay the default for rooms and for `lane`; this adds names a person can choose.

## What changes

1. `core/lib/identity.py`: one function that turns a deployment into its public name `<account>:<model>` (lowercase, stable across
   restarts, unique per account), used by the writer and the key tool. No provider is named in code: the account and model come from
   the registry and the deployment's params.
2. `core/litellm/modelplan/write.py`: after the lane groups, write one entry per enabled free deployment with that name and the same
   `litellm_params`, with no `fallbacks` of its own; keep the name list stable when the planner reorders lanes.
3. The workstation key tool (`workstation-key --refresh`): grant the new names to workstation keys (free ones only).
4. `core/SETUP-PC.md`: how to pick a model by name in Claude Code (`ANTHROPIC_MODEL=<provider>:<model>`), opencode and other clients.

## How to verify

`rig/slot-test <slot> tests/test_provider_model_names_2026_11_08.py`: fails before, passes after; the gateway's existing tests stay green.

## Out of scope

Paid deployments (never reachable by name from a workstation key), the lane planner's choices, rooms' routing.
