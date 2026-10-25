---
id: free-llm-core-2026-10-25-state-py-flows-misses-callback-rows-as-a-policy-cache-reader
project: free-llm-core
source: operator
severity: minor
status: done
resolved_on: 2026-10-25
outcome: "core 10e33b1 / 5f9363c (pinned b0d1fbb1)"
priority: P3
estimate_h: 1
depends_on: []
evidence:
  - "2026-10-25, core 698dd978: `modelplan/write.py:123` (`callback_rows`, added by 2afa97f0, the `interactive` lane) reads `_state.POLICY_CACHE`, so `rig/modelplan-state-map --json` lists `callback_rows` among the POLICY_CACHE readers. `core/litellm/modelplan/state.py` FLOWS still lists `['_twin_fits', 'add_standbys', 'alias_stale_links', 'as_entry', 'assemble', 'measures', 'pinned_head', 'role']`."
  - "The rig's `tests/test_model_plan_golden.py::test_the_state_map_is_current` therefore fails at its second assertion (`state.py FLOWS differs from tests/golden/state_map.json`) once `tests/golden/state_map.json` is regenerated, and at its first while it is not. No core test compares FLOWS with the code, so the core's own suite did not catch the new reader."
acceptance: "state.py FLOWS names `callback_rows` as a POLICY_CACHE reader (the table is `rig/modelplan-state-map --json`), and a core test fails when a def reads or writes a singleton FLOWS does not list. The rig then pins the core with `rig/core-pin`; tests/golden/state_map.json already holds the new reader."
generated_by: operator
proposed_on: 2026-10-25
---

# state.py FLOWS misses `callback_rows` as a POLICY_CACHE reader

The writer -> reader table in the core's `modelplan/state.py` was not updated when `callback_rows` began to read `POLICY_CACHE`
(the `interactive` lane's room gate). The rig's golden test compares that table with the code and with `tests/golden/state_map.json`
and cannot be green until the core carries the reader.
