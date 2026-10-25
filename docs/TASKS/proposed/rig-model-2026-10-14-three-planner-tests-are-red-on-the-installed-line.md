---
id: rig-model-2026-10-14-three-planner-tests-are-red-on-the-installed-line
project: free-llm-studio
source: operator-audit
severity: minor
depends_on: []
evidence:
  - "On CT 109, the `installed` line (git archive installed) fails 3 of 35 tests:
    test_model_plan_golden::test_the_planner_says_and_writes_what_it_did_on_the_installed_line[adapt_moved],
    test_model_plan_golden::test_the_state_map_is_current,
    test_model_repair_asks_the_planner::test_a_probe_that_fails_because_the_proxy_is_restarting_is_asked_again_and_not_judged
    (asserts on len(('plan','code','review','reasoning','fast')) == 5)."
  - "test_litellm_reload_names_the_rows_it_restarts_for::test_every_start_is_counted_for_its_day passed on `installed` and
    failed on `rc-all`, which does not touch it. It looks date-dependent (a day boundary)."
  - "These sit inside the 94 failures a full suite run reports. Real regressions hide among them."
acceptance: "(1) The 3 tests are green on the installed line: either the golden data or state map is regenerated with
  a recorded reason, or the test is updated to the current lane-role set. (2) The day-counting test fixes its clock and
  passes on any date. (3) A full `--ignore=tests/tier3` run lists no model-planner failure."
generated_by: operator-audit
---

Planner tests that have been red for a while make every full-suite comparison noisier. A regression has to be
picked out of a list of failures nobody reads.

## Status 2026-10-19

Not fixed by fix/test-suite-health (6ca70dc2 (archive: «tests: one worker no longer grows to 2 GB, and the order-dependent…»)), which fixed the order-dependent planner tests, a different cause. Per that task's outcome section, test_model_plan_golden[adapt_moved] (149 s against the golden 120 s) and test_model_repair_asks_the_planner (6 asks, not 10) are still red when run alone; test_the_state_map_is_current has no evidence either way; test_every_start_is_counted_for_its_day uses time.strftime with no frozen clock. Left: fix or regenerate the two red tests, check the state map, freeze the clock in the day test.
