---
id: rig-tests-2026-10-18-a-planner-test-fails-only-after-other-test-files
project: free-llm
source: operator-audit
severity: minor
priority: P2
estimate_h: 1
depends_on: []
evidence:
  - "CT 109, 2026-10-18, tree = installed (8962aea5 (archive: «Merge branch 'fix/reviewer-submits' into ship/rvs») and before it 7e8240f3 (archive: «dispatch: the timer stays every 3 minutes; events only start a pass…»)): tests/test_gateway_review_2026_10_06_planner.py passes alone (18 passed),
    but test_a_live_member_of_the_lead_lane_the_cap_would_drop_stays_unless_a_newcomer_is_clearly_better (and once
    test_the_lead_lane_puts_a_route_over_the_head_bound_behind_the_ones_inside_it) fails when run with -n 3 together with the review/dispatch/i18n
    test files. Not in /root/suite-rac.out, so it appeared with the lanes (547099f6 (archive: «Merge branch 'fix/lanes-serve-weakest-v2' into ship/lsw»)) or cache (e08faf09 (archive: «Merge branch 'feat/cache-by-model' into ship/cbm»)) installs, which added module-level state
    (lane_served / cache_share snapshots read through stores.load_json_cached)."
  - "The lanes agent also reported test_lead_lane.py failing after some other test files, with or without its own file."
  - "2026-10-19 baseline of 170fcd62 (archive: «slot-test: a commit the host already holds is not bundled») (rig/slot-test --baseline, chunked, venv): tests/test_copilot_placement.py::test_the_capacity_is_the_quota_states_daily_spread_divided_by_what_a_call_costs
    and ::test_the_models_the_plan_refuses_are_not_placed_and_the_one_it_answers_takes_their_place fail in the chunk and pass alone (9 passed, 2 s)."
acceptance: "(1) Find the shared state that leaks between test modules (a module cache such as _state._JSON_CACHE, an env var, a patched module left in
  sys.modules) and reset it in a fixture where the module is loaded. (2) Both planner tests pass in the full suite and in the review/dispatch subset
  with -n 3. (3) Regenerate /root/suite-rac.out on CT 109 from the current installed line so comm -13 diffs stop hiding new order-dependent failures."
generated_by: operator-audit
proposed_on: 2026-10-18
triage: "2026-10-19: acceptance 1 and 2 done on installed (6ca70dc2 (archive: «tests: one worker no longer grows to 2 GB, and the order-dependent…»), merge 852cf6ea (archive: «Merge branch 'fix/test-suite-health' into ship/atomic»)): the shared state was which copy of provider_map and gateway_store a worker imported first on a host that carries installed copies (CT 109); fixed in tests/conftest.py, 17 failures under -n 3 now pass. Open: acceptance 3, regenerate the failure baseline on the installed line (the newest /var/lib/rig-test-base entry, 20ffa544 (archive: «core step 2: live_lib fixture for the two tests that look for env.py…»), predates the fix; rig/slot-test <slot> --baseline is an operator run) and run the reverse and shuffled slices (tests/suitehealth.py --module-order) once on the installed line"
---

# A planner test fails only after other test files

Two lead-lane planner tests pass alone and fail when other test files ran first in the same worker. A test that depends on order hides real
failures and makes every comm diff against the baseline noisy.

## Outcome on branch fix/test-suite-health (2026-10-19)

Reproduced on CT 109 with the old conftest: `-n 3` over the planner, copilot placement, measured_rating, model_prices, quota_fix_regressions,
marked_lazy_load, one_lane_probe, review* and *dispatch* test files gave **17 failures** (both lead-lane planner tests, 8 of test_copilot_placement,
4 of test_measured_rating, test_model_prices, test_quota_fix_regressions, test_marked_lazy_load); the same run with the fixes: **588 passed**.

The shared state was not a planner cache (`_state._JSON_CACHE` and the rest are purged with `modelplan` at every `load_model_plan`). It was
which copy of `provider_map` / `gateway_store` the worker imported first, and it exists only on a host that carries installed copies (CT 109;
a developer's checkout has none). `core/lib/tool_probe.py` finds no `provider_map.py` beside itself and puts `/usr/local/lib/free-llm` at
`sys.path[0]`; `tests/test_one_lane_probe_one_verdict.py` imports it at collection, so in a worker that collected that module `provider_map`
was the HOST's. `modelplan.stores.installed()` derives where `last_chance.py` / `lead_lane.py` live from `provider_map.__file__`, found
neither under `/etc/litellm` nor beside the host's copy, and `last_chance()` / `lead()` answered None: the lead lane came out empty. Whether a
worker did that depended on which modules it collected and ran, hence "fails only after other files" and different failures per `-n` split.
A second instance of the same cause: every exec of a host script (`model-plan`, `review-server`, `rig-autodispatch`, `model-catalog`) leaves
`/etc/litellm`, `/usr/local/lib` and `/usr/local/lib/free-llm` at the front of `sys.path`, and `test_apphost_disk_bound` then imported the
installed `slotenv` (alphabetical `-n 0`: fails after test_app_vendor_guard or test_app_host_stores_take_turns, passes alone).

Fixes (tests/conftest.py): the checkout's `provider_map` and `gateway_store` are imported once at conftest import; `_load_module_from_path`
takes the host directories a load added off `sys.path` again (`_drop_host_paths`); an autouse fixture puts `sys.path` back after every
test. Proof, `-n 0` slices of 110 modules, no failure that is not also red alone: alphabetical (5 slices), `--module-order=reverse` (5 slices),
`--module-order=shuffle:20261019` (slices offset by 55); and one monolithic `-n 3` over 7243 tests. The tests still red in all of them are red
alone too and not order-dependent: test_ceiling_handover_keeps_one_branch (pre-fix code, TypeError), test_model_plan_golden[adapt_moved]
(149 s against the golden 120 s), test_model_repair_asks_the_planner (6 asks, not 10), test_local_refusal_install (md5 of origin main), and
test_core_scrub_is_comment_only (the base `installed` has moved past the branch); tier2: test_inbox_api (in the baseline).

Item (3) is left to the operator: `/root/suite-rac.out` is the stale list of 2026-10-18; `rig/pt.py` also reads the failures of the newest
`rig/slot-test <slot> --baseline` run, so a fresh baseline on the installed line replaces it - a host action, not done here. `tests/suitehealth.py` gives the next order-dependent failure a way to be
found: `--module-order=reverse|shuffle:<seed>`.
