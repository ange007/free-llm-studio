---
id: core-planner-2026-10-27-the-chain-module-is-over-its-own-size-limit
project: free-llm-studio
source: measurement
severity: minor
depends_on: []
evidence:
  - "2026-10-27 test-suite health run: `tests/test_modelplan_layers.py::test_no_module_is_over_the_size_limit` fails on the installed commit: `chain is 819 lines (limit 800): split it` (core/litellm/modelplan/chain.py)."
acceptance: "core/litellm/modelplan/chain.py is at most 800 lines (a part moved into its own module, placed in the layer table of `tests/test_modelplan_layers.py` so `test_every_module_is_placed_and_imports_only_downward` still passes), with no change to the planner's output (the planner goldens in tests/golden stay green). Done in the core repo, then re-pinned."
generated_by: operator
priority: P3
estimate_h: 1
proposed_on: 2026-10-27
---

# The chain module is over its own size limit

The planner package has a size rule (800 lines a module). `chain` grew to 819 with the interactive lane. The test is right; the module is to be split, not the limit raised.
