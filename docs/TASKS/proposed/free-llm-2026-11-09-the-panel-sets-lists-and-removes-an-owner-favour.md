---
id: free-llm-2026-11-09-the-panel-sets-lists-and-removes-an-owner-favour
severity: critical
priority: P0
project: free-llm-studio
status: proposed
source: owner-request
estimate_h: 4
parent: free-llm-2026-11-08-the-owner-can-favour-provider-models-for-some-days
files: devtools-stacks/studio-bridge/panel.py, tests/test_panel_owner_favour_2026_11_09.py
check: rig/slot-test <slot> tests/test_panel_owner_favour_2026_11_09.py
evidence:
  - "core/litellm/favours.py holds the store API: live(), stored(), set_favour(name, until, why, lanes, rank, by), remove(name); the store is favours.json beside the gateway config"
  - "core/litellm/model-favour is the CLI on the gateway host that writes the same store (set, list --json, remove); shipped 2026-11-09, installed 26e1af144"
  - "The owner can see or end a favour only with that CLI on CT 104; the plan prints `favour - ...` and `favour NOT placed - ...` lines and writes model_info.favour on the row (core/litellm/modelplan/favour.py)"
acceptance: "tests/test_panel_owner_favour_2026_11_09.py shows the models page lists live and ended favours with lane, end and reason, a form sets one (a provider:model chosen from the catalogue, days, lanes or all, reason) through model-favour on the gateway, and a button removes one; the test fails before the change and passes after it, and the rest of the panel tests stay green."
---

# The panel sets, lists and removes an owner favour

Give the panel's models page the owner's favours: see them, set one, take one back, by calling `model-favour` on the gateway host (the panel never writes favours.json itself).

## What changes

1. The models page: a Favours block listing `model-favour list --json` (name, lanes, rank, until, by, why, live or ended).
2. A form: choose a provider:model from the catalogue, days, lanes (all or a list), rank, reason; it runs `model-favour set` on the gateway host.
3. A remove button running `model-favour remove`.
4. Per favour, the lanes the last plan refused it in and why (the `favour NOT placed` lines of the plan output).

## How to verify

`rig/slot-test <slot> tests/test_panel_owner_favour_2026_11_09.py`.

## Out of scope

The planner and the store (core), the lane `lead` and the last-chance queue.
