---
id: free-llm-2026-11-08-the-settings-limit-test-fails-only-in-a-full-run
project: free-llm-studio
status: proposed
priority: P3
severity: moderate
source: measurement
estimate_h: 2
files: tests/tier2/test_settings_api.py, rig/slot-test
check: rig/slot-test <slot> tests/tier2/test_settings_api.py
evidence:
  - "2026-11-08 baseline run on e48976702 (rig/slot-test --baseline): tests/tier2/test_settings_api.py::test_one_value_is_the_limit_of_autodispatch_the_bridge_and_the_dashboard failed; alone (15 passed) and with the whole tests/tier2/ (275 passed) it is green; the --full and --baseline modes keep no traceback, so the cause was not read."
  - "The same baseline run found a test that built hold times from a module-level time.time(): a long suite reached them already expired (fixed in 841e064c3); this test's scheduler fixture and its rooms.max_running / dispatch.mode values may meet the same clock or a live CT 109 settings value."
acceptance: "rig/slot-test --full and --baseline keep the short traceback of every failure in the slot's output file (the operator can read why a test failed without re-running it), and the settings-limit test passes in three consecutive full runs; if a cause is found (shared settings store, a port, a clock), the test or the product is fixed and the commit names it."
---

# The settings-limit test fails only in a full run

A tier-2 test fails in the full suite and passes alone; the full modes keep no traceback, so the first step is to keep them.
